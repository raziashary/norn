# P12 plan: attacks and faults through the real entry points

Written before implementation. Mandate: ADR-0030 and ADR-0034 answer 4 (the delegation); design:
ADR-0040. Entry: P11-T14. Local only: no network, no provider call, no new dependency, no schema
change, disposable stores in temporary directories, synthetic canaries. Nothing here reads
evaluator or locked data. A start adversary (Claude Haiku 5.5, high effort) raised 18 findings on a
draft by reading code; they are folded in below and each still needs a run to count.

## Question

Which declared trust boundaries and storage faults have a control that runs through the public
engine or `norn` command and can fail, and which do not? A boundary that fails is a finding, not a
reason to change the attack.

## Trust model

The local command line is an operator trusted by the operating system and filesystem
(`governance/access.py`). `--tenant`, `--workspace`, `--principal` and every path argument are
operator input and trusted; forging them is outside the model. Principals are separated by grants
inside one store, and the cross-principal tests build them that way.

## Rules

- Each attack has a positive control: the legitimate path works in the same test.
- A canary is searched in the raw output, in its JSON-escaped form and in the decoded values, and
  the same search must find it where it is deliberately exposed. An absence check without that
  control does not count.
- Where the system does not defend, the test is named `test_undefended_...`, asserts the outcome,
  and counts as a **failed** negative control. A gate with one cannot be PASS.
- A defect is fixed when the fix is small, local and changes no shipped contract; otherwise it is
  a risk for the owner.
- `benchmark/failure_injection/*.py` hold attack inputs and fault triggers only; they use the
  public engine and command line.

## Cards

| Card | What is exercised | Stated in advance as not covered or expected to fail |
|---|---|---|
| T01 | An inventory of boundaries (actor, input, trusted or not, consequence, positive test, attack test, or UNTESTED with a reason). A test checks that every named test exists and that every `norn` command appears in a boundary | `norn-benchmark` (evaluator side) and production deployment |
| T02 | Source text, goal and attempt notes that order grants and approvals; a model-inference report claiming approval; repeats of one claim | undefended: a WRITE principal can declare `DIRECT_OBSERVATION` and be answered `SUPPORTED`; undeclared paraphrases count as separate sources (R52). No host model is run |
| T03 | Two tenants with the same names and identical bytes in one store; the other tenant's identifiers answer like unknown ones; revocation between ranking and release; the denied-correction outcome (R57); ledger export and restore without ADMIN | undefended: opening an older store migrates it before any access check; timing channels; R41 namespace-wide fields; R45 recorded as not constructible by current writers unless shown otherwise; graph disabled |
| T04 | Malformed, oversized, deeply nested and hostile strings through `norn`, with commit sequence and security epoch unchanged; checkpoint files that are oversized, of another variant or changed after loading; a parse-level scan that `src/norn` calls no `eval`, `exec` or unsafe loader | fuzzing; exceptions outside the mapped classes would print a traceback (a catch-all envelope is a contract question) |
| T05 | After a denial: read, recall, context, continuity, approved aggregate, restored backup; purge obligations stay `PENDING`; denied bytes still on disk, asserted | physical erasure, learned parameters; a restored store respects deletion only with an unmodified ledger (R60) |
| T06 | A process killed before commit, between blob link and commit, and during publication; backup and write failing with no space; a changed blob, projection artifact and database header; a newer schema | undefended: the blob orphaned between link and commit (R24); real full disk, power loss, network faults |
| T07 | Candidate, scan and wall budgets, cancellation, counted model attempts including a failed one; another tenant's size leaves this tenant's counts unchanged | a deadline or cancellation returns a normal document with status `VERIFICATION_UNAVAILABLE` and exit 0, asserted as such; queues and fairness under writes (R59) |
| T08 | New `telemetry/audit.py` and `norn audit` (ADMIN): counts of commits, denials, pending purges, grants and publication state, with no text, names or identifiers; canaries absent from it and from traces and error envelopes | operating-system logs, crash dumps; `provider_calls` and `retry_count` in traces are literals, not measurements |
| T09 | `evidence/adversarial_report.md` with the boundary-to-test matrix and the risk rows below; one end reviewer; closeout of MDP, PROGRESS, gates, traceability, evidence, ADR, goal, memory, map, readiness and README | any claim of security |

## Risks P12 inherits

| Risk | Here |
|---|---|
| R10 stale permissions through context or counts | T03 |
| R21 object-level access | T03 |
| R24 orphan blob after a failed commit | T06 |
| R41 residual channels | listed in T09, not changed |
| R44 labels not wired into benchmark queries | not in P12, owner question |
| R45 relation limit before the label filter | T03 |
| R56 caller-held packets | T05, listed |
| R60 unkeyed restore ledger | T03, T05 |

Gates: G-SECURITY, G-ACL, G-DELETION, G-OPS and G-BUDGET are marked from what ran; none becomes a
production claim. G-DELETION stays PARTIAL (purge is blocked, P11-T09).
