"""P07-T04: fidelity metrics are hand-checked, the study is ordered and its verdict follows the
frozen rule; the loaders refuse a changed artifact."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from benchmark.metrics import decoder as metrics
from benchmark.runs import cdz
from norn.contracts.errors import NornError
from norn.embedding import decoder as dec

ROOT = Path(__file__).resolve().parents[1]
TRAIN_ROOT, TUNE_ROOT = ROOT / ".norn" / cdz.TRAIN_RUN, ROOT / ".norn" / cdz.TUNE_RUN


def axis(i, d=384):
    v = np.zeros(d)
    v[i] = 1.0
    return v


def test_facet_error_is_hand_computed_per_facet_over_applicable_examples():
    target = np.stack(
        [np.stack([axis(0), axis(1), axis(2)]), np.stack([axis(3), axis(4), axis(5)])]
    )
    mask = np.array([[1.0, 1.0, 0.0], [1.0, 0.0, 0.0]])
    prediction = target.copy()
    prediction[1, 0] = axis(0)  # wrong direction for the second example's first facet
    out = metrics.facet_error(prediction, target, mask)
    assert out["cosine"] == [pytest.approx(0.5), pytest.approx(1.0), None]
    assert out["mse"] == [pytest.approx(1.0), pytest.approx(0.0), None]  # (0 + 2) / 2 for facet 0
    assert out["applicable"] == [2, 1, 0]


def test_low_error_cannot_hide_the_wrong_entity_time_or_quantity():
    identities = [
        metrics.Identity("Sari", "2026-10-20", "7", "e0"),
        metrics.Identity("Sari", "2026-10-21", "7", "e1"),  # same entity and quantity, other time
        metrics.Identity("Budi", "2026-10-20", "9", "e2"),
    ]
    out = metrics.identity_distortion([0, 0, 1, 2], [0, 1, 1, 0], identities)
    assert out["examples"] == 4
    assert out["time"] == pytest.approx(1 / 4) and out["entity"] == pytest.approx(1 / 4)
    assert out["quantity"] == pytest.approx(1 / 4) and out["source"] == pytest.approx(2 / 4)
    assert out["any"] == pytest.approx(2 / 4)
    exact = metrics.identity_distortion([0, 1, 2], [0, 1, 2], identities)
    assert exact["any"] == 0.0 and exact["source"] == 0.0  # the control: no distortion


def test_nearest_events_hubs_and_the_centred_control():
    stored = np.stack([np.stack([axis(i), axis(10 + i), axis(20 + i)]) for i in range(4)])
    mask = np.ones((4, 3))
    prediction = np.stack([stored[2], stored[2], stored[0]])
    nearest = metrics.nearest_events(prediction, stored, mask)
    assert list(nearest) == [2, 2, 0]
    hubs = metrics.hub_summary(list(nearest))
    assert hubs["distinct_events"] == 2 and hubs["top_event_share"] == pytest.approx(2 / 3)
    # A predictor of the shared mean is perfect before centring and uninformative after it.
    mean = metrics.mean_facets(stored, mask)
    flat = np.broadcast_to(mean, stored.shape).copy()
    plain = metrics.facet_error(flat, stored, mask)["cosine"]
    assert all(c is not None and c > 0.4 for c in plain)
    centred = metrics.centred_cosine(flat, stored, mask, mean)
    assert all(c is None or abs(c) < 1e-9 for c in centred)
    assert metrics.decoded_rank(np.stack([np.stack([axis(i)] * 3) for i in range(5)])) > 3.0


def test_degradation_is_deterministic_and_never_empties_a_cue():
    text = "Find the observed parking location for actor Sari at event date"
    once = cdz.degrade(text, 0.5, 11)
    assert once == cdz.degrade(text, 0.5, 11) and once != cdz.degrade(text, 0.5, 12)
    assert len(once.split()) == 5 and set(once.split()) <= set(text.split())
    assert cdz.degrade(text, 0.0, 11) == text and cdz.degrade("one", 0.75, 11) == "one"
    assert len(cdz.degrade("a b", 0.75, 11).split()) == 1
    with pytest.raises(NornError, match="DEGRADE_FRACTION"):
        cdz.degrade(text, 1.0, 11)


def interval(difference, low, high):
    return {"difference": difference, "confidence_interval": [low, high]}


def test_the_verdict_follows_the_frozen_rule():
    name = cdz._name(cdz.DECISION_FRACTION)
    ok = dec.eligibility(5, 0.01, 10)
    fid = {"beats_controls": True}
    harm = {"confidence_interval": [-0.05, 0.01]}
    met = cdz.verdict({name: interval(0.08, 0.02, 0.14)}, harm, fid, ok, 0)
    assert met["label"] == "C_MARGINS_MET"
    # Each leg of the rule can fail on its own, and a failed benefit retains CDZ-A.
    assert cdz.verdict({name: interval(0.08, -0.01, 0.17)}, harm, fid, ok, 0)["label"] == (
        "CDZ_A_RETAINED_NO_BENEFIT"
    )
    assert cdz.verdict({name: interval(0.04, 0.01, 0.07)}, harm, fid, ok, 0)["label"] == (
        "CDZ_A_RETAINED_NO_BENEFIT"
    )
    benefit = {name: interval(0.08, 0.02, 0.14)}
    for harm_case, fidelity, fabricated in (
        ({"confidence_interval": [-0.05, 0.03]}, fid, 0),
        (harm, {"beats_controls": False}, 0),
        (harm, fid, 1),
        ({"confidence_interval": None}, fid, 0),
    ):
        label = cdz.verdict(benefit, harm_case, fidelity, ok, fabricated)["label"]
        assert label == "C_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED"
    out = cdz.verdict({}, {}, {}, dec.eligibility(1, 0.01, 10), 0)
    assert out["label"] == "B_NOT_ELIGIBLE" and out["reason"] == "NO_HEADROOM"
    assert set(cdz.LABELS) >= {met["label"], out["label"]}


# ---- a synthetic world to run the whole ordered study without the real captures ---------------

VOCAB = 300


def word_vector(word):
    seed = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4])
    v = np.random.default_rng(seed).normal(size=384)
    return v / np.linalg.norm(v)


def encode(texts):
    out = []
    for text in texts:
        v = sum(word_vector(w) for w in text.split())
        out.append(v / np.linalg.norm(v))
    return np.stack(out)


def memory(event, episode, words):
    context, semantic = " ".join(words[:4]), " ".join(words)
    facets = np.zeros((3, 384))
    facets[0], facets[1] = encode([context])[0], encode([semantic])[0]
    return cdz.Memory(event, episode, encode([semantic])[0], facets, np.array([1.0, 1.0, 0.0]))


def episode_words(rng):
    return [f"w{i}" for i in rng.choice(VOCAB, size=8, replace=False)]


def world(clusters, seed):
    rng = np.random.default_rng(seed)
    memories, spec = [], []
    for c in range(clusters):
        for e in range(3):
            words = episode_words(rng)
            episode = f"ep{seed}_{c}_{e}"
            for copy in range(2):
                memories.append(memory(f"{episode}#{copy}", episode, words))
            spec.append((c, episode, words))
    return memories, spec


def synthetic(applicable=True):
    memories, spec = world(3 * 8, 1)
    index = {m.episode: i for i, m in enumerate(memories) if m.event.endswith("#0")}
    queries = []
    for _c, episode, words in spec:
        text = " ".join(words[:4])
        queries.append(
            cdz.TrainQuery(text, encode([text])[0], (index[episode], index[episode] + 1))
        )
    train = cdz.Train(tuple(memories), tuple(queries), "00" * 32)
    tmem, tspec = world(8, 2)
    identities, sources, namespaces, tq = {}, {}, {}, []
    noise = np.random.default_rng(5)
    for number, (c, episode, words) in enumerate(tspec):
        identities[episode] = metrics.Identity(f"entity{c}", f"t{number}", f"q{number}", episode)
        sources[episode] = (f"source_{episode}",)
        namespaces[episode] = f"ns{c}"
        text = " ".join([*words[:2], *[f"w{i}" for i in noise.choice(VOCAB, size=14)]])
        tq.append(
            cdz.TuneQuery(
                f"query_{number}",
                f"cluster{c}",
                f"ns{c}",
                "en",
                text,
                encode([text])[0],
                frozenset({episode}),
                applicable,
            )
        )
    return train, cdz.Tune(tuple(tmem), tuple(tq), identities, sources, namespaces, "11" * 32)


def test_the_study_orders_headroom_then_eligibility_then_training_then_the_comparison():
    train, tune = synthetic()
    report = cdz.study(train, tune, encode, epochs=6)
    assert report["status"] == cdz.STATUS and list(report)[:3] == [
        "status",
        "headroom",
        "eligibility",
    ]
    assert report["headroom"]["label"] == "ORACLE_COUNT_USES_GOLD"
    assert report["eligibility"]["cap_seconds"] == pytest.approx(
        1.5 * report["eligibility"]["probe_seconds_per_epoch"] * 6
    )
    assert report["eligibility"]["disposition"] == "ELIGIBLE"  # the noisy cues leave headroom
    assert report["headroom"]["clusters_with_headroom"] >= dec.MIN_HEADROOM_CLUSTERS
    assert report["training"]["epochs"] == 6
    for arm in ("R1_T0_DENSE", "C_decoder", "C_shuffled_target", "C_mean_facet", "C_oracle_exact"):
        assert arm in report["downstream"]["per_fraction"]["0.5"]
    adjusted = report["contrasts"][cdz._name(0.5)]
    assert "multiplicity" in adjusted and adjusted["multiplicity"]["family_size"] == 2
    assert "multiplicity" not in report["contrasts"][f"C_oracle_exact_minus_{cdz.BASELINE}@0.5"]
    assert report["verdict"]["label"] in cdz.LABELS
    assert report["verdict"]["fabricated_citations"] == 0
    # The oracle control (exact gold facets) is an upper bound over the baseline here.
    rows = report["downstream"]["per_fraction"]["0.5"]
    assert rows["C_oracle_exact"]["slot_recall"] >= rows["R1_T0_DENSE"]["slot_recall"]


def test_without_applicable_queries_there_is_no_headroom_and_nothing_is_trained():
    train, tune = synthetic(applicable=False)
    report = cdz.study(train, tune, encode, epochs=6)
    assert report["headroom"]["clusters_with_headroom"] == 0
    assert report["eligibility"]["disposition"] == dec.NOT_ELIGIBLE
    assert report["eligibility"]["reason"] == "NO_HEADROOM"
    assert "training" not in report and report["verdict"]["label"] == "B_NOT_ELIGIBLE"


def test_a_decoder_learns_identity_and_beats_the_mean_facet_and_shuffled_controls():
    train, tune = synthetic()
    eps = cdz.episodes_of(tune.memories)
    codes, targets, masks = cdz.training_examples(train, encode, seed=11)
    decision = dec.eligibility(5, 5.0, 40)
    model, _ = dec.train(codes, targets, masks, decision, seed=11, learning_rate=0.02)
    shuffled = np.random.default_rng(11).permutation(len(targets))
    control, _ = dec.train(
        codes, targets[shuffled], masks[shuffled], decision, seed=11, learning_rate=0.02
    )
    centre = metrics.mean_facets(targets, masks)
    out = cdz._fidelity(tune, eps, model, control, centre, targets, masks)
    assert out["decoder"]["distortion"]["any"] < out["mean_facet"]["distortion"]["any"]
    assert out["decoder"]["distortion"]["any"] < out["shuffled_target_decoder"]["distortion"]["any"]
    assert out["beats_controls"] is True and out["compression"]["stored_facet_bytes"] == 4608


def test_the_loader_refuses_a_changed_or_missing_artifact(tmp_path):
    (tmp_path / "captures" / "train").mkdir(parents=True)
    artifact = tmp_path / "captures" / "train" / "q.json"
    artifact.write_text("{}", encoding="utf-8")
    from benchmark.runs.manifest import file_digest

    good = {"artifacts": {"captures/train/q.json": file_digest(artifact)}}
    (tmp_path / "manifest.json").write_text(json.dumps(good), encoding="utf-8")
    assert cdz._verified(tmp_path, ("captures/train/",))["names"] == ["captures/train/q.json"]
    artifact.write_text('{"changed": true}', encoding="utf-8")
    with pytest.raises(NornError, match="CDZ_ARTIFACT_CHANGED"):
        cdz._verified(tmp_path, ("captures/train/",))
    with pytest.raises(NornError, match="CDZ_ARTIFACTS_MISSING"):
        cdz._verified(tmp_path, ("published/train/",))


@pytest.mark.skipif(
    not (TRAIN_ROOT / "manifest.json").exists() or not (TUNE_ROOT / "manifest.json").exists(),
    reason="the P05 development runs are absent",
)
def test_the_real_development_captures_load_with_the_expected_scale():
    train, tune = cdz.load_train(TRAIN_ROOT), cdz.load_tune(TUNE_ROOT)
    assert len(train.memories) > 100 and len(train.queries) > 50
    assert len(tune.memories) == 301 and len(tune.queries) == 138
    assert (
        len({q.cluster for q in tune.queries}) == 14
        and sum(q.applicable for q in tune.queries) == 51
    )
    assert set(tune.sources) >= {m.episode for m in tune.memories}
    assert all(
        e in tune.namespaces and e in tune.identities for e in {m.episode for m in tune.memories}
    )


def test_a_train_memory_whose_event_the_tune_role_holds_is_dropped_and_counted(tmp_path):
    from benchmark.runs.manifest import file_digest

    def memory(source):
        return {
            "source_ids": [source],
            "single": [0.1] * 384,
            "facets": [[0.1] * 384] * 3,
            "mask": [1.0] * 3,
        }

    files = {
        "captures/train/q.json": {"memories": [memory("s1"), memory("s2")], "query": [0.1] * 384},
        "published/train/q.json": {
            "sources": [
                {"source_id": "s1", "event_id": "shared"},
                {"source_id": "s2", "event_id": "own"},
            ],
            "query": {"text": "synthetic"},
        },
        "pairs.json": {
            "pairs": {"pairs": [{"query_id": "q", "ambiguous": False, "positives": ["s1", "s2"]}]}
        },
    }
    for name, body in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body), encoding="utf-8")
    listed = {name: file_digest(tmp_path / name) for name in files}
    (tmp_path / "manifest.json").write_text(json.dumps({"artifacts": listed}), encoding="utf-8")
    everything = cdz.load_train(tmp_path)
    assert len(everything.memories) == 2 and everything.excluded == 0
    assert everything.queries[0].positives == (0, 1)
    kept = cdz.load_train(tmp_path, frozenset({"shared"}))
    assert [m.episode for m in kept.memories] == ["own"] and kept.excluded == 1
    assert kept.queries[0].positives == (0,)
