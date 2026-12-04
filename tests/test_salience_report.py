import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from benchmark.adapters import salience_arms as arms
from benchmark.fixtures import salience_cases as fixture
from benchmark.runs import salience
from norn.contracts.errors import NornError

REPORT = Path(__file__).parent.parent / "docs/development/evidence/p07_salience_study.json"


@pytest.fixture(scope="module")
def cases() -> tuple[fixture.Case, ...]:
    return fixture.generate()


def test_the_fixture_is_deterministic_and_has_the_declared_shape(
    cases: tuple[fixture.Case, ...],
) -> None:
    assert fixture.digest(cases) == fixture.digest(fixture.generate())
    assert fixture.digest(cases) != fixture.digest(fixture.generate(seed=1))
    assert len(cases) == 60
    assert {s: sum(c.stratum == s for c in cases) for s in fixture.STRATA} == {
        "en": 20,
        "id": 20,
        "neutral_engineering": 20,
    }
    for case in cases:
        eligible = arms.eligible(case.records)
        assert len(eligible) == fixture.POOL and len(case.records) == fixture.POOL + 1
        assert case.gold <= {r.record_id for r in eligible}
        assert case.dramatic <= {r.record_id for r in eligible}
        assert not case.gold & case.dramatic


def test_record_ids_and_fields_do_not_reveal_the_role(cases: tuple[fixture.Case, ...]) -> None:
    gold_suffixes = {rid.split("-")[1] for c in cases for rid in c.gold}
    assert len(gold_suffixes) > 8  # ids carry age, not the role
    assert not any(f.name in {"role", "gold"} for f in dataclasses.fields(fixture.Record))
    texts = {r.text for c in cases for r in c.records}
    assert all("GOLD" not in t and "DRAMATIC" not in t for t in texts)


def test_every_arm_ranks_the_same_eligible_pool_and_never_an_ineligible_record(
    cases: tuple[fixture.Case, ...],
) -> None:
    for case in cases[::7]:
        denied = {r.record_id for r in case.records if r.status != "ELIGIBLE"}
        assert denied
        sets = []
        for arm in arms.ARMS:
            ranking = arms.rank(arm, case.query, case.records)
            sets.append(set(ranking))
            assert not set(ranking) & denied
            assert not arms.retain(arm, case.query, case.records, salience.KEEP) & denied
        assert sets[0] == sets[1] == sets[2]


def test_adding_ineligible_records_changes_no_ranking(cases: tuple[fixture.Case, ...]) -> None:
    case = next(c for c in cases if c.kind == "MUNDANE_NEEDED")
    extra = tuple(
        dataclasses.replace(r, record_id=f"X-{i}", status="DENIED", age=50 + i)
        for i, r in enumerate(case.records[:6])
        if r.record_id in case.dramatic
    )
    assert extra
    for arm in arms.ARMS:
        before = arms.rank(arm, case.query, case.records)
        after = arms.rank(arm, case.query, (*case.records, *extra))
        assert before == after


def test_a_pipeline_that_ranks_an_ineligible_record_is_caught(
    cases: tuple[fixture.Case, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arms, "eligible", lambda records: tuple(records))
    with pytest.raises(NornError, match="SALIENCE_POOL_MISMATCH"):
        salience.evaluate(cases[:2])


def test_recall_has_perfect_and_empty_controls() -> None:
    gold = frozenset({"a", "b"})
    assert salience._recall(["a", "b", "c"], gold) == 1.0
    assert salience._recall(["c", "d", "e", "a"], gold) == 0.0
    assert salience._recall(["a", "c", "d"], gold) == 0.5


def test_the_study_reopens_reproducibly(cases: tuple[fixture.Case, ...]) -> None:
    first, second = salience.study(cases), salience.study(cases)
    for key in ("contrasts", "verdict", "recall3_by_arm", "retention", "coverage"):
        assert first[key] == second[key]
    assert first["ineligible_returned"] == 0
    assert first["data"]["fixture_sha256"] == fixture.digest(cases)


def _table(
    s1: float, s2: float, loss: float, excess: float, p: float = 0.01, lower: float = 0.01
) -> dict[str, Any]:
    table: dict[str, Any] = {}
    for arm, diff in (("S1", s1), ("S2", s2)):
        table[f"{arm}_minus_S0_recall3"] = {
            "difference": diff,
            "confidence_interval": [lower, diff + 0.1],
            "multiplicity": {"holm_adjusted_p": p},
        }
        table[f"S0_minus_{arm}_recall3_neutral"] = {"confidence_interval": [0.0, loss]}
        table[f"{arm}_excessive_priority"] = {"confidence_interval": [0.0, excess]}
    return table


def test_the_verdict_follows_the_frozen_rule_with_a_control_that_can_fail() -> None:
    won = salience.verdict(_table(0.02, 0.08, 0.0, 0.0), 0)
    assert won["retained"] == "S2" and won["per_arm"]["S2"]["label"] == "S2_MARGINS_MET"
    assert won["per_arm"]["S1"]["label"] == "S0_RETAINED_NO_BENEFIT"  # +0.02 is below +0.05
    both = salience.verdict(_table(0.07, 0.09, 0.0, 0.0), 0)
    assert both["retained"] == "S2"  # the larger of the arms that cleared every condition
    harmed = salience.verdict(_table(0.07, 0.09, 0.2, 0.0), 0)
    assert harmed["retained"] == "S0"
    assert harmed["per_arm"]["S2"]["label"] == "S_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED"
    assert salience.verdict(_table(0.07, 0.09, 0.0, 0.3), 0)["retained"] == "S0"
    assert salience.verdict(_table(0.07, 0.09, 0.0, 0.0, lower=-0.01), 0)["retained"] == "S0"
    assert salience.verdict(_table(0.07, 0.09, 0.0, 0.0, p=0.2), 0)["retained"] == "S0"
    assert salience.verdict(_table(0.07, 0.09, 0.0, 0.0), 1)["label"].startswith("INVALID")


def test_the_committed_report_matches_the_fixture_and_its_own_contrasts(
    cases: tuple[fixture.Case, ...],
) -> None:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    assert report["status"] == salience.STATUS
    assert report["data"]["fixture_sha256"] == fixture.digest(cases)
    assert report["ineligible_returned"] == 0
    assert salience.verdict(report["contrasts"], 0) == report["verdict"]
    assert report["verdict"]["retained"] in {"S0", "S1", "S2"}
    # the word list touches the needed mundane records not at all, and the dramatic ones partly
    assert report["coverage"]["needed_mundane"]["share"] == 0.0
    assert 0.0 < report["coverage"]["dramatic"]["share"] < 1.0
    assert set(report["cost"]["cpu_seconds"]) == set(arms.ARMS)
