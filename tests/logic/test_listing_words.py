"""The listings' words for a setting no save on hand has: a Dynamics or Gate Time not measured, a curve partly off, a fade that slows
down with no length, and a lock row on a region that is not the last, or behind flex marker blocks."""

import struct
import unittest

from logicxkit.logic._automation_list import _off
from logicxkit.logic.services.midi.midi import _event
from logicxkit.logic.services.regions.automation import Point
from logicxkit.logic.services.regions.fades import read_fade, with_fade
from logicxkit.logic.services.regions.region_params import MidiParams, read_midi_params
from logicxkit.logic.services.regions.regions import ENTRY, TAIL, entry_offsets, smpte_locked
from logicxkit.logic.services.song.events import Event

LOCK = bytes([0x40, 1, 2, 3, 0, 0, 0, 0xBE]) + bytes(8)
PLAIN_ROW = bytes([0x40, 1, 2, 3, 0, 0, 0, 0x88]) + bytes(8)
OTHER_ROW = bytes([0x00, 1, 2, 3, 0, 0, 0, 0xBE]) + bytes(8)       # another row type with the same mark


def entry(**at: int) -> bytes:
    e = bytearray(ENTRY)
    e[0], e[49], e[54] = 0x24, 6, 6
    for name, value in at.items():
        e[int(name[1:])] = value
    return bytes(e)


def block() -> bytes:
    b = bytearray(ENTRY)
    b[7] = 0xAA
    for i in (23, 39, 55, 71):
        b[i] = 0x88
    return bytes(b)


class ListingWordsTest(unittest.TestCase):
    def test_midi_params(self):
        for at, want, said in (({}, MidiParams(0, 100, 100), ""), ({"_52": 10}, MidiParams(10, 100, 100), "velocity +10"),
                               ({"_52": 0xF6}, MidiParams(-10, 100, 100), "velocity -10"),
                               ({"_49": 2, "_54": 2}, MidiParams(0, 50, 50), "dynamics 50%, gate 50%"),
                               ({"_49": 4}, MidiParams(0, None, 100), "dynamics ?"), ({"_54": 0}, MidiParams(0, 100, None), "gate ?")):
            with self.subTest(said):
                self.assertEqual((read_midi_params(entry(**at)), str(read_midi_params(entry(**at)))), (want, said))

    def test_a_fade_out_that_slows_down_says_so_only_with_a_length(self):
        long = bytearray(entry(_64=1))
        struct.pack_into("<H", long, 72, 500)
        self.assertEqual(str(read_fade(bytes(long))), "out 500 ms slow-down")
        long[67] = 5
        self.assertEqual(str(read_fade(bytes(long))), "out 500 ms eqp slow-down")
        self.assertEqual((str(read_fade(entry(_64=1))), str(read_fade(entry(_64=1, _67=5)))), ("", "out 0 ms eqp"))
        self.assertFalse(read_fade(entry(_64=2)).out_slow_down)

    def test_writing_a_fade_leaves_slow_down_as_it_is(self):
        for byte in (0, 1):
            e = entry(_64=byte)
            fade = read_fade(entry(_64=1 - byte))
            self.assertEqual(with_fade(e, fade)[64], byte)

    def test_only_a_note_is_muted_by_the_bit(self):
        for status, muted in ((0x90, True), (0x91, True), (0x9F, True), (0xB0, False), (0xC0, False), (0xE0, False)):
            for flags in (0x10, 0x80, 0x90, 0):
                with self.subTest(status=status, flags=flags):
                    head = struct.pack("<HHI", status, 0, 38400) + bytes([0, 0, 0, 80, 64, 0, 0, flags])
                    self.assertEqual(_event(Event(status, 38400, head, ()), 38400).muted, muted and bool(flags & 0x10))

    def test_a_curve_partly_off_counts_its_points(self):
        on, off = Point(1, 0.0), Point(2, 0.0, curve_off=True)
        self.assertEqual([_off(p) for p in ([on, on], [off, off], [on, off, off], [])], ["", ", curve off", ", 2 of them switched off", ""])

    def test_a_lock_row_belongs_to_the_entry_before_it(self):
        tail = bytes([0xF1]) + bytes(TAIL - 1)
        for rows in ([b""] * 3, [LOCK, b"", b""], [b"", LOCK, b""], [b"", b"", LOCK], [LOCK, b"", LOCK], [block() * 2 + LOCK, block(), b""],
                     [LOCK + block(), b"", b""], [OTHER_ROW, OTHER_ROW + LOCK, block()],
                     [PLAIN_ROW, PLAIN_ROW + LOCK, b""]):
            payload = b"".join(entry() + r for r in rows) + tail
            with self.subTest([len(r) for r in rows]):
                self.assertEqual([smpte_locked(payload, at) for at in entry_offsets(payload)], [LOCK in r for r in rows])
        self.assertFalse(smpte_locked(entry() + LOCK, 0), "the sixteen bytes that close the list are no row")


if __name__ == "__main__":
    unittest.main()
