"""The Signature track — time signatures and key signatures, as Logic's own meter and key edits
write them.

The first sequence triple of the record stream. Its `qSvE` events (`events.py`):

    type 0x30  time signature      head +12  numerator      head +11  denominator, log2
                                   data +8   i16 bar index, bar 1 = 0    data +12  u32 bar 1's tick
    type 0x32  key signature       head +12  7 + sharps, plus 0x10 for a minor key (C major 7,
                                             G major 8, A minor 0x17, E minor 0x18; from
                                             Logic's own edits)

Bit 7 of head +15 marks the event Logic last edited. The first time signature sits on the
earliest bar line before bar 1 — tick 0 for 4/4 and 5/4, tick 960 for 3/4. The song record
also carries the key's root in semitones above C at `gnoS +179` and +879 (0 -> 7 on a C -> G edit),
and the meter Logic shows at `+890` (numerator) and `+891` (the denominator's log2): 4 and 2 on a
4/4 song, 3 and 2 on Logic's own 3/4 (`signature-meter-3-4-logic`), 3 and 3 on its 3/8
(`signature-meter-3-8-logic`), 6 and 3 after Logic 13.0's re-save of a 6/8 written at bar 1
(`signature-6-8-ours-resave-13-0-logic`). On a song that changes meter later the two can hold a
later meter: the one at the playhead.
"""

from __future__ import annotations

from dataclasses import dataclass

from .events import BAR_ONE, PPQ, Event, events
from ..stream.registry import GNOS_TAG
from ..stream.stream import HEADER, project_records
from ..stream.sequence import sequences

TIME_TYPE, KEY_TYPE = 0x30, 0x32
SHOWN_NUMERATOR_AT, SHOWN_DENOM_LOG2_AT = 890, 891      # in the song record: the meter Logic shows
DENOM_LOG2_AT, NUMERATOR_AT = 11, 12
BAR_INDEX_AT, TICK_AT = 8, 12
KEY_AT = 12


@dataclass(frozen=True)
class TimeSignature:
    tick: int
    numerator: int
    denominator: int

    @property
    def bar_ticks(self) -> int:
        return PPQ * 4 * self.numerator // self.denominator


MAJOR_KEYS = ("Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#")
MINOR_KEYS = ("Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#")
KEY_OF_C = 7
MINOR = 0x10


@dataclass(frozen=True)
class KeySignature:
    tick: int
    number: int

    @property
    def name(self) -> str:
        """``G major`` or ``E minor``: the accidentals from the low nibble, the mode from bit 0x10."""
        idx, minor = self.number & 0x0F, bool(self.number & MINOR)
        if not 0 <= idx < len(MAJOR_KEYS):
            return f"key {self.number}"
        return f"{MINOR_KEYS[idx]} minor" if minor else f"{MAJOR_KEYS[idx]} major"

    @property
    def root(self) -> str:
        return self.name.split(" ")[0]


def key_number(name: str) -> int:
    """The signature track's number for a key name: ``G``, ``Bb``, ``F#``, ``A minor``."""
    words = name.strip().split()
    if not words:
        raise ValueError("no key name")
    mode = words[1].lower() if len(words) > 1 else "major"
    if mode not in ("major", "minor"):
        raise ValueError(f"{name!r}: the mode must be major or minor")
    n = words[0][0].upper() + words[0][1:].replace("B", "b") if len(words[0]) > 1 else words[0].upper()
    table = MINOR_KEYS if mode == "minor" else MAJOR_KEYS
    if n not in table:
        raise ValueError(f"{name!r} is not a {mode} key Logic names; one of {', '.join(table)}")
    return table.index(n) | (MINOR if mode == "minor" else 0)


def signature_sequence(records) -> int | None:
    for t in sequences(records)[:6]:
        if any(e.type in (TIME_TYPE, KEY_TYPE) for e in events(records[t.end].raw[HEADER:])):
            return t.end
    return None


def _time(e: Event) -> TimeSignature:
    return TimeSignature(e.tick, e.head[NUMERATOR_AT], 1 << e.head[DENOM_LOG2_AT])


def read_signatures(data: bytes) -> tuple[list[TimeSignature], list[KeySignature]]:
    """(time signatures, key signatures) in tick order; a 4/4 at tick 0 when the track is missing."""
    records = project_records(data)
    i = signature_sequence(records)
    if i is None:
        return [TimeSignature(0, 4, 4)], []
    evs = events(records[i].raw[HEADER:])
    times = sorted((_time(e) for e in evs if e.type == TIME_TYPE), key=lambda s: s.tick)
    keys = sorted((KeySignature(e.tick, e.head[KEY_AT]) for e in evs if e.type == KEY_TYPE), key=lambda k: k.tick)
    return times or [TimeSignature(0, 4, 4)], keys


def shown_meter(data: bytes) -> tuple[int, int] | None:
    """(numerator, the denominator's log2) as the song record holds them, or None without one."""
    song = next((r.raw[HEADER:] for r in project_records(data) if r.tag == GNOS_TAG), b"")
    return (song[SHOWN_NUMERATOR_AT], song[SHOWN_DENOM_LOG2_AT]) if len(song) > SHOWN_DENOM_LOG2_AT else None


class Meter:
    """Bar arithmetic over a song's time signatures."""

    def __init__(self, times: list[TimeSignature]):
        self.times = times

    def bar(self, tick: int) -> float:
        """The display's bar number, fractional inside a bar; bar 1 is at tick 38400."""
        return self._forward(tick)

    def _forward(self, tick: int) -> float:
        # count whole bars from BAR_ONE in either direction, honouring each signature's span
        sigs = [s for s in self.times if s.tick <= BAR_ONE] or self.times[:1]
        current = sigs[-1]
        pos, bar = BAR_ONE, 1.0
        if tick >= BAR_ONE:
            later = [s for s in self.times if s.tick > BAR_ONE]
            for s in later:
                if tick < s.tick:
                    break
                bar += (s.tick - pos) / current.bar_ticks
                pos, current = s.tick, s
            return bar + (tick - pos) / current.bar_ticks
        return 1.0 - (BAR_ONE - tick) / current.bar_ticks

    def bars(self, ticks: int, at: int) -> float:
        """A length in bars of the signature in force at ``at``."""
        current = ([s for s in self.times if s.tick <= at] or self.times[:1])[-1]
        return ticks / current.bar_ticks

    def tick(self, bar: float) -> int:
        """Where display bar ``bar`` falls: the inverse of ``bar()``."""
        current = ([s for s in self.times if s.tick <= BAR_ONE] or self.times[:1])[-1]
        if bar < 1:
            return round(BAR_ONE - (1 - bar) * current.bar_ticks)
        pos, at = BAR_ONE, 1.0
        for s in (s for s in self.times if s.tick > BAR_ONE):
            span = (s.tick - pos) / current.bar_ticks
            if bar < at + span:
                break
            at, pos, current = at + span, s.tick, s
        return round(pos + (bar - at) * current.bar_ticks)

    def ticks(self, bars: float, at: int) -> int:
        """The inverse of ``bars()``."""
        current = ([s for s in self.times if s.tick <= at] or self.times[:1])[-1]
        return round(bars * current.bar_ticks)


def meter(data: bytes) -> Meter:
    return Meter(read_signatures(data)[0])
