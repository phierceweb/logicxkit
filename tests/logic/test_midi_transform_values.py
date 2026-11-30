"""The transform values groovebin 0.9 reads and the length rule it applies, through `logic midi`'s own parser and
service: a dotted note value, ASCII digits alone, and a length quantize that leaves no note under one grid."""

import random
import unittest

import _paths  # noqa: F401
from groovebin.transforms import Operation, Range
from logic.test_midi_edit import note, summary
from logic.test_midi_transform_cmd import args
from logicxkit.logic._edit import CommandError
from logicxkit.logic._midi_transform_cmd import parse
from logicxkit.logic.services.midi.midi import MidiRegion
from logicxkit.logic.services.midi.midi_transform import Transform, transformed
from logicxkit.logic.services.song.events import BAR_ONE
from logicxkit.logic.services.song.signature import Meter, TimeSignature

FOUR = Meter([TimeSignature(0, 4, 4)])
REGION = MidiRegion("Inst 1", 1, "Region", BAR_ONE, False, [])


class NoteValueTest(unittest.TestCase):
    def test_a_dotted_note_value_is_one_and_a_half_times_the_note(self):
        a = args("1", "--select", "length=1/8.", "--fixed-length", "1/8.", "--quantize", "position=1/16.", "--set", "length=1/4.")
        t = parse(a.steps, a.select)
        self.assertEqual(t.select, {"length": Range(720, 720)})
        self.assertEqual(t.steps, (("preset", ("fixed-length", 720)),
                                   ("ops", [Operation("tick", "quantize", 360), Operation("length", "set", 1440)])))

    def test_swing_refuses_a_dotted_grid_and_a_note_value_is_dotted_or_a_triplet(self):
        for argv, message in [(["--swing", "60%:1/8."], "bad --swing"), (["--fixed-length", "1/8t."], "bad --fixed-length")]:
            a = args(*argv)
            with self.subTest(argv), self.assertRaisesRegex(CommandError, message):
                parse(a.steps, a.select)

    def test_a_number_takes_ascii_digits_only(self):
        for argv, message in [(["--set", "velocity=١٢"], "bad --set 'velocity=١٢'"), (["--fixed-velocity", "٩٠"], "bad --fixed-velocity"),
                              (["--select", "velocity=²", "--legato"], "bad --select 'velocity=²'"),
                              (["--fixed-length", "1/١٦"], "bad --fixed-length")]:
            a = args(*argv)
            with self.subTest(argv), self.assertRaisesRegex(CommandError, message):
                parse(a.steps, a.select)


class LengthQuantizeTest(unittest.TestCase):
    def test_no_note_comes_out_shorter_than_one_grid(self):
        lines = [note(BAR_ONE, length=1), note(BAR_ONE + 960, 62, length=119), note(BAR_ONE + 1920, 64, length=120),
                 note(BAR_ONE + 2880, 65, length=400)]
        out, report = transformed(lines, Transform({}, (("ops", [Operation("length", "quantize", 240)]),)), FOUR, REGION,
                                  random.Random(0))
        self.assertEqual([length for *_rest, length in summary(out)], [240, 240, 240, 480])
        self.assertEqual((report.selected, report.notes), (4, 4))


if __name__ == "__main__":
    unittest.main()
