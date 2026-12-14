"""Worker-frame regression checks with synthetic marker and bounds logs."""
import unittest

from tools.map_preview.worker_clearance import add_mounts
from tools.verify_map_borders import EXPANSION_SLOTS, check


def example():
    objects, lines = [], ["FRAME loaded f=8"]
    for z in (-45, 45):
        workers = []
        for x in (-25, -15, -5, 5):
            lines.append(f"REEF HQ pad {x} {z} center={x}.000 {z}.000")
            # Yaw 90 sends the model's forward direction along positive X.
            lines.append(f"FRAME HQ marker=({x}.000 0.040 {z}.000) yaw=90.000 "
                         f"origin=({x + 3.646:.3f} -4.190 {z - .028:.3f}) scale=(1.645 1.645 1.645) "
                         f"center=({x + 6.158:.3f} -3.489 {z - .032:.3f}) top=0.462 error=0.0010")
            workers.extend([(x, z)] * 8)
        objects.append(dict(kind="core", workers=workers))
        workers = []
        lines.append(f"FRAME expansion marker=(0.000 -0.120 {z}.000) yaw=0.000 "
                     f"origin=(0.000 -0.120 {z}.000) scale=(0.355 0.355 0.355) "
                     f"center=(0.000 0.027 {z + 14.27:.3f}) top=0.387 error=0.0010")
        for x, dz in EXPANSION_SLOTS:
            lines.append(f"REEF expansion pad {x} {z + dz} center={x} {z + dz}")
            workers.extend([(x, z + dz)] * 4)
        objects.append(dict(kind="expansion", workers=workers))
    return objects, "\n".join(lines)


class BorderTests(unittest.TestCase):
    def test_rear_plates_rotate_with_both_armies(self):
        def vertices(turn):
            points = []
            add_mounts([(0, 0, turn), (0, 0, turn)], lambda color, *p: points.extend(p))
            return points

        front = vertices(0)
        self.assertEqual(len(front), 8 * 6 * 4)
        half = len(front) // 2
        for (x, y, z), (u, h, v) in zip(front[:half], front[half:]):
            self.assertAlmostEqual(x, -u)
            self.assertAlmostEqual(z, -v)
            self.assertTrue(.014 < y == h < .04)
        for (x, y, z), (u, h, v) in zip(front, vertices(90)):
            self.assertAlmostEqual(z, u)
            self.assertAlmostEqual(-x, v)

    def test_all_worker_groups_have_a_unique_pad_and_frame(self):
        result = check(*example())
        self.assertEqual((result["sites"], result["frames"]), (16, 10))
        self.assertEqual(result["max_frame_site_error"], 0)

    def test_visible_bounds_must_follow_the_marker(self):
        objects, log = example()
        for original, changed in (("center=(0.000", "center=(35.000"),
                                  ("yaw=90.000", "yaw=0.000"),
                                  ("top=0.462", "top=-0.300"),
                                  ("1.645 1.645", "1.645 0.329"),
                                  ("FRAME expansion", "missing expansion")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check(objects, log.replace(original, changed, 1))

    def test_misplaced_worker_and_failed_installation(self):
        objects, log = example()
        with self.assertRaises(ValueError):
            check(objects, log + "\nFRAME failed")
        objects[0]["workers"][:8] = objects[0]["workers"][8:16]
        with self.assertRaises(ValueError):
            check(objects, log)
