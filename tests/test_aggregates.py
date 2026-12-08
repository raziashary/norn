import pytest
from conftest import TUESDAY, clock
from consolidation_support import SPEC, write

from norn.consolidation.aggregates import MAX_SUPPORTS, AggregateSpec, compute
from norn.contracts.errors import NornError


def test_counts_recompute_from_the_exact_eligible_set_and_keep_the_exception(engine):
    ids = [write(engine, f"d{i}") for i in range(5)]
    odd = write(engine, "d9", "unchanged")
    write(engine, "elsewhere", scope="other")
    result = compute(engine, SPEC, clock()).result()
    assert result["denominator"] == 6
    assert [(v["value"]["value"], v["sources"]) for v in result["values"]] == [
        ("regressed", 5),
        ("unchanged", 1),
    ]
    assert result["modal"]["value"] == "regressed" and result["exceptions"] == [odd]
    assert odd not in ids and "not a cause" in result["caveat"]


def test_a_tie_names_no_mode_and_a_window_excludes_events_outside_it(engine):
    write(engine, "a")
    write(engine, "b", "unchanged")
    tied = compute(engine, SPEC, clock())
    assert tied.modal is None and not tied.ids("EXCEPTION") and tied.denominator == 2
    before = AggregateSpec("deploys", "latency", TUESDAY.replace(year=2020), TUESDAY)
    assert compute(engine, before, clock()).denominator == 0


def test_the_support_bound_refuses_and_never_samples(engine):
    for index in range(MAX_SUPPORTS + 1):
        write(engine, f"d{index}")
    with pytest.raises(NornError, match="AGGREGATE_BUDGET"):
        compute(engine, SPEC, clock())


def test_other_scopes_do_not_consume_the_candidate_budget(engine, monkeypatch):
    from norn.consolidation import aggregates

    monkeypatch.setattr(aggregates, "MAX_CANDIDATES", 2)
    for index in range(5):
        write(engine, f"other{index}", scope="elsewhere")
    write(engine, "a")
    write(engine, "b")
    assert compute(engine, SPEC, clock()).denominator == 2
    write(engine, "c")
    with pytest.raises(NornError, match="AGGREGATE_BUDGET"):
        compute(engine, SPEC, clock())
