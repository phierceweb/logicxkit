"""Sixteen saves of one project by Logic 13.0.1 (2026-12-28, pattern 14 on 2026-12-29), each after a pattern of its project settings was pressed on screen:
a row is on in the patterns its number codes, so no two rows moved together throughout. Every row pressed reads as it was left.
Rows the pattern asked for that the save did not follow are the save's `not_followed`; `UNSETTLED` says which and why. Skips
without the public corpus. The display mode chosen after the fourteenth (2026-12-30) is a save of its own."""

import unittest

import _goldens
from logicxkit.logic.services.arrange.groups import FLAGS, GROUP_ON, read_groups
from logicxkit.logic.services.song import controlbar, toolbar
from logicxkit.logic.services.song.metronome import BITS, read_metronome
from logicxkit.logic.services.song.modes import COUNT_IN, read_modes
from logicxkit.logic.services.stream.header import read_components
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

KEYS = tuple(f"settings-p{n:02d}-13-0-1-logic" for n in range(1, 17))
DISPLAY = "controlbar-display-large-13-0-1-logic"          # Beats & Project (Large)
SINGLES = {"output meter": "controlbar", "left/length": "controlbar", "solo": "modes", "click while playing": "metronome"}
COLORIZE = "metronome: Automatically colorize takes"
COLORIZE_AT, COLORIZE_BIT = 223, 0x02                      # in the song record, under Logic 12
UNSETTLED = {
    COLORIZE,                                              # Logic 13.0.1 keeps it among its own settings, not in the project
    "controlbar: Library", "controlbar: Browsers", "controlbar: Apple Loops",          # 13.0.1 lists one Browser row for the three
    "controlbar: Quick Help", "controlbar: Toolbar", "controlbar: Master Volume", "toolbar: Learn", "group: Quantize-Locked (Audio)",
    "modes: Metronome Click",                              # no button of its own on that control bar
}

ROWS = 143
ONE_WAY = ["controlbar: Apple Loops", "controlbar: Browsers", "metronome: Automatically colorize takes", "modes: Metronome Click"]


def song_record(raw: bytes) -> bytes:
    return next(r.raw for r in project_records(raw) if r.tag == b"gnoS")[HEADER:]


def state(key: str) -> dict[tuple[str, str], object]:
    bundle = _goldens.path(key)
    alt, raw = controlbar.alternative_dirs(bundle)[0], project_data(bundle)
    out: dict[tuple[str, str], object] = {("controlbar", k): v for k, v in controlbar.read_controls(alt).items()}
    out |= {("toolbar", k): v for k, v in toolbar.buttons_of(toolbar.read_toolbar(alt)).items()}
    out |= {("header", k): v for k, v in read_components(alt).items()}
    group = read_groups(raw)[0]
    out |= {("group", k): k in group.settings for k in FLAGS} | {("group", "On"): bool(group.flags & GROUP_ON)}
    modes, metronome = read_modes(raw), read_metronome(raw)
    out |= {("modes", k): v for k, v in modes.items()} | {("metronome", k): metronome[k] for k in BITS}
    out["metronome", "Automatically colorize takes"] = bool(song_record(raw)[COLORIZE_AT] & COLORIZE_BIT)
    return out | {("toolbar row", "shown"): toolbar.toolbar_shown(alt), ("display", "mode"): controlbar.read_layout(alt)[1].get("DisplayMode")}


@_goldens.needs(*KEYS)
class SettingsPatternsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.states = {key: state(key) for key in KEYS}

    def test_every_row_pressed_reads_as_it_was_left(self):
        rows = set()
        for key, now in self.states.items():
            for family, asked in _goldens.fact(key, "pressed").items():
                for name, on in asked.items():
                    with self.subTest(key=key, row=f"{family}: {name}"):
                        self.assertEqual(now[SINGLES.get(family, family), name], on)
                        rows.add((family, name))
        self.assertEqual(len(rows), ROWS)

    def test_a_row_reads_both_on_and_off(self):
        """A reader stuck at one answer would pass a pattern; it cannot pass them all."""
        seen: dict[tuple[str, str], set] = {}
        for key in KEYS:
            for family, asked in _goldens.fact(key, "pressed").items():
                for name, on in asked.items():
                    seen.setdefault((family, name), set()).add(on)
        self.assertEqual(sorted(f"{f}: {n}" for (f, n), v in seen.items() if v != {True, False}), ONE_WAY)

    def test_the_count_in_and_the_display_mode(self):
        for key, now in self.states.items():
            with self.subTest(key):
                self.assertEqual(now["modes", COUNT_IN], _goldens.fact(key, "count_in"))
                if display := _goldens.fact(key, "display"):
                    self.assertEqual(now["display", "mode"], display[0])

    def test_the_rows_the_saves_did_not_follow(self):
        self.assertEqual({row for key in KEYS for row in _goldens.fact(key, "not_followed")}, UNSETTLED)

    def test_colorize_takes_stays_as_the_project_was_born(self):
        """The box was off on screen from the fifth pattern on; the project's bit did not follow."""
        self.assertEqual({now["metronome", "Automatically colorize takes"] for now in self.states.values()}, {True})
        self.assertNotIn("Automatically colorize takes", BITS)


@_goldens.needs(DISPLAY, _goldens.fact(DISPLAY, "from", DISPLAY))
class DisplayModeTest(unittest.TestCase):
    def test_a_display_mode_chosen_moves_the_mode_alone(self):
        """Solo, on in the save it was made from, is off in this one."""
        was, now = state(_goldens.fact(DISPLAY, "from")), state(DISPLAY)
        self.assertEqual({k: (was.get(k), v) for k, v in now.items() if was.get(k) != v}, {("display", "mode"): (0, _goldens.fact(DISPLAY, "display_mode")), ("modes", "Solo"): (True, False)})
        self.assertEqual(controlbar.LCD_MODES[now["display", "mode"]], "Beats & Project (Large)")


if __name__ == "__main__":
    unittest.main()
