"""Every `logic` command that takes a project, given one cut short: refused by name before the command runs. The
arguments are filled in from each command's own parser, so a command added later is run here too."""

import argparse
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _cliwalk
import _goldens
from _tree import changed, tree
from logicxkit.cli import main
from logicxkit.logic import _prefs, cli

KEY = "automation-volume-three-points-logic"
NO_PROJECT = {"build", "capabilities", "patch", "pst", "verify"}        # specs, the table, a .patch bundle
BY_OPTION = {"prefs": "--controlbar-from"}                              # no project among its positionals
# Where a command that got past the check would write: the roots go to the test's own folder, Logic's settings nowhere.
ROOTS = ("LOGICXKIT_DATA", "LOGICXKIT_RESOURCES", "LOGICXKIT_STRIP_ROOT", "HOME")
SETTINGS = ("backup", "write_settings", "write_controlbar_default")


def filled(action: argparse.Action) -> list[str]:
    """A value the parser takes for `action`, as often as it wants one."""
    value = str(next(iter(action.choices))) if action.choices else "1"
    return [value] * (action.nargs if isinstance(action.nargs, int) else 1)


def argv(name: str, parser: argparse.ArgumentParser, project: Path) -> list[str]:
    """The least the parser asks for, the project first."""
    given = [BY_OPTION[name], str(project)] if name in BY_OPTION else [str(project)]
    for action in [a for a in parser._actions if not a.option_strings][1:]:
        given += filled(action) if action.nargs not in ("?", "*") else []
    for action in parser._actions:
        if action.option_strings and action.required:
            given += [action.option_strings[0], *filled(action)]
    return given


@_goldens.needs(KEY)
class EveryCommandTest(unittest.TestCase):
    def test_a_project_cut_short_is_refused_before_the_command_runs(self):
        commands = {name: parser for name, parser in _cliwalk.parsers(cli.main) if parser.get_default("func")}
        self.assertLess(NO_PROJECT, commands.keys())
        for name in sorted(commands.keys() - NO_PROJECT):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                bundle = root / "in/Song.logicx"
                shutil.copytree(_goldens.path(KEY), bundle)
                data_file = bundle / "Alternatives/000/ProjectData"
                data_file.write_bytes(data_file.read_bytes()[:data_file.stat().st_size * 99 // 100])
                before, out, err = tree(root), io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, dict.fromkeys(ROOTS, tmp)), contextlib.chdir(root), \
                        mock.patch.multiple(_prefs, **dict.fromkeys(SETTINGS, mock.Mock(side_effect=AssertionError))), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(["logic", *name.split(), *argv(name, commands[name], bundle)])
                self.assertEqual((code, out.getvalue()), (1, ""), err.getvalue())
                self.assertIn("logicxkit logic: Song.logicx, Alternatives/000: cut short: ", err.getvalue())
                self.assertEqual(changed(before, tree(root)), [])


if __name__ == "__main__":
    unittest.main()
