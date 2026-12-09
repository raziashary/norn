# Norn project map

Updated 12 November 2026 (Asia/Bangkok). P01–P04 are implemented and verified locally; final P04 proof is E-P04-005 with scientific outcome INCONCLUSIVE, re-measured in E-FIX-002. P04 adds source-backed views, trained frozen-E5 binding (revision v2 after the B4 fix), schema4 and opt-in public consumers; the pre-P05 cleanup adds schema5 (`005_indexes_support_time.sql`), lexical tokenizer v2, `embedding/controls.py` (operator model checks, split from `baseline.py`) and `benchmark/runs/seal.py` (external run attestation). P05 (12 November 2026) adds `benchmark/runs/seal.py` heldout/factorial attestation layouts and `embedding/{losses,diagnostics,separation}.py`, `benchmark/metrics/identity.py` (the single identity-metric owner) and the P05 runners `benchmark/runs/{loss_factorial,loss_diagnostics,loss_heldout,separation,partial_cues,toy_support,toy_cues}.py`, all offline/local and recorded in E-P05-001 to E-P05-007; P06+ remain proposals; current scoped main publication is approved in ADR-0023.

## Actual repository

```text
AGENTS.md                                # single project workflow; user-authorized
.gitignore                               # owner exclusion rules, committed unchanged
.env                                     # ignored owner credential file; never committed
.venv/                                   # ignored existing uv CPython3.14.7 environment
docs/
  README.md
  vision/subcortical_memory_blueprint.md   # authoritative research intent, unchanged
  development/
    README.md                            # navigation and document roles
    MASTER_DEV_PLAN.md                   # technical design and atomic tasks
    GOAL.md, PROGRESS.md, READINESS_MATRIX.md
    PROJECT_MEMORY.md, PROJECT_MAP.md
    ADR_LOG.md, RISKS_AND_OPEN_QUESTIONS.md
    TESTING_GATES.md, REQUIREMENTS_TRACEABILITY.md
    RESEARCH_PROTOCOL.md, PROJECT_LEARNING.md, EVIDENCE_LOG.md
    check_docs.py                        # actual documentation checker
visualizer/                              # local explorer over a synthetic store (stdlib server, plain web files); calls norn.cli.execute; not part of src or the suite
  demo/                                  # records and renders docs/media/norn-demo.mp4 (the mp4 and gif stay ignored)
```

Actual runtime includes pyproject.toml, uv.lock, src/norn/{contracts,canonical,governance,extraction,integration}, src/norn/integration/engine.py (the in-process facade over every owner below), src/norn/governance/deletion.py, src/norn/retrieval/{ann,binding}.py, src/norn/telemetry/resources.py, benchmark/adapters/{r7,r8,binding_arms}.py, benchmark/runs/{binding,binding_report,cli}.py, src/norn/cli.py and tests/test_*.py. canonical/schema.sql is schema1; 002_governance.sql is additive schema2 lineage. P03 adds 003_projection.sql, embedding/{assets,baseline}, retrieval/{contracts,exact,lexical,dense,fusion,rerank,resolve,assembly,service}, projection/local, canonical/snapshots and telemetry/query. These paths have source, reopened and installed-consumer proof in E-P03-003; cross-phase obligations remain open. Explicit local CPU model smoke passes; no foreign checkout import, provider or network service exists. P02 adds benchmark/{fixtures,adapters,metrics,statistics,runs}, with hidden world/gold, strict publication, control adapters, immutable ledger, scorer and CLI. Audit pack/judgments live in development/evidence; ignored models/run artifacts live in .norn/. P04 adds canonical/004_binding.sql and the source owners described below. See E-P01-003/E-P02-003/E-P03-003/E-P04-005 for proof scope. P06 adds canonical/006_graph.sql (schema 6), governance/eligibility.py, and src/norn/graph/{contracts,adjacency}.py (the governed edge writer and the principal's eligible typed graph, E-P06-008), src/norn/extraction/relations.py (REQUIRES and speculative HYPOTHESIZES_CAUSE edges read back from stored sources through the governed writer, E-P06-009), benchmark/metrics/graph_quality.py and benchmark/runs/graph_extraction.py (relation precision and recall against the hidden gold graph), src/norn/graph/seeds.py and src/norn/retrieval/seed_channels.py (the eligible, entity-anchored, sum-one seed of a query, E-P06-010), src/norn/graph/{bfs,paths}.py (G1 bounded BFS and G2 damped best paths over the eligible graph with global budgets and named truncation flags, E-P06-011), src/norn/graph/ppr.py (G3 seeded personalised PageRank with a restart-to-seed dangling rule, global budgets, residual, error bound and mass metadata, E-P06-012), src/norn/graph/heat.py (G4 heat kernel: Poisson series with a true tail bound and an exact exponential control over G3's admitted subgraph, E-P06-013), benchmark/runs/graph_pilot.py (G0 to G4 pilot runner, reload and report, frozen P06 margins and verdict, E-P06-014), benchmark/adapters/graph_arms.py (G0 to G7 arm ledger and the shared walk dispatch, G7 disabled, E-P06-016), src/norn/graph/explain.py (checked path provenance for released graph evidence, E-P06-017; optional checkpoint added in E-P06-018), benchmark/runs/graph.py (G0 to G6 tune-role runner, R47 collapse, probe-based cap, validation and report, E-P06-019), src/norn/graph/retention.py (the product's graph arm vocabulary and disabled `graph` capability, the `graph-status` command and arm resolution in `recall`, E-P06-020).

## Module ownership map (P01–P04 actual; later phases proposed)

| Module | Responsibility and owner boundary | Producer / consumer | Phase |
|---|---|---|---|
| contracts | identity, tagged values, clocks, evidence, budgets, snapshots | host/canonical → all owners | P01 |
| canonical | source bytes, registry, identity, schema, append-only controls, local outbox | authorized writes → source/recall/projection readers | P01/P03/P04 |
| governance | current permissions, temporal basis, sufficiency, denial/purge | host/registry → every search/traversal/return | P01/P03/P04/P11/P12 |
| extraction | source-anchored atoms, uncertainty (typed relation edges are written by relations.py, P06-T02) | immutable source → registry/graph | P01/P06 |
| retrieval | exact/lexical/dense/ANN/fusion/rerank/source recovery | cue + eligible snapshot → cited memory candidates | P03 |
| embedding | pinned local encoder/reranker assets, explicit CPU worker lifecycle and inference | eligible sources/cues → normalized vectors/raw rerank scores | P03/P04 actual |
| features and later embedding research | multiple views, query/memory binding, objectives, checkpoint lineage | canonical episode → versioned derived code | P04 verified; P05 built (T0 retained, learned heads not adopted, ADR-0028); P07 built (modules `embedding/{cdz,decoder}.py`, `retrieval/reconstruction.py`, `features/{monoamine,task_salience}.py` live in `src/norn` but only the benchmarks call them; CDZ-A and S0 retained, ADR-0033; on no recall path); P10 codecs `embedding/{quantization,scalar,binary,product}.py` are offline only, float32 retained (ADR-0038) |
| operations | backend list, upgrade rehearsal, restore with later restrictions (`projection/{contracts,restore}.py`, `canonical/migrate.py`) | backup + security ledger → new store | P11 (`security-ledger`, `restore` commands); external stores absent |
| security envelope | namespace audit counts (`telemetry/audit.py`, `norn audit`), attack and fault fixtures and the boundary inventory (`benchmark/failure_injection/`) | tests → public engine and `norn` | P12 (E-P12-001) |
| graph | grounded seeds, typed adjacency, bounded BFS/path/PPR/heat, source-checked path explanation, retention state (`retention.py`: graph disabled, G0 served as R2; recurrent G7 unsupported) | permitted canonical refs → candidate/path diagnostics | P06 |
| consolidation | source independence, aggregates, summary proposals, review/invalidation | eligible episodes → reviewed counts with sources (tables from schema 7), served by their own reader (no canonical atom); `learned.py` is off and not retained | P08 built (`consolidate` command; ADR-0034, ADR-0035) |
| integration | memory facade, bounded agent context (`context.py`) and next-turn packet (`continuity.py`) | authenticated host → next-turn cited context | P01/P04/P09 actual |
| projection | local readiness then external workers/manifests/rebuild/purge/restore | canonical log/outbox → coherent derived indexes | P03/P04 actual; P11 planned |
| telemetry | redacted stage/resource/failure traces | actual owners → operator/evaluator | P03 onward |
| benchmark (separate) | P02 actual typed synthetic fixtures/publication/common control contracts/immutable ledger/scorers/statistics/CLI; later scientific and sealed runners planned | public capture boundary → trusted controls → immutable ledger → reopened evaluator; hidden gold only scorer/oracle diagnostic | P02/P03/P04/P05 actual; P06–P13 planned |

## Dependencies and flows — implemented core and planned extensions

```mermaid
flowchart LR
    HOST[Authenticated host] --> CONTRACT[Contracts and governance]
    CONTRACT --> CANON[Canonical events atoms sources]
    CANON --> JOURNAL[Local outbox and snapshots]
    JOURNAL --> DERIVE[Views vectors graph projections]
    CONTRACT --> READ[Recall orchestrator]
    DERIVE --> READ
    CANON --> VERIFY[Canonical evidence recovery]
    READ --> VERIFY
    VERIFY --> CTX[Cited context and qualified status]
    CTX --> HOST
    CANON --> SLOW[Authorized consolidation proposals]
    SLOW --> CANON
    PUB[Published fixture corpus] --> ARM[Independent adapter]
    ARM --> READ
    ARM --> SCORE[Evaluator]
    GOLD[Hidden labels and evidence sets] --> SCORE
```

No runtime edge points to hidden labels. Data flows preserve event→atom→source identity and per-projection version. The actual local facade is in-process; graph/consolidation extensions in this diagram remain planned; P04 views/binding and their final study/installed consumers are verified in E-P04-005. The mainline design is in-process first; HTTP/MCP/UI is not an accepted interface or port assignment. See MDP [architecture](MASTER_DEV_PLAN.md#architecture), [schema](MASTER_DEV_PLAN.md#canonical-schema), [algorithms](MASTER_DEV_PLAN.md#graph-algorithms) and [operations](MASTER_DEV_PLAN.md#operations) for the owning design.

P04 actual source: features context/semantic/action/S0/views; embedding numerical/fusion/training/checkpoint/attention/cue owners; additive004_binding.sql/schema4; projection/retrieval binding; opt-in Engine/CLI binding-project/binding-recall. Final158-test,4,140-condition,105-file installed/all7-arm source/correction/stale/revoke/deny and native/guard proof passes; sole source/artifact review resolved (E-P04-005). Canonical identity/security/evidence assembly remains shared with R0–R3. Global checkpoint and per-store copied checkpoint/feature CAS have explicit pending-denial selectors; shared bytes are not implicitly erased.

## Verification map

Documentation entry point: `.venv/Scripts/python.exe docs/development/check_docs.py`, plus its self-tests. P01/P02 tests and CLIs are real and bound in README Local foundation/Synthetic benchmark harness. P03 retrieval/model/projection paths are verified:131 tests, installed80-file parity and actual recall/native controls,540 paired development observations and444 ANN measurements (E-P03-003). Scientific outcome remains INCONCLUSIVE. P04 paths are implemented with158 passing tests,105 installed matching files and all7 installed CLI source/correction/revocation/denial consumers; final0034140-condition study and all seven installed/readback/guard/native proof stages pass; sole end review resolved. Scientific outcome INCONCLUSIVE, no gain beyond matched single adapters; known cache-label annotation defect is disclosed in R15 and the binding evidence. P05 paths are implemented (E-P05-001 to E-P05-008); P06+ paths remain planned. [TESTING_GATES](TESTING_GATES.md) distinguishes early phase-local checks from later multi-store and research proof. No code map or planned diagram establishes runtime readiness.
