import pytest
from conftest import HOST, clock
from consolidation_support import SPEC, write

from norn.canonical.corrections import retract
from norn.consolidation.proposals import propose
from norn.consolidation.review import decide, serve
from norn.contracts.errors import NornError
from norn.contracts.evidence import Epistemic
from norn.integration.engine import Engine


def seeded(engine, values=("regressed", "regressed", "unchanged")):
    ids = [write(engine, f"d{i}", v) for i, v in enumerate(values)]
    return ids, propose(engine, SPEC, clock())


def test_accepted_and_rejected_histories_survive_reopen_and_raw_events_are_untouched(tmp_path):
    root = tmp_path / "store"
    with Engine(root, HOST, create=True) as engine:
        engine.access.bootstrap()
        ids, accepted = seeded(engine)
        before = engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]
        assert serve(engine, accepted, clock())["state"] == "NOT_APPROVED"
        decide(engine, accepted, "APPROVED", "checked", clock())
        write(engine, "late")
        rejected = propose(engine, SPEC, clock())
        decide(engine, rejected, "REJECTED", "not-needed", clock())
        events = engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]
        assert events == before + 1
    with Engine(root, HOST) as engine:
        served = serve(engine, accepted, clock())
        assert served["state"] == "APPROVED" and served["authorizes_action"] is False
        assert served["result"]["denominator"] == 3
        assert {s["atom_id"] for s in served["supports"]} == set(ids)
        assert serve(engine, rejected, clock()) == {"proposal": rejected, "state": "NOT_APPROVED"}
        with pytest.raises(NornError, match="IDEMPOTENCY_CONFLICT"):
            decide(engine, rejected, "APPROVED", "changed-my-mind", clock())


def test_approval_needs_two_sources_however_often_one_report_repeats(engine):
    for index in range(4):
        write(engine, f"c{index}", wording="Deploy one: latency regressed.")
    proposal = propose(engine, SPEC, clock())
    with pytest.raises(NornError, match="INSUFFICIENT_SOURCES"):
        decide(engine, proposal, "APPROVED", "repeated-a-lot", clock())


def test_approval_refuses_a_proposal_whose_support_was_retracted(engine):
    from conftest import TUESDAY

    ids, proposal = seeded(engine)
    retract(engine.registry, ids[0], TUESDAY.replace(year=2020), None, "wrong")
    with pytest.raises(NornError, match="STALE_PROPOSAL"):
        decide(engine, proposal, "APPROVED", "late", clock())


def test_a_direct_derived_atom_asserts_nothing_and_is_not_an_aggregate(engine):
    event = engine.write(
        __import__("consolidation_support").report("fake", origin=Epistemic.DERIVED_AGGREGATE)
    )
    assert engine.read(event["event_id"], clock()).serialize()["outcome"] == "NOT_ESTABLISHED"
    count = engine.db.connection.execute("SELECT count(*) FROM consolidation_proposals")
    assert count.fetchone()[0] == 0
