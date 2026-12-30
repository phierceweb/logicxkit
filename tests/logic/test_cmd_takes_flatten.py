"""`logic takes --flatten` in-process: what it prints, how its flags go together, more than one alternative, and a refusal
that leaves no copy. What it writes is held to Logic's own save in `tests/goldens/test_take_flatten.py`, and over generated
folders in `test_documented_flatten.py`."""

import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import count, data, run, source, wrapped
from _takes import with_take_folder

from logicxkit.logic import _edit
from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.midi.midi import ENTRY_SLOT_AT, MIDI_ENTRY
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_container
from logicxkit.logic.services.regions.take_flatten import flatten
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.integrity import regressions, require_no_regression
from logicxkit.logic.services.stream.recbuild import rec
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

COMP, ROW, THREE = "takes-a04-comp-13-0-1-logic", "takes-a06-row-packed-13-0-1-logic", "regions-a04-audio-split-logic"
TONE_1 = 4                                 # the file slot of v030-tone_1, on Audio 3


@_goldens.needs(COMP, ROW, THREE)
class FlattenCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "out"

    def two(self, *folders: dict) -> Path:
        """A bundle of two alternatives, 001 holding ``folders``."""
        bundle = self.root / "in/Song.logicx"
        shutil.copytree(source(THREE), bundle)
        shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives/001")
        data_file = bundle / "Alternatives/001/ProjectData"
        data = data_file.read_bytes()
        for f in folders:
            data = with_take_folder(data, **f)
        data_file.write_bytes(data)
        return bundle

    def test_what_a_run_prints(self):
        code, text = run("takes", source(COMP), "--flatten", "--out", self.out)
        self.assertEqual(code, 0, text)
        self.assertIn("  000: Audio 1: 'Audio 1' at bar 1 flattened: 3 region(s) of lane 3\n", text)
        self.assertNotIn("DERIVED", text)
        self.assertEqual(run("takes", self.out / source(COMP).name)[1], f"{source(COMP).name}: 0 take folder(s)\n")

    def test_the_gate_is_told_of_the_folder_that_went_and_nothing_else(self):
        held = []

        def gate(before, after, **given):
            held.append(list(given["removed"]))
            return require_no_regression(before, after, **given)
        folder = read_take_folders(data(COMP), count(COMP))[0]
        with mock.patch.object(_edit, "require_no_regression", gate):
            for flag in (("--plan",), ("--out", self.out)):
                self.assertEqual(run("takes", source(COMP), "--flatten", *flag)[0], 0)
        self.assertEqual({tuple(keys) for keys in held}, {((folder.object_id, folder.start, MIDI_ENTRY),)})

    def test_the_flags_that_go_together(self):
        for argv, said in ((("--flatten",), "or ask for --plan"), (("--flatten", "--json", "--plan"), "--json goes with the listing"),
                           (("--out", self.out), "go with --flatten, --unpack or --play"), (("--plan",), "go with --flatten, --unpack or --play")):
            with self.subTest(argv):
                code, text = run("takes", source(COMP), *argv)
                self.assertEqual((code, said in text, self.out.exists()), (2, True, False), text)

    def test_nothing_to_flatten_and_no_such_track(self):
        for argv, said in (((THREE,), "no take folder in this project"), ((COMP, "--track", "Audio 2"), "no take folder on 'Audio 2'"),
                           ((COMP, "--track", "Audio 9"), "no track named 'Audio 9'")):
            for flag in (("--plan",), ("--out", self.out)):
                with self.subTest(argv, flag=flag[0]):
                    code, text = wrapped("takes", source(argv[0]), "--flatten", *argv[1:], *flag)
                    self.assertEqual((code, said in text, self.out.exists()), (1, True, False), text)

    def test_an_alternative_without_a_folder_is_left_as_it_is(self):
        bundle = self.two({"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], []], "plays": 1})
        code, text = wrapped("takes", bundle, "--flatten", "--out", self.out)
        self.assertEqual((code, [line for line in text.splitlines() if "flattened" in line]),
                         (0, ["  001: Audio 3: 'Takes' at bar 1 flattened: 1 region(s) of lane 1"]), text)
        copy = self.out / "Song.logicx/Alternatives"
        self.assertEqual((copy / "000/ProjectData").read_bytes(), (bundle / "Alternatives/000/ProjectData").read_bytes())
        self.assertEqual(read_take_folders((copy / "001/ProjectData").read_bytes()), [])

    def test_a_refusal_names_the_alternative_and_leaves_no_copy(self):
        bundle = self.two({"track": "Audio 3", "lanes": [[(TONE_1, 0, 0)], []], "plays": 2})
        for flag in (("--plan",), ("--out", self.out)):
            code, text = wrapped("takes", bundle, "--flatten", *flag)
            self.assertEqual((code, "001: the take folder 'Takes' on 'Audio 3' at bar 1 plays an empty lane" in text, (self.out / "Song.logicx").exists()),
                             (1, True, False), text)

    def edited(self, change) -> Path:
        """The comp's save with each entry of its folder put through ``change``."""
        bundle = self.root / "edited/Song.logicx"
        shutil.copytree(source(COMP), bundle)
        data_file = bundle / "Alternatives/000/ProjectData"
        data = data_file.read_bytes()
        records = project_records(data)
        end = triple_by_slot(sequences(records), read_take_folders(data)[0].slot).end
        out = [r.raw for r in records]
        out[end] = rec(b"qSvE", out[end], change(out[end][HEADER:]))
        data_file.write_bytes(reassemble(data, out))
        return bundle

    def test_a_take_with_a_sequence_or_flex_markers_of_its_own_is_refused(self):
        def automated(events: bytes) -> bytes:
            return events[:ENTRY_SLOT_AT] + struct.pack("<I", 40) + events[ENTRY_SLOT_AT + 4:]
        code, text = wrapped("takes", self.edited(automated), "--flatten", "--plan")
        self.assertEqual((code, "a take with flex markers or automation of its own" in text), (1, True), text)

    def test_the_gate_excuses_the_takes_that_do_not_play_in_a_folder_declared_removed_and_no_other_record(self):
        before, tracks = data(COMP), count(COMP)
        after, key = flatten(before, read_take_folders(before, tracks)[0], tracks)
        self.assertEqual(regressions(before, after, removed=[key]), [])
        self.assertNotEqual(regressions(before, after), [])
        records = project_records(after)
        song = song_container(records, arrange_run(records, tracks)).end
        events = records[song].raw[HEADER:]
        for at in entry_offsets(events):                    # a piece the lane played, or another track's region, lost with it
            out = [r.raw for r in records]
            out[song] = rec(b"qSvE", out[song], events[:at] + events[at + ENTRY:])
            with self.subTest(entry=at // ENTRY):
                self.assertNotEqual(regressions(before, reassemble(after, out), removed=[key]), [])


if __name__ == "__main__":
    unittest.main()
