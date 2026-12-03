"""Decoder fidelity metrics (P07-T04): continuous error, identity distortion, hubs and controls.

Low MSE or high cosine cannot stand for a correct memory: the decoded facet is also asked which
stored event it points at, and whether that event has the same entity, time, quantity and source
as the true one. Every rate states its denominator and nothing here reads the model, so the
numbers are reproducible from vectors alone.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from norn.contracts.errors import require
from norn.embedding.numerics import Array, effective_rank

ATTRIBUTES = ("entity", "time", "quantity", "source")


@dataclass(frozen=True)
class Identity:
    """What a stored event is about, from the public record, not from the vectors."""

    entity: str
    time: str
    quantity: str
    source: str  # the episode id


def facet_error(prediction: Array, target: Array, mask: Array) -> dict[str, list[float | None]]:
    """Per-facet mean cosine and MSE over the examples where that facet applies."""
    require(prediction.shape == target.shape and mask.shape == target.shape[:2], "FIDELITY_SHAPE")
    cosine: list[float | None] = []
    mse: list[float | None] = []
    for facet in range(target.shape[1]):
        used = mask[:, facet] == 1
        if not used.any():
            cosine.append(None)
            mse.append(None)
            continue
        p, t = prediction[used, facet], target[used, facet]
        cosine.append(float(np.mean(np.sum(p * t, axis=1))))
        mse.append(float(np.mean(np.sum((p - t) ** 2, axis=1))))
    return {"cosine": cosine, "mse": mse, "applicable": [int(mask[:, f].sum()) for f in range(3)]}


def centred_cosine(
    prediction: Array, target: Array, mask: Array, centre: Array
) -> list[float | None]:
    """Cosine after removing a shared mean facet, so a predictor of the mean cannot score well."""
    out: list[float | None] = []
    for facet in range(target.shape[1]):
        used = mask[:, facet] == 1
        if not used.any():
            out.append(None)
            continue
        p = prediction[used, facet] - centre[facet]
        t = target[used, facet] - centre[facet]
        norm = np.linalg.norm(p, axis=1) * np.linalg.norm(t, axis=1)
        keep = norm > 1e-12
        out.append(
            float(np.mean(np.sum(p[keep] * t[keep], axis=1) / norm[keep])) if keep.any() else None
        )
    return out


def nearest_events(
    prediction: Array, stored: Array, stored_mask: Array, *, facets: Sequence[int] = (0, 1)
) -> Array:
    """Index of the stored event nearest to each decoded triple (mean cosine over ``facets``)."""
    require(prediction.ndim == 3 and stored.ndim == 3 and stored.shape[0] == len(stored_mask))
    used = np.array(facets)
    score = np.zeros((len(prediction), len(stored)))
    for facet in used:
        cosine = prediction[:, facet] @ stored[:, facet].T
        score += np.where(stored_mask[:, facet][None, :] == 1, cosine, -2.0)
    return np.asarray(np.argmax(score, axis=1))


def identity_distortion(
    nearest: Sequence[int], expected: Sequence[int], identities: Sequence[Identity]
) -> dict[str, float | int]:
    """Share of decoded facets whose nearest stored event differs from the truth, per attribute.

    ``nearest`` and ``expected`` are indices into ``identities``; the denominator is the number of
    decoded examples."""
    require(len(nearest) == len(expected) and len(nearest) > 0, "DISTORTION_SHAPE")
    out: dict[str, float | int] = {"examples": len(nearest)}
    wrong = {name: 0 for name in ATTRIBUTES}
    for n, e in zip(nearest, expected, strict=True):
        got, true = identities[n], identities[e]
        for name in ATTRIBUTES:
            wrong[name] += getattr(got, name) != getattr(true, name)
    for name in ATTRIBUTES:
        out[name] = wrong[name] / len(nearest)
    out["any"] = sum(
        any(getattr(identities[n], a) != getattr(identities[e], a) for a in ATTRIBUTES)
        for n, e in zip(nearest, expected, strict=True)
    ) / len(nearest)
    return out


def hub_summary(nearest: Sequence[int]) -> dict[str, float | int]:
    """How concentrated the decoded facets are on one stored event (R37)."""
    require(len(nearest) > 0, "HUB_EMPTY")
    counts = np.bincount(np.asarray(nearest))
    return {
        "examples": len(nearest),
        "distinct_events": int((counts > 0).sum()),
        "top_event_share": float(counts.max() / len(nearest)),
    }


def decoded_rank(prediction: Array) -> float:
    """Effective rank of the decoded facets (all facets stacked); 1 means one direction."""
    flat = prediction.reshape(-1, prediction.shape[-1])
    require(len(flat) >= 2, "RANK_EXAMPLES")
    return effective_rank(flat - flat.mean(axis=0, keepdims=True))


def mean_facets(target: Array, mask: Array) -> Array:
    """The training-mean facet triple (unit-normalised) used as the do-nothing predictor."""
    out = np.zeros(target.shape[1:])
    for facet in range(target.shape[1]):
        used = mask[:, facet] == 1
        if used.any():
            m = target[used, facet].mean(axis=0)
            out[facet] = m / max(float(np.linalg.norm(m)), 1e-12)
    return out


def sizes(code_bytes: int, facet_bytes: int, stored_per_event: Mapping[str, int]) -> dict[str, int]:
    """Bytes: the T0 code a decoder starts from against the stored facets it replaces."""
    return {"code": code_bytes, "stored_facets": facet_bytes, **dict(stored_per_event)}
