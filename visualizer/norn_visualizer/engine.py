"""Calls into Norn through ``norn.cli.execute``: the same code path as the ``norn`` command.

Nothing here decides what is true, allowed or erased. It builds the command's arguments, runs it,
and hands the command's own JSON back. The only state the visualizer keeps is a list of record ids
(no text, no values) and the requests it issued, so a purged record leaves no text behind here.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SOURCE = Path(__file__).resolve().parents[2] / "src"
if (SOURCE / "norn").is_dir() and str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))

from norn import cli  # noqa: E402
from norn.contracts.errors import NornError  # noqa: E402

MARKER = ".norn-visualizer-store"
LABEL = re.compile(r"[A-Za-z0-9_.:@-]{1,128}")
HIDDEN = "NOT_AUTHORIZED_OR_NOT_FOUND"
REASONS = ("privacy-request", "wrong-person", "test-data", "retention-expired")


class Refused(Exception):
    """A request the visualizer refuses before it reaches Norn."""

    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def now() -> datetime:
    return datetime.now(UTC)


def instant(value: datetime) -> str:
    return value.isoformat(timespec="microseconds")


class Studio:
    """One demo store under ``root`` and the commands that act on it."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.store = self.root / "store"
        self.backups = self.root / "backups"
        self.work = self.root / "work"
        self.index = self.root / "records.json"
        self.lock = threading.RLock()

    # -- running a command ------------------------------------------------------------------

    def run(self, *arguments: str, body: object | None = None) -> Any:
        """Runs one ``norn`` command; returns its JSON, or the error envelope the command prints."""
        with self.lock:
            command = ["--store", str(self.store), *arguments]
            if body is not None:
                self.work.mkdir(parents=True, exist_ok=True)
                path = self.work / "request.json"
                path.write_text(json.dumps(body), encoding="utf-8")
                command += ["--input", str(path)]
            try:
                result = cli.execute(cli.parser().parse_args(command))
            except NornError as error:
                return error.envelope()
            except ValueError, TypeError, KeyError, UnicodeError:
                return NornError("INVALID_REQUEST").envelope()
            except Exception as error:  # the type name only: a message can carry source text
                return NornError("INTERNAL_ERROR", type(error).__name__).envelope()
            return result

    # -- the visualizer's own record list ----------------------------------------------------

    def records(self) -> list[dict[str, Any]]:
        if not self.index.exists():
            return []
        loaded = json.loads(self.index.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, list) else []

    def save(self, records: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.index.write_text(json.dumps(records, indent=1), encoding="utf-8")

    @property
    def exists(self) -> bool:
        return (self.store / "canonical.sqlite3").exists()

    # -- store lifecycle ---------------------------------------------------------------------

    def create(self) -> dict[str, Any]:
        with self.lock:
            if self.exists:
                return {"initialized": True, "created": False}
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / MARKER).write_text("created by the Norn visualizer\n", encoding="utf-8")
            made = self.run("init")
            self.save([])
            return {**made, "created": "error" not in made}

    def reset(self, recreate: bool = True) -> dict[str, Any]:
        """Deletes the demo store this tool created, after checking its marker."""
        with self.lock:
            if not (self.root / MARKER).exists():
                raise Refused("NOT_A_VISUALIZER_STORE", 409)
            for name in ("store", "backups", "work"):
                shutil.rmtree(self.root / name, ignore_errors=True)
            self.index.unlink(missing_ok=True)
            return self.create() if recreate else {"initialized": False, "created": False}

    # -- writing -----------------------------------------------------------------------------

    def write(self, data: dict[str, Any]) -> dict[str, Any]:
        sentence = _text(data, "sentence", 400)
        subject = _label(data, "subject")
        predicate = _label(data, "predicate")
        value = _text(data, "value", 200)
        day = _day(data.get("day"))
        if subject not in sentence or value not in sentence:
            raise Refused("SENTENCE_MUST_CONTAIN_WHO_AND_VALUE")
        stamp = f"{day}T09:00:00+00:00"
        count = len(self.records()) + 1
        body: dict[str, Any] = {
            "schema_version": 1,
            "delivery": f"visualizer-{count}-{now().timestamp():.0f}",
            "occurrence": f"visualizer-{count}",
            "content": sentence,
            "event_time": {"kind": "EXACT", "start": stamp},
            "observed_at": stamp,
            "atoms": [
                {
                    "subject": subject,
                    "predicate": predicate,
                    "value": {"tag": "TEXT", "value": value},
                    "start": 0,
                    "end": len(sentence),
                    "epistemic": "USER_REPORTED",
                    "qualifiers": {"scope": data.get("scope") or predicate},
                }
            ],
        }
        correct = data.get("correct")
        if correct:
            prior = _label(correct, "atom_id")
            body["correction"] = {
                "prior_atom": prior,
                "classification": "SUPERSEDES",
                "scope": data.get("scope") or predicate,
                "valid_from": stamp,
                "valid_to": None,
                "reason": "corrected-in-visualizer",
            }
        made = self.run("write", body=body)
        if "error" not in made:
            held = self.records()
            held.append(
                {
                    "event_id": made["event_id"],
                    "atom_id": made["atom_ids"][0],
                    "seq": made["commit_seq"],
                    "scope": body["atoms"][0]["qualifiers"]["scope"],
                    "denied": None,
                    "purged": False,
                }
            )
            self.save(held)
        return made

    # -- reading -----------------------------------------------------------------------------

    def moment(self, valid_at: str | None = None) -> dict[str, str]:
        current = instant(now())
        return {
            "evaluation_time": current,
            "timezone": "UTC",
            "basis": "VALID_TIME",
            "valid_at": valid_at or current,
            "knowledge_at": current,
        }

    def read_all(self) -> list[dict[str, Any]]:
        out = []
        for held in self.records():
            moment = self.moment()
            shown = self.run(
                "read",
                held["event_id"],
                "--evaluation-time",
                moment["evaluation_time"],
                "--timezone",
                "UTC",
                "--basis",
                "VALID_TIME",
                "--valid-at",
                moment["valid_at"],
                "--knowledge-at",
                moment["knowledge_at"],
            )
            item: dict[str, Any] = {
                "event_id": held["event_id"],
                "atom_id": held["atom_id"],
                "seq": held["seq"],
                "denied": held["denied"],
                "purged": held["purged"],
            }
            if shown.get("error") == HIDDEN:
                item["hidden"] = True
            elif "error" in shown:
                item["error"] = shown["error"]
            else:
                atom = shown["atoms"][0]
                citation = atom["citations"][0]
                item.update(
                    hidden=False,
                    sentence=citation["text"],
                    predicate=atom["predicate"],
                    value=atom["value"]["value"],
                    status=atom["assertion_status"],
                    applicability=atom["applicability"],
                    origin=atom["origin"],
                    event_time=shown["event_time"]["start"],
                    recorded_at=shown["recorded_at"],
                    span=[citation["start_byte"], citation["end_byte"]],
                    digest=citation["sha256"],
                    searchable=shown["searchable"],
                    projection_state=shown["projection_state"],
                )
            out.append(item)
        return out

    def recall(self, data: dict[str, Any]) -> dict[str, Any]:
        text = _text(data, "text", 300)
        body: dict[str, Any] = {"text": text, "clock": self.moment(data.get("valid_at"))}
        if data.get("predicates"):
            body["predicates"] = [_label({"p": p}, "p") for p in data["predicates"][:8]]
        if data.get("subject"):
            body["subject"] = _label(data, "subject")
        return self.run("recall", body=body)

    # -- erasure -----------------------------------------------------------------------------

    def deny(self, data: dict[str, Any]) -> dict[str, Any]:
        event_id = _label(data, "event_id")
        reason = data.get("reason")
        if reason not in REASONS:
            raise Refused("UNKNOWN_REASON")
        held = self.records()
        entry = next((r for r in held if r["event_id"] == event_id), None)
        if entry is None:
            raise Refused("UNKNOWN_RECORD", 404)
        request_id = f"req-{entry['seq']}"
        made = self.run("deny", event_id, "--request-id", request_id, "--reason", reason)
        if "error" not in made:
            entry["denied"] = {"request_id": request_id, "reason": reason}
            self.save(held)
        return made

    def purge(self, data: dict[str, Any]) -> dict[str, Any]:
        event_id = _label(data, "event_id")
        held = self.records()
        entry = next((r for r in held if r["event_id"] == event_id), None)
        if entry is None or not entry["denied"]:
            raise Refused("DENY_FIRST", 409)
        request_id = entry["denied"]["request_id"]
        self.backups.mkdir(parents=True, exist_ok=True)
        backup = self.backups / f"{request_id}.sqlite3"
        if backup.exists():
            backup.unlink()  # a backup this tool made for the same request earlier
        made = self.run("purge", "--request-id", request_id, "--backup", str(backup))
        if "error" not in made:
            entry["purged"] = True
            self.save(held)
            made["backup"] = backup.name
        return made

    def scan(self, term: str) -> dict[str, Any]:
        """Counts a term's occurrences in every file of the live store and of the backups."""
        needle = term.strip().lower().encode()
        if not 3 <= len(needle) <= 200:
            raise Refused("TERM_LENGTH")
        found = []
        with self.lock:
            for area, base in (("live store", self.store), ("backup", self.backups)):
                if not base.exists():
                    continue
                for path in sorted(p for p in base.rglob("*") if p.is_file()):
                    hits = path.read_bytes().lower().count(needle)
                    found.append(
                        {
                            "area": area,
                            "file": path.relative_to(base).as_posix(),
                            "bytes": path.stat().st_size,
                            "hits": hits,
                        }
                    )
        return {
            "files": found,
            "live": sum(f["hits"] for f in found if f["area"] == "live store"),
            "backup": sum(f["hits"] for f in found if f["area"] == "backup"),
        }

    # -- the overview ------------------------------------------------------------------------

    def overview(self) -> dict[str, Any]:
        audit = self.run("audit")
        journal = self.run("journal", "--after", "0", "--limit", "500")
        tail = journal[-10:] if isinstance(journal, list) else []
        return {
            "audit": audit,
            "journal": [
                {
                    "seq": e["commit_seq"],
                    "operation": e["operation"],
                    "objects": len(e["object_ids"]),
                }
                for e in tail
            ],
            "capabilities": self.run("capabilities"),
        }


def _text(data: dict[str, Any], name: str, limit: int) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise Refused(f"INVALID_{name.upper()}")
    return value.strip()


def _label(data: dict[str, Any], name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or LABEL.fullmatch(value) is None:
        raise Refused(f"INVALID_{name.upper()}")
    return value


def _day(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        raise Refused("INVALID_DAY")
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise Refused("INVALID_DAY") from None
    return value
