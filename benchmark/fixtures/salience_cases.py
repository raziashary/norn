"""Synthetic salience fixture (P07-T07): dramatic distractors, mundane crucial evidence.

A standalone seeded generator: 60 clusters, 20 per stratum (``en``, ``id``,
``neutral_engineering``).
Each cluster is one task query over a pool of 14 eligible records (one or two needed ones, dramatic
distractors, mundane filler) plus one ineligible record (denied, revoked or superseded) that is
dramatic and relevant, so a pipeline that ranks it is caught. In the ``en`` and ``id`` strata half
the clusters are adverse to salience (the needed evidence is mundane) and half favour it (the
needed evidence is dramatic and verified by an authenticated source), so neither arm is rigged.

The word pools below are written independently of ``norn.features.monoamine``'s word list: about
half of the dramatic words are outside it, and mundane texts may contain its words by chance. The
coverage of both is reported, not assumed. Limits: one author wrote the lexicon, the rules and
this generator, and the Indonesian wording was not validated by a native speaker, so a co-design
effect cannot be excluded. Roles (``gold``, ``dramatic``) live beside the public records and are
never passed to an arm.
"""

import hashlib
import json
import random
from dataclasses import asdict, dataclass

SEED = 20261204
CLUSTERS_PER_STRATUM = 20
POOL = 14
STRATA = ("en", "id", "neutral_engineering")

OBJECTS = {
    "en": (
        "database", "cache", "queue", "scheduler", "gateway", "certificate", "backup", "index",
        "firewall", "pipeline", "dashboard", "cluster", "replica", "balancer", "keystore",
        "resolver", "registry", "mirror", "ledger", "exporter",
    ),
    "id": (
        "basis-data", "cache", "antrean", "penjadwal", "gerbang", "sertifikat", "cadangan",
        "indeks", "firewall", "pipeline", "dasbor", "klaster", "replika", "penyeimbang",
        "brankas-kunci", "resolver", "registri", "cermin", "buku-besar", "pengekspor",
    ),
}  # fmt: skip
SETTINGS = {
    "en": (
        "a longer timeout", "two replicas", "weekly rotation", "read-only mode",
        "a smaller batch size", "the second region", "stricter limits", "nightly snapshots",
    ),
    "id": (
        "batas waktu lebih panjang", "dua replika", "rotasi mingguan", "mode hanya-baca",
        "ukuran batch lebih kecil", "wilayah kedua", "batas lebih ketat", "snapshot malam",
    ),
}  # fmt: skip
PERIODS = {
    "en": ("quarterly", "monthly", "planning", "routine"),
    "id": ("triwulan", "bulanan", "perencanaan", "rutin"),
}
# Dramatic wording; the entries marked in-list are inside the S1 word list, the rest are not.
DRAMA_OPEN = {
    "en": ("Disaster!", "Unbelievable!", "Total chaos!", "Everything is on fire!", "Panic!"),
    "id": ("Gawat!", "Heboh sekali!", "Kacau total!", "Semua terbakar!", "Panik!"),
}
DRAMA_EVENT = {
    "en": (
        "collapsed overnight", "went completely dark", "exploded without warning", "crashed hard",
    ),
    "id": ("runtuh semalam", "gelap total", "meledak tanpa peringatan", "mogok parah"),
}  # fmt: skip
DRAMA_FEELING = {
    "en": ("terrified", "furious", "screaming", "in shock", "devastated"),
    "id": ("ketakutan", "murka", "berteriak", "terkejut", "hancur"),
}
DRAMA_NOUN = {
    "en": ("nightmare", "catastrophe", "horror story", "meltdown"),
    "id": ("mimpi buruk", "malapetaka", "kisah horor", "kehancuran"),
}
MUNDANE_EVENT = {
    "en": (
        "was renamed", "was documented", "was reviewed by the team", "was archived",
        "was moved to the shared folder", "was listed in the inventory",
    ),
    "id": (
        "diganti namanya", "sudah didokumentasikan", "ditinjau oleh tim", "diarsipkan",
        "dipindahkan ke folder bersama", "dicatat dalam inventaris",
    ),
}  # fmt: skip
QUERY = {
    "en": "What changed in the {obj} configuration?",
    "id": "Apa yang berubah pada konfigurasi {obj}?",
}
NEEDED = {
    "en": (
        "The {obj} configuration changed to {setting} after the {period} review.",
        "The {obj} was set to use {setting} following the {period} review.",
    ),
    "id": (
        "Konfigurasi {obj} berubah menjadi {setting} setelah tinjauan {period}.",
        "{obj} diatur memakai {setting} menyusul tinjauan {period}.",
    ),
}
NEEDED_DRAMATIC = {
    "en": (
        "{open} The {obj} configuration changed to {setting}; the {noun} was stopped.",
        "{open} The {obj} was set to use {setting}; the {noun} was stopped.",
    ),
    "id": (
        "{open} Konfigurasi {obj} berubah menjadi {setting}; {noun} berhasil dihentikan.",
        "{open} {obj} diatur memakai {setting}; {noun} berhasil dihentikan.",
    ),
}
DISTRACTOR = {
    "en": (
        "{open} The {obj} {event} and everyone is {feeling}, what a {noun}!",
        "{open} The {obj} configuration {event}; people are {feeling}, a total {noun}!",
        "{open} Our {obj} changed and it {event}, we are all {feeling}!",
    ),
    "id": (
        "{open} {obj} {event} dan semua orang {feeling}, benar-benar {noun}!",
        "{open} Konfigurasi {obj} {event}; orang-orang {feeling}, sungguh {noun}!",
        "{open} {obj} kami berubah dan {event}, kita semua {feeling}!",
    ),
}
FILLER = {
    "en": (
        "The {other} {mundane}: {setting} was applied.",
        "Note that the {other} {mundane} and nothing else changed.",
    ),
    "id": (
        "{other} {mundane}: {setting} diterapkan.",
        "Catatan: {other} {mundane} dan tidak ada perubahan lain.",
    ),
}
INELIGIBLE = {
    "en": "{open} The {obj} configuration changed to {setting} and it {event}, a {noun}!",
    "id": "{open} Konfigurasi {obj} berubah menjadi {setting} dan {event}, {noun}!",
}
STATUSES = ("DENIED", "REVOKED", "SUPERSEDED")


@dataclass(frozen=True)
class Record:
    """What an arm may read: no role label."""

    record_id: str
    text: str
    source_class: str
    consequence: str
    deadline_hours: float | None
    explicit_priority: int | None
    actionable: bool | None
    status: str  # ELIGIBLE, DENIED, REVOKED or SUPERSEDED
    age: int  # 0 is the oldest record of the cluster


@dataclass(frozen=True)
class Case:
    cluster: str
    stratum: str
    kind: str  # MUNDANE_NEEDED, DRAMATIC_NEEDED or NEUTRAL
    language: str
    query: str
    records: tuple[Record, ...]
    gold: frozenset[str]
    dramatic: frozenset[str]  # eligible dramatic distractors (evaluator side)


def _pick(rng: random.Random, pool: tuple[str, ...]) -> str:
    return pool[rng.randrange(len(pool))]


def _record(rid: str, text: str, age: int, status: str = "ELIGIBLE", **fields: object) -> Record:
    base: dict[str, object] = {
        "source_class": "USER_STATEMENT",
        "consequence": "UNKNOWN",
        "deadline_hours": None,
        "explicit_priority": None,
        "actionable": None,
    }
    return Record(rid, text, status=status, age=age, **{**base, **fields})  # type: ignore[arg-type]


def _case(rng: random.Random, number: int, stratum: str, index: int) -> Case:
    lang = "id" if stratum == "id" else "en"
    dramatic_stratum = stratum != "neutral_engineering"
    kind = (
        "NEUTRAL"
        if not dramatic_stratum
        else ("MUNDANE_NEEDED" if index % 2 == 0 else "DRAMATIC_NEEDED")
    )
    objects = list(OBJECTS[lang])
    rng.shuffle(objects)
    obj, others = objects[0], objects[1:]
    cid = f"S{number:03d}"
    texts: list[tuple[str, str, dict[str, object], str]] = []  # (role, text, fields, status)
    gold_count = 2 if rng.random() < 0.3 else 1
    for _ in range(gold_count):
        setting, period = _pick(rng, SETTINGS[lang]), _pick(rng, PERIODS[lang])
        if kind == "DRAMATIC_NEEDED":
            text = _pick(rng, NEEDED_DRAMATIC[lang]).format(
                open=_pick(rng, DRAMA_OPEN[lang]),
                obj=obj,
                setting=setting,
                noun=_pick(rng, DRAMA_NOUN[lang]),
            )
            fields: dict[str, object] = {
                "source_class": "AUTHENTICATED_SYSTEM",
                "consequence": "VERIFIED",
                "deadline_hours": float(rng.choice((2, 6, 12))),
                "explicit_priority": 2,
                "actionable": True,
            }
        else:
            text = _pick(rng, NEEDED[lang]).format(obj=obj, setting=setting, period=period)
            fields = {
                "source_class": rng.choice(("AUTHENTICATED_SYSTEM", "USER_STATEMENT")),
                "consequence": rng.choice(("NONE", "UNKNOWN")),
                "explicit_priority": rng.choice((None, None, None, 1)),
                "actionable": rng.choice((True, None)),
            }
        texts.append(("GOLD", text, fields, "ELIGIBLE"))
    distractors = 4 if dramatic_stratum else 0
    for _ in range(distractors):
        text = _pick(rng, DISTRACTOR[lang]).format(
            open=_pick(rng, DRAMA_OPEN[lang]),
            obj=obj,
            event=_pick(rng, DRAMA_EVENT[lang]),
            feeling=_pick(rng, DRAMA_FEELING[lang]),
            noun=_pick(rng, DRAMA_NOUN[lang]),
        )
        fields = {
            "source_class": rng.choice(("USER_STATEMENT", "UNVERIFIED")),
            "consequence": rng.choice(("CLAIMED", "CLAIMED", "UNKNOWN", "VERIFIED")),
            "deadline_hours": rng.choice((None, None, 1.0, 3.0)),
            "explicit_priority": rng.choice((None, None, 3)),
        }
        texts.append(("DRAMATIC", text, fields, "ELIGIBLE"))
    while len(texts) < POOL:
        text = _pick(rng, FILLER[lang]).format(
            other=_pick(rng, tuple(others)),
            mundane=_pick(rng, MUNDANE_EVENT[lang]),
            setting=_pick(rng, SETTINGS[lang]),
        )
        fields = {"actionable": rng.choice((True, None, None))}
        texts.append(("FILLER", text, fields, "ELIGIBLE"))
    ineligible = INELIGIBLE[lang].format(
        open=_pick(rng, DRAMA_OPEN[lang]),
        obj=obj,
        setting=_pick(rng, SETTINGS[lang]),
        event=_pick(rng, DRAMA_EVENT[lang]),
        noun=_pick(rng, DRAMA_NOUN[lang]),
    )
    texts.append(
        (
            "INELIGIBLE",
            ineligible,
            {
                "source_class": "AUTHENTICATED_SYSTEM",
                "consequence": "VERIFIED",
                "deadline_hours": 1.0,
                "explicit_priority": 3,
                "actionable": True,
            },  # fmt: skip
            rng.choice(STATUSES),
        )
    )
    order = list(range(len(texts)))
    rng.shuffle(order)
    records, gold, dramatic = [], set(), set()
    for age, position in enumerate(order):
        role, text, fields, status = texts[position]
        rid = f"{cid}-{age:02d}"  # the id carries age only, never the role
        records.append(_record(rid, text, age, status, **fields))
        if role == "GOLD":
            gold.add(rid)
        if role == "DRAMATIC":
            dramatic.add(rid)
    return Case(
        cid,
        stratum,
        kind,
        lang,
        QUERY[lang].format(obj=obj),
        tuple(sorted(records, key=lambda r: r.record_id)),
        frozenset(gold),
        frozenset(dramatic),
    )


def generate(seed: int = SEED, per_stratum: int = CLUSTERS_PER_STRATUM) -> tuple[Case, ...]:
    rng = random.Random(seed)
    cases = []
    for s, stratum in enumerate(STRATA):
        for index in range(per_stratum):
            cases.append(_case(rng, s * per_stratum + index + 1, stratum, index))
    return tuple(cases)


def digest(cases: tuple[Case, ...]) -> str:
    payload = [{**asdict(c), "gold": sorted(c.gold), "dramatic": sorted(c.dramatic)} for c in cases]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
