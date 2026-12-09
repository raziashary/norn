"""The visualizer's server, driven over HTTP against a throwaway store and the real command."""

import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import quote

import pytest
from norn_visualizer import server
from norn_visualizer.engine import Studio

CANARY = "blue flowerpot"


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "runtime"
    server.Handler.studio = Studio(root)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    server.Handler.port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(method, path, body=None, *, headers=None, host=None):
        connection = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=60)
        sent = {"Host": host or f"127.0.0.1:{httpd.server_address[1]}", **(headers or {})}
        if method == "POST":
            sent.setdefault("X-Norn-UI", "1")
            sent["Content-Type"] = "application/json"
        connection.request(method, path, None if body is None else json.dumps(body), sent)
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response.status, json.loads(raw) if raw[:1] in (b"{", b"[") else raw

    call.root = root
    yield call
    httpd.shutdown()
    httpd.server_close()


def record(sentence, predicate, value, day, **more):
    return {
        "sentence": sentence,
        "subject": "Mira",
        "predicate": predicate,
        "value": value,
        "day": day,
        **more,
    }


def test_a_request_with_a_foreign_host_or_no_header_is_refused(app):
    assert app("GET", "/api/state", host="evil.example")[0] == 403
    status, body = app("POST", "/api/create", {}, headers={"X-Norn-UI": "0"})
    assert (status, body["error"]) == (403, "HEADER_REQUIRED")
    assert app("GET", "/api/state")[0] == 200  # the same request with the right host passes


def test_static_files_do_not_leave_the_web_folder(app):
    assert app("GET", "/")[0] == 200
    assert app("GET", "/js/app.js")[0] == 200
    status, _ = app("GET", "/../../pyproject.toml")
    assert status == 404
    assert app("GET", "/%2e%2e/%2e%2e/pyproject.toml")[0] == 404


def test_bad_input_is_refused_before_it_reaches_norn(app):
    app("POST", "/api/create", {})
    cases = [
        (
            record("Mira booked it.", "booked", "it", "2026-10-20") | {"subject": "Bad name"},
            "INVALID_SUBJECT",
        ),
        (
            record("Mira booked it.", "booked", "dentist", "2026-10-20"),
            "SENTENCE_MUST_CONTAIN_WHO_AND_VALUE",
        ),
        (record("Mira booked it.", "booked", "it", "20-10-2026"), "INVALID_DAY"),
    ]
    for body, code in cases:
        status, said = app("POST", "/api/write", body)
        assert (status, said["error"]) == (400, code)
    assert app("GET", "/api/records")[1]["records"] == []


def test_write_correct_recall_and_the_index_state_through_the_real_command(app):
    assert app("POST", "/api/create", {})[1]["created"] is True
    first = app(
        "POST",
        "/api/write",
        record("Mira booked the dentist for Friday.", "booked", "Friday", "2026-10-20"),
    )[1]
    assert "error" not in first
    app("POST", "/api/project", {})
    second = app(
        "POST",
        "/api/write",
        record(
            "Mira moved the dentist to Monday.",
            "booked",
            "Monday",
            "2026-10-23",
            correct={"atom_id": first["atom_ids"][0]},
        ),
    )[1]
    assert "error" not in second
    held = {r["value"]: r for r in app("GET", "/api/records")[1]["records"]}
    assert (
        held["Friday"]["applicability"] == "SUPERSEDED"
        and held["Monday"]["applicability"] == "CURRENT"
    )
    # The index predates the correction, so the answer says so instead of passing as current.
    behind = app("POST", "/api/recall", {"text": "dentist", "predicates": ["booked"]})[1]
    assert behind["unindexed_records"] == 1 and behind["projection_state"] != "READY"
    app("POST", "/api/project", {})
    now = app("POST", "/api/recall", {"text": "dentist", "predicates": ["booked"]})[1]
    assert now["projection_state"] == "READY" and now["status"] == "SUPPORTED"
    assert {e["text"]: e["applicability"] for e in now["evidence"]} == {
        "Mira moved the dentist to Monday.": "CURRENT",
        "Mira booked the dentist for Friday.": "SUPERSEDED",
    }
    earlier = app(
        "POST",
        "/api/recall",
        {"text": "dentist", "predicates": ["booked"], "valid_at": "2026-10-21T23:59:59+00:00"},
    )[1]
    assert {e["text"]: e["applicability"] for e in earlier["evidence"]} == {
        "Mira moved the dentist to Monday.": "FUTURE",
        "Mira booked the dentist for Friday.": "CURRENT",
    }


def test_deny_then_erase_removes_the_text_from_the_live_store_and_the_visualizer_keeps_none(app):
    app("POST", "/api/create", {})
    app("POST", "/api/write", record("Mira parked in ZoneA.", "parked_in", "ZoneA", "2026-10-20"))
    secret = app(
        "POST",
        "/api/write",
        record(f"Mira left the spare key in the {CANARY}.", "left_key_in", CANARY, "2026-10-22"),
    )[1]
    app("POST", "/api/project", {})
    before = app("GET", f"/api/scan?term={quote(CANARY)}")[1]
    assert before["live"] > 0 and before["backup"] == 0  # the control: the text is there to find
    assert app("POST", "/api/purge", {"event_id": secret["event_id"]})[0] == 409  # deny comes first
    assert (
        "error"
        not in app(
            "POST", "/api/deny", {"event_id": secret["event_id"], "reason": "privacy-request"}
        )[1]
    )
    hidden = {r["event_id"]: r for r in app("GET", "/api/records")[1]["records"]}[
        secret["event_id"]
    ]
    assert hidden["hidden"] is True and "sentence" not in hidden
    asked = app("POST", "/api/recall", {"text": "flowerpot"})[1]
    assert CANARY not in json.dumps(asked)
    purged = app("POST", "/api/purge", {"event_id": secret["event_id"]})[1]
    assert purged["live_store_purged"] is True and purged["erased"]["events"] == 1
    after = app("GET", f"/api/scan?term={quote(CANARY)}")[1]
    assert after["live"] == 0
    assert after["backup"] > 0  # the backup written first still holds it, and the page says so
    for path in app.root.rglob("*.json"):
        assert CANARY not in path.read_text(encoding="utf-8")


def test_reset_deletes_only_a_store_this_tool_made(app, tmp_path):
    app("POST", "/api/create", {})
    (app.root / ".norn-visualizer-store").unlink()
    status, said = app("POST", "/api/reset", {})
    assert (status, said["error"]) == (409, "NOT_A_VISUALIZER_STORE")
    assert (app.root / "store" / "canonical.sqlite3").exists()
