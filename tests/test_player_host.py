"""Community queue through two independent launcher sessions on local TLS."""
import asyncio
import hashlib
import json
import struct
import os
from pathlib import Path
import secrets
import shutil
import socket
import ssl
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from client_patch.transport import bridge
from server import admission, community_protocol as c, protocol as p, tls_transport as tls
from server import player_host as ph, public_protocol as q
from server import host
from server.worker_client import SimulationWorker
from tests.test_dedicated_server import TestPeer, wait_until
from tests import test_community
from server import command_scheduling as cs
from tests.test_dedicated_server import DedicatedFixture
from server.protobuf_wire import get_uint, field_bytes, field_uint
from server.game_data import encode_player_input
from tests.test_public_matchmaking import TeamFixture
from tests.test_tls_transport import generate_test_pki


class PlayerHosting(TeamFixture):
    async def connect_player(self):
        token = 'ba1_' + secrets.token_urlsafe(32)
        profile = admission.rc_player_id(token)
        remote = bridge.Remote('127.0.0.1', self.address[1], tls.rc_client_context('127.0.0.1'), profile, token)
        reader = asyncio.StreamReader()
        ready = asyncio.Event()

        async def send(kind, identity, data=b''):
            if kind == bridge.READY:
                ready.set()
            elif kind == bridge.DATA:
                reader.feed_data(data)
            else:
                reader.feed_eof()

        owner = bridge.Bridge(None, None, remote, version=2, game_directory=self.game_dir)
        owner.send = send
        session = bridge.Session(owner, 1)
        self.addAsyncCleanup(session.close)
        await asyncio.wait_for(ready.wait(), 5)

        def write(data):
            session.enqueue(data[:2])
            session.enqueue(data[2:])

        writer = SimpleNamespace(write=write, drain=lambda: asyncio.sleep(0),
                                 close=session.task.cancel, wait_closed=session.close)
        peer = TestPeer(reader, writer)
        peer.profile, peer.request, peer.session = profile, 0, session
        self.clients.append(peer)
        await peer.send(c.HELLO, c.hello(profile, 'Player ' + profile[2:8]))
        data = c.Reader(await peer.receive(c.WELCOME))
        data.number('H')
        data.number('H')
        self.assertEqual(data.key(), profile)
        peer.deck = data.deck()
        return peer

    async def start_coordinator(self, pki):
        config = json.loads(Path(host.__file__).with_name('host-config.example.json').read_text())
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        config.update(schema=2, listen_host='127.0.0.1', listen_port=port, access_mode='rc-open',
                      dashboard_port=0, assets_directory='assets', data_directory='relay-data',
                      credential_directory=None, certificate_file=str(pki['cert']), private_key_file=str(pki['key']))
        path = self.folder / 'host.json'
        path.write_text(json.dumps(config))
        ready = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(host.run(host.load_config(path), player_hosting=True,
                                           package_version=p.PACKAGE_VERSION, on_server=ready.set_result))
        self.coordinator_task = task
        await asyncio.wait([ready, task], return_when=asyncio.FIRST_COMPLETED, timeout=20)
        if task.done():
            await task
        self.server = ready.result()
        self.address = ('127.0.0.1', port)
        self.template = self.server.template
        self.public = self.server.community.public

    async def asyncTearDown(self):
        if hasattr(self, 'coordinator_task'):
            self.coordinator_task.cancel()
            await asyncio.gather(self.coordinator_task, return_exceptions=True)
            self.server = None
        await super().asyncTearDown()

    async def run_pair(self, native=False, disconnect=False, custom=False, ai=False):
        self.game_dir = self.folder
        if native:
            root = Path(os.environ['BA_WORKER_TEST_ASSETS'])
            self.game_dir = Path(os.environ['BA_PLAYER_TEST_GAME']).resolve()
            await asyncio.to_thread(shutil.copytree, root, self.folder / 'assets',
                                    ignore=shutil.ignore_patterns('*.dll', '*.exe'))
        else:
            create = SimulationWorker.create

            async def synthetic(data, dll, *, state_mode, working_directory):
                worker = await create(data, _test_backend=True, state_mode=state_mode,
                                      working_directory=working_directory)
                self.workers.append(worker)
                return worker
            self.enterContext(patch.object(SimulationWorker, 'create', synthetic))

        pki = await asyncio.to_thread(generate_test_pki, self.folder / 'pki')
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pki['cert'].read_text())).hexdigest()
        self.enterContext(patch.dict(os.environ, BA_PLAYER_HOST_CERT_SHA256=pin))
        if native:
            await self.start_coordinator(pki)
        else:
            await self.start_public(player_hosting=True, tls_context=tls.load_server_context(pki['cert'], pki['key']),
                                    admission=admission.AdmissionController(None, rc_open=True),
                                    sim_factory=lambda *_: self.fail('relay spawned simulation'))
        peers = [await self.connect_player(), await self.connect_player()]
        if custom:
            lobby = await test_community.CommunityTests.invite_pair(self, *peers)
            room = await test_community.CommunityTests.start_pair(self, lobby, peers)
            self.assertEqual(sum(peer.session.host.worker is not None for peer in peers), 1)
            for number in range(6):
                await DedicatedFixture.advance(self, peers, number)
            await peers[0].close()
            await wait_until(lambda: room.state == 'closed')
            return
        for peer in peers:
            if ai:
                await peer.send(cs.NEGOTIATE, bytes([cs.PUBLIC_NEGOTIATION_VERSION]))
                self.assertEqual(await peer.receive(cs.ACK), bytes([cs.PUBLIC_NEGOTIATION_VERSION]))
            await self.queue(peer, mode=5 if ai else 1)
        room = await self.accept(peers)
        host = next(peer for peer in peers if peer.slot == room.sim.slot)
        guest = next(peer for peer in peers if peer != host)
        worker = host.session.host.worker
        self.assertIsNotNone(worker)
        self.assertIsNone(guest.session.host.worker)
        if ai:
            self.assertTrue(room.command_scheduling)
            self.assertEqual(set(room.bots), {1, 3})
            self.assertEqual(worker.ai_info['bots'], {str(i): b.profile_id for i,b in room.bots.items()})
            await self.play_frames(room, peers, count=0)
            for peer in peers:
                slot = peer.slot
                army = room.match.armies_by_slot[slot]
                join = field_uint(1, slot) + field_bytes(2, room.match.deck_messages_by_slot[slot])
                for target, source in ((3, 5), (4, 6)):
                    if value := get_uint(army, source):
                        join += field_uint(target, value)
                body = encode_player_input(room.match.identities_by_slot[slot], [field_bytes(3, join)])
                await peer.send(cs.BATCH, cs.batch(room.match_id, 1, body))
            for number in range(40):
                frames = [await peer.receive(q.FRAME) for peer in peers]
                self.assertEqual(frames[0], frames[1])
                frame, inputs = q.decode_frame(frames[0], 4)
                self.assertEqual(frame, number)
                self.assertEqual(set(inputs), room.slots)
                for peer in peers:
                    if not number:
                        await peer.send(cs.READY, cs.ready(room.match_id))
                    await peer.send(cs.HEARTBEAT, cs.heartbeat(room.match_id, number))
            await guest.close()
            await wait_until(lambda: room.state == 'closed' and worker.process.poll() is not None)
            return
        if disconnect:
            await self.play_frames(room, peers, count=3)
            await host.close()
            await wait_until(lambda: room.state == 'closed' and worker.process.poll() is not None)
            self.assertFalse(guest.session.task.done())
            return
        if not native:
            await worker._test_control('complete_next_step')
            await self.play_frames(room, peers, count=1)
            # Hold acknowledgements until several submissions are in flight.
            original = host.session.host.handle
            gate = asyncio.Event()

            async def delayed(kind, body):
                await gate.wait()
                return await original(kind, body)
            host.session.host.handle = delayed
            for number in range(1, 5):
                for peer in peers:
                    await peer.send(p.INPUT, struct.pack('<I', number))
            await wait_until(lambda: len(room.sim.inflight) == 4)
            for peer in peers:
                self.assertEqual(sum(k == q.FRAME for k, _ in peer.observed), 1)
            gate.set()
            for number in range(1, 20):
                if number >= 5:
                    for peer in peers:
                        await peer.send(p.INPUT, struct.pack('<I', number))
                frames = [await peer.receive(q.FRAME) for peer in peers]
                self.assertEqual(frames[0], frames[1])
                self.assertEqual(q.decode_frame(frames[0], 2)[0], number)
            results = [await peer.receive(p.MATCH_END) for peer in peers]
            self.assertEqual(results[0], results[1])
            self.assertEqual(json.loads(results[0])['result']['winning_alliance'], 1)
            await wait_until(lambda: worker.process.poll() is not None)
            self.assertTrue(all(not peer.session.task.done() for peer in peers))
            return
        from tools.verify_worker_rooms import Verification
        await self.play_frames(room, peers, count=0)
        view = SimpleNamespace(last_state={})
        session = dict(room=room, worker=view)
        for number in range(200):
            if number:
                view.last_state['entities'] = worker.last_state['ownership']
            inputs = Verification.inputs(self, session, number, surrender=number == 140)
            for peer in peers:
                await peer.send(p.INPUT, struct.pack('<I', number) + inputs[peer.slot])
            frames = [await peer.receive(q.FRAME) for peer in peers]
            self.assertEqual(frames[0], frames[1])
            self.assertEqual(q.decode_frame(frames[0], 2)[0], number)
            if room.result is not None and number >= room.result_frame + 19:
                break
        self.assertIsNotNone(room.result, worker.last_state['game_state'])
        results = [await peer.receive(p.MATCH_END) for peer in peers]
        self.assertEqual(results[0], results[1])
        outcome = json.loads(results[0])['result']
        self.assertEqual(outcome, worker.last_state['game_state'])
        self.assertEqual(outcome['game_over_frame'], 140)
        self.assertEqual(outcome['winning_alliance'], room.template.alliances[1])
        self.assertEqual(outcome['army_conceded_flag'], 1)
        await wait_until(lambda: worker.process.poll() is not None)

    async def test_custom(self):
        await self.run_pair(custom=True)

    async def test_disconnect(self):
        await self.run_pair(disconnect=True)

    async def test_automatic_election(self):
        await self.run_pair()

    @unittest.skipUnless(os.getenv('BA_RUN_NATIVE_WORKER_TESTS') == '1' and os.getenv('BA_PLAYER_TEST_GAME'),
                         'requires local game and original assets')
    async def test_native(self):
        await self.run_pair(native=True)

    @unittest.skipUnless(os.getenv('BA_RUN_NATIVE_WORKER_TESTS') == '1' and os.getenv('BA_PLAYER_TEST_GAME'),
                         'requires local game and original assets')
    async def test_native_2vai(self):
        await self.run_pair(native=True, ai=True)

    def test_ai_missing_group_type_validates_each_owned_type(self):
        from server.player_ai import validation_action
        from server.protobuf_wire import field_packed_uint, get_bytes
        room = SimpleNamespace(entity_history={7: (1, 42), 8: (1, 35), 9: (0, 42)},
                               validation=SimpleNamespace(players={1: SimpleNamespace(army_id=1)}))
        def execute(ids):
            group = field_uint(2, 17) + field_packed_uint(3, ids)
            return field_bytes(1, field_bytes(1, group) + field_bytes(3, field_bytes(3, b'')))
        original = execute([7])
        checked = validation_action(room, 1, original)
        self.assertEqual(get_uint(get_bytes(get_bytes(checked, 1), 1), 1), 42)
        self.assertEqual(original, execute([7]))
        from server.game_data import InputValidation, InputError
        from server.protobuf_wire import get_repeated_bytes, get_repeated_uint
        mixed = execute([7, 8])
        checked = validation_action(room, 1, mixed)
        groups = get_repeated_bytes(get_bytes(checked, 1), 1)
        self.assertEqual([(get_uint(g, 1), list(get_repeated_uint(g, 3))) for g in groups],
                         [(42, [7]), (35, [8])])
        self.assertEqual(mixed, execute([7, 8]))
        validation = room.validation
        validation.template = SimpleNamespace(entity_abilities={42: {17}, 35: {17}},
            catalog={i: {'deck_slot_flags': 1} for i in (42, 35)}, build_ability_slots={})
        validation.match = SimpleNamespace(decks_by_slot={1: (42, 35)})
        validation.entity_lookup = room.entity_history.get
        payload = get_bytes(checked, 1)
        self.assertEqual(InputValidation._execute(validation, 1, payload), payload)
        with self.assertRaises(InputError):
            duplicate = validation_action(room, 1, execute([7, 8, 7]))
            InputValidation._execute(validation, 1, get_bytes(duplicate, 1))
        validation.template.entity_abilities[35] = set()
        with self.assertRaises(InputError):
            InputValidation._execute(validation, 1, payload)
        for ids in ([], [7, 9], [7, 15], [9], [15]):
            with self.assertRaises(p.ProtocolError):
                validation_action(room, 1, execute(ids))

    def test_relay_refuses_missing_loadout_catalog(self):
        cfg = SimpleNamespace(wine_worker=None, assets_directory=self.folder)
        with patch.object(host, 'verify_assets', return_value={'files': {'bot-catalog.json': 'test'}}):
            with self.assertRaisesRegex(host.ConfigurationError, 'cosmetics'):
                host.prepare(cfg, player_hosting=True)

    def test_pin_scoped_to_community_endpoint(self):
        with patch.dict(os.environ, BA_PLAYER_HOST_CERT_SHA256=''):
            self.assertEqual(bridge.player_host_pin(SimpleNamespace(host='be.sendsignal.cc', port=47623)),
                             bridge.COMMUNITY_CERT)
            self.assertIsNone(bridge.player_host_pin(SimpleNamespace(host='localhost', port=47623)))
            self.assertIsNone(bridge.player_host_pin(SimpleNamespace(host='be.sendsignal.cc', port=47624)))

    async def test_no_player_host_avoids_fallback(self):
        await self.start_public(player_hosting=True)
        peers = [await self.online('first'), await self.online('second')]
        for peer in peers:
            await self.queue(peer)
        self.assertFalse(self.public.offers)
        self.assertFalse(self.public.entries)
        await self.queue(peers[0], ticket=2)
        self.advance(31)
        self.assertEqual(self.offer(peers[0]).phase, q.OFFERED)
        await self.public_command(peers[0], q.CANCEL)
        self.assertFalse(self.public.entries)
        self.assertFalse(self.workers)

    async def test_host_reports_bound_to_job_and_tick(self):
        peer = SimpleNamespace(can_host=True, closed=False, host_job=None, feedback_ms=1,
                               send=lambda *args: None)
        room = SimpleNamespace(bots={}, peers={0: peer}, match=SimpleNamespace(raw_game_data=b'test'),
                               template=self.template, entity_history={}, state='running',
                               event=lambda *args, **kwargs: None)
        job = ph.PlayerSimulation(room)
        job.submit(0, b'input', q.FRAME, b'body')
        valid = ph.GAME.pack(0, -1, 31, 0, 0)
        header = ph.HEADER.pack(job.token, 0)
        for bad in (ph.HEADER.pack(bytes(16), 0) + valid, ph.HEADER.pack(job.token, 1) + valid,
                    header + valid + b'x', header + ph.GAME.pack(1, 40, 1, 0, 0)):
            with self.assertRaises(p.ProtocolError):
                job.receive(bad)
        self.assertEqual(len(job.inflight), 1)
        await job.close()
        self.assertIsNone(peer.host_job)

    def test_election(self):
        def peer(ms, capable=True):
            return SimpleNamespace(feedback_ms=ms, can_host=capable, closed=False, host_job=None)
        self.assertEqual(ph.elect({0: peer(1, False), 1: peer(30), 2: peer(10)}), 2)
        self.assertEqual(ph.elect({1: peer(None), 0: peer(None)}), 0)
        with self.assertRaises(p.ProtocolError):
            ph.elect({0: peer(10, False)})
