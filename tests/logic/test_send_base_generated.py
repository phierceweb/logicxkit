"""`remove_sends` and the slot base over Logic's own saves with one, two and three sends on Audio 1 and a project left
at base 3 with none, each given sends on every choice of Audio 2's three keys and a chain of none or one effect on
both, then the sends taken off each channel that has any. The send keys are the test's own, so what it expects is read
from them: where the base stood one past the most sends any channel carried and the sends left skip no key, it ends
one past the most left, never under two; where it stood anywhere else, or a send is left past a skipped key, it
stays. The stay over a skipped key is the writer's choice, not a measured fact: no save shows what Logic does there,
and all the evidence decides is that no send may be left on a slot's key. Whichever, no send is left on one, the
channel records and the count record follow the base, the reference keeps its distance from it, every slot sits on
unbroken keys from it with its index and plug-in as before, the shown-slot count stays, and the other channel keeps
its sends. Logic's own save shows the move from 3 to 2 (`send-remove-ours-resave-13-0-logic`) and kept written moves
from 3 and from 4 to 2; the move from 4 to 3 has no removal's save behind it, only the rule every save at rest shows
(`test_slot_base_rule.py`)."""

import itertools
import unittest
from dataclasses import dataclass

import _goldens
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.mixer import is_channel_count
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.sends_write import add_send, remove_sends
from logicxkit.logic.services.mixer.shown import shown_slots
from logicxkit.logic.services.mixer.slotkeys import COUNT_BASE_AT, channel_bases
from logicxkit.logic.services.mixer.slots import SLOT_INDEX_AT, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.keyflags import flag_errors
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data

DONORS = "inserts-native-all-logic"
LABELS = ("Audio 1", "Audio 2")
# project -> the sends Audio 1 carries in it
BASES = {"send-bus-1-logic": 1, "send-two-base-3-logic": 2, "send-two-base-3-13-0-logic": 2, "send-three-base-4-logic": 3,
         "send-remove-ours-13-0": 0}
SEND_KEYS, LEAST_BASE = (0, 1, 2), 2
KEY_CHOICES = [keys for n in range(len(SEND_KEYS) + 1) for keys in itertools.combinations(SEND_KEYS, n)]
CHAIN_PAIRS = 4


@dataclass
class State:
    base: int
    channel_bases: dict[int, int]
    count_base: int
    reference: int
    shown: int
    sends: list[tuple[int, ...]]                     # the send keys of each channel of LABELS
    slots: list[list[tuple[int, int, str]]]          # (key, index, plug-in)


def state(data: bytes, owners: list[int]) -> State:
    (count,) = [r.raw for r in project_records(data) if is_channel_count(r)]
    names, sends = slot_payloads(data), read_sends(data)
    return State(slot_index_base(data), channel_bases(data), count[HEADER + COUNT_BASE_AT], property_key_base(data),
                 shown_slots(data), [tuple(sorted(s.key for s in sends.get(o, []))) for o in owners],
                 [[(r.key, r.raw[HEADER + SLOT_INDEX_AT], name) for r, name in
                   zip(channel_slots(data, o), [ref.name for ref, _p in names if ref.channel == label], strict=True)]
                  for o, label in zip(owners, LABELS, strict=True)])


@dataclass
class Case:
    sends: tuple[tuple[int, ...], ...]               # the keys each channel sends on
    chains: tuple[int, int]
    channel: int
    before: State
    after: State
    errors: list[str]

    @property
    def left(self) -> tuple[tuple[int, ...], ...]:
        return tuple(() if i == self.channel else keys for i, keys in enumerate(self.sends))

    @property
    def stood_on_the_rule(self) -> bool:
        return self.before.base == max(max(map(len, self.sends)) + 1, LEAST_BASE)

    @property
    def left_unbroken(self) -> bool:
        return all(keys == SEND_KEYS[:len(keys)] for keys in self.left)

    @property
    def base_for_the_sends_left(self) -> int:
        return max(max(map(len, self.left)) + 1, LEAST_BASE)


def cases(key: str, held: int) -> list[Case]:
    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    saved = project_data(_goldens.path(key))
    owners = [owner_by_label(saved, label) for label in LABELS]
    out = []
    for more, chains in itertools.product(KEY_CHOICES, itertools.product(range(2), repeat=2)):
        data = saved
        for send_key in more:
            data, _ = add_send(data, owner=owners[1], bus=send_key + 1, key=send_key)
        for owner, n in zip(owners, chains, strict=True):
            for k in range(n):
                data, _ = add_plugin(data, owner, donors[k])
        sends = (SEND_KEYS[:held], more)
        for i in (i for i, keys in enumerate(sends) if keys):
            after = remove_sends(data, owner=owners[i])
            out.append(Case(sends, chains, i, state(data, owners), state(after, owners), flag_errors(after) + validate_project(after)))
    return out


@_goldens.needs(DONORS, *BASES)
class EverySendCombinationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {key: cases(key, held) for key, held in BASES.items()}

    def each(self):
        for key, found in self.cases.items():
            for case in found:
                with self.subTest(project=key, sends=case.sends, chains=case.chains, removed_from=LABELS[case.channel]):
                    yield case

    def test_every_removal_ran_on_bases_on_and_off_the_rule_with_and_without_a_gap_or_room_to_fall(self):
        self.assertEqual({key: len(found) for key, found in self.cases.items()},
                         {key: ((len(KEY_CHOICES) if held else 0) + len(KEY_CHOICES) - 1) * CHAIN_PAIRS for key, held in BASES.items()})
        met = {(case.stood_on_the_rule, case.left_unbroken, case.before.base > case.base_for_the_sends_left)
               for found in self.cases.values() for case in found}
        self.assertEqual(met, set(itertools.product((True, False), repeat=3)) - {(False, False, False)})

    def test_a_base_on_the_rule_over_sends_that_skip_no_key_ends_one_past_the_most_left_never_under_two(self):
        moved = set()
        for case in self.each():
            if case.stood_on_the_rule and case.left_unbroken:
                self.assertEqual(case.after.base, case.base_for_the_sends_left)
                moved.add((case.before.base, case.after.base))
        self.assertEqual(moved, {(2, 2), (3, 2), (3, 3), (4, 2), (4, 3), (4, 4)})

    def test_a_base_off_the_rule_or_over_a_send_past_a_skipped_key_stays(self):
        """Over a skipped key the writer leaves the base by choice (`slotkeys.sends_unbroken`): no save decides it."""
        for case in self.each():
            if not (case.stood_on_the_rule and case.left_unbroken):
                self.assertEqual(case.after.base, case.before.base)

    def test_no_send_is_left_on_a_slots_key(self):
        for case in self.each():
            self.assertEqual([k for state in (case.before, case.after) for keys in state.sends for k in keys if k >= state.base], [])

    def test_the_channel_records_and_the_count_record_follow_the_base(self):
        for case in self.each():
            before, after = case.before, case.after
            self.assertEqual((list(before.channel_bases), after.channel_bases), ([before.base], {after.base: before.channel_bases[before.base]}))
            self.assertEqual(after.count_base, after.base if before.count_base == before.base else before.count_base)

    def test_the_reference_keeps_its_distance_and_the_shown_count_stays(self):
        for case in self.each():
            self.assertEqual((case.after.reference - case.after.base, case.after.shown),
                             (case.before.reference - case.before.base, case.before.shown))

    def test_every_slot_sits_on_unbroken_keys_from_the_base_with_its_index_and_plug_in(self):
        for case in self.each():
            for was, now in zip(case.before.slots, case.after.slots, strict=True):
                self.assertEqual([key for key, _i, _n in now], list(range(case.after.base, case.after.base + len(was))))
                self.assertEqual([(i, n) for _k, i, n in now], [(i, n) for _k, i, n in was])

    def test_the_sends_go_from_the_one_channel_alone(self):
        for case in self.each():
            self.assertEqual(tuple(case.after.sends), case.left)

    def test_every_result_is_valid_and_its_flags_match_its_records(self):
        for case in self.each():
            self.assertEqual(case.errors, [])


if __name__ == "__main__":
    unittest.main()
