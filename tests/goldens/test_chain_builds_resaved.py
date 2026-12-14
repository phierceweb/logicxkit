"""Logic 13.0.1's Save As, with no change, of each of the four plug-ins as `add-plugin` writes it after a mono chain:
a mono Fuzz-Wah and a mono Spectral Gate with the channel left mono, a Rotor Cabinet and an EVOC 20 Filterbank
counting 2, 1, 2 with the channel reading stereo. Every record outside the per-save ones came back as written."""

import unittest

import _goldens
from goldens.test_chain_turn import LIBRARY, MENU_BASE, channel_io, donor, fields, layout, named
from goldens.test_logic_13_0_regions import compared, records
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.plugin_library import load_library
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data

# plug-in -> (this tool's write on MENU_BASE, Logic's re-save of it)
RE_SAVED = {
    "Fuzz-Wah": ("monochain-fuzzwah-mono-ours-13-0", "monochain-fuzzwah-mono-ours-resave-13-0-1-logic"),
    "Spectral Gate": ("monochain-spectralgate-mono-ours-13-0", "monochain-spectralgate-mono-ours-resave-13-0-1-logic"),
    "Rotor Cabinet": ("monochain-rotor-turn-ours-13-0", "monochain-rotor-turn-ours-resave-13-0-1-logic"),
    "EVOC 20 Filterbank": ("monochain-evoc-turn-ours-13-0", "monochain-evoc-turn-ours-resave-13-0-1-logic"),
}
CHANNEL = "Audio 1"


@_goldens.needs(MENU_BASE, *(k for pair in RE_SAVED.values() for k in pair))
class LogicReSavedTheFourBuildsTest(unittest.TestCase):
    def test_the_write_is_the_one_logic_was_given(self):
        base = project_data(_goldens.path(MENU_BASE))
        owner = owner_by_label(base, CHANNEL)
        self.assertTrue(load_library(LIBRARY))
        for name, (write, _resave) in RE_SAVED.items():
            with self.subTest(name):
                out, _ = add_plugin(base, owner, donor(base, owner, name).raw)
                given = project_data(_goldens.path(write))
                theirs = owner_by_label(given, CHANNEL)
                self.assertEqual(layout(out, owner), layout(given, theirs))
                self.assertEqual(channel_io(out, owner), channel_io(given, theirs))

    def test_the_write_holds_the_build_its_key_names(self):
        for name, (write, _resave) in RE_SAVED.items():
            with self.subTest(name):
                given, facts = project_data(_goldens.path(write)), _goldens.entry(write)["facts"]
                owner = owner_by_label(given, CHANNEL)
                self.assertEqual(list(fields(named(given, owner, name).raw)[1]), facts["counts"])
                self.assertEqual(channel_io(given, owner)[2], facts["channel_width"])

    def test_logic_saved_every_record_as_written(self):
        for name, (write, resave) in RE_SAVED.items():
            with self.subTest(name):
                ours, logic = records(write), records(resave)
                self.assertGreater(len(ours), 400)
                self.assertEqual(compared(ours, logic), ([], [], {}))

    def test_the_validity_check_faults_neither(self):
        for keys in RE_SAVED.values():
            for key in keys:
                with self.subTest(key):
                    self.assertEqual(validate_project(project_data(_goldens.path(key))), [])


if __name__ == "__main__":
    unittest.main()
