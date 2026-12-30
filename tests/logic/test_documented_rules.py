"""The rules `docs/commands.md` and the CHANGELOG state for when `remove-plugin` and `clear-slots` move the slot range
and when `send --remove` moves the slot base. Each sentence is held here word for word beside the rule it states,
written from the sentence alone, and the rule is run against the writers over every kind of project the sentence
speaks of: audio channels alone, an `Inst` channel with and without effects, its instrument removed, a full chain of
fifteen, a MIDI effect, a project showing more or fewer slots than its chains need, a record holding the key another
would take or one that would come down under the first slot's, Logic 12 and 13.0 projects, sends on every choice of
keys. A sentence edited without its rule here fails the first test; a rule that is not what the writers do fails the
others. The rule for a chain that grows is in `test_documented_growth.py`."""

import itertools
import re
import struct
import unittest
from dataclasses import dataclass
from pathlib import Path

import _goldens
from _records import proj, rec
from logic.test_remove_plugin_range import project as synthetic
from logic.test_transplant_ids import mono_chan, native, ref
from logic.test_send_base_generated import BASES as SEND_BASES, cases as send_cases
from logicxkit.logic._capability import LOGIC_13_0
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.remove_plugin import clear_slots, remove_plugin
from logicxkit.logic.services.mixer.shown import show_slots, shown_slots
from logicxkit.logic.services.mixer.slot_identity import KIND_AT, MIDI_KIND
from logicxkit.logic.services.mixer.slots import archive_index, is_plugin_slot, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import FORMAT_AT, MEASURED_FORMAT, file_format
from logicxkit.logicx import project_data

ROOT = Path(__file__).resolve().parents[2]
RANGE = [("docs/commands.md",
          "Afterwards the mixer shows one empty slot past the longest chain of effects left (an `Inst` channel's "
          "instrument is not counted; two slots at least, fifteen at most), and on every channel the reference and "
          "the archives come down by as many keys as it shows fewer slots — by none when that count is unchanged — "
          "as they do after `clear-slots`. The mixer shows what it showed, and the range stays where it is, when a "
          "channel carries a MIDI effect, when the mixer did not show that count before the removal, or when a record "
          "on its way down would land on a key its channel already uses or under the first slot's key."),
         ("CHANGELOG.md",
          "bring the slot key range down as Logic's save does when a removal leaves the mixer fewer slots to show — "
          "the shown-slot count and the reference's place — except on the projects `docs/commands.md` says keep their "
          "range.")]
BASE = [("docs/commands.md",
         "`--remove CHANNEL` drops every send on it — and when the project's slots start one key past the most sends "
         "any channel carried, moves every slot and property key down to one past the most left, never under key 2; "
         "a project whose slots start anywhere else, or one left with a send past a key it skips, keeps its keys"),
        ("CHANGELOG.md", "`send --remove` lowers the slot base when the sends that raised it are gone and the sends left "
                         "skip no key")]
LEAST_SHOWN, MOST_SHOWN, LEAST_BASE = 2, 15, 2
DONORS = "inserts-native-all-logic"
GENERATED = {"tracks-two-audio-logic": ("Audio 1", "Audio 2"), "tracks-instrument-logic": ("Audio 1", "Inst 1"),
             "tracks-two-audio-13-0-logic": ("Audio 1", "Audio 2"), "tracks-instrument-13-0-logic": ("Audio 1", "Inst 1")}
FIFTEEN, MIDI, OFF_RULE = "stockfx-dist-mono-13-0", "instrument-fx-two-midi-two-audio-resave-logic-13-0-1", "strip-reference-reset-logic"
SHOWING_MORE = "addtrack-order-logic"                  # Logic 12: nine slots shown, no chain


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# ---- the range rule, as the sentence states it

@dataclass(frozen=True)
class Layout:
    shown: int
    reference: int
    archives: tuple[tuple[int, int], ...]
    midi: bool                       # a channel carries a MIDI effect
    wanted: int                      # one empty slot past the longest chain of effects, two at least, fifteen at most


def layout(data: bytes) -> Layout:
    first, reference = slot_index_base(data), property_key_base(data)
    labels = {o: c.label for o, c in channels(data).items()}
    last: dict[int, int] = {}
    midi = False
    for r in project_records(data):
        if r.owner in labels and is_plugin_slot(r, reference, first):
            last[r.owner] = max(last.get(r.owner, 0), r.key - first + 1)
        if r.tag == b"UCuA" and first <= r.key < reference and len(r.raw) - HEADER > KIND_AT + 2 \
                and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND:
            midi = True
    longest = max((n - 1 if labels[o].startswith("Inst ") else n for o, n in last.items()), default=0)
    return Layout(shown_slots(data), reference,
                  tuple(sorted((r.owner, r.key) for r in project_records(data) if r.tag == b"UCuA" and archive_index(r.raw))),
                  midi, min(max(longest + 1, LEAST_SHOWN), MOST_SHOWN))


@dataclass
class RangeCase:
    name: str
    before: Layout
    after: Layout
    collides: bool                   # by construction: a record holds the key one coming down would take
    fmt: int


def kind(case: RangeCase) -> str:
    b, by = case.before, case.before.shown - case.after.wanted
    if b.midi:
        return "midi"
    if b.shown != b.wanted:
        return "off the count"
    if case.collides:
        return "held key"
    return {0: "none at 15" if b.shown == MOST_SHOWN else "none", 1: "one"}.get(by, "more")


def range_rule(case: RangeCase) -> tuple[int, int, tuple[tuple[int, int], ...]]:
    """(shown slots, the reference's key, the archives' keys) the sentence says the removal leaves."""
    b = case.before
    if b.midi or b.shown != b.wanted or case.collides:
        return b.shown, b.reference, b.archives
    by = b.shown - case.after.wanted
    return b.shown - by, b.reference - by, tuple((owner, key - by) for owner, key in b.archives)


def with_format(data: bytes, fmt: int) -> bytes:
    return data[:FORMAT_AT] + struct.pack("<H", fmt) + data[FORMAT_AT + 2:]


def range_cases() -> list[RangeCase]:
    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    out = []

    def case(name: str, before: bytes, after: bytes, collides: bool = False) -> None:
        out.append(RangeCase(name, layout(before), layout(after), collides, file_format(before)))

    def every_removal(name: str, data: bytes, owner: int) -> None:
        first = slot_index_base(data)
        for at in sorted(r.key - first + 1 for r in channel_slots(data, owner)):
            case(f"{name} at {at}", data, remove_plugin(data, owner, at)[0])
        if channel_slots(data, owner):
            case(f"{name} cleared", data, clear_slots(data, owner)[0])

    for key, labels in GENERATED.items():
        blank = project_data(_goldens.path(key))
        owners = [owner_by_label(blank, label) for label in labels]
        for lengths in [*itertools.product(range(3), repeat=len(labels)), (3,) + (0,) * (len(labels) - 1)]:
            data = blank
            for owner, n in zip(owners, lengths, strict=True):
                for k in range(n):
                    data, _ = add_plugin(data, owner, donors[k])
            for owner, label in zip(owners, labels, strict=True):
                every_removal(f"{key} {lengths} {label}", data, owner)
    full = project_data(_goldens.path(FIFTEEN))
    owner = owner_by_label(full, "Audio 1")
    for at in (1, 15):
        case(f"{FIFTEEN} at {at}", full, remove_plugin(full, owner, at)[0])
    case(f"{FIFTEEN} cleared", full, clear_slots(full, owner)[0])
    every_removal(MIDI, project_data(_goldens.path(MIDI)), owner_by_label(project_data(_goldens.path(MIDI)), "Inst 1"))
    off = project_data(_goldens.path(OFF_RULE))
    every_removal(OFF_RULE, off, next(r.owner for r in project_records(off) if channel_slots(off, r.owner)))
    for header, fmt in (("", MEASURED_FORMAT), (", 13.0's header", LOGIC_13_0)):
        plain = with_format(synthetic(), fmt)
        held = with_format(synthetic(*[rec(b"UCuA", 3, key, bytes(200), 5) for key in (7, 8)]), fmt)
        case(f"synthetic at 3{header}", plain, remove_plugin(plain, 3, 3)[0])
        case(f"synthetic at 3, key 7 held{header}", held, remove_plugin(held, 3, 3)[0], collides=True)
        # owner 3's three slots on keys 4..6 under a reference at 7; clearing them drops the count by two, which
        # would take owner 5's record at key 5 under the first slot's key
        three = [native(3, 4 + k, k + 1) for k in range(3)]
        low = with_format(show_slots(proj(mono_chan(3, "Audio 3"), *three, ref(3, 7), mono_chan(5, "Audio 5"),
                                          native(5, 4, 50), rec(b"UCuA", 5, 5, bytes(200), 5), ref(5, 7)), 4), fmt)
        case(f"synthetic cleared, a record over the first slot's key{header}", low, clear_slots(low, 3)[0],
             collides=True)
    for key in ("tracks-two-audio-logic", "tracks-two-audio-13-0-logic"):
        fewer = project_data(_goldens.path(key))
        owner = owner_by_label(fewer, "Audio 1")
        for k in range(4):
            fewer, _ = add_plugin(fewer, owner, donors[k])
        fewer = show_slots(fewer, shown_slots(fewer) - 2, lower=True)
        case(f"{key} showing fewer slots than its chains need, cleared", fewer, clear_slots(fewer, owner)[0])
    more = project_data(_goldens.path(SHOWING_MORE))
    owner = owner_by_label(more, "Audio 1")
    for k in range(2):
        more, _ = add_plugin(more, owner, donors[k])
        every_removal(f"{SHOWING_MORE} showing more slots than its chains need, {k + 1} on Audio 1", more, owner)
    return out


# ---- the base rule, as the sentence states it

def base_rule(case) -> int:
    """The slot base the sentence says `send --remove` leaves: from the base and the send keys alone."""
    most = max(max(len(keys) for keys in case.sends), 0)
    left = [() if i == case.channel else keys for i, keys in enumerate(case.sends)]
    unbroken = all(tuple(keys) == tuple(range(len(keys))) for keys in left)
    if case.before.base == max(most + 1, LEAST_BASE) and unbroken:
        return max(max(len(keys) for keys in left) + 1, LEAST_BASE)
    return case.before.base


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_stands_in_its_document_word_for_word(self):
        for path, sentence in RANGE + BASE:
            with self.subTest(path=path, sentence=sentence[:40]):
                self.assertIn(flat(sentence), flat((ROOT / path).read_text()))


@_goldens.needs(DONORS, *GENERATED, FIFTEEN, MIDI, OFF_RULE, SHOWING_MORE)
class TheRangeIsWhatTheSentenceSaysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = range_cases()

    def test_every_removal_and_clear_leaves_what_the_sentence_says(self):
        for case in self.cases:
            with self.subTest(case.name):
                self.assertEqual((case.after.shown, case.after.reference, case.after.archives), range_rule(case))

    def test_each_kind_of_project_the_sentence_speaks_of_is_met(self):
        """Down by one, down by more, down by none at either limit, and kept for each of the three reasons; down by
        none, one and more, and kept off the count showing more slots and fewer, on a Logic 12 project and a 13.0 one
        alike. The MIDI effect and the full chain are met on Logic 12 projects alone, the held keys on synthetic ones under
        either header."""
        self.assertEqual({kind(c) for c in self.cases},
                         {"midi", "off the count", "held key", "none at 15", "none", "one", "more"})
        for fmt in (MEASURED_FORMAT, LOGIC_13_0):
            with self.subTest(format=fmt):
                own = [c for c in self.cases if c.fmt == fmt]
                self.assertLessEqual({"none", "one", "more", "off the count"}, {kind(c) for c in own})
                self.assertTrue(any(c.before.shown > c.before.wanted for c in own))
                self.assertTrue(any(c.before.shown < c.before.wanted for c in own))
                self.assertIn("held key", {kind(c) for c in own})
        self.assertTrue(any("first slot" in c.name and c.collides for c in self.cases))
        self.assertTrue(any(c.name.startswith("tracks-instrument") and "Inst 1" in c.name
                            and c.before.shown > c.after.shown for c in self.cases))


@_goldens.needs(DONORS, *SEND_BASES)
class TheBaseIsWhatTheSentenceSaysTest(unittest.TestCase):
    def test_every_removal_leaves_the_base_the_sentence_says(self):
        moves = set()
        for key, held in SEND_BASES.items():
            for case in send_cases(key, held):
                with self.subTest(project=key, sends=case.sends, chains=case.chains, removed_from=case.channel):
                    self.assertEqual(case.after.base, base_rule(case))
                moves.add((case.before.base, case.after.base))
        self.assertEqual(sorted(moves), [(2, 2), (3, 2), (3, 3), (4, 2), (4, 3), (4, 4)])


if __name__ == "__main__":
    unittest.main()
