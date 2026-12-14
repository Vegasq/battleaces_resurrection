"""Check the private custom-map worker frames against a specific map revision."""
from __future__ import annotations

import argparse
import json
from math import cos, dist, radians, sin
from pathlib import Path
import re

from tools.map_template import read_map

# Platform 17 expansion pad centers in Resource_Small's yaw-aligned XZ axes.
EXPANSION_SLOTS = ((-9.217, 12.641), (-3.255, 15.290), (3.202, 15.286), (9.156, 12.645))


def _world(pos, yaw, dx, dz):
    c, s = cos(radians(yaw)), sin(radians(yaw))
    return pos[0] + dx * c + dz * s, pos[1] - dx * s + dz * c


def _take(points, target, tolerance):
    if not points:
        raise ValueError("Missing worker platform or frame")
    point = min(points, key=lambda p: dist(target, p))
    error = dist(point, target)
    if error > tolerance:
        raise ValueError(f"Misplaced platform or frame near {target}, error {error:.4f}")
    points.remove(point)
    return error


def check(objects, log):
    if log.count("FRAME loaded f=") != 1 or "FRAME failed" in log or "REEF scenery error" in log:
        raise ValueError("Expected one successful frame installation")
    pads = {"HQ": [], "expansion": []}
    frames = {"HQ": [], "expansion": []}
    for kind, x, z in re.findall(r"REEF (HQ|expansion) pad .*? center=([-.\d]+) ([-.\d]+)", log):
        pads[kind].append((float(x), float(z)))
    offsets = []
    for line in log.splitlines():
        if "FRAME HQ marker=" not in line and "FRAME expansion marker=" not in line:
            continue
        kind, body = line.split("FRAME ", 1)[1].split(" ", 1)
        x, _, z, yaw, ox, _, oz, sx, sy, sz, cx, _, cz, top, error = map(
            float, re.findall(r"-?\d+\.\d+", body))
        hq = kind == "HQ"
        expected = _world((x, z), yaw, .028, 3.646) if hq else (x, z)
        size = 1.645 if hq else .355
        center = (_world(expected, yaw - 89.9, size * 1.527, 0) if hq
                  else _world(expected, yaw, size * .001, size * 40.2))
        if (dist(expected, (ox, oz)) > .01 or dist(center, (cx, cz)) > .04 or
                max(abs(scale - size) for scale in (sx, sy, sz)) > .001 or
                abs(top - (.462 if hq else .387)) > .025 or not 0 <= error < .04):
            raise ValueError("Frame transform or visible bounds differ from the stock model")
        offsets.append(error)
        if hq:
            frames[kind].append((x, z))
        else:
            frames[kind].extend(_world((x, z), yaw, *slot) for slot in EXPANSION_SLOTS)
    if any(len(sites) != 8 for group in (pads, frames) for sites in group.values()):
        raise ValueError("Expected eight HQ and eight expansion sites")
    worker_errors, frame_errors = [], []
    for obj in objects:
        kind, count = ("HQ", 8) if obj["kind"] == "core" else ("expansion", 4)
        workers = obj["workers"]
        if len(workers) != 4 * count:
            raise ValueError("Unexpected worker group size")
        for start in range(0, len(workers), count):
            center = tuple(sum(axis) / count for axis in zip(*workers[start:start + count]))
            worker_errors.append(_take(pads[kind], center, .3))
            frame_errors.append(_take(frames[kind], center, .3))
    if len(worker_errors) != 16:
        raise ValueError("Incomplete set of worker groups")
    return dict(sites=len(worker_errors), frames=len(offsets), max_pad_error=max(worker_errors),
                max_frame_site_error=max(frame_errors), max_renderer_error=max(offsets))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    source = read_map(args.revision)
    log = args.log.read_text(encoding="utf-8", errors="replace")
    if f"REEF layout set crc={source.checksum:08x} actions=4" not in log:
        raise ValueError("Scene terrain differs from the supplied revision")
    result = check(source.objects, log)
    print(json.dumps(dict(fingerprint=source.metadata()["fingerprint"], **result), indent=2))


if __name__ == "__main__":
    main()
