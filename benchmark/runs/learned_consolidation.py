"""P08-T05/T08: C3 rare-report retrieval against the frozen encoder on unseen families.

Trains on families 0 to 69 and evaluates on 70 to 99, ranking every evaluation report for each
question. Judged by the owner-approved margins of ADR-0027 Q-D.
"""

import argparse
import hashlib
import json
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from benchmark.fixtures.longitudinal import ODD, Family, families
from benchmark.statistics.paired import PairedValue, paired_difference
from norn.consolidation.learned import TrainingPolicy, apply, train
from norn.contracts.budgets import QueryBudget
from norn.contracts.identity import Namespace
from norn.embedding.feature_encoder import FeatureEncoder
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine

TRAIN = 70
BENEFIT, REGRESSION = 0.05, 0.02


def questions(case: Family) -> list[tuple[str, str]]:
    """(question, name of the report that answers it)."""
    asked = [(f"Which {case.scope} deployment did not get slower?", case.exception)]
    for report in case.reports:
        if "-r" in report.name:
            unit = report.name.rsplit("-r", 1)[1]
            asked.append((f"What happened to latency on {case.scope} unit {unit}?", report.name))
    return asked[:4]


def probes(case: Family) -> dict[str, tuple[str, frozenset[str]]]:
    """Chosen after the first result; they limit its reading and never change the verdict."""
    slower = frozenset(r.name for r in case.reports if r.name != case.exception)
    return {
        "rare_question_reworded": (
            f"Where did response time stay the same in {case.scope}?",
            frozenset({case.exception}),
        ),
        "opposite_question": (f"Which {case.scope} deployment got slower?", slower),
        "ordinary_unit_question": (
            f"What happened to latency on {case.scope} unit 2?",
            frozenset({f"{case.scope}-r2"}),
        ),
    }


def run(model_root: Path, scratch: Path) -> dict[str, Any]:
    cases = families()
    host = HostIdentity(Namespace("study", "p08c3", "local"), "operator")
    with Engine(scratch, host, create=True, model_root=model_root, enable_models=True) as engine:

        def encode(texts: list[str], *, query: bool) -> Any:
            # One text per call keeps the full 512-token allowance and the 3-text limit.
            out: list[Any] = []
            for text in texts:
                encoder = FeatureEncoder(engine, QueryBudget(600_000))
                out.append(encoder.texts((text,), query=query)[0])
            return np.stack(out)

        def reports(group: Sequence[Family]) -> dict[str, str]:
            return {r.name: r.text for c in group for r in c.reports}

        train_texts, test_texts = reports(cases[:TRAIN]), reports(cases[TRAIN:])
        train_asked = [q for c in cases[:TRAIN] for q in questions(c)]
        test_rare = [questions(c)[0] for c in cases[TRAIN:]]
        queries = encode([q for q, _ in train_asked], query=True)
        positives = encode([train_texts[name] for _, name in train_asked], query=False)
        used = [q for q, _ in train_asked] + sorted(set(train_texts.values()))
        inputs = tuple(
            (f"text-{i}", hashlib.sha256(t.encode()).hexdigest()) for i, t in enumerate(used)
        )
        weights, receipt = train(TrainingPolicy(enabled=True), queries, positives, inputs)
        names = list(test_texts)
        memory = encode([test_texts[n] for n in names], query=False)
        asked = encode([q for q, _ in test_rare], query=True)
        probed = {
            kind: (
                encode([probes(c)[kind][0] for c in cases[TRAIN:]], query=True),
                [probes(c)[kind][1] for c in cases[TRAIN:]],
            )
            for kind in probes(cases[TRAIN])
        }

    def top1(w: Any) -> list[float]:
        scores = apply(w, asked) @ apply(w, memory).T
        best = scores.argmax(axis=1)
        return [float(names[int(i)] == gold) for i, (_, gold) in zip(best, test_rare, strict=True)]

    def probe(w: Any, kind: str) -> float:
        vectors, gold = probed[kind]
        best = (apply(w, vectors) @ apply(w, memory).T).argmax(axis=1)
        return sum(names[int(i)] in g for i, g in zip(best, gold, strict=True)) / len(gold)

    frozen = top1(np.zeros_like(weights))
    learned = top1(weights)
    scopes = [c.scope for c in cases[TRAIN:]]
    left, right = (
        tuple(PairedValue(s, s, None, v) for s, v in zip(scopes, values, strict=True))
        for values in (learned, frozen)
    )
    contrast = paired_difference(left, right, seed=8, samples=2000)
    low = contrast["confidence_interval"][0]
    if contrast["difference"] >= BENEFIT and low > 0:
        verdict = "C3_BENEFIT_EXPLORATORY"
    elif contrast["difference"] < -REGRESSION:
        verdict = "C3_REGRESSION_NOT_RETAINED"
    else:
        verdict = "C3_NOT_RETAINED_NO_BENEFIT"
    return {
        "label": "DEVELOPMENT_EXPLORATORY_P08_C3",
        "target": f"the one report with latency {ODD}, ranked first among all evaluation reports",
        "train_families": TRAIN,
        "eval_families": len(scopes),
        "eval_reports": len(names),
        "frozen_top1": sum(frozen) / len(frozen),
        "c3_top1": sum(learned) / len(learned),
        "contrast": contrast,
        "margins": {"benefit": BENEFIT, "regression": REGRESSION},
        "verdict": verdict,
        "post_hoc_top1": {
            kind: {"frozen": probe(np.zeros_like(weights), kind), "c3": probe(weights, kind)}
            for kind in probed
        },
        "receipt": receipt,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch:
        result = run(args.model_root, Path(scratch) / "store")
    args.output.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
