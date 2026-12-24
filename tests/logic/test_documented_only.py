"""The sentences `docs/commands.md` and the CHANGELOG state for `--track` and `--stack` on `apply-template` and
`migrate`, held word for word beside their rule: the named tracks and those in the named stacks change as a whole run
changes them, every other track is as it was and in the order it was, and nothing is added. The rule is run through the
two commands over every row, every stack and some pairs of them, on public saves whose stacks sit inside each other,
whose tracks have to move, and whose template sends to a bus the song does not use."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

import _goldens
from _cli import count, data, run, source
from _tree import changed, tree

from logicxkit.logic.services.arrange.groups import read_groups
from logicxkit.logic.services.arrange.reorder import move_track
from logicxkit.logic.services.arrange.stacks import read_stacks, read_tracks, rows_below
from logicxkit.logic.services.mixer.binding import channels, input_labels, output_labels
from logicxkit.logic.services.mixer.chains import channel_references
from logicxkit.logic.services.mixer.levels import read_levels
from logicxkit.logic.services.mixer.mixer import channel_formats
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.song.metronome import read_metronome
from logicxkit.logic.services.song.modes import read_modes
from logicxkit.logic.services.stream.stream import HEADER

FLAT = "tracks-three-audio-logic"
PAIRS = {"chains, and a stack in a stack": ("patch-built-loaded-logic", "stack-folder-around-summing-after-logic"),
         "an unused bus": ("stack-header-reordered-logic", "stack-sub2-resave-logic-12-4"),
         "moves between stacks": ("stack-folder-logic", "nest-flatten-before-logic"),
         "tracks in reverse": (FLAT, FLAT),
         "a stack only the template has": ("stack-ours", "stack-folder-around-summing-after-logic"),
         "sends, out of two stacks": ("send-add-level-ours-13-0", "nest-inner-ours-resave-logic")}
KEPT = "Alternatives/000/ProjectData"
ROOT = Path(__file__).resolve().parents[2]
SENTENCES = (("docs/commands.md",
              "`--track NAME` and `--stack NAME`, on `apply-template` and `migrate`, each repeatable, keep the run to the "
              "named tracks of the song and the tracks in the named stacks: every other track stays as it is, no track is "
              "added and no stack made, and the control bar, track header, toolbar, modes and metronome stay the song's."),
             ("docs/commands.md",
              "A named track that the template keeps in a stack the song does not have is moved neither into a stack nor out "
              "of one."),
             ("docs/commands.md",
              "`migrate` refuses a name the song has no track or stack for and writes no copy; where it says that nothing "
              "changed on the named tracks, it has written none either."),
             ("CHANGELOG.md",
              "`migrate --track NAME` and `--stack NAME`, each repeatable, keep the run to the named tracks of the song and "
              "the tracks in the named stacks. A name the song has no track or stack for is refused and no copy is "
              "written; where the run says that nothing changed on the named tracks, none is either."),
             ("CHANGELOG.md",
              "`apply-template --track` and `--stack`: a named track whose neighbour in the template is not named is moved "
              "once; inputs are made only up to those the named tracks take; a stack with no tracks in it "
              "changes nothing; a named track that the template keeps in a stack the song does not have is not taken out of "
              "its own."))


def held(project: bytes, rows: int) -> dict[int, dict]:
    """Every track by its object, in order: its own fields, and what its channel holds, owners left out."""
    labels, formats, references = channels(project), channel_formats(project), channel_references(project)
    out, inp, sends, levels = output_labels(project), input_labels(project), read_sends(project), read_levels(project)
    groups = {member: g.label for g in read_groups(project) for member in g.members}
    inside = {key: s.object_id for s in read_stacks(project, rows) for key, _name in s.members}
    return {r["object_id"]: {
        **{f: r[f] for f in ("name", "colour", "icon", "hidden", "on")}, "stack": inside.get(r["key"]), "width": formats.get(r["owner"]),
        "chain": [s.raw[HEADER:] for s in channel_slots(project, r["owner"])] if r["owner"] is not None else None,
        "reference": references.get(r["owner"]), "levels": levels.get(r["owner"]), "group": groups.get(r["object_id"]),
        "channel": labels[r["owner"]].label if r["owner"] in labels else None, "output": out.get(r["owner"]),
        "input": inp.get(r["owner"]), "sends": [(s.key, s.bus) for s in sends.get(r["owner"], [])]}
        for r in read_tracks(project, rows)}


def settings(project: bytes) -> tuple:
    return read_modes(project), read_metronome(project)


@_goldens.needs(*{key for pair in PAIRS.values() for key in pair})
class OnlyTheNamedTracksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.out = Path(tmp.name), Path(tmp.name) / "out"

    def pair(self, name: str) -> tuple[Path, Path]:
        """The template with its control bar, a mode, a metronome box and one track's input moved off the song's, and the song."""
        template, song = PAIRS[name]
        for n, argv in enumerate((("modes", "--set", "Cycle=on"), ("metronome", "--set", "Simple mode=on"),
                                  ("controlbar", "--show", "Library", "--hide", "Pause"), ("route", "--input", "Audio 2=Input 2"))):
            made = self.tmp / name / str(n)
            code, text = run(argv[0], source(template), *argv[1:], "--out", made)
            self.assertEqual(code, 0, text)
            template = made / source(template).name
        copied = self.tmp / name / "song" / "Song.logicx"
        shutil.copytree(source(song), copied)
        if name == "tracks in reverse":
            raw, ids = data(song), [r["object_id"] for r in read_tracks(data(song), count(song))][:3]
            for before, track in ((ids[2], ids[1]), (ids[1], ids[0])):
                raw = move_track(raw, track, after=before, track_count=count(song))
            (copied / KEPT).write_bytes(raw)
        return template, copied

    def runs(self, song: Path):
        """What is named, and the objects of the tracks that names."""
        raw, rows = data(song), read_tracks(data(song), count(song))
        stacks, by_key = read_stacks(raw, count(song)), {r["key"]: r["object_id"] for r in rows}
        named = [(("--track", f"{r['name']} ({r['label']})" if n % 2 else r["name"]), {r["object_id"]}) for n, r in enumerate(rows)]
        inside = [(("--stack", s.name), {by_key[k] for k, _name in rows_below(stacks, s)}) for s in stacks]
        yield from named
        yield from inside
        for a, b in zip(named, (inside or named)[::-1], strict=False):
            yield (*a[0], *b[0]), a[1] | b[1]

    def command(self, n: int, template: Path, song: Path, *rest) -> tuple[int, str, Path]:
        if n % 2:
            code, text = run("migrate", song, "--template", template, *rest, "--out", self.out)
            return code, text, self.out / f"CLAUDE migrated - {song.name}"
        code, text = run("apply-template", template, song, *rest, "--out", self.out)
        return code, text, self.out / song.name

    def test_the_named_tracks_change_as_in_a_whole_run_and_no_other_track_does(self):
        ran = nothing = stacked = 0
        for name in PAIRS:
            template, song = self.pair(name)
            before, rows = held(data(song), count(song)), count(song)
            stacks = {s.object_id for s in read_stacks(data(song), rows)}
            code, text, whole = self.command(0, template, song)
            self.assertEqual(code, 0, text)
            wanted = held(data(whole), count(whole))
            self.assertNotEqual(settings(data(whole)), settings(data(song)))                    # so the next lines say something
            self.assertIn("Alternatives/000/DisplayState.plist", changed(tree(song), tree(whole)))
            stacked += len({s.object_id for s in read_stacks(data(whole), count(whole))} - stacks)
            shutil.rmtree(self.out)
            for n, (named, tracks) in enumerate(self.runs(song)):
                with self.subTest(name, named=named, command=("apply-template", "migrate")[n % 2]):
                    code, text, made = self.command(n, template, song, *named)
                    self.assertEqual(code, 0, text)
                    if not made.exists():
                        nothing += 1
                        self.assertTrue(n % 2 and "nothing changed on the named track(s); no copy written" in text, text)
                        self.assertFalse(self.out.exists())
                        self.assertEqual(self.changed_as(wanted, before, tracks, stacks), {t: before[t] for t in tracks})
                        continue
                    ran += 1
                    after = held(data(made), rows)
                    self.assertEqual({t: after[t] for t in after if t not in tracks}, {t: before[t] for t in before if t not in tracks})
                    self.assertEqual([t for t in after if t not in tracks], [t for t in before if t not in tracks])
                    self.assertEqual({t: after[t] for t in tracks}, self.changed_as(wanted, before, tracks, stacks))
                    self.assertEqual(count(made), rows)
                    self.assertLessEqual({s.object_id for s in read_stacks(data(made), rows)},
                                         {s.object_id for s in read_stacks(data(song), rows)})
                    self.assertEqual(settings(data(made)), settings(data(song)))
                    self.assertEqual({f for f in changed(tree(song), tree(made)) if (made / f).is_file()} - {KEPT}, set())
                shutil.rmtree(self.out, ignore_errors=True)
        self.assertGreater(min(ran, nothing), 4)
        self.assertGreater(stacked, 0)

    def changed_as(self, wanted: dict, before: dict, tracks: set[int], stacks: set[int]) -> dict:
        """The named tracks as a whole run leaves them; one it puts in a stack it made stays in the song's own."""
        return {t: wanted[t] | ({} if wanted[t]["stack"] in stacks | {None} else {"stack": before[t]["stack"]}) for t in tracks}

    def test_each_sentence_is_in_its_file_word_for_word(self):
        for name, sentence in SENTENCES:
            with self.subTest(sentence[:40]):
                self.assertIn(sentence, re.sub(r"\s+", " ", (ROOT / name).read_text()))


if __name__ == "__main__":
    unittest.main()
