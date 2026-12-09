# Plan: carry out the owner's decisions of 9 December 2026

Written before implementation. Authority: ADR-0041, which records the owner's question-tool
answers. Local only: no network, no provider call, no new dependency, no training, no evaluation or
sealed data. Branch `feat/owner-decisions` from `main` at `b4696e0`. The owner approved pushing to
`main` once the full suite and the end review pass.

## Units, in commit order

### U1. Who may claim what (`registry`, `independence`, `review`)

- A write that carries `DIRECT_OBSERVATION` (atom origin, external epistemic state, a correction's
  relation, a graph edge) needs ADMIN. Otherwise `ORIGIN_NOT_PERMITTED`.
- `declare_repost` needs ADMIN.
- Approval of a count refuses `UNKNOWN_SUPPORT` when any support is unknown (value or date).
- Approval refuses `INSUFFICIENT_DISTINCT_REPORTS` unless the counted supports span at least 2
  distinct (producer, value, event time) tuples. Counts themselves do not change, so P08 numbers
  stand. Limit: a writer using other times or accounts passes, and one dissenting report counts as
  distinct.
- Controls: non-admin writer refused and admin accepted; flood from one account at one time refused
  at approval while the same count with two times is approved.

### U2. What the caller sees (`cli`, `continuity`, `access`)

- `norn recall` and `recall-binding` exit 4 when the result is `QUERY_DEADLINE` or
  `QUERY_CANCELLED`; the result document is still printed. Argument errors and unexpected
  exceptions print the JSON error envelope (`INTERNAL_ERROR`, no message text).
- Continuity packet schema 2: a handle holds `event_id`, a keyed seal (HMAC-SHA256 with a random
  32-byte `packet.key` in the store root) and the two status fields. `atom_id`, source digest,
  offsets and span digest leave the packet, because each of them lets its holder confirm a guessed
  sentence after a denial. Schema 1 packets are refused. Backup and restore carry the key.
- A refused authorization appends one line (time, principal, operation, object id) to
  `refusals.jsonl` in the store root, bounded in size, best effort: a log failure never turns a
  refusal into success. `norn audit` reports the count.

### U3. Reading while writing (`database`, `projection/local`, `retrieval/service`)

- SQLite WAL, `synchronous=FULL` kept.
- Recall uses the newest ready snapshot at or before the query snapshot. Records newer than it are
  still ranked by the exact and lexical channels (terms computed from canonical text); they have no
  dense vector. The result says `projection_state: STALE` and counts them. A dense-only arm with
  unindexed records is incomplete, not supported. With no snapshot at all the answer stays
  `PROJECTION_NOT_READY`.
- Eligibility still comes from canonical records at query time, so denials, labels, grants,
  retractions and corrections apply at once. Index entries of ineligible records are never read.
- A build may publish after later writes, and is still refused after a later denial or access
  change.
- Binding recall, the graph channel and compressed codes keep requiring an exact snapshot.
- Dense artifacts are written as binary float32 with a small JSON header; the reader accepts the
  old JSON form.

### U4. Recall speed (`retrieval/exact`, `engine.read`)

- Profile first. Change only what the profile shows, keeping one authorization rule.
- Proof: identical records, status and refusals before and after on a fixture with corrections,
  contradictions, labels, tombstones and additional support; latency measured at 200 and 1000
  records on the same machine.

### U5. Schema 8: explicit upgrade and purge

- Opening an older store refuses `UPGRADE_REQUIRED`. `norn upgrade` checks ADMIN against the old
  store before it changes a byte, then migrates with the existing pre-upgrade copy. Restore of an
  older backup upgrades its own staging copy.
- Migration 008 adds `purge_receipts` (append-only).
- `norn purge --request-id R --backup DIR` (ADMIN, one namespace): requires a new verified backup,
  then erases for the objects that request tombstoned: source blobs no live object cites,
  projection and binding artifacts, atom values and qualifiers, alias labels, event occurrence
  labels, generated consolidation statements. It runs with `secure_delete`, truncates the WAL and
  vacuums. Receipts are written after the bytes are checked gone; a rerun is safe.
- The report stays honest: identifiers and digests remain (a holder of the store can confirm a
  guess), and the backup just made, earlier backups and pre-upgrade copies still hold the content;
  the receipt lists the ones it knows. `physical_purge_complete` stays false while any of those
  exist.
- Readback, backup and restore skip what a receipt says was erased, and only that.
- Controls: a canary is found in the store's raw bytes before the purge and in none of them after;
  an undenied record sharing a blob keeps it; backup and restore of a purged store work.

## Records only

P09-T05, T06, T10, T11, T12, P11-T02 to T07, T11, T13 and P12-T02, T07 become DEFERRED with owner,
reason and destination. P11-T09 closes for the local store. P13 stays unauthorized. Denying a
correction keeps hiding both reports; the restore ledger stays unsigned. The risk register, gates,
traceability, progress, readiness, memory, map and README follow.

## Not claimed

No protection against a writer who varies times or accounts, no admission control or fairness, no
erasure from backups, no external benchmark comparison, no security certification.

## Validation

Targeted tests per unit; then `ruff check`, `ruff format --check src benchmark tests`, `mypy`,
both document checks, the full suite, a `norn` command-line smoke through write, project, write,
recall, deny, purge, and the P11 load run repeated for the reads-under-writer figure.
