"""Isolated headless original AI + Simulation proof; no Unity client or service.

Uses locally imported assets and real native decisions, including the original
four-army maps with --catalog-bots. Does not qualify graphical clients,
four-player transport, public queues or online fallback. --novice-target uses
simple scripted player commands against the actual AI. Only target 5
requires a novice victory. The other targets serve as controls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import traceback

from server.ai_rules import RuleBook
from server.assets import verify_assets
from server.bot_catalog import BotCatalog
from server.game_data import GameTemplate, encode_frame, encode_player_input
from server.native_ai import NativeAI
from server.native_simulation import NativeSimulation
from server.protobuf_wire import field_bytes, field_uint, get_bytes, get_repeated_bytes, get_repeated_uint, get_uint
from server.worker_client import _WindowsJob
from tools.verify_custom_lobby import require, source_hashes as core_hashes

ROOT = Path(__file__).resolve().parents[1]


def source_hashes():
    return core_hashes() | {'tools/verify_native_ai.py': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def novice_match(args, template, catalog, book, report):
    """Wait a minute, build the first unit every five seconds, attack every thirty."""
    from server.protobuf_wire import field_packed_uint

    def execute(kind, ability, ids, command):
        group = field_uint(1, kind) + field_uint(2, ability) + field_packed_uint(3, ids)
        return field_bytes(1, field_bytes(1, group) + field_bytes(3, command))

    rng = random.Random(args.selection_seed)
    choices = {}
    for slot in template.armies:
        if slot % 2:
            choices[slot] = catalog.choose(args.mode, target=args.novice_target, randbelow=rng.randrange,
                                          excluded_names=[c.name for c in choices.values()])
    bots = {s: c.profile for s, c in choices.items()}
    roster = [dict(slot=s, name=choices[s].name, ai_profile_id=bots[s]) if s in bots
              else dict(slot=s, name=f'Beginner {s}') for s in template.armies]
    match = template.build_match(roster, dict(template.default_decks) | {s: c.deck.units for s, c in choices.items()},
                                 seed=862431, bot_choices=choices)
    report.update(mode=args.mode, target=args.novice_target, seed=args.selection_seed, bots=bots,
                  decks=dict(match.decks_by_slot), strength={s:c.strength for s,c in choices.items()},
                  game_hash=match.raw_sha256)
    attack_orders = {}
    cores, counts, units, damage = {}, dict.fromkeys(bots, 0), {}, {}
    with NativeSimulation(match.raw_game_data, args.assets/'Simulation.dll') as sim, NativeAI(
            sim, match.game_config, dll_path=args.assets/'aiprogram.dll', rules=book.rules,
            default_profile=book.default_profile, bots=bots) as ai:
        for frame in range(args.frames):
            decisions = ai.commands()
            inputs = {}
            if frame and frame % 100 == 0:
                state = sim.state(include_entities=True)
                if state['game_state']['complete']: break
                entities = {e['id']: e for e in state['entities'] if 'type' in e}
                if frame == 100:
                    for s in template.armies:
                        builders = [(e['id'], e['type'], a) for e in entities.values() if e.get('army') == s
                                    for a in template.entity_abilities[e['type']] if template.build_ability_slots.get(a) == 0]
                        cores[s] = min(builders)
                    report['cores'] = {s:entities[v[0]] for s,v in cores.items()}
                if frame == 1200:
                    damage = {s:entities[c[0]]['current_damage'] for s,c in cores.items() if s not in bots}
            for s in template.armies:
                actions = list(decisions.get(s, ()))
                if s in bots: counts[s] += len(actions)
                else: require(not actions, 'AI controlled a novice slot')
                if frame == 0:
                    join = field_uint(1, s) + field_bytes(2, match.deck_messages_by_slot[s])
                    for target, source in ((3, 5), (4, 6)):
                        value = get_uint(match.armies_by_slot[s], source)
                        if value: join += field_uint(target, value)
                    actions.append(field_bytes(3, join))
                elif s not in bots and frame >= 1200 and frame % 100 == 0:
                    core, kind, ability = cores[s]
                    if core in entities:
                        actions.append(execute(kind, ability, [core], field_bytes(1, b'')))
                    basic = match.decks_by_slot[s][0]
                    army = [i for i,e in entities.items() if e.get('army') == s and e['type'] == basic]
                    units[s] = max(units.get(s, 0), len(army))
                    if frame % 600 == 0 and army:
                        targets = [cores[b][0] for b in bots if cores[b][0] in entities]
                        if targets:
                            enemy = cores[s+1][0]
                            target = enemy if enemy in targets else targets[0]
                            attack_orders.setdefault(s, []).append(dict(frame=frame, target=target, units=len(army)))
                            actions.append(execute(basic, 88, army, field_bytes(2, field_uint(1, target))))
                inputs[s] = encode_player_input(match.identities_by_slot[s], actions)
            sim.process_frame(encode_frame(frame, inputs))
        result = sim.state()['game_state']
        report.update(game_state=result, final_frame=sim.frame, opening_damage=damage,
                      max_basic_units=units, bot_actions=counts, attack_orders=attack_orders)
        require(len(damage) == len(bots) and all(counts.values()), 'opening or AI activity missing')
        require(len(units) == len(bots) and all(units.values()), 'missing basic units')
        require(result['complete'] and result['winning_alliance'] in (0, 1), 'no decisive result')
        # Native AI may concede when its base is overwhelmed. Never inject
        # surrender, and reject any concession from a scripted player.
        require(result['army_conceded_flag'] & ~sum(1 << b for b in bots) == 0, 'unexpected player surrender')
        require(set(attack_orders) == set(template.armies) - set(bots)
                and all(orders[0]['frame'] < result['game_over_frame'] for orders in attack_orders.values()),
                'missing basic-unit attack before game ended')
        report['novice_win'] = result['winning_alliance'] == 0
        if args.novice_target == 5:
            require(not any(damage.values()), 'core damaged before the first minute')
            require(report['novice_win'], 'novice lost on Beginner')


def child(args):
    began = time.monotonic()
    report = dict(passed=False, scope=__doc__, pid=os.getpid(), source_sha256_at_start=source_hashes())
    output, assets = args.output.resolve(), args.assets.resolve()
    try:
        verify_assets(assets)
        book = RuleBook(assets)
        map_name = {1: 'map-1v1.pb.gz', 2: 'map-2v2.pb.gz', 5: 'map-2vai.pb.gz'}[args.mode]
        template = GameTemplate.load(assets/map_name, catalog_path=assets/'unit-catalog.json',
                                     descriptors_path=assets/'descriptors')
        if args.novice_target is not None:
            require(args.mode in (1, 5) and not args.decks and not args.catalog_bots, 'use novice alone in 1v1 or co-op')
            novice_match(args, template, BotCatalog(assets, template=template, rules=book), book, report)
        else:
            bot_match(args, template, book, report, assets, output)
        from server import native_ai, native_simulation
        require(native_ai._runtime is None and native_simulation._runtime is None, 'native runtimes were not released')
        report.update(passed=True, native_worlds_released=True)
    except BaseException as error:
        report.update(error=repr(error), traceback=traceback.format_exc())
    finally:
        report.update(elapsed_seconds=time.monotonic()-began, source_sha256_at_finish=source_hashes())
        report['source_files_unchanged'] = report['source_sha256_at_start'] == report['source_sha256_at_finish']
        report['passed'] &= report['source_files_unchanged']
        (output/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('passed', 'error', 'elapsed_seconds', 'final_frame', 'action_counts') if k in report}))
    return 0 if report['passed'] else 1


def bot_match(args, template, book, report, assets, output):
    choices = None
    if args.catalog_bots:
        require(not args.decks, 'catalog bots must retain their original compatible decks')
        catalog = BotCatalog(assets, template=template, rules=book)
        generator = random.Random(args.selection_seed)  # Reproducible engineering selection only.
        choices, names = {}, []
        strengths = args.strengths.split(',')
        if len(strengths) == 1: strengths *= template.player_count
        require(len(strengths) == template.player_count and all(s in ('easy', 'normal', 'hard') for s in strengths),
                'one strength or one per army required')
        for army in template.armies:
            role = 'teammates' if args.mode in (2, 5) and army % 2 == 0 else 'opponents'
            choices[army] = catalog.choose(args.mode, role=role, excluded_names=names,
                                           difficulty=strengths[army], randbelow=generator.randrange)
            names.append(choices[army].name)
        bots = {army: choice.profile for army, choice in choices.items()}
        roster = [dict(slot=army, army_id=army, player_id=army+1, name=choice.name, ai_profile_id=choice.profile)
                  for army, choice in choices.items()]
        decks = {army: choice.deck.units for army, choice in choices.items()}
        report['catalog_selections'] = {army: dict(profile=choice.profile, source_mode=choice.source_mode,
            name=choice.name, portrait=choice.portrait, banner=choice.banner, deck_kind=choice.deck.kind,
            deck_reference=choice.deck.reference, difficulty=choice.difficulty, strength=choice.strength)
            for army, choice in choices.items()}
    else:
        require(args.mode == 1, 'team probes require installed catalog selection')
        bots = {0: args.profile, 1: args.opponent_profile}
        roster = [dict(slot=army, army_id=army, player_id=army+1, name=f'Headless AI {army+1}', ai_profile_id=profile)
                  for army, profile in bots.items()]
        decks = template.default_decks
        if args.decks:
            decks = {int(army): deck for army, deck in json.loads(args.decks.read_text()).items()}
    match = template.build_match(roster, decks, seed=862431, bot_choices=choices)
    report.update(profiles=bots, raw_game_data_sha256=match.raw_sha256,
                  imported_manifest_sha256=hashlib.sha256((assets/'asset-manifest.json').read_bytes()).hexdigest(),
                  ai_rule_sha256={p: hashlib.sha256(book.rules[p]).hexdigest() for p in set(bots.values())},
                  decks=dict(match.decks_by_slot), mode=args.mode, alliances=template.alliances)
    actions_count = {army: 0 for army in bots}
    orders = {army: set() for army in bots}; moved = {army: set() for army in bots}
    positions, initial, produced = {}, set(), {army: set() for army in bots}
    max_supply = {army: 0 for army in bots}; max_damage = {army: 0 for army in bots}
    snapshots = output/'observations.jsonl'
    with NativeSimulation(match.raw_game_data, assets/'Simulation.dll') as sim:
        with NativeAI(sim, match.game_config, dll_path=assets/'aiprogram.dll', rules=book.rules,
                      default_profile=book.default_profile, bots=bots) as ai, snapshots.open('w', encoding='utf-8') as trace:
            for frame in range(args.frames):
                decisions = ai.commands()
                inputs = {}
                for army in bots:
                    actions = list(decisions.get(army, ()))
                    actions_count[army] += len(actions)
                    if frame == 0:
                        join = field_uint(1, army) + field_bytes(2, match.deck_messages_by_slot[army])
                        for target, source in ((3, 5), (4, 6)):
                            value = get_uint(match.armies_by_slot[army], source)
                            if value: join += field_uint(target, value)
                        actions.append(field_bytes(3, join))
                    for action in actions:
                        command = get_bytes(action, 1)
                        if not command: continue
                        for group in get_repeated_bytes(command, 1):
                            if get_uint(group, 2) in (12, 88):
                                orders[army].update(get_repeated_uint(group, 3))
                    inputs[army] = encode_player_input(match.identities_by_slot[army], actions)
                sim.process_frame(encode_frame(frame, inputs))
                if frame % 20 and frame != args.frames-1: continue
                state = sim.state(include_entities=True)
                if frame == 0: initial = {e['id'] for e in state['entities']}
                for entity in state['entities']:
                    army, key = entity.get('army'), entity['id']
                    if army not in bots: continue
                    max_damage[army] = max(max_damage[army], entity.get('current_damage', 0))
                    if key not in initial and entity.get('type') in match.decks_by_slot[army]:
                        produced[army].add(key)
                        if 'position' in entity:
                            position = entity['position']
                            if key in positions and positions[key] != position: moved[army].add(key)
                            positions[key] = position
                for army in bots:
                    resource = state['resources'].get(str(army), state['resources'].get(army, {}))
                    max_supply[army] = max(max_supply[army], resource.get('current_supply', 0))
                trace.write(json.dumps({'frame': frame, 'resources': state['resources'], 'game_state': state['game_state'],
                                        'entities': state['entities']})+'\n')
                if state['game_state']['complete']: break
            report.update(final_frame=sim.frame, ai_steps=ai.steps, game_state=state['game_state'],
                          max_command_body_bytes=ai.max_command_body_bytes,
                          action_counts=actions_count, max_supply=max_supply, max_damage=max_damage,
                          produced={a: sorted(v) for a,v in produced.items()},
                          ordered_moving_units={a: sorted(produced[a] & moved[a] & orders[a]) for a in bots},
                          native_ai_logs=ai.native_logs, native_sim_logs=sim.native_logs)
            require(all(produced[a] & moved[a] & orders[a] for a in bots), 'each bot must produce and move units under native orders')
            require(all(max_damage.values()), 'combat must damage both armies')
            require(state['game_state']['complete'], 'native match did not finish before frame limit')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--profile', type=int, default=58)
    parser.add_argument('--opponent-profile', type=int, default=62)
    parser.add_argument('--frames', type=int, default=12000)
    parser.add_argument('--decks', type=Path, help='local per-army deck JSON for native profile/deck qualification')
    parser.add_argument('--mode', type=int, choices=(1, 2, 5), default=1)
    parser.add_argument('--catalog-bots', action='store_true', help='select profile-compatible installed bot identities/decks')
    parser.add_argument('--selection-seed', type=int, default=75191)
    parser.add_argument('--strengths', default='normal', help='catalog probe strengths, single value or comma-separated per army')
    parser.add_argument('--novice-target', type=int, choices=(5, 100, 1000))
    parser.add_argument('--child', action='store_true')
    args = parser.parse_args()
    args.assets, args.output = args.assets.resolve(), args.output.resolve()
    if args.decks: args.decks = args.decks.resolve()
    require(os.name == 'nt' and args.output.is_relative_to(ROOT/'local') and 1200 <= args.frames <= 24000,
            'bounded Windows/ignored evidence probe required')
    if args.child: return child(args)
    args.output.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, '-m', 'tools.verify_native_ai', '--child', '--assets', str(args.assets),
               '--output', str(args.output), '--profile', str(args.profile), '--opponent-profile', str(args.opponent_profile),
               '--frames', str(args.frames)]
    command += ['--mode', str(args.mode), '--selection-seed', str(args.selection_seed), '--strengths', args.strengths]
    if args.novice_target is not None: command += ['--novice-target', str(args.novice_target)]
    if args.catalog_bots: command += ['--catalog-bots']
    if args.decks: command += ['--decks', str(args.decks)]
    environment = dict(os.environ, PYTHONPATH=str(ROOT))
    process = job = None
    with (args.output/'worker.log').open('w', encoding='utf-8') as log:
        try:
            process = subprocess.Popen(command, cwd=args.output, env=environment, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            job = _WindowsJob(process.pid)
            (args.output/'process.json').write_text(json.dumps({'pid': process.pid}), encoding='utf-8')
            status = process.wait(timeout=300)
        finally:
            if process is not None and process.poll() is None:
                process.terminate(); process.wait(timeout=10)
            if job is not None: job.close()
    print(json.dumps({'exit_code': status, 'owned_process_reaped': process.poll() is not None,
                      'report': str(args.output/'verification.json')}))
    return 0 if status == 0 else 1


if __name__ == '__main__': raise SystemExit(main())
