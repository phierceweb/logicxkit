"""The sentences `docs/commands.md` and the CHANGELOG state for a mono audio channel and its Mono → Stereo plug-in,
held word for word beside the rule they state and run over generated chains (`_chain_width_cases`); the same rules
on Logic's own saves are in `test_documented_chain_width_saves.py`."""

import re
import unittest
from pathlib import Path

import _goldens
from _chain_width_cases import (CHAINS, DONORS, GENERATED, MONO_BUILD, MONO_TO_STEREO, STEREO_ONLY, THE_THREE, Library,
                                build, cases, held, kept, reads, type_of, without)
from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO, slot_format
from logicxkit.logic.services.stream.validate import validate_project

ROOT = Path(__file__).resolve().parents[2]
ADDED = ("docs/commands.md",
         "On a mono audio channel that holds only mono effects of Logic's own, a Rotor Cabinet or EVOC 20 Filterbank "
         "(Logic inserts these Mono → Stereo) that `add-plugin` puts after them leaves it reading stereo; ahead of one "
         "of them it is refused.")
TAKEN = ("docs/commands.md",
         "While that plug-in is the last on the channel and every plug-in ahead of it is a mono effect of Logic's own, "
         "`remove-plugin` taking it out, or `replace-plugin` putting an effect of Logic's own with a mono build in its "
         "place, leaves the channel reading mono again; the other of the two in its place leaves it reading stereo.")
CHANGED = ("CHANGELOG.md",
           "`add-plugin` leaves a mono audio channel that holds only mono effects of Logic's own reading stereo once "
           "it puts a Rotor Cabinet or EVOC 20 Filterbank after them, as Logic's slot menu does, and refuses one "
           "ahead of such an effect; an effect of Logic's own with a mono build that it then adds ahead of that "
           "plug-in goes in mono.")
BUILDS = ("CHANGELOG.md",
          "A Fuzz-Wah or Spectral Gate that `add-plugin` or `replace-plugin` puts on a mono audio channel holding only "
          "mono effects of Logic's own goes in mono, as Logic's slot menu inserts it, and the channel reads mono still.")
FIXED = ("CHANGELOG.md",
         "`remove-plugin` and `replace-plugin` take out the Fuzz-Wah, Spectral Gate, Rotor Cabinet or EVOC 20 "
         "Filterbank that is last on a mono audio channel reading stereo with only Logic's mono effects ahead of it, or "
         "put an effect of Logic's own with a mono build in its place, and the channel reads mono again.")
ANOTHER = ("CHANGELOG.md",
           "`replace-plugin` replaces a mono channel's one Fuzz-Wah, Spectral Gate or Rotor Cabinet with another of "
           "the three.")
SENTENCES = (ADDED, TAKEN, CHANGED, BUILDS, FIXED, ANOTHER)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


@_goldens.needs(DONORS, *GENERATED)
class OnGeneratedChainsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = Library()
        cls.cases = cases(cls.library)
        cls.kept = kept(cls.library)

    def test_the_inputs_are_the_chains_the_sentences_speak_of(self):
        for c in self.cases:
            with self.subTest(c.name):
                self.assertEqual(reads(c.mono, c.owner), (MONO, False, 0))
                self.assertLessEqual({slot_format(raw) for raw in held(c.mono, c.owner).values()}, {MONO})
        self.assertEqual(len(self.cases), len(GENERATED) * len(CHAINS) * len(MONO_TO_STEREO))
        for c in self.kept:
            with self.subTest(c.name):
                self.assertEqual(reads(c.turned, c.owner), (STEREO, True, 0))
                self.assertEqual(build(held(c.turned, c.owner)[c.at]), (2, (2, 2, 2)))
                self.assertEqual(without(held(c.turned, c.owner), c.at), held(c.mono, c.owner))
                self.assertEqual(validate_project(c.turned), [])
        self.assertEqual(len(self.kept), len(GENERATED) * len(CHAINS) * len(THE_THREE))

    def test_added_after_the_mono_effects_it_leaves_the_channel_reading_stereo(self):
        for c in self.cases:
            with self.subTest(c.name):
                self.assertEqual(reads(c.turned, c.owner), (STEREO, True, 0))
                self.assertEqual(build(held(c.turned, c.owner)[c.at]), (1, (2, 1, 2)))
                self.assertEqual(without(held(c.turned, c.owner), c.at), held(c.mono, c.owner))
                self.assertEqual(validate_project(c.turned), [])

    def test_ahead_of_one_of_those_effects_it_is_refused(self):
        ran = 0
        for c in self.cases:
            for data in (c.mono, c.turned):
                for at in range(1, max(held(c.mono, c.owner), default=0) + 1):
                    with self.subTest(c.name, slot=at), self.assertRaisesRegex(ValueError, "mono effect"):
                        self.library.add(data, c.owner, c.plugin, at)
                    ran += 1
        self.assertGreater(ran, 60)

    def test_a_second_one_ahead_of_the_first_is_refused(self):
        ran = 0
        for c in self.cases:
            for name in MONO_TO_STEREO:
                with self.subTest(c.name, plugin=name, how="added in its slot"), \
                        self.assertRaisesRegex(ValueError, "ahead of the one now in slot"):
                    self.library.add(c.turned, c.owner, name, c.at)
                for at in held(c.mono, c.owner):
                    with self.subTest(c.name, plugin=name, slot=at, how="in place of a mono effect"), \
                            self.assertRaisesRegex(ValueError, "mono effect|ahead of the one now in slot"):
                        self.library.replace(c.turned, c.owner, at, name)
                    ran += 1
                with self.subTest(c.name, plugin=name, how="after it"):
                    out = self.library.add(c.turned, c.owner, name)
                    self.assertEqual(build(held(out, c.owner)[c.at + 1]), (2, (2, 2, 2)))
                    self.assertEqual(build(held(out, c.owner)[c.at]), (1, (2, 1, 2)))
                    self.assertEqual(validate_project(out), [])
        self.assertGreater(ran, 60)

    def test_an_effect_of_logics_own_goes_in_mono_ahead_of_it(self):
        for c in self.cases:
            for at in range(1, c.at + 1):
                for name in ("Limiter",) + MONO_BUILD:
                    with self.subTest(c.name, slot=at, how="added", plugin=name):
                        out = self.library.add(c.turned, c.owner, name, at)
                        self.assertEqual(slot_format(held(out, c.owner)[at]), MONO)
                        self.assertEqual(reads(out, c.owner), (STEREO, True, 0))
                        self.assertEqual(validate_project(out), [])
            for at in held(c.mono, c.owner):
                with self.subTest(c.name, slot=at, how="in place of another"):
                    out = self.library.replace(c.turned, c.owner, at, "Limiter")
                    self.assertEqual(slot_format(held(out, c.owner)[at]), MONO)
                    self.assertEqual(without(held(out, c.owner), at), without(held(c.turned, c.owner), at))
                    self.assertEqual(reads(out, c.owner), (STEREO, True, 0))

    def test_and_stereo_after_it(self):
        for c in self.cases:
            with self.subTest(c.name):
                out = self.library.add(c.turned, c.owner, "Limiter")
                self.assertEqual(slot_format(held(out, c.owner)[c.at + 1]), STEREO)
                self.assertEqual(validate_project(out), [])

    def test_one_measured_in_stereo_only_is_refused_ahead_of_it(self):
        for c in self.cases:
            with self.subTest(c.name), self.assertRaisesRegex(ValueError, "where the chain is mono"):
                self.library.add(c.turned, c.owner, STEREO_ONLY, c.at)
            with self.subTest(c.name, how="after it"):
                out = self.library.add(c.turned, c.owner, STEREO_ONLY)
                self.assertEqual(slot_format(held(out, c.owner)[c.at + 1]), STEREO)

    def test_with_that_plug_in_taken_out_the_channel_reads_mono_again(self):
        for c in self.cases + self.kept:
            with self.subTest(c.name):
                out, _ = remove_plugin(c.turned, c.owner, c.at)
                self.assertEqual(reads(out, c.owner), (MONO, False, 0))
                self.assertEqual(held(out, c.owner), held(c.mono, c.owner))
                self.assertEqual(validate_project(out), [])

    def test_with_an_effect_with_a_mono_build_in_its_place_too(self):
        for c in self.cases + self.kept:
            with self.subTest(c.name):
                out = self.library.replace(c.turned, c.owner, c.at, "Limiter")
                self.assertEqual(reads(out, c.owner), (MONO, False, 0))
                self.assertEqual(slot_format(held(out, c.owner)[c.at]), MONO)
                self.assertEqual(without(held(out, c.owner), c.at), held(c.mono, c.owner))
                self.assertEqual(validate_project(out), [])

    def test_under_the_other_of_the_two_it_reads_stereo_still(self):
        for c in self.cases:
            other = next(name for name in MONO_TO_STEREO if name != c.plugin)
            with self.subTest(c.name, plugin=other):
                out = self.library.replace(c.turned, c.owner, c.at, other)
                self.assertEqual(reads(out, c.owner), (STEREO, True, 0))
                self.assertEqual(build(held(out, c.owner)[c.at]), (1, (2, 1, 2)))
                self.assertEqual(type_of(held(out, c.owner)[c.at]), self.library.pick(c.turned, c.owner, other).type_id)
                self.assertEqual(without(held(out, c.owner), c.at), held(c.mono, c.owner))
                self.assertEqual(validate_project(out), [])

    def test_a_fuzz_wah_or_spectral_gate_added_takes_its_mono_build(self):
        ran = 0
        for c in self.cases:
            if c.plugin != MONO_TO_STEREO[0]:
                continue                                 # one pass over each mono chain
            for name in MONO_BUILD:
                for at in range(1, max(held(c.mono, c.owner), default=0) + 3):
                    with self.subTest(c.name, plugin=name, slot=at):
                        out = self.library.add(c.mono, c.owner, name, at)
                        self.assertEqual(build(held(out, c.owner)[at]), (1, (1, 1, 1)))
                        self.assertEqual(reads(out, c.owner), (MONO, False, 0))
                        self.assertEqual(validate_project(out), [])
                    ran += 1
        self.assertGreater(ran, 60)

    def test_and_put_in_place_of_another_plug_in(self):
        ran = 0
        for c in self.cases:
            for name in MONO_BUILD:
                for at in held(c.mono, c.owner):
                    with self.subTest(c.name, plugin=name, slot=at):
                        out = self.library.replace(c.mono, c.owner, at, name)
                        self.assertEqual(build(held(out, c.owner)[at]), (1, (1, 1, 1)))
                        self.assertEqual(reads(out, c.owner), (MONO, False, 0))
                        self.assertEqual(without(held(out, c.owner), at), without(held(c.mono, c.owner), at))
                    ran += 1
        self.assertGreater(ran, 50)

    def test_a_rotor_cabinet_or_evoc_20_filterbank_put_in_place_of_the_last_takes_its_mono_to_stereo_build(self):
        ran = 0
        for c in self.cases:
            if not held(c.mono, c.owner):
                continue
            last = max(held(c.mono, c.owner))
            with self.subTest(c.name):
                out = self.library.replace(c.mono, c.owner, last, c.plugin)
                self.assertEqual(build(held(out, c.owner)[last]), (1, (2, 1, 2)))
                self.assertEqual(reads(out, c.owner), (STEREO, True, 0))
                self.assertEqual(validate_project(out), [])
            ran += 1
        self.assertGreater(ran, 10)


if __name__ == "__main__":
    unittest.main()
