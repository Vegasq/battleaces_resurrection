"""Server-owned lifecycle observations. All storage work runs off the game loop."""
import asyncio
from collections import Counter, OrderedDict
from datetime import datetime, timedelta, timezone
from math import floor
from statistics import median
import time
import uuid

from .client_compatibility import PACKAGE_VERSION
from .monitor_store import Journal, source_ip, date_of
from .profile_io import _await_owned

PHASES = {'match_preparing': 'preparing', 'match_created': 'loading', 'match_started': 'running',
          'match_completed': 'completed', 'match_aborted': 'aborted'}
FINAL = {'completed', 'aborted', 'interrupted', 'disconnected'}
MODES = {1: '1v1', 2: '2v2', 5: '2vAI'}


def stamp(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat(timespec='milliseconds')


def reason(value):
    # Never forward arbitrary exception strings, payloads or client messages.
    text = (value or '').lower()
    for words, label in [(('timeout', 'timed out', 'stalled'), 'timeout'),
                         (('disconnect', 'connection ended'), 'disconnect'),
                         (('stopped', 'shutdown'), 'server stopped'),
                         (('error', 'failed'), 'error'), (('return', 'cancel'), 'cancelled')]:
        if any(word in text for word in words):
            return label
    return 'closed'


def outcomes(row, result):
    players = row['players']
    winner = result.get('winning_alliance') if result.get('complete') else None
    if type(winner) is not int or winner not in {p['team'] for p in players}:
        return
    row.update(winner=winner, reason='surrender' if result.get('army_conceded_flag') else 'victory')
    for player in players:
        player['outcome'] = 'win' if player['team'] == winner else 'loss'
    if (not row.get('rated', False) or row['kind'] == 'Direct' or
            any(p['mmr'] is None for p in players)):
        return
    # Mirror ai_ladder.hpp Roster::after. These are projections, not client save confirmations.
    means = {}
    for team in (0, 1):
        scores = [p['mmr'] for p in players if p['team'] == team]
        if not scores:
            return
        means[team] = (sum(scores) + len(scores)//2) // len(scores)
    for p in players:
        if p['bot']:
            continue
        team = p['team']
        expected = 1 / (1 + 10 ** ((means[1-team] - means[team])/400))
        after = floor(means[team] + 64 * ((team == winner) - expected) + .5)
        delta = max(0, min(2000, after)) - means[team]
        p['projected_mmr'] = max(0, min(2000, p['mmr'] + delta))


def player_directory(records, player, page):
    """Group retained connections by identity, even across nickname changes."""
    grouped = {}
    needle = player.strip().casefold()
    for row in records:
        if row['type'] != 'session':
            continue
        key = row['profile']
        entry = grouped.setdefault(key, dict(profile=key, sessions=0, aliases=set(),
                                            first=row['created'], online=False, latest=row))
        entry['aliases'].add(row['name'])
        entry['sessions'] += 1
        entry['online'] |= row['state'] == 'connected'
        entry['first'] = min(entry['first'], row['created'])
        if row['created'] > entry['latest']['created']:
            entry['latest'] = row
    players = []
    for entry in grouped.values():
        names = entry.pop('aliases')
        if needle and not any(needle in v.casefold() for v in [entry['profile'], *names]):
            continue
        row = entry.pop('latest')
        entry.update(name=row['name'], last=row['at'], session=row['id'],
                     aliases=sorted(names - {row['name']}, key=str.casefold)[:10])
        players.append(entry)
    players.sort(key=lambda p: (p['online'], p['last'], p['profile']), reverse=True)
    pages = max(1, (len(players)+19)//20)
    page = min(page, pages-1)
    return dict(players=players[page*20:page*20+20], players_pages=pages, page=page,
                total=len(players))


def summarize(records, day, player='', mode='', outcome='', page=0):
    sessions, games, concurrent = [], [], []
    needle = player.casefold()
    def selected(p):
        return not needle or needle in (p['name']+' '+(p['profile'] or '')).casefold()
    for row in records:
        if row['created'][:10] > day or (row['state'] in FINAL and row['at'][:10] < day):
            continue
        if row['type'] == 'session':
            if selected(row):
                sessions.append(row)
                concurrent.append((row['created'], 1))
                if row['state'] == 'disconnected':
                    concurrent.append((row['at'], -1))
        elif (not mode or row['mode'] == mode) and any(
                selected(p) and (not outcome or outcome in (row['state'], row['reason'], p.get('outcome')))
                for p in row['players']):
            games.append(row)
    peak = count = 0
    for _, delta in sorted(concurrent, key=lambda pair: (pair[0], -pair[1])):
        count += delta
        peak = max(count, peak)
    ended = [g for g in games if g['at'].startswith(day)]
    completed = [g for g in ended if g['state'] == 'completed']
    aborted = sum(g['state'] in ('interrupted', 'aborted') for g in ended)
    starts = [g for g in games if g['started'] and g['started'].startswith(day)]
    games_pages, sessions_pages = (max(1,(len(items)+19)//20) for items in (games,sessions))
    pages = max(games_pages,sessions_pages)
    page = min(page, pages-1)
    def window(items):
        return sorted(items, key=lambda r:r['at'], reverse=True)[page*20:page*20+20]
    return dict(day=day, page=page, pages=pages, games_pages=games_pages, sessions_pages=sessions_pages,
                sessions=window(sessions), games=window(games),
                peak=peak, unique=len({s['profile'] for s in sessions}),
                starts=len(starts), completed=len(completed), aborted=aborted,
                abort_rate=round(100*aborted/max(1,len(completed)+aborted),1),
                median=median(g['seconds'] for g in completed) if completed else None,
                modes=Counter(g['mode'] for g in starts),
                hours=[sum(int(g['started'][11:13]) == hour for g in starts) for hour in range(24)])


class Monitor:
    def __init__(self, config, clock=time.time):
        self.store = Journal(config)
        self.clock = clock
        self.boot = uuid.uuid4().hex
        self.queue = asyncio.Queue(2048)
        self.sessions, self.matches = {}, {}
        self.finished = OrderedDict()
        self.records = OrderedDict()
        self.last = OrderedDict()
        self.dropped = self.errors = 0
        self.worker = None
        self.ready = False
        self.closing = False
        self.next_scan = 0
        self.day = None
        self.truncated = False

    def emit(self, row, address=None):
        try:
            self.queue.put_nowait((row, address))
        except asyncio.QueueFull:
            self.dropped += 1

    def base(self, kind, key, now):
        return dict(type=kind, id=key, created=now, at=now, server=self.boot,
                    version=PACKAGE_VERSION, build=37822)

    def connect(self, peer):
        if self.closing or peer in self.sessions:
            return
        now = stamp(self.clock())
        row = self.base('session', uuid.uuid4().hex, now)
        previous = self.last.get(peer.profile_id)
        row.update(profile=peer.profile_id, name=peer.name[:64], state='connected',
                   event='reconnect' if previous else 'connect', previous=previous)
        self.sessions[peer] = row
        self.remember(row)
        address = None
        if self.store.ip_hours:
            try:
                address = source_ip(getattr(peer.writer, 'relay_peer', None) or peer.writer.get_extra_info('peername'))
            except (ValueError, OSError, AttributeError):
                self.errors += 1
        self.emit(row, address)

    def remember(self, row):
        self.last[row['profile']] = row['id']
        self.last.move_to_end(row['profile'])
        if len(self.last) > 50000:
            self.last.popitem(last=False)

    def disconnect(self, peer, closing=False):
        row = self.sessions.pop(peer, None)
        if row:
            end = self.clock()
            elapsed = end - datetime.fromisoformat(row['created']).timestamp()
            self.emit(dict(row, at=stamp(end), state='disconnected', event='disconnect',
                           seconds=max(0,round(elapsed,2)), reason='server stopped' if closing
                           else reason(getattr(peer, 'exit_reason', None))))

    def match(self, room, event, fields):
        if self.closing or event not in PHASES or not room.match_id:
            return
        try:
            self.observe(room, event, fields)
        except Exception:
            # Accounting must never interrupt a room transition.
            self.errors += 1

    def observe(self, room, event, fields):
        key = room.match_id
        now = stamp(self.clock())
        old = self.matches.get(key)
        if old is None:
            if key in self.finished or event != 'match_preparing':
                return
            players = []
            for slot in sorted(room.peers.keys() | room.bots.keys()):
                bot, peer = room.bots.get(slot), room.peers.get(slot)
                players.append(dict(slot=slot, team=room.template.alliances[slot], bot=bot is not None,
                    name=(bot or peer).name[:64], profile=None if bot else peer.profile_id,
                    session=self.sessions.get(peer, {}).get('id'),
                    mmr=getattr(bot, 'target', None) if bot else getattr(peer, 'reported_rating', None),
                    difficulty=getattr(getattr(bot, 'choice', None), 'difficulty', None),
                    wait=getattr(room, 'queue_seconds', {}).get(slot)))
            old = self.base('match', key, now)
            old.update(players=players, started=None, mode=MODES[room.mode],
                       rated=getattr(room, 'rated', False),
                       map=getattr(room, 'map_id', 0) or MODES[room.mode],
                       kind='Public' if room.public_match else 'Custom' if room.community_lobby else 'Direct')
        elif list(PHASES.values()).index(old['state']) >= list(PHASES).index(event):
            return
        state = PHASES[event]
        row = dict(old, at=now, state=state, event=event, seconds=round(room.frame*.05,2),
                   reason=None, started=now if state == 'running' else old['started'])
        if state in FINAL:
            row.update(reason='incomplete' if state == 'completed' else reason(fields.get('reason')),
                       players=[dict(p, outcome='unknown') for p in row['players']])
            if state == 'completed':
                outcomes(row, fields.get('result') or {})
            self.matches.pop(key, None)
            self.finished[key] = None
            if len(self.finished) > 10000:
                self.finished.popitem(last=False)
        else:
            self.matches[key] = row
        self.emit(row)

    def cache(self, row):
        key = (row['type'], row['id'])
        self.records[key] = row
        self.records.move_to_end(key)
        if len(self.records) > 50000:
            self.records.popitem(last=False)
            self.truncated = True

    def restore(self):
        now = self.clock()
        self.store.maintain(now)
        self.day = str(date_of(now))
        for row in self.store.history():
            self.cache(row)
            if row['type'] == 'session':
                self.remember(row)
            elif row['state'] in FINAL:
                self.finished[row['id']] = None
                if len(self.finished)>10000:
                    self.finished.popitem(last=False)
        for row in list(self.records.values()):
            if row['state'] in FINAL:
                continue
            session = row['type'] == 'session'
            closed = dict(row, at=stamp(now), reason='server restart',
                          state='disconnected' if session else 'interrupted',
                          event='disconnect' if session else 'interrupted')
            self.store.append(closed)
            self.cache(closed)
        self.ready = True

    def flush(self, batch):
        now = self.clock()
        today = str(date_of(now))
        if not self.ready or now >= self.next_scan or self.day != today:
            if not self.ready:
                self.restore()
            else:
                self.store.maintain(now)
            self.day, self.next_scan = today, now + 30
            for key, row in list(self.records.items()):
                if row['at'][:10] not in self.store.index and row['state'] in FINAL:
                    del self.records[key]
                    if row['type'] == 'session' and self.last.get(row['profile']) == row['id']:
                        self.last.pop(row['profile'], None)
        for row, address in batch:
            try:
                self.store.append(row, address)
                self.cache(row)
            except Exception:
                self.errors += 1
                self.dropped += 1
                self.next_scan = 0

    def report(self, day, player, mode, outcome, page, reveal_session=None, directory=False):
        now = self.clock()
        if reveal_session is not None:
            return dict(ip=self.store.address(reveal_session, now))
        if directory:
            records = self.records.values()
            if self.truncated:
                by_id = {r['id']: r for r in self.store.history() if r['type'] == 'session'}
                by_id.update((r['id'], r) for r in records if r['type'] == 'session')
                records = by_id.values()
            return player_directory(records, player, page)
        day = day or str(date_of(now))
        # A complete cache also covers sessions and matches spanning midnight.
        if day < str(date_of(now) - timedelta(days=self.store.days-1)) or day > self.day:
            records = ()
        elif not self.truncated:
            records = self.records.values()
        else:
            by_id = {}
            for row in self.store.history(day):
                by_id[(row['type'], row['id'])] = row
            for key, row in self.records.items():
                if key in by_id or row['created'][:10] <= day <= row['at'][:10]:
                    by_id[key] = row
            records = by_id.values()
        data = summarize(records, day, player, mode, outcome, page)
        data['games'] = [dict(row) for row in data['games']]
        for i, row in enumerate(data['sessions']):
            data['sessions'][i] = dict(row, network=self.store.masked(row['id'], now))
        data['storage'] = dict(bytes=self.store.size, cap=self.store.cap, free=self.store.free,
            days=self.store.days, ip_hours=self.store.ip_hours, errors=self.errors, dropped=self.dropped,
            pruned=self.store.pruned, healthy=self.ready and self.store.free >= self.store.reserve)
        return data

    async def query(self, *args):
        future = asyncio.get_running_loop().create_future()
        self.queue.put_nowait((future, args))
        return await future

    async def run(self):
        while True:
            try:
                item = await asyncio.wait_for(self.queue.get(), 15)
            except TimeoutError:
                item = ()
            batch = []
            while item and not isinstance(item[0], asyncio.Future):
                batch.append(item)
                if self.queue.empty() or len(batch) == 128:
                    item = ()
                    break
                item = self.queue.get_nowait()
            flushed = False
            try:
                await asyncio.to_thread(self.flush, batch)
                flushed = True
                if item and not item[0].done():
                    data = await asyncio.to_thread(self.report, *item[1])
                    if not item[0].done():
                        item[0].set_result(data)
            except Exception:
                self.errors += 1
                if not flushed:
                    self.dropped += len(batch)
                if item and not item[0].done():
                    item[0].set_result(dict(unavailable=True))
            if item is None:
                return

    async def start(self):
        try:
            await asyncio.to_thread(self.flush, [])
        except Exception:
            self.errors += 1
        self.worker = asyncio.create_task(self.run())

    async def close(self):
        if self.worker:
            self.closing = True
            for peer in list(self.sessions):
                self.disconnect(peer, True)
            if self.worker.done():
                return
            await self.queue.put(None)
            try:
                await _await_owned(self.worker)
            except asyncio.CancelledError:
                await _await_owned(self.worker)
                raise
