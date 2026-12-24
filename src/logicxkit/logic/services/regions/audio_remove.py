"""Audio files taken out of a project's records, as Logic 13.0.1's Clean Up takes one
(`files-a02-unplayed-13-0-1-logic` to `files-a03-clean-13-0-1-logic`, 2026-12-23):

    `lFuA`, `gRuA`   the file's record goes, and the region records on its slot with it
    `lFuA` link      the files are one chain in the order of their numbers, each naming the next one's slot and the last
                     ffffffff (`audio_write.file_chain`): the file before a removed one names the one after it
    `gnoS`           the slot's pair of kind 0x0b entries is zeroed in both runs and stays, as a removed file's does

The other files keep their slots and numbers, so both have gaps after.
"""

from __future__ import annotations

import struct
from collections.abc import Collection

from .audio_regions import FILE_TAG, REGION_TAG, audio_entry_pairs, magic_at
from .audio_write import LINK_AT, _registered, file_chain
from ..stream.recbuild import rec, slot_of
from ..stream.registry import GNOS_TAG, TIME_STRIDE, UUID_STRIDE
from ..stream.stream import HEADER, project_records, reassemble
from ..stream.validate import require_valid


def _unregistered(g: bytes, slots: set[int]) -> bytes:
    new = bytearray(g)
    for stride in (UUID_STRIDE, TIME_STRIDE):
        for at, slot in _registered(g, stride)[0]:
            if slot in slots:
                new[at + 8:at + stride] = bytes(stride - 8)
    return bytes(new)


def remove_files(data: bytes, slots: Collection[int]) -> bytes:
    """``data`` without the audio files on ``slots`` and their region records. A file an audio entry of any sequence
    names is refused."""
    slots = set(slots)
    records = project_records(data)
    held = slots & {slot for slot, _piece in audio_entry_pairs(records)}
    if held:
        raise ValueError(f"file slot(s) {sorted(held)} are named by a region; they are not left over")
    after = {slot_of(r.raw): file_chain(r.raw)[1] for r in records if r.tag == FILE_TAG}
    missing = slots - after.keys()
    if missing:
        raise ValueError(f"no audio file on slot(s) {sorted(missing)}")
    out = []
    for r in records:
        raw = r.raw
        if r.tag in (FILE_TAG, REGION_TAG) and slot_of(raw) in slots:
            continue
        if r.tag == FILE_TAG and after[slot_of(raw)] in slots:
            link = after[slot_of(raw)]
            while link in slots:
                link = after[link]
            new = bytearray(raw)
            struct.pack_into("<I", new, HEADER + magic_at(raw[HEADER:]) + LINK_AT, link)
            raw = bytes(new)
        elif r.tag == GNOS_TAG:
            raw = rec(GNOS_TAG, raw, _unregistered(raw[HEADER:], slots))
        out.append(raw)
    result = reassemble(data, out)
    require_valid(result)
    return result
