"""Local synthetic operator CLI; caller identity comes from the trusted host options."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, NoReturn

from norn import __version__
from norn.canonical.corrections import CorrectionRequest, retract
from norn.canonical.database import SCHEMA_VERSION
from norn.canonical.migrate import upgrade
from norn.canonical.registry import WriteRequest
from norn.consolidation import invalidation, proposals, review
from norn.consolidation.aggregates import AggregateSpec
from norn.contracts.errors import NornError, require
from norn.contracts.evidence import Epistemic, EpistemicState, TaggedValue
from norn.contracts.identity import Namespace, ObjectRef, canonical
from norn.contracts.time import QueryClock, TimeKind, TimeValue, parse_instant
from norn.extraction.atoms import FixtureAtom
from norn.governance.access import HostIdentity
from norn.governance.deletion import purge_status
from norn.governance.temporal import yesterday
from norn.graph import retention as graph_retention
from norn.integration import continuity
from norn.integration.context import context
from norn.integration.engine import Engine
from norn.projection.contracts import BACKENDS
from norn.projection.purge import purge as purge_content
from norn.projection.restore import ledger, restore
from norn.retrieval.contracts import RecallRequest
from norn.telemetry.audit import audit


def fields(data: object, required: set[str], optional: set[str] | None = None) -> dict[str, Any]:
    require(
        type(data) is dict
        and required <= data.keys()
        and data.keys() <= required | (optional or set()),
        "INVALID_FIELDS",
    )
    return data  # type: ignore[return-value]


def parse_time(raw: object) -> TimeValue:
    data = fields(raw, {"kind"}, {"start", "end", "source_timezone", "precision", "reason"})
    return TimeValue(
        TimeKind(data["kind"]),
        parse_instant(data["start"]) if data.get("start") is not None else None,
        parse_instant(data["end"]) if data.get("end") is not None else None,
        data.get("source_timezone", "UTC"),
        data.get("precision", "microsecond"),
        data.get("reason"),
    )


def parse_value(raw: object, namespace: Namespace) -> TaggedValue:
    data = fields(raw, {"tag", "value"})
    value = data["value"]
    if data["tag"] == "TIME":
        value = parse_time(value)
    elif data["tag"] == "ENTITY_REF":
        ref = fields(value, {"object_id", "kind"})
        value = ObjectRef(namespace, ref["kind"], ref["object_id"])
    return TaggedValue(data["tag"], value)


def parse_write(raw: object, host: HostIdentity) -> tuple[WriteRequest, CorrectionRequest | None]:
    data = fields(
        raw,
        {
            "delivery",
            "occurrence",
            "content",
            "event_time",
            "observed_at",
            "atoms",
            "schema_version",
        },
        {"correction"},
    )
    require(type(data["content"]) is str and type(data["atoms"]) is list, "INVALID_FIELDS")
    require(len(data["atoms"]) <= 64, "ATOM_BUDGET")
    atoms = []
    for raw_atom in data["atoms"]:
        atom = fields(
            raw_atom,
            {"subject", "predicate", "value", "start", "end", "epistemic"},
            {"original_origin", "qualifiers", "unresolved"},
        )
        qualifiers = atom.get("qualifiers", {})
        require(type(qualifiers) is dict and len(qualifiers) <= 16, "INVALID_QUALIFIERS")
        atoms.append(
            FixtureAtom(
                atom["subject"],
                atom["predicate"],
                parse_value(atom["value"], host.namespace),
                atom["start"],
                atom["end"],
                EpistemicState(
                    Epistemic(atom["epistemic"]),
                    Epistemic(atom["original_origin"]) if atom.get("original_origin") else None,
                ),
                tuple(sorted(qualifiers.items())),
                atom.get("unresolved", False),
            )
        )
    correction = None
    if "correction" in data:
        entry = fields(
            data["correction"],
            {"prior_atom", "classification", "scope", "valid_from", "valid_to", "reason"},
        )
        correction = CorrectionRequest(
            entry["prior_atom"],
            entry["classification"],
            entry["scope"],
            parse_instant(entry["valid_from"]),
            parse_instant(entry["valid_to"]) if entry["valid_to"] else None,
            entry["reason"],
        )
    return (
        WriteRequest(
            host.principal,
            data["delivery"],
            data["occurrence"],
            data["content"].encode(),
            parse_time(data["event_time"]),
            parse_instant(data["observed_at"]),
            tuple(atoms),
            data["schema_version"],
        ),
        correction,
    )


TIMED_OUT = {"QUERY_DEADLINE", "QUERY_CANCELLED"}


class _Parser(argparse.ArgumentParser):
    """Argument errors use the same JSON envelope as every other refusal."""

    def error(self, message: str) -> NoReturn:
        # The message can quote argument values, so it is not repeated.
        raise NornError("INVALID_ARGUMENTS")


def parser() -> argparse.ArgumentParser:
    result = _Parser(description=__doc__)
    result.add_argument("--store", type=Path)
    result.add_argument("--tenant", default="synthetic")
    result.add_argument("--workspace", default="pilot")
    result.add_argument("--partition", default="local")
    result.add_argument("--principal", default="operator")
    result.add_argument("--model-root", type=Path)
    result.add_argument("--enable-models", action="store_true")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities")
    relative = commands.add_parser("resolve-time")
    relative.add_argument("relative")
    relative.add_argument("--evaluation-time", required=True)
    relative.add_argument("--timezone", required=True)
    commands.add_parser("init")
    commands.add_parser("project", help="Explicitly build and read back local projections")
    commands.add_parser(
        "graph-status", help="The graph capability beside what this store has published"
    )
    recall = commands.add_parser("recall", help="Recall against a ready, source-verified snapshot")
    recall.add_argument("--input", type=Path, required=True)
    binding_project = commands.add_parser(
        "binding-project", help="Explicit opt-in binding projection"
    )
    binding_project.add_argument("--variant", required=True)
    binding_project.add_argument("--checkpoint", type=Path)
    binding_project.add_argument("--full-fanout", action="store_true")
    binding_recall = commands.add_parser("binding-recall", help="Source-verified binding recall")
    binding_recall.add_argument("--variant", required=True)
    binding_recall.add_argument("--checkpoint", type=Path)
    binding_recall.add_argument("--input", type=Path, required=True)
    write = commands.add_parser("write")
    write.add_argument("--input", type=Path, required=True)
    read = commands.add_parser("read")
    read.add_argument("event_id")
    read.add_argument("--evaluation-time", required=True)
    read.add_argument("--timezone", required=True)
    read.add_argument(
        "--basis", required=True, choices=["EVENT_TIME", "VALID_TIME", "KNOWLEDGE_AT"]
    )
    read.add_argument("--valid-at", required=True)
    read.add_argument("--knowledge-at", required=True)
    read.add_argument("--snapshot", type=int)
    journal = commands.add_parser("journal")
    journal.add_argument("--after", type=int, default=0)
    journal.add_argument("--limit", type=int, default=100)
    for operation in ("grant", "revoke"):
        command = commands.add_parser(operation)
        command.add_argument("target_principal")
        command.add_argument("operation", choices=["READ", "WRITE", "ADMIN"])
    deny = commands.add_parser("deny")
    deny.add_argument("selector")
    deny.add_argument("--request-id", required=True)
    deny.add_argument("--reason", required=True)
    commands.add_parser("audit", help="Namespace counts without text, names or identifiers")
    commands.add_parser("upgrade", help="Migrate an older store; needs ADMIN")
    purging = commands.add_parser(
        "purge", help="Irreversibly erase what a denial names, after a verified backup"
    )
    purging.add_argument("--request-id", required=True)
    purging.add_argument("--backup", type=Path, required=True)
    purge = commands.add_parser("purge-status")
    purge.add_argument("request_id")
    retraction = commands.add_parser("retract")
    retraction.add_argument("atom_id")
    retraction.add_argument("--valid-from", required=True)
    retraction.add_argument("--valid-to")
    retraction.add_argument("--reason", required=True)
    exporting = commands.add_parser(
        "security-ledger", help="Export grants, labels and denials for a later restore"
    )
    exporting.add_argument("--output", type=Path, required=True)
    restoring = commands.add_parser(
        "restore", help="Restore a backup into a new store and reapply later restrictions"
    )
    restoring.add_argument("--backup", type=Path, required=True)
    restoring.add_argument("--ledger", type=Path, required=True)
    carrying = commands.add_parser(
        "continuity", help="Pack a recall for the next turn, or re-read a packet"
    )
    carrying.add_argument("--input", type=Path, required=True)
    consolidation = commands.add_parser(
        "consolidate", help="Source-linked counts that are served only after review"
    )
    consolidation.add_argument("--input", type=Path, required=True)
    backup = commands.add_parser("backup")
    backup.add_argument("destination", type=Path)
    return result


def parse_clock(value: object) -> QueryClock:
    data = fields(
        value,
        {"evaluation_time", "timezone", "basis", "valid_at", "knowledge_at"},
        {"snapshot"},
    )
    return QueryClock(
        parse_instant(data["evaluation_time"]),
        data["timezone"],
        data["basis"],
        parse_instant(data["valid_at"]),
        parse_instant(data["knowledge_at"]),
        data.get("snapshot"),
    )


def parse_recall(raw: object) -> RecallRequest:
    data = fields(
        raw, {"text", "clock"}, set(RecallRequest.__dataclass_fields__) - {"text", "clock"}
    )
    data = dict(data)
    query_clock = parse_clock(data.pop("clock"))
    for field in ("predicates", "requested_fields"):
        if field in data:
            require(type(data[field]) is list, "INVALID_FIELDS")
            data[field] = tuple(data[field])
    for field in ("event_start", "event_end"):
        if data.get(field) is not None:
            data[field] = parse_instant(data[field])
    if "arm" in data:
        data["arm"] = graph_retention.resolve_arm(data["arm"])
    return RecallRequest(clock=query_clock, **data)


def carry(engine: Engine, request: object) -> object:
    """Next-turn continuity: pack this turn's recall, or re-read a packet."""
    require(type(request) is dict and "action" in request, "INVALID_CONTRACT")
    assert isinstance(request, dict)
    if request["action"] == "pack":
        data = fields(request, {"action", "recall", "goal"}, {"attempts"})
        attempts = data.get("attempts", [])
        require(type(attempts) is list, "INVALID_FIELDS")
        current = context(engine.recall(parse_recall(data["recall"])))
        packet = continuity.pack(engine, current, goal=data["goal"], attempts=tuple(attempts))
        return {"context": current, "packet": packet}
    require(request["action"] == "resume", "FEATURE_NOT_SUPPORTED")
    data = fields(request, {"action", "packet", "clock"})
    return continuity.resume(engine, data["packet"], parse_clock(data["clock"]))


def consolidate(engine: Engine, request: object) -> object:
    """Counts with sources: propose, review, show or list what needs a new proposal."""
    require(type(request) is dict and "action" in request, "INVALID_CONTRACT")
    assert isinstance(request, dict)
    action = request["action"]
    required = {
        "propose": {"scope", "predicate", "window_start", "window_end"},
        "review": {"proposal", "decision", "reason"},
        "show": {"proposal"},
        "pending": set(),
    }
    require(action in required, "FEATURE_NOT_SUPPORTED")
    data = fields(request, {"action", "clock"} | required[action], set())
    clock = parse_clock(data["clock"])
    if action == "propose":
        spec = AggregateSpec(
            data["scope"],
            data["predicate"],
            parse_instant(data["window_start"]),
            parse_instant(data["window_end"]),
        )
        return {"proposal": proposals.propose(engine, spec, clock), "state": "NOT_APPROVED"}
    if action == "review":
        review.decide(engine, data["proposal"], data["decision"], data["reason"], clock)
        return {"proposal": data["proposal"], "decision": data["decision"]}
    if action == "show":
        return review.serve(engine, data["proposal"], clock)
    return {"stale": invalidation.pending_rederivation(engine, clock)}


def execute(args: argparse.Namespace) -> object:
    if args.command == "resolve-time":
        require(args.relative == "yesterday", "FEATURE_NOT_SUPPORTED")
        evaluation = parse_instant(args.evaluation_time)
        clock = QueryClock(evaluation, args.timezone, "EVENT_TIME", evaluation, evaluation)
        return {
            "evaluation_time": args.evaluation_time,
            "timezone": args.timezone,
            "resolved": yesterday(clock).payload(),
        }
    if args.command == "capabilities":
        return {
            "version": __version__,
            "profile": "synthetic-local-canonical-v1",
            "generative_llm": "DISABLED",
            "providers_loaded": [],
            "models_loaded": [],
            "search": ["R0", "R1", "R2", "R3"],
            "binding": ["B0", "B1", "B2", "B3", "B4", "S3", "S4"],
            "graph": graph_retention.capability(),
            "denoising": "FEATURE_NOT_SUPPORTED",
            "local_models": "EXPLICIT_ENABLE_AND_PINNED_ASSETS_REQUIRED",
            "external_workers": "FEATURE_NOT_SUPPORTED",
            "physical_purge": "EXPLICIT_LOCAL_STORE_ONLY",
            "consolidation": "C1_REVIEWED_ONLY",
            "runtime_schema": SCHEMA_VERSION,
            "backends": BACKENDS,
        }
    require(args.store is not None, "STORE_REQUIRED")
    host = HostIdentity(Namespace(args.tenant, args.workspace, args.partition), args.principal)
    if args.command == "upgrade":
        return upgrade(args.store, host)
    if args.command == "restore":
        with args.ledger.open("rb") as stream:
            raw = stream.read(16_777_217)
        require(len(raw) <= 16_777_216, "REQUEST_BUDGET")
        return restore(
            args.backup,
            args.store,
            json.loads(raw),
            host,
            model_root=args.model_root,
            enable_models=args.enable_models,
        )
    with Engine(
        args.store,
        host,
        create=args.command == "init",
        model_root=args.model_root,
        enable_models=args.enable_models,
    ) as engine:
        match args.command:
            case "init":
                engine.access.bootstrap()
                return {"initialized": True, "namespace": host.namespace.key}
            case "write":
                with args.input.open("rb") as stream:
                    raw = stream.read(2_097_153)
                require(len(raw) <= 2_097_152, "REQUEST_BUDGET")
                request, correction = parse_write(json.loads(raw), host)
                return engine.write(request, correction=correction)
            case "project":
                return engine.project()
            case "security-ledger":
                require(not args.output.exists(), "DESTINATION_EXISTS")
                held = ledger(engine)
                args.output.write_text(canonical(held), encoding="utf-8")
                return {"written": str(args.output), "digest": held["digest"]}
            case "continuity":
                with args.input.open("rb") as stream:
                    raw = stream.read(131_073)
                require(len(raw) <= 131_072, "REQUEST_BUDGET")
                return carry(engine, json.loads(raw))
            case "consolidate":
                with args.input.open("rb") as stream:
                    raw = stream.read(131_073)
                require(len(raw) <= 131_072, "REQUEST_BUDGET")
                return consolidate(engine, json.loads(raw))
            case "graph-status":
                return engine.graph_status()
            case "binding-project":
                return engine.project_binding(
                    args.variant, args.checkpoint, full_fanout=args.full_fanout
                )
            case "recall" | "binding-recall":
                with args.input.open("rb") as stream:
                    raw = stream.read(131_073)
                require(len(raw) <= 131_072, "REQUEST_BUDGET")
                recall_request = parse_recall(json.loads(raw))
                if args.command == "binding-recall":
                    return engine.recall_binding(
                        recall_request, args.variant, args.checkpoint
                    ).serialize()
                return engine.recall(recall_request).serialize()
            case "read":
                clock = QueryClock(
                    parse_instant(args.evaluation_time),
                    args.timezone,
                    args.basis,
                    parse_instant(args.valid_at),
                    parse_instant(args.knowledge_at),
                    args.snapshot,
                )
                return engine.read(args.event_id, clock).serialize()
            case "journal":
                return engine.journal(args.after, args.limit)
            case "grant" | "revoke":
                engine.access.grant(
                    args.target_principal, args.operation, revoke=args.command == "revoke"
                )
                return {"updated": True}
            case "deny":
                return engine.deny(args.selector, args.request_id, args.reason)
            case "audit":
                return audit(engine)
            case "purge":
                return purge_content(engine, args.request_id, args.backup)
            case "purge-status":
                return purge_status(engine.registry, args.request_id)
            case "retract":
                seq = retract(
                    engine.registry,
                    args.atom_id,
                    parse_instant(args.valid_from),
                    parse_instant(args.valid_to) if args.valid_to else None,
                    args.reason,
                )
                return {"commit_seq": seq, "status": "RETRACTED"}
            case "backup":
                return engine.backup(args.destination)
    raise NornError("FEATURE_NOT_SUPPORTED")


def _envelope(error: NornError) -> None:
    print(json.dumps(error.envelope(), sort_keys=True))


def main() -> int:
    """Exit 0 answered, 2 refused, 3 storage or internal failure, 4 deadline or cancellation."""
    try:
        args = parser().parse_args()
        result = execute(args)
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True))
        # A recall cut short still prints what it knows, but is not a success.
        cut = isinstance(result, dict) and result.get("reason") in TIMED_OUT
        return 4 if cut else 0
    except NornError as error:
        _envelope(error)
        if error.code in TIMED_OUT:
            return 4
        return 3 if error.stage == "storage" else 2
    except ValueError, TypeError, KeyError, UnicodeError, RecursionError:
        _envelope(NornError("INVALID_REQUEST"))
        return 2
    except sqlite3.Error, OSError:
        _envelope(NornError("STORAGE_UNAVAILABLE", "storage"))
        return 3
    except KeyboardInterrupt:
        _envelope(NornError("QUERY_CANCELLED", "interrupted"))
        return 4
    except Exception as error:
        # The type name only: an exception message can carry source text.
        _envelope(NornError("INTERNAL_ERROR", type(error).__name__))
        return 3


if __name__ == "__main__":
    sys.exit(main())
