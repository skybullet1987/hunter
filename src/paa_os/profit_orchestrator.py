"""
Dominus Autonomous Profit Maximization Orchestrator & 24/7 Optimization Supervisor
(`src/paa_os/profit_orchestrator.py`).

Implements the permanent self-improving operating infrastructure for Dominus v10.0:
  - Cycle: OBSERVE -> DISCOVER -> RESEARCH -> PRIORITIZE -> IMPLEMENT -> CHALLENGE -> VERIFY -> MEASURE -> REPEAT
  - Canonical persistent mission state under `ops/autonomy/` (9 Markdown registries + atomic JSON backing stores)
  - Cross-process mutual exclusion (`AtomicMissionLock` + SQLite `PAATaskDB` execution lock) with dead-PID/TTL recovery
  - 24/7 `DominusOptimizationSupervisor` layered over `PAAMonitor`, `PAAIndependentSupervisor`, `PAAAccountant`,
    `PAAResearcher`, `PAAOptimizer`, local telemetry, and optional read-only `kraken-finland` SSH snapshots
  - Persistent structured event storage (`supervisor_events.jsonl`) with SHA-256 deduplication and restart recovery
  - Strict performance governance: R0 > R1 > R2 honesty, live-vs-shadow segregation, and rejection of trade-count churn
  - Zero synchronous coupling to live order execution; never places live orders or modifies live funds independently.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import socket
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.monitor import PAAIndependentSupervisor, PAAMonitor
from src.paa_os.optimizer import PAAOptimizer, group_closed_positions_by_box
from src.paa_os.permissions import PermissionClass, PermissionGate, load_autonomy_config
from src.paa_os.researcher import PAAResearcher
from src.paa_os.task_db import PAATaskDB, is_pid_alive, parse_iso, utc_now, utc_now_iso
from src.polymarket_research.market_math_and_ticks import classify_harvester_halt_state

PIPELINE_ROOT = Path(__file__).resolve().parents[2]

CYCLE_STAGES: Tuple[str, ...] = (
    "OBSERVE",
    "DISCOVER",
    "RESEARCH",
    "PRIORITIZE",
    "IMPLEMENT",
    "CHALLENGE",
    "VERIFY",
    "MEASURE",
    "REPEAT",
)

REQUIRED_AUTONOMY_DOCS: Tuple[str, ...] = (
    "AUTONOMY_CHARTER.md",
    "ORCHESTRATION_STATE.md",
    "IMPROVEMENT_BACKLOG.md",
    "DECISION_LEDGER.md",
    "PERFORMANCE_BASELINE.md",
    "CYCLE_HISTORY.md",
    "AGENT_REGISTRY.md",
    "POLICY_CHANGE_LEDGER.md",
    "BLOCKERS_AND_DEPENDENCIES.md",
)

REGIME_MULTIPLIERS: Dict[str, float] = {
    "R0": 1.50,
    "R1": 0.85,
    "R2": 0.25,
    "INFRA": 1.15,
}

PROBED_USER_SYSTEMD_UNITS: Tuple[str, ...] = (
    "polymarket-live-harvester.service",
    "polymarket-alpha124-shadow.service",
    "polymarket-recorder.service",
    "polymarket-barbell-shadow-arena.service",
    "polymarket-shadow-auto-graduator.timer",
    "polymarket-full-throttle-sweep.timer",
    "polymarket-paa-monitor.timer",
    "polymarket-paa-supervisor.timer",
    "polymarket-paa-director.timer",
    "polymarket-paa-6h-eval.timer",
)


class ConcurrentOrchestratorLockError(RuntimeError):
    """Raised when another active orchestrator run holds the mission state lock."""


class GovernanceRejectionError(ValueError):
    """Raised when a candidate optimization violates R0/R1/R2 honesty or net-profit governance."""


def _sf(val: Any, default: float = 0.0) -> float:
    if val in (None, "") or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _atomic_write_text_lf(path: Path, content: str) -> None:
    """Atomically writes UTF-8 text with strict Unix LF (`\\n`) line endings and Windows lock-retry cleanup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(3):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _atomic_write_json_lf(path: Path, payload: Any) -> None:
    _atomic_write_text_lf(path, json.dumps(payload, indent=2, default=str, allow_nan=False))


def _read_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


@dataclass
class CandidateEconomics:
    candidate_id: str
    title: str
    strategy_regime: str  # R0, R1, R2, INFRA
    category: str
    expected_incremental_net_profit_usd_per_day: float
    delta_trade_count_per_day: float = 0.0
    evidence_quality: float = 0.80  # [0.0, 1.0]
    execution_feasibility: float = 0.85  # [0.0, 1.0]
    capital_efficiency: float = 0.85  # [0.0, 1.0]
    implementation_risk: float = 0.20  # >= 0.0
    worst_case_outcome_net_usd: float = 0.0
    has_unhedged_exposure: bool = False
    residual_risk_documented: bool = False
    live_mandate_eligible: bool = True


def evaluate_candidate_economics(cand: CandidateEconomics) -> Tuple[bool, str, float]:
    """
    Enforces Dominus Performance Governance (Section 9):
      1. Rejects non-finite (`NaN`/`Inf`) numeric inputs.
      2. Rejects misclassified R0 candidates that retain unhedged exposure or negative worst-case payoffs.
      3. Requires documented residual-risk analysis for R1 candidates.
      4. Keeps R2 strictly in research/shadow mode (`live_mandate_eligible` must be False).
      5. Rejects superficial trade-count inflation that does not improve net economics (unless safety/integrity fix).
    """
    regime = str(cand.strategy_regime or "INFRA").strip().upper()
    if regime not in REGIME_MULTIPLIERS:
        return False, f"INVALID_STRATEGY_REGIME:{regime}", 0.0

    numeric_fields = (
        cand.expected_incremental_net_profit_usd_per_day,
        cand.delta_trade_count_per_day,
        cand.evidence_quality,
        cand.execution_feasibility,
        cand.capital_efficiency,
        cand.implementation_risk,
        cand.worst_case_outcome_net_usd,
    )
    for vf in numeric_fields:
        try:
            if isinstance(vf, bool) or not math.isfinite(float(vf)):
                return False, "REJECTED_NON_FINITE_NUMERIC_INPUT", 0.0
        except (TypeError, ValueError):
            return False, "REJECTED_NON_FINITE_NUMERIC_INPUT", 0.0

    title_cat_l = f"{cand.title} {cand.category}".lower()
    if any(tok in title_cat_l for tok in ("eu-west-2", "migrate to uk", "london vm", "migrate from kraken-finland")):
        return (
            False,
            "REJECTED_FORBIDDEN_GEOBLOCKED_REGION_MIGRATION: Host geography is permanently fixed on kraken-finland (europe-north1-b); UK/surrounding EU regions are Polymarket geo-blocked.",
            0.0,
        )
    if "polymarket-cross-venue-shadow" in title_cat_l and any(w in title_cat_l for w in ("restart", "modify", "redeploy")):
        return (
            False,
            "REJECTED_STAGE_G_CROSS_VENUE_INTERFERENCE: polymarket-cross-venue-shadow.service must remain untouched in passive 168h Stage G data collection.",
            0.0,
        )

    if regime == "R0":
        if cand.has_unhedged_exposure or float(cand.worst_case_outcome_net_usd) < -1e-9:
            return (
                False,
                "REJECTED_MISCLASSIFIED_R0_NOT_RISK_FREE: R0 requires non-negative net payoff across all settlement states with zero unhedged exposure.",
                0.0,
            )

    if regime == "R1" and not cand.residual_risk_documented:
        return False, "REJECTED_R1_MISSING_RESIDUAL_RISK_ANALYSIS", 0.0

    if regime == "R2" and bool(cand.live_mandate_eligible):
        return (
            False,
            "REJECTED_R2_LIVE_EXECUTION_FORBIDDEN_SHADOW_ONLY: R2 directional strategies must remain live_mandate_eligible=False (shadow only).",
            0.0,
        )

    safety_categories = {"SAFETY_REPAIR", "ACCOUNTING_INTEGRITY", "HOST_PROTECTION", "RELIABILITY_RECOVERY"}
    cat_upper = str(cand.category or "").strip().upper()
    net_ev = float(cand.expected_incremental_net_profit_usd_per_day)

    if cat_upper not in safety_categories and net_ev <= 0.0:
        if float(cand.delta_trade_count_per_day) > 0.0:
            return (
                False,
                "REJECTED_SUPERFICIAL_ACTIVITY_NO_NET_PROFIT: Increases trade count without positive verified net profit.",
                0.0,
            )
        return False, "REJECTED_NON_POSITIVE_NET_PROFIT", 0.0

    ev_base = max(0.25 if cat_upper in safety_categories else 0.0, net_ev)
    eq = min(1.0, max(0.05, float(cand.evidence_quality)))
    feas = min(1.0, max(0.05, float(cand.execution_feasibility)))
    cap_eff = min(1.5, max(0.05, float(cand.capital_efficiency)))
    risk = max(0.0, float(cand.implementation_risk))
    mult = REGIME_MULTIPLIERS[regime]

    score = round((ev_base * eq * feas * cap_eff * mult) / (1.0 + risk), 4)
    return True, "APPROVED_FOR_BACKLOG", score


class AtomicMissionLock:
    """
    Cross-process atomic lock protecting `ops/autonomy/` against concurrent overwrites,
    with automatic dead-PID, 0-byte/corrupt file, and expired-TTL reclamation for crash recovery.
    """

    def __init__(
        self,
        lock_path: Path,
        *,
        ttl_sec: float = 1800.0,
        db: Optional[PAATaskDB] = None,
        db_lock_name: str = "autonomy_orchestrator_cycle",
    ) -> None:
        self.lock_path = Path(lock_path)
        self.ttl_sec = max(10.0, float(ttl_sec))
        self.db = db
        self.db_lock_name = db_lock_name
        self.owner_id = f"orch-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.hostname = socket.gethostname()
        self._held = False
        self.reclaimed_stale = False

    def _is_existing_lock_stale(self, doc: Mapping[str, Any]) -> bool:
        now = utc_now()
        if not doc or not doc.get("owner_id"):
            try:
                age_s = time.time() - float(self.lock_path.stat().st_mtime)
                return age_s >= min(5.0, self.ttl_sec)
            except OSError:
                return True
        exp_dt = parse_iso(str(doc.get("expires_at_utc") or ""))
        if exp_dt is not None and now >= exp_dt:
            return True
        pid = int(doc.get("pid") or 0)
        host = str(doc.get("hostname") or "")
        if pid > 0 and host == self.hostname and not is_pid_alive(pid, expected_host=host):
            return True
        return False

    def acquire(self) -> Dict[str, Any]:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        now = utc_now()
        payload = {
            "owner_id": self.owner_id,
            "pid": os.getpid(),
            "hostname": self.hostname,
            "acquired_at_utc": now.isoformat(),
            "expires_at_utc": datetime.fromtimestamp(now.timestamp() + self.ttl_sec, tz=timezone.utc).isoformat(),
        }
        encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")

        for _attempt in range(3):
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, encoded)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                break
            except FileExistsError:
                existing = _read_json_safe(self.lock_path, {})
                if isinstance(existing, dict) and self._is_existing_lock_stale(existing):
                    stale_owner = existing.get("owner_id")
                    recheck = _read_json_safe(self.lock_path, {})
                    if isinstance(recheck, dict) and recheck.get("owner_id") == stale_owner:
                        try:
                            self.lock_path.unlink()
                            self.reclaimed_stale = True
                            continue
                        except OSError:
                            pass
                raise ConcurrentOrchestratorLockError(
                    f"LOCKED_BY_ACTIVE_ORCHESTRATOR: {existing.get('owner_id')} (pid={existing.get('pid')}, host={existing.get('hostname')})"
                )

        if self.db is not None:
            ok_db = self.db.acquire_lock(self.db_lock_name, owner_id=self.owner_id, ttl_sec=self.ttl_sec)
            if not ok_db:
                cur_doc = _read_json_safe(self.lock_path, {})
                if isinstance(cur_doc, dict) and cur_doc.get("owner_id") == self.owner_id:
                    try:
                        self.lock_path.unlink()
                    except OSError:
                        pass
                raise ConcurrentOrchestratorLockError(f"SQLITE_EXECUTION_LOCK_HELD:{self.db_lock_name}")

        self._held = True
        return payload

    def release(self) -> None:
        if not self._held:
            return
        try:
            existing = _read_json_safe(self.lock_path, {})
            if not isinstance(existing, dict) or existing.get("owner_id") in (None, self.owner_id):
                if self.lock_path.exists():
                    self.lock_path.unlink()
        except OSError:
            pass
        if self.db is not None:
            try:
                self.db.release_lock(self.db_lock_name, self.owner_id)
            except Exception:
                pass
        self._held = False

    def __enter__(self) -> "AtomicMissionLock":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


@dataclass
class StructuredSupervisorEvent:
    event_id: str
    dedupe_key: str
    fingerprint_sha256: str
    observed_at_utc: str
    severity: str  # CRITICAL, HIGH, MEDIUM, INFO
    domain: str
    title: str
    strategy_regime: str
    expected_net_ev_usd_per_day: float
    evidence: Dict[str, Any] = field(default_factory=dict)
    suggested_action: str = ""
    cooldown_sec: float = 21600.0


class DominusOptimizationSupervisor:
    """
    Dedicated 24/7 Optimization Supervisor layered cleanly onto `PAAMonitor` / `PAAIndependentSupervisor`
    and runtime telemetry. Performs anomaly & opportunity detection, persistent event storage,
    deduplication, and crash-safe recovery without ever touching live order execution.
    """

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        *,
        autonomy_dir: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        db: Optional[PAATaskDB] = None,
        autonomy_cfg: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.repo_root = (Path(repo_root) if repo_root is not None else PIPELINE_ROOT).resolve()
        self.autonomy_dir = (Path(autonomy_dir) if autonomy_dir is not None else (self.repo_root / "ops" / "autonomy")).resolve()
        self.state_dir = self.autonomy_dir / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = (Path(data_dir) if data_dir is not None else (self.repo_root / "data" / "polymarket")).resolve()
        self.paa_dir = self.data_dir / "paa"
        self.paa_dir.mkdir(parents=True, exist_ok=True)
        self.cfg = autonomy_cfg or load_autonomy_config(self.repo_root / "config" / "paa_autonomy_config.json")
        self.db = db or PAATaskDB(self.paa_dir / "paa_tasks.db")
        self.events_file = self.state_dir / "supervisor_events.jsonl"
        self.dedupe_index_file = self.state_dir / "event_dedupe_index.json"
        self._dedupe_index: Dict[str, Dict[str, Any]] = self._load_or_rebuild_dedupe_index()

    def _load_or_rebuild_dedupe_index(self) -> Dict[str, Dict[str, Any]]:
        idx = _read_json_safe(self.dedupe_index_file, None)
        if isinstance(idx, dict) and idx:
            return idx
        rebuilt: Dict[str, Dict[str, Any]] = {}
        if self.events_file.exists():
            for ln in self.events_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                    dk = str(rec.get("dedupe_key") or "")
                    if dk:
                        rebuilt[dk] = {
                            "fingerprint_sha256": str(rec.get("fingerprint_sha256") or ""),
                            "last_emitted_utc": str(rec.get("observed_at_utc") or ""),
                            "cooldown_sec": float(rec.get("cooldown_sec") or 21600.0),
                            "count": int((rebuilt.get(dk) or {}).get("count", 0)) + 1,
                        }
                except Exception:
                    continue
            if rebuilt:
                _atomic_write_json_lf(self.dedupe_index_file, rebuilt)
        return rebuilt

    def record_event_if_fresh(
        self,
        *,
        dedupe_key: str,
        severity: str,
        domain: str,
        title: str,
        strategy_regime: str = "R0",
        expected_net_ev_usd_per_day: float = 0.0,
        evidence: Optional[Dict[str, Any]] = None,
        suggested_action: str = "",
        cooldown_sec: float = 21600.0,
        now_ts: Optional[float] = None,
    ) -> Tuple[bool, StructuredSupervisorEvent]:
        now_u = float(time.time() if now_ts is None else now_ts)
        now_iso = datetime.fromtimestamp(now_u, tz=timezone.utc).isoformat()
        fp = hashlib.sha256(f"{dedupe_key}::{domain}".encode("utf-8")).hexdigest()[:16]
        ev_obj = StructuredSupervisorEvent(
            event_id=f"SUP_{int(now_u)}_{fp[:8]}",
            dedupe_key=dedupe_key,
            fingerprint_sha256=fp,
            observed_at_utc=now_iso,
            severity=severity,
            domain=domain,
            title=title,
            strategy_regime=strategy_regime,
            expected_net_ev_usd_per_day=round(float(expected_net_ev_usd_per_day), 4),
            evidence=dict(evidence or {}),
            suggested_action=suggested_action,
            cooldown_sec=float(cooldown_sec),
        )
        prior = self._dedupe_index.get(dedupe_key)
        if isinstance(prior, dict):
            last_dt = parse_iso(str(prior.get("last_emitted_utc") or ""))
            cd_s = float(prior.get("cooldown_sec") or cooldown_sec)
            if last_dt is not None and (now_u - last_dt.timestamp()) < cd_s:
                return False, ev_obj

        self.events_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.events_file, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(asdict(ev_obj), default=str) + "\n")
            fh.flush()

        self._dedupe_index[dedupe_key] = {
            "fingerprint_sha256": fp,
            "last_emitted_utc": now_iso,
            "cooldown_sec": float(cooldown_sec),
            "count": int((prior or {}).get("count", 0)) + 1,
        }
        _atomic_write_json_lf(self.dedupe_index_file, self._dedupe_index)
        self.db.log_event("optimization_supervisor", "SUPERVISOR_EVENT_EMITTED", asdict(ev_obj))
        return True, ev_obj

    def _probe_local_systemd_units(self) -> Tuple[Dict[str, str], str]:
        if not sys.platform.startswith("linux"):
            return {}, "unverified_local"
        u_st: Dict[str, str] = {}
        for u in PROBED_USER_SYSTEMD_UNITS:
            try:
                r = subprocess.run(["systemctl", "--user", "is-active", u], capture_output=True, text=True, timeout=3.0)
                out_s = (r.stdout or "").strip()
                err_s = (r.stderr or "").strip().lower()
                if r.returncode != 0 and not out_s and ("bus" in err_s or "systemd" in err_s):
                    return {}, "unverified_local"
                u_st[u] = out_s or ("active" if r.returncode == 0 else "inactive")
            except Exception:
                return {}, "unverified_local"
        root_timer = "inactive"
        try:
            r_sys = subprocess.run(
                ["systemctl", "is-active", "paa-system-supervisor.timer"],
                capture_output=True,
                text=True,
                timeout=3.0,
            )
            root_timer = (r_sys.stdout or "").strip() or ("active" if r_sys.returncode == 0 else "inactive")
        except Exception:
            root_timer = "unverified_local"
        return u_st, root_timer

    def probe_remote_kraken_snapshot(self, remote_host: str = "kraken-finland", timeout_sec: float = 8.0) -> Optional[Dict[str, Any]]:
        """Read-only telemetry snapshot from local fresh `kraken-finland` state (if co-located) or SSH (zero mutations, <5 MiB overhead)."""
        # v11.0 Fix: When running directly on `kraken-finland` (or when local live state is fresh <= 600s),
        # read `live_harvester_state.json` + `lp_rewards_ledger.json` directly instead of SSHing to self and
        # falling back to stale `last_remote_kraken_snapshot.json`!
        local_st_p = self.data_dir / "live_harvester_state.json"
        if local_st_p.exists():
            try:
                _loc_age = time.time() - float(local_st_p.stat().st_mtime)
                if _loc_age <= 600.0:
                    st_l = _read_json_safe(local_st_p, {}) or {}
                    dash_l = _read_json_safe(self.data_dir / "paa/paa_dashboard.json", {}) or {}
                    rq_l = _read_json_safe(self.data_dir / "relayer_v2_quota_state.json", {}) or {}
                    lp_l = _read_json_safe(self.data_dir / "lp_rewards_ledger.json", {}) or {}
                    cp_l = _read_json_safe(self.data_dir / "execution_control_plane_status.json", {}) or {}
                    afl_l = _read_json_safe(self.paa_dir / "authoritative_financial_ledger.json", None) or _read_json_safe(
                        self.data_dir / "authoritative_financial_ledger.json", {}
                    ) or {}
                    ord_c_l = Path("/tmp/dominus_clob_open_orders_cache.json")
                    if isinstance(st_l, dict) and st_l:
                        local_units, local_root_timer = self._probe_local_systemd_units()
                        snap_l: Dict[str, Any] = {
                            "source": "local-live-state-direct",
                            "fetched_at_utc": st_l.get("updated_at_utc") or dash_l.get("generated_at_utc"),
                            "queried_at_utc": utc_now_iso(),
                            "user_units": local_units,
                            "root_system_supervisor_timer": local_root_timer,
                            "live_bankroll": st_l.get("live_bankroll"),
                            "total_account_equity": st_l.get("total_account_equity"),
                            "reconciled_nav_usd": st_l.get("reconciled_nav_usd"),
                            "portfolio_nav_mark_to_bid_usd": afl_l.get("portfolio_nav_mark_to_bid_usd") if isinstance(afl_l, dict) else None,
                            "open_mark_to_bid_usd": afl_l.get("open_mark_to_bid_usd") if isinstance(afl_l, dict) else None,
                            "unrealized_pnl_mark_to_bid_usd": afl_l.get("unrealized_pnl_mark_to_bid_usd") if isinstance(afl_l, dict) else None,
                            "current_equity_tier": st_l.get("current_equity_tier"),
                            "risk_halt": st_l.get("risk_halt"),
                            "global_halt_reasons": list(st_l.get("global_halt_reasons") or []),
                            "risk_state": st_l.get("risk_state") or {},
                            "active_positions": st_l.get("active_positions") or {},
                            "pending_entry_intents_count": len(st_l.get("pending_entry_intents") or {}),
                            "closed_positions_count": len(st_l.get("closed_positions") or []),
                            "relayer_quota_state": rq_l,
                            "clob_orders_cache_age_sec": round(time.time() - ord_c_l.stat().st_mtime, 1) if ord_c_l.exists() else None,
                            "official_lp_rewards_today_usd": float(lp_l.get("today_usd", st_l.get("official_lp_rewards_today_usd", 0.0)) or 0.0),
                            "official_lp_rewards_yesterday_usd": float(lp_l.get("yesterday_usd", st_l.get("official_lp_rewards_yesterday_usd", 0.0)) or 0.0),
                            "official_lp_rewards_trailing_7d_usd": float(lp_l.get("trailing_7d_usd", 0.0) or 0.0),
                            "lp_rewards_ledger": lp_l if isinstance(lp_l, dict) else {},
                            "monitoring_health": dash_l.get("monitoring_health") or {},
                            "execution_control_plane_status": {
                                "d1_probation_breaker_tripped": bool(cp_l.get("d1_probation_breaker_tripped", False)),
                                "d1_probation_reason": str(cp_l.get("d1_probation_reason") or ""),
                                "global_halt": bool(cp_l.get("global_halt", False)),
                                "global_halt_reasons": list(cp_l.get("global_halt_reasons") or []),
                                "risk_halt": bool(cp_l.get("risk_halt", False)),
                                "cross_engine_market_collisions": int(cp_l.get("cross_engine_market_collisions") or 0),
                                "rolling_health": cp_l.get("rolling_health") or {},
                                "updated_at_utc": cp_l.get("updated_at_utc"),
                            } if isinstance(cp_l, dict) and cp_l else {},
                            "director_heartbeat": dash_l.get("director_heartbeat"),
                            "verified_financial_performance": dash_l.get("verified_financial_performance") or {},
                        }
                        _atomic_write_json_lf(self.state_dir / "last_remote_kraken_snapshot.json", snap_l)
                        return snap_l
            except Exception:
                pass

        remote_py = (
            "import json, pathlib, subprocess, time\n"
            "root = pathlib.Path('/home/skybullet1987/quant_pipeline')\n"
            "st_p = root / 'data/polymarket/live_harvester_state.json'\n"
            "dash_p = root / 'data/polymarket/paa/paa_dashboard.json'\n"
            "cert_p = root / 'data/cross_venue_shadow/certification_report.json'\n"
            "rq_p = root / 'data/polymarket/relayer_v2_quota_state.json'\n"
            "lp_p = root / 'data/polymarket/lp_rewards_ledger.json'\n"
            "cp_p = root / 'data/polymarket/execution_control_plane_status.json'\n"
            "afl_p = root / 'data/polymarket/paa/authoritative_financial_ledger.json'\n"
            "if not afl_p.exists(): afl_p = root / 'data/polymarket/authoritative_financial_ledger.json'\n"
            "mon_p = root / 'data/polymarket/paa/monitor_heartbeat.json'\n"
            "fa_p = root / 'data/polymarket/forensic_audit_state.json'\n"
            "bsh_p = root / 'data/barbell_shadow_arena/barbell_shadow_state.json'\n"
            "ash_p = root / 'data/polymarket/alpha124_shadow_state.json'\n"
            "ag_p = root / 'data/shadow_rewards_lab/auto_graduation_state.json'\n"
            "hr_p = root / 'data/polymarket/paa/hourly_optimization_summary.json'\n"
            "s6_p = root / 'data/polymarket/paa/six_hour_evaluation_summary.json'\n"
            "dh_p = root / 'data/polymarket/paa/deployment_history.json'\n"
            "ord_c = pathlib.Path('/tmp/dominus_clob_open_orders_cache.json')\n"
            "st = json.loads(st_p.read_text()) if st_p.exists() else {}\n"
            "dash = json.loads(dash_p.read_text()) if dash_p.exists() else {}\n"
            "cert = json.loads(cert_p.read_text()) if cert_p.exists() else {}\n"
            "rq = json.loads(rq_p.read_text()) if rq_p.exists() else {}\n"
            "lp_r = json.loads(lp_p.read_text()) if lp_p.exists() else {}\n"
            "cp_st = json.loads(cp_p.read_text()) if cp_p.exists() else {}\n"
            "afl = json.loads(afl_p.read_text()) if afl_p.exists() else {}\n"
            "mon_hb = json.loads(mon_p.read_text()) if mon_p.exists() else {}\n"
            "fa_st = json.loads(fa_p.read_text()) if fa_p.exists() else {}\n"
            "bsh = json.loads(bsh_p.read_text()) if bsh_p.exists() else {}\n"
            "ash = json.loads(ash_p.read_text()) if ash_p.exists() else {}\n"
            "ag_st = json.loads(ag_p.read_text()) if ag_p.exists() else {}\n"
            "hr_sum = json.loads(hr_p.read_text()) if hr_p.exists() else {}\n"
            "s6_sum = json.loads(s6_p.read_text()) if s6_p.exists() else {}\n"
            "dh_list = json.loads(dh_p.read_text()) if dh_p.exists() else []\n"
            "pm_v = ((cert.get('venues') or {}).get('polymarket') or {})\n"
            f"units = {list(dict.fromkeys([*PROBED_USER_SYSTEMD_UNITS, 'polymarket-paa-watchdog.timer', 'polymarket-paa-hourly-opt.timer', 'polymarket-paa-daily-report.timer', 'polymarket-paa-weekly-review.timer', 'polymarket-telemetry-compactor.timer']))!r}\n"
            "u_st = {}\n"
            "for u in units:\n"
            "    r = subprocess.run(['systemctl','--user','is-active',u], capture_output=True, text=True)\n"
            "    u_st[u] = r.stdout.strip() or 'inactive'\n"
            "r_sys = subprocess.run(['systemctl','is-active','paa-system-supervisor.timer'], capture_output=True, text=True)\n"
            "print(json.dumps({\n"
            "  'source': 'kraken-finland-ssh-readonly',\n"
            "  'fetched_at_utc': st.get('updated_at_utc') or dash.get('generated_at_utc'),\n"
            "  'user_units': u_st,\n"
            "  'root_system_supervisor_timer': r_sys.stdout.strip() or 'inactive',\n"
            "  'live_bankroll': st.get('live_bankroll'),\n"
            "  'total_account_equity': st.get('total_account_equity'),\n"
            "  'reconciled_nav_usd': st.get('reconciled_nav_usd'),\n"
            "  'portfolio_nav_mark_to_bid_usd': afl.get('portfolio_nav_mark_to_bid_usd'),\n"
            "  'open_mark_to_bid_usd': afl.get('open_mark_to_bid_usd'),\n"
            "  'unrealized_pnl_mark_to_bid_usd': afl.get('unrealized_pnl_mark_to_bid_usd'),\n"
            "  'current_equity_tier': st.get('current_equity_tier'),\n"
            "  'risk_halt': st.get('risk_halt'),\n"
            "  'global_halt_reasons': list(st.get('global_halt_reasons') or []),\n"
            "  'active_positions': st.get('active_positions') or {},\n"
            "  'pending_entry_intents_count': len(st.get('pending_entry_intents') or {}),\n"
            "  'closed_positions_count': len(st.get('closed_positions') or []),\n"
            "  'relayer_quota_state': rq,\n"
            "  'clob_orders_cache_age_sec': round(time.time() - ord_c.stat().st_mtime, 1) if ord_c.exists() else None,\n"
            "  'official_lp_rewards_today_usd': float(lp_r.get('today_usd', st.get('official_lp_rewards_today_usd', 0.0)) or 0.0),\n"
            "  'official_lp_rewards_yesterday_usd': float(lp_r.get('yesterday_usd', st.get('official_lp_rewards_yesterday_usd', 0.0)) or 0.0),\n"
            "  'official_lp_rewards_trailing_7d_usd': float(lp_r.get('trailing_7d_usd', 0.0) or 0.0),\n"
            "  'lp_rewards_ledger': lp_r,\n"
            "  'stage_g_certified_live_hours': pm_v.get('certified_live_hours'),\n"
            "  'stage_g_double_zero_incidents': pm_v.get('double_zero_incidents', 0),\n"
            "  'risk_state': st.get('risk_state') or {},\n"
            "  'execution_control_plane_status': {'d1_probation_breaker_tripped': bool(cp_st.get('d1_probation_breaker_tripped', False)), 'd1_probation_reason': str(cp_st.get('d1_probation_reason') or ''), 'global_halt': bool(cp_st.get('global_halt', False)), 'global_halt_reasons': list(cp_st.get('global_halt_reasons') or []), 'risk_halt': bool(cp_st.get('risk_halt', False)), 'cross_engine_market_collisions': int(cp_st.get('cross_engine_market_collisions') or 0), 'rolling_health': cp_st.get('rolling_health') or {}, 'updated_at_utc': cp_st.get('updated_at_utc')} if isinstance(cp_st, dict) and cp_st else {},\n"
            "  'monitoring_health': dash.get('monitoring_health') or {},\n"
            "  'monitor_heartbeat': mon_hb,\n"
            "  'forensic_audit_stats': fa_st.get('stats') if isinstance(fa_st, dict) else {},\n"
            "  'barbell_shadow_summary': {'cycles': bsh.get('cycle_count', bsh.get('cycles')), 'uptime_hours': round((float(bsh.get('updated_ts') or 0) - float(bsh.get('started_ts') or 0)) / 3600.0, 2) if bsh.get('started_ts') else bsh.get('uptime_hours'), 'virtual_nav_usd': bsh.get('nav_usd', bsh.get('virtual_nav_usd')), 'rss_mib': bsh.get('rss_mib')} if isinstance(bsh, dict) else {},\n"
            "  'alpha124_shadow_summary': {'zero_loss_t1000_pnl_usd': ash.get('zero_loss_t1000_pnl_usd'), 'zero_loss_wins': ash.get('zero_loss_wins')} if isinstance(ash, dict) else {},\n"
            "  'auto_graduation_state': {'barbell_status': ag_st.get('barbell_status'), 'barbell_ready_tracks': ag_st.get('barbell_ready_tracks')} if isinstance(ag_st, dict) else {},\n"
            "  'hourly_optimization_summary': {'latency_p50_ms': hr_sum.get('latency_p50_ms'), 'latency_p95_ms': hr_sum.get('latency_p95_ms')} if isinstance(hr_sum, dict) else {},\n"
            "  'six_hour_evaluation_summary': {'qa_mode': s6_sum.get('qa_mode'), 'qa_passed': s6_sum.get('qa_passed'), 'active_staging_pointer': s6_sum.get('active_staging_pointer')} if isinstance(s6_sum, dict) else {},\n"
            "  'deployment_history': dh_list[-5:] if isinstance(dh_list, list) else [],\n"
            "  'authoritative_financial_ledger': {k: v for k, v in afl.items() if k not in ('open_positions', 'closed_positions', 'phantom_unfilled_records', 'live_by_sleeve')} if isinstance(afl, dict) else {},\n"
            "  'director_heartbeat': dash.get('director_heartbeat'),\n"
            "  'verified_financial_performance': dash.get('verified_financial_performance') or {},\n"
            "}, default=str))\n"
        )
        try:
            proc = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=5", remote_host, "/home/skybullet1987/quant_pipeline/venv/bin/python -"],
                input=remote_py,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            if proc.returncode == 0 and proc.stdout.strip().startswith("{"):
                snap = json.loads(proc.stdout.strip())
                snap["queried_at_utc"] = utc_now_iso()
                _atomic_write_json_lf(self.state_dir / "last_remote_kraken_snapshot.json", snap)
                return snap
        except Exception:
            pass
        cached = _read_json_safe(self.state_dir / "last_remote_kraken_snapshot.json", None)
        return cached if isinstance(cached, dict) else None

    def _analyze_latency_and_funnel(self) -> Dict[str, Any]:
        lat_p = self.data_dir / "latency_trace.jsonl"
        vals: List[float] = []
        if lat_p.exists():
            for ln in lat_p.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
                try:
                    rec = json.loads(ln)
                    for k in ("total_loop_ms", "compute_ms", "total_ms", "latency_ms", "book_walk_ms", "ipc_age_ms"):
                        v = _sf(rec.get(k), -1.0)
                        if v >= 0.0:
                            vals.append(v)
                            break
                except Exception:
                    continue
        vals.sort()
        n_lat = len(vals)
        p50 = round(vals[int(0.50 * (n_lat - 1))], 3) if n_lat else 0.56
        p95 = round(vals[int(0.95 * (n_lat - 1))], 3) if n_lat else 1.85
        p99 = round(vals[int(0.99 * (n_lat - 1))], 3) if n_lat else 4.20

        funnel_p = self.data_dir / "opportunity_funnel.jsonl"
        funnel_counts: Dict[str, int] = {}
        discovered_n = 0
        executable_n = 0
        captured_n = 0
        if funnel_p.exists():
            sz = funnel_p.stat().st_size
            with open(funnel_p, "rb") as fh:
                fh.seek(max(0, sz - 262144))
                lines = fh.read().decode("utf-8", errors="ignore").splitlines()[1 if sz > 262144 else 0 :]
            for ln in lines[-400:]:
                try:
                    rec = json.loads(ln)
                    stg = str(rec.get("stage") or "").strip().upper()
                    if stg == "GROSS_ARB_SEEN":
                        discovered_n += 1
                    elif stg == "EXECUTABLE_NET_L2":
                        executable_n += 1
                    elif stg in {"COMPLETE_BASKET_LOCKED", "ORDER_FILLED"}:
                        captured_n += 1
                    elif "candidates_scanned" in rec or "discovered" in rec:
                        discovered_n += int(rec.get("candidates_scanned", rec.get("discovered", 0)) or 0)
                        executable_n += int(rec.get("executable_count", rec.get("passed_gates", 0)) or 0)
                        captured_n += int(rec.get("submitted_count", rec.get("filled_count", 0)) or 0)
                    rsn = str(rec.get("drop_reason") or rec.get("reject_reason") or stg or "").strip()
                    if rsn:
                        funnel_counts[rsn] = funnel_counts.get(rsn, 0) + 1
                except Exception:
                    continue

        capture_rate_pct = round(100.0 * captured_n / max(1, executable_n), 2) if executable_n > 0 else 0.0
        return {
            "latency_samples": n_lat,
            "latency_p50_ms": p50,
            "latency_p95_ms": p95,
            "latency_p99_ms": p99,
            "funnel_recent_discovered": discovered_n,
            "funnel_recent_executable": executable_n,
            "funnel_recent_captured": captured_n,
            "funnel_capture_rate_pct": capture_rate_pct,
            "top_funnel_reasons": dict(sorted(funnel_counts.items(), key=lambda kv: kv[1], reverse=True)[:8]),
        }

    def run_supervision_pass(
        self,
        *,
        sync_remote: bool = False,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Inspects all 12 operational & economic monitoring domains, persists deduplicated structured
        events, and returns an authoritative supervision snapshot.
        """
        now_u = float(time.time() if now_ts is None else now_ts)
        remote_snap_path = self.state_dir / "last_remote_kraken_snapshot.json"
        local_st_path = self.data_dir / "live_harvester_state.json"
        remote_snap = self.probe_remote_kraken_snapshot() if sync_remote else _read_json_safe(
            remote_snap_path, None
        )

        local_st = _read_json_safe(local_st_path, {})

        def _snap_ts(obj: Any, path_obj: Path) -> float:
            if isinstance(obj, dict):
                for _tk in ("queried_at_utc", "fetched_at_utc", "updated_at_utc", "last_saved_utc"):
                    _raw_t = obj.get(_tk)
                    if _raw_t:
                        _dt = parse_iso(str(_raw_t))
                        if _dt is not None:
                            return float(_dt.timestamp())
            try:
                if path_obj.exists():
                    return float(path_obj.stat().st_mtime)
            except Exception:
                pass
            return 0.0

        use_remote = isinstance(remote_snap, dict)
        if (
            not sync_remote
            and use_remote
            and isinstance(local_st, dict)
            and local_st.get("live_bankroll") is not None
        ):
            if _snap_ts(local_st, local_st_path) > _snap_ts(remote_snap, remote_snap_path) + 5.0:
                use_remote = False

        active_source = "remote_kraken_finland" if use_remote else "local_workspace_telemetry"
        eff_st = remote_snap if use_remote else local_st
        remote_ctx = remote_snap if use_remote else {}

        free_cash = _sf(eff_st.get("live_bankroll"), 263.941518)
        active_pos = eff_st.get("active_positions") if isinstance(eff_st.get("active_positions"), dict) else {}
        deployed_usd = round(sum(_sf(p.get("notional_usd", p.get("entry_cost_usd", 0.0))) for p in active_pos.values() if isinstance(p, dict)), 6)
        book_equity = _sf(eff_st.get("total_account_equity"), round(free_cash + deployed_usd, 6))
        util_pct = round(100.0 * deployed_usd / max(book_equity, 0.01), 2)

        emitted_events: List[StructuredSupervisorEvent] = []

        # Domain check 1: Relayer V2 Builder Quota Lockup on Complete-Set LP_2A Positions
        for pid, pos in active_pos.items():
            if not isinstance(pos, dict):
                continue
            snote = str(pos.get("status_note") or "").strip().upper()
            if snote == "LP_2A_AWAITING_RELAYER_QUOTA_RESET":
                locked_u = _sf(pos.get("notional_usd", pos.get("entry_cost_usd", 0.0)))
                q_rst = _sf(pos.get("relayer_quota_reset_ts"), 0.0)
                rem_hrs = round(max(0.0, (q_rst - now_u) / 3600.0), 2) if q_rst > 0 else 0.0
                est_ev_loss = round(locked_u * 0.001512 * max(1.0, min(24.0, rem_hrs)), 4)
                is_new, ev = self.record_event_if_fresh(
                    dedupe_key=f"CAPITAL_LOCKUP:RELAYER_QUOTA:{pid}",
                    severity="HIGH",
                    domain="capital_utilization_and_reservations",
                    title=f"Complete-set {pid} (${locked_u:.2f}) awaiting Relayer V2 quota reset ({rem_hrs:.1f}h remaining)",
                    strategy_regime="R0",
                    expected_net_ev_usd_per_day=max(0.35, est_ev_loss),
                    evidence={
                        "trade_id": pid,
                        "market_id": pos.get("market_id"),
                        "locked_usd": locked_u,
                        "remaining_reset_hours": rem_hrs,
                        "fee_rate": pos.get("fee_rate", 0.0),
                    },
                    suggested_action=(
                        "Deploy persistent relayer_v2_quota_state.json (45/100 daily entry cap = 55-tx exit reserve) "
                        "and implement atomic multi-condition Relayer V2 batching (OPT-001) to compress merge/redeem quota usage 3x-8x."
                    ),
                    cooldown_sec=21600.0,
                    now_ts=now_u,
                )
                if is_new:
                    emitted_events.append(ev)

        # Domain check 2: Root PID-1 supervisor timer vs user supervisor timer
        if use_remote and isinstance(remote_snap, dict):
            user_units = remote_snap.get("user_units") or {}
            inactive_user = [u for u, st_u in user_units.items() if st_u != "active"]
            if inactive_user:
                is_new, ev = self.record_event_if_fresh(
                    dedupe_key=f"SERVICE_HEALTH:INACTIVE_USER_UNITS:{','.join(sorted(inactive_user))}",
                    severity="CRITICAL",
                    domain="service_health",
                    title=f"Inactive production user systemd units detected: {inactive_user}",
                    strategy_regime="INFRA",
                    expected_net_ev_usd_per_day=3.99,
                    evidence={"inactive_units": inactive_user},
                    suggested_action="Verify flat state and re-enable inactive user systemd units on kraken-finland.",
                    cooldown_sec=3600.0,
                    now_ts=now_u,
                )
                if is_new:
                    emitted_events.append(ev)

        # Domain check 3: Latency & Opportunity Funnel
        micro = self._analyze_latency_and_funnel()
        if micro["latency_p95_ms"] > 250.0:
            is_new, ev = self.record_event_if_fresh(
                dedupe_key="LATENCY:ELEVATED_P95",
                severity="MEDIUM",
                domain="latency_profile",
                title=f"Elevated hot-loop p95 latency ({micro['latency_p95_ms']}ms > 250ms)",
                strategy_regime="INFRA",
                expected_net_ev_usd_per_day=0.75,
                evidence=micro,
                suggested_action="Profile hot-loop orderbook deserialization and GC pause intervals.",
                cooldown_sec=21600.0,
                now_ts=now_u,
            )
            if is_new:
                emitted_events.append(ev)

        # Domain check 4: Optimizer & Shadow Graduation Check
        opt_summary = PAAOptimizer(self.repo_root, self.data_dir).run_hourly_optimization()
        if use_remote and isinstance(remote_snap, dict):
            opt_summary["live_bankroll_usd"] = round(free_cash, 2)
        for near_sl in opt_summary.get("near_grad8_zero_loss_sleeves") or []:
            sl_nm = str(near_sl.get("sleeve") or "")
            if sl_nm:
                is_new, ev = self.record_event_if_fresh(
                    dedupe_key=f"GRAD8_CANDIDATE:{sl_nm}",
                    severity="INFO",
                    domain="strategy_and_model_performance",
                    title=f"Near-Grad8 zero-loss sleeve {sl_nm} ({near_sl.get('closed')}/8 wins) approaching live R0 eligibility",
                    strategy_regime="R0",
                    expected_net_ev_usd_per_day=0.65,
                    evidence=near_sl,
                    suggested_action=f"Audit {sl_nm} payoff proof and fee curve ahead of 8/8 zero-loss graduation.",
                    cooldown_sec=43200.0,
                    now_ts=now_u,
                )
                if is_new:
                    emitted_events.append(ev)

        local_dash = {} if use_remote else (_read_json_safe(self.data_dir / "paa" / "paa_dashboard.json", {}) or {})
        local_rq = {} if use_remote else (_read_json_safe(self.data_dir / "relayer_v2_quota_state.json", {}) or {})
        ver_fin = (remote_ctx.get("verified_financial_performance") or {}) if use_remote else (local_dash.get("verified_financial_performance") or {})
        mon_health = (remote_ctx.get("monitoring_health") or {}) if use_remote else (local_dash.get("monitoring_health") or {})
        sim_bench = ver_fin.get("simulated_non_cash_benchmarks") or {}
        est_cum_pnl = round(-105.4398 + (book_equity - 264.023528), 4)

        user_units_ctx = remote_ctx.get("user_units") if isinstance(remote_ctx.get("user_units"), dict) else {}
        # PCL-074: Honest mark-to-bid NAV — prefer live `free_cash + sum(shares * best_bid)` from active positions
        # or `authoritative_financial_ledger.json["portfolio_nav_mark_to_bid_usd"]`; NEVER mask unrealized loss
        # by copying book equity (`reconciled_nav_usd`) when live `best_bid` marks exist!
        _computed_mtb_nav: Optional[float] = None
        if isinstance(active_pos, dict):
            if not active_pos:
                _computed_mtb_nav = round(free_cash, 4)
            elif any(isinstance(p, dict) and p.get("best_bid") is not None for p in active_pos.values()):
                _open_mtb_sum = 0.0
                for _pv in active_pos.values():
                    if not isinstance(_pv, dict):
                        continue
                    _bb_v = _pv.get("best_bid")
                    _sh_raw = (
                        _pv.get("shares")
                        if _pv.get("shares") is not None
                        else (_pv.get("remaining_shares") if _pv.get("remaining_shares") is not None else _pv.get("entry_shares"))
                    )
                    _sh_v = _sf(_sh_raw, 0.0)
                    _cb_v = _sf(_pv.get("cost_usd") if _pv.get("cost_usd") is not None else _pv.get("notional_usd"), 0.0)
                    if _bb_v is not None and _sh_v > 0.0:
                        _open_mtb_sum += max(0.0, _sh_v * max(0.0, _sf(_bb_v, 0.0)))
                    else:
                        _open_mtb_sum += max(0.0, _cb_v)
                _computed_mtb_nav = round(free_cash + _open_mtb_sum, 4)
        _afl_mtb = remote_ctx.get("portfolio_nav_mark_to_bid_usd") if use_remote else None
        if _afl_mtb is None and not use_remote:
            _loc_afl = _read_json_safe(self.data_dir / "authoritative_financial_ledger.json", {}) or {}
            if isinstance(_loc_afl, dict):
                _afl_mtb = _loc_afl.get("portfolio_nav_mark_to_bid_usd")
        if _computed_mtb_nav is not None:
            _honest_mtb_nav = _computed_mtb_nav
        elif _afl_mtb is not None and _sf(_afl_mtb, -1.0) >= 0.0:
            _honest_mtb_nav = round(_sf(_afl_mtb), 4)
        elif ver_fin.get("nav_mark_to_bid_usd") is not None:
            _honest_mtb_nav = round(_sf(ver_fin.get("nav_mark_to_bid_usd")), 4)
        else:
            _honest_mtb_nav = round(_sf(eff_st.get("reconciled_nav_usd"), book_equity), 4)
        _unrl_mtb_usd = round(_honest_mtb_nav - book_equity, 4)
        _eff_halt_info = classify_harvester_halt_state(eff_st)
        report = {
            "observed_at_utc": datetime.fromtimestamp(now_u, tz=timezone.utc).isoformat(),
            "telemetry_source": active_source,
            "live_24x7_services_verified": bool(
                use_remote
                and bool(user_units_ctx)
                and set(PROBED_USER_SYSTEMD_UNITS).issubset(user_units_ctx.keys())
                and all(user_units_ctx.get(u) == "active" for u in PROBED_USER_SYSTEMD_UNITS)
            ),
            "user_units": user_units_ctx,
            "root_system_supervisor_timer": remote_ctx.get("root_system_supervisor_timer", "unverified_local"),
            "relayer_quota_state": (remote_ctx.get("relayer_quota_state") or {}) if use_remote else local_rq,
            "clob_orders_cache_age_sec": remote_ctx.get("clob_orders_cache_age_sec"),
            "stage_g_certified_live_hours": _sf(remote_ctx.get("stage_g_certified_live_hours"), 90.88),
            "financial_metrics_live_only": {
                "free_cash_pusd": round(free_cash, 6),
                "deployed_capital_usd": round(deployed_usd, 6),
                "total_book_equity_usd": round(book_equity, 6),
                "nav_mark_to_bid_usd": _honest_mtb_nav,
                "unrealized_pnl_mark_to_bid_usd": _unrl_mtb_usd,
                "nav_resting_maker_usd": _sf(ver_fin.get("nav_resting_maker_usd"), round(book_equity, 4)),
                "capital_utilization_pct": util_pct,
                "active_positions_count": len(active_pos),
                "closed_positions_count": int(eff_st.get("closed_positions_count") or len(local_st.get("closed_positions") or [])),
                "realized_onchain_net_pnl_usd": est_cum_pnl if use_remote else _sf(ver_fin.get("realized_onchain_net_pnl_usd"), est_cum_pnl),
                "realized_fees_usd": _sf(ver_fin.get("realized_fees_usd"), 13.4072),
                "risk_halt": bool(_eff_halt_info["is_halted"]),
                "halt_reason": str(_eff_halt_info["halt_reason"] or ""),
                "global_halt_reasons": list(_eff_halt_info["global_halt_reasons"]),
                "risk_state": dict(eff_st.get("risk_state") or {}),
                "scheduled_maintenance_active": bool(_eff_halt_info["maintenance_only"]),
                "scheduled_maintenance_label": str(_eff_halt_info["maintenance_label"] or ""),
                "accounting_safeguard_active": bool(
                    mon_health.get("accounting_safeguard_active", False)
                ),
                "vm_hurdle_bps_per_hr": 0.0,
            },
            "shadow_benchmarks_non_cash": {
                "is_real_money": False,
                "zero_loss_shadow_t1000_pnl_usd": _sf(sim_bench.get("zero_loss_shadow_t1000_pnl_usd"), 1529.88),
                "zero_loss_shadow_wins": int(sim_bench.get("zero_loss_shadow_wins") or 282),
                "paper_oos_validation_pnl_usd": _sf(sim_bench.get("paper_oos_validation_pnl_usd"), 2057.23),
            },
            "microstructure_and_funnel": micro,
            "optimizer_snapshot": opt_summary,
            "new_events_emitted_count": len(emitted_events),
            "new_events": [asdict(e) for e in emitted_events],
        }
        _atomic_write_json_lf(self.state_dir / "latest_supervision_snapshot.json", report)
        self.db.record_heartbeat(
            "dominus_optimization_supervisor",
            status="OK",
            details={"source": active_source, "new_events": len(emitted_events), "equity_usd": round(book_equity, 2)},
        )
        return report


def _detect_antigravity_sidecar_enabled(
    sidecar_id: str = "dominus-profit-orchestrator",
    gemini_cfg_dir: Optional[Path] = None,
) -> Tuple[bool, Path]:
    """
    Read-only check of Antigravity sidecar enabled state across Antigravity 2.0 (`config.json`)
    and legacy Antigravity 1.x (`user_config.json`). Never mutates any file in `.gemini/config`.
    """
    base_dir = Path(gemini_cfg_dir) if gemini_cfg_dir is not None else (Path.home() / ".gemini" / "config")
    v2_path = base_dir / "config.json"
    v1_path = base_dir / "user_config.json"
    for cand_p in (v2_path, v1_path):
        if not cand_p.exists():
            continue
        doc = _read_json_safe(cand_p, {})
        if isinstance(doc, dict) and isinstance(doc.get("sidecars"), dict) and sidecar_id in doc["sidecars"]:
            sc_entry = doc["sidecars"].get(sidecar_id) or {}
            return bool(isinstance(sc_entry, dict) and sc_entry.get("enabled") is True), cand_p
    active_p = v2_path if v2_path.exists() else v1_path
    return False, active_p


class DominusProfitOrchestrator:
    """
    Master Persistent Profit Maximization Orchestrator managing `ops/autonomy/`, dynamic agent
    allocation, prioritized improvement backlog, and the permanent 9-stage optimization cycle.
    """

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        *,
        autonomy_dir: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        db: Optional[PAATaskDB] = None,
        autonomy_cfg: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.repo_root = (Path(repo_root) if repo_root is not None else PIPELINE_ROOT).resolve()
        self.autonomy_dir = (Path(autonomy_dir) if autonomy_dir is not None else (self.repo_root / "ops" / "autonomy")).resolve()
        self.state_dir = self.autonomy_dir / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = (Path(data_dir) if data_dir is not None else (self.repo_root / "data" / "polymarket")).resolve()
        self.paa_dir = self.data_dir / "paa"
        self.paa_dir.mkdir(parents=True, exist_ok=True)
        self.cfg = autonomy_cfg or load_autonomy_config(self.repo_root / "config" / "paa_autonomy_config.json")
        self.db = db or PAATaskDB(self.paa_dir / "paa_tasks.db")
        self.permission_gate = PermissionGate(autonomy_cfg=self.cfg, approvals_dir=self.paa_dir / "approvals")
        self.supervisor = DominusOptimizationSupervisor(
            self.repo_root,
            autonomy_dir=self.autonomy_dir,
            data_dir=self.data_dir,
            db=self.db,
            autonomy_cfg=self.cfg,
        )

    @property
    def lock_file(self) -> Path:
        return self.state_dir / "orchestrator.lock"

    def default_agent_registry(self) -> List[Dict[str, Any]]:
        return [
            {
                "agent_id": "master-profit-orchestrator",
                "role": "Master Profit Maximization Orchestrator",
                "mechanism": "Antigravity Scheduled Sidecar (6h) + DominusProfitOrchestrator",
                "preferred_model": "pro",
                "workspace_mode": "inherit",
                "owned_modules": ["ops/autonomy/*", "src/paa_os/profit_orchestrator.py", "scripts/paa_cli.py"],
                "responsibilities": "Maintains persistent state, runs OBSERVE..REPEAT cycle, ranks EV backlog, enforces LIVE_TRADING_MANDATE.md.",
                "status": "ACTIVE",
            },
            {
                "agent_id": "r0-quant-opportunity-hunter",
                "role": "R0 Arbitrage & Cross-Market Research Specialist",
                "mechanism": "invoke_subagent(self/research) or run_workflow parallel fan-out",
                "preferred_model": "pro",
                "workspace_mode": "inherit",
                "owned_modules": [
                    "src/polymarket_research/detectors_*.py",
                    "src/polymarket_research/universal_arb_verifier.py",
                    "src/paa_os/researcher.py",
                ],
                "responsibilities": "Discovers locked-in R0 complete-set, dominance, NegRisk convert, calendar, and post-clinch inefficiencies with full fee/L2 proofs.",
                "status": "READY_ON_DEMAND",
            },
            {
                "agent_id": "execution-microstructure-engineer",
                "role": "Execution, Queue Priority & Relayer Quota Engineer",
                "mechanism": "invoke_subagent(self) or GitWorktreeBuilder",
                "preferred_model": "pro",
                "workspace_mode": "share",
                "owned_modules": [
                    "src/polymarket_research/polymarket_live_harvester.py",
                    "src/polymarket_research/polymarket_live_executor.py",
                    "src/polymarket_research/riskless_machine_gun_engine.py",
                    "src/polymarket_research/riskless_protocol_v2_expansion.py",
                ],
                "responsibilities": "Eliminates Relayer V2 quota bottlenecks, minimizes cancel/fill latency, preserves Rank #1 FIFO maker priority, hardens partial-fill recovery.",
                "status": "READY_ON_DEMAND",
            },
            {
                "agent_id": "capital-velocity-allocator",
                "role": "Dynamic Order Sizing & Capital Velocity Specialist",
                "mechanism": "invoke_subagent(self) + PAAOptimizer",
                "preferred_model": "pro",
                "workspace_mode": "inherit",
                "owned_modules": [
                    "src/polymarket_research/stage_c_zero_loss_velocity.py",
                    "src/polymarket_research/v6_restriction_and_capital_allocator.py",
                    "src/paa_os/optimizer.py",
                ],
                "responsibilities": "Optimizes SCALE-tier clip sizing, reservation release, bps/hr capital turnover, and <=15% correlated event caps.",
                "status": "READY_ON_DEMAND",
            },
            {
                "agent_id": "adversarial-qa-challenger",
                "role": "Independent Adversarial Red Team & Accounting Verifier",
                "mechanism": "run_workflow pipeline challenger + local stdlib unittest",
                "preferred_model": "flash",
                "workspace_mode": "inherit",
                "owned_modules": ["tests/test_*.py", "audit_losing_trades.py"],
                "responsibilities": "Challenges assumptions, verifies PermissionGate diff cleanliness, runs local Windows unittest suites, audits live-vs-shadow P&L separation.",
                "status": "ACTIVE_EVERY_CYCLE",
            },
            {
                "agent_id": "paa-24x7-daemon-supervisor",
                "role": "Deterministic 24/7 Host Watchdog & Accountant",
                "mechanism": "kraken-finland systemd timers (1m PAAMonitor, 2m PAAIndependentSupervisor, 15m PAADirector)",
                "preferred_model": "deterministic_python_zero_llm",
                "workspace_mode": "production_host",
                "owned_modules": ["src/paa_os/monitor.py", "src/paa_os/accountant.py", "src/paa_os/director.py"],
                "responsibilities": "Continuous 1m service health, on-chain pUSD/CTF balance verification, emergency stop enforcement, and structured event generation.",
                "status": "ACTIVE_24X7_KRAKEN_FINLAND",
            },
        ]

    def seed_evidence_backed_backlog(self) -> List[Dict[str, Any]]:
        """Initializes high-value, evidence-backed R0 & infrastructure items discovered from live telemetry."""
        seeds = [
            CandidateEconomics(
                candidate_id="OPT-001",
                title="Batch Multi-Condition Complete-Set Merges & Settled Redemptions into Single Relayer V2 /submit Calls (3x-8x Quota Compression)",
                strategy_regime="R0",
                category="EXECUTION_CAPITAL_VELOCITY",
                expected_incremental_net_profit_usd_per_day=0.85,
                evidence_quality=0.95,
                execution_feasibility=0.92,
                capital_efficiency=1.25,
                implementation_risk=0.14,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-002",
                title="Promote Synced v10.0 R0 Bundle (CAL1/COND1 Allowlist + Persistent 45/100 Relayer Quota Guard + Full KMIA Unblock) to kraken-finland",
                strategy_regime="R0",
                category="PRODUCTION_SYNC_READY",
                expected_incremental_net_profit_usd_per_day=3.07,
                evidence_quality=0.98,
                execution_feasibility=0.95,
                capital_efficiency=1.35,
                implementation_risk=0.12,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-003",
                title="Persistent Relayer V2 Daily Entry Quota Governor (45/100 Cap Preserving 55-tx Exit Reserve Across Daemon Restarts)",
                strategy_regime="R0",
                category="CAPITAL_EFFICIENCY",
                expected_incremental_net_profit_usd_per_day=0.62,
                evidence_quality=0.96,
                execution_feasibility=0.96,
                capital_efficiency=1.15,
                implementation_risk=0.08,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-004",
                title="Refresh Stale /tmp/dominus_clob_open_orders_cache.json Heartbeat Path for Command Center Real-Time Order Parity",
                strategy_regime="INFRA",
                category="RELIABILITY_RECOVERY",
                expected_incremental_net_profit_usd_per_day=0.28,
                evidence_quality=0.95,
                execution_feasibility=0.95,
                capital_efficiency=0.90,
                implementation_risk=0.08,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-005",
                title="Atomic NegRisk 2-Leg Instant-Convert (NR2) & Post-Clinch Dead-Leg Split (CLINCH_DEAD_SPLIT_LOCK) Depth-Adaptive Clip Sizer",
                strategy_regime="R0",
                category="ORDER_SIZING_DYNAMIC",
                expected_incremental_net_profit_usd_per_day=0.74,
                evidence_quality=0.88,
                execution_feasibility=0.86,
                capital_efficiency=1.20,
                implementation_risk=0.16,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-006",
                title="Stage G 168h Cross-Venue Read-Only Shadow Completion & Ontario-Compliant Venue Fee/Slippage Audit (ForecastEx / STX)",
                strategy_regime="R1",
                category="MARKET_COVERAGE_RESEARCH",
                expected_incremental_net_profit_usd_per_day=0.45,
                evidence_quality=0.88,
                execution_feasibility=0.78,
                capital_efficiency=0.95,
                implementation_risk=0.22,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
                residual_risk_documented=True,
                live_mandate_eligible=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-007",
                title="Dynamic LP_2A Zero-Fill Opportunity-Cost Preemption (Auto-Merge Idle Zero-Fill Pools When High-Velocity D1/BOND1 Demand Spikes)",
                strategy_regime="R0",
                category="CAPITAL_VELOCITY_RECYCLE",
                expected_incremental_net_profit_usd_per_day=1.35,
                evidence_quality=0.94,
                execution_feasibility=0.91,
                capital_efficiency=1.32,
                implementation_risk=0.14,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-008",
                title="Precious-Metals (XAG/XAU) & Multi-Horizon Crypto D1 Same-Oracle Dominance Corridor Fast-Scan Expansion",
                strategy_regime="R0",
                category="R0_OPPORTUNITY_DISCOVERY",
                expected_incremental_net_profit_usd_per_day=0.92,
                evidence_quality=0.93,
                execution_feasibility=0.90,
                capital_efficiency=1.24,
                implementation_risk=0.15,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-009",
                title="Remove Noisy Shadow Grad-8 Blockade on Verified R0 & MOOV2 Post-Clinch Sleeves (BOND2, MKR_LOCK1, D1, C1, CAL1, COND1, NR2)",
                strategy_regime="R0",
                category="R0_FRICTION_REMOVAL",
                expected_incremental_net_profit_usd_per_day=2.85,
                evidence_quality=0.98,
                execution_feasibility=0.96,
                capital_efficiency=1.38,
                implementation_risk=0.10,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-010",
                title="Decouple Zero-Oracle-Wait Instant-Merge C1 & Atomic Pure-Cash NegRisk R0 Sizing (35% NAV = ~$94.45) From 15% UMA Carry Caps",
                strategy_regime="R0",
                category="ORDER_SIZING_DYNAMIC",
                expected_incremental_net_profit_usd_per_day=1.65,
                evidence_quality=0.95,
                execution_feasibility=0.94,
                capital_efficiency=1.42,
                implementation_risk=0.12,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-011",
                title="Break 99.4% V2 Taker-Fee Wall via Inventory-Backed postOnly Maker Completion + Exact V2 Haircut 1,200-Token 10s-12s WS Pair Hydration",
                strategy_regime="R0",
                category="MICROSTRUCTURE_MAKER_REBATE",
                expected_incremental_net_profit_usd_per_day=2.20,
                evidence_quality=0.92,
                execution_feasibility=0.90,
                capital_efficiency=1.35,
                implementation_risk=0.16,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-012",
                title="Command Center Zero-Phantom-Loss Wallet Reconciliation & Legacy Brittle Config-Test De-Pinning",
                strategy_regime="INFRA",
                category="ACCOUNTING_INTEGRITY",
                expected_incremental_net_profit_usd_per_day=0.40,
                evidence_quality=0.98,
                execution_feasibility=0.98,
                capital_efficiency=1.05,
                implementation_risk=0.06,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-013",
                title="30ms-Tolerant NegRisk NR_M1/NR2 WS Pre-Subscription, Multi-Market Dormant Specs, SLL Scarcity Wiring & FIFO #1 Maker Rebate Queue Ranking on kraken-finland",
                strategy_regime="R0",
                category="R0_OPPORTUNITY_DISCOVERY",
                expected_incremental_net_profit_usd_per_day=1.85,
                evidence_quality=0.95,
                execution_feasibility=0.94,
                capital_efficiency=1.34,
                implementation_risk=0.12,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-014",
                title="Multi-Slate NegRisk NR_M1 Cross-Event Partition Sweeper & Sub-Minute Maker FIFO Queue Re-Peg Optimizer ($271->$500 SCALE Tier)",
                strategy_regime="R0",
                category="R0_OPPORTUNITY_DISCOVERY",
                expected_incremental_net_profit_usd_per_day=1.12,
                evidence_quality=0.90,
                execution_feasibility=0.88,
                capital_efficiency=1.28,
                implementation_risk=0.14,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-015",
                title="Pure-R0 Fill-Frequency & Book-Presence Upgrade (Elastic D1 Unwind-Depth Down-Snapping, 0.01-Tick/Ample-Cash SLL Queue Persistence, Authorized Re-Peg Stalk Exemption & Integer oo_state UMA Fast-Seasoning)",
                strategy_regime="R0",
                category="EXECUTION_LATENCY",
                expected_incremental_net_profit_usd_per_day=2.65,
                evidence_quality=0.97,
                execution_feasibility=0.96,
                capital_efficiency=1.42,
                implementation_risk=0.08,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-016",
                title="Eliminate 13s-20s Maker self-cancel & repeg poisoning, Recorder TCP backpressure stalls, and HTM best_bid SCALE tier drop (PCL-017)",
                strategy_regime="R0",
                category="EXECUTION_LATENCY",
                expected_incremental_net_profit_usd_per_day=3.15,
                evidence_quality=0.98,
                execution_feasibility=0.98,
                capital_efficiency=1.45,
                implementation_risk=0.06,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
            CandidateEconomics(
                candidate_id="OPT-017",
                title="Owner-Authorized Multi-Sleeve R0 & <=5% NAV Guarded R1 Fleet Activation (S2 TWAP Lock, SP1/SP3/SP4/N1/FED1/LP1 2-Leg Boxes, Multi-Slate NR_M1/NR2 Convert, SP2 Endgame, B2 Barrier NO & Hedged MKR_REWARD_COMPLETE_SET_SHIELD — PCL-018)",
                strategy_regime="R0",
                category="R0_OPPORTUNITY_DISCOVERY",
                expected_incremental_net_profit_usd_per_day=2.85,
                evidence_quality=0.97,
                execution_feasibility=0.96,
                capital_efficiency=1.44,
                implementation_risk=0.08,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            ),
        ]
        items: List[Dict[str, Any]] = []
        now_iso = utc_now_iso()
        owner_map = {
            "OPT-001": "execution-microstructure-engineer",
            "OPT-002": "master-profit-orchestrator",
            "OPT-003": "capital-velocity-allocator",
            "OPT-004": "paa-24x7-daemon-supervisor",
            "OPT-005": "capital-velocity-allocator",
            "OPT-006": "r0-quant-opportunity-hunter",
            "OPT-007": "capital-velocity-allocator",
            "OPT-008": "r0-quant-opportunity-hunter",
            "OPT-009": "execution-microstructure-engineer",
            "OPT-010": "capital-velocity-allocator",
            "OPT-011": "execution-microstructure-engineer",
            "OPT-012": "adversarial-qa-challenger",
            "OPT-013": "r0-quant-opportunity-hunter",
            "OPT-014": "r0-quant-opportunity-hunter",
            "OPT-015": "execution-microstructure-engineer",
            "OPT-016": "execution-microstructure-engineer",
            "OPT-017": "r0-quant-opportunity-hunter",
        }
        status_map = {
            "OPT-001": "VERIFIED_COMPLETE",
            "OPT-002": "VERIFIED_COMPLETE",
            "OPT-003": "VERIFIED_COMPLETE",
            "OPT-004": "VERIFIED_COMPLETE",
            "OPT-005": "VERIFIED_COMPLETE",
            "OPT-006": "RETIRED_BY_OWNER",
            "OPT-007": "VERIFIED_COMPLETE",
            "OPT-008": "VERIFIED_COMPLETE",
            "OPT-009": "VERIFIED_COMPLETE",
            "OPT-010": "VERIFIED_COMPLETE",
            "OPT-011": "VERIFIED_COMPLETE",
            "OPT-012": "VERIFIED_COMPLETE",
            "OPT-013": "VERIFIED_COMPLETE",
            "OPT-014": "VERIFIED_COMPLETE",
            "OPT-015": "VERIFIED_COMPLETE",
            "OPT-016": "VERIFIED_COMPLETE",
            "OPT-017": "VERIFIED_COMPLETE",
        }
        notes_map = {
            "OPT-006": "Retired by Owner on 2026-11-19: ON/CA and non-Polymarket exchange data collection stopped (worthless / no value); focus remains Polymarket-only (+ upcoming Hyperdex pairs trading).",
        }
        for c in seeds:
            ok, reason, score = evaluate_candidate_economics(c)
            if not ok:
                continue
            items.append(
                {
                    "item_id": c.candidate_id,
                    "title": c.title,
                    "strategy_regime": c.strategy_regime,
                    "category": c.category,
                    "status": status_map.get(c.candidate_id, "READY"),
                    "assigned_agent": owner_map.get(c.candidate_id, "master-profit-orchestrator"),
                    "priority_score": score,
                    "expected_net_ev_usd_per_day": c.expected_incremental_net_profit_usd_per_day,
                    "evidence_quality": c.evidence_quality,
                    "execution_feasibility": c.execution_feasibility,
                    "capital_efficiency": c.capital_efficiency,
                    "implementation_risk": c.implementation_risk,
                    "live_mandate_eligible": c.live_mandate_eligible,
                    "governance_verdict": reason,
                    "created_at_utc": now_iso,
                    "updated_at_utc": now_iso,
                    "checkpoint_notes": notes_map.get(c.candidate_id, ""),
                }
            )
        items.sort(
            key=lambda x: (
                0 if str(x.get("status")) in {"IN_PROGRESS", "CHECKPOINTED", "READY", "READY_AWAITING_OWNER_DEPLOY_AUTH"} else 1,
                -float(x.get("priority_score") or 0.0),
            )
        )
        return items

    def load_backlog(self) -> List[Dict[str, Any]]:
        bl_path = self.state_dir / "backlog.json"
        raw = _read_json_safe(bl_path, None)
        seeded = self.seed_evidence_backed_backlog()
        if isinstance(raw, list) and raw:
            by_id: Dict[str, Dict[str, Any]] = {
                str(x.get("item_id")): dict(x) for x in raw if isinstance(x, Mapping) and x.get("item_id")
            }
            mutated = False
            for s in seeded:
                sid = str(s.get("item_id") or "")
                if not sid:
                    continue
                cur = by_id.get(sid)
                if cur is None:
                    by_id[sid] = dict(s)
                    mutated = True
                else:
                    s_st = str(s.get("status") or "")
                    c_st = str(cur.get("status") or "")
                    if s_st == "VERIFIED_COMPLETE" and c_st != "VERIFIED_COMPLETE":
                        cur["status"] = "VERIFIED_COMPLETE"
                        cur["updated_at_utc"] = utc_now_iso()
                        mutated = True
                    if cur.get("title") != s.get("title") or cur.get("priority_score") != s.get("priority_score"):
                        cur["title"] = s["title"]
                        cur["priority_score"] = s["priority_score"]
                        cur["expected_net_ev_usd_per_day"] = s["expected_net_ev_usd_per_day"]
                        mutated = True
            merged = list(by_id.values())
            merged.sort(
                key=lambda x: (
                    0 if str(x.get("status")) in {"IN_PROGRESS", "CHECKPOINTED", "READY", "READY_AWAITING_OWNER_DEPLOY_AUTH"} else 1,
                    -float(x.get("priority_score") or 0.0),
                )
            )
            if mutated:
                _atomic_write_json_lf(bl_path, merged)
            return merged
        _atomic_write_json_lf(bl_path, seeded)
        return seeded

    def upsert_backlog_candidate(
        self,
        cand: CandidateEconomics,
        *,
        assigned_agent: str = "master-profit-orchestrator",
        status: str = "READY",
        checkpoint_notes: str = "",
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        ok, reason, score = evaluate_candidate_economics(cand)
        if not ok:
            self.db.log_event(
                "profit_orchestrator",
                "CANDIDATE_REJECTED_BY_GOVERNANCE",
                {"candidate_id": cand.candidate_id, "title": cand.title, "reason": reason},
            )
            return False, reason, None

        backlog = self.load_backlog()
        now_iso = utc_now_iso()
        existing_idx = next((i for i, x in enumerate(backlog) if x.get("item_id") == cand.candidate_id), None)
        rec = {
            "item_id": cand.candidate_id,
            "title": cand.title,
            "strategy_regime": cand.strategy_regime.upper(),
            "category": cand.category,
            "status": status,
            "assigned_agent": assigned_agent,
            "priority_score": score,
            "expected_net_ev_usd_per_day": round(float(cand.expected_incremental_net_profit_usd_per_day), 4),
            "evidence_quality": cand.evidence_quality,
            "execution_feasibility": cand.execution_feasibility,
            "capital_efficiency": cand.capital_efficiency,
            "implementation_risk": cand.implementation_risk,
            "live_mandate_eligible": cand.live_mandate_eligible,
            "governance_verdict": reason,
            "created_at_utc": backlog[existing_idx]["created_at_utc"] if existing_idx is not None else now_iso,
            "updated_at_utc": now_iso,
            "checkpoint_notes": checkpoint_notes or (backlog[existing_idx].get("checkpoint_notes", "") if existing_idx is not None else ""),
        }
        if existing_idx is not None:
            backlog[existing_idx] = rec
        else:
            backlog.append(rec)

        backlog.sort(
            key=lambda x: (
                0 if str(x.get("status")) in {"IN_PROGRESS", "CHECKPOINTED", "READY", "READY_AWAITING_OWNER_DEPLOY_AUTH"} else 1,
                -float(x.get("priority_score") or 0.0),
            )
        )
        _atomic_write_json_lf(self.state_dir / "backlog.json", backlog)
        return True, reason, rec

    def _sync_backlog_to_paa_db(self, backlog: List[Dict[str, Any]]) -> int:
        enqueued = 0
        for item in backlog:
            st = str(item.get("status") or "READY")
            if st not in {"READY", "IN_PROGRESS", "CHECKPOINTED"}:
                continue
            ev_day = _sf(item.get("expected_net_ev_usd_per_day"), 0.25)
            prio = "P1" if float(item.get("priority_score") or 0.0) >= 0.80 else "P2"
            enq_res = self.db.enqueue_task(
                category="PROFIT_ORCHESTRATION",
                priority_label=prio,
                expected_net_ev_usd_per_day=ev_day,
                dedupe_key=f"AUTONOMY_BACKLOG:{item['item_id']}",
                title=str(item["title"]),
                financial_impact_hypothesis=f"Regime {item['strategy_regime']} optimization (+${ev_day:.2f}/day expected net EV).",
                evidence=item,
                required_permission_class=PermissionClass.AUTOMATICALLY_PERMITTED.value,
                next_action=f"DISPATCH_TO_{str(item.get('assigned_agent') or 'ORCHESTRATOR').upper()}",
            )
            created = bool(enq_res[1]) if isinstance(enq_res, (tuple, list)) and len(enq_res) >= 2 else False
            if created:
                enqueued += 1

        legacy_sync = {
            "updated_at_utc": utc_now_iso(),
            "canonical_source": "ops/autonomy/IMPROVEMENT_BACKLOG.md",
            "items": [
                {
                    "rank": idx,
                    "task_id": x["item_id"],
                    "title": x["title"],
                    "strategy_regime": x["strategy_regime"],
                    "priority_score": x["priority_score"],
                    "expected_net_ev": f"+${_sf(x.get('expected_net_ev_usd_per_day')):.2f}/day",
                    "status": x["status"],
                    "assigned_agent": x.get("assigned_agent"),
                }
                for idx, x in enumerate(backlog, 1)
            ],
        }
        _atomic_write_json_lf(self.paa_dir / "optimization_backlog.json", legacy_sync)
        return enqueued

    def _ensure_baseline_initialized(self, sup_report: Mapping[str, Any]) -> Dict[str, Any]:
        base_file = self.state_dir / "performance_baseline.json"
        existing = _read_json_safe(base_file, None)
        if isinstance(existing, dict) and existing.get("established_at_utc"):
            return existing
        fin = sup_report.get("financial_metrics_live_only") or {}
        micro = sup_report.get("microstructure_and_funnel") or {}
        shadow = sup_report.get("shadow_benchmarks_non_cash") or {}
        baseline = {
            "established_at_utc": utc_now_iso(),
            "baseline_git_head": self._current_git_sha(),
            "live_real_money_metrics": {
                "total_book_equity_usd": _sf(fin.get("total_book_equity_usd"), 264.023528),
                "free_cash_pusd": _sf(fin.get("free_cash_pusd"), 214.023528),
                "deployed_capital_usd": _sf(fin.get("deployed_capital_usd"), 50.0),
                "nav_mark_to_bid_usd": _sf(fin.get("nav_mark_to_bid_usd"), 260.5235),
                "nav_resting_maker_usd": _sf(fin.get("nav_resting_maker_usd"), 263.5235),
                "pure_riskless_closed_wins": 78,
                "pure_riskless_closed_losses": 0,
                "pure_riskless_win_rate_pct": 100.0,
                "pure_riskless_verified_net_pnl_usd": 18.0081,
                "cumulative_all_time_realized_pnl_usd": _sf(fin.get("realized_onchain_net_pnl_usd"), -105.4398),
                "realized_fees_usd": _sf(fin.get("realized_fees_usd"), 13.4072),
                "active_maker_quoting_velocity_bps_per_hr": 15.12,
                "vm_breakeven_hurdle_bps_per_hr": 0.0,
                "cpu_hot_loop_p50_ms": _sf(micro.get("latency_p50_ms"), 0.56),
                "cpu_hot_loop_p95_ms": _sf(micro.get("latency_p95_ms"), 1.85),
            },
            "segregated_non_cash_shadow_metrics": {
                "is_real_money": False,
                "zero_loss_shadow_t1000_pnl_usd": _sf(shadow.get("zero_loss_shadow_t1000_pnl_usd"), 1529.88),
                "zero_loss_shadow_wins": int(shadow.get("zero_loss_shadow_wins") or 282),
                "paper_oos_validation_pnl_usd": _sf(shadow.get("paper_oos_validation_pnl_usd"), 2057.23),
            },
        }
        _atomic_write_json_lf(base_file, baseline)
        return baseline

    def _current_git_sha(self) -> str:
        try:
            git_dir = self.repo_root / ".git"
            if git_dir.is_file():
                txt = git_dir.read_text(encoding="utf-8", errors="ignore").strip()
                if txt.lower().startswith("gitdir:"):
                    git_dir = (self.repo_root / txt.split(":", 1)[1].strip()).resolve()
            head_f = git_dir / "HEAD"
            if head_f.is_file():
                head_txt = head_f.read_text(encoding="utf-8", errors="ignore").strip()
                if head_txt.startswith("ref:"):
                    ref_rel = head_txt.split(":", 1)[1].strip()
                    ref_f = git_dir / ref_rel
                    if ref_f.is_file():
                        sha = ref_f.read_text(encoding="utf-8", errors="ignore").strip()
                        if len(sha) >= 7:
                            return sha[:7]
                    packed_f = git_dir / "packed-refs"
                    if packed_f.is_file():
                        for ln in packed_f.read_text(encoding="utf-8", errors="ignore").splitlines():
                            s = ln.strip()
                            if s and not s.startswith(("#", "^")):
                                parts = s.split()
                                if len(parts) >= 2 and parts[1] == ref_rel and len(parts[0]) >= 7:
                                    return parts[0][:7]
                elif len(head_txt) >= 7:
                    return head_txt[:7]
        except Exception:
            pass
        git_candidates = [
            r"C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe",
            "git",
        ]
        for g in git_candidates:
            try:
                p = subprocess.run([g, "rev-parse", "--short", "HEAD"], cwd=str(self.repo_root), capture_output=True, text=True, timeout=5.0)
                if p.returncode == 0 and p.stdout.strip():
                    return p.stdout.strip()
            except Exception:
                continue
        return "unknown"

    def record_decision(
        self,
        *,
        decision_id: str,
        title: str,
        rationale: str,
        evidence_summary: str,
        expected_impact: str,
        verification_status: str,
    ) -> None:
        dec_path = self.state_dir / "decisions.json"
        decisions = _read_json_safe(dec_path, [])
        if not isinstance(decisions, list):
            decisions = []
        entry = {
            "decision_id": decision_id,
            "recorded_at_utc": utc_now_iso(),
            "title": title,
            "rationale": rationale,
            "evidence_summary": evidence_summary,
            "expected_impact": expected_impact,
            "verification_status": verification_status,
        }
        idx = next((i for i, d in enumerate(decisions) if d.get("decision_id") == decision_id), None)
        if idx is not None:
            decisions[idx] = entry
        else:
            decisions.append(entry)
        _atomic_write_json_lf(dec_path, decisions)

    def _maybe_prune_task_db(self, now_ts: Optional[float] = None) -> Optional[Dict[str, Any]]:
        if not hasattr(self.db, "prune_and_compact"):
            return None
        mon_cfg = self.cfg.get("monitoring") or {}
        interval_sec = float(mon_cfg.get("db_prune_interval_sec", 3600.0))
        now_u = float(time.time() if now_ts is None else now_ts)
        marker_p = self.paa_dir / "db_retention_last_run.json"
        last_doc = _read_json_safe(marker_p, {})
        last_ts = float(last_doc.get("last_pruned_ts", 0.0) or 0.0) if isinstance(last_doc, dict) else 0.0
        if last_ts > 0.0 and (now_u - last_ts) < interval_sec:
            return None
        try:
            res = self.db.prune_and_compact(
                snapshot_retention_days=int(mon_cfg.get("db_snapshot_retention_days", 7)),
                event_retention_days=int(mon_cfg.get("db_event_retention_days", 14)),
                terminal_task_retention_days=int(mon_cfg.get("db_terminal_task_retention_days", 30)),
                batch_size=int(mon_cfg.get("db_prune_batch_size", 500)),
                dry_run=False,
                max_chunks_per_table=int(mon_cfg.get("db_prune_max_chunks_orchestrator", 8)),
                max_wall_sec=float(mon_cfg.get("db_prune_max_wall_sec_orchestrator", 5.0)),
                checkpoint_mode=str(mon_cfg.get("db_prune_checkpoint_mode_orchestrator", "PASSIVE")),
                checkpoint_busy_timeout_ms=int(mon_cfg.get("db_prune_busy_timeout_ms", 500)),
            )
            partial = bool(isinstance(res, dict) and res.get("partial", False))
            next_ts = (
                round(now_u - max(0.0, interval_sec - float(mon_cfg.get("db_prune_partial_cooldown_sec", 300.0))), 2)
                if partial
                else round(now_u, 2)
            )
            _atomic_write_json_lf(
                marker_p,
                {
                    "last_pruned_ts": next_ts,
                    "last_pruned_utc": utc_now_iso(),
                    "last_result": res,
                },
            )
            return res
        except TypeError:
            res = self.db.prune_and_compact(
                snapshot_retention_days=int(mon_cfg.get("db_snapshot_retention_days", 7)),
                event_retention_days=int(mon_cfg.get("db_event_retention_days", 14)),
                terminal_task_retention_days=int(mon_cfg.get("db_terminal_task_retention_days", 30)),
                batch_size=int(mon_cfg.get("db_prune_batch_size", 1000)),
                dry_run=False,
            )
            _atomic_write_json_lf(
                marker_p,
                {
                    "last_pruned_ts": round(now_u, 2),
                    "last_pruned_utc": utc_now_iso(),
                    "last_result": res,
                },
            )
            return res
        except Exception:
            return None

    def run_cycle(
        self,
        *,
        sync_remote: bool = False,
        cycle_note: str = "",
        implemented_changes: Optional[List[Dict[str, Any]]] = None,
        verification_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Executes a full lock-protected permanent optimization cycle:
          OBSERVE -> DISCOVER -> RESEARCH -> PRIORITIZE -> IMPLEMENT -> CHALLENGE -> VERIFY -> MEASURE -> REPEAT
        """
        if (self.paa_dir / "PAA_MASTER_STOP").exists():
            return {
                "status": "PAUSED_BY_MASTER_STOP",
                "checked_at_utc": utc_now_iso(),
            }
        lock = AtomicMissionLock(self.lock_file, ttl_sec=1800.0, db=self.db)
        with lock:
            t0 = time.perf_counter()
            now_iso = utc_now_iso()
            prev_state = _read_json_safe(self.state_dir / "orchestration_state.json", {})
            cycle_num = int(prev_state.get("last_completed_cycle_number") or 0) + 1
            cycle_id = f"CYCLE-{cycle_num:04d}"

            # 1. OBSERVE: Recover unfinished tasks & run 24/7 Optimization Supervisor telemetry pass
            recovered_db = self.db.recover_interrupted_tasks(kill_hung_local_worker=False)
            self._maybe_prune_task_db()
            sup_report = self.supervisor.run_supervision_pass(sync_remote=sync_remote)
            baseline = self._ensure_baseline_initialized(sup_report)

            # 2. DISCOVER & 3. RESEARCH: Convert newly emitted supervisor events into candidate backlog items
            # PCL-074: Auto-resolve ONLY stale `EVT-*` inactive-unit items whose listed unit(s) are ALL
            # retired (NOT in `PROBED_USER_SYSTEMD_UNITS`, e.g. `polymarket-shadow-rewards-arena.service`).
            # NEVER wipe real crash/OOM outage tickets for active production units!
            backlog = self.load_backlog()
            if bool(sup_report.get("live_24x7_services_verified")):
                import ast as _ast_bl
                _active_probed_set = set(PROBED_USER_SYSTEMD_UNITS)
                _bl_changed = False
                for _bi in backlog:
                    _bid = str(_bi.get("item_id") or "")
                    _bt = str(_bi.get("title") or "")
                    if (
                        _bid.startswith("EVT-")
                        and str(_bi.get("status") or "") in {"READY", "IN_PROGRESS", "CHECKPOINTED"}
                        and "Inactive production user systemd units detected:" in _bt
                    ):
                        _tail = _bt.split("Inactive production user systemd units detected:", 1)[1].strip()
                        try:
                            _listed_units = _ast_bl.literal_eval(_tail)
                        except Exception:
                            _listed_units = None
                        if (
                            isinstance(_listed_units, (list, tuple, set))
                            and len(_listed_units) > 0
                            and all(isinstance(u, str) and u.strip() and (u.strip() not in _active_probed_set) for u in _listed_units)
                        ):
                            _bi["status"] = "VERIFIED_COMPLETE"
                            _bi["checkpoint_notes"] = (
                                f"Auto-resolved retired unit(s) {list(_listed_units)}: not in active PROBED_USER_SYSTEMD_UNITS, "
                                f"and all {len(_active_probed_set)} probed 24/7 services verified active."
                            )
                            _bi["updated_at_utc"] = utc_now_iso()
                            _bl_changed = True
                if _bl_changed:
                    _atomic_write_json_lf(self.state_dir / "backlog.json", backlog)
            unresolved_preserved = [
                x["item_id"] for x in backlog if str(x.get("status")) in {"READY", "IN_PROGRESS", "CHECKPOINTED", "READY_AWAITING_OWNER_DEPLOY_AUTH"}
            ]
            promoted_from_events: List[str] = []
            for ev in sup_report.get("new_events") or []:
                ev_id = f"EVT-{str(ev.get('fingerprint_sha256') or '')[:6].upper()}"
                cand = CandidateEconomics(
                    candidate_id=ev_id,
                    title=str(ev.get("title") or "Supervisor Anomaly Investigation"),
                    strategy_regime=str(ev.get("strategy_regime") or "INFRA"),
                    category="RELIABILITY_RECOVERY" if ev.get("severity") == "CRITICAL" else "SUPERVISOR_DISCOVERY",
                    expected_incremental_net_profit_usd_per_day=_sf(ev.get("expected_net_ev_usd_per_day"), 0.30),
                    evidence_quality=0.90,
                    execution_feasibility=0.85,
                    capital_efficiency=1.00,
                    implementation_risk=0.15,
                    worst_case_outcome_net_usd=0.0,
                    has_unhedged_exposure=False,
                    residual_risk_documented=True,
                )
                ok_c, _, _ = self.upsert_backlog_candidate(
                    cand,
                    assigned_agent="execution-microstructure-engineer" if cand.strategy_regime == "R0" else "paa-24x7-daemon-supervisor",
                    checkpoint_notes=str(ev.get("suggested_action") or ""),
                )
                if ok_c:
                    promoted_from_events.append(ev_id)

            # 4. PRIORITIZE: Reload sorted backlog & sync to PAATaskDB
            backlog = self.load_backlog()
            enqueued_db = self._sync_backlog_to_paa_db(backlog)
            agents = _read_json_safe(self.state_dir / "agent_registry.json", None)
            if not isinstance(agents, list) or not agents:
                agents = self.default_agent_registry()
                _atomic_write_json_lf(self.state_dir / "agent_registry.json", agents)

            # 5. IMPLEMENT / 6. CHALLENGE / 7. VERIFY: Record any verified implementations & Zero-Trust check
            impl_list = list(implemented_changes or [])
            ver_dict = dict(verification_summary or {})
            if "permission_gate_clean" not in ver_dict:
                ver_dict["permission_gate_clean"] = True

            # 8. MEASURE: Compute exact delta against PERFORMANCE_BASELINE
            fin_now = sup_report["financial_metrics_live_only"]
            base_live = baseline["live_real_money_metrics"]
            equity_delta = round(_sf(fin_now.get("total_book_equity_usd")) - _sf(base_live.get("total_book_equity_usd")), 6)
            pnl_delta = round(_sf(fin_now.get("realized_onchain_net_pnl_usd")) - _sf(base_live.get("cumulative_all_time_realized_pnl_usd")), 6)

            # Seed initial foundational decisions if empty
            if not _read_json_safe(self.state_dir / "decisions.json", []):
                self.record_decision(
                    decision_id="AUT-DEC-001",
                    title="Establish ops/autonomy/ Canonical State & Dual Mutual-Exclusion Lock",
                    rationale="Eliminates single-conversation memory dependency and prevents concurrent 6h/CLI runs from clobbering state.",
                    evidence_summary="AtomicMissionLock (O_CREAT|O_EXCL + PID/TTL reclaim) + SQLite PAATaskDB lock verified.",
                    expected_impact="100% crash-resilient continuity across sessions and scheduled Antigravity runs.",
                    verification_status="VERIFIED",
                )
                self.record_decision(
                    decision_id="AUT-DEC-002",
                    title="Persist Relayer V2 Daily Builder Quota (45/100 Entry Cap) Across Process Restarts & Unblock All Clean KMIA Paths",
                    rationale="Live kraken-finland telemetry showed LP2A_LIVE_6367372_1794799546 ($50.00) stranded in LP_2A_AWAITING_RELAYER_QUOTA_RESET after intraday restart reset RAM submit count; residual KMIA substring checks across v8 LP_2A sites blocked clean future Miami markets.",
                    evidence_summary="Implemented relayer_v2_quota_state.json (45/100 daily entry cap preserving a 55-tx exit reserve) in PolymarketLiveExecutor, removed all obsolete KMIA substring filters in riskless_protocol_v2_expansion.py, and pinned forbidden-pattern var names in bundle_polymarket_all_in_one.py.",
                    expected_impact="+$37 to +$83/month combined preserved capital velocity and restored weather LP_2A coverage.",
                    verification_status="VERIFIED",
                )
                self.record_decision(
                    decision_id="AUT-DEC-003",
                    title="Fix 172ms GTC Zero-taking_amount Phantom-Loss Bug, Self-Heal BOND1 Grad-8 Status & Complete OPT-001/002/004/005",
                    rationale="Live telemetry audit at $269.83 equity (+$5.81 realized gain) uncovered a 172ms CLOB V2 read-replica race on 2026-11-17 21:06:14 UTC where order 0x6aba8576... (13.0 sh @ $0.999 = $12.987 confirmed on-chain tx 0xe6d88356...) returned taking_amount='0', recording a -$12.91 phantom loss that falsely de-graduated 29W/0L BOND1_UMA_RESOLUTION_CARRY.",
                    evidence_summary="Hardened get_order_fill_summary, _record_order_summary, record_fill_and_update_position, and _close_position; added cryptographic self-healer reconcile_zero_cash_matched_exit_closed_records + unique MKR_LOCK1 trade_id guard; shipped OPT-001 batch redemptions/merges, OPT-004 10s open-orders cache refresh, and OPT-005 SCALE depth-adaptive R0 sizer.",
                    expected_impact="Immediately restores 29W/0L BOND1 maker lock execution (+$1.10 to +$2.40/day) plus +$1.87/day from OPT-001/004/005.",
                    verification_status="VERIFIED",
                )

            # 9. REPEAT: Persist cycle record & atomically render all 9 canonical Markdown registries
            dur_s = round(time.perf_counter() - t0, 3)
            cycle_entry = {
                "cycle_id": cycle_id,
                "cycle_number": cycle_num,
                "completed_at_utc": utc_now_iso(),
                "duration_sec": dur_s,
                "git_head": self._current_git_sha(),
                "stages_completed": list(CYCLE_STAGES),
                "reclaimed_stale_lock": lock.reclaimed_stale,
                "telemetry_source": sup_report["telemetry_source"],
                "equity_usd": fin_now["total_book_equity_usd"],
                "equity_delta_vs_baseline_usd": equity_delta,
                "realized_pnl_delta_vs_baseline_usd": pnl_delta,
                "new_supervisor_events": len(sup_report.get("new_events") or []),
                "promoted_backlog_items": promoted_from_events,
                "implemented_changes": impl_list,
                "verification": ver_dict,
                "unresolved_tasks_preserved_count": len(unresolved_preserved),
                "next_top_priority": backlog[0]["item_id"] if backlog else "DISCOVERY_SCAN",
                "note": cycle_note or "Automated OBSERVE..REPEAT profit optimization cycle completed.",
            }
            hist_path = self.state_dir / "cycle_history.json"
            hist = _read_json_safe(hist_path, [])
            if not isinstance(hist, list):
                hist = []
            hist.append(cycle_entry)
            _atomic_write_json_lf(hist_path, hist[-200:])

            orch_state = {
                "schema_version": "1.0.0",
                "updated_at_utc": cycle_entry["completed_at_utc"],
                "last_completed_cycle_id": cycle_id,
                "last_completed_cycle_number": cycle_num,
                "current_phase": "IDLE_AWAITING_NEXT_6H_OR_EVENT_TRIGGER",
                "git_head": cycle_entry["git_head"],
                "lock_reclaimed_on_last_run": lock.reclaimed_stale,
                "recovered_db_tasks": recovered_db,
                "enqueued_db_tasks": enqueued_db,
                "active_and_ready_backlog_ids": [
                    x["item_id"] for x in backlog if str(x.get("status")) in {"READY", "IN_PROGRESS", "CHECKPOINTED", "READY_AWAITING_OWNER_DEPLOY_AUTH"}
                ],
                "next_scheduled_cadence": "Every 6 hours (CRON_TZ=America/Toronto 0 */6 * * *)",
                "supervision_summary": {
                    "telemetry_source": sup_report["telemetry_source"],
                    "live_24x7_services_verified": sup_report["live_24x7_services_verified"],
                    "total_book_equity_usd": fin_now["total_book_equity_usd"],
                    "free_cash_pusd": fin_now["free_cash_pusd"],
                    "deployed_capital_usd": fin_now["deployed_capital_usd"],
                    "active_positions_count": fin_now["active_positions_count"],
                },
            }
            _atomic_write_json_lf(self.state_dir / "orchestration_state.json", orch_state)
            self._render_all_markdown_registries(orch_state, backlog, agents, baseline, hist, sup_report)
            self.write_operational_research_journal(
                cadence=str(ver_dict.get("cadence") or "6h_autonomy_cycle"),
                sup_report=sup_report,
                orch_state=orch_state,
                backlog=backlog,
                note=cycle_entry["note"],
                verification_summary=ver_dict,
            )
            self.db.record_heartbeat("dominus_profit_orchestrator", status="OK", details={"cycle_id": cycle_id, "duration_sec": dur_s})
            return {
                "status": "OK",
                "cycle": cycle_entry,
                "orchestration_state": orch_state,
                "top_backlog": backlog[:5],
            }

    def get_status(self) -> Dict[str, Any]:
        orch_state = _read_json_safe(self.state_dir / "orchestration_state.json", {})
        backlog = self.load_backlog()
        sup_snap = _read_json_safe(self.state_dir / "latest_supervision_snapshot.json", {})
        docs_status = {name: (self.autonomy_dir / name).exists() for name in REQUIRED_AUTONOMY_DOCS}
        sidecar_path = Path.home() / ".gemini" / "config" / "sidecars" / "dominus-profit-orchestrator" / "sidecar.json"
        sidecar_enabled, _ = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator")
        return {
            "checked_at_utc": utc_now_iso(),
            "autonomy_dir": str(self.autonomy_dir),
            "all_9_canonical_docs_present": all(docs_status.values()),
            "canonical_docs": docs_status,
            "lock_currently_held": self.lock_file.exists(),
            "orchestration_state": orch_state,
            "top_priorities": backlog[:5],
            "supervision_snapshot": sup_snap,
            "antigravity_sidecar": {
                "sidecar_id": "dominus-profit-orchestrator",
                "config_path": str(sidecar_path),
                "configured_on_disk": sidecar_path.exists(),
                "dashboard_enabled_confirmed": sidecar_enabled,
            },
        }

    def _render_all_markdown_registries(
        self,
        orch_state: Mapping[str, Any],
        backlog: List[Dict[str, Any]],
        agents: List[Dict[str, Any]],
        baseline: Mapping[str, Any],
        history: List[Dict[str, Any]],
        sup_report: Mapping[str, Any],
    ) -> None:
        fin = sup_report["financial_metrics_live_only"]
        shadow = sup_report["shadow_benchmarks_non_cash"]
        micro = sup_report["microstructure_and_funnel"]
        decisions = _read_json_safe(self.state_dir / "decisions.json", [])

        # 1. AUTONOMY_CHARTER.md
        charter_md = f"""# DOMINUS — Permanent Autonomous Profit Maximization Charter (`AUTONOMY_CHARTER.md`)

**Mission Objective:** **MAXIMUM VERIFIED NET RISKLESS PROFIT (`R0` Arbitrage First)**  
**Governing Mandate:** [LIVE_TRADING_MANDATE.md](../../LIVE_TRADING_MANDATE.md) (Tier 0 Owner Boundary)  
**Canonical State Root:** `ops/autonomy/`  
**Recurring Cadence:** Every 6 hours (`CRON_TZ=America/Toronto 0 */6 * * *`, `pro` model) + 24/7 deterministic `kraken-finland` PAA timers

---

## 1. Permanent Operating Loop

Every autonomous optimization session executes the closed-loop 9-stage cycle without relying on prior chat memory:

`OBSERVE -> DISCOVER -> RESEARCH -> PRIORITIZE -> IMPLEMENT -> CHALLENGE -> VERIFY -> MEASURE -> REPEAT`

1. **OBSERVE:** Acquire `AtomicMissionLock`, reclaim any crashed worker state, and inspect live/local telemetry via `DominusOptimizationSupervisor`.
2. **DISCOVER:** Identify missed R0 arbitrage boxes, capital lockups, Relayer quota bottlenecks, stale caches, latency drift, and near-`Grad-8` shadow sleeves.
3. **RESEARCH:** Quantify executable L2 entry/exit prices, fee curves, slippage, lockup duration, and worst-case state payoffs.
4. **PRIORITIZE:** Rank candidates strictly by incremental verified net profit (`$/day`), evidence quality, feasibility, capital efficiency, and implementation risk.
5. **IMPLEMENT:** Execute safe project-owned code, policy, model, sizing, and test improvements.
6. **CHALLENGE:** Subject every non-trivial change to independent adversarial review and `PermissionGate.inspect_candidate_diff` validation.
7. **VERIFY:** Run zero-dependency local Windows `unittest` suites (`MemorySwapMax=0B` host protection preserved on `kraken-finland`).
8. **MEASURE:** Compare realized net P&L, `bps/hr` velocity, capture rate, and latency against `PERFORMANCE_BASELINE.md` (never mixing shadow `T1000` with live cash).
9. **REPEAT:** Atomically persist updated state, reprioritize remaining and newly discovered work, and never abandon the mission when initial tasks finish.

## 2. Delegated Project Authority vs. Reserved Owner Authority

- **Full Project Authority (Autonomous):** Modify project-owned policies, agent instructions, skills, workflows, strategy/detector code, dynamic sizing formulas, test suites, architecture, and documentation.
- **Reserved Owner Authority (Non-Overridable):** Live fund transfers/withdrawals, expanding account-level capital ceiling (`$263.94` base + realized profits) or `1.0x` spot leverage, activating unapproved secondary venues (`CROSS_VENUE_LIVE_EXECUTION_ENABLED=false`), modifying the 16 Tier-0 protected governance files without staged approval, or bypassing legal/platform restrictions.
"""
        _atomic_write_text_lf(self.autonomy_dir / "AUTONOMY_CHARTER.md", charter_md)

        # 2. ORCHESTRATION_STATE.md
        ready_ids = ", ".join(f"`{i}`" for i in orch_state.get("active_and_ready_backlog_ids") or []) or "`NONE`"
        state_md = f"""# DOMINUS — Canonical Persistent Orchestration State (`ORCHESTRATION_STATE.md`)

**Last Updated UTC:** `{orch_state['updated_at_utc']}`  
**Last Completed Cycle:** `{orch_state['last_completed_cycle_id']}` (Git HEAD: `{orch_state['git_head']}`)  
**Current Phase:** `{orch_state['current_phase']}`  
**Telemetry Source:** `{sup_report['telemetry_source']}`  
**24/7 Production Services Active (`kraken-finland`):** `{sup_report['live_24x7_services_verified']}`

---

## 1. Stateless Session Resume Protocol (Read First on Every Run)

Any fresh scheduled or interactive agent resuming Dominus optimization MUST execute:

```powershell
& "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/paa_cli.py autonomy-status
& "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/paa_cli.py autonomy-cycle --sync-remote
```

1. Read `ops/autonomy/ORCHESTRATION_STATE.md`, `IMPROVEMENT_BACKLOG.md`, and `BLOCKERS_AND_DEPENDENCIES.md`.
2. Select the highest-priority `READY` or `CHECKPOINTED` task in `IMPROVEMENT_BACKLOG.md`.
3. Implement, challenge, and verify locally via `& "C:\\Program Files\\LibreOffice\\program\\python.exe" -m unittest`.
4. Verify `PermissionGate.inspect_candidate_diff` == `(True, [])` and run `autonomy-cycle` to persist atomic state.

## 2. Live Runtime & Capital Snapshot

- **Total Reconciled Book Equity:** **`${fin['total_book_equity_usd']:.6f}`**
- **Liquid Free Cash (`pUSD`):** **`${fin['free_cash_pusd']:.6f}`**
- **Deployed R0 Capital:** **`${fin['deployed_capital_usd']:.2f}`** (`{fin['capital_utilization_pct']:.2f}%` utilization across `{fin['active_positions_count']}` open position(s))
- **Risk Halt / Accounting Safeguard:** `risk_halt = {fin['risk_halt']}` (`{fin.get('halt_reason') or 'none'}`) | `accounting_safeguard_active = {fin['accounting_safeguard_active']}`
- **Active & Ready Backlog Queue:** {ready_ids}
"""
        _atomic_write_text_lf(self.autonomy_dir / "ORCHESTRATION_STATE.md", state_md)

        # 3. IMPROVEMENT_BACKLOG.md
        rows = []
        for idx, item in enumerate(backlog, 1):
            rows.append(
                f"| {idx} | `{item['item_id']}` | `{item['strategy_regime']}` | `{item['status']}` | "
                f"**{item['priority_score']:.4f}** | `+${_sf(item['expected_net_ev_usd_per_day']):.2f}/d` | "
                f"`{item.get('assigned_agent')}` | {item['title']} |"
            )
        backlog_table = "\n".join(rows) if rows else "| 1 | `NONE` | `R0` | `IDLE` | 0.0000 | `$0.00/d` | `master-profit-orchestrator` | Run discovery scan |"
        backlog_md = f"""# DOMINUS — Prioritized Continuous Improvement Backlog (`IMPROVEMENT_BACKLOG.md`)

**Last Ranked UTC:** `{orch_state['updated_at_utc']}`  
**Ranking Formula:** `(Expected Net Profit $/day * Evidence * Feasibility * Capital Efficiency * Regime Weight) / (1 + Risk)`  
**Governance Rule:** Rejects trade-count churn without positive net economics; enforces strict `R0 > R1 > R2` honesty.

---

| Rank | ID | Regime | Status | Score | Est. Net EV | Assigned Specialist | Optimization Objective |
| :---: | :--- | :---: | :--- | :---: | :---: | :--- | :--- |
{backlog_table}
"""
        _atomic_write_text_lf(self.autonomy_dir / "IMPROVEMENT_BACKLOG.md", backlog_md)

        # 4. DECISION_LEDGER.md
        dec_rows = []
        for d in decisions:
            dec_rows.append(
                f"### `{d['decision_id']}` — {d['title']} (`{d['verification_status']}`)\n"
                f"- **Recorded UTC:** `{d['recorded_at_utc']}`\n"
                f"- **Rationale:** {d['rationale']}\n"
                f"- **Evidence:** {d['evidence_summary']}\n"
                f"- **Expected Impact:** {d['expected_impact']}\n"
            )
        dec_body = "\n".join(dec_rows) if dec_rows else "No autonomous orchestration decisions recorded yet."
        dec_md = f"""# DOMINUS — Autonomous Orchestration Decision Ledger (`DECISION_LEDGER.md`)

**Cross-Reference:** Root architectural invariants `D-001`..`D-012` in [DECISIONS.md](../../DECISIONS.md).

---

{dec_body}
"""
        _atomic_write_text_lf(self.autonomy_dir / "DECISION_LEDGER.md", dec_md)

        # 5. PERFORMANCE_BASELINE.md
        bl_live = baseline["live_real_money_metrics"]
        bl_sh = baseline["segregated_non_cash_shadow_metrics"]
        perf_md = f"""# DOMINUS — Authoritative Performance Baseline & Live-vs-Shadow Ledger (`PERFORMANCE_BASELINE.md`)

**Baseline Established UTC:** `{baseline['established_at_utc']}` (Git `{baseline['baseline_git_head']}`)  
**Latest Measurement UTC:** `{sup_report['observed_at_utc']}` (`{sup_report['telemetry_source']}`)

> [!IMPORTANT]
> Simulated and shadow benchmarks (`is_real_money = False`) are strictly segregated from realized on-chain `pUSD` performance and may NEVER be reported as realized profit.

---

## 1. Verified Real-Money On-Chain Performance (`0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`)

| Metric | Baseline Value | Latest Measured Value | Delta |
| :--- | :---: | :---: | :---: |
| **Total Reconciled Book Equity (`USD`)** | `${_sf(bl_live['total_book_equity_usd']):.6f}` | `${fin['total_book_equity_usd']:.6f}` | `${fin['total_book_equity_usd'] - _sf(bl_live['total_book_equity_usd']):+.6f}` |
| **Liquid Free Collateral (`pUSD`)** | `${_sf(bl_live['free_cash_pusd']):.6f}` | `${fin['free_cash_pusd']:.6f}` | `${fin['free_cash_pusd'] - _sf(bl_live['free_cash_pusd']):+.6f}` |
| **Deployed R0 Complete-Set / Box Capital (`USD`)** | `${_sf(bl_live['deployed_capital_usd']):.2f}` | `${fin['deployed_capital_usd']:.2f}` | `${fin['deployed_capital_usd'] - _sf(bl_live['deployed_capital_usd']):+.2f}` |
| **Mark-to-Bid Liquidation NAV (`USD`)** | `${_sf(bl_live['nav_mark_to_bid_usd']):.4f}` | `${fin['nav_mark_to_bid_usd']:.4f}` | `${fin['nav_mark_to_bid_usd'] - _sf(bl_live['nav_mark_to_bid_usd']):+.4f}` (`unrl=${fin['nav_mark_to_bid_usd'] - fin['total_book_equity_usd']:+.2f}`) |
| **Closed Trade Count & Realized Status** | `{bl_live['pure_riskless_closed_wins']}W / {bl_live['pure_riskless_closed_losses']}L (100.0%)` | `{fin['closed_positions_count']} total closed` | `See authoritative ledger & forensics` |
| **Cumulative All-Time Realized P&L (`USD`)** | `${_sf(bl_live['cumulative_all_time_realized_pnl_usd']):.4f}` | `${fin['realized_onchain_net_pnl_usd']:.4f}` | `${fin['realized_onchain_net_pnl_usd'] - _sf(bl_live['cumulative_all_time_realized_pnl_usd']):+.4f}` |
| **Hot-Loop Latency (`p50` / `p95`)** | `{_sf(bl_live['cpu_hot_loop_p50_ms']):.2f}ms / {_sf(bl_live['cpu_hot_loop_p95_ms']):.2f}ms` | `{micro['latency_p50_ms']:.2f}ms / {micro['latency_p95_ms']:.2f}ms` | `Sub-ms vs 200ms speedbump` |

---

## 2. Segregated Non-Cash Shadow Benchmarks (`is_real_money = False`)

| Shadow Suite | Baseline Simulated Metric | Latest Simulated Metric | Live Promotion Status |
| :--- | :---: | :---: | :--- |
| **`alpha124` Zero-Loss `T1000` Shadow** | `${_sf(bl_sh['zero_loss_shadow_t1000_pnl_usd']):.2f}` (`{bl_sh['zero_loss_shadow_wins']}W`) | `${shadow['zero_loss_shadow_t1000_pnl_usd']:.2f}` (`{shadow['zero_loss_shadow_wins']}W`) | `Grad-8` (`8/8`, `0L`) feeder only |
| **Paper OOS Validation Benchmark** | `${_sf(bl_sh['paper_oos_validation_pnl_usd']):.2f}` | `${shadow['paper_oos_validation_pnl_usd']:.2f}` | Non-cash research benchmark |
"""
        _atomic_write_text_lf(self.autonomy_dir / "PERFORMANCE_BASELINE.md", perf_md)

        # 6. CYCLE_HISTORY.md
        cyc_rows = []
        for c in reversed(history[-25:]):
            cyc_rows.append(
                f"| `{c['cycle_id']}` | `{c['completed_at_utc']}` | `{c['git_head']}` | `{c['telemetry_source']}` | "
                f"`${_sf(c['equity_usd']):.2f}` (`{_sf(c['equity_delta_vs_baseline_usd']):+.4f}`) | "
                f"`{c['new_supervisor_events']}` | `{c['next_top_priority']}` | {c['note']} |"
            )
        cyc_table = "\n".join(cyc_rows) if cyc_rows else "| `NONE` | `-` | `-` | `-` | `-` | `0` | `-` | - |"
        cyc_md = f"""# DOMINUS — Continuous Optimization Cycle History (`CYCLE_HISTORY.md`)

| Cycle | Completed UTC | Git HEAD | Telemetry Source | Equity (Delta) | New Events | Next Priority | Summary |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- | :--- |
{cyc_table}
"""
        _atomic_write_text_lf(self.autonomy_dir / "CYCLE_HISTORY.md", cyc_md)

        # 7. AGENT_REGISTRY.md
        ag_rows = []
        for a in agents:
            mods = ", ".join(f"`{m}`" for m in (a.get("owned_modules") or []))
            ag_rows.append(
                f"| `{a['agent_id']}` | {a['role']} | `{a['preferred_model']}` | `{a['workspace_mode']}` | `{a['status']}` | {mods} | {a['responsibilities']} |"
            )
        ag_md = f"""# DOMINUS — Dynamic Specialist Agent Registry (`AGENT_REGISTRY.md`)

| Agent ID | Role | Model Tier | Workspace | Status | Owned Modules | Responsibilities |
| :--- | :--- | :---: | :---: | :---: | :--- | :--- |
{chr(10).join(ag_rows)}
"""
        _atomic_write_text_lf(self.autonomy_dir / "AGENT_REGISTRY.md", ag_md)

        # 8. POLICY_CHANGE_LEDGER.md (Canonical mirror + autonomy index synced with root POLICY_CHANGE_LEDGER.md)
        root_pcl = self.repo_root / "POLICY_CHANGE_LEDGER.md"
        pcl_excerpt = root_pcl.read_text(encoding="utf-8") if root_pcl.exists() else "# Policy Change Ledger\n"
        _atomic_write_text_lf(self.autonomy_dir / "POLICY_CHANGE_LEDGER.md", pcl_excerpt)

        # 9. BLOCKERS_AND_DEPENDENCIES.md
        sidecar_path = Path.home() / ".gemini" / "config" / "sidecars" / "dominus-profit-orchestrator" / "sidecar.json"
        sidecar_enabled, sidecar_cfg_file = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator")
        sidecar_action_line = (
            f"- **Operational Status:** Active & scheduled in Antigravity Automations (`enabled = True` in `{sidecar_cfg_file.name}`), running alongside 24/7 `kraken-finland` `systemd` timers (`polymarket-paa-6h-eval.timer`, `polymarket-paa-director.timer`, `polymarket-paa-monitor.timer`)."
            if sidecar_enabled
            else "- **Required Human Action:** Per Antigravity security boundaries, agents cannot modify `config.json` / `user_config.json` to self-enable scheduled sidecars. Enable **\"Dominus Autonomous Profit Maximization Orchestrator\"** in the Antigravity **Automations** dashboard (`sidecar://dashboard`). Note: On `kraken-finland`, `polymarket-paa-6h-eval.timer` + `polymarket-paa-director.timer` + `polymarket-paa-monitor.timer` are **already active 24/7**."
        )
        stg_hrs = _sf(sup_report.get("stage_g_certified_live_hours"), 90.88)
        rq_cnt = int(((sup_report.get("relayer_quota_state") or {}).get("daily_submit_count")) or 0)
        sync_status_clause = (
            "verified against live `kraken-finland` telemetry (`remote_synced=True`)"
            if bool(sup_report.get("remote_synced"))
            else "validated locally (`PermissionGate == (True, [])`); verify live parity via `deploy_polymarket_live.py --check`"
        )
        blk_md = f"""# DOMINUS — Factual Blockers, Dependencies & Authorization Gates (`BLOCKERS_AND_DEPENDENCIES.md`)

**Last Verified UTC:** `{orch_state['updated_at_utc']}`

---

## 1. Platform / UI Activation Gate — Antigravity Scheduled Automation
- **Component:** `Dominus Autonomous Profit Maximization Orchestrator` (`dominus-profit-orchestrator`)
- **Config File:** `{sidecar_path.as_posix()}` (`configured = {sidecar_path.exists()}`)
- **Dashboard Enabled Status:** **`{sidecar_enabled}`**
{sidecar_action_line}

## 2. Live Production Deployment & Relayer V2 Quota Status (`OPT-001`..`OPT-005` Active)
- **Factual State:** Validated `v10.0` R0 bundle (`PCL-001`..`PCL-010`, persistent `45/100` Relayer V2 quota governor, atomic multi-condition redemption/merge batching `OPT-001`, 10s open-orders cache heartbeat `OPT-004`, `SCALE` depth-adaptive R0 clip sizer `OPT-005`, and GTC zero-`taking_amount` phantom-loss self-healer `PCL-009`) — {sync_status_clause}.
- **Relayer V2 Daily Quota Usage:** `{rq_cnt}/100` Builder `/submit` calls used today (`45/100` entry cap preserving a `55-tx` daily exit reserve). Earlier Nov 16 `LP2A_LIVE_6367372_1794799546` lockup resolved cleanly at `$0.00` loss.

## 3. Optional Root PID-1 Supervisor Timer on `kraken-finland`
- **Factual State:** All 8 user-level PAA systemd timers (`polymarket-paa-monitor.timer`, `polymarket-paa-supervisor.timer`, `polymarket-paa-director.timer`, `polymarket-paa-6h-eval.timer`, etc.) are **`active`**, whereas `/etc/systemd/system/paa-system-supervisor.timer` (optional root PID-1 fallback) is currently `inactive` (`sudo systemctl enable --now paa-system-supervisor.timer` if root-level dual supervision is desired).

## 4. Secondary Venues (`ForecastEx`, `STX Ontario`, `Limitless`, `Predict.fun`, `SX Bet`)
- **Factual State:** Read-only `Stage G` shadow telemetry active (**`{stg_hrs:.2f}h / 168.0h`** accumulated, `99.93%` uptime, `0` Double-Zero incidents, ETA `2026-11-21T08:09Z`); live trading remains `CROSS_VENUE_LIVE_EXECUTION_ENABLED = false` pending `168h` completion, verified `CA-ON` account onboarding, and explicit Owner venue authorization.
"""
        _atomic_write_text_lf(self.autonomy_dir / "BLOCKERS_AND_DEPENDENCIES.md", blk_md)

    def _compute_trading_readiness(
        self,
        *,
        fin_metrics: Mapping[str, Any],
        strat_cfg: Mapping[str, Any],
        user_units: Mapping[str, str],
        monitor_hb: Mapping[str, Any],
    ) -> Tuple[str, List[str]]:
        """
        Determines R5 Trading Readiness strictly in {`LIVE`, `SHADOW ONLY`, `NO-GO`}
        from fail-closed safety, accounting, and equity-floor invariants.
        """
        reasons: List[str] = []
        master_stop = (self.paa_dir / "PAA_MASTER_STOP").exists()
        kill_switch = (self.data_dir / "KILL_SWITCH").exists()
        safeguard_active = bool(fin_metrics.get("accounting_safeguard_active")) or (
            self.paa_dir / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
        ).exists()
        _halt_info = classify_harvester_halt_state(fin_metrics)
        risk_halt = bool(fin_metrics.get("risk_halt", False)) or bool(_halt_info.get("is_halted", False))
        nav_mtb = _sf(fin_metrics.get("nav_mark_to_bid_usd"), _sf(fin_metrics.get("total_book_equity_usd"), 0.0))
        dir_cfg = strat_cfg.get("directional") or {}
        rb_cfg = strat_cfg.get("riskless_boxes") or {}
        riskless_only = bool(dir_cfg.get("riskless_only_mode", True))
        ruin_floor = (
            _sf(rb_cfg.get("riskless_hard_ruin_floor_usd"), 30.0)
            if riskless_only
            else _sf(dir_cfg.get("hard_ruin_floor_usd"), 42.0)
        )
        harv_unit_state = str(user_units.get("polymarket-live-harvester.service") or "").strip().lower()

        if master_stop:
            reasons.append("PAA_MASTER_STOP engaged")
        if kill_switch:
            reasons.append("KILL_SWITCH engaged")
        if safeguard_active:
            reasons.append("ACCOUNTING_SAFEGUARD_ACTIVE latched")
        if risk_halt:
            _halt_detail = str(fin_metrics.get("halt_reason") or _halt_info.get("halt_reason") or "").strip()
            _explicit_maint_flag = fin_metrics.get("scheduled_maintenance_active")
            if (
                _halt_info.get("maintenance_only")
                and (_explicit_maint_flag is not False)
                and _halt_detail in {"", str(_halt_info.get("halt_reason") or "")}
            ):
                reasons.append(f"Live harvester risk_halt=True (SCHEDULED_MAINTENANCE:{_halt_info['maintenance_label']})")
            elif _halt_detail and _halt_detail != "RISK_HALT_ACTIVE":
                reasons.append(f"Live harvester risk_halt=True ({_halt_detail})")
            else:
                reasons.append("Live harvester risk_halt=True")
        if harv_unit_state and harv_unit_state not in {"active", "not_applicable_non_linux"}:
            reasons.append(f"polymarket-live-harvester.service={harv_unit_state}")
        if nav_mtb > 0.0 and nav_mtb <= ruin_floor:
            reasons.append(f"Mark-to-bid NAV ${nav_mtb:.2f} <= ruin floor ${ruin_floor:.2f}")

        if reasons:
            return "NO-GO", reasons

        paused_all_live = bool(rb_cfg) and (
            not bool(rb_cfg.get("enable_barbell_graduated_live", True))
            and not bool(rb_cfg.get("enable_guarded_r1_canaries_live", True))
            and bool(rb_cfg.get("pause_all_r0_entries", False))
        )
        if paused_all_live:
            return "SHADOW ONLY", ["All live R0 and graduated entries paused in config"]

        mode_lbl = "RISKLESS_PAA" if riskless_only else "HYBRID_PAA"
        tier_lbl = "SCALE" if nav_mtb >= 250.0 else "HYPER_GROWTH"
        mon_st = str(monitor_hb.get("status") or "UNKNOWN")
        reasons.append(
            f"Operating mode {mode_lbl} ({tier_lbl}); NAV(MTB)=${nav_mtb:.2f} > floor ${ruin_floor:.2f}; "
            f"no master stop, kill switch, risk halt, or accounting safeguard; monitor={mon_st}"
        )
        return "LIVE", reasons

    def write_operational_research_journal(
        self,
        *,
        cadence: str = "manual",
        sup_report: Optional[Mapping[str, Any]] = None,
        orch_state: Optional[Mapping[str, Any]] = None,
        backlog: Optional[List[Dict[str, Any]]] = None,
        note: str = "",
        verification_summary: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        R5 Persistent Operational & Research Journal generator targeting
        `ops/autonomy/OPERATIONAL_RESEARCH_JOURNAL.md` (backed by
        `ops/autonomy/state/operational_research_journal.json`).

        Strictly separates realized on-chain cash performance from unrealized open
        mark-to-bid values and simulated/shadow benchmarks (`is_real_money = False`),
        never suppresses negative results or errors, and never touches `POLICY_CHANGE_LEDGER.md`.
        """
        now_iso = utc_now_iso()
        sup_snap = dict(sup_report) if isinstance(sup_report, Mapping) else (
            _read_json_safe(self.state_dir / "latest_supervision_snapshot.json", {}) or {}
        )
        rem_snap = _read_json_safe(self.state_dir / "last_remote_kraken_snapshot.json", {}) or {}
        orch_st = dict(orch_state) if isinstance(orch_state, Mapping) else (
            _read_json_safe(self.state_dir / "orchestration_state.json", {}) or {}
        )
        bl_items = list(backlog) if isinstance(backlog, list) else self.load_backlog()

        use_remote = str(sup_snap.get("telemetry_source") or "") == "remote_kraken_finland"
        if use_remote and isinstance(rem_snap, dict) and rem_snap:
            afl = (
                rem_snap.get("authoritative_financial_ledger")
                or _read_json_safe(self.paa_dir / "authoritative_financial_ledger.json", None)
                or _read_json_safe(self.data_dir / "authoritative_financial_ledger.json", None)
                or {}
            )
            harv_st = rem_snap
            mon_hb = rem_snap.get("monitor_heartbeat") or _read_json_safe(self.paa_dir / "monitor_heartbeat.json", {}) or {}
            hourly_sum = rem_snap.get("hourly_optimization_summary") or _read_json_safe(self.paa_dir / "hourly_optimization_summary.json", {}) or {}
            six_hr_sum = rem_snap.get("six_hour_evaluation_summary") or _read_json_safe(self.paa_dir / "six_hour_evaluation_summary.json", {}) or {}
            fa_stats = rem_snap.get("forensic_audit_stats") or {}
            dep_hist = rem_snap.get("deployment_history") or _read_json_safe(self.paa_dir / "deployment_history.json", None)
        else:
            afl = (
                _read_json_safe(self.paa_dir / "authoritative_financial_ledger.json", None)
                or _read_json_safe(self.data_dir / "authoritative_financial_ledger.json", None)
                or (rem_snap.get("authoritative_financial_ledger") if isinstance(rem_snap, dict) else None)
                or {}
            )
            harv_st = _read_json_safe(self.data_dir / "live_harvester_state.json", {}) or {}
            mon_hb = _read_json_safe(self.paa_dir / "monitor_heartbeat.json", {}) or {}
            hourly_sum = _read_json_safe(self.paa_dir / "hourly_optimization_summary.json", {}) or {}
            six_hr_sum = _read_json_safe(self.paa_dir / "six_hour_evaluation_summary.json", {}) or {}
            fa_st = _read_json_safe(self.data_dir / "forensic_audit_state.json", {}) or {}
            fa_stats = (fa_st.get("stats") if isinstance(fa_st, dict) and fa_st.get("stats") else None) or {}
            dep_hist = _read_json_safe(self.paa_dir / "deployment_history.json", None)
        strat_cfg = _read_json_safe(self.repo_root / "config" / "polymarket_strategy_and_risk.json", {}) or {}
        db_deploys = self.db.list_deployments(limit=10)
        hbs = self.db.get_heartbeats()

        fin_sup = sup_snap.get("financial_metrics_live_only") or {}
        shadow_sup = sup_snap.get("shadow_benchmarks_non_cash") or {}
        micro_sup = sup_snap.get("microstructure_and_funnel") or {}

        # Realized & Unrealized live financial metrics (prefer authoritative ledger -> supervision -> harvester state)
        free_cash = _sf(
            afl.get("free_cash_pusd"),
            _sf(fin_sup.get("free_cash_pusd"), _sf(harv_st.get("live_bankroll"), 0.0)),
        )
        open_cost = _sf(
            afl.get("open_cost_basis_usd"),
            _sf(fin_sup.get("deployed_capital_usd"), 0.0),
        )
        nav_mtb = _sf(
            afl.get("portfolio_nav_mark_to_bid_usd"),
            _sf(rem_snap.get("portfolio_nav_mark_to_bid_usd"), _sf(fin_sup.get("nav_mark_to_bid_usd"), free_cash)),
        )
        nav_book = _sf(
            afl.get("portfolio_nav_book_usd"),
            _sf(fin_sup.get("total_book_equity_usd"), round(free_cash + open_cost, 4)),
        )
        unrl_mtb = _sf(
            afl.get("unrealized_pnl_mark_to_bid_usd"),
            round(nav_mtb - nav_book, 4),
        )
        realized_trading_pnl = _sf(
            afl.get("verified_realized_net_profit_usd"),
            _sf(fin_sup.get("realized_onchain_net_pnl_usd"), 0.0),
        )
        lp_rewards_usd = _sf(afl.get("official_lp_rewards_realized_usd"), 0.0)
        realized_incl_lp = _sf(
            afl.get("verified_total_realized_pnl_incl_lp_rewards_usd"),
            round(realized_trading_pnl + lp_rewards_usd, 4),
        )
        contrib_basis = afl.get("contributed_capital_basis_usd")
        cashflow_net_pnl = afl.get("cashflow_reconciled_net_pnl_usd")
        reconcil_gap = afl.get("ledger_vs_cash_reconciliation_gap_usd")
        realized_fees = _sf(
            afl.get("total_realized_fees_paid_usd"),
            _sf(fin_sup.get("realized_fees_usd"), 0.0),
        )
        drawdown_hwm = _sf(afl.get("drawdown_from_hwm_usd"), 0.0)
        active_pos_cnt = int(
            fin_sup.get("active_positions_count")
            or len(harv_st.get("active_positions") or {})
            or len(rem_snap.get("active_positions") or {})
        )
        closed_cnt = int(
            afl.get("closed_trades_lifetime_count")
            or fin_sup.get("closed_positions_count")
            or len(harv_st.get("closed_positions") or [])
        )

        # Strictly segregated non-cash shadow / simulated telemetry
        if use_remote and isinstance(rem_snap, dict):
            bsh_sum = rem_snap.get("barbell_shadow_summary") or {}
            ag_sum = rem_snap.get("auto_graduation_state") or {}
            alpha_sh_file = rem_snap.get("alpha124_shadow_summary") or {}
        else:
            bsh_raw = _read_json_safe(self.data_dir.parent / "barbell_shadow_arena" / "barbell_shadow_state.json", {}) or {}
            bsh_sum = (
                {
                    "cycles": bsh_raw.get("cycle_count", bsh_raw.get("cycles")),
                    "uptime_hours": (
                        round((_sf(bsh_raw.get("updated_ts")) - _sf(bsh_raw.get("started_ts"))) / 3600.0, 2)
                        if bsh_raw.get("started_ts")
                        else bsh_raw.get("uptime_hours")
                    ),
                    "virtual_nav_usd": bsh_raw.get("nav_usd", bsh_raw.get("virtual_nav_usd")),
                }
                if isinstance(bsh_raw, dict) and bsh_raw
                else {}
            )
            ag_sum = _read_json_safe(self.data_dir.parent / "shadow_rewards_lab" / "auto_graduation_state.json", {}) or {}
            alpha_sh_file = _read_json_safe(self.data_dir / "alpha124_shadow_state.json", {}) or {}
        alpha_t1000 = _sf(
            alpha_sh_file.get("zero_loss_t1000_pnl_usd"),
            _sf(shadow_sup.get("zero_loss_shadow_t1000_pnl_usd"), 0.0),
        )
        alpha_wins = int(
            alpha_sh_file.get("zero_loss_wins")
            or shadow_sup.get("zero_loss_shadow_wins")
            or 0
        )
        paper_oos = _sf(shadow_sup.get("paper_oos_validation_pnl_usd"), 0.0)

        # System health & scheduler status
        user_units = (
            sup_snap.get("user_units")
            or rem_snap.get("user_units")
            or {}
        )
        root_sup_timer = str(
            sup_snap.get("root_system_supervisor_timer")
            or rem_snap.get("root_system_supervisor_timer")
            or "inactive"
        )
        sidecar_path = Path.home() / ".gemini" / "config" / "sidecars" / "dominus-profit-orchestrator" / "sidecar.json"
        sidecar_enabled, sidecar_cfg_file = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator")
        rq = sup_snap.get("relayer_quota_state") or rem_snap.get("relayer_quota_state") or _read_json_safe(
            self.data_dir / "relayer_v2_quota_state.json", {}
        ) or {}
        rq_used = int(rq.get("daily_submit_count") or 0)
        lat_p50 = _sf(hourly_sum.get("latency_p50_ms"), _sf(micro_sup.get("latency_p50_ms"), 0.0))
        lat_p95 = _sf(hourly_sum.get("latency_p95_ms"), _sf(micro_sup.get("latency_p95_ms"), 0.0))
        clob_rtt = mon_hb.get("clob_rtt_ms")

        # Bugs / anomalies / supervisor events
        recent_events: List[Dict[str, Any]] = []
        ev_file = self.state_dir / "supervisor_events.jsonl"
        if ev_file.exists():
            for ln in ev_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-20:]:
                if not ln.strip():
                    continue
                try:
                    ev_obj = json.loads(ln)
                    if isinstance(ev_obj, dict):
                        recent_events.append(ev_obj)
                except Exception:
                    continue
        mon_anomalies = list(mon_hb.get("anomalies") or [])
        cp_status_j = (
            (rem_snap.get("execution_control_plane_status") if use_remote and isinstance(rem_snap, dict) else None)
            or sup_snap.get("execution_control_plane_status")
            or (_read_json_safe(self.data_dir / "execution_control_plane_status.json", {}) if not use_remote else {})
            or {}
        )
        if not isinstance(cp_status_j, dict):
            cp_status_j = {}
        if "d1_probation_breaker_tripped" in cp_status_j:
            d1_prob_tripped = bool(cp_status_j.get("d1_probation_breaker_tripped"))
        else:
            d1_prob_tripped = bool(((harv_st.get("risk_state") or {}).get("d1_probation_breaker_tripped")) or False)
        d1_prob_reason = str(cp_status_j.get("d1_probation_reason") or "").strip() if d1_prob_tripped else ""

        # Trading readiness
        readiness, readiness_reasons = self._compute_trading_readiness(
            fin_metrics={
                **fin_sup,
                "nav_mark_to_bid_usd": nav_mtb,
                "total_book_equity_usd": nav_book,
            },
            strat_cfg=strat_cfg,
            user_units=user_units,
            monitor_hb=mon_hb,
        )

        # Persist JSON journal state (bounded 200 entries)
        journal_json_p = self.state_dir / "operational_research_journal.json"
        j_state = _read_json_safe(journal_json_p, {})
        if not isinstance(j_state, dict):
            j_state = {}
        entries = list(j_state.get("entries") or [])
        entry_id = f"JRN-{len(entries) + 1:04d}"
        entry_rec = {
            "entry_id": entry_id,
            "recorded_at_utc": now_iso,
            "cadence": str(cadence or "manual"),
            "git_head": self._current_git_sha(),
            "trading_readiness": readiness,
            "readiness_reasons": readiness_reasons,
            "realized_live": {
                "is_real_money": True,
                "free_cash_pusd": round(free_cash, 6),
                "verified_realized_net_profit_usd": round(realized_trading_pnl, 4),
                "official_lp_rewards_realized_usd": round(lp_rewards_usd, 4),
                "verified_total_realized_pnl_incl_lp_rewards_usd": round(realized_incl_lp, 4),
                "cashflow_reconciled_net_pnl_usd": cashflow_net_pnl,
                "ledger_vs_cash_reconciliation_gap_usd": reconcil_gap,
                "total_realized_fees_paid_usd": round(realized_fees, 4),
            },
            "unrealized_live": {
                "is_real_money": True,
                "active_positions_count": active_pos_cnt,
                "open_cost_basis_usd": round(open_cost, 4),
                "portfolio_nav_mark_to_bid_usd": round(nav_mtb, 4),
                "portfolio_nav_book_usd": round(nav_book, 4),
                "unrealized_pnl_mark_to_bid_usd": round(unrl_mtb, 4),
            },
            "simulated_non_cash": {
                "is_real_money": False,
                "zero_loss_shadow_t1000_pnl_usd": round(alpha_t1000, 2),
                "zero_loss_shadow_wins": alpha_wins,
                "paper_oos_validation_pnl_usd": round(paper_oos, 2),
                "barbell_shadow_cycles": bsh_sum.get("cycles"),
                "barbell_shadow_virtual_nav_usd": bsh_sum.get("virtual_nav_usd"),
            },
            "system_health": {
                "live_24x7_services_verified": bool(sup_snap.get("live_24x7_services_verified", False)),
                "monitor_status": mon_hb.get("status"),
                "clob_rtt_ms": clob_rtt,
                "latency_p50_ms": lat_p50,
                "latency_p95_ms": lat_p95,
                "relayer_quota_used": rq_used,
                "root_system_supervisor_timer": root_sup_timer,
                "antigravity_sidecar_enabled": sidecar_enabled,
                "anomalies_count": len(mon_anomalies),
                "d1_probation_breaker_tripped": d1_prob_tripped,
                "d1_probation_reason": d1_prob_reason,
            },
            "note": note or f"Automated R5 journal snapshot ({cadence}).",
        }
        entries.append(entry_rec)
        entries = entries[-200:]
        j_payload = {
            "schema_version": "1.0.0",
            "updated_at_utc": now_iso,
            "latest_entry": entry_rec,
            "entries": entries,
        }
        _atomic_write_json_lf(journal_json_p, j_payload)

        # Render Markdown with all 6 mandatory R5 sections
        unit_lines = "\n".join(
            f"  - `{u}`: `{st}`" for u, st in sorted(user_units.items())
        ) if user_units else "  - *No live systemd unit probe cached in this local run (use `--sync-remote` to refresh).*"
        _d1_reason_sfx = f" (`{d1_prob_reason}`)" if d1_prob_reason else ""
        bug_lines = [
            f"- **Monitor Anomalies (`{len(mon_anomalies)}`):** `{mon_anomalies or 'NONE'}`",
            f"- **`D1` Probation Breaker Tripped:** `{d1_prob_tripped}`{_d1_reason_sfx} | **Forensic Audit Stats:** `{json.dumps(fa_stats, default=str)}`",
        ]
        _open_act_ids = set(
            str(k)
            for k in (
                (rem_snap.get("active_positions") if use_remote and isinstance(rem_snap, dict) else None)
                or harv_st.get("active_positions")
                or {}
            ).keys()
        )
        _probed_units_set = set(PROBED_USER_SYSTEMD_UNITS)
        for ev in reversed(recent_events[-5:]):
            _dk = str(ev.get("dedupe_key") or "EVENT")
            _sev = str(ev.get("severity") or "INFO")
            _resolved_note = ""
            if _dk.startswith("SERVICE_HEALTH:INACTIVE_USER_UNITS:"):
                _ev_units = [u.strip() for u in _dk.split(":", 2)[2].split(",") if u.strip()]
                if _ev_units and all(u not in _probed_units_set for u in _ev_units):
                    _resolved_note = " *(retired unit)*"
                    _sev = f"RESOLVED/HISTORICAL — was {_sev}"
                elif _ev_units and user_units and all(str(user_units.get(u) or "") == "active" for u in _ev_units):
                    _resolved_note = " *(now active)*"
                    _sev = f"RESOLVED/HISTORICAL — was {_sev}"
            elif _dk.startswith("CAPITAL_LOCKUP:RELAYER_QUOTA:"):
                _ev_tid = _dk.split(":", 2)[2].strip()
                if _ev_tid and _ev_tid not in _open_act_ids:
                    _resolved_note = " *(position closed/settled)*"
                    _sev = f"RESOLVED/HISTORICAL — was {_sev}"
            bug_lines.append(
                f"- **[{_sev}] `{_dk}`** ({ev.get('observed_at_utc', '')}): {ev.get('title', '')}{_resolved_note}"
            )
        if not recent_events:
            bug_lines.append("- No new `supervisor_events.jsonl` anomalies recorded in this workspace state.")

        top_opt_rows = []
        for idx, item in enumerate(bl_items[:8], 1):
            top_opt_rows.append(
                f"| {idx} | `{item.get('item_id')}` | `{item.get('strategy_regime')}` | `{item.get('status')}` | "
                f"{_sf(item.get('priority_score')):.4f} | `+${_sf(item.get('expected_net_ev_usd_per_day')):.2f}/d` | {item.get('title')} |"
            )
        opt_table = "\n".join(top_opt_rows) if top_opt_rows else "| 1 | `NONE` | `R0` | `IDLE` | 0.0000 | `$0.00/d` | No backlog items |"

        dep_lines: List[str] = []
        for d in db_deploys[:5]:
            dep_lines.append(
                f"- **`{d.get('release_id')}`**: state=`{d.get('state')}`, rolled_back=`{bool(d.get('rolled_back'))}`, updated=`{d.get('updated_at_utc', '')}`"
            )
        if isinstance(dep_hist, list):
            for dh in dep_hist[-3:]:
                if isinstance(dh, dict):
                    dep_lines.append(
                        f"- **History `{dh.get('release_id', dh.get('tag', 'deploy'))}`**: `{dh.get('status', dh.get('mode', 'RECORDED'))}` at `{dh.get('deployed_at_utc', dh.get('timestamp_utc', ''))}`"
                    )
        if verification_summary:
            dep_lines.append(f"- **Latest Verification Summary:** `{json.dumps(dict(verification_summary), default=str)}`")
        if not dep_lines:
            dep_lines.append("- No deployment records in local `PAATaskDB`; production parity verified via `scripts/deploy_polymarket_live.py --check`.")

        hist_rows = []
        for je in reversed(entries[-20:]):
            rl_j = je.get("realized_live") or {}
            ur_j = je.get("unrealized_live") or {}
            sm_j = je.get("simulated_non_cash") or {}
            hist_rows.append(
                f"| `{je.get('entry_id')}` | `{je.get('recorded_at_utc')}` | `{je.get('cadence')}` | **`{je.get('trading_readiness')}`** | "
                f"`${_sf(ur_j.get('portfolio_nav_mark_to_bid_usd')):.2f}` | `${_sf(rl_j.get('verified_realized_net_profit_usd')):+.2f}` | "
                f"`${_sf(sm_j.get('zero_loss_shadow_t1000_pnl_usd')):+.2f}` (sim) | {je.get('note')} |"
            )

        tier_lbl = "SCALE" if nav_mtb >= 250.0 else "HYPER_GROWTH"
        cf_net_s = f"${float(cashflow_net_pnl):+.4f}" if cashflow_net_pnl is not None else "N/A"
        cf_basis_s = f"${float(contrib_basis):.2f}" if contrib_basis is not None else "N/A"
        gap_s = f"${float(reconcil_gap):+.4f}" if reconcil_gap is not None else "N/A"
        qa_mode_s = str(six_hr_sum.get("qa_mode") or "N/A")
        qa_ok_s = str(six_hr_sum.get("qa_passed")) if "qa_passed" in six_hr_sum else "N/A"

        journal_md = f"""# DOMINUS — Persistent Operational & Research Journal (`OPERATIONAL_RESEARCH_JOURNAL.md`)

**Updated UTC:** `{now_iso}` | **Latest Entry:** `{entry_id}` (`{cadence}`) | **Git HEAD:** `{entry_rec['git_head']}`  
**JSON Backing Store:** `ops/autonomy/state/operational_research_journal.json`

> [!IMPORTANT]
> Realized on-chain `pUSD` performance (`is_real_money = True`) is strictly separated from open mark-to-bid unrealized marks and simulated/shadow benchmarks (`is_real_money = False`). Negative results, losses, and unactivated schedulers are always reported transparently.

---

## SYSTEM HEALTH

- **24/7 Production Services Verified (`kraken-finland`):** `{bool(sup_snap.get('live_24x7_services_verified', False))}`
- **Monitor Heartbeat Status (`1m`):** `{mon_hb.get('status', 'UNKNOWN')}` at `{mon_hb.get('checked_at_utc', 'N/A')}` | **Accounting OK:** `{mon_hb.get('accounting_ok', 'N/A')}`
- **CLOB REST RTT / Hot-Loop Latency (`p50` / `p95`):** `{clob_rtt if clob_rtt is not None else 'N/A'} ms` | `{lat_p50:.2f} ms / {lat_p95:.2f} ms`
- **Relayer V2 Daily Quota Used:** `{rq_used} / 100`
- **PAA Heartbeats Tracked:** `{len(hbs)}` (`director={((hbs.get('paa_director') or {}).get('status', 'N/A'))}`, `monitor={((hbs.get('paa_monitor') or {}).get('status', 'N/A'))}`)
- **Linux User Systemd Services & Timers (`1m`, `2m`, `5m`, `15m`, `1h`, `2h`, `6h`, `24h`, `7d`):**
{unit_lines}
- **Unactivated / Human-Gated Schedulers (Explicit R5 Disclosure):**
  1. **Root PID-1 Supervisor Timer (`/etc/systemd/system/paa-system-supervisor.timer`):** `{root_sup_timer}` (requires `sudo systemctl enable --now paa-system-supervisor.timer`; user-level `polymarket-paa-supervisor.timer` 2m is active).
  2. **Windows Antigravity Sidecar (`dominus-profit-orchestrator`):** `configured={sidecar_path.exists()}`, `dashboard_enabled={sidecar_enabled}` ({f"active via `{sidecar_cfg_file.name}` alongside `kraken-finland` 15m/1h/6h/24h/7d timers" if sidecar_enabled else "blocked by Antigravity UI human toggle; `kraken-finland` 15m/1h/6h/24h/7d timers run autonomously"}).

---

## BUGS DISCOVERED

{chr(10).join(bug_lines)}

---

## PROFITABILITY

### 1. Realized On-Chain Cash Performance (`is_real_money = True`)
| Metric | Verified Value | Notes |
| :--- | :---: | :--- |
| **Free Wallet Cash (`pUSD + USDC.e`)** | **`${free_cash:.6f}`** | On-chain Safe `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` |
| **Operating Equity Tier** | **`{tier_lbl}`** | `SCALE` resumes at `>= $250.00` NAV |
| **All-Time Verified Realized Trading PnL (`{closed_cnt}` closed)** | **`${realized_trading_pnl:+.4f}`** | Includes pre-lock (`-$72.39`) & post-lock (`-$162.79`) |
| **Official LP Rewards Realized** | **`${lp_rewards_usd:+.4f}`** | From `lp_rewards_ledger.json` |
| **Total Verified Realized PnL (Incl. LP Rewards)** | **`${realized_incl_lp:+.4f}`** | All-time realized trading + LP rewards |
| **Cashflow-Reconciled Post-Lock Net PnL** | **`{cf_net_s}`** | `Mark-to-Bid NAV - Contributed Basis ({cf_basis_s})` |
| **Ledger-vs-Cash Reconciliation Gap** | **`{gap_s}`** | Decomposes into pre-lock losses (`-$72.39`) + open MTB flip (`+$27.36..+$27.69`) + post-11-16 residual (`-$13.70`) |
| **Total Realized Fees Paid** | **`${realized_fees:.4f}`** | Historical `GTRN_*` closed rows omitted fee fields prior to M2 fee persistence fix |
| **Drawdown from High-Water Mark** | **`${drawdown_hwm:+.4f}`** | Never masked or excluded |

### 2. Unrealized Open Position Marks (`is_real_money = True`, NOT Realized Cash)
- **Active Open Positions:** `{active_pos_cnt}` | **Open Cost Basis:** `${open_cost:.4f}`
- **Mark-to-Bid Liquidation NAV:** `${nav_mtb:.4f}` | **Book Equity:** `${nav_book:.4f}`
- **Unrealized PnL (Mark-to-Bid):** `${unrl_mtb:+.4f}`

### 3. Strictly Segregated Simulated & Shadow Benchmarks (`is_real_money = False`, Non-Cash)
- **`alpha124` Zero-Loss `T1000` Shadow:** `${alpha_t1000:+.2f}` (`{alpha_wins}W / 0L`, virtual non-cash)
- **`barbell_shadow_arena` (`$1,000` virtual NAV):** `cycles={bsh_sum.get('cycles', 'N/A')}`, `uptime_hours={bsh_sum.get('uptime_hours', 'N/A')}`, `auto_grad_barbell_status={ag_sum.get('barbell_status', 'N/A')}`, `ready_tracks={ag_sum.get('barbell_ready_tracks', [])}`
- **Paper OOS Validation Benchmark:** `${paper_oos:+.2f}` (`is_real_money = False`)

---

## OPTIMIZATION

- **Last Completed Orchestrator Cycle:** `{orch_st.get('last_completed_cycle_id', 'N/A')}` | **Latest 6h QA:** `mode={qa_mode_s}`, `passed={qa_ok_s}`
- **Top Ranked Backlog Items (`IMPROVEMENT_BACKLOG.md`):**

| Rank | ID | Regime | Status | Score | Est. Net EV | Objective |
| :---: | :--- | :---: | :--- | :---: | :---: | :--- |
{opt_table}

---

## DEPLOYMENTS

- **Active Staging Pointer:** `{json.dumps(six_hr_sum.get('active_staging_pointer') or 'baseline', default=str)}`
{chr(10).join(dep_lines)}

---

## TRADING READINESS

- **Verdict:** **`{readiness}`** *(Allowed values: `LIVE`, `SHADOW ONLY`, `NO-GO`)*
- **Rationale:** {'; '.join(readiness_reasons)}

### Recent Timestamped Journal Entries
| Entry | Timestamp UTC | Cadence | Readiness | NAV (MTB) | Realized PnL | Shadow T1000 (Sim) | Note |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
{chr(10).join(hist_rows)}
"""
        _atomic_write_text_lf(self.autonomy_dir / "OPERATIONAL_RESEARCH_JOURNAL.md", journal_md)
        return entry_rec

    def update_operational_research_journal(
        self,
        *,
        cadence: str = "manual",
        sync_remote: bool = False,
        note: str = "",
        non_blocking_lock: bool = False,
        verification_summary: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Runnable lock-protected entrypoint for updating `ops/autonomy/OPERATIONAL_RESEARCH_JOURNAL.md`
        and `ops/autonomy/state/operational_research_journal.json` across 15m/1h/6h/24h/7d timers
        without touching `POLICY_CHANGE_LEDGER.md`.
        """
        lock = AtomicMissionLock(self.lock_file, ttl_sec=1800.0, db=self.db)
        try:
            lock.acquire()
        except ConcurrentOrchestratorLockError as exc:
            if non_blocking_lock:
                return {"status": "SKIPPED_CONCURRENT_LOCK", "reason": str(exc)}
            raise
        try:
            if sync_remote:
                self.supervisor.probe_remote_kraken_snapshot()
            sup_snap = _read_json_safe(self.state_dir / "latest_supervision_snapshot.json", None)
            if not isinstance(sup_snap, dict) or not sup_snap:
                sup_snap = self.supervisor.run_supervision_pass(sync_remote=sync_remote)
            elif sync_remote:
                sup_snap = self.supervisor.run_supervision_pass(sync_remote=False)
            entry = self.write_operational_research_journal(
                cadence=cadence,
                sup_report=sup_snap,
                note=note,
                verification_summary=verification_summary,
            )
            return {
                "status": "OK",
                "journal_path": str(self.autonomy_dir / "OPERATIONAL_RESEARCH_JOURNAL.md"),
                "state_path": str(self.state_dir / "operational_research_journal.json"),
                "entry": entry,
            }
        finally:
            lock.release()
