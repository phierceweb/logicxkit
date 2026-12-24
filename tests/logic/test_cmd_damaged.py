"""A project whose ProjectData is not whole is refused before the command runs, and one an earlier Logic saved is
named on stderr before it is read, through the entry point a shell uses."""

import contextlib
import io
import os
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _cliwalk
import _goldens
from logicxkit.cli import main
from logicxkit.logic import cli
from logicxkit.logic.services.stream.validate import FORMAT_AT

KEY = "automation-volume-three-points-logic"
READS = (("project",), ("stacks", "--tracks"), ("tempo",), ("signature",), ("levels",), ("modes",), ("regions",),
         ("takes",), ("files",), ("settings", "--json"))
# Each command that takes more than one project: the whole one is WHOLE, the damaged one CUT.
SECOND = {"header": ("WHOLE", "--from", "CUT"), "controlbar": ("WHOLE", "--from", "CUT"),
          "toolbar": ("WHOLE", "--from", "CUT"), "modes": ("WHOLE", "--from", "CUT"),
          "metronome": ("WHOLE", "--from", "CUT"), "send": ("WHOLE", "--from", "CUT"),
          "levels": ("WHOLE", "--to", "CUT"), "diff": ("WHOLE", "CUT"), "recdiff": ("WHOLE", "CUT"),
          "transplant": ("WHOLE", "CUT"), "apply-template": ("WHOLE", "CUT"),
          "migrate": ("WHOLE", "--template", "CUT")}


def apart(*argv) -> tuple[int, str, str]:
    """`logicxkit logic <argv>`: its exit code, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(["logic", *map(str, argv)])
    return code, out.getvalue(), err.getvalue()


class Copies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "Song.logicx"
        shutil.copytree(_goldens.path(KEY), self.bundle)
        self.file = self.bundle / "Alternatives/000/ProjectData"
        self.out = self.root / "out"
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("LOGICXKIT_NO_NOTICE", None)


@_goldens.needs(KEY)
class DamagedProjectTest(Copies):
    def cut(self, alternative: str = "000") -> None:
        data_file = self.bundle / "Alternatives" / alternative / "ProjectData"
        data_file.write_bytes(data_file.read_bytes()[:data_file.stat().st_size // 2])

    def refused(self, alternative: str, *argv) -> None:
        code, out, err = apart(*argv)
        self.assertEqual((code, out), (1, ""), err)
        self.assertTrue(err.startswith(f"logicxkit logic: Song.logicx, Alternatives/{alternative}: cut short: "), err)
        self.assertEqual(err.count("\n"), 1, err)

    def test_a_reader_refuses_it_and_prints_nothing(self):
        self.cut()
        for command, *rest in READS:
            with self.subTest(command):
                self.refused("000", command, self.bundle, *rest)

    def test_a_writer_refuses_it_before_anything_is_made(self):
        self.cut()
        self.refused("000", "rename", self.bundle, "--out", self.out, "--track", "Audio 1=X")
        self.assertFalse(self.out.exists())

    def test_a_folder_holding_the_project_is_checked_like_the_bundle(self):
        self.cut()
        self.refused("000", "tempo", self.root)

    def test_a_second_project_is_checked_like_the_first(self):
        whole = self.root / "Whole.logicx"
        shutil.copytree(self.bundle, whole)
        self.cut()
        names = {"WHOLE": whole, "CUT": self.bundle}
        for command, argv in SECOND.items():
            with self.subTest(command):
                self.refused("000", command, *(names.get(a, a) for a in argv))
        self.refused("000", "recdiff", whole, whole, "--baseline", whole, self.bundle)

    def test_the_commands_that_take_a_second_project_are_all_here(self):
        named = [name for name, action in _cliwalk.arguments(cli.main) if action.dest in cli._PROJECT_ARGS]
        self.assertEqual(sorted({name for name in named if named.count(name) > 1}), sorted(SECOND))

    def test_a_quoted_home_path_is_checked(self):
        self.cut()
        os.environ["HOME"] = str(self.root)
        self.refused("000", "tempo", "~/Song.logicx")

    def test_a_plan_and_a_json_read_are_refused_in_the_same_words(self):
        self.cut()
        self.refused("000", "rename", self.bundle, "--plan", "--track", "Audio 1=X")
        self.refused("000", "project", self.bundle, "--json")

    def test_a_scan_given_one_project_names_it(self):
        self.cut()
        self.refused("000", "plugins", self.bundle)

    def test_a_refused_write_prints_no_notice(self):
        """`regions --transpose` is a write that earns one."""
        argv = ("regions", self.bundle, "--transpose", "1=2", "--out", self.out)
        self.assertIn("logicxkit: 'regions' is DERIVED", apart(*argv)[2])
        self.cut()
        self.refused("000", *argv)

    def test_any_damaged_alternative_refuses_the_run(self):
        shutil.copytree(self.bundle / "Alternatives/000", self.bundle / "Alternatives/001")
        self.cut("001")
        self.refused("001", "tempo", self.bundle)

    def test_a_scan_refuses_for_any_project_in_the_folder_and_says_where_it_is(self):
        songs = self.root / "Songs"
        for name in ("First", "Second"):
            shutil.copytree(self.bundle, songs / name / "Song.logicx")
        code, out, err = apart("plugins", songs)
        self.assertEqual((code, err, out.count("Song.logicx: ")), (0, "", 2), out)
        data_file = songs / "Second/Song.logicx/Alternatives/000/ProjectData"
        data_file.write_bytes(data_file.read_bytes()[:data_file.stat().st_size // 2])
        code, out, err = apart("plugins", songs)
        self.assertEqual((code, out, err.count("\n")), (1, "", 1), err)
        self.assertTrue(err.startswith("logicxkit logic: Second/Song.logicx, Alternatives/000: cut short: "), err)

    def test_a_bare_project_file_is_left_to_the_command(self):
        self.cut()
        code, out, err = apart("recdiff", self.file, self.file)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out)


@_goldens.needs(KEY)
class EarlierLogicTest(Copies):
    def saved_by(self, word: int) -> None:
        data = bytearray(self.file.read_bytes())
        struct.pack_into("<H", data, FORMAT_AT, word)
        self.file.write_bytes(bytes(data))

    LINE = ("logicxkit: Song.logicx, Alternatives/000 was saved by an earlier Logic (file format 2000); a command that "
            "reads it may miss track names\n")

    def test_a_read_says_so_on_stderr_and_prints_what_it_would(self):
        plain = {command: apart(command, self.bundle, *rest) for command, *rest in READS}
        self.saved_by(2000)
        for command, *rest in READS:
            with self.subTest(command):
                self.assertEqual(plain[command][2], "")
                self.assertEqual(apart(command, self.bundle, *rest), (*plain[command][:2], self.LINE))

    def test_a_project_named_twice_is_named_once(self):
        self.saved_by(2000)
        self.assertEqual(apart("diff", self.bundle, self.bundle)[2], self.LINE)

    def test_a_scan_names_each_project_an_earlier_logic_saved(self):
        self.saved_by(2000)
        for name in ("First", "Second"):
            shutil.copytree(self.bundle, self.root / "Songs" / name / "Song.logicx")
        self.assertEqual(apart("plugins", self.root / "Songs")[2],
                         "".join(self.LINE.replace("Song.logicx", f"{name}/Song.logicx") for name in ("First", "Second")))

    def test_the_line_stops_at_logic_11_2s_format(self):
        self.saved_by(2510)
        self.assertEqual(apart("tempo", self.bundle)[2], self.LINE.replace("2000", "2510"))
        self.saved_by(2511)
        self.assertEqual(apart("tempo", self.bundle)[2], "")

    def test_a_write_or_a_plan_carries_none(self):
        self.saved_by(2000)
        for flags in (("--out", self.out), ("--plan",)):
            with self.subTest(flags[0]):
                code, out, err = apart("rename", self.bundle, "--track", "Audio 1=X", *flags)
                self.assertEqual(code, 1, out + err)
                self.assertNotIn("may miss track names", err)
                self.assertIn("saved by an earlier Logic (file format 2000", out + err)

    def test_the_notice_variable_silences_it(self):
        self.saved_by(2000)
        for value, line in (("1", ""), ("", self.LINE)):          # an empty value counts as unset
            os.environ["LOGICXKIT_NO_NOTICE"] = value
            self.assertEqual(apart("tempo", self.bundle)[2], line)


if __name__ == "__main__":
    unittest.main()
