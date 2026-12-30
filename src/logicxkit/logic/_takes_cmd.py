"""`logic takes` — every take folder on the tracks: its lanes, the audio on each, and the lane that plays, a comp's
pieces with the takes they are from (`take_folders.py`). `--flatten` writes a copy where the lane that plays is ordinary
regions on the track (`take_flatten.py`), `--unpack` one where each lane has a track (`_takes_unpack.py`), `--play` one
where another lane plays (`_takes_play.py`)."""

from __future__ import annotations

import json
from pathlib import Path

from ._args import JSON_HELP, PROJECT_HELP
from ._edit import CommandError, closing, first_project_data, out_or_plan, run_step, written_alternatives
from ._takes_found import folders_named, require_folders
from ._takes_play import cmd_play
from ._takes_unpack import cmd_unpack
from .services.arrange.project_copy import find_project
from .services.project.project import project_metadata
from .services.regions.audio_regions import AudioRegion
from .services.regions.take_flatten import flatten
from .services.regions.take_folders import Lane, TakeFolder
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


def cmd_flatten(args) -> int:
    """Flatten the take folders of a track, or of the song, on a copy."""
    if args.json:
        print("  --json goes with the listing, not with --flatten")
        return 2
    if args.plan or args.out:                                # refused before a copy is made
        require_folders(args, "flatten")
    gone: dict[Path, list] = {}

    def step(data, count, data_file):
        gone[data_file], m = [], meter(data)
        for f in folders_named(data, count, args.track)[0]:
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
    if sum(map(bool, (args.flatten, args.unpack, args.play))) > 1:
        print("  one of --flatten, --unpack and --play a run")
        return 2
    if args.all_sound and not args.unpack:
        print("  --all-sound goes with --unpack")
        return 2
    if args.flatten:
        return cmd_flatten(args)
    if args.unpack:
        return cmd_unpack(args)
    if args.play:
        return cmd_play(args)
    if args.out or args.plan:
        print("  --out and --plan go with --flatten, --unpack or --play; the listing writes nothing")
        return 2
    project = find_project(Path(args.project))
    data = first_project_data(project)
    count = project_metadata(project, written_alternatives(project)[0].parent.name).get("tracks")
    (folders, has), m = folders_named(data, count, args.track), meter(data)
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
    ap = sub.add_parser("takes", help="every take folder: its lanes, the audio on each and the lane that plays; "
                                            "--flatten, --unpack and --play write a copy")
    ap.add_argument("project", help=PROJECT_HELP)
    ap.add_argument("--track", metavar="NAME", help="only this track's folders")
    ap.add_argument("--flatten", action="store_true",
                    help="write a copy where the lane that plays is ordinary regions on the track, and the folder is gone")
    ap.add_argument("--unpack", action="store_true",
                    help="write a copy where each other lane is on a new track of its own under the folder's, muted, and the folder is gone")
    ap.add_argument("--all-sound", action="store_true", help="with --unpack: leave the regions unmuted")
    ap.add_argument("--play", action="append", metavar="TRACK=LANE",
                    help="write a copy where that lane of the track's take folder plays, by the number the listing gives it (repeatable)")
    out_or_plan(ap, "with --flatten, --unpack or --play: output directory (a copy)")
    ap.add_argument("--json", action="store_true", help=JSON_HELP)
    ap.set_defaults(func=cmd_takes)
