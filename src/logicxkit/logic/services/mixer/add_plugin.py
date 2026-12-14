"""One donor slot into a channel at a chosen slot, the slots from there moved down a key.

A slot is its mixer position, from 1 with empty slots counted: key minus the slot base, plus
one — payload +6 holds the index, and automation names the insert by the same number. Keys run
up to the channel's `.cst` reference key, moved up when a chain grows past it. A moved slot keeps
every other byte, and its Smart Control mappings and automation lanes move with it. An
instrument channel's slot 1 is its instrument, which keeps the width it was saved at: the channel's
input byte follows it, and its width too when no effect comes after. The donor goes through
`insert._stamp`: owner, key, index, width for Logic's own effects, an instance id at measured
offsets, bypass.
"""

from __future__ import annotations

import struct

from .chain_width import fed_mono, kept_stereo, mono_effect, widens, width_at
from .channel_width import follow_chain, with_channel_io
from .insert import _stamp, insert_slots
from .mixer import channel_formats
from .slot_identity import slot_header
from .slot_width import MONO, STEREO, slot_format
from .slots import SLOT_INDEX_AT, slot_index_base
from ..stream.stream import HEADER, VER_OFF, project_records, reassemble
from ..stream.keyflags import sync_key_flags
from ..stream.recbuild import with_key
from .sidechain import SideChain, with_side_chain
from .key_range import grow_range, growth, refuse_past_fifteenth, refuse_reaching_midi
from .shown import MOST_SHOWN, needed_shown, show_slots, shown_slots
from .slots import archive_index, is_plugin_slot, property_key_base
from .smart_controls import shift_mapping_slots
from .insert_lanes import move_lanes
from .plugins import is_instrument_plugin
from .transplant import channel_slots, is_audio, is_instrument_channel, refuse_width, slot_class_version
from ..stream.validate import require_full_walk, require_valid


def add_plugin(data: bytes, owner: int, donor: bytes, *, at: int | None = None,
               id_offsets: tuple[int, ...] = (), type_id: int | None = None,
               bypass: bool = False, force: bool = False,
               settings: dict[str, float | str] | None = None, table=None,
               side_chain: SideChain | None = None, keep_range: bool = False) -> tuple[bytes, dict]:
    """``donor`` onto ``owner`` at 1-based slot ``at`` (the end without) -> ``(project, report)``.

    ``settings`` names parameters to dial on the way in, by ``table`` (`plugin_params.Table`);
    ``side_chain`` is the source the slot listens to (`sidechain.resolve`), none without — a
    donor's own names a channel of the project it came from. Refuses a donor of another class
    version and, on an audio channel, a third-party donor of the other width; ``force`` writes
    anyway. One of Logic's effects takes the chain's width at its slot (`chain_width.width_at`), and
    the channel record follows a chain the add turns stereo (`channel_width.follow_chain`); a Mono →
    Stereo plug-in ahead of one of Logic's mono effects, or of another, is refused: Logic's slot menu
    lists none there (`monochain-fuzzwah-slot4-13-0-logic`). ``keep_range`` leaves the key range and
    the shown-slot count as they stand, for a slot emptied for this plug-in.
    """
    require_full_walk(data)
    if settings:
        from .plugin_params import set_by_name
        if table is None:
            raise ValueError("settings need the plug-in's parameter table")
        donor = donor[:HEADER] + set_by_name(table, donor[HEADER:], settings)
    first, base = slot_index_base(data), property_key_base(data)
    existing = channel_slots(data, owner)
    key = _key_for(data, owner, donor, existing, at, first)
    position = key - first + 1
    width = channel_formats(data).get(owner)
    at_slot = width_at(data, owner, key) if is_audio(data, owner) else None
    own = slot_format(donor)
    if is_instrument_plugin(donor[HEADER:]) and own in (MONO, STEREO):
        # as Logic's own load from the slot menu: the channel's input is the instrument's, and
        # with no effect after it so is its width; a chain keeps its own
        alone = not any(r.key != key for r in existing)
        data = with_channel_io(data, owner, stereo_input=own == STEREO, output=own if alone else None)
        existing, width = channel_slots(data, owner), own if alone else None
    # an empty slot takes the plug-in as it is; an occupied one moves down with everything after it
    moved = [(r.key, r.key + 1) for r in existing if r.key >= key] if any(r.key == key for r in existing) else []
    if not force:
        _refuse(data, owner, donor, width=width)
    last = max([key] + [new for _old, new in moved])
    end = max([last] + [r.key for r in existing])
    refuse_past_fifteenth(data, {owner: end}, first)
    refuse_reaching_midi(data, {owner: end}, first, base)
    grown = 0 if keep_range else growth(data, {owner: end}, first, base)
    if grown:
        data = grow_range(data, base, grown, first)
        base += grown
    if not keep_range:
        data = show_slots(data, min(needed_shown(data, {owner: last}, first), MOST_SHOWN))
        if shown_slots(data) > MOST_SHOWN:
            data = show_slots(data, MOST_SHOWN, lower=True)
    report = {"key": key, "position": position, "moved": moved, "width": width, "grown": grown,
              "ids": "stamped" if id_offsets else "verbatim", "slots": len(existing) + 1,
              "side_chain": side_chain.label if side_chain else None, "lanes_moved": 0, "channel_width": None}
    donor = with_side_chain(donor, side_chain)
    if not existing:
        entry = (donor, key, None, None, None, id_offsets, type_id, bypass, None)
        out = insert_slots(data, {owner: [entry]}, grow=False, keep_shown=keep_range)
        out, report["channel_width"] = follow_chain(data, out, owner)
        return out, report

    try:
        stamped = _stamp(donor, owner, key, None, None, f"{owner}:{key}", fmt=at_slot or width,
                         id_offsets=id_offsets, type_id=type_id, bypass=bypass, index_base=first)
    except ValueError as e:
        if at_slot in (None, width):
            raise
        raise ValueError(f"slot {position} is ahead of the channel's Mono → Stereo plug-in, where the chain is "
                         f"mono: {e}") from None
    if widens(stamped) and owner in fed_mono(project_records(data)):
        late = [str(r.key - first + 1) for r in existing if r.key >= key and mono_effect(r.raw)]
        if late:
            raise ValueError(f"a Mono → Stereo plug-in in slot {position} would have the mono effect(s) now in "
                             f"slot(s) {', '.join(late)} after it; it goes after the channel's mono effects")
        second = [r.key - first + 1 for r in existing if r.key >= key and widens(r.raw) and not kept_stereo(r.raw)]
        if second:
            raise ValueError(f"a Mono → Stereo plug-in in slot {position} would be ahead of the one now in slot "
                             f"{second[0]}, which takes one channel")
    shifted = dict(moved)
    run = [raw for _k, raw in sorted([(shifted.get(r.key, r.key), _rekey(r.raw, shifted[r.key], first)
                                        if r.key in shifted else r.raw) for r in existing] + [(key, stamped)])]
    records = project_records(data)
    old = {i for i, r in enumerate(records) if r.owner == owner and is_plugin_slot(r, base, first)}
    kept = []
    for i, r in enumerate(records):
        if i in old:
            continue
        if moved and r.owner == owner and archive_index(r.raw) == 1:
            kept.append(shift_mapping_slots(r.raw, from_index=key - first, by=1))
            continue
        kept.append(r.raw)
    start = min(old)
    out = sync_key_flags(reassemble(data, kept[:start] + run + kept[start:]))
    if moved:
        out, counts = move_lanes(out, owner, {k - first + 1: new - first + 1 for k, new in moved})
        report["lanes_moved"] = counts["moved"]
    out, report["channel_width"] = follow_chain(data, out, owner)
    require_valid(out)
    return out, report


def _key_for(data: bytes, owner: int, donor: bytes, existing, at: int | None, first: int) -> int:
    """The key the donor goes to: slot ``at``, else after the last slot. An instrument channel's
    slot 1 is its instrument's, and an instrument goes nowhere else."""
    inst_channel = is_instrument_channel(data, owner)
    instrument = is_instrument_plugin(donor[HEADER:])
    head = slot_header(donor[HEADER:])
    if head is not None and head.midi:
        raise ValueError("a MIDI effect goes into a channel's MIDI FX slots, which are not audio effect slots; "
                         "this command writes instruments and audio effects")
    if instrument and not inst_channel:
        raise ValueError("an instrument goes into an instrument channel's slot 1, not into an audio effect slot")
    if instrument:
        if at not in (None, 1):
            raise ValueError(f"an instrument goes into slot 1 of an instrument channel, not slot {at}")
        if any(r.key == first for r in existing):
            raise ValueError("slot 1 already holds this channel's instrument; replace-plugin --at 1 swaps it")
        return first
    if at is not None:
        if at < 1:
            raise ValueError(f"slot {at} does not exist; slots count from 1")
        if at == 1 and inst_channel:
            raise ValueError("slot 1 of an instrument channel is its instrument; its first audio effect slot is 2")
        return first + at - 1
    key = existing[-1].key + 1 if existing else first
    return max(key, first + 1) if inst_channel else key


def _refuse(data: bytes, owner: int, donor: bytes, *, width: int | None) -> None:
    version, donor_version = slot_class_version(data), struct.unpack_from("<H", donor, VER_OFF)[0]
    if version is not None and donor_version != version:
        raise ValueError(
            f"the donor is v{donor_version} and this project writes v{version}: a record cannot be "
            "legalised across class versions. Pass --force to write anyway.")
    if is_audio(data, owner):
        refuse_width([donor], width)


def _rekey(raw: bytes, key: int, first: int) -> bytes:
    buf = bytearray(with_key(raw, key))
    buf[HEADER + SLOT_INDEX_AT] = key - first
    return bytes(buf)
