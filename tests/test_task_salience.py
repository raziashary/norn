import dataclasses
import math

import pytest

from norn.contracts.errors import NornError
from norn.features import task_salience as t


def obs(text: str = "rotate the database credentials", **kwargs: object) -> t.Observation:
    base: dict[str, object] = {"source_class": "USER_STATEMENT", "consequence": "UNKNOWN"}
    return t.Observation(text, **{**base, **kwargs})  # type: ignore[arg-type]


def test_weights_sum_to_one_so_the_gain_is_bounded() -> None:
    assert sum(t.WEIGHTS.values()) == pytest.approx(1.0)
    assert set(t.WEIGHTS) == set(t.FEATURES)


def test_hand_computed_score_for_a_full_record() -> None:
    pool = {
        "a": obs(
            "rotate the database credentials today",
            source_class="AUTHENTICATED_SYSTEM",
            consequence="VERIFIED",
            deadline_hours=24.0,
            explicit_priority=3,
            actionable=True,
        ),
        "b": obs("lunch menu for friday"),
    }
    scored = t.score_pool("rotate database credentials", pool)["a"]
    # urgency 1/(1+1) = .5, relevance 3/3 = 1, novelty 1 - 0 = 1, consequence 1, priority 1, act 1
    expected = 0.2 * 0.5 + 0.3 * 1 + 0.1 * 1 + 0.2 * 1 + 0.1 * 1 + 0.1 * 1
    assert scored.score == pytest.approx(expected)
    assert scored.gain == pytest.approx(1.0 + expected) and scored.missing == ()


def test_a_claimed_consequence_is_not_a_verified_one() -> None:
    pool = {
        "outage": obs(
            "payments are down", source_class="AUTHENTICATED_SYSTEM", consequence="VERIFIED"
        ),
        "complaint": obs(
            "payments feel slow", source_class="USER_STATEMENT", consequence="VERIFIED"
        ),
        "rumour": obs(
            "someone said payments broke", source_class="UNVERIFIED", consequence="CLAIMED"
        ),
    }
    got = t.score_pool("payments", pool)
    assert got["outage"].features["consequence"] == 1.0
    assert got["complaint"].features["consequence"] == 0.3  # capped: not an authenticated source
    assert got["rumour"].features["consequence"] == 0.3
    assert got["outage"].gain > got["complaint"].gain


def test_unknown_inputs_stay_missing_and_add_nothing() -> None:
    got = t.score_pool("rotate credentials", {"a": obs("rotate credentials")})["a"]
    assert got.features["consequence"] is None and got.features["urgency"] is None
    assert set(got.missing) >= {"urgency", "consequence", "priority", "actionability", "novelty"}
    assert got.score == pytest.approx(0.3 * 1.0)  # relevance only; no invented reward


def test_exclamation_marks_and_capitals_do_not_move_the_score() -> None:
    quiet = t.score_pool("fix the build", {"a": obs("fix the build"), "b": obs("other")})["a"]
    loud = t.score_pool("fix the build", {"a": obs("FIX THE BUILD!!!!!!"), "b": obs("other")})["a"]
    assert quiet.score == loud.score


def test_explicit_priority_adds_priority_but_not_authority() -> None:
    pool = {"a": obs("remind me to call the bank", explicit_priority=3), "b": obs("other topic")}
    got = t.score_pool("call the bank", pool)["a"]
    assert got.features["priority"] == 1.0
    assert got.features["consequence"] is None  # a reminder does not make a consequence verified
    assert got.changes_eligibility is False


def test_novelty_uses_only_the_pool_it_is_given() -> None:
    twin = obs("the cache was flushed")
    both = t.score_pool("cache", {"a": twin, "b": twin})["a"]
    alone = t.score_pool("cache", {"a": twin, "c": obs("dns record changed")})["a"]
    assert both.features["novelty"] == 0.0
    assert alone.features["novelty"] == 1.0
    # a record that was filtered out of the pool cannot change another record's novelty
    assert t.score_pool("cache", {"a": twin})["a"].features["novelty"] is None


def test_scores_do_not_depend_on_pool_order() -> None:
    pool = {"a": obs("alpha bravo"), "b": obs("bravo charlie"), "c": obs("delta")}
    reversed_pool = dict(reversed(list(pool.items())))
    assert t.score_pool("bravo", pool) == t.score_pool("bravo", reversed_pool)


@pytest.mark.parametrize(
    "bad",
    [
        {"deadline_hours": -1.0},
        {"deadline_hours": float("nan")},
        {"deadline_hours": float("inf")},
        {"deadline_hours": True},
        {"explicit_priority": 4},
        {"explicit_priority": 1.5},
        {"actionable": "yes"},
        {"source_class": "ROOT"},
        {"consequence": "GREAT"},
    ],
)
def test_malformed_observations_are_rejected(bad: dict[str, object]) -> None:
    with pytest.raises(NornError):
        obs(**bad)


def test_pool_and_query_bounds() -> None:
    with pytest.raises(NornError, match="TASK_POOL"):
        t.score_pool("x", {})
    with pytest.raises(NornError, match="TASK_QUERY"):
        t.score_pool("", {"a": obs()})
    with pytest.raises(NornError, match="TASK_TEXT"):
        obs("")


def test_the_score_never_exceeds_the_bound_and_is_frozen() -> None:
    top = obs(
        "alpha",
        source_class="AUTHENTICATED_SYSTEM",
        consequence="VERIFIED",
        deadline_hours=0.0,
        explicit_priority=3,
        actionable=True,
    )
    got = t.score_pool("alpha", {"a": top, "b": obs("zulu")})["a"]
    assert 1.0 <= got.gain <= 2.0 and math.isfinite(got.gain)
    with pytest.raises(dataclasses.FrozenInstanceError):
        got.gain = 3.0  # type: ignore[misc]


def test_the_rules_are_frozen_and_the_digest_is_recomputed() -> None:
    assert t._digest() == t.RULES_SHA256
