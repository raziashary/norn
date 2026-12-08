"""Per-event and per-atom lookups must seek an index, not walk the whole namespace.

A lookup that seeks only ``ns`` costs O(records) and runs once per record, so projection and
recall grow quadratically.
"""

import re

from conftest import TUESDAY, clock
from consolidation_support import report

from norn.canonical.corrections import CorrectionRequest
from norn.retrieval.contracts import RecallRequest

# Entity visibility needs an index on atoms.object_ref: a schema change, listed and not applied.
ENTITY_VISIBILITY = "SELECT provisional_span_id FROM entities"
CORPUS = "SELECT DISTINCT a.id,a.event_id FROM atoms a"
# Tables that grow with every event.
GROWING = ("atoms", "atom_support", "relationships")


def namespace_only_searches(connection, statements):
    found = []
    for sql in statements:
        if not re.match(r"\s*(SELECT|WITH)", sql):
            continue
        aliases = set(GROWING)
        for table in GROWING:
            aliases.update(re.findall(rf"\b{table} (?:AS )?([a-z]{{1,8}})\b", sql))
        for row in connection.execute("EXPLAIN QUERY PLAN " + sql):
            step = row[3]
            parts = step.split()
            if len(parts) > 1 and parts[1] in aliases:
                if parts[0] == "SCAN" or (parts[0] == "SEARCH" and step.endswith("(ns=?)")):
                    found.append((step, " ".join(sql.split())[:120]))
    return found


def seed(engine):
    first = engine.write(report("one"))["atom_ids"][0]
    engine.write(report("two"))
    engine.write(
        report("three", "unchanged"),
        correction=CorrectionRequest(
            first, "CONTRADICTS", "deploys", TUESDAY.replace(year=2020), None, "differs"
        ),
    )


def test_reading_an_event_seeks_by_event_atom_and_endpoint(engine):
    seed(engine)
    event = engine.db.connection.execute("SELECT id FROM events ORDER BY id").fetchone()[0]
    statements = []
    engine.db.connection.set_trace_callback(statements.append)
    engine.read(event, clock()).serialize()
    engine.db.connection.set_trace_callback(None)
    assert any("FROM atoms WHERE" in sql for sql in statements)
    found = namespace_only_searches(engine.db.connection, statements)
    assert [item for item in found if not item[1].startswith(ENTITY_VISIBILITY)] == []


def test_projection_and_recall_do_not_walk_the_namespace_per_record(engine):
    seed(engine)
    statements = []
    engine.db.connection.set_trace_callback(statements.append)
    engine.project()
    engine.recall(RecallRequest("latency", clock(), deadline_ms=60_000)).serialize()
    engine.db.connection.set_trace_callback(None)
    found = namespace_only_searches(engine.db.connection, statements)
    # The corpus query lists every atom of the namespace once (its outer alias ``a``); nothing
    # inside it may walk a table again.
    found = [
        (step, sql)
        for step, sql in found
        if not (sql.startswith(CORPUS) and step.startswith("SEARCH a "))
        and not sql.startswith(ENTITY_VISIBILITY)
    ]
    assert found == []


def test_writing_an_event_does_not_walk_the_namespace(engine):
    seed(engine)
    statements = []
    engine.db.connection.set_trace_callback(statements.append)
    engine.write(report("four"))
    engine.db.connection.set_trace_callback(None)
    assert any("relationships r " in sql and "a.event_id=" in sql for sql in statements)
    found = namespace_only_searches(engine.db.connection, statements)
    assert [item for item in found if not item[1].startswith(ENTITY_VISIBILITY)] == []
