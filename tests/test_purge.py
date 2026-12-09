"""Explicit upgrade and explicit purge (ADR-0041)."""

import json
import sqlite3
from pathlib import Path

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.canonical.corrections import CorrectionRequest
from norn.canonical.database import SCHEMA_VERSION, Database
from norn.canonical.migrate import upgrade
from norn.canonical.registry import Registry
from norn.canonical.sources import SourceStore
from norn.contracts.errors import NornError
from norn.governance.access import Access, HostIdentity
from norn.governance.deletion import purge_status
from norn.integration.engine import Engine
from norn.projection import purge as purging
from norn.projection import restore as restoring
from norn.retrieval.contracts import RecallRequest

CANARY = "CanaryZone"


def holding(root: Path) -> set[str]:
    """Files under ``root`` whose raw bytes contain the canary, in any letter case."""
    needle = CANARY.lower().encode()
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and needle in path.read_bytes().lower()
    }


def answered(engine):
    result = engine.recall(RecallRequest("parked", clock(valid=TUESDAY))).serialize()
    return {row["text"] for row in result["evidence"]}


def seeded(engine):
    secret = engine.write(request("secret", place=CANARY))
    engine.write(request("other", place="ZoneB"))
    engine.project()
    return secret


def test_purge_removes_the_bytes_that_denial_only_hid(engine, tmp_path):
    secret = seeded(engine)
    engine.deny(secret["event_id"], "erase", "synthetic")
    before = holding(engine.root)
    assert {name.split("/")[0] for name in before} >= {"blobs", "projections"}
    assert any(name.startswith("canonical.sqlite3") for name in before)
    result = purging.purge(engine, "erase", tmp_path / "backup")
    assert holding(engine.root) == set()
    assert result["live_store_purged"] and not result["physical_purge_complete"]
    assert result["hidden_not_erased"] == []
    assert result["erased"]["source_blobs"] == 1 and result["erased"]["atoms"] >= 1
    assert result["still_holding_copies"] == [str(tmp_path / "backup")]
    assert holding(tmp_path / "backup"), "the backup made first still holds the content"
    assert answered(engine) == {"Alex parked in ZoneB."}
    # The rows are immutable again, and the store opens and verifies.
    with pytest.raises(sqlite3.DatabaseError):
        engine.db.connection.execute("UPDATE atoms SET qualifiers='[]'")
    with Engine(engine.root, HOST) as reopened:
        assert purge_status(reopened.registry, "erase")["live_store_purged"]
        assert answered(reopened) == {"Alex parked in ZoneB."}
        reopened.project()
        reopened.backup(tmp_path / "after")
    assert holding(tmp_path / "after") == set()
    # Asking again is harmless.
    assert purging.purge(engine, "erase", tmp_path / "again")["live_store_purged"]


def test_bytes_that_a_live_record_shares_are_kept(engine, tmp_path):
    first = engine.write(request("first", place=CANARY))
    second = engine.write(request("second", place=CANARY))
    assert first["source_version"] == second["source_version"]
    engine.project()
    engine.deny(first["event_id"], "erase", "synthetic")
    result = purging.purge(engine, "erase", tmp_path / "backup")
    assert result["erased"]["source_blobs"] == 0 and not result["live_store_purged"]
    assert answered(engine) == {f"Alex parked in {CANARY}."}


def test_a_correction_hidden_with_its_denied_record_is_not_erased(engine, tmp_path):
    first = engine.write(request("first", place=CANARY))
    fix = engine.write(
        request("fix", place="ZoneB"),
        correction=CorrectionRequest(
            first["atom_ids"][0], "SUPERSEDES", "parking", TUESDAY, None, "synthetic"
        ),
    )
    engine.project()
    engine.deny(first["event_id"], "erase", "synthetic")
    result = purging.purge(engine, "erase", tmp_path / "backup")
    assert holding(engine.root) == set()
    # Denial hides the correction too (ADR-0041); purge erases only what the denial named.
    assert answered(engine) == set()
    kept = engine.root / "blobs" / fix["source_version"]
    assert kept.read_bytes() == b"Alex parked in ZoneB."
    assert set(fix["atom_ids"]) <= set(result["hidden_not_erased"])
    assert not result["live_store_purged"]


def test_a_failure_while_rewriting_leaves_rows_and_triggers_as_they_were(
    engine, tmp_path, monkeypatch
):
    secret = seeded(engine)
    engine.deny(secret["event_id"], "erase", "synthetic")

    def broken(*args):
        raise RuntimeError("stop here")

    monkeypatch.setattr(purging, "_record", broken)
    with pytest.raises(RuntimeError):
        purging.purge(engine, "erase", tmp_path / "backup")
    assert holding(engine.root) >= holding(tmp_path / "backup") - {"canonical.sqlite3"}
    with pytest.raises(sqlite3.DatabaseError):
        engine.db.connection.execute("UPDATE atoms SET qualifiers='[]'")
    with Engine(engine.root, HOST) as reopened:
        assert answered(reopened) == {"Alex parked in ZoneB."}


def test_an_interrupted_purge_is_finished_by_running_it_again(engine, tmp_path, monkeypatch):
    secret = seeded(engine)
    engine.deny(secret["event_id"], "erase", "synthetic")
    real = purging._unlink

    def busy(path):
        raise NornError("PURGE_BUSY", "storage", retryable=True)

    monkeypatch.setattr(purging, "_unlink", busy)
    with pytest.raises(NornError, match="PURGE_BUSY"):
        purging.purge(engine, "erase", tmp_path / "first")
    assert not purge_status(engine.registry, "erase")["live_store_purged"]
    assert answered(engine) == {"Alex parked in ZoneB."}
    monkeypatch.setattr(purging, "_unlink", real)
    with Engine(engine.root, HOST) as reopened:
        assert purging.purge(reopened, "erase", tmp_path / "second")["live_store_purged"]
    assert holding(engine.root) == set()


def test_restoring_an_older_backup_erases_the_content_again(engine, tmp_path):
    secret = seeded(engine)
    engine.backup(tmp_path / "old")
    engine.deny(secret["event_id"], "erase", "synthetic")
    purging.purge(engine, "erase", tmp_path / "mid")
    held = restoring.ledger(engine)
    assert held["purged"] == [{"id": "erase"}]
    receipt = restoring.restore(tmp_path / "old", tmp_path / "restored", held, HOST)
    assert receipt["applied"]["purges"] == 1
    assert holding(tmp_path / "restored") == set()
    assert holding(tmp_path / "old"), "the backup itself is untouched"
    with Engine(tmp_path / "restored", HOST) as restored:
        assert answered(restored) == {"Alex parked in ZoneB."}
    # A backup of the purged store restores too, with the files absent.
    engine.backup(tmp_path / "new")
    restoring.restore(tmp_path / "new", tmp_path / "again", restoring.ledger(engine), HOST)
    assert holding(tmp_path / "again") == set()


def test_a_file_that_vanished_without_a_purge_is_still_a_fault(engine, tmp_path):
    secret = seeded(engine)
    engine.deny(secret["event_id"], "erase", "synthetic")
    (engine.root / "blobs" / secret["source_version"]).unlink()
    with pytest.raises(NornError):
        purging.purge(engine, "erase", tmp_path / "backup")


def test_purge_needs_admin_and_a_recorded_denial(engine, tmp_path):
    secret = seeded(engine)
    with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
        purging.purge(engine, "never-denied", tmp_path / "a")
    engine.deny(secret["event_id"], "erase", "synthetic")
    engine.access.grant("writer", "WRITE")
    with Engine(engine.root, HostIdentity(HOST.namespace, "writer")) as writer:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            purging.purge(writer, "erase", tmp_path / "b")
    assert not (tmp_path / "a").exists() and not (tmp_path / "b").exists()
    assert holding(engine.root / "blobs")


def _old_store(root: Path) -> None:
    old = Database(root / "canonical.sqlite3", create=True, target=SCHEMA_VERSION - 1)
    access = Access(old, HOST)
    access.bootstrap()
    Registry(old, SourceStore(root / "blobs"), access).ingest(request())
    old.close()


def test_an_older_store_is_not_upgraded_by_opening_it(tmp_path):
    root = tmp_path / "old"
    _old_store(root)
    before = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    with pytest.raises(NornError, match="UPGRADE_REQUIRED"):
        Engine(root, HOST)
    with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
        upgrade(root, HostIdentity(HOST.namespace, "stranger"))
    assert {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()} == before
    assert upgrade(root, HOST) == {
        "from_version": SCHEMA_VERSION - 1,
        "to_version": SCHEMA_VERSION,
    }
    with Engine(root, HOST) as upgraded:
        assert upgraded.db.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert list(root.glob("canonical.sqlite3.before-upgrade-*"))


def test_the_cli_upgrades_and_purges(tmp_path, capsys, monkeypatch):
    from norn.cli import main

    root = tmp_path / "store"
    _old_store(root)
    head = ["--store", str(root), "--tenant", HOST.namespace.tenant, "--workspace"]
    head += [HOST.namespace.workspace, "--partition", HOST.namespace.partition]
    head += ["--principal", HOST.principal]

    def run(*argv):
        monkeypatch.setattr("sys.argv", ["norn", *head, *argv])
        code = main()
        return code, json.loads(capsys.readouterr().out)

    code, refused = run("project")
    assert code == 2 and refused["error"] == "UPGRADE_REQUIRED"
    assert run("upgrade")[0] == 0
    with Engine(root, HOST) as engine:
        secret = engine.write(request("secret", place=CANARY))
    assert run("deny", secret["event_id"], "--request-id", "erase", "--reason", "synthetic")[0] == 0
    code, done = run("purge", "--request-id", "erase", "--backup", str(tmp_path / "copy"))
    assert code == 0 and done["live_store_purged"], done
    assert holding(root) == set()


def test_a_denied_source_takes_its_event_blob_and_alias_labels_with_it(engine, tmp_path):
    from norn.canonical.identity import register_entity

    secret = engine.write(request("secret", place=CANARY))
    engine.write(request("other", place="ZoneB"))
    # An alias copies text from its span, here onto an entity of its own.
    register_entity(engine.registry, secret["atom_ids"][0], CANARY)
    engine.project()
    source = engine.registry.source_for_atom(secret["atom_ids"][0])["source_id"]
    engine.deny(source, "erase", "synthetic")
    assert holding(engine.root)
    result = purging.purge(engine, "erase", tmp_path / "backup")
    assert holding(engine.root) == set()
    assert result["erased"]["source_blobs"] == 1 and result["live_store_purged"]
    labels = engine.db.connection.execute("SELECT label FROM entity_aliases").fetchall()
    assert CANARY not in {row[0] for row in labels}
    assert answered(engine) == {"Alex parked in ZoneB."}
