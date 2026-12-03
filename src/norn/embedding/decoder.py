"""CDZ-B: a continuous decoder from the dense T0 code to the three facet embeddings (P07-T02).

The decoder is a derived hypothesis, never a fact (blueprint section 12): it predicts per-facet
embedding vectors from the frozen E5 384-d code and returns nothing else, no text, entity, time or
quantity, so its output cannot stand in for source evidence. Shapes are part of the contract: the
input is the dense 384-d T0 code, a different width or code type is refused at decode and at
checkpoint load, and the checkpoint records the code type, dimensions and revision.

A decoder is trained only after an eligibility decision written beforehand (headroom and a
probe-based wall cap); an ineligible branch is the explicit disposition ``DECODER_NOT_ELIGIBLE``
and ``train`` refuses to run without an eligible decision.

Pure numpy with analytic gradients, in the style of ``norn.embedding.binding``; its checkpoint
kind is its own and ``norn.embedding.checkpoint`` and the binding variants are untouched.
"""

import base64
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from norn.contracts.errors import NornError, require
from norn.contracts.identity import canonical, digest
from norn.embedding.numerics import Array, array, norm_gradient, normalize

CODE_TYPE = "T0_E5_DENSE_384"
DIMENSION = 384
FACETS = 3
HIDDEN = 64
REVISION = "cdz-b-mlp-tanh-v1"
KIND = "CDZ_B_DECODER"
MAX_BYTES = 2 * 1024 * 1024
NOT_ELIGIBLE = "DECODER_NOT_ELIGIBLE"
MIN_HEADROOM_CLUSTERS = 3
CEILING_SECONDS = 3600.0
CAP_FACTOR = 1.5
MAX_EXAMPLES = 100_000
MAX_EPOCHS = 2000


@dataclass(frozen=True)
class Eligibility:
    """The decision taken before training; ``cap_seconds`` is written to the receipt first."""

    eligible: bool
    reason: str
    headroom_clusters: int
    probe_seconds_per_epoch: float
    epochs: int
    cap_seconds: float

    @property
    def disposition(self) -> str:
        return "ELIGIBLE" if self.eligible else NOT_ELIGIBLE


def eligibility(
    headroom_clusters: int,
    probe_seconds_per_epoch: float,
    epochs: int,
    *,
    minimum_headroom: int = MIN_HEADROOM_CLUSTERS,
    ceiling_seconds: float = CEILING_SECONDS,
) -> Eligibility:
    """Eligible only with oracle-measured headroom and a probe-based cap within the ceiling.

    ``headroom_clusters`` counts clusters where the retrieval baseline misses a gold event that
    the stored facets would rank (an oracle count, labelled as such in the report)."""
    require(
        type(headroom_clusters) is int
        and headroom_clusters >= 0
        and type(epochs) is int
        and 0 < epochs <= MAX_EPOCHS
        and type(probe_seconds_per_epoch) is float
        and np.isfinite(probe_seconds_per_epoch)
        and probe_seconds_per_epoch > 0,
        "DECODER_ELIGIBILITY_INPUT",
    )
    cap = CAP_FACTOR * probe_seconds_per_epoch * epochs
    if headroom_clusters < minimum_headroom:
        reason = "NO_HEADROOM"
    elif cap > ceiling_seconds:
        reason = "OVER_COMPUTE_CEILING"
    else:
        reason = "ELIGIBLE"
    return Eligibility(
        reason == "ELIGIBLE", reason, headroom_clusters, probe_seconds_per_epoch, epochs, cap
    )


@dataclass(frozen=True)
class Prediction:
    """Predicted facet embeddings: derived, unit-norm per facet, and never evidence."""

    vectors: Array  # (n, 3, 384)
    revision: str = REVISION
    code_type: str = CODE_TYPE
    derived: bool = True
    authorizes_fact: bool = False


def check_code(codes: Any, code_type: str = CODE_TYPE) -> Array:
    """The dense 384-d T0 code only; a sparse, wider or narrower code is refused, not padded."""
    require(code_type == CODE_TYPE, "DECODER_CODE_TYPE")
    try:
        value = array(codes)
    except ValueError, TypeError:
        raise NornError("DECODER_INPUT_SHAPE") from None
    require(value.ndim == 2 and value.shape[1] == DIMENSION, "DECODER_INPUT_SHAPE")
    require(
        bool(np.allclose(np.linalg.norm(value, axis=1), 1.0, atol=1e-3)), "DECODER_INPUT_NOT_UNIT"
    )
    return value


def shapes(hidden: int = HIDDEN) -> dict[str, tuple[int, ...]]:
    return {
        "w1": (DIMENSION, hidden),
        "b1": (hidden,),
        "w2": (hidden, FACETS * DIMENSION),
        "b2": (FACETS * DIMENSION,),
    }


class Decoder:
    def __init__(
        self, hidden: int = HIDDEN, seed: int = 11, parameters: dict[str, Array] | None = None
    ):
        require(type(hidden) is int and 1 <= hidden <= 256, "DECODER_HIDDEN")
        self.hidden = hidden
        expected = shapes(hidden)
        if parameters is not None:
            require(set(parameters) == set(expected), "DECODER_PARAMETERS")
            self.parameters = {k: array(parameters[k], s) for k, s in expected.items()}
            return
        rng = np.random.default_rng(seed)
        self.parameters = {
            "w1": rng.normal(0.0, DIMENSION**-0.5, expected["w1"]),
            "b1": np.zeros(expected["b1"]),
            "w2": rng.normal(0.0, hidden**-0.5, expected["w2"]) * 0.1,
            "b2": np.zeros(expected["b2"]),
        }

    @property
    def parameter_count(self) -> int:
        return int(sum(v.size for v in self.parameters.values()))

    def _forward(self, codes: Array) -> tuple[Array, Array, Array, Array]:
        p = self.parameters
        hidden = np.tanh(codes @ p["w1"] + p["b1"])
        raw = (hidden @ p["w2"] + p["b2"]).reshape(len(codes), FACETS, DIMENSION)
        unit, norms = normalize(raw)
        return hidden, raw, unit, norms

    def predict(self, codes: Any, code_type: str = CODE_TYPE) -> Prediction:
        _h, _r, unit, _n = self._forward(check_code(codes, code_type))
        return Prediction(unit)

    def loss_and_gradients(
        self, codes: Array, targets: Array, mask: Array
    ) -> tuple[float, dict[str, Array]]:
        """Mean over observed facets of ``0.5 * ||unit(pred) - target||^2``, which is 1 - cosine."""
        hidden, _raw, unit, norms = self._forward(codes)
        weight = mask / max(float(mask.sum()), 1.0)
        difference = unit - targets
        loss = float(np.sum(weight * 0.5 * np.sum(difference**2, axis=2)))
        d_unit = difference * weight[:, :, None]
        d_raw = norm_gradient(d_unit, unit, norms).reshape(len(codes), FACETS * DIMENSION)
        p = self.parameters
        d_hidden = (d_raw @ p["w2"].T) * (1.0 - hidden**2)
        return loss, {
            "w1": codes.T @ d_hidden,
            "b1": d_hidden.sum(axis=0),
            "w2": hidden.T @ d_raw,
            "b2": d_raw.sum(axis=0),
        }


def train(
    codes: Any,
    targets: Any,
    mask: Any,
    decision: Eligibility,
    *,
    seed: int = 11,
    learning_rate: float = 0.01,
    weight_decay: float = 1e-4,
    hidden: int = HIDDEN,
    batch: int = 256,
    now: Callable[[], float] = time.monotonic,
) -> tuple[Decoder, dict[str, Any]]:
    """Fit a decoder under the wall cap of an eligible decision; refuse without one."""
    require(isinstance(decision, Eligibility) and decision.eligible, NOT_ELIGIBLE)
    x = check_code(codes)
    n = len(x)
    require(0 < n <= MAX_EXAMPLES, "DECODER_EXAMPLES")
    t = array(targets, (n, FACETS, DIMENSION))
    m = array(mask, (n, FACETS))
    require(bool(((m == 0) | (m == 1)).all()) and bool(m.any()), "DECODER_MASK")
    require(
        bool(np.allclose(np.linalg.norm(t, axis=2)[m == 1], 1.0, atol=1e-3)), "DECODER_TARGET_NORM"
    )
    require(learning_rate > 0 and weight_decay >= 0 and 0 < batch <= 4096, "DECODER_TRAINING")
    model = Decoder(hidden, seed)
    rng = np.random.default_rng(seed)
    moment = {k: np.zeros_like(v) for k, v in model.parameters.items()}
    square = {k: np.zeros_like(v) for k, v in model.parameters.items()}
    started, step, losses = now(), 0, []
    for _epoch in range(decision.epochs):
        order = rng.permutation(n)
        total = 0.0
        for start in range(0, n, batch):
            if now() - started > decision.cap_seconds:
                raise NornError("DECODER_WALL_CAP")
            index = order[start : start + batch]
            loss, grads = model.loss_and_gradients(x[index], t[index], m[index])
            total += loss * len(index)
            step += 1
            for key, gradient in grads.items():
                gradient = gradient + weight_decay * model.parameters[key]
                moment[key] = 0.9 * moment[key] + 0.1 * gradient
                square[key] = 0.999 * square[key] + 0.001 * gradient**2
                corrected = moment[key] / (1 - 0.9**step)
                scale = np.sqrt(square[key] / (1 - 0.999**step)) + 1e-8
                model.parameters[key] = model.parameters[key] - learning_rate * corrected / scale
        losses.append(total / n)
        require(np.isfinite(losses[-1]), "DECODER_NONFINITE")
    receipt = {
        "epochs": decision.epochs,
        "examples": n,
        "seed": seed,
        "learning_rate": learning_rate,
        "weight_decay": weight_decay,
        "batch": batch,
        "wall_seconds": now() - started,
        "cap_seconds": decision.cap_seconds,
        "first_loss": losses[0],
        "last_loss": losses[-1],
        "parameters": model.parameter_count,
    }
    return model, receipt


def encode(model: Decoder, receipt: dict[str, Any], data_digest: str) -> bytes:
    require(re.fullmatch(r"[0-9a-f]{64}", data_digest) is not None, "DECODER_DATA_DIGEST")
    value = {
        "schema": 1,
        "kind": KIND,
        "method": REVISION,
        "code_type": CODE_TYPE,
        "input_dimension": DIMENSION,
        "output": [FACETS, DIMENSION],
        "hidden": model.hidden,
        "data_digest": data_digest,
        "training": receipt,
        "parameters": {
            k: base64.b64encode(v.astype("<f4").tobytes()).decode("ascii")
            for k, v in model.parameters.items()
        },
    }
    raw = (canonical(value) + "\n").encode()
    parse(raw)  # a checkpoint that cannot be reloaded is never produced
    return raw


def parse(raw: bytes) -> Decoder:
    try:
        require(0 < len(raw) <= MAX_BYTES, "DECODER_CHECKPOINT_BUDGET")
        value = json.loads(raw)
        require(
            type(value) is dict
            and set(value)
            == {
                "schema",
                "kind",
                "method",
                "code_type",
                "input_dimension",
                "output",
                "hidden",
                "data_digest",
                "training",
                "parameters",
            },
            "DECODER_CHECKPOINT_SCHEMA",
        )
        require(
            value["schema"] == 1 and value["kind"] == KIND and value["method"] == REVISION,
            "DECODER_CHECKPOINT_REVISION",
        )
        require(value["code_type"] == CODE_TYPE, "DECODER_CODE_TYPE")
        require(
            value["input_dimension"] == DIMENSION and value["output"] == [FACETS, DIMENSION],
            "DECODER_INPUT_SHAPE",
        )
        hidden = value["hidden"]
        require(type(hidden) is int and 1 <= hidden <= 256, "DECODER_HIDDEN")
        require(
            type(value["data_digest"]) is str
            and re.fullmatch(r"[0-9a-f]{64}", value["data_digest"]) is not None,
            "DECODER_DATA_DIGEST",
        )
        expected = shapes(hidden)
        stored = value["parameters"]
        require(type(stored) is dict and set(stored) == set(expected), "DECODER_PARAMETERS")
        parameters = {}
        for key, shape in expected.items():
            encoded = stored[key]
            require(type(encoded) is str, "DECODER_PARAMETERS")
            decoded = base64.b64decode(encoded, validate=True)
            require(len(decoded) == int(np.prod(shape)) * 4, "DECODER_PARAMETERS")
            parameters[key] = np.frombuffer(decoded, dtype="<f4").astype(np.float64).reshape(shape)
        model = Decoder(hidden, parameters=parameters)
        require(model.parameter_count == value["training"].get("parameters"), "DECODER_PARAMETERS")
        return model
    except ValueError, TypeError, KeyError, AttributeError, UnicodeError:
        raise NornError("INVALID_DECODER_CHECKPOINT") from None


def fingerprint(raw: bytes) -> str:
    return digest(raw)
