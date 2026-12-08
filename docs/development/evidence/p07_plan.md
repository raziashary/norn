# P07 plan: CDZ reconstruction and salience ablations (development, exploratory)

Decided by main on 4 December 2026 under the owner's delegation (ADR-0030) after the start adversary's review (Claude
Haiku 5.5, high effort; findings 1 to 27 resolved below). ADR-0032 records the decisions and the owner may edit them.
Everything in P07 is labelled `DEVELOPMENT_EXPLORATORY`; the evaluation role, the sealed tier and any P13 data are never
read; no Groq or network call is made (the decoder is continuous and nothing generates text).

## What the adversary changed

| Finding | Resolution in this plan |
|---|---|
| 1 entry reading, margin authority | T0 (frozen E5 384-d, ADR-0028) is the only code treated as justified. ADR-0030 is read as the separate exploratory approval for a learned decoder; margins below are main's delegated decision, frozen before the first tune-role read and open to the owner's override (ADR-0032). |
| 2 power | The development roles hold 14 clusters (tune) and 28 (train). The tune role is the only role with labels for the downstream test, so the CDZ benefit rule can only be met by a gain of about +0.13 or more (SE about 0.067). The outcome table below says so: a failed rule is reported as `NO_BENEFIT_ESTABLISHED_AT_14_CLUSTERS`, not as a refutation. The salience fixture is generated at 60 clusters, so S1 and S2 have power. |
| 3 tune role reused | The tune role was scored in P05 (held-out T1 selected on it) and is second use here; every CDZ result says so. |
| 4 producer chain | CDZ-A reads the stored facets through `projection/binding.py` (`load` and `readback`: manifest, span digest, revision, current corpus). It does not re-derive facets and does not call `views.derive`. |
| 5 states | Three declared states: `FACET_STALE` (revision or corpus mismatch, from the readback guards), `FACET_UNAVAILABLE` (event not eligible or no ready snapshot; also what a denied event reports, so no existence leak) and `NOT_APPLICABLE` (the facet mask is 0, as for an event with no observed action). |
| 6 per-facet vectors | Not stored by the projection. The offline study reads the three per-facet embeddings that the digest-verified captures already hold (`memories[].facets`, 3 x 384, with mask). The module takes facet vectors as an input and encodes nothing; no projection payload or revision changes. |
| 7 checkpoint | `decoder.py` owns its checkpoint format (JSON, shapes, code type `T0_E5_DENSE_384`, revision, hidden width 64, own 2 MiB cap). `embedding/checkpoint.py` and the closed binding variant set are untouched. |
| 8 train/test input types | Training pairs of two kinds: event code to its own three facets, and query code to the gold event's facets. Fidelity at fixed IDs (CDZ-B) uses event codes; CDZ-C uses query codes; they are reported as separate conditions. |
| 9 controls | Mean-facet predictor (training means), shuffled-target decoder, centred cosine, pooled-scope top-1 and hub frequency, effective rank of the decoded facets, each with an explicit denominator. R37 and R34 are cited for the hub and centring risks. |
| 10 OOD | Unseen-family transfer is not producible (every role holds all 14 families, E1 to E14); this is disclosed and dropped. OOD is reported as the tune-role language strata (en, id, mixed) of cluster-disjoint data, descriptive only. |
| 11 partial cues | The binding roles hold one partial-cue cluster (E2). The study adds a deterministic cue degradation (token drop at 25, 50, 75 percent, seeded, re-encoded with the pinned encoder) applied to every tune query as a labelled stress test, not as realistic partial cues. |
| 12 estimand | Slot recall at 10 (equal-cluster mean paired difference, cluster bootstrap of 1,000, lower end of the two-sided 95 percent interval as the lower bound); comparator is the dense T0 ranking `R1_T0_DENSE` on the same pooled candidates; Holm over the two C-versus-comparator contrasts (degradation 50 and 75 percent), the 25 percent contrast is descriptive. |
| 13 eligibility | Headroom is an oracle-labelled count: at least 3 of 14 tune clusters where `R1_T0_DENSE` misses a gold event at 50 percent degradation although the stored facets would rank it. The wall cap is a one-epoch probe times 1.5, written before training, at most 1 hour. Failing either gives `DECODER_NOT_ELIGIBLE`, an explicit unsupported disposition. |
| 14 salience and ACL | S1 and S2 are pure functions over records of the eligible pool, so denied, revoked, superseded or tombstoned records never reach them. Novelty is computed within that pool only. Retention is a derived-tier simulation, never a deletion of canonical records; the canonical store is untouched. Negative tests assert the denied record is absent from the pool, the counts and the ordering. |
| 15 contract changes | None. `NeutralSalience`, `views.derive`, the projection payload and its revision stay unchanged; the salience arm is benchmark-side. A product integration of S1 or S2 would be an owner decision (shipped contract) and is not built. |
| 16 lexicon and fixture independence | The S1 lexicon and S2 rule versions are hashed and frozen before the fixture is generated; the fixture draws its vocabulary from separate word pools and reports the share of dramatic and mundane texts the lexicon covers. Limits stated: one author for both, no native-speaker validation of the Indonesian lexicon, so a co-design effect cannot be excluded. The fixture is a standalone seeded generator (no partition tier), 60 clusters. |
| 17 pool size and cap | CDZ study: the pooled scope (every tune event is a candidate, final 10) because eligible pools hold at most 7 memories and a cap of 10 makes harm contrasts non-discriminating (R39). Salience fixture: 14 candidates per query, final 3. |
| 18 public wiring | Benchmark-only. No capability, CLI or recall-path change; nothing is declared in `capabilities`. |
| 19 dirty baseline | P06 closeout committed and pushed first (7c294b4). |
| 20 plan location | This file; T08 and the sweep widen to the documents listed in the MDP card. |
| 22 chain and gaps | Chain choice (i): index dense `z` (T0, 384) and decode dense `z` (blueprint section 12). The Lövheim eight-corner threshold stays not run (secondary, descriptive) and is recorded as such. Fact correctness and cost for salience are reported as right-event recall and CPU time. |
| 24 attestation | The runs read digest-verified captures offline; reports carry code and input digests and are labelled `DEVELOPMENT_UNATTESTED_OFFLINE`. The salience scoring lives in `benchmark/adapters`, away from the fixture generator. |
| 25 control strength | T01 gets a planted identity-changed control (a facet payload with another event's text is refused). T08 enumerates outcome labels. |
| 26 cost | Probe-based cap; compression baseline is stored-facet bytes (3 x 384 float32 = 4,608) versus the T0 code (1,536). |

## Frozen margins (decided before any tune-role read; main's delegated decision)

CDZ: `C_MARGINS_MET` needs benefit (C minus `R1_T0_DENSE`, slot recall at 10, 50 percent degradation) of at least +0.05
with the lower end of the two-sided 95 percent cluster-bootstrap interval above 0 (the stricter reading of a lower bound, as in P06), cross-cluster intrusion in the top 10 (false
association) upper bound at most +0.02, zero fabricated citations (any returned source must be a canonical source id of the
pool, by construction and tested), and a decoder whose pooled-scope facet identification beats the mean-facet and shuffled
controls. Labels: `CDZ_A_RETAINED_NO_BENEFIT` (benefit not met), `C_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED`,
`C_MARGINS_MET`, `B_NOT_ELIGIBLE` (unsupported). An unmet rule retains CDZ-A even when the cause is low power (14 clusters); the report says so beside the label.

Salience: S1 or S2 is retained over S0 only if right-event recall at 3 improves by at least +0.05 with the lower end of the
two-sided 95 percent interval above 0, the neutral-engineering stratum shows a regression interval upper end of at most +0.02, and the excessive-priority rate
(a dramatic distractor displaces a needed evidence from the top 3 relative to S0) has an interval upper end of at most +0.02.
Holm over S1 and S2. Labels: `S0_RETAINED_NO_BENEFIT`, `S_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED`, `S1_MARGINS_MET`,
`S2_MARGINS_MET`. A simpler winner (S0, then CDZ-A) is a valid outcome.

## Cards, files and consumers

- T01 `src/norn/embedding/cdz.py`, `tests/test_cdz_address.py`: CDZ-A reader over `binding.load`. Consumer: the CDZ study and the fixed-id facet check; no public contract.
- T02 `src/norn/embedding/decoder.py`, `tests/test_decoder_contract.py`: numpy MLP decoder with its own checkpoint kind; eligibility function.
- T03 `src/norn/retrieval/reconstruction.py`, `tests/test_reconstruction.py`: candidate proposals from predicted facets, canonical source resolution, proposal and final scores, hallucination log.
- T04 `benchmark/runs/cdz.py`, `benchmark/metrics/decoder.py`, `tests/test_decoder_metrics.py`: fixed-ID fidelity, then downstream; reads the train captures of `.norn/p05-t03-001` and the tune captures of `.norn/p05-t03-heldout-001`, each manifest-verified; the evaluation artifacts are not opened.
- T05 `src/norn/features/monoamine.py`, `tests/test_monoamine.py`.
- T06 `src/norn/features/task_salience.py`, `tests/test_task_salience.py`.
- T07 `benchmark/fixtures/salience_cases.py` (new, not named in the card), `benchmark/adapters/salience_arms.py` (new), `benchmark/runs/salience.py`, `tests/test_salience_report.py`.
- T08 `docs/development/evidence/cdz_salience.md`, ADR, READINESS, plus the traceability, gates, risks, progress, memory, map and goal updates.

## Clarifications after the end review (4 December 2026; none changes a decision or a result)

- Salience verdict: the runner also requires a Holm-adjusted p below 0.05 for the benefit (the plan said "Holm over S1 and S2" without a threshold). It was in the runner committed in `a679b2f`, before any S1 or S2 score existed, and it does not change the outcome (S2 already fails the lower-bound condition at -0.008; S1 fails the difference).
- Wall cap: the cap is 1.5 times the one-epoch probe time times the number of epochs (`decoder.eligibility`), not the probe time times 1.5 alone; the committed report has 0.391 s x 60 x 1.5 = 35.2 s (the first run had 0.169 s and 15.2 s).
- Label `C_BENEFIT_BUT_REGRESSION_NOT_EXCLUDED` also covers a cleared benefit where the decoder-identification condition against the mean-facet and shuffled controls fails; it was not reached.
- Power: the "+0.13" in finding 2 is the pre-result planning figure (SE about 0.067). The observed standard error of the decision contrast was about 0.096 (half-width of the interval 0.19), so a lower end above 0 needed a gain of about +0.19.
- "Zero fabricated citations" counts decoder proposals dropped for lacking a canonical source (`fabricated_citations` in the report). Returned source ids are the pool's own canonical ids by construction, so this condition could not fail on this pool; it is a guard for later pools, not evidence of citation quality.
- The CDZ study's stored facets are the digest-verified captured facet embeddings (the same stored vectors a projection holds); `cdz.read` is exercised by its own tests on a real store with the pinned encoder, not by the study.
- The fixed tune-label read (`benchmark/runs/separation.load_inputs`, role `tune`) is the development role authorized in ADR-0032; the evaluation role directories were not opened.
