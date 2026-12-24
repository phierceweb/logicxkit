"""What names an audio or instrument strip by its number, when a new strip put in below it moves the number up.
`channel_alloc` renumbers the strips; two other records keep a number: the source of a plug-in slot's side chain
(`sidechain.py`, `+145`) and the instrument whose output feeds an aux (`instout.py`, `+22`)."""

from __future__ import annotations

import struct

from .instout import INST_AT, _is_binding
from .sidechain import _BY_LABEL, SideChain, side_chain, with_side_chain
from .slots import is_plugin_slot, property_key_base, slot_index_base
from ..stream.stream import HEADER, project_records, reassemble


def strips_moved_up(data: bytes, kind: str, first: int) -> bytes:
    """``data``, whose ``kind`` strips (`Audio`, `Inst`) from number ``first`` on had one number less, with each side chain
    and aux feed that names one of them by the old number naming it by the new."""
    base, index_base = property_key_base(data), slot_index_base(data)
    out, changed = [], False
    for r in project_records(data):
        raw = r.raw
        if kind == "Inst" and _is_binding(r):
            index = struct.unpack_from("<H", raw, HEADER + INST_AT)[0]
            if index + 1 >= first:
                raw = raw[:HEADER + INST_AT] + struct.pack("<H", index + 1) + raw[HEADER + INST_AT + 2:]
        elif is_plugin_slot(r, base, index_base) and (sc := side_chain(raw[HEADER:])) and sc.kind == _BY_LABEL[kind] and sc.index + 1 >= first:
            raw = with_side_chain(raw, SideChain(sc.kind, sc.index + 1))
        changed |= raw is not r.raw
        out.append(raw)
    return reassemble(data, out) if changed else data
