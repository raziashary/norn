"""P11-T14: the report's load table is the receipt's, and no absent measurement is claimed."""

import json
from pathlib import Path

from benchmark.runs import load

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "development" / "evidence"
REPORT = (EVIDENCE / "operational_reliability.md").read_text(encoding="utf-8")
RUN = json.loads((EVIDENCE / "p11_load.json").read_text(encoding="utf-8"))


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
    assert "No latency percentile is given" in REPORT
    assert "p95" not in REPORT


def test_the_report_names_what_did_not_run():
    assert "P11-T02 to T07, T09, T11, T13" in REPORT
    assert "stay partial" in REPORT
