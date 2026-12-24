"""A project on disk with the audio a test chose inside or beside its bundle: the input of `logic files`."""

from __future__ import annotations

import shutil
from pathlib import Path

import _goldens
from _takes import without_regions

from logicxkit.logic.services.arrange.environment import ENV_TAG
from logicxkit.logic.services.regions.audio_regions import (
    FILE_TAG, FORMAT_AT, PATH_AT, files_by_slot, magic_at, read_audio_regions,
)
from logicxkit.logic.services.stream.recbuild import slot_of
from logicxkit.logic.services.stream.stream import HEADER, project_records, reassemble
from logicxkit.logicx import project_data

THREE = "audio-three-regions-logic"                        # v030-tone.wav on Audio 2, v030-tone_1.wav and v030-tone2.wav on Audio 3
TONE, TONE_1, TONE2 = "v030-tone.wav", "v030-tone_1.wav", "v030-tone2.wav"
FOLDER_SIZE = FORMAT_AT - PATH_AT - 62                     # the path's 256-byte buffer


def recorded_in(data: bytes, folder: str) -> bytes:
    """``data`` with every file record naming ``folder`` as the file's place."""
    out = []
    for r in project_records(data):
        raw = bytearray(r.raw)
        if r.tag == FILE_TAG:
            at = HEADER + magic_at(r.raw[HEADER:]) + PATH_AT
            raw[at:at + FOLDER_SIZE] = folder.encode().ljust(FOLDER_SIZE, b"\0")
        out.append(bytes(raw))
    return reassemble(data, out)


def slots(data: bytes) -> dict[str, int]:
    return {f.name: slot for slot, f in files_by_slot(project_records(data)).items()}


def downmixed(data: bytes, *names: str) -> bytes:
    """``data`` with the records of those files marked as Smart Tempo's downmix of a multitrack set."""
    marked, out = {slots(data)[name] for name in names}, []
    for r in project_records(data):
        raw = bytearray(r.raw)
        if r.tag == FILE_TAG and slot_of(r.raw) in marked:
            raw[HEADER + magic_at(r.raw[HEADER:]) + 395] = 1
        out.append(bytes(raw))
    return reassemble(data, out)


def unnamed(data: bytes, track: str) -> bytes:
    """``data`` with a name this tool cannot read on the object of ``track``, as every track of a save older than 12.3.1 has."""
    return reassemble(data, [r.raw.replace(track.encode(), b"\xff" * len(track)) if r.tag == ENV_TAG else r.raw for r in project_records(data)])


def off_the_tracks(data: bytes, *names: str) -> bytes:
    """``data`` with every region that plays one of those files taken off the tracks, the records kept."""
    return without_regions(data, {r.record_key for r in read_audio_regions(data) if r.file.name in names})


def save(key: str = THREE, folder: str = "Audio Files") -> bytes:
    return recorded_in(project_data(_goldens.path(key)), folder)


def on_disk(folder: Path, files: dict[str, int]) -> None:
    for name, size in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"\0" * size)


def song(root: Path, *alternatives: bytes, inside: dict[str, int] | None = None, beside: dict[str, int] | None = None,
         key: str = THREE) -> Path:
    """``root/Song.logicx`` with an alternative per ProjectData, 000 first; ``inside`` and ``beside`` are the files, name to
    size, in its `Media/Audio Files` and in the `Audio Files` next to it."""
    bundle = root / "Song.logicx"
    for n, data in enumerate(alternatives):
        shutil.copytree(_goldens.path(key) / "Alternatives/000", bundle / f"Alternatives/{n:03d}")
        (bundle / f"Alternatives/{n:03d}/ProjectData").write_bytes(data)
    shutil.copytree(_goldens.path(key) / "Resources", bundle / "Resources")
    on_disk(bundle / "Media/Audio Files", inside or {})
    if beside is not None:
        on_disk(root / "Audio Files", beside)
    return bundle
