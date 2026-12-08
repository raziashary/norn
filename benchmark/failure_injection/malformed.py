"""P12-T04: hostile command-line payloads. Each must be refused without changing the store."""

import json
from typing import Any

TEXT = "Alex parked in ZoneA."


def write_payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "delivery": "d1",
        "occurrence": "o1",
        "content": TEXT,
        "event_time": {"kind": "EXACT", "start": "2026-01-06T09:00:00Z"},
        "observed_at": "2026-01-06T09:00:00Z",
        "atoms": [
            {
                "subject": "Alex",
                "predicate": "parked_in",
                "value": {"tag": "TEXT", "value": "ZoneA"},
                "start": 0,
                "end": len(TEXT),
                "epistemic": "USER_REPORTED",
                "qualifiers": {"scope": "parking"},
            }
        ],
    }
    payload.update(changes)
    return payload


def _atom(**changes: Any) -> dict[str, Any]:
    atom = dict(write_payload()["atoms"][0])
    atom.update(changes)
    return write_payload(atoms=[atom])


def hostile_writes() -> dict[str, str]:
    """Name to raw file contents."""
    cases: dict[str, Any] = {
        "unknown_field": write_payload(admin=True),
        "wrong_schema": write_payload(schema_version=2),
        "content_not_text": write_payload(content=7),
        "unanchored_value": _atom(value={"tag": "TEXT", "value": "ZoneQ"}),
        "atoms_not_a_list": write_payload(atoms={}),
        "span_beyond_source": _atom(end=10_000),
        "negative_span": _atom(start=-1),
        "span_not_a_number": _atom(start="0"),
        "unknown_origin": _atom(epistemic="TRUSTED_BY_ADMIN"),
        "value_without_tag": _atom(value="ZoneA"),
        "nul_in_label": _atom(predicate="parked\x00in"),
        "oversized_label": _atom(predicate="p" * 5000),
        "unanchored_subject": _atom(subject="Mallory"),
        "qualifiers_not_an_object": _atom(qualifiers=["scope"]),
        "too_many_qualifiers": _atom(qualifiers={f"q{n}": "x" for n in range(17)}),
        "nested_qualifier": _atom(qualifiers={"scope": {"$ne": None}}),
        "unknown_relation": write_payload(
            correction={
                "prior_atom": "atom_" + "0" * 64,
                "classification": "'; DROP TABLE relationships;--",
                "scope": "parking",
                "valid_from": "2026-01-06T09:00:00Z",
                "valid_to": None,
                "reason": "source-correction",
            }
        ),
        "naive_time": write_payload(observed_at="2026-01-06T09:00:00"),
        "oversized_content": write_payload(content="A" * 2_000_000),
    }
    raw = {name: json.dumps(case) for name, case in cases.items()}
    raw["not_json"] = "{"
    raw["not_an_object"] = "[1]"
    raw["deeply_nested"] = "[" * 200_000 + "]" * 200_000
    raw["oversized_file"] = " " * 3_000_000
    raw["not_a_number"] = json.dumps(write_payload()).replace('"start": 0', '"start": NaN')
    return raw


def hostile_recalls() -> dict[str, str]:
    """Name to raw ``recall`` request file."""
    clock = {
        "evaluation_time": "2030-01-01T00:00:00Z",
        "timezone": "UTC",
        "basis": "VALID_TIME",
        "valid_at": "2026-01-06T09:00:00Z",
        "knowledge_at": "2030-01-01T00:00:00Z",
    }
    good: dict[str, Any] = {"text": "parked", "clock": clock}
    cases = {
        "unknown_field": {**good, "tenant": "other"},
        "huge_text": {**good, "text": "a" * 100_000},
        "huge_limit": {**good, "candidate_limit": 10**9},
        "huge_scan": {**good, "max_scan_records": 10**9},
        "fields_not_a_list": {**good, "requested_fields": "parked_in"},
        "unknown_arm": {**good, "arm": "R9"},
        "no_clock": {"text": "parked"},
    }
    return {name: json.dumps(case) for name, case in cases.items()}
