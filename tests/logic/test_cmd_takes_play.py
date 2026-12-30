"""`logic takes --play` in-process: what it prints, the flags that go together, how an option is read, and the next step on the
copy. Its rule runs over generated folders in `test_documented_play.py`, its bytes are held to Logic's in
`tests/goldens/test_take_play.py`."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import run, source
from _takes import with_take_folder

COMP, MANY, THREE = "takes-a04-comp-13-0-1-logic", "takes-b03-three-tracks-packed-13-0-1-logic", "regions-a04-audio-split-logic"
TONE_1 = 4                                 # the file slot of v030-tone_1, on Audio 3


@_goldens.needs(COMP, MANY, THREE)
class PlayCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "out"

    def lines(self, key, *argv, code: int = 0) -> list[str]:
        """The run's own lines, the plan's the same as the write's."""
        got, text = run("takes", source(key), *argv, "--out", self.out)
        self.assertEqual(got, code, text)
        planned = run("takes", source(key), *argv, "--plan")
        said = [line for line in text.splitlines() if line.startswith("  ")]
        self.assertEqual((planned[0], [line for line in planned[1].splitlines() if line.startswith("  ")]), (code, said))
        return said

    def test_what_a_run_prints(self):
        self.assertEqual(self.lines(COMP, "--play", "Audio 1=2"), ["  000: Audio 1: lane 2 'take-b' plays; lane 3 'Comp A' is silent"])
        self.assertIn("3 lane(s), lane 2 plays", run("takes", self.out / source(COMP).name)[1])

    def test_a_lane_that_plays_already_makes_no_copy(self):
        code, text = run("takes", source(COMP), "--play", "Audio 1=3", "--out", self.out)
        self.assertEqual((code, text, self.out.exists()), (0, "  000: Audio 1: lane 3 'Comp A' plays already; left as it is\n\n"
                                                              "Nothing to change: no copy was written.\n", False))

    def test_what_is_refused_and_how(self):
        lanes = "it has lane 1 'take-a', lane 2 'take-b', lane 3 'Comp A'"
        for argv, said in ((("Audio 1=4",), f"  no lane 4 in the take folder on 'Audio 1': {lanes}"), (("Audio 1=0",), f"  no lane 0 in the take folder on 'Audio 1': {lanes}"),
                           (("Audio 2=1",), "  no take folder on 'Audio 2'"), (("Audio 9=1",), "  no track named 'Audio 9'"),
                           (("Audio 1=1", "Audio 9=1"), "  no track named 'Audio 9'"),
                           (("Audio 1=1", "Audio 1 (Audio 1)=2"),
                            "  000: --play names one track twice, as 'Audio 1' and 'Audio 1 (Audio 1)'; one lane of a take folder plays"),
                           *(((bad,), f"  bad --play {bad!r}: use TRACK=LANE, the lane's number as `takes` lists it")
                             for bad in ("Audio 1", "=2", " =2", "Audio 1=", "Audio 1=take-b", "Audio 1=-1", "Audio 1=1.0", "Audio 1=²", "Audio 1=٢"))):
            with self.subTest(argv):
                self.assertEqual(self.lines(COMP, *(a for spec in argv for a in ("--play", spec)), code=1), [said])
                self.assertFalse(self.out.exists())

    def test_the_flags_that_go_together(self):
        for argv, said in (((), "or ask for --plan"), (("--flatten", "--plan"), "one of --flatten, --unpack and --play a run"),
                           (("--json", "--plan"), "--json goes with the listing"), (("--track", "Audio 1", "--plan"), "--track goes with the listing, --flatten and --unpack")):
            with self.subTest(argv):
                code, text = run("takes", source(COMP), "--play", "Audio 1=2", *argv)
                self.assertEqual((code, said in text), (2, True), text)

    def test_a_track_with_an_equals_sign_in_its_name(self):
        code, text = run("rename", source(COMP), "--track", "Audio 1=a=b", "--out", self.root / "named")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.lines(self.root / "named" / source(COMP).name, "--play", "a=b=2"), ["  000: a=b: lane 2 'take-b' plays; lane 3 'Comp A' is silent"])

    def test_alternatives_that_differ(self):
        """000 has no folder, 001 plays the lane asked for, 002 another."""
        bundle = self.root / "in/Song.logicx"
        shutil.copytree(source(THREE), bundle)
        for name, plays in (("001", 1), ("002", 2)):
            shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives" / name)
            data_file = bundle / "Alternatives" / name / "ProjectData"
            data_file.write_bytes(with_take_folder(data_file.read_bytes(), track="Audio 3", lanes=[[(TONE_1, 0, 0)], []], plays=plays))
        said = self.lines(bundle, "--play", "Audio 3=1")
        self.assertEqual(said, ["  000: no take folder on 'Audio 3'; left as it is", f"  001: Audio 3: lane 1 {'v030-tone_1'!r} plays already; left as it is",
                                f"  002: Audio 3: lane 1 {'v030-tone_1'!r} plays; lane 2 is silent"])
        for name in ("000", "001"):
            self.assertEqual(*((b / "Alternatives" / name / "ProjectData").read_bytes() for b in (bundle, self.out / "Song.logicx")))

    def test_a_lane_no_alternative_has_is_refused_with_the_lanes_of_the_one_that_has_the_folder(self):
        bundle = self.root / "in/Song.logicx"
        shutil.copytree(source(THREE), bundle)
        for name in ("001", "002"):
            shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives" / name)
        data_file = bundle / "Alternatives/001/ProjectData"
        data_file.write_bytes(with_take_folder(data_file.read_bytes(), track="Audio 3", lanes=[[(TONE_1, 0, 0)], []], plays=1))
        self.assertEqual(self.lines(bundle, "--play", "Audio 3=4", code=1),
                         ["  no lane 4 in the take folder on 'Audio 3': it has lane 1 'v030-tone_1', lane 2"])
        self.assertFalse(self.out.exists())

    def test_a_folder_flatten_refuses_is_given_a_lane_and_flattened(self):
        bundle = self.root / "in/Song.logicx"
        shutil.copytree(source(THREE), bundle)
        data_file = bundle / "Alternatives/000/ProjectData"
        plain = data_file.read_bytes()
        for plays, why in ((2, "plays an empty lane"), (9, "has no single lane marked as playing")):
            with self.subTest(why):
                data_file.write_bytes(with_take_folder(plain, track="Audio 3", lanes=[[(TONE_1, 0, 0)], []], plays=plays))
                self.assertIn(f"{why}; choose a take or a comp first (`takes --play`)", self.lines(bundle, "--flatten", code=1)[0])
                self.lines(bundle, "--play", "Audio 3=1")
                self.assertIn("flattened: 1 region(s) of lane 1", run("takes", self.out / "Song.logicx", "--flatten", "--out", self.root / "flat")[1])

    def test_the_files_the_copy_plays(self):
        def states(bundle) -> dict:
            return {f["name"]: f["state"] for f in json.loads(run("files", bundle, "--json")[1])["files"]}
        self.lines(COMP, "--play", "Audio 1=2")
        was, now = states(source(COMP)), states(self.out / source(COMP).name)
        self.assertEqual({name: (was[name], now[name]) for name in was if was[name] != now[name]}, {"take-a.wav": ("played", "take")})


if __name__ == "__main__":
    unittest.main()
