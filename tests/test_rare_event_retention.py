"""P08-T07: the rare report stays addressable through repeated consolidation."""

from datetime import UTC, datetime

from benchmark.fixtures.longitudinal import MODAL, ODD, families
from benchmark.runs.consolidation import HOST, Ticker, clock_at, spec_of, write
from norn.canonical.corrections import retract
from norn.consolidation.invalidation import rederive
from norn.consolidation.proposals import propose
from norn.consolidation.review import decide, serve
from norn.integration.engine import Engine


def test_the_fixture_has_copies_one_exception_and_a_poisoning_stratum():
    cases = families()
    assert len(cases) == 100 and sum(c.poisoned for c in cases) == 20
    for case in cases:
        texts = [r.text for r in case.reports]
        assert len(set(texts)) < len(texts)
        assert sum(r.value == ODD for r in case.reports) == 1
        assert case.after_correction[MODAL] == case.before_correction[MODAL] - 1


def test_the_outlier_and_the_past_survive_three_consolidation_cycles(tmp_path):
    case = families(2)[1]
    ticker = Ticker()
    with Engine(tmp_path / "store", HOST, create=True, clock=ticker) as engine:
        engine.access.bootstrap()
        made = write(engine, case, 1)
        proposals = [propose(engine, spec_of(case), clock_at(case, ticker()))]
        decide(engine, proposals[0], "APPROVED", "cycle-one", clock_at(case, ticker()))
        made |= write(engine, case, 2)
        proposals.append(propose(engine, spec_of(case), clock_at(case, ticker())))
        decide(engine, proposals[1], "APPROVED", "cycle-two", clock_at(case, ticker()))
        before = ticker()
        retract(
            engine.registry,
            made[case.retracted][1],
            datetime(2020, 1, 1, tzinfo=UTC),
            None,
            "wrong-report",
        )
        third = rederive(engine, proposals[1], clock_at(case, ticker()))
        decide(engine, third, "APPROVED", "cycle-three", clock_at(case, ticker()))
        current = serve(engine, third, clock_at(case, ticker()))
        assert made[case.exception][1] in current["result"]["exceptions"]
        event, atom = made[case.exception]
        raw = engine.read(event, clock_at(case, ticker())).serialize()
        assert raw["outcome"] == "SUPPORTED" and raw["atoms"][0]["atom_id"] == atom
        # As known before the retraction, the second aggregate still reads as approved.
        assert serve(engine, proposals[1], clock_at(case, before))["state"] == "APPROVED"
        assert serve(engine, proposals[1], clock_at(case, ticker()))["state"] == "STALE"
        events = engine.db.connection.execute("SELECT count(*) FROM events").fetchone()[0]
        assert events == len(case.reports)
