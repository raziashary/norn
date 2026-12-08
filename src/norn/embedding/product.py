"""Product and residual quantization (P10-T04).

``PQmx8`` cuts a vector into m equal parts and stores one byte naming the nearest of 256
centroids for each. ``RQmx8`` stores m bytes, each naming a centroid of what the earlier ones
left over. Centroids are fitted on ``fit`` vectors only; vectors that will be searched are
refused as training data.
"""

from norn.contracts.errors import require
from norn.embedding.quantization import FloatCodec, Floats, float_codec, matrix

FACTORY = {"pq16": "PQ16x8", "pq48": "PQ48x8", "pq96": "PQ96x8", "rq16": "RQ16x8"}


def train(kind: str, fit: Floats, indexed: Floats, seed: int) -> FloatCodec:
    require(kind in FACTORY, "UNKNOWN_CODEC")
    seen = {row.tobytes() for row in matrix(indexed)}
    require(not any(row.tobytes() in seen for row in matrix(fit)), "CODEBOOK_LEAK")
    return float_codec(kind, FACTORY[kind], fit, seed)
