"""Reproducible synthetic 24-hour journal benchmark. Run with Python 3.14."""
from compression import zstd
import gzip
from hashlib import sha256
import json
from types import SimpleNamespace as NS

from server.monitor import Monitor
from server.monitor_store import encode, SEGMENT


def samples(games):
    now = [1797811200]
    config = NS(data_directory='.', monitor_mib=128, monitor_reserve_mib=512,
                monitor_ip_hours=0, monitoring=True, monitor_days=30)
    m = Monitor(config, lambda: now[0])
    class Player:
        def __init__(self, i):
            self.profile_id = sha256(str(i%80).encode()).hexdigest()[:32]
            self.name = 'Pilot '+str(i%80)
            self.reported_rating = 100 + i%15*100
    for i in range(games):
        now[0] = 1797811200 + i*86400//games
        mode = [1, 2, 5][i%3]
        slots = {1:[0,1],2:[0,1,2,3],5:[0,2]}[mode]
        humans = {s:Player(i+s) for s in slots}
        for peer in humans.values():
            m.connect(peer)
        bots = {s:NS(name='Computer', target=1000, choice=NS(difficulty='normal'))
                for s in (1,3)} if mode == 5 else {}
        room = NS(match_id=sha256(str(i).encode()).hexdigest()[:32], public_match=True,
                  template=NS(alliances=[0,1,0,1]), peers=humans, bots=bots, frame=0,
                  queue_seconds={s:10 for s in slots}, mode=mode)
        for event in ('match_preparing','match_created','match_started','match_completed'):
            m.match(room, event, dict(result=dict(complete=True,winning_alliance=i%2)))
            now[0] += 1
            room.frame += 2000
        for peer in humans.values():
            m.disconnect(peer)
        while not m.queue.empty():
            yield encode(m.queue.get_nowait()[0])
    assert not m.errors and not m.dropped


def main():
    chunks = [bytearray()]
    for line in samples(1000):
        if len(chunks[-1])+len(line)>SEGMENT:
            chunks.append(bytearray())
        chunks[-1].extend(line)
    result = dict(games=1000, segments=len(chunks), raw=sum(map(len,chunks)))
    for name, codec, level in [('gzip',gzip,6), ('zstd',zstd,9)]:
        compressed = [codec.compress(bytes(chunk),level) for chunk in chunks]
        assert all(codec.decompress(data)==chunk for data,chunk in zip(compressed,chunks))
        result[name] = sum(map(len,compressed))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
