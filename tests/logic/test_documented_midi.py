"""The rule `docs/commands.md` and the CHANGELOG state for a slot that would reach one of a channel's MIDI effects. Each
sentence is held here word for word beside the rule it states, written from the sentence alone, and the rule is run
over every write the sentence speaks of on Logic's saves carrying MIDI effects — one under the reference and three
reaching further down, an instrument channel with and without audio effects: appends, inserts at every slot, chain
plans as `chains` writes them and transplants. Where a write is refused is read from the input alone: the channel's
MIDI effects (their records' kind word) and the slot the write names."""

import re
import struct
import unittest
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import _goldens
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.insert import insert_slots
from logicxkit.logic.services.mixer.slot_identity import KIND_AT, MIDI_KIND
from logicxkit.logic.services.mixer.slots import property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, transplant
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = [("docs/commands.md",
              "A slot that would reach one of the channel's MIDI effects is refused where that MIDI effect sits "
              "more than two keys under the reference; nearer, it moves up with the reference — `chains` and "
              "`transplant` too."),
             ("CHANGELOG.md",
              "`add-plugin`, `chains` and `transplant` refuse a slot that would reach one of the channel's MIDI "
              "effects where that MIDI effect does not move with the reference, instead of writing over or dropping "
              "it.")]
DONORS = "inserts-native-all-logic"
MIDI_SAVES = ("instrument-fx-two-midi-logic-13-0-1", "instrument-fx-two-midi-one-audio-logic-13-0-1",
              "instrument-fx-three-midi-logic-13-0-1",
              "instrument-fx-two-midi-two-audio-resave-logic-13-0-1", "instrument-fx-arpeggiator-logic-13-0-1",
              "instrument-fx-midi-and-audio-logic-13-0-1")


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def midi_effects(data: bytes, owner: int) -> list[tuple[int, bytes]]:
    first, reference = slot_index_base(data), property_key_base(data)
    return sorted((r.key, r.raw[HEADER:]) for r in project_records(data)
                  if r.owner == owner and r.tag == b"UCuA" and first <= r.key < reference
                  and len(r.raw) - HEADER > KIND_AT + 2
                  and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND)


@dataclass
class Write:
    name: str
    reach: int                       # the last slot key the write names, read from the input and the edit
    reference: int
    midi_before: list[tuple[int, bytes]]
    midi_after: list[tuple[int, bytes]] | None     # None when refused
    slots_after: list[int] | None
    moved: int | None                # how far the reference moved
    refusal: str | None


def writes() -> list[Write]:
    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    out = []
    bases = []
    for key in MIDI_SAVES:
        saved = project_data(_goldens.path(key))
        bases.append((key, saved))
        bases.append((f"{key} with an effect", add_plugin(saved, owner_by_label(saved, "Inst 1"), donors[0])[0]))
    for key, base in bases:
        inst, audio = owner_by_label(base, "Inst 1"), owner_by_label(base, "Audio 1")
        first, reference = slot_index_base(base), property_key_base(base)
        last = max((r.key for r in channel_slots(base, inst)), default=first)
        effects = [r.key for r in channel_slots(base, inst)]
        cases = [("append", max(last + 1, first + 1), partial(add_plugin, base, inst, donors[5]))]
        for at in range(2, 7):
            k = first + at - 1
            cases.append((f"insert at {at}", last + 1 if k in effects else max(k, last),
                          partial(add_plugin, base, inst, donors[5], at=at)))
        for n in (1, 2, 3):
            plan = {inst: [(donors[i], first + 1 + i, None, None, None, (), None, False, None) for i in range(n)]}
            cases.append((f"chain of {n}", max(first + n, last if last > first + n else 0),
                          partial(insert_slots, base, plan)))
        for n in (1, 2):
            src = base
            for i in range(n):
                src, _ = add_plugin(src, audio, donors[i])
            cases.append((f"transplant of {n}", first + n,
                          partial(transplant, src, base, src_owner=audio, dst_owner=inst)))
        for name, reach, write in cases:
            before = midi_effects(base, inst)
            try:
                got = write()
            except ValueError as e:
                out.append(Write(f"{key}: {name}", reach, reference, before, None, None, None, str(e)))
                continue
            after = got[0] if isinstance(got, tuple) else got
            out.append(Write(f"{key}: {name}", reach, reference, before, midi_effects(after, inst),
                             [r.key for r in channel_slots(after, inst)], property_key_base(after) - reference, None))
    return out


def stated_refusal(w: Write) -> bool:
    """Refused where a MIDI effect more than two keys under the reference is reached."""
    far = [k for k, _ in w.midi_before if k < w.reference - 2]
    return bool(far) and w.reach >= min(far)


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for path, sentence in SENTENCES:
            with self.subTest(path=path):
                self.assertIn(flat(sentence), flat((ROOT / path).read_text()))


@_goldens.needs(DONORS, *MIDI_SAVES)
class AWriteReachingAMidiEffectIsWhatTheSentenceSaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.writes = writes()

    def test_a_write_is_refused_where_the_sentence_says_and_nowhere_else(self):
        for w in self.writes:
            with self.subTest(w.name):
                self.assertEqual(w.refusal is not None, stated_refusal(w))
                if w.refusal is not None:
                    self.assertIn("MIDI effects", w.refusal)

    def test_a_write_written_keeps_every_midi_effect_past_its_slots(self):
        """Nearer the reference the MIDI effects move up with it: each keeps its bytes, moved by none or by the
        reference's move, and sits past every slot."""
        for w in self.writes:
            if w.refusal is None:
                with self.subTest(w.name):
                    self.assertEqual([b for _, b in w.midi_after], [b for _, b in w.midi_before])
                    moved = [k + (w.moved if k >= w.reference - 2 else 0) for k, _ in w.midi_before]
                    self.assertEqual([k for k, _ in w.midi_after], moved)
                    if w.midi_after and w.slots_after:
                        self.assertLess(max(w.slots_after), min(k for k, _ in w.midi_after))

    def test_each_kind_of_write_is_met(self):
        refused = {w.name.split(": ")[1].split(" ")[0] for w in self.writes if w.refusal}
        self.assertEqual(refused, {"append", "insert", "chain", "transplant"})
        self.assertTrue(any(w.refusal is None and w.moved and w.midi_before for w in self.writes))
        self.assertTrue(any(w.refusal is None and any(k < w.reference - 2 for k, _ in w.midi_before)
                            for w in self.writes))


if __name__ == "__main__":
    unittest.main()
