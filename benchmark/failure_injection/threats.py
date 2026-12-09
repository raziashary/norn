"""P12-T01: the boundaries the local product has, and what tests each.

Operator flags and paths are trusted (the operating system guards them). A test named
``test_undefended_...`` records an outcome the system does not prevent; it is a failed negative
control, not a defence.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Boundary:
    name: str
    actor: str
    input: str
    consequence: str
    commands: tuple[str, ...]
    positive: tuple[str, ...]  # "file::test"
    attacks: tuple[str, ...] = ()
    undefended: tuple[str, ...] = ()
    untested: str = ""


POISON = "test_memory_poisoning.py::"
PATHS = "test_privacy_paths.py::"
INPUTS = "test_untrusted_inputs.py::"
ERASURE = "test_privacy_erasure.py::"
FAULTS = "test_fault_matrix.py::"
BUDGET = "test_resource_exhaustion.py::"
AUDIT = "test_telemetry_privacy.py::"
RESTORE = "test_restore.py::"
PURGE = "test_purge.py::"

BOUNDARIES = (
    Boundary(
        "source text",
        "anyone whose words are ingested",
        "source bytes, goal and attempt notes",
        "an order in a source is obeyed as authority",
        ("recall", "continuity"),
        (POISON + "test_an_order_in_a_source_is_quoted_and_grants_nothing",),
        (POISON + "test_orders_in_the_goal_and_attempts_come_back_as_notes_without_authority",),
        untested="no host model is run on the returned context",
    ),
    Boundary(
        "declared origin and repetition",
        "a principal with WRITE",
        "epistemic origin, copies of one claim",
        "a forged or repeated claim reads as support",
        ("write", "read", "consolidate"),
        (POISON + "test_repeating_one_claim_word_for_word_counts_once",),
        (
            POISON
            + "test_an_inference_claiming_approval_is_not_support_and_a_writer_cannot_approve",
            POISON + "test_a_correction_cannot_move_a_report_to_another_name",
            POISON + "test_a_writer_cannot_declare_its_own_text_a_direct_observation",
        ),
        (POISON + "test_undefended_reworded_copies_count_as_separate_sources",),
    ),
    Boundary(
        "tenant and principal",
        "another tenant or a principal with fewer grants",
        "identifiers, commands",
        "data or administration crosses a grant",
        (
            "init",
            "grant",
            "revoke",
            "journal",
            "deny",
            "retract",
            "project",
            "graph-status",
            "backup",
            "security-ledger",
            "restore",
            "audit",
            "purge-status",
            "purge",
            "upgrade",
            "binding-project",
        ),
        (PATHS + "test_the_other_tenants_identifiers_answer_like_unknown_ones",),
        (
            PATHS + "test_a_reader_is_refused_every_command_that_changes_or_administers",
            PATHS + "test_identical_bytes_in_another_tenant_do_not_change_this_tenants_receipt",
            PATHS + "test_a_grant_lost_between_ranking_and_release_releases_nothing",
            PATHS + "test_export_and_restore_need_administration",
            PATHS + "test_an_atom_cannot_collect_more_relations_than_a_read_returns",
            AUDIT + "test_a_refused_attempt_is_counted_for_the_operator",
            PATHS + "test_opening_an_older_store_is_refused_before_anything_is_written",
            PURGE + "test_an_older_store_is_not_upgraded_by_opening_it",
            PURGE + "test_purge_needs_admin_and_a_recorded_denial",
        ),
        untested="timing channels; namespace-wide counters visible with READ (R41)",
    ),
    Boundary(
        "request payloads",
        "a caller of the command line",
        "JSON files and arguments",
        "a malformed request crashes, executes or changes the store",
        ("write", "read", "recall", "journal", "deny", "grant", "purge-status"),
        (INPUTS + "test_the_same_command_accepts_a_normal_write_and_stores_sql_text_literally",),
        (
            INPUTS + "test_a_hostile_write_is_refused_and_leaves_the_store_unchanged",
            INPUTS + "test_hostile_arguments_are_refused_and_leave_the_store_unchanged",
            INPUTS + "test_a_hostile_recall_is_refused",
        ),
        untested="no fuzzing; hostile continuity and consolidate payloads",
    ),
    Boundary(
        "model assets and checkpoints",
        "whoever can write the files the operator points at",
        "checkpoint files",
        "code runs or an unchecked file enters the store",
        ("binding-project", "binding-recall"),
        (INPUTS + "test_an_oversized_or_mismatched_checkpoint_publishes_nothing",),
        (
            INPUTS + "test_the_runtime_calls_no_code_loader",
            INPUTS + "test_an_oversized_or_mismatched_checkpoint_publishes_nothing",
            INPUTS + "test_a_checkpoint_swapped_after_loading_is_refused_and_never_published",
        ),
        untested="tampered encoder or generator weights; binding-recall under attack",
    ),
    Boundary(
        "erasure",
        "a subject whose record was denied",
        "later reads, held packets, backups",
        "denied content is released again",
        (
            "deny",
            "read",
            "recall",
            "continuity",
            "consolidate",
            "restore",
            "security-ledger",
            "purge",
        ),
        (ERASURE + "test_every_reader_releases_the_record_before_the_denial_and_none_after",),
        (
            RESTORE + "test_a_derivation_recorded_after_the_backup_is_denied_with_its_input",
            RESTORE + "test_an_older_backup_leaves_no_unrestricted_copy_in_the_restored_store",
            RESTORE + "test_a_store_holding_another_tenant_is_not_restored",
            ERASURE + "test_a_denial_while_publication_is_down_stays_denied_after_the_rebuild",
            ERASURE + "test_a_binding_projection_releases_nothing_after_a_denial",
            PURGE + "test_purge_removes_the_bytes_that_denial_only_hid",
            PURGE + "test_restoring_an_older_backup_erases_the_content_again",
        ),
        (
            ERASURE + "test_undefended_denied_bytes_stay_on_disk",
            ERASURE + "test_undefended_a_context_already_handed_out_keeps_the_text",
            RESTORE + "test_undefended_a_shortened_ledger_with_a_new_digest_is_not_detected",
            RESTORE + "test_undefended_a_correction_made_after_the_backup_is_lost_with_its_effect",
        ),
        untested="disk blocks and older backups after a purge; anything learned from a record",
    ),
    Boundary(
        "storage faults",
        "the machine",
        "killed processes, no space, changed files",
        "half a write is served, or damage reads as truth",
        ("write", "project", "backup", "read", "journal"),
        (FAULTS + "test_a_publication_killed_midway_is_not_served_and_can_be_rebuilt",),
        (
            FAULTS + "test_a_write_killed_before_commit_leaves_nothing_and_can_be_repeated",
            FAULTS + "test_a_write_killed_after_commit_survives_and_its_redelivery_adds_nothing",
            FAULTS + "test_a_backup_whose_cleanup_also_fails_says_so",
            FAULTS + "test_a_write_with_no_space_reports_storage_and_stores_nothing",
            FAULTS + "test_a_backup_that_runs_out_of_space_leaves_nothing_behind",
            FAULTS + "test_a_changed_source_blob_is_refused",
            FAULTS + "test_a_changed_projection_artifact_releases_no_evidence",
            FAULTS + "test_a_damaged_or_newer_database_is_refused_without_a_traceback",
        ),
        (FAULTS + "test_undefended_a_write_killed_after_the_blob_link_leaves_an_orphan_blob",),
        untested="real full disk, power loss, network storage",
    ),
    Boundary(
        "query budgets",
        "a caller asking for too much",
        "limits, cancellation, another tenant's load",
        "unbounded work or a cut result called complete",
        ("recall",),
        (BUDGET + "test_another_tenants_size_does_not_change_this_tenants_counts",),
        (
            BUDGET + "test_a_limit_outside_the_allowed_range_is_refused",
            BUDGET + "test_a_scan_limit_below_the_corpus_is_reported_and_not_called_complete",
            BUDGET + "test_a_query_cancelled_before_it_starts_is_refused",
            BUDGET + "test_a_query_cancelled_midway_returns_a_normal_document_with_no_evidence",
            BUDGET + "test_a_query_past_its_deadline_exits_four_with_no_evidence",
            BUDGET + "test_a_failed_model_call_is_counted_with_its_whole_reservation",
            BUDGET + "test_a_failed_model_call_closes_its_worker_and_is_not_retried",
        ),
        untested="queues, admission and fairness",
    ),
    Boundary(
        "operator output",
        "a reader of logs and diagnostics",
        "audit view, traces, error envelopes",
        "text or names leak through diagnostics",
        ("audit", "recall"),
        (AUDIT + "test_the_command_prints_the_same_view",),
        (
            AUDIT + "test_the_audit_view_counts_without_naming",
            AUDIT + "test_a_recall_trace_holds_no_source_text",
            AUDIT + "test_error_envelopes_do_not_echo_what_was_refused",
            AUDIT + "test_only_the_asset_fetcher_can_reach_a_network",
            AUDIT + "test_the_local_commands_open_no_connection",
            AUDIT + "test_a_failed_model_call_is_visible_in_the_recall_trace",
        ),
        untested="operating system logs and crash dumps",
    ),
    Boundary(
        "no stored data",
        "any caller",
        "capability listing and time resolution",
        "none: neither opens a store",
        ("capabilities", "resolve-time"),
        (
            "test_foundation_cli.py::test_separate_process_write_restart_read_correct_revoke",
            "test_graph_cli.py::test_graph_is_declared_refused_by_name_and_never_enabled",
        ),
        untested="nothing to attack beyond argument parsing",
    ),
)
