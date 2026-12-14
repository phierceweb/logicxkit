"""`replace_slot` between a plug-in and its successor: a Pro-C 2 slot replaced by a Pro-C 3 donor
takes the whole state through the successor map, `--set` lands on top through Pro-C 3's own map,
and without translation the donor goes in as it is. Synthetic records: the donor here stands in
for Logic's."""

import plistlib
import random
import struct
import unittest

from _records import proj, rec
from logicxkit.logic._plugin_settings import replace_slot
from logicxkit.logic.services.mixer.plugin_library import Donor
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.translate.successor import load_successors
from logicxkit.utils.data import PACKAGED
from logic.test_successor import AUDITION, expected, pro_c_2_state
from logic.test_translate_proc3 import blob_values
from logic.test_transplant_ids import MONO, _tail, _widths, mono_chan, native, ref

OWNER = 3
DEFAULTS = load_successors([PACKAGED / "translate"])[0].defaults


def _code(s: str) -> int:
    return int.from_bytes(s.encode(), "big")


def fab_slot(owner: int, key: int, n: int, state: dict, fmt: int = MONO) -> bytes:
    """A FabFilter slot as the fixtures lay one out: 200 bytes, the ClassInfo plist, the id tail."""
    p = bytearray(200)
    p[6] = key - 4
    _widths(p, fmt)
    plist = plistlib.dumps({"type": _code("aumf"), "manufacturer": _code("FabF"), "version": 1, "name": "Default Setting",
                            **state}, fmt=plistlib.FMT_XML)
    return rec(b"UCuA", owner, key, bytes(p) + plist + bytes(8) + _tail(n), 5)


def pro_c_2_slot(pairs: dict[int, float]) -> bytes:
    blob = bytearray(12 + 8 * 46)
    struct.pack_into(">I", blob, 8, 46)
    for i in range(46):
        struct.pack_into(">If", blob, 12 + 8 * i, i, pairs[i])
    return fab_slot(OWNER, 4, 1, {"subtype": _code("FC2p"), "data": bytes(blob)})


def pro_c_3_donor(fmt: int = MONO) -> Donor:
    blob = b"FFBS" + struct.pack("<II", 1, 100) + struct.pack("<100f", *DEFAULTS) + b"FC3p" + bytes(8)
    raw = fab_slot(9, 4, 7, {"subtype": _code("FC3p"), "FabFilterPluginState": blob}, fmt)
    return Donor("au-FabF-FC3p-v5", raw, "au", 5, name="Pro-C 3", component=("aumf", "FC3p", "FabF"), width=fmt)


def project(pairs: dict[int, float]) -> bytes:
    return proj(mono_chan(OWNER, "Audio 3"), pro_c_2_slot(pairs), ref(OWNER, 10),
                mono_chan(5, "Audio 5"), native(5, 4, 50), ref(5, 10))


def f32(values) -> list[float]:
    return [struct.unpack("<f", struct.pack("<f", v))[0] for v in values]


def slot_values(data: bytes) -> list[float]:
    return list(blob_values(channel_slots(data, OWNER)[0].raw[HEADER:]))


class ReplaceTest(unittest.TestCase):
    def setUp(self):
        self.pairs = dict(enumerate(f32(pro_c_2_state(random.Random(9)).values())))
        self.pairs.update({15: 1.0, 23: 0.0, 32: 1.0, 44: 1.0})              # Expert on, a manual mid, Audition on

    def test_translating_writes_the_whole_state_and_says_what_was_left(self):
        out, lines = replace_slot(project(self.pairs), OWNER, 1, pro_c_3_donor(), id_offsets=(), translate=True)
        self.assertEqual(slot_values(out), f32(expected(self.pairs, DEFAULTS)))
        self.assertEqual(lines, ["slot 1: Pro-C 3 in, key 4 out",
                                 "    Pro-C 2's settings carried by parameter: 43 of 46, the side-chain filters as EQ bands 1 to 3",
                                 f"    {AUDITION}"])

    def test_a_set_value_lands_on_top_of_the_carried_state(self):
        out, lines = replace_slot(project(self.pairs), OWNER, 1, pro_c_3_donor(), id_offsets=(), translate=True,
                                  settings={"threshold": "-41"})
        want = f32(expected(self.pairs, DEFAULTS))
        want[1] = -41.0
        self.assertEqual(slot_values(out), want)
        self.assertEqual(len(lines), 3)

    def test_without_translation_the_donor_goes_in_as_it_is(self):
        out, lines = replace_slot(project(self.pairs), OWNER, 1, pro_c_3_donor(), id_offsets=())
        self.assertEqual(slot_values(out), f32(DEFAULTS))
        self.assertEqual(lines, ["slot 1: Pro-C 3 in, key 4 out"])


if __name__ == "__main__":
    unittest.main()
