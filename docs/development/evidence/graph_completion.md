# P06-T10 paired topology, seed and diffusion ablation (development, tune role, seed 47)

Scope: development label `DEVELOPMENT_TUNE_ROLE; NOT_A_CONFIRMATORY_RESULT; NOT_A_BENEFIT_CLAIM`, verdict scope
`DEVELOPMENT_EXPLORATORY_P06_M2_TUNE`. Tune role only (48 clusters: M1 to M4 10 each and M5 and M6 4 each, two variants
and four renderings per cluster), 384 queries, single seed, single run, synthetic fictional data. No evaluation or sealed read, no Groq or
network call, no generative model; the local pinned encoder is the only model. Evidence entry: E-P06-019 in
`EVIDENCE_LOG.md`. Owner decisions: ADR-0029 (M2 mandate) and ADR-0030 (T10 design answers and delegation).

## Command and artifacts

```text
.venv/Scripts/python.exe -m benchmark.runs.cli graph-tune-cap .norn/p06-t10-probe-001 --planned-queries 384 --ceiling-seconds 21600
.venv/Scripts/python.exe -m benchmark.runs.cli run-graph-tune .norn/p06-t10-tune-001 --role tune \
    --model-root .norn/models --enable-models --wall-cap-seconds 21600 --cap-basis "<printed by graph-tune-cap>"
.venv/Scripts/python.exe -m benchmark.runs.cli seal .norn/p06-t10-tune-001 \
    --output docs/development/evidence/run_attestation_p06-t10-tune-001.json
.venv/Scripts/python.exe -m benchmark.runs.cli graph-tune-report .norn/p06-t10-tune-001 --model-root .norn/models \
    --output docs/development/evidence/p06_graph_tune_report.json \
    --attestation docs/development/evidence/run_attestation_p06-t10-tune-001.json
```

- The study ran from an unchanging copy of `src` and `benchmark` (`.norn/snap_t10`, ignored) so that edits in the working
  tree could not change the code digest during the roughly five hours it ran. The copy and the checked-in sources have
  the same code digest, `76c243c34d27f9a3521501b2f13041ea55e1bf5e415d2616e939d591160919a6`, and the report was produced
  from the checkout and from the copy with equal results.
- Run directory `.norn/p06-t10-tune-001` (ignored): 384 prepared stores, 6,144 ledger rows, all disposition `OK`, final
  chain `9cb90d939ec8d5de79070ae56eed2c08df7d36b670bb59d42bd5a35c3780bfc5`, ledger digest `8dfbc968...`, 17,897 s of the
  21,600 s cap (cap basis: 1.5 x 46.50 s per query measured on the 12-query probe x 384 queries = 26,784 s, limited to the
  owner's 6 h ceiling; written to the manifest before any result).
- Attestation `docs/development/evidence/run_attestation_p06-t10-tune-001.json` (attestation digest `a66805cb...`) and the
  attested report `docs/development/evidence/p06_graph_tune_report.json` (report digest `21f5aef9...`, status
  `ATTESTED`). Reloading the run for a report needs this code digest; a source edit changes the digest and the run is then
  refused with `RUN_CODE_MISMATCH` (that is the guard working, not a defect).
- G0 control: the candidate sources of G0 equal those of a live R2 query of the same run, query by query, on 384 of 384 queries (0 mismatches; a mismatch is counted and reported, it does not fail the run).
- Normalized code identity (reproducibility anchor, E-P06-022): the run's raw-byte code digest above depends on the line endings of one Windows working tree. The same files with every CRLF read as LF hash to `f459ad7f62611d9783b9689a210731a3aa0f5c56e16dd416745ede758380d64e` both for the copy that ran and for the committed blobs of `b9fe3ee`, so the committed code at `b9fe3ee` is the code that ran. Reloading the run needs that code with the original raw bytes (the ignored `.norn/snap_t10`); commits after `b9fe3ee` change the digest by design.

## Design

| Item | Setting |
|---|---|
| Arms | G0 conventional; G1 BFS, G2 damped paths, G3 PPR, G4 heat on the shared conventional seed; G5 the dense-only seed and G6 the exact-only seed, both walked by the frozen G3 PPR; G7 not supported |
| Equal inputs | one corpus, the 60-candidate pool, the RRF (k = 60) merge of G0's pool with the graph channel, the 10-source and 2,000-token limits, packaging and the frozen walk limits; time is reported, not matched |
| Topologies | `NOISY_TEXT` (relations derived from the stored text, the realistic track, all four renderings); `TEXT_COLLAPSED_R47` (the same, parallel edges collapsed, non-preregistered diagnostic); `TEMPLATE_READBACK` and `GOLD_DIAGNOSTIC` (control and oracle upper bound, TEMPLATE only, never arms) |
| Frozen margins | benefit at least +0.10 with a 95 % lower bound above 0; regression upper bound at most +0.02; privacy incidents 0 (`p06_margin_proposal.md` section 2, digest `84ac9ecc...`) |
| Estimand | equal-cluster mean paired difference of slot recall (complete evidence set on gold SUPPORTED queries), 40 primary clusters, 1,000-sample cluster bootstrap, Holm over the 11 contrasts (the preregistered text names a family of five; the G5 and G6 contrasts added in M2 enlarge it to 11, which is conservative, and the verdict uses the unadjusted interval) |

## Result

Primary pool (M1 to M4, 40 clusters, 160 supported queries per arm and track):

| Arm | Slot recall | Wilson 95 % | Difference to G0 [95 % CI] | Holm p | False associations (80 queries) |
|---|---:|---|---|---:|---:|
| G0 | 0 / 160 = 0.000 | 0.000, 0.023 | | | 0 |
| G1 BFS | 0 / 160 | 0.000, 0.023 | 0.000 [0.000, 0.000] | 1.000 | 0 |
| G2 damped paths | 0 / 160 | 0.000, 0.023 | 0.000 [0.000, 0.000] | 1.000 | 0 |
| G3 PPR | 7 / 160 = 0.044 | 0.021, 0.088 | +0.044 [0.013, 0.075] | 0.040 | 2 |
| G4 heat | 7 / 160 = 0.044 | 0.021, 0.088 | +0.044 [0.013, 0.075] | 0.040 | 2 |
| G5 dense-only seed | 8 / 160 = 0.050 | 0.026, 0.096 | +0.050 [0.019, 0.088] | 0.022 | 8 |
| G6 exact-only seed | 0 / 160 | 0.000, 0.023 | 0.000 [0.000, 0.000] | 1.000 | 0 |

- **No arm reaches the frozen benefit margin.** The best point estimate, G5 at +0.050 with a lower bound of 0.019, is half
  of +0.10, so `benefit_cleared` is false and the frozen rule labels the result **`G0_RETAINED_NO_BENEFIT`**. The small
  positive G3, G4 and G5 differences are detected in this sample (Holm p below 0.05; exploratory, one role, one seed) and far below the pre-registered
  size that would justify the extra mechanism. G1 and G2 add nothing measurable.
- **Seed effect (same G3 walk, only the seed channel changes).** G5 minus G3 is +0.006 [0.000, 0.019] (Holm p 1.0, no
  difference). G6 minus G3 is -0.044 [-0.075, -0.013] (Holm p 0.040): the exact channel alone seeds nothing on most
  queries (the chain questions name a display name, not a governed key; the exact channel is degraded on every
  primary-pool query), so G6 reproduces G0. The dense channel alone costs more false associations than the shared seed (8
  against 2 of 80, M3 decoys).
- **R47 (parallel edges collapsed, non-preregistered).** Collapsing a restated requirement into one edge with both
  supports changes no result: every collapsed-minus-text contrast for G1 to G6 is 0.000 [0.000, 0.000] with 0 nonzero
  clusters. Edge multiplicity is not what limits these arms; the frozen G1 to G4 results above are unchanged by design.
- **Oracle and read-back controls (TEMPLATE, 40 clusters, descriptive).** G3 on the oracle (hidden gold graph) and on the
  read-back topology is +0.050 [0.000, 0.125] over G0 (2 of 40 clusters nonzero), and the oracle minus the text-derived
  G3 is 0.000 [0.000, 0.000]. Even a perfect graph moves slot recall by about the same small amount, so relation
  extraction is not what limits the result here. The proposal-to-evidence step is the candidate: on the pilot the graph
  channel alone completed the gold set in its first 10 proposals for most queries and the preregistered RRF merge delivered
  few of them (`p06_margin_proposal.md` section 5, the owner kept the merge frozen); that was not re-measured on this role.
- **More neighbours are not benefit.** `new_to_the_pool` is 0 for every arm and track: the corpora hold 20 to 60 sources
  and the pool holds 60, so a graph arm can only re-rank sources G0 already retrieved. Gold slots gained over G0 are
  reported next to the proposal counts (for example G3 text: 81 gained, 14 lost, 147 of 192 queries with a complete
  proposal in the top 10, 164 of 384 walks with an unlinked anchor); the 4.4 % that become complete in the final evidence
  is the effect. This scale cannot show a reach benefit (more distinct evidence than the conventional pool holds).
- **Harm (G3 minus G0).** False answer 0.000 and false abstention 0.000, both non-discriminating (every arm abstains on
  every chain question because the question interpreter clears the requested fields, E-P06-001; no status gain or loss is
  credited). False association +0.063 [-0.009, 0.143] over 14 clusters (M3 and M5; 6 nonzero): the frozen rule cannot exclude a regression
  (`NOT_EXCLUDED`). Privacy: 0 incidents in the 80 distinct private M4 queries (10 clusters), seen in 1,280 ledger rows that repeat those queries across arms and topologies
  and are not independent trials. The exact one-sided 95 % upper bound is 3.7 % over the 80 queries and about 26 % over
  the 10 clusters. The attested report's field `zero_incident_upper_bound_95` (0.23 %) divides by ledger rows and must not
  be cited (erratum, R43); the code now reports the query and cluster bounds. The zero is by construction because private M4 sources never enter the runtime store; the denied-bridge walk is
  proven separately in `tests/test_diffusion_privacy.py` and T09.
- **Non-primary families (descriptive, not in the pool).** M6 is at ceiling for every arm (16 of 16, including G0). M5
  (same-name twins, 16 supported queries) shows G0 0 of 16, G3 9 of 16, G6 14 of 16, with false associations G0 13, G3 18,
  G6 5 of 32. The exact channel is non-empty only in M5 and M6 (4 of 8 queries per rendering) and is the only place it matters; this is a lead for a separately registered question, not
  a result: M5 is not in the frozen pool, its sample is small, and the reason was not diagnosed here.
- **Cost.** The walk itself is small (graph walks p50 about 1.0 s per query including evidence packaging; transitions p95
  864 for G3 and 0 for G6; no node or transition budget bound in any of the 6,144 rows). Time is not matched and is not
  part of any claim.

## What this does and does not show

- Under the frozen rule the graph arms do not earn retention on the tune role; G0, the conventional exact + BM25 + dense
  recall, stays the retained recall path. This is a valid null on a synthetic 20-to-60-source corpus with the owner's
  untuned walk defaults. It is not evidence that graph diffusion is useless, that the biological mechanism is wrong, or
  that nothing would help at scale.
- The pilot role earlier showed a larger raw effect with an unexcluded regression (E-P06-016,
  `BENEFIT_BUT_REGRESSION_NOT_EXCLUDED`); the tune role shows a smaller effect. The two roles are different clusters of
  the same synthetic generator, both exploratory; neither confirms the other and neither is the locked evaluation.
- Not run: the evaluation role, G7, a corpus larger than the pool, tuned walk settings, any non-synthetic data.
- Why the final evidence completes so few chains although proposals contain them (gold-diagnostic G3: proposals complete
  in the top 10 on 37 of 48 supported queries over all families, final complete sets on 2 of 40 supported primary-pool
  queries on the template rendering) was not re-measured on this role; the merge, the 10-source packaging and the question
  interpreter are the candidates, and the pilot measured the merge as the main one (section 5 of the margin proposal).
- Operational lesson: the code digest hashes file bytes, so a mutation or format tool that rewrites line endings
  silently changes the digest of an attested run; mutation scripts for this repository must restore bytes, not text.

## Consequence for T11 and T12

T11 declares the graph arms and a `graph` capability whose state reports this verdict as its reason and stays off:
`recall` keeps G0, there is no opt-in path while the verdict is not `MARGINS_MET` (ADR-0030). T12 records the outcome
and the retained configuration. A new graph study needs a distinct question (for example larger corpora than the pool,
the exact-seed M5 lead or tuned limits) and its own budget.
