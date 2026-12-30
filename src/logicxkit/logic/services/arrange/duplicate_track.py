"""A track doubled with its settings, as Logic 13.0.1's New Track With Duplicate Settings makes one
(`dup-a01-base-13-0-1-logic` to `dup-a06-group-13-0-1-logic`, 2026-12-23: a track on its own, in a folder, in a summing
stack, an instrument, in a group). `addtrack.py` makes the new row, object, channel, sequence and registry entries,
which land where Logic's do; the settings are the original's own bytes under the new channel:

    `OCuA`   the original's but for its number (+6), label (+60), an instrument's own number (+128) and its uuid
    `UCuA`   the original's sends, plug-ins and Smart Controls, each at its own key, with a new id: a send's at +44, an
             archive's and the strip reference's their last 16, a plug-in's after its state (`_plugin_id_at`). The
             mappings archive names the track's object (`kGInstIDKey`), the double's its own
    `ivnE`   the original's but for its id, stamp, parent, channel, uuid and, unless the user named it, its name:
             a named track's double has its name, another's is named by its new channel
    a group  the group's bit, and one event per linked fader at the end of its list (`groups_write.assign`)

A new strip moves the later ones of its kind up a number (`mixer/strip_renumber.py`).

The double has no regions and no automation. Logic writes a send's target uuid (+60) as 0 until its next save; the
original's is kept here. The one `Audio Recording` record of a project stays on its own channel, the double's too when
that is a deleted track's strip.

A plug-in that holds a Compare copy of its state keeps it after its id, the word between them the copy's length.
Logic's double of one has the state, a new id and no copy, and 0 at `+150`, where the original's has 0xFF for a window
opened (`dup-compare-13-0-1-logic`, three effects, 2026-12-23); the copy and `+150` are kept here, under a new id, and
Logic 13.0.1 kept both in its saves of four such doubles (`dup-compare-ours-resave-13-0-1` and the three beside it).
"""

from __future__ import annotations

from .addtrack import add_track
from .environment import (
    COLOUR_AT, ENV_TAG, NAMED_BIT, OBJECT_ID_AT, PARENT_AT, SELECTED_AT, STATE_AT, UUID_LEN, _with_name, channel_objects,
    name_end, object_id_of, object_record,
)
from .groups import GROUP_AT, group_of, read_groups
from .groups_write import assign
from .stacks import read_tracks
from .tracklist import arrange_run, row_object
from ..mixer.binding import bound_channels, channels, stamp_uuids, uuids_of
from ..mixer.mixer import LABEL_AT, is_mixer_record
from ..mixer.sends import INSTANCE_UUID_AT, is_send
from ..mixer.slots import archive_index, is_plugin_slot, property_key_base, slot_index_base
from ..mixer.smart_controls import owned_by
from ..mixer.strip_renumber import strips_moved_up
from ..regions.automation import read_automation
from ..stream.keyflags import sync_key_flags
from ..stream.recbuild import fresh_uuid, rec
from ..stream.stream import HEADER, ProjRecord, project_records, reassemble
from ..stream.validate import require_valid

_KINDS = {"Audio ": "audio", "Inst ": "instrument"}
CHANNEL_NUMBER_AT, INST_NUMBER_AT = 6, 128
ID_LEN, ID_TAIL, REFERENCE_LEN = 16, 4, 192
VERSION_AT, ID_VERSION = 6, 1         # a uuid's version, its seventh byte's high half; the variant bits after it vary
SLOT_STATE_LEN_AT, SLOT_STATE_AT = 152, 172     # a plug-in's state: the word that measures it, and where it starts
RECORDING_NAME = b"Audio Recording"
NEW_COLOUR = 16


def _kind(label: str) -> str | None:
    return next((kind for prefix, kind in _KINDS.items() if label.startswith(prefix)), None)


def _checked(data: bytes, object_id: int, track_count: int | None) -> tuple[dict, str]:
    """The track's row and kind, or a refusal of what no double is made from."""
    track = next((t for t in read_tracks(data, track_count) if t["object_id"] == object_id), None)
    if track is None:
        raise ValueError(f"no track object {object_id}")
    kind = _kind(track["label"] or "")
    if kind is None:
        raise ValueError(f"{track['name']!r} is on {track['label'] or 'no channel'}; only an audio or instrument track is doubled")
    records = project_records(data)
    if sum(row_object(records[i].raw) == object_id for i in arrange_run(records, track_count)) > 1:
        raise ValueError(f"{track['name']!r} has more than one track on {track['label']}; a double of one is not measured")
    if len(group_of(data).get(object_id, ())) > 1:
        raise ValueError(f"{track['name']!r} is in more than one group; a double of it is not measured")
    return track, kind


def _plugin_id_at(payload: bytes) -> int | None:
    """Where a plug-in's record keeps its id, or None: 16 bytes that are an id by their version digit, then a word that
    counts the bytes left, 0 or a Compare copy's (the double's three and the original's in `dup-compare-13-0-1-logic`).
    The id follows the state, whose length is the word at `+152` and which starts at `+172`. On some records
    that word does not measure the state (a Sampler's among them); the id is then the 16 bytes before the last four."""
    def closes(at: int) -> bool:
        after = at + ID_LEN + ID_TAIL
        return (at >= 0 and int.from_bytes(payload[at + ID_LEN:after], "little") == len(payload) - after
                and payload[at + VERSION_AT] >> 4 == ID_VERSION)
    measured = SLOT_STATE_AT + int.from_bytes(payload[SLOT_STATE_LEN_AT:SLOT_STATE_LEN_AT + 4], "little")
    return next((at for at in (measured, len(payload) - ID_LEN - ID_TAIL) if closes(at)), None)


def _own_satellite(record: ProjRecord, owner: int, object_id: int, reference_key: int) -> bytes:
    """A record of the original's channel as the double's: a new id, and the double's object in its mappings."""
    raw = record.raw
    if archive_index(raw) is not None:
        raw = owned_by(raw, object_id) if archive_index(raw) == 1 else raw
        at = len(raw) - HEADER - ID_LEN
    elif is_send(record):
        at = INSTANCE_UUID_AT
    elif record.key == reference_key and len(raw) - HEADER == REFERENCE_LEN:
        at = REFERENCE_LEN - ID_LEN
    else:
        at = _plugin_id_at(raw[HEADER:])
    payload = bytearray(raw[HEADER:])
    if at is not None:
        payload[at:at + ID_LEN] = fresh_uuid()
    return rec(record.tag, raw, bytes(payload), owner=owner, key=record.key)


def _own_channel(original: bytes, fresh: bytes, kind: str) -> bytes:
    """The original's channel record with the number, label and uuid of the channel ``fresh`` is."""
    payload, own = bytearray(original[HEADER:]), fresh[HEADER:]
    payload[CHANNEL_NUMBER_AT] = own[CHANNEL_NUMBER_AT]
    payload[LABEL_AT:LABEL_AT + 16] = own[LABEL_AT:LABEL_AT + 16]
    if kind == "instrument":
        payload[INST_NUMBER_AT] = own[INST_NUMBER_AT]
    return stamp_uuids(rec(fresh[:4], fresh, bytes(payload)), own=uuids_of(fresh)[0])


def _own_object(original: bytes, fresh: bytes, name: str, named: bool, colour: int | None) -> bytes:
    """The original's object with the id, stamp, channel and uuid of the object ``fresh``, in no group yet."""
    own = fresh[HEADER:]
    payload = _with_name(original[HEADER:], name)
    for at, size in ((OBJECT_ID_AT, 4), (PARENT_AT, 4), (SELECTED_AT, 8)):
        payload[at:at + size] = own[at:at + size]
    payload[STATE_AT] = NAMED_BIT if named else 0
    if colour is not None:
        payload[COLOUR_AT] = colour
    payload[GROUP_AT:GROUP_AT + 4] = bytes(4)
    end, own_end = name_end(payload), name_end(own)
    payload[end:end + 2] = own[own_end:own_end + 2]
    payload[-UUID_LEN:] = own[-UUID_LEN:]
    return rec(ENV_TAG, fresh, bytes(payload))


def duplicate_track(data: bytes, object_id: int, *, name: str | None = None, as_new: bool = False,
                    track_count: int | None = None) -> tuple[bytes, dict]:
    """``data`` with a double of the track ``object_id`` right under it, in its stack and group, and a report of it: what
    `add_track` reports, the plug-ins and sends that came along, the group's name and the original's automation lanes,
    which did not. ``name`` defaults to Logic's own choice (the module's first lines). ``as_new`` leaves it named by its channel,
    in an audio track's first colour and in no group, as Logic's unpack of a take folder does (`takes-c28-dressed-routed-unpack-13-0-1-logic`)."""
    track, kind = _checked(data, object_id, track_count)
    original = object_record(project_records(data), object_id)
    named = name is not None or not as_new and bool(original[HEADER + STATE_AT] & NAMED_BIT)
    given = name or channel_objects(data)[object_id].name
    result, report = add_track(data, name=given, after=object_id, kind=kind, track_count=track_count,
                               member=True if track["depth"] else None)
    new_id, new = report["object_id"], report["owner"]
    source = bound_channels(result)[object_id]                    # a fresh channel below it moves an instrument's up

    records = project_records(result)
    theirs, fresh = (next(r for r in records if is_mixer_record(r) and r.owner == owner) for owner in (source, new))
    channel = _own_channel(theirs.raw, fresh.raw, kind)
    held = [r for r in records if r.tag == b"UCuA" and r.owner == source and RECORDING_NAME not in r.raw]
    kept = [r for r in records if r.tag == b"UCuA" and r.owner == new and RECORDING_NAME in r.raw]      # on a strip used before
    base = property_key_base(result)
    satellites = [r.raw if r in kept else _own_satellite(r, new, new_id, base) for r in sorted(held + kept, key=lambda r: r.key)]
    out = []
    for r in records:
        if r is fresh:
            out += [channel, *satellites]
        elif r.tag == b"UCuA" and r.owner == new:
            continue
        elif object_id_of(r) == new_id:
            out.append(_own_object(original, r.raw, given if named else report["label"], named, NEW_COLOUR if as_new else None))
        else:
            out.append(r.raw)
    result = sync_key_flags(reassemble(result, out))
    if len(channels(result)) > len(channels(data)):               # not a freed strip bound again
        strip, number = report["label"].split()
        result = strips_moved_up(result, strip, int(number))
    groups = [] if as_new else [g for g in read_groups(data) if g.number in group_of(data).get(object_id, ())]
    for g in groups:
        result = assign(result, new_id, g.number)
    require_valid(result)
    keys = property_key_base(result), slot_index_base(result)
    return result, report | {
        "name": given if named else report["label"], "groups": [g.label for g in groups],
        "plugins": sum(is_plugin_slot(r, *keys) for r in held), "sends": sum(is_send(r) for r in held),
        "automation": [lane.parameter for a in read_automation(data, track_count) if a.track_object == object_id
                       for lane in a.lanes if lane.points and not lane.region]}
