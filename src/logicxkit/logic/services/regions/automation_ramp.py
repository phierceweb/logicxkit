"""The points `automation --set` writes between two points of a lane, as Logic does: it plays a slope through them and
holds a value where there are none.

Measured on the ramps of the saves on hand, and byte for byte on the two Logic 13.0.1 drew between points on whole ticks
(`automation-c23-volume-ramp-13-0-1-logic`, `automation-c25-parameter-ramp-13-0-1-logic`):

- They are evenly spaced from the first point, the gap cut to 1/65536 of a tick, so the last gap is the shorter one. There are
  32 to a position on Volume and ± Volume and one on Pan and a plug-in parameter (a position is 1/128 of the lane's
  range); none is closer than 15 ticks on those two. A Volume ramp that ends near silence is
  denser in some saves, which is not copied.
- A value is on the straight line at the whole tick its point sits in, cut toward the first point's to one unit of the u32.
- Each carries bit 0x40 at head `+15`. Points of equal value have none between, nor has a switch
  (`automation-c26-switch-13-0-1-logic`) or a Mute lane."""

from __future__ import annotations

from .automation import FRACTION_UNIT, RAMP, VALUE_UNIT
from .automation_write import FADER_UNIT, param_word, require_tick
from ..arrange.groups import FADER_IDS

CLOSEST = 15 * FRACTION_UNIT             # ticks, in the sub-tick unit of head +2
POSITION = 1 << 24                       # a position in a point's u32
VOLUME_DENSITY, DENSITY = 32, 1          # points to a position


def between(first: tuple[int, int], last: tuple[int, int], density: int) -> list[tuple[int, int, int]]:
    """(tick, word, fraction) of each point Logic writes between two (tick, word) points."""
    (start, a), (end, b) = first, last
    ticks, change = end - start, abs(b - a)
    if not change or ticks < 2:
        return []
    span = ticks * FRACTION_UNIT
    gap = min(span // 2, max(CLOSEST, span * POSITION // (change * density)))
    out = []
    for at in range(gap, span, gap):
        moved = change * (at // FRACTION_UNIT) // ticks
        out.append((start + at // FRACTION_UNIT, a + (moved if b > a else -moved), at % FRACTION_UNIT))
    return out


def with_ramps(points: list[tuple[int, int]], density: int) -> list[tuple[int, int, int, int]]:
    """(tick, word) points with Logic's between each two -> (tick, word, fraction, flags), in time order."""
    for tick, _word in points:
        require_tick(tick)
    points = sorted(points, key=lambda p: p[0])
    out = [(tick, word, 0, 0) for tick, word in points[:1]]
    for first, last in zip(points, points[1:], strict=False):
        out += [(*p, RAMP) for p in between(first, last, density)]
        out.append((*last, 0, 0))
    return out


def fader_ramp(points: list[tuple[int, int]], fader: int) -> list[tuple[int, float, int, int]]:
    """A Volume, ± Volume or Pan lane's (tick, value) points as `set_lane` takes them, Logic's between."""
    density = VOLUME_DENSITY if fader == FADER_IDS["Volume"] else DENSITY
    return [(t, w / FADER_UNIT, f, m) for t, w, f, m in with_ramps([(t, v * FADER_UNIT) for t, v in points], density)]


def param_ramp(points: list[tuple[int, float]]) -> list[tuple[int, float, int, int]]:
    """A plug-in parameter lane's (tick, value 0..1) points as `set_param_lane` takes them, Logic's between."""
    return [(t, w / VALUE_UNIT, f, m) for t, w, f, m in with_ramps([(t, param_word(v)) for t, v in points], DENSITY)]
