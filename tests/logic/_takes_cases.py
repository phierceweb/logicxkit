"""Generated take folders over one save: fifteen audio regions of five files on three tracks (`_files_cases.base`), dealt to the
lanes of up to three folders (`_takes.with_take_folder`)."""

import random
import tempfile
import unittest
from pathlib import Path

from _cli import run
from _files_cases import TRACKS, base

from logicxkit.logic.services.midi.midi import MIDI_ENTRY
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, read_audio_regions
from logicxkit.logic.services.song.events import BAR_ONE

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

    def read(self, *argv) -> str:
        code, text = run(*argv)
        self.assertEqual(code, 0, text)
        return text
