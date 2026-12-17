"""What is under `--out` after a run killed, or stopped with Ctrl-C, at any of its file operations, and after the
run that follows it.

The names beside the destination start in every combination a run can meet; a first run ends well, is refused, or
is stopped at its nth operation, a delete or a copy then left half done; a second run is refused, or ends well. The
folder that was there first is the one set aside under `.previous` when there is one, the one at the destination
when not. It is whole after a refused run, and nothing of it is left after one that ended well. Where there was
none, a refused run leaves what the stopped run left at the destination. Ctrl-C comes before an operation, part-way
through it or straight after it. With nothing beside the destination yet, it leaves what was there at once when it
comes while the copy is made, and while a refused copy is deleted the folder is already back."""

import contextlib
import io
import itertools
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_retrack import project

from logicxkit.logic._edit import CommandError, copying
from logicxkit.logic.services.arrange import project_copy

NAME = "Song.logicx"
AT = {"previous": f".{NAME}.previous", "partial": f".{NAME}.partial", "discard": f".{NAME}.discard", "dest": NAME}
MINE = {"MY-NOTES.txt", "Alternatives/000/ProjectData"}
COPY = {"Alternatives/000/ProjectData"}


class Killed(BaseException):
    """Once raised, every later operation raises it too: a killed run's handlers never ran."""


STOPS = ((Killed, False), (KeyboardInterrupt, False), (KeyboardInterrupt, True))


class Operations:
    """Path.rename, shutil.rmtree and the clone, the ``kill``th stopped: by ``error``, half done when it can be, or
    ``after`` it is done. After `Killed` nothing more happens."""

    def __init__(self, kill: int | None, error: type[BaseException], after: bool = False):
        self.kill, self.count, self.error, self.after = kill, 0, error, after
        self.rename, self.rmtree, self.stopped = Path.rename, shutil.rmtree, None

    def stops(self) -> bool:
        if self.error is Killed and self.kill is not None and self.count > self.kill:
            raise Killed
        self.count += 1
        return self.kill is not None and self.count == self.kill + 1

    def run(self, name: str, whole, half=lambda: None) -> None:
        if not self.stops():
            whole()
            return
        self.stopped = name
        whole() if self.after else half()
        raise self.error

    def renames(self, path, target):
        self.run("rename", lambda: self.rename(path, target))

    def removes(self, path, *rest, **named):
        self.run("delete", lambda: self.rmtree(path, *rest, **named),
                 lambda: next(p for p in sorted(Path(path).rglob("*")) if p.is_file()).unlink())

    def clones(self, src, dest):
        self.run("clone", lambda: shutil.copytree(src, dest), dest.mkdir)

    def patched(self):
        return (mock.patch.object(Path, "rename", lambda p, t: self.renames(p, t)),
                mock.patch.object(project_copy.shutil, "rmtree", self.removes),
                mock.patch.object(project_copy, "_clone_tree", self.clones))


def files(folder: Path) -> set[str]:
    return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}


class KilledRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "in" / NAME
        self.fill(self.source, "")
        self.out = self.root / "out"

    def fill(self, folder: Path, whose: str) -> None:
        (folder / "Alternatives/000").mkdir(parents=True)
        (folder / "Alternatives/000/ProjectData").write_bytes(project() + whose.encode())
        if whose:
            (folder / "MY-NOTES.txt").write_text(whose)

    def start(self, states: tuple[str, ...]) -> None:
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir()
        for state in states:
            self.fill(self.out / AT[state], "mine" if state == states[0] and state in ("previous", "dest") else "other")

    def run_once(self, ending: str, kill: int | None = None, error: type[BaseException] = Killed,
                 after: bool = False) -> tuple[bool, int]:
        """One run through `_edit.copying` -> whether it was stopped, and the operations it made; ``copied`` says
        whether its copy was in place by then, ``stopped`` what it was stopped at."""
        operations, self.copied = Operations(kill, error, after), False
        a, b, c = operations.patched()
        with a, b, c, contextlib.redirect_stdout(io.StringIO()):
            try:
                with copying(self.source, self.out):
                    self.copied = True
                    if ending == "refused":
                        raise CommandError("no track of that name")
            except error:
                self.stopped = operations.stopped
                return True, operations.count
            except CommandError:
                pass
        return False, operations.count

    def whose(self, folder: Path) -> str | None:
        """Whose the folder at the destination is: "mine" when it is all there, "copy", "nothing", or what is wrong."""
        if not folder.exists():
            return "nothing"
        found = files(folder)
        if found == MINE:
            return (folder / "MY-NOTES.txt").read_text()
        return "copy" if found == COPY else f"broken: {sorted(found)}"

    def test_the_folder_there_first_comes_through_every_kill(self):
        cases = 0
        order = ("previous", "dest", "partial", "discard")
        for size in range(len(order) + 1):
            for states in itertools.combinations(order, size):
                mine = states[:1] in (("previous",), ("dest",))
                for ending in ("well", "refused"):
                    self.start(states)
                    killed, operations = self.run_once(ending)
                    self.assertFalse(killed)
                    for kill, (error, late) in ((None, (Killed, False)), *itertools.product(range(operations), STOPS)):
                        for after in ("refused", "well"):
                            with self.subTest(there=states, first=ending, stopped_at=kill, by=error.__name__, late=late,
                                              then=after):
                                self.start(states)
                                killed, _ = self.run_once(ending, kill, error, late)
                                self.assertEqual(killed, kill is not None)
                                if error is KeyboardInterrupt and states in ((), ("dest",)):
                                    if not self.copied:
                                        self.assertEqual([p.name for p in self.out.iterdir()], [NAME] * len(states))
                                    if not self.copied or (ending, self.stopped) == ("refused", "delete"):
                                        self.assertEqual(self.whose(self.out / NAME), "mine" if mine else "nothing")
                                finished = ending == "well" and (not killed or not (self.out / AT["previous"]).exists()
                                                                 and self.whose(self.out / NAME) == "copy")
                                left = self.whose(self.out / NAME)
                                self.assertFalse(self.run_once(after)[0])
                                self.assertEqual([p.name for p in self.out.iterdir() if p.name != NAME], [])
                                expected = "copy" if after == "well" or finished else "mine" if mine else left
                                self.assertEqual(self.whose(self.out / NAME), expected)
                                cases += 1
        self.assertGreater(cases, 1200)


if __name__ == "__main__":
    unittest.main()
