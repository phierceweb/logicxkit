"""`logic files --clean` in-process: what a run prints, what stays and why, the refusals, and the copy discarded when its last
part fails. Which files go is held over generated songs in `test_documented_clean.py`."""

import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _goldens
from _audio import tone
from _audio_files import THREE, TONE, TONE2, TONE_1, off_the_tracks, on_disk, save, slots, song
from _cli import run, wrapped
from _takes import with_take_folder
from _tree import changed, tree
from test_format import with_stale_alternative

from logicxkit.logic.services.project import audio_clean
from logicxkit.logic.services.project.audio_files import song_files
from logicxkit.logic.services.regions.audio_regions import files_by_slot, read_audio_regions
from logicxkit.logic.services.regions.audio_remove import remove_files
from logicxkit.logic.services.stream.stream import project_records
from logicxkit.logicx import project_data

EARLIER = 2512
SIZES = {TONE: 1_500_000, TONE_1: 88_606, TONE2: 353_622}


@_goldens.needs(THREE)
class CleanCopyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "out"

    def cleaned(self, bundle: Path, *argv) -> tuple[Path, list[str]]:
        code, text = run("files", bundle, "--clean", *argv, "--out", self.out)
        self.assertEqual(code, 0, text)
        return next(self.out.rglob("*.logicx")), text.split("\n\n", 1)[1].splitlines()

    def names(self, bundle: Path) -> list[str]:
        return [f.name for f in song_files(bundle)]

    def refused(self, bundle: Path, *argv, code: int = 1) -> str:
        was = tree(self.root)
        got, text = wrapped("files", bundle, "--clean", *argv)
        self.assertEqual((got, changed(was, tree(self.root))), (code, []), text)
        return text

    def test_what_a_run_says(self):
        loops = self.root / "Loops"
        on_disk(loops, {TONE: 10})
        bundle = song(self.root / "song", save("audio-one-region-logic", folder=str(loops)), save(), inside={TONE_1: 88_606, TONE2: 353_622, "spare.wav": 999})
        for alternative, gone in (("000", (TONE,)), ("001", (TONE, TONE_1))):
            path = bundle / f"Alternatives/{alternative}/ProjectData"
            path.write_bytes(off_the_tracks(path.read_bytes(), *gone))
        dest, lines = self.cleaned(bundle, "--unlisted")
        self.assertEqual(lines, [
            "  left out     88.6 KB  'v030-tone_1.wav'",
            "  left out      999 B   'spare.wav'             no alternative names it",
            f"  record         10 B   'v030-tone.wav'         left out of the song; the file stays in {loops}",
            "  1 unplayed file(s) not on disk stay named in the song",
            "",
            "  2 file(s) left out, 89.6 KB; the copy has no project backups, which would name them"])
        self.assertEqual((self.names(dest), (loops / TONE).exists()), ([TONE, TONE2], True))
        self.assertEqual(sorted(p.name for p in (dest / "Media/Audio Files").iterdir()), [TONE2])

    def test_an_alternative_left_as_it_is_keeps_its_files(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE, TONE_1), inside=SIZES)
        with_stale_alternative(bundle, EARLIER).write_bytes(self.earlier(off_the_tracks(save("audio-one-region-logic"), TONE)))
        dest, lines = self.cleaned(bundle)
        self.assertIn("  kept          1.5 MB  'v030-tone.wav'         alternative 001, left as an earlier Logic saved it, names it", lines)
        self.assertEqual(self.names(dest), [TONE, TONE2])
        for name in ("ProjectData", "MetaData.plist"):
            self.assertEqual(*((b / "Alternatives/001" / name).read_bytes() for b in (bundle, dest)))
        self.assertEqual({f.name for f in files_by_slot(project_records(project_data(dest))).values()}, {TONE, TONE2})

    @staticmethod
    def earlier(data: bytes) -> bytes:
        return data[:4] + EARLIER.to_bytes(2, "little") + data[6:]

    def test_one_file_of_two_names_stays_when_one_of_them_plays(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), inside={TONE: 5, TONE2: 5})
        os.link(bundle / "Media/Audio Files" / TONE, bundle / "Media/Audio Files" / TONE_1)
        self.assertIn("no audio file is left over", self.refused(bundle, "--out", self.out))

    def test_the_metadata_lists_lose_the_names_of_the_files_that_went(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), inside=SIZES)
        plist = bundle / "Alternatives/000/MetaData.plist"
        held = plistlib.loads(plist.read_bytes()) | {"AudioFiles": [f"Audio Files/{TONE_1}", f"Audio Files/{TONE2}"],
                                                     "UnusedAudioFiles": [f"Audio Files/{TONE}"]}
        plist.write_bytes(plistlib.dumps(held))
        dest, _lines = self.cleaned(bundle)
        self.assertEqual(plistlib.loads((dest / "Alternatives/000/MetaData.plist").read_bytes()), held | {"UnusedAudioFiles": []})

    def test_the_lists_keep_a_name_a_file_that_stays_shares(self):
        """Two files of one name, the one in a folder of its own played by neither alternative."""
        old = save(folder="Audio Files/Old")
        bundle = song(self.root / "song", save(), off_the_tracks(old, TONE), inside=SIZES | {f"Old/{TONE}": 7})
        for n in ("000", "001"):
            plist = bundle / f"Alternatives/{n}/MetaData.plist"
            plist.write_bytes(plistlib.dumps(plistlib.loads(plist.read_bytes()) | {"UnusedAudioFiles": [f"Audio Files/{TONE}"]}))
        dest, _lines = self.cleaned(bundle)
        self.assertEqual([(dest / "Media/Audio Files" / name).exists() for name in (TONE, f"Old/{TONE}")], [True, False])
        for n in ("000", "001"):
            self.assertEqual(plistlib.loads((dest / f"Alternatives/{n}/MetaData.plist").read_bytes())["UnusedAudioFiles"], [f"Audio Files/{TONE}"])

    def test_a_file_no_alternative_names_goes_when_no_record_does(self):
        bundle = song(self.root / "song", save(), inside=SIZES | {"spare.wav": 9})
        dest, lines = self.cleaned(bundle, "--unlisted")
        self.assertIn("  left out        9 B   'spare.wav'             no alternative names it", lines)
        self.assertEqual(sorted(p.name for p in (dest / "Media/Audio Files").iterdir()), sorted(SIZES))

    def test_a_backups_folder_that_is_a_link_goes_and_what_it_leads_to_stays(self):
        bundle, away = song(self.root / "song", off_the_tracks(save(), TONE), inside=SIZES), self.root / "backups"
        away.mkdir()
        (away / "older").write_bytes(b"older")
        (bundle / "Alternatives/000/Project File Backups").symlink_to(away)
        dest, _lines = self.cleaned(bundle)
        self.assertFalse((dest / "Alternatives/000/Project File Backups").is_symlink())
        self.assertEqual((away / "older").read_bytes(), b"older")

    def test_no_file_is_removed_through_a_link(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), inside=SIZES)
        left = audio_clean.leftovers(bundle, bundle)
        copy = song(self.root / "copy", save())
        (copy / "Media").mkdir(exist_ok=True)
        (copy / "Media/Audio Files").symlink_to(bundle / "Media/Audio Files")
        with self.assertRaisesRegex(ValueError, "leads to another place"):
            audio_clean.clean_copy(left, copy, copy)
        self.assertTrue((bundle / "Media/Audio Files" / TONE).exists())

    def test_the_takes_a_flatten_left_go(self):
        data = save()
        lanes = [[(slots(data)[TONE], 0, 0)], [(slots(data)[TONE2], 0, 0)]]
        bundle = song(self.root / "song", with_take_folder(data, track="Audio 1", lanes=lanes, plays=2), inside=SIZES)
        code, text = run("takes", bundle, "--flatten", "--out", self.root / "flat")
        self.assertEqual(code, 0, text)
        dest, _lines = self.cleaned(self.root / "flat/Song.logicx")
        self.assertEqual(self.names(dest), [TONE2, TONE_1])

    def test_an_import_is_taken_before_and_not_after(self):
        """The registry keeps a place for a file that went, as it does after Logic's Clean Up (`audio_write.measured_count`)."""
        wav = tone(self.root / "new.wav")
        for n, name in enumerate(slots(save())):
            bundle = song(self.root / f"song {n}", off_the_tracks(save(), name), inside=SIZES)
            self.out = self.root / f"out {n}"
            dest, _lines = self.cleaned(bundle)
            code, text = wrapped("regions", dest, "--audio", f"Audio 1:9:{wav}", "--out", self.root / f"imported {n}")
            with self.subTest(name):
                self.assertEqual((code, "not in the layout" in text), (1, True), text)
        self.assertEqual(run("regions", song(self.root / "whole", save(), inside=SIZES), "--audio", f"Audio 1:9:{wav}", "--out", self.out)[0], 0)

    def test_a_second_project_in_the_folder(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), beside=SIZES)
        song(self.root / "other", save(), inside=SIZES).rename(self.root / "song/Older mix.logicx")
        for where in (("--out", self.out), ("--plan",)):
            self.assertIn("Older mix.logicx is in the folder 'song' too, and may play a file Song.logicx does not", self.refused(bundle, *where))
        self.assertEqual(run("files", bundle)[0], 0)

    def test_the_flags_that_go_together(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), inside=SIZES)
        for flag in ("--json", "--unplayed", "--missing"):
            self.assertIn(f"{flag}: not with --clean", self.refused(bundle, flag, "--plan", code=2))
        self.assertIn("name the copy's directory with --out, or ask for --plan", self.refused(bundle, code=2))
        for argv in (("--plan",), ("--out", self.out), ("--unlisted",)):
            code, text = run("files", bundle, *argv)
            self.assertEqual((code, text), (2, f"  {argv[0]}: only with --clean\n"))

    def test_a_copy_whose_last_part_fails_is_discarded(self):
        bundle = song(self.root / "song", off_the_tracks(save(), TONE), inside=SIZES)
        self.cleaned(bundle)
        was = tree(self.out)
        reads, bare = audio_clean.song_files, song(self.root / "bare", save())
        with mock.patch.object(audio_clean, "song_files", lambda b: reads(b if b == bundle else bare)):
            code, text = wrapped("files", bundle, "--clean", "--out", self.out)
        self.assertEqual((code, changed(was, tree(self.out))), (1, []), text)
        self.assertIn("as it was before this run", text)
        self.assertIn(f"the copy does not hold {TONE!r}, which the song names", text)


@_goldens.needs(THREE)
class RemoveFilesTest(unittest.TestCase):
    def test_a_file_a_region_names_and_a_slot_with_no_file_are_refused(self):
        data = save()
        for slot, why in ((slots(data)[TONE], "are named by a region"), (400, "no audio file on slot")):
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                remove_files(data, {slot})

    def test_each_set_of_files_leaves_one_chain_and_every_region(self):
        from itertools import combinations

        from logicxkit.logic.services.regions.audio_write import file_chain
        whole = save()
        for n in (1, 2, 3):
            for gone in combinations(sorted(slots(whole)), n):
                with self.subTest(gone):
                    data = off_the_tracks(whole, *gone)
                    after = remove_files(data, {slots(whole)[name] for name in gone})
                    left = [slots(whole)[name] for name in slots(whole) if name not in gone]
                    links = [file_chain(r.raw)[1] for r in project_records(after) if r.tag == b"lFuA"]
                    self.assertEqual(links, [*sorted(left)[1:], 0xFFFFFFFF] if left else [])
                    self.assertEqual([r.record_key for r in read_audio_regions(after)], [r.record_key for r in read_audio_regions(data)])


if __name__ == "__main__":
    unittest.main()
