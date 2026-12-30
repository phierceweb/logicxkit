"""`remove_plugin` and `clear_slots` over every combination of chain lengths on the channels of a project, each chain
built by additions and each effect then removed and each chain cleared. The lengths are the test's own, so what it
expects is read from them: the shown-slot count is the longest chain left plus the empty slot, never under two (an
instrument sits in slot 1 and is not counted, `instrument-fx-chromaglow-logic-13-0-1`); the reference moves as far as that
count does; the edited chain keeps its other plug-ins in order on unbroken keys; no other chain changes. The
keys are also the ones the same chains get when built by additions alone, which shows a removal undoes an addition,
not what Logic lays out: the goldens hold that. A clear of an `Inst` channel takes its instrument too, which additions
alone never leave, so that comparison leaves it out. A channel record may keep clear flag words an addition gave it:
their count is held to no fewer than the built project's, and to the records by `flag_errors`."""

import itertools
import unittest
from dataclasses import dataclass

import _goldens
from logicxkit.logic._add_plugin_cmd import _offsets
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.mixer import channel_formats
from logicxkit.logic.services.mixer.plugin_library import find_donor, load_library
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.remove_plugin import clear_slots, remove_plugin
from logicxkit.logic.services.mixer.shown import shown_slots
from logicxkit.logic.services.mixer.slots import is_plugin_slot, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, is_instrument_channel, slot_class_version
from logicxkit.logic.services.stream.keyflags import flag_errors, flag_words
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

DONORS = "inserts-native-all-logic"                 # Audio 1 holds eight different effects
AUDIO = ("Audio 1", "Audio 2", "Output 1-2")
# project -> (its channels, the most effects built on each, the removals and clears that makes)
BASES = {"tracks-two-audio-13-0-logic": (AUDIO, 3, 432), "send-two-base-3-logic": (AUDIO, 2, 135),
         "tracks-instrument-13-0-logic": (("Audio 1", "Inst 1"), 2, 30)}
LEAST, EMPTY = 2, 1


@dataclass
class Layout:
    shown: int
    reference: int
    names: list[list[str]]                           # per channel, in slot order
    slot_keys: list[list[int]]
    keyed: list[list[int]]                           # every keyed plug-in record of the channel
    words: list[int]                                 # the channel record's flag words


def layout(data: bytes, owners: list[int], labels: tuple[str, ...]) -> Layout:
    records, named = project_records(data), slot_payloads(data)
    channel = [max((r.raw for r in records if r.tag == b"OCuA" and r.owner == o), key=len) for o in owners]
    return Layout(shown_slots(data), property_key_base(data),
                  [[ref.name for ref, _p in named if ref.channel == label] for label in labels],
                  [[r.key for r in channel_slots(data, o)] for o in owners],
                  [[r.key for r in records if r.tag == b"UCuA" and r.owner == o] for o in owners],
                  [flag_words(raw[HEADER:]) for raw in channel])


@dataclass
class Case:
    labels: tuple[str, ...]
    lengths: tuple[int, ...]                         # effects per channel: an instrument sits in slot 1 before them
    channel: int
    position: int                                    # the slot removed, 0 for a clear
    first: int
    before: Layout
    after: Layout
    built: Layout                                    # the chains left, built by additions alone
    errors: list[str]

    @property
    def audio_alone(self) -> bool:
        return not any(label.startswith("Inst ") for label in self.labels)

    @property
    def left(self) -> tuple[int, ...]:
        gone = self.lengths[self.channel] if not self.position else 1
        return tuple(n - gone if i == self.channel else n for i, n in enumerate(self.lengths))


def cases(key: str, labels: tuple[str, ...], longest: int) -> list[Case]:
    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    blank = project_data(_goldens.path(key))
    owners, first = [owner_by_label(blank, label) for label in labels], slot_index_base(blank)
    held = [len(channel_slots(blank, o)) for o in owners]
    built = {(0,) * len(labels): blank}

    def build(lengths: tuple[int, ...]) -> bytes:
        if lengths not in built:
            i = max(range(len(lengths)), key=lambda k: lengths[k])
            shorter = build(lengths[:i] + (lengths[i] - 1,) + lengths[i + 1:])
            built[lengths], _ = add_plugin(shorter, owners[i], donors[(lengths[i] - 1 + i) % len(donors)])
        return built[lengths]

    out = []
    for lengths in itertools.product(range(longest + 1), repeat=len(labels)):
        data = build(lengths)
        for i, n in enumerate(lengths):
            for position in [*range(held[i] + 1, held[i] + n + 1), *([0] if n else [])]:
                after = remove_plugin(data, owners[i], position)[0] if position else clear_slots(data, owners[i])[0]
                case = Case(labels, lengths, i, position, first, layout(data, owners, labels), layout(after, owners, labels),
                            None, flag_errors(after) + validate_project(after))
                case.built = layout(build(case.left), owners, labels)
                out.append(case)
    return out


@_goldens.needs(DONORS, *BASES)
class EveryChainCombinationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {key: cases(key, labels, longest) for key, (labels, longest, _n) in BASES.items()}

    def each(self):
        for key, found in self.cases.items():
            for case in found:
                with self.subTest(project=key, lengths=case.lengths, channel=case.labels[case.channel], removed=case.position or "all"):
                    yield case

    def test_every_removal_and_clear_of_every_combination_ran(self):
        self.assertEqual({key: len(found) for key, found in self.cases.items()}, {key: n for key, (_c, _l, n) in BASES.items()})

    def test_the_additions_left_each_project_showing_its_longest_chain_and_an_empty_slot(self):
        for case in self.each():
            self.assertEqual(case.before.shown, max(max(case.lengths) + EMPTY, LEAST))

    def test_the_shown_count_is_the_longest_chain_left_and_an_empty_slot_never_under_two(self):
        for case in self.each():
            self.assertEqual(case.after.shown, max(max(case.left) + EMPTY, LEAST))

    def test_the_reference_keeps_its_distance_from_the_shown_count(self):
        for case in self.each():
            self.assertEqual(case.after.reference - case.after.shown, case.before.reference - case.before.shown)

    def test_the_edited_chain_keeps_its_other_plug_ins_in_order_on_unbroken_keys(self):
        for case in self.each():
            was = case.before.names[case.channel]
            kept = was[:case.position - 1] + was[case.position:] if case.position else []
            self.assertEqual(case.after.names[case.channel], kept)
            self.assertEqual(case.after.slot_keys[case.channel], list(range(case.first, case.first + len(kept))))

    def test_no_other_chain_changes(self):
        for case in self.each():
            for i in (i for i in range(len(case.labels)) if i != case.channel):
                self.assertEqual((case.after.names[i], case.after.slot_keys[i]), (case.before.names[i], case.before.slot_keys[i]))

    def test_a_chain_shortened_leaves_the_keys_additions_alone_give_the_chains_left(self):
        compared = 0
        for case in self.each():
            if case.position or not case.labels[case.channel].startswith("Inst "):
                self.assertEqual((case.after.reference, case.after.keyed), (case.built.reference, case.built.keyed))
                compared += 1
        self.assertEqual(compared, 432 + 135 + 24)

    def test_no_channel_record_holds_fewer_flag_words_than_additions_alone_give(self):
        for case in self.each():
            if case.audio_alone:
                self.assertEqual([got >= built for got, built in zip(case.after.words, case.built.words, strict=True)],
                                 [True] * len(case.labels))

    def test_every_result_is_valid_and_its_flags_match_its_records(self):
        for case in self.each():
            self.assertEqual(case.errors, [])


INST, LOGICS = "tracks-instrument-13-0-logic", "instrument-fx-chromaglow-logic-13-0-1"     # Logic's: Inst 1, its instrument, one effect


@_goldens.needs(DONORS, INST, LOGICS)
class OneEffectAfterAnInstrumentTest(unittest.TestCase):
    def test_an_addition_leaves_the_reference_where_logics_own_save_does(self):
        """Logic's save of an `Inst` channel holding its instrument and one effect shows two slots and keeps the
        reference at 5; an addition of one effect does the same."""
        logic = project_data(_goldens.path(LOGICS))
        source = project_data(_goldens.path(DONORS))
        ours = project_data(_goldens.path(INST))
        owner = owner_by_label(ours, "Inst 1")
        ours, _ = add_plugin(ours, owner, channel_slots(source, owner_by_label(source, "Audio 1"))[0].raw)
        self.assertEqual(len(channel_slots(logic, owner_by_label(logic, "Inst 1"))), len(channel_slots(ours, owner)))
        self.assertEqual((shown_slots(ours), property_key_base(ours)), (shown_slots(logic), property_key_base(logic)))

    def test_a_replacement_of_the_effect_leaves_logics_save_where_it_found_it(self):
        """A replacement is a removal and an addition: on that save it leaves the reference at 5."""
        logic = project_data(_goldens.path(LOGICS))
        owner, libraries = owner_by_label(logic, "Inst 1"), [PACKAGED / "donors"]
        donor = find_donor(load_library(libraries), "Channel EQ", width=channel_formats(logic).get(owner),
                           version=slot_class_version(logic))
        after, _ = replace_slot(logic, owner, 2, donor, id_offsets=_offsets(logic, donor, libraries))
        self.assertEqual((shown_slots(after), property_key_base(after)), (shown_slots(logic), property_key_base(logic)))


REFERENCED = "midi-import-resave-logic"         # a reference at the base; Inst 1 holds its instrument and three effects


@_goldens.needs(DONORS, REFERENCED, *BASES)
class AReplacementLeavesTheRangeTest(unittest.TestCase):
    """No save of Logic's of a replacement moves the range (`addplugin-replace-logic`,
    `replace-plugin-fresh-ours-resave-13-0-logic`)."""

    def replaced(self, key: str, label: str, count: int):
        """(slot, range before, range after) for each effect of a chain of ``count`` built on ``label``."""
        data, source = project_data(_goldens.path(key)), project_data(_goldens.path(DONORS))
        owner, libraries = owner_by_label(data, label), [PACKAGED / "donors"]
        for r in channel_slots(source, owner_by_label(source, "Audio 1"))[:count]:
            data, _ = add_plugin(data, owner, r.raw)
        donor = find_donor(load_library(libraries), "Limiter", width=channel_formats(data).get(owner),
                           version=slot_class_version(data))
        first, before = slot_index_base(data), (shown_slots(data), property_key_base(data))
        for r in channel_slots(data, owner)[-count:]:
            after, _ = replace_slot(data, owner, r.key - first + 1, donor, id_offsets=_offsets(data, donor, libraries))
            yield r.key - first + 1, before, (shown_slots(after), property_key_base(after))

    def test_beside_an_instrument_chain_as_high_under_a_reference(self):
        """Audio 1 built as high as Inst 1's chain holds the shown count alone, and Inst 1 the highest key with it."""
        slots = []
        for slot, before, after in self.replaced(REFERENCED, "Audio 1", 4):
            with self.subTest(slot=slot):
                self.assertEqual(after, before)
            slots.append(slot)
        self.assertEqual(slots, [1, 2, 3, 4])

    def test_on_every_chain_length_of_the_generated_projects(self):
        ran = 0
        for key, (labels, most, _removals) in BASES.items():
            for label, count in itertools.product(labels, range(1, most + 1)):
                for slot, before, after in self.replaced(key, label, count):
                    with self.subTest(key=key, label=label, count=count, slot=slot):
                        self.assertEqual(after, before)
                    ran += 1
        self.assertEqual(ran, 18 + 9 + 6)                  # chains of one to `most` on each channel


# a strip or patch at the reference's key (the first three); a chain longer than the slots shown, which an addition
# raises (the last two)
EVERY_SLOT = ("strip-reference-library-logic", "midi-import-resave-logic", "sessionplayer-track-logic",
              "bypass-ours", "slider-linear-raw")


@_goldens.needs(*EVERY_SLOT)
class AReplacementMovesNoKeyTest(unittest.TestCase):
    def test_every_record_keeps_its_key_and_the_mixer_its_shown_count(self):
        ran, libraries = 0, [PACKAGED / "donors"]
        for key in EVERY_SLOT:
            data = project_data(_goldens.path(key))
            first, base = slot_index_base(data), property_key_base(data)
            before = (shown_slots(data), sorted((r.tag, r.owner, r.key) for r in project_records(data)))
            for owner in sorted({r.owner for r in project_records(data) if is_plugin_slot(r, base, first)}):
                donor = find_donor(load_library(libraries), "Limiter", width=channel_formats(data).get(owner),
                                   version=slot_class_version(data))
                for r in channel_slots(data, owner):
                    slot = r.key - first + 1
                    if slot == 1 and is_instrument_channel(data, owner):
                        continue
                    after, _ = replace_slot(data, owner, slot, donor, id_offsets=_offsets(data, donor, libraries))
                    with self.subTest(key=key, owner=owner, slot=slot):
                        self.assertEqual((shown_slots(after), sorted((r.tag, r.owner, r.key)
                                                                     for r in project_records(after))), before)
                    ran += 1
        self.assertEqual(ran, 21)


if __name__ == "__main__":
    unittest.main()
