"""P10-T06: compressed codes follow the verified projection and the current access rules."""

import hashlib

import numpy as np
import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.canonical.corrections import CorrectionRequest
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import NornError
from norn.embedding import binary, quantization, scalar
from norn.integration.engine import Engine
from norn.retrieval import exact
from norn.retrieval.contracts import RecallRequest


def hashed(text):
    seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")
    row = np.random.default_rng(seed).standard_normal(384).astype(np.float32)
    return [float(v) for v in row / np.linalg.norm(row)]


class Models:
    """Stands in for the encoder: one fixed unit vector per text."""

    def infer(self, role, texts, budget):
        assert role == "encoder"
        return [hashed(t) for t in texts]

    def close(self):
        pass


FIT = np.stack([np.asarray(hashed(f"fit {i}"), dtype=np.float32) for i in range(300)])
QUERY = np.asarray([hashed("passage: Alex parked in ZoneB.")], dtype=np.float32)


def store(path, places):
    engine = Engine(path, HOST, create=True)
    engine.access.bootstrap()
    engine.local_models = Models()
    events = {p: engine.write(request(f"day-{p}", place=p))["event_id"] for p in places}
    engine.project()
    return engine, events


def eligible(engine):
    return exact.eligible(engine, RecallRequest("parked", clock(valid=TUESDAY)))


def ranked(engine, held, codec):
    return [
        hit.record.text
        for hit in quantization.search(
            engine, held, eligible(engine), codec, QUERY, 5, QueryBudget(60_000)
        )
    ]


@pytest.mark.parametrize("kind", ["int8", "binary_sign"])
def test_codes_rank_the_stored_records_and_keep_their_identity(tmp_path, kind):
    codec = (scalar if kind == "int8" else binary).train(kind, FIT)
    engine, _events = store(tmp_path / "store", ["ZoneA", "ZoneB", "ZoneC"])
    with engine:
        held = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        assert ranked(engine, held, codec)[0] == "Alex parked in ZoneB."
        assert set(held.keys) == {r.key for r in eligible(engine).records}
        assert dict(held.manifest)["codec"] == kind


@pytest.mark.parametrize("kind", ["int8", "binary_sign"])
def test_old_codes_other_codebooks_and_other_encoders_are_refused(tmp_path, monkeypatch, kind):
    family = scalar if kind == "int8" else binary
    codec = family.train(kind, FIT)
    engine, _events = store(tmp_path / "store", ["ZoneA", "ZoneB"])
    with engine:
        held = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        if kind == "int8":
            other = family.train(kind, FIT[:200])
        else:
            other = binary.train("binary_centred", FIT)
        with pytest.raises(NornError, match="COMPRESSED_PROJECTION_STALE"):
            ranked(engine, held, other)
        with monkeypatch.context() as patched:
            patched.setattr(quantization, "fingerprint", lambda _kind: "another-encoder")
            with pytest.raises(NornError, match="COMPRESSED_PROJECTION_STALE"):
                ranked(engine, held, codec)
        engine.write(request("day-ZoneD", place="ZoneD"))
        with pytest.raises(NornError, match="PROJECTION_NOT_READY"):
            ranked(engine, held, codec)
        engine.project()
        with pytest.raises(NornError, match="COMPRESSED_PROJECTION_STALE"):
            ranked(engine, held, codec)


@pytest.mark.parametrize("change", ["deny", "write"])
def test_a_record_list_taken_before_a_change_is_refused(tmp_path, change):
    codec = scalar.train("int8", FIT)
    engine, events = store(tmp_path / "store", ["ZoneA", "ZoneB"])
    with engine:
        before = eligible(engine)
        held = quantization.derive(engine, before, codec, QueryBudget(60_000))
        if change == "deny":
            engine.deny(events["ZoneB"], "deny-1", "wrong")
        else:
            engine.write(request("day-ZoneD", place="ZoneD"))
        # The old list still names the record and still matches the old publication.
        with pytest.raises(NornError, match="COMPRESSED_PROJECTION_STALE"):
            quantization.search(engine, held, before, codec, QUERY, 5, QueryBudget(60_000))
        with pytest.raises(NornError, match="COMPRESSED_PROJECTION_STALE"):
            quantization.derive(engine, before, codec, QueryBudget(60_000))


def test_a_denial_refuses_held_codes_at_once_and_a_rebuild_never_holds_the_record(tmp_path):
    codec = scalar.train("int8", FIT)
    engine, events = store(tmp_path / "store", ["ZoneA", "ZoneB", "ZoneC"])
    with engine:
        held = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        engine.deny(events["ZoneB"], "deny-1", "wrong")
        # At once, with nothing rebuilt: the held codes serve nothing at all.
        with pytest.raises(NornError, match="PROJECTION_NOT_READY"):
            ranked(engine, held, codec)
        engine.project()
        rebuilt = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        after = ranked(engine, rebuilt, codec)
        assert len(rebuilt.keys) == 2
    never, _ = store(tmp_path / "never", ["ZoneA", "ZoneC"])
    with never:
        clean = quantization.derive(never, eligible(never), codec, QueryBudget(60_000))
        assert ranked(never, clean, codec) == after
    assert not any("ZoneB" in text for text in after)


def test_a_correction_refuses_held_codes_and_the_rebuild_keeps_both_sources(tmp_path):
    codec = scalar.train("int8", FIT)
    engine, _events = store(tmp_path / "store", ["ZoneA"])
    with engine:
        first = eligible(engine).records[0]
        held = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        engine.write(
            request("day-ZoneB", place="ZoneB"),
            correction=CorrectionRequest(
                first.atom_id, "SUPERSEDES", "parking", TUESDAY, None, "source-correction"
            ),
        )
        with pytest.raises(NornError, match="PROJECTION_NOT_READY"):
            ranked(engine, held, codec)
        engine.project()
        rebuilt = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        # Codes rank text and decide no truth: the corrected report stays a source.
        assert first.key in rebuilt.keys and len(rebuilt.keys) == 2


def test_a_query_or_vectors_of_another_dimension_are_refused(tmp_path):
    codec = scalar.train("int8", FIT)
    engine, _events = store(tmp_path / "store", ["ZoneA", "ZoneB"])
    with engine:
        held = quantization.derive(engine, eligible(engine), codec, QueryBudget(60_000))
        short = np.full((1, 128), 1 / np.sqrt(128), dtype=np.float32)
        with pytest.raises(NornError, match="INVALID_VECTOR_GEOMETRY"):
            quantization.search(
                engine, held, eligible(engine), codec, short, 5, QueryBudget(60_000)
            )
        with pytest.raises(NornError, match="INVALID_VECTOR_GEOMETRY"):
            codec.codes(short)
