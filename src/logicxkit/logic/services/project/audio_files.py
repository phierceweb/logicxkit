"""The audio files a project names: what uses each one, in every alternative, and where it is on disk.

A use is read from the entries (`regions/audio_regions.py`), never from the file record's own count of regions, which
goes on counting those taken off the tracks. Strongest first:

    played     a region on a track plays it, or the lane of a take folder that plays (`regions/take_folders.py`)
    take       only the other lanes of a take folder hold it
    hidden     only an entry of another sequence names it, or it is Smart Tempo's own downmix of a multitrack set. Logic
               keeps the regions of a track alternative that is not showing in a sequence named `Track Alternatives`
               (`regions-b29-underneath-moved-bar-2-logic`)
    unplayed   none of these. Logic writes the same split into a save's `MetaData.plist`, `AudioFiles` and
               `UnusedAudioFiles`, for the files that are on disk as it saves
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ..regions.audio_regions import AudioFile, audio_entry_pairs, downmix_slots, files_by_slot, read_audio_regions
from ..regions.take_folders import read_take_folders
from ..stream.stream import project_records
from .project import project_metadata

PLAYED, TAKE, HIDDEN, UNPLAYED = STATES = ("played", "take", "hidden", "unplayed")


@dataclass(frozen=True)
class Use:
    """What one alternative does with a file."""
    state: str
    regions: int = 0                     # how many play it, or hold it in a take folder
    tracks: tuple[str, ...] = ()         # the tracks they are on
    muted: bool = False                  # every region that plays it is muted


@dataclass(frozen=True)
class SongFile:
    name: str
    folder: str                          # as its record has it
    path: Path | None                    # None when it is not on disk
    size: int                            # bytes on disk; its record's when it is not there
    uses: dict[str, Use]                 # by alternative, those that name it
    outside: bool = False                # it is on disk, and not in the project's own audio folders
    slots: dict[str, tuple[int, ...]] = field(default_factory=dict)      # by alternative, the slots of its records

    @property
    def state(self) -> str:
        """Its strongest use in any alternative."""
        return min((use.state for use in self.uses.values()), key=STATES.index)


def natural(name: str) -> list:
    """A sort key with the numbers in a name compared as numbers: `Bass#10` after `Bass#9`."""
    return [int(part) if n % 2 else part for n, part in enumerate(re.split(r"(\d+)", name))]


def audio_folders(bundle: Path) -> list[Path]:
    """Where Logic keeps a project's own recordings: in the bundle's Media, or beside the bundle."""
    return [bundle / "Media" / "Audio Files", bundle.parent / "Audio Files"]


def same_name(name: str) -> str:
    """``name`` as a disk that ignores letter case and Unicode form compares it."""
    return unicodedata.normalize("NFC", name).casefold()


def _own_files(bundle: Path) -> list[Path]:
    """Every file in the project's audio folders, those beside the bundle itself when ``bundle`` is a link to it."""
    return [p for folder in audio_folders(bundle.resolve()) for p in sorted(folder.rglob("*"))
            if p.is_file() and not p.name.startswith(".")]


def _find(file: AudioFile, bundle: Path, own: dict[str, Path]) -> Path | None:
    """The place its record names inside the project, the project's audio folders, then a full path the record names,
    `~/…` when it is under the home folder: a copy's records still name the bundle it was copied from."""
    folder, bundle = Path(os.path.expanduser(file.folder)), bundle.resolve()
    named = [] if folder.is_absolute() else [bundle / "Media" / folder, bundle.parent / folder]
    here = next((p for f in (*named, *audio_folders(bundle)) if (p := f / file.name).is_file()), None) or own.get(same_name(file.name))
    if here is None and folder.is_absolute() and (folder / file.name).is_file():
        here = folder / file.name
    return here and here.resolve()


def _uses(data: bytes, track_count: int | None) -> list[tuple[AudioFile, int, Use]]:
    """Each file record with its slot and what the alternative does with it."""
    records = project_records(data)
    playing, holding = read_audio_regions(data, track_count), []
    for f in read_take_folders(data, track_count):
        for lane in f.lanes:
            (playing if lane is f.playing else holding).extend(lane.regions)
    named = {slot for slot, _piece in audio_entry_pairs(records)} | downmix_slots(records)
    out = []
    for slot, file in files_by_slot(records).items():
        plays, holds = ([r for r in regions if r.file_slot == slot] for regions in (playing, holding))
        on = plays or holds
        tracks = tuple(dict.fromkeys(r.track for r in on))
        if on:
            out.append((file, slot, Use(PLAYED if plays else TAKE, len(on), tracks, bool(plays) and all(r.muted for r in plays))))
        else:
            out.append((file, slot, Use(HIDDEN if slot in named else UNPLAYED)))
    return out


def _both(a: Use | None, b: Use) -> Use:
    """Two records of one file in one alternative."""
    if a is None or a.state != b.state:
        return b if a is None else min(a, b, key=lambda use: STATES.index(use.state))
    return Use(a.state, a.regions + b.regions, tuple(dict.fromkeys(a.tracks + b.tracks)), a.muted and b.muted)


def song_files(bundle: Path) -> list[SongFile]:
    """Every audio file an alternative names, by name: records that lead to one file on disk are one."""
    own = {same_name(p.name): p for p in reversed(_own_files(bundle))}
    folders = [folder.resolve() for folder in audio_folders(bundle.resolve())]
    found: dict[object, tuple[AudioFile, Path | None, dict[str, Use], dict[str, tuple[int, ...]]]] = {}
    for data_file in sorted(bundle.glob("Alternatives/*/ProjectData")):
        alternative = data_file.parent.name
        for file, slot, use in _uses(data_file.read_bytes(), project_metadata(bundle, alternative).get("tracks")):
            path = _find(file, bundle, own)
            _file, _path, uses, slots = found.setdefault(path or (file.folder, same_name(file.name)), (file, path, {}, {}))
            uses[alternative] = _both(uses.get(alternative), use)
            slots[alternative] = (*slots.get(alternative, ()), slot)
    return sorted((SongFile(file.name, file.folder, path, path.stat().st_size if path else file.size, uses,
                            path is not None and not any(path.is_relative_to(folder) for folder in folders), slots)
                   for file, path, uses, slots in found.values()), key=lambda f: natural(Path(f.name).stem))


def unlisted_files(bundle: Path, files: Iterable[SongFile]) -> list[Path]:
    """The files in the project's audio folders that no alternative names."""
    listed = {f.path for f in files}
    return [p for p in _own_files(bundle) if p.resolve() not in listed]
