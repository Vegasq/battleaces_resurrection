"""Synthetic trajectory checks for the bounded native Test Grid probe."""
import copy
import json
import unittest
from types import SimpleNamespace

from tools.verify_map_pathing import assess, patched_cells


def trajectory(route, *, detour=False, army=0):
    sign = 1 - 2 * army
    start, end = ((34, 18), (-32, 18)) if route == "travel" else ((34, 7), (-32, 7))
    samples = []
    for frame in list(range(192, 529, 4)) + [530] + list(range(532, 1001, 4)):
        if frame <= 528:
            x, z = start
        else:
            progress = min(1.0, (frame - 530) / 140)
            x = start[0] + (end[0] - start[0]) * progress
            z = start[1] + (end[1] - start[1]) * progress
            if detour and route == "travel" and 3 <= x < 8:
                z = 22
        samples.append([frame, sign * x, sign * z])
    return samples


def valid_records():
    records = {}
    for terrain in ("stock", "patch", "stock_repeat"):
        for route in ("travel", "control"):
            records[f"{terrain}_{route}"] = {
                slot: trajectory(route, detour=(terrain == "patch"), army=slot)
                for slot in (0, 1)
            }
    return records


class VerifyMapPathingTests(unittest.TestCase):
    def test_assess_accepts_symmetric_patch_control_and_repeat(self):
        summaries = assess(valid_records())
        self.assertEqual(summaries["control_patch_max_delta_army0"], 0)
        self.assertEqual(summaries["stock_travel_mirror_max_error"], 0)
        self.assertGreater(summaries["travel_patch_max_deviation_army0"], 0)

    def test_assess_accepts_json_loaded_string_slot_keys(self):
        records = json.loads(json.dumps(valid_records()))
        self.assertEqual(assess(records)["patch_control_mirror_max_error"], 0)

    def test_patch_is_paired_and_rejects_wrong_cell_length(self):
        template = SimpleNamespace(cells=bytes([2]) * (240 * 240))
        cells = patched_cells(template)
        self.assertEqual(cells.count(0), 240)
        with self.assertRaises(ValueError):
            patched_cells(SimpleNamespace(cells=b"bad"))

    def test_rejects_incomplete_records_and_short_or_missing_paths(self):
        records = valid_records()
        del records["stock_control"]
        with self.assertRaisesRegex(ValueError, "incomplete trajectory"):
            assess(records)
        records = valid_records()
        records["patch_travel"][0] = []
        with self.assertRaisesRegex(ValueError, "trajectory too short"):
            assess(records)

    def test_rejects_stock_repeat_drift(self):
        records = valid_records()
        records["stock_repeat_travel"][0][10][1] += 0.001
        with self.assertRaisesRegex(ValueError, "stock repeat differs"):
            assess(records)
        records = valid_records()
        records["stock_repeat_travel"][0][90][0] += 1
        with self.assertRaisesRegex(ValueError, "sample frames differ"):
            assess(records)

    def test_rejects_patch_that_does_not_detour_or_changes_control(self):
        records = valid_records()
        records["patch_travel"] = {slot: trajectory("travel", army=slot) for slot in (0, 1)}
        with self.assertRaisesRegex(ValueError, "edited route did not avoid"):
            assess(records)
        records = valid_records()
        records["patch_control"][1][90][2] += 0.01
        with self.assertRaisesRegex(ValueError, "control path changed"):
            assess(records)
        records = valid_records()
        records["patch_control"][1][90][0] += 1
        with self.assertRaisesRegex(ValueError, "sample frames differ"):
            assess(records)

    def test_rejects_failure_to_reach_target_and_mirror_error(self):
        records = valid_records()
        records["stock_travel"][0][-1][1] = 0
        with self.assertRaisesRegex(ValueError, "failed to reach route end"):
            assess(records)
        records = valid_records()
        records["stock_travel"][1][90][2] += 0.02
        records["stock_repeat_travel"][1] = copy.deepcopy(records["stock_travel"][1])
        with self.assertRaisesRegex(ValueError, "mirror error"):
            assess(records)

    def test_rejects_mirror_error_for_edited_and_control_trajectories(self):
        for terrain, route in (("patch", "travel"), ("stock", "control")):
            with self.subTest(terrain=terrain, route=route):
                records = valid_records()
                # Keep paired per-army comparisons stable so the mirror assertion is isolated.
                if route == "control":
                    for label in ("stock", "patch", "stock_repeat"):
                        records[f"{label}_{route}"][1][90][2] += 0.02
                else:
                    records["patch_travel"][1][90][2] += 0.02
                with self.assertRaisesRegex(ValueError, f"{terrain} {route} mirror error"):
                    assess(records)


if __name__ == "__main__":
    unittest.main()
