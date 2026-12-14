"""TempleMap geometry, slot changes and private project checks without game assets."""
from math import floor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_map_editor import project_for, write_assets
from tests.test_map_turtle import synthetic_grid
from tools import map_editor, map_temple as temple, map_turtle
from tools.verify_turtle_routes import ROUTES, target_for


def index_at(x, z):
    return floor(224 + z * 2) * 448 + floor(224 + x * 2)


class TempleMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = synthetic_grid()
        cls.fingerprint = cls.grid.metadata()["fingerprint"]
        with patch.object(map_turtle, "GRID_FINGERPRINT", cls.fingerprint):
            cls.layouts = temple.load_layouts(cls.grid)

    def test_geometry_and_landmarks(self):
        cells = temple.cells()
        self.assertEqual(len(cells), 448 * 448)
        self.assertEqual(cells.count(2), 73089)
        self.assertEqual(set(cells), {0, 2})
        for i, (name, u, v) in enumerate(temple.LANDMARKS):
            pos = index_at(*temple.world(u, v))
            self.assertEqual(cells[pos], 2 if i < 16 else 0, name)
            self.assertEqual(temple.materials()[pos] == temple.SHRINE, i >= 16, name)
        for u, v in ((256, 160), (345, 249), (256, 337), (160, 249)):
            self.assertEqual(temple.materials()[index_at(*temple.world(u, v))], temple.STONE)
        # Every walkable cell belongs to a single component, including unused sites.
        component = {cells.index(2)}
        queue = list(component)
        for i in queue:
            self.assertTrue(20 <= i % 448 < 428 and 20 <= i // 448 < 428)
            for j in (i - 1, i + 1, i - 448, i + 448):
                if cells[j] and j not in component:
                    queue.append(j)
                    component.add(j)
        self.assertEqual(len(component), cells.count(2))

    def test_side_changes_keep_positions_and_terrain(self):
        self.assertEqual(tuple(key for key, _, _ in self.layouts), temple.KEYS)
        self.assertEqual(len({t.metadata()["fingerprint"] for _, _, t in self.layouts}), 4)
        for key, label, t in self.layouts:
            self.assertTrue(label.startswith("TempleMap"))
            self.assertEqual(t.cells, temple.cells())
            self.assertEqual([o["owner"] for o in t.objects], [0, 1, 0, 1])
            self.assertEqual([len(o["workers"]) for o in t.objects], [32, 32, 16, 16])
            pair = key[-2:].upper()
            sites, swapped = temple.placements(pair), temple.placements(pair[::-1])
            for i, p in enumerate(sites):
                other = swapped[i ^ 1]
                self.assertEqual((p.x, p.z), (other.x, other.z))
                self.assertEqual((p.yaw - other.yaw) % 360, 180)
                self.assertAlmostEqual(p.x, t.objects[i]["x"])
                self.assertAlmostEqual(p.z, t.objects[i]["z"])
            for route in ROUTES:
                goal = target_for(sites, 0, route, temple=True)
                self.assertEqual(goal, target_for(swapped, 1, route, temple=True))
                self.assertEqual(t.cells[index_at(*goal)], 2)
        with self.assertRaisesRegex(ValueError, "opposite"):
            temple.placements("AB")

    def test_source_guards_and_optional_overlay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_assets(root, optional=False)
            with self.assertRaisesRegex(ValueError, "test-grid"):
                map_editor.source_maps(root, temple_map=True)
            (root / "map-1v1-test-grid.pb.gz").write_bytes(self.grid.compressed)
            with self.assertRaisesRegex(ValueError, "verified"):
                map_editor.source_maps(root, temple_map=True)
            with patch.object(map_turtle, "GRID_FINGERPRINT", self.fingerprint):
                maps, missing = map_editor.source_maps(root, temple_map=True)
            page = map_editor.make_editor(maps, missing)
            self.assertIn('"family":"temple"', page)
            self.assertIn('"temple":{"reference":null', page)
            self.assertIn('"pivot":[255.5,255.5]', page)
            ref = root / "wrong.jpg"
            ref.write_bytes(bytes(92812))
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                map_editor.reference_data(ref, temple=True)

    def test_compile_rejects_blocked_spawn_and_other_assignment(self):
        a, b = self.layouts[0][2], self.layouts[1][2]
        self.assertEqual(map_editor.compile_project(a, project_for(a), island=True), a.compressed)
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            map_editor.compile_project(a, project_for(b), island=True)
        worker = a.objects[0]["workers"][0]
        doc = project_for(a, order=1, runs=[[index_at(*worker), 1, 0]])
        with self.assertRaisesRegex(ValueError, "blocks"):
            map_editor.compile_project(a, doc, island=True)
