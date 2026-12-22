"""The rule `docs/commands.md` and the CHANGELOG state for what a TR5 Stealth Limiter or an Ozone 11 carries into
Logic's Limiter. Each sentence is held here word for word beside the rule it states, written from the sentence alone,
and the rule is run through the carry `replace-plugin --translate` and `tracking-chains` make (`translation_of`, then
`left_behind_note`) over generated sources: gains and ceilings inside and past the Limiter's range, a left and right
that differ, a bypassed snapshot or Maximizer, and Ozone chains with every mix of other modules on and off."""

import itertools
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from logic.test_translate import native_payload
from logic.test_translate_limiter import OZONE, TR5, ozone, stealth

from logicxkit.logic._plugin_settings import left_behind_note, translation_of
from logicxkit.logic.services.stream.stream import HEADER

ROOT = Path(__file__).resolve().parents[2]
SENTENCE = ("TR5 Stealth Limiter and Ozone 11's Maximizer cross into Logic's Limiter as its Gain and Output Level, each "
            "set to the nearest 0.1 dB within the Limiter's range; the Limiter keeps its own Release and Lookahead, "
            "and every other Ozone 11 module that is on is named as not carried.")
WHERE = ("docs/commands.md", "CHANGELOG.md")
LEFT_RIGHT = "A TR5 Stealth Limiter whose left and right differ is reported, and its left carried."
LIMITER = SimpleNamespace(raw=bytes(HEADER) + native_payload([0.0] * 13, 199), label="Limiter")
RANGE = {"Gain": (-20.0, 20.0), "Output Level": (-10.0, 1.0)}
OTHERS = ("Equalizer", "Impact")


def _rule(source_gain: float, source_ceiling: float, on_others: tuple[str, ...]) -> tuple[dict, list[str]]:
    """What the sentence says the Limiter gets, and the names it says are left behind."""
    def nearest(value, name):
        lo, hi = RANGE[name]
        return round(round(min(max(value, lo), hi) / 0.1) * 0.1, 4) + 0.0
    return {"Gain": nearest(source_gain, "Gain"), "Output Level": nearest(source_ceiling, "Output Level")}, list(on_others)


def _carry(payload: bytes, source) -> tuple[dict, list[str]]:
    out = translation_of(payload, LIMITER, source=source)
    named = left_behind_note(payload, source)
    rest = re.match(r"^Ozone 11's (.*): on, not carried$", named[0]).group(1).split(", ") if named else []
    return out.values, rest


class SentenceTest(unittest.TestCase):
    def test_the_sentence_is_where_it_says(self):
        for doc in WHERE:
            text = " ".join((ROOT / doc).read_text().split())
            self.assertIn(SENTENCE, text, doc)
        self.assertIn(LEFT_RIGHT, " ".join((ROOT / "docs/commands.md").read_text().split()))


class RuleTest(unittest.TestCase):
    GAINS = (-25.0, -20.0, 0.0, 0.54, 2.0049, 19.96, 24.0)
    CEILINGS = (-12.0, -10.0, -0.3, -0.04, 0.0, 1.0, 3.0)

    def test_tr5_over_its_range_left_and_right_and_bypass(self):
        for gain, ceiling, right, bypass in itertools.product(self.GAINS, self.CEILINGS, (0.0, 1.5), ("0", "1")):
            payload = stealth(gain=(str(gain), str(gain + right)), level=(str(ceiling), str(ceiling)), bypass=bypass)
            with self.subTest(gain=gain, ceiling=ceiling, right=right, bypass=bypass):
                self.assertEqual(_carry(payload, TR5), _rule(gain, ceiling, ()))

    def test_tr5_left_and_right(self):
        for gain, ceiling in itertools.product(self.GAINS, self.CEILINGS):
            same = translation_of(stealth(gain=(str(gain),) * 2, level=(str(ceiling),) * 2), LIMITER, source=TR5)
            for right_gain, right_ceiling in itertools.product((gain, gain + 0.04, gain - 3.0), (ceiling, ceiling + 0.5)):
                out = translation_of(stealth(gain=(str(gain), str(right_gain)), level=(str(ceiling), str(right_ceiling))),
                                     LIMITER, source=TR5)
                differ = (right_gain, right_ceiling) != (gain, ceiling)
                with self.subTest(gain=gain, ceiling=ceiling, right=(right_gain, right_ceiling)):
                    self.assertEqual(out.values, _rule(gain, ceiling, ())[0])
                    reported = [n for n in out.notes if n not in same.notes]
                    self.assertEqual(len(reported) > 0, differ, out.notes)

    def test_ozone_over_its_range_and_every_mix_of_other_modules(self):
        for gain, ceiling in itertools.product(self.GAINS, self.CEILINGS):
            for n in range(len(OTHERS) + 1):
                for on in itertools.combinations(OTHERS, n):
                    for bypass in (False, True):
                        payload = ozone(gain=gain, margin=ceiling, bypass=bypass,
                                        chain=(*OTHERS, "Maximizer"), on=on)
                        with self.subTest(gain=gain, ceiling=ceiling, on=on, bypass=bypass):
                            self.assertEqual(_carry(payload, OZONE), _rule(gain, ceiling, on))


if __name__ == "__main__":
    unittest.main()
