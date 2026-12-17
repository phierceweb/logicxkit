"""The sentences `docs/commands.md` and the CHANGELOG state for a project that is not whole, and for one another Logic
saved. Each is held here word for word beside its rule, written from the sentence alone: a file cut short, or one
that is no project, is refused by every `logic` command and the alternative is named; bytes changed inside one record
are read; a save of any format is read, with a line for one from before Logic 11.2. The rule is run over copies of one
real save damaged with a fixed seed, or with another format written in its header."""

import contextlib
import io
import os
import random
import re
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
from logicxkit.logic.services.stream.stream import BODY_START, HEADER, project_records
from logicxkit.logic.services.stream.validate import FORMAT_AT
from logicxkit.logicx import project_data

ROOT = Path(__file__).resolve().parents[2]
KEY = "automation-volume-three-points-logic"
REFUSED = ("Every `logic` command refuses a project whose `ProjectData` is cut short or is not a Logic project file, "
           "naming the alternative.")
SENTENCES = (("docs/commands.md", REFUSED),
             ("docs/commands.md", "Damage inside the file that leaves its records in sequence is not detected."),
             ("CHANGELOG.md", "Every `logic` command refuses a project whose `ProjectData` is cut short or is not a "
                              "Logic project file; the readers used to print what they found."),
             ("docs/commands.md", "One such project in a folder given to `plugins` refuses the whole run, by name."),
             ("docs/commands.md", "A `ProjectData` named to `recdiff` on its own, or by its folder, is not checked."),
             ("docs/commands.md", "No reader refuses a save for its format. Most `logic` reads of a project saved before "
                                  "Logic 11.2 say so on stderr, naming the alternative, since a command may miss track "
                                  "names in it; `LOGICXKIT_NO_NOTICE=1` silences the line."),
             ("CHANGELOG.md", "One such project in a folder given to `plugins` refuses the whole run, by name."),
             ("CHANGELOG.md", "Most `logic` reads of a project saved before Logic 11.2 say so on stderr, naming the "
                              "alternative; `LOGICXKIT_NO_NOTICE=1` silences the line."))
BEFORE_11_2, SINCE = (1771, 2000, 2510), (2511, 2512, 2513, 2514, 2600)          # the format word of a save
READS = (("project",), ("stacks", "--tracks"), ("regions",), ("midi",), ("markers",), ("sessionplayer",),
         ("automation",), ("settings",), ("header",), ("controlbar",), ("toolbar",), ("modes",), ("metronome",),
         ("width",), ("group",), ("arrangement",), ("tempo",), ("signature",), ("levels",), ("manifest",),
         ("plugins",))
NO_PROJECT = ["build", "capabilities", "patch", "pst", "verify"]        # specs, the table, a .patch bundle
SEED = 20261203


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def cut_short(data: bytes) -> dict[str, bytes]:
    return {f"cut to {p}%": data[:len(data) * p // 100] for p in (10, 50, 90, 99)}


def no_project(data: bytes) -> dict[str, bytes]:
    return {"empty": b"", "another signature": b"RIFF" + data[4:]}


def changed_inside(data: bytes) -> dict[str, bytes]:
    """Four bytes changed inside one record's content, six records taken at random."""
    rng, made, at, spans = random.Random(SEED), {}, BODY_START, []
    for r in project_records(data):
        if len(r.raw) >= HEADER + 4:
            spans.append((at + HEADER, at + len(r.raw) - 4))
        at += len(r.raw)
    for first, last in rng.sample(spans, 6):
        where = rng.randint(first, last)
        made[f"changed at {where}"] = data[:where] + rng.randbytes(4) + data[where + 4:]
    return made


@_goldens.needs(KEY)
class DamagedReadsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bundle = Path(tmp.name) / "Song.logicx"
        shutil.copytree(_goldens.path(KEY), self.bundle)
        self.whole = project_data(self.bundle)

    def read(self, data: bytes, command: str, *rest, named: Path | None = None) -> tuple[int, str, str]:
        (self.bundle / "Alternatives/000/ProjectData").write_bytes(data)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["logic", command, str(named or self.bundle), *rest])
        return code, out.getvalue(), err.getvalue()

    def test_a_file_cut_short_or_no_project_is_refused_naming_the_alternative(self):
        cases = {"cut short": cut_short(self.whole), "not a Logic project file": no_project(self.whole)}
        self.assertTrue(all(cases.values()), "the sentence has no case")
        for why, inputs in cases.items():
            for name, data in inputs.items():
                for command in READS:
                    with self.subTest(command[0], damage=name):
                        code, out, err = self.read(data, *command)
                        self.assertEqual((code, out), (1, ""), err)
                        self.assertIn(f"Alternatives/000: {why}", err)

    def test_a_folder_of_projects_is_refused_for_each_one_the_command_reads(self):
        """A damaged project beside a whole one: the command refuses it by name, or never reads it and says what
        it says of the whole one alone."""
        songs = self.bundle.parent / "Songs"
        shutil.copytree(self.bundle, songs / "First/Song.logicx")
        alone = {command: self.read(self.whole, *command, named=songs) for command in READS}
        self.bundle = songs / "Second/Song.logicx"
        shutil.copytree(songs / "First/Song.logicx", self.bundle)
        refusing = set()
        for why, inputs in {"cut short": cut_short(self.whole), "not a Logic project file": no_project(self.whole)}.items():
            for name, data in inputs.items():
                for command in READS:
                    with self.subTest(command[0], damage=name):
                        code, out, err = self.read(data, *command, named=songs)
                        if (code, out, err) == alone[command]:
                            continue
                        refusing.add(command[0])
                        self.assertEqual((code, out), (1, ""), err)
                        self.assertIn(f"Second/Song.logicx, Alternatives/000: {why}", err)
        self.assertEqual(refusing, {"plugins"})          # the one command that reads every project under a folder

    def test_a_project_file_named_to_recdiff_on_its_own_or_by_its_folder_is_not_checked(self):
        whole, loose = self.bundle.parent / "whole", self.bundle.parent / "05"
        whole.write_bytes(self.whole)
        loose.mkdir()
        for name, data in {**cut_short(self.whole), **no_project(self.whole)}.items():
            (loose / "ProjectData").write_bytes(data)
            for given in (loose / "ProjectData", loose, self.bundle / "Alternatives/000"):
                with self.subTest(damage=name, given=given.name):
                    code, out, err = self.read(data, "recdiff", str(given), named=whole)
                    self.assertIn(code, (0, 1))
                    self.assertEqual((err, "same " in out), ("", True))
                    self.assertEqual(self.read(data, "recdiff", str(self.bundle), named=whole)[:2], (1, ""))

    def test_a_save_of_any_format_is_read_and_one_from_before_logic_11_2_is_named(self):
        for command in (*READS, ("diff", str(self.bundle)), ("recdiff", str(self.bundle))):
            with mock.patch.dict(os.environ, LOGICXKIT_NO_NOTICE=""):
                code, out, err = self.read(self.whole, *command)
                self.assertEqual((code, err), (0, ""), out)
                for word in (*BEFORE_11_2, *SINCE):
                    saved = self.whole[:FORMAT_AT] + struct.pack("<H", word) + self.whole[FORMAT_AT + 2:]
                    with self.subTest(command[0], format=word):
                        code, read, err = self.read(saved, *command)
                        self.assertEqual((code, read), (0, out), err)
                        self.assertEqual("Song.logicx, Alternatives/000 was saved by an earlier Logic" in err, word in BEFORE_11_2)
                        self.assertEqual(err.count("\n"), word in BEFORE_11_2)
                        with mock.patch.dict(os.environ, LOGICXKIT_NO_NOTICE="1"):
                            self.assertEqual(self.read(saved, *command), (0, out, ""))

    def test_bytes_changed_inside_one_record_are_not_refused_as_damage(self):
        """What a reader then makes of the record is its own affair; the check at the door lets it by."""
        inputs = changed_inside(self.whole)
        self.assertTrue(inputs, "the sentence has no case")
        for name, data in inputs.items():
            with self.subTest(name):
                self.assertNotEqual(data, self.whole)
                code, out, err = self.read(data, "stacks", "--tracks")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(out)

    def test_the_commands_the_check_does_not_reach_take_no_project(self):
        """`every logic command`: one that takes a project and is not checked would show up here."""
        checked = {name for name, action in _cliwalk.arguments(cli.main) if action.dest in cli._PROJECT_ARGS}
        every = {name for name, parser in _cliwalk.parsers(cli.main) if name and parser.get_default("func")}
        self.assertEqual(sorted(every - checked), NO_PROJECT)

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


if __name__ == "__main__":
    unittest.main()
