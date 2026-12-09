"""Carry a task to the next turn without carrying its evidence.

A packet holds handles, gaps and the caller's notes, never source text. The next turn reads
every handle again from the canonical store under current access, so a correction, a denial or a
revocation recorded between the turns is visible, and a packet is never a source of truth. The
packet comes back from the caller and is checked as untrusted input.

A handle is an event id and a keyed seal over the atom and its citation. The key stays in the
store, so a holder of the packet cannot test a guessed sentence against it (atom ids, source
digests and offsets would each allow that). The caller keeps the packet, so Norn cannot purge
it: event ids and the omission count stay in it after a denial.
"""

import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Any

from norn.canonical.sources import safe_path
from norn.contracts.errors import NornError, require
from norn.contracts.identity import canonical, label
from norn.contracts.time import QueryClock
from norn.integration.context import HANDLE_FIELDS, NOTICE
from norn.integration.engine import Engine

SCHEMA = 2
KEY_FILE = "packet.key"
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
_HANDLE = {"event_id", "ref", "assertion_status", "applicability", "state_seal"}


def _key(root: Path, *, create: bool) -> bytes | None:
    """The store's seal key; only packing creates it."""
    path = root / KEY_FILE
    safe_path(path)
    if create and not path.exists():
        # Written whole under another name, then linked: a reader never sees a short key, and
        # two packers cannot replace each other's.
        staged = path.with_name(f"{KEY_FILE}.{secrets.token_hex(8)}")
        try:
            with open(staged, "xb", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
                stream.write(secrets.token_bytes(32))
            try:
                os.link(staged, path)
            except FileExistsError:
                pass
        finally:
            staged.unlink(missing_ok=True)
    try:
        key = path.read_bytes()
    except FileNotFoundError:
        return None
    require(len(key) == 32, "PACKET_KEY_INTEGRITY")
    return key


def _seal(engine: Engine, key: bytes, handle: dict[str, Any]) -> str:
    covered = [engine.access.ns, engine.access.host.principal]
    covered.extend(handle[name] for name in HANDLE_FIELDS)
    return hmac.new(key, canonical(covered).encode(), hashlib.sha256).hexdigest()


def _state_seal(engine: Engine, key: bytes, handle: dict[str, Any]) -> str:
    """Binds the status a holder was told to its reference, so editing it is detected."""
    covered = [engine.access.ns, engine.access.host.principal, "state"]
    covered.extend(handle[name] for name in ("ref", "assertion_status", "applicability"))
    return hmac.new(key, canonical(covered).encode(), hashlib.sha256).hexdigest()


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
    engine.access.check("READ")
    key = _key(engine.root, create=True)
    assert key is not None  # created above
    handles = []
    for item in current["items"]:
        held = {
            "event_id": item["handle"]["event_id"],
            "ref": _seal(engine, key, item["handle"]),
            "assertion_status": item["assertion_status"],
            "applicability": item["applicability"],
        }
        handles.append({**held, "state_seal": _state_seal(engine, key, held)})
    return {
        "schema": SCHEMA,
        "namespace": engine.access.ns,
        "principal": engine.access.host.principal,
        "goal": goal,
        "status": current["status"],
        "reason": current["reason"],
        "gaps": list(current["missing_fields"]),
        "handles": handles,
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
        for name in _HANDLE:
            label(handle[name])
    return packet


def _reread(engine: Engine, handle: dict[str, Any], clock: QueryClock) -> dict[str, Any]:
    gone = {"event_id": handle["event_id"], "ref": handle["ref"], "state": "UNAVAILABLE"}
    key = _key(engine.root, create=False)
    if key is not None:
        require(
            hmac.compare_digest(
                _state_seal(engine, key, handle).encode(), handle["state_seal"].encode()
            ),
            "INVALID_PACKET",
        )
    try:
        event = engine.read(handle["event_id"], clock).serialize()
    except NornError as error:
        # Denied, erased and not yet recorded at this clock look the same.
        if error.code in HIDDEN:
            return gone
        raise
    for atom in event["atoms"]:
        for citation in atom["citations"]:
            found = {"event_id": handle["event_id"], "atom_id": atom["atom_id"]}
            found.update({name: citation[name] for name in HANDLE_FIELDS if name in citation})
            if key is None or not hmac.compare_digest(
                _seal(engine, key, found).encode(), handle["ref"].encode()
            ):
                continue
            same = (
                atom["assertion_status"] == handle["assertion_status"]
                and atom["applicability"] == handle["applicability"]
            )
            return {
                "atom_id": atom["atom_id"],
                "state": "CURRENT" if same else "CHANGED",
                "handle": found,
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
