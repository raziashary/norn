# Norn

Norn is a research system for AI memory. It stores what happened with its source and its time,
answers with the evidence it used, and tests brain-inspired retrieval ideas against ordinary
search under the same rules.

## TL;DR

- Two similar messages stay two memories. A correction adds a record and keeps the old one.
- A local runtime with a command line works today on synthetic data: write, project, recall,
  correct, deny access, count with sources and back up. The command line calls no generative
  model.
- An answer carries a status, source spans with digests and the fields it could not support.
- Phases P03 to P07 tested binding, separation, graph activation, reconstruction and salience.
  None of them earned a place over the simpler method.
- P08 added counts over many reports, shown with their sources after a review. It is kept as a
  feature; no advantage over ordinary recall at an equal budget has been shown.
- Norn is not a production memory product.

How to read this page: sections 1 and 2 explain the idea, sections 3 to 6 show what the code does,
section 7 reports the research, and sections 8 to 10 cover limits, development and terms.

## 1. The problem

On Monday someone writes that Alex parked in ZoneA. On Tuesday, that Alex parked in ZoneC. On
Wednesday you ask where Alex parked yesterday.

A memory can fail here in several ways. An embedding may rate the two messages as the same
event. A novelty filter may drop the second one. A graph walk may drift to Monday through the
shared garage. A time parser may count "yesterday" from the moment of ingestion. The right
answer needs four things together: the identity of each episode, the query clock, retrieval from
a short cue, and a check of the evidence.

The wider goal is a memory that can tell similar events apart, recall from partial cues, keep
who said what and when, apply corrections without overwriting history, forget content on
request, and say so when the evidence is missing.

## 2. The vision

Neuroscience suggests mechanisms: memories spread over several brain systems, the hippocampus
separating similar episodes and completing partial ones, emotion weighting what is kept, and slow
consolidation beside fast storage. Norn treats each as an engineering hypothesis that has to beat
a simpler method. It makes no claim that the software works like a brain.

| Claim | Question |
|---|---|
| P1, binding | Do several functional views, bound into one query and memory space, retrieve the right evidence under interference at the same cost? |
| P2, association | Does a damped walk over a graph of facts and events find missing links that similarity search misses, without inventing associations? |
| P3, consolidation | Does slow, checked abstraction beside raw episodes improve long-term correctness under updates? |
| P4, optional biology | Do sparse separation, monoamine-style salience or reconstructive decoding add anything beyond simpler approximations? |

If hybrid retrieval with time metadata matches a mechanism on quality, risk and cost, that counts
against the mechanism for the tested workload. It says nothing about the biology.

## 3. What Norn stores

![Two similar messages become two events, each with its own source, atom and rebuildable views](docs/assets/memory-model.svg)

Norn keeps four kinds of object apart.

| Object | What it is |
|---|---|
| Event | One occurrence with its time, actors, scope and an immutable source reference |
| Atom | One assertion: subject, predicate, value and qualifiers, tied to an exact byte span |
| Relationship | A typed edge with its own source, such as `SUPERSEDES` or `CONTRADICTS` |
| Derived view | A search index, embedding, graph projection or score, rebuilt from the records |

Each atom records where its claim comes from: `DIRECT_OBSERVATION`, `USER_REPORTED`,
`DOCUMENT_ASSERTION`, `MODEL_INFERENCE`, `HYPOTHESIS`, `DERIVED_AGGREGATE` or `RETRACTED`.
Ranking, repetition and model agreement never move a claim up that list.

A reviewed count over several atoms is stored beside these records and served by its own reader.
Norn does not turn it into a new atom.

Time has separate axes: when the event happened, when a source observed it, when the registry
recorded it, and the period for which the assertion holds. A query states its evaluation time,
timezone and basis, so "as of last Tuesday" and "as we knew it last Tuesday" stay different
questions.

## 4. Architecture

![Writes go into a canonical store, projections are rebuilt from it, and reads pass two access checks](docs/assets/architecture.svg)

- **The canonical store owns truth.** A SQLite database and content-addressed source blobs hold
  records, a commit journal and an outbox. A write commits all of it or none of it.
- **Projections are disposable.** The lexical index, vectors and graph rebuild from the store,
  and each published snapshot declares which commit it covers.
- **The host supplies atoms.** Norn does not parse free text into facts. The caller gives each
  atom's span, and Norn rejects an atom whose subject or value is not inside that span.
- **The benchmark stands outside.** Hidden worlds, gold answers and evaluator labels live in
  `benchmark/`, which reaches the runtime through public adapters.

## 5. How a question is answered

![A question passes an access gate, retrieval, a second check and evidence assembly, then gets one of five statuses](docs/assets/read-path.svg)

Scope, access labels, denials and erasure apply before ranking and again before evidence leaves.
A denied record cannot act as a bridge in a graph walk, and counts and paths do not reveal it.

| Status | Meaning |
|---|---|
| `SUPPORTED` | Eligible evidence backs every requested field |
| `PARTIALLY_SUPPORTED` | Some fields are backed and others are unknown |
| `CONFLICT` | Eligible sources disagree |
| `NOT_ESTABLISHED` | The evidence supplied does not settle the question |
| `VERIFICATION_UNAVAILABLE` | Norn cannot check the evidence now |

The study measures both kinds of mistake: answering without support and refusing when support
exists. An answer never authorizes an action.

## 6. Capabilities

### Try it

You need Python 3.14 and the project environment in `.venv/`. The lexical path below needs no
model and no network. Save one event as `monday.json`:

```json
{
  "schema_version": 1,
  "delivery": "d-monday",
  "occurrence": "o-monday",
  "content": "Alex parked in ZoneA.",
  "event_time": {"kind": "EXACT", "start": "2026-10-19T09:00:00+00:00"},
  "observed_at": "2026-10-19T09:01:00+00:00",
  "atoms": [
    {
      "subject": "Alex",
      "predicate": "parked_in",
      "value": {"tag": "TEXT", "value": "ZoneA"},
      "start": 0,
      "end": 21,
      "epistemic": "USER_REPORTED",
      "qualifiers": {"scope": "parking"}
    }
  ]
}
```

Make `tuesday.json` the same way with `ZoneC`, 20 October and new `delivery` and `occurrence`
values. Then ask about Tuesday in `ask.json`:

```json
{
  "text": "Where did Alex park?",
  "arm": "R0",
  "subject": "Alex",
  "predicates": ["parked_in"],
  "requested_fields": ["parked_in"],
  "event_start": "2026-10-20T00:00:00+00:00",
  "event_end": "2026-10-21T00:00:00+00:00",
  "clock": {
    "evaluation_time": "2030-01-01T00:00:00+00:00",
    "timezone": "UTC",
    "basis": "VALID_TIME",
    "valid_at": "2026-10-20T09:00:00+00:00",
    "knowledge_at": "2030-01-01T00:00:00+00:00"
  }
}
```

```powershell
.venv/Scripts/norn.exe --store .norn/demo init
.venv/Scripts/norn.exe --store .norn/demo write --input monday.json
.venv/Scripts/norn.exe --store .norn/demo write --input tuesday.json
.venv/Scripts/norn.exe --store .norn/demo project
.venv/Scripts/norn.exe --store .norn/demo recall --input ask.json
```

The recall returns `SUPPORTED` with the evidence `Alex parked in ZoneC.`, its source digest and
byte span, origin `USER_REPORTED`, and `authorizes_action: false`. Without the date filter and
the requested field it returns `NOT_ESTABLISHED` with both events.

### Count with sources

Save `count.json` with the same `clock` object as `ask.json`:

```json
{
  "action": "propose",
  "scope": "parking",
  "predicate": "parked_in",
  "window_start": "2026-10-19T00:00:00+00:00",
  "window_end": "2026-10-21T00:00:00+00:00",
  "clock": {
    "evaluation_time": "2030-01-01T00:00:00+00:00",
    "timezone": "UTC",
    "basis": "VALID_TIME",
    "valid_at": "2026-10-20T09:00:00+00:00",
    "knowledge_at": "2030-01-01T00:00:00+00:00"
  }
}
```

```powershell
.venv/Scripts/norn.exe --store .norn/demo consolidate --input count.json
```

The reply holds a proposal id and `NOT_APPROVED`. Send the same command a request with
`"action": "review"`, that `proposal`, `"decision": "APPROVED"`, a `reason` without spaces and the
`clock`. A request with `"action": "show"` then returns one source for ZoneA, one for ZoneC, the
two supporting texts and the review. If you later retract a supporting atom, the same request
reads `STALE`.

### Commands

| Command | What it does |
|---|---|
| `capabilities` | Reports what this build supports and what it refuses |
| `init`, `write`, `read` | Create a store, append an event with atoms, read it as of a clock |
| `project` | Build and verify the search projections |
| `recall` | Answer with arm R0 to R3 from the last publication; says `STALE` when records or access rules are newer |
| `binding-project`, `binding-recall` | Opt-in learned binding variants (B0 to B4, S3, S4) |
| `continuity` | Pack attributed context for the next turn, and re-read it in a new process |
| `retract` | End an assertion for a stated period and reason |
| `consolidate` | Propose, review and show counts with sources; list stale ones |
| `grant`, `revoke`, `deny` | Manage access; a denial stops serving at once |
| `purge-status` | Show physical purge obligations |
| `purge` | Irreversibly erase what a denial names (values, aliases and, where nothing live needs them, files) from the store, after a backup |
| `upgrade` | Migrate a store from an older version; needs ADMIN |
| `security-ledger`, `restore`, `audit` | Export restrictions, restore a backup with them, show operator counts |
| `journal`, `backup` | Read the commit journal and copy the store |
| `graph-status`, `resolve-time` | Report the graph state and resolve "yesterday" against a clock |

A local explorer runs the same commands on a synthetic demo store: write and correct records, recall
with the index state and an as-of date, deny and purge a canary with a scan before and after, and read the
research outcomes. It needs no model, key or network. See [visualizer/README.md](visualizer/README.md).

### Retrieval arms

| Arm | Method | Needs local models |
|---|---|---|
| R0 | Exact lookup and BM25 | No |
| R1 | Exhaustive cosine over a pinned 384-dimensional encoder | Yes |
| R2 | Reciprocal rank fusion of R0 and R1 | Yes |
| R3 | R2 with a pinned reranker | Yes |

Dense and reranker paths need the `retrieval` extra, the pinned model files in an ignored model
root, and the `--enable-models` flag. A model that is present but not enabled does not run.

## 7. The research so far

![Each neuroscience idea maps to a test and a recorded result](docs/assets/research-map.svg)

All results come from small synthetic corpora. "Null" means the mechanism did not clear the margin
frozen for it, which is weaker than showing it cannot help.

| Phase | Tested | Result | Evidence |
|---|---|---|---|
| P03 | R0 to R3 | Complete evidence in 41 of 49 cases for R0 to R2 and 44 of 49 for R3; the interval for the gain includes zero | E-P03-003 |
| P04 | Functional views and shared binding | Inconclusive | E-P04-005 |
| P05 | Losses and separation codes | Held-out gain +0.095, interval 0.000 to 0.262: the pinned encoder stays | E-P05-004, ADR-0028 |
| P06 | Graph arms G0 to G7 | Best arms +0.044 and +0.050 against a +0.10 margin: graph disabled | E-P06-019, ADR-0031 |
| P07 | Decoding facets instead of storing them | +0.037, interval -0.151 to 0.224, against +0.05: stored facets stay | E-P07-001, ADR-0033 |
| P07 | Salience scoring | Monoamine proxy -0.058, task rules +0.100 with an interval that includes zero: no salience | E-P07-003, ADR-0033 |
| P08 | Counts with sources against counting recalled items | Exact on 0.80 of 100 families against 0.19, but the counter read up to 64 reports and recall 10; the two tie where 10 is enough. Wrong on all 20 with reworded copies. Kept behind review | E-P08-002, ADR-0035 |
| P08 | Model-written summaries (GPT OSS 120B) | 30 of 30 passed the checks and repeat the counts, errors included: off | E-P08-001 |
| P08 | A learned update from replayed reports | Passed its target, then failed the opposite question every time: not kept | E-P08-001 |
| P09 | Next-turn recall over 24 correction histories | Expected status and reason on 144 of 144 questions for R0 and R2, a ceiling the test inputs make easy; a latest-wins shortcut misses every historical question | E-P09-001 |
| P09 | Cross-language cues over eight reports | Own report first 4 of 8 (dense) and 3 of 8 (hybrid); Indonesian cues found no English report | E-P09-003 |
| P09 | A fixed generator (GPT OSS 120B) over the same evidence | 47 of 60; 12 wrong answers to unanswerable questions, consistent with the prompt asking for a zone code | E-P09-001 |
| P10 | Compressed vector codes against float32, 20,000 templated statements | Half-size floats kept 0.999 of the ten nearest and were slower here; smaller codes fitted on other sentences lost more: float32 stays | E-P10-001, ADR-0038 |
| P11 | Reads while writes arrive, 200 records, one laptop | Recall took seconds; with a writer every 0.2 s no read was answered. Restore reapplies the denials and revocations in an exported ledger; writes after the backup are lost | E-P11-001 |
| P12 | Attacks and faults through the engine and `norn` | Orders in sources grant nothing and no reader released a denied record. A writer can still declare its own text observed, reworded copies count as separate sources, and denied bytes stay on disk | E-P12-001 |
| After P12 | The owner's fixes: admin-only observations, sealed packets, refusal log, explicit upgrade and purge, reads under a writer, faster recall | Recall of 200 records 4.8 s to 0.70 s in one scratch measurement on one laptop. Reworded copies still count and backups keep purged content | E-P12-002 |

What comes next:

| Phase | Subject |
|---|---|
| P09 | The rest of next-turn transfer: external datasets and comparators, blocked on network access and dependency decisions |
| P11 | The rest of operations: external stores, delivery workers, rebuild switching and purge, each needing an owner decision |
| P12 | Owner decisions on declared origin, source independence and request admission |
| P13 | Sealed confirmation on unseen data, which needs a separate owner decision |

[PROGRESS](docs/development/PROGRESS.md) owns the current status.

## 8. Rules and limits

The blueprint sets ten invariants. Code and reviews are held to them.

| Id | Invariant |
|---|---|
| I1 | Retrieval cannot change original evidence; corrections are new records |
| I2 | Similarity, graph activation and salience never grant truth, identity or permission |
| I3 | Every event, atom, edge, embedding version and span has its own resolvable id |
| I4 | A query may count access and never rewrites a source assertion |
| I5 | Indexes, graphs and caches rebuild from the canonical log |
| I6 | Access applies before search and traversal, and leaks nothing through counts or paths |
| I7 | An answer declares the snapshot it read |
| I8 | Depth, nodes, time, tokens, retries and queues have explicit bounds |
| I9 | Both unsupported answers and needless refusals are measured |
| I10 | Added complexity needs an ablation and a benefit for its cost |

What Norn does not do today:

- It has no free-text fact extractor and no answer generator.
- A count merges identical texts and reposts declared through the Python API. A reworded copy
  counts as a new source.
- Denial blocks serving at once. Physical purge is recorded as pending and not performed.
- It runs locally on one machine. No server, sharding or replication exists.
- The graph is built and disabled, and the `graph` capability says so.
- Zero observed failures on synthetic cases do not show zero risk.

## 9. Development

| Path | Contents |
|---|---|
| `src/norn/canonical` | Schema, registry, sources, corrections, snapshots |
| `src/norn/governance` | Access, per-object eligibility, deletion |
| `src/norn/retrieval`, `projection` | Exact, BM25, dense, fusion, evidence assembly, projections |
| `src/norn/consolidation` | Source grouping, counts, review, invalidation |
| `src/norn/graph` | Typed adjacency, seeds, BFS, paths, PageRank, heat kernel |
| `src/norn/embedding`, `features` | Binding, training, decoder, salience features |
| `src/norn/integration`, `cli.py` | The engine facade and the command line |
| `benchmark/` | Fixtures, arms, metrics, statistics and attested runs |
| `visualizer/` | A local explorer over a synthetic store, and the script that records its demo video |
| `tests/` | Tests, including controls built to fail |
| `docs/` | Blueprint, plan, decisions, evidence and progress |

```powershell
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m mypy
.venv/Scripts/python.exe docs/development/check_docs.py
```

The full suite takes over 20 minutes on a laptop CPU. `norn-benchmark` runs the studies, and
large outputs and models stay in the ignored `.norn/` folder.

Working rules: data is synthetic until the owner approves otherwise. Generative inference runs
only through Groq with a named model in a task that authorizes it, and credentials stay in an
ignored `.env`. Each task closes with positive and negative controls and an evidence record.
Material choices go to the decision log with the owner's answer. [AGENTS.md](AGENTS.md) has the
full workflow.

## 10. Terms

| Term | Meaning |
|---|---|
| Arm | One method under comparison, given the same inputs and budgets as the others |
| BM25 | A standard keyword ranking function |
| CDZ | Convergence-divergence zone: Damasio's idea of binding points that rebuild a memory |
| Salience | A score for how much an event should be prioritized |
| Consolidation | Summarising many episodes while keeping each one |
| Projection | A search structure derived from the records and safe to delete |
| Frozen margin | The smallest gain that counts, fixed before anyone sees results |
| ADR | A decision record in the decision log |

## Open questions

| Question | Where it is tracked |
|---|---|
| Do any of the nulls change on larger or non-synthetic corpora? | [Risks](docs/development/RISKS_AND_OPEN_QUESTIONS.md), P13 |
| Can erasure be shown for weights trained on stored data? | Unproven; P08 trained on synthetic data only and kept no weights in use |
| Do reviewed counts help on reports nobody wrote for the test? | A later study with external reports, [risk R52](docs/development/RISKS_AND_OPEN_QUESTIONS.md) |

## Sources

- [Research blueprint](docs/vision/subcortical_memory_blueprint.md): claims, ontology, invariants.
- [Master development plan](docs/development/MASTER_DEV_PLAN.md): design and task register.
- [Progress](docs/development/PROGRESS.md), [evidence log](docs/development/EVIDENCE_LOG.md) and
  [decision log](docs/development/ADR_LOG.md): status, commands, results and decisions.
- [Documentation index](docs/README.md): everything else.
