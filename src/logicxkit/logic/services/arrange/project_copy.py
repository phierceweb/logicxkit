"""Copy a project for an edit: find the bundle, refuse an output that overlaps the input, leave
the alternatives an earlier Logic saved, stage the copy beside its destination, and set a folder
already there aside until the caller finishes the copy or undoes it. The input is never written."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

from ..stream.validate import FORMAT_AT, MEASURED_FORMAT, file_format, require_measured_format, writes_format


def find_project(path: Path) -> Path:
    """Accept a .logicx, or a project folder containing one."""
    if path.suffix == ".logicx":
        return path
    found = sorted(path.glob("*.logicx")) or sorted(path.glob("*/*.logicx"))
    if not found:
        raise ValueError(f"no .logicx found under {path}")
    return found[0]


def _clone_tree(src: Path, dest: Path) -> None:
    """Copy a tree, preferring APFS clonefile — a song folder is often gigabytes of audio.

    ``cp -c`` makes copy-on-write clones: effectively instant and no extra disk, while still
    producing fully independent files. On failure it can leave a partial destination, so that
    is cleared before falling back rather than letting copytree trip over it.

    A bundle's ``Alternatives/*/Autosave*`` stays behind: Logic offers it on open, and it holds
    the source as it was before any edit to the copy.
    """
    done = subprocess.run(["cp", "-c", "-R", str(src), str(dest)], capture_output=True)
    if done.returncode != 0:
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
    for autosave in [*dest.glob("Alternatives/*/Autosave*"), *dest.glob("*.logicx/Alternatives/*/Autosave*")]:
        if autosave.is_dir():
            shutil.rmtree(autosave)
        else:
            autosave.unlink()


def _inside(path: Path, folder: Path) -> bool:
    """Whether ``path`` is ``folder`` or in it, by the files themselves: one folder answers to its name in
    other capitals and through a link."""
    return folder.exists() and any(p.exists() and p.samefile(folder) for p in (path, *path.parents))


def _refuse_destructive_output(project: Path, root: Path, dest_root: Path) -> None:
    """Never let the output path alias the input — the run would delete the source.

    ``--out in`` is one keystroke from the documented ``--out out``, and a folder at the destination
    is deleted once the copy is finished, so without this the input project and all its audio are gone.
    """
    if _inside(root, dest_root) or _inside(dest_root.resolve(), root):
        raise ValueError(
            f"refusing: output '{dest_root}' overlaps the input '{root}' — "
            "this would delete the source project. Choose an --out outside it.")
    if not project.exists():
        raise ValueError(f"input project does not exist: {project}")


def _refuse_over_a_read(reads: Iterable[Path], dest_root: Path) -> None:
    """Refuse a copy that would take the place of a project the run reads: it would be deleted, and what is
    read once the copy is made would be the copy's own."""
    for read in map(find_project, reads):
        if _inside(Path(os.path.abspath(read)), dest_root) or _inside(read.resolve(), dest_root):
            raise ValueError(f"refusing: the copy would go over {read}, which this run reads. Choose another --out.")


def _refuse_nested_output(root: Path, dest_dir: Path) -> None:
    """``dest_dir`` names the directory the copy goes INTO, not the copy itself.

    Pointing it at a previous output nests a fresh copy inside the stale one, which then sits
    at the path the user opens — the build looks like it did nothing.
    """
    if dest_dir.name == root.name and (dest_dir / f"{root.name}.logicx").exists():
        raise ValueError(
            f"--out '{dest_dir}' is already a copy of '{root.name}'. Pass the containing "
            f"directory ('{dest_dir.parent}'); otherwise the copy nests at "
            f"'{dest_dir / root.name}' and the stale one keeps the path you open.")


def stale_alternatives(project: Path) -> dict[str, int]:
    """The alternatives an earlier Logic saved in a format the running command does not write
    (`validate.writing_formats`), by name -> format word. They are left as they
    are when a current one sits beside them, as Logic keeps such bundles itself; with no current
    alternative (none at all included), or one saved by a later Logic, nothing is copied."""
    stale: dict[str, int] = {}
    stale_head = b""
    current = 0
    for data_file in sorted(project.glob("Alternatives/*/ProjectData")):
        with data_file.open("rb") as f:
            head = f.read(FORMAT_AT + 2)
        found = file_format(head)
        if found is not None and found < MEASURED_FORMAT and not writes_format(found):
            stale[data_file.parent.name] = found
            stale_head = stale_head or head
            continue
        try:
            require_measured_format(head)
        except ValueError as e:
            raise ValueError(f"Alternatives/{data_file.parent.name}: {e}") from None
        current += 1
    if not stale and not current:
        raise ValueError(f"{project.name}: no Alternatives/*/ProjectData — not a project Logic has saved")
    if not current:
        name = next(iter(stale))
        try:
            require_measured_format(stale_head)
        except ValueError as e:
            raise ValueError(f"Alternatives/{name}: {e}") from None
    return stale


def left_line(name: str, word: int) -> str:
    return f"Alternatives/{name} left as it is: saved by an earlier Logic (file format {word})"


def project_folder(project: Path) -> Path:
    """The folder a project lives in when Logic keeps its recordings beside it (an `Audio
    Files` sibling), else the bundle itself. A copy that took only the bundle would open with
    every region missing."""
    parent = project.parent
    return parent if (parent / "Audio Files").is_dir() else project


def source_of(src: Path) -> tuple[Path, Path]:
    """The bundle ``src`` names and the folder copied for it, in full and with links followed: a link copied
    as a link leaves the edit in the original, and ``.`` has no name to give the copy."""
    project, folder = find_project(src).resolve(), src.resolve()
    if src.suffix != ".logicx" and project.is_relative_to(folder):
        return project, folder
    return project, project_folder(project)


def _beside(dest_root: Path, state: str) -> Path:
    return dest_root.with_name(f".{dest_root.name}.{state}")


def _put_back(dest_root: Path, aside: Path) -> None:
    """Delete the copy at ``dest_root``, the folder set aside back in its place first: deleting takes
    long enough for a second Ctrl-C."""
    discard = _beside(dest_root, "discard")
    if dest_root.exists():
        dest_root.rename(discard)
    if aside.exists():
        aside.rename(dest_root)
    if discard.exists():
        shutil.rmtree(discard)


def _swap_in(root: Path, dest_root: Path) -> Path | None:
    """Clone ``root`` to ``dest_root``, the folder there set aside and returned; on any failure,
    Ctrl-C included, the clone goes and that folder is back."""
    staging, aside = _beside(dest_root, "partial"), _beside(dest_root, "previous")
    if staging.exists():
        shutil.rmtree(staging)
    there = dest_root.exists()
    try:
        _clone_tree(root, staging)
        if dest_root.exists():
            dest_root.rename(aside)
        staging.rename(dest_root)
    except BaseException:
        if aside.exists() or not there:
            _put_back(dest_root, aside)
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return aside if aside.exists() else None


def copy_project(src: Path, dest_dir: Path, reads: Iterable[Path] = ()) -> dict:
    """Safely copy a project into ``dest_dir`` — the whole project folder when the bundle has
    an `Audio Files` sibling. Input is never written. ``reads`` names the other projects the run reads.

    A folder already at the destination is set aside as ``.<name>.previous`` ("previous" in the
    result, or None); the caller ends with `finish_copy` or `undo_copy`. One found set aside at the
    start belongs to a run that was killed, so what is at the destination is that run's copy: it is
    removed and the folder put back first ("recovered").
    """
    project, root = source_of(src)
    dest_root = dest_dir / root.name
    _refuse_destructive_output(project, root, dest_root)
    _refuse_over_a_read(reads, dest_root)
    _refuse_nested_output(root, dest_dir)
    left = stale_alternatives(project)

    if dest_dir.exists() and not dest_dir.is_dir():
        raise ValueError(f"--out {dest_dir} is a file, not a directory")
    if dest_root.is_symlink() or (dest_root.exists() and not dest_root.is_dir()):
        raise ValueError(f"refusing: {dest_root} is not a folder; move it away or choose another --out")
    dest_dir.mkdir(parents=True, exist_ok=True)
    discard, aside = _beside(dest_root, "discard"), _beside(dest_root, "previous")
    if discard.exists():
        shutil.rmtree(discard)
    recovered = aside.exists()
    if recovered:
        if dest_root.exists():
            shutil.rmtree(dest_root)
        aside.rename(dest_root)
    previous = _swap_in(root, dest_root)
    dest = dest_root if root == project else dest_root / project.relative_to(root)
    return {"source": find_project(src), "root": root, "dest_root": dest_root, "dest": dest, "left": left,
            "previous": previous, "recovered": recovered}


def finish_copy(copied: dict) -> Path | None:
    """Remove the folder `copy_project` set aside. Returns the path when it could not be removed,
    else None; never raises for that. It is renamed first: a delete that stops part-way must not
    leave a folder the next run would put back over the newer output."""
    previous = copied["previous"]
    if previous is None:
        return None
    discard = _beside(copied["dest_root"], "discard")
    try:
        previous.rename(discard)
    except OSError:
        return previous
    try:
        shutil.rmtree(discard)
    except OSError:
        return discard
    return None


def undo_copy(copied: dict) -> bool:
    """Remove the copy and put back the folder set aside. True when a folder was put back."""
    _put_back(copied["dest_root"], _beside(copied["dest_root"], "previous"))
    return copied["previous"] is not None
