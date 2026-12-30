"""Where Logic 13.0.1 stores the rows of its Region inspector, one change a save (2026-12-28, the Gain typed to a hundredth 2026-12-30): a region's 80-byte entry in the song
container, compared with the save before it. Muting a note is a bit of the note's own event, and a region locked to its SMPTE
position gets an event of its own after its entry. Skips without the public corpus."""

import unittest

import _goldens
from _cli import count, data, source

from logicxkit.logic.services.regions.region_params import read_params
from logicxkit.logic.services.regions.regions import entry_offsets, song_events
from logicxkit.logic.services.song.events import events
from logicxkit.logic.services.stream.stream import HEADER, project_records

ENTRY, SELECTED_AT = 80, 15                                        # +15 also says which region is selected
CHANGED = {                                                        # step -> {offset in the changed region's entry: (before, after)}
    "regions-c01-gain-plus-3": {52: (0, 3)}, "regions-c02-gain-minus-6": {52: (3, 0xFA)}, "regions-c03-gain-end": {52: (0xFA, 30)},
    "regions-c04-slow-down": {64: (0, 1)}, "regions-c07-clip-length-off": {13: (4, 0)}, "regions-c08-velocity-plus-10": {52: (0, 10)},
    "regions-c09-dynamics-50": {49: (6, 2)}, "regions-c10-gate-50": {54: (6, 2)},
    "regions-c30-gain-2-55-typed": {48: (0, 6), 52: (30, 2)}}
SOLO, LOCK, MUTED, SOUNDED = "regions-c05-solo", "regions-c06-smpte-lock", "midi-c11-note-muted", "midi-c12-note-sounded"
GAINS = {"regions-c01-gain-plus-3": 3.0, "regions-c02-gain-minus-6": -6.0, "regions-c03-gain-end": 30.0,
         "regions-c30-gain-2-55-typed": 2.6}                       # 2.55 typed: the field read 2.6 dB
SILENT_AT, SILENT_BIT, SILENCED = 12, 0x02, {1, 2, 3}                  # every region but the first, which is the one soloed
LOCK_TYPE, LOCK_MARK_AT, LOCK_MARK = 0x40, 7, 0xBE
NOTE, NOTE_FLAG_AT, NOTE_MUTED = 0x90, 15, 0x10


def key(step: str) -> str:
    return f"{step}-13-0-1-logic"


def container(k: str) -> bytes:
    return song_events(project_records(data(source(k))), count(source(k)))


def entries(k: str) -> list[bytes]:
    payload = container(k)
    return [payload[at:at + ENTRY] for at in entry_offsets(payload)]


def moved(step: str) -> list[dict[int, tuple[int, int]]]:
    was, now = entries(_goldens.fact(key(step), "from")), entries(key(step))
    assert len(was) == len(now)
    return [{i: (a[i], b[i]) for i in range(ENTRY) if a[i] != b[i] and i != SELECTED_AT} for a, b in zip(was, now, strict=True)]


def notes(k: str) -> list[tuple[int, bool]]:
    """(pitch, muted) of every note, the project's own patterns included."""
    return sorted((e.head[12], bool(e.head[NOTE_FLAG_AT] & NOTE_MUTED)) for r in project_records(data(source(k))) if r.tag == b"qSvE"
                  for e in events(r.raw[HEADER:]) if e.type & 0xF0 == NOTE)


ALL = tuple(map(key, (*CHANGED, SOLO, LOCK, MUTED, SOUNDED)))


@_goldens.needs(*ALL, *(_goldens.fact(k, "from") for k in ALL if _goldens.fact(k, "from")))
class RegionInspectorTest(unittest.TestCase):
    def test_each_row_moves_its_own_byte_of_the_one_region(self):
        for step, want in CHANGED.items():
            with self.subTest(step):
                self.assertEqual([d for d in moved(step) if d], [want])

    def test_the_gains_read_as_the_inspector_showed_them(self):
        for step, gain in GAINS.items():
            self.assertEqual(read_params(entries(key(step))[0]).gain, gain, step)

    def test_a_solo_marks_the_regions_that_fall_silent(self):
        self.assertEqual(moved(SOLO), [{SILENT_AT: (0, SILENT_BIT)} if n in SILENCED else {} for n in range(4)])

    def test_a_lock_is_an_event_after_the_regions_entry(self):
        was, now = container(_goldens.fact(key(LOCK), "from")), container(key(LOCK))
        self.assertEqual(moved(LOCK), [{}] * 4)
        at = entry_offsets(now)[-1] + ENTRY
        added = now[at:at + 16]
        self.assertEqual((added[0], added[LOCK_MARK_AT]), (LOCK_TYPE, LOCK_MARK))
        self.assertEqual(len(now), len(was) + len(added))
        self.assertEqual(now[at + 16:], was[at:])

    def test_a_muted_note_carries_a_bit_that_sounding_it_clears(self):
        start = notes(_goldens.fact(key(MUTED), "from"))
        self.assertEqual([m for _p, m in start], [False] * len(start))
        self.assertEqual([n for n in notes(key(MUTED)) if n[1]], [(64, True)])
        self.assertEqual(notes(key(SOUNDED)), start)
        self.assertEqual(moved(SOUNDED), [{}] * 7)


if __name__ == "__main__":
    unittest.main()
