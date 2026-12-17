"""The arrangement track (sections) and the tempo track, read from the resources copies."""

import unittest

from _records import chan, proj

from logicxkit.logic.services.song.arrangement import BAR_ONE, PPQ, Section, _text
from logicxkit.logic.services.song.settings import read_settings
from logicxkit.logic.services.song.tempo import project_tempo


class TextTest(unittest.TestCase):
    def test_plain_name(self):
        self.assertEqual(_text(b"\0" * 98 + b"Verse\0junk"), "Verse")

    def test_rtf_name(self):
        rtf = b"{\\rtf1\\ansi{\\fonttbl}{\\colortbl;}\\pard\\cf2 Pre Chorus}\n"
        self.assertEqual(_text(b"\0" * 98 + rtf + b"\0"), "Pre Chorus")

    def test_bars(self):
        s = Section("Intro", BAR_ONE + 2 * 4 * PPQ, 8 * 4 * PPQ, 0, 4)
        self.assertEqual(s.bars(), (3.0, 8.0))


class NoSongRecordTest(unittest.TestCase):
    def test_a_project_without_the_song_record_is_refused_in_words(self):
        for read in (project_tempo, read_settings):
            with self.subTest(read.__name__), self.assertRaisesRegex(ValueError, "^no song record in this project$"):
                read(proj(chan(0, "Audio 1")))


if __name__ == "__main__":
    unittest.main()
