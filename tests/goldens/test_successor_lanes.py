"""A Pro-C 2 slot's automation lanes carried by parameter id when the slot is replaced by its
successor, on a save that holds four of them. The donor is a fixture record, so this reads the
lanes and the report, never the slot Logic would load."""

import unittest

import _goldens

from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.insert_lanes import insert_lanes
from logicxkit.logicx import project_data
from logic.test_replace_successor import pro_c_3_donor
from logic.test_transplant_ids import STEREO

LANES = "auto-lanes"
LABEL, AT = "Audio 2", 3
MOVED = {1: 1, 2: 4, 5: 7, 8: 10}                       # threshold, ratio, attack, lookahead


def lanes(data: bytes) -> dict[int, tuple]:
    return {lane.param_index: lane.points for lane in insert_lanes(data, owner_by_label(data, LABEL), AT)}


@_goldens.needs(LANES)
class SuccessorLanesTest(unittest.TestCase):
    def setUp(self):
        self.data = project_data(_goldens.path(LANES))
        self.owner = owner_by_label(self.data, LABEL)
        self.before = lanes(self.data)

    def test_each_lane_moves_to_the_successors_id_with_its_points(self):
        self.assertEqual(set(self.before), set(MOVED))
        out, lines = replace_slot(self.data, self.owner, AT, pro_c_3_donor(STEREO), id_offsets=(), translate=True)
        self.assertEqual(lanes(out), {MOVED[index]: points for index, points in self.before.items()})
        carried = [line.strip() for line in lines if line.strip().startswith("lane ")]
        self.assertEqual(sorted(carried), sorted(
            f"lane insert {AT} parameter {old} -> insert {AT} parameter {new}: {len(self.before[old])} point(s) carried"
            for old, new in MOVED.items()))

    def test_kept_lanes_stay_on_their_numbers_and_the_report_says_whose_they_now_are(self):
        out, lines = replace_slot(self.data, self.owner, AT, pro_c_3_donor(STEREO), id_offsets=(), translate=True,
                                  keep_automation=True)
        self.assertEqual(lanes(out), self.before)
        self.assertIn(f"    automation: 4 lane(s) kept on slot {AT} as they were; they address Pro-C 3's parameters of "
                      "those numbers, not Pro-C 2's", lines)

    def test_without_translation_the_lanes_drop_as_for_any_replacement(self):
        out, lines = replace_slot(self.data, self.owner, AT, pro_c_3_donor(STEREO), id_offsets=())
        self.assertEqual(lanes(out), {})
        self.assertTrue(any("lane(s) of the old plug-in dropped" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
