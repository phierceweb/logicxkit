"""`settings --set` on Logic's Limiter: gain, ceiling, release and lookahead written onto its measured grids
and read back from the copy, a value past the Limiter's range set at its end with a line."""

import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import run, written

KEY = "slider-midpoints-resave-logic"
AT = ("--channel", "Output 1-2", "--at", "5")


@_goldens.needs(KEY)
class SettingsLimiterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def _back(self, copy: Path) -> str:
        code, text = run("settings", copy, "--channel", "Output 1-2")
        self.assertEqual(code, 0, text)
        return next(line for line in text.splitlines() if "slot  5" in line).strip()

    def test_the_four_settings_land_and_read_back(self):
        copy = written(self, "settings", KEY, *AT, "--set", "gain=3", "--set", "ceiling=-0.5", "--set", "release=100",
                       "--set", "lookahead=2", out=self.out)
        self.assertEqual(self._back(copy),
                         "Output 1-2       slot  5  Limiter (limiter): gain 3 dB, ceiling -0.5 dB, release 100 ms, lookahead 2 ms")

    def test_past_the_range_is_set_at_its_end_with_a_line(self):
        code, text = run("settings", _goldens.path(KEY), *AT, "--set", "gain=25", "--out", self.out)
        self.assertEqual(code, 0, text)
        self.assertIn("gain 25: Limiter's Gain stops at 20, set there", text)
        self.assertIn("gain 20 dB, ceiling 0 dB", self._back(next(self.out.glob("*.logicx"))))


if __name__ == "__main__":
    unittest.main()
