"""What `docs/commands.md` states for `add-track --duplicate`, held word for word beside its rule, and the rule run over
generated tracks: a track of a public save, given a name, a level, a pan, mute, solo, a color, an icon and a group at random,
doubled by the command, and the copy read back through the readers."""

import random
import struct
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import _goldens
from _cli import count, data, source, wrapped
from test_instout import pattern

from logicxkit.logic.services.arrange.addtrack import add_track
from logicxkit.logic.services.arrange.duplicate_track import duplicate_track
from logicxkit.logic.services.arrange.environment import channel_objects, object_id_of, object_record, rename_track, set_colour, set_icon
from logicxkit.logic.services.arrange.groups import GROUP_AT, group_of, read_groups
from logicxkit.logic.services.arrange.groups_write import create_group
from logicxkit.logic.services.arrange.stacks import read_tracks
from logicxkit.logic.services.arrange.tracklist import TRACK_OBJECT_AT, arrange_run, is_marker, row_object
from logicxkit.logic.services.mixer.binding import bound_channels, channels, stamp_uuids
from logicxkit.logic.services.mixer.channel_stubs import is_unused_stub
from logicxkit.logic.services.mixer.instout import bind_instrument_output, read_instrument_outputs
from logicxkit.logic.services.mixer.levels import MUTE_AT, SOLO_AT, read_levels, set_levels
from logicxkit.logic.services.mixer.mixer import is_mixer_record
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.sends import is_send, read_sends
from logicxkit.logic.services.mixer.sidechain import SideChain, side_chain, with_side_chain
from logicxkit.logic.services.mixer.slots import archive_index, property_key_base
from logicxkit.logic.services.mixer.smart_controls import _mappings, _plist
from logicxkit.logic.services.regions.audio_regions import read_audio_regions
from logicxkit.logic.services.regions.automation import read_automation
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

CASES, SEED = 70, 7
DOC = Path(__file__).resolve().parents[2] / "docs/commands.md"
SENTENCES = (
    "`add-track --duplicate TRACK` adds a double of an audio or instrument track directly under it, in the same stack and group.",
    "The double has the original's plug-ins with their settings, its sends, fader, pan, mute, solo, input, output, color and icon; the "
    "regions and the automation stay with the original, and the run names the automation left out.",
    "A double takes the original's name where you had named that track, and its own channel's where you had not, as Logic names one; "
    "`--name` gives it another.",
    "`--after`, `--input`, `--stereo` and `--instrument` do not go with it.",
    "A stack, an aux or an output is refused, and so is a track that shares its channel with another track or is in two groups.",
    "The double's strip can go in below others of its kind, as a new track's can: each later audio or instrument strip then moves up by one "
    "number, and an aux that plays an instrument's extra output and a side chain stay with their track.")
SAVES = ("dup-a01-base-13-0-1-logic", "dup-a06-group-13-0-1-logic", "inserts-native-all-logic", "auto-lanes", "auto-eqlanes",
         "sidechain-comp-bus1", "sidechain-inst1-logic", "send-three-base-4-logic", "send-independent-pan-logic", "group-drums-logic",
         "stack-summing-logic", "stack-newtrack-in-folder-in-summing-after-logic", "nest-inner-ours-resave-logic", "midi-write-resave-logic",
         "regions-a04-audio-split-logic", "sessionplayer-track-logic", "automation-region-converted-logic",
         "instrument-params-drum-kit-designer-spots-13-0-1", "stockfx-mod-spots-13-0")
KINDS = ("audio", "instrument", "named", "not named", "--name", "in a folder or stack", "two deep", "in a group", "with plug-ins", "with sends", "with a strip reference",
         "with a side chain", "with settings where an id would be", "with a Compare copy", "with regions", "with automation", "refused: a stack or an aux", "refused: in two groups", "refused: a shared channel")


def tracks_of(d: bytes, tracks: int | None) -> list[dict]:
    return [t for t in read_tracks(d, tracks) if t["object_id"] in bound_channels(d)]


def id_at(p: bytes) -> int | None:
    """Where a record on a strip keeps its id: the one place, a word apart, where 16 bytes are an id by their version digit and
    the word after them counts the bytes that follow, a Compare copy's or none."""
    found = [q for q in range(0, len(p) - 19, 4) if p[q + 6] >> 4 == 1 and int.from_bytes(p[q + 16:q + 20], "little") == len(p) - q - 20]
    return found[0] if len(found) == 1 else None


def without_id(p: bytes) -> bytes:
    at = id_at(p)
    return p if at is None else p[:at] + p[at + 16:]


def settings_in_its_place(d: bytes, object_id: int) -> bool:
    """Whether a plug-in on the track's strip has bytes of its own where another has its id, and the four of 0 after them."""
    label = channels(d)[bound_channels(d)[object_id]].label
    return any(any(p[-20:-4]) and not any(p[-4:]) and id_at(p) != len(p) - 20 for ref, p in slot_payloads(d) if ref.channel == label)


def compare_copy(d: bytes, object_id: int) -> bool:
    """Whether a plug-in on the track's strip keeps bytes after its id and the word that counts them."""
    label = channels(d)[bound_channels(d)[object_id]].label
    return any(id_at(p) is not None and id_at(p) < len(p) - 20 for ref, p in slot_payloads(d) if ref.channel == label)


def carried(d: bytes, object_id: int) -> dict:
    """What a double is to share with its original, through the readers."""
    owner, obj = bound_channels(d)[object_id], channel_objects(d)[object_id]
    channel = channels(d)[owner]
    return {"levels": read_levels(d)[owner], "colour": obj.colour, "icon": obj.icon, "group": group_of(d).get(object_id, ()),
            "routing": (channel.dest_uuid, channel.input_uuid, channel.words, channel.stereo_input, channel.stack_index),
            "sends": [(s.key, s.slot, s.bus, s.level_exact, s.mode, s.bypassed, s.independent_pan) for s in read_sends(d).get(owner, ())],
            "plugins": [(ref.key, ref.name, ref.side_chain, without_id(payload)) for ref, payload in slot_payloads(d)
                        if ref.channel == channel.label]}


def strips(d: bytes) -> dict[int, str]:
    """object id -> the label of the strip it is bound to."""
    chans = channels(d)
    return {o: chans[owner].label for o, owner in bound_channels(d).items()}


def named(d: bytes, object_id: int) -> bool:
    """Whether the user named the track: bit 0 of its object's `+45`."""
    return bool(object_record(project_records(d), object_id)[HEADER + 45] & 1)


def held_ids(d: bytes, object_id: int) -> dict[int, bytes]:
    """key -> the 16 bytes Logic keeps a record's id in, for each send, plug-in, archive and strip reference on the track's strip."""
    out = {}
    for r in project_records(d):
        if r.tag == b"UCuA" and r.owner == bound_channels(d)[object_id]:
            p = r.raw[HEADER:]
            whole = archive_index(r.raw) is not None or len(p) == 192 and r.key == property_key_base(d)     # an archive, the strip reference
            at = id_at(p)
            out[r.key] = p[44:60] if is_send(r) else p[-16:] if whole else b"" if at is None else p[at:at + 16]
    return out


def controls_name(d: bytes, object_id: int) -> set[int]:
    """The objects the Smart Controls mappings of the track's strip name."""
    return {m["kGInstIDKey"] for r in project_records(d) if r.tag == b"UCuA" and r.owner == bound_channels(d)[object_id] and
            archive_index(r.raw) == 1 for m in _mappings(_plist(r.raw)["$objects"]) if "kGInstIDKey" in m}


def strips_swapped(d: bytes, one: int, other: int) -> bytes:
    """``d`` with the strips of two objects exchanged, the uuid that binds them moved."""
    owners, chans = bound_channels(d), channels(d)
    own = {owners[one]: chans[owners[other]].uuid, owners[other]: chans[owners[one]].uuid}
    return patched(d, lambda _i, r: stamp_uuids(r.raw, own=own[r.owner]) if is_mixer_record(r) and r.owner in own else r.raw)


def on_object(row: bytes, object_id: int) -> bytes:
    at = HEADER + TRACK_OBJECT_AT
    return row[:at] + struct.pack("<I", object_id) + row[at + 4:]


def patched(d: bytes, change) -> bytes:
    return reassemble(d, [change(i, r) for i, r in enumerate(project_records(d))])


class SentencesTest(unittest.TestCase):
    def test_each_is_there_word_for_word(self):
        text = " ".join(DOC.read_text().split())
        for sentence in SENTENCES:
            with self.subTest(sentence[:60]):
                self.assertIn(sentence, text)


@_goldens.needs(*SAVES)
class DuplicateRuleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def edited(self, rng: random.Random, d: bytes, track: dict) -> tuple[bytes, dict]:
        """``d`` with ``track`` made its own at random, and what was done."""
        object_id, owner, done = track["object_id"], bound_channels(d)[track["object_id"]], {}
        d, _ = set_levels(d, {owner: {"fader": rng.randint(0, 127), "pan": rng.randint(0, 127)}})
        on = {at: rng.random() < 0.3 for at in (MUTE_AT, SOLO_AT)}

        def switched(_i, r) -> bytes:
            raw = bytearray(r.raw)
            for at, value in on.items() if is_mixer_record(r) and r.owner == owner else ():
                raw[HEADER + at] = raw[HEADER + at] & ~1 | value
            return bytes(raw)
        d = set_icon(set_colour(patched(d, switched), object_id, rng.randint(0, 95)), object_id, rng.randint(1, 60))
        if rng.random() < 0.5:
            done["name"] = rng.choice(("Gtr L", "Voix é", "Drums", "x" * 60))
            d = rename_track(d, object_id, done["name"])
        if not group_of(d).get(object_id) and rng.random() < 0.3:
            d, _group = create_group(d, name=rng.choice(("", "Band")), members=[object_id])
        return d, done

    def broken(self, rng: random.Random, d: bytes, tracks: int | None, track: dict) -> tuple[bytes, str]:
        """``d`` with ``track`` put in a second group, or its channel given a second row, and the kind of refusal."""
        object_id = track["object_id"]
        if rng.random() < 0.5:
            def grouped(_i, r) -> bytes:
                raw = bytearray(r.raw)
                if object_id_of(r) == object_id:
                    struct.pack_into("<I", raw, HEADER + GROUP_AT, 0b11)
                return bytes(raw)
            return patched(d, grouped), "refused: in two groups"
        records = project_records(d)
        other = next(i for i in arrange_run(records, tracks) if not is_marker(records[i]) and row_object(records[i].raw) != object_id)
        return patched(d, lambda i, r: on_object(r.raw, object_id) if i == other else r.raw), "refused: a shared channel"

    def ran(self, key: str, d: bytes, n: int, *argv) -> tuple[int, str, bytes | None]:
        import shutil
        bundle, out = self.root / f"case-{n}/Song.logicx", self.root / f"case-{n}/out"
        shutil.copytree(source(key), bundle)
        (bundle / "Alternatives/000/ProjectData").write_bytes(d)
        code, text = wrapped("add-track", bundle, *argv, "--out", out)
        written = out / "Song.logicx/Alternatives/000/ProjectData"
        return code, text, written.read_bytes() if written.exists() else None

    def test_every_generated_track(self):
        rng, seen = random.Random(SEED), Counter()
        for n in range(CASES):
            key = SAVES[n % len(SAVES)]
            d, tracks = data(key), count(key)
            track = rng.choice([t for t in tracks_of(d, tracks) if settings_in_its_place(d, t["object_id"])] or tracks_of(d, tracks))
            label = channels(d)[bound_channels(d)[track["object_id"]]].label
            kind = {"Audio": "audio", "Inst": "instrument"}.get(label.split()[0])
            with self.subTest(case=n, key=key, track=track["name"]):
                if kind is None:
                    code, text, wrote = self.ran(key, d, n, "--duplicate", f"{track['name']} ({label})")
                    self.assertEqual((code, wrote, "only an audio or instrument track is doubled" in text), (1, None, True), text)
                    seen["refused: a stack or an aux"] += 1
                    continue
                d, done = self.edited(rng, d, track)
                name = channel_objects(d)[track["object_id"]].name
                if rng.random() < 0.15:
                    d, why = self.broken(rng, d, tracks, track)
                    code, text, wrote = self.ran(key, d, n, "--duplicate", f"{name} ({label})")
                    self.assertEqual((code, wrote), (1, None), text)
                    self.assertRegex(text, "more than one (group|track)")
                    seen[why] += 1
                    continue
                given = rng.choice((None, None, "Double"))
                code, text, after = self.ran(key, d, n, "--duplicate", f"{name} ({label})", *(("--name", given) if given else ()))
                self.assertEqual(code, 0, text)
                was, now = read_tracks(d, tracks), read_tracks(after, None if tracks is None else tracks + 1)
                (new,) = {t["object_id"] for t in now} - {t["object_id"] for t in was}
                at = next(i for i, t in enumerate(now) if t["object_id"] == new)
                self.assertEqual([t["object_id"] for t in now[:at] + now[at + 1:]], [t["object_id"] for t in was])
                self.assertEqual((now[at - 1]["object_id"], now[at]["depth"]), (track["object_id"], now[at - 1]["depth"]))
                self.assertEqual("name" in done, done.get("name") == name)
                self.assertEqual(channel_objects(after)[new].name, given or (name if named(d, track["object_id"]) else strips(after)[new]))
                want = carried(d, track["object_id"])
                for held in (carried(after, new), carried(after, track["object_id"])):
                    self.assertEqual(held | {"plugins": len(held["plugins"])}, want | {"plugins": len(want["plugins"])})
                    self.assertEqual(held["plugins"], want["plugins"])
                self.numbers_follow(d, after, new)
                self.its_own(after, track["object_id"], new, bool(given) or "name" in done or named(d, track["object_id"]))
                for g in read_groups(after):
                    self.assertEqual((track["object_id"] in g.members) == (new in g.members), True)
                for t in was:
                    if t["object_id"] in bound_channels(d):
                        self.assertEqual(carried(after, t["object_id"]), carried(d, t["object_id"]), t["name"])
                regions, lanes = [[(r.object_id, r.start, r.frames, r.name) for r in read_audio_regions(x)] for x in (d, after)], \
                    [[(a.track_object, a.lanes) for a in read_automation(x) if a.lanes] for x in (d, after)]
                self.assertEqual((regions[0], lanes[0]), (regions[1], lanes[1]))
                own = [lane.parameter for a in read_automation(d) if a.track_object == track["object_id"] for lane in a.lanes if lane.points and not lane.region]
                left_out = f"not on the double: the automation of {name + ' (' + label + ')'!r} ({', '.join(own)})"
                self.assertEqual(("not on the double" in text, left_out in text), (bool(own), bool(own)), text)
                seen.update({kind: 1, "named": "name" in done, "not named": "name" not in done, "--name": bool(given), "in a folder or stack": track["depth"] == 1,
                             "two deep": track["depth"] == 2, "in a group": bool(want["group"]), "with plug-ins": bool(want["plugins"]),
                             "with sends": bool(want["sends"]), "with a strip reference": property_key_base(d) in held_ids(d, track["object_id"]), "with a side chain": any(p[2] for p in want["plugins"]),
                             "with settings where an id would be": settings_in_its_place(d, track["object_id"]),
                             "with a Compare copy": compare_copy(d, track["object_id"]),
                             "with regions": any(r[0] == track["object_id"] for r in regions[0]), "with automation": bool(own)})
        self.assertEqual([k for k in KINDS if not seen[k]], [], f"kinds with no case: {dict(seen)}")

    def its_own(self, after: bytes, original: int, new: int, user_named: bool) -> None:
        """What the double does not share: the id of each record on its strip, the track its controls name, its number."""
        self.assertEqual(named(after, new), user_named)
        theirs, own = held_ids(after, original), held_ids(after, new)
        self.assertEqual({k for k, v in own.items() if any(v)}, {k for k, v in theirs.items() if any(v)})
        self.assertEqual([k for k, v in own.items() if any(v) and v == theirs[k]], [])
        self.assertEqual({o: controls_name(after, o) - {o} for o in (original, new)}, {original: set(), new: set()})
        if strips(after)[new].startswith("Inst "):
            strip = next(r.raw[HEADER:] for r in project_records(after) if is_mixer_record(r) and r.owner == bound_channels(after)[new])
            self.assertEqual({strip[6], strip[128]}, {int(strips(after)[new].split()[1]) - 1})

    def numbers_follow(self, d: bytes, after: bytes, new: int) -> int:
        """Each strip of the double's kind from its number on is one number up and no other strip is, and how many moved."""
        now = strips(after)
        kind, number = now[new].split()
        later = {o: label for o, label in strips(d).items() if label.split()[0] == kind and int(label.split()[1]) >= int(number)}
        self.assertEqual({o: now[o] for o in later}, {o: f"{kind} {int(label.split()[1]) + 1}" for o, label in later.items()})
        self.assertEqual({o: now[o] for o in strips(d) if o not in later}, {o: label for o, label in strips(d).items() if o not in later})
        return len(later)

    def test_what_names_a_later_instrument_follows_it(self):
        """No public save has the newest instrument below another, or an aux fed by one, or a side chain from a second one."""
        key = "sidechain-inst1-logic"
        d, tracks = data(key), count(key)
        first = next(o for o, label in strips(d).items() if label == "Inst 1")
        d, report = duplicate_track(d, first, track_count=tracks)
        d, aux = add_track(d, name="Hats", after=first, kind="aux", track_count=tracks + 1)
        d = strips_swapped(d, first, report["object_id"])
        d = bind_instrument_output(d, aux["owner"], pattern=pattern(), instrument=2)
        d = patched(d, lambda _i, r: with_side_chain(r.raw, SideChain(0x43, 1)) if r.tag == b"UCuA" and side_chain(r.raw[HEADER:]) else r.raw)

        def sources(x: bytes) -> dict:
            by_label = {label: o for o, label in strips(x).items()}
            return {"fed": [by_label[f"Inst {out.instrument}"] for out in read_instrument_outputs(x).values()],
                    "side chain": [by_label[sc.label] for _ref, payload in slot_payloads(x) if (sc := side_chain(payload))]}
        self.assertEqual((strips(d)[first], sources(d)), ("Inst 2", {"fed": [first], "side chain": [first]}))
        for object_id in (first, report["object_id"]):
            with self.subTest(strips(d)[object_id]):
                after, made = duplicate_track(d, object_id, track_count=tracks + 2)
                self.assertEqual((made["label"], self.numbers_follow(d, after, made["object_id"])), ("Inst 2", 2))     # and the metronome's
                self.assertEqual(sources(after), sources(d))

    def test_a_side_chain_from_a_later_audio_strip_follows_it(self):
        """The strip after the first no track has used, here put on `Preview`, as a song's later track can be."""
        key = "sidechain-comp-track"
        d, tracks = data(key), count(key)
        preview = next(o for o, obj in channel_objects(d).items() if obj.name == "Preview")
        at = int(strips(d)[preview].split()[1]) - 1
        d = patched(d, lambda _i, r: with_side_chain(r.raw, SideChain(0x40, at)) if r.tag == b"UCuA" and side_chain(r.raw[HEADER:]) else r.raw)
        after, made = duplicate_track(d, next(o for o, label in strips(d).items() if label == "Audio 1"), track_count=tracks)
        self.assertEqual(self.numbers_follow(d, after, made["object_id"]), 1)
        self.assertEqual({sc.label for _ref, payload in slot_payloads(after) if (sc := side_chain(payload))}, {strips(after)[preview]})

    def test_a_deleted_tracks_strip_taken_again_moves_no_number(self):
        """The first strip no track has used, without its uuid, is what a deleted track leaves (`gone-d2-logic`)."""
        key = "sidechain-comp-track"
        d, tracks = data(key), count(key)
        stub = next(o for o, c in sorted(channels(d).items()) if c.label.startswith("Audio ") and is_unused_stub(c))
        number = int(channels(d)[stub].label.split()[1])
        d = patched(d, lambda _i, r: stamp_uuids(r.raw, own=bytes(16)) if is_mixer_record(r) and r.owner == stub else
                    with_side_chain(r.raw, SideChain(0x40, number)) if r.tag == b"UCuA" and side_chain(r.raw[HEADER:]) else r.raw)
        after, made = duplicate_track(d, next(o for o, label in strips(d).items() if label == "Audio 1"), track_count=tracks)
        self.assertEqual((made["label"], {o: strips(after)[o] for o in strips(d)}), (f"Audio {number}", strips(d)))
        self.assertEqual({sc.label for _ref, payload in slot_payloads(after) if (sc := side_chain(payload))}, {f"Audio {number + 1}"})

    def test_the_flags_that_do_not_go_with_it(self):
        for extra in (("--after", "Audio 2"), ("--input", "3"), ("--stereo",), ("--instrument",)):
            code, text = wrapped("add-track", source(SAVES[0]), "--duplicate", "Audio 1", *extra, "--plan")
            with self.subTest(extra[0]):
                self.assertEqual((code, f"{extra[0]}: a double goes under" in text), (2, True), text)

    def test_without_it_name_and_after_are_needed(self):
        for argv, missing in (((), "--name, --after"), (("--name", "Room"), "--after"), (("--after", "Audio 1"), "--name")):
            code, text = wrapped("add-track", source(SAVES[0]), *argv, "--plan")
            with self.subTest(argv):
                self.assertEqual((code, f"required: {missing} (or --duplicate TRACK)" in text), (2, True), text)


if __name__ == "__main__":
    unittest.main()
