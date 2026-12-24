"""The take-folder reader over folders built onto a public save (`_takes.py`): lanes, the one that plays, a comp's
pieces and the takes they are from, and what it leaves unread rather than guess."""

import struct
import unittest

import _goldens
from _audio import SPT
from _takes import with_take_folder

from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.midi.midi import ENTRY_SLOT_AT, MIDI_ENTRY, read_midi
from logicxkit.logic.services.regions.audio_regions import read_audio_regions
from logicxkit.logic.services.regions.region_edit import split_region
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.regions.regions import song_container
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.song.events import BAR_ONE
from logicxkit.logic.services.stream.recbuild import rec
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logicx import project_data

BASE = "regions-a04-audio-split-logic"     # Audio 3 holds pieces 0 and 1 of one file and a second file; Audio 2 a third
TONE, TONE_1, TONE2 = 0, 4, 8              # the file slots of v030-tone, v030-tone_1 and v030-tone2
BAR_2 = BAR_ONE + 3840


@_goldens.needs(BASE)
class TakeFolderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = project_data(_goldens.path(BASE))

    def folder(self, **kw):
        (folder,) = read_take_folders(with_take_folder(self.data, **{"track": "Audio 2", "plays": 1, **kw}))
        return folder

    def test_a_save_without_one_lists_none(self):
        self.assertEqual(read_take_folders(self.data), [])

    def test_a_folder_says_where_it_sits(self):
        folder = self.folder(lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0)]], start=BAR_2 + 480, name="Vox é")
        self.assertEqual((folder.track, folder.row, folder.name, folder.start), ("Audio 2", 3, "Vox é", BAR_2 + 480))

    def test_its_slot_is_its_own_sequences(self):
        data = with_take_folder(self.data, track="Audio 2", lanes=[[(TONE2, 0, 0)]], plays=1, name="Vox")
        (folder,), records = read_take_folders(data), project_records(data)
        self.assertIn(b"Vox", records[triple_by_slot(sequences(records), folder.slot).start].raw)

    def test_an_audio_region_is_no_folder_whatever_its_entry_holds_where_a_folders_names_its_slot(self):
        data = with_take_folder(self.data, track="Audio 2", lanes=[[(TONE2, 0, 0)]], plays=1)
        (folder,), records = read_take_folders(data), project_records(data)
        (beside,) = [r for r in read_audio_regions(data) if r.track == "Audio 2"]
        out, end = [r.raw for r in records], song_container(records, arrange_run(records)).end
        events = bytearray(out[end][HEADER:])
        struct.pack_into("<I", events, beside.at + ENTRY_SLOT_AT, folder.slot)
        out[end] = rec(b"qSvE", out[end], bytes(events))
        self.assertEqual(read_take_folders(reassemble(data, out)), [folder])

    def test_each_lane_lists_its_audio_where_it_is_in_the_song(self):
        folder = self.folder(lanes=[[(TONE2, 0, 0)], [(TONE2, 1, 480)]], start=BAR_2)
        self.assertEqual([[(r.track, r.name, r.start, r.frames, r.offset, r.file.name) for r in lane.regions] for lane in folder.lanes],
                         [[("Audio 2", "v030-tone2", BAR_2, 44100, 0, "v030-tone2.wav")],
                          [("Audio 2", "v030-tone2.1", BAR_2 + 480, 22050, 44100, "v030-tone2.wav")]])

    def test_the_lane_that_plays(self):
        for plays in (1, 2):
            with self.subTest(plays=plays):
                folder = self.folder(lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0)]], plays=plays)
                self.assertEqual([lane.plays for lane in folder.lanes], [plays == 1, plays == 2])
                self.assertEqual(folder.playing.number, plays)

    def test_no_lane_marked_as_playing_is_said_as_none(self):
        self.assertIsNone(self.folder(lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0)]], plays=0).playing)

    def test_a_comps_pieces_name_the_lanes_of_the_takes_they_are_from(self):
        on_audio_2 = next(loc.number for loc in listed(self.data) if loc.audio and loc.audio.track == "Audio 2")
        data = split_region(self.data, on_audio_2, 43200 + 480, spt=SPT)
        data = with_take_folder(data, track="Audio 3", lanes=[[(TONE2, 0, 0)], [(TONE, 0, 0)], [(TONE2, 1, 0), (TONE, 1, 960)]], plays=3)
        (folder,) = read_take_folders(data)
        self.assertEqual([folder.take_of(r) for r in folder.playing.regions], [1, 2])
        self.assertEqual([folder.take_of(lane.regions[0]) for lane in folder.lanes[:2]], [None, None])

    def test_a_piece_whose_file_is_on_no_other_lane_names_none(self):
        folder = self.folder(lanes=[[(TONE_1, 0, 0)], [(TONE2, 1, 0)]], plays=2)
        self.assertIsNone(folder.take_of(folder.playing.regions[0]))

    def test_pieces_are_in_time_order(self):
        folder = self.folder(lanes=[[(TONE_1, 0, 1920), (TONE2, 0, 0)]])
        self.assertEqual([r.start for r in folder.lanes[0].regions], [BAR_ONE, BAR_ONE + 1920])

    def test_an_empty_lane_is_listed_empty(self):
        folder = self.folder(lanes=[[(TONE2, 0, 0)], []])
        self.assertEqual((folder.lanes[1].number, folder.lanes[1].regions, folder.lanes[1].unread), (2, (), 0))

    def test_an_entry_that_is_not_audio_is_counted_not_read(self):
        folder = self.folder(lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0), (TONE2, 0, 960)]], kind=MIDI_ENTRY)
        self.assertEqual([(lane.regions, lane.unread) for lane in folder.lanes], [((), 1), ((), 2)])

    def test_an_audio_entry_whose_region_record_is_missing_is_counted_not_read(self):
        folder = self.folder(lanes=[[(TONE2, 0, 0), (TONE2, 9, 960)]])
        self.assertEqual((len(folder.lanes[0].regions), folder.lanes[0].unread), (1, 1))

    def test_rows_that_name_other_tracks_are_no_take_folder(self):
        data = with_take_folder(self.data, track="Audio 2", lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0)]], plays=1, lane_objects=[92, 96])
        self.assertEqual(read_take_folders(data), [])

    def test_folders_come_by_row_then_time(self):
        data = self.data
        for track, start in (("Audio 3", BAR_ONE), ("Audio 2", BAR_2), ("Audio 2", BAR_ONE)):
            data = with_take_folder(data, track=track, lanes=[[(TONE2, 0, 0)]], plays=1, start=start)
        self.assertEqual([(f.track, f.start) for f in read_take_folders(data)],
                         [("Audio 2", BAR_ONE), ("Audio 2", BAR_2), ("Audio 3", BAR_ONE)])

    def test_the_region_lists_do_not_hold_what_a_folder_holds(self):
        data = with_take_folder(self.data, track="Audio 2", lanes=[[(TONE2, 0, 0)], [(TONE_1, 0, 0)]], plays=1)
        inside = {(TONE2, 0), (TONE_1, 0)}
        self.assertEqual([(r.file_slot, r.piece, r.start) for r in read_audio_regions(data)],
                         [(r.file_slot, r.piece, r.start) for r in read_audio_regions(self.data) if (r.file_slot, r.piece) not in inside])
        self.assertEqual([(r.track, r.name, r.start) for r in read_midi(data)], [(r.track, r.name, r.start) for r in read_midi(self.data)])


if __name__ == "__main__":
    unittest.main()
