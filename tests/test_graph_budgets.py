"""Global graph budgets, deadlines and cancellation through the arm dispatch (P06-T09).

The consumer is `graph_arms.walk` on a real store, then T08's `explain`: a dense decoy must stay
inside the walks' default caps and say so when it was cut, and a deadline or a cancellation must
end every walking arm and the explanation with an error and no partial result.
"""

import json
from threading import Event

import pytest
from test_graph_evidence import source_id
from test_graph_paths import name_of, seed_of, world

from benchmark.adapters import graph_arms
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import NornError
from norn.graph.adjacency import build_graph
from norn.graph.bfs import bfs as run_bfs
from norn.graph.bfs import path_candidates
from norn.graph.explain import explain
from norn.graph.ppr import PprLimits, ppr

ARMS = ("G1", "G2", "G3", "G4")
NODE_CAP, EDGE_CAP, TRANSITION_CAP = 1000, 5000, 20_000  # the walks' pilot defaults


def noop() -> None:
    return None


def decoy_world(engine, size, cliques=1):
    """Directed cliques of `size` services next to a needle chain: seed -> mid -> target."""
    groups = [[name_of(k * 100 + i) for i in range(size)] for k in range(cliques)]
    seed, mid, target = name_of(900), name_of(901), name_of(902)
    edges = [(a, b) for group in groups for a in group for b in group if a != b]
    edges += [(seed, group[0]) for group in groups] + [(seed, mid), (mid, target)]
    receipts, ent, _span = world(engine, [*sum(groups, []), seed, mid, target], edges)
    graph = build_graph(engine.registry)
    return receipts, ent, graph, seed_of(engine, ent[seed]), (seed, mid, target)


def walk_all(engine, graph, seed, checkpoint=noop):
    return {a: graph_arms.walk(a, engine.registry, graph, seed, checkpoint) for a in ARMS}


def cost_of(out):
    return {k: v for k, v in out["cost"].items() if k not in ("graph_ns", "walk_digest")}


def test_a_dense_decoy_stays_inside_the_default_caps_and_a_cut_is_never_reported_complete(engine):
    receipts, _ent, graph, seed, (_s, _m, target) = decoy_world(engine, 33, cliques=2)
    needle = source_id(engine, receipts, target)
    outs = walk_all(engine, graph, seed)
    for arm, out in outs.items():
        counters = out["cost"]["counters"]
        assert needle in out["sources"], arm  # the allowed chain survives the decoy
        assert counters["nodes"] <= NODE_CAP and counters["edges"] <= EDGE_CAP, arm
        assert counters["transitions"] <= TRANSITION_CAP, arm
    # Walks that touch each arc once stay far below the cap and report no cut.
    for arm in ("G1", "G2"):
        cost = outs[arm]["cost"]
        assert cost["flags"] == [] and cost["counters"]["transitions"] < 2500
    # Repeated work is capped across iterations: far more transitions than distinct edges, then
    # the walk stops, says so, and its result is not the converged one.
    for arm, tail in (("G3", "NOT_CONVERGED"), ("G4", "TAIL_NOT_MET")):
        cost = outs[arm]["cost"]
        assert {"TRANSITION_BUDGET", tail} <= set(cost["flags"]), arm
        assert cost["counters"]["transitions"] > 5 * cost["counters"]["edges"], arm
    wide = ppr(graph, seed, PprLimits(max_transitions=1_000_000, max_iterations=1000))
    assert wide.flags == () and wide.digest() != outs["G3"]["cost"]["walk_digest"]
    again = walk_all(engine, graph, seed)
    assert {a: o["cost"]["walk_digest"] for a, o in again.items()} == {
        a: o["cost"]["walk_digest"] for a, o in outs.items()
    }


def test_a_small_decoy_is_a_control_that_every_arm_completes_without_a_flag(engine):
    receipts, _ent, graph, seed, (_s, _m, target) = decoy_world(engine, 10)
    outs = walk_all(engine, graph, seed)
    assert all(o["cost"]["flags"] == [] for o in outs.values())
    assert all(source_id(engine, receipts, target) in o["sources"] for o in outs.values())


class Probe:
    """A checkpoint that counts calls and ends the query at the k-th call like a real budget."""

    def __init__(self, stop_at, *, cancel):
        self.calls, self.stop_at, self.cancel = 0, stop_at, cancel
        self.event, self.clock = Event(), [0.0]
        self.budget = QueryBudget(1000, self.event, now=lambda: self.clock[0])

    def __call__(self):
        self.calls += 1
        if self.calls == self.stop_at:
            if self.cancel:
                self.event.set()
            else:
                self.clock[0] += 10.0  # ten seconds past a one second deadline
        self.budget.checkpoint()


@pytest.mark.parametrize("arm", ARMS)
def test_a_deadline_or_cancellation_ends_every_walking_arm_with_no_partial_result(engine, arm):
    _r, _ent, graph, seed, _names = decoy_world(engine, 10)
    full = Probe(0, cancel=True)
    graph_arms.walk(arm, engine.registry, graph, seed, full)
    assert full.calls >= 3  # control: the walk really consults the checkpoint as it works
    for stop_at in (1, full.calls // 2, full.calls):
        for cancel, code in ((True, "QUERY_CANCELLED"), (False, "QUERY_DEADLINE")):
            probe = Probe(stop_at, cancel=cancel)
            with pytest.raises(NornError) as stopped:
                graph_arms.walk(arm, engine.registry, graph, seed, probe)
            assert stopped.value.code == code
            assert probe.calls == stop_at  # no further work after the stopping call


def test_a_deadline_or_cancellation_ends_the_explanation_before_any_path_is_returned(engine):
    receipts, ent, _graph, _seed, (seed_name, _m, target) = decoy_world(engine, 5)
    graph = build_graph(engine.registry)
    run = run_bfs(graph, seed_of(engine, ent[seed_name]))
    candidates = path_candidates(engine.registry, graph, run)
    released = {source_id(engine, receipts, target)}
    epoch = engine.access.check("READ")
    proposals = [("G1", run, candidates)]
    counter = Probe(0, cancel=True)
    ok = explain(engine.registry, graph, proposals, released, epoch=epoch, checkpoint=counter)
    assert ok.sources and counter.calls >= 2  # control: one checkpoint per re-read edge
    for cancel, code in ((True, "QUERY_CANCELLED"), (False, "QUERY_DEADLINE")):
        probe = Probe(2, cancel=cancel)
        with pytest.raises(NornError) as stopped:
            explain(engine.registry, graph, proposals, released, epoch=epoch, checkpoint=probe)
        assert stopped.value.code == code and probe.calls == 2
    assert json.dumps(ok.payload())  # the completed explanation is a plain, serialisable record
