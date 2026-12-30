"""Where an audio channel's chain turns stereo. A channel fed mono (`+86` 0) reads stereo (`+123`, its chain's
output) once one of Logic's plug-ins takes one channel and gives two: a Mono → Stereo build, counting 2, 1, 2 at
`+84`, `+118` and `+119`, which the slot menu offers for EVOC 20 Filterbank and Rotor Cabinet in the chain's last
slot (`stockfx-dist-mono`, `monochain-rotor-last-13-0-logic`). Logic also keeps a stereo record of Fuzz-Wah or
Rotor Cabinet after a mono chain and reads that channel stereo (`addplugin-fuzzwah-mono-logic-13-0`,
`monochain-fuzzwah-to-rotor-ours-resave-13-0-logic`; Spectral Gate's is read the same, unmeasured), a chain its own
menu does not make: there it inserts Fuzz-Wah and Spectral Gate mono and the channel stays mono
(`monochain-fuzzwah-last-13-0-logic`, `monochain-fuzzwah-slot4-13-0-logic`, `monochain-spectralgate-last-13-0-logic`).
Logic's own effects ahead of the first such slot are mono on every such channel of its saves on hand. A third-party
record's counts are not read: Logic's saves hold some that say 2, 1, 2 in a chain that stays mono."""

from __future__ import annotations

from ..._binary import find_blocks
from ..stream.stream import HEADER, NO_KEY, ProjRecord, project_records
from .mixer import CHANNEL_FMT_AT, CHANNEL_TAG, LABEL_AT, STEREO_INPUT_AT, channel_formats
from .slot_width import MONO, STEREO, slot_format
from .slots import is_plugin_slot, property_key_base, slot_index_base

IN_AT, OUT_AT = 118, 119
KEPT_STEREO = {155, 168, 230}   # Fuzz-Wah, Spectral Gate, Rotor Cabinet


def is_native(raw: bytes) -> bool:
    return b"GAMETSPP" in raw and bool(find_blocks(raw[HEADER:]))


def kept_stereo(raw: bytes) -> bool:
    """A stereo record of one of the three Logic keeps after a mono chain."""
    blocks = find_blocks(raw[HEADER:])
    return b"GAMETSPP" in raw and bool(blocks) and blocks[0][1] in KEPT_STEREO and slot_format(raw) == STEREO


def widens(raw: bytes) -> bool:
    """One of Logic's plug-ins that takes one channel and gives two, or a stereo record Logic keeps as one."""
    payload = raw[HEADER:]
    return is_native(raw) and (kept_stereo(raw) or (len(payload) > OUT_AT
                                                    and (payload[IN_AT], payload[OUT_AT]) == (MONO, STEREO)))


def mono_effect(raw: bytes) -> bool:
    """One of Logic's effects whose record reads mono."""
    return is_native(raw) and slot_format(raw) == MONO


def fed_mono(records: list[ProjRecord]) -> set[int]:
    """The audio channels fed mono: the label at `+60` reads ` Audio N`, and `+86` is 0."""
    best: dict[int, bytes] = {}
    for r in records:
        if r.tag == CHANNEL_TAG and r.key == NO_KEY and len(r.raw) - HEADER > CHANNEL_FMT_AT \
                and len(r.raw) > len(best.get(r.owner, b"")):
            best[r.owner] = r.raw
    return {owner for owner, raw in best.items()
            if raw[HEADER + LABEL_AT:].startswith(b" Audio ") and not raw[HEADER + STEREO_INPUT_AT]}


def turn(slots: list[ProjRecord]) -> int | None:
    """The key of the first of a channel's slots that widens its chain, None when none does."""
    return min((r.key for r in slots if widens(r.raw)), default=None)


def chain(data: bytes, owner: int) -> list[ProjRecord]:
    first, base = slot_index_base(data), property_key_base(data)
    return [r for r in project_records(data) if r.owner == owner and is_plugin_slot(r, base, first)]


def width_at(data: bytes, owner: int, key: int) -> int | None:
    """The width one of Logic's effects takes at ``key`` of ``owner``'s chain: mono at or ahead of the turn of an
    audio channel fed mono, where the chain is known mono — no third-party plug-in ahead of the key, or one of
    Logic's mono effects between the last one ahead of it and the turn; the channel's anywhere else."""
    width = channel_formats(data).get(owner)
    if owner not in fed_mono(project_records(data)):
        return width
    slots = chain(data, owner)
    first = turn(slots)
    if first is None or key > first:
        return width
    ahead = [r for r in slots if r.key < first]
    if any(is_native(r.raw) and slot_format(r.raw) == STEREO for r in ahead):
        return width
    since = max((r.key for r in ahead if r.key < key and not is_native(r.raw)), default=None)
    known = since is None or any(mono_effect(r.raw) and r.key > since for r in ahead)
    return MONO if known else width
