"""Generated songs for `logic files`, the truth of each decided while it is made: a file's place on disk is chosen first and
what could be taken for it is put where it is looked for later; a region is put on a track, on a take folder's lane, on a
track alternative that is not showing, or nowhere; and some files are Smart Tempo's own."""

from __future__ import annotations

import random
import struct
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from _audio import tone
from _audio_files import THREE, song, unnamed
from _cli import written
from _takes import with_take_folder

from logicxkit.logic._edit import first_project_data
from logicxkit.logic.services.arrange.tracklist import arrange_run
from logicxkit.logic.services.midi.midi import _name
from logicxkit.logic.services.regions.audio_regions import (
    AUDIO_ENTRY, FILE_TAG, FORMAT_AT, NAME_AT, NAME_COUNT_AT, PATH_AT, REGION_TAG, SIZE_AT, entry_pair, magic_at, read_audio_regions,
)
from logicxkit.logic.services.regions.region_locate import listed
from logicxkit.logic.services.regions.regions import ENTRY, TAIL, entry_offsets, song_container
from logicxkit.logic.services.song.events import BAR_ONE
from logicxkit.logic.services.song.signature import meter
from logicxkit.logic.services.stream.recbuild import rec, slot_of
from logicxkit.logic.services.stream.sequence import sequences
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble

FILES, TRACKS = 5, ("Audio 1", "Audio 2", "Audio 3")
NAMES = ("Take.wav", "take#2.wav", "TAKE#10.wav", "take.aif", "Café.wav", "Cafe\u0301 2.wav", "ЗВУК.wav", "звук 2.wav", "ト\u3099ラム.wav",
         "ドラム 2.wav", "5².wav", "no suffix", "two.dots.wav", "a, b; 'c'.wav", "straße.wav", " lead.wav", "🥁 1.wav", "x" * 180 + ".wav")
STATES = ("played", "take", "hidden", "unplayed")
KINDS = ("media", "beside", "named in media", "named beside", "deeper", "elsewhere", "missing")


def base(test, root: Path) -> bytes:
    """Five files on three tracks, each cut into three regions by this tool's own writer: a case takes its regions from these."""
    imports = [a for n in range(FILES) for a in ("--audio", f"{TRACKS[n % 3]}:{2 * n + 1}:{tone(root / f'tone-{n}.wav', 2)}")]
    bundle = written(test, "regions", "tracks-three-audio-logic", *imports, out=root / "in")
    for n, at in ((1, 0.5), (2, 0.25)):
        before = first_project_data(bundle)
        cuts = [(loc.number, meter(before).bar(loc.region.start) + at) for loc in listed(before) if not loc.audio.piece]
        bundle = written(test, "regions", bundle, *(a for number, bar in cuts for a in ("--split", f"{number}={bar:g}")), out=root / f"cut-{n}")
    data = first_project_data(bundle)
    test.assertEqual(len({r.record_key for r in read_audio_regions(data)}), FILES * 3)
    return data


def _edited(data: bytes, change) -> bytes:
    """``data`` with each record put through ``change(index, record)``, one that answers None left out."""
    return reassemble(data, [raw for i, r in enumerate(project_records(data)) if (raw := change(i, r)) is not None])


def _entries(payload: bytes) -> list[bytes]:
    """The 80-byte entries of a container with no flexed one."""
    return [payload[off:off + ENTRY] for off in entry_offsets(payload)]


def placed(data: bytes, away: set, muted: set, hidden: set, dropped: set[int]) -> bytes:
    """``data`` with the regions of ``away`` off the tracks, those of ``muted`` muted, those of ``hidden`` moved to the sequence
    named `Track Alternatives`, and the records of the ``dropped`` file slots gone."""
    records = project_records(data)
    end = song_container(records, arrange_run(records)).end
    other = next(t.end for t in sequences(records) if _name(records[t.start].raw) == "Track Alternatives")
    kept, moved = [], []
    for e in _entries(records[end].raw[HEADER:]):
        pair = entry_pair(e) if struct.unpack_from("<H", e)[0] == AUDIO_ENTRY else None
        e = e[:12] + bytes([e[12] | (pair in muted)]) + e[13:]
        if pair in hidden:
            moved.append(e)
        elif pair not in away and (pair is None or pair[0] not in dropped):
            kept.append(e)

    def change(i, r):
        if r.tag in (FILE_TAG, REGION_TAG) and slot_of(r.raw) in dropped:
            return None
        if i in (end, other):
            return rec(b"qSvE", r.raw, b"".join(kept if i == end else moved) + r.raw[-TAIL:])
        return r.raw
    return _edited(data, change)


def recorded_as(data: bytes, files: dict[int, tuple[str, str, int]], made: dict[int, int]) -> bytes:
    """``data`` with the file record of each slot holding that ``(name, folder, size)``, and the byte for how it was ``made``."""
    def change(_i, r):
        if r.tag != FILE_TAG:
            return r.raw
        name, folder, size = files[slot_of(r.raw)]
        body = r.raw[HEADER:]
        text, rest = name.encode("utf-16-le"), bytearray(body[magic_at(body):])
        rest[PATH_AT:FORMAT_AT - 50] = folder.encode().ljust(FORMAT_AT - 50 - PATH_AT, b"\0")
        struct.pack_into("<I", rest, SIZE_AT, size)
        rest[395] = made[slot_of(r.raw)]
        return rec(FILE_TAG, r.raw, body[:NAME_COUNT_AT] + struct.pack("<H", len(text) // 2) + body[NAME_COUNT_AT + 2:NAME_AT] + text + rest)
    return _edited(data, change)


@dataclass
class Thing:
    """One file of a song: the folders its records may name and still lead to it, and where it is."""
    name: str
    kind: str
    folders: list[str]
    path: Path | None = None
    size: int = 0
    outside: bool = False


@dataclass
class Case:
    bundle: Path
    given: Path                                             # how the command is told of it
    things: list[Thing]
    uses: dict = field(default_factory=dict)                # thing, or (thing, folder) of one not on disk -> alternative -> its regions
    sizes: dict = field(default_factory=dict)               # the same -> the sizes its records hold
    spare: set[Path] = field(default_factory=set)           # in the project's audio folders and no record's
    counts: dict = field(default_factory=dict)


class Maker:
    def __init__(self, seed: int, data: bytes, idle: float = 0.0):
        """``idle``: how often every region of a file is on no track, over what chance gives."""
        self.rng, self.data, self.idle = random.Random(seed), data, idle
        self.pairs = sorted(r.record_key for r in read_audio_regions(data))
        self.slots = sorted({slot for slot, _piece in self.pairs})
        self.made = 0

    def _file(self, path: Path) -> int:
        self.made += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\0" * self.made)                 # no two files of a run are the same size
        return self.made

    def _no_file(self, path: Path) -> None:
        """Something at ``path`` that is no file: a folder of that name, a broken link, a link to itself, a link to a folder, or nothing."""
        path.parent.mkdir(parents=True, exist_ok=True)
        what = self.rng.choice(("nothing", "folder", "broken", "loop", "to a folder"))
        if what == "folder":
            path.mkdir()
        elif what != "nothing":
            path.symlink_to({"broken": path.parent / "not there.wav", "loop": path, "to a folder": path.parent}[what])

    def _spelled(self, name: str) -> str:
        """``name`` as a disk that ignores letter case and Unicode form may hold it."""
        forms = [name, unicodedata.normalize("NFD", name), unicodedata.normalize("NFC", name)]
        if "ß" not in name:
            forms += [name.upper(), name.lower()]
        return self.rng.choice(forms)

    def thing(self, root: Path, name: str, spare: set[Path]) -> Thing:
        """Put the file ``name`` on disk, and round it what the search has to pass by."""
        rng, media, beside = self.rng, root / "Song.logicx/Media", root / "Audio Files"
        own, gone, away = media / "Audio Files", str(root / "Gone/Audio Files"), root / f"Elsewhere {self.made}"
        kind = rng.choice(KINDS)
        rel = {"named in media": "Recordings", "named beside": "Audio Files/Older"}.get(kind)
        spelled = self._spelled(name) if kind == "deeper" else name    # at the top of the folders such a file is listed twice
        first = [own / name, beside / name]                 # looked at in this order, then deeper, then a full path
        at = {"media": own / name, "beside": beside / name, "named in media": media / "Recordings" / name,
              "named beside": beside / "Older" / name, "deeper": rng.choice((own, beside)) / "Deep/Deeper" / spelled,
              "elsewhere": away / name, "missing": None}[kind]
        for place in {"beside": first[:1], "deeper": first, "elsewhere": first, "missing": [*first, away / name]}.get(kind, []):
            self._no_file(place)
        home = f"~/{away.name}"                             # the case's own folder is the home folder
        thing = Thing(name, kind, [rel] if rel else [str(away), f"{away}/", f"{away}/../{away.name}", home, f"{home}/"] if kind == "elsewhere"
                      else ["Audio Files", "", gone, "~/Gone/Audio Files", str(away), home, "Audio Files/Gone"])
        if at is None:
            return thing
        if rng.random() < 0.2:                              # the place holds a link to the file
            thing.path, thing.outside = root / f"Kept/{self.made}.wav", True
            at.parent.mkdir(parents=True, exist_ok=True)
            at.symlink_to(thing.path)
        else:
            thing.path, thing.outside = at, kind in ("named in media", "elsewhere")
        thing.size = self._file(thing.path)
        later = {"media": [beside / name, own / "Deep" / name], "beside": [own / "Deep" / name], "named in media": [own / name, beside / name],
                 "named beside": [own / name]}.get(kind, [])
        for place in [p for p in later if rng.random() < 0.3]:    # the same name again, where the search never gets to
            self._file(place)
            spare.add(place)
        if kind != "elsewhere" and rng.random() < 0.3:
            self._file(away / name)
        return thing

    def _alternative(self) -> tuple[bytes, dict[int, list[tuple[str, str | None, bool]]]]:
        """A ProjectData, and by file slot the regions it holds: ``(state, track, muted)``, the track None where its name cannot be read."""
        rng = self.rng
        named = set(rng.sample(self.slots, rng.randint(1, FILES)))
        where = {pair: rng.choice(("track", "lane", "lane", "hidden", "nowhere", "nowhere")) for pair in self.pairs if pair[0] in named}
        favourite = {slot: rng.choice((None, None, "nowhere", "hidden", "lane")) for slot in named}
        if self.idle:
            favourite |= {slot: "nowhere" for slot in named if rng.random() < self.idle}
        where = {pair: favourite[pair[0]] or place for pair, place in where.items()}
        muted = {pair for pair in where if rng.random() < 0.4}
        tracks = {r.record_key: r.track for r in read_audio_regions(self.data)}
        holds: dict[int, list] = {slot: [] for slot in named}
        for pair, place in where.items():
            if place in ("track", "hidden"):
                holds[pair[0]].append(("played" if place == "track" else "hidden", tracks[pair], pair in muted))
        folders = [dict(track=rng.choice(TRACKS), lanes=[[] for _ in range(rng.randint(1, 4))], plays=rng.choice((1, 1, 2, 3, 9)),
                        start=BAR_ONE + 960 * rng.randint(0, 40), name=rng.choice(("Takes", "Prises é"))) for _ in range(rng.randint(1, 2))]
        for pair in [p for p, place in where.items() if place == "lane"]:
            folder = rng.choice(folders)
            lane = rng.randrange(len(folder["lanes"]))
            folder["lanes"][lane].append((*pair, 960 * rng.randint(0, 9)))
            holds[pair[0]].append(("played" if lane + 1 == folder["plays"] else "take", folder["track"], False))
        data = self.data
        for folder in folders:                              # a lane takes its regions off the tracks as it goes in
            data = with_take_folder(data, **folder)
        off = {p for p, place in where.items() if place == "nowhere"}
        data = placed(data, off, muted, {p for p, place in where.items() if place == "hidden"}, set(self.slots) - named)
        if rng.random() < 0.3:
            data = unnamed(data, TRACKS[2])
            holds = {slot: [(state, None if track == TRACKS[2] else track, mute) for state, track, mute in on] for slot, on in holds.items()}
        return data, holds

    def case(self, root: Path) -> Case:
        rng, spare = self.rng, set()
        things = [self.thing(root, name, spare) for name in rng.sample(NAMES, FILES)]
        case = Case(root / "Song.logicx", root / "Song.logicx", things, spare=spare)
        alternatives = []
        for n in range(rng.choice((1, 1, 2, 3))):
            data, holds = self._alternative()
            made = {slot: rng.choice((0, 0, 1, 2)) for slot in holds}
            for slot in (s for s, how in made.items() if how == 1):    # a downmix: Logic uses it, wherever its regions are
                holds[slot].append(("hidden", "", False))
            files = {}
            for slot, regions in holds.items():             # two slots of an alternative may be one file
                thing = rng.choice(things)
                folder, size = rng.choice(thing.folders), rng.randint(1, 10 ** 9)
                files[slot] = (thing.name, folder, size)
                key = things.index(thing) if thing.path else (things.index(thing), folder)
                case.uses.setdefault(key, {}).setdefault(f"{n:03d}", []).extend(regions)
                case.sizes.setdefault(key, []).append(size)
            alternatives.append(recorded_as(data, files, made))
        used = {k for k in case.uses if isinstance(k, int)}
        own = (root / "Song.logicx/Media/Audio Files", root / "Audio Files")
        for i, t in enumerate(things):                      # on disk, and no alternative names it: a link counts where it lies
            if i not in used and t.path and t.kind in ("media", "beside", "named beside", "deeper"):
                spare.add(next(p for f in own for p in f.rglob("*") if p.is_file() and p.resolve() == t.path.resolve()) if t.outside else t.path)
        for name in rng.sample(("spare.wav", "Older/old.aif", "Deep/spare.wav"), rng.randint(0, 3)):
            place = rng.choice(own) / name
            self._file(place)
            spare.add(place)
        self._file(rng.choice(own) / ".DS_Store")
        song(root, *alternatives, key=THREE)
        if rng.random() < 0.3:
            case.given = root / "links/Another name.logicx"
            case.given.parent.mkdir()
            case.given.symlink_to(case.bundle)
        return case


def use(regions: list[tuple[str, str, bool]]) -> tuple:
    """What ``regions`` come to: the strongest state, how many are in it, their tracks, and whether all that play are muted."""
    state = next((s for s in STATES if any(r[0] == s for r in regions)), "unplayed")
    on = [r for r in regions if r[0] == state] if state in ("played", "take") else []
    return state, len(on), sorted({track for _s, track, _m in on}, key=str), state == "played" and all(m for _s, _t, m in on)
