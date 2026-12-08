"""Deterministic synthetic statements for the P10 compression study.

Two pools share no person, place, item or sentence frame, so codebooks, scales and centering
fitted on ``fit`` never see an entity that is searched. Queries are cues written for one
``index`` statement each.
The text is templated: it clusters more tightly than real writing, and results on it say nothing
about other corpora.
"""

import random
from typing import NamedTuple

from norn.contracts.errors import require
from norn.contracts.identity import canonical, digest

VERSION = "compression-corpus-v1"
POOLS = ("fit", "index")

_NAMES = {
    "fit": (
        "Adi",
        "Bima",
        "Citra",
        "Dian",
        "Eko",
        "Fajar",
        "Gita",
        "Hana",
        "Indra",
        "Joko",
        "Alice",
        "Brian",
        "Chloe",
        "Derek",
        "Elena",
        "Frank",
        "Grace",
        "Hugo",
        "Iris",
        "Jonas",
    ),
    "index": (
        "Kartika",
        "Lestari",
        "Made",
        "Nanda",
        "Oka",
        "Putri",
        "Rizky",
        "Sari",
        "Tono",
        "Wulan",
        "Karen",
        "Liam",
        "Mona",
        "Nils",
        "Olga",
        "Pedro",
        "Quinn",
        "Rosa",
        "Stefan",
        "Tara",
    ),
}
_PLACES = {
    "fit": (
        "the north lot",
        "the library",
        "Gedung Anggrek",
        "the east gate",
        "lantai tiga",
        "the print room",
        "Ruang Kenanga",
        "the loading bay",
        "the cafeteria",
        "pos satpam",
    ),
    "index": (
        "the south lot",
        "the archive",
        "Gedung Melati",
        "the west gate",
        "lantai lima",
        "the server room",
        "Ruang Cempaka",
        "the mail desk",
        "the rooftop",
        "lobi utama",
    ),
}
_ITEMS = {
    "fit": (
        "the blue folder",
        "a spare badge",
        "kunci gudang",
        "the projector",
        "a red umbrella",
        "laporan bulanan",
        "the router",
        "a parcel",
        "the visitor book",
        "helm proyek",
    ),
    "index": (
        "the green binder",
        "a spare token",
        "kunci arsip",
        "the scanner",
        "a black jacket",
        "laporan audit",
        "the switch",
        "an envelope",
        "the key log",
        "rompi kerja",
    ),
}
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Senin", "Rabu", "Jumat")
_HOURS = ("07:15", "08:30", "09:45", "11:00", "13:20", "14:50", "16:05", "17:40")

# (statement, cue) per pool. Both take the same five slots; no sentence frame is shared.
_TEMPLATES = {
    "fit": (
        (
            "{name} left {item} at {place} on {day} at {hour}.",
            "Where did {name} leave {item} on {day}?",
        ),
        (
            "{name} menaruh {item} di {place} hari {day} pukul {hour}.",
            "Di mana {name} menaruh {item} hari {day}?",
        ),
        (
            "{name} parked near {place} on {day} and carried {item} inside at {hour}.",
            "What did {name} carry in after parking near {place} on {day}?",
        ),
        (
            "Pada {day} pukul {hour}, {name} meeting di {place} sambil membawa {item}.",
            "Kapan {name} meeting di {place} membawa {item}?",
        ),
    ),
    "index": (
        (
            "{name} reported that {item} went missing from {place} around {hour} on {day}.",
            "Who reported {item} missing from {place} on {day}, was it {name}?",
        ),
        (
            "{item} for {name} was delivered to {place} on {day}, {hour}.",
            "Was {item} delivered to {place} for {name} on {day}?",
        ),
        (
            "Kata {name}, {item} dipindahkan ke {place} setelah jam {hour} hari {day}.",
            "{name} bilang {item} dipindahkan ke mana pada hari {day}?",
        ),
        (
            "{name} akan collect {item} from {place} besok {day} jam {hour}.",
            "Kapan {name} collect {item} dari {place}?",
        ),
    ),
}


class Statement(NamedTuple):
    key: str
    text: str
    cue: str
    template: int


def statements(pool: str, count: int, seed: int = 20261209) -> tuple[Statement, ...]:
    """``count`` distinct statements of one pool, the same list for the same arguments."""
    require(pool in POOLS and type(count) is int and 1 <= count <= 50_000, "CORPUS_CONFIG")
    rng = random.Random(f"{VERSION}:{pool}:{seed}")
    seen: set[str] = set()
    out: list[Statement] = []
    while len(out) < count:
        template, cue = _TEMPLATES[pool][len(out) % len(_TEMPLATES[pool])]
        slots = {
            "name": rng.choice(_NAMES[pool]),
            "item": rng.choice(_ITEMS[pool]),
            "place": rng.choice(_PLACES[pool]),
            "day": rng.choice(_DAYS),
            "hour": rng.choice(_HOURS),
        }
        text = template.format(**slots)
        if text not in seen:
            seen.add(text)
            frame = len(out) % len(_TEMPLATES[pool])
            out.append(Statement(f"{pool}-{len(out):05d}", text, cue.format(**slots), frame))
    return tuple(out)


def corpus_digest(rows: tuple[Statement, ...]) -> str:
    return digest(canonical([list(row) for row in rows]).encode())


def shared_vocabulary() -> tuple[str, ...]:
    """Slot values and sentence frames present in both pools; empty by construction, checked."""
    parts = [
        {*_NAMES[pool], *_PLACES[pool], *_ITEMS[pool], *(s for s, _cue in _TEMPLATES[pool])}
        for pool in POOLS
    ]
    return tuple(sorted(parts[0] & parts[1]))
