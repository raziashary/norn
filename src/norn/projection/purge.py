"""Remove the content a denial names directly from the store's own files (ADR-0041).

Denial hides at once. Purge is the separate, irreversible step: after a verified backup it
replaces the denied values in the database and unlinks the files that held them. It erases only
what the denial's selector names (a source's events and blobs, an event's atoms, an atom, an
entity's atoms). Records hidden because they share an entity, a relation or lineage with it, a
correction for example, keep their content; denying them directly erases them too.

What it does not do: identifiers, predicates, digests and an entity's external key stay, so a
holder of the store can confirm a guess; backups, pre-upgrade copies and the disk itself may
still hold the bytes; binding checkpoints are shared and are never removed.
"""

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from norn.canonical.database import immutable_trigger
from norn.canonical.sources import SourceStore, safe_path
from norn.contracts.errors import NornError, require
from norn.contracts.identity import label
from norn.governance.deletion import purge_status

if TYPE_CHECKING:
    from norn.integration.engine import Engine

PLACEHOLDER = "[purged]"
MAXIMUM = 10_000
_SCRUBBED = ("atoms", "assertion_events", "entity_aliases", "events", "consolidation_proposals")


@dataclass
class Targets:
    events: set[str] = field(default_factory=set)
    atoms: set[str] = field(default_factory=set)
    entities: set[str] = field(default_factory=set)
    aliases: set[str] = field(default_factory=set)
    proposals: set[str] = field(default_factory=set)
    # file artifacts, by the obligation name they answer
    files: dict[str, set[str]] = field(
        default_factory=lambda: {
            "source_blobs": set(),
            "projection_artifacts": set(),
            "binding_artifacts": set(),
        }
    )
    objects: set[str] = field(default_factory=set)


def purged(engine: Engine, artifact: str) -> frozenset[str]:
    """Selectors of one kind that a purge has erased or has begun to erase."""
    connection = engine.db.connection
    if not connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='purge_receipts'"
    ).fetchone():
        return frozenset()  # a store older than schema 8 has never purged
    rows = connection.execute(
        "SELECT selector FROM purge_receipts WHERE ns=? AND artifact=?",
        (engine.access.ns, artifact),
    ).fetchall()
    return frozenset(str(row[0]) for row in rows)


def _ids(engine: Engine, sql: str, *values: str) -> set[str]:
    rows = engine.db.connection.execute(sql + f" LIMIT {MAXIMUM + 1}", values).fetchall()
    require(len(rows) <= MAXIMUM, "LINEAGE_BUDGET")
    return {str(row[0]) for row in rows}


def _direct(engine: Engine, selector: str) -> tuple[Targets, set[str]]:
    """What the selector itself names, and the source versions it may free."""
    ns = engine.access.ns
    row = engine.db.connection.execute(
        "SELECT kind FROM objects WHERE ns=? AND id=?", (ns, selector)
    ).fetchone()
    require(row is not None, "NOT_AUTHORIZED_OR_NOT_FOUND")
    kind = str(row[0])
    found = Targets()
    versions: set[str] = set()
    if kind == "source":
        versions = _ids(
            engine, "SELECT id FROM source_versions WHERE ns=? AND source_id=?", ns, selector
        )
        for version in versions:
            found.events |= _ids(
                engine, "SELECT id FROM events WHERE ns=? AND source_version=?", ns, version
            )
    elif kind == "event":
        found.events = {selector}
        versions = _ids(
            engine, "SELECT source_version FROM events WHERE ns=? AND id=?", ns, selector
        )
    elif kind == "atom":
        found.atoms = {selector}
    elif kind == "entity":
        found.entities = {selector}
        found.atoms = _ids(
            engine,
            "SELECT id FROM atoms WHERE ns=? AND (subject_ref=? OR object_ref=?)",
            ns,
            selector,
            selector,
        )
        found.aliases = _ids(
            engine, "SELECT id FROM entity_aliases WHERE ns=? AND entity_id=?", ns, selector
        )
    for event in found.events:
        found.atoms |= _ids(engine, "SELECT id FROM atoms WHERE ns=? AND event_id=?", ns, event)
    found.objects = {selector, *found.events, *found.atoms}
    return found, versions


def _live(engine: Engine, object_id: str) -> bool:
    return (
        engine.db.connection.execute(
            "SELECT 1 FROM tombstones WHERE ns=? AND object_id=? LIMIT 1",
            (engine.access.ns, object_id),
        ).fetchone()
        is None
    )


def _blob_free(engine: Engine, version: str, found: Targets) -> bool:
    """No event outside the purge, and nothing still visible, needs these bytes."""
    ns = engine.access.ns
    events = _ids(engine, "SELECT id FROM events WHERE ns=? AND source_version=?", ns, version)
    if not events <= found.events:
        return False
    citing = _ids(
        engine,
        "SELECT x.atom_id FROM atom_support x JOIN source_spans s ON x.ns=s.ns "
        "AND x.span_id=s.id WHERE x.ns=? AND s.version_id=?",
        ns,
        version,
    )
    edges = _ids(
        engine,
        "SELECT g.id FROM graph_edges g JOIN source_spans s ON g.ns=s.ns "
        "AND g.source_span_id=s.id WHERE g.ns=? AND s.version_id=?",
        ns,
        version,
    ) | _ids(
        engine,
        "SELECT g.edge_id FROM graph_edge_support g JOIN source_spans s ON g.ns=s.ns "
        "AND g.span_id=s.id WHERE g.ns=? AND s.version_id=?",
        ns,
        version,
    )
    return not any(_live(engine, item) for item in (citing - found.atoms) | edges)


def _targets(engine: Engine, selector: str) -> Targets:
    ns = engine.access.ns
    found, versions = _direct(engine, selector)
    found.files["source_blobs"] = {v for v in versions if _blob_free(engine, v, found)}
    for version in found.files["source_blobs"]:
        # An alias label is a copy of text from its span, on whichever entity it names.
        found.aliases |= _ids(
            engine,
            "SELECT x.id FROM entity_aliases x JOIN source_spans s ON s.ns=x.ns "
            "AND s.id=x.span_id WHERE x.ns=? AND s.version_id=?",
            ns,
            version,
        )
    # An entity with no external key whose every alias went holds nothing else of the source.
    for entity in {
        row[0]
        for alias in found.aliases
        for row in engine.db.connection.execute(
            "SELECT entity_id FROM entity_aliases WHERE ns=? AND id=?", (ns, alias)
        )
    }:
        key = engine.db.connection.execute(
            "SELECT external_key FROM entities WHERE ns=? AND id=?", (ns, entity)
        ).fetchone()
        every = _ids(engine, "SELECT id FROM entity_aliases WHERE ns=? AND entity_id=?", ns, entity)
        if key is not None and key[0] is None and every <= found.aliases:
            found.objects.add(entity)
    for atom in found.atoms:
        found.proposals |= _ids(
            engine,
            "SELECT p.id FROM consolidation_supports s JOIN consolidation_proposals p "
            "ON p.ns=s.ns AND p.id=s.proposal_id WHERE s.ns=? AND s.atom_id=? "
            "AND p.statement IS NOT NULL",
            ns,
            atom,
        )
        for table, name in (
            ("projection_entries", "projection_artifacts"),
            ("binding_entries", "binding_artifacts"),
        ):
            digests = _ids(
                engine,
                f"SELECT artifact_digest FROM {table} WHERE ns=? AND atom_id=?",
                ns,
                atom,
            )
            for artifact in digests:
                users = _ids(
                    engine,
                    f"SELECT atom_id FROM {table} WHERE ns=? AND artifact_digest=?",
                    ns,
                    artifact,
                )
                if users <= found.atoms:
                    found.files[name].add(artifact)
    return found


def _store(engine: Engine, artifact: str) -> SourceStore:
    if artifact == "source_blobs":
        return engine.sources
    return SourceStore(engine.root / "projections", binary=True)


def _receipts(engine: Engine, found: Targets) -> list[tuple[str, str]]:
    """(obligation name, selector) pairs this purge answers."""
    rows = [(name, value) for name, values in found.files.items() for value in values]
    for object_id in found.objects:
        rows.append(("canonical_sql", object_id))
        rows.append(("derived_representations", object_id))
        rows.append(("traces", object_id))  # the store persists none
    rows.extend(("consolidation_statements", value) for value in found.proposals)
    return sorted(rows)


def _record(engine: Engine, request_id: str, rows: list[tuple[str, str]], phase: str) -> None:
    now = engine.db.now()
    engine.db.connection.executemany(
        "INSERT OR IGNORE INTO purge_receipts VALUES(?,?,?,?,?,?,?)",
        [
            (
                engine.access.ns,
                request_id,
                artifact,
                selector,
                phase,
                now,
                engine.access.host.principal,
            )
            for artifact, selector in rows
        ],
    )


def _scrub(engine: Engine, found: Targets) -> None:
    """Replace values in place. The immutability triggers come off and go back inside the
    caller's transaction, so a failure anywhere leaves the rows and the triggers as they were."""
    connection, ns = engine.db.connection, engine.access.ns
    for table in _SCRUBBED:
        connection.execute(f'DROP TRIGGER "immutable_{table}_UPDATE"')
    for atom in found.atoms:
        connection.execute(
            "UPDATE atoms SET object_value='null',qualifiers='[]' WHERE ns=? AND id=?", (ns, atom)
        )
        connection.execute(
            "UPDATE assertion_events SET reason=? WHERE ns=? AND atom_id=?",
            (PLACEHOLDER, ns, atom),
        )
    for alias in found.aliases:
        connection.execute(
            "UPDATE entity_aliases SET label=? WHERE ns=? AND id=?", (PLACEHOLDER, ns, alias)
        )
    for event in found.events:
        # Unique per producer, so each placeholder carries its own event id.
        connection.execute(
            "UPDATE events SET occurrence=? WHERE ns=? AND id=?",
            (f"{PLACEHOLDER}{event}", ns, event),
        )
    for proposal in found.proposals:
        connection.execute(
            "UPDATE consolidation_proposals SET statement=? WHERE ns=? AND id=?",
            (PLACEHOLDER, ns, proposal),
        )
    for table in _SCRUBBED:
        connection.execute(immutable_trigger(table, "UPDATE"))


def _unlink(path: Path) -> None:
    # Windows refuses while a reader still holds the file; give it a moment.
    for attempt in range(5):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.2 * (attempt + 1))
    raise NornError("PURGE_BUSY", "storage", retryable=True)


def erase(engine: Engine, request_id: str) -> dict[str, Any]:
    """The erasure itself. ``purge`` makes the backup first; restore calls this on its own copy,
    whose backup is the one being restored. Safe to run again after an interruption."""
    label(request_id)
    engine.access.check("ADMIN")
    connection, ns = engine.db.connection, engine.access.ns
    request = connection.execute(
        "SELECT selector_id FROM deletion_requests WHERE ns=? AND id=?", (ns, request_id)
    ).fetchone()
    require(request is not None, "NOT_AUTHORIZED_OR_NOT_FOUND")
    require(not connection.in_transaction, "PURGE_BUSY")
    connection.execute("PRAGMA secure_delete=ON")
    with engine.db.transaction():
        engine.access.check("ADMIN")
        found = _targets(engine, str(request[0]))
        rows = _receipts(engine, found)
        for name, digests in found.files.items():
            begun = purged(engine, name)
            for digest in digests - begun:
                # A file that is already gone without a recorded intent is loss, not erasure.
                require(_store(engine, name)._path(digest).is_file(), "SOURCE_UNAVAILABLE")
        _scrub(engine, found)
        _record(engine, request_id, rows, "INTENT")
    for name, digests in found.files.items():
        store = _store(engine, name)
        for digest in sorted(digests):
            path = store.root / digest
            safe_path(path)
            _unlink(path)
            require(not path.exists(), "PURGE_BUSY")
    # Old page images live in the log and in free pages until both are rewritten.
    for statement in (
        "PRAGMA wal_checkpoint(TRUNCATE)",
        "VACUUM",
        "PRAGMA wal_checkpoint(TRUNCATE)",
    ):
        row = connection.execute(statement).fetchone()
        require(statement == "VACUUM" or row[0] == 0, "PURGE_BUSY")
    with engine.db.transaction():
        _record(engine, request_id, rows, "ERASED")
    return {name: len(values) for name, values in sorted(found.files.items())} | {
        "atoms": len(found.atoms),
        "events": len(found.events),
    }


def _hidden_only(engine: Engine, request_id: str) -> list[str]:
    """What the denial hid and this purge left in place: tombstoned objects, and the records
    hidden because a relation of theirs is tombstoned (a correction of a denied record)."""
    rows = engine.db.connection.execute(
        "WITH hidden(id) AS ("
        "SELECT object_id FROM tombstones WHERE ns=:ns AND request_id=:request UNION "
        "SELECT b.id FROM tombstones t JOIN relationships r ON r.ns=t.ns AND r.id=t.object_id "
        "JOIN atoms x ON x.ns=r.ns AND x.id IN (r.from_id,r.to_id) "
        "JOIN atoms b ON b.ns=x.ns AND b.event_id=x.event_id "
        "WHERE t.ns=:ns AND t.request_id=:request) "
        "SELECT id FROM hidden WHERE id NOT IN (SELECT selector FROM purge_receipts WHERE ns=:ns "
        "AND request_id=:request AND artifact='canonical_sql' AND phase='ERASED') ORDER BY id",
        {"ns": engine.access.ns, "request": request_id},
    ).fetchall()
    return [str(row[0]) for row in rows]


def purge(engine: Engine, request_id: str, backup: Path) -> dict[str, Any]:
    """Back up, verify, then erase what the request's selector names."""
    label(request_id)
    engine.access.check("ADMIN")
    require(
        engine.db.connection.execute(
            "SELECT 1 FROM deletion_requests WHERE ns=? AND id=?", (engine.access.ns, request_id)
        ).fetchone()
        is not None,
        "NOT_AUTHORIZED_OR_NOT_FOUND",
    )
    made = engine.backup(backup)
    erased = erase(engine, request_id)
    status = purge_status(engine.registry, request_id)
    return {
        **status,
        "erased": erased,
        "hidden_not_erased": _hidden_only(engine, request_id),
        "still_holding_copies": sorted(
            {str(made["path"])}
            | {str(p) for p in engine.root.glob("canonical.sqlite3.before-upgrade-*")}
        ),
        "note": "Identifiers and digests remain. Earlier backups also hold the content.",
    }
