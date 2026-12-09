"""The consolidate command through the module entry point, across separate processes."""

import json
import subprocess
import sys
from datetime import timedelta

from conftest import REPO, TUESDAY

CLOCK = {
    "evaluation_time": "2030-01-01T00:00:00+00:00",
    "timezone": "UTC",
    "basis": "VALID_TIME",
    "valid_at": TUESDAY.isoformat(),
    "knowledge_at": "2030-01-01T00:00:00+00:00",
}


def run(tmp_path, *arguments, body=None):
    command = [sys.executable, "-m", "norn.cli", "--store", str(tmp_path / "store"), *arguments]
    if body is not None:
        request = tmp_path / "request.json"
        request.write_text(json.dumps(body), encoding="utf-8")
        command += ["--input", str(request)]
    done = subprocess.run(command, cwd=REPO, capture_output=True, text=True, timeout=60)
    return done.returncode, json.loads(done.stdout or done.stderr)


def event(name, hour=0):
    text = f"Deploy {name}: latency regressed."
    return {
        "schema_version": 1,
        "delivery": name,
        "occurrence": name,
        "content": text,
        "event_time": {"kind": "EXACT", "start": (TUESDAY + timedelta(hours=hour)).isoformat()},
        "observed_at": TUESDAY.isoformat(),
        "atoms": [
            {
                "subject": "latency",
                "predicate": "latency",
                "value": {"tag": "TEXT", "value": "regressed"},
                "start": 0,
                "end": len(text),
                "epistemic": "USER_REPORTED",
                "qualifiers": {"scope": "deploys"},
            }
        ],
    }


def test_propose_review_and_show_through_the_command_line(tmp_path):
    assert run(tmp_path, "init")[0] == 0
    for hour, name in enumerate(("one", "two")):
        assert run(tmp_path, "write", body=event(name, hour))[0] == 0
    code, made = run(
        tmp_path,
        "consolidate",
        body={
            "action": "propose",
            "clock": CLOCK,
            "scope": "deploys",
            "predicate": "latency",
            "window_start": "2026-10-19T00:00:00+00:00",
            "window_end": "2026-10-29T00:00:00+00:00",
        },
    )
    assert code == 0 and made["state"] == "NOT_APPROVED"
    show = {"action": "show", "clock": CLOCK, "proposal": made["proposal"]}
    assert run(tmp_path, "consolidate", body=show)[1]["state"] == "NOT_APPROVED"
    review = {
        "action": "review",
        "clock": CLOCK,
        "proposal": made["proposal"],
        "decision": "APPROVED",
        "reason": "checked",
    }
    assert run(tmp_path, "consolidate", body=review)[0] == 0
    served = run(tmp_path, "consolidate", body=show)[1]
    assert served["state"] == "APPROVED" and served["result"]["denominator"] == 2
    code, refused = run(tmp_path, "consolidate", body={"action": "publish", "clock": CLOCK})
    assert code != 0 and refused["error"] == "FEATURE_NOT_SUPPORTED"
