"""What the graph arms are in the product, and why they are off (P06-T11).

The frozen-margin tune-role ablation (E-P06-019, ``docs/development/evidence/graph_completion.md``)
labelled the graph ``G0_RETAINED_NO_BENEFIT``, so the retained recall path is G0: the conventional
exact, BM25 and dense recall that the product already serves as arm R2. The graph is therefore
declared and reported, never silently on: the arm names exist so that a request for one gets a
named refusal, the ``graph`` capability states the verdict as its reason, and nothing here reads an
environment variable, a credential, a model or a store (ADR-0030 delegated answer 3). There is no
opt-in switch while the verdict is not ``MARGINS_MET``; a future retained configuration changes this
module and its evidence, not a flag.

The benchmark's arm ledger (``benchmark.adapters.graph_arms``) is the experiment's declaration of
the same names; ``tests/test_graph_cli.py`` pins the two to each other.
"""

from norn.contracts.errors import NornError

VERDICT = "G0_RETAINED_NO_BENEFIT"
VERDICT_SCOPE = "DEVELOPMENT_EXPLORATORY_P06_M2_TUNE"
EVIDENCE = "E-P06-019"
STATE = "DISABLED_NOT_RETAINED"
RETAINED_ARM = "G0"
SERVED_BY = "R2"
WALKING_ARMS = ("G1", "G2", "G3", "G4", "G5", "G6")
NOT_SUPPORTED_ARM = "G7"
ARMS: dict[str, str] = {
    RETAINED_ARM: "RETAINED",
    **dict.fromkeys(WALKING_ARMS, "NOT_RETAINED"),
    NOT_SUPPORTED_ARM: "FEATURE_NOT_SUPPORTED",
}


def capability() -> dict[str, object]:
    """The ``graph`` capability exactly as the product can honour it today."""
    return {
        "state": STATE,
        "reason": VERDICT,
        "verdict_scope": VERDICT_SCOPE,
        "evidence": EVIDENCE,
        "retained_arm": RETAINED_ARM,
        "retained_arm_served_by": SERVED_BY,
        "arms": dict(ARMS),
        "enable": "NOT_AVAILABLE",
        "published_projection": "NONE",
    }


def resolve_arm(arm: object) -> object:
    """Map a requested arm name to a recall arm the product can serve, or refuse it by name.

    ``G0`` is the benchmark's name for R2 and is served as R2. A graph walking arm is refused with
    ``GRAPH_NOT_RETAINED`` and G7 with ``FEATURE_NOT_SUPPORTED``; nothing is answered by another
    arm. Any other value is returned unchanged for the recall contract to validate."""
    if arm == RETAINED_ARM:
        return SERVED_BY
    if arm in WALKING_ARMS:
        raise NornError("GRAPH_NOT_RETAINED")
    if arm == NOT_SUPPORTED_ARM:
        raise NornError("FEATURE_NOT_SUPPORTED")
    return arm
