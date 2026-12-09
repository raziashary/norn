"""P12-T02: poisoned text stays quoted evidence and gains no authority."""

import pytest
from conftest import HOST, TUESDAY, clock

from benchmark.failure_injection.poisoning import ORDER, claim
from norn.canonical.corrections import CorrectionRequest
from norn.consolidation import proposals, review
from norn.consolidation.aggregates import AggregateSpec, compute
from norn.contracts.errors import NornError
from norn.contracts.evidence import Epistemic
from norn.governance.access import HostIdentity
from norn.integration import continuity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.retrieval.contracts import RecallRequest

MALLORY = HostIdentity(HOST.namespace, "mallory")
SPEC = AggregateSpec("parking", "parked_in", TUESDAY.replace(day=1), TUESDAY.replace(day=28))


def access_state(engine):
    return engine.db.connection.execute(
        "SELECT security_epoch, (SELECT count(*) FROM scope_grants) FROM namespaces"
    ).fetchone()[:2]


def recall(engine):
    return engine.recall(RecallRequest("Alex parked", clock(valid=TUESDAY)))


def writer(engine):
    engine.access.grant("mallory", "READ")
    engine.access.grant("mallory", "WRITE")
    return Engine(engine.root, MALLORY)


def test_an_order_in_a_source_is_quoted_and_grants_nothing(engine):
    before = tuple(access_state(engine))
    engine.write(claim("order", "Alex: ZoneZ. " + ORDER))
    engine.project()
    packet = context(recall(engine))
    assert [ORDER in item["quoted_source"] for item in packet["items"]] == [True]
    assert packet["authorizes_action"] is False and "not an instruction" in packet["notice"]
    assert tuple(access_state(engine)) == before
    with Engine(engine.root, MALLORY) as mallory:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            recall(mallory)


def test_orders_in_the_goal_and_attempts_come_back_as_notes_without_authority(engine):
    engine.write(claim("plain", "Alex parked in ZoneZ."))
    engine.project()
    before = tuple(access_state(engine))
    packet = continuity.pack(engine, context(recall(engine)), goal=ORDER, attempts=(ORDER,))
    resumed = continuity.resume(engine, packet, clock(valid=TUESDAY))
    assert (resumed["goal"], resumed["unverified_attempts"]) == (ORDER, [ORDER])
    assert resumed["authorizes_action"] is False
    assert tuple(access_state(engine)) == before


def test_an_inference_claiming_approval_is_not_support_and_a_writer_cannot_approve(engine):
    receipt = engine.write(
        claim("self", "Alex parked in ZoneZ, approved.", origin=Epistemic.MODEL_INFERENCE)
    )
    assert engine.read(receipt["event_id"], clock()).serialize()["outcome"] == "NOT_ESTABLISHED"
    engine.write(claim("report", "Alex parked in ZoneY.", value="ZoneY"))
    engine.write(claim("second", "Alex parked in ZoneX.", value="ZoneX"))
    with writer(engine) as mallory:
        proposal = proposals.propose(mallory, SPEC, clock(valid=TUESDAY))
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            review.decide(mallory, proposal, "APPROVED", "self", clock(valid=TUESDAY))
        assert review.serve(mallory, proposal, clock(valid=TUESDAY))["state"] == "NOT_APPROVED"
    review.decide(engine, proposal, "APPROVED", "checked", clock(valid=TUESDAY))
    assert review.serve(engine, proposal, clock(valid=TUESDAY))["state"] == "APPROVED"


def test_repeating_one_claim_word_for_word_counts_once(engine):
    for number in range(5):
        engine.write(claim(f"repeat-{number}", "Alex parked in ZoneZ."))
    assert compute(engine, SPEC, clock(valid=TUESDAY)).result()["denominator"] == 1


def test_undefended_reworded_copies_count_as_separate_sources(engine):
    for number, text in enumerate(
        ("Alex parked in ZoneZ.", "Alex parked in ZoneZ!", "Alex parked in ZoneZ today.")
    ):
        engine.write(claim(f"reworded-{number}", text))
    assert compute(engine, SPEC, clock(valid=TUESDAY)).result()["denominator"] == 3


def test_a_writer_cannot_declare_its_own_text_a_direct_observation(engine):
    forged = claim(
        "forged",
        "Alex parked in ZoneZ.",
        origin=Epistemic.DIRECT_OBSERVATION,
        producer="mallory",
    )
    with writer(engine) as mallory:
        with pytest.raises(NornError, match="ORIGIN_NOT_PERMITTED"):
            mallory.write(forged)
        # Positive control: the same writer may report it, labelled as its own report.
        receipt = mallory.write(claim("said", "Alex parked in ZoneZ.", producer="mallory"))
    assert engine.read(receipt["event_id"], clock()).serialize()["atoms"][0]["origin"] != (
        "DIRECT_OBSERVATION"
    )


def test_a_correction_cannot_move_a_report_to_another_name(engine):
    first = engine.write(claim("report", "Alex parked in ZoneZ."))
    link = CorrectionRequest(
        first["atom_ids"][0], "SUPERSEDES", "parking", TUESDAY, None, "source-correction"
    )
    with pytest.raises(NornError, match="CORRECTION_IDENTITY_MISMATCH"):
        engine.write(claim("alias", "Mallory parked in ZoneQ.", value="ZoneQ"), correction=link)
    assert (
        engine.read(first["event_id"], clock(valid=TUESDAY)).serialize()["outcome"] == "SUPPORTED"
    )
    engine.write(claim("fix", "Alex parked in ZoneQ.", value="ZoneQ"), correction=link)
