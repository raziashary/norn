"""Independent release of graph-proposed evidence with a checked diagnostic path (P06-T08).

The consumer is the recall owner's own packet: the walks propose sources, the packet decides what is
released, and the explanation describes only released sources after re-reading current canonical
state for every edge. A failed check raises and leaves no partial explanation.
"""

import json
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import pytest
from conftest import clock
from test_graph_paths import FROM, REVISION, name_of, seed_of, world
from test_graph_seeds import entity_with_key
from test_relation_extraction import built

from benchmark.runs.graph_pilot import graph_hits
from norn.canonical.identity import review_identity
from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import NornError
from norn.contracts.time import stamp
from norn.extraction.relations import TRACK_TEXT, extract_relations
from norn.graph.adjacency import build_graph, write_edge
from norn.graph.bfs import bfs, path_candidates
from norn.graph.contracts import EdgeSpec, NodeRef
from norn.graph.explain import _Checker, _path_of, explain
from norn.graph.paths import damped_paths
from norn.graph.ppr import activation_candidates, ppr
from norn.retrieval import exact
from norn.retrieval.contracts import RecallRequest
from norn.retrieval.service import RecallView, assemble_hits

HIDDEN = "secret"
SPECS = [
    ("rel2", "Rel-two", "Rel-two is registered and active. [key:rel.r2000001]", "rel.r2000001"),
    ("rel1", "Rel-one", "Rel-one is registered and active. [key:rel.r1000001]", "rel.r1000001"),
    ("api", "Svc-api", "Svc-api depends on rel.r2000001. [key:svc.api00001]", "svc.api00001"),
    ("web", "Svc-web", "Svc-web depends on svc.api00001. [key:svc.web00001]", "svc.web00001"),
    ("old", "Svc-old", "Svc-old depends on rel.r1000001. [key:svc.old00001]", "svc.old00001"),
]


def source_id(engine, receipts, name):
    """The log an atom came from, read from the rows so it also names an already hidden source."""
    row = engine.db.connection.execute(
        "SELECT v.source_id FROM atoms a JOIN source_spans s "
        "ON a.ns=s.ns AND a.source_span_id=s.id JOIN source_versions v "
        "ON s.ns=v.ns AND s.version_id=v.id WHERE a.id=?",
        (receipts[name]["atom_ids"][0],),
    ).fetchone()
    return str(row[0])


def unlock(engine, *tables):
    """Forge a canonical row in this isolated test store: drop that table's update guard."""
    for table in tables:
        engine.db.connection.execute(f'DROP TRIGGER IF EXISTS "immutable_{table}_UPDATE"')
    engine.db.connection.execute("PRAGMA foreign_keys=OFF")


def rollback_world(engine, *, hide=("old", "rel1")):
    """A service chain web -> api -> release two, and an older chain hidden from the principal."""
    receipts = built(engine, SPECS)
    for name in hide:
        engine.access.set_scope(source_id(engine, receipts, name), HIDDEN)
    if hide:
        engine.access.grant("operator", "READ", revoke=True, scope=HIDDEN)
    extract_relations(engine.registry, TRACK_TEXT)
    return receipts


def released_packet(engine, request, proposed):
    """The recall owner's evidence for a graph proposal: its own checks decide what is released."""
    budget = QueryBudget(120_000, Event())
    with budget.sqlite_guard(engine.db.connection):
        epoch = engine.access.check("READ")
        corpus = exact.eligible(engine, request, budget.checkpoint)
        hits = graph_hits(corpus, proposed)
        data, verified = assemble_hits(
            engine, request, hits, corpus.snapshot, epoch, budget, {}, complete=corpus.complete
        )
        packet = RecallView(engine, request, verified, corpus.snapshot, epoch, data).serialize()
    released = {
        str(engine.registry.source_for_atom(r["atom_id"])["source_id"]) for r in packet["evidence"]
    }
    return epoch, released


def walk_bfs(engine, key):
    graph = build_graph(engine.registry)
    seed = seed_of(engine, entity_with_key(engine, key))
    run = bfs(graph, seed)
    return graph, run, path_candidates(engine.registry, graph, run)


def test_a_rollback_chronology_releases_the_exact_authorized_logs_with_a_checked_path(engine):
    receipts = rollback_world(engine)
    graph, run, candidates = walk_bfs(engine, "svc.web00001")
    proposed = [c.source_id for c in candidates]
    expected = {source_id(engine, receipts, n) for n in ("web", "api", "rel2")}
    assert set(proposed) == expected  # the hidden older chain is not even proposed
    request = RecallRequest("rollback", clock())
    epoch, released = released_packet(engine, request, proposed)
    assert released == expected  # the packet is the consumer: it decides what is released
    result = explain(
        engine.registry,
        graph,
        [("G1", run, candidates)],
        released,
        epoch=epoch,
        valid_at=stamp(clock().knowledge_at),
    )
    by_source = {s.source_id: s for s in result.sources}
    assert set(by_source) == expected
    reached = by_source[source_id(engine, receipts, "rel2")]
    assert [s.relation for s in reached.steps] == ["REQUIRES", "REQUIRES"]
    api = entity_with_key(engine, "svc.api00001")
    web = entity_with_key(engine, "svc.web00001")
    rel2 = entity_with_key(engine, "rel.r2000001")
    assert reached.anchor == web and reached.node == NodeRef("entity", rel2)
    assert [(s.source.id, s.target.id) for s in reached.steps] == [(web, api), (api, rel2)]
    # Each edge is supported by the log that states it, not by the release's defining source.
    assert [s.supports[0][0] for s in reached.steps] == [
        source_id(engine, receipts, "web"),
        source_id(engine, receipts, "api"),
    ]
    assert {s.label for src in result.sources for s in src.steps} == {"DOCUMENT_ASSERTION"}
    assert not any(s.causal for src in result.sources for s in src.steps)
    assert all(s.proposed_by == ("G1",) for s in result.sources)
    # Canaries: nothing of the hidden chain is in the explanation, as bytes or as an identifier.
    text = json.dumps(result.payload())
    for name in ("old", "rel1"):
        assert source_id(engine, receipts, name) not in text
    assert "rel.r1000001" not in text and "svc.old00001" not in text
    assert (
        result.digest()
        == explain(
            engine.registry,
            graph,
            [("G1", run, candidates)],
            released,
            epoch=epoch,
            valid_at=stamp(clock().knowledge_at),
        ).digest()
    )


def test_only_released_sources_are_explained_and_walks_are_unioned_in_priority_order(engine):
    receipts = rollback_world(engine)
    graph = build_graph(engine.registry)
    seed = seed_of(engine, entity_with_key(engine, "svc.web00001"))
    first = bfs(graph, seed)
    second = ppr(graph, seed)
    one = path_candidates(engine.registry, graph, first)
    two = activation_candidates(engine.registry, graph, second)
    epoch = engine.access.check("READ")
    api_source = source_id(engine, receipts, "api")
    # The packet released only one source: the explanation has one entry, from both walks.
    result = explain(
        engine.registry,
        graph,
        [("G1", first, one), ("G3", second, two)],
        {api_source},
        epoch=epoch,
    )
    assert [s.source_id for s in result.sources] == [api_source]
    assert result.sources[0].proposed_by == ("G1", "G3")  # first walk explains, both are named
    # A released source no walk proposed gets no entry (no evidence is added by an explanation).
    foreign = source_id(engine, receipts, "rel1")
    assert (
        explain(engine.registry, graph, [("G1", first, one)], {foreign}, epoch=epoch).sources == ()
    )
    # The activation path equals the traversal's path for the same source on a line.
    damped = damped_paths(graph, seed)
    candidates = path_candidates(engine.registry, graph, damped)
    again = explain(engine.registry, graph, [("G2", damped, candidates)], {api_source}, epoch=epoch)
    assert [s.edge_id for s in again.sources[0].steps] == [
        s.edge_id for s in result.sources[0].steps
    ]


def test_a_walk_never_upgrades_a_hypothesis_to_a_cause(engine):
    receipts = built(
        engine,
        [
            (n, f"Svc-{n}", f"Svc-{n} is registered and active. [key:svc.{n}0001]", f"svc.{n}0001")
            for n in ("aa", "bb", "cc")
        ],
    )
    atoms = {n: receipts[n]["atom_ids"][0] for n in receipts}
    entity = entity_with_key(engine, "svc.aa0001")
    span = {n: str(engine.registry.source_for_atom(a)["id"]) for n, a in atoms.items()}

    def edge(relation, source, target, origin, supported=None):
        return EdgeSpec(
            relation, source, target, origin, "*", (supported or span["aa"],), FROM, REVISION
        )

    write_edge(
        engine.registry,
        edge(
            "RELATED_TO",
            NodeRef("entity", entity),
            NodeRef("atom", atoms["bb"]),
            "DOCUMENT_ASSERTION",
            span["bb"],
        ),
    )
    write_edge(
        engine.registry,
        edge(
            "HYPOTHESIZES_CAUSE",
            NodeRef("atom", atoms["bb"]),
            NodeRef("atom", atoms["cc"]),
            "HYPOTHESIS",
            span["cc"],
        ),
    )
    allow = frozenset({"RELATED_TO", "HYPOTHESIZES_CAUSE"})
    graph = build_graph(engine.registry)
    run = bfs(graph, seed_of(engine, entity), relations=allow)
    candidates = path_candidates(engine.registry, graph, run)
    assert NodeRef("atom", atoms["cc"]) in {c.node for c in candidates}  # the walk reaches it
    released = {c.source_id for c in candidates}
    epoch = engine.access.check("READ")
    result = explain(engine.registry, graph, [("G1", run, candidates)], released, epoch=epoch)
    steps = [s for src in result.sources for s in src.steps]
    cause = [s for s in steps if s.relation == "HYPOTHESIZES_CAUSE"]
    assert cause and {s.label for s in cause} == {"HYPOTHESIS"} and not any(s.causal for s in steps)
    assert "VERIFIED_CAUSE" not in {s.label for s in steps}
    # A stored hypothesis relabelled as a verified cause is refused, however it was reached.
    unlock(engine, "graph_edges")
    engine.db.connection.execute("PRAGMA ignore_check_constraints=ON")  # the forged rows
    # A hypothesis edge stored with a supported origin is refused too (no walk can promote it).
    engine.db.connection.execute(
        "UPDATE graph_edges SET epistemic='DOCUMENT_ASSERTION' "
        "WHERE relation_type='HYPOTHESIZES_CAUSE'"
    )
    promoted = build_graph(engine.registry)
    run = bfs(promoted, seed_of(engine, entity), relations=allow)
    candidates = path_candidates(engine.registry, promoted, run)
    with pytest.raises(NornError, match="CAUSE_LABEL_UPGRADED"):
        explain(
            engine.registry,
            promoted,
            [("G1", run, candidates)],
            {c.source_id for c in candidates},
            epoch=epoch,
        )
    engine.db.connection.execute(
        "UPDATE graph_edges SET epistemic='HYPOTHESIS' WHERE relation_type='HYPOTHESIZES_CAUSE'"
    )
    engine.db.connection.execute(
        "UPDATE graph_edges SET relation_type='VERIFIED_CAUSE' "
        "WHERE relation_type='HYPOTHESIZES_CAUSE'"
    )
    forged = build_graph(engine.registry)
    run = bfs(
        forged, seed_of(engine, entity), relations=frozenset({"RELATED_TO", "VERIFIED_CAUSE"})
    )
    candidates = path_candidates(engine.registry, forged, run)
    with pytest.raises(NornError, match="CAUSE_LABEL_UPGRADED"):
        explain(
            engine.registry,
            forged,
            [("G1", run, candidates)],
            {c.source_id for c in candidates},
            epoch=epoch,
        )
    # Control: a verified cause with a supported origin is reported as one.
    engine.db.connection.execute(
        "UPDATE graph_edges SET epistemic='DOCUMENT_ASSERTION' WHERE relation_type='VERIFIED_CAUSE'"
    )
    ok = build_graph(engine.registry)
    run = bfs(ok, seed_of(engine, entity), relations=frozenset({"RELATED_TO", "VERIFIED_CAUSE"}))
    candidates = path_candidates(engine.registry, ok, run)
    result = explain(
        engine.registry,
        ok,
        [("G1", run, candidates)],
        {c.source_id for c in candidates},
        epoch=epoch,
    )
    verified = [s for src in result.sources for s in src.steps if s.relation == "VERIFIED_CAUSE"]
    assert verified and all(s.causal and s.label == "VERIFIED_CAUSE" for s in verified)


def release_inputs(engine):
    receipts = rollback_world(engine)
    graph, run, candidates = walk_bfs(engine, "svc.web00001")
    released = {c.source_id for c in candidates}
    return receipts, graph, run, candidates, released, engine.access.check("READ")


def edge_ids(graph, run):
    return [s.edge_id for s in run.steps if s.edge_id]


def path_to(run, node):
    return next(s for s in run.steps if s.node == node)


def test_every_source_on_a_path_is_re_authorised_not_only_the_released_one(engine):
    receipts, graph, run, candidates, _released, epoch = release_inputs(engine)
    proposals = [("G1", run, candidates)]
    only = {source_id(engine, receipts, "rel2")}  # the packet released the end of the chain only
    result = explain(engine.registry, graph, proposals, only, epoch=epoch)
    assert [len(s.steps) for s in result.sources] == [2]  # control
    # Each edge of the path is stated by a log other than the released one; denying either log
    # after the walk refuses the explanation even though the released log itself is readable.
    for name in ("web", "api"):
        hidden = source_id(engine, receipts, name)
        engine.access.set_scope(hidden, HIDDEN)
        try:
            with pytest.raises(NornError) as denied:
                explain(engine.registry, graph, proposals, only, epoch=epoch)
            assert denied.value.code == "QUERY_SECURITY_CHANGED", name
        finally:
            engine.access.set_scope(hidden, "*")
    assert explain(engine.registry, graph, proposals, only, epoch=engine.access.check("READ"))


def test_a_revocation_during_the_explanation_is_caught_by_the_closing_recheck(engine, monkeypatch):
    receipts, graph, run, candidates, _released, epoch = release_inputs(engine)
    rel2, api = source_id(engine, receipts, "rel2"), source_id(engine, receipts, "api")
    original = _Checker.step
    calls = []

    def revoking(self, edge_id):
        record = original(self, edge_id)
        calls.append(edge_id)
        if len(calls) == 2:  # the last edge of the path has been checked; nothing is left to read
            engine.access.set_scope(api, HIDDEN)
        return record

    monkeypatch.setattr(_Checker, "step", revoking)
    with pytest.raises(NornError) as denied:
        explain(engine.registry, graph, [("G1", run, candidates)], {rel2}, epoch=epoch)
    assert denied.value.code == "QUERY_SECURITY_CHANGED" and len(calls) == 2


def test_an_inconsistent_proposal_or_graph_copy_is_refused(engine):
    receipts, graph, run, candidates, released, epoch = release_inputs(engine)
    web, api = source_id(engine, receipts, "web"), source_id(engine, receipts, "api")
    ending = next(c for c in candidates if c.source_id == api and c.edge_id)
    # Control: the edge that reached the api node cites the web log, so that claim is valid.
    cited = replace(ending, kind="EDGE_SUPPORT", source_id=web)
    assert explain(engine.registry, graph, [("G1", run, [cited])], {web}, epoch=epoch).sources
    # A candidate whose edge is not the end of the path walked to its node.
    other = next(c.edge_id for c in candidates if c.edge_id and c.edge_id != ending.edge_id)
    wrong_edge = replace(ending, edge_id=other)
    with pytest.raises(NornError, match="PATH_DOES_NOT_REACH_CANDIDATE"):
        explain(engine.registry, graph, [("G1", run, [wrong_edge])], {api}, epoch=epoch)
    # A candidate that names a source its edge does not cite.
    wrong_source = replace(
        ending, kind="EDGE_SUPPORT"
    )  # claims the api log, which it does not cite
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        explain(engine.registry, graph, [("G1", run, [wrong_source])], {api}, epoch=epoch)
    # A graph copy whose support names another log than the span lies in.
    edge = graph.edge(ending.edge_id)
    forged = replace(edge, supports=(replace(edge.supports[0], source_id=api),))
    graph._by_id[edge.id] = forged
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        explain(engine.registry, graph, [("G1", run, [ending])], {api}, epoch=epoch)


def test_a_node_whose_kind_changed_is_refused_and_activation_paths_match_traversal(engine):
    receipts, graph, run, candidates, _released, epoch = release_inputs(engine)
    rel2 = source_id(engine, receipts, "rel2")
    seed = seed_of(engine, entity_with_key(engine, "svc.web00001"))
    activation = ppr(graph, seed)
    mass = activation_candidates(engine.registry, graph, activation)
    walked = explain(engine.registry, graph, [("G1", run, candidates)], {rel2}, epoch=epoch)
    carried = explain(engine.registry, graph, [("G3", activation, mass)], {rel2}, epoch=epoch)
    assert [s.edge_id for s in carried.sources[0].steps] == [
        s.edge_id for s in walked.sources[0].steps
    ]
    assert (
        len(carried.sources[0].steps) == 2 and carried.sources[0].anchor == walked.sources[0].anchor
    )
    unlock(engine, "objects")
    api_entity = entity_with_key(engine, "svc.api00001")
    engine.db.connection.execute("PRAGMA ignore_check_constraints=ON")
    engine.db.connection.execute("UPDATE objects SET kind='source' WHERE id=?", (api_entity,))
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        explain(engine.registry, graph, [("G1", run, candidates)], {rel2}, epoch=epoch)


def test_an_edge_changed_after_the_walk_is_refused_not_described(engine):
    _r, graph, run, candidates, released, epoch = release_inputs(engine)
    proposals = [("G1", run, candidates)]
    assert explain(engine.registry, graph, proposals, released, epoch=epoch).sources  # control
    target = edge_ids(graph, run)[0]
    unlock(engine, "graph_edges", "graph_edge_support")
    for column, value in (("epistemic", "USER_REPORTED"), ("valid_from", "2025-01-01T00:00:00Z")):
        before = engine.db.connection.execute(
            f"SELECT {column} FROM graph_edges WHERE id=?", (target,)
        ).fetchone()[0]
        engine.db.connection.execute(
            f"UPDATE graph_edges SET {column}=? WHERE id=?", (value, target)
        )
        with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
            explain(engine.registry, graph, proposals, released, epoch=epoch)
        engine.db.connection.execute(
            f"UPDATE graph_edges SET {column}=? WHERE id=?", (before, target)
        )
    assert explain(engine.registry, graph, proposals, released, epoch=epoch).sources
    # A support moved to another span of another source no longer matches the graph's copy.
    other = engine.db.connection.execute(
        "SELECT id FROM source_spans WHERE id NOT IN (SELECT span_id FROM graph_edge_support) "
        "ORDER BY id LIMIT 1"
    ).fetchone()[0]
    engine.db.connection.execute(
        "UPDATE graph_edge_support SET span_id=? WHERE edge_id=?", (other, target)
    )
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        explain(engine.registry, graph, proposals, released, epoch=epoch)


def test_an_edge_not_valid_at_the_evaluation_time_is_refused(engine):
    _r, graph, run, candidates, released, epoch = release_inputs(engine)
    proposals = [("G1", run, candidates)]
    assert explain(
        engine.registry,
        graph,
        proposals,
        released,
        epoch=epoch,
        valid_at="2099-01-01T00:00:00+00:00",
    ).sources  # the stored windows open at recording and never close
    unlock(engine, "graph_edges")
    engine.db.connection.execute("UPDATE graph_edges SET valid_to='2098-01-01T00:00:00Z'")
    stale = build_graph(engine.registry)
    run = bfs(stale, seed_of(engine, entity_with_key(engine, "svc.web00001")))
    candidates = path_candidates(engine.registry, stale, run)
    with pytest.raises(NornError, match="GRAPH_EDGE_NOT_VALID_AT"):
        explain(
            engine.registry,
            stale,
            [("G1", run, candidates)],
            {c.source_id for c in candidates},
            epoch=epoch,
            valid_at="2099-01-01T00:00:00+00:00",
        )


def test_a_revocation_or_epoch_change_after_the_walk_raises_without_a_partial_path(engine):
    receipts, graph, run, candidates, released, epoch = release_inputs(engine)
    proposals = [("G1", run, candidates)]
    assert explain(engine.registry, graph, proposals, released, epoch=epoch).sources  # control
    api = source_id(engine, receipts, "api")
    engine.access.set_scope(api, HIDDEN)  # the support of a path edge is now label-denied
    try:
        with pytest.raises(NornError) as denied:
            explain(engine.registry, graph, proposals, released, epoch=epoch)
        assert denied.value.code == "QUERY_SECURITY_CHANGED"
        assert api not in str(denied.value) and "svc.api00001" not in str(denied.value)
    finally:
        engine.access.set_scope(api, "*")
    # A stale epoch alone is refused even when nothing was denied.
    with pytest.raises(NornError) as stale:
        explain(engine.registry, graph, proposals, released, epoch=epoch - 1)
    assert stale.value.code == "QUERY_SECURITY_CHANGED"


@pytest.mark.parametrize("relation", ["MENTIONS", "PART_OF_EVENT", "OBSERVED_IN"])
def test_each_structural_relation_is_re_derived_from_the_rows_it_came_from(engine, relation):
    receipts = rollback_world(engine, hide=())
    graph = build_graph(engine.registry)
    edge = next(e for e in graph.edges if not e.stored and e.relation == relation)
    connection = engine.db.connection
    checker = _Checker(engine.registry, graph, engine.access.check("READ"), None)
    assert checker.step(edge.id).label == "STRUCTURAL"  # control: the rows still say so
    unlock(engine, "atoms")
    row = connection.execute(
        "SELECT source_span_id,object_ref FROM atoms WHERE id=?", (edge.source.id,)
    ).fetchone()
    if relation == "MENTIONS":
        forged = "UPDATE atoms SET subject_ref='entity_x', object_ref=? WHERE id=?"
        values = (None if row["object_ref"] is None else "entity_y", edge.source.id)
    elif relation == "PART_OF_EVENT":
        forged, values = "UPDATE atoms SET event_id='event_x' WHERE id=?", (edge.source.id,)
    else:  # OBSERVED_IN: the graph copy now says the atom was observed in another log
        other = connection.execute(
            "SELECT id FROM sources WHERE id<>? LIMIT 1", (edge.target.id,)
        ).fetchone()[0]
        graph._by_id[edge.id] = replace(edge, target=NodeRef("source", other))
        forged, values = None, ()
    if forged:
        connection.execute(forged, values)
    fresh = _Checker(engine.registry, graph, engine.access.check("READ"), None)
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        fresh.step(edge.id)
    assert receipts  # the world was built through the real extraction path


def test_an_identity_link_is_re_derived_from_its_review_decision(engine):
    names = [name_of(i) for i in range(2)]
    receipts, ent, _span = world(engine, names, [])
    a, alias = names
    review_identity(engine.registry, ent[a], ent[alias], "SAME_AS", receipts[a]["atom_ids"][0])
    graph = build_graph(engine.registry)
    link = next(e for e in graph.edges if e.relation == "IDENTITY_LINK")
    checker = _Checker(engine.registry, graph, engine.access.check("READ"), None)
    assert checker.step(link.id).label == "STRUCTURAL"
    unlock(engine, "identity_events")
    engine.db.connection.execute("PRAGMA ignore_check_constraints=ON")
    engine.db.connection.execute("UPDATE identity_events SET decision='DIFFERENT_FROM'")
    fresh = _Checker(engine.registry, graph, engine.access.check("READ"), None)
    with pytest.raises(NornError, match="GRAPH_EDGE_CHANGED"):
        fresh.step(link.id)


def test_explain_imports_nothing_from_the_benchmark():
    import ast
    from pathlib import Path

    from norn.graph import explain as module

    tree = ast.parse(Path(module.__file__).read_text("utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported and not [m for m in imported if m.startswith("benchmark")]


def test_an_activation_pointer_cycle_is_refused_not_reported_as_a_path(engine):
    names = [name_of(i) for i in range(2)]
    a, b = names
    _r, ent, _span = world(engine, names, [(a, b)])
    graph = build_graph(engine.registry)
    edge = next(e for e in graph.edges if e.stored and e.source.id == ent[a])
    node_a, node_b = NodeRef("entity", ent[a]), NodeRef("entity", ent[b])
    candidate = SimpleNamespace(node=node_b)

    def run(a_via):
        return SimpleNamespace(
            entries=[
                SimpleNamespace(node=node_b, via_edge=edge.id),
                SimpleNamespace(node=node_a, via_edge=a_via),
            ]
        )

    anchor, path = _path_of(run(None), graph, candidate)  # the control: a real path to the seed
    assert (anchor, path) == (ent[a], (edge.id,))
    with pytest.raises(NornError, match="PATH_NOT_ACYCLIC"):
        _path_of(run(edge.id), graph, candidate)  # the seed's pointer leads back to b


def test_an_activation_pointer_out_of_the_activated_nodes_is_refused_not_anchored(engine):
    names = [name_of(i) for i in range(2)]
    a, b = names
    _r, ent, _span = world(engine, names, [(a, b)])
    graph = build_graph(engine.registry)
    edge = next(e for e in graph.edges if e.stored and e.source.id == ent[a])
    node_b = NodeRef("entity", ent[b])
    # b was reached through the edge from a, but a is not among the activated nodes: the walk
    # cannot show where the path starts, and b is not a seed anchor.
    run = SimpleNamespace(entries=[SimpleNamespace(node=node_b, via_edge=edge.id)])
    with pytest.raises(NornError, match="PATH_BROKEN"):
        _path_of(run, graph, SimpleNamespace(node=node_b))
