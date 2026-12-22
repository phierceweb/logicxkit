"""A limiter carried into Logic's Limiter: TR5 Stealth Limiter's current snapshot and Ozone 11's
Maximizer read into the limiter vocabulary, planned onto the Limiter's grids, with the report."""

import base64
import plistlib
import struct
import unittest

from logic.test_translate import MAPS, native_payload

from logicxkit.au.services.izotope import pack_izotope
from logicxkit.logic.services.translate.translate import VOCABULARY, map_for, maps_for, read_settings
from logicxkit.logic.services.translate.translate_plan import plan

LIMITER = next(m for m in MAPS if m.plugin == "Limiter")
TR5 = next(m for m in MAPS if m.plugin == "TR5 Stealth Limiter")
OZONE = next(m for m in MAPS if m.plugin == "Ozone 11" and m.family == "limiter")
OZONE_WORD = 0x00688ADE
CODE = lambda s: int.from_bytes(s.encode(), "big")          # noqa: E731  OSType numbers, as Logic writes them


def stealth(gain=("2.0", "2.0"), level=("0.0", "0.0"), current="1", bypass="0", root="Session") -> bytes:
    """A TR5 Stealth Limiter slot payload: its plain-XML session, the current snapshot set apart."""
    slots = "".join(
        f'<Slot Bypass="{bypass if str(i) == current else "0"}" Model="m" SnapshotID="{i}">'
        f'<Module ChannelMode="0" Dithering="Off" InfrasonicFilter="Off" '
        f'InputGainL="{gain[0] if str(i) == current else "9.0"}" InputGainR="{gain[1] if str(i) == current else "9.0"}" '
        f'Mode="Mode4" OutputLevelL="{level[0] if str(i) == current else "-9.0"}" '
        f'OutputLevelR="{level[1] if str(i) == current else "-9.0"}" Oversampling="4X" UnityGainMonitor="Off"/></Slot>'
        for i in range(4))
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>\r\n\r\n<{root} CurrentPreset="" CurrentSnapshot="{current}">'
           f'{slots}<GuiScale ScaleRatioWidth="1" ScaleRatioHeight="1"/></{root}>\r\n').encode()
    plist = plistlib.dumps({"type": CODE("aufx"), "subtype": CODE("T532"), "manufacturer": CODE("Ikmm"), "version": 1,
                            "name": "Untitled", "data": bytes(28), "jucePluginState": xml}, fmt=plistlib.FMT_XML)
    return bytes(180) + plist


def ozone(gain=0.5, margin=-0.3, bypass=False, chain=("Equalizer", "Maximizer"), on=("Equalizer",)) -> bytes:
    """An Ozone 11 slot payload: its chain (a 0 byte ahead of each name) and a Maximizer."""
    def element(params):
        return {"Type": "Dictionary", "Value": {k: {"Type": "Bool" if isinstance(v, bool) else "Float", "Value": v}
                                                for k, v in params.items()}}
    names = b"".join(b"\x00" + struct.pack("<I", len(n)) + n.encode() for n in chain)
    elements = {"Maximizer": element({"Bypass": bypass, "Gain": gain, "Margin": margin, "Character": 2.0}),
                "Equalizer": element({"Bypass": "Equalizer" not in on}),
                "Impact": element({"Bypass": "Impact" not in on}),
                "ElementChain": {"Type": "Dictionary", "Value": {
                    "Extra Bytes": {"Type": "Base64", "Value": base64.b64encode(names).decode()}}}}
    doc = {"DSP State": {"Type": "Dictionary", "Value": {"DSP Elements": {"Type": "Dictionary", "Value": elements}}}}
    plist = plistlib.dumps({"type": CODE("aufx"), "subtype": CODE("ZAOZ"), "manufacturer": CODE("iZtp"), "version": 1,
                            "name": "Untitled", "data": pack_izotope(doc, 4, OZONE_WORD)}, fmt=plistlib.FMT_XML)
    return bytes(180) + plist


class LimiterMapsTest(unittest.TestCase):
    def test_the_family_and_its_maps(self):
        self.assertEqual(VOCABULARY["limiter"], {"gain": "dB", "ceiling": "dB", "release": "ms", "lookahead": "ms"})
        self.assertEqual(maps_for(stealth(), MAPS), [TR5])
        self.assertEqual([m.family for m in maps_for(ozone(), MAPS)], ["limiter"])
        self.assertEqual(map_for(native_payload([0.0] * 13, 199), MAPS), LIMITER)

    def test_the_limiters_own_controls_read_through_its_table(self):
        floats = [0.0] * 13
        floats[1], floats[2], floats[4], floats[5] = 3.5, 2.0, 120.0, -0.4
        s = read_settings(native_payload(floats, 199), LIMITER)
        want = {"gain": 3.5, "ceiling": -0.4, "release": 120.0, "lookahead": 2.0}
        self.assertEqual(set(s.values), set(want))
        for name, value in want.items():
            self.assertAlmostEqual(s.values[name], value, places=5)


class Tr5Test(unittest.TestCase):
    def test_the_current_snapshot_is_read(self):
        s = read_settings(stealth(gain=("2.5", "2.5"), level=("-0.2", "-0.2")), TR5)
        self.assertEqual((s.values, s.notes, s.bypassed), ({"gain": 2.5, "ceiling": -0.2}, [], False))

    def test_into_the_limiter(self):
        p = plan(read_settings(stealth(gain=("2.04", "2.04"), level=("-0.1", "-0.1")), TR5), LIMITER)
        self.assertEqual(p.values, {"Gain": 2.0, "Output Level": -0.1})
        self.assertIn("TR5 Stealth Limiter mode, oversampling, infrasonic filter, dithering, unity gain monitor: TR5's own",
                      p.notes)

    def test_a_left_and_right_that_differ_carry_the_left(self):
        s = read_settings(stealth(gain=("3.0", "1.5")), TR5)
        self.assertEqual(s.values["gain"], 3.0)
        self.assertEqual(s.notes, ["TR5 Stealth Limiter's Input Gain differs left and right (3 and 1.5 dB); the left carried"])

    def test_past_the_limiters_range_is_clamped_and_said(self):
        p = plan(read_settings(stealth(gain=("24.0", "24.0"), level=("-12.0", "-12.0")), TR5), LIMITER)
        self.assertEqual((p.values["Gain"], p.values["Output Level"]), (20.0, -10.0))
        self.assertIn("gain 24 dB: Limiter's Gain stops at 20 dB, set there", p.notes)
        self.assertIn("ceiling -12 dB: Limiter's Output Level starts at -10 dB, set there", p.notes)

    def test_a_bypassed_snapshot_sends_the_limiter_in_bypassed(self):
        p = plan(read_settings(stealth(bypass="1"), TR5), LIMITER)
        self.assertTrue(p.bypass)
        self.assertIn("TR5 Stealth Limiter's current snapshot is bypassed; Limiter goes in bypassed", p.notes)

    def test_a_state_with_no_module_is_refused(self):
        for payload in (stealth(root="Chain"), stealth(current="7")):
            with self.subTest(), self.assertRaisesRegex(ValueError, "no T-RackS module"):
                read_settings(payload, TR5)


class OzoneTest(unittest.TestCase):
    def test_the_maximizer_into_the_limiter(self):
        p = plan(read_settings(ozone(gain=0.54, margin=-0.1), OZONE), LIMITER)
        self.assertEqual(p.values, {"Gain": 0.5, "Output Level": -0.1})
        self.assertIn("Ozone 11 IRC mode, character, true peak, soft clip, stereo link, transient shaping: "
                      "the Maximizer's own", p.notes)

    def test_a_bypassed_maximizer_sends_the_limiter_in_bypassed(self):
        p = plan(read_settings(ozone(bypass=True), OZONE), LIMITER)
        self.assertTrue(p.bypass)
        self.assertIn("Ozone 11's Maximizer is bypassed; Limiter goes in bypassed", p.notes)


if __name__ == "__main__":
    unittest.main()
