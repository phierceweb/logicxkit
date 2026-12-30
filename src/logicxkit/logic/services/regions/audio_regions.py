"""Audio files and the regions that play them, read from Logic's imports and edits on blank-born
projects (2026-09-13/15, the public `audio-*` and `regions-a*` goldens).

An import adds an `lFuA` file record and a `gRuA` region record before the first `lytS`, both
carrying the same slot word in their header (+10), and an 80-byte entry of type 0x24 in the song
container (`regions.py`) whose `+44` word is that slot. A split adds a second region record with
the same slot and the piece's number in the header owner (+14), and an entry with that number
at `+40`; entry `(+44, +40)` pairs with record `(slot, owner)` on every project on hand with
audio, and the file is the record with the entry's slot.

The file record: `+0` and `+4` u32 920 from Logic 12 and 952 from 13.0 (`+0`'s high bits, 0 in every public file,
kept; `--audio` writes the project's own word), `+8` u16 the name's length in UTF-16 units, `+10` the name (UTF-16 LE), then
`LFUA`; from that magic, `+138` the audio folder's path in a 256-byte NUL-padded buffer, `+406`
u32 file size, `+456` the format as a reversed four-CC (`EVAW`), `+464` u32 data offset, `+468`
u32 frames, `+476` u32 sample rate, `+480` u16 channels, `+482` u16 bits, `+508` u32 the number of
region records on the file (Logic loads that many: a split's second piece with the count left at
1 was dropped) — the file as Logic stored it, converted to the project's rate. The region record: `+5` bit 1 Mute, `+6` u32 the
region's first frame within the file, `+22` u32 its length in frames, `+74` the name (u16 byte
length, UTF-8, padded to even), `+130` u16 0 from Logic's own split and the header owner (the piece
number) once Logic re-saves the project (`regions-c03`, `writers-a01-strip-silence-ours-resave-logic`, `writers-a03-split-sections-ours-resave-logic`), under Logic 13.0 `+130` stays 0 and the u8
`PIECE_AFTER_NAME` bytes past the padded name's end (`+136` with a 12-byte name, `+134` with 10, `+142` with 17) takes
that piece number once a 13.0 save has touched the record (`regions-d05`..`d07-…-13-0-logic`: 0, 1, 2;
`regions-d04-split-ours-resave-13-0-logic`, `strip-silence-ours-resave-13-0-logic`, `split-sections-ours-resave-13-0-logic`). A 13.0 length change keeps the cut-off tail as a region record no
entry points at and counts it in the file record's region count (`regions-d06-halve-13-0-logic`). The entry: `+12` bit 0 Mute and bit 1 silenced
by another region's Solo (`regions-c05-solo-13-0-1-logic`, nothing on the soloed one), `+13` bit 1 Loop, `+28` the loop
length, `+64`..`+79` the fades (`fades.py`).
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

from ..song.events import BAR_ONE
from .fades import Fade, crossfaded, read_fade
from .region_params import REGION_COLOUR_AT, RegionParams, read_params
from ..stream.stream import HEADER, OWNER_OFF, project_records
from ..midi.midi import ENTRY_MUTE_AT, ENTRY_TICK_AT, LOOP_BIT, MUTE_BIT, REGION_BAR_ONE, entry_flags
from ..stream.recbuild import slot_of
from .regions import ENTRY, TAIL, TRACK_OBJECT_AT, TRACK_ROW_AT, entry_offsets, smpte_locked, song_container
from ..stream.sequence import sequences
from ..song.arrangement import marker_sequence, section_sequence
from ..arrange.stacks import read_tracks
from ..arrange.tracklist import arrange_run

FILE_TAG, REGION_TAG = b"lFuA", b"gRuA"
AUDIO_ENTRY = 0x24
PIECE_LIMIT = 0xFFFF                         # an entry's piece number is a u16 (`entry_pair`)
ENTRY_PIECE_AT, ENTRY_ORDINAL_AT = 40, 44
SOLO_SILENCED = 0x02                         # of the byte Mute is in
NAME_COUNT_AT, NAME_AT = 8, 10
PATH_AT, SIZE_AT, FORMAT_AT, OFFSET_AT, FRAMES_AT, RATE_AT, CHANNELS_AT, BITS_AT = 138, 406, 456, 464, 468, 476, 480, 482
MADE_AT, SET_DOWNMIX = 395, 1                # u8 from the magic: how Logic made the file, 2 on one it rendered itself
REGION_COUNT_AT = 508                        # u32 from the magic: the file's region records — Logic loads that many
REGION_MUTE_AT, REGION_MUTE_BIT = 5, 0x02
PIECE_SUFFIX = re.compile(r"\.\d+$")
REGION_OFFSET_AT, REGION_FRAMES_AT, REGION_NAME_AT = 6, 22, 74
PIECE_AFTER_NAME = 48                        # the u8 a 13.0 save fills with the piece number, past the padded name


def piece_number_at(payload: bytes) -> int:
    """Where a region record keeps the piece number under Logic 13.0: 48 bytes past the name's padded end (85 before the
    record's end on every public 13.0 record, the tail after the name being fixed)."""
    n = struct.unpack_from("<H", payload, REGION_NAME_AT)[0]
    return REGION_NAME_AT + 2 + n + (n % 2) + PIECE_AFTER_NAME


@dataclass(frozen=True)
class AudioFile:
    name: str
    folder: str
    size: int
    format: str
    data_offset: int
    frames: int
    rate: int
    channels: int
    bits: int


@dataclass(frozen=True)
class AudioRegion:
    track: str
    row: int
    name: str
    start: int                 # absolute tick, bar 1 at 38400
    frames: int
    file: AudioFile | None
    offset: int = 0            # the region's first frame within its file
    object_id: int = 0         # the track object the entry names
    muted: bool = False
    loop: bool = False
    piece: int = 0             # 0, or the piece number of a split
    fade: Fade = Fade()
    at: int = -1               # its entry's offset in the song container
    record: int = -1           # its region record's index
    file_slot: int = -1        # the slot word its record and file carry
    params: RegionParams = RegionParams()
    colour: int = 0            # a palette index; a region born on a track carries the track's
    crossfaded: bool = False   # its entry carries either side's crossfade bit (`fades.crossfaded`)
    solo_silenced: bool = False
    smpte_locked: bool = False

    @property
    def stem(self) -> str:
        """The name a cut numbers its pieces from: a piece's name less its trailing `.N`, which Logic's
        own split takes from a counter that runs ahead of the piece number (`take.7` can be piece 2)."""
        stem = PIECE_SUFFIX.sub("", self.name) if self.piece else self.name
        return stem or self.name

    @property
    def record_key(self) -> tuple[int, int]:
        """(slot, piece): the pair that names its record, the same across every edit."""
        return (self.file_slot, self.piece)


PRESENT_AT = 4                      # past the magic: 1 with the file found, under 13.0 too (`regions-d01-import-13-0-logic`)


def name_count(payload: bytes) -> int:
    return struct.unpack_from("<H", payload, NAME_COUNT_AT)[0]


def magic_at(payload: bytes) -> int:
    """Offset of an `lFuA` payload's `LFUA` magic, past the UTF-16 name."""
    return NAME_AT + 2 * name_count(payload)


def file_name(payload: bytes) -> str:
    return payload[NAME_AT:magic_at(payload)].decode("utf-16-le", "replace")


def file_present(payload: bytes) -> bool:
    """The byte after the `LFUA` magic: 1 for a file Logic found, 0 once it was skipped on open
    (`regions-c04-crossfade-split-logic`, three names of three lengths, each cleared there)."""
    return payload[magic_at(payload) + PRESENT_AT] == 1


def _file(payload: bytes) -> AudioFile:
    m = magic_at(payload)
    folder = payload[m + PATH_AT:m + FORMAT_AT].split(b"\0", 1)[0].decode("utf-8", "replace")
    u32 = lambda at: struct.unpack_from("<I", payload, m + at)[0]  # noqa: E731
    u16 = lambda at: struct.unpack_from("<H", payload, m + at)[0]  # noqa: E731
    return AudioFile(file_name(payload), folder, u32(SIZE_AT), payload[m + FORMAT_AT:m + FORMAT_AT + 4][::-1].decode("latin-1"),
                     u32(OFFSET_AT), u32(FRAMES_AT), u32(RATE_AT), u16(CHANNELS_AT), u16(BITS_AT))


def read_audio_files(data: bytes) -> list[AudioFile]:
    return [_file(r.raw[HEADER:]) for r in project_records(data) if r.tag == FILE_TAG]


def files_by_slot(records) -> dict[int, AudioFile]:
    return {slot_of(r.raw): _file(r.raw[HEADER:]) for r in records if r.tag == FILE_TAG}


def downmix_slots(records) -> set[int]:
    """The slots of the files Smart Tempo made for itself, each the downmix of a multitrack set. No entry places one, and
    Logic lists it among the audio files in use (`tracking-convert-before`)."""
    return {slot_of(r.raw) for r in records if r.tag == FILE_TAG and r.raw[HEADER + magic_at(r.raw[HEADER:]) + MADE_AT] == SET_DOWNMIX}


def region_name(payload: bytes) -> str:
    n = struct.unpack_from("<H", payload, REGION_NAME_AT)[0]
    return payload[REGION_NAME_AT + 2:REGION_NAME_AT + 2 + n].decode("utf-8", "replace")


def region_key(raw: bytes) -> tuple[int, int]:
    """A region record's ``(slot, piece)``, the pair its entry names."""
    return slot_of(raw), struct.unpack_from("<H", raw, OWNER_OFF)[0]


def entry_pair(entry: bytes) -> tuple[int, int]:
    """An audio entry's ``(slot, piece)``: its `+44` word and the u16 at `+40` — in Logic 12.4's own
    save of a live set, audio entries are numbered well past 255, each pair
    with their record read so, `+42..43` zero throughout (2026-10-25)."""
    return struct.unpack_from("<I", entry, ENTRY_ORDINAL_AT)[0], struct.unpack_from("<H", entry, ENTRY_PIECE_AT)[0]


def region_records(records) -> dict[tuple[int, int], int]:
    """``(slot, piece)`` -> index of the region record."""
    return {region_key(r.raw): i for i, r in enumerate(records) if r.tag == REGION_TAG}


def highest_pieces(records) -> dict[int, int]:
    """Per file slot, the highest piece number among its region records, placed or not."""
    highest: dict[int, int] = {}
    for slot, piece in region_records(records):
        highest[slot] = max(highest.get(slot, 0), piece)
    return highest


def name_numbers(records) -> dict[int, int]:
    """Per file slot, the number a cut's next piece name follows: the highest piece, or a higher
    ``.N`` already on one of the file's piece names, since Logic's own split names run ahead."""
    named = highest_pieces(records)
    for r in records:
        if r.tag != REGION_TAG:
            continue
        slot, piece = region_key(r.raw)
        m = PIECE_SUFFIX.search(region_name(r.raw[HEADER:])) if piece else None
        if m:
            named[slot] = max(named.get(slot, 0), int(m.group()[1:]))
    return named


def audio_entry_pairs(records) -> list[tuple[int, int]]:
    """``(slot, piece)`` of every audio entry in every sequence (take folders included), the
    marker and arrangement tracks left out: their events are 48 bytes, not entries, and a name
    record's slot word (multiples of 4) reads as `AUDIO_ENTRY` at the tenth marker."""
    markers = marker_sequence(records)
    skip = {section_sequence(records), None if markers is None else markers.end}
    pairs = []
    for t in sequences(records):
        if t.end in skip:
            continue
        events = records[t.end].raw[HEADER:]
        if len(events) < ENTRY + TAIL:
            continue
        for off in entry_offsets(events):
            if struct.unpack_from("<H", events, off)[0] == AUDIO_ENTRY:
                pairs.append(entry_pair(events[off:off + ENTRY]))
    return pairs


def audio_entry_words(records) -> list[int]:
    """The `+44` word of every audio entry in every sequence."""
    return [slot for slot, _piece in audio_entry_pairs(records)]


def audio_region(events: bytes, off: int, records, by_key: dict[tuple[int, int], int], files: dict[int, AudioFile],
                 names: dict[int, str]) -> AudioRegion | None:
    """The region the entry at ``off`` places, its start counted as the song container counts it; None for an entry
    of another type, or one whose region record is missing."""
    e = events[off:off + ENTRY]
    if struct.unpack_from("<H", e, 0)[0] != AUDIO_ENTRY:
        return None
    slot, piece = entry_pair(e)
    k = by_key.get((slot, piece))
    if k is None:
        return None
    rec = records[k].raw[HEADER:]
    oid = struct.unpack_from("<H", e, TRACK_OBJECT_AT)[0]
    flags = entry_flags(e)
    return AudioRegion(names.get(oid, f"object {oid}"), struct.unpack_from("<H", e, TRACK_ROW_AT)[0], region_name(rec),
                       struct.unpack_from("<I", e, ENTRY_TICK_AT)[0] - REGION_BAR_ONE + BAR_ONE,
                       struct.unpack_from("<I", rec, REGION_FRAMES_AT)[0], files.get(slot),
                       struct.unpack_from("<I", rec, REGION_OFFSET_AT)[0], oid,
                       bool(flags & MUTE_BIT), bool(flags & LOOP_BIT), piece, read_fade(e), off, k, slot,
                       read_params(e), rec[REGION_COLOUR_AT], crossfaded(e), bool(e[ENTRY_MUTE_AT] & SOLO_SILENCED), smpte_locked(events, off))


def read_audio_regions(data: bytes, track_count: int | None = None) -> list[AudioRegion]:
    """Every audio region in the song container's order, with the record and file its entry names. What a take
    folder holds is in the folder's own sequence (`take_folders.py`), not here."""
    records = project_records(data)
    song = song_container(records, arrange_run(records, track_count))
    if song is None:
        return []
    names = {r["object_id"]: r["name"] for r in read_tracks(data, track_count)}
    files, by_key = files_by_slot(records), region_records(records)
    payload = records[song.end].raw[HEADER:]
    found = (audio_region(payload, off, records, by_key, files, names) for off in entry_offsets(payload))
    return [r for r in found if r is not None]
