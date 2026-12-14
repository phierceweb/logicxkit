"""Where a chain turns stereo on an audio channel fed mono: the width one of Logic's effects takes at a slot
(`chain_width.width_at`), what the validity check lets be ahead of the turn, and the channel record following an
add or a removal (`channel_width.follow_chain`). Synthetic records; Logic's saves are held in
`tests/goldens/test_chain_turn.py`."""

import unittest

from _fixtures import chunk
from _records import chan, proj, rec
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.chain_width import width_at
from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG
from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO, slot_format
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.stream import HEADER, NO_KEY, project_records
from logicxkit.logic.services.stream.validate import validate_project
from test_add_plugin_growth import archive
from test_transplant_ids import _tail, _widths, au, native, ref

OWNER, FIRST = 3, 4
FUZZ_WAH = 155                                    # a mono and a stereo build
ROTOR_CABINET = 230                               # no mono build: Mono → Stereo on a mono chain
DIRECTION_MIXER = 182                             # measured stereo only


def of_type(type_id: int, key: int, n: int) -> bytes:
    """One of Logic's plug-ins of ``type_id``, its record stereo."""
    p = bytearray(400)
    p[6] = key - FIRST
    body = chunk(type_id, [0.0] * 8)
    p[200:200 + len(body)] = body
    _widths(p, STEREO)
    return rec(b"UCuA", OWNER, key, bytes(p) + _tail(n), 5)


def kept_stereo(key: int, n: int = 90) -> bytes:
    """A stereo Fuzz-Wah: after a mono chain, a record Logic keeps and reads the channel stereo for."""
    return of_type(FUZZ_WAH, key, n)


fuzz_wah = kept_stereo                            # as a donor: the plug-in's stereo record


def rotor(key: int, n: int = 94) -> bytes:
    return of_type(ROTOR_CABINET, key, n)


def counts(raw: bytes) -> tuple[int, int, int]:
    return raw[HEADER + 84], raw[HEADER + 118], raw[HEADER + 119]


def stereo_only(key: int) -> bytes:
    return of_type(DIRECTION_MIXER, key, 93)


def mono_to_stereo(key: int, n: int = 91) -> bytes:
    """One of Logic's Mono → Stereo builds: counts 2, 1, 2."""
    raw = bytearray(native(OWNER, key, n))
    raw[HEADER + 84], raw[HEADER + 118], raw[HEADER + 119] = 2, 1, 2
    return bytes(raw)


def mono(key: int) -> bytes:
    return native(OWNER, key, key)


def stereo(key: int) -> bytes:
    return native(OWNER, key, key, fmt=STEREO)


def third(key: int, fmt: int = MONO) -> bytes:
    return au(OWNER, key, key, fmt=fmt)


def project(width: int, *slots: bytes, label: str = "Audio 3", stereo_input: bool = False) -> bytes:
    """One channel reading ``width``, fed mono unless ``stereo_input``, its reference at key 12."""
    channel = bytearray(chan(OWNER, label, stereo_input=stereo_input))
    channel[HEADER + 123] = width
    channel[HEADER + 78] = 215 if width == STEREO else 211
    return proj(bytes(channel), *slots, ref(OWNER, 12), archive(OWNER, 14, 1), archive(OWNER, 15, 2))


def channel_io(data: bytes) -> tuple[int, int, int]:
    """The channel record's `+78`, `+86` and `+123`."""
    raw = max((r.raw for r in project_records(data) if r.tag == CHANNEL_TAG and r.key == NO_KEY), key=len)
    return raw[HEADER + 78], raw[HEADER + 86], raw[HEADER + 123]


def widths(data: bytes) -> list[int | None]:
    return [slot_format(r.raw) for r in channel_slots(data, OWNER)]


class WidthAtTest(unittest.TestCase):
    def at(self, data: bytes, *keys: int) -> list[int | None]:
        return [width_at(data, OWNER, k) for k in keys]

    def test_ahead_of_the_turn_it_is_mono_and_past_it_the_channels(self):
        data = project(STEREO, mono(4), mono(5), kept_stereo(6))
        self.assertEqual(self.at(data, 4, 5, 6, 7), [MONO, MONO, MONO, STEREO])

    def test_a_mono_to_stereo_build_turns_the_chain_as_a_kept_stereo_record_does(self):
        data = project(STEREO, mono(4), mono_to_stereo(5))
        self.assertEqual(self.at(data, 4, 5, 6), [MONO, MONO, STEREO])

    def test_a_channel_fed_stereo_keeps_its_width(self):
        data = project(STEREO, stereo(4), kept_stereo(5), stereo_input=True)
        self.assertEqual(self.at(data, 4, 5, 6), [STEREO] * 3)

    def test_a_channel_that_is_not_an_audio_channel_keeps_its_width(self):
        for label in ("Inst 3", "Aux 3"):
            with self.subTest(label):
                data = project(STEREO, mono(4), kept_stereo(5), label=label)
                self.assertEqual(self.at(data, 4, 5), [STEREO] * 2)

    def test_with_none_of_logics_plug_ins_to_turn_it_the_channels_width_stands(self):
        self.assertEqual(self.at(project(STEREO, third(4), third(5, STEREO)), 4, 5, 6), [STEREO] * 3)
        self.assertEqual(self.at(project(MONO, mono(4)), 4, 5), [MONO] * 2)

    def test_past_a_third_party_plug_in_it_is_mono_where_a_mono_effect_shows_the_chain_is(self):
        """A third-party record's counts are not read, so past one the chain is mono only where one of Logic's
        mono effects, after that plug-in and ahead of the turn, says so."""
        shown = project(STEREO, third(4), mono(5), kept_stereo(6))
        self.assertEqual(self.at(shown, 4, 5, 6), [MONO, MONO, MONO])
        unknown = project(STEREO, mono(4), third(5, STEREO), kept_stereo(6))
        self.assertEqual(self.at(unknown, 4, 5, 6), [MONO, MONO, STEREO])

    def test_a_stereo_effect_ahead_of_the_turn_leaves_the_channels_width(self):
        data = project(STEREO, third(4), stereo(5), kept_stereo(6))
        self.assertEqual(self.at(data, 4, 5, 6), [STEREO] * 3)


class AddTest(unittest.TestCase):
    def test_one_of_logics_effects_put_ahead_of_the_turn_is_mono(self):
        data = project(STEREO, mono(4), kept_stereo(5))
        for at in (1, 2):
            with self.subTest(slot=at):
                out, _ = add_plugin(data, OWNER, stereo(9), at=at)
                self.assertEqual(widths(out), [MONO, MONO, STEREO])
                self.assertEqual(channel_io(out), (215, 0, STEREO))
                self.assertEqual(validate_project(out), [])

    def test_put_after_the_turn_it_is_stereo(self):
        out, _ = add_plugin(project(STEREO, mono(4), kept_stereo(5)), OWNER, mono(9))
        self.assertEqual(widths(out), [MONO, STEREO, STEREO])

    def test_the_first_mono_to_stereo_plug_in_after_a_mono_chain_turns_the_channel_stereo(self):
        data = project(MONO, mono(4), mono(5))
        out, report = add_plugin(data, OWNER, rotor(9))
        self.assertEqual(channel_io(out), (215, 0, STEREO))
        self.assertEqual([r.raw for r in channel_slots(out, OWNER)][:2], [mono(4), mono(5)])
        self.assertEqual(counts(channel_slots(out, OWNER)[2].raw), (2, 1, 2))
        self.assertEqual(report["channel_width"], STEREO)
        self.assertEqual(validate_project(out), [])

    def test_on_an_empty_channel_too(self):
        out, report = add_plugin(project(MONO), OWNER, rotor(9))
        self.assertEqual((channel_io(out), report["channel_width"]), ((215, 0, STEREO), STEREO))
        self.assertEqual(counts(channel_slots(out, OWNER)[0].raw), (2, 1, 2))

    def test_past_the_turn_it_goes_in_stereo(self):
        out, report = add_plugin(project(STEREO, mono(4), mono_to_stereo(5)), OWNER, rotor(9))
        self.assertEqual(counts(channel_slots(out, OWNER)[2].raw), (2, 2, 2))
        self.assertIsNone(report["channel_width"])

    def test_a_fuzz_wah_goes_onto_a_mono_chain_mono_wherever_it_is_put(self):
        data = project(MONO, mono(4), mono(5))
        for at in (1, 2, 3, None):
            with self.subTest(slot=at):
                out, report = add_plugin(data, OWNER, fuzz_wah(9), at=at)
                self.assertEqual(widths(out), [MONO] * 3)
                self.assertEqual((channel_io(out), report["channel_width"]), ((211, 0, MONO), None))
                self.assertEqual(validate_project(out), [])

    def test_and_onto_an_empty_mono_channel(self):
        out, report = add_plugin(project(MONO), OWNER, fuzz_wah(9))
        self.assertEqual((widths(out), channel_io(out), report["channel_width"]), ([MONO], (211, 0, MONO), None))

    def test_an_add_that_turns_nothing_reports_no_width(self):
        _out, report = add_plugin(project(MONO, mono(4)), OWNER, mono(9))
        self.assertIsNone(report["channel_width"])

    def test_a_channel_fed_mono_that_already_reads_stereo_reports_no_width(self):
        data = project(STEREO, third(4), third(5, STEREO))
        out, report = add_plugin(data, OWNER, rotor(9))
        self.assertEqual((channel_io(out), report["channel_width"]), (channel_io(data), None))

    def test_one_put_ahead_of_a_mono_effect_is_refused(self):
        for data in (project(MONO, mono(4), mono(5)), project(STEREO, mono(4), mono(5), kept_stereo(6)),
                     project(MONO, mono(4), mono(6))):
            for at in (1, 2):
                with self.subTest(slot=at), self.assertRaisesRegex(ValueError, "mono effect.* after it"):
                    add_plugin(data, OWNER, rotor(9), at=at)

    def test_a_second_put_ahead_of_the_first_is_refused(self):
        turned, _ = add_plugin(project(MONO, mono(4)), OWNER, rotor(9))
        with self.assertRaisesRegex(ValueError, "slot 2 would be ahead of the one now in slot 2, which takes one"):
            add_plugin(turned, OWNER, rotor(8), at=2)
        out, _ = add_plugin(turned, OWNER, rotor(8))
        self.assertEqual([counts(r.raw) for r in channel_slots(out, OWNER)], [(1, 1, 1), (2, 1, 2), (2, 2, 2)])

    def test_one_put_ahead_of_a_kept_stereo_record_goes_in(self):
        out, _ = add_plugin(project(STEREO, mono(4), kept_stereo(5)), OWNER, rotor(9), at=2)
        self.assertEqual([counts(r.raw) for r in channel_slots(out, OWNER)], [(1, 1, 1), (2, 1, 2), (2, 2, 2)])
        self.assertEqual(validate_project(out), [])

    def test_on_a_channel_not_fed_mono_one_put_ahead_of_a_mono_effect_goes_in(self):
        for data in (project(MONO, mono(4), mono(5), label="Aux 3"),
                     project(STEREO, mono(4), mono(5), stereo_input=True)):
            with self.subTest(channel_io(data)):
                out, _ = add_plugin(data, OWNER, rotor(9), at=1)
                self.assertEqual(len(channel_slots(out, OWNER)), 3)

    def test_a_plug_in_measured_stereo_only_is_refused_there_and_told_why(self):
        data = project(STEREO, mono(4), kept_stereo(5))
        with self.assertRaisesRegex(ValueError, "slot 1 is ahead of the channel's Mono → Stereo plug-in, where the "
                                                "chain is mono: plug-in type 182 has no measured width"):
            add_plugin(data, OWNER, stereo_only(9), at=1)
        out, _ = add_plugin(data, OWNER, stereo_only(9))
        self.assertEqual(widths(out), [MONO, STEREO, STEREO])

    def test_a_third_party_plug_in_goes_by_the_channels_width_wherever_it_is_put(self):
        data = project(STEREO, mono(4), kept_stereo(5))
        out, _ = add_plugin(data, OWNER, au(OWNER, 9, 9, fmt=STEREO), at=1)
        self.assertEqual(widths(out), [STEREO, MONO, STEREO])
        with self.assertRaisesRegex(ValueError, "third-party"):
            add_plugin(data, OWNER, au(OWNER, 9, 9, fmt=MONO), at=1)

    def test_a_channel_not_fed_mono_is_left_as_it_was(self):
        data = project(STEREO, stereo(4), stereo_input=True)
        out, report = add_plugin(data, OWNER, rotor(9))
        self.assertEqual((channel_io(out), report["channel_width"]), (channel_io(data), None))


class RemoveTest(unittest.TestCase):
    def test_taking_the_one_mono_to_stereo_plug_in_out_turns_the_channel_mono(self):
        data = project(STEREO, mono(4), mono(5), kept_stereo(6))
        out, report = remove_plugin(data, OWNER, 3)
        self.assertEqual((channel_io(out), widths(out)), ((211, 0, MONO), [MONO, MONO]))
        self.assertEqual(report["channel_width"], MONO)
        self.assertEqual(validate_project(out), [])

    def test_taking_a_mono_to_stereo_build_out_does_too(self):
        out, report = remove_plugin(project(STEREO, mono(4), mono_to_stereo(5)), OWNER, 2)
        self.assertEqual((channel_io(out), widths(out), report["channel_width"]), ((211, 0, MONO), [MONO], MONO))

    def test_the_last_plug_in_of_the_channel_too(self):
        out, _ = remove_plugin(project(STEREO, kept_stereo(4)), OWNER, 1)
        self.assertEqual(channel_io(out), (211, 0, MONO))

    def test_with_another_one_left_the_channel_stays_stereo(self):
        data = project(STEREO, mono(4), kept_stereo(5), kept_stereo(6, 92))
        out, report = remove_plugin(data, OWNER, 2)
        self.assertEqual((channel_io(out), report["channel_width"]), ((215, 0, STEREO), None))

    def test_with_a_third_party_plug_in_or_a_stereo_effect_left_the_channel_stays_as_it_was(self):
        for left in (third(4), third(4, STEREO), stereo(4)):
            with self.subTest(width=slot_format(left)):
                data = project(STEREO, left, kept_stereo(5))
                out, report = remove_plugin(data, OWNER, 2)
                self.assertEqual((channel_io(out), report["channel_width"]), ((215, 0, STEREO), None))

    def test_a_channel_fed_stereo_stays_as_it_was(self):
        data = project(STEREO, stereo(4), kept_stereo(5), stereo_input=True)
        out, _ = remove_plugin(data, OWNER, 2)
        self.assertEqual(channel_io(out), channel_io(data))


class ValidityTest(unittest.TestCase):
    def test_a_mono_effect_ahead_of_a_mono_to_stereo_build_is_no_fault(self):
        self.assertEqual(validate_project(project(STEREO, third(4), mono(5), mono_to_stereo(6))), [])

    def test_one_after_it_still_is(self):
        problems = validate_project(project(STEREO, mono_to_stereo(4), mono(5)))
        self.assertEqual(problems, ["channel 3 key 5: plugin width 1 on a stereo channel"])

    def test_one_on_a_channel_fed_stereo_or_not_an_audio_channel_still_is(self):
        for kind in ({"stereo_input": True}, {"label": "Aux 3"}):
            with self.subTest(**kind):
                problems = validate_project(project(STEREO, mono(4), mono_to_stereo(5), **kind))
                self.assertEqual(problems, ["channel 3 key 4: plugin width 1 on a stereo channel"])

    def test_a_mono_fuzz_wah_on_a_stereo_channel_is(self):
        mono_fuzz_wah = channel_slots(add_plugin(project(MONO), OWNER, fuzz_wah(4))[0], OWNER)[0].raw
        problems = validate_project(project(STEREO, stereo(5), mono_fuzz_wah, stereo_input=True))
        self.assertEqual(problems, ["channel 3 key 4: plugin width 1 on a stereo channel"])

    def test_a_stereo_effect_on_a_mono_channel_still_is(self):
        problems = validate_project(project(MONO, stereo(4), mono_to_stereo(5)))
        self.assertEqual(problems, ["channel 3 key 4: plugin width 2 on a mono channel"])


if __name__ == "__main__":
    unittest.main()
