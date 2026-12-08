"""Corrections, as-of knowledge, timezones and denial across histories (P09-T03)."""

import pytest

from benchmark.fixtures import interaction as fixture
from benchmark.runs import calibrate, temporal_replay


@pytest.fixture(scope="module")
def replayed(tmp_path_factory):
    return temporal_replay.replay(tmp_path_factory.mktemp("replay") / "store", ("R0",), count=3)


def rows(replayed, kind, *, revoked=False):
    return [r for r in replayed["rows"] if r["kind"] == kind and r["revoked"] is revoked]


def test_the_clocks_give_three_different_answers_for_one_parking_history(replayed):
    for kind, report in (
        ("current", "fix"),
        ("before_correction", "second"),
        ("earlier_day", "first"),
    ):
        for row in rows(replayed, kind):
            assert row["status"] == "SUPPORTED", row
            assert row["required"] == [f"h{row['history']:02d}-{report}"]
            assert row["required_present"] and not row["forbidden_seen"], row


def test_yesterday_in_jakarta_resolves_to_the_corrected_day(replayed):
    for row in rows(replayed, "indonesian"):
        assert row["required_present"] and row["status"] == "SUPPORTED", row


def test_nothing_recorded_and_one_name_without_a_day_are_not_answered(replayed):
    for row in rows(replayed, "never_recorded"):
        assert (row["status"], row["reason"]) == ("NOT_ESTABLISHED", "NO_KNOWN_SUPPORT"), row
    for row in rows(replayed, "two_people"):
        assert (row["status"], row["reason"]) == ("NOT_ESTABLISHED", "AMBIGUOUS"), row


def test_a_denied_correction_returns_at_no_clock(replayed):
    after = [r for r in replayed["rows"] if r["revoked"]]
    assert after and not [r for r in after if r["forbidden_seen"]]
    for row in rows(replayed, "earlier_day", revoked=True):
        assert row["required_present"] and row["status"] == "SUPPORTED", row


def test_latest_wins_answers_the_historical_questions_wrongly(replayed):
    naive = [
        r
        for r in replayed["latest_wins"]
        if r["kind"] in {"before_correction", "earlier_day"} and not r["revoked"]
    ]
    assert naive and all(r["answer"] != r["gold"] for r in naive)


def test_the_gold_table_is_fixed_before_a_run(replayed):
    assert replayed["gold_sha256"] == fixture.gold_sha256(3)
    assert fixture.gold_sha256(3) != fixture.gold_sha256(4)
    # The digest the P09 study recorded: a later change to a question or expectation shows.
    assert fixture.gold_sha256(24) == (
        "d5f9cff88c29920ebbe1b11a61b92b92bdaa229f6436d7e059b96b39e1f81927"
    )
    assert calibrate.summarize(replayed["rows"])["R0"]["all"]["forbidden_returned"] == 0
