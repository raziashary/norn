"""Synthetic deployment reports shared by the consolidation tests."""

from datetime import UTC, datetime, timedelta

from conftest import TUESDAY

from norn.canonical.registry import WriteRequest
from norn.consolidation.aggregates import AggregateSpec
from norn.contracts.evidence import Epistemic, EpistemicState, TaggedValue
from norn.contracts.time import TimeKind, TimeValue
from norn.extraction.atoms import FixtureAtom

SPEC = AggregateSpec("deploys", "latency", TUESDAY - timedelta(days=1), TUESDAY + timedelta(days=9))
LATER = datetime(2031, 1, 1, tzinfo=UTC)


def report(
    name,
    value="regressed",
    *,
    wording=None,
    scope="deploys",
    origin=Epistemic.USER_REPORTED,
    hour=0,
):
    """One report; distinct names give distinct source bytes unless ``wording`` repeats them."""
    text = wording or f"Deploy {name}: latency {value}."
    atom = FixtureAtom(
        "latency",
        "latency",
        TaggedValue("TEXT", value),
        0,
        len(text.encode()),
        EpistemicState(origin),
        (("scope", scope),),
    )
    when = TUESDAY + timedelta(hours=hour)
    return WriteRequest(
        "operator",
        name,
        name,
        text.encode(),
        TimeValue(TimeKind.EXACT, when),
        when,
        (atom,),
    )


def write(engine, name, value="regressed", **extra):
    return engine.write(report(name, value, **extra))["atom_ids"][0]
