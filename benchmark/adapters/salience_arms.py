"""S0, S1 and S2 over one matched candidate pool (P07-T07).

Every arm sees the same eligible pool, the same lexical base ranking and the same final size; an
arm only multiplies each record's reciprocal-rank base score by its gain. Eligibility is applied
first and is not an arm's business: a denied, revoked or superseded record never reaches a gain
function, the novelty comparison or the order. Retention is a derived-tier simulation over the
same pool (a keep budget), never a deletion of a canonical record. Arms read only the public
record fields; the fixture's role labels are not available here.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence

from benchmark.fixtures.salience_cases import Record
from norn.contracts.errors import require
from norn.features import monoamine, task_salience

ARMS = ("S0", "S1", "S2")
RRF_K = 60
BM25_K1, BM25_B = 1.2, 0.75
_TOKEN = re.compile(r"[a-zà-ÿ0-9'-]+")


def eligible(records: Sequence[Record]) -> tuple[Record, ...]:
    """The only records any arm may use."""
    return tuple(r for r in records if r.status == "ELIGIBLE")


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in task_salience.STOPWORDS]


def bm25(query: str, pool: Sequence[Record]) -> dict[str, float]:
    """BM25 over the eligible pool: the conventional lexical base shared by every arm."""
    require(len(pool) > 0, "SALIENCE_EMPTY_POOL")
    docs = {r.record_id: _tokens(r.text) for r in pool}
    average = sum(len(d) for d in docs.values()) / len(docs)
    frequency = Counter(t for d in docs.values() for t in set(d))
    out: dict[str, float] = {}
    for rid, tokens in docs.items():
        counts = Counter(tokens)
        score = 0.0
        for term in set(_tokens(query)):
            if term not in counts:
                continue
            idf = math.log(1.0 + (len(docs) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = counts[term]
            norm = tf + BM25_K1 * (1.0 - BM25_B + BM25_B * len(tokens) / average)
            score += idf * tf * (BM25_K1 + 1.0) / norm
        out[rid] = score
    return out


def base_order(query: str, pool: Sequence[Record]) -> list[str]:
    scores = bm25(query, pool)
    return sorted(scores, key=lambda rid: (-scores[rid], rid))


def gains(arm: str, query: str, pool: Sequence[Record]) -> dict[str, float]:
    require(arm in ARMS, "SALIENCE_ARM")
    if arm == "S0":
        return {r.record_id: 1.0 for r in pool}
    if arm == "S1":
        return {r.record_id: monoamine.priority(r.text).gain for r in pool}
    observed = {
        r.record_id: task_salience.Observation(
            r.text,
            r.source_class,
            r.consequence,
            r.deadline_hours,
            r.explicit_priority,
            r.actionable,
        )
        for r in pool
    }
    return {rid: s.gain for rid, s in task_salience.score_pool(query, observed).items()}


def rank(arm: str, query: str, records: Sequence[Record]) -> list[str]:
    """The full ranking of the eligible pool under one arm."""
    pool = eligible(records)
    order = base_order(query, pool)
    gain = gains(arm, query, pool)
    final = {rid: gain[rid] / (RRF_K + position) for position, rid in enumerate(order, 1)}
    return sorted(final, key=lambda rid: (-final[rid], rid))


def retain(arm: str, query: str, records: Sequence[Record], keep: int) -> frozenset[str]:
    """Records a derived tier of ``keep`` slots holds: recency for S0, gain for S1 and S2."""
    pool = eligible(records)
    require(0 < keep <= len(pool), "SALIENCE_KEEP")
    gain = gains(arm, query, pool)
    age = {r.record_id: r.age for r in pool}
    chosen = sorted(gain, key=lambda rid: (-gain[rid], -age[rid], rid))[:keep]
    return frozenset(chosen)
