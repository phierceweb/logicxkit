"""What `docs/commands.md` states for `takes --play`, held word for word beside its rule, and the rule run over generated take
folders (`_takes_cases.py`) in one alternative and in two: which lane plays afterwards by every mark Logic keeps, what the run
says, what else of the file moved, and which runs write no copy."""

import random
import shutil
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _audio_files import THREE
from _cli import wrapped
from _files_cases import TRACKS
from _takes import bundle_with_takes, lane_marks, moved, with_mutes
from _takes_cases import BESIDE, LOOPED, MUTED, NOT_AUDIO, Folders
from _tree import tree

from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY
from logicxkit.logic.services.regions.take_folders import read_take_folders

CASES, ODD_CASES, SEED = 160, 30, 31
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "`takes --play TRACK=LANE` writes a copy where that lane of the track's take folder is the one that plays, or `--plan` says what it "
    "would do.",
    "LANE is the number `takes` lists, a take's or a comp's; every other lane is silent, and nothing outside the folder changes.",
    "Give the option once for each track.",
    "Every alternative that has the track and the lane is edited; one that does not, or where the lane plays already, is left as it is, "
    "and the run says so.",
    "When no alternative needs a change, no copy is written and the exit code is 0.",
    "A track or a lane that no alternative has is refused, and the lanes there are listed.",
    "So is an empty lane, a folder with a take that is not audio or carries flex markers of its own, and a track with more than one take "
    "folder.",
    "A folder that `--flatten` refuses because no single lane plays, or an empty one does, can be given a lane this way.")
KINDS = ("a take", "a comp", "no lane played", "an empty lane played", "a muted or looped folder", "a Mute left on what played", "automation of a take's own",
         "two tracks", "two alternatives, one left", "one plays already, one is edited", "nothing to change", "no such lane", "no such track", "no folder",
         "a track named twice", "an empty lane asked for", "not audio", "flex markers", "two folders on the track", BESIDE)
DATA = "Alternatives/{}/ProjectData"


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)


@_goldens.needs("tracks-three-audio-logic", THREE)
class PlayRuleTest(Folders):
    def alternative(self, rng: random.Random, root: Path, odd: bool) -> tuple[list[dict], bytes]:
        """Folders dealt onto the save, each lane that does not play with its regions' Mute on, and one that plays now and then too."""
        folders = self.dealt(rng, odd)
        if rng.random() < 0.8:                                   # a track each
            for f, track in zip(folders, rng.sample(TRACKS, len(folders)), strict=True):
                f["track"] = track
        bundle = bundle_with_takes(self.save, root / "Song.logicx", *({k: v for k, v in f.items() if k != "own_lane"} for f in folders))
        mutes = {}
        for f in folders:
            f["left on"] = rng.random() < 0.3
            mutes |= {pair[:2]: n != f["plays"] or f["left on"] for n, lane in enumerate(f["lanes"], 1) for pair in lane}
        return folders, with_mutes((bundle / DATA.format("000")).read_bytes(), mutes)

    @staticmethod
    def verdict(folders: list[dict], track: str, lane: int) -> str:
        """What the sentences say of one `--play` in one alternative."""
        on = [f for f in folders if f["track"] == track]
        if len(on) > 1:
            return "two folders on the track"
        if not on or lane > len(on[0]["lanes"]):
            return "absent"
        if on[0]["plays"] == lane:
            return "already"
        if on[0]["kind"] != AUDIO_ENTRY and any(on[0]["lanes"]):
            return "not audio"
        if not on[0]["lanes"][lane - 1]:
            return "an empty lane asked for"
        own = on[0].get("own", {}).values()
        return "flex markers" if "flex" in own else BESIDE if NOT_AUDIO in own else "edited"

    def asks(self, rng: random.Random, alternatives: list[list[dict]]) -> list[tuple[str, int]]:
        out = []
        for f in rng.sample(every := [f for folders in alternatives for f in folders], min(len(every), rng.choice((1, 1, 2)))):
            full = [n for n, lane in enumerate(f["lanes"], 1) if lane]
            lane = rng.choice(full) if full and rng.random() < 0.75 else rng.randint(1, len(f["lanes"]) + 1)
            if f["track"] not in [track for track, _lane in out] or rng.random() < 0.2:
                out.append((f["track"], lane))
        if rng.random() < 0.08 or not out:
            out.append((rng.choice(("Nope", TRACKS[0])), 1))
        return out

    def held(self, before: bytes, after: bytes, folders: list[dict], chosen: dict[str, int]) -> None:
        was, now = read_take_folders(before), read_take_folders(after)
        self.assertEqual([(f.track, f.start, f.name, f.slot) for f in now], [(f.track, f.start, f.name, f.slot) for f in was])
        turned = set()
        for a, b in zip(was, now, strict=True):
            self.assertEqual([lane.regions for lane in b.lanes], [lane.regions for lane in a.lanes])
            if a.track not in chosen:
                self.assertEqual(lane_marks(after, b), lane_marks(before, a))
                continue
            turned.add(b.slot)
            self.assertEqual(b.playing.number, chosen[a.track])
            for n, silent, mark, entries, mutes in lane_marks(after, b):
                plays = n == chosen[a.track]
                self.assertEqual((silent, mark), (not plays, 0x0C if plays else 0))
                self.assertLessEqual(entries, {0 if plays else 0x10})
                self.assertLessEqual(mutes, {not plays})
        self.assertLessEqual(moved(before, after), turned)

    def test_every_generated_folder(self):
        rng, seen = random.Random(SEED), Counter()
        for n in range(CASES + ODD_CASES):
            root = self.root / f"play-{n}"
            made = [self.alternative(rng, root / str(k), n >= CASES) for k in range(rng.choice((1, 1, 2)))]
            alternatives, bundle, out = [folders for folders, _data in made], root / "in/Song.logicx", root / "out"
            shutil.copytree(root / "0/Song.logicx", bundle)
            for k, (_folders, data) in enumerate(made):
                if k:
                    shutil.copytree(bundle / "Alternatives/000", bundle / f"Alternatives/{k:03d}")
                (bundle / DATA.format(f"{k:03d}")).write_bytes(data)
            asked = self.asks(rng, alternatives)
            verdicts = [[self.verdict(folders, *ask) for ask in asked] for folders in alternatives]
            twice = len({track for track, _lane in asked}) < len(asked)
            nowhere = any(all(v == "absent" for v in each) for each in zip(*verdicts, strict=True))
            refused = twice or nowhere or any(v not in ("absent", "already", "edited") for each in verdicts for v in each)
            beside = not twice and not nowhere and {v for each in verdicts for v in each} - {"absent", "already", "edited"} == {BESIDE}
            edits = not refused and any(v == "edited" for each in verdicts for v in each)
            argv, was = [a for track, lane in asked for a in ("--play", f"{track}={lane}")], tree(bundle)
            with self.subTest(case=n, asked=asked, verdicts=verdicts):
                planned, plan = wrapped("takes", bundle, *argv, "--plan")
                code, text = wrapped("takes", bundle, *argv, "--out", out)
                self.assertEqual((planned, code, tree(bundle)), (int(refused), int(refused), was), text)
                self.assertEqual((out / "Song.logicx").exists(), edits, text)
                self.assertEqual(plan.endswith("Planned only: nothing was written.\n"), not refused, plan)
                self.assertEqual("Nothing to change: no copy was written." in text, not refused and not edits, text)
                if beside:
                    self.assertIn(" holds takes that are not audio, ", text)
                if not refused:
                    lines = [line for line in text.splitlines() if line.startswith("  0")]
                    self.assertEqual(lines, [line for line in plan.splitlines() if line.startswith("  0")])
                    self.assertEqual(["left as it is" in line for line in lines], [v != "edited" for each in verdicts for v in each])
                if edits:
                    for k, (folders, before) in enumerate(made):
                        after = (out / "Song.logicx" / DATA.format(f"{k:03d}")).read_bytes()
                        self.held(before, after, folders, {track: lane for (track, lane), v in zip(asked, verdicts[k], strict=True) if v == "edited"})
            flat = [v for each in verdicts for v in each]
            on = [(f, lane) for folders, each in zip(alternatives, verdicts, strict=True) for (track, lane), v in zip(asked, each, strict=True)
                  if v == "edited" and edits for f in folders if f["track"] == track]
            seen.update({
                "a take": any(lane not in f["comps"] for f, lane in on), "a comp": any(lane in f["comps"] for f, lane in on),
                "no lane played": any(f["plays"] > len(f["lanes"]) for f, _lane in on),
                "an empty lane played": any(f["plays"] <= len(f["lanes"]) and not f["lanes"][f["plays"] - 1] for f, _lane in on),
                "a muted or looped folder": any(f["placing_bits"] in (MUTED, LOOPED) for f, _lane in on),
                "a Mute left on what played": any(f["left on"] for f, _lane in on),
                "automation of a take's own": any("automation" in f.get("own", {}).values() for f, _lane in on),
                "two tracks": len(asked) > 1 and edits, "two alternatives, one left": edits and any(set(each) == {"absent"} for each in verdicts),
                "one plays already, one is edited": edits and "already" in flat, "nothing to change": not refused and not edits,
                "no such lane": nowhere and any(f["track"] == track for folders in alternatives for f in folders for track, _lane in asked),
                "no such track": "Nope" in dict(asked), "no folder": any(all(f["track"] != track for f in folders) for folders in alternatives
                                                                         for track, _lane in asked if track != "Nope"),
                "a track named twice": twice, **{kind: kind in flat for kind in KINDS[-5:-1]},
                BESIDE: beside})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")
        self.assertGreaterEqual(seen[BESIDE], 4)


if __name__ == "__main__":
    unittest.main()
