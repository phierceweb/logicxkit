"""The audio interface in a save, set aside by one rule, so a save made on an interface can be held against one made without.

What Logic writes on an interface of N inputs and M outputs (the public Logic 12.3.1 saves made on one, `tempo-bit-cleared-resave-logic`
the one whose start was made without): a channel object for every `Input n` and `Output n` past 2 and every pair past `1-2`, unused and
alike but for the number; every channel after them moved up; the count record's words; the environment objects' channel index; a bus's
number in a send and in a route, which counts from the device's inputs. The objects do not name the device;
`device_words` do.

An object is taken out only when it is named so, the start does not hold it, it is unused, it is the same as the others of its kind but
for its number, and no plug-in, send, track or other record touches it. Anything else stays in and shows as a difference."""

import re
import struct
from collections import Counter
from dataclasses import dataclass

from logicxkit.logic.services.arrange.environment import ENV_TAG, name_end, object_id_of
from logicxkit.logic.services.mixer.binding import INPUT_FORMAT_AT, INPUT_WORD_AT, NO_ROUTE, OUTPUT_WORD_AT, TRAILER, channel_label
from logicxkit.logic.services.mixer.channel_alloc import is_channel_record
from logicxkit.logic.services.mixer.mixer import COUNT_HEAD, COUNT_TOTAL_AT, LABEL_AT, device_inputs, is_channel_count, is_mixer_record
from logicxkit.logic.services.mixer.sends import SEND_KEYS, SEND_TAG
from logicxkit.logic.services.stream.recbuild import rec, with_owner
from logicxkit.logic.services.stream.stream import HEADER, OWNER_OFF, ProjRecord, project_records

NAME = re.compile(r"(Input|Output) (\d+)(?:-(\d+))?$")
NUMBER_AT, IN_USE = 6, slice(24, 26)
# The count record's words, by what they follow: the objects in the project (mono inputs, then pairs; mono
# outputs have none), and the device Logic ran on when it saved (inputs, inputs, pairs, pairs; built-in audio 2, 2, 1, 1).
COUNT_WORDS = {("Input", False): (30, 36), ("Output", True): (46, 52)}
DEVICE_WORDS, BUILT_IN = (94, 100, 110, 116), (2, 2, 1, 1)
SEND_WORD_AT, SEND_SIZE = 20, 76


@dataclass(frozen=True)
class Aside:
    records: list[ProjRecord]            # the save's, without the objects, renumbered
    names: list[str]                     # what was taken out
    kept: list[str]                      # named like one and new, but left in: why
    device: tuple                        # DEVICE_WORDS on the start and on the save

    def said(self) -> str:
        text = f"{len(self.names)} of the interface's channel objects set aside" + (f" ({spans(self.names)})" if self.names else "")
        was, now = self.device
        return text + (f"; the device's own counts {was} -> {now}" if was != now else "") + (f"; LEFT IN: {self.kept}" if self.kept else "")


def beside(save: bytes, start: bytes) -> list[ProjRecord]:
    """The save's records as they would stand beside ``start``'s; fails when an object of the interface's could not be set aside,
    or the ones that were are short of what an interface adds."""
    aside = set_aside(save, start)
    if aside.kept or not whole(aside.names):
        raise AssertionError(aside.said())
    return aside.records


def spans(names: list[str]) -> str:
    """`Input 3 to 20 (18), Input 3-4 to 19-20 (9)`: every run whole, a gap shown."""
    out: list[list[str]] = []
    for n in names:
        m, last = NAME.match(n), NAME.match(out[-1][-1]) if out else None
        step = 2 if m[3] else 1
        if last and last[1] == m[1] and bool(last[3]) == bool(m[3]) and int(m[2]) == int(last[2]) + step:
            out[-1].append(n)
        else:
            out.append([n])
    return ", ".join(f"{r[0]} to {r[-1].split()[1]} ({len(r)})" if len(r) > 1 else r[0] for r in out)


def mixer_names(records: list[ProjRecord]) -> list[tuple[int, str]]:
    """(owner, name) of every channel, in order."""
    return [(r.owner, channel_label(r.raw[HEADER:])) for r in records if is_mixer_record(r)]


def whole(names: list[str]) -> bool:
    """Whether the objects taken out are all an interface adds and nothing short: none, or every single from 3 to N and every pair
    from 3-4 to N-1-N, for inputs and for outputs."""
    for kind in {_kind(n)[0] for n in names}:
        singles = [int(NAME.match(n)[2]) for n in names if _kind(n)[:2] == (kind, False)]
        pairs = [int(NAME.match(n)[2]) for n in names if _kind(n)[:2] == (kind, True)]
        last = max(singles, default=2)
        if sorted(singles) != list(range(3, last + 1)) or sorted(pairs) != list(range(3, last, 2)):
            return False
    return True


def named(records: list[ProjRecord]) -> dict[int, str]:
    """owner -> name of every channel object an interface adds: past 2, or a pair past 1-2."""
    return {r.owner: label for r in records if is_mixer_record(r) and (m := NAME.match(label := channel_label(r.raw[HEADER:]))) and int(m[2]) > 2}


def _plain(r: ProjRecord) -> bytes:
    """An object's payload with its number and its own id cleared."""
    p = bytearray(r.raw[HEADER:])
    p[NUMBER_AT:NUMBER_AT + 2] = bytes(2)
    p[LABEL_AT:LABEL_AT + 16] = bytes(16)
    p[len(p) - TRAILER[7][0]:len(p) - TRAILER[7][0] + 16] = bytes(16)
    if channel_label(r.raw[HEADER:]).startswith("Input"):
        p[INPUT_WORD_AT:INPUT_WORD_AT + 2] = bytes(2)
    return bytes(p)


def _own(r: ProjRecord) -> bytes:
    own = TRAILER[7][0]
    return r.raw[len(r.raw) - own:len(r.raw) - own + 16]


def interface_objects(records: list[ProjRecord], start: list[ProjRecord]) -> tuple[dict[int, str], list[str]]:
    """({owner: name} to set aside, [name: why] of those named so that are left in)."""
    held = set(named(start).values())
    new = {o: n for o, n in named(records).items() if n not in held}
    by_owner = {r.owner: r for r in records if is_mixer_record(r) and r.owner in new}
    alike: dict[tuple, Counter] = {}
    for o, n in new.items():
        alike.setdefault(_kind(n), Counter())[_plain(by_owner[o])] += 1
    bound = {_index(r) - 1 for r in records if r.tag == ENV_TAG and object_id_of(r) is not None}
    carries = Counter(r.owner for r in records if is_channel_record(r))
    rest = b"".join(r.raw for r in records if r.owner not in new or not is_mixer_record(r))
    take, left = {}, []
    for o, n in new.items():
        r = by_owner[o]
        why = ("in use" if any(r.raw[HEADER:][IN_USE]) else "holds a plug-in or a send" if carries[o] > 1 else "a track is bound to it" if o in bound
               else "not like the others of its kind" if _plain(r) != alike[_kind(n)].most_common(1)[0][0]
               else "another record names it" if _own(r) in rest else "")
        if why:
            left.append(f"{n}: {why}")
        else:
            take[o] = n
    return take, left


def _kind(name: str) -> tuple[str, bool, bool]:
    """(Input or Output, a pair, the right side): a mono output is panned hard to its side."""
    m = NAME.match(name)
    return m[1], bool(m[3]), m[1] == "Output" and not m[3] and int(m[2]) % 2 == 0


def _index(r: ProjRecord) -> int:
    return struct.unpack_from("<H", r.raw, HEADER + name_end(r.raw[HEADER:]))[0]


def set_aside(save: bytes, start: bytes) -> Aside:
    records = project_records(save)
    before = project_records(start)
    take, left = interface_objects(records, before)
    device = device_words(before), device_words(records)
    was, now = device_inputs(start) or 0, device_inputs(save) or 0
    gone = sorted(take)

    def owner(o: int) -> int:
        return o - sum(g < o for g in gone)
    out = []
    for r in records:
        raw = r.raw
        if is_channel_record(r):
            if r.owner in take:
                continue
            raw = with_owner(_routed(r, was, now), owner(r.owner))
        elif is_channel_count(r):
            raw = _counted(r, take, device[0])
        elif r.tag == ENV_TAG and object_id_of(r) is not None and (at := _index(r)):
            buf = bytearray(raw)
            struct.pack_into("<H", buf, HEADER + name_end(raw[HEADER:]), owner(at - 1) + 1)
            raw = bytes(buf)
        out.append(ProjRecord(r.tag, r.ver, struct.unpack_from("<H", raw, OWNER_OFF)[0], r.key, raw))
    return Aside(out, list(take.values()), left, device)


def _routed(r: ProjRecord, was: int, now: int) -> bytes:
    """A bus's number in a send or a route, counted from the start's inputs in place of the save's."""
    buf = bytearray(r.raw)

    def down(at: int, base_now: int, base_was: int) -> None:
        w = struct.unpack_from("<H", buf, HEADER + at)[0]
        if w != NO_ROUTE and w >= base_now:
            struct.pack_into("<H", buf, HEADER + at, w - base_now + base_was)
    if r.tag == SEND_TAG:
        if r.key in SEND_KEYS and len(r.raw) - HEADER == SEND_SIZE:
            down(SEND_WORD_AT, now, was)
    elif is_mixer_record(r):
        down(OUTPUT_WORD_AT, now // 2, was // 2)
        if channel_label(r.raw[HEADER:]).startswith("Aux"):
            stereo = r.raw[HEADER + INPUT_FORMAT_AT] == 1
            down(INPUT_WORD_AT, now // 2 if stereo else now, was // 2 if stereo else was)
    return bytes(buf)


def device_words(records: list[ProjRecord]) -> tuple[int, ...]:
    """The inputs and pairs of the device Logic ran on when it saved; built-in audio is (2, 2, 1, 1)."""
    r = next((r for r in records if is_channel_count(r)), None)
    return tuple(struct.unpack_from("<H", r.raw, HEADER + at)[0] for at in DEVICE_WORDS) if r else ()


def _counted(r: ProjRecord, take: dict[int, str], device: tuple[int, ...]) -> bytes:
    p = bytearray(r.raw[HEADER:])

    def less(at: int, n: int) -> None:
        struct.pack_into("<H", p, at, struct.unpack_from("<H", p, at)[0] - n)
    less(COUNT_TOTAL_AT, len(take))
    for kind, ats in COUNT_WORDS.items():
        for at in ats:
            less(at, sum(_kind(n)[:2] == kind for n in take.values()))
    for at, n in zip(DEVICE_WORDS, device, strict=False):
        struct.pack_into("<H", p, at, n)
    each = [p[i:i + 4] for i in range(COUNT_HEAD, len(p), 4)]
    return rec(r.tag, r.raw, bytes(p[:COUNT_HEAD]) + b"".join(w for i, w in enumerate(each) if i not in take))
