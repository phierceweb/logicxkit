"""Every argument a command-line entry point declares, read from the parser it builds."""

import argparse
from unittest import mock


def parsers(main) -> list[tuple[str, argparse.ArgumentParser]]:
    """Every parser `main` builds, the top one first, as (command, parser); a nested one is `beats place`."""
    captured = []

    def grab(self, *_a, **_k):
        captured.append(self)
        raise SystemExit(0)

    with mock.patch.object(argparse.ArgumentParser, "parse_args", grab):
        try:
            main([])
        except SystemExit:
            pass

    def walk(name: str, parser):
        yield name, parser
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for child, sub in action.choices.items():
                    yield from walk(f"{name} {child}".strip(), sub)

    return list(walk("", captured[0]))


def arguments(main) -> list[tuple[str, argparse.Action]]:
    """Every argument of every subcommand and nested subcommand `main` builds, as (command, action)."""
    return [(name, action) for name, parser in parsers(main) for action in parser._actions
            if not isinstance(action, (argparse._HelpAction, argparse._SubParsersAction))]


def bare_percents(main) -> list[str]:
    """The arguments whose help holds a `%` argparse would take as a format: neither `%%` nor `%(name)s`."""
    return [f"{name} {_label(a)}" for name, a in arguments(main)
            if "%" in (a.help or "").replace("%%", "").replace("%(", "")]


def without_help(main) -> list[str]:
    """The arguments `--help` lists with no word about them, or leaves out, and the commands it does."""
    bare = [f"{name} {_label(a)}" for name, a in arguments(main)
            if not (isinstance(a.help, str) and a.help.strip()) or a.help == argparse.SUPPRESS]
    for name, parser in parsers(main):
        for commands in (a for a in parser._actions if isinstance(a, argparse._SubParsersAction)):
            said = {c.dest for c in commands._choices_actions if c.help and c.help.strip() and c.help != argparse.SUPPRESS}
            bare += [f"{name} {child}".strip() for child in commands.choices if child not in said]
    return bare


def garbled(main) -> list[str]:
    """The commands whose `--help` prints a format gone wrong: a doubled percent, a default that is not there,
    or argparse's own table in place of a `%`."""
    return [f"{name}: {mark}" for name, parser in parsers(main) for mark in ("%%", "None", "option_strings")
            if mark in parser.format_help()]


def _label(action: argparse.Action) -> str:
    return action.option_strings[-1] if action.option_strings else action.dest
