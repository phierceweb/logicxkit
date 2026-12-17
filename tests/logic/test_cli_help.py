"""`logicxkit logic`'s help: every command renders its own, no string garbles and no
argument goes unexplained."""

import unittest

import _cliwalk
from logicxkit.logic import cli


class CliHelpTest(unittest.TestCase):
    def test_the_walker_reaches_every_command(self):
        names = {name for name, _parser in _cliwalk.parsers(cli.main)}
        self.assertLessEqual({"", "midi", "beats", "beats place", "beats compose", "beats generate"}, names)

    def test_no_help_string_carries_a_bare_percent(self):
        self.assertEqual(_cliwalk.bare_percents(cli.main), [])

    def test_no_help_prints_a_format_gone_wrong(self):
        self.assertEqual(_cliwalk.garbled(cli.main), [])

    def test_every_argument_says_what_it_is(self):
        self.assertEqual(_cliwalk.without_help(cli.main), [])

    def test_donors_says_it_takes_strips_as_well_as_a_project(self):
        said = {f"{name} {a.dest}": a.help for name, a in _cliwalk.arguments(cli.main)}["donors project"]
        self.assertEqual(said, "a .logicx, a .cst or a folder of .cst strips")

    def test_every_command_renders_its_help(self):
        for name, parser in _cliwalk.parsers(cli.main):
            with self.subTest(name):
                self.assertIn("usage: logicxkit logic", parser.format_help())


if __name__ == "__main__":
    unittest.main()
