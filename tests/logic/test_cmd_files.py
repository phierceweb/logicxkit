"""`logic files` in-process: every audio file of a project with what uses it, what is not on disk and what no alternative names."""

import json
import tempfile
import unittest
from pathlib import Path

import _goldens
from _audio_files import THREE, TONE, TONE2, TONE_1, off_the_tracks, on_disk, recorded_in, save, slots, song, unnamed
from _cli import run
from _takes import with_take_folder

from logicxkit.logic._files_cmd import _size

HIDES = "regions-b29-underneath-moved-bar-2-logic"


class Songs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def read(self, *argv) -> str:
        code, text = run("files", *argv)
        self.assertEqual(code, 0, text)
        return text


@_goldens.needs(THREE, HIDES)
class ListingTest(Songs):
    def test_what_each_file_is_used_by(self):
        data = off_the_tracks(save(), TONE_1)
        data = with_take_folder(data, track="Audio 1", lanes=[[(slots(data)[TONE], 0, 0)], []], plays=2)
        bundle = song(self.root, data, inside={TONE: 1_500_000, TONE_1: 88_606, TONE2: 353_622, "spare.wav": 999})
        self.assertEqual(self.read(bundle).splitlines(), [
            "Song.logicx: 3 audio file(s)",
            "  played      353.6 KB  'v030-tone2.wav'        1 region(s) on Audio 3",
            "  take          1.5 MB  'v030-tone.wav'         in a take folder on Audio 1",
            "  unplayed     88.6 KB  'v030-tone_1.wav'",
            "  unlisted      999 B   'spare.wav'",
            "",
            "  played      1 file(s)  353.6 KB",
            "  take        1 file(s)  1.5 MB",
            "  unplayed    1 file(s)  88.6 KB",
            "  unlisted    1 file(s)  999 B",
            "  missing     0 file(s)",
        ])

    def test_a_hidden_track_alternative_a_muted_region_and_missing_files(self):
        hidden = recorded_in(off_the_tracks(save(HIDES), TONE_1), "Audio Files")
        self.assertIn("  hidden       89.7 KB  'v030-tone_1.wav'       on a track alternative not showing, in a folder, or Smart Tempo's own  (not on disk)\n",
                      self.read(song(self.root / "a", hidden)))
        self.assertIn("  played       89.7 KB  'v030-tone_1.wav'       1 region(s) on Audio 3, muted  (not on disk)\n",
                      self.read(song(self.root / "b", save(HIDES))))

    def test_a_track_whose_name_cannot_be_read(self):
        data = with_take_folder(save(), track="Audio 3", lanes=[[(slots(save())[TONE], 0, 0)], []], plays=2)
        text = self.read(song(self.root, unnamed(data, "Audio 3")))
        self.assertIn("  played      353.6 KB  'v030-tone2.wav'        1 region(s) on -  (not on disk)\n", text)
        self.assertIn("  take         88.6 KB  'v030-tone.wav'         in a take folder on -  (not on disk)\n", text)

    def test_the_played_come_first_and_the_unplayed_last(self):
        data = off_the_tracks(save(HIDES), TONE, TONE_1)
        folder = with_take_folder(data, track="Audio 1", lanes=[[(slots(data)[TONE2], 0, 0)], []], plays=2)
        for made, states in ((data, [TONE2 + " played", TONE_1 + " hidden", TONE + " unplayed"]),
                             (off_the_tracks(folder, TONE2), [TONE2 + " take", TONE_1 + " hidden", TONE + " unplayed"])):
            with self.subTest(states):
                lines = [ln for ln in self.read(song(self.root / states[0], made)).splitlines() if "'" in ln]
                self.assertEqual([f"{ln.split(chr(39))[1]} {ln.split()[0]}" for ln in lines], states)

    def test_the_folder_a_project_is_in_stands_for_it(self):
        bundle = song(self.root / "in", save(), inside={TONE: 5, "spare.wav": 1}, beside={TONE2: 5})
        self.assertEqual(self.read(bundle.parent), self.read(bundle))

    def test_sizes_as_the_finder_gives_them(self):
        sizes = (0, 999, 1000, 88_606, 999_900, 1_000_000, 250_400_000, 1_000_000_000, 2_340_000_000)
        self.assertEqual([" ".join(_size(n)) for n in sizes],
                         ["0 B", "999 B", "1.0 KB", "88.6 KB", "999.9 KB", "1.0 MB", "250.4 MB", "1.00 GB", "2.34 GB"])

    def test_bytes_are_counted_where_the_file_is_on_disk(self):
        text = self.read(song(self.root, off_the_tracks(save(), TONE), inside={TONE2: 1000}))
        self.assertEqual(text.splitlines()[-3:], ["  played      2 file(s)  1.0 KB", "  unplayed    1 file(s)  0 B", "  missing     2 file(s)"])

    def test_a_file_kept_outside_the_project(self):
        elsewhere = self.root / "Loops"
        on_disk(elsewhere, {TONE: 10})
        text = self.read(song(self.root / "song", save(folder=str(elsewhere))))
        self.assertIn(f"  played         10 B   'v030-tone.wav'         1 region(s) on Audio 2  (in {elsewhere.resolve()})\n", text)

    def test_alternatives_that_differ_are_told_apart(self):
        text = self.read(song(self.root, save(), off_the_tracks(save(), TONE)))
        self.assertTrue(text.startswith("Song.logicx: 3 audio file(s) in 2 alternatives\n"), text)
        self.assertIn("'v030-tone.wav'         000: 1 region(s) on Audio 2; 001: unplayed  (not on disk)\n", text)
        self.assertIn("'v030-tone2.wav'        1 region(s) on Audio 3  (not on disk)\n", text)

    def test_a_file_one_alternative_names(self):
        text = self.read(song(self.root, save("audio-one-region-logic"), save()))
        self.assertIn("'v030-tone2.wav'        001: 1 region(s) on Audio 3  (not on disk)\n", text)

    def test_unplayed_and_missing_alone(self):
        bundle = song(self.root, off_the_tracks(save(), TONE, TONE2), inside={TONE: 5, "spare.wav": 5})
        shown = lambda *flags: [line.split("'")[1] for line in self.read(bundle, *flags).splitlines() if "'" in line]    # noqa: E731
        self.assertEqual(shown(), [TONE_1, TONE, TONE2, "spare.wav"])
        self.assertEqual(shown("--unplayed"), [TONE, TONE2])
        self.assertEqual(shown("--missing"), [TONE_1, TONE2])
        self.assertEqual(shown("--unplayed", "--missing"), [TONE_1, TONE, TONE2])
        self.assertEqual(self.read(bundle, "--unplayed").splitlines()[-4:], self.read(bundle).splitlines()[-4:])


@_goldens.needs(THREE, "midi-two-notes-logic")
class JsonTest(Songs):
    def test_every_file(self):
        bundle = song(self.root, off_the_tracks(save(), TONE), inside={TONE: 7, TONE2: 8, "spare.wav": 9})
        media = (bundle / "Media/Audio Files").resolve()
        found = json.loads(self.read(bundle, "--json"))
        self.assertEqual(found["alternatives"], ["000"])
        self.assertEqual(found["files"][2], {
            "name": TONE, "folder": "Audio Files", "path": str(media / TONE), "size": 7, "state": "unplayed", "missing": False,
            "uses": {"000": {"state": "unplayed", "regions": 0, "tracks": [], "muted": False}}})
        self.assertEqual([(f["name"], f["state"], f["missing"], f["size"]) for f in found["files"]],
                         [(TONE2, "played", False, 8), (TONE_1, "played", True, 88606), (TONE, "unplayed", False, 7)])
        self.assertEqual(found["unlisted"], [{"path": str(media / "spare.wav"), "size": 9}])
        self.assertEqual(found["totals"], {
            "played": {"files": 2, "bytes": 8}, "take": {"files": 0, "bytes": 0}, "hidden": {"files": 0, "bytes": 0},
            "unplayed": {"files": 1, "bytes": 7}, "unlisted": {"files": 1, "bytes": 9}, "missing": {"files": 1}})

    def test_the_filters_narrow_the_files_and_not_the_totals(self):
        bundle = song(self.root, off_the_tracks(save(), TONE), inside={TONE: 7, "spare.wav": 9})
        whole, narrow = json.loads(self.read(bundle, "--json")), json.loads(self.read(bundle, "--json", "--unplayed"))
        self.assertEqual([f["name"] for f in narrow["files"]], [TONE])
        self.assertEqual((narrow["totals"], narrow["unlisted"]), (whole["totals"], []))

    def test_a_project_without_audio(self):
        bundle = _goldens.path("midi-two-notes-logic")
        self.assertEqual(self.read(bundle).splitlines(),
                         [f"{bundle.name}: 0 audio file(s)", "", "  unplayed    0 file(s)  0 B", "  missing     0 file(s)"])
        self.assertEqual(json.loads(self.read(bundle, "--json"))["files"], [])


if __name__ == "__main__":
    unittest.main()
