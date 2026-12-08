"""Untrusted proposals: a C1 count, and optionally a C2 generated sentence over it.

A generator is passed in by the caller. Without one no provider call can happen. A generated
statement passes deterministic checks first and still needs a review before anyone reads it.
"""

import json
import re
from collections.abc import Callable
from typing import Any

from norn.consolidation.aggregates import REVISION, Aggregate, AggregateSpec, compute
from norn.contracts.errors import require
from norn.contracts.identity import canonical, stable_id
from norn.contracts.time import QueryClock, stamp
from norn.integration.engine import Engine

C2_REVISION = "c2-v1"
MAX_STATEMENT = 2000
Generator = Callable[[str], str]
# Frozen before any generated summary: wording that claims a cause.
CAUSAL = re.compile(
    r"\b(cause[sd]?|causing|because|due to|le[ad]ds? to|result(s|ed)? in|responsible for|"
    r"drives?|drove|triggers?|triggered|makes?|made)\b",
    re.IGNORECASE,
)
WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
NUMBER = re.compile(r"\b(\d+|" + "|".join(WORDS) + r")\b", re.IGNORECASE)
ALIAS = re.compile(r"\bS\d+\b")


def store(
    engine: Engine,
    kind: str,
    aggregate: Aggregate,
    statement: str | None,
    rejection: str | None = None,
) -> str:
    """Insert a proposal and its support set once; repeating it returns the same id.

    ``rejection`` writes the rejecting review in the same transaction, so a failed statement never
    exists in a state that could be approved.
    """
    ns = engine.access.ns
    spec = aggregate.spec.payload()
    result_digest = aggregate.result_digest()
    proposal = stable_id("proposal", ns, kind, canonical(spec), result_digest, statement or "")
    with engine.db.transaction() as connection:
        engine.access.check("WRITE")
        if connection.execute(
            "SELECT 1 FROM consolidation_proposals WHERE ns=? AND id=?", (ns, proposal)
        ).fetchone():
            return proposal
        seq = connection.execute("SELECT commit_seq FROM namespaces WHERE ns=?", (ns,)).fetchone()[
            0
        ]
        connection.execute(
            "INSERT INTO consolidation_proposals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                ns,
                proposal,
                kind,
                REVISION if kind == "C1" else C2_REVISION,
                spec["scope"],
                spec["predicate"],
                spec["window_start"],
                spec["window_end"],
                seq,
                result_digest,
                statement,
                engine.access.host.principal,
                stamp(engine.db.clock()),
            ),
        )
        connection.executemany(
            "INSERT INTO consolidation_supports VALUES(?,?,?,?,?,?)",
            [
                (ns, proposal, s.atom_id, s.event_id, s.origin_group, s.role)
                for s in aggregate.supports
            ],
        )
        if rejection is not None:
            connection.execute(
                "INSERT INTO consolidation_reviews VALUES(?,?,'REJECTED',?,?,?)",
                (ns, proposal, engine.access.host.principal, engine.db.now(), rejection),
            )
    return proposal


def propose(engine: Engine, spec: AggregateSpec, clock: QueryClock) -> str:
    aggregate = compute(engine, spec, clock)
    require(bool(aggregate.supports), "NOT_ESTABLISHED")
    return store(engine, "C1", aggregate, None)


def prompt_for(aggregate: Aggregate) -> tuple[str, dict[str, str]]:
    """The C1 counts and the cited texts under short aliases; nothing else is sent."""
    aliases = {f"S{i + 1}": s.atom_id for i, s in enumerate(aggregate.supports)}
    named = {atom: alias for alias, atom in aliases.items()}
    result = aggregate.result()
    facts = {
        "predicate": result["spec"]["predicate"],
        "distinct_sources": result["denominator"],
        "values": result["values"],
        "exceptions": [named[a] for a in result["exceptions"]],
        "unknown": [named[a] for a in result["unknown"]],
    }
    reports = [{"id": named[s.atom_id], "text": s.text} for s in aggregate.supports]
    text = (
        "Summarize these reports in one or two sentences for a reviewer.\n"
        "Rules: state only what the counts show. Claim no cause. Mention every exception. "
        "Use no number that is not in COUNTS. Use no dates or identifiers in the statement.\n"
        'Answer with JSON only: {"statement": "...", "cites": ["S1", ...]} where cites lists '
        "every report you rely on, including every exception.\n"
        f"COUNTS: {json.dumps(facts, sort_keys=True)}\n"
        f"REPORTS: {json.dumps(reports)}"
    )
    return text, aliases


def check(raw: str, aggregate: Aggregate, aliases: dict[str, str]) -> tuple[str | None, list[str]]:
    """Return the statement and the reasons it fails; no reasons means it may be reviewed."""
    try:
        data = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
        statement, cites = data["statement"], data["cites"]
    except ValueError, KeyError, TypeError:
        return None, ["INVALID_JSON"]
    # Explicit tests, not asserts: the reply is untrusted and ``python -O`` strips asserts.
    if not (isinstance(statement, str) and 0 < len(statement) <= MAX_STATEMENT):
        return None, ["INVALID_JSON"]
    if not (isinstance(cites, list) and all(isinstance(c, str) for c in cites)):
        return None, ["INVALID_JSON"]
    reasons = []
    if not cites or any(c not in aliases for c in cites):
        reasons.append("UNKNOWN_SOURCE")
    cited = {aliases[c] for c in cites if c in aliases}
    if not set(aggregate.ids("EXCEPTION")) <= cited:
        reasons.append("MISSING_EXCEPTION")
    if CAUSAL.search(statement):
        reasons.append("CAUSAL_WORDING")
    allowed = {aggregate.denominator, *(n for _, n in aggregate.values)}
    allowed |= {len(aggregate.ids(r)) for r in ("EXCEPTION", "UNKNOWN", "CONFLICT")}
    for found in NUMBER.findall(ALIAS.sub(" ", statement)):
        number = int(found) if found.isdigit() else WORDS.index(found.lower())
        if number not in allowed:
            reasons.append("UNSUPPORTED_NUMBER")
            break
    return statement, reasons


def summarize(
    engine: Engine, spec: AggregateSpec, clock: QueryClock, generator: Generator | None
) -> dict[str, Any]:
    """Ask the generator once; keep failures as rejected history, never as servable text."""
    require(generator is not None, "FEATURE_NOT_SUPPORTED")
    assert generator is not None
    aggregate = compute(engine, spec, clock)
    require(bool(aggregate.supports), "NOT_ESTABLISHED")
    text, aliases = prompt_for(aggregate)
    raw = generator(text)
    statement, reasons = check(raw, aggregate, aliases)
    kept = statement if statement is not None else raw[:MAX_STATEMENT] or "(empty)"
    failed = "CHECK:" + ",".join(reasons) if reasons else None
    proposal = store(engine, "C2", aggregate, kept, failed)
    return {"proposal": proposal, "passed": not reasons, "reasons": reasons, "statement": statement}
