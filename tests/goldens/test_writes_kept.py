"""This tool's writes on Logic 13.0.1 saves, and Logic's own save of each opened with no change (2026-12-28): plug-in lanes set and
cleared, a fader under a Volume lane in Touch and in Latch, three region gains, and an aux's width. And (2026-12-29) a ride moved,
and ramps of volume, of pan on added tracks, of a plug-in's parameter and of its switch. And (2026-12-30) a plug-in's button typed
off and on. Skips without the public corpus, the
owner's ride where the song is absent."""

import unittest

import _goldens
from _cli import count, data, source
from goldens.test_automation_mode import LANE_END, WRITTEN_FADER, fader

from logicxkit.logic.services.mixer.binding import channels, input_labels
from logicxkit.logic.services.mixer.levels import position_db
from logicxkit.logic.services.regions.automation import read_automation
from logicxkit.logic.services.regions.region_params import read_params
from logicxkit.logic.services.regions.regions import entry_offsets, song_events
from logicxkit.logic.services.stream.stream import project_records

STEMS = ("automation-lanes-set", "automation-lanes-cleared", "levels-lane-touch", "levels-lane-latch", "regions-gain-three",
         "width-aux-mono-word", "width-aux-stereo-word", "levels-ride", "automation-ramp-volume", "automation-ramp-pan", "automation-ramp-parameter", "automation-button-typed")
PAIRS = {stem: (f"{stem}-ours-13-0-1", f"{stem}-ours-resave-13-0-1") for stem in STEMS}
GAINS = {3: 3.0, 5: -0.4, 6: -7.5}
RIDE, RIDE_START, HIS_RIDE = PAIRS["levels-ride"], "automation-d01-lane-13-0-1-logic", ("mix-01-ride-ours-13-0-1", "mix-01-ride-ours-resave-13-0-1")
MOVED_DB, WORD_DB = -3, 0.5                                # what the ride was asked to move, and the widest step between two whole fader words there
OFF, ON = 0.0, 1.0                                        # a parameter point's value, over its range
BAR_1, BAR_3, AT_8_99, BAR_9 = 38400, 46080, 69082, 69120


def lanes(key: str) -> list:
    bundle = source(key)
    return [(a.track, [(ln.parameter, ln.slot, ln.relative, ln.points) for ln in a.lanes]) for a in read_automation(data(bundle), count(bundle))]


def volume(key: str) -> list[tuple]:
    """The Volume lane's points on the track, not in its region."""
    bundle = source(key)
    (lane,) = [ln for a in read_automation(data(bundle), count(bundle)) for ln in a.lanes if ln.parameter == "Volume" and not ln.relative and not ln.region]
    return [(p.tick, p.value) for p in lane.points]


def ends(stem: str) -> dict[tuple, list]:
    """Each lane's points in Logic's save that are not a ramp's own."""
    bundle = source(PAIRS[stem][1])
    return {(a.track, ln.parameter): [(p.tick, p.value) for p in ln.points if not p.ramp]
            for a in read_automation(data(bundle), count(bundle)) for ln in a.lanes}


def gains(key: str) -> list[float]:
    payload = song_events(project_records(data(source(key))), count(source(key)))
    return [read_params(payload[at:at + 80]).gain for at in entry_offsets(payload)]


def aux(key: str) -> tuple[bool, str | None]:
    raw = data(source(key))
    owner, channel = next((o, c) for o, c in channels(raw).items() if c.label == "Aux 1")
    return channel.stereo_input, input_labels(raw).get(owner)


@_goldens.needs(*(key for pair in PAIRS.values() for key in pair))
class WritesKeptTest(unittest.TestCase):
    def test_every_lane_is_kept_point_for_point(self):
        for stem, (ours, logic) in PAIRS.items():
            with self.subTest(stem):
                self.assertEqual(lanes(ours), lanes(logic))
        self.assertGreater(sum(len(ls) for _t, ls in lanes(PAIRS["automation-lanes-set"][0])), sum(len(ls) for _t, ls in lanes(PAIRS["automation-lanes-cleared"][0])))

    def test_a_fader_under_a_lane_goes_back_to_it_in_touch_and_latch(self):
        for stem in ("levels-lane-touch", "levels-lane-latch"):
            self.assertEqual(tuple(map(fader, PAIRS[stem])), (WRITTEN_FADER, LANE_END), stem)

    def test_logic_kept_the_gains(self):
        ours, logic = map(gains, PAIRS["regions-gain-three"])
        self.assertEqual(ours, logic)
        self.assertEqual(sorted(g for g in logic if g), sorted(GAINS.values()))

    def test_logic_kept_the_auxs_width_and_its_bus(self):
        self.assertEqual([tuple(map(aux, PAIRS[stem])) for stem in ("width-aux-mono-word", "width-aux-stereo-word")],
                         [((False, "Bus 1"),) * 2, ((True, "Bus 1"),) * 2])

    def test_a_ride_is_moved_and_the_fader_follows_its_lane(self):
        """The stored fader was left on the lane's old value; with automation on, Logic's save puts it on the lane's new one."""
        ours, logic = (volume(key) for key in RIDE)
        self.assertEqual(ours, logic)
        self.assertEqual([tick for tick, _v in logic], [tick for tick, _v in volume(RIDE_START)])
        self.assertEqual([v for _t, v in logic], [75, 75, 50])
        for (_t, was), (_u, now) in zip(volume(RIDE_START), logic, strict=True):
            self.assertAlmostEqual(position_db(now) - position_db(was), MOVED_DB, delta=WORD_DB)
        self.assertEqual(tuple(map(fader, RIDE)), (60, 50))

    def test_each_ramp_runs_between_the_points_asked_for(self):
        self.assertEqual(ends("automation-ramp-volume"), {("Audio 2", "Volume"): [(BAR_1, 90), (BAR_3, 60)]})
        self.assertEqual(ends("automation-ramp-pan"), {
            ("Guitar 1", "Pan"): [(BAR_1, 54), (AT_8_99, 54), (BAR_9, 0)],
            ("Guitar Verb", "Pan"): [(BAR_1, 74), (AT_8_99, 74), (BAR_9, 64)], ("Guitar 2", "Pan"): [(BAR_9, 127)]})
        found = ends("automation-ramp-parameter")
        self.assertEqual([[tick for tick, _v in points] for points in found.values()], [[BAR_1, BAR_3]] * 2)

    def test_a_button_typed_off_and_on_is_two_points_and_no_slope(self):
        bundle = source(PAIRS["automation-button-typed"][1])
        (lane,) = [ln for a in read_automation(data(bundle), count(bundle)) for ln in a.lanes]
        self.assertEqual([(p.tick, round(p.value, 6), p.ramp) for p in lane.points], [(BAR_1, OFF, False), (BAR_3, ON, False)])

    def test_the_owners_ride_is_moved_as_written(self):
        if missing := [key for key in HIS_RIDE if _goldens.path(key) is None]:
            self.skipTest(f"golden(s) not on this machine: {', '.join(missing)}")
        ours, logic = map(lanes, HIS_RIDE)
        self.assertEqual(ours, logic)
        self.assertNotEqual(logic, lanes(_goldens.fact(HIS_RIDE[0], "input")))


if __name__ == "__main__":
    unittest.main()
