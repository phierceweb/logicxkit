"""iZotope's zlib-over-JSON state: the header, the typed document, its parameters by module, the
module chain and each module's switch."""

import base64
import struct
import unittest
import zlib

from logicxkit.au.services.izotope import (IzotopeError, bypassed, chain, dsp_values, modules, pack_izotope,
                                           parse_izotope)

NECTAR, OZONE, NCTR, ZMR1 = 0x006884FC, 0x00688ADE, 0x006805F2, 0x0088E5B0


def doc(chain_element: str | None = None, names: list[str] | None = None, extra: int = 0, **modules) -> dict:
    elements = {name: {"Type": "Dictionary", "Value": {
        k: {"Type": "Float" if isinstance(v, float) else "Bool" if isinstance(v, bool) else "UInt", "Value": v}
        for k, v in params.items()}} for name, params in modules.items()}
    if chain_element:
        buf = b"".join((bytes([extra]) if chain_element == "ElementChain" else b"") + struct.pack("<I", len(n)) + n.encode()
                       for n in names or [])
        elements[chain_element] = {"Type": "Dictionary", "Value": {
            "Element Name": {"Type": "String", "Value": chain_element},
            "Extra Bytes": {"Type": "Base64", "Value": base64.b64encode(buf).decode()},
            "Param Version": {"Type": "UInt", "Value": 0}}}
    return {"DSP State": {"Type": "Dictionary", "Value": {"DSP Elements": {"Type": "Dictionary", "Value": elements}}},
            "Major Version": {"Type": "UInt", "Value": 5}}


class IzotopeStateTest(unittest.TestCase):
    def test_a_packed_document_reads_back_by_module_and_parameter(self):
        d = doc(**{"Dynamics 0": {"Band 0 Comp Threshold": -18.5, "Band 0 Comp Ratio": 4.0, "Bypass": False},
                   "Dynamic EQ": {"Band 1 Frequency": 250.0, "Band 1 Shape": 0}})
        blob = pack_izotope(d)
        self.assertEqual(blob[:4].hex(), "83fb8000")
        self.assertEqual(struct.unpack_from("<I", blob, 8)[0], len(blob) - 12)
        values = dsp_values(parse_izotope(blob))
        self.assertEqual(values["Dynamics 0/Band 0 Comp Threshold"], -18.5)
        self.assertEqual((values["Dynamics 0/Bypass"], values["Dynamic EQ/Band 1 Shape"]), (False, 0))
        self.assertEqual(len(values), 5)

    def test_every_products_header_word_is_read(self):
        for product, version in ((NECTAR, 1), (OZONE, 4), (NCTR, 1), (ZMR1, 0)):
            with self.subTest(hex(product)):
                d = doc(**{"Compressor 0": {"Ratio": 4.0, "BYPASS": False}})
                self.assertEqual(dsp_values(parse_izotope(pack_izotope(d, version, product)))["Compressor 0/Ratio"], 4.0)

    def test_other_blobs_are_refused(self):
        good = pack_izotope(doc(**{"EQ 0": {"BYPASS": False}}), 1, NECTAR)
        rest = good[16:]
        cases = {
            "zeros": b"\x00" * 40,
            "short": good[:12],
            "a wrong length": good[:8] + struct.pack("<I", len(good) - 11) + good[12:],
            "a wrong plain length": good[:12] + struct.pack("<I", len(zlib.decompress(rest)) + 1) + rest,
            "truncated": good[:8] + struct.pack("<I", len(good) - 22) + good[12:-10],
            "not zlib": good[:8] + struct.pack("<II", 9, 5) + b"nope!",
            "no DSP State": self._packed(b'{"Major Version": 1}'),
            "not JSON": self._packed(b"\xff\xfe not json"),
        }
        for name, blob in cases.items():
            with self.subTest(name), self.assertRaises(IzotopeError):
                parse_izotope(blob)

    @staticmethod
    def _packed(raw: bytes) -> bytes:
        packed = zlib.compress(raw)
        return struct.pack("<IIII", NECTAR, 1, len(packed) + 4, len(raw)) + packed


class ChainTest(unittest.TestCase):
    def test_the_chain_in_the_plugins_order(self):
        names = ["Gate", "EQ 0", "Compressor 0", "EQ 1"]
        self.assertEqual(chain(doc("Element Chain", names)), names)

    def test_ozones_chain_carries_a_byte_ahead_of_each_name(self):
        self.assertEqual(chain(doc("ElementChain", ["Equalizer", "Maximizer"])), ["Equalizer", "Maximizer"])
        with self.assertRaises(IzotopeError):
            chain(doc("ElementChain", ["Equalizer"], extra=2))

    def test_a_state_with_no_chain(self):
        self.assertIsNone(chain(doc(**{"Transient Shaper": {"Bypass": False}})))

    def test_a_fresh_instances_chain_names_nothing(self):
        d = doc("Element Chain", ["Dynamics 0"])
        d["DSP State"]["Value"]["DSP Elements"]["Value"]["Element Chain"]["Value"]["Extra Bytes"]["Value"] = "2w=="
        self.assertIsNone(chain(d))

    def test_a_chain_cut_short_is_refused(self):
        d = doc("Element Chain", ["Compressor 0"])
        node = d["DSP State"]["Value"]["DSP Elements"]["Value"]["Element Chain"]["Value"]["Extra Bytes"]
        node["Value"] = base64.b64encode(base64.b64decode(node["Value"])[:-2]).decode()
        with self.assertRaises(IzotopeError):
            chain(d)

    def test_either_spelling_of_the_switch(self):
        values = {"EQ 0/BYPASS": True, "Dynamics 0/Bypass": False, "Gate Expander/Bypass": True}
        self.assertEqual([bypassed(values, m) for m in ("EQ 0", "Dynamics 0", "Gate Expander", "Delay")],
                         [True, False, True, False])


class ModulesTest(unittest.TestCase):
    def test_in_the_chain_and_not_bypassed_is_on(self):
        d = doc("Element Chain", ["Gate", "EQ 0", "Compressor 0"],
                Gate={"BYPASS": True, "THRESHOLD": -40.0}, **{"EQ 0": {"BYPASS": False, "WET_MIX": 100.0},
                                                              "Compressor 0": {"BYPASS": False, "Ratio": 4.0},
                                                              "Compressor 1": {"BYPASS": False, "Ratio": 2.5}})
        got = [(m["module"], m["on"]) for m in modules(d)]
        self.assertEqual(got, [("Gate", False), ("EQ 0", True), ("Compressor 0", True)])     # Compressor 1: in no chain

    def test_an_eq_keeps_its_enabled_bands_alone(self):
        eq = {"BYPASS": False, "WET_MIX": 85.0, "Element Name": "EQ 1", "Param Version": 0,
              "Band 1 Enable": False, "Band 1 Frequency": 100.0, "Band 2 Enable": True, "Band 2 Frequency": 2000.0,
              "Band 2 Shape": 0, "Aux: Band 2 Enable": False, "Aux: Band 2 Frequency": 900.0}
        (module,) = modules(doc("Element Chain", ["EQ 1"], **{"EQ 1": eq}))
        self.assertEqual(module["values"], {"WET_MIX": 85.0, "Band 2 Enable": True, "Band 2 Frequency": 2000.0,
                                            "Band 2 Shape": 0})

    def test_a_chain_name_that_differs_from_its_element(self):
        d = doc("Element Chain", ["Hybrid Dynamic EQ"], **{"Dynamic EQ": {"Bypass": True, "Gain Scale": 1.0}})
        self.assertEqual(modules(d), [{"module": "Hybrid Dynamic EQ", "on": False, "values": {"Gain Scale": 1.0}}])

    def test_a_chain_name_with_a_slash_keeps_its_values(self):
        d = doc("Element Chain", ["Width/Pan"], **{"Width/Pan": {"Bypass": False, "Stereo Pan": 0.25}})
        self.assertEqual(modules(d), [{"module": "Width/Pan", "on": True, "values": {"Stereo Pan": 0.25}}])

    def test_without_a_chain_every_element_that_holds_a_setting(self):
        d = doc(**{"Transient Shaper": {"Bypass": False, "Band 1 Attack": 3.0},
                   "Preset State": {"Element Name": "Preset State", "Param Version": 0},
                   "Global": {"Mono": True},
                   "Spectrum": {"Bins": [1.0, 2.0]},
                   "Analyser": {"State": {"Peak": 0.5}},
                   "Width/Pan": {"Stereo Pan": 0.25, "Pan Law": 1},
                   "Demasking EQ": {"Bypass": True}})
        self.assertEqual(modules(d), [
            {"module": "Transient Shaper", "on": True, "values": {"Band 1 Attack": 3.0}},
            {"module": "Global", "on": True, "values": {"Mono": True}},
            {"module": "Width/Pan", "on": True, "values": {"Stereo Pan": 0.25, "Pan Law": 1}},
            {"module": "Demasking EQ", "on": False, "values": {}}])

if __name__ == "__main__":
    unittest.main()
