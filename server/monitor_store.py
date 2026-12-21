"""Single-writer monitoring journal. Never put a socket address in a journal row."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil

from . import credentials as private

try:
    from compression import zstd
except ImportError:
    zstd = None


def read_stream(path):
    if path.suffix == '.zst':
        if zstd is None:
            raise ValueError('Use Python 3.14 to read Zstandard monitoring archives')
        return zstd.open(path, 'rb')
    if path.suffix == '.gz':
        return gzip.open(path, 'rb')
    return path.open('rb')


MIB = 1024 * 1024
SEGMENT = 2 * MIB
LINE = 16384
FILE = re.compile(r'(\d{4}-\d\d-\d\d)-(\d{6})\.(open|gz|zst|summary|tmp)')
ADDRESS = re.compile(r'(\d+)-([0-9a-f]{32})\.ip')


def encode(row):
    return (json.dumps(row, separators=(',', ':'), ensure_ascii=True) + '\n').encode('ascii')


def date_of(now):
    return datetime.fromtimestamp(now, timezone.utc).date()


def source_ip(peer):
    if not peer:
        return None
    address = ipaddress.ip_address(peer[0].partition('%')[0])
    address = getattr(address, 'ipv4_mapped', None) or address
    # In particular an SSH reverse forward's local socket isn't the player.
    if address.is_loopback or address.is_unspecified or address.is_multicast:
        return None
    return str(address)


def rows(path):
    with read_stream(path) as stream:
        remaining = SEGMENT
        while raw := stream.readline(LINE + 1):
            remaining -= len(raw)
            if len(raw) > LINE or remaining < 0 or not raw.endswith(b'\n'):
                raise ValueError('Invalid monitoring segment')
            yield json.loads(raw)


class Journal:
    def __init__(self, config):
        self.root = Path(config.data_directory) / 'monitor'
        self.addresses = self.root / 'addresses'
        self.cap = config.monitor_mib * MIB
        self.reserve = config.monitor_reserve_mib * MIB
        self.days = config.monitor_days
        self.ip_hours = config.monitor_ip_hours if config.monitoring else 0
        self.size = self.free = self.pruned = 0
        self.index = {}
        self.masks = {}

    def scan(self, now):
        private._ensure_private_directory(self.root)
        self.masks = {}
        self.size = 0
        if self.addresses.exists() or self.ip_hours:
            private._ensure_private_directory(self.addresses)
            for path in self.addresses.iterdir():
                match = ADDRESS.fullmatch(path.name)
                if not match:
                    continue
                private._assert_private_path(path)
                created = int(match[1])
                if not self.ip_hours or created > now or now >= created + self.ip_hours * 3600:
                    path.unlink()
                else:
                    self.size += path.stat().st_size
                    self.masks[match[2]] = path
        cutoff = str(date_of(now) - timedelta(days=self.days-1))
        self.index = {}
        for path in sorted(self.root.iterdir()):
            match = FILE.fullmatch(path.name)
            if not match:
                continue
            if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError('Unexpected monitoring path')
            if match[1] < cutoff or match[3] == 'tmp':
                path.unlink()
                continue
            if match[3] == 'open':
                archive = next((path.with_suffix(ext) for ext in ('.gz', '.zst')
                                if path.with_suffix(ext).is_file()), None)
                if archive:
                    # Crash after publishing the verified compressed copy.
                    if self.digest(path) != self.digest(archive):
                        raise ValueError('Mismatched monitoring segment')
                    path.unlink()
                    continue
                with path.open('rb+') as stream:
                    length = stream.seek(0, 2)
                    stream.seek(max(0, length-LINE))
                    tail = stream.read(LINE)
                    if tail and not tail.endswith(b'\n'):
                        stream.truncate(length-len(tail)+tail.rfind(b'\n')+1)
            if match[3] != 'summary':
                self.index.setdefault(match[1], []).append(path)
            self.size += path.stat().st_size
        self.free = shutil.disk_usage(self.root).free

    @staticmethod
    def digest(path):
        checksum = hashlib.sha256()
        with read_stream(path) as stream:
            total = 0
            while chunk := stream.read(65536):
                total += len(chunk)
                if total > SEGMENT:
                    raise ValueError('Oversized monitoring segment')
                checksum.update(chunk)
        return checksum.digest()

    def space(self, amount, protect=None):
        while self.size + amount > self.cap:
            oldest = next((f for files in self.index.values() for f in files
                           if f != protect and f.suffix in ('.gz', '.zst')), None)
            if oldest is None:
                raise OSError('Monitoring capacity exhausted')
            for path in (oldest.with_suffix('.summary'), oldest):
                if path.exists():
                    length = path.stat().st_size
                    path.unlink()
                    self.size -= length
            self.index[oldest.name[:10]].remove(oldest)
            self.pruned += 1
        if self.free - amount < self.reserve:
            raise OSError('Monitoring disk reserve reached')

    def rotate(self, path):
        # Worst-case temporary space includes gzip framing and the rollup.
        length = path.stat().st_size
        self.space(length + 16384, path)
        tmp = path.with_suffix('.tmp')
        archive = path.with_suffix('.zst' if zstd else '.gz')
        with path.open('rb') as src, tmp.open('xb') as out:
            compressor = (zstd.open(out, 'wb', level=9) if zstd else
                          gzip.GzipFile(fileobj=out, mode='wb', compresslevel=6, mtime=0))
            with compressor as dest:
                shutil.copyfileobj(src, dest, 65536)
            out.flush()
            os.fsync(out.fileno())
        with (zstd if zstd else gzip).open(tmp, 'rb') as check:
            checksum = hashlib.sha256()
            while chunk := check.read(65536):
                checksum.update(chunk)
        if checksum.digest() != self.digest(path):
            raise ValueError('Monitoring archive verification failed')
        counts = Counter(row['event'] for row in rows(path))
        rollup = encode(dict(bytes=length, compressed=tmp.stat().st_size, events=counts))
        summary = path.with_suffix('.summary')
        summary.unlink(missing_ok=True)
        with summary.open('xb') as out:
            out.write(rollup)
        tmp.replace(archive)
        path.unlink()
        files = self.index[path.name[:10]]
        files[files.index(path)] = archive
        delta = archive.stat().st_size + len(rollup) - length
        self.size += delta
        self.free -= delta

    def maintain(self, now):
        self.scan(now)
        self.space(0)
        today = str(date_of(now))
        for files in list(self.index.values()):
            for path in list(files):
                if path.suffix == '.open' and path.name[:10] != today:
                    self.rotate(path)

    def append(self, row, address=None):
        day = row['at'][:10]
        data = encode(row)
        if len(data) > LINE:
            raise ValueError('Oversized monitoring event')
        files = self.index.setdefault(day, [])
        limit = min(SEGMENT, self.cap // 4)
        if files and files[-1].suffix == '.open' and files[-1].stat().st_size + len(data) > limit:
            self.rotate(files[-1])
        self.space(len(data))
        if not files or files[-1].suffix != '.open':
            number = int(files[-1].stem[-6:])+1 if files else 0
            path = self.root / f'{day}-{number:06}.open'
            path.touch(exist_ok=False)
            files.append(path)
        if files[-1].is_symlink() or files[-1].stat().st_nlink != 1:
            raise ValueError('Unsafe journal path')
        with files[-1].open('ab') as stream:
            stream.write(data)
        self.size += len(data)
        self.free -= len(data)
        if address and self.ip_hours:
            raw = address.encode('ascii')
            self.space(len(raw))
            stamp = int(datetime.fromisoformat(row['at']).timestamp())
            path = self.addresses / f"{stamp}-{row['id']}.ip"
            private._write_file(path, raw)
            self.masks[row['id']] = path
            self.size += len(raw)
            self.free -= len(raw)

    def address(self, session, now):
        path = self.masks.get(session)
        if not path or now >= int(path.name.split('-')[0]) + self.ip_hours * 3600:
            return None
        return str(ipaddress.ip_address(private._read_file(path, 64).decode('ascii')))

    def masked(self, session, now):
        raw = self.address(session, now)
        if not raw:
            return None
        address = ipaddress.ip_address(raw)
        return str(ipaddress.ip_network((address, 24 if address.version == 4 else 48), strict=False))

    def history(self, day=None):
        for key, files in self.index.items():
            if day is None or day == key:
                for path in files:
                    yield from rows(path)
