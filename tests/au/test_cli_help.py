"""`logicxkit au`'s help: every command renders its own, no string garbles and no
argument goes unexplained."""

import unittest

import _cliwalk
from logicxkit.au import cli


class CliHelpTest(unittest.TestCase):
    def test_the_walker_reaches_every_command(self):
        names = {name for name, _parser in _cliwalk.parsers(cli.main)}
        self.assertLessEqual({"", "preset", "strip", "params", "tables"}, names)

    def test_no_help_string_carries_a_bare_percent(self):
        self.assertEqual(_cliwalk.bare_percents(cli.main), [])

    def test_no_help_prints_a_format_gone_wrong(self):
        self.assertEqual(_cliwalk.garbled(cli.main), [])

    def test_every_argument_says_what_it_is(self):
        self.assertEqual(_cliwalk.without_help(cli.main), [])

    def test_preset_names_the_files_it_decodes(self):
        """Not `.pst`: Logic's own is no plist, and `logic decode` reads it."""
        said = {f"{name} {a.dest}": a.help for name, a in _cliwalk.arguments(cli.main)}["preset file"]
        self.assertEqual(said, "a .ffp, .aupreset or extracted .plist")

    def test_every_command_renders_its_help(self):
        for name, parser in _cliwalk.parsers(cli.main):
            with self.subTest(name):
                self.assertIn("usage: logicxkit au", parser.format_help())


if __name__ == "__main__":
    unittest.main()
