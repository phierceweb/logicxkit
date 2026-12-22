"""IK's TR5 Stealth Limiter read through a translation map: the current snapshot's module
(`au/services/tr5`), each item from its left channel's attribute, a right that differs reported."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ....au.services.aupreset import parse_au_state
from ....au.services.embed import find_au_plists
from ....au.services.tr5 import decode_tr5_module

if TYPE_CHECKING:
    from .translate import Map


def _number(text: str | None) -> float | None:
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


def tr5_stored(payload: bytes, m: Map) -> tuple[dict[str, float | None], list[str], bool]:
    """The map's items as stored, the reader's notes, and whether the current snapshot is bypassed."""
    state = next((parse_au_state(pl) for _off, pl in find_au_plists(payload) if "manufacturer" in pl), None)
    blob = state.blobs.get("jucePluginState") if state is not None else None
    module = decode_tr5_module(blob) if blob else None
    if module is None:
        raise ValueError(f"{m.plugin}: the state holds no T-RackS module")
    params, stored, notes = module["params"], {}, []
    for name, item in m.items.items():
        left = stored[name] = _number(params.get(item.field))
        right = _number(params.get(item.field[:-1] + "R")) if item.field.endswith("L") else None
        if left is not None and right is not None and abs(left - right) > 1e-6:
            notes.append(f"{m.plugin}'s {item.param} differs left and right ({left:g} and {right:g} dB); the left carried")
    if module["bypass"]:
        notes.append(f"{m.plugin}'s current snapshot is bypassed")
    return stored, notes, module["bypass"]
