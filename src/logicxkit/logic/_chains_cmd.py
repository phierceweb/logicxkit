"""`chains`: put the tracking chains on a project's channels. Writes a copy; `--plan` prints.

Split from `cli.py` for size. The plan path reads the source and writes nothing, so a run on an
already-dialled song can be inspected before it replaces anything.
"""

from __future__ import annotations

from pathlib import Path

from pw_foundation.exceptions import PreconditionError
from pw_foundation.utils.io import atomic_write_bytes

from .services.mixer.chain_checks import describe_duplicates, duplicate_chain_slots, verify_channel_values, verify_strip_values
from .services.mixer.chain_donors import base_donors, load_extra_donors
from .services.mixer.chains import chain_plan, load_chain_config, width_plan
from ._edit import copying, plan_alternatives
from .services.mixer.chain_report import chain_changes
from .services.mixer.donors import load_donor_library
from .services.mixer.channel_width import widen_channels
from .services.mixer.insert import insert_slots
from .services.mixer.slot_width import MONO, STEREO
from .services.stream.stream import project_records
from .services.stream.integrity import regressions
from .services.arrange.project_copy import find_project, left_line

_REPORT_LABELS = (("unmatched", "no chain configured"),
                  ("missing_from_project", "configured but absent here"),
                  ("degraded", "wanted a plugin with no donor"),
                  ("older_layout", "older plug-in layout, trailing floats from the donor"),
                  ("shape_mismatch", "CHAIN DIFFERS FROM ITS SOURCE STRIP"))


def _prepare(data: bytes, cfg: dict, library: Path) -> dict:
    """Everything up to the write: widen, pick donors, plan, patch, read back."""
    original = data
    want = width_plan(data, cfg)
    data, changed = widen_channels(data, want)
    widened = [o for o in changed if want.get(o) == STEREO]
    narrowed = [o for o in changed if want.get(o) == MONO]
    version = next((r.ver for r in project_records(data) if r.tag == b"UCuA"), None)
    eq_donor, comp_donor, from_library = base_donors(data, version, library)
    extra, derived = load_extra_donors(cfg, version, library)
    plan, report = chain_plan(data, cfg, eq_donor, comp_donor,
                              env_donor=extra.get("enveloper", (None, None))[0], extra=extra)

    patched = insert_slots(data, plan)
    dupes = duplicate_chain_slots(patched, plan)
    if dupes:
        drop: dict[int, set[int]] = {}
        for owner, key, _type_id in dupes:
            drop.setdefault(owner, set()).add(key)
        patched = insert_slots(data, plan, drop=drop)
    return {
        "original": original, "data": data, "patched": patched, "plan": plan, "report": report,
        "changes": chain_changes(data, plan), "widened": widened, "narrowed": narrowed, "version": version,
        "eq": eq_donor, "comp": comp_donor, "from_library": from_library,
        "derived": derived, "missing": [n for n in (cfg.get("donors") or {}) if n not in extra],
        "dupes": describe_duplicates(patched, dupes),
        "drift": verify_strip_values(patched, cfg) + verify_channel_values(patched, cfg, extra)
        + describe_duplicates(patched, duplicate_chain_slots(patched, plan)),
    }


def _print_context(p: dict, library: Path) -> None:
    if p["widened"]:
        print(f"  widened to stereo: {len(p['widened'])} channel(s)")
    if p["narrowed"]:
        print(f"  narrowed to mono: {len(p['narrowed'])} channel(s)")
    print(f"  class v{p['version']} · library {len(load_donor_library(library))} donor(s) · "
          f"EQ {'ok' if p['eq'] else 'MISSING'} · Comp {'ok' if p['comp'] else 'MISSING'}")
    if p["from_library"]:
        print(f"  donor library supplied: {', '.join(p['from_library'])} (absent from this project)")
    if p["missing"]:
        print(f"  no donor at v{p['version']}: {', '.join(p['missing'])}")
    if p["derived"]:
        print(f"  ⚠️  DERIVED v{p['version']} donor(s) — never observed at this version, "
              f"open in Logic to confirm: {', '.join(sorted(p['derived']))}")
    for key, label in _REPORT_LABELS:
        if p["report"][key]:
            print(f"    {label}: {', '.join(p['report'][key])}")
    for line in p["dupes"]:
        print(f"    dropped: {line}")


def _print_changes(changes: list) -> int:
    """The chains that would go on, and what they would take off. -> channels being replaced."""
    losing = [c for c in changes if c.replaced]
    for change in changes:
        print("    " + change.line())
    if losing:
        print(f"\n  ⚠️  {len(losing)} channel(s) already carry a chain that would be REPLACED:")
        for c in losing:
            print(f"       {c.ref:26s} loses {' -> '.join(c.replaced)}")
        print("      The input is never written; this is what the copy loses.")
    return len(losing)


def _apply_chains(dest: Path, cfg, library: Path, *, strict: bool, left: dict[str, int]) -> tuple[int, bool]:
    """Patch every alternative in the copy -> the slots put on, and whether any alternative changed (a chain may
    set a channel's width alone). Raises before or after any write — a refusal or any
    ValueError from planning — and the caller discards the whole copy, so no half-patched bundle
    is left."""
    total, changed = 0, False
    for data_file in sorted(dest.glob("Alternatives/*/ProjectData")):
        if data_file.parent.name in left:
            continue
        p = _prepare(data_file.read_bytes(), cfg, library)
        _print_context(p, library)
        _print_changes(p["changes"])
        if p["drift"]:
            raise PreconditionError("refusing to write: the patched project read back wrong:\n  "
                                    + "\n  ".join(p["drift"]))
        if strict and p["report"]["shape_mismatch"]:
            raise PreconditionError(
                "refusing to write (--strict): a chain differs from its source strip:\n  "
                + "\n  ".join(p["report"]["shape_mismatch"]))
        broke = regressions(p["original"], p["patched"])
        if broke:
            raise PreconditionError(
                "refusing to write: the chain edit broke structure the input had right:\n  "
                + "\n  ".join(broke))
        atomic_write_bytes(data_file, p["patched"])
        if data_file.read_bytes() != p["patched"]:
            raise PreconditionError(f"{data_file.parent.name}: the bytes on disk are not the "
                                    "bytes that passed the gate")
        applied = sum(len(v) for v in p["plan"].values())
        total += applied
        changed = changed or p["patched"] != p["original"]
        print(f"  {data_file.parent.name}: {len(p['plan'])} channel(s), {applied} slot(s); "
              f"{len(p['data'])} -> {len(p['patched'])} bytes")
    return total, changed


def _verify(args, cfg: dict) -> int:
    """Open the WRITTEN bundle in Logic, read each chained channel's Controls views and compare
    them with what the tables decode from its bytes. Read-only: Logic saves nothing."""
    from .orchestrators.chains_verify import default_tracks, verify, verify_problem
    from .services.mixer.binding import channels
    from .services.mixer.chains import channel_references

    problem = verify_problem()
    if problem:
        raise PreconditionError(f"--verify cannot run here: {problem}")
    bundle = find_project(Path(args.project))
    data = next(iter(sorted(bundle.glob("Alternatives/*/ProjectData")))).read_bytes()
    labels = {o: c.label for o, c in channels(data).items()}
    by_reference = {labels[o] for o, ref in channel_references(data).items() if ref in cfg["chains"] and o in labels}
    by_name = {key for key in cfg["chains"] if not key.endswith(".cst")}     # a chain keyed by a channel's name
    tracks = getattr(args, "track", None) or default_tracks(data, by_reference | by_name)
    if not tracks:
        raise PreconditionError("no channel of the bundle carries a reference the config chains; name one with --track")
    print(f"verify : {bundle}\n  tracks: {', '.join(tracks)}\n")
    verdict = verify(bundle, tracks)
    if verdict.problem:
        raise PreconditionError(verdict.problem)
    for line in verdict.lines:
        print("  " + line)
    print("\n" + ("Logic's Controls views match the file." if verdict.matched
                   else f"{verdict.differences} difference(s) between the file and what Logic shows."))
    return 0 if verdict.matched else 1


def cmd_chains(args) -> int:
    if getattr(args, "verify", False):
        return _verify(args, load_chain_config(Path(args.config)))
    if not args.plan and not args.out:
        print("  --out is required unless you pass --plan")
        return 2
    cfg = load_chain_config(Path(args.config))
    from ..utils.data import data_dirs
    library = [Path(args.library)] if args.library else data_dirs("donors")

    if args.plan:
        project = find_project(Path(args.project))
        print(f"in  : {project}\n")
        losing = 0
        for data_file in plan_alternatives(project):
            p = _prepare(data_file.read_bytes(), cfg, library)
            _print_context(p, library)
            losing += _print_changes(p["changes"])
            if p["drift"]:
                print("\n  would REFUSE — the patched project reads back wrong:")
                for line in p["drift"]:
                    print(f"    {line}")
        print(f"\n{'Nothing would be replaced.' if not losing else str(losing) + ' channel(s) would lose a chain.'}")
        return 0

    with copying(Path(args.project), Path(args.out)) as copied:
        print(f"in  : {copied['source']}\nout : {copied['dest']}\n")
        for name, word in copied["left"].items():
            print(f"  {left_line(name, word)}")
        total, changed = _apply_chains(copied["dest"], cfg, library, strict=args.strict, left=copied["left"])
        copied["unchanged"] = not total and not changed
    if not total:
        print("\nNOTHING APPLIED — check the config's reference names against `logic project`.")
        return 1
    print(f"\nApplied {total} plugin slot(s).")
    return 0


def register(sub) -> None:
    ap = sub.add_parser("chains", help="apply native tracking chains to a project copy")
    ap.add_argument("project", help="the ORIGINAL project (read for donors + layout)")
    ap.add_argument("--out", help="directory holding the copy to modify")
    ap.add_argument("--config", required=True, help="JSON chain config")
    ap.add_argument("--library", default=None, help="donor library directory (default: the data root's donors/)")
    ap.add_argument("--plan", action="store_true", help="print what would change and stop")
    ap.add_argument("--strict", action="store_true",
                    help="refuse when a chain differs from its source strip")
    ap.add_argument("--verify", action="store_true",
                    help="PROJECT is a written copy: open it in Logic Pro, read each chained channel's "
                         "Controls views and compare them with the file (macOS, a checkout's tools/driver)")
    ap.add_argument("--track", action="append", help="with --verify: a track to read instead of the chained channels")
    ap.set_defaults(func=cmd_chains)
