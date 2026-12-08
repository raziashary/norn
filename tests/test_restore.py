"""P11-T10: a restored backup does not bring back what was withdrawn after it was taken."""

import json
import subprocess
import sys

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.contracts.errors import NornError
from norn.contracts.identity import canonical, digest
from norn.governance.access import HostIdentity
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
    assert receipt["applied"] == {"denials": 1, "labels": 1, "revocations": 2}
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


def test_a_shortened_ledger_with_a_new_digest_is_not_detected(tmp_path):
    events, held = scenario(tmp_path)
    shortened = redigest({**held, "denials": []})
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
    with pytest.raises(NornError):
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
