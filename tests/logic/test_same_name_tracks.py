"""Two tracks of one name, through every command that takes a track by name. The truth is a save where the two have
names of their own: named `NAME (STRIP)`, a track is worked on as it is there under its own name, line for line and
region for region, and nothing else of the save changes."""

import json
import re
import unittest

import _goldens
from _audio import sound_gap_sound, tone, vocal_mic
from _cli import run
from _names import LONG, Saves
from _takes import bundle_with_takes, recorded

from logicxkit.logic.services.song.events import BAR_ONE

THREE = "tracks-three-audio-logic"


@_goldens.needs(THREE)
class NamedWithItsStripTest(Saves):
    """A sound with gaps on Audio 1 from bar 1, another on Audio 2 from bar 4 and a mic on Audio 3 from bar 1, sections over bars 2 and 5."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sounds = {"Audio 1:1": sound_gap_sound(cls.root / "one.wav", gap=3.0), "Audio 2:4": sound_gap_sound(cls.root / "two.wav", gap=(2.5, 4.5), level=0.1),
                  "Audio 3:1": vocal_mic(cls.root / "three.wav")}
        own = cls.write("regions", THREE, *(a for at, wav in sounds.items() for a in ("--audio", f"{at}:{wav}")))
        cls.bare, cls.bare_pair = own, cls.twins(own)
        own = cls.write("arrangement", own, "--add", "2:1:Early", "--add", "5:1:Late")
        cls.own = cls.write("colour", own, "--track", "Audio 1=30", "--track", "Audio 2=40")
        cls.pair = cls.twins(cls.own)
        cls.setlist = cls.root / "setlist.txt"
        cls.setlist.write_text("One\nTwo\nThree\n")

    def test_each_command_works_on_that_track_alone(self):
        strip = ("--min-gap", "1", "--min-keep", "0.2", "--pad", "50")
        bleed = ("--band", "300:3000", *strip)
        one, two, mic = ("--track", "Audio 1"), ("--track", "Audio 2"), ("--track", "Audio 3")
        songs = (self.setlist, "--min-stop", "2", "--merge", "0.5", "--min-song", "0.5")
        said = {}
        for name, works, command, *argv in (
                ("one", True, "strip-silence", *one, *strip), ("two", True, "strip-silence", *two, *strip), ("both", True, "strip-silence", *one, *two, *strip),
                ("ref one", True, "strip-silence", *mic, "--ref", "Audio 1", *bleed), ("ref two", True, "strip-silence", *mic, "--ref", "Audio 2", *bleed),
                ("ref both", True, "strip-silence", *mic, "--ref", "Audio 1", "--ref", "Audio 2", *bleed),
                ("cut one", True, "split-sections", "--section", "Early", *one), ("cut two", True, "split-sections", "--section", "Late", *two),
                ("one onto two", True, "split-sections", "--section", "Early", *one, "--to", "Audio 2"),
                ("three onto two", True, "split-sections", "--section", "Early", *mic, "--to", "Audio 2"),
                ("three onto one", False, "split-sections", "--section", "Early", *mic, "--to", "Audio 1"),
                ("two onto one", False, "split-sections", "--section", "Late", *two, "--to", "Audio 1"),
                ("one and three onto two", False, "split-sections", "--section", "Early", *one, "--to", "Audio 2", *mic, "--to", "Audio 2"),
                ("onto itself", False, "split-sections", "--section", "Early", *one, "--to", "Audio 1"),
                ("songs one", True, "songs", *songs, *one), ("songs two", True, "songs", *songs, *two)):
            with self.subTest(name):
                saves = (self.bare, self.bare_pair) if command == "songs" else (self.own, self.pair)
                want = self.as_under_its_own_name(command, *saves, *argv)
                self.assertEqual((want["code"], want["wrote"] is not None), (0, True) if works else (1, False), want)
                said[name] = want
        for a, b in (("one", "two"), ("ref one", "ref two"), ("songs one", "songs two")):
            self.assertNotEqual(said[a]["said"].replace("Audio 1", "Audio 2").replace("'one'", "'two'"), said[b]["said"])
        self.assertIn("would land over 'one' on 'Audio 1'", said["three onto one"]["said"])
        self.assertIn("(bleed from Audio 1 +", said["ref one"]["said"])
        self.assertIn("set 0:09.0 long", said["songs one"]["said"])                 # Audio 2 plays to 0:16

    def test_the_lines_say_which_track(self):
        for command, *argv in (("strip-silence", "--min-gap", "1"), ("split-sections", "--section", "Early")):
            with self.subTest(command):
                code, text = run(command, self.pair, "--track", LONG["Audio 1"], *argv)
                self.assertEqual((code, re.findall(r"^  (\S.*?) +'", text, re.M)), (0, [LONG["Audio 1"]]), text)

    def test_a_group_each_in_a_spec(self):
        groups = [{"tracks": [t], "min_gap": 1, "pad": pad} for t, pad in (("Audio 1", 50), ("Audio 2", 200))]
        outcomes = []
        for bundle, names in ((self.own, {}), (self.pair, LONG)):
            spec = self.root / "spec.json"
            spec.write_text(json.dumps({"groups": [g | {"tracks": [names.get(t, t) for t in g["tracks"]]} for g in groups]}))
            outcomes.append(self.outcome("strip-silence", bundle, "--spec", spec))
        self.assertEqual((outcomes[0]["code"], outcomes[1]), (0, outcomes[0]))

    def test_a_name_no_other_track_has_may_carry_its_strip(self):
        for command, *argv in (("strip-silence", "--min-gap", "1"), ("split-sections", "--section", "Early"), ("songs", self.setlist)):
            with self.subTest(command):
                want = self.outcome(command, self.own, *argv, "--track", "Audio 1")
                self.assertEqual(self.outcome(command, self.own, *argv, "--track", "Audio 1 (Audio 1)")["wrote"], want["wrote"])

    def test_a_crossfade_on_the_other_track_refuses_nothing(self):
        own = self.write("regions", THREE, "--audio", f"Audio 2:1:{self.root / 'one.wav'}", "--audio", f"Audio 2:4:{self.root / 'two.wav'}",
                         "--audio", f"Audio 1:2:{tone(self.root / 'between.wav', 8)}")
        code, listing = run("regions", own, "--json")
        first = next(r["number"] for r in json.loads(listing)["audio"] if r["name"] == "one")
        own = self.write("regions", own, "--crossfade", f"{first}=")
        own = self.write("arrangement", own, "--add", "3:1:Early")
        pair = self.twins(own)
        want = self.as_under_its_own_name("split-sections", own, pair, "--section", "Early", "--track", "Audio 1")
        self.assertEqual((want["code"], want["wrote"] is not None), (0, True), want)
        want = self.as_under_its_own_name("split-sections", own, pair, "--section", "Early", "--track", "Audio 2")
        self.assertIn("is crossfaded into", want["said"])

    def test_one_track_by_two_names_is_refused(self):
        spec = self.root / "twice.json"
        spec.write_text(json.dumps({"groups": [{"tracks": ["Audio 1"]}, {"tracks": ["Audio 1 (Audio 1)"]}]}))
        both = ("--track", "Audio 1", "--track", "Audio 1 (Audio 1)")
        for name, command, *argv in (
                ("cut", "strip-silence", *both), ("in two groups", "strip-silence", "--spec", spec),
                ("as references", "strip-silence", "--track", "Audio 3", "--ref", "Audio 1", "--ref", "Audio 1 (Audio 1)"),
                ("songs", "songs", self.setlist, *both), ("split", "split-sections", "--section", "Early", *both),
                ("split, a place each", "split-sections", "--section", "Early", *both, "--to", "Audio 2", "--to", "Audio 3")):
            with self.subTest(name):
                got = self.outcome(command, self.own, *argv)
                self.assertEqual((got["code"], got["wrote"]), (1, None), got)
                self.assertIn("'Audio 1' and 'Audio 1 (Audio 1)' are one track; name it once", got["said"])
        got = self.outcome("strip-silence", self.own, "--track", "Audio 1", "--ref", "Audio 1 (Audio 1)")
        self.assertEqual((got["code"], "a mic cannot be its own reference" in got["said"]), (1, True), got)

    def test_a_listing_kept_to_the_strip_lists_that_track(self):
        for command in ("regions", "takes"):
            for own, long in LONG.items():
                with self.subTest(command, track=long):
                    code, want = run(command, self.own, "--track", own)
                    self.assertEqual(run(command, self.pair, "--track", long), (code, want.replace(f"{own:16s}", f"{'Gtr':16s}")))
        rows = {r["row"] for r in json.loads(run("regions", self.pair, "--track", "Gtr", "--json")[1])["audio"]}
        self.assertEqual(rows, {1, 2})
        self.assertIn("0 audio region(s)", run("regions", self.pair, "--track", "Nope")[1])

    def test_a_take_folder_is_listed_on_its_own_track(self):
        made, a, b = recorded(self, _goldens.path(THREE), self.root, "Audio 3")
        own = bundle_with_takes(made, self.root / "folders/Song.logicx", *(
            {"track": track, "name": name, "start": BAR_ONE, "lanes": [[(slot, 0, 0)], [(slot, 1, 0)]], "plays": 1}
            for track, name, slot in (("Audio 1", "First", a), ("Audio 2", "Second", b))))
        pair = self.twins(own)
        for command in ("regions", "takes"):
            for track, names in ((LONG["Audio 1"], ["First"]), (LONG["Audio 2"], ["Second"]), ("Gtr", ["First", "Second"]), ("Audio 3", [])):
                with self.subTest(command, track=track):
                    held = json.loads(run(command, pair, "--track", track, "--json")[1])["take_folders"]
                    self.assertEqual([f["name"] for f in held], names)

    def test_a_regions_colour_is_held_to_its_own_track(self):
        """The regions are of colour 16: the one on the track of that colour carries no mark, whichever of the two it is."""
        for one, two in ((16, 30), (30, 16)):
            save = self.write("colour", self.pair, "--track", f"{LONG['Audio 1']}={one}", "--track", f"{LONG['Audio 2']}={two}")
            with self.subTest(one=one, two=two):
                marked = {name: "  colour 16" in line for line in run("regions", save)[1].splitlines()
                          for name in ("one", "two", "three") if f"'{name}'" in line}
                self.assertEqual(marked, {"one": one != 16, "two": two != 16, "three": False})


if __name__ == "__main__":
    unittest.main()
