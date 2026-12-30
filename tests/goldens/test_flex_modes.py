"""The channel object's flex fields after each mode of a track's flex menu was chosen on Logic 13.0.1, one a save (2026-12-28): three
bytes 242 past the padded name, and Percussive (offered with Monophonic) in the kind byte. Skips without the public corpus."""

import unittest

import _goldens
from _cli import data, source

from logicxkit.logic.services.arrange.environment import ENV_TAG, KIND_AT, name_end
from logicxkit.logic.services.regions.flexmode import FLEX_MODE_AFTER_NAME, flex_mode, set_flex_mode
from logicxkit.logic.services.stream.stream import HEADER, project_records

BYTES = {"Slicing": (2, 3, 2), "Rhythmic": (4, 3, 4), "Polyphonic": (6, 1, 6), "Speed": (9, 0, 9), "Tempophone": (8, 2, 8),
         "Monophonic": (5, 0, 5), "Flex Pitch": (10, 3, 10)}
STEPS = ("13-slicing", "14-rhythmic", "15-polyphonic", "16-speed", "17-tempophone", "18-monophonic", "19-percussive", "20-percussive-off", "21-pitch")
KEYS = tuple(f"flex-c{step}-13-0-1-logic" for step in STEPS)
START = "takes-a01-base-13-0-1-logic"
PERCUSSIVE_OFF, SLICING_AFTER = "flex-c20-percussive-off-13-0-1-logic", "flex-c29-slicing-after-monophonic-13-0-1-logic"
NOT_PERCUSSIVE = 0x20


def flexed(key: str) -> list[bytes]:
    """The channel objects whose three bytes are not the start's."""
    was = {mode_bytes(r.raw) for r in objects(START)}
    return [r.raw for r in objects(key) if mode_bytes(r.raw) not in was]


def objects(key: str):
    return [r for r in project_records(data(source(key))) if r.tag == ENV_TAG and len(r.raw) > HEADER + name_end(r.raw[HEADER:]) + FLEX_MODE_AFTER_NAME + 3]


def mode_bytes(raw: bytes) -> tuple[int, ...]:
    at = HEADER + name_end(raw[HEADER:]) + FLEX_MODE_AFTER_NAME
    return tuple(raw[at:at + 3])


@_goldens.needs(START, *KEYS)
class FlexModesTest(unittest.TestCase):
    def test_each_mode_has_its_three_bytes_on_the_one_track(self):
        for key in KEYS:
            with self.subTest(key):
                self.assertEqual([mode_bytes(raw) for raw in flexed(key)], [BYTES[_goldens.fact(key, "asked")["flex"]]])

    def test_every_mode_was_chosen(self):
        self.assertEqual({_goldens.fact(key, "asked")["flex"] for key in KEYS}, set(BYTES))

    def test_the_reader_names_each_and_guesses_none(self):
        for key in KEYS:
            self.assertEqual([flex_mode(raw) for raw in flexed(key)], [_goldens.fact(key, "asked")["flex"]], key)
        self.assertEqual({flex_mode(r.raw) for r in objects(START)}, {None})

    def test_the_writer_takes_the_two_it_was_measured_for(self):
        raw = flexed(KEYS[0])[0]
        for mode in BYTES:
            with self.subTest(mode):
                if mode in ("Slicing", "Monophonic"):
                    self.assertEqual(flex_mode(set_flex_mode(raw, mode)), mode)
                else:
                    self.assertRaises(ValueError, set_flex_mode, raw, mode)

    def test_percussive_clears_a_bit_of_the_kind_byte(self):
        for key in KEYS:
            if (on := _goldens.fact(key, "asked").get("percussive")) is not None:
                self.assertEqual([not raw[HEADER + KIND_AT] & NOT_PERCUSSIVE for raw in flexed(key)], [on], key)

    @_goldens.needs(SLICING_AFTER)
    def test_the_bit_stays_as_it_was_when_another_mode_is_chosen(self):
        """Slicing chosen on the track left in Monophonic with Percussive unticked, and Slicing chosen first (2026-12-29)."""
        kinds = {key: [raw[HEADER + KIND_AT] & NOT_PERCUSSIVE for raw in flexed(key)] for key in (KEYS[0], PERCUSSIVE_OFF, SLICING_AFTER)}
        self.assertEqual([mode_bytes(raw) for raw in flexed(SLICING_AFTER)], [BYTES["Slicing"]])
        self.assertEqual(kinds[SLICING_AFTER], kinds[PERCUSSIVE_OFF])
        self.assertEqual(kinds[SLICING_AFTER], [NOT_PERCUSSIVE])


if __name__ == "__main__":
    unittest.main()
