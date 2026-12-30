"""The rule `docs/commands.md` and the CHANGELOG state for where `transplant` puts a chain on an `Inst` channel. Each
sentence is held here word for word beside the rule it states, written from the sentence alone, and the rule is run
over every kind of destination the sentences speak of: an `Inst` channel holding its instrument, holding it and
effects, with the instrument removed, and an audio channel; sources an audio chain of one to three effects and an
`Inst` chain that carries its instrument; Logic 12 and 13.0 projects. A slot's plug-in is read from its own bytes
(`plugins.plugin_identity`), and slot 1's record from the input."""

import re
import unittest
from dataclasses import dataclass
from pathlib import Path

import _goldens
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.plugins import is_instrument_plugin, plugin_identity
from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, transplant
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.stream.validate import file_format
from logicxkit.logicx import project_data

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = [("docs/commands.md",
              "onto an `Inst` channel a chain with no instrument goes in from slot 2, and slot 1 keeps what it held"),
             ("CHANGELOG.md",
              "`transplant` onto an `Inst` channel keeps its instrument: a chain with no instrument goes in from "
              "slot 2.")]
DONORS = "inserts-native-all-logic"
PROJECTS = ("tracks-instrument-logic", "tracks-instrument-13-0-logic", "instrument-fx-chromaglow-logic-13-0-1",
            "instrument-es2-over-chromaglow-logic-13-0-1")


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@dataclass
class Move:
    name: str
    to_instrument_channel: bool
    source: list[tuple]              # (identity, an instrument) per source slot, in order
    slot1_before: bytes | None       # the destination's slot-1 payload, None when empty
    after: dict[int, tuple]          # slot -> (identity, payload) on the destination afterwards
    fmt: int


def slots_of(data: bytes, owner: int) -> dict[int, tuple]:
    first = slot_index_base(data)
    return {r.key - first + 1: (plugin_identity(r.raw[HEADER:]), r.raw[HEADER:]) for r in channel_slots(data, owner)}


def moves() -> list[Move]:
    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    out = []
    for key in PROJECTS:
        base = project_data(_goldens.path(key))
        inst, audio = owner_by_label(base, "Inst 1"), owner_by_label(base, "Audio 1")
        dests = {"as saved": base, "instrument removed": remove_plugin(base, inst, 1)[0],
                 "with one more effect": add_plugin(base, inst, donors[0])[0]}
        sources = {}
        for n in (1, 2, 3):
            data = base
            for k in range(n):
                data, _ = add_plugin(data, audio, donors[k])
            sources[f"Audio 1 with {n}"] = (data, audio)
        sources["Inst 1 with its instrument and an effect"] = (add_plugin(base, inst, donors[1])[0], inst)
        for dname, dst in dests.items():
            for sname, (src, owner) in sources.items():
                for target, label in ((inst, "Inst 1"), (audio, "Audio 1")):
                    carries = any(is_instrument_plugin(r.raw[HEADER:]) for r in channel_slots(src, owner))
                    if carries and label == "Audio 1":
                        continue                   # an instrument onto an audio channel is refused
                    try:
                        after, _ = transplant(src, dst, src_owner=owner, dst_owner=target)
                    except ValueError:
                        continue                   # a slot with no measured width for the channel: refused
                    first = slot_index_base(dst)
                    one = next((r.raw[HEADER:] for r in channel_slots(dst, target) if r.key == first), None)
                    out.append(Move(f"{key}: {sname} onto {label} {dname}", label == "Inst 1",
                                    [(plugin_identity(r.raw[HEADER:]), is_instrument_plugin(r.raw[HEADER:]))
                                     for r in channel_slots(src, owner)],
                                    one, slots_of(after, target), file_format(dst)))
    return out


def stated(m: Move) -> tuple[int, bool]:
    """Where the sentence says the chain goes in, and whether slot 1 keeps what it held."""
    after_slot1 = m.to_instrument_channel and not any(inst for _, inst in m.source)
    return (2, True) if after_slot1 else (1, False)


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for path, sentence in SENTENCES:
            with self.subTest(path=path):
                self.assertIn(flat(sentence), flat((ROOT / path).read_text()))


@_goldens.needs(DONORS, *PROJECTS)
class TheChainGoesWhereTheSentenceSaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.moves = moves()

    def test_every_transplant_puts_the_chain_where_the_sentence_says(self):
        for m in self.moves:
            with self.subTest(m.name):
                start, keeps = stated(m)
                got = [identity for slot, (identity, _) in sorted(m.after.items()) if slot >= start]
                self.assertEqual(got, [identity for identity, _ in m.source])
                if keeps:
                    self.assertEqual(m.after.get(1, (None, None))[1], m.slot1_before)

    def test_each_kind_of_destination_and_source_is_met(self):
        kinds = {(m.to_instrument_channel, any(i for _, i in m.source), m.slot1_before is not None, m.fmt)
                 for m in self.moves}
        for fmt in {m.fmt for m in self.moves}:
            with self.subTest(format=fmt):
                self.assertLessEqual({(True, False, True, fmt), (True, False, False, fmt), (True, True, True, fmt),
                                      (False, False, False, fmt)}, kinds)
        self.assertEqual(len({m.fmt for m in self.moves}), 2)


if __name__ == "__main__":
    unittest.main()
