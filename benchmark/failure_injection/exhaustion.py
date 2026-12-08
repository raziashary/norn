"""P12-T07: requests that ask for more work than a query may do."""

HOSTILE_LIMITS = {
    "candidates": {"candidate_limit": 10**9},
    "final": {"final_limit": 10**9},
    "scan": {"max_scan_records": 10**9},
    "deadline": {"deadline_ms": 10**12},
    "no_candidates": {"candidate_limit": 0},
    "negative_deadline": {"deadline_ms": -1},
}
