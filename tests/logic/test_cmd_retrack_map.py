"""What `retrack --map` leaves under `--out`, run as a user runs it. A run that fails, or is stopped, leaves what was
there as it was. One that ends leaves its copy in place of the folder that was there, and no run after it takes that copy
for a killed run's."""

import contextlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _cli import owner, wrapped
from _tree import changed, tree

from logicxkit.logic.services.arrange import retrack
from logicxkit.logic.services.stream.validate import FORMAT_AT, LOGIC_11_2

KEYS = ("strip-reference-library-logic", "strip-reference-chains-resave-logic")      # two saves, one for each alternative
STRIPS = ("Verse.cst", "Chorus.cst")                       # what each is made to refer to
MAP = {"Verse.cst": "Kick.cst", "Chorus.cst": "Snare.cst"}
LONG = "x" * 60 + ".cst"                                   # a byte more than the field holds
BESIDE = ("notes.txt", ".hidden", "Audio Files/take.wav", "Audio Files/Vox/take 2.wav")


@_goldens.needs(*KEYS)
class RetrackMapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.song, self.out = self.root / "in/Song", self.root / "out"
        self.bundle = self.song / "Song.logicx"
        shutil.copytree(_goldens.path(KEYS[0]), self.bundle, ignore=shutil.ignore_patterns("Alternatives"))
        for n, (key, strip) in enumerate(zip(KEYS, STRIPS, strict=True)):
            self.alternative(n, key, strip)
        for name in BESIDE:
            (self.song / name).parent.mkdir(parents=True, exist_ok=True)
            (self.song / name).write_text(name)
        (self.root / "strips/Drums").mkdir(parents=True)
        for name in ("Kick.cst", "Snare.cst", LONG):
            (self.root / "strips/Drums" / name).write_bytes(b"")
        strips = mock.patch.dict(os.environ, LOGICXKIT_STRIP_ROOT=str(self.root / "strips"))
        strips.start()
        self.addCleanup(strips.stop)
        self.earlier = self.out / "Song"
        self.out.mkdir()

    def alternative(self, n: int, key: str, strip: str) -> None:
        made = self.bundle / f"Alternatives/{n:03d}"
        shutil.copytree(_goldens.path(key) / "Alternatives/000", made)
        data = (made / "ProjectData").read_bytes()
        (made / "ProjectData").write_bytes(retrack.retrack_channels(data, {owner(data, "Audio 1"): strip})[0])

    def retrack(self, to: str = "Kick.cst", out: Path | None = None, mapping: dict | None = None) -> tuple[int, str]:
        spec = self.root / "map.json"
        spec.write_text(json.dumps({"mapping": mapping or MAP | {"Verse.cst": to}, "category": "Drums"}))
        return wrapped("retrack", self.song, "--map", spec, "--out", out or self.out)

    def folder(self, name: str, marker: str) -> None:
        (self.out / name).mkdir()
        (self.out / name / marker).write_text(marker)

    def held(self) -> None:
        """The copy is alone under `--out` and is the song's folder, each alternative its own one repointed."""
        self.assertEqual([p.name for p in self.out.iterdir()], ["Song"])
        song, copy = ({name: held and held[1] for name, held in tree(at).items()} for at in (self.song, self.earlier))
        for alternative, strip in (("000", "Kick.cst"), ("001", "Snare.cst")):
            name = f"Song.logicx/Alternatives/{alternative}/ProjectData"
            source, data = song.pop(name), copy.pop(name)
            self.assertEqual([(r.name, r.category) for r in retrack.cst_references(data)], [(strip, "Drums")])
            self.assertEqual(data, retrack.retrack(source, MAP, "Drums")[0])
        self.assertEqual(copy, song)

    def said(self, repointed: list[str], changed: list[str], left: str = "") -> str:
        """All a run that ends prints: the references repointed in each alternative, the strips changed, those left."""
        return "".join(f"{line}\n" for line in (
            f"in  : {self.bundle}", f"out : {self.earlier / 'Song.logicx'}", "",
            *(f"  Alternatives/{n:03d}: {count} reference(s) repointed" for n, count in enumerate(repointed)),
            *(f"    {old:32s} -> {MAP[old]}" for old in changed),
            *(("", f"  left as-is (no mapping): {left}") if left else ()),
            "", "File length unchanged — verify with: bin/run logic project <out project>"))

    def test_a_run_that_fails_leaves_nothing_of_its_own(self):
        code, text = self.retrack(LONG)
        self.assertEqual((code, tree(self.out)), (1, {}), text)
        self.assertIn(f"discarded: {self.earlier}\n", text)
        self.assertNotIn("put back", text)

    def test_a_run_that_fails_leaves_the_folder_that_was_there(self):
        self.folder("Song", "MY-NOTES.txt")
        before = tree(self.out)
        code, text = self.retrack(LONG)
        self.assertEqual((code, changed(before, tree(self.out))), (1, []), text)
        self.assertIn(f"discarded: {self.earlier}\nput back : {self.earlier} as it was before this run\n", text)

    def test_a_run_stopped_at_the_second_alternative_leaves_the_folder_that_was_there(self):
        self.folder("Song", "MY-NOTES.txt")
        before, real, calls = tree(self.out), retrack.retrack, []
        for error in (ValueError, KeyboardInterrupt):
            def second(*args, error=error):
                calls.append(args)
                if len(calls) == 2:
                    raise error
                return real(*args)
            calls.clear()
            with self.subTest(error.__name__), mock.patch.object(retrack, "retrack", second):
                with contextlib.suppress(KeyboardInterrupt):
                    self.assertEqual(self.retrack()[0], 1)
                self.assertEqual((len(calls), changed(before, tree(self.out))), (2, []))

    def test_a_run_that_ends_takes_the_folders_place_and_says_no_more(self):
        self.folder("Song", "MY-NOTES.txt")
        code, text = self.retrack()
        self.assertEqual(code, 0, text)
        self.held()
        self.assertEqual(text, self.said(["1", "1"], ["Verse.cst", "Chorus.cst"]))

    def test_the_strips_no_alternative_has_a_mapping_for_are_named_once_each(self):
        for n, strip in ((2, "Solo.cst"), (3, "Bridge.cst"), (4, "Solo.cst")):
            self.alternative(n, KEYS[0], strip)
        code, text = self.retrack()
        self.assertEqual((code, text), (0, self.said(["1", "1", "0", "0", "0"], ["Verse.cst", "Chorus.cst"], "Bridge.cst, Solo.cst")))
        self.held()

    def test_a_map_that_names_no_strip_of_the_song_leaves_an_unedited_copy_in_place_of_the_folder(self):
        self.folder("Song", "MY-NOTES.txt")
        code, text = self.retrack(mapping={"Nobody.cst": "Kick.cst"})
        self.assertEqual((code, text), (0, self.said(["0", "0"], [], "Chorus.cst, Verse.cst")))
        self.assertEqual([p.name for p in self.out.iterdir()], ["Song"])
        song, copy = ({name: held and held[1] for name, held in tree(at).items()} for at in (self.song, self.earlier))
        self.assertEqual(copy, song)

    def test_a_strip_the_library_lacks_is_refused_before_anything_is_written(self):
        self.folder("Song", "MY-NOTES.txt")
        before = tree(self.out)
        code, text = self.retrack("Nope.cst")
        self.assertEqual((code, text), (1, "REFUSING — mapped strips are not in the library:\n    Nope.cst\n"))
        self.assertEqual(changed(before, tree(self.out)), [])

    def test_a_plan_says_what_the_run_would_and_writes_nothing(self):
        (self.root / "map.json").write_text(json.dumps({"mapping": MAP, "category": "Drums"}))
        code, text = wrapped("retrack", self.song, "--map", self.root / "map.json", "--plan")
        first, _out, *lines, _closing = self.said(["1", "1"], ["Verse.cst", "Chorus.cst"]).splitlines()
        self.assertEqual((code, text.splitlines()), (0, [first, *lines, "Planned only: nothing was written."]))
        self.assertEqual(tree(self.out), {})

    def test_neither_a_map_nor_a_channel_is_asked_for_by_name(self):
        code, text = wrapped("retrack", self.song, "--out", self.out)
        self.assertEqual((code, text), (2, "  --map FILE, or --channel 'LABEL=Name.cst' (repeatable)\n"))
        self.assertEqual(tree(self.out), {})

    def test_an_alternative_an_earlier_logic_saved_is_left_and_named(self):
        older = self.bundle / "Alternatives/002/ProjectData"
        shutil.copytree(self.bundle / "Alternatives/000", older.parent)
        data = bytearray(older.read_bytes())
        data[FORMAT_AT:FORMAT_AT + 2] = LOGIC_11_2.to_bytes(2, "little")
        older.write_bytes(data)
        code, text = self.retrack()
        self.assertEqual(code, 0, text)
        self.held()
        self.assertEqual((self.earlier / older.relative_to(self.song)).read_bytes(), data)
        self.assertIn(f"  Alternatives/002 left as it is: saved by an earlier Logic (file format {LOGIC_11_2})\n", text)

    def test_its_copy_survives_the_next_refused_write_after_a_killed_run(self):
        """The killed run's copy is at the destination, the folder from before it hidden beside it."""
        self.folder(".Song.previous", "MY-NOTES.txt")
        self.folder("Song", "killed")
        code, text = self.retrack()
        self.assertEqual(code, 0, text)
        self.assertIn(f"put back : {self.earlier}, set aside by a run that did not finish\n", text)
        self.held()
        code, text = wrapped("retrack", self.song, "--channel", "Audio 99=Kick.cst", "--out", self.out)
        self.assertEqual(code, 1, text)
        self.held()

    def test_a_run_that_fails_after_a_killed_one_brings_back_the_folder_from_before_both(self):
        self.folder(".Song.previous", "MY-NOTES.txt")
        self.folder("Song", "killed")
        code, text = self.retrack(LONG)
        self.assertEqual(code, 1, text)
        self.assertEqual(list(tree(self.out)), ["Song", "Song/MY-NOTES.txt"])

    def test_a_file_or_a_link_where_the_copy_goes_is_refused_and_left(self):
        (self.root / "elsewhere").mkdir()
        for kind in ("file", "link", "broken link"):
            if kind == "file":
                self.earlier.write_text("mine")
            else:
                self.earlier.symlink_to(self.root / ("elsewhere" if kind == "link" else "gone"))
            with self.subTest(kind):
                code, text = self.retrack()
                self.assertEqual(code, 1, text)
                self.assertIn(f"refusing: {self.earlier} is not a folder", text)
                self.assertEqual([p.name for p in self.out.iterdir()], ["Song"])
                self.assertEqual(self.earlier.is_symlink(), kind != "file")
            self.earlier.unlink()

    def test_it_runs_from_inside_the_copy_it_replaces(self):
        for inside, out in (("Song", ".."), ("Song/Song.logicx", "../..")):
            with self.subTest(inside):
                self.assertEqual(self.retrack()[0], 0)
                with contextlib.chdir(self.out / inside):
                    code, text = self.retrack(out=Path(out))
                self.assertEqual(code, 0, text)
                self.held()

    def test_an_earlier_copy_named_as_out_is_refused(self):
        self.assertEqual(self.retrack()[0], 0)
        before = tree(self.out)
        code, text = self.retrack(out=self.earlier)
        self.assertEqual((code, changed(before, tree(self.out))), (1, []), text)
        self.assertIn("is already a copy of 'Song'", text)


if __name__ == "__main__":
    unittest.main()
