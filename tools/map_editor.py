"""Build the private, offline Battle Aces map editor from local exports."""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path

from tools.map_template import read_map, MapTemplate
from tools.map_project import TERRAIN, apply_project
from tools import map_temple, map_turtle

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).with_name("map_ui")
LAYOUTS = (
    ("1v1", "Platform 17 · 1v1", 1),
    ("2v2", "Platform 17 · 2v2", 2),
    ("2vai", "Platform 17 · 2vAI", 5),
    ("1v1-test-grid", "Test Grid", 1),
    ("2v2-desert", "Desert", 2),
)
ISLAND_KEYS = map_turtle.KEYS + map_temple.KEYS
REFERENCE_SHA = "6b430a350988f3319a722ab42918bd11ffd570d3ca4253cdc136df4221801e84"
# Points on the user-supplied image, in source pixels. See docs/map-editor-plan.txt.
LANDMARKS = [["A red",153,64],
             ["B blue",403,291],
             ["C cyan",311,397],
             ["D purple",47,166],
             ["A mine",136,43],
             ["B mine",421,310],
             ["C mine",326,417],
             ["D mine",30,146],
             ["Outer NE",384,68],
             ["Outer SW",79,385],
             ["Inner N",227,144],
             ["Inner E",326,228],
             ["Inner S",230,319],
             ["Inner W",136,240],
             ["House NE",332,120],
             ["House middle",239,228],
             ["House SW",124,344]]


def source_maps(assets, turtle_rock=None, *, temple_map=False):
    templates, missing = [], []
    for key, label, mode in LAYOUTS:
        path = assets / ("map-" + key + ".pb.gz")
        if not path.is_file():
            if key in ("1v1", "2v2"):
                raise ValueError("Missing required export " + path.name)
            missing.append(path.name)
            continue
        src = read_map(path)
        if src.mode != mode:
            raise ValueError("Unexpected game mode in " + path.name)
        if src.with_cells(src.cells) != src.compressed:
            raise ValueError("Pass-through changed " + path.name)
        templates.append((key, label, src))
    if turtle_rock is not None or temple_map:
        grid = next((src for key, _, src in templates if key == "1v1-test-grid"), None)
        if grid is None:
            raise ValueError("Custom maps need map-1v1-test-grid.pb.gz")
        if turtle_rock is not None:
            templates.extend(map_turtle.load_layouts(grid, turtle_rock, LANDMARKS))
        if temple_map:
            templates.extend(map_temple.load_layouts(grid))
    return templates, missing


def reference_data(path, *, temple=False):
    if path is None:
        return None
    if temple:
        size, side, digest, points = 92812, 512, map_temple.REFERENCE_SHA, map_temple.LANDMARKS
    else:
        size, side, digest, points = 46121, 447, REFERENCE_SHA, LANDMARKS
    if path.stat().st_size != size:
        raise ValueError(f"Expected the original {side} × {side} demo reference")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Reference fingerprint differs from the measured image")
    return dict(sha=digest, points=points, image=base64.b64encode(raw).decode("ascii"))


def inspect(key, label, src):
    info = src.metadata()
    if key in ISLAND_KEYS:
        temple = key in map_temple.KEYS
        layout = map_temple if temple else map_turtle
        info["island"] = dict(family="temple" if temple else "turtle", pair=key[-2:].upper(),
                              paired=key.startswith("turtle-even-"), pivot=layout.PIVOT,
                              points=map_temple.LANDMARKS if temple else LANDMARKS,
                              pixelsToCells=layout.SCALE * 2)
    info.update(key=key, label=label, source=hashlib.sha256(src.compressed).hexdigest(),
                counts=dict(Counter(o["kind"] for o in info["objects"])),
                owners=dict(Counter(o["owner"] for o in info["objects"])))
    return info


def load_tracks(templates, path):
    """Associate the demo overlay with the exact stock and edited exports."""
    if path is None:
        return None
    from tools.verify_map_pathing import assess, patched_cells
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Pathing report exceeds 2 MiB")
    report = json.loads(path.read_bytes())
    grid = next((src for key, _, src in templates if key == "1v1-test-grid"), None)
    if not grid or report.get("passed") is not True:
        raise ValueError("A matching Test Grid export and successful pathing report are required")
    verified = report["template"]
    edited = grid.with_cells(patched_cells(grid))
    for data, kind in ((grid.compressed, "stock"), (edited, "edited")):
        if hashlib.sha256(data).hexdigest() != verified[kind + "_compressed_sha256"]:
            raise ValueError("Pathing report layout mismatch")
    records = report["records"]
    assess(records)
    return {route: [[p for p in records[route][str(side)] if 528 <= p[0] <= 680]
                    for side in (0, 1)] for route in ("stock_travel", "patch_travel", "stock_control")}


def launcher_editor(legacy_projects=None):
    """Start on a blank canvas. Old JSON projects store edits relative to a source grid."""
    import struct
    from server.custom_maps import MAPS, assemble, unpack
    from server.game_data import canonical_gzip

    templates = []
    if legacy_projects is not None:
        keys = {1: 'temple-ac', 2: 'turtle-even-ac'}
        for map_id, (name, _) in MAPS.items():
            with (Path(legacy_projects) / name).open('rb') as stream:
                cells, actions = unpack(map_id, stream.read(16385))
            src = MapTemplate(canonical_gzip(assemble(cells, actions)))
            templates.append((keys[map_id], 'Imported project', src))
    # Keep the original blank fingerprint and the site records used by .bamap files.
    cells = struct.pack('<IIII', 448, 448, 0x80000000, 0) + bytes(448 * 448)
    blank = MapTemplate(canonical_gzip(assemble(cells, [])))
    templates.append(('blank', 'Blank grid', blank))
    return make_editor(templates, [], launcher=True)


def make_editor(templates, missing, reference=None, tracks=None, temple_reference=None, *, launcher=False):
    layouts = []
    for key, label, src in templates:
        info = inspect(key, label, src)
        if launcher and len(templates) == 3:
            info["practice"] = {"temple-ac": 1, "turtle-even-ac": 2, "blank": 3}[key]
            if key == "blank":
                info["objects"] = layouts[0]["objects"]
                info["counts"] = layouts[0]["counts"]
                info["island"] = dict(layouts[0]["island"], family="blank", points=[])
        info["body"] = base64.b64encode(src.cells).decode("ascii")
        layouts.append(info)
    data = dict(layouts=layouts, missing=missing, reference=reference, tracks=tracks, terrain=TERRAIN)
    if any(info["key"] in map_temple.KEYS for info in layouts):
        data["temple"] = dict(reference=temple_reference,
                              materials=base64.b64encode(map_temple.materials()).decode("ascii"))
    if launcher and len(layouts) == 3:
        # A file import can resolve the old fingerprint or placement ID.
        # Only the blank canvas belongs in the list of starting maps.
        data['imports'] = layouts[:2]
        data['layouts'] = layouts[2:]
        for item in data['imports']:
            item['island']['points'] = []
    # No filename, name or label from the exports can terminate the script element.
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (WEB/"index.html").read_text(encoding="utf-8")
    page = page.replace("/*STYLE*/", (WEB/"editor.css").read_text(encoding="utf-8"))
    if "/*TERRAIN*/" in page:
        page = page.replace("/*TERRAIN*/", (WEB/"terrain.js").read_text(encoding="utf-8"))
    if "/*TRACING*/" in page:
        page = page.replace("/*TRACING*/", (WEB/"tracing.js").read_text(encoding="utf-8"))
    if "/*DESKTOP*/" in page:
        page = page.replace("/*DESKTOP*/", (WEB/"desktop.js").read_text(encoding="utf-8"))
    if "/*ROTATION*/" in page:
        page = page.replace("/*ROTATION*/", (WEB/"rotation.js").read_text(encoding="utf-8"))
    if "/*PLACEMENT*/" in page:
        page = page.replace("/*PLACEMENT*/", (WEB/"placement.js").read_text(encoding="utf-8"))
    page = page.replace("/*APP*/", (WEB/"editor.js").read_text(encoding="utf-8"))
    return page.replace("/*LAYOUTS*/", payload)


def compile_project(src, document, *, island=False):
    cells = apply_project(src, document)
    if island:
        map_turtle.validate_paths(cells, src.objects)
    data = src.with_cells(cells)
    checked = MapTemplate(data)
    if checked.cells != cells or checked.header != src.header or checked.initial_actions != src.initial_actions:
        raise ValueError("Round-trip failed to preserve the map structure")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path, help="directory of verified local map exports")
    parser.add_argument("--output", type=Path, help="new private output directory under local/")
    parser.add_argument("--reference", type=Path, help="optional original Turtle Reef JPEG overlay")
    parser.add_argument("--turtle-rock", type=Path, help="private terrain file from tools.map_turtle_terrain")
    parser.add_argument("--temple-map", action="store_true", help="include all four TempleMap starting orders")
    parser.add_argument("--temple-reference", type=Path, help="optional original TempleMap JPEG overlay")
    parser.add_argument("--pathing-report", type=Path, help="overlay measured paths from verify_map_pathing")
    parser.add_argument("--project", type=Path, help="validate a saved editor project against its original layout")
    parser.add_argument("--template", choices=[item[0] for item in LAYOUTS] + list(ISLAND_KEYS),
                        help="source for --project")
    args = parser.parse_args()
    if bool(args.project) != bool(args.template):
        parser.error("--template and --project must be used together")
    temple = args.temple_map or args.temple_reference is not None or args.template in map_temple.KEYS
    templates, missing = source_maps(args.assets.resolve(), args.turtle_rock, temple_map=temple)
    report = [inspect(*entry) for entry in templates]
    for info in report:
        print(f"{info['label']:<24} {info['width']} × {info['height']}  CRC {info['checksum']:08x}  "
              f"{info['different_pairs']} differing pairs  {info['histogram']}  {info['counts']}  owners {info['owners']}")
    for name in missing:
        print("Optional export unavailable", name)
    edited = None
    if args.project:
        template = next((src for key, _, src in templates if key == args.template), None)
        if not template or args.project.stat().st_size > 2 * 1024 * 1024:
            parser.error("Template unavailable or project over 2 MiB")
        edited = compile_project(template, args.project.read_bytes(), island=args.template in ISLAND_KEYS)
        print("Validated local revision", hashlib.sha256(edited).hexdigest())
    if not args.output:
        return
    dest = args.output.resolve()
    if not dest.is_relative_to((ROOT/"local").resolve()) or dest.is_relative_to(args.assets.resolve()):
        parser.error("Choose a fresh directory under local/ outside the template directory")
    page = make_editor(templates, missing, reference_data(args.reference), load_tracks(templates, args.pathing_report),
                       reference_data(args.temple_reference, temple=True))
    dest.mkdir(parents=True, exist_ok=False)
    (dest/"maps.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (dest/"index.html").write_text(page, encoding="utf-8")
    if edited is not None:
        (dest/"revision.pb.gz").write_bytes(edited)
    print("Open", dest/"index.html")


if __name__ == "__main__":
    main()
