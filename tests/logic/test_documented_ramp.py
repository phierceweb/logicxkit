"""What `docs/commands.md` and the CHANGELOG say `automation --set` puts between two points, held word for word beside the rule it
states, and the rule run over generated pairs and through the command. Skips without the public corpus."""

import random
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import _goldens
from _data import needs
from _cli import count, data, refused, run, written

from logicxkit.au.services.tables import load_table
from logicxkit.logic._automation_cmd import _apply
from logicxkit.logic._edit import CommandError
from logicxkit.logic.services.arrange.groups import FADER_IDS
from logicxkit.logic.services.mixer.plugin_params import load_tables
from logicxkit.logic.services.regions.automation import CURVE_FLAGS_AT, CURVE_OFF, is_fader_point, read_automation
from logicxkit.logic.services.regions.automation_ramp import fader_ramp, param_ramp
from logicxkit.logic.services.regions.automation_write import set_lane
from logicxkit.logic.services.song.events import events
from logicxkit.logic.services.song.signature import meter
from logicxkit.logic.services.stream.stream import HEADER, project_records

DOC = Path(__file__).resolve().parents[2] / "docs" / "commands.md"
SENTENCES = (
    "Between two points of different values `--set` writes points like those Logic draws a slope with, on Volume, ±Volume, Pan and "
    "plug-in parameters, and the report says how many (`N point(s) between`).",
    "Mute, Solo and the plug-in parameters whose table calls them a switch or a list of choices hold a value until the next point, "
    "and so does one that takes `on` and `off`, with every value typed so.",
    "To hold one on a lane that slopes, give it again just before the change: `90@1,90@4.99,60@5`.",
    "The listing marks each point in between `(ramp point)` and counts them (`\"ramp\": true` in `--json`).")
LOGGED = (SENTENCES[0].replace("`--set`", "`automation --set`"), *SENTENCES[1:3])
PROJECT, TRACK, FRACTION = "snap-ours", "Audio 2", 65536
BAR = 3840
CLOSEST = 15
CASES, TYPED_CASES = 4000, 160
UNITS = {None: True, "generic": True, "custom": True, "bool": False, "indexed": False}     # whether a number slopes there; None, no table


def wrong(points, made, top, most_a_step) -> str | None:
    """What is not a slope from each of ``points`` to the next in ``made``: worked out from the two ends alone."""
    asked = sorted(points)
    if [(t, v) for t, v, _f, m in made if not m] != asked:
        return "the points asked for are not all there as given"
    at = [t + f / FRACTION for t, _v, f, _m in made]
    if at != sorted(set(at)):
        return "two points at one place, or out of order"
    for (start, a), (end, b) in zip(asked, asked[1:], strict=False):
        between = [(t, v, f) for t, v, f, m in made if m and start <= t < end]
        if bool(between) != (a != b and end - start > 1):
            return f"{len(between)} between {a} at {start} and {b} at {end}"
        for t, v, _f in between:
            if abs(v - (a + (b - a) * (t - start) / (end - start))) > top / 2 ** 30:
                return f"{v} at {t} is off the line"
        ticks = [start, *(t + f / FRACTION for t, _v, f in between), end]
        gaps = [y - x for x, y in zip(ticks, ticks[1:], strict=False)]
        if len(between) > 1:
            if min(gaps[:-1]) < CLOSEST - 1e-4 or max(gaps) - min(gaps[:-1]) > 1e-3:
                return "not evenly spaced, or closer than Logic puts them"
            if gaps[0] > CLOSEST + 1e-3 and abs(b - a) * gaps[0] / (end - start) > most_a_step * 1.001:
                return "steps larger than Logic's"
    return None


class RampRuleTest(unittest.TestCase):
    def test_generated_pairs_slope(self):
        rng, kinds = random.Random(7), {"equal": 0, "touching": 0, "closest": 0, "wide": 0}
        for _ in range(CASES):
            ticks, tick = [], rng.randrange(38400, 80000)
            for _n in range(rng.randrange(1, 4)):
                ticks.append(tick)
                tick += rng.choice((1, 2, 3, 14, 15, 29, 30, 31, rng.randrange(1, 400), rng.randrange(1, 30000)))
            fader = rng.choice((FADER_IDS["Volume"], FADER_IDS["Pan"], None))
            top, value = (127, lambda: rng.choice((0, 127, rng.randrange(128)))) if fader is not None else (1, lambda: rng.choice((0.0, rng.random())))
            points = [(t, value()) for t in ticks]
            for (t, a), (u, b) in zip(points, points[1:], strict=False):
                kinds["equal"] += a == b
                kinds["touching"] += u - t == 1
                kinds["closest"] += u - t < 30
                kinds["wide"] += u - t > 1000
            made = param_ramp(points) if fader is None else fader_ramp(points[::-1], fader)
            if fader is None:                                  # a value lands on 1/2^31
                points = [(t, round(v * 2 ** 31) / 2 ** 31) for t, v in points]
            step = {FADER_IDS["Volume"]: 1 / 32, FADER_IDS["Pan"]: 1}.get(fader, 1 / 128)
            self.assertIsNone(wrong(points, made, top, step), points)
        self.assertGreater(min(kinds.values()), 40, kinds)

    def test_a_point_past_the_last_tick_is_refused_before_any_is_made(self):
        for tick in (-1, 1 << 31, 1 << 60):
            with self.assertRaisesRegex(ValueError, "a point's tick is 0 to"):
                fader_ramp([(0, 90), (tick, 60)], FADER_IDS["Volume"])


def lanes(test, *specs):
    """Each spec set on a copy -> (the report, {lane: points})."""
    with tempfile.TemporaryDirectory() as tmp:
        sets = [x for s in specs for x in ("--set", f"{TRACK}:{s}")]
        dest = written(test, "automation", PROJECT, *sets, out=Path(tmp) / "a")
        out = run("automation", _goldens.path(PROJECT), *sets, "--out", Path(tmp) / "b")[1]
        found = {ln.parameter: ln.points for a in read_automation(data(dest), count(dest)) if a.track == TRACK
                 for ln in a.lanes if not ln.region}
        listed, rows = run("automation", dest)[1], run("automation", dest, "--json")[1]
    return out, found, listed, rows


@_goldens.needs(PROJECT)
class RampCommandTest(unittest.TestCase):
    def test_the_document_says_so(self):
        for doc, sentences in ((DOC, SENTENCES), (DOC.parents[1] / "CHANGELOG.md", LOGGED)):
            text = " ".join(doc.read_text(encoding="utf-8").split())
            for sentence in sentences:
                with self.subTest(sentence, doc=doc.name):
                    self.assertIn(sentence, text)

    def test_a_lane_that_slopes_says_how_many_it_wrote(self):
        for spec, lane, many in (("Volume=90@1,60@5", "Volume", 959), ("±Volume=64@1,80@5", "± Volume", 511),
                                 ("Pan=64@1,0@5", "Pan", 63), ("slot 1 Threshold=-30@1,-12@5", "insert 1 parameter 0", 36),
                                 ("slot 3 Threshold=-20@1,-10@5", "insert 3 parameter 1", 21)):
            with self.subTest(spec):
                out, found, listed, rows = lanes(self, spec)
                points = found[lane]
                self.assertEqual((len(points) - 2, sum(p.ramp for p in points)), (many, many))
                self.assertIn(f", {many} point(s) between\n", out)
                self.assertIn(f"{many + 2} point(s), {many} of them ramp points\n", listed)
                self.assertEqual(listed.count("   (ramp point)\n"), many)
                self.assertEqual(rows.count('"ramp": true'), many)

    def test_halfway_the_fader_reads_halfway(self):
        points = lanes(self, "Volume=90@1,60@5")[1]["Volume"]
        self.assertEqual([p.value for p in points if p.tick == points[0].tick + 2 * BAR], [75])

    def test_a_lane_that_holds_gets_nothing_between(self):
        for spec, lane in (("Mute=0@1,1@5", "Mute"), ("Solo=0@1,1@5", "Solo"), ("slot 1 Auto Release=off@1,on@5", "insert 1 parameter 13"),
                           ("slot 3 auto_release=off@1,on@5", "insert 3 parameter 7")):
            with self.subTest(spec):
                out, found, listed, _rows = lanes(self, spec)
                self.assertEqual([p.ramp for p in found[lane]], [False, False])
                self.assertNotIn("between", out)
                self.assertNotIn("ramp", listed)

    def test_generated_parameter_lanes_typed_on_or_off_switch(self):
        """What is typed decides over a parameter no table calls a switch: `on` and `off` alone, numbers alone, both."""
        rng, seen = random.Random(11), Counter()
        d = data(PROJECT)
        bars, folder = meter(d), next(a.track_object for a in read_automation(d) if a.track == TRACK)
        said = {"on": 1.0, "off": 0.0}
        for n in range(TYPED_CASES):
            unit, how = rng.choice(list(UNITS)), ("typed", "numbers", "both")[n % 3]
            at = sorted(rng.sample(range(1, 40), rng.choice((2, 2, 3, 4))))                       # quarter bars
            words = [rng.choice(("on", "off", "On", "OFF")) if how == "typed" else rng.choice("01") for _ in at]
            if how == "both":
                k = rng.randrange(len(at))
                words = [rng.choice(("on", "off")) if j == k else w for j, w in enumerate(words)]
            values = [said.get(w.lower()) if w.lower() in said else float(w) for w in words]
            table = unit and {"params": [{"id": 1, "name": "Mode", "unit": unit, "min": 0, "max": 1}]}
            spec = ",".join(f"{w}@{1 + q / 4:g}" for w, q in zip(words, at, strict=True))
            with self.subTest(spec, unit=unit), mock.patch("logicxkit.logic._automation_cmd.load_table", return_value=table):
                made, line = _apply(d, None, "set", f"{TRACK}:slot 3 1={spec}", bars)
                (points,) = [ln.points for a in read_automation(made) if a.track_object == folder for ln in a.lanes
                             if ln.parameter == "insert 3 parameter 1"]
                asked = [(38400 + q * BAR // 4, v) for q, v in zip(at, values, strict=True)]
                slopes = how != "typed" and UNITS[unit] and len(set(values)) > 1
                self.assertEqual([(p.tick, round(p.value, 6)) for p in points if not p.ramp], asked)
                self.assertEqual((any(p.ramp for p in points), "between" in line), (slopes, slopes))
                seen[how, UNITS[unit], len(set(values)) > 1] += 1
        self.assertGreater(min(seen[how, table, True] for how in ("typed", "numbers", "both") for table in (True, False)), 5, seen)

    def test_generated_parameters_that_take_on_and_off_switch_when_typed_so(self):
        """Every measured parameter of two of Logic's own plug-ins, and third-party ones of each kind and range. One that does not take
        both `on` and `off` is refused by name, unless every value typed is one it takes."""
        rng, seen, d = random.Random(23), Counter(), data(PROJECT)
        bars, folder = meter(d), next(a.track_object for a in read_automation(d) if a.track == TRACK)
        stock = [(slot, p.name, None) for slot, number in ((1, 154), (2, 179)) for p in load_tables()[number].params]
        third = [(3, "Mode", {"params": [{"id": 1, "name": "Mode", "unit": unit, "min": lo, "max": hi}]})
                 for unit in ("generic", "custom", "bool", "indexed") for lo, hi in ((0, 1), (-20, 20), (0, 0.5), (1, 9), (2, 8))]

        def typed(slot, name, table, values):
            """The points of the lane, or the refusal."""
            spec = ",".join(f"{v}@{n}" for n, v in enumerate(values, 1))
            with mock.patch("logicxkit.logic._automation_cmd.load_table", return_value=table):
                try:
                    made, _line = _apply(d, None, "set", f"{TRACK}:slot {slot} {name}={spec}", bars)
                except CommandError as e:
                    return str(e)
            return next(ln.points for a in read_automation(made) if a.track_object == folder for ln in a.lanes
                        if ln.slot == slot and {round(p.tick) for p in ln.points if not p.ramp} == {38400 + BAR * n for n in range(len(values))})

        for slot, name, table in stock + third:
            takes = not isinstance(typed(slot, name, table, ("off", "on")), str)
            for values in (("on", "off"), *(tuple(rng.choice(("on", "off")) for _ in range(rng.choice((2, 3, 5)))) for _ in range(3))):
                with self.subTest(name, slot=slot, table=table, values=values):
                    got = typed(slot, name, table, values)
                    if takes:
                        self.assertEqual([p.ramp for p in got], [False] * len(values))
                    elif isinstance(got, str):
                        self.assertRegex(got, f"^{re.escape(name)}(:| takes a number, not on/off; )")
                    seen["stock" if slot < 3 else "third-party", takes] += 1
        self.assertGreater(min(seen[kind, takes] for kind in ("stock", "third-party") for takes in (True, False)), 7, seen)

    def test_a_parameter_typed_on_and_off_is_written_as_two_points_at_the_command_line(self):
        for spec, between in (("slot 3 1=off@1,on@3", 0), ("slot 3 1=0@1,1@3", 127), ("slot 3 1=off@1,1@3", 127)):
            with self.subTest(spec), mock.patch("logicxkit.logic._automation_cmd.load_table", return_value=None):
                out, found, listed, _rows = lanes(self, spec)
                self.assertEqual([round(p.value, 6) for p in found["insert 3 parameter 1"] if not p.ramp], [0.0, 1.0])
                self.assertEqual((sum(p.ramp for p in found["insert 3 parameter 1"]), "between" in out, "ramp" in listed), (between, between > 0, between > 0))

    def test_a_fader_point_holds_the_part_of_a_position(self):
        d = data(PROJECT)
        folder = next(a.track_object for a in read_automation(d) if a.track == TRACK)
        out = set_lane(d, folder, FADER_IDS["Volume"], [(38400, 89.75), (42240, 60, 0, CURVE_OFF)])
        found = [e.head for r in project_records(out) if r.tag == b"qSvE" for e in events(r.raw[HEADER:]) if is_fader_point(e)]
        self.assertEqual([(int.from_bytes(h[8:12], "little"), h[CURVE_FLAGS_AT]) for h in found], [(89 * 2 ** 24 + 3 * 2 ** 22, 0), (60 * 2 ** 24, CURVE_OFF)])
        (points,) = [ln.points for a in read_automation(out) if a.track == TRACK for ln in a.lanes if ln.fader == FADER_IDS["Volume"]]
        kept = set_lane(out, folder, FADER_IDS["Volume"], [(p.tick, p.value, p.fraction, p.flags) for p in points])
        self.assertEqual([ln.points for a in read_automation(kept) if a.track == TRACK for ln in a.lanes if ln.fader == FADER_IDS["Volume"]], [points])

    def test_a_value_given_again_before_the_change_holds(self):
        points = lanes(self, "Volume=90@1,90@4.99,60@5")[1]["Volume"]
        change = [p for p in points if p.value == 90 and not p.ramp][-1]
        self.assertEqual([p.value for p in points if p.position < change.position], [90])
        self.assertLess(points[-1].tick - change.tick, BAR / 64)

    def test_a_switch_given_a_number_is_told_what_it_takes(self):
        with tempfile.TemporaryDirectory() as tmp:
            refused(self, "automation", PROJECT, "--set", f"{TRACK}:slot 1 Auto Release=0@1,1@5", out=Path(tmp),
                    why="Auto Release takes on or off, not 0; Compressor's Auto Release is a switch")


@needs("au", "FabF_FC2p.json")
@_goldens.needs(PROJECT)
class AuTableTest(unittest.TestCase):
    def test_an_au_parameter_holds_where_its_table_calls_it_a_switch_or_a_list(self):
        table = load_table("FabF", "FC2p")
        for unit, slopes in (("bool", False), ("indexed", False), ("generic", True), ("custom", True)):
            params = [{**p, "unit": unit} if p["id"] == 1 else p for p in table["params"]]
            with self.subTest(unit), mock.patch("logicxkit.logic._automation_cmd.load_table", return_value={**table, "params": params}):
                self.assertEqual("point(s) between" in lanes(self, "slot 3 1=-20@1,-10@5")[0], slopes)

if __name__ == "__main__":
    unittest.main()
