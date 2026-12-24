"""A track doubled, held to Logic 13.0.1's own New Track With Duplicate Settings on the same save (2026-12-23): a track on its
own, in a folder stack, in a summing stack, an instrument and a track in a group. Every record pairs, and every byte of a pair
is equal but for the fields named here. And every audio and instrument track of the owner's songs doubled through the gate."""

import unittest
from collections import Counter

import _goldens
from _cli import count, data
from logic.test_documented_duplicate import id_at

from logicxkit.logic.services.arrange.duplicate_track import duplicate_track
from logicxkit.logic.services.arrange.environment import ENV_TAG, channel_objects, object_id_of
from logicxkit.logic.services.arrange.groups import group_of
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.midi.midi_write import name_end
from logicxkit.logic.services.mixer.binding import bound_channels, channels, uuids_of
from logicxkit.logic.services.mixer.instout import read_instrument_outputs
from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG, is_mixer_record
from logicxkit.logic.services.mixer.sends import is_send
from logicxkit.logic.services.mixer.slots import archive_index, property_key_base
from logicxkit.logic.services.stream.integrity import regressions
from logicxkit.logic.services.stream.recbuild import slot_of
from logicxkit.logic.services.stream.registry import GNOS_TAG, SLOT_TYPE, TIME_STRIDE, UUID_STRIDE, run_entries
from logicxkit.logic.services.stream.keyflags import key_flags, with_key_flags
from logicxkit.logic.services.stream.stream import HEADER, project_records

SAVES = [f"dup-a{step}-13-0-1-logic" for step in ("01-base", "02-flat", "03-folder", "04-summing", "05-instrument", "06-group")]
STEPS = {after: (before, track) for before, after, track in
         zip(SAVES, SAVES[1:], ("Audio 1", "Audio 2", "Audio 3", "Keys", "Audio 4"), strict=False)}
INSTRUMENT = SAVES[4]
SONGS = ("mix-01", "mix-02", "mix-03", "mix-04", "legacy-02", "legacy-03", "legacy-song", "takes-tracked")
NOT_A_WRITERS = (b"lESU", b"ktSU", b"MneG", b"snrT")          # the undo log, the selection, the section's own record


def object_of(d: bytes, name: str) -> int:
    return next(o for o, v in channel_objects(d).items() if v.name == name and o in bound_channels(d))


def blanked(payload: bytes, *spans: tuple[int, int]) -> bytes:
    out = bytearray(payload)
    for at, size in spans:
        at = at if at >= 0 else len(out) + at
        out[at:at + size] = bytes(size)
    return bytes(out)


def filled(g: bytes) -> list:
    return [sorted(slot for at, slot in run_entries(g, SLOT_TYPE, stride) if any(g[at + 8:at + stride])) for stride in (UUID_STRIDE, TIME_STRIDE)]


def read(record, doubled: bool) -> object:
    """A record without what is not the writer's or is new in each run. ``doubled``: it is the double's own."""
    p = record.raw[HEADER:]
    if record.tag == GNOS_TAG:
        return filled(p)
    if record.tag == CHANNEL_TAG:                             # Logic grows a channel it opened and moves the uuids after +153 with it
        own, *others = uuids_of(record.raw)
        return blanked(p[:153], (4, 1), (26, 1), (80, 2), (112, 2)), None if doubled else own, others
    if record.tag == b"UCuA" and doubled:
        return blanked(p, (44, 32)) if is_send(record) else blanked(p, (-20, 16))
    if record.tag == ENV_TAG:                                 # stamps, and four bytes Logic sets on opening the object's channel
        spans = [(45, 1), (80, 10), (-293, 4), *([(-16, 16)] if doubled else [])]
        return p[45] & 1, blanked(p, *spans)
    if record.tag == b"karT":                                 # the row's uuid, and bit 0x80 of its flags, the selected row's
        return blanked(p, (24, 17)), p[40] & 0x7F if len(p) > 40 else None
    if record.tag == b"qeSM":
        spans = {4: ((-156, 5), (-115, 1), (-99, 24), (-9, 9)), 8: ((-269, 4), (-9, 9))}   # the window's state; the mixer order's row count
        return blanked(p[name_end(p):], *spans.get(slot_of(record.raw), ((-203, 1), (-9, 9))))
    if record.tag == b"qSvE" and slot_of(record.raw) == 8:
        return blanked(p, (-83, 3))
    return p


def paired(d: bytes) -> dict:
    """Every record by kind, the channel or sequence it belongs to, its key and its place among those alike."""
    seen, out = Counter(), {}
    for r in project_records(d):
        if r.tag in NOT_A_WRITERS or archive_index(r.raw) is not None:
            continue
        where = r.owner if r.tag in (CHANNEL_TAG, b"UCuA") else object_id_of(r) if r.tag == ENV_TAG else slot_of(r.raw)
        seen[r.tag, where, r.key] += 1
        out[r.tag, where, r.key, seen[r.tag, where, r.key]] = r
    return out


@_goldens.needs(*SAVES)
class AsLogicDoublesTest(unittest.TestCase):
    def test_every_record_of_a_doubled_audio_track_is_logics(self):
        for after, (before, name) in STEPS.items():
            if after == INSTRUMENT:
                continue
            with self.subTest(after):
                d = data(before)
                ours, report = duplicate_track(d, object_of(d, name), track_count=count(before))
                got, want = paired(ours), paired(data(after))
                self.assertEqual(sorted(got, key=repr), sorted(want, key=repr))
                own = {("OCuA", report["owner"]), ("UCuA", report["owner"]), ("ivnE", report["object_id"])}
                for key, record in got.items():
                    doubled = (key[0].decode(), key[1]) in own
                    self.assertEqual(read(record, doubled), read(want[key], doubled), key)

    def test_a_doubled_instruments_own_records_are_logics(self):
        """Logic put the double on its metronome's strip, which a project born blank has free; ours gets one of its own."""
        before, name = STEPS[INSTRUMENT]
        d, logic = data(before), data(INSTRUMENT)
        ours, report = duplicate_track(d, object_of(d, name), track_count=count(before))
        own = {report["object_id"]: ours, object_of(logic, "Keys"): logic}       # Logic's took the metronome's object, the lower of the two
        got, want = ([(r.tag, r.key, self.numberless(r)) for r in project_records(x) if archive_index(r.raw) is None and
                      (r.tag in (CHANNEL_TAG, b"UCuA") and r.owner == bound_channels(x)[o] or object_id_of(r) == o)] for o, x in own.items())
        self.assertEqual(len(got), 3)
        self.assertEqual(got, want)

    @staticmethod
    def numberless(r) -> object:
        """A record of the double without its instrument number, label, object id and place in the channel list."""
        if r.tag == CHANNEL_TAG:
            payload, _own, others = read(r, True)
            return blanked(payload, (6, 1), (60, 16), (128, 1)), others
        return tuple(blanked(part, (16, 4), (154, 1), (164, 1)) if isinstance(part, bytes) else part for part in read(r, True)) \
            if r.tag == ENV_TAG else read(r, True)


def carried(d: bytes, object_id: int) -> dict:
    """What a double is to share with its original: the strip's bytes but its number, label and uuid, and each record on it but
    its id. A project's one `Audio Recording` record is not one of them, nor its flag on the strip."""
    owner = bound_channels(d)[object_id]
    recording = {r.key for r in project_records(d) if r.tag == b"UCuA" and r.owner == owner and b"Audio Recording" in r.raw}
    out = {}
    for r in project_records(d):
        if is_mixer_record(r) and r.owner == owner:
            own, *others = uuids_of(r.raw)
            payload = r.raw[HEADER:]
            out["flags"] = {k for k, on in enumerate(key_flags(payload)) if on} - recording
            out["strip"] = blanked(with_key_flags(r.raw, set())[HEADER:].replace(own, bytes(16)), (6, 1), (60, 16), (128, 1)), others
        elif r.tag == b"UCuA" and r.owner == owner and archive_index(r.raw) is None and r.key not in recording:
            p = r.raw[HEADER:]
            reference = r.key == property_key_base(d) and len(p) == 192
            out[r.key] = blanked(p, (44, 16)) if is_send(r) else blanked(p, (-16, 16)) if reference else p if id_at(p) is None else blanked(p, (id_at(p), 16))
    return out | {"groups": group_of(d).get(object_id, ())}


@_goldens.needs(*SONGS)
class OwnersTracksTest(unittest.TestCase):
    def picks(self, d: bytes, tracks: int) -> dict[str, int]:
        """A track of each kind a song has: the fullest strip, an instrument, the deepest in a stack, one in a group."""
        b, chans = bound_channels(d), channels(d)
        full = Counter(r.owner for r in project_records(d) if r.tag == b"UCuA")
        rows = [t for t in read_tracks(d, tracks) if t["object_id"] in b and (t["label"] or "").startswith(("Audio ", "Inst "))]
        twice = Counter(t["object_id"] for t in rows)
        rows = [t for t in rows if twice[t["object_id"]] == 1]
        found = {"full": max(rows, key=lambda t: full[b[t["object_id"]]]), "deep": max(rows, key=lambda t: t["depth"]),
                 "instrument": next((t for t in rows if chans[b[t["object_id"]]].label.startswith("Inst ")), None),
                 "group": next((t for t in rows if len(group_of(d).get(t["object_id"], ())) == 1), None)}
        return {kind: t["object_id"] for kind, t in found.items() if t}

    def test_a_track_of_each_kind(self):
        seen = Counter()
        for key in SONGS:
            d, tracks = data(key), count(key)
            for kind, object_id in self.picks(d, tracks).items():
                with self.subTest(key, kind=kind):
                    seen[kind] += 1
                    after, report = duplicate_track(d, object_id, track_count=tracks)
                    self.assertEqual(regressions(d, after, track_counts=(tracks, tracks + 1)), [])
                    self.assertEqual(carried(after, report["object_id"]), carried(after, object_id))
                    self.assertEqual(*(sum(b"Audio Recording" in r.raw for r in project_records(x)) for x in (d, after)))
                    was, now = read_tracks(d, tracks), read_tracks(after, tracks + 1)
                    at = next(i for i, t in enumerate(now) if t["object_id"] == report["object_id"])
                    self.assertEqual((now[at - 1]["object_id"], now[at]["depth"]), (object_id, now[at - 1]["depth"]))
                    self.assertEqual([t["object_id"] for t in was], [t["object_id"] for t in now[:at] + now[at + 1:]])
        self.assertEqual(sorted(seen), ["deep", "full", "group", "instrument"])

    def test_no_two_channels_share_a_strip_references_id(self):
        """As in every save of Logic's: of `mix-04-double-ours`, whose double had its original's, 13.0.1 kept each id but that one."""
        seen = 0
        for key in SONGS:
            d, tracks = data(key), count(key)
            for kind, object_id in self.picks(d, tracks).items():
                with self.subTest(key, kind=kind):
                    after, _report = duplicate_track(d, object_id, track_count=tracks)
                    was, now = ([r.raw[-16:] for r in project_records(x) if r.tag == b"UCuA" and r.key == property_key_base(x) and
                                 len(r.raw) - HEADER == 192] for x in (d, after))
                    self.assertEqual((len(set(was)), len(set(now))), (len(was), len(now)))
                    seen += len(now) > len(was)
        self.assertGreater(seen, 5)

    def test_an_aux_fed_by_a_later_instrument_follows_its_number(self):
        d, tracks = data("legacy-02"), count("legacy-02")

        def fed(x: bytes) -> dict[int, int]:
            """The aux -> the object of the instrument whose output it plays."""
            chans, objects = channels(x), {w: o for o, w in bound_channels(x).items()}
            by_number = {chans[w].label: o for w, o in objects.items()}
            return {aux: by_number[f"Inst {out.instrument}"] for aux, out in read_instrument_outputs(x).items()}
        before = fed(d)
        self.assertTrue(before)
        for object_id in {o for o, w in bound_channels(d).items() if channels(d)[w].label in ("Inst 1", "Inst 2")}:
            after, _report = duplicate_track(d, object_id, track_count=tracks)
            self.assertEqual(fed(after), before)


if __name__ == "__main__":
    unittest.main()
