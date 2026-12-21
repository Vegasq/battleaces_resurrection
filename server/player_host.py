"""One elected simulation on an existing authenticated community connection."""
import asyncio
import secrets
import struct
from collections import deque
import time

from . import protocol as p

CAPABLE, CREATE, STEP, REPORT, STOP = range(210, 215)
AI_CREATE = 215
VERSION = b'BA-player-host-2'
HEADER = struct.Struct('<16si')
GAME = struct.Struct('<BiIIQ')
ENTITY = struct.Struct('<III')
MAX_CHANGES = 16384
MAX_HISTORY = 500000


def elect(peers):
    eligible = [(peer.feedback_ms if peer.feedback_ms is not None else float('inf'), slot)
                for slot, peer in peers.items()
                if peer.can_host and not peer.closed and peer.host_job is None]
    p.require(eligible, 'no available player host')
    return min(eligible)[1]


class PlayerSimulation:
    pid = None

    def __init__(self, room):
        self.slot = elect(room.peers)
        self.peer = room.peers[self.slot]
        self.token = secrets.token_bytes(16)
        self.data = room.match.raw_game_data
        self.frame = -1
        self.room = room
        self.initial = None
        self.inflight = deque()
        self.history = room.entity_history
        self.alliances = set(room.template.alliances.values())
        self.peer.host_job = self
        room.event('player_host_selected', slot=self.slot)

    async def state(self, viewer, *, include_entities):
        self.initial = asyncio.get_running_loop().create_future()
        if self.room.bots:
            from .player_ai import bootstrap
            data = bootstrap(self.data, self.room.bots, self.room.server.bot_catalog.rules)
            self.peer.send(AI_CREATE, HEADER.pack(self.token, -1) + data)
        else:
            self.peer.send(CREATE, HEADER.pack(self.token, -1) + self.data)
        return await asyncio.wait_for(self.initial, 35)

    def can_submit(self):
        if self.inflight:
            p.require(time.monotonic() - self.inflight[0][1] < 4, 'player host stalled')
        return len(self.inflight) < 8

    def submit(self, frame, actions, kind, payload):
        # Submit up to eight ticks without waiting a network round trip per tick.
        # Withhold the canonical inputs from BOTH game clients until acknowledged.
        p.require(frame == self.frame + 1 and self.can_submit(), 'invalid host pipeline')
        self.frame = frame
        self.inflight.append((frame, time.monotonic(), kind, payload))
        self.peer.send(STEP, HEADER.pack(self.token, frame) + actions)

    def receive(self, payload):
        if self.room.state in ('closed', 'completed'):
            return
        initial = self.initial is not None and not self.initial.done()
        p.require(initial or self.inflight, 'unsolicited host report')
        frame = -1 if initial else self.inflight[0][0]
        p.require(payload.startswith(HEADER.pack(self.token, frame)), 'unexpected host report')
        orders = None
        if self.room.bots and not initial:
            from .worker_ai import unpack_inputs
            from .player_ai import check_orders
            p.require(len(payload) >= HEADER.size + 4, 'missing bot inputs')
            length, = struct.unpack_from('<I', payload, HEADER.size)
            start = HEADER.size + 4
            orders = unpack_inputs(payload[start:start+length])
            check_orders(self.room, frame, orders)
            payload = payload[:HEADER.size] + payload[start+length:]
        size = len(payload) - HEADER.size - GAME.size
        p.require(0 <= size <= MAX_CHANGES * ENTITY.size and not size % ENTITY.size and
                  len(self.history) + size // ENTITY.size <= MAX_HISTORY, 'invalid host ownership count')
        complete, end, winner, conceded, checksum = GAME.unpack_from(payload, HEADER.size)
        p.require(complete == 0 or (complete == 1 and 0 <= end <= frame and winner in self.alliances),
                  'invalid host outcome')
        records = [dict(id=i, army=a, type=t) for i, a, t in
                   ENTITY.iter_unpack(payload[HEADER.size + GAME.size:])]
        state = dict(entities=records, game_state=dict(
            complete=bool(complete), game_over_frame=end, winning_alliance=winner,
            army_conceded_flag=conceded, game_over_checksum=checksum))
        if initial:
            self.initial.set_result(state)
            return
        _, _, kind, body = self.inflight.popleft()
        if orders is not None:
            from . import public_protocol
            merged = {**body, **orders}
            if self.room.history:
                from .game_data import encode_frame
                actions = encode_frame(frame, merged)
                self.room.history.write(struct.pack('<I', len(actions)) + actions)
            body = public_protocol.frame(frame, merged)
        self.room.refresh_native_state(state)
        self.room.broadcast(kind, body)
        if complete and self.room.result is None:
            self.room.result = state['game_state']
            self.room.result_frame = frame
            self.room.event('player_game_over', result=self.room.result)

    async def close(self):
        if self.peer.host_job is self:
            self.peer.host_job = None
            self.peer.retired_host = self.token
            if self.initial is not None:
                self.initial.cancel()
            if not self.peer.closed:
                try:
                    self.peer.send(STOP, self.token)
                except p.ProtocolError:
                    self.peer.close('host output stalled')


class PlayerWorker:
    """Launcher side. The network never supplies a path, executable or worker options."""
    def __init__(self, factory, ai_factory=None):
        self.ai_factory = ai_factory
        self.ai = False
        self.factory = factory
        self.worker = None
        self.owners = {}
        self.token = None

    async def handle(self, kind, payload):
        if kind == STOP:
            p.require(payload == self.token, 'wrong host stop')
            await self.close()
            return
        p.require(len(payload) > HEADER.size, 'short host request')
        token, frame = HEADER.unpack_from(payload)
        body = payload[HEADER.size:]
        orders = None
        if kind in (CREATE, AI_CREATE):
            p.require(self.worker is None and frame == -1, 'invalid host create')
            self.token = token
            self.ai = kind == AI_CREATE
            if self.ai:
                p.require(self.ai_factory is not None, 'no native AI support')
                self.worker = await self.ai_factory(body)
            else:
                self.worker = await self.factory(body)
            state = await self.worker.state(31, mode='ownership')
        else:
            p.require(kind == STEP and self.worker is not None and token == self.token and
                      frame == self.worker.frame + 1, 'invalid host step')
            if self.ai:
                from .worker_ai import pack_inputs, unpack_inputs
                from .game_data import encode_frame
                humans = unpack_inputs(body)
                bots = await self.worker.bot_inputs(frame)
                p.require(humans.keys().isdisjoint(bots), 'overlapping seats')
                body = encode_frame(frame, {**humans, **bots})
                orders = pack_inputs(bots)
            step = await self.worker.process_frame(body, dt_ms=50)
            p.require(step.frame == frame, 'host frame mismatch')
            state = step.state
        game = state['game_state']
        result = bytearray(payload[:HEADER.size])
        if orders is not None:
            result.extend(struct.pack('<I', len(orders)))
            result.extend(orders)
        result.extend(GAME.pack(game['complete'], game['game_over_frame'], game['winning_alliance'],
                                game['army_conceded_flag'], game['game_over_checksum']))
        # The coordinator retains last-known owners of dead units for in-flight inputs.
        for item in state['ownership']:
            key, value = item['id'], (item['army'], item['type'])
            if self.owners.get(key) != value:
                self.owners[key] = value
                result.extend(ENTITY.pack(key, *value))
        return p.encode(REPORT, result)

    async def close(self):
        worker, self.worker = self.worker, None
        self.token = None
        self.owners.clear()
        if worker:
            await worker.close()
