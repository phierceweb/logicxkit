"""What `docs/commands.md` states for `takes --unpack`, held word for word beside its rule, and the rule run over generated
take folders (`_takes_cases.py`): the track each lane is on, what of it sounds, the regions, the names, the tracks added and
which folders are refused. What a new track takes is run on a track given all of it."""

import random
import unittest
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import _goldens
from _audio_files import THREE
from _cli import wrapped
from _files_cases import TRACKS
from _takes import bundle_with_takes, holding, recorded, with_take_numbers
from _takes_cases import BESIDE, LOOPED, MUTED, Folders
from _tree import tree
from test_documented_duplicate import carried, patched, strips, strips_swapped

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.arrange.environment import channel_objects, set_colour, set_icon
from logicxkit.logic.services.arrange.groups import group_of
from logicxkit.logic.services.arrange.groups_write import create_group
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.mixer.binding import bound_channels
from logicxkit.logic.services.mixer.levels import MUTE_AT, SOLO_AT, set_levels
from logicxkit.logic.services.mixer.mixer import is_mixer_record
from logicxkit.logic.services.project.project import project_metadata
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, read_audio_regions
from logicxkit.logic.services.regions.automation import read_automation
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.stream import HEADER

CASES, ODD_CASES, SEED = 90, 30, 41
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "`takes --unpack` writes a copy where each lane of a take folder is on a track of its own and the folder is gone, or `--plan` says "
    "what it would do.",
    "The lane that plays stays on the folder's track; each other lane, a take or a comp, goes to a new track under it, in the order of the "
    "lanes, with its regions muted.",
    "`--all-sound` leaves the regions unmuted.",
    "Each region keeps its place, length and fades, and is named for the folder and its take or comp; a take recorded in the folder is "
    "named `Take N` by its own number, or counted from the last take up when the folder's takes do not each have one.",
    "A new track has the plug-ins with their settings, the sends, fader, pan, mute, solo, input, output and icon of the folder's track and "
    "is in the same stack.",
    "A new track is named for its own channel, has a new track's color, and is in no group; the automation stays with the folder's track, and the run "
    "names it.",
    "`--track NAME` unpacks that track's folders alone, in every alternative.",
    "A folder is refused, and no copy written, when `--flatten` refuses it, when any of its lanes is empty, or when it has a lane to move "
    "and `add-track --duplicate` refuses its track.",
    "A new track's strip can move later strips up by a number, as a double's can, and the run names each track whose strip moved.")
CHANGED = ("writes a copy where each lane of a take folder is on a track of its own: the lane that plays stays, each other one goes to a "
           "new track under it, its regions muted unless `--all-sound` is given.")
SHAPED = tuple(f"fades, a gain and a delay on the lane that {does}" for does in ("plays", "moves"))
KINDS = ("nothing to unpack", "one lane", "a comp that plays", "a comp that does not", "a take", "a recorded take by its number", "a recorded take counted",
         "two on a track", "one track of several", "every lane sounding", "a second lane empty", "refused by --flatten", BESIDE,
         *SHAPED)
PLACED = ("start", "object_id", "track", "row", "name", "muted", "at", "record")          # what a region's place on a track decides


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)
        self.assertIn(CHANGED, " ".join((DOC.parents[1] / "CHANGELOG.md").read_text().split()))


def with_bits(raw: bytes, *at: int) -> bytes:
    out = bytearray(raw)
    for k in at:
        out[HEADER + k] = 1
    return bytes(out)


def itself(region) -> dict:
    return {k: v for k, v in asdict(region).items() if k not in PLACED}


@_goldens.needs("tracks-three-audio-logic", THREE)
class UnpackRuleTest(Folders):
    def flatten_refuses(self, f: dict) -> bool:
        return (f["plays"] > len(f["lanes"]) or not f["lanes"][f["plays"] - 1] or f["placing_bits"] in (MUTED, LOOPED)
                or f["kind"] != AUDIO_ENTRY and any(f["lanes"]) or bool(f.get("own")))

    def numbers(self, rng: random.Random, folders: list[dict]) -> dict:
        """A take number for each region, the lane's own: distinct, some shared, some missing, or none given."""
        out = {}
        for f in folders:
            lanes = range(1, len(f["lanes"]) + 1)
            f["numbers"] = dict(zip(lanes, rng.sample(range(1, 255), len(lanes)), strict=True))
            how = rng.choice(("distinct",) * 3 + ("none", "one missing", "one 255", "one shared"))
            some = rng.choice(lanes)
            f["numbers"].update({"none": dict.fromkeys(lanes, 0), "one missing": {some: 0}, "one 255": {some: 255},
                                 "one shared": {some: f["numbers"][rng.choice(lanes)]}}.get(how, {}))
            out |= {p[:2]: f["numbers"][k] for k, lane in enumerate(f["lanes"], 1) for p in lane}
        return out

    def names(self, f: dict, number: int) -> tuple[set[str], str]:
        """The names lane ``number``'s regions may take, two that start last together leaving open which is the last; and the kind."""
        lane, takes = f["lanes"][number - 1], [k for k in range(1, len(f["lanes"]) + 1) if k not in f["comps"]]
        last = max(ticks for *_pair, ticks in lane)
        own = [f["numbers"][k] for k in takes]
        each = len(set(own)) == len(own) and not {0, 255} & set(own)
        out, kind = set(), "a comp" if number in f["comps"] else "a take"
        for name in (self.regions[slot, piece].name for slot, piece, ticks in lane if ticks == last):
            if number not in f["comps"] and name == f["name"]:
                kind = "a recorded take by its number" if each else "a recorded take counted"
                name = f"Take {f['numbers'][number] if each else len([k for k in takes if k >= number])}"
            out.add(f"{f['name']}: {name}")
        return out, kind

    def unpacked(self, f: dict, order: list[int], now: dict, old: set[int], mute: bool, seen: Counter) -> list[int]:
        """The rule for one folder; the objects of its new tracks."""
        objects, home = [], next(o for o in old if self.named[o] == f["track"])
        for number, lane in enumerate(f["lanes"], 1):
            plays, (names, kind) = number == f["plays"], self.names(f, number)
            regions = [now[p[:2]] for p in lane]
            (object_id,) = {r.object_id for r in regions}
            self.assertEqual(object_id == home, plays)
            objects += [] if plays else [object_id]
            self.assertEqual([r.start for r in regions], [f["start"] + ticks for *_pair, ticks in lane])
            self.assertEqual([itself(r) for r in regions], [itself(self.region(f, p[:2])) for p in lane])
            seen[SHAPED[not plays]] += any(p[:2] in f["shaped"] for p in lane)
            self.assertEqual({r.muted for r in regions}, {mute and not plays})
            self.assertEqual(len({r.name for r in regions}), 1)
            self.assertIn(regions[0].name, names)
            seen[kind if kind != "a comp" else "a comp that plays" if plays else "a comp that does not"] += 1
        self.assertFalse(set(objects) & old)
        at = [order.index(o) for o in objects]
        self.assertEqual(at, list(range(at[0], at[0] + len(at))) if at else [])
        return objects

    def test_every_generated_folder(self):
        rng, shapes, seen = random.Random(SEED), random.Random(SEED + 1), Counter()
        for n in range(CASES + ODD_CASES):
            folders = self.dealt(rng, n >= CASES)
            if rng.random() < 0.7:                                     # a folder with a lane empty is refused
                for f in folders:
                    kept = [k for k, lane in enumerate(f["lanes"], 1) if lane]
                    f |= {"lanes": [f["lanes"][k - 1] for k in kept], "comps": tuple(kept.index(k) + 1 for k in f["comps"] if k in kept),
                          "plays": kept.index(f["plays"]) + 1 if f["plays"] in kept else 9}
                folders = [f for f in folders if f["lanes"]]
            self.shape(shapes, folders)
            bundle = bundle_with_takes(self.save, self.root / f"case-{n}/Song.logicx",
                                       *({k: v for k, v in f.items() if k != "own_lane"} for f in folders))
            file = bundle / "Alternatives/000/ProjectData"
            file.write_bytes(with_take_numbers(file.read_bytes(), self.numbers(rng, folders)))
            track = rng.choice((None, None, *TRACKS[:1], *(f["track"] for f in folders * 2)))
            chosen = [f for f in folders if track in (None, f["track"])]
            mute, out = rng.random() < 0.7, self.root / f"case-{n}/out"
            argv = [*(("--track", track) if track else ()), *(() if mute else ("--all-sound",))]
            was, before, tracks = tree(bundle), first_project_data(bundle), project_metadata(bundle, "000")["tracks"]
            with self.subTest(case=n):
                planned, plan = wrapped("takes", bundle, "--unpack", *argv, "--plan")
                code, text = wrapped("takes", bundle, "--unpack", *argv, "--out", out)
                self.assertEqual((planned, tree(bundle)), (code, was))
                refused, empty = any(map(self.flatten_refuses, chosen)), any(not all(f["lanes"]) for f in chosen)
                ok = bool(chosen) and not refused and not empty
                self.assertEqual((code, (out / "Song.logicx").exists()), (0, True) if ok else (1, False), text)
                self.assertEqual(plan.endswith("Planned only: nothing was written.\n"), ok, plan)
                seen.update({"nothing to unpack": not chosen, "refused by --flatten": refused, "a second lane empty": empty and not refused,
                             BESIDE: (beside := not empty and self.one_not_audio(chosen, self.flatten_refuses))})
                if beside:
                    self.assertIn(" holds takes that are not audio, ", text)
                if not ok:
                    continue
                after, added = first_project_data(out / "Song.logicx"), sum(len(f["lanes"]) - 1 for f in chosen)
                self.assertEqual(project_metadata(out / "Song.logicx", "000")["tracks"], tracks + added)
                rows, old = read_tracks(after, tracks + added), [t["object_id"] for t in read_tracks(before, tracks)]
                self.named = {t["object_id"]: t["name"] for t in read_tracks(before, tracks)}
                order = [t["object_id"] for t in rows]
                self.assertEqual([o for o in order if o in old], old)
                now = {r.record_key: r for r in read_audio_regions(after, tracks + added)}
                new = [self.unpacked(f, order, now, set(old), mute, seen) for f in chosen]
                self.assertEqual(sorted(o for made in new for o in made), sorted(set(order) - set(old)))
                for f, made in zip(chosen, new, strict=True):
                    above = [o for o in order[:order.index(made[0])] if o in old][-1] if made else None
                    self.assertIn(self.named.get(above), (None, f["track"]))
                self.assertEqual({t["name"] for t in rows if t["object_id"] not in old}, {strips(after)[o] for made in new for o in made})
                held = {p[:2] for f in chosen for lane in f["lanes"] for p in lane}
                self.assertEqual({k: (r.object_id, r.start, r.name, r.muted, itself(r)) for k, r in now.items() if k not in held},
                                 {r.record_key: (r.object_id, r.start, r.name, r.muted, itself(r)) for r in read_audio_regions(before, tracks)})
                left = [(f.track, f.start, len(f.lanes)) for f in read_take_folders(after, tracks + added)]
                self.assertEqual(Counter(left), Counter((f["track"], f["start"], len(f["lanes"])) for f in folders if f not in chosen))
                self.assertEqual(set(holding(after)), {f["track"] for f in folders if f not in chosen})
                seen.update({"one lane": any(len(f["lanes"]) == 1 for f in chosen), "every lane sounding": not mute and added,
                             "two on a track": len({f["track"] for f in chosen}) < len(chosen), "one track of several": len(chosen) < len(folders)})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")
        self.assertGreaterEqual(seen[BESIDE], 4)
        self.assertGreaterEqual(min(seen[kind] for kind in SHAPED), 12)


DRESSED, COMP = "takes-c27-dressed-routed-13-0-1-logic", "takes-a04-comp-13-0-1-logic"


@_goldens.needs(DRESSED, COMP)
class NewTrackTest(Folders):
    def bundle(self, key: str, name: str, change=lambda d: d) -> Path:
        bundle = bundle_with_takes(key, self.root / name / "Song.logicx")
        file = bundle / "Alternatives/000/ProjectData"
        file.write_bytes(change(file.read_bytes()))
        return bundle

    def unpack(self, bundle: Path, *argv) -> tuple[bytes, str, list[int]]:
        code, text = wrapped("takes", bundle, "--unpack", *argv, "--out", bundle.parent / "out")
        self.assertEqual(code, 0, text)
        was, after = first_project_data(bundle), first_project_data(bundle.parent / "out/Song.logicx")
        old = {t["object_id"] for t in read_tracks(was)}
        return after, text, [t["object_id"] for t in read_tracks(after) if t["object_id"] not in old]

    def test_it_has_the_folders_tracks_strip_and_stack_and_not_its_name_color_or_group(self):
        def dress(d: bytes) -> bytes:
            object_id = read_take_folders(d)[0].object_id
            d = set_icon(set_colour(d, object_id, 40), object_id, 12)
            owner = bound_channels(d)[object_id]
            d, _changed = set_levels(d, {owner: {"fader": 77, "pan": 30}})
            return patched(d, lambda _i, r: with_bits(r.raw, MUTE_AT, SOLO_AT) if is_mixer_record(r) and r.owner == owner else r.raw)
        bundle = self.bundle(DRESSED, "dressed", dress)
        d = first_project_data(bundle)
        home = read_take_folders(d)[0].object_id
        after, _text, (new,) = self.unpack(bundle)
        want, got = carried(d, home), carried(after, new)
        self.assertTrue(want["plugins"] and want["sends"] and want["group"] and want["levels"]["mute"] and want["levels"]["solo"])
        self.assertEqual({k for k in want if got[k] != want[k]}, {"group", "colour"} & set(want))
        self.assertEqual((channel_objects(after)[new].name, channel_objects(after)[new].colour, group_of(after).get(new)), (strips(after)[new], 16, None))
        self.assertEqual(carried(after, home), want)
        depth = {t["object_id"]: t["depth"] for t in read_tracks(after)}
        self.assertEqual((depth[new], depth[home]), (1, 1))

    def test_the_automation_stays_and_is_named(self):
        (self.root / "auto").mkdir()
        bundle, a, b = recorded(self, "auto-lanes", self.root / "auto", "Audio 2")
        bundle = bundle_with_takes(bundle, self.root / "automated/Song.logicx", {"track": "Audio 2", "lanes": [[(a, 0, 0), (a, 1, 960)], [(b, 0, 0), (b, 1, 960)]], "plays": 1})
        after, text, (new,) = self.unpack(bundle)
        lanes = [[(x.track_object, x.lanes) for x in read_automation(d) if x.lanes] for d in (first_project_data(bundle), after)]
        self.assertTrue(lanes[0])
        self.assertEqual(lanes[0], lanes[1])
        own = ", ".join(lane.parameter for x in read_automation(after) if x.track == "Audio 2" for lane in x.lanes if lane.points)
        self.assertIn(f"    not on the new tracks: the automation of 'Audio 2' ({own})\n", text)

    def test_a_track_whose_strip_moved_is_named_with_its_new_number(self):
        """The strip after the first no track has used is `Preview`'s in this save: here a track's."""
        def swap(d: bytes) -> bytes:
            preview = next(o for o, obj in channel_objects(d).items() if obj.name == "Preview")
            return strips_swapped(d, next(o for o, label in strips(d).items() if label == "Audio 3"), preview)
        bundle = self.bundle(COMP, "moved", swap)
        was = strips(first_project_data(bundle))
        after, text, new = self.unpack(bundle)
        tracks = {t["object_id"] for t in read_tracks(first_project_data(bundle))}
        moved = [f"  000: {was[o]} is now {strips(after)[o]}" for o in was if o in tracks and strips(after)[o] != was[o]]
        self.assertEqual((moved, [line for line in text.splitlines() if " is now " in line]), (["  000: Audio 6 is now Audio 8"], moved))
        self.assertIn(f"lane 1 on {strips(after)[new[0]]}, lane 2 on {strips(after)[new[1]]}, muted", text)

    def test_a_track_no_double_is_made_of_is_refused_when_a_lane_moves(self):
        def twice(d: bytes) -> bytes:
            home, others = read_take_folders(d)[0].object_id, [t["object_id"] for t in read_tracks(d) if t["name"] in ("Audio 2", "Audio 3")]
            for n, other in enumerate(others):
                d, _number = create_group(d, name=f"G{n}", members=[home, other])
            return d
        bundle = self.bundle(COMP, "groups", twice)
        code, text = wrapped("takes", bundle, "--unpack", "--out", bundle.parent / "out")
        self.assertEqual((code, "'Audio 1' is in more than one group" in text, (bundle.parent / "out/Song.logicx").exists()), (1, True, False), text)

    def test_a_folder_of_one_lane_on_such_a_track_unpacks(self):
        pair = min(pair for pair, r in self.regions.items() if r.track == "Audio 1")
        bundle = bundle_with_takes(self.save, self.root / "single/Song.logicx", {"track": "Audio 1", "lanes": [[(*pair, 0)]], "plays": 1})
        file = bundle / "Alternatives/000/ProjectData"
        d = file.read_bytes()
        home, *others = (t["object_id"] for t in read_tracks(d) if t["name"] in TRACKS)
        for n, other in enumerate(others):
            d, _number = create_group(d, name=f"G{n}", members=[home, other])
        file.write_bytes(d)
        code, text = wrapped("add-track", bundle, "--duplicate", "Audio 1", "--out", self.root / "double")
        self.assertEqual((code, "'Audio 1' is in more than one group" in text), (1, True), text)
        after, text, new = self.unpack(bundle)
        self.assertIn(" unpacked: lane 1 stays\n", text)
        self.assertEqual((new, read_take_folders(after), [t["name"] for t in read_tracks(after)]), ([], [], [t["name"] for t in read_tracks(d)]))
        self.assertEqual([(r.object_id, r.muted) for r in read_audio_regions(after) if r.record_key == pair], [(home, False)])


if __name__ == "__main__":
    unittest.main()
