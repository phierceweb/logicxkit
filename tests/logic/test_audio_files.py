"""What uses each audio file of a project, in every alternative, and where the file is on disk (`services/project/audio_files.py`)."""

import contextlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _audio_files import THREE, TONE, TONE2, TONE_1, downmixed, off_the_tracks, on_disk, recorded_in, save, slots, song
from _takes import with_take_folder

from logicxkit.logic.services.project.audio_files import HIDDEN, PLAYED, TAKE, UNPLAYED, Use, natural, song_files, unlisted_files
from logicxkit.logic.services.regions.audio_regions import read_audio_files
from logicxkit.logicx import project_data

HIDES = "regions-b29-underneath-moved-bar-2-logic"         # Audio 3 has a second track alternative, not showing, with audio on it
TILDE = "regions-c01-faded-base-logic"                     # one file, in a folder Logic wrote as `~/…`


def renamed(data: bytes, names: dict[str, str]) -> bytes:
    """``data`` with file records naming another file, its name as long as the one before."""
    for old, new in names.items():
        assert len(old) == len(new) and old.encode("utf-16-le") in data, (old, new)
        data = data.replace(old.encode("utf-16-le"), new.encode("utf-16-le"))
    return data


class Songs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def files(self, *alternatives: bytes, **disk):
        self.bundle = song(self.root, *alternatives, **disk)
        return {f.name: f for f in song_files(self.bundle)}

    def states(self, *alternatives: bytes) -> dict:
        return {name: f.state for name, f in self.files(*alternatives).items()}


@_goldens.needs(THREE, HIDES)
class UsesTest(Songs):
    def test_a_file_a_region_on_a_track_plays(self):
        files = self.files(save())
        self.assertEqual({n: f.uses for n, f in files.items()}, {
            TONE: {"000": Use(PLAYED, 1, ("Audio 2",))}, TONE_1: {"000": Use(PLAYED, 1, ("Audio 3",))},
            TONE2: {"000": Use(PLAYED, 1, ("Audio 3",))}})

    def test_a_file_no_region_plays(self):
        files = self.files(off_the_tracks(save(), TONE))
        self.assertEqual(files[TONE].uses, {"000": Use(UNPLAYED)})
        self.assertEqual({n: f.state for n, f in files.items()}, {TONE: UNPLAYED, TONE_1: PLAYED, TONE2: PLAYED})

    def test_the_lane_that_plays_plays_its_file_and_the_other_lanes_hold_theirs(self):
        data = save()
        at = slots(data)
        folder = with_take_folder(data, track="Audio 1", lanes=[[(at[TONE], 0, 0)], [(at[TONE2], 0, 0)]], plays=2)
        files = self.files(folder)
        self.assertEqual(files[TONE].uses, {"000": Use(TAKE, 1, ("Audio 1",))})
        self.assertEqual(files[TONE2].uses, {"000": Use(PLAYED, 1, ("Audio 1",))})
        self.assertEqual(files[TONE_1].state, PLAYED)

    def test_a_folder_that_marks_no_lane_as_playing_holds_every_file(self):
        data = save()
        folder = with_take_folder(data, track="Audio 1", lanes=[[(slots(data)[TONE], 0, 0)]], plays=9)
        self.assertEqual(self.files(folder)[TONE].state, TAKE)

    def test_a_file_only_a_track_alternative_that_is_not_showing_holds(self):
        data = recorded_in(off_the_tracks(save(HIDES), TONE_1), "Audio Files")
        self.assertEqual(self.states(data), {TONE: PLAYED, TONE_1: HIDDEN, TONE2: PLAYED})

    def test_the_downmix_of_a_multitrack_set_is_hidden(self):
        """No track plays it, and Logic lists it among the files in use."""
        self.assertEqual(self.states(downmixed(off_the_tracks(save(), TONE), TONE)), {TONE: HIDDEN, TONE_1: PLAYED, TONE2: PLAYED})

    def test_a_downmix_put_on_a_track_is_played(self):
        self.assertEqual(self.states(downmixed(save(), TONE)), {TONE: PLAYED, TONE_1: PLAYED, TONE2: PLAYED})

    def test_a_file_whose_regions_are_all_muted(self):
        files = self.files(save(HIDES))
        self.assertEqual(files[TONE_1].uses, {"000": Use(PLAYED, 1, ("Audio 3",), muted=True)})
        self.assertEqual(files[TONE2].uses, {"000": Use(PLAYED, 2, ("Audio 3",))})


@_goldens.needs(THREE, "audio-one-region-logic")
class AlternativesTest(Songs):
    def test_a_file_one_alternative_plays_is_played(self):
        for order in ((0, 1), (1, 0)):
            with self.subTest(order):
                self.root = self.root / f"order-{order[0]}"
                both = (save(), off_the_tracks(save(), TONE, TONE2))
                files = self.files(*(both[i] for i in order))
                self.assertEqual({n: f.state for n, f in files.items()}, {TONE: PLAYED, TONE_1: PLAYED, TONE2: PLAYED})
                self.assertEqual([files[TONE].uses[f"{n:03d}"].state for n in range(2)], [(PLAYED, UNPLAYED)[i] for i in order])

    def test_a_file_only_one_alternative_names(self):
        files = self.files(off_the_tracks(save("audio-one-region-logic"), TONE), save())
        self.assertEqual(sorted(files), sorted([TONE, TONE_1, TONE2]))
        self.assertEqual(list(files[TONE].uses), ["000", "001"])
        self.assertEqual(list(files[TONE2].uses), ["001"])

    def test_the_alternatives_come_in_their_order(self):
        """A disk lists ten folders in an order of its own."""
        self.assertEqual(list(self.files(*[save()] * 10)[TONE].uses), [f"{n:03d}" for n in range(10)])


class NaturalOrderTest(unittest.TestCase):
    def test_numbers_as_numbers(self):
        names = ["Bass#10", "Bass", "Bass#9", "Bass#9 bip", "Alto#2", "2 Bass", "10 Bass"]
        self.assertEqual(sorted(names, key=natural), ["2 Bass", "10 Bass", "Alto#2", "Bass", "Bass#9", "Bass#9 bip", "Bass#10"])

    def test_a_figure_that_is_no_number(self):
        self.assertEqual(sorted(["5²3", "5"], key=natural), ["5", "5²3"])


@_goldens.needs(THREE)
class OnDiskTest(Songs):
    def test_inside_the_bundle_beside_it_and_missing(self):
        files = self.files(save(), inside={TONE: 100}, beside={TONE_1: 200})
        media, beside = self.bundle / "Media/Audio Files", self.root / "Audio Files"
        self.assertEqual((files[TONE].path, files[TONE].size), ((media / TONE).resolve(), 100))
        self.assertEqual((files[TONE_1].path, files[TONE_1].size), ((beside / TONE_1).resolve(), 200))
        self.assertEqual((files[TONE2].path, files[TONE2].size), (None, 353622))

    def test_a_copy_finds_its_own_audio_before_the_song_it_was_copied_from(self):
        elsewhere = self.root / "Other.logicx/Media/Audio Files"
        on_disk(elsewhere, {TONE: 1, TONE_1: 2})
        files = self.files(save(folder=str(elsewhere)), inside={TONE: 100})
        self.assertEqual((files[TONE].size, files[TONE_1].size), (100, 2))
        self.assertEqual(files[TONE_1].path, (elsewhere / TONE_1).resolve())

    def test_through_a_link_to_the_bundle(self):
        self.files(save(), beside={TONE: 100})
        link = self.root / "links/Song.logicx"
        link.parent.mkdir()
        link.symlink_to(self.bundle)
        self.assertEqual({f.name: (f.size, f.outside) for f in song_files(link)}[TONE], (100, False))

    def test_an_audio_folder_that_is_a_link_is_the_projects_own(self):
        drive = (self.root / "Drive").resolve()
        on_disk(drive, {TONE: 100, "spare.wav": 1})
        (self.root / "Audio Files").symlink_to(drive)
        files = self.files(save())
        self.assertEqual((files[TONE].path, files[TONE].outside), (drive / TONE, False))
        self.assertEqual([p.name for p in unlisted_files(self.bundle, files.values())], ["spare.wav"])

    @_goldens.needs(TILDE)
    def test_a_folder_under_the_home_folder_is_recorded_with_a_tilde(self):
        """As Logic 12.4 saved it: `~/…/Audio Files`."""
        data = project_data(_goldens.path(TILDE))
        (recorded,) = read_audio_files(data)
        self.assertTrue(recorded.folder.startswith("~/"))
        place = self.root / "home" / recorded.folder.removeprefix("~/")
        on_disk(place, {recorded.name: 7})
        with mock.patch.dict(os.environ, {"HOME": str(self.root / "home")}):
            (file,) = song_files(song(self.root, data, key=TILDE))
        self.assertEqual((file.path, file.size, file.outside), ((place / recorded.name).resolve(), 7, True))

    def test_the_audio_folder_the_command_is_run_beside_is_another_songs(self):
        on_disk(self.root / "another song/Audio Files", {TONE: 1})
        with contextlib.chdir(self.root / "another song"):
            self.assertIsNone(self.files(save())[TONE].path)

    def test_a_file_in_a_folder_of_the_audio_folder(self):
        files = self.files(save(), inside={f"Older/{TONE}": 100})
        self.assertEqual(files[TONE].size, 100)
        self.assertEqual(unlisted_files(self.bundle, files.values()), [])

    def test_a_folder_deeper_too_the_bundles_own_audio_comes_first(self):
        files = self.files(save(), inside={TONE: 1, f"Older/{TONE_1}": 2}, beside={TONE: 3, f"Older/{TONE_1}": 4})
        self.assertEqual((files[TONE].size, files[TONE_1].size), (1, 2))

    def test_the_place_the_record_names_before_the_same_name_elsewhere_in_the_folder(self):
        files = self.files(save(folder="Audio Files/Older"), beside={TONE: 1, f"Older/{TONE}": 2})
        self.assertEqual(files[TONE].size, 2)
        self.assertEqual(unlisted_files(self.bundle, files.values()), [(self.root / "Audio Files" / TONE).resolve()])

    def test_two_records_of_one_file_are_one_file(self):
        """The first alternative keeps the file beside the bundle and does not play it, the second names it by its full path."""
        beside = self.root / "Audio Files"
        files = song_files(song(self.root, off_the_tracks(save(), TONE), save(folder=str(beside)), beside={TONE: 1, TONE_1: 1, TONE2: 1}))
        self.assertEqual([(f.name, f.state) for f in files], [(TONE, PLAYED), (TONE2, PLAYED), (TONE_1, PLAYED)])

    def test_one_missing_file_two_alternatives_spell_in_two_ways_is_one(self):
        """A Mac's disk takes both for one name."""
        files = song_files(song(self.root, save(), renamed(save(), {TONE: TONE.upper()})))
        self.assertEqual([(f.name, list(f.uses)) for f in files], [(TONE, ["000", "001"]), (TONE2, ["000", "001"]), (TONE_1, ["000", "001"])])

    def test_files_come_by_name_their_numbers_as_numbers(self):
        files = song_files(song(self.root, renamed(save(), {TONE2: "v030-tak#9.wav", TONE_1: "v030-tak#10.wav"})))
        self.assertEqual([f.name for f in files], ["v030-tak#9.wav", "v030-tak#10.wav", TONE])

    def test_the_files_no_alternative_names(self):
        files = self.files(save(), inside={TONE: 1, "spare.wav": 1, ".DS_Store": 1, "Older/old.aif": 1}, beside={"loose.wav": 1})
        media = (self.bundle / "Media/Audio Files").resolve()
        self.assertEqual(unlisted_files(self.bundle, files.values()),
                         [media / "Older/old.aif", media / "spare.wav", (self.root / "Audio Files/loose.wav").resolve()])


if __name__ == "__main__":
    unittest.main()
