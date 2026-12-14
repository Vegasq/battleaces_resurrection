"""Prove Test Grid native pathing against a symmetric, checksum-valid cell edit.

This is a bounded headless Simulation.dll probe. It does not load Unity, run the
AI decision DLL, or make any client, network, or service connection.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import time
import traceback

from server.game_data import GameTemplate, decompress_game_data, encode_frame, encode_player_input
from server.native_simulation import NativeSimulation, SUPPORTED_DLL_SHA256
from server.protobuf_wire import (field_bytes, field_packed_uint, field_uint, get_bytes,
                                 get_repeated_bytes, get_uint, replace_fields)
from tools.map_template import read_map
from tools.map_symmetry import symmetric_patch

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_CHECKSUM = 0x2B4DF867
EXPECTED_SCENE = "1cdc39bf0e977474c91d5f7389bd1fbf"
EXPECTED_MAP_NAME = "RGamePlane.unity"
EXPECTED_START_ACTIONS_SHA256 = "6012c7a9cd7f2586256683f85fd89306ae03e8636c0dd23b7fda08dcf498b216"
WIDTH = HEIGHT = 240
PATCH = {y * WIDTH + x: 0 for y in range(150, 162) for x in range(126, 136)}
ROUTES = {"travel": ((34, 18), (-32, 18)), "control": ((34, 7), (-32, 7))}
LAST_FRAME = 1000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare_template(assets):
    template = read_map(assets / "map-1v1-test-grid.pb.gz")
    require(template.checksum == EXPECTED_CHECKSUM, "Test Grid checksum differs")
    require((template.width, template.height) == (WIDTH, HEIGHT), "Test Grid dimensions differ")
    require((template.scene, template.name) == (EXPECTED_SCENE, EXPECTED_MAP_NAME),
            "Test Grid scene identity differs")
    require(template.mode == 1, "Test Grid mode is not 1v1")
    return template


def patched_cells(template):
    result = symmetric_patch(template.cells, WIDTH, HEIGHT, PATCH, 2)
    require(result != template.cells, "paired terrain patch made no change")
    return result


def make_match(assets, template, cells):
    raw = decompress_game_data(template.with_cells(cells))
    initial_actions = get_repeated_bytes(raw, 2)
    initial_action_blob = b"".join(field_bytes(2, action) for action in initial_actions)
    require(hashlib.sha256(initial_action_blob).hexdigest() == EXPECTED_START_ACTIONS_SHA256,
            "original starting action hash differs")
    updated = []
    for index, action in enumerate(initial_actions):
        spawn = get_bytes(action, 2)
        if index >= 2:
            setups = get_repeated_bytes(spawn, 5)
            setups = [replace_fields(item, {1: [field_bytes(1, b"")]})
                      if get_bytes(item, 1, None) is not None else item for item in setups]
            spawn = replace_fields(spawn, {2: [field_uint(2, index % 2)] if index % 2 else [],
                                           5: [field_bytes(5, item) for item in setups]})
            action = replace_fields(action, {2: [field_bytes(2, spawn)]})
        updated.append(field_bytes(2, action))
    game_data = replace_fields(raw, {2: updated})
    match_template = GameTemplate(game_data, catalog_path=assets / "unit-catalog.json",
                                  descriptors_path=assets / "descriptors")
    match = match_template.build_match([dict(slot=slot, name=f"Observer {slot}") for slot in (0, 1)],
                                       match_template.default_decks, seed=162, game_name="terrain-control")
    return match_template, match


def execute(unit, ability, command):
    group = (field_uint(1, unit["type"]) + field_uint(2, ability) +
             field_packed_uint(3, [unit["id"]]))
    return field_bytes(1, field_bytes(1, group) + field_bytes(3, command))


def move(unit, x, z):
    position = b"".join(field_uint(number, round(value * (1 << 32)) % (1 << 64))
                        for number, value in ((1, x), (3, z)))
    return execute(unit, 12, field_bytes(3, field_bytes(1, position)))


def _join(match, slot):
    value = field_uint(1, slot) + field_bytes(2, match.deck_messages_by_slot[slot])
    for target, source in ((3, 5), (4, 6)):
        number = get_uint(match.armies_by_slot[slot], source)
        if number:
            value += field_uint(target, number)
    return field_bytes(3, value)


def trace(assets, template, cells, route):
    match_template, match = make_match(assets, template, cells)
    start, end = ROUTES[route]
    paths = {0: [], 1: []}
    with NativeSimulation(match.raw_game_data, assets / "Simulation.dll") as sim:
        for frame in range(LAST_FRAME + 1):
            actions = {0: [], 1: []}
            if frame in (140, 200, 530) or (frame >= 190 and frame % 4 == 0):
                entities = sim.state(include_entities=True)["entities"]
                for slot in (0, 1):
                    owned = [entity for entity in entities
                             if entity.get("army") == slot and "type" in entity]
                    if frame == 140:
                        builders = [(entity["id"], entity["type"], ability)
                                    for entity in owned for ability in match_template.entity_abilities[entity["type"]]
                                    if match_template.build_ability_slots.get(ability) == 0]
                        require(bool(builders), f"no frame-140 test builder for army {slot}")
                        entity_id, entity_type, ability = min(builders)
                        actions[slot].append(execute(dict(id=entity_id, type=entity_type), ability,
                                                     field_bytes(1, b"")))
                    units = [entity for entity in owned if entity["type"] == match.decks_by_slot[slot][0]]
                    require(len(units) <= 1, f"multiple test units for army {slot}")
                    if units:
                        unit = units[0]
                        if frame >= 190:
                            x, _, z = unit["position"]
                            paths[slot].append([frame, round(x, 5), round(z, 5)])
                        if frame in (200, 530):
                            x, z = start if frame == 200 else end
                            sign = 1 - 2 * slot
                            actions[slot].append(move(unit, sign * x, sign * z))
            inputs = {slot: encode_player_input(match.identities_by_slot[slot],
                                                [_join(match, slot)] if frame == 0 else actions[slot])
                      for slot in (0, 1)}
            sim.process_frame(encode_frame(frame, inputs))
    require(sim.closed, "native simulation world did not close")
    return paths


def _near(a, b, tolerance):
    return math.hypot(a[1] - b[1], a[2] - b[2]) <= tolerance


def _after(path, frame):
    return [point for point in path if point[0] >= frame]


def _aligned(left, right, label):
    require(len(left) == len(right), f"{label}: sample counts differ")
    require([point[0] for point in left] == [point[0] for point in right],
            f"{label}: sample frames differ")


def _pair_delta(left, right, label):
    _aligned(left, right, label)
    return max((_distance(a, b) for a, b in zip(left, right)), default=0.0)


def assess(records):
    """Validate matched stock/edit/control trajectories and summarize them."""
    expected = {f"{terrain}_{route}" for terrain in ("stock", "patch", "stock_repeat")
                for route in ROUTES}
    require(set(records) == expected, "incomplete trajectory set")
    normalized_records = {}
    for label, paths in records.items():
        require(isinstance(paths, dict), f"invalid trajectory slots: {label}")
        normalized_records[label] = {}
        for slot in (0, 1):
            path = paths.get(slot, paths.get(str(slot)))
            require(isinstance(path, list), f"missing trajectory: {label}, army {slot}")
            normalized_records[label][slot] = path
    summaries = {}
    for terrain_route, paths in normalized_records.items():
        route = next((name for name in ROUTES if terrain_route.endswith("_" + name)), None)
        require(route is not None, f"unknown trajectory label: {terrain_route}")
        terrain = terrain_route[:-(len(route) + 1)]
        for slot in (0, 1):
            path = paths[slot]
            require(len(path) > 20, f"trajectory too short: {terrain_route}, army {slot}")
            require(all(isinstance(point, list) and len(point) == 3 and
                        type(point[0]) is int and all(type(value) in (int, float) for value in point[1:])
                        for point in path), f"invalid point data: {terrain_route}, army {slot}")
            require(all(a[0] < b[0] for a, b in zip(path, path[1:])),
                    f"trajectory frames are not strictly increasing: {terrain_route}, army {slot}")
            sign = 1 - 2 * slot
            normalized = [[point[0], point[1] * sign, point[2] * sign] for point in path]
            move_path = [point for point in normalized if point[0] >= 532]
            require(move_path, f"missing post-order samples: {terrain_route}, army {slot}")
            start, end = ROUTES[route]
            start_samples = [point for point in normalized if point[0] <= 528]
            require(start_samples and _near(start_samples[-1], [start_samples[-1][0], *start], 0.1),
                    f"unit failed to reach route start: {terrain_route}, army {slot}")
            require(_near(move_path[-1], [move_path[-1][0], *end], 0.1),
                    f"unit failed to reach route end: {terrain_route}, army {slot}")
            in_patch_x = [p for p in move_path if 3 <= p[1] < 8]
            if route == "travel" and terrain != "patch":
                require(any(15 <= p[2] < 21 for p in in_patch_x),
                        f"stock route did not cross intended patch: {terrain_route}, army {slot}")
            if route == "travel" and terrain == "patch":
                require(in_patch_x and all(p[2] > 21 or p[2] < 15 for p in in_patch_x),
                        f"edited route did not avoid intended patch: army {slot}")
            summaries[f"{terrain_route}_army{slot}"] = dict(
                samples=len(path), arrival_frame=next((p[0] for p in move_path if _near(p, [p[0], *end], 0.1)), None),
                max_deviation_from_direct=max(abs(p[2] - end[1]) for p in move_path),
                final_position=path[-1][1:])

    for route in ROUTES:
        baseline = normalized_records[f"stock_{route}"]
        repeat = normalized_records[f"stock_repeat_{route}"]
        edited = normalized_records[f"patch_{route}"]
        for slot in (0, 1):
            base = baseline[slot]
            again = repeat[slot]
            changed = edited[slot]
            # The capture schedule is deterministic, so stock repeats compare exactly.
            _aligned(base, again, f"stock repeat {route}, army {slot}")
            require(base == again, f"stock repeat differs: {route}, army {slot}")
            if route == "control":
                base_after = _after(base, 532)
                edit_after = _after(changed, 532)
                maximum = _pair_delta(base_after, edit_after, f"control path army {slot}")
                require(maximum <= 0.001, f"control path changed by {maximum:.6f}: army {slot}")
                summaries[f"control_patch_max_delta_army{slot}"] = maximum
            if route == "travel":
                base_after = _after(base, 532)
                edit_after = _after(changed, 532)
                maximum = _pair_delta(base_after, edit_after, f"travel path army {slot}")
                summaries[f"travel_patch_max_deviation_army{slot}"] = maximum
    for terrain in ("stock", "patch", "stock_repeat"):
        for route in ROUTES:
            paths = normalized_records[f"{terrain}_{route}"]
            first, second = _after(paths[0], 532), _after(paths[1], 532)
            _aligned(first, second, f"{terrain} {route} mirrored path")
            mirrored = [[point[0], -point[1], -point[2]] for point in second]
            mirror_error = _pair_delta(first, mirrored, f"{terrain} {route} mirror")
            require(mirror_error < 0.01,
                    f"{terrain} {route} mirror error exceeds bound: {mirror_error:.6f}")
            summaries[f"{terrain}_{route}_mirror_max_error"] = mirror_error
    return summaries


def _distance(a, b):
    return math.hypot(a[1] - b[1], a[2] - b[2])


def run(assets, output):
    assets, output = Path(assets).resolve(), Path(output).resolve()
    require(os.name == "nt", "native pathing probe requires Windows")
    allowed_assets = (ROOT / "local", ROOT.parent / "battleaces-map-selection-worktree" / "local")
    require(any(assets.is_relative_to(root) for root in allowed_assets),
            "assets must be in an owned local assets directory")
    require(output.is_relative_to(ROOT / "local") and not output.is_relative_to(assets),
            "output must be a separate ignored local path")
    require(not output.exists(), "output directory already exists")
    output.mkdir(parents=True)
    began = time.monotonic()
    report = dict(passed=False, scope=__doc__, records={}, checks={},
                  native_dll_sha256=hashlib.sha256((assets / "Simulation.dll").read_bytes()).hexdigest())
    try:
        require(report["native_dll_sha256"] == SUPPORTED_DLL_SHA256, "Simulation.dll hash is unsupported")
        template = prepare_template(assets)
        edited_cells = patched_cells(template)
        edited_compressed = template.with_cells(edited_cells)
        stock_compressed = template.compressed
        report.update(template=dict(scene=template.scene, checksum=template.checksum,
                                    width=template.width, height=template.height,
                                    original_start_actions_sha256=EXPECTED_START_ACTIONS_SHA256,
                                    stock_compressed_sha256=hashlib.sha256(stock_compressed).hexdigest(),
                                    edited_compressed_sha256=hashlib.sha256(edited_compressed).hexdigest(),
                                    patched_cells=sum(a != b for a, b in zip(template.cells, edited_cells))))
        for label, cells in (("stock", template.cells), ("patch", edited_cells), ("stock_repeat", template.cells)):
            for route in ROUTES:
                report["records"][f"{label}_{route}"] = trace(assets, template, cells, route)
        report["checks"] = assess(report["records"])
        report["passed"] = True
    except BaseException as error:
        report.update(error=repr(error), traceback=traceback.format_exc())
    finally:
        report["elapsed_seconds"] = time.monotonic() - began
        (output / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: report[key] for key in ("passed", "elapsed_seconds", "error") if key in report}))
    return 0 if report["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.assets, args.output))


if __name__ == "__main__":
    main()
