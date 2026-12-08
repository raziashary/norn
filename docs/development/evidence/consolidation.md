# P08 consolidation study: C0 to C3

Label: `DEVELOPMENT_EXPLORATORY_P08_CONSOLIDATION` and `DEVELOPMENT_EXPLORATORY_P08_C3`. Synthetic
data only. Design and margins: [p08_plan.md](p08_plan.md). Decision: ADR-0035.

## TL;DR

- **C1 (typed counts with sources)** answers the count question exactly on 0.80 of 100 families
  against 0.19 for C0 (counting what recall returns). The two arms did not have equal budgets:
  C0 saw at most 10 items and C1 read up to 64 reports. On the 24 families that fit in 10 items
  the arms score the same, 19 each. So the frozen primary comparison, which requires a common
  budget, was **not evaluated**. C1 is wrong on all 20 families with undeclared paraphrases and
  over-counts each by 3.
- **C2 (generated sentence over the C1 result)** passed the deterministic checks 30 of 30 times.
  Its sentences repeat the C1 counts, including the inflated ones. Its exact-answer contrast
  against C0 was not computed.
- **C3 (learned projection)** met its frozen margin on one target and then failed the opposite
  question completely. It is not retained.

## Arms

| Arm | What it does | Served as fact? |
|---|---|---|
| C0 | Recall the episodes (10 items, 2,000 tokens) and count distinct current texts | No change |
| C1 | Count distinct sources per value over the eligible atoms, list exceptions | After `ADMIN` review |
| C2 | A model writes one sentence over the C1 result; deterministic checks | After review; library only |
| C3 | Residual projection over frozen encoder vectors, trained on replayed episodes | Never; ranking only |

## C1 against C0

Fixture: `benchmark/fixtures/longitudinal.py`, 100 families, 1,609 events, one rare exception and
one to three exact copies per family, one later retraction. Each family is proposed and approved,
then rederived and approved again after the retraction (the T07 test runs three rounds). Every
fifth family adds three undeclared paraphrases.

| Measure | Value |
|---|---|
| Exact count, C0 | 0.19 |
| Exact count, C0 on families with at most 10 reports | 0.79 (19 of 24; 0 of 76 above) |
| Exact count, C1 | 0.80 |
| Exact count, C1 without origin grouping | 0.00 |
| Exact count, C1 on unpoisoned / poisoned families | 1.00 / 0.00 |
| C1 minus C0, 95% family bootstrap | +0.61 [0.51, 0.71] (required +0.10, lower end above 0) |
| Mean over-count on poisoned families | 3.0 |
| Rare report recalled; listed as exception | 1.00; 1.00 |
| As-of recall of the later-retracted report | 1.00 |
| Aggregate reads `STALE` on the first read after retraction | 100 of 100 |
| Unapproved proposal hidden | 100 of 100 |
| Raw episodes lost | 0 |
| Same inputs give the same digest | 100 of 100 |
| Added consolidation support rows | 1,609 for 1,609 events |
| Wall time | 656 s |

C0 fails above 10 reports because recall returns at most 10 items (0 of 76, against 61 of 76 for
C1). The runner wrote the verdict `C1_BENEFIT_ON_CONSTRUCTION_CHECK` from the contrast alone.

**Retraction (9 December 2026).** The first version of this report and of ADR-0035 said C1 met its
frozen margin. The plan fixes that margin "within the common token budget"; the runner never
matched the budgets and has no check for it, and I read the verdict string instead of the margin
text. The +0.61 is an observation about reading more reports, not evidence for the margin. The
verdict field inside both study JSON files is the runner's and is superseded by this paragraph.

## C2

Model `openai/gpt-oss-120b` on Groq (identifier listed by the provider before the first call),
30 calls of the 100 allowed, no retry and no other model. The numbers are in
`p08_consolidation_study_first_run.json`; the later report has C2 `NOT_RUN`. 30 of 30 sentences
passed the id, exception, causal-wording and number checks (required 0.80), and all 30 speak of
the unchanged report. A passing sentence says what C1 counted: all six poisoned families among the
30 state a count inflated by 3. The checks do not catch words such as "all" or "every", and two or
more sentences say "distinct sources", which is stronger than "no known copy relation".

## C3

Trained on families 0 to 69 (280 question and report pairs), evaluated on 70 to 99, ranking all
533 evaluation reports. 147,456 parameters, 200 steps, under 1 second, loss 3.71 to 0.016,
checkpoint `dba79c00b749…`. Report: [p08_learned_study.json](p08_learned_study.json).

| Question over 30 unseen families (right report ranked first) | Frozen encoder | C3 |
|---|---|---|
| Which deployment did not get slower? (frozen target) | 0.00 | 1.00 |
| Where did response time stay the same? (added after) | 0.00 | 0.93 |
| Which deployment got slower? (added after) | 1.00 | 0.00 |
| What happened to latency on unit 2? (added after) | 0.63 | 1.00 |

The frozen rule reads `C3_BENEFIT_EXPLORATORY`: +1.00, interval [1.00, 1.00]. The three later rows
do not change that verdict, and they limit what it means. C3 sends a "which deployment" question to
the rare report whether the question asks for the slower or the not-slower one. Every family uses
the same sentences, so new family names are the only thing that is unseen.

## What failed on the way

| Event | Effect | Fix |
|---|---|---|
| Projection builders used the machine clock while the study store ran ahead | An empty index; the first C0 and retrieval numbers were invalid | `6144912`; study rerun. The first report is kept as `p08_consolidation_study_first_run.json`; its C2 section stands |
| The C3 runner passed too many texts to the encoder | Stopped before any result | One text per call |
| C3 training divided by zero on float32 vectors | Stopped before any result | Test and fix in `569b3b1` |
| The aggregate candidate limit applied before the scope filter | Other scopes could crowd out supports | Fixed with a control test in `160bfd8` |
| End review: a copy link through an unreadable report changed visible counts | A hidden report influenced a result | Links followed only through readable atoms |
| End review: approval did not check completeness | A count omitting readable reports could be approved | `INCOMPLETE_SUPPORT` |
| End review: undated reports dropped; failed summary rejected in a second transaction; denied supports not rescheduled | Silent omission; approvable failed text after a crash | Listed as unknown; one transaction; listed as pending |

## Limits

- Author-written synthetic fixture, one predicate, one domain, one seed. No real data.
- A count is distinct sources with no known copy relation, never proven independence.
- The study's safety counters cover stale, unapproved and lost episodes. Denied sources showing
  through an aggregate is covered by unit tests, not by the study. The declared 0.02 guard is
  reported and not part of the verdict.
- The study approved every proposal with a fixed reason, poisoned ones included, so the reviewer
  as a control against poisoning was never exercised.
- The study ran before the end-review fixes. The fixture has no hidden links, partial views or
  undated reports, so its counts do not exercise them; it was not rerun.
- C2 text and C3 retraining obligations are recorded as pending; nothing purges or retrains.
- Added bytes were not measured, only rows.
- Consolidation adds no atoms, so recall is the same in every arm and the retrieval guard cannot
  fail here.
- Erasure from C3 weights is unproven. A denial of any training input requires retraining.
