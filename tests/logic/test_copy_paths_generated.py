"""Where a write puts its copy, for every way to name the project, the directory under `--out` and a second project.

Each case is built from names known apart: which folder is copied, the name its copy takes and whether two paths are one
place follow from how the case was made, never from comparing paths. A project is named in full, from inside its folder,
through links and in other capitals; `--out` is new, in use, the project's own folder by any of its names, or inside it.
A run is refused when its copy would go over the project it copies or a project it reads, and then nothing changes; any
other run leaves all outside the copy as it was, and the copy, named as the project is or was typed, holds the edit."""

import contextlib
import io
import itertools
import os
import shutil
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import NamedTuple

from test_retrack import project

from logicxkit.logic._edit import copying
from logicxkit.logic.services.arrange.retrack import retrack, retrack_bundle

SONG = unicodedata.normalize("NFC", "Été")
OTHER = "Über.logicx"                 # after SONG in a listing: a folder holding both is SONG's
FILE = ("Alternatives", "000", "ProjectData")
BEFORE = project(("Kick In.cst", "Drums"))
MAP, CATEGORY = {"Kick In.cst": "Trk - Kick In.cst"}, "Tracking Rec"
AFTER = retrack(BEFORE, MAP, CATEGORY)[0]
SECOND = project(("Vox.cst", "Vocals"))


class Layout(NamedTuple):
    """Where the project is: its bundle, the folder a user names for it, and what a copy of the bundle brings along."""
    bundle: tuple[str, ...]
    folder: tuple[str, ...]
    with_bundle: tuple[str, ...]
    audio: bool = False


LAYOUTS = {
    "a bundle alone": Layout(("Desk", f"{SONG}.logicx"), ("Desk",), ("Desk", f"{SONG}.logicx")),
    "a folder with recordings": Layout(("Desk", SONG, f"{SONG}.logicx"), ("Desk", SONG), ("Desk", SONG), audio=True),
    "a folder without": Layout(("Desk", SONG, f"{SONG}.logicx"), ("Desk", SONG), ("Desk", SONG, f"{SONG}.logicx")),
    "a folder in a folder": Layout(("Desk", "Album", SONG, f"{SONG}.logicx"), ("Desk", "Album"), ("Desk", "Album", SONG),
                                   audio=True),
    "under its own name": Layout(("Desk", SONG, "old", SONG, f"{SONG}.logicx"), ("Desk", SONG, "old", SONG),
                                 ("Desk", SONG, "old", SONG), audio=True)}
CAPITALS, DECOMPOSED = str.upper, lambda name: unicodedata.normalize("NFD", name)
WAYS = ("bundle", "folder", "bundle from its folder", "folder from above", "dot", "dot dot", "down and up", "bundle link",
        "link to a link", "relative link", "folder link", "under a linked folder", "folder holding a link",
        "bundle in capitals", "folder in capitals", "bundle decomposed")
OUTS = ("new", "in use", "in use, linked", "earlier copy", "own", "own in capitals", "own decomposed", "own, linked",
        "the copied folder", "the copied folder in capitals", "inside", "inside, linked", "above", "own from inside")
SECONDS = ("there", "there, typed from inside", "there, linked", "there in capitals", "there by its folder", "a link there", "beside",
           "beside, through the copy", "beside, typed from inside", "elsewhere")


def renamed(label: tuple[str, ...], how) -> Path:
    """The path of ``label`` with each name respelled, a bundle's suffix kept."""
    return Path(*(how(n.removesuffix(".logicx")) + (".logicx" if n.endswith(".logicx") else "") for n in label))


class Case:
    """One project, one `--out` and at most one second project under ``root``."""

    def __init__(self, root: Path, layout: str, way: str, out: str, second: str | None):
        self.root, self.at = root, LAYOUTS[layout]
        self.cwd = root
        self.links = root / "links"
        self.links.mkdir()
        self.write(self.at.bundle + FILE, BEFORE)
        if len(self.at.bundle) - len(self.at.folder) < 2:         # one further down comes along
            self.write((*self.at.bundle, *FILE[:2], "Autosave", "songData"), b"not copied")
        beside = [self.at.folder + name for name in (("notes.txt",), (".hidden",), ("Bounces", "July", "mix.wav"))]
        audio = [self.at.bundle[:-1] + ("Audio Files", *name) for name in (("1.wav",), ("Vox", "2.wav"))]
        for label in beside + (audio if self.at.audio else []):
            self.write(label, label[-1].encode())
        self.given, folder = self.named(way)
        self.copied = self.at.folder if folder else self.at.with_bundle
        typed = CAPITALS if "capitals" in way else DECOMPOSED if "decomposed" in way else str
        self.spelled = {self.copied[-1], str(renamed(self.copied[-1:], typed))}
        self.out, self.out_label = self.placed(out)
        self.dest = (*self.out_label, self.copied[-1])
        self.second, self.second_label = self.read(second) if second else (None, None)

    def path(self, label: tuple[str, ...]) -> Path:
        return self.root.joinpath(*label)

    def write(self, label: tuple[str, ...], data: bytes) -> None:
        self.path(label).parent.mkdir(parents=True, exist_ok=True)
        self.path(label).write_bytes(data)

    def link(self, name: str, target: Path) -> Path:
        made = self.links / name
        made.parent.mkdir(exist_ok=True)
        made.symlink_to(target)
        return made

    def named(self, way: str) -> tuple[Path, bool]:
        """The path given for the project, and whether it names the folder."""
        bundle, folder = self.path(self.at.bundle), self.path(self.at.folder)
        if way in ("bundle from its folder", "folder from above", "dot", "dot dot"):
            self.cwd = {"bundle from its folder": bundle.parent, "folder from above": folder.parent, "dot": folder,
                        "dot dot": folder / "Bounces"}[way]
        match way:
            case "bundle from its folder":
                return Path(bundle.name), False
            case "folder from above":
                return Path(folder.name), True
            case "dot":
                return Path("."), True
            case "dot dot":
                return Path(".."), True
            case "down and up":
                return folder / "Bounces" / "..", True
            case "bundle link":
                return self.link("Today.logicx", bundle), False
            case "link to a link":
                return self.link("Newest.logicx", self.link("Today.logicx", bundle)), False
            case "relative link":
                return self.link("Today.logicx", Path("..", *self.at.bundle)), False
            case "folder link":
                return self.link("Today", folder), True
            case "under a linked folder":
                return self.link("Desk", self.path(("Desk",))).joinpath(*self.at.bundle[1:]), False
            case "folder holding a link":
                return self.link("Holder/Today.logicx", bundle).parent, False
            case "bundle in capitals":
                return self.root / renamed(self.at.bundle, CAPITALS), False
            case "folder in capitals":
                return self.root / renamed(self.at.folder, CAPITALS), True
            case "bundle decomposed":
                return self.root / renamed(self.at.bundle, DECOMPOSED), False
        return (folder, True) if way == "folder" else (bundle, False)

    def placed(self, out: str) -> tuple[Path, tuple[str, ...]]:
        """The path given for `--out`, and the folder it is."""
        own, used = self.copied[:-1], ("Renders",)
        if out == "new":
            return self.root / "Renders/july", ("Renders", "july")
        if out in ("in use", "in use, linked", "earlier copy"):
            self.write((*used, "thesis.txt"), b"thesis")
            if out == "earlier copy":
                self.write((*used, self.copied[-1], "MY-NOTES.txt"), b"mine")
            return (self.link("Renders", self.path(used)) if "linked" in out else self.path(used)), used
        match out:
            case "own in capitals":
                return self.root / renamed(own, CAPITALS), own
            case "own decomposed":
                return self.root / renamed(own, DECOMPOSED), own
            case "own, linked":
                return self.link("Own", self.path(own)), own
            case "own from inside":
                return Path(os.path.relpath(self.path(own), self.cwd)), own
            case "the copied folder":
                return self.path(self.copied), self.copied
            case "the copied folder in capitals":
                return self.root / renamed(self.copied, CAPITALS), self.copied
            case "inside" | "inside, linked":
                inside = self.path(self.copied) / "Bounces"
                return self.link("Bounces", inside) if "linked" in out else inside, (*self.copied, "Bounces")
            case "above":
                return self.path(("Desk",)), ("Desk",)
        return self.path(own), own

    def read(self, second: str) -> tuple[Path, tuple[str, ...]]:
        """The path given for a second project, and the place it is read from."""
        inside = not self.dest[-1].endswith(".logicx")
        there = (*self.dest, OTHER) if inside else self.dest
        beside = (*self.out_label, OTHER)
        label = {"elsewhere": ("Other", self.copied[-1], OTHER)}.get(second, beside if second.startswith("beside") else there)
        if second == "a link there" and self.dest[:len(self.copied)] != self.copied:
            real = ("Other", OTHER)
            self.write(real + FILE, SECOND)
            self.path(label).parent.mkdir(parents=True, exist_ok=True)
            if not self.path(label).exists():
                self.path(label).symlink_to(self.path(real))
        elif not self.path(label + FILE).exists():
            self.write(label + FILE, SECOND)
        if second == "there, linked":
            return self.link(OTHER, self.path(label)), label
        if second == "beside, through the copy":
            self.path(self.dest).mkdir(parents=True, exist_ok=True)
            return self.path(self.dest) / ".." / OTHER, label
        if "typed from inside" in second:
            return Path(os.path.relpath(self.path(label), self.cwd)), label
        if second == "there in capitals":
            return self.root / renamed(label, CAPITALS), label
        return (self.path(label[:-1]) if second == "there by its folder" else self.path(label)), label

    def over(self) -> str | None:
        """What the copy would go over: "itself", "the other", or None."""
        def holds(a, b) -> bool:
            return b[:len(a)] == a
        if holds(self.dest, self.copied) or holds(self.copied, self.dest):
            return "itself"
        return "the other" if self.second_label and holds(self.dest, self.second_label) else None


def one_spelling(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def tree(root: Path) -> dict[str, object]:
    """Every file, folder and link under ``root`` by its name in one spelling, links not followed."""
    found: dict[str, object] = {}
    for folder, folders, files in os.walk(root):
        for name in folders + files:
            path = Path(folder, name)
            found[one_spelling(str(path.relative_to(root)))] = (os.readlink(path) if path.is_symlink() else
                                                                "folder" if path.is_dir() else path.read_bytes())
    return found


def under(found: dict[str, object], label: tuple[str, ...]) -> dict[str, object]:
    top = one_spelling("/".join(label))
    return {name[len(top):]: what for name, what in found.items() if f"{name}/".startswith(f"{top}/")}


def edited(case: Case) -> None:
    reads = {"reads": [case.second]} if case.second else {}
    with copying(case.given, case.out, **reads) as copied:
        data_file = copied["dest"].joinpath(*FILE)
        data_file.write_bytes(retrack(data_file.read_bytes(), MAP, CATEGORY)[0])


def retracked(case: Case) -> None:
    retrack_bundle(case.given, case.out, MAP, CATEGORY)


def run(case: Case, write) -> str | None:
    """``write`` from the case's folder -> the refusal or the error, or None."""
    with contextlib.chdir(case.cwd), contextlib.redirect_stdout(io.StringIO()):
        try:
            write(case)
        except ValueError as e:
            return str(e)
        except OSError as e:
            return repr(e)
    return None


def wrong(case: Case, before: dict[str, object], refusal: str | None) -> str | None:
    """What is not as the case was made to come out, or None."""
    after, over = tree(case.root), case.over()
    if over:
        if not refusal or not refusal.startswith("refusing: "):
            return f"not refused though its copy goes over {over}: {refusal}"
        return None if after == before else "refused, and changed something"
    if refusal:
        return f"refused: {refusal}"
    made, source = under(after, case.dest), under(before, case.copied)
    expected = {name: AFTER if what == BEFORE else what for name, what in source.items() if "/autosave" not in name}
    if made != expected:
        return f"the copy holds {sorted(made)}, not {sorted(expected)}, or is not edited"
    dest = one_spelling("/".join(case.dest))
    if not (names := set(os.listdir(case.path(case.out_label)))) & case.spelled:
        return f"the copy's name is spelled another way: {sorted(names)}, not {sorted(case.spelled)}"
    gone = {name for name in before if before[name] != after.get(name)} - {dest + name for name in under(before, case.dest)}
    new = after.keys() - before.keys() - {dest + name for name in made} - {
        one_spelling("/".join(case.out_label[:n + 1])) for n in range(len(case.out_label))}
    return f"outside the copy: changed {sorted(gone)}, new {sorted(new)}" if gone or new else None


def cases():
    """Every project by every `--out`, each with both writers; the second projects with three ways to name the first."""
    for layout, way, out in itertools.product(LAYOUTS, WAYS, OUTS):
        yield layout, way, out, None, edited
        yield layout, way, out, None, retracked
    for layout, way, out, second in itertools.product(LAYOUTS, ("bundle", "dot", "bundle link"), OUTS, SECONDS):
        yield layout, way, out, second, edited


class CopyPathsTest(unittest.TestCase):
    def test_a_copy_goes_over_nothing_and_holds_the_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            (base / "a").mkdir()
            one_name = (base / "A").exists()
            count = refusals = 0
            for layout, way, out, second, write in cases():
                if not one_name and "capitals" in f"{way}{out}{second}":
                    continue
                shutil.rmtree(base / "a")
                (base / "a").mkdir()
                case = Case(base / "a", layout, way, out, second)
                before = tree(case.root)
                problem = wrong(case, before, run(case, write))
                count += 1
                refusals += case.over() is not None
                with self.subTest(project=layout, named=way, out=out, second=second, by=write.__name__):
                    self.assertIsNone(problem)
        self.assertGreater(count, 2500)
        self.assertGreater(refusals, 1000)


if __name__ == "__main__":
    unittest.main()
