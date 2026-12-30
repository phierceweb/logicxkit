"""Take folders: the takes kept together on one track, and which of them plays. Read from Logic 12's saves of sessions
recorded with takes, from Logic 12.4's and 13.0's re-saves of them and from one format-2000 save (2026-12-22, the
owner's keys with a `take_folders` fact), and from Logic 13.0.1's blank-born saves of a pack, a take chosen and a comp
swiped (2026-12-23, `takes-a02-packed-13-0-1-logic` to `takes-a06-row-packed-13-0-1-logic`) and of a comp left for a
take, chosen again, and a folder of four lanes (2026-12-28, `takes-b01-…` to `takes-b05-first-lane-13-0-1-logic`).

The song container places a folder as it places a MIDI region (`midi.py`): an entry of type 0x20 with the track's object
and row, the folder's start at `+4` and its sequence's slot at `+32`. The folder is a container of its own: between
its `qeSM`, which carries its name, and its `qSvE` it holds one `karT` row per lane (`tracklist.py`), every row naming
the folder's own track, and the `qeSM` counts them in the word the song's counts its tracks in (`regions.row_count`;
a format-2000 header is five bytes shorter and holds neither count there).

    a lane's row   +0   bit 0x08000000 set, clear on the lane that plays
                   +43  0, 0x0c on the lane that plays
    the `qSvE`     the lanes' audio regions, the song container's entries (`audio_regions.py`) but for
                   +4   the tick inside the folder, the folder's start at 34560
                   +12  0x10, 0 on the lane that plays
                   +20  the lane, 1-based
    a region       its record's Mute bit (`+5` bit 1) set, clear on the lane that plays in every 13.0.1 save

One lane plays in each folder, and each entry has a region record of its own, which no other lane and no region on the
tracks names. A comp is a lane as well: it plays later pieces (`+40` 1 and up) of the files whose first pieces are the
takes on its other lanes, each starting where the one before ends.

A folder's length is in its `qeSM` where a MIDI region's is (`midi_write.LENGTH_AFTER_NAME`), and is the end of its
longest lane in every folder read at one tempo. Unread: its Mute, a folder of several comps, MIDI takes (`Lane.unread` counts what is not audio).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, replace

from .audio_regions import AudioRegion, audio_region, files_by_slot, region_records
from .regions import ENTRY, TRACK_ROW_AT, entry_offsets, placements, song_container
from ..arrange.stacks import read_tracks
from ..arrange.trackname import objects_named
from ..arrange.tracklist import TRACK_TAG, arrange_run, is_marker, row_object
from ..midi.midi import ENTRY_SLOT_AT, ENTRY_TICK_AT, MIDI_ENTRY, REGION_BAR_ONE, _name
from ..song.events import BAR_ONE
from ..song.signature import meter
from ..stream.sequence import Triple, sequences, triple_by_slot
from ..stream.stream import HEADER, ProjRecord, project_records

FOLDER_ENTRY = MIDI_ENTRY
LANE_SILENT = 0x08000000


@dataclass(frozen=True)
class Lane:
    number: int                          # 1-based, as its entries count it
    plays: bool
    regions: tuple[AudioRegion, ...]     # in time order, each start the song's tick, each row the folder's
    unread: int = 0                      # its entries that are not audio, or whose region record is missing


@dataclass(frozen=True)
class TakeFolder:
    track: str
    row: int                             # 1-based arrange row
    name: str
    start: int                           # absolute tick, bar 1 at 38400
    lanes: tuple[Lane, ...]
    object_id: int
    slot: int                            # its sequence triple's

    @property
    def playing(self) -> Lane | None:
        """The lane that plays; None unless exactly one is marked so."""
        plays = [lane for lane in self.lanes if lane.plays]
        return plays[0] if len(plays) == 1 else None

    def take_of(self, region: AudioRegion) -> int | None:
        """The lane holding the take ``region`` is a later piece of: the one with its file's first piece."""
        if not region.piece:
            return None
        return next((lane.number for lane in self.lanes
                     if any(r.file_slot == region.file_slot and not r.piece for r in lane.regions)), None)


def folder_rows(records: list[ProjRecord], triple: Triple, object_id: int) -> list[int]:
    """The places of the rows between the folder's `qeSM` and `qSvE`, or none when one of them names another track."""
    rows = [i for i in range(triple.start + 1, triple.end) if records[i].tag == TRACK_TAG and not is_marker(records[i])]
    return rows if all(row_object(records[i].raw) == object_id for i in rows) else []


def _lane_rows(records: list[ProjRecord], triple: Triple, object_id: int) -> list[bytes]:
    return [records[i].raw for i in folder_rows(records, triple, object_id)]


def read_take_folders(data: bytes, track_count: int | None = None) -> list[TakeFolder]:
    """Every take folder on the tracks, by row and start."""
    records = project_records(data)
    song = song_container(records, arrange_run(records, track_count))
    if song is None:
        return []
    names = {r["object_id"]: r["name"] for r in read_tracks(data, track_count)}
    files, by_key, seqs = files_by_slot(records), region_records(records), sequences(records)
    song_events = records[song.end].raw[HEADER:]
    out = []
    for at, object_id, row in placements(records, track_count):
        entry = song_events[at:at + ENTRY]
        if struct.unpack_from("<H", entry, 0)[0] != FOLDER_ENTRY:
            continue
        triple = triple_by_slot(seqs, struct.unpack_from("<I", entry, ENTRY_SLOT_AT)[0])
        rows = _lane_rows(records, triple, object_id) if triple else []
        if not rows:
            continue
        start = struct.unpack_from("<I", entry, ENTRY_TICK_AT)[0] - REGION_BAR_ONE + BAR_ONE
        events = records[triple.end].raw[HEADER:]
        held: dict[int, list[AudioRegion | None]] = {}
        for off in entry_offsets(events):
            region = audio_region(events, off, records, by_key, files, names)
            held.setdefault(struct.unpack_from("<H", events, off + TRACK_ROW_AT)[0], []).append(
                region and replace(region, row=row, start=region.start - BAR_ONE + start))
        lanes = tuple(Lane(n, not struct.unpack_from("<I", raw, HEADER)[0] & LANE_SILENT,
                           tuple(sorted((r for r in held.get(n, []) if r), key=lambda r: r.start)),
                           sum(r is None for r in held.get(n, [])))
                      for n, raw in enumerate(rows, 1))
        out.append(TakeFolder(names.get(object_id, f"object {object_id}"), row, _name(records[triple.start].raw), start, lanes,
                              object_id, triple.slot))
    return sorted(out, key=lambda f: (f.row, f.start))


def require_no_take_folder(data: bytes, object_id: int, track_count: int | None = None) -> None:
    """Refuse the track ``object_id`` as the place a region is put while it holds a take folder."""
    for f in read_take_folders(data, track_count):
        if f.object_id == object_id:
            raise ValueError(f"{f.track!r} holds a take folder at bar {meter(data).bar(f.start):g}, and a region put beside one is not "
                             "confirmed in Logic; use another track, or flatten the folder first (`takes --flatten`)")


def only_takes(data: bytes, track: str, track_count: int | None = None) -> str | None:
    """What to say of a track with no audio region to work on when it holds a take folder, else None."""
    objects = objects_named(read_tracks(data, track_count), track)
    if any(f.object_id in objects for f in read_take_folders(data, track_count)):
        return f"{track!r} holds a take folder and no audio region of its own; flatten the folder first (`takes --flatten`)"
    return None
