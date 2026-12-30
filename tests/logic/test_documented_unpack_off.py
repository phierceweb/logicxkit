"""What `docs/commands.md` states for `takes --unpack` on a track that is switched off or hidden, held word for word beside its rule: a
new track is off, or hidden, where the folder's track is, each by itself, and the run says so. The rule is run over generated take
folders (`_takes_cases.py`), each track in one of the four states, and over a folder in a stack. A region put on a track that is off is
marked as each on such a track is in Logic's saves (`test_takes_kept.SwitchedOffTracksTest`)."""

import itertools
import random
import struct
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _audio_files import THREE
from _cli import wrapped
from _files_cases import TRACKS
from _takes import bundle_with_takes
from _takes_cases import Folders

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.arrange.tracklist import arrange_run, row_object
from logicxkit.logic.services.regions.audio_regions import AUDIO_ENTRY, entry_pair, read_audio_regions, region_records
from logicxkit.logic.services.regions.regions import ENTRY, entry_offsets, song_container
from logicxkit.logic.services.regions.take_folders import read_take_folders
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

CASES, SEED = 60, 43
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = ("When the folder's track is switched off or hidden, so is a new track, and the run says so.",
             "Switch it on in Logic; `hide --show` shows it.")
CHANGED = "When the folder's track is switched off or hidden, so is a new track."
OFF, HIDDEN = 0x20000000, 0x04000000                      # of an arrange row's first word
STATES = tuple(itertools.product((False, True), repeat=2))                # (off, hidden)
SAID = {(True, False): "switched off", (False, True): "hidden", (True, True): "switched off and hidden"}
DRESSED = "takes-c27-dressed-routed-13-0-1-logic"          # its folder is on a track in a folder stack


def with_states(data: bytes, states: dict[int, tuple[bool, bool]]) -> bytes:
    """``data`` with the arrange row of each track object off and hidden as ``states`` has it."""
    records = project_records(data)
    out = [r.raw for r in records]
    for i in arrange_run(records):
        if row_object(out[i]) in states:
            off, hidden = states[row_object(out[i])]
            word = struct.unpack_from("<I", out[i], HEADER)[0] & ~(OFF | HIDDEN) | OFF * off | HIDDEN * hidden
            out[i] = out[i][:HEADER] + struct.pack("<I", word) + out[i][HEADER + 4:]
    return reassemble(data, out)


def states_of(data: bytes) -> dict[int, tuple[bool, bool]]:
    records = project_records(data)
    words = {row_object(records[i].raw): struct.unpack_from("<I", records[i].raw, HEADER)[0] for i in arrange_run(records)}
    return {o: (bool(word & OFF), bool(word & HIDDEN)) for o, word in words.items()}


def clause(state: tuple[bool, bool], tracks: int, name: str) -> str:
    """What the run's line says of new tracks: nothing of ones that are on and shown."""
    return f"; the new {'track is' if tracks == 1 else 'tracks are'} {SAID[state]}, as {name!r} is" if tracks and any(state) else ""


def marks(data: bytes) -> dict[tuple[int, int], tuple[int, bool]]:
    """Each audio region of the song: its entry's `+12` and whether its record has the Mute."""
    records = project_records(data)
    events, keyed = records[song_container(records, arrange_run(records)).end].raw[HEADER:], region_records(records)
    entries = [events[at:at + ENTRY] for at in entry_offsets(events) if struct.unpack_from("<H", events, at)[0] == AUDIO_ENTRY]
    return {entry_pair(e): (e[12], bool(records[keyed[entry_pair(e)]].raw[HEADER + 5] & 2)) for e in entries}


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)
        self.assertIn(CHANGED, " ".join((DOC.parents[1] / "CHANGELOG.md").read_text().split()))


@_goldens.needs("tracks-three-audio-logic", THREE, DRESSED)
class OffTracksTest(Folders):
    def written(self, bundle: Path, states: dict[int, tuple[bool, bool]], *argv) -> tuple[bytes, bytes, list[str]]:
        """``bundle`` with its tracks set, unpacked: the data before and after, and the line of each folder, the same under ``--plan``."""
        file = bundle / "Alternatives/000/ProjectData"
        file.write_bytes(with_states(file.read_bytes(), states))
        texts = [wrapped("takes", bundle, "--unpack", *argv, *form) for form in (("--plan",), ("--out", bundle.parent / "out"))]
        self.assertEqual([code for code, _text in texts], [0, 0], texts)
        planned, lines = ([line for line in text.splitlines() if " unpacked: " in line] for _code, text in texts)
        self.assertEqual(planned, lines)
        return file.read_bytes(), first_project_data(bundle.parent / "out/Song.logicx"), lines

    def cases(self, cases: int, seed: int):
        """Per case: its number, its folders, the state of each track, whether the moved lanes are muted, and `written`'s answer."""
        rng = random.Random(seed)
        for n in range(cases):
            folders = [{"track": rng.choice(TRACKS), "lanes": [lane for lane in f["lanes"] if lane], "plays": 1, "start": f["start"], "name": f["name"],
                        "kind": AUDIO_ENTRY} for f in self.folders(rng) if any(f["lanes"])]
            if not folders:
                continue
            for f in folders:
                f["plays"] = rng.randint(1, len(f["lanes"]))
            bundle, mute = bundle_with_takes(self.save, self.root / f"off-{seed}-{n}/Song.logicx", *folders), rng.random() < 0.5
            home = {t["name"]: t["object_id"] for t in read_tracks(first_project_data(bundle)) if t["name"] in TRACKS}
            states = {name: rng.choice(STATES) for name in TRACKS}
            yield n, folders, home, states, mute, *self.written(bundle, {home[name]: state for name, state in states.items()}, *(() if mute else ("--all-sound",)))

    def test_every_generated_folder(self):
        seen = Counter()
        for n, folders, home, states, mute, was, after, lines in self.cases(CASES, SEED):
            with self.subTest(case=n):
                before, now = states_of(was), states_of(after)
                self.assertEqual({o: now[o] for o in before}, before)
                on = {r.record_key: (r.object_id, r.muted) for r in read_audio_regions(after)}
                for f in folders:
                    state, made = states[f["track"]], set()
                    for number, lane in enumerate(f["lanes"], 1):
                        (at, muted), = {on[pair[:2]] for pair in lane}
                        self.assertEqual((now[at], muted), (state, mute and number != f["plays"]))
                        made |= {at} - {home[f["track"]]}
                    self.assertEqual(len(made), len(f["lanes"]) - 1)
                    self.assertEqual(sum(line.endswith(clause(state, len(made), f["track"])) for line in lines if line.startswith(f"  000: {f['track']}: ")) > 0, True, lines)
                    seen[state, bool(made), mute] += 1
                self.assertEqual(sorted(line.partition("; the new ")[2] for line in lines),
                                 sorted(clause(states[f["track"]], len(f["lanes"]) - 1, f["track"]).removeprefix("; the new ") for f in folders))
                seen["unlike"] += len({states[f["track"]] for f in folders}) > 1
        self.assertGreaterEqual(min(seen[state, True, mute] for state in STATES for mute in (True, False)), 3, seen)
        self.assertGreaterEqual(min(seen["unlike"], sum(n for k, n in seen.items() if k != "unlike" and not k[1])), 5, seen)

    def test_each_region_is_marked_by_the_track_it_is_put_on(self):
        seen = Counter()
        for n, folders, _home, states, mute, was, after, _lines in self.cases(CASES, SEED + 1):
            with self.subTest(case=n):
                before, now, held = marks(was), marks(after), {}
                for f in folders:
                    for number, lane in enumerate(f["lanes"], 1):
                        (off, _hidden), muted = states[f["track"]], mute and number != f["plays"]
                        held |= {pair[:2]: (0x10 * off | muted, off or muted) for pair in lane}
                        seen[off, muted, number == f["plays"]] += 1
                self.assertEqual(now, before | held)
        self.assertGreaterEqual(min(seen[off, muted, plays] for off in (True, False) for muted, plays in ((True, False), (False, False), (False, True))), 5, seen)

    def test_in_a_stack_the_tracks_own_state_decides_and_not_the_headers(self):
        for state, header in itertools.product(STATES, STATES):
            with self.subTest(state=state, header=header):
                bundle = bundle_with_takes(DRESSED, self.root / f"stack-{state}-{header}/Song.logicx")
                rows, home = read_tracks(first_project_data(bundle)), read_take_folders(first_project_data(bundle))[0].object_id
                at = next(k for k, t in enumerate(rows) if t["object_id"] == home)
                above = next(t["object_id"] for t in reversed(rows[:at]) if t["depth"] < rows[at]["depth"])
                was, after, (line,) = self.written(bundle, {home: state, above: header})
                (new,) = set(states_of(after)) - set(states_of(was))
                self.assertEqual([states_of(after)[o] for o in (new, home, above)], [state, state, header])
                (folder,) = read_take_folders(was)
                self.assertEqual({marks(after)[r.record_key][0] for lane in folder.lanes for r in lane.regions}, {0x10, 0x11} if state[0] else {0, 1})
                self.assertTrue(line.endswith(", muted" + clause(state, 1, rows[at]["name"])), line)

    def test_hide_show_shows_a_new_track_and_leaves_it_off(self):
        bundle = bundle_with_takes(DRESSED, self.root / "shown/Song.logicx")
        was, after, _lines = self.written(bundle, {read_take_folders(first_project_data(bundle))[0].object_id: (True, True)})
        new, name = next((t["object_id"], t["name"]) for t in read_tracks(after) if t["object_id"] not in states_of(was))
        code, text = wrapped("hide", bundle.parent / "out/Song.logicx", "--track", name, "--show", "--out", self.root / "shown/again")
        self.assertEqual(code, 0, text)
        shown = states_of(first_project_data(self.root / "shown/again/Song.logicx"))
        self.assertEqual({o: s for o, s in shown.items() if s != states_of(after)[o]}, {new: (True, False)})


if __name__ == "__main__":
    unittest.main()
