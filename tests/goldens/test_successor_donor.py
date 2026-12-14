"""Logic's own Pro-C 3 slots, harvested at the plug-in's defaults on a stereo and a mono channel: the
successor map's `defaults` are those slots' 100 values, the family map reads them, and a whole
state written into one keeps the record's length and the state's trailer."""

import random
import struct
import unittest

import _data

from logicxkit.au.services.embed import find_au_plists
from logicxkit.au.services.ffp import parse_ffp
from logicxkit.logic.services.mixer.plugin_library import find_donor, load_library
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.translate.successor import load_successors, succession
from logicxkit.logic.services.translate.translate import load_maps, map_for, read_settings
from logicxkit.utils.data import PACKAGED, data_dirs
from logic.test_successor import expected, pro_c_2_state
from logic.test_translate import au_payload

MONO, STEREO = 1, 2
SLOTS = ("au-FabF-FC3p-stereo-v5.slot", "au-FabF-FC3p-mono-v5.slot")


def blob_of(payload: bytes) -> bytes:
    return next(pl for _off, pl in find_au_plists(payload) if "manufacturer" in pl)["FabFilterPluginState"]


@_data.needs("donors", *SLOTS)
class ProC3DonorTest(unittest.TestCase):
    def setUp(self):
        library = load_library(data_dirs("donors"))
        self.donors = [find_donor(library, "Pro-C 3", width=width, version=5) for width in (STEREO, MONO)]
        self.maps = load_successors([PACKAGED / "translate"])

    def test_the_maps_defaults_are_logics_default_slot(self):
        for donor in self.donors:
            values = parse_ffp(blob_of(donor.raw[HEADER:])).values
            with self.subTest(width=donor.width):
                self.assertEqual(len(values), 100)
                self.assertEqual([struct.pack("<f", v) for v in values],
                                 [struct.pack("<f", v) for v in self.maps[0].defaults])

    def test_the_family_map_reads_the_slot_as_a_compressor_at_its_defaults(self):
        for donor in self.donors:
            m = map_for(donor.raw[HEADER:], load_maps([PACKAGED / "translate"]))
            got = read_settings(donor.raw[HEADER:], m).values
            with self.subTest(width=donor.width):
                self.assertEqual((m.plugin, got["threshold"], got["knee"], got["auto_gain"], got["lookahead"]),
                                 ("Pro-C 3", -18.0, 18.0, True, 0.0))
                self.assertAlmostEqual(got["ratio"], 4.0, places=4)

    def test_a_whole_state_written_into_the_slot_keeps_its_length_and_trailer(self):
        pairs = pro_c_2_state(random.Random(12))
        for donor in self.donors:
            payload = donor.raw[HEADER:]
            heir = succession(au_payload(pairs), payload, self.maps)
            out = heir.write(payload)
            before, after = blob_of(payload), blob_of(out)
            with self.subTest(width=donor.width):
                self.assertEqual(len(out), len(payload))
                self.assertEqual(after[412:], before[412:])                       # the state's trailer, past the values
                self.assertEqual(list(parse_ffp(after).values),
                                 [struct.unpack("<f", struct.pack("<f", v))[0] for v in expected(heir.pairs, self.maps[0].defaults)])


if __name__ == "__main__":
    unittest.main()
