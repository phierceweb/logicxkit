"""Additions that grow a chain, generated over both kinds of project `key_range.growth` tells apart.
With no strip or patch at the reference's key: `add_plugin` appends and inserts over every combination of chain lengths
on two channels of the blank public projects (Logic 12 and 13.0), chains of thirteen to fifteen grown by one, chain
plans of fifteen and sixteen, each project shown sixteen slots beside fifteen effects (with and without a slot on its
other channel) and grown by an append and a chain plan, the two-audio projects also by transplanting the fifteen
effects, shown sixteen and not, an `Inst` channel grown to fifteen effects beside fifteen on an audio channel and that
audio channel to sixteen, an audio chain grown beside Logic's own instrument with an effect, on each project carrying
MIDI effects and on one laid out off Logic's count, appends on those and on one showing more slots than its chains
need, one a writer left with the reference under its slots, and a synthetic chain whose next slot would reach a record
kept with the reference; `transplant` of one channel's chain onto the other and chain plans through `insert_slots`, as
`chains` writes them. With a strip or a patch there: Logic's own such saves grown on every channel, two of them also
by a chain plan one slot longer than the mixer shows, and shown sixteen slots and grown by an append, a chain plan and
a transplant, and two synthetic projects, one with its
reference two keys over the chain (grown on each channel, and by a chain plan ending on its highest key) and one
carrying MIDI effects. Each case keeps what the writer left or its refusal, whatever its message, the facts read from
the input, and the last slot key the edit leaves on its channel, read from the input's chain and the edit."""

import itertools
import struct
from dataclasses import dataclass
from functools import partial

import _goldens
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.insert import insert_slots
from logicxkit.logic.services.mixer.shown import show_slots
from logicxkit.logic.services.mixer.slot_identity import KIND_AT, MIDI_KIND
from logicxkit.logic.services.mixer.slots import SLOT_INDEX_AT, is_plugin_slot, property_key_base, slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, transplant
from logicxkit.logic.services.stream.stream import HEADER, NO_KEY, project_records, reassemble
from logicxkit.logic.services.stream.validate import file_format
from logicxkit.logicx import project_data

MORE_MIDI = ("instrument-fx-two-midi-logic-13-0-1", "instrument-fx-two-midi-one-audio-logic-13-0-1", "instrument-fx-three-midi-logic-13-0-1")
LOGICS_INSTRUMENT = ("instrument-fx-chromaglow-logic-13-0-1", "instrument-es2-over-chromaglow-logic-13-0-1")   # an instrument + 1
REFERENCE_SAVES = ("strip-reference-library-logic", "strip-reference-library-13-0-logic", "patch-built-loaded-logic",
                   "sessionplayer-track-logic", "midi-import-resave-logic", "instrument-drum-machine-designer-logic-13-0-1")


@dataclass(frozen=True)
class Keys:
    first: int
    highest: int | None              # the project's highest slot key, an instrument's counted
    midi_extra: int                  # MIDI effects past the first on the channel with the most


def _midi(r, first: int, reference: int) -> bool:
    return (r.tag == b"UCuA" and first <= r.key < reference and len(r.raw) - HEADER > KIND_AT + 2
            and struct.unpack_from("<H", r.raw, HEADER + KIND_AT)[0] == MIDI_KIND)


def keys(data: bytes) -> Keys:
    first, reference = slot_index_base(data), property_key_base(data)
    labels = {o: c.label for o, c in channels(data).items()}
    top, midi = None, {}
    for r in project_records(data):
        if r.owner in labels and is_plugin_slot(r, reference, first):
            top = r.key if top is None else max(top, r.key)
        if _midi(r, first, reference):
            midi[r.owner] = midi.get(r.owner, 0) + 1
    return Keys(first, top, max(0, max(midi.values(), default=0) - 1))


def slots_by_label(data: bytes) -> dict[str, list[int]]:
    first, reference = slot_index_base(data), property_key_base(data)
    labels = {o: c.label for o, c in channels(data).items()}
    out: dict[str, list[int]] = {}
    for r in project_records(data):
        if r.owner in labels and is_plugin_slot(r, reference, first):
            out.setdefault(labels[r.owner], []).append(r.key)
    return {k: sorted(v) for k, v in out.items()}


def others(data: bytes) -> dict[str, list[int]]:
    """Each channel's keyed records that are not slots, by label."""
    first, reference = slot_index_base(data), property_key_base(data)
    labels = {o: c.label for o, c in channels(data).items()}
    out: dict[str, list[int]] = {}
    for r in project_records(data):
        if r.owner in labels and r.tag == b"UCuA" and r.key != NO_KEY and not is_plugin_slot(r, reference, first):
            out.setdefault(labels[r.owner], []).append(r.key)
    return {k: sorted(v) for k, v in out.items()}


def at_reference(data: bytes) -> bool:
    """A record sits at the reference's key: a saved strip or a loaded patch."""
    reference = property_key_base(data)
    return any(r.tag == b"UCuA" and r.key == reference for r in project_records(data))


def midi_under_reference(data: bytes) -> bool:
    first, reference = slot_index_base(data), property_key_base(data)
    return any(_midi(r, first, reference) and r.key == reference - 1 for r in project_records(data))


def end_after(data: bytes, label: str, edit: str, *, at: int | None = None, start: int | None = None,
              n: int = 0) -> int:
    """The last slot key the edit leaves on ``label``, from the input's chain there and the edit alone."""
    first, inst = slot_index_base(data), label.startswith("Inst ")
    chain = slots_by_label(data).get(label, [])
    last = chain[-1] if chain else None
    if edit == "append":
        return max(last + 1, first + inst) if last is not None else first + inst
    if edit == "insert":
        key = first + at - 1
        return last + 1 if key in chain else max(key, last if last is not None else key)
    if edit == "chains":
        return max(start + n - 1, last if last is not None else start)
    return start + n - 1                                        # a transplant replaces the chain


def _synthetic(strip_ref: int | None, *, midi_keys: tuple[int, ...] = (), inst: bool = False, held: bool = False,
               n: int = 4) -> bytes:
    from _records import proj, rec
    from logic.test_transplant_ids import mono_chan, native, ref
    from test_add_plugin_growth import archive

    def midi(key: int, index: int) -> bytes:
        p = bytearray(300)
        struct.pack_into("<H", p, KIND_AT, MIDI_KIND)
        p[SLOT_INDEX_AT] = index
        return rec(b"UCuA", 3, key, bytes(p), 5)
    top = strip_ref if strip_ref is not None else 4 + min(max(n + 1 - inst, 2), 15) + 1
    channel_3 = [mono_chan(3, "Inst 3" if inst else "Audio 3"), *(native(3, 4 + i, i) for i in range(n)),
                 *(midi(k, i) for i, k in enumerate(midi_keys))]
    if held:
        channel_3.append(rec(b"UCuA", 3, top - 2, bytes(200), 5))
    if strip_ref is not None:
        channel_3.append(ref(3, top))
    channel_5 = [mono_chan(5, "Audio 5"), native(5, 4, 50)] + ([ref(5, top)] if strip_ref is not None else [])
    return show_slots(proj(*channel_3, archive(3, top + 2, 1), archive(3, top + 3, 2),
                           *channel_5, archive(5, top + 2, 1), archive(5, top + 3, 2)), min(max(n + 1 - inst, 2), 15))


def _held(data: bytes, label: str) -> bytes:
    """``data`` with a 200-byte record two keys under its reference on ``label``, after the channel's last record."""
    from _records import rec
    owner, at = owner_by_label(data, label), property_key_base(data) - 2
    raws = [r.raw for r in project_records(data)]
    last = max(i for i, r in enumerate(project_records(data)) if r.owner == owner and r.tag == b"UCuA")
    return reassemble(data, raws[:last + 1] + [rec(b"UCuA", owner, at, bytes(200), 5)] + raws[last + 1:])


@dataclass(frozen=True)
class Growth:
    name: str
    writer: str                      # add-plugin, transplant or chains
    before: object                   # test_documented_rules.Layout
    after: object                    # None when refused
    kb: Keys
    fmt: int
    channel: str                     # the channel the edit goes onto
    end: int                         # the last slot key the edit leaves there
    last_b: dict                     # each channel's last slot key in the input
    others_b: dict                   # each channel's keyed records other than slots, in the input
    reference: bool                  # a strip or patch at the input's reference key
    midi_held: bool                  # a MIDI effect at the key under the input's reference
    refusal: str | None = None
    others_a: dict | None = None     # each channel's keyed records other than slots, in the output


def growth_cases() -> list[Growth]:
    from logic.test_documented_rules import DONORS, FIFTEEN, GENERATED, MIDI, OFF_RULE, SHOWING_MORE, layout

    source = project_data(_goldens.path(DONORS))
    donors = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    out = []

    def case(name: str, writer: str, before: bytes, write, channel: str, end: int) -> None:
        seen = {"channel": channel, "end": end, "last_b": {k: v[-1] for k, v in slots_by_label(before).items()},
                "others_b": others(before), "reference": at_reference(before),
                "midi_held": midi_under_reference(before)}
        try:
            after = write()
        except ValueError as e:
            out.append(Growth(name, writer, layout(before), None, keys(before), file_format(before), refusal=str(e),
                              **seen))
            return
        after = after[0] if isinstance(after, tuple) else after
        out.append(Growth(name, writer, layout(before), layout(after), keys(before), file_format(before),
                          others_a=others(after), **seen))

    def append(name: str, data: bytes, label: str) -> None:
        case(f"{name} {label} append", "add-plugin", data,
             partial(add_plugin, data, owner_by_label(data, label), donors[5]), label, end_after(data, label, "append"))

    def chain(data: bytes, label: str, n: int) -> bytes:
        for k in range(n):
            data, _ = add_plugin(data, owner_by_label(data, label), donors[k % len(donors)])
        return data

    def plan(name: str, data: bytes, label: str, n: int) -> None:
        start = slot_index_base(data) + label.startswith("Inst ")
        entries = {owner_by_label(data, label): [(donors[k % len(donors)], start + k, None, None, None, (), None,
                                                  False, None) for k in range(n)]}
        case(f"{name} chain of {n} onto {label}", "chains", data, partial(insert_slots, data, entries), label,
             end_after(data, label, "chains", start=start, n=n))

    def move(name: str, data: bytes, src: str, dst: str) -> None:
        count = len(slots_by_label(data).get(src, []))
        case(f"{name} {src} onto {dst}", "transplant", data,
             partial(transplant, data, data, src_owner=owner_by_label(data, src), dst_owner=owner_by_label(data, dst)),
             dst, end_after(data, dst, "transplant", start=slot_index_base(data) + dst.startswith("Inst "), n=count))

    for key, labels in GENERATED.items():
        blank = project_data(_goldens.path(key))
        for lengths in itertools.product(range(4), repeat=len(labels)):
            data = blank
            for label, n in zip(labels, lengths, strict=True):
                data = chain(data, label, n)
            name = f"{key} {lengths}"
            for label, n in zip(labels, lengths, strict=True):
                append(name, data, label)
                inst = label.startswith("Inst ")
                if n > inst:
                    case(f"{name} {label} insert", "add-plugin", data,
                         partial(add_plugin, data, owner_by_label(data, label), donors[5], at=1 + inst), label,
                         end_after(data, label, "insert", at=1 + inst))
                for n_plan in (1, 3, 5):
                    plan(name, data, label, n_plan)
            if not any(label.startswith("Inst ") for label in labels):
                for src, dst in ((labels[0], labels[1]), (labels[1], labels[0])):
                    longer = chain(blank, src, max(lengths) + 1)
                    for source, what in ((data, ""), (longer, "a longer ")):
                        count = len(slots_by_label(source).get(src, []))
                        if count:
                            case(f"{name} {what}{src} onto {dst}", "transplant", data,
                                 partial(transplant, source, data, src_owner=owner_by_label(source, src),
                                         dst_owner=owner_by_label(data, dst)),
                                 dst, end_after(data, dst, "transplant", start=slot_index_base(data), n=count))
        for label in labels:
            for n in (13, 14, 15):
                append(key, chain(blank, label, n), label)
            plan(key, blank, label, 15)
            plan(key, blank, label, 16)
        fifteen = chain(blank, labels[0], 15)
        if not labels[1].startswith("Inst "):
            move(f"{key} fifteen", fifteen, labels[0], labels[1])
        for name, data in ((f"{key} showing sixteen", show_slots(fifteen, 16)),
                           (f"{key} showing sixteen, a slot on {labels[1]}", show_slots(chain(fifteen, labels[1], 1), 16))):
            append(name, data, labels[1])
            plan(name, data, labels[1], 3)
            if not labels[1].startswith("Inst "):
                move(name, data, labels[0], labels[1])
    full = project_data(_goldens.path(FIFTEEN))
    append(f"{FIFTEEN} 14", chain(full, "Inst 1", 14), "Inst 1")
    append(f"{FIFTEEN} 15", full, "Audio 1")
    for key in (*LOGICS_INSTRUMENT, MIDI, *MORE_MIDI, OFF_RULE, SHOWING_MORE, *REFERENCE_SAVES):
        data = project_data(_goldens.path(key))
        for ch in channels(data).values():
            if ch.label.startswith(("Audio ", "Inst ")):
                append(key, data, ch.label)
        if "Audio 1" in {c.label for c in channels(data).values()}:
            for n in range(4):
                append(f"{key} {n}", data, "Audio 1")
                data = chain(data, "Audio 1", 1)
    for key in REFERENCE_SAVES[:2]:
        plan(key, project_data(_goldens.path(key)), "Audio 1", layout(project_data(_goldens.path(key))).shown + 1)
        sixteen = show_slots(project_data(_goldens.path(key)), 16)
        append(f"{key} showing sixteen", sixteen, "Audio 1")
        plan(f"{key} showing sixteen", sixteen, "Audio 1", 3)
        move(f"{key} showing sixteen", sixteen, "Audio 1", "Inst 1")
    tight = project_data(_goldens.path(LOGICS_INSTRUMENT[0]))
    start = slot_index_base(tight)
    tight = insert_slots(tight, {owner_by_label(tight, "Audio 1"): [(donors[k], start + k, None, None, None, (), None,
                                                                     False, None) for k in range(2)]}, grow=False)
    append(f"{LOGICS_INSTRUMENT[0]} a reference left under two effects", tight, "Audio 2")
    held = _synthetic(None, held=True, n=14)
    append("synthetic fourteen under a record kept with the reference", held, "Audio 3")
    two = chain(project_data(_goldens.path("tracks-two-audio-logic")), "Audio 1", 2)
    append("tracks-two-audio-logic two, a record two keys under the reference", _held(two, "Audio 1"), "Audio 1")
    for name, data in (("synthetic strip two keys over the chain", _synthetic(9)),
                       ("synthetic strip with two MIDI effects", _synthetic(9, midi_keys=(7, 8), inst=True, n=1))):
        for label in ("Audio 3", "Inst 3", "Audio 5"):
            if label in {c.label for c in channels(data).values()}:
                append(name, data, label)
    plan("synthetic strip two keys over the chain", _synthetic(9), "Audio 5", 4)    # ends on the highest key
    return out
