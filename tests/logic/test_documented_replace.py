"""The rule `docs/commands.md` and the CHANGELOG state for where a replacement leaves the channel's other
plug-ins. Each sentence is held here word for word beside the rule it states, written from the sentence alone,
and the rule is run against `replace_slot` over generated chains: every choice of occupied slots among four on an
audio channel and on an `Inst` channel's effect slots, Logic 12 and 13.0 projects, each occupied slot replaced;
then once through each command that replaces, on a chain with an empty slot after the replaced one. A mono audio
channel's Mono → Stereo plug-in has its own sentences, in `test_documented_chain_width.py`."""

import itertools
import re
import tempfile
import unittest
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import _goldens
from _cli import data as bundle_data, written
from logicxkit.logic._add_plugin_cmd import _offsets, _pick
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.mixer import channel_formats
from logicxkit.logic.services.mixer.plugin_library import load_library
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, slot_class_version
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = [("docs/commands.md",
              "And `replace-plugin --at N --plugin NAME` puts another plug-in in its place, and every other plug-in "
              "on the channel stays in the slot it was in."),
             ("CHANGELOG.md",
              "`replace-plugin`, `swap-plugin` and `tracking-chains` leave every other plug-in on the channel in the "
              "slot it was in when the slot after the replaced one is empty.")]
DONORS = "inserts-native-all-logic"                    # Audio 1 holds eight of Logic's effects
# project -> (the channel, its first effect slot)
GENERATED = {"tracks-two-audio-logic": ("Audio 1", 1), "tracks-two-audio-13-0-logic": ("Audio 1", 1),
             "tracks-instrument-logic": ("Inst 1", 2), "tracks-instrument-13-0-logic": ("Inst 1", 2)}
DIALLED = "write-proc-resave-logic-13-0"               # Audio 2: two of Logic's effects, then a Pro-C 2 in slot 3


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def held(data: bytes, owner: int) -> dict[int, bytes]:
    """The channel's plug-ins by mixer slot."""
    first = slot_index_base(data)
    return {r.key - first + 1: r.raw for r in channel_slots(data, owner)}


@dataclass
class Case:
    name: str
    at: int
    before: dict[int, bytes]
    after: dict[int, bytes]

    @property
    def kind(self) -> str:
        later = [s for s in self.before if s > self.at]
        if not later:
            return "the last of its chain"
        return "a plug-in right after" if self.at + 1 in later else "an empty slot after, a plug-in past it"


def cases() -> list[Case]:
    source = project_data(_goldens.path(DONORS))
    effects = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    library = [PACKAGED / "donors"]
    donors = load_library(library)
    out = []
    for key, (label, low) in GENERATED.items():
        blank = project_data(_goldens.path(key))
        owner = owner_by_label(blank, label)
        new = _pick(donors, "Limiter", channel_formats(blank).get(owner), slot_class_version(blank))
        for n in range(1, 5):
            for chosen in itertools.combinations(range(low, low + 4), n):
                data = blank
                for k, slot in enumerate(chosen):
                    data, _ = add_plugin(data, owner, effects[k], at=slot)
                for at in chosen:
                    after, _lines = replace_slot(data, owner, at, new, id_offsets=_offsets(data, new, library))
                    out.append(Case(f"{key} {label} slots {chosen} at {at}", at, held(data, owner), held(after, owner)))
    return out


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(name):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


@_goldens.needs(DONORS, *GENERATED)
class EveryOtherPlugInStaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases()

    def test_every_other_plug_in_is_in_the_slot_it_was_in(self):
        for c in self.cases:
            with self.subTest(c.name):
                self.assertEqual({s: raw for s, raw in c.after.items() if s != c.at},
                                 {s: raw for s, raw in c.before.items() if s != c.at})
                self.assertNotEqual(c.after.get(c.at), c.before[c.at])
                self.assertIsNotNone(c.after.get(c.at))

    def test_each_kind_of_chain_the_sentences_speak_of_is_met(self):
        kinds = Counter(c.kind for c in self.cases)
        self.assertEqual(set(kinds), {"the last of its chain", "a plug-in right after", "an empty slot after, a plug-in past it"})
        self.assertGreaterEqual(min(kinds.values()), 20, kinds)


@_goldens.needs(DIALLED)
class EachCommandThatReplacesTest(unittest.TestCase):
    """A Gain put in slot 5 leaves slot 4 empty after the Pro-C 2 in slot 3."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.gapped = written(self, "add-plugin", DIALLED, "--channel", "Audio 2", "--at", 5, "--plugin", "Gain",
                              out=Path(self.tmp.name) / "gapped")

    def after(self, command: str, *rest) -> tuple[dict[int, bytes], dict[int, bytes]]:
        dest = written(self, command, self.gapped, *rest, out=Path(self.tmp.name) / command)
        before, after = bundle_data(self.gapped), bundle_data(dest)
        return held(before, owner_by_label(before, "Audio 2")), held(after, owner_by_label(after, "Audio 2"))

    def test_replace_plugin(self):
        before, after = self.after("replace-plugin", "--channel", "Audio 2", "--at", 3, "--plugin", "Compressor")
        self.assertEqual((sorted(before), sorted(after)), ([1, 2, 3, 5], [1, 2, 3, 5]))
        self.assertEqual([after[s] for s in (1, 2, 5)], [before[s] for s in (1, 2, 5)])

    def test_swap_plugin(self):
        before, after = self.after("swap-plugin", "--from", "Pro-C 2", "--to", "Compressor")
        self.assertEqual((sorted(before), sorted(after)), ([1, 2, 3, 5], [1, 2, 3, 5]))
        self.assertEqual([after[s] for s in (1, 2, 5)], [before[s] for s in (1, 2, 5)])

    def test_tracking_chains(self):
        before, after = self.after("tracking-chains")
        self.assertEqual((sorted(before), sorted(after)), ([1, 2, 3, 5], [1, 2, 3, 5]))
        self.assertEqual([after[s] for s in (1, 2, 5)], [before[s] for s in (1, 2, 5)])


if __name__ == "__main__":
    unittest.main()
