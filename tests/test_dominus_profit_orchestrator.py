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

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {"enable_v8_lp_2a_cover_floor_complete_set": True},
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


if __name__ == "__main__":
    unittest.main()
