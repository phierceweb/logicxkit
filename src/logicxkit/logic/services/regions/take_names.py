"""The names Logic gives a take folder's regions as they leave it: `<folder>: <the lane's last region's name>`. A comp's pieces take
its name. A take recorded in the folder has the folder's name, and is named `Take N`.

N is `counted` from the last take lane up in a flatten, and `numbered` by the take's own number, the byte at its region record's
`+4`, in an unpack, as Logic 13.0.1's own Unpack names them (`mix-01-unpack-five-13-0-1-logic`). No save of Logic's own Flatten of a
recorded take is on hand; `TAKE_NUMBER` is the one place that says which is read.
"""

from __future__ import annotations

from .take_folders import TakeFolder, _lane_rows
from .take_lift import Parts
from ..stream.stream import HEADER

COMP_LANE = 6                            # a lane row's `+0` low byte; 1 on a take
TAKE_NUMBER_AT, UNNUMBERED = 4, (0, 255)


def _takes(folder: TakeFolder, parts: Parts) -> list[int]:
    """The numbers of the lanes that are takes, not comps."""
    rows = _lane_rows(parts.records, parts.triple, folder.object_id)
    return [n for n, raw in enumerate(rows, 1) if raw[HEADER] != COMP_LANE]


def counted(folder: TakeFolder, parts: Parts) -> dict[int, int]:
    """Each take lane's place from the last one up."""
    return {n: k for k, n in enumerate(reversed(_takes(folder, parts)), 1)}


def numbered(folder: TakeFolder, parts: Parts) -> dict[int, int]:
    """Each take lane's own number; `counted` where one of the folder's has none or two share one."""
    own = {n: parts.records[folder.lanes[n - 1].regions[-1].record].raw[HEADER + TAKE_NUMBER_AT]
           for n in _takes(folder, parts) if folder.lanes[n - 1].regions}
    unclear = len(set(own.values())) < len(own) or any(number in UNNUMBERED for number in own.values())
    return counted(folder, parts) if unclear else own


TAKE_NUMBER = {"flatten": counted, "unpack": numbered}


def lane_names(folder: TakeFolder, parts: Parts, verb: str) -> dict[int, str]:
    """The name of each lane's regions after ``verb``, by lane; Logic's Flatten puts a space after a take's."""
    numbers, out = TAKE_NUMBER[verb](folder, parts), {}
    for lane in (each for each in folder.lanes if each.regions):
        last, take = lane.regions[-1].name, lane.number in counted(folder, parts)
        if take and last == folder.name:
            last = f"Take {numbers[lane.number]}"
        out[lane.number] = f"{folder.name}: {last}" + " " * (take and verb == "flatten")
    return out
