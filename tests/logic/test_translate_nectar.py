"""Nectar 4 carried into Logic's own: its two EQs and its compressor read into the vocabulary, a module on when
it is not switched off and, where the state keeps a chain, in it, and the plug-ins `tracking-chains` makes from one slot in
the order the chain runs them."""

import base64
import plistlib
import struct
import unittest

from logic.test_translate import MAPS

from logicxkit.au.services.izotope import pack_izotope
from logicxkit.logic._tracking_chains_cmd import live_families
from logicxkit.logic.services.translate.translate import maps_for, read_settings
from logicxkit.logic.services.translate.translate_plan import plan

NECTAR_WORD = 0x006884FC
NEUTRON_WORD = 0x0080FB83
CODE = lambda s: int.from_bytes(s.encode(), "big")          # noqa: E731  OSType numbers, as Logic writes them
NECTAR = [m for m in MAPS if m.plugin == "Nectar 4"]
COMP_MAP = next(m for m in NECTAR if m.family == "compressor")
EQ0_MAP = next(m for m in NECTAR if m.raw.get("modules") == ["EQ 0"])
EQ1_MAP = next(m for m in NECTAR if m.raw.get("modules") == ["EQ 1"])
CHANNEL_EQ = next(m for m in MAPS if m.plugin == "Channel EQ")
COMPRESSOR = next(m for m in MAPS if m.plugin == "Compressor")
CHAIN = ("Gate", "EQ 0", "DeEsser", "Compressor 0", "EQ 1", "Delay", "Reverb")


def slot(subtype: str, word: int, chain, modules: dict[str, dict], kind: str = "aufx") -> bytes:
    """An iZotope slot payload: its typed JSON state, the chain as `Element Chain`'s names; Nectar 4 is a
    music effect (``aumf``)."""
    def typed(v):
        return {"Type": "Bool" if isinstance(v, bool) else "Float", "Value": float(v) if not isinstance(v, bool) else v}
    elements = {name: {"Type": "Dictionary", "Value": {k: typed(v) for k, v in params.items()}}
                for name, params in modules.items()}
    if chain is not None:
        names = b"".join(struct.pack("<I", len(n)) + n.encode() for n in chain)
        elements["Element Chain"] = {"Type": "Dictionary", "Value": {
            "Extra Bytes": {"Type": "Base64", "Value": base64.b64encode(names).decode()}}}
    doc = {"DSP State": {"Type": "Dictionary", "Value": {"DSP Elements": {"Type": "Dictionary", "Value": elements}}}}
    plist = plistlib.dumps({"type": CODE(kind), "subtype": CODE(subtype), "manufacturer": CODE("iZtp"), "version": 1,
                            "name": "Untitled", "data": pack_izotope(doc, 1, word)}, fmt=plistlib.FMT_XML)
    return bytes(180) + plist


def bands(*rows, mix=100.0, off=False) -> dict:
    """An EQ module: ``rows`` of (shape, frequency, gain, q), bands 1.. in order; the rest of the 24 disabled."""
    out = {"BYPASS": off, "WET_MIX": mix}
    for n in range(1, 25):
        shape, freq, gain, q = rows[n - 1] if n <= len(rows) else (0, 1000.0, 0.0, 1.0)
        out.update({f"Band {n} Enable": n <= len(rows), f"Band {n} Frequency": freq, f"Band {n} Gain": gain,
                    f"Band {n} Q": q, f"Band {n} Shape": shape, f"Band {n} is static (dynamics off)": True})
    return out


COMP = {"BYPASS": False, "Threshold": -18.5, "Ratio": 3.2, "Attack": 12.0, "Release": 140.0, "Gain": 2.0,
        "WET_MIX": 100.0, "Auto Gain Compensation": True, "RMS Detection": True, "Mode": 2.0}


def nectar(chain=CHAIN, eq0=None, eq1=None, comp=None, off=("Gate",)) -> bytes:
    modules = {name: {"BYPASS": name in off} for name in ("Gate", "DeEsser", "Delay", "Reverb", "Harmony")}
    modules["EQ 0"] = eq0 if eq0 is not None else bands((1, 200.0, -2.0, 1.2), (4, 80.0, 1.5, 0.7), (12, 20.0, 0.0, 0.7))
    modules["EQ 1"] = eq1 if eq1 is not None else bands((0, 3000.0, 2.0, 1.0), (0, 9000.0, 1.0, 0.8), mix=85.0)
    modules["Compressor 0"] = comp if comp is not None else COMP
    modules["Compressor 1"] = {**COMP, "Ratio": 9.0}                    # switched on, in no chain
    return slot("NctZ", NECTAR_WORD, chain, modules, "aumf")


class NectarMapsTest(unittest.TestCase):
    def test_three_maps(self):
        self.assertEqual(sorted((m.family, tuple(m.raw["modules"])) for m in maps_for(nectar(), MAPS)),
                         [("compressor", ("Compressor 0",)), ("eq", ("EQ 0",)), ("eq", ("EQ 1",))])

    def test_the_compressor(self):
        s = read_settings(nectar(), COMP_MAP)
        self.assertEqual(s.values, {"threshold": -18.5, "ratio": 3.2, "attack": 12.0, "release": 140.0, "make_up": 2.0,
                                    "mix": 100.0, "auto_gain": True})
        self.assertEqual((s.notes, s.bypassed), ([], False))

    def test_on_is_in_the_chain_and_not_switched_off(self):
        out_of_chain = nectar(chain=tuple(n for n in CHAIN if n != "Compressor 0"))
        s = read_settings(out_of_chain, COMP_MAP)
        self.assertEqual((s.notes, s.bypassed), (["Nectar 4's Compressor 0 is not in its chain: it is bypassed"], True))
        s = read_settings(nectar(comp={**COMP, "BYPASS": True}), COMP_MAP)
        self.assertEqual((s.notes, s.bypassed), (["Nectar 4's Compressor 0 is bypassed"], True))

    def test_the_eqs_shapes_and_mix(self):
        s = read_settings(nectar(), EQ0_MAP)
        self.assertEqual([(b.number, b.shape, b.frequency, b.gain) for b in s.bands],
                         [(1, "bell", 200.0, -2.0), (2, "low_shelf", 80.0, 1.5), (3, "low_cut", 20.0, 0.0)])
        self.assertEqual(s.mix, 100.0)
        s = read_settings(nectar(), EQ1_MAP)
        self.assertEqual([b.shape for b in s.bands], ["bell", "bell"])
        self.assertEqual(s.mix, 85.0)

    def test_every_shape_has_a_vocabulary_name(self):
        rows = [(i, 100.0 * (i + 1), 0.0, 1.0) for i in range(16)]
        got = [b.shape for b in read_settings(nectar(eq1=bands(*rows)), EQ1_MAP).bands]
        self.assertEqual(got, ["bell"] * 4 + ["low_shelf"] * 3 + ["high_shelf"] * 3 + ["high_cut"] * 2
                         + ["low_cut"] * 2 + ["low_shelf", "high_shelf"])

    def test_a_mix_under_100_is_reported_and_the_bands_carried_whole(self):
        p = plan(read_settings(nectar(), EQ1_MAP), CHANNEL_EQ)
        self.assertIn("Nectar 4's EQ 1 mix 85% has no analogue in Channel EQ: its bands are carried at full strength",
                      p.notes)
        self.assertFalse(any("mix" in n for n in plan(read_settings(nectar(), EQ0_MAP), CHANNEL_EQ).notes))

    def test_a_fifth_bell_finds_no_slot_and_is_reported(self):
        rows = [(0, f, 1.0, 1.0) for f in (200.0, 500.0, 1000.0, 2000.0, 5000.0)]
        p = plan(read_settings(nectar(eq1=bands(*rows)), EQ1_MAP), CHANNEL_EQ)
        self.assertTrue(any("5.00 kHz" in n or "5000" in n for n in p.notes), p.notes)

    def test_the_compressor_into_logics(self):
        p = plan(read_settings(nectar(), COMP_MAP), COMPRESSOR)
        self.assertEqual(p.values["Threshold"], -18.5)
        self.assertEqual(p.values["Ratio"], 3.2)


class OrderTest(unittest.TestCase):
    def test_nectar_makes_its_plug_ins_in_its_chains_order(self):
        self.assertEqual([m.raw["modules"][0] for m in live_families(nectar(), MAPS)], ["EQ 0", "Compressor 0", "EQ 1"])
        turned = ("Compressor 0", "EQ 1", "Gate", "EQ 0")
        self.assertEqual([m.raw["modules"][0] for m in live_families(nectar(chain=turned), MAPS)],
                         ["Compressor 0", "EQ 1", "EQ 0"])

    def test_a_module_off_or_out_of_the_chain_makes_nothing(self):
        self.assertEqual([m.raw["modules"][0] for m in live_families(nectar(eq1=bands(off=True)), MAPS)],
                         ["EQ 0", "Compressor 0"])
        self.assertEqual([m.raw["modules"][0] for m in live_families(nectar(chain=("EQ 1", "Compressor 0")), MAPS)],
                         ["EQ 1", "Compressor 0"])

    def test_neutron_follows_its_chain_and_without_one_keeps_eq_first(self):
        from test_translate import NeutronTest
        t = NeutronTest()
        modules = {"Dynamics 0": t.COMP, "Dynamics 1": {**t.COMP, "Bypass": True}, "Gate Expander": {**t.GATE, "Bypass": True},
                   "Dynamic EQ": t.EQ}
        chained = slot("ZNN5", NEUTRON_WORD, ("Dynamics 0", "Hybrid Dynamic EQ", "Sculptor"), modules)
        self.assertEqual([m.family for m in live_families(chained, MAPS)], ["compressor", "eq"])
        chained = slot("ZNN5", NEUTRON_WORD, ("Hybrid Dynamic EQ", "Sculptor", "Dynamics 0"), modules)
        self.assertEqual([m.family for m in live_families(chained, MAPS)], ["eq", "compressor"])
        self.assertEqual([m.family for m in live_families(slot("ZNN5", NEUTRON_WORD, None, modules), MAPS)],
                         ["eq", "compressor"])


if __name__ == "__main__":
    unittest.main()
