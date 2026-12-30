"""`logic takes` in-process on a public save given take folders (`_takes.py`), and how `logic regions` shows a track
that holds one. What the edits do beside a folder is in `test_documented_takes.py`."""

import json
import re
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import run, source, wrapped
from _takes import bundle_with_takes, recorded, without_regions

from logicxkit.logic.services.song.events import BAR_ONE

BASE, ONE = "regions-a04-audio-split-logic", "controlbar-base"      # four tracks, one track
TONE_1 = 4                                 # the file slot of v030-tone_1, on Audio 3


class Bundles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.made, a, b = recorded(cls("run"), BASE, Path(tmp.name), "Audio 1")
        cls.comp = {"track": "Audio 2", "lanes": [[(a, 0, 0)], [(b, 0, 480)], [(a, 1, 0), (b, 1, 960)]], "plays": 3,
                    "start": BAR_ONE + 3840, "name": "Vox"}
        cls.whole = {"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], []], "plays": 1, "name": "Gtr"}
        cls.pairs = {(a, 0), (a, 1), (b, 0), (b, 1)}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def bundle(self, *folders: dict) -> Path:
        return bundle_with_takes(self.made, self.root / "Song.logicx", *folders)

    def without(self) -> Path:
        """The same save with the comp's audio on no track and no folder."""
        dest = self.root / "without/Song.logicx"
        shutil.copytree(self.made, dest)
        data_file = dest / "Alternatives/000/ProjectData"
        data_file.write_bytes(without_regions(data_file.read_bytes(), self.pairs))
        return dest

    def read(self, *argv) -> str:
        code, text = run(*argv)
        self.assertEqual(code, 0, text)
        return text


@_goldens.needs(BASE, ONE)
class TakesCommandTest(Bundles):
    def test_a_project_without_one(self):
        self.assertEqual(self.read("takes", source(BASE)), f"{source(BASE).name}: 0 take folder(s)\n")

    def test_the_listing(self):
        self.assertEqual(self.read("takes", self.bundle(self.comp, self.whole)).splitlines(), [
            "Song.logicx: 2 take folder(s)",
            "  Audio 2          'Vox'                  bar   2.00  3 lane(s), lane 3 plays",
            "         lane 1   'take-a'               bar   2.00  44100 frames  take-a.wav",
            "         lane 2   'take-b'               bar   2.12  44100 frames  take-b.wav",
            "  plays  lane 3   'take-a.1'             bar   2.00  44100 frames from 44100  take-a.wav  (the take on lane 1)",
            "                  'take-b.1'             bar   2.25  44100 frames from 44100  take-b.wav  (the take on lane 2)",
            "  Audio 3          'Gtr'                  bar   1.00  2 lane(s), lane 1 plays",
            "  plays  lane 1   'v030-tone_1'          bar   1.00  44100 frames  v030-tone_1.wav",
            "         lane 2   empty"])

    def test_one_track(self):
        text = self.read("takes", self.bundle(self.comp, self.whole), "--track", "Audio 3")
        self.assertIn("1 take folder(s)", text)
        self.assertNotIn("Audio 2", text)

    def test_the_folder_a_project_is_in_stands_for_it(self):
        bundle = self.bundle(self.comp)
        self.assertEqual(self.read("takes", bundle.parent), self.read("takes", bundle))

    def test_a_song_whose_first_alternative_an_earlier_logic_saved(self):
        """What is listed is the alternative a write edits, by its own number of tracks and not by its neighbours'."""
        bundle = self.bundle(self.comp)
        want, alternatives = self.read("takes", bundle), bundle / "Alternatives"
        (alternatives / "000").rename(alternatives / "001")
        for name in ("000", "002"):
            shutil.copytree(source(ONE) / "Alternatives/000", alternatives / name)
        data = bytearray((alternatives / "000/ProjectData").read_bytes())
        struct.pack_into("<H", data, 4, 2511)
        (alternatives / "000/ProjectData").write_bytes(data)
        self.assertIn("1 take folder(s)", want)
        self.assertIn(want, self.read("takes", bundle))

    def test_an_unknown_track_is_refused(self):
        code, text = wrapped("takes", source(BASE), "--track", "Nobody")
        self.assertEqual((code, "no track named 'Nobody'" in text), (1, True), text)

    def test_what_is_not_audio_is_said_not_listed(self):
        text = self.read("takes", self.bundle({**self.whole, "kind": 0x20}))
        self.assertIn("lane 1   1 region(s) not read: not audio, or the record is missing", text)

    def test_no_lane_marked_as_playing_is_said(self):
        self.assertIn("2 lane(s), no single lane is marked as playing", self.read("takes", self.bundle({**self.whole, "plays": 0})))

    def test_json(self):
        got = json.loads(self.read("takes", self.bundle(self.comp), "--json"))
        (folder,) = got["take_folders"]
        self.assertEqual({k: folder[k] for k in ("track", "row", "name", "start", "bar", "playing")},
                         {"track": "Audio 2", "row": 3, "name": "Vox", "start": BAR_ONE + 3840, "bar": 2.0, "playing": 3})
        self.assertEqual([(lane["number"], lane["plays"], lane["unread"], len(lane["regions"])) for lane in folder["lanes"]],
                         [(1, False, 0, 1), (2, False, 0, 1), (3, True, 0, 2)])
        self.assertEqual({k: v for k, v in folder["lanes"][2]["regions"][0].items() if k != "file"},
                         {"name": "take-a.1", "start": BAR_ONE + 3840, "bar": 2.0, "frames": 44100, "offset": 44100, "piece": 1, "take": 1})
        self.assertEqual(folder["lanes"][2]["regions"][0]["file"]["name"], "take-a.wav")


@_goldens.needs(BASE)
class MeterTest(Bundles):
    """Three beats to the bar: the folder on beat 5 is a third into bar 2."""

    def setUp(self):
        super().setUp()
        self.assertEqual(run("signature", self.bundle(self.comp), "--time", "3/4", "--out", self.root / "three")[0], 0)
        self.song = self.root / "three/Song.logicx"

    def test_the_listings_count_bars_in_the_songs_meter(self):
        def bars(text: str) -> list[str]:
            return [m[1] for m in re.finditer(r" bar +([\d.]+) ", text)]
        self.assertEqual(bars(self.read("takes", self.song)), ["2.33", "2.33", "2.50", "2.33", "2.67"])
        (line,) = [ln for ln in self.read("regions", self.song).splitlines() if "take folder, " in ln]
        self.assertEqual(bars(line), ["2.33"])
        (folder,) = json.loads(self.read("takes", self.song, "--json"))["take_folders"]
        self.assertEqual([round(r["bar"], 2) for lane in folder["lanes"] for r in lane["regions"]], [2.33, 2.5, 2.33, 2.67])

    def test_a_region_at_the_folders_start_is_listed_at_its_bar(self):
        """`regions` and `takes` put one tick at one bar."""
        code, text = run("regions", self.song, "--move", "1=2.33333", "--out", self.root / "moved")
        self.assertEqual(code, 0, text)
        text = self.read("regions", self.root / "moved/Song.logicx")
        folder = next(ln for ln in text.splitlines() if "take folder, " in ln)
        region = next(ln for ln in text.splitlines() if re.match(r" +\d+ .* bar +2\.33 ", ln))
        self.assertIn(" bar   2.33 ", folder)
        self.assertNotIn("take folder", region)
        self.assertIn(" bar   2.33 ", self.read("takes", self.root / "moved/Song.logicx"))

    def test_a_refusal_does_too(self):
        code, text = wrapped("regions", self.song, "--to-track", "1=Audio 2", "--out", self.root / "out")
        self.assertEqual((code, "'Audio 2' holds a take folder at bar 2.33333, " in text), (1, True), text)


@_goldens.needs(BASE)
class RegionsWithTakesTest(Bundles):
    def test_a_folder_is_shown_where_it_sits(self):
        before = self.read("regions", self.without()).splitlines()
        after = self.read("regions", self.bundle({**self.comp, "start": BAR_ONE})).splitlines()
        self.assertEqual(after[0], before[0] + ", 1 take folder(s)")
        extra = [line for line in after[1:] if line not in before]
        self.assertEqual(extra, ["      Audio 2          'Vox'                  bar   1.00  take folder, 3 lane(s), lane 3 plays (logic takes lists them)"])
        self.assertEqual([line for line in after[1:] if line not in extra], before[1:])
        at = after.index(extra[0])
        self.assertIn("Audio 2", after[at + 1])          # its own region starts later

    def test_the_folders_on_one_track(self):
        bundle = self.bundle(self.comp)
        self.assertIn("take folder", self.read("regions", bundle, "--track", "Audio 2"))
        self.assertNotIn("take folder", self.read("regions", bundle, "--track", "Audio 3"))

    def test_json_carries_them(self):
        bundle = self.bundle(self.comp)
        got = json.loads(self.read("regions", bundle, "--json"))
        self.assertEqual(got["take_folders"], json.loads(self.read("takes", bundle, "--json"))["take_folders"])
        self.assertEqual(json.loads(self.read("regions", source(BASE), "--json"))["take_folders"], [])


if __name__ == "__main__":
    unittest.main()
