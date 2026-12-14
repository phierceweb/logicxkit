"""Logic 13.0's Drummer regions through the MIDI reader. Each of the twenty sequences Logic generated holds one key
signature event beside its notes. The reader lists the region with the notes Logic's own MIDI export of the project
holds (the manifest's `export`: per region a digest of the notes' pitches and velocities, and their ticks), the event
is not among them, and a sequence holding two is not read. The Session Player reader pairs its twenty settings
records with the same regions."""

import hashlib
import json
import unittest

import _goldens
from _cli import run, source
from logicxkit.logic.services.midi.midi import read_midi
from logicxkit.logic.services.midi.midi_write import track_regions
from logicxkit.logic.services.regions.sessionplayer import read_session_players
from logicxkit.logic.services.song.events import BAR_ONE, events
from logicxkit.logic.services.song.signature import KEY_TYPE
from logicxkit.logic.services.stream.recbuild import rec
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logicx import project_data

KEY = "drummer-20-acoustic-13-0-logic"
EXPORT_LEAD = 3840                      # Logic's export starts a 4/4 bar before bar 1, in the project's ticks
NOTES, EARLY = 2582, 125                # the export's notes, and those it has a tick below the halved tick rounded up


def halved(tick: int) -> int:
    """A project tick at the export's 480 a quarter, a half tick rounded up."""
    return (tick - BAR_ONE + EXPORT_LEAD + 1) // 2


def digest(pairs: list[list[int]]) -> str:
    return hashlib.sha1(json.dumps(sorted(pairs), separators=(",", ":")).encode()).hexdigest()


def with_second_key_event(data: bytes, slot: int) -> bytes:
    """The project with the key signature event of sequence ``slot``, its line with it, written twice."""
    records = project_records(data)
    t = triple_by_slot(sequences(records), slot)
    payload = records[t.end].raw[HEADER:]
    key = next(e for e in events(payload) if e.type == KEY_TYPE)
    lines = key.head + b"".join(key.lines)
    at = payload.index(lines)
    out = [r.raw for r in records]
    out[t.end] = rec(b"qSvE", records[t.end].raw, payload[:at] + lines + payload[at:])
    return reassemble(data, out)


@_goldens.needs(KEY)
class ReaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = project_data(_goldens.path(KEY))
        cls.regions = read_midi(cls.data)

    def test_every_region_holds_the_notes_logics_export_holds(self):
        export = _goldens.fact(KEY, "export")
        self.assertEqual((export["division"], len(export["regions"]), len(self.regions)), (480, 20, 20))
        notes = early = 0
        for region, (name, sha, ticks) in zip(self.regions, export["regions"], strict=True):
            want = [int(t) for t in ticks.split()]
            with self.subTest(name):
                self.assertEqual((region.name, len(region.events), digest([[e.pitch, e.velocity] for e in region.events])),
                                 (name, len(want), sha))
                behind = [mine - theirs for mine, theirs in zip(sorted(halved(e.tick) for e in region.events), want, strict=True)]
                self.assertLessEqual(set(behind), {0, 1})
            notes, early = notes + len(want), early + sum(behind)
        self.assertEqual((notes, early), (NOTES, EARLY))

    def test_the_key_event_is_not_among_a_regions_events_and_the_region_says_it_holds_one(self):
        for region in self.regions:
            with self.subTest(region.name):
                self.assertTrue(region.key_event)
                self.assertEqual({e.kind for e in region.events}, {"note"})

    def test_it_is_the_signature_tracks_key_event_at_the_sequences_bar_one(self):
        records = project_records(self.data)
        for region in self.regions:
            t = triple_by_slot(sequences(records), region.slot)
            keys = [e for e in events(records[t.end].raw[HEADER:]) if e.type == KEY_TYPE]
            with self.subTest(region.name):
                self.assertEqual([(e.tick, e.head[12], e.lines) for e in keys], [(BAR_ONE, 7, (bytes(7) + b"\x88" + bytes(8),))])

    def test_two_key_events_leave_the_region_out(self):
        doubled = read_midi(with_second_key_event(self.data, self.regions[0].slot))
        self.assertEqual([r.name for r in doubled], [r.name for r in self.regions[1:]])

    def test_the_reader_a_new_note_goes_by_finds_no_region_to_add_to(self):
        self.assertEqual(track_regions(self.data, self.regions[0].track), [])

    def test_the_session_player_records_pair_with_the_regions_in_file_order(self):
        players = read_session_players(self.data)
        self.assertEqual([(p.region, p.notes) for p in players], [(r.name, len(r.events)) for r in self.regions])
        other = [(p.character, r.name) for p, r in zip(players, self.regions, strict=True) if p.character.strip() != f"Acoustic {r.name}"]
        self.assertEqual(other, [("Acoustic Drummer - Britpop", "Drummer - Psychedelic Rock")])


@_goldens.needs(KEY)
class ListingTest(unittest.TestCase):
    def test_midi_and_regions_list_all_twenty(self):
        for command in ("midi", "regions"):
            code, text = run(command, source(KEY))
            with self.subTest(command):
                self.assertEqual(code, 0, text)
                self.assertIn("20 MIDI region(s)", text)
                self.assertIn("Drummer - Modern Motown", text)


if __name__ == "__main__":
    unittest.main()
