"""
Milestone 1 Regression Suite: PAA Monitoring, Lifecycle & Bounded DB
(`tests/test_m1_monitor_lifecycle_and_db_retention.py`).

Covers:
  - BUG-1: Retired `polymarket-shadow-rewards-arena.service` replaced with `polymarket-barbell-shadow-arena.service`,
           `local-live-state-direct` `user_units` + `root_system_supervisor_timer` probing, and non-vacuous
           `live_24x7_services_verified` check in `DominusOptimizationSupervisor`.
  - BUG-4: `PAAMonitor` classifies Gamma `closed=False` & `uma_resolution_status != "resolved"` (including
           `accepting_orders=True` placeholder `endDate` weather/daily markets) into `pending_uma_settlement`
           instead of raising false P1 `UNREDEEMED_POST_EXPIRY_POSITIONS` / `REDEMPTION_RECYCLE`.
  - BUG-5: `BarbellShadowArena.run_live_cycle()` cooperative `stop_requested` drain, bounded HTTP timeouts,
           and `systemd/polymarket-barbell-shadow-arena.service` `TimeoutStopSec=45` + `MemorySwapMax=0`.
  - BUG-6: `PAATaskDB.check_quick_integrity()` (`PRAGMA quick_check` + fallback), idempotent batched
           `PAATaskDB.prune_and_compact()` + `PRAGMA wal_checkpoint(TRUNCATE)` (no periodic `VACUUM`),
           and throttled wiring in `PAAMonitor` and `DominusProfitOrchestrator`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import signal
import sqlite3
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import scripts.barbell_shadow_arena as bsa
import scripts.paa_autonomous_controller as pac
from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.monitor import PAAMonitor
from src.paa_os.permissions import PermissionGate, load_autonomy_config
from src.paa_os.profit_orchestrator import (
    PROBED_USER_SYSTEMD_UNITS,
    DominusOptimizationSupervisor,
    DominusProfitOrchestrator,
)
from src.paa_os.task_db import PAATaskDB

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestM1MonitorLifecycleAndDbRetention(unittest.TestCase):
    def test_bug1_barbell_unit_probe_local_direct_and_non_vacuous_services_verified(self) -> None:
        self.assertIn("polymarket-barbell-shadow-arena.service", PROBED_USER_SYSTEMD_UNITS)
        self.assertNotIn("polymarket-shadow-rewards-arena.service", PROBED_USER_SYSTEMD_UNITS)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            aut_dir = tmp_root / "ops" / "autonomy"
            data_dir = tmp_root / "data" / "polymarket"
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                        "live_bankroll": 118.89,
                        "total_account_equity": 193.40,
                        "reconciled_nav_usd": 174.62,
                        "active_positions": {},
                        "closed_positions": [],
                    }
                ),
                encoding="utf-8",
            )
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            sup = DominusOptimizationSupervisor(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)

            # 1. On Linux with active systemd units, local-live-state-direct populates user_units & root timer
            def _fake_subproc_active(cmd, **kwargs):
                return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")

            with mock.patch("src.paa_os.profit_orchestrator.sys.platform", "linux"), \
                 mock.patch("src.paa_os.profit_orchestrator.subprocess.run", side_effect=_fake_subproc_active):
                res_ok = sup.run_supervision_pass(sync_remote=True)

            self.assertEqual(res_ok["telemetry_source"], "remote_kraken_finland")
            self.assertTrue(res_ok["live_24x7_services_verified"])
            self.assertEqual(set(res_ok["user_units"].keys()), set(PROBED_USER_SYSTEMD_UNITS))
            self.assertEqual(res_ok["root_system_supervisor_timer"], "active")
            self.assertEqual(res_ok["new_events_emitted_count"], 0)

            # 2. On Windows / unavailable systemctl, user_units is empty -> NEVER vacuously True!
            with mock.patch("src.paa_os.profit_orchestrator.sys.platform", "win32"):
                res_empty = sup.run_supervision_pass(sync_remote=True)

            self.assertEqual(res_empty["user_units"], {})
            self.assertFalse(res_empty["live_24x7_services_verified"])

            # 3. Inactive unit emits CRITICAL event and sets live_24x7_services_verified=False
            def _fake_subproc_one_down(cmd, **kwargs):
                if "polymarket-barbell-shadow-arena.service" in cmd:
                    return subprocess.CompletedProcess(cmd, 3, stdout="inactive\n", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")

            with mock.patch("src.paa_os.profit_orchestrator.sys.platform", "linux"), \
                 mock.patch("src.paa_os.profit_orchestrator.subprocess.run", side_effect=_fake_subproc_one_down):
                res_down = sup.run_supervision_pass(sync_remote=True)

            self.assertFalse(res_down["live_24x7_services_verified"])
            self.assertEqual(res_down["user_units"]["polymarket-barbell-shadow-arena.service"], "inactive")
            self.assertGreaterEqual(res_down["new_events_emitted_count"], 1)

            # 4. SSH fallback remote_py string probes barbell unit, NOT retired rewards arena unit
            (data_dir / "live_harvester_state.json").unlink()
            seen_ssh_scripts = []

            def _fake_ssh(cmd, **kwargs):
                seen_ssh_scripts.append(kwargs.get("input") or "")
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ssh disabled in test")

            with mock.patch("src.paa_os.profit_orchestrator.subprocess.run", side_effect=_fake_ssh):
                sup.probe_remote_kraken_snapshot()

            self.assertEqual(len(seen_ssh_scripts), 1)
            self.assertIn("polymarket-barbell-shadow-arena.service", seen_ssh_scripts[0])
            self.assertNotIn("polymarket-shadow-rewards-arena.service", seen_ssh_scripts[0])

    def test_bug4_monitor_open_gamma_market_not_flagged_unredeemed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data" / "polymarket"
            data_dir.mkdir(parents=True)
            now_u = time.time()
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "live_bankroll": 118.89,
                        "active_positions": {
                            "BARBELL_T5B_OPEN_7572143": {
                                "sleeve": "BARBELL_T5B_KALSHI_MACRO",
                                "market_id": "7572143",
                                "token_id": "tok_7572143",
                                "remaining_shares": 10.0,
                                "remaining_cost_basis": 5.0,
                                "candle_expiry_ts": now_u - 5400.0,  # placeholder 12:00Z endDate passed 90m ago
                                "status": "POSITION_CONFIRMED",
                            },
                            "BARBELL_T5B_AWAIT_7572186": {
                                "sleeve": "BARBELL_T5B_KALSHI_MACRO",
                                "market_id": "7572186",
                                "token_id": "tok_7572186",
                                "remaining_shares": 10.0,
                                "remaining_cost_basis": 5.0,
                                "candle_expiry_ts": now_u - 5400.0,
                                "status": "POSITION_CONFIRMED",
                            },
                        },
                        "closed_positions": [],
                    }
                ),
                encoding="utf-8",
            )

            cfg = load_autonomy_config()
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            db.record_heartbeat("paa_director", status="OK", details={})
            budget = BudgetManager(db, autonomy_cfg=cfg)
            acct = PAAAccountant(db, budget, data_dir=data_dir, autonomy_cfg=cfg)
            acct._reconcile_fn = lambda live_rpc_check=False: {
                "free_wallet_cash_pusd": 118.89,
                "authoritative_portfolio_nav_mark_to_bid_usd": 128.89,
                "authoritative_portfolio_nav_resting_maker_usd": 128.89,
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

            def _gamma_probe(mid: str, ttl_sec: float = 300.0):
                if str(mid) == "7572143":
                    return {"market_id": "7572143", "closed": False, "uma_resolution_status": "", "accepting_orders": True}
                if str(mid) == "7572186":
                    return {"market_id": "7572186", "closed": False, "uma_resolution_status": "", "accepting_orders": False}
                return {"market_id": str(mid), "closed": True, "uma_resolution_status": "resolved", "accepting_orders": False}

            mon._probe_gamma_market_settlement = _gamma_probe

            with mock.patch.object(pac, "_http_get_json", return_value=[]):
                res = mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

            self.assertEqual(res["status"], "OK")
            self.assertEqual(res["anomalies"], [])
            by_tid = {x["trade_id"]: x for x in res["pending_uma_settlement_positions"]}
            self.assertEqual(by_tid["BARBELL_T5B_OPEN_7572143"]["uma_resolution_status"], "market_still_open")
            self.assertEqual(by_tid["BARBELL_T5B_AWAIT_7572186"]["uma_resolution_status"], "awaiting_settlement")
            self.assertFalse(any(str(t["dedupe_key"]).startswith("REDEMPTION_RECYCLE:") for t in db.list_tasks(limit=20)))

            fact = db.get_verified_fact("live.pending_uma_settlement_positions")
            self.assertIsNotNone(fact)
            self.assertEqual(len(fact["value"]), 2)

            # Now add a genuinely closed+resolved position -> that one MUST still trigger UNREDEEMED_POST_EXPIRY_POSITIONS
            st_doc = json.loads((data_dir / "live_harvester_state.json").read_text(encoding="utf-8"))
            st_doc["active_positions"]["GENUINELY_RESOLVED_999"] = {
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "9990001",
                "token_id": "tok_9990001",
                "remaining_shares": 10.0,
                "remaining_cost_basis": 9.90,
                "candle_expiry_ts": now_u - 5400.0,
                "status": "POSITION_CONFIRMED",
            }
            (data_dir / "live_harvester_state.json").write_text(json.dumps(st_doc), encoding="utf-8")

            with mock.patch.object(pac, "_http_get_json", return_value=[]):
                res2 = mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

            self.assertTrue(any("GENUINELY_RESOLVED_999" in a for a in res2["anomalies"]))
            self.assertFalse(any("BARBELL_T5B_OPEN_7572143" in a for a in res2["anomalies"]))
            redeem_tasks = [t for t in db.list_tasks(limit=20) if str(t["dedupe_key"]).startswith("REDEMPTION_RECYCLE:")]
            self.assertEqual(len(redeem_tasks), 1)
            self.assertIn("GENUINELY_RESOLVED_999", redeem_tasks[0]["dedupe_key"])

    def test_bug5_barbell_cooperative_stop_http_timeout_cap_and_systemd_unit(self) -> None:
        # 1. Verify systemd unit file configuration and LF line endings
        unit_p = REPO_ROOT / "systemd" / "polymarket-barbell-shadow-arena.service"
        unit_bytes = unit_p.read_bytes()
        self.assertNotIn(b"\r\n", unit_bytes)
        unit_txt = unit_bytes.decode("utf-8")
        self.assertIn("TimeoutStopSec=45", unit_txt)
        self.assertIn("MemoryMax=450M", unit_txt)
        self.assertIn("MemorySwapMax=0", unit_txt)

        # 2. Cooperative shutdown during run_live_cycle aborts mid-feed in <0.5s without mutating cycle_count
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            seen_timeouts = []
            calls = {"n": 0}

            class _FakeResp:
                headers = {}

                def read(self):
                    return b"[]"

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            def _fake_urlopen(req, timeout=8.0):
                seen_timeouts.append(timeout)
                calls["n"] += 1
                if calls["n"] >= 2:
                    arena.request_stop()
                return _FakeResp()

            t0 = time.monotonic()
            with mock.patch.object(bsa.urllib.request, "urlopen", side_effect=_fake_urlopen):
                res = arena.run_live_cycle(http_timeout_cap_sec=5.0)
            elapsed = time.monotonic() - t0

            self.assertTrue(res.get("stopped"))
            self.assertEqual(arena.state["cycle_count"], 0)
            self.assertLess(elapsed, 2.0)
            self.assertTrue(seen_timeouts)
            self.assertTrue(all(t <= 5.0 for t in seen_timeouts), f"Uncapped timeouts: {seen_timeouts}")

        # 3. Also verify should_stop callback works even when _http_json itself is mocked
        with tempfile.TemporaryDirectory() as td2:
            arena2 = bsa.BarbellShadowArena(out_dir=Path(td2), nav_usd=1000.0)
            stop_flag = {"stop": False}

            def _fake_http_json_flip(*args, **kwargs):
                stop_flag["stop"] = True
                return []

            with mock.patch.object(bsa, "_http_json", side_effect=_fake_http_json_flip):
                res2 = arena2.run_live_cycle(should_stop=lambda: stop_flag["stop"])
            self.assertTrue(res2.get("stopped"))
            self.assertEqual(arena2.state["cycle_count"], 0)

        # 4. Verify main() installs SIGTERM handler and exits cleanly without waiting interval_sec
        with tempfile.TemporaryDirectory() as td3:
            captured_handlers = {}

            def _fake_signal(sig, handler):
                captured_handlers[sig] = handler
                return None

            def _fake_run_live_cycle(self, **kwargs):
                # Trigger SIGTERM handler mid-cycle
                captured_handlers[signal.SIGTERM](signal.SIGTERM, None)
                return {"cycle": 0, "settled": 0, "rss_mib": 10.0, "stopped": True}

            t_m0 = time.monotonic()
            with mock.patch.object(bsa.signal, "signal", side_effect=_fake_signal), \
                 mock.patch.object(bsa.BarbellShadowArena, "run_live_cycle", new=_fake_run_live_cycle):
                rc = bsa.main(["--out-dir", td3, "--interval-sec", "45"])
            self.assertEqual(rc, 0)
            self.assertLess(time.monotonic() - t_m0, 2.0)

    def test_bug6_task_db_quick_check_batched_prune_and_monitor_throttle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data" / "polymarket"
            paa_dir = data_dir / "paa"
            paa_dir.mkdir(parents=True)
            db = PAATaskDB(paa_dir / "paa_tasks.db")

            # Preserve existing check_integrity contract + verify check_quick_integrity
            ok_full, msg_full = db.check_integrity()
            ok_quick, msg_quick = db.check_quick_integrity()
            self.assertTrue(ok_full and msg_full == "ok")
            self.assertTrue(ok_quick and msg_quick == "ok")

            # Quick-check failure falls back to full check_integrity
            with mock.patch.object(db, "check_integrity", return_value=(False, "FULL_FALLBACK_CHECK")) as m_full:
                fake_conn = mock.MagicMock()
                fake_conn.execute.return_value.fetchone.return_value = ("corrupt_page_1",)
                with mock.patch("src.paa_os.task_db.sqlite3.connect", return_value=fake_conn):
                    ok_fb, msg_fb = db.check_quick_integrity()
                self.assertFalse(ok_fb)
                self.assertEqual(msg_fb, "FULL_FALLBACK_CHECK")
                m_full.assert_called_once()

            now = datetime.now(timezone.utc)
            old_10d = (now - timedelta(days=10)).isoformat()
            old_20d = (now - timedelta(days=20)).isoformat()
            old_45d = (now - timedelta(days=45)).isoformat()
            fresh_1d = (now - timedelta(days=1)).isoformat()

            # Insert 8 old snapshots (>7d) and 1 fresh snapshot
            for i in range(8):
                db.record_financial_snapshot({"recorded_at_utc": old_10d, "free_cash_pusd": 100.0 + i})
            db.record_financial_snapshot({"recorded_at_utc": fresh_1d, "free_cash_pusd": 200.0})

            # Insert 7 old events (>14d) and 2 fresh events
            with db._connect(immediate=True) as conn:
                for i in range(7):
                    conn.execute(
                        "INSERT INTO task_events(timestamp_utc, task_id, component, event_type, details_json) VALUES (?, NULL, 'test', 'OLD_EV', '{}')",
                        (old_20d,),
                    )
                for i in range(2):
                    conn.execute(
                        "INSERT INTO task_events(timestamp_utc, task_id, component, event_type, details_json) VALUES (?, NULL, 'test', 'NEW_EV', '{}')",
                        (fresh_1d,),
                    )

            # Tasks:
            # - 4 old COMPLETED tasks (>30d, prunable)
            # - 1 old COMPLETED task (>30d) referenced as dependency of an active task (MUST BE PRESERVED)
            # - 1 old CHECKPOINTED task (>30d, MUST BE PRESERVED)
            # - 1 old BLOCKED_AUTHORIZATION task (>30d, MUST BE PRESERVED)
            # - 1 fresh COMPLETED task (1d, MUST BE PRESERVED)
            with db._connect(immediate=True) as conn:
                for i in range(4):
                    tid = f"OLD_DONE_{i}"
                    conn.execute(
                        """
                        INSERT INTO paa_tasks(
                            task_id, dedupe_key, category, title, financial_impact_hypothesis,
                            execution_state, created_at_utc, updated_at_utc, completed_at_utc
                        ) VALUES (?, ?, 'TEST', 'Old done', 'test', 'COMPLETED', ?, ?, ?)
                        """,
                        (tid, tid, old_45d, old_45d, old_45d),
                    )
                    conn.execute(
                        """
                        INSERT INTO session_runs(
                            session_id, task_id, stage_role, model_name, status, created_at_utc
                        ) VALUES (?, ?, 'WORKER', 'test', 'COMPLETED', ?)
                        """,
                        (f"SES_{tid}", tid, old_45d),
                    )
                conn.execute(
                    """
                    INSERT INTO paa_tasks(
                        task_id, dedupe_key, category, title, financial_impact_hypothesis,
                        execution_state, created_at_utc, updated_at_utc, completed_at_utc
                    ) VALUES ('OLD_DEP_PARENT', 'OLD_DEP_PARENT', 'TEST', 'Dep parent', 'test', 'COMPLETED', ?, ?, ?)
                    """,
                    (old_45d, old_45d, old_45d),
                )
                conn.execute(
                    """
                    INSERT INTO paa_tasks(
                        task_id, dedupe_key, category, title, financial_impact_hypothesis,
                        execution_state, dependencies_json, created_at_utc, updated_at_utc
                    ) VALUES ('ACTIVE_CHILD', 'ACTIVE_CHILD', 'TEST', 'Active child', 'test', 'CHECKPOINTED', '["OLD_DEP_PARENT"]', ?, ?)
                    """,
                    (old_45d, old_45d),
                )
                conn.execute(
                    """
                    INSERT INTO paa_tasks(
                        task_id, dedupe_key, category, title, financial_impact_hypothesis,
                        execution_state, created_at_utc, updated_at_utc
                    ) VALUES ('OLD_AUTH_WAIT', 'OLD_AUTH_WAIT', 'TEST', 'Auth wait', 'test', 'BLOCKED_AUTHORIZATION', ?, ?)
                    """,
                    (old_45d, old_45d),
                )
                conn.execute(
                    """
                    INSERT INTO paa_tasks(
                        task_id, dedupe_key, category, title, financial_impact_hypothesis,
                        execution_state, created_at_utc, updated_at_utc, completed_at_utc
                    ) VALUES ('NEW_DONE', 'NEW_DONE', 'TEST', 'New done', 'test', 'COMPLETED', ?, ?, ?)
                    """,
                    (fresh_1d, fresh_1d, fresh_1d),
                )

            db.upsert_verified_fact(
                fact_key="preserve.fact",
                category="TEST",
                value={"ok": True},
                source_type="TEST",
                source_ref="test",
                verified_by="test",
                ttl_sec=300.0,
            )

            # Dry-run must report counts without deleting anything
            dry_res = db.prune_and_compact(batch_size=3, dry_run=True)
            self.assertTrue(dry_res["dry_run"])
            self.assertFalse(dry_res["vacuum_executed"])
            self.assertEqual(dry_res["would_delete"]["financial_snapshots"], 8)
            self.assertEqual(dry_res["would_delete"]["task_events"], 7)
            self.assertEqual(dry_res["would_delete"]["paa_tasks"], 4)
            self.assertEqual(dry_res["would_delete"]["session_runs"], 4)
            self.assertEqual(dry_res["total_deleted"], 0)

            # Live batched prune with small batch_size=3
            real_res = db.prune_and_compact(batch_size=3, dry_run=False)
            self.assertFalse(real_res["dry_run"])
            self.assertFalse(real_res["vacuum_executed"])
            self.assertIsNotNone(real_res["wal_checkpoint"])
            self.assertEqual(real_res["deleted"]["financial_snapshots"], 8)
            self.assertEqual(real_res["deleted"]["task_events"], 7)
            self.assertEqual(real_res["deleted"]["paa_tasks"], 4)
            self.assertEqual(real_res["deleted"]["session_runs"], 4)

            # Preserved invariants
            self.assertIsNotNone(db.get_verified_fact("preserve.fact"))
            self.assertIsNotNone(db.get_task("ACTIVE_CHILD"))
            self.assertIsNotNone(db.get_task("OLD_DEP_PARENT"))
            self.assertIsNotNone(db.get_task("OLD_AUTH_WAIT"))
            self.assertIsNotNone(db.get_task("NEW_DONE"))
            self.assertIsNone(db.get_task("OLD_DONE_0"))
            self.assertEqual(db.get_latest_financial_snapshot()["free_cash_pusd"], 200.0)

            # Idempotent second run deletes 0 rows
            idem_res = db.prune_and_compact(batch_size=3, dry_run=False)
            self.assertEqual(idem_res["total_deleted"], 0)

            # Verify PAAMonitor runs quick integrity + throttled DB retention
            cfg = load_autonomy_config()
            db.record_heartbeat("paa_director", status="OK", details={})
            budget = BudgetManager(db, autonomy_cfg=cfg)
            acct = PAAAccountant(db, budget, data_dir=data_dir, autonomy_cfg=cfg)
            acct._reconcile_fn = lambda live_rpc_check=False: {
                "free_wallet_cash_pusd": 200.0,
                "authoritative_portfolio_nav_mark_to_bid_usd": 200.0,
                "authoritative_portfolio_nav_resting_maker_usd": 200.0,
                "verified_onchain_realized_net_pnl_usd": 0.0,
                "raw_state_ledger_pnl_usd": 0.0,
                "phantom_unfilled_ledger_adjustment_usd": 0.0,
                "realized_fees_usd": 0.0,
                "state_vs_onchain_cash_diff_usd": 0.0,
                "simulated_non_cash_benchmarks": {},
            }
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 200.0, "active_positions": {}, "closed_positions": []}),
                encoding="utf-8",
            )
            mon = PAAMonitor(db, acct, budget, data_dir=data_dir, autonomy_cfg=cfg)
            mon._check_connectivity = lambda: (True, 10.0, "OK")
            mon._check_vm_resources = lambda: []
            mon._check_failed_systemd_jobs = lambda: []

            with mock.patch.object(db, "check_quick_integrity", wraps=db.check_quick_integrity) as spy_quick, \
                 mock.patch.object(db, "prune_and_compact", wraps=db.prune_and_compact) as spy_prune, \
                 mock.patch.object(pac, "_http_get_json", return_value=[]):
                m1 = mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=False)
                m2 = mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=False)

            self.assertEqual(spy_quick.call_count, 2)
            self.assertEqual(spy_prune.call_count, 1)  # throttled on immediate second tick
            self.assertIsNotNone(m1["db_retention"])
            self.assertIsNone(m2["db_retention"])
            self.assertTrue((paa_dir / "db_retention_last_run.json").exists())

            # Verify DominusProfitOrchestrator also shares the throttle cleanly
            orch = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=Path(tmp) / "ops" / "autonomy", data_dir=data_dir, db=db)
            with mock.patch.object(db, "prune_and_compact", wraps=db.prune_and_compact) as spy_orch_prune:
                orch._maybe_prune_task_db()
                self.assertEqual(spy_orch_prune.call_count, 0)
                (paa_dir / "db_retention_last_run.json").unlink()
                res_orch_prune = orch._maybe_prune_task_db()
                self.assertIsNotNone(res_orch_prune)
                self.assertEqual(spy_orch_prune.call_count, 1)

    def test_bug4_gamma_probe_exception_fails_safe_and_preserves_prior_pending(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "data" / "polymarket"
            data_dir.mkdir(parents=True)
            now_u = time.time()
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "live_bankroll": 118.89,
                        "active_positions": {
                            "OPEN_POS_1": {
                                "sleeve": "BARBELL_T5B_KALSHI_MACRO",
                                "market_id": "7572143",
                                "token_id": "tok_1",
                                "remaining_shares": 10.0,
                                "remaining_cost_basis": 5.0,
                                "candle_expiry_ts": now_u - 5400.0,
                                "status": "POSITION_CONFIRMED",
                            },
                            "RAISE_POS_2": {
                                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                                "market_id": "9990002",
                                "token_id": "tok_2",
                                "remaining_shares": 10.0,
                                "remaining_cost_basis": 9.90,
                                "candle_expiry_ts": now_u - 5400.0,
                                "status": "POSITION_CONFIRMED",
                            },
                        },
                        "closed_positions": [],
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_autonomy_config()
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            db.record_heartbeat("paa_director", status="OK", details={})
            budget = BudgetManager(db, autonomy_cfg=cfg)
            acct = PAAAccountant(db, budget, data_dir=data_dir, autonomy_cfg=cfg)
            acct._reconcile_fn = lambda live_rpc_check=False: {
                "free_wallet_cash_pusd": 118.89,
                "authoritative_portfolio_nav_mark_to_bid_usd": 133.79,
                "authoritative_portfolio_nav_resting_maker_usd": 133.79,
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

            def _gamma_probe_raises(mid: str, ttl_sec: float = 300.0):
                if str(mid) == "7572143":
                    return {"market_id": "7572143", "closed": False, "uma_resolution_status": "", "accepting_orders": True}
                raise RuntimeError("gamma probe failure")

            mon._probe_gamma_market_settlement = _gamma_probe_raises

            with mock.patch.object(pac, "_http_get_json", return_value=[]):
                res = mon.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

            self.assertEqual(len(res["pending_uma_settlement_positions"]), 1)
            self.assertEqual(res["pending_uma_settlement_positions"][0]["trade_id"], "OPEN_POS_1")
            self.assertTrue(any("RAISE_POS_2" in a for a in res["anomalies"]), res)

    def test_bug5_barbell_full_non_stopped_cycle_completes_without_name_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)

            class _FakeResp:
                headers = {}

                def read(self):
                    return b"[]"

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            with mock.patch.object(bsa.urllib.request, "urlopen", return_value=_FakeResp()):
                res = arena.run_live_cycle(http_timeout_cap_sec=5.0)

            self.assertFalse(res.get("stopped"))
            self.assertEqual(res.get("cycle"), 1)

    def test_m1_files_pure_lf_and_permission_gate_clean(self) -> None:
        m1_files = [
            "src/paa_os/profit_orchestrator.py",
            "src/paa_os/monitor.py",
            "src/paa_os/task_db.py",
            "scripts/barbell_shadow_arena.py",
            "systemd/polymarket-barbell-shadow-arena.service",
            "tests/test_m1_monitor_lifecycle_and_db_retention.py",
        ]
        for rel in m1_files:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
        gate = PermissionGate(load_autonomy_config())
        ok, violations = gate.inspect_candidate_diff(m1_files, "")
        self.assertTrue(ok, f"PermissionGate rejected M1 files: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
