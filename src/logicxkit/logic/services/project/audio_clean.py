"""The copy of a project without the audio nothing uses, as Logic's File > Project Management > Clean Up leaves the open
project: which files go, planned over the source, and what goes from the copy once its alternatives are written.

A file goes when every alternative that names it leaves it unplayed (`audio_files.py`) and it is on disk: its records from
each alternative (`regions/audio_remove.py`), its name from the two lists of `MetaData.plist`, and the file from the copy.
Two names can lead to one file, so what stays is held by the file itself, never by its name. The copy's
`Project File Backups` go too, as Clean Up deletes them with the files they name.
"""

from __future__ import annotations

import plistlib
import shutil
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from pw_foundation.utils.io import atomic_write_bytes

from .audio_files import UNPLAYED, SongFile, same_name, song_files, unlisted_files

LISTS = ("AudioFiles", "UnusedAudioFiles")
BACKUPS = "Project File Backups"


@dataclass(frozen=True)
class Leftovers:
    """What a clean copy leaves out, and the unplayed files that stay."""
    root: Path                                     # the folder copied, in full
    files: tuple[SongFile, ...]                    # record and file
    records: tuple[SongFile, ...]                  # the record alone: the file is outside the project's audio folders
    kept: tuple[tuple[SongFile, str], ...]         # neither, and why
    missing: tuple[SongFile, ...]                  # not on disk in the source, played or not
    unlisted: tuple[Path, ...]                     # files no alternative names
    stay: frozenset[str]                           # the names of the files that stay

    def __bool__(self) -> bool:
        return bool(self.files or self.records or self.unlisted)

    def slots(self, alternative: str) -> set[int]:
        return {slot for f in (*self.files, *self.records) for slot in f.slots.get(alternative, ())}


def _identity(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino


def leftovers(bundle: Path, root: Path, *, stale: Collection[str] = (), unlisted: bool = False) -> Leftovers:
    """What a clean copy of ``root``, the folder copied for ``bundle``, leaves out. ``stale``: the alternatives the write
    leaves as they are. ``unlisted`` takes the files no alternative names too, but not one of a name the song keeps."""
    bundle, root = bundle.resolve(), root.resolve()
    other = next((p for p in sorted(root.rglob("*.logicx")) if p.is_dir() and p.resolve() != bundle), None)
    if other is not None:
        raise ValueError(f"{other.name} is in the folder {root.name!r} too, and may play a file {bundle.name} does not; "
                         "copy the song and its audio to a folder of its own first")
    found = song_files(bundle)
    going, stays = [], {}
    kept: list[tuple[SongFile, str]] = []
    for f in (f for f in found if f.path):
        left = next((name for name in f.uses if name in stale), None)
        if f.state == UNPLAYED and left is None:
            going.append(f)
            continue
        stays[_identity(f.path)] = f.name
        if f.state == UNPLAYED:
            kept.append((f, f"alternative {left}, left as an earlier Logic saved it, names it"))
    files, records = [], []
    for f in going:
        if _identity(f.path) in stays:
            kept.append((f, f"it is one file with {stays[_identity(f.path)]!r}"))
        else:
            (records if f.outside or not f.path.is_relative_to(root) else files).append(f)
    leaving = {id(f) for f in (*files, *records)}
    stay = frozenset(same_name(f.name) for f in found if id(f) not in leaving)
    spare = [p for p in unlisted_files(bundle, found) if p == p.resolve() and p.is_relative_to(root) and
             same_name(p.name) not in stay and _identity(p) not in stays] if unlisted else []
    return Leftovers(root, tuple(files), tuple(records), tuple(kept), tuple(f for f in found if f.path is None), tuple(spare), stay)


def _without_names(plist: Path, names: Collection[str]) -> None:
    """The two audio lists of a `MetaData.plist` without the entries of the files of ``names``."""
    held = plistlib.loads(plist.read_bytes())
    for key in LISTS:
        if key in held:
            held[key] = [entry for entry in held[key] if same_name(Path(entry).name) not in names]
    atomic_write_bytes(plist, plistlib.dumps(held))


def clean_copy(left: Leftovers, dest_root: Path, dest: Path, *, stale: Collection[str] = ()) -> None:
    """The files of ``left``, their names and the backups removed from the copy ``dest`` in ``dest_root``, whose alternatives
    are written. Each file is found at its real place under the folder copied, and one a link leads to is refused; then the
    copy is read, and a file it no longer finds is refused."""
    dest_root = dest_root.resolve()
    targets = [dest_root / path.relative_to(left.root) for path in dict.fromkeys((*(f.path for f in left.files), *left.unlisted))]
    linked = next((t for t in targets if t != t.resolve()), None)
    if linked is not None:
        raise ValueError(f"{linked} leads to another place")
    for target in targets:
        target.unlink()
    gone = {same_name(f.name) for f in (*left.files, *left.records)} - left.stay
    for folder in sorted(p.parent for p in dest.glob("Alternatives/*/ProjectData")):
        if folder.name not in stale and (folder / "MetaData.plist").exists():
            _without_names(folder / "MetaData.plist", gone)
    for backups in sorted(dest.glob(f"Alternatives/*/{BACKUPS}")):
        backups.unlink() if backups.is_symlink() else shutil.rmtree(backups)
    before = {(f.name, f.folder) for f in left.missing}
    lost = next((f.name for f in song_files(dest) if f.path is None and (f.name, f.folder) not in before), None)
    if lost is not None:
        raise ValueError(f"the copy does not hold {lost!r}, which the song names")
