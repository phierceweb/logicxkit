"""Track-level apply commands: reorder · colour · rename · hide · add-track · stack-create.
Each writes a copy and never the input, or with `--plan` runs in memory and writes nothing; each
is one step an orchestrator can chain."""

from __future__ import annotations

from ._args import PROJECT_HELP
from ._edit import CommandError, bump_track_count, closing, object_by_name, out_or_plan, run_step

UNVERIFIED = "Unverified until opened in Logic."


def cmd_reorder(args) -> int:
    """Move a track before or after another one under the same parent."""
    from .services.arrange.reorder import move_track

    def step(data, count, data_file):
        for spec in args.move:
            track, _, rest = spec.partition(":")
            where, _, target = rest.partition(":")
            if where not in ("before", "after") or not target:
                raise CommandError(f"bad --move {spec!r}: use TRACK:before:OTHER or TRACK:after:OTHER")
            kw = {where: object_by_name(data, target, count)}
            data = move_track(data, object_by_name(data, track, count), track_count=count, **kw)
            print(f"  {data_file.parent.name}: {track} -> {where} {target}")
        return data
    return _run(args, step)


def cmd_colour(args) -> int:
    """Set track colours by palette index."""
    from .services.arrange.environment import set_colour
    from .services.stream.validate import require_full_walk, require_valid

    def step(data, count, data_file):
        require_full_walk(data)
        for spec in args.track:
            name, _, value = spec.rpartition("=")
            data = set_colour(data, object_by_name(data, name, count), int(value))
            print(f"  {data_file.parent.name}: {name} -> colour {value}")
        require_valid(data)
        return data
    return _run(args, step)


def cmd_rename(args) -> int:
    """Rename tracks."""
    from .services.arrange.environment import rename_track
    from .services.stream.validate import require_full_walk, require_valid

    def step(data, count, data_file):
        require_full_walk(data)
        for spec in args.track:
            old, _, new = spec.partition("=")
            if not new:
                raise CommandError(f"bad --track {spec!r}: use OLD=NEW")
            data = rename_track(data, object_by_name(data, old.strip(), count), new.strip())
            print(f"  {data_file.parent.name}: {old.strip()} -> {new.strip()}")
        require_valid(data)
        return data
    return _run(args, step, note=UNVERIFIED)


def cmd_hide(args) -> int:
    """Hide (or --show) tracks in the arrange window."""
    from .services.arrange.track_flags import set_hidden

    def step(data, count, data_file):
        for name in args.track:
            data = set_hidden(data, object_by_name(data, name, count), not args.show, track_count=count)
            print(f"  {data_file.parent.name}: {name} {'shown' if args.show else 'hidden'}")
        return data
    return _run(args, step, note=UNVERIFIED)


def cmd_duplicate_track(args) -> int:
    """A double of a track under it, with its plug-ins, sends and levels; bumps NumberOfTracks."""
    from .services.arrange.duplicate_track import duplicate_track

    def step(data, count, data_file):
        data, report = duplicate_track(data, object_by_name(data, args.duplicate, count), name=args.name, track_count=count)
        tracks = bump_track_count(data_file)
        groups = "".join(f", group {name!r}" for name in report["groups"])
        print(f"  {data_file.parent.name}: {report['name']!r} doubles {args.duplicate!r}, under it: object {report['object_id']}, bound "
              f"{report['label']} (owner {report['owner']}), sequence {report['sequence']}, {report['plugins']} plug-in(s), "
              f"{report['sends']} send(s){groups}; NumberOfTracks -> {tracks}")
        if report["automation"]:
            print(f"    not on the double: the automation of {args.duplicate!r} ({', '.join(report['automation'])})")
        return data
    return _run(args, step, note=UNVERIFIED)


def cmd_add_track(args) -> int:
    """Add an audio or instrument track after a named track, or a double of one; bumps NumberOfTracks."""
    from .services.arrange.addtrack import add_track

    beside = [flag for flag, given in (("--after", args.after is not None), ("--input", args.input is not None), ("--stereo", args.stereo),
                                       ("--instrument", args.instrument)) if given]
    if args.duplicate is not None and beside:
        print(f"  {', '.join(beside)}: a double goes under its original, with its input, width and kind; not with --duplicate")
        return 2
    if args.duplicate is not None:
        return cmd_duplicate_track(args)
    missing = [flag for flag, given in (("--name", args.name), ("--after", args.after)) if given is None]
    if missing:
        print(f"  the following arguments are required: {', '.join(missing)} (or --duplicate TRACK)")
        return 2

    def step(data, count, data_file):
        data, report = add_track(
            data, name=args.name, after=object_by_name(data, args.after, count),
            kind="instrument" if args.instrument else "audio",
            input_number=1 if args.input is None else args.input, stereo=args.stereo, track_count=count)
        tracks = bump_track_count(data_file)
        print(f"  {data_file.parent.name}: {args.name!r} after {args.after!r}: object {report['object_id']}, bound "
              f"{report['label']} (owner {report['owner']}), sequence {report['sequence']}, "
              f"input {report['input']}; NumberOfTracks -> {tracks}")
        return data
    return _run(args, step)


def cmd_stack_create(args) -> int:
    """Make a folder or summing stack from existing top-level tracks; bumps NumberOfTracks."""
    from .services.arrange.stack_create import create_stack
    from .services.arrange.stack_summing import create_summing_stack

    def step(data, count, data_file):
        members = [object_by_name(data, name, count) for name in args.track]
        make = create_summing_stack if args.summing else create_stack
        data, report = make(data, name=args.name, members=members, track_count=count, colour=args.colour)
        tracks = bump_track_count(data_file, report.get("tracks_added", 1))
        fed = f", fed from {report['bus']}, output {report['output']}" if args.summing else ""
        print(f"  {data_file.parent.name}: {report.get('name', args.name)!r}: {report['label']} (owner "
              f"{report['owner']}){fed}, object {report['object_id']}, sequence {report['sequence']}, "
              f"{len(report['members'])} member(s); NumberOfTracks -> {tracks}")
        if args.summing and report["reused"]:
            print(reused_aux(report, f"; --name {args.name!r} is not applied"))
        if args.summing and report["left"]:
            print(left_outputs(report["left"]))
        return data
    return _run(args, step)


def left_outputs(left: dict[str, str | None]) -> str:
    """The line naming each member whose own output a summing stack replaced."""
    return ("    their own outputs are replaced, as by Logic's own stack: "
            + ", ".join(f"{name} (was {out or 'no output'})" for name, out in left.items()))


def reused_aux(report: dict, tail: str = "") -> str:
    """The line saying a summing stack took its bus's own aux as the main track."""
    return (f"    its members are all {report['bus']} has, so {report['bus']}'s own {report['label']} is the main "
            f"track, as Logic makes it: no new aux, no output changed, the track's name kept{tail}")


def _run(args, step, note: str = "") -> int:
    code = run_step(args, step)
    if code == 0:
        closing(args, wrote=note)
    return code


def register(sub) -> None:
    ro = sub.add_parser("reorder", help="move a track before/after another (writes a copy)")
    ro.add_argument("project", help=PROJECT_HELP)
    out_or_plan(ro)
    ro.add_argument("--move", action="append", required=True, metavar="TRACK:before|after:OTHER",
                    help="a track, before or after, and the track it goes beside (repeatable)")
    ro.set_defaults(func=cmd_reorder)
    co = sub.add_parser("colour", help="set track colours by palette index (writes a copy)")
    co.add_argument("project", help=PROJECT_HELP)
    out_or_plan(co)
    co.add_argument("--track", action="append", required=True, metavar="NAME=INDEX",
                    help="a track and its palette index (repeatable)")
    co.set_defaults(func=cmd_colour)
    rn = sub.add_parser("rename", help="rename tracks (writes a copy)")
    rn.add_argument("project", help=PROJECT_HELP)
    out_or_plan(rn)
    rn.add_argument("--track", action="append", required=True, metavar="OLD=NEW",
                    help="a track's name and its new name (repeatable)")
    rn.set_defaults(func=cmd_rename)
    hd = sub.add_parser("hide", help="hide tracks in the arrange window (writes a copy)")
    hd.add_argument("project", help=PROJECT_HELP)
    out_or_plan(hd)
    hd.add_argument("--track", action="append", required=True, metavar="NAME", help="a track to hide (repeatable)")
    hd.add_argument("--show", action="store_true", help="unhide instead")
    hd.set_defaults(func=cmd_hide)
    at = sub.add_parser("add-track", help="add a track after another, or a double of one (writes a copy)")
    at.add_argument("project", help=PROJECT_HELP)
    out_or_plan(at)
    at.add_argument("--name", help="the new track's name; with --duplicate, instead of the name Logic would give it")
    at.add_argument("--after", metavar="TRACK", help="an existing track")
    at.add_argument("--duplicate", metavar="TRACK", help="double this track, directly under it: its plug-ins, sends, levels, routing, "
                    "stack and group, without its regions and automation")
    at.add_argument("--input", type=int, metavar="N", help="Input N (default 1)")
    at.add_argument("--stereo", action="store_true",
                    help="audio: record from the pair Input N-(N+1); instrument: a stereo channel")
    at.add_argument("--instrument", action="store_true", help="a software instrument track")
    at.set_defaults(func=cmd_add_track)
    sc = sub.add_parser("stack-create", help="make a folder or summing stack from tracks (writes a copy)")
    sc.add_argument("project", help=PROJECT_HELP)
    out_or_plan(sc)
    sc.add_argument("--name", required=True, help="the stack's name")
    sc.add_argument("--track", action="append", required=True, metavar="NAME",
                    help="a track to put inside (repeatable): all at the top level, or all direct "
                         "members of one stack")
    sc.add_argument("--colour", type=int, metavar="INDEX",
                    help="the header's colour (default: 20 on a folder stack, as Logic's own, the first member's on a summing one)")
    sc.add_argument("--summing", action="store_true",
                    help="a summing stack: an aux fed from a free bus, every member's output sent to it")
    sc.set_defaults(func=cmd_stack_create)
