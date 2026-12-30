"""The rule `docs/commands.md` and the CHANGELOG state for `--plan` on the writers that have it. Each
sentence is held here word for word beside the rule it states, written from the sentence alone, and the rule is run
against every one of the commands on copies of public corpus bundles: once with `--plan`, bare and beside `--out`,
and once as the write. A line "about a change" is an indented line of the output; the lines that name the copy
and the closing lines are not indented. Every file under the inputs is read before and after, bytes and the time
it was last written."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import owner, run
from _records import chan, proj, rec

from logicxkit.logic.services.mixer.transplant import copy_reference

INSERTS = "inserts-native-logic"            # Audio 1: Channel EQ -> Compressor; Audio 2 and 3 empty
LANES = "auto-lanes"                        # Audio 2: Compressor -> Noise Gate -> Pro-C 2, four lanes on insert 3
LEVELS = "levels-resave-logic"              # Audio 1 alone, no sends
FLAT = "stack-folder-flattened-logic"
THREE = "tracks-three-audio-logic"          # Audio 1, Audio 2, Audio 3
COMP = "takes-a04-comp-13-0-1-logic"
UNPLAYED = "files-a02-unplayed-13-0-1-logic"
TEMPLATE, SESSION = "controlbar-pause-on", "controlbar-base"
PLANNED = "Planned only: nothing was written."
SENTENCES = [("docs/commands.md",
              "With `--plan`, `retrack`, `add-plugin`, `remove-plugin`, `replace-plugin`, `transplant`, `bypass`, "
              "`clear-slots`, `route`, `send`, `reorder`, `colour`, `rename`, `hide`, `add-track`, `stack-create`, "
              "`takes --flatten`, `takes --unpack`, `takes --play`, `files --clean` and `migrate` run the same edit in memory over every alternative the write would edit and write nothing; "
              "`--out` is not needed with it."),
             ("docs/commands.md",
              "Each line the write prints about a change is printed, a refusal of the change is made in the same "
              "words, and a plan that was not refused ends `Planned only: nothing was written.`"),
             ("docs/commands.md",
              "`strip-save --plan` builds the strip in memory and says what it would write and how large."),
             ("docs/commands.md", "`migrate --plan` takes neither `--save-map` nor `--verify`."),
             ("CHANGELOG.md",
              "`--plan` on `retrack`, `add-plugin`, `remove-plugin`, `replace-plugin`, `transplant`, `bypass`, "
              "`clear-slots`, `route`, `send`, `strip-save`, `reorder`, `colour`, `rename`, `hide`, `add-track`, "
              "`stack-create` and `migrate`: the edit is run in memory and reported, and nothing is written; `--out` "
              "is not needed with it.")]
ROOT = Path(__file__).resolve().parents[2]
# command -> (the bundles it reads, its arguments with {0} and {1} for them)
CASES = {
    "add-plugin": ((INSERTS,), ("{0}", "--plugin", "Compressor", "--channel", "Audio 2")),
    "remove-plugin": ((INSERTS,), ("{0}", "--at", "1", "--channel", "Audio 1")),
    "replace-plugin": ((LANES,), ("{0}", "--at", "3", "--plugin", "Compressor", "--channel", "Audio 2", "--translate")),
    "transplant": ((INSERTS,), ("{0}", "{0}", "--channel", "Audio 2=Audio 1")),
    "bypass": ((INSERTS,), ("{0}", "--channel", "Audio 1")),
    "clear-slots": ((INSERTS,), ("{0}", "--channel", "Audio 1")),
    "route": ((FLAT,), ("{0}", "--output", "Audio 2=Bus 1")),
    "send": ((LEVELS,), ("{0}", "--add", "Audio 1=Bus 1", "--level", "-6")),
    "reorder": ((THREE,), ("{0}", "--move", "Audio 3:before:Audio 1")),
    "colour": ((THREE,), ("{0}", "--track", "Audio 1=5")),
    "rename": ((THREE,), ("{0}", "--track", "Audio 2=Snare")),
    "hide": ((THREE,), ("{0}", "--track", "Audio 3")),
    "add-track": ((THREE,), ("{0}", "--name", "Room", "--after", "Audio 1")),
    "stack-create": ((THREE,), ("{0}", "--name", "Drums", "--track", "Audio 1", "--track", "Audio 2", "--summing")),
    "takes": ((COMP,), ("{0}", "--flatten")),
    "takes --unpack": ((COMP,), ("{0}", "--unpack")),
    "takes --play": ((COMP,), ("{0}", "--play", "Audio 1=1")),
    "migrate": ((SESSION, TEMPLATE), ("{0}", "--template", "{1}")),
}
WITH_A_COUNT = {"add-plugin": "Would add 1 slot(s).", "remove-plugin": "Would remove 1 slot(s).",
                "replace-plugin": "Would replace 1 slot(s).", "transplant": "Would transplant 2 slot(s)."}
COMMANDS = sorted([*CASES, "retrack", "strip-save", "files"])


def flat(text: str) -> str:
    return " ".join(text.split())


def tree(root: Path) -> dict[str, tuple[int, bytes]]:
    """Every file under ``root`` with the time it was last written and its bytes."""
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def said(text: str) -> list[str]:
    """The lines a step prints: the indented ones, up to where a write describes the bundle it made."""
    return [line for line in text.split("\noutput  :")[0].splitlines() if line.startswith(" ")]


@_goldens.needs(INSERTS, LANES, LEVELS, FLAT, THREE, COMP, UNPLAYED, TEMPLATE, SESSION)
class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.inputs, self.out = self.root / "in", self.root / "out"

    def copies(self, keys) -> list[Path]:
        made = []
        for key in keys:
            src = _goldens.path(key)
            dest = self.inputs / key / src.name
            if not dest.exists():
                shutil.copytree(src, dest)
            made.append(dest)
        return made

    def held(self, command: str, argv: list, out: Path | None = None, flag: str = "--out") -> str:
        """Run ``command`` with `--plan`, bare and beside ``--out``: exit 0, the inputs as they were, nothing made
        at ``out``, the closing line; then the write, whose lines the plan's are."""
        before = tree(self.inputs)
        out = out or self.out / command
        command = command.split(" --")[0]
        code, text = run(command, *argv, "--plan")
        self.assertEqual(code, 0, text)
        beside = run(command, *argv, "--plan", flag, out)
        self.assertEqual(beside, (code, text))
        self.assertEqual(tree(self.inputs), before)
        self.assertFalse(out.exists() or self.out.exists(), text)
        self.assertEqual(text.splitlines()[-1], PLANNED, text)
        wrote = run(command, *argv, flag, out)
        self.assertEqual(wrote[0], 0, wrote[1])
        self.assertTrue(out.exists(), wrote[1])
        self.assertEqual(said(text), said(wrote[1]))
        self.assertTrue(said(text), text)
        self.assertEqual(tree(self.inputs), before)
        return text

    def test_each_plan_prints_the_writes_lines_and_writes_nothing(self):
        for command, (keys, rest) in CASES.items():
            with self.subTest(command):
                bundles = self.copies(keys)
                text = self.held(command, [a.format(*bundles) for a in rest])
                if command in WITH_A_COUNT:
                    self.assertEqual(text.splitlines()[-2], WITH_A_COUNT[command], text)
                shutil.rmtree(self.out)

    def test_a_clean_copy(self):
        """The corpus keeps no audio, so the unplayed file is put on disk."""
        bundle = self.copies([UNPLAYED])[0]
        audio = bundle / "Media/Audio Files/unplayed.wav"
        audio.parent.mkdir(parents=True)
        audio.write_bytes(b"RIFF")
        self.assertIn("  left out        4 B   'unplayed.wav'", self.held("files", [bundle, "--clean"]))

    def test_the_track_count_a_plan_names_is_the_one_the_write_stores(self):
        for command in ("add-track", "stack-create", "migrate"):
            keys, rest = CASES[command]
            bundles = self.copies(keys)
            code, text = run(command, *[a.format(*bundles) for a in rest], "--plan")
            with self.subTest(command):
                self.assertEqual(code, 0, text)
                self.assertEqual("NumberOfTracks -> " in text, command != "migrate", text)     # these two projects pair whole

    def retrackable(self) -> tuple[Path, dict]:
        """Audio 1 is given a strip reference, and a library holding its target."""
        bundle = self.copies([INSERTS])[0]
        project_data = bundle / "Alternatives/000/ProjectData"
        before = project_data.read_bytes()
        donor = proj(chan(0, "Audio 1"), rec(b"UCuA", 0, 13, bytes(16) + b"Old Strip.cst".ljust(176, b"\0"), 5))
        project_data.write_bytes(copy_reference(donor, before, src_owner=0, dst_owner=owner(before, "Audio 1")))
        library = self.root / "library" / "Drums"
        library.mkdir(parents=True)
        (library / "Kick In.cst").write_bytes(b"")
        return bundle, {"LOGICXKIT_STRIP_ROOT": str(library.parent)}

    def test_retrack_by_channel_and_by_map(self):
        bundle, env = self.retrackable()
        spec = self.root / "map.json"
        spec.write_text(json.dumps({"mapping": {"Old Strip.cst": "Kick In.cst"}, "category": "Drums"}))
        with mock.patch.dict(os.environ, env):
            for name, rest in (("channel", ("--channel", "Audio 1=Kick In.cst")), ("map", ("--map", spec))):
                with self.subTest(name):
                    text = self.held("retrack", [bundle, *rest], out=self.out / name)
                    self.assertIn("Old Strip.cst", text)
                    self.assertIn("Kick In.cst", text)
                    shutil.rmtree(self.out)

    def test_strip_save(self):
        bundle = self.copies([INSERTS])[0]
        cst = self.out / "Audio 1.cst"
        before = tree(self.inputs)
        code, text = run("strip-save", bundle, "--channel", "Audio 1", "--plan")
        self.assertEqual(code, 0, text)
        self.assertEqual(run("strip-save", bundle, "--channel", "Audio 1", "--plan", "-o", cst), (0, text.replace("a .cst", str(cst))))
        self.assertFalse(self.out.exists())
        self.assertEqual(text.splitlines()[-1], PLANNED)
        code, wrote = run("strip-save", bundle, "--channel", "Audio 1", "-o", cst)
        self.assertEqual(code, 0, wrote)
        self.assertIn(f"{cst.stat().st_size} B", text)
        self.assertEqual(tree(self.inputs), before)
        code, text = run("strip-save", bundle, "--channel", "Audio 1", "--plan", "-o", cst)        # it exists now
        self.assertEqual((code, "--overwrite" in text, PLANNED in text), (1, True, False), text)

    def test_a_plan_refuses_a_change_the_write_refuses_in_the_same_words(self):
        bundle = self.copies([INSERTS])[0]
        for command, rest in (("bypass", ("--channel", "Audio 9")), ("remove-plugin", ("--at", "5", "--channel", "Audio 1")),
                              ("add-plugin", ("--plugin", "No Such Plug-in", "--channel", "Audio 1")),
                              ("rename", ("--track", "Audio 9=Kick")), ("strip-save", ("--channel", "Audio 9"))):
            planned = run(command, bundle, *rest, "--plan", "--out", self.out / "refused.cst")
            made = self.out.exists()
            wrote = run(command, bundle, *rest, "--out", self.out / "refused.cst")
            shutil.rmtree(self.out, ignore_errors=True)
            with self.subTest(command):
                self.assertEqual(planned[0], 1, planned[1])
                self.assertNotIn(PLANNED, planned[1])
                self.assertEqual((planned[0], said(planned[1])), (wrote[0], said(wrote[1])))
                self.assertFalse(made)

    def test_a_plan_runs_over_every_alternative_the_write_edits(self):
        bundle = self.copies([THREE])[0]
        shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives/001")
        text = self.held("rename", [bundle, "--track", "Audio 2=Snare"])
        self.assertEqual(said(text), ["  000: Audio 2 -> Snare", "  001: Audio 2 -> Snare"])

    def test_migrate_refuses_a_plan_beside_what_writes_or_needs_the_copy(self):
        song, template = self.copies([SESSION, TEMPLATE])
        for extra in (("--save-map", self.root / "draft.txt"), ("--verify",)):
            code, text = run("migrate", song, "--template", template, "--plan", *extra)
            with self.subTest(extra[0]):
                self.assertEqual((code, extra[0] in text), (2, True), text)
        self.assertFalse((self.root / "draft.txt").exists())

    def test_without_out_or_plan_each_says_so_and_exits_2(self):
        bundles = {key: self.copies([key])[0] for key in (INSERTS, LANES, LEVELS, FLAT, THREE, COMP, UNPLAYED, TEMPLATE, SESSION)}
        cases = dict(CASES) | {"retrack": ((INSERTS,), ("{0}", "--channel", "Audio 1=Kick In.cst")),
                               "strip-save": ((INSERTS,), ("{0}", "--channel", "Audio 1")),
                               "files": ((UNPLAYED,), ("{0}", "--clean"))}
        self.assertEqual(sorted(cases), COMMANDS)
        for command, (keys, rest) in cases.items():
            code, text = run(command.split(" --")[0], *[a.format(*(bundles[k] for k in keys)) for a in rest])
            with self.subTest(command):
                self.assertEqual((code, "or ask for --plan" in text), (2, True), text)

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


if __name__ == "__main__":
    unittest.main()
