"""Append-only local snapshot identities; readiness always requires exact artifact readback."""

import json
import sqlite3
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from norn.contracts.errors import NornError, require
from norn.contracts.identity import canonical, digest

if TYPE_CHECKING:
    from norn.integration.engine import Engine


def find(engine: Engine, seq: int, epoch: int, revisions: Mapping[str, str]) -> dict[str, Any]:
    engine.access.check("READ")
    rows = engine.db.connection.execute(
        "SELECT * FROM ready_snapshots WHERE ns=? AND canonical_seq=? AND security_epoch=? "
        "ORDER BY id LIMIT 33",
        (engine.access.ns, seq, epoch),
    ).fetchall()
    require(len(rows) <= 32, "SNAPSHOT_VERSION_BUDGET")
    for row in rows:
        if _holds(engine, row, revisions):
            return dict(row)
    raise NornError("PROJECTION_NOT_READY")


def latest(engine: Engine, seq: int, revisions: Mapping[str, str]) -> dict[str, Any]:
    """The newest published snapshot at or before ``seq`` that holds these revisions.

    It may be older than the query. The caller restricts it to records that are eligible now.
    """
    engine.access.check("READ")
    rows = engine.db.connection.execute(
        "SELECT * FROM ready_snapshots WHERE ns=? AND canonical_seq<=? "
        "ORDER BY canonical_seq DESC,security_epoch DESC,id LIMIT 32",
        (engine.access.ns, seq),
    ).fetchall()
    for row in rows:
        if _holds(engine, row, revisions):
            return dict(row)
    raise NornError("PROJECTION_NOT_READY")


def _holds(engine: Engine, row: sqlite3.Row, revisions: Mapping[str, str]) -> bool:
    if not set(revisions) <= set(json.loads(row["capabilities"])):
        return False
    manifests = json.loads(row["manifests"])
    for capability, expected in revisions.items():
        manifest = engine.db.connection.execute(
            "SELECT revision,canonical_seq,security_epoch,capability "
            "FROM projection_manifests WHERE ns=? AND id=?",
            (engine.access.ns, manifests[capability]),
        ).fetchone()
        built = (expected, row["canonical_seq"], row["security_epoch"], capability)
        if manifest is None or tuple(manifest) != built:
            return False
    return True


def entries_digest(entries: list[tuple[object, ...]]) -> str:
    return digest(canonical(entries).encode())
