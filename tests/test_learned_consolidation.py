"""P08-T05: C3 is off by default, synthetic only, bounded, replayable and honest about erasure."""

import numpy as np
import pytest

from norn.consolidation.learned import WIDTH, TrainingPolicy, apply, train
from norn.contracts.errors import NornError

INPUTS = (("a", "0" * 64),)


def pairs(count=40, seed=1):
    rng = np.random.default_rng(seed)
    base = rng.normal(size=(count, WIDTH))
    base /= np.linalg.norm(base, axis=1, keepdims=True)
    # Queries are the memories under one fixed distortion that a projection can undo.
    shift = rng.normal(size=WIDTH)
    queries = base + 0.8 * shift / np.linalg.norm(shift)
    return queries / np.linalg.norm(queries, axis=1, keepdims=True), base


def mean_match(weights, queries, positives):
    return float((apply(weights, queries) * apply(weights, positives)).sum(axis=1).mean())


def test_disabled_or_unapproved_training_is_refused():
    queries, positives = pairs()
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        train(TrainingPolicy(), queries, positives, INPUTS)
    with pytest.raises(NornError, match="TRAINING_NOT_APPROVED"):
        train(TrainingPolicy(enabled=True, data_class="PERSONAL"), queries, positives, INPUTS)


def test_an_approved_synthetic_update_learns_replays_and_records_its_obligation():
    queries, positives = pairs()
    policy = TrainingPolicy(enabled=True, steps=40)
    weights, receipt = train(policy, queries, positives, INPUTS)
    again, replay = train(policy, queries, positives, INPUTS)
    assert receipt["checkpoint_sha256"] == replay["checkpoint_sha256"]
    assert np.array_equal(weights, again)
    assert receipt["last_loss"] < receipt["first_loss"]
    zero = np.zeros((WIDTH, WIDTH))
    assert mean_match(weights, queries, positives) > mean_match(zero, queries, positives)
    assert receipt["erasure_from_weights"] == "UNPROVEN"
    assert receipt["retraining_required_if_any_input_is_denied"] is True


def test_the_wall_bound_stops_training_and_is_visible_in_the_receipt():
    queries, positives = pairs()
    ticks = iter(range(0, 1000, 10))
    _, receipt = train(
        TrainingPolicy(enabled=True, steps=50, max_seconds=25),
        queries,
        positives,
        INPUTS,
        clock=lambda: next(ticks),
    )
    assert 0 < receipt["steps_run"] < receipt["steps_requested"]


def test_float32_vectors_that_are_only_nearly_unit_length_still_train():
    queries, positives = pairs()
    queries, positives = (
        queries.astype(np.float32) * 0.99999,
        positives.astype(np.float32) * 0.99999,
    )
    _, receipt = train(TrainingPolicy(enabled=True, steps=3), queries, positives, INPUTS)
    assert receipt["steps_run"] == 3
