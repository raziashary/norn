"""A later turn re-reads its evidence; the packet is never a source of truth (P09-T02)."""

import copy
import json
import subprocess
import sys

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.canonical.corrections import CorrectionRequest
from norn.contracts.errors import NornError
from norn.contracts.identity import Namespace, stable_id
from norn.governance.access import HostIdentity
from norn.integration import continuity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest


def first_turn(engine, **changes):
    engine.write(request())
    engine.project()
    options = {"subject": "Alex", "predicates": ("parked_in",)} | changes
    current = context(engine.recall(RecallRequest("where did Alex park", clock(), **options)))
    return continuity.pack(engine, current, goal="find the car", attempts=("looked at level 1",))


def test_a_restarted_turn_reads_the_episode_and_keeps_the_open_gaps(engine):
    packet = first_turn(engine, requested_fields=("parked_in", "parking_level"))
    assert "ZoneA" not in json.dumps(packet)  # no source text travels
    with Engine(engine.root, engine.access.host) as later:
        got = continuity.resume(later, json.loads(json.dumps(packet)), clock())
    assert got["open_gaps"] == ["parking_level"]
    assert got["items"][0]["state"] == "CURRENT"
    assert got["items"][0]["quoted_source"] == "Alex parked in ZoneA."
    assert got["unverified_attempts"] == ["looked at level 1"] and not got["authorizes_action"]


def test_a_context_too_large_to_resume_is_not_packed(engine):
    current = {"items": [None] * (continuity.MAX_ITEMS + 1)}
    with pytest.raises(NornError, match="PACKET_BUDGET"):
        continuity.pack(engine, current, goal="too much")


def atom_of(engine, packet):
    """The atom behind the packet's first handle, looked up in the store the test owns."""
    return engine.db.connection.execute(
        "SELECT id FROM atoms WHERE ns=? AND event_id=?",
        (engine.access.ns, packet["handles"][0]["event_id"]),
    ).fetchone()[0]


def test_a_packet_holds_nothing_a_guess_can_be_tested_against(engine):
    packet = first_turn(engine)
    atom = atom_of(engine, packet)
    row = engine.registry.source_for_atom(atom)
    held = json.dumps(packet)
    for revealing in (atom, row["version_id"], row["digest"], row["source_id"]):
        assert revealing not in held
    assert set(packet["handles"][0]) == {
        "event_id",
        "ref",
        "assertion_status",
        "applicability",
        "state_seal",
    }


def test_a_packet_does_not_resume_once_the_store_key_is_gone(engine):
    packet = first_turn(engine)
    assert continuity.resume(engine, packet, clock())["items"][0]["state"] == "CURRENT"
    (engine.root / continuity.KEY_FILE).unlink()
    got = continuity.resume(engine, packet, clock())
    assert got["items"][0]["state"] == "UNAVAILABLE" and "ZoneA" not in json.dumps(got)


def test_a_correction_between_turns_shows_as_changed(engine):
    packet = first_turn(engine)
    engine.write(
        request("fix", place="ZoneB"),
        correction=CorrectionRequest(
            atom_of(engine, packet), "SUPERSEDES", "parking", TUESDAY, None, "wrong-zone"
        ),
    )
    got = continuity.resume(engine, packet, clock())
    assert got["items"][0]["state"] == "CHANGED"
    assert got["items"][0]["applicability"] == "SUPERSEDED"


def test_a_denial_between_turns_leaves_no_text_or_reason_after_a_restart(engine):
    packet = first_turn(engine)
    atom = atom_of(engine, packet)
    version = engine.registry.source_for_atom(atom)["version_id"]
    engine.deny(
        stable_id("source", engine.access.ns, version),
        "erase",
        "synthetic-control",
    )
    with Engine(engine.root, engine.access.host) as later:
        got = continuity.resume(later, packet, clock())
    handle = packet["handles"][0]
    assert got["items"] == [
        {"event_id": handle["event_id"], "ref": handle["ref"], "state": "UNAVAILABLE"}
    ]
    assert "ZoneA" not in json.dumps(got)


@pytest.mark.parametrize(
    "host",
    [
        HostIdentity(Namespace("tenant", "other", "local"), HOST.principal),
        HostIdentity(HOST.namespace, "someone-else"),
    ],
    ids=["workspace", "principal"],
)
def test_a_packet_does_not_resume_for_another_workspace_or_principal(engine, host):
    packet = first_turn(engine)
    with Engine(engine.root, host) as other:
        if host.namespace != HOST.namespace:
            other.access.bootstrap()
        with pytest.raises(NornError) as refused:
            continuity.resume(other, packet, clock())
    assert refused.value.code == "CONTEXT_SCOPE_MISMATCH"


@pytest.mark.parametrize(
    "damage",
    [
        lambda p: p.update(extra=1),
        lambda p: p.pop("handles"),
        lambda p: p.update(handles=p["handles"] * 65),
        lambda p: p.update(goal="x" * 501),
        lambda p: p["handles"][0].update(quoted_source="invented"),
        lambda p: p.update(eligible_not_included=-1),
        lambda p: p.update(unverified_attempts=["x"] * 9),
        lambda p: p.update(schema=True),
        lambda p: p.update(status=7),
        lambda p: p.update(packed="yesterday"),
    ],
)
def test_a_damaged_packet_is_refused(engine, damage):
    packet = copy.deepcopy(first_turn(engine))
    damage(packet)
    with pytest.raises(NornError, match="INVALID_PACKET"):
        continuity.resume(engine, packet, clock())


def test_a_forged_handle_shows_nothing_of_the_real_source(engine):
    packet = first_turn(engine)
    packet["handles"][0]["ref"] = "0" * 64
    with pytest.raises(NornError, match="INVALID_PACKET") as refused:
        continuity.resume(engine, packet, clock())
    assert "ZoneA" not in json.dumps(refused.value.envelope())


def test_a_revocation_during_the_reread_withholds_the_whole_answer(engine, monkeypatch):
    packet = first_turn(engine)
    reread = continuity._reread

    def revoke_after(*arguments):
        item = reread(*arguments)
        engine.access.grant(engine.access.host.principal, "READ", revoke=True)
        return item

    monkeypatch.setattr(continuity, "_reread", revoke_after)
    with pytest.raises(NornError, match="QUERY_SECURITY_CHANGED|NOT_AUTHORIZED"):
        continuity.resume(engine, packet, clock())


def test_write_project_exit_and_resume_through_the_command_line(tmp_path):
    def norn(*arguments, expected=0):
        done = subprocess.run(
            [sys.executable, "-m", "norn.cli", "--store", str(tmp_path / "store"), *arguments],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == expected, done.stdout + done.stderr
        return json.loads(done.stdout)

    def save(name, data):
        path = tmp_path / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    text = "Alex parked in ZoneA."
    norn("init")
    norn(
        "write",
        "--input",
        save(
            "write.json",
            {
                "schema_version": 1,
                "delivery": "d1",
                "occurrence": "o1",
                "content": text,
                "event_time": {"kind": "EXACT", "start": "2026-01-06T09:00:00Z"},
                "observed_at": "2026-01-06T09:00:00Z",
                "atoms": [
                    {
                        "subject": "Alex",
                        "predicate": "parked_in",
                        "value": {"tag": "TEXT", "value": "ZoneA"},
                        "start": 0,
                        "end": len(text),
                        "epistemic": "USER_REPORTED",
                    }
                ],
            },
        ),
    )
    norn("project")
    now = "2099-01-01T00:00:00Z"
    moment = {
        "evaluation_time": now,
        "timezone": "UTC",
        "basis": "VALID_TIME",
        "valid_at": now,
        "knowledge_at": now,
    }
    recall = {"text": "Alex parking", "clock": moment, "predicates": ["parked_in"]}
    first = norn(
        "continuity",
        "--input",
        save("pack.json", {"action": "pack", "recall": recall, "goal": "find the car"}),
    )
    assert first["context"]["items"][0]["quoted_source"] == text
    resumed = norn(
        "continuity",
        "--input",
        save("resume.json", {"action": "resume", "packet": first["packet"], "clock": moment}),
    )
    assert resumed["items"][0]["state"] == "CURRENT"
    assert resumed["items"][0]["quoted_source"] == text
    refused = norn(
        "--workspace",
        "elsewhere",
        "continuity",
        "--input",
        str(tmp_path / "resume.json"),
        expected=2,
    )
    assert refused["error"] == "CONTEXT_SCOPE_MISMATCH"
    assert "ZoneA" not in json.dumps(refused)


def test_a_status_edited_in_the_packet_is_refused_not_shown_as_current(engine):
    packet = first_turn(engine)
    first = engine.write(
        request("fix", place="ZoneB"),
        correction=CorrectionRequest(
            atom_of(engine, packet), "SUPERSEDES", "parking", TUESDAY, None, "fix"
        ),
    )
    assert first
    assert continuity.resume(engine, packet, clock())["items"][0]["state"] == "CHANGED"
    edited = json.loads(json.dumps(packet))
    handle = edited["handles"][0]
    live = engine.read(handle["event_id"], clock()).serialize()["atoms"][0]
    handle["assertion_status"] = live["assertion_status"]
    handle["applicability"] = live["applicability"]
    with pytest.raises(NornError, match="INVALID_PACKET"):
        continuity.resume(engine, edited, clock())
