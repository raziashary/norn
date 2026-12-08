"""Replay the interaction histories through the public engine and ask the same questions twice:
before and after a third of the corrections are denied (P09-T03).

The engine gets an injected clock so that "as known before the correction" is a real knowledge
time. A latest-wins reader is computed beside it from the fixture, as the naive comparison.
"""

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from benchmark.fixtures import interaction as fixture
from norn.canonical.corrections import CorrectionRequest
from norn.canonical.registry import WriteRequest
from norn.contracts.evidence import Epistemic, EpistemicState, TaggedValue
from norn.contracts.identity import Namespace, stable_id
from norn.contracts.time import QueryClock, TimeKind, TimeValue
from norn.extraction.atoms import FixtureAtom
from norn.governance.access import HostIdentity
from norn.governance.temporal import yesterday
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest

HOST = HostIdentity(Namespace("study", "p09", "local"), "operator")
# Questions are asked the day after the second report, so "yesterday" is that day. Records are
# stamped between the report and the question, as knowledge may not run ahead of the clock.
ASKED_AT = fixture.SECOND + timedelta(days=1)
RECORDING_FROM = fixture.SECOND + timedelta(hours=2)


class Ticker:
    def __init__(self) -> None:
        self.now = RECORDING_FROM

    def __call__(self) -> datetime:
        self.now += timedelta(milliseconds=1)
        return self.now


def write(
    engine: Engine, report: fixture.Report, correction: CorrectionRequest | None = None
) -> dict[str, Any]:
    atom = FixtureAtom(
        report.subject,
        fixture.PREDICATE,
        TaggedValue("TEXT", report.zone),
        0,
        len(report.text.encode()),
        EpistemicState(Epistemic.USER_REPORTED),
        (("scope", fixture.SCOPE),),
    )
    return engine.write(
        WriteRequest(
            "operator",
            report.name,
            report.name,
            report.text.encode(),
            TimeValue(TimeKind.EXACT, report.day),
            report.day,
            (atom,),
        ),
        correction=correction,
    )


def build(
    engine: Engine, ticker: Ticker, items: Sequence[fixture.History]
) -> tuple[dict[str, dict[str, Any]], datetime]:
    """Write the reports, note the knowledge time, then write the late corrections."""
    receipts: dict[str, dict[str, Any]] = {}
    for item in items:
        for report in (*item.reports[:2], *item.namesakes):
            receipts[report.name] = write(engine, report)
    before = ticker()
    for item in items:
        fix = item.reports[2]
        assert fix.corrects is not None  # the fixture's third report is the correction
        prior = receipts[fix.corrects]["atom_ids"][0]
        receipts[fix.name] = write(
            engine,
            fix,
            CorrectionRequest(
                prior, "SUPERSEDES", fixture.SCOPE, fixture.SECOND, None, "operator-correction"
            ),
        )
    return receipts, before


def request(question: fixture.Question, arm: str, before: datetime) -> RecallRequest:
    clock = QueryClock(
        ASKED_AT,
        fixture.TIMEZONE,
        "VALID_TIME",
        ASKED_AT,
        before if question.before_correction else ASKED_AT,
    )
    if question.kind == "indonesian":
        resolved = yesterday(clock)
        start, end = resolved.start, resolved.end
    else:
        start, end = question.days
    return RecallRequest(
        question.text,
        clock,
        arm=arm,
        subject=question.subject,
        requested_fields=(question.field,),
        event_start=start,
        event_end=end,
        deadline_ms=600_000,
    )


def row(
    engine: Engine,
    question: fixture.Question,
    arm: str,
    before: datetime,
    names: dict[str, str],
    revoked: bool,
) -> dict[str, Any]:
    current = context(engine.recall(request(question, arm, before)))
    # A text the fixture did not write cannot be named, and counts as forbidden.
    seen = [names.get(item["quoted_source"], "UNKNOWN") for item in current["items"]]
    return {
        "history": question.history,
        "kind": question.kind,
        "arm": arm,
        "revoked": revoked,
        "status": current["status"],
        "reason": current["reason"],
        "expected_status": question.status,
        "expected_reason": question.reason,
        "seen": sorted(seen),
        "required": list(question.required),
        "required_present": all(name in seen for name in question.required),
        "forbidden_seen": sorted(set(seen) & {*question.forbidden, "UNKNOWN"}),
        "eligible_not_included": current["eligible_not_included"],
    }


def latest_wins(item: fixture.History, question: fixture.Question, revoked: bool) -> str | None:
    """The naive reader: the last recorded value for the name, whatever the question's time."""
    reports = [r for r in (*item.reports, *item.namesakes) if r.subject == question.subject]
    if revoked:
        reports = [r for r in reports if r.corrects is None]
    return reports[-1].zone if reports else None


def replay(
    store: Path,
    arms: Sequence[str],
    *,
    count: int = fixture.HISTORIES,
    model_root: Path | None = None,
    on_first_pass: Callable[[Engine, dict[str, str], datetime], None] | None = None,
) -> dict[str, Any]:
    items = fixture.histories(count)
    names = {r.text: r.name for item in items for r in (*item.reports, *item.namesakes)}
    ticker = Ticker()
    rows: list[dict[str, Any]] = []
    naive: list[dict[str, Any]] = []
    with Engine(
        store,
        HOST,
        create=True,
        clock=ticker,
        model_root=model_root,
        enable_models=model_root is not None,
    ) as engine:
        engine.access.bootstrap()
        receipts, before = build(engine, ticker, items)
        denied = items[: min(fixture.REVOKED, count)]
        for revoked in (False, True):
            if revoked:
                for item in denied:
                    version = receipts[item.reports[2].name]["source_version"]
                    engine.deny(
                        stable_id("source", engine.access.ns, version),
                        f"revoke-{item.index:02d}",
                        "synthetic-control",
                    )
            engine.project()
            if not revoked and on_first_pass is not None:
                on_first_pass(engine, names, before)
            for item in denied if revoked else items:
                for question in fixture.questions(item, revoked=revoked):
                    for arm in arms:
                        rows.append(row(engine, question, arm, before, names, revoked))
                    naive.append(
                        {
                            "history": item.index,
                            "kind": question.kind,
                            "revoked": revoked,
                            "answer": latest_wins(item, question, revoked),
                            "gold": question.answer,
                        }
                    )
    return {
        "gold_sha256": fixture.gold_sha256(count),
        "histories": count,
        "arms": list(arms),
        "budgets": {"candidate_limit": 20, "final_limit": 10, "max_evidence_tokens": 2000},
        "rows": rows,
        "latest_wins": naive,
    }
