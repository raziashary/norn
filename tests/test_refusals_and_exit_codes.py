"""What an operator and a script see: refused attempts, exit codes, one error shape."""

import json
import subprocess
import sys
from datetime import UTC, datetime

import pytest
from conftest import REPO

from norn.contracts.errors import NornError
from norn.governance.access import REFUSAL_LOG, HostIdentity
from norn.integration.engine import Engine
from norn.telemetry.audit import audit


def test_a_refusal_is_noted_without_object_ids_and_a_probe_is_not(engine):
    assert audit(engine)["refused_attempts"] == 0
    stranger = HostIdentity(engine.access.host.namespace, "stranger")
    with Engine(engine.root, stranger) as other:
        assert not other.access.eligible("READ")
        assert not (engine.root / REFUSAL_LOG).exists()
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            other.access.check("READ", "guessed-object-id")
    line = json.loads((engine.root / REFUSAL_LOG).read_text(encoding="utf-8"))
    assert set(line) == {"at", "principal", "operation"} and line["principal"] == "stranger"
    seen = audit(engine)
    assert seen["refused_attempts"] == 1 and seen["refusal_log_full"] is False


def test_an_unwritable_log_still_refuses(engine):
    (engine.root / REFUSAL_LOG).mkdir()
    with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
        engine.access.check("READ", "guessed-object-id")


def run(tmp_path, *arguments, body=None):
    command = [sys.executable, "-m", "norn.cli", "--store", str(tmp_path / "store"), *arguments]
    if body is not None:
        request = tmp_path / "request.json"
        request.write_text(json.dumps(body), encoding="utf-8")
        command += ["--input", str(request)]
    done = subprocess.run(command, cwd=REPO, capture_output=True, text=True, timeout=120)
    assert "Traceback" not in done.stderr
    return done.returncode, json.loads(done.stdout)


def test_argument_errors_use_the_json_envelope_and_repeat_nothing(tmp_path):
    code, said = run(tmp_path, "no-such-command-CANARY")
    assert (code, said["error"]) == (2, "INVALID_ARGUMENTS")
    assert "CANARY" not in json.dumps(said)


def test_an_unexpected_failure_is_an_envelope_with_no_message(monkeypatch, capsys):
    from norn import cli

    def boom(_args):
        raise RuntimeError("CANARY source text")

    monkeypatch.setattr(cli, "execute", boom)
    monkeypatch.setattr(sys, "argv", ["norn", "capabilities"])
    assert cli.main() == 3
    said = capsys.readouterr().out
    assert json.loads(said)["error"] == "INTERNAL_ERROR" and "CANARY" not in said


@pytest.mark.parametrize("reason", ["QUERY_DEADLINE", "QUERY_CANCELLED"])
def test_a_recall_cut_short_is_not_a_success(monkeypatch, capsys, reason):
    from norn import cli

    cut = {"status": "VERIFICATION_UNAVAILABLE", "reason": reason, "evidence": []}
    monkeypatch.setattr(cli, "execute", lambda _args: cut)
    monkeypatch.setattr(sys, "argv", ["norn", "capabilities"])
    assert cli.main() == 4
    assert json.loads(capsys.readouterr().out) == cut


def test_a_one_millisecond_recall_exits_four_through_the_real_command(tmp_path):
    now = datetime.now(UTC).isoformat()
    assert run(tmp_path, "init")[0] == 0
    assert run(tmp_path, "project")[0] == 0
    body = {
        "text": "anything",
        "clock": {
            "evaluation_time": now,
            "timezone": "UTC",
            "basis": "KNOWLEDGE_AT",
            "valid_at": now,
            "knowledge_at": now,
        },
        "deadline_ms": 1,
    }
    code, said = run(tmp_path, "recall", body=body)
    assert code == 4, said
    assert "QUERY_DEADLINE" in (said.get("reason"), said.get("error"))


def test_a_storage_failure_exits_three_and_other_refusals_two(monkeypatch, capsys):
    from norn import cli
    from norn.contracts.errors import NornError

    for error, expected in (
        (NornError("PURGE_BUSY", "storage", retryable=True), 3),
        (NornError("INVALID_REQUEST"), 2),
    ):

        def refuse(_args, error=error):
            raise error

        monkeypatch.setattr(cli, "execute", refuse)
        monkeypatch.setattr(sys, "argv", ["norn", "capabilities"])
        assert cli.main() == expected
        assert json.loads(capsys.readouterr().out)["error"] == error.code
