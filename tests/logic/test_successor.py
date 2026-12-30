"""Pro-C 2's state made a whole Pro-C 3 state through the successor map: ids by table, styles by
name, the Expert gate, the side-chain filters as EQ bands, lookahead into Maximum Lookahead, and
what has no analogue reported. The expected state here is spelled from the measured rules, apart
from the map's own tables."""

import json
import math
import random
import struct
import tempfile
import unittest
from pathlib import Path

from logicxkit.logic.services.regions.automation import Lane, Point
from logicxkit.logic.services.translate.successor import (
    carry_lane,
    convert,
    load_successors,
    succession,
    successor_for,
    write_successor,
)
from logicxkit.logic.services.translate.translate import load_maps
from logicxkit.utils.data import PACKAGED
from logic.test_translate import au_payload
from logic.test_translate_proc3 import blob_values, proc3_payload

COPIED = {1: 1, 2: 4, 3: 5, 4: 6, 5: 7, 6: 8, 7: 9, 8: 10, 9: 11, 10: 15, 11: 16, 12: 17, 13: 18, 14: 19, 15: 20,
          33: 87, 34: 88, 35: 89, 36: 90, 37: 91, 38: 92, 39: 93, 40: 94, 42: 96, 43: 97, 45: 98}
STYLES = {0: 0, 1: 8, 2: 9, 3: 10, 4: 11, 5: 12, 6: 3, 7: 13}        # Clean, Classic, Opto, Vocal, Mastering, Bus, Punch, Pumping
EXPERT = {16: 21, 17: 22, 18: 26, 19: 27, 20: 33, 21: 34, 22: 38, 29: 51, 30: 52, 31: 56}
MANUAL_MID = {24: 42, 25: 43, 26: 44, 27: 45}
SHAPES = {0: 0, 1: 1, 2: 3, 3: 5, 4: 6, 5: 7}                        # Bell, Low Shelf, High Shelf, Notch, Band Pass, Tilt Shelf
RANGES = {0: (0, 7), 1: (-60, 0), 3: (0, 72), 4: (0, 60), 8: (0, 20), 16: (0, 1), 17: (-36, 36), 19: (0, 3),
          21: (4.33, 14.28), 22: (0, 8), 25: (4.33, 14.28), 26: (-30, 30), 28: (0, 5), 30: (4.33, 14.28), 31: (0, 8),
          40: (0, 2), 43: (0, 4), 34: (0, 2)}
INDEXED = {0, 7, 14, 15, 16, 19, 20, 22, 23, 24, 28, 29, 31, 32, 33, 39, 40, 41, 42, 43, 44, 45}
SIGNED = {10, 11, 12, 13, 35, 36, 37, 38}                            # gains and pans, -1..1

AUTO_MID = ("side chain: Pro-C 2's mid band on Auto has no analogue in Pro-C 3; with both cuts on, the side chain "
            "differs where they sit close together")
AUTO_GAIN = ("Auto Gain: with Expert Mode off Pro-C 2 still shapes it by a Stereo Link above 100%; no analogue in "
             "Pro-C 3, whose side chain stays at its defaults, so the level differs")
AUDITION = "Audition Side Chain on: a monitoring switch, not carried"


def successor():
    return load_successors([PACKAGED / "translate"])[0]


def pro_c_2_state(rng: random.Random) -> dict[int, float]:
    pairs = {}
    for i in range(46):
        lo, hi = RANGES.get(i, (-1, 1) if i in SIGNED else (0, 1))
        pairs[i] = float(rng.randint(int(lo), int(hi))) if i in INDEXED else rng.uniform(lo, hi)
    return pairs


def expected(pairs: dict[int, float], defaults) -> list[float]:
    out = list(defaults)
    for old, new in COPIED.items():
        out[new] = pairs[old]
    out[0] = float(STYLES[int(pairs[0])])
    out[95] = 5.0 if pairs[41] else 0.0                               # Maximum Lookahead: 20 ms, or Off
    if pairs[15]:                                                     # Expert Mode: the side chain counts
        for old, new in EXPERT.items():
            out[new] = pairs[old]
        out[32], out[37] = 1.0, 2.0                                   # band 1 used, a low cut
        out[50], out[55] = 1.0, 4.0                                   # band 3 used, a high cut
        if not pairs[23]:                                             # a manual mid: band 2
            for old, new in MANUAL_MID.items():
                out[new] = pairs[old]
            out[41], out[46] = 1.0, float(SHAPES[int(pairs[28])])
    return out


def expected_notes(pairs: dict[int, float]) -> list[str]:
    notes = []
    if pairs[15] and pairs[23] and pairs[20] and pairs[29]:
        notes.append(AUTO_MID)
    if not pairs[15] and pairs[14] and pairs[18] > 0.5:
        notes.append(AUTO_GAIN)
    if pairs[15] and pairs[32]:
        notes.append(AUDITION)
    return notes


class LoadTest(unittest.TestCase):
    def test_the_packaged_map_names_both_plug_ins(self):
        s = successor()
        self.assertEqual((s.plugin, s.target, s.source, s.dest),
                         ("Pro-C 2", "Pro-C 3", ("aumf", "FC2p", "FabF"), ("aumf", "FC3p", "FabF")))
        self.assertEqual(len(s.defaults), 100)

    def test_load_maps_passes_over_a_successor_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("FabF_FC2p.json", "successor-FabF_FC2p-FabF_FC3p.json"):
                (Path(tmp) / name).write_text((PACKAGED / "translate" / name).read_text())
            self.assertEqual([m.plugin for m in load_maps([Path(tmp)])], ["Pro-C 2"])
            self.assertEqual(json.loads((Path(tmp) / "successor-FabF_FC2p-FabF_FC3p.json").read_text())["successor"], True)

    def test_it_is_picked_by_the_two_components(self):
        maps = load_successors([PACKAGED / "translate"])
        self.assertIs(successor_for(au_payload({}), proc3_payload(), maps), maps[0])
        self.assertIsNone(successor_for(proc3_payload(), au_payload({}), maps))                 # not backwards
        self.assertIsNone(successor_for(au_payload({}), au_payload({}), maps))
        self.assertIsNone(successor_for(au_payload({}, subtype="FPMb"), proc3_payload(), maps))


class ConvertTest(unittest.TestCase):
    def test_generated_states_become_the_state_the_rules_give(self):
        s, rng, seen = successor(), random.Random(11), set()
        for _ in range(400):
            pairs = pro_c_2_state(rng)
            values, notes = convert(pairs, s)
            with self.subTest(pairs=pairs):
                want = expected(pairs, s.defaults)
                self.assertEqual([(i, values[i], want[i]) for i in range(100) if values[i] != want[i]], [])
                self.assertEqual(notes, expected_notes(pairs))
            seen |= {("style", pairs[0]), ("expert", pairs[15]), ("auto", pairs[23], pairs[15]), ("lookahead", pairs[41]),
                     ("shape", pairs[28], pairs[15], pairs[23]), ("notes", tuple(notes))}
        self.assertTrue({("style", float(i)) for i in range(8)} <= seen)
        self.assertTrue({("expert", 0.0), ("expert", 1.0), ("auto", 0.0, 1.0), ("auto", 1.0, 1.0),
                         ("lookahead", 0.0), ("lookahead", 1.0)} <= seen)
        self.assertTrue({("shape", float(i), 1.0, 0.0) for i in range(6)} <= seen)
        self.assertTrue({("notes", ()), ("notes", (AUTO_MID,)), ("notes", (AUDITION,)), ("notes", (AUTO_GAIN,))} <= seen)

    def test_pro_c_2s_default_state_keeps_pro_c_3s_side_chain_at_its_defaults(self):
        s = successor()
        default = {0: 0.0, 1: -18.0, 2: 0.6, 3: 18.0, 4: 60.0, 5: 0.1, 6: 0.4112, 7: 0.0, 8: 0.0, 9: 0.0, 10: 0.0, 11: 0.0,
                   12: -1.0, 13: 0.0, 14: 1.0, 15: 0.0, 16: 0.0, 17: 0.0, 18: 0.5, 19: 0.0, 20: 0.0, 21: 6.643856, 22: 3.0,
                   23: 1.0, 24: 1.0, 25: 9.965784, 26: 0.0, 27: 0.5, 28: 0.0, 29: 0.0, 30: 12.287712, 31: 3.0, 32: 0.0,
                   33: 0.0, 34: 1.0, 35: 0.0, 36: 0.0, 37: 0.0, 38: 0.0, 39: 0.0, 40: 0.0, 41: 0.0, 42: 0.0, 43: 3.0,
                   44: 1.0, 45: 1.0}
        values, notes = convert(default, s)
        changed = {i: values[i] for i in range(100) if values[i] != s.defaults[i]}
        self.assertEqual(changed, {0: 0.0, 7: 0.1, 8: 0.4112})            # Clean for Versatile; the stored attack and release
        self.assertEqual(notes, [])

    def test_auto_gain_is_reported_only_above_a_full_link_with_expert_off(self):
        s, base = successor(), pro_c_2_state(random.Random(2))
        for expert, auto_gain, link, said in ((0, 1, 0.76, True), (0, 1, 0.5, False), (0, 1, 0.25, False),
                                              (0, 0, 0.76, False), (1, 1, 0.76, False)):
            notes = convert({**base, 15: float(expert), 14: float(auto_gain), 18: link, 32: 0.0, 44: 1.0, 23: 0.0}, s)[1]
            with self.subTest(expert=expert, auto_gain=auto_gain, link=link):
                self.assertEqual(notes, [AUTO_GAIN] if said else [])

    def test_a_value_outside_a_table_is_refused(self):
        pairs = pro_c_2_state(random.Random(1))
        with self.assertRaisesRegex(ValueError, "Style 9"):
            convert({**pairs, 0: 9.0}, successor())

    def test_a_state_missing_a_parameter_is_refused(self):
        pairs = pro_c_2_state(random.Random(1))
        del pairs[41]
        with self.assertRaisesRegex(ValueError, "41"):
            convert(pairs, successor())


class WriteTest(unittest.TestCase):
    def test_every_value_lands_in_the_blob_and_the_trailer_stays(self):
        values = [float(i) / 8 for i in range(100)]
        before = proc3_payload({i: 9.0 for i in range(100)})
        after = write_successor(before, values)
        self.assertEqual(list(blob_values(after)), values)
        self.assertEqual(len(after), len(before))
        self.assertEqual(after[:180], before[:180])

    def test_a_blob_of_another_length_is_refused(self):
        with self.assertRaisesRegex(ValueError, "100"):
            write_successor(proc3_payload(), [0.0] * 99)


class SuccessionTest(unittest.TestCase):
    """What `replace-plugin --translate` and `swap-plugin` take from the map for one slot."""
    MAPS = load_successors([PACKAGED / "translate"])

    def test_a_pro_c_2_slot_into_a_pro_c_3_donor_carries_the_whole_state(self):
        pairs = pro_c_2_state(random.Random(6))
        got = succession(au_payload(pairs), proc3_payload(), self.MAPS)
        want = [struct.unpack("<f", struct.pack("<f", v))[0] for v in expected(got.pairs, self.MAPS[0].defaults)]
        self.assertEqual(list(blob_values(got.write(proc3_payload()))), want)
        self.assertEqual(got.notes, expected_notes(got.pairs))

    def test_no_map_joins_any_other_two_plug_ins(self):
        self.assertIsNone(succession(au_payload({}), au_payload({}), self.MAPS))
        self.assertIsNone(succession(proc3_payload(), au_payload({}), self.MAPS))

    def test_the_first_line_says_how_much_crossed_and_why_the_rest_did_not(self):
        base = pro_c_2_state(random.Random(6))
        for state, line in (
                ({15: 0.0}, "Pro-C 2's settings carried by parameter: 28 of 46; its side chain is not in effect with Expert "
                            "Mode off, so Pro-C 3's stays at its defaults"),
                ({15: 1.0, 23: 1.0}, "Pro-C 2's settings carried by parameter: 38 of 46, the side-chain cuts as EQ bands 1 "
                                     "and 3; its mid band is on Auto and is left out"),
                ({15: 1.0, 23: 0.0}, "Pro-C 2's settings carried by parameter: 43 of 46, the side-chain filters as EQ bands "
                                     "1 to 3")):
            got = succession(au_payload({**base, **state}), proc3_payload(), self.MAPS)
            with self.subTest(state=state):
                self.assertEqual(got.summary(), line)


def lane(index: int, *values: float) -> Lane:
    points = tuple(Point(960 * n, v, 0x8000 if n else 0) for n, v in enumerate(values))
    return Lane(f"insert 2 parameter {index}", None, index, points, False, slot=2)


EXPERT_ON = {15: 1.0, 23: 0.0}                                       # the side chain counts, the mid is manual
SAME_RANGE = {**{k: v for k, v in COPIED.items() if k not in (15, 40)}, 17: 22, 18: 26, 19: 27, 20: 33, 24: 42, 26: 44,
              27: 45, 29: 51}


class LaneTest(unittest.TestCase):
    def carried(self, index: int, *values: float, state: dict | None = None):
        notes: list[str] = []
        pairs = {**pro_c_2_state(random.Random(4)), **EXPERT_ON, **(state or {})}
        return carry_lane(lane(index, *values), pairs, successor(), notes), notes

    def test_a_same_range_lane_moves_to_its_id_with_its_points_as_they_are(self):
        for old, new in SAME_RANGE.items():
            got, notes = self.carried(old, 0.0, 0.3125, 1.0)
            with self.subTest(old=old):
                self.assertEqual((got.param_index, got.parameter, got.slot, got.region, notes),
                                 (new, f"insert 2 parameter {new}", 2, False, []))
                self.assertEqual(got.points, lane(old, 0.0, 0.3125, 1.0).points)

    def test_a_ramp_point_and_a_curve_that_is_off_stay_so(self):
        points = (Point(0, 0.0), Point(960, 0.3125, 77, ramp=True), Point(1920, 1.0, curve_off=True))
        for old in (1, 17, 29):
            got = carry_lane(Lane("", None, old, points, False, slot=2), {**pro_c_2_state(random.Random(4)), **EXPERT_ON}, successor(), [])
            with self.subTest(old=old):
                self.assertEqual([(p.tick, p.fraction, p.ramp, p.curve_off) for p in got.points],
                                 [(p.tick, p.fraction, p.ramp, p.curve_off) for p in points])

    def test_an_indexed_lane_lands_on_the_index_of_the_same_name(self):
        cases = {0: (0, 7, STYLES, 13), 16: (21, 1, {0: 0, 1: 1}, 3), 22: (38, 8, {i: i for i in range(9)}, 9),
                 28: (46, 5, SHAPES, 9), 31: (56, 8, {i: i for i in range(9)}, 9), 40: (94, 2, {0: 0, 1: 1, 2: 2}, 5),
                 41: (95, 1, {0: 0, 1: 5}, 5)}
        for old, (new, top, table, new_top) in cases.items():
            for index, target in table.items():
                got, _notes = self.carried(old, index / top)
                with self.subTest(old=old, index=index):
                    self.assertEqual(got.param_index, new)
                    self.assertAlmostEqual(got.points[0].value, target / new_top, places=9)

    def test_a_frequency_lane_keeps_its_hertz_over_the_wider_range(self):
        for old, new in ((21, 34), (25, 43), (30, 52)):
            for hz in (20.0, 100.0, 1000.0, 20000.0):
                point = (math.log2(hz) - math.log2(20.0)) / (math.log2(20000.0) - math.log2(20.0))
                got, _notes = self.carried(old, point)
                back = 2 ** (math.log2(10.0) + got.points[0].value * (math.log2(30000.0) - math.log2(10.0)))
                with self.subTest(old=old, hz=hz):
                    self.assertEqual(got.param_index, new)
                    self.assertAlmostEqual(back / hz, 1.0, places=5)

    def test_a_lane_with_no_analogue_drops_with_a_line(self):
        for index, name in ((15, "Side Chain Expert Mode"), (23, "Side Chain Mid Auto"), (32, "Audition Side Chain"),
                            (44, "Display Enabled")):
            got, notes = self.carried(index, 0.0, 1.0)
            with self.subTest(index=index):
                self.assertIsNone(got)
                self.assertEqual(notes, [f"lane insert 2 parameter {index} ({name}): no analogue in Pro-C 3; dropped"])
        got, notes = self.carried(46, 0.5)
        self.assertEqual((got, notes), (None, ["lane insert 2 parameter 46: no analogue in Pro-C 3; dropped"]))

    def test_side_chain_lanes_drop_while_expert_mode_is_off(self):
        for index in range(16, 32):
            if index == 23:
                continue
            got, notes = self.carried(index, 0.5, state={15: 0.0})
            with self.subTest(index=index):
                self.assertIsNone(got)
                self.assertRegex(notes[0], r"^lane insert 2 parameter \d+ \(.+\): Pro-C 2 ignores its side chain while "
                                           r"Expert Mode is off; dropped$")
        self.assertIsNotNone(self.carried(1, 0.5, state={15: 0.0})[0])                 # the threshold is no side-chain lane

    def test_the_mid_bands_lanes_drop_while_it_is_on_auto(self):
        for index in (24, 25, 26, 27, 28):
            got, notes = self.carried(index, 0.4, state={23: 1.0})
            with self.subTest(index=index):
                self.assertIsNone(got)
                self.assertRegex(notes[0], r"Pro-C 2's mid band is on Auto; dropped$")
        self.assertIsNotNone(self.carried(21, 0.4, state={23: 1.0})[0])                # a cut's lane still crosses


if __name__ == "__main__":
    unittest.main()
