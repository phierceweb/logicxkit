"""`add_plugin` on a chain that grows into the two keys Logic keeps under the reference: the
reference, the records under it and the archives above it move up on every channel."""

import struct
import unittest

from _records import proj, rec
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.slots import property_key_base
from logicxkit.logic.services.stream.stream import HEADER, project_records
from test_transplant_ids import au, mono_chan, native, ref

OWNER = 3


def archive(owner: int, key: int, n: int) -> bytes:
    """One of the two keyed-archive records a channel carries at the reference key + 2 and + 3."""
    from test_smart_controls import archive as keyed_archive
    return keyed_archive([], key=key, owner=owner, index=n)


def stray(owner: int, key: int) -> bytes:
    """A non-slot record under the reference, as a recorded channel carries one (68 or 200 bytes)."""
    return rec(b"UCuA", owner, key, bytes(200), 5)


def _keyed(data: bytes, owner: int) -> list[int]:
    return sorted(r.key for r in project_records(data) if r.tag == b"UCuA" and r.owner == owner)


def _shown(data: bytes) -> dict[int, int]:
    from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG
    return {r.owner: struct.unpack_from("<H", r.raw, HEADER + 30)[0]
            for r in project_records(data) if r.tag == CHANNEL_TAG}


def _with_shown(data: bytes, shown: int) -> bytes:
    from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG
    from logicxkit.logic.services.stream.stream import reassemble
    out = []
    for r in project_records(data):
        raw = bytearray(r.raw)
        if r.tag == CHANNEL_TAG:
            struct.pack_into("<H", raw, HEADER + 30, shown)
        out.append(bytes(raw))
    return reassemble(data, out)


class GrowthTest(unittest.TestCase):
    """Logic keeps two keys between the longest chain and the reference. A chain growing into
    them moves the reference, the records under it and the archives above it — on every
    channel, since one key layout serves the project (the logic README, "The slot key range
    grows"): 4 slots on keys 4..7, reference at 10, the archives at 12 and 13."""

    def _project(self, *slots: bytes) -> bytes:
        return proj(mono_chan(OWNER, "Audio 3"), *slots, stray(OWNER, 9), ref(OWNER, 10),
                    archive(OWNER, 12, 1), archive(OWNER, 13, 2),
                    mono_chan(5, "Audio 5"), native(5, 4, 50), ref(5, 10), archive(5, 12, 1), archive(5, 13, 2))

    def test_a_fifth_slot_pushes_the_layout_up_one_key_on_every_channel(self):
        from logicxkit.logic.services.stream.keyflags import flag_errors
        from logicxkit.logic.services.mixer.slots import property_key_base
        data = self._project(*(native(OWNER, 4 + i, i) for i in range(4)))
        out, report = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"]), (8, 1))
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 8, 10, 11, 13, 14])
        self.assertEqual(_keyed(out, 5), [4, 11, 13, 14])
        self.assertEqual(property_key_base(out), 11)
        self.assertEqual(flag_errors(out), [])
        self.assertIn(ref(OWNER, 11), out)

    def test_a_reference_further_up_keeps_its_place_over_the_slots_shown(self):
        """Reference 13 over slots to key 7: a slot at key 8 shows one slot more and moves the reference to 14 and
        the archives to 16 and 17, the block as far past the slots shown as the input had it."""
        from logicxkit.logic.services.stream.keyflags import flag_errors
        data = proj(mono_chan(OWNER, "Audio 3"), *(native(OWNER, 4 + i, i) for i in range(4)), ref(OWNER, 13),
                    archive(OWNER, 15, 1), archive(OWNER, 16, 2),
                    mono_chan(5, "Audio 5"), native(5, 4, 50), ref(5, 13), archive(5, 15, 1), archive(5, 16, 2))
        out, report = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"]), (8, 1))
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 8, 14, 16, 17])
        self.assertEqual(_keyed(out, 5), [4, 14, 16, 17])
        self.assertEqual(flag_errors(out), [])

    def test_an_add_on_an_empty_channel_grows_the_range_once(self):
        """Channel 3 empty, channel 5 on keys 4..6, the reference at 10 (headroom 4): an add at
        position 5 lands on key 8 and moves the reference to 12, not twice to 14."""
        data = proj(mono_chan(OWNER, "Audio 3"), stray(OWNER, 9), ref(OWNER, 10), archive(OWNER, 12, 1), archive(OWNER, 13, 2),
                    mono_chan(5, "Audio 5"), *(native(5, 4 + i, i) for i in range(3)), ref(5, 10), archive(5, 12, 1), archive(5, 13, 2))
        out, report = add_plugin(data, OWNER, au(9, 4, 7), at=5)
        self.assertEqual((report["key"], report["grown"]), (8, 2))
        self.assertEqual(_keyed(out, OWNER), [8, 11, 12, 14, 15])
        self.assertEqual(_keyed(out, 5), [4, 5, 6, 12, 14, 15])

    def _instrument_project(self) -> bytes:
        """`Inst 3`'s instrument on key 4 and three effects on 5..7, the reference's place at 9 (the archives at 11 and
        12 put it there): four slots shown and one key between them and it, as Logic lays an instrument with effects
        out (`instrument-fx-chromaglow-logic-13-0-1`)."""
        return proj(mono_chan(OWNER, "Inst 3"), *(native(OWNER, 4 + i, i) for i in range(4)),
                    archive(OWNER, 11, 1), archive(OWNER, 12, 2),
                    mono_chan(5, "Audio 5"), native(5, 4, 50), archive(5, 11, 1), archive(5, 12, 2))

    def test_with_a_strip_at_the_reference_the_range_rises_with_the_slots_shown(self):
        """The same chains with a saved strip at the reference's key: an add on `Audio 5` that lands on key 7, the
        highest key already, needs a fifth slot shown and moves the range a key, as a fourth effect on `Inst 3` does;
        one that lands on key 6 needs no more than the four the instrument's effects do and moves nothing."""
        data = proj(mono_chan(OWNER, "Inst 3"), *(native(OWNER, 4 + i, i) for i in range(4)), ref(OWNER, 12),
                    archive(OWNER, 14, 1), archive(OWNER, 15, 2),
                    mono_chan(5, "Audio 5"), native(5, 4, 50), ref(5, 12), archive(5, 14, 1), archive(5, 15, 2))
        out, report = add_plugin(data, 5, au(9, 4, 7), at=4)
        self.assertEqual((report["key"], report["grown"]), (7, 1))
        self.assertEqual(_keyed(out, 5), [4, 7, 13, 15, 16])
        out, report = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"], property_key_base(out)), (8, 1, 13))
        out, report = add_plugin(data, 5, au(9, 4, 7), at=3)
        self.assertEqual((report["key"], report["grown"]), (6, 0))
        self.assertEqual(_keyed(out, 5), [4, 6, 12, 14, 15])

    def test_an_audio_chain_as_long_as_the_instruments_moves_the_range_a_key(self):
        """Four effects on `Audio 5` need five slots shown, where the instrument's three effects needed four: the
        reference moves to 10, one key clear of them, though no slot passes key 7."""
        out, report = add_plugin(self._instrument_project(), 5, au(9, 4, 7), at=4)
        self.assertEqual((report["key"], report["grown"], property_key_base(out)), (7, 1, 10))
        self.assertEqual(_keyed(out, 5), [4, 7, 12, 13])
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 12, 13])

    def test_an_effect_after_the_instrument_moves_the_range_as_far_as_the_slots_shown(self):
        """A fourth effect on `Inst 3` needs five slots shown, one more: the reference moves one key, to 10."""
        out, report = add_plugin(self._instrument_project(), OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"], property_key_base(out)), (8, 1, 10))
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 8, 12, 13])

    def test_a_reference_with_no_key_between_it_and_the_slots_shown_is_moved_up(self):
        """`Audio 3`'s four effects show five slots with the reference's place at 9, one key short of Logic's layout:
        an add on channel 5 that lengthens nothing moves it to 10."""
        data = proj(mono_chan(OWNER, "Audio 3"), *(native(OWNER, 4 + i, i) for i in range(4)),
                    archive(OWNER, 11, 1), archive(OWNER, 12, 2),
                    mono_chan(5, "Audio 5"), native(5, 4, 50), archive(5, 11, 1), archive(5, 12, 2))
        out, report = add_plugin(data, 5, au(9, 4, 7), at=2)
        self.assertEqual((report["key"], report["grown"], property_key_base(out)), (5, 1, 10))
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 12, 13])

    def test_a_slot_under_the_projects_highest_key_moves_nothing(self):
        """Channel 3 runs to key 7; a second slot on channel 5 lands at 5, inside the range."""
        data = self._project(*(native(OWNER, 4 + i, i) for i in range(4)))
        out, report = add_plugin(data, 5, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"]), (5, 0))
        self.assertEqual(_keyed(out, 5), [4, 5, 10, 12, 13])
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 9, 10, 12, 13])

    def _chain_of(self, n: int, label: str = "Audio 3") -> bytes:
        """``n`` slots on keys 4.. with one key between the slots shown and the reference's place, as a blank project
        lays them (no strip there)."""
        shown = min(max(n + 1, 2), 15)
        top = 4 + shown + 1
        return proj(mono_chan(OWNER, label), *(native(OWNER, 4 + i, i) for i in range(n)),
                    archive(OWNER, top + 2, 1), archive(OWNER, top + 3, 2))

    def test_a_fifteenth_effect_shows_fifteen_slots_and_moves_nothing(self):
        """Logic shows no empty slot past fifteen (`stockfx-dist-mono-13-0`): the reference stays at 20."""
        out, report = add_plugin(self._chain_of(14), OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"], set(_shown(out).values())), (18, 0, {15}))

    def test_a_sixteenth_slot_is_refused(self):
        for label, n in (("Audio 3", 15), ("Inst 3", 16)):
            with self.subTest(label), self.assertRaisesRegex(ValueError, "past the fifteen audio effect slots"):
                add_plugin(self._chain_of(n, label), OWNER, au(9, 4, 7))
        with self.assertRaisesRegex(ValueError, "slot 16 is past"):
            add_plugin(self._chain_of(14), OWNER, au(9, 4, 7), at=16)

    def test_a_front_insert_on_a_full_chain_grows_too(self):
        data = self._project(*(native(OWNER, 4 + i, i) for i in range(4)))
        out, report = add_plugin(data, OWNER, au(9, 4, 7), at=1)
        self.assertEqual((report["moved"], report["grown"]), ([(4, 5), (5, 6), (6, 7), (7, 8)], 1))
        self.assertEqual(_keyed(out, OWNER), [4, 5, 6, 7, 8, 10, 11, 13, 14])

    def test_every_channel_record_shows_the_longest_chain_plus_one(self):
        """Channel record +30: five slots on keys 4..8 show six, on the other channel too."""
        data = self._project(*(native(OWNER, 4 + i, i) for i in range(4)))
        out, _ = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual(_shown(out), {OWNER: 6, 5: 6})

    def test_the_projects_shown_count_is_the_highest_any_record_carries(self):
        from logicxkit.logic.services.mixer.shown import shown_slots
        self.assertEqual(shown_slots(self._project(native(OWNER, 4, 1))), 0)
        self.assertEqual(shown_slots(_with_shown(self._project(native(OWNER, 4, 1)), 9)), 9)

    def test_the_shown_count_never_drops(self):
        data = _with_shown(self._project(native(OWNER, 4, 1)), 9)
        out, _ = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual(_shown(out), {OWNER: 9, 5: 9})

    def test_the_reference_position_is_read_from_the_archives_when_no_channel_names_a_strip(self):
        from logicxkit.logic.services.mixer.slots import property_key_base
        data = proj(mono_chan(OWNER, "Audio 3"), native(OWNER, 6, 1), archive(OWNER, 11, 1), archive(OWNER, 12, 2))
        self.assertEqual(property_key_base(data), 9)
        out, report = add_plugin(data, OWNER, au(9, 4, 7))
        self.assertEqual((report["key"], report["grown"]), (7, 1))
        self.assertEqual(_keyed(out, OWNER), [6, 7, 12, 13])


if __name__ == "__main__":
    unittest.main()
