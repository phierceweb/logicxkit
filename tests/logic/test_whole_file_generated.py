"""`whole_problem` over generated files whose answer is known from how each was made: a header, records of random
sizes, and then nothing, or one change. A change that breaks the count or the chain of records is named; one
inside a record, in a header word the check does not read, or that joins two records into one, is not."""

import random
import struct
import unittest

from _records import HDR, rec

from logicxkit.logic.services.stream.validate import whole_problem

SEED, CASES = 20261214, 12000
HEAD, COUNT_AT, SIZE_AT = 24, 16, 28        # the file header, its count, a record's size word
NOT_READ = (6, 8, 12, 20)                   # header words the check leaves alone
NO_PROJECT, SHORT, LONG, STOPS = "not a Logic project file", "cut short: ", "its header counts ", "its records stop at "


def made(rng: random.Random) -> tuple[bytes, list[int]]:
    """A whole file and where each of its records starts."""
    records = [rec(rng.randbytes(4), rng.randrange(1 << 16), rng.randrange(1 << 16), rng.randbytes(rng.choice(
        (0, 1, 4, 35, 36, 37, rng.randrange(400))))) for _ in range(rng.randrange(1, 12))]
    starts, at = [], HEAD
    for r in records:
        starts.append(at)
        at += len(r)
    head = bytearray(rng.randbytes(HEAD))
    head[:4] = bytes.fromhex("2347c0ab")
    struct.pack_into("<H", head, 4, rng.choice((1771, 2000, 2511, 2513, 2514)))
    struct.pack_into("<I", head, COUNT_AT, at - HEAD)
    return bytes(head) + b"".join(records), starts


def put(data: bytes, at: int, word: int) -> bytes:
    return data[:at] + struct.pack("<I", word) + data[at + 4:]


def recounted(data: bytes) -> bytes:
    return put(data, COUNT_AT, len(data) - HEAD)


def change(rng: random.Random, kind: str, data: bytes, starts: list[int]) -> tuple[bytes, str | None]:
    """``data`` with one change of ``kind`` -> it, and how the check's answer starts (None: whole)."""
    end = [*starts[1:], len(data)]
    i = rng.randrange(len(starts))
    if kind == "whole":
        return data, None
    if kind == "cut":
        n = rng.randrange(len(data))
        return data[:n], NO_PROJECT if n < HEAD else SHORT
    if kind == "cut and counted again":                       # inside a record: the count agrees, the chain does not
        inside = [n for n in range(HEAD + 1, len(data)) if n not in starts]
        return recounted(data[:rng.choice(inside)]), STOPS
    if kind == "cut between records and counted again":
        return recounted(data[:starts[i]]), None
    if kind == "bytes after the end":
        return data + rng.randbytes(rng.randrange(1, 60)), LONG
    if kind == "another signature":
        at = rng.randrange(4)
        return data[:at] + bytes([data[at] ^ rng.randrange(1, 256)]) + data[at + 1:], NO_PROJECT
    if kind == "another count":
        counted = len(data) - HEAD
        word = rng.choice([w for w in (0, counted - 1, counted + 1, 0xFFFFFFFF, rng.randrange(1 << 32)) if w != counted])
        return put(data, COUNT_AT, word), SHORT if word > counted else LONG
    if kind == "a size past the end":
        most = len(data) - starts[i] - HDR
        return put(data, starts[i] + SIZE_AT, rng.choice((most + 1, 0xFFFFFFFF, rng.randrange(most + 1, 1 << 32)))), STOPS
    if kind == "a size that takes in the next records":
        return put(data, starts[i] + SIZE_AT, rng.choice(end[i:]) - starts[i] - HDR), None
    if kind == "inside a record":
        full = [k for k in range(len(starts)) if end[k] - starts[k] > HDR]
        if not full:
            return data, None
        k = rng.choice(full)
        at = rng.randrange(starts[k] + HDR, end[k])
        return data[:at] + rng.randbytes(1) + data[at + 1:], None
    if kind == "a record's tag, owner or key":
        at = starts[i] + rng.choice((0, 1, 2, 3, 14, 15, 18, 19))
        return data[:at] + rng.randbytes(1) + data[at + 1:], None
    assert kind == "a header word not read"
    at = rng.choice(NOT_READ)
    return data[:at] + rng.randbytes(2) + data[at + 2:], None


KINDS = ("whole", "cut", "cut and counted again", "cut between records and counted again", "bytes after the end",
         "another signature", "another count", "a size past the end", "a size that takes in the next records",
         "inside a record", "a record's tag, owner or key", "a header word not read")


class GeneratedFilesTest(unittest.TestCase):
    def test_every_file_is_judged_as_it_was_made(self):
        rng, seen, wrong = random.Random(SEED), dict.fromkeys(KINDS, 0), []
        for n in range(CASES):
            kind = KINDS[n % len(KINDS)]
            data, says = change(rng, kind, *made(rng))
            found = whole_problem(data)
            seen[kind] += 1
            if (found is None) != (says is None) or not (found or "").startswith(says or ""):
                wrong.append((kind, len(data), says, found))
        self.assertEqual(wrong[:5], [], f"{len(wrong)} of {CASES}")
        self.assertEqual(set(seen.values()), {CASES // len(KINDS)})


if __name__ == "__main__":
    unittest.main()
