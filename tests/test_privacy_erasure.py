"""P12-T05: after a denial no reader releases the record, and the bytes are still there."""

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
from norn.projection import restore as restoring
from norn.retrieval.contracts import RecallRequest

CANARY = "ZoneCanary"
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
    restoring.restore(tmp_path / "backup", tmp_path / "restored", held, HOST)
    with Engine(tmp_path / "restored", HOST) as restored:
        again = readers(restored, secret, proposal, packet)
        refused(again.pop("read"))
        for name, read in again.items():
            assert not occurrences(CANARY, read()), name


def test_undefended_denied_bytes_stay_on_disk(engine, tmp_path):
    secret, *_ = prepared(engine, tmp_path)
    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    assert CANARY.encode() in engine.sources.read(secret["source_version"])
    assert CANARY.encode() in (engine.root / "canonical.sqlite3").read_bytes()


def test_undefended_a_context_already_handed_out_keeps_the_text(engine, tmp_path):
    secret, _proposal, handed_out, _packet = prepared(engine, tmp_path)
    engine.deny(secret["event_id"], "deny-secret", "synthetic")
    assert occurrences(CANARY, handed_out)
