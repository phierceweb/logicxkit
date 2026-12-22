"""The rules `docs/commands.md` and the CHANGELOG state for what a crossing out of a Neutron 5 or a Nectar 4 names as not
carried and does with a Nectar 4 EQ's mix. Each sentence is held here word for word beside the rule it states, written
from the sentence alone, and the rule is run through the carry `replace-plugin --translate` and `tracking-chains` make
(`translation_of` into each of Logic's own, `live_families` for the plug-ins made from one slot, then
`left_behind_note`) over generated states: every chain over the carried modules and one other, each carried module in
it or not, on or off, in two orders."""

import itertools
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from logic.test_documented_order import NEUTRON_CHAIN_NAME, _nectar, _neutron
from logic.test_translate import MAPS, native_payload
from logic.test_translate_nectar import CHANNEL_EQ, EQ0_MAP, EQ1_MAP, bands, nectar

from logicxkit.logic._plugin_settings import left_behind_note, translation_of
from logicxkit.logic._tracking_chains_cmd import live_families
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.translate.translate import read_settings
from logicxkit.logic.services.translate.translate_plan import plan

ROOT = Path(__file__).resolve().parents[2]
NOT_CARRIED = ("When `replace-plugin --translate` or `tracking-chains` makes Logic's own from a Neutron 5 or a Nectar 4 "
               "whose state keeps a chain, its modules that are on and that none of those plug-ins carries are named as "
               "not carried.")
MIX = "A Nectar 4 EQ's mix under 100 % is reported when it crosses into a Channel EQ, its bands carried at full strength."
WHERE = {NOT_CARRIED: ("docs/commands.md", "CHANGELOG.md"), MIX: ("docs/commands.md", "CHANGELOG.md")}
PLUGINS = {"Nectar 4": ({"EQ 0": "eq", "Compressor 0": "compressor", "EQ 1": "eq"}, "Reverb", _nectar),
           "Neutron 5": ({"Dynamic EQ": "eq", "Gate Expander": "gate", "Dynamics 0": "compressor"}, "Sculptor", _neutron)}
NATIVES = {"eq": SimpleNamespace(raw=bytes(HEADER) + native_payload([0.0] * 120, 236), label="Channel EQ"),
           "compressor": SimpleNamespace(raw=bytes(HEADER) + native_payload([0.0] * 29, 154), label="Compressor"),
           "gate": SimpleNamespace(raw=bytes(HEADER) + native_payload([0.0] * 20, 179), label="Noise Gate")}


def _cases(carried: dict[str, str], other: str, orders: bool = True):
    """Every set of the carried modules in the chain, forward and reversed, the other module first or last, each
    carried module on or off; without ``orders``, forward and the other last."""
    mods = list(carried)
    for n in range(len(mods) + 1):
        for kept in itertools.combinations(mods, n):
            for order in {kept, kept[::-1]} if orders else {kept}:
                for chain in ((other, *order), (*order, other)) if orders else ((*order, other),):
                    for k in range(len(mods) + 1):
                        for off in itertools.combinations(mods, k):
                            yield chain, set(off)


def _on(chain: tuple[str, ...], off: set[str]) -> list[str]:
    """The modules the sentence calls on: in the chain, the generated ones not switched off (the other is on)."""
    return [m for m in chain if m not in off]


def _named(lines: list[str], plugin: str) -> list[str]:
    if not lines:
        return []
    (line,) = lines
    return re.match(rf"^{re.escape(plugin)}'s (.*): on, not carried$", line).group(1).split(", ")


def _chain_name(plugin: str, module: str) -> str:
    return NEUTRON_CHAIN_NAME.get(module, module) if plugin == "Neutron 5" else module


class SentenceTest(unittest.TestCase):
    def test_each_sentence_is_where_it_says(self):
        for sentence, docs in WHERE.items():
            for doc in docs:
                text = " ".join((ROOT / doc).read_text().split())
                self.assertIn(sentence, text, doc)


class NotCarriedTest(unittest.TestCase):
    def test_tracking_chains(self):
        n = 0
        for plugin, (carried, other, build) in PLUGINS.items():
            for chain, off in _cases(carried, other):
                payload = build(chain, off)
                families = live_families(payload, MAPS)
                if not families:
                    continue
                made = {m for f in families for m in f.raw.get("modules") or []}
                on = _on(chain, off)
                with self.subTest(plugin=plugin, chain=chain, off=sorted(off)):
                    named = _named(left_behind_note(payload, families[0], made), plugin)
                    self.assertEqual(named, [_chain_name(plugin, m) for m in on if m not in made])
                    n += 1
        self.assertGreater(n, 200)

    def test_replace_plugin_into_each_of_logics_own(self):
        n = 0
        for plugin, (carried, other, build) in PLUGINS.items():
            for chain, off in _cases(carried, other, orders=False):
                payload = build(chain, off)
                on = _on(chain, off)
                for family, donor in NATIVES.items():
                    try:
                        out = translation_of(payload, donor)
                    except ValueError:
                        self.assertNotIn(family, carried.values())
                        continue
                    named = _named(left_behind_note(payload, out.source), plugin)
                    with self.subTest(plugin=plugin, chain=chain, off=sorted(off), into=donor.label):
                        crossed = set(out.source.raw["modules"])
                        self.assertEqual({carried[m] for m in crossed if m in carried}, {family})
                        self.assertEqual(named, [_chain_name(plugin, m) for m in on if m not in crossed])
                        n += 1
        self.assertGreater(n, 200)


class MixTest(unittest.TestCase):
    MIXES = (0.0, 12.5, 85.0, 99.9, 100.0)
    ROWS = ((0, 3000.0, 2.0, 1.0), (1, 200.0, -2.5, 1.2), (0, 9000.0, -1.0, 0.8))

    def test_each_eq_at_each_mix(self):
        for which, source in (("EQ 0", EQ0_MAP), ("EQ 1", EQ1_MAP)):
            for mix, k in itertools.product(self.MIXES, range(1, len(self.ROWS) + 1)):
                eq = bands(*self.ROWS[:k], mix=mix)
                payload = nectar(**{"eq0" if which == "EQ 0" else "eq1": eq})
                full = plan(read_settings(nectar(**{"eq0" if which == "EQ 0" else "eq1": bands(*self.ROWS[:k])}),
                                          source), CHANNEL_EQ)
                got = plan(read_settings(payload, source), CHANNEL_EQ)
                with self.subTest(eq=which, mix=mix, bands=k):
                    self.assertEqual(got.values, full.values)
                    self.assertEqual([b.label() for b in got.bands], [b.label() for b in full.bands])
                    extra = [x for x in got.notes if x not in full.notes]
                    self.assertEqual(len(extra), 1 if mix < 100 else 0, got.notes)
                    self.assertEqual(len(full.notes), len(got.notes) - len(extra))


if __name__ == "__main__":
    unittest.main()
