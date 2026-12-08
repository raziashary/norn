"""Carry a task to the next turn without carrying its evidence.

A packet holds handles, gaps and the caller's notes, never source text. The next turn reads
every handle again from the canonical store under current access, so a correction, a denial or a
revocation recorded between the turns is visible, and a packet is never a source of truth. The
packet comes back from the caller and is checked as untrusted input.

The caller keeps the packet, so Norn cannot purge it: identifiers, digests of the quoted spans
and the omission count stay in it after a denial.
"""

from typing import Any

from norn.contracts.errors import NornError, require
from norn.contracts.identity import label
from norn.contracts.time import QueryClock
from norn.integration.context import HANDLE_FIELDS, NOTICE
from norn.integration.engine import Engine

SCHEMA = 1
MAX_ITEMS = 64
MAX_ATTEMPTS = 8
MAX_NOTE = 500
HIDDEN = {"NOT_AUTHORIZED_OR_NOT_FOUND", "NOT_ESTABLISHED"}
_KEYS = {
    "schema",
    "namespace",
    "principal",
    "goal",
    "status",
    "reason",
    "gaps",
    "handles",
    "eligible_not_included",
    "unverified_attempts",
    "packed",
}
_HANDLE = {*HANDLE_FIELDS, "assertion_status", "applicability"}


def _note(value: object) -> None:
    require(type(value) is str and 0 < len(value) <= MAX_NOTE, "INVALID_PACKET")


def pack(
    engine: Engine, current: dict[str, Any], *, goal: str, attempts: tuple[str, ...] = ()
) -> dict[str, Any]:
    """``current`` is the context of this turn's recall."""
    require(len(current["items"]) <= MAX_ITEMS, "PACKET_BUDGET")
    _note(goal)
    require(len(attempts) <= MAX_ATTEMPTS, "INVALID_PACKET")
    for attempt in attempts:
        _note(attempt)
    return {
        "schema": SCHEMA,
        "namespace": engine.access.ns,
        "principal": engine.access.host.principal,
        "goal": goal,
        "status": current["status"],
        "reason": current["reason"],
        "gaps": list(current["missing_fields"]),
        "handles": [
            {
                **item["handle"],
                "assertion_status": item["assertion_status"],
                "applicability": item["applicability"],
            }
            for item in current["items"]
        ],
        "eligible_not_included": current["eligible_not_included"],
        "unverified_attempts": list(attempts),
        "packed": {name: current[name] for name in ("snapshot", "knowledge_at", "valid_at")},
    }


def _checked(engine: Engine, packet: object) -> dict[str, Any]:
    require(type(packet) is dict and set(packet) == _KEYS, "INVALID_PACKET")
    assert isinstance(packet, dict)  # narrowed by the check above
    require(type(packet["schema"]) is int and packet["schema"] == SCHEMA, "INVALID_PACKET")
    # Another namespace or principal gets nothing back, not even a count.
    require(
        packet["namespace"] == engine.access.ns
        and packet["principal"] == engine.access.host.principal,
        "CONTEXT_SCOPE_MISMATCH",
    )
    for name in ("goal", "status", "reason"):
        _note(packet[name])
    require(type(packet["packed"]) is dict, "INVALID_PACKET")
    for name, limit in (("gaps", MAX_ITEMS), ("unverified_attempts", MAX_ATTEMPTS)):
        require(type(packet[name]) is list and len(packet[name]) <= limit, "INVALID_PACKET")
        for value in packet[name]:
            _note(value)
    left = packet["eligible_not_included"]
    require(left is None or (type(left) is int and left >= 0), "INVALID_PACKET")
    handles = packet["handles"]
    require(type(handles) is list and len(handles) <= MAX_ITEMS, "INVALID_PACKET")
    for handle in handles:
        require(type(handle) is dict and set(handle) == _HANDLE, "INVALID_PACKET")
        for name in _HANDLE - {"start_byte", "end_byte"}:
            label(handle[name])
        require(
            type(handle["start_byte"]) is int and type(handle["end_byte"]) is int, "INVALID_PACKET"
        )
    return packet


def _reread(engine: Engine, handle: dict[str, Any], clock: QueryClock) -> dict[str, Any]:
    gone = {"atom_id": handle["atom_id"], "state": "UNAVAILABLE"}
    try:
        event = engine.read(handle["event_id"], clock).serialize()
    except NornError as error:
        # Denied, erased and not yet recorded at this clock look the same.
        if error.code in HIDDEN:
            return gone
        raise
    for atom in event["atoms"]:
        if atom["atom_id"] != handle["atom_id"]:
            continue
        for citation in atom["citations"]:
            if all(
                citation[name] == handle[name]
                for name in ("source_version", "start_byte", "end_byte", "sha256")
            ):
                same = (
                    atom["assertion_status"] == handle["assertion_status"]
                    and atom["applicability"] == handle["applicability"]
                )
                return {
                    "atom_id": atom["atom_id"],
                    "state": "CURRENT" if same else "CHANGED",
                    "handle": {name: handle[name] for name in HANDLE_FIELDS},
                    "value": atom["value"],
                    "origin": atom["origin"],
                    "assertion_status": atom["assertion_status"],
                    "applicability": atom["applicability"],
                    "quoted_source": citation["text"],
                }
    return gone


def resume(engine: Engine, packet: object, clock: QueryClock) -> dict[str, Any]:
    """Re-read a packet's evidence. Gaps stay open until a new recall fills them."""
    checked = _checked(engine, packet)
    epoch = engine.access.check("READ")
    items = [_reread(engine, handle, clock) for handle in checked["handles"]]
    engine.access.recheck("READ", epoch)
    return {
        "notice": NOTICE,
        "goal": checked["goal"],
        "open_gaps": checked["gaps"],
        "items": items,
        "unverified_attempts": checked["unverified_attempts"],
        "eligible_not_included_when_packed": checked["eligible_not_included"],
        "authorizes_action": False,
    }
