"""TR5 Suite chain decode (ValueTree 'Chain' prop -> Session XML -> slots/params) and a single-module
T-RackS state (plain Session XML, one module per snapshot)."""
import plistlib
import unittest

from logicxkit.au._views import format_preset
from logicxkit.au.services.report import decode_state_plist

from logicxkit.au.services.tr5 import decode_tr5, decode_tr5_module

from _juce import tree as _tree, var_bin as _var_bin


XML = (b'<?xml version="1.0"?>\n'
       b'<Session CurrentPreset="/x/A New Touch.tr5p" CurrentSnapshot="0">'
       b'<Slot SnapshotID="0" PresetPath="/x/A New Touch.tr5p">'
       b'<Slot0 Bypass="0" ChainNodeModuleGUID="guid-1">'
       b'<Module ThresholdL="6.9" InputL="1.1"/></Slot0>'
       b'<SlotMasterMatch Bypass="1"><Module/></SlotMasterMatch>'
       b'</Slot></Session>')


class TestDecodeTr5(unittest.TestCase):
    def test_decodes_chain_slots_and_params(self):
        state = _tree("State", [("Chain", _var_bin(XML))])
        out = decode_tr5(state)
        self.assertEqual(out["current_preset"], "/x/A New Touch.tr5p")
        snap = out["snapshots"][0]
        self.assertEqual(snap["snapshot"], "0")
        self.assertEqual(len(snap["slots"]), 1)  # MasterMatch excluded
        slot = snap["slots"][0]
        self.assertEqual(slot["guid"], "guid-1")
        self.assertEqual(slot["params"]["ThresholdL"], "6.9")

    def test_garbage_returns_none(self):
        self.assertIsNone(decode_tr5(b"not a value tree"))
        self.assertIsNone(decode_tr5(_tree("State", [("Chain", _var_bin(b"<Nope/>"))])))


def _module_state(current="1", bypass="0", root="Session"):
    slots = "".join(f'<Slot Bypass="{bypass if i == 1 else 0}" Model="Stealth" SnapshotID="{i}">'
                    f'<Module InputGainL="{i}.5" InputGainR="{i}.5" OutputLevelL="-0.3" Mode="1"/></Slot>'
                    for i in range(4))
    return (f'<?xml version="1.0"?>\n<{root} CurrentPreset="" CurrentSnapshot="{current}">{slots}</{root}>'
            ).encode() + b"\x00"


class TestDecodeTr5Module(unittest.TestCase):
    def test_reads_the_current_snapshots_module(self):
        out = decode_tr5_module(_module_state())
        self.assertEqual(out, {"snapshot": "1", "snapshots": 4, "bypass": False, "model": "Stealth",
                               "params": {"InputGainL": "1.5", "InputGainR": "1.5", "OutputLevelL": "-0.3",
                                          "Mode": "1"}})

    def test_a_bypassed_snapshot_says_so(self):
        self.assertTrue(decode_tr5_module(_module_state(bypass="1"))["bypass"])

    def test_anything_else_is_none(self):
        self.assertIsNone(decode_tr5_module(_module_state(current="7")))
        self.assertIsNone(decode_tr5_module(_module_state(root="Chain")))
        self.assertIsNone(decode_tr5_module(b"<Session"))
        self.assertIsNone(decode_tr5_module(b"bplist00"))


def _cc(s: str) -> int:
    return int.from_bytes(s.encode(), "big")


class TestTr5ModuleReport(unittest.TestCase):
    def test_au_strip_lists_the_current_snapshots_settings(self):
        pl = {"type": _cc("aufx"), "subtype": _cc("T532"), "manufacturer": _cc("Ikmm"), "name": "Untitled",
              "version": 0, "data": b"\x00" * 28, "jucePluginState": _module_state()}
        out = decode_state_plist(plistlib.loads(plistlib.dumps(pl)), host=None)
        self.assertEqual(out["decode_path"], "tr5-module")
        lines = format_preset(out, all_rows=False).splitlines()
        self.assertEqual(lines[-2:], ["  TR5 module, snapshot 1 of 4",
                                      "    InputGainL=1.5  InputGainR=1.5  OutputLevelL=-0.3  Mode=1"])


if __name__ == "__main__":
    unittest.main()
