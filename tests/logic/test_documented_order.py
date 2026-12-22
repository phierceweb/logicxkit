"""The rule `docs/commands.md` and the CHANGELOG state for the order of the plug-ins `tracking-chains` makes from one
plug-in carrying several families. The sentence is held here word for word beside the rule it states, written from
the sentence alone, and the rule is run through what `tracking-chains` makes the plug-ins from (`live_families`)
over generated Nectar 4 and Neutron 5 states: every order of their carried modules among others, each module on,
switched off or left out of the chain, and states that keep no chain."""

import itertools
import unittest
from pathlib import Path

from logic import test_translate
from logic.test_translate import MAPS
from logic.test_translate_nectar import COMP, NECTAR_WORD, NEUTRON_WORD, bands, slot

from logicxkit.logic._tracking_chains_cmd import live_families

ROOT = Path(__file__).resolve().parents[2]
SENTENCE = ("A plug-in carrying several families becomes one of Logic's own per module that is on — not switched off, "
            "and in the plug-in's chain when its state keeps one — made in the order its chain runs them, or eq, gate, "
            "compressor, multiband when its state keeps no chain.")
WHERE = ("docs/commands.md", "CHANGELOG.md")
FAMILY_ORDER = ("eq", "gate", "compressor", "multiband")
NECTAR = {"EQ 0": "eq", "Compressor 0": "compressor", "EQ 1": "eq"}
NEUTRON = {"Dynamic EQ": "eq", "Gate Expander": "gate", "Dynamics 0": "compressor"}
NEUTRON_CHAIN_NAME = {"Dynamic EQ": "Hybrid Dynamic EQ"}


def _rule(carried: dict[str, str], chain: tuple[str, ...] | None, off: set[str]) -> list[str]:
    """The modules the sentence says become plug-ins, in the order it says."""
    if chain is None:
        live = [m for m in carried if m not in off]
        return sorted(live, key=lambda m: FAMILY_ORDER.index(carried[m]))
    return [m for m in chain if m in carried and m not in off]


def _made(payload: bytes) -> list[str]:
    return [m.raw["modules"][0] for m in live_families(payload, MAPS)]


def _nectar(chain, off) -> bytes:
    modules = {"Gate": {"BYPASS": True}, "Reverb": {"BYPASS": False},
               "EQ 0": bands((1, 200.0, -2.0, 1.0), off="EQ 0" in off),
               "EQ 1": bands((0, 3000.0, 2.0, 1.0), off="EQ 1" in off),
               "Compressor 0": {**COMP, "BYPASS": "Compressor 0" in off}}
    return slot("NctZ", NECTAR_WORD, chain, modules, "aumf")


def _neutron(chain, off) -> bytes:
    t = test_translate.NeutronTest
    modules = {"Dynamics 0": {**t.COMP, "Bypass": "Dynamics 0" in off}, "Dynamics 1": {**t.COMP, "Bypass": True},
               "Gate Expander": {**t.GATE, "Bypass": "Gate Expander" in off},
               "Dynamic EQ": {**t.EQ, "Bypass": "Dynamic EQ" in off}, "Sculptor": {"Bypass": False}}
    named = None if chain is None else tuple(NEUTRON_CHAIN_NAME.get(m, m) for m in chain)
    return slot("ZNN5", NEUTRON_WORD, named, modules)


def _cases(carried: dict[str, str], other: str):
    """Every chain over the carried modules and one other, each carried module in it or not, on or off; and no chain."""
    mods = list(carried)
    for n in range(len(mods) + 1):
        for kept in itertools.combinations(mods, n):
            for chain in itertools.permutations([*kept, other]):
                for k in range(len(mods) + 1):
                    for off in itertools.combinations(mods, k):
                        yield chain, set(off)
    for k in range(len(mods) + 1):
        for off in itertools.combinations(mods, k):
            yield None, set(off)


class SentenceTest(unittest.TestCase):
    def test_the_sentence_is_where_it_says(self):
        for doc in WHERE:
            text = " ".join((ROOT / doc).read_text().split())
            self.assertIn(SENTENCE, text, doc)


class RuleTest(unittest.TestCase):
    def _hold(self, carried, other, build):
        for chain, off in _cases(carried, other):
            with self.subTest(chain=chain, off=sorted(off)):
                self.assertEqual(_made(build(chain, off)), _rule(carried, chain, off))

    def test_nectar(self):
        self._hold(NECTAR, "Reverb", _nectar)

    def test_neutron(self):
        self._hold(NEUTRON, "Sculptor", _neutron)


if __name__ == "__main__":
    unittest.main()
