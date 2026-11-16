"""
Comprehensive Independent Validation Suite for the Dominus Autonomous Profit Maximization
Orchestrator, 24/7 Optimization Supervisor, Relayer Quota Persistence, and Recurring Automation
(`tests/test_dominus_profit_orchestrator.py`).
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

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

            stub = _HarvStub(cand_p)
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

        # Verify zero overlapping Dominus schedule sidecars
        dominus_sidecars = [
            p for p in sidecar_dir.glob("*/sidecar.json")
            if "dominus" in p.parent.name.lower()
        ]
        self.assertEqual(len(dominus_sidecars), 1)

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
                                "end_ts": now_f + 3600.0,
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
                                "end_ts": now_f + 3600.0,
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
                                "end_ts": now_f + 3600.0,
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

            with patch.object(rpv2, "evaluate_v8_lp_2a_entry_books_and_cover_floor", side_effect=_spy_eval_books):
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


if __name__ == "__main__":
    unittest.main()
