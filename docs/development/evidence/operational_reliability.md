# P11: what the local store does under writes, upgrades and restores

Development observations, 9 December 2026, on one Windows laptop with 4 logical CPUs, Python 3.14.7, SQLite 3.50.4.
Plan: `p11_plan.md`, committed as `7705e17` before the code. Code: `61043bf`. Raw load results: `p11_load.json`.
Evidence: E-P11-001. This is not a service level, a durability result or a statement about any other database.

## Backend

One backend serves: SQLite on a local filesystem, one writer at a time. It ran in rollback-journal mode when this was
measured; since ADR-0041 it runs WAL with synchronous FULL and backups are single files (see "After ADR-0041" below). A reader
sees only committed work, and a second writer gives up after five seconds with `CANONICAL_TRANSACTION_FAILED` (before
this phase it leaked a raw SQLite error). faiss is installed for offline studies only. No external vector, graph or
cache store exists. `norn capabilities` lists this under `backends`.

The sections down to "After ADR-0041" describe the store as it was on the first measurement; later sections update them.

## Reads while writes arrive

200 events, lexical projection, 3 reader processes with 400 R0 recalls each planned, 180 s cap per cell.

| Cell | Planned | Issued | Returned | Not published | Store busy | Writer |
|---|---|---|---|---|---|---|
| readers_only | 1200 | 150 | 150 | 0 | 0 | none |
| appending | 1200 | 198 | 0 | 15 | 183 | 872 appends |
| appending_and_republishing | 1200 | 154 | 47 | 54 | 53 | 32 appends, 32 publications |

"Returned" counts recalls that came back with a document. All of them said `NOT_ESTABLISHED` with
`MISSING_CASE_INPUT`, because the probe named no predicate or requested field: this measures retrieval, not answers.
"Not published" is `PROJECTION_NOT_READY`; "Store busy" is `STORE_QUERY_UNAVAILABLE`, which stands for any SQLite
error inside a query. Every cell ended at its 180 s cap, so the planned workload was not completed.
No latency percentile is given: no cell reached 1,000 returned reads.

Two things produce this, and neither is new code:

- **Recall is slow at this size.** It reads every eligible event before ranking (refactor backlog P1-F7). A separate
  profile of one recall on the seed store took about 3.3 s, ran 27,848 SQL statements and read 200 events.
- **Recall does not wait for a lock.** The query budget sets SQLite's busy timeout to zero, so a statement that meets a
  committing writer fails at once (`tests/test_backend_contract.py`). That a long recall meets one often is the likely
  reading of the "Store busy" counts, not something the run recorded.

On top of that, each write leaves the published projection behind, and recall refuses until the next publication. With a
writer every 0.2 s and no republication, no read was answered. Options for the owner: WAL, a bounded wait inside the
query budget, serving the previous publication during a rebuild (P11-T07), and an index or cache for eligibility. None
was made.

Not measured: process memory, backlog or queue lag (there is no queue), convergence after a write, purge windows and
recovery objectives.

## After ADR-0041 (9 December 2026)

Same probe, same machine, run again after the owner's decisions were built (`p11_load_wal.json`; code at 336d80a plus
documents). SQLite WAL, recall answers from the last publication and says how far behind it is, and one read snapshot
serves each recall.

| Cell | Planned | Issued | Returned | Failed | Writer |
|---|---|---|---|---|---|
| readers_only | 1200 | 1157 | 1157 | 0 | none |
| appending | 1200 | 477 | 477 | 0 | 873 appends |
| appending_and_republishing | 1200 | 952 | 952 | 0 | 67 appends, 67 publications |

Before: 150 of 150, 0 of 198 and 47 of 154. Every cell still ended at its 180 s cap, so no cell completed 1,200 reads.
Latency, from the one cell with at least 1,000 returned reads (readers_only, three processes on four CPUs): p50 461 ms,
p95 489 ms, p99 536 ms. Reads in the `appending` cell are slower (477 in the same time) because every appended record is
unindexed and recall reads the whole eligible corpus; publishing clears that backlog. As before, every returned recall
was `NOT_ESTABLISHED` because the probe names no predicate: this measures retrieval, not answers.

One profile of a recall on a 200-record store, before and after the read snapshot: 4.8 s to 0.70 s, and 3.4 s at 1,000
records (lexical arm, one machine, one run each, scratch script, no receipt). Recall still reads every eligible event
before ranking (R58). This is not a capacity or service-level claim.

## Upgrades

Opening an older store now refuses `UPGRADE_REQUIRED` and writes nothing; `norn upgrade` checks ADMIN first (R61).

`canonical/migrate.py` copies a store, upgrades the copy and compares every row of every table that existed before. On
synthetic one-event stores at schema 1 through 6, every row was unchanged at schema 7 and the original file's bytes did
not change. Failed and interrupted upgrades are covered by the existing `tests/test_schema.py`. No real or large store
has been rehearsed.

## Restore

Restoring a backup used to bring back whatever was denied or revoked afterwards. `norn restore` copies the backup to a
new place, checks the database's integrity, re-reads every source, applies from a `norn security-ledger` export the
lineage recorded since the backup, then denials with everything they had withdrawn, labels set to a specific scope and
revocations, through the engine, rebuilds the projection and then renames the directory into place. The pre-upgrade copy that opening an older
backup writes is removed from the new store, since it holds none of those restrictions.

The end review found two holes in the first version, both fixed with tests that failed before: a derived record stayed
readable when its lineage had been recorded after the backup, and an older backup left an unrestricted copy inside the
restored directory.

Observed in the tests and in one command-line drill:

- the denied record stayed denied and the revoked principal stayed refused, while the unrestored backup served both;
- a later grant, and a label widened back to everyone, were listed and not applied;
- a wrong, stale or damaged ledger or a damaged source blob published nothing;
- a process killed mid-restore left no destination, and left its unfinished copy (`<name>.restoring-<random>`) for you
  to remove;
- the one-event drill took 0.09 s and reported one commit lost after the backup. These are observations, not recovery
  objectives.

What it does not protect against:

- **Everything written after the backup is lost**, including corrections and retractions, so a retracted statement
  returns as current. The receipt counts the lost commits.
- **The ledger is not authenticated.** Its digest is unkeyed: a shortened ledger with a new digest is accepted and the
  denied record is served again. Keep the ledger where the backup's attacker cannot write.
- Replacing `canonical.sqlite3` in the backup with another valid database is not detected.
- Applied restrictions are recorded as the restoring operator's; the original actor and time are only in the ledger.
- A ledger is only as new as its export. Restrictions made after it are not in it.
- The restoring operator needs WRITE to carry lineage and, under the backup's grants, read access to everything it has
  to deny, including derived records the live store reached without that check; otherwise the restore stops and
  publishes nothing.
- A correction made after the backup is lost with what it hid: the older report reads as current again.
- An upgraded backup's migration history still names the pre-upgrade copy that restore removed.
- If removing a failed staging copy itself fails, the copy stays behind without a separate message.

## Not run

External vector, graph and cache adapters, delivery leases and dead letters, external snapshot watermarks, shadow
rebuild, physical purge, replicas and shards, drain and shutdown of workers (P11-T02 to T07, T09, T11, T13). Reasons are
in `p11_plan.md`. G-OPS, G-SNAPSHOT, G-DELETION and G-BUDGET stay partial.

## Restore drill

`python -m benchmark.runs.restore_drill --work <empty dir> --output <receipt>`; receipt
`evidence/p11_restore_drill.json`. One run, 200 records, lexical only, on this machine.

| Measure | Observed |
|---|---:|
| Backup | 2.0 s |
| Restore, including re-reading sources and rebuilding the projection | 6.6 s |
| Publishing after 5 more writes | 5.3 s |
| Records kept (all but the denied one) | 199 |
| Writes after the backup lost | 5 of 5 |
| Denied record readable after restore | no |
| Physical purge | never completes (P11-T09 blocked) |

The recovery point is the age of the backup; nothing replays later writes. One run gives no distribution.
