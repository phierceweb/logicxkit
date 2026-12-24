"""`logic files` over generated songs (`_files_cases.py`): every file with what uses it and where it is, every file no
alternative names, and the totals, as the song was made."""

import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import _goldens
from _audio_files import THREE
from _cli import run
from _files_cases import KINDS, STATES, Maker, base, use

CASES, SEED = 120, 22


@_goldens.needs("tracks-three-audio-logic", THREE)
class GeneratedSongsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name).resolve()

    def expected(self, case) -> dict:
        """Each file by its place on disk, or by the folder and name its record holds when it is not there."""
        out = {}
        for key, by_alternative in case.uses.items():
            thing = case.things[key if isinstance(key, int) else key[0]]
            uses = {n: use(regions) for n, regions in by_alternative.items()}
            place = str(thing.path.resolve()) if thing.path else (key[1], thing.name)
            out[place] = (min((u[0] for u in uses.values()), key=STATES.index), [thing.size] if thing.path else case.sizes[key], uses)
        return out

    def test_every_song_reads_as_it_was_made(self):
        maker, seen = Maker(SEED, base(self, self.root)), Counter()
        for n in range(CASES):
            case = maker.case(self.root / f"case-{n}")
            with self.subTest(case=n), mock.patch.dict(os.environ, {"HOME": str(case.bundle.parent)}):
                code, text = run("files", case.given, "--json")
                self.assertEqual(code, 0, text)
                got, want = json.loads(text), self.expected(case)
                self.assertEqual(sorted(str(f["path"] or (f["folder"], f["name"])) for f in got["files"]), sorted(map(str, want)))
                for f in got["files"]:
                    state, sizes, uses = want[f["path"] or (f["folder"], f["name"])]
                    self.assertEqual((f["state"], f["missing"]), (state, f["path"] is None), f["name"])
                    self.assertIn(f["size"], sizes, f["name"])
                    self.assertEqual({a: (u["state"], u["regions"], sorted(u["tracks"], key=str), u["muted"]) for a, u in f["uses"].items()}, uses, f["name"])
                    seen[state] += 1
                    seen["a track with no name"] += any(None in u["tracks"] for u in f["uses"].values())
                code, text = run("files", case.given)
                self.assertEqual(code, 0, text)
                for row, f in zip(text.splitlines()[1:len(got["files"]) + 1], got["files"], strict=True):
                    self.assertEqual((row.split()[0], repr(f["name"]) in row, "(not on disk)" in row), (f["state"], True, f["missing"]), row)
                spare = sorted(str(p.resolve()) for p in case.spare)
                self.assertEqual(sorted(str(Path(u["path"]).resolve()) for u in got["unlisted"]), spare)
                on_disk = {s: [f["size"] for f in got["files"] if f["state"] == s and f["path"]] for s in STATES}
                self.assertEqual(got["totals"], {s: {"files": sum(w[0] == s for w in want.values()), "bytes": sum(on_disk[s])} for s in STATES} | {
                    "unlisted": {"files": len(spare), "bytes": sum(p.stat().st_size for p in case.spare)},
                    "missing": {"files": sum(not isinstance(k, str) for k in want)}})
                seen.update(t.kind for i, t in enumerate(case.things) if any(i == (k if isinstance(k, int) else k[0]) for k in case.uses))
        self.assertEqual([k for k in (*STATES, *KINDS, "a track with no name") if seen[k] < CASES // 12], [], f"too few cases of a kind: {dict(seen)}")


if __name__ == "__main__":
    unittest.main()
