"""`add-plugin`, `remove-plugin` and `replace-plugin` on a mono audio channel and its Mono → Stereo plug-in, each
through the command: the bundle it writes, and the line it prints when the channel's width follows the chain."""

import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import data, owner, run, written
from logicxkit.logic.services.mixer.mixer import channel_formats
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO
from logicxkit.utils.data import PACKAGED

MONO_CHAIN = "stockfx-dynamics2-mono"                 # Audio 1, mono: seven of Logic's effects
TURNED = "addplugin-fuzzwah-mono-logic-13-0"               # Logic's save of it with a stereo Fuzz-Wah kept in slot 9
LIBRARY = ("--library", PACKAGED / "donors")


@_goldens.needs(MONO_CHAIN, TURNED)
class ChannelWidthLineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def ran(self, command: str, key: str, *rest) -> tuple[str, int | None]:
        """The command's output and the width Audio 1 reads in the bundle it wrote."""
        code, text = run(command, _goldens.path(key), "--channel", "Audio 1", *rest, "--out", self.out / command)
        self.assertEqual(code, 0, text)
        after = data(written(self, command, key, "--channel", "Audio 1", *rest, out=self.out / "held"))
        return text, channel_formats(after).get(owner(after, "Audio 1"))

    def test_add_plugin_says_the_channel_now_reads_stereo(self):
        for plugin in ("Rotor Cabinet", "EVOC 20 Filterbank"):
            with self.subTest(plugin):
                text, width = self.ran("add-plugin", MONO_CHAIN, "--plugin", plugin, *LIBRARY)
                self.assertIn("channel now stereo", text)
                self.assertEqual(width, STEREO)

    def test_a_fuzz_wah_or_spectral_gate_added_leaves_it_mono_and_says_nothing(self):
        for plugin in ("Fuzz-Wah", "Spectral Gate"):
            for at in ((), ("--at", 4)):
                with self.subTest(plugin, at=at):
                    text, width = self.ran("add-plugin", MONO_CHAIN, "--plugin", plugin, *at, *LIBRARY)
                    self.assertNotIn("channel now", text)
                    self.assertEqual(width, MONO)

    def test_a_rotor_cabinet_ahead_of_the_mono_effects_is_refused(self):
        code, text = run("add-plugin", _goldens.path(MONO_CHAIN), "--channel", "Audio 1", "--plugin", "Rotor Cabinet",
                         "--at", 4, *LIBRARY, "--out", self.out / "refused")
        self.assertEqual(code, 1, text)
        self.assertIn("it goes after the channel's mono effects", text)

    def test_an_add_that_turns_nothing_says_nothing(self):
        text, width = self.ran("add-plugin", MONO_CHAIN, "--plugin", "Limiter", *LIBRARY)
        self.assertNotIn("channel now", text)
        self.assertEqual(width, MONO)

    def test_remove_plugin_says_the_channel_now_reads_mono(self):
        text, width = self.ran("remove-plugin", TURNED, "--at", 9)
        self.assertIn("channel now mono", text)
        self.assertEqual(width, MONO)

    def test_replace_plugin_says_so_when_an_effect_with_a_mono_build_takes_the_place(self):
        text, width = self.ran("replace-plugin", TURNED, "--at", 9, "--plugin", "Limiter", *LIBRARY)
        self.assertIn("channel now mono", text)
        self.assertEqual(width, MONO)

    def test_replace_plugin_says_nothing_when_a_rotor_cabinet_takes_the_kept_fuzz_wahs_place(self):
        text, width = self.ran("replace-plugin", TURNED, "--at", 9, "--plugin", "Rotor Cabinet", *LIBRARY)
        self.assertNotIn("channel now", text)
        self.assertEqual(width, STEREO)

    def test_and_that_the_channel_reads_mono_when_a_spectral_gate_does(self):
        text, width = self.ran("replace-plugin", TURNED, "--at", 9, "--plugin", "Spectral Gate", *LIBRARY)
        self.assertIn("channel now mono", text)
        self.assertEqual(width, MONO)

    def test_replace_plugin_says_the_channel_now_reads_stereo_under_a_rotor_cabinet(self):
        text, width = self.ran("replace-plugin", MONO_CHAIN, "--at", 8, "--plugin", "Rotor Cabinet", *LIBRARY)
        self.assertIn("channel now stereo", text)
        self.assertEqual(width, STEREO)


if __name__ == "__main__":
    unittest.main()
