"""A fresh Neutron 5 keeps no chain: `settings` and `au strip` list every element of its state that holds
a setting, switch or not, in the document's order, each with its own values."""

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import run, source

from logicxkit.au.services.embed import find_au_plists
from logicxkit.au.services.izotope import parse_izotope
from logicxkit.cli import main as logicxkit_main

BASE = "neutron-base"
ZNN5 = int.from_bytes(b"ZNN5", "big")
BOOKKEEPING = {"Element Name", "Param Version", "Extra Bytes"}
BAND = re.compile(r"((?:Aux: )?Band \d+) ")


def _raw_parts() -> dict[str, dict]:
    """Each element of the save's Neutron 5 state that holds a scalar besides its bookkeeping, read off the JSON."""
    (data,) = {bytes(pl["data"]) for pd in Path(source(BASE)).rglob("ProjectData")
               for _o, pl in find_au_plists(pd.read_bytes()) if pl.get("subtype") == ZNN5}
    elements = parse_izotope(data)["DSP State"]["Value"]["DSP Elements"]["Value"]
    parts = {}
    for name, entry in elements.items():
        scalars = {k: n["Value"] for k, n in entry["Value"].items()
                   if isinstance(n, dict) and "Value" in n and not isinstance(n["Value"], (dict, list))}
        if kept := {k: v for k, v in scalars.items() if k not in BOOKKEEPING}:
            parts[name] = kept
    return parts


def _in_a_band_not_enabled(key: str, raw: dict) -> bool:
    band = BAND.match(key)
    return band is not None and raw.get(f"{band.group(1)} Enable", True) is not True


@_goldens.needs(BASE)
class ChainlessPartsTest(unittest.TestCase):
    def setUp(self):
        self.parts = _raw_parts()
        self.assertIn("Global", self.parts)
        self.assertNotIn("Bypass", self.parts["Global"])

    def _check(self, modules: list[dict]):
        self.assertEqual([m["module"] for m in modules], list(self.parts))
        for m in modules:
            raw = self.parts[m["module"]]
            with self.subTest(module=m["module"]):
                self.assertLessEqual(m["values"].items(), raw.items())
                left_out = raw.keys() - m["values"].keys()
                self.assertEqual({k for k in raw if k.lower() == "bypass" or _in_a_band_not_enabled(k, raw)}, left_out)
        self.assertEqual({m["module"]: m["values"] for m in modules if m["module"] == "Global"},
                         {"Global": self.parts["Global"]})

    def test_settings(self):
        with tempfile.TemporaryDirectory() as no_maps:
            code, text = run("settings", source(BASE), "--maps", no_maps, "--json")
        self.assertEqual(code, 0, text)
        (entry,) = [e for e in json.loads(text) if e.get("izotope")]
        self.assertIsNone(entry["izotope"]["chain"])
        self._check(entry["izotope"]["modules"])

    def test_au_strip(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = logicxkit_main(["au", "strip", "--no-host", "--json", str(_goldens.path(BASE))])
        self.assertEqual(code, 0, buf.getvalue())
        (state,) = [s for s in json.loads(buf.getvalue()) if s["plugin"]["subtype"] == "ZNN5"]
        self.assertIsNone(state["izotope"]["chain"])
        self._check(state["izotope"]["modules"])


if __name__ == "__main__":
    unittest.main()
