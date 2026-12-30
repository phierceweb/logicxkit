"""What `docs/commands.md` says of the bars `regions`, `midi` and `takes` list. The sentence is held here word for word beside
the rule it states, written from the sentence alone: the bar is counted here from the time signatures given to the song, and
a listed bar is typed back into each command that takes one. The rule is run over songs of one meter and songs that change
it, on regions put at any tick."""

import json
import random
import re
import shutil
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import _goldens
from _cli import run, source
from _takes import with_take_folder
from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.midi.midi import read_midi
from logicxkit.logic.services.regions.audio_regions import read_audio_regions
from logicxkit.logic.services.regions.region_edit import move_region
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.song.signature_write import add_meter_change, set_time_signature

ROOT = Path(__file__).resolve().parents[2]
PLACE = "a listed bar from bar 1 on, typed back into `regions --move` or `--split`, is the listed place, to the two decimals the listing prints."
SENTENCE = f"`regions`, `midi` and `takes` count a bar in the song's own time signatures: {PLACE}"
BASE = "regions-a00-base-logic"          # region 1 is MIDI with events; 2, 3 and 4 are audio
ONE, WHOLE = 38400, 3840                 # bar 1's tick; a 4/4 bar's ticks
# (bars it holds for, numerator, denominator), the last one to the end
SONGS = {"4/4": [(0, 4, 4)], "3/4": [(0, 3, 4)], "6/8": [(0, 6, 8)], "5/4": [(0, 5, 4)], "7/16": [(0, 7, 16)], "1/32": [(0, 1, 32)],
         "5/4 then 4/4": [(2, 5, 4), (0, 4, 4)], "4/4, 7/8, 3/4": [(3, 4, 4), (2, 7, 8), (0, 3, 4)],
         "3/8 to 12/8": [(1, 3, 8), (5, 2, 4), (1, 9, 8), (0, 12, 8)]}


def bar_of(tick: int, song: list[tuple[int, int, int]]) -> Fraction:
    """The rule: whole bars of each signature in turn, then the part of the bar the tick is in."""
    at, bar = Fraction(ONE), Fraction(1)
    for bars, top, bottom in song:
        size = Fraction(WHOLE * top, bottom)
        if not bars or tick < at + bars * size:
            return bar + (tick - at) / size
        at, bar = at + bars * size, bar + bars
    raise AssertionError("the last signature holds to the end")


def in_meter(data: bytes, song: list[tuple[int, int, int]]) -> bytes:
    data, at = set_time_signature(data, *song[0][1:]), ONE
    for (bars, top, bottom), following in zip(song, song[1:], strict=False):
        at += bars * WHOLE * top // bottom
        data = add_meter_change(data, at, *following[1:])
    return data


def bars(text: str) -> dict[int, str]:
    """The bar each numbered line of a listing prints."""
    return {int(m[1]): m[2] for ln in text.splitlines() if (m := re.match(r" +(\d+) .* bar +(-?[\d.]+)  ", ln))}


@_goldens.needs(BASE)
class DocumentedBarsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def song(self, name: str, rng: random.Random) -> Path:
        """BASE in the song's meter, its regions at any tick of the first dozen bars or so."""
        bundle = Path(shutil.copytree(source(BASE), self.root / name.replace("/", "-") / "Song.logicx"))
        file = bundle / "Alternatives/000/ProjectData"
        data = in_meter(file.read_bytes(), SONGS[name])
        for region in ("Inst 1", "v030-tone", "v030-tone2", "v030-tone_1"):
            number = next(loc.number for loc in listed(data) if loc.region.name == region)
            data = move_region(data, number, ONE + rng.choice((rng.randrange(40_000), 240 * rng.randrange(160))))
        file.write_bytes(data)
        return bundle

    def edited(self, command: str, bundle: Path, *argv) -> Path:
        out = bundle.parent / f"{command}{argv[0]}"
        code, text = run(command, bundle, *argv, "--out", out)
        self.assertEqual(code, 0, text)
        return out / bundle.name

    def listing(self, command: str, bundle: Path) -> dict[int, str]:
        code, text = run(command, bundle)
        self.assertEqual(code, 0, text)
        return bars(text)

    def test_the_sentence_is_the_one_in_the_doc(self):
        self.assertIn(SENTENCE, " ".join((ROOT / "docs/commands.md").read_text().split()))
        self.assertIn(PLACE, " ".join((ROOT / "CHANGELOG.md").read_text().split()))

    def test_every_region_and_event_is_listed_at_the_bar_of_the_songs_meter(self):
        for seed, name in enumerate(SONGS):
            with self.subTest(name):
                bundle = self.song(name, random.Random(seed))
                data = first_project_data(bundle)
                want = {loc.number: f"{float(bar_of(loc.region.start, SONGS[name])):.2f}" for loc in listed(data)}
                self.assertEqual(self.listing("regions", bundle), want)
                (region,) = read_midi(data)
                code, text = run("midi", bundle)
                self.assertEqual((code, list(bars(text).values())), (0, [f"{float(bar_of(region.start, SONGS[name])):.2f}"]))
                self.assertEqual(re.findall(r"^ +bar +(-?[\d.]+)  ch", text, re.M),
                                 [f"{float(bar_of(e.tick, SONGS[name])):.3f}" for e in region.events])

    def test_a_listed_bar_typed_into_move_is_the_listed_place(self):
        for seed, name in enumerate(SONGS):
            with self.subTest(name):
                bundle = self.song(name, random.Random(100 + seed))
                was = self.listing("regions", bundle)
                order = sorted(was)
                asked = dict(zip(order, [was[n] for n in order[1:] + order[:1]], strict=True))        # each to another's bar
                moved = self.edited("regions", bundle, *(a for n, bar in asked.items() for a in ("--move", f"{n}={bar}")))
                self.assertEqual(sorted(self.listing("regions", moved).values()), sorted(was.values()))
                self.assertEqual(self.listing("midi", moved), {1: asked[1]})

    def test_a_listed_bar_typed_into_split_is_the_listed_place(self):
        """The bar another region is listed at, inside the one that is split."""
        for seed, name in enumerate(SONGS):
            with self.subTest(name):
                rng = random.Random(200 + seed)
                bundle = self.song(name, rng)
                file = bundle / "Alternatives/000/ProjectData"
                number = {loc.region.name: loc.number for loc in listed(file.read_bytes())}
                split, other = "v030-tone2", "v030-tone"
                start = next(r.start for r in read_audio_regions(file.read_bytes()) if r.name == split)
                file.write_bytes(move_region(file.read_bytes(), number[other], start + rng.randrange(400, 1400)))
                was = self.listing("regions", bundle)
                number = {loc.region.name: loc.number for loc in listed(first_project_data(bundle))}
                cut = self.edited("regions", bundle, "--split", f"{number[split]}={was[number[other]]}")
                self.assertEqual(sorted(self.listing("regions", cut).values()), sorted([*was.values(), was[number[other]]]))

    def test_a_take_folder_and_each_take_in_it_are_listed_at_the_bar_of_the_songs_meter(self):
        for seed, name in enumerate(SONGS):
            with self.subTest(name):
                rng, song = random.Random(400 + seed), SONGS[name]
                bundle = self.song(name, rng)
                file = bundle / "Alternatives/000/ProjectData"
                pairs = [r.record_key for r in read_audio_regions(file.read_bytes())]
                start, into = ONE + rng.randrange(60_000), [t + rng.randrange(20_000) for t in (0, 20_000, 0)]
                file.write_bytes(with_take_folder(file.read_bytes(), track="Audio 2", start=start, plays=1,
                                                  lanes=[[(*pairs[0], into[0]), (*pairs[1], into[1])], [(*pairs[2], into[2])]]))
                ticks = [start, *(start + t for t in into)]
                code, text = run("takes", bundle)
                self.assertEqual((code, re.findall(r" bar +(-?[\d.]+)", text)), (0, [f"{float(bar_of(t, song)):.2f}" for t in ticks]), text)
                code, text = run("takes", bundle, "--json")
                (folder,) = json.loads(text)["take_folders"]
                got = [folder["bar"], *(r["bar"] for lane in folder["lanes"] for r in lane["regions"])]
                self.assertEqual((code, [round(bar, 9) for bar in got]), (0, [round(float(bar_of(t, song)), 9) for t in ticks]))
                for verb in ("--flatten", "--unpack"):
                    code, text = run("takes", bundle, verb, "--plan")
                    self.assertEqual((code, re.findall(r" at bar (\S+) ", text)), (0, [f"{float(bar_of(start, song)):g}"]), text)

    def test_a_region_another_alternative_lacks_is_named_at_its_listed_bar(self):
        for seed, name in enumerate(SONGS):
            bundle = self.song(name, random.Random(300 + seed))
            was = self.listing("regions", bundle)
            shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives/001")
            file = bundle / "Alternatives/001/ProjectData"
            here = {loc.region.name: loc for loc in listed(file.read_bytes())}
            for command, flag, region in (("regions", "--mute", "v030-tone"), ("midi", "--transpose", "Inst 1")):
                loc = here[region]
                file.write_bytes(move_region(first_project_data(bundle), loc.number, loc.region.start + 90_000))
                with self.subTest(name, command=command):
                    code, text = run(command, bundle, flag, str(loc.number) if command == "regions" else "1=12", "--out", bundle.parent / "refused")
                    self.assertEqual((code, re.findall(r"alternative 001 has no region '(.+)' on '.+' at bar (\S+)", text)), (1, [(region, was[loc.number])]), text)


if __name__ == "__main__":
    unittest.main()
