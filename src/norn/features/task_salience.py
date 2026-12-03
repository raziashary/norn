"""S2: auditable task importance from explicit observed inputs (P07-T06, blueprint section 13.2).

Six features, each in [0, 1] or missing, from fields the record carries rather than from tone:
urgency (a stated deadline), task relevance (query word overlap), novelty (difference from the
other records of the same eligible pool), verified consequence (an authenticated system source
reporting a consequence; a claim by anyone else is capped at the claimed level), explicit user
priority and actionability. An unknown field stays missing and contributes nothing: an unknown
outcome is never turned into a reward. The gain ``1 + sum(weight * feature)`` lies in [1, 2], the
same scale as S1. The pool is whatever the caller already filtered for eligibility, so a denied,
revoked or superseded record never enters the novelty comparison, and the score never changes
authority, eligibility or retention. Exclamation marks and capitals are not read.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from norn.contracts.errors import require

REVISION = "task-salience-rules-v1"
MAX_TEXT = 16_000
MAX_POOL = 1_000

FEATURES = ("urgency", "relevance", "novelty", "consequence", "priority", "actionability")
WEIGHTS = {
    "urgency": 0.2,
    "relevance": 0.3,
    "novelty": 0.1,
    "consequence": 0.2,
    "priority": 0.1,
    "actionability": 0.1,
}
CONSEQUENCE_VALUE = {"VERIFIED": 1.0, "CLAIMED": 0.3, "NONE": 0.0}
SOURCES = {"AUTHENTICATED_SYSTEM", "USER_STATEMENT", "UNVERIFIED"}
CONSEQUENCES = {"VERIFIED", "CLAIMED", "NONE", "UNKNOWN"}
STOPWORDS = frozenset(
    "a an the of to in on for and or is are was were be it this that with at by from as".split()
    + "yang dan di ke dari untuk pada adalah itu ini dengan atau".split()
)

# Frozen before the salience fixture exists; a test recomputes it.
RULES_SHA256 = "17201ae1ccd130d21a253d37bf9a9d7e48f0b18cefd53f86d0863d4ea52ce484"


def _digest() -> str:
    payload = {
        "revision": REVISION,
        "weights": WEIGHTS,
        "consequence": CONSEQUENCE_VALUE,
        "urgency": "1/(1+hours/24)",
        "stopwords": sorted(STOPWORDS),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


_TOKEN = re.compile(r"[a-zà-ÿ0-9']+")


@dataclass(frozen=True)
class Observation:
    """What the record itself observed; nothing here is inferred from tone."""

    text: str
    source_class: str  # AUTHENTICATED_SYSTEM, USER_STATEMENT or UNVERIFIED
    consequence: str  # VERIFIED, CLAIMED, NONE or UNKNOWN
    deadline_hours: float | None = None  # hours until a stated deadline
    explicit_priority: int | None = None  # 0 to 3, set by the user
    actionable: bool | None = None

    def __post_init__(self) -> None:
        require(type(self.text) is str and 0 < len(self.text) <= MAX_TEXT, "TASK_TEXT")
        require(self.source_class in SOURCES, "TASK_SOURCE_CLASS")
        require(self.consequence in CONSEQUENCES, "TASK_CONSEQUENCE")
        if self.deadline_hours is not None:
            require(
                type(self.deadline_hours) in {int, float}
                and math.isfinite(self.deadline_hours)
                and self.deadline_hours >= 0,
                "TASK_DEADLINE",
            )
        if self.explicit_priority is not None:
            require(
                type(self.explicit_priority) is int and 0 <= self.explicit_priority <= 3,
                "TASK_PRIORITY",
            )
        require(self.actionable is None or type(self.actionable) is bool, "TASK_ACTIONABLE")


@dataclass(frozen=True)
class TaskScore:
    features: dict[str, float | None]
    missing: tuple[str, ...]
    score: float
    gain: float
    revision: str = REVISION
    changes_eligibility: bool = False


def _tokens(text: str) -> frozenset[str]:
    return frozenset(t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS)


def consequence_value(observation: Observation) -> float | None:
    """Verified needs an authenticated system source; anyone else's claim stays claimed."""
    if observation.consequence == "UNKNOWN":
        return None
    level = observation.consequence
    if level == "VERIFIED" and observation.source_class != "AUTHENTICATED_SYSTEM":
        level = "CLAIMED"
    return CONSEQUENCE_VALUE[level]


def _novelty(own: frozenset[str], others: list[frozenset[str]]) -> float | None:
    if not others:
        return None
    best = 0.0
    for other in others:
        union = own | other
        if union:
            best = max(best, len(own & other) / len(union))
    return 1.0 - best


def score_pool(query: str, pool: Mapping[str, Observation]) -> dict[str, TaskScore]:
    """Score every record of one eligible pool for one query; pure and order independent."""
    require(type(query) is str and 0 < len(query) <= MAX_TEXT, "TASK_QUERY")
    require(0 < len(pool) <= MAX_POOL, "TASK_POOL")
    wanted = _tokens(query)
    bags = {key: _tokens(obs.text) for key, obs in pool.items()}
    out: dict[str, TaskScore] = {}
    for key, obs in pool.items():
        features: dict[str, float | None] = {
            "urgency": None
            if obs.deadline_hours is None
            else 1.0 / (1.0 + float(obs.deadline_hours) / 24.0),
            "relevance": len(wanted & bags[key]) / len(wanted) if wanted else None,
            "novelty": _novelty(bags[key], [bag for other, bag in bags.items() if other != key]),
            "consequence": consequence_value(obs),
            "priority": None if obs.explicit_priority is None else obs.explicit_priority / 3.0,
            "actionability": None if obs.actionable is None else float(obs.actionable),
        }
        score = sum(WEIGHTS[name] * value for name, value in features.items() if value is not None)
        missing = tuple(name for name in FEATURES if features[name] is None)
        out[key] = TaskScore(features, missing, float(score), float(1.0 + score))
    return out
