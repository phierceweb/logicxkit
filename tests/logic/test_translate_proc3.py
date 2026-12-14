"""Pro-C 3 as a compressor in the family vocabulary: its map found by component, its items
Pro-C 2's at Pro-C 3's ids, a slot read from its binary state and written back by id, and the
plan to and from Logic's Compressor."""

import plistlib
import random
import struct
import unittest

from logicxkit.au.services.embed import find_au_plists
from logicxkit.au.services.ffp import parse_ffp
from logicxkit.logic.services.translate.translate import load_maps, maps_for, read_settings
from logicxkit.logic.services.translate.translate_plan import plan
from logicxkit.logic.services.translate.translate_write import write_plan, write_settings
from logicxkit.utils.data import PACKAGED
from logic.test_translate import native_payload

MAPS = load_maps([PACKAGED / "translate"])
IDS = {"threshold": 1, "ratio": 4, "knee": 5, "attack": 7, "release": 8, "auto_release": 9, "lookahead": 10,
       "make_up": 15, "auto_gain": 19, "mix": 88, "input_gain": 89, "output_gain": 91}
MAXIMUM = 95                                        # Maximum Lookahead: Off, 1, 2, 5, 10, 20 ms by index


def named(plugin: str):
    return next(m for m in MAPS if m.plugin == plugin)


def proc3_payload(values: dict[int, float] | None = None) -> bytes:
    """A Pro-C 3 slot payload: the FFBS blob (100 values by id, then its trailer) in the ClassInfo plist."""
    floats = [0.0] * 100
    for i, v in (values or {}).items():
        floats[i] = v
    blob = b"FFBS" + struct.pack("<II", 1, 100) + struct.pack("<100f", *floats) + b"FC3p" + bytes(8)
    code = lambda s: int.from_bytes(s.encode(), "big")          # noqa: E731
    plist = plistlib.dumps({"type": code("aumf"), "subtype": code("FC3p"), "manufacturer": code("FabF"), "version": 1,
                            "name": "Default Setting", "FabFilterPluginState": blob}, fmt=plistlib.FMT_XML)
    return bytes(180) + plist


def blob_values(payload: bytes) -> tuple[float, ...]:
    plist = next(pl for _off, pl in find_au_plists(payload) if "manufacturer" in pl)
    return parse_ffp(plist["FabFilterPluginState"]).values


class MapTest(unittest.TestCase):
    def test_the_map_is_found_by_component(self):
        found = maps_for(proc3_payload(), MAPS)
        self.assertEqual([(m.plugin, m.family, m.decoder) for m in found], [("Pro-C 3", "compressor", "ffbs")])

    def test_its_items_are_pro_c_2s_at_pro_c_3s_ids(self):
        old, new = named("Pro-C 2"), named("Pro-C 3")
        self.assertEqual({name: item.id for name, item in new.items.items()}, IDS)
        for name, item in old.items.items():
            with self.subTest(name):
                mine = new.items[name]
                self.assertEqual((mine.param, mine.curve, mine.scale, mine.floor, mine.switch, mine.min, mine.max),
                                 (item.param, item.curve, item.scale, item.floor, item.switch, item.min, item.max))
                self.assertEqual(new.raw["items"][name]["raw"], old.raw["items"][name]["raw"])


class ReadWriteTest(unittest.TestCase):
    def test_a_slot_reads_from_its_blob_by_id(self):
        payload = proc3_payload({1: -18.0, 4: 0.6, 5: 18.0, 7: 0.4, 8: 0.45, 9: 1.0, 15: 0.1, 19: 0.0, 88: 0.8, 89: -1.0})
        s = read_settings(payload, named("Pro-C 3"))
        self.assertEqual((s.values["threshold"], s.values["knee"], s.values["auto_release"], s.values["auto_gain"]),
                         (-18.0, 18.0, True, False))
        self.assertAlmostEqual(s.values["ratio"], 4.0, places=4)
        self.assertAlmostEqual(s.values["attack"], 16.0, places=4)
        self.assertAlmostEqual(s.values["release"], 250.0, places=3)
        self.assertAlmostEqual(s.values["make_up"], 3.6, places=4)
        self.assertAlmostEqual(s.values["mix"], 80.0, places=4)
        self.assertEqual(s.silent, ["input_gain"])                          # -1 stored is -inf

    def test_generated_values_written_by_id_read_back(self):
        m, rng = named("Pro-C 3"), random.Random(3)
        for _ in range(200):
            name = rng.choice([n for n in m.items if n != "lookahead"])     # lookahead answers to the maximum too
            item = m.items[name]
            value = rng.random() < 0.5 if item.switch else rng.uniform(item.min, item.max)
            before = proc3_payload({i: rng.uniform(0.0, 1.0) for i in range(100)})
            after, notes = write_settings(before, m, {name: value})
            with self.subTest(name=name, value=value):
                old, new = blob_values(before), blob_values(after)
                self.assertEqual([i for i in range(100) if old[i] != new[i] and i != item.id], [])
                got = read_settings(after, m).values[name]
                if item.switch:
                    self.assertEqual(got, value)
                else:
                    self.assertAlmostEqual(got, value, delta=abs(value) * 1e-4 + 1e-4)
                self.assertEqual((len(after), notes), (len(before), []))


class LookaheadTest(unittest.TestCase):
    """Pro-C 3 holds its Lookahead knob to Maximum Lookahead, which is also its latency."""
    ALLOWED = (0, 1, 2, 5, 10, 20)

    def test_it_reads_as_the_lower_of_the_knob_and_the_maximum(self):
        m, rng = named("Pro-C 3"), random.Random(5)
        for _ in range(100):
            knob, index = rng.uniform(0.0, 20.0), rng.randrange(6)
            got = read_settings(proc3_payload({10: knob, MAXIMUM: float(index)}), m).values["lookahead"]
            with self.subTest(knob=knob, index=index):
                self.assertAlmostEqual(got, min(knob, self.ALLOWED[index]), places=4)

    def test_a_value_written_above_the_maximum_sets_it_to_20_ms(self):
        m, rng = named("Pro-C 3"), random.Random(7)
        raised = kept = 0
        for _ in range(200):
            value, index = round(rng.uniform(0.0, 20.0), 2), rng.randrange(6)
            after, notes = write_settings(proc3_payload({MAXIMUM: float(index)}), m, {"lookahead": value})
            v = blob_values(after)
            with self.subTest(value=value, index=index):
                self.assertAlmostEqual(v[10], value, places=4)
                self.assertAlmostEqual(read_settings(after, m).values["lookahead"], value, places=4)
                if value > self.ALLOWED[index]:
                    raised += 1
                    self.assertEqual(v[MAXIMUM], 5.0)
                    self.assertEqual(len(notes), 1)
                    self.assertIn("Maximum Lookahead set to 20 ms", notes[0])
                else:
                    kept += 1
                    self.assertEqual((v[MAXIMUM], notes), (float(index), []))
        self.assertTrue(raised > 20 and kept > 20, (raised, kept))


class PlanTest(unittest.TestCase):
    def test_logics_compressor_crosses_into_pro_c_3(self):
        comp, target = named("Compressor"), named("Pro-C 3")
        source = write_settings(native_payload([0.0] * 52), comp, {"threshold": -24.0, "ratio": 3.1, "auto_release": "on"})[0]
        p = plan(read_settings(source, comp), target)
        written, _notes = write_plan(proc3_payload({1: -18.0, 4: 0.6}), p)
        got = read_settings(written, target).values
        self.assertEqual((got["threshold"], got["auto_release"]), (-24.0, True))
        self.assertAlmostEqual(got["ratio"], 3.1, places=3)

    def test_pro_c_3_crosses_into_logics_compressor(self):
        payload = proc3_payload({1: -30.0, 4: 0.6, 9: 1.0, 15: 0.0, 88: 1.0})
        p = plan(read_settings(payload, named("Pro-C 3")), named("Compressor"))
        self.assertEqual((p.values["Threshold"], p.values["Auto Release"], p.values["Mix"]), (-30.0, "On", 100.0))
        self.assertAlmostEqual(p.values["Ratio"], 3.9, places=4)             # the slider has 3.9 and 4.1, no 4.0
        self.assertIn("Pro-C 3 style, range, hold, character, auto threshold", "\n".join(p.notes))


if __name__ == "__main__":
    unittest.main()
