"""`logic takes --unpack`: a copy where each lane of a take folder is on a track of its own (`take_unpack.py`)."""

from __future__ import annotations

from pathlib import Path

from ._edit import CommandError, bump_track_count, closing, run_step
from ._takes_found import folders_named, require_folders
from .orchestrators.take_unpack import Unpacked, unpack
from .services.arrange.stacks import read_tracks
from .services.song.signature import Meter, meter


def _strips(data: bytes, count: int | None) -> dict[int, str]:
    """Each track's strip, as the mixer labels it, by the track's object."""
    return {t["object_id"]: t["label"] for t in read_tracks(data, count)}


def _state(done: Unpacked) -> str:
    said = " and ".join(word for word, is_so in (("switched off", not done.on), ("hidden", done.hidden)) if is_so)
    return f"; the new {'tracks are' if len(done.tracks) > 1 else 'track is'} {said}, as {done.folder.track!r} is" if said else ""


def _line(done: Unpacked, strips: dict[int, str], m: Meter, mute: bool) -> str:
    f = done.folder
    lanes = ", ".join(f"lane {number} on {strips[object_id]}" for number, object_id in done.tracks.items())
    return (f"{f.track}: {f.name!r} at bar {m.bar(f.start):g} unpacked: lane {f.playing.number} stays"
            + (f"; {lanes}{', muted' if mute else ''}{_state(done)}" if lanes else ""))


def cmd_unpack(args) -> int:
    """Unpack the take folders of a track, or of the song, on a copy; bumps NumberOfTracks."""
    if args.json:
        print("  --json goes with the listing, not with --unpack")
        return 2
    if args.plan or args.out:                                # refused before a copy is made
        require_folders(args, "unpack")
    gone: dict[Path, list] = {}

    def step(data, count, data_file):
        m, was, made, name = meter(data), _strips(data, count), [], data_file.parent.name
        for f in folders_named(data, count, args.track)[0]:
            try:
                data, done = unpack(data, f, mute=not args.all_sound, track_count=count)
            except ValueError as e:
                raise CommandError(f"{name}: {e}") from None
            made.append(done)
            count = None if count is None else count + len(done.tracks)
        gone[data_file], now = [done.removed for done in made], _strips(data, count)
        for done in made:                                    # after the last: a new strip can move an earlier one's number
            print(f"  {name}: {_line(done, now, m, not args.all_sound)}")
            if done.automation:
                print(f"    not on the new tracks: the automation of {done.folder.track!r} ({', '.join(done.automation)})")
        added = sum(len(done.tracks) for done in made)
        if added:
            print(f"  {name}: NumberOfTracks -> {bump_track_count(data_file, added)}")
        for object_id, label in was.items():
            if now[object_id] != label:
                print(f"  {name}: {label} is now {now[object_id]}")
        return data

    code = run_step(args, step, moved=lambda _data, _count, data_file: gone[data_file])
    if code == 0:
        closing(args)
    return code
