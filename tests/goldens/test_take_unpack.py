"""A take folder unpacked, held to Logic 13.0.1's own Unpack to Independent Tracks of the same saves (2026-12-23 and 2026-12-28):
the song's entries and every region record are Logic's but for the fields named here, and the tracks, strips and groups
read alike. And one folder of recorded takes in a song of the owner's, on a track that is off and hidden, which Logic unpacked too
(2026-12-30). And every folder of the owner's songs: each lane is on a track of its own at its ticks, and nothing else
on the song moves."""

import struct
import unittest
from collections import Counter

import _goldens
from _cli import count, data
from test_documented_duplicate import carried

from logicxkit.logic.orchestrators.take_unpack import unpack
from logicxkit.logic.services.arrange.environment import channel_objects
from logicxkit.logic.services.arrange.groups import read_groups
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.midi.midi import ENTRY_SLOT_AT
from logicxkit.logic.services.mixer.binding import bound_channels, channels
from logicxkit.logic.services.mixer.chains import channel_references
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, REGION_TAG, entry_pair, read_audio_regions, region_key
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_container
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.regions.take_lift import GNOS_FOLDER_AT, HOLDS_FOLDER, ROW_FLAGS_AT, SONG_FOLDER_FROM_END
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.registry import GNOS_TAG
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records

COMP, PACKED = "takes-a04-comp-13-0-1-logic", "takes-a02-packed-13-0-1-logic"
PAIRS = ((PACKED, "takes-b06-unpack-take-13-0-1-logic", False), (PACKED, "takes-b07-unpack-take-mute-13-0-1-logic", True),
         (COMP, "takes-a08-unpack-13-0-1-logic", False), (COMP, "takes-b08-unpack-comp-mute-13-0-1-logic", True),
         ("takes-dressed-ours-resave-13-0-1", "takes-b09-dressed-unpack-13-0-1-logic", False),
         ("takes-c27-dressed-routed-13-0-1-logic", "takes-c28-dressed-routed-unpack-13-0-1-logic", False))
FROM_TAKE = 0x80                                          # the kind byte of a new track's channel object here
SONG, SONG_BY_LOGIC = "mix-01-13-0", "mix-01-unpack-five-13-0-1-logic"
MUTE_AT, MUTE, TRACK_OFF = 5, 0x02, 0x10                   # of a region record, and of an entry's `+12`
SONGS = ("takes-tracked", "mix-01", "mix-01-12-4", "mix-01-13-0", "mix-03", "mix-03-12-4", "mix-03-13-0", "logic-11-2-a-converted")


def unpacked(d: bytes, tracks: int, mute: bool) -> tuple[bytes, int, list]:
    done = []
    for folder in read_take_folders(d, tracks):
        d, one = unpack(d, folder, mute=mute, track_count=tracks)
        tracks += len(one.tracks)
        done.append(one)
    return d, tracks, done


def blanked(raw: bytes, at: int, size: int) -> bytes:
    return raw[:at] + bytes(size) + raw[at + size:]


def entries(d: bytes, tracks: int) -> list[bytes]:
    """The song's entries. An audio one is without its automation sequence, which is empty on each Logic made; and without `+15`
    bit 0x10, set on one entry of the six saves."""
    records = project_records(d)
    events = records[song_container(records, arrange_run(records, tracks)).end].raw[HEADER:]
    out = [events[at:at + ENTRY] for at in entry_offsets(events)]
    return [blanked(e[:15] + bytes([e[15] & ~0x10]) + e[16:], ENTRY_SLOT_AT, 4) if struct.unpack_from("<H", e)[0] == AUDIO_ENTRY else e for e in out]


def flags_at_15(d: bytes, slot: int | None = None) -> dict:
    """`+15` of each audio entry, by the region it places: the song's, or those of the folder in ``slot``."""
    records = project_records(d)
    triple = song_container(records, arrange_run(records)) if slot is None else triple_by_slot(sequences(records), slot)
    events = records[triple.end].raw[HEADER:]
    return {entry_pair(events[at:at + ENTRY]): events[at + 15] for at in entry_offsets(events) if struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY}


def region_times(d: bytes) -> dict:
    return {region_key(r.raw): r.raw[HEADER + 42:HEADER + 50][::-1] for r in project_records(d) if r.tag == REGION_TAG}


def region_rows(d: bytes) -> dict:
    """Each region record without the time of its last edit."""
    return {region_key(r.raw): blanked(r.raw, HEADER + 42, 8) for r in project_records(d) if r.tag == REGION_TAG}


def tracks_of(d: bytes, tracks: int) -> list[tuple]:
    """Each track as Logic shows it, with what its strip carries but for the number of the folder it is in (`stack_numbers`)."""
    out = []
    for t in read_tracks(d, tracks):
        held = carried(d, t["object_id"])
        out.append((t["name"], t["label"], t["depth"], t["colour"], held | {"routing": held["routing"][:-1]}))
    return out


def stack_numbers(d: bytes, tracks: int) -> dict[str, int]:
    """The number of the folder stack each strip says it is in, by its label."""
    chans, bound = channels(d), bound_channels(d)
    return {t["label"]: chans[bound[t["object_id"]]].stack_index for t in read_tracks(d, tracks)}


def folder_marks(d: bytes, tracks: int) -> tuple:
    """What a song says of a folder it holds: the slot named in the registry and in its own header, the rows that hold one."""
    records = project_records(d)
    run = arrange_run(records, tracks)
    header, registry = records[song_container(records, run).start].raw, next(r.raw for r in records if r.tag == GNOS_TAG)
    return (struct.unpack_from("<I", registry, HEADER + GNOS_FOLDER_AT)[0], struct.unpack_from("<I", header, len(header) - SONG_FOLDER_FROM_END)[0],
            [records[i].raw[HEADER + ROW_FLAGS_AT] & HOLDS_FOLDER for i in run])


@_goldens.needs(*{key for before, after, _mute in PAIRS for key in (before, after)})
class AsLogicUnpacksTest(unittest.TestCase):
    def pairs(self):
        for before, after, mute in PAIRS:
            with self.subTest(after):
                yield (data(before), *unpacked(data(before), count(before), mute)[:2], data(after), count(after))

    def test_the_entries_and_the_region_records_are_logics(self):
        for before, ours, tracks, logic, logics in self.pairs():
            self.assertEqual((tracks, entries(ours, tracks)), (logics, entries(logic, logics)))
            self.assertEqual(region_rows(ours), region_rows(logic))
            self.assertNotEqual(region_rows(before), region_rows(logic))

    def test_an_entrys_selection_is_cleared_where_logic_clears_it(self):
        cleared = 0
        for before, ours, _tracks, logic, _logics in self.pairs():
            (folder,), own, theirs = read_take_folders(before), flags_at_15(ours), flags_at_15(logic)
            for pair, was in flags_at_15(before, folder.slot).items():
                if not theirs[pair]:
                    self.assertEqual(own[pair], 0, pair)
                    cleared += was != 0
        self.assertGreater(cleared, 0)

    def test_the_regions_logic_stamps_carry_a_new_time(self):
        for before, ours, _tracks, logic, _logics in self.pairs():
            was, own, theirs = map(region_times, (before, ours, logic))
            stamped = [k for k in was if theirs[k] != was[k]]
            self.assertEqual((len(stamped) > 0, [k for k in was if own[k] != was[k]]), (True, stamped))
            self.assertEqual((len({own[k] for k in stamped}), max(theirs[k] for k in stamped) < min(own[k] for k in stamped) < bytes([2] + 7 * [0])), (1, True))

    def test_the_tracks_their_strips_and_the_groups_are_logics(self):
        for _before, ours, tracks, logic, _logics in self.pairs():
            self.assertEqual(tracks_of(ours, tracks), tracks_of(logic, tracks))
            self.assertEqual(*([(g.name, g.members) for g in read_groups(d)] for d in (ours, logic)))

    def test_a_new_track_in_a_folder_stack_has_the_folders_number(self):
        """As each other track there has, in every save. Logic's Unpack leaves it 0 on the new one."""
        for before, ours, tracks, logic, _logics in self.pairs():
            old, (own, theirs) = stack_numbers(before, None), (stack_numbers(d, tracks) for d in (ours, logic))
            self.assertEqual({k: own[k] for k in own if k not in old}, dict.fromkeys(set(own) - set(old), old["Audio 1"]))
            self.assertEqual({k: theirs[k] for k in theirs if k not in old}, dict.fromkeys(set(own) - set(old), 0))
            self.assertEqual(*({k: v for k, v in x.items() if k in old} for x in (own, theirs)))

    def test_no_folder_is_left_nor_named(self):
        for before, ours, tracks, logic, _logics in self.pairs():
            self.assertEqual((read_take_folders(ours, tracks), folder_marks(ours, tracks)), ([], folder_marks(logic, tracks)))
            self.assertTrue(any(folder_marks(before, None)[2]))


def placed(d: bytes, tracks: int) -> dict:
    """Each entry by its tick and what it places, without the object of its track and the selection."""
    return {(e[4:8], entry_pair(e)): (e[12], blanked(blanked(e, 12, 1), 15, 3)) for e in entries(d, tracks)}


@_goldens.needs(SONG, SONG_BY_LOGIC)
class RecordedTakesAsLogicUnpacksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.logic, tracks = data(SONG), data(SONG_BY_LOGIC), count(SONG)
        left = {(f.start, len(f.lanes)) for f in read_take_folders(cls.logic)}
        (cls.folder,) = [f for f in read_take_folders(cls.before, tracks) if (f.start, len(f.lanes)) not in left]
        cls.ours, cls.done = unpack(cls.before, cls.folder, mute=False, track_count=tracks)
        cls.tracks = tracks + len(cls.done.tracks)

    def new(self, d: bytes) -> list[dict]:
        was = {t["object_id"] for t in read_tracks(self.before)}
        return [t for t in read_tracks(d, self.tracks) if t["object_id"] not in was]

    def test_every_region_is_named_and_placed_as_logic_has_it(self):
        labels = ({t["object_id"]: t["label"] for t in read_tracks(d, self.tracks)} for d in (self.ours, self.logic))
        ours, logic = (sorted((on[r.object_id], r.name, r.start, r.frames, r.offset, r.file_slot, r.piece, r.muted) for r in read_audio_regions(d, self.tracks)) for on, d in zip(labels, (self.ours, self.logic), strict=True))
        self.assertEqual(ours, logic)
        moved = {r.record_key for lane in self.folder.lanes for r in lane.regions}
        self.assertTrue(all(": Take " in r.name for r in read_audio_regions(self.logic) if r.record_key in moved))

    def test_the_entries_and_region_records_differ_by_the_marks_of_a_track_that_is_off(self):
        ours, logic = placed(self.ours, self.tracks), placed(self.logic, self.tracks)
        self.assertEqual({k: e for k, (_mark, e) in ours.items()}, {k: e for k, (_mark, e) in logic.items()})
        moved = {r.record_key for lane in self.folder.lanes if not lane.plays for r in lane.regions}
        self.assertEqual({k[1]: (ours[k][0], logic[k][0]) for k in ours if ours[k][0] != logic[k][0]}, dict.fromkeys(moved, (TRACK_OFF, 0)))
        own, theirs = region_rows(self.ours), region_rows(self.logic)
        self.assertEqual({k for k in own if own[k] != theirs[k]}, moved)
        self.assertEqual({k: blanked(own[k], HEADER + MUTE_AT, 1) for k in own}, {k: blanked(theirs[k], HEADER + MUTE_AT, 1) for k in theirs})
        self.assertEqual({(own[k][HEADER + MUTE_AT] & MUTE, theirs[k][HEADER + MUTE_AT] & MUTE) for k in moved}, {(MUTE, 0)})

    def test_the_new_tracks_take_the_same_channels_and_differ_in_name_state_kind_and_stack_number(self):
        ours, logic, strips = self.new(self.ours), self.new(self.logic), channel_references(self.before)
        setting = strips[bound_channels(self.before)[self.folder.object_id]].removesuffix(".cst")
        self.assertEqual(*([(t["label"], t["depth"], t["colour"]) for t in ts] for ts in (ours, logic)))
        self.assertEqual(([t["name"] for t in ours], {t["name"] for t in logic}), ([t["label"] for t in ours], {setting}))
        self.assertEqual(*({(t["on"], t["hidden"]) for t in ts} for ts in (ours, [t for t in read_tracks(self.before) if t["object_id"] == self.folder.object_id])))
        self.assertEqual({(t["on"], t["hidden"]) for t in logic}, {(True, False)})
        for d, ts, want in ((self.ours, ours, (FROM_TAKE, True)), (self.logic, logic, (0, False))):
            kinds, numbers = channel_objects(d), stack_numbers(d, self.tracks)
            self.assertEqual({(kinds[t["object_id"]].kind, bool(numbers[t["label"]])) for t in ts}, {want})

    def test_the_new_strips_carry_the_same_and_the_groups_are_logics(self):
        for ours, logic in zip(self.new(self.ours), self.new(self.logic), strict=True):
            own, theirs = carried(self.ours, ours["object_id"]), carried(self.logic, logic["object_id"])
            own["routing"], theirs["routing"] = own["routing"][:-1], theirs["routing"][:-1]
            self.assertEqual(own, theirs)
        self.assertEqual(*([(g.name, g.members) for g in read_groups(d)] for d in (self.ours, self.logic)))


@_goldens.needs(*SONGS)
class OwnersFoldersTest(unittest.TestCase):
    def test_each_lane_is_on_its_track_and_the_song_holds_nothing_else_new(self):
        for key in SONGS:
            for mute in (True, False):
                with self.subTest(key, mute=mute):
                    before, tracks = data(key), count(key)
                    after, now, done = unpacked(before, tracks, mute)
                    self.assertTrue(done)
                    self.assertEqual((read_take_folders(after, now), regressions(before, after, removed=[one.removed for one in done])), ([], []))
                    lanes = Counter((one.tracks.get(lane.number, one.folder.object_id), r.start, r.frames, r.offset, r.fade, r.file_slot, r.piece, mute and not lane.plays)
                                    for one in done for lane in one.folder.lanes for r in lane.regions)
                    was, has = (Counter((r.object_id, r.start, r.frames, r.offset, r.fade, r.file_slot, r.piece, r.muted) for r in read_audio_regions(d, n))
                                for d, n in ((before, tracks), (after, now)))
                    self.assertEqual(has, was + lanes)


if __name__ == "__main__":
    unittest.main()
