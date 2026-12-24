"""The suite a fresh clone runs — the tracked corpus, an empty resources root and no data root —
must be green. A machine with both roots populated hides a test that needs one without guarding
it."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _goldens import SKIP_SHARE, SUBRUN
from _inner import pytest_command
from _paths import REPO

CORPUS = REPO / "tests" / "corpus"


def _env(resources: str, data: str) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LOGICXKIT_", "PYTEST_"))}
    env |= {"LOGICXKIT_RESOURCES": resources, "LOGICXKIT_DATA": data, SUBRUN: "1",
            "LOGICXKIT_REQUIRE_GOLDENS": "public"}
    return env


def _passed(stdout: str) -> int:
    m = re.search(r"(\d+) passed", stdout)
    return int(m.group(1)) if m else 0


def _skipped(stdout: str) -> int:
    m = re.search(r"(\d+) skipped", stdout)
    return int(m.group(1)) if m else 0


@unittest.skipIf(os.environ.get(SUBRUN), "the inner run must not recurse")
@unittest.skipUnless(CORPUS.is_dir(), f"no public corpus at {CORPUS}")
class CleanCloneTest(unittest.TestCase):
    def test_the_suite_is_green_with_the_tracked_corpus_and_no_owner_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "resources").mkdir()
            (root / "nodata").mkdir()
            run = subprocess.run(
                pytest_command(os.environ), cwd=REPO, capture_output=True, text=True,
                env=_env(str(root / "resources"), str(root / "nodata")))
        failed = [ln for ln in run.stdout.splitlines() if ln.startswith(("FAILED", "ERROR"))]
        self.assertEqual(run.returncode, 0,
                         "the suite a fresh clone runs is not green:\n" + "\n".join(failed)
                         + "\n" + run.stdout[-2000:])
        passed, skipped = _passed(run.stdout), _skipped(run.stdout)
        self.assertGreater(passed, 0, run.stdout[-2000:])
        self.assertLessEqual(skipped, SKIP_SHARE * (passed + skipped),
                             f"{skipped} of {passed + skipped} tests skip without the owner's files; a guard "
                             f"scoped too wide or a renamed key hides tests: {run.stdout[-2000:]}")


class InnerEnvTest(unittest.TestCase):
    def test_the_inner_run_requires_the_public_goldens_and_ignores_pytest_options(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"PYTEST_ADDOPTS": "-k nothing", "PYTEST_PLUGINS": "x",
                                          "LOGICXKIT_REQUIRE_GOLDENS": "1"}):
            env = _env("/r", "/d")
        self.assertEqual(env["LOGICXKIT_REQUIRE_GOLDENS"], "public")
        self.assertFalse({"PYTEST_ADDOPTS", "PYTEST_PLUGINS"} & set(env))

    def test_a_serial_run_starts_a_serial_inner_run(self):
        self.assertEqual(pytest_command({}), [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"])

    def test_a_run_on_workers_gives_the_inner_run_as_many(self):
        self.assertEqual(pytest_command({"PYTEST_XDIST_WORKER_COUNT": "12"}),
                         pytest_command({}) + ["-n", "12", "--dist", "loadscope"])

    def test_what_the_inner_run_is_asked_for_comes_last(self):
        self.assertEqual(pytest_command({"PYTEST_XDIST_WORKER_COUNT": "3"}, "--ignore=x.py")[-5:],
                         ["-n", "3", "--dist", "loadscope", "--ignore=x.py"])

    def test_a_run_that_passed_nothing_counts_as_zero(self):
        self.assertEqual(_passed("5 skipped in 0.1s"), 0)
        self.assertEqual(_passed("752 passed, 153 skipped in 3.8s"), 752)
        self.assertEqual((_skipped("752 passed, 153 skipped in 3.8s"), _skipped("9 passed in 1s")), (153, 0))


if __name__ == "__main__":
    unittest.main()
