"""P12-T06: a killed process, no space and changed bytes, then what the store answers."""

import json
import subprocess
import sys

import pytest
from conftest import HOST, REPO, TUESDAY, clock, request

from benchmark.failure_injection import storage
from benchmark.failure_injection.poisoning import claim
from norn import cli
from norn.contracts.errors import NornError
from norn.integration import engine as engine_module
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest


def kill(point, root):
    namespace = HOST.namespace
    finished = subprocess.run(
        [sys.executable, "-m", "benchmark.failure_injection.storage", point, str(root)]
        + [namespace.tenant, namespace.workspace, namespace.partition, HOST.principal],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert finished.returncode == storage.KILLED, finished.stderr


def blobs(root):
    return sorted(p.name for p in (root / "blobs").iterdir() if len(p.name) == 64)


def counts(engine):
    return tuple(
        engine.db.connection.execute(
            "SELECT commit_seq, (SELECT count(*) FROM events) FROM namespaces"
        ).fetchone()
    )


def recall(engine):
    return engine.recall(RecallRequest("parked", clock(valid=TUESDAY))).serialize()


def test_a_write_killed_before_commit_leaves_nothing_and_can_be_repeated(engine):
    engine.write(request())
    before, held = counts(engine), blobs(engine.root)
    kill("before_commit", engine.root)
    with Engine(engine.root, HOST) as reopened:
        assert counts(reopened) == before and blobs(reopened.root) == held
        reopened.write(claim("killed", "Alex parked in ZoneZ."))
        assert counts(reopened)[1] == before[1] + 1


def test_undefended_a_write_killed_after_the_blob_link_leaves_an_orphan_blob(engine):
    engine.write(request())
    before, held = counts(engine), blobs(engine.root)
    kill("after_blob_link", engine.root)
    with Engine(engine.root, HOST) as reopened:
        assert counts(reopened) == before
        assert len(blobs(reopened.root)) == len(held) + 1
        reopened.write(claim("killed", "Alex parked in ZoneZ."))
        assert counts(reopened)[1] == before[1] + 1


def test_a_write_killed_after_commit_survives_and_its_redelivery_adds_nothing(engine):
    kill("after_commit", engine.root)
    with Engine(engine.root, HOST) as reopened:
        survived = counts(reopened)
        assert survived[1] == 1
        again = reopened.write(claim("killed", "Alex parked in ZoneZ."))
        assert counts(reopened) == survived
        view = reopened.read(again["event_id"], clock()).serialize()
        assert view["atoms"][0]["citations"][0]["text"] == "Alex parked in ZoneZ."


def test_a_backup_whose_cleanup_also_fails_says_so(engine, tmp_path, monkeypatch):
    engine.write(request())
    monkeypatch.setattr(engine_module.shutil, "copyfile", storage.no_space)
    monkeypatch.setattr(engine_module.shutil, "rmtree", lambda *_args, **_kwargs: None)
    with pytest.raises(NornError, match="BACKUP_PARTIAL_LEFT"):
        engine.backup(tmp_path / "backup")


def test_a_publication_killed_midway_is_not_served_and_can_be_rebuilt(engine):
    engine.write(request())
    kill("during_publication", engine.root)
    with Engine(engine.root, HOST) as reopened:
        assert recall(reopened)["reason"] == "PROJECTION_NOT_READY"
        reopened.project()
        assert recall(reopened)["evidence"]


def test_a_write_with_no_space_reports_storage_and_stores_nothing(
    engine, tmp_path, monkeypatch, capsys
):
    from benchmark.failure_injection.malformed import write_payload

    payload = tmp_path / "write.json"
    payload.write_text(json.dumps(write_payload()), encoding="utf-8")
    namespace = HOST.namespace
    arguments = ["norn", "--store", str(engine.root), "--tenant", namespace.tenant]
    arguments += ["--workspace", namespace.workspace, "--partition", namespace.partition]
    arguments += ["--principal", HOST.principal, "write", "--input", str(payload)]
    before = counts(engine)
    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", arguments)
        patch.setattr("norn.canonical.sources.os.fsync", storage.no_space)
        assert cli.main() == 3
    assert json.loads(capsys.readouterr().out)["error"] == "STORAGE_UNAVAILABLE"
    assert counts(engine) == before
    assert not list((engine.root / "blobs").iterdir())
    monkeypatch.setattr(sys, "argv", arguments)
    assert cli.main() == 0


def test_a_backup_that_runs_out_of_space_leaves_nothing_behind(engine, tmp_path, monkeypatch):
    engine.write(request())
    destination = tmp_path / "backup"
    with monkeypatch.context() as patch:
        patch.setattr(engine_module.shutil, "copyfile", storage.no_space)
        with pytest.raises(OSError):
            engine.backup(destination)
    assert not destination.exists()
    assert engine.backup(destination)["verified"] is True


def test_a_changed_source_blob_is_refused(engine):
    receipt = engine.write(request())
    assert engine.read(receipt["event_id"], clock()).serialize()["atoms"]
    blob = engine.root / "blobs" / receipt["source_version"]
    blob.write_bytes(b"Alex parked in ZoneB.")
    with pytest.raises(NornError, match="SOURCE_INTEGRITY"):
        engine.read(receipt["event_id"], clock())


def test_a_changed_projection_artifact_releases_no_evidence(engine):
    engine.write(request())
    engine.project()
    assert recall(engine)["evidence"]
    for path in (engine.root / "projections").iterdir():
        path.write_bytes(b"{}")
    try:
        released = recall(engine)
    except NornError as error:
        assert error.code == "SOURCE_INTEGRITY"
    else:
        assert released["evidence"] == [] and released["status"] == "VERIFICATION_UNAVAILABLE"


@pytest.mark.parametrize("damage", ["header", "newer_schema"])
def test_a_damaged_or_newer_database_is_refused_without_a_traceback(
    engine, monkeypatch, capsys, damage
):
    engine.write(request())
    path = engine.root / "canonical.sqlite3"
    if damage == "newer_schema":
        engine.db.connection.execute("PRAGMA user_version=999")
        engine.close()
    else:
        engine.close()
        path.write_bytes(b"x" * 100 + path.read_bytes()[100:])
    before = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["norn", "--store", str(engine.root), "journal"])
    code = cli.main()
    answer = json.loads(capsys.readouterr().out)
    assert code in (2, 3)
    assert answer["error"] == (
        "UNSUPPORTED_SCHEMA" if damage == "newer_schema" else "STORE_INTEGRITY"
    )
    assert path.read_bytes() == before
