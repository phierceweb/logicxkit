"""Reading a real save of a Logic before 11.2 says so on stderr, naming each such alternative and no other. Skips
without the owner's files."""

import contextlib
import io
import os
import unittest
from unittest import mock

import _goldens
from logicxkit.cli import main

SAVED = {"meter-song": {"000": 2000}, "stale-alt-before": {"000": 1771}}


@_goldens.needs(*SAVED)
class EarlierLogicLineTest(unittest.TestCase):
    @mock.patch.dict(os.environ, LOGICXKIT_NO_NOTICE="")
    def test_each_alternative_an_earlier_logic_saved_is_named(self):
        for key, words in SAVED.items():
            bundle, out, err = _goldens.path(key), io.StringIO(), io.StringIO()
            with self.subTest(key):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(main(["logic", "signature", str(bundle)]), 0)
                self.assertTrue(out.getvalue())
                self.assertEqual(err.getvalue(), "".join(
                    f"logicxkit: {bundle.name}, Alternatives/{name} was saved by an earlier Logic (file format {word}); "
                    "a command that reads it may miss track names\n" for name, word in words.items()))


if __name__ == "__main__":
    unittest.main()
