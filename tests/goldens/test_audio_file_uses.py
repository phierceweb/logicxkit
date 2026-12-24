"""What uses each audio file of the owner's songs, against counts taken from the raw records and the folder listing by
another route, and against the two lists of audio files Logic writes into a save, the used and the unused; the save
of a track alternative that is not showing; and the lists Logic's Clean Up window showed for two of the songs."""

import plistlib
import unittest
from collections import Counter

import _goldens

from logicxkit.logic.services.project.audio_files import HIDDEN, PLAYED, STATES, UNPLAYED, Use, song_files, unlisted_files
from logicxkit.logic.services.regions.audio_regions import entry_pair, files_by_slot, read_audio_regions
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets
from logicxkit.logic.services.stream.sequence import sequences
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

SONGS = ("mix-01", "mix-02", "mix-03", "mix-04", "legacy-song", "legacy-02", "legacy-03", "takes-tracked")
HIDES = "regions-b29-underneath-moved-bar-2-logic"
# saves Logic wrote with the audio beside them, so that their lists name it: 12.3.1, 12.4 and 13.0
PUBLIC = ("audio-three-regions-logic", "regions-a05-audio-muted-logic", "writers-a01-strip-silence-ours-resave-logic",
          "regions-d02-split-13-0-logic")
OWNERS = ("mix-01", "mix-02", "mix-03", "mix-04", "legacy-02", "legacy-03", "takes-tracked", "live-set-pieces", "group-base",
          "stack-move-base", "stale-alt-before", "tracking-convert-before", "tracking-convert-resave-logic", "meter-song",
          "addplugin-front-logic", "songb-bars-9-12-logic", "transplant-fanout-logic", "key-base", "vocal-pieces-moved-logic")
SETS = ("tracking-convert-before", "tracking-convert-resave-logic")      # each with Smart Tempo multitrack sets
# Logic 13.0.1, 2026-12-23: a region deleted and its file kept, then File > Project Management > Clean Up; a comp merged
LEFT, CLEANED, MERGED = "files-a02-unplayed-13-0-1-logic", "files-a03-clean-13-0-1-logic", "takes-a09-merge-13-0-1-logic"
UNUSED = {"files-a01-base-13-0-1-logic": [], LEFT: ["unplayed.wav"], CLEANED: [], "takes-a05-flatten-13-0-1-logic": [],
          MERGED: ["take-a.wav", "take-b.wav"]}
# Logic 13.0.1's Clean Up window on a copy of the song with its audio, 2026-12-23: the files it listed with Delete Unused
# Audio Files ticked, and with Delete Unreferenced Files alone; each list read and cancelled
CLEAN_UP, SHOWN = ("mix-01", "mix-03"), "clean_up_13_0_1"


@_goldens.needs(*CLEAN_UP)
class LogicsCleanUpTest(unittest.TestCase):
    def test_its_unused_list_is_the_unplayed_files_and_the_files_no_record_names(self):
        for key in CLEAN_UP:
            shown = _goldens.fact(key, SHOWN)
            unused, unreferenced = set(shown["unused_box"]), set(shown["unreferenced_box"])
            files = song_files(_goldens.path(key))
            with self.subTest(key):
                self.assertEqual(unused - unreferenced, {f.name for f in files if f.state == UNPLAYED})
                self.assertEqual((unreferenced - unused, unreferenced & {f.name for f in files}), (set(), set()))


@_goldens.needs(*SONGS)
class OwnersSongsTest(unittest.TestCase):
    def test_the_files_in_each_state(self):
        for key in SONGS:
            with self.subTest(key):
                files = song_files(_goldens.path(key))
                states = Counter(f.state for f in files)
                self.assertEqual({"listed": len(files), **{state: states[state] for state in STATES},
                                  "missing": sum(f.path is None for f in files),
                                  "unlisted": len(unlisted_files(_goldens.path(key), files))}, _goldens.fact(key, "audio_files"))


class AgainstLogicsLists:
    """`MetaData.plist` names the files that were on disk at the save, those in use apart from those that are not."""

    def compare(self, keys) -> int:
        """Every file Logic listed, `unplayed` here just when its list is the unused one; answers how many of those there are."""
        unused = 0
        for key in keys:
            bundle = _goldens.path(key)
            files = song_files(bundle)
            for folder in sorted((bundle / "Alternatives").glob("*/")):
                lists = plistlib.loads((folder / "MetaData.plist").read_bytes())
                logic = {place.rsplit("/", 1)[-1]: name == "UnusedAudioFiles" for name in ("AudioFiles", "UnusedAudioFiles") for place in lists[name]}
                ours = {f.name: f.uses[folder.name].state == UNPLAYED for f in files if folder.name in f.uses and f.name in logic}
                with self.subTest(key, alternative=folder.name):
                    self.assertTrue(logic)
                    self.assertEqual(ours, logic)
                unused += sum(logic.values())
        return unused


@_goldens.needs(*PUBLIC)
class PublicListsTest(AgainstLogicsLists, unittest.TestCase):
    def test_a_file_logic_lists_as_used_is_not_unplayed(self):
        self.assertEqual(self.compare(PUBLIC), 0)


@_goldens.needs(*UNUSED)
class PublicUnusedTest(AgainstLogicsLists, unittest.TestCase):
    def test_what_is_unplayed_is_what_logic_calls_unused(self):
        self.assertEqual(self.compare(tuple(UNUSED)), sum(map(len, UNUSED.values())))
        for key, unused in UNUSED.items():
            with self.subTest(key):
                files = song_files(_goldens.path(key))
                self.assertEqual(sorted(f.name for f in files if f.state == UNPLAYED), unused)
                self.assertEqual({f.name: f.state for f in files}, _goldens.fact(key, "audio_file_states"))

    def test_a_file_only_a_muted_region_plays_is_played(self):
        (muted,) = [f for f in song_files(_goldens.path(LEFT)) if all(use.muted for use in f.uses.values())]
        self.assertEqual((muted.name, muted.state), ("part-one.wav", PLAYED))

    def test_logics_clean_up_listed_the_unplayed_file_and_its_save_drops_it(self):
        """The one file its Clean Up dialog listed for deletion, read from Logic's own window."""
        self.assertEqual(_goldens.fact(CLEANED, "shown")["clean_up_lists"], UNUSED[LEFT])
        before, after = ({f.name for f in song_files(_goldens.path(key))} for key in (LEFT, CLEANED))
        self.assertEqual(before - after, set(UNUSED[LEFT]))


@_goldens.needs(*OWNERS)
class OwnersListsTest(AgainstLogicsLists, unittest.TestCase):
    def test_what_is_unplayed_is_what_logic_calls_unused(self):
        self.assertGreater(self.compare(OWNERS), 0)

    def test_the_downmix_of_a_multitrack_set_is_hidden(self):
        for key in SETS:
            with self.subTest(key):
                held = {f.name: f.state for f in song_files(_goldens.path(key)) if "Multitrack Set" in f.name}
                self.assertEqual(set(held.values()), {HIDDEN})


@_goldens.needs(HIDES)
class HiddenAlternativeTest(unittest.TestCase):
    """`Track Alternatives` holds a row of Audio 3 and three audio entries the song container does not have."""

    def test_its_entries_name_pieces_no_track_shows(self):
        data = project_data(_goldens.path(HIDES))
        records = project_records(data)
        (hidden,) = [t for t in sequences(records) if b"Track Alternatives" in records[t.start].raw[HEADER:HEADER + 40]]
        events = records[hidden.end].raw[HEADER:]
        pairs = {entry_pair(events[at:at + ENTRY]) for at in entry_offsets(events)}
        self.assertEqual(len(pairs), 3)
        self.assertEqual(pairs & {r.record_key for r in read_audio_regions(data)}, set())
        self.assertEqual({slot for slot, _piece in pairs} - set(files_by_slot(records)), set())

    def test_its_files_are_used_by_the_tracks_as_well(self):
        files = {f.name: f.uses["000"] for f in song_files(_goldens.path(HIDES))}
        self.assertEqual(files, {"v030-tone.wav": Use(PLAYED, 1, ("Audio 2",)), "v030-tone2.wav": Use(PLAYED, 2, ("Audio 3",)),
                                 "v030-tone_1.wav": Use(PLAYED, 1, ("Audio 3",), muted=True)})
        self.assertNotIn(HIDDEN, {use.state for use in files.values()})


if __name__ == "__main__":
    unittest.main()
