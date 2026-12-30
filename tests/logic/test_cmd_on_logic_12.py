"""Each command that writes a project, run as a user runs it on one Logic 12 saved: its row in the capability table takes
the format, and the copy it writes is of that format, sound, and changed."""

import json
import tempfile
import unittest
from pathlib import Path

import _goldens
import test_cmd_given_a_folder as given
from _cli import run
from test_format import MEASURED

from logicxkit.logic._capabilities import formats
from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.stream.validate import file_format, validate_project

TAKES, UNPLAYED = "logic-11-2-a-converted", "legacy-song"
# the commands no public Logic 12 save can show, a take folder or an unplayed audio file being needed; {1} a lane not playing
ON_SESSIONS = {"takes": (TAKES, ("{0}", "--flatten")), "takes --unpack": (TAKES, ("{0}", "--unpack")),
               "takes --play": (TAKES, ("{0}", "--play", "{1}")), "files": (UNPLAYED, ("{0}", "--clean"))}


class OnLogic12:
    def writes(self, command: str, song: Path, argv: list) -> None:
        name = command.split(" --")[0]
        before = first_project_data(song)
        self.assertIn(MEASURED, formats(name.split()[0]))
        self.assertEqual(file_format(before), MEASURED)
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run(*name.split(), *argv, "--out", Path(tmp, "out"))
            self.assertEqual(code, 0, text)
            (copy,) = Path(tmp, "out").rglob("*.logicx")
            after = first_project_data(copy)
            self.assertEqual(file_format(after), MEASURED)
            self.assertLessEqual(set(validate_project(after)), set(validate_project(before)))
            self.assertNotEqual(given.files(copy), given.files(song), text)


@_goldens.needs(*given.SAVES)
class PublicTest(OnLogic12, given.Made, unittest.TestCase):
    def test_every_command_writes_a_logic_12_project(self):
        for command, (keys, argv) in given.COMMANDS.items():
            if command in ON_SESSIONS:
                continue
            with self.subTest(command):
                song, other = self.source(keys[0]), self.source(keys[-1])
                self.writes(command, song, [a.format(song, other, tmp=self.tmp, beat=self.beat) for a in argv])


@_goldens.needs(TAKES, UNPLAYED)
class SessionsTest(OnLogic12, unittest.TestCase):
    def test_the_rest_write_a_logic_12_session(self):
        self.assertEqual(ON_SESSIONS.keys() - given.COMMANDS.keys(), set())
        folder = json.loads(run("takes", _goldens.path(TAKES), "--json")[1])["take_folders"][0]
        other = f"{folder['track']}={1 if folder['playing'] != 1 else 2}"
        for command, (key, argv) in ON_SESSIONS.items():
            with self.subTest(command):
                self.writes(command, _goldens.path(key), [a.format(_goldens.path(key), other) for a in argv])


if __name__ == "__main__":
    unittest.main()
