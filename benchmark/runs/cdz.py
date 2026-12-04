"""P07-T04 CDZ study: fixed-ID decoder fidelity first, then separately the downstream benefit.

Offline and credential-free, over digest-verified development captures only: the P05 train role
(``p05-t03-001``) trains the decoder, the P05 tune role (``p05-t03-heldout-001``) is the only
role measured; the evaluation role and every sealed tier are never opened. The tune role was
already used in P05 (second use, R35) and holds 14 clusters, so every result is
``DEVELOPMENT_EXPLORATORY_P07_CDZ`` and the report states what the data can establish.

Order of events (the order is part of the design, ADR-0032 and ``evidence/p07_plan.md``):

1. headroom is measured before any training (an oracle count, labelled as such);
2. the eligibility decision, with a probe-based wall cap, is taken and recorded;
3. only then is the decoder trained, beside two controls (training-mean facets and a decoder
   trained on shuffled targets);
4. fixed-ID fidelity (CDZ-B) is measured on the true events, with identity distortion;
5. the downstream test (CDZ-C) fuses decoder proposals with the dense T0 ranking and compares
   slot recall, cross-cluster intrusion and fabricated citations against that ranking alone.
"""

import hashlib
import random
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from benchmark.metrics import decoder as metrics
from benchmark.runs.manifest import code_digest, file_digest, load
from benchmark.runs.separation import load_inputs
from benchmark.statistics.paired import PairedValue, adjust_family, paired_difference
from norn.contracts.errors import require
from norn.embedding import decoder
from norn.embedding.numerics import Array, array
from norn.retrieval import reconstruction

STATUS = "DEVELOPMENT_EXPLORATORY_P07_CDZ"
TRAIN_RUN = "p05-t03-001"
TUNE_RUN = "p05-t03-heldout-001"
FRACTIONS = (0.0, 0.25, 0.5, 0.75)
DECISION_FRACTION = 0.5
PRIMARY = (0.5, 0.75)  # the Holm family; 0.25 and complete cues are descriptive
LIMIT, POOL, ADMIT = 10, 60, 20
EPOCHS = 60
SEED = 11
BENEFIT, HARM = 0.05, 0.02
BASELINE = "R1_T0_DENSE"
LABELS = (
    "B_NOT_ELIGIBLE",
    "CDZ_A_RETAINED_NO_BENEFIT",
    "C_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED",
    "C_MARGINS_MET",
)


@dataclass(frozen=True)
class Memory:
    event: str
    episode: str
    single: Array
    facets: Array
    mask: Array


@dataclass(frozen=True)
class TrainQuery:
    text: str
    vector: Array
    positives: tuple[int, ...]  # indices into the memories


@dataclass(frozen=True)
class Train:
    memories: tuple[Memory, ...]
    queries: tuple[TrainQuery, ...]
    digest: str
    excluded: int = 0  # memories dropped because the tune role holds the same event


@dataclass(frozen=True)
class TuneQuery:
    query_id: str
    cluster: str
    namespace: str
    language: str
    text: str
    vector: Array
    relevant: frozenset[str]
    applicable: bool


@dataclass(frozen=True)
class Tune:
    memories: tuple[Memory, ...]
    queries: tuple[TuneQuery, ...]
    identities: dict[str, metrics.Identity]  # by episode
    sources: dict[str, tuple[str, ...]]  # canonical source ids by episode
    namespaces: dict[str, str]  # by episode
    digest: str


def degrade(text: str, fraction: float, seed: int) -> str:
    """Drop a seeded share of the words (at least one word is kept): a labelled stress test."""
    require(0.0 <= fraction < 1.0, "DEGRADE_FRACTION")
    words = text.split()
    if fraction == 0.0 or len(words) <= 1:
        return text
    drop = min(len(words) - 1, round(len(words) * fraction))
    rng = random.Random(int.from_bytes(hashlib.sha256(f"{seed}|{text}".encode()).digest()[:8]))
    removed = set(rng.sample(range(len(words)), drop))
    return " ".join(w for i, w in enumerate(words) if i not in removed)


def _verified(root: Path, prefixes: tuple[str, ...], extra: tuple[str, ...] = ()) -> dict[str, Any]:
    manifest = load(root / "manifest.json")
    listed = manifest["artifacts"]
    names = sorted(n for n in listed if n.startswith(prefixes)) + [e for e in extra if e in listed]
    require(bool(names) and all(e in listed for e in extra), "CDZ_ARTIFACTS_MISSING")
    for name in names:
        require(not Path(name).anchor and ".." not in Path(name).parts, "UNSAFE_ARTIFACT_PATH")
        require(file_digest(root / name) == listed[name], "CDZ_ARTIFACT_CHANGED")
    return {"manifest": manifest, "names": names}


def load_train(root: Path, exclude: frozenset[str] = frozenset()) -> Train:
    """The train-role memories and their query-to-positive pairs; the manifest digests are checked.

    Only ``captures/train``, ``published/train`` and ``pairs.json`` are read. A memory whose event
    id is in ``exclude`` (an event the tune role also holds) is not used for training."""
    _verified(root, ("captures/train/", "published/train/"), ("pairs.json",))
    pairs = load(root / "pairs.json")["pairs"]["pairs"]
    memories: list[Memory] = []
    queries: list[TrainQuery] = []
    excluded = 0
    for pair in pairs:
        qid = pair["query_id"]
        capture = load(root / "captures" / "train" / f"{qid}.json")
        public = load(root / "published" / "train" / f"{qid}.json")
        source_event = {s["source_id"]: s["event_id"] for s in public["sources"]}
        by_source: dict[str, int] = {}
        for item in capture["memories"]:
            found = {source_event[s] for s in item["source_ids"]}
            require(len(found) == 1, "CDZ_MEMORY_EVENT")
            if next(iter(found)) in exclude:
                excluded += 1
                continue
            index = len(memories)
            memories.append(
                Memory(
                    f"{qid}#{index}",
                    next(iter(found)),
                    array(item["single"], (384,)),
                    array(item["facets"], (3, 384)),
                    array(item["mask"], (3,)),
                )
            )
            for source in item["source_ids"]:
                by_source[source] = index
        if pair["ambiguous"]:
            continue
        positives = tuple(sorted({by_source[s] for s in pair["positives"] if s in by_source}))
        if positives:
            queries.append(
                TrainQuery(public["query"]["text"], array(capture["query"], (384,)), positives)
            )
    require(bool(memories) and bool(queries), "CDZ_TRAIN_EMPTY")
    return Train(tuple(memories), tuple(queries), file_digest(root / "manifest.json"), excluded)


def load_tune(root: Path) -> Tune:
    """The tune-role memories, labels and public identities through the sanctioned P05 loader."""
    inputs = load_inputs(root, applicable_only=False)
    memories = tuple(
        Memory(e, ep, inputs.single[i], inputs.facets[i], inputs.mask[i])
        for i, (e, ep) in enumerate(zip(inputs.events, inputs.episodes, strict=True))
    )
    identities: dict[str, metrics.Identity] = {}
    sources: dict[str, list[str]] = defaultdict(list)
    namespaces: dict[str, str] = {}
    queries: list[TuneQuery] = []
    for query in inputs.queries:
        public = load(root / "published" / "tune" / f"{query.query_id}.json")
        namespace = public["query"]["namespace"]
        for source in public["sources"]:
            episode = source["event_id"]
            observation = source["observation"]
            identities.setdefault(
                episode,
                metrics.Identity(
                    observation["actor"],
                    observation["event_time"],
                    str(observation["value"]),
                    episode,
                ),
            )
            namespaces.setdefault(episode, namespace)
            if source["source_id"] not in sources[episode]:
                sources[episode].append(source["source_id"])
        applicable = query.status == "SUPPORTED" and bool(query.relevant)
        queries.append(
            TuneQuery(
                query.query_id,
                query.cluster,
                namespace,
                query.language,
                public["query"]["text"],
                query.vector,
                query.relevant,
                applicable,
            )
        )
    require(bool(queries), "CDZ_TUNE_EMPTY")
    return Tune(
        memories,
        tuple(queries),
        identities,
        {k: tuple(v) for k, v in sources.items()},
        namespaces,
        inputs.manifest_digest,
    )


def _unit(value: Array) -> Array:
    norms = np.linalg.norm(value, axis=-1, keepdims=True)
    return np.asarray(value / np.maximum(norms, 1e-12))


@dataclass(frozen=True)
class Episodes:
    ids: tuple[str, ...]
    single: Array  # (n, 384) unit centroid
    facets: Array  # (n, 3, 384) unit centroid where a facet applies
    mask: Array  # (n, 3)
    members: tuple[tuple[int, ...], ...]  # memory indices per episode


def episodes_of(memories: Sequence[Memory]) -> Episodes:
    """Collapse the copies of one public episode to a centroid, so copies never tie each other."""
    groups: dict[str, list[int]] = defaultdict(list)
    for index, memory in enumerate(memories):
        groups[memory.episode].append(index)
    ids = tuple(sorted(groups))
    singles, facets, masks = [], [], []
    for episode in ids:
        rows = [memories[i] for i in groups[episode]]
        singles.append(_unit(np.mean([r.single for r in rows], axis=0)))
        mask = np.max([r.mask for r in rows], axis=0)
        mean = np.mean([r.facets * r.mask[:, None] for r in rows], axis=0)
        facets.append(_unit(mean) * mask[:, None])
        masks.append(mask)
    return Episodes(
        ids,
        np.stack(singles),
        np.stack(facets),
        np.stack(masks),
        tuple(tuple(groups[e]) for e in ids),
    )


def base_ranking(query: Array, episodes: Episodes, memories: Sequence[Memory]) -> list[str]:
    """R1_T0_DENSE: cosine of the query code to the T0 code of each event, best copy per episode."""
    single = np.stack([m.single for m in memories])
    scores = single @ query
    best = [max(float(scores[i]) for i in members) for members in episodes.members]
    order = sorted(range(len(best)), key=lambda i: (-best[i], episodes.ids[i]))
    return [episodes.ids[i] for i in order]


def _stored(episodes: Episodes) -> dict[str, reconstruction.StoredFacets]:
    return {
        e: reconstruction.StoredFacets(episodes.facets[i], episodes.mask[i])
        for i, e in enumerate(episodes.ids)
    }


def slot_recall(top: Sequence[str], relevant: frozenset[str]) -> float:
    return len(relevant & set(top)) / len(relevant)


def intrusion(top: Sequence[str], namespace: str, namespaces: dict[str, str]) -> float:
    """Share of the returned episodes that belong to another cluster's namespace."""
    return sum(namespaces[e] != namespace for e in top) / len(top) if top else 0.0


def training_examples(
    train: Train, encode: Callable[[Sequence[str]], Array], *, seed: int
) -> tuple[Array, Array, Array]:
    """Event-code pairs plus query-code pairs at every degradation, each to the true facets."""
    codes = [m.single for m in train.memories]
    targets = [m.facets for m in train.memories]
    masks = [m.mask for m in train.memories]
    for fraction in FRACTIONS:
        texts = [degrade(q.text, fraction, seed) for q in train.queries]
        vectors = encode(texts) if fraction else np.stack([q.vector for q in train.queries])
        for query, vector in zip(train.queries, vectors, strict=True):
            for index in query.positives:
                memory = train.memories[index]
                codes.append(vector)
                targets.append(memory.facets)
                masks.append(memory.mask)
    return np.stack(codes), np.stack(targets), np.stack(masks)


def _top(
    base: list[str],
    predicted: Array,
    stored: dict[str, reconstruction.StoredFacets],
    sources: dict[str, tuple[str, ...]],
) -> tuple[list[str], int]:
    result = reconstruction.reconstruct(
        base, predicted, stored, sources, limit=LIMIT, pool=POOL, admit=ADMIT
    )
    return [r.candidate.event_id for r in result.resolved], len(result.fabricated)


def _values(rows: dict[str, tuple[str, float]]) -> tuple[PairedValue, ...]:
    return tuple(PairedValue(q, c, None, v) for q, (c, v) in sorted(rows.items()))


def headroom(
    tune: Tune,
    eps: Episodes,
    encoded: dict[float, Array],
    fraction: float,
) -> dict[str, Any]:
    """Oracle headroom: clusters where the baseline misses gold that exact stored facets rank.

    Uses gold labels, so it is labelled an oracle count; it decides eligibility, nothing else."""
    stored = _stored(eps)
    sources: dict[str, tuple[str, ...]] = {e: (e,) for e in eps.ids}
    clusters: set[str] = set()
    measured = 0
    for index, query in enumerate(tune.queries):
        if not query.applicable:
            continue
        base = base_ranking(encoded[fraction][index], eps, tune.memories)
        before = slot_recall(base[:LIMIT], query.relevant)
        best = 0.0
        for gold in sorted(query.relevant):
            top, _ = _top(base, eps.facets[eps.ids.index(gold)], stored, sources)
            best = max(best, slot_recall(top, query.relevant))
        measured += 1
        if best > before:
            clusters.add(query.cluster)
    return {
        "label": "ORACLE_COUNT_USES_GOLD",
        "fraction": fraction,
        "applicable_queries": measured,
        "clusters_with_headroom": len(clusters),
    }


def _name(fraction: float) -> str:
    return f"C_decoder_minus_{BASELINE}@{fraction}"


def verdict(
    contrasts: dict[str, dict[str, Any]],
    harm: dict[str, Any],
    fidelity: dict[str, Any],
    decision: decoder.Eligibility,
    fabricated: int,
) -> dict[str, Any]:
    """The frozen CDZ rule of ``evidence/p07_plan.md``; an unmet rule retains CDZ-A."""
    if not decision.eligible:
        return {"label": "B_NOT_ELIGIBLE", "reason": decision.reason, "scope": STATUS}
    benefit = contrasts[_name(DECISION_FRACTION)]
    interval = benefit["confidence_interval"]
    cleared = interval is not None and benefit["difference"] >= BENEFIT and interval[0] > 0.0
    upper = harm["confidence_interval"][1] if harm.get("confidence_interval") else None
    regression_excluded = upper is not None and upper <= HARM and fabricated == 0
    identity_ok = bool(fidelity["beats_controls"])
    if not cleared:
        label = "CDZ_A_RETAINED_NO_BENEFIT"
    elif regression_excluded and identity_ok:
        label = "C_MARGINS_MET"
    else:
        label = "C_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED"
    return {
        "label": label,
        "benefit_cleared": cleared,
        "regression_excluded": regression_excluded,
        "fidelity_beats_controls": identity_ok,
        "fabricated_citations": fabricated,
        "benefit_rule": {"difference_at_least": BENEFIT, "lower_bound_above": 0.0},
        "harm_rule": {"upper_bound_at_most": HARM},
        "scope": STATUS,
    }


def study(
    train: Train,
    tune: Tune,
    encode: Callable[[Sequence[str]], Array],
    *,
    seed: int = SEED,
    epochs: int = EPOCHS,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    eps = episodes_of(tune.memories)
    stored = _stored(eps)
    sources = {e: tune.sources[e] for e in eps.ids}
    # Query codes per degradation, computed once; complete cues are the captured codes.
    encoded: dict[float, Array] = {}
    for fraction in FRACTIONS:
        if fraction == 0.0:
            encoded[fraction] = np.stack([q.vector for q in tune.queries])
        else:
            encoded[fraction] = encode([degrade(q.text, fraction, seed) for q in tune.queries])
    room = headroom(tune, eps, encoded, DECISION_FRACTION)
    codes, targets, masks = training_examples(train, encode, seed=seed)
    started = clock()
    probe_decision = decoder.Eligibility(True, "PROBE", 0, 0.0, 1, 600.0)
    decoder.train(codes, targets, masks, probe_decision, seed=seed)
    per_epoch = max(clock() - started, 1e-6)
    decision = decoder.eligibility(room["clusters_with_headroom"], per_epoch, epochs)
    report: dict[str, Any] = {
        "status": STATUS,
        "headroom": room,
        "eligibility": {
            "disposition": decision.disposition,
            "reason": decision.reason,
            "headroom_clusters": decision.headroom_clusters,
            "probe_seconds_per_epoch": per_epoch,
            "epochs": epochs,
            "cap_seconds": decision.cap_seconds,
            "minimum_headroom_clusters": decoder.MIN_HEADROOM_CLUSTERS,
        },
        "data": {
            "train_digest": train.digest,
            "tune_digest": tune.digest,
            "train_memories": len(train.memories),
            "train_memories_excluded_shared_with_tune": train.excluded,
            "train_examples": len(codes),
            "tune_events": len(tune.memories),
            "tune_episodes": len(eps.ids),
            "tune_queries": len(tune.queries),
            "applicable_queries": sum(q.applicable for q in tune.queries),
            "clusters": len({q.cluster for q in tune.queries}),
            "code_digest": code_digest(),
        },
    }
    if not decision.eligible:
        report["verdict"] = verdict({}, {}, {}, decision, 0)
        return report
    model, receipt = decoder.train(codes, targets, masks, decision, seed=seed)
    shuffled_targets = targets[np.random.default_rng(seed).permutation(len(targets))]
    shuffled_masks = masks[np.random.default_rng(seed).permutation(len(targets))]
    control, _ = decoder.train(codes, shuffled_targets, shuffled_masks, decision, seed=seed)
    centre = metrics.mean_facets(targets, masks)
    report["training"] = receipt
    report["fidelity"] = _fidelity(tune, eps, model, control, centre, targets, masks)
    report["downstream"], fabricated, contrasts, harm = _downstream(
        tune, eps, stored, sources, model, control, centre, encoded
    )
    primary = {k: v for k, v in contrasts.items() if k in {_name(f) for f in PRIMARY}}
    report["contrasts"] = {
        **adjust_family(primary),
        **{k: v for k, v in contrasts.items() if k not in primary},
    }
    report["harm"] = harm
    report["verdict"] = verdict(report["contrasts"], harm, report["fidelity"], decision, fabricated)
    return report


def _fidelity(
    tune: Tune,
    eps: Episodes,
    model: decoder.Decoder,
    control: decoder.Decoder,
    centre: Array,
    train_targets: Array,
    train_masks: Array,
) -> dict[str, Any]:
    """CDZ-B at fixed IDs: every tune episode decoded from its own T0 code (pooled scope)."""
    identities = [tune.identities[e] for e in eps.ids]
    expected = list(range(len(eps.ids)))
    predictions = {
        "decoder": model.predict(eps.single).vectors,
        "shuffled_target_decoder": control.predict(eps.single).vectors,
        "mean_facet": np.broadcast_to(centre, eps.facets.shape).copy(),
        "t0_code_copy": np.repeat(eps.single[:, None, :], 3, axis=1),
    }
    out: dict[str, Any] = {"scope": "POOLED_ALL_TUNE_EPISODES", "episodes": len(eps.ids)}
    for name, predicted in predictions.items():
        nearest = metrics.nearest_events(predicted, eps.facets, eps.mask)
        out[name] = {
            "facet_error": metrics.facet_error(predicted, eps.facets, eps.mask),
            "centred_cosine": metrics.centred_cosine(predicted, eps.facets, eps.mask, centre),
            "distortion": metrics.identity_distortion(list(nearest), expected, identities),
            "hubs": metrics.hub_summary(list(nearest)),
            "effective_rank": metrics.decoded_rank(predicted),
        }
    own = out["decoder"]["distortion"]["any"]
    out["beats_controls"] = bool(
        own < out["mean_facet"]["distortion"]["any"]
        and own < out["shuffled_target_decoder"]["distortion"]["any"]
    )
    out["compression"] = {
        "t0_code_bytes": 384 * 4,
        "stored_facet_bytes": 3 * 384 * 4,
        "ratio_code_to_facets": 1 / 3,
    }
    out["train_mean_facets"] = int(train_masks.sum())
    return out


def _downstream(
    tune: Tune,
    eps: Episodes,
    stored: dict[str, reconstruction.StoredFacets],
    sources: dict[str, tuple[str, ...]],
    model: decoder.Decoder,
    control: decoder.Decoder,
    centre: Array,
    encoded: dict[float, Array],
) -> tuple[dict[str, Any], int, dict[str, dict[str, Any]], dict[str, Any]]:
    arms = ("R1_T0_DENSE", "C_decoder", "C_shuffled_target", "C_mean_facet", "C_oracle_exact")
    recalls: dict[tuple[float, str], dict[str, tuple[str, float]]] = defaultdict(dict)
    intrusions: dict[tuple[float, str], dict[str, tuple[str, float]]] = defaultdict(dict)
    fabricated = 0
    summary: dict[str, Any] = {}
    audit: dict[float, list[int]] = {f: [0, 0] for f in FRACTIONS}  # gold facets, wrong ones
    for fraction in FRACTIONS:
        for index, query in enumerate(tune.queries):
            if not query.applicable:
                continue
            code = encoded[fraction][index]
            base = base_ranking(code, eps, tune.memories)
            top: dict[str, list[str]] = {"R1_T0_DENSE": base[:LIMIT]}
            predicted = {
                "C_decoder": model.predict(code[None, :]).vectors[0],
                "C_shuffled_target": control.predict(code[None, :]).vectors[0],
                "C_mean_facet": centre,
            }
            for arm, vector in predicted.items():
                top[arm], dropped = _top(base, vector, stored, sources)
                fabricated += dropped if arm == "C_decoder" else 0
            for gold in sorted(query.relevant):  # the facet error audit needs the gold event
                wrong = reconstruction.facet_errors(predicted["C_decoder"], stored, gold)
                audit[fraction][0] += int(stored[gold].mask.sum())
                audit[fraction][1] += len(wrong)
            best: list[str] = base[:LIMIT]
            best_recall = slot_recall(best, query.relevant)
            for gold in sorted(query.relevant):  # the oracle control uses the gold facets
                found, _ = _top(base, eps.facets[eps.ids.index(gold)], stored, sources)
                if slot_recall(found, query.relevant) > best_recall:
                    best, best_recall = found, slot_recall(found, query.relevant)
            top["C_oracle_exact"] = best
            for arm in arms:
                recalls[(fraction, arm)][query.query_id] = (
                    query.cluster,
                    slot_recall(top[arm], query.relevant),
                )
                intrusions[(fraction, arm)][query.query_id] = (
                    query.cluster,
                    intrusion(top[arm], query.namespace, tune.namespaces),
                )
    contrasts: dict[str, dict[str, Any]] = {}
    for fraction in FRACTIONS:
        summary[str(fraction)] = {
            arm: {
                "slot_recall": float(np.mean([v for _, v in recalls[(fraction, arm)].values()])),
                "intrusion": float(np.mean([v for _, v in intrusions[(fraction, arm)].values()])),
                "queries": len(recalls[(fraction, arm)]),
            }
            for arm in arms
        }
        for arm in arms[1:]:
            contrasts[f"{arm}_minus_{BASELINE}@{fraction}"] = paired_difference(
                _values(recalls[(fraction, arm)]),
                _values(recalls[(fraction, BASELINE)]),
                seed=SEED,
                min_clusters=5,
            )
    harm = paired_difference(
        _values(intrusions[(DECISION_FRACTION, "C_decoder")]),
        _values(intrusions[(DECISION_FRACTION, BASELINE)]),
        seed=SEED,
        min_clusters=5,
    )
    harm["quantity"] = "CROSS_CLUSTER_INTRUSION_TOP10_C_MINUS_BASELINE"
    return (
        {
            "per_fraction": summary,
            "facet_error_audit": {
                str(f): {"gold_facets": a, "nearest_stored_facet_is_another_event": w}
                for f, (a, w) in audit.items()
            },
            "scope": "POOLED_ALL_TUNE_EPISODES_STRESS_NOT_RETRIEVAL",
        },
        (fabricated),
        contrasts,
        harm,
    )


def encoder(model_root: Path, scratch: Path) -> Callable[[Sequence[str]], Array]:
    """The pinned E5 query encoder through a throwaway engine, one text per call."""
    from norn.contracts.budgets import QueryBudget
    from norn.contracts.identity import Namespace
    from norn.embedding.feature_encoder import FeatureEncoder
    from norn.governance.access import HostIdentity
    from norn.integration.engine import Engine

    engine = Engine(
        scratch,
        HostIdentity(Namespace("tenant", "workspace", "local"), "operator"),
        create=True,
        model_root=model_root,
        enable_models=True,
    )

    def encode(texts: Sequence[str]) -> Array:
        rows = []
        for text in texts:
            budget = QueryBudget(600_000)
            rows.append(FeatureEncoder(engine, budget).texts((text,), query=True)[0])
        return np.stack(rows)

    encode.close = engine.close  # type: ignore[attr-defined]
    return encode


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import json
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, default=Path(".norn"))
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=EPOCHS)
    args = parser.parse_args(argv)
    require(not args.output.exists(), "REPORT_EXISTS")
    tune = load_tune(args.runs_root / TUNE_RUN)
    train = load_train(args.runs_root / TRAIN_RUN, frozenset(tune.identities))
    with tempfile.TemporaryDirectory(prefix="norn-cdz-") as scratch:
        encode = encoder(args.model_root, Path(scratch) / "store")
        try:
            report = study(train, tune, encode, epochs=args.epochs)
        finally:
            encode.close()  # type: ignore[attr-defined]
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["verdict"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
