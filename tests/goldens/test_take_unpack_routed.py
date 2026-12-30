"""Logic 13.0.1's Unpack to Independent Tracks on the take folder of a track with an input, a bus for its output and a group
(2026-12-28): what the new track takes from it, past `test_take_choice.py`'s dressed track. Skips without the public corpus."""

import unittest

import _goldens
from goldens.test_take_choice import data, strip

from logicxkit.logic.services.arrange.groups import read_groups
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import channels, input_labels, output_labels
from logicxkit.logic.services.regions.audio_regions import read_audio_regions

FOLDED, UNPACKED = "takes-c27-dressed-routed-13-0-1-logic", "takes-c28-dressed-routed-unpack-13-0-1-logic"
NEW, OLD = "Audio 4", "Audio 1"


def routing(key: str, label: str) -> tuple[str | None, str | None]:
    raw = data(key)
    owner = next(o for o, c in channels(raw).items() if c.label == label)
    return input_labels(raw).get(owner), output_labels(raw).get(owner)


@_goldens.needs(FOLDED, UNPACKED)
class UnpackRoutedTest(unittest.TestCase):
    def test_the_new_track_takes_the_input_the_output_and_the_strip(self):
        self.assertEqual(routing(FOLDED, OLD), ("Input 2", "Bus 2"))
        self.assertEqual(routing(UNPACKED, NEW), routing(FOLDED, OLD))
        self.assertEqual(strip(UNPACKED, NEW), strip(FOLDED, OLD))

    def test_it_stands_under_the_old_one_in_the_same_stack(self):
        tracks = read_tracks(data(UNPACKED))
        self.assertEqual([(t["name"], t["depth"]) for t in tracks[:3]], [("Fold", 0), ("Lead", 1), (NEW, 1)])
        self.assertEqual(_goldens.fact(UNPACKED, "track_names")[:3], [t["name"] for t in tracks[:3]])

    def test_it_does_not_join_the_group(self):
        (was,), (now,) = read_groups(data(FOLDED)), read_groups(data(UNPACKED))
        self.assertEqual((now.name, now.members), (was.name, was.members))

    def test_each_region_is_named_for_the_folder_and_its_take(self):
        regions = read_audio_regions(data(UNPACKED))
        self.assertEqual([(r.track, r.name) for r in regions[:2]], [("Lead", "Audio 1: take-b"), (NEW, "Audio 1: take-a")])
        self.assertEqual([r["name"] for r in _goldens.fact(UNPACKED, "regions")], [r.name for r in regions])


if __name__ == "__main__":
    unittest.main()
