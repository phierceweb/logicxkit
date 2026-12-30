"""`--set` and `--translate` for `add-plugin` and `replace-plugin`: the values dialled into a
donor on the way in, the old slot's settings carried through the family vocabulary, and the
slot's automation lanes carried after them."""

from __future__ import annotations

import re


def repeated_name(names: list[str]) -> str | None:
    """The message for two ``--set`` names that spell one row (case, spaces and underscores
    aside: ``Make Up`` and ``make_up``), or None."""
    seen: dict[str, str] = {}
    for name in names:
        key = re.sub(r"[\s_]+", "", name).lower()
        if key in seen:
            return f"  --set names one row twice: {seen[key]!r} and {name!r}; give it once"
        seen[key] = name
    return None


def set_specs(specs: list[str] | None) -> dict[str, str]:
    """``NAME=VALUE`` pairs from ``--set``."""
    out = {}
    for spec in specs or []:
        name, sep, value = spec.partition("=")
        if not sep or not name.strip():
            raise SystemExit(f"  --set takes NAME=VALUE, e.g. 'Threshold=-18'; got {spec!r}")
        if twice := repeated_name([*out, name.strip()]):
            raise SystemExit(twice)
        out[name.strip()] = value.strip()
    return out


def dialled(donor, settings: dict[str, str], raw: bytes | None = None):
    """``--set`` applied: band specs (``band N=…``) and a third-party's items through its map into
    the donor's payload; one of Logic's own keeps its table names for `add_plugin` to dial ->
    ``(raw, values for the table, notes)``."""
    from .services.stream.stream import HEADER
    from .services.translate.translate import load_maps, map_for
    from .services.translate.translate_write import apply_band_specs, split_specs, write_settings
    raw = donor.raw if raw is None else raw
    if not settings:
        return raw, None, []
    bands, values = split_specs(settings)
    if donor.type_id is not None and not bands:
        values, notes = gridded(raw[HEADER:], values)
        return raw, values, notes
    m = map_for(raw[HEADER:], load_maps())
    if m is None:
        raise LookupError(f"{donor.label} has no translation map; `--set` on a third-party (and `band N=` on any "
                          "EQ) needs one (data/translate)")
    payload, notes = raw[HEADER:], []
    if bands:
        payload, more = apply_band_specs(payload, m, bands)
        notes += more
    if values and donor.type_id is None:
        payload, more = write_settings(payload, m, values)
        notes += more
        values = None
    return raw[:HEADER] + payload, values or None, notes


def gridded(payload: bytes, values: dict[str, str]) -> tuple[dict, list[str]]:
    """Table-name values for one of Logic's own as its sliders keep them: held to a measured
    slider's ends with a note, then where `snap` lands them — what `settings --set` writes. A
    parameter no map measures goes as given here; `set_by_name` holds it to its table range, where
    the table carries one."""
    from .services.mixer.slider import grid_value
    from .services.translate.translate import load_maps, map_for
    m = map_for(payload, load_maps())
    if m is None:
        return values, []
    out, notes = {}, []
    for name, raw in values.items():
        param = next((k for k in m.raw.get("automation", {}) if k.lower() == name.lower()), name)   # the table's spelling
        try:
            value = float(raw)
        except ValueError:
            out[name] = raw                                       # a choice by name
            continue
        out[name], outside = grid_value(m, param, value)
        if outside:
            notes.append(f"{name} {value:g}: {m.plugin}'s slider runs {outside[0]:g}..{outside[1]:g}; set to {out[name]:g}")
    return out, notes


def translation(data, owner: int, at: int, donor, source=None):
    """The old slot's settings carried into ``donor`` through the family vocabulary (through
    ``source``, one of the old plug-in's maps, when given), with the old slot's side chain riding
    along; refused when either plug-in has no map."""
    from .services.stream.stream import HEADER
    from .services.mixer.transplant import slot_at
    record = slot_at(data, owner, at)
    if record is None:
        raise ValueError(f"slot {at} holds no plug-in")
    try:
        return translation_of(record.raw[HEADER:], donor, source=source)
    except LookupError:
        raise ValueError(f"no translation map for the plug-in in slot {at}") from None


def left_behind_note(old: bytes, source, read: set[str] | None = None) -> list[str]:
    """The line naming an iZotope source's modules that are on and not carried — none of ``read``,
    the elements the carry reads (``source``'s own modules when not given)."""
    from .services.translate.translate_izotope import left_behind
    rest = left_behind(old, set(source.raw.get("modules") or []) if read is None else read)
    return [f"{source.plugin}'s {', '.join(rest)}: on, not carried"] if rest else []


def translation_of(old: bytes, donor, family: str | None = None, source=None):
    """The plan carrying ``old``'s settings into ``donor`` — through ``source``, one of the old
    plug-in's maps, or the map of ``family`` when the old plug-in has several — with its side
    chain; LookupError when the old plug-in has no map, ValueError when the donor has none or the
    families differ."""
    from .services.stream.stream import HEADER
    from .services.mixer.plugin_params import load_tables
    from .services.mixer.sidechain import side_chain
    from .services.translate.translate import load_maps, map_for, maps_for, read_settings
    from .services.translate.translate_plan import plan
    maps = load_maps()
    src_maps, dst_map = [m for m in maps_for(old, maps) if m.family], map_for(donor.raw[HEADER:], maps)
    if not src_maps:
        raise LookupError("no translation map")
    if dst_map is None or dst_map.family is None:
        raise ValueError(f"no translation map for {donor.label}")
    wanted = family or dst_map.family
    src_map = source or next((m for m in src_maps if m.family == wanted), src_maps[0])   # a plug-in of several families
    out = plan(read_settings(old, src_map, load_tables()), dst_map)
    out.side_chain = side_chain(old)
    return out


def succession_of(old: bytes, donor):
    """The old slot's whole state carried into ``donor`` through a successor map (Pro-C 2 into
    Pro-C 3), with its side chain; None when no such map joins the two plug-ins, and the family
    vocabulary carries the settings instead."""
    from .services.mixer.sidechain import side_chain
    from .services.stream.stream import HEADER
    from .services.translate.successor import load_successors, succession
    out = succession(old, donor.raw[HEADER:], load_successors())
    if out is not None:
        out.side_chain = side_chain(old)
    return out


def carry_heir_lanes(data, owner: int, at: int, heir, lanes) -> tuple[bytes, list[str]]:
    """``lanes``, the old slot's automation, carried by parameter id through the successor map."""
    from .services.mixer.insert_lanes import channel_object
    from .services.translate.successor import carry_slot
    obj = channel_object(data, owner)
    if obj is None:
        return data, ["automation: the channel is bound to no track; nothing to carry"]
    return carry_slot(data, obj, at, lanes, heir)


def carry_lanes(data, owner: int, at: int, carried, raw: bytes, old_raw: bytes, lanes) -> tuple[bytes, list[str]]:
    """``lanes``, the old slot's automation taken before it was emptied, carried through the
    plan's maps onto insert ``at`` (`automation_remap`)."""
    from .services.translate.automation_remap import carry_slot
    from .services.stream.stream import HEADER
    from .services.mixer.insert_lanes import channel_object
    from .services.mixer.plugin_params import load_tables, table_for
    from .services.mixer.slot_width import plugin_variant
    obj = channel_object(data, owner)
    if obj is None:
        return data, ["automation: the channel is bound to no track; nothing to carry"]
    tables = load_tables()
    src, dst = carried.source, carried.target
    src_table = table_for(tables, src.type, plugin_variant(old_raw[HEADER:])) if src.type is not None else None
    dst_table = table_for(tables, dst.type, plugin_variant(raw[HEADER:])) if dst.type is not None else None
    return carry_slot(data, obj, at, src, dst, src_table, dst_table, carried.assignment, lanes=lanes,
                      modes=carried.modes)


def restore_lanes(data, owner: int, at: int, lanes) -> bytes:
    """``lanes`` written back onto insert ``at`` as they were (`--keep-automation`)."""
    from .services.regions.automation_write import set_param_lane
    from .services.mixer.insert_lanes import channel_object
    obj = channel_object(data, owner)
    for lane in lanes:
        data = set_param_lane(data, obj, lane.param_index, [(p.tick, p.value, p.fraction, p.flags) for p in lane.points], slot=at)
    return data


def donor_table(donor):
    from .services.mixer.slot_width import plugin_variant
    from .services.stream.stream import HEADER
    from .services.mixer.plugin_params import load_tables, table_for
    table = (table_for(load_tables(), donor.type_id, plugin_variant(donor.raw[HEADER:]))
             if donor.type_id is not None else None)
    if table is None:
        raise LookupError(f"{donor.label} has no parameter table; `--set` needs one measured "
                          "(the logic README, 'Parameter tables from the Controls view')")
    return table


def width_note(*turned: int | None) -> str:
    """What a command says when its edit left the channel reading another width: the last of ``turned``, the
    widths the edit's steps wrote, unless a later step wrote the first one back."""
    wrote = [w for w in turned if w]
    return f"channel now {'stereo' if wrote[-1] == 2 else 'mono'}" if len(wrote) % 2 else ""


def replace_slot(data, owner: int, at: int, donor, *, id_offsets, settings: dict[str, str] | None = None,
                 translate: bool = False, keep_automation: bool = False, bypass: bool = False,
                 side_chain: str | None = None, force: bool = False,
                 translate_hint: str = "--translate", source=None,
                 read: set[str] | None = None) -> tuple[bytes, list[str]]:
    """Mixer slot ``at`` of channel ``owner`` replaced by ``donor`` — the old slot's settings
    carried when ``translate`` (whole, where a successor map joins the two plug-ins; else through
    the family vocabulary, by ``source`` when given), its lanes carried after them (or kept as
    they were, or dropped with a note naming ``translate_hint``, the calling command's way to
    translate), ``--set`` values dialled in — one gate; an iZotope source's modules that are on
    and outside ``read`` (the carry's own when not given) named. Returns the data and the report
    lines."""
    from .services.mixer.add_plugin import add_plugin
    from .services.stream.stream import HEADER
    from .services.mixer.insert_lanes import insert_lanes
    from .services.mixer.remove_plugin import remove_plugin
    from .services.mixer.sidechain import resolve, side_chain as side_chain_of, source_name
    from .services.mixer.transplant import slot_at
    from .services.translate.translate_write import write_plan
    old = slot_at(data, owner, at)
    old_key = side_chain_of(old.raw[HEADER:]) if old is not None else None
    dropped = source_name(data, old_key) if old_key and not side_chain and not translate else None
    lanes = insert_lanes(data, owner, at)
    heir = succession_of(old.raw[HEADER:], donor) if translate and old is not None else None
    carried = translation(data, owner, at, donor, source) if translate and heir is None else None
    raw, kept = donor.raw, []
    if heir:
        raw = raw[:HEADER] + heir.write(raw[HEADER:])
    elif carried:
        payload, kept = write_plan(raw[HEADER:], carried)
        raw = raw[:HEADER] + payload
    raw, by_table, notes = dialled(donor, settings or {}, raw)
    notes = kept + notes
    data, gone = remove_plugin(data, owner, at, close_up=False)
    data, report = add_plugin(data, owner, raw, at=at, id_offsets=id_offsets, type_id=donor.type_id,
                              bypass=bypass or bool(carried and carried.bypass), keep_range=True,
                              force=force, settings=by_table, table=donor_table(donor) if by_table else None,
                              side_chain=resolve(data, side_chain) if side_chain
                              else (heir or carried).side_chain if heir or carried else None)
    if lanes and keep_automation:
        data = restore_lanes(data, owner, at, lanes)
        notes.append(f"automation: {len(lanes)} lane(s) kept on slot {at} as they were"
                     + (f"; they address {heir.map.target}'s parameters of those numbers, not {heir.map.plugin}'s" if heir else ""))
    elif lanes and heir:
        data, more = carry_heir_lanes(data, owner, at, heir, lanes)
        notes += more
    elif lanes and carried:
        data, more = carry_lanes(data, owner, at, carried, raw, old.raw, lanes)
        notes += more
    elif lanes:
        carry = "" if translate else f"{translate_hint} carries them, "
        notes.append(f"automation: {len(lanes)} lane(s) of the old plug-in dropped "
                     f"({gone['lanes_dropped']} point(s)); {carry}--keep-automation keeps them")
    if width_note(gone["channel_width"], report["channel_width"]):
        notes.append(width_note(gone["channel_width"], report["channel_width"]))
    if dropped:
        notes.append(f"side chain {dropped} dropped with the old plug-in"
                     + ("" if translate else f"; {translate_hint} carries it"))
    keyed = f"  side chain {side_chain or 'carried'} ({report['side_chain']})" if report["side_chain"] else ""
    lines = [f"slot {at}: {donor.label} in, key {gone['key']} out{keyed}"]
    if heir:
        lines += [f"    {heir.summary()}"] + [f"    {note}" for note in heir.notes]
    if carried:
        lines += [f"    {name} = {value}" for name, value in carried.values.items()]
        lines += [f"    band {band.number}: {band.label()}" for band in carried.bands]
        lines += [f"    {note}" for note in carried.notes + left_behind_note(old.raw[HEADER:], carried.source, read)]
    lines += [f"    {note}" for note in notes]
    return data, lines
