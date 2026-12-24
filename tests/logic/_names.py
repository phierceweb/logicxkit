"""A save beside the same one with a name two tracks share: what a command does to each, told in the same words."""

import json
import tempfile
import unittest
from pathlib import Path

from _cli import run, written

LONG = {"Audio 1": "Gtr (Audio 1)", "Audio 2": "Gtr (Audio 2)"}


def flat(text: str) -> str:
    """``text`` with each long name put back to the track's own, and runs of spaces, which a longer name moves, as one."""
    for own, long in LONG.items():
        text = text.replace(long, own)
    return "\n".join(" ".join(line.split()) for line in text.splitlines())


class Saves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root, cls.runs = Path(tmp.name), 0

    @classmethod
    def write(cls, command: str, bundle, *argv) -> Path:
        cls.runs += 1
        return written(cls("run"), command, bundle, *argv, out=cls.root / f"made-{cls.runs}")

    @classmethod
    def twins(cls, own: Path) -> Path:
        """``own`` with Audio 1 and Audio 2 both called Gtr."""
        return cls.write("rename", own, "--track", "Audio 1=Gtr", "--track", "Audio 2=Gtr")

    def regions(self, bundle: Path) -> list[dict]:
        """Every region of ``bundle``, a MIDI one with its events, its track by its row."""
        audio, midi = (json.loads(run(command, bundle, "--json")[1]) for command in ("regions", "midi"))
        return [{k: v for k, v in r.items() if k != "track"} for r in (*audio["audio"], *midi)]

    def outcome(self, command: str, bundle: Path, *argv) -> dict:
        type(self).runs += 1
        out = self.root / f"out-{self.runs}"
        code, text = run(command, bundle, *argv, "--out", out)
        copies = sorted(out.glob("*.logicx"))
        return {"code": code, "said": flat(text.replace(str(out), "OUT").replace(str(bundle.parent), "IN")),
                "wrote": self.regions(copies[0]) if copies else None,
                "sections": run("arrangement", copies[0])[1] if copies else None}

    def as_under_its_own_name(self, command: str, own: Path, twins: Path, *argv) -> dict:
        """The outcome on ``twins`` with each track named by its strip, held to the one on ``own``."""
        want = self.outcome(command, own, *argv)
        self.assertEqual(self.outcome(command, twins, *(LONG.get(a, a) for a in argv)), want)
        return want
