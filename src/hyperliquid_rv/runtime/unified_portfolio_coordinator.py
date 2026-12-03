"""Phase 7 Single-Account Unified Portfolio Coordinator & Global Kill-Switch (Pure Stdlib).

Arbitrates shared margin, gross leverage, coin-conflict policy, exchange position
reconciliation, and daily/total drawdown circuit breakers across BOTH live engines
(Engine 1 ``1h`` Cascade + Idle-Cash Carry and Engine 2 ``WS 120m/480m`` Intra-Bar
Cascade) operating on a single Hyperliquid ``unifiedAccount``.

Safety invariants:
  - Pure Python 3.12 stdlib core (zero third-party dependencies).
  - Cross-process atomic file lock (``O_CREAT | O_EXCL`` with stale-lock TTL recovery)
    + atomic ``os.replace`` JSON state persistence + SHA-256 hash-chained journal.
  - Fail-closed global kill-switch (``global_halt_state.json``) automatically latched
    on daily loss breach, total drawdown breach, or exchange position drift.
  - Never touches ``/exchange`` directly and verifies ``live_trading_enabled == False``
    by default unless an explicit opt-in flag is provided by the caller.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Any, Iterator, Mapping, Optional

from src.hyperliquid_rv.config import load_config, validate_config
from src.hyperliquid_rv.exchange.client import LiveTradingDisabledError
from src.hyperliquid_rv.ledger.journal import EventJournal


@dataclass(frozen=True)
class CoordinatorConfig:
    state_dir: str = "data/hyperliquid_rv/phase7_readiness/coordinator"
    max_combined_gross_leverage: float = 6.0
    reserve_cash_frac: float = 0.15
    max_total_slots: int = 5
    max_daily_loss_pct: float = 5.0
    max_total_drawdown_pct: float = 12.0
    max_reconcile_drift_usd: float = 2.50
    allow_opposite_netting: bool = False
    lock_timeout_sec: float = 5.0
    lock_stale_sec: float = 30.0
    require_mainnet_read_only_lock: bool = True


@dataclass(frozen=True)
class AllocationDecision:
    approved: bool
    reason: str
    approved_notional_usd: float
    combined_gross_before_usd: float
    combined_gross_after_usd: float
    combined_leverage_after: float
    active_slots_count: int


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _utc_day(ts_ms: int) -> str:
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")


def _default_state() -> dict[str, Any]:
    return {
        "schema_version": "phase7_unified_coordinator_v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "updated_at_utc": "",
        "peak_equity_usd": 0.0,
        "last_equity_usd": 0.0,
        "daily_anchor_utc_day": "",
        "daily_anchor_equity_usd": 0.0,
        "max_drawdown_pct": 0.0,
        "daily_drawdown_pct": 0.0,
        "allocations_approved": 0,
        "allocations_rejected": 0,
        "reconcile_checks": 0,
        "reconcile_drifts_detected": 0,
        "active_slots": {},  # slot_id -> slot dict
    }


class UnifiedPortfolioCoordinator:
    """Process-safe single-account margin, coin-conflict, and kill-switch coordinator."""

    def __init__(
        self,
        cfg: CoordinatorConfig,
        *,
        repo_root: Optional[Path] = None,
    ) -> None:
        self.cfg = cfg
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]
        if self.cfg.require_mainnet_read_only_lock:
            rv_cfg = load_config(self.repo_root / "config" / "hyperliquid_rv_config.json", repo_root=self.repo_root)
            validate_config(rv_cfg)
            if rv_cfg.live_trading_enabled or not rv_cfg.networks["mainnet"].read_only:
                raise LiveTradingDisabledError("Mainnet read-only lock violated during coordinator init")

        self.state_dir = Path(self.cfg.state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.state_dir / "coordinator_state.json"
        self.halt_path = self.state_dir / "global_halt_state.json"
        self.lock_path = self.state_dir / "coordinator.lock"
        self.journal = EventJournal(self.state_dir / "coordinator_journal.jsonl")

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        deadline = time.monotonic() + float(self.cfg.lock_timeout_sec)
        fd: Optional[int] = None
        while True:
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(fd, f"{os.getpid()}:{int(time.time())}\n".encode("ascii"))
                break
            except FileExistsError:
                try:
                    age = time.time() - self.lock_path.stat().st_mtime
                    if age > float(self.cfg.lock_stale_sec):
                        self.lock_path.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Could not acquire coordinator lock within {self.cfg.lock_timeout_sec}s")
                time.sleep(0.02)
        try:
            yield
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                self.lock_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _load_state_unlocked(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    base = _default_state()
                    base.update(raw)
                    if not isinstance(base.get("active_slots"), dict):
                        base["active_slots"] = {}
                    return base
            except Exception:
                pass
        return _default_state()

    def _save_state_unlocked(self, state: dict[str, Any]) -> None:
        state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
        _atomic_write_json(self.state_path, state)

    def is_halted(self) -> tuple[bool, str]:
        if not self.halt_path.is_file():
            return False, ""
        try:
            raw = json.loads(self.halt_path.read_text(encoding="utf-8"))
            if bool(raw.get("halted")):
                return True, str(raw.get("reason") or "global_halt_latched")
        except Exception:
            return True, "global_halt_file_unreadable"
        return False, ""

    def trigger_kill_switch(self, reason: str, *, actor: str = "coordinator", now_ms: Optional[int] = None) -> dict[str, Any]:
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        payload = {
            "halted": True,
            "reason": str(reason),
            "actor": str(actor),
            "triggered_at_ts_ms": ts,
            "triggered_at_utc": datetime.fromtimestamp(ts / 1000.0, tz=timezone.utc).isoformat(),
        }
        with self._file_lock():
            _atomic_write_json(self.halt_path, payload)
            self.journal.append({"type": "COORDINATOR_KILL_SWITCH_LATCHED", "ts_ms": ts, **payload})
        return payload

    def clear_kill_switch(self, *, operator_note: str, now_ms: Optional[int] = None) -> dict[str, Any]:
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        payload = {
            "halted": False,
            "reason": "",
            "cleared_note": str(operator_note),
            "cleared_at_ts_ms": ts,
            "cleared_at_utc": datetime.fromtimestamp(ts / 1000.0, tz=timezone.utc).isoformat(),
        }
        with self._file_lock():
            _atomic_write_json(self.halt_path, payload)
            self.journal.append({"type": "COORDINATOR_KILL_SWITCH_CLEARED", "ts_ms": ts, **payload})
        return payload

    def update_equity_snapshot(self, equity_usd: float, *, now_ms: Optional[int] = None) -> dict[str, Any]:
        """Update unified equity high-water & daily anchor; auto-latch kill-switch on DD breach."""
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        eq = float(equity_usd)
        if not math.isfinite(eq) or eq <= 0.0:
            self.trigger_kill_switch(f"invalid_equity_snapshot:{equity_usd}", actor="equity_guard", now_ms=ts)
            return {"halted": True, "reason": "invalid_equity_snapshot"}

        day_str = _utc_day(ts)
        breach_reason = ""
        with self._file_lock():
            st = self._load_state_unlocked()
            pk = max(float(st.get("peak_equity_usd") or 0.0), eq)
            st["peak_equity_usd"] = round(pk, 6)
            st["last_equity_usd"] = round(eq, 6)
            if st.get("daily_anchor_utc_day") != day_str or float(st.get("daily_anchor_equity_usd") or 0.0) <= 0.0:
                st["daily_anchor_utc_day"] = day_str
                st["daily_anchor_equity_usd"] = round(eq, 6)
            day_anc = float(st["daily_anchor_equity_usd"])

            total_dd_pct = ((pk - eq) / max(1e-12, pk)) * 100.0
            daily_dd_pct = max(0.0, ((day_anc - eq) / max(1e-12, day_anc)) * 100.0)
            st["max_drawdown_pct"] = round(max(float(st.get("max_drawdown_pct") or 0.0), total_dd_pct), 4)
            st["daily_drawdown_pct"] = round(daily_dd_pct, 4)
            self._save_state_unlocked(st)

            if total_dd_pct >= float(self.cfg.max_total_drawdown_pct):
                breach_reason = f"total_drawdown_breach:{total_dd_pct:.2f}pct>={self.cfg.max_total_drawdown_pct:.2f}pct"
            elif daily_dd_pct >= float(self.cfg.max_daily_loss_pct):
                breach_reason = f"daily_loss_breach:{daily_dd_pct:.2f}pct>={self.cfg.max_daily_loss_pct:.2f}pct"

        if breach_reason:
            self.trigger_kill_switch(breach_reason, actor="drawdown_circuit_breaker", now_ms=ts)
            return {"halted": True, "reason": breach_reason, "total_dd_pct": round(total_dd_pct, 4), "daily_dd_pct": round(daily_dd_pct, 4)}
        return {"halted": False, "reason": "", "total_dd_pct": round(total_dd_pct, 4), "daily_dd_pct": round(daily_dd_pct, 4)}

    def request_slot_allocation(
        self,
        *,
        engine_id: str,
        slot_id: str,
        slot_type: str,
        target_weights: Mapping[str, float],
        requested_notional_usd: float,
        equity_usd: float,
        now_ms: Optional[int] = None,
    ) -> AllocationDecision:
        """Atomically approve or deny a new slot against shared margin, slots, and coin conflicts."""
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        eq_check = self.update_equity_snapshot(equity_usd, now_ms=ts)
        halted, halt_reason = self.is_halted()
        if halted or eq_check.get("halted"):
            return AllocationDecision(
                approved=False,
                reason=f"global_kill_switch:{halt_reason or eq_check.get('reason')}",
                approved_notional_usd=0.0,
                combined_gross_before_usd=0.0,
                combined_gross_after_usd=0.0,
                combined_leverage_after=0.0,
                active_slots_count=0,
            )

        norm_sum = math.fsum(abs(float(w)) for w in target_weights.values())
        req_ntl = float(requested_notional_usd)
        if norm_sum <= 1e-12 or req_ntl <= 0.0 or equity_usd <= 0.0:
            return AllocationDecision(False, "invalid_weights_or_notional", 0.0, 0.0, 0.0, 0.0, 0)
        norm_w = {str(c): round(float(w) / norm_sum, 6) for c, w in target_weights.items() if abs(float(w)) > 1e-9}

        with self._file_lock():
            st = self._load_state_unlocked()
            active: dict[str, dict[str, Any]] = st["active_slots"]
            gross_before = math.fsum(float(s.get("notional_usd") or 0.0) for s in active.values())

            if slot_id in active:
                return AllocationDecision(
                    approved=True,
                    reason="idempotent_already_registered",
                    approved_notional_usd=float(active[slot_id]["notional_usd"]),
                    combined_gross_before_usd=round(gross_before, 4),
                    combined_gross_after_usd=round(gross_before, 4),
                    combined_leverage_after=round(gross_before / max(1e-9, equity_usd), 4),
                    active_slots_count=len(active),
                )

            if len(active) >= int(self.cfg.max_total_slots):
                st["allocations_rejected"] = int(st["allocations_rejected"]) + 1
                self._save_state_unlocked(st)
                return AllocationDecision(
                    False, f"max_total_slots_reached:{len(active)}/{self.cfg.max_total_slots}",
                    0.0, round(gross_before, 4), round(gross_before, 4),
                    round(gross_before / max(1e-9, equity_usd), 4), len(active),
                )

            # Coin conflict check across ALL active slots (Engine 1 + Engine 2)
            for existing_id, ex in active.items():
                ex_w = ex.get("target_weights") or {}
                for coin, w_new in norm_w.items():
                    if coin in ex_w:
                        w_old = float(ex_w[coin])
                        same_dir = (w_new > 0.0 and w_old > 0.0) or (w_new < 0.0 and w_old < 0.0)
                        if same_dir or not self.cfg.allow_opposite_netting:
                            st["allocations_rejected"] = int(st["allocations_rejected"]) + 1
                            self._save_state_unlocked(st)
                            conflict_kind = "same_dir_duplicate" if same_dir else "disjoint_coin_conflict"
                            return AllocationDecision(
                                False, f"{conflict_kind}:{coin}:held_by:{existing_id}",
                                0.0, round(gross_before, 4), round(gross_before, 4),
                                round(gross_before / max(1e-9, equity_usd), 4), len(active),
                            )

            # Shared gross leverage budget (respecting reserve_cash_frac!)
            max_deployable_gross = float(equity_usd) * (1.0 - float(self.cfg.reserve_cash_frac)) * float(self.cfg.max_combined_gross_leverage)
            gross_after = gross_before + req_ntl
            if gross_after > max_deployable_gross + 1e-6:
                st["allocations_rejected"] = int(st["allocations_rejected"]) + 1
                self._save_state_unlocked(st)
                return AllocationDecision(
                    False,
                    f"gross_leverage_budget_exceeded:{gross_after:.2f}>{max_deployable_gross:.2f}",
                    0.0, round(gross_before, 4), round(gross_before, 4),
                    round(gross_before / max(1e-9, equity_usd), 4), len(active),
                )

            active[slot_id] = {
                "slot_id": slot_id,
                "engine_id": str(engine_id),
                "slot_type": str(slot_type),
                "target_weights": norm_w,
                "notional_usd": round(req_ntl, 4),
                "opened_ts_ms": ts,
            }
            st["allocations_approved"] = int(st["allocations_approved"]) + 1
            self._save_state_unlocked(st)
            self.journal.append({
                "type": "COORDINATOR_SLOT_ALLOCATED",
                "ts_ms": ts,
                "engine_id": str(engine_id),
                "slot_id": slot_id,
                "slot_type": str(slot_type),
                "notional_usd": round(req_ntl, 4),
                "combined_gross_usd": round(gross_after, 4),
                "equity_usd": round(equity_usd, 4),
            })
            return AllocationDecision(
                approved=True,
                reason="approved",
                approved_notional_usd=round(req_ntl, 4),
                combined_gross_before_usd=round(gross_before, 4),
                combined_gross_after_usd=round(gross_after, 4),
                combined_leverage_after=round(gross_after / max(1e-9, equity_usd), 4),
                active_slots_count=len(active),
            )

    def release_slot(self, slot_id: str, *, realized_pnl_usd: float = 0.0, now_ms: Optional[int] = None) -> bool:
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        with self._file_lock():
            st = self._load_state_unlocked()
            removed = st["active_slots"].pop(slot_id, None)
            self._save_state_unlocked(st)
            if removed is not None:
                self.journal.append({
                    "type": "COORDINATOR_SLOT_RELEASED",
                    "ts_ms": ts,
                    "slot_id": slot_id,
                    "engine_id": removed.get("engine_id"),
                    "realized_pnl_usd": round(float(realized_pnl_usd), 6),
                })
                return True
            return False

    def reconcile_against_exchange(
        self,
        exchange_signed_notionals_usd: Mapping[str, float],
        *,
        auto_halt_on_drift: bool = True,
        now_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        """Compare coordinator expected net coin exposures vs live exchange clearinghouseState."""
        ts = int(now_ms if now_ms is not None else time.time() * 1000)
        drifts: dict[str, dict[str, float]] = {}
        with self._file_lock():
            st = self._load_state_unlocked()
            expected: dict[str, float] = {}
            for sl in st["active_slots"].values():
                ntl = float(sl.get("notional_usd") or 0.0)
                for coin, w in (sl.get("target_weights") or {}).items():
                    expected[coin] = expected.get(coin, 0.0) + float(w) * ntl

            all_coins = sorted(set(expected.keys()) | set(exchange_signed_notionals_usd.keys()))
            for coin in all_coins:
                exp_v = float(expected.get(coin, 0.0))
                act_v = float(exchange_signed_notionals_usd.get(coin, 0.0))
                diff = act_v - exp_v
                if abs(diff) > float(self.cfg.max_reconcile_drift_usd):
                    drifts[coin] = {
                        "expected_usd": round(exp_v, 4),
                        "actual_usd": round(act_v, 4),
                        "drift_usd": round(diff, 4),
                    }
            st["reconcile_checks"] = int(st["reconcile_checks"]) + 1
            if drifts:
                st["reconcile_drifts_detected"] = int(st["reconcile_drifts_detected"]) + 1
            self._save_state_unlocked(st)

        ok = len(drifts) == 0
        if not ok and auto_halt_on_drift:
            coins_str = ",".join(sorted(drifts.keys()))
            self.trigger_kill_switch(
                f"exchange_reconcile_drift:{coins_str}", actor="reconciler", now_ms=ts
            )
        return {"ok": ok, "drifts": drifts, "checked_at_ts_ms": ts}

    def snapshot(self) -> dict[str, Any]:
        halted, halt_reason = self.is_halted()
        with self._file_lock():
            st = self._load_state_unlocked()
        return {
            "halted": halted,
            "halt_reason": halt_reason,
            "journal_verified": self.journal.verify_chain(),
            "journal_head_hash": self.journal.head_hash(),
            "state": st,
        }
