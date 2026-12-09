"""Controls for the P08 end-review findings: hidden links, partial views, undated reports,
atomic rejection and rescheduling after denial."""

import json
from dataclasses import replace

import pytest
from conftest import TUESDAY, clock
from consolidation_support import SPEC, report, write

from norn.canonical.corrections import CorrectionRequest
from norn.consolidation.aggregates import compute
from norn.consolidation.independence import declare_repost
from norn.consolidation.invalidation import pending_rederivation
from norn.consolidation.proposals import propose, summarize
from norn.consolidation.review import decide, serve
from norn.contracts.errors import NornError
from norn.contracts.evidence import TaggedValue
from norn.contracts.time import TimeKind, TimeValue
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine

UNDATED = TimeValue(TimeKind.UNKNOWN, precision="unknown", reason="not-stated")


def source_of(engine, atom):
    return engine.registry.source_for_atom(atom)["source_id"]


def event_of(engine, atom):
    return engine.db.connection.execute(
        "SELECT event_id FROM atoms WHERE id=?", (atom,)
    ).fetchone()[0]


def hide(engine, atom):
    """A second principal who may not read the source of ``atom``."""
    engine.access.grant("reader", "READ")
    engine.access.grant("reader", "WRITE")
    engine.access.set_scope(source_of(engine, atom), "secret")
    engine.access.grant("reader", "READ", revoke=True, scope="secret")
    return HostIdentity(engine.access.host.namespace, "reader")


def test_a_hidden_report_does_not_join_two_visible_ones(engine):
    hidden = write(engine, "hidden", scope="other")
    a = write(engine, "a")
    b = write(engine, "b")
    declare_repost(engine.registry, a, hidden)
    declare_repost(engine.registry, b, hidden)
    assert compute(engine, SPEC, clock()).denominator == 1
    with Engine(engine.root, hide(engine, hidden)) as reader:
        assert compute(reader, SPEC, clock()).denominator == 2


def test_approval_refuses_a_count_that_omits_what_the_approver_can_read(engine):
    atoms = [write(engine, f"d{i}", hour=i) for i in range(3)]
    with Engine(engine.root, hide(engine, atoms[0])) as reader:
        partial = propose(reader, SPEC, clock())
    with pytest.raises(NornError, match="INCOMPLETE_SUPPORT"):
        decide(engine, partial, "APPROVED", "checked", clock())
    full = propose(engine, SPEC, clock())
    decide(engine, full, "APPROVED", "checked", clock())
    assert serve(engine, full, clock())["result"]["denominator"] == 3


def test_evidence_written_after_the_proposal_does_not_block_its_approval(engine):
    write(engine, "a")
    write(engine, "b", hour=1)
    proposal = propose(engine, SPEC, clock())
    write(engine, "later")
    decide(engine, proposal, "APPROVED", "checked", clock())
    served = serve(engine, proposal, clock())
    assert served["result"]["denominator"] == 2
    assert served["support_seq"] < served["snapshot"]


def test_an_undated_report_is_listed_as_unknown_and_not_dropped(engine):
    write(engine, "dated")
    undated = engine.write(replace(report("undated"), event_time=UNDATED))
    result = compute(engine, SPEC, clock()).result()
    assert result["denominator"] == 1
    assert result["unknown"] == undated["atom_ids"]


def test_a_null_value_is_unknown_and_not_counted(engine):
    write(engine, "said")
    base = report("silent")
    atom = replace(base.atoms[0], value=TaggedValue("JSON_NULL", None))
    silent = engine.write(replace(base, atoms=(atom,)))
    result = compute(engine, SPEC, clock()).result()
    assert result["denominator"] == 1 and result["unknown"] == silent["atom_ids"]


def test_a_report_outside_the_window_stays_out(engine):
    write(engine, "inside")
    old = TimeValue(TimeKind.EXACT, TUESDAY.replace(year=2020))
    engine.write(replace(report("old"), event_time=old))
    counted = compute(engine, SPEC, clock())
    assert counted.denominator == 1 and not counted.ids("UNKNOWN")


def test_hidden_and_out_of_window_atoms_do_not_spend_the_candidate_budget(engine, monkeypatch):
    from norn.consolidation import aggregates

    hidden = write(engine, "hidden")
    old = TimeValue(TimeKind.EXACT, TUESDAY.replace(year=2020))
    engine.write(replace(report("old"), event_time=old))
    write(engine, "visible")
    monkeypatch.setattr(aggregates, "MAX_CANDIDATES", 1)
    with Engine(engine.root, hide(engine, hidden)) as reader:
        assert compute(reader, SPEC, clock()).denominator == 1


def test_a_failed_summary_is_never_stored_without_its_rejection(engine):
    write(engine, "a")
    write(engine, "b")
    engine.db.connection.execute(
        "CREATE TRIGGER crash BEFORE INSERT ON consolidation_reviews "
        "BEGIN SELECT RAISE(ABORT, 'crash'); END"
    )
    bad = json.dumps({"statement": "The change caused it.", "cites": ["S1"]})
    with pytest.raises(NornError, match="TRANSACTION"):
        summarize(engine, SPEC, clock(), lambda _: bad)
    stored = engine.db.connection.execute("SELECT count(*) FROM consolidation_proposals")
    assert stored.fetchone()[0] == 0


def test_a_denied_support_puts_the_approval_on_the_rederivation_list(engine):
    atoms = [write(engine, f"d{i}", hour=i) for i in range(3)]
    proposal = propose(engine, SPEC, clock())
    decide(engine, proposal, "APPROVED", "checked", clock())
    assert pending_rederivation(engine, clock()) == []
    engine.deny(event_of(engine, atoms[0]), "erase-1", "owner-request")
    assert pending_rederivation(engine, clock()) == [proposal]


def test_a_reader_who_cannot_see_a_copy_link_is_withheld_and_never_told_stale(engine):
    hidden = write(engine, "hidden", scope="other")
    a = write(engine, "a")
    b = write(engine, "b")
    write(engine, "c", hour=1)
    declare_repost(engine.registry, a, hidden)
    declare_repost(engine.registry, b, hidden)
    proposal = propose(engine, SPEC, clock())
    decide(engine, proposal, "APPROVED", "checked", clock())
    with Engine(engine.root, hide(engine, hidden)) as reader:
        assert serve(reader, proposal, clock()) == {"proposal": proposal, "state": "WITHHELD"}
    assert serve(engine, proposal, clock())["state"] == "APPROVED"


def test_denying_the_linking_report_withholds_and_a_new_count_serves(engine):
    hidden = write(engine, "hidden", scope="other")
    a = write(engine, "a")
    b = write(engine, "b")
    write(engine, "c", hour=1)
    declare_repost(engine.registry, a, hidden)
    declare_repost(engine.registry, b, hidden)
    old = propose(engine, SPEC, clock())
    decide(engine, old, "APPROVED", "checked", clock())
    engine.deny(event_of(engine, hidden), "erase-2", "owner-request")
    assert pending_rederivation(engine, clock()) == [old]
    new = propose(engine, SPEC, clock())
    decide(engine, new, "APPROVED", "checked", clock())
    assert serve(engine, new, clock())["result"]["denominator"] == 3


def test_a_superseded_undated_report_is_not_listed_as_unknown(engine):
    write(engine, "dated")
    old = engine.write(replace(report("undated"), event_time=UNDATED))["atom_ids"][0]
    engine.write(
        replace(report("fix", "unchanged"), event_time=UNDATED),
        correction=CorrectionRequest(
            old, "SUPERSEDES", "deploys", TUESDAY.replace(year=2020), None, "corrected"
        ),
    )
    assert old not in compute(engine, SPEC, clock()).ids("UNKNOWN")
