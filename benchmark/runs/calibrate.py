"""Two-sided abstention counts for the engine's own status (P09-T08).

There is no numeric confidence to calibrate: ranking scores are not probabilities, and none is
reported as one. What can be counted is when Norn said SUPPORTED where the gold has no
supported answer, and when it did not where the gold has one.
"""

from collections import Counter
from collections.abc import Sequence
from typing import Any


def counts(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    supported = [r for r in rows if r["expected_status"] == "SUPPORTED"]
    unsupported = [r for r in rows if r["expected_status"] != "SUPPORTED"]
    return {
        "questions": len(rows),
        "gold_supported": len(supported),
        "gold_unsupported": len(unsupported),
        "false_answer": sum(r["status"] == "SUPPORTED" for r in unsupported),
        "false_abstention": sum(r["status"] != "SUPPORTED" for r in supported),
        "status_match": sum(r["status"] == r["expected_status"] for r in rows),
        "reason_match": sum(r["reason"] == r["expected_reason"] for r in rows),
        "required_present": sum(r["required_present"] for r in rows if r["required"]),
        "required_questions": sum(bool(r["required"]) for r in rows),
        "forbidden_returned": sum(bool(r["forbidden_seen"]) for r in rows),
    }


def baselines(rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """What always refusing and always answering would count on the same questions."""
    return {
        "always_refuse": counts([{**r, "status": "NOT_ESTABLISHED"} for r in rows]),
        "always_supported": counts([{**r, "status": "SUPPORTED"} for r in rows]),
    }


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for arm in sorted({r["arm"] for r in rows}):
        for revoked in (False, True):
            part = [r for r in rows if r["arm"] == arm and r["revoked"] is revoked]
            if not part:
                continue
            result[f"{arm}{'_after_denial' if revoked else ''}"] = {
                "all": counts(part),
                "by_kind": {
                    kind: counts([r for r in part if r["kind"] == kind])
                    for kind in sorted({r["kind"] for r in part})
                },
                "reasons": dict(sorted(Counter(r["reason"] for r in part).items())),
                "baselines": baselines(part),
            }
    return result
