import json

import pytest
from conftest import clock
from consolidation_support import SPEC, write

from norn.consolidation.aggregates import compute
from norn.consolidation.proposals import check, prompt_for, summarize
from norn.consolidation.review import serve
from norn.contracts.errors import NornError


def seeded(engine):
    for index in range(5):
        write(engine, f"d{index}")
    write(engine, "d9", "unchanged")
    aggregate = compute(engine, SPEC, clock())
    _, aliases = prompt_for(aggregate)
    odd = next(a for a, atom in aliases.items() if atom in aggregate.ids("EXCEPTION"))
    return aggregate, aliases, odd


def answer(statement, cites):
    return json.dumps({"statement": statement, "cites": cites})


GOOD = "Latency regressed in 5 of 6 sources; one source reported it unchanged."


def test_a_supported_summary_passes_with_its_exception_cited(engine):
    aggregate, aliases, odd = seeded(engine)
    assert check(answer(GOOD, list(aliases)), aggregate, aliases) == (GOOD, [])


@pytest.mark.parametrize(
    ("statement", "cites", "reason"),
    [
        (GOOD, ["S99"], "UNKNOWN_SOURCE"),
        (GOOD, [], "UNKNOWN_SOURCE"),
        ("The change caused regressions in 5 of 6.", None, "CAUSAL_WORDING"),
        ("Latency regressed in 7 sources.", None, "UNSUPPORTED_NUMBER"),
        ("Latency regressed in seven sources.", None, "UNSUPPORTED_NUMBER"),
        (GOOD, "without-exception", "MISSING_EXCEPTION"),
    ],
)
def test_each_check_rejects_its_own_violation(engine, statement, cites, reason):
    aggregate, aliases, odd = seeded(engine)
    if cites is None:
        cites = list(aliases)
    elif cites == "without-exception":
        cites = [a for a in aliases if a != odd]
    assert reason in check(answer(statement, cites), aggregate, aliases)[1]


def test_invalid_output_is_rejected(engine):
    aggregate, aliases, _ = seeded(engine)
    assert check("not json", aggregate, aliases) == (None, ["INVALID_JSON"])


def test_without_a_generator_nothing_is_called_or_stored(engine):
    seeded(engine)
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        summarize(engine, SPEC, clock(), None)
    count = engine.db.connection.execute("SELECT count(*) FROM consolidation_proposals")
    assert count.fetchone()[0] == 0


def test_a_passing_summary_waits_for_review_and_a_failing_one_is_kept_rejected(engine):
    _, aliases, _ = seeded(engine)
    sent = []

    def good(prompt):
        sent.append(prompt)
        return answer(GOOD, list(aliases))

    passed = summarize(engine, SPEC, clock(), good)
    assert passed["passed"] and len(sent) == 1
    assert serve(engine, passed["proposal"], clock())["state"] == "NOT_APPROVED"
    failed = summarize(engine, SPEC, clock(), lambda _: answer("It was caused by it.", ["S1"]))
    assert not failed["passed"]
    row = engine.db.connection.execute(
        "SELECT decision FROM consolidation_reviews WHERE proposal_id=?", (failed["proposal"],)
    ).fetchone()
    assert row[0] == "REJECTED"
