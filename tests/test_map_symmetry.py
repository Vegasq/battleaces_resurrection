import unittest

from tools.map_symmetry import differences, orbit, symmetric_patch


class OrbitTests(unittest.TestCase):
    def test_order_one_and_two(self):
        self.assertEqual(orbit(1, 2, 4, 5, 1), ((1, 2),))
        self.assertEqual(orbit(0, 0, 4, 3, 2), ((0, 0), (3, 2)))

    def test_fourfold_clockwise_odd_even_and_center(self):
        self.assertEqual(orbit(0, 1, 5, 5, 4), ((0, 1), (3, 0), (4, 3), (1, 4)))
        self.assertEqual(orbit(0, 0, 4, 4, 4), ((0, 0), (3, 0), (3, 3), (0, 3)))
        self.assertEqual(orbit(2, 2, 5, 5, 4), ((2, 2),))

    def test_invalid_orbit_inputs(self):
        for args in ((True, 0, 3, 3, 1), (0, False, 3, 3, 1), (0, 0, True, 3, 1),
                     (0, 0, 3, 3, True)):
            with self.subTest(args=args), self.assertRaises(TypeError):
                orbit(*args)
        for args in ((-1, 0, 3, 3, 1), (0, 0, 0, 3, 1), (0, 0, 3, 2, 4),
                     (0, 0, 3, 3, 3)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                orbit(*args)


class DifferenceTests(unittest.TestCase):
    def test_rectangular_half_turn_mismatch_reports_all_involved_sorted(self):
        cells = bytearray(4 * 2)
        cells[0] = 2
        self.assertEqual(differences(bytes(cells), 4, 2, 2), [0, 7])

    def test_square_quarter_turn_detects_complete_orbit(self):
        cells = bytearray(5 * 5)
        cells[0] = 2
        self.assertEqual(differences(bytes(cells), 5, 5, 4), [0, 4, 20, 24])

    def test_symmetric_and_order_one_grids_have_no_differences(self):
        self.assertEqual(differences(bytes([2] * 16), 4, 4, 4), [])
        self.assertEqual(differences(bytes(range(6)), 3, 2, 1), [])

    def test_buffer_and_shape_validation(self):
        with self.assertRaises(TypeError):
            differences(bytearray(4), 2, 2)
        with self.assertRaises(ValueError):
            differences(b"\x00", 2, 2)
        with self.assertRaises(ValueError):
            differences(bytes(6), 3, 2, 4)


class PatchTests(unittest.TestCase):
    def test_single_edit_translates_to_full_orbit_and_preserves_other_cells(self):
        original = bytes([1] * 25)
        changed = symmetric_patch(original, 5, 5, {0: 2}, 4)
        self.assertEqual([i for i, value in enumerate(changed) if value != original[i]], [0, 4, 20, 24])
        self.assertTrue(all(changed[i] == 2 for i in (0, 4, 20, 24)))
        self.assertTrue(all(changed[i] == 1 for i in set(range(25)) - {0, 4, 20, 24}))

    def test_rectangular_half_turn_and_compatible_multi_edit(self):
        original = bytes(12)
        changed = symmetric_patch(original, 4, 3, {1: 2, 10: 2}, 2)
        self.assertEqual([i for i, value in enumerate(changed) if value], [1, 10])

    def test_conflicting_edits_in_same_orbit_fail(self):
        with self.assertRaises(ValueError):
            symmetric_patch(bytes(16), 4, 4, {0: 2, 3: 0}, 4)

    def test_invalid_changes_rejected_including_booleans(self):
        for changes in ({True: 2}, {0: True}, {-1: 2}, {4: 2}, {0: 1}):
            with self.subTest(changes=changes), self.assertRaises((TypeError, ValueError)):
                symmetric_patch(bytes(4), 2, 2, changes, 2)
        with self.assertRaises(TypeError):
            symmetric_patch(bytes(4), 2, 2, [(0, 2)], 2)
        with self.assertRaises(TypeError):
            symmetric_patch(bytearray(4), 2, 2, {}, 2)


if __name__ == "__main__":
    unittest.main()
