"""Offline editor integration checks using only synthetic map templates."""
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from unittest import mock

from server.game_data import canonical_gzip, decompress_game_data
from server.protobuf_wire import field_bytes, field_uint, get_bytes, replace_fields
from tests.test_map_template import sample
from tools import map_editor
from tools.map_template import MapTemplate


class LauncherEditorTests(unittest.TestCase):
    def test_import_bases_do_not_become_starting_maps(self):
        cells = struct.pack('<IIII', 448, 448, 0x80000000, 0) + bytes(448 * 448)
        with tempfile.TemporaryDirectory() as folder:
            from server.custom_maps import MAPS
            for name, _ in MAPS.values():
                (Path(folder) / name).touch()
            with mock.patch('server.custom_maps.unpack', return_value=(cells, [])):
                page = map_editor.launcher_editor(folder)
        dataset = json.loads(page.split('id="dataset">', 1)[1].split('</script>', 1)[0])
        self.assertEqual([(item['key'], item['practice']) for item in dataset['layouts']], [('blank', 3)])
        self.assertEqual([item['practice'] for item in dataset['imports']], [1, 2])

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for editor logic")
    def test_placement_roundtrip_and_half_rotation(self):
        subprocess.run(["node", str(Path(__file__).with_name("map_editor_sites.cjs"))], check=True)

    def test_embedded_page_and_untrusted_layout(self):
        with tempfile.TemporaryDirectory() as folder:
            page = map_editor.launcher_editor()
            self.assertIn('"key":"blank"', page)
            self.assertNotIn('/*LAYOUTS*/', page)
            self.assertNotIn('/*TERRAIN*/', page)
            self.assertIn('function artwork(', page)
            self.assertNotIn('/*DESKTOP*/', page)
            self.assertIn('function bindDesktop(', page)
            self.assertNotIn('/*PLACEMENT*/', page)
            self.assertNotIn('/*ROTATION*/', page)
            self.assertIn('function halfCopy(', page)
            self.assertNotIn('/*TRACING*/', page)
            self.assertIn('function openDraft(', page)
            self.assertNotIn('id="pathMode"', page)
            self.assertNotIn('id="lockPaths"', page)
            self.assertIn('id="terrainMode"', page)
            self.assertIn('id="baseMode"', page)
            self.assertIn('function validateSites(', page)
            self.assertNotIn('"practice":3', page)
            (Path(folder) / 'temple.layout').write_bytes(b'not a layout')
            with self.assertRaisesRegex(ValueError, "Unsupported custom map"):
                map_editor.launcher_editor(folder)

    def test_palette_corresponds_to_authored_movement(self):
        from tools.map_project import TERRAIN
        from tools import map_temple
        self.assertEqual([name for name, _ in TERRAIN], [
            "Water", "Trees", "Walls", "Shrine", "Path", "Paving", "Grass", "Dunes", "Rocks", "Blocked", "Open",
            "Temple", "Palms", "Jungle", "Pillars", "Ruins", "Flagstone", "Reef", "Basalt", "Crystals",
            "Ferns", "Coral", "Moss"])
        self.assertEqual(bytes(TERRAIN[i][1] for i in map_temple.materials()), map_temple.cells())

    def test_assembly_keeps_local_rules(self):
        from server.custom_maps import assemble
        cells = struct.pack('<IIII', 4, 4, 0, 0) + bytes(16)
        rules = field_uint(9, 12)
        base = field_bytes(1, field_bytes(3, rules)) + field_bytes(2, b'stock')
        edited = assemble(cells, [], base)
        self.assertEqual(get_bytes(get_bytes(edited, 1), 3), rules)
        self.assertEqual(MapTemplate(canonical_gzip(edited)).cells, bytes(16))


def template_bytes(*, width=2, height=2, mode=1, name=None, body=None):
    base = MapTemplate(sample()[0])
    body = body if body is not None else bytes(width * height)
    header = struct.pack('<II', width, height) + base.header[8:]
    cell_data = header + body
    map_fields = {3: (field_uint(3, zlib.crc32(cell_data) & 0xffffffff),),
                  5: (field_bytes(5, cell_data),)}
    if name is not None:
        map_fields[2] = (field_bytes(2, name.encode('utf-8')),)
    map_config = replace_fields(base.map_config, map_fields)
    config = replace_fields(base.game_config, {4: (field_bytes(4, map_config),),
                                                36: (field_uint(36, mode),)})
    raw = replace_fields(base.raw, {1: (field_bytes(1, config),)})
    return canonical_gzip(raw)


def write_assets(root, *, optional=True, wrong_required_mode=False):
    files = [('1v1', 1), ('2v2', 2)]
    if optional:
        files += [('2vai', 5), ('1v1-test-grid', 1), ('2v2-desert', 2)]
    for key, mode in files:
        actual_mode = 5 if wrong_required_mode and key == '1v1' else mode
        (root / ('map-' + key + '.pb.gz')).write_bytes(template_bytes(mode=actual_mode))


def project_for(template, *, runs=None, fingerprint=None, order=2):
    metadata = template.metadata()
    return json.dumps(dict(version=1, name='Synthetic map',
        fingerprint=fingerprint or metadata['fingerprint'], width=metadata['width'],
        height=metadata['height'], order=order, runs=[] if runs is None else runs),
        separators=(',', ':')).encode('utf-8')


class MapEditorTests(unittest.TestCase):
    def test_sources_report_optional_missing_and_reject_wrong_required_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            assets = Path(temp)
            write_assets(assets, optional=False)
            templates, missing = map_editor.source_maps(assets)
            self.assertEqual([key for key, _, _ in templates], ['1v1', '2v2'])
            self.assertEqual(missing, ['map-2vai.pb.gz', 'map-1v1-test-grid.pb.gz', 'map-2v2-desert.pb.gz'])
            self.assertTrue(all(src.with_cells(src.cells) == src.compressed for _, _, src in templates))
            (assets / 'map-1v1.pb.gz').unlink()
            with self.assertRaisesRegex(ValueError, 'Missing required export map-1v1.pb.gz'):
                map_editor.source_maps(assets)
            write_assets(assets, optional=False, wrong_required_mode=True)
            with self.assertRaisesRegex(ValueError, 'Unexpected game mode in map-1v1.pb.gz'):
                map_editor.source_maps(assets)

    def test_symmetric_revision_compiles_with_source_header_and_actions_intact(self):
        source = MapTemplate(template_bytes(width=4, height=4, body=bytes(16)))
        document = project_for(source, runs=[[5, 1, 2]])
        output = map_editor.compile_project(source, document)
        revised = MapTemplate(output)
        self.assertEqual(revised.cells[5], 2)
        self.assertEqual(revised.cells[10], 2)
        self.assertEqual(revised.header, source.header)
        self.assertEqual(revised.initial_actions, source.initial_actions)
        self.assertEqual(revised.checksum, zlib.crc32(revised.header + revised.cells) & 0xffffffff)
        bad = project_for(source, runs=[[5, 1, 2]], fingerprint='0' * 64)
        with self.assertRaisesRegex(ValueError, 'fingerprint does not match'):
            map_editor.compile_project(source, bad)

    def test_make_editor_escapes_untrusted_name_with_temporary_html(self):
        injection = '</script><script>bad()</script>'
        source = MapTemplate(template_bytes(name=injection))
        with tempfile.TemporaryDirectory() as temp:
            web = Path(temp)
            (web / 'index.html').write_text('<html><style>/*STYLE*/</style><script>/*LAYOUTS*/\n/*APP*/</script></html>', encoding='utf-8')
            (web / 'editor.css').write_text('/* mocked css */', encoding='utf-8')
            (web / 'editor.js').write_text('/* mocked js */', encoding='utf-8')
            with mock.patch.object(map_editor, 'WEB', web):
                page = map_editor.make_editor([('synthetic', injection, source)], [], None)
        self.assertNotIn(injection, page)
        self.assertIn(r'\u003c/script>\u003cscript>bad()', page)

    def test_reference_fingerprint_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'reference.jpg'
            image.write_bytes(b'not the approved reference')
            with self.assertRaisesRegex(ValueError, 'original 447'):
                map_editor.reference_data(image)


if __name__ == '__main__':
    unittest.main()
