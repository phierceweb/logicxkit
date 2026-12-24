"""What every apply command shares: copy the project, edit each ProjectData, never the input."""

from __future__ import annotations

import plistlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pw_foundation.utils.io import atomic_write_bytes

from .services.stream.integrity import require_no_regression
from .services.project.project import project_metadata
from .services.arrange.project_copy import (copy_project, find_project, finish_copy, left_line, stale_alternatives,
                                            undo_copy)
from .services.mixer.routing_loops import new_loops
from .services.mixer.transplant import owner_of
from .services.stream.validate import tolerating


class CommandError(Exception):
    """A user-facing failure: printed, exit 1."""


PLANNED = "Planned only: nothing was written."
NEEDS_OUT = "  name the copy's directory with --out, or ask for --plan"
_planned_tracks: dict[Path, int] | None = None      # while a plan's step runs: the track count it would store


Step = Callable[[bytes, "int | None", Path], bytes]
Moved = Callable[[bytes, "int | None", Path], Iterable[tuple[int, int, int]]]


@contextmanager
def copying(project: Path, out: Path, reads: Iterable[Path] = ()) -> Iterator[dict]:
    """`copy_project` as a block. When it ends, the folder set aside is removed; when it raises, the copy is
    discarded and that folder put back, since part of the copy may already be written.
    A block that sets ``copied["unchanged"]``, its run failing with nothing changed, has that folder put back too
    and ``copied["dest"]`` None."""
    copied = copy_project(project, out, reads)
    root = copied["dest_root"]
    if copied["recovered"]:
        print(f"put back : {root}, set aside by a run that did not finish")
    try:
        yield copied
    except BaseException:
        _discard(copied)
        raise
    if copied.get("unchanged") and copied["previous"] is not None:
        _discard(copied)
        copied["dest"] = None
        return
    left_over = finish_copy(copied)
    if left_over:
        print(f"left over: {left_over} could not be removed; delete it by hand")


def _discard(copied: dict) -> None:
    put_back = undo_copy(copied)
    print(f"discarded: {copied['dest_root']}")
    if put_back:
        print(f"put back : {copied['dest_root']} as it was before this run")


def edit_copy(project: Path, out: Path, step: Step, moved: Moved | None = None, reads: Iterable[Path] = (),
              failed: Callable[[], bool] = lambda: False, finish: Callable[[dict], None] = lambda copied: None) -> Path | None:
    """Copy ``project`` into ``out`` and run ``step(data, track_count, data_file)`` over every
    ProjectData in the copy. Each result is held against its input before it is written and read
    back after; any failure discards the whole copy. ``moved(data, track_count, data_file)`` names
    the region keys the step moves or removes on purpose in that alternative
    (`integrity_regions.region_keys`). ``reads``: the other projects ``step`` takes from. ``failed``,
    asked at the end: whether the run exits 1; if ``step`` changed nothing either, an earlier folder stays and
    the result is None. ``finish(copied)`` runs once every alternative is written, for what else of the copy
    changes (`copy_project`'s answer names it); if it raises, the copy is discarded too."""
    with copying(project, out, reads) as copied:
        dest, left, changed = copied["dest"], copied["left"], False
        print(f"into : {dest}\n")
        for name, word in left.items():
            print(f"  {left_line(name, word)}")
        for data_file in sorted(dest.rglob("Alternatives/*/ProjectData")):
            if data_file.parent.name in left:
                continue
            count = project_metadata(data_file.parents[2], data_file.parent.name).get("tracks")
            before = data_file.read_bytes()
            with tolerating(before):                 # a step answers for what it changes; the gate below for the rest
                after = step(before, count, data_file)
            now = project_metadata(data_file.parents[2], data_file.parent.name).get("tracks")     # a step may move it
            try:
                require_no_regression(before, after, removed=moved(before, count, data_file) if moved else (),
                                      track_counts=(count, now))
            except ValueError as e:
                raise CommandError(f"{data_file.parent.name}: {e}") from None
            atomic_write_bytes(data_file, after)
            if data_file.read_bytes() != after:
                raise CommandError(f"{data_file.parent.name}: the bytes on disk are not the bytes "
                                   "that passed the gate — the write did not land intact")
            changed = changed or after != before
            for loop in new_loops(before, after):
                print(f"  {data_file.parent.name}: warning: this leaves a routing loop: {' -> '.join(loop)}")
        finish(copied)
        copied["unchanged"] = not changed and failed()
    return copied["dest"]


def edit_display(project: Path, out: Path, step: Callable[[Path], None], reads: Iterable[Path] = ()) -> Path:
    """Copy ``project`` into ``out`` and run ``step(alternative)`` over every alternative of the
    copy — the DisplayState writers, which have no byte gate. A failure discards the copy, so no
    half-edited bundle is left under ``out``."""
    from .services.song.controlbar import alternative_dirs
    with copying(project, out, reads) as copied:
        dest, left = copied["dest"], copied["left"]
        print(f"into : {dest}\n")
        for name, word in left.items():
            print(f"  {left_line(name, word)}")
        for alternative in alternative_dirs(dest):
            if alternative.name in left:
                continue
            step(alternative)
    return dest


def written_alternatives(bundle: Path) -> list[Path]:
    """The ProjectData files a write edits, in name order: an earlier Logic's are left
    (`stale_alternatives`). All of them when the bundle would be refused."""
    found = sorted(bundle.glob("Alternatives/*/ProjectData"))
    try:
        left = stale_alternatives(bundle)
    except ValueError:
        left = {}
    return [f for f in found if f.parent.name not in left] or found


def plan_alternatives(bundle: Path) -> list[Path]:
    """`written_alternatives`, after printing the run's line for each alternative it leaves; a
    bundle the write refuses (`stale_alternatives`) is refused here too."""
    for name, word in stale_alternatives(bundle).items():
        print(f"  {left_line(name, word)}")
    return written_alternatives(bundle)


def plan_step(project: Path, step: Step, moved: Moved | None = None) -> None:
    """`edit_copy` with nothing copied or written: ``step`` over every alternative a write would
    edit, each with the input's own flaws tolerated and the same gate after. A track count the
    step moves (`bump_track_count`) is worked out for the gate and not stored."""
    global _planned_tracks
    for data_file in plan_alternatives(project):
        count = project_metadata(data_file.parents[2], data_file.parent.name).get("tracks")
        before = data_file.read_bytes()
        _planned_tracks = {}
        try:
            with tolerating(before):
                after = step(before, count, data_file)
            now = _planned_tracks.get(data_file, count)
        finally:
            _planned_tracks = None
        try:
            require_no_regression(before, after, removed=moved(before, count, data_file) if moved else (),
                                  track_counts=(count, now))
        except ValueError as e:
            raise CommandError(f"{data_file.parent.name}: {e}") from None
        for loop in new_loops(before, after):
            print(f"  {data_file.parent.name}: warning: this leaves a routing loop: {' -> '.join(loop)}")


def planning(args) -> bool:
    """Whether ``args`` asks for a plan; a namespace built without the flag asks for the write."""
    return bool(getattr(args, "plan", False))


def needs_out(args) -> bool:
    """Whether a writer was given neither a place for its copy nor ``--plan``; it says so."""
    if planning(args) or args.out:
        return False
    print(NEEDS_OUT)
    return True


def out_or_plan(parser, out_help: str = "output directory (a copy)") -> None:
    """The two arguments a writer of a copy takes: where the copy goes, or a plan in its place."""
    parser.add_argument("--out", help=f"{out_help}; not needed with --plan")
    parser.add_argument("--plan", action="store_true",
                        help="run the same edit in memory and print the lines the write would; writes nothing")


def run_step(args, step: Step, reads: Iterable[Path] = (), moved: Moved | None = None) -> int:
    """A writer's ``step`` on a copy under ``args.out``, or with ``args.plan`` in memory with nothing
    written -> the exit code: 2 with neither named, 1 on a refusal, which is printed."""
    if needs_out(args):
        return 2
    try:
        if planning(args):
            plan_step(find_project(Path(args.project)), step, moved)
        else:
            edit_copy(Path(args.project), Path(args.out), step, moved, reads)
    except CommandError as e:
        print(f"  {e}")
        return 1
    return 0


def closing(args, wrote: str = "", would: str = "") -> None:
    """A writer's last lines: its own after a write; after a plan what it would have done, and that
    nothing was written."""
    if planning(args):
        print("\n" + (f"{would}\n" if would else "") + PLANNED)
    elif wrote:
        print(f"\n{wrote}")


def display_source(bundle: Path) -> Path | None:
    """The first alternative a write would edit that carries a DisplayState.plist."""
    from .services.song.controlbar import alternative_dirs
    names = {f.parent.name for f in written_alternatives(bundle)}
    dirs = alternative_dirs(bundle)
    return next((d for d in dirs if d.name in names), dirs[0] if dirs else None)


def first_project_data(project: Path) -> bytes:
    """The first alternative a write edits."""
    bundle = find_project(project)
    found = written_alternatives(bundle)
    if not found:
        raise CommandError(f"no project at {bundle}")
    return found[0].read_bytes()


def bump_track_count(data_file: Path, by: int = 1) -> int:
    """``NumberOfTracks`` in the alternative's MetaData.plist, moved by ``by``; under `plan_step`
    worked out and not stored."""
    md_path = data_file.parent / "MetaData.plist"
    md = plistlib.loads(md_path.read_bytes())
    if _planned_tracks is not None:
        _planned_tracks[data_file] = _planned_tracks.get(data_file, int(md.get("NumberOfTracks", 0))) + by
        return _planned_tracks[data_file]
    md["NumberOfTracks"] = int(md.get("NumberOfTracks", 0)) + by
    atomic_write_bytes(md_path, plistlib.dumps(md))
    return md["NumberOfTracks"]


def object_by_name(data: bytes, name: str, count: int | None) -> int:
    """The track object named ``name`` in the arrange list; exactly one must match. A name a
    stack header shares with a channel — ``Drums``, ``Bass`` — is written ``Drums (Sub 1)``
    or ``Drums (Aux 2)``: the mixer label in parentheses picks the row."""
    from .services.arrange.stacks import read_tracks
    from .services.arrange.trackname import one_object
    try:
        return one_object(read_tracks(data, count), name)
    except ValueError as e:
        raise CommandError(str(e)) from None


def owner_by_label(data: bytes, label: str) -> int:
    """The channel owner carrying mixer label ``label`` (``Audio 5``, ``Bus 15``, ``Sub 3``)."""
    owner = owner_of(data, label.strip())
    if owner is None:
        raise CommandError(f"no channel labelled {label.strip()!r}")
    return owner


def pairs(specs: list[str]) -> list[tuple[str, str]]:
    """``LABEL`` or ``DST_LABEL=SRC_LABEL`` -> (dst, src)."""
    out = []
    for spec in specs:
        dst, _, src = spec.partition("=")
        out.append((dst.strip(), (src or dst).strip()))
    return out
