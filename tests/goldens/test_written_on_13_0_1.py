"""Four copies the takes, add-track and files writers made of Logic 13.0.1 saves: a comp flattened, one row's take folder
flattened, five tracks doubled (one on its own, one in a folder stack, one in a summing stack, one in a group, an instrument)
and the audio file nothing plays cleaned out. Logic 13.0.1 opened each with no alert and saved it (2026-12-23, one open each):
its save pairs with ours record for record and holds the same rows, stacks, groups, plug-ins, sends, regions and files. What
it rewrote is named here, beside its saves of two of its own (a row it flattened, five tracks it duplicated). And a copy of
three of the owner's Logic 12 songs, five in all, which Logic 13.0.1 saved in its own format, audio in place."""

import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _cli import count, data, run
from goldens.test_logic_13_0_regions import REORDERED, payload_differences

from logicxkit.logic.services.arrange.groups import group_of
from logicxkit.logic.services.arrange.stacks import read_stacks, read_tracks
from logicxkit.logic.services.arrange.tracklist import arrange_run, flat_run
from logicxkit.logic.services.mixer.binding import channels
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import read_sends
from logicxkit.logic.services.mixer.slots import property_key_base
from logicxkit.logic.services.project.audio_files import song_files
from logicxkit.logic.services.regions.audio_regions import FILE_TAG, FORMAT_AT, PATH_AT, files_by_slot, magic_at, read_audio_regions
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.keyflags import flag_errors
from logicxkit.logic.services.stream.recbuild import SLOT_OFF
from logicxkit.logic.services.stream.stream import HEADER, project_records
from logicxkit.logic.services.stream.validate import file_format, validate_project

COMP, ROW, FIVE, CLEAN = (f"{stem}-ours-13-0-1" for stem in ("takes-flatten-comp", "takes-flatten-row", "dup-five", "files-clean"))
RUNS = {COMP: [("takes", "--flatten")], ROW: [("takes", "--flatten", "--track", "Audio 3")],
        FIVE: [("add-track", "--duplicate", track) for track in ("Audio 1", "Audio 2", "Audio 3", "Audio 4", "Keys")],
        CLEAN: [("files", "--clean")]}
RESAVED = {key: key.replace("-ours-", "-ours-resave-") for key in RUNS}
OWN_ROW, OWN_FIVE = "takes-a07-row-flatten-13-0-1-logic", "dup-a06-group-13-0-1-logic"      # Logic's own Flatten and duplicates
OWN = {OWN_ROW: "takes-a07-row-flatten-resave-13-0-1", OWN_FIVE: "dup-a06-group-resave-13-0-1"}
UNDO = (b"lESU", b"ktSU")
CHURN = {b"gnoS", b"qeSM", b"qSvE"}                 # rewritten by every Logic save, a sequence's number and name with them
ROW_TAG, MARK_AT, ROW_ID, SLOT = b"karT", 43, set(range(24, 40)), SLOT_OFF - HEADER
# What Logic's save rewrote outside those: (the row's key, the payload offsets) per track row. A flattened track's row loses
# bit 0x40 of its mark, as in Logic's save of its own Flatten. In the copy with five doubles the five rows that end the
# mixer-order list, the ones after the instrument double's, get a new id each, and the fourteen header-only rows of the
# track list a new slot number each; every arrange row keeps its id, and Logic's save of its own duplicates rewrites neither.
MARKED = {COMP: [(0, [MARK_AT])], ROW: [(2, [MARK_AT])], FIVE: [], CLEAN: [], OWN_ROW: [(2, [MARK_AT])], OWN_FIVE: [(9, [MARK_AT])]}
NEW_IDS, RENUMBERED, NEW_ROWS = [12, 13, 14, 15, 16], 14, [4, 5, 6, 7, 11]       # places in the mixer-order list
# The sequences only one side holds: a row's regions on one bar in another order, and the track list sorted by row.
SEQUENCES = {COMP: [], ROW: [(416, REORDERED)], FIVE: [(1136, 34)], CLEAN: [], OWN_ROW: [(416, REORDERED)], OWN_FIVE: []}
MINTED = {COMP: {b"gnoS", b"gRuA"}, ROW: {b"gnoS", b"gRuA"}, FIVE: {b"gnoS", b"OCuA", b"UCuA", b"ivnE", b"karT"}, CLEAN: set()}
SONGS = {f"{stem}-ours": f"{stem}-ours-resave-13-0-1"
         for stem in ("takes-tracked-flatten", "mix-04-double-fixed", "mix-02-clean", "takes-tracked-mix", "takes-tracked-mix-closed")}
DOUBLED = "mix-04-double-fixed-ours"
REFERENCE_TAG, REFERENCE_LEN, ID_LEN = b"UCuA", 192, 16
CHANGED = {COMP: ["regions", "take_folders"], ROW: ["regions", "take_folders"], FIVE: ["rows", "stacks", "groups", "slots", "sends"],
           CLEAN: ["files"]}                        # what `held` reads differently in each copy than in its input


def held(d: bytes, rows: int) -> dict:
    """What a project holds, as the readers give it."""
    labels = {o: c.label for o, c in channels(d).items()}
    tracks = read_tracks(d, rows)
    names = {r["key"]: r["name"] for r in tracks}
    return {"format": file_format(d), "rows": [[r["name"], r["label"], r["depth"]] for r in tracks],
            "stacks": [[s.name, s.kind, labels[s.owner], [names[key] for key, _n in s.members]] for s in read_stacks(d, rows)],
            "groups": sorted(group_of(d).values()),
            "slots": [[ref.channel, ref.name] for ref, _p in slot_payloads(d)],
            "sends": {labels[o]: [s.bus for s in sends] for o, sends in read_sends(d).items()},
            "regions": sorted((r.track, r.row, r.start, r.frames, r.offset, r.file_slot, r.piece) for r in read_audio_regions(d, rows)),
            "take_folders": len(read_take_folders(d, rows)),
            "files": sorted(f.name for f in files_by_slot(project_records(d)).values())}


def placed(d: bytes, rows: int) -> list[tuple]:
    """The audio regions by their track's name: a row's number moves where a save drops a row above it."""
    return sorted((r.track, r.name, r.start, r.frames, r.offset, r.piece, r.muted) for r in read_audio_regions(d, rows))


def kept(d: bytes) -> list:
    """The records without the undo log, a file record without the folder it names."""
    out = []
    for r in project_records(d):
        raw = bytearray(r.raw)
        if r.tag == FILE_TAG:
            at = HEADER + magic_at(r.raw[HEADER:])
            raw[at + PATH_AT:at + FORMAT_AT - 62] = bytes(FORMAT_AT - 62 - PATH_AT)
            raw[at + 7] = 0
        if r.tag not in UNDO:
            out.append((r, bytes(raw)))
    return out


def shape(d: bytes) -> list[tuple]:
    return [(r.tag,) if r.tag in CHURN else (r.tag, r.owner, r.key, len(raw)) for r, raw in kept(d)]


def rewritten(before: bytes, after: bytes) -> list[tuple]:
    """(record, the offsets from its payload's start that differ) for each record outside the churn that is not byte for byte
    the one before; an offset below zero is in the record's header."""
    pairs = zip(kept(before), kept(after), strict=True)
    return [(r, [n - HEADER for n in range(len(x)) if x[n] != y[n]]) for (r, x), (_r, y) in pairs if r.tag not in CHURN and x != y]


def marked(before: bytes, after: bytes) -> list[tuple]:
    """The track rows a save rewrote, a row's id and the track list's slot numbers aside."""
    return [(r.key, at) for r, at in rewritten(before, after) if r.tag == ROW_TAG and at != [SLOT] and not set(at) <= ROW_ID]


def row_ids(key: str) -> tuple[list[bytes], list[bytes]]:
    """The ids of the arrange rows and of the mixer-order rows, each list in its order."""
    records = list(project_records(data(key)))
    arrange = arrange_run(records, count(key))
    return tuple([bytes(records[i].raw[HEADER + min(ROW_ID):HEADER + max(ROW_ID) + 1]) for i in run]
                 for run in (arrange, flat_run(records, arrange)))


def reference_ids(key: str) -> list[bytes]:
    """The id each channel strip reference ends with."""
    d = data(key)
    return [r.raw[-ID_LEN:] for r in project_records(d)
            if r.tag == REFERENCE_TAG and r.key == property_key_base(d) and len(r.raw) - HEADER == REFERENCE_LEN]


@_goldens.needs(*RESAVED, *RESAVED.values())
class LogicsSaveOfOursTest(unittest.TestCase):
    def test_it_keeps_every_record_and_what_the_project_holds(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                self.assertEqual(shape(data(logic)), shape(data(ours)))
                self.assertEqual(held(data(logic), count(logic)), held(data(ours), count(ours)))
                self.assertEqual((validate_project(data(logic)), flag_errors(data(logic))), ([], []))
                self.assertEqual(*({f.name: f.state for f in song_files(_goldens.path(key))} for key in (logic, ours)))

    def test_what_it_rewrote_is_track_rows_alone(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                changed = rewritten(data(ours), data(logic))
                self.assertEqual({r.tag for r, _at in changed} - {ROW_TAG}, set())
                self.assertEqual(marked(data(ours), data(logic)), MARKED[ours])

    def test_the_mixer_rows_after_the_instrument_double_get_new_ids_and_the_track_list_new_slot_numbers(self):
        changed = rewritten(data(FIVE), data(RESAVED[FIVE]))
        self.assertEqual([r.key for r, at in changed if at and set(at) <= ROW_ID], NEW_IDS)
        self.assertEqual(len([r for r, at in changed if at == [SLOT] and len(r.raw) == HEADER]), RENUMBERED)
        self.assertEqual(len(changed), len(NEW_IDS) + RENUMBERED)
        (_arrange, source), (arrange, ours), (arrange_saved, saved) = (row_ids(key) for key in (_goldens.fact(FIVE, "input"), FIVE, RESAVED[FIVE]))
        self.assertEqual(arrange_saved, arrange)
        self.assertEqual([n for n, row in enumerate(ours) if row not in source], NEW_ROWS)
        self.assertEqual([n for n, (was, now) in enumerate(zip(ours, saved, strict=True)) if was != now], NEW_IDS)
        self.assertEqual(len({*saved[NEW_IDS[0]:]} - {*ours}), len(NEW_IDS))

    def test_the_sequences_it_reordered(self):
        for ours, logic in RESAVED.items():
            with self.subTest(ours):
                found = payload_differences(data(ours), data(logic))
                self.assertEqual([(n, how if how == REORDERED else len(how)) for n, how in found], SEQUENCES[ours])


@_goldens.needs(*OWN, *OWN.values())
class LogicsSaveOfItsOwnTest(unittest.TestCase):
    def test_its_own_flatten_is_rewritten_as_ours_is(self):
        before, after = data(OWN_ROW), data(OWN[OWN_ROW])
        self.assertEqual(shape(after), shape(before))
        self.assertEqual([(r.tag, r.key, at) for r, at in rewritten(before, after)], [(ROW_TAG, *MARKED[OWN_ROW][0])])
        self.assertEqual(payload_differences(before, after), SEQUENCES[OWN_ROW])

    def test_its_own_duplicates_keep_their_row_ids_and_the_track_list(self):
        before, after = data(OWN_FIVE), data(OWN[OWN_FIVE])
        rows = lambda d: [raw for r, raw in kept(d) if r.tag == ROW_TAG]        # noqa: E731
        changed = [(r.key, [n - HEADER for n in range(len(x)) if x[n] != y[n]])
                   for (r, x), y in zip([p for p in kept(before) if p[0].tag == ROW_TAG], rows(after), strict=True) if x != y]
        self.assertEqual(changed, MARKED[OWN_FIVE])
        self.assertEqual(payload_differences(before, after), SEQUENCES[OWN_FIVE])


@_goldens.needs(*RUNS, *(_goldens.manifest()[key]["facts"]["input"] for key in RUNS if key in _goldens.manifest()))
class WrittenOn1301Test(unittest.TestCase):
    def test_each_holds_its_facts(self):
        for key in RUNS:
            facts = _goldens.manifest()[key]["facts"]
            got = held(data(key), count(key))
            with self.subTest(key):
                self.assertEqual((got["format"], [name for name, _label, _depth in got["rows"]]), (facts["format"], facts["track_names"]))
                self.assertEqual((got["take_folders"], got["files"]), (len(facts["take_folders"]), sorted(facts["audio_file_states"])))
                self.assertEqual(len(got["regions"]), len(facts["regions"]))
                self.assertEqual((validate_project(data(key)), flag_errors(data(key))), ([], []))

    def test_the_comparison_sees_what_each_write_changed(self):
        for key in RUNS:
            source = _goldens.fact(key, "input")
            was, now = held(data(source), count(source)), held(data(key), count(key))
            with self.subTest(key):
                self.assertEqual([fact for fact in was if was[fact] != now[fact]], CHANGED[key])

    def test_the_commands_write_them_again(self):
        """From the staged input with its audio files beside it: record for record the copy Logic opened, and byte for byte
        outside the records that hold an id or a stamp minted in the run."""
        with tempfile.TemporaryDirectory() as tmp:
            for key, steps in RUNS.items():
                source = _goldens.path(_goldens.fact(key, "input"))
                made = Path(tmp) / key / "in" / source.name
                shutil.copytree(source, made)
                for f in song_files(made):
                    wav = made / "Media/Audio Files" / f.name
                    wav.parent.mkdir(parents=True, exist_ok=True)
                    wav.write_bytes(b"RIFF")
                for n, (command, *argv) in enumerate(steps):
                    out = Path(tmp) / key / str(n)
                    code, text = run(command, made, *argv, "--out", out)
                    self.assertEqual(code, 0, text)
                    made = out / made.name
                again, staged = list(project_records(data(made))), list(project_records(data(key)))
                with self.subTest(key):
                    self.assertEqual([(r.tag, r.owner, r.key, len(r.raw)) for r in again], [(r.tag, r.owner, r.key, len(r.raw)) for r in staged])
                    self.assertEqual({x.tag for x, y in zip(again, staged, strict=True) if x.raw != y.raw} - MINTED[key], set())
                    self.assertEqual(held(data(made), count(made)), held(data(key), count(key)))


@_goldens.needs(*SONGS, *SONGS.values(), "takes-tracked", "mix-04", "mix-04-13-0", "mix-02", "mix-02-13-0")
class OwnersSongsTest(unittest.TestCase):
    """A song's take folders flattened, a track doubled inside a folder stack, a mix without its unplayed audio, a song's
    tracks moved onto a mix template, and that move again by `migrate --verify` with Logic closed at the start."""

    def test_logics_save_holds_what_ours_holds(self):
        for ours, logic in SONGS.items():
            mine, logics = (held(data(key), count(key)) for key in (ours, logic))
            with self.subTest(ours):
                self.assertEqual((mine["format"], logics["format"]), (2513, 2514))
                for fact in ("groups", "slots", "sends", "take_folders", "files"):
                    self.assertEqual(logics[fact], mine[fact], fact)
                self.assertEqual(placed(data(logic), count(logic)), placed(data(ours), count(ours)))
                self.assertEqual((validate_project(data(logic)), flag_errors(data(logic))), ([], []))

    def test_the_rows_it_lacks_are_the_ones_logic_13_drops_from_the_song_unchanged(self):
        names = lambda key: Counter(r["name"] for r in read_tracks(data(key), count(key)))      # noqa: E731
        for ours, logic in SONGS.items():
            source, twin = _goldens.fact(ours, "input"), _goldens.fact(logic, "twin")
            with self.subTest(ours):
                self.assertEqual(names(ours) - names(logic), names(source) - names(twin) if twin else Counter())
                self.assertEqual(names(logic) - names(ours), Counter())

    def test_logic_keeps_every_strip_references_id_the_doubles_among_them(self):
        ours, logics = reference_ids(DOUBLED), reference_ids(SONGS[DOUBLED])
        self.assertEqual((len(ours), len(set(ours))), (_goldens.fact(DOUBLED, "strip_references"),) * 2)
        self.assertEqual(sorted(logics), sorted(ours))

    def test_the_comparison_sees_what_each_write_changed(self):
        changed = {}
        for ours in SONGS:
            source = _goldens.fact(ours, "input")
            was, now = held(data(source), count(source)), held(data(ours), count(ours))
            changed[ours.removesuffix("-ours")] = [fact for fact in was if was[fact] != now[fact]]
        self.assertEqual(changed, {"takes-tracked-flatten": ["regions", "take_folders"],
                                   "mix-04-double-fixed": ["rows", "stacks", "slots", "sends", "regions"], "mix-02-clean": ["files"],
                                   "takes-tracked-mix": ["rows", "stacks", "slots", "regions"],
                                   "takes-tracked-mix-closed": ["rows", "stacks", "slots", "regions"]})


if __name__ == "__main__":
    unittest.main()
