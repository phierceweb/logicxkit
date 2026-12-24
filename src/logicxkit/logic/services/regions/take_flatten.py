"""A take folder flattened: the lane that plays becomes ordinary regions on the folder's track, as Logic 13.0.1's own
Flatten leaves them (`takes-a04-comp-13-0-1-logic` to `takes-a05-flatten-13-0-1-logic`, a comp of three pieces, and
`takes-a06-row-packed-13-0-1-logic` to `takes-a07-row-flatten-13-0-1-logic`, a lane of two whole regions; 2026-12-23).
The folder's layout is `take_folders.py`'s.

    song `qSvE`      the folder's entry goes; each entry of the lane goes in ahead of any at its tick, with `+4` counted
                     in the song, `+20` the track's row and `+15` 0x20, plus 0x80 (selected) when the folder had it
    the folder       its `qeSM`, rows and `qSvE` go, and its slot's registry pair is zeroed in both runs
    `gnoS` +232      0 where it named the folder's slot, and so the song `qeSM`'s u32 107 bytes before its end
    the track's row  +40 bit 0x10, set on the rows that hold a folder, is cleared with the last one
    `gRuA`           the lane's: the name `<folder>: <lane>`, +5 bit 0x04, +42 the time, the u32s 27 and 23 bytes before
                     the end 0. The other lanes': they stay with no entry, +0 0 (1 on every record an entry names),
                     +5 bit 0x02 clear, +42 the time, the two u32s 0

A lane row's `+0` low byte is 6 on a comp, 1 on a take. A comp's pieces take its name; a take's take its last region's
name and a space; a recorded take, whose region has the folder's name, is `Take N` and a space, N counted here from
the last take lane up, which one song's folders bear out and no flatten of Logic's has shown.

Logic also gives a comp's pieces an empty automation sequence each; a region without one is as common, and Logic keeps
it so when it saves our cuts (`writers-a01-strip-silence-ours-resave-logic`), so none is made here.
"""

from __future__ import annotations

import struct

from .audio_regions import REGION_TAG, entry_pair, region_key
from .audio_write import ENTRY_SELECTED_AT, REGION_TIME_AT, SELECTED, _uuid_time
from .region_entry import _chunks, _record_with_name
from .regions import ENTRY, TRACK_ROW_AT, song_container
from .take_folders import FOLDER_ENTRY, TakeFolder, _lane_rows, read_take_folders
from ..arrange.tracklist import arrange_run, row_object
from ..midi.midi import ENTRY_FLAGS_AT, ENTRY_MUTE_AT, ENTRY_SLOT_AT, ENTRY_TICK_AT, LOOP_BIT, MUTE_BIT, REGION_BAR_ONE
from ..song.signature import meter
from ..stream.integrity_regions import NO_SLOT, RegionKey, entry_key
from ..stream.recbuild import fresh_uuid, rec
from ..stream.registry import GNOS_TAG, register_slot
from ..stream.sequence import sequences, triple_by_slot
from ..stream.stream import HEADER, project_records, reassemble
from ..stream.validate import require_valid

COMP_LANE = 6
ROW_FLAGS_AT, HOLDS_FOLDER = 40, 0x10
GNOS_FOLDER_AT, SONG_FOLDER_FROM_END = 232, 107
EDITED = 0x20
REGION_PLACED_AT, REGION_FLAGS_AT, REGION_MUTED, REGION_TAKE_NAMED = 0, 5, 0x02, 0x04
REGION_TAKE_FROM_END, REGION_TAKE_END = 27, 19


def lane_name(folder: TakeFolder, rows: list[bytes]) -> str:
    """The name Logic gives the regions of the lane that plays. ``rows``: the folder's lane rows."""
    kinds = [raw[HEADER] for raw in rows]
    number, last = folder.playing.number, folder.playing.regions[-1].name
    if kinds[number - 1] == COMP_LANE:
        return f"{folder.name}: {last}"
    if last == folder.name:
        last = f"Take {sum(kind != COMP_LANE for kind in kinds[number - 1:])}"
    return f"{folder.name}: {last} "


def _require_flattenable(folder: TakeFolder, entry: bytes, held: list[bytes], bar: float) -> None:
    where = f"the take folder {folder.name!r} on {folder.track!r} at bar {bar:g}"
    lane = folder.playing
    if lane is None:
        raise ValueError(f"{where} has no single lane marked as playing; choose a take or a comp in Logic first")
    if any(each.unread for each in folder.lanes):
        raise ValueError(f"{where} holds takes that are not audio, or whose region record is missing; flatten it in Logic")
    if not lane.regions:
        raise ValueError(f"{where} plays an empty lane; choose a take or a comp in Logic first")
    if entry[ENTRY_MUTE_AT] & MUTE_BIT or entry[ENTRY_FLAGS_AT] & LOOP_BIT:
        raise ValueError(f"{where} is muted or looped, and what Logic's Flatten does with one is not measured; flatten it in Logic")
    if any(len(chunk) > ENTRY or struct.unpack_from("<I", chunk, ENTRY_SLOT_AT)[0] != NO_SLOT for chunk in held):
        raise ValueError(f"{where} holds a take with flex markers or automation of its own; flatten it in Logic")


def _on_track(chunk: bytes, folder: TakeFolder, start: int, selected: int) -> bytes:
    """A lane's entry as the song container places it; ``start``: the folder entry's own tick."""
    e = bytearray(chunk)
    struct.pack_into("<I", e, ENTRY_TICK_AT, struct.unpack_from("<I", chunk, ENTRY_TICK_AT)[0] - REGION_BAR_ONE + start)
    struct.pack_into("<H", e, TRACK_ROW_AT, folder.row)
    e[ENTRY_SELECTED_AT] = EDITED | selected
    return bytes(e)


def _region_record(raw: bytes, name: str | None, now: bytes) -> bytes:
    """A take's region record after the flatten: named ``name`` where the lane plays, left behind where None."""
    new = bytearray(raw)
    if name is None:
        new[HEADER + REGION_PLACED_AT] = 0
        new[HEADER + REGION_FLAGS_AT] &= ~REGION_MUTED
    else:
        new[HEADER + REGION_FLAGS_AT] |= REGION_TAKE_NAMED
    new[HEADER + REGION_TIME_AT:HEADER + REGION_TIME_AT + 8] = now
    new[-REGION_TAKE_FROM_END:-REGION_TAKE_END] = bytes(REGION_TAKE_FROM_END - REGION_TAKE_END)
    return bytes(new) if name is None else _record_with_name(bytes(new), name)


def _cleared(raw: bytes, at: int, slot: int) -> bytes:
    """``raw`` with its u32 at ``at`` 0 where that names ``slot``."""
    return raw[:at] + bytes(4) + raw[at + 4:] if struct.unpack_from("<I", raw, at)[0] == slot else raw


def flatten(data: bytes, folder: TakeFolder, track_count: int | None = None) -> tuple[bytes, RegionKey]:
    """``data`` with ``folder`` flattened, and the key of the entry that went, which the write gate is told as removed
    (`integrity.require_no_regression`): it is the takes of that folder that are left with no entry."""
    records = project_records(data)
    run = set(arrange_run(records, track_count))
    song, triple = song_container(records, arrange_run(records, track_count)), triple_by_slot(sequences(records), folder.slot)
    chunks, tail = _chunks(records[song.end].raw[HEADER:])
    held, _tail = _chunks(records[triple.end].raw[HEADER:])
    at = next(k for k, c in enumerate(chunks) if struct.unpack_from("<H", c)[0] == FOLDER_ENTRY
              and struct.unpack_from("<I", c, ENTRY_SLOT_AT)[0] == folder.slot)
    entry = chunks.pop(at)
    _require_flattenable(folder, entry, held, meter(data).bar(folder.start))

    start = struct.unpack_from("<I", entry, ENTRY_TICK_AT)[0]
    playing = [c for c in held if struct.unpack_from("<H", c, TRACK_ROW_AT)[0] == folder.playing.number]
    for chunk in playing:
        piece = _on_track(chunk, folder, start, entry[ENTRY_SELECTED_AT] & SELECTED)
        tick = struct.unpack_from("<I", piece, ENTRY_TICK_AT)[0]
        k = next((k for k, c in enumerate(chunks) if struct.unpack_from("<I", c, ENTRY_TICK_AT)[0] >= tick), len(chunks))
        chunks.insert(k, piece)

    named = {entry_pair(c) for c in playing}
    left = {entry_pair(c) for c in held} - named
    name = lane_name(folder, _lane_rows(records, triple, folder.object_id))
    now = struct.pack("<Q", _uuid_time(fresh_uuid()))
    last = not any(f.object_id == folder.object_id and f.slot != folder.slot for f in read_take_folders(data, track_count))
    out = []
    for i, r in enumerate(records):
        raw = r.raw
        if triple.start <= i <= triple.end:
            continue
        if i == song.end:
            raw = rec(r.tag, raw, b"".join(chunks) + tail)
        elif i == song.start:
            raw = _cleared(raw, len(raw) - SONG_FOLDER_FROM_END, folder.slot)
        elif r.tag == GNOS_TAG:
            raw = rec(GNOS_TAG, raw, _cleared(register_slot(raw[HEADER:], slot=folder.slot, blank=True), GNOS_FOLDER_AT, folder.slot))
        elif i in run and last and row_object(raw) == folder.object_id:
            row = bytearray(raw)
            row[HEADER + ROW_FLAGS_AT] &= ~HOLDS_FOLDER
            raw = bytes(row)
        elif r.tag == REGION_TAG and region_key(raw) in named | left:
            raw = _region_record(raw, name if region_key(raw) in named else None, now)
        out.append(raw)
    result = reassemble(data, out)
    require_valid(result)
    return result, entry_key(entry)
