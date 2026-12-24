"""A strip `logic strip-save` made from a Logic 13.0 save and the patch `logic patch --build` made from that strip,
each installed in the user library, chosen from the channel strip's Setting menu in Logic 13.0.1 and saved
(2026-12-23): the channel got all eight inserts in order, each decoding as the source's does. The source's chain is
at its defaults, so the saves show the plug-ins arrive, not that a moved value does. Skips without the public
corpus."""

import unittest

import _goldens

from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.plugin_params import decode_payload, load_tables, table_for
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.slot_identity import slot_header
from logicxkit.logic.services.mixer.slot_width import plugin_variant
from logicxkit.logic.services.mixer.stripsave import export_strip
from logicxkit.logic.services.project.project import strip_chain
from logicxkit.logic.services.stream.validate import file_format, validate_project
from logicxkit.logicx import project_data

LOADED = ("strip-built-loaded-13-0-1-logic", "patch-built-loaded-13-0-1-logic")
SOURCE = "inserts-native-all-13-0-logic"
ROWS = 141                                    # the table rows of the eight plug-ins
TABLES = load_tables()


def chain(key: str, channel: str) -> list[tuple[str, dict]]:
    """(plug-in, {table row: value}) down the channel's inserts."""
    out = []
    for ref, payload in slot_payloads(project_data(_goldens.path(key))):
        if ref.channel == channel:
            table = table_for(TABLES, slot_header(payload).code, plugin_variant(payload))
            out.append((ref.name, decode_payload(table, payload)))
    return out


@_goldens.needs(*LOADED, SOURCE)
class LibraryLoadsTest(unittest.TestCase):
    def test_logic_13_0_1_put_every_insert_on_the_channel(self):
        for key in LOADED:
            with self.subTest(key):
                facts = _goldens.entry(key)["facts"]
                self.assertEqual(facts["source"], SOURCE)
                got = chain(key, facts["channel"])
                self.assertEqual([name for name, _rows in got], facts["inserts"])
                self.assertEqual(got, chain(SOURCE, facts["source_channel"]))
                self.assertEqual(sum(len(rows) for _name, rows in got), ROWS)
                data = project_data(_goldens.path(key))
                self.assertEqual((file_format(data), validate_project(data)), (2514, []))

    def test_the_strip_comes_from_a_logic_13_save_and_holds_the_chain(self):
        facts = _goldens.entry(LOADED[0])["facts"]
        data = project_data(_goldens.path(SOURCE))
        self.assertEqual(file_format(data), 2514)
        strip = export_strip(data, owner_by_label(data, facts["source_channel"]))
        self.assertEqual([name for name, _preset in strip_chain(strip)], facts["inserts"])

    def test_the_two_channels_are_the_ones_loaded(self):
        """The patch went on the second track of the save the strip was loaded on; the third channel has no insert."""
        loaded = {ref.channel for ref, _p in slot_payloads(project_data(_goldens.path(LOADED[1]))) if ref.channel.startswith("Audio")}
        self.assertEqual(loaded, {"Audio 1", "Audio 2"})
        only = {ref.channel for ref, _p in slot_payloads(project_data(_goldens.path(LOADED[0]))) if ref.channel.startswith("Audio")}
        self.assertEqual(only, {"Audio 1"})


if __name__ == "__main__":
    unittest.main()
