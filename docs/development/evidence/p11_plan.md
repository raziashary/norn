# P11 plan: operations that need no new backend, schema or deletion

Written before implementation. Mandate: ADR-0030 and ADR-0034 answer 4; design: ADR-0039. Entry:
P10-T07 (ADR-0038). No network, no new dependency, no external service, no schema change, no
deletion of stored data. A start adversary (Claude Haiku 5.5, high effort) raised 14 findings on a
draft; they are folded in below.

## Which cards can run

| Card | Disposition | Reason |
|---|---|---|
| T01 backend and workload direction | runs | decision and a probe of the one backend in use |
| T02 external vector store | blocked | no backend approved or installed |
| T03 external graph store | blocked | same; the graph is also disabled (ADR-0031) |
| T04 cache | blocked | no cache backend approved |
| T05 worker lease and dead letter | blocked | delivery state needs new tables: a schema change for the owner |
| T06 external snapshot watermarks | blocked | nothing external to publish |
| T07 shadow rebuild and switch | blocked | serving an older generation during a rebuild changes what a read guarantees: an owner decision |
| T08 populated upgrade rehearsal | runs | local |
| T09 physical purge through derived artifacts | blocked | erasing canonical records is destructive and `purge_obligations` allows only `PENDING` |
| T10 restore and replay | runs | local |
| T11 replicas and shards | blocked | none approved; the card marks the tracks optional |
| T12 concurrency and latency | runs | local |
| T13 drain and cleanup | blocked | needs the delivery state of T05 |
| T14 report | runs | reports what ran and what did not |

A blocked card's disposition satisfies the later card's ordering edge and no claim, as in
ADR-0036; the P11 parent stays open. For the done cards the MDP dependency lines change: T08 from
T07 to T01, T10 from T09 to T08, T12 from T11 to T10, T14 from T13 to T12 (ADR-0039).

Gates after this phase: G-OPS, G-SNAPSHOT, G-DELETION and G-BUDGET stay PARTIAL. T10 adds
evidence to G-DELETION's restore control without being one of its owning tasks.

## What gets built

**T01.** `projection/contracts.py`: the backends this build knows, each with its enable state
(SQLite canonical store: in use; faiss: installed in the optional extra, offline diagnostics only,
not a serving backend; external vector, graph and cache stores: not supported). `norn capabilities`
gains a `backends` key (additive). The test probes what the system relies on, in the journal mode
the code actually runs (SQLite's rollback journal, not WAL as two document lines say; switching is
an owner decision): one writer at a time, a reader sees only committed work, a second writer gives
up after five seconds with a Norn error. That last one needs a fix in `database.py`: `BEGIN
IMMEDIATE` sits outside the error mapping and leaks a raw SQLite error.

**T08.** `canonical/migrate.py`: `rehearse(database, workspace)` opens the original read-only,
copies it with SQLite's backup, upgrades the copy through the existing constructor and compares
every row of every table that existed before. It adds one thing to the constructor's automatic
upgrade: you learn what the upgrade does to your rows without touching the store. Controls: the
original's bytes are unchanged; a seeded changed row is reported; populated stores at each earlier
version built with the existing test fixtures; unknown version refused.

**T10.** Today a restored backup serves again whatever was denied or revoked after the backup was
taken. `projection/restore.py`: `ledger(engine)` exports the security history of a namespace
(grants and revocations, scope labels, denials; identifiers and reason labels only) with the
namespace's security epoch and commit sequence and a digest. `restore(backup, destination, ledger)`:

- refuses an existing destination, a ledger of another namespace, with an epoch below the backup's
  or a digest that does not match;
- copies into `<destination>.restoring-<random>`, opens it (SQLite integrity) and re-hashes every
  source blob. The backup holds no digest of the database file, so substitution of that file by
  another valid one is not detected;
- applies only restrictions: denials first, then scope labels that narrow or move, then the
  principals' latest decisions where they are revocations (the operator's own ADMIN last). Grants
  and relabels to everyone made after the backup are not applied and are listed;
- skips a denial whose target the backup never held, and lists it;
- rebuilds the projection if the operator may still do so, writes `restore_receipt.json` (ledger
  head and digest, counts, lists, commits lost since the backup, duration), then renames into
  place. Any failure removes the staging copy and publishes nothing.

Applied entries are new rows by the restoring operator; the original actor and time live only in
the ledger file. The digest is unkeyed: a truncated or rewritten ledger with a fresh digest is
**not** detected, and a test states that outcome. Controls: post-restore reads through the public
engine show committed evidence present, the denied record absent and the revoked principal
refused; a process killed during restore leaves no destination. Commands `norn security-ledger`
and `norn restore` (additive).

**T12.** `benchmark/runs/load.py`, imports only `norn`. Frozen parameters: a store of 200 events
with lexical projection; 3 reader processes, each issuing 400 R0 recalls; cells (a) readers only,
(b) one writer appending every 0.2 s, (c) one writer appending and republishing every 1 s; 180 s
cap per cell. Every outcome is counted by code. p50, p95 and p99 are given only for a cell with at
least 1,000 answered reads, refusals outside the denominator. Receipt: Python and SQLite
versions, journal mode, CPU count. Controls: percentiles checked by hand; an empty cell yields
none; no child process left alive. The question: what happens to reads while writes arrive, given
that recall refuses a store newer than its published projection.

**T14.** `evidence/operational_reliability.md` and the readiness matrix.

## Not claimed

No durability under power loss, no multi-machine behaviour, no service level, nothing about
another database, no recovery-point or recovery-time objective (one drill's numbers are
observations).
