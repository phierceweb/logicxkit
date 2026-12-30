"""A save Logic made with an audio interface connected, held against the one it was made from without (Logic 12.3.1, 2026-09-17,
`tempo-point-140-logic` and `tempo-bit-cleared-resave-logic`): the channel objects the interface adds are set aside by name,
number and disuse, and a change to one of them, or to anything else, still shows."""

import unittest

import _goldens
from _interface import DEVICE_WORDS, beside, device_words, is_mixer_record, mixer_names, named, set_aside, whole

from logicxkit.logic.services.arrange.environment import ENV_TAG, name_end, object_id_of
from logicxkit.logic.services.stream.recbuild import with_owner
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logicx import project_data

START, SAVE = "tempo-point-140-logic", "tempo-bit-cleared-resave-logic"
OTHERS = ("tracks-stereo-pair-logic", "midi-nested-import-logic")          # made on the same interface, their starts not on hand
BUILT_IN, INTERFACE = (2, 2, 1, 1), (20, 20, 10, 10)
CHURN = {b"qeSM", b"gnoS"}
STAMPS = {14, 15, 173, 258}                              # offsets in the whole record that move on every save


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def patched(raw: bytes, at: int, by: int) -> bytes:
    out = bytearray(raw)
    out[HEADER + at] ^= by
    return bytes(out)


def differing(a, b) -> list[tuple[bytes, int]]:
    return [(x.tag, x.owner) for x, y in zip(a, b, strict=True) if x.tag not in CHURN
            and (len(x.raw) != len(y.raw) or {i for i in range(len(x.raw)) if x.raw[i] != y.raw[i]} - STAMPS)]


@_goldens.needs(START, SAVE, *OTHERS)
class InterfaceObjectsTest(unittest.TestCase):
    def setUp(self):
        self.start, self.save = data(START), data(SAVE)
        self.records = project_records(self.save)
        self.five = next(o for o, n in named(self.records).items() if n == "Input 5")

    def planted(self, change) -> bytes:
        return reassemble(self.save, [raw for r in self.records for raw in change(r)])

    def on_five(self, change):
        return self.planted(lambda r: change(r.raw) if is_mixer_record(r) and r.owner == self.five else [r.raw])

    def left_in(self, save: bytes) -> list[str]:
        aside = set_aside(save, self.start)
        with self.assertRaises(AssertionError):
            beside(save, self.start)
        return aside.kept

    def test_the_interface_adds_every_input_and_output_past_two_and_their_pairs(self):
        wanted = [f"{kind} {n}" for kind in ("Input", "Output") for n in range(3, 21)]
        wanted += [f"{kind} {n}-{n + 1}" for kind in ("Input", "Output") for n in range(3, 20, 2)]
        for key in (SAVE, *OTHERS):
            aside = set_aside(data(key), self.start)
            with self.subTest(key):
                self.assertEqual((sorted(aside.names), aside.kept), (sorted(wanted), []))
        self.assertEqual((device_words(project_records(self.start)), device_words(self.records)), (BUILT_IN, INTERFACE))
        self.assertEqual(len(DEVICE_WORDS), 4)

    def test_with_them_aside_every_channel_is_back_at_the_starts_number(self):
        self.assertNotEqual(mixer_names(self.records), mixer_names(project_records(self.start)))
        self.assertEqual(mixer_names(beside(self.save, self.start)), mixer_names(project_records(self.start)))

    def test_what_still_differs_is_the_midi_port_and_logics_own_rewrites(self):
        found = differing(project_records(self.start), beside(self.save, self.start))
        self.assertEqual(len(found), 8)
        self.assertEqual([tag for tag, _o in found].count(b"MroC"), 2)

    def test_a_save_made_without_one_loses_nothing(self):
        aside = set_aside(self.start, self.start)
        self.assertEqual((aside.names, [r.raw for r in aside.records]), ([], [r.raw for r in project_records(self.start)]))
        self.assertEqual(set_aside(self.save, self.save).names, [])

    def test_one_that_is_used_changed_or_named_elsewhere_stays_in(self):
        slot = next(r for r in self.records if r.tag == b"UCuA")
        env = next(r for r in self.records if r.tag == ENV_TAG and object_id_of(r) is not None and r.raw[HEADER + name_end(r.raw[HEADER:])])
        at = HEADER + name_end(env.raw[HEADER:])
        bound = env.raw[:at] + (self.five + 1).to_bytes(2, "little") + env.raw[at + 2:]
        for why, save in {"in use": self.on_five(lambda raw: [patched(raw, 24, 1)]),
                          "not like the others of its kind": self.on_five(lambda raw: [patched(raw, 78, 1)]),
                          "holds a plug-in or a send": self.on_five(lambda raw: [raw, with_owner(slot.raw, self.five)]),
                          "a track is bound to it": self.planted(lambda r: [bound if r is env else r.raw])}.items():
            with self.subTest(why):
                self.assertEqual(self.left_in(save), [f"Input 5: {why}"])

    def test_one_missing_from_the_set_fails_the_comparison(self):
        save = self.on_five(lambda raw: [])
        self.assertFalse(whole(set_aside(save, self.start).names))
        self.assertEqual(self.left_in(save), [])

    def test_a_change_to_another_channel_still_shows(self):
        bus = next(o for o, n in mixer_names(self.records) if n == "Bus 7")
        save = self.planted(lambda r: [patched(r.raw, 78, 1) if is_mixer_record(r) and r.owner == bus else r.raw])
        self.assertEqual(len(differing(project_records(self.start), beside(save, self.start))), 9)


if __name__ == "__main__":
    unittest.main()
