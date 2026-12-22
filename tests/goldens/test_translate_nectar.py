"""Nectar 4 in the owner's sessions: `settings` reads every instance's compressor and two EQs as the manifest records
them, and `tracking-chains --plan` makes each one's live modules Logic's own in the order its chain runs them, an EQ
mix under 100 % reported."""

import contextlib
import functools
import io
import json
import re
import unittest
from collections import Counter, defaultdict

import _goldens
from logicxkit.cli import main

KEYS = _goldens.session_keys()
SONGS = _goldens.sessions(*KEYS)
FAMILY = {"EQ 0": "eq", "Compressor 0": "compressor", "EQ 1": "eq"}


def _run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = main(["logic", *argv])
    return rc, out.getvalue()


@functools.lru_cache(maxsize=None)
def _slots(key: str) -> dict:
    """Each Nectar 4 slot's entries by (channel, slot), in the maps' order: compressor, EQ 0, EQ 1."""
    rc, text = _run(["settings", str(_goldens.path(key)), "--json"])
    assert rc == 0, text
    out = defaultdict(list)
    for e in json.loads(text):
        if e.get("plugin") == "Nectar 4":
            out[(e["channel"], e["slot"])].append(e)
    return dict(out)


def _present():
    for key in KEYS:
        if _goldens.path(key) is not None:
            yield key, _goldens.fact(key, "nectar")


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class NectarSettingsTest(unittest.TestCase):
    def test_every_instance_reads_as_its_state_holds_it(self):
        for key, want in _present():
            with self.subTest(key):
                self.assertIsNotNone(want, f"{key}: no nectar fact")
                got = Counter()
                for entries in _slots(key).values():
                    comp, eq0, eq1 = entries
                    self.assertEqual([e["family"] for e in entries], ["compressor", "eq", "eq"])
                    on = tuple(m for m, e in zip(("Compressor 0", "EQ 0", "EQ 1"), entries, strict=True)
                               if not any("bypassed" in n for n in e["notes"]))
                    got[(round(comp["settings"]["threshold"], 3), len(eq0["bands"]), len(eq1["bands"]),
                         round(eq1["mix"], 3), tuple(sorted(on)))] += 1
                self.assertEqual(got, Counter((round(f["threshold"], 3), f["bands"]["EQ 0"], f["bands"]["EQ 1"],
                                               round(f["eq1_mix"], 3), tuple(sorted(f["on"]))) for f in want))


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class NectarTrackingTest(unittest.TestCase):
    def test_each_becomes_its_live_modules_in_its_chains_order(self):
        for key, want in _present():
            if not want:
                continue
            with self.subTest(key):
                channels = sorted({ch for ch, _slot in _slots(key)})
                rc, text = _run(["tracking-chains", str(_goldens.path(key)), "--plan",
                                 *(a for c in channels for a in ("--channel", c))])
                self.assertEqual(rc, 0, text)
                made, current = Counter(), None
                for line in text.splitlines():
                    if (m := re.search(r"slot \d+: Nectar 4 -> slot \d+: (.+?) in", line)):
                        if current is not None:
                            made[tuple(current)] += 1
                        current = ["eq" if m.group(1) == "Channel EQ" else "compressor"]
                    elif (m := re.search(r"slot \d+: Nectar 4's (\w+) -> ", line)):
                        current.append(m.group(1))
                if current is not None:
                    made[tuple(current)] += 1
                self.assertEqual(made, Counter(tuple(FAMILY[m] for m in f["on"]) for f in want if f["on"]))
                mixed = sum(1 for f in want if "EQ 1" in f["on"] and f["eq1_mix"] < 100)
                self.assertEqual(len(re.findall(r"Nectar 4's EQ 1 mix \S+ has no analogue in Channel EQ", text)), mixed)


if __name__ == "__main__":
    unittest.main()
