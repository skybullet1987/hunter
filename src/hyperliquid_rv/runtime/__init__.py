"""Runtime engine, monitoring, and discrepancy telemetry (F-14, F-16)."""

from __future__ import annotations

from src.hyperliquid_rv.runtime.engine import (
    RuntimeEngine,
    get_runtime_status,
    perform_emergency_halt,
    perform_reconcile,
    perform_replay,
    perform_resume,
    resolve_state_paths,
    resume_soak_from_journal,
    run_mainnet_shadow_step,
    run_soak_steps,
    step_soak_window,
    submit_shadow_mainnet_order,
)
from src.hyperliquid_rv.runtime.monitor import (
    build_discrepancy_report,
    build_discrepancy_telemetry,
    build_three_way_soak_summary,
    compute_discrepancy_telemetry,
    evaluate_soak_completeness,
    summarize_soak,
)

__all__ = [
    "RuntimeEngine",
    "build_discrepancy_report",
    "build_discrepancy_telemetry",
    "build_three_way_soak_summary",
    "compute_discrepancy_telemetry",
    "evaluate_soak_completeness",
    "get_runtime_status",
    "perform_emergency_halt",
    "perform_reconcile",
    "perform_replay",
    "perform_resume",
    "resolve_state_paths",
    "resume_soak_from_journal",
    "run_mainnet_shadow_step",
    "run_soak_steps",
    "step_soak_window",
    "submit_shadow_mainnet_order",
    "summarize_soak",
]
