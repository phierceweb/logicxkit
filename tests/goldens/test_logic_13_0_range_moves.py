"""Which channels Logic 13.0 re-lays when it moves the slot key range of a staged write (2026-11-12, 2026-11-13):
every channel carrying keyed archives, and no other, has them moved down with the reference and its record shortened
a flag word per key moved; the archives move byte for byte but the pair a clear empties, which 13.0 regenerates."""

import unittest

import _goldens

from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.slots import archive_index, property_key_base
from logicxkit.logic.services.stream.keyflags import _is_channel
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

# staged write -> (Logic 13.0's re-save, keys the range moved, channels carrying archives, the channel a clear empties)
PAIRS = {
    "remove-plugin-ours-13-0": ("remove-plugin-ours-resave-13-0-logic", 1, 3, None),
    "replace-plugin-ours-13-0": ("replace-plugin-ours-resave-13-0-logic", 1, 3, None),
    "swap-plugin-ours-13-0": ("swap-plugin-ours-resave-13-0-logic", 1, 3, None),
    "clear-slots-ours-13-0": ("clear-slots-ours-resave-13-0-logic", 7, 3, "Audio 1"),
    "tracking-chains-comp-ours-13-0": ("tracking-chains-comp-ours-resave-13-0-logic", 1, 3, None),
    "send-remove-ours-13-0": ("send-remove-ours-resave-13-0-logic", 1, 2, None),
}
CLEARED_RECORD = 237


def layout(key: str):
    data = project_data(_goldens.path(key))
    labels = {o: c.label for o, c in channels(data).items()}
    archives, records = {}, {}
    for r in project_records(data):
        if r.tag == b"UCuA" and archive_index(r.raw):
            archives.setdefault(labels[r.owner], []).append((r.key, r.raw[HEADER:]))
        if _is_channel(r):
            records[labels[r.owner]] = len(r.raw) - HEADER
    return property_key_base(data), archives, records


@_goldens.needs(*PAIRS, *(v[0] for v in PAIRS.values()))
class RangeMoveReachesEveryChannelWithArchives(unittest.TestCase):
    def test_each_channel_carrying_archives_moves_and_no_other(self):
        for staged, (resave, by, carrying, cleared) in PAIRS.items():
            with self.subTest(staged):
                ref, archives, records = layout(staged)
                ref_after, archives_after, records_after = layout(resave)
                self.assertEqual(ref - ref_after, by)
                self.assertEqual(len(archives), carrying)
                self.assertEqual(set(archives_after), set(archives))
                changed = {c for c in records if records[c] != records_after.get(c)}
                self.assertEqual(changed, set(archives))
                for channel, pair in archives.items():
                    self.assertEqual([k - by for k, _ in pair], [k for k, _ in archives_after[channel]], channel)
                    self.assertEqual(records[channel] - records_after[channel], 4 * by, channel)
                    if channel != cleared:
                        self.assertEqual([b for _, b in pair], [b for _, b in archives_after[channel]], channel)
                if cleared:
                    self.assertNotEqual([b for _, b in archives[cleared]], [b for _, b in archives_after[cleared]])
                    self.assertEqual({records_after[c] for c in archives}, {CLEARED_RECORD})


if __name__ == "__main__":
    unittest.main()
