"""Build the four Turtle Rock practice layouts from a private Test Grid export."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import cos, floor, radians, sin
import struct
import zlib

from server.game_data import canonical_gzip
from server.protobuf_wire import (field_bytes, field_uint, get_bytes, get_repeated_bytes,
                                  get_uint, replace_fields, signed64)
from tools.map_template import FIXED_SCALE, MapTemplate, _object

SIZE = 448
SCALE = 0.4
PIVOT = (228.5, 229.5)
GRID_FINGERPRINT = "fa44fbc2192a5463904b7083343cd2bf928e5285ae3a786f64299bfc66054a7c"
PAIRS = ("AC", "CA", "BD", "DB")
KEYS = tuple(prefix + pair.lower() for prefix in ("turtle-", "turtle-even-") for pair in PAIRS)
# Core and expansion yaw changes from Test Grid army 0, in degrees.
TURNS = {"A": (90, 180), "B": (-90, -90), "C": (-90, 0), "D": (90, 90)}


@dataclass(frozen=True)
class Placement:
    letter: str
    x: float
    z: float
    yaw: int


def world(u, v):
    return (PIVOT[0] - u) * SCALE, (v - PIVOT[1]) * SCALE


def paired_landmarks(landmarks):
    """Split each offset equally between opposite starts and inner expansions."""
    adjusted = [list(point) for point in landmarks]
    for first, second in ((0, 2), (1, 3), (10, 12), (11, 13)):
        for axis, pivot in enumerate(PIVOT, 1):
            delta = (landmarks[first][axis] - landmarks[second][axis]) / 2
            adjusted[first][axis] = pivot + delta
            adjusted[second][axis] = pivot - delta
    return adjusted


def clear_approaches(cells, adjusted):
    """Give B and D a continuous nine-unit-wide lane to their expansion."""
    result = bytearray(cells)
    radius = 4.5
    for core, expansion in ((1, 11), (3, 13)):
        x, z = world(*adjusted[core][1:])
        u, v = world(*adjusted[expansion][1:])
        dx, dz = u - x, v - z
        length_squared = dx ** 2 + dz ** 2

        def span(a, b):
            start = floor(SIZE / 2 + 2 * (min(a, b) - radius))
            end = floor(SIZE / 2 + 2 * (max(a, b) + radius))
            return range(max(1, start), min(SIZE - 1, end + 1))

        for row in span(z, v):
            rz = (row + 0.5 - SIZE / 2) / 2 - z
            for col in span(x, u):
                rx = (col + 0.5 - SIZE / 2) / 2 - x
                t = max(0, min(1, (rx * dx + rz * dz) / length_squared))
                if (rx - t * dx) ** 2 + (rz - t * dz) ** 2 < radius ** 2:
                    result[row * SIZE + col] = 2
    return bytes(result)


def placements(pair, landmarks):
    return place_starts(pair, landmarks, world, TURNS)


def place_starts(pair, landmarks, project, turns):
    """Place the two cores first, then their expansions, in Test Grid action order."""
    if pair not in PAIRS:
        raise ValueError("Select opposite starts")
    result = []
    for expansion in (0, 1):
        for army, letter in enumerate(pair):
            index = "ABCD".index(letter) + expansion * 10
            _, u, v = landmarks[index]
            # Test Grid's second army already faces the opposite way.
            turn = turns[letter][expansion] - 180 * army
            result.append(Placement(letter, *project(u, v), (turn + 180) % 360 - 180))
    return result


def _num(message, key):
    return signed64(get_uint(message, key)) / FIXED_SCALE


def _fixed(message, values):
    fields = {}
    for key, value in values.items():
        encoded = round(value * FIXED_SCALE) % (1 << 64)
        fields[key] = [field_uint(key, encoded)] if encoded else []
    return replace_fields(message, fields)


def relocate(action, target, army):
    """Transform an entire create action, preserving the unedited setup fields."""
    spawn = get_bytes(action, 2, required=True)
    old = get_bytes(spawn, 3, required=True)
    theta = radians(target.yaw)
    c, s = round(cos(theta)), round(sin(theta))
    if target.yaw % 90:
        raise ValueError("Expected a quarter-turn multiple")

    def pose(message, pos, rot):
        p = get_bytes(message, pos, required=True)
        dx, dz = _num(p, 1) - _num(old, 1), _num(p, 3) - _num(old, 3)
        moved = _fixed(p, {1: target.x + c * dx + s * dz, 3: target.z - s * dx + c * dz})
        q = get_bytes(message, rot, required=True)
        x, y, z, w = (_num(q, k) for k in range(1, 5))
        a, b = cos(theta / 2), sin(theta / 2)
        turned = _fixed(q, {1: a*x + b*z, 2: a*y + b*w, 3: a*z - b*x, 4: a*w - b*y})
        return replace_fields(message, {pos: [field_bytes(pos, moved)], rot: [field_bytes(rot, turned)]})

    setups = []
    for setup in get_repeated_bytes(spawn, 5):
        workers = get_bytes(setup, 3)
        if workers:
            points = [field_bytes(1, pose(p, 1, 2)) for p in get_repeated_bytes(workers, 1)]
            data = replace_fields(workers, {1: points})
            setup = replace_fields(setup, {3: [field_bytes(3, data)]})
        setups.append(field_bytes(5, setup))
    changed = replace_fields(pose(spawn, 3, 4), {2: [field_uint(2, army)] if army else [], 5: setups})
    return replace_fields(action, {2: [field_bytes(2, changed)]})


def actions_for(grid, pair, landmarks):
    return placed_actions(grid, placements(pair, landmarks))


def placed_actions(grid, targets):
    if grid.metadata()["fingerprint"] != GRID_FINGERPRINT or len(grid.initial_actions) != 4:
        raise ValueError("Custom maps need the verified build 37822 Test Grid layout")
    return [relocate(action, target, index % 2)
            for index, (action, target) in enumerate(zip(grid.initial_actions, targets, strict=True))]


def starting_objects(actions):
    return [_object(get_bytes(action, 2, required=True), i) for i, action in enumerate(actions)]


def validate_paths(cells, objects):
    """Reject blocked starts, worker points and disconnected economies on the grid."""
    if len(cells) != SIZE * SIZE or set(cells) - {0, 2}:
        raise ValueError("Invalid custom terrain")
    required = set()
    for obj in objects:
        for x, z in [(obj["x"], obj["z"]), *obj["workers"]]:
            col, row = floor(SIZE / 2 + x * 2), floor(SIZE / 2 + z * 2)
            if not (0 <= col < SIZE and 0 <= row < SIZE and cells[row * SIZE + col]):
                raise ValueError("Terrain blocks a base, expansion or worker point")
            required.add(row * SIZE + col)
    remaining = bytearray(cells)
    todo = deque([required.pop()])
    remaining[todo[0]] = 0
    while todo and required:
        i = todo.popleft()
        for j in (i - SIZE, i + SIZE, i - 1, i + 1):
            if (0 <= j < len(cells) and remaining[j] and
                    (abs(i - j) == SIZE or i // SIZE == j // SIZE)):
                remaining[j] = 0
                required.discard(j)
                todo.append(j)
    if required:
        raise ValueError("Terrain disconnects a base, expansion or worker point")


def build_layout(grid, pair, landmarks, cells):
    return compile_layout(grid, actions_for(grid, pair, landmarks), cells)


def compile_layout(grid, actions, cells):
    validate_paths(cells, starting_objects(actions))
    data = struct.pack("<II", SIZE, SIZE) + grid.header[8:] + cells
    terrain = replace_fields(grid.map_config, {3: [field_uint(3, zlib.crc32(data))],
                                              5: [field_bytes(5, data)]})
    config = replace_fields(grid.game_config, {4: [field_bytes(4, terrain)]})
    raw = replace_fields(grid.raw, {1: [field_bytes(1, config)],
                                   2: [field_bytes(2, action) for action in actions]})
    return MapTemplate(canonical_gzip(raw))


def load_layouts(grid, path, landmarks):
    if path.stat().st_size != SIZE * SIZE + 20:
        raise ValueError("Invalid Turtle Rock terrain file size")
    with path.open("rb") as stream:
        raw = stream.read(SIZE * SIZE + 21)
    header = struct.pack("<II", SIZE, SIZE) + grid.header[8:]
    if raw[4:20] != header or raw[:4] != struct.pack("<I", zlib.crc32(raw[4:])):
        raise ValueError("Turtle Rock terrain header or CRC mismatch")
    reference = raw[20:]
    adjusted = paired_landmarks(landmarks)
    widened = clear_approaches(reference, adjusted)
    layouts = []
    for key in KEYS:
        pair = key[-2:].upper()
        even = key.startswith("turtle-even-")
        label = f"Turtle Rock · {pair[0]} vs {pair[1]}" + (" · Paired" if even else "")
        layout = build_layout(grid, pair, adjusted if even else landmarks,
                              widened if even else reference)
        layouts.append((key, label, layout))
    return layouts
