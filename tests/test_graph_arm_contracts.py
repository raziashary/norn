"""The graph arm ledger G0 to G7 and its walk dispatch (P06-T07).

The ledger is a declaration and these tests hold it to the code: each walking arm runs the walk it
declares from exactly the channels it declares, a missing model is an error and never another
channel, and G7 is disabled with nothing behind it.
"""

import importlib.util

import pytest
from conftest import REPO, clock
from test_graph_paths import seed_of
from test_graph_seeds import MODEL_ROOT, loaded
from test_multihop_fixtures import first
from test_ppr import line_world

from benchmark.adapters import graph_arms
from benchmark.adapters.baseline import interpret
from benchmark.adapters.graph_arms import ARMS, WALK_ARMS, WALKS, matrix, seed_for, walk
from benchmark.runs import graph_pilot
from norn.contracts.errors import NornError
from norn.embedding.assets import fingerprint
from norn.extraction.relations import TRACK_TEXT, extract_relations
from norn.graph.adjacency import build_graph
from norn.graph.bfs import bfs
from norn.graph.heat import heat
from norn.graph.paths import damped_paths
from norn.graph.ppr import ppr
from norn.retrieval.contracts import RecallRequest
from norn.retrieval.seed_channels import EXACT_VERSION, build_seed

EXPECTED = {
    "G0": ("SUPPORTED", (), None),
    "G1": ("SUPPORTED", ("exact", "lexical", "dense"), "bfs"),
    "G2": ("SUPPORTED", ("exact", "lexical", "dense"), "damped_paths"),
    "G3": ("SUPPORTED", ("exact", "lexical", "dense"), "ppr"),
    "G4": ("SUPPORTED", ("exact", "lexical", "dense"), "heat"),
    "G5": ("SUPPORTED", ("dense",), "ppr"),
    "G6": ("SUPPORTED", ("exact",), "ppr"),
    "G7": ("FEATURE_NOT_SUPPORTED", (), None),
}


def noop() -> None:
    return None


def test_the_ledger_declares_every_arm_with_its_status_channels_and_walk():
    assert tuple(ARMS) == tuple(EXPECTED)
    for arm, (status, channels, walk_name) in EXPECTED.items():
        spec = ARMS[arm]
        assert (spec.status, spec.seed_channels, spec.walk) == (status, channels, walk_name), arm
    assert WALK_ARMS == ("G1", "G2", "G3", "G4", "G5", "G6")
    assert {ARMS[a].walk for a in WALK_ARMS} <= set(WALKS)
    assert [line["arm"] for line in matrix()] == list(EXPECTED)
    assert graph_arms.capability("G7")["reason"] and graph_arms.capability("G0")["reason"] is None
    # G5 and G6 differ from G3 in the seed channels only: same walk, so the contrast is the seed.
    assert ARMS["G5"].walk == ARMS["G6"].walk == ARMS["G3"].walk
    assert ARMS["G5"].seed_channels != ARMS["G3"].seed_channels != ARMS["G6"].seed_channels


def test_g7_is_disabled_and_no_recurrent_module_or_label_stands_in_for_it(engine):
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        graph_arms.require_supported("G7")
    names, ent, _edges, graph = line_world(engine, 3)
    seed = seed_of(engine, ent[names[0]])
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        walk("G7", engine.registry, graph, seed, noop)
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        seed_for(engine, interpret_stub(), "G7")
    assert importlib.util.find_spec("norn.graph.recurrent") is None
    for root in (REPO / "src", REPO / "benchmark"):
        assert not [p for p in root.rglob("*.py") if "recurrent" in p.name or "attractor" in p.name]
    # Neither ANN nor BFS is relabelled: no other arm claims a learned or attractor mechanism.
    for arm in WALK_ARMS:
        text = str(graph_arms.capability(arm)).lower()
        assert "attractor" not in text and "recurrent" not in text and "learned" not in text


def interpret_stub():
    return RecallRequest("svc.aaaaaaaa", clock())


def test_unknown_arms_and_arms_without_a_walk_or_seed_are_refused(engine):
    names, ent, _edges, graph = line_world(engine, 3)
    seed = seed_of(engine, ent[names[0]])
    with pytest.raises(NornError, match="UNKNOWN_GRAPH_ARM"):
        graph_arms.capability("G9")
    with pytest.raises(NornError, match="ARM_HAS_NO_WALK"):
        walk("G0", engine.registry, graph, seed, noop)  # the control runs no graph walk
    with pytest.raises(NornError, match="ARM_HAS_NO_SEED"):
        seed_for(engine, interpret_stub(), "G0")


def test_each_walking_arm_runs_its_declared_walk_and_g5_g6_run_the_g3_walk(engine):
    names, ent, _edges, graph = line_world(engine, 4)
    seed = seed_of(engine, ent[names[0]])
    direct = {
        "G1": bfs(graph, seed).digest(),
        "G2": damped_paths(graph, seed).digest(),
        "G3": ppr(graph, seed).digest(),
        "G4": heat(graph, seed).digest(),
    }
    runs = {a: walk(a, engine.registry, graph, seed, noop) for a in WALK_ARMS}
    for arm, expected in direct.items():
        assert runs[arm]["cost"]["walk_digest"] == expected, arm
        assert runs[arm]["sources"] and runs[arm]["cost"]["nodes"] > 0
    assert len(set(direct.values())) == 4  # control: the four walks are distinguishable
    # G5 and G6 are the G3 walk on their own seed: on one shared seed they equal G3 exactly.
    for arm in ("G5", "G6"):
        assert runs[arm]["cost"]["walk_digest"] == direct["G3"]
        assert runs[arm]["sources"] == runs["G3"]["sources"]
    # The pilot runner uses this same dispatch, not a copy of it.
    piloted = graph_pilot.walk_arms(engine.registry, graph, seed, noop)
    assert set(piloted) == {"G1", "G2", "G3", "G4"}
    for arm, proposal in piloted.items():
        assert proposal["sources"] == runs[arm]["sources"]
        assert proposal["cost"]["walk_digest"] == direct[arm]


def test_g6_seeds_from_the_exact_channel_alone_and_a_missing_model_never_changes_a_channel(
    tmp_path,
):
    template = first("M5")
    engine, published = loaded(tmp_path, template)  # no local models
    with engine:
        request = interpret(published, "R0")
        exact_seed = seed_for(engine, request, "G6")
        assert [c[0] for c in exact_seed.channels] == ["exact"]
        assert exact_seed.channels[0][1] == EXACT_VERSION
        assert exact_seed.digest() == build_seed(engine, request, ("exact",)).digest()
        # G5 and G3 need the dense T0 channel: without the models they fail, they are not answered
        # from the exact or BM25 channel, so the arm cannot be silently another arm.
        for arm in ("G5", "G3", "G1", "G2", "G4"):
            with pytest.raises(NornError, match="LOCAL_MODELS_NOT_ENABLED"):
                seed_for(engine, request, arm)


@pytest.mark.skipif(
    not (MODEL_ROOT / "encoder").is_dir(), reason="needs the pinned local encoder in .norn/models"
)
def test_g5_uses_the_real_dense_t0_channel_and_walks_a_derived_graph(tmp_path):
    template = first("M5")
    engine, published = loaded(
        tmp_path, template, "dense", model_root=MODEL_ROOT, enable_models=True
    )
    with engine:
        engine.project()
        request = interpret(published, "R0")
        dense = seed_for(engine, request, "G5")
        exact_seed = seed_for(engine, request, "G6")
        full = seed_for(engine, request, "G3")
        assert [(c[0], c[1]) for c in dense.channels] == [("dense", fingerprint("encoder"))]
        assert [(c[0], c[1]) for c in exact_seed.channels] == [("exact", EXACT_VERSION)]
        assert {c[0] for c in full.channels} == {"exact", "lexical", "dense"}
        assert dense.anchors and dense.digest() not in {exact_seed.digest(), full.digest()}
        assert extract_relations(engine.registry, TRACK_TEXT).requires > 0
        graph = build_graph(engine.registry)
        proposal = walk("G5", engine.registry, graph, dense, noop)  # the consumer: a real walk
        assert proposal["cost"]["nodes"] > 0 and proposal["cost"]["counters"]
