"""Measure independent ground travel on Turtle Rock or TempleMap, offline."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path

from server.game_data import GameTemplate, encode_frame, encode_player_input
from server.native_simulation import NativeSimulation, SUPPORTED_DLL_SHA256
from server.protobuf_wire import field_bytes
from tools import map_temple
from tools.map_editor import LANDMARKS, ROOT
from tools.map_turtle import SIZE, load_layouts, paired_landmarks, placements, world
from tools.verify_map_pathing import _join, execute, move, prepare_template, require

TERRAIN_SHA256 = "f64c0b5918ea417784ec050c253cc1fab74abb038f7fafc57bdde34e254c69bc"
ORDER_FRAME = 200
ROUTES = ("expansion", "center", "opponent", "near", "far")


def target_for(sites, slot, route, *, temple=False):
    home, other, expansion = sites[slot], sites[1-slot], sites[slot+2]

    def towards_home(site, distance):
        dx, dz = home.x - site.x, home.z - site.z
        factor = distance / math.hypot(dx, dz)
        return site.x + dx * factor, site.z + dz * factor

    if route == "expansion":
        return towards_home(expansion, 7.5)
    if route == "opponent":
        return towards_home(other, 11.5)
    if route == "center":
        if temple:
            # Approach the central shrine from the home gate.
            return {"A": (0, -8), "B": (-6, 0), "C": (0, 5), "D": (8, 0)}[home.letter]
        return 0.0, -5.0 if home.z < 0 else 5.0
    if route not in ("near", "far"):
        raise ValueError("Unknown route")
    northeast = (home.letter in "AB") == (route == "near")
    if temple:
        return map_temple.world(*map_temple.LANDMARKS[8 if northeast else 9][1:])
    return world(*LANDMARKS[8 if northeast else 9][1:])


def trace(assets, template, slot, target):
    """Issue one move in a fresh world. A second walking unit can cause a detour."""
    data = GameTemplate(template.raw, catalog_path=assets / "unit-catalog.json",
                        descriptors_path=assets / "descriptors")
    match = data.build_match([dict(slot=i, name=f"Route{i}") for i in (0, 1)],
                             data.default_decks, seed=162, game_name="island-test")
    result = dict(target=target, arrival=None, closest=None)
    with NativeSimulation(match.raw_game_data, assets / "Simulation.dll") as sim:
        for frame in range(1101):
            actions = {0: [], 1: []}
            if frame == 140 or (frame >= ORDER_FRAME and frame % 2 == 0):
                owned = [e for e in sim.state(include_entities=True)["entities"]
                         if e.get("army") == slot and "type" in e]
                if frame == 140:
                    builders = [(e["id"], e["type"], ability) for e in owned
                                for ability in data.entity_abilities[e["type"]]
                                if data.build_ability_slots.get(ability) == 0]
                    require(bool(builders), "No slot-zero builder")
                    uid, kind, ability = min(builders)
                    actions[slot].append(execute(dict(id=uid, type=kind), ability, field_bytes(1, b"")))
                else:
                    units = [e for e in owned if e["type"] == match.decks_by_slot[slot][0]]
                    require(len(units) == 1, "Expected exactly one moving unit")
                    unit = units[0]
                    x, _, z = unit["position"]
                    if frame == ORDER_FRAME:
                        actions[slot].append(move(unit, *target))
                        result.update(start=(x, z), unit=unit["type"])
                    distance = math.dist((x, z), target)
                    if result["closest"] is None or distance < result["closest"]:
                        result["closest"] = distance
                    if distance <= 1.25:
                        result["arrival"] = frame - ORDER_FRAME
                        break
            inputs = {i: encode_player_input(match.identities_by_slot[i],
                                             [_join(match, i)] if frame == 0 else actions[i])
                      for i in (0, 1)}
            sim.process_frame(encode_frame(frame, inputs))
    require(sim.closed, "Native simulation world did not close")
    return result


def run(assets, source, output):
    require(os.name == "nt", "The native test requires Windows")
    owned = (ROOT / "local", ROOT.parent / "battleaces-map-selection-worktree" / "local")
    require(any(assets.is_relative_to(p) for p in owned), "Use the private local asset folder")
    require(output.is_relative_to(ROOT / "local") and not output.is_relative_to(assets),
            "Choose a new output folder under local/ outside the assets")
    temple = source is None
    if not temple:
        require(source.stat().st_size == SIZE * SIZE + 20 and
                hashlib.sha256(source.read_bytes()).hexdigest() == TERRAIN_SHA256,
                "Only the measured reference terrain is supported")
    require(hashlib.sha256((assets / "Simulation.dll").read_bytes()).hexdigest() == SUPPORTED_DLL_SHA256,
            "Unexpected simulation library")
    grid = prepare_template(assets)
    layouts = map_temple.load_layouts(grid) if temple else load_layouts(grid, source, LANDMARKS)
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for key, _, template in layouts:
        pair = key[-2:].upper()
        paired = key.startswith("turtle-even-")
        if temple:
            sites = map_temple.placements(pair)
            expected = 0xc6c8bb1a
        else:
            sites = placements(pair, paired_landmarks(LANDMARKS) if paired else LANDMARKS)
            expected = 0xa2d6db05 if paired else 0x3004bfa4
        require(template.checksum == expected, "Terrain differs")
        rows = {}
        for route in ROUTES:
            rows[route] = [trace(assets, template, slot, target_for(sites, slot, route, temple=temple))
                           for slot in (0, 1)]
        results[key] = dict(fingerprint=template.metadata()["fingerprint"], routes=rows)
        (output / f"{key}.json").write_text(json.dumps(results[key], indent=2), encoding="utf8")
        print(key, {route: [row["arrival"] for row in rows[route]] for route in ROUTES}, flush=True)
    require(all(row["arrival"] is not None for report in results.values()
                for rows in report["routes"].values() for row in rows), "Unreached destination")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--turtle-rock", type=Path)
    source.add_argument("--temple-map", action="store_true")
    args = parser.parse_args()
    run(args.assets.resolve(), None if args.temple_map else args.turtle_rock.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
