#!/usr/bin/env python3
"""
PCL-170 Regression Suite:
  1. `classify_harvester_halt_state` distinguishes an active `SCHEDULED_EXCHANGE_MAINTENANCE:<label>`
     pause from unexpected global halts, stale post-window halts, mixed halt reasons, and
     `risk_state.halted=True` circuit breakers (fail-closed in all non-exact cases).
  2. `audit_losing_trades.inspect_live_riskless_invariants` and `scan_trades` suppress false
     `RISK_HALT_ACTIVE` / `ACTION_REQUIRED` during verified active maintenance while surfacing
     exact `halt_reason` / `global_halt_reasons` and failing closed post-window or on real halts.
  3. `PAAMonitor.run_monitor_cycle` stays `OK` with zero `RISK_BREACH_HALT` false positives during
     verified maintenance (recording `scheduled_maintenance_active`), while alerting exact
     `RISK_BREACH_HALT:<reason>` on real, mixed, or expired-window halts.
  4. `DominusProfitOrchestrator._compute_trading_readiness` keeps fail-closed `NO-GO` whenever
     `risk_halt=True` while reporting the exact maintenance or global halt reason.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import audit_losing_trades as alt
import scripts.paa_autonomous_controller as pac
import src.polymarket_research.market_math_and_ticks as mmt
from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.monitor import PAAMonitor
from src.paa_os.permissions import load_autonomy_config
from src.paa_os.profit_orchestrator import DominusOptimizationSupervisor, DominusProfitOrchestrator
from src.paa_os.task_db import PAATaskDB

_TS_IN_MAINT = datetime(2026, 12, 14, 7, 58, 0, tzinfo=timezone.utc).timestamp()
_TS_POST_MAINT = datetime(2026, 12, 14, 8, 16, 0, tzinfo=timezone.utc).timestamp()
_MAINT_LABEL = "NEX_ENGINE_CUTOVER_2026_12_14"
_MAINT_TAG = f"SCHEDULED_EXCHANGE_MAINTENANCE:{_MAINT_LABEL}"


class TestPcl170MaintenanceHaltMonitorAndAuditParity(unittest.TestCase):
    def test_classify_harvester_halt_state_fail_closed_matrix(self) -> None:
        clean = mmt.classify_harvester_halt_state(
            {"risk_halt": False, "risk_state": {"halted": False, "halt_reason": ""}, "global_halt_reasons": []},
            now_ts=_TS_IN_MAINT,
        )
        self.assertFalse(clean["is_halted"])
        self.assertFalse(clean["maintenance_only"])
        self.assertEqual(clean["halt_reason"], "")

        active_maint = mmt.classify_harvester_halt_state(
            {
                "risk_halt": True,
                "risk_state": {"halted": False, "halt_reason": ""},
                "global_halt_reasons": [_MAINT_TAG],
            },
            now_ts=_TS_IN_MAINT,
        )
        self.assertTrue(active_maint["is_halted"])
        self.assertTrue(active_maint["maintenance_only"])
        self.assertEqual(active_maint["maintenance_label"], _MAINT_LABEL)
        self.assertEqual(active_maint["halt_reason"], _MAINT_TAG)

        post_window_stuck = mmt.classify_harvester_halt_state(
            {
                "risk_halt": True,
                "risk_state": {"halted": False, "halt_reason": ""},
                "global_halt_reasons": [_MAINT_TAG],
            },
            now_ts=_TS_POST_MAINT,
        )
        self.assertTrue(post_window_stuck["is_halted"])
        self.assertFalse(post_window_stuck["maintenance_only"])
        self.assertEqual(post_window_stuck["maintenance_label"], "")
        self.assertEqual(post_window_stuck["halt_reason"], _MAINT_TAG)

        risk_state_breaker = mmt.classify_harvester_halt_state(
            {
                "risk_halt": True,
                "risk_state": {"halted": True, "halt_reason": "DAILY_LOSS"},
                "global_halt_reasons": [_MAINT_TAG],
            },
            now_ts=_TS_IN_MAINT,
        )
        self.assertTrue(risk_state_breaker["is_halted"])
        self.assertFalse(risk_state_breaker["maintenance_only"])
        self.assertIn("DAILY_LOSS", risk_state_breaker["halt_reason"])

        mixed_global = mmt.classify_harvester_halt_state(
            {
                "risk_halt": True,
                "risk_state": {"halted": False, "halt_reason": ""},
                "global_halt_reasons": [_MAINT_TAG, "PENDING_ENTRY_INTENTS"],
            },
            now_ts=_TS_IN_MAINT,
        )
        self.assertTrue(mixed_global["is_halted"])
        self.assertFalse(mixed_global["maintenance_only"])
        self.assertEqual(mixed_global["halt_reason"], f"{_MAINT_TAG}; PENDING_ENTRY_INTENTS")

        wrong_label = mmt.classify_harvester_halt_state(
            {
                "risk_halt": True,
                "risk_state": {"halted": False, "halt_reason": ""},
                "global_halt_reasons": ["SCHEDULED_EXCHANGE_MAINTENANCE:OTHER_WINDOW"],
            },
            now_ts=_TS_IN_MAINT,
        )
        self.assertFalse(wrong_label["maintenance_only"])

        unspecified = mmt.classify_harvester_halt_state({"risk_halt": True, "risk_state": {}}, now_ts=_TS_POST_MAINT)
        self.assertTrue(unspecified["is_halted"])
        self.assertFalse(unspecified["maintenance_only"])
        self.assertEqual(unspecified["halt_reason"], "RISK_HALT_ACTIVE")

    def test_audit_losing_trades_maintenance_vs_real_and_expired_halts(self) -> None:
        base_remote = {
            "service_status": "active",
            "state": {
                "status": "RUNNING",
                "risk_halt": True,
                "risk_state": {"halted": False, "halt_reason": ""},
                "global_halt_reasons": [_MAINT_TAG],
                "live_bankroll": 101.50,
                "total_account_equity": 127.12,
                "reconciled_nav_usd": 124.43,
                "active_positions_count": 0,
                "active_position_ids": [],
                "closed_positions_count": 0,
                "active_positions": {},
                "closed_positions": [],
                "trades_this_hour": 0,
            },
            "ledger": None,
            "safeguard_active": False,
            "safeguard": None,
            "strategy_cfg": {},
            "remote_audit_state": {"audited_trades": {}},
            "bus_and_daemons": {"core_units": {}, "shm_bus_ages_sec": {}, "runtime_bug_alerts": []},
        }

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "polymarket"
            data_dir.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.object(alt, "DATA_DIR", data_dir),
                mock.patch.object(alt, "AUDIT_STATE_FILE", data_dir / "forensic_audit_state.json"),
                mock.patch.object(alt, "AUDIT_LOCK_FILE", data_dir / "forensic_audit_state.lock"),
                mock.patch.object(alt, "AUDIT_LEDGER_FILE", data_dir / "forensic_audit_ledger.jsonl"),
                mock.patch.object(alt, "WFO_HYPOTHESIS_QUEUE_FILE", data_dir / "wfo_hypothesis_queue.jsonl"),
            ):
                res_maint = alt.scan_trades(remote_override=base_remote, now_ts=_TS_IN_MAINT)
                self.assertEqual(res_maint["status"], "ALL_GOOD")
                self.assertTrue(res_maint["daemon_health"]["healthy"])
                self.assertTrue(res_maint["daemon_health"]["risk_halt"])
                self.assertTrue(res_maint["daemon_health"]["scheduled_maintenance_active"])
                self.assertEqual(res_maint["daemon_health"]["scheduled_maintenance_label"], _MAINT_LABEL)
                self.assertEqual(res_maint["daemon_health"]["halt_reason"], _MAINT_TAG)
                self.assertEqual(res_maint["live_riskless_anomalies"], [])

                res_expired = alt.scan_trades(remote_override=base_remote, now_ts=_TS_POST_MAINT)
                self.assertEqual(res_expired["status"], "ACTION_REQUIRED")
                self.assertFalse(res_expired["daemon_health"]["healthy"])
                self.assertFalse(res_expired["daemon_health"]["scheduled_maintenance_active"])
                self.assertEqual(len(res_expired["live_riskless_anomalies"]), 1)
                self.assertEqual(res_expired["live_riskless_anomalies"][0]["code"], "RISK_HALT_ACTIVE")
                self.assertIn(_MAINT_TAG, res_expired["live_riskless_anomalies"][0]["detail"])

                real_remote = json.loads(json.dumps(base_remote))
                real_remote["state"]["global_halt_reasons"] = ["PAA_ACCOUNTING_SAFEGUARD_HALT"]
                res_real = alt.scan_trades(remote_override=real_remote, now_ts=_TS_IN_MAINT)
                self.assertEqual(res_real["status"], "ACTION_REQUIRED")
                self.assertFalse(res_real["daemon_health"]["healthy"])
                self.assertIn("PAA_ACCOUNTING_SAFEGUARD_HALT", res_real["live_riskless_anomalies"][0]["detail"])

                breaker_remote = json.loads(json.dumps(base_remote))
                breaker_remote["state"]["risk_state"] = {"halted": True, "halt_reason": "CONSECUTIVE_LOSSES"}
                res_breaker = alt.scan_trades(remote_override=breaker_remote, now_ts=_TS_IN_MAINT)
                self.assertEqual(res_breaker["status"], "ACTION_REQUIRED")
                self.assertFalse(res_breaker["daemon_health"]["healthy"])
                self.assertIn("CONSECUTIVE_LOSSES", res_breaker["live_riskless_anomalies"][0]["detail"])

    def _run_monitor_fixture(
        self,
        *,
        state_payload: dict,
        maint_window_return: tuple[bool, str],
        cp_status_payload: dict | None = None,
    ) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data" / "polymarket"
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "live_harvester_state.json").write_text(json.dumps(state_payload), encoding="utf-8")
            if cp_status_payload is not None:
                (data_dir / "execution_control_plane_status.json").write_text(
                    json.dumps(cp_status_payload),
                    encoding="utf-8",
                )

            cfg = load_autonomy_config()
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            db.record_heartbeat("paa_director", status="OK", details={})
            budget = BudgetManager(db, autonomy_cfg=cfg)
            acct = PAAAccountant(db, budget, data_dir=data_dir, autonomy_cfg=cfg)
            acct._reconcile_fn = lambda live_rpc_check=False: {
                "free_wallet_cash_pusd": 101.50,
                "authoritative_portfolio_nav_mark_to_bid_usd": 124.43,
                "authoritative_portfolio_nav_resting_maker_usd": 124.43,
                "verified_onchain_realized_net_pnl_usd": 0.0,
                "raw_state_ledger_pnl_usd": 0.0,
                "phantom_unfilled_ledger_adjustment_usd": 0.0,
                "realized_fees_usd": 0.0,
                "state_vs_onchain_cash_diff_usd": 0.0,
                "simulated_non_cash_benchmarks": {},
            }
            mon = PAAMonitor(db, acct, budget, data_dir=data_dir, autonomy_cfg=cfg)
            mon._check_connectivity = lambda: (True, 10.0, "OK")
            mon._check_vm_resources = lambda: []
            mon._check_failed_systemd_jobs = lambda: []

            with (
                mock.patch.object(pac, "_http_get_json", return_value=[]),
                mock.patch.object(mmt, "is_scheduled_polymarket_maintenance_window", return_value=maint_window_return),
            ):
                return mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

    def test_paa_monitor_suppresses_maintenance_only_halt_and_alerts_real_halts(self) -> None:
        base_state = {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": "RUNNING",
            "risk_halt": True,
            "risk_state": {"halted": False, "halt_reason": ""},
            "global_halt_reasons": [_MAINT_TAG],
            "active_positions": {},
            "closed_positions": [],
        }

        res_ok = self._run_monitor_fixture(state_payload=base_state, maint_window_return=(True, _MAINT_LABEL))
        self.assertEqual(res_ok["status"], "OK")
        self.assertEqual(res_ok["anomalies"], [])
        self.assertTrue(res_ok["scheduled_maintenance_active"])
        self.assertEqual(res_ok["scheduled_maintenance_label"], _MAINT_LABEL)

        res_expired = self._run_monitor_fixture(state_payload=base_state, maint_window_return=(False, ""))
        self.assertEqual(res_expired["status"], "ANOMALIES_DETECTED")
        self.assertFalse(res_expired["scheduled_maintenance_active"])
        self.assertIn(f"RISK_BREACH_HALT:{_MAINT_TAG}", res_expired["anomalies"])

        real_state = json.loads(json.dumps(base_state))
        real_state["global_halt_reasons"] = ["PENDING_ENTRY_INTENTS"]
        res_real = self._run_monitor_fixture(state_payload=real_state, maint_window_return=(True, _MAINT_LABEL))
        self.assertEqual(res_real["status"], "ANOMALIES_DETECTED")
        self.assertIn("RISK_BREACH_HALT:PENDING_ENTRY_INTENTS", res_real["anomalies"])

        breaker_state = json.loads(json.dumps(base_state))
        breaker_state["risk_state"] = {"halted": True, "halt_reason": "MAX_DRAWDOWN"}
        res_breaker = self._run_monitor_fixture(state_payload=breaker_state, maint_window_return=(True, _MAINT_LABEL))
        self.assertEqual(res_breaker["status"], "ANOMALIES_DETECTED")
        self.assertTrue(any(a.startswith("RISK_BREACH_HALT:") and "MAX_DRAWDOWN" in a for a in res_breaker["anomalies"]))

        cp_spike = {"rolling_health": {"http_500_10m": 12}}
        res_cp_ok = self._run_monitor_fixture(
            state_payload=base_state,
            maint_window_return=(True, _MAINT_LABEL),
            cp_status_payload=cp_spike,
        )
        self.assertEqual(res_cp_ok["status"], "OK")
        self.assertEqual(res_cp_ok["anomalies"], [])

        res_cp_exp = self._run_monitor_fixture(
            state_payload=base_state,
            maint_window_return=(False, ""),
            cp_status_payload=cp_spike,
        )
        self.assertEqual(res_cp_exp["status"], "ANOMALIES_DETECTED")
        self.assertIn("CLOB_HTTP_500_SPIKE:12/10m", res_cp_exp["anomalies"])
        self.assertIn(f"RISK_BREACH_HALT:{_MAINT_TAG}", res_cp_exp["anomalies"])

    def test_profit_orchestrator_readiness_preserves_nogo_with_exact_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            data_dir = tmp_root / "data" / "polymarket"
            aut_dir = tmp_root / "ops" / "autonomy"
            data_dir.mkdir(parents=True, exist_ok=True)
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            orch = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)

            with mock.patch.object(mmt, "is_scheduled_polymarket_maintenance_window", return_value=(True, _MAINT_LABEL)):
                verdict_m, reasons_m = orch._compute_trading_readiness(
                    fin_metrics={
                        "risk_halt": True,
                        "global_halt_reasons": [_MAINT_TAG],
                        "nav_mark_to_bid_usd": 124.43,
                    },
                    user_units={"polymarket-live-harvester.service": "active"},
                    strat_cfg={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"riskless_hard_ruin_floor_usd": 30.0}},
                    monitor_hb={},
                )
                self.assertEqual(verdict_m, "NO-GO")
                self.assertEqual(reasons_m, [f"Live harvester risk_halt=True (SCHEDULED_MAINTENANCE:{_MAINT_LABEL})"])

            verdict_g, reasons_g = orch._compute_trading_readiness(
                fin_metrics={
                    "risk_halt": True,
                    "global_halt_reasons": ["PAA_ACCOUNTING_SAFEGUARD_HALT"],
                    "nav_mark_to_bid_usd": 124.43,
                },
                user_units={"polymarket-live-harvester.service": "active"},
                strat_cfg={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"riskless_hard_ruin_floor_usd": 30.0}},
                monitor_hb={},
            )
            self.assertEqual(verdict_g, "NO-GO")
            self.assertEqual(reasons_g, ["Live harvester risk_halt=True (PAA_ACCOUNTING_SAFEGUARD_HALT)"])

            verdict_u, reasons_u = orch._compute_trading_readiness(
                fin_metrics={"risk_halt": True, "nav_mark_to_bid_usd": 124.43},
                user_units={"polymarket-live-harvester.service": "active"},
                strat_cfg={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"riskless_hard_ruin_floor_usd": 30.0}},
                monitor_hb={},
            )
            self.assertEqual(verdict_u, "NO-GO")
            self.assertEqual(reasons_u, ["Live harvester risk_halt=True"])

            # Reviewer Defect 1 parity regression: simultaneous risk_state.halted=True + maintenance tag
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                        "status": "RUNNING",
                        "risk_halt": True,
                        "risk_state": {"halted": True, "halt_reason": "DAILY_LOSS"},
                        "global_halt_reasons": [_MAINT_TAG],
                        "live_bankroll": 101.50,
                        "total_account_equity": 124.43,
                        "reconciled_nav_usd": 124.43,
                        "active_positions": {},
                        "closed_positions": [],
                    }
                ),
                encoding="utf-8",
            )
            sup = DominusOptimizationSupervisor(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)
            with mock.patch.object(mmt, "is_scheduled_polymarket_maintenance_window", return_value=(True, _MAINT_LABEL)):
                sup_rep = sup.run_supervision_pass(sync_remote=False)
                fin_sup = sup_rep["financial_metrics_live_only"]
                self.assertFalse(fin_sup["scheduled_maintenance_active"])
                self.assertEqual(fin_sup["risk_state"], {"halted": True, "halt_reason": "DAILY_LOSS"})
                self.assertEqual(fin_sup["halt_reason"], f"DAILY_LOSS; {_MAINT_TAG}")
                verdict_mix, reasons_mix = orch._compute_trading_readiness(
                    fin_metrics={**fin_sup, "nav_mark_to_bid_usd": 124.43},
                    user_units={"polymarket-live-harvester.service": "active"},
                    strat_cfg={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"riskless_hard_ruin_floor_usd": 30.0}},
                    monitor_hb={},
                )
                self.assertEqual(verdict_mix, "NO-GO")
                self.assertEqual(reasons_mix, [f"Live harvester risk_halt=True (DAILY_LOSS; {_MAINT_TAG})"])
                # Even if a synthetic caller strips risk_state, explicit scheduled_maintenance_active=False + halt_reason prevent masking!
                stripped = {k: v for k, v in fin_sup.items() if k != "risk_state"}
                verdict_stripped, reasons_stripped = orch._compute_trading_readiness(
                    fin_metrics={**stripped, "nav_mark_to_bid_usd": 124.43},
                    user_units={"polymarket-live-harvester.service": "active"},
                    strat_cfg={"directional": {"riskless_only_mode": True}, "riskless_boxes": {"riskless_hard_ruin_floor_usd": 30.0}},
                    monitor_hb={},
                )
                self.assertEqual(verdict_stripped, "NO-GO")
                self.assertEqual(reasons_stripped, [f"Live harvester risk_halt=True (DAILY_LOSS; {_MAINT_TAG})"])


if __name__ == "__main__":
    unittest.main()
