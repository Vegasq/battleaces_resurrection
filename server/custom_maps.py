"""Pinned custom layouts. All game rules and catalogs come from the local 1v1 export."""
import hashlib
from pathlib import Path
import zlib

from .game_data import GameTemplate, decompress_game_data
from .protobuf_wire import field_bytes, field_uint, get_bytes, get_repeated_bytes, replace_fields


# Network IDs and the hashes of authored cells + four relocated start actions.
MAPS = {
    1: ('temple.layout', '0357922862682f4451b6ffdc9bf8f9a941e083b2e494370994ed4a17c1fc22a9'),
    2: ('turtle-rock.layout', 'be88cef8c9703738d5b1cfd814b3b584802271897f95fd52efb773f959f7febd'),
}


def unpack(map_id, layout):
    if len(layout) > 16384 or hashlib.sha256(layout).hexdigest() != MAPS[map_id][1]:
        raise ValueError('Unsupported custom map revision')
    data = decompress_game_data(layout)
    cells = get_bytes(data, 1, required=True)
    return cells, get_repeated_bytes(data, 2)


def assemble(cells, actions, base=b''):
    """Without a local template this produces editor geometry only."""
    config = get_bytes(base, 1)
    grid = replace_fields(get_bytes(config, 4), {
        1: [field_bytes(1, b'1cdc39bf0e977474c91d5f7389bd1fbf')],
        2: [field_bytes(2, b'RGamePlane.unity')],
        3: [field_uint(3, zlib.crc32(cells))],
        5: [field_bytes(5, cells)],
    })
    config = replace_fields(config, {4: [field_bytes(4, grid)]})
    return replace_fields(base, {1: [field_bytes(1, config)], 2: [field_bytes(2, a) for a in actions]})


def load_custom_maps(assets, template, folder=None):
    folder = Path(folder) if folder else Path(__file__).parent
    if not any((folder / name).exists() for name, _ in MAPS.values()):
        return {}
    result = {}
    for map_id, (name, _) in MAPS.items():
        with (folder / name).open('rb') as stream:
            cells, actions = unpack(map_id, stream.read(16385))
        result[map_id] = GameTemplate(assemble(cells, actions, template.raw_game_data),
                                      catalog_path=assets / 'unit-catalog.json',
                                      descriptors_path=assets / 'descriptors')
    return result
