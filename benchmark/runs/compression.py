"""P10: compressed vector codes against a frozen float32 exhaustive control.

Plan and decision rule: ``docs/development/evidence/p10_plan.md`` (committed before any vector was
encoded). Every exhaustive arm runs in faiss on one thread, so timings compare codes and not
engines. Recall counts a returned record as correct when its float32 score reaches the tenth
best, and takes the expected value where an arm's own scores tie at the cut.
"""

import argparse
import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from benchmark.fixtures import compression_corpus as corpus
from benchmark.runs.manifest import code_digest, write_once
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import require
from norn.contracts.identity import canonical
from norn.embedding import binary, product, quantization, scalar
from norn.embedding.assets import fingerprint, verified
from norn.embedding.baseline import LocalModels
from norn.embedding.quantization import Codec, Floats
from norn.retrieval import dense
from norn.telemetry.resources import memory

SIZES = {"fit": 10_000, "index": 20_000, "queries": 500}
K = 10
POOL = 100
SEEDS = (1, 2, 3)
CAP_SECONDS = 7_200
PLAN_COMMIT = "e0f86c2"
MINIMUM_RECALL = 0.98
MAXIMUM_BYTE_RATIO = 0.51

Scores = NDArray[np.float32]


def query_sample(index: Sequence[corpus.Statement], count: int) -> tuple[corpus.Statement, ...]:
    """Statements spread over the whole pool, taking each sentence frame in turn."""
    frames = len({row.template for row in index})
    step = len(index) // count
    require(step >= frames, "CORPUS_CONFIG")
    # A plain every-nth sample picks one frame only when n is a multiple of the frame count.
    return tuple(index[i * step - (i * step) % frames + i % frames] for i in range(count))


def encode(model_root: Path, cache: Path, sizes: dict[str, int], *, enabled: bool) -> Any:
    """The fixture's vectors, read from ``cache`` when it was built from the same inputs."""
    require(enabled, "LOCAL_MODELS_NOT_ENABLED")
    fit = corpus.statements("fit", sizes["fit"])
    index = corpus.statements("index", sizes["index"])
    require(not corpus.shared_vocabulary(), "CORPUS_POOLS_OVERLAP")
    asked = query_sample(index, sizes["queries"])
    stamp = canonical(
        [
            fingerprint("encoder"),
            corpus.corpus_digest(fit),
            corpus.corpus_digest(index),
            corpus.corpus_digest(asked),
            sizes,
        ]
    )
    if cache.exists():
        held = np.load(cache)
        require(str(held["stamp"]) == stamp, "CACHE_MISMATCH")
        vectors = {name: held[name] for name in ("fit", "index", "queries")}
        return vectors, fit, index, asked, {"encode_seconds": float(held["seconds"])}
    verified(model_root, "encoder")
    models = LocalModels(model_root, enabled=enabled)
    started = time.monotonic()
    out: dict[str, Floats] = {}
    try:
        for name, texts, query in (
            ("fit", [r.text for r in fit], False),
            ("index", [r.text for r in index], False),
            ("queries", [r.cue for r in asked], True),
        ):
            parts: list[tuple[float, ...]] = []
            for offset in range(0, len(texts), 400):
                require(time.monotonic() - started < CAP_SECONDS, "WALL_CAP")
                budget = QueryBudget(600_000)
                chunk = tuple(texts[offset : offset + 400])
                budget.size_for_build(len(chunk))
                parts.extend(dense.encode(chunk, models, budget, query=query))
            out[name] = quantization.matrix(parts)
    finally:
        models.close()
    seconds = time.monotonic() - started
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        cache,
        stamp=stamp,
        seconds=seconds,
        fit=out["fit"],
        index=out["index"],
        queries=out["queries"],
    )
    return out, fit, index, asked, {"encode_seconds": seconds}


def recall_rows(truth: Scores, scores: Scores, k: int) -> tuple[NDArray[np.float64], int]:
    """Per query recall@k of ``scores`` against ``truth``, and how many queries tie at the cut.

    A score of minus infinity means "not returned".
    """
    values = np.zeros(len(truth))
    ties = 0
    for row, (exact, arm) in enumerate(zip(truth, scores, strict=True)):
        correct = exact >= np.partition(exact, -k)[-k] - 1e-6
        edge = np.partition(arm, -k)[-k]
        sure = arm > edge
        found = float(correct[sure].sum())
        if np.isfinite(edge):
            tied = arm == edge
            slots = k - int(sure.sum())
            found += slots * float(correct[tied].mean())
            ties += int(tied.sum()) > slots
        values[row] = min(found / k, 1.0)
    return values, ties


def hit_rows(scores: Scores, targets: Sequence[int], k: int) -> NDArray[np.float64]:
    """Chance, over random tie order, that each query's target is among the first k."""
    values = np.zeros(len(scores))
    for row, (arm, target) in enumerate(zip(scores, targets, strict=True)):
        edge = np.partition(arm, -k)[-k]
        if arm[target] > edge:
            values[row] = 1.0
        elif np.isfinite(edge) and arm[target] == edge:
            values[row] = (k - int((arm > edge).sum())) / int((arm == edge).sum())
    return values


def listed(ids: NDArray[np.int64], values: Scores, n: int) -> Scores:
    """A score matrix from returned candidate lists."""
    scores = np.full((len(ids), n), -np.inf, dtype=np.float32)
    for row, (found, value) in enumerate(zip(ids, values, strict=True)):
        keep = found >= 0
        scores[row, found[keep]] = value[keep]
    return scores


def native_scores(index: Any, queries: Any, n: int) -> Scores:
    """Every record's score as the native index computes it. Hamming distance is negated."""
    parts = []
    for offset in range(0, len(queries), 50):
        values, ids = index.search(queries[offset : offset + 50], n)
        sign = -1.0 if queries.dtype == np.uint8 else 1.0
        parts.append(listed(ids, (sign * values).astype(np.float32), n))
    return np.concatenate(parts)


def timed(search: Callable[[int], object], count: int) -> dict[str, float]:
    for row in range(min(20, count)):
        search(row)
    spent = []
    for row in range(count):
        started = time.perf_counter_ns()
        search(row)
        spent.append((time.perf_counter_ns() - started) / 1e6)
    return {
        "p50_ms": float(np.percentile(spent, 50)),
        "p95_ms": float(np.percentile(spent, 95)),
        "queries": count,
    }


def one_by_one(index: Any, queries: Any, k: int) -> Callable[[int], object]:
    """A search of one query row, for timing."""
    return lambda row: index.search(queries[row : row + 1], k)


def against_control(
    values: NDArray[np.float64], control: NDArray[np.float64], templates: Sequence[int]
) -> dict[str, Any]:
    """Paired difference from float32, resampling whole sentence templates."""
    difference = values - control
    frames = np.asarray(templates)
    names = np.unique(frames)
    per = {int(name): float(difference[frames == name].mean()) for name in names}
    rng = np.random.default_rng(20261209)
    means = [
        float(np.mean([per[int(n)] for n in rng.choice(names, len(names))])) for _ in range(2000)
    ]
    return {
        "mean_difference": float(difference.mean()),
        "per_template": per,
        "template_bootstrap_95": [float(np.percentile(means, q)) for q in (2.5, 97.5)],
    }


def verdicts(arms: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """The frozen rule over exhaustive arms: storage-eligible, then undominated."""
    limit = MAXIMUM_BYTE_RATIO * arms["float32"]["index_bytes"]
    eligible = [
        name
        for name, arm in arms.items()
        if arm["recall_at_10"] >= MINIMUM_RECALL and arm["index_bytes"] <= limit
    ]
    undominated = [
        name
        for name in eligible
        if not any(
            other != name
            and arms[other]["recall_at_10"] >= arms[name]["recall_at_10"]
            and arms[other]["index_bytes"] <= arms[name]["index_bytes"]
            and arms[other]["search"]["p50_ms"] <= 1.25 * arms[name]["search"]["p50_ms"]
            for other in eligible
        )
    ]
    return {"storage_eligible": eligible, "undominated": undominated}


def _codec(kind: str, fit: Floats, indexed: Floats, seed: int) -> Codec:
    if kind == "float32":
        return quantization.float_codec(kind, "Flat", fit)
    if kind in scalar.FACTORY:
        return scalar.train(kind, fit)
    if kind.startswith("binary"):
        return binary.train(kind, fit)
    return product.train(kind, fit, indexed, seed)


def measure(vectors: dict[str, Floats], targets: list[int], templates: list[int]) -> dict[str, Any]:
    import faiss

    fit, stored, queries = vectors["fit"], vectors["index"], vectors["queries"]
    n = len(stored)
    keys = [f"index-{i:05d}" for i in range(n)]
    frozen = quantization.control(keys, stored, queries, K)
    truth = np.asarray(queries @ stored.T, dtype=np.float32)
    exact_recall, _ = recall_rows(truth, truth, K)
    exact_hit = hit_rows(truth, targets, K)
    extra = fit[:100]
    arms: dict[str, dict[str, Any]] = {}
    rescored: dict[str, dict[str, Any]] = {}
    previous = faiss.omp_get_max_threads()
    kinds = ("float32", "fp16", "int8", "binary_sign", "binary_centred")
    for kind in (*kinds, *product.FACTORY):
        seeds = SEEDS if kind in product.FACTORY else (SEEDS[0],)
        per_seed: list[dict[str, Any]] = []
        for seed in seeds:
            faiss.omp_set_num_threads(previous)
            started = time.perf_counter()
            codec = _codec(kind, fit, stored, seed)
            train_seconds = time.perf_counter() - started
            faiss.omp_set_num_threads(1)
            started = time.perf_counter()
            built = codec.index(stored)
            build_seconds = time.perf_counter() - started
            is_binary = kind.startswith("binary")
            blob = (
                faiss.serialize_index_binary(built) if is_binary else faiss.serialize_index(built)
            )
            loaded = (
                faiss.deserialize_index_binary(blob) if is_binary else faiss.deserialize_index(blob)
            )
            asked = codec.codes(queries) if is_binary else queries
            scores = native_scores(loaded, asked, n)
            values, ties = recall_rows(truth, scores, K)
            top1, _ = recall_rows(truth, scores, 1)
            per_seed.append(
                {
                    "seed": seed,
                    "recall_at_10": float(values.mean()),
                    "recall_at_10_p10": float(np.percentile(values, 10)),
                    "top1_agreement": float(top1.mean()),
                    "target_hit_at_10": float(hit_rows(scores, targets, K).mean()),
                    "tied_at_cut": ties,
                    "values": values,
                }
            )
            if seed != seeds[0]:
                continue
            search = timed(one_by_one(loaded, asked, K), len(queries))
            started = time.perf_counter()
            loaded.add(codec.codes(extra) if is_binary else extra)
            add_seconds = time.perf_counter() - started
            arms[kind] = {
                "index_bytes": int(blob.nbytes),
                "codebook_bytes": len(codec.codebook()),
                "train_seconds": train_seconds,
                "build_seconds": build_seconds,
                "add_100_seconds": add_seconds,
                "search": search,
            }
            if isinstance(codec, binary.BinaryCodec):
                arms[kind]["balance"] = binary.balance(codec, stored)
            if is_binary or kind in product.FACTORY:
                pool = np.argsort(-scores, axis=1, kind="stable")[:, :POOL]
                again = listed(pool, np.take_along_axis(truth, pool, axis=1), n)
                found, _ = recall_rows(truth, again, K)
                reloaded = (
                    faiss.deserialize_index_binary(blob)
                    if is_binary
                    else faiss.deserialize_index(blob)
                )

                def rerank(row: int, ix: Any = reloaded, q: Any = asked) -> None:
                    _v, ids = ix.search(q[row : row + 1], POOL)
                    candidates = stored[ids[0]] @ queries[row]
                    np.argsort(-candidates, kind="stable")[:K]

                rescored[kind] = {
                    "recall_at_10": float(found.mean()),
                    "pool": POOL,
                    "retained_bytes": int(blob.nbytes) + n * quantization.DIMENSION * 4,
                    "search": timed(rerank, len(queries)),
                }
        arm = arms[kind]
        for name in ("recall_at_10", "recall_at_10_p10", "top1_agreement", "target_hit_at_10"):
            arm[name] = float(np.mean([s[name] for s in per_seed]))
        arm["tied_at_cut"] = max(s["tied_at_cut"] for s in per_seed)
        arm["recall_by_seed"] = [s["recall_at_10"] for s in per_seed]
        arm["against_float32"] = against_control(
            np.mean([s["values"] for s in per_seed], axis=0), exact_recall, templates
        )
    faiss.omp_set_num_threads(previous)
    rng = np.random.default_rng(20261209)
    random_pool = np.stack([rng.choice(n, POOL, replace=False) for _ in range(len(queries))])
    shuffled = truth[:, rng.permutation(n)]
    nothing = np.full_like(truth, -np.inf)
    controls = {
        "float32_against_itself": float(exact_recall.mean()),
        "shuffled_keys": float(recall_rows(truth, shuffled, K)[0].mean()),
        "empty_result": float(recall_rows(truth, nothing, K)[0].mean()),
        "random_pool_rescored": float(
            recall_rows(
                truth, listed(random_pool, np.take_along_axis(truth, random_pool, axis=1), n), K
            )[0].mean()
        ),
    }
    return {
        "control": frozen["identity"],
        "float32_target_hit_at_10": float(exact_hit.mean()),
        "controls": controls,
        "arms": arms,
        "rescored": rescored,
        "verdicts": verdicts(arms),
    }


def pool_statistics(texts: Sequence[str], vectors: Floats) -> dict[str, float]:
    sample = vectors[:: max(1, len(vectors) // 1000)]
    scores = sample @ vectors.T
    best = -np.sort(-scores, axis=1)[:, :3]
    return {
        "duplicate_rate": 1 - len(set(texts)) / len(texts),
        # The first hit is the sampled vector itself.
        "nearest_neighbour_margin": float((best[:, 1] - best[:, 2]).mean()),
    }


def artifact_bytes(vectors: Floats) -> float:
    """Mean size of the JSON vector payload the serving projection writes per record."""
    sizes = [
        len(
            canonical(
                {
                    "record_key": "k" * 36,
                    "span_digest": "d" * 64,
                    "vector": [float(v) for v in row],
                }
            ).encode()
        )
        for row in vectors[:200]
    ]
    return float(np.mean(sizes))


def run(model_root: Path, cache: Path, *, enabled: bool) -> dict[str, Any]:
    import faiss

    started = time.monotonic()
    vectors, fit, index, asked, cost = encode(model_root, cache, SIZES, enabled=enabled)
    position = {row.key: i for i, row in enumerate(index)}
    result = measure(vectors, [position[r.key] for r in asked], [r.template for r in asked])
    return {
        "schema": 1,
        "plan_commit": PLAN_COMMIT,
        "code_digest": code_digest(),
        "encoder": fingerprint("encoder"),
        "faiss_version": faiss.__version__,
        "cpu_count": os.cpu_count(),
        "wall_cap_seconds": CAP_SECONDS,
        "sizes": SIZES,
        "corpus": {
            "version": corpus.VERSION,
            "fit": corpus.corpus_digest(fit),
            "index": corpus.corpus_digest(index),
            "fit_statistics": pool_statistics([r.text for r in fit], vectors["fit"]),
            "index_statistics": pool_statistics([r.text for r in index], vectors["index"]),
        },
        "json_artifact_bytes_per_record": artifact_bytes(vectors["index"]),
        **cost,
        **result,
        "process_memory": memory(),
        "elapsed_seconds": time.monotonic() - started,
        "scope": "TEMPLATED_SYNTHETIC_TEXT; ONE_ENCODER; ONE_MACHINE; NO_SERVING_CHANGE",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--enable-models", action="store_true")
    args = parser.parse_args()
    result = run(args.model_root, args.cache, enabled=args.enable_models)
    write_once(args.output, result)
    print(canonical(result["verdicts"]))


if __name__ == "__main__":
    main()
