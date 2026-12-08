"""P10-T01: the frozen float32 control and the recall metric's own controls."""

import numpy as np
import pytest

from benchmark.fixtures import compression_corpus
from benchmark.runs import compression
from norn.contracts.errors import NornError
from norn.embedding import quantization


def vectors(count, seed=0):
    rows = np.random.default_rng(seed).standard_normal((count, 384)).astype(np.float32)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


KEYS = [f"r{i:02d}" for i in range(40)]


def test_the_control_reads_back_the_same_after_reload(tmp_path):
    stored, queries = vectors(40), vectors(5, 1)
    frozen = quantization.control(KEYS, stored, queries, 3)
    np.savez(tmp_path / "v.npz", stored=stored, queries=queries)
    again = np.load(tmp_path / "v.npz")
    quantization.same_control(frozen, KEYS, again["stored"], again["queries"], 3)
    assert (
        quantization.neighbours(KEYS, again["stored"], again["queries"], 3)
        == (frozen["neighbours"])
    )


@pytest.mark.parametrize(
    "changed",
    ["vector", "key", "k", "model"],
)
def test_a_changed_input_refuses_the_comparison(changed, monkeypatch):
    stored, queries = vectors(40), vectors(5, 1)
    frozen = quantization.control(KEYS, stored, queries, 3)
    keys, k = KEYS, 3
    if changed == "vector":
        stored = vectors(40, 7)
    if changed == "key":
        keys = [*KEYS[:-1], "other"]
    if changed == "k":
        k = 4
    if changed == "model":
        monkeypatch.setattr(quantization, "fingerprint", lambda _kind: "another-encoder")
    with pytest.raises(NornError, match="CONTROL_MISMATCH"):
        quantization.same_control(frozen, keys, stored, queries, k)


def test_recall_by_hand_including_ties():
    truth = np.array([[0.9, 0.8, 0.7, 0.1]], dtype=np.float32)
    # The arm puts one true neighbour first and ties three records for the second place:
    # one of the three is the other true neighbour, so the expected recall is (1 + 1/3) / 2.
    arm = np.array([[5.0, 1.0, 1.0, 1.0]], dtype=np.float32)
    values, ties = compression.recall_rows(truth, arm, 2)
    assert values[0] == pytest.approx((1 + 1 / 3) / 2) and ties == 1
    assert compression.hit_rows(arm, [3], 2)[0] == pytest.approx(1 / 3)
    assert compression.hit_rows(arm, [0], 2)[0] == 1.0
    assert compression.recall_rows(truth, truth, 2)[0][0] == 1.0
    nothing = np.full((1, 4), -np.inf, dtype=np.float32)
    assert compression.recall_rows(truth, nothing, 2)[0][0] == 0.0
    assert compression.hit_rows(nothing, [0], 2)[0] == 0.0


def test_the_verdict_rule_by_hand():
    arm = lambda recall, size, p50: {  # noqa: E731
        "recall_at_10": recall,
        "index_bytes": size,
        "search": {"p50_ms": p50},
    }
    arms = {
        "float32": arm(1.0, 1000, 1.0),
        "half": arm(0.999, 505, 1.0),
        "quarter": arm(0.999, 250, 1.1),
        "lossy": arm(0.9, 50, 0.1),
    }
    assert compression.verdicts(arms) == {
        "storage_eligible": ["half", "quarter"],
        "undominated": ["quarter"],
    }


def test_vectors_that_are_not_unit_geometry_are_refused():
    for bad in (vectors(3) * 2, np.zeros((3, 383), dtype=np.float32), vectors(3) * np.nan):
        with pytest.raises(NornError, match="INVALID_VECTOR_GEOMETRY"):
            quantization.matrix(bad)


def test_the_queries_use_every_sentence_frame():
    index = compression_corpus.statements("index", compression.SIZES["index"])
    asked = compression.query_sample(index, compression.SIZES["queries"])
    frames = [row.template for row in asked]
    assert len({row.key for row in asked}) == compression.SIZES["queries"]
    assert sorted(set(frames)) == [0, 1, 2, 3]
    assert {frames.count(f) for f in range(4)} == {compression.SIZES["queries"] // 4}


def test_encoding_needs_the_enable_flag(tmp_path):
    with pytest.raises(NornError, match="LOCAL_MODELS_NOT_ENABLED"):
        compression.encode(tmp_path, tmp_path / "c.npz", compression.SIZES, enabled=False)
