"""Compress pinned private map resources using the Windows SDK LZMS codec."""
import ctypes as ct
from pathlib import Path
import sys
import struct


def pack(data):
    # Keep CRC, collision, four poses and the minimap lossless. Mesh batches
    # use signed 1/64 m deltas in six byte planes, for the 8 MiB helper limit.
    pos = 4 + 16 + 448**2 + 48 + 448**2 * 4
    packed = bytearray(data[:pos])
    while pos < len(data):
        count = struct.unpack_from('<I', data, pos + 12)[0]
        if not 3 <= count <= 65530 or count % 3:
            raise ValueError('Invalid triangle batch')
        packed.extend(data[pos:pos + 16])
        pos += 16
        vertices = struct.unpack_from(f'<{3*count}f', data, pos)
        pos += count * 12
        for axis in range(3):
            coords = [round(v * 64) for v in vertices[axis::3]]
            deltas = [coords[0]] + [b-a for a, b in zip(coords, coords[1:])]
            if min(coords) < -32768 or max(coords) > 32767:
                raise ValueError('Coordinate outside packed domain')
            raw = struct.pack(f'<{count}H', *(d & 65535 for d in deltas))
            packed.extend(raw[0::2])
            packed.extend(raw[1::2])
    return bytes(packed)


def compress(data):
    api = ct.WinDLL('cabinet', use_last_error=True)
    codec = ct.c_void_p()
    if not api.CreateCompressor(5, None, ct.byref(codec)):  # COMPRESS_ALGORITHM_LZMS
        raise ct.WinError(ct.get_last_error())
    try:
        size = ct.c_size_t()
        output = ct.create_string_buffer(len(data))
        if not api.Compress(codec, data, ct.c_size_t(len(data)), output, ct.c_size_t(len(data)), ct.byref(size)):
            raise ct.WinError(ct.get_last_error())
        return output.raw[:size.value]
    finally:
        api.CloseCompressor(codec)


if __name__ == '__main__':
    for file in sys.argv[1:]:
        path = Path(file)
        path.with_suffix('.lzms').write_bytes(compress(pack(path.read_bytes())))
