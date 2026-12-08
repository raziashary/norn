"""One bit per dimension, compared by Hamming distance (P10-T03).

A bit is 1 when the value is above the dimension's threshold: zero for ``binary_sign``, the mean
of the ``fit`` vectors for ``binary_centred``. Bits are packed most significant first, 48 bytes
per vector. This is a storage code, unrelated to the sparse top-k supports of P05 and to ternary
network weights.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from norn.contracts.errors import require
from norn.embedding.quantization import DIMENSION, Codes, Floats, matrix


@dataclass(frozen=True)
class BinaryCodec:
    name: str
    threshold: Floats

    def codebook(self) -> bytes:
        return self.threshold.tobytes()

    def codes(self, vectors: Floats) -> Codes:
        return np.packbits(matrix(vectors) > self.threshold, axis=1, bitorder="big")

    def index(self, vectors: Floats) -> Any:
        import faiss

        built = faiss.IndexBinaryFlat(DIMENSION)
        built.add(self.codes(vectors))
        return built

    def scores(self, queries: Floats, codes: Codes) -> Floats:
        """Minus the Hamming distance."""
        rows = [
            -np.bitwise_count(codes ^ query).sum(axis=1, dtype=np.int32)
            for query in self.codes(queries)
        ]
        return np.asarray(rows, dtype=np.float32)


def train(kind: str, fit: Floats) -> BinaryCodec:
    require(kind in {"binary_sign", "binary_centred"}, "UNKNOWN_CODEC")
    values = matrix(fit)
    threshold = (
        np.zeros(DIMENSION, dtype=np.float32)
        if kind == "binary_sign"
        else values.mean(axis=0).astype(np.float32)
    )
    return BinaryCodec(kind, threshold)


def balance(codec: BinaryCodec, vectors: Floats) -> dict[str, float]:
    """How evenly each bit splits the vectors; a bit that is nearly constant carries little."""
    share = np.unpackbits(codec.codes(vectors), axis=1, bitorder="big").mean(axis=0)
    return {
        "mean_ones": float(share.mean()),
        "dimensions_below_5_percent_or_above_95": float(((share < 0.05) | (share > 0.95)).sum()),
    }
