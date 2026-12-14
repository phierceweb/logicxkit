"""A parameter another one holds down. Pro-C 3's Lookahead knob (id 10) answers only up to its
Maximum Lookahead (id 95: Off, 1, 2, 5, 10, 20 ms by index, which is also the plug-in's latency).
The item's map entry says so as ``cap``: the holding parameter's ``id`` and ``param`` name, the
``values`` each of its indices allows in the item's stored unit, and ``raise``, the index a write
sets when the value written is above what the slot allows. A read gives the lower of the two."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .translate import Map


def caps(m: Map) -> dict[str, dict]:
    return {name: entry["cap"] for name, entry in m.raw.get("items", {}).items() if "cap" in entry}


def allowed(cap: dict, values: Sequence[float]) -> float | None:
    """What the holding parameter allows as the state has it; None when the state does not reach it."""
    if cap["id"] >= len(values):
        return None
    index = int(values[cap["id"]])
    return float(cap["values"][index]) if 0 <= index < len(cap["values"]) else None


def held(m: Map, stored: dict, values: Sequence[float]) -> dict:
    """``stored`` (item name -> stored value) with each capped item lowered to what its cap allows."""
    out = dict(stored)
    for name, cap in caps(m).items():
        top = allowed(cap, values)
        if out.get(name) is not None and top is not None:
            out[name] = min(out[name], top)
    return out


def raised(m: Map, stored: dict, values: Sequence[float]) -> list[tuple[str, dict, float]]:
    """(item name, its cap, what the slot allowed) for each value in ``stored`` written above its
    cap: the caller sets the cap's ``id`` to its ``raise`` index and says so."""
    out = []
    for name, cap in caps(m).items():
        top = allowed(cap, values)
        if name in stored and top is not None and stored[name] > top:
            out.append((name, cap, top))
    return out
