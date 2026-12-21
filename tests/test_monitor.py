import asyncio
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from server import community_protocol as c
from server.monitor import Monitor, stamp
from server.monitor_store import Journal, source_ip
from server.web_dashboard import Dashboard, dashboard_authorization
from tests.test_public_matchmaking import TeamFixture

NOW = 1797897590  # ten seconds before a UTC midnight


def settings(path, **options):
    return NS(**dict(dict(data_directory=Path(path), monitor_mib=1, monitor_days=3,
                          monitor_reserve_mib=1, monitoring=True, monitor_ip_hours=1), **options))


class Peer:
    def __init__(self, profile, ip):
        self.profile_id, self.name = profile, profile.title()
        self.writer = NS(get_extra_info=lambda key: (ip, 1000))
        self.reported_rating = 1000


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.j = Journal(settings(tmp.name))
        self.j.maintain(NOW)
        self.row = dict(event='connect', at=stamp(NOW), id='a'*32)

    def test_daily_rollover_partial_write_recovery_and_expiry(self):
        j = self.j
        j.append(self.row, '192.0.2.3')
        path = next(j.root.glob('*.open'))
        with path.open('ab') as stream:
            stream.write(b'{"broken"')
        path.with_suffix('.tmp').write_bytes(b'partial')
        j.maintain(NOW+20)
        self.assertEqual(list(j.history()), [self.row])
        self.assertTrue(any(path.with_suffix(ext).exists() for ext in ('.gz','.zst')))
        self.assertNotIn(b'192.0.2.3', json.dumps(list(j.history())).encode())
        self.assertEqual(j.masked('a'*32, NOW+20), '192.0.2.0/24')
        j.maintain(NOW+3601)
        self.assertFalse(list(j.addresses.iterdir()))
        self.assertIsNone(j.masked('a'*32, NOW+3601))
        j.maintain(NOW+4*86400)
        self.assertFalse(list(j.history()))

    def test_size_rotation_pressure_and_disk_reserve(self):
        j = self.j
        for i in range(80):
            j.append(dict(self.row, data='z'*12000, n=i))
        self.assertGreater(sum(len(list(j.root.glob('*'+ext))) for ext in ('.gz','.zst')), 1)
        self.assertEqual([r['n'] for r in j.history()],list(range(80)))
        j.free = 0
        with self.assertRaises(OSError):
            j.append(self.row)
        self.assertLessEqual(j.size, j.cap)
        j.free = 10**9
        j.cap = j.size + 1
        j.space(100)
        self.assertGreater(j.pruned, 0)

    def test_failed_archive_preserves_source(self):
        self.j.append(self.row)
        with patch('server.monitor_store.shutil.copyfileobj', side_effect=OSError):
            with self.assertRaises(OSError):
                self.j.maintain(NOW+20)
        self.assertEqual(list(self.j.history()), [self.row])
        self.j.maintain(NOW+20)
        self.assertEqual(list(self.j.history()), [self.row])

    def test_ip_sources(self):
        for ip in ('::1','127.0.0.1','::ffff:127.0.0.1','0.0.0.0'):
            self.assertIsNone(source_ip((ip,123)))
        self.assertEqual(source_ip(('::ffff:192.0.2.3',123)), '192.0.2.3')
        self.assertEqual(source_ip(('2001:db8::2',123)), '2001:db8::2')


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = settings(tmp.name)
        self.m = Monitor(self.cfg, lambda: NOW)
        await self.m.start()
        self.addAsyncCleanup(self.m.close)

    async def test_directory_tracks_renames_across_days_without_merging_names(self):
        m = self.m
        peer = Peer('one','192.0.2.44')
        m.connect(peer)
        m.disconnect(peer)
        m.clock = lambda: NOW+60
        renamed = Peer('one','192.0.2.55')
        renamed.name = 'Two'
        m.connect(renamed)
        m.connect(Peer('two','192.0.2.55'))
        async def directory(search='', page=0):
            return await m.query('', search, '', '', page, None, True)
        self.assertEqual((await directory())['total'], 2)
        entry, = (await directory('One'))['players']
        self.assertEqual((entry['name'], entry['sessions'], entry['aliases']), ('Two',2,['One']))
        self.assertTrue(entry['online'])
        self.assertNotIn('192.0.2', str(entry))
        for i in range(20):
            m.connect(Peer('extra'+str(i),'::1'))
        m.truncated = True
        second = await directory(page=1)
        self.assertEqual((second['total'],len(second['players'])), (22,2))

    async def test_reconnection_and_http_privacy(self):
        m = self.m
        for profile, address in [('ivy','192.0.2.55'),('lee','192.0.2.55'),('ivy','2001:db8::22')]:
            p = Peer(profile,address)
            m.connect(p)
            m.connect(p)
            m.disconnect(p)
            m.disconnect(p)
        data = await m.query('', '', '', '', 0)
        self.assertEqual(data['unique'], 2)
        self.assertEqual(len(data['sessions']), 3)
        self.assertEqual(sum(bool(r['previous']) for r in data['sessions']), 1)
        self.assertEqual({r['network'] for r in data['sessions']},{'192.0.2.0/24','2001:db8::/48'})
        server = NS(monitor=m, rooms={}, closing=False, community=NS(directory_rows=[]))
        web = Dashboard(server, self.cfg.data_directory/'web-matches.json')
        address = await web.start('127.0.0.1', 0)
        self.addAsyncCleanup(web.close)
        async def get(route, *, reveal=False, authenticated=True):
            reader,writer = await asyncio.open_connection(*address[:2])
            headers = f'Authorization: {dashboard_authorization(self.cfg.data_directory)}\r\n' if authenticated else ''
            if reveal:
                headers += 'X-Dashboard-Action: reveal\r\n'
            writer.write(f'GET /api/{route} HTTP/1.1\r\nHost: localhost\r\n{headers}\r\n'.encode())
            await writer.drain()
            raw = await reader.read()
            writer.close()
            await writer.wait_closed()
            return raw
        self.assertIn(b'401 Unauthorized',await get('players', authenticated=False))
        directory = await get('players?player=ivy')
        self.assertNotIn(b'192.0.2', directory)
        self.assertNotIn(b'2001:db8', directory)
        self.assertEqual(json.loads(directory.split(b'\r\n\r\n')[1])['players'][0]['sessions'],2)
        payload = await get('activity?player=ivy')
        self.assertIn(b'200 OK',payload)
        self.assertNotIn(b'192.0.2.55',payload)
        self.assertNotIn(b'2001:db8::22',payload)
        self.assertNotIn(b'lee',payload)
        for row in data['sessions']:
            url = 'session-ip?session=' + row['id']
            self.assertIn(b'401 Unauthorized', await get(url, reveal=True, authenticated=False))
            self.assertIn(b'403 Forbidden', await get(url))
            answer = await get(url, reveal=True)
            self.assertIn(b'Cache-Control: no-store', answer)
            self.assertIn(b'2001:db8::22' if ':' in row['network'] else b'192.0.2.55', answer)
        self.assertIn(b'403 Forbidden', await get('session-ip?session=../', reveal=True))
        m.clock = lambda: NOW + 3601
        self.assertIn(b'"ip": null', await get(url, reveal=True))
        web.local = False
        self.assertIn(b'403 Forbidden', await get(url, reveal=True))
        self.assertIn(b'403 Forbidden',await get('activity'))
        self.assertNotIn(b'192.0.2',await get('status'))

    async def test_restart_duplicate_transitions_and_projected_mmr(self):
        m = self.m
        players = {0:Peer('ivy','::1'), 1:Peer('lee','::1')}
        players[1].reported_rating = 1200
        for p in players.values():
            m.connect(p)
        room = NS(peers=players, bots={}, template=NS(alliances=[0,1]), mode=1,
                  public_match=None, community_lobby='lobby', match_id='duel', frame=1, rated=True)
        for event in ('match_preparing','match_started','match_started','match_completed','match_aborted'):
            m.match(room,event,dict(result=dict(complete=True,winning_alliance=0,army_conceded_flag=2)))
        room.match_id = 'pending'
        m.match(room,'match_preparing',{})
        data = await m.query('', 'ivy','1v1','win',0)
        self.assertEqual(data['starts'],1)
        game = data['games'][0]
        self.assertEqual(game['reason'],'surrender')
        self.assertEqual([p['projected_mmr'] for p in game['players']],[1049,1151])
        self.assertEqual([p['outcome'] for p in game['players']],['win','loss'])
        # Simulate losing the process before disconnect/terminal events.
        m.sessions.clear()
        await m.close()
        recovered = Monitor(self.cfg,lambda:NOW+1)
        await recovered.start()
        self.addAsyncCleanup(recovered.close)
        data = await recovered.query('','','','',0)
        self.assertEqual((data['aborted'],data['completed']),(1,1))
        self.assertTrue(all(s['state']=='disconnected' for s in data['sessions']))

    async def test_midnight_reports_and_recording_independent_from_web(self):
        now = [NOW]
        self.m.clock = lambda:now[0]
        p = Peer('ivy','192.0.2.5')
        self.m.connect(p)
        await self.m.query('', '', '', '', 0)
        now[0] += 20
        data = await self.m.query('', '', '', '', 0)
        self.assertEqual(data['unique'],1)
        self.m.disconnect(p)
        old = await self.m.query(stamp(NOW)[:10], '', '', '', 0)
        self.assertEqual(old['sessions'][0]['seconds'],20)
        self.assertTrue(any(path.suffix in ('.gz','.zst') for path in self.m.store.root.iterdir()))
        server = NS(monitor=None, rooms={}, closing=False, community=NS(directory_rows=[]))
        web = Dashboard(server,self.cfg.data_directory/'web-matches.json')
        web.recording = False
        await web.start('127.0.0.1',0)
        await web.close()
        self.assertFalse(web.path.exists())

    async def test_storage_failure_does_not_block_game(self):
        self.m.store.free = 0
        self.m.connect(Peer('ivy','::1'))
        await asyncio.wait_for(self.m.query('','','','',0), 2)
        self.assertGreater(self.m.errors,0)
        self.assertGreater(self.m.dropped,0)


class MatchTests(TeamFixture):
    async def run_game(self, mode, targets, *, winner=0, ratings=None):
        await self.start_public()
        monitor = self.server.monitor = Monitor(settings(self.folder))
        await monitor.start()
        peers = [await self.online('test_'+str(i), revision=c.TEAM_REVISION) for i in range(len(targets))]
        for peer, target, rating in zip(peers, targets, ratings or targets, strict=True):
            await peer.receive(c.LADDER_OFFER)
            await peer.send(c.LADDER_REPORT, struct.pack('<HH', rating, target))
            await self.queue(peer, mode=mode)
        if len(peers)==1:
            self.advance(30)
        room = await self.accept(peers)
        await self.play_frames(room, peers)
        await room.finish('authored result',result=dict(complete=True,winning_alliance=winner))
        data = await monitor.query('', '', '', '', 0)
        self.assertEqual((data['starts'],data['completed'],data['unique']),(1,1,len(peers)))
        self.assertEqual(data['storage']['errors'],0)
        players = data['games'][0]['players']
        self.assertTrue(all(p['session'] and p['wait'] is not None for p in players if not p['bot']))
        return players

    async def test_mixed_coop(self):
        players = await self.run_game(5,[100,1000])
        self.assertEqual(sorted(p['mmr'] for p in players if p['bot']),[100,1000])
        self.assertTrue(all(p['difficulty'] for p in players if p['bot']))

        self.assertEqual(sorted(p['projected_mmr'] for p in players if not p['bot']),[132,1032])
        self.assertTrue(all('projected_mmr' not in p for p in players if p['bot']))

    async def test_auto_solo_coop(self):
        players = await self.run_game(5, [1050], ratings=[1061])
        self.assertEqual([p['mmr'] for p in players], [1061, 1050, 1000, 1050])
        self.assertEqual(players[0]['projected_mmr'], 1095)

    async def test_auto_duel_win(self):
        players = await self.run_game(1,[1050],ratings=[1061])
        self.assertEqual(players[0]['projected_mmr'],1092)

    async def test_auto_duel_loss(self):
        players = await self.run_game(1,[1050],ratings=[1061],winner=1)
        self.assertEqual(players[0]['projected_mmr'],1028)
        self.assertNotIn('projected_mmr',players[1])

    async def test_solo_ai(self):
        players = await self.run_game(1,[5])
        self.assertEqual(players[1]['mmr'],5)
        self.assertNotIn('projected_mmr',players[0])
        self.assertEqual(players[0]['wait'],30)

    async def test_custom_rematch_and_disconnect(self):
        from tests.test_custom_teams import CustomTeamTests, key
        await self.start_public()
        monitor = self.server.monitor = Monitor(settings(self.folder))
        await monitor.start()
        peers = [await self.online('team_'+str(i), revision=c.TEAM_REVISION) for i in range(4)]
        host = peers[0]
        lobby = self.server.community.lobbies[await self.command(host,c.CREATE,b'\2')]
        await CustomTeamTests.invite(self,host,peers[1:])
        room = await CustomTeamTests.play(self,lobby,peers)
        await room.finish('completed', result=dict(complete=True,winning_alliance=1))
        for peer in peers:
            await self.command(peer,c.RETURN,key(room.match_id))
        second = await CustomTeamTests.play(self,lobby,peers)
        await peers[0].close()
        from tests.test_dedicated_server import wait_until
        await wait_until(lambda:second.state=='closed')
        data = await monitor.query('', '', '', '', 0)
        self.assertEqual((data['starts'],data['completed'],data['aborted']),(2,1,1))
        self.assertEqual({g['kind'] for g in data['games']},{'Custom'})
        self.assertIn('disconnect',{g['reason'] for g in data['games']})

    async def test_human_duel(self):
        players = await self.run_game(1,[1000,1000])
        self.assertEqual([p['projected_mmr'] for p in players],[1032,968])
