"""Namespace counts an operator may read: no text, no names, no identifiers."""

from pathlib import Path
from typing import Any

from norn.governance.access import MAX_REFUSAL_LOG_BYTES, REFUSAL_LOG
from norn.integration.engine import Engine

_COUNTS = {
    "events": "SELECT count(*) FROM events WHERE ns=?",
    "denials": "SELECT count(*) FROM deletion_requests WHERE ns=?",
    "pending_purges": (
        "SELECT count(*) FROM purge_obligations o WHERE o.ns=? AND NOT EXISTS "
        "(SELECT 1 FROM purge_receipts r WHERE r.ns=o.ns AND r.request_id=o.request_id "
        "AND r.artifact=o.artifact AND r.selector=o.selector AND r.phase='ERASED')"
    ),
    "grant_decisions": "SELECT count(*) FROM scope_grants WHERE ns=?",
}


def _refusals(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"refused_attempts": 0, "refusal_log_full": False}
    with path.open("rb") as stream:
        held = stream.read(MAX_REFUSAL_LOG_BYTES + 1024)
    return {
        "refused_attempts": held.count(b"\n"),
        "refusal_log_full": len(held) >= MAX_REFUSAL_LOG_BYTES,
    }


def audit(engine: Engine) -> dict[str, Any]:
    epoch = engine.access.check("ADMIN")
    ns, connection = engine.access.ns, engine.db.connection
    commit_seq = connection.execute(
        "SELECT commit_seq FROM namespaces WHERE ns=?", (ns,)
    ).fetchone()[0]
    current = connection.execute(
        "SELECT 1 FROM ready_snapshots WHERE ns=? AND canonical_seq=? AND security_epoch=?",
        (ns, commit_seq, epoch),
    ).fetchone()
    ever = connection.execute("SELECT 1 FROM ready_snapshots WHERE ns=?", (ns,)).fetchone()
    result = {
        "commit_seq": commit_seq,
        "security_epoch": epoch,
        "publication": "CURRENT" if current else ("BEHIND" if ever else "NONE"),
        **{name: connection.execute(sql, (ns,)).fetchone()[0] for name, sql in _COUNTS.items()},
    }
    result.update(_refusals(engine.root / REFUSAL_LOG))
    engine.access.recheck("ADMIN", epoch)
    return result
