"""TR5 Stealth Limiter and Ozone 11 in the owner's sessions: `settings` reads each one's gain and ceiling
as the manifest records them, `tracking-chains --plan` makes each a bypassed Limiter, and
`replace-plugin --plugin Limiter --translate` writes a Limiter that `settings` reads back with both."""

import contextlib
import functools
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import _goldens
from logicxkit.cli import main

KEYS = _goldens.session_keys()
SONGS = _goldens.sessions(*KEYS)
SOURCES = {"tr5": "Ikmm/T532", "ozone": "iZtp/ZAOZ"}
PLUGINS = {"tr5": "TR5 Stealth Limiter", "ozone": "Ozone 11"}


def _run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = main(["logic", *argv])
    return rc, out.getvalue()


@functools.lru_cache(maxsize=None)
def _settings(path) -> list[dict]:
    rc, text = _run(["settings", str(path), "--json"])
    assert rc == 0, text
    return json.loads(text)


def _step(value: float) -> float:
    """The Limiter's 0.1 dB grid."""
    return round(round(value / 0.1) * 0.1, 4) + 0.0


def _present():
    for key in KEYS:
        if _goldens.path(key) is not None:
            yield key, _goldens.fact(key, "limiters")


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class LimiterSettingsTest(unittest.TestCase):
    def test_settings_reads_each_gain_and_ceiling(self):
        for key, want in _present():
            with self.subTest(key):
                self.assertIsNotNone(want, f"{key}: no limiters fact")
                found = _settings(_goldens.path(key))
                for kind, name in SOURCES.items():
                    got = sorted((round(e["settings"]["gain"], 4), round(e["settings"]["ceiling"], 4))
                                 for e in found if e["name"] == name and e.get("family") == "limiter")
                    self.assertEqual(got, sorted((round(f["gain"], 4), round(f["ceiling"], 4)) for f in want[kind]))


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class LimiterTrackingTest(unittest.TestCase):
    def test_every_one_becomes_a_bypassed_limiter_with_its_gain(self):
        for key, want in _present():
            with self.subTest(key):
                channels = sorted({e["channel"] for e in _settings(_goldens.path(key)) if e["name"] in SOURCES.values()})
                if not channels:
                    continue
                rc, text = _run(["tracking-chains", str(_goldens.path(key)), "--plan",
                                 *(a for c in channels for a in ("--channel", c))])
                self.assertEqual(rc, 0, text)
                for kind, plugin in PLUGINS.items():
                    swaps = re.findall(rf"slot \d+: {re.escape(plugin)} -> slot (\d+): Limiter in.*\n\s+Gain = (\S+)", text)
                    self.assertEqual(sorted(float(g) for _s, g in swaps), sorted(_step(f["gain"]) for f in want[kind]))
                    for slot, _g in swaps:
                        self.assertIn(f"slot {slot}: Limiter bypassed: it carries lookahead", text)


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class LimiterReplaceTest(unittest.TestCase):
    def test_the_written_limiter_reads_back_with_the_carried_gain_and_ceiling(self):
        done = set()
        for key, want in _present():
            for kind, name in SOURCES.items():
                if kind in done or not want[kind]:
                    continue
                slot = next(e for e in _settings(_goldens.path(key)) if e["name"] == name and e.get("family"))
                with self.subTest(key=key, source=kind), tempfile.TemporaryDirectory() as tmp:
                    rc, text = _run(["replace-plugin", str(_goldens.path(key)), "--channel", slot["channel"],
                                     "--at", str(slot["slot"]), "--plugin", "Limiter", "--translate", "--out", tmp])
                    self.assertEqual(rc, 0, text)
                    copy = next(Path(tmp).rglob("*.logicx"))
                    back = next(e for e in _settings(copy)
                                if e["channel"] == slot["channel"] and e["slot"] == slot["slot"])
                    self.assertEqual((back["plugin"], back["family"]), ("Limiter", "limiter"))
                    self.assertAlmostEqual(back["settings"]["gain"], _step(slot["settings"]["gain"]), places=4)
                    self.assertAlmostEqual(back["settings"]["ceiling"], _step(slot["settings"]["ceiling"]), places=4)
                    done.add(kind)
        self.assertEqual(done, set(SOURCES))


if __name__ == "__main__":
    unittest.main()
