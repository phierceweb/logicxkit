"""`logic takes`, and the folders `logic regions` names, over generated saves (`_takes.py`): every folder, lane and piece as
it was put in, and what a folder holds in no list of the regions on the tracks."""

import json
import random
import unittest
from collections import Counter

import _goldens
from _audio_files import THREE
from _files_cases import TRACKS
from _takes import bundle_with_takes
from _takes_cases import Folders

from logicxkit.logic.services.midi.midi import MIDI_ENTRY
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY
from logicxkit.logic.services.song.events import BAR_ONE

CASES, SEED = 60, 22
KINDS = ("no folder", "one folder", "two on a track", "an empty lane", "no lane plays", "a lane that is not the first plays", "a later piece",
         "a later piece of a take in the folder", "before bar 1", "not audio", "rows of another track")


@_goldens.needs("tracks-three-audio-logic", THREE)
class GeneratedFoldersTest(Folders):
    def expected(self, folder: dict) -> dict:
        audio, lanes = folder["kind"] == AUDIO_ENTRY, []
        for n, lane in enumerate(folder["lanes"], 1):
            regions = []
            for slot, piece, ticks in lane if audio else ():
                r, start = self.regions[slot, piece], folder["start"] + ticks
                take = next((k for k, other in enumerate(folder["lanes"], 1) if any(o[:2] == (slot, 0) for o in other)), None) if piece else None
                regions.append({"name": r.name, "start": start, "bar": (start - BAR_ONE) / 3840 + 1, "frames": r.frames, "offset": r.offset,
                                "piece": piece, "take": take, "file": vars(r.file)})
            lanes.append({"number": n, "plays": n == folder["plays"], "unread": 0 if audio else len(lane), "regions": regions})
        return {"track": folder["track"], "row": TRACKS.index(folder["track"]) + 1, "name": folder["name"], "start": folder["start"],
                "bar": (folder["start"] - BAR_ONE) / 3840 + 1, "playing": folder["plays"] if folder["plays"] <= len(lanes) else None, "lanes": lanes}

    @staticmethod
    def in_order(folders: list[dict]) -> list[dict]:
        """``folders`` with the pieces that start together put in one order: a lane lists by time alone."""
        for lane in (lane for f in folders for lane in f["lanes"]):
            starts = [r["start"] for r in lane["regions"]]
            assert starts == sorted(starts), starts
            lane["regions"].sort(key=lambda r: (r["start"], r["file"]["name"], r["piece"]))
        return folders

    def test_every_folder_reads_as_it_was_put_in(self):
        rng, seen = random.Random(SEED), Counter()
        for n in range(CASES):
            folders = self.folders(rng)
            odd = rng.choice(folders) if folders and rng.random() < 0.2 else None        # every row names another track
            other = {"lane_objects": [self.regions[p].object_id for p in sorted(self.regions) if self.regions[p].track != odd["track"]][:1] * 9} if odd else {}
            bundle = bundle_with_takes(self.save, self.root / f"case-{n}/Song.logicx", *(f | (other if f is odd else {}) for f in folders))
            there = sorted((self.expected(f) for f in folders if f is not odd), key=lambda f: (f["row"], f["start"]))
            for f in there:
                for lane in f["lanes"]:
                    lane["regions"].sort(key=lambda r: r["start"])
            with self.subTest(case=n):
                got = json.loads(self.read("takes", bundle, "--json"))["take_folders"]
                self.assertEqual(self.in_order(got), self.in_order(there))
                lines = self.read("takes", bundle).splitlines()
                self.assertEqual(lines[0], f"Song.logicx: {len(there)} take folder(s)")
                self.assertEqual(sum(" lane(s), " in line for line in lines), len(there))
                self.assertEqual(sum(line.endswith("  empty") for line in lines), sum(not (x["regions"] or x["unread"]) for f in there for x in f["lanes"]))
                for track in TRACKS:
                    on = json.loads(self.read("takes", bundle, "--track", track, "--json"))["take_folders"]
                    self.assertEqual(self.in_order(on), [f for f in there if f["track"] == track])
                regions = json.loads(self.read("regions", bundle, "--json"))
                self.assertEqual(self.in_order(regions["take_folders"]), there)
                held = {pair[:2] for f in folders for lane in f["lanes"] for pair in lane}
                self.assertEqual(sorted(r["name"] for r in regions["audio"]), sorted(r.name for p, r in self.regions.items() if p not in held))
            pieces = [(p, f) for f in folders for lane in f["lanes"] for p in lane if f["kind"] == AUDIO_ENTRY and f is not odd]
            seen.update({"no folder": not folders, "one folder": len(folders) == 1, "rows of another track": bool(odd),
                         "two on a track": max(Counter(f["track"] for f in there).values(), default=0) > 1,
                         "an empty lane": any(not lane for f in folders for lane in f["lanes"]), "no lane plays": any(f["plays"] == 9 for f in folders),
                         "a lane that is not the first plays": any(1 < f["plays"] < 9 for f in folders), "a later piece": any(p[1] for p, _f in pieces),
                         "a later piece of a take in the folder": any(r["take"] for f in there for x in f["lanes"] for r in x["regions"]),
                         "before bar 1": any(f["start"] < BAR_ONE for f in folders), "not audio": any(f["kind"] == MIDI_ENTRY for f in folders)})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")


if __name__ == "__main__":
    unittest.main()
