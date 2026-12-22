"""Every iZotope state in the owner's sessions read from the file alone: each product's header,
the module chain, and which Nectar 4 modules are on, against the facts the manifest records."""

import collections
import unittest

import _goldens
from logicxkit.au.services.aupreset import parse_au_state
from logicxkit.au.services.embed import find_au_plists
from logicxkit.au.services.izotope import chain, modules, parse_izotope
from logicxkit.logicx import project_data

KEYS = _goldens.session_keys()
SONGS = _goldens.sessions(*KEYS)


def _read(key: str) -> dict:
    states, chains, nectar = collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter()
    for _off, pl in find_au_plists(project_data(_goldens.path(key))):
        if "manufacturer" not in pl or parse_au_state(pl).manufacturer != "iZtp":
            continue
        sub = parse_au_state(pl).subtype
        doc = parse_izotope(pl["data"])
        states[sub] += 1
        if (names := chain(doc)) is not None:
            chains[sub][", ".join(names)] += 1
        if sub == "NctZ":
            nectar[", ".join(m["module"] for m in modules(doc) if m["on"])] += 1
    return {"states": dict(states), "chains": {k: dict(v) for k, v in chains.items()}, "nectar_on": dict(nectar)}


@unittest.skipUnless(SONGS, "no owner's session on this machine")
class IzotopeReadTest(unittest.TestCase):
    def test_every_state_reads_as_the_manifest_records(self):
        for key in KEYS:
            if _goldens.path(key) is None:
                continue
            with self.subTest(key):
                want = _goldens.fact(key, "izotope")
                self.assertIsNotNone(want, f"{key}: no izotope fact")
                self.assertEqual(_read(key), want)


if __name__ == "__main__":
    unittest.main()
