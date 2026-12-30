"""Choosing what a take folder plays in its own menu, on Logic 13.0.1 (2026-12-28, one choice a save): from a comp to a take and
back, and among the lanes of a folder of three takes and a comp. And unpacking a folder: onto a track a lane, with the lanes that did
not play muted, and from a track with a name, a colour, plug-ins, a send, a level, a pan and a stack."""

import unittest

import _goldens
from goldens.test_take_folders import as_fact, folders_of, on_track, stretches

from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.levels import read_levels
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.regions.audio_regions import read_audio_regions, region_records
from logicxkit.logic.services.regions.take_folders import LANE_SILENT
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

PACKED, COMP = "takes-a02-packed-13-0-1-logic", "takes-a04-comp-13-0-1-logic"
CHOICES = TAKE, BACK, MANY, THIRD, FIRST = tuple(f"takes-b{step}-13-0-1-logic" for step in (
    "01-comp-to-take", "02-take-to-comp", "03-three-tracks-packed", "04-third-lane", "05-first-lane"))
UNPACKED, MUTED, COMP_MUTED, DRESSED = tuple(f"takes-b{step}-13-0-1-logic" for step in (
    "06-unpack-take", "07-unpack-take-mute", "08-unpack-comp-mute", "09-dressed-unpack"))
DRESSED_FOLDER = "takes-dressed-ours-resave-13-0-1"
FLAGS_AT, MUTE_BIT = 5, 0x02
ENTRY_FLAG_AT, ENTRY_SILENT, ROW_MARK_AT, ROW_PLAYS = 12, 0x10, 43, 0x0C
ENTRY, ENTRY_LANE_AT, AUDIO_ENTRY = 80, 20, 0x24


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def lane_marks(key: str) -> list[tuple]:
    """Per lane: its row's silent bit and mark, its entries' flags and its region records' Mute bits, read from the raw records."""
    d = data(key)
    records = project_records(d)
    (folder,) = folders_of(key)
    triple = triple_by_slot(sequences(records), folder.slot)
    rows = [records[i].raw[HEADER:] for i in range(triple.start, triple.end) if records[i].tag == b"karT" and len(records[i].raw) > HEADER + 50]
    payload, pieces = records[triple.end].raw[HEADER:], region_records(records)
    out = []
    for lane, row in zip(folder.lanes, rows, strict=True):
        flags = {payload[at + ENTRY_FLAG_AT] for at in range(0, len(payload) - ENTRY + 1, ENTRY)
                 if payload[at] == AUDIO_ENTRY and payload[at + ENTRY_LANE_AT] == lane.number}
        mute = {bool(records[pieces[(r.file_slot, r.piece)]].raw[HEADER + FLAGS_AT] & MUTE_BIT) for r in lane.regions}
        out.append((lane.number, bool(int.from_bytes(row[:4], "little") & LANE_SILENT), row[ROW_MARK_AT], flags, mute))
    return out


def strip(key: str, label: str) -> dict:
    """What a channel holds: its plug-ins, sends, fader and pan."""
    d = data(key)
    owner = next(o for o, c in channels(d).items() if c.label == label)
    level = read_levels(d)[owner]
    return {"slots": [ref.name for ref, _p in slot_payloads(d) if ref.channel == label], "sends": [s.bus for s in read_sends(d).get(owner, [])],
            "fader": level["fader"], "pan": level["pan"]}


def track(key: str, name: str) -> dict:
    return next(r for r in read_tracks(data(key), _goldens.fact(key, "tracks")) if r["name"] == name)


@_goldens.needs(COMP, PACKED, *CHOICES)
class ChoiceTest(unittest.TestCase):
    def test_the_lane_that_plays_after_each(self):
        self.assertEqual({key: (f.playing.number, len(f.lanes)) for key in CHOICES for f in folders_of(key)},
                         {TAKE: (2, 3), BACK: (3, 3), MANY: (4, 4), THIRD: (3, 4), FIRST: (1, 4)})
        for key in CHOICES:
            self.assertEqual([as_fact(f) for f in folders_of(key)], _goldens.fact(key, "take_folders"), key)

    def test_a_choice_moves_no_lane_and_no_piece(self):
        lanes = lambda key: [stretches(lane.regions) for f in folders_of(key) for lane in f.lanes]                    # noqa: E731
        self.assertEqual((lanes(TAKE), lanes(BACK)), (lanes(COMP),) * 2)
        self.assertEqual((lanes(THIRD), lanes(FIRST)), (lanes(MANY),) * 2)

    def test_one_lane_is_marked_and_the_regions_of_every_other_are_muted(self):
        for key in (PACKED, COMP, *CHOICES):
            plays = next(f.playing.number for f in folders_of(key))
            with self.subTest(key):
                self.assertEqual(lane_marks(key), [(n, False, ROW_PLAYS, {0}, {False}) if n == plays else (n, True, 0, {ENTRY_SILENT}, {True})
                                                   for n in range(1, len(folders_of(key)[0].lanes) + 1)])

    def test_three_tracks_pack_to_a_lane_each_and_a_comp_of_the_one_that_held_two_regions(self):
        (folder,) = folders_of(MANY)
        self.assertEqual([len(lane.regions) for lane in folder.lanes], [1, 1, 2, 2])
        self.assertEqual(stretches(folder.lanes[2].regions), stretches(folder.lanes[3].regions))
        self.assertEqual([folder.take_of(r) for r in folder.lanes[3].regions], [3, 3])


@_goldens.needs(PACKED, COMP, UNPACKED, MUTED, COMP_MUTED, DRESSED_FOLDER, DRESSED)
class UnpackTest(unittest.TestCase):
    def test_what_played_stays_and_each_other_lane_gets_a_track_under_it(self):
        for source, key, new in ((PACKED, UNPACKED, ["Audio 4"]), (PACKED, MUTED, ["Audio 4"]), (COMP, COMP_MUTED, ["Audio 5", "Audio 4"])):
            (folder,) = folders_of(source)
            with self.subTest(key):
                self.assertEqual(folders_of(key), [])
                self.assertEqual(_goldens.fact(key, "track_names"), ["Audio 1", *new, "Audio 2", "Audio 3", "Stereo Out"])
                self.assertEqual(on_track(key, "Audio 1"), stretches(folder.playing.regions))
                silent = [stretches(lane.regions) for lane in folder.lanes if not lane.plays]
                self.assertEqual([on_track(key, name) for name in new], silent)

    def test_only_the_mute_form_mutes_and_only_what_did_not_play(self):
        muted = {key: {r.track for r in read_audio_regions(data(key), _goldens.fact(key, "tracks")) if r.muted} for key in (UNPACKED, MUTED, COMP_MUTED)}
        self.assertEqual(muted, {UNPACKED: set(), MUTED: {"Audio 4"}, COMP_MUTED: {"Audio 4", "Audio 5"}})

    def test_a_new_track_takes_the_strip_and_the_stack_but_not_the_name_or_the_colour(self):
        lead, new = track(DRESSED, "Lead"), track(DRESSED, "Audio 4")
        self.assertEqual(strip(DRESSED, "Audio 4"), strip(DRESSED, "Audio 1"))
        self.assertEqual(strip(DRESSED, "Audio 1"), strip(DRESSED_FOLDER, "Audio 1"))
        self.assertEqual(strip(DRESSED, "Audio 4")["slots"], ["Compressor", "Gain"])
        self.assertEqual((new["depth"], lead["depth"], _goldens.fact(DRESSED, "track_names")[:3]), (1, 1, ["Fold", "Lead", "Audio 4"]))
        self.assertEqual((lead["colour"], new["colour"], track(DRESSED_FOLDER, "Audio 2")["colour"]), (40, 16, 16))


if __name__ == "__main__":
    unittest.main()
