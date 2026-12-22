"""An iZotope state in `au strip` without the AU host: read from the file, its modules; the
host, where it runs, is used instead."""

import contextlib
import io
import json
import plistlib
import unittest
from unittest import mock

import _goldens

from logicxkit.au._views import format_preset
from logicxkit.au.services.host import AuHostError
from logicxkit.au.services.izotope import pack_izotope
from logicxkit.au.services.report import decode_state_plist, decode_strip_bytes
from logicxkit.cli import main as logicxkit_main

from test_izotope import NECTAR, doc


def cc(s: str) -> int:
    return int.from_bytes(s.encode(), "big")


def nectar_plist(blob: bytes) -> dict:
    return {"type": cc("aufx"), "subtype": cc("NctZ"), "manufacturer": cc("iZtp"), "name": "Untitled", "version": 0,
            "data": blob}


STATE = doc("Element Chain", ["Gate", "EQ 0", "Compressor 0"],
            Gate={"BYPASS": True, "THRESHOLD": -40.0},
            **{"EQ 0": {"BYPASS": False, "WET_MIX": 100.0, "Band 1 Enable": True, "Band 1 Frequency": 12000.0,
                        "Band 2 Enable": False, "Band 2 Frequency": 90.0},
               "Compressor 0": {"BYPASS": False, "Ratio": 4.0, "Threshold": -12.5}})


class IzotopeReportTest(unittest.TestCase):
    def test_without_the_host_the_state_is_read_from_the_file(self):
        out = decode_state_plist(nectar_plist(pack_izotope(STATE, 1, NECTAR)), host=None)
        self.assertEqual(out["decode_path"], "izotope")
        self.assertEqual(out["izotope"]["chain"], ["Gate", "EQ 0", "Compressor 0"])
        self.assertEqual(out["izotope"]["values"]["Compressor 0/Threshold"], -12.5)
        self.assertEqual([(m["module"], m["on"]) for m in out["izotope"]["modules"]],
                         [("Gate", False), ("EQ 0", True), ("Compressor 0", True)])

    def test_the_view_lists_what_is_on_in_order_and_names_what_is_off(self):
        text = format_preset(decode_state_plist(nectar_plist(pack_izotope(STATE, 1, NECTAR)), host=None), all_rows=False)
        lines = text.splitlines()
        self.assertTrue(lines[0].endswith("[izotope]"))
        self.assertEqual(lines[1:], ["  iZotope modules, in the plug-in's order",
                                     "    EQ 0: WET_MIX 100",
                                     "      Band 1: Enable True, Frequency 12000",
                                     "    Compressor 0: Ratio 4, Threshold -12.5",
                                     "    off: Gate"])

    def test_an_unreadable_state_falls_back_to_the_static_path_and_says_why(self):
        out = decode_state_plist(nectar_plist(b"\x00" * 40), host=None)
        self.assertEqual(out["decode_path"], "static")
        self.assertIn("iZotope state not read", format_preset(out, all_rows=False))

    def test_a_failing_host_falls_back_to_the_file(self):
        host = mock.Mock()
        with mock.patch("logicxkit.au.services.report._host_decode", side_effect=AuHostError("no plug-in")):
            out = decode_state_plist(nectar_plist(pack_izotope(STATE, 1, NECTAR)), host=host)
        self.assertEqual((out["decode_path"], out["host_error"]), ("izotope", "no plug-in"))

    def test_the_host_is_used_where_it_runs(self):
        read = {"decode_path": "au-host", "plugin": {"manufacturer": "iZtp", "subtype": "NctZ", "component": "x"},
                "params": []}
        with mock.patch("logicxkit.au.services.report._host_decode", return_value=read):
            out = decode_state_plist(nectar_plist(pack_izotope(STATE, 1, NECTAR)), host=mock.Mock())
        self.assertEqual(out["decode_path"], "au-host")
        self.assertNotIn("izotope", out)

    def test_inside_a_strip(self):
        strip = b"junk" + plistlib.dumps(nectar_plist(pack_izotope(STATE, 1, NECTAR)), fmt=plistlib.FMT_XML) + b"tail"
        (state,) = decode_strip_bytes(strip, host=None)
        self.assertEqual(state["decode_path"], "izotope")


@_goldens.needs("neutron-base")
class StripCommandTest(unittest.TestCase):
    def test_au_strip_without_the_host_carries_the_chain_and_every_scalar(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = logicxkit_main(["au", "strip", "--no-host", "--json", str(_goldens.path("neutron-base"))])
        self.assertEqual(code, 0, buf.getvalue())
        (state,) = [s for s in json.loads(buf.getvalue()) if s["plugin"]["subtype"] == "ZNN5"]
        self.assertEqual(state["decode_path"], "izotope")
        self.assertIsNone(state["izotope"]["chain"])
        self.assertEqual(state["izotope"]["values"]["Dynamics 0/Band 0 Comp Ratio"], 4)
        self.assertGreater(len(state["izotope"]["values"]), 500)


if __name__ == "__main__":
    unittest.main()
