"""A run on workers ends as the serial run ends: the same goldens line, the same exit code, and
the same failure when a required golden is missing. Each worker tallies the keys its own tests
ask for; `conftest` hands every tally to the controller, which prints the run's one line."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import _goldens
import _liveguard
from _paths import REPO

PAIR = ("tests/goldens/test_stack_header_flags.py", "tests/goldens/test_table_indices.py")
REQUIRED = "tests/goldens/test_apply_template.py"


def _run(*args: str, **env: str) -> subprocess.CompletedProcess:
    """A pytest run of its own: no option of this run's, and no required-goldens mode but ``env``'s."""
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith("PYTEST_") and k != _goldens.REQUIRE}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
                          cwd=REPO, capture_output=True, text=True, env=clean | env)


def _line(stdout: str) -> str | None:
    found = [ln.strip("- ") for ln in stdout.splitlines() if "goldens:" in ln]
    return found[-1] if found else None


@unittest.skipIf(os.environ.get(_goldens.SUBRUN), "a run that stands for a fresh clone's starts none of its own")
@unittest.skipUnless(importlib.util.find_spec("xdist"), "pytest-xdist is not installed")
@unittest.skipUnless((REPO / "tests" / "goldens").is_dir(), "no tests/goldens here")
class ParallelRunTest(unittest.TestCase):
    def test_two_workers_print_the_serial_runs_line_and_exit_as_it_exits(self):
        serial, parallel = _run("-p", "no:xdist", *PAIR), _run("-n", "2", *PAIR)       # and one with no xdist to load
        self.assertRegex(_line(serial.stdout) or "", r"^goldens: \d+ of \d+ keys found",
                         serial.stdout[-2000:])
        self.assertEqual((_line(parallel.stdout), parallel.returncode),
                         (_line(serial.stdout), serial.returncode),
                         parallel.stdout[-2000:] + parallel.stderr[-2000:])

    def test_a_required_golden_that_is_missing_fails_both_runs_by_name(self):
        with tempfile.TemporaryDirectory() as empty:
            env = {"LOGICXKIT_RESOURCES": empty, _goldens.REQUIRE: "1"}
            for workers in ((), ("-n", "2")):
                with self.subTest(workers=workers):
                    run = _run(*workers, REQUIRED, **env)
                    said = run.stdout + run.stderr
                    self.assertEqual(run.returncode, 1, said[-2000:])
                    self.assertRegex(said, r"keys found; missing: [^\n]*tracking-template")


class WorkerTallyTest(unittest.TestCase):
    """`conftest`'s two hooks, with a session and a node standing in for the ones workers bring."""

    def test_a_worker_hands_over_its_keys_and_its_live_reads(self):
        import conftest
        session = SimpleNamespace(config=SimpleNamespace(workeroutput={}))
        with mock.patch.dict(_goldens.asked, {"a": True, "b": False}, clear=True), \
                mock.patch.object(_liveguard, "violations", ["/x"]):
            conftest.pytest_sessionfinish(session)
        self.assertEqual(session.config.workeroutput,
                         {"goldens": {"a": True, "b": False}, "live": ["/x"]})

    def test_a_run_without_workers_hands_nothing_over(self):
        import conftest
        config = SimpleNamespace()
        conftest.pytest_sessionfinish(SimpleNamespace(config=config))
        self.assertEqual(vars(config), {})

    def test_the_controller_adds_what_a_worker_handed_over(self):
        import conftest
        node = SimpleNamespace(workeroutput={"goldens": {"b": True, "c": False}, "live": ["/y"]})
        with mock.patch.dict(_goldens.asked, {"a": True, "b": False}, clear=True), \
                mock.patch.object(_liveguard, "violations", ["/x"]):
            conftest.pytest_testnodedown(node, None)
            self.assertEqual(dict(_goldens.asked), {"a": True, "b": True, "c": False})
            self.assertEqual(_liveguard.violations, ["/x", "/y"])

    def test_a_worker_that_crashed_hands_nothing_over(self):
        import conftest
        with mock.patch.dict(_goldens.asked, {"a": True}, clear=True), \
                mock.patch.object(_liveguard, "violations", []):
            conftest.pytest_testnodedown(SimpleNamespace(), "crashed")
            self.assertEqual((dict(_goldens.asked), _liveguard.violations), ({"a": True}, []))


if __name__ == "__main__":
    unittest.main()
