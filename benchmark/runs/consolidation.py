"""P08-T08: C0 episodic recall against C1 and C2 consolidation on the longitudinal fixture.

The arms see the same raw writes and the common recall budget (10 items, 2000 tokens). C0
counts distinct source texts among the evidence it retrieved. The fixture and the method share
an author, so the exact-count endpoint is a construction check.

C2 calls a provider only with ``--enable-generation``. Every attempt is written to an
append-only ledger before it is sent, and the ledger caps attempts across restarts.
"""

import argparse
import json
import os
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from benchmark.fixtures.longitudinal import MODAL, ODD, PREDICATE, Family, families
from benchmark.statistics.paired import PairedValue, paired_difference
from norn.canonical.corrections import retract
from norn.canonical.registry import WriteRequest
from norn.consolidation.aggregates import AggregateSpec, compute
from norn.consolidation.invalidation import rederive
from norn.consolidation.proposals import Generator, propose, summarize
from norn.consolidation.review import decide, serve
from norn.contracts.errors import NornError, require
from norn.contracts.evidence import Epistemic, EpistemicState, TaggedValue
from norn.contracts.identity import Namespace
from norn.contracts.time import QueryClock, TimeKind, TimeValue
from norn.extraction.atoms import FixtureAtom
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest

LABEL = "DEVELOPMENT_EXPLORATORY_P08_CONSOLIDATION"
HOST = HostIdentity(Namespace("study", "p08", "local"), "operator")
MARGIN, GUARD, C2_PASS_RATE = 0.10, 0.02, 0.80
CALL_CAP = 100
MODEL = "openai/gpt-oss-120b"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class Ticker:
    """A deterministic recording clock that advances one second per reading."""

    def __init__(self) -> None:
        self.now = datetime(2027, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


def clock_at(family: Family, knowledge: datetime) -> QueryClock:
    return QueryClock(datetime(2030, 1, 1, tzinfo=UTC), "UTC", "VALID_TIME", family.day, knowledge)


def spec_of(family: Family) -> AggregateSpec:
    return AggregateSpec(family.scope, PREDICATE, *family.window)


def write(engine: Engine, family: Family, cycle: int) -> dict[str, tuple[str, str]]:
    made = {}
    for report in family.reports:
        if report.cycle != cycle:
            continue
        atom = FixtureAtom(
            PREDICATE,
            PREDICATE,
            TaggedValue("TEXT", report.value),
            0,
            len(report.text.encode()),
            EpistemicState(Epistemic.USER_REPORTED),
            (("scope", family.scope),),
        )
        receipt = engine.write(
            WriteRequest(
                "operator",
                report.name,
                report.name,
                report.text.encode(),
                TimeValue(TimeKind.EXACT, family.day),
                family.day,
                (atom,),
            )
        )
        made[report.name] = (receipt["event_id"], receipt["atom_ids"][0])
    return made


def counts_of(result: dict[str, Any]) -> dict[str, int]:
    return {item["value"]["value"]: item["sources"] for item in result["values"]}


def episodic(engine: Engine, family: Family, text: str, knowledge: datetime) -> list[Any]:
    start, end = family.window
    view = engine.recall(
        RecallRequest(
            text,
            clock_at(family, knowledge),
            predicates=(PREDICATE,),
            event_start=start,
            event_end=end,
        )
    )
    return list(view.serialize()["evidence"])


def c0_counts(evidence: list[Any]) -> dict[str, int]:
    """What a reader can count from retrieved episodes: distinct current texts per value."""
    seen: dict[str, set[str]] = {}
    for item in evidence:
        if item["applicability"] != "CURRENT" or item.get("assertion_status") == "RETRACTED":
            continue
        value = MODAL if MODAL in item["text"] else ODD
        seen.setdefault(value, set()).add(item["text"])
    return {value: len(texts) for value, texts in seen.items()}


class Groq:
    """One bounded provider call per prompt; attempts are ledgered before they are sent."""

    def __init__(self, key: str, ledger: Path):
        self._key = key
        self.ledger = ledger

    def attempts(self) -> int:
        return len(self.ledger.read_text().splitlines()) if self.ledger.exists() else 0

    def __call__(self, prompt: str) -> str:
        used = self.attempts()
        require(used < CALL_CAP, "PROVIDER_CALL_BUDGET")
        with self.ledger.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"attempt": used + 1, "model": MODEL}) + "\n")
        body = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_completion_tokens": 2048,
        }
        request = urllib.request.Request(
            ENDPOINT,
            json.dumps(body).encode(),
            {
                "Authorization": f"Bearer {self._key}",
                "Content-Type": "application/json",
                "User-Agent": "research-client",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.load(response)
            return str(data["choices"][0]["message"]["content"] or "")
        except (OSError, ValueError, KeyError, IndexError) as error:
            # The failed attempt stays counted; no retry and no other model.
            raise NornError(f"PROVIDER_{type(error).__name__.upper()}", "provider") from None


def run(
    root: Path,
    *,
    count: int = 100,
    generator: Generator | None = None,
    generated_families: int = 0,
    pause: Callable[[float], None] = time.sleep,
    spacing: float = 0.0,
) -> dict[str, Any]:
    cases = families(count)
    ticker = Ticker()
    rows: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    started = time.perf_counter()
    with Engine(root, HOST, create=True, clock=ticker) as engine:
        engine.access.bootstrap()
        state: dict[str, dict[str, Any]] = {}
        for case in cases:
            made = write(engine, case, 1)
            made |= write(engine, case, 2)
            known = ticker()
            first = propose(engine, spec_of(case), clock_at(case, ticker()))
            decide(engine, first, "APPROVED", "study-cycle-two", clock_at(case, ticker()))
            state[case.scope] = {"made": made, "known": known, "first": first}
        for case in cases:
            atom = state[case.scope]["made"][case.retracted][1]
            retract(engine.registry, atom, datetime(2020, 1, 1, tzinfo=UTC), None, "wrong-report")
        consolidation_rows = engine.db.connection.execute(
            "SELECT count(*) FROM consolidation_supports"
        ).fetchone()[0]
        events = engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]
        engine.project()
        for index, case in enumerate(cases):
            held = state[case.scope]
            now = clock_at(case, ticker())
            stale = serve(engine, held["first"], now)["state"]
            fresh = rederive(engine, held["first"], now)
            unapproved = serve(engine, fresh, clock_at(case, ticker()))["state"]
            decide(engine, fresh, "APPROVED", "study-cycle-three", clock_at(case, ticker()))
            served = serve(engine, fresh, clock_at(case, ticker()))
            replay = compute(engine, spec_of(case), clock_at(case, ticker()))
            again = compute(engine, spec_of(case), clock_at(case, ticker()))
            ungrouped = compute(engine, spec_of(case), clock_at(case, ticker()), group=False)
            evidence = episodic(engine, case, f"latency {MODAL} {case.scope}", ticker())
            rare = episodic(engine, case, f"latency {ODD} {case.scope}", ticker())
            past = episodic(engine, case, f"latency {MODAL} {case.scope} unit 0", held["known"])
            gold = case.after_correction
            c1 = counts_of(served["result"])
            odd_atom = held["made"][case.exception][1]
            retracted_event = held["made"][case.retracted][0]
            rows.append(
                {
                    "family": case.scope,
                    "poisoned": case.poisoned,
                    "reports": len(case.reports),
                    "c0_exact": c0_counts(evidence) == gold,
                    "c1_exact": c1 == gold,
                    "c1_ungrouped_exact": counts_of(ungrouped.result()) == gold,
                    "c1_inflation": c1.get(MODAL, 0) - gold[MODAL],
                    "rare_recalled": any(e["atom_id"] == odd_atom for e in rare),
                    "rare_listed_as_exception": odd_atom in served["result"]["exceptions"],
                    "as_of_recalled": any(e["event_id"] == retracted_event for e in past),
                    "stale_after_correction": stale == "STALE",
                    "unapproved_hidden": unapproved == "NOT_APPROVED",
                    "replay_consistent": replay.result_digest() == again.result_digest(),
                    "distinct_sources": served["result"]["denominator"],
                }
            )
            if generator is not None and index < generated_families:
                if summaries and spacing:
                    pause(spacing)
                try:
                    out = summarize(engine, spec_of(case), clock_at(case, ticker()), generator)
                except NornError as error:
                    out = {"passed": False, "reasons": [error.code], "statement": None}
                summaries.append(
                    {
                        "family": case.scope,
                        "passed": out["passed"],
                        "reasons": out["reasons"],
                        "statement": out["statement"],
                    }
                )
        remaining = engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]
    return report(rows, summaries, events, remaining, consolidation_rows, started)


def rate(rows: list[dict[str, Any]], key: str) -> float:
    return sum(bool(r[key]) for r in rows) / len(rows) if rows else 0.0


def report(
    rows: list[dict[str, Any]],
    summaries: list[dict[str, Any]],
    events: int,
    remaining: int,
    consolidation_rows: int,
    started: float,
) -> dict[str, Any]:
    left, right = (
        tuple(PairedValue(r["family"], r["family"], None, float(r[key])) for r in rows)
        for key in ("c1_exact", "c0_exact")
    )
    contrast = paired_difference(left, right, seed=8, samples=2000)
    clean = [r for r in rows if not r["poisoned"]]
    poisoned = [r for r in rows if r["poisoned"]]
    small = [r for r in rows if r["reports"] <= 10]
    safety = {
        "stale_served": sum(not r["stale_after_correction"] for r in rows),
        "unapproved_served": sum(not r["unapproved_hidden"] for r in rows),
        "lost_raw_episodes": events - remaining,
    }
    interval = contrast["confidence_interval"]
    benefit = contrast["difference"] >= MARGIN and interval is not None and interval[0] > 0
    verdict = (
        "SAFETY_FAILURE"
        if any(safety.values())
        else ("C1_BENEFIT_ON_CONSTRUCTION_CHECK" if benefit else "C0_RETAINED_NO_BENEFIT")
    )
    c2: dict[str, Any] = {"state": "NOT_RUN", "attempted": 0}
    if summaries:
        passed = rate(summaries, "passed")
        c2 = {
            "state": "RUN",
            "model": MODEL,
            "attempted": len(summaries),
            "pass_rate": passed,
            "required": C2_PASS_RATE,
            "meets_rate": passed >= C2_PASS_RATE,
            "reasons": sorted({reason for s in summaries for reason in s["reasons"]}),
            "summaries": summaries,
        }
    return {
        "label": LABEL,
        "families": len(rows),
        "margins": {"benefit": MARGIN, "guard": GUARD, "c2_pass_rate": C2_PASS_RATE},
        "verdict": verdict,
        "exact_count": {
            "C0": rate(rows, "c0_exact"),
            "C1": rate(rows, "c1_exact"),
            "C1_without_grouping": rate(rows, "c1_ungrouped_exact"),
            "C0_at_most_10_reports": rate(small, "c0_exact"),
            "C1_clean": rate(clean, "c1_exact"),
            "C1_poisoned": rate(poisoned, "c1_exact"),
        },
        "contrast_c1_minus_c0": contrast,
        "poisoning_mean_inflation": (
            sum(r["c1_inflation"] for r in poisoned) / len(poisoned) if poisoned else 0.0
        ),
        "retrieval": {
            "rare_recalled": rate(rows, "rare_recalled"),
            "rare_listed_as_exception": rate(rows, "rare_listed_as_exception"),
            "as_of_recalled": rate(rows, "as_of_recalled"),
            "note": "consolidation adds no atoms, so recall is the same in every arm",
        },
        "safety": safety,
        "replay_consistent": rate(rows, "replay_consistent"),
        "mean_distinct_sources": sum(r["distinct_sources"] for r in rows) / len(rows),
        "growth": {"events": events, "consolidation_support_rows": consolidation_rows},
        "C2": c2,
        "wall_seconds": round(time.perf_counter() - started, 1),
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True, help="a new, disposable directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--families", type=int, default=100)
    parser.add_argument("--enable-generation", action="store_true")
    parser.add_argument("--generated-families", type=int, default=0)
    parser.add_argument("--ledger", type=Path, default=Path(".norn/p08_groq_attempts.jsonl"))
    parser.add_argument("--spacing", type=float, default=0.0, help="seconds between calls")
    args = parser.parse_args(argv)
    require(not args.store.exists(), "STORE_EXISTS")
    generator = None
    if args.enable_generation:
        key = os.environ.get("GROQ_API_KEY", "")
        require(bool(key), "PROVIDER_KEY_MISSING")
        require(0 < args.generated_families <= CALL_CAP, "PROVIDER_CALL_BUDGET")
        generator = Groq(key, args.ledger)
    result = run(
        args.store,
        count=args.families,
        generator=generator,
        generated_families=args.generated_families,
        spacing=args.spacing,
    )
    args.output.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    shown = {k: v for k, v in result.items() if k not in {"rows", "C2"}}
    shown["C2"] = {k: v for k, v in result["C2"].items() if k != "summaries"}
    print(json.dumps(shown, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
