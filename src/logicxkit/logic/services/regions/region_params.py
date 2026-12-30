"""An audio region's Gain, Delay, Transpose, Fine Tune and Reverse, and a region's colour — the
Region inspector's rows beyond the fades — in its song-container entry (`regions.py`) and its
records, measured on Logic's own edits of one blank-born project (2026-09-15, the `regions-b*`
goldens); `region_params_write.py` writes them and the crossfade:

    +48   bits 0-4  gain: tenths of a dB, signed        +52   i8    gain: whole dB
    +48   bit 5     Reverse                             +53   i8    Transpose, semitones
    +50   i8        Fine Tune, cents                    +60   i32   Delay, ticks

On a MIDI region (`regions-c07-clip-length-off-13-0-1-logic` to `regions-c10-gate-50-13-0-1-logic`): `+52` i8 Velocity Offset, `+49` Dynamics and `+54` Gate Time, each 6 at 100% and 2 at
50%, their other values unmeasured; `+13` bit 2, Clip Length on, is not read here.

Both parts carry the gain's sign (−1.7 dB is −1 and −7: `regions-b17-gain-minus-17-logic`, whose name counts tenths). Transpose on an unflexed region made Logic
switch the track to Flex Pitch (two marker blocks after the entry, the channel's flex bytes, +48
bit 7); the writer sets the entry's field alone. A region's colour is a palette index — the
`gRuA` record's payload `+3` for audio, the `qeSM`'s ninth byte past the padded name for MIDI —
and a region born on a track carries the track's.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

GAIN_AT, FINE_AT, GAIN_WHOLE_AT, TRANSPOSE_AT, DELAY_AT = 48, 50, 52, 53, 60
REVERSE_BIT, GAIN_MASK = 0x20, 0x1F
REGION_COLOUR_AT = 3
DYNAMICS_AT, VELOCITY_AT, GATE_AT = 49, 52, 54
PERCENTS = {2: 50, 6: 100}
GAIN_RANGE, TRANSPOSE_RANGE, FINE_RANGE, DELAY_RANGE = 30, 24, 50, 999_999
MS_PER_MINUTE = 60_000


@dataclass(frozen=True)
class RegionParams:
    gain_tenths: int = 0     # tenths of a dB
    delay: int = 0           # ticks
    transpose: int = 0       # semitones
    fine_tune: int = 0       # cents
    reverse: bool = False

    @property
    def gain(self) -> float:
        """dB."""
        return self.gain_tenths / 10

    def as_dict(self) -> dict:
        return {"gain": self.gain, **{k: v for k, v in vars(self).items() if k != "gain_tenths"}}

    def __str__(self) -> str:
        parts = [f"gain {self.gain:+.1f} dB" if self.gain_tenths else "", f"delay {self.delay:+d}" if self.delay else "",
                 f"transpose {self.transpose:+d}" if self.transpose else "", f"fine {self.fine_tune:+d}" if self.fine_tune else "",
                 "reverse" if self.reverse else ""]
        return ", ".join(p for p in parts if p)


def _i8(b: int) -> int:
    return b - 256 if b > 127 else b


def _sext5(b: int) -> int:
    return b - 32 if b > 15 else b


def read_params(entry: bytes) -> RegionParams:
    return RegionParams(10 * _i8(entry[GAIN_WHOLE_AT]) + _sext5(entry[GAIN_AT] & GAIN_MASK),
                        struct.unpack_from("<i", entry, DELAY_AT)[0], _i8(entry[TRANSPOSE_AT]), _i8(entry[FINE_AT]),
                        bool(entry[GAIN_AT] & REVERSE_BIT))


@dataclass(frozen=True)
class MidiParams:
    velocity: int = 0            # the offset added to every note's
    dynamics: int | None = 100   # percent; None: a value not measured
    gate: int | None = 100       # percent; None: a value not measured

    def __str__(self) -> str:
        parts = [f"velocity {self.velocity:+d}"] if self.velocity else []
        for name, percent in (("dynamics", self.dynamics), ("gate", self.gate)):
            if percent != 100:
                parts.append(f"{name} ?" if percent is None else f"{name} {percent}%")
        return ", ".join(parts)


def read_midi_params(entry: bytes) -> MidiParams:
    return MidiParams(_i8(entry[VELOCITY_AT]), PERCENTS.get(entry[DYNAMICS_AT]), PERCENTS.get(entry[GATE_AT]))


RANGES = (("gain", "gain", GAIN_RANGE), ("transpose", "transpose", TRANSPOSE_RANGE),
          ("fine tune", "fine_tune", FINE_RANGE), ("delay", "delay", DELAY_RANGE))


def check_params(p: RegionParams, had: RegionParams | None = None) -> None:
    """Each field outside Logic's range, except one ``had`` already holds: a single-field edit writes
    the rest back as read."""
    for name, attr, limit in RANGES:
        value = getattr(p, attr)
        if not -limit <= value <= limit and (had is None or value != getattr(had, attr)):
            raise ValueError(f"a {name} of {value}: -{limit} to {limit}")


def with_params(entry: bytes, p: RegionParams) -> bytes:
    """``entry`` carrying ``p``; the flex bit, a gain that does not change and every other byte are kept."""
    had = read_params(entry)
    check_params(p, had)
    e = bytearray(entry)
    if p.gain_tenths != had.gain_tenths:
        whole = int(p.gain_tenths / 10)
        e[GAIN_AT] = (e[GAIN_AT] & ~GAIN_MASK) | ((p.gain_tenths - 10 * whole) & GAIN_MASK)
        e[GAIN_WHOLE_AT] = whole & 0xFF
    e[GAIN_AT] = (e[GAIN_AT] & ~REVERSE_BIT) | (REVERSE_BIT if p.reverse else 0)
    e[TRANSPOSE_AT], e[FINE_AT] = p.transpose & 0xFF, p.fine_tune & 0xFF
    struct.pack_into("<i", e, DELAY_AT, p.delay)
    return bytes(e)
