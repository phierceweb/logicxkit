"""Generated chains for the sentences about a mono audio channel and its Mono → Stereo plug-in: none to three of
Logic's mono effects on a mono audio channel, one of them gapped, Logic 12 and 13.0 projects, with a Rotor Cabinet
or an EVOC 20 Filterbank added after them, or a stereo Fuzz-Wah, Spectral Gate or Rotor Cabinet record standing
there as Logic keeps one."""

from dataclasses import dataclass

import _goldens
from logicxkit.logic._add_plugin_cmd import _offsets, _pick
from logicxkit.logic._binary import find_blocks
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.add_plugin import add_plugin
from logicxkit.logic.services.mixer.channel_width import with_channel_io
from logicxkit.logic.services.mixer.mixer import CHANNEL_TAG, STEREO_INPUT_AT, channel_formats
from logicxkit.logic.services.mixer.plugin_library import load_library
from logicxkit.logic.services.mixer.slot_width import STEREO, set_slot_format
from logicxkit.logic.services.mixer.slots import slot_index_base
from logicxkit.logic.services.mixer.transplant import channel_slots, slot_class_version
from logicxkit.logic.services.stream.stream import HEADER, NO_KEY, project_records
from logicxkit.logicx import project_data
from logicxkit.utils.data import PACKAGED

DONORS = "inserts-native-all-logic"                    # Audio 1 holds eight of Logic's effects
GENERATED = ("tracks-two-audio-logic", "tracks-two-audio-13-0-logic")
CHAINS = ((), (1,), (1, 2), (1, 2, 3), (1, 3))         # the slots holding a mono effect
MONO_TO_STEREO = ("Rotor Cabinet", "EVOC 20 Filterbank")
MONO_BUILD = ("Fuzz-Wah", "Spectral Gate")
THE_THREE = MONO_BUILD + ("Rotor Cabinet",)
STEREO_ONLY = "Direction Mixer"
LIBRARY = [PACKAGED / "donors"]


def held(data: bytes, owner: int) -> dict[int, bytes]:
    """The channel's plug-ins by mixer slot."""
    first = slot_index_base(data)
    return {r.key - first + 1: r.raw for r in channel_slots(data, owner)}


def reads(data: bytes, owner: int) -> tuple[int | None, bool, int]:
    """The channel's width, whether its width bit is set, and its input byte."""
    raw = max((r.raw for r in project_records(data) if r.tag == CHANNEL_TAG and r.key == NO_KEY and r.owner == owner),
              key=len)
    return channel_formats(data).get(owner), bool(raw[HEADER + 78] & 0x04), raw[HEADER + STEREO_INPUT_AT]


def counts(raw: bytes) -> tuple[int, int, int]:
    return raw[HEADER + 84], raw[HEADER + 118], raw[HEADER + 119]


def build(raw: bytes) -> tuple:
    """The config index and the three counts: (1, (1, 1, 1)) a mono build, (1, (2, 1, 2)) a Mono → Stereo one."""
    return raw[HEADER + 81], counts(raw)


def type_of(raw: bytes) -> int:
    return find_blocks(raw[HEADER:])[0][1]


def without(slots: dict[int, bytes], at: int) -> dict[int, bytes]:
    return {s: raw for s, raw in slots.items() if s != at}


@dataclass
class Case:
    name: str
    owner: int
    mono: bytes                      # the chain of mono effects
    turned: bytes                    # with the Mono → Stereo plug-in after it
    at: int                          # that plug-in's slot
    plugin: str


class Library:
    def __init__(self):
        self.donors = load_library(LIBRARY)

    def pick(self, data: bytes, owner: int, name: str):
        return _pick(self.donors, name, channel_formats(data).get(owner), slot_class_version(data))

    def add(self, data: bytes, owner: int, name: str, at: int | None = None) -> bytes:
        return add_plugin(data, owner, self.pick(data, owner, name).raw, at=at)[0]

    def replace(self, data: bytes, owner: int, at: int, name: str) -> bytes:
        new = self.pick(data, owner, name)
        return replace_slot(data, owner, at, new, id_offsets=_offsets(data, new, LIBRARY))[0]


def cases(library: Library) -> list[Case]:
    source = project_data(_goldens.path(DONORS))
    effects = [r.raw for r in channel_slots(source, owner_by_label(source, "Audio 1"))]
    out = []
    for key in GENERATED:
        blank = project_data(_goldens.path(key))
        owner = owner_by_label(blank, "Audio 1")
        for chain in CHAINS:
            mono = blank
            for k, slot in enumerate(chain):
                mono, _ = add_plugin(mono, owner, effects[k], at=slot)
            for plugin in MONO_TO_STEREO:
                turned = library.add(mono, owner, plugin)
                out.append(Case(f"{key} slots {chain} then {plugin}", owner, mono, turned, max(chain, default=0) + 1, plugin))
    return out


def kept(library: Library) -> list[Case]:
    """Each mono chain with a stereo record of one of the three after it and the channel reading stereo, the chain
    Logic keeps (`WIDENED`): the plug-in added, its record given the stereo build."""
    out = []
    for c in cases(library):
        if c.plugin != MONO_TO_STEREO[0]:
            continue
        for plugin in THE_THREE:
            added = library.add(c.mono, c.owner, plugin)
            raw = held(added, c.owner)[c.at]
            assert added.count(raw) == 1
            stereo = with_channel_io(added.replace(raw, set_slot_format(raw, STEREO)), c.owner, stereo_input=False,
                                     output=STEREO)
            out.append(Case(c.name.rsplit(" then ", 1)[0] + f" then a stereo {plugin}", c.owner, c.mono, stereo, c.at,
                            plugin))
    return out
