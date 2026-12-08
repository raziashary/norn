"""What each comparator in the research protocol is, as built (P09-T13).

A row is a claim about this repository: a measured arm names its code and its evidence entry,
and an arm that was not run says why and what cannot be concluded. A class or a name is not a
measurement.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Arm:
    arm: str
    name: str
    state: str  # MEASURED, UNSUPPORTED or NOT_ELIGIBLE
    modules: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    retained: str = "no"
    note: str = ""
    cannot_claim: str = ""


STATES = ("MEASURED", "UNSUPPORTED", "NOT_ELIGIBLE")
REQUIRED = tuple(f"R{index}" for index in range(11))

ARMS = (
    Arm(
        "R0",
        "exact and BM25",
        "MEASURED",
        ("src/norn/retrieval/exact.py", "src/norn/retrieval/lexical.py"),
        ("E-P03-003", "E-P06-007", "E-P09-001"),
        note="served by the product; diagnostic floor in P09",
    ),
    Arm(
        "R1",
        "dense",
        "MEASURED",
        ("src/norn/retrieval/dense.py",),
        ("E-P03-003", "E-P06-007"),
        note="served by the product",
    ),
    Arm(
        "R2",
        "hybrid reciprocal rank fusion",
        "MEASURED",
        ("src/norn/retrieval/fusion.py",),
        ("E-P03-003", "E-P06-007", "E-P09-001"),
        retained="yes (serves G0, ADR-0031)",
    ),
    Arm(
        "R3",
        "hybrid with fixed reranker",
        "MEASURED",
        ("src/norn/retrieval/rerank.py",),
        ("E-P03-003", "E-P06-007"),
        note="served by the product",
    ),
    Arm(
        "R4",
        "multi-vector late interaction",
        "UNSUPPORTED",
        note="official implementation and checkpoint need network and a dependency decision",
        cannot_claim="anything relative to late-interaction retrieval",
    ),
    Arm(
        "R5",
        "official HippoRAG2 pipeline",
        "UNSUPPORTED",
        note="upstream package, models and extraction calls are not available offline",
        cannot_claim="anything relative to HippoRAG2",
    ),
    Arm(
        "R6",
        "graph retrieval, matched and native",
        "UNSUPPORTED",
        note="no external graph system was approved or fetched",
        cannot_claim="anything relative to another graph system",
    ),
    Arm(
        "R7",
        "naive view fusion",
        "MEASURED",
        ("benchmark/adapters/r7.py",),
        ("E-P04-005",),
        note="benchmark side",
    ),
    Arm(
        "R8",
        "shared binding without graph",
        "MEASURED",
        ("benchmark/adapters/r8.py",),
        ("E-P04-005", "E-P05-004"),
        note="learned heads not adopted (ADR-0028)",
    ),
    Arm(
        "R9",
        "fixed hybrid seeds with graph",
        "MEASURED",
        ("benchmark/adapters/graph_arms.py",),
        ("E-P06-019",),
        note="benchmark side; graph not retained (ADR-0031)",
    ),
    Arm(
        "R10",
        "shared binding, controlled graph and evidence gate",
        "NOT_ELIGIBLE",
        note="needs a retained graph and a shared binding; neither exists (ADR-0031)",
        cannot_claim="the blueprint's composite-system contrast R10 against R3",
    ),
)
