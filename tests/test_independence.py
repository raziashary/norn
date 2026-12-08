from conftest import clock
from consolidation_support import SPEC, write

from norn.consolidation.aggregates import compute
from norn.consolidation.independence import declare_repost
from norn.contracts.evidence import Epistemic


def test_five_separate_reports_count_five_and_identical_bytes_count_once(engine):
    for index in range(5):
        write(engine, f"d{index}")
    assert compute(engine, SPEC, clock()).denominator == 5
    for index in range(3):
        write(engine, f"copy{index}", wording="Deploy d0: latency regressed.")
    counted = compute(engine, SPEC, clock())
    assert counted.denominator == 5 and len(counted.supports) == 8
    assert compute(engine, SPEC, clock(), group=False).denominator == 8


def test_a_declared_repost_counts_once_and_an_undeclared_paraphrase_counts_again(engine):
    first = write(engine, "original")
    echo = write(engine, "echo", wording="The original deploy: latency regressed.")
    assert compute(engine, SPEC, clock()).denominator == 2
    declare_repost(engine.registry, echo, first)
    declare_repost(engine.registry, echo, first)
    assert compute(engine, SPEC, clock()).denominator == 1


def test_a_repost_chain_through_an_atom_outside_the_window_still_joins(engine):
    outside = write(engine, "root", scope="other")
    a = write(engine, "a")
    b = write(engine, "b")
    declare_repost(engine.registry, a, outside)
    declare_repost(engine.registry, b, outside)
    assert compute(engine, SPEC, clock()).denominator == 1


def test_model_assertions_never_add_a_source_however_often_they_repeat(engine):
    write(engine, "seen")
    for index in range(4):
        write(engine, f"model{index}", origin=Epistemic.MODEL_INFERENCE)
    write(engine, "guess", origin=Epistemic.HYPOTHESIS)
    counted = compute(engine, SPEC, clock())
    assert counted.denominator == 1 and len(counted.supports) == 1
