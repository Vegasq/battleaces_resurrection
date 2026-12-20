"""Loopback Custom team sessions with the synthetic four-army worker."""
import asyncio
import struct

from tests.test_dedicated_server import wait_until

from server import community_protocol as c, protocol as p
from tests.test_public_matchmaking import TeamFixture

key = p.encode_string


def edit(lobby):
    return key(lobby.id) + struct.pack('<Q', lobby.revision)


class CustomTeamTests(TeamFixture):
    async def players(self, count):
        await self.start_public()
        return [await self.online('team_' + str(i), revision=c.TEAM_REVISION) for i in range(count)]

    async def invite(self, host, guests):
        invitations = [await self.command(host, c.INVITE, key(guest.profile)) for guest in guests]
        for guest, invite in zip(guests, invitations):
            await self.command(guest, c.REPLY, key(invite) + b'\1')

    async def play(self, lobby, peers):
        await self.command(peers[0], c.START, edit(lobby))
        ready = key(lobby.id) + struct.pack('<IB', lobby.epoch, 1)
        for guest in peers[1:]:
            self.assertIsNone(lobby.room)
            await self.command(guest, c.READY, ready)
        for peer in peers:
            welcome = await peer.receive(c.TEAM_WELCOME)
            self.assertEqual(len(welcome), 35)
            self.assertEqual(welcome[:2], bytes((lobby.mode, lobby.seats[peer.profile])))
            peer.slot = welcome[1]
            self.assertEqual(p.decode_deck(welcome[3:]), peer.deck)
            self.assertEqual(await peer.receive(p.MATCH_INFO), lobby.room.match_id.encode())
            peer.bootstrap = await peer.receive(p.BOOTSTRAP)
        self.assertEqual(len({peer.bootstrap for peer in peers}), 1)
        await self.play_frames(lobby.room, peers)
        self.assertEqual(lobby.phase, c.RUNNING)
        return lobby.room

    async def test_four_humans_swap_ready_frames_return_and_rematch(self):
        peers = await self.players(4)
        host = peers[0]
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\1')]
        await self.command(host, c.SET_MODE, edit(lobby) + b'\2')
        await self.invite(host, peers[1:])
        self.assertEqual(list(lobby.seats.values()), [0, 2, 1, 3])
        swap = edit(lobby) + key(peers[1].profile) + b'\1'
        await self.command(peers[2], c.SET_SEAT, swap, ok=False)
        await self.command(host, c.SET_SEAT, swap)
        await self.command(host, c.SET_SEAT, swap, ok=False)
        self.assertEqual(list(lobby.seats.values()), [0, 1, 2, 3])
        await self.command(host, c.SET_MODE, edit(lobby) + b'\5', ok=False)
        room = await self.play(lobby, peers)
        await room.finish('test complete', result={})
        for peer in peers:
            await self.command(peer, c.RETURN, key(room.match_id))
        self.assertEqual(lobby.phase, c.OPEN)
        second = await self.play(lobby, peers)
        self.assertNotEqual(second.match_id, room.match_id)

    async def test_host_leaves_during_readiness_then_rejoins_as_guest(self):
        host, successor, third, last = await self.players(4)
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\2')]
        await self.invite(host, [successor, third, last])
        await self.command(host, c.START, edit(lobby))
        stale = key(lobby.id) + struct.pack('<IB', lobby.epoch, 1)
        await self.command(third, c.READY, stale)
        await self.command(host, c.LEAVE, key(lobby.id))
        self.assertEqual((lobby.host, lobby.phase), (successor.profile, c.OPEN))
        self.assertFalse(lobby.ready)
        self.assertIsNone(lobby.room)
        await self.invite(successor, [host])
        self.assertEqual(lobby.seats[host.profile], 0)
        await self.command(host, c.START, edit(lobby), ok=False)
        await self.command(successor, c.START, edit(lobby))
        await self.command(third, c.READY, stale, ok=False)
        self.assertEqual(lobby.ready, {successor.profile})
        await self.command(last, c.READY, key(lobby.id) + struct.pack('<IB', lobby.epoch, 0))
        self.assertEqual(lobby.phase, c.OPEN)
        self.assertFalse(lobby.ready)
        await self.play(lobby, [successor, host, third, last])

    async def test_legacy_1v1_guest_blocks_team_change_until_departure(self):
        host, teammate = await self.players(2)
        old = await self.online('legacy', revision=c.LADDER_REVISION)
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\1')]
        await self.invite(host, [old])
        revision = lobby.revision
        for mode in (2, 5):
            await self.command(host, c.SET_MODE, edit(lobby) + bytes([mode]), ok=False)
            self.assertEqual((lobby.mode, lobby.revision), (1, revision))
            self.assertEqual(lobby.assignments(), {0: host.profile, 1: old.profile})
        await self.command(old, c.LEAVE, key(lobby.id))
        await self.command(host, c.SET_MODE, edit(lobby) + b'\5')
        await self.invite(host, [teammate])
        await self.play(lobby, [host, teammate])

    async def test_coop_seats_are_allies_and_bots_frozen(self):
        peers = await self.players(2)
        host, guest = peers
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\5')]
        await self.invite(host, [guest])
        for slot, level in [(0, 18), (1, 255), (3, 16)]:
            await self.command(host, c.SET_BOT, edit(lobby) + bytes((slot, level)), ok=False)
        await self.command(guest, c.SET_BOT, edit(lobby) + bytes((1, 19)), ok=False)
        for slot, level in [(1, 17), (3, 19)]:
            await self.command(host, c.SET_BOT, edit(lobby) + bytes((slot, level)))
        room = await self.play(lobby, peers)
        self.assertEqual(set(room.peers), {0, 2})
        self.assertEqual({slot: bot.choice.difficulty for slot, bot in room.bots.items()}, {1: 'easy', 3: 'hard'})
        await self.command(host, c.SET_BOT, edit(lobby) + bytes((1, 18)), ok=False)

    async def test_custom_matched_and_explicit_presets(self):
        peers = await self.players(2)
        for peer, rating in zip(peers, (1000, 100)):
            await peer.receive(c.LADDER_OFFER)
            await peer.send(c.LADDER_REPORT, struct.pack('<HH', rating, rating))
        host, guest = peers
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, bytes([1]))]
        await self.invite(host, [guest])
        for level in range(17, 30):
            await self.command(host, c.SET_MODE, edit(lobby) + bytes([5, level]))
            self.assertEqual(lobby.difficulties, {1: level, 3: level})
        room = await self.play(lobby, peers)
        for slot, target in ((1, 1000), (3, 100)):
            self.assertEqual(room.bots[slot].choice.strength, self.catalog.rated_strength(target))

    async def test_older_clients_and_host_departure(self):
        host, other, replacement = await self.players(3)
        legacy = await self.online('legacy', revision=c.LADDER_REVISION)
        await self.command(legacy, c.CREATE, b'\2', ok=False)
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\2')]
        await self.command(host, c.INVITE, key(legacy.profile), ok=False)
        await self.invite(host, [other])
        await self.command(host, c.START, edit(lobby), ok=False)
        await self.command(host, c.LEAVE, key(lobby.id))
        self.assertEqual(lobby.host, other.profile)
        await self.invite(other, [replacement])
        self.assertEqual(lobby.assignments(), {2: other.profile, 0: replacement.profile})
        await self.command(other, c.SET_MODE, edit(lobby) + b'\1')
        self.assertEqual(lobby.assignments(), {0: other.profile, 1: replacement.profile})


    async def test_coop_startup_timeout_reopens_original_lobby_and_allows_retry(self):
        peers = await self.players(2)
        host, guest = peers
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\5')]
        await self.invite(host, [guest])
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def slow_factory(*args):
            started.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        self.server.ai_factory = slow_factory
        await self.command(host, c.START, edit(lobby))
        await self.command(guest, c.READY, key(lobby.id) + struct.pack('<IB', lobby.epoch, 1))
        await asyncio.wait_for(started.wait(), 3)
        self.server.public_prepare_timeout = .01
        await asyncio.wait_for(cancelled.wait(), 3)
        await wait_until(lambda: lobby.phase == c.OPEN and not self.server.community.launches)
        self.assertFalse(self.server.rooms)
        self.assertIsNone(lobby.room)
        self.assertEqual(lobby.assignments(), {0: host.profile, 2: guest.profile})
        for peer in peers:
            self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
        self.server.ai_factory, self.server.public_prepare_timeout = self.ai_factory, 45
        await self.play(lobby, peers)

    async def test_host_can_select_both_bot_levels_through_mode_dropdown(self):
        host, guest = await self.players(2)
        for peer in (host, guest):
            self.assertEqual(await peer.receive(c.COOP_AVAILABLE), b'')
        lobby = self.server.community.lobbies[await self.command(host, c.CREATE, b'\1')]
        await self.invite(host, [guest])
        old = edit(lobby)
        await self.command(host, c.SET_MODE, old + bytes((5, 30)), ok=False)
        self.assertEqual(lobby.mode, 1)
        await self.command(host, c.SET_MODE, old + bytes((5, 19)))
        self.assertEqual(lobby.difficulties, {1: 19, 3: 19})
        await self.command(host, c.SET_MODE, old + bytes((5, 18)), ok=False)
        await self.command(guest, c.SET_MODE, edit(lobby) + bytes((5, 18)), ok=False)
        await self.command(host, c.SET_MODE, edit(lobby) + bytes((5, 17)))
        self.assertEqual(lobby.difficulties, {1: 17, 3: 17})
        await self.command(host, c.SET_MODE, edit(lobby) + b'\2')
        self.assertEqual(lobby.assignments(), {0: host.profile, 2: guest.profile})
