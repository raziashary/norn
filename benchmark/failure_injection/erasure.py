"""P12-T05 and T08: look for a canary the ways a reader could meet it."""

import json
from typing import Any


def occurrences(canary: str, output: object) -> bool:
    """True when ``canary`` is in the output as text, JSON-escaped, or inside a decoded value."""
    raw = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    forms = {canary, json.dumps(canary, ensure_ascii=True)[1:-1]}
    if any(form in raw for form in forms):
        return True
    try:
        decoded = json.loads(raw)
    except ValueError:
        return False
    return any(canary in text for text in _strings(decoded))


def _strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for key, value in node.items() for s in [str(key), *_strings(value)]]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return []
