"""Every stock plug-in group as measured (`stockfx-<group>-defaults` and `-spots` in the public
manifest): each plug-in has a packaged donor, each measured one a table that reads both saves
back to the values Logic showed, and only the moved parameters' floats changed. A plug-in is
its block type and variant base together (Tape Delay and Echo share type 147). Skips without
the public corpus."""

import unittest

import _goldens
from logicxkit.logic._binary import find_blocks, read_block_floats
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.slot_width import plugin_variant
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.mixer.plugin_library import load_library
from logicxkit.logic.services.mixer.plugin_params import decode, load_tables, table_for
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

RUNS = tuple((_goldens.staged(k), _goldens.staged(k[:-len("-defaults")] + "-spots")) for k in _goldens.names()
             if k.startswith("stockfx-") and k.endswith("-defaults") and k[:-len("-defaults")] + "-spots" in _goldens.names())
SHORT = {"AdLimit": "Adaptive Limiter", "Multipr": "Multipressor", "Linear EQ": "Linear Phase EQ",
         "Single EQ": "Single Band EQ", "Cnsl EQ": "Vintage Console EQ", "Graph EQ": "Vintage Graphic EQ",
         "Tube EQ": "Vintage Tube EQ", "Tru-Tape": "Tru-Tape Delay", "Delay D": "Delay Designer",
         "Space D": "Space Designer", "St-Delay": "Stereo Delay", "QRS": "Quantec Room Simulator",
         "SmpleDly": "Sample Delay", "McrPhas": "Microphaser", "ModDel": "Modulation Delay",
         "Ringshift": "Ringshifter", "ScanVib": "Scanner Vibrato", "ClipDist": "Clip Distortion",
         "Dist II": "Distortion II", "PhaseDist": "Phase Distortion", "EVOC FB": "EVOC 20 Filterbank",
         "SpecGate": "Spectral Gate", "Rotor": "Rotor Cabinet", "Amp": "Amp Designer",
         "Bass Amp": "Bass Amp Designer", "PitchCor": "Pitch Correction", "PShft": "Pitch Shifter",
         "VocalTrf": "Vocal Transformer", "DirMix": "Direction Mixer", "Spread": "Stereo Spread",
         "BPM": "BPM Counter", "Correlatio": "Correlation Meter", "Level Mtr": "Level Meter",
         "Loudness": "Loudness Meter", "TestOsc": "Test Oscillator", "Beat Break": "Beat Breaker",
         "Binaural": "Binaural Post-Processing"}


def _blocks(data: bytes, label: str) -> list[tuple[int, list[float], int | None]]:
    """Logic's own plug-ins on the strip, in slot order, as (type, floats, variant base); a
    third-party slot (no float block) is not one of the group."""
    out = []
    for r in channel_slots(data, owner_by_label(data, label)):
        payload = r.raw[HEADER:]
        blocks = find_blocks(payload)
        if not blocks:
            continue
        idx, type_id, n = blocks[0]
        out.append((type_id, list(read_block_floats(payload, idx, n)), plugin_variant(payload)))
    return out


def _close(a, b) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= max(0.011, abs(b) * 0.002)


@_goldens.needs(*(k for run in RUNS for k in run))
class StockGroupsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = load_tables([PACKAGED / "logic"])
        cls.donors = {(d.type_id, plugin_variant(d.raw[HEADER:]))
                      for d in load_library([PACKAGED / "donors"]) if d.kind == "native"}

    def _run(self, defaults: str, spots: str):
        types = _goldens.entry(defaults)["facts"]["types"]
        moved = {SHORT.get(k, k): v for k, v in _goldens.entry(spots)["facts"]["moved"].items()}
        label = _goldens.entry(defaults)["facts"]["channel"]
        before = dict(zip(types, _blocks(project_data(_goldens.path(defaults)), label), strict=True))
        after = dict(zip(types, _blocks(project_data(_goldens.path(spots)), label), strict=True))
        return types, moved, before, after

    def _table(self, before, name):
        return table_for(self.tables, before[name][0], before[name][2])

    def test_there_are_groups(self):
        self.assertTrue(RUNS)

    def test_every_plug_in_has_a_packaged_donor_and_every_measured_one_a_table(self):
        for defaults, spots in RUNS:
            types, moved, before, _a = self._run(defaults, spots)
            for name, type_id in types.items():
                with self.subTest(f"{defaults} {name}"):
                    self.assertEqual(before[name][0], type_id)
                    self.assertIn((type_id, before[name][2]), self.donors)
                    if name in moved:
                        table = self._table(before, name)
                        self.assertIsNotNone(table, f"no table for {name} (type {type_id}, variant {before[name][2]})")
                        self.assertEqual(table.name, name)

    def test_the_tables_read_both_saves_back_to_what_logic_showed(self):
        for defaults, spots in RUNS:
            types, moved, before, after = self._run(defaults, spots)
            for name in moved:
                table = self._table(before, name)
                by_value = {p.name for p in table.params if getattr(p, "evidence", "value") == "value"}
                for param, values in moved[name].items():
                    if param not in by_value:          # matched by order: the float is not the display
                        continue
                    with self.subTest(f"{spots} {name} {param}"):
                        d0, d1 = decode(table, before[name][1]), decode(table, after[name][1])
                        for got, want in ((d0[param], values["before"]), (d1[param], values["after"])):
                            if not isinstance(want, (int, float)):
                                continue                # the view showed a word there ("Auto"), not the number
                            got = {"Off": 0.0, "On": 1.0}.get(got, got)
                            self.assertTrue(_close(got, want), f"{param}: {got!r} vs {want!r}")

    def test_every_moved_parameter_changed_and_no_unmoved_one_did(self):
        """Floats the table does not name may change too (a synced time re-expressed, a
        parameter left unmapped as ambiguous); a named one changes only when its row was moved."""
        for defaults, spots in RUNS:
            types, moved, before, after = self._run(defaults, spots)
            for name in moved:
                with self.subTest(f"{spots} {name}"):
                    changed = {i for i, (a, b) in enumerate(zip(before[name][1], after[name][1], strict=True)) if a != b}
                    params = self._table(before, name).params
                    self.assertTrue({p.index for p in params if p.name in moved[name]} <= changed)
                    self.assertFalse({p.index for p in params if p.name not in moved[name]} & changed)


@_goldens.needs("stockfx-dist-defaults-13-0", "stockfx-dist-spots-13-0")
class AutoFilterRowsTest(unittest.TestCase):
    """Three AutoFilter rows placed by a Controls read of the spots save: the floats read back as
    the view showed them on both saves."""

    def test_dry_signal_stereo_spread_and_lfo_rate(self):
        tables = load_tables([PACKAGED / "logic"])
        moved = _goldens.entry("stockfx-dist-spots-13-0")["facts"]["moved"]["AutoFilter"]
        label = _goldens.entry("stockfx-dist-defaults-13-0")["facts"]["channel"]
        saves = {"before": _goldens.path("stockfx-dist-defaults-13-0"), "after": _goldens.path("stockfx-dist-spots-13-0")}
        for when, path in saves.items():
            type_id, floats, variant = next(b for b in _blocks(project_data(path), label) if b[0] == 162)
            values = decode(table_for(tables, type_id, variant), floats)
            for name, word in (("Dry Signal", 28), ("Stereo Spread", 31), ("LFO Rate", 32)):
                want = moved[name][when]
                if not isinstance(want, (int, float)):           # the defaults showed LFO Rate synced, no Hz to read
                    continue
                with self.subTest(when, row=name):
                    self.assertTrue(_close(values[name], want), (values[name], want))
                    self.assertTrue(_close(floats[word], want))


if __name__ == "__main__":
    unittest.main()
