"""P07-T02: the CDZ-B decoder keeps its shapes, refuses what it was not trained for and cannot
return anything but derived facet vectors."""

import json

import numpy as np
import pytest

from norn.contracts.errors import NornError
from norn.embedding import decoder as dec


def unit(rng, *shape):
    value = rng.normal(size=shape)
    return value / np.linalg.norm(value, axis=-1, keepdims=True)


def planted(n=96, seed=3):
    """Facets that are a fixed smooth function of the code, so a decoder can learn them."""
    rng = np.random.default_rng(seed)
    codes = unit(rng, n, dec.DIMENSION)
    maps = [unit(rng, dec.DIMENSION, dec.DIMENSION) * 3 for _ in range(dec.FACETS)]
    targets = np.stack([np.tanh(codes @ m) for m in maps], axis=1)
    targets = targets / np.linalg.norm(targets, axis=2, keepdims=True)
    return codes, targets, np.ones((n, dec.FACETS))


def decision(epochs=30, headroom=5, probe=1.0):
    """A generous probe: tests that train on the real clock must not fail on a loaded machine.
    The cap itself is tested with an injected clock."""
    return dec.eligibility(headroom, probe, epochs)


def test_the_gradient_matches_finite_differences():
    codes, targets, mask = planted(8)
    mask[2, 1] = 0.0  # a facet that does not apply carries no loss
    model = dec.Decoder(hidden=6, seed=5)
    loss, grads = model.loss_and_gradients(codes, targets, mask)
    rng = np.random.default_rng(1)
    for key in ("w1", "b1", "w2", "b2"):
        flat = model.parameters[key].reshape(-1)
        for index in rng.choice(flat.size, size=4, replace=False):
            original = flat[index]
            flat[index] = original + 1e-6
            up, _ = model.loss_and_gradients(codes, targets, mask)
            flat[index] = original - 1e-6
            down, _ = model.loss_and_gradients(codes, targets, mask)
            flat[index] = original
            assert abs((up - down) / 2e-6 - grads[key].reshape(-1)[index]) < 1e-6, key
    assert loss > 0


def test_a_trained_decoder_beats_the_mean_facet_and_reloads_with_its_shapes(tmp_path):
    codes, targets, mask = planted()
    model, receipt = dec.train(
        codes, targets, mask, decision(epochs=60), seed=7, learning_rate=0.02
    )
    assert receipt["last_loss"] < receipt["first_loss"] and receipt["parameters"] == 99520
    predicted = model.predict(codes).vectors
    cosine = np.sum(predicted * targets, axis=2).mean()
    mean = targets.mean(axis=0, keepdims=True)
    baseline = np.sum((mean / np.linalg.norm(mean, axis=2, keepdims=True)) * targets, axis=2).mean()
    assert cosine > baseline + 0.2
    raw = dec.encode(model, receipt, "ab" * 32)
    reloaded = dec.parse(raw)
    again = reloaded.predict(codes).vectors
    assert np.allclose(again, predicted, atol=1e-4)  # float32 storage, same shapes and outputs


def test_the_wrong_code_is_refused_not_padded_or_cut():
    model = dec.Decoder(hidden=4)
    rng = np.random.default_rng(2)
    for width in (512, 2048, 383):  # dense512, sparse2048 and a short code
        with pytest.raises(NornError, match="DECODER_INPUT_SHAPE"):
            model.predict(unit(rng, 3, width))
    with pytest.raises(NornError, match="DECODER_CODE_TYPE"):
        model.predict(unit(rng, 3, 384), code_type="SPARSE_2048")
    with pytest.raises(NornError, match="DECODER_INPUT_NOT_UNIT"):
        model.predict(unit(rng, 3, 384) * 2)
    assert model.predict(unit(rng, 3, 384)).vectors.shape == (3, 3, 384)  # the control


def test_a_checkpoint_for_another_shape_or_code_is_refused(tmp_path):
    codes, targets, mask = planted(16)
    model, receipt = dec.train(codes, targets, mask, decision(epochs=2))
    raw = dec.encode(model, receipt, "cd" * 32)
    assert dec.parse(raw)  # the control
    value = json.loads(raw)
    for field, bad, code in (
        ("input_dimension", 512, "DECODER_INPUT_SHAPE"),
        ("input_dimension", 2048, "DECODER_INPUT_SHAPE"),
        ("code_type", "SPARSE_2048", "DECODER_CODE_TYPE"),
        ("kind", "OTHER", "DECODER_CHECKPOINT_REVISION"),
    ):
        broken = dict(value, **{field: bad})
        with pytest.raises(NornError, match=code):
            dec.parse(json.dumps(broken).encode())
    wider = dict(value, hidden=value["hidden"] + 1)
    with pytest.raises(NornError, match="DECODER_PARAMETERS"):
        dec.parse(json.dumps(wider).encode())
    with pytest.raises(NornError, match="INVALID_DECODER_CHECKPOINT"):
        dec.parse(b"not json")


def test_eligibility_is_decided_before_training_and_an_ineligible_branch_does_not_train():
    codes, targets, mask = planted(16)
    none = dec.eligibility(2, 0.01, 10)  # below the headroom floor of three clusters
    slow = dec.eligibility(9, 400.0, 10)  # 1.5 * 400 * 10 s is over the one-hour ceiling
    ok = dec.eligibility(3, 0.01, 10)
    assert (none.reason, slow.reason, ok.reason) == (
        "NO_HEADROOM",
        "OVER_COMPUTE_CEILING",
        "ELIGIBLE",
    )
    assert none.disposition == slow.disposition == dec.NOT_ELIGIBLE and ok.disposition == "ELIGIBLE"
    assert ok.cap_seconds == pytest.approx(1.5 * 0.01 * 10)
    for refused in (none, slow):
        with pytest.raises(NornError, match=dec.NOT_ELIGIBLE):
            dec.train(codes, targets, mask, refused)
    with pytest.raises(NornError, match=dec.NOT_ELIGIBLE):
        dec.train(codes, targets, mask, None)  # type: ignore[arg-type]
    dec.train(codes, targets, mask, decision(epochs=10, headroom=3))  # the control


def test_the_probe_based_wall_cap_stops_training():
    codes, targets, mask = planted(16)
    ticks = iter(range(0, 10_000, 100))
    with pytest.raises(NornError, match="DECODER_WALL_CAP"):
        dec.train(
            codes, targets, mask, decision(epochs=5, probe=0.01), now=lambda: float(next(ticks))
        )


def test_the_output_is_derived_vectors_only_and_never_a_value():
    codes, _t, _m = planted(4)
    prediction = dec.Decoder(hidden=4).predict(codes)
    assert prediction.derived is True and prediction.authorizes_fact is False
    assert {f for f in vars(prediction)} == {
        "vectors",
        "revision",
        "code_type",
        "derived",
        "authorizes_fact",
    }
    assert prediction.vectors.dtype == np.float64 and prediction.vectors.shape == (4, 3, 384)
    assert not hasattr(prediction, "text") and not hasattr(prediction, "value")
    with pytest.raises(NornError):
        dec.Decoder(hidden=4).predict(["Alex parked in ZoneA."])  # source text is not a code


def test_bad_training_inputs_are_rejected():
    codes, targets, mask = planted(8)
    with pytest.raises(NornError, match="DECODER_MASK"):
        dec.train(codes, targets, np.zeros_like(mask), decision())
    with pytest.raises(NornError, match="DECODER_TARGET_NORM"):
        dec.train(codes, targets * 2, mask, decision())
    nan = targets.copy()
    nan[0, 0, 0] = np.nan
    with pytest.raises(NornError, match="BINDING_ARRAY_BUDGET_OR_NONFINITE"):
        dec.train(codes, nan, mask, decision())
