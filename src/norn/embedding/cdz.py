"""CDZ-A: the retrieved identity addresses the exact stored facets (P07-T01).

The code acts as an address. Given event ids the reader returns what the binding projection
stored for them, read back through the same guards as every binding recall (current corpus,
manifest, span digests, revision), and then checks that the stored facet texts are the ones the
current canonical records derive. No decoder is on this path: an event that is not eligible, a
projection that is not ready, or a facet that does not match the canonical records is reported
as such and never filled in from a latent or from a neighbour (blueprint section 12, CDZ-A).

Three states, kept apart because they mean different things to a caller:

- ``EXACT``: the facet text was stored, read back and equals the canonical derivation.
  A facet that does not apply (no observed action for the actions facet) is present as ``None``,
  reported as ``NOT_APPLICABLE``; it is a fact about the event, not a failure.
- ``UNAVAILABLE``: the event is absent or not readable for this principal at this snapshot (the
  two are not distinguished, so a denied event leaks nothing), or no ready projection covers the
  current state.
- ``STALE``: a projection exists but fails a readback guard or disagrees with the canonical
  records: wrong revision, changed source span, or facet text that is not the derivation.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from norn.contracts.budgets import QueryBudget
from norn.contracts.errors import NornError, require
from norn.features.views import FACETS, derive
from norn.projection import binding as projection
from norn.retrieval import exact
from norn.retrieval.contracts import RecallRequest, Record

if TYPE_CHECKING:
    from norn.integration.engine import Engine

REVISION = "cdz-a-exact-facets-v1"
VARIANT = "B0"  # the projection variant whose payload carries the unmodified facet texts
EXACT = "EXACT"
UNAVAILABLE = "UNAVAILABLE"
STALE = "STALE"
MAX_EVENTS = 256

_NOT_READY = "BINDING_PROJECTION_NOT_READY"
# A lost authorization, a deadline, a cancellation or an exhausted budget is not a stale facet:
# the caller must see it raise instead of rebuilding after a timeout.
_PROPAGATE = frozenset(
    {
        "NOT_AUTHORIZED_OR_NOT_FOUND",
        "QUERY_SECURITY_CHANGED",
        "QUERY_DEADLINE",
        "QUERY_CANCELLED",
        "PROJECTION_ARTIFACT_BUDGET",
        "STORE_QUERY_UNAVAILABLE",
    }
)


@dataclass(frozen=True)
class SourceLocator:
    source_version: str
    start_byte: int
    end_byte: int
    sha256: str


@dataclass(frozen=True)
class FacetRead:
    event_id: str
    state: str
    reason: str | None
    snapshot_id: str | None
    facets: tuple[tuple[str, str | None], ...]  # (name, text); None is NOT_APPLICABLE
    sources: tuple[SourceLocator, ...]

    @property
    def exact(self) -> bool:
        return self.state == EXACT

    def text(self, facet: str) -> str | None:
        require(self.state == EXACT, "FACET_NOT_EXACT")
        require(facet in FACETS, "UNKNOWN_FACET")
        return dict(self.facets)[facet]

    def not_applicable(self) -> tuple[str, ...]:
        return tuple(name for name, text in self.facets if text is None)


def _ready_before(engine: Engine) -> bool:
    """Whether a ready projection of this variant exists for an older snapshot or epoch."""
    row = engine.db.connection.execute(
        "SELECT 1 FROM binding_manifests m JOIN binding_ready r "
        "ON m.ns=r.ns AND m.id=r.manifest_id WHERE m.ns=? AND m.variant=? LIMIT 1",
        (engine.access.ns, VARIANT),
    ).fetchone()
    return row is not None


def _failure(event_id: str, state: str, reason: str) -> FacetRead:
    return FacetRead(event_id, state, reason, None, (), ())


def read(
    engine: Engine,
    request: RecallRequest,
    event_ids: tuple[str, ...],
    *,
    budget: QueryBudget | None = None,
) -> dict[str, FacetRead]:
    """Read the stored exact facets of ``event_ids`` at the request's clock.

    The result has one entry per requested id. Authorization is the existing one: the principal
    needs READ, and only events in the current eligible corpus are served. Raises for a request
    that is not well formed or for a lost authorization (the caller must not see a partial read
    after a revocation)."""
    require(
        type(event_ids) is tuple
        and 0 < len(event_ids) <= MAX_EVENTS
        and len(set(event_ids)) == len(event_ids)
        and all(type(e) is str and bool(e) for e in event_ids),
        "FACET_EVENT_IDS",
    )
    owned = budget or QueryBudget(request.deadline_ms)
    out: dict[str, FacetRead] = {}
    with owned.sqlite_guard(engine.db.connection):
        corpus = exact.eligible(engine, request, owned.checkpoint)
        require(len(corpus.records) <= 4096, "BINDING_CORPUS_BUDGET")
        by_event: dict[str, list[Record]] = {}
        for record in corpus.records:
            by_event.setdefault(record.event_id, []).append(record)
        wanted = [e for e in event_ids if e in by_event]
        for event_id in event_ids:
            if event_id not in by_event:
                out[event_id] = _failure(event_id, UNAVAILABLE, "NOT_ELIGIBLE_OR_ABSENT")
        if not wanted:
            return out
        try:
            identity, payloads = projection.load(engine, corpus, VARIANT, "NONE", owned)
        except NornError as error:
            if error.code in _PROPAGATE:
                raise
            state, code = UNAVAILABLE, error.code
            if error.code != _NOT_READY:
                state = STALE
            elif _ready_before(engine):
                state, code = STALE, "PROJECTION_BEHIND_CANONICAL"
            for event_id in wanted:
                out[event_id] = _failure(event_id, state, code)
            return {e: out[e] for e in event_ids}
        for event_id in wanted:
            owned.checkpoint()
            records = tuple(sorted(by_event[event_id], key=lambda r: r.key))
            out[event_id] = _one(event_id, records, identity, payloads)
    return {e: out[e] for e in event_ids}


def _one(
    event_id: str, records: tuple[Record, ...], identity: str, payloads: dict[str, dict[str, Any]]
) -> FacetRead:
    payload = payloads[records[0].key]
    texts = payload["texts"]
    if (
        type(texts) is not list
        or len(texts) != len(FACETS)
        or any(payloads[r.key]["event_id"] != event_id for r in records)
    ):
        return _failure(event_id, STALE, "FACET_PAYLOAD_IDENTITY")
    # The stored text must be what the canonical records derive now, with the facet fan-out the
    # projection was built under (the mask says which); anything else is a stale or foreign facet.
    accepted = {derive(records).texts, derive(records, full_fanout=True).texts}
    if tuple(texts) not in accepted:
        return _failure(event_id, STALE, "FACET_TEXT_NOT_DERIVED_FROM_CANONICAL")
    sources = tuple(
        sorted(
            {SourceLocator(r.source_version, r.start_byte, r.end_byte, r.sha256) for r in records},
            key=lambda s: (s.source_version, s.start_byte, s.end_byte, s.sha256),
        )
    )
    return FacetRead(
        event_id, EXACT, None, identity, tuple(zip(FACETS, texts, strict=True)), sources
    )
