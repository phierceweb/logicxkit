"""A run on a tree holding files git does not track says so in its last lines: until they are
staged, the sdist tests and the clean-clone run fail on them and nothing else names the cause."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _goldens
import _paths

LINE = ("untracked: 2 files not in git's index; tests/test_sdist.py and tests/test_clean_clone.py "
        "can fail until they are staged or committed")


class UntrackedLineTest(unittest.TestCase):
    def test_a_tree_with_nothing_untracked_earns_no_line(self):
        self.assertIsNone(_paths.untracked_line([]))

    def test_the_line_counts_the_files_and_names_the_tests_that_fail(self):
        self.assertEqual(_paths.untracked_line(["tests/test_new.py", "src/logicxkit/new.py"]), LINE)

    def test_one_file_is_one_file(self):
        self.assertTrue(_paths.untracked_line(["tests/test_new.py"]).startswith("untracked: 1 file not in"))


class UntrackedFilesTest(unittest.TestCase):
    def setUp(self):
        """A git hook names its own repository in `GIT_*`, and what these commands stage would go there."""
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        for name in [n for n in os.environ if n.startswith("GIT_")]:
            del os.environ[name]

    def test_only_files_git_neither_tracks_nor_ignores_under_the_named_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
            for name in ("src/kept.py", "src/new.py", "src/ignored.pyc", "tests/test_new.py", "docs/new.md"):
                (repo / name).parent.mkdir(exist_ok=True)
                (repo / name).write_text("")
            (repo / ".gitignore").write_text("*.pyc\n")
            subprocess.run(["git", "add", "src/kept.py"], cwd=repo, check=True, capture_output=True)
            self.assertEqual(_paths.untracked("src", "tests", repo=repo), ["src/new.py", "tests/test_new.py"])
            self.assertIsNone(_paths.untracked(".", repo=repo / "src"))        # an sdist unpacked inside a checkout

    def test_a_folder_that_is_no_checkout_has_no_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "src").mkdir()
            (Path(tmp) / "src" / "new.py").write_text("")
            self.assertIsNone(_paths.untracked("src", repo=Path(tmp)))


class SummaryLineTest(unittest.TestCase):
    """What `conftest` prints: the line for this tree, and nothing in a run standing for a fresh clone's."""

    def test_the_run_names_what_the_tree_holds(self):
        import conftest
        said = []
        with mock.patch.dict(os.environ), mock.patch.object(_paths, "untracked", return_value=["a", "b"]) as asked:
            os.environ.pop(_goldens.SUBRUN, None)
            os.environ.pop(_goldens.REQUIRE, None)
            conftest.pytest_terminal_summary(SimpleNamespace(write_sep=lambda _sep, line: said.append(line)))
        self.assertEqual(said[0], LINE)
        asked.assert_called_once_with("src", "tests")

    def test_an_inner_run_says_nothing(self):
        import conftest
        with mock.patch.dict(os.environ, {_goldens.SUBRUN: "1"}), \
                mock.patch.object(_paths, "untracked", return_value=["a", "b"]):
            self.assertIsNone(conftest.untracked_summary())

    def test_outside_a_checkout_it_says_nothing(self):
        import conftest
        with mock.patch.dict(os.environ), mock.patch.object(_paths, "untracked", return_value=None):
            os.environ.pop(_goldens.SUBRUN, None)
            self.assertIsNone(conftest.untracked_summary())


if __name__ == "__main__":
    unittest.main()
