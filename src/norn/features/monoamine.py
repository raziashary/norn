"""S1: a hypothetical text-derived monoamine proxy (P07-T05, blueprint section 13.1).

The three numbers are NLP proxies from a small, versioned English and Indonesian word list, not
chemical measurements, and nothing here infers a person's emotional or mental state: ``ne`` is
word-list urgency, ``da`` is word-list outcome polarity and ``ht`` is word-list relational
context. The gain ``1 + 0.5 NE + 0.3 |DA| + 0.2 (1 - HT)`` keeps the historical starting weights
as one preregistered configuration, not as evidence-backed constants. A text with no word-list
match is reported as ``NO_SIGNAL`` with gain 1.0: zero is not an observed measurement. The
result is a bounded priority number only; it never grants access, authority, validity or
retention (``Priority.changes_eligibility`` is always false).
"""

import hashlib
import json
import math
import re
from dataclasses import dataclass

from norn.contracts.errors import require

REVISION = "monoamine-proxy-lexicon-v1"
STATUS = "HYPOTHETICAL_TEXT_PROXY"
MAX_TEXT = 16_000
WEIGHTS = (0.5, 0.3, 0.2)  # NE, |DA|, 1 - HT; bounded sum 1.0 so the gain stays within [1, 2]
SATURATION = 2  # matches at which a proxy reaches its bound

# Urgency or arousal words. Phrases are space-joined tokens.
NE = (
    "urgent", "urgently", "emergency", "immediately", "asap", "critical", "outage", "crash",
    "crashed", "panic", "deadline", "alarm", "now",
    "darurat", "segera", "mendesak", "kritis", "panik", "kebakaran", "sekarang juga", "genting",
)  # fmt: skip
# Outcome polarity words, positive then negative.
DA_POSITIVE = (
    "won", "success", "succeeded", "promoted", "approved", "solved", "delighted",
    "berhasil", "menang", "diterima", "lulus", "senang", "selamat",
)  # fmt: skip
DA_NEGATIVE = (
    "failed", "lost", "rejected", "denied", "broken", "disaster", "fired",
    "gagal", "kalah", "ditolak", "rusak", "bencana", "dipecat",
)  # fmt: skip
# Social or relational context words.
HT = (
    "friend", "family", "together", "team", "thanks", "colleague", "we",
    "teman", "keluarga", "bersama", "tim", "terima kasih", "kita", "rekan",
)  # fmt: skip

# Frozen before the salience fixture exists; a test recomputes it.
LEXICON_SHA256 = "665a94ab52c8433a38acab2a6dc37365e9fd23d0df40cafd5271d1fd29e66406"


def _digest() -> str:
    payload = {
        "revision": REVISION,
        "ne": sorted(NE),
        "da_positive": sorted(DA_POSITIVE),
        "da_negative": sorted(DA_NEGATIVE),
        "ht": sorted(HT),
        "weights": WEIGHTS,
        "saturation": SATURATION,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


_TOKEN = re.compile(r"[a-zà-ÿ']+")


def _counts(text: str) -> tuple[int, int, int, int]:
    """Lexicon matches (ne, positive, negative, ht); phrases are matched as token sequences."""
    tokens = _TOKEN.findall(text.lower())
    padded = " " + " ".join(tokens) + " "

    def hits(words: tuple[str, ...]) -> int:
        return sum(len(re.findall(rf"(?<= ){re.escape(word)}(?= )", padded)) for word in words)

    return hits(NE), hits(DA_POSITIVE), hits(DA_NEGATIVE), hits(HT)


@dataclass(frozen=True)
class Proxy:
    """The three proxies; ``ne`` and ``ht`` lie in [0, 1], ``da`` in [-1, 1]."""

    ne: float
    da: float
    ht: float
    state: str  # OBSERVED or NO_SIGNAL
    status: str = STATUS

    def __post_init__(self) -> None:
        values = (self.ne, self.da, self.ht)
        require(all(type(v) is float and math.isfinite(v) for v in values), "PROXY_NOT_FINITE")
        require(0.0 <= self.ne <= 1.0 and 0.0 <= self.ht <= 1.0, "PROXY_OUT_OF_RANGE")
        require(-1.0 <= self.da <= 1.0, "PROXY_OUT_OF_RANGE")
        require(self.state in {"OBSERVED", "NO_SIGNAL"}, "PROXY_STATE")


@dataclass(frozen=True)
class Priority:
    """A bounded number for ranking or retention. It is a hypothesis, never an authorization."""

    gain: float
    proxy: Proxy
    revision: str = REVISION
    changes_eligibility: bool = False

    def __post_init__(self) -> None:
        require(type(self.gain) is float and math.isfinite(self.gain), "GAIN_NOT_FINITE")
        require(1.0 <= self.gain <= 2.0, "GAIN_OUT_OF_RANGE")
        require(self.changes_eligibility is False, "SALIENCE_CANNOT_CHANGE_ELIGIBILITY")


def proxy(text: str) -> Proxy:
    require(type(text) is str and 0 < len(text) <= MAX_TEXT, "MONOAMINE_TEXT")
    ne, positive, negative, ht = _counts(text)
    if ne + positive + negative + ht == 0:
        return Proxy(0.0, 0.0, 0.0, "NO_SIGNAL")
    da = (positive - negative) / SATURATION
    return Proxy(
        min(1.0, ne / SATURATION),
        float(max(-1.0, min(1.0, da))),
        min(1.0, ht / SATURATION),
        "OBSERVED",
    )


def gain(value: Proxy) -> float:
    """1 + 0.5 NE + 0.3 |DA| + 0.2 (1 - HT); 1.0 when nothing was observed."""
    if value.state == "NO_SIGNAL":
        return 1.0
    a, b, c = WEIGHTS
    return float(1.0 + a * value.ne + b * abs(value.da) + c * (1.0 - value.ht))


def priority(text: str) -> Priority:
    value = proxy(text)
    return Priority(gain(value), value)
