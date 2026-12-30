"""The CHANGELOG's sentence on an aux's width, held word for word beside its rule: Bus N is N less one past the project's
inputs on a mono aux and past its pairs on a stereo one (`binding`, `+94`), as Logic 13.0.1 rewrote it on both of our width
writes (2026-12-28, `width-aux-mono-ours-resave-13-0-1`, `width-aux-stereo-ours-resave-13-0-1`). `widen_channels` writes it, so the rule
is run over every aux of the public saves and through every command that reaches that function, its project typed in each
way a path can be."""

import ast
import contextlib
import inspect
import json
import os
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _cliwalk
import _goldens
from _cli import data, run
from _paths import REPO
from _records import chan, count_record, proj, uuid

from logicxkit.logic import cli
from logicxkit.logic.services.mixer import channel_width
from logicxkit.logic.services.mixer.binding import INPUT_WORD_AT, NO_ROUTE, OUTPUT_WORD_AT, channels, input_labels
from logicxkit.logic.services.mixer.channel_width import widen_channels
from logicxkit.logic.services.mixer.mixer import channel_formats, device_inputs, is_mixer_record
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logicx import project_data

SUM = "stack-summing-logic"                          # Aux 1, stereo and fed by Bus 1, heads a stack; Aux 2 is fed by nothing
LOGIC = REPO / "src/logicxkit/logic"
COMMANDS = ("width", "chains", "apply-template", "migrate")      # the ones `argv` types
SENTENCE = ("`width`, `chains`, `apply-template` and `migrate` number the bus that feeds an aux as Logic does for the width they give "
            "the aux, where they kept the number of the old width.")
EXIT = {"chains": 1}                                 # a config that sets a width and no plug-in: the copy is written, and it says so


def callers(name: str) -> set[str]:
    return {str(p.relative_to(LOGIC)) for p in LOGIC.rglob("*.py") for n in ast.walk(ast.parse(p.read_text()))
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == name}


def handlers() -> dict[str, set[str]]:
    out = {}
    for command, parser in _cliwalk.parsers(cli.main):
        if func := parser.get_default("func"):
            out.setdefault(str(Path(inspect.getsourcefile(func)).relative_to(LOGIC)), set()).add(command)
    return out


def rule(d: bytes, owner: int) -> int | None:
    """The word for the bus that feeds the aux, or None where no bus does."""
    source, inputs = input_labels(d).get(owner) or "", device_inputs(d)
    if not source.startswith("Bus ") or not inputs:
        return None
    return int(source.removeprefix("Bus ")) - 1 + (inputs // 2 if channels(d)[owner].stereo_input else inputs)


def words(d: bytes) -> dict[int, int]:
    return {o: c.words[1] for o, c in channels(d).items() if c.label.startswith("Aux ")}


def without_words(d: bytes) -> bytes:
    """The stream with every channel's input word zero."""
    out = []
    for r in project_records(d):
        raw = bytearray(r.raw)
        if is_mixer_record(r):
            struct.pack_into("<H", raw, HEADER + INPUT_WORD_AT, 0)
        out.append(bytes(raw))
    return b"".join(out)


def with_output_words(d: bytes, to: dict[int, int]) -> bytes:
    """The stream with the output words of ``to``'s owners replaced."""
    out = []
    for r in project_records(d):
        raw = bytearray(r.raw)
        if is_mixer_record(r) and r.owner in to:
            struct.pack_into("<H", raw, HEADER + OUTPUT_WORD_AT, to[r.owner])
        out.append(bytes(raw))
    return reassemble(d, out)


@_goldens.needs(SUM)
class EveryAuxTest(unittest.TestCase):
    def test_the_other_width_and_back_over_the_public_saves(self):
        turned, seen = {}, set()                                # inputs of the project -> auxes turned
        for key in sorted(k for k, e in json.loads(_goldens.PUBLIC.read_text()).items() if isinstance(e, dict)):
            path = _goldens.path(key)
            if path is None or path.suffix != ".logicx":
                continue
            d = project_data(path)
            fmts, was = channel_formats(d), words(d)
            fed = {o: fmts[o] for o in was if o in fmts and rule(d, o) is not None}
            kind = (device_inputs(d), tuple((o, w, was[o], input_labels(d)[o]) for o, w in fed.items()))
            if not fed or kind in seen:                      # a save whose auxes another save has alike
                continue
            seen.add(kind)
            with self.subTest(key):
                try:
                    other, changed = widen_channels(d, {o: MONO + STEREO - w for o, w in fed.items()})
                except ValueError as e:                      # a plug-in on it takes no other width
                    self.assertIn("cannot follow the channel to width", str(e))
                    continue
                self.assertEqual(changed, sorted(fed))
                self.assertEqual({o: words(other)[o] for o in fed}, {o: rule(other, o) for o in fed})
                self.assertEqual({o: w for o, w in words(other).items() if o not in fed}, {o: w for o, w in was.items() if o not in fed})
                back, _ = widen_channels(other, fed)
                self.assertEqual({o: words(back)[o] for o in fed}, {o: rule(d, o) for o in fed})
                with mock.patch.object(channel_width, "with_words", lambda d, owners: d):
                    left, _ = widen_channels(d, {o: MONO + STEREO - w for o, w in fed.items()})
                self.assertEqual(without_words(other), without_words(left))
                turned[kind[0]] = turned.get(kind[0], 0) + len(fed)
        self.assertGreater(sum(turned.values()), 30)
        self.assertEqual(turned.keys() & {2, 20}, {2, 20})

    def test_an_output_word_that_disagrees_with_its_uuid_is_the_one_logic_saved(self):
        """Each fed aux's output word made another's, then its width changed: Logic's own word comes back."""
        named = set()
        for key in sorted(k for k, e in json.loads(_goldens.PUBLIC.read_text()).items() if isinstance(e, dict)):
            path = _goldens.path(key)
            if path is None or path.suffix != ".logicx":
                continue
            d = project_data(path)
            fmts, was = channel_formats(d), {o: c.words[0] for o, c in channels(d).items()}
            fed = {o: fmts[o] for o in words(d) if o in fmts and rule(d, o) is not None}
            if {was[o] for o in fed} <= named:
                continue
            try:
                other, _ = widen_channels(with_output_words(d, {o: was[o] ^ 5 for o in fed}), {o: MONO + STEREO - w for o, w in fed.items()})
            except ValueError as e:                          # a plug-in on it takes no other width
                self.assertIn("cannot follow the channel to width", str(e))
                continue
            with self.subTest(key):
                self.assertEqual({o: c.words[0] for o, c in channels(other).items()}, was)
            named |= {was[o] for o in fed}
        self.assertGreater(len(named), 2)


@_goldens.needs(SUM)
class EveryCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name, width in (("mono", MONO), ("stereo", STEREO)):
            shutil.copytree(_goldens.path(SUM), self.root / name / "Song.logicx")
            file = self.root / name / "Song.logicx/Alternatives/000/ProjectData"
            d = file.read_bytes()
            aux = next(o for o, c in channels(d).items() if c.label == "Aux 1")
            d, _ = widen_channels(d, {aux: width})
            file.write_bytes(d)
            (self.root / f"{name}.json").write_text(json.dumps({"chains": {"Aux 1": {"stereo": width == STEREO}}}))
            os.symlink(self.root / name / "Song.logicx", self.root / f"{name} link.logicx")
        self.aux = aux

    def argv(self, command: str, song: str, to: str, typed) -> list[str]:
        return {"width": [typed(song), f"--{to}", "Aux 1"],
                "chains": [typed(song), "--config", str(self.root / f"{to}.json")],
                "apply-template": [typed(to), typed(song)],
                "migrate": [typed(song), "--template", typed(to)]}[command]

    def outcome(self, command: str, argv: list[str]) -> tuple[int, str, dict[str, bytes]]:
        out = self.root / "out"
        shutil.rmtree(out, ignore_errors=True)
        code, text = run(command, *argv, "--out", out)
        return code, text, {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}

    def test_the_sentence_stands_in_the_changelog(self):
        self.assertIn(SENTENCE, " ".join((REPO / "CHANGELOG.md").read_text().split()))
        self.assertIn(SENTENCE.partition(", where")[0] + ".", " ".join((REPO / "docs/commands.md").read_text().split()))

    def test_every_command_that_reaches_the_function_is_run(self):
        modules, commands = callers("widen_channels") - {"orchestrators/apply_ops.py"} | callers("apply_template"), handlers()
        self.assertEqual(modules - commands.keys(), set())
        self.assertEqual(sorted(c for m in modules for c in commands[m]), sorted(COMMANDS))

    def test_each_writes_the_word_and_nothing_else_moves(self):
        """Beside the same run with the word left alone: what is printed, the exit code and every file."""
        root = self.root
        ways = {"full": (root, lambda n: str(root / n / "Song.logicx")), "relative": (root, lambda n: f"{n}/Song.logicx"),
                "link": (root, lambda n: str(root / f"{n} link.logicx")), "folder": (root, lambda n: str(root / n))}
        for song, to, before, after in (("stereo", "mono", 1, 2), ("mono", "stereo", 2, 1)):
            for command in COMMANDS:
                here = {".": (root / song, lambda n, song=song: "." if n == song else f"../{n}")}
                for way, (cwd, typed) in (ways | here).items():
                    with self.subTest(command, to=to, way=way), contextlib.chdir(cwd):
                        argv = self.argv(command, song, to, typed)
                        code, text, files = self.outcome(command, argv)
                        with mock.patch.object(channel_width, "with_words", lambda d, owners: d):
                            left_code, left_text, left = self.outcome(command, argv)
                        self.assertEqual((code, text), (left_code, left_text))
                        self.assertEqual(code, EXIT.get(command, 0), text)
                        self.assertEqual([n for n in files.keys() | left.keys() if files.get(n) != left.get(n)],
                                         [n for n in files if n.endswith("Alternatives/000/ProjectData")])
                        (made,), (kept,) = ([b for n, b in f.items() if n.endswith("/ProjectData")] for f in (files, left))
                        self.assertEqual((words(made)[self.aux], words(kept)[self.aux]), (after, before))
                        self.assertEqual(words(made)[self.aux], rule(made, self.aux))
                        self.assertEqual(without_words(made), without_words(kept))

    def test_a_plan_prints_what_it_did(self):
        for command in ("chains", "apply-template", "migrate"):
            argv = [*self.argv(command, "stereo", "mono", lambda n: str(self.root / n / "Song.logicx")), "--plan"]
            with self.subTest(command):
                got = run(command, *argv)
                with mock.patch.object(channel_width, "with_words", lambda d, owners: d):
                    self.assertEqual(run(command, *argv), got)
                self.assertEqual(got[0], 0, got[1])


class OtherSourcesTest(unittest.TestCase):
    """The word of an aux whose record names no bus by id is left as it was."""

    @_goldens.needs(SUM)
    def test_an_aux_fed_by_nothing(self):
        d = data(SUM)
        aux_2 = next(o for o, c in channels(d).items() if c.label == "Aux 2")
        other, changed = widen_channels(d, {aux_2: STEREO})
        self.assertEqual((changed, words(other)), ([aux_2], words(d)))

    def test_the_writer_leaves_the_word_of_an_aux_on_an_instruments_output_and_of_one_without_ids(self):
        for name, ver, word in (("an instrument's output", 7, 290), ("no ids", 6, 20)):
            d = proj(count_record(1, [0, 0, 0, 0, 20], 1), chan(0, "Aux 1", uuid=uuid(10), ver=ver, words=(NO_ROUTE, word), stereo_input=True),
                     chan(1, "Bus 1", uuid=uuid(20), ver=ver))
            with self.subTest(name):
                other, changed = widen_channels(d, {0: MONO})
                self.assertEqual((changed, channels(other)[0].stereo_input, words(other)), ([0], False, {0: word}))


if __name__ == "__main__":
    unittest.main()
