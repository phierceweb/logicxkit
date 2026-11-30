"""On every public Logic 12 and 13.0 save the slot base is one past the most sends any channel carries, never under
two (`slotkeys.base_for_sends`), and every channel's sends sit on keys 0 upward with none skipped
(`slotkeys.sends_unbroken`), so the base is two past the highest send key as well."""

import unittest
from collections import Counter

import _goldens
from goldens.test_shown_mirror import logics_saves

from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.slotkeys import BASE_LOWERED_ON, base_for_sends, sends_unbroken
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.stream.validate import file_format
from logicxkit.logicx import project_data


class SlotBaseGolden(unittest.TestCase):
    def test_the_base_is_one_past_the_most_sends_and_two_past_the_highest_send_key_on_every_logic_save(self):
        most = Counter()
        for key in logics_saves():
            path = _goldens.path(key)
            data = project_data(path) if path is not None else b""
            if not data or file_format(data) not in BASE_LOWERED_ON:
                continue
            keys = [s.key for sends in read_sends(data).values() for s in sends]
            with self.subTest(key):
                self.assertEqual(slot_index_base(data), base_for_sends(data))
                self.assertTrue(sends_unbroken(data))
                self.assertEqual(slot_index_base(data), max(max(keys, default=-1) + 2, 2))
            most[max((len(sends) for sends in read_sends(data).values()), default=0)] += 1
        if not most:
            self.skipTest("no public corpus")
        self.assertGreater(sum(most.values()), 700)
        self.assertEqual(sorted(n for n in most if most[n]), [0, 1, 2, 3])                # each count of sends is met


if __name__ == "__main__":
    unittest.main()
