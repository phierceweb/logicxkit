"""Where a double's copy of a record on the strip gets its new id: a strip reference's last 16 bytes; a plug-in's the 16 after
its state, where the word after them counts what follows, a Compare copy or nothing, else the 16 before its last four, where
they are an id by its version digit; an archive's last 16."""

import struct
import unittest

import _goldens
from _cli import data

from logicxkit.logic.services.arrange.duplicate_track import _own_satellite
from logicxkit.logic.services.mixer.slots import archive_index, property_key_base
from logicxkit.logic.services.stream.recbuild import rec
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

SAVE = "sessionplayer-track-logic"
IDENT = bytes(range(1, 7)) + b"\x11\xdf" + bytes(range(9, 17))      # version 1, and variant bits no RFC 4122 id has
SETTINGS = bytes.fromhex("0000c0270000803f") + bytes(8)


@_goldens.needs(SAVE)
class NewIdTest(unittest.TestCase):
    def renewed(self, size: int, key: int, tail: bytes) -> tuple[bytes, bytes]:
        """A record of ``size`` bytes at ``key`` ending in ``tail``, and the double's copy of it, by their payloads."""
        return self.copied(bytes(size - len(tail)) + tail, key)

    def copied(self, payload: bytes, key: int) -> tuple[bytes, bytes]:
        """A record of ``payload`` at ``key``, and the double's copy of it, by their payloads."""
        d, base = data(SAVE), property_key_base(data(SAVE))
        records = project_records(d)
        at = next(i for i, r in enumerate(records) if r.tag == b"UCuA" and r.key == base)
        raws = [r.raw for r in records]
        raws[at] = rec(b"UCuA", raws[at], payload, key=key)
        made = project_records(reassemble(d, raws))[at]
        self.assertEqual((made.key, made.raw[HEADER:]), (key, payload))
        return made.raw[HEADER:], _own_satellite(made, 9, 9, base)[HEADER:]

    @staticmethod
    def framed(state: bytes, ident: bytes, after: bytes, *, measures: int | None = None, counts: int | None = None) -> bytes:
        """A plug-in's record: the word at +152 measures ``state``, which starts at +172; then ``ident``, a word that counts
        ``after``, and ``after``."""
        measures, counts = len(state) if measures is None else measures, len(after) if counts is None else counts
        return bytes(152) + struct.pack("<I", measures) + bytes(16) + state + ident + struct.pack("<I", counts) + after

    def test_the_id_that_is_new_and_the_bytes_that_stay(self):
        base, ident = property_key_base(data(SAVE)), IDENT
        for what, size, key, tail, (at, end) in (("the reference", 192, base, ident, (176, 192)),
                                                 ("a plug-in of its length", 192, base - 2, ident + bytes(4), (172, 188)),
                                                 ("a plug-in at its key", 464, base, ident + bytes(4), (444, 460)),
                                                 ("an id and the word after it alone", 20, base - 2, ident + bytes(4), (0, 16))):
            with self.subTest(what):
                was, now = self.renewed(size, key, tail)
                self.assertEqual((len(now), now[:at], now[end:]), (size, was[:at], was[end:]))
                self.assertNotEqual(now[at:end], ident)
                self.assertTrue(any(now[at:end]))

    def test_a_plugin_with_no_id_is_copied_as_it_is(self):
        base = property_key_base(data(SAVE))
        for what, tail in (("nothing there", bytes(20)), ("its last four are its own", IDENT + b"\1\2\3\4"), ("one of the last four is", IDENT + b"\0\0\0\1"),
                           ("settings", SETTINGS + bytes(4)), ("the end of a file name", b"AP v1 Sticks.exs" + bytes(4))):
            with self.subTest(what):
                was, now = self.renewed(464, base - 2, tail)
                self.assertEqual(now, was)
        was, now = self.renewed(19, base - 2, IDENT[1:] + bytes(4))
        self.assertEqual(now, was, "a record too short to hold one")

    def test_a_plugin_with_a_compare_copy_gets_its_new_id_before_the_copy(self):
        base, state = property_key_base(data(SAVE)), SETTINGS * 5
        at = 172 + len(state)
        for what, copy in (("a copy", SETTINGS * 4 + bytes.fromhex("0000803f0000003f")), ("a copy that ends in four of 0", SETTINGS * 5),
                           ("a copy that ends as a record with an id does", SETTINGS * 3 + IDENT + bytes(4))):
            with self.subTest(what):
                was, now = self.copied(self.framed(state, IDENT, copy), base - 2)
                self.assertEqual((len(now), now[:at], now[at + 16:]), (len(was), was[:at], was[at + 16:]))
                self.assertNotEqual(now[at:at + 16], IDENT)
                self.assertTrue(any(now[at:at + 16]))

    def test_a_record_that_does_not_measure_out_is_copied_as_it_is(self):
        base, state, copy = property_key_base(data(SAVE)), SETTINGS * 5, SETTINGS * 4 + bytes.fromhex("0000803f0000003f")
        whole = self.framed(state, IDENT, copy)
        for what, payload in (("the word after the id counts a byte more than follows", self.framed(state, IDENT, copy, counts=len(copy) + 1)),
                              ("a byte fewer", self.framed(state, IDENT, copy, counts=len(copy) - 1)),
                              ("nothing", self.framed(state, IDENT, copy, counts=0)),
                              ("the state is measured four short", self.framed(state, IDENT, copy, measures=len(state) - 4)),
                              ("four long", self.framed(state, IDENT, copy, measures=len(state) + 4)),
                              ("past the record's end", self.framed(state, IDENT, copy, measures=len(whole))),
                              ("with its fourth byte set", self.framed(state, IDENT, copy, measures=len(state) | 1 << 24)),
                              ("to the record's last byte", self.framed(state, IDENT, copy, measures=len(whole) - 173)),
                              ("no id by its version digit after the state", self.framed(state, IDENT[:6] + b"\x4e" + IDENT[7:], copy)),
                              ("the record ends inside the word after the id", whole[:172 + len(state) + 18])):
            with self.subTest(what):
                was, now = self.copied(payload, base - 2)
                self.assertEqual(now, was)

    def test_the_version_digit_alone_says_what_is_an_id(self):
        base = property_key_base(data(SAVE))
        for version in range(16):
            for variant in range(16):
                with self.subTest(version=version, variant=variant):
                    tail = IDENT[:6] + bytes((version << 4 | 15 - version, 0xDF, variant << 4 | 9)) + IDENT[9:]
                    was, now = self.renewed(464, base - 2, tail + bytes(4))
                    self.assertEqual((now[:-20], now[-20:-4] == tail, now[-4:]), (was[:-20], version != 1, bytes(4)))

    def test_an_archive_keeps_its_length_and_all_but_its_id(self):
        d, seen = data(SAVE), set()
        for r in project_records(d):
            if r.tag == b"UCuA" and archive_index(r.raw) == 2:
                was, now = r.raw[HEADER:], _own_satellite(r, 9, 9, property_key_base(d))[HEADER:]
                self.assertEqual((len(now), now[:-16]), (len(was), was[:-16]))
                self.assertNotEqual(now[-16:], was[-16:])
                seen.add(r.key)
        self.assertTrue(seen)


if __name__ == "__main__":
    unittest.main()
