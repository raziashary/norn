"""Who may claim what, and what a count needs before approval (ADR-0041)."""

from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import TUESDAY, clock
from consolidation_support import SPEC, report, write

from norn.consolidation.aggregates import compute
from norn.consolidation.independence import declare_repost
from norn.consolidation.proposals import propose
from norn.consolidation.review import decide
from norn.contracts.errors import NornError
from norn.contracts.evidence import Epistemic
from norn.contracts.time import TimeKind, TimeValue
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine


def writer(engine, name="writer"):
    engine.access.grant(name, "READ")
    engine.access.grant(name, "WRITE")
    return HostIdentity(engine.access.host.namespace, name)


def events(engine):
    return engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]


def at(request, hours):
    when = TUESDAY + timedelta(hours=hours)
    return replace(request, event_time=TimeValue(TimeKind.EXACT, when), observed_at=when)


def test_only_an_admin_may_claim_a_direct_observation(engine):
    seen = report("seen", origin=Epistemic.DIRECT_OBSERVATION)
    with Engine(engine.root, writer(engine)) as other:
        before = events(other)
        with pytest.raises(NornError, match="ORIGIN_NOT_PERMITTED"):
            other.write(replace(seen, producer="writer"))
        assert events(other) == before
        said = replace(report("said"), producer="writer")
        assert other.write(said)["atom_ids"]
    assert engine.write(seen)["atom_ids"]


def test_only_an_admin_may_declare_a_repost(engine):
    first, second = write(engine, "a"), write(engine, "b")
    with Engine(engine.root, writer(engine)) as other:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            declare_repost(other.registry, second, first)
    declare_repost(engine.registry, second, first)
    assert compute(engine, SPEC, clock()).denominator == 1


def test_one_account_repeating_one_value_at_one_time_is_not_approved(engine):
    for index in range(3):
        write(engine, f"d{index}")
    proposal = propose(engine, SPEC, clock())
    assert compute(engine, SPEC, clock()).denominator == 3  # counts do not change
    with pytest.raises(NornError, match="INSUFFICIENT_DISTINCT_REPORTS"):
        decide(engine, proposal, "APPROVED", "flood", clock())


def test_the_same_value_at_two_times_is_approved(engine):
    engine.write(report("first"))
    engine.write(at(report("second"), 1))
    proposal = propose(engine, SPEC, clock())
    decide(engine, proposal, "APPROVED", "two-incidents", clock())


def test_an_unknown_support_blocks_approval(engine):
    engine.write(report("first"))
    engine.write(at(report("second"), 1))
    undated = TimeValue(TimeKind.UNKNOWN, precision="unknown", reason="not-stated")
    engine.write(replace(report("third"), event_time=undated))
    proposal = propose(engine, SPEC, clock())
    with pytest.raises(NornError, match="UNKNOWN_SUPPORT"):
        decide(engine, proposal, "APPROVED", "has-unknown", clock())
    decide(engine, proposal, "REJECTED", "has-unknown", clock())
