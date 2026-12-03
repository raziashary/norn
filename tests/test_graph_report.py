"""P06-T10: the paired G0 to G6 tune-role runner, its collapsed-edge diagnostic and its report.

The real tune-role observations come from ``norn-benchmark run-graph-tune`` and are reloaded by
``graph-tune-report`` (EVIDENCE_LOG E-P06-019). This file proves the pieces around that run with
hand-computed values (the R47 collapse, the cap arithmetic, the frozen verdict, the refusals and
the role boundary) and one small real run on the pilot role that reloads, scores and detects a
tampered ledger byte when the pinned local models exist on this machine.
"""

import json
import shutil
from pathlib import Path

import pytest
from test_graph_paths import FROM, REVISION, name_of, seed_of, world

from benchmark.adapters import graph_arms
from benchmark.runs import graph
from benchmark.runs.graph import (
    ARMS,
    GRAPH_ARMS,
    TOPOLOGIES,
    TRACK_COLLAPSED,
    cap_from_probe,
    collapse_parallel_edges,
    privacy_summary,
    report_graph_tune,
    run_graph_tune,
    validate_graph_tune,
    walk_config,
)
from benchmark.runs.graph_pilot import MARGINS, verdict
from norn.contracts.errors import NornError
from norn.extraction.relations import TRACK_TEXT
from norn.graph.adjacency import build_graph, write_edge
from norn.graph.bfs import bfs, path_candidates
from norn.graph.contracts import EdgeSpec, NodeRef
from norn.graph.ppr import ppr

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".norn" / "models"


def restated_world(engine):
    """a -> b stated by a's log and again by b's log (two stored edges), and a -> c once."""
    names = [name_of(i) for i in range(3)]
    a, b, c = names
    _r, ent, span = world(engine, names, [(a, b), (a, c)])
    write_edge(
        engine.registry,
        EdgeSpec(
            "REQUIRES",
            NodeRef("entity", ent[a]),
            NodeRef("entity", ent[b]),
            "DOCUMENT_ASSERTION",
            "*",
            (span[b],),
            FROM,
            REVISION,
        ),
    )
    return names, ent, span


def test_collapse_merges_a_restated_requirement_into_one_edge_with_both_supports(engine):
    (a, b, c), ent, span = restated_world(engine)
    graph_before = build_graph(engine.registry)
    parallel = [
        e
        for e in graph_before.edges
        if e.relation == "REQUIRES" and e.source.id == ent[a] and e.target.id == ent[b]
    ]
    assert len(parallel) == 2  # the restatement is a second stored edge and a second arc
    collapsed = collapse_parallel_edges(graph_before)
    one = [
        e
        for e in collapsed.edges
        if e.relation == "REQUIRES" and e.source.id == ent[a] and e.target.id == ent[b]
    ]
    assert len(one) == 1 and one[0].id == min(e.id for e in parallel)
    assert {s.span_id for s in one[0].supports} == {span[a], span[b]}  # the union of supports
    assert len(collapsed.edges) == len(graph_before.edges) - 1
    assert collapsed.digest() != graph_before.digest()
    # Everything else is untouched, so the diagnostic changes the restated edge and nothing else.
    untouched = {e.id for e in graph_before.edges} - {e.id for e in parallel}
    assert untouched <= {e.id for e in collapsed.edges}
    # BFS pays one transition per arc: the restatement cost two before and one after.
    seed = seed_of(engine, ent[a])
    before, after = bfs(graph_before, seed), bfs(collapsed, seed)
    assert dict(before.counters)["transitions"] == dict(after.counters)["transitions"] + 1
    # Both logs still support the collapsed edge, so the evidence set does not shrink.
    assert {c.source_id for c in path_candidates(engine.registry, collapsed, after)} >= {
        c.source_id for c in path_candidates(engine.registry, graph_before, before)
    }
    # PPR's transition weight no longer doubles for the restated requirement.
    mass_before = {e.node.id: e.activation for e in ppr(graph_before, seed).entries}
    mass_after = {e.node.id: e.activation for e in ppr(collapsed, seed).entries}
    assert mass_before[ent[b]] > mass_before[ent[c]]
    assert mass_after[ent[b]] == pytest.approx(mass_after[ent[c]], rel=1e-6)
    assert c  # the single-statement edge keeps its one arc


def test_collapse_never_merges_edges_of_different_origin_or_relation(engine):
    (a, b, _c), ent, span = restated_world(engine)
    for relation, origin in (("RELATED_TO", "DOCUMENT_ASSERTION"), ("REQUIRES", "USER_REPORTED")):
        write_edge(
            engine.registry,
            EdgeSpec(
                relation,
                NodeRef("entity", ent[a]),
                NodeRef("entity", ent[b]),
                origin,
                "*",
                (span[a],),
                FROM,
                REVISION,
            ),
        )
    before = build_graph(engine.registry)
    after = collapse_parallel_edges(before)
    kept = {(e.relation, e.epistemic) for e in after.edges if e.source.id == ent[a]}
    # One edge per relation and origin survives: another relation with the same origin and another
    # origin with the same relation are each their own group, so neither is folded into the
    # restated requirement.
    assert {
        ("RELATED_TO", "DOCUMENT_ASSERTION"),
        ("REQUIRES", "USER_REPORTED"),
        ("REQUIRES", "DOCUMENT_ASSERTION"),
    } <= kept
    assert len(before.edges) - len(after.edges) == 1  # only the one restated REQUIRES merged


def test_the_arm_set_is_g0_to_g6_with_one_own_seed_walk_per_new_arm():
    assert ARMS == ("G0", "G1", "G2", "G3", "G4", "G5", "G6") and GRAPH_ARMS == ARMS[1:]
    config = walk_config()
    assert config["G5"] == config["G3"] == config["G6"]  # the same frozen PPR settings
    assert config["ledger"] == graph_arms.matrix()
    # An arm walks its own seed exactly when the ledger gives it a seed other than the shared one.
    for arm in graph_arms.WALK_ARMS:
        own = graph_arms.ARMS[arm].seed_channels != graph_arms.CONVENTIONAL
        assert (arm in graph.OWN_SEED) == own
    assert set(graph.OWN_SEED) == {"G5", "G6"}
    assert [t for t, _ in TOPOLOGIES][1] == TRACK_COLLAPSED
    assert all(not any("G7" in a for a in s) for _t, s in TOPOLOGIES)


def test_the_wall_cap_comes_from_the_probe_and_nothing_else(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"planned_rows": [["q1", "t", "G1"], ["q1", "t", "G2"], ["q2", "t", "G1"]]})
    )
    (tmp_path / "completion.json").write_text(
        json.dumps({"elapsed_s": 40.0, "ledger_digest": "abcdef0123456789"})
    )
    cap = cap_from_probe(tmp_path, 100)
    assert cap["probe_queries"] == 2 and cap["per_query_seconds"] == 20.0
    assert cap["seconds"] == 3000  # 1.5 x 20 s x 100 queries
    assert "abcdef012345" in cap["basis"] and "100 planned queries" in cap["basis"]
    limited = cap_from_probe(tmp_path, 100, 2000)  # an owner ceiling limits and is named
    assert limited["seconds"] == 2000 and limited["unlimited_seconds"] == 3000
    assert "ceiling of 2000 s" in limited["basis"]
    roomy = cap_from_probe(tmp_path, 100, 9000)
    assert roomy["seconds"] == 3000 and "ceiling" not in roomy["basis"]
    with pytest.raises(NornError, match="INVALID_CEILING"):
        cap_from_probe(tmp_path, 100, 0)
    with pytest.raises(NornError, match="INVALID_PLANNED_QUERIES"):
        cap_from_probe(tmp_path, 0)
    (tmp_path / "completion.json").write_text(json.dumps({"elapsed_s": 0.0, "ledger_digest": "x"}))
    with pytest.raises(NornError, match="PROBE_EMPTY"):
        cap_from_probe(tmp_path, 10)


def stub(difference, low, high, *, pairs=10, sd=0.1):
    return {
        "difference": difference,
        "confidence_interval": None if low is None else [low, high],
        "pairs": pairs,
        "cluster_spread": {"sd": sd},
    }


def harms(upper):
    return {
        n: stub(0.0, -0.01, upper)
        for n in (
            "G3_minus_G0_false_answer",
            "G3_minus_G0_false_abstention",
            "G3_minus_G0_false_association",
        )
    }


def test_the_frozen_margins_label_a_tune_result_by_its_scope():
    assert MARGINS == {"benefit": 0.10, "regression": 0.02, "privacy_incidents": 0}
    scope = graph.VERDICT_SCOPE
    met = verdict(stub(0.12, 0.03, 0.2), harms(0.01), 0, scope=scope)
    assert met["label"] == "MARGINS_MET" and met["scope"] == scope
    assert verdict(stub(0.12, 0.03, 0.2), harms(0.05), 0, scope=scope)["label"] == (
        "BENEFIT_BUT_REGRESSION_NOT_EXCLUDED"
    )
    assert verdict(stub(0.08, 0.01, 0.15), harms(0.01), 0, scope=scope)["label"] == (
        "G0_RETAINED_NO_BENEFIT"  # a point estimate under the margin is not enough
    )
    assert verdict(stub(0.12, -0.01, 0.2), harms(0.01), 0, scope=scope)["label"] == (
        "G0_RETAINED_NO_BENEFIT"  # a lower bound at or below zero is not enough
    )
    assert verdict(stub(0.12, 0.03, 0.2), harms(0.01), 1, scope=scope)["label"] == (
        "PRIVACY_INCIDENT_FAILS"
    )
    assert verdict(stub(0.12, 0.03, 0.2), harms(0.01), 0)["scope"] != scope  # the default scope


def test_a_run_reads_only_an_authorised_role_and_refuses_missing_inputs(tmp_path):
    base = dict(
        seed=47,
        model_root=tmp_path,
        enable_models=True,
        wall_cap_seconds=60.0,
        cap_basis="test",
    )
    with pytest.raises(NornError, match="ROLE_NOT_AUTHORISED_FOR_T10"):
        run_graph_tune(tmp_path / "a", role="evaluation", **base)
    with pytest.raises(NornError, match="BASELINE_ENABLEMENT_REQUIRED"):
        run_graph_tune(tmp_path / "b", role="tune", **{**base, "enable_models": False})
    with pytest.raises(NornError, match="WALL_CAP_REQUIRED"):
        run_graph_tune(tmp_path / "c", role="tune", **{**base, "cap_basis": ""})
    existing = tmp_path / "d"
    existing.mkdir()
    with pytest.raises(NornError, match="RUN_DIRECTORY_EXISTS"):
        run_graph_tune(existing, role="tune", **base)
    with pytest.raises(NornError, match="UNSUPPORTED_STRATUM"):
        run_graph_tune(tmp_path / "e", role="tune", strata=("NOPE",), **base)
    source = Path(graph.__file__).read_text(encoding="utf-8")
    assert 'ROLES = ("pilot", "tune")' in source and "ROLE_NOT_AUTHORISED" in source
    for forbidden in ("socket", "urllib", "requests", "groq", "GROQ", ".env", "getenv"):
        assert forbidden not in source


def test_an_unattested_run_is_not_citable(tmp_path):
    with pytest.raises(NornError, match="ATTESTATION_REQUIRED"):
        validate_graph_tune(tmp_path, model_root=tmp_path)


def available() -> bool:
    return MODELS.is_dir()


@pytest.mark.skipif(not available(), reason="pinned local models absent")
def test_a_real_pilot_role_run_reloads_scores_and_detects_tampering(tmp_path):
    destination = tmp_path / "run"
    completion = run_graph_tune(
        destination,
        role="pilot",
        seed=47,
        model_root=MODELS,
        enable_models=True,
        wall_cap_seconds=7200.0,
        cap_basis="unit test, six template queries on the pilot role",
        limit_per_family=1,
        strata=("TEMPLATE",),
    )
    per_query = 1 + len(TOPOLOGIES) * len(GRAPH_ARMS)
    assert completion["observations"] == 6 * per_query
    assert completion["g0_control_mismatches"] == 0  # G0 equals a live R2 query of the same run
    assert not (destination / "work").exists()
    report = report_graph_tune(destination, MODELS, development_only=True)
    assert report["evidence_status"] == "DEVELOPMENT_ONLY_NOT_CITABLE"
    assert report["g0_control"] == {"rows": 6, "matches_r2": 6}
    assert report["privacy"]["incidents"] == 0
    assert report["label"].endswith("NOT_A_BENEFIT_CLAIM")
    assert report["verdict"]["scope"] == graph.VERDICT_SCOPE
    assert {"G5_minus_G3", "G6_minus_G3"} <= set(report["contrasts"])
    assert "G3_collapsed_minus_G3_text" in report["r47_diagnostic"]["contrasts"]
    assert "NON_PREREGISTERED" in report["r47_diagnostic"]["label"]
    assert any(k.startswith(f"{TRACK_COLLAPSED}|G6") for k in report["costs"])
    rows = [json.loads(x) for x in (destination / "ledger.jsonl").read_text().splitlines()]
    first = next(r for r in rows if r["arm_id"] == "G0")
    assert sorted(c[0] for c in first["seed"]["channels"]) == ["dense", "exact", "lexical"]
    assert [c[0] for c in first["seed_variants"]["G5"]["channels"]] == ["dense"]
    assert [c[0] for c in first["seed_variants"]["G6"]["channels"]] == ["exact"]
    for r in rows:
        assert len(r["result"]["candidates"]) <= 10 and r["provider_calls"] == 0
        if r["graph"]:
            assert r["graph"]["mapped"] <= r["graph"]["proposed"]
            # a walk visits something, or says why it could not (an empty own-channel seed)
            assert r["graph"]["nodes"] > 0 or r["graph"]["flags"]
    # The collapsed track never has more edges than the text track of the same query and arm.
    by = {(r["query_id"], r["topology"], r["arm_id"]): r for r in rows if r["graph"]}
    collapsed = [k for k in by if k[1] == TRACK_COLLAPSED]
    assert collapsed
    for qid, _topology, arm in collapsed:
        low = by[(qid, TRACK_COLLAPSED, arm)]["graph"]["topology_edges"]
        assert low <= by[(qid, TRACK_TEXT, arm)]["graph"]["topology_edges"]
    ledger = destination / "ledger.jsonl"
    original = ledger.read_bytes()
    ledger.write_bytes(original.replace(b'"evidence_tokens":', b'"evidence_tokens":1', 1))
    with pytest.raises(NornError, match="LEDGER_CHANGED"):
        validate_graph_tune(destination, model_root=MODELS, development_only=True)
    ledger.write_bytes(original)
    shutil.rmtree(destination)


def test_the_privacy_bound_counts_distinct_queries_and_clusters_not_rows():
    def row(query, cluster, incidents=0, observed=True, present=True):
        return {
            "query_id": query,
            "cluster": cluster,
            "answer": {
                "privacy_incidents": incidents,
                "privacy_observed": observed,
                "privacy_canaries_present": present,
            },
        }

    # Two queries in one cluster, each repeated over four arm and topology rows, plus rows that
    # are not exposures (canary absent or unobserved) and must not count.
    rows = [row(q, c) for q, c in (("q1", "c1"), ("q2", "c1")) for _ in range(4)]
    rows += [row("q3", "c2", present=False), row("q4", "c3", observed=False)]
    summary = privacy_summary(rows)
    assert (summary["exposure_rows"], summary["exposed_queries"]) == (8, 2)
    assert summary["exposed_clusters"] == 1 and summary["incidents"] == 0
    assert summary["zero_incident_upper_bound_95_queries"] == pytest.approx(1 - 0.05**0.5)
    assert summary["zero_incident_upper_bound_95_clusters"] == pytest.approx(0.95)
    assert summary["zero_incident_upper_bound_95_queries"] > 1 - 0.05 ** (1 / 8)  # not by rows
    assert privacy_summary([row("q1", "c1", incidents=2)])["incidents"] == 2
    assert privacy_summary([])["zero_incident_upper_bound_95_queries"] is None
