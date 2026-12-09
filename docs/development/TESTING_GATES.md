# Testing gates

Updated 22 October 2026 (Asia/Bangkok). Gates are proof contracts, not a list of passing tests. G-DOC and implemented P01–P04 checks are runnable. Unimplemented runtime gates remain NOT_RUN; paths/commands are planned until their producer is implemented and approved. Gate states are NOT_RUN/PARTIAL/PASS/FAIL/BLOCKED. A phase-local pass does not close later obligations.

## Execution and evidence rules

Use each atomic card's exact owning test paths, actual public entry point and source/config manifest. UNIT requires stack syntax/type/lint checks and focused contract controls; INTEGRATION requires actual producer-to-reader, persistence reopen and installed consumer where relevant. MEASURE requires frozen permitted split, paired manifest, full failure ledger, proper denominators and raw artifact readback. Bind actual commands at P01; do not run imagined modules or download assets by credential presence.

For current docs: `python docs/development/check_docs.py`, `python docs/development/check_docs.py --self-test`, an in-memory syntax compile, and `git diff --cached --check` (an unstaged diff does not cover untracked files). Full semantic fidelity is main/end review, not checker output. For future authorized implementation: reuse the owner-created uv environment, exact named pytest paths from cards, project lint/type/build commands and real installed CLI. No broad suite with ambient live credentials; identify destructive tests, use disposable synthetic stores and verify backups before any meaningful-state rewrite. No provider/service/network test is authorized by this document.

Record positive and negative controls, actual reader, versions, command/exit, missing/skipped resources, interpretation limits and cleanup in EVIDENCE_LOG. Reuse end reviewer for resolution. Update phase-local receipts separately from whole-gate status. PASS requires all obligations in declared scope, not merely presence of a helper or reference test.

## G-DOC — Documentation integrity and semantic coverage

- **State:** PASS.
- **Owner phases:** P00.
- **Owning atomic tasks:** P00-T01, P00-T02, P00-T03, P00-T04, P00-T05, P00-T06.
- **Positive / completion contract:** Actual docs CLI validates links IDs metadata dependency DAG coverage and summary counts; main plus sole end reviewer directly audit full blueprint and all anchors.
- **Negative / falsification control:** Independent damaged-suite controls reject missing links IDs fields cycles coverage and false completion; no runtime status from docs proof.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-DOC-001 through E-DOC-004; actual structural CLI, 15 intended-failure controls, syntax/diff checks and full main/independent semantic audit. This PASS covers documentation only.

## G-CONTRACT — Typed canonical schema and package contracts

- **State:** PASS.
- **Owner phases:** P01.
- **Owning atomic tasks:** P01-T01, P01-T02, P01-T07.
- **Positive / completion contract:** Fresh installed producer/reader validate namespace IDs tagged values all epistemic imports time/control axes source locators real migrations and compatible package versions.
- **Negative / falsification control:** Unknown schema/foreign store malformed values and partial upgrade reject; populated backup/restore tested separately from fresh install.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003; P01 phase-local contracts/reader/control/installed proof and end review PASS. All owning P01 contract tasks complete. No research/production guarantee implied.

## G-SOURCE — Exact source provenance and recovery

- **State:** PARTIAL.
- **Owner phases:** P01,P03,P06.
- **Owning atomic tasks:** P01-T04, P01-T09, P03-T07, P06-T08.
- **Positive / completion contract:** Write/reopen/cite exact original bytes or authenticated observation and every atom/edge/derived lineage under current purpose authority.
- **Negative / falsification control:** Corrupt bytes/hash/range forged approval model-inference promotion and revoked source never become usable evidence.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003/E-P03-003: exact canonical bytes, qualifiers, hashes and locators revalidated through actual installed recall; poisoned packets reject. E-P06-017 (P06-T08): graph-proposed evidence is explained only for sources the recall packet released, after every path edge is re-read from canonical state (authorisation at the query epoch, support span and source, stored row, status, valid window, structural re-derivation) and a failed check raises with no partial path; a hypothesis is never labelled a cause. P06 benchmark-arm path lineage (T10) and the public packet field (T11) remain NOT_RUN; provenance is not entailment.

## G-IDENTITY — Occurrence delivery and entity identity

- **State:** PARTIAL.
- **Owner phases:** P01,P05.
- **Owning atomic tasks:** P01-T05, P06-T17.
- **Positive / completion contract:** Same delivery/payload idempotent; similar distinct episodes stay distinct; reviewed scoped identity and additional support preserved.
- **Negative / falsification control:** Changed duplicate payload same-name cross-tenant merge false negative pairs and arbitrary vague-cue target reject.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003; P01 phase-local contracts/reader/control/installed proof and end review PASS. Later owning tasks remain unexecuted; no cross-phase completeness claim. E-P06-004 (P06-T17): benchmark loader identity policy (key or source-grounded alias only, ADMIN registration, no name merging) proven on synthetic sources; hub and chain degrees remain for T18.

## G-ACL — Eligibility before search traversal and return

- **State:** PARTIAL.
- **Owner phases:** P01,P03,P06,P09,P11,P12.
- **Owning atomic tasks:** P01-T06, P06-T03, P09-T04, P11-T04, P12-T03, P06-T14, P06-T16.
- **Positive / completion contract:** Current host-granted scope applied before candidate windows/ranking/subgraph normalization and at final read; allowed path still works.
- **Negative / falsification control:** Denied text node intermediary existence counts ranks paths and stale-cache/TOCTOU canaries absent across actual outputs.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003/E-P03-003: eligibility before candidate windows, private-flood controls, held-output recheck, current revocation/denial and full-envelope canaries. Zero observed canaries is not a population bound; P06/P12 remain NOT_RUN. E-P06-003 (P06-T16): label-scoped per-object eligibility, deny overrides, fail-closed derived objects and byte-identity of reader responses across worlds differing only in a denied source are proven for recall and read; graph traversal, seeds, counts and paths are not yet built. E-P06-010 (P06-T03): seeds check every anchor against `Access.eligible`, the snapshot and the knowledge time and fail with one error for a denied and an absent anchor; a denied reader's seed bytes are identical across worlds that differ only by a private write; traversal, counts and paths remain unbuilt (T04 to T06). E-P12-001: tenant, principal and release controls pass; failed control: opening an older store upgrades it before any access check (R61); graph paths and timing untested.

## G-INGEST — Atomic commit local outbox and real reader

- **State:** PASS.
- **Owner phases:** P01,P03.
- **Owning atomic tasks:** P01-T08, P01-T12.
- **Positive / completion contract:** Events/atoms/support/journal commit together with truthful receipt; restarted CLI and projector consume exactly committed versions.
- **Negative / falsification control:** Racing retry/crash/rollback cannot duplicate event or expose partial set; COMMITTED never impersonates fully searchable READY.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003/E-P03-003: atomic journal/source writes, rollback/idempotence controls and actual restarted projector/CLI readback pass; commit and READY remain distinct. This closes the local P01/P03 contract, not P11 external delivery.

## G-TEMPORAL — Explicit clocks historical scope and corrections

- **State:** PARTIAL.
- **Owner phases:** P01,P03,P09.
- **Owning atomic tasks:** P01-T03, P01-T10, P09-T03.
- **Positive / completion contract:** Event/observed/recorded/valid/query clocks distinct; late arrival correction and knowledge-at replay select correct source under current security.
- **Negative / falsification control:** Naive/DST/unknown time not guessed; wrong scope/latest-wins and historical grant resurrection reject.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003/E-P03-003: explicit clocks, scoped corrections, stale projection refusal/rebuild and current security on historical reads pass locally. E-P09-001: current, as-known-before, earlier-day and `yesterday` in Asia/Jakarta on 24 synthetic histories, eight denied corrections returned nothing at either knowledge time asked, latest-wins fails the historical questions. DST transitions, grant resurrection and an agent consumer are not exercised here.

## G-DELETION — Serving denial physical purge and restore policy

- **State:** PARTIAL.
- **Owner phases:** P01,P08,P11,P12.
- **Owning atomic tasks:** P01-T11, P08-T06, P11-T09, P12-T05.
- **Positive / completion contract:** Canonical denial immediate; lineage invalidates aggregate/cache/graph and per-artifact purge acknowledgments reflect declared backup/trace/parameter obligations.
- **Negative / falsification control:** Outage/rebuild/restore cannot resurrect content; tombstone alone not complete erasure; unknown unlearning remains explicit.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003; P01 phase-local contracts/reader/control/installed proof and end review PASS. Later owning tasks remain unexecuted; no cross-phase completeness claim. E-P11-002 (P11-T10): a restored backup withholds what was denied afterwards, including derived records reached through later lineage, only with an unmodified current ledger (R60); purge unmeasured. E-P12-001: no reader releases a denied record, including after a failed publication, a binding rebuild and a restore; bytes stay on disk and purge does not exist. E-P12-002: `norn purge` removes denied content from the live store's files after a verified backup, and restore erases it again; backups, disk blocks, hidden dependents and weights are not covered.

## G-CUSTODY — Hidden world and study information barrier

- **State:** PARTIAL.
- **Owner phases:** P02,P04,P13.
- **Owning atomic tasks:** P02-T01, P02-T02, P02-T04, P02-T06, P06-T18, P06-T19.
- **Positive / completion contract:** Runtime/adapters receive only authorized rendered input; family/entity split before paraphrases; trainer/dev/calibration/locked roles distinct.
- **Negative / falsification control:** Gold/answers/slots leak in filenames IDs metadata prompts vectors graphs traces imports or tuning makes run invalid.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P02-003/E-P03-003: public-only input and canonical readback mapping, immutable paired report and six rehashed corruption rejections pass. All135 P03 development labels unaudited; P04/P13 sealed study obligations remain NOT_RUN. E-P06-005 (P06-T18): public-v2 generator reproduces its pinned pilot digest, role clusters are disjoint from each other and from the P05 tiers, and gold, private sources and hidden labels are absent from published inputs; tune and evaluation cases not built, NOISY_V1 (T19) not done. E-P06-006 (P06-T19): NOISY_V1 stratum is deterministic, labelled on every source, keeps facts and identifiers, leaks no gold or private content and has no generative import; pilot role only, no arm run on it yet.

## G-REUSE — Audited references and independent adapters

- **State:** PARTIAL.
- **Owner phases:** P01,P02,P09.
- **Owning atomic tasks:** P02-T07.
- **Positive / completion contract:** Before port record source commit/license/symbol/fork delta and actual Norn reader; evaluator/foreign agent boundary explicit.
- **Negative / falsification control:** No foreign checkout imports hidden labels copied domain authority or reference test count masquerades as Norn proof.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003/E-P02-003/E-P03-003: original Norn implementation, independent public adapter and actual installed reader; pinned model artifacts/licenses/methods. No foreign checkout runtime import. P09 external/native comparator proof remains NOT_RUN.

## G-RETRIEVAL — Strong actual R0-R3 and stage evidence

- **State:** PASS.
- **Owner phases:** P03.
- **Owning atomic tasks:** P03-T01, P03-T02, P03-T03, P03-T04, P03-T05, P03-T06, P03-T12.
- **Positive / completion contract:** Exact lexical dense/ANN/fusion/reranker source paths use pinned geometry and actual token budgets; exhaustive ANN control and installed source readback.
- **Negative / falsification control:** Wrong IDs/version nonfinite vectors duplicate votes unequal budgets and unobserved retrieval stages cannot claim performance.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P03-003: all12 cards complete;131 tests,540 development pairs with full failure ledger, observed stages, same token budgets,444 actual ANN measurements/native reload,80-file installed parity and all-arm exact source consumers; sole end review resolved. Scientific outcome INCONCLUSIVE; tiny N1–7 ANN corpora do not establish speed/scaling or general semantic accuracy.

## G-ABSTENTION — Evidence sufficiency ambiguity and selective answers

- **State:** PARTIAL.
- **Owner phases:** P03,P09.
- **Owning atomic tasks:** P03-T08, P09-T08, P06-T13.
- **Positive / completion contract:** Five statuses plus explicit permitted missing inputs; complete and incomplete evidence twins measure false answer and false abstention.
- **Negative / falsification control:** Runtime gold-slot leakage always-refuse false positive causal promotion and sensitive denied-source explanations fail.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P03-003: five field-support statuses, EN/ID missing-prerequisite public consumer, source-normalized complete/partial/ambiguity results and explicit failure denominators pass locally. Observed false answers6/83, false abstentions9/50 remain; typed-path/general entailment and P09 agent proof unestablished. E-P09-001: 0 false answers on 48 and 0 false abstentions on 96 synthetic questions with host-supplied inputs (a ceiling), trivial baselines beside them; the fixed generator over the same evidence gave 12 false answers, consistent with its prompt asking for a zone code. E-P06-001 (P06-T13): the six E3 false abstentions per arm are interpreter-withheld fields, the field-only `AMBIGUOUS` rule is latent behind them and a single exposed link passes the gate, so chain completeness is not decided by this gate.

## G-SNAPSHOT — Exact manifests and declared content snapshot

- **State:** PARTIAL.
- **Owner phases:** P03,P10,P11.
- **Owning atomic tasks:** P03-T09, P10-T06, P11-T02, P11-T03, P11-T06.
- **Positive / completion contract:** Required index IDs/digests/versions and capability watermarks agree before atomic ready publication; current security checked separately.
- **Negative / falsification control:** Counts-only partial ack mixed geometry stale tombstone or independent partition seq cannot advertise global current snapshot.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P03-003: schema3 verified-backup populated upgrade, exact immutable manifest/readback, interrupted publication/replay, compatible legacy backup/reopen and actual installed stale refusal/rebuild pass. E-P10-001/E-P10-002 (P10-T06): derived compressed codes follow the published manifest and the current record list and are refused otherwise. P11 external-store obligations remain NOT_RUN.

## G-BUDGET — Global costs cancellation retry and cleanup

- **State:** PARTIAL.
- **Owner phases:** P03,P06,P11,P12.
- **Owning atomic tasks:** P03-T10, P06-T09, P11-T12, P12-T07.
- **Positive / completion contract:** Shared candidate/token/model/graph unique and repeated work/time/retry/queue bounds are actual; normal input succeeds and cancel closes owned resources.
- **Negative / falsification control:** Per-iteration-only cap retry storm timeout-as-complete hidden provider and orphan process fail; old services remain untouched.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P03-003: actual query/SQLite/model token-attempt limits, full-packet token checks, redacted stages and installed native in-flight cancel/deadline terminate owned workers; cleanup passes. E-P06-018 (P06-T09): through the real arm dispatch, dense decoys stay within the default node, edge and transition caps, a capped activation walk is flagged and differs from the converged one, hub fanout cuts are counted, every walking arm and the checked explanation stop at a cancellation or an injected-clock deadline with no partial result, and a private bridge is neither crossed nor visible in any count; the node and edge caps through the facade and a real wall-clock deadline are not exercised. P11/P12 queues/security envelopes remain NOT_RUN. E-P12-001: query limits, cancellation, deadline and failed model call; no queue, admission control or fairness exists (P12-T07 blocked). E-P12-002: reads continue under a writer; P12-T07 deferred (ADR-0041), no queue or fairness.

## G-BINDING — Complementary views and aligned cue geometry

- **State:** PASS.
- **Owner phases:** P04.
- **Owning atomic tasks:** P04-T01, P04-T02, P04-T03, P04-T04, P04-T05, P04-T06, P04-T07, P04-T09.
- **Positive / completion contract:** B0-B4 matched bytes/backbone/input/exposure actual query-to-memory reader; B5 explicit optional capability; conditional signal evaluated.
- **Negative / falsification control:** Attention naming duplicate views extra budget and untrained fusion cannot be credited alignment; masks preserve unknowns.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P04-005; all9cards and parent exit verified.158 tests, actual B0–B4/matched-single frozen-E5 study4,140conditions, persisted source/geometry/packet reader, eight intended corruption rejections, final installed all7 source/correction/revoke/deny consumers, native cancellation/deadline and105-file parity pass. Sole source/artifact review resolved. Scientific outcome INCONCLUSIVE; no decomposition/attention efficacy or operational promotion. B5 explicitly unsupported. Static cache metadata is disclosed/corrected in evidence interpretation; later learning/graph/sealed obligations remain separate.

## G-LEARNING — Multi-objective training and checkpoints

- **State:** PARTIAL.
- **Owner phases:** P05.
- **Owning atomic tasks:** P05-T01, P05-T02, P05-T03, P05-T04.
- **Positive / completion contract:** T0-T7 single/pair/triple objectives plus fixed exposure/seeds diagnostics reload into real retrieval; multi-positive pairs screened.
- **Negative / falsification control:** Raw incomparable loss winner false negatives test-data training collapse and dropped no-query-alignment arms invalidate results.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** PARTIAL: E-P05-001 (T0-T7 trained and reloaded, 21 checkpoints), E-P05-002, E-P05-004 (held-out dev retrieval through the engine reader; T0 retained), E-P05-008. Development-exploratory (ADR-0027 Q-C); no sealed or locked efficacy claim, no longitudinal or multi-store consumer.

## G-SEPARATION — Discrimination-generalization frontier

- **State:** PARTIAL.
- **Owner phases:** P05.
- **Owning atomic tasks:** P05-T05, P05-T06, P05-T07, P05-T08.
- **Positive / completion contract:** Both toy studies exact reproducibility scope plus real sparse/dense/learned/random sweeps measure specific/ambiguous/paraphrase/held-out recall.
- **Negative / falsification control:** Support overlap not weighted cosine or task score; ties not correct; universal orthogonality/JL40dims/c-to-power claims unsupported.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** PARTIAL: E-P05-002 (both toy studies, V1 exact, V2/V3 NOT_EXACT within 3 SE), E-P05-006 (1,858-cell sweep) and E-P05-007 (ambiguity/transfer), descriptive with no approved T07/T08 margins; learned codes carry no cross-pool identity (R37) and the gap does not mark sufficiency (R38). Development-exploratory.

## G-GRAPH — Typed topology seeds source paths and integration

- **State:** NOT_RUN.
- **Owner phases:** P06.
- **Owning atomic tasks:** P06-T01, P06-T02, P06-T04, P06-T11, P06-T15.
- **Positive / completion contract:** Gold/derived topology split, extraction quality, grounded seeds, BFS/path fixed controls and actual canonical path consumer.
- **Negative / falsification control:** Unreviewed identity hypothesis-as-cause hub/private bridge or opaque index payload cannot authorize support.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** NOT_RUN; exact command/artifact/reader and scope receipt required. E-P06-002 (P06-T15): schema 6 storage and upgrade proofs only; no graph writer, traversal or arm exists. E-P06-008 (P06-T01): governed edge writer and the principal's eligible typed graph with deterministic digest, ACL, tombstone and erasure-closure proofs; no extraction, seed, traversal or arm yet. E-P06-009 (P06-T02): relation extraction on three tracks (read-back, noisy text, labelled oracle diagnostic) and graph quality metrics; pilot role development measurement with 0 false positives and representable recall 1.000, strict recall 0.831 limited by the identity policy; no seed, traversal or arm yet. E-P06-011 (P06-T04): G1 bounded BFS and G2 damped best paths over the eligible graph with global unique and repeated-work budgets, named truncation flags, byte-identical results for a reader across worlds that differ only by a denied private bridge, and recovery of the derived pilot chains from a correct seed; no PPR, heat kernel, arm or paired comparison yet. E-P06-020 (P06-T11): the graph arms are declared and the graph capability is reported `DISABLED_NOT_RETAINED` with the T10 verdict as its reason through the installed CLI, a required projection outage is unavailable rather than absent, graph arms are refused by name with or without credentials, and the status needs READ; no graph recall path is enabled, so no graph-on envelope is proven.

## G-DIFFUSION — PPR heat and associative completion

- **State:** NOT_RUN.
- **Owner phases:** P06.
- **Owning atomic tasks:** P06-T05, P06-T06, P06-T07, P06-T12.
- **Positive / completion contract:** Hand graph dense/numerical oracles verify restart transpose dangling mass residual global unique/repeated work/cancel; same-seed ablations.
- **Negative / falsification control:** Budget-truncated/nonconverged results flagged; unsupported recurrent arm not fake attractor; extra topology/seeds not diffusion credit.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** NOT_RUN; exact command/artifact/reader and scope receipt required. E-P06-012 (P06-T05): G3 seeded PPR matches an exact rational oracle on line, cycle, diamond, dangling, hub, multi-seed and weighted graphs, with residual, error bound, mass and truncation metadata, global node, edge and whole-iteration transition budgets, byte-identical results for a reader across worlds that differ only by a denied private bridge, and activation of the derived pilot chains from the root; no recurrent arm, arm or paired comparison yet, so the gate stays NOT_RUN. E-P06-013 (P06-T06): G4 heat kernel as a Poisson series with a true tail bound and an in-module exact exponential (at most 64 nodes) checked against an independent rational oracle, on the same admitted subgraph, dangling rule and budgets as G3, with `TAIL_NOT_MET` and cut-mass accounting; the real M4 private-source control for G1 to G4 (byte-identical for a denied principal, denied seeding equals unknown seeding); no recurrent arm, arm or paired comparison yet. E-P06-016 (P06-T07): the arm ledger G0 to G7 declares status, seed channels and walk per arm with one walk dispatch shared with the pilot runner; G5 (dense-only seed) and G6 (exact-only seed) run the G3 PPR, G7 is `FEATURE_NOT_SUPPORTED` with no recurrent module, and a missing local model raises instead of changing a channel; no G5 or G6 measurement yet, so the gate stays NOT_RUN.

## G-CDZ — Address decoder and hybrid fidelity

- **State:** PARTIAL.
- **Owner phases:** P07.
- **Owning atomic tasks:** P07-T01, P07-T02, P07-T03, P07-T04.
- **Positive / completion contract:** CDZ-A exact control versus eligible B/C with explicit shapes fixed-ID fidelity and downstream benefit/cost/OOD.
- **Negative / falsification control:** Wrong entity/time/quantity/source and hallucinated facet errors retained even when canonical fallback corrects answer; no decode-as-truth.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** PARTIAL; exact command/artifact/reader and scope receipt required. E-P07-001 and E-P07-002 (P07-T01 to T04, development-exploratory): CDZ-A exact stored-facet reader with `EXACT`/`STALE`/`UNAVAILABLE` states, a decoder with its own checkpoint, input shape and eligibility disposition, proposal fusion with canonical source resolution (0 fabricated), fixed-ID fidelity with identity distortion, hubs and mean/shuffled controls, then downstream slot recall with an oracle ceiling. Outcome `CDZ_A_RETAINED_NO_BENEFIT` (+0.037 [-0.151, 0.224] against +0.05 with a lower end above 0); one training seed, tune role used a second time, pooled-scope stress test; not confirmatory.

## G-SALIENCE — Hypothetical and task priority controls

- **State:** PARTIAL.
- **Owner phases:** P07.
- **Owning atomic tasks:** P07-T05, P07-T06, P07-T07.
- **Positive / completion contract:** S0/S1/S2 same candidates/budgets; bounded inputs neutral/language/distractor and separate ranking/retention evaluation.
- **Negative / falsification control:** No measured neurotransmitter/diagnosis claim or authority/ACL/expiry override; increased storage not ranking gain.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** PARTIAL; exact command/artifact/reader and scope receipt required. E-P07-003 (P07-T05 to T07, development-exploratory): bounded S1 (missing state, no eligibility change) and S2 (six explicit fields, claimed consequence capped, unknown stays missing) over one matched eligible pool, ranking and retention reported separately, ineligible records never returned (0), neutral and excessive-priority bounds, frozen rule. Outcome `S0_RETAINED_NO_BENEFIT` for both arms (S1 -0.058, S2 +0.100 [-0.008, 0.208], Holm p 0.124); synthetic author-written fixture (R51); not confirmatory.

## G-CONSOLIDATION — Independent supports rare exceptions and invalidation

- **State:** PARTIAL.
- **Owner phases:** P08,P09.
- **Owning atomic tasks:** P08-T01, P08-T02, P08-T03, P08-T04, P08-T05, P08-T07.
- **Positive / completion contract:** C0-C3 eligibility, true source-dependence groups, typed denominators review lineage and rare-event replay; supports drill down.
- **Negative / falsification control:** Copied poison not corroboration correlation not causation exception lost or revoked aggregate still served fails.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** PARTIAL. E-P08-001 (P08, development-exploratory): source-dependence groups with copy control, typed denominators, review lineage, read-time invalidation, rare-event replay; copied poison by paraphrase is not detected (R52). P09 longitudinal consumer remains NOT_RUN.

## G-INTEGRATION — Real agent memory and next-turn consumer

- **State:** PARTIAL.
- **Owner phases:** P01,P09.
- **Owning atomic tasks:** P09-T01, P09-T02.
- **Positive / completion contract:** Installed facade write/reopen then actual new host request consumes bounded attributed context/gaps/handles under explicit scope.
- **Negative / falsification control:** Context not authority or implicit session restriction; old answer/source cannot substitute fresh required observation.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P01-003; P01 phase-local contracts/reader/control/installed proof and end review PASS. E-P09-001/E-P09-002: bounded attributed context and a continuity packet consumed by a new process through the installed command; scope and denial controls. The consumer is a command line host, not an agent system.

## G-TRANSFER — Source-compatible external memory tracks

- **State:** BLOCKED.
- **Owner phases:** P09.
- **Owning atomic tasks:** P09-T05, P09-T06, P09-T09.
- **Positive / completion contract:** Verify dataset availability/version/license and map reviewed history/action sources to canonical locators; retrieval/fixed-generator/native tracks separate.
- **Negative / falsification control:** Unavailable dataset explicit; public QA/synthetic score cannot prove long-horizon external validity or untested language generalization.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P09-001: no external dataset was fetched (network not authorized); `evidence/longitudinal_transfer.md` keeps the transfer claim open.

## G-QUANTIZATION — Compression and search quality resource frontier

- **State:** PASS.
- **Owner phases:** P10.
- **Owning atomic tasks:** P10-T01, P10-T02, P10-T03, P10-T04, P10-T05, P10-T07.
- **Positive / completion contract:** Float32 exact control versus fp16/int8/binary/PQ/residual real reload/update/footprint/cost and ANN-cross controls.
- **Negative / falsification control:** Different backbone codebook leakage hidden rescoring storage/cost and ternary-weight analogy cannot justify gains.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P10-001/E-P10-002: float32 control against fp16, int8, binary, product and residual codes with reload, update, bytes, time and an HNSW cross on templated synthetic text, one encoder, one machine. The gate covers the measurement, not adoption: no code is served (ADR-0038). Departures (E-P10-002): no sizing probe, no rebuild time, neighbour lists not persisted, product fit/index overlap checked by exact bytes only.

## G-OPS — Operational coherence recovery and fault envelope

- **State:** PARTIAL.
- **Owner phases:** P11,P12.
- **Owning atomic tasks:** P11-T01, P11-T05, P11-T07, P11-T08, P11-T10, P11-T11, P11-T13, P11-T14, P12-T06.
- **Positive / completion contract:** Approved real isolated backend delivery/fence/retry/readback/shadow/backup/restore/shutdown with measured convergence/purge/RPO/RTO.
- **Negative / falsification control:** Pre-existing meaningful state never destructively tested without backup/authority; lost data not regenerated silently; no unmeasured durability/SLO.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P11-001: SQLite writer and reader behaviour, copy-upgrade rehearsal, restore with later restrictions and a kill drill, load cells on one machine. No external backend, delivery, shadow switch, purge or replica; convergence and purge windows unmeasured. E-P12-001: kill, no-space and damaged-file faults; orphan blob open (R24); no delivery, network or power-loss faults.

## G-SECURITY — Actual trust boundaries and poisoned memory

- **State:** PARTIAL.
- **Owner phases:** P01,P03,P06,P08,P12.
- **Owning atomic tasks:** P12-T01, P12-T02, P12-T04, P12-T08, P12-T09, P06-T16.
- **Positive / completion contract:** Positive legitimate path plus injected/forged/malformed/resource/telemetry/private-history controls through actual host and source readers.
- **Negative / falsification control:** Canary absence checked not just redaction marker; poison repetition/model agreement cannot promote authority; zero observed not zero risk.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** E-P06-003 (P06-T16): label-scoped per-object eligibility, deny overrides, fail-closed derived objects and byte-identity of reader responses across worlds differing only in a denied source are proven for recall and read; graph traversal, seeds, counts and paths are not yet built. E-P12-001: attacks through the engine and `norn`; failed controls: a writer declares its own text observed, reworded copies count as independent, refused attempts leave no record (R52, R63). Not PASS while those stand. E-P12-002: declared observation, reposts, silent refusals and upgrade-on-open are now controlled; reworded copies still count (R52) and P12-T02 is deferred (ADR-0041). Not PASS.

## G-CONFIRMATORY — Sealed fair study and qualified conclusions

- **State:** NOT_RUN.
- **Owner phases:** P13.
- **Owning atomic tasks:** P13-T01, P13-T02, P13-T03, P13-T04, P13-T05, P13-T06, P13-T07.
- **Positive / completion contract:** Owner-sealed pilot-derived endpoints/margins/power code/data/model/resource/custody manifest; full paired failures and predeclared statistics/costs.
- **Negative / falsification control:** Post-result thresholds dropped arms hidden fallback test peeking dirty/mismatched seal or unsupported claim invalidates confirmation.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** NOT_RUN; exact command/artifact/reader and scope receipt required.

## G-RESEARCH — Controlled measurement and honest inference

- **State:** PARTIAL.
- **Owner phases:** P02-P13.
- **Owning atomic tasks:** P02-T03, P02-T05, P02-T08, P02-T09, P02-T10, P02-T11, P03-T11, P04-T08, P05-T09, P06-T10, P07-T08, P08-T08, P09-T07, P09-T10, P09-T11, P09-T12, P09-T13, P06-T21, P06-T20.
- **Positive / completion contract:** Paired published inputs, source/model/budget/clock manifests, hand-calculated and perfect/empty/shuffled scorer controls, observed retrieval stages, full attempt/failure accounting, family-cluster uncertainty and pilot-frozen decision criteria. Actual report reopens exact raw artifacts and declares inference scope.
- **Negative / falsification control:** Dropped errors, hidden label access, unequal resources, unobserved-stage metrics, model/coordinator labels called independent human truth, test tuning and post-result changed thresholds invalidate the affected claim. Null and unsupported outcomes remain visible.
- **Phase-local boundary:** P02 proves harness/scorer mechanics; later phases prove specific mechanism experiments. Neither establishes P13 locked superiority. Whole-gate PASS requires declared multi-phase scope and evidence, not a successful control alone.
- **Evidence:** E-P02-003/E-P03-003/E-P04-005; P04 final4,140conditions/all14categories/disjoint development roles, conditional/cue/capacity/resource tables and exploratory14-cluster seed-aware uncertainty read back. Outcome INCONCLUSIVE, matched singles erase decomposition-specific gain. Unaudited/reused synthetic instances, tiny cue strata, no practical margin/power, locked/external confirmation or general entailment. Later phase owners remain NOT_RUN; this cross-phase gate stays PARTIAL. E-P06-007 (P06-T20): attested development run of R0 to R3 on public-v2 (pilot role, 768 pairs); M1 to M5 FLOOR, M6 CEILING, so the conventional arms do not discriminate and leave the headroom to graph arms; not confirmatory. E-P06-014 (P06-T21): preregistered endpoints hashed into the manifest before the run, attested pilot of G0 to G4 (1,344 rows, G0 equals the attested R2 on 192 of 192 queries), cluster-bootstrap contrasts, endpoint variance and power from the pilot, margins approved by the owner and frozen in code with a verdict function; pilot G3 minus G0 +0.113 [0.037, 0.212] with false association +0.107 [0.018, 0.214], label `BENEFIT_BUT_REGRESSION_NOT_EXCLUDED`; exploratory, no benefit claim. E-P06-019 (P06-T10): attested tune-role run of G0 to G6 (6,144 rows, G0 candidate sources equal a live R2 query on 384 of 384, probe-based wall cap, labelled R47 collapse diagnostic, oracle and read-back controls reported as unequal controls), primary-pool G3 minus G0 +0.044 [0.013, 0.075] and G5 minus G0 +0.050 [0.019, 0.088] against the frozen +0.10, false association not excluded, privacy 0 incidents in 80 distinct private queries, verdict `G0_RETAINED_NO_BENEFIT`; exploratory, no benefit claim, evaluation role not read.

## G-REPRODUCIBLE — Clean consumer and complete final evidence

- **State:** NOT_RUN.
- **Owner phases:** P13.
- **Owning atomic tasks:** P13-T08, P13-T09.
- **Positive / completion contract:** Fresh approved package/install/source/backup/projection/report reproduction plus full requirement and independent review audit.
- **Negative / falsification control:** Missing artifacts/provider/model cannot be silently substituted; seal-breaking retest recorded; unresolved material proof keeps outcome open.
- **Phase-local boundary:** Early producer checks do not prove later integration, longitudinal, multi-store or sealed efficacy consumers. Preserve PARTIAL until the whole declared contract is observed.
- **Evidence:** NOT_RUN; exact command/artifact/reader and scope receipt required.

## Owner setup and generative integration boundary

Existing `.venv/` and ignored `.env` do not close G-CONTRACT, G-INTEGRATION or any live-provider gate. Docs validation can use `.venv/Scripts/python.exe` now without credentials. Once an authorized feature uses generation, its real entry point must exercise Groq and one explicitly selected owner-permitted model through the actual downstream consumer; injected tests cover guards only. Provider/model identifiers and account availability are verified then, not inferred from key presence. The initial publication withheld Phase1; subsequent explicit P01/P02 mandates are recorded in ADR-0012/0014. P01 proof is E-P01-003; active P02 proof is E-P02-001. No provider was used.
