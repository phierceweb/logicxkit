"""`add-plugin`'s mid-chain insert and append as staged, reproduced from their inputs and held
to Logic's re-saves (2026-09-21). Skips without the public corpus."""

import struct
import unittest

import _goldens
from goldens.test_logic_13_0_regions import CHURN, compared, records
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG, is_channel_count
from logicxkit.logic.services.mixer.shown import SHOWN_MIRROR_AT, shown_slots
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logic.services.mixer.plugin_library import find_donor, load_library
from logicxkit.logic.services.mixer.slots import SHOWN_AT, archive_index, property_key_base
from logicxkit.logic.services.stream.keyflags import flag_words
from logicxkit.logic.services.mixer.smart_controls import mapping_slots
from logicxkit.logic.services.mixer.transplant import channel_slots, slot_class_version
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

SOURCE = "master-track-limiter-logic"
LIBRARY = [PACKAGED / "donors"]          # the package's own donors: the same on every machine
CASES = (("addplugin-mid-mine", "addplugin-mid-logic", 6), ("addplugin-end-mine", "addplugin-end-logic", None))  # slot 6: the Multipressor's
KEYS = (SOURCE,) + tuple(k for case in CASES for k in case[:2])
LABEL, PLUGIN = "Audio 1", "Channel EQ"


def _slots(data: bytes) -> list[bytes]:
    return [r.raw for r in channel_slots(data, owner_by_label(data, LABEL))]


def _archives(data: bytes) -> list[bytes]:
    owner = owner_by_label(data, LABEL)
    return [r.raw for r in project_records(data) if r.tag == b"UCuA" and r.owner == owner and archive_index(r.raw)]


def _channel_record(data: bytes) -> bytes:
    owner = owner_by_label(data, LABEL)
    return max((r.raw for r in project_records(data) if r.tag == CHANNEL_TAG and r.owner == owner), key=len)


def _channel_words(data: bytes) -> tuple[int, int]:
    """The edited channel's shown-slot count and its flag-word count."""
    payload = _channel_record(data)[HEADER:]
    return struct.unpack_from("<H", payload, SHOWN_AT)[0], flag_words(payload)


def _mirror(data: bytes) -> int:
    (record,) = [r.raw for r in project_records(data) if is_channel_count(r)]
    return record[HEADER + SHOWN_MIRROR_AT]


def _with_mirror(data: bytes, value: int) -> bytes:
    """The staged write with the channel-count record's shown-slot copy at ``value``: the staged write
    lacks the copy the writer sets, as Logic's re-save set it."""
    out = []
    for r in project_records(data):
        raw = bytearray(r.raw)
        if is_channel_count(r):
            raw[HEADER + SHOWN_MIRROR_AT] = value
        out.append(bytes(raw))
    return reassemble(data, out)


@_goldens.needs(*KEYS)
class ResaveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = project_data(_goldens.path(SOURCE))
        cls.donor = find_donor(load_library(LIBRARY), PLUGIN, width=None,
                               version=slot_class_version(cls.source))

    def _ours(self, at):
        out, _ = add_plugin(self.source, owner_by_label(self.source, LABEL), self.donor.raw, at=at,
                            type_id=self.donor.type_id)
        return out

    def test_the_writes_are_reproduced_from_their_inputs(self):
        for mine_key, logic_key, at in CASES:
            with self.subTest(mine_key):
                ours = self._ours(at)
                self.assertEqual(ours, _with_mirror(project_data(_goldens.path(mine_key)), _mirror(ours)))
                self.assertEqual(_mirror(ours), _mirror(project_data(_goldens.path(logic_key))))

    def test_logic_kept_every_slot_as_written(self):
        """Byte for byte, the new slot included: the packaged donor's +76 token came back
        unchanged (another donor's stale one came back as 0 — the logic README)."""
        for mine_key, logic_key, _at in CASES:
            with self.subTest(logic_key):
                mine, logic = project_data(_goldens.path(mine_key)), project_data(_goldens.path(logic_key))
                self.assertEqual(_slots(mine), _slots(logic))

    def test_logic_kept_the_archives_the_channel_record_and_the_layout(self):
        for mine_key, logic_key, _at in CASES:
            with self.subTest(logic_key):
                mine, logic = project_data(_goldens.path(mine_key)), project_data(_goldens.path(logic_key))
                self.assertEqual(_archives(mine), _archives(logic))
                self.assertEqual(_channel_record(mine), _channel_record(logic))
                self.assertEqual(property_key_base(mine), property_key_base(logic))
                facts = _goldens.entry(logic_key)["facts"]
                self.assertEqual([r.key for r in channel_slots(logic, owner_by_label(logic, LABEL))], facts["keys"])
                self.assertEqual(struct.unpack_from("<H", _channel_record(logic), HEADER + 30)[0], facts["shown"])

    def test_the_moved_mappings_point_at_the_moved_plug_in(self):
        logic = project_data(_goldens.path("addplugin-mid-logic"))
        slots = mapping_slots(_archives(logic)[0])
        self.assertTrue(slots)
        self.assertEqual(set(slots), {_goldens.entry("addplugin-mid-logic")["facts"]["mapping_slots"]})


EDIT_KEYS = ("addplugin-mid-mine", "addplugin-remove-mine", "addplugin-remove-logic", "addplugin-remove-logic-12-4",
             "addplugin-replace-mine", "addplugin-replace-logic", "addplugin-replace-logic-12-4")


@_goldens.needs(*EDIT_KEYS)
class RemoveReplaceTest(unittest.TestCase):
    """One slot out, and another plug-in in its place, from the mid-chain write; held to
    Logic's re-saves (2026-09-22)."""

    @classmethod
    def setUpClass(cls):
        from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
        cls.source = project_data(_goldens.path("addplugin-mid-mine"))
        owner = owner_by_label(cls.source, LABEL)
        cls.removed, _ = remove_plugin(cls.source, owner, 6)            # slot 6: the Channel EQ the mid write put there
        gain = find_donor(load_library(LIBRARY), "Gain", width=None, version=slot_class_version(cls.source))
        cls.replaced, _ = add_plugin(cls.removed, owner, gain.raw, at=6, type_id=gain.type_id)

    def test_a_fresh_write_is_laid_out_as_logics_re_save(self):
        """The staged writes left the key range where the removal found it (the remove) or a key higher (the
        replace), and Logic 12.3.1 moved it: shown slots 10 to 9 after the remove, the archives down a key, the
        channel records a flag word shorter. On this input the writers lay it out that way, so outside the per-save
        records a fresh write differs from Logic 12.3.1's re-save, and from 12.4's, in the arrange row's mark alone."""
        row_mark = {(b"karT", 65535, 0, 1): (43,)}
        for ours, logic_key in ((self.removed, "addplugin-remove-logic"), (self.replaced, "addplugin-replace-logic"),
                                (self.removed, "addplugin-remove-logic-12-4"), (self.replaced, "addplugin-replace-logic-12-4")):
            with self.subTest(logic_key):
                only_ours, only_logic, changed = compared([r for r in project_records(ours) if r.tag not in CHURN],
                                                          records(logic_key))
                self.assertEqual((only_ours, only_logic, changed), ([], [], row_mark))
        self.assertEqual(_mirror(self.replaced), _mirror(project_data(_goldens.path("addplugin-replace-logic"))))

    def test_the_staged_writes_carry_the_range_logic_moved(self):
        mine = lambda key: _channel_words(project_data(_goldens.path(key)))                          # noqa: E731
        self.assertEqual((mine("addplugin-remove-mine"), mine("addplugin-remove-logic"), _channel_words(self.removed)),
                         ((10, 17), (9, 16), (9, 16)))
        self.assertEqual((mine("addplugin-replace-mine"), mine("addplugin-replace-logic"), _channel_words(self.replaced)),
                         ((10, 18), (10, 17), (10, 17)))

    def test_logic_kept_every_slot_as_written(self):
        for mine_key, logic_key in (("addplugin-remove-mine", "addplugin-remove-logic"),
                                    ("addplugin-replace-mine", "addplugin-replace-logic")):
            with self.subTest(logic_key):
                mine, logic = project_data(_goldens.path(mine_key)), project_data(_goldens.path(logic_key))
                self.assertEqual(_slots(mine), _slots(logic))
                facts = _goldens.entry(logic_key)["facts"]
                self.assertEqual([r.key for r in channel_slots(logic, owner_by_label(logic, LABEL))], facts["keys"])

    def test_the_replaced_slots_mappings_went_and_the_rest_moved_back(self):
        """The mid write mapped every knob to slot index 6 (Multipressor, moved to 7 by the
        insert); after the removal they read 5 again, and the replacement moves them to 6."""
        self.assertEqual(set(mapping_slots(_archives(self.removed)[0])), {5})
        self.assertEqual(set(mapping_slots(_archives(self.replaced)[0])), {6})



VGEQ = tuple((f"instrument-set-vgeq{n}-mine", f"instrument-set-vgeq{n}-resave-logic") for n in ("", "2", "3"))


@_goldens.needs(*(k for pair in VGEQ for k in pair))
class AnEffectAfterAnInstrumentTest(unittest.TestCase):
    def test_logic_moves_the_reference_and_every_channels_archives_back_a_key(self):
        """Three writes that put a Vintage Graphic EQ after `Inst 1`'s instrument, staged with three slots shown and
        the reference a key past Logic's place: Logic 12.4's re-save showed two and moved the reference and each
        channel's archives down a key at their lengths (`Inst 2`'s two end in 16 bytes the re-save rewrote). The
        writer lays an effect after an instrument out at Logic's place itself (`test_documented_growth.py`)."""
        for ours, logic in VGEQ:
            with self.subTest(ours):
                a, b = project_data(_goldens.path(ours)), project_data(_goldens.path(logic))
                self.assertEqual((shown_slots(a), shown_slots(b)), (3, 2))
                self.assertEqual(property_key_base(a) - property_key_base(b), 1)
                archived = [[(r.owner, r.key, len(r.raw)) for r in project_records(d)
                             if r.tag == b"UCuA" and archive_index(r.raw)] for d in (a, b)]
                self.assertTrue(archived[0])
                self.assertEqual([(o, k - 1, n) for o, k, n in archived[0]], archived[1])

if __name__ == "__main__":
    unittest.main()
