"""The storage backends this build knows about, and what each one may be relied on for.

There is one serving backend. Nothing else starts a service or opens a connection, whatever is
installed or configured.
"""

BACKENDS: dict[str, dict[str, str]] = {
    "sqlite": {
        "state": "IN_USE",
        "role": "canonical records, projections and journal",
        "writers": "one at a time; a second one waits up to five seconds, then fails",
        "readers": "do not wait for a writer",
        "journal_mode": "wal",
        "deployment": "one machine, local filesystem",
    },
    "faiss": {
        "state": "OFFLINE_DIAGNOSTIC_ONLY",
        "role": "approximation and compression studies; recall never ranks with it",
    },
    "external_vector_store": {"state": "FEATURE_NOT_SUPPORTED"},
    "external_graph_store": {"state": "FEATURE_NOT_SUPPORTED"},
    "external_cache": {"state": "FEATURE_NOT_SUPPORTED"},
}
