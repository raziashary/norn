"""Serving the last publication while writes arrive, and the binary vector artifacts (ADR-0041)."""

import json
import struct

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.contracts.errors import NornError
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.projection import local
from norn.retrieval.contracts import RecallRequest


def asked(**extra):
    return RecallRequest("parked", clock(valid=TUESDAY), **extra)


def stored_texts(result):
    return {r["text"] for r in result["evidence"]}


def test_a_record_written_after_publication_is_found_by_words_and_counted(engine):
    engine.write(request("first", place="ZoneA"))
    engine.project()
    assert engine.recall(asked()).serialize()["projection_state"] == "READY"
    engine.write(request("second", place="ZoneB"))
    result = engine.recall(asked()).serialize()
    assert (result["projection_state"], result["unindexed_records"]) == ("STALE", 1)
    assert result["coverage"] == "DEGRADED"
    assert stored_texts(result) == {"Alex parked in ZoneA.", "Alex parked in ZoneB."}


def test_a_denied_record_leaves_a_stale_publication_at_once(engine):
    secret = engine.write(request("secret", place="CANARY"))
    engine.write(request("other", place="ZoneB"))
    engine.project()
    engine.deny(secret["event_id"], "deny", "synthetic")
    result = engine.recall(asked()).serialize()
    assert result["projection_state"] == "STALE" and "CANARY" not in json.dumps(result)
    assert stored_texts(result) == {"Alex parked in ZoneB."}


def test_a_record_a_reader_may_not_see_changes_no_count(engine):
    engine.write(request("open", place="ZoneA"))
    engine.project()
    engine.access.grant("reader", "READ")
    hidden = engine.write(request("hidden", place="CANARY"))
    source = engine.registry.source_for_atom(hidden["atom_ids"][0])["source_id"]
    engine.access.set_scope(source, "secret")
    engine.access.grant("reader", "READ", revoke=True, scope="secret")
    with Engine(engine.root, HostIdentity(HOST.namespace, "reader")) as reader:
        result = reader.recall(asked()).serialize()
    assert result["unindexed_records"] == 0 and result["trace"]["stage_counts"]["eligible"] == 1
    assert "CANARY" not in json.dumps(result)


def test_with_nothing_published_the_answer_is_still_not_ready(engine):
    engine.write(request())
    assert engine.recall(asked()).serialize()["reason"] == "PROJECTION_NOT_READY"


def test_a_build_publishes_after_later_writes_and_not_after_a_later_denial(engine, monkeypatch):
    first = engine.write(request("first", place="ZoneA"))
    real = local.replay

    def meanwhile(action):
        def replayed(engine_, seq, budget):
            journal = real(engine_, seq, budget)
            action()
            return journal

        return replayed

    with Engine(engine.root, HOST) as other:
        monkeypatch.setattr(
            local, "replay", meanwhile(lambda: other.write(request("late", place="ZoneL")))
        )
        assert engine.project()["state"] == "READY"
        monkeypatch.setattr(
            local,
            "replay",
            meanwhile(lambda: other.deny(first["event_id"], "deny", "synthetic")),
        )
        with pytest.raises(NornError, match="PROJECTION_SUPERSEDED"):
            engine.project()


def test_a_vector_artifact_round_trips_as_float32_and_refuses_a_cut_body():
    values = tuple(struct.unpack("<4f", struct.pack("<4f", 0.5, -0.25, 0.125, 1.0)))
    raw = local.encode_vector("key", "digest", values)
    decoded = local.decode_artifact(raw)
    assert (decoded["record_key"], decoded["span_digest"]) == ("key", "digest")
    assert tuple(decoded["vector"]) == values and len(raw) < len(json.dumps(decoded))
    with pytest.raises(NornError, match="PROJECTION_READBACK"):
        local.decode_artifact(raw[:-1])
    assert local.decode_artifact(b'{"record_key":"old"}') == {"record_key": "old"}


def test_a_backup_is_one_complete_database_file(engine, tmp_path):
    engine.write(request(place="ZoneA"))
    engine.project()
    engine.backup(tmp_path / "copy")
    assert not list((tmp_path / "copy").glob("canonical.sqlite3-*"))
    with Engine(tmp_path / "copy", HOST) as copied:
        assert copied.recall(asked()).serialize()["evidence"]


def test_a_dense_only_arm_is_incomplete_while_a_record_has_no_vector(tmp_path):
    from test_compressed_updates import store

    engine, _events = store(tmp_path / "dense", ["ZoneA"])
    engine.local_models.peak_worker_bytes = None
    try:
        assert engine.recall(asked(arm="R1")).serialize()["coverage"] == "CONSISTENT_READY"
        engine.write(request("late", place="ZoneL"))
        dense_only = engine.recall(asked(arm="R1")).serialize()
        assert dense_only["status"] == "VERIFICATION_UNAVAILABLE"
        assert stored_texts(dense_only) == {"Alex parked in ZoneA."}
        fused = engine.recall(asked(arm="R2")).serialize()
        assert fused["status"] != "VERIFICATION_UNAVAILABLE"
        assert "Alex parked in ZoneL." in stored_texts(fused)
    finally:
        engine.close()


def test_a_journal_page_wholly_past_the_snapshot_is_a_gap_not_a_loop(engine, monkeypatch):
    from norn.canonical import outbox
    from norn.contracts.budgets import QueryBudget

    engine.write(request("first"))
    monkeypatch.setattr(outbox, "read_page", lambda *args: [{"commit_seq": 99}])
    with pytest.raises(NornError, match="JOURNAL_GAP"):
        local.replay(engine, 1, QueryBudget(5_000))
