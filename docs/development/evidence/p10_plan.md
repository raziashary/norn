# P10 plan: vector compression against a frozen float32 control

Written and committed before any encoding or measurement. Mandate: ADR-0030. Entry: ADR-0036
(P09-T13 recorded); "stable retained geometry" means the pinned encoder T0 that ADR-0028 kept.
Design decision: ADR-0037. No network, no new dependency (faiss-cpu 1.15.1 and numpy are the
installed `retrieval` extra), no Groq call, nothing under any `evaluator` directory, no locked
data. A start adversary (Claude Haiku 5.5, high effort) reviewed a draft and raised 18 findings;
they are folded in below.

## Question

H10: do compressed vector codes keep enough of the pinned encoder's float32 retrieval geometry
for a storage win, once codebooks and any retained full vectors are counted?

## Data

- New deterministic fixture `benchmark/fixtures/compression_corpus.py` (no card names it):
  short statements in English, Indonesian and mixed text. Pools `fit` (codebooks, scales,
  centering) and `index` (searched) share no person, place, item **or sentence template**;
  overlap is counted and must be zero. Queries are cue sentences that each target one `index`
  statement. The pools are not study tiers and use no role of `partitions.py`.
- 10,000 fit vectors, 20,000 index vectors, 500 queries. Statements go through `dense.encode`
  with the passage prefix, cues with the query prefix; assets are checked with `assets.verified`
  under an explicit enable flag; `acquire` is never called. Each encode chunk has its own budget.
- A probe of 400 texts sets the wall cap (ceiling 6 hours) written to the receipt. If the cap
  would be exceeded the sizes shrink in proportion before any search result is seen.
- Recorded before any codec runs: duplicate rate and nearest-neighbour margin per pool.
- Templated text clusters more tightly than real writing. No claim about other corpora,
  encoders or scales.

## Arms

All exhaustive arms, float32 included, run in faiss with one thread after a warm-up, so timings
compare codes and not engines. Returned budget k = 10.

| Arm | Code | Note |
|---|---|---|
| float32 | 1,536 bytes | control |
| float16 | 768 bytes | passes the byte rule by construction |
| scalar int8 | 384 bytes, per-dimension range from `fit` | |
| binary sign | 48 bytes, threshold 0 | Hamming |
| binary centred | 48 bytes, threshold = `fit` mean | Hamming |
| PQ16x8, PQ48x8, PQ96x8 | 16, 48, 96 bytes; codebook 256 x 384 x 4 = 393,216 bytes | three seeds |
| RQ16x8 | 16 bytes; codebook 16 x 256 x 384 x 4 bytes | three seeds; not run if training exceeds the cap |

Rescoring is a separate axis: the top 100 of binary and PQ codes re-ranked in float32. It keeps
the float32 vectors, so it cannot pass the byte rule, and its extra candidate pool is controlled
by a random 100-candidate pool re-ranked the same way.

ANN cross (T05): HNSW (m=16, efConstruction=40) over float32, int8 and PQ48x8, built once,
reloaded once, searched with efSearch 16, 32, 64 and 128, beside the exhaustive search over the
same three.

## Measures

- Recall@10 and top-1 agreement against float32 exhaustive neighbours, counted over ties: a
  returned record is correct when its float32 score reaches the tenth best, and where an arm's
  own scores tie at rank 10 the expected value over random tie order is used. The share of
  queries with such a tie is reported.
- Target hit@10 (the statement the cue was written for), float32 beside each arm.
- Controls: a hand-computed toy case, float32 against itself (1.0), an empty result (0), and
  codes assigned to shuffled keys (near 10/20,000).
- Paired differences from float32 with a bootstrap over query templates.
- Bytes: the serialized index (codes, codebooks, headers) plus retained float32. The key map is
  the same for every arm and is listed apart. The JSON vector artifacts the serving projection
  writes are listed apart too, since that difference is serialization and not quantization.
- Train, build, add and rebuild time, process peak memory, search p50 and p95 over 500 single
  queries (25 tail samples, so p95 is rough and no p99 is given).

## Frozen decision rule

An exhaustive arm is **storage-eligible** when mean Recall@10 >= 0.98 and its bytes are at most
0.51 of float32. Among eligible arms, one is dominated when another has at least its recall and
no more bytes with search p50 within 25 percent. The report names the eligible, undominated arms.
None is adopted in P10 whatever the numbers: serving ranks the per-record artifacts of the
verified projection, and changing that is a projection contract change for the owner. Rescored
and ANN cells are reported and cannot become eligible.

## Owners and files

Reused: `dense.encode`, `assets.verified` and `fingerprint`, `exact.eligible`,
`projection.local.load`, `manifest.write_once` and `code_digest`, `telemetry.resources.memory`.

| Card | Source | Test | Proof |
|---|---|---|---|
| T01 | `embedding/quantization.py`, `benchmark/runs/compression.py` | `test_quantization_control.py` | same neighbours after reload; a changed model, vector, key list or k refuses the comparison; metric controls |
| T02 | `embedding/scalar.py` | `test_scalar_quantization.py` | fp16 and int8 reload and update; non-finite input refused |
| T03 | `embedding/binary.py` | `test_binary_quantization.py` | declared threshold, bit order, Hamming; per-dimension balance recorded |
| T04 | `embedding/product.py` | `test_product_quantization.py` | codebooks from `fit` only, overlap with `index` refused; reloaded codebook gives the same codes |
| T05 | `benchmark/runs/compression_ann.py` | `test_compression_ann.py` | the four-way cells with the same k |
| T06 | `embedding/quantization.py` | `test_compressed_updates.py` | see below |
| T07 | `evidence/compression.md`, ADR_LOG | `test_compression_report.py` | report checked against the receipt |

**T06.** The compressed index is derived on use from the verified dense projection of a small
synthetic store that the test writes through the Engine. It carries codec, codebook digest,
encoder fingerprint, dimension, dense manifest id and key digest, and opening it against a newer
snapshot, another codebook, model or dimension is refused. Denied records are left out before
ranking by restricting the search to the eligible keys, without a rebuild; the control is that
the response equals the one from a store that never held the record. No database table, capability
or published artifact is added, so `projection/local.py`, which the card lists, is not changed.

## Amendments after the run (9 December 2026)

Added after the numbers were seen. The arms and the decision rule did not change.

- **T06 design.** The sentence "denied records are left out before ranking ... without a rebuild" is
  not what was built. A denial or write refuses held codes until the projection is published and the
  codes derived again, because the projection owner refuses a moved state. A record list taken before
  the change is refused too.
- **Not done as written.** No 400-text probe (a fixed 7,200 s cap), pool statistics computed after the
  codec measurements, no separate rebuild time. An efSearch 2048 diagnostic was run beside the sweep and is not part of it.
