"""Copying a project for an edit: the folder around a bundle comes along, Logic's autosaves stay
behind, an output that is a previous copy is refused rather than nested, and a folder already at the
destination is set aside until the run ends."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_retrack import project

from logicxkit.logic.services.arrange import project_copy


class ProjectFolderTest(unittest.TestCase):
    """A bundle given by its own path still brings its `Audio Files` along."""

    def test_the_bundle_path_copies_the_folder_around_it(self):
        import tempfile

        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "in/Song"
            bundle = folder / "Song.logicx"
            (bundle / "Alternatives/000").mkdir(parents=True)
            (bundle / "Alternatives/000/ProjectData").write_bytes(project())
            (folder / "Audio Files").mkdir()
            (folder / "Audio Files/take.wav").write_bytes(b"RIFF" + b"\x00" * 64)
            copied = copy_project(bundle, root / "out")
            self.assertEqual(copied["dest"], root / "out/Song/Song.logicx")
            self.assertTrue((root / "out/Song/Audio Files/take.wav").exists())

    def test_a_bundle_without_audio_beside_it_copies_alone(self):
        import tempfile

        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "in/templates/Song.logicx"
            (bundle / "Alternatives/000").mkdir(parents=True)
            (bundle / "Alternatives/000/ProjectData").write_bytes(project())
            copied = copy_project(bundle, root / "out")
            self.assertEqual(copied["dest"], root / "out/Song.logicx")

    def test_logic_autosaves_stay_behind(self):
        """Logic offers an autosave on open, and the source's predates every edit to the copy."""
        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            alt = root / "in/Song/Song.logicx/Alternatives/000"
            (alt / "Autosave").mkdir(parents=True)
            (alt / "Autosave/2026-09-25 02:48:04Z.songData").write_bytes(b"before the edit")
            (alt / "Autosave.songData").write_bytes(b"a file of that name")
            (alt / "ProjectData").write_bytes(project())
            copied = copy_project(root / "in/Song", root / "out")
            self.assertEqual([p.name for p in (copied["dest"] / "Alternatives/000").iterdir()], ["ProjectData"])
            self.assertTrue((alt / "Autosave/2026-09-25 02:48:04Z.songData").exists())

    def test_the_copytree_fallback_leaves_them_too(self):
        import subprocess
        from unittest import mock

        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "in/templates/Song.logicx"
            (bundle / "Alternatives/000/Autosave").mkdir(parents=True)
            (bundle / "Alternatives/000/ProjectData").write_bytes(project())
            with mock.patch("logicxkit.logic.services.arrange.project_copy.subprocess.run",
                            return_value=subprocess.CompletedProcess([], 1)):
                copied = copy_project(bundle, root / "out")
            self.assertEqual([p.name for p in (copied["dest"] / "Alternatives/000").iterdir()], ["ProjectData"])

    def test_a_clone_that_fails_part_way_is_made_again_whole(self):
        import subprocess

        def half(argv, **_kwargs):
            dest = Path(argv[-1])
            dest.mkdir()
            (dest / "half a file").write_bytes(b"ha")
            return subprocess.CompletedProcess(argv, 1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            song = root / "in/Song"
            (song / "Song.logicx/Alternatives/000").mkdir(parents=True)
            (song / "Song.logicx/Alternatives/000/ProjectData").write_bytes(project())
            (song / "Audio Files/Vox").mkdir(parents=True)
            (song / "Audio Files/Vox/take 2.wav").write_bytes(b"take 2")
            with mock.patch.object(project_copy.subprocess, "run", side_effect=half) as cloned:
                copied = project_copy.copy_project(song, root / "out")
            cloned.assert_called_once()
            names = [str(p.relative_to(song)) for p in sorted(song.rglob("*"))]
            copy = copied["dest_root"]
            self.assertEqual([str(p.relative_to(copy)) for p in sorted(copy.rglob("*"))], names)
            for name in names:
                if (song / name).is_file():
                    self.assertEqual((copy / name).read_bytes(), (song / name).read_bytes())


class NestedOutputTest(unittest.TestCase):
    """`--out` names the directory the copy goes INTO, not the copy itself.

    Aiming it at a previous output nested the new copy inside the stale one, leaving the stale
    build at the path Logic opens — so a correct rebuild looked like it had done nothing.
    """

    def _project(self, root: Path, name: str) -> Path:
        bundle = root / name / f"{name}.logicx"
        (bundle / "Alternatives/000").mkdir(parents=True)
        (bundle / "Alternatives/000/ProjectData").write_bytes(project())
        return root / name

    def test_pointing_out_at_a_previous_copy_is_refused(self):
        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = self._project(root / "in", "Song")
            out = root / "out"
            copy_project(src, out)                       # first build: out/Song
            with self.assertRaises(ValueError) as caught:
                copy_project(src, out / "Song")          # the mistake
            self.assertIn("already a copy", str(caught.exception))

    def test_rebuilding_into_the_same_container_replaces_in_place(self):
        from logicxkit.logic.services.arrange.project_copy import copy_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = self._project(root / "in", "Song")
            out = root / "out"
            first, second = copy_project(src, out), copy_project(src, out)
            self.assertEqual(first["dest"], second["dest"], "same path, no nesting")
            project_copy.finish_copy(second)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["Song"])


class SetAsideTest(unittest.TestCase):
    """A folder of the copy's name is set aside, not removed, until the caller says how the run ended."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.source = self.root / "in/Song.logicx"
        (self.source / "Alternatives/000").mkdir(parents=True)
        (self.source / "Alternatives/000/ProjectData").write_bytes(project())

    def folder(self, name: str, marker: str) -> Path:
        made = self.out / name
        made.mkdir(parents=True)
        (made / marker).write_text(marker)
        return made

    def names(self) -> list[str]:
        return sorted(p.name for p in self.out.iterdir())

    def test_an_earlier_folder_is_set_aside_not_removed(self):
        self.folder("Song.logicx", "A")
        copied = project_copy.copy_project(self.source, self.out)
        self.assertEqual(copied["previous"], self.out / ".Song.logicx.previous")
        self.assertFalse(copied["recovered"])
        self.assertEqual([p.name for p in copied["previous"].iterdir()], ["A"])
        self.assertEqual([p.name for p in copied["dest"].iterdir()], ["Alternatives"])

    def test_nothing_at_the_destination_sets_nothing_aside(self):
        copied = project_copy.copy_project(self.source, self.out)
        self.assertIsNone(copied["previous"])
        self.assertFalse(copied["recovered"])
        self.assertEqual(self.names(), ["Song.logicx"])

    def test_a_folder_a_killed_run_set_aside_is_put_back_first(self):
        self.folder(".Song.logicx.previous", "A")
        self.folder("Song.logicx", "B")
        copied = project_copy.copy_project(self.source, self.out)
        self.assertTrue(copied["recovered"])
        self.assertEqual([p.name for p in copied["previous"].iterdir()], ["A"])
        self.assertEqual(list(self.out.rglob("B")), [])

    def test_a_run_killed_between_the_two_renames_is_put_back_too(self):
        self.folder(".Song.logicx.previous", "A")
        copied = project_copy.copy_project(self.source, self.out)
        self.assertTrue(copied["recovered"])
        self.assertEqual([p.name for p in copied["previous"].iterdir()], ["A"])

    def test_a_leftover_discard_folder_is_removed(self):
        self.folder(".Song.logicx.discard", "A")
        project_copy.copy_project(self.source, self.out)
        self.assertEqual(self.names(), ["Song.logicx"])

    def test_a_copy_that_cannot_take_its_place_leaves_the_earlier_folder(self):
        """Ctrl-C, or a failure, while copying or between the two renames."""
        rename = Path.rename
        for failing in ("clone", "Song.logicx"):
            for error in (KeyboardInterrupt, OSError):
                def broken(path, target, failing=failing, error=error):
                    if Path(target).name == failing and path.name.endswith(".partial"):
                        raise error
                    return rename(path, target)

                def clone(_src, dest, error=error):
                    dest.mkdir()
                    raise error
                patch = (mock.patch("logicxkit.logic.services.arrange.project_copy._clone_tree", clone)
                         if failing == "clone" else mock.patch.object(Path, "rename", broken))
                with self.subTest(failing, error=error.__name__):
                    self.folder("Song.logicx", "A")
                    with patch, self.assertRaises(error):
                        project_copy.copy_project(self.source, self.out)
                    self.assertEqual(self.names(), ["Song.logicx"])
                    self.assertEqual([p.name for p in (self.out / "Song.logicx").iterdir()], ["A"])
                    shutil.rmtree(self.out)

    def test_finishing_removes_the_folder_set_aside(self):
        self.folder("Song.logicx", "A")
        copied = project_copy.copy_project(self.source, self.out)
        self.assertIsNone(project_copy.finish_copy(copied))
        self.assertEqual(self.names(), ["Song.logicx"])
        self.assertEqual([p.name for p in copied["dest"].iterdir()], ["Alternatives"])

    def test_a_folder_that_will_not_delete_is_named_and_never_put_back(self):
        """The delete fails part-way: the next run must not take what is left for a killed run's."""
        locked = self.folder("Song.logicx", "A") / "locked"
        locked.mkdir()
        (locked / "B").write_text("B")
        locked.chmod(0o500)
        copied = project_copy.copy_project(self.source, self.out)
        left = project_copy.finish_copy(copied)
        try:
            self.assertEqual(left, self.out / ".Song.logicx.discard")
            self.assertEqual(self.names(), [".Song.logicx.discard", "Song.logicx"])
        finally:
            (left / "locked").chmod(0o700)
        again = project_copy.copy_project(self.source, self.out)
        self.assertFalse(again["recovered"])
        self.assertEqual([p.name for p in again["previous"].iterdir()], ["Alternatives"])

    def test_a_folder_that_cannot_be_renamed_is_named_under_the_name_it_kept(self):
        self.folder("Song.logicx", "A")
        copied = project_copy.copy_project(self.source, self.out)
        with mock.patch.object(Path, "rename", side_effect=OSError):
            self.assertEqual(project_copy.finish_copy(copied), self.out / ".Song.logicx.previous")
        self.assertEqual([p.name for p in copied["dest"].iterdir()], ["Alternatives"])

    def test_undoing_removes_the_copy_and_puts_the_folder_back(self):
        self.folder("Song.logicx", "A")
        self.assertTrue(project_copy.undo_copy(project_copy.copy_project(self.source, self.out)))
        self.assertEqual(self.names(), ["Song.logicx"])
        self.assertEqual([p.name for p in (self.out / "Song.logicx").iterdir()], ["A"])

    def test_undoing_with_nothing_set_aside_leaves_nothing(self):
        self.assertFalse(project_copy.undo_copy(project_copy.copy_project(self.source, self.out)))
        self.assertEqual(self.names(), [])

    def test_a_file_or_a_link_at_the_destination_is_refused_and_left(self):
        self.out.mkdir()
        dest = self.out / "Song.logicx"
        for kind in ("file", "link"):
            if kind == "file":
                dest.write_text("mine")
            else:
                (self.root / "elsewhere").mkdir()
                dest.symlink_to(self.root / "elsewhere")
            with self.subTest(kind):
                with self.assertRaisesRegex(ValueError, "not a folder"):
                    project_copy.copy_project(self.source, self.out)
                self.assertEqual(self.names(), ["Song.logicx"])
                self.assertEqual(dest.is_symlink(), kind == "link")
            dest.unlink()


if __name__ == "__main__":
    unittest.main()
