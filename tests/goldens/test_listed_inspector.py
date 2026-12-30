"""What `regions`, `midi` and `automation` say of the settings Logic 13.0.1 changed one at a time (2026-12-28): each word is on the
save it was changed in and not on the save before. Skips without the public corpus."""

import json
import re
import unittest

import _data
import _goldens
from _cli import run, source

REGIONS = {                                               # step -> (the word, the listing numbers that have it)
    "regions-c04-slow-down": ("fade out 500 ms slow-down", [1]), "regions-c05-solo": ("(silenced by a solo)", [2, 3, 4]),
    "regions-c06-smpte-lock": ("(SMPTE locked)", [4]), "regions-c08-velocity-plus-10": ("velocity +10", [3]),
    "regions-c09-dynamics-50": ("dynamics 50%", [3]), "regions-c10-gate-50": ("gate 50%", [3])}
FIELDS = {                                                # step -> (where --json has it, its value, its value elsewhere)
    "regions-c04-slow-down": (("audio", "fade", "out_slow_down"), True, False),
    "regions-c05-solo": (("audio", "solo_silenced"), True, False), "regions-c06-smpte-lock": (("audio", "smpte_locked"), True, False),
    "regions-c08-velocity-plus-10": (("midi", "params", "velocity"), 10, 0),
    "regions-c09-dynamics-50": (("midi", "params", "dynamics"), 50, 100), "regions-c10-gate-50": (("midi", "params", "gate"), 50, 100)}
AUDIO_MUTED = "regions-a05-audio-muted-logic"
MUTED, CURVE_OFF, WIDE = "midi-c11-note-muted", "automation-d07-curve-off", "automation-c22-gain-scale"


def key(step: str) -> str:
    return f"{step}-13-0-1-logic"


def before(step: str) -> str:
    return _goldens.fact(key(step), "from")


def text(command: str, k: str, *flags: str) -> str:
    code, said = run(command, source(k), *flags)
    assert code == 0, said
    return said


def listed(k: str, word: str) -> list[int]:
    """The numbers of the regions whose line holds ``word``."""
    return [int(line.split()[0]) for line in text("regions", k).splitlines()[1:] if word in line]


def fields(k: str, path: tuple[str, ...]) -> dict[int, object]:
    out = {}
    for region in json.loads(text("regions", k, "--json"))[path[0]]:
        value = region
        for name in path[1:]:
            value = value[name]
        out[region["number"]] = value
    return out


ALL = tuple(map(key, (*REGIONS, MUTED, CURVE_OFF, WIDE)))


@_goldens.needs(AUDIO_MUTED, *ALL, *(_goldens.fact(k, "from") for k in ALL if _goldens.fact(k, "from")))
class ListedInspectorTest(unittest.TestCase):
    def test_a_region_says_the_setting_it_was_given_and_no_other_does(self):
        for step, (word, numbers) in REGIONS.items():
            with self.subTest(step):
                self.assertEqual((listed(before(step), word), listed(key(step), word)), ([], numbers))

    def test_a_region_with_nothing_set_ends_at_its_events(self):
        lines = [line for line in text("regions", before("regions-c08-velocity-plus-10")).splitlines()[1:] if " MIDI " in line]
        self.assertEqual([line.split("  MIDI   ")[1] for line in lines], ["2 event(s), 0 played", "2 event(s), 1 played", "3 event(s)"])

    def test_json_has_it_on_every_region(self):
        for step, (path, value, elsewhere) in FIELDS.items():
            with self.subTest(step):
                numbers = REGIONS[step][1]
                self.assertEqual(set(fields(before(step), path).values()), {elsewhere})
                self.assertEqual(fields(key(step), path), {n: value if n in numbers else elsewhere for n in fields(key(step), path)})

    def test_a_region_silenced_by_a_solo_does_not_read_as_looped_or_muted(self):
        self.assertEqual((listed(key("regions-c05-solo"), "(loop)"), listed(key("regions-c05-solo"), "(muted)")), ([], []))
        self.assertEqual((len(listed(AUDIO_MUTED, "(muted)")), listed(AUDIO_MUTED, "(silenced by a solo)")), (1, []))

    def test_midi_marks_the_muted_note_alone(self):
        self.assertNotIn("(muted)", text("midi", before(MUTED)))
        self.assertEqual([re.sub(" +", " ", line).strip() for line in text("midi", key(MUTED)).splitlines() if "(muted)" in line],
                         ["bar 6.500 ch 1 note 64 vel 80 len 480 (muted)"])
        regions = json.loads(text("midi", key(MUTED), "--json"))
        self.assertEqual([(r["number"], e["data1"]) for r in regions for e in r["events"] if e["muted"]], [(3, 64)])
        self.assertEqual([len(r["played"]) for r in regions], [0, 1, 3])

    def test_automation_says_which_curve_is_off(self):
        self.assertNotIn("curve off", text("automation", before(CURVE_OFF)))
        self.assertEqual([line.strip() for line in text("automation", key(CURVE_OFF)).splitlines() if "curve off" in line],
                         ["± Volume: 4 point(s), curve off"])
        lanes = [ln for a in json.loads(text("automation", key(CURVE_OFF), "--json")) for ln in a["lanes"]]
        self.assertEqual({(ln["parameter"], p["curve_off"]) for ln in lanes for p in ln["points"]},
                         {("Volume", False), ("± Volume", True), ("Pan", False), ("insert 1 parameter 26", False)})

    def test_automation_names_a_parameter_numbered_past_255(self):
        self.assertRegex(text("automation", key(WIDE)), r"parameter 555.*: 1 point\(s\)\n")
        (lane,), = (a["lanes"] for a in json.loads(text("automation", key(WIDE), "--json")) if a["lanes"])
        self.assertEqual((lane["param_index"], lane["parameter"], lane["slot"]), (555, "insert 1 parameter 555", 1))

    @_data.needs("au", "FabF_FQ4p.json")
    def test_automation_gives_its_name_and_its_value_from_the_plug_ins_table(self):
        self.assertIn("slot 1 Gain Scale (Pro-Q 4, parameter 555): 1 point(s)\n      bar   1.00000  0.4961  = 0.9922\n",
                      text("automation", key(WIDE)))


if __name__ == "__main__":
    unittest.main()
