"""Independent release of graph-proposed evidence with a diagnostic path (P06-T08).

A walk proposes sources and a best path to each; it never decides what is released. This module
takes the proposals of one or more walks, keeps only the sources the recall owner actually released,
and re-reads current canonical state for every edge of every path before describing it: the edge row
itself (relation, epistemic origin, endpoints and every support), the current security epoch and
object eligibility of the edge, both endpoints and each support source, and the edge's validity
window. Nothing is taken from the walk or the in-memory graph on trust.

Any failed re-check raises and returns no partial explanation, so a count, a flag or a path text
cannot reveal what was denied, revoked or changed since the graph was built. A relation labelled a
hypothesis is reported as a hypothesis whatever its activation or rank: the score never appears in
the record, and a cause is reported only for a verified-cause edge with a supported origin.

The explanation is a diagnostic read of the strongest path, not the evidence: the host's evidence is
the packet assembled by the recall owner, and an explanation never adds a source to it.
"""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from norn.canonical.registry import Registry
from norn.contracts.errors import require
from norn.contracts.identity import canonical, digest
from norn.graph.adjacency import Graph
from norn.graph.bfs import Candidate
from norn.graph.contracts import RELATIONS, SUPPORTED_ORIGINS, GraphEdge, NodeRef

MAX_PATH_STEPS = 64
HYPOTHESIS_ORIGINS = ("HYPOTHESIS", "MODEL_INFERENCE")
STRUCTURAL_RELATIONS = ("IDENTITY_LINK", "PART_OF_EVENT", "MENTIONS", "OBSERVED_IN")
EDGE_CHANGED = "GRAPH_EDGE_CHANGED"
NOT_VALID_AT = "GRAPH_EDGE_NOT_VALID_AT"
CAUSE_UPGRADED = "CAUSE_LABEL_UPGRADED"


@dataclass(frozen=True)
class StepRecord:
    """One re-verified edge of a path, in walk order from the seed anchor."""

    edge_id: str
    relation: str
    source: NodeRef
    target: NodeRef
    epistemic: str | None  # None for a structural edge derived from canonical records
    label: str  # STRUCTURAL, a stored origin, HYPOTHESIS or VERIFIED_CAUSE
    causal: bool
    supports: tuple[tuple[str, str], ...]  # (source id, span id)
    valid_from: str | None
    valid_to: str | None

    def payload(self) -> dict[str, Any]:
        return {
            "edge": self.edge_id,
            "relation": self.relation,
            "from": [self.source.kind, self.source.id],
            "to": [self.target.kind, self.target.id],
            "epistemic": self.epistemic,
            "label": self.label,
            "causal": self.causal,
            "supports": [list(s) for s in self.supports],
            "valid_from": self.valid_from,
            "valid_to": self.valid_to,
        }


@dataclass(frozen=True)
class SourceExplanation:
    source_id: str
    reason: str  # EDGE_SUPPORT or DEFINING_SOURCE, from the first walk that proposed it
    node: NodeRef
    anchor: str | None  # the seed anchor entity the strongest path starts at
    steps: tuple[StepRecord, ...]
    proposed_by: tuple[str, ...]  # walks that proposed this source, in proposal order

    def payload(self) -> dict[str, Any]:
        return {
            "source": self.source_id,
            "reason": self.reason,
            "node": [self.node.kind, self.node.id],
            "anchor": self.anchor,
            "steps": [s.payload() for s in self.steps],
            "proposed_by": list(self.proposed_by),
        }


@dataclass(frozen=True)
class Explanation:
    graph_digest: str
    snapshot_seq: int
    security_epoch: int
    valid_at: str | None
    sources: tuple[SourceExplanation, ...]

    def payload(self) -> dict[str, Any]:
        return {
            "graph_digest": self.graph_digest,
            "snapshot_seq": self.snapshot_seq,
            "security_epoch": self.security_epoch,
            "valid_at": self.valid_at,
            "sources": [s.payload() for s in self.sources],
        }

    def digest(self) -> str:
        return digest(canonical(self.payload()).encode())


def _path_of(run: Any, graph: Graph, candidate: Candidate) -> tuple[str | None, tuple[str, ...]]:
    """The anchor and edge ids of the strongest path to the candidate's node, from the walk."""
    node = candidate.node
    if hasattr(run, "steps"):  # a traversal keeps the exact edges of each path
        step = next((s for s in run.steps if s.node == node), None)
        require(step is not None, "PATH_NODE_UNKNOWN")
        assert step is not None
        return step.origin, tuple(step.path)
    entries = {e.node: e for e in run.entries}  # an activation keeps the arc that carried most mass
    require(node in entries, "PATH_NODE_UNKNOWN")
    chain: list[str] = []
    seen = {node}
    current = node
    while entries[current].via_edge is not None:
        require(len(chain) < MAX_PATH_STEPS, "PATH_TOO_LONG")
        edge = graph.edge(str(entries[current].via_edge))
        require(edge is not None, "PATH_EDGE_UNKNOWN")
        assert edge is not None
        previous = edge.source if edge.target == current else edge.target
        chain.append(edge.id)
        # Fail closed: the activation keeps no seed set, so a pointer that leads back (a seed that
        # most of its mass came back to through a symmetric link) or out of the activated nodes
        # cannot be told from a broken path and is refused rather than anchored at a guess.
        require(previous not in seen, "PATH_NOT_ACYCLIC")
        require(previous in entries, "PATH_BROKEN")
        seen.add(previous)
        current = previous
    anchor = current.id if current.kind == "entity" else None
    return anchor, tuple(reversed(chain))


def _instant(value: str) -> datetime:
    """An ISO instant with an offset or ``Z``; two spellings of one instant compare equal."""
    require(value.endswith("Z") or "+" in value, NOT_VALID_AT)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class _Checker:
    """Re-reads current canonical state; one instance per release, caching only within it."""

    def __init__(
        self,
        registry: Registry,
        graph: Graph,
        epoch: int,
        valid_at: str | None,
        checkpoint: Callable[[], None] | None = None,
    ):
        self.registry, self.graph, self.epoch, self.valid_at = registry, graph, epoch, valid_at
        self.checkpoint = checkpoint or (lambda: None)
        self.db, self.ns, self.access = registry.db.connection, registry.ns, registry.access
        self.done: dict[str, StepRecord] = {}

    def eligible(self, object_id: str) -> None:
        self.access.recheck("READ", self.epoch, object_id)

    def step(self, edge_id: str) -> StepRecord:
        if edge_id in self.done:
            return self.done[edge_id]
        self.checkpoint()  # the caller's deadline and cancellation reach every re-read edge
        edge = self.graph.edge(edge_id)
        require(edge is not None, EDGE_CHANGED)
        assert edge is not None
        self.eligible(edge.source.id)
        self.eligible(edge.target.id)
        if edge.stored:
            self.eligible(edge.id)
        for support in edge.supports:
            self.eligible(support.source_id)
            owner = self.db.execute(
                "SELECT v.source_id FROM source_spans s JOIN source_versions v "
                "ON s.ns=v.ns AND s.version_id=v.id WHERE s.ns=? AND s.id=?",
                (self.ns, support.span_id),
            ).fetchone()
            require(owner is not None and owner[0] == support.source_id, EDGE_CHANGED)
        self._same_node_kinds(edge)
        if edge.stored:
            self._stored(edge)
        else:
            self._structural(edge)
        causal = self._label(edge)
        label = "STRUCTURAL" if not edge.stored else self._name(edge)
        record = StepRecord(
            edge.id,
            edge.relation,
            edge.source,
            edge.target,
            edge.epistemic,
            label,
            causal,
            tuple((s.source_id, s.span_id) for s in edge.supports),
            edge.valid_from,
            edge.valid_to,
        )
        self.done[edge_id] = record
        return record

    def _same_node_kinds(self, edge: GraphEdge) -> None:
        for node in (edge.source, edge.target):
            row = self.db.execute(
                "SELECT kind FROM objects WHERE ns=? AND id=?", (self.ns, node.id)
            ).fetchone()
            require(row is not None and row[0] == node.kind, EDGE_CHANGED)

    def _stored(self, edge: GraphEdge) -> None:
        row = self.db.execute(
            "SELECT relation_type,epistemic,status,from_id,from_kind,to_id,to_kind,"
            "source_span_id,valid_from,valid_to,commit_seq FROM graph_edges WHERE ns=? AND id=?",
            (self.ns, edge.id),
        ).fetchone()
        require(row is not None, EDGE_CHANGED)
        assert row is not None
        spans = {str(row["source_span_id"])} | {
            str(r[0])
            for r in self.db.execute(
                "SELECT span_id FROM graph_edge_support WHERE ns=? AND edge_id=?",
                (self.ns, edge.id),
            )
        }
        require(
            (
                row["relation_type"],
                row["epistemic"],
                row["status"],
                (row["from_kind"], row["from_id"]),
                (row["to_kind"], row["to_id"]),
                row["valid_from"],
                row["valid_to"],
                row["commit_seq"],
                spans,
            )
            == (
                edge.relation,
                edge.epistemic,
                edge.status,
                (edge.source.kind, edge.source.id),
                (edge.target.kind, edge.target.id),
                edge.valid_from,
                edge.valid_to,
                edge.commit_seq,
                {s.span_id for s in edge.supports},
            ),
            EDGE_CHANGED,
        )
        require(row["status"] == "ACTIVE", EDGE_CHANGED)
        if self.valid_at is not None:
            at = _instant(self.valid_at)
            end = row["valid_to"]
            require(
                _instant(row["valid_from"]) <= at and (end is None or at < _instant(end)),
                NOT_VALID_AT,
            )

    def _structural(self, edge: GraphEdge) -> None:
        """A structural edge is a fact of the canonical rows it is derived from; re-derive it."""
        require(edge.relation in STRUCTURAL_RELATIONS, EDGE_CHANGED)
        support = edge.supports[0] if len(edge.supports) == 1 else None
        require(support is not None, EDGE_CHANGED)
        assert support is not None
        a, b = edge.source, edge.target
        if edge.relation == "IDENTITY_LINK":
            found = self.db.execute(
                "SELECT 1 FROM identity_events WHERE ns=? AND decision='SAME_AS' AND left_id=? "
                "AND right_id=? AND span_id=?",
                (self.ns, a.id, b.id, support.span_id),
            ).fetchone()
        elif edge.relation == "PART_OF_EVENT":
            found = self.db.execute(
                "SELECT 1 FROM atoms WHERE ns=? AND id=? AND event_id=? AND source_span_id=?",
                (self.ns, a.id, b.id, support.span_id),
            ).fetchone()
        elif edge.relation == "MENTIONS":
            found = self.db.execute(
                "SELECT 1 FROM atoms WHERE ns=? AND id=? AND source_span_id=? "
                "AND (subject_ref=? OR object_ref=?)",
                (self.ns, a.id, support.span_id, b.id, b.id),
            ).fetchone()
        else:  # OBSERVED_IN: the atom's own span lies in the named source
            found = self.db.execute(
                "SELECT 1 FROM atoms a JOIN source_spans s ON a.ns=s.ns AND a.source_span_id=s.id "
                "JOIN source_versions v ON s.ns=v.ns AND s.version_id=v.id "
                "WHERE a.ns=? AND a.id=? AND a.source_span_id=? AND v.source_id=?",
                (self.ns, a.id, support.span_id, b.id),
            ).fetchone()
        require(found is not None, EDGE_CHANGED)

    def _label(self, edge: GraphEdge) -> bool:
        """Whether the edge may be called a cause; a hypothesis is never upgraded by a walk."""
        relation = RELATIONS[edge.relation]
        if edge.relation == "HYPOTHESIZES_CAUSE":
            require(edge.epistemic in HYPOTHESIS_ORIGINS, CAUSE_UPGRADED)
        if relation.causal:
            require(edge.epistemic in SUPPORTED_ORIGINS, CAUSE_UPGRADED)
            return True
        return False

    @staticmethod
    def _name(edge: GraphEdge) -> str:
        if edge.relation == "HYPOTHESIZES_CAUSE":
            return "HYPOTHESIS"
        if edge.relation == "VERIFIED_CAUSE":
            return "VERIFIED_CAUSE"
        return str(edge.epistemic)


def explain(
    registry: Registry,
    graph: Graph,
    proposals: Sequence[tuple[str, Any, Sequence[Candidate]]],
    released: Collection[str],
    *,
    epoch: int,
    valid_at: str | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> Explanation:
    """Explain the released sources that the walks proposed, after re-verifying every path edge.

    ``proposals`` is ``(walk name, walk result, its candidates)`` in priority order; a source
    proposed by several walks is explained once from the first. ``released`` is the set of stored
    source ids in the recall owner's final evidence; a proposed source outside it is not explained
    and a released source no walk proposed gets no entry. Any failed check raises, and so does the
    optional ``checkpoint`` (query deadline or cancellation), before any partial result exists."""
    checker = _Checker(registry, graph, epoch, valid_at, checkpoint)
    wanted = set(released)
    first: dict[str, tuple[Any, Candidate]] = {}
    by: dict[str, list[str]] = {}
    for name, run, candidates in proposals:
        for candidate in candidates:
            if candidate.source_id not in wanted:
                continue
            by.setdefault(candidate.source_id, []).append(name)
            first.setdefault(candidate.source_id, (run, candidate))
    out: list[SourceExplanation] = []
    for source_id, (run, candidate) in first.items():
        checker.eligible(source_id)
        anchor, path = _path_of(run, graph, candidate)
        steps = tuple(checker.step(edge_id) for edge_id in path)
        if candidate.edge_id is not None:
            require(bool(path) and path[-1] == candidate.edge_id, "PATH_DOES_NOT_REACH_CANDIDATE")
            if candidate.kind == "EDGE_SUPPORT":
                edge = graph.edge(candidate.edge_id)
                require(
                    edge is not None and any(s.source_id == source_id for s in edge.supports),
                    EDGE_CHANGED,
                )
        out.append(
            SourceExplanation(
                source_id,
                candidate.kind,
                candidate.node,
                anchor,
                steps,
                tuple(dict.fromkeys(by[source_id])),
            )
        )
    registry.access.recheck("READ", epoch)
    return Explanation(graph.digest(), graph.snapshot.seq, epoch, valid_at, tuple(out))
