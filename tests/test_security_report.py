"""P12-T09: the report covers every boundary and states what was not defended."""

from pathlib import Path

from benchmark.failure_injection.threats import BOUNDARIES

REPORT = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "development"
    / "evidence"
    / "adversarial_report.md"
).read_text(encoding="utf-8")
ROWS = {
    line.split("|")[1].strip(): [cell.strip() for cell in line.split("|")[2:5]]
    for line in REPORT.split("## Defects")[0].splitlines()
    if line.startswith("| ")
}


def test_every_boundary_with_stored_data_has_a_row():
    named = {b.name for b in BOUNDARIES} - {"no stored data"}
    assert named <= set(ROWS)


def test_a_boundary_with_an_undefended_test_does_not_claim_none():
    for boundary in BOUNDARIES:
        if boundary.name in ROWS:
            assert (ROWS[boundary.name][1] == "none found") == (not boundary.undefended), (
                boundary.name
            )


def test_the_report_refuses_the_large_claims():
    assert "not a security guarantee" in REPORT
    assert "No production security claim" in REPORT
    assert "G-DELETION stays partial" in " ".join(REPORT.split())
