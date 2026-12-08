"""P12-T07: oversized limits are refused and a stopped query releases nothing."""

import json
import sys
import time
from threading import Event

import pytest
from conftest import HOST, TUESDAY, clock, request

from benchmark.failure_injection.acl_races import between
from benchmark.failure_injection.exhaustion import HOSTILE_LIMITS
from norn import cli
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import NornError
from norn.contracts.identity import Namespace
from norn.embedding import baseline
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.retrieval import service
from norn.retrieval.contracts import RecallRequest


def asked(**limits):
    return RecallRequest("parked", clock(valid=TUESDAY), **limits)


def filled(engine, places=("ZoneA", "ZoneB", "ZoneC")):
    for place in places:
        engine.write(request(place.lower(), place=place))
    engine.project()
    return engine


@pytest.mark.parametrize("name", sorted(HOSTILE_LIMITS))
def test_a_limit_outside_the_allowed_range_is_refused(name):
    assert asked()
    with pytest.raises(NornError, match="INVALID_CONTRACT"):
        asked(**HOSTILE_LIMITS[name])


def test_a_scan_limit_below_the_corpus_is_reported_and_not_called_complete(engine):
    full = filled(engine).recall(asked()).serialize()
    assert full["coverage"] == "CONSISTENT_READY" and len(full["evidence"]) == 3
    cut = engine.recall(asked(max_scan_records=1)).serialize()
    assert cut["coverage"] != "CONSISTENT_READY"
    assert cut["status"] == "VERIFICATION_UNAVAILABLE"


def test_a_query_cancelled_before_it_starts_is_refused(engine):
    filled(engine)
    cancelled = Event()
    cancelled.set()
    with pytest.raises(NornError, match="QUERY_CANCELLED"):
        engine.recall(asked(), cancelled=cancelled)


def test_a_query_cancelled_midway_returns_a_normal_document_with_no_evidence(engine, monkeypatch):
    filled(engine)
    cancelled = Event()
    monkeypatch.setattr(service, "assemble_hits", between(service.assemble_hits, cancelled.set))
    view = engine.recall(asked(), cancelled=cancelled).serialize()
    assert (view["status"], view["reason"]) == ("VERIFICATION_UNAVAILABLE", "QUERY_CANCELLED")
    assert view["evidence"] == []


def test_a_query_past_its_deadline_exits_zero_with_no_evidence(
    engine, tmp_path, monkeypatch, capsys
):
    filled(engine)
    clocked = {
        "evaluation_time": "2030-01-01T00:00:00Z",
        "timezone": "UTC",
        "basis": "VALID_TIME",
        "valid_at": "2026-10-20T09:00:00Z",
        "knowledge_at": "2030-01-01T00:00:00Z",
    }
    payload = tmp_path / "recall.json"
    payload.write_text(
        json.dumps({"text": "parked", "clock": clocked, "deadline_ms": 2000}), encoding="utf-8"
    )
    namespace = HOST.namespace
    argv = ["norn", "--store", str(engine.root), "--tenant", namespace.tenant]
    argv += ["--workspace", namespace.workspace, "--partition", namespace.partition]
    argv += ["--principal", HOST.principal, "recall", "--input", str(payload)]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(
        service, "assemble_hits", between(service.assemble_hits, lambda: time.sleep(2.1))
    )
    assert cli.main() == 0
    view = json.loads(capsys.readouterr().out)
    assert (view["status"], view["reason"]) == ("VERIFICATION_UNAVAILABLE", "QUERY_DEADLINE")
    assert view["evidence"] == []


def test_another_tenants_size_does_not_change_this_tenants_counts(tmp_path):
    root, counted = tmp_path / "shared", []
    mine = HostIdentity(HOST.namespace, "operator")
    other = HostIdentity(Namespace("other", "workspace", "local"), "operator")
    with Engine(root, mine, create=True) as engine:
        engine.access.bootstrap()
        filled(engine)
        counted.append(engine.recall(asked()).serialize()["trace"]["stage_counts"])
    with Engine(root, other) as engine:
        engine.access.bootstrap()
        filled(engine, tuple(f"Zone{n}" for n in range(30)))
    with Engine(root, mine) as engine:
        counted.append(engine.recall(asked()).serialize()["trace"]["stage_counts"])
    assert counted[0] == counted[1] and counted[0]["eligible"] == 3


def test_a_failed_model_call_is_counted_with_its_whole_reservation(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise NornError("MODEL_WORKER_FAILED", "model")

    monkeypatch.setattr(baseline, "ModelWorker", broken)
    models = baseline.LocalModels(tmp_path, enabled=True)
    budget = QueryBudget(30_000, max_model_calls=1)
    with pytest.raises(NornError, match="MODEL_WORKER_FAILED"):
        models.infer("encoder", ("one",), budget)
    assert budget.model_calls == 1 and budget.model_tokens > 0
    with pytest.raises(NornError, match="MODEL_CALL_BUDGET"):
        models.infer("encoder", ("two",), budget)


def test_a_failed_model_call_closes_its_worker_and_is_not_retried(tmp_path, monkeypatch):
    made = []

    class Worker:
        def __init__(self, _root, kind, **_options):
            self.kind, self.calls, self.closed = kind, 0, False
            made.append(self)

        def call(self, *_args, **_options):
            self.calls += 1
            raise NornError("MODEL_DEADLINE", "model")

        def close(self):
            self.closed = True

    monkeypatch.setattr(baseline, "ModelWorker", Worker)
    with pytest.raises(NornError, match="MODEL_DEADLINE"):
        baseline.LocalModels(tmp_path, enabled=True).infer("encoder", ("one",), QueryBudget(30_000))
    assert [(w.calls, w.closed) for w in made] == [(1, True)]
