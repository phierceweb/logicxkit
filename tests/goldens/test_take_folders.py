"""Take folders as Logic wrote them, on the owner's saves: where each sits, its lanes, their audio and the lane that
plays, against facts read from the raw records by another rule — the playing lane from the lanes' entries, where the
reader takes it from their rows. And none on public saves whose sequences are something else. On Logic 13.0.1's public
saves of 2026-12-23 (two regions packed, the other take chosen, a comp swiped, then flattened, unpacked, merged) what a
comp plays is held to the regions Logic's own Flatten left."""

import unittest

import _goldens

from logicxkit.logic.services.project.project import project_metadata
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.regions.regions import row_count
from logicxkit.logic.services.regions.take_folders import TakeFolder, read_take_folders
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import project_records
from logicxkit.logicx import project_data

OWNERS = ("takes-tracked", "mix-01", "mix-01-12-4", "mix-01-13-0", "mix-03", "mix-03-12-4", "mix-03-13-0", "meter-song",
          "logic-11-2-a-converted")
NONE = ("regions-a04-audio-split-logic", "midi-two-notes-logic", "drummer-20-acoustic-13-0-logic",
        "stack-folder-around-summing-after-logic", "arrangement-gaps-resave")
BASE, PACKED, OTHER, COMP, FLAT, ROW, ROW_FLAT, UNPACKED, MERGED = PUBLIC = tuple(
    f"takes-a{step}-13-0-1-logic" for step in ("01-base", "02-packed", "03-other-take", "04-comp", "05-flatten", "06-row-packed",
                                                 "07-row-flatten", "08-unpack", "09-merge"))
BAR, FRAMES = 3840, 88200                               # a bar's ticks, and its frames at 120 bpm and 44.1 kHz


def as_fact(f: TakeFolder) -> dict:
    return {"name": f.name, "row": f.row, "start": f.start, "plays": f.playing and f.playing.number,
            "lanes": [[[r.file_slot, r.piece, r.start, r.frames, r.offset] for r in lane.regions] for lane in f.lanes],
            "takes": [f.take_of(r) for r in f.playing.regions] if f.playing else None}


@_goldens.needs(*OWNERS)
class OwnersFoldersTest(unittest.TestCase):
    def test_every_folder_lane_and_piece(self):
        for key in OWNERS:
            with self.subTest(key):
                path = _goldens.path(key)
                data = project_data(path)
                folders = read_take_folders(data, project_metadata(path).get("tracks"))
                self.assertEqual([as_fact(f) for f in folders], _goldens.fact(key, "take_folders"))
                self.assertEqual({lane.unread for f in folders for lane in f.lanes}, {0})

    def test_a_folders_header_counts_its_lanes_as_the_songs_counts_its_tracks(self):
        for key in (k for k in OWNERS if k != "meter-song"):         # its format 2000 headers are five bytes shorter
            with self.subTest(key):
                path = _goldens.path(key)
                data = project_data(path)
                records = project_records(data)
                seqs = sequences(records)
                for f in read_take_folders(data, project_metadata(path).get("tracks")):
                    self.assertEqual(row_count(records, triple_by_slot(seqs, f.slot)), len(f.lanes))


def folders_of(key: str) -> list[TakeFolder]:
    path = _goldens.path(key)
    return read_take_folders(project_data(path), project_metadata(path).get("tracks"))


def stretches(regions) -> list[tuple]:
    return [(r.start, r.frames, r.offset, r.file.name) for r in sorted(regions, key=lambda r: r.start)]


def on_track(key: str, track: str) -> list[tuple]:
    """The audio regions Logic lists on ``track``, outside any folder."""
    return stretches(loc.region for loc in listed(project_data(_goldens.path(key))) if loc.audio and loc.region.track == track)


@_goldens.needs(*PUBLIC)
class PublicFoldersTest(unittest.TestCase):
    def test_every_folder_lane_and_piece(self):
        for key in PUBLIC:
            with self.subTest(key):
                folders = folders_of(key)
                self.assertEqual([as_fact(f) for f in folders], _goldens.fact(key, "take_folders"))
                self.assertEqual({lane.unread for f in folders for lane in f.lanes}, {0} if folders else set())
        self.assertEqual({key: len(folders_of(key)) for key in PUBLIC},
                         {BASE: 0, PACKED: 1, OTHER: 1, COMP: 1, FLAT: 0, ROW: 1, ROW_FLAT: 0, UNPACKED: 0, MERGED: 0})

    def test_logic_names_the_folder_by_what_plays(self):
        """The folder's name in Logic's own window after the step, read from its accessibility tree."""
        for key in (OTHER, COMP):
            with self.subTest(key):
                (folder,) = folders_of(key)
                self.assertTrue(_goldens.fact(key, "shown")["folder_named"].endswith(folder.playing.regions[0].name))

    def test_selecting_the_next_take_changes_the_lane_that_plays(self):
        (packed,), (other,) = folders_of(PACKED), folders_of(OTHER)
        self.assertEqual(_goldens.fact(OTHER, "undo_steps")[-1], "Select Next Take or Comp")
        self.assertEqual((packed.playing.number, other.playing.number, len(packed.lanes)), (2, 1, 2))

    def test_the_comp_is_a_bar_of_the_other_take_inside_the_first(self):
        """It was swiped over the second bar of the take that did not play."""
        (folder,) = folders_of(COMP)
        first, other = (lane.regions[0].file.name for lane in folder.lanes[:2])
        self.assertEqual(stretches(folder.playing.regions), [(38400, FRAMES, 0, first), (38400 + BAR, FRAMES, FRAMES, other),
                                                             (38400 + 2 * BAR, 2 * FRAMES, 2 * FRAMES, first)])
        self.assertEqual([folder.take_of(r) for r in folder.playing.regions], [1, 2, 1])

    def test_logics_flatten_leaves_the_stretches_the_comp_plays(self):
        (folder,) = folders_of(COMP)
        self.assertEqual(on_track(FLAT, folder.track), stretches(folder.playing.regions))
        self.assertEqual(on_track(COMP, folder.track), [])

    def test_a_row_of_regions_packs_to_one_lane_and_flattens_back(self):
        (folder,) = folders_of(ROW)
        self.assertEqual((len(folder.lanes), folder.playing.number), (1, 1))
        self.assertEqual(stretches(folder.playing.regions), on_track(FLAT, folder.track))
        self.assertEqual(on_track(ROW_FLAT, folder.track), on_track(FLAT, folder.track))

    def test_unpacking_puts_each_take_on_a_track_of_its_own(self):
        (folder,) = folders_of(COMP)
        takes = sorted(stretches(lane.regions) for lane in folder.lanes[:2])
        self.assertEqual(sorted(on_track(UNPACKED, track) for track in ("Audio 4", "Audio 5")), takes)
        self.assertEqual(on_track(UNPACKED, folder.track), stretches(folder.playing.regions))

    def test_flatten_and_merge_leaves_one_region_of_a_file_logic_wrote(self):
        (folder,) = folders_of(COMP)
        self.assertEqual(on_track(MERGED, folder.track), [(38400, 4 * FRAMES, 0, "Audio 1 - Comp A.wav")])


@_goldens.needs(*NONE)
class NoFolderTest(unittest.TestCase):
    def test_saves_without_one(self):
        for key in NONE:
            with self.subTest(key):
                self.assertEqual(read_take_folders(project_data(_goldens.path(key))), [])


if __name__ == "__main__":
    unittest.main()
