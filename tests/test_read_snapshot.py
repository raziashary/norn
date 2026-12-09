"""The cached read snapshot returns exactly what uncached reads return (ADR-0041)."""

from contextlib import nullcontext

import pytest
from conftest import HOST, TUESDAY, clock, request

from norn.canonical.corrections import CorrectionRequest
from norn.contracts.errors import NornError
from norn.governance.access import Access, HostIdentity
from norn.integration.engine import Engine
from norn.retrieval import exact
from norn.retrieval.contracts import RecallRequest


def asked():
    return RecallRequest("parked", clock(valid=TUESDAY))


def mixed(engine):
    """Corrections, a contradiction, added evidence, a labelled source and a denial."""
    ids = {p: engine.write(request(f"d-{p}", place=p)) for p in ("A", "B", "C", "D", "E", "F")}

    def link(name, place, kind, target):
        return engine.write(
            request(name, place=place),
            correction=CorrectionRequest(
                ids[target]["atom_ids"][0], kind, "parking", TUESDAY, None, "synthetic"
            ),
        )

    link("replace", "A2", "SUPERSEDES", "A")
    link("against", "B2", "CONTRADICTS", "B")
    link("again", "C", "ADDITIONAL_EVIDENCE", "C")
    source = engine.registry.source_for_atom(ids["D"]["atom_ids"][0])["source_id"]
    engine.access.set_scope(source, "secret")
    engine.access.grant("reader", "READ")
    engine.access.grant("reader", "READ", revoke=True, scope="secret")
    engine.deny(ids["E"]["event_id"], "deny-e", "synthetic")


@pytest.mark.parametrize("principal", [HOST.principal, "reader"])
def test_cached_and_uncached_reads_agree(engine, monkeypatch, principal):
    mixed(engine)
    host = HostIdentity(HOST.namespace, principal)
    with Engine(engine.root, host) as reading:
        cached = exact.eligible(reading, asked())
    monkeypatch.setattr(Access, "read_snapshot", lambda self: nullcontext())
    monkeypatch.setattr("norn.canonical.sources.SourceStore.cached", lambda self: nullcontext())
    with Engine(engine.root, host) as reading:
        plain = exact.eligible(reading, asked())
    assert cached == plain
    texts = {r.text for r in cached.records}
    assert ("Alex parked in D." in texts) == (principal == HOST.principal)
    assert "Alex parked in E." not in texts and "Alex parked in A2." in texts


@pytest.mark.parametrize("change", ["deny", "revoke"])
def test_a_change_of_access_during_a_snapshot_fails_it(engine, change):
    first = engine.write(request("first", place="ZoneA"))
    with Engine(engine.root, HOST) as other:
        with pytest.raises(NornError, match="QUERY_SECURITY_CHANGED"):
            with engine.read_snapshot():
                assert engine.access.eligible("READ", first["event_id"])
                if change == "deny":
                    other.deny(first["event_id"], "meanwhile", "synthetic")
                else:
                    other.access.grant("someone", "READ")
                # The view is consistent: it still answers as it did.
                assert engine.access.eligible("READ", first["event_id"])
    if change == "deny":
        assert not engine.access.eligible("READ", first["event_id"])


def test_a_write_during_a_snapshot_is_allowed(engine):
    engine.write(request("first", place="ZoneA"))
    count = "SELECT count(*) FROM events"
    with Engine(engine.root, HOST) as other:
        with engine.read_snapshot():
            assert engine.db.connection.execute(count).fetchone()[0] == 1
            other.write(request("second", place="ZoneB"))
            assert engine.db.connection.execute(count).fetchone()[0] == 1
    assert engine.db.connection.execute(count).fetchone()[0] == 2


def test_nothing_is_remembered_after_the_snapshot(engine):
    first = engine.write(request("first", place="ZoneA"))
    with engine.read_snapshot():
        assert engine.access.eligible("READ", first["event_id"])
    engine.deny(first["event_id"], "after", "synthetic")
    assert not engine.access.eligible("READ", first["event_id"])


@pytest.mark.parametrize("change", ["deny", "revoke"])
def test_a_recall_fails_when_access_changes_while_it_runs(engine, monkeypatch, change):
    from norn.retrieval import service

    first = engine.write(request("first", place="ZoneA"))
    engine.write(request("second", place="ZoneB"))
    engine.project()
    engine.access.grant("someone", "READ")
    real = service.assemble_hits
    with Engine(engine.root, HOST) as other:

        def meanwhile(*args, **kwargs):
            if change == "deny":
                other.deny(first["event_id"], "meanwhile", "synthetic")
            else:
                other.access.grant("someone", "READ", revoke=True)
            return real(*args, **kwargs)

        monkeypatch.setattr(service, "assemble_hits", meanwhile)
        with pytest.raises(NornError, match="QUERY_SECURITY_CHANGED"):
            engine.recall(asked())
