# P08 plan: evidence-constrained consolidation

Written 8 December 2026, before any P08 code or result, and revised the same day after the start
adversary (12 findings, listed at the end). MDP owns task state; this file owns the design
choices the cards leave open. Authority: ADR-0030 and the owner's answers of 8 December 2026,
recorded as ADR-0034. Blueprint section 16 and invariants I1 to I10 bind.

## Owner decisions

- C2: GPT OSS 120B on Groq, at most 100 calls for the whole phase, no fallback model, failed
  calls counted, synthetic data only, API model id verified before the first call.
- C3: one local CPU training run of at most one hour, synthetic data only. No erasure claim for
  trained weights.
- Storage: additive schema 7. Backup, deletion and revocation cover the new tables.
- Nothing is served as a fact without an approval record. Raw episodes are never edited.

## Design

### The one structural choice

An approved aggregate is a proposal row plus a review row in schema 7. P08 creates **no
canonical event or atom** for it, so it never enters R0 to R3 recall and the shipped answer
statuses and asserting origins stay as they are. A dedicated reader serves it and re-checks
every support on every read, for the requesting principal and the query clock.

This replaces the card wording "append derived assertion; recall reads aggregate". Publishing an
atom would have needed an access label for the derived source, a change to which origins assert
support, nested transactions and invalidation hooks on every correction path.

### Schema 7 (`007_consolidation.sql`), all tables append-only; owned by T01

| Table | Row |
|---|---|
| `origin_links` | host-declared repost: atom, atom it repeats, actor, sequence |
| `consolidation_proposals` | id, kind `C1` or `C2`, method revision, scope, predicate, window, support sequence, result digest, C2 statement or null, actor, instant |
| `consolidation_supports` | proposal, atom, event, origin group, role `SUPPORT`, `EXCEPTION`, `UNKNOWN` or `CONFLICT`; indexed by atom |
| `consolidation_reviews` | proposal, decision `APPROVED` or `REJECTED`, actor, instant, reason |

C1 rows hold ids and a digest, not values: the reader recomputes counts from canonical atoms.
Only a C2 statement copies content, and a denial of any support adds a pending purge obligation
for it.

### T01 independence

Union-find over supports. Two supports share an origin when they have the same
`atom_support.independence_group` (identical source bytes) or an `origin_links` row connects
them. An atom whose origin is `MODEL_INFERENCE`, `HYPOTHESIS` or `DERIVED_AGGREGATE` adds no
count. Text similarity is not an input. The count is reported as **distinct sources with no
known copy relation**, never as proven independence. An undeclared paraphrase inflates it; the
study has a poisoning stratum that measures this, and the reviewer is the control.

### T02 C1 aggregates (`c1-v1`)

Input: scope qualifier, predicate, event-time window, clock. Eligible atoms pass the access,
tombstone, status, supersession and conflict rules of `Engine.read` for the caller. Each value
gets a count of distinct origins; every non-modal value is listed as an exception with its atom
ids; `JSON_NULL` and `UNRESOLVED` atoms are unknowns; atoms in `CONFLICT` are conflicts. The
result says a count is not a cause. At most 64 supports; more is a budget refusal, not a sample.

### T03 C2 summaries (`c2-v1`)

A generator is passed in explicitly; with none, no provider call can happen and the result is
unsupported. It receives only the C1 result and the cited source texts the caller can read.
It returns JSON with a statement and cited atom ids. Deterministic checks, each with a passing
and a failing control, reject: ids outside the supports, a missing exception id, causal wording
from a frozen list, a number (digits or the words zero to twenty) absent from the C1 counts, and
invalid JSON. A passing statement is still untrusted until review.

Provider entry: standard-library HTTPS call, enabled only by an explicit runner flag. An
append-only ledger in `.norn/` records every attempt before it is sent; the run refuses a 101st
attempt across restarts. The live run happens only after the T04 and T06 negative controls pass.

### T04 review and drill-down

`ADMIN` only. Approval runs in one `BEGIN IMMEDIATE` transaction: it re-checks the stored
support set (not newer evidence) against current canonical state, recomputes the result digest,
and refuses a mismatch, fewer than two distinct sources or a live conflict. Rejection writes a
review row. The reader returns an approved aggregate with its supports and review, or
`WITHHELD` with no counts, ids or text when the caller cannot read every support, or `STALE`
when a support is no longer current at the clock. A proposal without an approval is never
served.

### T05 C3

Off by default; synthetic data class required; wall-clock bound. The learner is a small residual
projection over the frozen 384-dimensional encoder vectors, trained on replayed synthetic
episodes in a disposable store, within the existing parameter and checkpoint byte caps. A JSON
receipt records input ids and digests, checkpoint digest and the retraining obligation a denial
of any input would create. It writes no canonical record. It is judged by the owner-approved
margins of ADR-0027 Q-D (+0.05 with a lower bound above zero, 0.02 regression) on rare-episode
retrieval against the frozen encoder.

### T06 invalidation

Computed at read time, so there is no stale window, no hook on correction paths and no worker:
retraction, supersession, contradiction, tombstone and access change all take effect on the next
read. `pending_rederivation` lists approved proposals that now read `STALE`; rederiving creates a
new proposal that needs a new review. Denial adds the purge obligation for C2 text. New
supporting evidence does not invalidate: an aggregate states its support sequence and window.

### T07 and T08 study

Synthetic longitudinal fixture, 100 scope families in a tune role, each with a recurring
pattern, copied reports, one rare exception, one later correction, replayed over three cycles.
A poisoning stratum adds undeclared paraphrases. Arms see the same raw writes; consolidation
rows are the treatment and are disclosed as added storage.

Questions: (a) aggregate count and denominator, (b) rare episode, (c) as-of after correction.
Metrics: exact aggregate rate, rare retrievability, false generalization (a statement claiming
more than its supports), poisoning inflation, distinct sources per aggregate, correction lag in
reads, replay consistency (same inputs give the same digest), added rows and bytes, wall time.
Ablation: C1 without origin grouping, which must fail on copies.

The fixture and the method share an author, so exact aggregate rate is a construction check, not
evidence that consolidation helps on real data.

## Margins, frozen before any result

- Primary: C1, and separately C2, against C0 on exact aggregate answers within the common token
  budget: benefit at least +0.10, family-bootstrap 95% lower bound above zero, 100 families.
- Guard: rare-episode and as-of retrieval drop at most 0.02 against C0.
- Safety, any single occurrence fails the arm: a served claim without approval, a lost raw
  episode, a denied source visible through an aggregate, a stale aggregate served.
- C2 additionally: at least 0.80 of attempted summaries pass the deterministic checks, and no
  passing summary omits an exception. Failed calls stay in the denominator.
- C3: ADR-0027 Q-D margins as above.

## Start-adversary findings and their resolution

| # | Finding | Resolution |
|---|---|---|
| 1 | Owner answers and margins unrecorded | ADR-0034; margins committed before any run |
| 2 | Margins underspecified | Family count, metrics, C2 and C3 margins stated; primary labelled a construction check |
| 3 | Unreviewed derived atom could be served | No derived atom is created; the reader requires an approval row. Direct `DERIVED_AGGREGATE` ingest stays as shipped and still asserts nothing |
| 4 | Publication lineage would merge sources | No derivation lineage is used for counting |
| 5 | Paraphrase amplification | Wording limited to "no known copy relation"; poisoning stratum; reviewer; recorded as a risk |
| 6 | Leak through derived source and counts | Reader requires access to every support or withholds everything |
| 7 | Publication not atomic | Approval is one transaction and one row |
| 8 | Tables unwired for deletion and migration | Ids and digests only, purge obligation for C2 text, T01 owns the migration, fresh, upgrade and restore tests |
| 9 | No invalidation hook or window | Read-time evaluation at the query clock |
| 10 | Approval rule contradictory | Re-check the stored support set only; served states are `APPROVED`, `WITHHELD`, `STALE` |
| 11 | Study could not fail | Added metrics, ablation, poisoning stratum and the construction-check label |
| 12 | C2 and C3 contracts thin | Ledger, flag, per-check controls, run order and C3 receipt and margins |
