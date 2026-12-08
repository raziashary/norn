"""The P09 report states what the stored rows show, and no external claim (P09-T09)."""

import json
from pathlib import Path

from benchmark.fixtures import interaction as fixture
from benchmark.runs import calibrate

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "development" / "evidence"


def load():
    study = json.loads((EVIDENCE / "p09_study.json").read_text(encoding="utf-8"))
    return study, (EVIDENCE / "longitudinal_transfer.md").read_text(encoding="utf-8")


def test_the_stored_study_used_this_gold_and_its_summary_follows_from_its_rows():
    study, _ = load()
    assert study["gold_sha256"] == fixture.gold_sha256()
    assert calibrate.summarize(study["rows"]) == study["abstention"]
    assert study["provider_attempts"] == len(study["generator"]["rows"]) == 60


def test_the_report_numbers_come_from_the_rows():
    study, report = load()
    generator = study["generator"]["rows"]
    right = sum(r["correct"] for r in generator)
    false_answers = sum(r["false_answer"] for r in generator)
    assert f"{right} right; {false_answers} false answers" in report
    first = [r for r in study["rows"] if r["arm"] == "R2" and not r["revoked"]]
    matched = sum(r["status"] == r["expected_status"] for r in first)
    assert f"{matched} of {len(first)}" in report
    assert not any(r["forbidden_seen"] for r in study["rows"])


def test_missing_tracks_keep_their_claims_open():
    study, report = load()
    assert study["native_track"] == "NOT_RUN"
    for words in ("external transfer", "any comparison with another system", "ceiling"):
        assert words in report
