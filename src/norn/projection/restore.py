"""Restore a backup without bringing back what was withdrawn after it was taken.

``ledger`` exports a namespace's security history. ``restore`` copies a backup to a staging
directory, verifies it, applies the **restrictions** recorded since the backup (denials and
everything they had withdrawn through lineage, scope labels set to a specific scope,
revocations) through the public engine, and only then renames the directory into place. Grants
made after the backup are never applied; they are listed. Lineage recorded since the backup is
carried too, because a later denial follows it. Other later writes are lost.

What this does not do: the ledger digest is unkeyed, so a truncated or rewritten ledger with a
fresh digest is accepted; writes, corrections and retractions after the backup are lost; applied
entries are new records by the restoring operator.
"""

import json
import os
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import uuid4

from norn.canonical.database import Database
from norn.canonical.sources import safe_path
from norn.contracts.errors import NornError, require
from norn.contracts.identity import canonical, digest
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.projection.purge import erase, purged

SCHEMA = 3
MAXIMUM_ROWS = 100_000
RECEIPT = "restore_receipt.json"
_ROWS = {
    "grants": (
        "SELECT principal_id AS principal, scope, operation, decision, security_epoch "
        "FROM scope_grants WHERE ns=? ORDER BY security_epoch LIMIT ?"
    ),
    "labels": (
        "SELECT object_id AS source, scope, security_epoch FROM object_scopes "
        "WHERE ns=? ORDER BY security_epoch LIMIT ?"
    ),
    "denials": (
        "SELECT id, selector_id AS selector, reason, serving_denied_seq FROM deletion_requests "
        "WHERE ns=? ORDER BY serving_denied_seq, id LIMIT ?"
    ),
    "derivations": (
        "SELECT d.id AS derivation, d.output_id AS output, d.revision, i.input_id AS input "
        "FROM derivations d JOIN derivation_inputs i ON i.ns=d.ns AND i.derivation_id=d.id "
        "WHERE d.ns=? ORDER BY d.created_at, d.id, i.rowid LIMIT ?"
    ),
    "purged": (
        "SELECT DISTINCT request_id AS id FROM purge_receipts WHERE ns=? "
        "ORDER BY request_id LIMIT ?"
    ),
    "tombstones": (
        "SELECT t.object_id AS object, d.reason FROM tombstones t JOIN deletion_requests d "
        "ON d.ns=t.ns AND d.id=t.request_id WHERE t.ns=? "
        "ORDER BY t.object_id, t.request_id LIMIT ?"
    ),
}


def ledger(engine: Engine) -> dict[str, Any]:
    """Identifiers, decisions and reason labels only; no source text."""
    engine.access.check("ADMIN")
    ns = engine.access.ns
    db = engine.db.connection
    head = db.execute(
        "SELECT security_epoch, commit_seq FROM namespaces WHERE ns=?", (ns,)
    ).fetchone()
    body: dict[str, Any] = {
        "schema": SCHEMA,
        "namespace": ns,
        "security_epoch": int(head[0]),
        "commit_seq": int(head[1]),
    }
    for name, query in _ROWS.items():
        rows = db.execute(query, (ns, MAXIMUM_ROWS + 1)).fetchall()
        require(len(rows) <= MAXIMUM_ROWS, "LEDGER_BUDGET")
        body[name] = [dict(row) for row in rows]
    return {**body, "digest": digest(canonical(body).encode())}


def _checked(held: object, host: HostIdentity) -> dict[str, Any]:
    keys = {"schema", "namespace", "security_epoch", "commit_seq", "digest", *_ROWS}
    require(type(held) is dict and set(held) == keys, "INVALID_LEDGER")
    assert isinstance(held, dict)  # narrowed by the check above
    body = {key: value for key, value in held.items() if key != "digest"}
    require(held["schema"] == SCHEMA, "INVALID_LEDGER")
    require(held["digest"] == digest(canonical(body).encode()), "LEDGER_DIGEST_MISMATCH")
    require(held["namespace"] == host.namespace.key, "CONTEXT_SCOPE_MISMATCH")
    return held


def _latest(rows: list[dict[str, Any]], *key: str) -> dict[tuple[str, ...], dict[str, Any]]:
    """The newest row per key; rows arrive in epoch order."""
    return {tuple(row[name] for name in key): row for row in rows}


def _copy(backup: Path, staging: Path) -> None:
    staging.mkdir(parents=True)
    shutil.copyfile(backup / "canonical.sqlite3", staging / "canonical.sqlite3")
    if (backup / "packet.key").is_file():
        safe_path(backup / "packet.key")
        shutil.copyfile(backup / "packet.key", staging / "packet.key")
    for folder in ("blobs", "projections"):
        source = backup / folder
        if not source.is_dir():
            continue
        (staging / folder).mkdir()
        for path in source.iterdir():
            if len(path.name) == 64:
                safe_path(path)
                shutil.copyfile(path, staging / folder / path.name)


def _holds(engine: Engine, object_id: str) -> bool:
    return (
        engine.db.connection.execute(
            "SELECT 1 FROM objects WHERE ns=? AND id=?", (engine.access.ns, object_id)
        ).fetchone()
        is not None
    )


def _withdrawn(engine: Engine, object_id: str) -> bool:
    return (
        engine.db.connection.execute(
            "SELECT 1 FROM tombstones WHERE ns=? AND object_id=?", (engine.access.ns, object_id)
        ).fetchone()
        is not None
    )


def _intact(database: Path) -> None:
    try:
        with closing(sqlite3.connect(database)) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.DatabaseError:
        raise NornError("BACKUP_INTEGRITY", "storage") from None
    require(result == "ok", "BACKUP_INTEGRITY")


def _carry_lineage(
    engine: Engine,
    rows: list[dict[str, Any]],
    applied: dict[str, int],
    skipped: dict[str, list[Any]],
) -> None:
    """Lineage recorded after the backup is what a later denial follows, so it comes first."""
    recorded: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        recorded.setdefault(row["derivation"], []).append(row)
    for derivation, parts in recorded.items():
        if _holds(engine, derivation):
            continue
        output, inputs = parts[0]["output"], tuple(part["input"] for part in parts)
        if all(_holds(engine, item) for item in (output, *inputs)):
            engine.lineage(output, inputs, parts[0]["revision"])
            applied["derivations"] += 1
        else:
            skipped["absent_targets"].append(derivation)


def _apply(engine: Engine, held: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    applied = {
        "derivations": 0,
        "denials": 0,
        "withdrawn": 0,
        "labels": 0,
        "revocations": 0,
        "purges": 0,
    }
    skipped: dict[str, list[Any]] = {"grants": [], "labels": [], "absent_targets": []}
    _carry_lineage(engine, held["derivations"], applied, skipped)
    known = {row["id"] for row in state["denials"]}
    for row in held["denials"]:
        if row["id"] in known:
            continue
        if not _holds(engine, row["selector"]):
            skipped["absent_targets"].append(row["selector"])
            continue
        engine.deny(row["selector"], row["id"], row["reason"])
        applied["denials"] += 1
    # A live denial also withdraws dependents reached through records made after the backup, such
    # as a correction, which replaying its selector here cannot see. Whatever was withdrawn at the
    # ledger head and is held here is withdrawn too.
    for row in held["tombstones"]:
        if _holds(engine, row["object"]) and not _withdrawn(engine, row["object"]):
            request_id = "restore-" + digest(row["object"].encode())[:32]
            engine.deny(row["object"], request_id, row["reason"])
            applied["withdrawn"] += 1
    # A backup older than a purge holds the bytes again: erase them again in this copy.
    for row in held["purged"]:
        if engine.db.connection.execute(
            "SELECT 1 FROM deletion_requests WHERE ns=? AND id=?", (engine.access.ns, row["id"])
        ).fetchone():
            erase(engine, row["id"])
            applied["purges"] += 1
        else:
            skipped["absent_targets"].append(row["id"])
    before = _latest(state["labels"], "source")
    for key, row in sorted(_latest(held["labels"], "source").items()):
        current = before[key]["scope"] if key in before else "*"
        if row["scope"] == current:
            continue
        if not _holds(engine, row["source"]):
            skipped["absent_targets"].append(row["source"])
        elif row["scope"] == "*":
            skipped["labels"].append([row["source"], current, "*"])
        else:
            engine.access.set_scope(row["source"], row["scope"])
            applied["labels"] += 1
    decided = ("principal", "scope", "operation")
    earlier = _latest(state["grants"], *decided)
    revocations = []
    for key, row in sorted(_latest(held["grants"], *decided).items()):
        if key in earlier and earlier[key]["decision"] == row["decision"]:
            continue
        if row["decision"] == "REVOKE":
            revocations.append(key)
        else:
            skipped["grants"].append(list(key))
    # Revoking the restoring operator's own ADMIN ends its authority, so it goes last.
    operator = engine.access.host.principal
    for principal, scope, operation in sorted(
        revocations, key=lambda k: k == (operator, "*", "ADMIN")
    ):
        engine.access.grant(principal, operation, revoke=True, scope=scope)
        applied["revocations"] += 1
    return {"applied": applied, "not_applied": skipped}


def restore(
    backup: Path,
    destination: Path,
    held: object,
    host: HostIdentity,
    *,
    model_root: Path | None = None,
    enable_models: bool = False,
) -> dict[str, Any]:
    started = time.monotonic()
    entries = _checked(held, host)
    safe_path(backup)
    safe_path(destination)
    safe_path(backup / "canonical.sqlite3")
    require((backup / "canonical.sqlite3").is_file(), "BACKUP_NOT_FOUND")
    require(not destination.exists(), "DESTINATION_EXISTS")
    staging = destination.with_name(f"{destination.name}.restoring-{uuid4().hex}")
    try:
        _copy(backup, staging)
        _intact(staging / "canonical.sqlite3")
        # An older backup is upgraded in this copy only; the restore itself needs ADMIN.
        Database(staging / "canonical.sqlite3", upgrade=True).close()
        with Engine(staging, host, model_root=model_root, enable_models=enable_models) as engine:
            state = ledger(engine)
            # One ledger restricts one namespace; another's later denials would not be applied.
            require(
                engine.db.connection.execute(
                    "SELECT count(*) FROM namespaces WHERE ns<>?", (engine.access.ns,)
                ).fetchone()[0]
                == 0,
                "MULTI_NAMESPACE_BACKUP_UNSUPPORTED",
            )
            require(
                entries["security_epoch"] >= state["security_epoch"]
                and entries["commit_seq"] >= state["commit_seq"],
                "STALE_SECURITY_LEDGER",
            )
            erased = purged(engine, "source_blobs")
            for version in engine.db.connection.execute(
                "SELECT id, byte_length FROM source_versions"
            ).fetchall():
                if version["id"] in erased:
                    continue
                require(
                    len(engine.sources.read(version["id"])) == version["byte_length"],
                    "BACKUP_READBACK",
                )
            outcome = _apply(engine, entries, state)
            projections: str | list[str] = "NOT_BUILT"
            if engine.access.eligible("ADMIN") and engine.access.eligible("READ"):
                projections = list(engine.project()["capabilities"])
        # Upgrading an older backup writes a pre-upgrade copy beside the database. It holds none of
        # the restrictions above, and the backup it came from still exists.
        for path in staging.glob("canonical.sqlite3.before-upgrade-*"):
            path.unlink()
        receipt = {
            "ledger_digest": entries["digest"],
            "ledger_head": {k: entries[k] for k in ("security_epoch", "commit_seq")},
            "backup_head": {k: state[k] for k in ("security_epoch", "commit_seq")},
            "commits_after_backup": entries["commit_seq"] - state["commit_seq"],
            **outcome,
            "projections": projections,
            "seconds": round(time.monotonic() - started, 3),
        }
        (staging / RECEIPT).write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
        require(not destination.exists(), "DESTINATION_EXISTS")
        os.rename(staging, destination)
    finally:
        # Only ever the copy made above; after a successful rename the path no longer exists.
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    return receipt
