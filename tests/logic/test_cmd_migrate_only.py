"""`migrate --track` and `--stack` on the public corpus: each run is held against the `apply-template` run kept to the
same rows (every op line, every file written), the checklist names no other row, a name the song has no row for is
refused before a copy is made, and a run that changes nothing writes none."""

import argparse
import contextlib
import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import count, data, run, source
from _tree import changed, tree

from logicxkit.logic._edit import object_by_name
from logicxkit.logic._migrate_cmd import _nothing_changed
from logicxkit.logic.orchestrators import migrate
from logicxkit.logic.orchestrators.ops import KINDS, Op
from logicxkit.logic.services.arrange.stack_moves import move_out_of_stack
from logicxkit.logic.services.arrange.stacks import read_stacks

TEMPLATE = "patch-built-loaded-logic"                   # two chains of eight, two instrument tracks
SONG = "stack-folder-around-summing-after-logic"        # Sub 2 > Sum 1 > Audio 1, Audio 2, Audio 3
FLAT = "tracks-three-audio-logic"
FOLDER = "stack-ours"                                   # Drums > Audio 1, Audio 2; Audio 3
KEPT = "Alternatives/000/ProjectData"
NOTHING, WOULD_NOT = "  nothing changed on the named track(s)", "  nothing would change on the named track(s)"
TRACKS, STACK = ("--track", "Audio 1", "--track", "Audio 2 (Audio 2)"), ("--stack", "Sum 1")
LEFT = ("--track", "Audio 1", "--track", "Sum 1")       # the template has no row for Sum 1


def op_lines(text: str) -> list[str]:
    """What a run prints about rows, before the checklist repeats any of it."""
    return [ln for ln in text.split("\noutput  :")[0].splitlines() if re.match(rf"  (only|{'|'.join(KINDS)}) ", ln)]


def contents(bundle: Path) -> dict[str, bytes | None]:
    return {name: held and held[1] for name, held in tree(bundle).items()}


@_goldens.needs(TEMPLATE, SONG, FLAT, FOLDER)
class MigrateOnlyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.out = Path(tmp.name), Path(tmp.name) / "out"

    def migrate(self, *rest, song: Path | str = SONG, out: bool = True) -> tuple[int, str]:
        return run("migrate", source(song), "--template", source(TEMPLATE), *rest, *(("--out", self.out) if out else ()))

    def made(self) -> Path:
        return self.out / f"CLAUDE migrated - {source(SONG).name}"

    def test_it_is_the_apply_template_run_of_the_same_rows(self):
        for n, narrowed in enumerate((TRACKS, STACK, (*TRACKS[:2], *STACK), ("--stack", "Sub 2"), LEFT)):
            with self.subTest(narrowed):
                code, text = self.migrate(*narrowed)
                self.assertEqual(code, 0, text)
                beside = self.tmp / f"apply{n}"
                applied = run("apply-template", source(TEMPLATE), source(SONG), *narrowed, "--out", beside)
                self.assertEqual(applied[0], 0, applied[1])
                self.assertEqual(op_lines(text), op_lines(applied[1]))
                self.assertTrue(any("[done]" in ln for ln in op_lines(text)), text)
                self.assertEqual(contents(self.made()), contents(beside / source(SONG).name))
                self.assertEqual(changed(contents(source(SONG)), contents(self.made())), [KEPT])
                shutil.rmtree(self.out)

    def test_a_track_the_template_keeps_in_a_stack_the_song_lacks_stays_in_its_own(self):
        said = "  member  Audio 1 (Audio 1)            move from Sum 1 to Drums  (the stack does not exist yet) [refused]"
        for command in (("migrate", source(SONG), "--template", source(FOLDER)), ("apply-template", source(FOLDER), source(SONG))):
            for rest in (("--out", self.out), ("--plan",)):
                with self.subTest(command[0], plan=len(rest) == 1):
                    code, text = run(*command, "--track", "Audio 1", *rest)
                    self.assertEqual((code, [ln for ln in op_lines(text) if ln.startswith("  member")]), (0, [said]), text)
            made = next(self.out.glob("*.logicx"))
            self.assertEqual([(s.name, [name for _key, name in s.members]) for s in read_stacks(data(made), count(SONG))],
                             [("Sub 2", ["Sum 1"]), ("Sum 1", ["Audio 1", "Audio 2", "Audio 3"])])
            shutil.rmtree(self.out)

    def test_a_plan_prints_the_same_ops_and_writes_nothing(self):
        planned = self.migrate(*STACK, "--plan", out=False)
        self.assertEqual(planned[0], 0, planned[1])
        self.assertEqual(op_lines(planned[1]), op_lines(self.migrate(*STACK)[1]))

    def test_the_checklist_names_only_the_named_rows(self):
        for narrowed, left in ((TRACKS, None), (LEFT, "Sum 1 (Aux 1)"), ((), "Sub 2 (Sub 2), Sum 1 (Aux 1)")):
            with self.subTest(narrowed):
                code, text = self.migrate(*narrowed)
                self.assertEqual(code, 0, text)
                checklist = text.split("\nchecklist\n")[1].splitlines()
                self.assertEqual([ln for ln in checklist if "session-only, left" in ln],
                                 [f"  session-only, left as they are: {left}"] if left else [])
                shutil.rmtree(self.out)

    def test_a_name_the_song_has_no_row_for_is_refused_before_a_copy(self):
        for flag, said in (("--track", "no track named 'Nobody'"), ("--stack", "no stack named 'Nobody' (have: Sub 2, Sum 1)")):
            for rest, out in (((), True), (("--plan",), False)):
                with self.subTest(flag, plan=bool(rest)):
                    code, text = self.migrate(*TRACKS, flag, "Nobody", *rest, out=out)
                    self.assertEqual((code, said in text, "into : " in text), (2, True, False), text)
                    self.assertFalse(self.out.exists())

    def test_a_run_that_only_refuses_says_nothing_changed(self):
        """The template keeps the track in a stack the song lacks: it differs, and this run does not follow it."""
        refused = "  member  Audio 1 (Audio 1)            move into stack Drums  (the stack does not exist yet) [refused]"
        for rest, said in ((("--out", self.out), f"{NOTHING}; no copy written"), (("--plan",), WOULD_NOT)):
            code, text = run("migrate", source(FLAT), "--template", source(FOLDER), "--track", "Audio 1", *rest)
            self.assertEqual((code, op_lines(text)[-1], said in text.splitlines(), "to change" in text), (0, refused, True, False), text)
            self.assertFalse(self.out.exists(), text)

    def test_nothing_changed_is_said_and_no_copy_is_written(self):
        for narrowed in (("--track", "Stereo Out"), ("--track", "Sum 1"), (*STACK, "--skip", ",".join(KINDS))):
            with self.subTest(narrowed):
                code, text = self.migrate(*narrowed)
                self.assertEqual((code, f"{NOTHING}; no copy written" in text.splitlines()), (0, True), text)
                self.assertFalse(self.out.exists(), text)
                self.assertNotIn("output  :", text)
                self.assertEqual("session-only, left as they are: Sum 1 (Aux 1)" in text, "Sum 1" in narrowed and "--track" in narrowed, text)
                code, text = self.migrate(*narrowed, "--plan", out=False)
                self.assertEqual((code, WOULD_NOT in text.splitlines(), text.splitlines()[-1]),
                                 (0, True, "Planned only: nothing was written."), text)

    def test_a_step_that_failed_is_not_nothing(self):
        args = argparse.Namespace(track=["Audio 1"], stack=None, plan=False)
        for status, nothing in (("done", False), ("failed", False), ("refused", True), ("skipped", True)):
            one, other = (migrate.Outcome(alt, [Op("levels", "Audio 1", "", status=s)], []) for alt, s in (("000", status), ("001", "refused")))
            for outcomes in ([one], [one, other], [other, one]):
                with self.subTest(status, alternatives=[o.alternative for o in outcomes]), contextlib.redirect_stdout(io.StringIO()):
                    self.assertIs(_nothing_changed(args, outcomes), nothing)

    def test_a_stack_with_no_tracks_has_nothing_to_change(self):
        """A folder stack whose tracks were all dragged out is still one; `apply-template` then writes the song as it was."""
        song = self.tmp / "in" / source(FOLDER).name
        shutil.copytree(source(FOLDER), song)
        raw, rows = data(FOLDER), count(FOLDER)
        for name in ("Audio 1", "Audio 2"):
            raw = move_out_of_stack(raw, object_by_name(raw, name, rows), track_count=rows)
        self.assertEqual([(s.name, s.members) for s in read_stacks(raw, rows)], [("Drums", [])])
        (song / KEPT).write_bytes(raw)
        code, text = self.migrate("--stack", "Drums", song=song)
        self.assertEqual((code, f"{NOTHING}; no copy written" in text.splitlines()), (0, True), text)
        code, text = run("apply-template", source(TEMPLATE), song, "--stack", "Drums", "--out", self.out)
        self.assertEqual(code, 0, text)
        self.assertEqual(changed(contents(song), contents(self.out / song.name)), [], text)

    def test_an_alternative_without_the_name_refuses_the_run_and_leaves_nothing(self):
        song = self.tmp / "in" / source(SONG).name
        shutil.copytree(source(SONG), song)
        shutil.copytree(source(FLAT) / "Alternatives/000", song / "Alternatives/001")
        code, text = self.migrate(*STACK, song=song)
        self.assertEqual((code, "no stack named 'Sum 1'" in text), (1, True), text)
        self.assertFalse(self.out.exists(), text)


if __name__ == "__main__":
    unittest.main()
