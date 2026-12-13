#!/usr/bin/env python3
"""
M5 Comprehensive Regression Test Suite (`tests/test_dominus_audit_repairs_20261206.py`)
=====================================================================================
Covers all M1, M2, M3, and M4 audit repairs & risk-tightening fixes:
  - M1: `verify_prod_runtime_contracts.py --json --max-rss-mib` enforcement; `DEPLOY_MANIFEST`
        excludes `FULL_THROTTLE_DASHBOARD.md` (>=450 files) & `summarize_harvester_restart_hygiene`.
  - M2: `CRYPTO_BETA:RANGE` macro-factor routing & cap; `[V14 CROSS_DATE_SAME_STRIKE_CAP]` 60s
        log throttle; `GTRN_*` `_record_graduated_close` fee persistence without PnL double-subtraction;
        `_propagate_graduated_order_version_and_prewarm`; `PAATaskDB.prune_and_compact` & monitor
        cycle budget guard; `audit_losing_trades.py` `BARBELL_*` / `DEFAULT_BARBELL_TRACK_PAUSE_TS`
        forensic classification; `DominusProfitOrchestrator.write_operational_research_journal` R5.
  - M3: `cleanup_orphaned_shm_fast_ticks` & `stream_polymarket_clob` PONG-only >25s reconnect;
        `maybe_preempt_bond1_for_bond3_same_market` real harvester attrs;
        `_resolve_partial_fak_market_buy_fallback` sub-$1.00 promotion to `MarketOrderArgsV2`;
        `order_version_verified.json` sidecar lock, `neg_risk=None` prewarm protection, and
        `execute_negrisk_subset_convert_arb_impl` per-leg `order_version` haircut math.
  - M4: `T4B` dual-list pause + `non_r0_max_per_macro_factor_usd == 28.0` + auto-graduator block;
        `is_t4b_deribit_wing_vetoed` prob-scaled/logit threshold; `T4C`-before-`T4B` priority &
        contradiction suppression; `evaluate_feed_health` paused-track pruning; `T5A` `limit=100`
        + `DAY`/`WEEK`/`MONTH` + multi-specialist cohort aggregation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import audit_losing_trades as alt
import scripts.auto_graduate_shadow_winners as agsw
import scripts.barbell_shadow_arena as bsa
import scripts.deploy_polymarket_live as dpl
import scripts.evaluate_barbell_graduation as ebg
import scripts.paa_autonomous_controller as pac
import scripts.verify_prod_runtime_contracts as vprc
import src.polymarket_research.polymarket_live_executor as ple
import src.polymarket_research.polymarket_terminal_recorder as ptr
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot, norm_cdf
from src.paa_os.monitor import PAAMonitor
from src.paa_os.profit_orchestrator import DominusProfitOrchestrator
from src.paa_os.task_db import PAATaskDB
from src.polymarket_research.graduated_tournament_live_executor import (
    _propagate_graduated_order_version_and_prewarm,
    _record_graduated_close,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_machine_gun_engine import (
    execute_negrisk_subset_convert_arb_impl,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    maybe_preempt_bond1_for_bond3_same_market,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    compute_pretrade_scenario_wall_headroom_usd,
    resolve_non_r0_macro_factor_direction,
)


def _resolve_py() -> str:
    p = Path(sys.executable)
    if p.is_file():
        return str(p)
    cand = p.parent / "python.exe"
    if cand.is_file():
        return str(cand)
    return str(vprc._maybe_reexec_linux_venv) and "python"


class TestDominusAuditRepairs20261206(unittest.TestCase):
    # =====================================================================
    # M1 REGRESSION TESTS
    # =====================================================================

    def test_m1_verify_prod_runtime_contracts_json_and_rss_bound(self) -> None:
        py_exe = str(Path(sys.executable) if Path(sys.executable).is_file() else (Path(sys.executable).parent / "python.exe"))
        proc = subprocess.run(
            [py_exe, str(REPO_ROOT / "scripts" / "verify_prod_runtime_contracts.py"), "--json", "--max-rss-mib", "50.0"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "PROD_RUNTIME_CONTRACTS_OK")
        self.assertLessEqual(float(payload["rss_mib"]), 50.0)
        for key in ("governance_and_overlay", "sleeve_registry", "market_math_and_ticks", "executor_and_control_plane", "permission_gate"):
            self.assertEqual(payload["checks"].get(key), "OK")

        # Enforces --max-rss-mib bound cleanly (fails when RSS exceeds limit)
        with mock.patch.object(vprc, "_rss_mib", return_value=55.5):
            with self.assertRaises(RuntimeError) as ctx:
                vprc.verify_all_contracts(enforce_rss_ceiling_mib=50.0)
            self.assertIn("exceeded ceiling", str(ctx.exception))

    def test_m1_deploy_manifest_and_harvester_restart_hygiene(self) -> None:
        self.assertNotIn("FULL_THROTTLE_DASHBOARD.md", dpl.DEPLOY_MANIFEST)
        self.assertGreaterEqual(len(dpl.DEPLOY_MANIFEST), 450)

        pre_ok = {
            "active_positions": {
                "GTRN_101_1": {"box_type": "GRADUATED_TOURNAMENT", "exit_order_id": "0xTP101"},
                "GTRN_102_1": {"box_type": "GRADUATED_TOURNAMENT"},
            },
            "pending_entry_intents": {
                "GTRN_Q_103": {"box_type": "GRADUATED_TOURNAMENT", "graduated_quote_inflight": True, "order_id": "0xQ103"},
            },
        }
        post_clean = {
            "active_positions": {
                "GTRN_101_1": {"box_type": "GRADUATED_TOURNAMENT", "exit_order_id": "0xTP101"},
            },
            "closed_positions": [{"trade_id": "GTRN_102_1"}],
            "pending_entry_intents": {},
        }
        h_ok = dpl.summarize_harvester_restart_hygiene(pre_ok, post_clean)
        self.assertTrue(h_ok["ok"], msg=h_ok)
        self.assertEqual(h_ok["missing_gtrn_ids"], [])
        self.assertEqual(h_ok["missing_exit_oids"], [])
        self.assertEqual(h_ok["orphaned_pre_restart_gtrn_q"], [])

        # Fail if pre-restart GTRN_Q_* order leaks across restart
        post_leak_q = {
            **post_clean,
            "pending_entry_intents": {
                "GTRN_Q_103": {"box_type": "GRADUATED_TOURNAMENT", "graduated_quote_inflight": True, "order_id": "0xQ103"},
            },
        }
        h_q = dpl.summarize_harvester_restart_hygiene(pre_ok, post_leak_q)
        self.assertFalse(h_q["ok"])
        self.assertEqual(h_q["orphaned_pre_restart_gtrn_q"], ["GTRN_Q_103:0xQ103"])

        # Fail if Early-TP exit_order_id vanishes on open GTRN_* position
        post_lost_tp = {
            "active_positions": {
                "GTRN_101_1": {"box_type": "GRADUATED_TOURNAMENT"},
            },
            "closed_positions": [{"trade_id": "GTRN_102_1"}],
            "pending_entry_intents": {},
        }
        h_tp = dpl.summarize_harvester_restart_hygiene(pre_ok, post_lost_tp)
        self.assertFalse(h_tp["ok"])
        self.assertEqual(h_tp["missing_exit_oids"], ["GTRN_101_1:0xTP101"])

    # =====================================================================
    # M2 REGRESSION TESTS
    # =====================================================================

    def test_m2_crypto_beta_range_routing_non_collision_and_macro_factor_cap(self) -> None:
        mf_q, md_q = resolve_non_r0_macro_factor_direction({
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 7?",
            "side": "YES",
        })
        self.assertEqual((mf_q, md_q), ("CRYPTO_BETA", "RANGE"))

        mf_s, md_s = resolve_non_r0_macro_factor_direction({
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "question": "Ethereum $1,400-$1,500",
            "asset": "ETH",
            "strike": 1400.0,
            "strike_hi": 1500.0,
            "side": "YES",
        })
        self.assertEqual((mf_s, md_s), ("CRYPTO_BETA", "RANGE"))

        now_f = 1_800_000_000.0
        rb_cfg = {
            "non_r0_max_per_factor_direction_usd": 14.0,
            "non_r0_max_per_macro_factor_usd": 28.0,
        }
        harv = types.SimpleNamespace(
            reconciled_nav_usd=300.0,
            total_account_equity=300.0,
            live_bankroll=300.0,
            active_positions={
                "P_UP": {
                    "sleeve": "BARBELL_T4C_DERIBIT_IV",
                    "question": "Will BTC be above $95,000?",
                    "side": "YES",
                    "notional_usd": 14.0,
                },
                "P_DN": {
                    "sleeve": "BARBELL_T4C_DERIBIT_IV",
                    "question": "Will ETH be above $3,000?",
                    "side": "NO",
                    "notional_usd": 10.0,
                },
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
        )
        cand_range = {
            "live_sleeve": "BARBELL_T4C_DERIBIT_IV",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 7?",
            "side": "YES",
            "strike": 1400.0,
            "strike_hi": 1500.0,
        }
        # UP is full ($14/$14), DN is $10, total CRYPTO_BETA=$24 vs $28 macro cap -> $4.00 headroom (bounded by macro cap)
        hr_macro = compute_pretrade_scenario_wall_headroom_usd(
            harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_IV", candidate_box=cand_range, now_ts=now_f
        )
        self.assertAlmostEqual(hr_macro, 4.0, places=2)

        # With DN=$0 and UP=$14/$14, RANGE does NOT collide with UP and enforces dedicated 0.5x RANGE cap ($7.00)!
        harv.active_positions.pop("P_DN")
        hr_range = compute_pretrade_scenario_wall_headroom_usd(
            harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_IV", candidate_box=cand_range, now_ts=now_f
        )
        self.assertAlmostEqual(hr_range, 7.0, places=2)

    def test_m2_cross_date_same_strike_cap_60s_log_throttle(self) -> None:
        now_f = 1_800_000_000.0
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb_test = {
            **dict(merged["riskless_boxes"]),
            "single_leg_post_clinch_only_mode": False,
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        }
        harv = types.SimpleNamespace(
            dry_run=True,
            executor=types.SimpleNamespace(dry_run=True),
            holistic_config=merged,
            _riskless_boxes_cfg=rb_test,
            live_bankroll=200.0,
            _last_known_collateral=200.0,
            total_account_equity=200.0,
            risk_halt=False,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            closed_positions_history=[],
            _grad_tourn_open_positions={
                "M_ETH_DEC6": {
                    "slot_id": "GTRN_M_ETH_DEC6",
                    "market_id": "M_ETH_DEC6",
                    "event_id": "EV_6",
                    "question": "Will the price of Ethereum be above $1,300 on December 6?",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_IV",
                    "side": "NO",
                    "token_id": "TOK_6",
                    "shares": 10.0,
                    "entry_px": 0.20,
                    "cost_usd": 2.0,
                    "entry_ts": now_f - 100.0,
                    "end_ts": now_f + 3600.0 * 12.0,
                }
            },
            _grad_tourn_active_quotes={},
            _grad_tourn_seen_signal_ids={},
            _grad_tourn_last_state_save_ts=now_f,
            _ws_books={},
            _books_by_token={},
            _save_state=lambda: None,
        )
        sig_dup = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_sw_1",
            "emitted_ts": now_f,
            "market_id": "M_ETH_DEC7",
            "condition_id": "C_7",
            "event_id": "EV_7",
            "question": "Will the price of Ethereum be above $1,300 on December 7?",
            "side": "NO",
            "token_id": "TOK_7",
            "p_side_model": 0.70,
            "execution_mode": "TAKER",
            "end_ts": now_f + 3600.0 * 36.0,
            "suggested_notional_usd": 5.0,
            "_override_book": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.50", "size": "100"}], "_ws_ts": now_f},
        }
        gt_logger = logging.getLogger("GraduatedTournamentLive")
        with self.assertLogs(gt_logger, level="INFO") as cm1:
            r1 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_dup])
        self.assertEqual([a["action"] for a in r1["actions"]], ["CROSS_DATE_SAME_STRIKE_CAP"])
        self.assertEqual(sum(1 for m in cm1.output if "[V14 CROSS_DATE_SAME_STRIKE_CAP]" in m), 1)

        # Second call within <60s -> action still emitted, log throttled!
        sig_dup2 = {**sig_dup, "signal_id": "sig_sw_2", "emitted_ts": now_f + 15.0}
        captured_2: list[str] = []

        class _Cap(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                captured_2.append(record.getMessage())

        h = _Cap()
        gt_logger.addHandler(h)
        try:
            r2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 15.0, signals_override=[sig_dup2])
        finally:
            gt_logger.removeHandler(h)
        self.assertEqual([a["action"] for a in r2["actions"]], ["CROSS_DATE_SAME_STRIKE_CAP"])
        self.assertEqual(sum(1 for m in captured_2 if "[V14 CROSS_DATE_SAME_STRIKE_CAP]" in m), 0)

        # Third call after >60s -> logs again!
        sig_dup3 = {**sig_dup, "signal_id": "sig_sw_3", "emitted_ts": now_f + 61.0}
        with self.assertLogs(gt_logger, level="INFO") as cm3:
            r3 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 61.0, signals_override=[sig_dup3])
        self.assertEqual([a["action"] for a in r3["actions"]], ["CROSS_DATE_SAME_STRIKE_CAP"])
        self.assertEqual(sum(1 for m in cm3.output if "[V14 CROSS_DATE_SAME_STRIKE_CAP]" in m), 1)

    def test_m2_record_graduated_close_persists_fees_without_double_subtraction(self) -> None:
        now_f = 1_800_000_000.0
        harv = types.SimpleNamespace(closed_positions=[])
        pos = {
            "slot_id": "GTRN_901_1",
            "market_id": "901",
            "condition_id": "0x901",
            "event_id": "EV_901",
            "question": "Test market?",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_IV",
            "source": "BARBELL",
            "side": "YES",
            "entry_ts": now_f - 100.0,
            "entry_px": 0.40,
            "shares": 25.0,
            "cost_usd": 10.0,
            "fee_usd": 0.15,
            "entry_fee_cash_usd": 0.15,
            "fee_rate_applied": 0.05,
        }
        rec = _record_graduated_close(
            harv,
            pos=pos,
            exit_reason="EARLY_TP_MAKER",
            net_pnl_usd=3.45,
            payout_per_share=0.55,
            now_f=now_f,
            exit_fee_usd=0.05,
        )
        self.assertAlmostEqual(rec["entry_fee_cash_usd"], 0.15, places=6)
        self.assertAlmostEqual(rec["exit_fee_usd"], 0.05, places=6)
        self.assertAlmostEqual(rec["fee_usd"], 0.20, places=6)
        self.assertAlmostEqual(rec["fee_rate_applied"], 0.05, places=6)
        # Net PnL must NOT be double-subtracted
        self.assertAlmostEqual(rec["net_pnl_usd"], 3.45, places=6)
        self.assertAlmostEqual(rec["realized_cash_pnl_usd"], 3.45, places=6)

    def test_m2_propagate_graduated_order_version_and_prewarm(self) -> None:
        class _StubEx:
            def __init__(self) -> None:
                self.dry_run = False
                self._order_version_cache: dict[str, int] = {}
                self.prewarms: list[dict] = []

            def set_token_order_version(self, tok: str, ver: int, verified: bool = False) -> int:
                self._order_version_cache[tok] = int(ver)
                return int(ver)

            def prewarm_token_market_cache(self, tok: str, **kw) -> None:
                self.prewarms.append({"tok": tok, **kw})

        ex = _StubEx()
        harv = types.SimpleNamespace(dry_run=False)

        # 1. Explicit signal/meta propagation (v2/positionIds -> 3; v1 -> 2)
        v_v2 = _propagate_graduated_order_version_and_prewarm(
            ex, "TOK_V2", {"version": "v2"}, harvester=harv, market_id="M1", tick_size=0.01, neg_risk=False
        )
        self.assertEqual(v_v2, 3)
        self.assertEqual(ex._order_version_cache["TOK_V2"], 3)
        self.assertTrue(ex.prewarms[-1]["preserve_fee_cache"])
        self.assertEqual(ex.prewarms[-1]["order_version"], 3)

        v_v1 = _propagate_graduated_order_version_and_prewarm(
            ex, "TOK_V1", {"version": "v1"}, harvester=harv, market_id="M2"
        )
        self.assertEqual(v_v1, 2)
        self.assertEqual(ex._order_version_cache["TOK_V1"], 2)

        # 2. Live mode meta_fetcher hydration + bounded _grad_tourn_meta_cache TTL reuse
        fetch_calls: list[str] = []

        def _fetch_meta(mid: str) -> dict:
            fetch_calls.append(mid)
            return {"id": mid, "positionIds": ["111", "222"]}

        v_hyd = _propagate_graduated_order_version_and_prewarm(
            ex, "TOK_HYD", None, harvester=harv, market_id="M_HYD", meta_fetcher=_fetch_meta, now_ts=1000.0
        )
        self.assertEqual(v_hyd, 3)
        self.assertEqual(fetch_calls, ["M_HYD"])
        self.assertIn("M_HYD", harv._grad_tourn_meta_cache)

        # Uncached second token on same market within 600s reuses _grad_tourn_meta_cache without re-fetching
        v_hyd2 = _propagate_graduated_order_version_and_prewarm(
            ex, "TOK_HYD_2", None, harvester=harv, market_id="M_HYD", meta_fetcher=_fetch_meta, now_ts=1200.0
        )
        self.assertEqual(v_hyd2, 3)
        self.assertEqual(fetch_calls, ["M_HYD"])

    def test_m2_task_db_prune_and_monitor_cycle_budget_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db = PAATaskDB(td_p / "paa_tasks.sqlite3")
            old_iso = "2020-01-01T00:00:00+00:00"
            new_iso = datetime.now(timezone.utc).isoformat()
            with db._connect(immediate=True) as conn:
                for i in range(6):
                    conn.execute(
                        """INSERT INTO financial_snapshots (
                            recorded_at_utc, free_cash_pusd, open_cost_basis_usd, nav_mark_to_bid_usd,
                            nav_resting_maker_usd, verified_realized_net_pnl_usd, raw_ledger_pnl_usd,
                            phantom_adjustment_usd, unrealized_pnl_bid_usd, unrealized_pnl_maker_usd,
                            realized_fees_usd, estimated_slippage_usd, drawdown_from_hwm_usd,
                            capital_utilization_pct, execution_reliability_pct, opportunity_capture_pct,
                            research_ai_cost_usd, infra_cost_usd, net_economic_profit_usd,
                            accounting_discrepancy_usd
                        ) VALUES (?, 100, 0, 100, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 100, 100, 0, 0, 0, 0)""",
                        (old_iso if i < 5 else new_iso,),
                    )
                    conn.execute(
                        "INSERT INTO task_events (timestamp_utc, task_id, component, event_type, details_json) VALUES (?, ?, 'M5', 'TEST', '{}')",
                        (old_iso if i < 5 else new_iso, f"TK_{i}"),
                    )
                    conn.execute(
                        "INSERT INTO paa_tasks (task_id, dedupe_key, category, title, financial_impact_hypothesis, execution_state, created_at_utc, updated_at_utc, completed_at_utc, dependencies_json) VALUES (?, ?, 'TEST', 'old', 'test', ?, ?, ?, ?, '[]')",
                        (f"TK_{i}", f"DK_{i}", "COMPLETED" if i < 5 else "READY", old_iso if i < 5 else new_iso, old_iso if i < 5 else new_iso, old_iso if i < 5 else ""),
                    )

            res = db.prune_and_compact(
                snapshot_retention_days=7,
                event_retention_days=14,
                terminal_task_retention_days=30,
                batch_size=2,
                dry_run=False,
                max_chunks_per_table=1,
                max_wall_sec=5.0,
                checkpoint_mode="PASSIVE",
            )
            self.assertTrue(res["partial"])
            self.assertFalse(res["vacuum_executed"])
            self.assertEqual(res["wal_checkpoint"]["mode"], "PASSIVE")
            self.assertEqual(res["deleted"]["financial_snapshots"], 2)
            self.assertEqual(res["deleted"]["task_events"], 2)
            self.assertEqual(res["deleted"]["paa_tasks"], 2)

            # Monitor _maybe_prune_task_db skips when cycle_elapsed_sec > 15.0
            mock_db = mock.MagicMock()
            mon = PAAMonitor(
                db=mock_db,
                accountant=mock.MagicMock(),
                budget=mock.MagicMock(),
                data_dir=td_p,
                autonomy_cfg={"monitoring": {"db_prune_in_monitor": True, "db_prune_skip_if_cycle_elapsed_sec": 15.0}},
            )
            skip_res = mon._maybe_prune_task_db(now_ts=1_800_000_000.0, cycle_elapsed_sec=18.5)
            self.assertEqual(skip_res["skipped"], "CYCLE_BUDGET_GUARD")
            mock_db.prune_and_compact.assert_not_called()

    def test_m2_audit_losing_trades_barbell_guards_and_legacy_pause_cutoff(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # 1. Contradictory BARBELL opposite-side signal -> PLUMBING_0_PARAM
        rec_contra = {
            "trade_id": "GTRN_M_CONTRA_1",
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "market_id": "M_CONTRA",
            "side": "NO",
            "entry_ts": 1796570000.0,
            "exit_ts": 1796575000.0,
            "net_pnl_usd": -2.50,
            "notional_usd": 5.0,
        }
        sig_opp = {
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "market_id": "M_CONTRA",
            "side": "YES",
            "emitted_ts": 1796570010.0,
            "p_side_model": 0.65,
        }
        out_c = alt.classify_losing_trade_forensics(rec_contra, disk_cfg, barbell_signals=[sig_opp])
        self.assertEqual(out_c["suggested_classification"], "PLUMBING_0_PARAM")

        # 2. Legacy pre-pause T5B weather (entry_ts < PCL074_T5B_WEATHER_PAUSE_TS) -> NOT falsely flagged
        pre_wx = {
            "trade_id": "GTRN_WX_PRE",
            "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "market_id": "M_WX_PRE",
            "question": "Highest temperature in Miami on Dec 6?",
            "side": "NO",
            "entry_ts": alt.PCL074_T5B_WEATHER_PAUSE_TS - 3600.0,
            "net_pnl_usd": -3.0,
            "notional_usd": 6.0,
        }
        out_wx_pre = alt.classify_losing_trade_forensics(pre_wx, disk_cfg, barbell_signals=[])
        self.assertEqual(out_wx_pre["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

        # Post-pause T5B weather -> PLUMBING_0_PARAM
        post_wx = {**pre_wx, "trade_id": "GTRN_WX_POST", "entry_ts": alt.PCL074_T5B_WEATHER_PAUSE_TS + 60.0}
        out_wx_post = alt.classify_losing_trade_forensics(post_wx, disk_cfg, barbell_signals=[])
        self.assertEqual(out_wx_post["suggested_classification"], "PLUMBING_0_PARAM")

        # 3. Legacy pre-pause T4B vs post-pause T4B (DEFAULT_BARBELL_TRACK_PAUSE_TS["T4B_STRIKE_LADDER_CONVEXITY_RV"] == 1796578900.0)
        t4b_cut = alt.DEFAULT_BARBELL_TRACK_PAUSE_TS["T4B_STRIKE_LADDER_CONVEXITY_RV"]
        self.assertEqual(t4b_cut, 1796578900.0)
        pre_t4b = {
            "trade_id": "GTRN_7477735_1",
            "sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "market_id": "7477735",
            "side": "NO",
            "entry_ts": t4b_cut - 1000.0,
            "net_pnl_usd": -3.0,
            "notional_usd": 6.0,
        }
        self.assertEqual(
            alt.classify_losing_trade_forensics(pre_t4b, disk_cfg, barbell_signals=[])["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )
        post_t4b = {**pre_t4b, "trade_id": "GTRN_T4B_POST", "entry_ts": t4b_cut + 10.0}
        self.assertEqual(
            alt.classify_losing_trade_forensics(post_t4b, disk_cfg, barbell_signals=[])["suggested_classification"],
            "PLUMBING_0_PARAM",
        )
        # Wing-veto violation on T4B -> PLUMBING_0_PARAM even pre-pause
        wing_t4b = {**pre_t4b, "deribit_p_side": 0.10705, "p_side_model": 0.18691}
        self.assertEqual(
            alt.classify_losing_trade_forensics(wing_t4b, disk_cfg, barbell_signals=[])["suggested_classification"],
            "PLUMBING_0_PARAM",
        )

    def test_m2_operational_research_journal_r5_sections_and_separation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "config").mkdir(parents=True)
            (root / "config" / "polymarket_strategy_and_risk.json").write_text(
                (REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (root / "config" / "paa_autonomy_config.json").write_text(
                (REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            orch = DominusProfitOrchestrator(repo_root=root)
            sup_ok = {
                "telemetry_source": "local_workspace",
                "live_24x7_services_verified": True,
                "user_units": {"polymarket-live-harvester.service": "active"},
                "financial_metrics_live_only": {
                    "free_cash_pusd": 123.65,
                    "deployed_capital_usd": 64.96,
                    "nav_mark_to_bid_usd": 160.92,
                    "total_book_equity_usd": 188.61,
                    "realized_onchain_net_profit_usd": -235.18,
                    "realized_onchain_net_pnl_usd": -235.18,
                },
                "shadow_benchmarks_non_cash": {
                    "zero_loss_shadow_t1000_pnl_usd": 42.50,
                    "zero_loss_shadow_wins": 12,
                    "paper_oos_validation_pnl_usd": 15.25,
                },
            }
            (orch.data_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 123.65, "risk_halt": False, "active_positions": {}, "closed_positions": []}),
                encoding="utf-8",
            )
            (orch.paa_dir / "monitor_heartbeat.json").write_text(
                json.dumps({"status": "OK", "accounting_ok": True, "anomalies": []}),
                encoding="utf-8",
            )
            entry = orch.write_operational_research_journal(cadence="1h", sup_report=sup_ok, backlog=[])
            self.assertEqual(entry["trading_readiness"], "LIVE")
            self.assertTrue(entry["realized_live"]["is_real_money"])
            self.assertTrue(entry["unrealized_live"]["is_real_money"])
            self.assertFalse(entry["simulated_non_cash"]["is_real_money"])

            md = (orch.autonomy_dir / "OPERATIONAL_RESEARCH_JOURNAL.md").read_text(encoding="utf-8")
            for heading in ("## SYSTEM HEALTH", "## BUGS DISCOVERED", "## PROFITABILITY", "## OPTIMIZATION", "## DEPLOYMENTS", "## TRADING READINESS"):
                self.assertIn(heading, md)
            self.assertIn("is_real_money = True", md)
            self.assertIn("is_real_money = False", md)

            # NO-GO when risk_halt=True; SHADOW ONLY when all live entries paused in strategy config
            (orch.data_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 123.65, "risk_halt": True}),
                encoding="utf-8",
            )
            e_nogo = orch.write_operational_research_journal(
                cadence="15m",
                sup_report={**sup_ok, "financial_metrics_live_only": {**sup_ok["financial_metrics_live_only"], "risk_halt": True}},
                backlog=[],
            )
            self.assertEqual(e_nogo["trading_readiness"], "NO-GO")

            paused_cfg = json.loads((root / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            paused_cfg["riskless_boxes"]["enable_barbell_graduated_live"] = False
            paused_cfg["riskless_boxes"]["enable_guarded_r1_canaries_live"] = False
            paused_cfg["riskless_boxes"]["pause_all_r0_entries"] = True
            (root / "config" / "polymarket_strategy_and_risk.json").write_text(json.dumps(paused_cfg), encoding="utf-8")
            (orch.data_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 123.65, "risk_halt": False}),
                encoding="utf-8",
            )
            e_sh = orch.write_operational_research_journal(
                cadence="15m",
                sup_report={**sup_ok, "live_24x7_services_verified": False},
                backlog=[],
            )
            self.assertEqual(e_sh["trading_readiness"], "SHADOW ONLY")

    # =====================================================================
    # M3 REGRESSION TESTS
    # =====================================================================

    def test_m3_cleanup_orphaned_shm_fast_ticks_and_clob_pong_reconnect(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            shm = td_p / "shm"
            data_d = td_p / "data"
            shm.mkdir()
            data_d.mkdir()
            now_t = 1_800_000_000.0
            f_act = shm / "pm_fast_tick_BTC.json"
            f_fresh = shm / "pm_fast_tick_ETH.json"
            f_live = shm / "pm_fast_tick_SOL.json"
            f_dead = shm / "pm_fast_tick_XRP.json"
            for fp in (f_act, f_fresh, f_live, f_dead):
                fp.write_text("{}", encoding="utf-8")
            os.utime(f_act, (now_t - 500, now_t - 500))
            os.utime(f_fresh, (now_t - 10, now_t - 10))
            os.utime(f_live, (now_t - 500, now_t - 500))
            os.utime(f_dead, (now_t - 500, now_t - 500))
            (data_d / "recorder_sol.pid").write_text("99991", encoding="utf-8")
            (data_d / "recorder_xrp.pid").write_text("99992", encoding="utf-8")

            with mock.patch.object(ptr, "DATA_DIR", data_d), \
                 mock.patch.object(ptr, "_pid_is_alive", side_effect=lambda pid: pid == 99991), \
                 mock.patch.object(ptr.time, "time", return_value=now_t):
                removed = ptr.cleanup_orphaned_shm_fast_ticks({"BTC"}, shm_dir=shm, max_age_sec=120.0)
            self.assertEqual(removed, 1)
            self.assertTrue(f_act.exists())
            self.assertTrue(f_fresh.exists())
            self.assertTrue(f_live.exists())
            self.assertFalse(f_dead.exists())

        # CLOB WS stream reconnects when only "PONG" frames arrive >25s with zero JSON payloads
        rec = ptr.PolymarketDualFeed1HRecorder.__new__(ptr.PolymarketDualFeed1HRecorder)
        rec.asset = "BTC"
        rec.running = True
        rec.riskless_bus_only = False
        rec.clob_ws_connected = False
        rec.last_clob_ws_msg_ts = 0.0
        rec.spot_price = 0.0
        rec._reconnect_clob = False
        rec._last_fast_tick_write = 0.0
        rec._maybe_emit_boundary_lock_trigger = lambda: None
        rec._maybe_write_fast_tick = lambda: None
        rec._refresh_quiet_books_batch = mock.AsyncMock(return_value=1)
        rec.discover_nearest_twap_market = mock.AsyncMock(return_value=None)
        rec._bus_horizon_ws_active = lambda hz, exp, now: False
        rec._new_book = lambda tok: types.SimpleNamespace(
            token_id=tok,
            bids=[(0.49, 100.0)],
            asks=[(0.51, 100.0)],
            tob_version=1,
            last_book_update_ts=1_800_000_000.0,
            prev_best_bid=(0.49, 100.0),
            prev_best_ask=(0.51, 100.0),
        )
        end_dt = datetime.fromtimestamp(1_800_003_600.0, tz=timezone.utc)
        rec.current_market = {"market_id": "M_PONG", "end_dt": end_dt, "tokens": {"UP": "T_UP", "DOWN": "T_DN"}}
        rec.books = {"UP": rec._new_book("T_UP"), "DOWN": rec._new_book("T_DN")}

        fake_clock = {"t": 1_800_000_000.0}

        def _adv_time() -> float:
            return fake_clock["t"]

        class _FakeWS:
            def __init__(self) -> None:
                self.sent: list[str] = []
                self.recvs = 0

            async def send(self, msg: str) -> None:
                self.sent.append(msg)

            async def recv(self) -> str:
                self.recvs += 1
                # Advance clock by 10s per recv so by recv #3 (>25s) only PONGs were seen
                fake_clock["t"] += 10.0
                if self.recvs >= 6:
                    rec.running = False
                return "PONG"

        class _FakeConnect:
            def __init__(self) -> None:
                self.ws = _FakeWS()
                self.enters = 0
                self.disconnected_before_reenter = False

            def __call__(self, *args, **kwargs):
                return self

            async def __aenter__(self):
                self.enters += 1
                if self.enters >= 2:
                    self.disconnected_before_reenter = not rec.clob_ws_connected
                    rec.running = False
                    raise asyncio.CancelledError()
                return self.ws

            async def __aexit__(self, exc_type, exc, tb):
                return False

        conn_mgr = _FakeConnect()

        async def _fake_sleep(_s: float) -> None:
            rec.running = False

        rec_logger = logging.getLogger("PolymarketDualFeed1H")
        with mock.patch.object(ptr.websockets, "connect", conn_mgr), \
             mock.patch.object(ptr.time, "time", side_effect=_adv_time), \
             mock.patch.object(ptr.asyncio, "sleep", side_effect=_fake_sleep), \
             self.assertLogs(rec_logger, level="WARNING") as cm_ws:
            try:
                asyncio.run(rec.stream_polymarket_clob())
            except asyncio.CancelledError:
                pass
        self.assertTrue(conn_mgr.disconnected_before_reenter)
        self.assertFalse(rec.clob_ws_connected)
        self.assertTrue(any("CLOB WS silent for >25s" in m for m in cm_ws.output))

    def test_m3_maybe_preempt_bond1_for_bond3_same_market_real_attrs(self) -> None:
        now_f = 1_800_000_000.0

        async def _run() -> None:
            ev = asyncio.Event()
            vk = "BOND1_KEY_999"
            harv = types.SimpleNamespace(
                _maker_anchor_preempt_events={vk: ev},
                _maker_anchor_preempt_reasons={},
                _claimed_velocity_preempts=set(),
                pending_entry_intents={
                    "I_999": {
                        "live_maker_anchor_inflight": True,
                        "market_id": "M_B3_TEST",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "matched_notional_usd": 0.0,
                        "ts": now_f - 20.0,
                        "inflight_key": vk,
                    }
                },
                _live_maker_anchor_inflight=set(),
                _inflight_maker_anchor_keys={vk},
                _inflight_maker_anchor_types={"SINGLE_LEG_MAKER_LOCK:M_B3_TEST"},
                _prepost_sll_markets={"M_B3_TEST"},
            )
            obs_clears = {"steps": 0}

            async def _releaser() -> None:
                await ev.wait()
                obs_clears["steps"] += 1
                # First clear pending_entry_intents while real attrs remain -> helper MUST keep waiting
                harv.pending_entry_intents.clear()
                await asyncio.sleep(0.08)
                obs_clears["steps"] += 1
                harv._inflight_maker_anchor_keys.clear()
                harv._inflight_maker_anchor_types.clear()
                harv._prepost_sll_markets.clear()

            rel_task = asyncio.create_task(_releaser())
            keys = await maybe_preempt_bond1_for_bond3_same_market(
                harv,
                "M_B3_TEST",
                {"sleeve_source": "BOND3_MULTISOURCE_DEAD_SPLIT", "deterministic_clinch_verified": True},
                now_f,
            )
            await rel_task
            self.assertEqual(keys, [vk])
            self.assertEqual(obs_clears["steps"], 2)
            self.assertEqual(harv._inflight_maker_anchor_keys, set())
            self.assertEqual(harv._inflight_maker_anchor_types, set())
            self.assertEqual(harv._prepost_sll_markets, set())

        asyncio.run(_run())

    def test_m3_resolve_partial_fak_market_buy_fallback_sub_1usd_promotion(self) -> None:
        est_sh, mkt_amt = ple._resolve_partial_fak_market_buy_fallback(
            allow_partial_fak=True,
            side="BUY",
            shares_to_buy=30.0,
            min_order_shares=5.0,
            raw_cap_usd=2.0,
            notional_usd=2.0,
            sweep_shares=35.0,
            worst_acceptable_px=0.0290,
        )
        self.assertIsNotNone(mkt_amt)
        self.assertGreaterEqual(mkt_amt, 1.00)
        self.assertAlmostEqual(mkt_amt, 1.01, places=2)
        self.assertGreaterEqual(est_sh, 34.0)

        # Insufficient cap (< $1.00) fails closed cleanly
        est_fail, amt_fail = ple._resolve_partial_fak_market_buy_fallback(
            allow_partial_fak=True,
            side="BUY",
            shares_to_buy=30.0,
            min_order_shares=5.0,
            raw_cap_usd=0.90,
            notional_usd=0.90,
            sweep_shares=35.0,
            worst_acceptable_px=0.0290,
        )
        self.assertEqual((est_fail, amt_fail), (0.0, None))

    def test_m3_order_version_verified_sidecar_negrisk_prewarm_and_nr_haircut(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            (td_p / "order_version_cache.json").write_text(
                json.dumps({"tok_v2_ver": 2, "tok_v3_unv": 3}),
                encoding="utf-8",
            )
            (td_p / "order_version_verified.json").write_text(
                json.dumps(["tok_v2_ver"]),
                encoding="utf-8",
            )
            with mock.patch.object(ple, "POLYMARKET_DATA_DIR", td_p):
                ex = ple.PolymarketLiveExecutor(dry_run=True, ledger_path=str(td_p / "orders.jsonl"))
                ex._load_order_version_cache_safe()

            self.assertEqual(ex.get_token_order_version("tok_v2_ver"), 2)
            # Unverified hint 3 must NOT clobber CLOB-verified 2
            self.assertEqual(ex.set_token_order_version("tok_v2_ver", 3, verified=False), 2)
            # Unverified 3->2 downgrade ignored when authoritative=False, allowed when authoritative=True
            self.assertEqual(ex.set_token_order_version("tok_v3_unv", 2, verified=False, authoritative=False), 3)
            self.assertEqual(ex.set_token_order_version("tok_v3_unv", 2, verified=False, authoritative=True), 2)

            # prewarm_token_market_cache(..., neg_risk=None) never overwrites neg_risk=True with False
            ex.prewarm_token_market_cache("tok_nr_keep", tick_size="0.01", neg_risk=True)
            ex.prewarm_token_market_cache("tok_nr_keep", tick_size="0.01", neg_risk=None)
            self.assertTrue(ex._neg_risk_cache.get("tok_nr_keep"))

            # execute_negrisk_subset_convert_arb_impl honors per-leg order_version in pre-quantization haircut
            class _StubNREx:
                def __init__(self) -> None:
                    self.dry_run = False
                    self.is_authenticated = True
                    self.client = types.SimpleNamespace(create_order=lambda *a, **kw: None)
                    self.posted: list = []

                def get_token_order_version(self, tok: str) -> int:
                    return 2

                def get_token_tick_size(self, tok: str, price_hint: float = 0.5) -> float:
                    return 0.01

                def get_token_neg_risk(self, tok: str, default: bool = True) -> bool:
                    return True

                def quantize_order_price(self, px: float, tok: str, rounding=None) -> float:
                    return round(px, 2)

            ex_nr = _StubNREx()
            # With fee_rate=0.072 at px=0.50: fee_ps=0.018.
            # If V2 haircut applied: h=0.018/0.50=0.036 -> gross_sh=ceil(10/0.964)=10.38 -> cost_ps=(10.38*0.50)/10=0.5190 -> sum=1.038 > max 1.02 (REJECTED!).
            # If V3 pUSD fee applied: h=0.0 -> gross_sh=10.0 -> pusd_fee=0.018 -> cost_ps=0.5180 -> sum=1.036; with max=1.037, V3 passes haircut check while V2 fails!
            legs = [
                {"token_id": "t_no_1", "question_index": 0, "limit_price": 0.50, "fee_rate": 0.072, "fee_exponent": 1.0, "order_version": 3},
                {"token_id": "t_no_2", "question_index": 1, "limit_price": 0.50, "fee_rate": 0.072, "fee_exponent": 1.0, "order_version": 3},
            ]
            # Verify V2 rejects at max_no_cost_per_share=1.037 because V2 haircut gross-up yields 1.038 > 1.037
            legs_v2 = [{**lg, "order_version": 2} for lg in legs]
            res_v2 = execute_negrisk_subset_convert_arb_impl(
                ex_nr,
                convert_id="NR_OV_V2",
                neg_risk_market_id="0xNR",
                no_legs=legs_v2,
                shares=10.0,
                max_no_cost_per_share=1.037,
                sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",
            )
            self.assertFalse(res_v2["success"])
            self.assertIn("WORST_COST_EXCEEDS_CAP", str(res_v2.get("error") or ""))

            # V3 passes pre-quantization cost cap 1.037 and proceeds to _safe_create_order with 0 haircut (size=10.0, version=3)
            captured_args: list = []

            def _stop_create(fn, order_args, opts=None):
                captured_args.append((order_args.size, getattr(opts, "version", None)))
                raise RuntimeError("STOP_AFTER_COST_CHECK")

            with mock.patch("src.polymarket_research.polymarket_live_executor._safe_create_order", side_effect=_stop_create):
                with self.assertRaises(RuntimeError) as ctx_v3:
                    execute_negrisk_subset_convert_arb_impl(
                        ex_nr,
                        convert_id="NR_OV_V3",
                        neg_risk_market_id="0xNR",
                        no_legs=legs,
                        shares=10.0,
                        max_no_cost_per_share=1.037,
                        sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",
                    )
            self.assertIn("STOP_AFTER_COST_CHECK", str(ctx_v3.exception))
            self.assertEqual(captured_args, [(10.0, 3)])

    # =====================================================================
    # M4 REGRESSION TESTS (Section 4.2 Specs)
    # =====================================================================

    def test_m4_t4b_dual_list_pause_macro_cap_and_auto_graduator_block(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        # PCL-153 (v11.0 Dual-Bucket Positive-CLV): T4B (-2,292 bps CLV) & T9J (-1,670 bps) are quarantined in wave2_deferred_barbell_tracks
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["barbell_graduated_tracks"])
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["graduated_wave1_allowed_barbell_tracks"])
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["wave2_deferred_barbell_tracks"])
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb.get("barbell_track_nav_pct_overrides") or {})
        self.assertTrue(rb["barbell_t4b_maker_only_live"])
        self.assertNotIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", rb["barbell_graduated_tracks"])
        self.assertNotIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", rb["graduated_wave1_allowed_barbell_tracks"])
        self.assertAlmostEqual(float(rb["non_r0_max_per_macro_factor_usd"]), 500.0, places=4)
        self.assertAlmostEqual(float(rb["non_r0_max_per_macro_factor_nav_pct"]), 0.45, places=4)
        self.assertAlmostEqual(float(rb["non_r0_max_per_factor_direction_usd"]), 200.0, places=4)
        self.assertAlmostEqual(float(rb["barbell_net_delta_crypto_cap_usd"]), 200.0, places=4)
        self.assertAlmostEqual(float(rb["barbell_net_delta_crypto_cap_nav_pct"]), 0.16, places=4)
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", bsa.PROMOTED_LIVE_BARBELL_TRACKS)

        # Auto-graduator with 24 passing T4B clusters skips T4B via SKIPPED_OUTSIDE_WAVE1_ALLOWLIST
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "shadow_rewards_lab"
            prod_dir = root / "polymarket"
            bb_dir = root / "barbell_shadow_arena"
            for d in (lab_dir, prod_dir, bb_dir):
                d.mkdir(parents=True)
            cfg_p = root / "strategy.json"
            import copy as _copy
            test_ag_cfg = _copy.deepcopy(disk_cfg)
            test_ag_cfg["riskless_boxes"]["single_leg_post_clinch_only_mode"] = False
            cfg_p.write_text(json.dumps(test_ag_cfg, indent=2), encoding="utf-8")
            clusters = []
            for i in range(24):
                win = (i % 5) != 0
                pnl = 4.0 if win else -2.0
                clusters.append({
                    "cluster_id": f"LADDER:ETH:{i}",
                    "market_id": f"M_4B_{i}",
                    "outcome": 1.0 if win else 0.0,
                    "p_model": 0.80 if win else 0.55,
                    "entry_px": 0.60 if win else 0.54,
                    "realized_pnl_usd": pnl,
                    "realized_pnl_15x_usd": pnl - 0.1,
                })
            bb_p = bb_dir / "barbell_shadow_state.json"
            bb_p.write_text(json.dumps({
                "schema": "dominus_barbell_shadow_v1",
                "started_ts": now_f - 30 * 86400.0,
                "updated_ts": now_f - 10.0,
                "nav_usd": 1000.0,
                "feed_health": {
                    "events_total": 100,
                    "books_requested": 100,
                    "books_fetched": 98,
                    "deribit_ccys": ["BTC", "ETH"],
                    "espn_games": 10,
                    "xtracker_windows": 0,
                    "hrrr_stations": 0,
                    "reward_pools": 0,
                    "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS),
                },
                "tracks": {
                    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": {"open_positions": {}, "resting_quotes": {}, "closed_trades": clusters},
                },
            }), encoding="utf-8")
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 200.0, "reconciled_nav_usd": 200.0, "risk_halt": False, "closed_positions": []}),
                encoding="utf-8",
            )
            res = agsw.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                barbell_state_path=bb_p,
                apply=True,
                now_ts=now_f,
            )
            self.assertNotIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", (res.get("domains_state") or {}).get("barbell_tracks") or {})
            t9j_acts = [a for a in (res.get("actions") or []) if (a.get("track") or a.get("track_id")) == "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV"]
            self.assertTrue(
                any(a.get("action") in {"SKIPPED_OUTSIDE_WAVE1_ALLOWLIST", "SKIPPED_WAVE2_DEFERRED", "SKIPPED_QUARANTINED"} for a in t9j_acts),
                msg=res.get("actions"),
            )

    def test_m4_t4b_probability_scaled_and_logit_wing_veto(self) -> None:
        self.assertTrue(bsa.is_t4b_deribit_wing_vetoed(0.18691, 0.10705))
        self.assertFalse(bsa.is_t4b_deribit_wing_vetoed(0.5245, 0.4909))

    def test_m4_t4c_priority_and_cross_track_contradiction_suppression(self) -> None:
        now_f = 1_800_000_000.0
        end_iso = datetime.fromtimestamp(now_f + 3.0 * 86400.0, tz=timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # ETH spot=1480, IV=0.60 -> P_deribit(ETH > 1300) ~ 0.89 (NO fair ~ 0.11).
            # Book on M_1300 priced cheap YES (0.80/0.82) -> T4C emits YES on M_1300;
            # Ladder convexity on 1200/1300/1400 would favor NO on M_1300 -> MUST be suppressed by T4C!
            m_1200 = {
                "id": "M_1200", "conditionId": "C_1200",
                "question": "Will the price of Ethereum be above $1,200 on December 9?",
                "clobTokenIds": '["TY_1200", "TN_1200"]', "outcomes": '["Yes", "No"]',
                "volumeNum": 50000.0, "feesEnabled": False, "endDate": end_iso,
            }
            m_1300 = {
                "id": "M_1300", "conditionId": "C_1300",
                "question": "Will the price of Ethereum be above $1,300 on December 9?",
                "clobTokenIds": '["TY_1300", "TN_1300"]', "outcomes": '["Yes", "No"]',
                "volumeNum": 50000.0, "feesEnabled": False, "endDate": end_iso,
            }
            m_1400 = {
                "id": "M_1400", "conditionId": "C_1400",
                "question": "Will the price of Ethereum be above $1,400 on December 9?",
                "clobTokenIds": '["TY_1400", "TN_1400"]', "outcomes": '["Yes", "No"]',
                "volumeNum": 50000.0, "feesEnabled": False, "endDate": end_iso,
            }
            bks = {
                "TY_1200": L2BookSnapshot(token_id="TY_1200", bids=[(0.89, 500.0)], asks=[(0.91, 500.0)], ts=now_f),
                "TN_1200": L2BookSnapshot(token_id="TN_1200", bids=[(0.09, 500.0)], asks=[(0.11, 500.0)], ts=now_f),
                "TY_1300": L2BookSnapshot(token_id="TY_1300", bids=[(0.80, 500.0)], asks=[(0.82, 500.0)], ts=now_f),
                "TN_1300": L2BookSnapshot(token_id="TN_1300", bids=[(0.18, 500.0)], asks=[(0.20, 500.0)], ts=now_f),
                "TY_1400": L2BookSnapshot(token_id="TY_1400", bids=[(0.44, 500.0)], asks=[(0.46, 500.0)], ts=now_f),
                "TN_1400": L2BookSnapshot(token_id="TN_1400", bids=[(0.54, 500.0)], asks=[(0.56, 500.0)], ts=now_f),
            }
            der_snap = {
                "ETH": {
                    "spot": 1480.0,
                    "options": [
                        (3.0, 1200.0, 0.62),
                        (3.0, 1300.0, 0.60),
                        (3.0, 1400.0, 0.58),
                        (3.0, 1500.0, 0.57),
                    ],
                }
            }
            ev_eth = {"id": "EV_ETH_LAD", "title": "Ethereum price on Dec 9?", "markets": [m_1200, m_1300, m_1400]}
            arena.run_cycle_with_data(
                now_ts=now_f,
                top_events=[ev_eth],
                newest_markets=[],
                disputed_markets=[],
                books=bks,
                deribit_snap=der_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
            )
            # T4C evaluated first and populated _cycle_t4c_views
            self.assertIn("MID:M_1300", arena._cycle_t4c_views)
            self.assertEqual(arena._cycle_t4c_views["MID:M_1300"]["signal_side"], "YES")
            # T4B MUST NOT open or emit NO on M_1300
            self.assertEqual(arena.state["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["open_positions"], {})
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            sigs = [json.loads(ln) for ln in sig_p.read_text(encoding="utf-8").splitlines() if ln.strip()] if sig_p.exists() else []
            self.assertFalse(any(s["track_id"] == "T4B_STRIKE_LADDER_CONVEXITY_RV" and s["market_id"] == "M_1300" for s in sigs))
            self.assertTrue(any(s["track_id"] == "T4C_MIDRANGE_DERIBIT_IV_SKEW" and s["market_id"] == "M_1300" and s["side"] == "YES" for s in sigs))

    def test_m4_evaluate_feed_health_prunes_paused_tracks_only(self) -> None:
        now_f = 1_800_000_000.0
        base_state = {
            "updated_ts": now_f - 10.0,
            "feed_health": {
                "events_total": 100,
                "books_requested": 100,
                "books_fetched": 95,
                "deribit_ccys": ["BTC", "ETH"],
                "espn_games": 12,
                "xtracker_windows": 0,
                "hrrr_stations": 0,
                "reward_pools": 0,
                "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS),
            },
        }
        fh_ok = ebg.evaluate_feed_health(base_state, now_ts=now_f)
        self.assertTrue(fh_ok["ok"], msg=fh_ok)

        # Missing required active feed espn or deribit fails feed_health
        no_espn = {**base_state, "feed_health": {**base_state["feed_health"], "espn_games": 0}}
        self.assertFalse(ebg.evaluate_feed_health(no_espn, now_ts=now_f)["ok"])

        no_der = {**base_state, "feed_health": {**base_state["feed_health"], "deribit_ccys": []}}
        self.assertFalse(ebg.evaluate_feed_health(no_der, now_ts=now_f)["ok"])

        # With paused_tracks=[] and xtracker_windows=0 -> fails because T2D requires xtracker
        unpaused = {**base_state, "feed_health": {**base_state["feed_health"], "paused_tracks": []}}
        self.assertFalse(ebg.evaluate_feed_health(unpaused, now_ts=now_f)["ok"])

    def test_m4_t5a_multi_fill_limit_100_day_week_month_and_cohort_aggregation(self) -> None:
        now_f = 1_800_000_000.0
        seen_urls: list[str] = []

        def _fake_http(url: str, timeout: float = 7.0):
            seen_urls.append(url)
            if "/v2/leaderboard" in url:
                if "category=CRYPTO" in url and "time_period=DAY" in url:
                    return {
                        "data": [
                            {"user_id": "0xspec_a", "pnl": 25000.0, "volume": 100000.0},
                            {"user_id": "0xspec_b", "pnl": 18000.0, "volume": 90000.0},
                        ]
                    }
                return {"data": []}
            if "/v2/activity" in url:
                return {
                    "data": [
                        {
                            "timestamp": now_f - 120.0,
                            "side": "BUY",
                            "condition_id": "0xcid_t5a_1",
                            "usdc_size": 150.0,
                            "price": 0.62,
                            "outcome": "YES",
                        },
                        {
                            "timestamp": now_f - 90.0,
                            "side": "BUY",
                            "condition_id": "0xcid_t5a_1",
                            "usdc_size": 120.0,
                            "price": 0.63,
                            "outcome": "YES",
                        },
                    ]
                }
            return {}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            cohorts = bsa.fetch_smart_money_cohort_signals(now_f, max_wallets=10)

        lb_urls = [u for u in seen_urls if "/v2/leaderboard" in u]
        act_urls = [u for u in seen_urls if "/v2/activity" in u]
        self.assertTrue(any("time_period=DAY" in u for u in lb_urls))
        self.assertTrue(any("time_period=WEEK" in u for u in lb_urls))
        self.assertTrue(any("time_period=MONTH" in u for u in lb_urls))
        self.assertTrue(len(act_urls) >= 2 and all("limit=100" in u for u in act_urls), msg=act_urls)
        self.assertIn("0xcid_t5a_1", cohorts)
        self.assertEqual(cohorts["0xcid_t5a_1"]["n_specialists"], 2)
        self.assertAlmostEqual(cohorts["0xcid_t5a_1"]["cohort_notional_usd"], 540.0, places=2)

    # =====================================================================
    # GATE 2 REPAIR REGRESSION TESTS
    # =====================================================================

    def test_gate2_evaluate_feed_health_and_track_reject_tampered_paused_tracks(self) -> None:
        now_f = 1_800_000_000.0
        tampered_paused = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_CRYPTO_BOUNDARY_AND_TAIL",
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
            "T4E_SPORTS_HEAVY_FAV_MAKER",
            "T4F_LIVE_SCOREBOARD_WINPROB",
            "S1_INPLAY_DELAY_MM",
        ]
        tampered_state = {
            "updated_ts": now_f - 10.0,
            "paused_tracks": list(tampered_paused),
            "feed_health": {
                "events_total": 100,
                "books_requested": 100,
                "books_fetched": 96,
                "deribit_ccys": [],
                "espn_games": 0,
                "xtracker_windows": 0,
                "hrrr_stations": 0,
                "reward_pools": 0,
                "paused_tracks": list(tampered_paused),
            },
        }
        fh_bad = ebg.evaluate_feed_health(tampered_state, now_ts=now_f)
        self.assertFalse(fh_bad["ok"], msg=fh_bad)
        # Only canonical PAUSED_LIVE_SHADOW_TRACKS survive intersection; active tracks are never pruned
        for active_tid in (
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_CRYPTO_BOUNDARY_AND_TAIL",
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
        ):
            self.assertNotIn(active_tid, fh_bad["paused_tracks"])
        self.assertIn("deribit", fh_bad["active_required_feeds"])
        self.assertIn("espn", fh_bad["active_required_feeds"])

        # Passing 30d synthetic clusters still fails graduation with FAIL_FEED_UNHEALTHY
        passing_clusters = [
            {
                "cluster_id": f"CL_{i}",
                "market_id": f"M_{i}",
                "outcome": 1.0,
                "p_model": 0.80,
                "entry_px": 0.55,
                "realized_pnl_usd": 3.0,
                "realized_pnl_15x_usd": 2.9,
            }
            for i in range(30)
        ]
        ev_t2c = ebg.evaluate_track(
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            {"open_positions": {}, "resting_quotes": {}, "closed_trades": passing_clusters},
            elapsed_hours=200.0,
            virtual_nav_usd=1000.0,
            feed_eval=fh_bad,
        )
        self.assertEqual(ev_t2c["gates"]["feed_health"]["status"], "FAIL")
        self.assertEqual(ev_t2c["verdict"], "FAIL_FEED_UNHEALTHY")

        ev_t2b = ebg.evaluate_track(
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
            {"open_positions": {}, "resting_quotes": {}, "closed_trades": passing_clusters},
            elapsed_hours=200.0,
            virtual_nav_usd=1000.0,
            feed_eval=fh_bad,
        )
        self.assertEqual(ev_t2b["gates"]["feed_health"]["status"], "FAIL")
        self.assertEqual(ev_t2b["verdict"], "FAIL_FEED_UNHEALTHY")

        # Even if feed_eval dict itself is directly forged with active tracks in paused_tracks/pruned_feeds,
        # evaluate_track() refuses to prune required feeds for non-canonical tracks!
        forged_feed_eval = {
            **fh_bad,
            "paused_tracks": list(tampered_paused),
            "pruned_feeds": ["deribit", "espn", "xtracker", "hrrr", "reward_pools"],
        }
        ev_t2c_forged = ebg.evaluate_track(
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            {"open_positions": {}, "resting_quotes": {}, "closed_trades": passing_clusters},
            elapsed_hours=200.0,
            virtual_nav_usd=1000.0,
            feed_eval=forged_feed_eval,
        )
        self.assertEqual(ev_t2c_forged["gates"]["feed_health"]["status"], "FAIL")
        self.assertEqual(ev_t2c_forged["verdict"], "FAIL_FEED_UNHEALTHY")

        # Canonical PAUSED_LIVE_SHADOW_TRACKS (T2D, T3A_HRRR, etc.) with healthy deribit/espn/core -> ok == True
        canonical_state = {
            "updated_ts": now_f - 10.0,
            "feed_health": {
                "events_total": 100,
                "books_requested": 100,
                "books_fetched": 96,
                "deribit_ccys": ["BTC", "ETH"],
                "espn_games": 5,
                "xtracker_windows": 0,
                "hrrr_stations": 0,
                "reward_pools": 0,
                "paused_tracks": sorted(ebg.PAUSED_LIVE_SHADOW_TRACKS),
            },
        }
        fh_ok = ebg.evaluate_feed_health(canonical_state, now_ts=now_f)
        self.assertTrue(fh_ok["ok"], msg=fh_ok)
        self.assertIn("T2D_MENTIONS_AND_HAWKES_COUNTS", fh_ok["paused_tracks"])
        self.assertIn("T3A_HRRR_WEATHER_NO", fh_ok["paused_tracks"])

    def test_gate2_task_db_and_monitor_prune_survive_concurrent_writer_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            db = PAATaskDB(td_p / "paa_tasks.sqlite3")
            old_iso = "2020-01-01T00:00:00+00:00"
            new_iso = datetime.now(timezone.utc).isoformat()
            with db._connect(immediate=True) as conn:
                for i in range(4):
                    conn.execute(
                        """INSERT INTO financial_snapshots (
                            recorded_at_utc, free_cash_pusd, open_cost_basis_usd, nav_mark_to_bid_usd,
                            nav_resting_maker_usd, verified_realized_net_pnl_usd, raw_ledger_pnl_usd,
                            phantom_adjustment_usd, unrealized_pnl_bid_usd, unrealized_pnl_maker_usd,
                            realized_fees_usd, estimated_slippage_usd, drawdown_from_hwm_usd,
                            capital_utilization_pct, execution_reliability_pct, opportunity_capture_pct,
                            research_ai_cost_usd, infra_cost_usd, net_economic_profit_usd,
                            accounting_discrepancy_usd
                        ) VALUES (?, 100, 0, 100, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 100, 100, 0, 0, 0, 0)""",
                        (old_iso if i < 3 else new_iso,),
                    )

            mon = PAAMonitor(
                db=db,
                accountant=mock.MagicMock(),
                budget=mock.MagicMock(),
                data_dir=td_p,
                autonomy_cfg={
                    "monitoring": {
                        "db_prune_in_monitor": True,
                        "db_prune_interval_sec": 3600.0,
                        "db_prune_max_wall_sec": 3.5,
                        "db_prune_checkpoint_mode": "PASSIVE",
                        "db_prune_busy_timeout_ms": 500,
                    }
                },
            )

            lock_acquired = threading.Event()
            lock_errors: list[str] = []

            def _hold_writer_lock() -> None:
                c = sqlite3.connect(str(db.db_path), timeout=5.0, isolation_level=None)
                try:
                    c.execute("PRAGMA busy_timeout=5000;")
                    c.execute("BEGIN IMMEDIATE;")
                    lock_acquired.set()
                    time.sleep(2.4)
                    c.execute("COMMIT;")
                except Exception as exc:
                    lock_errors.append(repr(exc))
                    lock_acquired.set()
                finally:
                    c.close()

            t = threading.Thread(target=_hold_writer_lock, daemon=True)
            t.start()
            try:
                self.assertTrue(lock_acquired.wait(timeout=3.0))

                t0 = time.monotonic()
                res_db = db.prune_and_compact(
                    snapshot_retention_days=7,
                    event_retention_days=14,
                    terminal_task_retention_days=30,
                    batch_size=2,
                    dry_run=False,
                    max_chunks_per_table=3,
                    max_wall_sec=3.5,
                    checkpoint_mode="PASSIVE",
                    checkpoint_busy_timeout_ms=500,
                )
                dt_db = time.monotonic() - t0
                self.assertLess(dt_db, 2.5)
                self.assertTrue(res_db.get("partial"), msg=res_db)
                self.assertTrue(res_db.get("lock_contention"), msg=res_db)
                self.assertEqual((res_db.get("wal_checkpoint") or {}).get("reason"), "DB_LOCK_CONTENTION")

                t1 = time.monotonic()
                res_mon = mon._maybe_prune_task_db(now_ts=1_800_000_000.0, cycle_elapsed_sec=0.1)
                dt_mon = time.monotonic() - t1
                self.assertLess(dt_mon, 2.5)
                self.assertIsInstance(res_mon, dict)
                self.assertTrue(res_mon.get("partial"), msg=res_mon)
                self.assertTrue(
                    bool(res_mon.get("lock_contention")) or res_mon.get("skipped") == "DB_LOCK_CONTENTION",
                    msg=res_mon,
                )
            finally:
                t.join(timeout=6.0)
            self.assertEqual(lock_errors, [])

    def test_gate2_dash_range_crypto_beta_cap_and_strike_hi_propagation(self) -> None:
        # Dash, en-dash, and "to" ranges without explicit strike_hi must resolve to ("CRYPTO_BETA", "RANGE")
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will the price of Ethereum be $1,400-$1,500 on December 7?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "RANGE"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "$90,000\u2013$95,000",
                "asset": "BTC",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "RANGE"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "$150 to $160",
                "asset": "SOL",
                "side": "NO",
            }),
            ("CRYPTO_BETA", "RANGE"),
        )

        # Headroom enforces dedicated $7.00 RANGE cap even when UP is full at $14.00 and strike_hi is omitted
        now_f = 1_800_000_000.0
        rb_cfg = {
            "non_r0_max_per_factor_direction_usd": 14.0,
            "non_r0_max_per_macro_factor_usd": 28.0,
        }
        harv = types.SimpleNamespace(
            reconciled_nav_usd=300.0,
            total_account_equity=300.0,
            live_bankroll=300.0,
            active_positions={
                "P_UP": {
                    "sleeve": "BARBELL_T4C_DERIBIT_IV",
                    "question": "Will BTC be above $95,000?",
                    "side": "YES",
                    "notional_usd": 14.0,
                },
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
        )
        cand_dash = {
            "live_sleeve": "BARBELL_T4C_DERIBIT_IV",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "question": "Will the price of Ethereum be $1,400-$1,500 on December 7?",
            "side": "YES",
        }
        hr = compute_pretrade_scenario_wall_headroom_usd(
            harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_IV", candidate_box=cand_dash, now_ts=now_f
        )
        self.assertAlmostEqual(hr, 7.0, places=2)

        # _emit_generic_barbell_live_signal forwards strike and strike_hi to live_graduated_signals.jsonl
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._emit_generic_barbell_live_signal(
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                sig_prefix="BB_T4C_RNG",
                cand={
                    "market_id": "M_ETH_RNG",
                    "side": "YES",
                    "asset": "ETH",
                    "strike": 1400.0,
                    "strike_hi": 1500.0,
                    "entry_px": 0.45,
                    "limit_px": 0.45,
                    "p_model": 0.56,
                    "edge_bps": 1100.0,
                    "notional_usd": 6.5,
                },
                m={
                    "id": "M_ETH_RNG",
                    "conditionId": "C_ETH_RNG",
                    "question": "Will the price of Ethereum be $1,400-$1,500 on December 7?",
                    "endDate": datetime.fromtimestamp(now_f + 86400.0, tz=timezone.utc).isoformat(),
                    "feesEnabled": False,
                    "negRisk": True,
                },
                eid="EV_ETH_RNG",
                tok="TOK_ETH_RNG",
                category="crypto",
                now_ts=now_f,
            )
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_p.exists())
            rows = [json.loads(ln) for ln in sig_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows), 1)
            self.assertAlmostEqual(float(rows[0]["strike"]), 1400.0, places=4)
            self.assertAlmostEqual(float(rows[0]["strike_hi"]), 1500.0, places=4)

    def test_gate2_reconcile_authoritative_ledger_exit_fee_no_double_count(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            state_doc = {
                "live_bankroll": 150.0,
                "active_positions": {},
                "closed_positions": [
                    {
                        "trade_id": "GTRN_FEE_1",
                        "sleeve": "BARBELL_T4C_DERIBIT_IV",
                        "market_id": "M_F1",
                        "notional_usd": 10.0,
                        "net_pnl_usd": 1.25,
                        "entry_fee_cash_usd": 0.15,
                        "exit_fee_usd": 0.05,
                        "fee_usd": 0.20,
                        "closed_at_ts": now_f - 100.0,
                    },
                    {
                        "trade_id": "GTRN_FEE_2",
                        "sleeve": "BARBELL_T4C_DERIBIT_IV",
                        "market_id": "M_F2",
                        "notional_usd": 8.0,
                        "net_pnl_usd": 0.80,
                        "entry_fee_cash_usd": 0.10,
                        "exit_fee_usd": 0.00,
                        "fee_usd": 0.10,
                        "closed_at_ts": now_f - 50.0,
                    },
                    {
                        "trade_id": "GTRN_FEE_3",
                        "sleeve": "BARBELL_T4C_DERIBIT_IV",
                        "market_id": "M_F3",
                        "notional_usd": 12.0,
                        "net_pnl_usd": 0.95,
                        "entry_fee_cash_usd": 0.06,
                        "exit_fee_usd": 0.09,
                        "realized_exit_fee": 0.04,
                        "fee_usd": 0.15,
                        "closed_at_ts": now_f - 10.0,
                    },
                ],
            }
            (td_p / "live_harvester_state.json").write_text(json.dumps(state_doc), encoding="utf-8")
            ledger = pac.reconcile_authoritative_ledger(live_rpc_check=False, data_dir=td_p)
            # Row 1: 0.15 + 0.05 = 0.20; Row 2: 0.10 + 0.00 = 0.10; Row 3: 0.06 + 0.04 = 0.10 -> Total 0.40 (no fee_usd double-count)
            self.assertAlmostEqual(ledger["total_realized_fees_paid_usd"], 0.40, places=4)
            sl_row = ledger["live_by_sleeve"]["BARBELL_T4C_DERIBIT_IV"]
            self.assertAlmostEqual(sl_row["fees_usd"], 0.40, places=4)
            self.assertAlmostEqual(ledger["verified_realized_net_profit_usd"], 3.00, places=4)

    def test_23_daemon_runtime_bug_scanner_and_forensic_clear_lifecycle(self) -> None:
        import os
        import audit_losing_trades as alt
        from scripts import paa_autonomous_controller as pac

        with tempfile.TemporaryDirectory() as td:
            root_p = Path(td)
            pm_dir = root_p / "polymarket"
            bb_dir = root_p / "barbell_shadow_arena"
            pm_dir.mkdir(parents=True, exist_ok=True)
            bb_dir.mkdir(parents=True, exist_ok=True)

            # Use 2026-12-06 19:00:00 UTC as synthetic reference timestamp
            from datetime import datetime, timezone
            now_dt = datetime(2026, 12, 6, 19, 0, 0, tzinfo=timezone.utc)
            now_ts = now_dt.timestamp()

            # Old traceback (40m ago -> ignored) + Fresh traceback (2m ago -> alerted)
            harv_log = pm_dir / "live_harvester.log"
            harv_log.write_text(
                "[2026-12-06 18:20:00,100 UTC] [ERROR] Old transient failure\n"
                "Traceback (most recent call last):\n"
                '  File "/app/old.py", line 10, in run\n'
                "ValueError: stale_old_bug\n"
                "[2026-12-06 18:58:00,250 UTC] [ERROR] Unhandled cycle exception\n"
                "Traceback (most recent call last):\n"
                '  File "/app/harvester.py", line 42, in step\n'
                "KeyError: 'missing_quote_field'\n",
                encoding="utf-8",
            )
            os.utime(harv_log, (now_ts, now_ts))

            bb_log = bb_dir / "barbell_shadow.log"
            bb_log.write_text(
                "[2026-12-06 18:59:10 UTC] [CRITICAL] [BARBELL-SHADOW] Feed schema invariant broken\n",
                encoding="utf-8",
            )
            os.utime(bb_log, (now_ts, now_ts))

            bugs = pac.scan_recent_daemon_runtime_bugs(data_pm=pm_dir, lookback_sec=900.0, now_ts=now_ts)
            self.assertEqual(len(bugs), 2)
            kinds = {b["kind"] for b in bugs}
            self.assertEqual(kinds, {"UNHANDLED_TRACEBACK", "CRITICAL_LOG"})
            self.assertTrue(any("missing_quote_field" in b["exception"] for b in bugs))
            self.assertFalse(any("stale_old_bug" in b["exception"] for b in bugs))

            bus_info = {
                "core_units": {
                    "polymarket-live-harvester.service": "active",
                    "polymarket-recorder.service": "active",
                    "polymarket-alpha124-shadow.service": "active",
                    "polymarket-barbell-shadow-arena.service": "active",
                },
                "shm_bus_ages_sec": {"pm_fast_tick_BTC.json": 1.2, "pm_fast_tick_ETH.json": 150.0},
                "barbell_state_age_sec": 120.0,
                "runtime_bug_alerts": bugs,
            }
            alerts = alt.evaluate_bus_and_runtime_alerts(bus_info)
            codes = [a["code"] for a in alerts]
            self.assertIn("RECORDER_SHM_BUS_STALE", codes)
            self.assertEqual(codes.count("UNHANDLED_RUNTIME_TRACEBACK"), 2)

            # Clearing one bug signature suppresses it on subsequent checks without hiding the remaining bug
            tb_sig = next(b["signature"] for b in bugs if b["kind"] == "UNHANDLED_TRACEBACK")
            with mock.patch("time.time", return_value=now_ts + 5.0):
                alt.clear_runtime_bug(tb_sig, "Patched missing_quote_field guard", data_dir=pm_dir)
            st_loaded = alt.load_audit_state(data_dir=pm_dir)
            alerts_after = alt.evaluate_bus_and_runtime_alerts(
                {"core_units": bus_info["core_units"], "shm_bus_ages_sec": {"pm_fast_tick_BTC.json": 1.2}, "runtime_bug_alerts": bugs},
                cleared_bug_signatures=st_loaded.get("cleared_bug_signatures"),
            )
            self.assertEqual(len(alerts_after), 1)
            self.assertNotEqual(alerts_after[0].get("signature"), tb_sig)

    def test_24_barbell_arena_and_multi_asset_shm_bus_autorecovery_with_cooldown(self) -> None:
        import os
        from scripts import paa_autonomous_controller as pac

        with tempfile.TemporaryDirectory() as td:
            root_p = Path(td)
            fake_home = root_p / "home"
            u_dir = fake_home / ".config" / "systemd" / "user"
            u_dir.mkdir(parents=True, exist_ok=True)
            (u_dir / "polymarket-barbell-shadow-arena.service").write_text("[Unit]\n", encoding="utf-8")

            pm_dir = root_p / "data" / "polymarket"
            paa_dir = pm_dir / "paa"
            bb_dir = root_p / "data" / "barbell_shadow_arena"
            shm_dir = root_p / "shm"
            for d in (pm_dir, paa_dir, bb_dir, shm_dir):
                d.mkdir(parents=True, exist_ok=True)

            now_ts = time.time()
            # Fresh BTC (2s), Stale ETH (65s > 45s)
            btc_f = shm_dir / "pm_fast_tick_BTC.json"
            eth_f = shm_dir / "pm_fast_tick_ETH.json"
            btc_f.write_text("{}", encoding="utf-8")
            eth_f.write_text("{}", encoding="utf-8")
            os.utime(btc_f, (now_ts - 2.0, now_ts - 2.0))
            os.utime(eth_f, (now_ts - 65.0, now_ts - 65.0))

            # Stale Barbell state (1000s > 900s)
            bb_state = bb_dir / "barbell_shadow_state.json"
            bb_state.write_text("{}", encoding="utf-8")
            os.utime(bb_state, (now_ts - 1000.0, now_ts - 1000.0))

            cmds: list[str] = []

            def _fake_sh(cmd: str, timeout: float = 10.0):
                cmds.append(cmd)
                if "is-active" in cmd:
                    return 0, "active"
                if "MainPID" in cmd:
                    return 0, "12345"
                if "ps -o etimes=" in cmd:
                    return 0, "900"
                return 0, ""

            orig_path = pac.Path

            def _patched_path(arg=""):
                if str(arg) == "/dev/shm":
                    return shm_dir
                return orig_path(arg)

            with (
                mock.patch.object(pac, "_sh", side_effect=_fake_sh),
                mock.patch.object(pac.sys, "platform", "linux"),
                mock.patch.object(orig_path, "home", return_value=fake_home),
                mock.patch.object(pac, "Path", side_effect=_patched_path),
                mock.patch.object(pac, "DATA_PM", pm_dir),
                mock.patch.object(pac, "PAA_DIR", paa_dir),
            ):
                op1, inc1 = pac.check_operational_status(auto_recover_safe=True, riskless_only=True)
                self.assertTrue(any("restart polymarket-recorder.service" in c for c in cmds))
                self.assertTrue(any("restart polymarket-barbell-shadow-arena.service" in c for c in cmds))
                self.assertIn("polymarket-barbell-shadow-arena.service", op1["systemd_units"])
                self.assertGreaterEqual(len(inc1), 2)

                # Immediate second call within 180s cooldown must NOT loop-restart recorder again
                cmds.clear()
                _, _ = pac.check_operational_status(auto_recover_safe=True, riskless_only=True)
                self.assertFalse(any("restart polymarket-recorder.service" in c for c in cmds))


if __name__ == "__main__":
    unittest.main()
