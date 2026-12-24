"""The sentences `docs/commands.md` and the CHANGELOG state for a track that holds a take folder, held word for word
beside their rule. The rule is run through `regions` with every edit it has, on every region beside a folder, and
through each command that works on audio tracks, on a track holding a folder alone and one holding regions as well."""

import argparse
import json
import tempfile
import unittest
from itertools import count
from pathlib import Path

import _goldens
from _audio import tone
from _cli import run, wrapped, written
from _takes import bundle_with_takes, recorded, without_regions
from test_cmd_quantize_drums import KICK_BEATS, clicks

from logicxkit.logic._regions_cmd import register
from logicxkit.logic.services.song.events import BAR_ONE

REGIONS, DRUMS, THREE = "regions-a04-audio-split-logic", "midi-write-resave-logic", "tracks-three-audio-logic"
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (("docs/commands.md",
              "`regions --move`, `--to-track` and `--audio` and `split-sections --to` refuse a track that holds a take "
              "folder and name the folder's bar. Every other edit of a region beside a "
              "folder does what it does without one, and the folder stays as it is."),
             ("docs/commands.md",
              "`strip-silence`, `split-sections`, `songs`, `drums-to-midi` and `quantize-drums` refuse a track that holds a "
              "take folder and no audio region of its own, naming it; where the track has regions beside the folder they "
              "work on those and leave the folder as it is."),
             ("CHANGELOG.md",
              "`regions --move`, `--to-track` and `--audio`, and `split-sections --to`, refuse a track that holds a take "
              "folder, naming its bar."),
             ("CHANGELOG.md",
              "`strip-silence`, `split-sections`, `songs`, `drums-to-midi` and `quantize-drums` refuse a track that holds a "
              "take folder and no audio region of its own, naming it."))
MOVE = {"move": "9"}
EDITS = ({"to-track": "Audio 1"}, {"trim": ":0.1"}, {"split": "{inside}"}, {"crossfade": ""},        # each group in one run
         {"loop": "on", "mute": "on", "rename": "Take 9", "colour": "30"},
         {"fade-in": "10", "fade-out": "20:5:x", "gain": "3", "delay": "10", "transpose": "2", "fine-tune": "5", "reverse": "on"})


def flags() -> list[str]:
    """Every edit `regions` has, from its parser."""
    sub = argparse.ArgumentParser().add_subparsers()
    register(sub)
    return [a.option_strings[0][2:] for a in sub.choices["regions"]._actions if a.dest == "edits"]


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(name, sentence=sentence[:60]):
                self.assertIn(sentence, " ".join((ROOT / name).read_text().split()))


class Rule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root, cls.asserts, cls.outs = Path(tmp.name), cls("run"), map("out-{}".format, count())

    def listing(self, command: str, bundle: Path) -> dict:
        code, text = run(command, bundle, "--json")
        self.assertEqual(code, 0, text)
        return json.loads(text)

    def outcome(self, command: str, bundle: Path, *argv) -> dict:
        """What ``command`` said and wrote, the folders and the places it wrote to left out."""
        out = self.root / next(self.outs)
        code, text = wrapped(command, bundle, *argv, "--out", out)
        said = [line for line in text.replace(str(out), "OUT").splitlines() if line]
        copies = sorted(out.glob("*.logicx"))
        if not copies:
            return {"code": code, "said": said, "wrote": None}
        self.assertEqual(self.listing("takes", copies[0]), self.listing("takes", bundle), "the folder changed")
        held = self.listing("regions", copies[0])
        held.pop("take_folders")
        return {"code": code, "said": said, "wrote": held,
                "sections": run("arrangement", copies[0]) if command == "songs" else None}

    def refusal(self, command: str, bundle: Path, *argv) -> str:
        got = self.outcome(command, bundle, *argv)
        self.assertEqual((got["code"], got["wrote"]), (1, None), got)
        return "\n".join(got["said"])


@_goldens.needs(REGIONS)
class EditsBesideAFolderTest(Rule):
    """Regions 1 (MIDI, on Untitled), 2 (Audio 2) and 3 to 5 (Audio 3), a folder on each one's track in turn."""

    ON = {1: "Untitled", 2: "Audio 2", 3: "Audio 3", 4: "Audio 3", 5: "Audio 3"}
    INSIDE = {1: "3.1", 2: "2.3", 3: "1.2", 4: "1.2", 5: "1.6"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.made, cls.a, cls.b = recorded(cls.asserts, REGIONS, cls.root, "Audio 1")

    def held(self, track: str) -> Path:
        """The save with a comp of the two takes on ``track``, from bar 6."""
        a, b = self.a, self.b
        return bundle_with_takes(self.made, self.root / self.id() / track / "Song.logicx", {
            "track": track, "lanes": [[(a, 0, 0)], [(b, 0, 0)], [(a, 1, 0), (b, 1, 1920)]], "plays": 3, "start": BAR_ONE + 5 * 3840})

    def without(self) -> Path:
        """The same save with the takes on no track and no folder."""
        bundle = bundle_with_takes(self.made, self.root / "without/Song.logicx")
        data_file = bundle / "Alternatives/000/ProjectData"
        data_file.write_bytes(without_regions(data_file.read_bytes(), {(slot, piece) for slot in (self.a, self.b) for piece in (0, 1)}))
        return bundle

    def test_every_edit_of_every_region(self):
        self.assertEqual(sorted(flags()), sorted(flag for group in (MOVE, *EDITS) for flag in group))
        without = self.without()
        for track in sorted(set(self.ON.values())):
            held = self.held(track)
            for n in (n for n, on in self.ON.items() if on == track):
                for group in (MOVE, *EDITS):
                    edits = [a for flag, value in group.items() for a in (f"--{flag}", f"{n}={value.format(inside=self.INSIDE[n])}")]
                    with self.subTest(region=n, edits=edits):
                        if group is MOVE:
                            self.assertRegex(self.refusal("regions", held, *edits), rf"'{track}' holds a take folder at bar 6\b")
                        else:
                            self.assertEqual(self.outcome("regions", held, *edits), self.outcome("regions", without, *edits))

    def test_no_region_arrives_on_its_track(self):
        wav = tone(self.root / "new.wav")
        held = self.held("Audio 2")
        for name, command, *argv in (("to-track", "regions", "--to-track", "3=Audio 2"),
                                     ("to-track by its strip", "regions", "--to-track", "3=Audio 2 (Audio 2)"),
                                     ("audio", "regions", "--audio", f"Audio 2:1:{wav}"),
                                     ("split-sections", "split-sections", "--section", "Intro", "--track", "Audio 3", "--to", "Audio 2")):
            with self.subTest(name):
                self.assertRegex(self.refusal(command, held, *argv), r"'Audio 2' holds a take folder at bar 6\b")


@_goldens.needs(DRUMS, THREE)
class AudioCommandsTest(Rule):
    """Clicks on Audio 1 and Audio 3, then two takes of their own: in a folder beside Audio 1's, and in one alone on Audio 2."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in ("clicks", "others"):
            clicks(cls.root / f"{name}.wav", KICK_BEATS)
        (cls.root / "setlist.txt").write_text("One\n")
        cls.drums, cls.three = cls.saves(DRUMS, 7), cls.saves(THREE, 1)    # DRUMS's Intro ends inside the clicks

    @classmethod
    def saves(cls, base: str, bar: int) -> dict[str, Path]:
        """``base`` with the clicks from ``bar``: ``without`` a folder, with one ``beside`` them and one ``alone``."""
        root = cls.root / base
        made = written(cls.asserts, "regions", base, "--audio", f"Audio 1:{bar}:{cls.root / 'clicks.wav'}",
                       "--audio", f"Audio 3:{bar}:{cls.root / 'others.wav'}", out=root / "clicks")
        made, a, b = recorded(cls.asserts, made, root, "Audio 3")
        folder = {"lanes": [[(a, 0, 0)], [(b, 0, 0)], [(a, 1, 0), (b, 1, 1920)]], "plays": 3, "start": BAR_ONE + 19 * 3840}
        saves = {name: bundle_with_takes(made, root / name / "Song.logicx", *([{"track": track, **folder}] if track else []))
                 for name, track in (("without", None), ("beside", "Audio 1"), ("alone", "Audio 2"))}
        data_file = saves["without"] / "Alternatives/000/ProjectData"
        data_file.write_bytes(without_regions(data_file.read_bytes(), {(slot, piece) for slot in (a, b) for piece in (0, 1)}))
        return saves

    def commands(self, track: str, *more: str) -> dict[str, tuple]:
        """Each command on ``track`` and the tracks ``more``, with the save it has something to do on."""
        drums, three = self.drums, self.three
        tracks = [a for name in (track, *more) for a in ("--track", name)]
        terms = zip((track, *more), ("kick", "snare"), strict=False)
        return {"strip-silence": (drums, *tracks), "split-sections": (drums, "--section", "Intro", *tracks),
                "songs": (three, self.root / "setlist.txt", *tracks, "--min-song", "0.5"),
                "drums-to-midi": (drums, *(a for name, term in terms for a in ("--hit", f"{name}={term}")), "--track", "Untitled"),
                "quantize-drums": (drums, *tracks, "--ref", (track, *more)[-1])}

    def test_regions_beside_a_folder_are_worked_on_as_without_it(self):
        for command, (saves, *argv) in self.commands("Audio 1").items():
            with self.subTest(command):
                want = self.outcome(command, saves["without"], *argv)
                self.assertEqual((want["code"], want["wrote"] is None), (0, False), want)       # it has something to do
                self.assertEqual(self.outcome(command, saves["beside"], *argv), want)

    def test_a_track_not_named_keeps_its_regions(self):
        def others(listing: dict) -> list[dict]:
            return [{k: v for k, v in r.items() if k != "number"} for r in listing["audio"] if r["track"] == "Audio 3"]
        for command, (saves, *argv) in self.commands("Audio 1").items():
            with self.subTest(command):
                held = others(self.listing("regions", saves["beside"]))
                self.assertEqual((len(held), others(self.outcome(command, saves["beside"], *argv)["wrote"])), (1, held))

    def test_a_folder_beside_regions_changes_nothing_for_a_track_named_with_its_strip(self):
        plain = self.commands("Audio 1")
        for command, (saves, *argv) in self.commands("Audio 1 (Audio 1)").items():
            with self.subTest(command):
                got = self.outcome(command, saves["beside"], *argv)
                self.assertEqual(got, self.outcome(command, saves["without"], *argv))
                by_name = self.outcome(command, saves["beside"], *plain[command][1:])
                self.assertEqual((got["code"], got["wrote"], got["sections"]), (0, by_name["wrote"], by_name["sections"]))
                self.assertIsNotNone(got["wrote"], got)

    def test_a_folder_alone_is_refused_whatever_the_other_tracks_hold(self):
        for track, *also in (("Audio 2",), ("Audio 2", "Audio 1"), ("Audio 2 (Audio 2)",)):
            for command, (saves, *argv) in self.commands(track, *also).items():
                with self.subTest(command, track=track, also=also):
                    said = self.refusal(command, saves["alone"], *argv)
                    self.assertIn(f"{track!r} holds a take folder and no audio region of its own", said)

    def test_a_reference_track_too(self):
        said = self.refusal("strip-silence", self.drums["alone"], "--track", "Audio 1", "--ref", "Audio 2")
        self.assertIn("'Audio 2' holds a take folder and no audio region of its own", said)


if __name__ == "__main__":
    unittest.main()
