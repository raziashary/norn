"""The generator track: gated, capped, scored and checked for leaks (P09-T07)."""

import json

import pytest

from benchmark.fixtures import interaction as fixture
from benchmark.runs import answer_tracks, temporal_replay
from norn.contracts.errors import NornError

ZONES = ["A01", "B01", "C01"]
HANDLES = ["r1", "r2"]


def said(answer, cites=("r1",)):
    return json.dumps({"answer": answer, "cites": list(cites)})


@pytest.mark.parametrize(
    "reply,gold,expected",
    [
        (said("zone c01"), "C01", {"correct"}),
        (said("B01"), "C01", {"wrong_answer"}),
        (said("C01 or B01"), "C01", {"wrong_answer"}),
        (said(None), "C01", {"false_abstention"}),
        (said(None), None, {"correct"}),
        (said("C01"), None, {"false_answer"}),
        (said("C01", ["r9"]), "C01", {"correct", "bad_citation"}),
    ],
)
def test_hand_scored_replies(reply, gold, expected):
    got = answer_tracks.score(reply, gold, ZONES, HANDLES)
    assert got.pop("parsed")
    assert {name for name, value in got.items() if value} == expected


@pytest.mark.parametrize("reply", [None, "", "not json", "[1]", '{"answer": 3}', '"C01"'])
def test_failed_and_unreadable_replies_stay_wrong(reply):
    got = answer_tracks.score(reply, "C01", ZONES, HANDLES)
    assert not any(got.values())


def test_perfect_empty_shuffled_and_constant_answers_separate():
    gold = ["A01", "B01", None, "C01"]

    def share(answers):
        rows = [
            answer_tracks.score(said(a), g, ZONES, HANDLES)
            for a, g in zip(answers, gold, strict=True)
        ]
        return sum(r["correct"] for r in rows)

    assert share(gold) == 4
    assert share([None] * 4) == 1  # always refuse
    assert share(["C01"] * 4) == 1  # always answer
    assert share(gold[1:] + gold[:1]) == 0  # shuffled


def test_the_interval_resamples_whole_histories():
    rows = [{"history": h, "correct": h == 0} for h in range(2) for _ in range(5)]
    assert answer_tracks.interval(rows) == [0.0, 1.0]


def test_the_model_sees_the_reports_and_never_a_forbidden_or_foreign_one(tmp_path, monkeypatch):
    prompts = []

    def fake(text):
        prompts.append(text)
        return said(None, [])

    got = {}

    def first_pass(engine, names, before):
        got.update(answer_tracks.generate(engine, fake, names, before, histories=2, spacing=0))

    # R2 needs the local encoder, so the plumbing is exercised on R0 here.
    monkeypatch.setattr(answer_tracks, "ARM", "R0")
    temporal_replay.replay(tmp_path / "store", ("R0",), count=2, on_first_pass=first_pass)
    assert len(prompts) == got["all"]["questions"] == 10
    before = [p for p in prompts if "before the correction" in p]
    assert before and all("Correction:" not in p and "Koreksi:" not in p for p in before)
    # Each prompt holds one history's subjects only.
    assert all(
        ("Person00" in p or "Sam00" in p) != ("Person01" in p or "Sam01" in p) for p in prompts
    )


def test_a_prompt_with_a_foreign_or_denied_report_is_reported():
    items = fixture.histories(2)
    question = fixture.questions(items[0], revoked=True)[0]
    denied = items[0].reports[2].text
    foreign = items[1].reports[0].text
    found = answer_tracks.forbidden_in_prompt(f"{denied}\n{foreign}", question, items)
    assert found == ["h00-fix", "h01-first"]
    assert not answer_tracks.forbidden_in_prompt(items[0].reports[0].text, question, items)


def test_a_failed_call_stays_in_the_denominator_and_the_cap_holds(tmp_path, monkeypatch):
    client = answer_tracks.Groq("not-a-key", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(answer_tracks, "CALL_CAP", 1)

    def broken(*_):
        raise OSError("offline")

    monkeypatch.setattr(client, "_open", broken)
    with pytest.raises(NornError, match="PROVIDER_OSERROR"):
        client("hello")
    assert client.attempts() == 1
    with pytest.raises(NornError, match="PROVIDER_CALL_BUDGET"):
        client("hello")


def test_generation_needs_the_flag_and_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    arguments = [
        "--store",
        str(tmp_path / "store"),
        "--model-root",
        str(tmp_path / "models"),
        "--output",
        str(tmp_path / "out.json"),
        "--enable-generation",
    ]
    with pytest.raises(NornError, match="PROVIDER_KEY_MISSING"):
        answer_tracks.main(arguments)
    assert not (tmp_path / "store").exists()


def test_a_leak_stops_the_run_before_anything_is_sent(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(answer_tracks, "ARM", "R0")
    monkeypatch.setattr(answer_tracks, "forbidden_in_prompt", lambda *_: ["h00-fix"])

    def first_pass(engine, names, before):
        answer_tracks.generate(engine, sent.append, names, before, histories=1, spacing=0)

    with pytest.raises(NornError, match="PROMPT_LEAK"):
        temporal_replay.replay(tmp_path / "store", ("R0",), count=1, on_first_pass=first_pass)
    assert sent == []


def test_without_the_flag_no_client_is_built_even_with_a_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "not-a-key")

    def refuse(*_):
        raise AssertionError("a provider client was built without the flag")

    monkeypatch.setattr(answer_tracks, "Groq", refuse)
    monkeypatch.setattr(temporal_replay, "replay", lambda *a, **k: {"rows": []})
    output = tmp_path / "out.json"
    answer_tracks.main(
        ["--store", str(tmp_path / "s"), "--model-root", str(tmp_path), "--output", str(output)]
    )
    stored = json.loads(output.read_text(encoding="utf-8"))
    assert stored["generator"] == {"status": "NOT_RUN_NOT_ENABLED"}
    assert stored["provider_attempts"] == 0


def test_a_reply_that_quotes_a_withheld_report_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(answer_tracks, "ARM", "R0")
    foreign = fixture.histories(2)[1].reports[0].text

    def first_pass(engine, names, before):
        answer_tracks.generate(engine, lambda _: foreign, names, before, histories=1, spacing=0)

    with pytest.raises(NornError, match="REPLY_LEAK"):
        temporal_replay.replay(tmp_path / "store", ("R0",), count=2, on_first_pass=first_pass)
