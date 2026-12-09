"""Upgrade a store on request, and rehearse the upgrade on a copy first.

Opening an older store refuses ``UPGRADE_REQUIRED``. ``upgrade`` checks ADMIN against the old
store before it changes anything, then migrates (writing a backup beside it). ``rehearse``
answers what that upgrade does to the rows you have, without writing to the original: it opens it
read-only, copies it, upgrades the copy and compares every table that existed before.
"""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from norn.canonical.database import SCHEMA_VERSION, Database
from norn.canonical.sources import safe_path
from norn.contracts.errors import require
from norn.governance.access import DENIED, HostIdentity

# The upgrade itself writes here.
BOOKKEEPING = {"schema_migrations", "migration_state"}


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _rows(connection: sqlite3.Connection, table: str, columns: list[str]) -> list[str]:
    chosen = ",".join(f'"{c}"' for c in columns)
    return sorted(repr(tuple(row)) for row in connection.execute(f'SELECT {chosen} FROM "{table}"'))


def differences(before: sqlite3.Connection, after: sqlite3.Connection) -> dict[str, Any]:
    """Per table of ``before``: row count, and whether its columns hold the same rows later."""
    tables = [
        row[0]
        for row in before.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        if row[0] not in BOOKKEEPING
    ]
    report = {}
    for table in tables:
        columns = [row[1] for row in before.execute(f'PRAGMA table_info("{table}")')]
        present = {row[1] for row in after.execute(f'PRAGMA table_info("{table}")')}
        kept = set(columns) <= present
        held = _rows(before, table, columns)
        report[table] = {
            "rows": len(held),
            "unchanged": kept and held == _rows(after, table, columns),
        }
    return report


def upgrade(root: Path, host: HostIdentity) -> dict[str, Any]:
    database = root / "canonical.sqlite3"
    safe_path(database)
    require(database.is_file(), "STORE_NOT_FOUND")
    with closing(_read_only(database)) as original:
        version = int(original.execute("PRAGMA user_version").fetchone()[0])
        require(1 <= version <= SCHEMA_VERSION, "UNSUPPORTED_SCHEMA")
        granted = original.execute(
            "SELECT decision FROM scope_grants WHERE ns=? AND principal_id=? AND scope='*' "
            "AND operation='ADMIN' ORDER BY security_epoch DESC LIMIT 1",
            (host.namespace.key, host.principal),
        ).fetchone()
    require(granted is not None and granted[0] == "GRANT", DENIED)
    Database(database, upgrade=True).close()
    return {"from_version": version, "to_version": SCHEMA_VERSION}


def rehearse(database: Path, workspace: Path) -> dict[str, Any]:
    safe_path(database)
    safe_path(workspace)
    require(database.is_file(), "STORE_NOT_FOUND")
    require(not workspace.exists(), "DESTINATION_EXISTS")
    workspace.mkdir(parents=True)
    copy = workspace / "canonical.sqlite3"
    with closing(_read_only(database)) as original:
        version = int(original.execute("PRAGMA user_version").fetchone()[0])
        require(1 <= version <= SCHEMA_VERSION, "UNSUPPORTED_SCHEMA")
        with closing(sqlite3.connect(copy)) as target:
            original.backup(target)
        Database(copy, upgrade=True).close()
        with closing(_read_only(copy)) as upgraded:
            report = differences(original, upgraded)
    return {
        "from_version": version,
        "to_version": SCHEMA_VERSION,
        "tables": report,
        "all_rows_unchanged": all(table["unchanged"] for table in report.values()),
        "upgraded_copy": str(copy),
    }
