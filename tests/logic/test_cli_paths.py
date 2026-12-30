"""Every string argument of `logicxkit logic` is classified as a path, which expands a quoted
`~`, or as not one; every path, as one that can name a project, which is checked before the command
runs, or as not one. A new argument fails here until it is put in one list or the other."""

import argparse
import shutil
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

import _goldens
from logicxkit.logic import cli
from logicxkit.logic._edit import CommandError

NOT_PATHS = {
    "add", "after", "assign", "by", "channel", "copy", "create", "hide", "input", "key", "key_at",
    "length", "mono", "move", "name", "output", "pane", "ramp", "remove", "rename", "row", "set",
    "note", "region", "setting", "show", "skip", "stack", "stereo", "time", "time_at", "track",
    "ref", "group", "off", "edits", "drum_map", "hit", "id", "category", "meter",
    "tempo", "intensity", "role", "unmapped", "select", "steps", "seed", "velocity", "clear",
    "plugin", "as_name", "side_chain", "source", "target", "bypass", "fader", "mode", "pan", "move_out",
    "flatten", "convert", "duplicate", "play", "ride",
    "threshold", "edge", "min_gap", "min_keep", "pad", "fade", "band", "above", "gate", "window", "against_band", "tilt_band", "tilt",
    "merge", "min_stop", "min_song", "fill", "breaks", "section", "onto"}

# Paths that name no project: an output, a spec, a map, a library, a folder of audio.
OTHER_PATHS = {"out", "spec", "library", "patch", "map", "propose_map", "export", "config", "apply", "backup_dir",
               "build", "audio", "save_map", "db", "maps", "setlist"}
KEY = "automation-volume-three-points-logic"


def _string_dests() -> set[str]:
    captured = {}

    def grab(self, *_a, **_k):
        captured.setdefault("parser", self)
        raise SystemExit(0)

    with mock.patch.object(argparse.ArgumentParser, "parse_args", grab), \
         mock.patch("builtins.print"):
        try:
            cli.main([])
        except SystemExit:
            pass
    flags = (argparse._HelpAction, argparse._StoreTrueAction, argparse._StoreFalseAction,
             argparse._StoreConstAction, argparse._CountAction)

    def dests(parser) -> set[str]:
        found = set()
        for a in parser._actions:
            if isinstance(a, argparse._SubParsersAction):
                found |= {d for p in a.choices.values() for d in dests(p)}
            elif not isinstance(a, flags) and a.type in (None, str) and a.dest not in ("help", "func"):
                found.add(a.dest)
        return found

    return dests(captured["parser"])


class PathArgsTest(unittest.TestCase):
    def test_every_string_argument_is_classified(self):
        self.assertEqual(sorted(_string_dests() - set(cli._PATH_ARGS) - NOT_PATHS), [])

    def test_no_name_is_in_both_lists(self):
        self.assertEqual(sorted(NOT_PATHS & set(cli._PATH_ARGS)), [])

    def test_every_path_name_is_some_commands_argument(self):
        self.assertEqual(sorted(set(cli._PATH_ARGS) - _string_dests()), [])

    def test_a_quoted_tilde_expands_in_a_single_path_and_a_list_of_them(self):
        args = Namespace(template="~/t.logicx", src="~/s.logicx", baseline=["~/x", "~/y"],
                         track=["~Name"])
        cli._expand_paths(args)
        home = str(Path.home())
        self.assertEqual((args.template, args.src), (f"{home}/t.logicx", f"{home}/s.logicx"))
        self.assertEqual(args.baseline, [f"{home}/x", f"{home}/y"])
        self.assertEqual(args.track, ["~Name"])


@_goldens.needs(KEY)
class ProjectArgsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cut = Path(tmp.name) / "Cut.logicx"
        shutil.copytree(_goldens.path(KEY), self.cut)
        data_file = self.cut / "Alternatives/000/ProjectData"
        data_file.write_bytes(data_file.read_bytes()[:data_file.stat().st_size // 2])

    def test_every_path_names_a_project_or_another_thing(self):
        self.assertEqual(sorted(set(cli._PROJECT_ARGS) & OTHER_PATHS), [])
        self.assertEqual(sorted(set(cli._PROJECT_ARGS) | OTHER_PATHS), sorted(cli._PATH_ARGS))

    def test_a_damaged_project_is_refused_from_every_argument_that_can_name_one(self):
        for name in cli._PROJECT_ARGS:
            for value in (str(self.cut), [str(_goldens.path(KEY)), str(self.cut)]):
                with self.subTest(name, listed=isinstance(value, list)):
                    with self.assertRaisesRegex(CommandError, "^Cut.logicx, Alternatives/000: cut short: "):
                        cli._require_whole(Namespace(cmd="x", **{name: value}))

    def test_a_path_that_names_no_project_is_not_read(self):
        for name in sorted(OTHER_PATHS):
            with self.subTest(name):
                cli._require_whole(Namespace(cmd="x", **{name: str(self.cut)}))

    def test_a_value_that_names_no_bundle_is_left_to_the_command(self):
        for value in (None, "", [], str(self.cut / "Alternatives/000/ProjectData"), str(self.cut / "no-such"),
                      str(self.cut.parent / "No.logicx"), str(self.cut / "Resources")):
            with self.subTest(str(value)[-20:]):
                cli._require_whole(Namespace(cmd="x", project=value))


if __name__ == "__main__":
    unittest.main()
