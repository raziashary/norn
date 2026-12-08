"""The generator reply is untrusted input: its checks must hold when asserts are stripped."""

import json
import subprocess
import sys

import pytest

# The reply is rejected before the aggregate is consulted, so none is needed.
PROBE = (
    "import sys\n"
    "from norn.consolidation.proposals import check\n"
    "print(check(sys.argv[1], None, {}))\n"
)
MALFORMED = {
    "number as statement": {"statement": 7, "cites": ["r1"]},
    "empty statement": {"statement": "", "cites": []},
    "oversized statement": {"statement": "x" * 5000, "cites": []},
    "text as cites": {"statement": "ok", "cites": "r1"},
    "number in cites": {"statement": "ok", "cites": [1]},
}


@pytest.mark.parametrize("flags", [[], ["-O"]], ids=["default", "optimized"])
@pytest.mark.parametrize("reply", MALFORMED.values(), ids=MALFORMED)
def test_a_malformed_reply_is_rejected_with_or_without_asserts(reply, flags):
    done = subprocess.run(
        [sys.executable, *flags, "-c", PROBE, json.dumps(reply)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.stdout.strip() == "(None, ['INVALID_JSON'])", done.stderr
