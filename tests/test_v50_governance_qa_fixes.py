#!/usr/bin/env python3
"""
Dominus v5.0 Governance, Forensic Deduplication & Zero-Trust QA Test Suite
(`tests/test_v50_governance_qa_fixes.py`).

Uses Python stdlib `unittest` exclusively so it runs cleanly under both CI `pytest`
and dependency-minimal local Windows Python (`C:\\Program Files\\LibreOffice\\program\\python.exe`).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

import audit_losing_trades as alt
import scripts.paa_cli as paa_cli
import scripts.paa_flat_harvester_redeploy_once as redeploy_once
from src.paa_os.accountant import PAAAccountant
from src.paa_os.budget import BudgetManager
from src.paa_os.director import PAADirector
from src.paa_os.monitor import PAAMonitor
from src.paa_os.permissions import PermissionClass, PermissionGate, has_explicit_operator_approval, load_autonomy_config
from src.paa_os.task_db import PAATaskDB


class TestRestartSafeFrozenUmaLocks(unittest.TestCase):
    """Verifies fail-closed ordering in both audit_losing_trades & redeploy_once."""

    def test_01_fail_closed_on_unknown_and_partial_unwind_exit_statuses(self) -> None:
        now_ts = 1795000000.0
        unsafe_exit_statuses = (
            "UNWIND_RETRY_REQUIRED",
            "UNWIND_EXECUTION_OUTCOME_UNKNOWN",
            "PARTIAL_UNWIND_REMAINING",
            "EXIT_CANCEL_PENDING",
            "ENTRY_OUTCOME_UNKNOWN",
            "UNRESOLVED_BALANCE_DISCREPANCY",
        )
        for bad_ex in unsafe_exit_statuses:
            pos = {
                "box_type": "DISPUTED_UMA_LOCK",
                "umaResolutionStatus": "disputed",
                "candle_expiry_ts": now_ts - 36000.0,
                "exit_order_status": bad_ex,
            }
            self.assertFalse(
                alt._is_restart_safe_frozen_uma_lock(pos, now_ts=now_ts),
                f"audit_losing_trades must fail closed on exit_order_status={bad_ex}",
            )
            self.assertFalse(
                redeploy_once._is_restart_safe_frozen_uma_lock(pos, now_ts=now_ts),
                f"redeploy_once must fail closed on exit_order_status={bad_ex}",
            )

        for bad_st in ("UNRESOLVED_BALANCE_DISCREPANCY", "ENTRY_OUTCOME_UNKNOWN", "EXIT_CANCEL_PENDING"):
            pos = {
                "box_type": "DISPUTED_UMA_LOCK",
                "umaResolutionStatus": "disputed",
                "candle_expiry_ts": now_ts - 36000.0,
                "status": bad_st,
            }
            self.assertFalse(alt._is_restart_safe_frozen_uma_lock(pos, now_ts=now_ts))
            self.assertFalse(redeploy_once._is_restart_safe_frozen_uma_lock(pos, now_ts=now_ts))

    def test_02_legged_out_residual_requires_disputed_status_even_post_expiry(self) -> None:
        now_ts = 1795000000.0
        non_disputed_residual = {
            "box_type": "MULTI_LEG_RESIDUAL",
            "is_legged_out_residual": True,
            "umaResolutionStatus": "proposed",
            "candle_expiry_ts": now_ts - 20000.0,
            "status": "OPEN",
        }
        self.assertFalse(alt._is_restart_safe_frozen_uma_lock(non_disputed_residual, now_ts=now_ts))
        self.assertFalse(redeploy_once._is_restart_safe_frozen_uma_lock(non_disputed_residual, now_ts=now_ts))

        disputed_residual = dict(non_disputed_residual, umaResolutionStatus="disputed")
        self.assertTrue(alt._is_restart_safe_frozen_uma_lock(disputed_residual, now_ts=now_ts))
        self.assertTrue(redeploy_once._is_restart_safe_frozen_uma_lock(disputed_residual, now_ts=now_ts))

    def test_03_passive_post_expiry_4h_and_disputed_uma_locks_remain_restart_safe(self) -> None:
        now_ts = 1795000000.0
        pos_4h = {
            "box_type": "MULTI_LEG_BUNDLE",
            "umaResolutionStatus": "",
            "candle_expiry_ts": now_ts - (4.5 * 3600.0),
            "status": "AWAITING_ONCHAIN_SETTLEMENT",
        }
        self.assertTrue(alt._is_restart_safe_frozen_uma_lock(pos_4h, now_ts=now_ts))
        self.assertTrue(redeploy_once._is_restart_safe_frozen_uma_lock(pos_4h, now_ts=now_ts))


class TestPaaCliApprovalsAndEmergencyUnits(unittest.TestCase):
    """Verifies paa_cli approvals grant/list/revoke compatibility with PermissionGate."""

    def test_04_approvals_grant_list_and_revoke_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            approvals_dir = tmp_root / "data" / "polymarket" / "paa" / "approvals"
            approvals_dir.mkdir(parents=True, exist_ok=True)
            cfg = load_autonomy_config()
            gate = PermissionGate(autonomy_cfg=cfg, approvals_dir=approvals_dir)

            # Isolated worker session MUST be denied grant/revoke even with _interactive_tty_verified=True
            with mock.patch.object(paa_cli, "PIPELINE_ROOT", tmp_root), \
                 mock.patch.dict("os.environ", {"PAA_SIGNING_DISABLED": "1"}, clear=False), \
                 contextlib.redirect_stdout(io.StringIO()):
                denied_args = argparse.Namespace(
                    approval_action="grant",
                    scope="LIVE_PRODUCTION_PROMOTION",
                    all_owner_scopes=False,
                    ttl_hours=24.0,
                    release_id="rel_v50_test",
                    git_sha="abc1234",
                    approved_by="anton_owner",
                    reason="QA worker isolation check",
                    _interactive_tty_verified=True,
                )
                self.assertEqual(paa_cli.cmd_approvals(denied_args), 3)

            with mock.patch.object(paa_cli, "PIPELINE_ROOT", tmp_root), \
                 mock.patch.dict("os.environ", {"PAA_SIGNING_DISABLED": "0", "PAA_WORKER_ROLE": ""}, clear=False):
                grant_args = argparse.Namespace(
                    approval_action="grant",
                    scope="LIVE_PRODUCTION_PROMOTION",
                    all_owner_scopes=False,
                    ttl_hours=24.0,
                    release_id="rel_v50_test",
                    git_sha="abc1234",
                    approved_by="anton_owner",
                    reason="QA verification",
                    _interactive_tty_verified=True,
                )
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_grant = paa_cli.cmd_approvals(grant_args)
                self.assertEqual(rc_grant, 0)

                written = list(approvals_dir.glob("*.json"))
                self.assertEqual(len(written), 1)
                rec = json.loads(written[0].read_text(encoding="utf-8"))
                self.assertEqual(rec.get("scope"), "LIVE_PRODUCTION_PROMOTION")
                self.assertIn("LIVE_PRODUCTION_PROMOTION", rec.get("scopes") or [])
                self.assertEqual(rec.get("target_id"), "rel_v50_test")

                ok_direct, matched = has_explicit_operator_approval(
                    "LIVE_PRODUCTION_PROMOTION",
                    task_or_release_id="rel_v50_test",
                    approvals_dir=approvals_dir,
                )
                self.assertTrue(ok_direct)
                self.assertIsNotNone(matched)

                ok_task, _ = gate.check_task_authorization(
                    {
                        "task_id": "rel_v50_test",
                        "required_permission_class": PermissionClass.EXPLICIT_AUTHORIZATION_REQUIRED.value,
                        "required_scopes": ["LIVE_PRODUCTION_PROMOTION"],
                    }
                )
                self.assertTrue(ok_task)

                ok_wrong_rel, _ = gate.check_task_authorization(
                    {
                        "task_id": "different_release",
                        "required_permission_class": PermissionClass.EXPLICIT_AUTHORIZATION_REQUIRED.value,
                        "required_scopes": ["LIVE_PRODUCTION_PROMOTION"],
                    }
                )
                self.assertFalse(ok_wrong_rel)

                list_buf = io.StringIO()
                with contextlib.redirect_stdout(list_buf):
                    rc_list = paa_cli.cmd_approvals(
                        argparse.Namespace(
                            approval_action="list",
                            scope="",
                            all_owner_scopes=False,
                            ttl_hours=24.0,
                            release_id="",
                            git_sha="",
                            approved_by="anton",
                            reason="",
                        )
                    )
                self.assertEqual(rc_list, 0)
                listed = json.loads(list_buf.getvalue())
                self.assertEqual(len(listed.get("approvals") or []), 1)
                self.assertTrue(listed["approvals"][0]["valid_now"])
                self.assertIn("LIVE_PRODUCTION_PROMOTION", listed["approvals"][0]["scopes"])

                with contextlib.redirect_stdout(io.StringIO()):
                    rc_rev = paa_cli.cmd_approvals(
                        argparse.Namespace(
                            approval_action="revoke",
                            scope="LIVE_PRODUCTION_PROMOTION",
                            all_owner_scopes=False,
                            ttl_hours=24.0,
                            release_id="",
                            git_sha="",
                            approved_by="anton",
                            reason="cleanup",
                            _interactive_tty_verified=True,
                        )
                    )
                self.assertEqual(rc_rev, 0)
                ok_after_rev, _ = has_explicit_operator_approval(
                    "LIVE_PRODUCTION_PROMOTION",
                    task_or_release_id="rel_v50_test",
                    approvals_dir=approvals_dir,
                )
                self.assertFalse(ok_after_rev)

    def test_05_emergency_unit_list_covers_directional_shadow_and_sweep_timer(self) -> None:
        self.assertIn("polymarket-directional-alpha-shadow.service", paa_cli.PAA_TRADING_AND_SHADOW_UNITS)
        self.assertIn("polymarket-full-throttle-sweep.timer", paa_cli.PAA_TRADING_AND_SHADOW_UNITS)


class TestRisklessForensicsAndRedemptionDedupe(unittest.TestCase):
    """Verifies anti-churn dedupe & isolated audit state across PAATaskDB, PAAMonitor, and PAADirector."""

    def test_06_enqueue_terminal_dedupe_and_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = PAATaskDB(Path(td) / "paa_tasks.db")
            t1, ins1 = db.enqueue_task(
                category="TRADE_FORENSICS",
                title="Forensics T1",
                dedupe_key="RISKLESS_BREACH_FORENSICS:T_1",
                dedupe_include_terminal=True,
            )
            self.assertTrue(ins1)
            db.complete_task(t1["task_id"], {"verdict": "VALID_SYSTEMIC"})

            # Terminal task still suppresses re-enqueue when dedupe_include_terminal=True
            _, ins2 = db.enqueue_task(
                category="TRADE_FORENSICS",
                title="Forensics T1 dup",
                dedupe_key="RISKLESS_BREACH_FORENSICS:T_1",
                dedupe_include_terminal=True,
            )
            self.assertFalse(ins2)

            # Cooldown window suppresses rapid re-enqueue of completed REDEMPTION_RECYCLE
            r1, r_ins1 = db.enqueue_task(
                category="PROFIT_CONVERSION",
                title="Redeem T1",
                dedupe_key="REDEMPTION_RECYCLE:MKT_1",
                dedupe_cooldown_completed_sec=21600.0,
            )
            self.assertTrue(r_ins1)
            db.complete_task(r1["task_id"], {"ok": True})
            _, r_ins2 = db.enqueue_task(
                category="PROFIT_CONVERSION",
                title="Redeem T1 dup",
                dedupe_key="REDEMPTION_RECYCLE:MKT_1",
                dedupe_cooldown_completed_sec=21600.0,
            )
            self.assertFalse(r_ins2)

    def test_07_monitor_sentinel_dedupe_hints_and_director_data_dir_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data" / "polymarket"
            paa_dir = data_dir / "paa"
            paa_dir.mkdir(parents=True, exist_ok=True)
            now_ts = time.time()

            # Write isolated live_harvester_state with closed riskless loss + settled non-disputed + disputed comma market IDs
            state_obj = {
                "live_bankroll": 100.0,
                "active_positions_count": 1,
                "active_positions": {
                    "SETTLED_1": {
                        "market_id": "111,222",
                        "candle_expiry_ts": now_ts - 7200.0,
                        "status": "OPEN",
                        "close_reason": "",
                        "notional_usd": 10.0,
                    },
                    "DISPUTED_KMIA": {
                        "market_id": "6707503",
                        "candle_expiry_ts": now_ts - 7200.0,
                        "status": "OPEN",
                        "close_reason": "DISPUTE_HOLD",
                        "notional_usd": 15.0,
                    },
                },
                "closed_positions": [
                    {
                        "trade_id": "OVR_UNW_TEST_1",
                        "box_type": "CTF_OVERROUND",
                        "sleeve_source": "CTF_OVERROUND_MINT_SELL",
                        "status": "FILLED",
                        "won": False,
                        "filled_shares": 10.0,
                        "entry_cost_usd": 10.0,
                        "notional_usd": 10.0,
                        "net_pnl_usd": -0.35,
                        "realized_pnl_usd": -0.35,
                        "entry_ts": now_ts - 600.0,
                        "exit_ts": now_ts - 580.0,
                        "close_reason": "OVERROUND_PARTIAL_LEG_UNWOUND",
                    }
                ],
            }
            (data_dir / "live_harvester_state.json").write_text(json.dumps(state_obj), encoding="utf-8")
            (paa_dir / "onchain_wallet_snapshot.json").write_text(json.dumps({"pUSD": 100.0}), encoding="utf-8")

            cfg = dict(load_autonomy_config())
            db = PAATaskDB(paa_dir / "paa_tasks.db")
            budget = BudgetManager(db, autonomy_cfg=cfg)
            accountant = PAAAccountant(db, budget, data_dir=data_dir, autonomy_cfg=cfg)
            monitor = PAAMonitor(db, accountant, budget, data_dir=data_dir, autonomy_cfg=cfg)

            probed_mids = []

            def _fake_probe(mid: str):
                probed_mids.append(mid)
                return {"market_id": mid, "closed": True, "uma_resolution_status": "", "accepting_orders": False}

            with mock.patch.object(monitor, "_probe_gamma_market_settlement", side_effect=_fake_probe), \
                 mock.patch.object(monitor, "_check_connectivity", return_value=(True, 10.0, "OK")), \
                 mock.patch.object(monitor, "_check_vm_resources", return_value=[]), \
                 mock.patch.object(monitor, "_check_failed_systemd_jobs", return_value=[]), \
                 mock.patch.object(monitor, "_ensure_paa_schedule_units_active", return_value=[]), \
                 mock.patch.object(monitor, "trigger_director_event_wakeup"):
                monitor.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

            # Verified comma-split probe ran ONLY on non-disputed SETTLED_1 ("111", "222"), NOT on DISPUTED_KMIA ("6707503")
            self.assertIn("111", probed_mids)
            self.assertIn("222", probed_mids)
            self.assertNotIn("111,222", probed_mids)
            self.assertNotIn("6707503", probed_mids)

            tasks_after_1 = db.list_tasks(limit=50)
            forensic_tasks = [t for t in tasks_after_1 if t["dedupe_key"] == "RISKLESS_BREACH_FORENSICS:OVR_UNW_TEST_1"]
            self.assertEqual(len(forensic_tasks), 1)
            self.assertEqual((forensic_tasks[0]["evidence"] or {}).get("forensic_hint", {}).get("suggested_classification"), "PLUMBING_0_PARAM")
            self.assertEqual((forensic_tasks[0]["payload"] or {}).get("hint", {}).get("suggested_classification"), "PLUMBING_0_PARAM")

            redeem_tasks = [t for t in tasks_after_1 if t["dedupe_key"] == "REDEMPTION_RECYCLE:SETTLED_1"]
            self.assertEqual(len(redeem_tasks), 1)

            # Mark both COMPLETED and run Monitor cycle #2 -> ZERO duplicate tasks enqueued!
            db.complete_task(forensic_tasks[0]["task_id"], {"ok": True})
            db.complete_task(redeem_tasks[0]["task_id"], {"ok": True})
            with mock.patch.object(monitor, "_probe_gamma_market_settlement", side_effect=_fake_probe), \
                 mock.patch.object(monitor, "_check_connectivity", return_value=(True, 10.0, "OK")), \
                 mock.patch.object(monitor, "_check_vm_resources", return_value=[]), \
                 mock.patch.object(monitor, "_check_failed_systemd_jobs", return_value=[]), \
                 mock.patch.object(monitor, "_ensure_paa_schedule_units_active", return_value=[]), \
                 mock.patch.object(monitor, "trigger_director_event_wakeup"):
                monitor.run_monitor_cycle(live_rpc_check=False, auto_recover_safe=False, check_network=True)

            self.assertEqual(
                len([t for t in db.list_tasks(limit=50) if t["dedupe_key"] == "RISKLESS_BREACH_FORENSICS:OVR_UNW_TEST_1"]),
                1,
            )
            self.assertEqual(
                len([t for t in db.list_tasks(limit=50) if t["dedupe_key"] == "REDEMPTION_RECYCLE:SETTLED_1"]),
                1,
            )

            # Director mark_audited writes ONLY into isolated data_dir/forensic_audit_state.json
            with contextlib.redirect_stdout(io.StringIO()):
                alt.mark_audited(
                    "OVR_UNW_TEST_1",
                    "BUG_FIXED",
                    "plumbing fix unit test isolation",
                    classification="PLUMBING_0_PARAM",
                    data_dir=data_dir,
                )
            iso_audit_file = data_dir / "forensic_audit_state.json"
            self.assertTrue(iso_audit_file.exists())
            iso_state = alt.load_audit_state(data_dir=data_dir)
            self.assertIn("OVR_UNW_TEST_1", iso_state.get("audited_trades", {}))

            director = PAADirector(repo_root=REPO_ROOT, data_dir=data_dir, autonomy_cfg=cfg)
            director._check_strategy_degradation_and_losses()
            self.assertEqual(
                len([t for t in db.list_tasks(limit=50) if t["dedupe_key"] == "TRADE_FORENSICS:OVR_UNW_TEST_1"]),
                0,
                "Already audited OVR_UNW_TEST_1 in isolated data_dir must not be re-enqueued by Director",
            )


class TestLiveStrategyConfigGovernanceAlignment(unittest.TestCase):
    """Verifies live strategy config consistency & Zero-Trust PermissionGate envelope."""

    def test_08_strategy_config_has_no_s2_or_mkr_contradictions_and_passes_gate(self) -> None:
        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        strat = json.loads(cfg_path.read_text(encoding="utf-8"))
        rb = strat.get("riskless_boxes") or {}
        paused = set(rb.get("paused_riskless_sleeves") or [])
        self.assertTrue((strat.get("directional") or {}).get("riskless_only_mode"))
        self.assertIn("MKR_REWARD_LOCKED_CARRY", paused)
        self.assertFalse(rb.get("enable_reward_locked_carry_live_bridge", True))
        self.assertIn("GAS1_AAA_GASOLINE_LOCK", paused)
        self.assertIn("SOC2_EXACT_SCORE_2D_LATTICE", paused)
        # F4 / PCL-039: S2 live quoting is unconditionally paused in live config (fail-closed if key missing)
        self.assertFalse(rb.get("enable_s2_twap_lock_live", True))
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", paused)
        self.assertIn("S2_EXACT_TWAP_LOCK", paused)
        # Guarded R1 (SP2 / B2) is decoupled from S2; PCL-056 independently pauses B2 pending Purged WFO
        if rb.get("enable_guarded_r1_canaries_live", False):
            self.assertNotIn("SP2_NBA_ENDGAME_LOCK", paused)
            self.assertIn("B2_BARRIER_NO_LOCK", paused)
        else:
            self.assertIn("SP2_NBA_ENDGAME_LOCK", paused)
            self.assertIn("B2_BARRIER_NO_LOCK", paused)
        self.assertLessEqual(float(rb.get("s2_max_candle_nav_pct", 1.0)), 0.05)
        self.assertLessEqual(float(rb.get("r1_max_nav_pct", 1.0)), 0.06)
        self.assertGreaterEqual(float((strat.get("risk_controller") or {}).get("hard_ruin_floor_usd", 0.0)), 42.0)

        gate = PermissionGate()
        ok, viols = gate.inspect_config_envelope(strat, strat)
        self.assertTrue(ok, f"Identity envelope check failed: {viols}")
        self.assertEqual(viols, [])


def _load_module_from_path(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestStagedGovernancePermissionsHardening(unittest.TestCase):
    """Verifies staged protected-file proposal, worker block, floor enforcement, and rollback."""

    PKG_SCRIPT = (
        REPO_ROOT
        / "paa_staging"
        / "proposals"
        / "v50_governance_permissions_hardening"
        / "apply_or_rollback_governance_package.py"
    )

    def test_09_dry_run_passes_and_worker_env_hard_blocks_apply_and_rollback(self) -> None:
        gov_pkg = _load_module_from_path("gov_pkg_v50", self.PKG_SCRIPT)
        res = gov_pkg.verify_dry_run(repo_root=REPO_ROOT)
        self.assertTrue(res.get("dry_run_passed"))
        self.assertEqual(len(res.get("results") or []), 2)
        for item in res["results"]:
            self.assertTrue(item["rollback_lf_sha256_matches"])
            self.assertTrue(item["syntax_valid_after_apply"])

        with mock.patch.dict(os.environ, {"PAA_SIGNING_DISABLED": "1"}, clear=False):
            with self.assertRaises(SystemExit) as ctx_apply:
                gov_pkg.apply_package(repo_root=REPO_ROOT)
            self.assertEqual(ctx_apply.exception.code, 77)
            with self.assertRaises(SystemExit) as ctx_rb:
                gov_pkg.rollback_package(repo_root=REPO_ROOT)
            self.assertEqual(ctx_rb.exception.code, 77)

        with mock.patch.dict(os.environ, {"PAA_SIGNING_DISABLED": "0", "PAA_WORKER_ROLE": "builder"}, clear=False):
            with self.assertRaises(SystemExit) as ctx_worker:
                gov_pkg.apply_package(repo_root=REPO_ROOT)
            self.assertEqual(ctx_worker.exception.code, 77)

    def test_10_isolated_apply_enforces_all_floors_locks_contradictions_and_rollbacks(self) -> None:
        gov_pkg = _load_module_from_path("gov_pkg_v50_iso", self.PKG_SCRIPT)
        live_strat = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            (tmp_root / "src" / "paa_os").mkdir(parents=True, exist_ok=True)
            (tmp_root / "config").mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / "src" / "paa_os" / "permissions.py", tmp_root / "src" / "paa_os" / "permissions.py")
            shutil.copy2(REPO_ROOT / "config" / "paa_autonomy_config.json", tmp_root / "config" / "paa_autonomy_config.json")

            orig_perm_sha = gov_pkg._sha256_lf((tmp_root / "src" / "paa_os" / "permissions.py").read_text(encoding="utf-8"))
            orig_auto_sha = gov_pkg._sha256_lf((tmp_root / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))

            clean_env = {"PAA_SIGNING_DISABLED": "0", "PAA_WORKER_ROLE": ""}
            with mock.patch.dict(os.environ, clean_env, clear=False):
                applied = gov_pkg.apply_package(repo_root=tmp_root)
                self.assertEqual(applied["status"], "APPLIED")

                applied_perm_path = tmp_root / "src" / "paa_os" / "permissions.py"
                applied_auto_path = tmp_root / "config" / "paa_autonomy_config.json"
                ast.parse(applied_perm_path.read_text(encoding="utf-8"))
                applied_auto = json.loads(applied_auto_path.read_text(encoding="utf-8"))

                floors = applied_auto["permissions"]["immutable_risk_floors"]
                self.assertEqual(floors["min_riskless_hard_ruin_floor_usd"], 30.0)
                self.assertEqual(floors["max_d1_box_cost_net"], 0.985)
                self.assertEqual(floors["max_c1_parallel_fok_box_cost_net"], 0.991)
                self.assertEqual(floors["max_d1_short_tte_box_cost_net"], 0.9925)

                perm_mod = _load_module_from_path("temp_permissions_v50_applied", applied_perm_path)
                empty_app_dir = tmp_root / "no_approvals"
                empty_app_dir.mkdir(parents=True, exist_ok=True)
                gate = perm_mod.PermissionGate(autonomy_cfg=applied_auto, approvals_dir=empty_app_dir)

                ok_id, viol_id = gate.inspect_config_envelope(live_strat, live_strat)
                self.assertTrue(ok_id, f"Applied PermissionGate identity failed: {viol_id}")

                # 1. riskless_hard_ruin_floor_usd weakened
                cand = json.loads(json.dumps(live_strat))
                cand["risk_controller"]["riskless_hard_ruin_floor_usd"] = 25.0
                ok, viol = gate.inspect_config_envelope(live_strat, cand)
                self.assertFalse(ok)
                self.assertTrue(any("riskless_hard_ruin_floor_usd" in v for v in viol), viol)

                # 2. immutable_risk_floors cap on sizing_tiers & directional price ceilings
                cand = json.loads(json.dumps(live_strat))
                cand["sizing_tiers"]["notional_cap_seed"] = 0.25
                ok, viol = gate.inspect_config_envelope(live_strat, cand)
                self.assertFalse(ok)
                self.assertTrue(any("notional_cap_seed" in v for v in viol), viol)

                cand = json.loads(json.dumps(live_strat))
                cand["directional"]["max_taker_price_15m"] = 0.85
                ok, viol = gate.inspect_config_envelope(live_strat, cand)
                self.assertFalse(ok)
                self.assertTrue(any("max_taker_price_15m" in v for v in viol), viol)

                # 3. Box cost ceilings: d1, c1_parallel_fok, d1_short_tte
                for key, bad_val in (
                    ("d1_max_box_cost_net", 0.994),
                    ("c1_parallel_fok_max_box_cost_net", 0.995),
                    ("d1_short_tte_max_box_cost_net", 0.996),
                ):
                    cand = json.loads(json.dumps(live_strat))
                    cand["riskless_boxes"][key] = bad_val
                    ok, viol = gate.inspect_config_envelope(live_strat, cand)
                    self.assertFalse(ok, f"Expected violation for {key}={bad_val}")
                    self.assertTrue(any(key in v for v in viol), viol)

                # 4. Newly locked unattended false flags
                for flag in (
                    "enable_v8_ws_flash_split_overround",
                    "enable_pre_split_dual_maker_asks",
                    "enable_reward_locked_carry_live_bridge",
                ):
                    cand = json.loads(json.dumps(live_strat))
                    cand["riskless_boxes"][flag] = True
                    ok, viol = gate.inspect_config_envelope(live_strat, cand)
                    self.assertFalse(ok, f"Expected UNGRADUATED_LIVE_ACTIVATION for {flag}")
                    self.assertTrue(any(flag in v for v in viol), viol)

                # 5. Paused-vs-live contradiction caught even when baseline & candidate match
                contra = json.loads(json.dumps(live_strat))
                contra["riskless_boxes"]["paused_riskless_sleeves"] = list(
                    dict.fromkeys([*(contra["riskless_boxes"].get("paused_riskless_sleeves") or []), "S2_EXACT_TWAP_LOCK"])
                )
                contra["riskless_boxes"]["enable_s2_twap_lock_live"] = True
                ok, viol = gate.inspect_config_envelope(contra, contra)
                self.assertFalse(ok)
                self.assertTrue(any("S2 paused contradicts" in v for v in viol), viol)

                contra_mkr = json.loads(json.dumps(live_strat))
                contra_mkr["riskless_boxes"]["enable_reward_locked_carry_live_bridge"] = True
                ok, viol = gate.inspect_config_envelope(contra_mkr, contra_mkr)
                self.assertFalse(ok)
                self.assertTrue(any("MKR_REWARD_LOCKED_CARRY paused contradicts" in v for v in viol), viol)

                # 6. Rollback restores exact pre-apply LF SHA-256 checksums
                rb = gov_pkg.rollback_package(repo_root=tmp_root)
                self.assertEqual(rb["status"], "ROLLED_BACK")
                self.assertEqual(
                    gov_pkg._sha256_lf(applied_perm_path.read_text(encoding="utf-8")),
                    orig_perm_sha,
                )
                self.assertEqual(
                    gov_pkg._sha256_lf(applied_auto_path.read_text(encoding="utf-8")),
                    orig_auto_sha,
                )


class TestDeployManifestAndBundleInvariants(unittest.TestCase):
    """Verifies DEPLOY_MANIFEST hygiene, CRLF=0, PermissionGate diff pass, and deploy fail-closed checks."""

    def test_11_deploy_manifest_integrity_crlf_and_clean_candidate_diff(self) -> None:
        import scripts.deploy_polymarket_live as dpl

        manifest = dpl.DEPLOY_MANIFEST
        self.assertEqual(len(manifest), len(set(manifest)), "Duplicate entries found in DEPLOY_MANIFEST")
        self.assertTrue(set(dpl.REMOTE_PYTEST_GATE).issubset(set(manifest)))

        for req in (
            "scripts/scan_v8_live_profit_opportunities.py",
            "paa_staging/proposals/v50_governance_permissions_hardening/apply_or_rollback_governance_package.py",
            "tests/test_v50_governance_qa_fixes.py",
            "tests/test_live_ops_command_center_and_projections.py",
            "tests/test_v50_models_questions_audit_fixes.py",
            "tests/test_v8_exec_audit_fixes.py",
            "scripts/paa_cli.py",
        ):
            self.assertIn(req, manifest)

        # Isolated directional_alpha runtime/script/service files must remain excluded from DEPLOY_MANIFEST (RT-10 / shadow deployer contract)
        for forbidden_rel in manifest:
            self.assertFalse(
                forbidden_rel.startswith(("src/directional_alpha/", "scripts/directional_alpha/", "docs/directional_alpha/", "data/directional_alpha/"))
                or forbidden_rel == "systemd/polymarket-directional-alpha-shadow.service",
                f"Isolated directional_alpha runtime file must not overlap DEPLOY_MANIFEST: {forbidden_rel}",
            )

        digests = dpl.verify_local_manifest(manifest)
        self.assertEqual(len(digests), len(manifest))

        crlf_files = [
            rel
            for rel in manifest
            if Path(rel).suffix.lower() in dpl.TEXT_NORM_SUFFIXES and b"\r\n" in (REPO_ROOT / rel).read_bytes()
        ]
        self.assertEqual(crlf_files, [], f"Found CRLF line endings in manifest text files: {crlf_files}")

        for cap_bundle in ("polymarket_all_in_one.py", "polymarket_alpha124_all_in_one.py"):
            cap_path = REPO_ROOT / cap_bundle
            self.assertTrue(cap_path.exists(), f"Missing consolidated bundle: {cap_bundle}")
            cap_raw = cap_path.read_bytes()
            self.assertGreater(len(cap_raw), 0, f"{cap_bundle} must be non-empty")
            self.assertNotIn(b"\r\n", cap_raw, f"CRLF found in {cap_bundle}")
        for companion_bundle in (
            "polymarket_all_in_one.txt",
            "polymarket_alpha124_all_in_one.txt",
            "polymarket_full_codebase_v4.py",
            "polymarket_full_codebase_v4.txt",
        ):
            comp_path = REPO_ROOT / companion_bundle
            self.assertTrue(comp_path.exists(), f"Missing companion bundle: {companion_bundle}")
            self.assertNotIn(b"\r\n", comp_path.read_bytes(), f"CRLF found in {companion_bundle}")

        owned_or_nonprotected_modified = [
            "audit_losing_trades.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_all_in_one.py",
            "scripts/bundle_polymarket_full_codebase.py",
            "scripts/paa_cli.py",
            "scripts/paa_flat_harvester_redeploy_once.py",
            "src/paa_os/task_db.py",
            "src/paa_os/monitor.py",
            "src/paa_os/director.py",
            "config/polymarket_strategy_and_risk.json",
            "tests/test_v50_governance_qa_fixes.py",
            "tests/test_paa_zero_trust_and_dashboard.py",
            "tests/test_paa_profit_and_accounting_upgrades.py",
        ]
        with tempfile.TemporaryDirectory() as empty_app_td:
            ok_diff, viol_diff = PermissionGate(approvals_dir=Path(empty_app_td)).inspect_candidate_diff(
                owned_or_nonprotected_modified,
                "",
            )
        self.assertTrue(ok_diff, f"Protected-file violation in candidate diff: {viol_diff}")
        self.assertEqual(viol_diff, [])

    def test_12_verify_local_manifest_rejects_ruin_floor_weakening_and_s2_contradiction(self) -> None:
        import scripts.deploy_polymarket_live as dpl

        base_strat = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            cfg_dir = tmp_root / "config"
            cfg_dir.mkdir(parents=True, exist_ok=True)

            bad_ruin = json.loads(json.dumps(base_strat))
            bad_ruin["risk_controller"]["hard_ruin_floor_usd"] = 20.0
            (cfg_dir / "polymarket_strategy_and_risk.json").write_text(json.dumps(bad_ruin), encoding="utf-8")
            with mock.patch.object(dpl, "PROJECT_ROOT", tmp_root):
                with self.assertRaises(ValueError):
                    dpl.verify_local_manifest(("config/polymarket_strategy_and_risk.json",))

            bad_s2 = json.loads(json.dumps(base_strat))
            bad_s2["riskless_boxes"]["paused_riskless_sleeves"] = list(
                dict.fromkeys([*(bad_s2["riskless_boxes"].get("paused_riskless_sleeves") or []), "S2_EXACT_TWAP_LOCK"])
            )
            bad_s2["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            (cfg_dir / "polymarket_strategy_and_risk.json").write_text(json.dumps(bad_s2), encoding="utf-8")
            with mock.patch.object(dpl, "PROJECT_ROOT", tmp_root):
                with self.assertRaises(ValueError):
                    dpl.verify_local_manifest(("config/polymarket_strategy_and_risk.json",))


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
