"""A take folder's lanes put on tracks of their own, as Logic 13.0.1's Unpack to Independent Tracks leaves them, in the form that
leaves every take sounding (`takes-a04-comp-13-0-1-logic` to `takes-a08-unpack-13-0-1-logic`, 2026-12-23, and
`takes-a02-packed-13-0-1-logic` to `takes-b06-unpack-take-13-0-1-logic`) and in the one that mutes those that did not play
(`takes-b07-unpack-take-mute-13-0-1-logic`, `takes-b08-unpack-comp-mute-13-0-1-logic`; 2026-12-28). What goes with the
folder is `take_lift.py`'s; the tracks are there already (`orchestrators/take_unpack.py`).

    an entry         `+4` counted in the song, `+16` and `+20` its track's object and row, `+12` bit 0 the Mute and 0x10 on
                     a track that is off, `+15` 0, `+28` 0x3fffffff
    `gRuA`           its lane's name (`take_names.py`), +4 0, +5 bit 0x02 the Mute, set on a track that is off whatever the
                     entry's is, +42 the time, the u32s 27 and 23 bytes before the end 0

The two marks of a track that is off are the ones each region on such a track has in Logic's saves (`mix-01-13-0`,
`takes-b12-off-unpack-13-0-1-logic`). Logic's own Unpack leaves the new tracks on and shown there, so its moved regions are marked
as on any track that is on.

Logic also gives each region an empty automation sequence, and none is made here (`take_flatten.py` says why); and it leaves a
new track in a folder stack without the folder's number on its strip (`+110`, 0 in `takes-b09-dressed-unpack-13-0-1-logic` and
`takes-c28-dressed-routed-unpack-13-0-1-logic`), which here is there, as on every other track in one.
"""

from __future__ import annotations

import struct

from .audio_regions import entry_pair, region_key
from .audio_write import ENTRY_SELECTED_AT, REGION_TIME_AT, _uuid_time
from .region_entry import _record_with_name
from .regions import TRACK_OBJECT_AT, TRACK_ROW_AT
from .take_flatten import REGION_FLAGS_AT, REGION_MUTED, REGION_TAKE_END, REGION_TAKE_FROM_END
from .take_folders import TakeFolder
from .take_lift import Parts, folder_parts, lift, require_liftable, song_tick
from .take_names import TAKE_NUMBER_AT, lane_names
from .take_play import ENTRY_SILENT
from ..arrange.stacks import read_tracks
from ..midi.midi import ENTRY_LOOP_LENGTH_AT, ENTRY_MUTE_AT, ENTRY_TICK_AT, MUTE_BIT
from ..stream.integrity_regions import RegionKey
from ..stream.recbuild import fresh_uuid
from ..stream.stream import HEADER

NO_LOOP = 0x3FFFFFFF


def require_unpackable(data: bytes, folder: TakeFolder, track_count: int | None = None) -> None:
    require_liftable(data, folder, folder_parts(data, folder, track_count), "unpack")
    empty = next((lane.number for lane in folder.lanes if not lane.regions), None)
    if empty:
        raise ValueError(f"lane {empty} of the take folder {folder.name!r} on {folder.track!r} is empty, and what Logic's Unpack does with "
                         "one is not measured; unpack it in Logic")


def _on_track(chunk: bytes, parts: Parts, object_id: int, row: int, muted: bool, off: bool) -> bytes:
    e = bytearray(chunk)
    struct.pack_into("<I", e, ENTRY_TICK_AT, song_tick(chunk, parts))
    struct.pack_into("<H", e, TRACK_OBJECT_AT, object_id)
    struct.pack_into("<H", e, TRACK_ROW_AT, row)
    e[ENTRY_MUTE_AT], e[ENTRY_SELECTED_AT] = MUTE_BIT * muted | ENTRY_SILENT * off, 0
    struct.pack_into("<I", e, ENTRY_LOOP_LENGTH_AT, NO_LOOP)
    return bytes(e)


def _region_record(raw: bytes, name: str, silent: bool, now: bytes) -> bytes:
    new = bytearray(raw)
    new[HEADER + TAKE_NUMBER_AT] = 0
    new[HEADER + REGION_FLAGS_AT] = new[HEADER + REGION_FLAGS_AT] & ~REGION_MUTED | REGION_MUTED * silent
    new[HEADER + REGION_TIME_AT:HEADER + REGION_TIME_AT + 8] = now
    new[-REGION_TAKE_FROM_END:-REGION_TAKE_END] = bytes(REGION_TAKE_FROM_END - REGION_TAKE_END)
    return _record_with_name(bytes(new), name)


def spread(data: bytes, folder: TakeFolder, tracks: dict[int, int], *, mute: bool, track_count: int | None = None) -> tuple[bytes, RegionKey]:
    """``data`` with each lane of ``folder`` on the track whose object ``tracks`` gives it by number, those that did not play
    muted if ``mute``; and the key of the entry that went (`take_lift.lift`)."""
    parts = folder_parts(data, folder, track_count)
    rows = {t["object_id"]: (n, not t["on"]) for n, t in enumerate(read_tracks(data, track_count), 1)}
    names, now = lane_names(folder, parts, "unpack"), struct.pack("<Q", _uuid_time(fresh_uuid()))
    muted = {lane.number: mute and not lane.plays for lane in folder.lanes}
    off = {number: rows[object_id][1] for number, object_id in tracks.items()}
    lane_of = {entry_pair(c): struct.unpack_from("<H", c, TRACK_ROW_AT)[0] for c in parts.held}

    def region(raw: bytes) -> bytes:
        number = lane_of[region_key(raw)]
        return _region_record(raw, names[number], muted[number] or off[number], now)
    placed = [_on_track(c, parts, tracks[number], rows[tracks[number]][0], muted[number], off[number])
              for c in parts.held for number in [lane_of[entry_pair(c)]]]
    return lift(data, folder, parts, track_count, placed=placed, region=region)
