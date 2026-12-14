"""The rules `docs/commands.md` states for a Pro-C 2 replaced by a Pro-C 3 and for a lookahead set into a
Pro-C 3. Each sentence is held here word for word beside the rule it states, written from the sentence alone,
and the rule is run over generated Pro-C 2 states: Expert Mode on and off, the mid band on Auto and manual,
each cut on and off, lookahead on and off, Auto Gain and Audition on and off, a stereo link on both sides of
100%; a lane on every Pro-C 2 parameter; and lookahead values against every Maximum Lookahead."""

import random
import re
import struct
import unittest
from pathlib import Path

from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.plugin_library import Donor
from logicxkit.logic.services.regions.automation import Lane, Point
from logicxkit.logic.services.translate.successor import carry_lane, convert, load_successors
from logicxkit.logic.services.translate.translate import load_maps, read_settings
from logicxkit.logic.services.translate.translate_write import write_settings
from logicxkit.utils.data import PACKAGED
from logic.test_successor import COPIED, MANUAL_MID, expected, pro_c_2_state
from logic.test_replace_successor import DEFAULTS, OWNER, _code, f32, fab_slot, project, slot_values
from logic.test_successor import EXPERT as GATED
from logic.test_translate_proc3 import blob_values, proc3_payload

ROOT = Path(__file__).resolve().parents[2]
SIDE_CHAIN_OFF = ("With Pro-C 2's Expert Mode off, its side-chain settings are not carried and Pro-C 3's side chain stays "
                  "at its defaults.")
LOOKAHEAD = "A Pro-C 2 with lookahead on gets Maximum Lookahead 20 ms in Pro-C 3, and one with it off gets Off."
LANES = "A lane on a setting that does not cross is dropped, with a line naming it."
REPORT = ("The report names what Pro-C 3 cannot follow: with Expert Mode on, a mid band on Auto while both cuts are on "
          "and Audition Side Chain switched on; with it off, Auto Gain under a stereo link above 100%.")
SET = ("A lookahead set into a Pro-C 3 above its Maximum Lookahead sets the maximum to 20 ms and says so; one within it "
       "leaves the maximum as it is.")
WHOLE = ("From a plug-in to its successor the swap carries the whole state, not the vocabulary's items: "
         "`swap-plugin --from \"Pro-C 2\" --to \"Pro-C 3\"`, and `replace-plugin --plugin \"Pro-C 3\" --translate` on a "
         "Pro-C 2 slot, write Pro-C 3's whole state from the Pro-C 2's.")
LOGGED = "`swap-plugin` and `replace-plugin --translate` write a Pro-C 3's whole state from the Pro-C 2 it replaces."
SENTENCES = ([("docs/commands.md", s) for s in (WHOLE, SIDE_CHAIN_OFF, LOOKAHEAD, LANES, REPORT, SET)]
             + [("CHANGELOG.md", LOGGED)])

SUCCESSOR = load_successors([PACKAGED / "translate"])[0]
PRO_C_3 = next(m for m in load_maps([PACKAGED / "translate"]) if m.plugin == "Pro-C 3")
# Pro-C 3's side chain by parameter id: input, level, the host trigger, the stereo link and its mode and
# speakers, the six EQ bands, audition
SIDE_CHAIN = (*range(21, 32), *range(32, 86), 86)
EXPERT, AUTO_GAIN, LINK, LOW_CUT, MID_AUTO, HIGH_CUT, AUDITION, LOOKAHEAD_ON = 15, 14, 18, 20, 23, 29, 32, 41
MAXIMUM, OFF, TWENTY_MS = 95, 0.0, 5.0
ALLOWED = (0, 1, 2, 5, 10, 20)                       # Maximum Lookahead's milliseconds by index


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def crosses(index: int, pairs: dict[int, float]) -> bool:
    """Whether Pro-C 2's setting ``index`` reaches Pro-C 3's state, by the measured rules `test_successor` spells."""
    manual_mid = pairs[EXPERT] and not pairs[MID_AUTO] and index in (*MANUAL_MID, 28)
    return index in COPIED or index in (0, LOOKAHEAD_ON) or bool(pairs[EXPERT] and index in GATED) or bool(manual_mid)


def states(count: int = 600) -> list[dict[int, float]]:
    rng = random.Random(21)
    return [pro_c_2_state(rng) for _ in range(count)]


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


class WholeStateTest(unittest.TestCase):
    def test_every_value_is_the_one_the_pro_c_2s_state_gives_whatever_the_donor_held(self):
        rng = random.Random(23)
        for pairs in states(200):
            pairs = dict(enumerate(f32(pairs.values())))
            held = struct.pack("<100f", *(rng.uniform(0, 1) for _ in range(100)))
            blob = b"FFBS" + struct.pack("<II", 1, 100) + held + b"FC3p" + bytes(8)
            raw = fab_slot(9, 4, 7, {"subtype": _code("FC3p"), "FabFilterPluginState": blob})
            donor = Donor("au-FabF-FC3p-v5", raw, "au", 5, name="Pro-C 3", component=("aumf", "FC3p", "FabF"))
            out, _lines = replace_slot(project(pairs), OWNER, 1, donor, id_offsets=(), translate=True)
            with self.subTest(pairs=pairs):
                self.assertEqual(slot_values(out), f32(expected(pairs, DEFAULTS)))


class SideChainTest(unittest.TestCase):
    def test_with_expert_mode_off_the_side_chain_is_pro_c_3s_default(self):
        off = [s for s in states() if not s[EXPERT]]
        self.assertGreater(len(off), 100)
        for pairs in off:
            values, _notes = convert(pairs, SUCCESSOR)
            with self.subTest(pairs=pairs):
                self.assertEqual([i for i in SIDE_CHAIN if values[i] != SUCCESSOR.defaults[i]], [])

    def test_the_sentence_decides_something(self):
        """With Expert Mode on the same states do move the side chain, so the rule above is not empty."""
        moved = [s for s in states() if s[EXPERT]
                 and any(convert(s, SUCCESSOR)[0][i] != SUCCESSOR.defaults[i] for i in SIDE_CHAIN)]
        self.assertGreater(len(moved), 100)


class LookaheadTest(unittest.TestCase):
    def test_lookahead_on_is_maximum_20_ms_and_off_is_off(self):
        seen = set()
        for pairs in states():
            values, _notes = convert(pairs, SUCCESSOR)
            with self.subTest(pairs=pairs):
                self.assertEqual(values[MAXIMUM], TWENTY_MS if pairs[LOOKAHEAD_ON] else OFF)
            seen.add(bool(pairs[LOOKAHEAD_ON]))
        self.assertEqual(seen, {True, False})


class ReportTest(unittest.TestCase):
    def stated(self, pairs: dict[int, float]) -> int:
        """How many things the sentence says the report names for this state."""
        if pairs[EXPERT]:
            return int(bool(pairs[MID_AUTO] and pairs[LOW_CUT] and pairs[HIGH_CUT])) + int(bool(pairs[AUDITION]))
        return int(bool(pairs[AUTO_GAIN] and pairs[LINK] > 0.5))             # a link of 0.5 is 100%

    def test_the_report_names_what_the_sentence_lists_and_nothing_else(self):
        counts = set()
        for pairs in states():
            _values, notes = convert(pairs, SUCCESSOR)
            with self.subTest(pairs=pairs):
                self.assertEqual(len(notes), self.stated(pairs))
            counts.add((bool(pairs[EXPERT]), len(notes)))
        self.assertEqual(counts, {(True, 0), (True, 1), (True, 2), (False, 0), (False, 1)})


class LaneTest(unittest.TestCase):
    def test_a_lane_either_crosses_or_is_dropped_with_a_line_naming_it(self):
        carried = dropped = 0
        for pairs in states(60):
            for index in range(46):
                lane = Lane(f"insert 1 parameter {index}", None, index, (Point(0, 0.25), Point(960, 0.75)), False, slot=1)
                notes: list[str] = []
                got = carry_lane(lane, pairs, SUCCESSOR, notes)
                with self.subTest(index=index, expert=pairs[EXPERT], auto=pairs[MID_AUTO]):
                    if not crosses(index, pairs):
                        self.assertIsNone(got)
                    if got is None:
                        dropped += 1
                        self.assertEqual(len(notes), 1)
                        self.assertIn(f"lane insert 1 parameter {index}", notes[0])
                        self.assertTrue(notes[0].endswith("dropped"))
                    else:
                        carried += 1
                        self.assertEqual((notes, len(got.points)), ([], 2))
        self.assertTrue(carried > 500 and dropped > 500, (carried, dropped))


class SetTest(unittest.TestCase):
    def test_a_lookahead_above_the_maximum_raises_it_and_one_within_leaves_it(self):
        rng, raised, kept = random.Random(22), 0, 0
        for _ in range(300):
            value, index = round(rng.uniform(0.0, 20.0), 2), rng.randrange(6)
            after, notes = write_settings(proc3_payload({MAXIMUM: float(index)}), PRO_C_3, {"lookahead": value})
            got = blob_values(after)[MAXIMUM]
            with self.subTest(value=value, index=index):
                if value > ALLOWED[index]:
                    raised += 1
                    self.assertEqual(got, TWENTY_MS)
                    self.assertTrue(len(notes) == 1 and "20 ms" in notes[0], notes)
                else:
                    kept += 1
                    self.assertEqual((got, notes), (float(index), []))
                self.assertAlmostEqual(read_settings(after, PRO_C_3).values["lookahead"], value, places=4)
        self.assertTrue(raised > 50 and kept > 50, (raised, kept))


if __name__ == "__main__":
    unittest.main()
