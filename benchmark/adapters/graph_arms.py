"""The graph arm ledger G0 to G7 and the one walk dispatch behind it (P06-T07).

Each arm is a declaration, not a mechanism: which seed channels it asks the recall owners for, which
walk it runs from that seed, and whether it is supported at all. Every graph arm walks the same
eligible graph with the frozen walk settings of T04 to T06 and its proposals are fused with G0's
pool by the one conventional rule, so the seed channels (G3 versus G5 and G6) and the walk (G1 to
G4) are the only things an arm changes. G7, the optional learned recurrent model, is declared and
stays disabled: it names no module, builds no seed and runs no walk (ADR-0029 P06-Q6).

Nothing here reads a gold graph, a hidden label or a credential, and nothing falls back: an arm that
cannot run for want of a model or a channel raises, it is never answered by another arm.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from norn.contracts.errors import NornError, require
from norn.graph.adjacency import Graph
from norn.graph.bfs import Limits, bfs, path_candidates
from norn.graph.heat import HeatLimits, heat
from norn.graph.paths import damped_paths
from norn.graph.ppr import PprLimits, activation_candidates, ppr
from norn.graph.seeds import CONVENTIONAL, DENSE_ONLY, Seed
from norn.retrieval.contracts import RecallRequest
from norn.retrieval.seed_channels import build_seed

SUPPORTED = "SUPPORTED"
NOT_SUPPORTED = "FEATURE_NOT_SUPPORTED"
EXACT_ONLY = ("exact",)
WALKS = ("bfs", "damped_paths", "ppr", "heat")


@dataclass(frozen=True)
class ArmSpec:
    arm_id: str
    summary: str
    status: str
    seed_channels: tuple[str, ...]  # empty: the arm builds no seed
    walk: str | None  # None: the arm runs no graph walk
    reason: str | None = None

    def record(self) -> dict[str, Any]:
        return {
            "arm": self.arm_id,
            "summary": self.summary,
            "status": self.status,
            "seed_channels": list(self.seed_channels),
            "walk": self.walk,
            "reason": self.reason,
        }


ARMS: dict[str, ArmSpec] = {
    spec.arm_id: spec
    for spec in (
        ArmSpec("G0", "conventional control: exact union, BM25 and dense T0", SUPPORTED, (), None),
        ArmSpec("G1", "G0 plus bounded BFS", SUPPORTED, CONVENTIONAL, "bfs"),
        ArmSpec("G2", "G0 plus damped best paths", SUPPORTED, CONVENTIONAL, "damped_paths"),
        ArmSpec("G3", "G0 plus seeded PPR", SUPPORTED, CONVENTIONAL, "ppr"),
        ArmSpec("G4", "G0 plus heat-kernel propagation", SUPPORTED, CONVENTIONAL, "heat"),
        ArmSpec("G5", "G3 from the dense T0 seed channel alone", SUPPORTED, DENSE_ONLY, "ppr"),
        ArmSpec("G6", "G3 from the exact seed channel alone", SUPPORTED, EXACT_ONLY, "ppr"),
        ArmSpec(
            "G7",
            "optional learned recurrent associative model",
            NOT_SUPPORTED,
            (),
            None,
            "NO_STATE_UPDATE_RULE_PATTERN_STORE_OR_TRAINING_APPROVED",
        ),
    )
}
WALK_ARMS = tuple(a for a, s in ARMS.items() if s.status == SUPPORTED and s.walk is not None)


def spec_of(arm_id: str) -> ArmSpec:
    require(arm_id in ARMS, "UNKNOWN_GRAPH_ARM")
    return ARMS[arm_id]


def capability(arm_id: str) -> dict[str, Any]:
    """The public ledger line of one arm; an unsupported arm says so and why."""
    return spec_of(arm_id).record()


def matrix() -> list[dict[str, Any]]:
    return [ARMS[a].record() for a in ARMS]


def require_supported(arm_id: str) -> ArmSpec:
    spec = spec_of(arm_id)
    if spec.status != SUPPORTED:
        raise NornError(NOT_SUPPORTED)
    return spec


def seed_for(engine: Any, request: RecallRequest, arm_id: str) -> Seed:
    """The seed of one walking arm over exactly its declared channels.

    A dense arm on an engine without the pinned local models raises ``LOCAL_MODELS_NOT_ENABLED``;
    it is never answered from another channel."""
    spec = require_supported(arm_id)
    require(spec.walk is not None and bool(spec.seed_channels), "ARM_HAS_NO_SEED")
    return build_seed(engine, request, spec.seed_channels)


def walk(
    arm_id: str,
    registry: Any,
    graph: Graph,
    seed: Seed,
    checkpoint: Callable[[], None],
) -> dict[str, Any]:
    """One arm proposal from one seed on one graph: stored sources in rank order, and cost."""
    spec = require_supported(arm_id)
    require(spec.walk is not None, "ARM_HAS_NO_WALK")
    tick = time.perf_counter_ns()
    run: Any
    found: Sequence[Any]
    if spec.walk == "bfs":
        run = bfs(graph, seed, Limits(), checkpoint=checkpoint)
        found, nodes = path_candidates(registry, graph, run), len(run.steps)
    elif spec.walk == "damped_paths":
        run = damped_paths(graph, seed, Limits(), checkpoint=checkpoint)
        found, nodes = path_candidates(registry, graph, run), len(run.steps)
    elif spec.walk == "ppr":
        run = ppr(graph, seed, PprLimits(), checkpoint=checkpoint)
        found, nodes = activation_candidates(registry, graph, run), len(run.entries)
    else:
        require(spec.walk == "heat", "UNKNOWN_WALK")
        run = heat(graph, seed, HeatLimits(), checkpoint=checkpoint)
        found, nodes = activation_candidates(registry, graph, run), len(run.entries)
    return {
        "sources": [c.source_id for c in found],
        "cost": {
            "graph_ns": time.perf_counter_ns() - tick,
            "nodes": nodes,
            "edges": len(run.edges),
            "counters": dict(run.counters),
            "flags": list(run.flags),
            "unlinked": len(run.unlinked),
            "walk_digest": run.digest(),
        },
    }
