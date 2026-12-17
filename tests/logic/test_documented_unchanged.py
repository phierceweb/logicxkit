"""The sentences `docs/commands.md` and the CHANGELOG state for a `chains` or `swap-plugin` run that changes nothing
and exits 1, held word for word beside their rule: a folder that was there is as it was. The rule is run through the
commands, over projects whose every alternative is made to come out one way and over other ways they exit 1;
every other run, and one with nothing there before, leaves its copy.

An alternative's kind says what the command does to it, from the save it is and the config or the plug-ins named:
whether its bytes change, and whether it makes the run exit 1 (`swap-plugin`, one slot left as it is) or 0
(`chains`, one slot put on). An alternative an earlier Logic saved takes no part."""

import itertools
import json
import re
import shutil
import struct
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

import _goldens
from _cli import owner, run, wrapped
from _tree import changed, tree

from logicxkit.logic.services.arrange.retrack import retrack_channels
from logicxkit.logic.services.stream.validate import FORMAT_AT
from logicxkit.utils.data import PACKAGED

NAME = "Song.logicx"
REFERENCE = "strip-reference-library-logic"                    # Audio 1, mono, carries a strip reference
CHAINS = {"Chained.cst": {"eq": {"hpf": {"freq": 80}}}, "Wide.cst": {"stereo": True}, "Mono.cst": {"stereo": False}}
SWAP = ("--from", "Compressor", "--to", "Rotor Cabinet", "--no-translate")
DONORS = ("--library", PACKAGED / "donors")


@dataclass(frozen=True)
class Kind:
    key: str                  # the save the alternative is
    changes: bool
    says: bool                # `chains`: a slot goes on; `swap-plugin`: a slot is left as it is
    reference: str | None = None


KINDS = {
    "chains": {"a chain": Kind(REFERENCE, True, True, "Chained.cst"),
               "the chain it has": Kind(REFERENCE, False, True, "Chained.cst"),
               "a width alone": Kind(REFERENCE, True, False, "Wide.cst"),
               "the width it has": Kind(REFERENCE, False, False, "Mono.cst"),
               "not in the config": Kind(REFERENCE, False, False, "Other.cst")},
    "swap-plugin": {"swapped": Kind("stockfx-dynamics2-mono", True, False),
                    "left": Kind("inserts-native-all-logic", False, True),
                    "one of each": Kind("swap-ours", True, True),
                    "none held": Kind("stockfx-mod-defaults", False, False)}}
OLDER = "an earlier Logic's"
EARLIER = ("nothing", "an earlier copy", "an unrelated folder", "a killed run's")
LAYOUTS = ("bundle", "song folder")
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (("docs/commands.md", "A `chains` or `swap-plugin` run that changes nothing and exits 1 also leaves a folder "
                                  "that was already there as it was."),
             ("CHANGELOG.md", "A `chains` or `swap-plugin` run that changes nothing and exits 1 no longer replaces a "
                              "folder of the project's name that was already under `--out`."))
# other ways to exit 1: the arguments after the project, and what the run says
REFUSALS = {
    "no slot holds it": ("swap-plugin", ("--from", "Nope", "--to", "Compressor"), "no slot holds 'Nope'"),
    "the same plug-in": ("swap-plugin", ("--from", "Compressor", "--to", "154"), "name the same plug-in"),
    "an id several share": ("swap-plugin", ("--from", "147", "--to", "Compressor"), "name the one to replace"),
    "no such target": ("swap-plugin", ("--from", "Compressor", "--to", "Nope"), "Nope"),
    "a config with no chains": ("chains", ("--config", "bare.json"), "config needs a 'chains' object"),
    "a value no band has": ("chains", ("--config", "bad.json"), "unknown EQ band")}


def cases():
    for command, kinds in KINDS.items():
        for n in (1, 2):
            for alternatives in itertools.product((*kinds, OLDER), repeat=n):
                if set(alternatives) == {OLDER}:                 # nothing there to write: refused before a copy
                    continue
                for at, earlier in enumerate(EARLIER):
                    turn = at + sum(list((*kinds, OLDER)).index(a) for a in alternatives)
                    for layout in LAYOUTS if n == 1 else (LAYOUTS[turn % 2],):
                        yield command, alternatives, layout, earlier


@_goldens.needs(REFERENCE, *(k.key for k in KINDS["swap-plugin"].values()))
class NothingChangedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = {key: _goldens.path(key).joinpath("Alternatives/000/ProjectData").read_bytes()
               for kinds in KINDS.values() for key in {k.key for k in kinds.values()}}
        cls.data = {}
        for command, kinds in KINDS.items():
            for name, kind in kinds.items():
                data = raw[kind.key]
                if kind.reference:
                    data, _ = retrack_channels(data, {owner(data, "Audio 1"): kind.reference})
                cls.data[command, name] = data
            older = next(iter(cls.data.values()))
            cls.data[command, OLDER] = older[:FORMAT_AT] + struct.pack("<H", 2000) + older[FORMAT_AT + 2:]
        with tempfile.TemporaryDirectory() as tmp:
            test = cls("test_each_sentence_is_in_its_file_word_for_word")
            bundle, dest = test.make(Path(tmp), "chains", ("a chain",), "bundle", "nothing")
            run(*test.argv(Path(tmp), "chains", bundle))
            cls.data["chains", "the chain it has"] = (dest / "Alternatives/000/ProjectData").read_bytes()

    def make(self, root: Path, command: str, alternatives: tuple[str, ...], layout: str, earlier: str) -> tuple[Path, Path]:
        """The project, and the name its copy takes under ``root``/out with ``earlier`` there."""
        song = root / "in" / "Song"
        bundle = song / NAME
        shutil.copytree(_goldens.path(REFERENCE), bundle)
        shutil.rmtree(bundle / "Alternatives/000")
        for n, name in enumerate(alternatives):
            key = next(iter(KINDS[command].values())).key if name == OLDER else KINDS[command][name].key
            shutil.copytree(_goldens.path(key) / "Alternatives/000", bundle / f"Alternatives/{n:03d}")
            (bundle / f"Alternatives/{n:03d}/ProjectData").write_bytes(self.data[command, name])
        if layout == "song folder":
            (song / "Audio Files").mkdir()
            (song / "Audio Files/take.wav").write_bytes(b"RIFF")
        source = song if layout == "song folder" else bundle
        dest = root / "out" / source.name
        (root / "out").mkdir()
        if earlier == "an earlier copy":
            shutil.copytree(source, dest)
            (dest / "MIXED-SINCE.txt").write_text("keep")
        elif earlier != "nothing":
            (dest if earlier == "an unrelated folder" else dest.with_name(f".{dest.name}.previous")).mkdir()
            (dest if earlier == "an unrelated folder" else dest.with_name(f".{dest.name}.previous")).joinpath(
                "MY-NOTES.txt").write_text("keep")
            if earlier == "a killed run's":
                shutil.copytree(source, dest)
        return bundle, dest

    def argv(self, root: Path, command: str, bundle: Path) -> tuple:
        if command == "swap-plugin":
            return command, bundle, *SWAP, *DONORS, "--out", root / "out"
        (root / "chains.json").write_text(json.dumps({"chains": CHAINS}))
        return command, bundle, "--config", root / "chains.json", *DONORS, "--out", root / "out"

    def test_a_run_that_changes_nothing_and_fails_leaves_the_folder_there_as_it_was(self):
        kept = 0
        for command, alternatives, layout, earlier in cases():
            kinds = [KINDS[command][a] for a in alternatives if a != OLDER]
            changes, says = any(k.changes for k in kinds), any(k.says for k in kinds)
            fails = says if command == "swap-plugin" else not says
            refused = command == "swap-plugin" and not changes and not says           # no slot holds the plug-in
            with self.subTest(command, alternatives=alternatives, project=layout, at=earlier), \
                    tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                bundle, dest = self.make(root, command, alternatives, layout, earlier)
                source, before = tree(root / "in"), tree(root / "out")
                code, text = run(*self.argv(root, command, bundle))
                self.assertEqual(code, 1 if fails or refused else 0, text)
                self.assertEqual(changed(source, tree(root / "in")), [])
                after = tree(root / "out")
                if refused:
                    self.assertEqual(changed(before, after), [], text)
                elif fails and not changes and earlier != "nothing":
                    kept += 1
                    if earlier == "a killed run's":                 # the folder the killed run set aside
                        hidden = f".{dest.name}.previous"
                        before = {dest.name + n.removeprefix(hidden): v for n, v in before.items() if n.startswith(hidden)}
                    self.assertEqual(changed(before, after), [], text)
                    self.assertIn(f"\ndiscarded: {dest}\nput back : {dest} as it was before this run\n", text)
                else:
                    self.copied(root, command, alternatives, layout, dest, text)
                if command == "swap-plugin" and not refused:
                    self.assertEqual(text.splitlines()[-1], self.last_line(kinds, kept=after == before))
        self.assertGreater(kept, 50)

    def test_each_other_way_to_exit_1_leaves_the_folder_too(self):
        for name, (command, rest, said) in REFUSALS.items():
            for earlier in EARLIER[1:3]:
                with self.subTest(name, at=earlier), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    (root / "bare.json").write_text("{}")
                    (root / "bad.json").write_text(json.dumps({"chains": {"Chained.cst": {"eq": {"low": {"freq": 80}}}}}))
                    bundle, _dest = self.make(root, "chains", ("a chain",), "bundle", earlier)
                    before = tree(root / "out")
                    code, text = wrapped(command, bundle, *(root / r if r.endswith(".json") else r for r in rest),
                                         *DONORS, "--out", root / "out")
                    self.assertEqual(code, 1, text)
                    self.assertIn(said, text)
                    self.assertEqual(changed(before, tree(root / "out")), [])

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(name):
                self.assertIn(sentence, re.sub(r"\s+", " ", (ROOT / name).read_text()))

    def copied(self, root: Path, command: str, alternatives: tuple[str, ...], layout: str, dest: Path, text: str) -> None:
        """Nothing but the copy is under ``--out``, and each alternative in it is changed or not as it was made to be."""
        source = root / "in/Song" if layout == "song folder" else root / "in/Song" / NAME
        self.assertEqual([p.name for p in (root / "out").iterdir()], [dest.name], text)
        self.assertEqual(sorted(tree(dest)), sorted(tree(source)), text)
        inside = dest / NAME if layout == "song folder" else dest
        for n, name in enumerate(alternatives):
            same = inside.joinpath(f"Alternatives/{n:03d}/ProjectData").read_bytes() == self.data[command, name]
            self.assertEqual(same, name == OLDER or not KINDS[command][name].changes, f"{name}\n{text}")

    def last_line(self, kinds: list[Kind], kept: bool) -> str:
        """`swap-plugin`'s: an alternative it changes has one slot swapped, on Audio 2 in every save here; one that
        says so has one slot left; and there is a copy to open unless the folder that was there stayed."""
        swapped, left = sum(k.changes for k in kinds), sum(k.says for k in kinds)
        return (f"Swapped {swapped} slot(s) on {min(swapped, 1)} channel(s)" + (f", {left} left as they are" if left else "")
                + ("." if kept else ". Open the copy in Logic before trusting it."))


if __name__ == "__main__":
    unittest.main()
