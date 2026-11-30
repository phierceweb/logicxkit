"""`send --remove` and the slot base: Logic keeps the base one past the most sends any channel carries,
never under 2, and its save of a removal on a Logic 13.0 project moved the base down with the sends
(`send-remove-ours-resave-13-0-logic`). The writer makes that move on a 13.0 project and on a 12.x one, which Logic
13.0 opened and saved with the lowered base as written (`send-remove-12-ours-resave-13-0-logic`,
`send-remove-three-ours-resave-13-0-logic`)."""

import struct
import unittest

import _goldens
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.mixer import is_channel_count
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.sends_write import add_send, remove_sends
from logicxkit.logic.services.mixer.slotkeys import COUNT_BASE_AT, base_for_sends
from logicxkit.logic.services.mixer.slots import SLOT_INDEX_AT, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.keyflags import BASE_SIZE, flag_errors, flag_words
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logic.services.stream import validate
from logicxkit.logic.services.stream.validate import FORMAT_AT, validate_project
from logicxkit.logicx import project_data

TWO_SENDS_13, TWO_SENDS_12 = "send-two-base-3-13-0-logic", "send-two-base-3-logic"     # Audio 1 sends to Bus 1 and Bus 2
OFF_RULE = "send-remove-ours-13-0"                  # a 13.0 project at base 3 with no send


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def count_base(d: bytes) -> int:
    (record,) = [r.raw for r in project_records(d) if is_channel_count(r)]
    return record[HEADER + COUNT_BASE_AT]


def slots(d: bytes) -> list[tuple[int, int]]:
    """(key, slot index) of every plug-in slot in the project."""
    owners = {r.owner for r in project_records(d)}
    return sorted((r.key, r.raw[HEADER + SLOT_INDEX_AT]) for o in owners for r in channel_slots(d, o))


def spare_words(d: bytes) -> set[int]:
    """Flag words past the reference's key on each channel record that carries any: four on every save of Logic's
    here, before the removal and after."""
    return {flag_words(r.raw[HEADER:]) - property_key_base(d) for r in project_records(d)
            if r.tag == b"OCuA" and len(r.raw) - HEADER > BASE_SIZE and flag_words(r.raw[HEADER:])}


def with_count_base(d: bytes, value: int) -> bytes:
    out = []
    for r in project_records(d):
        raw = bytearray(r.raw)
        if is_channel_count(r):
            raw[HEADER + COUNT_BASE_AT] = value
        out.append(bytes(raw))
    return reassemble(d, out)


@_goldens.needs(TWO_SENDS_13, TWO_SENDS_12, OFF_RULE)
class BaseAfterARemovalTest(unittest.TestCase):
    def test_the_base_follows_the_sends_down_on_a_13_0_project(self):
        before = data(TWO_SENDS_13)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual((slot_index_base(before), count_base(before), slots(before)), (3, 3, [(3, 0)]))
        self.assertEqual((slot_index_base(after), count_base(after), slots(after)), (2, 2, [(2, 0)]))
        self.assertEqual((read_sends(after), validate_project(after), flag_errors(after)), ({}, [], []))
        self.assertEqual((spare_words(before), spare_words(after)), ({4}, {4}))

    def test_a_channel_that_still_holds_two_sends_keeps_the_base(self):
        before = data(TWO_SENDS_13)
        other = owner_by_label(before, "Audio 2")
        for bus in (1, 2):
            before, _ = add_send(before, owner=other, bus=bus)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual((base_for_sends(after), slot_index_base(after), slots(after)), (3, 3, [(3, 0)]))

    def test_one_send_left_in_the_project_takes_the_base_to_two(self):
        before = data(TWO_SENDS_13)
        before, _ = add_send(before, owner=owner_by_label(before, "Audio 2"), bus=1)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual((base_for_sends(after), slot_index_base(after), slots(after)), (2, 2, [(2, 0)]))

    def test_a_send_left_past_a_skipped_key_keeps_the_base(self):
        """Audio 2 holds one send, on key 2: a base of 2 would put the first slot on it. The writer leaves
        the base wherever the sends left skip a key, by choice: no save shows what Logic does there."""
        before = data(TWO_SENDS_13)
        other = owner_by_label(before, "Audio 2")
        before, _ = add_send(before, owner=other, bus=1, key=2)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual([s.key for s in read_sends(after)[other]], [2])
        self.assertEqual((slot_index_base(after), count_base(after), slots(after)), (3, 3, [(3, 0)]))

    def test_the_base_follows_on_a_12_x_project_too(self):
        before = data(TWO_SENDS_12)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual((slot_index_base(before), slot_index_base(after), count_base(after), slots(after)), (3, 2, 2, [(2, 0)]))
        self.assertEqual((validate_project(after), flag_errors(after)), ([], []))
        self.assertEqual((spare_words(before), spare_words(after)), ({4}, {4}))

    def test_a_count_record_that_does_not_carry_the_base_keeps_its_byte(self):
        before = with_count_base(data(TWO_SENDS_13), 7)
        after = remove_sends(before, owner=owner_by_label(before, "Audio 1"))
        self.assertEqual((slot_index_base(after), count_base(after)), (2, 7))

    def test_a_format_no_save_shows_it_on_keeps_its_base(self):
        before = bytearray(data(TWO_SENDS_13))
        struct.pack_into("<H", before, FORMAT_AT, 2515)
        with validate.writing_formats((2515,)):
            after = remove_sends(bytes(before), owner=owner_by_label(bytes(before), "Audio 1"))
        self.assertEqual((slot_index_base(after), count_base(after)), (3, 3))

    def test_a_base_logic_would_not_have_written_is_left(self):
        """The staged removal kept base 3 with no send left: not the base its sends give, so a send added and
        removed again moves nothing."""
        before = data(OFF_RULE)
        self.assertEqual((slot_index_base(before), base_for_sends(before)), (3, 2))
        owner = owner_by_label(before, "Audio 1")
        added, _ = add_send(before, owner=owner, bus=1)
        after = remove_sends(added, owner=owner)
        self.assertEqual((slot_index_base(after), count_base(after), slots(after)), (3, 3, [(3, 0)]))


if __name__ == "__main__":
    unittest.main()
