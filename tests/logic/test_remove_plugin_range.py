"""`remove_plugin` and the key range on Logic's saves and on synthetic layouts: the move `docs/commands.md` states
for a removal (run over generated projects in `test_documented_rules.py`), each of its stops, and the channel
records' flag words trimmed with it."""

import struct
import unittest

import _goldens
from _records import proj, rec
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.key_range import at_rest, settle_range
from logicxkit.logic.services.mixer.remove_plugin import clear_slots, remove_plugin
from logicxkit.logic.services.mixer.shown import chains_need, show_slots, shown_slots
from logicxkit.logic.services.mixer.slots import archive_index, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.keyflags import flag_errors, flag_words, sync_key_flags, trim_key_flags
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data
from test_smart_controls import archive
from test_transplant_ids import mono_chan, native, ref

LONGEST = "inserts-native-all-logic"                             # Audio 1 holds eight effects, the instruments one each
TWO_CHAINS = "addplugin-mid-mine"                                # Audio 1 holds slots up to 9, Output 1-2 four
FIFTEEN = "stockfx-dist-mono-13-0"                               # Audio 1 holds fifteen effects
MIDI = "instrument-fx-two-midi-two-audio-resave-logic-13-0-1"           # Inst 1: two MIDI effects, the instrument, two audio effects
OFF_RULE = "strip-reference-reset-logic"                         # shows three slots where its chains need two
NO_ARCHIVES = "slider-nbr-hi-ties1-raw"                          # five effects on Output 1-2, an instrument on Inst 1, no archive


def layout(data: bytes, label: str) -> tuple[int, int, int, list[int]]:
    """(shown slots, the reference's place, the channel's flag words, its archive keys)."""
    owner = owner_by_label(data, label)
    records = project_records(data)
    channel = max((r.raw for r in records if r.tag == b"OCuA" and r.owner == owner), key=len)
    return (shown_slots(data), property_key_base(data), flag_words(channel[HEADER:]),
            [r.key for r in records if r.owner == owner and archive_index(r.raw)])


def channel_records(data: bytes) -> list[bytes]:
    return [r.raw for r in project_records(data) if r.tag == b"OCuA"]


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


@_goldens.needs(LONGEST, TWO_CHAINS, FIFTEEN, MIDI, OFF_RULE, NO_ARCHIVES)
class RangeAfterARemovalTest(unittest.TestCase):
    def test_the_longest_chain_shortened_takes_the_range_down_a_key(self):
        before = data(LONGEST)
        after, _ = remove_plugin(before, owner_by_label(before, "Audio 1"), 1)
        self.assertEqual((layout(before, "Audio 1"), layout(after, "Audio 1")), ((9, 12, 16, [14, 15]), (8, 11, 15, [13, 14])))
        self.assertEqual(layout(after, "Inst 1"), (8, 11, 15, [14]))               # every channel, not the edited one alone
        self.assertEqual([r.key for r in channel_slots(after, owner_by_label(after, "Audio 1"))], [2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(flag_errors(after), [])

    def test_the_longest_chain_cleared_takes_the_range_down_to_the_next_longest(self):
        before = data(LONGEST)
        after, removed = clear_slots(before, owner_by_label(before, "Audio 1"))
        self.assertEqual((removed, layout(after, "Audio 1")), ([2, 3, 4, 5, 6, 7, 8, 9], (2, 5, 9, [7, 8])))
        self.assertEqual((layout(after, "Inst 1"), flag_errors(after)), ((2, 5, 9, [8]), []))

    def test_a_shorter_chain_cleared_moves_nothing(self):
        before = data(TWO_CHAINS)
        after, _ = clear_slots(before, owner_by_label(before, "Output 1-2"))
        self.assertEqual(layout(after, "Audio 1"), layout(before, "Audio 1"))

    def test_a_channel_none_of_whose_records_moved_keeps_its_flag_words(self):
        """No archives in this project: Inst 1 holds its instrument and four flag words. Shortening the longest chain,
        on the output, lowers the shown slots and leaves Inst 1's record as it was; putting the effect back leaves
        every channel record as the input had it."""
        before = data(NO_ARCHIVES)
        owner = owner_by_label(before, "Output 1-2")
        last = channel_slots(before, owner)[-1].raw
        after, _ = remove_plugin(before, owner, 5)
        self.assertEqual((shown_slots(before), shown_slots(after)), (6, 5))
        self.assertEqual((layout(before, "Inst 1")[2], layout(after, "Inst 1")[2]), (4, 4))
        back, _ = add_plugin(after, owner, last, at=5)
        self.assertEqual(channel_records(back), channel_records(before))

    def test_a_shorter_chain_shortened_moves_nothing(self):
        before = data(TWO_CHAINS)
        after, _ = remove_plugin(before, owner_by_label(before, "Output 1-2"), 1)
        self.assertEqual((layout(before, "Audio 1"), layout(after, "Audio 1")), ((10, 13, 17, [15, 16]),) * 2)

    def test_a_full_chain_of_fifteen_already_shows_no_empty_slot(self):
        before = data(FIFTEEN)
        first, base = slot_index_base(before), property_key_base(before)
        self.assertEqual((shown_slots(before), chains_need(before, first, base), at_rest(before, first, base)), (15, 15, True))
        after, _ = remove_plugin(before, owner_by_label(before, "Audio 1"), 15)
        self.assertEqual(layout(after, "Audio 1"), layout(before, "Audio 1"))       # fourteen effects and the empty slot

    def test_a_project_with_midi_effects_is_left_as_it_is(self):
        before = data(MIDI)
        first, base = slot_index_base(before), property_key_base(before)
        self.assertFalse(at_rest(before, first, base))
        after, _ = remove_plugin(before, owner_by_label(before, "Inst 1"), 3)
        self.assertLess(chains_need(after, first, base), shown_slots(after))        # a lower count would fit: not ours to move
        self.assertEqual(layout(after, "Inst 1")[:2], layout(before, "Inst 1")[:2])

    def test_a_layout_logic_does_not_write_is_left_as_it_is(self):
        before = data(OFF_RULE)
        first, base = slot_index_base(before), property_key_base(before)
        self.assertEqual((shown_slots(before), chains_need(before, first, base)), (3, 2))
        owner = next(r.owner for r in project_records(before) if channel_slots(before, r.owner))
        after, _ = remove_plugin(before, owner, 1)
        self.assertEqual((shown_slots(after), property_key_base(after)), (3, base))

    def test_a_clear_leaves_those_two_projects_ranges_as_well(self):
        for key, label in ((MIDI, "Inst 1"), (OFF_RULE, None)):
            with self.subTest(project=key):
                before = data(key)
                owner = owner_by_label(before, label) if label else next(r.owner for r in project_records(before) if channel_slots(before, r.owner))
                after, removed = clear_slots(before, owner)
                self.assertTrue(removed)
                self.assertEqual((shown_slots(after), property_key_base(after)), (shown_slots(before), property_key_base(before)))


def project(*extra: bytes, shown: int = 4) -> bytes:
    """Owner 3 with three slots on keys 4..6 under a reference at 10, archives at 12 and 13; owner 5 with one.
    Four slots shown: the three and an empty one."""
    return show_slots(proj(mono_chan(3, "Audio 3"), native(3, 4, 1), native(3, 5, 2), native(3, 6, 3), *extra, ref(3, 10),
                           archive([], key=12, owner=3), archive([], key=13, owner=3, index=2),
                           mono_chan(5, "Audio 5"), native(5, 4, 50), ref(5, 10)), shown)


def keys(data: bytes, owner: int = 3) -> list[int]:
    return [r.key for r in project_records(data) if r.tag == b"UCuA" and r.owner == owner]


class SettleTest(unittest.TestCase):
    def test_the_satellites_move_down_as_far_as_the_count_drops(self):
        out, _ = remove_plugin(project(), 3, 3)
        self.assertEqual((shown_slots(out), keys(out), keys(out, 5)), (3, [4, 5, 9, 11, 12], [4, 9]))

    def test_a_record_that_would_land_on_a_held_key_stops_the_move(self):
        """A record at key 8 moves with the reference; one at key 7 does not, and holds the key it would take."""
        held = [rec(b"UCuA", 3, key, bytes(200), 5) for key in (7, 8)]
        out, _ = remove_plugin(project(*held), 3, 3)
        self.assertEqual((shown_slots(out), keys(out)), (4, [4, 5, 7, 8, 10, 12, 13]))

    def test_a_record_that_would_fall_under_the_first_slot_key_stops_the_move(self):
        """Five slots shown over no plug-in, the reference at 6: a record two keys under it would land on key 1."""
        data = show_slots(proj(mono_chan(3, "Audio 3"), rec(b"UCuA", 3, 4, bytes(200), 5), ref(3, 6)), 5)
        self.assertEqual((chains_need(data, 4, 6), settle_range(data, 4, 6)), (2, data))

    def test_a_count_already_at_what_the_chains_need_moves_nothing(self):
        data = project()
        self.assertEqual(settle_range(data, 4, 10), data)


class TrimTest(unittest.TestCase):
    """A synthetic channel record carries fourteen flag words."""

    def channel(self, *slot_keys: int) -> bytes:
        return sync_key_flags(proj(mono_chan(3, "Audio 3"), *[native(3, k, k) for k in slot_keys]))

    def words(self, data: bytes) -> int:
        return flag_words(project_records(data)[0].raw[HEADER:])

    def test_clear_trailing_words_go_up_to_the_count_asked(self):
        data = self.channel(4, 5)
        self.assertEqual(self.words(data), 14)
        trimmed = trim_key_flags(data, 2, {3})
        self.assertEqual((self.words(trimmed), flag_errors(trimmed)), (12, []))
        self.assertEqual(self.words(trim_key_flags(data, 20, {3})), 6)               # the word of key 5 stays
        self.assertEqual(trim_key_flags(data, 2, {4}), data)                          # another channel's records moved
        record = project_records(trimmed)[0].raw
        self.assertEqual(struct.unpack_from("<I", record, 28)[0], len(record) - HEADER)

    def test_a_set_last_word_is_kept(self):
        data = self.channel(13)
        self.assertEqual(trim_key_flags(data, 3, {3}), data)


if __name__ == "__main__":
    unittest.main()
