"""A take folder unpacked, after Logic 13.0.1's Unpack to Independent Tracks: a track for each lane that did not play, a
double of the folder's own but for its name, colour, group and automation (`duplicate_track`), off or hidden where the
folder's is (Logic's own Unpack leaves it on and shown), and the lanes' regions on them (`take_spread.py`). A new track keeps the kind byte of the folder's (`ivnE +154`), where Logic's own has 0; Logic
13.0.1's save of the copy leaves it (`takes-unpack-take-ours-resave-13-0-1`)."""

from __future__ import annotations

from dataclasses import dataclass

from ..services.arrange.duplicate_track import duplicate_track
from ..services.arrange.stacks import read_tracks
from ..services.arrange.track_flags import set_hidden, set_power
from ..services.regions.take_folders import TakeFolder, read_take_folders
from ..services.regions.take_spread import require_unpackable, spread
from ..services.stream.integrity_regions import RegionKey


@dataclass(frozen=True)
class Unpacked:
    """What one unpack made: the lane that stayed, the object of each other lane's track, and what those tracks lack."""
    folder: TakeFolder
    tracks: dict[int, int]
    automation: list[str]
    removed: RegionKey                   # the folder's own entry, for the write gate
    on: bool                             # the folder's track, and so each new one
    hidden: bool


def unpack(data: bytes, folder: TakeFolder, *, mute: bool = True, track_count: int | None = None) -> tuple[bytes, Unpacked]:
    """``data`` with ``folder``'s lanes on tracks of their own under its track, in lane order; ``mute`` mutes the regions of
    the lanes that did not play."""
    require_unpackable(data, folder, track_count)
    home = next(t for t in read_tracks(data, track_count) if t["object_id"] == folder.object_id)
    made, automation = {}, []
    for lane in reversed([each for each in folder.lanes if not each.plays]):      # each goes in right under the folder's track
        data, report = duplicate_track(data, folder.object_id, as_new=True, track_count=track_count)
        track_count = None if track_count is None else track_count + 1
        made[lane.number], automation = report["object_id"], report["automation"]
        if not home["on"]:
            data = set_power(data, report["object_id"], False, track_count)
        if home["hidden"]:
            data = set_hidden(data, report["object_id"], True, track_count)
    now = next(f for f in read_take_folders(data, track_count) if f.slot == folder.slot)
    data, removed = spread(data, now, made | {folder.playing.number: folder.object_id}, mute=mute, track_count=track_count)
    return data, Unpacked(folder, dict(sorted(made.items())), automation, removed, home["on"], home["hidden"])
