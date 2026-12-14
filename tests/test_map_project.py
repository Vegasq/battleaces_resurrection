import json
import unittest

from tools.map_project import apply_project


class Template:
    def __init__(self, width=6, height=4, cells=None):
        self.width = width
        self.height = height
        self.cells = bytes(width * height) if cells is None else cells

    def metadata(self):
        return {"fingerprint": "a" * 64, "width": self.width, "height": self.height}


def project(template=None, **updates):
    template = template or Template()
    document = {
        "version": 1,
        "name": "Practice map",
        "fingerprint": "a" * 64,
        "width": template.width,
        "height": template.height,
        "order": 2,
        "runs": [[7, 1, 2]],
    }
    document.update(updates)
    return json.dumps(document, separators=(",", ":")).encode("utf-8")


class ApplyProjectTests(unittest.TestCase):
    def test_valid_project_applies_full_orbit_and_preserves_other_cells(self):
        template = Template(cells=bytes([1] * 24))
        result = apply_project(template, project(template))
        self.assertEqual(len(result), 24)
        self.assertEqual([i for i, value in enumerate(result) if value != 1], [7, 16])
        self.assertTrue(all(result[index] == 2 for index in (7, 16)))
        self.assertTrue(all(result[index] == 1 for index in set(range(24)) - {7, 16}))

    def test_material_runs_apply_walkability_and_keep_symmetry_strict(self):
        template = Template()
        for material in range(23):
            with self.subTest(material=material):
                raw = project(version=2, brushOrder=2, runs=[[7, 1, material]])
                expected = 2 if material in (4, 5, 6, 7, 10, 16, 20) else 0
                self.assertEqual(apply_project(template, raw)[7:17:9], bytes([expected, expected]))
        mixed = project(version=2, order=1, brushOrder=2, runs=[[7, 1, 7], [16, 1, 1]])
        self.assertEqual(apply_project(template, mixed)[7:17:9], bytes([2, 0]))
        for updates in (dict(brushOrder=1), dict(brushOrder=4), dict(brushOrder=True),
                        dict(runs=[[7, 1, 23]]), dict(runs=[[7, 1, -1]]), dict(runs=[[16, 1, 1]])):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                apply_project(template, project(**dict(dict(version=2, brushOrder=2), **updates)))

    def test_empty_runs_are_identity(self):
        template = Template(cells=bytes(range(24)))
        self.assertEqual(apply_project(template, project(template, runs=[])), template.cells)

    def test_order_four_square_project(self):
        template = Template(6, 6)
        result = apply_project(template, project(template, width=6, height=6, order=4, runs=[[7, 1, 2]]))
        self.assertEqual([i for i, value in enumerate(result) if value], [7, 10, 25, 28])

    def test_document_size_and_json_encoding(self):
        template = Template()
        with self.assertRaises(ValueError):
            apply_project(template, b" " * (2 * 1024 * 1024 + 1))
        with self.assertRaises(TypeError):
            apply_project(template, bytearray(b"{}"))
        with self.assertRaises(ValueError):
            apply_project(template, b"\xff")
        with self.assertRaises(ValueError):
            apply_project(template, b"{bad json")

    def test_exact_schema_and_duplicate_keys(self):
        template = Template()
        with self.assertRaises(ValueError):
            apply_project(template, project(template, extra=True))
        with self.assertRaises(ValueError):
            apply_project(template, project(template).replace(b'"name":"Practice map"', b'"name":"one","name":"two"'))
        with self.assertRaises(ValueError):
            apply_project(template, project(template, version=2))

    def test_template_fingerprint_and_dimensions_must_match(self):
        template = Template()
        with self.assertRaises(ValueError):
            apply_project(template, project(template, fingerprint="b" * 64))
        with self.assertRaises(ValueError):
            apply_project(template, project(template, fingerprint="A" * 64))
        with self.assertRaises(ValueError):
            apply_project(template, project(template, width=5))

    def test_name_must_be_stripped_bounded_and_without_controls(self):
        template = Template()
        for name in ("", " padded ", "bad\nname", "x" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                apply_project(template, project(template, name=name))

    def test_boolean_and_invalid_types_are_rejected(self):
        template = Template()
        for field, value in (("version", True), ("width", True), ("height", True), ("order", True),
                             ("name", 4), ("runs", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                apply_project(template, project(template, **{field: value}))
        with self.assertRaises(ValueError):
            apply_project(Template(cells=bytearray(24)), project())

    def test_runs_are_sorted_nonoverlapping_in_bounds_and_within_rows(self):
        template = Template()
        for runs in ([[8, 1, 2], [7, 1, 2]], [[7, 2, 2], [8, 1, 0]],
                     [[10, 2, 2]], [[24, 1, 2]], [[7, 0, 2]], [[-1, 1, 2]]):
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                apply_project(template, project(template, runs=runs))
        with self.assertRaises(ValueError):
            apply_project(template, project(template, runs=[[7, True, 2]]))

    def test_values_border_and_canonical_orbits_are_enforced(self):
        template = Template()
        for runs in ([[7, 1, 1]], [[7, 1, True]], [[0, 1, 2]], [[16, 1, 2], [7, 1, 2]]):
            with self.subTest(runs=runs), self.assertRaises(ValueError):
                apply_project(template, project(template, runs=runs))

    def test_fourfold_requires_square_and_valid_template_body(self):
        with self.assertRaises(ValueError):
            apply_project(Template(6, 4), project(Template(6, 4), order=4))
        with self.assertRaises(ValueError):
            apply_project(Template(cells=b"short"), project())


if __name__ == "__main__":
    unittest.main()
