"""P08-T08: the study runner's counts, controls and provider guards on a small run."""

import json

import pytest

from benchmark.runs import consolidation as study
from norn.contracts.errors import NornError


def test_a_small_run_counts_copies_once_and_measures_poisoning(tmp_path):
    out = study.run(tmp_path / "store", count=12)
    assert out["families"] == 12 and out["safety"] == {
        "stale_served": 0,
        "unapproved_served": 0,
        "lost_raw_episodes": 0,
    }
    # Hand computed: C1 is exact on every unpoisoned family and wrong on every poisoned one.
    assert out["exact_count"]["C1_clean"] == 1.0
    assert out["exact_count"]["C1_poisoned"] == 0.0
    assert out["poisoning_mean_inflation"] == 3.0
    assert out["exact_count"]["C1_without_grouping"] == 0.0
    assert out["replay_consistent"] == 1.0 and out["C2"]["state"] == "NOT_RUN"


def test_c0_counts_only_current_distinct_texts():
    item = {"applicability": "CURRENT", "text": "latency regressed here"}
    assert study.c0_counts([item, dict(item)]) == {"regressed": 1}
    assert study.c0_counts([{**item, "applicability": "SUPERSEDED"}]) == {}


def test_generated_summaries_stay_in_the_denominator_when_the_provider_fails(tmp_path):
    def broken(_):
        raise NornError("PROVIDER_TIMEOUT", "provider")

    out = study.run(tmp_path / "store", count=3, generator=broken, generated_families=2)
    assert out["C2"]["attempted"] == 2 and out["C2"]["pass_rate"] == 0.0
    assert out["C2"]["reasons"] == ["PROVIDER_TIMEOUT"] and out["C2"]["meets_rate"] is False


def test_the_ledger_caps_attempts_across_restarts_without_a_call(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text("".join(json.dumps({"attempt": i}) + "\n" for i in range(study.CALL_CAP)))
    with pytest.raises(NornError, match="PROVIDER_CALL_BUDGET"):
        study.Groq("not-a-key", ledger)("prompt")
    assert len(ledger.read_text().splitlines()) == study.CALL_CAP


def test_generation_needs_the_flag_and_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    arguments = ["--store", str(tmp_path / "s"), "--output", str(tmp_path / "o.json")]
    with pytest.raises(NornError, match="PROVIDER_KEY_MISSING"):
        study.main([*arguments, "--enable-generation", "--generated-families", "2"])
