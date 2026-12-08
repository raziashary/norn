"""P10-T04: codebooks come from the fit vectors only and reload to the same codes."""

import faiss
import pytest
from test_quantization_control import vectors

from norn.contracts.errors import NornError
from norn.embedding import product
from norn.embedding.quantization import FloatCodec


@pytest.mark.parametrize("kind, size", [("pq16", 16), ("rq16", 16)])
def test_a_reloaded_codebook_gives_the_same_codes_and_a_seed_changes_them(kind, size):
    fit, stored = vectors(600, 1), vectors(40, 2)
    codec = product.train(kind, fit, stored, 1)
    codes = codec.codes(stored)
    assert codes.shape == (40, size)
    reloaded = FloatCodec(kind, bytes(codec.codebook()))
    assert (reloaded.codes(stored) == codes).all()
    assert (product.train(kind, fit, stored, 2).codes(stored) != codes).any()
    index = faiss.deserialize_index(faiss.serialize_index(codec.index(stored)))
    assert index.ntotal == 40


def test_vectors_that_will_be_searched_cannot_train_the_codebook():
    stored = vectors(40, 2)
    with pytest.raises(NornError, match="CODEBOOK_LEAK"):
        product.train("pq16", stored[:30], stored, 1)
    with pytest.raises(NornError, match="UNKNOWN_CODEC"):
        product.train("opq", vectors(600), stored, 1)
