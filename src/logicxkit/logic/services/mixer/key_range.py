"""The slot key range: where the `.cst` reference sits above the slots the mixer shows, and the move
of every channel's satellites that keeps it there when a chain grows or shrinks (the logic README,
"The slot key range grows")."""

from __future__ import annotations

import struct

from ..stream.keyflags import sync_key_flags, trim_key_flags
from ..stream.recbuild import with_key
from ..stream.stream import HEADER, NO_KEY, project_records, reassemble
from .binding import channels
from .shown import LEAST_SHOWN, MOST_SHOWN, chains_need, needed_shown, show_slots, shown_slots
from .slot_identity import KIND_AT, MIDI_KIND
from .slots import carries_reference, is_plugin_slot


def headroom(data: bytes, first: int, base: int) -> int:
    """Keys between the project's highest slot key, an instrument counted, and the reference, measured from the
    input: the MIDI effects past the first on the channel with the most sit in them and are not counted. Never
    under 3."""
    keys, midi = [], {}
    for r in project_records(data):
        if is_plugin_slot(r, base, first):
            keys.append(r.key)
        elif r.tag == b"UCuA" and first <= r.key < base and len(r.raw) - HEADER > KIND_AT + 2 \
                and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND:
            midi[r.owner] = midi.get(r.owner, 0) + 1
    taken = max(0, max(midi.values(), default=0) - 1)
    return max(3, base - max(keys) - taken) if keys else 3


def _is_midi(r, index_base: int, base: int) -> bool:
    return (r.tag == b"UCuA" and index_base <= r.key < base and len(r.raw) - HEADER > KIND_AT + 2
            and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND)


def _from_highest(data: bytes, ends: dict[int, int], index_base: int, base: int) -> int:
    """The headroom kept once the chains pass the project's highest slot key; nothing moves below it."""
    highest = max((r.key for r in project_records(data) if is_plugin_slot(r, base, index_base)), default=None)
    last = max(ends.values())
    if highest is not None and last <= highest:
        return 0
    return max(0, last + headroom(data, index_base, base) - base)


def growth(data: bytes, ends: dict[int, int], index_base: int, base: int) -> int:
    """Keys the range moves up for chains of ``ends``'s owners ending at those keys, the rest as they stand: as many
    as the slots shown rise, an instrument not counted. With a strip or patch at the reference's key Logic's saves
    hold the lowest record of the reference's block two keys past the last slot shown, whichever chain is the highest
    (`strip-reference-chains-resave-logic`, `midi-import-resave-logic`), and the block keeps the place the input
    gives it; with a MIDI effect as well, one save (`drummer-20-acoustic-13-0-logic`), the distance from the highest
    slot key is kept, an instrument counted. Without a strip or patch Logic keeps one key between the last slot shown
    and the reference (every such public save at the count with no MIDI effect: `instrument-fx-chromaglow-logic-13-0-1`,
    fifteen shown for fifteen effects in `stockfx-dist-mono-13-0`), or one past the last MIDI effect where that is
    higher (`instrument-fx-three-midi-logic-13-0-1`), held by a MIDI effect at the key under it
    (`instrument-fx-two-midi-one-audio-logic-13-0-1`)."""
    records = project_records(data)
    referenced = carries_reference(data)
    if referenced and any(_is_midi(r, index_base, base) for r in records):
        return _from_highest(data, ends, index_base, base)
    highest: dict[int, int] = {}
    for r in records:
        if is_plugin_slot(r, base, index_base):
            highest[r.owner] = max(highest.get(r.owner, 0), r.key)
    before = max(min(shown_slots(data), MOST_SHOWN), chains_need(data, index_base, base))
    after = max(before, min(max(needed_shown(data, {**highest, **ends}, index_base), LEAST_SHOWN), MOST_SHOWN))
    clear = 0
    for owner, last in ends.items():
        movers = [r.key for r in records if r.owner == owner and r.tag == b"UCuA" and r.key != NO_KEY
                  and r.key >= base - 2 and not is_plugin_slot(r, base, index_base)]
        if movers:
            clear = max(clear, last - min(movers) + 1)
    held_by_midi = any(r.tag == b"UCuA" and r.key == base - 1 and len(r.raw) - HEADER > KIND_AT + 2
                       and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND for r in records)
    kept = 0 if held_by_midi else after - before
    return max(0, kept, 0 if referenced else index_base + after + 1 - base, clear)


def refuse_past_fifteenth(data: bytes, ends: dict[int, int], index_base: int) -> None:
    """Refuse a chain of ``ends``'s owners past the fifteenth audio effect slot (slot 16 on an `Inst` channel,
    whose slot 1 is its instrument)."""
    labels = {o: c.label for o, c in channels(data).items()}
    for owner, last in ends.items():
        inst = labels.get(owner, "").startswith("Inst ")
        if last - index_base + 1 > MOST_SHOWN + inst:
            raise ValueError(f"slot {last - index_base + 1} is past the fifteen audio effect slots a channel has"
                             + ("; an instrument channel's are slots 2 to 16" if inst else ""))


def refuse_reaching_midi(data: bytes, ends: dict[int, int], index_base: int, base: int) -> None:
    """Refuse chains of ``ends``'s owners that would reach one of their channel's MIDI effects below the two keys
    under the reference, which the range does not move: Logic starts a channel's MIDI effects at the key after the
    last slot shown (every public save carrying one), so a slot there would sit on or past one."""
    labels = {o: c.label for o, c in channels(data).items()}
    for owner, last in ends.items():
        midi = [r.key for r in project_records(data) if r.owner == owner and r.tag == b"UCuA"
                and index_base <= r.key < base - 2 and len(r.raw) - HEADER > KIND_AT + 2
                and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND]
        if midi and last >= min(midi):
            raise ValueError(f"{labels.get(owner, owner)}: slot {last - index_base + 1} would land on or past one "
                             "of the channel's MIDI effects, which this write does not move")


def grow_range(data: bytes, base: int, by: int, index_base: int) -> bytes:
    """Every channel satellite from two keys under the reference at ``base`` moved up ``by``
    keys, on every channel: the records under the reference, the reference, the archives. A
    plug-in slot there stays: Logic's own save of an instrument with one effect puts the effect
    two keys under the reference (`instrument-es2-over-chromaglow-logic-13-0-1`)."""
    owners = set(channels(data))
    out = [with_key(r.raw, r.key + by) if r.tag == b"UCuA" and r.owner in owners and r.key >= base - 2
           and not is_plugin_slot(r, base, index_base) else r.raw for r in project_records(data)]
    return reassemble(data, out)


def at_rest(data: bytes, index_base: int, base: int) -> bool:
    """Whether the project's shown-slot count is the one its chains need — the layout Logic writes
    — and no channel carries a MIDI effect, whose keys sit in the range `settle_range` moves."""
    midi = any(_is_midi(r, index_base, base) for r in project_records(data))
    return not midi and shown_slots(data) == chains_need(data, index_base, base)


def settle_range(data: bytes, index_base: int, base: int) -> bytes:
    """After a chain got shorter in a project that was `at_rest`: the shown-slot count lowered to
    what the chains left need, every channel's satellites from two keys under the reference moved
    down by as many keys, and those channels' flag words trimmed to match — what Logic's save
    of a removal does on 12.3.1 and 13.0 alike (`addplugin-remove-logic`,
    `remove-plugin-ours-resave-13-0-logic`). Nothing moves when a record would land on a key its
    owner holds."""
    needed = chains_need(data, index_base, base)
    by = shown_slots(data) - needed
    if by <= 0:
        return data
    owners = set(channels(data))
    records = project_records(data)
    moving = [r.tag == b"UCuA" and r.owner in owners and r.key != NO_KEY and r.key >= base - 2
              and not is_plugin_slot(r, base, index_base) for r in records]
    held = {(r.owner, r.key) for r, moves in zip(records, moving, strict=True) if r.tag == b"UCuA" and not moves}
    if any((r.owner, r.key - by) in held or r.key - by < index_base
           for r, moves in zip(records, moving, strict=True) if moves):
        return data
    moved = reassemble(data, [with_key(r.raw, r.key - by) if moves else r.raw
                              for r, moves in zip(records, moving, strict=True)])
    lowered = {r.owner for r, moves in zip(records, moving, strict=True) if moves}
    return trim_key_flags(sync_key_flags(show_slots(moved, needed, lower=True)), by, lowered)
