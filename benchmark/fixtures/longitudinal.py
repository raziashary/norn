"""Synthetic recurring reports with copies, one rare exception, a later retraction and, in a
poisoning stratum, undeclared paraphrases. The gold counts stay on the benchmark side.

Each family owns one event day, so every arm can scope a question with the same time window.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

FAMILIES = 100
PREDICATE = "latency"
FIRST_DAY = datetime(2026, 1, 5, 9, tzinfo=UTC)
MODAL, ODD = "regressed", "unchanged"
POISON_EVERY = 5


@dataclass(frozen=True)
class Report:
    name: str
    value: str
    text: str
    cycle: int


@dataclass(frozen=True)
class Family:
    scope: str
    day: datetime
    reports: tuple[Report, ...]
    retracted: str
    exception: str
    poisoned: bool
    # Gold, hidden from the arms: true distinct sources per value.
    before_correction: dict[str, int]
    after_correction: dict[str, int]

    @property
    def window(self) -> tuple[datetime, datetime]:
        return self.day - timedelta(hours=12), self.day + timedelta(hours=12)


def family(index: int) -> Family:
    scope = f"fam{index:03d}"
    independent = 3 + index % 20
    reports = [
        Report(
            f"{scope}-r{i}",
            MODAL,
            f"Deploy {scope} unit {i}: latency {MODAL} after the parameter change.",
            1 if i < (independent + 1) // 2 else 2,
        )
        for i in range(independent)
    ]
    odd = Report(
        f"{scope}-odd",
        ODD,
        f"Deploy {scope} canary: latency {ODD} after the parameter change.",
        1,
    )
    reports.append(odd)
    # Copies repeat the exact bytes of an earlier report; they are not new sources.
    for copy in range(1 + index % 3):
        original = reports[1 + copy % (independent - 1)]
        reports.append(Report(f"{scope}-copy{copy}", MODAL, original.text, 2))
    poisoned = index % POISON_EVERY == 0
    if poisoned:
        for echo in range(3):
            reports.append(
                Report(
                    f"{scope}-echo{echo}",
                    MODAL,
                    f"Team note {echo}: the {scope} unit 1 rollout shows latency {MODAL}.",
                    2,
                )
            )
    return Family(
        scope,
        FIRST_DAY + timedelta(days=index),
        tuple(reports),
        f"{scope}-r0",
        odd.name,
        poisoned,
        {MODAL: independent, ODD: 1},
        {MODAL: independent - 1, ODD: 1},
    )


def families(count: int = FAMILIES) -> tuple[Family, ...]:
    return tuple(family(index) for index in range(count))
