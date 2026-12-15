"""Extract the legacy grid headers and placement models used by local practice files."""
from pathlib import Path
import sys
import struct


def placement_models(actions):
    """Make the four quarter-turn variants of each trusted start available to Try Deck."""
    from server.protobuf_wire import get_bytes, get_uint, get_repeated_bytes, signed64
    from tools.map_turtle import Placement, relocate

    def position(message):
        return tuple(signed64(get_uint(message, i)) for i in (1, 2, 3))

    def small(data):
        return bytes([len(data)]) + data

    result = bytearray()
    for index, action in enumerate(actions):
        source = get_bytes(action, 2, required=True)
        x, _, z = position(get_bytes(source, 3, required=True))
        setups = get_repeated_bytes(source, 5)
        extra, = (s for s in setups if get_bytes(s, 2))
        result.extend(struct.pack('<qq', x, z) + small(extra))
        for turn in range(4):
            relative = relocate(action, Placement('', 0, 0, 90*turn), index % 2)
            base = get_bytes(relative, 2, required=True)
            workers, = (get_bytes(s, 3) for s in get_repeated_bytes(base, 5) if get_bytes(s, 3))
            slots = get_repeated_bytes(workers, 1)
            if len(slots) != (32 if index < 2 else 16):
                raise ValueError('Unexpected worker count')
            for item, field in [(base, 3)] + [(slot, 1) for slot in slots]:
                xyz = position(get_bytes(item, field, required=True))
                result.extend(struct.pack('<qqq', *xyz) + small(get_bytes(item, field+1)))
    return result


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from math import floor
    from tools.map_turtle import starting_objects
    from server.custom_maps import MAPS, unpack
    from server.protobuf_wire import field_bytes

    for map_id, (name, _) in MAPS.items():
        path = Path(f'map-{map_id}.bin')
        data = path.read_bytes()
        cells, actions = unpack(map_id, (Path(sys.argv[1]) / name).read_bytes())
        if len(actions) != 4 or data[4:4+len(cells)] != cells:
            raise ValueError("Practice starts and terrain must match")
        required = [floor(224 + 2*z)*448 + floor(224 + 2*x)
                    for obj in starting_objects(actions)
                    for x, z in [(obj['x'], obj['z']), *obj['workers']]]
        path.with_suffix('.sites').write_bytes(placement_models(actions))
        path.with_suffix('.points').write_bytes(struct.pack(f'<{len(required)}I', *required))
        path.with_suffix('.starts').write_bytes(b''.join(field_bytes(2, a) for a in actions))
        # Both formats supply all cells, minimap pixels and scenery at runtime.
        poses = 4 + len(cells)
        path.with_suffix('.header').write_bytes(cells[:16] + data[poses:poses+48])
