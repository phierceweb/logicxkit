"""The copy without the leftover audio against Logic's own Clean Up (`files-a02-unplayed-13-0-1-logic` to
`files-a03-clean-13-0-1-logic`, 13.0.1, 2026-12-23): the records left after ours are Logic's but for what a save writes for
itself. And each of the owner's songs cleaned: the regions and take folders as they were, no unplayed file left."""

import plistlib
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import _goldens
from _cli import data, run

from logicxkit.logic.services.midi.midi_write import name_end
from logicxkit.logic.services.arrange.project_copy import source_of
from logicxkit.logic.services.project.audio_clean import leftovers
from logicxkit.logic.services.project.audio_files import UNPLAYED, song_files
from logicxkit.logic.services.project.project import project_metadata
from logicxkit.logic.services.regions.audio_regions import (
    FILE_TAG, FORMAT_AT, PATH_AT, files_by_slot, magic_at, read_audio_regions,
)
from logicxkit.logic.services.regions.audio_remove import remove_files
from logicxkit.logic.services.regions.audio_write import _registered
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.recbuild import slot_of
from logicxkit.logic.services.stream.registry import GNOS_TAG, TIME_STRIDE, UUID_STRIDE
from logicxkit.logic.services.stream.stream import HEADER, project_records

LEFT, CLEANED = "files-a02-unplayed-13-0-1-logic", "files-a03-clean-13-0-1-logic"
SONGS = ("mix-01", "mix-02", "mix-03", "mix-04", "legacy-song", "legacy-02", "legacy-03", "takes-tracked")


def blanked(raw: bytes, *spans: tuple[int, int]) -> bytes:
    out = bytearray(raw)
    for at, size in spans:
        out[at:at + size] = bytes(size)
    return bytes(out)


def comparable(d: bytes) -> list[tuple]:
    """The records with what a save writes for itself taken out: the undo log, the registry but for its slots and
    which of them are filled, the sequences' names, the selection, and the folder each file record names."""
    out = []
    for r in project_records(d):
        body = r.raw[HEADER:]
        if r.tag in (b"lESU", b"ktSU", b"snrT"):
            continue
        if r.tag == GNOS_TAG:
            body = [[(slot, any(body[at + 8:at + stride])) for at, slot in _registered(body, stride)[0]] for stride in (UUID_STRIDE, TIME_STRIDE)]
        elif r.tag == FILE_TAG:
            at = magic_at(body)
            body = blanked(body, (at + PATH_AT, FORMAT_AT - PATH_AT - 62), (at + 7, 1))
        elif r.tag == b"qeSM":
            body = body[name_end(body):]
        out.append((r.tag, r.key, slot_of(r.raw), body))
    return out


@_goldens.needs(LEFT, CLEANED)
class AsLogicCleansTest(unittest.TestCase):
    def test_every_record_is_logics(self):
        before = data(LEFT)
        slot = next(s for s, f in files_by_slot(project_records(before)).items() if f.name == "unplayed.wav")
        got, want = comparable(remove_files(before, {slot})), comparable(data(CLEANED))
        self.assertEqual([r[:3] for r in got], [r[:3] for r in want])
        for n, (a, b) in enumerate(zip(got, want, strict=True)):
            self.assertEqual(a, b, f"record {n}")

    def test_the_command_makes_the_song_logic_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "in" / _goldens.path(LEFT).name
            shutil.copytree(_goldens.path(LEFT), bundle)
            wavs = {f.name: bundle / "Media/Audio Files" / f.name for f in song_files(bundle)}
            for path in wavs.values():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(path.read_bytes() if path.exists() else b"RIFF")
            code, text = run("files", bundle, "--clean", "--out", Path(tmp) / "out")
            self.assertEqual(code, 0, text)
            copy = Path(tmp) / "out" / bundle.name
            self.assertEqual(sorted(p.name for p in (copy / "Media/Audio Files").iterdir()), sorted(wavs.keys() - {"unplayed.wav"}))
            lists = [[sorted(Path(e).name for e in plistlib.loads((b / "Alternatives/000/MetaData.plist").read_bytes())[k])
                      for k in ("AudioFiles", "UnusedAudioFiles")] for b in (copy, _goldens.path(CLEANED))]
            self.assertEqual(lists[0], lists[1])
            self.assertEqual({f.name: f.state for f in song_files(copy)}, _goldens.fact(CLEANED, "audio_file_states"))


@_goldens.needs(*SONGS)
class OwnersSongsTest(unittest.TestCase):
    def test_what_goes_from_each(self):
        """In memory, over every alternative: the regions and take folders as they were, and no record of an unplayed file on disk."""
        went = 0
        for key in SONGS:
            bundle, root = source_of(_goldens.path(key))
            found = song_files(bundle)
            left = leftovers(bundle, root)
            with self.subTest(key):
                self.assertEqual({f.name for f in (*left.files, *left.records)}, {f.name for f in found if f.state == UNPLAYED and f.path})
                self.assertEqual((left.kept, left.unlisted), ((), ()))
                went += len(left.files)
            for data_file in sorted(bundle.glob("Alternatives/*/ProjectData")):
                slots = left.slots(data_file.parent.name)
                before = data_file.read_bytes()
                tracks = project_metadata(bundle, data_file.parent.name).get("tracks")
                with self.subTest(key, alternative=data_file.parent.name):
                    after = remove_files(before, slots) if slots else before
                    self.assertEqual(regressions(before, after, track_counts=(tracks, tracks)), [])
                    self.assertEqual(files_by_slot(project_records(after)).keys(), files_by_slot(project_records(before)).keys() - slots)
                    self.assertEqual(*([replace(r, record=0) for r in read_audio_regions(d, tracks)] for d in (after, before)))
                    self.assertEqual(*([(f.name, f.track, f.start, [[replace(r, record=0) for r in lane.regions] for lane in f.lanes])
                                        for f in read_take_folders(d, tracks)] for d in (after, before)))
        self.assertGreater(went, 0)


if __name__ == "__main__":
    unittest.main()
