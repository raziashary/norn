"""P10-T07: the report's tables and verdict are the receipts', and no absent arm has a score."""

import json
from pathlib import Path

from benchmark.runs import compression, compression_ann

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "development" / "evidence"
REPORT = (EVIDENCE / "compression.md").read_text(encoding="utf-8")


def receipt(name):
    data = json.loads((EVIDENCE / name).read_text(encoding="utf-8"))
    return data.get("payload", data)


def test_every_exhaustive_arm_row_matches_the_receipt():
    study = receipt("p10_compression.json")
    for name, arm in study["arms"].items():
        row = (
            f"| {name} | {arm['index_bytes'] / 1e6:.2f} | {arm['recall_at_10']:.3f} | "
            f"{arm['top1_agreement']:.3f} | {arm['target_hit_at_10']:.3f} | "
            f"{arm['search']['p50_ms']:.2f} | {arm['search']['p95_ms']:.2f} |"
        )
        assert row in REPORT, row
    for name, arm in study["rescored"].items():
        row = (
            f"| {name} + float32 rescore | {arm['retained_bytes'] / 1e6:.2f} | "
            f"{arm['recall_at_10']:.3f} | {arm['search']['p50_ms']:.2f} | "
            f"{arm['search']['p95_ms']:.2f} |"
        )
        assert row in REPORT, row


def test_every_ann_cell_matches_the_receipt():
    cells = receipt("p10_ann.json")["cells"]
    for kind in compression_ann.REPRESENTATIONS:
        values = [cells[f"exhaustive/{kind}"]["recall_at_10"]] + [
            cells[f"hnsw/{kind}/ef{ef}"]["recall_at_10"] for ef in compression_ann.EF_SEARCH
        ]
        row = f"| {kind} | " + " | ".join(f"{v:.3f}" for v in values) + " |"
        assert row in REPORT, row


def test_the_verdict_is_the_frozen_rule_applied_to_the_receipt():
    study = receipt("p10_compression.json")
    assert compression.verdicts(study["arms"]) == study["verdicts"]
    assert study["plan_commit"] == compression.PLAN_COMMIT
    for name in study["verdicts"]["undominated"]:
        assert f"Storage-eligible and undominated: **{name}**" in REPORT
    assert "None is adopted" in REPORT
