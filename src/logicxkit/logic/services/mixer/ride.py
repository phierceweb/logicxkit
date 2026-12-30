"""A channel's volume ride: the points of the Volume lane on the track it is bound to, and turning the whole ride by a number of dB.

A Volume point's value is the u32 at head `+8`, a fader position of 0 to 127 in 8.24 fixed point, as a fader is stored; its top
byte is the one `automation` lists. A level is 40·log10(position / 90) dB, so every position times 10^(dB/40) moves the ride by
that many dB wherever it is, and an in-between point (head `+15` bit 0x40), on a straight line in position, stays on it. The
± Volume lane is a gain in dB on top. The Volume lane sets the fader while the
track's automation is on (`automation.automation_mode`), and Logic saves the fader there (`levels-lane-read-ours-resave-13-0-1`,
`levels-lane-touch-ours-resave-13-0-1`, `levels-lane-latch-ours-resave-13-0-1`); with it off the fader stays (`levels-lane-off-ours-resave-13-0-1`). A curve that is
switched off carries bit 0x10 at head `+15` of every point (`automation-d07-curve-off-13-0-1-logic`, the ± lane's)."""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from ..arrange.groups import FADER_IDS
from ..regions.automation import (
    CURVE_FLAGS_AT, CURVE_OFF, FOLDER_NAME, QESM_OBJECT_AT, RELATIVE, automation_mode, is_fader_point, named)
from ..song.events import LINE, events
from ..stream.recbuild import rec
from ..stream.sequence import sequences
from ..stream.stream import HEADER, project_records, reassemble
from ..stream.validate import require_valid
from .binding import bound_objects
from .levels import FIXED_ONE, TOP, position_db

WORD_AT = 8
TOP_WORD = int(TOP) * FIXED_ONE


@dataclass(frozen=True)
class Ride:
    points: int
    low: int              # 8.24 fader positions
    high: int
    automation_on: bool
    curve_on: bool
    mode: str | None      # Read, Touch, Latch or Write

    @property
    def plays(self) -> bool:
        """Whether the lane sets the fader. Under Write the ride is replaced as the song plays."""
        return self.automation_on and self.curve_on and self.mode != "Write"

    @property
    def range_db(self) -> tuple[float | None, float | None]:
        return position_db(self.low / FIXED_ONE), position_db(self.high / FIXED_ONE)


def _is_ride_point(e) -> bool:
    return is_fader_point(e) and e.head[12] == FADER_IDS["Volume"] and not e.type & RELATIVE


def _word(e) -> int:
    return struct.unpack_from("<I", e.head, WORD_AT)[0]


def _folders(records) -> dict[int, int]:
    """Track object -> the index of its automation folder's points record."""
    out: dict[int, int] = {}
    for t in sequences(records):
        qesm = records[t.start].raw[HEADER:]
        if named(qesm, FOLDER_NAME):
            out.setdefault(struct.unpack_from("<I", qesm, QESM_OBJECT_AT)[0], t.end)
    return out


def read_rides(data: bytes) -> dict[int, Ride]:
    """owner -> its ride, for every channel whose track has a Volume lane."""
    records = project_records(data)
    folders, out = _folders(records), {}
    for owner, obj in bound_objects(data).items():
        if obj not in folders:
            continue
        points = [e for e in events(records[folders[obj]].raw[HEADER:]) if _is_ride_point(e)]
        if points:
            words = [_word(e) for e in points]
            mode, on = automation_mode(records, obj)
            out[owner] = Ride(len(points), min(words), max(words), on, not all(e.head[CURVE_FLAGS_AT] & CURVE_OFF for e in points), mode)
    return out


def headroom(ride: Ride) -> float:
    """The most dB a ride can be raised by before its highest point passes the top of the fader, down to the hundredth."""
    return math.inf if not ride.high else math.floor(40 * math.log10(TOP_WORD / ride.high) * 100) / 100


def turn_ride(data: bytes, owner: int, db: float) -> bytes:
    """``data`` with every Volume point of the channel's track ``db`` higher or lower; a point at silence stays there. Times,
    marks, the other lanes and the stored fader are kept. Refuses a raise that takes a point past the top."""
    if not math.isfinite(db):
        raise ValueError("a ride is turned by a number of dB")
    ride = read_rides(data).get(owner)
    if ride is None:
        raise ValueError("the channel has no volume ride")
    factor = 10 ** (db / 40)
    if round(ride.high * factor) > TOP_WORD:
        raise ValueError(f"its highest point would pass the top of the fader; it can go up by at most {headroom(ride):g} dB")
    records = project_records(data)
    at = _folders(records)[bound_objects(data)[owner]]
    payload = bytearray(records[at].raw[HEADER:])
    offset = 0
    for e in events(bytes(payload)):
        if _is_ride_point(e) and (word := _word(e)):
            struct.pack_into("<I", payload, offset + WORD_AT, max(1, round(word * factor)))
        offset += LINE * (1 + len(e.lines))
    out = [r.raw for r in records]
    out[at] = rec(records[at].tag, records[at].raw, bytes(payload))
    result = reassemble(data, out)
    require_valid(result)
    return result
