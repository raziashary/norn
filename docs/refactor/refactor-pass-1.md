---
pass: 1
title: "Quadratic lookups, blob reads and one unsafe validation"
date: 2026-12-09
status: complete
branch: refactor/pass-1
base_commit: 638c711
head_commit: beb8b18
scope: "src/norn and tooling; frozen study fixtures, arms and runners unchanged"
---

# Refactor pass 1: Quadratic lookups, blob reads and one unsafe validation

## 1. Summary

The pass covered `src/norn` and tooling. It fixed lookups that walked the whole namespace once per record, cut
repeated file system work on every source blob, and fixed one check on untrusted generator output that
`python -O` removed. At 2,000 records, write went from 52.1 s to 46.7 s, projection from 85.0 s to 63.2 s and
recall from 57.5 s to 41.3 s. Projection and recall are still not linear: one entity visibility query needs a
schema index, which is listed and not applied.

## 2. Prior passes reviewed

| Pass | Document | Title | Result |
|---|---|---|---|
| - | none | This is the first pass. | - |

Guard check at start: no earlier pass, so no guards to run.

Decisions in force that constrained this pass: none from earlier passes. The owner limited it: frozen study
fixtures, arms and runners stay byte for byte, and anything that changes stored data, public commands or
recorded results is listed and not applied.

## 3. Scope and plan

Scope: src/norn and tooling; frozen study fixtures, arms and runners unchanged.

The owner approved applying this ranked plan without further questions (9 Dec 2026):

| Priority | Item | Why now | Risk | Safety net |
|---|---|---|---|---|
| 1 | P1-F1 lookups that walk the namespace | Cost grows with the square of the record count | Rows excluded from recall could change | Denied-endpoint control, query plan test |
| 2 | P1-F2 blob read twice per citation | Runs on every read and recall | Low | `tests/test_sources.py` |
| 3 | P1-F3 two file system queries per path component | Runs on every blob access | A link could slip past the check | Junction rejection test |
| 4 | P1-F4 validation by `assert` | Untrusted input, stripped under `-O` | Low | Subprocess test with `-O` |
| 5 | P1-F5 one query per supporting span | Candidate speed-up | Access decision could change | Measure first |

Out of scope for this pass: schema migrations, public command changes, benchmark code, recorded evidence.

## 4. Baseline

Checks run on `base_commit`:

| Check | Command | Result |
|---|---|---|
| Tests | `python -m pytest -q -p no:cacheprovider` | 721 passed |
| Lint | `ruff check .`, `ruff format --check src benchmark tests` | clean |
| Types | `python -m mypy` | clean, 157 files |
| Scan | `scan.py --json` | 237 findings, 13 bug candidates, 1451 duplicate lines |

Timings on disposable synthetic stores, idle machine (seconds):

| Records | Write | Project | Recall | Compute |
|---|---|---|---|---|
| 250 | 5.36 | 8.75 | 6.09 | 0.086 |
| 1000 | 23.47 | 36.65 | 23.74 | 0.380 |
| 2000 | 52.08 | 85.04 | 57.45 | 0.972 |

Pre-existing failures: `ruff format --check .` flags the vision blueprint markdown. This pass did not touch it.

## 5. Findings

| ID | Sev | Category | Location | Finding | Action | Status |
|---|---|---|---|---|---|---|
| P1-F1 | high | performance | `src/norn/integration/engine.py`, `src/norn/canonical/registry.py`, `src/norn/retrieval/exact.py` | Per-event, per-atom and per-relation lookups walked every row of the namespace | Index seeks, fixed join order | fixed |
| P1-F2 | low | performance | `src/norn/canonical/sources.py` | `resolve` read and hashed each blob twice | One read | refactored |
| P1-F3 | low | performance | `src/norn/canonical/sources.py` | `safe_path` made two file system queries per path component | One `lstat`, same rule | refactored |
| P1-F4 | medium | correctness | `src/norn/consolidation/proposals.py` | The generator reply shape was checked with `assert` | Ordinary conditions | fixed |
| P1-F5 | low | performance | `src/norn/governance/eligibility.py` | One query per supporting span | wontfix: the write path gives each mention its own entity (300 writes, 300 entities, one atom each), so a check touches one or two spans and batching gains nothing measurable. Caching grants and labels is also out: the module is uncached by design | wontfix |
| P1-F6 | medium | performance | `src/norn/governance/eligibility.py`, `src/norn/canonical/migrations` | Entity visibility matches `atoms.object_ref`, which has no index, so each check walks the namespace's atoms (0.53 ms at 200 records, 0.73 ms at 800; projection makes three checks per record) | Needs an index on `atoms(ns, object_ref)`, a schema migration | deferred |
| P1-F7 | medium | performance | `src/norn/retrieval/exact.py` | Each recall rebuilds the whole eligible corpus | A design change that decides which records ranking sees | deferred |
| P1-F8 | info | error-handling | `src/norn/canonical/sources.py`, `src/norn/embedding/baseline.py` | Scanner: `except` with `pass` | invalid: publish tolerates an existing blob and then verifies its bytes; the worker exits when its parent closes the pipe | invalid |
| P1-F9 | info | security | `src/norn/graph/seeds.py`, `src/norn/retrieval/seed_channels.py`, tests | Scanner: SQL built by concatenation | invalid: only constant fragments and `?` placeholders are joined; test columns are literals | invalid |
| P1-F10 | info | duplication | `src/norn/graph/heat.py`, `src/norn/graph/ppr.py`, `benchmark/runs` | Scanner: drifted copies | invalid: read each pair; the differences are the treatments or run types themselves. Benchmark runners are frozen | invalid |
| P1-F11 | info | security | `docs/development/evidence/p06_t11_wheel_proof.py` | Scanner: `exec` | invalid: a recorded proof script that runs its own scenario source, not runtime code | invalid |
| P1-F12 | low | structure | `src/norn`, `benchmark` | 90 long functions and 7 long files | Not this pass's theme; frozen runners cannot change | deferred |

## 6. Changes

| # | Commit | Kind | Findings | Description |
|---|---|---|---|---|
| 1 | `4be87c2` | test | P1-F1 | A denied relation endpoint excludes the other event before the scan limit |
| 2 | `83bb036` | fix | P1-F1 | Index seeks for event, atom and relation lookups |
| 3 | `d5504f7` | refactor | P1-F2 | Read a source blob once when resolving a span |
| 4 | `ea582af` | refactor | P1-F3 | One `lstat` per path component |
| 5 | `b1c1ba3` | fix | P1-F4 | Reply checks survive `python -O` |
| 6 | `9020a5e` | fix | P1-F1 | The write receipt seeks relations from the event's atoms (missed in change 2) |
| 7 | `beb8b18` | test | P1-F1 | Corrects the test added in change 6 |

Correction: the message of `9020a5e` says its new test passed. It did not. The test searched for the old SQL
text and failed on that line; my command piped pytest into `tail`, which hid the exit code, so the commit went
ahead. The query change was right. `beb8b18` corrects the test, with the failing and passing runs checked by
exit code. History is left as it is.

## 7. Bugs fixed

### P1-F1 lookups that grow with the namespace

- Symptom: write, projection and recall slow down more than in proportion to the number of records.
- Root cause: SQLite used the primary key index to satisfy `ORDER BY`, could not use an index for an `OR` over
  two columns, or joined from `relationships` first. Each ran once per record.
- Reproducing test: `tests/test_query_plans.py` captures the SQL of write, read, projection and recall and fails
  on any plan that scans a growing table or seeks only the namespace.
- Fix: `83bb036`, `9020a5e`. Row sets and ordering are unchanged.

### P1-F4 reply checks removed in optimized mode

- Symptom: under `python -O`, a number as the statement crashed the command; an empty or oversized statement,
  or a string where the citation list belongs, passed the shape check.
- Root cause: `assert` used to validate untrusted input.
- Reproducing test: `tests/test_generator_reply_check.py`, five replies with and without `-O`.
- Fix: `b1c1ba3`.

## 8. Decisions and invariants

| ID | Decision | Rationale | Guard | Supersedes |
|---|---|---|---|---|
| P1-D1 | Lookups on atoms, atom support and relationships seek an index; no plan walks a growing table per record | P1-F1 | P1-G1 | |
| P1-D2 | Untrusted input is never validated with `assert` | P1-F4 | P1-G2, P1-G1 | |
| P1-D3 | `safe_path` answers link and junction from one `lstat` and checks every parent | P1-F3 | P1-G3 | |

```guards
- id: P1-G1
  kind: command
  run: '.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_query_plans.py tests/test_generator_reply_check.py tests/test_sources.py'
  reason: query plans, reply checks under -O and link rejection (P1-D1, P1-D2, P1-D3)
- id: P1-G2
  kind: forbid_regex
  pattern: 'except[^\n]*AssertionError'
  paths: ["src/norn/**/*.py"]
  reason: catching AssertionError means input is validated by assert (P1-F4)
- id: P1-G3
  kind: require_regex
  pattern: 'for p in \(path, \*path\.parents\)'
  paths: ["src/norn/canonical/sources.py"]
  reason: every parent of a source path is still checked (P1-D3)
```

## 9. Verification

Checks run on `head_commit`:

| Check | Command | Result |
|---|---|---|
| Tests | `python -m pytest -q -p no:cacheprovider` | 736 passed in 23m11s (721 at base plus 15 new) |
| Lint | `ruff check .`, `ruff format --check src benchmark tests` | clean |
| Types | `python -m mypy` | clean, 157 files |
| Guards | `guard.py` | 3 checked, 0 failed |

Scan before and after:

| Measure | Before | After | Change |
|---|---|---|---|
| Findings | 237 | 235 | -2 |
| Bug candidates | 13 | 13 | +0 |
| Duplicate lines | 1451 | 1451 | +0 |
| Long functions | 90 | 90 | +0 |
| Non-blank lines | 38595 | 38736 | +141 |
| High findings | 36 | 36 | +0 |
| Medium findings | 162 | 160 | -2 |

Timings after changes 1 to 5, same machine and script as the baseline (seconds). Changes 6 and 7 touch only
the write receipt's relation lookup, which these stores do not exercise (they hold no relations).

| Records | Write | Project | Recall | Compute |
|---|---|---|---|---|
| 250 | 4.08 | 6.75 | 5.07 | 0.071 |
| 1000 | 19.68 | 28.85 | 19.52 | 0.316 |
| 2000 | 46.74 | 63.24 | 41.29 | 0.681 |

One run per size on one Windows machine: read the differences as indicative, not as a benchmark.

## 10. Deferred and backlog

| ID | Sev | Location | Finding | Status | Reason deferred |
|---|---|---|---|---|---|
| P1-F6 | medium | `src/norn/canonical/migrations` | No index on `atoms(ns, object_ref)` | deferred | Schema migration; changes stored data |
| P1-F7 | medium | `src/norn/retrieval/exact.py` | Recall rebuilds the eligible corpus per query | deferred | Design change to what ranking sees; repeated reads within one query were removed later (ADR-0041, E-P12-002) |
| P1-F12 | low | `src/norn` | Long functions and files | deferred | Outside this pass's theme |

## 11. Notes for the next pass

- Start with P1-F6: after the index migration, remove the `ENTITY_VISIBILITY` exemption in
  `tests/test_query_plans.py` and check that it still passes.
- SQLite picks the primary key index for `ORDER BY` after a filter on another column. Write `ORDER BY +column`
  and read the plan; `CROSS JOIN` fixes the join order.
- `scope_grants` is searched by namespace only. It grows with grant changes, not events, so this pass left it.
- Most remaining time per record is file opens, link checks and many small queries, not any single hot spot.
- Do not pipe a test command into `tail` in front of `&&`; the pipe hides the exit code.
