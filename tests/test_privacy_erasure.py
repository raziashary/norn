"""P12-T05: after a denial no reader releases the record, and the bytes are still there."""

from pathlib import Path

import pytest
from conftest import HOST, TUESDAY, clock, request

from benchmark.failure_injection.erasure import occurrences
from norn.consolidation import proposals, review
from norn.consolidation.aggregates import AggregateSpec
from norn.contracts.errors import NornError
from norn.governance.deletion import purge_status
from norn.integration import continuity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.projection import local
from norn.projection import restore as restoring
from norn.retrieval.contracts import RecallRequest

CANARY = "ZoneCanary"
MODELS = Path(__file__).resolve().parents[1] / ".norn" / "models"
SPEC = AggregateSpec("parking", "parked_in", TUESDAY.replace(day=1), TUESDAY.replace(day=28))


def asked():
    return RecallRequest("parked", clock(valid=TUESDAY))


def refused(call):
    with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
        call()


def prepared(engine, tmp_path):
    secret = engine.write(request("secret", place=CANARY))
    engine.write(request("other", place="ZoneB"))
    proposal = proposals.propose(engine, SPEC, clock(valid=TUESDAY))
    review.decide(engine, proposal, "APPROVED", "checked", clock(valid=TUESDAY))
    engine.project()
    handed_out = context(engine.recall(asked()))
    packet = continuity.pack(engine, handed_out, goal="find the car")
    engine.backup(tmp_path / "backup")
    return secret, proposal, handed_out, packet


def readers(engine, secret, proposal, packet):
    return {
        "read": lambda: engine.read(secret["event_id"], clock()).serialize(),
        "recall": lambda: engine.recall(asked()).serialize(),
        "context": lambda: context(engine.recall(asked())),
        "resume": lambda: continuity.resume(engine, packet, clock(valid=TUESDAY)),
        "aggregate": lambda: review.serve(engine, proposal, clock(valid=TUESDAY)),
    }


def test_every_reader_releases_the_record_before_the_denial_and_none_after(engine, tmp_path):
    secret, proposal, _handed_out, packet = prepared(engine, tmp_path)
    paths = readers(engine, secret, proposal, packet)
    for name, read in paths.items():
        assert occurrences(CANARY, read()), name
    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    engine.project()
    refused(paths.pop("read"))
    for name, read in paths.items():
        assert not occurrences(CANARY, read()), name
    status = purge_status(engine.registry, "deny-secret")
    assert status["physical_purge_complete"] is False
    assert {o["status"] for o in status["obligations"]} == {"PENDING"}
    held = restoring.ledger(engine)
    assert not occurrences(CANARY, held)
    receipt = restoring.restore(tmp_path / "backup", tmp_path / "restored", held, HOST)
    assert not occurrences(CANARY, receipt)
    with Engine(tmp_path / "restored", HOST) as restored:
        again = readers(restored, secret, proposal, packet)
        refused(again.pop("read"))
        for name, read in again.items():
            assert not occurrences(CANARY, read()), name


def test_undefended_denied_bytes_stay_on_disk(engine, tmp_path):
    secret, *_ = prepared(engine, tmp_path)
    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    assert CANARY.encode() in engine.sources.read(secret["source_version"])
    held = b"".join(p.read_bytes() for p in engine.root.glob("canonical.sqlite3*"))
    assert CANARY.encode() in held


def test_undefended_a_context_already_handed_out_keeps_the_text(engine, tmp_path):
    secret, _proposal, handed_out, _packet = prepared(engine, tmp_path)
    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    assert occurrences(CANARY, handed_out)


def test_a_denial_while_publication_is_down_stays_denied_after_the_rebuild(engine, monkeypatch):
    secret = engine.write(request("secret", place=CANARY))
    engine.write(request("other", place="ZoneB"))
    engine.project()
    assert occurrences(CANARY, engine.recall(asked()).serialize())

    def down(*_args, **_kwargs):
        raise NornError("PUBLICATION_DOWN")

    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    with monkeypatch.context() as patch:
        patch.setattr(local, "readback", down)
        with pytest.raises(NornError, match="PUBLICATION_DOWN"):
            engine.project()
        assert not occurrences(CANARY, engine.recall(asked()).serialize())
    engine.project()
    view = engine.recall(asked()).serialize()
    assert view["evidence"] and not occurrences(CANARY, view)


def test_a_binding_projection_releases_nothing_after_a_denial(tmp_path):
    query = RecallRequest(
        "parked", clock(valid=TUESDAY), requested_fields=("parked_in",), deadline_ms=120_000
    )
    with Engine(
        tmp_path / "binding", HOST, create=True, model_root=MODELS, enable_models=True
    ) as engine:
        engine.access.bootstrap()
        secret = engine.write(request("secret", place=CANARY))
        engine.write(request("other", place="ZoneB"))
        engine.project_binding("B0")
        assert occurrences(CANARY, engine.recall_binding(query, "B0").serialize())
        engine.deny(secret["event_id"], "deny-secret", "synthetic")
        assert not occurrences(CANARY, engine.recall_binding(query, "B0").serialize())
        engine.project_binding("B0")
        rebuilt = engine.recall_binding(query, "B0").serialize()
        assert occurrences("ZoneB", rebuilt) and not occurrences(CANARY, rebuilt)
