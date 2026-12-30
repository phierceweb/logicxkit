"""The fader of an aux made for a bus. With no spare `Aux` strip Logic 12.3.1 gives a send to an unused bus a new one at 0 dB
(`send-two-base-3-logic` to `send-three-base-4-logic`), and so do `send --add`, `route --output` and the returns `apply-template`
brings up. A spare strip and an aux in use keep the fader they have. An aux made by hand, with no bus, is fully down (Logic 13.0.1,
2026-12-29), on a spare strip as on a new one. Logic 13.0.1 keeps the 0 dB of an aux `send --add` made (2026-12-30). Skips without the public corpus."""

import tempfile
import unittest
from itertools import islice
from pathlib import Path

import _goldens
from _cli import count, data, source, written

from logicxkit.logic.orchestrators.apply_template import with_bus_returns
from logicxkit.logic.orchestrators.ops import Op
from logicxkit.logic.services.arrange.addtrack import add_track
from logicxkit.logic.services.arrange.bus_return import use_bus
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import channels, input_labels
from logicxkit.logic.services.mixer.levels import read_levels, set_levels
from logicxkit.logic.services.mixer.mixer import CHANNEL_BASE_AT, is_mixer_record
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import tolerating

TWO, THREE = "send-two-base-3-logic", "send-three-base-4-logic"   # Logic's own: Audio 1 to Bus 1 and 2, then to Bus 3 too
ONE = "send-bus-1-logic"                                          # Aux 1 in use, Aux 2 spare
WRITTEN, KEPT = "send-third-level-ours-13-0-1", "send-third-level-ours-resave-13-0-1"        # Audio 1 to Bus 3 on a 13.0 save, no `Aux` spare
BLANK, BY_HAND, NONE_LEFT = "tracks-two-audio-13-0-logic", "mixer-d01-aux-by-hand-13-0-1-logic", "mixer-d02-aux-by-hand-none-spare-13-0-1-logic"
SAVES = 40                                                        # of those with no spare aux and an unused bus
UNITY_WORD, IDS = 90 << 24, 48


def owner(raw: bytes, label: str) -> int:
    return next(o for o, c in channels(raw).items() if c.label == label)


def level(raw: bytes, label: str) -> tuple[int, int]:
    read = read_levels(raw)[owner(raw, label)]
    return read["fader"], read["fader_fixed"]


def record(raw: bytes, label: str) -> bytes:
    at = owner(raw, label)
    return next(r.raw[HEADER:] for r in project_records(raw) if is_mixer_record(r) and r.owner == at)


def by_label(raw: bytes) -> dict[str, tuple[int, int]]:
    levels = read_levels(raw)
    return {c.label: (levels[o]["fader_fixed"], levels[o]["pan"]) for o, c in channels(raw).items() if o in levels}


@_goldens.needs(ONE, TWO, THREE)
class NewAuxFaderTest(unittest.TestCase):
    def wrote(self, command: str, *args: str) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            return data(written(self, command, TWO, *args, out=Path(tmp)))

    def test_a_third_sends_aux_is_logics_own_but_for_the_ids_and_the_slot_base(self):
        out, logic = self.wrote("send", "--add", "Audio 1=Bus 3"), data(_goldens.path(THREE))
        self.assertEqual(level(logic, "Aux 3"), (90, UNITY_WORD))
        ours, theirs = record(out, "Aux 3")[:-IDS], record(logic, "Aux 3")[:-IDS]
        self.assertEqual([at for at in range(len(theirs)) if ours[at] != theirs[at]], [CHANNEL_BASE_AT])

    def test_an_outputs_aux_is_at_0_db(self):
        out = self.wrote("route", "--output", "Audio 1=Bus 3")
        self.assertEqual((level(out, "Aux 3"), input_labels(out)[owner(out, "Aux 3")]), ((90, UNITY_WORD), "Bus 3"))

    def test_a_return_a_template_needs_is_at_0_db(self):
        raw = data(_goldens.path(TWO))
        out, done = with_bus_returns(raw, [Op("output", "Audio 1", "", "", args={"use_bus": "Bus 3"})], count(_goldens.path(TWO)))
        self.assertEqual((len(done), level(out, "Aux 3")), (1, (90, UNITY_WORD)))

    def test_a_spare_strip_keeps_the_fader_it_was_left_with(self):
        raw, left = data(_goldens.path(ONE)), 0x4A345678
        raw, _changed = set_levels(raw, {owner(raw, "Aux 2"): {"fader_fixed": left}})
        out, report = use_bus(raw, owner(raw, "Bus 2"), count(_goldens.path(ONE)))
        self.assertEqual((report["aux"], level(out, "Aux 2")), ("Aux 2", (left >> 24, left)))

    def test_an_aux_the_bus_already_feeds_keeps_its_fader(self):
        raw = data(_goldens.path(TWO))
        raw, _changed = set_levels(raw, {owner(raw, "Aux 2"): {"fader": 0}})
        out, report = use_bus(raw, owner(raw, "Bus 2"), count(_goldens.path(TWO)))
        self.assertEqual((report["aux"], level(out, "Aux 2")), (None, (0, 0)))

    def test_an_aux_track_fed_from_an_input_starts_fully_down(self):
        raw, tracks = data(_goldens.path(TWO)), count(_goldens.path(TWO))
        out, report = add_track(raw, name="Room", after=read_tracks(raw, tracks)[0]["object_id"], kind="aux", track_count=tracks)
        self.assertEqual((input_labels(out)[report["owner"]], level(out, "Aux 3")), ("Input 1-2", (0, 0)))


@_goldens.needs(WRITTEN, KEPT)
class ThirdSendKeptTest(unittest.TestCase):
    def test_logic_keeps_the_new_auxs_level_and_the_three_sends(self):
        for key in (_goldens.fact(WRITTEN, "input"), WRITTEN, KEPT):
            raw = data(source(key))
            with self.subTest(key):
                auxes = {c.label: (c.in_use, level(raw, c.label), input_labels(raw).get(o)) for o, c in channels(raw).items() if c.label == "Aux 3"}
                buses = [s.bus for s in sorted(read_sends(raw)[owner(raw, "Audio 1")], key=lambda s: s.key)]
                added = key != _goldens.fact(WRITTEN, "input")
                self.assertEqual(auxes, {"Aux 3": (True, (90, UNITY_WORD), "Bus 3")} if added else {})
                self.assertEqual(buses, [1, 2, 3][:3 if added else 2])


@_goldens.needs(BLANK, BY_HAND, NONE_LEFT)
class AuxByHandTest(unittest.TestCase):
    def test_each_is_fed_from_the_first_inputs_and_fully_down(self):
        seen = {key: {c.label: (c.in_use, level(raw, c.label), input_labels(raw).get(o)) for o, c in channels(raw).items() if c.label.startswith("Aux ")}
                for key in (BLANK, BY_HAND, NONE_LEFT) for raw in [data(_goldens.path(key))]}
        spare, made = (False, (90, UNITY_WORD), None), (True, (0, 0), "Input 1-2")
        self.assertEqual(seen, {BLANK: {"Aux 1": spare, "Aux 2": spare}, BY_HAND: {"Aux 1": made, "Aux 2": spare},
                                NONE_LEFT: {"Aux 1": made, "Aux 2": made, "Aux 3": made}})


def none_spare():
    """(key, project, a bus nothing uses, track count) for each save whose `Aux` strips are all in use."""
    for key, entry in _goldens.manifest().items():
        if not isinstance(entry, dict) or not str(entry.get("path", "")).endswith(".logicx") or (path := _goldens.path(key)) is None:
            continue
        raw = data(path)
        chans, feeds = channels(raw), input_labels(raw)
        auxes = {o: c for o, c in chans.items() if c.label.startswith("Aux ")}
        fed = {feeds.get(o) for o in auxes}
        bus = next((o for o, c in chans.items() if c.label.startswith("Bus ") and c.label not in fed), None)
        if auxes and all(c.in_use for c in auxes.values()) and bus is not None:
            yield key, raw, bus, count(path)


@_goldens.needs(TWO)
class NoneSpareTest(unittest.TestCase):
    def test_a_new_strip_is_at_0_db_and_no_other_level_moves(self):
        ran = 0
        for key, raw, bus, tracks in islice(none_spare(), SAVES):
            with self.subTest(key), tolerating(raw):
                out, report = use_bus(raw, bus, tracks)
                now = by_label(out)
                self.assertEqual(now.pop(report["aux"])[0], UNITY_WORD)
                self.assertEqual(now, by_label(raw))
                ran += 1
        self.assertEqual(ran, SAVES)


if __name__ == "__main__":
    unittest.main()
