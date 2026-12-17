"""`whole_problem`: the first thing that says a file is not a whole Logic project file, on one real save and on
copies of it damaged one way at a time."""

import struct
import unittest

import _goldens
from logicxkit.logic.services.stream.stream import BODY_START, HEADER, SIZE_OFF, TOTAL_AT, project_records
from logicxkit.logic.services.stream.validate import whole_problem
from logicxkit.logicx import project_data

KEY = "automation-volume-three-points-logic"


@_goldens.needs(KEY)
class WholeProblemTest(unittest.TestCase):
    def setUp(self):
        self.data = project_data(_goldens.path(KEY))

    def test_a_save_as_logic_wrote_it_has_none(self):
        self.assertIsNone(whole_problem(self.data))

    def test_a_file_cut_anywhere_is_cut_short(self):
        counted = struct.unpack_from("<I", self.data, TOTAL_AT)[0]
        for percent in (10, 50, 90, 99):
            cut = self.data[:len(self.data) * percent // 100]
            with self.subTest(percent):
                self.assertEqual(whole_problem(cut), f"cut short: its header counts {counted} bytes after the first "
                                                     f"24 and the file holds {len(cut) - BODY_START}")

    def test_an_empty_file_or_another_signature_is_no_project(self):
        for name, data in (("empty", b""), ("signature", bytes(4) + self.data[4:]),
                           ("shorter than its header", self.data[:23])):
            with self.subTest(name):
                self.assertEqual(whole_problem(data), "not a Logic project file")

    def test_a_file_longer_than_its_header_counts_is_named(self):
        counted = len(self.data) - BODY_START
        self.assertEqual(whole_problem(self.data + bytes(16)),
                         f"its header counts {counted} bytes after the first 24 and the file holds {counted + 16}")

    def test_a_record_that_runs_past_the_end_is_named(self):
        third = BODY_START + sum(len(r.raw) for r in project_records(self.data)[:2])
        data = bytearray(self.data)
        struct.pack_into("<I", data, third + SIZE_OFF, 0xFFFFFFFF)
        self.assertEqual(whole_problem(bytes(data)), f"its records stop at byte {third} of {len(data)}")

    def test_bytes_changed_inside_a_record_are_not_seen(self):
        first = project_records(self.data)[0]
        data = bytearray(self.data)
        data[BODY_START + HEADER:BODY_START + HEADER + 4] = bytes(b ^ 0xFF for b in first.raw[HEADER:HEADER + 4])
        self.assertIsNone(whole_problem(bytes(data)))


if __name__ == "__main__":
    unittest.main()
