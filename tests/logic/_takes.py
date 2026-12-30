"""A take folder built onto a save, in the layout `take_folders.py` states: the tests' input for lanes, comps
and tracks no save on hand shows. What Logic itself writes is held by the goldens. A folder's audio is taken off the
tracks when it goes in, since no save places one region record twice."""

from __future__ import annotations

import shutil
import struct
from pathlib import Path

from _audio import tone
from _cli import source, written

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.arrange.tracklist import arrange_run, row_object
from logicxkit.logic.services.midi.midi import ENTRY_SLOT_AT, ENTRY_TICK_AT, MIDI_ENTRY, REGION_BAR_ONE
from logicxkit.logic.services.midi.midi_write import _place_entry, _template, _with_name
from logicxkit.logic.services.regions.audio_regions import (
    AUDIO_ENTRY, ENTRY_ORDINAL_AT, ENTRY_PIECE_AT, REGION_MUTE_AT, REGION_MUTE_BIT, entry_pair, read_audio_regions, region_records,
)
from logicxkit.logic.services.regions.audio_write import SELECTED
from logicxkit.logic.services.regions.regions import (
    ENTRY, TRACK_OBJECT_AT, TRACK_ROW_AT, entry_layout, entry_offsets, song_container,
)
from logicxkit.logic.services.regions.region_entry import identity_anchors
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.regions.take_lift import GNOS_FOLDER_AT, HOLDS_FOLDER, ROW_FLAGS_AT, SONG_FOLDER_FROM_END
from logicxkit.logic.services.regions.take_names import COMP_LANE
from logicxkit.logic.services.song.events import BAR_ONE
from logicxkit.logic.services.stream.recbuild import fresh_uuid, rec, with_key, with_owner, with_slot
from logicxkit.logic.services.stream.registry import GNOS_TAG
from logicxkit.logic.services.stream.sequence import free_seq_id, free_table_slot, index_table, sequences
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

ROW_COUNT_FROM_END, ROW_UNIT = 269, 60
PLAYING, NOT_PLAYING = (0x00140001, 0x0C, 0x00), (0x08140001, 0x00, 0x10)   # row flags, row +43, entry +12


def _audio_entry(data: bytes) -> bytes:
    """The song's first audio entry, the pattern of a lane's."""
    records = project_records(data)
    events = records[song_container(records, arrange_run(records)).end].raw[HEADER:]
    return next(events[off:off + ENTRY] for off in entry_offsets(events) if struct.unpack_from("<H", events, off)[0] == AUDIO_ENTRY)


def without_regions(data: bytes, pairs: set[tuple[int, int]]) -> bytes:
    """``data`` with the song's audio entries of those ``(file slot, piece)`` pairs taken off the tracks, their records kept."""
    records = project_records(data)
    end = song_container(records, arrange_run(records)).end
    events = records[end].raw[HEADER:]
    kept, at = b"", 0
    for off, markers in entry_layout(events):
        if struct.unpack_from("<H", events, off)[0] == AUDIO_ENTRY and entry_pair(events[off:off + ENTRY]) in pairs:
            for gone in (off, *markers):
                kept, at = kept + events[at:gone], gone + ENTRY
    out = [r.raw for r in records]
    out[end] = rec(b"qSvE", out[end], kept + events[at:])
    return reassemble(data, out)


def shape(e: bytearray, in_ms: int, in_curve: int, out_ms: int, out_curve: int, gain: int, delay: int) -> None:
    """The fades, a gain in whole dB and a delay in ticks on an audio entry, where `regions-a15` and `regions-b*` have them."""
    struct.pack_into("<HxbHxb", e, 72, out_ms, out_curve, in_ms, in_curve)
    struct.pack_into("<b", e, 52, gain)
    struct.pack_into("<i", e, 60, delay)


def with_take_folder(data: bytes, *, track: str, lanes: list[list[tuple[int, int, int]]], plays: int, start: int = BAR_ONE,
                     name: str = "Takes", kind: int = AUDIO_ENTRY, lane_objects: list[int] | None = None, comps: tuple[int, ...] = (),
                     placing_bits: tuple[int, int] = (0x10, 0), selected: bool = False, own: dict | None = None,
                     current: bool = False, shaped: dict | None = None) -> bytes:
    """``data`` with a take folder on ``track`` from absolute tick ``start``: a lane per list of
    ``(file slot, piece, ticks into the folder)``, lane ``plays`` (1-based) the playing one. ``kind`` is the type of
    the lanes' entries; ``lane_objects`` names another object than the track's on each lane's row. ``comps`` are the lanes
    whose row says comp, and ``placing_bits`` the `+12` and `+13` of the folder's own entry, ``selected`` its `+15` 0x80.
    ``own`` gives a take, by ``(file slot, piece)``, `flex` markers or an `automation` sequence of its own, and ``shaped``
    what `shape` writes on its entry. ``current``: the song names
    this folder's slot in the registry's `+232` and near the end of its own header, as it does the folder last opened."""
    audio = _audio_entry(data)
    data = without_regions(data, {(file_slot, piece) for lane in lanes for file_slot, piece, _ticks in lane})
    records = project_records(data)
    run = arrange_run(records)
    song = song_container(records, run)
    object_id = next(t["object_id"] for t in read_tracks(data) if t["name"] == track)
    row = next(k for k, i in enumerate(run, 1) if row_object(records[i].raw) == object_id)
    seqs = sequences(records)
    slot = free_table_slot(records[index_table(records)].raw[HEADER:], seqs)
    seq_id, template = free_seq_id(seqs), _template()
    song_events = records[song.end].raw[HEADER:]

    qesm = bytearray(_with_name(with_slot(template["qesm"], slot), name))
    struct.pack_into("<I", qesm, HEADER + 8, seq_id)
    struct.pack_into("<I", qesm, len(qesm) - ROW_COUNT_FROM_END, ROW_UNIT * len(lanes))
    rows, entries = [], []
    for n, lane in enumerate(lanes, 1):
        flags, mark, entry_mark = PLAYING if n == plays else NOT_PLAYING
        lane_row = bytearray(with_key(with_slot(records[run[row - 1]].raw, slot), n - 1))
        struct.pack_into("<I", lane_row, HEADER, flags - 1 + COMP_LANE if n in comps else flags)
        struct.pack_into("<I", lane_row, HEADER + 8, lane_objects[n - 1] if lane_objects else object_id)
        lane_row[HEADER + 24:HEADER + 40] = fresh_uuid()
        lane_row[HEADER + 43] = mark
        rows.append(bytes(lane_row))
        for file_slot, piece, ticks in lane:
            e = bytearray(audio)
            if (file_slot, piece) in (shaped or {}):
                shape(e, *shaped[file_slot, piece])
            has = (own or {}).get((file_slot, piece))
            struct.pack_into("<H", e, 0, MIDI_ENTRY if has == "not audio" else kind)
            struct.pack_into("<I", e, ENTRY_TICK_AT, REGION_BAR_ONE + ticks)
            e[12:16] = bytes([entry_mark, 0, 0, 0x20])
            struct.pack_into("<H", e, TRACK_OBJECT_AT, object_id)
            struct.pack_into("<H", e, TRACK_ROW_AT, n)
            struct.pack_into("<H", e, ENTRY_PIECE_AT, piece)
            struct.pack_into("<I", e, ENTRY_ORDINAL_AT, file_slot)
            if has == "automation":
                struct.pack_into("<I", e, ENTRY_SLOT_AT, slot + 1)
            entries += [bytes(e), *(identity_anchors(48000, 25.0) if has == "flex" else ())]
    qsve = with_slot(with_owner(template["qsve"], seq_id), slot)
    qsve = rec(b"qSvE", qsve, b"".join(entries) + qsve[HEADER:])

    placing = bytearray(template["entry"])
    struct.pack_into("<H", placing, 0, MIDI_ENTRY)
    struct.pack_into("<I", placing, ENTRY_TICK_AT, start - BAR_ONE + REGION_BAR_ONE)
    placing[12:16] = bytes([*placing_bits, 0, SELECTED * selected])
    struct.pack_into("<H", placing, TRACK_OBJECT_AT, object_id)
    struct.pack_into("<H", placing, TRACK_ROW_AT, row)
    struct.pack_into("<I", placing, ENTRY_SLOT_AT, slot)

    out = [r.raw for r in records]
    out[song.end] = rec(b"qSvE", out[song.end], _place_entry(song_events, bytes(placing)))
    folder_row = bytearray(out[run[row - 1]])
    folder_row[HEADER + ROW_FLAGS_AT] |= HOLDS_FOLDER
    out[run[row - 1]] = bytes(folder_row)
    if current:
        header = bytearray(out[song.start])
        struct.pack_into("<I", header, len(header) - SONG_FOLDER_FROM_END, slot)
        out[song.start] = bytes(header)
        at = next(i for i, r in enumerate(records) if r.tag == GNOS_TAG)
        out[at] = out[at][:HEADER + GNOS_FOLDER_AT] + struct.pack("<I", slot) + out[at][HEADER + GNOS_FOLDER_AT + 4:]
    last = max(t.end for t in seqs if t.slot < 1024 and t.start > song.start)
    out[last] += bytes(qesm) + b"".join(rows) + with_slot(template["marker"], slot) + qsve
    return reassemble(data, out)


def bundle_with_takes(key: str | Path, dest: Path, *folders: dict) -> Path:
    """A copy of public save ``key``, or of a bundle a test wrote, at ``dest`` with `with_take_folder`'s folders in it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source(key), dest)
    data_file = dest / "Alternatives/000/ProjectData"
    data = data_file.read_bytes()
    for folder in folders:
        data = with_take_folder(data, **folder)
    data_file.write_bytes(data)
    return dest


def recorded(test, key: str | Path, root: Path, track: str) -> tuple[Path, int, int]:
    """``key`` with two WAVs of its own on ``track``, each cut once, as two takes and a comp of them leave the records ->
    the bundle and the two file slots. A folder of the pairs ``(slot, 0)`` and ``(slot, 1)`` takes them off the track again."""
    names = ("take-a", "take-b")
    imports = [a for name in names for a in ("--audio", f"{track}:1:{tone(root / f'{name}.wav', 2)}")]
    bundle = written(test, "regions", key, *imports, out=root / "imported")
    numbers = [n for n, name in _numbers(bundle) if name in names]
    bundle = written(test, "regions", bundle, *(a for n in numbers for a in ("--split", f"{n}=1.5")), out=root / "recorded")
    slots = {r.name: r.file_slot for r in read_audio_regions(first_project_data(bundle))}
    return bundle, slots["take-a"], slots["take-b"]


def _numbers(bundle: Path) -> list[tuple[int, str]]:
    return [(loc.number, loc.region.name) for loc in listed(first_project_data(bundle))]


def with_mutes(data: bytes, mutes: dict[tuple[int, int], bool]) -> bytes:
    """``data`` with the Mute bit of each region record as ``mutes`` has it, by ``(file slot, piece)``."""
    records, out = project_records(data), []
    by_place = {i: pair for pair, i in region_records(records).items() if pair in mutes}
    for i, r in enumerate(records):
        raw = bytearray(r.raw)
        if i in by_place:
            raw[HEADER + REGION_MUTE_AT] = raw[HEADER + REGION_MUTE_AT] & ~REGION_MUTE_BIT | REGION_MUTE_BIT * mutes[by_place[i]]
        out.append(bytes(raw))
    return reassemble(data, out)


def with_take_numbers(data: bytes, numbers: dict[tuple[int, int], int]) -> bytes:
    """``data`` with the take number of each region record as ``numbers`` has it, by ``(file slot, piece)``."""
    records = project_records(data)
    out, pieces = [r.raw for r in records], region_records(records)
    for pair, number in numbers.items():
        at = pieces[pair]
        out[at] = out[at][:HEADER + 4] + bytes([number]) + out[at][HEADER + 5:]
    return reassemble(data, out)


def holding(data: bytes) -> list[str]:
    """The tracks whose row says it holds a take folder."""
    records = project_records(data)
    return [t["name"] for i, t in zip(arrange_run(records), read_tracks(data), strict=True) if records[i].raw[HEADER + ROW_FLAGS_AT] & HOLDS_FOLDER]


def lane_marks(data: bytes, folder) -> list[tuple]:
    """Per lane of a `TakeFolder`, from the raw records: its number, its row's silent bit and mark, its entries' `+12` and its
    region records' Mute bits."""
    records = project_records(data)
    triple = next(t for t in sequences(records) if t.slot == folder.slot)
    rows = [records[i].raw[HEADER:] for i in range(triple.start, triple.end) if records[i].tag == b"karT" and len(records[i].raw) > HEADER + 50]
    events, pieces, out = records[triple.end].raw[HEADER:], region_records(records), []
    for n, row in enumerate(rows, 1):
        entries = [events[at:at + ENTRY] for at in entry_offsets(events) if struct.unpack_from("<H", events, at + TRACK_ROW_AT)[0] == n]
        out.append((n, bool(struct.unpack_from("<I", row)[0] & 0x08000000), row[43] & 0x0C, {e[12] & 0x10 for e in entries},
                    {bool(records[pieces[entry_pair(e)]].raw[HEADER + 5] & 2) for e in entries if entry_pair(e) in pieces}))
    return out


def moved(before: bytes, after: bytes) -> set[int]:
    """The slots of the folders whose lanes' marks differ between two states of one project; an assertion where anything
    else does: another record, another byte of a folder's rows and entries, or a region record of no lane there."""
    was, now = project_records(before), project_records(after)
    assert [(r.tag, len(r.raw)) for r in was] == [(r.tag, len(r.raw)) for r in now]
    triples = {i: t for t in sequences(was) for i in range(t.start, t.end + 1)}
    changed = {i: {k - HEADER for k in range(len(a.raw)) if a.raw[k] != b.raw[k]} for i, (a, b) in enumerate(zip(was, now, strict=True)) if a.raw != b.raw}
    slots, pairs = set(), {i: pair for pair, i in region_records(was).items()}
    for i, at in changed.items():
        if was[i].tag == b"karT":
            assert at <= {3, 43}, (i, at)
            slots.add(triples[i].slot)
        elif was[i].tag == b"qSvE":
            assert at <= {off + 12 for off in entry_offsets(was[i].raw[HEADER:])}, (i, at)
            slots.add(triples[i].slot)
        else:
            assert i in pairs and at <= {5, *range(42, 50)}, (was[i].tag, i, at)
    held = {entry_pair(events[at:at + ENTRY]) for t in sequences(was) if t.slot in slots for events in [was[t.end].raw[HEADER:]] for at in entry_offsets(events)}
    assert {pairs[i] for i in changed if i in pairs} <= held
    return slots
