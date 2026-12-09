import json

import pytest
from conftest import TUESDAY, clock
from consolidation_support import SPEC, report, write

from norn.canonical.corrections import CorrectionRequest, retract
from norn.consolidation.aggregates import compute
from norn.consolidation.invalidation import pending_rederivation, rederive
from norn.consolidation.proposals import propose, summarize
from norn.consolidation.review import decide, serve
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine


def approved(engine):
    ids = [write(engine, f"d{i}", hour=i) for i in range(3)]
    proposal = propose(engine, SPEC, clock())
    decide(engine, proposal, "APPROVED", "checked", clock())
    assert serve(engine, proposal, clock())["state"] == "APPROVED"
    return ids, proposal


def event_of(engine, atom):
    return engine.db.connection.execute(
        "SELECT event_id FROM atoms WHERE id=?", (atom,)
    ).fetchone()[0]


def test_a_retraction_stales_the_aggregate_at_once_and_rederiving_needs_review(engine):
    ids, proposal = approved(engine)
    retract(engine.registry, ids[0], TUESDAY.replace(year=2020), None, "wrong")
    assert serve(engine, proposal, clock()) == {"proposal": proposal, "state": "STALE"}
    assert pending_rederivation(engine, clock()) == [proposal]
    fresh = rederive(engine, proposal, clock())
    assert fresh != proposal and rederive(engine, proposal, clock()) == fresh
    assert serve(engine, fresh, clock())["state"] == "NOT_APPROVED"
    decide(engine, fresh, "APPROVED", "rechecked", clock())
    served = serve(engine, fresh, clock())
    assert served["result"]["denominator"] == 2
    assert ids[0] not in {s["atom_id"] for s in served["supports"]}


def test_new_evidence_does_not_stale_the_stated_support_set(engine):
    _, proposal = approved(engine)
    write(engine, "new")
    assert serve(engine, proposal, clock())["state"] == "APPROVED"


def test_a_denied_source_withholds_everything_and_leaves_a_purge_obligation(engine):
    ids = [write(engine, f"d{i}", hour=i) for i in range(3)]
    out = summarize(
        engine,
        SPEC,
        clock(),
        lambda _: json.dumps({"statement": "CANARY regressions in 3.", "cites": ["S1"]}),
    )
    assert out["passed"], out
    decide(engine, out["proposal"], "APPROVED", "checked", clock())
    status = engine.deny(event_of(engine, ids[0]), "erase-1", "owner-request")
    served = serve(engine, out["proposal"], clock())
    assert served == {"proposal": out["proposal"], "state": "WITHHELD"}
    assert "CANARY" not in json.dumps(served)
    assert ("consolidation_statements", out["proposal"]) in {
        (o["artifact"], o["selector"]) for o in status["obligations"]
    }


def test_a_reader_denied_one_support_gets_no_counts_ids_or_text(engine):
    _, proposal = approved(engine)
    private = engine.db.connection.execute(
        "SELECT v.source_id FROM consolidation_supports s JOIN events e ON e.id=s.event_id "
        "JOIN source_versions v ON v.ns=e.ns AND v.id=e.source_version ORDER BY s.atom_id"
    ).fetchone()[0]
    engine.access.grant("reader", "READ")
    host = HostIdentity(engine.access.host.namespace, "reader")
    with Engine(engine.root, host) as reader:
        # Positive control: before the label the same reader sees the aggregate.
        assert serve(reader, proposal, clock())["state"] == "APPROVED"
        engine.access.set_scope(private, "secret")
        engine.access.grant("reader", "READ", revoke=True, scope="secret")
        assert serve(reader, proposal, clock()) == {"proposal": proposal, "state": "WITHHELD"}
        # A fresh count by that reader silently omits the report it may not read.
        assert compute(reader, SPEC, clock()).denominator == 2
    assert serve(engine, proposal, clock())["state"] == "APPROVED"


@pytest.mark.parametrize("relation", ["SUPERSEDES", "CONTRADICTS"])
def test_a_correction_of_a_support_stales_the_aggregate(engine, relation):
    ids, proposal = approved(engine)
    engine.write(
        report("fix", "unchanged"),
        correction=CorrectionRequest(
            ids[0], relation, "deploys", TUESDAY.replace(year=2020), None, "corrected"
        ),
    )
    assert serve(engine, proposal, clock())["state"] == "STALE"


def test_an_approval_is_not_visible_before_it_was_known(engine):
    _, proposal = approved(engine)
    early = clock(knowledge=TUESDAY)
    assert serve(engine, proposal, early) == {"proposal": proposal, "state": "NOT_APPROVED"}
