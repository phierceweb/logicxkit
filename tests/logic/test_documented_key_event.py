"""The rule `docs/commands.md` and the CHANGELOG state for a region whose sequence holds a key signature event. Each
sentence is held here word for word beside the rule it states, written from the sentence alone, and the rule is run
on Logic 13.0's save of twenty Drummer regions: both listings and the export for every region, every edit flag
`logic midi` and `logic regions` take against one region, and each writer under them against all twenty. Which
region holds the event is read from the input's sequences."""

import argparse
import json
import re
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import refused, run, source
from groovebin.midi import read
from logicxkit.logic._midi_cmd import register as register_midi
from logicxkit.logic._regions_cmd import register as register_regions
from logicxkit.logic.services.midi.midi import read_midi
from logicxkit.logic.services.midi.midi_edit import copy_notes, copy_region, edit_region
from logicxkit.logic.services.regions.region_edit import (
    move_region, move_to_track, rename_region, set_loop, set_mute, split_region, trim_region,
)
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.regions.region_params_write import set_colour
from logicxkit.logic.services.song.events import BAR_ONE, events
from logicxkit.logic.services.song.signature import KEY_TYPE
from logicxkit.logic.services.stream.sequence import sequences, triple_by_slot
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logicx import project_data

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = [("docs/commands.md",
              "A region whose sequence holds a key signature event, as each Drummer region Logic 13 generates does, is "
              "listed and exported like any other, and `logic midi` and `logic regions` refuse every edit of it."),
             ("CHANGELOG.md",
              "`logic midi` and `logic regions` list the Drummer regions Logic 13 generates and `midi --export` writes "
              "their notes; an edit of one is refused.")]
DRUMMERS, PLAIN = "drummer-20-acoustic-13-0-logic", "midi-note-base-logic"
WHY = "holds a key signature event"
AUDIO_ONLY = "is a MIDI region"
# every flag of each command that edits a region the listing numbers: what it is given for region 1, and what the
# refusal says where the key signature event is not the first reason
MIDI_EDITS = {"transpose": "1=2", "velocity": "1=0.8", "move": "1=10", "delete": "1", "quantize": "1=1/16",
              "remap": "1=gm:addictive-drums-2", "copy-region": "1=SoCal:9", "copy-notes": "1=9"}
MIDI_STEPS = {"set": "velocity=64", "add": "velocity=5", "mul": "velocity=0.9", "min": "velocity=30", "max": "velocity=100",
              "random": "velocity=5", "flip": "pitch=60", "crescendo": "40..100", "exp": "velocity=1.5", "reverse": "pitch",
              "humanize": None, "fixed-velocity": "80", "velocity-limit": None, "random-velocity": None,
              "reverse-position": None, "reverse-pitch": None, "exp-velocity": None, "fixed-length": "240",
              "max-length": "240", "min-length": "240", "half-speed": None, "double-speed": None, "legato": None,
              "staccato": None, "swing": "60"}
REGION_EDITS = {"move": ("1=3", WHY), "to-track": ("1=Heavy", WHY), "trim": ("1=1:4", WHY), "split": ("1=3", WHY),
                "loop": ("1", WHY), "mute": ("1", WHY), "rename": ("1=Verse", WHY), "colour": ("1=30", WHY),
                "fade-in": ("1=10", AUDIO_ONLY), "fade-out": ("1=10", AUDIO_ONLY), "crossfade": ("1=10", AUDIO_ONLY),
                "gain": ("1=3", AUDIO_ONLY), "delay": ("1=10", AUDIO_ONLY), "transpose": ("1=2", AUDIO_ONLY),
                "fine-tune": ("1=10", AUDIO_ONLY), "reverse": ("1", AUDIO_ONLY)}
NOT_AN_EDIT = {"midi": {"help", "track", "export", "json", "map", "out", "select", "seed",
                        "region",              # a new region
                        "note"},               # into the region its track holds at a bar; run on its own below
               "regions": {"help", "track", "json", "out", "audio"}}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def flags(register, name: str) -> set[str]:
    """Every option ``logic <name>`` takes, without its dashes."""
    sub = argparse.ArgumentParser().add_subparsers()
    register(sub)
    return {o.lstrip("-") for a in sub.choices[name]._actions for o in a.option_strings if o.startswith("--")}


def with_key_event(data: bytes) -> list[int]:
    """The listing numbers of the regions whose sequence holds a key signature event, read from the sequences."""
    records = project_records(data)
    seqs = sequences(records)
    return [n for n, r in enumerate(read_midi(data), 1)
            if any(e.type == KEY_TYPE for e in events(records[triple_by_slot(seqs, r.slot).end].raw[HEADER:]))]


class TheSentencesAreTheOnesHeldHereTest(unittest.TestCase):
    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(name):
                self.assertIn(flat(sentence), flat((ROOT / name).read_text()))


@_goldens.needs(DRUMMERS)
class ListedAndExportedTest(unittest.TestCase):
    def test_all_twenty_hold_the_event(self):
        self.assertEqual(with_key_event(project_data(source(DRUMMERS))), list(range(1, 21)))

    def test_both_listings_number_every_one_with_its_notes(self):
        regions = read_midi(project_data(source(DRUMMERS)))
        for command in ("midi", "regions"):
            code, text = run(command, source(DRUMMERS), "--json")
            self.assertEqual(code, 0, text)
            got = json.loads(text)
            rows = got if isinstance(got, list) else got["midi"]
            with self.subTest(command):
                self.assertEqual([(r["number"], r["name"]) for r in rows], [(n, r.name) for n, r in enumerate(regions, 1)])
                counts = [r["events"] if isinstance(r["events"], int) else len(r["events"]) for r in rows]
                self.assertEqual(counts, [len(r.events) for r in regions])

    def test_the_export_holds_a_track_of_each_regions_played_notes(self):
        regions = read_midi(project_data(source(DRUMMERS)))
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run("midi", source(DRUMMERS), "--export", Path(tmp) / "all.mid")
            self.assertEqual(code, 0, text)
            song = read((Path(tmp) / "all.mid").read_bytes())
        played = [sorted((e.tick - BAR_ONE, e.pitch, e.velocity) for e in r.played) for r in regions]
        self.assertEqual([sorted((n.tick, n.pitch, n.velocity) for n in track.notes) for track in song.tracks[1:]], played)
        self.assertEqual([t.name for t in song.tracks[1:]], [f"{r.track}: {r.name}" for r in regions])


@_goldens.needs(DRUMMERS)
class EveryEditIsRefusedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_the_tables_name_every_flag_the_two_commands_take(self):
        self.assertEqual(flags(register_midi, "midi"), set(MIDI_EDITS) | set(MIDI_STEPS) | NOT_AN_EDIT["midi"])
        self.assertEqual(flags(register_regions, "regions"), set(REGION_EDITS) | NOT_AN_EDIT["regions"])

    def test_midi_refuses_each_edit_and_each_copy(self):
        for flag, spec in MIDI_EDITS.items():
            with self.subTest(flag):
                refused(self, "midi", DRUMMERS, f"--{flag}", spec, why=WHY, out=self.out / flag)

    def test_midi_refuses_each_transform(self):
        steps = {**MIDI_STEPS, "quantize": "position=1/16"}
        for flag, spec in steps.items():
            with self.subTest(flag):
                refused(self, "midi", DRUMMERS, "1", f"--{flag}", *([spec] if spec else []), why=WHY, out=self.out / flag)

    def test_midi_finds_no_region_for_a_new_note(self):
        refused(self, "midi", DRUMMERS, "--note", "SoCal:1:36:100:240", why="holds bar 1", out=self.out / "note")

    def test_regions_refuses_each_edit(self):
        for flag, (spec, why) in REGION_EDITS.items():
            with self.subTest(flag):
                refused(self, "regions", DRUMMERS, f"--{flag}", spec, why=why, out=self.out / flag)


def writers(data: bytes, number: int):
    """Each writer under the two commands' edits, aimed at region ``number`` of the listing."""
    region = listed(data)[number - 1].midi
    bar_three = region.start + 2 * 3840
    return {"edit_region": lambda: edit_region(data, region.slot, lambda lines: lines),
            "copy_region": lambda: copy_region(data, region.slot, region.track, region.start + 16 * 3840),
            "copy_notes": lambda: copy_notes(data, region.slot, region.start),
            "move_region": lambda: move_region(data, number, bar_three),
            "move_to_track": lambda: move_to_track(data, number, region.track),
            "trim_region": lambda: trim_region(data, number, length=3840),
            "split_region": lambda: split_region(data, number, bar_three),
            "set_loop": lambda: set_loop(data, number, True),
            "set_mute": lambda: set_mute(data, number, True),
            "rename_region": lambda: rename_region(data, number, "Verse"),
            "set_colour": lambda: set_colour(data, number, 30)}


@_goldens.needs(DRUMMERS, PLAIN)
class EveryWriterOnEveryRegionTest(unittest.TestCase):
    def test_each_writer_refuses_each_of_the_twenty(self):
        data = project_data(source(DRUMMERS))
        for number in with_key_event(data):
            for name, write in writers(data, number).items():
                with self.subTest(number=number, writer=name):
                    with self.assertRaisesRegex(ValueError, WHY):
                        write()

    def test_the_rule_decides_something(self):
        """A region without the event is not refused for it by any of them."""
        data = project_data(source(PLAIN))
        self.assertEqual(with_key_event(data), [])
        for name, write in writers(data, 1).items():
            with self.subTest(writer=name):
                try:
                    write()
                except ValueError as e:
                    self.assertNotIn(WHY, str(e))


if __name__ == "__main__":
    unittest.main()
