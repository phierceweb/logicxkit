"""A plug-in's state made its successor's, whole: Pro-C 2's id/value pairs become Pro-C 3's binary
state through a successor map (`translate/successor-<from>-<to>.json`).

The map's ``params`` give each source parameter id its target id and how the value crosses: as
stored, or through ``values``, an index table. ``defaults`` is the target's own default state,
which every parameter the source lacks keeps. The ``side_chain`` and ``mid`` groups cross only
while the source's Expert Mode (``expert.id``) is on: Pro-C 2 ignores them otherwise and Pro-C 3
has no such gate. The ``mid`` group also crosses only while the mid band is not on Auto
(``manual_mid.auto``), which has no analogue. ``expert.sets`` and ``manual_mid.sets`` are the
target values that make the side-chain filters EQ bands. ``expert.off`` is the one case where a
gated parameter still counts with Expert Mode off, reported because the target cannot follow it. A
parameter with no target says when it is reported (``report``). A lane crosses by the same table,
its 0..1 points re-read over ``range`` and ``to_range`` where the stored ranges differ. The map's
``evidence`` names each measurement."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from ....au.services.aupreset import parse_au_state
from ....au.services.austate_write import patch_ffbs, replace_data
from ....au.services.embed import find_au_plists
from ....au.services.ffp import parse_ffp
from ....utils.data import data_dirs
from ..regions.automation import Lane, Point
from .automation_remap import rewrite_lanes

Component = tuple[str, str, str]


@dataclass(frozen=True)
class Param:
    name: str
    to: int | None                                   # None: no analogue in the target
    values: tuple[int, ...] = ()                     # the target's index for each source index
    range: tuple[float, float] | None = None         # the stored ranges a lane's 0..1 spans, where they differ
    to_range: tuple[float, float] | None = None
    group: str | None = None                         # "side_chain" or "mid": crosses only under the gates
    lane: bool = True
    report: dict | None = None                       # {"at": the value reported, "note": the line}

    def stored(self, value: float) -> float:
        """The target's stored value for the source's."""
        if not self.values:
            return value
        index = math.floor(value + 0.5)
        if abs(value - index) > 1e-6 or not 0 <= index < len(self.values):
            raise ValueError(f"{self.name} {value:g}: not one of its {len(self.values)} values")
        return float(self.values[index])

    def point(self, value: float) -> float:
        """A lane point's 0..1 re-read over the target's stored range."""
        if self.range is None or self.to_range is None:
            return value
        (lo, hi), (to_lo, to_hi) = self.range, self.to_range
        at = lo + value * (hi - lo)
        new = self.stored(min(hi, max(lo, math.floor(at + 0.5)))) if self.values else at
        return min(1.0, max(0.0, (new - to_lo) / (to_hi - to_lo)))


@dataclass(frozen=True)
class Successor:
    plugin: str
    target: str
    source: Component
    dest: Component
    params: dict[int, Param]
    defaults: tuple[float, ...]
    raw: dict = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def from_dict(cls, d: dict) -> Successor:
        params = {int(i): Param(p["name"], p["to"], tuple(p.get("values", ())),
                                tuple(p["range"]) if "range" in p else None,
                                tuple(p["to_range"]) if "to_range" in p else None,
                                p.get("group"), p.get("lane", True), p.get("report"))
                  for i, p in d["params"].items()}
        return cls(d["plugin"], d["target"], tuple(d["from"]), tuple(d["to"]), params,
                   tuple(float(v) for v in d["defaults"]), d)

    def gates(self, pairs: dict[int, float]) -> tuple[bool, bool]:
        """(Expert Mode is on, the mid band is on Auto) as the source state has them."""
        return bool(pairs.get(self.raw["expert"]["id"])), bool(pairs.get(self.raw["manual_mid"]["auto"]))

    def held(self, p: Param, expert: bool, auto: bool) -> str | None:
        """Why a grouped parameter does not cross under these gates, or None when it does."""
        if p.group and not expert:
            return f"{self.plugin} ignores its side chain while Expert Mode is off"
        if p.group == "mid" and auto:
            return f"{self.plugin}'s mid band is on Auto"
        return None


def load_successors(dirs: list[Path] | None = None) -> list[Successor]:
    out: dict[str, Successor] = {}
    for d in data_dirs("translate") if dirs is None else dirs:
        for path in sorted(Path(d).glob("successor-*.json")):
            out.setdefault(path.stem, Successor.from_dict(json.loads(path.read_text())))
    return list(out.values())


def _state(payload: bytes):
    return next((parse_au_state(pl) for _off, pl in find_au_plists(payload) if "manufacturer" in pl), None)


def successor_for(old: bytes, new: bytes, successors: list[Successor]) -> Successor | None:
    """The map from the plug-in ``old`` holds to the one ``new`` holds, by AU component."""
    a, b = _state(old), _state(new)
    if a is None or b is None:
        return None
    pair = ((a.type, a.subtype, a.manufacturer), (b.type, b.subtype, b.manufacturer))
    return next((s for s in successors if (s.source, s.dest) == pair), None)


def source_pairs(old: bytes, s: Successor) -> dict[int, float]:
    state = _state(old)
    pairs = dict(state.param_pairs or []) if state else {}
    if not pairs:
        raise ValueError(f"{s.plugin}: the state holds no id/value pairs to read")
    return pairs


def convert(pairs: dict[int, float], s: Successor) -> tuple[list[float], list[str]]:
    """The target's whole state by id for the source's ``pairs``, and what was not carried."""
    missing = sorted(set(s.params) - set(pairs))
    if missing:
        raise ValueError(f"{s.plugin}: the state holds no parameter id {', '.join(map(str, missing))}")
    expert, auto = s.gates(pairs)
    mid = s.raw["manual_mid"]
    values = list(s.defaults)
    for sid, p in s.params.items():
        if p.to is not None and s.held(p, expert, auto) is None:
            values[p.to] = p.stored(pairs[sid])
    if expert:
        for tid, value in (s.raw["expert"]["sets"] | ({} if auto else mid["sets"])).items():
            values[int(tid)] = float(value)
    notes = [mid["note"]] if expert and auto and all(pairs[c] for c in mid["cuts"]) else []
    off = s.raw["expert"]["off"]
    if not expert and pairs[off["on"]] and pairs[off["above"][0]] > off["above"][1]:
        notes.append(off["note"])
    for sid, p in s.params.items():
        if p.report and (expert or not p.group) and pairs[sid] == p.report["at"]:
            notes.append(p.report["note"])
    return values, notes


def write_successor(payload: bytes, values: list[float]) -> bytes:
    """The donor payload with its binary state's every value replaced, the trailer and length kept."""
    plist = next((pl for _off, pl in find_au_plists(payload) if "manufacturer" in pl), None)
    blob = plist.get("FabFilterPluginState") if plist else None
    if not isinstance(blob, bytes):
        raise ValueError("the donor's state holds no FabFilterPluginState")
    count = len(parse_ffp(blob).values)
    if count != len(values):
        raise ValueError(f"the donor's state holds {count} values, the successor map gives {len(values)}")
    return replace_data(payload, "FabFilterPluginState", patch_ffbs(blob, dict(enumerate(values))))


@dataclass
class Succession:
    """One slot's carry through a successor map: the source state, the target's values by id and
    what was not carried."""
    map: Successor
    pairs: dict[int, float]
    values: list[float]
    notes: list[str]
    side_chain: int | None = None                    # the old slot's side-chain source, the writer's to carry

    def write(self, payload: bytes) -> bytes:
        return write_successor(payload, self.values)

    def summary(self) -> str:
        """How much of the source crossed, and why the rest did not."""
        s = self.map
        expert, auto = s.gates(self.pairs)
        crossed = sum(1 for p in s.params.values() if p.to is not None and s.held(p, expert, auto) is None)
        head = f"{s.plugin}'s settings carried by parameter: {crossed} of {len(s.params)}"
        if not expert:
            return f"{head}; its side chain is not in effect with Expert Mode off, so {s.target}'s stays at its defaults"
        if auto:
            return f"{head}, the side-chain cuts as EQ bands 1 and 3; its mid band is on Auto and is left out"
        return f"{head}, the side-chain filters as EQ bands 1 to 3"


def succession(old: bytes, new: bytes, successors: list[Successor]) -> Succession | None:
    """The carry from the slot payload ``old`` into the donor payload ``new``, or None when no
    successor map joins their plug-ins."""
    s = successor_for(old, new, successors)
    if s is None:
        return None
    pairs = source_pairs(old, s)
    values, notes = convert(pairs, s)
    return Succession(s, pairs, values, notes)


def carry_lane(lane: Lane, pairs: dict[int, float], s: Successor, notes: list[str]) -> Lane | None:
    """The lane on the target's parameter id with its points re-read, or None with a note; ``pairs``
    is the source state, whose gates decide whether a grouped parameter's lane crosses."""
    p = s.params.get(lane.param_index)
    if p is None or p.to is None or not p.lane:
        name = f" ({p.name})" if p else ""
        notes.append(f"lane {lane.parameter}{name}: no analogue in {s.target}; dropped")
        return None
    if (why := s.held(p, *s.gates(pairs))) is not None:
        notes.append(f"lane {lane.parameter} ({p.name}): {why}; dropped")
        return None
    points = tuple(Point(pt.tick, p.point(pt.value), pt.fraction) for pt in lane.points)
    return Lane(f"insert {lane.slot or 1} parameter {p.to}", None, p.to, points, lane.region, slot=lane.slot)


def carry_slot(data: bytes, track_object: int, slot: int, lanes: list[Lane], heir: Succession) -> tuple[bytes, list[str]]:
    """``lanes``, the old slot's parameter lanes taken before it was emptied, carried onto insert
    ``slot`` of the track object by parameter id: the old ones cleared, the carried ones written;
    the notes say what was carried and what was dropped."""
    notes: list[str] = []
    carried = []
    for lane in lanes:
        new = carry_lane(lane, heir.pairs, heir.map, notes)
        if new is not None:
            carried.append((lane, new))
    return rewrite_lanes(data, track_object, slot, lanes, carried, notes), notes
