"""P10-T05: representation loss and approximate-search loss, kept apart.

The same vectors, queries and k = 10 in every cell: exhaustive or HNSW, over float32, int8 or
PQ48 codes. HNSW is built once, reloaded once and then only searched. Codebooks come from the
``fit`` pool. Reads the cache ``benchmark.runs.compression`` wrote.
"""

import argparse
import time
from pathlib import Path
from typing import Any

import numpy as np

from benchmark.runs.compression import (
    SEEDS,
    SIZES,
    K,
    encode,
    listed,
    native_scores,
    one_by_one,
    recall_rows,
    timed,
)
from benchmark.runs.manifest import code_digest, write_once
from norn.contracts.identity import canonical
from norn.embedding import quantization
from norn.embedding.assets import fingerprint
from norn.embedding.quantization import Floats

M = 16
EF_CONSTRUCTION = 40
EF_SEARCH = (16, 32, 64, 128)
# Outside the planned sweep: shows whether low HNSW recall is the search width or a broken graph.
DIAGNOSTIC_EF = 2048
REPRESENTATIONS = ("float32", "int8", "pq48")


def _empty(kind: str) -> tuple[Any, Any]:
    """The exhaustive and the HNSW index of one representation, untrained."""
    import faiss

    library: Any = faiss  # the bundled stubs describe older constructors
    metric = faiss.METRIC_INNER_PRODUCT
    d = quantization.DIMENSION
    if kind == "float32":
        return faiss.IndexFlatIP(d), faiss.IndexHNSWFlat(d, M, metric)
    if kind == "int8":
        code = faiss.ScalarQuantizer.QT_8bit
        return library.IndexScalarQuantizer(d, code, metric), library.IndexHNSWSQ(
            d, code, M, metric
        )
    flat = library.IndexPQ(d, 48, 8, metric)
    graph = library.IndexHNSWPQ(d, 48, M, 8, metric)
    flat.pq.cp.seed = SEEDS[0]
    library.downcast_index(graph.storage).pq.cp.seed = SEEDS[0]
    return flat, graph


def cells(fit: Floats, stored: Floats, queries: Floats) -> tuple[dict[str, Any], dict[str, float]]:
    """The planned cells, and HNSW recall at the diagnostic search width."""
    import faiss

    n = len(stored)
    truth = np.asarray(queries @ stored.T, dtype=np.float32)
    out: dict[str, Any] = {}
    wide: dict[str, float] = {}
    previous = faiss.omp_get_max_threads()
    try:
        for kind in REPRESENTATIONS:
            faiss.omp_set_num_threads(previous)
            flat, graph = _empty(kind)
            graph.hnsw.efConstruction = EF_CONSTRUCTION
            for index in (flat, graph):
                index.train(fit)
            faiss.omp_set_num_threads(1)
            built = {}
            for name, index in (("exhaustive", flat), ("hnsw", graph)):
                started = time.perf_counter()
                index.add(stored)
                seconds = time.perf_counter() - started
                blob = faiss.serialize_index(index)
                built[name] = (faiss.deserialize_index(blob), seconds, int(blob.nbytes))
            index, seconds, size = built["exhaustive"]
            scores = native_scores(index, queries, n)
            out[f"exhaustive/{kind}"] = {
                "recall_at_10": float(recall_rows(truth, scores, K)[0].mean()),
                "index_bytes": size,
                "build_seconds": seconds,
                "search": timed(one_by_one(index, queries, K), len(queries)),
            }
            index, seconds, size = built["hnsw"]
            graph_index: Any = index
            for ef in EF_SEARCH:
                graph_index.hnsw.efSearch = ef
                values, ids = index.search(queries, K)
                found = listed(ids, np.asarray(values, dtype=np.float32), n)
                out[f"hnsw/{kind}/ef{ef}"] = {
                    "recall_at_10": float(recall_rows(truth, found, K)[0].mean()),
                    "returned": int((ids >= 0).sum()),
                    "index_bytes": size,
                    "build_seconds": seconds,
                    "search": timed(one_by_one(index, queries, K), len(queries)),
                }
            graph_index.hnsw.efSearch = DIAGNOSTIC_EF
            values, ids = index.search(queries, K)
            found = listed(ids, np.asarray(values, dtype=np.float32), n)
            wide[kind] = float(recall_rows(truth, found, K)[0].mean())
    finally:
        faiss.omp_set_num_threads(previous)
    return out, wide


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--enable-models", action="store_true")
    args = parser.parse_args()
    vectors, *_rest = encode(args.model_root, args.cache, SIZES, enabled=args.enable_models)
    measured, wide = cells(vectors["fit"], vectors["index"], vectors["queries"])
    result = {
        "schema": 1,
        "code_digest": code_digest(),
        "encoder": fingerprint("encoder"),
        "k": K,
        "m": M,
        "ef_construction": EF_CONSTRUCTION,
        "cells": measured,
        "diagnostic_hnsw_recall_at_ef2048": wide,
    }
    write_once(args.output, result)
    print(canonical({name: round(c["recall_at_10"], 4) for name, c in measured.items()}))


if __name__ == "__main__":
    main()
