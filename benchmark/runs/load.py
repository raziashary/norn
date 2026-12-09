"""P11-T12: what happens to reads while writes arrive.

Recall answers from the last publication and says how far behind it is (ADR-0041); before that it
refused a store newer than its publication, which the committed ``p11_load.json`` measured. Three
reader processes recall against one local store in three cells; every outcome is counted by code.
Parameters are frozen in ``docs/development/evidence/p11_plan.md``. This reaches the system
through ``norn`` only.
"""

import argparse
import json
import math
import multiprocessing
import os
import platform
import queue
import shutil
import sqlite3
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from norn.canonical.registry import WriteRequest
from norn.contracts.errors import NornError
from norn.contracts.evidence import Epistemic, EpistemicState, TaggedValue
from norn.contracts.identity import Namespace
from norn.contracts.time import QueryClock, TimeKind, TimeValue
from norn.extraction.atoms import FixtureAtom
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest

HOST = HostIdentity(Namespace("synthetic", "load", "local"), "operator")
WHEN = datetime(2026, 10, 20, 9, tzinfo=UTC)
LATER = datetime(2030, 1, 1, tzinfo=UTC)
EVENTS = 200
READERS = 3
READS = 400
CAP_SECONDS = 180.0
MINIMUM_ANSWERED = 1000
# name: seconds between appends (None: no writer), whether the writer republishes
CELLS: dict[str, tuple[float | None, bool]] = {
    "readers_only": (None, False),
    "appending": (0.2, False),
    "appending_and_republishing": (1.0, True),
}


def report(number: int) -> WriteRequest:
    text = f"Alex parked in Zone{number}."
    atom = FixtureAtom(
        "Alex",
        "parked_in",
        TaggedValue("TEXT", f"Zone{number}"),
        0,
        len(text.encode()),
        EpistemicState(Epistemic.USER_REPORTED),
        (("scope", "parking"),),
    )
    return WriteRequest(
        "operator",
        f"delivery-{number}",
        f"occurrence-{number}",
        text.encode(),
        TimeValue(TimeKind.EXACT, WHEN),
        WHEN,
        (atom,),
    )


def build(root: Path, events: int) -> None:
    with Engine(root, HOST, create=True) as engine:
        engine.access.bootstrap()
        for number in range(events):
            engine.write(report(number))
        engine.project()


def percentile(ordered: list[float], share: int) -> float:
    """Nearest rank: the smallest value that ``share`` percent of the values do not exceed."""
    return ordered[max(math.ceil(share * len(ordered) / 100) - 1, 0)]


def summarize(outcomes: list[tuple[str, bool, float]], planned: int) -> dict[str, Any]:
    """Counts by code, and latency of answered reads only when there are enough of them."""
    answered = sorted(ms for _code, ok, ms in outcomes if ok)
    latency = None
    if len(answered) >= MINIMUM_ANSWERED:
        latency = {f"p{q}": round(percentile(answered, q), 3) for q in (50, 95, 99)}
    return {
        "planned": planned,
        "issued": len(outcomes),
        "answered": len(answered),
        "by_code": dict(sorted(Counter(code for code, _ok, _ms in outcomes).items())),
        "answered_latency_ms": latency,
    }


def read_once(engine: Engine, number: int) -> tuple[str, bool]:
    clock = QueryClock(LATER, "UTC", "VALID_TIME", WHEN, LATER)
    try:
        view = engine.recall(RecallRequest(f"Zone{number}", clock)).serialize()
    except NornError as error:
        return error.code, False
    if view["status"] == "VERIFICATION_UNAVAILABLE":
        return str(view["reason"]), False
    return str(view["status"]), True


def reader(root: Path, reads: int, events: int, cap: float, results: Any) -> None:
    deadline = time.monotonic() + cap
    outcomes: list[tuple[str, bool, float]] = []
    try:
        with Engine(root, HOST) as engine:
            for step in range(reads):
                if time.monotonic() >= deadline:
                    break
                started = time.perf_counter_ns()
                code, ok = read_once(engine, step % events)
                outcomes.append((code, ok, (time.perf_counter_ns() - started) / 1e6))
        results.put(("reader", outcomes, None))
    except Exception as error:  # a dead reader must be counted, not lost
        results.put(("reader", outcomes, type(error).__name__))


def writer(
    root: Path, every: float, republish: bool, events: int, cap: float, stop: Any, results: Any
) -> None:
    deadline = time.monotonic() + cap
    counts: Counter[str] = Counter()
    number = events
    try:
        with Engine(root, HOST) as engine:
            while not stop.is_set() and time.monotonic() < deadline:
                started = time.monotonic()
                try:
                    engine.write(report(number))
                    counts["appended"] += 1
                    number += 1
                    if republish:
                        engine.project()
                        counts["published"] += 1
                except NornError as error:
                    counts[error.code] += 1
                stop.wait(max(every - (time.monotonic() - started), 0))
        results.put(("writer", dict(counts), None))
    except Exception as error:  # report it; the cell is not valid without its writer
        results.put(("writer", dict(counts), type(error).__name__))


def cell(
    root: Path,
    every: float | None,
    republish: bool,
    *,
    readers: int,
    reads: int,
    events: int,
    cap: float,
) -> dict[str, Any]:
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    stop = context.Event()
    children = [
        context.Process(target=reader, args=(root, reads, events, cap, results))
        for _ in range(readers)
    ]
    if every is not None:
        children.append(
            context.Process(
                target=writer, args=(root, every, republish, events, cap, stop, results)
            )
        )
    outcomes: list[tuple[str, bool, float]] = []
    written: dict[str, int] = {}
    failures: list[str] = []
    reported = 0
    started = time.monotonic()
    try:
        for child in children:
            child.start()
        while reported < len(children):
            if reported == readers:
                stop.set()
            try:
                kind, payload, failed = results.get(timeout=1)
            except queue.Empty:
                if time.monotonic() - started > cap + 60:
                    failures.append("CHILD_DID_NOT_REPORT")
                    break
                continue
            reported += 1
            if failed:
                failures.append(f"{kind}:{failed}")
            if kind == "reader":
                outcomes.extend(payload)
            else:
                written = payload
    finally:
        stop.set()
        for child in children:
            child.join(timeout=30)
            if child.is_alive():
                failures.append("CHILD_TERMINATED")
                child.terminate()
                child.join()
    return {
        "reads": summarize(outcomes, readers * reads),
        "writer": written if every is not None else None,
        "failures": failures,
        "seconds": round(time.monotonic() - started, 3),
    }


def run(
    workdir: Path,
    *,
    events: int = EVENTS,
    readers: int = READERS,
    reads: int = READS,
    cap: float = CAP_SECONDS,
) -> dict[str, Any]:
    workdir.mkdir(parents=True)
    seed = workdir / "seed"
    build(seed, events)
    cells = {}
    for name, (every, republish) in CELLS.items():
        # Each cell starts from the same published store.
        shutil.copytree(seed, workdir / name)
        cells[name] = cell(
            workdir / name,
            every,
            republish,
            readers=readers,
            reads=reads,
            events=events,
            cap=cap,
        )
    with sqlite3.connect(seed / "canonical.sqlite3") as connection:
        journal = connection.execute("PRAGMA journal_mode").fetchone()[0]
    return {
        "schema": 1,
        "parameters": {
            "events": events,
            "readers": readers,
            "reads_per_reader": reads,
            "cap_seconds": cap,
            "minimum_answered_for_latency": MINIMUM_ANSWERED,
            "arm": "R0",
        },
        "environment": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "journal_mode": journal,
            "cpu_count": os.cpu_count(),
        },
        "cells": cells,
        "scope": "ONE_MACHINE; ONE_RUN; SYNTHETIC; LEXICAL_ARM; NOT_A_SERVICE_LEVEL",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.workdir)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=1) + "\n")
    print(json.dumps({name: c["reads"]["by_code"] for name, c in result["cells"].items()}))


if __name__ == "__main__":
    main()
