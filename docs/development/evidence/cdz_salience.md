# P07 outcome: CDZ reconstruction and salience ablations (development, exploratory)

Recorded 4 December 2026 under ADR-0030 (delegation), ADR-0032 (margins) and ADR-0033 (this outcome). Everything here is
labelled `DEVELOPMENT_EXPLORATORY`; the evaluation role, the sealed tier and P13 data were not read; no Groq, network or
`.env` use. Raw reports: `p07_cdz_study.json` and `p07_salience_study.json` in this folder. Evidence entries: E-P07-001
(CDZ), E-P07-002 (contracts and modules), E-P07-003 (salience). The plan and the frozen margins are in
[p07_plan](p07_plan.md); both margins were committed before any real result existed (`c701f8e` for CDZ, `a679b2f` for the
salience fixture and arms).

## Retained configuration

| Question | Retained | Why |
|---|---|---|
| CDZ | **CDZ-A**, exact stored facets (`CDZ_A_RETAINED_NO_BENEFIT`) | The decoder-assisted candidate proposals (CDZ-C) gave +0.037 slot recall at 10 [-0.151, 0.224] at 50 % cue degradation against the +0.05 with a positive lower end that was required |
| Salience | **S0**, none (`S0_RETAINED_NO_BENEFIT` for both arms) | S1 -0.058 [-0.192, 0.092]; S2 +0.100 [-0.008, 0.208], Holm-adjusted p 0.124 |

A null on the frozen rule is not a refutation: at the 14 tune clusters the CDZ study could not establish a gain below about
+0.19 (observed standard error about 0.096; +0.13 was the planning figure before the result) and the 60-cluster salience
fixture could not establish one below about +0.10, and the S2 point estimate is positive. The simpler option is
retained because the preregistered rule was not met, not because the alternative was shown to be worse.

## CDZ (P07-T01 to T04)

- CDZ-A is the reader `norn.embedding.cdz.read`, which returns the stored facets through the projection binding readback
  (manifest, revision, canonical corpus); a facet is `EXACT`, `STALE` or `UNAVAILABLE`, never reconstructed from a latent
  code, and a timeout or budget error raises instead of reporting a stale facet. The reader is proven by its own tests on a
  real store; the study itself uses the digest-verified captured facet embeddings (the stored vectors) as the exact
  comparator, so "CDZ-A retained" means exact stored facets as the control, not a run through `cdz.read`. The decoder (CDZ-B) is a numpy MLP over the T0
  384-d code with its own checkpoint kind and size cap; it is only trained when an eligibility rule passes (here: headroom
  5 of 14 clusters against a minimum of 3, probe-based cap 35.2 s, 12.0 s used). CDZ-C fuses decoder proposals with the base
  ranking by reciprocal rank and resolves every proposal to canonical source ids; a proposal without a source is dropped and
  counted (0 occurred; returned source ids are the pool's own canonical ids, so this check could not fail on this pool).
- Fixed-ID fidelity (31 episodes): per-facet cosine is 0.99 for the decoder and equally 0.99 for the training-mean
  predictor, so the continuous error cannot support a claim. Identification of the right stored event: any-attribute
  distortion 0.81 (decoder), 0.97 (mean and shuffled-target controls), 0.65 (a plain copy of the T0 code). The decoder beats
  the controls and loses to the code it started from.
- Hallucination audit: of the 147 gold facets of the 51 applicable queries, the decoded facet sat nearest to another event's
  stored facet for 122 (complete cue) to 133 (75 % degradation), 83 % to 90 %, even though the final ranking was often
  still right.
- Downstream (pooled scope, a stress test, 51 queries, 14 clusters): oracle exact facets from the gold event reach +0.18
  [0.05, 0.32] at 50 % degradation, the ceiling for this proposal rule with gold-selected facets; the decoder's paired gain
  is about a fifth of that. Cross-
  cluster intrusion is not worse (-0.023 [-0.070, 0.017]).
- Cost: 4,608 stored facet bytes per event against 1,536 for the T0 code; training 12.0 s on CPU.

## Salience (P07-T05 to T07)

- S1 is a hypothetical text proxy (urgency, outcome polarity, relational context from an English and Indonesian word list)
  with a bounded gain in [1, 2]; with no match it reports `NO_SIGNAL` and gain 1.0. S2 uses six explicit observed fields
  (stated deadline, query overlap, pool-local novelty, consequence verified by an authenticated source, explicit user
  priority, actionability); a claimed consequence is capped, unknown fields stay missing. Neither changes eligibility.
- Fixture: 60 clusters (en, id, neutral_engineering), 14 eligible records plus one ineligible dramatic record per cluster
  (never returned by any arm: `ineligible_returned` 0). The base ranker alone (S0) reaches right-event recall at 3 of
  0.683; S1 0.625; S2 0.783.
- S1 lowers recall in English (-0.225 [-0.45, 0.025]) and the neutral stratum (loss 0.125 [0, 0.275]), raises it in
  Indonesian (+0.175 [-0.125, 0.45]), and its excessive-priority rate is 0.15 [0.067, 0.25]. S2 is positive in both
  dramatic strata (+0.100 [-0.025, 0.25] in English, +0.225 [-0.05, 0.475] in Indonesian; every interval includes 0) and
  loses 0.025 [0, 0.075] in the neutral stratum, whose upper end does not meet the 0.02 bound; its excessive-priority rate
  is 0.05 [0, 0.117], also above the bound.
- Retention (a derived-tier simulation of 8 slots, reported apart from ranking): S2 keeps 0.975 to 1.0 of the needed records
  against 0.525 to 0.675 for the recency tier S0, but the S2 tier is about half dramatic distractors (0.49 and 0.50 of its
  slots in the two dramatic strata against 0.29 and 0.28 for S0 and 0.37 and 0.34 for S1). A relevance-only control added
  after the first report (post hoc, labelled; top 8 by the BM25 base) keeps 0.90 to 1.0 of the needed records without any
  salience, so the retention gain comes from ordering by query relevance, which S2 includes as a feature, not from salience.
- In the clusters where the needed record is dramatic, the generator gives it exactly the fields S2 weighs (an authenticated
  source, a verified consequence, actionability, a deadline) and gives no distractor the authenticated-verified combination,
  so S2's separation there is partly built into the fixture; a positive S2 estimate is therefore weaker evidence than its
  size suggests, and a field-randomised control was not run.
- The S1 word list matches 54 % of the dramatic texts, 25 % of the mundane filler (by chance) and none of the needed mundane
  records, so S1's disadvantage is partly a property of this fixture. Limits: one author wrote the word list, the rules and
  the fixture (co-design); the Indonesian wording was not validated by a native speaker; the base ranker is lexical BM25,
  which S2's relevance feature overlaps; no group or language fairness claim is made beyond these three strata.

## What this does not show

No measured neurotransmitter, mood or diagnosis; no claim about people; no product retrieval result (the CDZ study uses a
pooled stress scope and the salience study a synthetic fixture); no statement about CDZ-B/C or S1/S2 on other data or at
more clusters. A decoder channel or a salience arm in the recall path would be a shipped-contract change and needs an owner
decision; none is built or declared in `capabilities`.
