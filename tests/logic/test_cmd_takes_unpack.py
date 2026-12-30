"""`logic takes --unpack` in-process: what it prints, how its flags go together, more than one alternative, and a refusal that
leaves no copy. What it writes is held to Logic's own saves in `tests/goldens/test_take_unpack.py`, and over generated folders
in `test_documented_unpack.py`."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import count, data, run, source, wrapped
from _takes import with_take_folder

from logicxkit.logic import _edit
from logicxkit.logic.services.midi.midi import MIDI_ENTRY
from logicxkit.logic.services.project.project import project_metadata
from logicxkit.logic.services.regions.audio_regions import read_audio_regions
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.integrity import require_no_regression

COMP, THREE = "takes-a04-comp-13-0-1-logic", "regions-a04-audio-split-logic"
TONE, TONE_2, TONE_1 = 0, 8, 4             # the file slots of v030-tone on Audio 2, and of v030-tone2 and v030-tone_1 on Audio 3


@_goldens.needs(COMP, THREE)
class UnpackCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "out"

    def test_what_a_run_prints(self):
        for form, muted in (((), ", muted"), (("--all-sound",), "")):
            with self.subTest(form):
                plan = run("takes", source(COMP), "--unpack", *form, "--plan")
                code, text = run("takes", source(COMP), "--unpack", *form, "--out", self.out)
                lines = [line for line in text.splitlines() if line.startswith("  ")]
                self.assertEqual((code, lines), (0, [f"  000: Audio 1: 'Audio 1' at bar 1 unpacked: lane 3 stays; lane 1 on Audio 5, lane 2 on Audio 4{muted}",
                                                     "  000: NumberOfTracks -> 5"]))
                self.assertEqual((plan[0], [line for line in plan[1].splitlines() if line.startswith("  ")]), (0, lines))
                self.assertNotIn("DERIVED", text)
                self.assertEqual(run("takes", self.out / source(COMP).name)[1], f"{source(COMP).name}: 0 take folder(s)\n")

    def test_a_second_run_finds_no_folder(self):
        self.assertEqual(run("takes", source(COMP), "--unpack", "--out", self.out)[0], 0)
        code, text = wrapped("takes", self.out / source(COMP).name, "--unpack", "--plan")
        self.assertEqual((code, "no take folder in this project; nothing to unpack" in text), (1, True), text)

    def test_the_gate_is_told_of_the_folder_that_went_and_nothing_else(self):
        held = []

        def gate(before, after, **given):
            held.append(list(given["removed"]))
            return require_no_regression(before, after, **given)
        folder = read_take_folders(data(COMP), count(COMP))[0]
        with mock.patch.object(_edit, "require_no_regression", gate):
            for flag in (("--plan",), ("--out", self.out)):
                self.assertEqual(run("takes", source(COMP), "--unpack", *flag)[0], 0)
        self.assertEqual([tuple(keys) for keys in held], [((folder.object_id, folder.start, MIDI_ENTRY),)] * 2)

    def test_the_flags_that_go_together(self):
        for argv, said in ((("--unpack",), "or ask for --plan"), (("--unpack", "--json", "--plan"), "--json goes with the listing"),
                           (("--unpack", "--flatten", "--plan"), "one of --flatten, --unpack and --play a run"),
                           (("--unpack", "--play", "Audio 1=1", "--plan"), "one of --flatten, --unpack and --play a run"),
                           (("--all-sound",), "--all-sound goes with --unpack"), (("--flatten", "--all-sound", "--plan"), "--all-sound goes with --unpack")):
            with self.subTest(argv):
                code, text = run("takes", source(COMP), *argv)
                self.assertEqual((code, said in text, self.out.exists()), (2, True, False), text)

    def test_nothing_to_unpack_and_no_such_track(self):
        for argv, said in (((THREE,), "no take folder in this project"), ((COMP, "--track", "Audio 2"), "no take folder on 'Audio 2'"),
                           ((COMP, "--track", "Audio 9"), "no track named 'Audio 9'")):
            for flag in (("--plan",), ("--out", self.out)):
                with self.subTest(argv, flag=flag[0]):
                    code, text = wrapped("takes", source(argv[0]), "--unpack", *argv[1:], *flag)
                    self.assertEqual((code, said in text, self.out.exists()), (1, True, False), text)

    def three(self, *folders: list[dict]) -> Path:
        """A bundle of three alternatives, 001 and 002 holding ``folders``."""
        bundle = self.root / "in/Song.logicx"
        shutil.copytree(source(THREE), bundle)
        for name, held in zip(("001", "002"), folders, strict=True):
            shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives" / name)
            file = bundle / "Alternatives" / name / "ProjectData"
            d = file.read_bytes()
            for f in held:
                d = with_take_folder(d, **f)
            file.write_bytes(d)
        return bundle

    def test_every_alternative_with_the_folder_is_edited_and_counts_its_own_tracks(self):
        two = {"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], [(TONE, 0, 0)]], "plays": 1}
        three = {"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], [(TONE, 0, 0)], [(TONE_2, 0, 0)]], "plays": 2}
        bundle = self.three([two], [three])
        code, text = wrapped("takes", bundle, "--unpack", "--track", "Audio 3", "--out", self.out)
        self.assertEqual((code, [line.split(" unpacked: ")[1].split(";")[0] for line in text.splitlines() if "unpacked" in line]), (0, ["lane 1 stays", "lane 2 stays"]), text)
        copy = self.out / "Song.logicx"
        self.assertEqual((copy / "Alternatives/000/ProjectData").read_bytes(), (bundle / "Alternatives/000/ProjectData").read_bytes())
        was = project_metadata(bundle, "000")["tracks"]
        self.assertEqual([project_metadata(copy, name)["tracks"] - was for name in ("000", "001", "002")], [0, 1, 2])
        for name, sounding in (("001", ["Audio 3"]), ("002", ["Audio 3"])):
            d = (copy / "Alternatives" / name / "ProjectData").read_bytes()
            self.assertEqual((read_take_folders(d), [r.track for r in read_audio_regions(d) if not r.muted and ": " in r.name]), ([], sounding))

    def test_a_refusal_names_the_alternative_and_the_lane_and_leaves_no_copy(self):
        bundle = self.three([], [{"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], []], "plays": 1}])
        for flag in (("--plan",), ("--out", self.out)):
            code, text = wrapped("takes", bundle, "--unpack", *flag)
            self.assertEqual((code, "002: lane 2 of the take folder 'Takes' on 'Audio 3' is empty" in text, (self.out / "Song.logicx").exists()), (1, True, False), text)


if __name__ == "__main__":
    unittest.main()
