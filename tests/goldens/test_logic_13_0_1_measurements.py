"""Logic 13.0.1's saves of the measurement sets only Logic 12.4 had saved — the stereo rows, the output strip's
one-row saves, the row-order checks, the slider grids and the AutoFilter save with Beat Sync off — staged as
`<key>-13-0-1` beside `<key>` (2026-12-23: each opened on a copy and saved with no change). Each reads as its source
through every reader, validates clean and decodes every table row to the same value. A copy this library wrote
(`slider-*-raw`) is compared with Logic 12.4's own save of it: 13.0.1 lays each written value on the position 12.4
did. Past Logic 13's two records, the longer `MroC`, the track rows' cleared mark and the slots' view byte, 13.0.1
fills up to four words at the end of the Multipressor's block that 12.4 left zero, and writes the AutoFilter save's
trailing archive longer. Skips without the public corpus."""

import difflib
import json
import unittest
from collections import Counter

import _goldens
from goldens.test_logic_12_4 import VIEW_AT, VIEW_BIT, reading
from goldens.test_logic_13_0_public_twins import slots
from goldens.test_logic_13_0_twins import CHURN, allowed, records
from goldens.test_slider_maps import _values

from logicxkit.logic.services.mixer.plugin_params import decode_payload, load_tables, table_for
from logicxkit.logic.services.mixer.plugins import slot_payloads
from logicxkit.logic.services.mixer.slot_identity import slot_header
from logicxkit.logic.services.mixer.slot_width import plugin_variant
from logicxkit.logic.services.stream.stream import HEADER
from logicxkit.logic.services.stream.validate import file_format, validate_project
from logicxkit.logicx import project_data

SUFFIX = "-13-0-1"
SETS = ("stereofx-", "master-", "effectcheck-", "slider-", "stockfx-autofilter-sync-off-defaults")
STAGED = 103
NEW_RECORDS = [b"gnnT", b"ktSU"]
LANES = "slider-lanes-ours"                     # written here, never saved by 12.4: 13.0.1 adds a record per lane
LANE_RECORDS = 7
MROC_LONGER = {300, 400}
WINDOW_BYTE = {"slider-snap-raw": 150}         # 12.4 saved this one with the plug-in windows open
MULTIPRESSOR_WORDS = set(range(428, 444))
MULTIPRESSORS_FILLED = 24
AUTOFILTER = "stockfx-autofilter-sync-off-defaults"
ARCHIVE_LONGER = (1402, 1439)
WRITTEN_ROWS = 304
SLOTS_READ, ROWS_READ = 481, 10160             # every slot a table reads over the saves, and the rows it names
TABLES = load_tables()


def known() -> set[str]:
    return {k for k, e in json.loads(_goldens.PUBLIC.read_text()).items() if isinstance(e, dict) and "path" in e}


def logics_save(source: str) -> str:
    """Logic 12.4's own save of ``source``: itself, or for a copy written here its re-save."""
    if not source.endswith("-raw"):
        return source
    keys = known()
    return source + "-resave-logic" if source + "-resave-logic" in keys else source[:-len("-raw")] + "-resave-logic"


def pairs() -> list[tuple[str, str]]:
    """(13.0.1 key, its source) over the re-saved sets."""
    keys = known()
    return sorted((k, k[:-len(SUFFIX)]) for k in keys
                  if k.endswith(SUFFIX) and k.startswith(SETS) and k[:-len(SUFFIX)] in keys)


def split(base: str, twin: str):
    """Same-position records of the two saves matched on (tag, owner, key), records only one holds, and the track
    rows paired in order: they share one owner and repeat their keys, so a matcher can cross them."""
    a, b = records(base), records(twin)
    rows = ([r for r in a if r.tag == b"karT"], [r for r in b if r.tag == b"karT"])
    a, b = ([r for r in rs if r.tag != b"karT"] for rs in (a, b))
    matcher = difflib.SequenceMatcher(a=[(r.tag, r.owner, r.key) for r in a], b=[(r.tag, r.owner, r.key) for r in b], autojunk=False)
    same, added, removed = [], [], []
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            same.extend(zip(a[i1:i2], b[j1:j2], strict=True))
        else:
            added.extend(b[j1:j2])
            removed.extend(a[i1:i2])
    return same, added, removed, rows


def decoded(key: str) -> list[tuple[str, int, str, dict]]:
    """(channel, slot key, plug-in, {table row: value}) of every slot a table reads."""
    out = []
    for ref, payload in slot_payloads(project_data(_goldens.path(key))):
        header = slot_header(payload)
        table = table_for(TABLES, header.code, plugin_variant(payload)) if header else None
        if table is not None:
            out.append((ref.channel, ref.key, ref.name, decode_payload(table, payload)))
    return out


class Logic1301MeasurementsTest(unittest.TestCase):
    def found(self) -> list[tuple[str, str]]:
        out = [(k, s) for k, s in pairs() if _goldens.path(k) is not None and _goldens.path(s) is not None]
        if not out:
            self.skipTest("no public corpus")
        return out

    def test_the_saves_are_staged(self):
        self.assertEqual(len(self.found()), STAGED)

    def test_each_reads_as_its_source(self):
        for key, source in self.found():
            with self.subTest(key):
                data = project_data(_goldens.path(key))
                self.assertEqual((file_format(project_data(_goldens.path(source))), file_format(data)), (2513, 2514))
                self.assertEqual(reading(key), reading(source))
                self.assertEqual(validate_project(data), [])

    def test_every_slot_keeps_its_place_and_name(self):
        for key, source in self.found():
            with self.subTest(key):
                mine, was = (slot_payloads(project_data(_goldens.path(k))) for k in (key, source))
                self.assertEqual([(r.channel, r.key, r.name) for r, _p in mine], [(r.channel, r.key, r.name) for r, _p in was])

    def test_every_table_row_decodes_to_what_logic_12_4s_save_holds(self):
        slots_read = rows_read = 0
        for key, source in self.found():
            with self.subTest(key):
                mine, was = decoded(key), decoded(logics_save(source))
                self.assertEqual(mine, was)
                slots_read += len(mine)
                rows_read += sum(len(rows) for *_slot, rows in mine)
        self.assertEqual((slots_read, rows_read), (SLOTS_READ, ROWS_READ))

    def test_a_written_value_lands_where_logic_12_4_laid_it(self):
        rows = 0
        for key, source in self.found():
            if not source.endswith("-raw"):
                continue
            written, kept, mine = _goldens.fact(source, "written"), _goldens.fact(logics_save(source), "kept"), _values(key)
            for plugin, values in written.items():
                for row in values:
                    with self.subTest(key=key, plugin=plugin, row=row):
                        self.assertAlmostEqual(mine[plugin][row], kept[plugin][row], places=4)
                        rows += 1
        self.assertEqual(rows, WRITTEN_ROWS)

    def test_the_records_differ_in_the_measured_ways_alone(self):
        filled, longer, windows = 0, Counter(), set()
        for key, source in self.found():
            with self.subTest(key):
                base = logics_save(source)
                same, added, removed, (rows_was, rows_now) = split(base, key)
                extra = [b"vEuA"] * LANE_RECORDS if source == LANES else []
                self.assertEqual(sorted(r.tag for r in added if r.tag not in CHURN), sorted(NEW_RECORDS + extra))
                self.assertEqual([r.tag for r in removed if r.tag not in CHURN], [])
                self.assertEqual(len(rows_now), len(rows_was))
                for was, now in zip(rows_was, rows_now, strict=True):
                    self.assertEqual((now.owner, now.key, len(now.raw)), (was.owner, was.key, len(was.raw)))
                    old, new = was.raw[HEADER:], now.raw[HEADER:]
                    self.assertEqual([i for i in range(len(old)) if old[i] != new[i] and not allowed(b"karT", old, new, i)], [])
                named = slots(project_data(_goldens.path(base)))
                for ra, rb in same:
                    if ra.tag in CHURN | {b"gnoS"}:
                        continue
                    old, new = ra.raw[HEADER:], rb.raw[HEADER:]
                    name = named.get((ra.owner, ra.key)) if ra.tag == b"UCuA" else None
                    if len(old) != len(new):
                        if ra.tag == b"MroC":
                            self.assertIn(len(new) - len(old), MROC_LONGER)
                        else:
                            self.assertEqual((source, ra.tag, name, len(old), len(new)), (AUTOFILTER, b"UCuA", None, *ARCHIVE_LONGER))
                        longer[ra.tag] += 1
                        continue
                    stray = {i for i in range(len(old)) if old[i] != new[i] and not allowed(ra.tag, old, new, i)}
                    if not stray:
                        continue
                    self.assertIsNotNone(name, (ra.tag, ra.owner, ra.key, sorted(stray)[:8]))
                    if WINDOW_BYTE.get(source) in stray:
                        windows.add(source)
                    state = stray - {VIEW_AT, WINDOW_BYTE.get(source)}
                    if VIEW_AT in stray:
                        self.assertEqual(old[VIEW_AT] - new[VIEW_AT], VIEW_BIT, name)
                    if state:
                        self.assertEqual(name, "Multipressor", sorted(state)[:8])
                        self.assertLessEqual(state, MULTIPRESSOR_WORDS)
                        for at in {i - i % 4 for i in state}:
                            self.assertEqual(old[at:at + 4], bytes(4), at)
                        filled += 1
        self.assertEqual(filled, MULTIPRESSORS_FILLED)
        self.assertEqual(windows, set(WINDOW_BYTE))
        self.assertEqual(longer, Counter({b"MroC": STAGED, b"UCuA": 1}))


if __name__ == "__main__":
    unittest.main()
