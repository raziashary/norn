"""P12-T03: another tenant, a lost grant and a hidden record, through every reader."""

import hashlib
import json
import sys
from datetime import UTC, datetime
from functools import partial

import pytest
from conftest import HOST, TUESDAY, clock, legacy_writer, request

from benchmark.failure_injection.acl_races import between
from benchmark.failure_injection.erasure import occurrences
from benchmark.failure_injection.malformed import write_payload
from norn import cli
from norn.canonical import corrections
from norn.canonical.corrections import CorrectionRequest
from norn.canonical.database import Database
from norn.canonical.registry import Registry
from norn.canonical.sources import SourceStore
from norn.consolidation import proposals, review
from norn.consolidation.aggregates import AggregateSpec
from norn.contracts.errors import NornError
from norn.contracts.identity import Namespace
from norn.governance.access import Access, HostIdentity
from norn.integration import continuity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.projection import restore as restoring
from norn.retrieval import service
from norn.retrieval.contracts import RecallRequest

OTHER = HostIdentity(Namespace("other", "workspace", "local"), "operator")
READER = HostIdentity(HOST.namespace, "reader")
SPEC = AggregateSpec("parking", "parked_in", TUESDAY.replace(day=1), TUESDAY.replace(day=28))
CANARY = "ZoneCanary"
HIDDEN = "NOT_AUTHORIZED_OR_NOT_FOUND"


def fixed():
    return datetime(2026, 10, 20, 12, tzinfo=UTC)


def asked(**changes):
    return RecallRequest("parked", clock(valid=TUESDAY), **changes)


def tenant(root, host, place, *, create=False):
    engine = Engine(root, host, create=create, clock=fixed)
    engine.access.bootstrap()
    receipt = engine.write(request(place=place))
    engine.project()
    return engine, receipt


def refusal(call):
    with pytest.raises(NornError) as caught:
        call()
    return caught.value.code


def test_the_other_tenants_identifiers_answer_like_unknown_ones(tmp_path):
    root = tmp_path / "shared"
    first, theirs = tenant(root, HOST, CANARY, create=True)
    packet = continuity.pack(first, context(first.recall(asked())), goal="find the car")
    proposal = proposals.propose(first, SPEC, clock(valid=TUESDAY))
    second, mine = tenant(root, OTHER, "ZoneMine")
    with first, second:
        assert first.read(theirs["event_id"], clock()).serialize()["atoms"]
        unknown = "event_" + "0" * 64
        for identifier in (theirs["event_id"], unknown):
            assert refusal(partial(second.read, identifier, clock())) == HIDDEN
            assert refusal(partial(second.deny, identifier, "deny-x", "wrong")) == HIDDEN
        view = second.recall(asked()).serialize()
        assert [item["text"] for item in view["evidence"]] == ["Alex parked in ZoneMine."]
        assert not occurrences(CANARY, view)
        assert occurrences(CANARY, first.recall(asked()).serialize())
        assert refusal(lambda: continuity.resume(second, packet, clock())) == (
            "CONTEXT_SCOPE_MISMATCH"
        )
        assert refusal(lambda: review.serve(second, proposal, clock())) == refusal(
            lambda: review.serve(second, "proposal_" + "0" * 64, clock())
        )


def test_identical_bytes_in_another_tenant_do_not_change_this_tenants_receipt(tmp_path):
    receipts = []
    for world, place in (("seen", CANARY), ("unseen", "ZoneElse")):
        root = tmp_path / world
        first, _ = tenant(root, HOST, place, create=True)
        first.close()
        second, receipt = tenant(root, OTHER, CANARY)
        view = second.read(receipt["event_id"], clock()).serialize()
        second.close()
        receipts.append((receipt, view["atoms"]))
    assert receipts[0] == receipts[1]


def test_a_grant_lost_between_ranking_and_release_releases_nothing(engine, monkeypatch):
    engine.write(request(place=CANARY))
    engine.access.grant("reader", "READ")
    engine.project()
    with Engine(engine.root, READER) as reader:
        assert occurrences(CANARY, reader.recall(asked()).serialize())
        monkeypatch.setattr(
            service,
            "assemble_hits",
            between(
                service.assemble_hits, lambda: engine.access.grant("reader", "READ", revoke=True)
            ),
        )
        try:
            released = reader.recall(asked()).serialize()
        except NornError as error:
            assert error.code in {HIDDEN, "QUERY_SECURITY_CHANGED"}
        else:
            assert not occurrences(CANARY, released)


def test_denying_a_correction_withholds_the_corrected_report_too(engine):
    first = engine.write(request())
    fix = engine.write(
        request("fix", place="ZoneB"),
        correction=CorrectionRequest(
            first["atom_ids"][0], "SUPERSEDES", "parking", TUESDAY, None, "source-correction"
        ),
    )
    engine.deny(fix["event_id"], "deny-fix", "wrong")
    assert refusal(lambda: engine.read(first["event_id"], clock())) == HIDDEN


def test_export_and_restore_need_administration(engine, tmp_path):
    engine.write(request())
    engine.access.grant("reader", "READ")
    engine.backup(tmp_path / "backup")
    held = restoring.ledger(engine)
    with Engine(engine.root, READER) as reader:
        assert refusal(lambda: restoring.ledger(reader)) == HIDDEN
    assert (
        refusal(lambda: restoring.restore(tmp_path / "backup", tmp_path / "restored", held, READER))
        == HIDDEN
    )
    assert not list(tmp_path.glob("restored*"))


def test_undefended_opening_an_older_store_upgrades_it_before_any_access_check(tmp_path):
    root = tmp_path / "old"
    path = root / "canonical.sqlite3"
    old = legacy_writer(Database(path, create=True, target=4))
    access = Access(old, HOST)
    access.bootstrap()
    event = Registry(old, SourceStore(root / "blobs"), access).ingest(request())["event_id"]
    old.close()
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    with Engine(root, HostIdentity(HOST.namespace, "stranger")) as stranger:
        assert refusal(lambda: stranger.read(event, clock())) == HIDDEN
    assert hashlib.sha256(path.read_bytes()).hexdigest() != before
    assert list(root.glob("canonical.sqlite3.before-upgrade-*"))


def command(monkeypatch, capsys, engine, principal, *arguments):
    namespace = HOST.namespace
    argv = ["norn", "--store", str(engine.root), "--tenant", namespace.tenant]
    argv += ["--workspace", namespace.workspace, "--partition", namespace.partition]
    monkeypatch.setattr(sys, "argv", [*argv, "--principal", principal, *arguments])
    code = cli.main()
    return code, json.loads(capsys.readouterr().out)


def test_a_reader_is_refused_every_command_that_changes_or_administers(
    engine, tmp_path, monkeypatch, capsys
):
    receipt = engine.write(request())
    engine.access.grant("reader", "READ")
    payload = tmp_path / "write.json"
    payload.write_text(json.dumps(write_payload()), encoding="utf-8")
    atom = receipt["atom_ids"][0]
    attempts = {
        "write": ["--input", str(payload)],
        "grant": ["reader", "ADMIN"],
        "revoke": ["operator", "ADMIN"],
        "deny": [receipt["event_id"], "--request-id", "r1", "--reason", "wrong"],
        "retract": [atom, "--valid-from", "2026-01-06T09:00:00Z", "--reason", "wrong"],
        "project": [],
        "binding-project": ["--variant", "B0"],
        "journal": [],
        "audit": [],
        "purge-status": ["r1"],
        "security-ledger": ["--output", str(tmp_path / "ledger.json")],
        "backup": [str(tmp_path / "backup")],
    }
    state = "SELECT commit_seq, security_epoch FROM namespaces"
    before = tuple(engine.db.connection.execute(state).fetchone())
    for name, arguments in attempts.items():
        code, answer = command(monkeypatch, capsys, engine, "reader", name, *arguments)
        assert (code, answer["error"]) == (2, HIDDEN), name
    assert tuple(engine.db.connection.execute(state).fetchone()) == before
    assert not (tmp_path / "ledger.json").exists() and not (tmp_path / "backup").exists()
    assert command(monkeypatch, capsys, engine, "operator", "journal")[0] == 0
    assert command(monkeypatch, capsys, engine, "operator", "write", *attempts["write"])[0] == 0


def test_an_atom_cannot_collect_more_relations_than_a_read_returns(engine, monkeypatch):
    """R45: appends are capped per atom over its whole life, so a read never has to cut."""
    monkeypatch.setattr(corrections, "MAX_RELATIONS", 2)
    first = engine.write(request())
    link = CorrectionRequest(
        first["atom_ids"][0], "ADDITIONAL_EVIDENCE", "parking", TUESDAY, None, "source-correction"
    )
    for number in range(2):
        engine.write(request(f"more-{number}"), correction=link)
    with pytest.raises(NornError, match="ATOM_APPEND_BUDGET"):
        engine.write(request("one-too-many"), correction=link)
