"""Logic 13.0.1's own saves of TR5 Stealth Limiter, Ozone 11, Nectar 4 and Neutron 5 on a blank project, this tool's
translating writes from them, and Logic's Save As of each write with its plug-ins read in their Controls views."""

import contextlib
import io
import json
import re
import struct
import tempfile
import unittest
from pathlib import Path

import _goldens
from goldens.test_logic_13_0_regions import compared, records

import logicxkit
from logicxkit.au.services.izotope import chain
from logicxkit.cli import main as logicxkit_main
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.slots import slot_bypassed
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.translate.translate_izotope import izotope_doc
from logicxkit.logicx import project_data

MAPS = Path(logicxkit.__file__).parent / "data" / "translate"

BASES = ("translate-tr5-13-0-1-logic", "translate-ozone-13-0-1-logic", "translate-nectar-13-0-1-logic",
         "translate-nectar-long-13-0-1-logic", "translate-neutron-order-13-0-1-logic")
FAMILIES = ("tr5-limiter", "ozone-limiter", "tr5-chains", "ozone-chains", "nectar-chains", "neutron-chains",
            "nectar-long-chains", "limiter-settings")
PAIRS = {f: (f"translate-{f}-ours-13-0-1", f"translate-{f}-ours-resave-13-0-1-logic") for f in FAMILIES}
OLDER_INPUT = "limiter-settings"            # its input was saved by an earlier Logic: the re-save also catches up
WINDOW_SEEN = 150                           # a slot's byte Logic sets once the plug-in's window has been open
STEPPED = {(40.0, 1), (8000.0, -1)}         # Channel EQ frequencies Logic 13.0.1 re-saved one float32 step up / down
CHANNEL_WORD = 80                           # the channel's word 13.0 sets on a channel with inserts
ABBREVIATED = {"St-Delay": "Stereo Delay", "Multipr": "Multipressor", "Linear EQ": "Linear Phase EQ"}
NUMBER = r"(-?[\d.]+)"


def listing(path: Path, channel: str | None = None) -> list[str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        logicxkit_main(["logic", "settings", str(path), *(["--channel", channel] if channel else [])])
    return [ln.strip() for ln in out.getvalue().splitlines() if ln.strip() and not ln.startswith("      ")]


def family_line(lines: list[str], plugin: str, nth: int = 1) -> str:
    hits = [ln for ln in lines if re.search(rf"slot +\d+ +{re.escape(plugin)} \(", ln)]
    return hits[nth - 1]


def value(text: str) -> float:
    m = re.search(NUMBER, text)
    return float(m.group(1)) * (1000 if "kHz" in text else 1)


def eq_bands(line: str) -> dict[str, tuple[float, float | None, bool]]:
    """Channel EQ's listing as Logic's row names: 'Low Cut' / 'Peak N' / ... -> (Hz, dB or None, on)."""
    out, bells = {}, 0
    for part in line.split(": ", 1)[1].split("; "):
        m = re.match(rf"(low cut|low shelf|bell|high shelf|high cut) {NUMBER} (k?Hz)(?: ([+-][\d.]+) dB)?", part)
        kind, hz, unit, db = m.groups()
        if kind == "bell":
            bells += 1
            kind = f"peak {bells}"
        out[kind.title()] = (float(hz) * (1000 if unit == "kHz" else 1), float(db) if db else None, "(off)" not in part)
    return out


@_goldens.needs(*BASES)
class TheBasesTest(unittest.TestCase):
    def test_each_base_reads_as_its_key_records(self):
        for key in BASES:
            with self.subTest(key):
                facts = _goldens.entry(key)["facts"]
                self.assertEqual(listing(_goldens.path(key), facts["channel"]), facts["settings"])
                docs = [izotope_doc(p) for _r, p in slot_payloads(project_data(_goldens.path(key)))]
                order = [chain(d) for d in docs if d is not None]
                self.assertEqual(order[0] if order else None, facts.get("chain"))

    def test_the_nectar_maps_name_the_shapes_in_the_order_logic_showed(self):
        shapes = _goldens.entry("translate-nectar-13-0-1-logic")["facts"]["shapes_on_screen"]
        for name in ("iZtp_NctZ-eq-0.json", "iZtp_NctZ-eq-1.json"):
            with self.subTest(name):
                held = json.loads((MAPS / name).read_text())
                self.assertEqual(len(held["shapes"]), len(shapes))
                self.assertIn(", ".join(shapes), held["evidence"])


@_goldens.needs(*BASES, *(k for pair in PAIRS.values() for k in pair), "slider-midpoints-resave-logic")
class LogicReSavedEachWriteTest(unittest.TestCase):
    def test_the_command_makes_the_staged_write(self):
        for family, (write, _resave) in PAIRS.items():
            with self.subTest(family), tempfile.TemporaryDirectory() as tmp:
                facts = _goldens.entry(write)["facts"]
                said = io.StringIO()
                with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                    code = logicxkit_main(["logic", *facts["argv"], str(_goldens.path(facts["base"])), "--out", tmp])
                self.assertEqual(code, 0, said.getvalue())
                made = next(Path(tmp).glob("*.logicx"))
                self.assertEqual(listing(made, facts["channel"]), facts["settings"])
                self.assertEqual(listing(_goldens.path(write), facts["channel"]), facts["settings"])

    def test_logic_kept_every_record_it_was_given(self):
        for family, (write, resave) in PAIRS.items():
            with self.subTest(family):
                only_ours, only_logic, changed = compared(records(write), records(resave))
                self.assertEqual(only_ours, [])
                for (tag, _owner, _key, _n), where in changed.items():
                    if family == OLDER_INPUT and tag != b"UCuA":
                        continue
                    if tag == b"OCuA":
                        self.assertEqual(where, (CHANNEL_WORD,))
                        continue
                    self.assertEqual(tag, b"UCuA", (tag, where))
                    self.assertEqual(restated(write, resave, _owner, _key, where), [], (family, _owner, _key, where))
                if family != OLDER_INPUT:
                    self.assertEqual(only_logic, [])

    def test_every_reader_reads_the_write_and_the_re_save_alike(self):
        for family, (write, resave) in PAIRS.items():
            with self.subTest(family):
                a, b = (project_data(_goldens.path(k)) for k in (write, resave))
                self.assertEqual([r.name for r, _p in slot_payloads(a)], [r.name for r, _p in slot_payloads(b)])
                self.assertEqual(bypassed(a), bypassed(b))
                self.assertEqual(listing(_goldens.path(write)), listing(_goldens.path(resave)))

    def test_logic_showed_what_the_listing_reads(self):
        for family, (_write, resave) in PAIRS.items():
            with self.subTest(family):
                facts = _goldens.entry(resave)["facts"]
                lines = listing(_goldens.path(resave), facts["channel"])
                for plugin, rows in facts["shown"].items():
                    if plugin == "strip":
                        names = [r.name for r, _p in slot_payloads(project_data(_goldens.path(resave)))
                                 if r.channel == facts["channel"]]
                        self.assertEqual([ABBREVIATED.get(s, s) for s in rows], names)
                        continue
                    name, _, nth = plugin.partition("@")
                    line = family_line(lines, name, int(nth or 1))
                    if name == "Channel EQ":
                        bands = eq_bands(line)
                        for row, shown in rows.items():
                            band, _, what = row.rpartition(" ")
                            hz, db, on = bands[band.replace(" On/Off", "").title() if what == "On/Off" else band.title()]
                            got = {"Frequency": hz, "Gain": db, "On/Off": float(on)}[what if what != "On/Off" else "On/Off"]
                            self.assertAlmostEqual(got, value(shown), places=1, msg=(row, line))
                        continue
                    for row, shown in rows.items():
                        word = {"Gain": "gain", "Output Level": "ceiling", "Release": "release", "Lookahead": "lookahead",
                                "Threshold": "threshold", "Ratio": "ratio", "Attack": "attack"}[row]
                        m = re.search(rf"\b{word} {NUMBER}", line)
                        self.assertAlmostEqual(float(m.group(1)), value(shown), places=1, msg=(row, line))


def _f(v: float) -> bytes:
    return struct.pack("<f", v)


def _i(v: int) -> bytes:
    return struct.pack("<i", v)


def _steps(v: float, n: int) -> bytes:
    """The float32 ``n`` steps from ``v`` (its bit pattern plus ``n``)."""
    return struct.pack("<I", struct.unpack("<I", _f(v))[0] + n)


class UnexplainedTest(unittest.TestCase):
    def _one(self, a: bytes, b: bytes, window=(0, 0)) -> list[int]:
        x, y = bytearray(160), bytearray(160)
        x[100:104], y[100:104] = a, b
        x[WINDOW_SEEN], y[WINDOW_SEEN] = window
        return unexplained(bytes(x), bytes(y), tuple(i for i in range(160) if x[i] != y[i]))

    def test_the_two_steps_logic_made_and_the_window_byte_pass(self):
        self.assertEqual(self._one(_f(40.0), _steps(40.0, 1)), [])
        self.assertEqual(self._one(_f(8000.0), _steps(8000.0, -1)), [])
        self.assertEqual(self._one(_f(1.0), _f(1.0), window=(0, 255)), [])

    def test_any_other_difference_is_left(self):
        words = [(_f(40.0), _steps(40.0, 2)), (_f(40.0), _steps(40.0, -1)), (_f(8000.0), _steps(8000.0, 1)),
                 (_f(41.0), _steps(41.0, 1)), (_f(7999.0), _steps(7999.0, -1)), (_i(1), _i(2)),
                 (_i(10_000_000), _i(10_000_001)), (_i(0x01010100), _i(0x01010101)), (_f(float("nan")), _f(0.0)),
                 (_f(float("inf")), _steps(float("inf"), -1))]
        for a, b in words:
            self.assertNotEqual(self._one(a, b), [], (a, b))
        self.assertEqual(self._one(_f(1.0), _f(1.0), window=(0, 1)), [WINDOW_SEEN])
        self.assertEqual(self._one(_f(1.0), _f(1.0), window=(255, 0)), [WINDOW_SEEN])
        self.assertEqual(self._one(_f(1.0), _f(1.0), window=(1, 255)), [WINDOW_SEEN])


def bypassed(data: bytes) -> list[tuple[int, int]]:
    return [(r.owner, r.key) for r in project_records(data) if r.tag == b"UCuA" and slot_bypassed(r.raw)]


def restated(write: str, resave: str, owner: int, key: int, where: tuple) -> list[int]:
    """The offsets of a slot record that differ in a way Logic's re-saves are not known to make."""
    def slot(k):
        return next(r.raw[HEADER:] for r in project_records(project_data(_goldens.path(k)))
                    if r.tag == b"UCuA" and r.owner == owner and r.key == key)
    return unexplained(slot(write), slot(resave), where)


def unexplained(a: bytes, b: bytes, where: tuple) -> list[int]:
    """The offsets of ``where`` other than the window byte going 0 to 255 and a word of ``STEPPED``."""
    left = []
    for at in where:
        if at == WINDOW_SEEN and (a[at], b[at]) == (0, 255):
            continue
        word = at - at % 4
        x, y = struct.unpack_from("<I", a, word)[0], struct.unpack_from("<I", b, word)[0]
        if (struct.unpack_from("<f", a, word)[0], y - x) not in STEPPED:
            left.append(at)
    return left


if __name__ == "__main__":
    unittest.main()
