"""Real loopback queues and supervised synthetic workers, with an injected clock.

These prove protocol/arbitration, not native AI tactics or graphical team play.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
from types import SimpleNamespace
import unittest
import uuid

from server import protocol as p, public_protocol as q, community_protocol as c
from server.bot_catalog import BotCatalog
from server.game_data import encode_frame, encode_player_input
from server.protobuf_wire import get_bytes, get_repeated_bytes, get_uint
from server.worker_ai import BotRoster
from tests.synthetic import template as synthetic_template
from tests.test_bot_catalog import catalog_fixture
from tests import test_community as community_tests
from tests.test_dedicated_server import DedicatedFixture, wait_until


class TeamFixture(DedicatedFixture):
    online, command = community_tests.CommunityTests.online, community_tests.CommunityTests.command

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.now = 1000.0
        self.templates = {1: self.template, 2: synthetic_template(2), 5: synthetic_template(5)}
        for template in self.templates.values(): template.descriptors_path = self.template.descriptors_path
        data = catalog_fixture()
        data['names'] = ['Fixture Alpha', 'Fixture Beta', 'Fixture Gamma', 'Fixture Delta']
        (self.folder/'bot-catalog.json').write_text(json.dumps(data), encoding='utf-8')
        self.catalog = BotCatalog(self.folder, template=self.template)

    async def start_public(self, **kwargs):
        await self.start(templates=self.templates, bot_catalog=self.catalog,
                         ai_factory=kwargs.pop('ai_factory', self.ai_factory), **kwargs)
        self.public = self.server.community.public
        self.public.clock = lambda: self.now

    async def ai_factory(self, data, bots):
        worker = await self.factory(data)
        roster = BotRoster(data, bots)
        async def inputs(frame): return roster.make_inputs(frame, {})
        worker.bot_inputs = inputs
        worker.accepted_inputs = {}
        original = worker.process_frame
        async def record(actions, dt_ms=None):
            result = await original(actions, dt_ms)
            worker.accepted_inputs[result.frame] = actions
            return result
        worker.process_frame = record
        return worker

    async def public_command(self, peer, kind, ticket=None, *, ok=True, **kwargs):
        body = q.command(kind, peer.request+1, peer.ticket if ticket is None else ticket, **kwargs)
        return await self.command(peer, kind, body[4:], ok=ok)

    async def queue(self, peer, mode=1, ticket=1, wait_ms=30000):
        peer.ticket = ticket
        await self.public_command(peer, q.ENTER, mode=mode, deck=peer.deck, wait_ms=wait_ms)

    def advance(self, seconds):
        self.now += seconds
        self.public.maintain()

    def offer(self, peer):
        return self.public.offers[self.public.entries[peer.profile].offer]

    async def accept(self, peers):
        offer = self.offer(peers[0])
        for peer in peers:
            self.assertIs(self.offer(peer), offer)
            await self.public_command(peer, q.READY, match=offer.id)
        for peer in peers:
            peer.assignment = q.decode_assignment(await peer.receive(q.MATCH))
            peer.slot = peer.assignment['slot']
            self.assertEqual(peer.assignment['generation'], peer.ticket)
            self.assertEqual(peer.assignment['match'], offer.id)
            peer.bootstrap = await peer.receive(p.BOOTSTRAP)
        self.assertEqual(len({peer.bootstrap for peer in peers}), 1)
        return offer.room

    async def play_frames(self, room, peers, count=3):
        prior_legacy_frames = sum(kind == p.FRAME for peer in peers for kind, _ in peer.observed)
        for peer in peers: await peer.send(p.LOADED, hashlib.sha256(peer.bootstrap).digest())
        for peer in peers: await peer.receive(p.START)
        for number in range(count):
            for peer in peers: await peer.send(p.INPUT, struct.pack('<I', number))
            received = [await peer.receive(q.FRAME) for peer in peers]
            self.assertEqual(len(set(received)), 1)
            frame, inputs = q.decode_frame(received[0], len(room.slots))
            self.assertEqual(frame, number)
            self.assertEqual(set(inputs), room.slots)
            for peer in peers:
                self.assertEqual(inputs[peer.slot], encode_player_input(room.match.identities_by_slot[peer.slot]))
            if room.bots:
                self.assertEqual(room.sim.accepted_inputs[number], encode_frame(number, inputs))
        self.assertEqual(sum(kind == p.FRAME for peer in peers for kind, _ in peer.observed),
                         prior_legacy_frames)  # Earlier Custom frames remain valid history.


class PublicQueueTests(TeamFixture):
    async def test_full_1v1_commits_once_after_both_acknowledgements_and_can_queue_again(self):
        await self.start_public()
        peers = [await self.online('full_a'), await self.online('full_b')]
        for peer in peers: await self.queue(peer)
        offer = self.offer(peers[0])
        self.assertEqual(self.workers, [])
        await self.public_command(peers[0], q.READY, match=offer.id)
        self.assertEqual(self.workers, [])
        await self.public_command(peers[0], q.READY, match=offer.id, ok=False)
        await self.public_command(peers[1], q.READY, match=offer.id)
        for peer in peers:
            peer.assignment = q.decode_assignment(await peer.receive(q.MATCH))
            peer.slot = peer.assignment['slot']
            peer.bootstrap = await peer.receive(p.BOOTSTRAP)
        room = offer.room
        self.assertEqual(len(self.workers), 1)
        await self.public_command(peers[0], q.CANCEL, ok=False)
        await self.play_frames(room, peers)
        await room.finish('authored result', result={'complete': True})
        self.assertEqual(self.server.room_count(), 0)


        for peer in peers:
            await self.public_command(peer, q.RETURN, match=offer.id)
            self.assertFalse(self.public.busy(peer.profile))
            await self.queue(peer, ticket=2)
        self.assertNotEqual(self.offer(peers[0]).id, offer.id)
        self.assertEqual(len(self.workers), 1)  # New proposal is not a second worker yet.

    async def test_30_second_boundary_fills_one_authoritative_1v1_with_a_frozen_bot(self):
        await self.start_public()
        peer = await self.online('solo')
        await self.queue(peer)
        self.advance(29.999)
        self.assertIsNone(self.public.entries[peer.profile].offer)
        self.assertFalse(self.workers)
        self.advance(.001)
        offer = self.offer(peer)
        await wait_until(lambda: any(kind == q.STATE and q.decode_state(payload)['phase'] == q.OFFERED
                                    for kind, payload in peer.observed))
        proposed = next(q.decode_state(payload) for kind, payload in reversed(peer.observed)
                        if kind == q.STATE and q.decode_state(payload)['phase'] == q.OFFERED)
        self.assertEqual(proposed['reason'], q.SOLO_AI_OFFER)
        self.assertEqual(proposed['match'], offer.id)
        self.assertEqual(offer.ready, set())
        self.assertIsNone(offer.room)
        self.assertFalse(self.workers)
        room = await self.accept([peer])
        self.assertEqual(set(room.peers), {0})
        self.assertEqual(set(room.bots), {1})
        choice = room.bots[1].choice
        self.assertEqual(get_bytes(room.match.armies_by_slot[1], 3), choice.deck_message)
        self.assertEqual(get_uint(room.match.armies_by_slot[1], 6), choice.portrait)
        self.assertEqual(peer.assignment['human_mask'], 1)
        await self.play_frames(room, [peer])
        # A legacy/server-policy client can still READY this marked offer.
        self.assertEqual(len(self.workers), 1)
        self.assertFalse(any(kind == q.STATE and q.decode_state(payload)['reason'] == q.SOLO_AI_OFFER
                             and q.decode_state(payload)['phase'] != q.OFFERED
                             for kind, payload in peer.observed))

    async def test_solo_offer_metadata_allows_cancel_before_any_worker_for_each_mode(self):
        await self.start_public()
        for mode in (1, 2, 5):
            with self.subTest(mode=mode):
                peer = await self.online(f'solo_metadata_{mode}')
                await self.queue(peer, mode=mode, wait_ms=0)
                offer = self.offer(peer)
                await wait_until(lambda: any(kind == q.STATE and q.decode_state(payload)['phase'] == q.OFFERED
                                            for kind, payload in peer.observed))
                proposed = next(q.decode_state(payload) for kind, payload in reversed(peer.observed)
                                if kind == q.STATE and q.decode_state(payload)['phase'] == q.OFFERED)
                self.assertEqual(proposed['reason'], q.SOLO_AI_OFFER)
                self.assertEqual((proposed['mode'], proposed['match']), (mode, offer.id))
                self.assertEqual(tuple(entry.profile for entry in offer.entries), (peer.profile,))
                self.assertEqual(offer.ready, set())
                self.assertIsNone(offer.room)
                self.assertFalse(self.server.rooms or self.workers or self.server.community.launches)
                self.assertTrue(self.public.busy(peer.profile))
                self.advance(5)  # Metadata is not an automatic cancellation.
                self.assertIs(self.offer(peer), offer)
                await self.public_command(peer, q.CANCEL)
                self.advance(31)
                self.assertFalse(self.public.busy(peer.profile))
                self.assertFalse(self.public.offers or self.server.rooms or self.workers)
                self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
                self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
                self.assertFalse(any(event['event'] in ('worker_started', 'match_preparing', 'match_created')
                                     for event in self.events))
                self.assertFalse(any(kind == q.STATE and q.decode_state(payload)['reason'] == q.SOLO_AI_OFFER
                                     and q.decode_state(payload)['phase'] != q.OFFERED
                                     for kind, payload in peer.observed))

    async def test_multi_human_offers_never_carry_solo_ai_metadata(self):
        await self.start_public()
        for mode, humans in ((1, 2), (2, 2), (2, 4), (5, 2)):
            with self.subTest(mode=mode, humans=humans):
                peers = [await self.online(f'metadata_{mode}_{humans}_{index}') for index in range(humans)]
                for peer in peers:
                    await self.queue(peer, mode=mode)
                if mode == 2 and humans == 2:
                    self.advance(30)
                offer = self.offer(peers[0])
                self.assertEqual(len(offer.entries), humans)
                await wait_until(lambda: all(any(kind == q.STATE and
                    q.decode_state(payload)['phase'] == q.OFFERED and q.decode_state(payload)['match'] == offer.id
                    for kind, payload in peer.observed) for peer in peers))
                for peer in peers:
                    states = [q.decode_state(payload) for kind, payload in peer.observed if kind == q.STATE]
                    offered = [state for state in states if state['phase'] == q.OFFERED and state['match'] == offer.id]
                    self.assertTrue(offered)
                    self.assertTrue(all(state['reason'] == '' for state in offered))
                self.assertFalse(self.workers)
                for peer in peers:
                    await self.public_command(peer, q.CANCEL)
                self.assertFalse(self.public.entries or self.public.offers or self.server.rooms or self.workers)

    async def test_same_sessions_cross_public_modes_after_each_complete_return(self):
        await self.start_public()
        peers = [await self.online('sequence_a'), await self.online('sequence_b')]
        sessions = [self.server.community.sessions[peer.profile] for peer in peers]
        decks = [list(peer.deck) for peer in peers]
        matches = []
        for ticket, mode in enumerate((1, 2, 5, 1), 1):
            with self.subTest(ticket=ticket, mode=mode):
                for peer in peers:
                    await self.queue(peer, mode=mode, ticket=ticket)
                if mode == 2:
                    self.assertFalse(self.public.offers)
                    self.advance(30)  # Injected clock; not another real-time/native wait claim.
                room = await self.accept(peers)
                matches.append(room.match_id)
                expected_seats = (0, 2) if mode == 5 else (0, 1)
                self.assertEqual(tuple(peer.slot for peer in peers), expected_seats)
                for index, peer in enumerate(peers):
                    self.assertIs(self.server.community.sessions[peer.profile], sessions[index])
                    self.assertEqual(list(room.match.decks_by_slot[peer.slot]), decks[index])
                    self.assertEqual(peer.assignment['mode'], mode)
                    self.assertEqual(peer.assignment['generation'], ticket)
                await self.play_frames(room, peers)
                await room.finish('authored sequence result', result={'complete': True})
                for peer in peers:
                    await self.public_command(peer, q.RETURN, match=room.match_id)
                    self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
                    self.assertFalse(self.public.busy(peer.profile))
                await wait_until(lambda: not self.server.rooms and not self.server.worker_cleanup)
                self.assertFalse(self.public.entries)
                self.assertFalse(self.public.offers)
                self.assertFalse(self.server.community.lobbies)
                self.assertEqual(len(self.workers), ticket)
        self.assertEqual(len(set(matches)), 4)
        self.assertEqual(sum(event['event'] == 'community_joined' for event in self.events), 2)
        self.assertEqual(sum(event['event'] == 'match_created' for event in self.events), 4)
        self.assertTrue(all(worker.process.poll() == 0 for worker in self.workers))

    async def test_custom_reconnect_public_custom_preserves_saved_players(self):
        # Server side of T07/T08: real sockets/profile I/O, synthetic workers.
        # The disconnected interval represents local play; it runs no native game.
        # Author two interchangeable basic units, preserving real deck validation.
        for entity in (100, 101):
            self.template.catalog[entity]['deck_slot_flags'] |= 3
        await self.start_public()
        profiles = ('mixed_host', 'mixed_guest')
        names = ('Mixed Host', 'Mixed Guest')
        peers = [await self.online(profile, name, version=c.PORTRAIT_VERSION)
                 for profile, name in zip(profiles, names)]
        decks = [list(self.template.default_decks[index]) for index in range(2)]
        decks[1][0], decks[1][1] = decks[1][1], decks[1][0]
        self.assertNotEqual(decks[0], decks[1])
        for peer, deck in zip(peers, decks):
            await self.command(peer, c.SET_DECK, p.deck_bytes(deck))
            peer.deck = deck
        matches, lobbies = [], []

        def assert_idle():
            self.assertFalse(self.server.rooms)
            self.assertFalse(self.server.community.lobbies)
            self.assertFalse(self.server.community.invites)
            self.assertFalse(self.public.entries)
            self.assertFalse(self.public.offers)
            for peer, deck in zip(peers, decks):
                session = self.server.community.sessions[peer.profile]
                self.assertEqual(session.deck, deck)
                self.assertIsNone(session.lobby)
                self.assertIsNone(session.peer.room)
                self.assertIsNone(session.peer.slot)
                self.assertFalse(session.saving)

        async def custom_cycle():
            lobby = await community_tests.CommunityTests.invite_pair(self, *peers)
            lobbies.append(lobby.id)
            room = await community_tests.CommunityTests.start_pair(self, lobby, peers)
            matches.append(room.match_id)
            for peer, deck in zip(peers, decks):
                self.assertEqual(list(room.match.decks_by_slot[peer.slot]), deck)
            for number in range(3):
                await DedicatedFixture.advance(self, peers, number)
            await room.finish('authored mixed Custom result', result={'complete': True})
            await community_tests.CommunityTests.return_pair(self, lobby, peers, room.match_id)
            # The retained native path leaves guest first, then host.
            for peer in reversed(peers):
                await self.command(peer, c.LEAVE, p.encode_string(lobby.id))
            await wait_until(lambda: not self.server.rooms and not self.server.worker_cleanup)
            assert_idle()

        await custom_cycle()
        old_sessions = [self.server.community.sessions[profile] for profile in profiles]
        await asyncio.gather(*(peer.close() for peer in peers))
        await wait_until(lambda: not self.server.community.sessions and not self.server.peers)
        self.assertEqual(len(self.workers), 1)
        self.assertFalse(self.server.rooms or self.server.community.lobbies or self.public.entries)
        peers = [await self.online(profile, name, version=c.PORTRAIT_VERSION)
                 for profile, name in zip(profiles, names)]
        for index, peer in enumerate(peers):
            session = self.server.community.sessions[peer.profile]
            self.assertIsNot(session, old_sessions[index])
            self.assertEqual(peer.deck, decks[index])
            self.assertEqual(session.peer.name, names[index])
            await self.command(peer, c.REFRESH)
            self.assertTrue(any(kind == c.DIRECTORY_PORTRAITS for kind, _ in peer.observed))
        assert_idle()
        await custom_cycle()
        sessions = [self.server.community.sessions[profile] for profile in profiles]
        for peer in peers:
            await self.queue(peer)
        room = await self.accept(peers)
        matches.append(room.match_id)
        for peer, deck in zip(peers, decks):
            self.assertEqual(list(room.match.decks_by_slot[peer.slot]), deck)
        await self.play_frames(room, peers)
        await room.finish('authored mixed public result', result={'complete': True})
        for peer in peers:
            await self.public_command(peer, q.RETURN, match=room.match_id)
        await wait_until(lambda: not self.server.rooms and not self.server.worker_cleanup)
        assert_idle()
        await custom_cycle()
        for profile, session in zip(profiles, sessions):
            self.assertIs(self.server.community.sessions[profile], session)
        self.assertEqual(len(set(lobbies)), 3)
        self.assertEqual(len(set(matches)), 4)
        self.assertEqual(len(self.workers), 4)
        self.assertTrue(all(worker.process.poll() == 0 for worker in self.workers))
        self.assertEqual(sum(event['event'] == 'community_joined' for event in self.events), 4)
        self.assertEqual(sum(event['event'] == 'match_completed' for event in self.events), 4)
        self.assertFalse(any(event['event'] == 'match_aborted' for event in self.events))

    async def test_partial_2v2_groups_stay_together_in_four_army_frames(self):
        await self.start_public()
        for humans in (1, 2, 3):
            with self.subTest(humans=humans):
                peers = [await self.online(f'team_{humans}_{i}', revision=c.TEAM_REVISION)
                         for i in range(humans)]
                for peer in peers:
                    await peer.receive(c.LADDER_OFFER)
                    await peer.send(c.LADDER_REPORT, struct.pack('<HH', 1061, 1050))
                    await self.queue(peer, mode=2)
                self.advance(30)
                room = await self.accept(peers)
                self.assertEqual(room.rated, humans == 1)
                self.assertEqual(set(room.peers), set(range(humans)))
                self.assertEqual(set(room.bots), set(range(humans, 4)))
                self.assertEqual([get_uint(room.match.armies_by_slot[i], 4) for i in range(4)], [0, 1, 0, 1])
                await self.play_frames(room, peers)
                await room.finish('authored result', result={'complete': True})
                for peer in peers: await self.public_command(peer, q.RETURN, match=room.match_id)

    async def test_four_humans_match_before_timeout_without_bots(self):
        await self.start_public()
        peers = [await self.online(f'four_{i}', revision=c.LADDER_REVISION) for i in range(4)]
        for index, peer in enumerate(peers):
            await peer.receive(c.LADDER_OFFER)
            await peer.send(c.LADDER_REPORT, struct.pack('<H', 800 + index * 100))
        for peer in peers: await self.queue(peer, mode=2)
        self.assertEqual(self.now, 1000)
        room = await self.accept(peers)
        self.assertEqual(set(room.peers), {0, 1, 2, 3})
        self.assertEqual(dict(room.bots), {})
        self.assertTrue(all(peer.assignment['human_mask'] == 15 for peer in peers))
        ratings = {peer.slot: 800 + i * 100 for i, peer in enumerate(peers)}
        snapshot = room.match_id.encode('ascii') + struct.pack('<4H', *(ratings[i] for i in range(4)))
        for peer in peers:
            self.assertEqual([data for kind, data in peer.observed if kind == c.LADDER_ROSTER], [snapshot])
        await self.play_frames(room, peers)

    async def test_auto_bot_duel_rates_but_practice_and_missing_reports_do_not(self):
        await self.start_public()
        peer = await self.online('duel', revision=c.TEAM_REVISION)
        await peer.receive(c.LADDER_OFFER)
        for ticket, target in enumerate((None, 5, 1050), 1):
            if target is not None:
                await peer.send(c.LADDER_REPORT, struct.pack('<HH', 1061, target))
            await self.queue(peer, mode=1, ticket=ticket)
            self.advance(30)
            room = await self.accept([peer])
            packets = [v for k, v in peer.observed if k == c.LADDER_ROSTER]
            expected = room.match_id.encode('ascii') + struct.pack('<HH', 1061, 1050)
            self.assertEqual(packets, [expected] if target == 1050 else [])
            self.assertEqual(room.rated, target == 1050)
            await self.play_frames(room, [peer])
            await room.finish('authored result', result={'complete': True, 'winning_alliance': 1})
            await self.public_command(peer, q.RETURN, match=room.match_id)

    async def test_coop_pairs_each_bot_with_its_own_human_for_each_match(self):
        await self.start_public()
        peers = [await self.online(f'pair_{i}', revision=c.TEAM_REVISION) for i in range(2)]
        for peer in peers:
            await peer.receive(c.LADDER_OFFER)
        for ticket, targets in enumerate(((1000, 100), (100, 1000), (5, 2000)), 1):
            for i, peer in enumerate(peers):
                await peer.send(c.LADDER_REPORT, struct.pack('<HH', 1000 if i == 0 else 100, targets[i]))
                await self.queue(peer, mode=5, ticket=ticket)
            room = await self.accept(peers)
            self.assertEqual(room.rated, ticket == 1)
            for peer, target in zip(peers, targets):
                packets = [v for k, v in peer.observed if k == c.LADDER_ROSTER and v.startswith(room.match_id.encode())]
                expected = room.match_id.encode() + struct.pack('<4H', *[targets[i//2] for i in range(4)])
                self.assertEqual(packets, [expected] if ticket == 1 else [])
                seat = peer.slot ^ 1
                self.assertEqual(room.bots[seat].choice.strength, self.catalog.rated_strength(target))
                self.assertEqual(room.peers[peer.slot].reported_rating, 1000 if peer is peers[0] else 100)
            await self.play_frames(room, peers)
            await room.finish('authored result', result={'complete': True})
            for peer in peers:
                await self.public_command(peer, q.RETURN, match=room.match_id)

    async def test_2vai_uses_human_allies_zero_two_and_original_opponent_pool(self):
        await self.start_public()
        for humans in (1, 2):
            with self.subTest(humans=humans):
                peers = [await self.online(f'coop_{humans}_{i}') for i in range(humans)]
                for peer in peers: await self.queue(peer, mode=5)
                if humans == 1: self.advance(30)
                room = await self.accept(peers)
                self.assertEqual(set(room.peers), {0} if humans == 1 else {0, 2})
                self.assertEqual([room.bots[i].choice.source_mode for i in (1, 3)], [5, 5])
                if humans == 1: self.assertEqual(room.bots[2].choice.source_mode, 2)
                await self.play_frames(room, peers)
                await room.finish('authored result', result={'complete': True})
                for peer in peers: await self.public_command(peer, q.RETURN, match=room.match_id)

    async def test_cancelled_ticket_and_old_offer_cannot_start_a_new_search(self):
        await self.start_public()
        a, b = await self.online('cancel_a'), await self.online('cancel_b')
        await self.queue(a); await self.queue(b)
        old = self.offer(a).id
        await self.public_command(a, q.READY, match=old)
        await self.public_command(b, q.CANCEL)
        self.assertFalse(self.public.busy(b.profile))
        self.assertIsNone(self.public.entries[a.profile].offer)
        await self.queue(b, ticket=2)
        new = self.offer(a).id
        self.assertNotEqual(old, new)
        await self.public_command(a, q.READY, match=old, ok=False)
        await self.public_command(b, q.CANCEL, ticket=1, ok=False)
        self.assertEqual(self.offer(b).id, new)
        self.assertFalse(self.workers)
        await self.public_command(b, q.CANCEL)
        await self.public_command(b, q.ENTER, ticket=2, mode=1, deck=b.deck, ok=False)

    async def test_partial_offer_expiry_preserves_acknowledged_human_deadline(self):
        await self.start_public()
        a, b = await self.online('expiry_a'), await self.online('expiry_b')
        await self.queue(a, mode=2); await self.queue(b, mode=2)
        self.advance(30)
        old = self.offer(a).id
        await self.public_command(a, q.READY, match=old)
        self.advance(10)
        self.assertFalse(self.public.busy(b.profile))
        new = self.offer(a)
        self.assertNotEqual(new.id, old)
        self.assertEqual(new.entries, (self.public.entries[a.profile],))
        self.assertEqual(new.entries[0].deadline, 1030)
        await self.public_command(a, q.READY, match=old, ok=False)
        self.assertFalse(self.workers)
        room = await self.accept([a])
        self.assertEqual(len(room.bots), 3)

    async def test_public_search_blocks_custom_practice_and_deck_changes(self):
        await self.start_public()
        a, b = await self.online('busy_a'), await self.online('busy_b')
        await self.command(b, c.CREATE, b'\x01')
        await self.queue(a)
        for kind, body in ((c.CREATE, b'\x01'), (c.PRACTICE, b'\x01'), (c.SET_DECK, p.deck_bytes(a.deck))):
            await self.command(a, kind, body, ok=False)
        await self.command(b, c.INVITE, p.encode_string(a.profile), ok=False)
        row = next(row for row in self.server.community.directory_rows if row[0] == a.profile)
        self.assertEqual(row[2:], (c.UNAVAILABLE, False))
        await self.public_command(a, q.CANCEL)
        self.assertEqual(len(self.server.community.lobbies), 1)
        self.assertFalse(self.workers)

    async def test_ready_at_expiry_retires_all_missing_players_before_maintenance(self):
        await self.start_public()
        peers = [await self.online('late_' + str(i)) for i in range(3)]
        for peer in peers: await self.queue(peer, mode=2)
        self.advance(30)
        old = self.offer(peers[0])
        await self.public_command(peers[0], q.READY, match=old.id)
        # Do not call maintain: the packet handler must enforce this boundary.
        self.now += 10
        await self.public_command(peers[1], q.READY, match=old.id, ok=False)
        self.assertEqual(set(self.public.entries), {peers[0].profile})
        self.assertNotIn(old.id, self.public.offers)
        self.assertFalse(self.workers)

    async def test_public_proposal_reserves_capacity_and_cancel_releases_it(self):
        await self.start_public(max_rooms=1)
        a, b, host = [await self.online('capacity_' + str(i)) for i in range(3)]
        await self.queue(a); await self.queue(b)
        self.assertEqual(self.server.room_count(), 1)
        self.assertFalse(self.workers)
        await self.command(host, c.CREATE, b'\x01', ok=False)
        await self.public_command(b, q.CANCEL)
        self.assertEqual(self.server.room_count(), 0)
        await self.command(host, c.CREATE, b'\x01')
        self.advance(30)
        self.assertFalse(self.public.busy(a.profile))
        self.assertEqual(self.server.room_count(), 1)
        self.assertFalse(self.workers)

    async def test_worker_cannot_replace_human_input_with_bot_input(self):
        async def corrupt(data, bots):
            worker = await self.ai_factory(data, bots)
            original = worker.bot_inputs
            async def inputs(frame): return (await original(frame)) | {0: b'forged human input'}
            worker.bot_inputs = inputs
            return worker
        await self.start_public(ai_factory=corrupt)
        peer = await self.online('corrupt_bot_roster')
        await self.queue(peer, wait_ms=0)
        room = await self.accept([peer])
        await peer.send(p.LOADED, hashlib.sha256(peer.bootstrap).digest())
        await peer.receive(p.START)
        await peer.send(p.INPUT, struct.pack('<I', 0))
        await wait_until(lambda: room.state == 'closed')
        self.assertFalse(self.workers[0].accepted_inputs)
        self.assertFalse(any(kind == q.FRAME for kind, _ in peer.observed))
        await self.public_command(peer, q.RETURN, match=room.match_id)
        self.assertFalse(self.public.busy(peer.profile))

    async def test_journal_setup_failure_before_assignment_retires_prepared_worker(self):
        await self.start_public(data_dir=self.folder/'blocked-evidence')
        self.server.data_dir.mkdir()
        (self.server.data_dir/'matches').write_text('authored path collision')
        peer = await self.online('journal_failure')
        await self.queue(peer, wait_ms=0)
        offer = self.offer(peer)
        await self.public_command(peer, q.READY, match=offer.id)
        await wait_until(lambda: bool(self.workers) and self.workers[0].closed)
        self.assertFalse(self.public.busy(peer.profile))
        self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
        self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
        self.assertEqual(self.server.room_count(), 0)

    async def test_partial_assignment_failure_keeps_abort_identity_until_each_return(self):
        await self.start_public()
        a, b = await self.online('send_a'), await self.online('send_b')
        await self.queue(a); await self.queue(b)
        offer = self.offer(a)
        server_peer = self.server.community.sessions[b.profile].peer
        original_send = server_peer.send
        def failed_assignment(kind, payload=b''):
            if kind == q.MATCH: raise RuntimeError('authored assignment delivery failure')
            return original_send(kind, payload)
        server_peer.send = failed_assignment
        for peer in (a, b): await self.public_command(peer, q.READY, match=offer.id)
        assignment = q.decode_assignment(await a.receive(q.MATCH))
        self.assertEqual(assignment['match'], offer.id)
        await wait_until(lambda: offer.phase == q.RESULTS)
        self.assertEqual(self.server.room_count(), 0)
        for peer in (a, b):
            self.assertTrue(self.public.busy(peer.profile))
            self.assertFalse(any(kind == p.BOOTSTRAP for kind, _ in peer.observed))
            await self.public_command(peer, q.RETURN, match=offer.id)
            self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
        self.assertFalse(self.public.offers)

    async def test_worker_setup_failure_retires_every_ticket_without_bootstrap(self):
        async def failed(data, bots): raise RuntimeError('authored worker failure')
        await self.start_public(ai_factory=failed)
        peer = await self.online('failure')
        await self.queue(peer, wait_ms=0)
        offer = self.offer(peer)
        await self.public_command(peer, q.READY, match=offer.id)
        await wait_until(lambda: not self.public.busy(peer.profile))
        self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
        self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
        self.assertEqual(self.server.room_count(), 0)
        await self.queue(peer, ticket=2)

    async def test_team_disconnect_preserves_survivor_session_and_allows_fresh_match(self):
        await self.start_public()
        for running in (False, True):
            with self.subTest(running=running):
                victim = await self.online(f'drop_{running}')
                survivor = await self.online(f'stay_{running}')
                for peer in (victim, survivor):
                    await self.queue(peer, mode=5)
                room = await self.accept([victim, survivor])
                original_session = self.server.community.sessions[survivor.profile]
                worker = room.sim
                if running:
                    await self.play_frames(room, [victim, survivor], count=1)
                self.assertEqual(room.state, 'running' if running else 'loading')
                await victim.close()
                await wait_until(lambda: victim.profile not in self.server.community.sessions)
                notice = c.Reader(await survivor.receive(c.ABORTED))
                self.assertEqual(notice.text(), room.match_id)
                self.assertEqual(notice.text(), 'public player disconnected')
                notice.end()
                self.assertEqual(room.state, 'closed')
                self.assertTrue(worker.closed)
                self.assertIsNotNone(worker.process.poll())
                self.assertEqual(self.server.room_count(), 0)
                self.assertFalse(self.public.busy(victim.profile))
                self.assertTrue(self.public.busy(survivor.profile))
                self.assertIs(self.server.community.sessions[survivor.profile], original_session)
                self.assertFalse(original_session.peer.closed)
                await self.public_command(survivor, q.RETURN, match=room.match_id)
                self.assertIsNone(original_session.peer.room)
                self.assertIsNone(original_session.peer.slot)
                self.assertFalse(self.public.entries)
                self.assertFalse(self.public.offers)
                self.assertEqual(sum(row['event'] == 'match_aborted' and row['match'] == room.match_id
                                     for row in self.events), 1)

                replacement = await self.online(f'new_{running}')
                await self.queue(survivor, mode=5, ticket=2)
                await self.queue(replacement, mode=5)
                fresh = await self.accept([survivor, replacement])
                self.assertNotEqual(fresh.match_id, room.match_id)
                self.assertIsNot(fresh.sim, worker)
                self.assertIs(self.server.community.sessions[survivor.profile], original_session)
                await self.play_frames(fresh, [survivor, replacement], count=1)
                await fresh.finish('authored replacement result', result={'complete': True})
                for peer in (survivor, replacement):
                    await self.public_command(peer, q.RETURN, match=fresh.match_id)
                self.assertFalse(self.public.entries)
                self.assertFalse(self.public.offers)

    async def test_stalled_team_start_retires_both_tickets_and_allows_same_connection_retry(self):
        cancelled = asyncio.Event()
        async def stalled(data, bots):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        await self.start_public(ai_factory=stalled)
        peers = [await self.online('retry_a'), await self.online('retry_b')]
        for ticket, mode in enumerate((5, 2), 1):
            self.server.ai_factory = stalled
            self.server.public_prepare_timeout = .15
            cancelled.clear()
            for peer in peers:
                await self.queue(peer, mode=mode, ticket=ticket)
            if mode == 2: self.advance(30)
            offer = self.offer(peers[0])
            for peer in peers:
                await self.public_command(peer, q.READY, match=offer.id)
            await asyncio.wait_for(cancelled.wait(), 2)
            await wait_until(lambda: not self.server.community.launches)
            self.assertFalse(self.server.rooms or self.public.entries or self.public.offers)
            for peer in peers:
                while True:
                    state = q.decode_state(await peer.receive(q.STATE))
                    if state['phase'] == q.RETIRED:
                        break
                self.assertEqual(state['match'], offer.id)
                self.assertEqual(state['reason'], 'Server simulation startup timed out. Please retry.')
                self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
                self.assertIsNone(self.server.community.sessions[peer.profile].peer.room)
            failure = next(e for e in self.events if e['event'] == 'match_preparation_timeout'
                           and e['match'] == offer.id)
            self.assertEqual((failure['mode'], failure['bots'], failure['stage']), (mode, 2, 'worker_create'))
            self.assertGreaterEqual(failure['elapsed_ms'], 150)
        self.server.ai_factory = self.ai_factory
        self.server.public_prepare_timeout = 30
        for peer in peers:
            await self.queue(peer, mode=5, ticket=3)
        room = await self.accept(peers)
        await self.play_frames(room, peers)
        self.assertEqual(len(self.workers), 1)

    async def test_timeout_during_initial_state_reaps_created_worker_before_assignment(self):
        entered = asyncio.Event()

        async def stalled(data, bots):
            worker = await self.ai_factory(data, bots)

            async def wait_for_state(*args, **kwargs):
                entered.set()
                await asyncio.Event().wait()

            worker.state = wait_for_state
            return worker

        await self.start_public(ai_factory=stalled)
        peer = await self.online('slow_state')
        await self.queue(peer, mode=5, wait_ms=0)
        offer = self.offer(peer)
        await self.public_command(peer, q.READY, match=offer.id)
        await asyncio.wait_for(entered.wait(), 3)
        self.server.public_prepare_timeout = .01
        await wait_until(lambda: not self.server.community.launches and not self.server.worker_cleanup)
        self.assertEqual(self.workers[0].process.poll(), 0)
        self.assertFalse(self.server.rooms or self.public.entries or self.public.offers)
        self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
        failure = next(e for e in self.events if e['event'] == 'match_preparation_timeout')
        self.assertEqual(failure['stage'], 'initial_state')

    async def test_disconnect_cancels_pending_team_worker_without_waiting_for_factory_timeout(self):
        started, cancelled = asyncio.Event(), asyncio.Event()
        async def stalled(data, bots):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        await self.start_public(ai_factory=stalled)
        peers = [await self.online('depart_a'), await self.online('depart_b')]
        for peer in peers:
            await self.queue(peer, mode=5)
        offer = self.offer(peers[0])
        for peer in peers:
            await self.public_command(peer, q.READY, match=offer.id)
        await asyncio.wait_for(started.wait(), 2)
        await peers[0].close()
        await asyncio.wait_for(cancelled.wait(), 2)
        await wait_until(lambda: not self.server.community.launches)
        self.assertFalse(self.server.rooms or self.public.entries or self.public.offers)
        await self.queue(peers[1], mode=5, ticket=2)


    async def test_disconnect_during_worker_creation_reaps_late_worker_and_never_publishes_start(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def delayed(data, bots):
            entered.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                # Simulate a factory whose worker was already created as
                # cancellation arrived. It still transfers ownership.
                await release.wait()
            return await self.ai_factory(data, bots)
        await self.start_public(ai_factory=delayed)
        peer = await self.online('disconnect')
        await self.queue(peer, wait_ms=0)
        offer = self.offer(peer)
        await self.public_command(peer, q.READY, match=offer.id)
        await asyncio.wait_for(entered.wait(), 2)
        await peer.close()
        await wait_until(lambda: not self.public.busy(peer.profile))
        release.set()
        await wait_until(lambda: bool(self.workers) and all(worker.closed for worker in self.workers))
        self.assertFalse(any(kind in (q.MATCH, p.BOOTSTRAP) for kind, _ in peer.observed))
        self.assertEqual(self.server.room_count(), 0)


@unittest.skipUnless(os.name == 'nt' and os.environ.get('BA_RUN_NATIVE_WORKER_TESTS') == '1',
                     'native public snapshots require explicit Windows opt-in')
class NativePublicSnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def test_four_armies_use_two_native_alliance_views_in_room_diagnostics(self):
        from server.dedicated_server import Room
        from server.game_data import GameTemplate
        from server.native_simulation import canonical_snapshot
        from server.worker_client import SimulationWorker
        root = Path(__file__).resolve().parents[1]
        assets = Path(os.environ.get('BA_WORKER_TEST_ASSETS', root/'local/assets/team-bot-export02')).resolve()
        if not (assets/'map-2vai.pb.gz').is_file(): self.skipTest('imported original team map required')
        template = GameTemplate.load(assets/'map-2vai.pb.gz', catalog_path=assets/'unit-catalog.json',
                                     descriptors_path=assets/'descriptors')
        match = template.build_match([dict(slot=i, name='Snapshot fixture ' + str(i)) for i in range(4)],
                                     template.default_decks, seed=31286)
        folder = root/'local/test-runs'/('public-snapshot-' + uuid.uuid4().hex)
        folder.mkdir(parents=True)
        worker, views, events = None, [], []
        try:
            worker = await SimulationWorker.create(match.raw_game_data, assets/'Simulation.dll', working_directory=folder)
            await worker.process_frame(encode_frame(0, {slot: encode_player_input(match.identities_by_slot[slot]) for slot in range(4)}))
            async def snapshot(alliance):
                raw = await worker.snapshot(alliance)
                parsed = canonical_snapshot(raw, alliance)
                self.assertEqual(parsed['local_alliance'], alliance)
                views.append(alliance)
                return raw
            room = SimpleNamespace(sim=SimpleNamespace(snapshot=snapshot), template=template, state='running',
                frame=0, server=SimpleNamespace(data_dir=None), event=lambda event, **fields: events.append((event, fields)))
            await Room.record_snapshot(room)
            self.assertEqual(views, [0, 1])
            self.assertEqual([fields['viewer'] for _, fields in events], [0, 1])
        finally:
            if worker is not None: await worker.close()
            folder.resolve().relative_to((root/'local/test-runs').resolve())
            self.assertTrue(folder.name.startswith('public-snapshot-'))
            shutil.rmtree(folder)
        self.assertEqual(worker.process.poll(), 0)
