"""Three projects written on a Logic 13.0 save (format 2514): two sends beside a plug-in, the third send that moves the slots
from key 2 to key 4, and a summing stack. What each holds is its manifest facts; the writes are made again here and held to them.
Logic 13.0.1 opened the third send and the summing stack with no alert and saved each (2026-12-23, one open each): its save
pairs with ours record for record and holds the same strips, sends, slots, stacks and rows."""

import tempfile
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _cli import count, data, written

from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.arrange.stacks import read_stacks, read_tracks
from logicxkit.logic.services.mixer.binding import channels, input_labels, output_labels
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.mixer import is_channel_count
from logicxkit.logic.services.mixer.slotkeys import COUNT_BASE_AT, channel_bases
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.keyflags import flag_errors
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import file_format, validate_project

FLAT, TWO, THIRD, SUMMING = "tracks-two-audio-13-0-logic", "send-two-eq-ours-13-0", "send-third-ours-13-0", "stack-summing-ours-13-0"
RUNS = {TWO: [("add-plugin", "--plugin", "Channel EQ", "--channel", "Audio 1"), ("send", "--add", "Audio 1=Bus 1"), ("send", "--add", "Audio 1=Bus 2")],
        THIRD: [("send", "--add", "Audio 1=Bus 3")],
        SUMMING: [("stack-create", "--summing", "--name", "Drums", "--track", "Audio 1", "--track", "Audio 2")]}
RESAVED = {THIRD: "send-third-ours-resave-13-0-1", SUMMING: "stack-summing-ours-resave-13-0-1"}
CHURN = {b"gnoS", b"qeSM", b"qSvE", b"lESU"}        # rewritten by every Logic save, a sequence's number and name with them
# Where Logic's save differs from ours outside those. A track row's id (+24, 16 bytes) and a `UCuA` record's last 16 bytes are
# minted afresh; the rest is single bytes: the strip's +80 and +81, the environment's +63, a row's flags at +2 and +43.
ROW_ID, STAMP = set(range(24, 40)), 16
BYTES = {b"OCuA": {80, 81}, b"ivnE": {63}, b"karT": {2, 43} | ROW_ID}
REWRITTEN = {THIRD: {b"OCuA": 2, b"UCuA": 2, b"ivnE": 1, b"karT": 3}, SUMMING: {b"OCuA": 1, b"UCuA": 2, b"karT": 2}}
ON_THE_STRIP = {THIRD: [(b"OCuA", [81])], SUMMING: []}      # of those, the records of the strip written to


def held(d: bytes, rows: int) -> dict:
    """What a project holds, under the facts' names."""
    labels, owner = {o: c.label for o, c in channels(d).items()}, owner_by_label(d, "Audio 1")
    outputs, inputs = output_labels(d), input_labels(d)
    names = {r["key"]: r["name"] for r in read_tracks(d, rows)}
    (copy,) = [r.raw[HEADER + COUNT_BASE_AT] for r in project_records(d) if is_channel_count(r)]
    stacks = read_stacks(d, rows)
    out = {"format": file_format(d), "tracks": rows, "bases": (slot_index_base(d), sorted(channel_bases(d)), copy),
           "sends": [s.bus for s in sorted(read_sends(d).get(owner, []), key=lambda s: s.key)],
           "slots": [[ref.name, r.key] for r, (ref, _p) in
                     zip(channel_slots(d, owner), [p for p in slot_payloads(d) if p[0].channel == "Audio 1"], strict=True)],
           "stacks": [[s.name, s.kind, labels[s.owner], [names[key] for key, _n in s.members]] for s in stacks],
           "rows": [[r["name"], r["label"]] for r in read_tracks(d, rows)][:rows]}
    return out | {"outputs": {labels[o]: v for o, v in outputs.items() if o in labels}, "input_of": {labels[o]: v for o, v in inputs.items() if o in labels}}


def shape(d: bytes) -> list[tuple]:
    return [(r.tag,) if r.tag in CHURN else (r.tag, r.owner, r.key, len(r.raw)) for r in project_records(d)]


def rewritten(ours: bytes, logic: bytes) -> list[tuple]:
    """(record, the payload offsets that differ) for each record outside the churn that is not byte for byte ours."""
    pairs = zip(project_records(ours), project_records(logic), strict=True)
    return [(x, [n - HEADER for n in range(len(x.raw)) if x.raw[n] != y.raw[n]]) for x, y in pairs if x.tag not in CHURN and x.raw != y.raw]


def outside_the_kinds(record, offsets: list[int]) -> list[int]:
    if record.tag == b"UCuA":
        return [n for n in offsets if n < len(record.raw) - HEADER - STAMP]
    return sorted(set(offsets) - BYTES.get(record.tag, set()))


@_goldens.needs(*RESAVED, *RESAVED.values())
class LogicsSaveOfOursTest(unittest.TestCase):
    def test_it_keeps_every_record_and_what_the_project_holds(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                self.assertEqual(shape(data(logic)), shape(data(ours)))
                self.assertEqual(held(data(logic), count(logic)), held(data(ours), count(ours)))
                self.assertEqual((validate_project(data(logic)), flag_errors(data(logic))), ([], []))
                self.assertEqual([r["name"] for r in read_tracks(data(logic), count(logic))], _goldens.fact(logic, "track_names"))

    def test_what_it_rewrote_is_ids_and_single_bytes(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                changed = rewritten(data(ours), data(logic))
                self.assertEqual(Counter(r.tag for r, _at in changed), REWRITTEN[ours])
                self.assertEqual([(r.tag, r.key, outside_the_kinds(r, at)) for r, at in changed if outside_the_kinds(r, at)], [])

    def test_the_strip_written_to_is_ours_but_for_one_byte(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                strip = owner_by_label(data(ours), "Audio 1")
                self.assertEqual([(r.tag, at) for r, at in rewritten(data(ours), data(logic)) if r.owner == strip], ON_THE_STRIP[ours])


@_goldens.needs(FLAT, TWO, THIRD, SUMMING)
class WrittenOn130Test(unittest.TestCase):
    def check(self, key: str, d: bytes, rows: int):
        got, facts = held(d, rows), _goldens.manifest()[key]["facts"]
        for fact in ("format", "tracks", "sends", "slots", "stacks", "rows"):
            if fact in facts:
                self.assertEqual(got[fact], facts[fact], fact)
        for fact in ("outputs", "input_of"):
            self.assertEqual({k: got[fact].get(k) for k in facts.get(fact, {})}, facts.get(fact, {}), fact)
        if "base" in facts:
            self.assertEqual(got["bases"], (facts["base"], [facts["base"]], facts["base"]))
        self.assertEqual((validate_project(d), flag_errors(d)), ([], []))

    def test_each_holds_its_facts(self):
        for key in RUNS:
            with self.subTest(key):
                self.check(key, data(key), count(key))

    def test_the_commands_write_them_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            for key, steps in RUNS.items():
                made = _goldens.path(_goldens.fact(key, "input"))
                for n, (command, *argv) in enumerate(steps):
                    made = written(self, command, made, *argv, out=Path(tmp) / key / str(n))
                with self.subTest(key):
                    self.check(key, data(made), count(made))
                    self.assertEqual([(r.tag, r.owner, r.key, len(r.raw)) for r in project_records(data(made))],
                                     [(r.tag, r.owner, r.key, len(r.raw)) for r in project_records(data(key))])


if __name__ == "__main__":
    unittest.main()
