"""Runs tests/test_graph_cli.py::scenario against the installed wheel (P06-T11, E-P06-020).

Usage: <venv python> -I p06_t11_wheel_proof.py <repo root> [<model root>]
The wheel's interpreter has no pytest or benchmark, so the scenario function and its two constants
are lifted from the test file by name and run here against the installed ``norn`` package.
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import norn
from norn.graph import retention

assert "site-packages" in norn.__file__, norn.__file__
source = (Path(sys.argv[1]) / "tests" / "test_graph_cli.py").read_text(encoding="utf-8")
CONSTANTS = ("CLOCK", "ENABLE_ATTEMPTS")


def wanted(node: ast.stmt) -> bool:
    if isinstance(node, ast.Assign):
        return any(getattr(t, "id", "") in CONSTANTS for t in node.targets)
    return isinstance(node, ast.FunctionDef) and node.name == "scenario"


module = ast.Module(body=[n for n in ast.parse(source).body if wanted(n)], type_ignores=[])
namespace = {
    "json": json,
    "os": os,
    "subprocess": subprocess,
    "sys": sys,
    "Path": Path,
    "retention": retention,
}
exec(compile(module, "scenario", "exec"), namespace)
models = Path(sys.argv[2]) if len(sys.argv) > 2 else None
with tempfile.TemporaryDirectory(prefix="norn-t11-wheel-") as directory:
    result = namespace["scenario"](sys.executable, Path(directory), models)
print(
    json.dumps({**result, "norn_file": norn.__file__, "version": norn.__version__}, sort_keys=True)
)
