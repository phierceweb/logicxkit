"""What `docs/commands.md` states for a volume ride in `levels`, held word for word beside its rule, and the rule run over generated
automation: Volume points at any level and time, in-between ones, points with a continuation line, silence, a ± Volume and a Pan
lane beside them, every mode with the automation and the curve on and off. The rule reads the bytes for itself."""

import json
import math
import random
import re
import shutil
import struct
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _cli import data, wrapped, written

from logicxkit.logic.services.mixer.levels import read_levels
from logicxkit.logic.services.mixer.ride import headroom, read_rides, turn_ride
from logicxkit.logic.services.stream.recbuild import rec
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

SAVE, CHANNEL, OBJECT = "automation-d10-relative-13-0-1-logic", "Audio 2", 92       # Volume, ± Volume, Pan and a plug-in lane on one track
CASES, SEED, TOP = 400, 43, 127 << 24
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "While a track's automation is on, its Volume automation sets the fader, and Logic puts a fader written under it back: the listing marks "
    "such a channel `volume automation` with the lowest and highest level the automation holds, and a run that changes its fader names it.",
    "A track in Write mode is not marked.",
    "`levels --ride CHANNEL=DB` turns a channel's Volume automation up or down as a whole: every point moves by that many dB, a point at "
    "silence stays there, and the run says the lowest and highest level before and after.",
    "The ± Volume automation, the track's other automation and the stored fader are kept as they were.",
    "A raise that takes the highest point past the top of the fader is refused, saying the most that fits; so is a channel that has no Volume "
    "automation in any alternative, and one named twice.",
    "Automation inside a region is not turned.",
    "`--ride` goes with `--fader` and `--pan` in one run, not with `--to`.")
KINDS = ("up", "down", "0 dB", "refused", "at the top exactly", "silence", "all silence", "one point", "in between", "a continuation line",
         "a ± point", "a parameter numbered as Volume is", "a tiny level")


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)


def db(word: int) -> float:
    return 40 * math.log10(word / (90 << 24)) if word else -math.inf


def folder(raw: bytes) -> int:
    """The index of the record that holds the track's points: the `qSvE` after the `*Automation` sequence naming it."""
    records = project_records(raw)
    start = next(i for i, r in enumerate(records) if r.tag == b"qeSM" and r.raw[HEADER + 18:HEADER + 30] == b"*Automation\0"
                 and struct.unpack_from("<I", r.raw, HEADER + 234)[0] == OBJECT)
    return next(i for i in range(start, len(records)) if records[i].tag == b"qSvE")


def lines(raw: bytes) -> list[bytes]:
    payload = project_records(raw)[folder(raw)].raw[HEADER:]
    return [payload[at:at + 16] for at in range(0, len(payload), 16)]


def with_lines(raw: bytes, body: list[bytes]) -> bytes:
    records, at = project_records(raw), folder(raw)
    return reassemble(raw, [rec(r.tag, r.raw, b"".join(body)) if i == at else r.raw for i, r in enumerate(records)])


def with_mode(raw: bytes, byte: int) -> bytes:
    """The track's object with its automation byte set."""
    out = []
    for r in project_records(raw):
        buf = bytearray(r.raw)
        if r.tag == b"ivnE" and struct.unpack_from("<I", buf, HEADER + 16)[0] == OBJECT:
            buf[HEADER + 63] = byte
        out.append(bytes(buf))
    return reassemble(raw, out)


def is_volume(line: bytes) -> bool:
    return line[:2] == b"\x50\x00" and line[12] == 7 and not line[7] & 0x80


def word(line: bytes) -> int:
    return struct.unpack_from("<I", line, 8)[0]


def point(tick: int, value: int, *, kind: int = 0x50, fader: int = 7, flags: int = 0, extra: int = 0) -> bytes:
    return struct.pack("<HHIIBBBB", kind, extra, tick, value, fader, 0, 0, flags)


class Lanes:
    """Generated lanes on the save's track, each beside the rest of its folder."""

    def __init__(self):
        self.base, self.rng = data(SAVE), random.Random(SEED)
        self.kept = [ln for ln in lines(self.base) if not is_volume(ln)]
        end = next(i for i, ln in enumerate(self.kept) if ln[0] == 0xF1)
        self.kept, self.tail = self.kept[:end], self.kept[end:]

    def level(self) -> int:
        return self.rng.choice((0, 1, self.rng.randrange(1, 1 << 24), 90 << 24, self.rng.randrange(1 << 24, TOP), self.rng.randrange(60 << 24, 100 << 24), TOP))

    def one(self) -> tuple[bytes, list[bytes], set[str]]:
        rng, kinds, body = self.rng, set(), []
        quiet = rng.random() < 0.05
        for tick in sorted(rng.sample(range(38400, 200000), rng.choice((1, 1, 2, 5, 12)))):
            flags = rng.choice((0, 0, 1, 0x40, 0x81))
            body.append([point(tick, 0 if quiet else self.level(), flags=flags, extra=rng.choice((0, 0x8000)))])
            if rng.random() < 0.2:
                body[-1].append(bytes(7) + bytes((rng.choice((0xBB, 0x88)),)) + bytes(8))
                kinds.add("a continuation line")
            if flags == 0x40:
                kinds.add("in between")
            if rng.random() < 0.3:
                body.append([point(tick, 70 << 24, kind=0x8050)])
                kinds.add("a ± point")
            if rng.random() < 0.2:
                body.append([point(tick, 70 << 24, kind=0x51)])
                kinds.add("a parameter numbered as Volume is")
        made = [ln for group in body for ln in group]
        words = [word(ln) for ln in made if is_volume(ln)]
        kinds |= {k for k, on in (("silence", 0 in words), ("all silence", not any(words)), ("one point", len(words) == 1),
                                  ("a tiny level", any(0 < w < 1 << 24 for w in words))) if on}
        return with_lines(self.base, self.kept + made + self.tail), words, kinds


@_goldens.needs(SAVE)
class RideRuleTest(unittest.TestCase):
    def test_every_generated_lane_keeps_the_rule(self):
        lanes, met = Lanes(), Counter()
        owner = next(iter(read_rides(lanes.base)))
        for n in range(CASES):
            raw, words, kinds = lanes.one()
            high = max(words)
            room = math.inf if not high else 40 * math.log10(TOP / high)
            turn = lanes.rng.choice((0.0, -3.0, 2.5, round(lanes.rng.uniform(-60, 8), 2), room if high else 1.0))
            with self.subTest(n=n, turn=turn):
                if high and high * 10 ** (turn / 40) > TOP + 0.5:
                    kinds.add("refused")
                    with self.assertRaisesRegex(ValueError, "pass the top") as said:
                        turn_ride(raw, owner, turn)
                    most = float(re.search(r"at most (\S+) dB", str(said.exception)).group(1))
                    self.assertTrue(room - 0.0101 <= most <= room, (most, room))
                    turn_ride(raw, owner, most)
                else:
                    kinds.add("up" if turn > 0 else "down" if turn else "0 dB")
                    self.held(raw, turn_ride(raw, owner, turn), turn)
                    if high and turn == room and turn:
                        kinds.add("at the top exactly")
            met.update(kinds)
        self.assertEqual({k for k in KINDS if met[k] < 5}, set(), met)

    def held(self, raw: bytes, out: bytes, turn: float) -> None:
        before, after = lines(raw), lines(out)
        self.assertEqual(len(before), len(after))
        for was, now in zip(before, after, strict=True):
            if not is_volume(was):
                self.assertEqual(was, now)
                continue
            self.assertEqual((was[:8], was[12:]), (now[:8], now[12:]))
            a, b = word(was), word(now)
            self.assertEqual(bool(a), bool(b))
            if a and abs(b - a * 10 ** (turn / 40)) > 1:                  # a level of a few units has no nearer value
                self.assertAlmostEqual(db(b) - db(a), turn, delta=0.001)
        at = folder(raw)
        self.assertEqual([r.raw for i, r in enumerate(project_records(raw)) if i != at], [r.raw for i, r in enumerate(project_records(out)) if i != at])


@_goldens.needs(SAVE)
class PlaysTest(unittest.TestCase):
    """The mark and the line, over every mode with the automation and the curve on and off, and with no Volume lane."""

    def test_they_are_there_exactly_when_the_automation_sets_the_fader(self):
        base, seen = data(SAVE), Counter()
        owner = next(iter(read_rides(base)))
        for lane in ("on", "curve off", "none"):
            body = [ln for ln in lines(base) if lane != "none" or not is_volume(ln)]
            if lane == "curve off":
                body = [ln[:15] + bytes((ln[15] | 0x10,)) if is_volume(ln) else ln for ln in body]
            for mode in (1, 2, 3, 4):
                for off in (0, 0x80):
                    raw = with_mode(with_lines(base, body), mode | off)
                    ride = read_rides(raw).get(owner)
                    sets = lane == "on" and mode != 4 and not off
                    with self.subTest(lane=lane, mode=mode, off=off):
                        self.assertEqual(ride is not None, lane != "none")
                        self.assertEqual(bool(ride and ride.plays), sets)
                    seen[sets] += 1
        self.assertEqual(seen, {True: 3, False: 21})

    def test_a_regions_own_automation_is_no_ride(self):
        base, at = data(SAVE), folder(data(SAVE))
        out = [r.raw for r in project_records(base)]
        named = max(i for i in range(at) if out[i][:4] == b"qeSM")
        out[named] = out[named].replace(b"*Automation\0", b"*Automatioz\0")
        self.assertEqual(read_rides(reassemble(base, out)), {})

    def test_the_service_refuses_what_is_no_turn_and_no_ride(self):
        base = data(SAVE)
        owner = next(iter(read_rides(base)))
        for args, why in (((owner, math.nan), "a number of dB"), ((owner, math.inf), "a number of dB"), ((owner - 1, 1.0), "no volume ride")):
            with self.subTest(args), self.assertRaisesRegex(ValueError, why):
                turn_ride(base, *args)

    def test_the_most_that_fits_is_none_at_silence(self):
        base = data(SAVE)
        owner = next(iter(read_rides(base)))
        silent = with_lines(base, [ln[:8] + bytes(4) + ln[12:] if is_volume(ln) else ln for ln in lines(base)])
        self.assertEqual((headroom(read_rides(silent)[owner]), turn_ride(silent, owner, 40)), (math.inf, silent))


@_goldens.needs(SAVE, "levels-lane-off-ours-13-0-1", "levels-resave-logic")
class RideCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def says(self, key, *args: str) -> tuple[int, list[str]]:
        extra = ("--out", self.out / "run") if args and args != ("--json",) else ()
        code, text = wrapped("levels", _goldens.path(key) if isinstance(key, str) else key, *args, *extra)
        return code, [ln.strip() for ln in text.splitlines()]

    def test_the_listing_marks_it_and_so_does_json(self):
        code, said = self.says(SAVE)
        self.assertEqual((code, [ln.partition("volume automation")[1:] for ln in said if "volume automation" in ln]),
                         (0, [("volume automation", ", -7.0..+0.0 dB")]))
        rows = json.loads("\n".join(self.says(SAVE, "--json")[1]))
        owner = str(next(iter(read_rides(data(SAVE)))))
        self.assertEqual({o for o, row in rows.items() if row["volume_automation"]}, {owner})
        self.assertFalse(any("volume automation" in ln for ln in self.says("levels-lane-off-ours-13-0-1")[1]))

    def test_a_channel_at_0_db_with_a_ride_is_listed(self):
        level = written(self, "levels", SAVE, "--fader", f"{CHANNEL}=0", out=self.out / "zero")
        self.assertEqual(sum("volume automation" in ln for ln in self.says(level)[1]), 1)

    def test_a_ride_is_turned_with_a_fader_and_a_pan_beside_it(self):
        code, said = self.says(SAVE, "--ride", f" {CHANNEL} =-2", "--fader", "Audio 1=-6", "--pan", f"{CHANNEL}=5")
        self.assertEqual((code, said[2:5]), (0, ["000: 2 channel(s) changed", f"000: {CHANNEL}: ride -2 dB, 3 point(s), -7.0..+0.0 dB -> -9.0..-2.0 dB", ""]))
        made = data(next((self.out / "run").iterdir()))
        want, base = {}, data(SAVE)
        for owner, row in read_levels(made).items():
            was = read_levels(base)[owner]
            if (row["fader_fixed"], row["pan"]) != (was["fader_fixed"], was["pan"]):
                want[owner] = (row["fader_fixed"] == was["fader_fixed"], row["pan_display"])
        self.assertEqual(sorted(want.values()), [(False, 0), (True, 5)])                     # the ridden channel's own fader is kept

    def test_no_turn_at_all_is_taken(self):
        code, said = self.says(SAVE, "--ride", f"{CHANNEL}=0")
        self.assertEqual((code, said[2]), (0, f"000: {CHANNEL}: ride +0 dB, 3 point(s), -7.0..+0.0 dB -> -7.0..+0.0 dB"))

    def test_a_fader_and_a_ride_on_one_channel_name_the_ride_as_turned(self):
        code, said = self.says(SAVE, "--ride", f"{CHANNEL}=-2", "--fader", f"{CHANNEL}=-12")
        self.assertEqual((code, said[2], said[4].split(" plays")[0]),
                         (0, "000: 1 channel(s) changed", f"000: {CHANNEL}: its Volume automation (-9.0..-2.0 dB)"))

    def test_a_fader_changed_under_a_ride_is_named_by_fader_and_by_to(self):
        line = (f"{CHANNEL}: its Volume automation (-7.0..+0.0 dB) plays over this fader; --ride '{CHANNEL}=DB' turns the ride itself")
        code, said = self.says(SAVE, "--fader", f"{CHANNEL}=-12")
        self.assertEqual((code, said[2:4]), (0, ["000: 1 channel(s) changed", f"000: {line}"]))
        self.assertFalse([ln for ln in self.says(SAVE, "--pan", f"{CHANNEL}=3")[1] if "plays over" in ln])
        self.assertFalse([ln for ln in self.says("levels-lane-off-ours-13-0-1", "--fader", f"{CHANNEL}=-3")[1] if "plays over" in ln])
        lowered = written(self, "levels", SAVE, "--fader", f"{CHANNEL}=-12", out=self.out / "low")
        code, text = wrapped("levels", lowered, "--to", _goldens.path(SAVE), "--by", "label", "--out", self.out / "to")
        self.assertEqual((code, text.count(line)), (0, 1))

    def test_with_the_automation_off_it_says_the_fader_plays(self):
        _code, said = self.says("levels-lane-off-ours-13-0-1", "--ride", f"{CHANNEL}=-1")
        self.assertIn(f"000: {CHANNEL}: ride -1 dB, 3 point(s), -7.0..+0.0 dB -> -8.0..-1.0 dB; automation is off on this track, so the fader plays", said)

    def test_a_ride_is_turned_in_each_alternative_that_has_it(self):
        bundle = self.out / "two" / "Two.logicx"
        shutil.copytree(_goldens.path(SAVE), bundle)
        shutil.copytree(bundle / "Alternatives/000", bundle / "Alternatives/001")
        without = bundle / "Alternatives/001/ProjectData"
        raw = without.read_bytes()
        without.write_bytes(with_lines(raw, [ln for ln in lines(raw) if not is_volume(ln)]))
        code, said = self.says(bundle, "--ride", f"{CHANNEL}=-2")
        self.assertEqual((code, said[2:4]), (0, [f"000: {CHANNEL}: ride -2 dB, 3 point(s), -7.0..+0.0 dB -> -9.0..-2.0 dB",
                                                 f"001: {CHANNEL}: no volume automation here"]))
        self.assertEqual((self.out / "run/Two.logicx/Alternatives/001/ProjectData").read_bytes(), without.read_bytes())
        (bundle / "Alternatives/000/ProjectData").write_bytes(without.read_bytes())
        code, said = self.says(bundle, "--ride", f"{CHANNEL}=-2")
        self.assertEqual((code, any("has no volume automation to turn" in ln for ln in said)), (1, True))

    def test_what_is_refused_writes_nothing(self):
        for args, why in (((f"{CHANNEL}=6.5",), "it can go up by at most 5.98 dB"), (("Audio 1=2",), "Audio 1 has no volume automation to turn"),
                          ((f"{CHANNEL}=1", f"{CHANNEL} =2"), f"--ride names {CHANNEL} twice"), ((f"{CHANNEL}=-inf",), "a number of dB"),
                          ((f"{CHANNEL}=nan",), "a number of dB"), ((f"{CHANNEL}=1", "Audio 1=nan"), "'Audio 1=nan': a ride"), ((f"{CHANNEL}=x",), "could not convert"), (("Nobody=1",), "no channel labelled 'Nobody'")):
            with self.subTest(args):
                code, said = self.says(SAVE, *(part for spec in args for part in ("--ride", spec)))
                self.assertEqual((code, any(why in ln for ln in said), (self.out / "run").exists() and any((self.out / "run").iterdir())), (1, True, False), said)
        code, said = self.says(SAVE, "--ride", f"{CHANNEL}=1", "--to", str(_goldens.path(SAVE)))
        self.assertEqual((code, said[0]), (2, "logic levels: --fader, --pan and --ride need --out, and do not go with --to"))


if __name__ == "__main__":
    unittest.main()
