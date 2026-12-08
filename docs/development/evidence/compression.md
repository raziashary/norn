# P10: compressed vector codes against float32

Development study, 9 December 2026. Plan and decision rule: `p10_plan.md`, committed as `e0f86c2` before any vector
was encoded (ADR-0037). Raw results: `p10_compression.json`, `p10_ann.json`. Evidence: E-P10-001.

## Setup

20,000 indexed statements, 500 cue queries (125 per sentence frame), codebooks and ranges fitted on 10,000 other
statements that share no person, place, item or sentence frame with the indexed ones. Pinned
`multilingual-e5-small`, 384 dimensions, one machine with 4 logical CPUs, faiss 1.15.1, one search thread.

Controls: float32 against itself 1.000 (true by construction), float32 scores given to shuffled keys 0.001 (a check of the metric, not of any
codec), empty result 0.000, a random pool of 100 rescored 0.005. The receipt keeps digests of the keys, vectors and
queries, not the neighbour lists; the refusal of a changed control is exercised by tests and not by the run. The encoder found the cue's own statement in the first ten for 0.946 of queries with float32.

## Exhaustive search

Recall@10 and top-1 are agreement with float32 neighbours, not correctness. Product and residual rows average three
seeds.

| Arm | Index MB | Recall@10 | Top-1 | Target hit@10 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| float32 | 30.72 | 1.000 | 1.000 | 0.946 | 1.61 | 1.86 |
| fp16 | 15.36 | 0.999 | 0.998 | 0.946 | 10.75 | 11.74 |
| int8 | 7.68 | 0.957 | 0.948 | 0.944 | 8.41 | 9.20 |
| binary_sign | 0.96 | 0.188 | 0.093 | 0.309 | 0.11 | 0.11 |
| binary_centred | 0.96 | 0.579 | 0.475 | 0.809 | 0.11 | 0.11 |
| pq16 | 0.71 | 0.133 | 0.055 | 0.209 | 0.29 | 0.30 |
| pq48 | 1.35 | 0.426 | 0.249 | 0.628 | 0.75 | 0.76 |
| pq96 | 2.31 | 0.658 | 0.528 | 0.860 | 1.64 | 1.67 |
| rq16 | 6.61 | 0.100 | 0.060 | 0.201 | 1.20 | 1.33 |

The index column holds codes, codebooks and headers. The key map is the same for every arm and is not in it. Of the
rq16 total, 6.29 MB is codebook, which a larger store would spread thinner.

Binary codes tie often: at rank 10, 254 of 500 queries for binary_centred and 429 for binary_sign, and their recall
counts the expected value over random tie order. No other arm tied. With threshold 0, 269 of the 384 sign bits take
one value in more than 95 percent of indexed vectors; with the fitted mean, none does.

The paired differences from float32 resample the four sentence frames, so their intervals are rough: fp16 -0.0014 to
-0.0002, int8 -0.052 to -0.037.

## With the top 100 rescored in float32

These keep the float32 vectors, so they save no storage and the rule cannot count them. Product and residual rows here
use seed 1 only. Where binary codes tie, the pool of 100 behind the recall value takes the earlier stored position.

| Arm | Retained MB | Recall@10 | p50 ms | p95 ms |
|---|---|---|---|---|
| binary_sign + float32 rescore | 31.68 | 0.527 | 0.17 | 0.18 |
| binary_centred + float32 rescore | 31.68 | 0.978 | 0.17 | 0.19 |
| pq16 + float32 rescore | 31.43 | 0.461 | 0.36 | 0.37 |
| pq48 + float32 rescore | 32.07 | 0.913 | 0.82 | 0.94 |
| pq96 + float32 rescore | 33.03 | 0.998 | 1.72 | 1.80 |
| rq16 + float32 rescore | 37.33 | 0.362 | 1.34 | 1.49 |

## Representation loss and search loss

HNSW with m=16 and efConstruction=40; recall@10 against the float32 scan. pq48 uses seed 1, so its scan value differs
from the three-seed mean above.

| Codes | Scan | efSearch 16 | 32 | 64 | 128 |
|---|---|---|---|---|---|
| float32 | 1.000 | 0.741 | 0.797 | 0.857 | 0.934 |
| int8 | 0.957 | 0.716 | 0.771 | 0.817 | 0.886 |
| pq48 | 0.427 | 0.184 | 0.233 | 0.286 | 0.335 |

A diagnostic at efSearch 2048, outside the planned sweep and added after the first run, gives float32 1.000, int8 0.957
and pq48 0.419. float32 recovering fully says the shortfall above is search width on tightly clustered text and not a
broken graph; int8 and pq48 stop at about their scan values, so what remains is the code.

## Result

Storage-eligible and undominated: **fp16** (half the bytes, recall 0.999). It is also 6.7 times slower per query than
float32 in this faiss build on this machine. int8, with ranges fitted on other sentence frames, misses the 0.98 bar. None is adopted: recall ranks the float32
projection, and replacing it is a projection contract change for the owner (ADR-0038).

A larger storage fact lies outside this study's arms. The serving projection writes each vector as JSON; serializing 200
indexed vectors that way, with placeholder key and digest, gives an estimate of 8,148 bytes per record against 1,536
bytes of float32. Writing binary float32 instead of JSON would save about 6,600 bytes per record at no recall cost; the
smallest code here saves about 1,500 bytes against float32. That is also a contract change and was not made.

## Updates, denial and rebuild

Adding 100 vectors took 0.6 to 17 ms and building 20,000 codes under 4 s; training took up to 78 s (pq96). Compressed
codes are derived from the verified dense projection. A write or denial refuses them until the projection is published
and the codes derived again; another codebook or encoder refuses them; and a record list taken before a write or denial
is refused as well (the end review found that last case open and it was fixed). The same check refuses a list read at an
earlier clock snapshot: this offline path serves current state only. The tests use stores of two or three
records with stand-in vectors (`tests/test_compressed_updates.py`): int8 for the denial and record-list cases, int8 and
binary_sign for the codebook, encoder and write cases, int8 for a correction and for a query of another dimension.
Mixed dense and sparse shapes and a shadow rebuild do not apply: this path holds no sparse codes and persists nothing.

## Limits

- Templated synthetic text with a nearest-neighbour margin near 0.005. Nothing here says how the codes behave on other
  text.
- int8 ranges, centring thresholds and codebooks never saw the indexed sentence frames. The int8 and product-code
  numbers are therefore transfer numbers; they say nothing about codes fitted on a store's own data, and the share of
  values int8 clipped was not recorded.
- Timings are one run on a shared laptop CPU; p95 rests on 25 queries and no p99 is given. Peak process memory was
  1.17 GB and includes full score matrices used for the metric.
- The effect of codes on sparse or learned representations was not measured.
- Departures from the plan: no 400-text probe set the wall cap or could shrink the sizes (a fixed 7,200 s cap was used),
  pool statistics were computed after the codec measurements, and rebuild time was not measured apart from build time.
- To encode again, delete the vector cache `.norn/p10/vectors.npz`; with it present the runners reuse the vectors and
  do not check the model files again.
- A first run was discarded: every 40th statement was taken as a query, which selected one sentence frame only. The
  fix and rerun happened after seeing those numbers; arms, rule and thresholds were not changed.
