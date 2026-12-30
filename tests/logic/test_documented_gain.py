"""What `docs/commands.md` says `regions --gain` takes, refuses and lists. The sentence is held here word for word beside
the rule it states, written from the sentence alone. The rule is run over every tenth of its range, through the command
over each way of writing a number and past both ends, and over regions that hold any whole and tenth part."""

import json
import re
import struct
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import _goldens
from _cli import run
from logicxkit.logic._regions_args import _gain
from logicxkit.logic.services.regions.region_params import RegionParams, read_params, with_params
from logicxkit.logic.services.regions.regions import ENTRY

ROOT = Path(__file__).resolve().parents[2]
SENTENCE = ("`--gain` takes a gain from -30 to 30 dB in steps of 0.1, or the one the region already has, and refuses any other "
            "with no copy written; the listing and `--json` give that gain back, and an edit of another parameter leaves it as it is.")
BASE = "regions-a00-base-logic"          # region 2 is audio
FILE = "Alternatives/000/ProjectData"
NUMBERS = ("0", "-0", "+3", "3.0", "3.00", "-7.5", "-0.1", ".5", "30.0", "-30.00")
REFUSED = ("30.1", "-30.1", "31", "-300", "1.25", "-0.05", "29.99", "", "x", "nan", "inf", "-inf", "3 dB", "1_0", "1e1", "5.", "３")


def taken(text: str, has: Decimal) -> bool:
    """The rule: a number, in tenths, inside the range or the region's own."""
    if not re.fullmatch(r"[+-]?(\d+(\.\d+)?|\.\d+)", text, re.ASCII):
        return False
    value = Decimal(text)
    return value * 10 == int(value * 10) and (-30 <= value <= 30 or value == has)


def shown(bundle) -> dict[int, tuple[str, float]]:
    """Each audio region's gain as the listing's line gives it ("" when it gives none) and as `--json` does."""
    code, text = run("regions", bundle)
    code_json, data = run("regions", bundle, "--json")
    assert (code, code_json) == (0, 0), text
    listed = {int(ln.split()[0]): (m.group(1) if (m := re.search(r"gain ([+-][\d.]+) dB", ln)) else "") for ln in text.splitlines()[1:]}
    return {r["number"]: (listed[r["number"]], r["params"]["gain"]) for r in json.loads(data)["audio"]}


@_goldens.needs(BASE)
class DocumentedGainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_the_sentence_is_the_one_in_the_doc(self):
        for doc in ("docs/commands.md", "CHANGELOG.md"):
            self.assertIn(SENTENCE, " ".join((ROOT / doc).read_text().split()), doc)

    def test_every_tenth_of_the_range_is_taken_and_given_back(self):
        """The command's own steps for one region: the flag read, the entry written and read, the line and `--json`."""
        for tenths in range(-300, 301):
            text = f"{Decimal(tenths) / 10}"
            with self.subTest(text):
                self.assertTrue(taken(text, Decimal(0)))
                number, asked = _gain(f"2={text}", "gain")
                got = read_params(with_params(bytes(ENTRY), RegionParams(asked)))
                self.assertEqual((number, str(got), got.as_dict()["gain"]),
                                 (2, f"gain {Decimal(text):+.1f} dB" if tenths else "", float(text)))

    def test_each_way_of_writing_a_number(self):
        for k, text in enumerate((*NUMBERS, *REFUSED)):
            with self.subTest(text):
                self.assertEqual(taken(text, Decimal(0)), text in NUMBERS)
                out = self.out / str(k)
                code, said = run("regions", _goldens.path(BASE), "--gain", f"2={text}", "--out", out)
                self.assertEqual(code, 0 if text in NUMBERS else 1, said)
                if text in NUMBERS:
                    line = f"{Decimal(text):+.1f}" if Decimal(text) else ""
                    self.assertEqual(shown(out / _goldens.path(BASE).name)[2], (line, float(text)))
                else:
                    self.assertIn("gain", said)
                    self.assertFalse((out / _goldens.path(BASE).name).exists())

    def test_a_region_keeps_the_gain_it_has_whatever_that_is(self):
        for whole in range(-128, 128):
            for tenths in range(-16, 16):
                entry = bytearray(ENTRY)
                entry[48], entry[52] = tenths & 0x1F, whole & 0xFF
                has = read_params(bytes(entry))
                self.assertEqual(Decimal(str(has.gain)), Decimal(10 * whole + tenths) / 10)
                other = with_params(bytes(entry), RegionParams(has.gain_tenths, delay=7))
                self.assertEqual((other[48], other[52]), (entry[48], entry[52]))
                self.assertEqual(struct.unpack_from("<i", other, 60)[0], 7)
                again = with_params(bytes(entry), RegionParams(_gain(f"2={has.gain}", "gain")[1]))
                self.assertEqual(again, bytes(entry))

    def test_a_region_whose_gain_is_past_the_range_through_the_command(self):
        made = []
        for k, text in enumerate(("1.1", "2.2")):
            self.assertEqual(run("regions", _goldens.path(BASE), "--gain", f"2={text}", "--out", self.out / str(k))[0], 0)
            made.append((self.out / str(k) / _goldens.path(BASE).name / FILE).read_bytes())
        tenths_at, whole_at = (i for i, (a, b) in enumerate(zip(*made, strict=True)) if a != b)
        song = self.out / "0" / _goldens.path(BASE).name
        for whole, tenths, own, others in ((45, 3, "45.3", ("45.4", "45.2", "-45.3", "31")), (-90, -7, "-90.7", ("-90.6", "-90.8", "90.7")),
                                           (30, 1, "30.1", ("30.2", "-30.1")), (-30, -1, "-30.1", ("-30.2", "30.1"))):
            held = bytearray(made[0])
            held[tenths_at], held[whole_at] = held[tenths_at] & ~0x1F | tenths & 0x1F, whole & 0xFF
            (song / FILE).write_bytes(held)
            said = (f"{Decimal(own):+.1f}", float(own))
            with self.subTest(own):
                self.assertEqual(shown(song)[2], said)
                for k, argv in enumerate((("--gain", f"2={own}"), ("--delay", "2=7"), ("--gain", f"2={own}", "--delay", "2=7"))):
                    out = self.out / f"{own} {k}"
                    self.assertEqual(run("regions", song, *argv, "--out", out)[0], 0)
                    after = (out / song.name / FILE).read_bytes()
                    self.assertEqual((shown(out / song.name)[2], after[tenths_at], after[whole_at]), (said, held[tenths_at], held[whole_at]))
                    self.assertEqual(after == bytes(held), "--delay" not in argv)
                for text in others:
                    code, _ = run("regions", song, "--gain", f"2={text}", "--out", self.out / "refused")
                    self.assertEqual((code, (self.out / "refused" / song.name).exists()), (1, False), text)
                code, _ = run("regions", song, "--gain", "2=5.5", "--out", self.out / f"{own} in")
                self.assertEqual((code, shown(self.out / f"{own} in" / song.name)[2]), (0, ("+5.5", 5.5)))


if __name__ == "__main__":
    unittest.main()
