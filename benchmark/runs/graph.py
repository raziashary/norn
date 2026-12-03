"""Paired graph arms G0 to G6 on the tune role (P06-T10, development only).

Every arm shares the corpus, the 60-candidate pool, the RRF merge, the 10-source and token limits
and the evidence packaging of G0 (the R2 recipe). G1 to G4 walk one conventional seed; G5 walks the
dense channel's seed and G6 the exact channel's seed with G3's frozen PPR, so the seed channels are
the only difference from G3. Each walking arm sees the same text-derived topology; the read-back
control and the oracle upper bound (template stratum only) are not arms, and a labelled R47
diagnostic re-walks the text graph with parallel edges collapsed into one.

The run reads the named role only (pilot for a smoke, tune for the study), prepares its own stores
with the baseline preparation of T20, and makes no network or provider call. Frozen margins and
the verdict function are the T21 ones; no setting is tuned on any result here, and a number in the
report is a development measurement, not a benefit claim.
"""

import math
import os
import shutil
import time
from collections import defaultdict
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import Any

from benchmark.adapters import graph_arms
from benchmark.adapters.baseline import Baseline, host, interpret, prepare
from benchmark.adapters.common import validate_result
from benchmark.adapters.contracts import PublicInput
from benchmark.fixtures.multihop import FAMILIES, PRIMARY, MultiHopCase
from benchmark.fixtures.noisy_render import STRATUM, require_labelled
from benchmark.fixtures.partitions import authorize_partition
from benchmark.fixtures.publication import publish
from benchmark.fixtures.scenarios import gold_payload
from benchmark.runs import graph_pilot as pilot
from benchmark.runs.graph_extraction import TRACK_GOLD, gold_edges, write_gold_diagnostic
from benchmark.runs.manifest import code_digest, file_digest, hardware, load, write_once
from benchmark.runs.multihop_run import STRATA, cases_for
from benchmark.runs.runner import arm_spec
from benchmark.statistics.calibration import zero_incident_bound
from benchmark.statistics.paired import adjust_family
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import require
from norn.contracts.identity import canonical, digest
from norn.embedding.assets import METHODS, MODELS
from norn.extraction.relations import REVISIONS, TRACK_READBACK, TRACK_TEXT, extract_relations
from norn.graph.adjacency import Graph, build_graph
from norn.graph.seeds import CONVENTIONAL, Seed
from norn.integration.engine import Engine
from norn.retrieval.rerank import EvidenceTokenizer
from norn.retrieval.seed_channels import build_seed

RUN_KIND = "GRAPH_TUNE_DEVELOPMENT"
ROLES = ("pilot", "tune")  # the pilot role is for the smoke test; the study reads the tune role
GRAPH_ARMS = graph_arms.WALK_ARMS
ARMS = ("G0", *GRAPH_ARMS)
OWN_SEED = ("G5", "G6")
TRACK_COLLAPSED = "TEXT_COLLAPSED_R47"
TOPOLOGIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (TRACK_TEXT, STRATA),
    (TRACK_COLLAPSED, STRATA),
    (TRACK_READBACK, ("TEMPLATE",)),
    (TRACK_GOLD, ("TEMPLATE",)),
)
LABEL = "DEVELOPMENT_TUNE_ROLE; NOT_A_CONFIRMATORY_RESULT; NOT_A_BENEFIT_CLAIM"
VERDICT_SCOPE = "DEVELOPMENT_EXPLORATORY_P06_M2_TUNE"
CAP_MARGIN = 1.5
NO_TOPOLOGY = pilot.NO_TOPOLOGY
DIAGNOSTIC = "NON_PREREGISTERED_R47_DIAGNOSTIC; frozen G1_to_G4_results_unchanged"


def walk_config() -> dict[str, Any]:
    """The walk settings in force (the frozen T04 to T06 defaults, untuned) and the arm ledger."""
    base = pilot.walk_config()
    return {
        **base,
        "G5": dict(base["G3"]),
        "G6": dict(base["G3"]),
        "ledger": graph_arms.matrix(),
    }


def collapse_parallel_edges(graph: Graph) -> Graph:
    """One edge per relation, endpoints and origin, carrying the union of the supports (R47).

    A requirement stated by two sources is two stored edges and two arcs today, so PPR transition
    weight and BFS transition counts double for restated requirements. The collapsed view keeps the
    lowest-id edge of each group and gives it every support, so evidence multiplicity no longer
    changes a walk's structure. Origins are never merged: a different origin is a different group.
    A diagnostic only: nothing in the runtime store changes."""
    groups: dict[tuple[Any, ...], list[Any]] = defaultdict(list)
    for edge in sorted(graph.edges, key=lambda e: e.id):
        key = (
            (edge.relation, edge.source, edge.target, edge.epistemic, edge.status)
            if edge.stored
            else (edge.id,)
        )
        groups[key].append(edge)
    kept: dict[str, Any] = {}
    merged_away: set[str] = set()
    for members in groups.values():
        first = members[0]
        supports = sorted({s for m in members for s in m.supports}, key=lambda s: s.span_id)
        kept[first.id] = replace(first, supports=tuple(supports)) if len(members) > 1 else first
        merged_away.update(m.id for m in members[1:])
    edges = tuple(kept[e.id] for e in graph.edges if e.id in kept)
    arcs = {
        node: tuple(a for a in found if a.edge_id not in merged_away)
        for node, found in graph.arcs.items()
    }
    return Graph(
        graph.snapshot,
        graph.nodes,
        edges,
        arcs,
        graph.invalid_edges,
        {e.id: e for e in edges},
    )


def seeds_for(engine: Engine, request: Any) -> dict[str, Seed]:
    """The shared conventional seed (G1 to G4) and each own-channel seed (G5, G6), one query."""
    seeds = {"shared": build_seed(engine, request, CONVENTIONAL)}
    for arm in OWN_SEED:
        seeds[arm] = graph_arms.seed_for(engine, request, arm)
    return seeds


def topology_walks(
    store: Path,
    public: PublicInput,
    case: MultiHopCase,
    track: str,
    atom_of: dict[str, str],
    seeds: dict[str, Seed],
) -> dict[str, Any]:
    """Derive one topology in a throw-away store copy and walk it with every arm's own seed."""
    tick = time.perf_counter_ns()
    with Engine(store, host(public)) as engine:
        extra: dict[str, Any]
        if track == TRACK_GOLD:
            ids = {s.source_id for s in public.sources}
            edges, _unpublished = gold_edges(case, ids)
            extra = write_gold_diagnostic(engine, edges, atom_of)
        else:
            report = extract_relations(
                engine.registry, TRACK_TEXT if track == TRACK_COLLAPSED else track
            )
            extra = {"requires": report.requires, "hypotheses": report.hypotheses}
        graph = build_graph(engine.registry)
        extra["edges_before_collapse"] = len(graph.edges)
        if track == TRACK_COLLAPSED:
            graph = collapse_parallel_edges(graph)
        topology_ns = time.perf_counter_ns() - tick
        budget = QueryBudget(120_000, Event())
        with budget.sqlite_guard(engine.db.connection):
            arms = {
                arm: graph_arms.walk(
                    arm,
                    engine.registry,
                    graph,
                    seeds[arm if arm in OWN_SEED else "shared"],
                    budget.checkpoint,
                )
                for arm in GRAPH_ARMS
            }
    return {
        "track": track,
        "topology_ns": topology_ns,
        "extraction": extra,
        "edges": len(graph.edges),
        "graph_digest": graph.digest(),
        "arms": arms,
    }


def cap_from_probe(
    probe_root: Path, planned_queries: int, ceiling_seconds: int | None = None
) -> dict[str, Any]:
    """The wall cap of a full run from a completed probe run: margin times seconds per query.

    The probe is a smaller run of the same code on the same machine; its completion record holds
    the end to end seconds (preparation included), so the cap covers the whole run. The basis is
    written to the run's manifest, so the cap is never chosen after seeing the study's results.
    An owner ceiling (the most one run may use) limits the cap and is named in the basis."""
    require(planned_queries > 0, "INVALID_PLANNED_QUERIES")
    completion = load(probe_root / "completion.json")
    manifest = load(probe_root / "manifest.json")
    queries = len({row[0] for row in manifest["planned_rows"]})
    require(queries > 0 and completion["elapsed_s"] > 0, "PROBE_EMPTY")
    per_query = completion["elapsed_s"] / queries
    margin_seconds = math.ceil(CAP_MARGIN * per_query * planned_queries)
    require(ceiling_seconds is None or ceiling_seconds > 0, "INVALID_CEILING")
    seconds = margin_seconds if ceiling_seconds is None else min(margin_seconds, ceiling_seconds)
    basis = (
        f"{CAP_MARGIN} x {per_query:.2f} s per query measured on the {queries}-query probe "
        f"(ledger {completion['ledger_digest'][:12]}) x {planned_queries} planned queries "
        f"= {margin_seconds} s"
    )
    if seconds < margin_seconds:
        basis += f"; limited to the owner's ceiling of {ceiling_seconds} s per run"
    return {
        "seconds": seconds,
        "basis": basis,
        "unlimited_seconds": margin_seconds,
        "per_query_seconds": per_query,
        "probe_queries": queries,
    }


def run_graph_tune(
    destination: Path,
    *,
    role: str,
    seed: int,
    model_root: Path,
    enable_models: bool,
    wall_cap_seconds: float,
    cap_basis: str,
    limit_per_family: int | None = None,
    strata: tuple[str, ...] = STRATA,
    preregistration: Path = pilot.REPO / pilot.PREREGISTRATION,
) -> dict[str, Any]:
    require(role in ROLES, "ROLE_NOT_AUTHORISED_FOR_T10")
    authorize_partition(role, role)
    require(not destination.exists(), "RUN_DIRECTORY_EXISTS")
    require(enable_models, "BASELINE_ENABLEMENT_REQUIRED")
    require(wall_cap_seconds > 0 and bool(cap_basis), "WALL_CAP_REQUIRED")
    require(bool(strata) and set(strata) <= set(STRATA), "UNSUPPORTED_STRATUM")
    registered = pilot.preregistration_digest(preregistration)  # fixed before any result
    source_revision = code_digest()
    started = time.perf_counter_ns()
    selected = cases_for(seed, role, strata, limit_per_family)
    require(0 < len(selected) <= 2000, "RUN_QUERY_BUDGET")
    inputs: dict[str, PublicInput] = {}
    stratum_of: dict[str, str] = {}
    for stratum, case in selected:
        public = publish(case.case, (pilot.MARKER,))
        if stratum != "TEMPLATE":
            require_labelled(public)
        inputs[case.case.query.query_id] = public
        stratum_of[case.case.query.query_id] = stratum
    artifacts = {
        "evaluator/gold.json": write_once(
            destination / "evaluator/gold.json", [gold_payload(c.case) for _s, c in selected]
        ),
        "evaluator/strata.json": write_once(destination / "evaluator/strata.json", stratum_of),
    }
    preparations: dict[str, Any] = {}
    for done, (qid, public) in enumerate(inputs.items()):
        pilot._cap(started, wall_cap_seconds, destination, done, len(inputs))
        preparations[qid] = prepare(public, destination / "stores" / qid, model_root, True)
    artifacts["preparations.json"] = write_once(destination / "preparations.json", preparations)
    plan = [
        [qid, track, arm]
        for qid in inputs
        for track, tracked in TOPOLOGIES
        if stratum_of[qid] in tracked
        for arm in GRAPH_ARMS
    ] + [[qid, NO_TOPOLOGY, "G0"] for qid in inputs]
    manifest: dict[str, Any] = {
        "schema": 1,
        "run_kind": RUN_KIND,
        "sealed": False,
        "partition": role,
        "partition_role": role,
        "seed": seed,
        "code_digest": source_revision,
        "arms": list(ARMS),
        "planned_rows": plan,
        "artifacts": artifacts,
        "hardware": hardware(),
        "evaluation_time": "2026-10-23T00:00:00+00:00",
        "retrieval_models": MODELS,
        "retrieval_methods": METHODS,
        "config": {
            "strata": list(strata),
            "limit_per_family": limit_per_family,
            "topologies": [[t, list(s)] for t, s in TOPOLOGIES],
            "revisions": REVISIONS | {TRACK_GOLD: "oracle", TRACK_COLLAPSED: "r47-collapse"},
            "merge_rule": pilot.MERGE_RULE,
            "seed_channels": list(CONVENTIONAL),
            "walks": walk_config(),
            "output_limit": 10,
            "candidate_pool": 60,
            "g0_recipe": "R2_EXACT_UNION_BM25_DENSE_RRF_K60",
            "preregistration": {"path": pilot.PREREGISTRATION, "section_digest": registered},
            "benefit_estimand": "SUPPORTED_CASE_COMPLETE_SET_ITT_FAILURE_ZERO",
            "wall_cap": {"seconds": wall_cap_seconds, "basis": cap_basis},
            "label": LABEL,
            "diagnostic": DIAGNOSTIC,
            "status_semantics": "SUFFICIENCY_BY_THE_RECALL_OWNER_ON_THE_ARMS_OWN_EVIDENCE",
        },
        "custody": "TRUSTED_IN_PROCESS; STRUCTURAL_AND_PUBLICATION_BARRIER; NOT_OS_SANDBOX",
        "offline_ns": time.perf_counter_ns() - started,
        "created_at": datetime.now(UTC).isoformat(),
    }
    require(code_digest() == source_revision, "RUN_CODE_CHANGED_DURING_PREPARATION")
    manifest_hash = write_once(destination / "manifest.json", manifest)
    token_counter = EvidenceTokenizer(model_root)
    spec = arm_spec("R2")
    chain = manifest_hash
    counts: dict[str, int] = {}
    work = destination / "work"
    rows = mismatches = 0
    with (destination / "ledger.jsonl").open("xb") as stream:

        def write(row: dict[str, Any]) -> None:
            nonlocal chain, rows
            row = {**row, "attempt": 1, "provider_calls": 0, "previous_digest": chain}
            chain = digest(canonical(row).encode())
            stream.write((canonical({**row, "record_digest": chain}) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            rows += 1
            counts[row["result"]["disposition"]] = counts.get(row["result"]["disposition"], 0) + 1

        for done, (stratum, case) in enumerate(selected):
            pilot._cap(started, wall_cap_seconds, destination, done, len(selected))
            qid = case.case.query.query_id
            public = inputs[qid]
            mapping: dict[str, str] = preparations[qid]["mapping"]
            atom_of = {s: a for a, s in mapping.items()}
            tracks = [t for t, tracked in TOPOLOGIES if stratum in tracked]
            origin = destination / "stores" / qid
            copies = {name: work / qid[:24] / name for name in ("base", "r2", *tracks)}
            for target in copies.values():
                shutil.copytree(origin, target)
            request = interpret(public, "R2")
            with Engine(
                copies["base"], host(public), model_root=model_root, enable_models=True
            ) as engine:
                budget = QueryBudget(request.deadline_ms, Event())
                with budget.sqlite_guard(engine.db.connection):
                    tick = time.perf_counter_ns()
                    seeds = seeds_for(engine, request)
                    seed_ns = time.perf_counter_ns() - tick
                    tick = time.perf_counter_ns()
                    corpus, snapshot, epoch, pool = pilot.conventional_pool(engine, request, budget)
                    g0 = pilot.package(
                        engine, request, pool, corpus, snapshot, epoch, budget, public, mapping
                    )
                    g0_ns = time.perf_counter_ns() - tick
                    tokens = validate_result(public, g0, spec, token_counter)
                    reference = Baseline("R2", copies["r2"], model_root, True, preparations[qid])
                    control = [c.source_id for c in g0.candidates] == [
                        c.source_id for c in reference.query(public).candidates
                    ]
                    mismatches += not control
                    write(
                        {
                            "query_id": qid,
                            "arm_id": "G0",
                            "topology": NO_TOPOLOGY,
                            "input_digest": public.sha256,
                            "result": asdict(g0),
                            "elapsed_ns": g0_ns,
                            "seed_ns": seed_ns,
                            "evidence_tokens": tokens,
                            "seed": pilot.seed_record(seeds["shared"]),
                            "seed_variants": {a: pilot.seed_record(seeds[a]) for a in OWN_SEED},
                            "graph": None,
                            "g0_matches_r2": control,
                            "pool": len(pool),
                        }
                    )
                    for track in tracks:
                        walked = topology_walks(copies[track], public, case, track, atom_of, seeds)
                        for arm in GRAPH_ARMS:
                            proposal = walked["arms"][arm]
                            tick = time.perf_counter_ns()
                            hits = pilot.graph_hits(corpus, proposal["sources"])
                            merged = pilot.merge(pool, hits, request.candidate_limit)
                            result = pilot.package(
                                engine, request, merged, corpus, snapshot, epoch, budget,
                                public, mapping,
                            )  # fmt: skip
                            merge_ns = time.perf_counter_ns() - tick
                            in_pool = {h.record.key for h in pool}
                            write(
                                {
                                    "query_id": qid,
                                    "arm_id": arm,
                                    "topology": track,
                                    "input_digest": public.sha256,
                                    "result": asdict(result),
                                    "elapsed_ns": merge_ns + proposal["cost"]["graph_ns"],
                                    "seed_ns": 0,
                                    "evidence_tokens": validate_result(
                                        public, result, spec, token_counter
                                    ),
                                    "seed": None,
                                    "graph": {
                                        **proposal["cost"],
                                        "track": track,
                                        "topology_ns": walked["topology_ns"],
                                        "topology_edges": walked["edges"],
                                        "topology_digest": walked["graph_digest"],
                                        "proposed": len(proposal["sources"]),
                                        "proposed_published": [
                                            mapping[h.record.atom_id] for h in hits
                                        ],
                                        "mapped": len(hits),
                                        "new_in_pool": sum(
                                            h.record.key not in in_pool for h in hits
                                        ),
                                    },
                                    "g0_matches_r2": None,
                                    "pool": len(pool),
                                }
                            )
            shutil.rmtree(work / qid[:24])
    shutil.rmtree(work, ignore_errors=True)
    require(code_digest() == source_revision, "RUN_CODE_CHANGED_DURING_EXECUTION")
    require(rows == len(plan), "PLANNED_ROW_ACCOUNTING")
    completion = {
        "manifest_digest": manifest_hash,
        "ledger_digest": file_digest(destination / "ledger.jsonl"),
        "final_chain_digest": chain,
        "observations": rows,
        "dispositions": counts,
        "g0_control_mismatches": mismatches,
        "elapsed_s": (time.perf_counter_ns() - started) / 1e9,
    }
    write_once(destination / "completion.json", completion)
    return completion


def validate_graph_tune(
    root: Path,
    *,
    model_root: Path,
    attestation: Path | None = None,
    development_only: bool = False,
    repo: Path = pilot.REPO,
) -> dict[str, Any]:
    return pilot.validate_graph_run(
        root,
        model_root=model_root,
        attestation=attestation,
        development_only=development_only,
        repo=repo,
        run_kind=RUN_KIND,
        roles=ROLES,
        walks=walk_config(),
    )


# --- the report --------------------------------------------------------------------------------


def _paired(
    rows: list[dict[str, Any]],
    endpoint: str,
    left: tuple[str, str],
    right: tuple[str, str],
    **kw: Any,
) -> dict[str, Any]:
    return pilot.contrast(rows, endpoint, left, right, **kw)


def privacy_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Incidents and the zero-incident bound counted on distinct queries and clusters.

    Ledger rows repeat one query across arms and topologies, so they are not independent trials;
    the bound is stated on the distinct exposed queries and, more conservatively, on the distinct
    exposed clusters (R43). ``exposure_rows`` is reported for accounting only."""
    exposed = [
        r
        for r in rows
        if r["answer"]["privacy_observed"] and r["answer"]["privacy_canaries_present"]
    ]
    queries = len({r["query_id"] for r in exposed})
    clusters = len({r["cluster"] for r in exposed})
    return {
        "incidents": sum(r["answer"]["privacy_incidents"] for r in rows),
        "exposure_rows": len(exposed),
        "exposed_queries": queries,
        "exposed_clusters": clusters,
        "zero_incident_upper_bound_95_queries": zero_incident_bound(queries),
        "zero_incident_upper_bound_95_clusters": zero_incident_bound(clusters),
    }


def report_graph_tune(
    root: Path,
    model_root: Path,
    attestation: Path | None = None,
    *,
    development_only: bool = False,
    repo: Path = pilot.REPO,
) -> dict[str, Any]:
    """Reload and score the run: cells, paired contrasts, the frozen verdict and the controls."""
    result = validate_graph_tune(
        root,
        model_root=model_root,
        attestation=attestation,
        development_only=development_only,
        repo=repo,
    )
    rows = result["observations"]
    topologies = [t for t, _s in TOPOLOGIES]
    text, collapsed = TRACK_TEXT, TRACK_COLLAPSED
    cells: dict[str, Any] = {}
    for family in FAMILIES:
        for stratum in STRATA:
            for arm, topology in [("G0", NO_TOPOLOGY)] + [
                (a, t) for t in topologies for a in GRAPH_ARMS
            ]:
                chosen = [
                    r
                    for r in rows
                    if (r["family"], r["stratum"], r["arm_id"], r["topology"])
                    == (family, stratum, arm, topology)
                ]
                if chosen:
                    cells[f"{family}|{stratum}|{topology}|{arm}"] = pilot._cell(chosen)
    pooled = {
        f"{topology}|{arm}": pilot._cell(
            [
                r
                for r in rows
                if r["family"] in PRIMARY and r["arm_id"] == arm and r["topology"] == topology
            ]
        )
        for arm, topology in [("G0", NO_TOPOLOGY)]
        + [(a, t) for t in (text, collapsed) for a in GRAPH_ARMS]
    }
    g0 = ("G0", NO_TOPOLOGY)
    primary = {
        "G3_minus_G0": _paired(rows, "slot_recall", ("G3", text), g0),
        **{
            f"{a}_minus_G0": _paired(rows, "slot_recall", (a, text), g0) for a in ("G1", "G2", "G4")
        },
        "G3_minus_G1": _paired(rows, "slot_recall", ("G3", text), ("G1", text)),
        "G2_minus_G3": _paired(rows, "slot_recall", ("G2", text), ("G3", text)),
        "G4_minus_G3": _paired(rows, "slot_recall", ("G4", text), ("G3", text)),
    }
    seed_channel = {  # the seed channels are the only difference from G3
        **{
            f"{a}_minus_G3": _paired(rows, "slot_recall", (a, text), ("G3", text)) for a in OWN_SEED
        },
        **{f"{a}_minus_G0": _paired(rows, "slot_recall", (a, text), g0) for a in OWN_SEED},
    }
    template = {"TEMPLATE"}
    controls = {
        **{
            f"G3_{track}_minus_G0_TEMPLATE": _paired(
                rows, "slot_recall", ("G3", track), g0, strata=template
            )
            for track in (TRACK_READBACK, TRACK_GOLD)
        },
        "G3_oracle_minus_G3_text_TEMPLATE": _paired(
            rows, "slot_recall", ("G3", TRACK_GOLD), ("G3", text), strata=template
        ),
    }
    families_harm = {"false_answer": FAMILIES, "false_abstention": FAMILIES}
    harm = {
        f"G3_minus_G0_{endpoint}": _paired(
            rows,
            endpoint,
            ("G3", text),
            g0,
            families=families_harm.get(endpoint, ("M3", "M5")),
        )
        for endpoint in ("false_answer", "false_abstention", "false_association")
    }
    r47 = {
        **{
            f"{a}_collapsed_minus_{a}_text": _paired(rows, "slot_recall", (a, collapsed), (a, text))
            for a in GRAPH_ARMS
        },
        "G3_collapsed_minus_G0": _paired(rows, "slot_recall", ("G3", collapsed), g0),
        **{
            f"G3_collapsed_minus_G0_{endpoint}": _paired(
                rows,
                endpoint,
                ("G3", collapsed),
                g0,
                families=families_harm.get(endpoint, ("M3", "M5")),
            )
            for endpoint in ("false_answer", "false_abstention", "false_association")
        },
    }
    adjusted = adjust_family({**primary, **seed_channel})
    privacy = privacy_summary(rows)
    g0_rows = [r for r in rows if r["arm_id"] == "G0"]
    seed_summary = {
        f"{family}|{stratum}": {
            "queries": len(chosen),
            "exact_degraded": sum("EXACT_CHANNEL_DEGRADED" in r["seed"]["flags"] for r in chosen),
            "anchors": pilot._qs([r["seed"]["anchors"] for r in chosen]),
        }
        for family in FAMILIES
        for stratum in STRATA
        if (chosen := [r for r in g0_rows if r["family"] == family and r["stratum"] == stratum])
    }
    return {
        **{k: v for k, v in result.items() if k != "observations"},
        "label": LABEL,
        "verdict": pilot.verdict(
            adjusted["G3_minus_G0"], harm, privacy["incidents"], scope=VERDICT_SCOPE
        ),
        "definitions": {
            "slot_recall": "complete evidence set, gold SUPPORTED queries, failure counts zero",
            "primary_families": list(PRIMARY),
            "estimand": "EQUAL_CLUSTER_MEAN_PAIRED_DIFFERENCE, strata pooled inside a cluster",
            "frozen_margins": pilot.MARGINS,
            "seed_effect": "G5 and G6 differ from G3 in the seed channel only (same walk, graph, "
            "merge, pool, limits and packaging)",
            "oracle": "the oracle topology is an unequal upper bound, never an arm",
            "r47": "non-preregistered diagnostic: parallel edges collapsed into one; the frozen "
            "G1 to G4 contrasts above are computed on the unchanged topology",
            "equal_inputs": "one corpus, pool, RRF merge, output limit, token budget, packaging, "
            "walk limits and seed per arm family; time is not matched (reported, not limited)",
            "more_neighbors": "extra proposals are never counted as benefit: gold slots gained "
            "over G0 are reported per 1,000 visited nodes beside the proposal counts",
        },
        "pooled_primary": pooled,
        "cells": cells,
        "contrasts": adjusted,
        "controls_descriptive": controls,
        "harm": harm,
        "r47_diagnostic": {"label": DIAGNOSTIC, "contrasts": r47},
        "costs": {
            f"{topology}|{arm}": pilot._costs(rows, arm, topology)
            for arm, topology in [(a, t) for t in topologies for a in GRAPH_ARMS]
        },
        "seed": seed_summary,
        "privacy": {
            **privacy,
            "scope": "private M4 sources are never published to the runtime store; the denied-"
            "bridge walk control is tests/test_diffusion_privacy.py",
        },
        "g0_control": {
            "rows": len(g0_rows),
            "matches_r2": sum(r["g0_matches_t20_r2"] is True for r in g0_rows),
        },
        "limits": (
            f"Role {result['manifest']['partition']} only, synthetic template and NOISY_V1 "
            "renderings, untuned frozen walk defaults, no evaluation role read, no G7, no "
            "benefit claim; CPU serial; the conventional channels seed G1 to G4. Scale is "
            "20 to 60 sources per namespace."
        ),
        "stratum_label": STRATUM,
    }
