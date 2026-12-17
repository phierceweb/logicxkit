"""The sentences `docs/commands.md` and the CHANGELOG state for which project a path names and where its copy may go.
Each is held here word for word beside its rule, written from the sentence alone, and run through a command of every
kind that writes a copy. `test_copy_paths_generated` runs the same rules over every mix of layouts and spellings."""

import contextlib
import json
import re
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import _goldens
from _cli import wrapped
from _tree import changed, tree

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.mixer.chains import channel_references

ROOT = Path(__file__).resolve().parents[2]
REFERENCE, OTHER = "strip-reference-library-logic", "controlbar-pause-on"
SENTENCES = (
    ("docs/commands.md", "A path given as `.`, `..` or a link is followed: the copy is of what it leads to, with the "
                         "recordings beside it, not of the link."),
    ("docs/commands.md", "A run is refused when its copy would go over what it copies or inside it, or over another "
                         "project it reads, however the paths are typed."),
    ("CHANGELOG.md", "A song folder given as `.`, or a project by its file name from inside its folder, is copied beside "
                     "what `--out` holds; the run used to delete all of that and fail."),
    ("CHANGELOG.md", "An edit of a project given through a symbolic link no longer lands in the original."),
    ("CHANGELOG.md", "An `--out` where the copy would go over the project is refused in other capitals too; the copy used "
                     "to replace the project."),
    ("CHANGELOG.md", "A write whose copy would go over another project it reads is refused; that project used to be "
                     "deleted."))
WRITERS = {"width": ("{0}", "--stereo", "Audio 1"), "retrack --map": ("{0}", "--map", "{tmp}/map.json"),
           "chains": ("{0}", "--config", "{tmp}/chains.json"), "controlbar": ("{0}", "--hide", "Mixer"),
           "migrate": ("{0}", "--template", "{0}")}
READING = {"controlbar": ("{0}", "--from", "{1}"), "modes": ("{0}", "--from", "{1}"), "levels": ("{1}", "--to", "{0}"),
           "apply-template": ("{1}", "{0}")}
# the way a project is named -> the folder the command is run from, the path as typed there
NAMED = {"dot": ("in/Song", "."), "dot dot": ("in/Song/Bounces", ".."), "its file name": ("in/Song", "Song.logicx"),
         "a link to it": ("", "links/Today.logicx"), "a link to its folder": ("", "links/Today"),
         "a link to a link": ("links", "Newest.logicx"), "a folder holding a link": ("links", "Holder")}


@_goldens.needs(REFERENCE, OTHER)
class PathsTest(unittest.TestCase):
    @contextlib.contextmanager
    def given(self, recordings: bool):
        """A folder of one's own: the song under in/, links to it under links/, and an `--out` in use."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            song, links = root / "in/Song", root / "links"
            shutil.copytree(_goldens.path(REFERENCE), song / "Song.logicx")
            (song / "Bounces").mkdir()
            if recordings:
                (song / "Audio Files").mkdir()
                (song / "Audio Files/take.wav").write_bytes(b"RIFF")
            (links / "Holder").mkdir(parents=True)
            for link in (links / "Today.logicx", links / "Holder/Today.logicx"):
                link.symlink_to(song / "Song.logicx")
            (links / "Newest.logicx").symlink_to(links / "Today.logicx")
            (links / "Today").symlink_to(song)
            (root / "out").mkdir()
            (root / "out/thesis.txt").write_text("thesis")
            (strip,) = channel_references(first_project_data(song)).values()
            (root / "chains.json").write_text(json.dumps({"chains": {strip: {"eq": {"hpf": {"freq": 80}}}}}))
            (root / "map.json").write_text(json.dumps({"mapping": {strip: "Kick.cst"}, "category": "Drums"}))
            with mock.patch.dict("os.environ", LOGICXKIT_STRIP_ROOT=str(root / "strips")):
                (root / "strips/Drums").mkdir(parents=True)
                (root / "strips/Drums/Kick.cst").write_bytes(b"")
                yield root, song

    def ran(self, root: Path, folder: str, command: str, argv: tuple[str, ...], *projects, out) -> tuple[int, str]:
        with contextlib.chdir(root / folder):
            return wrapped(command.split(" --")[0], *(a.format(*projects, tmp=root) for a in argv), "--out", out)

    def test_the_project_the_path_leads_to_is_copied_under_its_name(self):
        """No sentence says whether `migrate`, which names its copy itself, takes a link's name or the project's."""
        for command, argv in WRITERS.items():
            for recordings in (True, False):
                for way, (folder, typed) in NAMED.items():
                    with self.subTest(command, named=way, recordings=recordings), self.given(recordings) as (root, song):
                        before = tree(root / "in")
                        code, text = self.ran(root, folder, command, argv, typed, out=root / "out")
                        self.assertEqual(code, 0, text)
                        self.assertEqual(changed(before, tree(root / "in")), [])
                        self.assertEqual((root / "out/thesis.txt").read_text(), "thesis")
                        (made,) = (p for p in (root / "out").iterdir() if p.name != "thesis.txt")
                        if command == "migrate":
                            names = ("Song", "Today", "Newest") if "link" in way else ("Song",)
                            self.assertIn(made.name.removesuffix(".logicx"), [f"CLAUDE migrated - {name}" for name in names])
                        else:
                            self.assertIn(made.name, ("Song",) if recordings else ("Song", "Song.logicx"))
                        self.assertEqual((made / "Audio Files/take.wav").exists(), recordings)
                        bundle = made if made.suffix == ".logicx" else next(made.glob("*.logicx"))
                        self.assertFalse(any(p.is_symlink() for p in (made, bundle, *made.rglob("*"))))
                        if command != "migrate":
                            held = {str(p.relative_to(bundle)): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
                            whole = {n: v[1] for n, v in tree(song / "Song.logicx").items() if v and "Autosave" not in n}
                            self.assertEqual(held.keys(), whole.keys())
                            self.assertTrue(changed(whole, held), "the copy is not edited")

    def test_a_copy_over_the_project_or_inside_it_is_refused_and_nothing_changes(self):
        for command, argv in WRITERS.items():
            for recordings in (True, False):
                copied = "in/Song" if recordings else "in/Song/Song.logicx"
                beside = str(Path(copied).parent)
                for folder, out in (("", beside), ("", beside.upper()), (copied, ".."), ("links", "own"), ("", f"{copied}/new")):
                    with self.subTest(command, out=out, recordings=recordings), self.given(recordings) as (root, song):
                        (root / "links/own").symlink_to(root / beside)
                        if not (root / out).exists() and out == beside.upper():
                            continue                                   # a disk that tells capitals apart
                        if command == "migrate" and not out.endswith("new"):
                            continue                                   # its copy has another name: it goes over nothing
                        before = tree(root)
                        code, text = self.ran(root, folder, command, argv, song / "Song.logicx", out=out)
                        self.assertEqual(code, 1, text)
                        self.assertIn("refusing: ", text)
                        self.assertEqual(changed(before, tree(root)), [])

    def test_a_copy_over_another_project_it_reads_is_refused_and_nothing_changes(self):
        for command, argv in READING.items():
            for folder, read, out in (("", "out/Song.logicx", "out"), ("out", "Song.logicx", "."), ("", "OUT/SONG.logicx", "out"),
                                      ("links", "Other.logicx", "../out")):
                with self.subTest(command, read=read), self.given(False) as (root, song):
                    shutil.copytree(_goldens.path(OTHER), root / "out/Song.logicx")
                    (root / "links/Other.logicx").symlink_to(root / "out/Song.logicx")
                    if not (root / folder / read).exists():
                        continue                                       # a disk that tells capitals apart
                    before = tree(root)
                    code, text = self.ran(root, folder, command, argv, song / "Song.logicx", read, out=out)
                    self.assertEqual(code, 1, text)
                    self.assertIn("refusing: the copy would go over ", text)
                    self.assertEqual(changed(before, tree(root)), [])

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:50]):
                self.assertIn(sentence, re.sub(r"\s+", " ", (ROOT / name).read_text()))


if __name__ == "__main__":
    unittest.main()
