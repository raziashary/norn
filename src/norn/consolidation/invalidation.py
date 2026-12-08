"""Staleness is decided on every read, so a correction takes effect with no worker or hook.

This module only finds what now needs a new proposal. Denial records the purge obligation for
generated text in ``norn.governance.deletion``.
"""

from norn.consolidation.aggregates import AggregateSpec, compute
from norn.consolidation.proposals import store
from norn.consolidation.review import row_of, serve, stored_spec
from norn.contracts.errors import require
from norn.contracts.time import QueryClock
from norn.integration.engine import Engine

MAX_APPROVED = 1024


def pending_rederivation(engine: Engine, clock: QueryClock) -> list[str]:
    """Approved C1 and C2 proposals that no longer serve: a support changed or became unreadable."""
    engine.access.check("ADMIN")
    rows = engine.db.connection.execute(
        "SELECT proposal_id FROM consolidation_reviews WHERE ns=? AND decision='APPROVED' "
        "ORDER BY proposal_id LIMIT 1025",
        (engine.access.ns,),
    ).fetchall()
    require(len(rows) <= MAX_APPROVED, "AGGREGATE_BUDGET")
    lost = {"STALE", "WITHHELD"}
    return [r[0] for r in rows if serve(engine, r[0], clock)["state"] in lost]


def rederive(engine: Engine, proposal: str, clock: QueryClock) -> str:
    """A fresh C1 proposal over current evidence; it needs its own review."""
    spec: AggregateSpec = stored_spec(row_of(engine, proposal))
    aggregate = compute(engine, spec, clock)
    require(bool(aggregate.supports), "NOT_ESTABLISHED")
    return store(engine, "C1", aggregate, None)
