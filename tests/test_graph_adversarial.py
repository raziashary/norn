"""Hubs, wrong seeds and private bridges through the arm dispatch and the checked path (P06-T09).

The consumer is `graph_arms.walk` on a real store, then T08's `explain` on the released sources:
an allowed chain must survive a decoy, a wrong seed must stay in its own neighbourhood, a bridge
the principal may not read must never be crossed or leave a trace in the costs, and a label change
after the walk must stop the path from being described.
"""

import json

import pytest
from test_graph_evidence import HIDDEN, source_id
from test_graph_paths import name_of, seed_of, world

from benchmark.adapters import graph_arms
from norn.contracts.errors import NornError
from norn.graph.adjacency import build_graph
from norn.graph.bfs import bfs, path_candidates
from norn.graph.explain import explain
from norn.graph.heat import heat
from norn.graph.paths import damped_paths
from norn.graph.ppr import activation_candidates, ppr

ARMS = ("G1", "G2", "G3", "G4")


def noop() -> None:
    return None


def walk_all(engine, graph, seed):
    return {a: graph_arms.walk(a, engine.registry, graph, seed, noop) for a in ARMS}


def test_a_hub_decoy_cannot_displace_the_needle_chain_and_every_cut_is_reported(engine):
    leaves = [name_of(i) for i in range(60)]
    seed, hub, mid, target = name_of(900), name_of(901), name_of(902), name_of(903)
    edges = [(hub, leaf) for leaf in leaves] + [(seed, hub), (seed, mid), (mid, target)]
    receipts, ent, _span = world(engine, [*leaves, seed, hub, mid, target], edges)
    graph = build_graph(engine.registry)
    needle = source_id(engine, receipts, target)
    outs = walk_all(engine, graph, seed_of(engine, ent[seed]))
    for arm, out in outs.items():
        assert needle in out["sources"], arm  # the allowed chain survives the hub
    # Breadth-first and damped paths cut the hub's 60 arcs at the fanout cap and say so.
    for arm in ("G1", "G2"):
        cost = outs[arm]["cost"]
        assert cost["flags"] == ["FANOUT_LIMIT"] and cost["counters"]["fanout_cut_arcs"] == 28
        assert cost["counters"]["nodes"] == 1 + 2 + 32 + 1  # seed, hub, mid, 32 leaves, target
    # Control: a small hub is not cut and is not flagged.
    assert (
        walk_all(engine, build_graph(engine.registry), seed_of(engine, ent[leaves[0]]))["G1"][
            "cost"
        ]["flags"]
        == []
    )
    # The cut is deterministic: the same 32 leaves, in the same order, every time.
    again = walk_all(engine, graph, seed_of(engine, ent[seed]))
    assert {a: o["sources"] for a, o in again.items()} == {a: o["sources"] for a, o in outs.items()}


def test_a_wrong_seed_proposes_only_its_own_neighbourhood_and_is_explained_from_it(engine):
    names = [name_of(i) for i in range(6)]
    right, r_mid, r_end, wrong, w_mid, w_end = names
    receipts, ent, _span = world(
        engine, names, [(right, r_mid), (r_mid, r_end), (wrong, w_mid), (w_mid, w_end)]
    )
    graph = build_graph(engine.registry)
    source = {n: source_id(engine, receipts, n) for n in names}
    for arm in ARMS:
        proposed = graph_arms.walk(arm, engine.registry, graph, seed_of(engine, ent[wrong]), noop)
        assert source[w_end] in proposed["sources"], arm
        assert not {source[right], source[r_mid], source[r_end]} & set(proposed["sources"]), arm
    epoch = engine.access.check("READ")
    run = bfs(graph, seed_of(engine, ent[wrong]))
    candidates = path_candidates(engine.registry, graph, run)
    result = explain(
        engine.registry, graph, [("G1", run, candidates)], {source[w_end]}, epoch=epoch
    )
    assert [s.anchor for s in result.sources] == [ent[wrong]]  # the diagnostic says where it began
    assert source[r_end] not in json.dumps(result.payload())
    # Control: the right seed reaches the needle's own chain.
    good = graph_arms.walk("G1", engine.registry, graph, seed_of(engine, ent[right]), noop)
    assert source[r_end] in good["sources"] and source[w_end] not in good["sources"]


def bridge_world(engine, *, bridge):
    """An allowed route seed -> mid -> target, and a bridge seed -> hidden -> target."""
    names = [name_of(i) for i in range(4)]
    seed, mid, target, hidden = names
    edges = [(seed, mid), (mid, target)] + ([(seed, hidden), (hidden, target)] if bridge else [])
    receipts, ent, _span = world(engine, names, edges)
    engine.access.set_scope(source_id(engine, receipts, hidden), HIDDEN)
    engine.access.grant("operator", "READ", revoke=True, scope=HIDDEN)
    return receipts, ent, names


def test_a_private_bridge_is_never_crossed_and_leaves_no_trace_in_the_costs(engine, tmp_path):
    receipts, ent, (seed, mid, target, hidden) = bridge_world(engine, bridge=True)
    graph = build_graph(engine.registry)
    outs = walk_all(engine, graph, seed_of(engine, ent[seed]))
    secret = {source_id(engine, receipts, hidden), ent[hidden]}
    for arm, out in outs.items():
        assert source_id(engine, receipts, target) in out["sources"], arm  # the allowed route
        assert source_id(engine, receipts, hidden) not in out["sources"], arm
        assert not any(s in json.dumps(out) for s in secret), arm  # no id, count or flag names it
    # The explanation of the released target uses the allowed route and cites no hidden log.
    epoch = engine.access.check("READ")
    run = bfs(graph, seed_of(engine, ent[seed]))
    candidates = path_candidates(engine.registry, graph, run)
    released = {source_id(engine, receipts, target)}
    result = explain(engine.registry, graph, [("G1", run, candidates)], released, epoch=epoch)
    assert [s.target.id for s in result.sources[0].steps] == [ent[mid], ent[target]]
    assert not any(s in json.dumps(result.payload()) for s in secret)
    # Control: the same store with the bridge edges never written costs exactly the same, so a
    # dropped private edge is not visible in any node, edge, transition, cut or flag count.
    from conftest import HOST

    from norn.integration.engine import Engine

    with Engine(tmp_path / "plain", HOST, create=True) as plain:
        plain.access.bootstrap()
        p_receipts, p_ent, p_names = bridge_world(plain, bridge=False)
        p_graph = build_graph(plain.registry)
        p_outs = walk_all(plain, p_graph, seed_of(plain, p_ent[p_names[0]]))
        assert {a: _cost(o) for a, o in outs.items()} == {a: _cost(o) for a, o in p_outs.items()}
        assert len(graph.nodes) == len(p_graph.nodes) and len(graph.edges) == len(p_graph.edges)
        assert p_receipts and source_id(plain, p_receipts, p_names[2]) in p_outs["G1"]["sources"]


def _cost(out):
    return {k: v for k, v in out["cost"].items() if k not in ("graph_ns", "walk_digest")}


def test_a_hidden_seed_anchor_is_refused_and_an_isolated_seed_proposes_only_itself(engine):
    receipts, ent, (seed, _mid, _target, hidden) = bridge_world(engine, bridge=True)
    with pytest.raises(NornError, match="SEED_ANCHOR_NOT_ELIGIBLE"):
        seed_of(engine, ent[hidden])  # a denied entity cannot even start a walk
    lone = name_of(50)
    more, more_ent, _span = world(engine, [lone], [])
    graph = build_graph(engine.registry)
    out = graph_arms.walk("G1", engine.registry, graph, seed_of(engine, more_ent[lone]), noop)
    assert out["sources"] == [] and out["cost"]["unlinked"] == 1  # nothing is invented around it
    assert out["cost"]["flags"] == ["NO_LINKED_ANCHOR"] and more
    assert receipts and seed


@pytest.mark.parametrize("arm", ARMS)
def test_a_label_change_after_the_walk_stops_the_path_from_being_described(engine, arm):
    names = [name_of(i) for i in range(3)]
    seed, mid, target = names
    receipts, ent, _span = world(engine, names, [(seed, mid), (mid, target)])
    graph = build_graph(engine.registry)
    start = seed_of(engine, ent[seed])
    # Each arm explains its own walk: the traversals keep exact paths, the activations a pointer.
    walks = {"G1": bfs, "G2": damped_paths, "G3": ppr, "G4": heat}
    run = walks[arm](graph, start)
    candidates = (
        path_candidates(engine.registry, graph, run)
        if arm in ("G1", "G2")
        else activation_candidates(engine.registry, graph, run)
    )
    epoch = engine.access.check("READ")
    released = {source_id(engine, receipts, target)}
    proposals = [(arm, run, candidates)]
    assert explain(engine.registry, graph, proposals, released, epoch=epoch).sources  # control
    middle = source_id(engine, receipts, mid)
    engine.access.set_scope(middle, HIDDEN)  # the log that states the second edge is now denied
    with pytest.raises(NornError) as denied:
        explain(engine.registry, graph, proposals, released, epoch=epoch)
    assert denied.value.code == "QUERY_SECURITY_CHANGED"
    assert middle not in str(denied.value) and ent[mid] not in str(denied.value)
