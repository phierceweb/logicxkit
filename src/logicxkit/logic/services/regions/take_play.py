"""Another lane of a take folder made the one that plays, as the folder's own menu does it on Logic 13.0.1: a take for a
take, a comp for a take and back, and among four lanes (`takes-a02-packed-13-0-1-logic` to `takes-a03-other-take-13-0-1-logic`,
2026-12-23; `takes-a04-comp-13-0-1-logic` to `takes-b01-comp-to-take-13-0-1-logic` to `takes-b02-take-to-comp-13-0-1-logic`,
and `takes-b03-three-tracks-packed-13-0-1-logic` to `takes-b04-third-lane-13-0-1-logic` to
`takes-b05-first-lane-13-0-1-logic`, 2026-12-28).

On the lane that stops and the one that starts Logic sets the four marks `take_folders.py` lists, and the time at `+42` of
each region's record. A row's `+43` holds its selection in other bits, which stay. Logic also moves the selection and the
registry's word for the folder last opened; neither is written here.
"""

from __future__ import annotations

import struct

from .audio_regions import REGION_MUTE_AT, REGION_MUTE_BIT, REGION_TAG, entry_pair, region_key
from .audio_write import REGION_TIME_AT, _uuid_time
from .region_entry import _chunks
from .regions import ENTRY, TRACK_ROW_AT
from .take_folders import LANE_SILENT, Lane, TakeFolder, folder_rows
from ..song.signature import meter
from ..stream.recbuild import fresh_uuid, rec
from ..stream.sequence import sequences, triple_by_slot
from ..stream.stream import HEADER, project_records, reassemble
from ..stream.validate import require_valid

ROW_PLAYS_AT, ROW_PLAYS = 43, 0x0C
ENTRY_SILENT_AT, ENTRY_SILENT = 12, 0x10


def lane_label(lane: Lane) -> str:
    """``lane 2 'Comp A'``: its number and the name of its last region, which Logic's Flatten names a lane by."""
    return f"lane {lane.number} {lane.regions[-1].name!r}" if lane.regions else f"lane {lane.number}"


def _require_playable(folder: TakeFolder, lane: Lane, held: list[bytes], bar: float) -> None:
    where = f"the take folder {folder.name!r} on {folder.track!r} at bar {bar:g}"
    if any(each.unread for each in folder.lanes):
        raise ValueError(f"{where} holds takes that are not audio, or whose region record is missing; choose one in Logic")
    if not lane.regions:
        raise ValueError(f"lane {lane.number} of {where} is empty; choose a lane that holds a take")
    if any(len(chunk) > ENTRY for chunk in held):
        raise ValueError(f"{where} holds a take with flex markers of its own; choose one in Logic")


def _marked(value: int, bit: int, on: bool) -> int:
    return value | bit if on else value & ~bit


def play_lane(data: bytes, folder: TakeFolder, number: int) -> bytes:
    """``data`` with lane ``number`` of ``folder`` the one that plays and every other silent; ``data`` itself when it is so."""
    lane = folder.lanes[number - 1]
    if folder.playing == lane:
        return data
    records = project_records(data)
    triple = triple_by_slot(sequences(records), folder.slot)
    chunks, tail = _chunks(records[triple.end].raw[HEADER:])
    _require_playable(folder, lane, chunks, meter(data).bar(folder.start))
    turned = {number, *(each.number for each in folder.lanes if each.plays)}

    out, silent, entries = [r.raw for r in records], {}, []
    for chunk in chunks:
        n = struct.unpack_from("<H", chunk, TRACK_ROW_AT)[0]
        if n in turned:
            silent[entry_pair(chunk)] = n != number
            new = bytearray(chunk)
            new[ENTRY_SILENT_AT] = _marked(new[ENTRY_SILENT_AT], ENTRY_SILENT, n != number)
            chunk = bytes(new)
        entries.append(chunk)
    out[triple.end] = rec(b"qSvE", out[triple.end], b"".join(entries) + tail)

    for n, i in enumerate(folder_rows(records, triple, folder.object_id), 1):
        if n in turned:
            row = bytearray(out[i])
            struct.pack_into("<I", row, HEADER, _marked(struct.unpack_from("<I", row, HEADER)[0], LANE_SILENT, n != number))
            row[HEADER + ROW_PLAYS_AT] = _marked(row[HEADER + ROW_PLAYS_AT], ROW_PLAYS, n == number)
            out[i] = bytes(row)

    now = struct.pack("<Q", _uuid_time(fresh_uuid()))
    for i, r in enumerate(records):
        if r.tag == REGION_TAG and (key := region_key(r.raw)) in silent:
            region = bytearray(r.raw)
            region[HEADER + REGION_MUTE_AT] = _marked(region[HEADER + REGION_MUTE_AT], REGION_MUTE_BIT, silent[key])
            region[HEADER + REGION_TIME_AT:HEADER + REGION_TIME_AT + 8] = now
            out[i] = bytes(region)
    result = reassemble(data, out)
    require_valid(result)
    return result
