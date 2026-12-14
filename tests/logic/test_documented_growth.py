"""The sentences `docs/commands.md` and the CHANGELOG state for a chain grown by `add-plugin`, `chains` or `transplant`,
held word for word and run over every kind of project they speak of (`_growth_cases.py`). The range check holds more
than they state: `key_range.growth`'s terms, written here from the input and the last slot key the edit leaves on its
channel (`Growth.end`). A project with no record from two keys under its reference up has nothing there to move: on
it the shown slots are held, and that no archive appears."""

import itertools
import re
import unittest
from pathlib import Path

import _goldens
from logic._growth_cases import LOGICS_INSTRUMENT, MORE_MIDI, REFERENCE_SAVES, Growth, growth_cases
from logic.test_documented_rules import DONORS, FIFTEEN, GENERATED, MIDI, MOST_SHOWN, OFF_RULE, SHOWING_MORE
from logicxkit.logic._capability import LOGIC_13_0
from logicxkit.logic.services.stream.validate import MEASURED_FORMAT

ROOT = Path(__file__).resolve().parents[2]
GROWTH = [("docs/commands.md",
           "When `add-plugin`, `chains` or `transplant` grows a chain on a project whose mixer shows at least as "
           "many slots as its chains need, the mixer then shows one empty slot past the longest chain of effects, an `Inst` "
           "channel's instrument not counted, or what it showed if that was more, fifteen at most. A slot past the "
           "fifteenth audio effect slot is refused."),
          ("CHANGELOG.md",
           "On a project with no saved strip or loaded patch at the reference's key, `add-plugin`, `chains` and "
           "`transplant` no longer set the slot key range a grown chain needs from the project's distance from its "
           "highest slot key. On any project the mixer shows fifteen slots at most once "
           "they have written a slot, and all three refuse a slot past the fifteenth audio effect slot."),
          ("CHANGELOG.md",
           "On a project with a saved strip or loaded patch at the reference's key and no MIDI effect, a chain grown "
           "by `add-plugin`, `chains` or `transplant` moves the slot key range up one key for each slot more the "
           "mixer then shows.")]


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def lasts_after(c: Growth) -> dict[str, int]:
    """Each channel's last slot key after the edit: the input's, the edited channel's from the edit."""
    return {**c.last_b, c.channel: c.end}


def wanted_after(c: Growth) -> int:
    """One empty slot past the longest chain of effects, an `Inst` channel's instrument not counted, fifteen at most."""
    first = c.kb.first
    longest = max((last - first + 1 - label.startswith("Inst ") for label, last in lasts_after(c).items()), default=0)
    return min(longest + 1, MOST_SHOWN)


def shown_after(c: Growth) -> int:
    return min(max(wanted_after(c), c.before.shown), MOST_SHOWN)


def shown_before(c: Growth) -> int:
    return max(min(c.before.shown, MOST_SHOWN), c.before.wanted)


def clear(c: Growth) -> int:
    """Keys the range must rise so no slot reaches a record of the edited channel's kept two keys under the reference
    and above."""
    kept = [k for k in c.others_b.get(c.channel, []) if k >= c.before.reference - 2]
    return max(0, c.end - min(kept) + 1) if kept else 0


def from_highest(c: Growth, midi: bool = True) -> int:
    """The input's distance from its highest slot key kept, less the MIDI effects past the first, three keys at
    least, once a chain passes that key."""
    highest, ref = c.kb.highest, c.before.reference
    if highest is not None and c.end <= highest:
        return ref
    room = 3 if highest is None else ref - highest - (c.kb.midi_extra if midi else 0)
    return max(ref, c.end + max(3, room))


def from_shown(c: Growth, floor: bool = True) -> int:
    kept = 0 if c.midi_held else shown_after(c) - shown_before(c)
    least = c.kb.first + shown_after(c) + 1 - c.before.reference if floor else 0
    return c.before.reference + max(0, kept, least, clear(c))


def stated_reference(c: Growth) -> int:
    """With a strip or patch at the reference's key the range rises as far as the slots shown do; with a MIDI effect
    as well it keeps its distance from the highest slot key."""
    if not c.reference:
        return from_shown(c)
    return from_highest(c) if c.before.midi else from_shown(c, floor=False)


def nothing_to_move(c: Growth) -> bool:
    """No record from two keys under the reference up, where the move starts, and no strip or patch."""
    return not c.reference and not any(k >= c.before.reference - 2 for keys in c.others_b.values() for k in keys)


def kept_with_the_reference(c: Growth, moved: int) -> dict[str, list[int]]:
    """Each channel's records other than slots, those from two keys under the reference up moved with it."""
    ref = c.before.reference
    return {label: sorted(k + moved if k >= ref - 2 else k for k in keys) for label, keys in c.others_b.items()}


def blank_laid(c: Growth) -> bool:
    b = c.before
    return not c.reference and not nothing_to_move(c) and not b.midi and b.shown == b.wanted and b.reference == c.kb.first + b.shown + 1


def stated_refusal(c: Growth) -> bool:
    """Past the fifteenth audio effect slot (16 on an `Inst` channel), or onto a MIDI effect below the two keys under
    the reference (`test_documented_midi.py`)."""
    past = c.end - c.kb.first + 1 > MOST_SHOWN + c.channel.startswith("Inst ")
    far = [k for k in c.others_b.get(c.channel, []) if c.kb.first <= k < c.before.reference - 2]
    return past or bool(far) and c.end >= min(far)


def kind(c: Growth) -> str:
    if c.refusal is not None:
        return "refused"
    if nothing_to_move(c):
        return "nothing to move"
    if c.reference and c.before.midi:
        return "strip: MIDI decides" if from_highest(c) != from_highest(c, midi=False) else "strip: with MIDI"
    if c.reference:
        return "strip: the slots shown rise" if stated_reference(c) > c.before.reference else "strip: the slots shown stay"
    if c.before.midi:
        return "midi"
    if not blank_laid(c):
        return "off the layout"
    return "Logic's place"


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for path, sentence in GROWTH:
            with self.subTest(path=path):
                self.assertIn(flat(sentence), flat((ROOT / path).read_text()))


@_goldens.needs(DONORS, *GENERATED, FIFTEEN, MIDI, *MORE_MIDI, OFF_RULE, SHOWING_MORE, *LOGICS_INSTRUMENT,
                *REFERENCE_SAVES)
class TheGrowthIsWhatTheSentenceSaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = growth_cases()

    def test_every_grown_chain_moves_the_range_and_shows_what_the_sentence_says(self):
        for c in self.cases:
            if c.refusal is None and nothing_to_move(c):
                with self.subTest(c.name):
                    self.assertEqual((c.after.archives, c.after.shown, c.others_a), ((), shown_after(c), c.others_b))
            elif c.refusal is None:
                with self.subTest(c.name):
                    moved = stated_reference(c) - c.before.reference
                    self.assertEqual(c.others_a, kept_with_the_reference(c, moved))
                    self.assertEqual((c.after.reference, c.after.archives, c.after.shown),
                                     (stated_reference(c), tuple((o, k + moved) for o, k in c.before.archives),
                                      shown_after(c)))

    def test_under_a_strip_or_patch_the_range_rises_a_key_for_each_slot_more_the_mixer_shows(self):
        ran = [c for c in self.cases if c.refusal is None and c.reference and not c.before.midi]
        for c in ran:
            with self.subTest(c.name):
                self.assertEqual(c.after.reference - c.before.reference, max(0, c.after.shown - c.before.shown))
        self.assertLessEqual({0, 1, 2}, {c.after.shown - c.before.shown for c in ran})
        self.assertLessEqual({"add-plugin", "chains", "transplant"}, {c.writer for c in ran})

    def test_on_a_project_laid_out_as_a_blank_one_it_lands_where_logic_puts_it(self):
        for c in self.cases:
            if c.refusal is None and blank_laid(c) and not clear(c) and wanted_after(c) >= c.before.wanted:
                with self.subTest(c.name):
                    self.assertEqual(c.after.reference, c.kb.first + shown_after(c) + 1)

    def test_on_any_project_the_mixer_shows_fifteen_slots_at_most_once_a_slot_is_written(self):
        for c in self.cases:
            if c.refusal is None:
                with self.subTest(c.name):
                    self.assertLessEqual(c.after.shown, MOST_SHOWN)
        lowered = [c for c in self.cases if c.after and c.before.shown > MOST_SHOWN and c.after.shown == MOST_SHOWN]
        for strip, writer in itertools.product((True, False), ("add-plugin", "chains", "transplant")):
            with self.subTest(reference=strip, writer=writer):
                self.assertTrue(any(c.reference == strip and c.writer == writer for c in lowered))
        for strip in (True, False):
            with self.subTest(reference=strip, onto="a channel with slots"):
                self.assertTrue(any(c.reference == strip and c.writer == "add-plugin" and c.channel in c.last_b
                                    for c in lowered))

    def test_a_slot_past_the_fifteenth_is_refused_and_nothing_else(self):
        for c in self.cases:
            with self.subTest(c.name):
                self.assertEqual(c.refusal is not None, stated_refusal(c))

    def test_each_kind_of_project_and_writer_the_sentences_speak_of_is_met(self):
        """Both kinds of project and one with nothing to move, each term of the rule deciding a case, every writer,
        Logic 12 and 13.0, refusals on an audio and an `Inst` channel and by `chains`, slot 15 written by `chains` and
        `transplant` and an `Inst` channel's slot 16 by `chains`, a mixer showing sixteen brought to fifteen."""
        kinds = {kind(c) for c in self.cases}
        self.assertLessEqual({"refused", "midi", "off the layout", "Logic's place", "nothing to move",
                              "strip: MIDI decides", "strip: the slots shown rise", "strip: the slots shown stay"},
                             kinds)
        for fmt in (MEASURED_FORMAT, LOGIC_13_0):
            with self.subTest(format=fmt):
                self.assertLessEqual({"Logic's place", "off the layout", "refused", "strip: the slots shown rise"},
                                     {kind(c) for c in self.cases if c.fmt == fmt})
        grown = [c for c in self.cases if c.refusal is None and c.after.reference > c.before.reference]
        self.assertEqual({c.writer for c in grown}, {"add-plugin", "transplant", "chains"})
        self.assertLessEqual({0, 1, 2}, {c.after.reference - c.before.reference for c in self.cases
                                         if kind(c) == "Logic's place"})
        written = [c for c in self.cases if c.refusal is None]
        for writer, inst in (("chains", False), ("chains", True), ("transplant", False)):
            with self.subTest(writer=writer, last_slot=MOST_SHOWN + inst):
                self.assertTrue(any(c.writer == writer and c.channel.startswith("Inst ") == inst
                                    and c.end - c.kb.first + 1 == MOST_SHOWN + inst for c in written))
        refused = [c for c in self.cases if c.refusal]
        self.assertTrue(any(c.channel.startswith("Inst ") for c in refused))
        self.assertTrue(any(c.channel.startswith("Audio ") for c in refused))
        self.assertTrue(any(c.writer == "chains" for c in refused))
        self.assertTrue(any(c.before.shown > MOST_SHOWN and c.after.shown == MOST_SHOWN for c in self.cases if c.after))
        self.assertTrue(any(nothing_to_move(c) and c.before.shown > MOST_SHOWN and c.after.shown == MOST_SHOWN
                            for c in self.cases if c.after))
        plain = [c for c in self.cases if c.refusal is None and not c.reference and not c.midi_held
                 and not nothing_to_move(c)]
        terms = [(shown_after(c) - shown_before(c), c.kb.first + shown_after(c) + 1 - c.before.reference, clear(c))
                 for c in plain]
        for i in range(3):
            with self.subTest(term=i):
                self.assertTrue(any(t[i] > 0 and t[i] > max(t[j] for j in range(3) if j != i) for t in terms))
        held = [c for c in self.cases if c.refusal is None and c.midi_held]
        self.assertTrue(any(shown_after(c) - shown_before(c) > c.after.reference - c.before.reference for c in held))
        self.assertTrue(any(c.before.shown > MOST_SHOWN and from_shown(c) == c.before.reference for c in plain))


if __name__ == "__main__":
    unittest.main()
