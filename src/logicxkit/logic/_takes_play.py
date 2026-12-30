"""`logic takes --play TRACK=LANE`: a copy where another lane of a track's take folder plays (`take_play.py`)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ._edit import NEEDS_OUT, CommandError, closing, plan_alternatives, planning, run_step, written_alternatives
from .services.arrange.project_copy import find_project
from .services.arrange.stacks import read_tracks
from .services.arrange.trackname import one_object, rows_named
from .services.project.project import project_metadata
from .services.regions.take_folders import TakeFolder, read_take_folders
from .services.regions.take_play import lane_label, play_lane
from .services.song.signature import Meter, meter


@dataclass(frozen=True)
class Choice:
    """What one `--play` finds in one alternative: the folder and lane, or why there is neither."""
    track: str
    lane: int
    folder: TakeFolder | None = None
    missing: str = ""
    rank: int = 0                        # how near it came: no such track, no take folder on it, no such lane

    @property
    def plays_already(self) -> bool:
        return self.folder is not None and self.folder.playing == self.folder.lanes[self.lane - 1]


def _asked(specs: list[str]) -> list[tuple[str, int]]:
    out = []
    for spec in specs:
        track, _, lane = spec.rpartition("=")
        if not track.strip() or not re.fullmatch(r"[0-9]{1,9}", lane.strip()):
            raise CommandError(f"bad --play {spec!r}: use TRACK=LANE, the lane's number as `takes` lists it")
        out.append((track.strip(), int(lane)))
    return out


def _choice(on: list[TakeFolder], track: str, lane: int, m: Meter) -> Choice:
    """``on``: the take folders of the track ``track`` names."""
    if not on:
        return Choice(track, lane, missing=f"no take folder on {track!r}", rank=1)
    if len(on) > 1:
        raise ValueError(f"{track!r} holds {len(on)} take folders, at bars {', '.join(f'{m.bar(f.start):g}' for f in on)}, and a track "
                         "and a lane do not say which; choose the take in Logic")
    if not 1 <= lane <= len(on[0].lanes):
        return Choice(track, lane, missing=f"no lane {lane} in the take folder on {track!r}: it has "
                                           f"{', '.join(map(lane_label, on[0].lanes))}", rank=2)
    return Choice(track, lane, on[0])


def _choices(data: bytes, count: int | None, asked: list[tuple[str, int]], alternative: str) -> list[Choice]:
    """One `Choice` a `--play`, in order; a track named twice, or by a name two share, is refused."""
    rows, folders, m, out = read_tracks(data, count), read_take_folders(data, count), meter(data), []
    seen: dict[int, str] = {}
    try:
        for track, lane in asked:
            if not rows_named(rows, track):
                out.append(Choice(track, lane, missing=f"no track named {track!r}"))
                continue
            object_id = one_object(rows, track)
            if object_id in seen:
                raise ValueError(f"--play names one track twice, as {seen[object_id]!r} and {track!r}; one lane of a take folder plays")
            seen[object_id] = track
            out.append(_choice([f for f in folders if f.object_id == object_id], track, lane, m))
    except ValueError as e:
        raise CommandError(f"{alternative}: {e}") from None
    return out


def _found(project: Path, asked: list[tuple[str, int]]) -> dict[str, list[Choice]]:
    """The choices of each alternative a write edits; a `--play` that none of them can follow is refused."""
    found = {}
    for data_file in written_alternatives(project):
        name = data_file.parent.name
        found[name] = _choices(data_file.read_bytes(), project_metadata(project, name).get("tracks"), asked, name)
    for each in zip(*found.values(), strict=True):
        if all(c.folder is None for c in each):
            raise CommandError(max(each, key=lambda c: c.rank).missing)
    return found


def _line(choice: Choice) -> str:
    if choice.folder is None:
        return f"{choice.missing}; left as it is"
    lanes = choice.folder.lanes
    if choice.plays_already:
        return f"{choice.folder.track}: {lane_label(lanes[choice.lane - 1])} plays already; left as it is"
    stops = "".join(f"; {lane_label(lane)} is silent" for lane in lanes if lane.plays and lane.number != choice.lane)
    return f"{choice.folder.track}: {lane_label(lanes[choice.lane - 1])} plays{stops}"


def cmd_play(args) -> int:
    """Make the lanes named by ``--play`` the ones that play, on a copy; none is made when they all play already."""
    for given, flag in ((args.json, "--json"), (args.track, "--track")):
        if given:
            print(f"  {flag} goes with the listing" + (", --flatten and --unpack" if flag == "--track" else "") + ", not with --play")
            return 2
    if not (args.out or planning(args)):
        print(NEEDS_OUT)
        return 2
    project = find_project(Path(args.project))
    try:
        found = _found(project, _asked(args.play))
    except CommandError as e:
        print(f"  {e}")
        return 1
    if not planning(args) and all(c.folder is None or c.plays_already for choices in found.values() for c in choices):
        for data_file in plan_alternatives(project):
            for choice in found[data_file.parent.name]:
                print(f"  {data_file.parent.name}: {_line(choice)}")
        print("\nNothing to change: no copy was written.")
        return 0

    def step(data, _count, data_file):
        for choice in found[data_file.parent.name]:
            if choice.folder:
                try:
                    data = play_lane(data, choice.folder, choice.lane)
                except ValueError as e:
                    raise CommandError(f"{data_file.parent.name}: {e}") from None
            print(f"  {data_file.parent.name}: {_line(choice)}")
        return data

    code = run_step(args, step)
    if code == 0:
        closing(args)
    return code
