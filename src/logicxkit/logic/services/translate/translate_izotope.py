"""iZotope's state read from a slot: the whole document, and through a translation map its
scalar parameters by ``Module/Parameter`` and which of the map's DSP modules is live (``izotope_module``), with the order the chain runs them in."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ....au.services.aupreset import parse_au_state
from ....au.services.embed import find_au_plists
from ....au.services.izotope import bypassed, chain, dsp_values, element, modules, parse_izotope

if TYPE_CHECKING:
    from .translate import Map


def izotope_doc(payload: bytes) -> dict | None:
    """The document of the iZotope state a slot payload holds; None when it holds another
    maker's plug-in."""
    pl = next((pl for _off, pl in find_au_plists(payload) if "manufacturer" in pl), None)
    if pl is None or parse_au_state(pl).manufacturer != "iZtp" or not isinstance(pl.get("data"), bytes):
        return None
    return parse_izotope(pl["data"])


def izotope_state(payload: bytes, m: Map) -> tuple[dict, list[str] | None]:
    """The state's scalar parameters keyed ``Module/Parameter``, and its chain by element name
    (None when it keeps none)."""
    doc = izotope_doc(payload)
    if doc is None:
        raise ValueError(f"{m.plugin}: the state holds no iZotope blob")
    order = chain(doc)
    return dsp_values(doc), None if order is None else [element(name, doc) for name in order]


def izotope_values(payload: bytes, m: Map) -> dict:
    """The iZotope state's scalar parameters, keyed ``Module/Parameter``."""
    return izotope_state(payload, m)[0]


def izotope_module(m: Map, values: dict, order: list[str] | None = None) -> tuple[str | None, str | None]:
    """The DSP element the map reads, the first of its ``modules`` that is live — not bypassed,
    and in ``order``, the chain, when the state keeps one — and a note when none is."""
    mods = m.raw.get("modules") or []
    live = [mod for mod in mods if not bypassed(values, mod) and (order is None or mod in order)]
    if live:
        return live[0], None
    if not mods:
        return None, None
    why = "is bypassed" if bypassed(values, mods[0]) or order is None else "is not in its chain: it is bypassed"
    return mods[0], f"{m.plugin}'s {mods[0]} {why}"


def in_chain_order(payload: bytes, maps: list[Map]) -> list[Map] | None:
    """``maps``, each read live, in the order the plug-in's chain runs their modules; None when the
    slot holds no iZotope state or the state keeps no chain."""
    doc = izotope_doc(payload)
    order = chain(doc) if doc is not None else None
    if order is None:
        return None
    elements, values = [element(name, doc) for name in order], dsp_values(doc)
    at = {id(m): elements.index(mod) for m in maps if (mod := izotope_module(m, values, elements)[0]) in elements}
    return sorted(maps, key=lambda m: at.get(id(m), len(elements)))


def left_behind(payload: bytes, read: set[str]) -> list[str]:
    """The chain's names of an iZotope slot's modules that are on and whose element is not in
    ``read``; empty for another maker's plug-in or a state that keeps no chain."""
    doc = izotope_doc(payload)
    if doc is None or chain(doc) is None:
        return []
    return [m["module"] for m in modules(doc) if m["on"] and element(m["module"], doc) not in read]
