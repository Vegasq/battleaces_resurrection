"""Public parties enter, accept, cancel and return over real community connections."""
from server import community_protocol as c, protocol as p, public_protocol as q
from tests.test_public_matchmaking import TeamFixture, wait_until


class PartyTests(TeamFixture):
    async def queue(self, peer, mode=1, ticket=1, wait_ms=30000):
        party_id = self.server.community.sessions[peer.profile].lobby
        if not party_id:
            return await super().queue(peer, mode, ticket, wait_ms)
        peer.ticket = ticket
        leader_ticket = ticket
        if peer.profile != self.server.community.lobbies[party_id].host:
            request = c.Reader(await peer.receive(q.PARTY_SEARCH))
            self.assertEqual((request.key(), request.number('B')), (party_id, mode))
            leader_ticket = request.number('Q')
            request.end()
        await self.public_command(peer, q.ENTER, mode=mode, deck=peer.deck, wait_ms=wait_ms,
                                  party_id=party_id, leader_ticket=leader_ticket)

    async def pair(self):
        a, b = [await self.online(revision=c.TEAM_REVISION) for _ in range(2)]
        invite = await self.command(a, c.INVITE, p.encode_string(b.profile) + bytes([2]))
        self.assertIsNone(self.server.community.sessions[a.profile].lobby)
        identity = await self.command(b, c.REPLY, p.encode_string(invite) + bytes([1]))
        self.assertEqual(self.server.community.sessions[a.profile].lobby, identity)
        return a, b

    async def test_decline_legacy_guest_and_disband_leave_both_free(self):
        await self.start_public()
        leader, guest = [await self.online(revision=c.TEAM_REVISION) for _ in range(2)]
        legacy = await self.online(revision=1)
        await self.command(leader, c.INVITE, p.encode_string(legacy.profile) + bytes([5]), ok=False)
        invite = await self.command(leader, c.INVITE, p.encode_string(guest.profile) + bytes([5]))
        self.assertEqual(self.server.community.invites[invite].mode, c.PARTY | 5)
        await self.command(guest, c.REPLY, p.encode_string(invite) + bytes([0]))
        self.assertFalse(self.server.community.lobbies)
        a, b = await self.pair()
        identity = self.server.community.sessions[a.profile].lobby
        await self.command(b, c.LEAVE, p.encode_string(identity))
        self.assertFalse(self.server.community.lobbies)
        self.assertIsNone(self.server.community.sessions[a.profile].lobby)

    async def test_two_parties_cross_enter_with_one_match_and_remain_allies_on_return(self):
        await self.start_public(max_rooms=1)
        a, b = await self.pair()
        x, y = await self.pair()
        self.assertEqual(self.server.room_count(), 0)
        peers = [a, x, y, b]
        for peer in peers:
            await self.queue(peer, mode=2)
        room = await self.accept(peers)
        self.assertEqual({frozenset((a.slot, b.slot)), frozenset((x.slot, y.slot))},
                         {frozenset((0, 2)), frozenset((1, 3))})
        self.assertEqual(len(self.workers), 1)
        await self.play_frames(room, peers)
        await room.finish('authored result', result={'complete': True})
        for peer in peers:
            await self.public_command(peer, q.RETURN, match=room.public_match)
        self.assertFalse(self.public.entries)
        await self.queue(a, mode=5, ticket=2)
        await self.queue(b, mode=5, ticket=3)
        coop = await self.accept([a, b])
        self.assertEqual((a.slot, b.slot), (0, 2))
        await self.play_frames(coop, [a, b])

    async def test_one_open_seat_never_splits_party_and_bots_fill_opposing_team(self):
        await self.start_public()
        singles = [await self.online() for _ in range(3)]
        a, b = await self.pair()
        for peer in singles:
            await self.queue(peer, mode=2)
        self.advance(1)
        for peer in (a, b):
            await self.queue(peer, mode=2)
        self.assertFalse(self.public.offers)
        self.advance(29)
        self.assertEqual(len(self.offer(singles[0]).entries), 3)
        self.assertIsNone(self.public.entries[a.profile].offer)
        self.advance(1)
        room = await self.accept([a, b])
        self.assertEqual({a.slot, b.slot}, {0, 2})
        self.assertEqual(set(room.bots), {1, 3})

    async def test_cancel_timeout_and_disconnect_are_atomic(self):
        await self.start_public()
        a, b = await self.pair()
        await self.queue(a, mode=2)
        await self.queue(b, mode=2)
        await self.public_command(b, q.CANCEL)
        self.assertFalse(self.public.entries)
        for peer in (a, b):
            await self.queue(peer, mode=5, ticket=2)
        await self.public_command(b, q.READY, match=self.offer(b).id)
        self.advance(11)
        self.assertFalse(self.public.entries)
        for peer in (a, b):
            await self.queue(peer, mode=5, ticket=3)
        await b.close()
        await wait_until(lambda: not self.public.entries)
        self.assertFalse(self.workers)

    async def test_missing_partner_never_falls_back_to_solo(self):
        await self.start_public()
        a, b = await self.pair()
        await self.queue(a, mode=2)
        identity = self.server.community.sessions[a.profile].lobby
        await self.public_command(b, q.ENTER, ticket=1, mode=5, deck=b.deck, wait_ms=30000,
                                  party_id=identity, leader_ticket=1, ok=False)
        self.advance(31)
        self.assertFalse(self.public.entries)
        await self.queue(a, mode=2, ticket=2)
        await self.public_command(b, q.ENTER, ticket=2, mode=2, deck=b.deck, wait_ms=30000,
                                  party_id=identity, leader_ticket=1, ok=False)
        await b.close()
        await wait_until(lambda: not self.public.entries)
        self.assertFalse(self.public.offers)
        self.assertFalse(self.workers)


    async def test_cancel_pair_does_not_retire_unrelated_solos(self):
        await self.start_public()
        a, b = await self.pair()
        x, y = [await self.online() for _ in range(2)]
        for peer in (x, a, b, y):
            await self.queue(peer, mode=2)
        first = self.offer(a)
        await self.public_command(x, q.READY, match=first.id)
        await self.public_command(b, q.CANCEL)
        self.assertEqual(set(self.public.entries), {x.profile, y.profile})
        self.assertFalse(self.public.offers)
        self.assertFalse(self.workers)
        self.advance(30)
        self.assertNotEqual(first.id, self.offer(x).id)
        room = await self.accept([x, y])
        self.assertEqual({x.slot, y.slot}, {0, 1})
        await self.play_frames(room, [x, y])

    async def test_complete_loadout_preserves_party_and_rejects_truncated_suffix(self):
        from server import loadout_protocol as loadout
        selection = loadout.Selection('1' * 64, tuple((i + 1, 0) for i in range(17)))
        packet = q.command(loadout.ENTER_LOADOUT, 17, 11, mode=2, deck=list(range(1, 9)),
                           cosmetics=selection, party_id='ad' * 16, leader_ticket=10)
        decoded = q.decode_command(loadout.ENTER_LOADOUT, packet)
        self.assertEqual(decoded['party_id'], 'ad' * 16)
        self.assertEqual(decoded['leader_ticket'], 10)
        self.assertEqual(decoded['cosmetics'], selection)
        for count in range(1, 24):
            with self.assertRaises(p.ProtocolError):
                q.decode_command(loadout.ENTER_LOADOUT, packet[:-count])
        with self.assertRaises(p.ProtocolError):
            q.decode_command(loadout.ENTER_LOADOUT, packet + bytes(1))

    async def test_departed_party_never_enters_as_solo_even_if_both_leave_before_enter(self):
        await self.start_public()
        a, b = await self.pair()
        group = self.server.community.sessions[a.profile].lobby
        await self.command(b, c.LEAVE, p.encode_string(group))
        await self.public_command(a, q.ENTER, ticket=1, mode=2, deck=a.deck, wait_ms=0,
                                  party_id=group, leader_ticket=1, ok=False)
        self.assertFalse(self.public.entries)
        self.assertFalse(self.public.offers)
