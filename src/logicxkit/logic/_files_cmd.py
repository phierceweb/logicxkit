"""`logic files` — every audio file a project names, with what uses it, what is not on disk, and what lies in its audio
folders without being named (`services/project/audio_files.py`); `--clean` writes a copy without the ones nothing uses
(`services/project/audio_clean.py`)."""

from __future__ import annotations

import json
from pathlib import Path

from ._args import JSON_HELP, PROJECT_HELP
from ._edit import PLANNED, CommandError, edit_copy, needs_out, out_or_plan, plan_step, planning
from .services.arrange.project_copy import find_project, source_of, stale_alternatives
from .services.project.audio_clean import Leftovers, clean_copy, leftovers
from .services.project.audio_files import HIDDEN, PLAYED, STATES, TAKE, UNPLAYED, SongFile, Use, song_files, unlisted_files
from .services.regions.audio_remove import remove_files

UNLISTED, MISSING = "unlisted", "missing"


def _size(n: int) -> tuple[str, str]:
    """``n`` bytes as the Finder counts them, 1000 to the KB."""
    if n < 1000:
        return str(n), "B"
    unit, by = next((u, by) for u, by in (("GB", 10 ** 9), ("MB", 10 ** 6), ("KB", 1000)) if n >= by)
    return f"{n / by:.{2 if unit == 'GB' else 1}f}", unit


def _phrase(use: Use) -> str:
    on = ", ".join(track or "-" for track in use.tracks)
    return {PLAYED: f"{use.regions} region(s) on {on}" + (", muted" if use.muted else ""), TAKE: f"in a take folder on {on}",
            HIDDEN: "on a track alternative not showing, in a folder, or Smart Tempo's own", UNPLAYED: ""}[use.state]


def _used_by(file: SongFile, alternatives: list[str]) -> str:
    said = {name: _phrase(use) for name, use in file.uses.items()}
    if list(said) == alternatives and len(set(said.values())) == 1:
        return said[alternatives[0]]
    return "; ".join(f"{name}: {phrase or UNPLAYED}" for name, phrase in said.items())


def _row(state: str, size: int, name: str, *notes: str) -> str:
    number, unit = _size(size)
    return f"  {state:8s} {number:>8s} {unit:2s}  {name!r:22s}  {'  '.join(n for n in notes if n)}".rstrip()


def _totals(files: list[SongFile], unlisted: list[Path]) -> dict[str, dict[str, int]]:
    """How many files are in each state and their bytes on disk, and how many are not there."""
    out = {state: {"files": sum(f.state == state for f in files), "bytes": sum(f.size for f in files if f.state == state and f.path)}
           for state in STATES}
    out[UNLISTED] = {"files": len(unlisted), "bytes": sum(p.stat().st_size for p in unlisted)}
    out[MISSING] = {"files": sum(f.path is None for f in files)}
    return out


def _print_left_out(left: Leftovers) -> None:
    for f in left.files:
        print(_row("left out", f.size, f.name))
    for p in left.unlisted:
        print(_row("left out", p.stat().st_size, p.name, "no alternative names it"))
    for f in left.records:
        print(_row("record", f.size, f.name, f"left out of the song; the file stays in {f.path.parent}"))
    for f, why in left.kept:
        print(_row("kept", f.size, f.name, why))
    unplayed = [f for f in left.missing if f.state == UNPLAYED]
    if unplayed:
        print(f"  {len(unplayed)} unplayed file(s) not on disk stay named in the song")
    out = [f.size for f in left.files] + [p.stat().st_size for p in left.unlisted]
    print(f"\n  {len(out)} file(s) left out, {' '.join(_size(sum(out)))}; the copy has no project backups, which would name them")


def cmd_clean(args) -> int:
    """A copy of the project without the audio nothing uses."""
    if needs_out(args):
        return 2
    project, root = source_of(Path(args.project))
    stale = stale_alternatives(project)
    left = leftovers(project, root, stale=stale, unlisted=args.unlisted)
    if not left:
        print(f"{project.name}: no audio file is left over; nothing was written")
        return 1

    def step(data, _count, data_file):
        slots = left.slots(data_file.parent.name)
        return remove_files(data, slots) if slots else data
    try:
        if planning(args):
            plan_step(project, step)
        else:
            edit_copy(Path(args.project), Path(args.out), step,
                      finish=lambda copied: clean_copy(left, copied["dest_root"], copied["dest"], stale=stale))
    except CommandError as e:
        print(f"  {e}")
        return 1
    _print_left_out(left)
    if planning(args):
        print(f"\n{PLANNED}")
    return 0


def cmd_files(args) -> int:
    with_clean = [flag for flag, given in (("--out", args.out), ("--plan", args.plan), ("--unlisted", args.unlisted)) if given]
    without = [flag for flag, given in (("--json", args.json), ("--unplayed", args.unplayed), ("--missing", args.missing)) if given]
    if args.clean and without or with_clean and not args.clean:
        print(f"  {', '.join(without)}: not with --clean" if args.clean else f"  {', '.join(with_clean)}: only with --clean")
        return 2
    return cmd_clean(args) if args.clean else cmd_list(args)


def cmd_list(args) -> int:
    project = find_project(Path(args.project))
    alternatives = sorted(p.parent.name for p in project.glob("Alternatives/*/ProjectData"))
    files = sorted(song_files(project), key=lambda f: STATES.index(f.state))
    unlisted = unlisted_files(project, files)
    totals, listed = _totals(files, unlisted), len(files)
    if args.unplayed or args.missing:
        files = [f for f in files if (args.unplayed and f.state == UNPLAYED) or (args.missing and f.path is None)]
        unlisted = []
    if args.json:
        print(json.dumps({
            "alternatives": alternatives,
            "files": [{"name": f.name, "folder": f.folder, "path": str(f.path) if f.path else None, "size": f.size, "state": f.state,
                       "missing": f.path is None, "uses": {name: vars(use) for name, use in f.uses.items()}} for f in files],
            "unlisted": [{"path": str(p), "size": p.stat().st_size} for p in unlisted], "totals": totals}, indent=1))
        return 0
    print(f"{project.name}: {listed} audio file(s)" + (f" in {len(alternatives)} alternatives" if len(alternatives) > 1 else ""))
    for f in files:
        place = "(not on disk)" if f.path is None else f"(in {f.path.parent})" if f.outside else ""
        print(_row(f.state, f.size, f.name, _used_by(f, alternatives), place))
    for p in unlisted:
        print(_row(UNLISTED, p.stat().st_size, p.name))
    print()
    for state, total in totals.items():
        if total["files"] or state in (UNPLAYED, MISSING):
            size = f"  {' '.join(_size(total['bytes']))}" if "bytes" in total else ""
            print(f"  {state:8s} {total['files']:4d} file(s){size}")
    return 0


def register(sub) -> None:
    ap = sub.add_parser("files", help="every audio file: what plays it, what nothing plays, what is not on disk; --clean writes a copy "
                        "without the ones nothing uses")
    ap.add_argument("project", help=PROJECT_HELP)
    ap.add_argument("--unplayed", action="store_true", help="only the files nothing plays or holds")
    ap.add_argument("--missing", action="store_true", help="only the files that are not on disk; with --unplayed, both")
    ap.add_argument("--json", action="store_true", help=JSON_HELP)
    ap.add_argument("--clean", action="store_true", help="write a copy without the unplayed files that are on disk, and without "
                    "their records and the project backups; needs --out or --plan")
    ap.add_argument("--unlisted", action="store_true", help="with --clean: leave out the files no alternative names too")
    out_or_plan(ap, "with --clean: output directory (a copy)")
    ap.set_defaults(func=cmd_files)
