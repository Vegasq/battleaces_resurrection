"""Synthetic bounded map-import and lossless pass-through checks."""
import gzip
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from server.game_data import decompress_game_data
from server.protobuf_wire import (field_bytes, field_uint, get_bytes, get_uint,
                                  get_repeated_bytes, parse_fields, replace_fields)
from tools.map_template import MapTemplate, MapTemplateError, MAX_COMPRESSED, read_map


def fixed(value):
    encoded = round(value * (1 << 32)) & 0xffffffffffffffff
    return field_uint(1, encoded) if encoded else b''


def position(x, z):
    encoded_z = round(z * (1 << 32)) & 0xffffffffffffffff
    return fixed(x) + (field_uint(3, encoded_z) if encoded_z else b'')


def spawn(kind, owner, x, z, *, order=None, workers=()):
    action = field_uint(1, kind) + (field_uint(2, owner) if owner else b'')
    action += field_bytes(3, position(x, z))
    if order is not None:
        action += field_bytes(5, field_bytes(1, field_uint(1, order) if order else b''))
    if workers:
        hardpoints = b''.join(field_bytes(1, field_bytes(1, position(wx, wz))) for wx, wz in workers)
        action += field_bytes(5, field_bytes(3, hardpoints))
    return field_bytes(2, field_bytes(2, action))


def sample(*, checksum_delta=0, extra=1):
    header = struct.pack('<II', 2, 2) + b'header!!'
    body = bytes((0, 2, 2, 0))
    cell_data = header + body
    checksum = (zlib.crc32(cell_data) + checksum_delta) & 0xffffffff
    map_config = (field_bytes(1, b'test-scene') + field_bytes(2, b'Test Map') +
                  field_uint(3, checksum) + field_bytes(5, cell_data) + field_uint(99, 7))
    config = field_bytes(4, map_config) + field_uint(98, 8)
    core = spawn(3, 0, 1.5, -2, workers=((1.75, -1.5), (-1.25, 4)))
    expansion = spawn(19, 1, -3, 4, order=0)
    air = spawn(88, 0, 0, 2)
    ground = spawn(89, 1, -4, -5)
    raw = field_bytes(1, config) + core + expansion + air + ground + field_uint(97, extra)
    return gzip.compress(raw, mtime=123456), cell_data


class MapTemplateTests(unittest.TestCase):
    def test_metadata_decodes_grid_objects_workers_and_fingerprint(self):
        compressed, _ = sample()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'template.pb.gz'
            path.write_bytes(compressed)
            template = read_map(path)
        metadata = template.metadata()
        self.assertEqual((metadata['name'], metadata['scene'], metadata['mode']),
                         ('Test Map', 'test-scene', 1))
        self.assertEqual((metadata['width'], metadata['height']), (2, 2))
        self.assertEqual(template.header, struct.pack('<II', 2, 2) + b'header!!')
        self.assertEqual(metadata['histogram'], {'0': 2, '2': 2})
        self.assertEqual(metadata['different_pairs'], 0)
        self.assertEqual([item['kind'] for item in metadata['objects']],
                         ['core', 'expansion', 'air', 'ground'])
        self.assertEqual(metadata['objects'][0]['owner'], 0)
        self.assertEqual(metadata['objects'][0]['workers'], [[1.75, -1.5], [-1.25, 4.0]])
        self.assertEqual(metadata['objects'][1]['order'], 0)
        self.assertEqual(len(metadata['fingerprint']), 64)
        self.assertEqual(metadata['fingerprint'], MapTemplate(sample(extra=2)[0]).metadata()['fingerprint'])

    def test_noop_is_byte_identical_and_changed_body_preserves_unknown_fields(self):
        compressed, cell_data = sample()
        template = MapTemplate(compressed)
        self.assertEqual(template.with_cells(template.cells), compressed)
        updated = template.with_cells(bytes((2, 2, 0, 0)))
        raw = decompress_game_data(updated)
        config = get_bytes(raw, 1)
        map_config = get_bytes(config, 4)
        edited = get_bytes(map_config, 5)
        self.assertEqual(edited[:16], cell_data[:16])
        self.assertEqual(edited[16:], bytes((2, 2, 0, 0)))
        self.assertEqual(get_uint(map_config, 3), zlib.crc32(edited) & 0xffffffff)
        self.assertEqual(get_uint(map_config, 99), 7)
        self.assertEqual(get_uint(config, 98), 8)
        self.assertEqual(get_uint(raw, 97), 1)
        self.assertNotEqual(MapTemplate(updated).metadata()['fingerprint'], template.metadata()['fingerprint'])

    def test_rejects_bad_checksum_cell_length_values_and_oversize(self):
        bad_crc, _ = sample(checksum_delta=1)
        with self.assertRaises(MapTemplateError):
            MapTemplate(bad_crc)
        good, _ = sample()
        template = MapTemplate(good)
        for body in (b'\0', b'\0\0\0\x03'):
            with self.subTest(body=body), self.assertRaises(MapTemplateError):
                template.with_cells(body)
        with self.assertRaises(MapTemplateError):
            MapTemplate(b'x' * (MAX_COMPRESSED + 1))
        with self.assertRaises(MapTemplateError):
            MapTemplate(b'not gzip')


if __name__ == '__main__':
    unittest.main()
