"""float16 and per-dimension int8 codes (P10-T02).

float16 is a cast and fits nothing. int8 keeps one minimum and range per dimension, taken from
the ``fit`` vectors; a later value outside that range is clipped to it.
"""

from norn.contracts.errors import require
from norn.embedding.quantization import FloatCodec, Floats, float_codec

FACTORY = {"fp16": "SQfp16", "int8": "SQ8"}


def train(kind: str, fit: Floats) -> FloatCodec:
    require(kind in FACTORY, "UNKNOWN_CODEC")
    return float_codec(kind, FACTORY[kind], fit)
