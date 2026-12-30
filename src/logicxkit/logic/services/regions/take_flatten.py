"""A take folder flattened: the lane that plays becomes ordinary regions on the folder's track, as Logic 13.0.1's own
Flatten leaves them (`takes-a04-comp-13-0-1-logic` to `takes-a05-flatten-13-0-1-logic`, a comp of three pieces, and
`takes-a06-row-packed-13-0-1-logic` to `takes-a07-row-flatten-13-0-1-logic`, a lane of two whole regions; 2026-12-23).
The folder's layout is `take_folders.py`'s, and what goes with it `take_lift.py`'s.

    an entry         `+4` counted in the song, `+20` the track's row and `+15` 0x20, plus 0x80 (selected) when the folder
                     had it
    `gRuA`           the lane's: its name (`take_names.py`), +5 bit 0x04, +42 the time, the u32s 27 and 23 bytes before
                     the end 0. The other lanes': they stay with no entry, +0 0 (1 on every record an entry names),
                     +5 bit 0x02 clear, +42 the time, the two u32s 0

Logic also gives a comp's pieces an empty automation sequence each; a region without one is as common, and Logic keeps
it so when it saves our cuts (`writers-a01-strip-silence-ours-resave-logic`), so none is made here.
"""

from __future__ import annotations

import struct

from .audio_regions import entry_pair, region_key
from .audio_write import ENTRY_SELECTED_AT, REGION_TIME_AT, SELECTED, _uuid_time
from .region_entry import _record_with_name
from .regions import TRACK_ROW_AT
from .take_folders import TakeFolder
from .take_lift import Parts, folder_parts, lift, require_liftable, song_tick
from .take_names import lane_names
from ..midi.midi import ENTRY_TICK_AT
from ..stream.integrity_regions import RegionKey
from ..stream.recbuild import fresh_uuid
from ..stream.stream import HEADER

EDITED = 0x20
REGION_PLACED_AT, REGION_FLAGS_AT, REGION_MUTED, REGION_TAKE_NAMED = 0, 5, 0x02, 0x04
REGION_TAKE_FROM_END, REGION_TAKE_END = 27, 19


def _on_track(chunk: bytes, folder: TakeFolder, parts: Parts) -> bytes:
    """A lane's entry as the song container places it."""
    e = bytearray(chunk)
    struct.pack_into("<I", e, ENTRY_TICK_AT, song_tick(chunk, parts))
    struct.pack_into("<H", e, TRACK_ROW_AT, folder.row)
    e[ENTRY_SELECTED_AT] = EDITED | parts.entry[ENTRY_SELECTED_AT] & SELECTED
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


def flatten(data: bytes, folder: TakeFolder, track_count: int | None = None) -> tuple[bytes, RegionKey]:
    """``data`` with ``folder`` flattened, and the key of the entry that went (`take_lift.lift`)."""
    parts = folder_parts(data, folder, track_count)
    require_liftable(data, folder, parts, "flatten")
    number = folder.playing.number
    playing, name = parts.of_lane(number), lane_names(folder, parts, "flatten")[number]
    named, now = {entry_pair(c) for c in playing}, struct.pack("<Q", _uuid_time(fresh_uuid()))
    return lift(data, folder, parts, track_count, placed=[_on_track(c, folder, parts) for c in playing],
                region=lambda raw: _region_record(raw, name if region_key(raw) in named else None, now))
