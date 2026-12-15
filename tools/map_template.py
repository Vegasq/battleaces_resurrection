"""Bounded, read-only inspection and pass-through editing for exported maps."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import zlib

from server.game_data import decompress_game_data, canonical_gzip
from tools.map_symmetry import differences
from server.protobuf_wire import (WireError, get_bytes, get_repeated_bytes, get_uint,
                                  parse_fields, replace_fields, signed64, field_bytes, field_uint)

MAX_COMPRESSED = 2 * 1024 * 1024
MAX_RAW = 32 * 1024 * 1024
MAX_CELLS = 16 * 1024 * 1024
FIXED_SCALE = 1 << 32

KIND_BY_ENTITY = {3: 'core', 19: 'expansion', 88: 'air', 89: 'ground'}


class MapTemplateError(ValueError):
    """The exported map is not a bounded, self-consistent template."""


def _fields(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except (WireError, UnicodeError, TypeError, ValueError) as error:
        raise MapTemplateError('Invalid GameData protobuf field') from error


def _float_position(message):
    # Proto3 omits zero-valued scalar coordinates.
    x = _fields(get_uint, message, 1)
    z = _fields(get_uint, message, 3)
    return signed64(x) / FIXED_SCALE, signed64(z) / FIXED_SCALE


def _object(action, action_index):
    entity_type = _fields(get_uint, action, 1, required=True)
    owner = _fields(get_uint, action, 2)
    position = _fields(get_bytes, action, 3, required=True)
    x, z = _float_position(position)
    rotation = _fields(get_bytes, action, 4)
    quaternion = [signed64(_fields(get_uint, rotation, k)) / FIXED_SCALE for k in (1, 2, 3, 4)]
    order, workers = None, []
    for setup in _fields(get_repeated_bytes, action, 5):
        expansion_fields = [field for field in _fields(parse_fields, setup) if field.number == 1]
        if len(expansion_fields) > 1:
            raise MapTemplateError('Duplicate expansion setup on map object')
        worker_component = _fields(get_bytes, setup, 3)
        if expansion_fields:
            if expansion_fields[0].wire_type != 2 or order is not None:
                raise MapTemplateError('Malformed expansion setup on map object')
            order = signed64(_fields(get_uint, expansion_fields[0].value, 1))
        if worker_component:
            for hardpoint in _fields(get_repeated_bytes, worker_component, 1):
                point = _fields(get_bytes, hardpoint, 1, required=True)
                wx, wz = _float_position(point)
                workers.append([wx, wz])
    result = dict(kind=KIND_BY_ENTITY.get(entity_type, 'other'), owner=owner,
                  order=order, x=x, z=z, workers=workers,
                  entity_type=entity_type, action_index=action_index, rotation=quaternion)
    return result


class MapTemplate:
    def __init__(self, compressed: bytes):
        if not isinstance(compressed, bytes) or len(compressed) > MAX_COMPRESSED:
            raise MapTemplateError('Compressed map exceeds the size limit')
        try:
            raw = decompress_game_data(compressed)
        except (ValueError, OSError) as error:
            raise MapTemplateError('Invalid compressed GameData') from error
        if len(raw) > MAX_RAW:
            raise MapTemplateError('Expanded map exceeds the size limit')
        self.compressed = compressed
        self.raw = raw
        try:
            self.game_config = get_bytes(raw, 1, required=True)
            self.map_config = get_bytes(self.game_config, 4, required=True)
            self.scene = get_bytes(self.map_config, 1, required=True).decode('utf-8')
            self.name = get_bytes(self.map_config, 2, required=True).decode('utf-8')
            self.checksum = get_uint(self.map_config, 3, required=True)
            cell_data = get_bytes(self.map_config, 5, required=True)
            self.mode = get_uint(self.game_config, 36, 1)
        except (WireError, UnicodeError) as error:
            raise MapTemplateError('Missing or malformed map metadata') from error
        if not self.scene or len(self.scene) > 256 or not self.name or len(self.name) > 256:
            raise MapTemplateError('Invalid map name or scene identity')
        if len(cell_data) < 16:
            raise MapTemplateError('Map cell data is shorter than its header')
        self.header, self.cells = cell_data[:16], cell_data[16:]
        self.width, self.height = struct.unpack_from('<II', self.header)
        count = self.width * self.height
        if not self.width or not self.height or count > MAX_CELLS or count != len(self.cells):
            raise MapTemplateError('Map dimensions do not match cell data')
        if any(value not in (0, 2) for value in self.cells):
            raise MapTemplateError('Map contains an unsupported cell value')
        if (zlib.crc32(cell_data) & 0xFFFFFFFF) != self.checksum:
            raise MapTemplateError('Map cell checksum mismatch')
        self.initial_actions = _fields(get_repeated_bytes, raw, 2)
        self.objects = []
        self.layout_actions = []
        try:
            for index, initial_action in enumerate(self.initial_actions):
                create = get_bytes(initial_action, 2)
                if create:
                    self.objects.append(_object(create, index))
                    self.layout_actions.append(create.hex())
        except WireError as error:
            raise MapTemplateError('Malformed map starting action') from error

    def metadata(self):
        counts = {'0': self.cells.count(0), '2': self.cells.count(2)}
        different_pairs = len(differences(self.cells, self.width, self.height)) // 2
        layout = dict(mode=self.mode, scene=self.scene, name=self.name,
                      width=self.width, height=self.height, header=self.header.hex(),
                      cells=self.cells.hex(), actions=self.layout_actions)
        fingerprint = hashlib.sha256(json.dumps(layout, sort_keys=True, separators=(',', ':'))
                                     .encode('utf-8')).hexdigest()
        return dict(name=self.name, scene=self.scene, mode=self.mode, width=self.width,
                    height=self.height, checksum=self.checksum, histogram=counts,
                    different_pairs=different_pairs, fingerprint=fingerprint,
                    objects=[dict(item) for item in self.objects])

    def with_cells(self, body: bytes) -> bytes:
        if not isinstance(body, bytes) or len(body) != self.width * self.height:
            raise MapTemplateError('Replacement cell body has the wrong length')
        if any(value not in (0, 2) for value in body):
            raise MapTemplateError('Replacement cell body has an unsupported value')
        if body == self.cells:
            return self.compressed
        cell_data = self.header + body
        checksum = zlib.crc32(cell_data) & 0xFFFFFFFF
        new_map = replace_fields(self.map_config, {
            3: (field_uint(3, checksum),),
            5: (field_bytes(5, cell_data),),
        })
        new_config = replace_fields(self.game_config, {4: (field_bytes(4, new_map),)})
        new_raw = replace_fields(self.raw, {1: (field_bytes(1, new_config),)})
        try:
            return canonical_gzip(new_raw)
        except (ValueError, OverflowError) as error:
            raise MapTemplateError('Edited map exceeds the size limit') from error


def read_map(path) -> MapTemplate:
    path = Path(path)
    try:
        if path.stat().st_size > MAX_COMPRESSED:
            raise MapTemplateError('Compressed map exceeds the size limit')
        compressed = path.read_bytes()
    except OSError as error:
        raise MapTemplateError('Cannot read map template') from error
    return MapTemplate(compressed)
