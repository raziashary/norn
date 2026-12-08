"""A frozen float32 control, and compressed codes derived from the verified dense projection.

Nothing here is published or served: recall ranks the float32 projection (ADR-0037). A codec
turns unit vectors into fixed-size byte rows and scores a query against them. ``derive`` builds
codes from the current dense projection and ``search`` refuses them as soon as that projection,
the codebook or the encoder is no longer the one they came from. Both also refuse a record list
taken before the latest write, denial or access change.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import require
from norn.contracts.identity import canonical, digest
from norn.embedding.assets import fingerprint
from norn.integration.engine import Engine
from norn.projection.local import load
from norn.retrieval.contracts import EligibleCorpus, Hit

DIMENSION = 384
Floats = NDArray[np.float32]
Codes = NDArray[np.uint8]


class Codec(Protocol):
    @property
    def name(self) -> str: ...

    def codebook(self) -> bytes:
        """Everything that was fitted; two codecs with different codebooks do not mix."""
        ...

    def index(self, vectors: Floats) -> Any:
        """A native exhaustive index over the codes of ``vectors``."""
        ...

    def codes(self, vectors: Floats) -> Codes: ...

    def scores(self, queries: Floats, codes: Codes) -> Floats:
        """One row per query, one column per code, higher is nearer."""
        ...


def matrix(rows: object) -> Floats:
    """Unit float32 vectors of the encoder's dimension, or a refusal."""
    values = np.asarray(rows, dtype=np.float32)
    require(
        values.ndim == 2 and values.shape[0] >= 1 and values.shape[1] == DIMENSION,
        "INVALID_VECTOR_GEOMETRY",
    )
    require(bool(np.isfinite(values).all()), "INVALID_VECTOR_GEOMETRY")
    require(
        bool((np.abs(np.linalg.norm(values, axis=1) - 1) < 1e-3).all()), "INVALID_VECTOR_GEOMETRY"
    )
    return values


@dataclass(frozen=True)
class FloatCodec:
    """A trained, empty faiss index whose codes decode back to float32."""

    name: str
    trained: bytes

    def codebook(self) -> bytes:
        return self.trained

    def _empty(self) -> Any:
        import faiss

        return faiss.deserialize_index(np.frombuffer(self.trained, dtype=np.uint8))

    def index(self, vectors: Floats) -> Any:
        built = self._empty()
        built.add(matrix(vectors))
        return built

    def codes(self, vectors: Floats) -> Codes:
        return np.asarray(self._empty().sa_encode(matrix(vectors)), dtype=np.uint8)

    def scores(self, queries: Floats, codes: Codes) -> Floats:
        decoded = self._empty().sa_decode(np.ascontiguousarray(codes))
        return np.asarray(matrix(queries) @ decoded.T, dtype=np.float32)


def float_codec(name: str, factory: str, fit: Floats, seed: int | None = None) -> FloatCodec:
    """Train ``factory`` (a faiss index description) on ``fit`` only."""
    import faiss

    built: Any = faiss.index_factory(DIMENSION, factory, faiss.METRIC_INNER_PRODUCT)
    if seed is not None:
        # The clustering parameters of both the product and the residual quantizer.
        (built.pq if hasattr(built, "pq") else built.rq).cp.seed = seed
    built.train(matrix(fit))
    return FloatCodec(name, faiss.serialize_index(built).tobytes())


def identity(
    keys: Sequence[str], vectors: Floats, queries: Floats, k: int, model: str | None = None
) -> dict[str, Any]:
    require(len(keys) == len(vectors) == len(set(keys)), "CONTROL_KEYS")
    require(type(k) is int and 1 <= k <= len(keys), "CONTROL_BUDGET")
    return {
        "encoder": model or fingerprint("encoder"),
        "dimension": DIMENSION,
        "normalization": "UNIT_L2",
        "keys": digest(canonical(list(keys)).encode()),
        "vectors": digest(matrix(vectors).tobytes()),
        "queries": digest(matrix(queries).tobytes()),
        "k": k,
    }


def neighbours(keys: Sequence[str], vectors: Floats, queries: Floats, k: int) -> list[list[str]]:
    """Exhaustive float32 neighbours, equal scores ordered by key."""
    order = np.argsort(np.asarray(keys))
    scores = matrix(queries) @ matrix(vectors)[order].T
    best = np.argsort(-scores, axis=1, kind="stable")[:, :k]
    return [[keys[order[i]] for i in row] for row in best]


def control(keys: Sequence[str], vectors: Floats, queries: Floats, k: int) -> dict[str, Any]:
    return {
        "identity": identity(keys, vectors, queries, k),
        "neighbours": neighbours(keys, vectors, queries, k),
    }


def same_control(
    frozen: dict[str, Any], keys: Sequence[str], vectors: Floats, queries: Floats, k: int
) -> None:
    require(identity(keys, vectors, queries, k) == frozen["identity"], "CONTROL_MISMATCH")


@dataclass(frozen=True)
class Compressed:
    manifest: tuple[tuple[str, str], ...]
    keys: tuple[str, ...]
    codes: Codes


def _manifest(codec: Codec, keys: tuple[str, ...], snapshot: str) -> tuple[tuple[str, str], ...]:
    return (
        ("codec", codec.name),
        ("codebook", digest(codec.codebook())),
        ("encoder", fingerprint("encoder")),
        ("dimension", str(DIMENSION)),
        ("snapshot", snapshot),
        ("keys", digest(canonical(list(keys)).encode())),
    )


def _current(engine: Engine, corpus: EligibleCorpus) -> None:
    """A caller can hold a record list; it counts only while the store has not moved."""
    epoch = engine.access.check("READ")
    latest = engine.db.connection.execute(
        "SELECT commit_seq FROM namespaces WHERE ns=?", (engine.access.ns,)
    ).fetchone()[0]
    require(
        (corpus.security_epoch, corpus.snapshot) == (epoch, int(latest)),
        "COMPRESSED_PROJECTION_STALE",
    )


def derive(engine: Engine, corpus: EligibleCorpus, codec: Codec, budget: QueryBudget) -> Compressed:
    """Codes for the eligible records, read from the verified dense projection."""
    _current(engine, corpus)
    require(bool(corpus.records), "NO_ELIGIBLE_RECORD")
    snapshot, projection = load(engine, corpus, ("dense",), budget)
    keys = tuple(sorted(r.key for r in corpus.records))
    vectors = matrix([projection["dense"][key]["vector"] for key in keys])
    return Compressed(_manifest(codec, keys, snapshot), keys, codec.codes(vectors))


def search(
    engine: Engine,
    held: Compressed,
    corpus: EligibleCorpus,
    codec: Codec,
    query: Floats,
    limit: int,
    budget: QueryBudget,
) -> tuple[Hit, ...]:
    """Rank the eligible records' codes. Only codes of currently eligible records are scored."""
    require(1 <= limit <= 1000, "CONTROL_BUDGET")
    _current(engine, corpus)
    if not corpus.records:
        return ()
    # The projection owner refuses a state that has moved on since the last publication.
    snapshot, _projection = load(engine, corpus, ("dense",), budget)
    require(
        held.manifest == _manifest(codec, held.keys, snapshot)
        and len(held.codes) == len(held.keys),
        "COMPRESSED_PROJECTION_STALE",
    )
    position = {key: i for i, key in enumerate(held.keys)}
    require(all(r.key in position for r in corpus.records), "COMPRESSED_PROJECTION_STALE")
    rows = held.codes[[position[r.key] for r in corpus.records]]
    scores = codec.scores(matrix(query), rows)[0]
    hits = [
        Hit(record, float(score), "compressed")
        for record, score in zip(corpus.records, scores, strict=True)
    ]
    ranked = tuple(sorted(hits, key=lambda h: (-h.score, h.record.key))[:limit])
    # A change that arrived while scoring must not slip into the answer.
    _current(engine, corpus)
    return ranked
