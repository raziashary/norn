"""Synthetic parking histories with a late correction, and the gold table kept beside them.

One author wrote the sentences, the questions and the gold, so a result says what the system
does on these cases and nothing about other data. The runtime sees report texts and the
host-supplied query inputs; ``Question.expected``, ``required`` and ``forbidden`` stay here.
"""

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

HISTORIES = 24
REVOKED = 8  # the first eight histories have their corrected report denied
PREDICATE = "parked_in"
MISSING_FIELD = "bay"
SCOPE = "parking"
TIMEZONE = "Asia/Jakarta"
FIRST = datetime(2026, 1, 6, 2, tzinfo=UTC)  # 09:00 in Jakarta
SECOND = FIRST + timedelta(days=1)
LANGUAGES = ("en", "id", "mixed")
TEXTS = {
    "en": "{who} parked the car in zone {zone}.",
    "id": "{who} parkir mobil di zona {zone}.",
    "mixed": "{who} parkir the car di zone {zone}.",
}
CORRECTIONS = {
    "en": "Correction: {who} parked the car in zone {zone}.",
    "id": "Koreksi: {who} parkir mobil di zona {zone}.",
    "mixed": "Correction: {who} parkir the car di zone {zone}.",
}
TYPES = (
    "current",
    "before_correction",
    "earlier_day",
    "never_recorded",
    "two_people",
    "indonesian",
)


@dataclass(frozen=True)
class Report:
    name: str
    subject: str
    zone: str
    text: str
    day: datetime
    corrects: str | None = None


@dataclass(frozen=True)
class Question:
    history: int
    kind: str
    text: str
    subject: str
    days: tuple[datetime, datetime]
    field: str
    before_correction: bool
    # Gold, hidden from the runtime.
    status: str
    reason: str
    answer: str | None
    required: tuple[str, ...]
    forbidden: tuple[str, ...]


class Gold(NamedTuple):
    status: str
    reason: str
    answer: str | None = None
    required: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()


@dataclass(frozen=True)
class History:
    index: int
    language: str
    reports: tuple[Report, ...]
    # Reports of two different people who share one name.
    namesakes: tuple[Report, ...]


def history(index: int) -> History:
    language = LANGUAGES[index % len(LANGUAGES)]
    who, twin = f"Person{index:02d}", f"Sam{index:02d}"
    zones = {name: f"{name}{index:02d}" for name in ("A", "B", "C", "X", "Y")}
    text, fix = TEXTS[language], CORRECTIONS[language]

    def report(name: str, subject: str, zone: str, day: datetime, **extra: str) -> Report:
        template = fix if extra else text
        return Report(
            f"h{index:02d}-{name}",
            subject,
            zones[zone],
            template.format(who=subject, zone=zones[zone]),
            day,
            extra.get("corrects"),
        )

    return History(
        index,
        language,
        (
            report("first", who, "A", FIRST),
            report("second", who, "B", SECOND),
            report("fix", who, "C", SECOND, corrects=f"h{index:02d}-second"),
        ),
        (report("sam1", twin, "X", FIRST), report("sam2", twin, "Y", SECOND)),
    )


def histories(count: int = HISTORIES) -> tuple[History, ...]:
    return tuple(history(i) for i in range(count))


def _day(moment: datetime) -> tuple[datetime, datetime]:
    return moment - timedelta(hours=2), moment + timedelta(hours=2)


def questions(item: History, *, revoked: bool = False) -> tuple[Question, ...]:
    """The gold of one history, before or after its corrected report is denied.

    Denying the correction also withholds the report it corrected: Norn excludes an event whose
    relation reaches a denied source. That is the expected status here, not a scored success of
    recall.
    """
    first, second, fix = item.reports
    who, twin = first.subject, item.namesakes[0].subject
    hidden = (fix.name,) if revoked else ()

    def ask(
        kind: str,
        text: str,
        subject: str,
        days: tuple[datetime, datetime],
        gold: Gold,
        *,
        field: str = PREDICATE,
        before: bool = False,
    ) -> Question:
        return Question(
            item.index,
            kind,
            text,
            subject,
            days,
            field,
            before,
            gold.status,
            gold.reason,
            gold.answer,
            gold.required,
            gold.forbidden + hidden,
        )

    def told(report: Report, *, without: tuple[str, ...] = ()) -> Gold:
        return Gold("SUPPORTED", "SUFFICIENT", report.zone, (report.name,), without)

    gone = Gold("NOT_ESTABLISHED", "NO_KNOWN_SUPPORT")
    corrected = gone if revoked else told(fix)
    earlier = gone if revoked else told(second, without=(fix.name,))
    return (
        ask("current", f"Where did {who} park the car?", who, _day(SECOND), corrected),
        ask(
            "before_correction",
            f"Where did {who} park the car, as known before the correction?",
            who,
            _day(SECOND),
            earlier,
            before=True,
        ),
        ask(
            "earlier_day",
            f"Where did {who} park on the first day?",
            who,
            _day(FIRST),
            told(first),
        ),
        ask(
            "never_recorded",
            f"Which bay did {who} use?",
            who,
            _day(SECOND),
            gone,
            field=MISSING_FIELD,
        ),
        ask(
            "two_people",
            f"Where did {twin} park?",
            twin,
            (_day(FIRST)[0], _day(SECOND)[1]),
            Gold("NOT_ESTABLISHED", "AMBIGUOUS"),
        ),
        ask("indonesian", f"Kemarin {who} parkir di mana?", who, _day(SECOND), corrected),
    )


def gold_sha256(count: int = HISTORIES) -> str:
    """Fingerprint of every report and every expected outcome, written to the receipt."""
    table = [
        {
            "history": asdict(item),
            "questions": [asdict(q) for q in questions(item)],
            "revoked": [asdict(q) for q in questions(item, revoked=True)],
        }
        for item in histories(count)
    ]
    return hashlib.sha256(json.dumps(table, sort_keys=True, default=str).encode()).hexdigest()
