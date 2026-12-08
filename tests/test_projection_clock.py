"""A projection is built as of the store's own clock, not the machine's."""

from datetime import UTC, datetime, timedelta

from conftest import HOST, TUESDAY, request

from norn.contracts.time import QueryClock
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest


def test_events_recorded_by_a_store_clock_ahead_of_the_machine_are_indexed(tmp_path):
    ahead = datetime.now(UTC) + timedelta(days=3650)
    with Engine(tmp_path / "store", HOST, create=True, clock=lambda: ahead) as engine:
        engine.access.bootstrap()
        engine.write(request())
        engine.project()
        count = engine.db.connection.execute(
            "SELECT entry_count FROM projection_manifests WHERE capability='lexical'"
        ).fetchone()[0]
        assert count == 1
        later = ahead + timedelta(days=1)
        found = engine.recall(
            RecallRequest("Alex parked", QueryClock(later, "UTC", "VALID_TIME", TUESDAY, later))
        ).serialize()
        assert found["coverage"] != "UNAVAILABLE" and len(found["evidence"]) == 1
