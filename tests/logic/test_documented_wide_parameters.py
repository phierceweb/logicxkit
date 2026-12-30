"""The sentences `docs/commands.md` and the CHANGELOG state for a parameter numbered past 255 and for the box Logic 13 keeps among
its own settings, held word for word beside the commands run: `automation`, `replace-plugin` and `swap-plugin` on numbers of two
bytes, alone and beside a lane that shares their low byte, and `metronome` by name."""

import shutil
import struct
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import data, refused, run, source, written

from logicxkit.logic.services.regions.automation import read_automation

WIDE = "automation-c22-gain-scale-13-0-1-logic"
METRONOME = "settings-p05-13-0-1-logic"
LOW, HIGH = "43", "555"
OVER = "a parameter index is 0 to 255, not "
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (("docs/commands.md",
              "A parameter numbered past 255 is listed and cleared like any other. `--set` refuses it, and `--keep-automation` "
              "does not carry its lane: `replace-plugin` writes no copy, and `swap-plugin` leaves that slot as it is and exits 1."),
             ("docs/commands.md",
              "`metronome` leaves out Automatically colorize takes, which Logic 13 keeps in its own settings and not in the project."),
             ("CHANGELOG.md",
              "`automation` lists a plug-in parameter numbered past 255 by its own number, where it took it for another "
              "parameter, and setting or clearing that other one leaves its lane alone. `--set` refuses a number past 255. With "
              "`--keep-automation`, `replace-plugin` writes no copy for a slot with such a lane, and `swap-plugin` leaves the slot as "
              "it is and exits 1; both wrote the lane back on the wrong parameter."),
             ("CHANGELOG.md",
              "`metronome` no longer lists, sets or copies Automatically colorize takes, and `apply-template` and `migrate` leave it "
              "as the project has it: Logic 13 keeps that box in its own settings."))


def lanes(project) -> dict[int, list[tuple[int, float]]]:
    return {ln.param_index: [(p.tick, round(p.value, 3)) for p in ln.points] for a in read_automation(data(source(project))) for ln in a.lanes}


class SentencesTest(unittest.TestCase):
    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(sentence, " ".join((ROOT / name).read_text().split()))


class _Out(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def out(self, name: str) -> Path:
        path = self.root / name
        path.mkdir()
        return path


@_goldens.needs(WIDE)
class WideParameterTest(_Out):
    def automation(self, project, flag: str, spec: str, name: str) -> Path:
        return written(self, "automation", project, flag, f"Audio 1:slot 1 {spec}", out=self.out(name))

    def test_each_of_two_lanes_is_set_and_cleared_alone(self):
        wide = lanes(WIDE)[555]
        both = self.automation(WIDE, "--set", f"{LOW}=1@2", "both")
        low = lanes(both)[43]
        self.assertEqual(lanes(both), {43: low, 555: wide})
        self.assertEqual(lanes(self.automation(both, "--clear", LOW, "low")), {555: wide})
        self.assertEqual(lanes(self.automation(both, "--clear", HIGH, "high")), {43: low})
        again = lanes(self.automation(both, "--set", f"{LOW}=0@1,0@3", "again"))
        self.assertEqual((again[555], [v for _t, v in again[43]]), (wide, [0.0, 0.0]))

    def numbered(self, number: int) -> Path:
        """The project with its lane on parameter ``number``."""
        dest = self.out(f"n{number}") / source(WIDE).name
        shutil.copytree(source(WIDE), dest)
        for path in dest.glob("Alternatives/*/ProjectData"):
            raw, head = path.read_bytes(), data(source(WIDE))
            at = next(i for i in range(len(head)) if head[i] == 0x51 and head[i + 1:i + 2] == b"\0" and head[i + 12:i + 14] == struct.pack("<H", 555))
            path.write_bytes(raw[:at + 12] + struct.pack("<H", number) + raw[at + 14:])
        return dest

    def test_every_number_past_255_is_its_own_lane(self):
        for number in (255, 256, 299, 511, 65535):
            with self.subTest(number):
                made = self.numbered(number)
                self.assertEqual(list(lanes(made)), [number])
                self.assertIn(f"parameter {number}", run("automation", made)[1])
                code, said = run("replace-plugin", made, "--channel", "Audio 1", "--at", "1", "--plugin", "Channel EQ", "--keep-automation",
                                 "--out", self.out(f"k{number}"))
                self.assertEqual((code, f"{OVER}{number}" in said), (0, False) if number == 255 else (1, True), said)

    def test_setting_the_wide_one_is_refused(self):
        refused(self, "automation", WIDE, "--set", f"Audio 1:slot 1 {HIGH}=1@2", why=f"{OVER}555", out=self.out("set"))

    def test_keeping_its_lane_under_another_plug_in_is_refused(self):
        refused(self, "replace-plugin", WIDE, "--channel", "Audio 1", "--at", "1", "--plugin", "Channel EQ", "--keep-automation", why=f"{OVER}555",
                out=self.out("keep"))
        code, said = run("replace-plugin", source(WIDE), "--channel", "Audio 1", "--at", "1", "--plugin", "Channel EQ", "--out", self.out("drop"))
        self.assertEqual((code, "1 lane(s) of the old plug-in dropped" in said), (0, True), said)

    def test_a_swap_leaves_that_slot_as_it_is_and_says_so(self):
        out = self.out("swap")
        code, said = run("swap-plugin", source(WIDE), "--from", "Pro-Q 4", "--to", "Channel EQ", "--keep-automation", "--out", out)
        self.assertEqual((code, f"left as it is — {OVER}555" in said), (1, True), said)
        self.assertEqual(lanes(out / source(WIDE).name), lanes(WIDE))


@_goldens.needs(METRONOME)
class LogicsOwnBoxTest(_Out):
    def test_it_is_not_listed_and_not_set(self):
        self.assertNotIn("olorize", run("metronome", source(METRONOME))[1])
        for n, name in enumerate(("Automatically colorize takes", "colorize")):
            refused(self, "metronome", METRONOME, "--set", f"{name}=on", code=2, out=self.out(str(n)),
                    why="Logic 13 keeps Automatically colorize takes in its own settings, not in the project")

    def test_a_name_that_fits_it_and_another_box_sets_neither(self):
        refused(self, "metronome", METRONOME, "--set", "Automatically=on", code=2, out=self.out("two"), why="more than one setting matches")
        dest = written(self, "metronome", METRONOME, "--set", "Automatically erase=on", out=self.out("one"))
        self.assertRegex(run("metronome", dest)[1], r"Automatically erase duplicates +on")


if __name__ == "__main__":
    unittest.main()
