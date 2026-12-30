"""Generated take folders over one save: fifteen audio regions of five files on three tracks (`_files_cases.base`), dealt to the
lanes of up to three folders (`_takes.with_take_folder`)."""

import random
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from _cli import run
from _files_cases import TRACKS, base

from logicxkit.logic.services.midi.midi import MIDI_ENTRY
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, AudioRegion, read_audio_regions
from logicxkit.logic.services.regions.fades import Fade
from logicxkit.logic.services.regions.region_params import RegionParams
from logicxkit.logic.services.song.events import BAR_ONE

MUTED, LOOPED = (0x01, 0), (0x10, 0x02)            # the `+12` and `+13` of a folder's own entry
NOT_AUDIO, BESIDE = "not audio", "one take that is not audio, beside audio, and nothing else in the way"
NAMES = ("Takes", "", "Prises é", "テイク", "x" * 91, "a 'b' \"c\"")


class Folders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        data = base(cls("run"), cls.root)
        cls.regions = {r.record_key: r for r in read_audio_regions(data)}
        cls.save = next((cls.root / "cut-2").glob("*.logicx"))

    def folders(self, rng: random.Random) -> list[dict]:
        left, out = rng.sample(sorted(self.regions), len(self.regions) - 1), []      # one stays on its track, a lane's entry is made like it
        for start in rng.sample(range(-16, 4000), rng.choice((0, 1, 1, 2, 3))):
            sizes = [min(len(left), rng.choice((0, 1, 1, 2, 3))) for _ in range(rng.randint(1, 5))]
            lanes = [[(*left.pop(), 480 * rng.randint(0, 40)) for _ in range(min(size, len(left)))] for size in sizes]
            out.append({"track": rng.choice(TRACKS), "lanes": lanes, "plays": rng.choice((1, *range(1, len(lanes) + 1), 9)),
                        "start": BAR_ONE + 240 * start, "name": rng.choice(NAMES), "kind": rng.choice((AUDIO_ENTRY,) * 9 + (MIDI_ENTRY,))})
        return out

    def dealt(self, rng: random.Random, odd: bool = False) -> list[dict]:
        """`folders` with comps, whole takes, a playing lane that holds audio more often, a mute or loop, and takes with data of their own."""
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
        beside = [(f, k, pair[:2]) for f in folders for k, lane in enumerate(f["lanes"], 1) if len(lane) > 1 for pair in lane]
        if odd and beside:
            f, lane, pair = rng.choice(beside)
            f["own"], f["own_lane"] = {pair: NOT_AUDIO}, lane
        return folders

    def shape(self, rng: random.Random, folders: list[dict]) -> None:
        """Fades with a curve each, a gain and a delay on half the regions, no two values of one alike."""
        for f in folders:
            f["shaped"] = {p[:2]: (rng.randint(1, 200), rng.choice((-60, 25)), rng.randint(201, 400), rng.choice((-99, 40)), rng.choice((-7, 3)),
                                   rng.choice((-480, 120))) for lane in f["lanes"] for p in lane if rng.random() < 0.5}

    def region(self, f: dict, pair: tuple[int, int]) -> AudioRegion:
        """The region of ``pair`` as folder ``f`` holds it."""
        if pair not in f.get("shaped", {}):
            return self.regions[pair]
        in_ms, in_curve, out_ms, out_curve, gain, delay = f["shaped"][pair]
        return replace(self.regions[pair], fade=Fade(in_ms=in_ms, in_curve=in_curve, out_ms=out_ms, out_curve=out_curve),
                       params=RegionParams(gain_tenths=10 * gain, delay=delay))

    @staticmethod
    def one_not_audio(folders: list[dict], refuses) -> bool:
        odd = [NOT_AUDIO in f.get("own", {}).values() for f in folders]
        return any(odd) and not any(refuses(f | {"own": {}} if other else f) for f, other in zip(folders, odd, strict=True))

    def read(self, *argv) -> str:
        code, text = run(*argv)
        self.assertEqual(code, 0, text)
        return text
