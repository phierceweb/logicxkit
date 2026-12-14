"""Pro-C 3 in Logic 13.0's own saves: the plug-in at its defaults as Logic inserted it, each
`swap-plugin` write from a dialled Pro-C 2, the Compressor crossing both ways, and Logic's re-save
of every one. A write's Pro-C 3 state is the successor map's conversion of the Pro-C 2 state the
input held, and Logic's re-save keeps it."""

import struct
import unittest

import _goldens

from logicxkit.au.services.aupreset import parse_au_state
from logicxkit.au.services.embed import find_au_plists
from logicxkit.au.services.ffp import parse_ffp
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.insert_lanes import insert_lanes
from logicxkit.logic.services.mixer.transplant import slot_at
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.translate.successor import convert, load_successors
from logicxkit.logic.services.translate.translate import load_maps, map_for, read_settings
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

DEFAULTS = "proc3-defaults-13-0-logic"
SWAPS = ("swap-clean-ours-13-0", "swap-lookahead-ours-13-0", "swap-cuts-mid-ours-13-0", "swap-auto-mid-ours-13-0",
         "swap-tilt-link-ours-13-0", "swap-oversampled-ours-13-0", "swap-lanes-ours", "swap-external-ours",
         "swap-lanes-table-ours-13-0", "swap-lanes-dropped-ours-13-0")
FROM_COMPRESSOR, SET, INTO_COMPRESSOR, OTHER_TRACK = ("from-compressor-ours-13-0", "set-ours-13-0", "into-compressor-ours",
                                                     "other-track-ours-13-0")
LABEL, AT = "Audio 2", 3                                  # where each swap's input holds its Pro-C 2
SUCCESSOR = load_successors([PACKAGED / "translate"])[0]
MAPS = load_maps([PACKAGED / "translate"])
TRAILER_AT = 12 + 4 * 100                                 # past the header and the 100 values


def key(name: str) -> str:
    return f"proc3-{name}"


def resave(name: str) -> str:
    return f"proc3-{name.removesuffix('-13-0')}-resave-13-0-logic"


def slot(data: bytes, label: str = LABEL, at: int = AT) -> bytes:
    return slot_at(data, owner_by_label(data, label), at).raw[HEADER:]


def state(payload: bytes) -> dict:
    return next(pl for _off, pl in find_au_plists(payload) if "manufacturer" in pl)


def values(payload: bytes) -> list[float]:
    return list(parse_ffp(state(payload)["FabFilterPluginState"]).values)


def f32(numbers) -> list[float]:
    return [struct.unpack("<f", struct.pack("<f", v))[0] for v in numbers]


def lanes(data: bytes, label: str = LABEL, at: int = AT) -> dict[int, tuple]:
    return {lane.param_index: tuple((p.tick, p.value) for p in lane.points)
            for lane in insert_lanes(data, owner_by_label(data, label), at)}


@_goldens.needs(DEFAULTS)
class LogicsOwnSlotTest(unittest.TestCase):
    def test_both_widths_hold_the_maps_defaults_and_name_their_track(self):
        data = project_data(_goldens.path(DEFAULTS))
        for label, at in (("Audio 2", 3), ("Audio 1", 1)):
            blob = state(slot(data, label, at))["FabFilterPluginState"]
            with self.subTest(label):
                self.assertEqual(f32(parse_ffp(blob).values), f32(SUCCESSOR.defaults))
                self.assertIn(struct.pack("<I", len(label)) + label.encode(), blob[TRAILER_AT:])


@_goldens.needs(*(key(n) for n in SWAPS), *(resave(n) for n in SWAPS))
class SwapTest(unittest.TestCase):
    def source_pairs(self, name: str) -> dict[int, float]:
        """The Pro-C 2 state the write's input held: the base save's, with the manifest's dial on top."""
        base = project_data(_goldens.path(_goldens.fact(key(name), "input")))
        pairs = dict(parse_au_state(state(slot(base))).param_pairs)
        return {**pairs, **{int(i): float(v) for i, v in _goldens.fact(key(name), "dial").items()}}

    def test_each_write_holds_the_conversion_of_its_inputs_pro_c_2(self):
        styles = set()
        for name in SWAPS:
            pairs = self.source_pairs(name)
            want, _notes = convert(pairs, SUCCESSOR)
            with self.subTest(name):
                self.assertEqual(values(slot(project_data(_goldens.path(key(name))))), f32(want))
            styles.add(pairs[0])
        self.assertEqual(styles, {float(i) for i in range(8)})                         # every Pro-C 2 style is among them

    def test_logic_kept_every_state_byte_for_byte(self):
        for name in SWAPS:
            ours, logic = (project_data(_goldens.path(k)) for k in (key(name), resave(name)))
            with self.subTest(name):
                self.assertEqual(slot(logic), slot(ours))
                self.assertEqual(_goldens.fact(resave(name), "format"), 2514)

    def test_logic_kept_the_lanes_on_the_successors_ids(self):
        moved = {"swap-lanes-ours": {1, 4, 7, 10}, "swap-lanes-table-ours-13-0": {0, 1, 22, 34, 44, 94, 95},
                 "swap-lanes-dropped-ours-13-0": {1, 4}}
        for name in SWAPS:
            ours, logic = (lanes(project_data(_goldens.path(k))) for k in (key(name), resave(name)))
            with self.subTest(name):
                self.assertEqual(set(ours), moved.get(name, set()))
                self.assertEqual(logic, ours)

    def test_indexed_lanes_sit_on_the_values_of_the_same_name(self):
        got = lanes(project_data(_goldens.path(key("swap-lanes-table-ours-13-0"))))
        self.assertEqual([round(v * 13) for _t, v in got[0]], [0, 3, 13])              # Clean, Punch, Pumping
        self.assertEqual([round(v * 5) for _t, v in got[94]], [0, 1, 2])               # Off, 2x, 4x
        self.assertEqual([round(v * 5) for _t, v in got[95]], [5, 0])                  # Maximum 20 ms, then Off


@_goldens.needs(*(key(n) for n in (FROM_COMPRESSOR, SET, INTO_COMPRESSOR, OTHER_TRACK)),
                *(resave(n) for n in (FROM_COMPRESSOR, SET, INTO_COMPRESSOR, OTHER_TRACK)))
class CompressorFamilyTest(unittest.TestCase):
    def settings(self, name: str, at: int) -> tuple[str, dict]:
        payload = slot(project_data(_goldens.path(name)), LABEL, at)
        m = map_for(payload, MAPS)
        return m.plugin, read_settings(payload, m).values

    def test_logics_compressor_crossed_into_pro_c_3_with_its_lanes(self):
        plugin, got = self.settings(key(FROM_COMPRESSOR), 1)
        self.assertEqual((plugin, got["threshold"], got["auto_release"]), ("Pro-C 3", -30.0, True))
        self.assertAlmostEqual(got["ratio"], 2.1, places=3)
        ours, logic = (project_data(_goldens.path(k)) for k in (key(FROM_COMPRESSOR), resave(FROM_COMPRESSOR)))
        self.assertEqual(slot(logic, LABEL, 1), slot(ours, LABEL, 1))
        self.assertEqual(set(lanes(ours, LABEL, 1)), {1, 9})                           # Threshold, Auto Release
        self.assertEqual(lanes(logic, LABEL, 1), lanes(ours, LABEL, 1))

    def test_values_set_into_pro_c_3_came_back_with_the_maximum_raised(self):
        for name in (key(SET), resave(SET)):
            plugin, got = self.settings(name, AT)
            with self.subTest(name):
                self.assertEqual((plugin, got["threshold"], got["lookahead"]), ("Pro-C 3", -30.0, 5.0))
                self.assertAlmostEqual(got["ratio"], 3.0, places=3)
                self.assertAlmostEqual(got["attack"], 10.0, places=3)
                self.assertEqual(values(slot(project_data(_goldens.path(name))))[95], 5.0)      # Maximum 20 ms
        self.assertEqual(slot(project_data(_goldens.path(resave(SET)))), slot(project_data(_goldens.path(key(SET)))))

    def test_pro_c_3_crossed_into_logics_compressor_and_its_ratio_follows_its_lane(self):
        ours, logic = self.settings(key(INTO_COMPRESSOR), AT), self.settings(resave(INTO_COMPRESSOR), AT)
        self.assertEqual((ours[0], logic[0]), ("Compressor", "Compressor"))
        self.assertAlmostEqual(ours[1]["ratio"], 3.1, places=3)
        self.assertAlmostEqual(logic[1]["ratio"], 3.9, places=3)                       # the lane's first point, at the playhead
        self.assertEqual({k: v for k, v in logic[1].items() if k != "ratio"}, {k: v for k, v in ours[1].items() if k != "ratio"})
        data = [project_data(_goldens.path(k)) for k in (key(INTO_COMPRESSOR), resave(INTO_COMPRESSOR))]
        self.assertEqual(set(lanes(data[0])), {0, 1, 2})                               # Threshold, Ratio, Attack
        self.assertEqual(lanes(data[1]), lanes(data[0]))

    def test_logic_renames_the_track_a_moved_slot_names_and_keeps_its_values(self):
        ours, logic = (slot(project_data(_goldens.path(k)), "Audio 1", 8) for k in (key(OTHER_TRACK), resave(OTHER_TRACK)))
        self.assertEqual(values(logic), values(ours))
        named = [state(p)["FabFilterPluginState"][TRAILER_AT:] for p in (ours, logic)]
        self.assertIn(b"Audio 2", named[0])
        self.assertIn(b"Audio 1", named[1])
        self.assertEqual(len(logic), len(ours))


if __name__ == "__main__":
    unittest.main()
