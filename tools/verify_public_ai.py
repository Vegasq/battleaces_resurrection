"""Opt-in native local AI combat/results/rematch and mode-switch verification.

Runs the real unified launcher with no server/CA/invite and explicit diagnostic
flags. Offline mode uses the ordinary unified launcher with -play-offline while
retaining the public-queue capability switch; fixed ratings are seeded only in
the generated private profile.
Native Play, build, surrender and Continue are automated; hidden by default.
Forced owned teardown does not qualify native Quit, visible UI or online queues.
Optional --search-smoke cancels before building and at the original map callback,
then retries successfully. It retains original Unity UI screenshots for review.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading
import time
import traceback
from unittest import mock

from client_patch.transport import client, launcher
from server.worker_client import _WindowsJob
from tools.run_secure_match import read_native_log
from tools.verify_custom_lobby import require, source_hashes as core_hashes
from tools.verify_practice_ai import movement_evidence

ROOT = Path(__file__).resolve().parents[1]
PAIRING = re.compile(r'AI ladder pairing: player=(\d+) opponent=(\d+) fixed=([01]) mode=(\d+)')
RATINGS = re.compile(r'Match loading event=ratings source=practice ticket=(\d+) identity=(\S+) '
                     r'stage=(\w+) pending=([01]) visible=([01]) nativeVisible=([01]) rendererFailed=([01])')
RESULT = re.compile(r'AI ladder result: before=(\d+) opponent=(\d+) won=([01]) after=(\d+) match=([a-f0-9]{32})')


def source_hashes():
    paths = [Path(__file__), ROOT/'tools/verify_practice_ai.py', ROOT/'tools/run_secure_match.py']
    paths += list((ROOT/'client_patch/transport').glob('*.py'))
    return core_hashes() | {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def ladder_record_path(game, profile):
    if not re.fullmatch(r'publicai_[0-9a-f]{12}', profile):
        raise ValueError("AI rating requires this verifier's generated private profile")
    return game/'.battleaces-resurrection'/'profiles'/profile/'ai-ladder.txt'


def verify_ladder_evidence(log, game, profile, modes, *, fixed_rating=None, cancelled_attempts=0, graduated=False):
    """Bind completed public-AI matches to their private rating record and UI event."""
    starts = list(re.finditer(r'Practice requested: match=([0-9a-f]{32}) mode=([1245]) ', log))
    require(len(starts) == len(modes) + cancelled_attempts, 'ladder match start count differs')
    ladder_modes = [mode for mode in modes if mode != 4]
    if not ladder_modes:
        require(fixed_rating is None, 'fixed rating requested without a ladder match')
        return None

    pairings = [tuple(map(int, row.groups())) for row in PAIRING.finditer(log)]
    require(len(pairings) == len(ladder_modes) + cancelled_attempts, 'AI ladder pairing count differs')
    expected_fixed = fixed_rating is not None
    expected_player = 1000
    wins = 5 if graduated else 0
    results, ratings = [], []
    completed_pairings = pairings[-len(ladder_modes):]
    for index, mode in enumerate(modes):
        start_index = cancelled_attempts + index
        segment = log[starts[start_index].start():starts[start_index+1].start() if start_index+1 < len(starts) else len(log)]
        if mode == 4:
            require('AI ladder result:' not in segment and 'Match loading event=ratings ' not in segment,
                    'Try Deck must not use ladder rating')
            continue
        player, opponent, fixed, pair_mode = completed_pairings.pop(0)
        require(pair_mode == mode and fixed == int(expected_fixed), 'AI ladder pairing mode/fixed flag differs')
        require(player == expected_player, 'AI ladder pairing player rating differs from prior result')
        if expected_fixed:
            require(opponent == fixed_rating, 'fixed AI rating differs from requested value')
        else:
            expected_opponent = ((player + 24) // 50) * 50
            require(opponent == expected_opponent, 'automatic AI rating is not the nearest 50-point interval')

        events = list(RATINGS.finditer(segment))
        require(len(events) == 1, 'native MMR loading event missing or duplicated')
        event = events[0]
        require(event.group(2) == starts[start_index][1] and event.group(3) == 'preparing',
                'rating event belongs to another game or stage')
        require(event.group(4) == event.group(5) == event.group(6) == '1' and event.group(7) == '0',
                'MMR loading event was not natively visible')
        ratings.append(dict(player=player, opponent=opponent, fixed=bool(fixed), ticket=int(event.group(1))))

        outcomes = list(RESULT.finditer(segment))
        if expected_fixed:
            require(not outcomes, 'fixed practice match wrote a ranked result')
        else:
            require(len(outcomes) == 1, 'AI ladder result missing or duplicated')
            result = tuple(outcomes[0].groups())
            before, result_opponent, won, after = map(int, result[:4])
            require(before == player and result_opponent == opponent and result[4] == starts[start_index][1],
                    'AI ladder result does not match its frozen pairing')
            expected = 1 / (1 + 10 ** ((opponent - player) / 400))
            require(after == max(0, min(2000, math.floor(player + 64 * (won - expected) + 0.5))),
                    'AI ladder result differs from the Elo update')
            results.append(dict(before=before, opponent=result_opponent, won=bool(won), after=after,
                                match=result[4]))
            expected_player = after
            if mode == 1 and won:
                wins = min(wins + 1, 5)

    path = ladder_record_path(game, profile)
    require(path.is_file(), 'private AI rating record was not persisted')
    record = path.read_bytes()
    if expected_fixed:
        expected_record = f'1000 {fixed_rating}\n'.encode('ascii')
        require(record == expected_record, 'fixed practice rating record changed')
    else:
        progress = '' if wins == 5 else f' {wins}'
        expected_record = f'{expected_player} -1{progress}\n'.encode('ascii')
        require(record == expected_record, 'persisted auto rating differs from final native result')
    return dict(pairings=ratings, results=results, record_path=str(path), record=record.decode('ascii'),
                fixed=expected_fixed)


def search_evidence(log, game, output, pid, matches):
    starts = list(re.finditer(r'Native search began: ticket=(\d+) mode=1 nativeStatus=5 originalPanel=1', log))
    tickets = [int(row[1]) for row in starts]
    require(len(tickets) == matches+2 and tickets == sorted(set(tickets)), 'search generation count/order')
    cancelled = [int(row[1]) for row in re.finditer(r'Public search cancelled: ticket=(\d+) builderReturned=[01] nativeWorld=0', log)]
    found = [int(row[1]) for row in re.finditer(r'Native search match accepted: ticket=(\d+) status=7', log)]
    joined = [int(row[1]) for row in re.finditer(r'Native search joining signal: ticket=(\d+) mode=1 activeConnection=1 originalRouter=1', log)]
    require(cancelled == tickets[:2] and found == joined == tickets[2:], 'cancelled or stale search started a world')
    require(log.count('Public map callback discarded: ') == 1, 'pending builder cancellation not exercised')
    require(log.count('Native search original Cancel invoked: ') == 2, 'original Cancel callback count')
    require(log.count('Native search button: ') == len(tickets), 'original Searching button not observed')
    require(log.count('Native search stale ticket rejected: ') == len(tickets)-1, 'stale generation guard not exercised')
    # An accepted solo game switches to the local loading canvas. Neither
    # cancelled search may display it before the original search accepts.
    accepted_at = log.find('Native search match accepted:')
    require(accepted_at >= 0 and 'Match loading UI created:' not in log[:accepted_at],
            'public search showed the loading overlay before acceptance')
    require(log.count('Match loading event=ratings source=practice ') == matches,
            'ratings must be shown once per accepted solo match')
    timers = {}
    for ticket in tickets:
        seconds = [int(row[1]) for row in re.finditer(rf'Native search timer: ticket={ticket} seconds=(\d+)', log)]
        require(seconds and seconds[0] == 0 and seconds[-1] >= 1 and seconds == sorted(set(seconds)), 'native elapsed timer did not advance')
        timers[str(ticket)] = seconds
    captures = []
    for row in re.finditer(r'Native search capture requested: file=(match-search-\d+-\d+-\d+-\w+\.png) ticket=(\d+) event=(\w+) frame=(\d+)', log):
        filename, ticket, event, frame = row.groups()
        require(filename.startswith(f'match-search-{pid}-') and int(ticket) in tickets, 'foreign search screenshot')
        source = game/'investigation/runtime'/filename
        require(source.is_file() and source.stat().st_size > 1024, 'missing native search screenshot: '+filename)
        data = source.read_bytes()
        require(data.startswith(b'\x89PNG\r\n\x1a\n'), 'search screenshot is not PNG')
        shutil.copyfile(source, output/filename)
        captures.append(dict(file=filename, ticket=int(ticket), event=event, frame=int(frame), sha256=hashlib.sha256(data).hexdigest()))
    for ticket in tickets:
        require(any(row['ticket'] == ticket and row['event'] == 'searching' for row in captures), 'missing search-state capture')
    require(any(row['event'] == 'joining' for row in captures), 'missing joining-state capture')
    return dict(tickets=tickets, cancelled=cancelled, accepted=found, elapsed_seconds=timers,
        screenshots=captures, native_cancel='automated callback, not mouse input',
        visual_review='pending pixel inspection; hidden Unity windows may produce black captures',
        limits='local 1v1 only; no online queue, timeout or remote late-response qualification')


def run(args):
    require(os.name == 'nt' and 120 <= args.timeout <= 1800, 'bounded Windows probe required')
    modes=[int(value) for value in args.modes.split(',')] if args.modes else [args.mode]*args.matches
    require(1 <= len(modes) <= 8 and all(mode in (1,2,4,5) for mode in modes), 'unsupported mode sequence')
    matches=len(modes)
    require(not args.telemetry_audit or matches <= 3,
            'telemetry audit supports at most three local matches within its stage budget')
    require(1200 <= args.frames <= 3600, 'bounded frame count required')
    require(not args.search_smoke or (not args.modes and args.mode == 1), 'cancellation probe currently covers repeated mode1')
    require(not args.profile or 1 in modes, 'profile override applies only to mode1')
    require(args.fixed_rating is None or 0 <= args.fixed_rating <= 2000, 'fixed rating must be in 0..2000')
    require(args.fixed_rating is None or any(mode != 4 for mode in modes),
            'fixed rating requires at least one public AI match')
    game, output = args.game.resolve(), args.output.resolve()
    require(output.is_relative_to(ROOT/'local'), 'evidence must remain under ignored local/')
    output.mkdir(parents=True, exist_ok=False)
    path = output/'client.json'
    settings = client.defaults(game); settings['display_name'] = 'Public AI Tester'
    settings['local_profile'] = 'publicai_' + secrets.token_hex(6)
    rating_path = ladder_record_path(game, settings['local_profile'])
    rating_path.parent.mkdir(parents=True, exist_ok=False)
    if args.skip_intro:
        # This is the game's own "already watched" setting. Set it only in
        # this verifier's freshly created, isolated profile.
        (rating_path.parent/'gameconfig-localuser.toml').write_bytes(b'[account]\nPlayIntroCinematic = false\n')
    if args.fixed_rating is not None:
        with rating_path.open('xb') as stream:
            stream.write(f'1000 {args.fixed_rating}\n'.encode('ascii'))
    elif args.profile:
        # A forced public bot belongs to the pool after Proving Grounds.
        with rating_path.open('xb') as stream:
            stream.write(b'1000 -1\n')
    else:
        require(not rating_path.exists(), 'generated AI profile already contains a rating record')
    path.write_text(json.dumps(settings, indent=2), encoding='utf-8')
    report = dict(passed=False, utc=datetime.now(timezone.utc).isoformat(), scope=__doc__, requested_modes=modes,
                  source_sha256_at_start=source_hashes(), offline=args.offline,
                  private_profile=settings['local_profile'], fixed_rating=args.fixed_rating)
    process = job = monitor = None
    started, tick, log = time.monotonic(), None, ''

    def watch():
        nonlocal log
        try:
            while True:
                require(process.poll() is None, 'client exited before public AI completion')
                log = read_native_log(game, process.pid, since_tick=tick)
                require(not any(marker in log for marker in ('Client lifecycle invariant failed:',
                    'Local menu initialization failed:', 'Offline initialization failed:',
                    'Practice stopped in ', 'Dedicated native Play could not ready lobby:',
                    'Offline loop stopped in ', 'Offline status: native search',
                    'Native search failure cleanup:')), 'native public AI failed; see logs')
                if f'Practice returned: completed={matches} mode={modes[-1]} seat=-1 presenceRetained=0 standalone=1' in log:
                    report['native_lifecycle_complete'] = True
                    break
                require(time.monotonic()-started < args.timeout, 'native public AI deadline reached')
                time.sleep(.25)
        except BaseException as error:
            report.update(error=f'{type(error).__name__}: {error}', traceback=traceback.format_exc())
        finally:
            if process.poll() is None: process.terminate()

    def spawn(config, remote, options, child):
        nonlocal process, job, monitor, tick
        command = launcher.game_arguments(config, None, child.fileno(), options)
        require(command.count('-public-queue-experimental') == 1,
                'ordinary unified launcher queue switch contract differs')
        require('-unified-client' in command, 'ordinary unified launcher switch missing')
        if args.offline:
            require('-play-offline' in command, 'ordinary offline launch did not select -play-offline')
        else:
            command.remove('-public-queue-experimental')
        command.append('-noaudio')
        require(not any('smoke' in value or 'audit' in value for value in command), 'normal launcher added diagnostics')
        command[command.index('-logFile')+1] = str(output/'game.log')
        command += ['-public-ai-experimental', '-public-ai-smoke', '-practice-ai-smoke',
                    f'-public-ai-smoke-mode={args.mode}',
                    f'-practice-ai-smoke-matches={matches}', f'-practice-ai-smoke-frames={args.frames}',
                    '-lan-smoke', '-lan-audit']
        if args.telemetry_audit: command.append('-telemetry-audit')
        if matches > 1: command.append('-practice-ai-deck-smoke')
        if args.modes: command.append('-practice-ai-smoke-modes='+','.join(map(str,modes)))
        if args.profile: command.append(f'-public-ai-smoke-profile={args.profile}')
        if args.natural: command.append('-practice-ai-smoke-natural')
        if args.search_smoke: command.append('-match-search-smoke')
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 5 if args.visible else 0
        startup.lpAttributeList = {'handle_list': [child.fileno()]}
        clock = ctypes.WinDLL('kernel32').GetTickCount64; clock.restype = ctypes.c_ulonglong
        tick = clock()
        try:
            child.set_inheritable(True)
            process = subprocess.Popen(command, cwd=game, startupinfo=startup,
                creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
        finally: child.set_inheritable(False)
        job = _WindowsJob(process.pid)
        manifest = json.loads((game/'.battleaces-resurrection/patch-manifest.json').read_text())
        actual_helper = hashlib.sha256((game/'BattleAcesOffline.dll').read_bytes()).hexdigest()
        actual_assembly = hashlib.sha256((game/'GameAssembly.dll').read_bytes()).hexdigest()
        require(actual_helper == manifest.get('helper_sha256') and actual_assembly == manifest.get('patched_sha256'),
                'installed DLL SHA does not match the source-owned patch manifest')
        report.update(game_pid=process.pid, launch_tick=tick, client_arguments=command,
                      helper_sha256=actual_helper, game_assembly_sha256=actual_assembly,
                      visible_window=args.visible, offline_play_offline='-play-offline' in command,
                      public_queue_switch_retained='-public-queue-experimental' in command,
                      local_fallback_queue_switch_removed=not args.offline)
        (output/'process.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        monitor = threading.Thread(target=watch, name='public-ai-monitor')
        monitor.start()
        return process

    try:
        with (mock.patch.object(launcher, 'spawn_game', side_effect=spawn),
              mock.patch.object(launcher.tls, 'open_verified_connection', side_effect=AssertionError('unexpected remote connection')) as connect,
              mock.patch.object(launcher, 'read_credential_file', side_effect=AssertionError('unexpected invite read')) as invite):
            launch_args = ['--config', str(path)] + (['--offline'] if args.offline else [])
            report['launcher_return_code'] = client.main(launch_args)
            if monitor is not None: monitor.join(timeout=15)
            require(report.get('native_lifecycle_complete') and 'error' not in report, report.get('error', 'public AI lifecycle incomplete'))
            require(connect.call_count == invite.call_count == 0, 'offline public AI required remote connection/invite')
        starts = list(re.finditer(r'Practice requested: match=([0-9a-f]{32}) mode=([1245]) ', log))
        attempts = matches + (2 if args.search_smoke else 0)
        require(len(starts) == attempts and len({s[1] for s in starts}) == attempts, 'public match identities/count incorrect')
        require(log.count('owner=local-practice nativeIdle=1') == attempts, 'native world ownership release count mismatch')
        for mode in (1,2,4,5):
            marker=('PRACTICE SMOKE original EditDeck mode4 callback: owned=1 visible=1 interactable=1 preamble=1' if mode==4 else
                    f'PUBLIC AI SMOKE original mode{mode} OnMapSelected: owned=1 visible=1 interactable=1 preamble=1')
            expected=modes.count(mode)+(2 if args.search_smoke and mode==1 else 0)
            require(log.count(marker)==expected, 'native intent count mismatch: '+marker)
        if args.search_smoke:
            report['native_search'] = search_evidence(log, game, output, process.pid, matches)
            starts = starts[2:]
        require([int(start[2]) for start in starts]==modes,'native mode order differs from requested sequence')
        report['ai_ladder'] = verify_ladder_evidence(log, game, settings['local_profile'], modes,
            fixed_rating=args.fixed_rating, cancelled_attempts=2 if args.search_smoke else 0, graduated=bool(args.profile))
        from tools.match_loading_evidence import check as check_loading
        report['loading'] = check_loading(log, game, output, process.pid, source='practice', ready=matches)
        require(log.count('Practice AI JoinedGame delivered:') == sum(1 if mode in (1,4) else 3 for mode in modes), 'not every bot joined exactly once')
        for marker in ('Practice native EndOfGameResponse delivered;',
                       'PRACTICE SMOKE native Continue (automated)'):
            require(log.count(marker) == matches, 'native lifecycle count mismatch: ' + marker)
        report['matches'] = evidence = []; practice_settings=[]
        proving_wins = 5 if args.profile or args.fixed_rating is not None else 0
        for index, start in enumerate(starts):
            mode=modes[index];bots_per_match=1 if mode in (1,4) else 3
            segment = log[start.start():starts[index+1].start() if index+1 < len(starts) else len(log)]
            if mode==4:
                difficulty=re.search(r'Practice difficulty snapshot: selected=(\w+) modifierProfile=(17|18|19) tuningProfile=(18|19)',segment)
                require(difficulty is not None,'practice difficulty/tactics snapshot missing')
                practice_settings.append(difficulty.groups())
            else:
                difficulty=re.search(r'Public AI difficulty snapshot: selected=(\w+) modifierProfile=(17|18|19) practiceSelectionUnchanged=1',segment)
                require(difficulty is not None,'local AI preset snapshot missing')
            armies = [json.loads(line.split('Practice army snapshot: ', 1)[1])
                      for line in segment.splitlines() if 'Practice army snapshot: ' in line]
            require(len(armies) == bots_per_match+1, 'local roster size mismatch')
            require([army.get('armyId', 0) for army in armies] == list(range(len(armies))), 'local army order mismatch')
            require([army.get('allianceId', 0) for army in armies] == [index%2 for index in range(len(armies))], 'authored team alliances changed')
            human = armies[0]
            require(human['players'][0]['playerHandleWithName']['playerName'] == settings['display_name'], 'configured human name lost')
            resource_path = game/'investigation/runtime'/f'lan-resources-{process.pid}-{start[1]}.tsv'
            shutil.copy2(resource_path, output/resource_path.name)
            with resource_path.open(encoding='utf-8') as source:
                rows = list(csv.DictReader(source, delimiter='\t'))
            bot_evidence = []
            names = {settings['display_name']}
            for seat, bot in enumerate(armies[1:], 1):
                bot_name = bot['players'][0]['playerHandleWithName']['playerName']
                profile = bot['players'][0]['aiProfileId']
                expected_profiles = (int(difficulty[3]),) if mode==4 else (58,62,63,64) if mode==1 else (59,) if mode==2 or seat==2 else (60,)
                if mode == 1 and proving_wins < 5:
                    expected_profiles = ((7, 10, 11, 57, 61)[proving_wins],)
                    outcome = RESULT.search(segment)
                    if outcome and int(outcome[3]):
                        proving_wins += 1
                require((bot_name=='Practice AI') == (mode==4) and bot_name not in names and profile in expected_profiles, 'local roster identity/pool mismatch')
                names.add(bot_name)
                if args.profile and mode==1: require(profile == args.profile, 'forced qualification profile not used')
                if mode!=4: require(bot.get('portraitId') and bot.get('bannerId'), 'public bot avatar missing')
                require(f'Practice effective AI profile: id={profile} expectedTableEntry=1' in segment, 'native AI did not use frozen public profile')
                bindings = [line for line in segment.splitlines() if 'Public AI identity binding: phase=result ' in line and line.endswith(f'army={seat}')]
                if mode!=4: require(bindings, 'native result name/AI/cosmetic bindings not observed for seat '+str(seat))
                moved, ordered = movement_evidence(segment, set(bot['deck']['units']), seat)
                require(bool(moved & ordered), 'bot did not produce and autonomously move units: '+str(seat))
                supply = max((int(row['current_supply']) for row in rows if row['viewer'] == str(seat%2) and row['army'] == str(seat)), default=0)
                require(supply > 0, 'bot produced no native unit supply: '+str(seat))
                require(segment.count(f'Practice native JoinArmy validated: army={seat} ') == 1, 'bot deck/army join not validated exactly once')
                bot_evidence.append(dict(seat=seat, profile=profile, bot_name=bot_name, portrait=bot.get('portraitId',0), banner=bot.get('bannerId',0),
                    bot_deck=bot['deck']['units'], bot_max_supply=supply, ordered_moving_units=sorted(moved & ordered), result_identity_binding=bool(bindings)))
            require(f'Local AI all ready: bots={bots_per_match} sharedSimulation=1 producers={bots_per_match+1}' in segment, 'all-bot readiness gate not observed')
            evidence.append(dict(match=start[1], mode=mode, human_deck=human['deck']['units'], bots=bot_evidence,
                difficulty=difficulty[1], **bot_evidence[0],
                in_game_identity_binding='Public AI identity binding: phase=in-game ' in segment))
        if args.natural: require('PRACTICE SMOKE native ConcedeGame' not in log, 'natural probe surrendered')
        for previous,current in zip(evidence,evidence[1:]):
            require(previous['human_deck']!=current['human_deck'],'edited human deck did not reach next mode/rematch')
            if previous['mode']==current['mode']==1: require(previous['bot_name']!=current['bot_name'],'public1v1 bot name did not vary')
        require(len(set(practice_settings))<=1,'public play changed the practice difficulty selection')
        report['practice_difficulty_snapshots']=practice_settings
        if args.telemetry_audit:
            from tools.verify_telemetry_audit import verify_lines
            report['telemetry'] = verify_lines(log.splitlines(), expected_sha256=hashlib.sha256((game/'UnityPlayer.dll').read_bytes()).hexdigest(),
                required_stages=('startup-after-engine-init','menu') + ('ingame','postgame','menu') * matches)
            require(report['telemetry']['passed'], 'local public mode telemetry snapshots incomplete')
        report.update(passed=True, remote_connections=0, invite_reads=0)
    except BaseException as error:
        report.update(passed=False, error=report.get('error', f'{type(error).__name__}: {error}'))
        raise
    finally:
        if process is not None:
            if process.poll() is None: process.terminate()
            process.wait(timeout=15)
            try:
                (output/f'native-{process.pid}.log').write_text(read_native_log(game, process.pid, since_tick=tick), encoding='utf-8')
            except Exception as error:
                report.update(passed=False, evidence_error=f'{type(error).__name__}: {error}')
        if monitor is not None: monitor.join(timeout=15)
        if job is not None: job.close()
        report.update(elapsed_seconds=time.monotonic()-started, owned_process_reaped=process is None or process.poll() is not None,
                      source_sha256_at_finish=source_hashes())
        report['source_files_unchanged'] = report['source_sha256_at_start'] == report['source_sha256_at_finish']
        report['passed'] &= report['owned_process_reaped'] and report['source_files_unchanged']
        (output/'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print('Evidence: ' + str(output/'verification.json'))
    require(report['passed'], 'public AI qualification failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('game', 'output'): parser.add_argument('--'+key, type=Path, required=True)
    parser.add_argument('--offline', action='store_true', help='use the ordinary unified --offline / -play-offline launcher path')
    parser.add_argument('--skip-intro', action='store_true', help='disable cinematic only for the disposable test profile')
    parser.add_argument('--fixed-rating', type=int, help='seed an exact AI rating in this run\'s private profile; do not update it')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--frames', type=int, default=3600)
    parser.add_argument('--matches', type=int, choices=(1, 2), default=2)
    parser.add_argument('--profile', type=int, choices=(58, 62, 63, 64))
    parser.add_argument('--mode', type=int, choices=(1, 2, 5), default=1)
    parser.add_argument('--modes', help='explicit sequence of up to eight modes1,2,4,5; includes original Edit Deck for mode4')
    parser.add_argument('--natural', action='store_true', help='wait for a natural result; never surrender automatically')
    parser.add_argument('--search-smoke', action='store_true')
    parser.add_argument('--visible', action='store_true', help='show the owned window for native UI capture/review')
    parser.add_argument('--telemetry-audit', action='store_true', help='review read-only native fields through the local public result/menu')
    run(parser.parse_args())
