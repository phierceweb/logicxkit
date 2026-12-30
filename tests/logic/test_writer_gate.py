"""Writers leave no partial copy: a gate refusal or a failing step discards it, and a missing
`--out` or an existing image is refused before anything is written."""

import plistlib
import shutil
import struct
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

import _goldens
from _cli import data as project_data
from _cli import owner
from _records import chan, uuid
from test_stack_create import TRACKS, session

from logicxkit.logic._edit import CommandError, bump_track_count, edit_copy, plan_step
from logicxkit.logic._inspect import cmd_stacks
from logicxkit.logic._levels_cmd import cmd_levels
from logicxkit.logic.services.mixer.levels import read_levels, set_levels
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.regions.regions import ROW_COUNT_FROM_END, ROW_UNIT, row_count, song_container
from logicxkit.logic.services.stream.stream import project_records, reassemble

UNASSIGNED_ROW = "stack-convert-holding-folder-after-logic"     # 4 tracks; with no count another list, of 9 rows, is read as theirs


def bundle(root: Path, name: str, data: bytes) -> Path:
    alt = root / f"{name}.logicx" / "Alternatives" / "000"
    alt.mkdir(parents=True)
    (alt / "ProjectData").write_bytes(data)
    (alt / "MetaData.plist").write_bytes(plistlib.dumps({"NumberOfTracks": TRACKS}))
    return alt.parents[1]


def quiet_fader() -> bytes:
    loud = chan(0, "Audio 1", uuid=uuid(88), stack_index=1)
    return session().replace(loud, chan(0, "Audio 1", uuid=uuid(88), stack_index=1, fader=50))


class LevelsToTest(unittest.TestCase):
    def test_a_refused_result_leaves_no_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, dst = bundle(root, "Src", session()), bundle(root, "Dst", quiet_fader())
            with mock.patch("logicxkit.logic._levels_cmd.copy_levels",
                            side_effect=lambda s, d, by: (d + b"JUNK", {"matched": 0, "changed": [], "unchanged": 0, "unmatched": []})), \
                 mock.patch("builtins.print"):
                rc = cmd_levels(Namespace(project=str(src), to=str(dst), out=str(root / "out"),
                                          by="owner", json=False, fader=None, pan=None, ride=None))
            self.assertEqual(rc, 1)
            self.assertFalse((root / "out").exists() and any((root / "out").iterdir()))

    def test_a_clean_copy_lands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, dst = bundle(root, "Src", session()), bundle(root, "Dst", quiet_fader())
            with mock.patch("builtins.print"):
                rc = cmd_levels(Namespace(project=str(src), to=str(dst), out=str(root / "out"),
                                          by="owner", json=False, fader=None, pan=None, ride=None))
            self.assertEqual(rc, 0)
            out = (root / "out/Dst.logicx/Alternatives/000/ProjectData").read_bytes()
            self.assertEqual(read_levels(out)[0]["fader"], 90)


class StacksMoveTest(unittest.TestCase):
    def test_a_refused_result_leaves_no_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = bundle(root, "Song", session())
            with mock.patch("logicxkit.logic.services.arrange.stack_moves.move_to_stack",
                            side_effect=lambda d, *a, **k: d + b"JUNK"), mock.patch("builtins.print"):
                rc = cmd_stacks(Namespace(logicx=str(src), move=["Test Bounce:Drums"], move_out=None, out=str(root / "out")))
            self.assertEqual(rc, 1)
            self.assertFalse((root / "out").exists() and any((root / "out").iterdir()))

    def test_a_clean_move_lands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = bundle(root, "Song", session())
            with mock.patch("builtins.print"):
                rc = cmd_stacks(Namespace(logicx=str(src), move=["Test Bounce:Drums"], move_out=None, out=str(root / "out")))
            self.assertEqual(rc, 0)
            out = (root / "out/Song.logicx/Alternatives/000/ProjectData").read_bytes()
            rows = {r["name"]: r for r in read_tracks(out, TRACKS)}
            self.assertTrue(rows["Test Bounce"]["member"])


class StepRaisesTest(unittest.TestCase):
    def _two_alternatives(self, root: Path) -> Path:
        src = bundle(root, "Song", session())
        alt = src / "Alternatives" / "001"
        alt.mkdir()
        (alt / "ProjectData").write_bytes(session())
        (alt / "MetaData.plist").write_bytes(plistlib.dumps({"NumberOfTracks": TRACKS}))
        return src

    def test_a_step_that_raises_on_a_later_alternative_leaves_no_bundle(self):
        for exc in (CommandError("'Ride': no track by that name"), ValueError("another layout")):
            def step(data, count, data_file, exc=exc):
                if data_file.parent.name == "001":
                    raise exc
                bump_track_count(data_file)
                return data

            with self.subTest(raised=type(exc).__name__), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src = self._two_alternatives(root)
                with mock.patch("builtins.print"), self.assertRaises(type(exc)):
                    edit_copy(src, root / "out", step)
                self.assertFalse((root / "out" / "Song.logicx").exists())

    def test_each_alternative_gets_its_own_track_count(self):
        seen = {}

        def step(data, count, data_file):
            seen[data_file.parent.name] = count
            bump_track_count(data_file)
            return data

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = self._two_alternatives(root)
            (src / "Alternatives" / "001" / "MetaData.plist").write_bytes(plistlib.dumps({"NumberOfTracks": TRACKS + 3}))
            with mock.patch("builtins.print"):
                edit_copy(src, root / "out", step)
        self.assertEqual(seen, {"000": TRACKS, "001": TRACKS + 3})


def a_row_too_many(data: bytes, tracks: int = 4) -> bytes:
    """The song container says one row more than the track list read for ``tracks`` holds."""
    records = project_records(data)
    song = song_container(records, arrange_run(records, tracks))
    raw = bytearray(records[song.start].raw)
    struct.pack_into("<I", raw, len(raw) - ROW_COUNT_FROM_END, ROW_UNIT * (row_count(records, song) + 1))
    out = [r.raw for r in records]
    out[song.start] = bytes(raw)
    return reassemble(data, out)


@_goldens.needs(UNASSIGNED_ROW)
class TrackCountTest(unittest.TestCase):
    """The gate of a write and of a plan, and a step's own region moves, read the track list by the track count of the
    alternative at hand. 001 is the save; 000 is the same with a count that names the other list, and no step edits it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.song, self.out = Path(tmp.name, "Song.logicx"), Path(tmp.name, "out")
        shutil.copytree(_goldens.path(UNASSIGNED_ROW), self.song)
        first = self.song / "Alternatives/000"
        shutil.copytree(first, self.song / "Alternatives/001")
        metadata = plistlib.loads((first / "MetaData.plist").read_bytes())
        (first / "MetaData.plist").write_bytes(plistlib.dumps(metadata | {"NumberOfTracks": 8}))
        self.data_file = self.song / "Alternatives/001/ProjectData"
        quiet = mock.patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    def runs(self, edit, more_tracks: int = 0):
        """A write and a plan of a step that makes ``edit`` of 001 and adds to its track count."""
        def step(data, _count, data_file):
            if data_file.parent.name == "000":
                return data
            if more_tracks:
                bump_track_count(data_file, more_tracks)
            return edit(data)
        return {"write": lambda: edit_copy(self.song, self.out, step), "plan": lambda: plan_step(self.song, step)}

    def test_a_row_count_the_step_breaks_is_refused(self):
        for name, run in self.runs(a_row_too_many).items():
            with self.subTest(name), self.assertRaisesRegex(CommandError, r"(?s)^001: .*row count off"):
                run()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_one_that_was_off_before_is_no_refusal(self):
        self.data_file.write_bytes(a_row_too_many(self.data_file.read_bytes()))
        for name, run in self.runs(lambda data: data).items():
            with self.subTest(name):
                run()

    def test_the_result_is_read_by_the_count_the_step_leaves(self):
        for name, run in self.runs(a_row_too_many, more_tracks=4).items():       # 8 tracks: the list of 9 rows is the nearest
            with self.subTest(name):
                run()

    def test_a_count_the_step_leaves_is_refused_when_the_list_it_names_is_off(self):
        self.data_file.write_bytes(a_row_too_many(self.data_file.read_bytes(), tracks=8))
        for name, run in self.runs(lambda data: data, more_tracks=4).items():
            with self.subTest(name), self.assertRaisesRegex(CommandError, r"(?s)^001: .*row count off"):
                run()

    def test_the_steps_region_moves_are_asked_for_with_the_count_before_it(self):
        asked = {}

        def step(data, _count, data_file):
            bump_track_count(data_file, 1)
            return data if data_file.parent.name == "000" else set_levels(data, {owner(data, "Audio 1"): {"fader": 50}})[0]
        edit_copy(self.song, self.out, step, moved=lambda data, count, data_file: asked.update(
            {data_file.parent.name: (count, data == self.data_file.read_bytes())}) or ())
        self.assertEqual(asked, {"000": (8, True), "001": (4, True)})


class FailedRunTest(unittest.TestCase):
    def test_a_run_that_exits_1_replaces_the_folder_once_a_byte_changed_though_the_length_did_not(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("builtins.print"):
            root = Path(tmp)
            src, earlier = bundle(root, "Song", quiet_fader()), root / "out/Song.logicx"
            for after, kept in ((quiet_fader(), True), (session(), False)):
                self.assertEqual(len(after), len(quiet_fader()))
                shutil.rmtree(root / "out", ignore_errors=True)
                earlier.mkdir(parents=True)
                (earlier / "MY-NOTES.txt").write_text("keep")
                with self.subTest(kept=kept):
                    copy = edit_copy(src, root / "out", lambda _data, _count, _file, after=after: after, failed=lambda: True)
                    self.assertEqual(copy, None if kept else earlier)
                    self.assertEqual((earlier / "MY-NOTES.txt").exists(), kept)
                    if not kept:
                        self.assertEqual(project_data(earlier), after)


class LevelsSourceTest(unittest.TestCase):
    def test_a_missing_source_project_is_refused_with_a_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dst = bundle(root, "Dst", session())
            with mock.patch("builtins.print") as printed:
                rc = cmd_levels(Namespace(project=str(root / "nope.logicx"), to=str(dst),
                                          out=str(root / "out"),
                                          by="owner", json=False, fader=None, pan=None, ride=None))
            self.assertEqual(rc, 2)
            self.assertTrue(any("nope.logicx" in str(c) for c in printed.call_args_list), printed.call_args_list)


class ApplyTemplateOutTest(unittest.TestCase):
    def test_a_real_run_without_out_is_refused_before_anything_is_read(self):
        from logicxkit.logic.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = bundle(root, "Template", session())
            project = bundle(root, "Song", quiet_fader())
            with mock.patch("builtins.print") as printed:
                rc = main(["apply-template", str(template), str(project)])
            self.assertEqual(rc, 2)
            self.assertTrue(any("--out" in str(c) for c in printed.call_args_list), printed.call_args_list)


class ImageOverwriteTest(unittest.TestCase):
    def _bundle_with_image(self, root: Path) -> Path:
        src = bundle(root, "Song", session())
        (src / "Alternatives/000/WindowImage.jpg").write_bytes(b"\xff\xd8 new")
        return src

    def test_an_existing_file_is_kept_without_overwrite(self):
        from logicxkit.logic.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, out = self._bundle_with_image(root), root / "shot.jpg"
            out.write_bytes(b"mine")
            with mock.patch("builtins.print"):
                self.assertEqual(main(["image", str(src), "-o", str(out)]), 1)
                self.assertEqual(out.read_bytes(), b"mine")
                self.assertEqual(main(["image", str(src), "-o", str(out), "--overwrite"]), 0)
            self.assertEqual(out.read_bytes(), b"\xff\xd8 new")


if __name__ == "__main__":
    unittest.main()
