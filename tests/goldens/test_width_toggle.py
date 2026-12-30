"""A channel's width and its input (2026-11-23). Logic 13.0's own channel-mode button on an audio track fed by Input 1
moves four bytes of the channel record: the three width bytes, and the byte of the input's UUID that makes Input 1 the
pair Input 1-2 (`width-toggle-stereo-13-0-logic`); pressed again it puts all four back
(`width-toggle-mono-13-0-logic`). `width` writes the same four. An aux fed by a bus keeps its bus, and Logic 13.0
re-saved the audio track's write with every record as written (`width-fresh-ours-resave-13-0-logic`). An aux made mono and
made stereo again (13.0.1, 2026-12-28, `width-aux-mono-ours-resave-13-0-1`, `width-aux-stereo-ours-resave-13-0-1`) keeps every
record but its input's index word: a bus is counted after the device's single inputs on a mono aux and after its pairs on a
stereo one, so Bus 1 is 2 and 1 on built-in audio, and Logic writes the number the width asks for, as `width` does; the two
staged writes hold the number they had. `width-ours-13-0` holds a single input on a stereo channel, and Logic 13.0's re-save of it
dropped the input."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from goldens.test_logic_13_0_regions import CHURN, compared, records

from logicxkit.cli import main as logicxkit_main
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.binding import channels, input_labels
from logicxkit.logic.services.stream.stream import project_records
from logicxkit.logicx import project_data

BASE, STEREO, MONO = "tracks-two-audio-13-0-logic", "width-toggle-stereo-13-0-logic", "width-toggle-mono-13-0-logic"
AUX_IN = "send-ours-resave-13-0-logic"
AUX_MONO, AUX_STEREO = (tuple(f"width-aux-{to}-{which}-13-0-1" for which in ("ours", "ours-resave")) for to in ("mono", "stereo"))
AUX_CHANNEL, INPUT_WORD = (b"OCuA", 7, 65535, 0), (94,)
MIXED, MIXED_RESAVE = "width-ours-13-0", "width-ours-resave-13-0-logic"
FRESH, FRESH_RESAVE = "width-fresh-ours-13-0", "width-fresh-ours-resave-13-0-logic"
CHANNEL = (b"OCuA", 0, 65535, 1)                       # Audio 1's channel record
WIDTH_AND_INPUT = (78, 86, 123, 194)                   # the stereo bit, the input format, the channel count, the input UUID's byte
UNDO_STEP = {(b"ktSU", 65535, 65535, 0): (0, 4)}       # one more step on Logic's undo stack
# what Logic's own session left beside the edit: the Klopfgeist byte, the selection, the undo step
SESSION = {(b"OCuA", 9, 65535, 0): (80,), (b"ivnE", 65535, 65535, 11): (80,), (b"ivnE", 65535, 65535, 12): (80,),
           (b"karT", 65535, 0, 1): (40, 43), (b"karT", 65535, 1, 0): (40,), **UNDO_STEP}


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def audio_1(d: bytes) -> tuple[bool, str | None]:
    owner = owner_by_label(d, "Audio 1")
    return channels(d)[owner].stereo_input, input_labels(d)[owner]


def written(key: str, *argv: str) -> list:
    """`logic width` on the save, the format gate opened for the run: the records outside the per-save ones."""
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), \
            mock.patch("logicxkit.logic.cli.formats", lambda cmd: (2513, 2514)):
        code = logicxkit_main(["logic", "width", str(_goldens.path(key)), *argv, "--out", tmp])
        if code != 0:
            raise AssertionError(out.getvalue())
        return [r for r in project_records(project_data(next(Path(tmp).glob("*.logicx")))) if r.tag not in CHURN]


@_goldens.needs(BASE, STEREO, MONO)
class LogicsOwnButtonTest(unittest.TestCase):
    def test_stereo_takes_the_pair_and_mono_the_single_input_again(self):
        self.assertEqual([audio_1(data(k)) for k in (BASE, STEREO, MONO)],
                         [(False, "Input 1"), (True, "Input 1-2"), (False, "Input 1")])

    def test_the_button_moves_four_bytes_of_the_channel_record(self):
        self.assertEqual(compared(records(BASE), records(STEREO)), ([], [], {CHANNEL: WIDTH_AND_INPUT, **SESSION}))
        self.assertEqual(compared(records(STEREO), records(MONO)), ([], [], {CHANNEL: WIDTH_AND_INPUT, **UNDO_STEP}))

    def test_width_writes_what_the_button_writes(self):
        self.assertEqual(compared(written(BASE, "--stereo", "Audio 1"), records(STEREO)), ([], [], SESSION))
        self.assertEqual(compared(written(STEREO, "--mono", "Audio 1"), records(MONO)), ([], [], UNDO_STEP))


@_goldens.needs(BASE, MIXED, MIXED_RESAVE, FRESH, FRESH_RESAVE)
class StagedWritesTest(unittest.TestCase):
    def test_logic_kept_the_pair_a_stereo_audio_track_was_written_with(self):
        self.assertEqual((audio_1(data(FRESH)), audio_1(data(FRESH_RESAVE))), ((True, "Input 1-2"),) * 2)
        self.assertEqual(compared(records(FRESH), records(FRESH_RESAVE)), ([], [], {(b"OCuA", 9, 65535, 0): (80,)}))
        self.assertEqual(compared(written(BASE, "--stereo", "Audio 1"), records(FRESH)), ([], [], {}))

    def test_a_single_input_left_on_a_stereo_channel_was_dropped_by_logic(self):
        self.assertEqual((audio_1(data(MIXED)), audio_1(data(MIXED_RESAVE))), ((True, "Input 1"), (True, None)))


@_goldens.needs(AUX_IN, *AUX_MONO, *AUX_STEREO)
class AuxWidthTest(unittest.TestCase):
    def test_an_aux_fed_by_a_bus_keeps_its_bus_and_takes_the_width(self):
        def aux(key: str) -> tuple[bool, str | None]:
            d = data(key)
            owner = owner_by_label(d, "Aux 1")
            return channels(d)[owner].stereo_input, input_labels(d)[owner]
        self.assertEqual([aux(key) for key in (AUX_IN, *AUX_MONO, *AUX_STEREO)], [(True, "Bus 1"), *[(False, "Bus 1")] * 2, *[(True, "Bus 1")] * 2])

    def test_logic_renumbered_the_input_a_width_was_written_without(self):
        def word(key: str) -> int:
            d = data(key)
            return channels(d)[owner_by_label(d, "Aux 1")].words[1]
        for ours, logic in (AUX_MONO, AUX_STEREO):
            with self.subTest(logic):
                self.assertEqual(compared(records(ours), records(logic)), ([], [], {AUX_CHANNEL: INPUT_WORD}))
        self.assertEqual([word(key) for key in (AUX_IN, *AUX_MONO, *AUX_STEREO)], [1, 1, 2, 2, 1])

    def test_the_command_writes_what_logic_saved(self):
        for start, argv, logic in ((AUX_IN, ("--mono", "Aux 1"), AUX_MONO[1]), (AUX_MONO[1], ("--stereo", "Aux 1"), AUX_STEREO[1])):
            with self.subTest(logic):
                self.assertEqual(compared(written(start, *argv), records(logic)), ([], [], {}))
                self.assertNotEqual(compared(records(start), records(logic)), ([], [], {}))


if __name__ == "__main__":
    unittest.main()
