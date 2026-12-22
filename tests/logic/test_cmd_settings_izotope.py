"""`settings` on an iZotope plug-in no map covers: its modules under their own names, the ones
that are off named on one line. The public Neutron 5 save stands in, read with no maps: a fresh
instance keeps no chain, so every element that holds a setting is listed in the document's order."""

import json
import tempfile
import unittest

import _goldens
from _cli import run, source

BASE = "neutron-base"


@_goldens.needs(BASE)
class SettingsIzotopeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.no_maps = tmp.name

    def test_the_modules_under_their_own_names(self):
        code, text = run("settings", source(BASE), "--maps", self.no_maps)
        self.assertEqual(code, 0, text)
        lines = text.splitlines()
        head = next(i for i, line in enumerate(lines) if "iZtp/ZNN5" in line)
        self.assertTrue(lines[head].endswith("iZtp/ZNN5: no map for it; its modules, the state keeps no chain:"),
                        lines[head])
        body = []
        for line in lines[head + 1:]:
            if not line.startswith("      "):
                break
            body.append(line)
        on = [line.strip().split(":")[0] for line in body if not line.startswith("        ")][:-1]
        self.assertIn("Dynamics 0", on)
        self.assertIn("Dynamic EQ", on)
        self.assertTrue(body[-1].startswith("      off: ") and "Gate Expander" in body[-1], body[-1])
        self.assertIn("        Band 0: Active True, Bypass False, Comp Attack 10, Comp Ratio 4,", "\n".join(body))

    def test_json_carries_the_chain_and_each_module(self):
        code, text = run("settings", source(BASE), "--maps", self.no_maps, "--json")
        self.assertEqual(code, 0, text)
        entry = next(e for e in json.loads(text) if e.get("izotope"))
        self.assertIsNone(entry["izotope"]["chain"])
        by_name = {m["module"]: m for m in entry["izotope"]["modules"]}
        self.assertFalse(by_name["Gate Expander"]["on"])
        self.assertEqual(by_name["Dynamics 0"]["values"]["Band 0 Comp Ratio"], 4)

    def test_with_its_maps_the_modules_they_do_not_read_are_listed_after_them(self):
        code, text = run("settings", source(BASE), "--json")
        self.assertEqual(code, 0, text)
        entries = [e for e in json.loads(text) if "iZtp" in e["name"]]
        self.assertEqual([e.get("family") for e in entries], ["compressor", "eq", "gate", None])
        others = {m["module"] for m in entries[-1]["izotope"]["modules"]}
        self.assertTrue(entries[-1]["others"])
        self.assertFalse(others & {"Dynamics 0", "Dynamics 1", "Dynamic EQ", "Gate Expander"}, others)
        self.assertIn("Sculptor", others)
        code, text = run("settings", source(BASE))
        self.assertIn("iZtp/ZNN5: no map for its other modules; its modules, the state keeps no chain:", text)


if __name__ == "__main__":
    unittest.main()
