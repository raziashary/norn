"""The publication gate and the only reader of approved aggregates.

States: ``APPROVED`` with the counts, supports and review; ``NOT_APPROVED`` for anything
without an approval at the knowledge time; ``WITHHELD`` when the caller cannot read every
support or follow every copy link behind the approved result; ``STALE`` when the stored support
set no longer yields it. The last three carry no counts, ids or text.
"""

import sqlite3
from dataclasses import replace
from typing import Any

from norn.consolidation.aggregates import ABSENT, Aggregate, AggregateSpec, compute
from norn.contracts.errors import NornError, require
from norn.contracts.identity import label
from norn.contracts.time import QueryClock, parse_instant, stamp
from norn.integration.engine import Engine

MIN_SOURCES = 2


def row_of(engine: Engine, proposal: str) -> sqlite3.Row:
    row = engine.db.connection.execute(
        "SELECT * FROM consolidation_proposals WHERE ns=? AND id=?", (engine.access.ns, proposal)
    ).fetchone()
    require(row is not None, "NOT_AUTHORIZED_OR_NOT_FOUND")
    return row  # type: ignore[no-any-return]


def stored_spec(row: sqlite3.Row) -> AggregateSpec:
    return AggregateSpec(
        row["scope"],
        row["predicate"],
        parse_instant(row["window_start"]),
        parse_instant(row["window_end"]),
    )


def stored_pairs(engine: Engine, proposal: str) -> list[tuple[str, str]]:
    rows = engine.db.connection.execute(
        "SELECT event_id,atom_id FROM consolidation_supports WHERE ns=? AND proposal_id=? "
        "ORDER BY atom_id",
        (engine.access.ns, proposal),
    ).fetchall()
    return [(r["event_id"], r["atom_id"]) for r in rows]


def reevaluate(engine: Engine, row: sqlite3.Row, clock: QueryClock) -> Aggregate:
    return compute(engine, stored_spec(row), clock, restrict=stored_pairs(engine, row["id"]))


def _distinct_reports(engine: Engine, aggregate: Aggregate) -> int:
    """Counted reports that differ in producer, value or event time.

    Counts stay per report; this only stops one account repeating one value at one time from
    reaching approval alone. Other accounts or times pass it (ADR-0041).
    """
    seen = set()
    for support in aggregate.supports:
        if support.role not in {"SUPPORT", "EXCEPTION"}:
            continue
        row = engine.db.connection.execute(
            "SELECT e.producer,a.object_value,e.event_time FROM atoms a "
            "JOIN events e ON a.ns=e.ns AND a.event_id=e.id WHERE a.ns=? AND a.id=?",
            (engine.access.ns, support.atom_id),
        ).fetchone()
        seen.add(tuple(row))
    return len(seen)


def decide(engine: Engine, proposal: str, decision: str, reason: str, clock: QueryClock) -> None:
    """An ADMIN approves or rejects. Approval re-checks, in one transaction, that the stored
    supports still give the result and that they are everything the approver could read when the
    proposal was made."""
    require(decision in {"APPROVED", "REJECTED"}, "INVALID_DECISION")
    label(reason)
    ns = engine.access.ns
    with engine.db.transaction() as connection:
        engine.access.check("ADMIN")
        row = row_of(engine, proposal)
        prior = connection.execute(
            "SELECT decision FROM consolidation_reviews WHERE ns=? AND proposal_id=?",
            (ns, proposal),
        ).fetchone()
        if prior is not None:
            require(prior["decision"] == decision, "IDEMPOTENCY_CONFLICT")
            return
        if decision == "APPROVED":
            aggregate = reevaluate(engine, row, clock)
            require(aggregate.result_digest() == row["result_digest"], "STALE_PROPOSAL")
            made_at = row["support_seq"]
            if clock.snapshot is not None:
                made_at = min(made_at, clock.snapshot)
            whole = compute(engine, stored_spec(row), replace(clock, snapshot=made_at))
            require(whole.result_digest() == row["result_digest"], "INCOMPLETE_SUPPORT")
            require(aggregate.denominator >= MIN_SOURCES, "INSUFFICIENT_SOURCES")
            require(not aggregate.ids("CONFLICT"), "LIVE_CONFLICT")
            require(not aggregate.ids("UNKNOWN"), "UNKNOWN_SUPPORT")
            require(
                _distinct_reports(engine, aggregate) >= MIN_SOURCES,
                "INSUFFICIENT_DISTINCT_REPORTS",
            )
        connection.execute(
            "INSERT INTO consolidation_reviews VALUES(?,?,?,?,?,?)",
            (ns, proposal, decision, engine.access.host.principal, engine.db.now(), reason),
        )


def serve(engine: Engine, proposal: str, clock: QueryClock) -> dict[str, Any]:
    engine.access.check("READ")
    row = row_of(engine, proposal)
    review = engine.db.connection.execute(
        "SELECT * FROM consolidation_reviews WHERE ns=? AND proposal_id=?",
        (engine.access.ns, proposal),
    ).fetchone()
    bare = {"proposal": proposal}
    if (
        review is None
        or review["decision"] != "APPROVED"
        or review["recorded_at"] > stamp(clock.knowledge_at)
    ):
        return {**bare, "state": "NOT_APPROVED"}
    try:
        aggregate = reevaluate(engine, row, clock)
    except NornError as error:
        if error.code not in ABSENT:
            raise
        return {**bare, "state": "WITHHELD"}
    if aggregate.result_digest() != row["result_digest"]:
        # A caller who could not follow a copy link cannot tell a changed result from a view that
        # is narrower than the approver's, so it is told what any partial view is told.
        return {**bare, "state": "WITHHELD" if aggregate.partial else "STALE"}
    current = engine.db.connection.execute(
        "SELECT commit_seq FROM namespaces WHERE ns=?", (engine.access.ns,)
    ).fetchone()[0]
    return {
        **bare,
        "state": "APPROVED",
        "kind": row["kind"],
        "support_seq": row["support_seq"],
        "snapshot": current if clock.snapshot is None else clock.snapshot,
        "knowledge_at": stamp(clock.knowledge_at),
        "valid_at": stamp(clock.valid_at),
        "statement": row["statement"],
        "result": aggregate.result(),
        "supports": [
            {"atom_id": s.atom_id, "event_id": s.event_id, "role": s.role, "text": s.text}
            for s in aggregate.supports
        ],
        "review": {
            "actor": review["actor"],
            "recorded_at": review["recorded_at"],
            "reason": review["reason"],
        },
        "authorizes_action": False,
    }
