"""The recording `strip-silence`, `songs`, `quantize-drums` and `drums-to-midi` read for a region: the file its record names, as a
comp's `Kick: Comp A` plays `Kick - Comp A merged.wav`, beside a newer take of the region's name."""

import shutil
import unittest
from pathlib import Path

import _goldens
from _audio import sound_gap_sound
from _cli import data
from _names import Saves
from _quantize import marker_blocks

DRUMS, THREE = "midi-write-resave-logic", "tracks-three-audio-logic"
OWN, NEWER = "Kick - Comp A merged.wav", "Kick#02.wav"
GAPS = {"own": (3.0, 3.0), "the same length": (2.5, 3.5), "another length": (2.0, 2.5)}      # seconds, between three sounds of one


@_goldens.needs(DRUMS, THREE)
class RegionRecordingTest(Saves):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        (cls.root / "setlist.txt").write_text("One\nTwo\nThree\n")
        cls.sounds = {sound: sound_gap_sound(cls.root / f"{sound}.wav", gap=gap) for sound, gap in GAPS.items()}
        made = {sound: {base: cls.comped(base, bar, sound) for base, bar in ((DRUMS, 7), (THREE, 1))} for sound in ("own", "the same length")}
        cls.saves, cls.of_the_newer_sound = made["own"], made["the same length"]
        cls.commands = {"strip-silence": (DRUMS, "--track", "Audio 1", "--min-gap", "1"),
                        "songs": (THREE, cls.root / "setlist.txt", "--track", "Audio 1", "--min-stop", "2", "--merge", "0.5", "--min-song", "0.5"),
                        "quantize-drums": (DRUMS, "--track", "Audio 1", "--ref", "Audio 1"),
                        "drums-to-midi": (DRUMS, "--hit", "Audio 1=kick", "--track", "Untitled")}

    @classmethod
    def comped(cls, base: str, bar: int, sound: str) -> Path:
        """``base`` with ``sound`` on Audio 1 as a comp leaves it."""
        folder = cls.root / f"{base} {sound}"
        folder.mkdir()
        wav = shutil.copy(cls.sounds[sound], folder / OWN)
        save = cls.write("regions", base, "--audio", f"Audio 1:{bar}:{wav}")
        number = next(r["number"] for r in cls("run").regions(save) if r.get("name") == Path(OWN).stem)
        return cls.write("regions", save, "--rename", f"{number}=Kick: Comp A")

    def regions(self, bundle: Path) -> list[dict]:
        """As `Saves` has them, with their flex markers and less the folder a file's record names, which is each save's own."""
        held = [{**r, "file": r.get("file") and {k: v for k, v in r["file"].items() if k != "folder"}} for r in super().regions(bundle)]
        return [*held, {"flex": [list(blocks) for blocks in marker_blocks(data(bundle)).values()]}]

    def beside(self, save: Path, sound: str | None, *, own: bool = True) -> Path:
        """``save`` with ``sound`` in its audio folder as a newer take, and with or without the region's own recording."""
        type(self).runs += 1
        copy = Path(shutil.copytree(save, self.root / f"beside-{self.runs}" / save.name))
        recording = next(copy.rglob(OWN))
        if sound:
            shutil.copy(self.sounds[sound], recording.with_name(NEWER))
        if not own:
            recording.unlink()
        return copy

    def test_a_newer_take_of_its_name_changes_nothing(self):
        for command, (base, *argv) in self.commands.items():
            want = self.outcome(command, self.beside(self.saves[base], None), *argv)
            self.assertEqual((want["code"], want["wrote"] is None), (0, False), want)
            other = self.outcome(command, self.of_the_newer_sound[base], *argv)
            self.assertEqual(other["code"], 0, other)
            self.assertNotEqual((want["wrote"], want["sections"]), (other["wrote"], other["sections"]))      # the two sounds tell
            for length in ("the same length", "another length"):
                with self.subTest(command, length=length):
                    self.assertEqual(self.outcome(command, self.beside(self.saves[base], length), *argv), want)

    def test_with_its_own_recording_gone_the_newest_take_of_its_name_is_read(self):
        for command, (base, *argv) in self.commands.items():
            with self.subTest(command):
                got = self.outcome(command, self.beside(self.saves[base], "the same length", own=False), *argv)
                want = self.outcome(command, self.of_the_newer_sound[base], *argv)
                self.assertEqual((got["code"], got["wrote"], got["sections"]), (0, want["wrote"], want["sections"]), got)
        base, *argv = self.commands["strip-silence"]
        got = self.outcome("strip-silence", self.beside(self.saves[base], "another length", own=False), *argv)
        self.assertEqual((got["code"], got["wrote"]), (1, None))
        self.assertIn("it is not the file the project plays", got["said"])

    def test_the_audio_folder_given_is_read_first_for_that_recording(self):
        given, takes = self.root / "given", self.root / "takes"
        given.mkdir(), takes.mkdir()
        shutil.copy(self.sounds["the same length"], given / OWN)
        shutil.copy(self.sounds["the same length"], takes / NEWER)
        for command, (base, *argv) in self.commands.items():
            for folder, save in ((given, self.of_the_newer_sound[base]), (takes, self.saves[base])):
                with self.subTest(command, folder=folder.name):
                    got = self.outcome(command, self.saves[base], *argv, "--audio", folder)
                    self.assertEqual(got, self.outcome(command, save, *argv))


if __name__ == "__main__":
    unittest.main()
