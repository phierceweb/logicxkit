"""What Logic 13.0.1's Controls view showed for the table rows of the seven stock plug-ins whose state Logic 13
restates — Pedalboard, Pitch Correction, ChromaVerb, Beat Breaker, Remix FX, Tuner, Multipressor — read on Logic
13.0's re-saves at their defaults and after every slider moved one unit (2026-12-23, `shown_13_0_1`), against what
the tables decode from the same saves. Remix FX's seven rows and Beat Breaker's Repeat 3 do not follow a move: the
words those rows name are not the parameters. Logic's re-save had put Pedalboard's macros and the Tuner's two rows
back to their defaults, so both reads of those two are of the defaults. Skips without the public corpus."""

import re
import unittest

import _goldens

from logicxkit.logic.services.mixer.plugin_params import decode_payload, load_tables, table_for
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.slot_identity import slot_header
from logicxkit.logic.services.mixer.slot_width import plugin_variant
from logicxkit.logicx import project_data

KEYS = tuple(f"stockfx-{group}-{state}-13-0" for group in ("amp", "dr", "mfx", "util", "eq") for state in ("defaults", "spots"))
ROWS = {"Pedalboard": 8, "Pitch Correction": 7, "ChromaVerb": 51, "Beat Breaker": 14, "Remix FX": 7, "Tuner": 2, "Multipressor": 53}
MOVED = "stockfx-mfx-spots-13-0"
APART = {(MOVED, "Beat Breaker", "Repeat 3")} | {
    (MOVED, "Remix FX", row) for row in ("Filter Drive", "Motion X", "Motion Y", "Orbit Depth", "Repeater Mix", "Reverb Mix", "Delay Feedback")}
RESTATED = {"Pedalboard", "Tuner"}         # the moved values did not survive Logic's re-save of the moved save
TOGGLES = {"off": "0", "on": "1"}            # a checkbox row shows 0/1 where the table names the choice
TABLES = load_tables()


def squeeze(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def agrees(value: float | str, shown: str) -> bool:
    """The decoded value is what the display reads: a word by name, a number to the display's last digit."""
    if isinstance(value, str):
        return squeeze(shown) in (squeeze(value), TOGGLES.get(squeeze(value)))
    m = re.match(r"\s*([-+]?\d+(?:\.\d+)?)", shown)
    return m is not None and abs(float(m.group(1)) - value) <= max(0.0051, abs(float(m.group(1))) * 0.002)


@_goldens.needs(*KEYS)
class ControlsUnderLogic1301Test(unittest.TestCase):
    def test_the_tables_read_what_logic_13_0_1_showed(self):
        apart, read = set(), {name: 0 for name in ROWS}
        for key in KEYS:
            facts = _goldens.entry(key)["facts"]
            payloads = {ref.name: payload for ref, payload in slot_payloads(project_data(_goldens.path(key))) if ref.channel == facts["channel"]}
            for plugin, shown in facts["shown_13_0_1"].items():
                payload = payloads[plugin]
                table = table_for(TABLES, slot_header(payload).code, plugin_variant(payload))
                values = decode_payload(table, payload)
                self.assertEqual((table.name, list(shown)), (plugin, list(values)))
                read[plugin] += len(shown)
                apart |= {(key, plugin, row) for row, display in shown.items() if not agrees(values[row], display)}
        self.assertEqual(read, {name: 2 * rows for name, rows in ROWS.items()})
        self.assertEqual(apart, APART)

    def test_a_move_shows_in_every_plug_in_logic_did_not_restate(self):
        """The two reads of a plug-in differ, so an agreeing row is not a default met twice."""
        for group in ("amp", "dr", "mfx", "util", "eq"):
            before, after = (_goldens.entry(f"stockfx-{group}-{state}-13-0")["facts"]["shown_13_0_1"] for state in ("defaults", "spots"))
            for plugin in before:
                with self.subTest(plugin):
                    self.assertEqual(before[plugin] == after[plugin], plugin in RESTATED)


if __name__ == "__main__":
    unittest.main()
