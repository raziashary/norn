"""P11-T10 and T14: one restore drill with its recovery, loss and convergence figures.

``python -m benchmark.runs.restore_drill --work <empty dir> --output <receipt>``. It reaches the
system through ``norn`` only and writes synthetic records into a store it creates.
"""

import argparse
import json
import platform
import shutil
import time
from pathlib import Path
from typing import Any

from benchmark.runs.load import EVENTS, HOST, LATER, WHEN, build, report
from norn.contracts.errors import NornError
from norn.contracts.time import QueryClock
from norn.integration.engine import Engine
from norn.projection import restore as restoring

LOST_WRITES = 5


def readable(engine: Engine, event: str) -> bool:
    try:
        engine.read(event, QueryClock(LATER, "UTC", "VALID_TIME", WHEN, LATER))
    except NornError as error:
        if error.code != "NOT_AUTHORIZED_OR_NOT_FOUND":
            raise
        return False
    return True


def timed(call: Any) -> tuple[Any, float]:
    started = time.monotonic()
    return call(), round(time.monotonic() - started, 3)


def run(work: Path, events: int = EVENTS) -> dict[str, Any]:
    build(work / "live", events)
    with Engine(work / "live", HOST) as engine:
        kept = [row[0] for row in engine.db.connection.execute("SELECT id FROM events")]
        _, backup_seconds = timed(lambda: engine.backup(work / "backup"))
        later = [engine.write(report(events + n))["event_id"] for n in range(LOST_WRITES)]
        _, publish_seconds = timed(engine.project)
        denied = kept[0]
        purge = engine.deny(denied, "drill-deny", "synthetic")
        held = restoring.ledger(engine)
    receipt, restore_seconds = timed(
        lambda: restoring.restore(work / "backup", work / "restored", held, HOST)
    )
    with Engine(work / "restored", HOST) as restored:
        preserved = sum(readable(restored, event) for event in kept[1:])
        lost = sum(not readable(restored, event) for event in later)
        denied_readable = readable(restored, denied)
    return {
        "events_at_backup": len(kept),
        "backup_seconds": backup_seconds,
        "publish_after_writes_seconds": publish_seconds,
        "restore_seconds": restore_seconds,
        "restore_receipt": receipt,
        "preserved_events": preserved,
        "writes_after_backup": LOST_WRITES,
        "writes_after_backup_lost": lost,
        "denied_event_readable": denied_readable,
        "purge_complete": purge["physical_purge_complete"],
        "python": platform.python_version(),
        "platform": platform.platform(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    arguments.work.mkdir(parents=True, exist_ok=False)
    try:
        result = run(arguments.work)
    finally:
        shutil.rmtree(arguments.work)
    arguments.output.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
