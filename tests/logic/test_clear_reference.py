"""A strip reference taken off a channel: its record goes with its key flag and, unless the caller says so, the bit that
marks a loaded setting, and every other byte of the project stays where it was. A template run takes one off only once
the channel's chain is replaced: a chain that is refused or fails keeps it. The saves are Logic's own, a library setting
loaded on Audio 1."""

import itertools
import struct
import unittest

import _goldens
from _cli import count, data, owner
from _records import chan, proj, rec
from logicxkit.logic.orchestrators.apply_ops import apply
from logicxkit.logic.orchestrators.apply_template import plan
from logicxkit.logic.services.mixer.chains import channel_references
from logicxkit.logic.services.mixer.slots import property_key_base
from logicxkit.logic.services.mixer.transplant import channel_slots, clear_reference, setting_loaded
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.keyflags import FLAGS_AT
from logicxkit.logic.services.stream.stream import HEADER, project_records

SAVES = ("strip-reference-library-logic", "strip-reference-chains-resave-logic", "strip-reference-library-13-0-logic",
         "retrack-map-ours-resave-13-0-logic")
TEMPLATE, SONG = "stockfx-dist-defaults-12-4", "strip-reference-library-logic"
STAYS = "it stays: the run does not replace this channel's chain"


def channel_record(project: bytes, at: int) -> bytes:
    return next(r.raw for r in project_records(project) if r.tag == b"OCuA" and r.owner == at and len(r.raw) - HEADER >= 201)


def with_setting_loaded(project: bytes, at: int, loaded: bool) -> bytes:
    """The project with the channel's loaded-setting bit as ``loaded`` says: a worked-on song holds both kinds."""
    raw = channel_record(project, at)
    word = raw[HEADER + 80] & ~4 | (4 if loaded else 0)
    return project.replace(raw, raw[:HEADER + 80] + bytes([word]) + raw[HEADER + 81:])


class ClearReferenceTest(unittest.TestCase):
    @_goldens.needs(*SAVES)
    def test_the_record_its_flag_and_the_loaded_bit_go_and_nothing_else_moves(self):
        for key, loaded in itertools.product(SAVES, (False, True)):
            with self.subTest(key, loaded=loaded):
                before = data(key)
                at, place = owner(before, "Audio 1"), property_key_base(before)
                self.assertTrue(setting_loaded(before, at))
                out = clear_reference(before, at, loaded=loaded)
                self.assertEqual(setting_loaded(out, at), loaded)
                self.assertEqual(channel_references(out), {})
                self.assertEqual(property_key_base(out), place)
                self.assertEqual([r.raw for r in channel_slots(out, at)], [r.raw for r in channel_slots(before, at)])
                left = [r for r in project_records(before) if (r.tag, r.owner, r.key) != (b"UCuA", at, place)]
                moved = [(a, b.raw) for a, b in zip(left, project_records(out), strict=True) if a.raw != b.raw]
                self.assertEqual([(a.tag, a.owner) for a, _b in moved], [(b"OCuA", at)])
                record, after = moved[0][0].raw, moved[0][1]
                self.assertEqual([i - HEADER for i, (a, b) in enumerate(zip(record, after, strict=True)) if a != b],
                                 [80] * (not loaded) + [FLAGS_AT + 4 * place])
                self.assertEqual((record[HEADER + FLAGS_AT + 4 * place], after[HEADER + FLAGS_AT + 4 * place]), (1, 0))
                self.assertEqual(regressions(before, out), [])

    @_goldens.needs(SONG)
    def test_the_other_bits_beside_the_loaded_one_stay(self):
        before = data(SONG)
        at = owner(before, "Audio 1")
        channel = channel_record(before, at)
        for word, loaded in itertools.product((0x04, 0xFF), (False, True)):
            with self.subTest(word=word, loaded=loaded):
                given = before.replace(channel, channel[:HEADER + 80] + bytes([word]) + channel[HEADER + 81:])
                after = channel_record(clear_reference(given, at, loaded=loaded), at)
                self.assertEqual(after[HEADER + 80], word if loaded else word - 4)

    def test_a_channel_that_carries_none_is_an_error(self):
        project = proj(chan(0, "Audio 1"), rec(b"UCuA", 0, 13, bytes(16) + b"Kick In.cst".ljust(176, b"\0"), 5),
                       chan(1, "Audio 2"))
        with self.assertRaisesRegex(ValueError, "channel 1 carries no strip reference"):
            clear_reference(project, 1)


@_goldens.needs(TEMPLATE, SONG)
class ChainNotReplacedTest(unittest.TestCase):
    def setUp(self):
        self.template, self.song = data(TEMPLATE), data(SONG)
        self.at = owner(self.song, "Audio 1")

    def ops(self, template: bytes, skip: tuple[str, ...] = ()) -> tuple:
        """The song's Audio 1: the op on its chain and the op on its reference."""
        ops = plan(template, self.song, template_count=count(TEMPLATE), session_count=count(SONG), skip=skip)
        return tuple(op for op in ops if op.kind in ("chains", "refs") and op.target == "CLAUDE Verify (Audio 1)")

    def test_a_chain_of_another_class_is_refused_and_the_reference_stays(self):
        slots = {r.raw for r in channel_slots(self.template, owner(self.template, "Audio 1"))}
        older = self.template
        for raw in slots:
            older = older.replace(raw, raw[:4] + struct.pack("<H", 4) + raw[6:])
        chain, reference = self.ops(older)
        self.assertEqual((chain.status, reference.status, reference.note), ("refused", "refused", STAYS))
        self.assertEqual(self.ops(older, skip=("chains",))[0].status, "refused")     # not to be made, asked for or not

    def test_a_chain_that_fails_in_the_run_keeps_the_reference(self):
        chain, reference = self.ops(self.template)
        self.assertEqual((chain.status, reference.status), ("planned", "planned"))
        chain.args["src_owner"] = owner(self.template, "Input 1")                    # no chain to take
        out, _added = apply(self.template, self.song, [chain, reference], session_count=count(SONG))
        self.assertEqual((chain.status, reference.status, reference.note), ("failed", "refused", STAYS))
        self.assertEqual(channel_references(out), channel_references(self.song))
        chain, reference = self.ops(self.template)
        out, _added = apply(self.template, self.song, [chain, reference], session_count=count(SONG))
        self.assertEqual((chain.status, reference.status, channel_references(out)), ("done", "done", {}))

    def test_the_loaded_bit_is_the_templates(self):
        there = owner(self.template, "Audio 1")
        for loaded in (False, True):
            with self.subTest(loaded=loaded):
                template = with_setting_loaded(self.template, there, loaded)
                out, _added = apply(template, self.song, list(self.ops(template)), session_count=count(SONG))
                self.assertEqual((channel_references(out), setting_loaded(out, self.at)), ({}, loaded))


if __name__ == "__main__":
    unittest.main()
