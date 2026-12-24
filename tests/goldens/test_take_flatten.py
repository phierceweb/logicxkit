"""A take folder flattened, held to Logic 13.0.1's own Flatten of the same save (2026-12-23): every record of the write
equals Logic's but for the fields named here, which are the undo log, stamps, the selection and the save's own name, and
the empty automation sequence Logic gives a comp's pieces. And every folder of the owner's songs: the regions left are the
ones the lane played, at its ticks, and nothing else on the song moves."""

import struct
import unittest
from collections import Counter

import _goldens
from _cli import count, data

from logicxkit.logic.services.arrange.environment import ENV_TAG
from logicxkit.logic.services.midi.midi import ENTRY_LOOP_LENGTH_AT, ENTRY_SLOT_AT
from logicxkit.logic.services.midi.midi_write import name_end
from logicxkit.logic.services.regions.audio_regions import (
    AUDIO_ENTRY, FILE_TAG, FORMAT_AT, PATH_AT, REGION_TAG, entry_pair, magic_at, read_audio_regions, region_key,
)
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_container
from logicxkit.logic.services.regions.take_flatten import flatten
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.arrange.tracklist import arrange_run, row_object
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.recbuild import slot_of
from logicxkit.logic.services.stream.registry import GNOS_TAG, SLOT_TYPE, TIME_STRIDE, UUID_STRIDE, run_entries
from logicxkit.logic.services.stream.sequence import sequences
from logicxkit.logic.services.stream.stream import HEADER, project_records

PAIRS = (("takes-a04-comp-13-0-1-logic", "takes-a05-flatten-13-0-1-logic"),
         ("takes-a06-row-packed-13-0-1-logic", "takes-a07-row-flatten-13-0-1-logic"))
SONGS = ("takes-tracked", "mix-01", "mix-01-12-4", "mix-01-13-0", "mix-03", "mix-03-12-4", "mix-03-13-0", "logic-11-2-a-converted")
UNDO = (b"lESU", b"ktSU")
NO_SLOT = bytes(4 * [0xFF])


def flattened(d: bytes, tracks: int) -> tuple[bytes, list]:
    keys = []
    while folders := read_take_folders(d, tracks):
        d, key = flatten(d, folders[0], tracks)
        keys.append(key)
    return d, keys


def blanked(raw: bytes, *spans: tuple[int, int]) -> bytes:
    out = bytearray(raw)
    for at, size in spans:
        out[at:at + size] = bytes(size)
    return bytes(out)


def filled(g: bytes, automation: set[int]) -> list:
    """The registry's sequence slots in each run, and whether each has an id; without those of ``automation``."""
    return [[(slot, any(g[at + 8:at + stride])) for at, slot in run_entries(g, SLOT_TYPE, stride) if slot not in automation]
            for stride in (UUID_STRIDE, TIME_STRIDE)]


def audio(d: bytes) -> list[bytes]:
    """The song's audio entries."""
    records = project_records(d)
    events = records[song_container(records, arrange_run(records)).end].raw[HEADER:]
    return [events[at:at + ENTRY] for at in entry_offsets(events) if struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY]


def comparable(d: bytes) -> list[tuple]:
    """The records of a save with what is not a writer's taken out: see the module's first lines."""
    records = project_records(d)
    song = song_container(records, arrange_run(records))
    events = records[song.end].raw[HEADER:]
    named = {struct.unpack_from("<I", events, at + ENTRY_SLOT_AT)[0] for at in entry_offsets(events)
             if struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY}
    automation = {i for t in sequences(records) if t.slot in named for i in range(t.start, t.end + 1)}
    slots = {slot_of(records[i].raw) for i in automation}
    out = []
    for i, r in enumerate(records):
        raw = r.raw
        if r.tag in UNDO or i in automation:
            continue
        if r.tag == GNOS_TAG:
            out.append((r.tag, filled(raw[HEADER:], slots), raw[HEADER + 232:HEADER + 236]))
            continue
        if i == song.start:                                  # its name is the save's; 152 and 99 to 75 bytes before its end, the selection
            raw = blanked(raw[HEADER + name_end(raw[HEADER:]):], (-152, 1), (-99, 24))
        elif i == song.end:
            spans = [(HEADER + at + 15, 1) for at in entry_offsets(events)]
            spans += [(HEADER + at + ENTRY_LOOP_LENGTH_AT, 8) for at in entry_offsets(events)
                      if struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY]
            raw = blanked(raw, *spans)
        elif r.tag == FILE_TAG:
            raw = blanked(raw, (HEADER + magic_at(raw[HEADER:]) + PATH_AT, FORMAT_AT - PATH_AT - 62))
        elif r.tag == REGION_TAG:
            raw = blanked(raw, (HEADER + 42, 8))
        elif r.tag == ENV_TAG:
            raw = blanked(raw, (HEADER + 154, 1))
        out.append((r.tag, raw))
    return out


@_goldens.needs(*(key for pair in PAIRS for key in pair))
class AsLogicFlattensTest(unittest.TestCase):
    def test_every_record_is_logics(self):
        for before, after in PAIRS:
            with self.subTest(before):
                ours, _keys = flattened(data(before), count(before))
                got, want = comparable(ours), comparable(data(after))
                self.assertEqual([r[0] for r in got], [r[0] for r in want])
                for n, (a, b) in enumerate(zip(got, want, strict=True)):
                    self.assertEqual(a, b, f"record {n}, {a[0]}")

    def test_the_flag_and_loop_length_the_comparison_leaves_out(self):
        """Of the pieces alone: Logic gives one whose loop length was 0 the value of no loop, and ours stays 0."""
        found = []
        for before, after in PAIRS:
            d, tracks = data(before), count(before)
            pairs = {(r.file_slot, r.piece) for f in read_take_folders(d, tracks) for r in f.playing.regions}
            ours, logic = ({entry_pair(e): (e[15] & 0x7F, e[ENTRY_LOOP_LENGTH_AT:ENTRY_LOOP_LENGTH_AT + 4].hex()) for e in audio(x)}
                           for x in (flattened(d, tracks)[0], data(after)))
            found += [(ours[pair], logic[pair]) for pair in sorted(pairs)]
        self.assertEqual(Counter(found), {((0x20, "ffffff3f"), (0x20, "ffffff3f")): 4, ((0x20, "00000000"), (0x20, "ffffff3f")): 1})

    def test_the_comparison_sees_what_a_flatten_changes(self):
        """The save before the flatten is not equal to the one after under the same comparison."""
        for before, after in PAIRS:
            a, b = Counter(map(repr, comparable(data(before)))), Counter(map(repr, comparable(data(after))))
            gone = [text[3:7] for text in (a - b)]
            self.assertTrue({"qSvE", "karT", "gnoS", "gRuA"} <= set(gone), gone)


@_goldens.needs(*SONGS)
class OwnersFoldersTest(unittest.TestCase):
    def test_the_track_holds_what_the_lane_played_and_the_song_nothing_else_new(self):
        for key in SONGS:
            with self.subTest(key):
                before, tracks = data(key), count(key)
                folders = read_take_folders(before, tracks)
                self.assertTrue(folders)
                after, keys = flattened(before, tracks)
                plays = Counter((f.track, f.row, r.start, r.frames, r.offset, r.file_slot, r.piece)
                                for f in folders for r in f.playing.regions)
                was, now = (Counter((r.track, r.row, r.start, r.frames, r.offset, r.file_slot, r.piece) for r in read_audio_regions(d, tracks))
                            for d in (before, after))
                self.assertEqual(now - was, plays)
                self.assertEqual(was - now, Counter())
                self.assertEqual(regressions(before, after, removed=keys, track_counts=(tracks, tracks)), [])

    def test_one_folder_flattened_leaves_the_rest_of_the_song(self):
        """Each folder on its own: which rows say they hold one, the takes stamped together, and every other record as it was."""
        several = 0
        for key in SONGS:
            d, tracks = data(key), count(key)
            folders = read_take_folders(d, tracks)
            several += len({f.object_id for f in folders}) > 1
            for f in folders:
                with self.subTest(key, row=f.row):
                    after, _key = flatten(d, f, tracks)
                    left = {g.object_id for g in read_take_folders(after, tracks)}
                    was, now = ([r for r in project_records(x)] for x in (d, after))
                    rows = [[(row_object(rs[i].raw), rs[i].raw[HEADER + 40] & 0x10) for i in arrange_run(rs, tracks)] for rs in (was, now)]
                    self.assertEqual(rows[1], [(o, 0 if o == f.object_id and o not in left else bit) for o, bit in rows[0]])
                    takes = {(r.file_slot, r.piece) for lane in f.lanes for r in lane.regions}
                    keys = [{region_key(r.raw): r.raw for r in rs if r.tag == REGION_TAG} for rs in (was, now)]
                    self.assertEqual({k for k in keys[0] if keys[0][k] != keys[1][k]}, takes)
                    stamps = {keys[1][k][HEADER + 42:HEADER + 50] for k in takes}
                    self.assertEqual((len(stamps), stamps & {keys[0][k][HEADER + 42:HEADER + 50] for k in takes}), (1, set()))
        self.assertGreater(several, 1)

    def test_the_gate_counts_the_takes_left_behind_when_their_folder_is_not_declared(self):
        key, two = SONGS[0], (count(SONGS[0]),) * 2
        after, keys = flattened(data(key), count(key))
        found = regressions(data(key), after, removed=keys[1:], track_counts=two)
        self.assertTrue(any("region record" in line for line in found), found)


if __name__ == "__main__":
    unittest.main()
