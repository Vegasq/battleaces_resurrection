"""Two native UI clients: invite, Start, real simulation, results, same-lobby rematch.

Explicit automation flags concede at a bounded frame and invoke native Continue.
This does not establish manual visual acceptance or native Quit behavior.
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import time
import traceback
import uuid

from client_patch.transport.launcher import verify_game
from client_patch.transport import bridge, client, launcher, rc_setup
from server.admission import AdmissionController
from server.credentials import AuthenticationError
from server import tls_transport as tls
from server.assets import verify_assets
from server.cosmetics import CosmeticCatalog
from server import loadout_protocol
from server.dedicated_server import Audit, DedicatedServer
from server.game_data import GameTemplate
from server.profiles import ProfileStore
from server.worker_client import SimulationWorker, _WindowsJob
from server import community_protocol as wire
from server.community import Rejected
from tools.run_secure_match import read_native_log
from tools.verify_custom_lobby import require, source_hashes as core_hashes
from tools import match_loading_evidence
from tools import verify_unified_startup as startup_probe
from tools import custom_wait_evidence
from tools.verify_packaged_play import job_accounting
from tests.test_tls_transport import generate_test_pki, remove_test_pki

ROOT = Path(__file__).resolve().parents[1]
PASSED = 'COMMUNITY MATCH SMOKE passed: two native Start/result/Continue cycles; same lobby, presence retained, seat=-1'


def source_hashes():
    result = core_hashes()
    result['tools/verify_custom_match.py'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    result['tools/run_secure_match.py'] = hashlib.sha256((ROOT / 'tools/run_secure_match.py').read_bytes()).hexdigest()
    result['tools/match_loading_evidence.py'] = hashlib.sha256(Path(match_loading_evidence.__file__).read_bytes()).hexdigest()
    result['tools/verify_unified_startup.py'] = hashlib.sha256(Path(startup_probe.__file__).read_bytes()).hexdigest()
    result['tools/custom_wait_evidence.py'] = hashlib.sha256(Path(custom_wait_evidence.__file__).read_bytes()).hexdigest()
    result['tools/verify_packaged_play.py'] = hashlib.sha256((ROOT/'tools/verify_packaged_play.py').read_bytes()).hexdigest()
    for path in (ROOT / 'client_patch/transport').glob('*.py'):
        result[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def team_starts(folder):
    """Compare each authored core with both alliance views of frame zero."""
    import gzip
    import math
    from server.native_simulation import canonical_snapshot
    from server.protobuf_wire import get_bytes, get_repeated_bytes, get_uint, signed64
    from tools.map_template import FIXED_SCALE

    expected = {}
    for action in get_repeated_bytes(gzip.decompress((folder / 'bootstrap.pb.gz').read_bytes()), 2):
        spawn = get_bytes(action, 2)
        if not spawn or get_uint(spawn, 1) != 3:  # Core
            continue
        seat = get_uint(spawn, 2)
        require(seat not in expected, 'duplicate team core')
        point = get_bytes(spawn, 3, required=True)
        expected[seat] = tuple(signed64(get_uint(point, axis)) / FIXED_SCALE for axis in (1, 2, 3))
    require(set(expected) == set(range(4)) and len(set(expected.values())) == 4, 'missing or overlapping cores')
    for seat, point in expected.items():
        require(math.dist(point, expected[seat ^ 2]) < min(math.dist(point, expected[i])
                for i in (seat ^ 1, seat ^ 3)), 'nearest core belongs to the other team')
    for viewer in (0, 1):
        data = (folder / 'snapshots' / f'00000000-{viewer}.bin').read_bytes()
        state = canonical_snapshot(data, viewer, include_entities=True)
        require(state['frame'] == 0 and state['local_alliance'] == viewer, 'wrong starting snapshot')
        cores = [entity for entity in state['entities'] if entity['type'] == 3]
        require(len(cores) == 4 and {e['army'] for e in cores} == set(expected), 'starting army missing a core')
        for entity in cores:
            require(math.dist(entity['position'], expected[entity['army']]) < .001, 'core outside authored start')
    return expected


def remote_cosmetic_snapshots(log, catalog, profile, army):
    """Bind each native full-map readback to its preceding match/army proof."""
    rows, pending, seen = [], None, set()
    for line in log.splitlines():
        marker = 'REMOTE COSMETICS SimPlayer passed: '
        if marker in line:
            match = re.search(r'REMOTE COSMETICS SimPlayer passed: match=([0-9a-f]{32}) army=(\d+) '
                              r'portrait=(\d+) banner=(\d+) slots=17 orderedDeck=1 completeMap=1$', line)
            require(match and pending is None, 'native cosmetic match proof is malformed or lacks its snapshot')
            match_id, seat, portrait, banner = match.groups()
            require(int(seat) == army and match_id not in seen, 'native cosmetic match/army identity repeats or differs')
            pending = (match_id, int(portrait), int(banner))
        elif 'REMOTE COSMETICS frozen snapshot: ' in line:
            require(pending is not None, 'native cosmetic snapshot lacks its match proof')
            value = json.loads(line.split('REMOTE COSMETICS frozen snapshot: ', 1)[1])
            require(isinstance(value, dict) and value.get('schema') == 1 and value.get('build') == 37822 and
                    value.get('profile') == profile and value.get('catalog_sha256') == catalog.sha256,
                    'native cosmetic snapshot belongs to another profile/catalog/build')
            selection = catalog.validate_selection(value['slots'])
            require((selection.portrait, selection.banner) == pending[1:], 'native cosmetic proof and snapshot identity differ')
            rows.append((pending[0], selection));seen.add(pending[0]);pending = None
    require(pending is None, 'native cosmetic match proof lacks its final snapshot')
    return rows


async def scripted_opponent(remote):
    """A real admitted human-protocol seat with no player orders."""
    import struct
    from server import protocol as p, public_protocol as q
    from server.admission import authenticate_client

    reader, writer = await remote.connect()
    request = ready = 0
    match = None

    async def send(kind, payload):
        writer.write(p.encode(kind, payload))
        await writer.drain()

    async def command(kind, payload):
        nonlocal request
        request += 1
        await send(kind, struct.pack('<I', request) + payload)

    try:
        require(await authenticate_client(reader, writer, remote.token) == remote.player_id,
                'scripted player was not authenticated')
        await send(wire.HELLO, wire.hello(remote.player_id, 'Opponent ' + remote.player_id[-4:],
                                          client_revision=wire.TEAM_REVISION))
        while True:
            kind, body = await p.receive(reader)
            if kind == wire.INVITATION and body[0] == wire.PENDING:
                await command(wire.REPLY, p.encode_string(wire.Reader(body[5:]).key()) + bytes([1]))
            elif kind == wire.ACK:
                require(body[5] == 1, 'scripted opponent lobby action was rejected')
            elif kind == wire.LOBBY:
                lobby = wire.Reader(body)
                lobby.number('Q')
                phase, epoch = lobby.number('B'), lobby.number('I')
                if phase == wire.STARTING and epoch > ready:
                    ready = epoch
                    await command(wire.READY, p.encode_string(lobby.key()) + struct.pack('<IB', epoch, 1))
            elif kind == wire.TEAM_WELCOME:
                require(body[0] == 2 and body[1] in (1, 3), 'scripted opponent assigned wrong team')
            elif kind == p.MATCH_INFO:
                match = body.decode('ascii')
            elif kind == p.BOOTSTRAP:
                await send(p.LOADED, hashlib.sha256(body).digest())
            elif kind == p.START:
                await send(p.INPUT, struct.pack('<I', 0))
            elif kind == q.FRAME:
                frame, _ = q.decode_frame(body, 4)
                await send(p.INPUT, struct.pack('<I', frame + 1))
            elif kind == p.MATCH_END:
                require(match and json.loads(body)['match'] == match, 'scripted opponent result mismatch')
                await command(wire.RETURN, p.encode_string(match))
                match = None
            elif kind in (wire.ABORTED, p.ERROR):
                raise AssertionError('scripted opponent lost the match session')
    finally:
        writer.close()
        await writer.wait_closed()



async def run(args):
    require(os.name == 'nt', 'Windows game runtime required')
    rc_open = getattr(args, 'rc_open', False)
    require(not rc_open or args.unified, 'RC transport requires the unified client')
    game, assets, output = args.game.resolve(), args.assets.resolve(), args.output.resolve()
    require(output.is_relative_to(ROOT / 'local'), 'evidence must be under ignored local/')
    require(not args.ordinary_player or (args.unified and game.is_relative_to(ROOT/'local') and
            args.cosmetics_selection and args.shared_settings),
            'ordinary Custom qualification requires owned unified game, complete cosmetic seed and shared-settings baseline')
    verify_game(game, community=True, bridge_version=2 if args.unified else 1, unified=args.unified,
                player_features=args.ordinary_player); verify_assets(assets)
    manifest = json.loads((game / '.battleaces-resurrection/patch-manifest.json').read_text())
    require(manifest.get('community', {}).get('native_scope') == 'custom-match-prototype',
            'install current experimental match patch into an isolated copy')
    if args.loading_ui: require(manifest.get('ui', {}).get('match_loading'), 'loading UI helper required')
    hold_open=getattr(args,'hold_open',False)
    require(not hold_open or (args.ordinary_player and args.scenario in ('normal','duplicates-deck')),
            'ready Custom hold requires ordinary full-loadout human control')
    if hold_open:require(b'BA_RESURRECTION_CUSTOM_OPEN_HOLD_V2' in (game/'BattleAcesOffline.dll').read_bytes(),
                        'install the explicit ready-lobby hold diagnostic helper')
    output.mkdir(parents=True, exist_ok=False)
    (game / 'investigation/runtime').mkdir(parents=True, exist_ok=True)
    template = GameTemplate.load(assets / 'map-1v1.pb.gz', catalog_path=assets / 'unit-catalog.json',
                                 descriptors_path=assets / 'descriptors')
    cosmetic_book = CosmeticCatalog(assets) if args.cosmetics_selection else None
    cosmetic_seeds, cosmetic_profiles, frozen_matches = [], [], []
    hold_samples,human_rosters,worker_requests=[],[],[]
    if cosmetic_book:
        require(args.unified and game.is_relative_to(ROOT/'local'), 'full cosmetic proof requires a disposable unified client')
        seed=json.loads(args.cosmetics_selection.read_bytes())
        seed=seed.get('state', seed)
        require(seed['catalog_sha256']==cosmetic_book.sha256, 'native seed/catalog mismatch')
        cosmetic_seeds=[cosmetic_book.validate_selection(seed['slots']), cosmetic_book.normalize_local()]
        folder=game/'.battleaces-resurrection/profiles';folder.mkdir(parents=True,exist_ok=True)
        prefix='cosmeticstest_'+secrets.token_hex(6)
        for index, selected in enumerate(cosmetic_seeds):
            key=prefix+'_'+str(index);cosmetic_profiles.append(key)
            value=dict(schema=1,build=37822,profile=key,catalog_sha256=selected.catalog_sha256,slots=selected.slots)
            with (folder/(key+'.cosmetics.json')).open('xb') as stream:
                stream.write((json.dumps(value,separators=(',',':'))+'\n').encode('ascii'))
    audit, events, processes, timers, workers, commands = Audit(output), [], [], [], [], []
    bridges, writers, jobs, authenticated = [], [], [], []
    four = getattr(args, 'four_seats', False)
    participants = 4 if four else 2
    opponents = []
    test_players = [('p_' + secrets.token_hex(16), 'ba1_' + secrets.token_urlsafe(32)) for _ in range(participants)]
    class Store:
        def authenticate(self, token):
            for player, expected in test_players:
                if secrets.compare_digest(token, expected):
                    authenticated.append(player)
                    return player
            raise AuthenticationError()
    pki_folder = output / 'ephemeral-pki'
    if rc_open:
        from server.rc_host import generate_certificate
        pki_folder.mkdir()
        certificate, key = generate_certificate()
        pki = dict(cert=pki_folder/'server.pem', key=pki_folder/'server.key')
        pki['cert'].write_bytes(certificate); pki['key'].write_bytes(key)
    else:
        pki = generate_test_pki(pki_folder) if args.unified else None
    gate = AdmissionController(None if rc_open else Store(), rc_open=rc_open) if pki else None
    if rc_open:
        original_authenticate = gate.authenticate
        async def record_authenticate(reader, writer):
            identity = await original_authenticate(reader, writer)
            authenticated.append(identity)
            return identity
        gate.authenticate = record_authenticate
    secure = dict(tls_context=tls.load_server_context(pki['cert'], pki['key']),
                  admission=gate) if pki else {}
    process_ticks = {}
    clock = ctypes.WinDLL('kernel32').GetTickCount64
    clock.restype = ctypes.c_ulonglong
    report = dict(passed=False, utc=datetime.now(timezone.utc).isoformat(),
        scope='Automated original native UI actions; real simulation; two same-lobby matches; no manual visual/native Quit qualification',
        source_sha256_at_start=source_hashes(), game_pids=[], client_arguments=[], client_start_ticks=[],
        ordinary_player=args.ordinary_player, ordinary_player_base_arguments=[])
    report['rc_open'] = rc_open
    if args.shared_settings:
        report['shared_settings_before'] = startup_probe.shared_state(args.shared_settings.resolve())
    started = time.monotonic()
    team_setup = getattr(args, 'coop', False) and args.scenario == 'setup-abort'
    aborted_scenario = not team_setup and args.scenario in ('setup-abort', 'running-abort', 'loading-abort')
    require(not args.late_guest_probe or aborted_scenario, 'late guest probe requires an abort/recovery scenario')
    if args.late_guest_probe:
        require(b'COMMUNITY MATCH SMOKE guest result observer armed from accepted match:' in (game/'BattleAcesOffline.dll').read_bytes(),
                'late guest probe requires the current diagnostic observer helper')
    injected = False
    stale_match, old_abort_sent, return_abort_sent = None, False, False

    def observe(event, **fields):
        events.append(dict(event=event, **fields)); audit(event, **fields)
        if event=='match_created' and cosmetic_book:
            match=server.rooms[fields['room']].match
            frozen_matches.append(dict(match=fields['match'],cosmetics={slot:dict(catalog_sha256=value.catalog_sha256,slots=value.slots)
                                   for slot,value in match.cosmetics_by_slot.items()}))
        if event=='match_created' and hold_open:
            room=server.rooms[fields['room']]
            human_rosters.append(dict(match=fields['match'],mode=room.mode,
                players=[dict(slot=p.slot,army_id=p.army_id,name=p.name,ai_profile_id=p.ai_profile_id,
                              profile=room.peers[p.slot].profile_id) for p in room.match.roster]))

    async def factory(data):
        nonlocal injected
        if args.scenario == 'setup-abort' and not injected:
            injected = True
            raise RuntimeError('qualification: worker setup failure before bootstrap')
        if hold_open:worker_requests.append(time.perf_counter_ns())
        worker = await SimulationWorker.create(data, assets / 'Simulation.dll', working_directory=output)
        workers.append(worker)
        return worker

    custom_maps = {}
    if getattr(args, 'custom_maps', False):
        require(args.unified and args.scenario == 'normal', 'custom map check requires normal unified scenario')
        from server.custom_maps import load_custom_maps
        custom_maps = load_custom_maps(assets, template, args.custom_maps)
        require(custom_maps, 'missing custom map templates')
    team = getattr(args, 'coop', False) or four
    require(not four or (not rc_open and not args.coop), 'four-seat check requires private TLS and no co-op flag')
    migrate = getattr(args, 'host_leave', False)
    rejoin = migrate or getattr(args, 'rejoin', False)
    host_departed = asyncio.Event()
    require(not rejoin or (team and not four and args.scenario == 'normal'), 'rejoin requires normal co-op')
    team_options = {}
    if team:
        require(args.unified and (args.scenario == 'normal' or team_setup) and game.is_relative_to(ROOT/'local')
                and not (hold_open or custom_maps or cosmetic_book), 'co-op requires a disposable unified pair')
        from server.ai_rules import RuleBook
        from server.worker_ai import AISetup
        from server.bot_catalog import BotCatalog
        templates = {mode: GameTemplate.load(assets/filename, catalog_path=assets/'unit-catalog.json',
                     descriptors_path=assets/'descriptors') for mode, filename in
                     ((1, 'map-1v1.pb.gz'), (2, 'map-2v2.pb.gz'), (5, 'map-2vai.pb.gz'))}
        templates[1]=template
        catalog = BotCatalog(assets, template=templates[1], rules=RuleBook(assets))
        async def ai_factory(data,bots):
            nonlocal injected
            if team_setup and not injected:
                injected = True
                raise RuntimeError('qualification: co-op worker refused before bootstrap')
            worker = await SimulationWorker.create(data, assets/'Simulation.dll', working_directory=output, ai=AISetup(assets,bots))
            workers.append(worker)
            return worker
        team_options.update(templates=templates, ai_factory=ai_factory, bot_catalog=catalog)
    server = DedicatedServer(template, ProfileStore(output / 'profiles', template, catalog=cosmetic_book), audit=observe,
        sim_factory=factory, data_dir=output, lobby_timeout=300, custom_maps=custom_maps, **team_options, **secure)
    original_send = server.community.send
    held = {}

    def release_abort_tail(peer):
        for kind, payload in held.pop(peer.connection, []):
            original_send(peer, kind, payload)

    def send(peer, kind, payload):
        if peer.connection in held:
            held[peer.connection].append((kind, payload))
            return
        if aborted_scenario and kind == wire.ABORTED:
            # Duplicate decision, then a distinct read containing ordered Results.
            original_send(peer, kind, payload)
            original_send(peer, kind, payload)
            held[peer.connection] = []
            timers.append(asyncio.get_running_loop().call_later(.6, release_abort_tail, peer))
            return
        if kind == wire.ACK and len(payload) >= 5 and payload[4] in (wire.START, wire.READY):
            timers.append(asyncio.get_running_loop().call_later(.35, original_send, peer, kind, payload))
        else:
            original_send(peer, kind, payload)

    server.community.send = send
    original_apply = server.community.apply

    async def apply(session, kind, command, now):
        nonlocal injected, return_abort_sent
        record=dict(command)
        if hold_open:record['probe_perf_ns']=time.perf_counter_ns()
        if 'cosmetics' in record:
            value=record['cosmetics'];record['cosmetics']=dict(catalog_sha256=value.catalog_sha256,slots=value.slots)
        commands.append(dict(profile=session.peer.profile_id, kind=kind, **record))
        if migrate and kind == wire.READY and not injected:
            injected = True
            await asyncio.wait_for(host_departed.wait(), 8)
            now = time.monotonic()
        if not injected and ((args.scenario == 'reject' and kind == wire.START) or
                             (args.scenario == 'timeout' and kind == wire.READY)):
            injected = True
            if args.scenario == 'reject':
                raise Rejected('qualification: host start rejected')
            await asyncio.sleep(server.community.start_timeout + .5)
            now = time.monotonic()
        departure = migrate and kind == wire.LEAVE
        if departure:
            room = next(iter(server.community.lobbies.values()))
            require(room.phase == wire.STARTING and room.host == session.peer.profile_id == test_players[0][0],
                    'expected original host departure during READY')
        result = await original_apply(session, kind, command, now)
        if departure:
            require(room.phase == wire.OPEN and room.host == test_players[1][0] and not room.ready and room.epoch == 2,
                    'host migration retained stale ready state')
            host_departed.set()
        if args.scenario == 'stale-abort' and injected and kind == wire.RETURN and not return_abort_sent:
            return_abort_sent = True
            # The first client has reset local match state and sent RETURN, but
            # the other player has not yet returned. Keep its valid result safe.
            for current in server.community.sessions.values():
                original_send(current.peer, wire.ABORTED, wire.aborted(stale_match, 'qualification: stale while returning'))
        return result

    server.community.apply = apply
    try:
        address = await server.start('127.0.0.1', 0)
        (output / 'patch-manifest.json').write_text(json.dumps(manifest, indent=2))
        for index, role in enumerate(('host', 'guest')):
            native_profile = 'nativeprobe_'+uuid.uuid4().hex[:16]
            command = [str(game / 'Battle Aces.exe'), '-offline-lan',
                '-local-profile='+native_profile,
                f'-dedicated-server=127.0.0.1:{address[1]}', '-dedicated-community',
                f'-community-match-{role}-smoke', '-player-id=custom_' + uuid.uuid4().hex,
                '-player-name=' + ('Custom Host', 'Custom Guest')[index],
                '-lan-smoke', '-dedicated-surrender-smoke', '-dedicated-surrender-frame=160',
                '-screen-fullscreen', '0', '-screen-width', '960', '-screen-height', '540',
                '-logFile', str(output / f'game-{index}.log')]
            child = None
            if args.unified:
                settings = output / f'client-{index}.json'
                local = client.defaults(game)
                local['local_profile'] = native_profile
                local['display_name'] = ('Custom Host', 'Custom Guest')[index]
                if cosmetic_book: local['local_profile']=cosmetic_profiles[index]
                if custom_maps or (args.unified and game.is_relative_to(ROOT/'local') and not cosmetic_book):
                    folder = game / '.battleaces-resurrection/profiles' / local['local_profile']
                    folder.mkdir(parents=True, exist_ok=False)
                    (folder/'gameconfig-localuser.toml').write_text('[account]\nPlayIntroCinematic = false\n', encoding='ascii')
                settings.write_text(json.dumps(local), encoding='utf-8')
                config = client.prepare_settings(settings)
                parent, child = socket.socketpair(socket.AF_INET)
                parent.setblocking(False)
                reader, writer = await asyncio.open_connection(sock=parent)
                writers.append(writer)
                if rc_open:
                    local = {key: value for key, value in local.items() if key in rc_setup.KEYS}
                    local.update(schema=4, server_host='127.0.0.1', server_port=address[1])
                    settings.write_text(json.dumps(local), encoding='utf-8')
                    remote = rc_setup.Resolver(settings, game).read()
                    test_players[index] = (remote.player_id, remote.token)
                else:
                    remote = bridge.Remote('127.0.0.1', address[1], tls.load_client_context(pki['ca'], 'localhost'),
                                           *test_players[index])
                bridges.append(asyncio.create_task(bridge.Bridge(reader, writer, remote, version=2).run()))
                options = client.player_options() if args.ordinary_player else argparse.Namespace(
                    run_name=f'unified-custom-{index}', unified_experimental=True)
                command = launcher.game_arguments(config, None, child.fileno(), options)
                if args.ordinary_player:
                    require('-public-queue-experimental' in command and '-local-cosmetics-experimental' in command and
                            not any('smoke' in value or 'audit' in value or 'auto-' in value for value in command),
                            'ordinary Custom arguments omit features or contain diagnostics')
                    report['ordinary_player_base_arguments'].append(list(command))
                command[command.index('-logFile')+1] = str(output / f'game-{index}.log')
                command += [f'-community-match-{role}-smoke', '-lan-smoke',
                            '-dedicated-surrender-smoke', '-dedicated-surrender-frame=160']
            if team:
                command.append('-custom-teams-smoke')
                if migrate: command.append('-custom-host-leave-smoke')
                if rejoin: command.append('-custom-rejoin-smoke')
                if four: command.append('-custom-four-smoke')
                for option, setting in (('-screen-fullscreen','0'),('-screen-width','1280'),('-screen-height','720')):
                    if option in command:
                        command[command.index(option)+1]=setting
                    else:
                        command.extend([option,setting])
            if '-noaudio' not in command: command.append('-noaudio')
            if custom_maps:
                command[command.index('-screen-fullscreen') + 1] = '0'
                command.extend(['-screen-width', '1600', '-screen-height', '900', '-custom-map-smoke'])
            if args.scenario == 'duplicates-deck':
                command.extend(['-community-match-duplicate-smoke', '-community-match-deck-smoke'])
            if args.loading_ui: command.append('-match-loading-smoke')
            if args.late_guest_probe and role == 'guest': command.append('-community-match-late-guest-smoke')
            if cosmetic_book:
                if '-local-cosmetics-experimental' not in command: command.append('-local-cosmetics-experimental')
                command.extend(['-community-cosmetics-smoke','-human-cosmetics-smoke'])
            if hold_open and role=='host':command.append('-community-match-hold-open-smoke')
            startup = subprocess.STARTUPINFO(); startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW; startup.wShowWindow = 4 if args.visible else 0
            if child is not None:
                startup.lpAttributeList = {'handle_list': [child.fileno()]}
                child.set_inheritable(True)
            launch_tick = clock()
            try:
                processes.append(subprocess.Popen(command, cwd=game, startupinfo=startup,
                    creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True))
            finally:
                if child is not None: child.set_inheritable(False);child.close()
            jobs.append(_WindowsJob(processes[-1].pid))
            process_ticks[processes[-1].pid] = launch_tick
            report['client_start_ticks'].append(launch_tick)
            report['game_pids'].append(processes[-1].pid); report['client_arguments'].append(command)
        (output / 'processes.json').write_text(json.dumps(report, indent=2))
        deadline = time.monotonic() + args.timeout
        while True:
            require(all(p.poll() is None for p in processes), 'native client exited before custom match verification')
            require(not any(task.done() for task in bridges), 'private bridge exited before native completion')
            logs = [read_native_log(game, p.pid, since_tick=process_ticks[p.pid]) for p in processes]
            require(not any('Offline loop stopped in ' in log for log in logs), 'native custom match adapter failed; inspect retained logs')
            require(not any(marker in log for log in logs for marker in
                ('Client lifecycle invariant failed:', 'Local menu initialization failed:')),
                'unified lifecycle failed; inspect retained logs')
            if four and not opponents and any(len(room.members)==2 for room in server.community.lobbies.values()):
                for player, token in test_players[2:]:
                    connection = bridge.Remote('127.0.0.1', address[1], tls.load_client_context(pki['ca'], 'localhost'),
                                               player, token)
                    opponents.append(asyncio.create_task(scripted_opponent(connection)))
            for task in opponents:
                if task.done(): task.result()
            if team:
                require(all('Client optional connection unavailable' not in log for log in logs),
                        'co-op transport failure')
            if hold_open and 'COMMUNITY OPEN HOLD waiting:' in logs[0] and 'COMMUNITY OPEN HOLD released:' not in logs[0] and not any(c['kind']==wire.START for c in commands):
                require(len(server.community.lobbies)==1,'waiting Custom lobby disappeared or duplicated')
                waiting_lobby=next(iter(server.community.lobbies.values()))
                sample=dict(perf_ns=time.perf_counter_ns(),lobby=waiting_lobby.id,phase=waiting_lobby.phase,
                    epoch=waiting_lobby.epoch,members=list(waiting_lobby.members),room=waiting_lobby.room is not None,
                    workers=len(workers),public_entries=len(server.community.public.entries),public_offers=len(server.community.public.offers))
                require(sample['phase']==wire.OPEN and sample['epoch']==0 and sample['members']==[test_players[0][0]] and
                        not sample['room'] and sample['workers']==sample['public_entries']==sample['public_offers']==0,
                        'waiting human Custom lobby incorrectly started or acquired a public queue')
                hold_samples.append(sample)
            if args.scenario == 'stale-abort':
                if not injected and all('COMMUNITY MATCH SMOKE native result ready;' in log for log in logs):
                    injected = True
                    lobby = next(iter(server.community.lobbies.values()))
                    stale_match = lobby.match_id
                    for session in server.community.sessions.values():
                        original_send(session.peer, wire.ABORTED, wire.aborted(stale_match, 'qualification: stale after valid result'))
                elif injected and not old_abort_sent:
                    lobby = next(iter(server.community.lobbies.values()))
                    if lobby.epoch == 2 and lobby.phase == wire.RUNNING and lobby.room.frame >= 40:
                        old_abort_sent = True
                        for session in server.community.sessions.values():
                            original_send(session.peer, wire.ABORTED, wire.aborted(stale_match, 'qualification: stale during next match'))
            if not injected and args.scenario in ('running-abort', 'loading-abort'):
                for room in list(server.rooms.values()):
                    # This case qualifies a graceful server-declared abort.
                    # Cancellation inside a worker RPC deliberately terminates
                    # that worker; do not confuse it with an idle CLOSE/exit0.
                    eligible = (room.state == 'running' and room.frame >= 40 and room.sim is not None and
                                not room.sim._lock.locked()) if args.scenario == 'running-abort' else (
                        room.state == 'loading' and all('Community native custom match joined:' in log for log in logs))
                    if eligible:
                        injected = True
                        report['fault'] = dict(match=room.match_id, state=room.state, frame=room.frame,
                                              worker_rpc_inflight=room.sim._lock.locked())
                        await room.finish('qualification: ' + args.scenario, aborted=True)
                        break
            if all(PASSED in log for log in logs):
                break
            require(time.monotonic() < deadline, 'native custom match flow timed out')
            await asyncio.sleep(.05 if args.scenario == 'loading-abort' else .2)
        require(len(server.community.sessions) == participants and len(server.community.lobbies) == 1,
                'same community sessions/lobby not preserved')
        lobby = next(iter(server.community.lobbies.values()))
        # Pre-assignment failures also invalidate the first READY epoch.
        expected_epochs = 4 if migrate or args.scenario == 'timeout' or team_setup else 3 if aborted_scenario else 2
        require(lobby.phase == wire.OPEN and lobby.epoch == expected_epochs and len(lobby.members) == participants and not lobby.room,
                'custom lobby did not reopen at the expected epoch')
        completed = [e for e in events if e['event'] == 'match_completed']
        expected_workers = 3 if args.scenario in ('running-abort', 'loading-abort') else 2
        require(len(completed) == 2 and len(workers) == expected_workers and all(w.closed and w.process.poll() == 0 for w in workers),
                'two authoritative matches/workers did not complete cleanly')
        require(sum(e['event'] == 'community_joined' for e in events) == participants and
                sum(e['event'] == 'custom_lobby_created' for e in events) == 1,
                'native rematch reconnected or created a different lobby')
        require(sum(e['event'] == 'match_aborted' for e in events) == (1 if aborted_scenario or team_setup else 0),
                'unexpected custom match abort count')
        require(sum(e['event'] == 'custom_match_setup_error' for e in events) == (1 if args.scenario == 'setup-abort' else 0),
                'unexpected custom setup error count')
        if getattr(args, 'custom_maps', False):
            require([e['map_id'] for e in events if e['event'] == 'custom_map_selected'] == [1, 2],
                    'expected two distinct map selections')
            for log in logs:
                require(all(f'Custom scene ready: id={i} ' in log for i in (1, 2)),
                        'both maps must finish scene setup for both seats')
        for log in logs:
            if args.unified:
                acquired = sum('Client world acquired:' in line and 'owner=remote' in line for line in log.splitlines())
                released = sum('Client world released:' in line and 'owner=remote' in line for line in log.splitlines())
                require(acquired == expected_workers and released == expected_workers,
                        'unified remote world leases did not complete')
            require(log.count('Community native custom match joined:') == expected_workers and
                    log.count('Community native lobby restored:') == (3 if aborted_scenario else 2) and log.count('Community native match return:') == 2,
                    'native start/return lifecycle count mismatch')
            if aborted_scenario:
                require(injected and log.count('Community aborted match recovered:') == 1 and
                        log.count('Community aborted match return:') == 1, 'abort did not retain native lobby/presence')
                require(log.count('Community setup failure delivered to native Predict:') == (1 if args.scenario == 'setup-abort' else 0),
                        'native setup failure signal count mismatch')
                require(log.count('Community abort native CleanupGameState:') == (0 if args.scenario == 'setup-abort' else 1),
                        'native abort cleanup count mismatch')
                if args.scenario == 'loading-abort':
                    require(any('Community abort pending Results:' in line and 'mapLoading=1' in line for line in log.splitlines()),
                            'abort did not reach this client while its native map was loading')
            if args.scenario == 'stale-abort':
                require(injected and old_abort_sent and return_abort_sent and log.count('Community stale abort ignored:') == 3 and
                        'Community abort native CleanupGameState:' not in log and log.count('COMMUNITY MATCH SMOKE native Continue') == 2,
                        'stale abort disrupted native result/next-match flow')
        if args.late_guest_probe:
            require('COMMUNITY MATCH SMOKE guest result observer armed from accepted match:' in logs[1],
                    'delayed guest did not arm its result observer from an accepted match')
        expected_starts = 3 if migrate or args.scenario in ('reject', 'timeout') or aborted_scenario or team_setup else 2
        expected_readies = 3 if migrate or args.scenario == 'timeout' or aborted_scenario or team_setup else (6 if four else 2)
        require(sum(c['kind'] == wire.START for c in commands) == expected_starts and
                sum(c['kind'] == wire.READY for c in commands) == expected_readies, 'wire Start/Ready count mismatch')
        if args.scenario in ('reject', 'timeout') or team_setup:
            require(injected and 'Start rolled back to full native lobby' in logs[0], 'start failure rollback not qualified')
        if team_setup:
            require(all('Community aborted match return:' not in log for log in logs),
                    'pre-assignment co-op failure incorrectly claimed a native match')
        if args.scenario == 'duplicates-deck':
            require(all(log.count('Community duplicate native start settled without wire replay:') == 2 for log in logs),
                    'duplicate native Start/Ready callbacks not qualified')
            created = [e for e in events if e['event'] == 'match_created']
            require(len(created) == 2 and created[0]['decks'][0] != created[1]['decks'][0] and
                    'automated native deck edit:' in logs[0], 'changed native deck did not reach rematch bootstrap')
        if args.loading_ui:
            report['loading_ui'] = [match_loading_evidence.check(log, game, output, process.pid,
                source='custom', ready=2 + int(args.scenario == 'running-abort'),
                minimum_errors=int(args.scenario in ('timeout', 'setup-abort', 'loading-abort') or
                                   (args.scenario == 'reject' and index == 0)))
                for index, (log, process) in enumerate(zip(logs, processes))]
        if args.unified: require(sorted(authenticated) == sorted(player for player, _ in test_players), 'authenticated session count differs')
        if cosmetic_book:
            created_ids = [event['match'] for event in events if event['event'] == 'match_created']
            completed_ids = [event['match'] for event in completed]
            require(len(frozen_matches) == expected_workers and
                    [value['match'] for value in frozen_matches] == created_ids and len(set(created_ids)) == expected_workers and
                    all(session.full_loadout for session in server.community.sessions.values()),
                    'created-match full-loadout server snapshots/capabilities missing')
            # A loading abort freezes server intent but never reaches SimPlayer.
            # A running abort does reach it. Keep both distinct from the two
            # completed matches rather than indexing a fixed two-row list.
            expected_native_ids = created_ids if args.scenario == 'running-abort' else completed_ids
            frozen_by_id = {value['match']: value for value in frozen_matches}
            selected, native_rows = {}, {}
            for index,log in enumerate(logs):
                rows = remote_cosmetic_snapshots(log, cosmetic_book, cosmetic_profiles[index], index)
                require([match for match, _ in rows] == expected_native_ids,
                        'native full-map readback match IDs differ from created/completed lifecycle')
                native_rows[index] = rows
                by_id = dict(rows)
                parsed = [by_id[match] for match in completed_ids]
                require(parsed[0]==cosmetic_seeds[index], 'first native match differs from seeded complete profile')
                require((parsed[1]!=parsed[0]) if index==0 else (parsed[1]==parsed[0]), 'rematch changed/stable profile isolation failed')
                selected[index]=parsed
                for match, appearance in rows:
                    require(frozen_by_id[match]['cosmetics'][index]['slots']==appearance.slots,
                            'native decoded map differs from authoritative server frozen map')
                for frozen in frozen_matches:
                    appearance = cosmetic_book.validate_selection(frozen['cosmetics'][index]['slots'])
                    require(frozen['cosmetics'][index]['catalog_sha256'] == cosmetic_book.sha256 and
                            appearance == (parsed[-1] if frozen['match'] == completed_ids[-1] else cosmetic_seeds[index]),
                            'server aborted/first/rematch selection differs from its frozen lifecycle intent')
                stored=server.profiles.load_state(test_players[index][0], [])
                require(stored.cosmetics==parsed[-1], 'server stored profile differs from final native match selection')
            require(sum(command['kind']==loadout_protocol.SET_LOADOUT for command in commands)>=3,
                    'complete initial publication/rematch publication missing')
            report['full_loadouts']=dict(catalog=cosmetic_book.sha256,local_profiles=cosmetic_profiles,server_matches=frozen_matches,
                native_selections={index:[dict(match=match, slots=value.slots,catalog_sha256=value.catalog_sha256)
                                          for match,value in values] for index,values in native_rows.items()},
                native_full_map_each_completed_match=True, completed_matches=completed_ids,
                server_frozen_without_native_readback=[match for match in created_ids if match not in expected_native_ids])
        if team:
            expected = {event['match'] for event in completed}
            mode = 2 if four else 5
            choices = re.findall(r'CUSTOM TEAMS SMOKE original GameModeDropdown pointer index=(\d+)', logs[0])
            require(choices == (['1'] if four else [str(i) for i in (1, 2, 3, *range(5, 15), 1, 0, 1, 4)]), 'team-mode selection sequence differs')
            if four:
                swaps = re.findall(r'CUSTOM TEAMS SMOKE pointer swap from=(\d+) to=(\d+) hit=1 overlap=1', logs[0])
                require(swaps == [('2', '1'), ('1', '2')] and 'CUSTOM TEAMS SMOKE pointer swap' not in logs[1] and
                        logs[0].count('CUSTOM TEAMS SMOKE host swapped opponents and restored original seats') == 1,
                        'four-seat host did not drag occupied seats and restore the original players')
                report['pointer_swaps'] = swaps
            require(lobby.mode == mode and (four or lobby.difficulties == {1: 19, 3: 19}) and
                    set(lobby.assignments()) == ({0, 1, 2, 3} if four else {0, 2}) and
                    [event['mode'] for event in events if event['event']=='match_created'] == [mode, mode],
                    'expected two team matches')
            if rejoin:
                if migrate:
                    require('CUSTOM REJOIN original host left during READY' in logs[0]
                            and 'Community native start completed: kind=16 epoch=1 success=0 oldPendingReleased=1' in logs[1]
                            and 'Match start was cancelled. Please try again.' in logs[1],
                            'obsolete READY did not settle on the promoted client')
                    require(injected and host_departed.is_set() and lobby.host == test_players[1][0]
                            and [c['profile'] for c in commands if c['kind'] == wire.START] ==
                            [test_players[i][0] for i in (0, 1, 1)], 'host transfer or restart failed')
                for log, marker in zip(logs[::-1] if migrate else logs, ('host retained lobby', 'guest left cleanly'), strict=True):
                    require(f'CUSTOM REJOIN {marker}' in log and log.count('CUSTOM REJOIN same lobby restored') == 1
                            and 'CUSTOM REJOIN same lobby restored' in log.partition('Community native custom match joined:')[0],
                            'native guest departure or rejoin not observed')
                report['native_host_migrated' if migrate else 'native_guest_rejoined'] = True
            expected_mask = 0 if four else 3
            require(re.search(rf'CUSTOM TEAMS SMOKE guest mode={mode} selector=(?:disabled|hidden) visibleBotMask={expected_mask}', logs[1]),
                    'guest game mode lock or co-op labels not observed')
            frames = []
            for index, log in enumerate(logs):
                require(log.count(f'Custom mode check: native=2 lobby={mode}') == 2 and
                        log.count(f'Battle Pass result: mode={mode} ') == 2 and
                        log.count(f' seat={index*2} session=') == 2, 'co-op seat or progression mismatch')
                frames.append(set(re.findall(r'LAN received frame (\d+).*?sha256=(\w+) match=(\w+)', log)))
            require(frames[0] == frames[1] and {row[2] for row in frames[0]} == expected,
                    'co-op logged frame hashes missing or mismatched')
            require(all(lobby.assignments()[i*2] == test_players[i][0] for i in range(2)),
                    'native team profiles misplaced')
            require({row[2] for row in frames[0] if row[0] == '0'} == expected, 'missing native frame zero')
            report['starting_cores'] = {match: team_starts(output / 'matches' / match) for match in sorted(expected)}
            report.update(coop=not four, scripted_opponents=len(opponents), compared_frame_hashes=len(frames[0]))
        report.update(passed=True, lobby=lobby.id, epochs=expected_epochs, completed_matches=completed, commands=commands,
            unified=args.unified, tls_authentications=len(authenticated),
            scenario=args.scenario,
            late_guest_probe=args.late_guest_probe,
            abort_results_delay_seconds=.6 if aborted_scenario else 0,
            duplicate_abort=aborted_scenario, stale_result_and_next_match_abort=old_abort_sent,
            stale_abort_while_returning=return_abort_sent,
            presence_connections_retained=participants, start_ready_ack_delay_seconds=.35)
        if hold_open:
            require(not any(e['event'] in ('public_queue_entered','public_match_offered') for e in events),
                    'Custom-only control entered public matchmaking')
            report['open_hold']=custom_wait_evidence.validate(logs[0],hold_samples,human_rosters,commands,worker_requests,
                                                            [player for player,_ in test_players])
        print('Native custom matches passed: two Start/result/Continue cycles on the same connections and lobby.', flush=True)
    except BaseException as error:
        report.update(passed=False, error=repr(error), traceback=traceback.format_exc())
        raise
    finally:
        for process in processes:
            (output / f'native-{process.pid}.log').write_text(
                read_native_log(game, process.pid, since_tick=process_ticks[process.pid]), encoding='utf-8')
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=15)
        report['jobs_before_close']=[]
        for job in jobs:
            try:report['jobs_before_close'].append(job_accounting(job.handle))
            finally:job.close()
        for task in opponents: task.cancel()
        await asyncio.gather(*opponents, return_exceptions=True)
        for task in bridges: task.cancel()
        await asyncio.gather(*bridges, return_exceptions=True)
        for writer in writers:
            writer.close()
            try: await asyncio.wait_for(writer.wait_closed(), 2)
            except (OSError, TimeoutError): writer.transport.abort()
        for timer in timers:
            timer.cancel()
        await server.close()
        await asyncio.gather(*(w.close() for w in workers), return_exceptions=True)
        if pki is not None: remove_test_pki(pki_folder)
        report.update(elapsed_seconds=time.monotonic()-started, owned_processes_reaped=all(p.poll() is not None for p in processes),
            scenario=args.scenario, commands=commands,
            workers=[dict(pid=w.pid, exit_code=w.process.poll(), closed=w.closed,
                          failure=w.failure, stderr_tail=w.stderr_tail) for w in workers],
            teardown='owned test termination; not native Quit validation', source_sha256_at_finish=source_hashes())
        report['source_files_unchanged'] = report['source_sha256_at_start'] == report['source_sha256_at_finish']
        report['passed'] &= report['source_files_unchanged'] and report['owned_processes_reaped'] and all(w.process.poll() == 0 for w in workers)
        if hold_open:report['passed'] &= len(report['jobs_before_close'])==2 and all(job['active_processes']==0 for job in report['jobs_before_close'])
        if args.shared_settings:
            report['shared_settings_after'] = startup_probe.shared_state(args.shared_settings.resolve())
            report['shared_settings_unchanged'] = report['shared_settings_before'] == report['shared_settings_after']
            report['passed'] &= report['shared_settings_unchanged']
        if hold_open:
            # Preserve every sampled input even if any earlier assertion refuses.
            report.update(open_hold_samples=hold_samples,human_rosters=human_rosters,worker_requests=worker_requests)
        (output / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        audit.close()
        print('Evidence: ' + str(output / 'verification.json'), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('game', 'assets', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--four-seats', action='store_true', help='two native players against two scripted human-protocol peers')
    parser.add_argument('--host-leave', action='store_true', help='leave during READY, promote guest and re-invite original host')
    parser.add_argument('--rejoin', action='store_true', help='leave and rejoin the co-op lobby before starting')
    parser.add_argument('--coop', action='store_true', help='switch to 2v2 and co-op, qualify two human allies with native AI')
    parser.add_argument('--unified', action='store_true', help='qualify unified native ownership over real TLS with in-memory test invites')
    parser.add_argument('--rc-open', action='store_true', help='use actual schema4 resolver/self-issued identity and unverified RC TLS admission')
    parser.add_argument('--ordinary-player', action='store_true', help='use ordinary Start Client options before owned automation')
    parser.add_argument('--hold-open',action='store_true',help='hold a fully created one-human lobby31s before original Invite/Accept/Start')
    parser.add_argument('--shared-settings', type=Path, help='read-only baseline for original shared native settings')
    parser.add_argument('--loading-ui', action='store_true', help='verify native loading status and retain Unity screenshots')
    parser.add_argument('--cosmetics-selection',type=Path,help='accepted native full-map proof; enable full protocol and a fresh cosmetic rematch edit')
    parser.add_argument('--custom-maps', type=Path, help='pick TempleMap and Turtle Rock in consecutive matches')
    parser.add_argument('--visible',action='store_true',help='show both diagnostic windows without taking focus')
    parser.add_argument('--late-guest-probe',action='store_true',help='delay only the opt-in guest observer after abort to force it to miss the Open-lobby interval')
    parser.add_argument('--scenario', choices=('normal', 'duplicates-deck', 'reject', 'timeout',
                                              'setup-abort', 'running-abort', 'loading-abort', 'stale-abort'), default='normal')
    args = parser.parse_args()
    require(60 <= args.timeout <= 300, 'timeout must be60..300 seconds')
    asyncio.run(run(args))


if __name__ == '__main__':
    main()
