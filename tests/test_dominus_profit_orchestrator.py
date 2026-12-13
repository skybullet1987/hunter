"""
Comprehensive Independent Validation Suite for the Dominus Autonomous Profit Maximization
Orchestrator, 24/7 Optimization Supervisor, Relayer Quota Persistence, and Recurring Automation
(`tests/test_dominus_profit_orchestrator.py`).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src.paa_os.profit_orchestrator import (
    REQUIRED_AUTONOMY_DOCS,
    AtomicMissionLock,
    CandidateEconomics,
    ConcurrentOrchestratorLockError,
    DominusOptimizationSupervisor,
    DominusProfitOrchestrator,
    evaluate_candidate_economics,
)
from src.paa_os.task_db import PAATaskDB


REPO_ROOT = Path(__file__).resolve().parents[1]


class TestDominusProfitOrchestrator(unittest.TestCase):
    def test_01_persistent_state_creation_unix_lf_and_stateless_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            aut_dir = tmp_root / "ops" / "autonomy"
            data_dir = tmp_root / "data" / "polymarket"
            data_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "live_bankroll": 214.023528,
                        "total_account_equity": 264.023528,
                        "current_equity_tier": "SCALE",
                        "risk_halt": False,
                        "active_positions": {},
                        "closed_positions": [],
                    }
                ),
                encoding="utf-8",
            )
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            orch1 = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)

            # Upsert a checkpointed task in session 1
            ok, reason, _ = orch1.upsert_backlog_candidate(
                CandidateEconomics(
                    candidate_id="OPT-RESUME-TEST",
                    title="Verify stateless checkpointed task survives session termination",
                    strategy_regime="R0",
                    category="CAPITAL_EFFICIENCY",
                    expected_incremental_net_profit_usd_per_day=1.25,
                    worst_case_outcome_net_usd=0.0,
                    has_unhedged_exposure=False,
                ),
                status="CHECKPOINTED",
                checkpoint_notes="Step 1 L2 depth audit finished; Step 2 sizing wiring pending.",
            )
            self.assertTrue(ok, reason)
            res1 = orch1.run_cycle(sync_remote=False, cycle_note="Session 1 cycle")
            self.assertEqual(res1["cycle"]["cycle_id"], "CYCLE-0001")

            # Verify all 9 canonical files exist and strictly use Unix LF (\n, zero \r\n)
            for doc_name in REQUIRED_AUTONOMY_DOCS:
                fp = aut_dir / doc_name
                self.assertTrue(fp.exists(), f"Missing canonical doc: {doc_name}")
                raw_bytes = fp.read_bytes()
                self.assertGreater(len(raw_bytes), 64)
                self.assertNotIn(b"\r\n", raw_bytes, f"CRLF detected in {doc_name}")

            # Brand-new stateless orchestrator instance (Session 2) must recover cycle count & checkpointed work
            orch2 = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)
            status2 = orch2.get_status()
            self.assertTrue(status2["all_9_canonical_docs_present"])
            self.assertEqual(status2["orchestration_state"]["last_completed_cycle_number"], 1)
            self.assertIn("OPT-RESUME-TEST", status2["orchestration_state"]["active_and_ready_backlog_ids"])

            res2 = orch2.run_cycle(sync_remote=False, cycle_note="Session 2 stateless resume")
            self.assertEqual(res2["cycle"]["cycle_id"], "CYCLE-0002")
            resumed_item = next(x for x in orch2.load_backlog() if x["item_id"] == "OPT-RESUME-TEST")
            self.assertEqual(resumed_item["status"], "CHECKPOINTED")
            self.assertIn("Step 1 L2 depth audit finished", resumed_item["checkpoint_notes"])

    def test_02_concurrent_run_protection_and_dead_pid_lock_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock_p = tmp_path / "orchestrator.lock"
            db = PAATaskDB(tmp_path / "paa_tasks.db")

            lock_a = AtomicMissionLock(lock_p, ttl_sec=600.0, db=db)
            lock_b = AtomicMissionLock(lock_p, ttl_sec=600.0, db=db)

            with lock_a:
                self.assertTrue(lock_p.exists())
                with self.assertRaises(ConcurrentOrchestratorLockError):
                    lock_b.acquire()

            self.assertFalse(lock_p.exists())

            # Simulate crashed process leaving behind a dead-PID lockfile
            stale_payload = {
                "owner_id": "crashed-orch-99999999",
                "pid": 99999999,
                "hostname": lock_a.hostname,
                "acquired_at_utc": "2026-11-16T00:00:00+00:00",
                "expires_at_utc": "2099-01-01T00:00:00+00:00",
            }
            lock_p.write_text(json.dumps(stale_payload), encoding="utf-8")

            lock_c = AtomicMissionLock(lock_p, ttl_sec=600.0, db=db)
            with lock_c:
                self.assertTrue(lock_c.reclaimed_stale)
                live_doc = json.loads(lock_p.read_text(encoding="utf-8"))
                self.assertEqual(live_doc["pid"], os.getpid())

    def test_03_supervisor_event_deduplication_and_crash_index_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            aut_dir = tmp_root / "ops" / "autonomy"
            data_dir = tmp_root / "data" / "polymarket"
            data_dir.mkdir(parents=True, exist_ok=True)
            now_u = 1794828000.0
            (data_dir / "live_harvester_state.json").write_text(
                json.dumps(
                    {
                        "live_bankroll": 214.02,
                        "total_account_equity": 264.02,
                        "active_positions": {
                            "LP2A_TEST_1": {
                                "trade_id": "LP2A_TEST_1",
                                "market_id": "6367372",
                                "notional_usd": 50.0,
                                "status_note": "LP_2A_AWAITING_RELAYER_QUOTA_RESET",
                                "relayer_quota_reset_ts": now_u + 36000.0,
                                "fee_rate": 0.0,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            db = PAATaskDB(data_dir / "paa" / "paa_tasks.db")
            sup = DominusOptimizationSupervisor(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)

            r1 = sup.run_supervision_pass(sync_remote=False, now_ts=now_u)
            self.assertEqual(r1["new_events_emitted_count"], 1)
            self.assertFalse(r1["shadow_benchmarks_non_cash"]["is_real_money"])

            # Immediate second pass within cooldown must suppress duplicate event
            r2 = sup.run_supervision_pass(sync_remote=False, now_ts=now_u + 60.0)
            self.assertEqual(r2["new_events_emitted_count"], 0)

            # Delete dedupe index to simulate crash; new supervisor must rebuild index from JSONL and still dedupe
            sup.dedupe_index_file.unlink()
            sup_restarted = DominusOptimizationSupervisor(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir, db=db)
            r3 = sup_restarted.run_supervision_pass(sync_remote=False, now_ts=now_u + 120.0)
            self.assertEqual(r3["new_events_emitted_count"], 0)

            # After 6h cooldown expires, supervisor emits fresh event
            r4 = sup_restarted.run_supervision_pass(sync_remote=False, now_ts=now_u + 22000.0)
            self.assertEqual(r4["new_events_emitted_count"], 1)

    def test_04_performance_governance_rejects_churn_and_misclassified_r0(self) -> None:
        # 1. Trade-count churn without positive net profit must be rejected
        ok_churn, rsn_churn, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-CHURN",
                title="Loosen spread filter to double trade count at -$0.10/day net",
                strategy_regime="R0",
                category="STRATEGY_TUNING",
                expected_incremental_net_profit_usd_per_day=-0.10,
                delta_trade_count_per_day=45.0,
                worst_case_outcome_net_usd=0.0,
            )
        )
        self.assertFalse(ok_churn)
        self.assertIn("REJECTED_SUPERFICIAL_ACTIVITY_NO_NET_PROFIT", rsn_churn)

        # 2. Sequential 2-leg CLOB dual-sell with negative worst-case leg race cannot be labeled R0
        ok_fake_r0, rsn_fake_r0, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-FAKE-R0",
                title="Sequential 2-leg CLOB FOK dual-sell unwind with Leg-2 miss exposure",
                strategy_regime="R0",
                category="EXECUTION_CAPITAL_VELOCITY",
                expected_incremental_net_profit_usd_per_day=0.85,
                worst_case_outcome_net_usd=-4.00,
                has_unhedged_exposure=True,
            )
        )
        self.assertFalse(ok_fake_r0)
        self.assertIn("REJECTED_MISCLASSIFIED_R0_NOT_RISK_FREE", rsn_fake_r0)

        # 3. R1 without documented residual risk must be rejected
        ok_r1_undoc, rsn_r1_undoc, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-R1",
                title="Near-hedged basis trade without residual risk proof",
                strategy_regime="R1",
                category="STRATEGY_RESEARCH",
                expected_incremental_net_profit_usd_per_day=1.10,
                residual_risk_documented=False,
            )
        )
        self.assertFalse(ok_r1_undoc)
        self.assertIn("REJECTED_R1_MISSING_RESIDUAL_RISK_ANALYSIS", rsn_r1_undoc)

        # 4. Validated R0 outranks identical-EV R1
        _, _, score_r0 = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="GOOD-R0",
                title="Locked-in R0 complete-set improvement",
                strategy_regime="R0",
                category="EXECUTION",
                expected_incremental_net_profit_usd_per_day=1.00,
                worst_case_outcome_net_usd=0.0,
                has_unhedged_exposure=False,
            )
        )
        _, _, score_r1 = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="GOOD-R1",
                title="Hedged R1 improvement with documented residual risk",
                strategy_regime="R1",
                category="EXECUTION",
                expected_incremental_net_profit_usd_per_day=1.00,
                residual_risk_documented=True,
            )
        )
        self.assertGreater(score_r0, score_r1)

    def test_05_relayer_v2_daily_quota_persistence_and_45_entry_cap(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        with tempfile.TemporaryDirectory() as tmp:
            q_file = Path(tmp) / "relayer_v2_quota_state.json"
            now_s = 1794828000.0
            utc_day = time.strftime("%Y-%m-%d", time.gmtime(now_s))

            ex1 = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
            ex1.dry_run = False
            ex1.signature_type = 3
            ex1._relayer_quota_state_path = q_file
            ex1._relayer_daily_utc_day = utc_day
            ex1._relayer_daily_submit_count = 45
            ex1._relayer_quota_reset_wall_ts = 0.0
            ex1._persist_relayer_quota_to_disk(now_s)
            self.assertTrue(q_file.exists())

            # Fresh restarted executor instance with empty RAM must reload count=45 from disk
            ex2 = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
            ex2.dry_run = False
            ex2.signature_type = 3
            ex2._relayer_quota_state_path = q_file

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            with patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], {"relayer_daily_entry_cap": 45}):
                defer_split, _, rsn_split = ex2.should_defer_relayer_v2_op("split:6367372", now_ts=now_s + 5.0)
                self.assertTrue(defer_split)
                self.assertEqual(rsn_split, "DAILY_EXIT_RESERVE_GUARD")

                # Exit merge / redeem must remain allowed when 45/100 used (preserving the 55-tx exit reserve!)
                defer_merge, _, rsn_merge = ex2.should_defer_relayer_v2_op("merge:6367372", now_ts=now_s + 5.0)
                self.assertFalse(defer_merge)
                self.assertEqual(rsn_merge, "OK")

    def test_06_clean_future_kmia_markets_unblocked_while_disputed_and_6707503_blocked(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import desired_market_ws_tokens_impl

        with tempfile.TemporaryDirectory() as tmp:
            cand_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "candidates": [
                            {
                                "market_id": "9991234",
                                "question": "Miami KMIA high temp >= 82F on Nov 20?",
                                "uma_status": "none",
                                "yes_token_id": "tok_future_kmia_yes",
                                "no_token_id": "tok_future_kmia_no",
                            },
                            {
                                "market_id": "6707503",
                                "question": "Historical Nov 7 KMIA market",
                                "uma_status": "resolved",
                                "yes_token_id": "tok_hist_6707503_yes",
                                "no_token_id": "tok_hist_6707503_no",
                            },
                            {
                                "market_id": "8888888",
                                "question": "Active disputed market",
                                "uma_status": "disputed",
                                "yes_token_id": "tok_disputed_yes",
                                "no_token_id": "tok_disputed_no",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            class _HarvStub:
                def __init__(self, p: Path) -> None:
                    self._v8_lp_2a_candidates_path = p
                    self.active_positions = {}
                    self.pending_entry_intents = {}
                    self._ws_clinch_watchlist = {}
                    self.dry_run = True

            from unittest.mock import patch
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            stub = _HarvStub(cand_p)
            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {"enable_v8_lp_2a_cover_floor_complete_set": True},
            ):
                toks = desired_market_ws_tokens_impl(stub)
            self.assertIn("tok_future_kmia_yes", toks)
            self.assertIn("tok_future_kmia_no", toks)
            self.assertNotIn("tok_hist_6707503_yes", toks)
            self.assertNotIn("tok_disputed_yes", toks)

    def test_07_antigravity_sidecar_schedule_and_permission_scopes(self) -> None:
        sidecar_dir = Path.home() / ".gemini" / "config" / "sidecars"
        sidecar_file = sidecar_dir / "dominus-profit-orchestrator" / "sidecar.json"
        self.assertTrue(sidecar_file.exists(), f"Missing sidecar config at {sidecar_file}")

        cfg = json.loads(sidecar_file.read_text(encoding="utf-8"))
        self.assertEqual(cfg.get("builtin"), "schedule")
        self.assertEqual(cfg.get("restart_policy"), "always")
        self.assertEqual(cfg.get("display_name"), "Dominus Autonomous Profit Maximization Orchestrator")

        args = cfg.get("args") or []
        self.assertGreaterEqual(len(args), 7)
        self.assertEqual(args[0], "CRON_TZ=America/Toronto 0 */6 * * *")
        self.assertEqual(args[1], "agentapi")
        self.assertEqual(args[2], "new-conversation")
        self.assertIn("--model=pro", args)
        self.assertIn("--", args)

        perms = cfg.get("agent_permissions") or {}
        self.assertIn("file:///C:/Users/Anton/source/repos/Dominus", perms.get("workspace_uris") or [])
        grants = perms.get("access_grants") or []
        self.assertGreaterEqual(len(grants), 5)
        for g in grants:
            self.assertNotIn("(*)", g, f"Wildcard grant forbidden: {g}")
            self.assertNotIn("apply", g, f"Live deploy --apply must remain owner-gated: {g}")

        # Verify zero duplicate orchestrator sidecars & zero overlapping Dominus cron schedules
        dominus_sidecars = [
            p for p in sidecar_dir.glob("*/sidecar.json")
            if "dominus" in p.parent.name.lower()
        ]
        orch_sidecars = [p for p in dominus_sidecars if "orchestrator" in p.parent.name.lower()]
        self.assertEqual(len(orch_sidecars), 1)
        dominus_crons = [
            str(((json.loads(p.read_text(encoding="utf-8")).get("args") or [""])[0])).strip()
            for p in dominus_sidecars
        ]
        self.assertEqual(len(dominus_crons), len(set(dominus_crons)), f"Overlapping Dominus crons: {dominus_crons}")

    def test_08_zero_byte_lock_reclaim_and_socket_gethostname_consistency(self) -> None:
        import socket

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            lock_p = tmp_path / "orchestrator.lock"
            db = PAATaskDB(tmp_path / "paa_tasks.db")

            # Simulate process killed mid-write leaving a 0-byte lockfile older than 5s
            lock_p.write_bytes(b"")
            past = time.time() - 12.0
            os.utime(lock_p, (past, past))

            lock_recover = AtomicMissionLock(lock_p, ttl_sec=600.0, db=db)
            self.assertEqual(lock_recover.hostname, socket.gethostname())
            with lock_recover:
                self.assertTrue(lock_recover.reclaimed_stale)
                doc = json.loads(lock_p.read_text(encoding="utf-8"))
                self.assertEqual(doc["hostname"], socket.gethostname())
                self.assertEqual(doc["pid"], os.getpid())
            self.assertFalse(lock_p.exists())

    def test_09_governance_rejects_nan_inf_and_r2_live_eligibility(self) -> None:
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            ok_nf, rsn_nf, _ = evaluate_candidate_economics(
                CandidateEconomics(
                    candidate_id="BAD-NONFINITE",
                    title="Non-finite numeric input stress test",
                    strategy_regime="R0",
                    category="STRESS",
                    expected_incremental_net_profit_usd_per_day=bad_val,
                )
            )
            self.assertFalse(ok_nf)
            self.assertIn("REJECTED_NON_FINITE_NUMERIC_INPUT", rsn_nf)

        ok_r2, rsn_r2, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-R2-LIVE",
                title="Unapproved R2 directional strategy claiming live eligibility",
                strategy_regime="R2",
                category="DIRECTIONAL_SHADOW",
                expected_incremental_net_profit_usd_per_day=2.50,
                live_mandate_eligible=True,
            )
        )
        self.assertFalse(ok_r2)
        self.assertIn("REJECTED_R2_LIVE_EXECUTION_FORBIDDEN_SHADOW_ONLY", rsn_r2)

    def test_10_lp2a_entry_orchestrator_allows_clean_kmia_and_master_stop_pauses_cycle(self) -> None:
        from unittest.mock import patch
        import src.polymarket_research.riskless_protocol_v2_expansion as rpv2

        now_f = 1794828000.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Part A: Verify step_v8_lp_2a_cover_floor_orchestrator evaluates clean KMIA market 9991234
            # while skipping settled 6707503 and disputed 8888888.
            cand_p = tmp_path / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_f - 10.0,
                        "candidates": [
                            {
                                "market_id": "6707503",
                                "condition_id": "0xhist6707503",
                                "question": "Historical Nov 7 KMIA market",
                                "slug": "miami-kmia-nov-7",
                                "uma_status": "resolved",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_A",
                                "yes_token_id": "y_6707503",
                                "no_token_id": "n_6707503",
                                "rewards_min_size": 10.0,
                                "our_quote_shares": 10.0,
                                "end_ts": now_f + 10800.0,
                            },
                            {
                                "market_id": "8888888",
                                "condition_id": "0xdisp8888888",
                                "question": "Disputed weather market",
                                "slug": "disputed-weather",
                                "uma_status": "disputed",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_A",
                                "yes_token_id": "y_8888888",
                                "no_token_id": "n_8888888",
                                "rewards_min_size": 10.0,
                                "our_quote_shares": 10.0,
                                "end_ts": now_f + 10800.0,
                            },
                            {
                                "market_id": "9991234",
                                "condition_id": "0xclean9991234",
                                "question": "Miami KMIA high temp >= 82F on Nov 20?",
                                "slug": "miami-kmia-nov-20",
                                "uma_status": "none",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_A",
                                "yes_token_id": "y_9991234",
                                "no_token_id": "n_9991234",
                                "rewards_min_size": 10.0,
                                "our_quote_shares": 10.0,
                                "daily_pool_usd": 50.0,
                                "est_daily_yield_usd": 1.0,
                                "end_ts": now_f + 10800.0,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            class _ExStub:
                dry_run = True

                def get_collateral_balance(self) -> float:
                    return 214.0

            class _HarvEntryStub:
                def __init__(self, p: Path) -> None:
                    self._v8_lp_2a_candidates_path = p
                    self._v8_protocol_cfg = {"v8_lp_2a_enabled": True}
                    self.executor = _ExStub()
                    self.active_positions = {}
                    self.pending_entry_intents = {}
                    self._last_known_collateral = 214.0
                    self.total_account_equity = 264.0
                    self.live_bankroll = 214.0
                    self.dry_run = True

            evaluated_mids = []

            def _spy_eval_books(harv, cand, **kwargs):
                evaluated_mids.append(str(cand.get("market_id")))
                return False, {"reason": "SPY_STOP_BEFORE_SPLIT"}

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "paused_riskless_sleeves": [],
                    "v8_lp_2a_block_weather_markets": False,
                    "v8_lp_2a_weather_min_tte_hours": 0.0,
                    "v8_lp_2a_min_daily_pool_usd": 0.0,
                    "v8_lp_2a_min_est_daily_yield_usd": 0.0,
                },
            ), patch.object(rpv2, "evaluate_v8_lp_2a_entry_books_and_cover_floor", side_effect=_spy_eval_books):
                rpv2.step_v8_lp_2a_cover_floor_orchestrator(_HarvEntryStub(cand_p), now_ts=now_f)

            self.assertEqual(evaluated_mids, ["9991234"])

            # Part B: Verify PAA_MASTER_STOP halts DominusProfitOrchestrator.run_cycle() immediately
            aut_dir = tmp_path / "ops" / "autonomy"
            data_dir = tmp_path / "data" / "polymarket"
            paa_dir = data_dir / "paa"
            paa_dir.mkdir(parents=True, exist_ok=True)
            (paa_dir / "PAA_MASTER_STOP").write_text("STOP", encoding="utf-8")
            orch = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=aut_dir, data_dir=data_dir)
            paused_res = orch.run_cycle(sync_remote=False)
            self.assertEqual(paused_res["status"], "PAUSED_BY_MASTER_STOP")

    def test_11_gitignore_tracks_canonical_autonomy_state_and_ignores_ephemeral_locks(self) -> None:
        import subprocess

        git_bin = r"C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe"
        if not Path(git_bin).exists():
            git_bin = "git"

        must_track = [
            "ops/autonomy/state/agent_registry.json",
            "ops/autonomy/state/backlog.json",
            "ops/autonomy/state/cycle_history.json",
            "ops/autonomy/state/decisions.json",
            "ops/autonomy/state/orchestration_state.json",
            "ops/autonomy/state/performance_baseline.json",
        ]
        for rel in must_track:
            p = subprocess.run([git_bin, "check-ignore", "-q", rel], cwd=str(REPO_ROOT))
            self.assertNotEqual(p.returncode, 0, f"Canonical state file must NOT be gitignored: {rel}")

        must_ignore = [
            "ops/autonomy/state/orchestrator.lock",
            "ops/autonomy/state/supervisor_events.jsonl",
            "ops/autonomy/state/event_dedupe_index.json",
        ]
        for rel in must_ignore:
            p = subprocess.run([git_bin, "check-ignore", "-q", rel], cwd=str(REPO_ROOT))
            self.assertEqual(p.returncode, 0, f"Ephemeral lock/log file MUST be gitignored: {rel}")

    def test_12_gtc_zero_taking_amount_phantom_loss_guard_and_self_healing_reconciler(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            reconcile_zero_cash_matched_exit_closed_records,
        )

        # Part A: get_order_fill_summary MUST ignore taking_amount="0" on matched GTC SELL orders
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.client = object()
        ex.get_order_status = lambda _oid: {
            "id": _oid,
            "status": "MATCHED",
            "size_matched": "13",
            "original_size": "13",
            "price": "0.999",
            "taking_amount": "0",
            "side": "SELL",
            "order_type": "GTC",
            "asset_id": "tok_7098534",
        }
        ex.get_account_fills = lambda *_a, **_kw: []
        ex.get_onchain_erc1155_balance = lambda _tok: 0.018597  # Dust from Trade #1 > 0.01

        summ_lag = ex.get_order_fill_summary("0x6aba8576", "tok_7098534")
        self.assertIsNotNone(summ_lag)
        self.assertAlmostEqual(float(summ_lag["cash"]), 12.987, places=4)
        self.assertTrue(bool(summ_lag["cash_is_estimated"]))
        self.assertFalse(bool(summ_lag["cash_from_reported_taking"]))

        # Part B: Self-healing reconciler repairs corrupt zero-cash closed record & deduplicates colliding trade_id
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(tmp)),
                patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(tmp) / "hv_self_heal.json"),
            ):
                hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = Path(tmp) / "hv_self_heal.json"
            hv.dry_run = False
            hv.executor.dry_run = False
            hv.executor.get_account_fills = lambda tok, side=None, order_id=None, **_kw: [
                {
                    "fill_id": f"4c8652b2:{order_id}",
                    "trade_id": "4c8652b2",
                    "order_id": str(order_id),
                    "side": "SELL",
                    "size": 13.0,
                    "price": 0.999,
                    "cash": 12.987,
                    "transaction_hash": "0xe6d8835688213b45d59bdcec18538b8445d5fec5b0324c3d66663d19a24b95ce",
                    "status": "CONFIRMED",
                }
            ]
            hv.closed_positions = [
                {
                    "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
                    "box_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
                    "is_dominance_box": False,
                    "is_single_leg_lock": True,
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "token_id": "tok_7098534",
                    "notional_usd": 12.909,
                    "fee_usd": 0.0,
                    "entry_fee_asset": "USDC",
                    "filled_exit_shares": 12.9814,
                    "payout_usd": 12.9684,
                    "net_pnl_usd": 0.06,
                    "won": True,
                    "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
                },
                {
                    "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
                    "box_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
                    "is_dominance_box": False,
                    "is_single_leg_lock": True,
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "token_id": "tok_7098534",
                    "notional_usd": 12.909,
                    "fee_usd": 0.0,
                    "entry_fee_asset": "USDC",
                    "filled_exit_shares": 13.0,
                    "payout_usd": 0.0,
                    "confirmed_realized_cash": 0.0,
                    "realized_exit_cash": 0.0,
                    "net_pnl_usd": -12.91,
                    "won": False,
                    "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
                    "order_records": {
                        "0x6aba8576": {
                            "size": 13.0,
                            "matched": 13.0,
                            "cash": 0.0,
                            "confirmed_cash": 0.0,
                            "estimated_cash": 0.0,
                            "fee": 0.0,
                            "cash_is_estimated": False,
                        }
                    },
                },
            ]
            # Even BEFORE async self-heal runs, _live_sleeve_graduation_stats ignores phantom zero-cash matched exits
            c0, w0, l0, _ = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
            self.assertEqual(l0, 0)
            self.assertEqual((c0, w0), (1, 1))

            # After self-healing reconciler runs, Trade #2 is deduplicated & cryptographically restored to +$0.078 win!
            repaired_n = reconcile_zero_cash_matched_exit_closed_records(hv, now_ts=1794972000.0)
            self.assertGreaterEqual(repaired_n, 2)
            self.assertEqual(hv.closed_positions[1]["trade_id"], "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534_SEQ2")
            self.assertTrue(hv.closed_positions[1]["won"])
            self.assertAlmostEqual(hv.closed_positions[1]["payout_usd"], 12.987, places=3)
            self.assertAlmostEqual(hv.closed_positions[1]["net_pnl_usd"], 0.08, places=2)
            c1, w1, l1, pnl1 = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
            self.assertEqual((c1, w1, l1), (2, 2, 0))
            self.assertAlmostEqual(pnl1, 0.14, places=2)

            # Part C: Partial fill (6.0 of 13.0 shares) or RETRYING fill MUST NOT prematurely seal confirmed_cash!
            with (
                patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", Path(tmp)),
                patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", Path(tmp) / "hv_partial_guard.json"),
            ):
                hv_partial = PolymarketLiveHarvester(dry_run=True)
            hv_partial.state_file = Path(tmp) / "hv_partial_guard.json"
            hv_partial.dry_run = False
            hv_partial.executor.dry_run = False
            hv_partial.executor.get_account_fills = lambda tok, side=None, order_id=None, **_kw: [
                {
                    "fill_id": f"part1:{order_id}",
                    "trade_id": "part1",
                    "order_id": str(order_id),
                    "side": "SELL",
                    "size": 6.0,
                    "price": 0.999,
                    "cash": 5.994,
                    "transaction_hash": "0xpartial_tx",
                    "status": "CONFIRMED",
                }
            ]
            hv_partial.closed_positions = [
                {
                    "trade_id": "MKR_LOCK1_PARTIAL_INDEX_LAG_999",
                    "box_id": "MKR_LOCK1_PARTIAL_INDEX_LAG_999",
                    "is_dominance_box": False,
                    "is_single_leg_lock": True,
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "token_id": "tok_partial_999",
                    "notional_usd": 12.909,
                    "fee_usd": 0.0,
                    "entry_fee_asset": "USDC",
                    "filled_exit_shares": 13.0,
                    "payout_usd": 0.0,
                    "confirmed_realized_cash": 0.0,
                    "realized_exit_cash": 0.0,
                    "net_pnl_usd": -12.91,
                    "won": False,
                    "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
                    "order_records": {
                        "0xpartial_oid": {
                            "size": 13.0,
                            "matched": 13.0,
                            "cash": 0.0,
                            "confirmed_cash": 0.0,
                            "estimated_cash": 0.0,
                            "fee": 0.0,
                            "cash_is_estimated": False,
                        }
                    },
                }
            ]
            self.assertEqual(reconcile_zero_cash_matched_exit_closed_records(hv_partial, now_ts=1794972000.0), 0)
            self.assertEqual(hv_partial.closed_positions[0]["payout_usd"], 0.0)

    def test_13_opt001_batch_redemptions_opt004_open_orders_cache_and_opt005_scale_clip_sizer(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            poll_batch_redemptions_prepass,
            reconcile_v2_settled_gross_shares_and_cash_fee,
            refresh_clob_open_orders_cache_impl,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            compute_depth_adaptive_atomic_r0_clip_usd,
            evaluate_clinched_dead_leg_split_arb,
        )

        # 1. OPT-001: 3 mature AWAITING_REDEMPTION positions batch into 1 Relayer V2 call
        batch_calls_seen = []

        class _ExBatchStub:
            dry_run = False

            def attempt_onchain_batch_redemptions(self, specs):
                batch_calls_seen.append(list(specs))
                return "0xbatch_redeem_tx_1", [s["condition_id"] for s in specs]

        class _HarvRedStub:
            dry_run = False
            executor = _ExBatchStub()
            ONCHAIN_SOURCE = "POLYGON_ONCHAIN_ERC1155"
            active_positions = {
                "P1": {"condition_id": "0x" + "11" * 32, "exit_order_status": "AWAITING_REDEMPTION", "winning_shares_held": 12.0, "neg_risk": False},
                "P2": {"condition_id": "0x" + "22" * 32, "exit_order_status": "AWAITING_REDEMPTION", "winning_shares_held": 15.0, "neg_risk": False},
                "P3": {"condition_id": "0x" + "33" * 32, "exit_order_status": "AWAITING_REDEMPTION", "winning_shares_held": 10.0, "neg_risk": True},
            }

        sub_map: dict = {}
        n_batched = poll_batch_redemptions_prepass(_HarvRedStub(), sub_map, 1794972000.0)
        self.assertEqual(n_batched, 3)
        self.assertEqual(len(batch_calls_seen), 1)
        self.assertEqual(len(sub_map), 3)

        # 2. OPT-004: Real-time open-orders cache refresh (Unix LF + 10s debounce)
        with tempfile.TemporaryDirectory() as tmp:
            cache_f = Path(tmp) / "dominus_clob_open_orders_cache.json"

            class _HarvCacheStub:
                dry_run = False
                _clob_open_orders_cache_path = cache_f

            h_c = _HarvCacheStub()
            w1 = refresh_clob_open_orders_cache_impl(h_c, [{"id": "0xord1", "side": "BUY"}], now_ts=1000.0)
            w2 = refresh_clob_open_orders_cache_impl(h_c, [{"id": "0xord2", "side": "BUY"}], now_ts=1004.0)
            w3 = refresh_clob_open_orders_cache_impl(h_c, [{"id": "0xord2", "side": "BUY"}], now_ts=1012.0)
            self.assertTrue(w1)
            self.assertFalse(w2)  # Debounced within 10s
            self.assertTrue(w3)
            self.assertNotIn(b"\r\n", cache_f.read_bytes())
            self.assertEqual(json.loads(cache_f.read_text(encoding="utf-8"))[0]["id"], "0xord2")

        # 3. OPT-005: SCALE depth-adaptive R0 clip sizer scales from $20 seed cap up to 15% NAV ($40) when depth >= 1.5x
        cand_clinch = {
            "p_model": 0.99995,
            "fee_rate": 0.0,
            "condition_id": "0x" + "ab" * 32,
            "leg_a_token_id": "tok_win",
            "opp_token_id": "tok_dead",
            "expiry_ts": 2000.0,
        }
        deep_dead_bk = {"bids": [{"price": "0.02", "size": "90.0"}], "asks": [{"price": "0.04", "size": "50.0"}]}
        thin_dead_bk = {"bids": [{"price": "0.02", "size": "24.0"}], "asks": [{"price": "0.04", "size": "50.0"}]}

        p_legacy = evaluate_clinched_dead_leg_split_arb(cand_clinch, deep_dead_bk, budget_usd=100.0, now_ts=1000.0)
        p_scale_deep = evaluate_clinched_dead_leg_split_arb(
            cand_clinch, deep_dead_bk, budget_usd=100.0, now_ts=1000.0, reconciled_nav_usd=269.83
        )
        p_scale_thin = evaluate_clinched_dead_leg_split_arb(
            cand_clinch, thin_dead_bk, budget_usd=100.0, now_ts=1000.0, reconciled_nav_usd=269.83
        )
        self.assertEqual(p_legacy["shares"], 20)
        self.assertEqual(p_scale_deep["shares"], 40)  # floor(0.15 * 269.83 = 40.4745) with 90 / 1.5 = 60 depth
        self.assertEqual(p_scale_thin["shares"], 16)  # floor(24 / 1.5 = 16.0) depth-capped on thin book!
        self.assertGreater(
            compute_depth_adaptive_atomic_r0_clip_usd(budget_usd=100.0, avail_depth_usd=90.0, reconciled_nav_usd=269.83),
            40.0,
        )
        # Passing base_clip_usd > 15% NAV MUST still strictly cap at <= 15% of reconciled NAV ($40.4745)!
        self.assertLessEqual(
            compute_depth_adaptive_atomic_r0_clip_usd(
                budget_usd=150.0,
                avail_depth_usd=300.0,
                reconciled_nav_usd=269.83,
                base_clip_usd=150.0,
            ),
            round(269.83 * 0.15, 4),
        )

        # 4. SUPERSEDING R7: Clean future KMIA position reconciles V2 gross shares & is_d001_frozen_position=False
        from src.polymarket_research.detectors_complete_set_and_negrisk import is_d001_frozen_position
        class _HarvV2Stub:
            dry_run = False
            ONCHAIN_SOURCE = "POLYGON_ONCHAIN_ERC1155"

            def _wallet_token_balance(self, _tok):
                return 13.0, self.ONCHAIN_SOURCE

        clean_kmia_pos = {
            "trade_id": "MKR_KMIA_FUTURE_9998887",
            "market_id": "9998887",
            "asset": "KMIA",
            "token_id": "tok_kmia_clean",
            "umaResolutionStatus": "none",
            "entry_shares": 12.6,
            "gross_entry_shares": 13.0,
            "entry_fee_asset": "SHARES",
            "fee_usd": 0.0,
            "notional_usd": 10.4,
            "fee_rate_applied": 0.04,
            "fee_exponent_applied": 1.0,
        }
        hist_6707503_pos = {**clean_kmia_pos, "market_id": "6707503"}
        self.assertFalse(reconcile_v2_settled_gross_shares_and_cash_fee(_HarvV2Stub(), hist_6707503_pos))
        self.assertTrue(reconcile_v2_settled_gross_shares_and_cash_fee(_HarvV2Stub(), clean_kmia_pos))
        self.assertAlmostEqual(clean_kmia_pos["entry_shares"], 13.0, places=4)
        self.assertEqual(is_d001_frozen_position(clean_kmia_pos), (False, "ELIGIBLE"))
        self.assertTrue(is_d001_frozen_position(hist_6707503_pos)[0])
        self.assertTrue(is_d001_frozen_position({**clean_kmia_pos, "umaResolutionStatus": "disputed"})[0])

        # Verify MicrostructureAndPortfolioSuite preserves full $269.83 reconciled NAV & allocates clean WXSTATION:KMIA!
        from src.polymarket_research.detectors_microstructure_and_portfolio import MicrostructureAndPortfolioSuite

        mp_suite = MicrostructureAndPortfolioSuite(available_liquid_pusd=157.89, reconciled_nav_usd=269.83)
        self.assertAlmostEqual(mp_suite.optimizer.reconciled_nav_usd, 269.83, places=2)
        clean_wx_kmia_cand = {
            "candidate_id": "CLEAN_KMIA_C1_9998887",
            "family": "A",
            "sub_type": "C1_COMPLETE_SET",
            "opportunity_class": "CLASS_A",
            "event_id": "WXSTATION:KMIA",
            "canonical_event_keys": ("WXSTATION:KMIA", "MKT:9998887"),
            "market_ids": ("9998887",),
            "token_ids": ("KMIA_CLEAN_Y", "KMIA_CLEAN_N"),
            "sequential_clob_legs": 1,
            "is_atomic_or_inventory_locked": True,
            "optimal_shares": 10.0,
            "capital_required_usd": 9.70,
            "min_state_net_payoff_usd": 0.30,
            "expected_net_payoff_usd": 0.30,
            "expected_lockup_hours": 0.25,
            "worst_case_lockup_hours": 0.50,
        }
        opt_res = mp_suite.optimizer.optimize_portfolio(
            [clean_wx_kmia_cand],
            books_by_token={
                "KMIA_CLEAN_Y": {"asks": [{"price": "0.48", "size": "30.0"}], "bids": [{"price": "0.47", "size": "30.0"}]},
                "KMIA_CLEAN_N": {"asks": [{"price": "0.49", "size": "30.0"}], "bids": [{"price": "0.48", "size": "30.0"}]},
            },
        )
        self.assertEqual([s.candidate_id for s in opt_res.allocated_slices], ["CLEAN_KMIA_C1_9998887"])
        self.assertGreater(opt_res.total_allocated_capital_usd, 9.0)

    def test_14_standing_r0_graduation_unblocks_bond2_and_mkr_lock1_despite_shadow_d1_loss(self) -> None:
        from types import SimpleNamespace
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_sll_maker_r0_graduation_gate,
        )

        # Reproduces exact kraken-finland deadlock: D1_SAME_ORACLE_DOMINANCE_BOX has 1 simulated shadow loss (76W/1L)
        shadow_by_sl = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "closed": 77,
                "wins": 76,
                "losses": 1,
                "win_rate_pct": 98.7,
                "realized_pnl_t1000_usd": 338.32,
                "legging_adjusted_pnl_t1000_usd": 338.32,
            },
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY": {
                "closed": 4,
                "wins": 4,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 8.40,
            },
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER": {
                "closed": 5,
                "wins": 5,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 11.20,
            },
        }
        hv_live = SimpleNamespace(
            dry_run=False,
            enforce_standing_r0_mandate=True,
            _live_sleeve_graduation_stats=lambda _sl: (0, 0, 0, 0.0),
            _is_v5_unleashed_active=lambda: True,
        )
        rb_gov = {"standing_r0_mandate_graduation_enabled": True, "paused_riskless_sleeves": ["SOC2_EXACT_SCORE_2D_LATTICE"]}
        rcfg = {"enable_bond1_live_bridge": True}

        # 1. BOND2 Maker passes despite D1 shadow loss & closed=4 (<8)
        ok_b2, own_b2, rsn_b2 = evaluate_sll_maker_r0_graduation_gate(
            hv_live,
            {"p_model": 0.9995},
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            shadow_by_sl,
            rb_gov,
            rcfg,
            enforce_paused_mkr=True,
        )
        self.assertTrue(ok_b2, rsn_b2)
        self.assertTrue(own_b2)

        # 2. MKR_LOCK1 passes at p_model >= 0.999, but fails closed at p_model = 0.995 (< 0.999)
        ok_mlk, _, _ = evaluate_sll_maker_r0_graduation_gate(
            hv_live,
            {"p_model": 0.9992},
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            shadow_by_sl,
            rb_gov,
            rcfg,
            enforce_paused_mkr=True,
        )
        self.assertTrue(ok_mlk)
        ok_mlk_low, _, rsn_mlk_low = evaluate_sll_maker_r0_graduation_gate(
            hv_live,
            {"p_model": 0.995},
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            shadow_by_sl,
            rb_gov,
            rcfg,
            enforce_paused_mkr=True,
        )
        self.assertFalse(ok_mlk_low)
        self.assertIn("SINGLE_LEG_MAKER_NOT_GRADUATED", rsn_mlk_low)
        ok_lp2b_low, _, _ = evaluate_sll_maker_r0_graduation_gate(
            hv_live,
            {"p_model": 0.995},
            "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
            shadow_by_sl,
            rb_gov,
            rcfg,
            enforce_paused_mkr=True,
        )
        self.assertFalse(ok_lp2b_low)

        # 3. Real wallet loss (_lv_l > 0) ALWAYS fails closed immediately!
        hv_loss = SimpleNamespace(
            dry_run=False,
            enforce_standing_r0_mandate=True,
            _live_sleeve_graduation_stats=lambda _sl: (5, 4, 1, -9.50),
            _is_v5_unleashed_active=lambda: True,
        )
        ok_loss, _, _ = evaluate_sll_maker_r0_graduation_gate(
            hv_loss,
            {"p_model": 0.9999},
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            shadow_by_sl,
            rb_gov,
            rcfg,
            enforce_paused_mkr=True,
        )
        self.assertFalse(ok_loss)

        # 4. Live D1 & 0%-fee C1 boxes pass despite simulated D1 shadow loss, while losing exp_d1 (DOGE) still fails closed!
        ok_d1, own_d1, rsn_d1 = evaluate_d1_and_r0_box_graduation_gate(
            hv_live,
            {"box_cost_net": 0.985, "expiry_ts": time.time() + 600.0},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.9985,
            ft_cert_2l=False,
            by_sl_map=shadow_by_sl,
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1=rcfg,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertTrue(ok_d1, rsn_d1)
        self.assertTrue(own_d1)
        ok_doge, _, rsn_doge = evaluate_d1_and_r0_box_graduation_gate(
            hv_live,
            {"box_cost_net": 0.985, "expiry_ts": time.time() + 600.0},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="DOGE",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.9985,
            ft_cert_2l=False,
            by_sl_map=shadow_by_sl,
            by_da_map={"DOGE": {"closed": 1, "losses": 1, "legging_adjusted_pnl_t1000_usd": -2.0}},
            exp_d1={"DOGE", "HYPE"},
            rb_gov_m=rb_gov,
            rcfg_b1=rcfg,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertFalse(ok_doge)
        self.assertIn("EXPANSION_ASSET_NOT_YET_8_OF_8_GRADUATED:DOGE", rsn_doge)

    def test_15_instant_merge_r0_sizing_decoupled_35pct_while_bond_carry_stays_15pct(self) -> None:
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import check_per_event_concentration_cap
        from src.polymarket_research.stage_c_zero_loss_velocity import compute_depth_adaptive_atomic_r0_clip_usd

        # Depth-adaptive atomic R0 clip: carry/hold stays <= 15% ($40.48), instant-merge scales up to 35% ($94.45) when depth >= 1.5x
        carry_clip = compute_depth_adaptive_atomic_r0_clip_usd(
            budget_usd=120.0,
            avail_depth_usd=300.0,
            reconciled_nav_usd=269.85,
            is_instant_merge_r0=False,
        )
        instant_clip = compute_depth_adaptive_atomic_r0_clip_usd(
            budget_usd=120.0,
            avail_depth_usd=300.0,
            reconciled_nav_usd=269.85,
            is_instant_merge_r0=True,
            instant_merge_nav_pct=0.35,
        )
        self.assertAlmostEqual(carry_clip, 40.48, places=2)
        self.assertAlmostEqual(instant_clip, 94.45, places=2)

        # Event concentration cap: BOND2 carry stays at ~15% ($40.48), while instant-merge C1 & pure-cash NR2 get 35% ($94.45)
        harv = SimpleNamespace(
            dry_run=False,
            enforce_event_concentration_cap=True,
            _last_known_collateral=269.85,
            active_positions={},
            pending_entry_intents={},
            executor=None,
        )
        _, _, rem_b2, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EVT_NBA_1", "market_id": "8801", "box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"},
            market_ids=["8801"],
            now_ts=1_795_000_000.0,
        )
        _, _, rem_c1, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EVT_C1_1", "market_id": "8802", "box_type": "COMPLETE_SET", "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET"},
            market_ids=["8802"],
            now_ts=1_795_000_000.0,
        )
        _, _, rem_nr2, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EVT_NR2_1", "market_id": "8803", "box_type": "NEGRISK_CONVERT", "convert_mode": "NR2_PURE_CASH_CONVERT"},
            market_ids=["8803"],
            now_ts=1_795_000_000.0,
        )
        self.assertLessEqual(rem_b2, 40.50)
        self.assertAlmostEqual(rem_c1, 94.45, places=2)
        self.assertAlmostEqual(rem_nr2, 94.45, places=2)
        # Fee-bearing C1 and cross-condition partitions must NOT get 35% instant-merge cap!
        _, _, rem_c1_fee, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EVT_C1_FEE", "market_id": "8804", "box_type": "COMPLETE_SET", "sleeve_source": "C1_BINARY_COMPLETE_SET", "leg_a_fee_rate": 0.07, "leg_a_condition_id": "0x11", "leg_b_condition_id": "0x11"},
            market_ids=["8804"],
            now_ts=1_795_000_000.0,
        )
        _, _, rem_c1_xcond, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EVT_C1_XCOND", "box_type": "COMPLETE_SET", "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET", "leg_a_condition_id": "0x11", "leg_b_condition_id": "0x22"},
            market_ids=["8805", "8806"],
            now_ts=1_795_000_000.0,
        )
        self.assertLessEqual(rem_c1_fee, 40.50)
        self.assertLessEqual(rem_c1_xcond, 40.50)

    def test_16_v10_inventory_backed_v2_maker_bridge_and_exact_v2_ws_pair_hydration(self) -> None:
        from types import SimpleNamespace
        from src.polymarket_research.full_throttle_pipeline import (
            ActionLeg,
            ActionType,
            CandidateStructure,
            DormantOpportunityEntry,
            DormantOpportunityStore,
            HarvesterCandidateBridge,
            InstrumentOrderBook,
            InventoryHolding,
            StateSpaceBuilder,
            UniversalArbVerifier,
            VerificationConfig,
            coerce_to_pipeline_record,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            eval_ws_c1_complete_set_impl,
            hydrate_dormant_ws_near_arb_pairs_impl,
        )
        from src.polymarket_research.synthetic_maker_quoter import is_maker_anchor_live_permitted

        now = 1_795_000_000.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Part A: DormantOpportunityStore exports <=75bps near-arbs with pair_specs & hydrates Harvester _c1_pair_by_tok
            bks = {
                "tok_y": InstrumentOrderBook.from_raw(
                    "tok_y",
                    {"bids": [{"price": "0.48", "size": "60"}], "asks": [{"price": "0.49", "size": "60"}]},
                    market_id="m_v2",
                    condition_id="0x" + "ab" * 32,
                    outcome_label="YES",
                    fee_rate_bps=700.0,
                    fee_exponent=1.0,
                    tick_size=0.01,
                    min_order_size=5.0,
                    enable_order_book=True,
                    book_timestamp_sec=now,
                ),
                "tok_n": InstrumentOrderBook.from_raw(
                    "tok_n",
                    {"bids": [{"price": "0.49", "size": "60"}], "asks": [{"price": "0.50", "size": "60"}]},
                    market_id="m_v2",
                    condition_id="0x" + "ab" * 32,
                    outcome_label="NO",
                    fee_rate_bps=700.0,
                    fee_exponent=1.0,
                    tick_size=0.01,
                    min_order_size=5.0,
                    enable_order_book=True,
                    book_timestamp_sec=now,
                ),
            }
            d_store = DormantOpportunityStore(td_p / "dormant.json")
            d_store.entries["DORM_V2_1"] = DormantOpportunityEntry.from_dict(
                {
                    "candidate_id": "DORM_V2_1",
                    "family_code": "A",
                    "sub_type": "C1_COMPLETE_SET",
                    "title_summary": "BTC V2 Fee Wall Pair",
                    "market_ids": ["m_v2"],
                    "event_ids": ["ev_v2"],
                    "instrument_ids": ["tok_y", "tok_n"],
                    "status": "DORMANT",
                    "dormant_reason": "TAKER_FEE_DRAG",
                    "gap_to_breakeven_bps": 22.0,
                    "first_stored_ts": now - 30.0,
                    "last_checked_ts": now,
                }
            )
            rescan_p = td_p / "dormant_fast_rescan_tokens.json"
            toks_out = d_store.export_fast_rescan_tokens(
                rescan_p,
                typed_books=bks,
                market_meta_by_id={"m_v2": {"conditionId": "0x" + "ab" * 32, "endDate": "2026-12-01T00:00:00Z"}},
                now_ts=now,
            )
            self.assertEqual(toks_out, ["tok_y", "tok_n"])
            harv_ws = SimpleNamespace(dormant_fast_rescan_path=rescan_p, dry_run=True, live_bankroll=269.85, active_positions={}, pending_entry_intents={})
            added = hydrate_dormant_ws_near_arb_pairs_impl(harv_ws, now_ts=now, path=rescan_p)
            self.assertEqual(added, 1)
            self.assertIn("tok_y", harv_ws._c1_pair_by_tok)
            self.assertAlmostEqual(harv_ws._c1_pair_by_tok["tok_y"]["fee_rate"], 0.07, places=4)

            # Part B: Exact V2 share-haircut math in eval_ws_c1_complete_set_impl rejects false linear-fee arbs & computes net/gross shares!
            harv_ws._c1_pair_by_tok["tok_y"]["fee_rate"] = 0.072
            harv_ws._c1_pair_by_tok["tok_y"]["expiry_ts"] = now + 1800.0
            ws_false = eval_ws_c1_complete_set_impl(
                harv_ws,
                "tok_y",
                bk_tok={"asks": [{"price": "0.481", "size": "40"}]},
                bk_other={"asks": [{"price": "0.481", "size": "40"}]},
                now_ts=now,
            )
            self.assertIsNone(ws_false, "Exact V2 share-haircut cost 0.99930 > 0.9985 cap must reject!")
            ws_true = eval_ws_c1_complete_set_impl(
                harv_ws,
                "tok_y",
                bk_tok={"asks": [{"price": "0.470", "size": "40"}]},
                bk_other={"asks": [{"price": "0.470", "size": "40"}]},
                now_ts=now + 5.0,
            )
            self.assertIsNotNone(ws_true)
            self.assertLess(ws_true["shares"], 40)
            self.assertGreater(ws_true["leg_a_gross_shares"], float(ws_true["shares"]))

            # Part C: True R0 pre-held inventory-backed postOnly Maker completion (USE_INVENTORY + BUY_CLOB is_maker=True) bridges cleanly on V2 market,
            # while unhedged 2-leg bounded_cover_floor_verified fails closed under riskless_only_mode=True!
            perm_bf, _ = is_maker_anchor_live_permitted(
                "C1_BINARY_COMPLETE_SET",
                {"enable_v10_bounded_floor_maker_completion": True},
                bounded_cover_floor_verified=True,
                riskless_only_mode=True,
            )
            self.assertFalse(perm_bf)

            struct_inv = CandidateStructure(
                candidate_id="L1B_RESTING_V2_1",
                family="L",
                legs=(
                    ActionLeg(action_type=ActionType.USE_INVENTORY, instrument_id="tok_y", market_id="m_v2", label="YES"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tok_n", market_id="m_v2", label="NO", is_maker=True, maker_price=0.49),
                    ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("tok_y", "tok_n"), market_id="m_v2"),
                ),
                states=StateSpaceBuilder.binary_complete_set_states("tok_y", "tok_n"),
                expected_lockup_hours=0.25,
                worst_case_lockup_hours=0.25,
                rule_verified=True,
            )
            holdings_v2 = {
                "tok_y": InventoryHolding(
                    instrument_id="tok_y",
                    shares=30.0,
                    market_id="m_v2",
                    condition_id="0x" + "ab" * 32,
                    cost_basis_per_share=0.49,
                    mark_bid_per_share=0.48,
                )
            }
            ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=100.0, reconciled_nav_usd=269.85, now_ts=now))
            rec_inv = coerce_to_pipeline_record(
                {"candidate_id": "L1B_RESTING_V2_1", "family": "L", "sub_type": "L1B_RESTING_MAKER_COMPLETION", "structure": struct_inv},
                verifier=ver,
                books=bks,
                holdings=holdings_v2,
            )
            cand_out_p = td_p / "cands.jsonl"
            hb_inv = HarvesterCandidateBridge(
                candidates_jsonl_path=cand_out_p,
                dedupe_state_path=td_p / "dedupe.json",
            )
            em_inv = hb_inv.emit_verified_candidates(
                [rec_inv],
                bks,
                market_meta_by_id={"m_v2": {"conditionId": "0x" + "ab" * 32, "endDate": "2026-11-18T12:00:00Z"}},
                fallback_reconciled_nav_usd=269.85,
                now_ts=now,
            )
            self.assertEqual(em_inv["candidates_emitted_this_cycle"], 1)
            emitted_row = json.loads(cand_out_p.read_text(encoding="utf-8").strip())
            self.assertEqual(emitted_row["box_type"], "SINGLE_LEG_MAKER_LOCK")

    def test_17_permanent_finland_geography_and_passive_stage_g_constraints_enforced(self) -> None:
        # 1. Geo-blocked UK / EU migration proposals are deterministically rejected
        ok_uk, rsn_uk, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-GEO-1",
                title="Migrate live harvester from kraken-finland to eu-west-2 London VM for 1ms latency",
                strategy_regime="INFRA",
                category="LATENCY",
                expected_incremental_net_profit_usd_per_day=5.0,
            )
        )
        self.assertFalse(ok_uk)
        self.assertIn("REJECTED_FORBIDDEN_GEOBLOCKED_REGION_MIGRATION", rsn_uk)

        # 2. Restarting/modifying polymarket-cross-venue-shadow.service during 168h Stage G is rejected
        ok_xv, rsn_xv, _ = evaluate_candidate_economics(
            CandidateEconomics(
                candidate_id="BAD-XV-1",
                title="Restart polymarket-cross-venue-shadow.service to tweak polling interval",
                strategy_regime="INFRA",
                category="CROSS_VENUE",
                expected_incremental_net_profit_usd_per_day=1.0,
            )
        )
        self.assertFalse(ok_xv)
        self.assertIn("REJECTED_STAGE_G_CROSS_VENUE_INTERFERENCE", rsn_xv)

    def test_18_p1_p5_negrisk_ws_presub_fifo_rebate_ranking_and_elastic_c1_depth(self) -> None:
        from types import SimpleNamespace
        from src.polymarket_research.full_throttle_pipeline import (
            DormantOpportunityEntry,
            DormantOpportunityStore,
            InstrumentOrderBook,
        )
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            desired_market_ws_tokens_impl,
            enforce_elastic_c1_live_depth_walk,
            hydrate_dormant_ws_near_arb_pairs_impl,
            score_live_candidate_velocity_ev,
        )

        now = 1_795_020_000.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1. P1 + P5: Dormant export ranks 0%-fee <=35bps pairs ahead of wider V2 pairs AND exports multi-market negrisk_specs
            bks = {
                "tok_v2_y": InstrumentOrderBook.from_raw(
                    "tok_v2_y", {"bids": [{"price": "0.47", "size": "40"}], "asks": [{"price": "0.49", "size": "40"}]},
                    market_id="m_v2_wide", condition_id="0x" + "11" * 32, outcome_label="YES", fee_rate_bps=700.0, book_timestamp_sec=now,
                ),
                "tok_v2_n": InstrumentOrderBook.from_raw(
                    "tok_v2_n", {"bids": [{"price": "0.48", "size": "40"}], "asks": [{"price": "0.50", "size": "40"}]},
                    market_id="m_v2_wide", condition_id="0x" + "11" * 32, outcome_label="NO", fee_rate_bps=700.0, book_timestamp_sec=now,
                ),
                "tok_zf_y": InstrumentOrderBook.from_raw(
                    "tok_zf_y", {"bids": [{"price": "0.49", "size": "40"}], "asks": [{"price": "0.50", "size": "40"}]},
                    market_id="m_zf_tight", condition_id="0x" + "22" * 32, outcome_label="YES", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
                "tok_zf_n": InstrumentOrderBook.from_raw(
                    "tok_zf_n", {"bids": [{"price": "0.49", "size": "40"}], "asks": [{"price": "0.501", "size": "40"}]},
                    market_id="m_zf_tight", condition_id="0x" + "22" * 32, outcome_label="NO", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
                "tok_nr_n1": InstrumentOrderBook.from_raw(
                    "tok_nr_n1", {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.49", "size": "50"}]},
                    market_id="m_nr_1", condition_id="0x" + "31" * 32, outcome_label="NO", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
                "tok_nr_n2": InstrumentOrderBook.from_raw(
                    "tok_nr_n2", {"bids": [{"price": "0.49", "size": "50"}], "asks": [{"price": "0.50", "size": "50"}]},
                    market_id="m_nr_2", condition_id="0x" + "32" * 32, outcome_label="NO", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
            }
            d_store = DormantOpportunityStore(td_p / "dormant_p1.json")
            d_store.entries["D_V2_WIDE"] = DormantOpportunityEntry.from_dict({
                "candidate_id": "D_V2_WIDE", "family_code": "A", "sub_type": "C1_COMPLETE_SET", "title_summary": "Wide V2",
                "market_ids": ["m_v2_wide"], "event_ids": ["ev1"], "instrument_ids": ["tok_v2_y", "tok_v2_n"],
                "status": "DORMANT", "dormant_reason": "TAKER_FEE_DRAG", "gap_to_breakeven_bps": 45.0,
                "first_stored_ts": now - 20.0, "last_checked_ts": now,
            })
            d_store.entries["D_ZF_TIGHT"] = DormantOpportunityEntry.from_dict({
                "candidate_id": "D_ZF_TIGHT", "family_code": "A", "sub_type": "C1_COMPLETE_SET", "title_summary": "Tight 0% Fee",
                "market_ids": ["m_zf_tight"], "event_ids": ["ev2"], "instrument_ids": ["tok_zf_y", "tok_zf_n"],
                "status": "DORMANT", "dormant_reason": "NEAR_ARB", "gap_to_breakeven_bps": 10.0,
                "first_stored_ts": now - 20.0, "last_checked_ts": now,
            })
            d_store.entries["D_NR2_MULTI"] = DormantOpportunityEntry.from_dict({
                "candidate_id": "D_NR2_MULTI", "family_code": "C", "sub_type": "NR2_PURE_CASH_CONVERT", "title_summary": "NegRisk 2-Market",
                "market_ids": ["m_nr_1", "m_nr_2"], "event_ids": ["ev_nr"], "instrument_ids": ["tok_nr_n1", "tok_nr_n2"],
                "status": "DORMANT", "dormant_reason": "NEAR_ARB", "gap_to_breakeven_bps": 12.0,
                "first_stored_ts": now - 20.0, "last_checked_ts": now,
            })
            rescan_p = td_p / "dormant_fast_rescan_tokens.json"
            toks = d_store.export_fast_rescan_tokens(
                rescan_p,
                typed_books=bks,
                market_meta_by_id={
                    "m_v2_wide": {"conditionId": "0x" + "11" * 32, "endDate": "2026-12-01T00:00:00Z"},
                    "m_zf_tight": {"conditionId": "0x" + "22" * 32, "endDate": "2026-12-01T00:00:00Z"},
                    "m_nr_1": {"conditionId": "0x" + "31" * 32, "negRiskMarketID": "0x" + "99" * 32, "endDate": "2026-12-01T00:00:00Z"},
                    "m_nr_2": {"conditionId": "0x" + "32" * 32, "negRiskMarketID": "0x" + "99" * 32, "endDate": "2026-12-01T00:00:00Z"},
                },
                now_ts=now,
            )
            self.assertEqual(toks[:2], ["tok_zf_y", "tok_zf_n"], "0%-fee tight <=35bps pair must rank #1!")
            payload_doc = json.loads(rescan_p.read_text(encoding="utf-8"))
            self.assertEqual(len(payload_doc.get("negrisk_specs") or []), 1)

            harv_ws = SimpleNamespace(
                dormant_fast_rescan_path=rescan_p,
                dry_run=True,
                live_bankroll=271.27,
                active_positions={},
                pending_entry_intents={},
                _active_maker_orders={},
                _recent_candidate_ws_tokens={"tok_recent_nr_yes": now + 120.0},
            )
            hydrate_dormant_ws_near_arb_pairs_impl(harv_ws, now_ts=now, path=rescan_p)
            self.assertIn("tok_nr_n1", harv_ws._nr_ws_watch_tokens)
            self.assertIn("tok_nr_n2", harv_ws._nr_ws_watch_tokens)
            desired = desired_market_ws_tokens_impl(harv_ws, now_ts=now)
            self.assertIn("tok_nr_n1", desired)
            self.assertIn("tok_recent_nr_yes", desired)

            # 2. P1: _record_candidate_ws_and_prewarm extracts NR_M1 dead_seed_legs + surviving_yes_legs + liquid_yes_sells
            with (
                patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", td_p),
                patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", td_p / "live_harvester_state.json"),
            ):
                hv = PolymarketLiveHarvester(dry_run=True)
                hv.state_file = td_p / "live_harvester_state.json"
            prewarmed: list[str] = []
            hv._pos_market_ws = SimpleNamespace(subscribe_tokens_immediate=lambda ts: prewarmed.extend(ts))
            hv._record_candidate_ws_and_prewarm({
                "box_type": "NEGRISK_CONVERT",
                "dead_seed_legs": [{"no_token": "nr_dead_no_1"}, {"no_token": "nr_dead_no_2"}],
                "surviving_yes_legs": [{"yes_token": "nr_surv_yes_1"}],
                "liquid_yes_sells": [{"yes_token": "nr_liq_yes_2"}],
            }, now)
            for expected_tok in ("nr_dead_no_1", "nr_dead_no_2", "nr_surv_yes_1", "nr_liq_yes_2"):
                self.assertIn(expected_tok, hv._recent_candidate_ws_tokens)
                self.assertIn(expected_tok, prewarmed)

            # 3. P1: FIFO Rank #1 + V2 maker rebate scores strictly higher than non-FIFO / zero-rebate equivalent
            base_mkr = {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "anchor_bid_px": 0.992,
                "p_model": 1.0,
                "expiry_ts": now + 1800.0,
            }
            sc_deep_no_reb = score_live_candidate_velocity_ev({**base_mkr, "queue_ahead_usd": 45.0, "maker_rebate_ps": 0.0}, True, now)
            sc_fifo1_reb = score_live_candidate_velocity_ev(
                {**base_mkr, "queue_ahead_usd": 0.0, "fifo_rank1": True, "maker_rebate_ps": 0.0005}, True, now
            )
            self.assertGreater(sc_fifo1_reb, sc_deep_no_reb * 1.35)

            # 4. P5: enforce_elastic_c1_live_depth_walk honors 1.35x floor -> 20 shares on 30-share 0%-fee C1 book (instead of 10 at 2.0x)
            bk_30 = {"asks": [{"price": "0.49", "size": "30.0"}], "bids": [{"price": "0.48", "size": "30.0"}]}
            c1_walk = enforce_elastic_c1_live_depth_walk(
                avail_a=30.0,
                avail_b=30.0,
                bk_a=bk_30,
                bk_b=bk_30,
                target_budget=25.0,
                fr_a=0.0,
                fr_b=0.0,
                fe_a=1.0,
                fe_b=1.0,
                cap_net=0.995,
                px_a_lim=0.49,
                px_b_lim=0.49,
                sh_req=25.0,
                sh_a_gross=25.0,
                sh_b_gross=25.0,
                fresh_box_net=0.98,
                is_real_clob_d1=True,
            )
            self.assertTrue(c1_walk["ok"])
            self.assertEqual(int(c1_walk["sh_req"]), 24)  # floor(30 / 1.25) = 24 shares matching config 1.25x L2 depth (vs 20 at 1.5x)

    def test_19_p2_p3_p4_sll_scarcity_wiring_nr2_bridge_and_backlog_seed_merge(self) -> None:
        from types import SimpleNamespace
        from src.polymarket_research.full_throttle_pipeline import (
            ActionLeg,
            ActionType,
            CandidateStructure,
            FullThrottlePipeline,
            HarvesterCandidateBridge,
            InstrumentOrderBook,
            OperatingCycleType,
            PipelineConfig,
            UniversalArbVerifier,
            VerificationConfig,
            coerce_to_pipeline_record,
        )
        from src.polymarket_research.universal_arb_verifier import StateSpec
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import compute_sll_entry_budget

        now = 1_795_020_000.0
        rb = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}) or {})
        self.assertTrue(bool(rb.get("scale_scarcity_topup_enabled")))

        # 1. P2: Active-ask SLL scarcity top-up reaches $32.00 Mandate ceiling, while 0-ask / unverified fails closed at $13.00
        hv_scale = SimpleNamespace(
            dry_run=False,
            executor=SimpleNamespace(dry_run=False, client=object()),
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            enforce_bond1_smart_queue=False,
            _is_v5_unleashed_active=lambda: True,
            _current_equity_tier="SCALE",
            max_exposure=271.27,
            active_positions={},
            pending_entry_intents={},
            _prepost_sll_reserved_usd={},
        )
        gsn = {"riskless_boxes": rb, "directional": {"riskless_only_mode": True}}
        bud_zask, _, _ = compute_sll_entry_budget(
            hv_scale, "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "m_zask", 271.27, True, True, rb, {}, gsn, 1800.0, now,
            active_passing_event_count=2, has_active_asks=False, ask_depth_usd=0.0,
        )
        bud_unver, _, _ = compute_sll_entry_budget(
            hv_scale, "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "m_unv", 271.27, True, True, rb, {}, gsn, 1800.0, now,
            active_passing_event_count=2,
        )
        bud_active, _, _ = compute_sll_entry_budget(
            hv_scale, "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "m_act", 271.27, True, True, rb, {}, gsn, 1800.0, now,
            active_passing_event_count=2, has_active_asks=True, ask_depth_usd=80.0,
        )
        # PCL-038: At nav=271.27 (>260.0), zero-ask (~$13.40) and active-ask (~$33.08) scale concavely <= D-007 $40.69 cap
        self.assertLessEqual(bud_zask, 13.50)
        self.assertLess(bud_zask, bud_active)
        self.assertLessEqual(bud_unver, 13.50)
        self.assertLess(bud_unver, bud_active)
        self.assertAlmostEqual(bud_active, 33.08, places=2)

        # 2. P3: Pure-cash NEGRISK_CONVERT bridges up to 35% NAV (~$94.94 at $271.27), while NEGRISK_2LEG stays <= 15% NAV (~$40.69)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bks_nr = {
                "nr_no_a": InstrumentOrderBook.from_raw(
                    "nr_no_a", {"bids": [{"price": "0.48", "size": "150"}], "asks": [{"price": "0.49", "size": "150"}]},
                    market_id="mnr_a", condition_id="0x" + "a1" * 32, outcome_label="NO", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
                "nr_no_b": InstrumentOrderBook.from_raw(
                    "nr_no_b", {"bids": [{"price": "0.48", "size": "150"}], "asks": [{"price": "0.49", "size": "150"}]},
                    market_id="mnr_b", condition_id="0x" + "b2" * 32, outcome_label="NO", fee_rate_bps=0.0, book_timestamp_sec=now,
                ),
            }
            states_nr = (
                StateSpec(state_id="S_A", instrument_payouts={"nr_no_b": 1.0}, probability=0.33, description="A wins"),
                StateSpec(state_id="S_B", instrument_payouts={"nr_no_a": 1.0}, probability=0.33, description="B wins"),
                StateSpec(state_id="S_C", instrument_payouts={"nr_no_a": 1.0, "nr_no_b": 1.0, "nr_yes_c": 1.0}, probability=0.34, description="C wins"),
            )
            struct_conv = CandidateStructure(
                candidate_id="NR2_PURE_CASH_1",
                family="C",
                legs=(
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="nr_no_a", market_id="mnr_a", label="NO"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="nr_no_b", market_id="mnr_b", label="NO"),
                    ActionLeg(
                        action_type=ActionType.NEGRISK_CONVERT,
                        burned_no_instrument_ids=("nr_no_a", "nr_no_b"),
                        minted_yes_instrument_ids=("nr_yes_c",),
                        market_id="mnr_a",
                    ),
                ),
                states=states_nr,
                expected_lockup_hours=0.02,
                worst_case_lockup_hours=0.05,
                rule_verified=True,
                is_exhaustive_partition=True,
                is_mutually_exclusive=True,
            )
            struct_hold = CandidateStructure(
                candidate_id="NR_2LEG_HOLD_1",
                family="C",
                legs=(
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="nr_no_a", market_id="mnr_a", label="NO"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="nr_no_b", market_id="mnr_b", label="NO"),
                ),
                states=states_nr,
                expected_lockup_hours=2.0,
                worst_case_lockup_hours=4.0,
                rule_verified=True,
            )
            ver_nr = UniversalArbVerifier(VerificationConfig(max_budget_usd=120.0, reconciled_nav_usd=271.27, now_ts=now))
            rec_conv = coerce_to_pipeline_record(
                {"candidate_id": "NR2_PURE_CASH_1", "family": "C", "sub_type": "NR2_PURE_CASH_CONVERT", "structure": struct_conv},
                verifier=ver_nr, books=bks_nr,
            )
            rec_hold = coerce_to_pipeline_record(
                {"candidate_id": "NR_2LEG_HOLD_1", "family": "C", "sub_type": "XV_SUBSET_NO_2LEG_BOX", "structure": struct_hold},
                verifier=ver_nr, books=bks_nr,
            )
            nr_meta = {
                "mnr_a": {"conditionId": "0x" + "a1" * 32, "negRisk": True, "negRiskMarketID": "0x" + "cc" * 32, "questionIndex": 0, "endDate": "2026-12-01T00:00:00Z"},
                "mnr_b": {"conditionId": "0x" + "b2" * 32, "negRisk": True, "negRiskMarketID": "0x" + "cc" * 32, "questionIndex": 1, "endDate": "2026-12-01T00:00:00Z"},
            }
            import inspect
            cand_nr_p = td_p / "nr_cands.jsonl"
            hb_nr = HarvesterCandidateBridge(
                candidates_jsonl_path=cand_nr_p,
                dedupe_state_path=td_p / "nr_ded.json",
                live_harvester_state_path=td_p / "empty_hv_state.json",
            )
            self.assertEqual(inspect.signature(hb_nr.emit_verified_candidates).parameters["max_maker_locks_per_cycle"].default, 10)
            hb_nr.emit_verified_candidates([rec_conv, rec_hold], bks_nr, market_meta_by_id=nr_meta, fallback_reconciled_nav_usd=271.27, now_ts=now)
            rows_nr = [json.loads(ln) for ln in cand_nr_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            by_bt = {r["box_type"]: r for r in rows_nr}
            self.assertIn("NEGRISK_CONVERT", by_bt)
            self.assertIn("NEGRISK_2LEG", by_bt)
            self.assertGreater(by_bt["NEGRISK_CONVERT"]["shares"], 80)  # 35% NAV (~$94.94 / 0.98 = 96 sh)
            self.assertLessEqual(by_bt["NEGRISK_2LEG"]["shares"], 42)   # 15% NAV (~$40.69 / 0.98 = 41 sh)

            # 3. P4A: DominusProfitOrchestrator.load_backlog() merges OPT-009..OPT-014 seeds into pre-existing stale backlog.json
            aut_dir = td_p / "ops" / "autonomy"
            st_dir = aut_dir / "state"
            st_dir.mkdir(parents=True, exist_ok=True)
            (st_dir / "backlog.json").write_text(
                json.dumps([
                    {"item_id": "OPT-007", "title": "Old OPT-007", "category": "SIZING", "strategy_regime": "R0", "status": "READY"},
                ]),
                encoding="utf-8",
            )
            orch_m = DominusProfitOrchestrator(REPO_ROOT, autonomy_dir=aut_dir, data_dir=td_p / "data")
            merged_bl = {it["item_id"]: it for it in orch_m.load_backlog()}
            for done_id in ("OPT-007", "OPT-009", "OPT-010", "OPT-011", "OPT-012", "OPT-013", "OPT-014", "OPT-017"):
                self.assertIn(done_id, merged_bl)
                self.assertEqual(merged_bl[done_id]["status"], "VERIFIED_COMPLETE")

            # 4. P4B: _select_tokens_for_book_poll injects open-position + binary-complement tokens into Tier (i)
            eng = FullThrottlePipeline(PipelineConfig(output_dir=td_p / "ft_out", max_book_tokens_fast_cycle=20))
            polled, poll_stats = eng._select_tokens_for_book_poll(
                events=[{
                    "id": "ev_open",
                    "markets": [{"id": "m_open_1", "clobTokenIds": '["tok_open_yes","tok_open_no_comp"]', "volume24hr": 10.0}],
                }],
                cycle_type=OperatingCycleType.FAST_CYCLE,
                now_ts=now,
                portfolio_state={
                    "active_positions": {
                        "POS_OPEN_1": {"token_id": "tok_open_yes", "market_id": "m_open_1", "notional_usd": 12.0}
                    }
                },
            )
            self.assertEqual(polled[:2], ["tok_open_yes", "tok_open_no_comp"])
            self.assertTrue(isinstance(poll_stats, dict) and sum(poll_stats.values()) >= 2)

    def test_20_v10_3_pcl016_d1_elastic_unwind_trim_sll_queue_hold_stalk_repeg_and_uma_oo_state(self) -> None:
        from types import SimpleNamespace
        from unittest import mock
        from src.polymarket_research.full_throttle_pipeline import HarvesterCandidateBridge, InstrumentOrderBook
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            check_per_event_concentration_cap,
            emit_single_leg_maker_lock_cand_impl,
            eval_sll_live_book_poll,
            passes_uma_bond_dispute_guard,
            prepare_sll_stalk_guard,
            sync_sll_ample_idle_cash_hold,
            trim_d1_walk_to_unwind_bid_depth,
            verify_cross_market_2leg_unwind_bid_depth,
        )
        from src.polymarket_research.same_oracle_dominance_box import walk_equal_shares_dominance_box

        now = round(time.time(), 1)

        # 1. Elastic D1 unwind-bid-depth down-snapping: $22 SCALE walk (23 sh) trims to 11 sh on XAU 11-sh unwind book instead of rejecting!
        bk_a_xau = {
            "bids": [{"price": "0.46", "size": "30.0"}],
            "asks": [{"price": "0.47", "size": "30.0"}],
        }
        bk_b_xau = {
            "bids": [{"price": "0.45", "size": "11.5"}, {"price": "0.30", "size": "40.0"}],
            "asks": [{"price": "0.47", "size": "30.0"}],
        }
        w_raw = walk_equal_shares_dominance_box(
            bk_a_xau["asks"], bk_b_xau["asks"], target_budget_usd=22.0,
            fee_rate_a=0.0, fee_rate_b=0.0, max_box_cost_net=0.985,
        )
        self.assertGreater(w_raw["shares"], 20)
        self.assertEqual(
            verify_cross_market_2leg_unwind_bid_depth(bk_a_xau, bk_b_xau, w_raw["shares"], 0.47, 0.47),
            "FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH",
        )
        w_trimmed = trim_d1_walk_to_unwind_bid_depth(
            bk_a_xau, bk_b_xau, w_raw, target_budget=22.0,
            fr_a=0.0, fr_b=0.0, fe_a=1.0, fe_b=1.0, live_walk_cap=0.985,
        )
        self.assertEqual(w_trimmed["shares"], 11)
        self.assertIsNone(
            verify_cross_market_2leg_unwind_bid_depth(bk_a_xau, bk_b_xau, w_trimmed["shares"], 0.47, 0.47)
        )
        # Dust 2-share (<5 sh) unwind bid still rejects cleanly!
        bk_b_dust = {"bids": [{"price": "0.45", "size": "2.0"}], "asks": [{"price": "0.47", "size": "30.0"}]}
        w_dust = trim_d1_walk_to_unwind_bid_depth(
            bk_a_xau, bk_b_dust, w_raw, target_budget=22.0,
            fr_a=0.0, fr_b=0.0, fe_a=1.0, fe_b=1.0, live_walk_cap=0.985,
        )
        self.assertEqual(
            verify_cross_market_2leg_unwind_bid_depth(bk_a_xau, bk_b_dust, w_dust["shares"], 0.47, 0.47),
            "FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH",
        )

        # 2. 0.01-tick $0.99 ceiling AND ample idle cash hold resting 0%-fee BOND1 trap past 20s without self-canceling!
        c_mono = time.monotonic()
        cand_01 = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 1.0,
            "posted_shares": 13.0,
            "_posted_mono": c_mono - 45.0,
            "_matched_notional_usd": 0.0,
        }
        act_01, _, _, msg_01 = eval_sll_live_book_poll(
            {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
            {"bids": [{"price": "0.99", "size": "80.0"}], "asks": [], "minimum_tick_size": "0.01"},
            cand_01, 0.99, 0.94, 0.996, 0.008, 0.01, True, False, 0, 350.0, 15.0, now + 3600.0, None, collat_usd=271.27,
        )
        self.assertEqual(act_01, "OK", msg_01)
        self.assertFalse(cand_01.get("_dry_skip_renew", True))

        hv_idle = SimpleNamespace(dry_run=False, _last_known_collateral=247.44, pending_entry_intents={"I1": {"reserved_usd": 12.90}})
        cand_idle: dict = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "posted_shares": 13.0, "_posted_mono": c_mono - 45.0}
        self.assertTrue(sync_sll_ample_idle_cash_hold(hv_idle, cand_idle, 247.44, {}, {}, False, False))
        act_idle, _, _, _ = eval_sll_live_book_poll(
            {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
            {"bids": [{"price": "0.994", "size": "70.0"}], "asks": [], "minimum_tick_size": "0.001"},
            cand_idle, 0.994, 0.94, 0.996, 0.008, 0.001, True, False, 0, 350.0, 15.0, now + 3600.0, None, collat_usd=271.27,
        )
        self.assertEqual(act_idle, "OK")
        self.assertFalse(cand_idle.get("_dry_skip_renew", True))

        # 3. Authorized in-flight bluff-call re-peg (_bond1_repost_count=2 <= _max_outbid_repegs=2) is NOT self-vetoed by EVENT_STALKER_COOLDOWN,
        # while a fresh sibling market (_bond1_repost_count=0) on the same event IS still blocked!
        hv_stalk = SimpleNamespace(
            dry_run=False,
            enforce_event_concentration_cap=True,
            _last_known_collateral=247.44,
            active_positions={},
            pending_entry_intents={},
            _sll_stalk_strikes={},
            _sll_event_stalk_until={},
        )
        cand_repeg = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "expiry_ts": now + 1800.0,
            "p_model": 1.0,
            "min_maker_edge": 0.0020,
            "event_id": "evt_7120462",
            "leg_a_market_id": "7120462",
        }
        prepare_sll_stalk_guard(hv_stalk, "DK_7120462", cand_repeg, 1, 1.2, 3, 15.0, now, is_outbid_now=True, buried_since_mono=None)
        self.assertEqual(cand_repeg["_max_outbid_repegs"], 2)
        cand_repeg_step2 = {**cand_repeg, "_bond1_repost_count": 2}
        ok_repeg, rsn_repeg, _, _ = check_per_event_concentration_cap(hv_stalk, cand_repeg_step2, market_ids=["7120462"], now_ts=now + 0.1, enforce_override=True)
        self.assertTrue(ok_repeg, f"Authorized in-flight repeg must pass, got {rsn_repeg}")
        cand_sibling_fresh = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "event_id": "evt_7120462", "leg_a_market_id": "7120453"}
        ok_sib, rsn_sib, _, _ = check_per_event_concentration_cap(hv_stalk, cand_sibling_fresh, market_ids=["7120453"], now_ts=now + 0.1, enforce_override=True)
        self.assertFalse(ok_sib)
        self.assertEqual(rsn_sib, "EVENT_STALKER_COOLDOWN")

        # 4. passes_uma_bond_dispute_guard accepts integer oo_state=2 on >=600s Soccer 90m O/U boilerplate while still blocking <1800s Tennis!
        mkt_cs_tot = {
            "question": "Arsenal vs Chelsea: Total Goals O/U 2.5",
            "description": "Resolves on 90 minutes regular play plus stoppage time.",
        }
        mkt_tennis = {
            "question": "ATP Challenger Helsinki: Laslo Djere vs Jacob Fearnley O/U 22.5",
            "description": "If a player retires mid-match, market resolves per walkover rules.",
        }
        self.assertTrue(
            passes_uma_bond_dispute_guard(mkt_cs_tot, {"oo_state": 2, "proposal_age_sec": 750.0, "dual_book_consensus_confirmed": True})
        )
        self.assertFalse(
            passes_uma_bond_dispute_guard(mkt_tennis, {"oo_state": 2, "proposal_age_sec": 750.0, "dual_book_consensus_confirmed": True})
        )

        # 5. $80-volume BOND1 sub-market emits cleanly in Alpha-124 while FT_BOND1 filters explicit None-volume ghosts and preserves 0.01 Gamma tick!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            captured_sll: list[dict] = []
            d_stub = SimpleNamespace(single_scan=False, _last_d1_live_emit_ts={}, _token_tick_sizes={"tok_80w": 0.001})
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _s, pl, *_a, **_kw: (captured_sll.append(dict(pl)) or True),
            ):
                ok_80 = emit_single_leg_maker_lock_cand_impl(
                    d_stub,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS_HANDICAP",
                    dedupe_key="BOND1_MKR_7120462",
                    pair_dedupe_key="BOND1_7120462",
                    token_id="tok_80w",
                    opp_token_id="tok_80l",
                    market_id="7120462",
                    condition_id="0x" + "71" * 32,
                    side_label="NO",
                    display_label="Fearnley +1.5",
                    bk_win={
                        "bids": [{"price": "0.992", "size": "30.0"}],
                        "asks": [],
                        "_s2_meta": {"volume24hr": 80.23, "total_volume_usd": 80.23, "umaResolutionStatus": "proposed", "fee_rate_bps": 0},
                    },
                    bk_opp={"bids": [{"price": "0.001", "size": "50.0"}], "asks": []},
                    neg_risk=False,
                    close_ts=now + 1200.0,
                    now_ts=now,
                    min_resting_bid=0.940,
                    max_resting_bid=0.996,
                    min_maker_edge=0.004,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=lambda rows: (float(rows[0]["price"]), float(rows[0]["price"]) * float(rows[0]["size"])) if rows else (0.0, 0.0),
                    cand_file=td_p / "c.jsonl",
                    default_cand_path=td_p / "c.jsonl",
                    state_file=td_p / "s.json",
                    default_state_path=td_p / "s.json",
                )
            self.assertTrue(ok_80)

            from datetime import datetime, timezone

            end_iso = datetime.fromtimestamp(now + 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            adapter_hex = "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7"
            ev_ft = [
                {
                    "id": "ev_ft_01",
                    "slug": "nba-ft-01",
                    "title": "Heat vs Bulls",
                    "markets": [
                        {
                            "id": "820001",
                            "question": "Will Heat beat Bulls?",
                            "description": "Official nba.com score.",
                            "resolvedBy": adapter_hex,
                            "questionID": "0x" + "a" * 64,
                            "clobTokenIds": '["ft_g_y","ft_g_n"]',
                            "outcomes": '["Yes","No"]',
                            "active": True,
                            "closed": False,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "feesEnabled": False,
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "orderPriceMinTickSize": 0.01,
                            "volume24hr": 0.0,
                            "volumeNum": 0.0,
                            "endDate": end_iso,
                        },
                        {
                            "id": "820002",
                            "question": "Heat vs Bulls O/U 215.5?",
                            "description": "Official nba.com score.",
                            "resolvedBy": adapter_hex,
                            "questionID": "0x" + "b" * 64,
                            "clobTokenIds": '["ft_r_y","ft_r_n"]',
                            "outcomes": '["Yes","No"]',
                            "active": True,
                            "closed": False,
                            "acceptingOrders": True,
                            "enableOrderBook": True,
                            "feesEnabled": False,
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "orderPriceMinTickSize": 0.01,
                            "volume24hr": 150.0,
                            "volumeNum": 150.0,
                            "endDate": end_iso,
                        },
                    ],
                }
            ]
            raw_ft_bks = {
                "ft_g_y": {"market": "820001", "bids": [{"price": "0.99", "size": "40"}], "asks": []},
                "ft_g_n": {"market": "820001", "bids": [{"price": "0.001", "size": "40"}], "asks": [{"price": "0.01", "size": "40"}]},
                "ft_r_y": {"market": "820002", "bids": [{"price": "0.99", "size": "40"}], "asks": []},
                "ft_r_n": {"market": "820002", "bids": [{"price": "0.001", "size": "40"}], "asks": [{"price": "0.01", "size": "40"}]},
            }
            ft_books = {
                tid: InstrumentOrderBook.from_raw(tid, b, market_id=b["market"], tick_size=0.0, book_timestamp_sec=now)
                for tid, b in raw_ft_bks.items()
            }
            ft_cands_p = td_p / "ft_cands.jsonl"
            hb_ft = HarvesterCandidateBridge(
                candidates_jsonl_path=ft_cands_p,
                dedupe_state_path=td_p / "ft_ded.json",
                live_harvester_state_path=td_p / "ft_hv.json",
                min_velocity_bps_per_hr=7.5,
            )
            rep_ft = hb_ft.emit_verified_candidates(
                [], ft_books, events=ev_ft,
                jit_book_fetcher=lambda tids: ({k: raw_ft_bks[k] for k in tids}, {"fetch_timestamp_sec": now}),
                enable_passive_maker_bridge=True, max_maker_locks_per_cycle=5,
                fallback_reconciled_nav_usd=271.27, now_ts=now,
            )
            self.assertGreaterEqual(rep_ft["skipped_by_reason"].get("BOND1_GHOST_LOW_VOL_NO_ASKS", 0), 1)
            ft_rows = [json.loads(ln) for ln in ft_cands_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual([r["leg_a_market_id"] for r in ft_rows], ["820002"])
            # 0.01 Gamma tick preserved -> bids 0.9900 (NOT 0.9910 HTTP 400)!
            self.assertAlmostEqual(float(ft_rows[0]["leg_a_limit_price"]), 0.99, places=4)
            self.assertAlmostEqual(float(ft_rows[0]["leg_a_tick_size"]), 0.01, places=4)

    def test_21_v10_3_1_pcl017_repeg_poisoning_idle_hold_htm_best_bid_and_recorder_drain(self) -> None:
        import asyncio
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_reconciled_concentration_nav_usd,
            compute_sll_maker_keep_and_renew,
            maybe_manage_passive_htm_early_maker_recycle,
            sync_sll_ample_idle_cash_hold,
        )

        now = round(time.time(), 1)
        c_mono = time.monotonic()

        # 1. Defaulted sll_dead_book_max_hold_sec (_defaulted_dead_book_hold=True) does NOT kill ample-idle-cash hold,
        #    while explicit caller override (_defaulted_dead_book_hold absent) still disables it cleanly!
        hv_live = SimpleNamespace(
            dry_run=False,
            _last_known_collateral=247.44,
            pending_entry_intents={"I1": {"reserved_usd": 11.90}, "I2": {"reserved_usd": 13.73}},
        )
        cand_live: dict = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0}
        rcfg_defaulted = {"sll_dead_book_max_hold_sec": 20.0, "_defaulted_dead_book_hold": True}
        self.assertTrue(sync_sll_ample_idle_cash_hold(hv_live, cand_live, 247.44, rcfg_defaulted, {}, False, False))
        self.assertFalse(cand_live.get("_explicit_dead_book_hold", True))

        cand_explicit_cfg: dict = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0}
        self.assertFalse(sync_sll_ample_idle_cash_hold(hv_live, cand_explicit_cfg, 247.44, {"sll_dead_book_max_hold_sec": 20.0}, {}, False, False))
        self.assertTrue(cand_explicit_cfg.get("_explicit_dead_book_hold", False))

        # 2. Repegged FIFO #1 order after 7.0s elapsed holds >= 1800s (NOT 13.0s MAKER TTL QUIET self-cancel!) when fifo_rank1=True!
        keep_rp, dl_rp, _ = compute_sll_maker_keep_and_renew(
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            uws_ok=True,
            exp_ts=now + 3600.0,
            now_ts=now,
            created_mono=c_mono,
            now_mono=c_mono + 2.0,
            posted_px=0.997,
            cur_best_bid=0.997,
            rcfg=rcfg_defaulted,
            first_post_elapsed_s=7.0,
            has_active_asks=True,
            matched_notional_usd=0.0,
            fifo_rank1=True,
        )
        self.assertGreaterEqual(keep_rp, 1790.0)
        self.assertGreaterEqual(dl_rp - c_mono, 115.0)

        # 3. HTM passive maker recycle persists pos["best_bid"] so >4h proposed BOND1 lock keeps SCALE NAV ($270.98 >= $253)
        #    while zero-bid disputed position still values at $0.00!
        pos_prop = {
            "status": "POSITION_CONFIRMED",
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "is_dominance_box": False,
            "inventory_reconciled": True,
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "token_id": "tok_6980316",
            "entry_price": 0.995,
            "notional_usd": 23.83,
            "remaining_shares": 24.0,
            "candle_expiry_ts": now - 14600.0,
            "entry_ts": now - 14600.0,
            "umaResolutionStatus": "proposed",
            "_last_htm_mkr_post_ts": now,
        }
        pos_disp = {
            **pos_prop,
            "token_id": "tok_disp",
            "umaResolutionStatus": "disputed",
        }
        hv_nav = SimpleNamespace(
            dry_run=False,
            executor=SimpleNamespace(),
            _last_known_collateral=247.44,
            active_positions={"P_PROP": pos_prop, "P_DISP": pos_disp},
            pending_entry_intents={},
            save_state=lambda: None,
        )
        asyncio.run(
            maybe_manage_passive_htm_early_maker_recycle(
                hv_nav, "P_PROP", pos_prop, {"bids": [{"price": "0.981", "size": "50.0"}], "asks": [{"price": "0.998", "size": "24.0"}]}, now
            )
        )
        asyncio.run(
            maybe_manage_passive_htm_early_maker_recycle(
                hv_nav, "P_DISP", pos_disp, {"bids": [], "asks": []}, now
            )
        )
        self.assertAlmostEqual(pos_prop["best_bid"], 0.981, places=4)
        self.assertAlmostEqual(pos_disp["best_bid"], 0.0, places=4)
        nav_reconciled = compute_reconciled_concentration_nav_usd(hv_nav, now_ts=now)
        self.assertAlmostEqual(nav_reconciled, 247.44 + round(24.0 * 0.981, 4), places=2)
        self.assertGreater(nav_reconciled, 253.0)

    def test_22_v10_4_pcl018_r0_and_guarded_r1_multi_sleeve_activation(self) -> None:
        """PCL-018 / OPT-014 + OPT-017: Verifies all 6 Owner-authorized R0 and <=5% NAV guarded R1 sleeves & strict safety blocks."""
        from types import SimpleNamespace
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.riskless_protocol_v2_expansion import maybe_cap_gatling_budget_sync
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_sll_maker_r0_graduation_gate,
        )

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertLessEqual(float(rb["s2_max_candle_nav_pct"]), 0.05)
        self.assertIn("MKR_REWARD_LOCKED_CARRY", rb["paused_riskless_sleeves"])
        if bool(rb.get("enable_guarded_r1_canaries_live", False)):
            self.assertLessEqual(float(rb["r1_max_nav_pct"]), 0.06)
            self.assertNotIn("SP2_NBA_ENDGAME_LOCK", rb["paused_riskless_sleeves"])
            # PCL-056: B2_BARRIER_NO_LOCK is independently paused pending Purged WFO
            self.assertIn("B2_BARRIER_NO_LOCK", rb["paused_riskless_sleeves"])
        else:
            self.assertIn("SP2_NBA_ENDGAME_LOCK", rb["paused_riskless_sleeves"])
            self.assertIn("B2_BARRIER_NO_LOCK", rb["paused_riskless_sleeves"])
        # F4 / PCL-039: S2 live quoting MUST remain paused independently of guarded SP2/B2 canaries
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertIn("S2_EXACT_TWAP_LOCK", rb["paused_riskless_sleeves"])
        self.assertIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", rb["paused_riskless_sleeves"])

        now = time.time()
        live_hv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            enforce_standing_r0_mandate=True,
            enforce_gatling_sizing=True,
            max_exposure=272.0,
            _live_sleeve_graduation_stats=lambda _sl: (0, 0, 0, 0.0),
            _is_v5_unleashed_active=lambda: True,
        )

        # 1. Under strict_pure_riskless_mode=True with F4 pause active, S2 is blocked;
        #    when opted-in by Owner, anchored in-window S2 passes while out-of-window (rem=35s) is ALWAYS blocked!
        rb_strict_off = {**rb, "enable_guarded_r1_canaries_live": False, "enable_s2_twap_lock_live": False}
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    "p_model": 0.9999,
                    "rem_sec": 12.0,
                    "s2_n_locked": 48,
                    "twap_locked_weight": 0.80,
                },
                rb_strict_off,
            )
        )
        # Default production config (F4 paused) MUST unconditionally block S2
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    "p_model": 0.9999,
                    "rem_sec": 12.0,
                    "s2_n_locked": 48,
                    "twap_locked_weight": 0.80,
                },
                rb,
            )
        )
        # When S2 is explicitly enabled & unpaused, anchored in-window S2 passes while rem=35s stays blocked
        rb_s2_on = {
            **rb,
            "single_leg_post_clinch_only_mode": False,
            "enable_guarded_r1_canaries_live": True,
            "enable_s2_twap_lock_live": True,
            "paused_riskless_sleeves": [
                s for s in rb.get("paused_riskless_sleeves", [])
                if s not in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
            ],
        }
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    "p_model": 0.9999,
                    "rem_sec": 12.0,
                    "s2_n_locked": 48,
                    "twap_locked_weight": 0.80,
                },
                rb_s2_on,
            )
        )
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "S2_EXACT_TWAP_LOCK", "p_model": 0.9995, "rem_sec": 35.0},
                rb_s2_on,
            )
        )

        # 2. Pure-R0 2-leg N1, FED1, LP1, SP3 (pre-game), and NR_M1 (TW1 source) pass when 2-leg boxes are opted in;
        #    under explicit single_leg_post_clinch_only_mode=True lockdown and for in-play SP3 they are blocked!
        rb_pco_on = {**rb, "single_leg_post_clinch_only_mode": True}
        rb_2l_on = {**rb, "single_leg_post_clinch_only_mode": False}
        for ok_2l in (
            {"box_type": "NEGRISK_2LEG", "sleeve_source": "N1_NEGRISK_CROSS_BOX", "leg_a_market_id": "m1", "leg_b_market_id": "m2", "leg_a_token_id": "t1", "leg_b_token_id": "t2", "k_low": 90000.0, "k_high": 91000.0},
            {"box_type": "MACRO_DOMINANCE", "sleeve_source": "FED1_CENTRAL_BANK_LP_BOX", "leg_a_market_id": "m3", "leg_b_market_id": "m4", "leg_a_token_id": "t3", "leg_b_token_id": "t4", "k_low": 100.0, "k_high": 101.0},
            {"box_type": "EXACT_EQUIVALENCE", "sleeve_source": "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX", "leg_a_market_id": "m5", "leg_b_market_id": "m6", "leg_a_token_id": "t5", "leg_b_token_id": "t6"},
            {"box_type": "SPORTS_CORRIDOR", "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "leg_a_market_id": "m7", "leg_b_market_id": "m8", "leg_a_token_id": "t7", "leg_b_token_id": "t8", "middle_width_pts": 1.0, "game_start_ts": now + 3600.0},
            {"box_type": "NEGRISK_CONVERT", "sleeve_source": "TW1_COUNTING_TRUNCATION_AND_BOX", "convert_mode": "NR_M1_DEAD_SEED_OVERROUND", "nr_m1_zero_loss_verified": True, "no_legs": [{"token_id": "t9"}]},
        ):
            self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(live_hv, ok_2l, rb_pco_on))
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(live_hv, ok_2l, rb_2l_on), f"Expected clean pass for {ok_2l}")

        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {"box_type": "SPORTS_CORRIDOR", "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "leg_a_market_id": "m7", "leg_b_market_id": "m8", "leg_a_token_id": "t7", "leg_b_token_id": "t8", "in_play": True},
                rb,
            )
        )

        # 3. Hedged / UMA-proposed MKR_REWARD_COMPLETE_SET_SHIELD passes; unhedged midbook is blocked!
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD", "p_model": 1.0, "uma_proposed_verified": True, "leg_a_fee_rate": 0.0},
                rb,
                is_maker=True,
            )
        )
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                live_hv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD", "p_model": 0.52, "leg_a_fee_rate": 0.0},
                rb,
                is_maker=True,
            )
        )

        # 4. Guarded R1 sleeves blocked when enforce_paused_rb=True/strict_pure_riskless_mode=True; <=6% NAV caps + auto-disarm under non-strict sandbox!
        for sl_r1, cap_max in (("S2_RTDS_EXACT_TWAP_INTEGRATOR", 13.62), ("SP2_NBA_ENDGAME_LOCK", 12.50), ("B2_BARRIER_NO_LOCK", 12.50)):
            clip_u = maybe_cap_gatling_budget_sync(live_hv, 40.0, 250.0, 22.37, "SINGLE_LEG_LOCK", sl_r1, True, rb)
            self.assertLessEqual(clip_u, cap_max + 0.01, f"{sl_r1} exceeded 5% NAV / canary cap: {clip_u}")

        ok_sp2_strict, _, rsn_sp2_strict = evaluate_d1_and_r0_box_graduation_gate(
            live_hv,
            {"box_type": "SINGLE_LEG_LOCK", "p_model": 0.9995, "expiry_ts": now + 900.0, "box_cost_net": 0.985},
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="SP2_NBA_ENDGAME_LOCK",
            cand_asset="NBA",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map={"SP2_NBA_ENDGAME_LOCK": {"closed": 5, "losses": 0}},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_strict_off,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now,
        )
        self.assertFalse(ok_sp2_strict)
        self.assertTrue("PAUSED_GOVERNANCE" in rsn_sp2_strict or "STRICT" in rsn_sp2_strict or "CANARY" in rsn_sp2_strict, rsn_sp2_strict)

        rb_nonstrict = {
            **rb,
            "strict_pure_riskless_mode": False,
            "enable_s2_twap_lock_live": True,
            "enable_r1_daily_loss_breaker": False,
            "paused_riskless_sleeves": [],
        }
        ok_b2_loss, _, rsn_b2_loss = evaluate_sll_maker_r0_graduation_gate(
            live_hv,
            {"p_model": 0.9995, "rem_sec": 600.0},
            "B2_BARRIER_NO_LOCK",
            {"B2_BARRIER_NO_LOCK": {"closed": 9, "losses": 1}},
            rb_nonstrict,
            {},
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertFalse(ok_b2_loss, "Any shadow/live loss must immediately auto-disarm R1 graduation!")
        self.assertIn("R1_AUTO_DISARMED_ON_LOSS", rsn_b2_loss)

        # Even if live stats have 10W/0L (`lv_grad8=True`) and D1 is 8W/0L, shadow losses>=1 MUST immediately disarm all 4 R1 sleeves!
        live_hv_lv10 = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            enforce_standing_r0_mandate=True,
            enforce_gatling_sizing=True,
            max_exposure=272.0,
            _live_sleeve_graduation_stats=lambda _sl: (10, 10, 0, 12.5),
            _is_v5_unleashed_active=lambda: True,
        )
        for r1_sl in ("S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR", "SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK"):
            sh_map_loss = {
                "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 50.0},
                r1_sl: {"closed": 10, "losses": 1, "win_rate_pct": 90.0, "realized_pnl_t1000_usd": 25.0},
            }
            ok_tkr_dis, _, rsn_tkr_dis = evaluate_d1_and_r0_box_graduation_gate(
                live_hv_lv10,
                {"box_type": "SINGLE_LEG_LOCK", "p_model": 0.9995, "expiry_ts": now + 15.0, "box_cost_net": 0.985},
                box_type="SINGLE_LEG_LOCK",
                sleeve_src=r1_sl,
                cand_asset="BTC",
                zero_fee_box=True,
                zf_c1_merge_ok=False,
                zf1_cap=0.995,
                ft_cert_2l=False,
                by_sl_map=sh_map_loss,
                by_da_map={},
                exp_d1=set(),
                rb_gov_m=rb_nonstrict,
                rcfg_b1={},
                enforce_paused_rb=True,
                riskless_only_mode=True,
                now_ts=now,
            )
            self.assertFalse(ok_tkr_dis, f"Taker {r1_sl} failed to disarm on shadow loss!")
            self.assertIn("R1_AUTO_DISARMED_ON_LOSS", rsn_tkr_dis)
            ok_mkr_dis, _, rsn_mkr_dis = evaluate_sll_maker_r0_graduation_gate(
                live_hv_lv10,
                {"p_model": 0.9995, "rem_sec": 15.0, "expiry_ts": now + 15.0},
                r1_sl,
                sh_map_loss,
                rb_nonstrict,
                {},
                enforce_paused_mkr=True,
                riskless_only_mode=True,
            )
            self.assertFalse(ok_mkr_dis, f"Maker {r1_sl} failed to disarm on shadow loss!")
            self.assertIn("R1_AUTO_DISARMED_ON_LOSS", rsn_mkr_dis)

        # Inventory-backed MKR_REWARD_COMPLETE_SET_SHIELD with `leg_a_opp_token_id` (no `partner_held_token_id`) resolves cleanly!
        hv_inv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            executor=SimpleNamespace(get_onchain_erc1155_balance=lambda tk: 10.0 if tk == "tok_opp_held" else 0.0),
            active_positions={
                "P_HELD": {
                    "status": "POSITION_CONFIRMED",
                    "token_id": "tok_opp_held",
                    "market_id": "m_rw_1",
                    "remaining_shares": 10.0,
                    "entry_shares": 10.0,
                    "notional_usd": 4.80,
                }
            },
            pending_entry_intents={},
            _last_known_collateral=250.0,
        )
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                hv_inv,
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD",
                    "rule_verified": True,
                    "min_state_net_payoff_usd": 0.10,
                    "leg_count": 1,
                    "shares": 10.0,
                    "anchor_bid_px": 0.50,
                    "box_cost_net": 0.98,
                    "leg_a_market_id": "m_rw_1",
                    "leg_a_token_id": "tok_buy_yes",
                    "leg_a_opp_token_id": "tok_opp_held",
                    "verified_wallet_inventory": {"tok_opp_held": 10.0},
                },
                rb,
                is_maker=True,
            )
        )

        # 5. Alpha-124 _can_emit_zero_loss_math_live unblocks FED1 & SP4 (p>=0.9999) while keeping GAS1 & W_PRUNE1 blocked!
        d_a124 = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d_a124.single_scan = False
        d_a124.closed_positions = []
        self.assertTrue(d_a124._can_emit_zero_loss_math_live("FED1_CENTRAL_BANK_LP_BOX", now + 86400.0, now, p_model=1.0))
        self.assertTrue(d_a124._can_emit_zero_loss_math_live("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", now + 3600.0, now, p_model=1.0))
        self.assertFalse(d_a124._can_emit_zero_loss_math_live("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", now + 3600.0, now, p_model=0.9995))
        self.assertFalse(d_a124._can_emit_zero_loss_math_live("GAS1_AAA_GASOLINE_LOCK", now + 3600.0, now, p_model=1.0))
        self.assertFalse(d_a124._can_emit_zero_loss_math_live("W_PRUNE1_DEAD_NO_BOND", now + 3600.0, now, p_model=1.0))

    def test_23_xag_d1_binance_1h_open_shm_poisoning_blocked_and_gamma_verified(self) -> None:
        """Forensic regression test for 2026-11-18 XAG D1 1h/15m strike-cache poisoning:
        Binance `XAGUSDT` Perp `finalized_1h_open` ($45.16) in `/dev/shm/pm_fast_tick_XAG.json` must NEVER
        enter `chainlink_open_cache`, and `get_authoritative_open_strike` must cross-check `prev_15m`
        `finalPrice` ($45.0695) against own Gamma `priceToBeat` ($45.0695).
        """
        import asyncio
        import collections
        from types import SimpleNamespace
        from unittest import mock

        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.riskless_protocol_v2_expansion import hydrate_fast_s2_from_shm
        from src.polymarket_research.same_oracle_dominance_box import TwapCandleMarketSpec, determine_dominance_legs

        # Exact Nov 18 16:00-17:00 EST (21:00-22:00 UTC) timestamps where XAGUSDT Perp was 45.16 vs Chainlink 45.0695
        ts_1651_et = 1795038708.0  # Wed 16:51:48 EST (open CME window)
        start_1h = 1795035600
        start_15m = 1795038300
        end_ts = 1795039200.0

        with tempfile.TemporaryDirectory() as tmp_d:
            shm_p = Path(tmp_d) / "pm_fast_tick_XAG.json"
            shm_p.write_text(
                json.dumps(
                    {
                        "timestamp_unix": ts_1651_et - 0.1,
                        "spot_ts": ts_1651_et - 0.1,
                        "chainlink_proxy_spot": 45.075,
                        "chainlink_basis_anchored": True,
                        "expiry_ts_1h": end_ts,
                        "finalized_1h_open": 45.16,  # Binance XAGUSDT Perp 1H Open (NOT Chainlink!)
                        "UP": {
                            "token_id": "tok_xag_1h_up",
                            "age_book_ms": 50.0,
                            "raw_top_bids": [[0.45, 15.0]],
                            "raw_top_asks": [[0.50, 15.0]],
                        },
                        "m15": {
                            "expiry_ts": end_ts,
                            "authoritative_chainlink_open": 45.0845,
                            "UP": {
                                "token_id": "tok_xag_15m_up",
                                "age_book_ms": 50.0,
                                "raw_top_bids": [[0.32, 20.0]],
                                "raw_top_asks": [[0.36, 20.0]],
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            dm_stub = SimpleNamespace(
                single_scan=False,
                chainlink_open_cache={},
                usd_spot_hist={"XAG": collections.deque(maxlen=60)},
            )
            with mock.patch.dict(os.environ, {"PM_FAST_TICK_DIR": str(tmp_d)}):
                bks = hydrate_fast_s2_from_shm(dm_stub, ts_1651_et)
            self.assertIn("tok_xag_1h_up", bks)
            self.assertIn("tok_xag_15m_up", bks)
            self.assertNotIn(f"XAG_1h_{start_1h}", dm_stub.chainlink_open_cache)
            self.assertNotIn(f"XAG_15m_{start_15m}", dm_stub.chainlink_open_cache)

        # Verify Alpha124ShadowDaemon evicts any un-tagged/REST_VERIFIED metal entry and cross-checks own Gamma priceToBeat
        d_live = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d_live.single_scan = False
        d_live.chainlink_open_cache = {f"XAG_1h_{start_1h}": (end_ts, 45.16)}
        d_live.__dict__["_strike_source"] = {f"XAG_1h_{start_1h}": (end_ts, "REST_VERIFIED")}
        d_live._strike_fail_backoff_ts = {}

        spec_1h = TwapCandleMarketSpec(
            asset="XAG",
            horizon="1h",
            market_id="7125966",
            condition_id="0x1d5f",
            title="Silver Up or Down - November 18, 4:00PM-5:00PM ET",
            start_iso="2026-11-18T21:00:00Z",
            end_iso="2026-11-18T22:00:00Z",
            start_ts=float(start_1h),
            end_ts=end_ts,
            up_token="tok_1h_up",
            down_token="tok_1h_dn",
            fee_rate=0.07,
            fee_exponent=1.0,
            neg_risk=False,
            twap_lookback_sec=0,
            resolution_source="https://data.chain.link/streams/xag-usd-forexprice-streams",
        )
        spec_15m = TwapCandleMarketSpec(
            asset="XAG",
            horizon="15m",
            market_id="7126926",
            condition_id="0x6dbb",
            title="Silver Up or Down - November 18, 4:45PM-5:00PM ET",
            start_iso="2026-11-18T21:45:00Z",
            end_iso="2026-11-18T22:00:00Z",
            start_ts=float(start_15m),
            end_ts=end_ts,
            up_token="tok_15m_up",
            down_token="tok_15m_dn",
            fee_rate=0.07,
            fee_exponent=1.0,
            neg_risk=False,
            twap_lookback_sec=0,
            resolution_source="https://data.chain.link/streams/xag-usd-forexprice-streams",
        )

        # Case A: Mismatched own priceToBeat vs prev_15m finalPrice MUST fail closed (None)
        async def _mock_fetch_mismatch(cls_self, url: str, timeout: float = 3.0):
            slug_q = url.split("slug=", 1)[1]
            if f"15m-{start_1h - 900}" in url:
                return [{"slug": slug_q, "closed": True, "eventMetadata": {"finalPrice": 45.0695}}]
            return [{"slug": slug_q, "closed": False, "eventMetadata": {"priceToBeat": 45.16}}]

        with mock.patch.object(Alpha124ShadowDaemon, "fetch_json", _mock_fetch_mismatch), mock.patch("time.time", return_value=ts_1651_et):
            self.assertIsNone(asyncio.run(d_live.get_authoritative_open_strike(spec_1h)))

        # Case B: Matching prev_15m finalPrice == own priceToBeat == 45.0695 succeeds & selects 1H_UP + 15M_DOWN!
        d_live._strike_fail_backoff_ts.clear()

        async def _mock_fetch_exact(cls_self, url: str, timeout: float = 3.0):
            slug_q = url.split("slug=", 1)[1]
            if f"15m-{start_1h - 900}" in url:
                return [{"slug": slug_q, "closed": True, "eventMetadata": {"finalPrice": 45.0695}}]
            if f"1h-{start_1h}" in url:
                return [{"slug": slug_q, "closed": False, "eventMetadata": {"priceToBeat": 45.0695}}]
            if f"15m-{start_15m - 900}" in url:
                return [{"slug": slug_q, "closed": True, "eventMetadata": {"finalPrice": 45.0845}}]
            if f"15m-{start_15m}" in url:
                return [{"slug": slug_q, "closed": False, "eventMetadata": {"priceToBeat": 45.0845}}]
            return []

        with mock.patch.object(Alpha124ShadowDaemon, "fetch_json", _mock_fetch_exact), mock.patch("time.time", return_value=ts_1651_et):
            k_1h = asyncio.run(d_live.get_authoritative_open_strike(spec_1h))
            k_15m = asyncio.run(d_live.get_authoritative_open_strike(spec_15m))

        self.assertAlmostEqual(float(k_1h or 0.0), 45.0695, places=4)
        self.assertAlmostEqual(float(k_15m or 0.0), 45.0845, places=4)
        self.assertTrue(d_live._strike_is_rest_verified(spec_1h))
        self.assertTrue(d_live._strike_is_rest_verified(spec_15m))
        dom = determine_dominance_legs(spec_1h, float(k_1h), spec_15m, float(k_15m), min_corridor_bps=2.0)
        self.assertIsNotNone(dom)
        # True dominance box for K_1h (45.0695) < K_15m (45.0845) is 1H_UP + 15M_DOWN (NOT 15M_UP + 1H_DOWN!)
        legs_by_hz = {dom["leg_a"]["horizon"]: dom["leg_a"]["side"], dom["leg_b"]["horizon"]: dom["leg_b"]["side"]}
        self.assertEqual(legs_by_hz, {"1h": "UP", "15m": "DOWN"})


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
