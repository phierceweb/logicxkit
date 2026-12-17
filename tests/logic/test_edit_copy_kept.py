"""What a write does to a folder of the project's name already under `--out`: a refused run puts it back as it
was, a finished one replaces it, and neither leaves a folder of its own behind."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import run
from _tree import changed, tree

KEY, THREE = "blank-base", "tracks-three-audio-logic"


@_goldens.needs(KEY)
class EarlierFolderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "in" / "Song.logicx"
        shutil.copytree(_goldens.path(KEY), self.bundle)
        self.out = self.root / "out"
        self.earlier = self.out / "Song.logicx"
        self.earlier.mkdir(parents=True)
        (self.earlier / "MY-NOTES.txt").write_text("keep")

    def rename(self, spec: str) -> tuple[int, str]:
        return run("rename", self.bundle, "--out", self.out, "--track", spec)

    def test_a_refused_run_leaves_the_folder_as_it_was(self):
        before = tree(self.out)
        code, text = self.rename("No Such Track=X")
        self.assertEqual(code, 1, text)
        self.assertEqual(changed(before, tree(self.out)), [])
        self.assertIn(f"discarded: {self.earlier}\nput back : {self.earlier} as it was before this run\n", text)

    def test_a_refused_run_with_nothing_there_puts_nothing_back(self):
        shutil.rmtree(self.out)
        code, text = self.rename("No Such Track=X")
        self.assertEqual(code, 1, text)
        self.assertIn(f"discarded: {self.earlier}\n", text)
        self.assertNotIn("put back", text)
        self.assertEqual(tree(self.out), {})

    def test_a_finished_run_replaces_the_folder_and_prints_no_line_about_it(self):
        code, text = self.rename("Audio 1=Kick")
        self.assertEqual(code, 0, text)
        self.assertEqual([p.name for p in self.out.iterdir()], ["Song.logicx"])
        self.assertFalse((self.earlier / "MY-NOTES.txt").exists())
        self.assertTrue((self.earlier / "Alternatives/000/ProjectData").exists())
        self.assertTrue(text.startswith(f"into : {self.earlier}\n\n"), text)
        for word in ("discarded", "put back", "left over"):
            self.assertNotIn(word, text)

    def test_a_run_that_changes_nothing_and_exits_0_still_replaces_the_folder(self):
        data = "Alternatives/000/ProjectData"
        self.rename("Audio 1=Kick")
        (self.bundle / data).write_bytes((self.earlier / data).read_bytes())
        (self.earlier / "MY-NOTES.txt").write_text("keep")
        code, text = self.rename("Kick=Kick")
        self.assertEqual(code, 0, text)
        self.assertEqual((self.earlier / data).read_bytes(), (self.bundle / data).read_bytes())
        self.assertFalse((self.earlier / "MY-NOTES.txt").exists())
        self.assertNotIn("put back", text)

    @_goldens.needs(THREE)
    def test_a_template_run_whose_one_step_fails_exits_1_and_still_replaces_the_folder(self):
        song = self.root / "in" / "Three.logicx"
        shutil.copytree(_goldens.path(THREE), song)
        code, text = run("levels", song, "--fader", "Audio 1=-6", "--out", self.root / "template")
        self.assertEqual(code, 0, text)
        (self.out / "Three.logicx").mkdir()
        (self.out / "Three.logicx/MY-NOTES.txt").write_text("keep")
        with mock.patch("logicxkit.logic.services.mixer.levels.set_levels", side_effect=ValueError("no such fader")):
            code, text = run("apply-template", self.root / "template/Three.logicx", song, "--skip", "display,modes,metronome",
                             "--out", self.out)
        self.assertEqual(code, 1, text)
        self.assertIn("0 done, 0 refused, 0 skipped, 1 failed", text)
        self.assertEqual({name: held and held[1] for name, held in tree(self.out / "Three.logicx").items()},
                         {name: held and held[1] for name, held in tree(song).items()})

    def test_a_folder_a_killed_run_set_aside_comes_back(self):
        """The killed run's copy sits at the destination, the earlier folder beside it under its set-aside name."""
        before = tree(self.out)
        self.earlier.rename(self.out / ".Song.logicx.previous")
        shutil.copytree(self.bundle, self.earlier)
        code, text = self.rename("No Such Track=X")
        self.assertEqual(code, 1, text)
        self.assertEqual(changed(before, tree(self.out)), [])
        self.assertIn(f"put back : {self.earlier}, set aside by a run that did not finish\n", text)

    def test_an_earlier_folder_that_will_not_delete_is_named(self):
        locked = self.earlier / "locked"
        locked.mkdir()
        (locked / "x").write_text("x")
        locked.chmod(0o500)
        left = self.out / ".Song.logicx.discard"
        try:
            code, text = self.rename("Audio 1=Kick")
        finally:
            (left if left.exists() else self.earlier).joinpath("locked").chmod(0o700)
        self.assertEqual(code, 0, text)
        self.assertIn(f"left over: {left} could not be removed; delete it by hand\n", text)
        self.assertTrue((self.earlier / "Alternatives/000/ProjectData").exists())


if __name__ == "__main__":
    unittest.main()
