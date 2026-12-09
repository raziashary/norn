"""Schema 7: fresh install, populated upgrade with a verified backup, and restore."""

import shutil
import sqlite3

from conftest import HOST, clock, request
from consolidation_support import SPEC, write

from norn.canonical.database import MIGRATIONS, SCHEMA_VERSION, Database
from norn.canonical.registry import Registry
from norn.canonical.sources import SourceStore
from norn.consolidation.proposals import propose
from norn.consolidation.review import decide, serve
from norn.governance.access import Access
from norn.integration.engine import Engine

TABLES = {
    "origin_links",
    "consolidation_proposals",
    "consolidation_supports",
    "consolidation_reviews",
}


def tables(connection: sqlite3.Connection) -> set[str]:
    return {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_a_fresh_store_has_append_only_consolidation_tables(engine):
    assert MIGRATIONS[6] == "007_consolidation.sql"
    assert TABLES <= tables(engine.db.connection)
    triggers = {
        r[0]
        for r in engine.db.connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
    }
    for table in TABLES:
        assert {f"immutable_{table}_UPDATE", f"immutable_{table}_DELETE"} <= triggers


def test_a_populated_v6_store_upgrades_after_a_backup_that_still_opens_at_six(tmp_path):
    root = tmp_path / "v6"
    old = Database(root / "canonical.sqlite3", create=True, target=6)
    access = Access(old, HOST)
    access.bootstrap()
    first = Registry(old, SourceStore(root / "blobs"), access).ingest(request())
    assert not TABLES & tables(old.connection)
    old.close()
    Database(root / "canonical.sqlite3", upgrade=True).close()
    with Engine(root, HOST) as upgraded:
        connection = upgraded.db.connection
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert upgraded.read(first["event_id"], clock()).serialize()["outcome"] == "SUPPORTED"
        backup = connection.execute(
            "SELECT backup_ref FROM schema_migrations WHERE version=7"
        ).fetchone()[0]
    restored = tmp_path / "restored" / "canonical.sqlite3"
    restored.parent.mkdir()
    shutil.copy(backup, restored)
    previous = Database(restored, target=6)
    try:
        assert not TABLES & tables(previous.connection)
        assert previous.connection.execute("SELECT count(*) FROM events").fetchone()[0] == 1
    finally:
        previous.close()


def test_a_backup_carries_approved_aggregates(tmp_path, engine):
    for index in range(2):
        write(engine, f"d{index}", hour=index)
    proposal = propose(engine, SPEC, clock())
    decide(engine, proposal, "APPROVED", "checked", clock())
    destination = tmp_path / "copy" / "canonical.sqlite3"
    destination.parent.mkdir()
    engine.db.backup(destination)
    shutil.copytree(engine.root / "blobs", destination.parent / "blobs")
    with Engine(destination.parent, HOST) as copied:
        assert serve(copied, proposal, clock())["state"] == "APPROVED"
