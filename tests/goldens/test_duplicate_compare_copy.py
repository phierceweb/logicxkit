"""A track whose plug-ins keep a Compare copy of their state, doubled. Logic 13.0.1's own New Track With Duplicate Settings
gives each plug-in of the double the original's state under a new id and no copy; `add-track --duplicate` keeps the copy
under a new id. Logic 13.0.1 opened four such copies with no alert and saved them with the double's plug-ins and Smart
Controls as written, and its save of a double whose plug-ins carried their original's ids gave the double's new ones. Each save, of its
own double too, replaced the original track's Smart Controls archives where it had mappings (2026-12-23, one open each)."""

import unittest

import _goldens
from _cli import count, data

from logicxkit.logic.services.arrange.duplicate_track import duplicate_track
from logicxkit.logic.services.arrange.environment import channel_objects
from logicxkit.logic.services.mixer.binding import bound_channels
from logicxkit.logic.services.mixer.slots import archive_index
from logicxkit.logic.services.stream.stream import HEADER, project_records

# the save each copy was made from and the track doubled: three of Logic's effects, an Audio Unit's, an effect on an
# instrument's strip, an instrument
SOURCE = {"": ("stockfx-dynamics-spots-13-0", "Audio 2"), "au-": ("write-proc-resave-logic-13-0", "Audio 2"),
          "inst-": ("effectcheck-multipressor-spots-13-0-1", "Inst 1"), "es2-": ("instrument-params-es2-spots", "Inst 1")}
OURS = {f"dup-compare-{kind}ours-13-0-1": source for kind, source in SOURCE.items()}
RESAVED = {key: key.replace("-ours-", "-ours-resave-") for key in OURS}
LOGICS, LOGICS_RESAVED = "dup-compare-13-0-1-logic", "dup-compare-resave-13-0-1-logic"
SHARED, SHARED_RESAVED = "dup-compare-shared-ours-13-0-1", "dup-compare-shared-ours-resave-13-0-1"
EFFECTS, TRACK = SOURCE[""]
DOUBLE = {"Audio 2": "Audio 3", "Inst 1": "Inst 2"}
STATE_LEN_AT, STATE_AT, OPENED_AT, ID_LEN, PLUGIN = 152, 172, 150, 16, b"\x01\x00"
WINDOW_BIT = {"dup-compare-es2-ours-13-0-1": [151]}     # the bit of a window that has been open, which a save clears
UNMAPPED = {1: 303, 2: 907}                             # the two archives of a strip with nothing mapped, by their length


def strip(d: bytes, track: str) -> list:
    by_name = {v.name: o for o, v in channel_objects(d).items() if o in bound_channels(d)}
    owner = bound_channels(d)[by_name[track]]
    return [r for r in project_records(d) if r.tag == b"UCuA" and r.owner == owner]


def plugins(d: bytes, track: str) -> dict:
    return {r.key: r.raw[HEADER:] for r in strip(d, track) if r.raw[HEADER + 4:HEADER + 6] == PLUGIN}


def archives(d: bytes, track: str) -> dict:
    return {archive_index(r.raw): r.raw[HEADER:] for r in strip(d, track) if archive_index(r.raw)}


def framed(p: bytes) -> tuple[bytes, bytes, bytes]:
    """A plug-in's record in three: all up to the end of its state, its id, and what follows the word after the id. That word
    counts what follows, or the record is not read."""
    at = STATE_AT + int.from_bytes(p[STATE_LEN_AT:STATE_LEN_AT + 4], "little")
    after = p[at + ID_LEN + 4:]
    if p[at + 6] >> 4 != 1 or int.from_bytes(p[at + ID_LEN:at + ID_LEN + 4], "little") != len(after):
        raise AssertionError(f"a {len(p)}-byte record with no id at {at}")
    return p[:at], p[at:at + ID_LEN], after


def differing(a: bytes, b: bytes) -> list[int]:
    return [i for i in range(max(len(a), len(b))) if a[i:i + 1] != b[i:i + 1]]


@_goldens.needs(LOGICS, EFFECTS)
class LogicsOwnDoubleTest(unittest.TestCase):
    def test_each_plugin_of_logics_double_is_the_originals_state_under_a_new_id_with_no_copy(self):
        d = data(LOGICS)
        original, double = plugins(d, TRACK), plugins(d, DOUBLE[TRACK])
        self.assertEqual(original, plugins(data(EFFECTS), TRACK))
        self.assertEqual(sorted(double), sorted(original))
        self.assertEqual(len(original), 3)
        for key, p in original.items():
            with self.subTest(key=key):
                (head, ident, copy), (got_head, got_id, after) = framed(p), framed(double[key])
                state = head[STATE_AT:]
                self.assertEqual((len(copy), copy[:12], p[OPENED_AT]), (len(state), state[:12], 0xFF))
                self.assertEqual(got_head, head[:OPENED_AT] + b"\0" + head[OPENED_AT + 1:])
                self.assertNotEqual(got_id, ident)
                self.assertEqual(after, b"")


@_goldens.needs(*OURS, *RESAVED.values(), *(source for source, _track in OURS.values()))
class OurDoubleTest(unittest.TestCase):
    def test_a_plugin_of_our_double_is_its_originals_record_under_an_id_of_its_own(self):
        for key, (source, track) in OURS.items():
            with self.subTest(key=key):
                d = data(key)
                original, double = plugins(d, track), plugins(d, DOUBLE[track])
                self.assertEqual(original, plugins(data(source), track))
                self.assertEqual(sorted(double), sorted(original))
                ids = []
                for k, p in original.items():
                    (head, ident, after), (got_head, got_id, got_after) = framed(p), framed(double[k])
                    self.assertEqual((got_head, got_after), (head, after))
                    ids += [ident, got_id]
                self.assertEqual(len(set(ids)), len(ids))
                self.assertTrue(any(framed(p)[2] for p in original.values()), "no plug-in here holds a copy")

    def test_the_writer_writes_the_copy_with_ids_of_its_own(self):
        for key, (source, track) in OURS.items():
            with self.subTest(key=key):
                d = data(source)
                by_name = {v.name: o for o, v in channel_objects(d).items() if o in bound_channels(d)}
                written, _report = duplicate_track(d, by_name[track], track_count=count(source))
                got, want = (plugins(x, DOUBLE[track]) for x in (written, data(key)))
                self.assertEqual({k: framed(p)[::2] for k, p in got.items()}, {k: framed(p)[::2] for k, p in want.items()})
                self.assertFalse({framed(p)[1] for p in got.values()} & {framed(p)[1] for p in plugins(d, track).values()})

    def test_logic_saved_every_record_of_the_double_as_written(self):
        for key, (_source, track) in OURS.items():
            with self.subTest(key=key):
                ours, logic = data(key), data(RESAVED[key])
                for name in (track, DOUBLE[track]):
                    mine, saved = plugins(ours, name), plugins(logic, name)
                    self.assertEqual(sorted(saved), sorted(mine))
                    self.assertEqual({k: differing(p, saved[k]) for k, p in mine.items()},
                                     {k: WINDOW_BIT.get(key, []) if framed(p)[2] else [] for k, p in mine.items()}, name)
                self.assertEqual(archives(logic, DOUBLE[track]), archives(ours, DOUBLE[track]))


@_goldens.needs(SHARED, SHARED_RESAVED)
class SharedIdTest(unittest.TestCase):
    def test_logic_gave_new_ids_to_a_doubles_plugins_that_carried_their_originals(self):
        ours, logic = data(SHARED), data(SHARED_RESAVED)
        original, double, saved = plugins(ours, TRACK), plugins(ours, DOUBLE[TRACK]), plugins(logic, DOUBLE[TRACK])
        self.assertEqual(double, original)
        self.assertEqual(plugins(logic, TRACK), original)
        self.assertEqual(sorted(saved), sorted(double))
        for key, p in double.items():
            with self.subTest(key=key):
                (head, ident, after), (got_head, got_id, got_after) = framed(p), framed(saved[key])
                self.assertEqual((got_head, got_after), (head, after))
                self.assertNotEqual(got_id, ident)
        self.assertEqual(len({framed(p)[1] for p in saved.values()}), len(saved))


@_goldens.needs(LOGICS, LOGICS_RESAVED, SHARED, SHARED_RESAVED, *OURS, *RESAVED.values())
class SmartControlsTest(unittest.TestCase):
    def test_logics_save_keeps_the_doubles_archives_and_replaces_a_mapped_originals(self):
        saves = {LOGICS: (LOGICS_RESAVED, TRACK), SHARED: (SHARED_RESAVED, TRACK)} | {k: (RESAVED[k], OURS[k][1]) for k in OURS}
        mapped = 0
        for key, (resaved, track) in saves.items():
            with self.subTest(key=key):
                before, after = data(key), data(resaved)
                self.assertEqual(archives(after, DOUBLE[track]), archives(before, DOUBLE[track]))
                original, saved = archives(before, track), archives(after, track)
                if 1 not in original:
                    self.assertEqual(saved, original)
                    continue
                mapped += 1
                self.assertNotEqual({i: len(p) for i, p in original.items()}, UNMAPPED)
                self.assertEqual({i: len(p) for i, p in saved.items()}, UNMAPPED)
        self.assertEqual(mapped, len(saves) - 1)
