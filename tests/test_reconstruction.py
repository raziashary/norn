"""P07-T03: predicted facets only propose; canonical sources decide and errors are never hidden."""

import numpy as np
import pytest

from norn.contracts.errors import NornError
from norn.retrieval import reconstruction as rec

D = rec.DIMENSION


def axis(i):
    v = np.zeros(D)
    v[i] = 1.0
    return v


def facets(*indices, mask=(1, 1, 1)):
    return rec.StoredFacets(np.stack([axis(i) for i in indices]), np.array(mask, dtype=float))


def stored():
    # Events a, b, c each own three orthogonal facet directions; d has no actions facet.
    return {
        "a": facets(0, 1, 2),
        "b": facets(3, 4, 5),
        "c": facets(6, 7, 8),
        "d": facets(9, 10, 11, mask=(1, 1, 0)),
    }


def prediction(*indices):
    return np.stack([axis(i) for i in indices])


def test_proposals_rank_stored_events_by_mean_facet_cosine():
    # Two of the three predicted facets point at c, one at a: c = 2/3, a = 1/3, the rest 0.
    found = rec.propose(prediction(6, 7, 2), stored())
    assert [(p.event_id, p.rank) for p in found[:2]] == [("c", 1), ("a", 2)]
    assert found[0].score == pytest.approx(2 / 3) and found[1].score == pytest.approx(1 / 3)
    assert all(p.score == 0.0 for p in found[2:])
    # A facet that does not apply (d has no third facet) is skipped, not scored as zero.
    only_d = rec.propose(prediction(9, 10, 99), stored())
    assert only_d[0].event_id == "d" and only_d[0].score == pytest.approx(1.0)
    assert len(rec.propose(prediction(0, 1, 2), stored(), limit=2)) == 2


def test_fusion_matches_a_hand_computed_reciprocal_rank_score_and_keeps_both_scores():
    base = ["a", "b", "x"]
    proposals = rec.propose(prediction(6, 7, 8), stored())  # c first, then ties in id order
    fused = rec.fuse(base, proposals, limit=10, pool=60)
    by = {c.event_id: c for c in fused}
    assert by["a"].final_score == pytest.approx(1 / 61 + 1 / (60 + 2))  # base 1, proposal rank 2
    assert by["c"].final_score == pytest.approx(1 / 61)  # proposal only, rank 1
    assert (
        by["c"].extra and by["c"].base_rank is None and by["c"].proposal_score == pytest.approx(1.0)
    )
    assert not by["b"].extra and by["x"].proposal_rank is None and by["x"].proposal_score is None
    assert [c.event_id for c in fused] == ["a", "b", "c", "x", "d"]  # 0.0325, 0.0320, 0.0164, ...
    # The pool bound applies to the base ranking and the limit to the output.
    assert len(rec.fuse(base, proposals, limit=2, pool=60)) == 2
    assert {c.event_id for c in rec.fuse(base, (), limit=2, pool=2)} == {"a", "b"}


def test_a_recovered_extra_event_has_an_exact_canonical_source_and_both_scores():
    sources = {"a": ("s_a",), "b": ("s_b",), "c": ("s_c",), "d": ("s_d",)}
    result = rec.reconstruct(["a", "b"], prediction(6, 7, 8), stored(), sources, limit=3)
    extra = [r for r in result.resolved if r.candidate.extra]
    assert [r.candidate.event_id for r in extra] == ["c"]
    assert extra[0].source_ids == ("s_c",)
    assert extra[0].candidate.proposal_score == pytest.approx(1.0)
    assert extra[0].candidate.final_score > 0 and result.fabricated == ()


def test_a_proposal_without_a_canonical_source_is_dropped_and_counted_never_cited():
    sources = {"a": ("s_a",), "b": ("s_b",)}  # c has no canonical source
    result = rec.reconstruct(["a", "b"], prediction(6, 7, 8), stored(), sources, limit=5)
    assert "c" in result.fabricated
    cited = {s for r in result.resolved for s in r.source_ids}
    assert cited <= {"s_a", "s_b"} and all(r.candidate.event_id != "c" for r in result.resolved)
    full = rec.reconstruct(["a", "b"], prediction(6, 7, 8), stored(), {**sources, "c": ("s_c",)})
    assert "s_c" in {s for r in full.resolved for s in r.source_ids}  # the control: it resolves


def test_a_hallucinated_facet_is_recorded_even_when_the_fallback_corrects_the_answer():
    # The expected event is a, but the decoder's second facet points at event b's second facet.
    pool = stored()
    wrong = prediction(0, 4, 2)
    errors = rec.facet_errors(wrong, pool, "a")
    assert [(e.facet, e.predicted_event, e.expected_event) for e in errors] == [(1, "b", "a")]
    # The base ranking already has a first: the final answer is right and the error stays on record.
    result = rec.reconstruct(["a"], wrong, pool, {k: (f"s_{k}",) for k in pool}, limit=1)
    assert result.resolved[0].candidate.event_id == "a"
    assert rec.facet_errors(prediction(0, 1, 2), pool, "a") == ()  # the control: no error
    with pytest.raises(NornError, match="AUDIT_EXPECTED_EVENT"):
        rec.facet_errors(wrong, pool, "missing")


def test_inputs_are_validated_and_bounded():
    pool = stored()
    with pytest.raises(NornError, match="PREDICTION_NORM"):
        rec.propose(prediction(0, 1, 2) * 2, pool)
    with pytest.raises(NornError, match="BINDING_SHAPE_MISMATCH"):
        rec.propose(np.zeros((2, D)), pool)
    with pytest.raises(NornError, match="BINDING_ARRAY_BUDGET_OR_NONFINITE"):
        rec.propose(np.full((3, D), np.nan), pool)
    with pytest.raises(NornError, match="PROPOSAL_POOL"):
        rec.propose(prediction(0, 1, 2), {})
    with pytest.raises(NornError, match="PROPOSAL_LIMIT"):
        rec.propose(prediction(0, 1, 2), pool, limit=0)
    with pytest.raises(NornError, match="BASE_RANKING_DUPLICATE"):
        rec.fuse(["a", "a"], (), limit=1)
    with pytest.raises(NornError, match="STORED_FACET_NORM"):
        rec.StoredFacets(np.ones((3, D)), np.ones(3))
    with pytest.raises(NornError, match="STORED_FACET_MASK"):
        rec.StoredFacets(np.stack([axis(0)] * 3), np.array([1.0, 2.0, 0.0]))
