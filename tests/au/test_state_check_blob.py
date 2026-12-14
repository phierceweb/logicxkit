"""A FabFilter state whose blob holds a value per AU id, read for the host comparison: Pro-C 3's
100 values, measured in id order through the host."""

import struct
import unittest

from _auhost import reporting

from logicxkit.au.services.state_check import check_state, checkable, decoded_values


def proc3_plist(values: list[float]) -> dict:
    code = lambda s: int.from_bytes(s.encode(), "big")          # noqa: E731
    blob = b"FFBS" + struct.pack("<II", 1, len(values)) + struct.pack(f"<{len(values)}f", *values) + b"FC3p" + bytes(8)
    return {"type": code("aumf"), "subtype": code("FC3p"), "manufacturer": code("FabF"), "version": 1,
            "name": "Default Setting", "FabFilterPluginState": blob}


class ProC3BlobTest(unittest.TestCase):
    VALUES = [float(i) / 4 for i in range(100)]

    def test_the_blob_reads_as_a_value_per_id(self):
        plist = proc3_plist(self.VALUES)
        self.assertEqual(decoded_values(plist), dict(enumerate(self.VALUES)))
        self.assertTrue(checkable(plist))

    def test_a_host_reporting_another_value_is_named_by_id(self):
        plist = proc3_plist(self.VALUES)
        found = check_state(plist, reporting({**dict(enumerate(self.VALUES)), 95: 5.0}))
        self.assertEqual(found.agreed, 99)
        self.assertEqual(found.differ, ["id 95 (p95): bytes 23.75, plug-in 5"])


if __name__ == "__main__":
    unittest.main()
