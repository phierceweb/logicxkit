"""Logic 13.0.1's own Track > Delete Track and New Track With Duplicate Settings (2026-12-23), one save a step on a project
built from a blank 13.0 save. The rows read from each save are the rows Logic's window listed after the step (`shown`, read
from its accessibility tree); a deleted track is gone and nothing else moves; a double sits under its original, in its
stack and its group, with its plug-ins, sends, fader and pan."""

import unittest

import _goldens
from _cli import count, data

from logicxkit.logic.services.arrange.groups import read_groups
from logicxkit.logic.services.arrange.stacks import read_stacks, read_tracks
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.levels import read_levels
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import read_sends

GONE = tuple(f"gone-t{step}-13-0-1-logic" for step in ("01-base", "02-audio", "03-instrument", "04-in-summing"))
DOUBLED = tuple(f"dup-a{step}-13-0-1-logic" for step in ("01-base", "02-flat", "03-folder", "04-summing", "05-instrument", "06-group"))
DELETES = ("Audio 1", "Keys", "Audio 2")                     # the track each delete step took, in step order
DOUBLES = (("Audio 1", "Audio 5"), ("Audio 2", "Audio 6"), ("Audio 3", "Audio 7"), ("Keys", "Keys"), ("Audio 4", "Audio 8"))
OUTPUT = "Stereo Out"                                        # the one row Logic's track list does not show


def rows(key: str) -> list[dict]:
    return read_tracks(data(key), count(key))


def names(key: str) -> list[str]:
    return [r["name"] for r in rows(key)]


def strips(key: str) -> dict[str, dict]:
    """label -> what its channel strip holds."""
    d = data(key)
    labels = {owner: c.label for owner, c in channels(d).items()}
    levels, sends = read_levels(d), read_sends(d)
    out = {label: {"plug-ins": [], "sends": sorted(s.bus for s in sends.get(owner, [])),
                   "level": {k: levels[owner][k] for k in ("fader_fixed", "pan", "mute", "solo")} if owner in levels else None}
           for owner, label in labels.items()}
    for ref, _payload in slot_payloads(d):
        out[ref.channel]["plug-ins"].append(ref.name)
    return out


@_goldens.needs(*GONE, *DOUBLED)
class RowsAsLogicShowedThemTest(unittest.TestCase):
    def test_each_save_reads_as_its_facts_and_as_logics_window_listed_it(self):
        shown = 0
        for key in (*GONE, *DOUBLED):
            with self.subTest(key):
                self.assertEqual(names(key), _goldens.fact(key, "track_names"))
                self.assertEqual(names(key)[-1], OUTPUT)
                if window := _goldens.fact(key, "shown"):
                    self.assertEqual(names(key)[:-1], window["rows"])
                    shown += 1
        self.assertEqual(shown, len(DELETES) + len(DOUBLES))


@_goldens.needs(*GONE)
class DeletedTrackTest(unittest.TestCase):
    def test_the_track_is_gone_and_the_rest_keep_their_order(self):
        for before, after, track in zip(GONE[:-1], GONE[1:], DELETES, strict=True):
            with self.subTest(track):
                self.assertEqual(names(after), [name for name in names(before) if name != track])
                self.assertEqual(names(before).count(track), 1)

    def test_a_summing_stack_stays_with_the_member_left(self):
        (stack,) = read_stacks(data(GONE[3]), count(GONE[3]))
        held = {r["key"]: r["name"] for r in rows(GONE[3])}
        self.assertEqual((stack.name, stack.kind, [held[key] for key, _n in stack.members]), ("Sum", "summing", ["Audio 3"]))

    def test_the_deleted_tracks_strip_is_not_read_any_more(self):
        for before, after, track in zip(GONE[:-1], GONE[1:], DELETES, strict=True):
            with self.subTest(track):
                label = next(r["label"] for r in rows(before) if r["name"] == track)
                self.assertNotIn(label, {r["label"] for r in rows(after)})


@_goldens.needs(*DOUBLED)
class DoubledTrackTest(unittest.TestCase):
    def pairs(self):
        for before, after, (track, double) in zip(DOUBLED[:-1], DOUBLED[1:], DOUBLES, strict=True):
            at = names(before).index(track)
            yield before, after, track, double, at

    def test_the_double_is_the_row_under_its_original(self):
        for before, after, track, double, at in self.pairs():
            with self.subTest(track):
                was = names(before)
                self.assertEqual(names(after), was[:at + 1] + [double] + was[at + 1:])

    def test_it_is_inside_the_stack_its_original_is_in(self):
        for _before, after, track, _double, at in self.pairs():
            with self.subTest(track):
                original, double = rows(after)[at], rows(after)[at + 1]
                self.assertEqual((double["depth"], double["member"]), (original["depth"], original["member"]))
        self.assertEqual([(s.name, s.kind, len(s.members)) for s in read_stacks(data(DOUBLED[-1]), count(DOUBLED[-1]))],
                         [("Fold", "folder", 2), ("Sum", "summing", 2)])

    def test_it_is_a_strip_of_its_own_with_the_originals_plug_ins_sends_fader_and_pan(self):
        for before, after, track, _double, at in self.pairs():
            with self.subTest(track):
                original, double = rows(after)[at]["label"], rows(after)[at + 1]["label"]
                held = strips(after)
                self.assertNotEqual(original, double)
                self.assertNotIn(double, {r["label"] for r in rows(before)})
                self.assertEqual(held[double], held[original])
                self.assertEqual(held[original], strips(before)[original])

    def test_the_double_of_a_grouped_track_joins_its_group(self):
        ids = {r["name"]: r["object_id"] for r in rows(DOUBLED[-1])}
        before, after = ([(g.name, g.members) for g in read_groups(data(key))] for key in DOUBLED[-2:])
        self.assertEqual((before, after), ([("Rhythm", (ids["Audio 4"],))], [("Rhythm", (ids["Audio 4"], ids["Audio 8"]))]))

    def test_the_first_original_has_something_of_each_kind_to_copy(self):
        strip, plain = (strips(DOUBLED[1])[label] for label in ("Audio 1", "Audio 4"))
        self.assertEqual((strip["plug-ins"], strip["sends"]), (["Compressor", "Gain"], [1]))
        self.assertEqual([k for k in ("fader_fixed", "pan") if strip["level"][k] != plain["level"][k]], ["fader_fixed", "pan"])


if __name__ == "__main__":
    unittest.main()
