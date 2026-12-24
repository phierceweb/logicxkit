"""What `docs/commands.md` states for `takes --flatten`, held word for word beside its rule, and the rule run over generated
take folders (`_takes_cases.py`): what each track plays afterwards, the names, the folders left, the files nothing uses, and
which folders are refused."""

import json
import random
import struct
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _audio import tone
from _audio_files import THREE
from _cli import wrapped
from _files_cases import TRACKS
from _takes import bundle_with_takes
from _takes_cases import Folders
from _tree import tree

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, entry_pair
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_container
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.registry import GNOS_TAG
from logicxkit.logic.services.stream.stream import HEADER, project_records

CASES, SEED = 70, 13
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "`takes --flatten` writes a copy with the take folders flattened, or `--plan` says what it would do: the regions of the lane that "
    "plays are on the track at the same places, named for the folder and the take or comp, and the folder is gone.",
    "`--track NAME` flattens that track's folders alone, in every alternative.",
    "The takes that did not play leave the track; their files stay in the project, and `files` lists one that nothing else uses as "
    "`unplayed`.",
    "`regions --audio` refuses a project with such a file, so import first.",
    "A recorded take is named `Take N`, counted from the last take up.",
    "A folder is refused, and no copy written, when no single lane is marked as playing or that lane is empty, when a take is not audio "
    "or carries flex markers or automation of its own, and when the folder is muted or looped.")
MUTED, LOOPED = (0x01, 0), (0x10, 0x02)
KINDS = ("nothing to flatten", "a comp", "a take", "a recorded take", "a recorded take under a comp", "two on a track", "one track of several",
         "a file left with no use", "an import refused", "an import made", "no lane plays", "an empty lane plays", "not audio", "muted", "looped", "flex markers", "automation of its own", "on a take that does not play",
         "selected", "the folder the song names")


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)


@_goldens.needs("tracks-three-audio-logic", THREE)
class FlattenRuleTest(Folders):
    def dealt(self, rng: random.Random) -> list[dict]:
        folders = self.folders(rng)
        if len(folders) > 1 and rng.random() < 0.5:
            folders[1]["track"] = folders[0]["track"]
        free = set(self.regions) - {p[:2] for f in folders for lane in f["lanes"] for p in lane}
        whole = [pairs for slot in sorted({slot for slot, _piece in free}) if len(pairs := sorted(p for p in free if p[0] == slot)) == 3]
        if folders and len(free) > 3 and whole and rng.random() < 0.8:              # a take that is a whole file
            folders[0]["lanes"].append([(*pair, 960 * k) for k, pair in enumerate(rng.choice(whole))])
        for f in folders:
            n = len(f["lanes"])
            f["comps"] = tuple(k for k in range(1, n + 1) if rng.random() < 0.4)
            f["placing_bits"] = rng.choice((*((0x10, 0), (0, 0)) * 7, MUTED, LOOPED))
            if any(f["lanes"]) and rng.random() < 0.8:
                f["plays"] = rng.choice([k for k in range(1, n + 1) if f["lanes"][k - 1]])
            f["selected"], f["current"] = rng.random() < 0.5, f is folders[-1] and rng.random() < 0.6
            takes = [(k, pair[:2]) for k, lane in enumerate(f["lanes"], 1) for pair in lane]
            if takes and rng.random() < 0.15:
                lane, pair = rng.choice(takes)
                f["own"] = {pair: rng.choice(("flex", "automation"))}
                f["own_lane"] = lane
            played = f["lanes"][f["plays"] - 1] if f["plays"] <= n else []
            if played and rng.random() < 0.6:                      # a recorded take: its region has the folder's name
                f["name"] = self.regions[max(played, key=lambda p: p[2])[:2]].name
        return folders

    def refused(self, f: dict) -> bool:
        return (f["plays"] > len(f["lanes"]) or not f["lanes"][f["plays"] - 1] or f["placing_bits"] in (MUTED, LOOPED)
                or f["kind"] != AUDIO_ENTRY and any(f["lanes"]) or bool(f.get("own")))

    def names(self, f: dict) -> set[str]:
        """The names the lane's regions may take: two that start last together leave it open which of them is the last."""
        lane, last = f["lanes"][f["plays"] - 1], max(ticks for *_pair, ticks in f["lanes"][f["plays"] - 1])
        out = set()
        for name in (self.regions[slot, piece].name for slot, piece, ticks in lane if ticks == last):
            if f["plays"] in f["comps"]:
                out.add(f"{f['name']}: {name}")
            elif name == f["name"]:
                out.add(f"{f['name']}: Take {sum(k not in f['comps'] for k in range(f['plays'], len(f['lanes']) + 1))} ")
            else:
                out.add(f"{f['name']}: {name} ")
        return out

    def listing(self, command: str, bundle: Path) -> dict:
        return json.loads(self.read(command, bundle, "--json"))

    @staticmethod
    def on(regions: list[dict]) -> Counter:
        return Counter((r["track"], r["start"], r["frames"], r["offset"], r["piece"], r["file"]["name"]) for r in regions)

    def marks(self, bundle: Path, copy: Path, folders: list[dict], chosen: list[dict]) -> None:
        """What the listings do not show: a folder's selection goes to its regions, and the song stops naming a folder
        that went."""
        was, now = (project_records(first_project_data(b)) for b in (bundle, copy))
        song = song_container(now, arrange_run(now))
        events = now[song.end].raw[HEADER:]
        selected = {entry_pair(events[at:at + ENTRY]) for at in entry_offsets(events) if events[at + 15] & 0x80 and
                    struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY}
        self.assertLessEqual({p[:2] for f in chosen if f["selected"] for p in f["lanes"][f["plays"] - 1]}, selected)
        self.assertEqual({p[:2] for f in chosen if not f["selected"] for p in f["lanes"][f["plays"] - 1]} & selected, set())
        slots = {f.slot for f in read_take_folders(first_project_data(copy))}
        named = []
        for records in (was, now):
            header, g = records[song_container(records, arrange_run(records)).start].raw, next(r.raw for r in records if r.tag == GNOS_TAG)
            named.append((struct.unpack_from("<I", header, len(header) - 107)[0], struct.unpack_from("<I", g, HEADER + 232)[0]))
        self.assertEqual(named[1], tuple(0 if any(f["current"] for f in chosen) else slot for slot in named[0]))
        self.assertTrue(not any(f["current"] for f in folders if f not in chosen) or set(named[1]) <= slots)

    def test_every_generated_folder(self):
        rng, seen = random.Random(SEED), Counter()
        wav = tone(self.root / "new.wav")
        for n in range(CASES):
            folders = self.dealt(rng)
            bundle = bundle_with_takes(self.save, self.root / f"case-{n}/Song.logicx",
                                       *({k: v for k, v in f.items() if k != "own_lane"} for f in folders))
            track = rng.choice((None, None, *TRACKS[:1], *(f["track"] for f in folders * 2)))
            chosen = [f for f in folders if track in (None, f["track"])]
            argv, out = ("--track", track) if track else (), self.root / f"case-{n}/out"
            was, before = tree(bundle), {c: self.listing(c, bundle) for c in ("takes", "regions", "files")}
            with self.subTest(case=n):
                planned, plan = wrapped("takes", bundle, "--flatten", *argv, "--plan")
                code, text = wrapped("takes", bundle, "--flatten", *argv, "--out", out)
                self.assertEqual((planned, tree(bundle)), (code, was))
                ok = bool(chosen) and not any(self.refused(f) for f in chosen)
                self.assertEqual((code, (out / "Song.logicx").exists()), (0, True) if ok else (1, False), text)
                self.assertEqual(plan.endswith("Planned only: nothing was written.\n"), ok, plan)
                seen.update({"nothing to flatten": not chosen, "no lane plays": any(f["plays"] == 9 for f in chosen),
                             "an empty lane plays": any(f["plays"] < 9 and not f["lanes"][f["plays"] - 1] for f in chosen),
                             "not audio": any(f["kind"] != AUDIO_ENTRY and any(f["lanes"]) for f in chosen),
                             "muted": any(f["placing_bits"] == MUTED for f in chosen), "looped": any(f["placing_bits"] == LOOPED for f in chosen),
                             "flex markers": any("flex" in f.get("own", {}).values() for f in chosen),
                             "automation of its own": any("automation" in f.get("own", {}).values() for f in chosen),
                             "on a take that does not play": any(f.get("own_lane", f["plays"]) != f["plays"] for f in chosen)})
                if not ok:
                    continue
                copy = out / "Song.logicx"
                after = {c: self.listing(c, copy) for c in before}
                placed = Counter((f["track"], f["start"] + ticks, *(getattr(self.regions[slot, piece], k) for k in ("frames", "offset")), piece,
                                  self.regions[slot, piece].file.name) for f in chosen for slot, piece, ticks in f["lanes"][f["plays"] - 1])
                self.assertEqual(self.on(after["regions"]["audio"]), self.on(before["regions"]["audio"]) + placed)
                new = Counter(r["name"] for r in after["regions"]["audio"]) - Counter(r["name"] for r in before["regions"]["audio"])
                for f in chosen:
                    lane = f["lanes"][f["plays"] - 1]
                    self.assertTrue(any(new[name] >= len(lane) for name in self.names(f)), (f, new))
                self.assertEqual(sum(new.values()), sum(placed.values()))
                self.assertEqual(after["takes"]["take_folders"], [f for f in before["takes"]["take_folders"] if track not in (None, f["track"])])
                used = {r["file"]["name"] for r in after["regions"]["audio"]} | {
                    r["file"]["name"] for f in after["takes"]["take_folders"] for lane in f["lanes"] for r in lane["regions"]}
                used |= {self.regions[slot, piece].file.name for f in folders if f not in chosen for lane in f["lanes"] for slot, piece, _ticks in lane}
                self.assertEqual({f["name"] for f in after["files"]["files"]}, {f["name"] for f in before["files"]["files"]})
                self.assertEqual({f["name"] for f in after["files"]["files"] if f["state"] != "unplayed"}, used)
                self.marks(bundle, copy, folders, chosen)
                left = any(f["state"] == "unplayed" for f in after["files"]["files"])
                free = next((t for t in TRACKS if t not in {f["track"] for f in after["takes"]["take_folders"]}), None)
                if free:
                    imported, said = wrapped("regions", copy, "--audio", f"{free}:90:{wav}", "--out", self.root / f"case-{n}/imported")
                    self.assertEqual(imported, 1 if left else 0, said)
                    seen.update({"an import refused": left, "an import made": not left})
                seen.update({"a comp": any(f["plays"] in f["comps"] for f in chosen), "a take": any(f["plays"] not in f["comps"] for f in chosen),
                             "two on a track": max(Counter(f["track"] for f in chosen).values()) > 1,
                             "one track of several": len(chosen) < len(folders), "a file left with no use": left,
                             "selected": any(f["selected"] for f in chosen), "the folder the song names": any(f["current"] for f in chosen)})
                recorded = [f for f in chosen if any(": Take " in name for name in self.names(f)) and f["plays"] not in f["comps"]]
                seen.update({"a recorded take": bool(recorded), "a recorded take under a comp": any(max(f["comps"], default=0) > f["plays"] for f in recorded)})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")


if __name__ == "__main__":
    unittest.main()
