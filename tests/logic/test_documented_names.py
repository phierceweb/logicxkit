"""The sentences `docs/commands.md` states for a name two tracks share, held word for word beside their rule: the commands
that write refuse it with the choices, a listing shows both, and the name with its strip is the one track. The rule is
run with each kind of track that may share an audio track's name, and through every option that takes a track, which
are held against the parser."""

import json
import re
import unittest
from pathlib import Path

import _cliwalk
import _goldens
from _audio import sound_gap_sound, tone
from _cli import run
from _names import Saves

from logicxkit.logic import cli

DRUMS = "midi-write-resave-logic"                  # Audio 1 to 3, the instrument track Untitled, the section Intro
PLAYERS = "sessionplayer-track-logic"
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (
    "Where two tracks share a name, or a stack header shares one with a track, add the mixer label in parentheses: "
    "`Drums (Sub 1)`.",
    "`strip-silence`, `split-sections` and `songs` refuse a name two tracks share, and one track given by two names, "
    "and say what the choices are; `regions`, `midi` and `takes` list what every track of the name holds.",
    "With `--track`, a name two tracks holding MIDI share is refused, and the choices are listed.")
# (command, option) -> the arguments that name `Twin`, the name of both Audio 1 and Audio 2; `Untitled` is an instrument track
REFUSED = {
    ("automation", "--set"): ("Twin:Volume=90@1",),
    ("automation", "--copy"): ("Twin:Volume->Audio 3",),
    ("automation", "--clear"): ("Twin:Volume",),
    ("add-track", "--after"): ("Twin", "--name", "Room"),
    ("add-track", "--duplicate"): ("Twin",),
    ("colour", "--track"): ("Twin=5",),
    ("drums-to-midi", "--hit"): ("Twin=kick", "--track", "Untitled"),
    ("drums-to-midi", "--track"): ("Twin", "--hit", "Audio 3=kick"),
    ("group", "--assign"): ("Twin=1",),
    ("group", "--track"): ("Twin", "--create", "Both"),
    ("hide", "--track"): ("Twin",),
    ("midi", "--copy-region"): ("1=Twin:20",),
    ("midi", "--region"): ("Twin:20:1",),
    ("quantize-drums", "--track"): ("Twin", "--track", "Audio 3", "--ref", "Audio 3"),
    ("regions", "--audio"): ("Twin:20:{wav}",),
    ("regions", "--to-track"): ("2=Twin",),
    ("rename", "--track"): ("Twin=Other",),
    ("reorder", "--move"): ("Twin:before:Audio 3",),
    ("songs", "--track"): ("{setlist}", "--track", "Twin"),
    ("split-sections", "--to"): ("Twin", "--track", "Audio 3", "--section", "Intro"),
    ("split-sections", "--track"): ("Twin", "--section", "Intro"),
    ("stack-create", "--track"): ("Twin", "--track", "Audio 3", "--name", "Sub"),
    ("stacks", "--move-out"): ("Twin",),
    ("strip-silence", "--ref"): ("Twin", "--track", "Audio 3"),
    ("strip-silence", "--track"): ("Twin",),
    ("takes", "--play"): ("Twin=1",),
}
ELSEWHERE = {
    ("apply-template", "--track"): "a second project; test_documented_only.py names tracks by name and strip",
    ("beats compose", "--track"): "a library of patterns; the region goes on as `midi --region` puts it",
    ("beats generate", "--track"): "the same",
    ("beats place", "--track"): "the same",
    ("chains", "--track"): "names a header for Logic's own window",
    ("add-plugin", "--side-chain"): "a bus, a return or a track, by mixer label too",
    ("replace-plugin", "--side-chain"): "the same",
    ("midi", "--copy-notes"): "the regions of both are candidates: test_midi_targeting.py",
    ("midi", "--note"): "the same",
    ("migrate", "--track"): "as apply-template",
    ("quantize-drums", "--ref"): "one of the `--track` names, refused there",
    ("stacks", "--move"): "needs a stack: as --move-out",
}
LISTED = {("midi", "--track"), ("regions", "--track"), ("takes", "--track")}


def options() -> set[tuple[str, str]]:
    """Every option of every command that takes a track's name, from the parser."""
    return {(command, a.option_strings[0]) for command, a in _cliwalk.arguments(cli.main) if a.option_strings and
            ("TRACK" in str(a.metavar) or a.option_strings[0] in ("--track", "--ref", "--side-chain") or a.dest == "onto")}


@_goldens.needs(DRUMS)
class SharedPlainNameTest(Saves):
    def test_every_option_that_takes_a_track_is_here(self):
        self.assertEqual(options(), {*REFUSED, *ELSEWHERE, *LISTED})

    def test_it_is_refused_with_the_choices_and_nothing_is_written(self):
        save = self.write("regions", DRUMS, "--audio", f"Audio 3:7:{tone(self.root / 'three.wav', 4)}",
                          "--audio", f"Audio 1:7:{tone(self.root / 'one.wav', 4)}")
        save = self.write("rename", save, "--track", "Audio 1=Twin", "--track", "Audio 2=Twin")
        (self.root / "setlist.txt").write_text("One\n")
        made = {"wav": self.root / "one.wav", "setlist": self.root / "setlist.txt"}
        for (command, option), argv in REFUSED.items():
            with self.subTest(command, option=option):
                argv = [a.format(**made) for a in argv]
                named = [option, *argv] if command != "songs" else argv
                out = self.root / "refused"
                code, text = run(command, save, *named, "--out", out)
                self.assertRegex(text, r"2 tracks named 'Twin'; say which: Twin \(Audio 1\), Twin \(Audio 2\)")
                self.assertEqual((code, list(out.glob("*.logicx"))), (1, []), text)


@_goldens.needs(DRUMS)
class DocumentedTest(Saves):
    """A sound with gaps on Audio 1 and another on Audio 2, and Audio 1's name on one more track, of each kind in turn."""

    KINDS = {"holding audio": ("rename", "--track", "Audio 2=Audio 1"), "holding nothing": ("rename", "--track", "Audio 3=Audio 1"),
             "an instrument": ("rename", "--track", "Untitled=Audio 1"), "a stack header": ("stack-create", "--name", "Audio 1", "--track", "Audio 3")}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.own = cls.write("regions", DRUMS, "--audio", f"Audio 1:7:{sound_gap_sound(cls.root / 'one.wav')}",
                            "--audio", f"Audio 2:7:{sound_gap_sound(cls.root / 'two.wav', gap=2.0)}")
        cls.setlist = cls.root / "setlist.txt"
        cls.setlist.write_text("One\nTwo\nThree\n")

    def test_the_sentences_are_in_the_docs(self):
        text = " ".join((ROOT / "docs/commands.md").read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(sentence, text)

    def test_a_name_another_track_has_whatever_that_track_is(self):
        writers = {"strip-silence": ("--min-gap", "1"), "split-sections": ("--section", "Intro"),
                   "songs": (self.setlist, "--min-stop", "2", "--merge", "0.5", "--min-song", "0.5")}
        for kind, change in self.KINDS.items():
            save = self.write(change[0], self.own, *change[1:])
            for command, argv in writers.items():
                with self.subTest(command, kind=kind):
                    want = self.outcome(command, self.own, *argv, "--track", "Audio 1")
                    got = self.outcome(command, save, *argv, "--track", "Audio 1 (Audio 1)")
                    if command == "songs":                      # the save has sections there already, so the plan alone
                        self.assertIn(" Three", want["said"])
                        self.assertEqual(got["said"], want["said"])
                    else:
                        self.assertEqual((want["code"], got["code"], want["wrote"] is None), (0, 0, False), got)
                        self.assertEqual(self.on_audio_1(got), self.on_audio_1(want))
                    got = self.outcome(command, save, *argv, "--track", "Audio 1")
                    self.assertRegex(got["said"], r"2 tracks named 'Audio 1'; say which: Audio 1 \([\w ]+\), Audio 1 \([\w ]+\)")
                    self.assertEqual((got["code"], got["wrote"]), (1, None))
            with self.subTest("listed", kind=kind):
                every = json.loads(run("regions", save, "--json")[1])
                kept = json.loads(run("regions", save, "--json", "--track", "Audio 1")[1])
                for held in ("audio", "midi"):
                    self.assertEqual(kept[held], [r for r in every[held] if r["track"] == "Audio 1"])
                self.assertEqual(len({r["row"] for r in kept["audio"] + kept["midi"]}), 2 if kind in ("holding audio", "an instrument") else 1)

    def on_audio_1(self, outcome: dict) -> list[dict]:
        """The pieces of Audio 1's region, by what they are rather than where the row now lies."""
        return [{k: v for k, v in r.items() if k not in ("number", "row", "colour")} for r in outcome["wrote"] if r["name"].startswith("one")]


@_goldens.needs(PLAYERS)
class MidiTest(Saves):
    """A region with a note on each of two instrument tracks, and one name for both."""

    a, b = ("Untitled", "Inst 1"), ("SoCal", "Inst 2")
    ROWS, NUMBERS = {"Inst 1": 2, "Inst 2": 5}, {"Inst 1": {2, 3}, "Inst 2": {1, 4}}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        notes = [a for (name, _label), pitch in ((cls.a, 40), (cls.b, 36)) for a in
                 ("--region", f"{name}:20:1:own", "--note", f"{name}:20:{pitch}:100:240")]
        cls.own = cls.write("midi", PLAYERS, *notes)
        cls.pair = cls.write("rename", cls.own, "--track", f"{cls.a[0]}=Keys", "--track", f"{cls.b[0]}=Keys")

    EDITS = (("--add", "pitch=2"), ("--remap", "gm:addictive-drums-2"))

    def test_the_strip_picks_the_track_an_edit_works_on(self):
        for edit in self.EDITS:
            for name, label in (self.a, self.b):
                with self.subTest(edit, label=label):
                    want = self.outcome("midi", self.own, "--track", name, *edit)
                    got = self.outcome("midi", self.pair, "--track", f"Keys ({label})", *edit)
                    self.assertEqual((want["code"], got["code"], got["wrote"]), (0, 0, want["wrote"]), got)
                    before = self.regions(self.own)
                    changed = {r["row"] for r, was in zip(want["wrote"], before, strict=True) if r != was}
                    self.assertEqual(changed, {self.ROWS[label]})
                    if "--add" in edit:
                        self.assertEqual({int(n) for n in re.findall(r"^region (\d+) ", got["said"], re.M)}, self.NUMBERS[label])

    def test_a_plain_name_two_tracks_with_midi_share_is_refused(self):
        for edit in self.EDITS:
            with self.subTest(edit):
                got = self.outcome("midi", self.pair, "--track", "Keys", *edit)
                self.assertRegex(got["said"], r"2 tracks named 'Keys'; say which: Keys \(Inst \d+\), Keys \(Inst \d+\)")
                self.assertEqual((got["code"], got["wrote"]), (1, None))

    def test_a_region_number_needs_no_track(self):
        got = self.outcome("midi", self.pair, "1", "--track", "Keys", "--add", "pitch=2")
        self.assertEqual((got["code"], got["wrote"] is not None), (0, True), got)

    def test_the_export_takes_the_strip(self):
        """The file is the one a save gives where that track alone is called Keys."""
        def exported(save: Path, track: str) -> bytes:
            code, text = run("midi", save, "--track", track, "--export", out := self.root / "part.mid")
            self.assertEqual(code, 0, text)
            return out.read_bytes()
        files = [exported(self.pair, f"Keys ({label})") for _own, label in (self.a, self.b)]
        for (own, label), got in zip((self.a, self.b), files, strict=True):
            with self.subTest(label=label):
                self.assertEqual(got, exported(self.write("rename", self.own, "--track", f"{own}=Keys"), "Keys"))
        self.assertNotEqual(*files)

    def test_the_listing_takes_the_strip(self):
        for own, label in (self.a, self.b):
            with self.subTest(label=label):
                want = json.loads(run("midi", self.own, "--track", own, "--json")[1])
                self.assertEqual(want, [r for r in json.loads(run("midi", self.own, "--json")[1]) if r["row"] == self.ROWS[label]])
                self.assertEqual({r["number"] for r in want}, self.NUMBERS[label])
                got = json.loads(run("midi", self.pair, "--track", f"Keys ({label})", "--json")[1])
                self.assertEqual([{**r, "track": None} for r in got], [{**r, "track": None} for r in want])
                self.assertTrue(got)
        both = json.loads(run("midi", self.pair, "--track", "Keys", "--json")[1])
        self.assertEqual({r["track"] for r in both}, {"Keys"})
        self.assertEqual(len({r["row"] for r in both}), 2)


@_goldens.needs(DRUMS)
class MidiBesideAnotherKindTest(Saves):
    def test_a_name_shared_with_a_track_holding_no_midi_still_edits_the_one_that_does(self):
        pair = self.write("rename", DRUMS, "--track", "Audio 1=Untitled")
        want = self.outcome("midi", _goldens.path(DRUMS), "--track", "Untitled", "--add", "pitch=2")
        got = self.outcome("midi", pair, "--track", "Untitled", "--add", "pitch=2")
        self.assertEqual((want["code"], got["wrote"]), (0, want["wrote"]), got)
        self.assertNotEqual(want["wrote"], self.regions(_goldens.path(DRUMS)))


if __name__ == "__main__":
    unittest.main()
