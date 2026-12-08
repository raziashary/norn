"""P12-T01: every command is in a boundary, and every named test exists."""

import argparse
import ast
from pathlib import Path

from benchmark.failure_injection.threats import BOUNDARIES
from norn import cli

TESTS = Path(__file__).resolve().parent


def commands():
    return next(
        set(action.choices)
        for action in cli.parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    )


def defined(name):
    tree = ast.parse((TESTS / name).read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def test_every_command_belongs_to_a_boundary_and_no_other_is_named():
    named = {command for boundary in BOUNDARIES for command in boundary.commands}
    assert named == commands()


def test_every_named_test_exists_and_the_undefended_ones_say_so():
    for boundary in BOUNDARIES:
        assert boundary.positive, boundary.name
        assert boundary.attacks or boundary.undefended or boundary.untested, boundary.name
        for reference in (*boundary.positive, *boundary.attacks, *boundary.undefended):
            file, test = reference.split("::")
            assert test in defined(file), reference


def test_every_undefended_test_in_the_suite_is_listed():
    listed = {r.split("::")[1] for b in BOUNDARIES for r in b.undefended}
    written = {
        name
        for path in TESTS.glob("test_*.py")
        for name in defined(path.name)
        if name.startswith("test_undefended_")
    }
    assert written == listed, written ^ listed
