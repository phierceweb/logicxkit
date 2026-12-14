"""The rules of `test_documented_chain_width.py` on Logic's own saves of a stereo Fuzz-Wah or Rotor Cabinet kept
after a mono chain, every plug-in of the library put in its place, and on a write that left the channel mono."""

import unittest

import _goldens
from _chain_width_cases import MONO_BUILD, MONO_TO_STEREO, THE_THREE, Library, build, held, reads, type_of, without
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO, slot_format
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data

# Logic's saves of the mono Audio 1 with this tool's stereo Fuzz-Wah or Rotor Cabinet after its mono chain, the
# channel reading stereo
WIDENED = ("addplugin-fuzzwah-mono-logic", "addplugin-fuzzwah-mono-logic-12-4", "addplugin-fuzzwah-mono-logic-13-0",
           "monochain-fuzzwah-added-ours-resave-13-0-logic", "monochain-fuzzwah-to-rotor-ours-resave-13-0-logic")
LEFT_MONO = "addplugin-fuzzwah-mono-mine"              # a stereo Fuzz-Wah after the mono chain, the channel left mono


@_goldens.needs(LEFT_MONO)
class OnAnOlderWriteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = Library()

    def test_on_a_mono_channel_an_older_write_left_with_a_stereo_fuzz_wah(self):
        data = project_data(_goldens.path(LEFT_MONO))
        owner = owner_by_label(data, "Audio 1")
        self.assertEqual(reads(data, owner), (MONO, False, 0))
        self.assertEqual(validate_project(data), [])
        last = max(held(data, owner))
        for name, want in ((MONO_BUILD[0], (1, (1, 1, 1))), (MONO_BUILD[1], (1, (1, 1, 1))),
                           (MONO_TO_STEREO[0], (1, (2, 1, 2))), (MONO_TO_STEREO[1], (1, (2, 1, 2)))):
            with self.subTest(name, how="in place of the last"):
                out = self.library.replace(data, owner, last, name)
                self.assertEqual(build(held(out, owner)[last]), want)
                self.assertEqual(reads(out, owner), (MONO, False, 0) if name in MONO_BUILD else (STEREO, True, 0))
                self.assertEqual(without(held(out, owner), last), without(held(data, owner), last))
                self.assertEqual(validate_project(out), [])


@_goldens.needs(*WIDENED)
class OnLogicsSavesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = Library()

    def saves(self):
        for key in WIDENED:
            data = project_data(_goldens.path(key))
            owner = owner_by_label(data, "Audio 1")
            yield key, data, owner, max(held(data, owner))

    def test_each_of_the_three_takes_the_place_and_nothing_else_changes(self):
        for key, data, owner, at in self.saves():
            before = held(data, owner)
            self.assertEqual({slot_format(raw) for raw in without(before, at).values()}, {MONO}, key)
            for name in THE_THREE:
                with self.subTest(key=key, plugin=name):
                    new = self.library.pick(data, owner, name)
                    after = self.library.replace(data, owner, at, name)
                    self.assertEqual(without(held(after, owner), at), without(before, at))
                    self.assertEqual(type_of(held(after, owner)[at]), new.type_id)
                    self.assertEqual(reads(after, owner), (MONO, False, 0) if name in MONO_BUILD else (STEREO, True, 0))
                    self.assertEqual(validate_project(after), [])

    def test_every_effect_of_the_library_with_a_mono_build_in_its_place_leaves_a_mono_channel(self):
        data, owner, at = next((d, o, a) for _k, d, o, a in self.saves())
        went, refused = [], {}
        for name in sorted({d.name for d in self.library.donors} - set(MONO_TO_STEREO)):
            try:
                out = self.library.replace(data, owner, at, name)
            except ValueError as e:
                refused[name] = str(e)
                continue
            with self.subTest(name):
                self.assertEqual(reads(out, owner), (MONO, False, 0))
                self.assertEqual({slot_format(raw) for raw in held(out, owner).values()}, {MONO})
                self.assertEqual(validate_project(out), [])
            went.append(name)
        self.assertGreater(len(went), 50)
        for name, why in refused.items():
            with self.subTest(name):
                self.assertRegex(why, "no measured width config for a mono channel|an instrument goes into")

    def test_taking_it_out_leaves_a_mono_channel(self):
        for key, data, owner, at in self.saves():
            with self.subTest(key):
                out, _ = remove_plugin(data, owner, at)
                self.assertEqual(reads(out, owner), (MONO, False, 0))
                self.assertEqual(held(out, owner), without(held(data, owner), at))
                self.assertEqual(validate_project(out), [])


if __name__ == "__main__":
    unittest.main()
