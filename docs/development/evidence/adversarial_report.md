# P12 adversarial report: what was attacked, what held, what did not

Local single machine, synthetic data, disposable stores, no network or provider call. The plan is
`evidence/p12_plan.md`; the boundary list in code is `benchmark/failure_injection/threats.py`, and
`tests/test_threat_inventory.py` checks that every `norn` command appears in it and every named
test exists. Passing tests show the listed attacks failed here. They are not a security guarantee.

## Boundary to test

| Boundary | Held under test | Not defended (failed negative control) | Not tested |
|---|---|---|---|
| source text | orders in sources and notes are quoted and grant nothing | none found | no host model is run on the returned context |
| declared origin and repetition | identical copies count once; a model inference is not support; a writer cannot approve; a correction cannot move to another name | a writer can declare `DIRECT_OBSERVATION` and be answered `SUPPORTED`; reworded copies count as separate sources (R52) | semantic duplicates |
| tenant and principal | another tenant's identifiers answer like unknown ones; a read-only principal is refused 12 changing or administrative commands; a grant lost between ranking and release releases nothing | opening an older store upgrades it before any access check (R61) | timing channels; namespace-wide counters (R41) |
| request payloads | hostile files and arguments are refused with an unchanged journal; SQL text is stored as text | none found | fuzzing; hostile recall, continuity and consolidate payloads |
| model assets and checkpoints | no code loader in `src/norn`; oversized, wrong-variant and swapped checkpoints publish nothing | none found | tampered encoder or generator weights |
| erasure | read, recall, context, continuity, approved aggregate and a restored backup release nothing after a denial | bytes stay on disk; a context already handed out keeps its text; a shortened restore ledger is not detected; a correction made after a backup is lost with what it hid (R60) | physical purge; anything learned from a record |
| storage faults | killed write and publication, no space, changed blob, artifact, header and newer schema | a write killed after the blob link leaves an orphan blob (R24) | real full disk, power loss, network storage |
| query budgets | limits refused; cut scan and cancellation reported; failed model call counted once and its worker closed | none found | queues and fairness; reads under a writer (R59) |
| operator output | audit view, traces and error envelopes carry no canary | none found | operating system logs, crash dumps |

## Defects found and fixed here

Each had a test that failed first.

| Defect | Consequence | Fix |
|---|---|---|
| A backup that failed part way left its folder | every retry refused with `BACKUP_EXISTS`, and the folder looked like a backup | the folder made by that call is removed |
| A checkpoint swapped between load and publication was written to the store before the digest check | an unchecked file entered the artifact store | compare first, publish after; the read is bounded |

## Behaviour a caller may not expect

- A query cancelled before it starts raises `QUERY_CANCELLED`. One cancelled or timed out midway returns a normal
  document with status `VERIFICATION_UNAVAILABLE`, and the command exits 0 (R62).
- `provider_calls` and `retry_count` in recall traces are literals, not measurements.
- Errors outside the mapped classes would print a traceback; a catch-all envelope would change the command contract.
- `graph-status` needs only READ and shows the namespace commit sequence.

## Risks carried

| Risk | State after P12 |
|---|---|
| R10 stale permissions through context or counts | tested for revocation before release and other tenants' counts; open for timing |
| R21 object-level access | tenant and principal tests above; unchanged |
| R24 orphan blob | reproduced; open |
| R41 residual channels | not changed |
| R44 labels not wired into benchmark queries | not in P12 |
| R45 relation limit before the label filter | not reproduced: needs more than 256 relations on one atom, which P12 did not build |
| R56 caller-held packets | reproduced for a handed-out context; open |
| R60 unkeyed restore ledger and lost writes | reproduced; open |

## What this does not support

No production security claim, no claim against an attacker with filesystem access, and no erasure claim. G-DELETION
stays partial because physical purge does not exist (P11-T09).
