"""P07-T01: CDZ-A reads the exact stored facets for retrieved identities and never invents one.

Every proof runs on a real store with the pinned local encoder (skipped when the models are
absent), through the same binding projection the binding recall uses.
"""

from pathlib import Path

import pytest
from conftest import HOST, clock, request

from norn.contracts.errors import NornError
from norn.embedding import cdz
from norn.features.views import FACETS, derive
from norn.governance.access import HostIdentity
from norn.integration.engine import Engine
from norn.projection import binding as projection
from norn.retrieval import exact
from norn.retrieval.contracts import RecallRequest

MODELS = Path(__file__).resolve().parents[1] / ".norn" / "models"
pytestmark = pytest.mark.skipif(not MODELS.is_dir(), reason="pinned local models absent")


def query() -> RecallRequest:
    return RecallRequest("cdz facet read", clock(), max_scan_records=4096)


@pytest.fixture
def store(tmp_path):
    with Engine(tmp_path / "store", HOST, create=True, model_root=MODELS, enable_models=True) as e:
        e.access.bootstrap()
        yield e


def test_exact_facets_are_read_back_for_the_retrieved_identity(store):
    receipt = store.write(request("tuesday", place="ZoneA"))
    other = store.write(request("wednesday", place="ZoneB"))
    store.project_binding("B0")
    found = cdz.read(store, query(), (receipt["event_id"], other["event_id"]))
    first, second = found[receipt["event_id"]], found[other["event_id"]]
    assert first.exact and second.exact and first.snapshot_id == second.snapshot_id
    # The facets are the canonical derivation of that event, with its entity and quantity intact.
    assert "ZoneA" in (first.text("semantic") or "") and "ZoneB" in (second.text("semantic") or "")
    assert "ZoneB" not in (first.text("semantic") or "")
    assert [name for name, _ in first.facets] == list(FACETS)
    corpus = exact.eligible(store, query())
    records = tuple(r for r in corpus.records if r.event_id == receipt["event_id"])
    assert tuple(t for _, t in first.facets) == derive(records).texts
    # A facet that does not apply (no observed action) is a stated fact, not a failure.
    assert first.not_applicable() == ("actions",)
    assert first.sources and all(s.sha256 and s.end_byte > s.start_byte for s in first.sources)


def test_a_projection_that_is_not_ready_or_is_behind_is_never_filled_in(store):
    receipt = store.write(request("tuesday"))
    event = receipt["event_id"]
    none_yet = cdz.read(store, query(), (event,))[event]
    assert none_yet.state == cdz.UNAVAILABLE and none_yet.reason == "BINDING_PROJECTION_NOT_READY"
    assert none_yet.facets == () and none_yet.sources == ()
    with pytest.raises(NornError, match="FACET_NOT_EXACT"):
        none_yet.text("semantic")
    store.project_binding("B0")
    assert cdz.read(store, query(), (event,))[event].exact
    store.write(request("wednesday", place="ZoneB"))  # canonical state moves past the projection
    behind = cdz.read(store, query(), (event,))[event]
    assert behind.state == cdz.STALE and behind.reason == "PROJECTION_BEHIND_CANONICAL"
    assert behind.facets == ()


def test_a_facet_that_is_not_the_canonical_derivation_is_refused(store, monkeypatch):
    zone_a = store.write(request("tuesday", place="ZoneA"))["event_id"]
    zone_b = store.write(request("wednesday", place="ZoneB"))["event_id"]
    store.project_binding("B0")
    real = projection.load

    def swapped(engine, corpus, variant, checkpoint_digest, budget):
        identity, payloads = real(engine, corpus, variant, checkpoint_digest, budget)
        by_event = {p["event_id"]: p for p in payloads.values()}
        # The planted control: the right event's payload now carries another event's facets.
        foreign = dict(by_event[zone_a], texts=by_event[zone_b]["texts"])
        return identity, {
            k: (foreign if p["event_id"] == zone_a else p) for k, p in payloads.items()
        }

    assert cdz.read(store, query(), (zone_a,))[zone_a].exact  # the control reads without the swap
    monkeypatch.setattr(projection, "load", swapped)
    found = cdz.read(store, query(), (zone_a, zone_b))
    assert found[zone_a].state == cdz.STALE
    assert found[zone_a].reason == "FACET_TEXT_NOT_DERIVED_FROM_CANONICAL"
    assert found[zone_a].facets == ()  # nothing from the foreign payload is returned
    assert found[zone_b].exact  # the untouched event is unaffected


def test_a_denied_or_unknown_event_is_unavailable_and_indistinguishable(store):
    kept = store.write(request("tuesday", place="ZoneA"))["event_id"]
    denied = store.write(request("wednesday", place="ZoneB"))["event_id"]
    store.project_binding("B0")
    store.deny(denied, "deny-cdz", "test")
    store.project_binding("B0")
    found = cdz.read(store, query(), (kept, denied, "event_never_written"))
    assert found[kept].exact
    for event in (denied, "event_never_written"):
        assert found[event].state == cdz.UNAVAILABLE
        assert found[event].reason == "NOT_ELIGIBLE_OR_ABSENT"
        assert found[event].facets == () and found[event].snapshot_id is None
    assert "ZoneB" not in str(found)


def test_a_principal_without_read_gets_an_error_not_a_partial_read(store):
    event = store.write(request("tuesday"))["event_id"]
    store.project_binding("B0")
    assert cdz.read(store, query(), (event,))[event].exact  # the operator reads it
    with Engine(store.root, HostIdentity(HOST.namespace, "reader"), model_root=MODELS) as reader:
        with pytest.raises(NornError, match="NOT_AUTHORIZED_OR_NOT_FOUND"):
            cdz.read(reader, query(), (event,))


@pytest.mark.parametrize("bad", [(), ("a", "a"), ("",), ("a", 1)])
def test_event_ids_must_be_a_nonempty_tuple_of_distinct_labels(store, bad):
    with pytest.raises(NornError, match="FACET_EVENT_IDS"):
        cdz.read(store, query(), bad)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "code",
    ["QUERY_DEADLINE", "QUERY_CANCELLED", "PROJECTION_ARTIFACT_BUDGET", "STORE_QUERY_UNAVAILABLE"],
)
def test_a_timeout_or_budget_error_is_raised_not_reported_as_a_stale_facet(
    store, monkeypatch, code
):
    event = store.write(request("tuesday"))["event_id"]
    store.project_binding("B0")

    def broken(*args, **kwargs):
        raise NornError(code)

    monkeypatch.setattr(projection, "load", broken)
    with pytest.raises(NornError, match=code):
        cdz.read(store, query(), (event,))


def test_a_genuine_projection_failure_is_still_a_stale_facet(store, monkeypatch):
    event = store.write(request("tuesday"))["event_id"]
    store.project_binding("B0")

    def stale(*args, **kwargs):
        raise NornError("BINDING_MANIFEST_MISMATCH")

    monkeypatch.setattr(projection, "load", stale)
    assert cdz.read(store, query(), (event,))[event].state == cdz.STALE


def test_the_exact_reader_imports_no_decoder():
    import ast

    import norn.embedding.cdz as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    assert not any("decoder" in name or "reconstruction" in name for name in imported)
