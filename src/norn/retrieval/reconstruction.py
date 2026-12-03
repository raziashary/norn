"""CDZ-C: predicted facets propose candidates, canonical sources decide (P07-T03).

A decoder's output is a derived hypothesis (``norn.embedding.decoder``). Here it may only rank
stored events by how close their exact stored facets are to the predicted ones, and the resulting
proposal channel is fused with the base ranking by reciprocal rank (k = 60, the same rule as the
conventional fusion) under an admission budget. Nothing a proposal says is returned: every
proposed event must resolve to canonical source ids supplied by the caller, and a proposal
without one is dropped and counted as a fabricated citation attempt, never repaired. Both the
proposal score and the final score of a candidate are kept, and a predicted facet that points at
the wrong stored event is recorded as an error whether or not the final answer is still right.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from norn.contracts.errors import require
from norn.embedding.numerics import Array, array

FACET_COUNT = 3
DIMENSION = 384
RRF_K = 60
DEFAULT_ADMIT = 20
MAX_EVENTS = 100_000


@dataclass(frozen=True)
class StoredFacets:
    """The exact stored facet embeddings of one event (CDZ-A) and which of them apply."""

    vectors: Array  # (3, 384), unit norm where mask is 1
    mask: Array  # (3,), 1 where the facet applies

    def __post_init__(self) -> None:
        require(self.vectors.shape == (FACET_COUNT, DIMENSION), "STORED_FACET_SHAPE")
        require(self.mask.shape == (FACET_COUNT,), "STORED_FACET_SHAPE")
        require(bool(((self.mask == 0) | (self.mask == 1)).all()), "STORED_FACET_MASK")
        observed = np.linalg.norm(self.vectors, axis=1)[self.mask == 1]
        require(bool(np.allclose(observed, 1.0, atol=1e-3)), "STORED_FACET_NORM")


@dataclass(frozen=True)
class Proposal:
    event_id: str
    score: float  # mean cosine over the facets that apply and were predicted
    rank: int  # 1 is the closest stored event


@dataclass(frozen=True)
class Candidate:
    event_id: str
    base_rank: int | None
    proposal_rank: int | None
    proposal_score: float | None
    final_score: float

    @property
    def extra(self) -> bool:
        """True when only the proposal channel brought the event into the pool."""
        return self.base_rank is None


@dataclass(frozen=True)
class Resolved:
    candidate: Candidate
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class FacetError:
    facet: int
    predicted_event: str  # the stored event whose facet is nearest to the predicted one
    expected_event: str


@dataclass(frozen=True)
class Reconstruction:
    resolved: tuple[Resolved, ...]
    fabricated: tuple[str, ...]  # proposed events with no canonical source (dropped)
    proposals: tuple[Proposal, ...]


def _unit(prediction: Array) -> Array:
    """A predicted triple: each facet is a unit vector, or all zeros when it was not predicted."""
    value = array(prediction, (FACET_COUNT, DIMENSION))
    norms = np.linalg.norm(value, axis=1)
    require(bool(np.all((np.abs(norms - 1.0) <= 1e-3) | (norms <= 1e-9))), "PREDICTION_NORM")
    require(bool((norms > 0.5).any()), "PREDICTION_NORM")
    return value


def propose(
    prediction: Array, stored: Mapping[str, StoredFacets], *, limit: int = DEFAULT_ADMIT
) -> tuple[Proposal, ...]:
    """Rank stored events by mean facet cosine to one predicted triple of facets."""
    require(type(limit) is int and 1 <= limit <= MAX_EVENTS, "PROPOSAL_LIMIT")
    require(0 < len(stored) <= MAX_EVENTS, "PROPOSAL_POOL")
    predicted = _unit(prediction)
    scored = []
    for event_id, facets in stored.items():
        applicable = (facets.mask == 1) & (np.linalg.norm(predicted, axis=1) > 0.5)
        if not applicable.any():
            continue
        cosine = np.sum(predicted * facets.vectors, axis=1)
        scored.append((float(cosine[applicable].mean()), event_id))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return tuple(
        Proposal(event, score, rank) for rank, (score, event) in enumerate(scored[:limit], 1)
    )


def fuse(
    base: Sequence[str], proposals: Sequence[Proposal], *, limit: int = 10, pool: int = 60
) -> tuple[Candidate, ...]:
    """Reciprocal-rank fusion of the base ranking (its top ``pool``) and the admitted proposals."""
    require(type(limit) is int and type(pool) is int and 1 <= limit <= pool <= MAX_EVENTS)
    require(len(set(base)) == len(base), "BASE_RANKING_DUPLICATE")
    base_rank = {event: rank for rank, event in enumerate(base[:pool], 1)}
    proposed = {p.event_id: p for p in proposals}
    require(len(proposed) == len(proposals), "PROPOSAL_DUPLICATE")
    candidates = []
    for event in set(base_rank) | set(proposed):
        score = 0.0
        if event in base_rank:
            score += 1.0 / (RRF_K + base_rank[event])
        if event in proposed:
            score += 1.0 / (RRF_K + proposed[event].rank)
        candidates.append(
            Candidate(
                event,
                base_rank.get(event),
                proposed[event].rank if event in proposed else None,
                proposed[event].score if event in proposed else None,
                score,
            )
        )
    candidates.sort(key=lambda c: (-c.final_score, c.base_rank or pool + 1, c.event_id))
    return tuple(candidates[:limit])


def resolve(
    candidates: Sequence[Candidate], sources: Mapping[str, Sequence[str]]
) -> tuple[tuple[Resolved, ...], tuple[str, ...]]:
    """Attach canonical source ids; a candidate that has none is dropped as fabricated."""
    kept, fabricated = [], []
    for candidate in candidates:
        found = tuple(sources.get(candidate.event_id, ()))
        if found:
            kept.append(Resolved(candidate, found))
        else:
            fabricated.append(candidate.event_id)
    return tuple(kept), tuple(fabricated)


def reconstruct(
    base: Sequence[str],
    prediction: Array,
    stored: Mapping[str, StoredFacets],
    sources: Mapping[str, Sequence[str]],
    *,
    limit: int = 10,
    pool: int = 60,
    admit: int = DEFAULT_ADMIT,
) -> Reconstruction:
    proposals = propose(prediction, stored, limit=admit)
    resolved, fabricated = resolve(fuse(base, proposals, limit=limit, pool=pool), sources)
    return Reconstruction(resolved, fabricated, proposals)


def facet_errors(
    prediction: Array, stored: Mapping[str, StoredFacets], expected_event: str
) -> tuple[FacetError, ...]:
    """Facets whose nearest stored facet belongs to another event than ``expected_event``.

    This is an audit that needs the expected event, so it belongs to the evaluator side of a
    study; it records the reconstruction error even when the final answer is later correct."""
    require(expected_event in stored, "AUDIT_EXPECTED_EVENT")
    predicted = _unit(prediction)
    errors = []
    for facet in range(FACET_COUNT):
        best: tuple[float, str] | None = None
        for event_id in sorted(stored):
            facets = stored[event_id]
            if facets.mask[facet] != 1:
                continue
            score = float(predicted[facet] @ facets.vectors[facet])
            if best is None or score > best[0]:
                best = (score, event_id)
        if (
            stored[expected_event].mask[facet] == 1
            and best is not None
            and best[1] != expected_event
        ):
            errors.append(FacetError(facet, best[1], expected_event))
    return tuple(errors)
