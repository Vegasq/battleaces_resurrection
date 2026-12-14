"""Turtle Rock uses only synthetic Test Grid actions in CI."""
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from server.game_data import canonical_gzip
from server.protobuf_wire import (field_bytes, field_uint, get_bytes, get_repeated_bytes,
                                  get_uint, replace_fields)
from tools import map_turtle as rock
from tools.map_editor import LANDMARKS, compile_project, make_editor, source_maps
from tools.map_template import MapTemplate
from tools.verify_turtle_routes import target_for
from tests.test_map_template import position, sample


def synthetic_grid():
    base = MapTemplate(sample()[0])
    actions = []
    for index in range(4):
        core = index < 2
        sign = 1 if index % 2 == 0 else -1
        x, z = 12 * sign, 20 * sign
        rot = field_uint(4 if sign == 1 else 2, 1 << 32)
        workers = []
        for i in range(32 if core else 16):
            point = position(x + sign * (1 + i / 4), z + 2 * sign)
            workers.append(field_bytes(1, field_bytes(1, point) + field_bytes(2, rot) + field_uint(88, 7)))
        setup = (b"" if core else field_bytes(1, b"")) + field_bytes(3, b"".join(workers))
        create = (field_uint(1, 3 if core else 19) + field_bytes(3, position(x, z)) +
                  field_bytes(4, rot) + field_bytes(5, setup) + field_uint(70, 11))
        actions.append(field_bytes(2, field_bytes(2, create)))
    return MapTemplate(canonical_gzip(replace_fields(base.raw, {2: actions})))


def open_grid():
    row = bytes([0]) + bytes([2]) * (rock.SIZE - 2) + bytes([0])
    return bytes(rock.SIZE) + row * (rock.SIZE - 2) + bytes(rock.SIZE)


def terrain(grid, cells):
    data = struct.pack("<II", rock.SIZE, rock.SIZE) + grid.header[8:] + cells
    return struct.pack("<I", zlib.crc32(data)) + data


class TurtleRockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = synthetic_grid()
        cls.cells = open_grid()

    def test_opposites_and_world_orientation(self):
        for pair in rock.PAIRS:
            markers = rock.placements(pair, LANDMARKS)
            self.assertEqual("".join(p.letter for p in markers), pair * 2)
            swapped = rock.placements(pair[::-1], LANDMARKS)
            for i, marker in enumerate(markers):
                other = swapped[i ^ 1]
                self.assertEqual((marker.x, marker.z), (other.x, other.z))
                self.assertEqual((other.yaw - marker.yaw) % 360, 180)
        with self.assertRaisesRegex(ValueError, "opposite"):
            rock.placements("AB", LANDMARKS)
        self.assertAlmostEqual(rock.placements("BD", LANDMARKS)[0].x, -69.8)

    def test_adjusted_positions_preserve_original_and_keep_mines(self):
        old = [list(p) for p in LANDMARKS]
        paired = rock.paired_landmarks(LANDMARKS)
        self.assertEqual(LANDMARKS, old)
        self.assertEqual(paired[4:10], old[4:10])
        for pair in rock.PAIRS:
            a, b, c, d = rock.placements(pair, paired)
            self.assertAlmostEqual(a.x, -b.x)
            self.assertAlmostEqual(a.z, -b.z)
            self.assertAlmostEqual(c.x, -d.x)
            self.assertAlmostEqual(c.z, -d.z)
        lanes = rock.clear_approaches(bytes(len(self.cells)), paired)
        self.assertEqual(lanes, lanes[::-1])
        self.assertGreater(lanes.count(2), 0)
        self.assertFalse(any(lanes[:rock.SIZE]))
        self.assertEqual(rock.clear_approaches(lanes, paired), lanes)

    def test_target_distances_are_independent_of_player_slot(self):
        paired = rock.paired_landmarks(LANDMARKS)
        for pair in rock.PAIRS:
            sites = rock.placements(pair, paired)
            reversed_sites = rock.placements(pair[::-1], paired)
            for route in ("expansion", "center", "opponent", "near", "far"):
                target = target_for(sites, 0, route)
                self.assertEqual(target, target_for(reversed_sites, 1, route))
            self.assertAlmostEqual(math.dist(target_for(sites, 0, "expansion"),
                                             (sites[2].x, sites[2].z)), 7.5)
            self.assertAlmostEqual(math.dist(target_for(sites, 0, "opponent"),
                                             (sites[1].x, sites[1].z)), 11.5)
            self.assertNotEqual(target_for(sites, 0, "near"), target_for(sites, 0, "far"))
        with self.assertRaisesRegex(ValueError, "Unknown route"):
            target_for(sites, 0, "missing")

    def test_wrong_source_and_bad_terrain_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "verified"):
            rock.actions_for(self.grid, "AC", LANDMARKS)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "bad.bin"
            path.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "file size"):
                rock.load_layouts(self.grid, path, LANDMARKS)
            path.write_bytes(terrain(self.grid, self.cells)[:-1] + b"X")
            with self.assertRaisesRegex(ValueError, "CRC"):
                rock.load_layouts(self.grid, path, LANDMARKS)
            with self.assertRaisesRegex(ValueError, "Missing required"):
                source_maps(root, path)

    def test_swapped_workers_world_rotations_and_setup_survive(self):
        with patch.object(rock, "GRID_FINGERPRINT", self.grid.metadata()["fingerprint"]):
            ac = rock.build_layout(self.grid, "AC", LANDMARKS, self.cells)
            ca = rock.build_layout(self.grid, "CA", LANDMARKS, self.cells)
        self.assertEqual(ac.cells, ca.cells)
        self.assertNotEqual(ac.metadata()["fingerprint"], ca.metadata()["fingerprint"])
        self.assertEqual([p["owner"] for p in ca.objects], [0, 1, 0, 1])
        self.assertEqual([p["order"] for p in ca.objects], [None, None, 0, 0])
        self.assertEqual(sum(len(p["workers"]) for p in ca.objects), 96)
        for i, obj in enumerate(ca.objects):
            self.assertEqual(obj["workers"], ac.objects[i ^ 1]["workers"])
            self.assertAlmostEqual(math.hypot(*obj["rotation"]), 1)
        self.assertEqual(ca.objects[0]["workers"][0], [-35., 68.])
        entity = get_bytes(ca.initial_actions[0], 2)
        self.assertEqual(get_uint(entity, 70), 11)
        worker = get_repeated_bytes(get_bytes(get_bytes(entity, 5), 3), 1)[0]
        self.assertEqual(get_uint(worker, 88), 7)
        self.assertEqual(get_bytes(worker, 2), get_bytes(entity, 4))
        self.assertEqual(get_uint(ca.raw, 97), get_uint(self.grid.raw, 97))

    def test_editor_templates_without_source_image_and_compiler(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "layout.bin"
            path.write_bytes(terrain(self.grid, self.cells))
            with patch.object(rock, "GRID_FINGERPRINT", self.grid.metadata()["fingerprint"]):
                layouts = rock.load_layouts(self.grid, path, LANDMARKS)
            self.assertEqual(tuple(k for k, _, _ in layouts), rock.KEYS)
            self.assertEqual(len({t.metadata()["fingerprint"] for _, _, t in layouts}), 8)
            page = make_editor(layouts, [])
            self.assertIn('"pair":"BD"', page)
            self.assertIn('"reference":null', page)
            template = layouts[-1][2]
            doc = dict(version=1, name="Renamed", width=rock.SIZE, height=rock.SIZE,
                       fingerprint=template.metadata()["fingerprint"], order=1, runs=[])
            def encode():
                return json.dumps(doc).encode()

            self.assertEqual(compile_project(template, encode(), turtle=True), template.compressed)
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                compile_project(layouts[0][2], encode(), turtle=True)
            doc["runs"] = [[rock.SIZE * (rock.SIZE // 2 + 32) + 1, rock.SIZE - 2, 0]]
            with self.assertRaisesRegex(ValueError, "disconnects"):
                compile_project(template, encode(), turtle=True)

    def test_connected_check_detects_wrapping_and_worker_footprints(self):
        row = rock.SIZE // 2
        cells = bytearray(rock.SIZE ** 2)
        cells[row * rock.SIZE - 1] = cells[row * rock.SIZE] = 2
        objects = [dict(x=-112, z=0, workers=[(111.5, -0.5)])]
        with self.assertRaisesRegex(ValueError, "disconnects"):
            rock.validate_paths(cells, objects)
        cells[row * rock.SIZE - 1] = 0
        with self.assertRaisesRegex(ValueError, "blocks"):
            rock.validate_paths(cells, objects)
