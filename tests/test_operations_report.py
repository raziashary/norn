"""P11-T14: the report's load table is the receipt's, and no absent measurement is claimed."""

import json
from pathlib import Path

from benchmark.runs import load

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "development" / "evidence"
REPORT = (EVIDENCE / "operational_reliability.md").read_text(encoding="utf-8")
# The first run is judged on its own section; the run after ADR-0041 has its own receipt below.
FIRST_RUN, AFTER = REPORT.split("## After ADR-0041", 1)
AFTER = AFTER.split("\n## ", 1)[0]
RUN = json.loads((EVIDENCE / "p11_load.json").read_text(encoding="utf-8"))
RUN_AFTER = json.loads((EVIDENCE / "p11_load_wal.json").read_text(encoding="utf-8"))


def writer_cell(written):
    if written is None:
        return "none"
    text = f"{written['appended']} appends"
    if "published" in written:
        text += f", {written['published']} publications"
    return text


def test_every_load_row_matches_the_receipt():
    assert set(RUN["cells"]) == set(load.CELLS)
    for name, cell in RUN["cells"].items():
        reads = cell["reads"]
        unpublished = reads["by_code"].get("PROJECTION_NOT_READY", 0)
        busy = reads["by_code"].get("STORE_QUERY_UNAVAILABLE", 0)
        assert reads["answered"] + unpublished + busy == reads["issued"], name
        row = (
            f"| {name} | {reads['planned']} | {reads['issued']} | {reads['answered']} | "
            f"{unpublished} | {busy} | {writer_cell(cell['writer'])} |"
        )
        assert row in REPORT, row
        assert cell["failures"] == []


def test_no_percentile_is_reported_when_the_run_had_too_few_answers():
    assert all(c["reads"]["answered_latency_ms"] is None for c in RUN["cells"].values())
    assert "No latency percentile is given" in FIRST_RUN
    assert "p95" not in FIRST_RUN


def test_the_rerun_rows_match_its_receipt():
    assert set(RUN_AFTER["cells"]) == set(load.CELLS)
    for name, cell in RUN_AFTER["cells"].items():
        reads = cell["reads"]
        row = (
            f"| {name} | {reads['planned']} | {reads['issued']} | {reads['answered']} | "
            f"{reads['issued'] - reads['answered']} | {writer_cell(cell['writer'])} |"
        )
        assert row in AFTER, row
        assert cell["failures"] == []


def test_a_percentile_is_quoted_only_for_a_cell_with_enough_answers():
    quoted = [c for c in RUN_AFTER["cells"].values() if c["reads"]["answered_latency_ms"]]
    assert len(quoted) == 1
    reads = quoted[0]["reads"]
    assert reads["answered"] >= load.MINIMUM_ANSWERED
    latency = reads["answered_latency_ms"]
    for share in ("p50", "p95", "p99"):
        assert f"{share} {round(latency[share])} ms" in AFTER
    assert AFTER.count("p95") == 1


def test_the_report_names_what_did_not_run():
    assert "P11-T02 to T07, T09, T11, T13" in REPORT
    assert "stay partial" in REPORT
