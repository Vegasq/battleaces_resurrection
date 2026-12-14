"""TempleMap, a four-start practice map traced from the supplied 512 px plan."""
from __future__ import annotations

from functools import lru_cache
from math import ceil, floor, hypot, sqrt

from tools.map_turtle import PAIRS, SIZE, compile_layout, place_starts, placed_actions

PIVOT = (255.5, 255.5)
SCALE = 0.34
REFERENCE_SHA = "c6dbfbb59160d98db8fb1e8632a5b07995d256191a384f8af4e304f885c0b9cd"
KEYS = tuple("temple-" + pair.lower() for pair in PAIRS)
TURNS = {"A": (90, -90), "B": (180, 0), "C": (-90, 90), "D": (0, 180)}
# Clockwise from north. Slots 0–3 and 10–13 are the two sets of playable sites.
LANDMARKS = (
    ("A cyan", 235, 46), ("B purple", 478, 190), ("C red", 294, 470), ("D blue", 35, 337),
    ("A mine", 222, 26), ("B mine", 490, 170), ("C mine", 312, 487), ("D mine", 20, 356),
    ("Outer NE", 486, 17), ("Outer SW", 17, 491),
    ("North", 399, 26), ("East", 482, 343), ("South", 133, 489), ("West", 32, 178),
    ("Outer NW", 18, 16), ("Outer SE", 494, 493),
    ("NW shrine", 165, 103), ("NE shrine", 434, 138), ("Center", 252, 250),
    ("SW shrine", 82, 388), ("SE shrine", 346, 409),
)
# The native grid only distinguishes blocked and walkable. Keep materials
# separately for the editor and the private scenery pass.
WATER, WOODS, WALL, SHRINE, TRAIL, STONE, CLEARING = range(7)
COLORS = ((19, 61, 99), (17, 62, 48), (52, 56, 63), (244, 180, 49),
          (174, 126, 72), (148, 145, 130), (121, 143, 77))


def world(u, v):
    return (PIVOT[0] - u) * SCALE, (v - PIVOT[1]) * SCALE


def placements(pair):
    return place_starts(pair, LANDMARKS, world, TURNS)


# Each route has a half-width in reference pixels. Branches join the inner
# ring outside the four gates so a player can also bypass the temple.
ROUTES = (
    (14, [(208, 151), (252, 138), (294, 154), (342, 141), (369, 177),
          (363, 208), (380, 247), (385, 287), (348, 335), (299, 360),
          (252, 350), (209, 362), (163, 341), (153, 305), (135, 264),
          (134, 215), (164, 177), (208, 151)]),
    (18, [(235, 46), (295, 43), (320, 53), (372, 29), (399, 26)]),
    (14, [(237, 48), (235, 92), (251, 139)]),
    (12, [(228, 123), (193, 107), (165, 103)]),
    (13, [(340, 145), (345, 103), (376, 69), (377, 28)]),
    (12, [(358, 173), (391, 151), (434, 138)]),
    (17, [(478, 190), (449, 211), (461, 248), (481, 291), (482, 343)]),
    (13, [(476, 189), (439, 231), (401, 210), (363, 213)]),
    (12, [(379, 247), (391, 280), (433, 300), (477, 299)]),
    (12, [(314, 354), (335, 375), (346, 409)]),
    (18, [(294, 470), (273, 447), (216, 464), (172, 467), (133, 489)]),
    (14, [(286, 465), (299, 423), (288, 358)]),
    (13, [(165, 470), (166, 424), (185, 378), (166, 339)]),
    (13, [(81, 388), (125, 354), (164, 341)]),
    (17, [(35, 337), (50, 286), (30, 231), (32, 178)]),
    (13, [(35, 337), (93, 322), (149, 328)]),
    (14, [(31, 185), (82, 211), (134, 221)]),
    (11, [(18, 16), (31, 48), (74, 18), (105, 22)]),
    (11, [(486, 17), (482, 52), (465, 74)]),
    (11, [(494, 493), (482, 457), (448, 482)]),
    (11, [(17, 491), (47, 464), (63, 428), (82, 388)]),
    (11, [(105, 22), (145, 27), (191, 18), (235, 46)]),
    (11, [(465, 74), (453, 103), (434, 138)]),
    (11, [(448, 482), (477, 413), (482, 343)]),
)


@lru_cache(maxsize=1)
def materials():
    """Rasterize in simulation order. Positive X points left.

    Sample 3-cell squares to keep the contour complexity down. The native
    build rejected the finer contours during world creation. Leave a
    two-cell outer pad so blocks are centered on both axes.
    """
    block, pad = 3, 2
    width = (SIZE - 2 * pad) // block
    grid = bytearray(width * width)

    def brush(kind, radius, u, v):
        x, z = world(u, v)
        cx, cy = (width - 1) / 2 + x * 2 / block, (width - 1) / 2 + z * 2 / block
        r = radius * SCALE * 2 / block
        for row in range(max(0, ceil(cy - r)), min(width, floor(cy + r) + 1)):
            span = sqrt(max(0, r * r - (row - cy) ** 2))
            start, end = max(0, ceil(cx - span)), min(width, floor(cx + span) + 1)
            offset = row * width
            grid[offset + start:offset + end] = bytes([kind]) * (end - start)

    def stroke(kind, radius, points):
        for (x, y), (u, v) in zip(points, points[1:]):
            steps = ceil(hypot(u - x, v - y) / 2)
            for i in range(steps + 1):
                brush(kind, radius, x + (u - x) * i / steps, y + (v - y) * i / steps)

    # Forest perimeter, two deep inlets, two shallower ones.
    for row in range(7, width - 7):
        start = row * width + 7
        grid[start:start + width - 14] = bytes([WOODS]) * (width - 14)
    for radius, points in (
        (20, [(150, -45), (122, 79), (149, 129)]),
        (16, [(-36, 111), (83, 105), (121, 88)]),
        (23, [(411, 553), (391, 453), (397, 373)]),
        (20, [(393, 393), (457, 418), (554, 398)]),
        (17, [(544, 89), (464, 89), (397, 104)]),
        (16, [(-37, 435), (56, 413), (133, 417), (92, 463)]),
    ):
        stroke(WATER, radius, points)
    for radius, u, v in ((32, 140, 126), (38, 395, 369), (25, 178, 224),
                         (25, 334, 224), (25, 178, 277), (25, 334, 277)):
        brush(WATER, radius, u, v)
    for radius, points in ROUTES:
        stroke(CLEARING, radius + 4, points)
    # Leave space for the entire quarter-circle of worker pads at every
    # potential base. The terrain must stay identical when the sides swap.
    corners = ((-1, -1), (1, -1), (1, 1), (-1, 1))
    for i in range(4):
        for offset, radius, reach, (dx, dy) in ((0, 35, 64, corners[i]), (10, 30, 55, corners[(i+1) % 4])):
            _, u, v = LANDMARKS[i + offset]
            brush(CLEARING, radius, u, v)
            for step in range(0, reach - 9, 3):
                end = sqrt((reach - 9) ** 2 - step ** 2)
                stroke(CLEARING, 10, [(u + step * dx, v), (u + step * dx, v + end * dy)])
    for radius, points in ROUTES:
        stroke(TRAIL, radius - 4, points)
    for index in (8, 9, 14, 15):
        brush(CLEARING, 22, *LANDMARKS[index][1:])

    # Four paved approaches, a central court, and recessed temple walls.
    for x, y in ((256, 139), (381, 249), (256, 356), (130, 249)):
        stroke(STONE, 16, [(256, 249), (x, y)])
    brush(STONE, 65, 256, 249)
    for dx in (-1, 1):
        for dy in (-1, 1):
            for points in ([(21, 88), (21, 61), (59, 61), (59, 19), (99, 19)],
                           [(19, 39), (19, 19), (39, 19)]):
                stroke(WALL, 4, [(256 + dx * x, 249 + dy * y) for x, y in points])
            brush(WALL, 5, 256 + dx * 39, 249 + dy * 39)
    for _, u, v in LANDMARKS[16:]:
        brush(STONE, 20, u, v)
        brush(SHRINE, 9, u, v)
    rows = []
    for start in range(0, len(grid), width):
        row = bytes(v for v in grid[start:start+width] for _ in range(block))
        rows.append((bytes(pad) + row + bytes(pad)) * block)
    return bytes(pad * SIZE) + b"".join(rows) + bytes(pad * SIZE)


def cells():
    return materials().translate(bytes(2 if TRAIL <= k <= CLEARING else 0 for k in range(256)))


def load_layouts(grid):
    ground = cells()
    return [(key, f"TempleMap · {pair[0]} vs {pair[1]}",
             compile_layout(grid, placed_actions(grid, placements(pair)), ground))
            for pair, key in zip(PAIRS, KEYS)]
