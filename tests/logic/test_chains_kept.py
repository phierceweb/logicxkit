"""`logic chains` stopped by any error, or with nothing to change, leaves a folder of the project's name under
`--out` as it was."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import run, wrapped
from _paths import REPO
from _tree import changed, tree

KEY = "blank-base"
CONFIG = REPO / "config" / "example-chains.json"


@_goldens.needs(KEY)
class ChainsEarlierFolderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.bundle = root / "in" / "Song.logicx"
        shutil.copytree(_goldens.path(KEY), self.bundle)
        self.out = root / "out"
        self.earlier = self.out / "Song.logicx"
        self.earlier.mkdir(parents=True)
        (self.earlier / "MY-NOTES.txt").write_text("keep")

    def argv(self):
        return "chains", self.bundle, "--config", CONFIG, "--out", self.out

    def test_an_error_no_one_foresaw_leaves_the_folder_as_it_was(self):
        before = tree(self.out)
        with mock.patch("logicxkit.logic._chains_cmd._apply_chains", side_effect=KeyError("a record")):
            code, text = wrapped(*self.argv())
        self.assertEqual(code, 1, text)
        self.assertEqual(changed(before, tree(self.out)), [])
        self.assertIn(f"put back : {self.earlier} as it was before this run", text)

    def test_a_config_that_names_no_channel_leaves_the_folder_as_it_was(self):
        before = tree(self.out)
        code, text = run(*self.argv())
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"in  : {self.bundle}\nout : {self.earlier}\n"), text)
        self.assertEqual(changed(before, tree(self.out)), [])
        self.assertIn(f"put back : {self.earlier} as it was before this run\n\nNOTHING APPLIED", text)

    def test_with_no_folder_there_it_still_leaves_the_unedited_copy(self):
        shutil.rmtree(self.earlier)
        code, text = run(*self.argv())
        self.assertEqual(code, 1, text)
        self.assertEqual([p.name for p in self.out.iterdir()], ["Song.logicx"])
        self.assertEqual((self.earlier / "Alternatives/000/ProjectData").read_bytes(),
                         (self.bundle / "Alternatives/000/ProjectData").read_bytes())


if __name__ == "__main__":
    unittest.main()
