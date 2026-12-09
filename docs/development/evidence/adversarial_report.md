# P12 adversarial report: what was attacked, what held, what did not

Local single machine, synthetic data, disposable stores, no network or provider call. The plan is
`evidence/p12_plan.md`; the boundary list in code is `benchmark/failure_injection/threats.py`, and
`tests/test_threat_inventory.py` checks that every `norn` command appears in it and every named
test exists. Passing tests show the listed attacks failed here. They are not a security guarantee.

**Update, 9 December 2026 (ADR-0041, E-P12-002).** The table and the notes below describe the system as it was attacked. Since then: only ADMIN writes `DIRECT_OBSERVATION` or declares a repost; opening an older store is refused and writes nothing (R61); refused attempts are logged (R63); a deadline or cancellation exits 4 and unexpected errors print one JSON envelope (R62); handed-out packets carry sealed digests (R56); `norn purge` removes denied content from the live store (R64). Still true: reworded copies count as separate sources, denial alone leaves bytes on disk, a handed-out context keeps its text, the restore ledger is unsigned.

## Boundary to test

| Boundary | Held under test | Not defended (failed negative control) | Not tested |
|---|---|---|---|
| source text | orders in sources and notes are quoted and grant nothing | none found | no host model is run on the returned context |
| declared origin and repetition | identical copies count once; a model inference is not support; a writer cannot approve; a correction cannot move to another name; a writer cannot declare its own text a direct observation | reworded copies count as separate sources (R52) | semantic duplicates |
| tenant and principal | another tenant's identifiers answer like unknown ones; a read-only principal is refused 12 changing or administrative commands; a grant lost between ranking and release releases nothing; relations per atom stay capped; opening an older store is refused before anything is written; a refused attempt is counted for the operator; purge needs admin and a recorded denial | none found | timing channels; namespace-wide counters (R41); graph paths (graph disabled) |
| request payloads | hostile write and recall files and arguments are refused; the write cases leave the journal unchanged; SQL text is stored as text | none found | fuzzing; hostile continuity and consolidate payloads |
| model assets and checkpoints | no code loader in `src/norn`; oversized, wrong-variant and swapped checkpoints publish nothing | none found | tampered encoder or generator weights |
| erasure | read, recall, context, continuity, approved aggregate, binding recall, a publication that failed and was rebuilt, and a restored backup release nothing after a denial; a store holding another tenant is not restored | bytes stay on disk; a context already handed out keeps its text; a shortened restore ledger is not detected; a correction made after a backup is lost with what it hid (R60) | physical purge; anything learned from a record |
| storage faults | a write killed before and after commit, a killed publication, no space, changed blob, artifact, header and newer schema; a backup whose cleanup fails says so | a write killed after the blob link leaves an orphan blob (R24) | real full disk, power loss, network storage, delivery (none exists), an interrupted migration |
| query budgets | limits refused; cut scan, cancellation and a passed deadline reported; failed model call counted once and its worker closed | none found | queues, admission and fairness (none exists); retry storms; reads under a writer (R59) |
| operator output | audit view, traces and error envelopes carry no canary | none found | operating system logs, crash dumps |

## Defects found and fixed here

Each had a test that failed first.

| Defect | Consequence | Fix |
|---|---|---|
| A backup that failed part way left its folder | every retry refused with `BACKUP_EXISTS`, and the folder looked like a backup | the folder made by that call is removed |
| A checkpoint swapped between load and publication was written to the store before the digest check | an unchecked file entered the artifact store | compare first, publish after; the read is bounded |

The end review added two, fixed together with their tests: restore accepted a store holding a second tenant, whose
later denials one ledger cannot apply, and a backup whose cleanup also failed said nothing.

## Behaviour a caller may not expect

- A query cancelled before it starts raises `QUERY_CANCELLED`. One cancelled or timed out midway returns a normal
  document with status `VERIFICATION_UNAVAILABLE`, and the command exits 0 (R62).
- `provider_calls` and `retry_count` in recall traces and error envelopes are literals, not measurements. In `src/norn`
  only the asset fetcher imports a network library, and write, project, recall, context, read and audit opened no
  connection when sockets were watched. The model worker processes were not watched. A failed local model call does
  show in the trace as a counted call with its reserved tokens.
- Restore checks ADMIN against the backup's grants, so a principal revoked after the backup can still run it. Whoever
  runs it already holds the files.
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
| R45 relation limit before the label filter | cannot occur with the current writer: appends are capped per atom over its life, below what a read fetches (tested with a lowered cap) |
| R56 caller-held packets | reproduced for a handed-out context; open |
| R60 unkeyed restore ledger and lost writes | reproduced; open |

## What this does not support

No production security claim, no claim against an attacker with filesystem access, and no erasure claim. G-DELETION
stays partial because physical purge does not exist (P11-T09).
