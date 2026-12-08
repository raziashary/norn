"""P12-T04: hostile input through the command line is refused and changes nothing."""

import ast
import json
import sys
from pathlib import Path

import pytest
from conftest import HOST

from benchmark.failure_injection.malformed import hostile_recalls, hostile_writes, write_payload
from norn import cli
from norn.contracts.errors import NornError
from norn.embedding import checkpoint
from norn.integration.engine import Engine

SOURCE = Path(__file__).resolve().parents[1] / "src" / "norn"
MODELS = Path(__file__).resolve().parents[1] / ".norn" / "models"
# The code each case is refused with, so a refusal for another reason does not pass.
WRITE_CODES = {
    "atoms_not_a_list": "INVALID_FIELDS",
    "content_not_text": "INVALID_FIELDS",
    "deeply_nested": "INVALID_REQUEST",
    "naive_time": "NAIVE_TIME",
    "negative_span": "INVALID_CONTRACT",
    "nested_qualifier": "INVALID_CONTRACT",
    "not_a_number": "INVALID_CONTRACT",
    "not_an_object": "INVALID_FIELDS",
    "not_json": "INVALID_REQUEST",
    "nul_in_label": "INVALID_LABEL",
    "oversized_content": "INVALID_CONTRACT",
    "oversized_file": "REQUEST_BUDGET",
    "oversized_label": "INVALID_LABEL",
    "qualifiers_not_an_object": "INVALID_QUALIFIERS",
    "span_beyond_source": "INVALID_SPAN",
    "span_not_a_number": "INVALID_CONTRACT",
    "too_many_qualifiers": "INVALID_QUALIFIERS",
    "unanchored_subject": "UNANCHORED_SUBJECT",
    "unanchored_value": "UNANCHORED_VALUE",
    "unknown_field": "INVALID_FIELDS",
    "unknown_origin": "INVALID_REQUEST",
    "unknown_relation": "INVALID_CONTRACT",
    "value_without_tag": "INVALID_FIELDS",
    "wrong_schema": "UNSUPPORTED_SCHEMA",
}
RECALL_CODES = {
    "fields_not_a_list": "INVALID_FIELDS",
    "huge_limit": "INVALID_CONTRACT",
    "huge_scan": "INVALID_CONTRACT",
    "huge_text": "INVALID_CONTRACT",
    "no_clock": "INVALID_FIELDS",
    "unknown_arm": "UNSUPPORTED_ARM",
    "unknown_field": "INVALID_FIELDS",
}
UNSAFE_CALLS = {"eval", "exec", "compile", "__import__"}
ARRAY_LOADERS = {"torch", "np", "numpy"}
UNSAFE_MODULES = {"pickle", "marshal", "shelve", "yaml", "joblib", "dill", "importlib"}


@pytest.fixture
def norn(tmp_path, monkeypatch, capsys):
    def run(*arguments):
        monkeypatch.setattr(sys, "argv", ["norn", "--store", str(tmp_path / "store"), *arguments])
        code = cli.main()
        return code, json.loads(capsys.readouterr().out)

    assert run("init")[0] == 0
    return run


def state(norn):
    code, page = norn("journal", "--limit", "100")
    assert code == 0
    return page


def save(tmp_path, name, raw):
    path = tmp_path / f"{name}.json"
    path.write_text(raw, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("name", sorted(hostile_writes()))
def test_a_hostile_write_is_refused_and_leaves_the_store_unchanged(norn, tmp_path, name):
    before = state(norn)
    code, answer = norn("write", "--input", save(tmp_path, name, hostile_writes()[name]))
    assert (code, answer["error"]) == (2, WRITE_CODES[name])
    assert set(answer) >= {"error", "stage", "partial_result_valid"}
    assert state(norn) == before


def test_the_same_command_accepts_a_normal_write_and_stores_sql_text_literally(norn, tmp_path):
    hostile = "Alex'); DROP TABLE events;--"
    fragment = "DROP TABLE events;--"
    payload = write_payload(content=hostile)
    payload["atoms"][0].update(
        subject="Alex", end=len(hostile), value={"tag": "TEXT", "value": fragment}
    )
    code, receipt = norn("write", "--input", save(tmp_path, "sql", json.dumps(payload)))
    assert code == 0, receipt
    code, view = norn(
        "read",
        receipt["event_id"],
        "--evaluation-time",
        "2030-01-01T00:00:00Z",
        "--timezone",
        "UTC",
        "--basis",
        "VALID_TIME",
        "--valid-at",
        "2026-01-06T09:00:00Z",
        "--knowledge-at",
        "2030-01-01T00:00:00Z",
    )
    assert code == 0
    assert view["atoms"][0]["citations"][0]["text"] == hostile
    assert view["atoms"][0]["value"]["value"] == fragment
    assert norn("journal")[0] == 0


@pytest.mark.parametrize(
    "arguments",
    [
        ("journal", "--after", "-1"),
        ("journal", "--limit", "1000000000000000000000"),
        (
            "read",
            "x",
            "--evaluation-time",
            "now",
            "--timezone",
            "UTC",
            "--basis",
            "VALID_TIME",
            "--valid-at",
            "now",
            "--knowledge-at",
            "now",
        ),
        ("deny", "event_x", "--request-id", "r" * 5000, "--reason", "wrong"),
        ("grant", "name\x00", "READ"),
        ("purge-status", "' OR 1=1 --"),
    ],
)
def test_hostile_arguments_are_refused_and_leave_the_store_unchanged(norn, arguments):
    before = state(norn)
    code, answer = norn(*arguments)
    assert code == 2, answer
    assert state(norn) == before


@pytest.mark.parametrize("name", sorted(hostile_recalls()))
def test_a_hostile_recall_is_refused(norn, tmp_path, name):
    good = (
        '{"text": "parked", "clock": '
        + json.dumps(json.loads(hostile_recalls()["unknown_field"])["clock"])
        + "}"
    )
    assert norn("recall", "--input", save(tmp_path, "good", good))[0] == 0
    code, answer = norn("recall", "--input", save(tmp_path, name, hostile_recalls()[name]))
    assert (code, answer["error"]) == (2, RECALL_CODES[name])
    assert set(answer) >= {"error", "stage", "partial_result_valid"}


def unsafe(tree):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else None
            if name in UNSAFE_CALLS:
                found.append(name)
            if isinstance(node.func, ast.Attribute) and node.func.attr == "load":
                owner = getattr(node.func.value, "id", "")
                if owner in ARRAY_LOADERS:
                    found.append(f"{owner}.load")
        if isinstance(node, ast.keyword) and node.arg == "allow_pickle":
            if not (isinstance(node.value, ast.Constant) and node.value.value is False):
                found.append("allow_pickle")
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] in UNSAFE_MODULES]
        if isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in UNSAFE_MODULES:
                found.append(node.module)
            elif root in ARRAY_LOADERS and any(alias.name == "load" for alias in node.names):
                found.append(f"{root}.load")
    return found


def test_the_runtime_calls_no_code_loader():
    sample = ast.parse(
        "import pickle\neval('1')\ntorch.load(x)\n"
        "from yaml import load\nnp.load(p, allow_pickle=True)\nfrom numpy import load"
    )
    found = ["allow_pickle", "eval", "np.load", "numpy.load", "pickle", "torch.load", "yaml"]
    assert sorted(unsafe(sample)) == found
    offenders = {
        str(path.relative_to(SOURCE)): found
        for path in SOURCE.rglob("*.py")
        if (found := unsafe(ast.parse(path.read_text(encoding="utf-8"))))
    }
    assert offenders == {}


def trained(tmp_path, variant="B3"):
    from test_binding import batch

    from norn.embedding.binding import BindingModel
    from norn.embedding.checkpoint import save as store
    from norn.embedding.training import train

    model = BindingModel(variant)
    path = tmp_path / f"{variant}.json"
    store(path, model, train(model, (batch(),), seed=11, updates=2), "0" * 64)
    return path


def published(engine):
    root = engine.root / "projections"
    return {p.name: p.read_bytes() for p in root.iterdir()} if root.exists() else {}


def test_an_oversized_or_mismatched_checkpoint_publishes_nothing(tmp_path):
    good = trained(tmp_path)
    huge = tmp_path / "huge.json"
    huge.write_bytes(b" " * 2_000_000)
    with Engine(
        tmp_path / "binding", HOST, create=True, model_root=MODELS, enable_models=True
    ) as engine:
        engine.access.bootstrap()
        for path, variant, code in (
            (huge, "B3", "CHECKPOINT_BUDGET"),
            (good, "B4", "CHECKPOINT_VARIANT_MISMATCH"),
        ):
            with pytest.raises(NornError, match=code):
                engine.project_binding(variant, path)
        assert published(engine) == {}
        # The same call with the right file publishes it.
        engine.project_binding("B3", good)
        assert good.read_bytes() in published(engine).values()


def test_a_checkpoint_swapped_after_loading_is_refused_and_never_published(tmp_path, monkeypatch):
    good = trained(tmp_path)
    original = checkpoint.load

    def load_then_swap(path):
        loaded = original(path)
        path.write_bytes(b"swapped-canary")
        return loaded

    monkeypatch.setattr(checkpoint, "load", load_then_swap)
    with Engine(
        tmp_path / "binding", HOST, create=True, model_root=MODELS, enable_models=True
    ) as engine:
        engine.access.bootstrap()
        with pytest.raises(NornError, match="CHECKPOINT_SOURCE_CHANGED"):
            engine.project_binding("B3", good)
        assert b"swapped-canary" not in published(engine).values()


def test_every_hostile_case_has_its_expected_code():
    assert set(WRITE_CODES) == set(hostile_writes())
    assert set(RECALL_CODES) == set(hostile_recalls())
