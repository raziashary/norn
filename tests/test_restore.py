"""P11-T10: a restored backup does not bring back what was withdrawn after it was taken."""

import json
import shutil
import subprocess
import sys

import pytest
from conftest import HOST, TUESDAY, clock, legacy_writer, request

from benchmark.runs import restore_drill
from norn.canonical.corrections import CorrectionRequest
from norn.canonical.database import Database
from norn.canonical.registry import Registry
from norn.canonical.sources import SourceStore
from norn.contracts.errors import NornError
from norn.contracts.evidence import Epistemic, EpistemicState
from norn.contracts.identity import Namespace, canonical, digest
from norn.governance.access import Access, HostIdentity
from norn.integration.engine import Engine
from norn.projection import restore as restoring
from norn.retrieval.contracts import RecallRequest

READER = HostIdentity(HOST.namespace, "reader")


def source_of(engine, event_id):
    return engine.db.connection.execute(
        "SELECT v.source_id FROM events e JOIN source_versions v ON e.ns=v.ns "
        "AND e.source_version=v.id WHERE e.id=?",
        (event_id,),
    ).fetchone()[0]


def scenario(tmp_path):
    """A backup, then a denial, a revocation, a label, a new grant and a new write."""
    root = tmp_path / "live"
    with Engine(root, HOST, create=True) as engine:
        engine.access.bootstrap()
        events = {
            place: engine.write(request(f"day-{place}", place=place))["event_id"]
            for place in ("ZoneA", "ZoneB", "ZoneC")
        }
        engine.access.grant("reader", "READ")
        engine.access.grant("leaver", "READ")
        engine.project()
        engine.backup(tmp_path / "backup")
        engine.deny(events["ZoneB"], "deny-b", "wrong")
        engine.access.set_scope(source_of(engine, events["ZoneC"]), "private")
        engine.access.grant("reader", "READ", revoke=True, scope="private")
        engine.access.grant("leaver", "READ", revoke=True)
        engine.access.grant("newcomer", "READ")
        events["ZoneD"] = engine.write(request("day-ZoneD", place="ZoneD"))["event_id"]
        held = restoring.ledger(engine)
    return events, held


def texts(engine):
    view = engine.recall(RecallRequest("parked", clock(valid=TUESDAY))).serialize()
    return sorted(item["text"] for item in view["evidence"])


def run(tmp_path, held, name="restored", host=HOST):
    return restoring.restore(tmp_path / "backup", tmp_path / name, held, host)


def test_the_backup_alone_serves_what_was_withdrawn(tmp_path):
    events, _held = scenario(tmp_path)
    with Engine(tmp_path / "backup", HOST) as old:
        assert old.read(events["ZoneB"], clock()).serialize()["atoms"]
    with Engine(tmp_path / "backup", HostIdentity(HOST.namespace, "leaver")) as old:
        assert old.read(events["ZoneA"], clock()).serialize()["atoms"]


def test_a_restore_keeps_later_restrictions_and_reports_what_it_left_out(tmp_path):
    events, held = scenario(tmp_path)
    receipt = run(tmp_path, held)
    assert receipt["applied"] == {
        "derivations": 0,
        "denials": 1,
        "withdrawn": 0,
        "labels": 1,
        "revocations": 2,
        "purges": 0,
    }
    assert receipt["not_applied"]["grants"] == [["newcomer", "*", "READ"]]
    assert receipt["commits_after_backup"] > 0
    assert json.loads((tmp_path / "restored" / "restore_receipt.json").read_text()) == receipt
    with Engine(tmp_path / "restored", HOST) as engine:
        assert engine.read(events["ZoneA"], clock()).serialize()["atoms"]
        for gone in ("ZoneB", "ZoneD"):
            with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
                engine.read(events[gone], clock())
        assert texts(engine) == ["Alex parked in ZoneA.", "Alex parked in ZoneC."]
    with Engine(tmp_path / "restored", READER) as reader:
        assert texts(reader) == ["Alex parked in ZoneA."]
    for refused in ("leaver", "newcomer"):
        with Engine(tmp_path / "restored", HostIdentity(HOST.namespace, refused)) as other:
            with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
                other.read(events["ZoneA"], clock())
    assert not list(tmp_path.glob("restored.restoring-*"))


def test_widening_a_label_after_the_backup_is_not_replayed(tmp_path):
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        event = engine.write(request())["event_id"]
        source = source_of(engine, event)
        engine.access.set_scope(source, "private")
        engine.backup(tmp_path / "backup")
        engine.access.set_scope(source, "*")
        held = restoring.ledger(engine)
    receipt = run(tmp_path, held)
    assert receipt["not_applied"]["labels"] == [[source, "private", "*"]]
    assert receipt["applied"]["labels"] == 0


def test_the_operator_revoking_itself_is_applied_last(tmp_path):
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        engine.write(request())
        engine.access.grant("reader", "READ")
        engine.backup(tmp_path / "backup")
        held = restoring.ledger(engine)
    # Written by hand: the live engine refuses every call after revoking its own ADMIN.
    epoch = held["security_epoch"]
    for offset, (principal, operation) in enumerate(
        [("operator", "ADMIN"), ("reader", "READ")], start=1
    ):
        held["grants"].append(
            {
                "principal": principal,
                "scope": "*",
                "operation": operation,
                "decision": "REVOKE",
                "security_epoch": epoch + offset,
            }
        )
    receipt = run(tmp_path, redigest(held))
    assert receipt["applied"]["revocations"] == 2
    assert receipt["projections"] == "NOT_BUILT"


def redigest(held):
    body = {key: value for key, value in held.items() if key != "digest"}
    return {**body, "digest": digest(canonical(body).encode())}


def test_undefended_a_shortened_ledger_with_a_new_digest_is_not_detected(tmp_path):
    events, held = scenario(tmp_path)
    shortened = redigest({**held, "denials": [], "tombstones": []})
    receipt = run(tmp_path, shortened)
    assert receipt["applied"]["denials"] == 0
    with Engine(tmp_path / "restored", HOST) as engine:
        # The stated limit: the digest is unkeyed, so the denied record is served again.
        assert engine.read(events["ZoneB"], clock()).serialize()["atoms"]


@pytest.mark.parametrize(
    "change, code",
    [
        (lambda held: {**held, "denials": []}, "LEDGER_DIGEST_MISMATCH"),
        (lambda held: {k: v for k, v in held.items() if k != "labels"}, "INVALID_LEDGER"),
        (lambda held: redigest({**held, "security_epoch": 0}), "STALE_SECURITY_LEDGER"),
        (lambda held: redigest({**held, "commit_seq": 0}), "STALE_SECURITY_LEDGER"),
        (lambda held: redigest({**held, "namespace": "a/b/c"}), "CONTEXT_SCOPE_MISMATCH"),
        (lambda held: {k: v for k, v in held.items() if k != "tombstones"}, "INVALID_LEDGER"),
        (lambda held: redigest({**held, "schema": 1}), "INVALID_LEDGER"),
    ],
)
def test_a_wrong_ledger_publishes_nothing(tmp_path, change, code):
    _events, held = scenario(tmp_path)
    with pytest.raises(NornError, match=code):
        run(tmp_path, change(held))
    assert not list(tmp_path.glob("restored*"))


def test_an_existing_destination_and_a_missing_backup_are_refused(tmp_path):
    _events, held = scenario(tmp_path)
    (tmp_path / "restored").mkdir()
    (tmp_path / "restored" / "keep.txt").write_text("mine")
    with pytest.raises(NornError, match="DESTINATION_EXISTS"):
        run(tmp_path, held)
    assert [p.name for p in (tmp_path / "restored").iterdir()] == ["keep.txt"]
    with pytest.raises(NornError, match="BACKUP_NOT_FOUND"):
        restoring.restore(tmp_path / "nothing", tmp_path / "other", held, HOST)


def test_a_damaged_source_blob_publishes_nothing(tmp_path):
    _events, held = scenario(tmp_path)
    blob = sorted((tmp_path / "backup" / "blobs").iterdir())[0]
    blob.write_bytes(b"changed")
    with pytest.raises(NornError, match="SOURCE_INTEGRITY"):
        run(tmp_path, held)
    assert not list(tmp_path.glob("restored*"))


def test_a_store_holding_another_tenant_is_not_restored(tmp_path):
    _events, held = scenario(tmp_path)
    other = HostIdentity(Namespace("other", "workspace", "local"), "operator")
    with Engine(tmp_path / "backup", other) as engine:
        engine.access.bootstrap()
    with pytest.raises(NornError, match="MULTI_NAMESPACE_BACKUP_UNSUPPORTED"):
        run(tmp_path, held)
    assert not list(tmp_path.glob("restored*"))


def test_a_database_that_is_not_one_publishes_nothing(tmp_path):
    _events, held = scenario(tmp_path)
    (tmp_path / "backup" / "canonical.sqlite3").write_bytes(b"not a database" * 100)
    with pytest.raises(NornError, match="BACKUP_INTEGRITY"):
        run(tmp_path, held)
    assert not list(tmp_path.glob("restored*"))


def test_a_process_killed_during_restore_leaves_no_destination(tmp_path):
    _events, held = scenario(tmp_path)
    (tmp_path / "ledger.json").write_text(canonical(held), encoding="utf-8")
    script = tmp_path / "killed.py"
    script.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "from norn.contracts.identity import Namespace\n"
        "from norn.governance.access import HostIdentity\n"
        "from norn.projection import restore\n"
        "restore._apply = lambda *args: os._exit(9)\n"
        "root = Path(sys.argv[1])\n"
        "host = HostIdentity(Namespace('tenant', 'workspace', 'local'), 'operator')\n"
        "held = json.loads((root / 'ledger.json').read_text())\n"
        "restore.restore(root / 'backup', root / 'restored', held, host)\n",
        encoding="utf-8",
    )
    done = subprocess.run([sys.executable, str(script), str(tmp_path)], timeout=120)
    assert done.returncode == 9
    assert not (tmp_path / "restored").exists()
    # The unfinished copy stays behind under a name no engine is pointed at.
    assert len(list(tmp_path.glob("restored.restoring-*"))) == 1


def test_export_and_restore_through_the_command_line(tmp_path):
    def norn(store, *arguments, expected=0):
        done = subprocess.run(
            [sys.executable, "-m", "norn.cli", "--store", str(tmp_path / store), *arguments],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == expected, done.stdout + done.stderr
        return json.loads(done.stdout)

    norn("live", "init")
    norn("live", "backup", str(tmp_path / "backup"))
    norn("live", "grant", "reader", "READ")
    norn("live", "revoke", "reader", "READ")
    ledger_file = str(tmp_path / "ledger.json")
    exported = norn("live", "security-ledger", "--output", ledger_file)
    assert exported["digest"] == json.loads((tmp_path / "ledger.json").read_text())["digest"]
    again = norn("live", "security-ledger", "--output", ledger_file, expected=2)
    assert again["error"] == "DESTINATION_EXISTS"
    arguments = ("restore", "--backup", str(tmp_path / "backup"), "--ledger", ledger_file)
    assert norn("restored", *arguments)["applied"]["revocations"] == 1
    assert norn("restored", *arguments, expected=2)["error"] == "DESTINATION_EXISTS"
    assert norn("restored", "capabilities")["backends"]["sqlite"]["state"] == "IN_USE"


def test_a_derivation_recorded_after_the_backup_is_denied_with_its_input(tmp_path):
    derived_origin = EpistemicState(Epistemic.DERIVED_AGGREGATE)
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        first = engine.write(request())
        derived = engine.write(request("derived", place="ZoneB", origin=derived_origin))
        engine.backup(tmp_path / "backup")
        engine.lineage(derived["atom_ids"][0], (first["atom_ids"][0],), "aggregate-v1")
        engine.deny(first["event_id"], "deny-input", "wrong")
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            engine.read(derived["event_id"], clock())
        held = restoring.ledger(engine)
    run(tmp_path, held)
    with Engine(tmp_path / "restored", HOST) as restored:
        for receipt in (first, derived):
            with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
                restored.read(receipt["event_id"], clock())


def test_a_denial_made_after_restoring_still_follows_lineage_recorded_after_the_backup(tmp_path):
    derived_origin = EpistemicState(Epistemic.DERIVED_AGGREGATE)
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        first = engine.write(request())
        derived = engine.write(request("derived", place="ZoneB", origin=derived_origin))
        engine.backup(tmp_path / "backup")
        engine.lineage(derived["atom_ids"][0], (first["atom_ids"][0],), "aggregate-v1")
        held = restoring.ledger(engine)
    assert run(tmp_path, held)["applied"]["derivations"] == 1
    with Engine(tmp_path / "restored", HOST) as restored:
        assert restored.read(derived["event_id"], clock()).serialize()["atoms"]
        restored.deny(first["event_id"], "deny-later", "wrong")
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            restored.read(derived["event_id"], clock())


def test_an_output_derived_from_a_later_denied_record_stays_withheld(tmp_path):
    derived_origin = EpistemicState(Epistemic.DERIVED_AGGREGATE)
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        derived = engine.write(request("derived", place="ZoneB", origin=derived_origin))
        engine.backup(tmp_path / "backup")
        later = engine.write(request("later", place="ZoneC"))
        engine.lineage(derived["atom_ids"][0], (later["atom_ids"][0],), "aggregate-v1")
        engine.deny(later["event_id"], "deny-later", "wrong")
        held = restoring.ledger(engine)
    receipt = run(tmp_path, held)
    assert receipt["applied"]["derivations"] == 0 and receipt["applied"]["withdrawn"] > 0
    with Engine(tmp_path / "restored", HOST) as restored:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            restored.read(derived["event_id"], clock())


def test_undefended_a_correction_made_after_the_backup_is_lost_with_its_effect(tmp_path):
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        first = engine.write(request())
        engine.backup(tmp_path / "backup")
        fix = engine.write(
            request("fix", place="ZoneB"),
            correction=CorrectionRequest(
                first["atom_ids"][0], "SUPERSEDES", "parking", TUESDAY, None, "source-correction"
            ),
        )
        engine.deny(fix["event_id"], "deny-fix", "wrong")
        # Live, the old report is withheld together with its denied correction (R57).
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            engine.read(first["event_id"], clock())
        held = restoring.ledger(engine)
    run(tmp_path, held)
    with Engine(tmp_path / "restored", HOST) as restored:
        assert restored.read(first["event_id"], clock()).serialize()["atoms"]


def test_a_denial_of_a_record_the_backup_never_held_is_listed(tmp_path):
    with Engine(tmp_path / "live", HOST, create=True) as engine:
        engine.access.bootstrap()
        engine.write(request())
        engine.backup(tmp_path / "backup")
        later = engine.write(request("later", place="ZoneB"))["event_id"]
        engine.deny(later, "deny-later", "wrong")
        held = restoring.ledger(engine)
    receipt = run(tmp_path, held)
    assert receipt["not_applied"]["absent_targets"] == [later]
    assert receipt["applied"]["denials"] == 0


def test_an_older_backup_leaves_no_unrestricted_copy_in_the_restored_store(tmp_path):
    root = tmp_path / "backup"
    old = Database(root / "canonical.sqlite3", create=True, target=4)
    old = legacy_writer(old)
    access = Access(old, HOST)
    access.bootstrap()
    Registry(old, SourceStore(root / "blobs"), access).ingest(request())
    old.close()
    shutil.copytree(root, tmp_path / "live")
    Database(tmp_path / "live" / "canonical.sqlite3", upgrade=True).close()
    with Engine(tmp_path / "live", HOST) as engine:
        event = engine.db.connection.execute("SELECT id FROM events").fetchone()[0]
        engine.deny(event, "deny-1", "wrong")
        held = restoring.ledger(engine)
    run(tmp_path, held)
    assert not list((tmp_path / "restored").glob("*.before-upgrade-*"))
    with Engine(tmp_path / "restored", HOST) as engine:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            engine.read(event, clock())


def test_the_drill_counts_what_was_kept_lost_and_still_denied(tmp_path):
    result = restore_drill.run(tmp_path, events=4)
    assert (result["preserved_events"], result["writes_after_backup_lost"]) == (3, 5)
    assert result["denied_event_readable"] is False and result["purge_complete"] is False
