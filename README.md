# Norn

Norn is a research system for AI memory. It asks one question: do functional views over one
canonical experience, aligned query-memory binding, bounded graph activation and evidence-governed
consolidation recall the right episode or fact more often than a strong conventional retriever,
when every claim stays traceable to source evidence?

It is built to find out, not to prove a hypothesis. A null result is a valid outcome, and a simpler
winner (exact lookup, BM25 plus dense retrieval) is recorded as such. Nothing here is a production
memory product, and no efficacy claim exists beyond the scoped evidence in the log.

## How it works

- **Canonical records own truth.** Sources, events, atoms, entities and typed edges are stored with
  provenance, time (event, valid and knowledge time), scope and an epistemic origin. Vectors, graphs,
  caches and summaries are derived views that can be rebuilt with lineage.
- **Access is checked before ranking.** Tenant, scope, per-object labels, tombstones and erasure apply
  before candidate ranking and graph traversal, and again before evidence is returned. A denied node
  cannot become a bridge, and counts, paths and context cannot reveal it.
- **Similarity is not truth.** Embedding similarity, graph activation, salience, frequency and model
  agreement never grant truth, approval or access. A hypothesis stays a hypothesis.
- **Every arm is compared on the same terms.** The conventional baseline (R0 to R3), learned
  binding (P04, P05) and the graph arms (G0 to G7, P06) share inputs, token budgets, packaging and
  evidence rules, with hidden gold kept away from the runtime.

## Where the work stands

The status owner is [docs/development/PROGRESS.md](docs/development/PROGRESS.md); this is a snapshot.

| Phase | Subject | State |
|---|---|---|
| P00 to P02 | Documentation suite, local canonical runtime, synthetic benchmark harness | Done |
| P03 | Conventional retrieval baselines R0 to R3 | Done, outcome inconclusive |
| P04 | Functional views and shared binding | Done, outcome inconclusive |
| P05 | Loss and separation frontier | Done, held-out null, conventional baseline retained |
| P06 | Typed graph activation (G0 to G7) | Done, outcome null: G0 retained, graph disabled |
| P07 to P13 | CDZ and salience, consolidation, next-turn transfer, quantization, operations, privacy envelope, sealed confirmation | Planned |

P06 stage M1 built the graph substrate (per-object ACL, identity policy, typed graph, relation
extraction, seeds, BFS, damped paths, PPR, heat kernel) and ran an exploratory pilot of G0 to G4 on 20
clusters. Seeded PPR raised complete-evidence recall by 0.113 over the conventional arm but also raised
false associations, so under the frozen margins the verdict is "benefit, regression not excluded".
That is a development result, not a benefit claim. Stage M2 declares G5 to G7, adds source-checked
path provenance and runs the paired tune-role ablations. On the tune role no arm cleared the frozen +0.10 benefit margin (G3 +0.044, G5 +0.050 over G0), so the frozen verdict is `G0_RETAINED_NO_BENEFIT`: the conventional recall stays and the graph ships disabled and truthful (`norn capabilities` and `norn graph-status` say so). It is a null on small synthetic corpora, not a refutation.

## Repository layout

| Path | Contents |
|---|---|
| `src/norn/` | The runtime: `canonical` (schema, registry, sources, corrections), `governance` (access, per-object eligibility, deletion), `retrieval` (exact, BM25, dense, fusion, evidence assembly, seed channels), `graph` (typed adjacency, seeds, BFS, paths, PPR, heat), `extraction`, `embedding` (binding, training, checkpoints), `projection`, `integration` (the `Engine` facade), `contracts`, `telemetry`, `cli.py` |
| `benchmark/` | The evaluation side, kept apart from the runtime: `fixtures` (hidden world, public-v1 and public-v2 multi-hop cases, noisy renderings), `adapters` (R0 to R3, binding and graph arm ledgers), `metrics`, `statistics`, `runs` (attested, ledgered runs and the pilot) |
| `tests/` | The test suite, including mutation-style controls that are made to fail |
| `docs/vision/` | The research blueprint: hypotheses, invariants I1 to I10, scope |
| `docs/development/` | The plan, decisions, evidence and progress (see below) |
| `AGENTS.md` | Project workflow, evidence rules, reviewer and live-resource boundaries |

## Working with it

Python 3.14 with an existing [uv](https://docs.astral.sh/uv/) environment in `.venv/`. Reuse it; do not
recreate it. Optional retrieval dependencies (numpy, onnxruntime, faiss, tokenizers) and the pinned local
models are needed only for the dense and reranker paths and live in an ignored model root (`.norn/models`).

```powershell
.venv/Scripts/python.exe -m pytest -q            # full suite, about 23 minutes
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check benchmark src tests
.venv/Scripts/python.exe -m mypy                 # strict
.venv/Scripts/python.exe docs/development/check_docs.py
```

Two console scripts are installed: `norn` (the local memory CLI: `init`, `write`, `read`, `recall`,
`binding-recall`, `project`, `journal`, `deny`, `retract`, `backup` and more) and `norn-benchmark`
(`run-controls`, `validate`, the run and report commands for each study). Large run outputs and models
stay under the ignored `.norn/` folder.

## Rules the work follows

- **No unauthorized live calls.** Generative inference, when a task authorizes it, goes through Groq
  with an explicitly named model, never an implicit default. Credentials live only in the ignored `.env`
  and are never printed, committed or handed to reviewers. Ordinary tests and runs are credential-free.
- **Synthetic data only** until the owner authorizes otherwise; hidden gold and evaluator labels never
  reach the runtime or the arms.
- **Evidence before claims.** Each task closes with positive and negative controls, a real consumer
  smoke, stack validation and an evidence record. Failures, unsupported cases and null results are kept.
- **Owner decisions are recorded.** Material choices are logged with their options and the owner's
  answer in the ADR log; a proposed or empty answer is not approval.

## Documentation map

- [docs/README.md](docs/README.md): index of all documents.
- [docs/vision/subcortical_memory_blueprint.md](docs/vision/subcortical_memory_blueprint.md): the research
  blueprint.
- [docs/development/MASTER_DEV_PLAN.md](docs/development/MASTER_DEV_PLAN.md): the detailed design and the
  atomic task register.
- [docs/development/PROGRESS.md](docs/development/PROGRESS.md): current status and the next steps.
- [docs/development/EVIDENCE_LOG.md](docs/development/EVIDENCE_LOG.md): exact commands, results and
  review receipts behind every completion claim.
- [docs/development/ADR_LOG.md](docs/development/ADR_LOG.md): decisions and owner answers.
