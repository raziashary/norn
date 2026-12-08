"""P10-T02: float16 and int8 codes keep identity through reload and update."""

import faiss
import numpy as np
import pytest
from test_quantization_control import vectors

from norn.contracts.errors import NornError
from norn.embedding import scalar


@pytest.mark.parametrize("kind, size, worst", [("fp16", 768, 1e-3), ("int8", 384, 2e-2)])
def test_codes_reload_and_new_vectors_keep_their_place(kind, size, worst):
    fit, stored, queries = vectors(300, 1), vectors(50, 2), vectors(4, 3)
    codec = scalar.train(kind, fit)
    codes = codec.codes(stored)
    assert codes.shape == (50, size)
    exact = queries @ stored.T
    assert np.abs(codec.scores(queries, codes) - exact).max() < worst
    index = codec.index(stored)
    loaded = faiss.deserialize_index(faiss.serialize_index(index))
    before = loaded.search(queries, 5)[1]
    assert (before == index.search(queries, 5)[1]).all()
    loaded.add(queries)
    assert loaded.search(queries, 1)[1][:, 0].tolist() == [50, 51, 52, 53]


def test_non_finite_input_and_unknown_kinds_are_refused():
    broken = vectors(10)
    broken[0, 0] = np.inf
    with pytest.raises(NornError, match="INVALID_VECTOR_GEOMETRY"):
        scalar.train("int8", broken)
    with pytest.raises(NornError, match="UNKNOWN_CODEC"):
        scalar.train("int4", vectors(10))
    with pytest.raises(NornError, match="INVALID_VECTOR_GEOMETRY"):
        scalar.train("fp16", vectors(10)).codes(broken)


def test_int8_clips_a_value_outside_the_fitted_range():
    codec = scalar.train("int8", vectors(300, 1))
    spike = np.zeros((1, 384), dtype=np.float32)
    spike[0, 0] = 1.0
    # The fitted vectors never came near 1 in any dimension, so the stored value is the bound.
    seen = codec.scores(spike, codec.codes(spike))[0, 0]
    assert seen < 0.5
