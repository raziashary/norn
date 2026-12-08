"""C1: deterministic typed counts over the atoms the caller can read at the query clock."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from norn.consolidation.independence import origin_groups
from norn.contracts.errors import NornError, require
from norn.contracts.identity import canonical, digest, label
from norn.contracts.time import QueryClock, aware, stamp
from norn.integration.engine import ASSERTING_ORIGINS, Engine

REVISION = "c1-v1"
MAX_SUPPORTS = 64
MAX_CANDIDATES = 1024
CAVEAT = "A count of reports is not a cause."
# An event the caller may not read, or one not yet known at the clock, is absent.
ABSENT = frozenset({"NOT_AUTHORIZED_OR_NOT_FOUND", "NOT_ESTABLISHED"})


@dataclass(frozen=True)
class AggregateSpec:
    scope: str
    predicate: str
    window_start: datetime
    window_end: datetime

    def __post_init__(self) -> None:
        label(self.scope)
        label(self.predicate)
        object.__setattr__(self, "window_start", aware(self.window_start))
        object.__setattr__(self, "window_end", aware(self.window_end))
        require(self.window_start < self.window_end, "INVALID_WINDOW")

    def payload(self) -> dict[str, str]:
        return {
            "scope": self.scope,
            "predicate": self.predicate,
            "window_start": stamp(self.window_start),
            "window_end": stamp(self.window_end),
        }


@dataclass(frozen=True)
class Support:
    atom_id: str
    event_id: str
    origin_group: str
    role: str
    text: str


@dataclass(frozen=True)
class Aggregate:
    spec: AggregateSpec
    supports: tuple[Support, ...]
    denominator: int
    values: tuple[tuple[str, int], ...]
    modal: str | None
    # The caller could not follow a copy link. It is not part of the result or its digest.
    partial: bool = False

    def ids(self, role: str) -> list[str]:
        return [s.atom_id for s in self.supports if s.role == role]

    def result(self) -> dict[str, Any]:
        return {
            "revision": REVISION,
            "spec": self.spec.payload(),
            "denominator": self.denominator,
            "values": [{"value": json.loads(v), "sources": n} for v, n in self.values],
            "modal": None if self.modal is None else json.loads(self.modal),
            "exceptions": self.ids("EXCEPTION"),
            "unknown": self.ids("UNKNOWN"),
            "conflicts": self.ids("CONFLICT"),
            "caveat": CAVEAT,
        }

    def result_digest(self) -> str:
        roles = [[s.atom_id, s.origin_group, s.role] for s in self.supports]
        return digest(canonical([self.result(), roles]).encode())


def candidates(engine: Engine, spec: AggregateSpec) -> list[tuple[str, str]]:
    """(event, atom) pairs of the predicate and scope that are in the window or undated.

    Denied and tombstoned sources are excluded before the limit, so they neither spend the budget
    nor show through it. ``Engine.read`` applies the full access rule afterwards.
    """
    rows = engine.db.connection.execute(
        "SELECT a.id,a.event_id FROM atoms a "
        "JOIN events e ON a.ns=e.ns AND a.event_id=e.id "
        "JOIN source_versions v ON e.ns=v.ns AND e.source_version=v.id "
        "WHERE a.ns=? AND a.predicate=? AND EXISTS (SELECT 1 FROM json_each(a.qualifiers) q "
        "WHERE json_extract(q.value,'$[0]')='scope' AND json_extract(q.value,'$[1]')=?) "
        "AND (json_extract(e.event_time,'$.start') IS NULL OR "
        "(json_extract(e.event_time,'$.start')>=? AND json_extract(e.event_time,'$.start')<?)) "
        "AND v.source_id NOT IN (SELECT value FROM json_each(?)) "
        "AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.ns=a.ns "
        "AND t.object_id IN (a.id,a.event_id,v.source_id)) "
        "ORDER BY a.id LIMIT ?",
        (
            engine.access.ns,
            spec.predicate,
            spec.scope,
            stamp(spec.window_start),
            stamp(spec.window_end),
            engine.access.labels.denied_sources_json("READ"),
            MAX_CANDIDATES + 1,
        ),
    ).fetchall()
    require(len(rows) <= MAX_CANDIDATES, "AGGREGATE_BUDGET")
    return [(row["event_id"], row["id"]) for row in rows]


def compute(
    engine: Engine,
    spec: AggregateSpec,
    clock: QueryClock,
    *,
    restrict: Iterable[tuple[str, str]] | None = None,
    group: bool = True,
) -> Aggregate:
    """Count distinct sources per value.

    ``restrict`` re-evaluates a stored support set and nothing newer; an unreadable member then
    raises instead of vanishing. ``group=False`` is the study's no-independence ablation.
    """
    engine.access.check("READ")
    pairs = candidates(engine, spec) if restrict is None else list(restrict)
    views: dict[str, dict[str, Any] | None] = {}
    undated: set[str] = set()
    current: list[tuple[str, str, str, str | None, str]] = []
    for event_id, atom_id in pairs:
        if event_id not in views:
            try:
                data = engine.read(event_id, clock).serialize()
                views[event_id] = {a["atom_id"]: a for a in data["atoms"]}
                if data["event_time"].get("start") is None:
                    undated.add(event_id)
            except NornError as error:
                if restrict is not None or error.code not in ABSENT:
                    raise
                views[event_id] = None
        atoms = views[event_id]
        if atoms is None:
            continue
        atom = atoms[atom_id]
        text = atom["citations"][0]["text"]
        if atom["origin"] not in ASSERTING_ORIGINS:
            continue
        if event_id in undated:
            # Its place in the window is unknown: listed, never counted. A replaced or
            # out-of-validity assertion is left out like a dated one.
            if atom["assertion_status"] in {"ACTIVE", "UNRESOLVED"} and atom["applicability"] in {
                "CURRENT",
                "CONFLICT",
                "UNKNOWN",
            }:
                current.append((atom_id, event_id, "UNKNOWN", None, text))
        elif atom["applicability"] == "CONFLICT":
            current.append((atom_id, event_id, "CONFLICT", None, text))
        elif atom["assertion_status"] == "UNRESOLVED" or atom["value"]["tag"] == "JSON_NULL":
            current.append((atom_id, event_id, "UNKNOWN", None, text))
        elif atom["assertion_status"] == "ACTIVE" and atom["applicability"] == "CURRENT":
            current.append((atom_id, event_id, "SUPPORT", canonical(atom["value"]), text))
    require(len(current) <= MAX_SUPPORTS, "AGGREGATE_BUDGET")
    partial = False
    if group:
        origins, partial = origin_groups(engine.registry, [c[0] for c in current])
    else:
        origins = {c[0]: c[0] for c in current}

    said: dict[str, set[str]] = {}
    for atom_id, _, role, value, _ in current:
        if role == "SUPPORT" and value is not None:
            said.setdefault(origins[atom_id], set()).add(value)
    split = {origin for origin, values in said.items() if len(values) > 1}
    counts: dict[str, int] = {}
    for origin, values in said.items():
        if origin not in split:
            (value,) = values
            counts[value] = counts.get(value, 0) + 1
    ranked = tuple(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
    modal = ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]) else None

    supports = []
    for atom_id, event_id, role, value, text in sorted(current):
        if role == "SUPPORT" and origins[atom_id] in split:
            role = "CONFLICT"
        elif role == "SUPPORT" and modal is not None and value != modal:
            role = "EXCEPTION"
        supports.append(Support(atom_id, event_id, origins[atom_id], role, text))
    return Aggregate(spec, tuple(supports), sum(counts.values()), ranked, modal, partial)
