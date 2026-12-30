"""What a staged pair of ours and Logic's save proves rests on the write having changed something: every project this tool wrote on a
Logic 13 save names the save it was made from, and differs from it. And a track moved into a folder stack it was not in, which
Logic 13.0.1 kept (2026-12-28)."""

import json
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import count, data, written
from goldens.test_logic_13_0_regions import CHURN, compared, records

from logicxkit.logic.services.arrange.stacks import read_stacks, read_tracks
from logicxkit.logic.services.stream.stream import project_records

NOT_OURS = {"slider-lanes-ours-13-0-1"}                   # Logic's save of a copy written on Logic 12
START, OURS, LOGIC = "stacks-move-out-ours-resave-13-0-logic", "stacks-move-in-ours-13-0-1", "stacks-move-in-ours-resave-13-0-1"
MARKED_ROW = {(b"karT", 65535, 3, 0): (43,)}              # the moved track's selection mark, which every re-save clears


def contents(bundle: Path) -> dict[str, bytes]:
    return {str(f.relative_to(bundle)): f.read_bytes() for f in bundle.rglob("*") if f.is_file()}


def sources() -> dict[str, str | None]:
    """Every public copy written on a Logic 13 save -> the key it was made from."""
    entries = json.loads(_goldens.PUBLIC.read_text()) if _goldens.PUBLIC.exists() else {}
    return {key: entry["facts"].get("input") or entry["facts"].get("base") for key, entry in entries.items()
            if "-ours" in key and "-13-0" in key and "resave" not in key and key not in NOT_OURS}


WRITTEN = sources()


def unchanged(pairs: dict[str, str | None]) -> list[str]:
    return [key for key, start in pairs.items() if start and contents(_goldens.path(key)) == contents(_goldens.path(start))]


@_goldens.needs(*WRITTEN, *(start for start in WRITTEN.values() if start))
class EveryWriteChangedItsStartTest(unittest.TestCase):
    def test_each_names_its_start_and_differs_from_it(self):
        self.assertGreater(len(WRITTEN), 100)
        self.assertEqual([key for key, start in WRITTEN.items() if start is None], [])
        self.assertEqual(unchanged(WRITTEN), [])

    def test_a_copy_equal_to_its_start_is_found(self):
        self.assertEqual(unchanged({START: START, OURS: START}), [START])


@_goldens.needs(START, OURS, LOGIC)
class MoveIntoAStackTest(unittest.TestCase):
    def test_the_track_joins_the_stack_and_logic_kept_it(self):
        members = {key: [name for s in read_stacks(data(key), count(key)) for name in self.members(key, s)] for key in (START, OURS, LOGIC)}
        self.assertEqual(members, {START: ["Audio 2", "Audio 3"], OURS: ["Audio 2", "Audio 3", "Audio 1"], LOGIC: ["Audio 2", "Audio 3", "Audio 1"]})
        self.assertEqual(compared(records(OURS), records(LOGIC)), ([], [], MARKED_ROW))

    def test_the_command_writes_it_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            again = written(self, "stacks", START, "--move", "Audio 1:Sub 1", out=Path(tmp))
            fresh = [r for r in project_records(data(again)) if r.tag not in CHURN]
            self.assertEqual(compared(fresh, records(OURS)), ([], [], {}))

    @staticmethod
    def members(key: str, stack) -> list[str]:
        names = {r["key"]: r["name"] for r in read_tracks(data(key), count(key))}
        return [names[k] for k, _n in stack.members]


if __name__ == "__main__":
    unittest.main()
