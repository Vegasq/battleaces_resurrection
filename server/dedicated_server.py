"""Multi-room coordinator with one supervised native simulation worker per match."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import json
import secrets
import struct
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType

try:
    from . import protocol as p
    from .profiles import ProfileStore
    from .game_data import GameTemplate, InputValidation, encode_frame
    from .protobuf_wire import get_repeated_bytes, parse_fields
except ImportError:
    import protocol as p
    from profiles import ProfileStore
    from game_data import GameTemplate, InputValidation, encode_frame
    from protobuf_wire import get_repeated_bytes, parse_fields

ROOT = Path(__file__).resolve().parent.parent
from .paths import ASSETS, DATA, SIMULATION_DLL
from .admission import AdmissionController, AdmissionError, StatusReplied
from . import player_host
from . import community_protocol as community_wire
from .community import Community
from . import public_protocol as public_wire
from .diagnostics import failure_fields,validation_reason
from .profile_io import _await_owned
from .latency_policy import feedback_sample, select_input_windows
from . import command_scheduling as command_wire
TICK = 0.05
# Leave room in the client's 64-frame queue even after a stalled stream flushes.
COMMAND_MAX_FRAME_LEAD = 48
COMMAND_RESUME_FRAME_LEAD = 32


def next_frame_deadline(deadline, completed, tick):
    """Keep the 20 Hz clock, with at most two immediate frames after a long stall."""
    scheduled = deadline + tick
    bounded = max(scheduled, completed - tick)
    return bounded, (bounded - scheduled) * 1000


class Audit:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.session = uuid.uuid4().hex
        self.stream = (self.directory / "events.jsonl").open("a", encoding="utf-8", buffering=1)

    def __call__(self, event, **data):
        self.stream.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(),
                                      "perf_counter_ns": time.perf_counter_ns(),
                                      "session": self.session, "event": event, **data},
                                     separators=(",", ":"), sort_keys=True) + "\n")

    def close(self):
        self.stream.close()


class Peer:
    def __init__(self, owner, reader, writer):
        self.owner, self.reader, self.writer = owner, reader, writer
        self.room = None
        self.slot = None
        self.profile_id = None
        self.name = None
        self.client_revision = 0
        self.reported_rating = None
        self.bot_target = None
        self.community = False
        self.community_version = community_wire.VERSION
        self.next_input = 0
        self.joined_army = False
        self.closed = False
        self.outgoing = asyncio.Queue(32)
        self.connection = uuid.uuid4().hex[:12]
        self.can_host = False
        self.host_job = self.retired_host = None
        self.feedback_ms = None  # AUTH_OK -> validated HELLO, only with real TLS admission.
        self.authenticated_tls = False
        self.latency_available = False
        self.next_latency_reply = 0.0
        self.command_scheduling = False
        self.command_scheduling_public = False
        self.command_activity, self.command_last_applied = 0.0, -1

    def send(self, kind, payload=b""):
        p.require(not self.closed and not self.outgoing.full(), "client output stalled")
        self.outgoing.put_nowait(p.encode(kind, payload))

    def reply_to_latency_probe(self, payload):
        p.require(self.latency_available and len(payload) == 4, "invalid latency probe")
        now = time.monotonic()
        # A probe must never fill the queue needed to deliver game frames.
        if now >= self.next_latency_reply and self.outgoing.qsize() < self.outgoing.maxsize - 1:
            self.send(p.LATENCY_PONG, payload)
            self.next_latency_reply = now + 1.0

    def close(self, reason=None):
        if self.closed:
            return
        self.closed = True
        self.exit_reason = reason
        while not self.outgoing.empty():
            self.outgoing.get_nowait()
        if reason:
            self.outgoing.put_nowait(p.encode(p.ERROR, reason.encode("utf-8")[:1024]))
        self.outgoing.put_nowait(None)
        # Wake any pending read immediately while write_loop flushes the reason.
        self.writer.transport.pause_reading()
        self.reader.feed_eof()

    async def write_loop(self):
        try:
            while True:
                packet = await self.outgoing.get()
                if packet is None:
                    break
                self.writer.write(packet)
                await asyncio.wait_for(self.writer.drain(), 3)
        except (OSError, asyncio.TimeoutError):
            self.writer.transport.pause_reading()
            self.reader.feed_eof()
        finally:
            self.writer.close()
            try:
                await asyncio.wait_for(self.writer.wait_closed(), 1)
            except (OSError, asyncio.TimeoutError):
                pass


@dataclass(frozen=True)
class BotSeat:
    slot: int
    profile_id: int
    name: str
    deck: tuple[int, ...]
    choice: object = None
    target: int | None = None

    def __post_init__(self):
        p.require(type(self.slot) is int and self.slot in range(4) and type(self.profile_id) is int and
                  0 < self.profile_id <= 0xffffffff, 'invalid bot seat/profile')
        p.require(isinstance(self.name, str) and 0 < len(self.name.encode('utf-8')) <= 64 and
                  not any(ord(c) < 32 for c in self.name), 'invalid bot name')
        object.__setattr__(self, 'deck', tuple(self.deck))
        if self.choice is not None:
            from .bot_catalog import BotChoice
            p.require(isinstance(self.choice, BotChoice) and self.choice.profile == self.profile_id and
                      self.choice.name == self.name and self.choice.deck.units == self.deck, 'bot choice differs from seat')


class Room:
    def __init__(self, server, name, *, community_lobby=None, bots=(), mode=1, public_match=None,
                 feedback_peers=None, command_scheduling=False, map_id=0):
        p.require(mode in server.templates, 'match mode assets unavailable')
        p.require(not map_id or (community_lobby and mode == 1 and map_id in server.custom_maps),
                  'custom maps require a supported custom lobby')
        self.map_id, self.mode = map_id, mode
        self.template = server.custom_maps[map_id] if map_id else server.templates[mode]
        self.slots = frozenset(range(self.template.player_count))
        self.custom_team = community_lobby is not None and mode in (2, 5)
        self.multi_frame = public_match is not None or self.custom_team
        p.require(mode == 1 or self.multi_frame, 'team rooms require explicit assignment')
        p.require(public_match is None or (p.KEY.fullmatch(public_match) and community_lobby is None),
                  'public match identity or ownership invalid')
        bots = tuple(bots)
        p.require(len(bots) < len(self.slots) and all(isinstance(bot, BotSeat) and bot.slot in self.slots for bot in bots)
                  and len({bot.slot for bot in bots}) == len(bots), 'room requires distinct bot seats and at least one human')
        p.require(not bots or ((community_lobby is None or mode == 5) and server.ai_factory is not None),
                  'bots require an AI factory and a supported mode')
        p.require(not self.custom_team or (len(self.slots) == 4 and
                  {bot.slot for bot in bots} == ({1, 3} if mode == 5 else set())), 'invalid custom roster')
        p.require(not self.multi_frame or all(bot.choice is not None for bot in bots), 'public bots require frozen catalog choices')
        p.require(mode != 5 or {1, 3} <= {bot.slot for bot in bots}, '2vAI opponents must be server-owned bots')
        self.server, self.name = server, name
        self.community_lobby, self.public_match = community_lobby, public_match
        self.queue_tickets = {}
        self.full_loadout_seats = set()
        self.bots = MappingProxyType({bot.slot: bot for bot in bots})
        managed = community_lobby is not None or public_match is not None
        p.require(feedback_peers is None or (managed and isinstance(feedback_peers, dict) and
                  feedback_peers.keys() == self.slots - self.bots.keys()), 'complete managed feedback roster required')
        human_slots = self.slots - self.bots.keys()
        samples = ({slot: feedback_sample(getattr((feedback_peers or {}).get(slot), 'feedback_ms', None))
                    for slot in sorted(human_slots)} if managed else {})
        self.input_window_feedback = MappingProxyType(samples)
        configured_window = server.input_window
        adaptive = managed and server.adaptive_input_window
        # Managed rosters are complete before the first WELCOME/assignment.
        # Direct legacy rooms retain the first window already sent to a joining peer.
        windows = (select_input_windows(configured_window, samples) if adaptive else
                   {slot: configured_window for slot in sorted(human_slots)})
        self.input_windows = MappingProxyType(windows)
        self.input_window = max(windows.values())  # Aggregate cap; each human negotiates its own lead.
        arrival_custom = community_lobby is not None and public_match is None and mode == 1 and not bots
        arrival_public = (self.multi_frame and mode in public_wire.MODES and
                          feedback_peers is not None and
                          all(getattr(peer, 'command_scheduling_public', False) for peer in feedback_peers.values()))
        p.require(type(command_scheduling) is bool and (not command_scheduling or
                  (server.experimental_command_scheduling and (arrival_custom or arrival_public) and
                   feedback_peers is not None and all(getattr(peer, 'authenticated_tls', False) and
                   getattr(peer, 'command_scheduling', False) for peer in feedback_peers.values()))),
                  'arrival command experiment requires negotiated TLS Custom or public peers')
        self.command_scheduling = command_scheduling
        self.command_scheduler, self.command_join_deadline = None, None
        self.command_ready = set()
        self.command_startup_started, self.command_startup_deadline = None, None
        self.command_pause_started = None
        self.peers = {}
        self.joining, self.saving_decks = set(), set()
        self.decks = {bot.slot: self.template.validate_deck(bot.deck) for bot in bots}
        self.cosmetics = {}
        self.ready, self.loaded = set(self.bots), set()
        self.revision, self.frame = 0, 0
        self.state = "lobby"
        self.pending = {}
        self.match = self.validation = self.sim = None
        self.match_id = None
        self.assignment_started = False
        self.next_tick = None
        self.input_wait_started = None
        self.previous_worker_ms = 0.0
        self.previous_frame_work_ms = 0.0
        self.last_progress = time.perf_counter()
        self.public_worker_start = None
        self.history = None
        self.entity_history = {}
        self.result = None
        self.result_frame = None
        self.event('input_window_selected', configured_input_window=configured_window,
                   input_window=self.input_window, input_windows=dict(self.input_windows),
                   adaptive=adaptive, managed=managed, feedback_ms=dict(samples))
        self.task = asyncio.create_task(self.tick_loop())

    def event(self, event, **fields):
        self.server.audit(event, room=self.name, match=self.match_id, **fields)
        if self.server.monitor is not None:
            self.server.monitor.match(self, event, fields)
        if self.server.match_observer is not None:
            self.server.match_observer(self, event, fields)

    def broadcast(self, kind, payload=b""):
        for peer in list(self.peers.values()):
            peer.send(kind, payload)

    def lobby_state(self):
        self.revision += 1
        if self.multi_frame:
            self.server.community.publish_presence()
            return
        deck0 = self.decks.get(0, self.server.template.default_decks[0])
        deck1 = self.decks.get(1, self.server.template.default_decks[1])
        self.broadcast(p.LOBBY, struct.pack("<BBI", sum(1 << x for x in self.peers.keys() | self.bots.keys()),
                                           sum(1 << x for x in self.ready), self.revision)
                       + p.deck_bytes(deck0) + p.deck_bytes(deck1))
        self.server.community.publish_presence()

    async def join(self, peer, slot, profile_id, name, *, deck=None, ticket=None, cosmetics=None, full_loadout=False):
        if slot == p.AUTO_SEAT:
            slot = next((seat for seat in sorted(self.slots) if seat not in self.peers and seat not in self.bots and seat not in self.joining), None)
        p.require(slot in self.slots, "room full")
        p.require(self.state == "lobby" and slot not in self.peers and slot not in self.bots and slot not in self.joining, "room slot unavailable")
        p.require(all(x.profile_id != profile_id for x in self.peers.values()), "profile already connected")
        if self.public_match is not None:
            public_wire.ticket(ticket)
            deck = self.template.validate_deck(deck)
        elif self.community_lobby is not None:
            p.require(ticket is None and deck is not None, 'custom room requires its frozen selected deck')
            deck = list(self.template.validate_deck(deck))
        else:
            p.require(deck is None and ticket is None and cosmetics is None, 'legacy room does not accept public intent')
            self.joining.add(slot)
            try:
                try:
                    state = await self.server.profile_io.load_state(profile_id, self.template.default_decks[slot])
                    deck, cosmetics = list(state.deck), state.cosmetics
                except (ValueError, KeyError, OSError) as error:
                    deck = list(self.template.default_decks[slot])
                    cosmetics = self.server.cosmetic_catalog.normalize_local() if self.server.cosmetic_catalog else None
                    self.event("profile_load_fallback", profile=profile_id, **failure_fields(error))
                p.require(not self.server.closing and not peer.closed and self.state == 'lobby' and slot not in self.peers,
                          'room changed during profile load')
            finally:
                self.joining.discard(slot)
        frozen_cosmetics = None
        if self.server.cosmetic_catalog is not None:
            from .profiles import cosmetic_state
            p.require(cosmetics is not None, 'complete frozen human cosmetics required')
            frozen_cosmetics = cosmetic_state(self.server.cosmetic_catalog, cosmetics)
        else:
            p.require(cosmetics is None, 'match cosmetics require a verified server catalog')
        p.require(type(full_loadout) is bool and (not full_loadout or
                  (self.public_match is not None and frozen_cosmetics is not None)), 'invalid full public assignment')
        peer.room, peer.slot, peer.profile_id, peer.name = self, slot, profile_id, name
        if self.command_scheduling:
            # A reused connection may heartbeat the new assignment before START.
            peer.command_activity, peer.command_last_applied = time.perf_counter(), -1
        self.peers[slot] = peer
        self.decks[slot] = deck
        if self.public_match is not None: self.queue_tickets[slot] = ticket
        if full_loadout: self.full_loadout_seats.add(slot)
        if frozen_cosmetics is not None: self.cosmetics[slot] = frozen_cosmetics
        if not self.multi_frame:
            peer.send(p.WELCOME, p.welcome(slot, self.input_windows[slot], deck))
        self.event("player_joined", slot=slot, profile=profile_id, name=name, deck=deck)
        self.last_progress = time.perf_counter()
        self.lobby_state()

    async def detach(self, peer, reason):
        if self.state == "closed" or self.peers.get(peer.slot) is not peer:
            return
        if self.state == "completed":
            del self.peers[peer.slot]
            if not self.peers:
                await self.finish("completed room empty", aborted=True)
            return
        if self.state != "lobby":
            await self.finish(reason, aborted=True)
            return
        del self.peers[peer.slot]
        self.decks.pop(peer.slot, None)
        self.cosmetics.pop(peer.slot, None)
        self.full_loadout_seats.discard(peer.slot)
        self.ready.discard(peer.slot)
        self.event("player_left", slot=peer.slot, reason=reason)
        if self.peers:
            self.lobby_state()
        else:
            await self.finish("empty lobby", aborted=True)

    async def finish(self, reason, *, aborted=False, result=None):
        if self.state == "closed":
            return
        previous_state = self.state
        # Public launch runs separately from the room ticker. Cancelling the
        # ticker alone leaves a pending worker CREATE alive for up to 120s.
        # Cancel CREATE or the initial state request. If the factory returned,
        # self.sim owns cleanup independently of the cancelled request.
        if self.public_worker_start and self.public_worker_start is not asyncio.current_task():
            self.public_worker_start.cancel()
        self.state = "closed" if aborted else "completed"
        self.last_progress = time.perf_counter()
        event = "room_closed" if previous_state in ("lobby", "completed") and aborted else "match_aborted" if aborted else "match_completed"
        self.event(event, reason=reason,
                   next_frame=self.frame, result=result)
        if self.history:
            self.history.close()
            self.history = None
        self.pending.clear()
        self.input_wait_started = None
        if aborted and self.community_lobby is None and self.public_match is None:
            for peer in list(self.peers.values()):
                peer.close(None if previous_state == "completed" else reason)
        elif not aborted:
            # Keep the socket open for the original game's result screen. Late
            # pipelined inputs are harmless and ignored after final-frame delivery.
            self.broadcast(p.MATCH_END, json.dumps({"match": self.match_id,
                            "reason": reason, "result": result}).encode("utf-8"))
            # Clients leave results at different times. Free the public room name
            # while retaining this match's sockets until they exit or time out.
            if self.server.rooms.get(self.name) is self:
                del self.server.rooms[self.name]
            self.server.retired.add(self)
        if aborted:
            self.server.retired.discard(self)
            if self.server.rooms.get(self.name) is self:
                del self.server.rooms[self.name]
            if asyncio.current_task() is not self.task:
                self.task.cancel()
        if self.community_lobby is not None:
            self.server.community.match_finished(self, aborted, reason)
        elif self.public_match is not None:
            self.server.community.public.match_finished(self, aborted, reason)
        else:
            self.server.community.publish_presence()
        if self.sim is not None:
            sim, self.sim = self.sim, None
            cleanup = asyncio.create_task(self.release_worker(sim))
            self.server.worker_cleanup.add(cleanup)
            cleanup.add_done_callback(self.server.worker_cleanup.discard)
            # Disconnects may cancel the room task while its native destructor
            # runs. Keep cleanup supervised independently until process exit.
            await asyncio.shield(cleanup)

    async def release_worker(self, sim):
        await sim.close()
        self.event("worker_released", worker_pid=sim.pid)

    async def prepare_match(self):
        # Freeze lobby mutations before awaiting slow native initialization.
        p.require(self.state == 'lobby' and self.peers.keys() | self.bots.keys() == self.slots,
                  'complete room roster required before preparation')
        self.state = "preparing"
        self.server.community.publish_presence()
        self.match_id = self.public_match or uuid.uuid4().hex
        self.last_progress = time.perf_counter()
        self.prepare_stage = 'build_match'
        # Freeze once before the worker starts. The dashboard and both
        # clients must use the same ratings even if a later report arrives.
        ratings = None
        if self.public_match or (self.community_lobby and not self.bots):
            ratings = community_wire.ladder_roster(self.match_id, self.peers, len(self.slots), bots=self.bots)
        self.rated = ratings is not None
        self.event('match_preparing', mode=self.mode, bots=len(self.bots))
        roster = [{"slot": slot, "player_id": slot + 1, "army_id": slot,
                   "name": self.bots[slot].name if slot in self.bots else self.peers[slot].name,
                   "ai_profile_id": self.bots[slot].profile_id if slot in self.bots else 0} for slot in sorted(self.slots)]
        choices = {slot: bot.choice for slot, bot in self.bots.items()} if self.multi_frame else None
        self.match = self.template.build_match(roster, self.decks, secrets.randbits(63), self.match_id,
                                               game_mode=self.mode, bot_choices=choices,
                                               human_cosmetics=self.cosmetics if self.server.cosmetic_catalog else None,
                                               cosmetic_catalog=self.server.cosmetic_catalog)
        self.prepare_stage = 'worker_create'
        if self.multi_frame:
            self.public_worker_start = asyncio.current_task()
        try:
            if self.server.player_hosting:
                p.require(self.public_match or self.community_lobby, 'community session required')
                sim = player_host.PlayerSimulation(self)
            elif self.bots:
                sim = await self.server.ai_factory(self.match.raw_game_data,
                                                   {slot: bot.profile_id for slot, bot in self.bots.items()})
            else:
                sim = await self.server.sim_factory(self.match.raw_game_data)
            if self.state != "preparing":
                await sim.close()
                return
            self.sim = sim
            self.prepare_stage = 'initial_state'
            self.event("worker_started", worker_pid=sim.pid, mode=self.mode, bots=len(self.bots),
                       elapsed_ms=int((time.perf_counter() - self.last_progress) * 1000))
            state_mode = getattr(sim, "state_mode", None)
            p.require(state_mode in (None, "full", "ownership"), "Room requires full or ownership STEP state")
            state = (await sim.state(31, mode=state_mode) if state_mode is not None
                     else await sim.state(31, include_entities=True))
        finally:
            self.public_worker_start = None
        if self.state != "preparing":
            return
        self.refresh_native_state(state)
        self.validation = InputValidation(self.match, self.template,
                                           entity_lookup=self.entity_history.get)
        if self.command_scheduling:
            self.command_scheduler = command_wire.ArrivalScheduler(self.validation, self.peers.keys())
        self.state = "loading"
        self.last_progress = time.perf_counter()
        if self.server.data_dir:
            match_dir = self.server.data_dir / "matches" / self.match_id
            match_dir.mkdir(parents=True)
            (match_dir / "bootstrap.pb.gz").write_bytes(self.match.gzip_game_data)
            (match_dir / "match.json").write_text(json.dumps({
                "schema": 1, "match_id": self.match_id, "room": self.name,
                "seed": self.match.seed, "decks": self.decks, "input_window": self.input_window,
                "input_windows": dict(self.input_windows), "mode": self.mode,
                "command_scheduling": self.command_scheduling,
                "profiles": {slot: self.peers[slot].profile_id for slot in self.peers},
                "bots": {slot: bot.profile_id for slot, bot in self.bots.items()},
                "original_sha256": p.BUILD_SHA, "simulation_sha256": p.SIM_SHA,
                "bootstrap_sha256": hashlib.sha256(self.match.gzip_game_data).hexdigest()
            }, indent=2) + "\n", encoding="utf-8")
            self.history = (match_dir / "frames.bin").open("wb")
        if self.public_match is None:
            if self.custom_team:
                self.assignment_started = True
                for slot, peer in self.peers.items():
                    peer.send(community_wire.TEAM_WELCOME, bytes((self.mode, slot,
                              p.validate_input_window(self.input_windows[slot]))) + p.deck_bytes(self.decks[slot]))
            self.broadcast(p.MATCH_INFO, self.match_id.encode("ascii"))
        else:
            human_mask = sum(1 << slot for slot in self.peers)
            # From here a client may have accepted the match identity even if a
            # later send fails. Keep that identity until explicit abort/RETURN.
            self.assignment_started = True
            for slot, peer in self.peers.items():
                from . import loadout_protocol as loadout
                complete = slot in self.full_loadout_seats
                peer.send(loadout.MATCH_LOADOUT if complete else public_wire.MATCH,
                          public_wire.assignment(self.queue_tickets[slot], self.match_id, self.mode,
                          slot, human_mask, self.input_windows[slot], self.decks[slot],
                          cosmetics=self.cosmetics[slot] if complete else None))
        if ratings is not None:
            self.broadcast(community_wire.LADDER_ROSTER, ratings)
        self.broadcast(p.BOOTSTRAP, self.match.gzip_game_data)
        self.event("match_created", seed=self.match.seed, decks=self.decks,
                   bootstrap_bytes=len(self.match.gzip_game_data),
                   bootstrap_sha256=hashlib.sha256(self.match.gzip_game_data).hexdigest(),
                   authority=("elected player" if self.server.player_hosting else "original Simulation.dll in isolated match worker"), worker_pid=sim.pid,
                   input_window=self.input_window, input_windows=dict(self.input_windows),
                   command_scheduling=self.command_scheduling,
                   mode=self.mode, participants=len(self.slots))

    async def on_message(self, peer, kind, payload):
        if self.state in ('completed', 'closed') and kind in (command_wire.BATCH, command_wire.HEARTBEAT, command_wire.READY):
            return  # Already-in-flight experiment messages cannot reopen a finished match.
        p.require(self.state != "closed", "room closed")
        if self.state == "completed" and kind == p.INPUT:
            return
        if kind in (p.SET_DECK, p.LOBBY_READY):
            if self.state != "lobby":
                peer.send(p.NOTICE, b"Decks are frozen for the current match.")
                return
            try:
                if kind == p.SET_DECK:
                    deck = p.decode_deck(payload)
                    self.template.validate_deck(deck)
                    slot = peer.slot
                    self.saving_decks.add(slot)
                    try:
                        await self.server.profile_io.save(peer.profile_id, deck, cosmetics=self.cosmetics.get(slot))
                        if self.server.closing or peer.closed or self.state != 'lobby' or self.peers.get(slot) is not peer:
                            return
                    finally:
                        self.saving_decks.discard(slot)
                    self.decks[peer.slot] = deck
                    self.ready.discard(peer.slot)
                    self.event("deck_selected", slot=peer.slot, profile=peer.profile_id, deck=deck)
                else:
                    p.require(payload in (b"\x00", b"\x01"), "invalid ready flag")
                    if payload == b"\x01":
                        self.ready.add(peer.slot)
                    else:
                        self.ready.discard(peer.slot)
                    self.event("lobby_ready", slot=peer.slot, ready=peer.slot in self.ready)
                self.lobby_state()
                self.last_progress = time.perf_counter()
            except ValueError as error:
                reason=validation_reason(error,'invalid selection or saved profile')
                self.event("selection_rejected", slot=peer.slot, reason=reason, **failure_fields(error))
                peer.send(p.NOTICE, reason.encode("utf-8")[:1024])
                self.lobby_state()
                return
            if not self.saving_decks and (self.peers.keys() | self.bots.keys()) == self.ready == self.slots:
                await self.prepare_match()
        elif kind == p.LOADED:
            p.require(self.state == "loading" and peer.slot not in self.loaded, "unexpected loaded acknowledgement")
            p.require(payload == hashlib.sha256(self.match.gzip_game_data).digest(), "bootstrap acknowledgement mismatch")
            self.loaded.add(peer.slot)
            self.event("world_loaded", slot=peer.slot)
            if self.loaded == set(self.peers):
                self.state = "running"
                self.last_progress = time.perf_counter()
                self.next_tick = self.last_progress + TICK
                if self.command_scheduling:
                    self.command_join_deadline = self.last_progress + self.server.input_timeout
                    for human in self.peers.values():
                        human.command_activity, human.command_last_applied = self.last_progress, -1
                self.broadcast(p.START)
                self.event("match_started", frame=0, tick_ms=50)
                if self.community_lobby is not None:
                    self.server.community.match_running(self)
                elif self.public_match is not None:
                    self.server.community.public.match_running(self)
        elif kind == command_wire.READY:
            p.require(self.command_scheduling and getattr(peer, 'command_scheduling', False) and
                      getattr(peer, 'authenticated_tls', False) and self.peers.get(peer.slot) is peer,
                      'arrival startup readiness was not negotiated for this match')
            match = command_wire.decode_ready(payload)
            now = time.perf_counter()
            p.require(self.state == 'running' and self.frame == 1 and match == self.match_id and
                      self.command_startup_deadline is not None and now < self.command_startup_deadline and
                      peer.slot not in self.command_ready, 'startup readiness is early, duplicate, stale or expired')
            self.command_ready.add(peer.slot)
            peer.command_activity = now
            complete = self.command_ready == self.peers.keys()
            self.event('command_startup_ready', slot=peer.slot, frame=0,
                       ready_count=len(self.command_ready), all_ready=complete)
            if complete:
                self.command_startup_deadline = None
                self.next_tick = now + TICK
                self.event('command_startup_released', frame=1, ready_slots=sorted(self.command_ready),
                           rebased_at=now, next_tick=self.next_tick,
                           wait_ms=(now - self.command_startup_started) * 1000)
        elif kind in (command_wire.BATCH, command_wire.HEARTBEAT):
            p.require(self.command_scheduling and getattr(peer, 'command_scheduling', False) and
                      self.peers.get(peer.slot) is peer, 'arrival command mode was not negotiated for this match')
            if kind == command_wire.BATCH:
                p.require(self.state == 'running', 'command batch outside running match')
                match, sequence, body = command_wire.decode_batch(payload)
                p.require(match == self.match_id, 'command batch belongs to another active match')
                accepted = self.command_scheduler.accept(peer.slot, sequence, body)
                peer.joined_army = peer.slot in self.command_scheduler.joined
                self.event('command_batch_accepted', slot=peer.slot, sequence=sequence,
                           earliest_frame=self.command_scheduler.next_frame, body_sha256=accepted.body_sha256,
                           action_count=accepted.action_count, body_bytes=len(accepted.body))
            else:
                p.require(self.state in ('loading', 'running'), 'command heartbeat outside active match')
                match, applied = command_wire.decode_heartbeat(payload)
                p.require(match == self.match_id and peer.command_last_applied <= applied < self.frame,
                          'command heartbeat match or applied frame changed')
                peer.command_last_applied = applied
            peer.command_activity = time.perf_counter()
        elif kind == p.INPUT:
            p.require(not self.command_scheduling, 'numbered input is unavailable in arrival command mode')
            p.require(self.state == "running", "input outside running match")
            p.require(4 <= len(payload) <= 4 + p.MAX_INPUT, "input size limit")
            frame, = struct.unpack_from("<I", payload)
            p.require(frame == peer.next_input and frame < self.frame + self.input_windows[peer.slot],
                      "input frame must be contiguous and within lookahead")
            try:
                body = self.validation.validate_player_input(peer.slot, payload[4:])
                joins = sum(1 for action in get_repeated_bytes(body, 2) if parse_fields(action)[0].number == 3)
                p.require(not joins or (joins == 1 and frame == 0 and not peer.joined_army),
                          "JoinArmy is allowed once in the initial input frame")
                if joins:
                    peer.joined_army = True
            except ValueError:
                if self.server.data_dir:
                    (self.server.data_dir / "matches" / self.match_id / f"rejected-{peer.slot}-{frame}.pb").write_bytes(payload[4:])
                raise
            self.pending.setdefault(frame, {})[peer.slot] = body
            peer.next_input += 1
        elif kind == p.LEAVE:
            p.require(not payload, "leave payload must be empty")
            await self.detach(peer, "player left")
            peer.close()
        else:
            raise p.ProtocolError("unsupported client message (clients cannot publish match data)")

    def command_playout_ready(self, now):
        applied = {slot: peer.command_last_applied for slot, peer in self.peers.items()}
        lead = self.frame - 1 - min(applied.values())
        paused = self.command_pause_started
        limit = COMMAND_MAX_FRAME_LEAD if paused is None else COMMAND_RESUME_FRAME_LEAD
        if lead >= limit:
            if paused is None:
                self.command_pause_started = now
                self.event('command_delivery_paused', next_frame=self.frame, applied_frames=applied)
            return False
        if paused is not None:
            self.command_pause_started = None
            self.next_tick = now + TICK
            self.event('command_delivery_resumed', next_frame=self.frame, applied_frames=applied,
                       paused_ms=(now - paused) * 1000)
            return False
        return True

    async def tick_loop(self):
        try:
            while self.state != "closed":
                await asyncio.sleep(0.005)
                now = time.perf_counter()
                if self.state in ("lobby", "completed"):
                    timeout = self.server.lobby_timeout if self.state == "lobby" else self.server.completed_timeout
                    if now - self.last_progress > timeout:
                        await self.finish("room idle timeout", aborted=True)
                    continue
                if self.state == "preparing" and self.multi_frame:
                    elapsed = now - self.last_progress
                    if elapsed >= self.server.public_prepare_timeout:
                        self.event('match_preparation_timeout', mode=self.mode, bots=len(self.bots),
                                   stage=self.prepare_stage, elapsed_ms=int(elapsed * 1000))
                        await self.finish("Server simulation startup timed out. Please retry.", aborted=True)
                    continue
                if self.state == "loading":
                    if now - self.last_progress > self.server.loading_timeout:
                        await self.finish("world loading timeout", aborted=True)
                    continue
                if self.state == 'running' and self.server.player_hosting:
                    if not self.sim.can_submit():
                        continue
                    if self.result is not None and self.frame >= self.result_frame + 20:
                        if not self.sim.inflight:
                            await self.finish('player simulation complete', result=self.result)
                        continue
                if self.state != "running" or now < self.next_tick:
                    continue
                if self.command_scheduling:
                    starting = self.frame == 0 or self.command_startup_deadline is not None
                    connection_timeout = self.server.input_timeout * (1 if starting else 2)
                    silent = [slot for slot, peer in self.peers.items()
                              if now - peer.command_activity > connection_timeout]
                    if silent:
                        self.event('command_connection_stalled', slots=silent, next_frame=self.frame,
                                   timeout_seconds=connection_timeout)
                        await self.finish('command connection activity stalled', aborted=True)
                        continue
                    if self.frame == 1 and self.command_startup_deadline is not None:
                        if now >= self.command_startup_deadline:
                            await self.finish('startup presentation readiness stalled', aborted=True)
                        continue
                    if not self.command_scheduler.ready:
                        if self.input_wait_started is None: self.input_wait_started = now
                        if now >= self.command_join_deadline:
                            await self.finish('initial JoinArmy stalled', aborted=True)
                        continue
                    if self.command_pause_started is not None and now - self.command_pause_started > connection_timeout:
                        self.event('command_delivery_stalled', next_frame=self.frame,
                                   applied_frames={slot: peer.command_last_applied for slot, peer in self.peers.items()},
                                   timeout_seconds=connection_timeout)
                        await self.finish('command frame delivery stalled', aborted=True)
                        continue
                    if not self.command_playout_ready(now):
                        continue
                    sealed = self.command_scheduler.seal(self.frame)
                    inputs = dict(sealed.inputs)
                    if sealed.batches:
                        self.event('command_frame_sealed', frame=self.frame,
                                   batches={slot: [item.sequence for item in sealed.batches if item.slot == slot]
                                            for slot in self.peers})
                else:
                    inputs = self.pending.get(self.frame, {})
                if not self.command_scheduling and set(inputs) != set(self.peers):
                    if self.input_wait_started is None:
                        self.input_wait_started = now
                    if now - self.last_progress > self.server.input_timeout:
                        await self.finish("player input stalled", aborted=True)
                    continue
                # Native simulation accepts exactly the validated ordered actions
                # sent to clients. No bootstrap or timing comes from a client.
                input_wait_ms = (now - self.input_wait_started) * 1000 if self.input_wait_started is not None else 0.0
                self.input_wait_started = None
                worker_started = time.perf_counter()
                hosted_ai = self.server.player_hosting and bool(self.bots)
                if hosted_ai:
                    from .worker_ai import pack_inputs
                    inputs = {slot: self.validation.validate_player_input(slot, body) for slot, body in inputs.items()}
                    actions = pack_inputs(inputs)
                elif self.bots:
                    # Native AI lives in this match's worker. Bind its prepared
                    # input to the same canonical frame as validated human input.
                    # The worker independently rejects missing/altered bot bytes.
                    inputs = {slot: self.validation.validate_player_input(slot, body) for slot, body in inputs.items()}
                    bot_inputs = await self.sim.bot_inputs(self.frame)
                    if self.state != 'running': continue
                    p.require(set(bot_inputs) == set(self.bots), 'worker bot input ownership differs')
                    inputs.update(bot_inputs)
                    p.require(set(inputs) == self.slots, 'worker bot input roster differs')
                    actions = encode_frame(self.frame, inputs)
                else:
                    actions = self.validation.encode_frame(self.frame, inputs)
                if not self.server.player_hosting:
                    step = await self.sim.process_frame(actions, dt_ms=50)
                worker_ms = (time.perf_counter() - worker_started) * 1000
                if self.state != "running":
                    continue
                if not self.server.player_hosting:
                    p.require(step.frame == self.frame, "worker returned wrong completed frame")
                    native_state = self.refresh_native_state(step.state)
                first, second = inputs.get(0, b''), inputs.get(1, b'')
                if hosted_ai:
                    # Bot commands arrive with the matching worker report. Only
                    # the frozen human bytes are retained until they validate.
                    payload = dict(inputs)
                elif self.multi_frame:
                    payload = public_wire.frame(self.frame, inputs)
                else:
                    payload = struct.pack("<II", self.frame, len(first)) + first + second
                if self.history and not hosted_ai:
                    self.history.write(struct.pack("<I", len(actions)) + actions)
                snapshot_ms = 0.0
                if self.server.audit_state and not self.server.player_hosting and self.frame % 20 == 0:
                    snapshot_started = time.perf_counter()
                    await self.record_snapshot()
                    snapshot_ms = (time.perf_counter() - snapshot_started) * 1000
                if self.state != "running":
                    continue
                frame_queued_ns = time.perf_counter_ns()
                kind = public_wire.FRAME if self.multi_frame else p.FRAME
                if self.server.player_hosting:
                    self.sim.submit(self.frame, actions, kind, payload)
                else:
                    self.broadcast(kind, payload)
                tick_late_ms = max(0.0, now - self.next_tick) * 1000
                self.event("frame_queued", frame=self.frame, interval_ms=(now - self.last_progress)*1000,
                           input_wait_ms=input_wait_ms,
                           tick_late_ms=tick_late_ms,
                           worker_ms=worker_ms, snapshot_ms=snapshot_ms,
                           frame_work_ms=(time.perf_counter() - now) * 1000,
                           slot0_sha256=hashlib.sha256(first).hexdigest(),
                           slot1_sha256=hashlib.sha256(second).hexdigest(),
                           participant_sha256={slot: hashlib.sha256(body).hexdigest() for slot, body in inputs.items()},
                           frame_payload_sha256=None if hosted_ai else hashlib.sha256(payload).hexdigest())
                if self.command_scheduling:
                    for item in self.command_scheduler.commit(self.frame):
                        self.event('command_batch_committed', slot=item.slot, sequence=item.sequence,
                                   frame=self.frame, body_sha256=item.body_sha256, action_count=item.action_count,
                                   frame_queued_ns=frame_queued_ns, input_wait_ms=input_wait_ms,
                                   tick_late_ms=tick_late_ms, worker_ms=worker_ms,
                                   snapshot_ms=snapshot_ms, frame_work_ms=frame_queued_ns / 1e6 - now * 1000)
                else:
                    del self.pending[self.frame]
                self.frame += 1
                if self.command_scheduling and self.frame == 1:
                    self.command_startup_started = time.perf_counter()
                    self.command_startup_deadline = self.command_startup_started + self.server.input_timeout
                    self.event('command_startup_waiting', frame=0, ready_slots=sorted(self.peers),
                               deadline=self.command_startup_deadline, timeout_seconds=self.server.input_timeout)
                if not self.server.player_hosting and native_state["game_state"]["complete"] and self.result is None:
                    self.result = native_state["game_state"]
                    self.result_frame = self.frame - 1
                    self.event("native_game_over", result=self.result)
                self.last_progress = time.perf_counter()
                old_deadline = self.next_tick
                self.next_tick, schedule_clamp_ms = next_frame_deadline(
                    old_deadline, self.last_progress, TICK)
                if tick_late_ms > (TICK / 2) * 1000 or schedule_clamp_ms > 0:
                    # Record only late frames when detailed audits are disabled.
                    # Normal brief lateness can catch up without discarding a tick.
                    self.event("cadence_late", next_frame=self.frame,
                               input_wait_ms=input_wait_ms, worker_ms=worker_ms,
                               snapshot_ms=snapshot_ms,
                               frame_work_ms=(self.last_progress - now) * 1000,
                               previous_worker_ms=self.previous_worker_ms,
                               previous_frame_work_ms=self.previous_frame_work_ms,
                               tick_late_ms=tick_late_ms,
                               schedule_clamp_ms=schedule_clamp_ms)
                self.previous_worker_ms = worker_ms
                self.previous_frame_work_ms = (self.last_progress - now) * 1000
                if self.frame >= 0x7fffffff:
                    await self.finish("frame counter exhausted", aborted=True)
                elif not self.server.player_hosting and self.result is not None and self.frame >= self.result_frame + 20:
                    await self.finish("native game complete", result=self.result)
        except asyncio.CancelledError:
            pass
        except Exception as error:
            self.event("simulation_error", **failure_fields(error))
            await self.finish("server simulation error", aborted=True)

    async def record_snapshot(self):
        from .native_simulation import canonical_snapshot
        # SimMakeSimFrame takes an alliance, not a participant/army ID.
        for viewer in sorted(set(self.template.alliances.values())):
            sim = self.sim
            if sim is None:
                return
            raw = await sim.snapshot(viewer)
            if self.state != "running":
                return
            parsed = canonical_snapshot(raw, viewer)
            self.event("native_snapshot", frame=self.frame, viewer=viewer, bytes=len(raw),
                       sha256=hashlib.sha256(raw).hexdigest(),
                       canonical_fnv1a64=parsed["canonical_fnv1a64"], counts=parsed["counts"],
                       resources=parsed["resources"], game_state=parsed["game_state"])
            if self.server.data_dir:
                folder = self.server.data_dir / "matches" / self.match_id / "snapshots"
                folder.mkdir(exist_ok=True)
                (folder / f"{self.frame:08d}-{viewer}.bin").write_bytes(raw)

    def refresh_native_state(self, state):
        # Retain last known owners of dead units: ordinary in-flight commands can
        # target a unit that died during input delay. Native simulation ignores it.
        mode = getattr(getattr(self, "sim", None), "state_mode", None)
        p.require(mode in (None, "full", "ownership"), "Room requires full or ownership state")
        key = "ownership" if mode == "ownership" else "entities"
        p.require(type(state) is dict and key in state and type(state[key]) is list,
                  "Room state requires selected ownership records")
        if mode is not None:
            from .state_projection import validate_state
            state = validate_state(state, 31, mode,
                                   synthetic=getattr(self.sim, "_test_backend", False),
                                   game_data_sha256=getattr(self.sim, "game_data_sha256", None))
        for entity in state[key]:
            if "army" in entity and "type" in entity:
                self.entity_history[entity["id"]] = (entity["army"], entity["type"])
        return state


class DedicatedServer:
    def __init__(self, template, profiles, *, sim_factory=None, ai_factory=None, audit=None, data_dir=None,
                 input_timeout=10, audit_state=True, max_rooms=4, lobby_timeout=300,
                 loading_timeout=120, completed_timeout=60, tls_context=None, admission=None,
                 input_window=p.DEFAULT_INPUT_WINDOW, templates=None, bot_catalog=None, custom_maps=None,
                 minimum_client_revision=1, client_update_message=None, adaptive_input_window=True,
                 experimental_command_scheduling=False, public_prepare_timeout=45, player_hosting=False):
        self.player_hosting = player_hosting
        if type(experimental_command_scheduling) is not bool:
            raise ValueError('experimental_command_scheduling must be true or false')
        self.experimental_command_scheduling = experimental_command_scheduling
        if type(adaptive_input_window) is not bool:
            raise ValueError('adaptive_input_window must be true or false')
        self.adaptive_input_window = adaptive_input_window
        from .client_compatibility import validate_policy, DEFAULT_UPDATE_MESSAGE
        self.minimum_client_revision, self.client_update_message = validate_policy(
            minimum_client_revision, DEFAULT_UPDATE_MESSAGE if client_update_message is None else client_update_message)
        self.template, self.profiles = template, profiles
        from .profile_io import ProfileIO
        self.profile_io = ProfileIO(profiles)
        self.cosmetic_catalog = profiles.catalog
        self.custom_maps = dict(custom_maps or {})
        p.require(not self.custom_maps or (set(self.custom_maps) == {1, 2} and all(
            item.game_mode == 1 and item.player_count == 2 and item.slot_flags == template.slot_flags
            for item in self.custom_maps.values())), 'custom map template contract')
        self.templates = dict(templates or {1: template})
        p.require(self.templates.get(1) is template and all(mode in public_wire.MODES and
                  item.game_mode == mode and item.player_count == public_wire.MODES[mode][0]
                  for mode, item in self.templates.items()), 'server mode/template contract')
        self.bot_catalog = bot_catalog
        if sim_factory is None:
            from .worker_client import SimulationWorker
            sim_factory = SimulationWorker.create
        self.sim_factory = sim_factory
        self.ai_factory = ai_factory
        self.audit = audit or (lambda event, **fields: None)
        self.match_observer = None
        self.monitor = None
        self.relay_proxy_v1 = False
        self.data_dir = Path(data_dir) if data_dir else None
        self.input_timeout = input_timeout
        self.input_window = p.validate_input_window(input_window)
        self.audit_state = audit_state
        if type(max_rooms) is not int or not 1 <= max_rooms <= 64:
            raise ValueError("max_rooms must be in 1..64")
        if any(not 0 < value <= 3600 for value in (input_timeout, lobby_timeout, loading_timeout,
                                                    completed_timeout, public_prepare_timeout)):
            raise ValueError("room timeouts must be in (0,3600] seconds")
        self.public_prepare_timeout = public_prepare_timeout
        self.max_rooms = max_rooms
        self.lobby_timeout, self.loading_timeout, self.completed_timeout = lobby_timeout, loading_timeout, completed_timeout
        self.rooms, self.listener = {}, None
        self.retired = set()
        self.closing = False
        self._shutdown = None
        self.peers, self.tasks = set(), set()
        self.worker_cleanup = set()
        if (tls_context is None) != (admission is None):
            raise ValueError("TLS and authenticated admission must be configured together")
        self.tls_context, self.admission = tls_context, admission
        self.community = Community(self)
        if admission is not None:
            admission.activity_counts = self.activity_counts

    def activity_counts(self):
        # The live directory excludes bots and unauthenticated connections.
        # Count match workers in the same phases as the optional dashboard.
        return (len(self.community.directory_rows),
                sum(room.state in ('preparing', 'loading', 'running') for room in self.rooms.values()))

    def room_count(self):
        # A custom lobby reserves its capacity before it owns a match worker.
        # Public offers reserve one shared match before a worker exists; count
        # the offer once even after its room is installed. Finished worlds free
        # capacity while their players independently return from results.
        return (sum(lobby.mode != community_wire.PARTY for lobby in self.community.lobbies.values())
                + sum(offer.phase < public_wire.RESULTS for offer in self.community.public.offers.values())
                + sum(room.community_lobby is None and room.public_match is None for room in self.rooms.values()))

    async def start_custom_match(self, lobby):
        room = None
        try:
            if self.community.lobbies.get(lobby.id) is not lobby:
                return
            if set(lobby.assignments()) != set(lobby.human_slots) or any(self.community.sessions[p].peer.closed for p in lobby.members):
                self.community.cancel_start(lobby, 'player left before match setup')
                return
            name = 'custom_' + lobby.id
            p.require(name not in self.rooms, 'custom match room already exists')
            humans = {slot: self.community.sessions[profile].peer for slot, profile in lobby.assignments().items()}
            command_modes = {getattr(peer, 'command_scheduling', False) for peer in humans.values()}
            p.require(len(command_modes) == 1, 'mixed experimental command scheduling peers cannot start')
            bots = []
            if lobby.mode == 5:
                from .bot_catalog import opposing_target
                names = {peer.name for peer in humans.values()}
                for slot in (1, 3):
                    target = community_wire.BOT_TARGETS[lobby.difficulties[slot]]
                    if target is None:
                        target = opposing_target(humans, slot)
                    choice = self.bot_catalog.choose(5, excluded_names=names, target=target)
                    names.add(choice.name)
                    bots.append(BotSeat(slot, choice.profile, choice.name, choice.deck.units, choice, target))
            room = Room(self, name, community_lobby=lobby.id, mode=lobby.mode, bots=bots, map_id=lobby.map_id,
                        feedback_peers=humans, command_scheduling=command_modes == {True})
            self.rooms[name] = room
            lobby.room = room
            for slot, profile in lobby.assignments().items():
                session = self.community.sessions[profile]
                peer = session.peer
                p.require(peer.room is None, 'previous match has not been released')
                peer.next_input, peer.joined_army = 0, False
                await room.join(peer, slot, profile, peer.name, deck=tuple(session.deck), cosmetics=session.cosmetics)
                room.ready.add(slot)
            room.lobby_state()
            await room.prepare_match()
            if room.state == 'loading' and self.community.lobbies.get(lobby.id) is lobby:
                lobby.match_id = room.match_id
                self.community.publish_lobby(lobby)
        except BaseException as error:
            if room:
                await room.finish('custom match setup failed', aborted=True)
            if not isinstance(error, Exception):
                raise
            self.audit('custom_match_setup_error', lobby=lobby.id, **failure_fields(error))
            if room is None and self.community.lobbies.get(lobby.id) is lobby:
                self.community.cancel_start(lobby, 'custom match setup failed')

    async def start(self, host="127.0.0.1", port=47623):
        if self.tls_context is not None:
            from .tls_transport import start_tls_server
            self.listener = await start_tls_server(self.handle, host, port, self.tls_context,
                                                  stream_limit=p.MAX_BODY, backlog=64, proxy_v1=self.relay_proxy_v1)
        else:
            try:
                loopback = ipaddress.ip_address(host).is_loopback
            except ValueError:
                loopback = False
            if not loopback:
                raise ValueError("Plaintext development listeners require a numeric loopback address; configure TLS and credentials for remote hosts")
            self.listener = await asyncio.start_server(self.handle, host, port, limit=p.MAX_BODY + 4)
        address = self.listener.sockets[0].getsockname()
        self.community.start()
        self.audit("server_started", host=address[0], port=address[1], original_sha256=p.BUILD_SHA,
                   simulation_sha256=p.SIM_SHA, protocol=p.VERSION,
                   transport="tls-auth" if self.admission else "loopback-development",
                   input_window=self.input_window, community_protocol=community_wire.VERSION)
        return address

    async def handle(self, reader, writer):
        task = asyncio.current_task()
        self.tasks.add(task)
        peer = Peer(self, reader, writer)
        sender = asyncio.create_task(peer.write_loop())
        try:
            p.require(not self.closing and len(self.peers) < min(community_wire.MAX_PLAYERS, self.max_rooms * 4 + 8), "connection limit")
            self.peers.add(peer)
            authenticated_id = await self.admission.authenticate(reader, writer) if self.admission else None
            hello_started = (time.perf_counter() if authenticated_id is not None and
                             writer.get_extra_info('ssl_object') is not None else None)
            async with asyncio.timeout(5):
                kind, payload = await p.receive(reader)
                if kind == player_host.CAPABLE:
                    p.require(payload == player_host.VERSION, 'incompatible player host')
                    peer.can_host = self.player_hosting
                    kind, payload = await p.receive(reader)
            if self.player_hosting:
                p.require(kind == community_wire.HELLO, 'community hello required')
            hello_received = time.perf_counter() if hello_started is not None else None
            p.require(kind in (p.HELLO, community_wire.HELLO), "dedicated protocol3 or community hello required")
            is_community = kind == community_wire.HELLO
            if is_community:
                profile_id, name = community_wire.decode_hello(payload)
                peer.community_version = community_wire.hello_version(payload)
            else:
                slot, profile_id, name, room_name = p.decode_hello(payload)
            revision, package = p.client_release(payload[2:] if is_community else payload)
            peer.client_revision = revision
            if package != p.PACKAGE_VERSION or revision < self.minimum_client_revision:
                from .client_compatibility import rejection
                self.audit('client_update_required', connection=peer.connection,
                           client_revision=revision, minimum_client_revision=self.minimum_client_revision,
                           client_package=package, server_package=p.PACKAGE_VERSION)
                message = self.client_update_message
                if package != p.PACKAGE_VERSION:
                    message = (f"Server {p.PACKAGE_VERSION} / Client {package or 'unversioned'}\n"
                               "Install the same release on both PCs.")
                peer.close(rejection(self.minimum_client_revision, message))
                return
            p.require(not self.closing, "server stopped")
            if authenticated_id is not None and profile_id != authenticated_id:
                raise AdmissionError("identity_mismatch")
            p.require(all(other is peer or other.closed or other.profile_id != profile_id for other in self.peers),
                      "profile already connected")
            if hello_started is not None:
                peer.feedback_ms = feedback_sample((hello_received - hello_started) * 1000)
                peer.authenticated_tls = True
            peer.profile_id = profile_id  # Reserve identity across asynchronous profile I/O.
            if is_community:
                await self.community.register(peer, profile_id, name)
            else:
                room = self.rooms.get(room_name)
                if room is None:
                    p.require(self.room_count() < self.max_rooms, "room capacity reached")
                    room = self.rooms[room_name] = Room(self, room_name)
                p.require(room.community_lobby is None and room.public_match is None,
                          'managed rooms require an accepted invitation or public ticket')
                await room.join(peer, slot, profile_id, name)
            if self.monitor is not None and not peer.closed:
                self.monitor.connect(peer)
            ladder = peer.community and revision >= community_wire.LADDER_REVISION
            if ladder and not peer.closed:
                peer.send(community_wire.LADDER_OFFER)
            if (peer.community and revision >= community_wire.TEAM_REVISION and not peer.closed
                    and 5 in self.templates and self.ai_factory and self.bot_catalog):
                peer.send(community_wire.COOP_AVAILABLE)
            if peer.authenticated_tls and revision >= p.LATENCY_CLIENT_REVISION and not peer.closed and not peer.outgoing.full():
                peer.send(p.LATENCY_AVAILABLE)
                peer.latency_available = True
            while not peer.closed:
                kind, payload = await p.receive(reader)
                if kind == player_host.REPORT:
                    if peer.retired_host and payload.startswith(peer.retired_host):
                        continue  # In-flight reports from a cancelled room.
                    p.require(peer.host_job is not None, 'unassigned host report')
                    peer.host_job.receive(payload)
                elif kind == community_wire.LADDER_REPORT and ladder:
                    peer.reported_rating, peer.bot_target = community_wire.decode_ladder_report(payload)
                elif kind == p.LATENCY_PING:
                    peer.reply_to_latency_probe(payload)
                elif peer.community:
                    await self.community.handle(peer, kind, payload)
                else:
                    await peer.room.on_message(peer, kind, payload)
        except StatusReplied:
            # Setup exits before HELLO, registration or any profile access.
            return
        except AdmissionError as error:
            self.audit("authentication_failed", connection=peer.connection, category=error.category)
            peer.close("authentication failed")
        except (ValueError, KeyError) as error:
            reason=validation_reason(error,'invalid client request')
            self.audit("protocol_error", connection=peer.connection, slot=peer.slot, reason=reason, **failure_fields(error))
            peer.close(reason)
        except (asyncio.IncompleteReadError, OSError, asyncio.TimeoutError):
            peer.close("connection ended")
        except Exception as error:
            self.audit("connection_error", connection=peer.connection, **failure_fields(error))
            peer.close("server error; see server log")
        finally:
            if self.monitor is not None:
                self.monitor.disconnect(peer, self.closing)
            if peer.community:
                await self.community.disconnect(peer)
            elif peer.room:
                await peer.room.detach(peer, "player disconnected")
            peer.close()
            await sender
            self.peers.discard(peer)
            self.community.publish_presence()
            self.tasks.discard(task)

    async def close(self):
        if self._shutdown is None:
            self.closing = True
            self._shutdown = asyncio.create_task(self._close())
        try:
            await _await_owned(self._shutdown)
        except asyncio.CancelledError:
            # Cancellation before ProfileIO.close must not skip that drain or
            # release the host state lock while earlier shutdown awaits run.
            # Concurrent callers join this same complete cleanup operation.
            while not self._shutdown.done():
                try: await _await_owned(self._shutdown)
                except asyncio.CancelledError: pass
            self._shutdown.result()
            raise

    async def _close(self):
        if self.admission:
            self.admission.stop_accepting()
        if self.listener:
            self.listener.close()
        await self.community.close()
        rooms = list(set(self.rooms.values()) | self.retired)
        await asyncio.gather(*(room.finish("server stopped", aborted=True) for room in rooms))
        await asyncio.gather(*(room.task for room in rooms), return_exceptions=True)
        for peer in list(self.peers):
            peer.close("server stopped")
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)
        await asyncio.gather(*list(self.worker_cleanup), return_exceptions=True)
        await self.profile_io.close()
        if self.admission and not await self.admission.close():
            self.audit("authentication_shutdown_incomplete", remaining=len(self.admission.verifications))
        if self.listener:
            await self.listener.wait_closed()
        self.audit("server_stopped")


async def main(args):
    secure = (args.tls_cert, args.tls_key, args.credentials)
    if any(value is not None for value in secure) and not all(value is not None for value in secure):
        raise ValueError("Supply --tls-cert, --tls-key and --credentials together")
    context = admission = None
    if all(value is not None for value in secure):
        from .credentials import CredentialStore
        from .tls_transport import load_server_context
        context = load_server_context(args.tls_cert, args.tls_key)
        admission = AdmissionController(CredentialStore(args.credentials))
    from .assets import verify_assets
    verify_assets(args.assets)
    template = GameTemplate.load(args.template or args.assets / "map-1v1.pb.gz",
                                 catalog_path=args.assets / "unit-catalog.json",
                                 descriptors_path=args.assets / "descriptors")
    from .worker_client import SimulationWorker
    args.data.mkdir(parents=True, exist_ok=True)
    audit = Audit(args.data)
    profiles = ProfileStore(args.data / "profiles", template)
    server = DedicatedServer(template, profiles, audit=audit, data_dir=args.data,
                             audit_state=args.audit_state,
                             max_rooms=args.max_rooms, tls_context=context, admission=admission,
                             input_window=args.input_window,
                             sim_factory=lambda data: SimulationWorker.create(data, args.dll or args.assets / "Simulation.dll"))
    try:
        address = await server.start(args.host, args.port)
        print(f"Dedicated server listening on {address[0]}:{address[1]}; data {args.data}", flush=True)
        await server.listener.serve_forever()
    finally:
        await server.close()
        audit.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=47623)
    parser.add_argument("--assets", type=Path, default=ASSETS)
    parser.add_argument("--dll", type=Path, help="default: imported assets/Simulation.dll")
    parser.add_argument("--max-rooms", type=int, default=4)
    parser.add_argument("--input-window", type=int, choices=range(p.MIN_INPUT_WINDOW,p.MAX_INPUT_WINDOW+1),
                        default=p.DEFAULT_INPUT_WINDOW, help="server-selected queued input frames,2..12 (default6)")
    parser.add_argument("--template", type=Path, help="optional local map override")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--audit-state", action="store_true", help="save native snapshots once per second for client/server comparison")
    parser.add_argument("--tls-cert", type=Path, help="owner-supplied server certificate chain PEM")
    parser.add_argument("--tls-key", type=Path, help="owner-supplied server private key PEM; never pass key material")
    parser.add_argument("--credentials", type=Path, help="private owner-issued credential store directory")
    args = parser.parse_args()
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
