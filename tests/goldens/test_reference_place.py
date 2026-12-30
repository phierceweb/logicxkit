"""Where Logic lays a reference: on each of its saves that carries one, shows the slots its chains need and holds
no MIDI effect, the lowest record of the reference's block — the records under it, or the reference itself — sits two
keys past the last slot shown, whichever chain is the highest, an instrument's included. A chain grown on one of
those saves leaves it there."""

import struct
import unittest

import _goldens
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.mixer import channel_formats
from logicxkit.logic.services.mixer.plugin_library import find_donor, load_library
from logicxkit.logic.services.mixer.shown import MOST_SHOWN, chains_need, shown_slots
from logicxkit.logic.services.mixer.slot_identity import KIND_AT, MIDI_KIND
from logicxkit.logic.services.mixer.slots import carries_reference, is_plugin_slot, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import slot_class_version
from logicxkit.logic.services.stream.stream import HEADER, NO_KEY, project_records
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

EFFECTS_HIGHEST = ("strip-reference-library-logic", "strip-reference-library-13-0-logic",
                   "strip-reference-chains-resave-logic", "strip-reference-chains-resave-13-0-logic",
                   "chains-ours-resave-13-0-logic", "retrack-ours-resave-13-0-logic", "retrack-map-ours-resave-13-0-logic",
                   "patch-built-loaded-logic", "sessionplayer-track-logic", "sessionplayer-player-logic",
                   "sessionplayer-complexity-logic", "sessionplayer-fills-logic", "sessionplayer-swing-logic",
                   "instrument-drum-machine-designer-logic-13-0-1")
INSTRUMENT_HIGHEST = ("midi-import-resave-logic", "midi-nested-import-logic",     # Inst 1: its instrument and three effects
                      "reference-range-inst-fourth-ours-resave-13-0-logic",       # Logic's re-saves of a chain this tool grew
                      "reference-range-patch-slot-9-ours-resave-13-0-logic")
SHORT = "strip-reference-chains-ours"            # this tool's write, one key short; Logic's re-save is in EFFECTS_HIGHEST


def layout(data: bytes) -> dict:
    first, base = slot_index_base(data), property_key_base(data)
    shown, labels = shown_slots(data), {o: c.label for o, c in channels(data).items()}
    under, tops, midi = [], {}, False
    for r in project_records(data):
        if r.tag != b"UCuA" or r.key == NO_KEY:
            continue
        if is_plugin_slot(r, base, first):
            tops[r.owner] = max(tops.get(r.owner, 0), r.key)
        elif first <= r.key < base:
            kind = struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] if len(r.raw) - HEADER > KIND_AT + 2 else None
            midi = midi or kind == MIDI_KIND
            if r.key >= first + shown:
                under.append(r.key)
    top = max(tops, key=tops.get) if tops else None
    return {"reference": carries_reference(data), "past_shown": min(under, default=base) - (first + shown),
            "at_rest": shown == chains_need(data, first, base) and not midi, "slots": bool(tops),
            "from_highest": base - tops[top] if tops else None,
            "instrument_highest": bool(tops) and labels.get(top, "").startswith("Inst ")}


@_goldens.needs(*EFFECTS_HIGHEST, *INSTRUMENT_HIGHEST, SHORT)
class TheReferencesBlockSitsTwoKeysPastTheLastSlotShownTest(unittest.TestCase):
    def test_on_logics_public_saves_whichever_chain_is_the_highest(self):
        for key in EFFECTS_HIGHEST + INSTRUMENT_HIGHEST:
            with self.subTest(key):
                got = layout(project_data(_goldens.path(key)))
                self.assertTrue(got["reference"] and got["at_rest"], got)
                self.assertEqual(got["past_shown"], 2)

    def test_the_distance_from_the_highest_slot_key_is_not_what_logic_keeps(self):
        effects = {layout(project_data(_goldens.path(k)))["from_highest"] for k in EFFECTS_HIGHEST}
        self.assertEqual(effects, {4})
        for key in INSTRUMENT_HIGHEST:
            with self.subTest(key):
                got = layout(project_data(_goldens.path(key)))
                self.assertTrue(got["instrument_highest"])
                self.assertEqual(got["from_highest"], 3)

    def test_logics_re_save_of_a_write_one_key_short_put_it_there(self):
        self.assertEqual(layout(project_data(_goldens.path(SHORT)))["past_shown"], 1)

    def test_on_the_owners_sessions(self):
        held = 0
        for path in _goldens.sessions():
            got = layout(project_data(path))
            if got["reference"] and got["at_rest"] and got["slots"]:
                held += 1
                with self.subTest(path.name):
                    self.assertEqual(got["past_shown"], 2)
        if _goldens.sessions():
            self.assertGreater(held, 0)


def grown(data: bytes, owner: int, library: list) -> bytes:
    donor = find_donor(library, "Limiter", width=channel_formats(data).get(owner), version=slot_class_version(data))
    return add_plugin(data, owner, donor.raw)[0]


@_goldens.needs(*EFFECTS_HIGHEST, *INSTRUMENT_HIGHEST)
class AGrownChainLeavesItThereTest(unittest.TestCase):
    def test_on_each_channel_until_its_chain_is_the_longest_by_two(self):
        """A Limiter appended to each audio and instrument channel in turn, until the mixer shows two slots more
        than the save did or the chain holds fifteen effects: under the count, at it and past it."""
        library, raised = load_library([PACKAGED / "donors"]), 0
        for key in EFFECTS_HIGHEST + INSTRUMENT_HIGHEST:
            source = project_data(_goldens.path(key))
            start = shown_slots(source)
            for owner, channel in sorted(channels(source).items()):
                if not channel.label.startswith(("Audio ", "Inst ")):
                    continue
                data = source
                for n in range(1, MOST_SHOWN + 1):
                    data = grown(data, owner, library)
                    got = layout(data)
                    with self.subTest(key, channel=channel.label, added=n):
                        self.assertTrue(got["at_rest"], got)
                        self.assertEqual(got["past_shown"], 2)
                    if shown_slots(data) >= min(start + 2, MOST_SHOWN):
                        raised += 1
                        break
        self.assertGreater(raised, len(EFFECTS_HIGHEST + INSTRUMENT_HIGHEST))


if __name__ == "__main__":
    unittest.main()
