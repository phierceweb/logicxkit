"""A take folder taken off the song, its lanes' regions put on the tracks: what Logic's Flatten (`take_flatten.py`) and its
Unpack to Independent Tracks (`take_spread.py`) both do. Read from the pairs those two name.

    song `qSvE`      the folder's entry goes; each entry that comes out of it goes in ahead of any at its tick
    the folder       its `qeSM`, rows and `qSvE` go, and its slot's registry pair is zeroed in both runs
    `gnoS` +232      0 where it named the folder's slot, and so the song `qeSM`'s u32 107 bytes before its end
    the track's row  +40 bit 0x10, set on the rows that hold a folder, is cleared with the last one
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass

from .audio_regions import REGION_TAG, entry_pair, region_key
from .region_entry import _chunks
from .regions import ENTRY, TRACK_ROW_AT, song_container
from .take_folders import FOLDER_ENTRY, TakeFolder, read_take_folders
from ..arrange.tracklist import arrange_run, row_object
from ..midi.midi import ENTRY_FLAGS_AT, ENTRY_MUTE_AT, ENTRY_SLOT_AT, ENTRY_TICK_AT, LOOP_BIT, MUTE_BIT, REGION_BAR_ONE
from ..song.signature import meter
from ..stream.integrity_regions import NO_SLOT, RegionKey, entry_key
from ..stream.recbuild import rec
from ..stream.registry import GNOS_TAG, register_slot
from ..stream.sequence import Triple, sequences, triple_by_slot
from ..stream.stream import HEADER, ProjRecord, project_records, reassemble
from ..stream.validate import require_valid

ROW_FLAGS_AT, HOLDS_FOLDER = 40, 0x10
GNOS_FOLDER_AT, SONG_FOLDER_FROM_END = 232, 107


@dataclass(frozen=True)
class Parts:
    """A folder's own pieces of the stream."""
    records: list[ProjRecord]
    song: Triple
    triple: Triple
    entry: bytes                         # what places it on the song
    others: list[bytes]                  # the song's other entries, each with its markers
    tail: bytes
    held: list[bytes]                    # its lanes' entries, each with its markers

    def of_lane(self, number: int) -> list[bytes]:
        return [c for c in self.held if struct.unpack_from("<H", c, TRACK_ROW_AT)[0] == number]


def folder_parts(data: bytes, folder: TakeFolder, track_count: int | None = None) -> Parts:
    records = project_records(data)
    song, triple = song_container(records, arrange_run(records, track_count)), triple_by_slot(sequences(records), folder.slot)
    others, tail = _chunks(records[song.end].raw[HEADER:])
    held, _tail = _chunks(records[triple.end].raw[HEADER:])
    at = next(k for k, c in enumerate(others) if struct.unpack_from("<H", c)[0] == FOLDER_ENTRY
              and struct.unpack_from("<I", c, ENTRY_SLOT_AT)[0] == folder.slot)
    entry = others.pop(at)
    return Parts(records, song, triple, entry, others, tail, held)


def require_liftable(data: bytes, folder: TakeFolder, parts: Parts, verb: str) -> None:
    """Refuse a folder that ``verb``, `flatten` or `unpack`, does not write."""
    where = f"the take folder {folder.name!r} on {folder.track!r} at bar {meter(data).bar(folder.start):g}"
    lane = folder.playing
    if lane is None:
        raise ValueError(f"{where} has no single lane marked as playing; choose a take or a comp first (`takes --play`)")
    if any(each.unread for each in folder.lanes):
        raise ValueError(f"{where} holds takes that are not audio, or whose region record is missing; {verb} it in Logic")
    if not lane.regions:
        raise ValueError(f"{where} plays an empty lane; choose a take or a comp first (`takes --play`)")
    if parts.entry[ENTRY_MUTE_AT] & MUTE_BIT or parts.entry[ENTRY_FLAGS_AT] & LOOP_BIT:
        raise ValueError(f"{where} is muted or looped, and what Logic's {verb.capitalize()} does with one is not measured; {verb} it in Logic")
    if any(len(chunk) > ENTRY or struct.unpack_from("<I", chunk, ENTRY_SLOT_AT)[0] != NO_SLOT for chunk in parts.held):
        raise ValueError(f"{where} holds a take with flex markers or automation of its own; {verb} it in Logic")


def song_tick(chunk: bytes, parts: Parts) -> int:
    """The tick, as the song counts one, of an entry inside the folder."""
    return struct.unpack_from("<I", chunk, ENTRY_TICK_AT)[0] - REGION_BAR_ONE + struct.unpack_from("<I", parts.entry, ENTRY_TICK_AT)[0]


def _cleared(raw: bytes, at: int, slot: int) -> bytes:
    """``raw`` with its u32 at ``at`` 0 where that names ``slot``."""
    return raw[:at] + bytes(4) + raw[at + 4:] if struct.unpack_from("<I", raw, at)[0] == slot else raw


def lift(data: bytes, folder: TakeFolder, parts: Parts, track_count: int | None, *, placed: list[bytes],
         region: Callable[[bytes], bytes]) -> tuple[bytes, RegionKey]:
    """``data`` without ``folder``, the entries ``placed`` on the song and each region record of its lanes put through
    ``region``; and the key of the entry that went, which the write gate is told as removed (`integrity.require_no_regression`)."""
    records, chunks = parts.records, list(parts.others)
    run = set(arrange_run(records, track_count))
    for piece in placed:
        tick = struct.unpack_from("<I", piece, ENTRY_TICK_AT)[0]
        k = next((k for k, c in enumerate(chunks) if struct.unpack_from("<I", c, ENTRY_TICK_AT)[0] >= tick), len(chunks))
        chunks.insert(k, piece)
    held = {entry_pair(c) for c in parts.held}
    last = not any(f.object_id == folder.object_id and f.slot != folder.slot for f in read_take_folders(data, track_count))
    out = []
    for i, r in enumerate(records):
        raw = r.raw
        if parts.triple.start <= i <= parts.triple.end:
            continue
        if i == parts.song.end:
            raw = rec(r.tag, raw, b"".join(chunks) + parts.tail)
        elif i == parts.song.start:
            raw = _cleared(raw, len(raw) - SONG_FOLDER_FROM_END, folder.slot)
        elif r.tag == GNOS_TAG:
            raw = rec(GNOS_TAG, raw, _cleared(register_slot(raw[HEADER:], slot=folder.slot, blank=True), GNOS_FOLDER_AT, folder.slot))
        elif i in run and last and row_object(raw) == folder.object_id:
            row = bytearray(raw)
            row[HEADER + ROW_FLAGS_AT] &= ~HOLDS_FOLDER
            raw = bytes(row)
        elif r.tag == REGION_TAG and region_key(raw) in held:
            raw = region(raw)
        out.append(raw)
    result = reassemble(data, out)
    require_valid(result)
    return result, entry_key(parts.entry)
