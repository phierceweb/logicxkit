"""What each command that writes a copy copies when it is given a song's folder, run as a user runs it: the folder and
all in it when the recordings are there beside the project (an `Audio Files` folder); with none there, the commands of
`THE_PROJECT_ALONE` copy the project and the others still copy the folder. Each command line edits the save it is given."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _beats
import _cliwalk
import _goldens
from _audio import tone
from _cli import run
from test_cmd_quantize_drums import KICK_BEATS, clicks
from test_documented_plan import CASES, UNPLAYED

from logicxkit.logic import cli
from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.mixer.chains import channel_references

NO_COPY = {"image", "patch", "strip-save"}                  # their --out is a file or a patch of their own
THREE, INSTRUMENT, NOTES = "tracks-three-audio-logic", "tracks-instrument-logic", "midi-two-notes-logic"
BASE, REFERENCE = "controlbar-base", "strip-reference-library-logic"
DRUMS = "midi-write-resave-logic"                           # Audio 1 and 2, the instrument track Untitled, a section Intro
WITH_AUDIO = {"clicks": DRUMS, "a tone": THREE}             # that sound on Audio 1, made here
LEFTOVER = "Media/Audio Files/unplayed.wav"                 # on disk in "leftover", made here from UNPLAYED
# command -> (the saves it reads, the song first; its arguments, {0} the song's folder, {1} the other, {tmp} a folder of its own)
COMMANDS = CASES | {
    "apply-template": ((BASE, "controlbar-pause-on"), ("{1}", "{0}")),
    "arrangement": ((THREE,), ("{0}", "--add", "1:4:Verse")),
    "automation": ((THREE,), ("{0}", "--set", "Audio 1:Volume=90@1,60@3")),
    "beats compose": ((NOTES,), ("{0}", "--track", "Inst 1", "--group", "test kit", "--fills", "--db", "{tmp}/library.sqlite")),
    "beats generate": ((NOTES,), ("{0}", "--track", "Inst 1", "--bar", "5", "--meter", "4/4", "--bars", "2", "--seed", "3",
                                  "--db", "{tmp}/library.sqlite")),
    "beats place": ((INSTRUMENT,), ("{0}", "{beat}", "--track", "Inst 1", "--bar", "1", "--db", "{tmp}/library.sqlite")),
    "chains": ((REFERENCE,), ("{0}", "--config", "{tmp}/chains.json")),
    "controlbar": ((BASE,), ("{0}", "--show", "Pause")),
    "drums-to-midi": (("clicks",), ("{0}", "--hit", "Audio 1=kick", "--track", "Untitled")),
    "files": (("leftover",), ("{0}", "--clean")),
    "group": ((THREE,), ("{0}", "--create", "Drums", "--track", "Audio 1")),
    "header": (("header-00",), ("{0}", "--hide", "Mute")),
    "levels": (("levels-resave-logic",), ("{0}", "--fader", "Audio 1=-6")),
    "levels --to": (("levels-resave-logic", THREE), ("{1}", "--to", "{0}", "--by", "label")),
    "markers": (("markers-edits-resave-logic",), ("{0}", "--delete", "1")),
    "metronome": ((BASE,), ("{0}", "--set", "Simple mode=on")),
    "midi": ((NOTES,), ("{0}", "--transpose", "1=12")),
    "modes": ((BASE,), ("{0}", "--set", "Cycle=on")),
    "quantize-drums": (("clicks",), ("{0}", "--track", "Audio 1", "--ref", "Audio 1", "--grid", "16")),
    "regions": ((NOTES,), ("{0}", "--mute", "1")),
    "retrack": ((REFERENCE,), ("{0}", "--channel", "Audio 1=Kick.cst")),
    "retrack --map": ((REFERENCE,), ("{0}", "--map", "{tmp}/map.json")),
    "settings": (("translate-proq",), ("{0}", "--channel", "Audio 2", "--at", "4", "--set", "band 3=bell 1000 Hz +2 dB Q 1")),
    "signature": ((BASE,), ("{0}", "--time", "3/4")),
    "songs": (("a tone",), ("{0}", "{tmp}/setlist.txt", "--track", "Audio 1", "--min-song", "1")),
    "split-sections": (("clicks",), ("{0}", "--section", "Intro", "--track", "Audio 1", "--to", "Audio 2")),
    "stacks": (("stack-folder-logic",), ("{0}", "--convert", "Sub 1")),
    "strip-silence": (("clicks",), ("{0}", "--track", "Audio 1")),
    "swap-plugin": (("stockfx-dynamics2-mono",), ("{0}", "--from", "Compressor", "--to", "Rotor Cabinet", "--no-translate")),
    "tempo": ((BASE,), ("{0}", "--set", "110")),
    "toolbar": (("toolbar-all-logic",), ("{0}", "--hide", "Crop")),
    "tracking-chains": (("inserts-native-all-logic",), ("{0}",)),
    "width": ((THREE,), ("{0}", "--stereo", "Audio 1")),
}
THE_PROJECT_ALONE = {
    "arrangement", "automation", "beats compose", "beats generate", "beats place", "controlbar", "header", "markers",
    "metronome", "midi", "modes", "regions", "signature", "stacks", "swap-plugin", "tempo", "toolbar", "tracking-chains",
    "width"}
BESIDE = ("notes.txt", ".hidden", "Bounces/mix.wav", "Bounces/July/mix 2.wav")
RECORDINGS = ("Audio Files/take.wav", "Audio Files/Vox/take 2.wav")


def files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


SAVES = (DRUMS, *sorted({key for keys, _argv in COMMANDS.values() for key in keys} - {*WITH_AUDIO, "leftover"} | {UNPLAYED}))


class Made:
    """What the command lines name besides a save: made once for a test class."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.beat = _beats.beat(_beats.index(cls.tmp), "Intro")["id"]
        (strip,) = channel_references(first_project_data(_goldens.path(REFERENCE))).values()
        (cls.tmp / "setlist.txt").write_text("One\n")
        (cls.tmp / "chains.json").write_text(json.dumps({"chains": {strip: {"eq": {"hpf": {"freq": 80}}}}}))
        (cls.tmp / "map.json").write_text(json.dumps({"mapping": {strip: "Kick.cst"}, "category": "Drums"}))
        (cls.tmp / "strips/Drums").mkdir(parents=True)
        (cls.tmp / "strips/Drums/Kick.cst").write_bytes(b"")
        clicks(cls.tmp / "clicks.wav", KICK_BEATS)
        tone(cls.tmp / "a tone.wav", 6)
        cls.made = {}
        for sound, key in WITH_AUDIO.items():
            code, text = run("regions", _goldens.path(key), "--audio", f"Audio 1:1:{cls.tmp / sound}.wav", "--out", cls.tmp / sound)
            assert code == 0, text
            (cls.made[sound],) = (cls.tmp / sound).iterdir()
        cls.made["leftover"] = shutil.copytree(_goldens.path(UNPLAYED), cls.tmp / "leftover/Song.logicx")
        (cls.made["leftover"] / LEFTOVER).parent.mkdir(parents=True)
        (cls.made["leftover"] / LEFTOVER).write_bytes(b"RIFF")
        strips = mock.patch.dict(os.environ, LOGICXKIT_STRIP_ROOT=str(cls.tmp / "strips"))
        strips.start()
        cls.addClassCleanup(strips.stop)

    def source(self, key: str) -> Path:
        return self.made.get(key) or _goldens.path(key)


@_goldens.needs(*SAVES)
class GivenAFolderTest(Made, unittest.TestCase):
    def test_every_command_that_writes_a_copy_is_here(self):
        writers = {name for name, action in _cliwalk.arguments(cli.main) if action.dest == "out"}
        self.assertEqual(sorted({name.split(" --")[0] for name in COMMANDS}), sorted(writers - NO_COPY))

    def test_it_copies_the_folder_with_its_recordings_and_without_them_what_it_says(self):
        for command, (keys, argv) in COMMANDS.items():
            for recordings in (True, False):
                with self.subTest(command, recordings=recordings), tempfile.TemporaryDirectory() as tmp:
                    song, out = Path(tmp, "in/Song"), Path(tmp, "out")
                    shutil.copytree(self.source(keys[0]), song / "Song.logicx")
                    before = files(song / "Song.logicx")
                    beside = {name: name.encode() for name in BESIDE + (RECORDINGS if recordings else ())}
                    for name, held in beside.items():
                        (song / name).parent.mkdir(parents=True, exist_ok=True)
                        (song / name).write_bytes(held)
                    code, text = run(*command.split(" --")[0].split(), *(
                        a.format(song, self.source(keys[-1]), tmp=self.tmp, beat=self.beat) for a in argv), "--out", out)
                    self.assertEqual(code, 0, text)
                    prefix = "CLAUDE migrated - " if command == "migrate" else ""
                    alone = not recordings and command in THE_PROJECT_ALONE
                    self.assertEqual([p.name for p in out.iterdir()], ["Song.logicx" if alone else f"{prefix}Song"])
                    copy = out if alone else out / f"{prefix}Song"
                    held, bundle = files(copy), f"{prefix}Song.logicx/"
                    after = {name.removeprefix(bundle): held.pop(name) for name in list(held) if name.startswith(bundle)}
                    self.assertEqual(held, {} if alone else beside)
                    self.assertEqual(before.keys() - after.keys(), {LEFTOVER} if command == "files" else set())
                    self.assertNotEqual(after, before, text)


if __name__ == "__main__":
    unittest.main()
