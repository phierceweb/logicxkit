"""The take folders a `takes` run is about: a track's, or the project's."""

from __future__ import annotations

from pathlib import Path

from ._edit import CommandError, written_alternatives
from .services.arrange.project_copy import find_project
from .services.arrange.stacks import read_tracks
from .services.arrange.trackname import objects_named
from .services.project.project import project_metadata
from .services.regions.take_folders import TakeFolder, read_take_folders


def folders_named(data: bytes, count: int | None, track: str | None) -> tuple[list[TakeFolder], bool]:
    """The take folders of ``track``, or all of them, and whether the project has a track of that name."""
    folders = read_take_folders(data, count)
    if not track:
        return folders, True
    objects = objects_named(read_tracks(data, count), track)
    return [f for f in folders if f.object_id in objects], bool(objects)


def require_folders(args, verb: str) -> None:
    """Refuse, before a copy is made, a run that ``verb`` has no take folder for in any alternative."""
    project = find_project(Path(args.project))
    found = [folders_named(f.read_bytes(), project_metadata(project, f.parent.name).get("tracks"), args.track)
             for f in written_alternatives(project)]
    if not any(has for _folders, has in found):
        raise CommandError(f"no track named {args.track!r}")
    if not any(folders for folders, _has in found):
        raise CommandError(f"no take folder {f'on {args.track!r}' if args.track else 'in this project'}; nothing to {verb}")
