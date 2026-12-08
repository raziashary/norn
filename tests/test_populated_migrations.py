"""P11-T08: what an upgrade does to the rows you have, found on a copy."""

import hashlib
import sqlite3
from contextlib import closing

import pytest
from conftest import HOST, legacy_writer, request

from norn.canonical.database import SCHEMA_VERSION, Database
from norn.canonical.migrate import differences, rehearse
from norn.canonical.registry import Registry
from norn.canonical.sources import SourceStore
from norn.contracts.errors import NornError
from norn.governance.access import Access


def populated(root, version):
    path = root / "canonical.sqlite3"
    database = Database(path, create=True, target=version)
    if version < 5:
        database = legacy_writer(database)
    access = Access(database, HOST)
    access.bootstrap()
    Registry(database, SourceStore(root / "blobs"), access).ingest(request())
    database.close()
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("version", range(1, SCHEMA_VERSION))
def test_every_earlier_version_upgrades_a_copy_and_leaves_the_original(tmp_path, version):
    path = populated(tmp_path / "store", version)
    before = sha(path)
    beside = sorted(p.name for p in path.parent.iterdir())
    report = rehearse(path, tmp_path / "rehearsal")
    assert (report["from_version"], report["to_version"]) == (version, SCHEMA_VERSION)
    assert report["all_rows_unchanged"], report["tables"]
    assert report["tables"]["events"] == {"rows": 1, "unchanged": True}
    assert sha(path) == before
    assert sorted(p.name for p in path.parent.iterdir()) == beside
    with closing(sqlite3.connect(report["upgraded_copy"])) as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_a_changed_row_and_a_lost_column_are_reported(tmp_path):
    path = tmp_path / "a.sqlite3"
    other = tmp_path / "b.sqlite3"
    with closing(sqlite3.connect(path)) as before, closing(sqlite3.connect(other)) as after:
        before.execute("CREATE TABLE kept(x, y)")
        before.execute("INSERT INTO kept VALUES(1, 2)")
        before.execute("CREATE TABLE narrowed(x, y)")
        after.execute("CREATE TABLE kept(x, y, added)")
        after.execute("INSERT INTO kept VALUES(1, 3, NULL)")
        after.execute("CREATE TABLE narrowed(x)")
        report = differences(before, after)
    assert report["kept"] == {"rows": 1, "unchanged": False}
    assert report["narrowed"] == {"rows": 0, "unchanged": False}


def test_unknown_versions_and_existing_workspaces_are_refused(tmp_path):
    path = populated(tmp_path / "store", 4)
    with pytest.raises(NornError, match="DESTINATION_EXISTS"):
        rehearse(path, tmp_path / "store")
    with pytest.raises(NornError, match="STORE_NOT_FOUND"):
        rehearse(tmp_path / "none.sqlite3", tmp_path / "work")
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
        connection.commit()
    with pytest.raises(NornError, match="UNSUPPORTED_SCHEMA"):
        rehearse(path, tmp_path / "work")
