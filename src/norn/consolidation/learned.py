"""C3: a slow, optional update of a small residual projection over frozen encoder vectors.

Off unless a policy enables it, synthetic data only, bounded in time and size. It writes no
canonical record. A denial of any training input creates a retraining obligation, and erasure
from the trained weights is not proven.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from norn.contracts.errors import require
from norn.contracts.identity import canonical, digest
from norn.embedding.numerics import Array

REVISION = "c3-v1"
WIDTH = 384
MAX_PAIRS = 4096
MAX_CHECKPOINT_BYTES = 1_048_576


@dataclass(frozen=True)
class TrainingPolicy:
    enabled: bool = False
    data_class: str = "SYNTHETIC"
    max_seconds: float = 3600.0
    steps: int = 200
    learning_rate: float = 0.5
    temperature: float = 0.05
    batch: int = 64
    seed: int = 8

    def __post_init__(self) -> None:
        require(
            0 < self.max_seconds <= 3600 and 0 < self.steps <= 5000 and 0 < self.batch <= 512,
            "TRAINING_BUDGET",
        )
        require(self.learning_rate > 0 and self.temperature > 0, "TRAINING_BUDGET")


def apply(weights: Array, vectors: Array) -> Array:
    """The residual projection followed by unit normalisation; zero weights change nothing."""
    moved = vectors + vectors @ weights.T
    return np.asarray(moved / np.linalg.norm(moved, axis=-1, keepdims=True), dtype=np.float64)


def _gradient(weights: Array, raw: Array, wanted: Array) -> Array:
    """Chain d(loss)/d(unit code) back through normalisation to the weights."""
    moved = raw + raw @ weights.T
    norms = np.linalg.norm(moved, axis=1, keepdims=True)
    unit = moved / norms
    tangent = (wanted - (wanted * unit).sum(axis=1, keepdims=True) * unit) / norms
    return np.asarray(tangent.T @ raw, dtype=np.float64)


def train(
    policy: TrainingPolicy,
    queries: Array,
    positives: Array,
    inputs: tuple[tuple[str, str], ...],
    *,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[Array, dict[str, Any]]:
    """In-batch contrastive training; ``inputs`` are (id, sha256) of every text used."""
    require(policy.enabled, "FEATURE_NOT_SUPPORTED")
    require(policy.data_class == "SYNTHETIC", "TRAINING_NOT_APPROVED")
    require(
        queries.shape == positives.shape
        and queries.ndim == 2
        and queries.shape[1] == WIDTH
        and 2 <= len(queries) <= MAX_PAIRS
        and bool(inputs),
        "TRAINING_INPUT",
    )
    rng = np.random.default_rng(policy.seed)
    weights = np.zeros((WIDTH, WIDTH), dtype=np.float64)
    started = clock()
    taken, losses = 0, []
    size = min(policy.batch, len(queries))
    while taken < policy.steps and clock() - started < policy.max_seconds:
        index = rng.choice(len(queries), size=size, replace=False)
        q, p = queries[index], positives[index]
        zq, zp = apply(weights, q), apply(weights, p)
        logits = zq @ zp.T / policy.temperature
        logits -= logits.max(axis=1, keepdims=True)
        probability = np.exp(logits) / np.exp(logits).sum(axis=1, keepdims=True)
        # Identical positives in one batch are the same answer, not negatives of each other.
        direction = p / np.linalg.norm(p, axis=1, keepdims=True)
        same = np.maximum(direction @ direction.T > 1 - 1e-6, np.eye(size)).astype(np.float64)
        target = same / same.sum(axis=1, keepdims=True)
        losses.append(float(-(target * np.log(probability + 1e-12)).sum(axis=1).mean()))
        residual = (probability - target) / (size * policy.temperature)
        weights -= (
            policy.learning_rate
            * (_gradient(weights, q, residual @ zp) + _gradient(weights, p, residual.T @ zq))
            / 2
        )
        require(bool(np.isfinite(weights).all()), "TRAINING_DIVERGED")
        taken += 1
    checkpoint = weights.astype(np.float32).tobytes()
    require(len(checkpoint) <= MAX_CHECKPOINT_BYTES, "TRAINING_BUDGET")
    receipt = {
        "revision": REVISION,
        "data_class": policy.data_class,
        "seed": policy.seed,
        "steps_run": taken,
        "steps_requested": policy.steps,
        "seconds": round(clock() - started, 3),
        "first_loss": losses[0] if losses else None,
        "last_loss": losses[-1] if losses else None,
        "pairs": len(queries),
        "parameters": WIDTH * WIDTH,
        "checkpoint_sha256": digest(checkpoint),
        "input_digest": digest(canonical(sorted(list(i) for i in inputs)).encode()),
        "inputs": len(inputs),
        "retraining_required_if_any_input_is_denied": True,
        "erasure_from_weights": "UNPROVEN",
    }
    return np.frombuffer(checkpoint, dtype=np.float32).reshape(WIDTH, WIDTH).astype(
        np.float64
    ), receipt
