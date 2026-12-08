"""P10-T05: exact and approximate search crossed with float and compressed codes."""

from test_quantization_control import vectors

from benchmark.runs import compression_ann


def test_every_cell_returns_the_same_k_from_the_same_records():
    out, wide = compression_ann.cells(vectors(600, 1), vectors(300, 2), vectors(12, 3))
    kinds = compression_ann.REPRESENTATIONS
    assert set(out) == {f"exhaustive/{k}" for k in kinds} | {
        f"hnsw/{k}/ef{ef}" for k in kinds for ef in compression_ann.EF_SEARCH
    }
    assert out["exhaustive/float32"]["recall_at_10"] == 1.0
    assert all(c["returned"] == 120 for name, c in out.items() if name.startswith("hnsw"))
    # A compressed code cannot be credited with the float vectors it does not hold.
    assert out["exhaustive/int8"]["index_bytes"] < out["exhaustive/float32"]["index_bytes"]
    assert out["exhaustive/pq48"]["recall_at_10"] < 1.0
    # With the whole store inside the search width, HNSW over float32 finds what a scan finds.
    assert set(wide) == set(kinds) and wide["float32"] == 1.0
