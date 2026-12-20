"""Isolated two-human team startup and first five native frames only."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import struct
import time
import traceback
import secrets
import threading

from tests.test_tls_transport import generate_test_pki, remove_test_pki
from server import admission, tls_transport as tls

from server import dedicated_server as coordinator, protocol as p, community_protocol as c, public_protocol as q
from server.ai_rules import RuleBook
from server.assets import verify_assets
from server.bot_catalog import BotCatalog
from server.game_data import GameTemplate, encode_frame, encode_player_input
from server.profiles import ProfileStore
from server.protobuf_wire import field_bytes, field_uint
from server.worker_ai import AISetup
from server.worker_client import SimulationWorker
from tools.verify_worker_rooms import Audit, ScriptedPeer, require
from tools.verify_custom_lobby import source_hashes as core_hashes

ROOT = Path(__file__).resolve().parents[1]


def source_hashes():
    return core_hashes() | {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
                           ('tools/verify_team_startup.py', 'tools/verify_worker_rooms.py')}


async def command(peer, kind, **values):
    peer.request += 1
    await peer.send(kind, q.command(kind, peer.request, peer.ticket, **values))
    r = c.Reader(await peer.receive(c.ACK, timeout=135))
    request, acknowledged, success = r.number('I'), r.number('B'), r.flag()
    reason, obj = r.text(1024), r.text(48); r.end()
    require(request == peer.request and acknowledged == kind and success, 'public command rejected: ' + reason)
    return obj


async def run(args):
    started = time.perf_counter()
    output, assets = args.output, args.assets
    output.mkdir(parents=True, exist_ok=False)
    report = dict(passed=False, scope=__doc__, source_sha256_at_start=source_hashes(), mode=args.mode,
                  human_count=args.humans, frame_timestep_ms=50, accelerated_wall_clock=True, virtual_queue_clock=True)
    workers, peers, server, audit = [], [], None, None
    original_tick = coordinator.TICK
    disk_done = threading.Event()
    disk = pulse = None
    probes = []
    pki_folder = output/'ephemeral-pki'
    pki = generate_test_pki(pki_folder)
    context = tls.load_client_context(pki['ca'], 'localhost')
    admission_gate = admission.AdmissionController(None, rc_open=True)
    samples = []
    io_bytes = 0

    def read_load():
        nonlocal io_bytes
        with args.read_load.open('rb', buffering=0) as f:
            block = bytearray(1024*1024)
            while not disk_done.is_set() and io_bytes < 512*1024*1024:
                count = f.readinto(block)
                if not count:
                    break
                io_bytes += count

    async def monitor():
        last = time.perf_counter()
        while True:
            await asyncio.sleep(.02)
            tick = time.perf_counter()
            samples.append((tick-last)*1000)
            last = tick
    try:
        verify_assets(assets)
        templates = {mode: GameTemplate.load(assets/filename, catalog_path=assets/'unit-catalog.json',
                     descriptors_path=assets/'descriptors') for mode, filename in
                     ((1, 'map-1v1.pb.gz'), (2, 'map-2v2.pb.gz'), (5, 'map-2vai.pb.gz'))}
        catalog = BotCatalog(assets, template=templates[1], rules=RuleBook(assets))
        audit = Audit(output)
        async def factory(data, bots):
            worker = await SimulationWorker.create(data, assets/'Simulation.dll', working_directory=output,
                                                   ai=AISetup(assets, bots))
            workers.append(worker)
            return worker
        server = coordinator.DedicatedServer(templates[1], ProfileStore(output/'profiles', templates[1]),
                    templates=templates, bot_catalog=catalog, ai_factory=factory, audit=audit, data_dir=output,
                    audit_state=False, input_timeout=30, admission=admission_gate,
                    tls_context=tls.load_server_context(pki['cert'], pki['key']))
        now = [1000.0]
        server.community.public.clock = lambda: now[0]
        address = await server.start('127.0.0.1', 0)
        coordinator.TICK = .001
        for index in range(args.humans):
            reader, writer = await tls.open_verified_connection(*address[:2], context)
            identity = await admission.authenticate_client(reader, writer, 'ba1_'+secrets.token_urlsafe(32), rc_open=True)
            peer = ScriptedPeer(reader, writer); peers.append(peer)
            peer.profile, peer.request, peer.ticket = identity, 0, 1
            await peer.send(c.HELLO, c.hello(peer.profile, 'Scripted human ' + str(index+1), client_revision=c.TEAM_REVISION))
            welcome = c.Reader(await peer.receive(c.WELCOME))
            require(welcome.number('H') == 1 and welcome.number('H') == 3 and welcome.key() == peer.profile,
                    'community welcome differs')
            peer.deck = welcome.deck(); welcome.end()
            await command(peer, q.ENTER, mode=args.mode, wait_ms=30000, deck=peer.deck)
        partial = args.humans < len(q.MODES[args.mode][1])
        if partial:
            require(not server.community.public.offers and not workers, 'partial group launched before deadline')
            now[0] += 29.999; server.community.public.maintain()
            require(not server.community.public.offers and not workers, 'partial group launched early')
            now[0] = 1030.0; server.community.public.maintain()
        offers = list(server.community.public.offers.values())
        require(len(offers) == 1 and len(offers[0].entries) == args.humans, 'human group split across proposals')
        offer = offers[0]
        if args.read_load:
            disk = asyncio.create_task(asyncio.to_thread(read_load))
            await asyncio.sleep(.05)
        pulse = asyncio.create_task(monitor())
        report['ready_ack_ms'] = []
        for index, peer in enumerate(peers):
            ready_at = time.perf_counter()
            await command(peer, q.READY, match=offer.id)
            report['ready_ack_ms'].append(round(1000*(time.perf_counter()-ready_at), 2))
            if index+1 < len(peers): require(not workers, 'worker created before all humans acknowledged')
        async def ping(peer):
            stamp = time.perf_counter()
            await peer.send(p.LATENCY_PING, b'ping')
            deadline = stamp + 15
            while (p.LATENCY_PONG, b'ping') not in peer.observed:
                require(time.perf_counter() < deadline, 'heartbeat timed out during worker startup')
                await asyncio.sleep(.001)
            return round(1000*(time.perf_counter()-stamp), 2)

        probes = [asyncio.create_task(ping(peer)) for peer in peers]
        for peer in peers:
            peer.assignment = q.decode_assignment(await peer.receive(q.MATCH,timeout=135))
            peer.slot = peer.assignment['slot']
            require(peer.assignment['generation'] == peer.ticket and peer.assignment['match'] == offer.id,
                    'assignment crossed queue ticket/proposal')
            peer.bootstrap = await peer.receive(p.BOOTSTRAP)
        report['ready_to_bootstrap_ms'] = round(1000*(time.perf_counter()-ready_at), 2)
        report['ping_ms'] = await asyncio.gather(*probes)
        disk_done.set()
        if disk:
            await disk
        report.update(max_loop_interval_ms=round(max(samples, default=0), 2), read_bytes=io_bytes)
        room = offer.room
        require(room and all(peer.bootstrap == room.match.gzip_game_data for peer in peers), 'human bootstraps differ')
        expected_seats = set(q.MODES[args.mode][1][:args.humans])
        require(set(room.peers) == expected_seats and {peer.slot for peer in peers} == expected_seats,
                'human team seats differ')
        require(len(workers) == 1 and room.bots, 'expected one shared native AI worker')
        native = room.sim
        replay = await SimulationWorker.create(room.match.raw_game_data, assets/'Simulation.dll', working_directory=output)
        workers.append(replay)
        report.update(worker_pids=[worker.pid for worker in workers], ai=native.ai_info, match=offer.id,
            human_slots=sorted(expected_seats), bot_slots=sorted(room.bots), queue_filled_at_deadline=partial,
            bot_choices={slot: dict(profile=bot.choice.profile, source_mode=bot.choice.source_mode, name=bot.choice.name,
                portrait=bot.choice.portrait, banner=bot.choice.banner, difficulty=bot.choice.difficulty,
                deck=list(bot.choice.deck.units)) for slot, bot in room.bots.items()},
            raw_game_data_sha256=room.match.raw_sha256,
            imported_manifest_sha256=hashlib.sha256((assets/'asset-manifest.json').read_bytes()).hexdigest())
        for peer in peers: await peer.send(p.LOADED, hashlib.sha256(peer.bootstrap).digest())
        for peer in peers: await peer.receive(p.START)
        matched_frames = 0
        for frame in range(5):
            human_inputs = {}
            for peer in peers:
                actions = [field_bytes(3, field_uint(1, peer.slot) + field_bytes(2, room.match.deck_messages_by_slot[peer.slot]))] if frame == 0 else []
                human = human_inputs[peer.slot] = encode_player_input(room.match.identities_by_slot[peer.slot], actions)
                await peer.send(p.INPUT, struct.pack('<I', frame)+human)
            payloads = [await peer.receive(q.FRAME, timeout=20) for peer in peers]
            require(len(set(payloads)) == 1, 'human participants received different canonical frames')
            number, by_slot = q.decode_frame(payloads[0], len(room.slots))
            require(number == frame and all(by_slot[slot] == body for slot, body in human_inputs.items()),
                    'public frame number or human input differs')
            canonical = encode_frame(frame, by_slot)
            replica = await replay.process_frame(canonical)
            require(native.last_state['frame'] == frame and native.last_state['canonical_fnv1a64'] == replica.state['canonical_fnv1a64'],
                    'public frame does not reproduce authoritative native state')
            matched_frames += 1
        report.update(passed=True, matched_native_replay_frames=matched_frames)
    except BaseException as error:
        report.update(error=repr(error), traceback=traceback.format_exc())
    finally:
        disk_done.set()
        if pulse:
            pulse.cancel()
        for task in probes:
            task.cancel()
        await asyncio.gather(*probes, return_exceptions=True)
        if disk:
            await asyncio.gather(disk, return_exceptions=True)
        coordinator.TICK = original_tick
        if server is not None: await server.close()
        await asyncio.gather(*(peer.close() for peer in peers))
        await asyncio.gather(*(worker.close() for worker in workers))
        if audit is not None: audit.close()
        remove_test_pki(pki_folder)
        report.update(worker_exit_codes=[worker.process.poll() for worker in workers],
            owned_workers_reaped=all(worker.process.poll() is not None for worker in workers),
            elapsed_seconds=time.perf_counter()-started, source_sha256_at_finish=source_hashes())
        report['source_files_unchanged'] = report['source_sha256_at_start'] == report['source_sha256_at_finish']
        report['passed'] &= report['source_files_unchanged'] and report['owned_workers_reaped'] and report['worker_exit_codes'] == [0, 0]
        (output/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('passed', 'error', 'mode', 'human_count', 'elapsed_seconds', 'ready_ack_ms', 'ping_ms', 'max_loop_interval_ms', 'ready_to_bootstrap_ms', 'read_bytes', 'matched_native_replay_frames', 'worker_exit_codes') if key in report}))
    return 0 if report['passed'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mode', type=int, choices=(1, 2, 5), required=True)
    parser.add_argument('--humans', type=int, required=True)
    parser.add_argument('--read-load', type=Path, help='read up to 512 MiB of one private local asset during launch')
    args = parser.parse_args()
    args.assets, args.output = args.assets.resolve(), args.output.resolve()
    require(os.name == 'nt' and args.output.is_relative_to(ROOT/'local'),
            'bounded Windows/ignored evidence probe required')
    require(1 <= args.humans <= len(q.MODES[args.mode][1]) and args.humans < q.MODES[args.mode][0],
            'probe requires a supported human group and at least one server bot')
    if args.read_load:
        require(args.read_load.resolve().is_relative_to(ROOT/'local') and args.read_load.is_file(),
                'choose a regular file under local')
    return asyncio.run(run(args))


if __name__ == '__main__': raise SystemExit(main())
