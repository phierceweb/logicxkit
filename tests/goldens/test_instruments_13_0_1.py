"""The instrument saves of Logic 12 carried onto Logic 13.0.1 (2026-12-28). `instruments-many-NN-13-0-1` is Logic's save of a
project that held the instrument channel of up to twenty of them, one on a track (`sources`); `<key>-13-0-1` is its save of one
project opened and saved with no change, `source` the save it was made from where the corpus has it. Every plug-in is there, and every parameter a table reads holds the source's value but
for the rows in `MOVED`. Skips without the public corpus."""

import unittest

import _goldens
from goldens.test_logic_13_0_1_measurements import TABLES
from logicxkit.logic._edit import owner_by_label
from logicxkit.logic.services.mixer.plugin_params import decode_payload, table_for
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.slot_identity import slot_header
from logicxkit.logic.services.mixer.slot_width import plugin_variant
from logicxkit.logic.services.mixer.transplant import channel_slots
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.stream.validate import validate_project
from logicxkit.logicx import project_data

MANY = tuple(k for k in sorted(_goldens.manifest()) if k.startswith("instruments-many-"))
TWINS = tuple(k for k, e in sorted(_goldens.manifest().items()) if k.startswith("instrument-") and k.endswith("-13-0-1")
              and isinstance(e, dict) and e["facts"].get("source"))
SOURCES, SLOTS, ROWS, TWINNED = 475, 553, 32430, 17
# This tool's own writes between two slider positions: Logic 13.0.1 puts each on the position Logic 12.4 did.
MOVED = {"instrument-set-es1-mine": "instrument-set-es1-resave-logic", "instrument-set-vgeq2-mine": "instrument-set-vgeq2-resave-logic",
         "instrument-set-vgeq3-mine": "instrument-set-vgeq3-resave-logic"}
VIEW, ID = 151, 16                             # the plug-in window's byte; the id Logic gives an edited slot anew on each save
HOST = {116, 117, 146}                         # three bytes in the head of an Audio Unit's slot
RESIZED = {"instrument-params-alchemy-code7", "instrument-params-sample-alchemy-code2"}     # their states are saved at another length
LEARN = ("On", "Off")                          # Chord Trigger's Learn is a mode, not a setting: Logic saves it off
# Bytes no table row reads that Logic 13.0.1 saved otherwise: (plug-in code, how many).
LEFT = {"instrument-params-io-defaults": [("_IO_", 12)], "instrument-params-io-spots": [("_IO_", 8)],
        "instrument-params-sculpture-again12": [(222, 184)], "instrument-params-sculpture-code3": [(222, 417)],
        "instrument-params-sculpture-row10": [(222, 280)], "instrument-params-sculpture-single04": [(222, 238)],
        "instrument-params-ultrabeat-code31": [(238, 8)], "instrument-params-vintage-b3-row13": [(216, 5)],
        "instrument-params-vintage-b3-spots-13-0-1": [(216, 9)]}


def data(key: str) -> bytes:
    return project_data(_goldens.path(key))


def slots(raw: bytes, label: str) -> list[bytes]:
    return [r.raw[HEADER:] for r in channel_slots(raw, owner_by_label(raw, label))]


def values(payload: bytes) -> dict | None:
    header = slot_header(payload)
    table = table_for(TABLES, header.code, plugin_variant(payload)) if header else None
    return None if table is None else decode_payload(table, payload)


def unexplained(old: bytes, new: bytes) -> list[int]:
    """The bytes that differ but for the view byte, one id and the three bytes of an Audio Unit's head."""
    at = [i for i in range(len(old)) if old[i] != new[i] and i != VIEW and not (i in HOST and slot_header(old).maker != "EMAG")]
    for first in at:                            # the id: sixteen bytes in a row, most of them changed
        inside = [i for i in at if first <= i < first + ID]
        if len(inside) >= 9:
            return [i for i in at if i not in inside]
    return at


@_goldens.needs(*MANY)
class ManyInstrumentsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saves = {key: data(key) for key in MANY}
        cls.pairs = [(source, slots(data(source), "Inst 1"), slots(cls.saves[key], label))
                     for key in MANY for label, source in _goldens.fact(key, "sources").items()]

    def test_every_plug_in_came_over(self):
        self.assertEqual((len(MANY), len(self.pairs)), (24, SOURCES))
        self.assertEqual(sum(len(new) for _k, _old, new in self.pairs), SLOTS)
        for source, old, new in self.pairs:
            with self.subTest(source):
                self.assertEqual([slot_header(p).code for p in new], [slot_header(p).code for p in old])
                self.assertEqual([len(p) for p in new] == [len(p) for p in old], source not in RESIZED)

    def test_every_table_row_holds_the_sources_value(self):
        rows = 0
        for source, old, new in self.pairs:
            with self.subTest(source):
                want = slots(data(MOVED[source]), "Inst 1") if source in MOVED else old
                got = [values(p) for p in new]
                self.assertEqual(got, [values(p) for p in want])
                rows += sum(len(v) for v in got if v)
        self.assertEqual(rows, ROWS)

    def test_the_moved_rows_did_move(self):
        for source, old, new in self.pairs:
            if source in MOVED:
                self.assertNotEqual([values(p) for p in new], [values(p) for p in old], source)

    def test_the_rest_of_each_state_is_the_sources(self):
        """In Ultrabeat's `code31` three words went from 0 to the value of the word three before them, which no other Ultrabeat
        save's did; what fills them is not known."""
        left = {}
        for source, old, new in self.pairs:
            for a, b in zip(old, new, strict=True):
                if source not in MOVED and len(a) == len(b) and (at := unexplained(a, b)):
                    left.setdefault(source, []).append((slot_header(a).code, len(at)))
        self.assertEqual(left, LEFT)

    def test_each_project_validates(self):
        for key, raw in self.saves.items():
            self.assertEqual(validate_project(raw), [], key)



@_goldens.needs(*TWINS, *(_goldens.fact(k, "source") for k in TWINS))
class TwinsTest(unittest.TestCase):
    def test_each_reads_as_its_source(self):
        self.assertEqual(len(TWINS), TWINNED)
        for key in TWINS:
            with self.subTest(key):
                mine, was = slot_payloads(data(key)), slot_payloads(data(_goldens.fact(key, "source")))
                self.assertEqual({(r.channel, r.key): r.name for r, _p in mine}, {(r.channel, r.key): r.name for r, _p in was})
                self.assertEqual(self.moved(mine, was), self.known(_goldens.fact(key, "source")))
                self.assertEqual(validate_project(data(key)), [])

    @staticmethod
    def moved(mine, was) -> dict:
        old = {(r.channel, r.key): values(p) for r, p in was}
        return {row: (old[r.channel, r.key][row], v) for r, p in mine for row, v in (values(p) or {}).items() if v != old[r.channel, r.key][row]}

    def known(self, source: str) -> dict:
        if source in MOVED:
            return self.moved(slot_payloads(data(MOVED[source])), slot_payloads(data(source)))
        learns = source.startswith("instrument-params-chord-trigger-") and source.endswith(("-code20", "-code21", "-spots"))
        return {"Learn": LEARN} if learns else {}


if __name__ == "__main__":
    unittest.main()
