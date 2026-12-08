"""P11-T01: what the one serving backend is relied on for, probed in the mode the code runs."""

import time

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.contracts.errors import NornError
from norn.integration.engine import Engine
from norn.projection.contracts import BACKENDS
from norn.retrieval.contracts import RecallRequest


def count(engine):
    return engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]


def test_only_sqlite_serves_and_it_runs_the_declared_journal_mode(engine):
    serving = [name for name, backend in BACKENDS.items() if backend["state"] == "IN_USE"]
    assert serving == ["sqlite"]
    mode = engine.db.connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == BACKENDS["sqlite"]["journal_mode"]


def test_a_reader_sees_only_committed_work(engine):
    engine.write(request())
    with Engine(engine.root, HOST) as reader:
        with engine.db.transaction() as connection:
            connection.execute(
                "UPDATE namespaces SET commit_seq=commit_seq+100 WHERE ns=?", (engine.access.ns,)
            )
            seen = reader.db.connection.execute("SELECT commit_seq FROM namespaces").fetchone()[0]
        after = reader.db.connection.execute("SELECT commit_seq FROM namespaces").fetchone()[0]
        assert after == seen + 100


def test_a_second_writer_waits_five_seconds_and_gets_a_norn_error(engine):
    with Engine(engine.root, HOST) as second:
        with engine.db.transaction():
            started = time.monotonic()
            with pytest.raises(NornError, match="CANONICAL_TRANSACTION_FAILED"):
                second.write(request("blocked"))
            assert time.monotonic() - started >= 4.5
        assert count(engine) == 0
        second.write(request("afterwards"))
    assert count(engine) == 1


def test_a_recall_that_meets_a_committing_writer_fails_at_once_with_the_busy_code(engine):
    engine.write(request())
    engine.project()
    asked = RecallRequest("parked", clock(valid=TUESDAY))
    with Engine(engine.root, HOST) as reader:
        assert reader.recall(asked).serialize()["evidence"]
        # The lock a committing writer holds: no other connection may read.
        engine.db.connection.execute("BEGIN EXCLUSIVE")
        try:
            started = time.monotonic()
            with pytest.raises(NornError, match="STORE_QUERY_UNAVAILABLE"):
                reader.recall(asked).serialize()
        finally:
            engine.db.connection.execute("ROLLBACK")
        assert time.monotonic() - started < 4
