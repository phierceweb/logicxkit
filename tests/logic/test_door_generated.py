"""The check before every command, over every mix of whole, older and damaged alternatives up to three, the project
named four ways. Expected from the mix alone: the first damaged alternative, in name order, refuses the run and is
the one named; without one the command runs, and each older alternative has its line, in name order."""

import contextlib
import io
import itertools
import os
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from logicxkit.cli import main
from logicxkit.logicx import project_data

KEY = "automation-volume-three-points-logic"
DAMAGE = {"cut": "cut short: ", "empty": "not a Logic project file", "counted again": "its records stop at byte ",
          "longer": "its header counts ", "older and cut": "cut short: ", "folder": "", "locked": "", "dangling": ""}
WHOLE = ("whole", "older")
OFTEN = ("whole", "older", "cut", "folder")          # the ones mixed three at a time
NAMED = ("bundle", "trailing slash", "folder", "link")


def content(state: str, data: bytes) -> bytes:
    cut, older = data[:len(data) // 2], data[:4] + struct.pack("<H", 2000) + data[6:]
    return {"whole": data, "older": older, "cut": cut, "older and cut": older[:len(cut)], "empty": b"",
            "counted again": cut[:16] + struct.pack("<I", len(cut) - 24) + cut[20:], "longer": data + bytes(16)}[state]


@_goldens.needs(KEY)
class DoorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = project_data(_goldens.path(KEY))
        notice = mock.patch.dict(os.environ)
        notice.start()
        self.addCleanup(notice.stop)
        os.environ.pop("LOGICXKIT_NO_NOTICE", None)

    def bundle(self, states: tuple[str, ...]) -> Path:
        made = self.root / "songs" / "Song.logicx"
        shutil.rmtree(made, ignore_errors=True)
        (made / "Alternatives").mkdir(parents=True)
        for n, state in enumerate(states):
            at = made / "Alternatives" / f"{n:03d}"
            shutil.copytree(_goldens.path(KEY) / "Alternatives/000", at)
            data_file = at / "ProjectData"
            if state in ("folder", "dangling"):
                data_file.unlink()
                data_file.mkdir() if state == "folder" else data_file.symlink_to(self.root / "gone")
            elif state == "locked":
                data_file.chmod(0)
            else:
                data_file.write_bytes(content(state, self.data))
        return made

    def argument(self, named: str, bundle: Path) -> str:
        link = self.root / "link.logicx"
        if named == "link" and not link.is_symlink():
            link.symlink_to(bundle)
        return {"bundle": str(bundle), "trailing slash": f"{bundle}/", "folder": str(bundle.parent), "link": str(link)}[named]

    def ran(self, argument: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["logic", "tempo", argument])
        return code, out.getvalue(), err.getvalue()

    @unittest.skipIf(os.geteuid() == 0, "root reads a locked file")
    def test_every_mix_is_refused_or_read_as_it_was_made(self):
        states = (*WHOLE, *DAMAGE)
        plain = self.ran(self.argument("bundle", self.bundle(("whole",))))
        self.assertEqual((plain[0], plain[2]), (0, ""))
        for mix in (*itertools.product(states), *itertools.product(states, repeat=2), *itertools.product(OFTEN, repeat=3)):
            bundle = self.bundle(mix)
            bad = next(((n, s) for n, s in enumerate(mix) if s in DAMAGE), None)
            for named in NAMED if len(mix) < 3 else NAMED[:1]:
                with self.subTest(alternatives=mix, named=named):
                    shown = "link.logicx" if named == "link" else "Song.logicx"
                    code, out, err = self.ran(self.argument(named, bundle))
                    if bad:
                        self.assertEqual((code, out, err.count("\n")), (1, "", 1), err)
                        self.assertIn(f"Alternatives/{bad[0]:03d}", err)
                        if DAMAGE[bad[1]]:
                            self.assertTrue(err.startswith(f"logicxkit logic: {shown}, Alternatives/{bad[0]:03d}: "
                                                           f"{DAMAGE[bad[1]]}"), err)
                    else:
                        self.assertEqual((code, out), (0, plain[1].replace("Song.logicx", shown)), err)
                        self.assertEqual(err, "".join(
                            f"logicxkit: {shown}, Alternatives/{n:03d} was saved by an earlier Logic (file format 2000); "
                            "a command that reads it may miss track names\n" for n, s in enumerate(mix) if s == "older"))


if __name__ == "__main__":
    unittest.main()
