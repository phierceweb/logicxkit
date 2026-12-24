"""What `docs/commands.md` states for `files --clean`, held word for word beside its rule, and the rule run over generated songs
(`_files_cases.py`): which files are in the copy, what its alternatives and their metadata still name, and that nothing else
of the song and nothing of the source has changed."""

import json
import os
import plistlib
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import _goldens
from _audio import tone
from _audio_files import THREE
from _cli import wrapped
from _files_cases import Maker, base, use
from _tree import changed, tree

from logicxkit.logic.services.project.audio_files import same_name

CASES, SEED = 70, 5
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "`files --clean` writes a copy of the song without its leftover audio, or `--plan` says what would go: each file that is `unplayed` in "
    "every alternative and is on disk goes, and every alternative stops naming it.",
    "Every other file and every region and take folder stays as it was.",
    "An unplayed file outside the project's audio folders leaves the song and stays where it is; one that is not on disk stays named, and "
    "so does one an alternative saved by an earlier Logic names, since such an alternative is left as it is.",
    "`--unlisted` leaves out the files no alternative names too, but not one that has the name of a file the song keeps.",
    "The copy has no `Project File Backups`, which would name the files that went.",
    "A song with nothing left over is not copied, and the exit code is 1; a folder that holds a second `.logicx` is refused.",
    "The takes a `takes --flatten` left are `unplayed`, so this removes them.",
    "`regions --audio` refuses a copy that lost a file the song named, so import first.")
KINDS = ("goes from the bundle", "goes from beside it", "goes from a deeper folder", "goes from a named folder", "leaves the song, stays on disk", "a link to it stays",
         "not on disk", "unplayed in one alternative only", "nothing left over", "unlisted goes", "unlisted has a kept file's name", "two alternatives",
         "a link to the project")


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)


def listed(plist: Path) -> list[list[str]]:
    held = plistlib.loads(plist.read_bytes())
    return [held["AudioFiles"], held["UnusedAudioFiles"]]


@_goldens.needs("tracks-three-audio-logic", THREE)
class CleanRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.wav = tone(cls.root / "new.wav")

    def dressed(self, case) -> None:
        """Backups in each alternative, and its two lists of audio files naming every file on disk of the song."""
        names = [f"Audio Files/{p.name}" for p in case.bundle.parent.rglob("*") if p.is_file() and p.suffix in (".wav", ".aif", "")]
        for data_file in case.bundle.glob("Alternatives/*/ProjectData"):
            backup = data_file.parent / "Project File Backups/00/ProjectData"
            backup.parent.mkdir(parents=True)
            backup.write_bytes(b"older")
            plist = data_file.parent / "MetaData.plist"
            held = plistlib.loads(plist.read_bytes())
            plist.write_bytes(plistlib.dumps(held | {"AudioFiles": names[::2], "UnusedAudioFiles": names[1::2]}))

    @staticmethod
    def states(case) -> dict:
        """The song's files as they were made: the case's key -> its state in each alternative."""
        return {key: {n: use(regions)[0] for n, regions in by.items()} for key, by in case.uses.items()}

    def listing(self, command: str, bundle: Path) -> dict:
        code, text = wrapped(command, bundle, "--json")
        self.assertEqual(code, 0, text)
        return json.loads(text)

    def test_every_generated_song(self):
        maker, rng, seen = Maker(SEED, base(self, self.root), idle=0.35), random.Random(SEED), Counter()
        for n in range(CASES):
            case, unlisted, out = maker.case(self.root / f"case-{n}"), rng.random() < 0.5, self.root / f"out-{n}"
            self.dressed(case)
            with self.subTest(case=n), mock.patch.dict(os.environ, {"HOME": str(case.bundle.parent)}):
                states = self.states(case)
                names = {same_name(case.things[k if isinstance(k, int) else k[0]].name) for k in states}
                unplayed = {k: case.things[k] for k, by in states.items() if isinstance(k, int) and set(by.values()) == {"unplayed"}}
                files = {t.path.resolve() for t in unplayed.values() if not t.outside}
                stays = names - {same_name(t.name) for t in unplayed.values()}
                spare = {p for p in case.spare if p == p.resolve() and same_name(p.name) not in stays} if unlisted else set()
                argv = ("--clean", *(("--unlisted",) if unlisted else ()))
                was, before = tree(case.bundle.parent), {c: self.listing(c, case.bundle) for c in ("files", "regions", "takes")}
                planned, plan = wrapped("files", case.given, *argv, "--plan")
                code, text = wrapped("files", case.given, *argv, "--out", out)
                self.assertEqual((planned, changed(was, tree(case.bundle.parent))), (code, []))
                self.assertEqual((code, out.exists()), (0, True) if unplayed or spare else (1, False), text)
                seen.update({"nothing left over": code == 1, "a link to the project": case.given != case.bundle, "two alternatives": len(was) > 0 and len(before["files"]["alternatives"]) > 1})
                if code:
                    self.assertIn("no audio file is left over; nothing was written", text)
                    continue
                self.assertEqual(plan, text.split("\n\n", 1)[1] + "\nPlanned only: nothing was written.\n")
                whole = (case.bundle.parent / "Audio Files").is_dir()
                root, copy = (case.bundle.parent, out / case.bundle.parent.name) if whole else (case.bundle, out / "Song.logicx")
                bundle = copy / "Song.logicx" if whole else copy
                source, now = tree(root), tree(copy)
                gone = {str(p.relative_to(root)) for p in files | spare}
                gone |= {name for name in source if "Project File Backups" in name or "Autosave" in name}     # no copy has the second
                self.assertEqual(sorted(source.keys() - now.keys()), sorted(gone))
                self.assertEqual({Path(name).name for name in changed(source, now) if name not in gone} - {"ProjectData", "MetaData.plist"}, set())
                self.assertEqual(now.keys() - source.keys(), set())
                after = {c: self.listing(c, bundle) for c in before}
                for found in (before, after):
                    del found["regions"]["files"]                    # the song's file records
                self.assertEqual((after["regions"], after["takes"]), (before["regions"], before["takes"]))
                went = {str(t.path.resolve()) for t in unplayed.values()}
                facts = lambda found, drop=(): [{k: v for k, v in f.items() if k not in ("path", "size")} for f in found["files"] if f["path"] not in drop]    # noqa: E731
                self.assertEqual(facts(after["files"]), facts(before["files"], went))
                for folder in before["files"]["alternatives"]:
                    lists = [listed(b / f"Alternatives/{folder}/MetaData.plist") for b in (case.bundle, bundle)]
                    dropped = names - stays
                    self.assertEqual(lists[1], [[e for e in entries if same_name(Path(e).name) not in dropped] for entries in lists[0]])
                if unplayed:
                    imported, said = wrapped("regions", bundle, "--audio", f"Audio 1:90:{self.wav}", "--out", self.root / f"imported-{n}")
                    self.assertEqual(imported, 1, said)
                again, said = wrapped("files", bundle, *argv, "--plan")
                self.assertEqual(again, 1, said)
                seen.update({"goes from the bundle": any(t.kind == "media" for t in unplayed.values() if not t.outside),
                             "goes from beside it": any(t.kind == "beside" for t in unplayed.values() if not t.outside),
                             "goes from a deeper folder": any(t.kind == "deeper" for t in unplayed.values() if not t.outside),
                             "goes from a named folder": any(t.kind == "named beside" for t in unplayed.values() if not t.outside),
                             "leaves the song, stays on disk": any(t.kind == "elsewhere" for t in unplayed.values()),
                             "a link to it stays": any(t.outside and t.kind == "media" for t in unplayed.values()),
                             "not on disk": any(not isinstance(k, int) and set(by.values()) == {"unplayed"} for k, by in states.items()),
                             "unplayed in one alternative only": any("unplayed" in by.values() and len(set(by.values())) > 1 for by in states.values()),
                             "unlisted goes": bool(spare),
                             "unlisted has a kept file's name": unlisted and any(same_name(p.name) in stays for p in case.spare)})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")


if __name__ == "__main__":
    unittest.main()
