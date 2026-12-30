"""A take folder on a track that is switched off and hidden (Logic 13.0.1, 2026-12-30, one step a save): what Logic marks there, what
its own Unpack to Independent Tracks does, and its save of this tool's. Logic's own leaves the new track on and shown; this tool's
is off and hidden with the folder's track, and Logic keeps it so. Skips without the public corpus."""

import struct
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import count, data, source, wrapped

from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, entry_pair, read_audio_regions, region_records
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_events
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.stream import HEADER, project_records

PACKED, OFF, HIDDEN = "takes-a02-packed-13-0-1-logic", "takes-b10-folder-off-13-0-1-logic", "takes-b11-folder-off-hidden-13-0-1-logic"
HOME, NEW = "Audio 1", "Audio 4"                          # the folder's track, and the one an unpack adds
FOLDER_ENTRY, MARK_AT, RECORD_FLAGS_AT, RECORD_MUTE = 0x20, 12, 5, 0x02
ON_SHOWN, OFF_SHOWN, OFF_HIDDEN = (True, False), (False, False), (False, True)        # (on, hidden)
PLAYS, MUTED = (0x00, False), (0x01, True)                # on a track that is on: (the entry's `+12`, the record's Mute)
PLAYS_OFF, MUTED_OFF = (0x10, True), (0x11, True)         # on one that is off
OWN = {"takes-b12-off-unpack-13-0-1-logic": PLAYS, "takes-b13-off-unpack-mute-13-0-1-logic": MUTED}
OURS = {"takes-unpack-off": MUTED_OFF, "takes-unpack-off-sound": PLAYS_OFF}
UNMARKED = {"takes-unpack-off-unmarked": (MUTED, MUTED_OFF), "takes-unpack-off-unmarked-sound": (PLAYS, PLAYS_OFF)}    # as written, as Logic saved it
SWITCHED_ON = {"takes-b14-off-moved-track-on-13-0-1-logic": MUTED, "takes-b15-off-sound-moved-track-on-13-0-1-logic": PLAYS}
FLAGS = {"takes-unpack-off": (), "takes-unpack-off-sound": ("--all-sound",)}


def pair(stem: str) -> tuple[str, str]:
    return f"{stem}-ours-13-0-1", f"{stem}-ours-resave-13-0-1"


def states(raw: bytes, tracks: int | None) -> dict[str, tuple[bool, bool]]:
    return {t["label"]: (t["on"], t["hidden"]) for t in read_tracks(raw, tracks) if t["label"] in (HOME, NEW)}


def marks(raw: bytes, tracks: int | None) -> dict[str, tuple[int, bool]]:
    """The one region on the folder's track and the one on the new track."""
    records = project_records(raw)
    song, pieces = song_events(records, tracks), region_records(records)
    entries = {entry_pair(e): e for at in entry_offsets(song) if (e := song[at:at + ENTRY])[0] == AUDIO_ENTRY}
    out = {}
    for r in read_audio_regions(raw, tracks):
        if r.track in (HOME, NEW):
            assert r.track not in out
            out[r.track] = (entries[r.record_key][MARK_AT], bool(records[pieces[r.record_key]].raw[HEADER + RECORD_FLAGS_AT] & RECORD_MUTE))
    return out


def held(key: str) -> tuple[dict, dict]:
    return states(data(source(key)), count(source(key))), marks(data(source(key)), count(source(key)))


def folder_mark(key: str) -> int:
    song = song_events(project_records(data(source(key))), count(source(key)))
    (at,) = [at for at in entry_offsets(song) if struct.unpack_from("<H", song, at)[0] == FOLDER_ENTRY]
    return song[at + MARK_AT]


@_goldens.needs(PACKED, OFF, HIDDEN, *OWN, *SWITCHED_ON, *(k for stem in (*OURS, *UNMARKED) for k in pair(stem)))
class UnpackOnATrackThatIsOffTest(unittest.TestCase):
    def test_the_folders_entry_says_its_track_is_off_and_nothing_of_hidden(self):
        found = {key: (states(data(source(key)), count(source(key)))[HOME], folder_mark(key)) for key in (PACKED, OFF, HIDDEN)}
        self.assertEqual(found, {PACKED: (ON_SHOWN, 0), OFF: (OFF_SHOWN, 0x10), HIDDEN: (OFF_HIDDEN, 0x10)})

    def test_logics_own_unpack_leaves_the_new_track_on_and_shown(self):
        for key, mark in OWN.items():
            with self.subTest(key):
                self.assertEqual(held(key), ({HOME: OFF_HIDDEN, NEW: ON_SHOWN}, {HOME: PLAYS_OFF, NEW: mark}))
                self.assertEqual(read_take_folders(data(source(key))), [])

    def test_logic_keeps_ours_off_and_hidden_with_every_mark(self):
        for stem, mark in OURS.items():
            for key in pair(stem):
                with self.subTest(key):
                    self.assertEqual(held(key), ({HOME: OFF_HIDDEN, NEW: OFF_HIDDEN}, {HOME: PLAYS_OFF, NEW: mark}))

    def test_the_command_writes_them_again(self):
        for stem in OURS:
            with self.subTest(stem), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(wrapped("takes", source(HIDDEN), "--unpack", *FLAGS[stem], "--out", tmp)[0], 0)
                (again,) = Path(tmp).glob("*.logicx")
                self.assertEqual((states(data(again), count(again)), marks(data(again), count(again))), held(pair(stem)[0]))

    def test_logic_marks_a_copy_that_was_written_without(self):
        for stem, (was, now) in UNMARKED.items():
            with self.subTest(stem):
                ours, logic = map(held, pair(stem))
                self.assertEqual(ours, ({HOME: OFF_HIDDEN, NEW: OFF_HIDDEN}, {HOME: PLAYS, NEW: was}))
                self.assertEqual(logic, (ours[0], {HOME: PLAYS_OFF, NEW: now}))

    def test_switched_on_in_logic_a_region_keeps_only_a_mute_of_its_own(self):
        for key, mark in SWITCHED_ON.items():
            with self.subTest(key):
                self.assertEqual(held(key), ({HOME: OFF_HIDDEN, NEW: ON_SHOWN}, {HOME: PLAYS_OFF, NEW: mark}))


if __name__ == "__main__":
    unittest.main()
