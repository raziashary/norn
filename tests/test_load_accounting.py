"""P11-T12: the load counts are complete and a percentile is given only when it can be."""

import multiprocessing

from benchmark.runs import load


def test_percentiles_match_a_hand_count():
    ordered = [float(v) for v in range(1, 21)]
    # 50% of 20 values is the 10th, 95% the 19th, 99% rounds up to the 20th.
    assert [load.percentile(ordered, q) for q in (50, 95, 99)] == [10.0, 19.0, 20.0]
    assert load.percentile([7.0], 99) == 7.0


def test_latency_needs_enough_answered_reads_and_ignores_refusals():
    refused = [("PROJECTION_NOT_READY", False, 900.0)] * 5
    few = load.summarize([("ESTABLISHED", True, 1.0)] * 999 + refused, 1200)
    assert few["answered_latency_ms"] is None
    enough = load.summarize([("ESTABLISHED", True, 1.0)] * 1000 + refused, 1200)
    assert enough["answered_latency_ms"] == {"p50": 1.0, "p95": 1.0, "p99": 1.0}
    assert enough["by_code"] == {"ESTABLISHED": 1000, "PROJECTION_NOT_READY": 5}
    assert (enough["planned"], enough["issued"], enough["answered"]) == (1200, 1005, 1000)
    empty = load.summarize([], 1200)
    assert (empty["issued"], empty["answered_latency_ms"], empty["by_code"]) == (0, None, {})


def test_a_small_run_counts_every_read_and_leaves_no_process(tmp_path):
    result = load.run(tmp_path / "work", events=5, readers=2, reads=40, cap=60)
    for name, cell in result["cells"].items():
        assert cell["failures"] == [], name
        assert cell["reads"]["issued"] == 80
        assert sum(cell["reads"]["by_code"].values()) == 80
    assert result["cells"]["readers_only"]["reads"]["answered"] == 80
    assert result["cells"]["readers_only"]["writer"] is None
    assert multiprocessing.active_children() == []
    assert result["environment"]["journal_mode"] == "delete"
