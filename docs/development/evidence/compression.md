# P10: compressed vector codes against float32

Development study, 9 December 2026. Plan and decision rule: `p10_plan.md`, committed as `e0f86c2` before any vector
was encoded (ADR-0037). Raw results: `p10_compression.json`, `p10_ann.json`. Evidence: E-P10-001.

## Setup

20,000 indexed statements, 500 cue queries (125 per sentence frame), codebooks and ranges fitted on 10,000 other
statements that share no person, place, item or sentence frame with the indexed ones. Pinned
`multilingual-e5-small`, 384 dimensions, one machine with 4 logical CPUs, faiss 1.15.1, one search thread.

Controls: float32 against itself 1.000, codes given to shuffled keys 0.001, empty result 0.000, a random pool of 100
rescored 0.005. The encoder found the cue's own statement in the first ten for 0.946 of queries with float32.

## Exhaustive search

Recall@10 and top-1 are agreement with float32 neighbours, not correctness. Product and residual rows average three
seeds.

| Arm | Index MB | Recall@10 | Top-1 | Target hit@10 | p50 ms |
|---|---|---|---|---|---|
| float32 | 30.72 | 1.000 | 1.000 | 0.946 | 1.61 |
| fp16 | 15.36 | 0.999 | 0.998 | 0.946 | 10.75 |
| int8 | 7.68 | 0.957 | 0.948 | 0.944 | 8.41 |
| binary_sign | 0.96 | 0.188 | 0.093 | 0.309 | 0.11 |
| binary_centred | 0.96 | 0.579 | 0.475 | 0.809 | 0.11 |
| pq16 | 0.71 | 0.133 | 0.055 | 0.209 | 0.29 |
| pq48 | 1.35 | 0.426 | 0.249 | 0.628 | 0.75 |
| pq96 | 2.31 | 0.658 | 0.528 | 0.860 | 1.64 |
| rq16 | 6.61 | 0.100 | 0.060 | 0.201 | 1.20 |

The index column holds codes, codebooks and headers. The key map is the same for every arm and is not in it. Of the
rq16 total, 6.29 MB is codebook, which a larger store would spread thinner.

## With the top 100 rescored in float32

These keep the float32 vectors, so they save no storage and the rule cannot count them.

| Arm | Retained MB | Recall@10 | p50 ms |
|---|---|---|---|
| binary_sign + float32 rescore | 31.68 | 0.527 | 0.17 |
| binary_centred + float32 rescore | 31.68 | 0.978 | 0.17 |
| pq16 + float32 rescore | 31.43 | 0.461 | 0.36 |
| pq48 + float32 rescore | 32.07 | 0.913 | 0.82 |
| pq96 + float32 rescore | 33.03 | 0.998 | 1.72 |
| rq16 + float32 rescore | 37.33 | 0.362 | 1.34 |

## Representation loss and search loss

HNSW with m=16 and efConstruction=40; recall@10 against the float32 scan.

| Codes | Scan | efSearch 16 | 32 | 64 | 128 |
|---|---|---|---|---|---|
| float32 | 1.000 | 0.741 | 0.797 | 0.857 | 0.934 |
| int8 | 0.957 | 0.716 | 0.771 | 0.817 | 0.886 |
| pq48 | 0.427 | 0.184 | 0.233 | 0.286 | 0.335 |

At efSearch 2048, outside the planned sweep, HNSW over float32 reaches 1.000: the shortfall above is search width on
tightly clustered text, not a broken graph. int8 reaches its own scan value there (0.957), so its remaining loss is
the code.

## Result

Storage-eligible and undominated: **fp16** (half the bytes, recall 0.999). It is also 6.7 times slower per query than
float32 in this faiss build on this machine. int8 misses the 0.98 bar. None is adopted: recall ranks the float32
projection, and replacing it is a projection contract change for the owner (ADR-0038).

The larger storage fact is outside this study's arms: the serving projection writes each vector as JSON, 8,148 bytes
per record against 1,536 for float32. A binary float32 artifact would save more than any code here at no recall cost.
That is also a contract change and was not made.

## Updates, denial and rebuild

Adding 100 vectors took 0.6 to 17 ms and building 20,000 codes under 4 s; training took up to 78 s (pq96). Compressed
codes are derived from the verified dense projection and are refused after any write, denial, codebook or encoder
change until the projection is published and the codes derived again (`tests/test_compressed_updates.py`, int8 and
binary on a three-record store).

## Limits

- Templated synthetic text with a nearest-neighbour margin near 0.005. Real writing is likely easier for every code.
- Codebooks and ranges never saw the indexed sentence frames. That is a deliberate hard case: it measures transfer, and
  says nothing about codebooks fitted on a store's own data.
- Timings are one run on a shared laptop CPU; p95 rests on 25 queries and no p99 is given. Peak process memory was
  1.17 GB and includes full score matrices used for the metric.
- The effect of codes on sparse or learned representations was not measured.
- A first run was discarded: every 40th statement was taken as a query, which selected one sentence frame only. The
  fix and rerun happened after seeing those numbers; arms, rule and thresholds were not changed.
