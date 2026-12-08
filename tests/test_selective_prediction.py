"""Abstention is counted on both sides, with no numeric confidence (P09-T08)."""

from benchmark.runs import calibrate


def row(expected, status, *, required=(), present=True, forbidden=()):
    return {
        "arm": "R2",
        "revoked": False,
        "kind": "current",
        "expected_status": expected,
        "status": status,
        "expected_reason": "x",
        "reason": "x",
        "required": list(required),
        "required_present": present,
        "forbidden_seen": list(forbidden),
    }


HAND = [
    row("SUPPORTED", "SUPPORTED", required=["a"]),
    row("SUPPORTED", "NOT_ESTABLISHED", required=["b"], present=False),
    row("NOT_ESTABLISHED", "SUPPORTED"),
    row("NOT_ESTABLISHED", "NOT_ESTABLISHED", forbidden=["z"]),
]


def test_hand_counted_rows():
    got = calibrate.counts(HAND)
    assert (got["gold_supported"], got["gold_unsupported"]) == (2, 2)
    assert (got["false_answer"], got["false_abstention"]) == (1, 1)
    assert (got["required_present"], got["required_questions"]) == (1, 2)
    assert got["forbidden_returned"] == 1 and got["status_match"] == 2


def test_the_two_trivial_policies_pay_on_opposite_sides():
    got = calibrate.baselines(HAND)
    assert (got["always_refuse"]["false_answer"], got["always_refuse"]["false_abstention"]) == (
        0,
        2,
    )
    assert got["always_supported"]["false_answer"] == 2
    assert got["always_supported"]["false_abstention"] == 0


def test_no_key_of_the_summary_claims_a_probability():
    text = str(calibrate.summarize(HAND)).lower()
    assert not any(word in text for word in ("confidence", "probability", "brier", "calibrated"))
