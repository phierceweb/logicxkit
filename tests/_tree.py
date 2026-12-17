"""What a folder holds, to compare before and after a run."""

from __future__ import annotations

from pathlib import Path


def tree(root: Path) -> dict[str, tuple[int, bytes] | None]:
    """Every file under ``root``, hidden ones too, with the time it was last written and its bytes; a folder
    maps to None."""
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes()) if p.is_file() else None
            for p in sorted(root.rglob("*"))}


def changed(before: dict, after: dict) -> list[str]:
    """The names two `tree`s do not hold alike. `assertEqual` on the trees themselves spends minutes on a diff of the
    files' bytes when it fails."""
    return sorted(name for name in before.keys() | after.keys() if before.get(name, ...) != after.get(name, ...))
