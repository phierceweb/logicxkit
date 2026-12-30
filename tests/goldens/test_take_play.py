"""`takes --play`, held to Logic 13.0.1's own choice in a folder's menu (2026-12-23 and 28, one choice a save): every record of the
write equals Logic's but for the undo log, stamps, the numbers Logic gives its sequences, the selection, the registry and the
save's own name. And every take folder of the owner's songs: each lane made the one that plays and back."""

import unittest

import _goldens
from _cli import count, data
from _takes import lane_marks, moved

from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.regions.audio_regions import FILE_TAG, FORMAT_AT, PATH_AT, REGION_TAG, SIZE_AT, magic_at
from logicxkit.logic.services.regions.regions import entry_offsets, song_container
from logicxkit.logic.services.regions.take_flatten import flatten
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.regions.take_play import play_lane
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.registry import GNOS_TAG
from logicxkit.logic.services.stream.stream import HEADER, OWNER_OFF, project_records

STEPS = tuple((f"takes-{a}-13-0-1-logic", f"takes-{b}-13-0-1-logic", lane) for a, b, lane in (
    ("a02-packed", "a03-other-take", 1), ("a04-comp", "b01-comp-to-take", 2), ("b01-comp-to-take", "b02-take-to-comp", 3),
    ("b03-three-tracks-packed", "b04-third-lane", 3), ("b04-third-lane", "b05-first-lane", 1)))
KEYS = sorted({key for before, after, _lane in STEPS for key in (before, after)})
SONGS = ("takes-tracked", "mix-01", "mix-01-12-4", "mix-01-13-0", "mix-03", "mix-03-12-4", "mix-03-13-0", "logic-11-2-a-converted")
NOT_OURS = (b"lESU", b"ktSU", GNOS_TAG)                      # the undo log, its count, the registry
ROW_SELECTED = 0x40


def comparable(d: bytes, tracks: int) -> list[tuple]:
    records = project_records(d)
    run = arrange_run(records, tracks)
    song = song_container(records, run)
    out = []
    for i, r in enumerate(records):
        if r.tag in NOT_OURS or i == song.start:              # the song container's header: the save's name and the selection
            continue
        raw = bytearray(r.raw)
        if r.tag == b"qeSM":
            raw[HEADER + 8:HEADER + 12] = bytes(4)
        elif r.tag == b"qSvE":
            raw[OWNER_OFF:OWNER_OFF + 4] = bytes(4)
            for at in entry_offsets(r.raw[HEADER:]):
                raw[HEADER + at + 15] = 0
                if i == song.end:
                    raw[HEADER + at + 13] &= ~1
        elif i in run:
            raw[HEADER + 43] &= ~ROW_SELECTED
        elif r.tag == FILE_TAG:
            at = HEADER + magic_at(r.raw[HEADER:])
            raw[at + PATH_AT:at + FORMAT_AT - 62] = bytes(FORMAT_AT - 62 - PATH_AT)
            raw[at + SIZE_AT:at + SIZE_AT + 4] = bytes(4)     # of the WAV on disk, which Logic adds to between two sessions
        elif r.tag == REGION_TAG:
            raw[HEADER + 42:HEADER + 50] = bytes(8)
        out.append((r.tag, bytes(raw)))
    return out


def untimed(d: bytes) -> list[bytes]:
    """The records, a region's without the time of its last edit."""
    return [r.raw[:HEADER + 42] + r.raw[HEADER + 50:] if r.tag == REGION_TAG else r.raw for r in project_records(d)]


def only_folder(d: bytes, tracks: int):
    (folder,) = read_take_folders(d, tracks)
    return folder


@_goldens.needs(*KEYS)
class AsLogicChoosesTest(unittest.TestCase):
    def test_every_record_is_logics(self):
        for before, after, lane in STEPS:
            with self.subTest(after):
                d, tracks = data(before), count(before)
                got, want = comparable(play_lane(d, only_folder(d, tracks), lane), tracks), comparable(data(after), count(after))
                self.assertEqual([tag for tag, _raw in got], [tag for tag, _raw in want])
                for n, (a, b) in enumerate(zip(got, want, strict=True)):
                    self.assertEqual(a, b, f"record {n}, {a[0]}")

    def test_the_comparison_sees_what_a_choice_changes(self):
        for before, after, _lane in STEPS:
            a, b = comparable(data(before), count(before)), comparable(data(after), count(after))
            self.assertEqual({x[0] for x, y in zip(a, b, strict=True) if x != y}, {b"karT", b"qSvE", b"gRuA"}, after)

    def test_a_choice_stamps_the_regions_of_the_two_lanes_as_logic_does(self):
        def stamped(was: bytes, now: bytes) -> list[int]:
            return [i for i, (a, b) in enumerate(zip(project_records(was), project_records(now), strict=False))
                    if a.tag == REGION_TAG and a.raw[HEADER + 42:HEADER + 50] != b.raw[HEADER + 42:HEADER + 50]]
        for before, after, lane in STEPS:
            d = data(before)
            ours, logics = play_lane(d, only_folder(d, count(before)), lane), data(after)
            self.assertEqual(stamped(d, ours), stamped(d, logics), after)
            times = [{project_records(x)[i].raw[HEADER + 42:HEADER + 50][::-1] for i in stamped(d, x)} for x in (ours, logics)]
            self.assertEqual((len(times[0]), max(times[1]) < min(times[0]) < bytes([2] + 7 * [0])), (1, True), times)


@_goldens.needs(*SONGS)
class OwnersFoldersTest(unittest.TestCase):
    def test_each_lane_plays_alone_and_the_first_choice_comes_back(self):
        chosen = 0
        for key in SONGS:
            d, tracks = data(key), count(key)
            for n, folder in enumerate(read_take_folders(d, tracks)):
                with self.subTest(key, row=folder.row):
                    self.assertIs(play_lane(d, folder, folder.playing.number), d)
                    for lane in (each for each in folder.lanes if each != folder.playing):
                        after = play_lane(d, folder, lane.number)
                        now = read_take_folders(after, tracks)[n]
                        self.assertEqual([marks[1:] for marks in lane_marks(after, now)],
                                         [(False, 0x0C, {0}, {False}) if each == lane else (True, 0, {0x10}, {True}) for each in folder.lanes])
                        self.assertEqual(moved(d, after), {folder.slot})
                        self.assertEqual(regressions(d, after, track_counts=(tracks, tracks)), [])
                        back = play_lane(after, now, folder.playing.number)
                        again = play_lane(back, read_take_folders(back, tracks)[n], lane.number)
                        self.assertEqual(untimed(again), untimed(after))
                        chosen += 1
        self.assertGreater(chosen, len(SONGS))

    def test_a_flatten_of_the_copy_keeps_the_lane_chosen(self):
        kept = 0
        for key in SONGS:
            d, tracks = data(key), count(key)
            for n, folder in enumerate(read_take_folders(d, tracks)):
                for lane in (each for each in folder.lanes if each != folder.playing):
                    after = play_lane(d, folder, lane.number)
                    try:
                        flat, _key = flatten(after, read_take_folders(after, tracks)[n], tracks)
                    except ValueError as e:
                        self.assertIn("automation of its own", str(e))
                        continue
                    kept += 1
                    self.assertEqual(len(read_take_folders(flat, tracks)), len(read_take_folders(d, tracks)) - 1)
        self.assertGreater(kept, 0)


if __name__ == "__main__":
    unittest.main()
