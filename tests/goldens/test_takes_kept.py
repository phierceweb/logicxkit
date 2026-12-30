"""Take folders this tool wrote, and Logic 13.0.1's own save of each opened with no change (2026-12-29, the owner's unpacked folders
2026-12-30): another lane playing, and a folder unpacked with its lanes muted and with all of them sounding. Every fact is read from
Logic's save and then held to ours.
The owner's songs skip where they are absent, the rest without the public corpus."""

import struct
import unittest

import _goldens
from _cli import count, data, source
from goldens.test_take_choice import lane_marks

from logicxkit.logic.services.arrange.environment import channel_objects
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import bound_channels, channels
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, entry_pair, read_audio_regions, region_records
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_events
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.stream import HEADER, project_records

PLAYED = {"takes-play-take": ("takes-a02-packed-13-0-1-logic", 1), "takes-play-take-over-comp": ("takes-a04-comp-13-0-1-logic", 2),
          "takes-play-comp": ("takes-b01-comp-to-take-13-0-1-logic", 3)}
MUTED = {"takes-unpack-take": 1, "takes-unpack-comp": 2, "takes-unpack-dressed": 1}         # stem -> lanes moved to a track of their own
SOUNDING = {"takes-unpack-take-sound": 1, "takes-unpack-comp-sound": 2}
FROM_TAKE, FROM_COMP = 0x80, 0x84                          # the kind byte this tool puts on a moved lane's channel object
OWNERS = ("mix-01-play-take", "mix-03-play-take-over-comp")
OWNERS_UNPACKED = ("mix-01-unpack-five", "mix-03-unpack-comp")       # a folder that plays a take, and one that plays a comp
REGION_FLAGS_AT, MUTE = 5, 0x02
ENTRY_ROW_AT, TRACK_OFF_AT, TRACK_OFF, FOLDER_ENTRY = 20, 12, 0x10, 0x20


def pair(stem: str) -> tuple[str, str]:
    return f"{stem}-ours-13-0-1", f"{stem}-ours-resave-13-0-1"


def keys(*stems: str) -> list[str]:
    return [key for stem in stems for key in pair(stem)]


def folders(key: str) -> list[tuple]:
    return [(f.row, f.start, f.playing.number, [[(r.file_slot, r.piece, r.start, r.frames, r.offset) for r in lane.regions] for lane in f.lanes])
            for f in read_take_folders(data(source(key)), count(source(key)))]


def tracks(key: str) -> list[tuple]:
    """Each track, top to bottom, with whether it is on and hidden and its audio regions: start, frames, offset, file, and the Mute the reader gives."""
    raw = data(source(key))
    held: dict[str, list] = {}
    for r in read_audio_regions(raw):
        held.setdefault(r.track, []).append((r.start, r.frames, r.offset, r.file.name, r.muted))
    return [(t["name"], t["label"], t["depth"], t["colour"], t["on"], t["hidden"], sorted(held.get(t["name"], []))) for t in read_tracks(raw, count(source(key)))]


def song_entries(raw: bytes, tracks: int | None) -> dict[tuple, tuple]:
    """By tick and region: (the track is on, the entry says it is off, its region's Mute or None for a folder) for each audio region and take folder."""
    records, rows = project_records(raw), read_tracks(raw, tracks)
    song, pieces = song_events(records, tracks), region_records(records)
    out = {}
    for at in entry_offsets(song):
        entry = song[at:at + ENTRY]
        if entry[0] in (AUDIO_ENTRY, FOLDER_ENTRY):
            region = records[pieces[entry_pair(entry)]].raw if entry[0] == AUDIO_ENTRY else None
            row = rows[struct.unpack_from("<H", entry, ENTRY_ROW_AT)[0] - 1]
            out[bytes(entry[4:8]), entry_pair(entry)] = (row["on"], bool(entry[TRACK_OFF_AT] & TRACK_OFF),
                                                         None if region is None else bool(region[HEADER + REGION_FLAGS_AT] & MUTE))
    return out


def moved(key: str) -> list[tuple[int, int]]:
    """(kind byte, stack number) of the channel of each track the unpack added, its start's channels left out."""
    raw, start = data(source(key)), data(source(_goldens.fact(key.replace("-resave", ""), "input")))
    kinds, bound, chans, was = channel_objects(raw), bound_channels(raw), channels(raw), {t["object_id"] for t in read_tracks(start)}
    return [(kinds[t["object_id"]].kind, chans[bound[t["object_id"]]].stack_index) for t in read_tracks(raw, count(source(key))) if t["object_id"] not in was]


@_goldens.needs(*keys(*PLAYED), *(start for start, _lane in PLAYED.values()))
class ChoiceKeptTest(unittest.TestCase):
    def test_the_lane_asked_for_plays_in_logics_save_and_nothing_moved(self):
        for stem, (start, lane) in PLAYED.items():
            with self.subTest(stem):
                (was,), (ours,), (logic,) = folders(start), *map(folders, pair(stem))
                self.assertNotEqual(was[2], lane)
                self.assertEqual((logic[2], ours), (lane, logic))
                self.assertEqual((*was[:2], was[3]), (*logic[:2], logic[3]))

    def test_logic_kept_every_mark_of_every_lane(self):
        for stem, (_start, lane) in PLAYED.items():
            with self.subTest(stem):
                ours, logic = map(lane_marks, pair(stem))
                self.assertEqual(ours, logic)
                self.assertEqual([number for number, silent, *_rest in logic if not silent], [lane])


@_goldens.needs(*keys(*MUTED, *SOUNDING))
class UnpackKeptTest(unittest.TestCase):
    def test_no_folder_is_left_and_every_track_and_region_is_as_written(self):
        for stem in (*MUTED, *SOUNDING):
            with self.subTest(stem):
                ours, logic = pair(stem)
                self.assertEqual((folders(ours), folders(logic)), ([], []))
                self.assertEqual(tracks(ours), tracks(logic))
                self.assertEqual(count(source(logic)), count(source(_goldens.fact(ours, "input"))) + (MUTED | SOUNDING)[stem])

    def test_only_the_moved_lanes_are_muted_and_none_with_all_sound(self):
        for stem in (*MUTED, *SOUNDING):
            with self.subTest(stem):
                _ours, logic = pair(stem)
                silent = [name for name, *_rest, regions in tracks(logic) if regions and all(r[-1] for r in regions)]
                self.assertEqual(len(silent), MUTED.get(stem, 0))

    def test_logic_keeps_the_moved_channels_kind_and_stack_number(self):
        for stem in (*MUTED, *SOUNDING):
            with self.subTest(stem):
                ours, logic = map(moved, pair(stem))
                self.assertEqual(ours, logic)
                self.assertEqual(len(logic), (MUTED | SOUNDING)[stem])
                self.assertEqual({kind for kind, _stack in logic}, {FROM_COMP if "comp" in stem else FROM_TAKE})
        self.assertEqual([stack for _kind, stack in moved(pair("takes-unpack-dressed")[1])], [1])


@_goldens.needs(*keys(*OWNERS, *OWNERS_UNPACKED))
class OwnersTakesKeptTest(unittest.TestCase):
    def test_the_lane_asked_for_plays_in_logics_save(self):
        for stem in OWNERS:
            with self.subTest(stem):
                was, ours, logic = map(folders, (_goldens.fact(pair(stem)[0], "input"), *pair(stem)))
                self.assertEqual(ours, logic)
                self.assertEqual([f[2] for f in logic], [f["plays"] for f in _goldens.fact(pair(stem)[1], "take_folders")])
                self.assertEqual(sum(before[2] != now[2] for before, now in zip(was, logic, strict=True)), 1)
                self.assertEqual([(*f[:2], f[3]) for f in was], [(*f[:2], f[3]) for f in logic])

    def home_kind(self, start: str, gone: tuple) -> int:
        """The kind byte of the channel of the track a folder of ``folders`` is on."""
        raw = data(source(start))
        (home,) = [f.object_id for f in read_take_folders(raw, count(source(start))) if (f.row, f.start) == gone[:2]]
        return channel_objects(raw)[home].kind

    def test_an_unpacked_folder_is_as_written(self):
        for stem in OWNERS_UNPACKED:
            with self.subTest(stem):
                ours, logic = pair(stem)
                start = _goldens.fact(ours, "input")
                left = [(f[1], f[3]) for f in folders(logic)]
                (gone,) = [f for f in folders(start) if (f[1], f[3]) not in left]
                self.assertEqual(folders(ours), folders(logic))
                self.assertEqual(count(source(logic)), count(source(start)) + len(gone[3]) - 1)
                self.assertEqual(tracks(ours), tracks(logic))
                self.assertEqual(moved(ours), moved(logic))
                self.assertEqual({k for k, _stack in moved(logic)}, {self.home_kind(start, gone)})

    def test_each_new_track_is_off_or_hidden_with_the_folders(self):
        for stem in OWNERS_UNPACKED:
            with self.subTest(stem):
                ours, logic = pair(stem)
                start = _goldens.fact(ours, "input")
                was = {t["object_id"] for t in read_tracks(data(source(start)))}
                now = read_tracks(data(source(logic)), count(source(logic)))
                first = next(n for n, t in enumerate(now) if t["object_id"] not in was)
                new = {(t["on"], t["hidden"]) for t in now if t["object_id"] not in was}
                self.assertEqual(new, {(now[first - 1]["on"], now[first - 1]["hidden"])})


@_goldens.needs("mix-01-13-0", "mix-02-13-0", "mix-03-13-0", "mix-04-13-0", *keys(*OWNERS_UNPACKED))
class SwitchedOffTracksTest(unittest.TestCase):
    """An entry on a switched-off track says so, and its region's record has the Mute bit, in Logic's saves and in this tool's unpack."""

    def test_logic_marks_every_entry_on_a_track_that_is_off_and_no_other(self):
        for key in ("mix-01-13-0", "mix-02-13-0", "mix-03-13-0", "mix-04-13-0", *keys(*OWNERS_UNPACKED)):
            with self.subTest(key):
                found = song_entries(data(source(key)), count(source(key))).values()
                self.assertEqual({(on, off) for on, off, _mute in found}, {(True, False), (False, True)})
                self.assertEqual({mute for on, _off, mute in found if not on and mute is not None}, {True})

    def test_logic_changes_none_of_ours(self):
        for stem in OWNERS_UNPACKED:
            with self.subTest(stem):
                ours, logic = (song_entries(data(source(key)), count(source(key))) for key in pair(stem))
                self.assertEqual(ours, logic)


if __name__ == "__main__":
    unittest.main()
