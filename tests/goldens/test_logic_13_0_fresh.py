"""The slot writers' own layout under Logic 13.0 (2026-11-23): each write made with the key range and the slot base
laid out by the writer (`<family>-fresh-ours-13-0`), and Logic 13.0's no-change Save As of it
(`<family>-fresh-ours-resave-13-0-logic`). Logic kept every record of a remove, a replace, a swap and a send removal;
after a clear it regenerated the cleared channel's two Smart Controls archives, and after `tracking-chains` it set one
byte of the new Compressor's slot. Each staged write is the one the writer makes."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import _goldens
from goldens.test_logic_13_0_regions import CHURN, compared, records

from logicxkit.cli import main as logicxkit_main
from logicxkit.logic.services.mixer.mixer import is_channel_count
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.stream.stream import project_records
from logicxkit.logic.services.stream.validate import file_format, validate_project
from logicxkit.logicx import project_data

INSERTS = "inserts-native-all-13-0-logic"
# family -> (input key, argv after the command's project)
WRITES = {
    "remove-plugin-fresh": (INSERTS, ["remove-plugin", "--at", "1", "--channel", "Audio 1"]),
    "replace-plugin-fresh": (INSERTS, ["replace-plugin", "--at", "2", "--plugin", "Limiter", "--channel", "Audio 1"]),
    "swap-plugin-fresh": (INSERTS, ["swap-plugin", "--from", "Gain", "--to", "Limiter", "--no-translate"]),
    "clear-slots-fresh": (INSERTS, ["clear-slots", "--channel", "Audio 1"]),
    "tracking-chains-comp-fresh": ("write-comp2proc-resave-logic-13-0", ["tracking-chains"]),
    "send-remove-fresh": ("send-two-base-3-13-0-logic", ["send", "--remove", "Audio 1"]),
}
OURS = {f: (f"{f}-ours-13-0", f"{f}-ours-resave-13-0-logic") for f in WRITES}
# family -> what `compared` finds between the write and Logic 13.0's re-save of it
KEPT = {
    "remove-plugin-fresh": ([], [], {}),
    "replace-plugin-fresh": ([], [], {}),
    "swap-plugin-fresh": ([], [], {}),
    "send-remove-fresh": ([], [], {}),
    "clear-slots-fresh": ([], [], {(b"UCuA", 0, 7, 0): ("length", 5357, 303), (b"UCuA", 0, 8, 0): ("length", 1392, 907)}),
    "tracking-chains-comp-fresh": ([], [], {(b"UCuA", 1, 5, 0): (204,)}),
}
AFTER_LAUNCH = "remove-plugin-fresh-ours-resave-after-launch-13-0-logic"
TWO_SENDS, TWO_SENDS_13 = "send-two-base-3-logic", "send-two-base-3-13-0-logic"
# family -> (Logic 12.3.1's own save, its slot base, the keyed records the write leaves, the channel objects 13.0 changed)
LOWERED = {
    "send-remove-12": (TWO_SENDS, 3, [(0, 8), (8, 2), (8, 7), (8, 8)], {(b"OCuA", 8, 65535, 0): (80,)}),
    "send-remove-three": ("send-three-base-4-logic", 4, [(0, 8), (9, 2), (9, 7), (9, 8)], {}),
}


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def fresh(family: str) -> bytes:
    """The family's write on its 13.0 input, made by the run through the command's own format gate."""
    key, argv = WRITES[family]
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = logicxkit_main(["logic", argv[0], str(_goldens.path(key)), *argv[1:], "--out", tmp])
        if code != 0:
            raise AssertionError(out.getvalue())
        return project_data(next(Path(tmp).glob("*.logicx")))


@_goldens.needs(*(k for pair in OURS.values() for k in pair))
class LogicKeptTheWritersLayoutTest(unittest.TestCase):
    def test_each_re_save_is_a_valid_2514_project_holding_what_kept_pins(self):
        for family, (ours, logic) in OURS.items():
            with self.subTest(family=family):
                a, b = data(ours), data(logic)
                self.assertEqual((file_format(a), file_format(b), validate_project(a), validate_project(b)), (2514, 2514, [], []))
                self.assertEqual(compared(records(ours), records(logic)), KEPT[family])

    def test_the_staged_write_is_the_one_the_writer_makes(self):
        for family, (ours, _logic) in OURS.items():
            with self.subTest(family=family):
                made = [r for r in project_records(fresh(family)) if r.tag not in CHURN]
                self.assertEqual(compared(made, records(ours)), ([], [], {}))


@_goldens.needs(OURS["remove-plugin-fresh"][0], AFTER_LAUNCH)
class FirstProjectAfterLaunchTest(unittest.TestCase):
    def test_logic_named_the_instrument_channel_untitled_on_the_first_open_after_its_launch(self):
        """The same write, saved as the first project Logic opened after launching: Inst 1's channel object is named
        Untitled and its instrument slot labelled `Untitled.aupreset`. The second re-save of that write shows neither,
        so a first-open save is not held against a writer."""
        only_ours, only_logic, changed = compared(records(OURS["remove-plugin-fresh"][0]), records(AFTER_LAUNCH))
        self.assertEqual((only_ours, only_logic, set(changed)), ([], [], {(b"UCuA", 10, 2, 0), (b"ivnE", 65535, 65535, 15)}))
        slot = next(r.raw for r in project_records(data(AFTER_LAUNCH)) if r.tag == b"UCuA" and (r.owner, r.key) == (10, 2))
        self.assertIn(b"Untitled.aupreset", slot)


@_goldens.needs(TWO_SENDS, TWO_SENDS_13, *(k for f, row in LOWERED.items() for k in (row[0], f"{f}-ours", f"{f}-ours-resave-13-0-logic")))
class LoweredBaseOnA12ProjectTest(unittest.TestCase):
    """`send --remove` on a Logic 12.3.1 save, the slot base lowered from 3 and from 4 to 2, opened and saved by 13.0."""

    def test_logic_13_0_kept_the_lowered_base_and_every_keyed_record(self):
        keyed = lambda d: [(r.owner, r.key) for r in project_records(d) if r.tag == b"UCuA"]     # noqa: E731
        count = lambda d: [r.raw for r in project_records(d) if is_channel_count(r)]              # noqa: E731
        for family, (source, base, left, objects) in LOWERED.items():
            with self.subTest(family=family):
                ours, logic = data(f"{family}-ours"), data(f"{family}-ours-resave-13-0-logic")
                self.assertEqual((file_format(ours), file_format(logic)), (2513, 2514))
                self.assertEqual([slot_index_base(d) for d in (data(source), ours, logic)], [base, 2, 2])
                self.assertEqual((keyed(ours), count(ours)), (left, count(logic)))
                _only_ours, _only_logic, changed = compared(records(f"{family}-ours"), records(f"{family}-ours-resave-13-0-logic"))
                self.assertEqual([k for k in changed if k[0] in (b"UCuA", b"nCuA")], [])
                self.assertEqual({k: v for k, v in changed.items() if k[0] == b"OCuA"}, objects)

    def test_the_staged_write_is_the_one_the_writer_makes(self):
        for family, (source, *_rest) in LOWERED.items():
            with self.subTest(family=family), tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(logicxkit_main(["logic", "send", str(_goldens.path(source)), "--remove", "Audio 1", "--out", tmp]), 0)
                self.assertEqual(project_data(next(Path(tmp).glob("*.logicx"))), data(f"{family}-ours"))

    def test_what_else_differs_is_what_13_0_changes_in_the_project_untouched(self):
        """The record tags that differ are the ones that differ between the two-send input and its own 13.0 re-save;
        the three-send pair, whose input has no such re-save, differs in those less the channel object."""
        tags = lambda a, b: sorted({k[0] for k in compared(records(a), records(b))[2]} - {b"UCuA"})            # noqa: E731
        untouched = tags(TWO_SENDS, TWO_SENDS_13)
        self.assertEqual(tags("send-remove-12-ours", "send-remove-12-ours-resave-13-0-logic"), untouched)
        self.assertEqual(tags("send-remove-three-ours", "send-remove-three-ours-resave-13-0-logic"), [t for t in untouched if t != b"OCuA"])


if __name__ == "__main__":
    unittest.main()
