"""The line naming an iZotope plug-in's modules that are on and not carried, as `tracking-chains` and
`replace-plugin --translate` and `swap-plugin` print it on Logic's own saves: every module the save holds on, in its
chain's order and under the chain's names, less the ones the command carries — for `tracking-chains`, all the plug-in's
natives are made from; for `replace-plugin` and `swap-plugin`, the module that crosses into each target. Neutron 5's
chain names its EQ `Hybrid Dynamic EQ`, its element `Dynamic EQ`. A state that keeps no chain gets no line."""

import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import run

NECTAR, OZONE = "translate-nectar-13-0-1-logic", "translate-ozone-13-0-1-logic"
NEUTRON = "translate-neutron-order-13-0-1-logic"
FRESH = "neutron-base"                           # a fresh Neutron 5: its chain names nothing
CHAINS_CARRY = {NECTAR: ("EQ 0", "Compressor 0", "EQ 1"), OZONE: ("Maximizer",),
                NEUTRON: ("Dynamics 0", "Hybrid Dynamic EQ")}
PLUGIN = {NECTAR: "Nectar 4", OZONE: "Ozone 11", NEUTRON: "Neutron 5"}
TARGETS = ("Compressor", "Channel EQ", "Noise Gate", "Limiter")
# the module the map of each target's family reads, by the plans; a target missing has no map of its family
ONE_MAP = {NECTAR: ("Nectar 4", {"Compressor": "Compressor 0", "Channel EQ": "EQ 0"}),
           OZONE: ("Ozone 11", {"Limiter": "Maximizer"}),
           NEUTRON: ("Neutron 5", {"Compressor": "Dynamics 0", "Channel EQ": "Hybrid Dynamic EQ", "Noise Gate": "Gate Expander"}),
           FRESH: ("Neutron 5", {"Compressor": "Dynamics 0", "Channel EQ": "Dynamic EQ", "Noise Gate": "Gate Expander"})}


def _expected(key: str, carried: tuple[str, ...]) -> list[str]:
    rest = [m for m in _goldens.entry(key)["facts"]["chain"] if m not in carried]
    return [f"{PLUGIN[key]}'s {', '.join(rest)}: on, not carried"] if rest else []


def _named(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip().endswith(": on, not carried")]


class LeftBehindTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def _tracking_chains(self, key):
        code, text = run("tracking-chains", _goldens.path(key), "--plan")
        self.assertEqual(code, 0, text)
        self.assertEqual(_named(text), _expected(key, CHAINS_CARRY[key]))

    @_goldens.needs(NECTAR)
    def test_tracking_chains_names_what_none_of_its_natives_carry_nectar(self):
        self._tracking_chains(NECTAR)

    @_goldens.needs(OZONE)
    def test_tracking_chains_names_what_none_of_its_natives_carry_ozone(self):
        self._tracking_chains(OZONE)

    @_goldens.needs(NEUTRON)
    def test_tracking_chains_names_nothing_when_its_natives_carry_every_module_neutron(self):
        self._tracking_chains(NEUTRON)

    @_goldens.needs(FRESH)
    def test_tracking_chains_names_nothing_for_a_state_that_keeps_no_chain(self):
        code, text = run("tracking-chains", _goldens.path(FRESH), "--plan")
        self.assertEqual(code, 0, text)
        self.assertIn("Neutron 5 -> ", text)
        self.assertEqual(_named(text), [])

    @_goldens.needs(NECTAR, OZONE, NEUTRON, FRESH)
    def test_replace_and_swap_name_all_but_the_module_that_crosses_into_each_target(self):
        for key, (plugin, crosses) in ONE_MAP.items():
            channel = _goldens.entry(key)["facts"].get("channel")      # slot 1 for all but FRESH, which only swap-plugin runs
            for target in TARGETS:
                for argv in (("replace-plugin", _goldens.path(key), "--channel", channel, "--at", "1", "--plugin", target,
                              "--translate"),
                             ("swap-plugin", _goldens.path(key), "--from", plugin, "--to", target)):
                    if key == FRESH and argv[0] == "replace-plugin":
                        continue
                    with self.subTest(key=key, target=target, command=argv[0]), tempfile.TemporaryDirectory() as out:
                        code, text = run(*argv, "--out", out)
                        if target not in crosses:
                            self.assertNotEqual(code, 0, text)
                            self.assertEqual(_named(text), [])
                            continue
                        self.assertEqual(code, 0, text)
                        expected = [] if key == FRESH else _expected(key, (crosses[target],))
                        self.assertEqual(_named(text), expected)

if __name__ == "__main__":
    unittest.main()
