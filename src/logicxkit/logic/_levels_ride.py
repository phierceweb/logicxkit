"""`logic levels --ride`: turn a channel's volume ride up or down as a whole."""

from __future__ import annotations

import math
from pathlib import Path

from ._edit import CommandError, owner_by_label, written_alternatives
from .services.arrange.project_copy import find_project
from .services.mixer.ride import Ride, read_rides, turn_ride


def _signed(db: float | None) -> str:
    return "-∞" if db is None else f"{round(db, 1) + 0.0:+.1f}"


def ride_range(ride: Ride) -> str:
    """`-5.9..+0.4 dB`; one level where every point holds it."""
    low, high = map(_signed, ride.range_db)
    return f"{low} dB" if low == high else f"{low}..{high} dB"


def ride_turns(specs: list[str]) -> list[tuple[str, float]]:
    """(channel, dB) for each ``--ride``."""
    out = []
    for spec in specs:
        label, _, db = spec.rpartition("=")
        try:
            out.append((label.strip(), float(db)))
        except ValueError as e:
            raise CommandError(f"{spec!r}: {e}") from None
        if not math.isfinite(out[-1][1]):
            raise CommandError(f"{spec!r}: a ride is turned by a number of dB")
    return out


def require_rides(project: Path, turns: list[tuple[str, float]]) -> None:
    """Refuse a channel with no ride in any alternative, and one named twice."""
    held: set[str] = set()
    for source in written_alternatives(find_project(project)) if turns else []:
        data = source.read_bytes()
        owners = [owner_by_label(data, label) for label, _db in turns]
        for i, (label, _db) in enumerate(turns):
            if owners[i] in owners[:i]:
                raise CommandError(f"--ride names {label} twice")
        rides = read_rides(data)
        held |= {label for (label, _db), owner in zip(turns, owners, strict=True) if owner in rides}
    for label, _db in turns:
        if label not in held:
            raise CommandError(f"{label} has no volume automation to turn; --fader '{label}=DB' sets its fader")


def turn_rides(data: bytes, turns: list[tuple[str, float]], alt: str) -> bytes:
    """Each ride turned, and said; an alternative where the channel has none is left as it is."""
    for label, db in turns:
        owner = owner_by_label(data, label)
        was = read_rides(data).get(owner)
        if was is None:
            print(f"  {alt}: {label}: no volume automation here")
            continue
        try:
            data = turn_ride(data, owner, db)
        except ValueError as e:
            raise CommandError(f"{label}: {e}") from None
        now = read_rides(data)[owner]
        idle = "" if was.automation_on and was.curve_on else (
            f"; {'the Volume curve' if was.automation_on else 'automation'} is off on this track, so the fader plays")
        print(f"  {alt}: {label}: ride {db:+g} dB, {was.points} point(s), {ride_range(was)} -> {ride_range(now)}{idle}")
    return data
