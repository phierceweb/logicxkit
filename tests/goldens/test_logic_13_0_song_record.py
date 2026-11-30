"""The song record (`gnoS`) of each staged write on a Logic 13.0 save, set against Logic 13.0's re-save of it — the
record every other comparison of these pairs leaves out. Ninety pairs, `<family>-ours-13-0` and
`<family>-ours-resave-13-0-logic`. Six re-saves change the record's length. In the other eighty-four every difference
is one of three things: the value of a registry entry (a UUID, or its time fields) that 13.0 mints again on a save, the
entry's type and id unchanged; the display byte at `+922`; or a word `WORDS` pins for the family. Each staged write
but `add-track-opening` holds its input's at every one. Of them the writers set `+890`/`+891` (`signature --time`) and `+910`/`+914`
(`set_selection`), which `OpeningSelectionTest` reads on a write made by the run and
`WrittenSelectionTest` on the staged write that set them, `add-track-opening`."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import _goldens
from goldens.test_logic_13_0_writers import fresh

from logicxkit.cli import main as logicxkit_main
from logicxkit.logic.services.stream.registry import GNOS_TAG, TIME_STRIDE, UUID_STRIDE, run_entries
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

OURS, LOGIC = "-ours-13-0", "-ours-resave-13-0-logic"
FAMILIES = tuple(sorted(k[:-len(OURS)] for k in _goldens.manifest() if k.endswith(OURS) and k[:-len(OURS)] + LOGIC in _goldens.manifest()))
# family -> what Logic 13.0's re-save added to the record's length
LENGTHS = {"arrangement": 320, "songs": 480, "markers": 40, "arrangement-fill": 40, "split-sections": -40, "strip-silence": -40}
ENTRY_HEAD = 8                              # an entry's type and id, before its value
MINTED_KINDS = {0x0e, 0x14, 0x20, 0x21}     # the entry types whose value a 13.0 re-save mints again
DISPLAY_AT, DISPLAY = 922, {0, 2, 4, 6}     # a byte of display state: every value on unrelated saves
SELECTION_COPY = (910, 914)                 # the selection words (`+210`, `+214`) as the session opened with them, low bytes
# family -> {offset: (the write's byte, the re-save's byte)}
ROW_SELECTED = {910: (2, 3), 914: (2, 3)}
ROW_FIRST = {910: (2, 1), 914: (2, 1)}
LANE_STATE, MIDI_STATE, MARKER_STATE = {928: (28, 0), 932: (4, 0)}, {928: (44, 0), 932: (52, 0)}, {928: (4, 0)}
TAKE_STATE = {990: (255, 0), 991: (255, 0), 999: (229, 228)}
LCD_TEMPO = {110: (192, 64), 111: (92, 66), 112: (21, 15)}          # bpm x 10000: 1400000 -> 1000000
WORDS = {
    "add-track": ROW_SELECTED, "add-track-instrument": ROW_SELECTED, "add-track-stereo": ROW_SELECTED,
    "apply-template": {910: (2, 4), 914: (2, 4)}, "stacks-move-out": {910: (1, 4), 914: (1, 4)},
    "migrate": ROW_FIRST, "reorder": ROW_FIRST, "stack-create": ROW_FIRST,
    "signature": {890: (4, 3)},                                       # the meter shown: its numerator (3/4)
    "signature-6-8": {890: (4, 6), 891: (2, 3)},                      # and the denominator's log2 (6/8)
    "tempo-set": {802: (164, 150), 803: (138, 23), 804: (124, 125)},  # a time word: 159156900 -> 159192982
    "tempo": LCD_TEMPO, "tempo-ramp": LCD_TEMPO,
    "send-remove": {1722: (3, 0)}, "hide": {1723: (0, 8)}, "stacks-convert": {222: (0, 4)},
    "automation": LANE_STATE, "automation-copy": LANE_STATE, "automation-clear": LANE_STATE,
    "midi": MIDI_STATE, "midi-copy-delete": MIDI_STATE, "midi-region-note": MIDI_STATE, "midi-transforms": MIDI_STATE,
    "markers-edit": MARKER_STATE, "markers-delete": MARKER_STATE,
    "drums-to-midi": TAKE_STATE, "quantize-drums": {222: (6, 4), **TAKE_STATE},
}


def song(key: str) -> bytes:
    (record,) = [r.raw[HEADER:] for r in project_records(project_data(_goldens.path(key))) if r.tag == GNOS_TAG]
    return record


def entry_values(payload: bytes) -> dict[int, tuple[int, int, int]]:
    """offset -> (type, id, stride) for every byte of a registry entry's value."""
    out: dict[int, tuple[int, int, int]] = {}
    for stride in (UUID_STRIDE, TIME_STRIDE):
        for kind in range(1, 0x40):
            for at, ident in run_entries(payload, kind, stride):
                for i in range(at + ENTRY_HEAD, at + stride):
                    out.setdefault(i, (kind, ident, stride))
    return out


def differences(family: str) -> tuple[set[int], dict[int, tuple[int, int]]]:
    return differing(song(family + OURS), song(family + LOGIC))


def differing(ours: bytes, logic: bytes) -> tuple[set[int], dict[int, tuple[int, int]]]:
    """The entry types whose values differ between a write and its re-save, and every other difference by offset."""
    mine, theirs = entry_values(ours), entry_values(logic)
    kinds, rest = set(), {}
    for i in (i for i in range(len(ours)) if ours[i] != logic[i]):
        if i in mine and mine[i] == theirs.get(i):
            kinds.add(mine[i][0])
        else:
            rest[i] = (ours[i], logic[i])
    return kinds, rest


@_goldens.needs(*(f + side for f in FAMILIES for side in (OURS, LOGIC)))
class SongRecordTest(unittest.TestCase):
    def test_six_re_saves_change_the_records_length_and_no_other(self):
        self.assertEqual(len(FAMILIES), 90)
        grown = {f: len(song(f + LOGIC)) - len(song(f + OURS)) for f in FAMILIES}
        self.assertEqual({f: n for f, n in grown.items() if n}, LENGTHS)

    def test_outside_the_registrys_minted_values_each_family_differs_in_its_pinned_words_alone(self):
        minted = set()
        for family in (f for f in FAMILIES if f not in LENGTHS):
            with self.subTest(family=family):
                kinds, rest = differences(family)
                minted |= kinds
                display = rest.pop(DISPLAY_AT, None)
                self.assertTrue(display is None or set(display) <= DISPLAY, display)
                self.assertEqual(rest, WORDS.get(family, {}))
        self.assertEqual(minted, MINTED_KINDS)

    def test_every_family_with_a_pinned_word_is_staged(self):
        self.assertEqual(sorted(set(WORDS) - set(FAMILIES)), [])
        self.assertEqual(sorted(set(WORDS) & set(LENGTHS)), [])

    def test_no_staged_write_set_a_pinned_word(self):
        """Each staged write carries its input's byte at every pinned offset; the change is Logic's."""
        for family, words in WORDS.items():
            with self.subTest(family=family):
                source, ours = song(_goldens.fact(family + OURS, "input")), song(family + OURS)
                self.assertEqual({at: ours[at] for at in words}, {at: source[at] for at in words})

    def test_the_selection_copy_follows_the_selection_the_write_set(self):
        """Where the copy at `+910`/`+914` moved, Logic's re-save set it to the selection words the write had set."""
        for family, words in WORDS.items():
            if set(words) == set(SELECTION_COPY):
                with self.subTest(family=family):
                    ours, logic = song(family + OURS), song(family + LOGIC)
                    self.assertEqual((logic[910:914], logic[914:918]), (ours[210:214], ours[214:218]))
                    self.assertEqual((logic[210:218]), ours[210:218])

    def test_every_re_save_holds_the_selection_in_both_places(self):
        for family in FAMILIES:
            with self.subTest(family=family):
                logic = song(family + LOGIC)
                self.assertEqual(logic[910:918], logic[210:218])


# Logic 13.0's own edit that moved the selection -> the save it was made on
EDITS = {"undo-a02-create-track-13-0-logic": "undo-a01-resave-13-0-logic", "regions-d01-import-13-0-logic": "tracks-two-audio-13-0-logic",
         "width-toggle-stereo-13-0-logic": "tracks-two-audio-13-0-logic"}


@_goldens.needs(*EDITS, *EDITS.values())
class OpeningSelectionTest(unittest.TestCase):
    """`+910`/`+914` hold the selection the session opened with: Logic's own edit moves `+210`/`+214` and leaves them.
    A writer that selects a row sets them to it, as Logic's re-save of the write holds them."""

    def test_logics_own_edit_leaves_the_opening_selection_there(self):
        for edit, opened in EDITS.items():
            with self.subTest(edit=edit):
                before, after = song(opened), song(edit)
                self.assertEqual(before[910:918], before[210:218])
                self.assertEqual(after[910:918], before[210:218])
                self.assertNotEqual(after[210:218], before[210:218])

    def test_add_track_selects_as_logics_own_add_and_sets_the_opening_words_logics_add_left(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
            code = logicxkit_main(["logic", "add-track", str(_goldens.path("undo-a01-resave-13-0-logic")), "--name", "Audio 3",
                                   "--after", "Audio 1", "--out", tmp])
            self.assertEqual(code, 0, out.getvalue())
            (ours,) = [r.raw[HEADER:] for r in project_records(project_data(next(Path(tmp).glob("*.logicx")))) if r.tag == GNOS_TAG]
        logic = song("undo-a02-create-track-13-0-logic")
        self.assertEqual((ours[94:98], ours[210:218]), (logic[94:98], logic[210:218]))
        self.assertEqual(ours[910:918], ours[210:218])
        self.assertNotEqual(logic[910:918], logic[210:218])


FRESH_ROWS = ("add-track", "stack-create")      # the row-selecting families `fresh` writes again


@_goldens.needs(*(f + side for f in FRESH_ROWS for side in (OURS, LOGIC)))
class FreshRowWriteTest(unittest.TestCase):
    def test_a_write_made_now_holds_the_words_logics_re_save_set_on_the_staged_one(self):
        for family in FRESH_ROWS:
            with self.subTest(family=family):
                (ours,) = [r.raw[HEADER:] for r in project_records(fresh(family)) if r.tag == GNOS_TAG]
                staged, logic = song(family + OURS), song(family + LOGIC)
                self.assertEqual((ours[94:98], ours[210:218]), (staged[94:98], staged[210:218]))
                self.assertNotEqual(staged[910:918], logic[910:918])
                _minted, rest = differing(ours, logic)
                rest.pop(DISPLAY_AT, None)
                self.assertEqual(rest, {})


WRITTEN, WRITTEN_12 = "add-track-opening", ("add-track-opening-12-ours", "add-track-opening-12-ours-resave-13-0-logic")


@_goldens.needs(WRITTEN + OURS, WRITTEN + LOGIC, *WRITTEN_12)
class WrittenSelectionTest(unittest.TestCase):
    """Logic 13.0's re-save of an `add-track` that set `+910`/`+914` itself, on a 13.0 save and on a 12.3.1 save."""

    def test_the_re_save_keeps_every_selection_word_the_write_set(self):
        for ours, logic in ((WRITTEN + OURS, WRITTEN + LOGIC), WRITTEN_12):
            with self.subTest(ours=ours):
                mine, theirs, source = song(ours), song(logic), song(_goldens.fact(ours, "input"))
                self.assertEqual(mine[910:918], mine[210:218])
                self.assertNotEqual(mine[910:918], source[910:918])
                self.assertEqual((theirs[94:98], theirs[210:218], theirs[910:918]), (mine[94:98], mine[210:218], mine[910:918]))

    def test_the_13_0_pair_differs_in_minted_values_and_the_display_byte_alone(self):
        kinds, rest = differences(WRITTEN)
        rest.pop(DISPLAY_AT, None)
        self.assertEqual((kinds - MINTED_KINDS, rest), (set(), {}))

    def test_the_12_writes_re_save_is_the_13_0_pairs_but_for_registry_values(self):
        _kinds, rest = differing(song(WRITTEN_12[1]), song(WRITTEN + LOGIC))
        rest.pop(DISPLAY_AT, None)
        self.assertEqual(rest, {})


# (save, offset) -> the byte the format README cites for it
CITED = {("signature-meter-3-4-logic", 890): 3, ("blank-base", 890): 4, ("send-bus-1-logic", 1722): 2,
         ("send-two-base-3-logic", 1722): 3, ("send-three-base-4-logic", 1722): 4, ("blank-base", 1722): 0,
         ("solo-audio-2-logic", 1723): 16, ("blank-base", 1723): 0}


@_goldens.needs(*sorted({key for key, _at in CITED}))
class CitedSavesTest(unittest.TestCase):
    def test_logics_own_saves_hold_the_bytes_cited(self):
        self.assertEqual({(key, at): song(key)[at] for key, at in CITED}, CITED)


if __name__ == "__main__":
    unittest.main()
