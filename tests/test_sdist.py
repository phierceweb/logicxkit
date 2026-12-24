"""The sdist carries only what MANIFEST.in names: nothing gitignored under docs/ or config/, no
corpus, no golden tests, and no path of a real machine; it and the wheel built from it carry every
packaged data file. The leak gate reads the git index, so this is the only check that sees the
archives themselves. Skips without the `build` package."""

import contextlib
import fcntl
import importlib.util
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from _goldens import SUBRUN
from _inner import pytest_command
from _paths import REPO, tracked

FORBIDDEN_DIRS = ("docs/pw-foundation/", "config/local/", "tests/corpus/", "tests/goldens/")
# Built from parts so this file's own text carries none of them.
PATH_SHAPES = tuple("/".join(p) for p in (("", "Users", ""), ("~", "projects", ""), ("", "Volumes", "")))
# The guard test names Logic's library paths on purpose; the gate exempts it the same way.
SHAPE_EXEMPT = ("tests/test_no_live_library.py",)


@contextlib.contextmanager
def the_only_build(tree: Path = REPO):
    """setuptools stages an sdist in a folder of the tree it builds, so of two builds at once one fails; a gate
    on workers reaches two, this file's and the clean-clone run's."""
    with open(tree / "pyproject.toml") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


class OneBuildAtATimeTest(unittest.TestCase):
    def test_the_build_is_made_holding_the_tree(self):
        held = []

        def build(*_args, **_kwargs):
            with open(REPO / "pyproject.toml") as other:
                try:
                    fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
            return subprocess.CompletedProcess([], 1, "", "not built")

        with mock.patch.object(subprocess, "run", build), self.assertRaisesRegex(unittest.SkipTest, "not built"):
            SdistTest.setUpClass()
        SdistTest.tearDownClass()
        self.assertEqual(held, [True])

    def test_a_second_build_of_a_tree_waits_for_the_first(self):
        attempt = [sys.executable, "-c", "import fcntl; fcntl.flock(open('pyproject.toml'), fcntl.LOCK_SH | fcntl.LOCK_NB)"]
        with tempfile.TemporaryDirectory() as tree:
            (Path(tree) / "pyproject.toml").write_text("")
            with the_only_build(Path(tree)):
                during = subprocess.run(attempt, cwd=tree, capture_output=True, text=True)
            after = subprocess.run(attempt, cwd=tree, capture_output=True, text=True)
        self.assertIn("BlockingIOError", during.stderr)
        self.assertEqual((after.returncode, after.stderr), (0, ""))


@unittest.skipUnless(importlib.util.find_spec("build"), "the build package is not installed")
class SdistTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with the_only_build():
            run = subprocess.run([sys.executable, "-m", "build", "--outdir", cls.tmp.name, str(REPO)],
                                 capture_output=True, text=True, cwd=REPO)
        if run.returncode != 0:
            raise unittest.SkipTest("the sdist could not be built here:\n" + run.stderr[-1500:])
        (archive,) = Path(cls.tmp.name).glob("*.tar.gz")
        with tarfile.open(archive) as tar:
            cls.members = {m.name.split("/", 1)[1]: tar.extractfile(m).read()
                           for m in tar.getmembers() if "/" in m.name and m.isfile()}
        (wheel,) = Path(cls.tmp.name).glob("*.whl")
        with zipfile.ZipFile(wheel) as whl:
            cls.wheel = set(whl.namelist())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def index(self, *paths: str) -> list[str]:
        names = tracked(*paths)
        if names is None:
            self.skipTest("not a git checkout")
        return names

    def test_every_shipped_file_is_tracked_by_git(self):
        """`recursive-include tests *.py` would take an untracked scratch file along; git's index is
        the list of what may ship."""
        tracked = set(self.index())
        generated = ("PKG-INFO", "setup.cfg")
        untracked = sorted(n for n in self.members
                           if n and n not in tracked and not n.endswith(generated) and ".egg-info/" not in n)
        self.assertEqual(untracked, [])

    def test_nothing_gitignored_or_golden_ships(self):
        for prefix in FORBIDDEN_DIRS:
            with self.subTest(prefix):
                self.assertEqual([n for n in self.members if n.startswith(prefix)], [])

    def test_the_named_files_ship(self):
        for name in ("docs/CAPABILITIES.md", "docs/EVIDENCE.md", "docs/commands.md",
                     "config/example-mastering.json",
                     "tests/conftest.py", "tests/_goldens.py", "CHANGELOG.md"):
            with self.subTest(name):
                self.assertIn(name, self.members)

    def test_every_file_the_tests_read_ships(self):
        """`recursive-include tests *.py` takes no data file, and a test that reads a missing one
        fails the sdist's collection."""
        wanted = [n for n in self.index("tests") if not n.startswith(("tests/corpus/", "tests/goldens/"))]
        self.assertTrue(any(not n.endswith(".py") for n in wanted))
        self.assertEqual(sorted(set(wanted) - set(self.members)), [])

    def pytest_in_the_sdist(self, *args: str, workers: bool = False) -> subprocess.CompletedProcess:
        (archive,) = Path(self.tmp.name).glob("*.tar.gz")
        with tempfile.TemporaryDirectory() as unpacked:
            with tarfile.open(archive) as tar:
                tar.extractall(unpacked, filter="data")
            (root,) = Path(unpacked).iterdir()
            clean = {k: v for k, v in os.environ.items()
                     if not k.startswith(("LOGICXKIT_", "PYTEST_"))}    # a runner has none
            return subprocess.run(pytest_command(os.environ if workers else {}, *args),
                                  capture_output=True, text=True, cwd=root, env=clean)

    def test_the_sdist_collects_its_own_tests(self):
        """Every test module imports with the goldens tier absent, the one tier the sdist leaves out."""
        run = self.pytest_in_the_sdist("--collect-only")
        self.assertEqual(run.returncode, 0, run.stdout[-2500:] + run.stderr[-500:])

    @unittest.skipIf(os.environ.get(SUBRUN), "CI runs the unpacked sdist's tests in a step of its own")
    def test_the_sdist_passes_its_own_tests(self):
        """What CI runs on the unpacked sdist: the tests it carries pass or skip with no corpus, no manifest
        and nothing of the checkout beside them. This file is left out: it would build the sdist again."""
        run = self.pytest_in_the_sdist("--ignore=tests/test_sdist.py", workers=True)
        self.assertEqual(run.returncode, 0, run.stdout[-2500:] + run.stderr[-500:])

    def test_every_packaged_data_file_ships_in_both(self):
        from logicxkit.utils.data import PACKAGED_KINDS
        tracked = [n for n in self.index("src/logicxkit/data") if n.split("/")[3:4] and n.split("/")[3] in PACKAGED_KINDS]
        self.assertTrue(tracked)
        for name in tracked:
            with self.subTest(name):
                self.assertIn(name, self.members)
                self.assertIn(name.removeprefix("src/"), self.wheel)

    def test_nothing_untracked_ships_as_package_data(self):
        """package-data globs whatever sits in the folder; an untracked file there — a donor
        harvested into the package by hand — would ship with no gate having read it."""
        tracked = {n.removeprefix("src/") for n in self.index("src/logicxkit")}
        shipped = {n for n in self.wheel if n.startswith("logicxkit/") and not n.endswith("/")}
        self.assertEqual(sorted(shipped - tracked), [])

    def test_no_member_keeps_a_bookmark_field(self):
        import importlib.util
        tool = REPO / "tools" / "stage_public.py"
        if not tool.exists():
            self.skipTest(f"no staging tool at {tool}")
        spec = importlib.util.spec_from_file_location("stage_public", tool)
        stage = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stage)
        self.assertEqual([n for n, raw in self.members.items() if stage.bookmark_leaks(raw)], [])

    def test_no_text_member_names_a_real_path(self):
        for name, raw in self.members.items():
            if name in SHAPE_EXEMPT:
                continue
            try:
                text = raw.decode()
            except UnicodeDecodeError:
                continue
            for shape in PATH_SHAPES:
                with self.subTest(name, shape=shape):
                    self.assertNotIn(shape, text)


if __name__ == "__main__":
    unittest.main()
