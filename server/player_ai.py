"""Frozen rule subset and strict bot-input boundary for a player-hosted room."""
import hashlib
import json
from pathlib import Path
import shutil
import struct

from . import protocol as p
from .ai_rules import SUPPORTED_AI_SHA256, validate_rules
from .game_data import decode_identity, encode_player_input
from .protobuf_wire import (field_bytes, field_packed_uint, field_uint, get_bytes, get_repeated_bytes, get_repeated_uint,
                            get_uint, parse_fields, replace_fields)
from .worker_ai import AISetup


def bootstrap(data, bots, book):
    needed = sorted({book.default_profile} | {bot.profile_id for bot in bots.values()})
    payload = bytearray(struct.pack('<IIB', len(data), book.default_profile, len(needed)))
    payload.extend(data)
    for profile in needed:
        rule = book.rules[profile]
        payload.extend(struct.pack('<II', profile, len(rule)))
        payload.extend(rule)
    return bytes(payload)


def prepare(payload, directory, plugins):
    """No remote filenames or DLLs. Only accept rules needed by this roster."""
    p.require(9 < len(payload) < p.MAX_BODY, 'bad AI bootstrap')
    size, default, count = struct.unpack_from('<IIB', payload)
    p.require(0 < size < len(payload) - 9 and 1 <= count <= 4 and default, 'bad AI header')
    data = payload[9:9+size]
    config = get_bytes(data, 1, required=True)
    armies = get_repeated_bytes(config, 2)
    bots = {}
    for army in armies:
        profile = decode_identity(get_bytes(army, 2, required=True))['ai_profile_id']
        if profile:
            bots[get_uint(army, 1)] = profile
    needed = set(bots.values()) | {default}
    p.require(bots and len(needed) == count, 'wrong AI rule count')
    offset = 9 + size
    entries = []
    root = Path(directory)
    for _ in range(count):
        p.require(offset + 8 <= len(payload), 'missing AI rule')
        profile, length = struct.unpack_from('<II', payload, offset)
        offset += 8
        p.require(profile in needed and 8 <= length <= len(payload) - offset, 'invalid AI record')
        needed.remove(profile)
        rule = payload[offset:offset+length]
        offset += length
        validate_rules(rule)
        name = f'ai-rules-{profile}.fb'
        (root/name).write_bytes(rule)
        entries.append(dict(profile=profile, file=name, bytes=len(rule), enabled=True,
                            mode=get_uint(config, 36), sha256=hashlib.sha256(rule).hexdigest()))
    p.require(offset == len(payload), 'trailing AI bytes')
    manifest = dict(schema=1, build=37822, format='Uncapped.Flatbuffers.Fuzzy',
                    default_profile=default, ai_dll_sha256=SUPPORTED_AI_SHA256, profiles=entries)
    (root/'ai-rules.json').write_text(json.dumps(manifest), encoding='utf8')
    shutil.copyfile(plugins/'aiprogram.dll', root/'aiprogram.dll')
    return data, AISetup(root, bots)


def validation_action(room, slot, action):
    # The native AI can omit the group type (e.g. ability 17). Recover it
    # only for validation from the pre-step owners. Preserve the exact original
    # bytes for simulation and replay, including protobuf default omissions.
    fields = parse_fields(action)
    if len(fields) != 1 or fields[0].number != 1:
        return action
    command = fields[0].value
    groups = []
    for group in get_repeated_bytes(command, 1):
        if not get_uint(group, 1):
            ids = get_repeated_uint(group, 3, max_values=4096)
            # A native group can span several types sharing an ability
            # (e.g. Stingers and Wasps using 88). Split only the validation
            # copy so _execute checks every type, deck and ability pairing.
            p.require(bool(ids), 'empty AI entity group')
            by_type = {}
            for entity_id in ids:
                owner = room.entity_history.get(entity_id)
                p.require(owner is not None, 'unknown AI entity')
                army, entity_type = owner
                p.require(army == room.validation.players[slot].army_id, 'wrong AI entity owner')
                by_type.setdefault(entity_type, []).append(entity_id)
            for entity_type, members in by_type.items():
                typed = replace_fields(group, {1: [field_uint(1, entity_type)],
                                               3: [field_packed_uint(3, members)]})
                groups.append(field_bytes(1, typed))
            continue
        groups.append(field_bytes(1, group))
    return field_bytes(1, replace_fields(command, {1: groups}))


def check_orders(room, frame, orders):
    """Rebuild canonical bot identities and check every action before broadcast."""
    p.require(orders.keys() == room.bots.keys(), 'unexpected AI seats')
    for slot, body in orders.items():
        room.validation.descriptors.validate(body, '.game_pb.InputActionsByPlayer')
        actions = get_repeated_bytes(body, 2)
        expected = encode_player_input(room.match.identities_by_slot[slot], actions)
        p.require(body == expected and len(actions) <= 129, 'invalid bot identity or command count')
        for i, action in enumerate(actions):
            fields = parse_fields(action)
            join = frame == 0 and i == 0
            p.require(len(fields) == 1 and fields[0].number in ((3,) if join else (1, 5)),
                      'invalid bot command')
            checked = validation_action(room, slot, action)
            p.require(room.validation._action(slot, checked) == checked, 'invalid bot action')
        p.require(frame or actions, 'missing bot join')
