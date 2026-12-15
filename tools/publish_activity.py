"""Publish one aggregate snapshot from the relay's local game listener."""
import json
from pathlib import Path
import re
import secrets
import socket
import ssl
import struct
import sys
import time


def query(stream):
    challenge = b'BAR\x02' + secrets.token_bytes(8)
    stream.write(struct.pack('<IB', 13, 78) + challenge)
    stream.flush()
    size, = struct.unpack('<I', stream.read(4))
    if not 22 <= size <= 85:
        raise ValueError('Invalid status length')
    body = stream.read(size)
    if (len(body) != size or body[:13] != b'\x4f' + challenge
            or not re.fullmatch(rb'[A-Za-z0-9][A-Za-z0-9.+-]{0,63}', body[21:])):
        raise ValueError('Invalid status response')
    players, matches = struct.unpack_from('<II', body, 13)
    return dict(players=players, matches=matches, updated=int(time.time()))


def snapshot():
    # The relay forwards this loopback socket to the self-signed game server.
    # Only an anonymous status request can cross this connection.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with socket.create_connection(('127.0.0.1', 47623), timeout=5) as connection:
        with context.wrap_socket(connection) as tls, tls.makefile('rwb') as stream:
            return query(stream)


def publish(folder):
    target = folder / 'activity.json'
    try:
        data = snapshot()
    except (OSError, ValueError, struct.error):
        data = {}
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps(data, separators=(',', ':')) + '\n', encoding='ascii')
    temp.replace(target)


if __name__ == '__main__':
    publish(Path(sys.argv[1]))
