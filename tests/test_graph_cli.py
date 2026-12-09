"""P06-T11: the graph arms are declared, refused by name and never silently on, through the CLI.

The tune-role ablation (E-P06-019) labelled the graph ``G0_RETAINED_NO_BENEFIT``, so the product
keeps G0 (served as R2) and reports the ``graph`` capability as disabled, with the verdict as the
reason.
Every proof here goes through the installed entry point (``python -I -m norn.cli``) on a real store:
the same scenario also runs against an isolated installed wheel (``__main__``, E-P06-020).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from benchmark.adapters import graph_arms
from norn.contracts.errors import NornError
from norn.graph import retention
from norn.retrieval.contracts import RecallRequest

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".norn" / "models"
REPORT = ROOT / "docs" / "development" / "evidence" / "p06_graph_tune_report.json"
CLOCK = {
    "evaluation_time": "2030-01-01T00:00:00+00:00",
    "timezone": "UTC",
    "basis": "VALID_TIME",
    "valid_at": "2026-10-20T09:00:00+00:00",
    "knowledge_at": "2030-01-01T00:00:00+00:00",
}
ENABLE_ATTEMPTS = {
    "GROQ_API_KEY": "synthetic-not-a-key",
    "NORN_GRAPH": "1",
    "NORN_ENABLE_GRAPH": "1",
    "NORN_GRAPH_ARM": "G3",
}


def scenario(python: str, root: Path, model_root: Path | None = None) -> dict[str, object]:
    command = [python, "-I", "-m", "norn.cli"]
    store = ["--store", str(root / "store")]
    if model_root is not None:
        store += ["--model-root", str(model_root), "--enable-models"]

    def invoke(*arguments: str, principal: str = "operator", expected: int = 0, env=None):
        head = command if arguments[0] == "capabilities" else [*command, *store]
        run = subprocess.run(
            [*head, "--principal", principal, *arguments],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=180,
            env={**os.environ, **(env or {})},
        )
        assert run.returncode == expected, run.stdout + run.stderr
        return json.loads(run.stdout)

    def write(occurrence: str, day: int, value: str) -> dict[str, object]:
        content = f"Alex parked in {value}."
        payload = {
            "delivery": occurrence,
            "occurrence": occurrence,
            "content": content,
            "event_time": {"kind": "EXACT", "start": f"2026-10-{day}T09:00:00+00:00"},
            "observed_at": f"2026-10-{day}T09:01:00+00:00",
            "schema_version": 1,
            "atoms": [
                {
                    "subject": "Alex",
                    "predicate": "parked_in",
                    "value": {"tag": "TEXT", "value": value},
                    "start": 0,
                    "end": len(content.encode()),
                    "epistemic": "USER_REPORTED",
                    "qualifiers": {"scope": "parking"},
                }
            ],
        }
        (root / "write.json").write_text(json.dumps(payload), encoding="utf-8")
        return invoke("write", "--input", str(root / "write.json"))

    def recall(arm: str, principal="operator", expected=0, env=None):
        query = {
            "text": "Alex parking",
            "clock": CLOCK,
            "arm": arm,
            "subject": "Alex",
            "event_start": "2026-10-20T00:00:00+00:00",
            "event_end": "2026-10-21T00:00:00+00:00",
            "requested_fields": ["parked_in"],
            "deadline_ms": 120000,
        }
        (root / "query.json").write_text(json.dumps(query), encoding="utf-8")
        return invoke(
            "recall",
            "--input",
            str(root / "query.json"),
            principal=principal,
            expected=expected,
            env=env,
        )

    # The declaration needs no store and no model, and no environment variable changes it.
    declared = invoke("capabilities")
    assert declared["graph"] == retention.capability()
    assert invoke("capabilities", env=ENABLE_ATTEMPTS)["graph"] == declared["graph"]
    assert declared["graph"]["state"] == "DISABLED_NOT_RETAINED"
    assert declared["graph"]["reason"] == "G0_RETAINED_NO_BENEFIT"
    assert declared["search"] == ["R0", "R1", "R2", "R3"]
    assert declared["providers_loaded"] == [] and declared["models_loaded"] == []

    invoke("init")
    zone = write("tuesday", 20, "ZoneA")
    # Required projection not built: the recall is unavailable, never an answer or an absence.
    before = invoke("graph-status")
    assert before["projection"] == {"state": "NONE", "published": []}
    unbuilt = recall("R0")
    assert unbuilt["status"] == "VERIFICATION_UNAVAILABLE" and unbuilt["evidence"] == []
    assert unbuilt["reason"] == "PROJECTION_NOT_READY" and unbuilt["coverage"] == "UNAVAILABLE"

    ready = invoke("project")
    status = invoke("graph-status")
    assert ready["state"] == "READY" and status["projection"]["state"] == "READY"
    published = status["projection"]["published"]
    assert "lexical" in published and "graph" not in published  # nothing graph-shaped is built
    assert status["graph"] == declared["graph"]
    served = recall("R0")
    assert served["status"] == "SUPPORTED" and served["coverage"] == "CONSISTENT_READY"
    assert {r["event_id"] for r in served["evidence"]} == {zone["event_id"]}

    # G0 is the benchmark's name for the retained R2 path and is served as R2, nothing else.
    retained = recall("G0")
    assert retained["arm"] == "R2"
    if model_root is None:
        assert retained["status"] == "VERIFICATION_UNAVAILABLE"
        # R2 needs the dense projection, which is never built without the models: unavailable, not
        # an empty answer and not a silent fall back to R0.
        assert retained["reason"] == "PROJECTION_NOT_READY" and retained["evidence"] == []
    else:
        twin = recall("R2")
        keys = ("arm", "status", "coverage", "reason", "evidence", "projection_snapshot")
        assert retained["status"] == "SUPPORTED"
        assert {k: retained[k] for k in keys} == {k: twin[k] for k in keys}

    # Every graph walking arm is refused by name, with or without credentials or switches, and the
    # refusal carries no source text; G7 is not supported. No other arm answers in their place.
    refused: dict[str, str] = {}
    for arm in retention.WALKING_ARMS:
        for env in (None, ENABLE_ATTEMPTS):
            answer = recall(arm, expected=2, env=env)
            assert answer["error"] == "GRAPH_NOT_RETAINED" and "evidence" not in answer
            assert "Zone" not in json.dumps(answer)
            refused[arm] = answer["error"]
    assert recall("G7", expected=2)["error"] == "FEATURE_NOT_SUPPORTED"
    assert recall("G8", expected=2)["error"] == "UNSUPPORTED_ARM"

    # Availability cannot grant authority: the status needs READ and a revoked reader loses it.
    denied = invoke("graph-status", principal="reader", expected=2)
    assert denied["error"] == "NOT_AUTHORIZED_OR_NOT_FOUND" and "projection" not in denied
    invoke("grant", "reader", "READ")
    assert (
        invoke("graph-status", principal="reader")["graph"]["state"] == declared["graph"]["state"]
    )
    invoke("revoke", "reader", "READ")
    again = invoke("graph-status", principal="reader", expected=2)
    assert again["error"] == "NOT_AUTHORIZED_OR_NOT_FOUND"

    # A newer canonical state makes the old projection stale: the status says so, and the recall
    # answers from the older publication while saying how far behind it is (ADR-0041).
    write("wednesday", 21, "ZoneB")
    stale = invoke("graph-status")
    assert (
        stale["projection"]["state"] == "STALE" and "graph" not in stale["projection"]["published"]
    )
    behind = recall("R0")
    assert (behind["projection_state"], behind["coverage"]) == ("STALE", "DEGRADED")
    # The new record is dated after the time asked about, so no eligible record is unindexed.
    assert behind["unindexed_records"] == 0 and behind["evidence"]
    assert "ZoneB" not in json.dumps(behind["evidence"])
    return {"refused": refused, "python": python, "models": model_root is not None}


def test_graph_is_declared_refused_by_name_and_never_enabled(tmp_path):
    result = scenario(sys.executable, tmp_path)
    assert set(result["refused"]) == set(retention.WALKING_ARMS)


@pytest.mark.skipif(not MODELS.is_dir(), reason="pinned local models absent")
def test_the_retained_path_g0_is_the_conventional_r2_recall(tmp_path):
    assert scenario(sys.executable, tmp_path, MODELS)["models"]


def test_the_product_vocabulary_matches_the_experiments_arm_ledger():
    assert set(retention.ARMS) == set(graph_arms.ARMS)
    for arm, spec in graph_arms.ARMS.items():
        expected = (
            "FEATURE_NOT_SUPPORTED"
            if spec.status == graph_arms.NOT_SUPPORTED
            else ("RETAINED" if arm == retention.RETAINED_ARM else "NOT_RETAINED")
        )
        assert retention.ARMS[arm] == expected, arm
    assert retention.WALKING_ARMS == graph_arms.WALK_ARMS


def test_the_declared_verdict_is_the_attested_reports_verdict():
    verdict = json.loads(REPORT.read_text(encoding="utf-8"))["verdict"]
    assert verdict["label"] == retention.VERDICT and verdict["scope"] == retention.VERDICT_SCOPE
    assert verdict["benefit_cleared"] is False  # the only state in which the graph is off


def test_arm_resolution_serves_g0_as_r2_and_never_substitutes():
    assert retention.resolve_arm("G0") == "R2"
    for arm in ("R0", "R1", "R2", "R3", "nonsense", None):
        assert retention.resolve_arm(arm) == arm  # left for the recall contract to validate
    for arm in retention.WALKING_ARMS:
        with pytest.raises(NornError, match="GRAPH_NOT_RETAINED"):
            retention.resolve_arm(arm)
    with pytest.raises(NornError, match="FEATURE_NOT_SUPPORTED"):
        retention.resolve_arm("G7")
    # The recall contract itself still knows only the conventional arms.
    clock = _clock()
    for arm in (*retention.WALKING_ARMS, "G7"):
        with pytest.raises(NornError, match="UNSUPPORTED_ARM"):
            RecallRequest("x", clock, arm=arm)


def _clock():
    from norn.contracts.time import QueryClock, parse_instant

    return QueryClock(
        parse_instant(CLOCK["evaluation_time"]),
        "UTC",
        "VALID_TIME",
        parse_instant(CLOCK["valid_at"]),
        parse_instant(CLOCK["knowledge_at"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="norn-graph-smoke-") as directory:
        print(
            json.dumps(scenario(sys.executable, Path(directory), args.model_root), sort_keys=True)
        )


def test_the_attested_reports_verdict_is_recomputed_from_its_own_contrasts():
    from benchmark.runs.graph_pilot import verdict

    report = json.loads(REPORT.read_text(encoding="utf-8"))
    again = verdict(
        report["contrasts"]["G3_minus_G0"],
        report["harm"],
        report["privacy"]["incidents"],
        scope=report["verdict"]["scope"],
    )
    assert again == report["verdict"]
    shifted = dict(report["contrasts"]["G3_minus_G0"], difference=0.2)
    assert verdict(shifted, report["harm"], 0, scope="X")["benefit_cleared"] is True  # not stuck
