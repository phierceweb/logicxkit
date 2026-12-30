"""Where Logic 13.0.1 stores a track's automation mode and a curve's own switch, one press a save (2026-12-28,
`automation-d01-lane-13-0-1-logic` to `automation-d10-relative-13-0-1-logic`), and what it does with a fader this tool wrote under
a Volume lane. The mode is a byte of the track's environment object, one value for each of Read, Touch, Latch and Write, with the
high bit set while the track's automation is off; Trim and Relative are a bit each in the same record. A curve that is switched off
has a bit set on each of its points. With automation on, Logic's save puts the fader on the lane; with it off, the fader stays."""

import unittest

import _goldens
from goldens.test_logic_13_0_regions import compared, records

from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.levels import read_levels
from logicxkit.logic.services.regions.automation import read_automation
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

STEPS = LANE, OFF, TOUCH, LATCH, WRITE, READ, CURVE_OFF, CURVE_ON = tuple(
    f"automation-d{step}-13-0-1-logic" for step in ("01-lane", "02-off", "03-touch", "04-latch", "05-write", "06-read", "07-curve-off", "08-curve-on"))
TRIM, RELATIVE = "automation-d09-trim-13-0-1-logic", "automation-d10-relative-13-0-1-logic"
START = "automation-volume-fade-13-0-logic"
WRITTEN = {"read": ("levels-lane-read-ours-13-0-1", "levels-lane-read-ours-resave-13-0-1"),
           "off": ("levels-lane-off-ours-13-0-1", "levels-lane-off-ours-resave-13-0-1")}
MODE_AT, OFF_BIT, MODES = 63, 0x80, {"Read": 1, "Touch": 2, "Latch": 3, "Write": 4}
TRIM_AT, TRIM_BIT, RELATIVE_AT, RELATIVE_BIT = 45, 0x80, 96, 0x04
OBJECT = (b"ivnE", 65535, 65535, 12)                    # the track's environment object
UNDO = (b"ktSU", 65535, 65535, 0)
EVENT, CURVE_OFF_AT, CURVE_OFF_BIT = 16, 15, 0x10
VOLUME, REVERSED = 7, 0x80                              # a fader point's number for Volume; the type word's high byte of ± Volume
WRITTEN_FADER, LANE_END = 45, 60                        # -12 dB, and the lane's last point


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def the_object(key: str) -> bytes:
    found = [r for r in records(key) if r.tag == OBJECT[0]]
    return found[OBJECT[3]].raw[HEADER:]


def off_points(key: str) -> dict[tuple[int, bool], list[bool]]:
    """(fader number, relative) -> whether each point of the track's curve carries the switched-off bit."""
    out: dict[tuple[int, bool], list[bool]] = {}
    automation = next(a for a in read_automation(data(key)) if a.track == _goldens.fact(key, "track"))
    payload = next(r.raw[HEADER:] for r in project_records(data(key)) if r.tag == b"qSvE" and r.owner == automation.sequence)
    for at in range(0, len(payload) - EVENT + 1, EVENT):
        event = payload[at:at + EVENT]
        if event[0] == 0x50:
            out.setdefault((event[12], bool(event[1] & REVERSED)), []).append(bool(event[CURVE_OFF_AT] & CURVE_OFF_BIT))
    return out


def fader(key: str) -> int:
    d = data(key)
    return read_levels(d)[next(o for o, c in channels(d).items() if c.label == "Audio 2")]["fader"]


@_goldens.needs(START, *STEPS, TRIM, RELATIVE)
class ModeTest(unittest.TestCase):
    def test_the_mode_the_switch_trim_and_relative_are_where_logic_put_them(self):
        for key in (*STEPS, TRIM, RELATIVE):
            facts, p = _goldens.manifest()[key]["facts"], the_object(key)
            with self.subTest(key):
                self.assertEqual(p[MODE_AT], MODES[facts["mode"]] | (0 if facts["on"] else OFF_BIT))
                self.assertEqual((bool(p[TRIM_AT] & TRIM_BIT), bool(p[RELATIVE_AT] & RELATIVE_BIT)), (facts["trim"], facts["relative"]))

    def test_nothing_else_moves_but_the_undo_step(self):
        for before, after in zip(STEPS, STEPS[1:6], strict=False):
            with self.subTest(after):
                only, more, changed = compared(records(before), records(after))
                self.assertEqual((only, more, changed.pop(OBJECT)), ([], [], (MODE_AT,)))
                self.assertLessEqual(set(changed), {UNDO})
        self.assertEqual(compared(records(START), records(TRIM))[2][OBJECT], (TRIM_AT,))
        self.assertEqual(compared(records(TRIM), records(RELATIVE))[2][OBJECT], (RELATIVE_AT,))

    def test_an_untouched_save_differs_in_nothing(self):
        self.assertEqual(compared(records(START), records(LANE)), ([], [], {}))


@_goldens.needs(*STEPS)
class CurveSwitchTest(unittest.TestCase):
    def test_every_point_of_the_curve_and_no_other_carries_the_bit(self):
        for key in (READ, CURVE_OFF, CURVE_ON):
            points = off_points(key)
            with self.subTest(key):
                self.assertIn((VOLUME, False), points)
                self.assertEqual({curve for curve, off in points.items() if all(off)},
                                 {(VOLUME, True)} if _goldens.fact(key, "curve_off") == ["± Volume"] else set())
                self.assertEqual({curve for curve, off in points.items() if any(off) and not all(off)}, set())

    def test_the_track_stays_on(self):
        self.assertEqual({the_object(key)[MODE_AT] for key in (READ, CURVE_OFF, CURVE_ON)}, {MODES["Read"]})


@_goldens.needs(*(key for pair in WRITTEN.values() for key in pair))
class FaderUnderALaneTest(unittest.TestCase):
    def test_logic_puts_it_on_the_lane_in_read_and_leaves_it_when_automation_is_off(self):
        self.assertEqual({how: tuple(map(fader, pair)) for how, pair in WRITTEN.items()},
                         {"read": (WRITTEN_FADER, LANE_END), "off": (WRITTEN_FADER, WRITTEN_FADER)})

    def test_the_lane_itself_is_kept_in_both(self):
        for ours, logic in WRITTEN.values():
            with self.subTest(logic):
                self.assertEqual(*([[(lane.parameter, lane.points) for lane in a.lanes] for a in read_automation(data(key))] for key in (ours, logic)))


if __name__ == "__main__":
    unittest.main()
