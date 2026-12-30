"""How Logic 13.0.1 draws automation between two points clicked in its tracks area, one at bar 1 and one at bar 3 (2026-12-28): a
Volume ramp, a plug-in parameter's, and a switch's, which holds and jumps. And a parameter numbered past 255. Skips without the
public corpus, and `RampsRebuiltTest` without the owner's saves too."""

import math
import unittest

import _goldens
from _cli import count, data, source

from logicxkit.logic.services.regions.automation import CURVE_FLAGS_AT, RAMP, RELATIVE, is_fader_point, param_slot, read_automation
from logicxkit.logic.services.regions.automation_ramp import DENSITY, VOLUME_DENSITY, with_ramps
from logicxkit.logic.services.song.events import events
from logicxkit.logic.services.stream.stream import HEADER, project_records

VOLUME, PARAMETER, SWITCH = (f"automation-c{step}-13-0-1-logic" for step in ("23-volume-ramp", "25-parameter-ramp", "26-switch"))
RELATIVE_RAMP = "mix-02"
WIDE = "automation-c22-gain-scale-13-0-1-logic"
BAR_1, BAR_3, SPACING = 38400, 46080, 15
PARAMETER_STEP, CUT_OFF = 1 / 128, 0.97
NUMBER_AT = slice(12, 14)                                          # a parameter's number is a u16


def lane(key: str):
    found = [ln for a in read_automation(data(source(key)), count(source(key))) for ln in a.lanes if not ln.region]
    assert len(found) == 1, found
    return found[0]


def whole_tick_ramps(key: str):
    """Each ramp Logic drew between two points on whole ticks: (its lane is ± Volume, a parameter's, its points as
    (tick, word, fraction, ramp bit))."""
    for r in project_records(data(source(key))):
        lanes = {}
        for e in events(r.raw[HEADER:]) if r.tag == b"qSvE" else ():
            if is_fader_point(e) or param_slot(e.type):
                lanes.setdefault((e.type & RELATIVE, param_slot(e.type), e.head[12]), []).append(
                    (e.tick, int.from_bytes(e.head[8:12], "little"), e.extra, e.head[CURVE_FLAGS_AT] & RAMP))
        for (relative, slot, _number), points in lanes.items():
            ends = [i for i, p in enumerate(points) if not p[3]]
            for i, j in zip(ends, ends[1:], strict=False):
                if j - i > 1 and not points[i][2] and not points[j][2]:
                    yield bool(relative), bool(slot), points[i:j + 1]


@_goldens.needs(VOLUME, PARAMETER, RELATIVE_RAMP)
class RampsRebuiltTest(unittest.TestCase):
    def test_each_ramp_is_rebuilt_from_its_two_points(self):
        for key, relative, parameter in ((VOLUME, False, False), (PARAMETER, False, True), (RELATIVE_RAMP, True, False)):
            with self.subTest(key):
                (found,) = whole_tick_ramps(key)
                self.assertEqual(found[:2], (relative, parameter))
                points = found[2]
                self.assertEqual(with_ramps([p[:2] for p in (points[0], points[-1])], DENSITY if parameter else VOLUME_DENSITY), points)


@_goldens.needs(VOLUME, PARAMETER, SWITCH, WIDE)
class LogicsRampsTest(unittest.TestCase):
    def test_a_volume_ramp_has_a_point_every_fifteen_ticks_cut_to_the_whole_value_below(self):
        """The line ends just under 47: the last point's own 46 is cut too."""
        points = lane(VOLUME).points
        first, last = points[0], points[-1]
        self.assertEqual((first.tick, last.tick, len(points) - 2), (BAR_1, BAR_3, _goldens.fact(VOLUME, "asked")["between"]))
        self.assertEqual([p.position for p in points], list(range(BAR_1, BAR_3 + 1, SPACING)))
        self.assertEqual([p.value for p in points],
                         [math.floor(first.value + (last.value + CUT_OFF - first.value) * (p.tick - BAR_1) / (BAR_3 - BAR_1)) for p in points])

    def test_a_parameter_ramp_has_a_point_each_128th_of_the_range_and_a_shorter_last_step(self):
        points = lane(PARAMETER).points
        between = _goldens.fact(PARAMETER, "asked")["between"]
        self.assertEqual((points[0].tick, points[-1].tick, len(points) - 2), (BAR_1, BAR_3, between))
        steps = [(b.position - a.position, a.value - b.value) for a, b in zip(points, points[1:], strict=False)]
        gap, fall = steps[0]
        for ticks, step in steps[:-1]:
            self.assertAlmostEqual(step, PARAMETER_STEP, places=4)
            self.assertAlmostEqual(ticks, gap, delta=0.01)
        self.assertLess(steps[-1][0], gap)
        self.assertAlmostEqual(steps[-1][1] / steps[-1][0], fall / gap, places=5)
        self.assertEqual({p.flagged for p in points}, {False})

    def test_a_switch_has_no_point_between(self):
        points = lane(SWITCH).points
        self.assertEqual([(p.tick, p.value > 0) for p in points], [(BAR_1, False), (BAR_3, True)])

    def test_a_parameters_number_takes_two_bytes(self):
        found = [int.from_bytes(e.head[NUMBER_AT], "little") for r in project_records(data(source(WIDE))) if r.tag == b"qSvE"
                 for e in events(r.raw[HEADER:]) if param_slot(e.type)]
        self.assertEqual(found, [_goldens.fact(WIDE, "asked")["number"]])
        self.assertEqual((lane(WIDE).param_index, lane(WIDE).parameter), (555, "insert 1 parameter 555"))


if __name__ == "__main__":
    unittest.main()
