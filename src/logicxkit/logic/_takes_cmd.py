"""`logic takes` — every take folder on the tracks: its lanes, the audio on each, and the lane that plays, a comp's
pieces with the takes they are from (`take_folders.py`). `--flatten` writes a copy where the lane that plays is ordinary
regions on the track (`take_flatten.py`)."""

from __future__ import annotations

import json
from pathlib import Path

from ._args import JSON_HELP, PROJECT_HELP
from ._edit import CommandError, closing, first_project_data, out_or_plan, run_step, written_alternatives
from .services.arrange.project_copy import find_project
from .services.arrange.stacks import read_tracks
from .services.arrange.trackname import objects_named
from .services.project.project import project_metadata
from .services.regions.audio_regions import AudioRegion
from .services.regions.take_flatten import flatten
from .services.regions.take_folders import Lane, TakeFolder, read_take_folders
from .services.song.signature import Meter, meter


def summary(folder: TakeFolder) -> str:
    plays = f"lane {folder.playing.number} plays" if folder.playing else "no single lane is marked as playing"
    return f"{len(folder.lanes)} lane(s), {plays}"


def folder_json(folder: TakeFolder, m: Meter) -> dict:
    def region(r: AudioRegion) -> dict:
        return {"name": r.name, "start": r.start, "bar": m.bar(r.start), "frames": r.frames, "offset": r.offset, "piece": r.piece,
                "take": folder.take_of(r), "file": vars(r.file) if r.file else None}
    return {"track": folder.track, "row": folder.row, "name": folder.name, "start": folder.start, "bar": m.bar(folder.start),
            "playing": folder.playing.number if folder.playing else None,
            "lanes": [{"number": lane.number, "plays": lane.plays, "unread": lane.unread, "regions": [region(r) for r in lane.regions]}
                      for lane in folder.lanes]}


def _lane_lines(folder: TakeFolder, lane: Lane, m: Meter) -> list[str]:
    rest = []
    for r in lane.regions:
        offset = f" from {r.offset}" if r.offset else ""
        take = folder.take_of(r)
        rest.append(f"{r.name!r:22s} bar {m.bar(r.start):6.2f}  {r.frames} frames{offset}  {r.file.name if r.file else '(file record missing)'}"
                    + (f"  (the take on lane {take})" if take else ""))
    if lane.unread:
        rest.append(f"{lane.unread} region(s) not read: not audio, or the record is missing")
    heads = [f"  {'plays' if lane.plays else '':5s}  {f'lane {lane.number}':7s}  "] + [" " * 18] * len(rest)
    return [head + text for head, text in zip(heads, rest or ["empty"], strict=False)]


def _named(data: bytes, count: int | None, track: str | None) -> tuple[list[TakeFolder], bool]:
    """The take folders of ``track``, or all of them, and whether the project has a track of that name."""
    folders = read_take_folders(data, count)
    if not track:
        return folders, True
    objects = objects_named(read_tracks(data, count), track)
    return [f for f in folders if f.object_id in objects], bool(objects)


def cmd_flatten(args) -> int:
    """Flatten the take folders of a track, or of the song, on a copy."""
    if args.json:
        print("  --json goes with the listing, not with --flatten")
        return 2
    if args.plan or args.out:                                # refused before a copy is made
        project = find_project(Path(args.project))
        found = [_named(f.read_bytes(), project_metadata(project, f.parent.name).get("tracks"), args.track)
                 for f in written_alternatives(project)]
        if not any(has for _folders, has in found):
            raise CommandError(f"no track named {args.track!r}")
        if not any(folders for folders, _has in found):
            raise CommandError(f"no take folder {f'on {args.track!r}' if args.track else 'in this project'}; nothing to flatten")
    gone: dict[Path, list] = {}

    def step(data, count, data_file):
        gone[data_file], m = [], meter(data)
        for f in _named(data, count, args.track)[0]:
            try:
                data, key = flatten(data, f, count)
            except ValueError as e:
                raise CommandError(f"{data_file.parent.name}: {e}") from None
            gone[data_file].append(key)
            print(f"  {data_file.parent.name}: {f.track}: {f.name!r} at bar {m.bar(f.start):g} flattened: "
                  f"{len(f.playing.regions)} region(s) of lane {f.playing.number}")
        return data

    code = run_step(args, step, moved=lambda _data, _count, data_file: gone[data_file])
    if code == 0:
        closing(args)
    return code


def cmd_takes(args) -> int:
    if args.flatten:
        return cmd_flatten(args)
    if args.out or args.plan:
        print("  --out and --plan go with --flatten; the listing writes nothing")
        return 2
    project = find_project(Path(args.project))
    data = first_project_data(project)
    count = project_metadata(project, written_alternatives(project)[0].parent.name).get("tracks")
    (folders, has), m = _named(data, count, args.track), meter(data)
    if not has:
        raise CommandError(f"no track named {args.track!r}")
    if args.json:
        print(json.dumps({"take_folders": [folder_json(f, m) for f in folders]}, indent=1))
        return 0
    print(f"{project.name}: {len(folders)} take folder(s)")
    for f in folders:
        print(f"  {f.track or '-':16s} {f.name!r:22s} bar {m.bar(f.start):6.2f}  {summary(f)}")
        for lane in f.lanes:
            print("\n".join(_lane_lines(f, lane, m)))
    return 0


def register(sub) -> None:
    ap = sub.add_parser("takes", help="every take folder: its lanes, the audio on each and the lane that plays; --flatten writes a copy")
    ap.add_argument("project", help=PROJECT_HELP)
    ap.add_argument("--track", metavar="NAME", help="only this track's folders")
    ap.add_argument("--flatten", action="store_true",
                    help="write a copy where the lane that plays is ordinary regions on the track, and the folder is gone")
    out_or_plan(ap, "with --flatten: output directory (a copy)")
    ap.add_argument("--json", action="store_true", help=JSON_HELP)
    ap.set_defaults(func=cmd_takes)
