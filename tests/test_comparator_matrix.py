"""The comparator ledger cannot claim an arm it did not run (P09-T13)."""

from dataclasses import replace

import pytest

from benchmark.adapters.capabilities import ARMS
from benchmark.runs import comparator_matrix
from norn.contracts.errors import NornError


def test_the_committed_ledger_matches_the_repository():
    assert comparator_matrix.main([]) == 0
    text = (comparator_matrix.ROOT / comparator_matrix.OUTPUT).read_text(encoding="utf-8")
    for arm in ("R4", "R5", "R6", "R10"):
        assert f"- {arm}: no claim about" in text


def change(index, **values):
    return (*ARMS[:index], replace(ARMS[index], **values), *ARMS[index + 1 :])


@pytest.mark.parametrize(
    "arms,code",
    [
        (ARMS[:4] + ARMS[5:], "COMPARATOR_MISSING"),
        (change(4, state="MEASURED"), "COMPARATOR_UNPROVEN"),
        (change(0, modules=("benchmark/adapters/colbert.py",)), "COMPARATOR_CODE_MISSING"),
        (change(0, evidence=("E-P99-001",)), "COMPARATOR_EVIDENCE_MISSING"),
        (change(4, evidence=("E-P03-003",)), "COMPARATOR_NOT_RUN_HAS_RESULT"),
        (change(4, cannot_claim=""), "COMPARATOR_LIMIT_MISSING"),
    ],
)
def test_an_unearned_or_missing_row_is_refused(arms, code):
    with pytest.raises(NornError, match=code):
        comparator_matrix.check(arms, comparator_matrix.ROOT)
