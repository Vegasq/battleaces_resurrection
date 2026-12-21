"""Two to four graphical public clients in one authoritative multiplayer match.

Original Play/build/surrender/Continue callbacks are explicitly automated. This
is local process qualification, not manual, Internet or native Quit acceptance.
The shared menu gate precedes Play; the real matchmaking clock is never changed.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import subprocess
import time
import traceback

from tools.public_result_flow import result_routes
from tools.packaged_network_evidence import validate_party_panel
from client_patch.transport import bridge, client, launcher
from server import admission, loadout_protocol, public_protocol as q, tls_transport as tls
from server.ai_rules import RuleBook
from server.assets import verify_assets
from server.bot_catalog import BotCatalog
from server.credentials import AuthenticationError
from server.cosmetics import CosmeticCatalog
from server.dedicated_server import Audit, DedicatedServer
from server.game_data import GameTemplate, decode_frame, decode_player_input
from server.protobuf_wire import get_bytes, get_repeated_bytes, get_uint, parse_fields
from server.profiles import ProfileStore
from server.worker_ai import AISetup
from server.worker_client import SimulationWorker, _WindowsJob
from tests.test_tls_transport import generate_test_pki, remove_test_pki
from tools.run_secure_match import read_native_log
from tools.verify_custom_lobby import require, source_hashes as core_hashes
from tools import verify_unified_startup as startup_probe

ROOT = Path(__file__).resolve().parents[1]


def source_hashes():
    paths = [Path(__file__), ROOT/'tools/packaged_network_evidence.py', ROOT/'tools/run_secure_match.py', ROOT/'tools/verify_practice_ai.py',
             ROOT/'tools/verify_unified_startup.py'] + list((ROOT/'client_patch/transport').glob('*.py'))
    return core_hashes() | {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def journal_builds(path, clients, frames, *, scheduling='buffered'):
    """Check native build actions reached the authoritative input journal."""
    found = {}
    with path.open('rb') as stream:
        for number in range(frames):
            header = stream.read(4)
            require(len(header) == 4, 'truncated input journal header')
            size, = struct.unpack('<I', header)
            require(0 < size <= 1024*1024, 'unbounded input journal frame')
            raw = stream.read(size)
            require(len(raw) == size, 'truncated input journal frame')
            frame = decode_frame(raw)
            require(frame['frame'] == number, 'input journal frame sequence differs')
            for row in clients:
                if scheduling == 'buffered' and number != row['build_frame']:
                    continue
                inputs = [decode_player_input(value) for value in frame['players']]
                own = [value for value in inputs if value['identity']['player_id'] == row['seat']+1]
                if scheduling == 'arrival' and not own:
                    continue  # Canonical encoding omits empty human inputs.
                require(len(own) == 1, 'human identity absent from authoritative input journal')
                if scheduling == 'arrival':
                    ability = re.search(r'\bability(\d+)\b', row['native_build'])
                    require(ability is not None, 'native queued build ability missing')
                    matching = []
                    for action in own[0]['actions']:
                        fields = parse_fields(action)
                        if len(fields) == 1 and fields[0].number == 1 and any(
                            get_uint(group, 2) == int(ability[1]) for group in get_repeated_bytes(fields[0].value, 1)):
                            matching.append(action)
                    if not matching: continue
                    require(len(matching) == 1 and row['seat'] not in found, 'native build duplicated in canonical arrival frames')
                else:
                    require(own[0]['actions'], 'native human build absent from authoritative input journal')
                require(own[0]['identity']['name'] == row['name'] and not own[0]['identity']['ai_profile_id'],
                        'native human input identity changed')
                found[row['seat']] = dict(frame=number, actions=len(own[0]['actions']))
        require(not stream.read(1), 'input journal has unaccounted frames')
    require(len(found) == len(clients), 'human input coverage incomplete')
    return found


def tutorial_replays(game,output,report,log):
    """Match the post-tutorial recording to the host and check both local victories."""
    import gzip
    import zlib
    from server.protobuf_wire import parse_fields, get_uint
    from tools.replay_retention import api_path
    from tools.verify_native_storage import replay_evidence

    initial=gzip.decompress((output/'matches'/report['match']/'bootstrap.pb.gz').read_bytes())
    victories=re.findall(r'Tutorial native result observed: frame=(\d+) mode=(\d+) winner=0',log)
    require([mode for _,mode in victories]==['3','100'],'missing tutorial victories')
    expected=sorted(int(frame)+1 for frame,_ in victories)
    recordings=[]
    for index,args in enumerate(report['client_arguments']):
        profile,=[arg.split('=',1)[1] for arg in args if arg.startswith('-local-profile=')]
        directory=game/'.battleaces-resurrection/profiles'/profile/'AutoSaveReplays'
        require(directory.resolve().is_relative_to(game.resolve()),'replays outside private game')
        local=[]
        remote=[]
        for file in directory.glob('*.rep'):
            raw=api_path(file).read_bytes()
            proof=replay_evidence(raw)
            fields=parse_fields(zlib.decompress(raw,-15),max_bytes=16*1024*1024,max_fields=16384)
            frames=[get_uint(field.value,1) for field in fields if field.number==2]
            require(frames==list(range(len(frames))),'noncontiguous replay after tutorial')
            online=next(field.value for field in fields if field.number==1)==initial
            (remote if online else local).append(len(frames))
            recordings.append(dict(client=index,online=online,**proof))
        require(remote==[report['received_frames']] and sorted(local)==(expected if not index else []),
                'tutorial or post-tutorial recording differs from observed results')
    return recordings


async def run(args):
    game, assets, output = args.game.resolve(), args.assets.resolve(), args.output.resolve()
    scheduling = getattr(args, 'scheduling', 'buffered')
    require(scheduling in ('buffered', 'arrival'), 'supported public scheduling control required')
    helper = (game/'BattleAcesOffline.dll').read_bytes()
    expected_helper = getattr(args, 'expected_helper_sha256', None)
    if expected_helper is not None:
        require(re.fullmatch('[a-f0-9]{64}', expected_helper) and hashlib.sha256(helper).hexdigest() == expected_helper,
                'public scheduling helper differs from requested binary')
    if scheduling == 'arrival':
        require(game.is_relative_to(ROOT/'local') and expected_helper is not None and
                b'BA_RESURRECTION_SERVER_AI_COMMAND_SCHEDULING_V1' in helper,
                'arrival public qualification requires exact owned scheduling helper')
    require(not args.ordinary_player or (game.is_relative_to(ROOT/'local') and
            args.cosmetics_selection and args.shared_settings),
            'ordinary team qualification requires an owned game, complete native cosmetic seed and shared-settings baseline')
    launcher.verify_game(game, community=True, bridge_version=2, unified=True, player_features=args.ordinary_player)
    verify_assets(assets)
    output.mkdir(parents=True, exist_ok=False)
    cosmetic_book = CosmeticCatalog(assets) if args.cosmetics_selection else None
    cosmetic_seeds, cosmetic_profiles, queue_selections, frozen_matches = [], [], [], []
    if cosmetic_book:
        require(game.is_relative_to(ROOT/'local'), 'full cosmetic probe requires a disposable game copy')
        seed = json.loads(args.cosmetics_selection.read_bytes())
        seed = seed.get('state', seed)
        require(seed['catalog_sha256'] == cosmetic_book.sha256, 'native seed/catalog mismatch')
        native_seed = cosmetic_book.validate_selection(seed['slots'])
        portrait_slot = cosmetic_book.roles['portrait']
        portraits = sorted(cosmetic_book.slots[portrait_slot].compatible_items)
        require(len(portraits) >= args.humans, 'not enough distinct installed human portraits')
        folder = game/'.battleaces-resurrection/profiles'
        folder.mkdir(parents=True, exist_ok=True)
        prefix, used = 'cosmeticstest_'+secrets.token_hex(6)+'_team', set()
        for index in range(args.humans):
            pairs = dict((native_seed if index == 0 else cosmetic_book.normalize_local()).slots)
            if pairs[portrait_slot] in used:
                pairs[portrait_slot] = next(item for item in portraits if item not in used)
            selected = cosmetic_book.validate_selection(pairs)
            used.add(selected.portrait)
            cosmetic_seeds.append(selected)
            key = prefix+'_'+str(index)
            cosmetic_profiles.append(key)
            value = dict(schema=1, build=37822, profile=key, catalog_sha256=selected.catalog_sha256, slots=selected.slots)
            with (folder/(key+'.cosmetics.json')).open('xb') as stream:
                stream.write((json.dumps(value, separators=(',', ':'))+'\n').encode('ascii'))
    runtime = game/'investigation/runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    gate_key = secrets.token_hex(16)
    gate_path = runtime/f'public-queue-{gate_key}.ready'
    retry_gate_path = runtime/f'public-queue-{gate_key}-retry.ready'
    practice_gate_path = runtime/f'public-queue-{gate_key}-practice.ready'
    require(not any(path.exists() for path in (gate_path, retry_gate_path, practice_gate_path)), 'diagnostic gate already exists')
    if args.retry:
        require(b'PUBLIC QUEUE SMOKE waiting for retry gate:' in (game/'BattleAcesOffline.dll').read_bytes(),
                'retry probe requires the current helper with a separate retry gate')
    if args.practice_between:
        require(b'PUBLIC QUEUE SMOKE waiting for practice gate:' in (game/'BattleAcesOffline.dll').read_bytes(),
                'practice transition probe requires the current helper with a separate practice gate')
    pki_folder = output/'ephemeral-pki'
    pki = generate_test_pki(pki_folder)
    audit, events, workers, clients, sockets = Audit(output), [], [], [], []
    ratings = getattr(args, 'auto_ratings', None)
    targets = getattr(args, 'bot_targets', None)
    rating_folders = []
    if ratings:
        require(not targets and args.mode in (1, 5) and args.humans == 2 and not args.retry and not args.disconnect
                and not cosmetic_book and game.is_relative_to(ROOT/'local') and all(0 <= x <= 2000 for x in ratings),
                'Auto proof requires two private clients and a single completed duel or co-op match')
        if args.mode == 5:
            # Auto rounds to the nearest 50 with midpoint ties going down.
            targets = [((rating + 24) // 50) * 50 for rating in ratings]
    if targets:
        require(args.mode == 5 and args.humans == 2 and not cosmetic_book and game.is_relative_to(ROOT/'local')
                and all(0 <= x <= 2000 for x in targets), 'bot targets require two private co-op clients')
    complete_tutorial = getattr(args, 'complete_tutorial', False)
    tutorial = getattr(args, 'tutorial_first', False) or complete_tutorial
    elapsed_retry = getattr(args, 'elapsed_startup_retry', False)
    startup_retry = elapsed_retry or getattr(args, 'startup_retry', False)
    stalled = asyncio.Event()
    stall_cancelled = asyncio.Event()
    failures = [
        ('Server simulation startup timed out. Please retry.', 'Server startup timed out. Retry Play.'),
        ('public match setup failed', 'Server could not start the match. Retry Play.'),
        ('public player disconnected', 'A player disconnected. Retry Play.'),
        ('server match capacity unavailable', 'Server is full. Retry Play shortly.'),
        ('server queue deadline response unavailable', 'No queue response. Check your connection.'),
        ('world loading timeout', 'Map loading timed out. Retry Play.'),
        ('<unknown>', 'Match could not start. Retry Play.'),
    ] if startup_retry else []
    if startup_retry:
        require(game.is_relative_to(ROOT/'local') and not any((args.retry, args.disconnect, tutorial,
                getattr(args, 'party', False), cosmetic_book)) and args.mode == 5 and args.humans == 2,
                'startup retry requires two disposable ungrouped co-op clients')
    if tutorial:
        require(game.is_relative_to(ROOT/'local') and not cosmetic_book and not args.disconnect and
                not args.retry and not args.practice_between and args.humans == 2,
                'tutorial probe requires a disposable two-player qualification')
    authenticated, attempts = [], [0]*args.humans
    identities = [('p_'+secrets.token_hex(16), 'ba1_'+secrets.token_urlsafe(32)) for _ in range(args.humans)]

    party_cancel = getattr(args, 'party_cancel', False)
    if party_cancel:
        require(getattr(args, 'party', False) and not (args.retry or tutorial or args.disconnect or cosmetic_book)
                and game.is_relative_to(ROOT/'local') and args.mode == 2, 'cancel requires a private 2v2 party')
    paged = getattr(args, 'party_pages', False)
    bystanders, observers = [], []
    if paged:
        require(getattr(args, 'party', False) and not (args.retry or tutorial or args.disconnect or cosmetic_book)
                and game.is_relative_to(ROOT/'local'), 'paged friends requires a private native party run')
        # Sort the intended teammate after a full page of live, invitable peers.
        identities[1] = ('p_ffff'+secrets.token_hex(14), identities[1][1])
        bystanders = [('p_00'+secrets.token_hex(15), 'ba1_'+secrets.token_urlsafe(32)) for _ in range(33)]

    class Store:
        def authenticate(self, token):
            for player, expected in bystanders:
                if secrets.compare_digest(token, expected):
                    return player
            for player, expected in identities:
                if secrets.compare_digest(token, expected):
                    authenticated.append(player)
                    return player
            raise AuthenticationError()

    def observe(event, **fields):
        events.append(dict(event=event, observed_at=time.monotonic(), **fields))
        audit(event, **fields)
        if event == 'match_created' and targets:
            try:
                room = server.rooms[fields['room']]
                proof = {}
                for seat, peer in room.peers.items():
                    index, = (i for i, (profile, _) in enumerate(identities) if profile == peer.profile_id)
                    target = targets[index]
                    enemy = seat ^ 1
                    expected = catalog.rated_strength(target)
                    require(peer.reported_rating == (ratings[index] if ratings else 1000) and peer.bot_target == target and
                            room.bots[enemy].choice.strength == expected, f'incorrect per-player bot target seat={seat} reported={peer.reported_rating} selected={peer.bot_target} expected={target}')
                    army = room.match.armies_by_slot[enemy]
                    original = templates[5].armies[get_uint(army, 1)]
                    modified = templates[5]._bot_strength(original, expected, set())
                    actual = get_bytes(army, 7)
                    reference = get_bytes(modified, 7)
                    # The worker allocates unique buff IDs across armies. Compare their effects.
                    def effects(modifiers):
                        if not modifiers:
                            return None
                        return (get_uint(modifiers, 1), [get_repeated_bytes(b, 2)
                                                       for b in get_repeated_bytes(modifiers, 2)])
                    require(effects(actual) == effects(reference), 'incorrect frozen bot army modifiers')
                    proof[enemy] = dict(seat=seat, target=target, strength=expected)
                    if ratings:
                        proof[enemy].update(player_mmr=peer.reported_rating, automatic=True)
                require(set(proof) == {1, 3}, 'missing paired enemy')
                report.setdefault('bot_pairings', []).append(proof)
            except Exception:
                report['bot_pairing_error'] = traceback.format_exc()
        if event == 'match_created' and cosmetic_book:
            room = server.rooms[fields['room']]
            frozen_matches.append(dict(match=fields['match'], profiles={slot:peer.profile_id for slot, peer in room.peers.items()},
                cosmetics={slot:dict(catalog_sha256=value.catalog_sha256, slots=value.slots)
                           for slot, value in room.match.cosmetics_by_slot.items()}))

    async def factory(data, bots=None):
        if elapsed_retry and not stalled.is_set():
            stalled.set()
            try:
                # Let the production room deadline expire without changing its clock.
                await asyncio.sleep(65)
                raise RuntimeError('server failed to cancel the stalled factory')
            except asyncio.CancelledError:
                stall_cancelled.set()
                raise
        worker = await SimulationWorker.create(data, assets/'Simulation.dll', working_directory=output,
                                               ai=AISetup(assets, bots) if bots else None)
        workers.append(worker)
        return worker

    templates = {mode: GameTemplate.load(assets/name, catalog_path=assets/'unit-catalog.json', descriptors_path=assets/'descriptors')
                 for mode, name in ((1, 'map-1v1.pb.gz'), (2, 'map-2v2.pb.gz'), (5, 'map-2vai.pb.gz'))}
    catalog = BotCatalog(assets, template=templates[1], rules=RuleBook(assets))
    server = DedicatedServer(templates[1], ProfileStore(output/'profiles', templates[1], catalog=cosmetic_book), templates=templates,
        bot_catalog=catalog, sim_factory=factory, ai_factory=factory, audit=observe, data_dir=output,
        audit_state=False, input_timeout=30, experimental_command_scheduling=scheduling == 'arrival',
        tls_context=tls.load_server_context(pki['cert'], pki['key']),
        max_rooms=10 if paged else 4, admission=admission.AdmissionController(Store()))
    started, gate_created, retry_gate_created, practice_gate_created, fault = time.monotonic(), False, False, False, None
    report = dict(passed=False, scope=__doc__, mode=args.mode, humans=args.humans, visible=args.visible, scheduling=scheduling,
        helper_sha256=hashlib.sha256((game/'BattleAcesOffline.dll').read_bytes()).hexdigest(),
        source_sha256_at_start=source_hashes(), disconnect=args.disconnect, retry=args.retry, practice_between=args.practice_between,
        game_pids=[], client_arguments=[], launch_ticks=[], ordinary_player=args.ordinary_player,
        ordinary_player_base_arguments=[])
    if args.shared_settings:
        report['shared_settings_before'] = startup_probe.shared_state(args.shared_settings.resolve())
    clock = ctypes.WinDLL('kernel32').GetTickCount64
    clock.restype = ctypes.c_ulonglong

    def refresh_clients():
        for index, record in enumerate(clients):
            require(record['process'].poll() is None, 'owned game exited before native return')
            require(not record['task'].done(), 'private bridge exited before native completion')
            record['log'] = read_native_log(game, record['process'].pid, since_tick=record['tick'])
            if getattr(args, 'party', False):
                require('kind=23 success=0' not in record['log'], 'native party invitation failed')
            for failure in ('Tutorial smoke failed stage=', 'Public client failure:', 'Client lifecycle invariant failed:', 'Practice stopped in ',
                            'LAN normal-build smoke disabled', 'LAN normal-build smoke stopped',
                            'Public result Continue routing failed:'):
                require(failure not in record['log'], 'native failure: '+failure)
            for failure in re.findall(r'Offline loop stopped in [^\n]*', record['log']):
                require(fault is not None and index == 0 and re.fullmatch(
                    r'Offline loop stopped in (?:LAN update|LAN front update|dedicated session update): '
                    r'(?:match server disconnected before a result|Secure session is closed)', failure.rstrip('\r')),
                    'unexpected native stop: '+failure)
            require('inner=ProvingGroundsState' not in record['log'], 'public result entered retired progression reward flow')

    try:
        port = (await server.start('127.0.0.1', 0))[1]
        if startup_retry:
            # Optionally exercise the server timer on attempt one. Inject
            # the remaining reasons after READY, then run a real worker.
            public = server.community.public
            launch = public.launch
            injected = []
            async def controlled_launch(offer):
                if len(injected) == len(failures):
                    return await launch(offer)
                if elapsed_retry and not injected:
                    injected.append(offer.id)
                    return await launch(offer)
                reason = failures[len(injected)][0]
                require(offer.phase == q.PREPARING and offer.room is None and
                        len(offer.entries) == 2 and public.offers.pop(offer.id) is offer,
                        'unexpected startup probe offer')
                injected.append(offer.id)
                for entry in offer.entries:
                    public.retire(entry, reason)
                server.community.publish_presence()
                observe('probe_start_failure', match=offer.id, reason=reason)
            public.launch = controlled_launch
        apply = server.community.public.apply
        async def capture_apply(session, kind, command, now):
            result = await apply(session, kind, command, now)
            if cosmetic_book and kind == loadout_protocol.ENTER_LOADOUT:
                entry = server.community.public.entries[session.peer.profile_id]
                queue_selections.append(dict(profile=entry.profile, ticket=entry.ticket, deck=entry.deck,
                    catalog_sha256=entry.cosmetics.catalog_sha256, slots=entry.cosmetics.slots))
            return result
        server.community.public.apply = capture_apply
        context = tls.load_client_context(pki['ca'], 'localhost')
        shutil.copyfile(game/'.battleaces-resurrection/patch-manifest.json', output/'patch-manifest.json')
        if paged:
            from server import community_protocol as directory
            from tools.verify_worker_rooms import ScriptedPeer
            for number, (profile, token) in enumerate(bystanders):
                if number >= 4:
                    await asyncio.sleep(1.05)  # Respect per-address admission and TLS budgets.
                reader, writer = await tls.open_verified_connection('127.0.0.1', port, context)
                try:
                    require(await admission.authenticate_client(reader, writer, token) == profile, 'directory profile mismatch')
                except BaseException:
                    await tls.close_tls_stream(writer)
                    raise
                observer = ScriptedPeer(reader, writer)
                observers.append(observer)
                await observer.send(directory.HELLO, directory.hello(profile, 'Guest '+str(number),
                                    client_revision=directory.TEAM_REVISION))
                await observer.receive(directory.WELCOME, timeout=10)
        for index in range(args.humans):
            config = dict(game_directory=game, server_host='127.0.0.1', server_port=port,
                          display_name=f'Human Client {index+1}', room='community', local_profile='nativeprobe_'+secrets.token_hex(8),
                          solo_ai_host='server')
            if tutorial and index == 0:
                config['local_profile'] = 'checktutorial_'+secrets.token_hex(6)
            if cosmetic_book:
                config['local_profile'] = cosmetic_profiles[index]
            if getattr(args, 'party', False):
                require(game.is_relative_to(ROOT/'local'), 'party test requires a disposable game copy')
            if not cosmetic_book and game.is_relative_to(ROOT/'local'):
                folder = game / '.battleaces-resurrection/profiles' / config['local_profile']
                folder.mkdir(parents=True, exist_ok=False)
                # This upgraded fixture can use team modes and perform the distinct-deck check.
                target = targets[index] if targets and not ratings else -1
                player = ratings[index] if ratings else 1000
                (folder/'ai-ladder.txt').write_bytes(f'{player} {target}\n'.encode('ascii'))
                if ratings:
                    rating_folders.append(folder)
                (folder/'gameconfig-localuser.toml').write_text('[account]\nPlayIntroCinematic = false\n', encoding='ascii')
            parent, child = socket.socketpair(socket.AF_INET)
            sockets.extend((parent, child))
            parent.setblocking(False)
            reader, writer = await asyncio.open_connection(sock=parent)
            async def resolve(index=index):
                attempts[index] += 1
                return bridge.Remote('127.0.0.1', port, context, *identities[index])
            options = client.player_options(original_command_scheduling_experimental=scheduling == 'arrival') if args.ordinary_player else argparse.Namespace(
                run_name=f'public-clients-{index}', unified_experimental=True,
                original_command_scheduling_experimental=scheduling == 'arrival', buffered_input_experimental=scheduling == 'buffered')
            # Match the launcher. A client with status enabled expects its
            # endpoint before the authenticated identity on the private bridge.
            transport = bridge.Bridge(reader, writer, resolve, version=2,
                                      status_messages=getattr(options, 'client_status', False))
            record = dict(name=config['display_name'], writer=writer, log='',
                          task=asyncio.create_task(transport.run()))
            clients.append(record)
            command = launcher.game_arguments(config, None, child.fileno(), options)
            require(('-original-command-scheduling-experimental' in command) == (scheduling == 'arrival') and
                    ('-buffered-input-experimental' in command) == (scheduling == 'buffered'),
                    'native launch differs from explicit scheduling control')
            if args.ordinary_player:
                require('-public-queue-experimental' in command and '-local-cosmetics-experimental' in command and
                        not any('smoke' in value or 'audit' in value or 'auto-' in value for value in command),
                        'ordinary player arguments differ or contain automatic diagnostics')
                report['ordinary_player_base_arguments'].append(list(command))
            command[command.index('-logFile')+1] = str(output/f'game-{index}.log')
            if '-public-queue-experimental' not in command:
                command.append('-public-queue-experimental')
            if '-noaudio' not in command: command.append('-noaudio')
            if getattr(args, 'party', False):
                require(args.mode in (2, 5) and args.humans == 2, 'party probe requires two team clients')
                command.append('-public-party-member-smoke' if index else '-public-party-leader-smoke')
                for option, value in (('-screen-fullscreen', '0'), ('-screen-width', '1280'), ('-screen-height', '720')):
                    if option in command:
                        command[command.index(option)+1] = value
                    else:
                        command.extend((option, value))
            command += ['-public-queue-smoke', f'-public-queue-smoke-mode={args.mode}',
                        '-public-queue-smoke-gate='+gate_key, '-lan-smoke', '-lan-audit', '-dedicated-rematch-smoke',
                        '-dedicated-surrender-smoke', '-dedicated-surrender-frame=1200', '-public-team-surrender-smoke',
                        '-match-search-smoke']
            if cosmetic_book:
                if '-local-cosmetics-experimental' not in command:
                    command.append('-local-cosmetics-experimental')
                command += ['-community-cosmetics-smoke', '-human-cosmetics-smoke']
            if party_cancel:
                command.append('-public-queue-smoke-retry')
                if index == 0:
                    command.append('-public-queue-smoke-cancel=waiting')
            if paged and index == 0:
                command += ['-public-party-pages-smoke', '-public-party-test-guest='+identities[1][0]]
            if startup_retry:
                command.append('-public-startup-retry-smoke')
            if complete_tutorial and index != 0:
                command.append('-public-wait-tutorial-smoke')
            if tutorial and index == 0:
                command += ['-tutorial-menu-smoke', '-tutorial-menu-return-smoke', '-public-tutorial-first-smoke']
                if complete_tutorial:
                    command.append('-tutorial-expand-smoke')
            if index == 1:
                command.append('-public-queue-smoke-edit-deck')
            if args.disconnect and index == 0:
                command.append('-dedicated-recovery-smoke')
            if args.retry:
                command += ['-public-queue-smoke-retry', '-public-queue-smoke-retry-gate', '-public-team-retry-smoke']
            if args.practice_between:
                command += ['-public-practice-transition-smoke', '-practice-ai-smoke', '-practice-ai-smoke-frames=3600']
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 1 if args.visible else 0
            startup.lpAttributeList = {'handle_list': [child.fileno()]}
            record['tick'] = clock()
            child.set_inheritable(True)
            try:
                record['process'] = subprocess.Popen(command, cwd=game, startupinfo=startup, close_fds=True,
                    creationflags=4 | (0 if args.visible else subprocess.CREATE_NO_WINDOW))
            finally:
                child.set_inheritable(False)
                child.close()
            record['job'] = _WindowsJob(record['process'].pid)
            resume = ctypes.WinDLL('ntdll').NtResumeProcess
            resume.argtypes = [ctypes.c_void_p]; resume.restype = ctypes.c_long
            require(resume(record['process']._handle) == 0, 'owned public client resume failed')
            record['job_assigned_before_resume'] = True
            report['game_pids'].append(record['process'].pid)
            report['client_arguments'].append(command)
            report['launch_ticks'].append(record['tick'])
            (output/'processes.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        while True:
            refresh_clients()
            if not gate_created and all('PUBLIC QUEUE SMOKE waiting for shared gate: key='+gate_key in row['log'] for row in clients):
                require(not any('Public search intent:' in row['log'] for row in clients), 'Play started before every menu was ready')
                with gate_path.open('xb'):
                    pass
                gate_created = True
                observe('probe_shared_gate_released', clients=len(clients))
            if args.disconnect and fault is None:
                joined = all('Public native match joined: ticket=1 ' in row['log'] for row in clients)
                received = [[int(value) for value in re.findall(r'LAN received frame (\d+),', row['log'])] for row in clients]
                reached = joined and (args.disconnect == 'loading' or all(values and max(values) >= 200 for values in received))
                if reached:
                    entry = server.community.public.entries.get(identities[0][0])
                    require(entry is not None, 'disconnect target has no current public entry')
                    peer, room = entry.session.peer, entry.session.peer.room
                    require(room is not None and not peer.closed and len(room.peers) == args.humans,
                            'disconnect target room missing or roster changed')
                    if args.disconnect == 'loading':
                        require(room.state == 'loading' and not room.loaded and
                                all('Offline world ready;' not in row['log'] for row in clients),
                                'team loading disconnect missed the asynchronous map-load window')
                    else:
                        require(room.state == 'running' and room.loaded == set(room.peers) and
                                all('Offline world ready;' in row['log'] for row in clients),
                                'team running disconnect did not reach every loaded native world')
                    fault = dict(stage=args.disconnect, match=room.match_id, victim_index=0, victim_seat=peer.slot,
                                 room_state=room.state, last_native_frames=[max(values, default=-1) for values in received],
                                 log_offsets=[len(row['log']) for row in clients])
                    observe('probe_disconnect', **fault)
                    report['injected_disconnect'] = fault
                    peer.close()
            victim_retired = 'reason=connection lost after match acceptance nativeIdle=1 disconnect=1' in clients[0]['log']
            if (fault and victim_retired and all('PUBLIC QUEUE completed return:' in row['log'] for row in clients[1:]) or
                    not args.disconnect and all('PUBLIC QUEUE completed return:' in row['log'] for row in clients)):
                break
            require(time.monotonic()-started < args.timeout, 'multi-client public match timed out')
            await asyncio.sleep(.02 if args.disconnect and fault is None else .2)
        require(gate_created, 'shared start gate was bypassed')
        completed = [row for row in events if row['event'] == 'match_completed']
        aborted = [row for row in events if row['event'] == 'match_aborted']
        offered = [row for row in events if row['event'] == 'public_match_offered']
        entered = [row for row in events if row['event'] == 'public_queue_entered']
        if startup_retry:
            require([o['match'] for o in offered[:-1]] == injected and
                    len(set(injected)) == len(failures) and len(entered) == 2*len(offered) and
                    all(o['tickets'] == [i, i] for i, o in enumerate(offered, 1)),
                    'startup failure retries reused tickets or skipped a proposal')
            for row in clients:
                notices = re.findall(r'Match loading event=error [^\r\n]*identity=public-error:(\d+) '
                                     r'[^\r\n]*nativeVisible=1 rendererFailed=0 reason=([^\r\n]+)', row['log'])
                require(notices == [(str(i), msg) for i, (_, msg) in enumerate(failures, 1)] and
                        row['log'].count('PUBLIC QUEUE SMOKE original OnMapSelected:') == len(offered),
                        'startup error presentation or retry differed: '+str(notices))
            if elapsed_retry:
                timeouts = [r for r in events if r['event'] == 'match_preparation_timeout']
                retired = [r for r in events if r['event'] == 'public_ticket_retired' and r['ticket'] == 1]
                require(len(timeouts) == len(aborted) == 1 and stall_cancelled.is_set() and
                        timeouts[0]['match'] == aborted[0]['match'] == injected[0] and
                        timeouts[0]['stage'] == 'worker_create' and 45000 <= timeouts[0]['elapsed_ms'] < 60000 and
                        len(retired) == 2 and {r['profile'] for r in retired} == {p for p, _ in identities} and
                        all(r['reason'] == failures[0][0] for r in retired),
                        'expected a single production deadline, cancellation and two retired tickets')
                report['elapsed_startup_timeout_ms'] = timeouts[0]['elapsed_ms']
                aborted = []  # The verified first attempt precedes the successful retry.
            report['injected_startup_failures'] = failures[1:] if elapsed_retry else failures
            offered, entered = offered[-1:], entered[-2:]
        if party_cancel:
            retired = [r for r in events if r['event'] == 'public_ticket_retired' and r['ticket'] == 1]
            require(len(retired) == 2 and {r['profile'] for r in retired} == {player for player, _ in identities}
                    and all(r['reason'] == 'search cancelled' for r in retired)
                    and len(entered) == 4 and [r['ticket'] for r in entered] == [1, 1, 2, 2],
                    'cancel did not retire both party members before a fresh search')
            require('Native search original Cancel invoked: ticket=1' in clients[0]['log'] and
                    all('Public intent retired: ticket=1' in row['log'] and
                        'Public READY sent: ticket=1' not in row['log'] and
                        'identity=public-error:1' not in row['log'] for row in clients),
                    'party cancellation did not settle cleanly')
            entered = entered[2:]
            report['party_cancelled_before_offer'] = True
        require(len(offered) == len(workers) == 1 and len(entered) == args.humans,
                'humans did not share exactly one offer/worker')
        if args.disconnect:
            require(fault is not None and len(aborted) == 1 and not completed and aborted[0]['match'] == fault['match'],
                    'injected team disconnect did not abort exactly its shared match')
        else:
            require(len(completed) == 1 and not aborted, 'shared match did not complete normally')
        expected_logins = [player for player, token in identities]
        if tutorial:
            expected_logins.append(identities[0][0])
            progress = clients[0]['log']
            unity = (output/'game-0.log').read_text(encoding='utf8', errors='replace')
            require(progress.count('owner=tutorial match=') == progress.count('owner=tutorial nativeIdle=1') == (2 if complete_tutorial else 1) and
                    unity.count('Enter Objective: 2_Expand_2_Built') == 1, 'tutorial objective or release missing')
            require('NullReferenceException:' not in unity and 'Tutorial smoke failed' not in progress,
                    'tutorial or subsequent menu lifecycle failed')
            if complete_tutorial:
                require(re.findall(r'Tutorial native result observed: frame=\d+ mode=(\d+) winner=(\d+)',progress)
                        == [('3','0'),('100','0')], 'expected two native tutorial victories')
                require('Exit Objective: FinalComplete reason Complete' in unity and
                        'Tutorial smoke invoked native disconnect quit' not in progress,
                        'tutorial victory not observed')
                milestones = ('Tutorial native result observed:', 'Tutorial native result delivered:',
                              'Tutorial smoke native result Continue', 'Tutorial smoke native second mission Continue',
                              'Tutorial native result observed:', 'Tutorial native result delivered:',
                              'Tutorial smoke native result Continue', 'reason=tutorial returned',
                              'Tutorial smoke completed and returned: online=1')
            else:
                milestones = ('Tutorial smoke invoked native disconnect quit', 'reason=tutorial returned',
                              'Tutorial smoke returned with authenticated deck')
            for marker in ('Tutorial smoke starting with authenticated deck', 'Tutorial smoke General callback invoked',
                           'owner=tutorial match=', *milestones, 'PUBLIC QUEUE SMOKE shared gate released'):
                require(marker in progress, 'missing tutorial evidence: '+marker)
                progress = progress.split(marker, 1)[1]
        require(sorted(authenticated) == sorted(expected_logins) and attempts == ([2, 1] if tutorial else [1]*args.humans),
                'authentication/connection ownership differs')
        match, offer = (aborted if args.disconnect else completed)[0]['match'], offered[0]
        require(match == offer['match'] and set(offer['humans']) == set(authenticated), 'human group split across matches')
        total, available_seats = q.MODES[args.mode]
        expected_seats = {0, 2} if getattr(args, 'party', False) else set(available_seats[:args.humans])
        if getattr(args, 'party', False):
            require(all('PUBLIC PARTY SMOKE two members ready' in row['log'] for row in clients),
                    'native party not formed before Play')
            for row in clients:
                for marker in ('invitation retired round=0', 'invitation retired round=1', 'disbanded'):
                    require(row['log'].count('PUBLIC PARTY SMOKE '+marker) == 1,
                            'missing or repeated party cleanup: '+marker)
            leader, guest = (row['log'] for row in clients)
            validate_party_panel(leader, guest)
            require('PUBLIC PARTY SMOKE original Friends button Click' in leader and
                    leader.count(f'PUBLIC PARTY SMOKE Friends row invite mode={args.mode}') == 4 and
                    'PUBLIC PARTY SMOKE declined' in guest and 'PUBLIC PARTY SMOKE cancel invite' in leader and
                    'PUBLIC PARTY SMOKE disband requested' in leader and
                    guest.count('PUBLIC PARTY SMOKE accepted native invite') == 2,
                    'native Friends invite, retry or disband action missing')
        full = args.humans == len(available_seats)
        waits = [offer['observed_at']-row['observed_at'] for row in entered]
        require(offer['fallback'] == (not full), 'full/partial human offer policy differs')
        if full:
            require(0 <= max(waits) < 5, 'full human group waited for AI fallback deadline')
        else:
            require(29 <= max(waits) <= 33, 'partial human group skipped the real30-second wait')
        manifest = json.loads((output/'matches'/match/'match.json').read_text(encoding='utf-8'))
        require(set(map(int, manifest['profiles'])) == expected_seats and
                set(map(int, manifest['bots'])) == set(range(total))-expected_seats, 'authoritative human/bot seats differ')
        require(len({tuple(manifest['decks'][str(seat)]) for seat in expected_seats}) >= 2,
                'independent native human decks were not preserved')
        authoritative = {row['frame']: row['frame_payload_sha256'] for row in events
                         if row['event'] == 'frame_queued' and row['match'] == match}
        evidence = []
        for index, record in enumerate(clients):
            log, pid = record['log'], record['process'].pid
            assigned = re.findall('Public match assignment: ticket='+str(1+len(failures)+int(party_cancel))+r' match=([0-9a-f]{32}) mode=(\d+) count=(\d+) seat=(\d+) humans=(\d+) ', log)
            require(len(assigned) == 1, 'client assignment duplicated/missing')
            key, mode, count, seat, mask = assigned[0]
            seat = int(seat)
            require(key == match and int(mode) == args.mode and int(count) == total and seat in expected_seats and
                    int(mask) == sum(1 << value for value in expected_seats), 'native assigned topology differs')
            require(manifest['profiles'][str(seat)] == identities[index][0], 'human seat/profile binding differs')
            require(bool(manifest.get('command_scheduling')) == (scheduling == 'arrival'),
                    'actual public match did not use requested scheduling mode')
            if scheduling == 'arrival':
                require(re.search(r'Original command scheduling negotiated: [^\r\n]*capability=2\b', log) and
                        'LAN submitted frame ' not in log, 'public human client did not use negotiated arrival input')
            require(log.count('Public native match joined:') == 1 and
                    log.count('PUBLIC QUEUE completed return:') == (0 if args.disconnect and index == 0 else 1) and
                    log.count('Client world acquired:') == (1 + int(tutorial) + int(complete_tutorial) if index == 0 else 1) and
                    log.count('owner=remote nativeIdle=1') == 1 and
                    'Public fallback accepted:' not in log and 'owner=local-practice' not in log,
                    'native match/world/return ownership differs')
            action = ('PUBLIC PARTY SMOKE leader panel Play' if index == 0 else
                      'Party member joined leader search:') if getattr(args, 'party', False) else 'PUBLIC QUEUE SMOKE original OnMapSelected:'
            require(action in log and 'Native search joining signal:' in log and
                    'Native search released:' in log, 'original search/loading lifecycle missing')
            require(len(result_routes(log, args.mode)) == (0 if args.disconnect else 1),
                    'native result Continue count differs from completed/aborted flow')
            require(index != 1 or 'DEDICATED REMATCH SMOKE automated native deck edit:' in log, 'second native deck edit missing')
            frame = 300+100*seat
            build = re.search(rf'LAN NORMAL BUILD smoke frame{frame} slot{seat} army{seat} [^\r\n]+', log)
            if not args.disconnect:
                require(build is not None and 'queued=1 commandQueueDelta=1' in build[0], 'human normal build was not queued')
            receipts = runtime/f'dedicated-receipts-{pid}-{match}.tsv'
            rows = list(csv.DictReader(receipts.read_text(encoding='utf-8').splitlines(), delimiter='\t')) if receipts.exists() else []
            minimum = 0 if args.disconnect == 'loading' else 201 if args.disconnect else 600
            require(len(rows) >= minimum and [int(row['frame']) for row in rows] == list(range(len(rows))),
                    'native receipt prefix missing/out of order')
            require(all(row['sha256'] == authoritative.get(int(row['frame'])) for row in rows), 'native frame differs from authoritative journal')
            if not args.disconnect:
                require(len(rows) == len(authoritative), 'native receipt count differs from authoritative frames')
            elif args.disconnect == 'loading':
                require(not rows and not authoritative, 'loading abort unexpectedly advanced the simulation')
            if receipts.exists():
                shutil.copyfile(receipts, output/receipts.name)
            seconds = [int(value) for ticket, value in re.findall(r'Native search timer: ticket=(\d+) seconds=(\d+)', log) if ticket == ('2' if party_cancel else '1')]
            require(seconds and seconds[0] == 0 and seconds == sorted(seconds), 'native search clock missing/nonmonotonic')
            if not full:
                require(max(seconds) >= 25, 'partial group search timer did not advance through queue wait')
            if args.disconnect:
                offset = fault['log_offsets'][index]
                if index == 0:
                    markers = ('RECOVERY SMOKE invoking original disconnected modal OnConfirm',
                               'Dedicated Reconnect callback queued:',
                               'RECOVERY SMOKE original OnConfirm returned; modalStillOwned=1 queued=1',
                               'Dedicated retry modal released on later update:',
                               'Dedicated session reset: match='+match,
                               'Client world released: generation=1 owner=remote nativeIdle=1',
                               'Public intent retired: ticket=1 reason=connection lost after match acceptance nativeIdle=1 disconnect=1')
                    positions = [log.find(value, offset) for value in markers]
                    require(all(left >= 0 and right > left for left, right in zip(positions, positions[1:])),
                            'disconnected teammate cleanup/modal/world release order incorrect')
                    deferred = re.search(r'Dedicated retry modal released on later update: requested=(\d+) current=(\d+)', log)
                    require(deferred is not None and int(deferred[1]) < int(deferred[2]) and
                            'Dedicated aborted match: requesting original CleanupGameState(reason=1)' in log,
                            'disconnected teammate bypassed deferred native cleanup')
                else:
                    require(f'Public native return: ticket=1 match={match} aborted=1 nativeIdle=1' in log[offset:],
                            'surviving teammate did not return through authoritative abort')
                    session = server.community.sessions.get(identities[index][0])
                    require(session is not None and not session.peer.closed and session.peer.room is None and
                            'Dedicated Reconnect callback queued:' not in log,
                            'surviving teammate lost its existing community connection')
            evidence.append(dict(pid=pid, seat=seat, name=record['name'], build_frame=frame, native_build=build[0] if build else None,
                                 received_frames=len(rows), native_elapsed_seconds=seconds, deck=manifest['decks'][str(seat)]))
            if ratings:
                before = ratings[index]
                league = min(8, 1 + before // 250)
                require(f'rating={before} league={league} wins=5' in log, 'native menu rating or league mismatch')
                after = before
                if args.mode == 1:
                    result = re.search(rf'Network ladder result: match={match} seat={seat} winner=([01]) '
                                       rf'before={before} after=(\d+)', log)
                    require(result, 'missing native rated result')
                    winner, after = map(int, result.groups())
                    require(0 <= after <= 2000 and (after >= before if seat == winner else after <= before),
                            'incorrect rating direction')
                require((rating_folders[index]/'ai-ladder.txt').read_bytes() == f'{after} -1\n'.encode('ascii'),
                        'persisted rating or Auto setting differs from native result')
                evidence[-1].update(mmr_before=before, mmr_after=after, league_before=league)
        require({row['seat'] for row in evidence} == expected_seats, 'duplicate/missing native human seat')
        deadline = time.monotonic()+5
        while server.community.public.entries or server.community.public.offers or server.rooms or server.worker_cleanup:
            require(time.monotonic() < deadline, 'public match retained queue/room/worker capacity')
            await asyncio.sleep(.05)
        require(not server.community.public.entries and not server.community.public.offers and not server.rooms and
                not server.room_count(), 'completed public match retained queue/room/lobby capacity')
        if getattr(args, 'party', False) and not args.disconnect:
            from server import community_protocol as c
            groups = list(server.community.lobbies.values())
            require(len(groups) == 1 and groups[0].mode == c.PARTY and groups[0].phase == c.OPEN
                    and groups[0].members == [profile for profile, _ in identities]
                    and all(server.community.sessions[profile].lobby == groups[0].id for profile in groups[0].members),
                    'party was split or ownership changed after returning')
            if paged:
                for marker in ('Community Friends page=1 pages=2 capacity=32 rows=32',
                               'PUBLIC PARTY SMOKE moved to page 2', 'Community Friends page=2 pages=2 capacity=32 rows=2'):
                    require(marker in clients[0]['log'], 'missing native Friends pagination: '+marker)
                require(all(player in server.community.sessions for player, _ in bystanders), 'bystander left')
                report['directory_players'] = len(server.community.sessions)
            report['party_preserved'] = True
        else:
            require(not server.community.lobbies, 'completed public match retained a lobby')
        if targets:
            require(report.get('bot_pairings') and not report.get('bot_pairing_error'),
                    report.get('bot_pairing_error', 'missing bot pairings'))
        report.update(passed=True, match=match, received_frames=len(authoritative), clients=evidence,
            full_human_group=full, real_queue_seconds=waits, result=completed[0]['result'] if completed else None,
            bots=manifest['bots'], remote_attempts=attempts, authentications=len(authenticated))
        if complete_tutorial:
            report['tutorial_replays']=tutorial_replays(game,output,report,clients[0]['log'])
        if not args.disconnect:
            report['journal_human_builds'] = journal_builds(output/'matches'/match/'frames.bin', evidence, len(authoritative), scheduling=scheduling)
        else:
            report['aborted_match_retired'] = True
            report['surviving_connections_preserved'] = args.humans-1
        if args.retry:
            survivors = {player: server.community.sessions[player] for player, token in identities if player in server.community.sessions}
            if args.practice_between:
                from tools.verify_practice_ai import movement_evidence
                while not all('PUBLIC QUEUE SMOKE waiting for practice gate: key='+gate_key in row['log'] for row in clients):
                    require(time.monotonic()-started < args.timeout, 'retired public menus did not reach their practice gate')
                    await asyncio.sleep(.05)
                    refresh_clients()
                practice_offsets = [len(row['log']) for row in clients]
                with practice_gate_path.open('xb'):
                    pass
                practice_gate_created = True
                observe('probe_practice_gate_released', clients=len(clients), after_match=match)
                marker = 'Practice returned: completed=1 mode=4 seat=-1 presenceRetained=0 standalone=1'
                while not all(marker in row['log'][offset:] for row, offset in zip(clients, practice_offsets)):
                    require(time.monotonic()-started < args.timeout, 'remote to local practice/result/Continue timed out')
                    await asyncio.sleep(.2)
                    refresh_clients()
                local_evidence = []
                for index, record in enumerate(clients):
                    tail = record['log'][practice_offsets[index]:]
                    starts = re.findall(r'Practice requested: match=([0-9a-f]{32}) ', tail)
                    require(len(starts) == 1, 'transition did not create exactly one independent local match')
                    snapshots = [json.loads(line.split('Practice army snapshot: ', 1)[1]) for line in tail.splitlines()
                                 if 'Practice army snapshot: ' in line]
                    require(len(snapshots) == 2 and snapshots[0]['deck']['units'] == evidence[index]['deck'] and
                            snapshots[0]['players'][0]['playerHandleWithName']['playerName'] == record['name'],
                            'local transition changed the configured human name/deck')
                    if cosmetic_book:
                        selected = cosmetic_seeds[index]
                        frozen = [json.loads(line.split('HUMAN COSMETICS frozen message: ', 1)[1])
                                  for line in tail.splitlines() if 'HUMAN COSMETICS frozen message: ' in line]
                        require(len(frozen) == 2 and frozen[0]['deck'] == frozen[1]['deck'] == snapshots[0]['deck'] and
                                frozen[0]['deck']['entitlements'] == [dict(cosmeticAssetKeys=list(selected.keys))] and
                                all(value.get('portraitId', 0) == selected.portrait and value.get('bannerId', 0) == selected.banner
                                    for value in frozen), 'local transition lost full config/join cosmetic intent')
                        require(tail.count('HUMAN COSMETICS SimPlayer passed:') == 1,
                                'local transition lacks full native simulation map/unit proof')
                        for phase in ('in-game', 'result'):
                            require(any(f'HUMAN COSMETICS identity binding: phase={phase} ' in line and
                                        f'portrait={selected.portrait} banner={selected.banner} ' in line
                                        for line in tail.splitlines()), 'local transition human UI binding missing: '+phase)
                    moved, ordered = movement_evidence(tail, set(snapshots[1]['deck']['units']))
                    require(bool(moved & ordered), 'transition bot did not autonomously order and move a produced unit')
                    resources = runtime/f'lan-resources-{record["process"].pid}-{starts[0]}.tsv'
                    with resources.open(encoding='utf-8') as stream:
                        supply = max((int(row['current_supply']) for row in csv.DictReader(stream, delimiter='\t')
                                      if row['viewer'] == '1' and row['army'] == '1'), default=0)
                    require(supply > 0, 'transition bot produced no native supply')
                    for value in ('Practice native EndOfGameResponse delivered;', 'PRACTICE SMOKE native Continue',
                                  'owner=local-practice nativeIdle=1'):
                        require(tail.count(value) == 1, 'local transition lifecycle differs: '+value)
                    shutil.copyfile(resources, output/resources.name)
                    local_evidence.append(dict(pid=record['process'].pid, match=starts[0], human_deck=snapshots[0]['deck']['units'],
                        configured_name=record['name'], bot_max_supply=supply, moved_autonomous_units=sorted(moved & ordered)))
                deadline = time.monotonic()+5
                while server.community.sessions:
                    require(time.monotonic() < deadline, 'local practice retained community presence')
                    await asyncio.sleep(.05)
                require(attempts == [1]*args.humans and len(authenticated) == args.humans and len(workers) == 1 and
                        not server.community.public.entries and not server.community.public.offers and not server.rooms,
                        'local practice contacted or allocated a new multiplayer match')
                report['local_practice'] = local_evidence
            while not all('PUBLIC QUEUE SMOKE waiting for retry gate: key='+gate_key in row['log'] for row in clients):
                require(time.monotonic()-started < args.timeout, 'native retry menus did not reach their shared gate')
                await asyncio.sleep(.05)
                refresh_clients()
            offsets = [len(row['log']) for row in clients]
            require(all(row['log'].count('Public search intent:') == 1 and row['log'].count('Client world acquired:') == (2 if args.practice_between else 1)
                        for row in clients), 'retry started before first-match cleanup qualification')
            with retry_gate_path.open('xb'):
                pass
            retry_gate_created = True
            observe('probe_retry_gate_released', clients=len(clients), after_match=match)
            while True:
                refresh_clients()
                if all('Public intent retired: ticket=2 reason=returned nativeIdle=1 disconnect=0' in row['log'][offset:]
                       for row, offset in zip(clients, offsets)):
                    break
                require(time.monotonic()-started < args.timeout, 'graphical team retry/result/Continue timed out')
                await asyncio.sleep(.2)
            completed = [row for row in events if row['event'] == 'match_completed']
            offered = [row for row in events if row['event'] == 'public_match_offered']
            require(len(completed) == (1 if args.disconnect else 2) and len(offered) == len(workers) == 2 and
                    sum(row['event'] == 'match_aborted' for row in events) == (1 if args.disconnect else 0),
                    'retry did not create exactly one distinct completed replacement match')
            fresh_match = completed[-1]['match']
            require(fresh_match != match and offered[1]['match'] == fresh_match and
                    set(offered[1]['humans']) == {player for player, token in identities}, 'retry split or changed the human group')
            expected_attempts = [2]*args.humans if args.practice_between else [2]+[1]*(args.humans-1)
            expected_authenticated = [player for player, token in identities]*2 if args.practice_between else [identities[0][0]]+[player for player, token in identities]
            require(attempts == expected_attempts and sorted(authenticated) == sorted(expected_authenticated),
                    'retry authentication/connection ownership differs from its direct/offline route')
            if args.practice_between:
                require(all(server.community.sessions.get(player) is not None and server.community.sessions[player] is not session
                            for player, session in survivors.items()), 'offline practice retry reused retired community sessions')
            else:
                require(all(server.community.sessions.get(player) is session and not session.peer.closed
                            for player, session in survivors.items()), 'retry replaced a surviving community session')
            fresh_manifest = json.loads((output/'matches'/fresh_match/'match.json').read_text(encoding='utf-8'))
            require(set(map(int, fresh_manifest['profiles'])) == expected_seats and
                    set(map(int, fresh_manifest['bots'])) == set(range(total))-expected_seats,
                    'replacement human/bot roster differs')
            authoritative = {row['frame']: row['frame_payload_sha256'] for row in events
                             if row['event'] == 'frame_queued' and row['match'] == fresh_match}
            fresh_evidence = []
            for index, record in enumerate(clients):
                log, pid = record['log'], record['process'].pid
                tail = log[offsets[index]:]
                assigned = re.findall(r'Public match assignment: ticket=2 match=([0-9a-f]{32}) mode=(\d+) count=(\d+) seat=(\d+) humans=(\d+) ', tail)
                require(len(assigned) == 1, 'replacement assignment missing/duplicated')
                key, mode, count, seat, mask = assigned[0]
                seat = int(seat)
                require(key == fresh_match and int(mode) == args.mode and int(count) == total and seat in expected_seats and
                        int(mask) == sum(1 << value for value in expected_seats) and
                        fresh_manifest['profiles'][str(seat)] == identities[index][0], 'replacement assigned topology/profile differs')
                require(log.count('Public search intent:') == log.count('Public native match joined:') ==
                        log.count('owner=remote nativeIdle=1') == 2 and
                        log.count('Client world acquired:') == (3 if args.practice_between else 2) and
                        log.count('PUBLIC QUEUE completed return:') == (1 if args.disconnect and index == 0 else 2) and
                        len(result_routes(log, args.mode)) == (1 if args.disconnect else 2) and
                        'Public fallback accepted:' not in log and (args.practice_between or 'owner=local-practice' not in log),
                        'replacement native lifecycle duplicated or retained a world')
                require('Native search stale ticket rejected:' in tail and 'Native search joining signal: ticket=2 ' in tail and
                        'Native search released: ticket=2 ' in tail, 'replacement search generation/loading release missing')
                if index == 0 and not args.practice_between:
                    dismissed = tail.find('identity=public-error:1')
                    require(dismissed >= 0 and 'reason=public search restarted' in tail[dismissed:].splitlines()[0],
                            'replacement search retained the victim failure notice')
                receipts = runtime/f'dedicated-receipts-{pid}-{fresh_match}.tsv'
                rows = list(csv.DictReader(receipts.read_text(encoding='utf-8').splitlines(), delimiter='\t'))
                require(len(rows) == len(authoritative) >= 600 and [int(row['frame']) for row in rows] == list(range(len(rows))) and
                        all(row['sha256'] == authoritative.get(int(row['frame'])) for row in rows),
                        'replacement native frames differ from canonical journal')
                shutil.copyfile(receipts, output/receipts.name)
                frame = 300+100*seat
                build = re.search(rf'LAN NORMAL BUILD smoke frame{frame} slot{seat} army{seat} [^\r\n]+', tail)
                require(build is not None and 'queued=1 commandQueueDelta=1' in build[0], 'replacement native human build missing')
                require(fresh_manifest['decks'][str(seat)] == evidence[index]['deck'], 'replacement changed the selected human deck')
                fresh_evidence.append(dict(pid=pid, seat=seat, name=record['name'], build_frame=frame,
                    native_build=build[0], received_frames=len(rows), deck=fresh_manifest['decks'][str(seat)]))
            require({row['seat'] for row in fresh_evidence} == expected_seats, 'replacement duplicate/missing human seat')
            deadline = time.monotonic()+5
            while server.community.public.entries or server.community.public.offers or server.rooms or server.worker_cleanup:
                require(time.monotonic() < deadline, 'replacement retained queue/room/worker capacity')
                await asyncio.sleep(.05)
            report['replacement'] = dict(match=fresh_match, result=completed[-1]['result'], clients=fresh_evidence,
                received_frames=len(authoritative), survivor_sessions_retained=0 if args.practice_between else len(survivors),
                after_offline_practice=args.practice_between,
                journal_human_builds=journal_builds(output/'matches'/fresh_match/'frames.bin', fresh_evidence, len(authoritative), scheduling=scheduling))
            if targets:
                require(len(report['bot_pairings']) == 2 and not report.get('bot_pairing_error'),
                        report.get('bot_pairing_error', 'replacement bot matching missing'))
            report.update(remote_attempts=attempts, authentications=len(authenticated))
        if cosmetic_book:
            expected_matches = 2 if args.retry else 1
            require(len(frozen_matches) == expected_matches and len(queue_selections) == expected_matches*args.humans,
                    'complete team entries/matches missing')
            native = []
            for index, record in enumerate(clients):
                player, _ = identities[index]
                selected = cosmetic_seeds[index]
                own_entries = [value for value in queue_selections if value['profile'] == player]
                require([value['ticket'] for value in own_entries] == list(range(1, expected_matches+1)) and
                        all(value['catalog_sha256'] == cosmetic_book.sha256 and
                            cosmetic_book.validate_selection(value['slots']) == selected for value in own_entries),
                        'complete team queue intent changed or duplicated')
                for frozen in frozen_matches:
                    seats = [seat for seat, profile in frozen['profiles'].items() if profile == player]
                    require(len(seats) == 1 and set(frozen['cosmetics']) == set(frozen['profiles']),
                            'complete team server snapshot roster differs')
                    value = frozen['cosmetics'][seats[0]]
                    require(value['catalog_sha256'] == cosmetic_book.sha256 and
                            cosmetic_book.validate_selection(value['slots']) == selected,
                            'complete team server selection changed')
                snapshots = [json.loads(line.split('REMOTE COSMETICS frozen snapshot: ', 1)[1])
                             for line in record['log'].splitlines() if 'REMOTE COSMETICS frozen snapshot: ' in line]
                matches = re.findall(r'REMOTE COSMETICS SimPlayer passed: match=([0-9a-f]{32}) ', record['log'])
                expected_native = [value['match'] for value in frozen_matches]
                if args.disconnect == 'loading':
                    expected_native = expected_native[1:]
                require(matches == expected_native and len(snapshots) == len(matches) and
                        all(value['profile'] == cosmetic_profiles[index] and value['catalog_sha256'] == cosmetic_book.sha256 and
                            cosmetic_book.validate_selection(value['slots']) == selected for value in snapshots),
                        'native team full loadout/units proof missing or bound to another profile/match')
                saved = server.profiles.load_state(player, [])
                require(saved.cosmetics == selected and list(saved.deck) == list(own_entries[-1]['deck']),
                        'team return lost the saved full human loadout')
                native.append(dict(profile=player, local_profile=cosmetic_profiles[index], matches=matches, snapshots=snapshots))
            report['full_loadouts'] = dict(catalog=cosmetic_book.sha256, queue=queue_selections,
                server_matches=frozen_matches, native=native)
    except BaseException as error:
        report.update(passed=False, error=f'{type(error).__name__}: {error}', traceback=traceback.format_exc())
    finally:
        for record in clients:
            process = record.get('process')
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                await asyncio.to_thread(process.wait, timeout=15)
                try:
                    log = read_native_log(game, process.pid, since_tick=record['tick'])
                    (output/f'native-{process.pid}.log').write_text(log, encoding='utf-8')
                    for name in re.findall(r'file=(match-search-\d+-\d+-\d+-\w+\.png)', log):
                        source = runtime/name
                        if source.is_file():
                            shutil.copyfile(source, output/name)
                except Exception as error:
                    report.update(passed=False, evidence_error=f'{type(error).__name__}: {error}')
            if record.get('job') is not None:
                record['job'].close()
            record['task'].cancel()
        await asyncio.gather(*(record['task'] for record in clients), return_exceptions=True)
        for record in clients:
            writer = record['writer']
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), 2)
            except (OSError, TimeoutError):
                writer.transport.abort()
        for sock in sockets:
            sock.close()
        await asyncio.gather(*(observer.close() for observer in observers))
        await server.close()
        await asyncio.gather(*(worker.close() for worker in workers))
        remove_test_pki(pki_folder)
        if gate_created:
            require(gate_path.resolve().parent == runtime.resolve() and gate_path.is_file() and not gate_path.is_symlink(),
                    'owned diagnostic gate path changed')
            gate_path.unlink()
        if retry_gate_created:
            require(retry_gate_path.resolve().parent == runtime.resolve() and retry_gate_path.is_file() and not retry_gate_path.is_symlink(),
                    'owned retry gate path changed')
            retry_gate_path.unlink()
        if practice_gate_created:
            require(practice_gate_path.resolve().parent == runtime.resolve() and practice_gate_path.is_file() and not practice_gate_path.is_symlink(),
                    'owned practice gate path changed')
            practice_gate_path.unlink()
        audit.close()
        cleanup = []
        for worker in workers:
            match = next((row['match'] for row in events if row['event'] == 'worker_started' and row['worker_pid'] == worker.pid), None)
            released = any(row['event'] == 'worker_released' and row['match'] == match and row['worker_pid'] == worker.pid for row in events)
            reaped = worker.process.poll() is not None and worker._cleanup_task is not None and worker._cleanup_task.done() and not worker._stderr_thread.is_alive()
            cancelled = bool(fault and args.disconnect == 'running' and match == fault['match'] and released and
                             worker.process.poll() == 1 and (worker.failure or '').startswith('CancelledError:'))
            cleanup.append(dict(pid=worker.pid, match=match, exit_code=worker.process.poll(), failure=worker.failure,
                stderr_tail=worker.stderr_tail[-4096:], owned_resources_reaped=reaped, expected_cancelled_request=cancelled,
                passed=reaped and ((worker.process.poll() == 0 and not worker.failure) or cancelled)))
        report.update(elapsed_seconds=time.monotonic()-started, worker_cleanup=cleanup,
            owned_processes_reaped=all(record.get('process') is None or record['process'].poll() is not None for record in clients),
            cleanup='forced owned termination, not native Quit', gate_removed=not any(path.exists() for path in (gate_path, retry_gate_path, practice_gate_path)), source_sha256_at_finish=source_hashes())
        report['source_files_unchanged'] = report['source_sha256_at_start'] == report['source_sha256_at_finish']
        clean = all(row['passed'] for row in cleanup)
        if not clean:
            report.setdefault('error', 'worker cleanup failed; see worker_cleanup')
        report['passed'] &= clean and report['owned_processes_reaped'] and report['gate_removed'] and report['source_files_unchanged']
        if args.shared_settings:
            report['shared_settings_after'] = startup_probe.shared_state(args.shared_settings.resolve())
            report['shared_settings_unchanged'] = report['shared_settings_before'] == report['shared_settings_after']
            report['passed'] &= report['shared_settings_unchanged']
        (output/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key: report[key] for key in ('passed', 'error', 'elapsed_seconds', 'received_frames', 'full_human_group') if key in report}))
    return 0 if report['passed'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('game', 'assets', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--auto-ratings', nargs=2, type=int, help='verify saved Auto ratings in a private 1v1 or co-op match')
    parser.add_argument('--bot-targets', nargs=2, type=int, help='verify paired co-op AI targets and frozen modifiers')
    parser.add_argument('--mode', type=int, choices=(1, 2, 5), default=5)
    parser.add_argument('--startup-retry', action='store_true', help='inject pre-world failures before a real co-op match')
    parser.add_argument('--elapsed-startup-retry', action='store_true',
                        help='run the startup retry probe with a real 45-second first timeout')
    parser.add_argument('--complete-tutorial', action='store_true', help='play the Settings tutorial to completion before matchmaking')
    parser.add_argument('--tutorial-first', action='store_true', help='enter and leave Settings tutorial before matchmaking')
    parser.add_argument('--party-cancel', action='store_true', help='cancel a 2v2 party search and retry')
    parser.add_argument('--party-pages', action='store_true', help='add 33 private TLS directory peers and invite from page two')
    parser.add_argument('--party', action='store_true', help='form a native party before public Play')
    parser.add_argument('--humans', type=int, choices=(2, 3, 4), default=2)
    parser.add_argument('--scheduling', choices=('buffered','arrival'), default='buffered')
    parser.add_argument('--expected-helper-sha256', help='required exact helper identity for arrival qualification')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--visible', action='store_true')
    parser.add_argument('--ordinary-player', action='store_true', help='use ordinary Start Client options before owned automation')
    parser.add_argument('--shared-settings', type=Path, help='read-only baseline for original shared native settings')
    parser.add_argument('--cosmetics-selection', type=Path, help='accepted native seed; qualifies full loadouts with distinct installed portraits')
    parser.add_argument('--disconnect', choices=('loading', 'running'),
                        help='explicitly close the first owned client TLS peer; qualify native abort cleanup, not a completed match')
    parser.add_argument('--retry', action='store_true', help='after qualifying first-match cleanup, release a separate gate for a completed graphical replacement match')
    parser.add_argument('--practice-between', action='store_true', help='qualify one local Try Deck match per process between remote matches')
    args = parser.parse_args()
    require(os.name == 'nt' and args.output.resolve().is_relative_to(ROOT/'local') and 120 <= args.timeout <= 900,
            'bounded Windows/ignored probe required')
    require(args.humans <= len(q.MODES[args.mode][1]), 'too many humans for public mode')
    require(not args.retry or (args.disconnect or args.practice_between) and args.humans == len(q.MODES[args.mode][1]),
            'retry probe requires a disconnect or practice transition, and a complete human group')
    require(not args.practice_between or args.retry, 'practice transition requires a gated remote retry')
    return asyncio.run(run(args))


if __name__ == '__main__':
    raise SystemExit(main())
