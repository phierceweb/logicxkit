"""An audio channel fed mono turns stereo at its first Mono → Stereo plug-in: on Logic's saves the channel reads
stereo and Logic's own effects ahead of that plug-in are mono, and no such channel that reads mono holds one. The
writers keep both so, and put each plug-in in as Logic 13.0's slot menu does on a mono chain: Fuzz-Wah and Spectral
Gate mono, the channel left mono; Rotor Cabinet and EVOC 20 Filterbank counting 2, 1, 2, the channel reading stereo.
Logic 12.3.1 re-saved this tool's stereo Fuzz-Wah after a mono chain with two bytes of the channel record changed,
`+78` and `+123` (`addplugin-fuzzwah-mono-mine`): a chain Logic keeps and its menu does not make."""

import struct
import unittest

import _goldens
from logicxkit.logic._add_plugin_cmd import _offsets
from logicxkit.logic._binary import find_blocks
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.chain_width import chain, fed_mono, is_native, turn
from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG, channel_formats
from logicxkit.logic.services.mixer.plugin_library import find_donor, load_library
from logicxkit.logic.services.mixer.remove_plugin import remove_plugin
from logicxkit.logic.services.mixer.slot_width import MONO, STEREO, slot_format
from logicxkit.logic.services.mixer.slots import is_plugin_slot, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import slot_class_version
from logicxkit.logic.services.stream.stream import HEADER, NO_KEY, project_records
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

MONO_CHAIN = "stockfx-dynamics2-mono"                 # Audio 1, mono: seven of Logic's effects
ADDED = "addplugin-fuzzwah-mono-logic"                # Logic's re-save of a Fuzz-Wah added after them
TURNED = (ADDED, ADDED + "-12-4", ADDED + "-13-0", "stockfx-dist-mono", "stockfx-dist-mono-12-4",
          "stockfx-dist-mono-13-0", "proc3-other-track-ours-resave-13-0-logic", "monochain-rotor-last-13-0-logic",
          "monochain-fuzzwah-added-ours-resave-13-0-logic", "monochain-fuzzwah-to-rotor-ours-resave-13-0-logic",
          "monochain-limiter-ahead-ours-resave-13-0-logic")
MENU_BASE = "stockfx-dynamics2-mono-13-0"             # the chain Logic 13.0's slot menu was driven on
EVOC_SAVE = "stockfx-dist-mono-13-0"                  # an EVOC 20 Filterbank after eleven mono effects
MENU_LAST = {"Fuzz-Wah": "monochain-fuzzwah-last-13-0-logic", "Spectral Gate": "monochain-spectralgate-last-13-0-logic",
             "Rotor Cabinet": "monochain-rotor-last-13-0-logic"}        # chosen in the chain's last slot
MENU_AHEAD = "monochain-fuzzwah-slot4-13-0-logic"     # a Fuzz-Wah chosen in an empty slot, mono effects after it
STAYED_MONO = (MENU_LAST["Fuzz-Wah"], MENU_LAST["Spectral Gate"], MENU_AHEAD, "monochain-fuzzwah-removed-13-0-logic",
               "monochain-fuzzwah-to-limiter-13-0-logic")
KEPT = ADDED + "-13-0"                                # this tool's stereo Fuzz-Wah kept by Logic after a mono chain
# this tool's edit of KEPT -> (Logic 13.0's Save As of it with no change, Logic's own edit of KEPT)
RE_SAVED = {"monochain-fuzzwah-removed-ours-13-0": ("monochain-fuzzwah-removed-ours-resave-13-0-logic",
                                                    "monochain-fuzzwah-removed-13-0-logic"),
            "monochain-fuzzwah-to-limiter-ours-13-0": ("monochain-fuzzwah-to-limiter-ours-resave-13-0-logic",
                                                       "monochain-fuzzwah-to-limiter-13-0-logic"),
            "monochain-limiter-ahead-ours-13-0": ("monochain-limiter-ahead-ours-resave-13-0-logic", None)}
LIBRARY = [PACKAGED / "donors"]


def turned(data: bytes) -> list[tuple[int, int, list]]:
    """(owner, the key its chain turns at, its slots) for each audio channel fed mono whose chain turns."""
    records = project_records(data)
    first, base, owners = slot_index_base(data), property_key_base(data), fed_mono(records)
    slots: dict[int, list] = {}
    for r in records:
        if r.owner in owners and is_plugin_slot(r, base, first):
            slots.setdefault(r.owner, []).append(r)
    return [(owner, at, found) for owner, found in sorted(slots.items()) if (at := turn(found)) is not None]


def judged(slots: list, before: int) -> set[int | None]:
    """The widths of Logic's effects under key ``before``."""
    return {slot_format(r.raw) for r in slots if r.key < before and is_native(r.raw)}


def channel_record(data: bytes, owner: int) -> bytes:
    return max((r.raw for r in project_records(data) if r.tag == CHANNEL_TAG and r.key == NO_KEY and r.owner == owner),
               key=len)


def channel_io(data: bytes, owner: int) -> tuple[int, int, int]:
    """The channel record's `+78`, `+86` and `+123`."""
    raw = channel_record(data, owner)
    return raw[HEADER + 78], raw[HEADER + 86], raw[HEADER + 123]


def fields(raw: bytes) -> tuple:
    """A slot's config index, its three counts, its variant id and its two bus bytes."""
    p = raw[HEADER:]
    return p[81], (p[84], p[118], p[119]), struct.unpack_from("<H", p, 116)[0], (p[156], p[157])


def named(data: bytes, owner: int, name: str):
    """The channel's slot holding the plug-in the library calls ``name``."""
    want = find_blocks(donor(data, owner, name).raw[HEADER:])[0][1]
    return next(r for r in chain(data, owner) if (b := find_blocks(r.raw[HEADER:])) and b[0][1] == want)


def donor(data: bytes, owner: int, name: str):
    return find_donor(load_library(LIBRARY), name, width=channel_formats(data).get(owner),
                      version=slot_class_version(data))


class OnLogicsSavesTest(unittest.TestCase):
    def held(self, name: str, data: bytes) -> int:
        """The turned channels of one save, each held to the rule."""
        found = 0
        for owner, at, slots in turned(data):
            with self.subTest(name, owner=owner):
                found += 1
                self.assertEqual(channel_formats(data).get(owner), STEREO)
                self.assertLessEqual(judged(slots, at), {MONO})
        return found

    @_goldens.needs(*TURNED)
    def test_a_turned_channel_reads_stereo_and_the_effects_ahead_of_the_turn_are_mono(self):
        for key in TURNED:
            self.assertGreater(self.held(key, project_data(_goldens.path(key))), 0, key)

    @_goldens.needs(*TURNED)
    def test_the_validity_check_faults_none_of_them(self):
        for key in TURNED:
            with self.subTest(key):
                self.assertEqual([p for p in validate_project(project_data(_goldens.path(key))) if "width" in p], [])


@_goldens.needs(MONO_CHAIN, ADDED)
class TheWritersKeepItTest(unittest.TestCase):
    def setUp(self):
        self.turned = project_data(_goldens.path(ADDED))
        self.owner = owner_by_label(self.turned, "Audio 1")
        self.first = slot_index_base(self.turned)
        self.at = turn(chain(self.turned, self.owner)) - self.first + 1
        self.mono = project_data(_goldens.path(MONO_CHAIN))
        self.mono_owner = owner_by_label(self.mono, "Audio 1")

    def test_an_effect_put_ahead_of_the_turn_is_mono(self):
        for at in range(1, self.at + 1):
            with self.subTest(slot=at):
                out, _ = add_plugin(self.turned, self.owner, donor(self.turned, self.owner, "Limiter").raw, at=at)
                new = next(r for r in chain(out, self.owner) if r.key == self.first + at - 1)
                self.assertEqual(slot_format(new.raw), MONO)
                self.assertEqual(channel_formats(out).get(self.owner), STEREO)
                self.assertEqual(validate_project(out), [])

    def test_an_effect_put_after_it_is_stereo(self):
        out, _ = add_plugin(self.turned, self.owner, donor(self.turned, self.owner, "Limiter").raw)
        self.assertEqual(slot_format(chain(out, self.owner)[-1].raw), STEREO)
        self.assertEqual(validate_project(out), [])

    def test_the_first_one_turns_the_channel_as_logics_re_save_did(self):
        out, _ = add_plugin(self.mono, self.mono_owner, donor(self.mono, self.mono_owner, "Rotor Cabinet").raw)
        self.assertEqual(channel_record(out, self.mono_owner), channel_record(self.turned, self.owner))

    def test_taking_the_last_one_out_turns_it_back(self):
        out, _ = remove_plugin(self.turned, self.owner, self.at)
        self.assertEqual(channel_record(out, self.owner), channel_record(self.mono, self.mono_owner))
        self.assertEqual([r.raw for r in chain(out, self.owner)], [r.raw for r in chain(self.turned, self.owner)][:-1])
        self.assertEqual(validate_project(out), [])

    def test_another_effect_in_its_place_leaves_a_mono_channel(self):
        new = donor(self.turned, self.owner, "Limiter")
        out, _ = replace_slot(self.turned, self.owner, self.at, new, id_offsets=_offsets(self.turned, new, LIBRARY))
        self.assertEqual({slot_format(r.raw) for r in chain(out, self.owner)}, {MONO})
        self.assertEqual(channel_io(out, self.owner), channel_io(self.mono, self.mono_owner))
        self.assertEqual(channel_io(out, self.owner), (211, 0, MONO))
        self.assertEqual(validate_project(out), [])

    def test_one_put_ahead_of_mono_effects_is_refused(self):
        for name in ("Rotor Cabinet", "EVOC 20 Filterbank"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "mono effect.* after it"):
                add_plugin(self.mono, self.mono_owner, donor(self.mono, self.mono_owner, name).raw, at=1)


@_goldens.needs(*STAYED_MONO)
class StayedMonoTest(unittest.TestCase):
    def test_no_chain_turns_and_the_channel_reads_mono(self):
        for key in STAYED_MONO:
            with self.subTest(key):
                data = project_data(_goldens.path(key))
                self.assertEqual(turned(data), [])
                self.assertEqual(channel_io(data, owner_by_label(data, "Audio 1")), (211, 0, MONO))
                self.assertEqual([p for p in validate_project(data) if "width" in p], [])


@_goldens.needs(MENU_BASE, EVOC_SAVE, MENU_AHEAD, *MENU_LAST.values())
class AsLogicsSlotMenuInsertsTest(unittest.TestCase):
    """Each write beside Logic 13.0's own choice of the same plug-in in the same slot of the same chain."""

    def setUp(self):
        self.base = project_data(_goldens.path(MENU_BASE))
        self.owner = owner_by_label(self.base, "Audio 1")
        self.first = slot_index_base(self.base)
        self.last = chain(self.base, self.owner)[-1].key - self.first + 1

    def beside(self, out: bytes, key: str, name: str):
        logic = project_data(_goldens.path(key))
        theirs = owner_by_label(logic, "Audio 1")
        self.assertEqual(fields(named(out, self.owner, name).raw), fields(named(logic, theirs, name).raw))
        self.assertEqual(channel_io(out, self.owner), channel_io(logic, theirs))
        self.assertEqual([(r.key, slot_format(r.raw)) for r in chain(out, self.owner)],
                         [(r.key, slot_format(r.raw)) for r in chain(logic, theirs)])
        self.assertEqual(validate_project(out), [])

    def test_each_saves_facts_are_its_slots(self):
        for name, key in (*MENU_LAST.items(), ("Fuzz-Wah", MENU_AHEAD)):
            with self.subTest(key):
                logic, facts = project_data(_goldens.path(key)), _goldens.entry(key)["facts"]
                _cfg, counts, variant, _bus = fields(named(logic, owner_by_label(logic, "Audio 1"), name).raw)
                self.assertEqual((list(counts), variant), (facts["counts"], facts["variant"]))

    def test_in_the_chains_last_slot(self):
        for name, key in MENU_LAST.items():
            with self.subTest(name):
                new = donor(self.base, self.owner, name)
                out, _ = replace_slot(self.base, self.owner, self.last, new,
                                      id_offsets=_offsets(self.base, new, LIBRARY))
                self.beside(out, key, name)

    def test_a_fuzz_wah_in_an_empty_slot_ahead_of_mono_effects(self):
        logic = project_data(_goldens.path(MENU_AHEAD))
        at = named(logic, owner_by_label(logic, "Audio 1"), "Fuzz-Wah").key - slot_index_base(logic) + 1
        self.assertLess(at, self.last)
        out, _ = add_plugin(self.base, self.owner, donor(self.base, self.owner, "Fuzz-Wah").raw, at=at)
        self.beside(out, MENU_AHEAD, "Fuzz-Wah")

    def test_an_evoc_20_filterbank_after_the_chain_counts_as_logics_own(self):
        name = "EVOC 20 Filterbank"
        out, _ = add_plugin(self.base, self.owner, donor(self.base, self.owner, name).raw)
        logic = project_data(_goldens.path(EVOC_SAVE))
        theirs = owner_by_label(logic, "Audio 1")
        self.assertEqual(fields(named(out, self.owner, name).raw), fields(named(logic, theirs, name).raw))
        self.assertEqual(channel_io(out, self.owner), (215, 0, STEREO))
        self.assertEqual(validate_project(out), [])


def type_of(raw: bytes) -> int:
    return find_blocks(raw[HEADER:])[0][1]


def layout(data: bytes, owner: int) -> list[tuple]:
    """Each slot of the chain by where it sits: its distance from the first, its plug-in and its width fields."""
    slots = chain(data, owner)
    return [(r.key - slots[0].key, type_of(r.raw), fields(r.raw)) for r in slots]


@_goldens.needs(KEPT, *RE_SAVED, *(k for pair in RE_SAVED.values() for k in pair if k))
class LogicReSavedTheseWritesTest(unittest.TestCase):
    """Taking the kept Fuzz-Wah out, putting a Limiter in its place, and adding one ahead of it."""

    def edit(self, key: str) -> tuple[bytes, int]:
        data = project_data(_goldens.path(KEPT))
        owner = owner_by_label(data, "Audio 1")
        at = named(data, owner, "Fuzz-Wah").key - slot_index_base(data) + 1
        if "removed" in key:
            return remove_plugin(data, owner, at)[0], owner
        new = donor(data, owner, "Limiter")
        if "to-limiter" in key:
            return replace_slot(data, owner, at, new, id_offsets=_offsets(data, new, LIBRARY))[0], owner
        return add_plugin(data, owner, new.raw, at=4)[0], owner

    def test_the_write_is_the_one_logic_was_given(self):
        for key in RE_SAVED:
            with self.subTest(key):
                out, owner = self.edit(key)
                given = project_data(_goldens.path(key))
                theirs = owner_by_label(given, "Audio 1")
                self.assertEqual(layout(out, owner), layout(given, theirs))
                self.assertEqual(channel_io(out, owner), channel_io(given, theirs))

    def test_logic_saved_it_with_the_chain_and_the_channel_as_written(self):
        for key, (resave, _own) in RE_SAVED.items():
            with self.subTest(key):
                given, saved = project_data(_goldens.path(key)), project_data(_goldens.path(resave))
                a, b = owner_by_label(given, "Audio 1"), owner_by_label(saved, "Audio 1")
                self.assertEqual(layout(saved, b), layout(given, a))
                self.assertEqual(channel_io(saved, b), channel_io(given, a))

    def test_logics_own_edit_reads_the_same(self):
        for key, (_resave, own) in RE_SAVED.items():
            if own is None:
                continue
            with self.subTest(key):
                given, logic = project_data(_goldens.path(key)), project_data(_goldens.path(own))
                a, b = owner_by_label(given, "Audio 1"), owner_by_label(logic, "Audio 1")
                self.assertEqual([row[1:] for row in layout(given, a)], [row[1:] for row in layout(logic, b)])
                self.assertEqual(channel_io(given, a), channel_io(logic, b))
                self.assertEqual(channel_io(logic, b), (211, 0, MONO))


if __name__ == "__main__":
    unittest.main()
