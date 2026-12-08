"""P10-T03: one bit per dimension, with a declared threshold, bit order and distance."""

import numpy as np
import pytest
from test_quantization_control import vectors

from norn.contracts.errors import NornError
from norn.embedding import binary


def unit(*positive):
    row = np.full(384, -1.0, dtype=np.float32)
    row[list(positive)] = 1.0
    return row / np.linalg.norm(row)


def test_bit_order_and_hamming_distance_by_hand():
    codec = binary.train("binary_sign", vectors(10))
    rows = np.stack([unit(0), unit(7), unit(0, 1, 2)])
    codes = codec.codes(rows)
    assert codes.shape == (3, 48)
    assert codes[:, 0].tolist() == [0x80, 0x01, 0xE0]
    assert codec.scores(rows[:1], codes).tolist() == [[0.0, -2.0, -2.0]]
    index = codec.index(rows)
    assert index.search(codes[:1], 1)[1].tolist() == [[0]]


def test_the_centred_threshold_comes_from_the_fit_vectors():
    shifted = vectors(200) + 0.2
    shifted /= np.linalg.norm(shifted, axis=1, keepdims=True)
    sign = binary.train("binary_sign", shifted)
    centred = binary.train("binary_centred", shifted)
    assert sign.codebook() != centred.codebook()
    assert binary.balance(sign, shifted)["mean_ones"] > 0.9
    assert 0.4 < binary.balance(centred, shifted)["mean_ones"] < 0.6
    assert binary.balance(sign, shifted)["dimensions_below_5_percent_or_above_95"] > 100
    with pytest.raises(NornError, match="UNKNOWN_CODEC"):
        binary.train("ternary", shifted)
