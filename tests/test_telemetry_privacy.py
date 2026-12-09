"""P12-T08: the audit view, traces and error envelopes carry no text, names or identifiers."""

import ast
import json
import re
import socket
import sys
from pathlib import Path

import pytest
from conftest import HOST, TUESDAY, clock, request

from benchmark.failure_injection.erasure import occurrences
from norn import cli
from norn.contracts.errors import NornError
from norn.embedding import baseline
from norn.governance.access import HostIdentity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest
from norn.telemetry.audit import audit

CANARY = "ZoneCanary"
MODELS = Path(__file__).resolve().parents[1] / ".norn" / "models"
SOURCE = Path(__file__).resolve().parents[1] / "src" / "norn"
NETWORK = {"urllib", "http", "socket", "requests", "httpx", "groq", "openai"}
KEYS = {
    "commit_seq",
    "security_epoch",
    "publication",
    "events",
    "denials",
    "pending_purges",
    "grant_decisions",
    "refused_attempts",
    "refusal_log_full",
}


def test_the_search_finds_a_canary_however_it_is_written():
    assert occurrences(CANARY, {"deep": [{"text": f"in {CANARY}."}]})
    assert occurrences("é-canary", json.dumps({"text": "é-canary"}))
    assert not occurrences(CANARY, {"deep": ["nothing"]})


def test_the_audit_view_counts_without_naming(engine):
    assert audit(engine)["publication"] == "NONE"
    receipt = engine.write(request("occurrence-canary", place=CANARY))
    engine.access.grant("principal-canary", "READ")
    engine.project()
    assert audit(engine)["publication"] == "CURRENT"
    engine.deny(receipt["event_id"], "request-canary", "reason-canary")
    view = audit(engine)
    assert set(view) == KEYS and view["publication"] == "BEHIND"
    assert (view["events"], view["denials"]) == (1, 1) and view["pending_purges"] > 0
    texts = {"publication", "refusal_log_full"}
    assert all(type(v) is int for k, v in view.items() if k not in texts)
    for secret in (CANARY, "canary", receipt["event_id"], HOST.namespace.tenant):
        assert not occurrences(secret, view)
    with Engine(engine.root, HostIdentity(HOST.namespace, "principal-canary")) as reader:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            audit(reader)


def test_the_command_prints_the_same_view(engine, monkeypatch, capsys):
    engine.write(request(place=CANARY))
    namespace = HOST.namespace
    arguments = ["norn", "--store", str(engine.root), "--tenant", namespace.tenant]
    arguments += ["--workspace", namespace.workspace, "--partition", namespace.partition]
    monkeypatch.setattr(sys, "argv", [*arguments, "--principal", HOST.principal, "audit"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == audit(engine)


def test_a_recall_trace_holds_no_source_text(engine):
    engine.write(request(place=CANARY))
    engine.project()
    view = engine.recall(RecallRequest("parked", clock(valid=TUESDAY))).serialize()
    assert occurrences(CANARY, view["evidence"])
    assert not occurrences(CANARY, view["trace"])


def test_error_envelopes_do_not_echo_what_was_refused(engine, tmp_path, monkeypatch, capsys):
    payload = tmp_path / "write.json"
    payload.write_text(json.dumps({"content": CANARY, CANARY: CANARY}), encoding="utf-8")
    for arguments in (
        ["write", "--input", str(payload)],
        ["write", "--input", str(tmp_path / CANARY)],
        ["purge-status", CANARY],
        ["deny", CANARY, "--request-id", "r", "--reason", "x"],
    ):
        monkeypatch.setattr(sys, "argv", ["norn", "--store", str(engine.root), *arguments])
        assert cli.main() in (2, 3)
        answer = capsys.readouterr()
        assert not occurrences(CANARY, answer.out) and CANARY not in answer.err
        assert re.fullmatch(r"[0-9a-f]{32}", json.loads(answer.out)["correlation_id"])


def test_only_the_asset_fetcher_can_reach_a_network():
    """A static check of imports; the test below watches the sockets while commands run."""
    reaching = set()
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(name.split(".")[0] in NETWORK for name in names):
                reaching.add(path.relative_to(SOURCE).as_posix())
    assert reaching == {"embedding/assets.py"}


def test_a_refused_attempt_is_counted_for_the_operator(engine):
    engine.write(request())
    before, journal = audit(engine), engine.journal()
    with Engine(engine.root, HostIdentity(HOST.namespace, "stranger")) as stranger:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            stranger.journal()
    after = audit(engine)
    assert after["refused_attempts"] == before["refused_attempts"] + 1
    # The note is operator telemetry, never a canonical record.
    assert engine.journal() == journal and after["commit_seq"] == before["commit_seq"]


def test_the_local_commands_open_no_connection(engine, monkeypatch):
    """Traces and error envelopes print ``provider_calls: 0`` as a literal. This watches the paths
    run here; model worker processes are not watched."""
    opened = []

    def refuse(*args, **_kwargs):
        opened.append(args)
        raise OSError("no network in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    with pytest.raises(OSError):
        socket.create_connection(("example.invalid", 80))
    assert opened.pop()
    receipt = engine.write(request())
    engine.project()
    view = engine.recall(RecallRequest("parked", clock(valid=TUESDAY)))
    assert view.serialize()["trace"]["provider_calls"] == 0
    context(view)
    engine.read(receipt["event_id"], clock()).serialize()
    audit(engine)
    assert opened == []


def test_a_failed_model_call_is_visible_in_the_recall_trace(tmp_path, monkeypatch):
    query = RecallRequest("parked", clock(valid=TUESDAY), arm="R2", deadline_ms=120_000)
    with Engine(
        tmp_path / "dense", HOST, create=True, model_root=MODELS, enable_models=True
    ) as engine:
        engine.access.bootstrap()
        engine.write(request())
        engine.project()
        assert engine.recall(query).serialize()["evidence"]
        engine.close_models()

        def broken(*_args, **_kwargs):
            raise NornError("MODEL_WORKER_FAILED", "model")

        monkeypatch.setattr(baseline, "ModelWorker", broken)
        view = engine.recall(query).serialize()
    assert (view["status"], view["reason"]) == ("VERIFICATION_UNAVAILABLE", "MODEL_WORKER_FAILED")
    assert view["trace"]["usage"]["model_calls"] == 1
    assert view["trace"]["usage"]["model_tokens"] > 0
