"""Namespace counts an operator may read: no text, no names, no identifiers."""

from typing import Any

from norn.integration.engine import Engine

_COUNTS = {
    "events": "SELECT count(*) FROM events WHERE ns=?",
    "denials": "SELECT count(*) FROM deletion_requests WHERE ns=?",
    "pending_purges": "SELECT count(*) FROM purge_obligations WHERE ns=? AND status='PENDING'",
    "grant_decisions": "SELECT count(*) FROM scope_grants WHERE ns=?",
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
    engine.access.recheck("ADMIN", epoch)
    return result
