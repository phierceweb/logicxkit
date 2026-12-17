"""The sentences `docs/commands.md`, `README.md` and the CHANGELOG state for what a refused, stopped or killed write
leaves under `--out`. Each is held here word for word beside its rule, written from the sentence alone: after a run
that is refused, or stopped by an error or Ctrl-C while it makes or edits its copy, the tree under `--out` equals the
tree before it; after one that is killed, the next that makes its copy there and is refused leaves that tree too. The
rules are run over every way a copy is edited, a bundle alone and one in a song folder with its recordings beside it,
nothing, an earlier output or an unrelated folder at the destination, and every way the run ends; a run that ends
well must leave the new copy and nothing else."""

import contextlib
import io
import itertools
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pw_foundation.exceptions import PreconditionError

import _goldens
from _cli import wrapped
from _tree import changed, tree
from test_out_folder_generated import Killed, Operations
from logicxkit.logic._edit import CommandError, copying, edit_copy, edit_display, first_project_data, object_by_name
from logicxkit.logic.services.arrange import project_copy
from logicxkit.logic.services.arrange.environment import set_colour
from logicxkit.logic.services.mixer.chains import channel_references

ROOT = Path(__file__).resolve().parents[2]
KEY, REFERENCE = "blank-base", "strip-reference-library-logic"
REFUSED = ("A run that is refused, or stopped by an error or Ctrl-C while it makes or edits its copy, removes that copy "
           "and leaves a folder of the project's name that was already under `--out` as it was.")
SENTENCES = (("docs/commands.md", REFUSED), ("README.md", REFUSED),
             ("docs/commands.md", "A run that is killed can leave an unfinished copy there and the folder that was there "
                                  "hidden beside it, as `.<name>.previous`."),
             ("CHANGELOG.md", "A write that is refused, or stopped by an error or Ctrl-C while it makes or edits its "
                              "copy, no longer removes a folder of the project's name that was already under `--out`. A "
                              "killed one can leave that folder hidden beside its unfinished copy."),
             ("CHANGELOG.md", "`retrack --map` no longer leaves a hidden partial copy when it fails."))
LAYOUTS = ("bundle", "song folder")
EARLIER = ("nothing", "an earlier output", "an unrelated folder")
COPYING = {"a full disk": OSError, "Ctrl-C while it copies": KeyboardInterrupt}
REFUSALS = {"edit_copy": ("first", "second", "gate", "error", "Ctrl-C", *COPYING),
            "edit_display": ("first", "second", "error", "Ctrl-C", *COPYING), "chains": ("first", "error", "Ctrl-C", *COPYING)}
RAISED = {"first": CommandError, "second": CommandError, "gate": CommandError, "error": OSError,
          "Ctrl-C": KeyboardInterrupt, **COPYING}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def stop(ending: str, alternative: str) -> None:
    """Raise what ``ending`` says the edit of ``alternative`` raises."""
    if ending == "first" or (ending == "second" and alternative == "001"):
        raise CommandError("no track of that name")
    if ending in ("error", "Ctrl-C") and alternative == "001":
        raise RAISED[ending]


def half_copied(ending: str):
    """The clone stopped once a part of it is there."""
    def clone(_src, dest):
        (dest / "Alternatives/000").mkdir(parents=True)
        raise COPYING[ending]
    return mock.patch.object(project_copy, "_clone_tree", clone)


def by_edit_copy(project: Path, out: Path, ending: str) -> None:
    def step(data, count, data_file):
        stop(ending, data_file.parent.name)
        if ending == "gate":
            return data[:-64]
        return set_colour(data, object_by_name(data, "Audio 1", count), 5)
    edit_copy(project, out, step)


def by_edit_display(project: Path, out: Path, ending: str) -> None:
    def step(alternative):
        stop(ending, alternative.name)
        (alternative / "DisplayState.plist").write_bytes(b"edited")
    edit_display(project, out, step)


def by_chains(project: Path, out: Path, ending: str) -> None:
    """The block `chains` and `retrack --map` run: it writes each alternative itself and raises from between them."""
    with copying(project, out) as copied:
        for data_file in sorted(copied["dest"].glob("Alternatives/*/ProjectData")):
            data_file.write_bytes(b"edited")
            if ending == "first":
                raise PreconditionError("the patched project read back wrong")
            stop(ending, data_file.parent.name)


WAYS = {"edit_copy": by_edit_copy, "edit_display": by_edit_display, "chains": by_chains}
CASES = [(way, layout, earlier, ending) for way, endings in REFUSALS.items()
         for layout, earlier, ending in itertools.product(LAYOUTS, EARLIER, endings)]


@_goldens.needs(KEY)
class RefusedWriteTest(unittest.TestCase):
    @contextlib.contextmanager
    def given(self, layout: str, earlier: str):
        """The project to name, a place for `--out` holding ``earlier``, and the name a copy takes there."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "in" / "Song"
            bundle = folder / "Song.logicx"
            shutil.copytree(_goldens.path(KEY), bundle)
            shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives/001")
            if layout == "song folder":
                (folder / "Audio Files").mkdir()
                (folder / "Audio Files/take.wav").write_bytes(b"RIFF")
            name, out = "Song" if layout == "song folder" else "Song.logicx", root / "out"
            out.mkdir()
            if earlier == "an earlier output":
                self.ran("edit_copy", bundle, out, "well")
            elif earlier == "an unrelated folder":
                (out / name).mkdir()
                (out / name / "MY-NOTES.txt").write_text("keep")
            yield bundle, out, name

    def ran(self, way: str, project: Path, out: Path, ending: str) -> str:
        text = io.StringIO()
        with contextlib.redirect_stdout(text), half_copied(ending) if ending in COPYING else contextlib.nullcontext():
            WAYS[way](project, out, ending)
        return text.getvalue()

    def test_a_refused_run_leaves_the_tree_under_out_as_it_was(self):
        for way, layout, earlier, ending in CASES:
            with self.subTest(way, project=layout, at=earlier, ends=ending), self.given(layout, earlier) as (project, out, _name):
                before = tree(out)
                error = PreconditionError if (way, ending) == ("chains", "first") else RAISED[ending]
                with self.assertRaises(error):
                    self.ran(way, project, out, ending)
                self.assertEqual(changed(before, tree(out)), [])

    def test_the_cases_hold_the_sentence(self):
        """It speaks of a folder already there: without those cases the test above would hold nothing."""
        there = [c for c in CASES if c[2] != "nothing"]
        self.assertEqual((len(CASES), len(there)), (108, 72), "the sentence has no case for a folder already under --out")

    def test_after_a_killed_run_the_next_one_puts_the_folder_back(self):
        """Killed at each of its file operations, over a folder that was there; the next run is refused."""
        hidden = 0
        for way, layout, earlier in itertools.product(WAYS, LAYOUTS, EARLIER[1:]):
            for kill in itertools.count():
                with self.subTest(way, project=layout, at=earlier, kill=kill), self.given(layout, earlier) as (project, out, name):
                    before, operations = tree(out), Operations(kill, Killed)
                    a, b, c = operations.patched()
                    try:
                        with a, b, c:
                            self.ran(way, project, out, "well")
                    except Killed:
                        pass
                    aside = out / f".{name}.previous"
                    if aside.exists():
                        hidden += 1
                        was = {n.removeprefix(f"{name}/"): v for n, v in before.items() if n != name}
                        self.assertEqual(changed(was, tree(aside)), [])
                        with self.assertRaises(KeyboardInterrupt):
                            self.ran(way, project, out, "Ctrl-C")
                        self.assertEqual(changed(before, tree(out)), [])
                if operations.count <= kill:
                    break
        self.assertGreater(hidden, 20, "the sentence has no case for a folder left hidden")

    @_goldens.needs(REFERENCE)
    def test_a_retrack_map_that_fails_leaves_nothing_hidden(self):
        """A strip name longer than the field holds fails once the copy is made."""
        for layout in LAYOUTS:
            with self.subTest(layout), self.given(layout, "nothing") as (project, out, _name):
                shutil.copytree(_goldens.path(REFERENCE), project, dirs_exist_ok=True)
                (strip,) = channel_references(first_project_data(project)).values()
                long = "x" * 60 + ".cst"
                (out.parent / "Drums").mkdir()
                (out.parent / "Drums" / long).write_bytes(b"")
                (out.parent / "map.json").write_text(json.dumps({"mapping": {strip: long}, "category": "Drums"}))
                with mock.patch.dict(os.environ, LOGICXKIT_STRIP_ROOT=str(out.parent)):
                    code, text = wrapped("retrack", project, "--map", out.parent / "map.json", "--out", out)
                self.assertEqual((code, tree(out)), (1, {}), text)
                self.assertIn("discarded: ", text)

    def test_a_run_that_ends_well_leaves_the_new_copy_and_nothing_else(self):
        for way, layout, earlier in itertools.product(WAYS, LAYOUTS, EARLIER):
            with self.subTest(way, project=layout, at=earlier), self.given(layout, earlier) as (project, out, name):
                self.ran(way, project, out, "well")
                self.assertEqual([p.name for p in out.iterdir()], [name])
                source = project.parent if layout == "song folder" else project
                self.assertEqual(sorted(tree(out / name)), sorted(tree(source)))
                edited = "DisplayState.plist" if way == "edit_display" else "ProjectData"
                for alternative in ("000", "001"):
                    inside = f"{'Song.logicx/' if layout == 'song folder' else ''}Alternatives/{alternative}/{edited}"
                    self.assertNotEqual((out / name / inside).read_bytes(), (source / inside).read_bytes())

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(name):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


if __name__ == "__main__":
    unittest.main()
