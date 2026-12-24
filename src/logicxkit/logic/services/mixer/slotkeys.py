"""Slot key bases. A project's plugin slots start at key 2 or at key 4, with its property
records (the 192-byte state, the `.cst` reference, ...) two keys higher in the second case.
Logic's re-save of a 2020 song moved every key from the slot base up by 2 (2026-09-05: slots
2, 3 -> 4, 5 and the state records 10, 12, 13 -> 12, 14, 15; sends at 0-2 unmoved) — that
song had a channel with three sends, so key 2 was a send and a slot at once. A project born
in Logic 12.3.1 also starts at base 2, carries no such collision, and Logic keeps it there
(a blank project, 2026-09-12). `rebase` applies the move; `needs_rebase` asks for it only on
the collision.

Every channel record also carries the base it was written with, as u16 at +28 — 2 or 4,
matching the slot keys. Left at 2 while the keys sit at 4,
Logic drops the plugin at slot 0 on any channel that also carries three sends; set to 4, the
same file keeps them (measured 2026-09-06). The count record holds it too, a u8 at +60: 2, 3 and 4 on Logic's
saves with one, two and three sends, and 4 on Logic 12.3.1's save of a song whose write had left it at 2
(`legacy-migrate-fixed-logic`). `rebase` sets both.
Logic's conversion also turns the u16 at +30 from 5 to 3 and moves property keys by 1 rather
than 2; both layouts load, and neither is touched here.

The base follows the sends: on every public Logic 12 and 13.0 save it is one past the most sends
any channel carries, never under 2 (`send-bus-1-logic` 2, `send-two-base-3-logic` 3,
`send-three-base-4-logic` 4). Logic 13.0's save of a project whose two sends had gone moved it back
from 3 to 2 — every slot and property key down one, the channel records' `+28` and the count
record's `+60` with them, a flag word off the keyed channel records
(`send-remove-ours-resave-13-0-logic`); `settle_base` makes that move. No Logic 12 save shows a
removal; two 12.3.1 projects written with the base lowered, from 3 and from 4 to 2, were opened and
saved by Logic 13.0 with the base and every keyed record as written
(`send-remove-12-ours-resave-13-0-logic`, `send-remove-three-ours-resave-13-0-logic`), so a 12.x
project is moved too. No save shows the base lowered from 4 to 3.
"""

from __future__ import annotations

import struct

from .channel_alloc import is_mixer_record
from .mixer import is_channel_count
from .slots import slot_index_base
from ..stream.stream import HEADER, KEY_OFF, NO_KEY, project_records, reassemble
from ..stream.keyflags import sync_key_flags, trim_key_flags
from .sends import is_send
from .transplant import property_key_base
from ..stream.validate import file_format, require_full_walk, require_valid

MODERN_BASE = 4
SLOT_SHIFT = {2: 2}                  # old slot base -> how far Logic moves slot keys
PROPERTY_SHIFT = {2: 2}              # ... and property keys (the same distance)
CHANNEL_BASE_AT = 28                 # the channel record's own copy of its slot base
COUNT_BASE_AT = 60                   # the count record's copy of it, a u8
LEAST_BASE = 2
BASE_LOWERED_ON = (2513, 2514)       # the formats whose lowered base a Logic save holds


def channel_bases(data: bytes) -> dict[int, int]:
    """slot base -> how many channel records carry it at +28."""
    out: dict[int, int] = {}
    for r in project_records(data):
        if is_mixer_record(r):
            base = struct.unpack_from("<H", r.raw, HEADER + CHANNEL_BASE_AT)[0]
            out[base] = out.get(base, 0) + 1
    return out


def needs_rebase(data: bytes) -> bool:
    """Only a base-2 project with a send at key 2 — three sends beside slots that start at 2 —
    is moved. A project born in Logic 12.3.1 sits at base 2 with no such collision and Logic
    keeps it there on re-save (a blank project, 2026-09-12); it undoes a rebase forced on it."""
    if slot_index_base(data) not in SLOT_SHIFT:
        return False
    return any(is_send(r) and r.key == 2 for r in project_records(data))


def rebase(data: bytes) -> tuple[bytes, dict]:
    """The project with its slot and property keys moved to Logic 12's layout -> ``(project,
    report)``; a project already there comes back unchanged."""
    base = slot_index_base(data)
    if base not in SLOT_SHIFT:
        return data, {"from": base, "to": base, "moved": 0}
    require_full_walk(data)
    prop = property_key_base(data)
    out, moved, marked = [], 0, 0
    for r in project_records(data):
        raw = r.raw
        if r.tag == b"UCuA" and r.key != 0xFFFF and r.key >= base and not is_send(r):
            shift = SLOT_SHIFT[base] if r.key < prop else PROPERTY_SHIFT[base]
            buf = bytearray(raw)
            struct.pack_into("<H", buf, KEY_OFF, r.key + shift)
            raw = bytes(buf)
            moved += 1
        elif is_mixer_record(r) and struct.unpack_from("<H", raw, HEADER + CHANNEL_BASE_AT)[0] == base:
            buf = bytearray(raw)
            struct.pack_into("<H", buf, HEADER + CHANNEL_BASE_AT, MODERN_BASE)
            raw = bytes(buf)
            marked += 1
        elif is_channel_count(r) and raw[HEADER + COUNT_BASE_AT] == base:
            buf = bytearray(raw)
            buf[HEADER + COUNT_BASE_AT] = MODERN_BASE
            raw = bytes(buf)
        out.append(raw)
    result = sync_key_flags(reassemble(data, out))
    require_valid(result)
    if slot_index_base(result) != MODERN_BASE:
        raise ValueError(f"rebase left the slot base at {slot_index_base(result)}")
    return result, {"from": base, "to": MODERN_BASE, "moved": moved, "channels": marked}


def base_for_sends(data: bytes) -> int:
    """The slot base Logic keeps for the project's sends: one past the most any channel carries,
    never under `LEAST_BASE`."""
    held: dict[int, int] = {}
    for r in project_records(data):
        if is_send(r):
            held[r.owner] = held.get(r.owner, 0) + 1
    return max(LEAST_BASE, max(held.values(), default=0) + 1)


def sends_unbroken(data: bytes) -> bool:
    """Whether every channel's sends sit on keys 0 upward with none skipped: where one is skipped the
    most sends and the highest send key part, and no save shows which the base follows."""
    keys: dict[int, list[int]] = {}
    for r in project_records(data):
        if is_send(r):
            keys.setdefault(r.owner, []).append(r.key)
    return all(sorted(held) == list(range(len(held))) for held in keys.values())


def settle_base(data: bytes) -> bytes:
    """After sends went from a 12.x or 13.0 project: every slot and property key down to the base the
    sends left need, the channel records' `+28` and the count record's `+60` with them, and the
    flag words of the channels whose keys moved trimmed. A slot keeps its index, which counts from
    the base. A project whose sends left skip a key (`sends_unbroken`), and any other project,
    comes back as it is."""
    base, want = slot_index_base(data), base_for_sends(data)
    if want >= base or file_format(data) not in BASE_LOWERED_ON or not sends_unbroken(data):
        return data
    by, out, lowered = base - want, [], set()
    for r in project_records(data):
        buf = bytearray(r.raw)
        if r.tag == b"UCuA" and r.key != NO_KEY and r.key >= base and not is_send(r):
            struct.pack_into("<H", buf, KEY_OFF, r.key - by)
            lowered.add(r.owner)
        elif is_mixer_record(r) and struct.unpack_from("<H", buf, HEADER + CHANNEL_BASE_AT)[0] == base:
            struct.pack_into("<H", buf, HEADER + CHANNEL_BASE_AT, want)
        elif is_channel_count(r) and buf[HEADER + COUNT_BASE_AT] == base:
            buf[HEADER + COUNT_BASE_AT] = want
        out.append(bytes(buf))
    result = trim_key_flags(sync_key_flags(reassemble(data, out)), by, lowered)
    require_valid(result)
    return result
