"""A write whose copy would go over a project it reads is refused, by every command that takes a second project: the
one named last in the command's arguments, or after `--from`, `--to` or `--template`, is under `--out` by the copy's
own name, whether its path is typed in full or from where the command is run."""

import contextlib
import shutil
import unittest
from pathlib import Path

import _cliwalk
import _goldens
from test_cmd_damaged import KEY, SECOND, Copies, apart

from logicxkit.logic import cli

MORE = {"send": ("--copy", "Audio 1"), "transplant": ("--channel", "Audio 1")}
READ, COPIED = "READ", "COPIED"
# the folder the command is run from -> the second project, the one copied and --out, as typed there
TYPED = {"out": ("Song.logicx", "../Song.logicx", "."), "": ("out/Song.logicx", "Song.logicx", "out"),
         "elsewhere": ("../out/Song.logicx", "../Song.logicx", "../out"), "out/": (".", "../Song.logicx", ".")}
ARGV = {"levels": (READ, "--to", COPIED), "transplant": (READ, COPIED), "apply-template": (READ, COPIED)}


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@_goldens.needs(KEY)
class OverAProjectTest(Copies):
    def setUp(self):
        super().setUp()
        self.read = self.out / "Song.logicx"
        shutil.copytree(self.bundle, self.read)
        (self.read / "MY-NOTES.txt").write_text("mine")

    def writers(self) -> dict[str, tuple[str, ...]]:
        writing = {name for name, action in _cliwalk.arguments(cli.main) if action.dest == "out"}
        return {name: (ARGV.get(name) or (COPIED, SECOND[name][1], READ)) + MORE.get(name, ())
                for name in SECOND if name in writing and name != "migrate"}

    def test_it_is_refused_and_both_are_left(self):
        before = files(self.root)
        self.assertEqual(len(self.writers()), 9)
        for command, argv in self.writers().items():
            names = {READ: self.read, COPIED: self.bundle}
            with self.subTest(command):
                code, out, err = apart(command, *(names.get(a, a) for a in argv), "--out", self.out)
                self.assertEqual(code, 1, out + err)
                self.assertIn(f"refusing: the copy would go over {self.read}, which this run reads", out + err)
                self.assertEqual(files(self.root), before)

    def test_it_is_refused_by_a_path_typed_from_where_it_is_run(self):
        (self.root / "elsewhere").mkdir()
        before = files(self.root)
        for command, argv in self.writers().items():
            for folder, (read, copied, out_dir) in TYPED.items():
                with self.subTest(command, run_from=folder, second=read), contextlib.chdir(self.root / folder):
                    code, out, err = apart(command, *({READ: read, COPIED: copied}.get(a, a) for a in argv), "--out", out_dir)
                    self.assertEqual(code, 1, out + err)
                    self.assertIn("refusing: the copy would go over ", out + err)
                    self.assertEqual(files(self.root), before)

    def test_it_is_refused_before_a_killed_runs_folder_is_put_back(self):
        shutil.copytree(self.read, self.out / ".Song.logicx.previous")
        (self.out / ".Song.logicx.previous/MY-NOTES.txt").write_text("set aside")
        before = files(self.root)
        for command, argv in self.writers().items():
            with self.subTest(command):
                code, out, err = apart(command, *({READ: self.read, COPIED: self.bundle}.get(a, a) for a in argv), "--out", self.out)
                self.assertEqual(code, 1, out + err)
                self.assertIn(f"refusing: the copy would go over {self.read}, which this run reads", out + err)
                self.assertEqual(files(self.root), before)

    def test_one_beside_the_copy_is_no_refusal(self):
        shutil.move(self.read, self.out / "Other.logicx")
        before = files(self.out / "Other.logicx")
        code, out, err = apart("modes", self.bundle, "--from", self.out / "Other.logicx", "--out", self.out)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(files(self.out / "Other.logicx"), before)
        self.assertTrue((self.out / "Song.logicx/Alternatives/000/ProjectData").exists())

    def test_migrate_leaves_a_template_of_its_outputs_name(self):
        template = self.out / "CLAUDE migrated - Song.logicx"
        shutil.move(self.read, template)
        before = files(self.root)
        code, out, err = apart("migrate", self.bundle, "--template", template, "--out", self.out)
        self.assertEqual(code, 2, out + err)
        self.assertIn("already exists; migrate never overwrites an output", out + err)
        self.assertEqual(files(self.root), before)

    def test_migrate_leaves_a_song_folder_of_its_outputs_name(self):
        song = self.root / "in/Song"
        shutil.copytree(self.bundle, song / "Song.logicx")
        (song / "Audio Files").mkdir()
        (song / "Audio Files/take.wav").write_bytes(b"take")
        argv = ("migrate", song, "--template", self.bundle, "--out", self.out)
        code, out, err = apart(*argv)
        self.assertEqual(code, 0, out + err)
        made = self.out / "CLAUDE migrated - Song"
        (made / "MY-NOTES.txt").write_text("mixed since")
        before = files(self.root)
        code, out, err = apart(*argv)
        self.assertEqual(code, 2, out + err)
        self.assertIn(f"{made} already exists; migrate never overwrites an output", out + err)
        self.assertEqual(files(self.root), before)


if __name__ == "__main__":
    unittest.main()
