"""
PCL-041 Unit & E2E Tests:
  1. `27_A7_ZERO_BLEED_SHIELD` zero-bleed 48h graduation gate, PermissionGate-enforced unfreeze,
     overlay merge (fails closed without human approval JSON, unlocks with valid human approval JSON,
     and keeps legacy Domain A tracks frozen!), and tight `$1.00` post-graduation rollback.
  2. Wave B Barbell (`T2B_SPORTS_SHARP_ANCHOR`, `T2C_DERIBIT_IV_AND_MACRO_LADDERS`, `S4A_DISPUTED_COMPLETE_SET_MERGE`)
     & Directional Alpha (`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`, `P1_SHORT_OVERREACTION_REVERSION__HOLD`)
     graduation evaluators (anti-small-sample, anti-single-cluster, anti-outlier LBO, PF, CI95, BSS)
     + `auto_graduate_shadow_winners.py` Stage-1 Canary auto-promotion, 7d/10-trade scale-up, and live rollback.
  3. `graduated_tournament_live_executor.py` E2E live execution bridge:
     - Dormant when disabled; blocks ungraduated tracks & `D-001` KMIA markets & `<120s` T2B pre-game kickoff;
     - Re-walks live L2 book, sizes strictly at `<= 3%` NAV canary clip, mirrors `active_positions` +
       `pending_entry_intents` for `PAAAccountant`, settles & records canonical `sleeve`, and respects isolated
       `GRAD_TOURN` UTC daily loss circuit breaker without affecting pure-`R0` or `R1`.
  4. `PermissionGate.inspect_candidate_diff == (True, [])` and `check_executor_strict_r0_sleeve_impl` double-lock.
"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401


def _make_27_a7_arena_state(
    *,
    now_ts: float,
    hours: float = 49.0,
    gross_usd: float = 2.80,
    scratch_usd: float = 0.0,
    fills_1leg: int = 0,
    max_loss: float = 0.0,
) -> dict:
    mins = int(round(hours * 60.0))
    daily_gross = {"2026-11-28": round(gross_usd * 0.48, 4), "2026-11-29": round(gross_usd * 0.52, 4)}
    daily_scratch = {"2026-11-28": round(scratch_usd * 0.5, 4), "2026-11-29": round(scratch_usd * 0.5, 4)}
    daily_net = {
        "2026-11-28": round(daily_gross["2026-11-28"] + daily_scratch["2026-11-28"], 4),
        "2026-11-29": round(daily_gross["2026-11-29"] + daily_scratch["2026-11-29"], 4),
    }
    return {
        "started_ts": now_ts - 96.0 * 3600.0,
        "started_utc": "2026-11-26T00:00:00Z",
        "nav_usd": 209.21,
        "portfolios": {
            "0_CONTROL_V125": {
                "minutes_scored": 96 * 60,
                "gross_reward_usd": 10.0,
                "realized_scratch_pnl_usd": -22.0,
                "fills_1leg": 15,
                "fills_2leg_merge": 0,
                "max_single_scratch_loss_usd": 3.50,
                "daily_gross_by_utc_date": {"2026-11-28": 5.0, "2026-11-29": 5.0},
                "daily_net_by_utc_date": {"2026-11-28": -6.0, "2026-11-29": -6.0},
            },
            "27_A7_ZERO_BLEED_SHIELD": {
                "minutes_scored": mins,
                "gross_reward_usd": gross_usd,
                "realized_scratch_pnl_usd": scratch_usd,
                "fills_1leg": fills_1leg,
                "fills_2leg_merge": 0,
                "max_single_scratch_loss_usd": max_loss,
                "daily_gross_by_utc_date": daily_gross,
                "daily_net_by_utc_date": daily_net,
            },
        },
        "b3_passive_merge_pol_sports": {
            "rt_started_ts": now_ts - 60.0 * 3600.0,
            "rt_minutes_active": 3600.0,
            "rt_closed_trades": 20,
            "rt_realized_pnl_usd": -4.0,
        },
    }


def _make_barbell_state(*, now_ts: float, t2c_clusters: int = 22, t2b_clusters: int = 26) -> dict:
    t2c_closed = []
    for i in range(t2c_clusters):
        win = (i % 5) != 0
        pnl = 3.20 if win else -2.50
        t2c_closed.append({
            "cluster_id": f"BTC:2026-12-{i+1:02d}",
            "market_id": f"M_2C_{i}",
            "outcome": 1.0 if win else 0.0,
            "p_model": 0.88 if win else 0.72,
            "entry_px": 0.78 if win else 0.70,
            "realized_pnl_usd": pnl,
            "realized_pnl_15x_usd": pnl - 0.15,
        })
    t2b_closed = []
    for i in range(t2b_clusters):
        win = (i % 4) != 0
        pnl = 4.50 if win else -4.00
        t2b_closed.append({
            "cluster_id": f"SPORT:NFL_{1000+i}",
            "market_id": f"M_2B_{i}",
            "outcome": 1.0 if win else 0.0,
            "p_model": 0.76 if win else 0.56,
            "entry_px": 0.65 if win else 0.55,
            "realized_pnl_usd": pnl,
            "realized_pnl_15x_usd": pnl - 0.20,
        })
    return {
        "schema": "dominus_barbell_shadow_v1",
        "started_ts": now_ts - 72.0 * 3600.0,
        "updated_ts": now_ts - 30.0,
        "nav_usd": 1000.0,
        "tracks": {
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {"open_positions": {}, "resting_quotes": {}, "closed_trades": t2c_closed},
            "T2B_SPORTS_SHARP_ANCHOR": {"open_positions": {}, "resting_quotes": {}, "closed_trades": t2b_closed},
            "S4A_DISPUTED_COMPLETE_SET_MERGE": {"open_positions": {}, "resting_quotes": {}, "closed_trades": []},
        },
    }


def _make_directional_sqlite(db_path: Path, *, now_ts: float, n_p3: int = 26, n_p1: int = 8) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE shadow_runs (run_id TEXT, started_at_utc TEXT)")
    conn.execute(
        """
        CREATE TABLE shadow_positions (
            strategy_id TEXT, market_id TEXT, status TEXT, opened_at_utc TEXT,
            closed_at_utc TEXT, entry_cost_with_fees_usd REAL,
            realized_net_pnl_usd REAL, unrealized_mtb_pnl_usd REAL
        )
        """
    )
    start_iso = datetime.fromtimestamp(now_ts - 18.0 * 86400.0, tz=timezone.utc).isoformat()
    conn.execute("INSERT INTO shadow_runs VALUES ('RUN_1', ?)", (start_iso,))
    for i in range(n_p3):
        win = (i % 4) != 0
        pnl = 3.80 if win else -2.20
        conn.execute(
            "INSERT INTO shadow_positions VALUES (?, ?, ?, ?, ?, 15.0, ?, 0.0)",
            ("P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", f"M_P3_{i}", "SETTLED_WIN" if win else "SETTLED_LOSS", start_iso, start_iso, pnl),
        )
    for i in range(n_p1):
        win = (i % 2) == 0
        pnl = 2.50 if win else -1.50
        conn.execute(
            "INSERT INTO shadow_positions VALUES (?, ?, ?, ?, ?, 15.0, ?, 0.0)",
            ("P1_SHORT_OVERREACTION_REVERSION__HOLD", f"M_P1_{i}", "SETTLED_WIN" if win else "SETTLED_LOSS", start_iso, start_iso, pnl),
        )
    conn.commit()
    conn.close()


class TestPCL041TournamentAutoPromotionAndLiveBridge(unittest.TestCase):
    def test_01_27_a7_zero_bleed_gate_permission_gate_and_rollback(self) -> None:
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle
        from scripts.evaluate_shadow_rewards_graduation import evaluate_graduation
        from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

        now_ts = 1_796_210_000.0  # Fixed mid-day UTC anchor (immune to 21:55 UTC midnight rollover flake)
        arena = _make_27_a7_arena_state(now_ts=now_ts, hours=49.0, gross_usd=2.80, scratch_usd=0.0, fills_1leg=0)
        rep = evaluate_graduation(arena, now_ts=now_ts)
        self.assertEqual(rep["domain_a"]["status"], "READY_FOR_LIVE_GRADUATION")
        self.assertEqual(rep["domain_a"]["winner"], "27_A7_ZERO_BLEED_SHIELD")
        pm = rep["domain_a"]["promotion_manifest"]
        self.assertTrue(pm["config_deltas"]["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", pm["remove_paused_riskless_sleeves"])

        base_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # Isolate legacy PCL-041 T2C/P3 graduation test from production Wave 1 / P3 unpromoted guards
        base_cfg.setdefault("riskless_boxes", {}).update({
            "single_leg_post_clinch_only_mode": False,
            "graduated_unpromoted_directional_sleeves": [],
            "graduated_wave1_allowed_barbell_tracks": [],
            "wave2_deferred_barbell_tracks": [],
        })
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "shadow_rewards_lab"
            prod_dir = root / "polymarket"
            appr_dir = prod_dir / "paa" / "approvals"
            lab_dir.mkdir(parents=True)
            prod_dir.mkdir(parents=True)
            appr_dir.mkdir(parents=True)
            cfg_path = root / "strategy.json"
            cfg_path.write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")
            (lab_dir / "arena_state.json").write_text(json.dumps(arena), encoding="utf-8")
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 209.21, "reconciled_nav_usd": 209.21, "risk_halt": False, "closed_positions": []}),
                encoding="utf-8",
            )

            # 1) Without owner approval JSON -> MUST fail closed at PermissionGate (`READY_AWAITING_EXPLICIT_APPROVAL`)
            res_no_appr = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_path,
                master_stop_paths=(), approvals_dir=appr_dir, apply=True, now_ts=now_ts,
            )
            self.assertEqual(res_no_appr["domains_state"]["domain_a"]["status"], "READY_AWAITING_EXPLICIT_APPROVAL")
            self.assertFalse(json.loads(cfg_path.read_text(encoding="utf-8"))["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])

            # 2) With authentic human owner approval JSON -> promotes `27_A7_ZERO_BLEED_SHIELD` cleanly!
            exp_iso = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
            (appr_dir / "owner_27_a7_lp2a.json").write_text(
                json.dumps({
                    "approved": True,
                    "approved_by": "owner_anton",
                    "scopes": ["NEW_LIVE_TRADING_ACTIVATION"],
                    "target_id": "*",
                    "expires_at_utc": exp_iso,
                }),
                encoding="utf-8",
            )
            res_ok = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_path,
                master_stop_paths=(), approvals_dir=appr_dir, apply=True, now_ts=now_ts + 5.0,
            )
            self.assertEqual(res_ok["domains_state"]["domain_a"]["status"], "GRADUATED")
            ov = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            merged = _apply_auto_grad_overlay_dict(base_cfg, ov, approvals_dir=appr_dir)
            self.assertTrue(merged["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])
            self.assertNotIn("LP_2A_COVER_FLOOR_COMPLETE_SET", merged["riskless_boxes"]["paused_riskless_sleeves"])

            # Legacy overlay WITHOUT 27_A7 marker STILL blocked even when approval dir has approval!
            legacy_merged = _apply_auto_grad_overlay_dict(
                base_cfg,
                {"set_deltas": {"riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": True}, "remove_paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"]},
                approvals_dir=appr_dir,
            )
            self.assertFalse(legacy_merged["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])

            # 3) Post-grad single scratch loss > $1.00 -> automatic rollback & re-freeze!
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({
                    "live_bankroll": 207.80,
                    "reconciled_nav_usd": 207.80,
                    "risk_halt": False,
                    "closed_positions": [{
                        "trade_id": "LP2A_LOSS_1",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "entry_ts": now_ts + 120.0,
                        "net_pnl_usd": -1.35,
                    }],
                }),
                encoding="utf-8",
            )
            res_rb = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_path,
                master_stop_paths=(), approvals_dir=appr_dir, apply=True, now_ts=now_ts + 300.0,
            )
            self.assertEqual(res_rb["domains_state"]["domain_a"]["status"], "ROLLED_BACK")
            ov_rb = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            merged_rb = _apply_auto_grad_overlay_dict(base_cfg, ov_rb, approvals_dir=appr_dir)
            self.assertFalse(merged_rb["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])
            self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", merged_rb["riskless_boxes"]["paused_riskless_sleeves"])

    def test_02_barbell_and_directional_auto_graduation_scaling_and_rollback(self) -> None:
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle
        from src.polymarket_research.tournament_graduation_evaluator import (
            evaluate_barbell_tournament_graduation,
            evaluate_directional_alpha_graduation,
        )

        now_ts = 1_796_210_000.0  # Fixed mid-day UTC anchor (immune to 21:55 UTC midnight rollover flake)
        # Small sample (1 cluster) MUST remain COLLECTING
        small_bb = _make_barbell_state(now_ts=now_ts, t2c_clusters=1, t2b_clusters=3)
        ev_small = evaluate_barbell_tournament_graduation(small_bb, now_ts=now_ts)
        self.assertEqual(ev_small["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["verdict"], "COLLECTING")
        self.assertEqual(ev_small["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["verdict"], "COLLECTING")
        self.assertEqual(ev_small["ready_tracks"], [])

        # Full sample passes T2C (22 clusters) & T2B (26 clusters)
        full_bb = _make_barbell_state(now_ts=now_ts, t2c_clusters=22, t2b_clusters=26)
        ev_full = evaluate_barbell_tournament_graduation(full_bb, now_ts=now_ts)
        self.assertIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", ev_full["ready_tracks"])
        self.assertIn("T2B_SPORTS_SHARP_ANCHOR", ev_full["ready_tracks"])

        base_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # Isolate legacy PCL-041 T2C/P3 graduation test from production Wave 1 / P3 unpromoted guards
        base_cfg.setdefault("riskless_boxes", {}).update({
            "single_leg_post_clinch_only_mode": False,
            "graduated_unpromoted_directional_sleeves": [],
            "graduated_wave1_allowed_barbell_tracks": [],
            "wave2_deferred_barbell_tracks": [],
        })
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "shadow_rewards_lab"
            prod_dir = root / "polymarket"
            bb_dir = root / "barbell_shadow_arena"
            da_dir = root / "directional_alpha"
            for d in (lab_dir, prod_dir, bb_dir, da_dir):
                d.mkdir(parents=True)
            cfg_path = root / "strategy.json"
            cfg_path.write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")
            (lab_dir / "arena_state.json").write_text(
                json.dumps(_make_27_a7_arena_state(now_ts=now_ts, hours=10.0)), encoding="utf-8"
            )
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 209.21, "reconciled_nav_usd": 209.21, "risk_halt": False, "closed_positions": []}),
                encoding="utf-8",
            )
            bb_p = bb_dir / "barbell_shadow_state.json"
            bb_p.write_text(json.dumps(full_bb), encoding="utf-8")
            db_p = da_dir / "shadow_research.sqlite3"
            _make_directional_sqlite(db_p, now_ts=now_ts, n_p3=26, n_p1=8)

            ev_dir = evaluate_directional_alpha_graduation(db_p, now_ts=now_ts)
            self.assertEqual(ev_dir["ready_sleeves"], ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"])
            self.assertEqual(ev_dir["sleeves"]["P1_SHORT_OVERREACTION_REVERSION__HOLD"]["verdict"], "COLLECTING")

            # Run auto-graduator -> promotes T2C, T2B, and P3 into Stage-1 Canary (`3%`) without touching P1!
            res = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_path,
                master_stop_paths=(), barbell_state_path=bb_p, directional_db_path=db_p,
                apply=True, now_ts=now_ts,
            )
            self.assertEqual(res["domains_state"]["barbell_tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["status"], "GRADUATED_CANARY")
            self.assertEqual(res["domains_state"]["barbell_tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["status"], "GRADUATED_CANARY")
            self.assertEqual(res["domains_state"]["directional_sleeves"]["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"]["status"], "GRADUATED_CANARY")
            self.assertNotIn("P1_SHORT_OVERREACTION_REVERSION__HOLD", res["domains_state"]["directional_sleeves"])

            ov = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            self.assertTrue(ov["set_deltas"]["riskless_boxes.enable_barbell_graduated_live"])
            self.assertTrue(ov["set_deltas"]["riskless_boxes.enable_directional_graduated_live"])
            self.assertIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", ov["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertIn("P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", ov["set_deltas"]["riskless_boxes.directional_graduated_sleeves"])

            # Simulate 7d + 10 profitable live trades on P3 -> scales P3 to 5% while T2C hits -$11 DD -> rolls back ONLY T2C!
            t_later = now_ts + 170.0 * 3600.0
            closed_live = [
                {"trade_id": f"P3_{i}", "sleeve": "DIR_P3_LIQUIDITY_SHOCK_HOLD", "entry_ts": now_ts + 3600.0 * (i + 1), "net_pnl_usd": 1.80 if i % 4 else -1.10}
                for i in range(10)
            ] + [
                {"trade_id": "T2C_L1", "sleeve": "BARBELL_T2C_DERIBIT_IV", "entry_ts": now_ts + 5000.0, "net_pnl_usd": -6.00},
                {"trade_id": "T2C_L2", "sleeve": "BARBELL_T2C_DERIBIT_IV", "entry_ts": now_ts + 9000.0, "net_pnl_usd": -5.50},
            ]
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 215.0, "reconciled_nav_usd": 215.0, "risk_halt": False, "closed_positions": closed_live}),
                encoding="utf-8",
            )
            bb_st_later = dict(full_bb, updated_ts=t_later - 10.0)
            bb_p.write_text(json.dumps(bb_st_later), encoding="utf-8")
            (lab_dir / "arena_state.json").write_text(
                json.dumps(_make_27_a7_arena_state(now_ts=t_later, hours=10.0)), encoding="utf-8"
            )
            res2 = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_path,
                master_stop_paths=(), barbell_state_path=bb_p, directional_db_path=db_p,
                apply=True, max_arena_age_sec=0.0, now_ts=t_later,
            )
            self.assertEqual(res2["domains_state"]["directional_sleeves"]["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"]["status"], "GRADUATED")
            self.assertEqual(res2["domains_state"]["barbell_tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["status"], "ROLLED_BACK")
            self.assertEqual(res2["domains_state"]["barbell_tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["status"], "GRADUATED_CANARY")
            ov2 = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            self.assertNotIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", ov2["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertIn("T2B_SPORTS_SHARP_ANCHOR", ov2["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertAlmostEqual(ov2["set_deltas"]["riskless_boxes.directional_sleeve_nav_pct_overrides"]["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"], 0.050, places=3)

    def test_03_graduated_live_bridge_e2e_sizing_caps_kmia_kickoff_and_settlement(self) -> None:
        from src.polymarket_research.graduated_tournament_live_executor import step_v14_graduated_tournament_orchestrator
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_ts = 1_796_210_000.0  # Fixed mid-day UTC anchor (immune to 21:55 UTC midnight rollover flake)

        class _StubExec:
            def __init__(self) -> None:
                self.snipes = []
                self.maker_posts = []

            def execute_snipe_order(self, **kwargs):
                self.snipes.append(kwargs)
                px = float(kwargs["target_price"])
                not_u = float(kwargs["notional_usd"])
                return types.SimpleNamespace(success=True, size=not_u / px, price=px, notional_usd=not_u, fee_usd=0.02)

            def post_maker_entry_order(self, **kwargs):
                self.maker_posts.append(kwargs)
                return {"success": True, "orderID": "OID_MKR_1"}

            def get_order_status(self, oid):
                return {"status": "LIVE", "size_matched": 0.0}

        ex = _StubExec()
        harv = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            live_bankroll=209.21,
            reconciled_nav_usd=209.21,
            total_account_equity=209.21,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            _riskless_boxes_cfg={
                "enable_barbell_graduated_live": False,
                "enable_directional_graduated_live": False,
                "barbell_graduated_tracks": [],
                "directional_graduated_sleeves": [],
            },
        )
        # 1) Dormant when disabled
        out_off = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts, signals_override=[])
        self.assertFalse(out_off["enabled"])

        # 2) Enable ONLY T2B and P3 in Stage-1 Canary (`3%` NAV = ~$6.28 clip cap)
        harv._riskless_boxes_cfg.update({
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
            "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
            "wave2_deferred_barbell_tracks": [],
            "barbell_canary_max_nav_pct": 0.030,
            "enable_directional_graduated_live": True,
            "directional_graduated_sleeves": ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"],
            "directional_canary_max_nav_pct": 0.030,
            "enable_r1_daily_loss_breaker": True,
            "graduated_tournament_daily_net_loss_usd": 7.50,
        })
        good_bk = {"bids": [{"price": "0.58", "size": "200"}], "asks": [{"price": "0.60", "size": "200"}]}
        sigs = [
            # Blocked: D-001 frozen KMIA market
            {"source": "DIRECTIONAL", "track_id": "P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", "signal_id": "S_KMIA", "emitted_ts": now_ts, "market_id": "6707503", "condition_id": "C_K", "token_id": "T_K", "side": "YES", "p_side_model": 0.80, "execution_mode": "TAKER", "_override_book": good_bk},
            # Blocked: T2B kickoff in 45s (< 120s buffer!)
            {"source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "signal_id": "S_LATE", "emitted_ts": now_ts, "market_id": "M_LATE", "condition_id": "C_L", "token_id": "T_L", "side": "YES", "p_side_model": 0.75, "execution_mode": "TAKER", "game_start_ts": now_ts + 45.0, "_override_book": good_bk},
            # Blocked: ungraduated T2C
            {"source": "BARBELL", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "signal_id": "S_UNGRAD", "emitted_ts": now_ts, "market_id": "M_UG", "condition_id": "C_UG", "token_id": "T_UG", "side": "NO", "p_side_model": 0.92, "execution_mode": "TAKER", "_override_book": good_bk},
            # Accepted: valid T2B pre-game (>120s) -> strictly capped at 3% NAV (~$6.28)
            {"source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "signal_id": "S_OK_2B", "emitted_ts": now_ts, "market_id": "M_OK_2B", "condition_id": "C_2B", "event_id": "EV_2B", "token_id": "T_2B", "side": "YES", "p_side_model": 0.72, "execution_mode": "TAKER", "game_start_ts": now_ts + 1800.0, "suggested_notional_usd": 50.0, "_override_book": good_bk},
        ]
        out_on = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts, signals_override=sigs)
        self.assertEqual(out_on["open_positions"], 1)
        self.assertEqual(len(ex.snipes), 1)
        self.assertEqual(ex.snipes[0]["sleeve_source"], "BARBELL_T2B_SPORTS_SHARP")
        self.assertLessEqual(ex.snipes[0]["notional_usd"], 209.21 * 0.030 + 0.02)
        self.assertEqual(len(harv.active_positions), 1)

        # 3) Settlement reconciles profit & records canonical closed_positions entry!
        out_set = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts + 7200.0,
            signals_override=[],
            meta_fetcher=lambda mid: {"id": mid, "closed": True, "umaResolutionStatus": "resolved", "outcomes": ["Yes", "No"], "outcomePrices": ["1", "0"]},
        )
        self.assertEqual(out_set["open_positions"], 0)
        self.assertEqual(len(harv.active_positions), 0)
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertEqual(harv.closed_positions[0]["sleeve"], "BARBELL_T2B_SPORTS_SHARP")
        self.assertGreater(harv.closed_positions[0]["net_pnl_usd"], 3.0)

        # 4) Isolated GRAD_TOURN daily loss breaker does NOT affect R1 or R0!
        harv.closed_positions.append({
            "trade_id": "GT_L1",
            "sleeve": "BARBELL_T2B_SPORTS_SHARP",
            "entry_ts": now_ts + 7300.0,
            "exit_ts": now_ts + 7400.0,
            "net_pnl_usd": -12.00,
        })
        self.assertIsNotNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, harv._riskless_boxes_cfg, sleeve="BARBELL_T2B_SPORTS_SHARP", now_ts=now_ts + 7500.0)
        )
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, harv._riskless_boxes_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts + 7500.0)
        )

    def test_04_permission_gate_and_executor_double_lock(self) -> None:
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.riskless_protocol_v2_expansion import check_executor_strict_r0_sleeve_impl

        gate = PermissionGate()
        ok_diff, viols = gate.inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/sleeve_registry.py",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/tournament_graduation_evaluator.py",
                "src/polymarket_research/graduated_tournament_live_executor.py",
                "scripts/auto_graduate_shadow_winners.py",
                "scripts/evaluate_shadow_rewards_graduation.py",
            ],
            "enable_barbell_graduated_live = false\nenable_directional_graduated_live = false\n",
        )
        self.assertTrue(ok_diff, f"PermissionGate rejected diff: {viols}")
        self.assertEqual(viols, [])

        # Under explicit single_leg_post_clinch_only_mode=True lockdown, ALL Barbell tracks fail closed;
        # under PCL-153 v11.0 disk config, ONLY the 4 Positive-CLV tracks pass and quarantined bleeders (T4B, T2E, etc.) fail closed!
        from unittest import mock
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        live_ex_locked = types.SimpleNamespace(dry_run=False)
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"single_leg_post_clinch_only_mode": True},
        ):
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex_locked, "BARBELL_T2C_DERIBIT_IV"))
        self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex_locked, "BARBELL_T4B_CONVEXITY_RV"))
        live_ex = types.SimpleNamespace(dry_run=False)
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {
                "single_leg_post_clinch_only_mode": False,
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2C_DERIBIT_IV_AND_MACRO_LADDERS", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "graduated_wave1_allowed_barbell_tracks": ["T2C_DERIBIT_IV_AND_MACRO_LADDERS", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "wave2_deferred_barbell_tracks": [],
            },
        ):
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T2C_DERIBIT_IV"))
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T4C_DERIBIT_SKEW"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T2E_EQUITY_IV"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T4G_ESPORTS_BO3"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T5B_KALSHI_MACRO_MKR"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex, "BARBELL_T2B_SPORTS_SHARP"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(live_ex, "DIR_P3_LIQUIDITY_SHOCK_HOLD"))


if __name__ == "__main__":
    unittest.main()
