"""
v10.15 / PCL-030 Verification & Adversarial Test Suite
======================================================
Validates all three Owner-Authorized (2026-11-22) Polymarket Profit Maximization pillars:
  1. Pillar 1: Stage G Cross-Venue Shadow retirement (systemd auto-enable + PAAMonitor default OFF)
     and S2 Tier-1 (BTC/ETH/SOL/XRP) zero-fill fix (4-50s TTE, vol-normalized adv_bps, L1 join cap,
     z_live cancel floor for guarded_r1_band, Tier-3 strictness preserved).
  2. Pillar 2: Risk-Capped Polymarket Fam L Liquidity-Rewards / Maker-Rebate Quoter (LP_2A)
     — total portfolio NAV cap, 0-fill pre-expiry shield, 0-fill Q_min==0 midpoint-drift merge,
     shared daily loss breaker block + 0-fill auto-merge, bounded 1-leg managed scratch stop-loss
     (<= $1.50/quote), high-yield managed CLASS_C opt-in exporter, and BOND1 preemption.
  3. Pillar 3: Fillable 96.5%-98.5% Guarded R1 Bands (S2/SP2/B2) + <= 3% NAV clips +
     Unified UTC Daily Loss Circuit Breaker (halting ONLY R1+Fam L until 00:00 UTC while pure-R0
     remains uninterrupted) + audit_losing_trades forensic classification.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

class TestV1015PCL030FamLR1AndStageGRetire(unittest.TestCase):
    # ------------------------------------------------------------------
    # Pillar 0: Authoritative Config & Policy Invariants
    # ------------------------------------------------------------------
    def test_01_authoritative_config_invariants_and_risk_caps(self) -> None:
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        # Non-overridable core invariants preserved
        self.assertTrue(bool(cfg["directional"]["riskless_only_mode"]))
        self.assertLessEqual(float(cfg["risk_controller"]["hard_ruin_floor_usd"]), 42.0)
        self.assertGreaterEqual(float(cfg["risk_controller"]["riskless_hard_ruin_floor_usd"]), 30.0)
        rb = cfg["riskless_boxes"]
        self.assertTrue(bool(rb["strict_pure_riskless_mode"]))

        # Pillar 1: S2 slots expanded
        self.assertGreaterEqual(int(rb["s2_maker_max_concurrent_slots"]), 8)

        # Pillar 2: Fam L LP_2A paused in live prod (`M1 F1`) while risk caps remain bounded
        self.assertFalse(bool(rb["enable_v8_lp_2a_cover_floor_complete_set"]))
        self.assertGreaterEqual(int(rb["v8_lp_2a_max_concurrent_slots"]), 4)
        self.assertLessEqual(int(rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertLessEqual(float(rb["v8_lp_2a_max_nav_pct"]), 0.22)
        self.assertLessEqual(float(rb["v8_lp_2a_max_total_nav_pct"]), 0.75)
        self.assertFalse(bool(rb["v8_lp_2a_allow_managed_loss_quoter"]))
        self.assertGreaterEqual(float(rb["v8_lp_2a_managed_min_floor_per_share"]), -0.015)
        self.assertLessEqual(float(rb["v8_lp_2a_max_scratch_loss_per_share"]), 0.025)
        self.assertLessEqual(float(rb["v8_lp_2a_max_scratch_loss_usd"]), 1.50)
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_tte_sec"]), 7200.0)
        self.assertGreaterEqual(float(rb["v8_lp_2a_exit_min_tte_sec"]), 3600.0)

        # Pillar 3: Fillable Guarded R1 bands + Owner-approved PCL-040 <= 5% NAV clips + Daily Loss Breaker
        self.assertTrue(bool(rb["enable_guarded_r1_canaries_live"]))
        self.assertTrue(bool(rb["enable_guarded_r1_fillable_bands"]))
        self.assertTrue(bool(rb["enable_r1_daily_loss_breaker"]))
        self.assertAlmostEqual(float(rb["r1_min_p_model_fillable"]), 0.965, places=4)
        self.assertLessEqual(float(rb["s2_max_candle_nav_pct"]), 0.03)
        self.assertLessEqual(float(rb["r1_max_nav_pct"]), 0.05)
        self.assertLessEqual(float(rb["sp2_canary_clip_cap_usd"]), 12.50)
        self.assertLessEqual(float(rb["b2_canary_clip_cap_usd"]), 10.00)
        self.assertLessEqual(float(rb["r1_max_daily_loss_usd"]), 10.00)
        self.assertLessEqual(float(rb["r1_max_daily_gross_loss_usd"]), 15.00)
        self.assertLessEqual(int(rb["r1_max_daily_losses_per_sleeve"]), 3)

        # Toxic sleeves remain strictly paused
        paused = {str(x).strip().upper() for x in (rb.get("paused_riskless_sleeves") or ())}
        for toxic in (
            "GAS1_AAA_GASOLINE_LOCK",
            "SOC1_THREE_WAY_REGULATION_BOX",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "B4_TOUCHED_BARRIER_WICK_LOCK",
            "W_PRUNE1_NR0_BASKET",
            "W2_FORECAST_TAIL",
            "NR0_ALL_YES_COMPLETE_SET",
            "MKR_REWARD_LOCKED_CARRY",
        ):
            self.assertIn(toxic, paused)

    # ------------------------------------------------------------------
    # Pillar 1: Stage G Retirement & S2 Tier-1 Zero-Fill Fix
    # ------------------------------------------------------------------
    def test_02_stage_g_retired_from_deploy_and_paa_monitor_by_default(self) -> None:
        from scripts import deploy_polymarket_live as dpl
        from scripts import paa_autonomous_controller as pac

        # Deploy script keeps legacy PROTECTED_UPTIME_UNITS intact while excluding Stage G from auto-enable
        self.assertIn("polymarket-cross-venue-shadow.service", dpl.PROTECTED_UPTIME_UNITS)
        self.assertIn("polymarket-cross-venue-shadow.service", dpl.RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)
        self.assertIn("polymarket-cross-venue-shadow-watchdog.timer", dpl.RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)
        self.assertIn("polymarket-cross-venue-shadow-watchdog.service", dpl.RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)

        # PAAMonitor check_operational_status does NOT auto-restart cross-venue shadow unless explicitly opted in
        sh_cmds: list[str] = []

        def _fake_sh(cmd: str, timeout: float = 10.0):
            sh_cmds.append(cmd)
            if "is-active" in cmd:
                return 0, "active"
            return 0, ""

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            u_dir = fake_home / ".config" / "systemd" / "user"
            u_dir.mkdir(parents=True, exist_ok=True)
            (u_dir / "polymarket-cross-venue-shadow.service").write_text("[Unit]\n", encoding="utf-8")

            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DOMINUS_ENABLE_CROSS_VENUE_SHADOW", None)
                with patch.object(pac, "_sh", side_effect=_fake_sh), patch.object(
                    pac.sys, "platform", "linux"
                ), patch.object(Path, "home", return_value=fake_home):
                    pac.check_operational_status(auto_recover_safe=False, riskless_only=True)
            self.assertFalse(any("polymarket-cross-venue-shadow.service" in c for c in sh_cmds))

            sh_opt_in: list[str] = []
            with patch.dict(os.environ, {"DOMINUS_ENABLE_CROSS_VENUE_SHADOW": "1"}, clear=False):
                with patch.object(
                    pac, "_sh", side_effect=lambda cmd, timeout=10.0: (sh_opt_in.append(cmd), (0, "active"))[1]
                ), patch.object(pac.sys, "platform", "linux"), patch.object(Path, "home", return_value=fake_home):
                    pac.check_operational_status(auto_recover_safe=False, riskless_only=True)
            self.assertTrue(any("polymarket-cross-venue-shadow.service" in c for c in sh_opt_in))

    def test_03_s2_tier1_integrator_fillable_band_vs_tier3_strict(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            check_s2_live_adverse_move_cancel,
            evaluate_s2_rtds_exact_twap_integrator,
        )

        now_f = 1_795_400_000.0
        exp_ts = now_f + 35.0  # 35s TTE (inside 4s..50s Tier-1 window)
        open_btc = 90_000.0
        # +25 bps above open at 35s -> z ~ 2.34, p_model ~ 0.990 (pre-$0.99 fillable book, rejected by strict 0.9990 / >=28bps!)
        cur_btc = open_btc * 1.0025
        ticks = [(now_f - 25.0 + i, cur_btc) for i in range(26)]

        # Strict legacy mode (guarded_r1_band=False) rejects 25 bps at 35s (req_adv=17.9 bps < 28 bps & p_model < 0.9990)
        strict_res = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_btc,
            expiry_ts=exp_ts,
            now_ts=now_f,
            rtds_ticks=ticks,
            live_lock_mode=True,
            up_ask=0.960,
            down_ask=0.050,
            min_lock_prob=0.9990,
            maker_mode=True,
            guarded_r1_band=False,
        )
        self.assertIsNone(strict_res)

        # Guarded R1 Tier-1 mode accepts BTC at 35s, +25 bps, p_model >= 0.965
        t1_res = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_btc,
            expiry_ts=exp_ts,
            now_ts=now_f,
            rtds_ticks=ticks,
            live_lock_mode=True,
            up_ask=0.960,
            down_ask=0.050,
            min_lock_prob=0.965,
            maker_mode=True,
            guarded_r1_band=True,
        )
        self.assertIsNotNone(t1_res)
        self.assertEqual(t1_res["direction"], "UP")
        self.assertGreaterEqual(float(t1_res["p_model"]), 0.965)

        # Tier-3 (ZEC) MUST stay strict at +25 bps / 35s even with guarded_r1_band=True
        open_zec = 50.0
        cur_zec = open_zec * 1.0025
        zec_ticks = [(now_f - 25.0 + i, cur_zec) for i in range(26)]
        t3_res = evaluate_s2_rtds_exact_twap_integrator(
            asset="ZEC",
            open_price=open_zec,
            expiry_ts=exp_ts,
            now_ts=now_f,
            rtds_ticks=zec_ticks,
            live_lock_mode=True,
            up_ask=0.960,
            down_ask=0.050,
            min_lock_prob=0.965,
            maker_mode=True,
            guarded_r1_band=True,
        )
        self.assertIsNone(t3_res)

        # Adverse-move cancel guard honors z_live < 1.45 for guarded_r1_band=True vs 2.5 for legacy strict
        # Write a real temp PM_FAST_TICK_DIR/pm_fast_tick_BTC.json so no private symbol patching is needed!
        with tempfile.TemporaryDirectory() as tmp_shm:
            shm_p = Path(tmp_shm) / "pm_fast_tick_BTC.json"
            # At n_rem=25, s2_sigma_1s=8.0 -> final_std ~ 42.3; +85 USD above open => z_live ~ 2.01
            cand_guarded = {
                "s2_open_price": open_btc,
                "s2_sigma_1s": 8.0,
                "s2_n_locked": 35,
                "s2_mean_obs": open_btc + 85.0,
                "guarded_r1_band": True,
            }
            cand_legacy = dict(cand_guarded, guarded_r1_band=False)
            shm_p.write_text(json.dumps({"timestamp_unix": now_f, "chainlink_proxy_spot": open_btc + 85.0}), encoding="utf-8")
            with patch.dict(os.environ, {"PM_FAST_TICK_DIR": tmp_shm}, clear=False):
                # z_live ~ 2.01 >= 1.45 -> guarded band does NOT self-cancel!
                self.assertFalse(check_s2_live_adverse_move_cancel("BTC", "UP", cand_guarded, now_f + 25.0, now_ts=now_f))
                # z_live ~ 2.01 < 2.50 -> legacy strict cancels as before!
                self.assertTrue(check_s2_live_adverse_move_cancel("BTC", "UP", cand_legacy, now_f + 25.0, now_ts=now_f))

                # If spot drops to +10 USD (z_live < 1.45), guarded band MUST cancel!
                cand_guarded_drop = dict(cand_guarded, s2_mean_obs=open_btc + 10.0)
                shm_p.write_text(
                    json.dumps({"timestamp_unix": now_f, "chainlink_proxy_spot": open_btc + 10.0}), encoding="utf-8"
                )
                self.assertTrue(
                    check_s2_live_adverse_move_cancel("BTC", "UP", cand_guarded_drop, now_f + 25.0, now_ts=now_f)
                )

    def test_04_s2_tier1_maker_l1_depth_accepts_4000_usd_pre_099(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import emit_single_leg_maker_lock_cand_impl

        now_f = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            cand_p = Path(tmp) / "cands.json"
            state_p = Path(tmp) / "state.json"
            daemon = SimpleNamespace(
                single_scan=False,
                _last_d1_live_emit_ts={},
                _emitted_d1_live_keys={},
                _emitted_sll_maker_keys={},
                _s2_meta={"BTC:mkt_btc_5m": {"s2_open_price": 90000.0, "s2_z_score": 2.2, "guarded_r1_band": True}},
            )
            # Deep Tier-1 BTC book with $4,000 on L1 at $0.960 (previously rejected by $1,200/$2,500 cap!)
            bk_win = {
                "bids": [{"price": "0.960", "size": "4200"}],
                "asks": [{"price": "0.970", "size": "500"}],
                "_s2_meta": {"s2_open_price": 90000.0, "s2_z_score": 2.2, "guarded_r1_band": True},
            }
            bk_opp = {
                "bids": [{"price": "0.030", "size": "500"}],
                "asks": [{"price": "0.040", "size": "500"}],
            }

            def _best_bid(levels):
                if not levels:
                    return 0.0, 0.0
                top = max(levels, key=lambda x: float(x["price"]))
                return float(top["price"]), float(top["size"])

            ok = emit_single_leg_maker_lock_cand_impl(
                daemon,
                sleeve_source="S2_RTDS_EXACT_TWAP_INTEGRATOR",
                asset="BTC",
                dedupe_key="s2_t1_btc_test",
                pair_dedupe_key="s2_t1_btc_pair",
                token_id="900001",
                opp_token_id="900002",
                market_id="mkt_btc_5m",
                condition_id="0x" + "aa" * 32,
                side_label="UP",
                display_label="BTC 5m UP",
                bk_win=bk_win,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now_f + 30.0,
                now_ts=now_f,
                min_resting_bid=0.80,
                max_resting_bid=0.985,
                min_maker_edge=0.015,
                max_opp_bid=0.18,
                hold_to_maturity=True,
                p_model=0.975,
                target_bid_px=0.960,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=_best_bid,
                cand_file=cand_p,
                default_cand_path=cand_p,
                state_file=state_p,
                default_state_path=state_p,
            )
            self.assertTrue(ok)
            raw_cands = json.loads(cand_p.read_text(encoding="utf-8"))
            cands = raw_cands if isinstance(raw_cands, list) else (raw_cands.get("candidates") or [raw_cands])
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0]["sleeve_source"], "S2_RTDS_EXACT_TWAP_INTEGRATOR")
            self.assertTrue(bool(cands[0].get("guarded_r1_band")))
            self.assertAlmostEqual(float(cands[0]["p_model"]), 0.975, places=4)

    # ------------------------------------------------------------------
    # Pillar 2: Risk-Capped Polymarket Fam L (LP_2A) Quoter
    # ------------------------------------------------------------------
    def test_05_lp2a_portfolio_cap_pre_expiry_qmin_drift_and_managed_scratch_stop(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        now_ts = 1_795_400_500.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_file = Path(tmp) / "v8_lp_cover_floor_candidates.json"

            def _make_cand(mid: str, ytid: str, ntid: str, shares: float, end_ts: float) -> dict:
                return {
                    "market_id": mid,
                    "event_id": f"ev_{mid}",
                    "condition_id": "0x" + (mid[-2:] * 32),
                    "yes_token_id": ytid,
                    "no_token_id": ntid,
                    "uma_status": "none",
                    "end_ts": end_ts,
                    "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "opportunity_class": "CLASS_B",
                    "a_yes": 0.51,
                    "ask_yes_px": 0.51,
                    "a_no": 0.51,
                    "ask_no_px": 0.51,
                    "tick_size": 0.001,
                    "min_order_size": 5.0,
                    "our_quote_shares": shares,
                    "rewards_min_size": shares,
                    "rewards_max_spread_cents": 4.0,
                    "daily_pool_usd": 45.0,
                    "holding_rewards_enabled": False,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                }

            cand_doc = {
                "generated_at_ts": now_ts,
                "candidates": [
                    _make_cand("920001", "9200011", "9200012", 50.0, now_ts + 86400.0),
                    _make_cand("920002", "9200021", "9200022", 50.0, now_ts + 86400.0),
                    _make_cand("920003", "9200031", "9200032", 50.0, now_ts + 86400.0),
                ],
            }
            cand_file.write_text(json.dumps(cand_doc), encoding="utf-8")

            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp"}
            ex.attempt_onchain_merge_positions = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xmg"}
            ex.get_token_balance = lambda tid: 50.0

            books = {
                t: {
                    "_ws_ts": now_ts - 0.2,
                    "bids": [{"price": "0.495", "size": "200"}],
                    "asks": [{"price": "0.505", "size": "200"}],
                }
                for t in ("9200011", "9200012", "9200021", "9200022", "9200031", "9200032")
            }
            ex.get_market_book = lambda tid: books[str(tid)]

            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=250.0,
                _v8_lp_2a_candidates_path=str(cand_file),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 4,
                    "v8_lp_2a_max_nav_pct": 0.22,
                    "v8_lp_2a_max_total_nav_pct": 0.42,  # 42% * $250 = $105 -> allows 2x$50=$100, blocks 3rd ($150)
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_max_scratch_loss_per_share": 0.025,
                    "v8_lp_2a_max_scratch_loss_usd": 1.50,
                    "v8_lp_2a_min_tte_sec": 7200.0,
                    "v8_lp_2a_exit_min_tte_sec": 3600.0,
                    "enable_r1_daily_loss_breaker": True,
                    "r1_max_daily_loss_usd": 7.50,
                },
            )

            # Enters slot 1 ($50) and slot 2 ($50), then portfolio NAV cap (42% = $105) blocks slot 3 ($150)!
            r1 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertIsNotNone(r1["entered"])
            r2 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 0.5)
            self.assertIsNotNone(r2["entered"])
            self.assertEqual(r2["active_slots"], 2)
            r3 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
            self.assertIsNone(r3["entered"])
            self.assertEqual(r3["active_slots"], 2)

            # Test A: 0-fill Q_min == 0 midpoint-drift merge recycle on slot 1 ($0.00 loss!)
            cand_file.unlink()  # prevent re-entry
            # Drift market 920001 midpoint to 0.70 (quoted at 0.51 -> 19c away >> 4c max spread -> Q_min = 0)
            books["9200011"] = {
                "_ws_ts": now_ts + 1.8,
                "bids": [{"price": "0.695", "size": "200"}],
                "asks": [{"price": "0.705", "size": "200"}],
            }
            books["9200012"] = {
                "_ws_ts": now_ts + 1.8,
                "bids": [{"price": "0.295", "size": "200"}],
                "asks": [{"price": "0.305", "size": "200"}],
            }
            books["9200021"]["_ws_ts"] = now_ts + 1.8
            books["9200022"]["_ws_ts"] = now_ts + 1.8
            r_drift = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 2.0)
            self.assertTrue(
                any(c.get("close_reason") == "MERGED_ZERO_LOSS_MIDPOINT_DRIFT_QMIN_ZERO" for c in r_drift["closed"])
            )
            self.assertEqual(r_drift["active_slots"], 1)

            # Test B: Option 2 bounded 1-leg managed scratch stop-loss on remaining slot 2
            # Suppose YES ask filled @ $0.51 (50 sh), NO bid fell to $0.475 -> unwind = $0.51 + $0.475 - $1.00 = -$0.015/sh = -$0.75 (<= $1.50 cap!)
            pos2 = next(iter(harv.active_positions.values()))
            oid_y2 = pos2["ask_yes_order_id"]

            def _mock_fill_summary(oid, _tid=None):
                if oid == oid_y2:
                    return {"matched_size": 50.0, "avg_fill_price": 0.51, "gross_cash": 25.50, "fee_usd": 0.0, "status": "MATCHED"}
                if oid == "OID_SCRATCH_UNWIND":
                    return {"matched_size": 50.0, "avg_fill_price": 0.475, "gross_cash": 23.75, "fee_usd": 0.0, "status": "MATCHED"}
                return {"matched_size": 0.0, "avg_fill_price": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}

            ex.get_order_fill_summary = _mock_fill_summary
            books["9200021"]["_ws_ts"] = now_ts + 2.8
            books["9200022"] = {
                "_ws_ts": now_ts + 2.8,
                "bids": [{"price": "0.475", "size": "200"}],
                "asks": [{"price": "0.485", "size": "200"}],
            }

            def _mock_exec_unwind(token_id: str, size: float, side: str = "SELL", min_price: float = 0.0, **kw) -> dict:
                # Breakeven unwind ($0.49+) fails because best bid is $0.475; managed scratch ($0.465..0.475) fills!
                if min_price > 0.478:
                    return {"success": False, "matched_size": 0.0}
                return {
                    "success": True,
                    "orderID": "OID_SCRATCH_UNWIND",
                    "matched_size": size,
                    "avg_fill_price": 0.475,
                    "gross_cash": round(size * 0.475, 4),
                    "fee_usd": 0.0,
                }

            ex.execute_unwind_order = _mock_exec_unwind
            r_scratch = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 3.0)
            self.assertEqual(len(r_scratch["closed"]), 1)
            self.assertEqual(r_scratch["closed"][0]["close_reason"], "LP_2A_MANAGED_SCRATCH_STOP_UNWOUND")
            self.assertAlmostEqual(float(r_scratch["closed"][0]["net_pnl_usd"]), -0.75, places=4)
            self.assertGreaterEqual(float(r_scratch["closed"][0]["net_pnl_usd"]), -1.50)
            self.assertGreater(float(harv.closed_positions[-1].get("exit_ts", 0.0)), 0.0)
            self.assertEqual(len(harv.active_positions), 0)

    def test_06_full_throttle_managed_faml_exporter_opt_in_vs_strict_default(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import (
            BookLevel,
            InstrumentOrderBook,
            PeerModuleBridge,
        )

        now_f = 1_795_401_000.0
        cid_hex = "0x" + "55" * 32
        # High-yield CLASS_C reward market ($40/d pool, 5c spread -> CLASS_C, worst_sf = -0.005/sh)
        events = [
            {
                "id": "ev_faml_1",
                "title": "Test High Yield Fam L Market",
                "slug": "test-faml-1",
                "active": True,
                "closed": False,
                "markets": [
                    {
                        "id": "880001",
                        "conditionId": cid_hex,
                        "question": "Will X happen before end of week?",
                        "slug": "will-x-happen",
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "acceptingOrders": True,
                        "clobTokenIds": json.dumps(["8800011", "8800012"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "endDate": "2026-11-26T00:00:00Z",
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 5.5,
                        "clobRewards": [{"rewardsDailyRate": 40.0}],
                        "feesEnabled": False,
                    }
                ],
            }
        ]
        typed_books = {
            "8800011": InstrumentOrderBook(
                instrument_id="8800011",
                market_id="880001",
                condition_id=cid_hex,
                outcome_label="Yes",
                bids=(BookLevel(price=0.475, size=200.0),),
                asks=(BookLevel(price=0.525, size=200.0),),
                fee_rate_bps=0.0,
                fee_exponent=1.0,
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
            "8800012": InstrumentOrderBook(
                instrument_id="8800012",
                market_id="880001",
                condition_id=cid_hex,
                outcome_label="No",
                bids=(BookLevel(price=0.475, size=200.0),),
                asks=(BookLevel(price=0.525, size=200.0),),
                fee_rate_bps=0.0,
                fee_exponent=1.0,
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
        }
        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as tmp:
            # Strict default (allow_managed_faml=False) excludes CLASS_C
            out_strict = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                typed_books,
                out_path=Path(tmp) / "strict.json",
                allow_managed_faml=False,
                now_ts=now_f,
            )
            self.assertEqual(out_strict["candidate_count"], 0)

            # Opt-in (allow_managed_faml=True) exports the high-yield managed Fam L pool with managed_faml_quoter=True!
            opt_path = Path(tmp) / "opt.json"
            out_opt = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                typed_books,
                out_path=opt_path,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.015,
                now_ts=now_f,
            )
            self.assertEqual(out_opt["candidate_count"], 1)
            opt_doc = json.loads(opt_path.read_text(encoding="utf-8"))
            c0 = opt_doc["candidates"][0]
            self.assertTrue(bool(c0.get("managed_faml_quoter")))
            self.assertGreaterEqual(float(c0["worst_case_single_fill_pnl_per_share"]), -0.015)

    # ------------------------------------------------------------------
    # Pillar 3: Fillable Guarded R1 Bands + UTC Daily Loss Circuit Breaker
    # ------------------------------------------------------------------
    def test_07_r1_and_faml_daily_loss_breaker_caps_and_utc_reset_never_blocks_r0(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            evaluate_r1_and_faml_daily_loss_breaker,
        )

        # UTC day timestamp: 2026-11-22 12:00:00 UTC
        day1_ts = 1_795_348_800.0
        day2_ts = day1_ts + 86_400.0
        rb_cfg = {
            "strict_pure_riskless_mode": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "enable_r1_daily_loss_breaker": True,
            "enable_s2_twap_lock_live": True,
            "r1_min_p_model_fillable": 0.965,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
            "paused_riskless_sleeves": [],
        }

        harv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            executor=SimpleNamespace(dry_run=False, client=object()),
            closed_positions=[
                {"sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "exit_ts": day1_ts - 600, "net_pnl_usd": -4.00, "won": False},
                {"sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET", "exit_ts": day1_ts - 300, "net_pnl_usd": -1.50, "won": False},
            ],
        )
        # Net daily loss = -$5.50 (< $7.50) -> still allowed!
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, rb_cfg, sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR", now_ts=day1_ts)
        )
        # Add another -$2.20 loss -> net daily loss = -$7.70 (>= $7.50) -> breaker trips!
        harv.closed_positions.append(
            {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "exit_ts": day1_ts - 60, "net_pnl_usd": -2.20, "won": False}
        )
        veto = evaluate_r1_and_faml_daily_loss_breaker(harv, rb_cfg, sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR", now_ts=day1_ts)
        self.assertIsNotNone(veto)
        self.assertIn("R1_DAILY_LOSS_CAP_REACHED", veto)

        # Next UTC calendar day -> breaker automatically resets!
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, rb_cfg, sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR", now_ts=day2_ts)
        )

        # Even while breaker is tripped today, pure-R0 (BOND1 / C1 / D1) MUST NEVER be blocked!
        r0_cand = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 1.0,
            "deterministic_clinch_verified": True,
        }
        with patch("src.polymarket_research.stage_c_zero_loss_velocity.time.time", return_value=day1_ts):
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, r0_cand, rb_cfg, is_maker=True))
            # While S2/SP2/B2 IS blocked until 00:00 UTC!
            s2_cand = {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "asset": "BTC",
                "p_model": 0.975,
                "rem_sec": 35.0,
                "s2_open_price": 90000.0,
                "s2_z_score": 2.2,
            }
            s2_veto = check_strict_pure_riskless_candidate_gate(harv, s2_cand, rb_cfg, is_maker=True)
            self.assertIsNotNone(s2_veto)
            self.assertIn("R1_DAILY_LOSS_CAP_REACHED", s2_veto)

        # Check 3-losses/sleeve/day cap even when net PnL is positive
        harv_cnt = SimpleNamespace(
            dry_run=False,
            closed_positions=[
                {"sleeve_source": "B2_BARRIER_NO_LOCK", "exit_ts": day1_ts - 500, "net_pnl_usd": +10.0, "won": True},
                {"sleeve_source": "B2_BARRIER_NO_LOCK", "exit_ts": day1_ts - 400, "net_pnl_usd": -1.0, "won": False},
                {"sleeve_source": "B2_BARRIER_NO_LOCK", "exit_ts": day1_ts - 300, "net_pnl_usd": -1.0, "won": False},
                {"sleeve_source": "B2_BARRIER_NO_LOCK", "exit_ts": day1_ts - 200, "net_pnl_usd": -1.0, "won": False},
            ],
        )
        cnt_veto = evaluate_r1_and_faml_daily_loss_breaker(harv_cnt, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=day1_ts)
        self.assertIsNotNone(cnt_veto)
        self.assertIn("R1_DAILY_SLEEVE_LOSS_COUNT_CAP", cnt_veto)
        # Other R1 sleeve still allowed when only B2 hit 3-loss count cap!
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv_cnt, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=day1_ts)
        )

    def test_08_sp2_nba_fillable_band_preserves_ot_trap_veto(self) -> None:
        from src.polymarket_research.uma_nba_endgame_engine import (
            LiveNbaGameState,
            NbaGameSpec,
            NbaOutcomeLeg,
            evaluate_nba_endgame_locks,
        )

        now_f = time.time()
        spec = NbaGameSpec(
            event_id="ev_nba_1",
            slug="bos-vs-mia",
            title="Celtics vs Heat",
            team_a="BOS",
            team_b="MIA",
            tipoff_ts=now_f - 7200.0,
            settle_est_ts=now_f + 600.0,
            margin_legs=[
                NbaOutcomeLeg(
                    market_id="m_ml",
                    condition_id="0x11",
                    market_type="moneyline",
                    token_id="t_bos",
                    opp_token_id="t_mia",
                    side_index=0,
                    side_label="YES",
                    display_label="BOS ML",
                    relation="GT",
                    threshold=0.0,
                ),
            ],
            total_legs=[
                NbaOutcomeLeg(
                    market_id="m_ou",
                    condition_id="0x22",
                    market_type="total",
                    token_id="t_under",
                    opp_token_id="t_over",
                    side_index=1,
                    side_label="NO",
                    display_label="Under 235.5",
                    relation="UNDER",
                    threshold=235.5,
                ),
            ],
        )
        # Q4 with 120s left, BOS leading by 12 (108 - 96) -> fillable band (min_p_lock=0.965, min_cush=11.5) emits ML lock,
        # strict (min_p_lock=0.993, min_cush=13.5) does NOT emit yet!
        g_q4 = LiveNbaGameState(
            game_id="espn_1",
            start_ts=now_f - 7200.0,
            state="in",
            completed=False,
            period=4,
            clock_sec=120.0,
            home_name="Boston Celtics",
            home_abbr="BOS",
            home_score=108,
            away_name="Miami Heat",
            away_abbr="MIA",
            away_score=96,
        )
        strict_locks = evaluate_nba_endgame_locks(spec, g_q4, 108, 96, min_p_lock=0.993)
        self.assertEqual(len(strict_locks), 0)

        fill_locks = evaluate_nba_endgame_locks(spec, g_q4, 108, 96, min_p_lock=0.965)
        self.assertTrue(any(lk["leg"].token_id == "t_bos" and lk["p_lock"] >= 0.965 for lk in fill_locks))

        # OT-trap veto MUST stay 100% intact even in fillable band (tied game 105-105 with 15s left -> NO UNDER lock!)
        g_tied = LiveNbaGameState(
            game_id="espn_1",
            start_ts=now_f - 7200.0,
            state="in",
            completed=False,
            period=4,
            clock_sec=15.0,
            home_name="Boston Celtics",
            home_abbr="BOS",
            home_score=105,
            away_name="Miami Heat",
            away_abbr="MIA",
            away_score=105,
        )
        tied_locks = evaluate_nba_endgame_locks(spec, g_tied, 105, 105, min_p_lock=0.965)
        self.assertFalse(any(lk["leg"].token_id == "t_under" for lk in tied_locks))

    def test_09_forensic_auditor_classifies_managed_r1_faml_as_expected_variance_and_r0_as_bug(self) -> None:
        import audit_losing_trades as alt

        now_ts = time.time()
        # Active guarded R1 sleeves within bounds classify as EXPECTED_VARIANCE_NO_CHANGE
        for managed_slv in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK"):
            res = alt.classify_losing_trade_forensics(
                {"sleeve_source": managed_slv, "exit_ts": now_ts, "net_pnl_usd": -1.25, "notional_usd": 7.50}
            )
            self.assertEqual(res["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE", f"{managed_slv}")

        # Paused S2 sleeves and paused/cap-breaching LP_2A under default config MUST classify as PLUMBING_0_PARAM
        for paused_or_cap_slv in (
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            "S2_EXACT_TWAP_LOCK",
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
        ):
            res = alt.classify_losing_trade_forensics(
                {"sleeve_source": paused_or_cap_slv, "exit_ts": now_ts, "net_pnl_usd": -1.25, "notional_usd": 7.50}
            )
            self.assertEqual(res["suggested_classification"], "PLUMBING_0_PARAM", f"{paused_or_cap_slv}")

        # Explicit enabled LP_2A config within $1.00 scratch cap classifies as EXPECTED_VARIANCE_NO_CHANGE
        res_lp2a_ok = alt.classify_losing_trade_forensics(
            {"sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET", "exit_ts": now_ts, "net_pnl_usd": -0.90, "notional_usd": 7.50},
            strategy_cfg={
                "riskless_boxes": {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                    "paused_riskless_sleeves": [],
                }
            },
        )
        self.assertEqual(res_lp2a_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

        # Pure-R0 losses MUST remain strict PLUMBING_0_PARAM (never masked!)
        for r0_slv in ("BOND1_UMA_RESOLUTION_CARRY", "D1_SAME_ORACLE_DOMINANCE_BOX", "C1_BINARY_COMPLETE_SET"):
            res = alt.classify_losing_trade_forensics(
                {"sleeve_source": r0_slv, "exit_ts": now_ts, "net_pnl_usd": -2.00, "notional_usd": 12.00}
            )
            self.assertEqual(res["suggested_classification"], "PLUMBING_0_PARAM", f"{r0_slv}")

    def test_10_governance_snapshot_preserves_pcl030_keys_and_lp2a_falls_through_stale_embedded_snapshot(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import evaluate_v8_lp_2a_entry_books_and_cover_floor

        # 1. GLOBAL_GOVERNANCE_MANAGER must preserve all PCL-030/v12.0 hot-reload keys from live config!
        rb_live = GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"]
        self.assertFalse(bool(rb_live.get("enable_v8_lp_2a_cover_floor_complete_set")))
        self.assertGreaterEqual(int(rb_live.get("v8_lp_2a_max_concurrent_slots")), 4)
        self.assertLessEqual(int(rb_live.get("v8_lp_2a_max_concurrent_slots")), 8)
        self.assertGreaterEqual(float(rb_live.get("v8_lp_2a_max_total_nav_pct")), 0.50)
        self.assertLessEqual(float(rb_live.get("v8_lp_2a_max_total_nav_pct")), 0.75)
        self.assertFalse(bool(rb_live.get("v8_lp_2a_allow_managed_loss_quoter")))
        self.assertGreaterEqual(float(rb_live.get("v8_lp_2a_managed_min_floor_per_share")), -0.020)
        self.assertLessEqual(float(rb_live.get("v8_lp_2a_managed_min_floor_per_share")), -0.005)
        self.assertAlmostEqual(float(rb_live.get("v8_lp_2a_max_scratch_loss_per_share")), 0.025, places=4)
        self.assertGreaterEqual(float(rb_live.get("v8_lp_2a_max_scratch_loss_usd")), 0.75)
        self.assertLessEqual(float(rb_live.get("v8_lp_2a_max_scratch_loss_usd")), 1.50)
        self.assertAlmostEqual(float(rb_live.get("v8_lp_2a_min_tte_sec")), 7200.0, places=1)
        self.assertAlmostEqual(float(rb_live.get("v8_lp_2a_exit_min_tte_sec")), 3600.0, places=1)
        self.assertTrue(bool(rb_live.get("enable_guarded_r1_fillable_bands")))
        self.assertTrue(bool(rb_live.get("enable_r1_daily_loss_breaker")))
        self.assertAlmostEqual(float(rb_live.get("r1_min_p_model_fillable")), 0.965, places=4)
        self.assertGreaterEqual(float(rb_live.get("r1_max_daily_loss_usd")), 7.50)
        self.assertLessEqual(float(rb_live.get("r1_max_daily_loss_usd")), 10.00)
        self.assertGreaterEqual(float(rb_live.get("r1_max_daily_gross_loss_usd")), 12.00)
        self.assertLessEqual(float(rb_live.get("r1_max_daily_gross_loss_usd")), 15.00)
        self.assertEqual(int(rb_live.get("r1_max_daily_losses_per_sleeve")), 3)

        # 2. Stale embedded sweep snapshot (age=600s) MUST fall through to fresh live REST probe!
        now_f = 1_795_402_000.0
        cand_stale_embed = {
            "market_id": "930001",
            "condition_id": "0x" + "77" * 32,
            "yes_token_id": "9300011",
            "no_token_id": "9300012",
            "uma_status": "none",
            "a_yes": 0.51,
            "a_no": 0.51,
            "tick_size": 0.001,
            "daily_pool_usd": 45.0,
            "rewards_min_size": 20.0,
            "rewards_max_spread_cents": 4.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "yes_book": {"_ws_ts": now_f - 600.0, "bids": [{"price": "0.495", "size": "100"}], "asks": [{"price": "0.505", "size": "100"}]},
            "no_book": {"_ws_ts": now_f - 600.0, "bids": [{"price": "0.495", "size": "100"}], "asks": [{"price": "0.505", "size": "100"}]},
        }
        harv_fresh = SimpleNamespace(
            dry_run=True,
            _pos_market_ws=None,
            executor=SimpleNamespace(
                get_market_book=lambda _t: {
                    "_rest_fetched_ts": now_f - 0.1,
                    "bids": [{"price": "0.495", "size": "150"}],
                    "asks": [{"price": "0.505", "size": "150"}],
                }
            ),
        )
        ok_live, meta_live = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_fresh,
            cand_stale_embed,
            now_ts=now_f,
            q_shares=20,
            min_rew_sz=20.0,
            allow_rest_probe=True,
        )
        self.assertTrue(ok_live, f"Stale embedded JSON snapshot should fall through to live REST: {meta_live}")
        self.assertTrue(bool(meta_live.get("used_rest_probe")))

    def test_11_lp2a_hysteresis_prevents_1tick_split_merge_churn_and_no_speculative_bond1_preempt(self) -> None:
        from src.polymarket_research import riskless_protocol_v2_expansion as rpv2
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        now_ts = 1_795_405_000.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_file = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            # Candidate with stale/bad books -> will NOT pass live L2 verification -> MUST NOT preempt BOND1!
            cand_file.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts,
                        "candidates": [
                            {
                                "market_id": "4664356",
                                "condition_id": "0x" + "88" * 32,
                                "yes_token_id": "46643561",
                                "no_token_id": "46643562",
                                "uma_status": "none",
                                "end_ts": now_ts + 86400.0,
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "a_yes": 0.89,
                                "a_no": 0.15,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 6.5,
                                "daily_pool_usd": 18.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex.get_order_fill_summary = lambda oid, _tid=None: {"matched_size": 0.0, "avg_fill_price": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            ex.attempt_onchain_merge_positions = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xmg"}
            ex.merge_complete_set_positions = lambda cid, sh, **kw: {"merged": True, "success": True, "shares": sh}
            ex.get_token_balance = lambda tid: 20.0
            ex.get_conditional_balance = lambda tid: 20.0
            # Simulate market 4664356 where no_bid flickered down 1 tick (0.114 -> 0.105): floor = 0.89 + 0.105 - 1.0 = -0.005/sh
            # (strict 0.0 would merge-churn, managed hysteresis -0.015 MUST hold steady without merging!)
            books = {
                "46643561": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.855", "size": "100"}], "asks": [{"price": "0.895", "size": "100"}]},
                "46643562": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.105", "size": "100"}], "asks": [{"price": "0.145", "size": "100"}]},
            }
            ex.get_market_book = lambda tid: books[str(tid)]

            harv = SimpleNamespace(
                dry_run=False,
                executor=ex,
                active_positions={
                    "LP2A_LIVE_4664356_1": {
                        "trade_id": "LP2A_LIVE_4664356_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "4664356",
                        "condition_id": "0x" + "88" * 32,
                        "yes_token_id": "46643561",
                        "no_token_id": "46643562",
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "ask_yes_px": 0.89,
                        "ask_no_px": 0.15,
                        "ask_yes_order_id": "OID_Y_1",
                        "ask_no_order_id": "OID_N_1",
                        "rewards_max_spread_cents": 6.5,
                        "candle_expiry_ts": now_ts + 86400.0,
                        "managed_faml_quoter": False,
                    }
                },
                pending_entry_intents={"B1": {"notional_usd": 180.0, "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY"}},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=226.43,
                _v8_lp_2a_candidates_path=str(cand_file),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 4,
                    "v8_lp_2a_max_nav_pct": 0.22,
                    "v8_lp_2a_max_total_nav_pct": 0.50,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_managed_min_floor_per_share": -0.015,
                    "v8_lp_2a_min_tte_sec": 7200.0,
                    "v8_lp_2a_exit_min_tte_sec": 3600.0,
                },
            )
            preempt_calls = []
            with patch.object(
                rpv2,
                "preempt_makers_for_instant_taker_arb",
                side_effect=lambda *a, **kw: (preempt_calls.append(kw.get("reason")), (0, 0.0))[1],
            ):
                # 1) 1-tick flicker (-0.005/sh >= -0.015/sh) MUST NOT trigger MERGED_ZERO_LOSS_FLOOR_BREACH!
                r_hold = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
                self.assertEqual(len(r_hold["closed"]), 0)
                self.assertEqual(len(harv.active_positions), 1)
                # 2) No new candidate was ready -> ZERO speculative BOND1 preemptions!
                self.assertEqual(preempt_calls, [])

                # 3) If floor breaches deeply (-0.030/sh < -0.015/sh), live merge sets >= 900s (15m) exponential cooldown!
                books["46643562"] = {"_ws_ts": now_ts + 0.8, "bids": [{"price": "0.080", "size": "100"}], "asks": [{"price": "0.145", "size": "100"}]}
                books["46643561"]["_ws_ts"] = now_ts + 0.8
                r_merge = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
                self.assertEqual(len(r_merge["closed"]), 1)
                self.assertEqual(r_merge["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_FLOOR_BREACH")
                cd_ts = float(harv.__dict__.get("_v8_lp_2a_reentry_cd", {}).get("4664356", 0.0))
                self.assertGreaterEqual(cd_ts, now_ts + 1.0 + 900.0)

    def test_12_v1016_lp2a_dynamic_upsize_in_place_repeg_yield_rotation_and_s2_unblock(self) -> None:
        """
        v10.16 Profit Maximization Regression Proof:
          1) Config enables 30d LP_2A TTE + dynamic upsizing + in-place midpoint repeg + zero-loss yield rotation.
          2) Zero-Relayer in-place midpoint re-peg updates drifted 0-fill asks without calling mergePositions.
          3) Zero-loss yield rotation merges a stale $0.10/day crowded pool and enters a $25/day pool,
             dynamically upsizing high-yield minSz=20 pools up to $50 when L2 bid depth supports it.
          4) compute_lp2a_composite_rank_score ranks $30/day low-competition pool strictly above crowded $0.10/day whale pool.
        """
        from src.polymarket_research import riskless_protocol_v2_expansion as rpv2
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.v8_profit_maximization_engines import compute_lp2a_composite_rank_score
        import types

        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertGreaterEqual(float(rb["v8_lp_2a_max_tte_days"]), 30.0)
        self.assertLessEqual(float(rb["v8_lp_2a_max_tte_days"]), 365.0)
        self.assertIsInstance(rb["v8_lp_2a_enable_dynamic_upsize"], bool)
        self.assertTrue(bool(rb["v8_lp_2a_enable_in_place_repeg"]))
        self.assertTrue(bool(rb["v8_lp_2a_enable_yield_rotation"]))
        snap_rb = (GLOBAL_GOVERNANCE_MANAGER.snapshot or {}).get("riskless_boxes", {})
        self.assertAlmostEqual(float(snap_rb["v8_lp_2a_max_tte_days"]), float(rb["v8_lp_2a_max_tte_days"]), places=4)
        self.assertEqual(bool(snap_rb["v8_lp_2a_enable_dynamic_upsize"]), bool(rb["v8_lp_2a_enable_dynamic_upsize"]))
        self.assertTrue(bool(snap_rb["v8_lp_2a_enable_in_place_repeg"]))
        self.assertTrue(bool(snap_rb["v8_lp_2a_enable_yield_rotation"]))

        # Ranking proof: high expected daily reward dominates raw volume on crowded whale markets
        s_crowded_whale = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=0.10, daily_pool_usd=360.0, holding_reward_usd_per_day=0.0, volume_24hr=500_000.0, worst_case_single_fill_pnl_per_share=0.01
        )
        s_clean_high_roi = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=5.00, daily_pool_usd=50.0, holding_reward_usd_per_day=0.0, volume_24hr=2_000.0, worst_case_single_fill_pnl_per_share=0.01
        )
        self.assertGreater(s_clean_high_roi, s_crowded_whale)

        now_ts = 1_795_400_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            # Candidate pool #7209783: $500/day, minSz=20, high yield_per_dollar_day -> should upsize to $50!
            cand_p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts - 5.0,
                        "candidates": [
                            {
                                "market_id": "7209783",
                                "event_id": "evt_7209783",
                                "condition_id": "0x" + "7" * 64,
                                "yes_token_id": "72097831",
                                "no_token_id": "72097832",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "managed_faml_quoter": False,
                                "a_yes": 0.46,
                                "a_no": 0.57,
                                "tick_size": 0.01,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 6.5,
                                "daily_pool_usd": 500.0,
                                "total_yield_usd_per_day": 25.0,
                                "scaled_daily_usd_at_264_live_nav": 50.0,
                                "yield_per_dollar_day": 1.25,
                                "worst_case_single_fill_pnl_per_share": 0.01,
                                "end_ts": now_ts + 5.0 * 86400.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            # 1) Test Zero-Relayer In-Place Midpoint Re-Peg (0 merge calls!)
            books_rp = {
                "90011": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.58", "size": "200"}], "asks": [{"price": "0.59", "size": "200"}]},
                "90012": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.41", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}]},
                "72097831": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.44", "size": "250"}], "asks": [{"price": "0.45", "size": "250"}]},
                "72097832": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.55", "size": "250"}], "asks": [{"price": "0.56", "size": "250"}]},
            }
            posted_sells = []
            merged_calls = []
            split_calls = []

            class _FakeExV16:
                def get_collateral_balance(self):
                    return 220.0
                def get_relayer_quota_status(self):
                    return {"free_budget": 40, "daily_limit": 100}
                def get_order_status(self, oid):
                    return {"status": "LIVE", "size_matched": 0.0}
                def cancel_order(self, oid, **kwargs):
                    return {"is_canceled": True, "matched": 0.0, "canceled": [oid], "not_canceled": {}}
                def post_maker_exit_order(self, tok, px, sh, side="SELL", neg_risk=False):
                    oid = f"oid_{len(posted_sells)+1}_{tok}"
                    posted_sells.append((tok, px, sh))
                    return {"success": True, "orderID": oid}
                def merge_complete_set_positions(self, cid, qty, neg_risk=False):
                    merged_calls.append((cid, qty))
                    return {"merged": True, "success": True}
                def attempt_onchain_split_position(self, cid, qty, neg_risk=False, **kwargs):
                    split_calls.append((cid, qty))
                    return {"split": True, "success": True}

            class _FakeWSV16:
                def get_book(self, tok, max_age_sec=5.0):
                    return books_rp.get(str(tok))

            harv = types.SimpleNamespace(
                dry_run=False,
                executor=_FakeExV16(),
                _pos_market_ws=_FakeWSV16(),
                _last_known_collateral=220.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 1,
                    "v8_lp_2a_max_nav_pct": 0.22,
                    "v8_lp_2a_max_total_nav_pct": 0.50,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_dynamic_upsize": True,
                    "v8_lp_2a_enable_in_place_repeg": True,
                    "v8_lp_2a_enable_yield_rotation": True,
                    "v8_lp_2a_min_unwind_floor_per_share": 0.0012,
                    "v8_lp_2a_managed_min_floor_per_share": -0.015,
                    "v8_lp_2a_max_scratch_loss_usd": 1.50,
                    "v8_lp_2a_max_tte_days": 30.0,
                    "enable_r1_daily_loss_breaker": False,
                },
                active_positions={
                    "LP2A_LIVE_9001": {
                        "trade_id": "LP2A_LIVE_9001",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "9001",
                        "condition_id": "0x" + "9" * 64,
                        "yes_token_id": "90011",
                        "no_token_id": "90012",
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "ask_yes_px": 0.50,  # midpoint drifted to 0.585 -> 8.5c away (>4.5c maxSpread => qmin_zero_drift!)
                        "ask_no_px": 0.53,
                        "ask_yes_order_id": "old_y",
                        "ask_no_order_id": "old_n",
                        "rewards_max_spread_cents": 4.5,
                        "daily_pool_usd": 20.0,
                        "tick_size": 0.01,
                        "entry_ts": now_ts - 120.0,  # held < 10m -> should repeg in place, NOT rotate yet!
                        "candle_expiry_ts": now_ts + 5.0 * 86400.0,
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                    }
                },
                closed_positions=[],
                pending_entry_intents={},
            )
            r_rp = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            # Zero Relayer merges! Reposted 2 fresh asks around new 0.585 midpoint!
            self.assertEqual(len(merged_calls), 0)
            self.assertEqual(len(posted_sells), 2)
            self.assertEqual(harv.active_positions["LP2A_LIVE_9001"]["_lp2a_repeg_count"], 1)
            self.assertGreaterEqual(harv.active_positions["LP2A_LIVE_9001"]["ask_yes_px"], 0.60)

            # 2) Test Zero-Loss Yield Rotation + Dynamic Upsize to $50!
            # Make #9001 a crowded weak $0.10/day pool held >= 10m (650s)
            harv.active_positions["LP2A_LIVE_9001"]["entry_ts"] = now_ts - 650.0
            harv.active_positions["LP2A_LIVE_9001"]["daily_pool_usd"] = 1.0  # tiny pool -> <$0.10/day
            books_rp["90011"]["bids"] = [{"price": "0.58", "size": "50000"}]
            books_rp["90011"]["asks"] = [{"price": "0.59", "size": "50000"}]
            r_rot = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
            self.assertEqual(len(merged_calls), 1)
            self.assertEqual(r_rot["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_YIELD_ROTATION")
            # Immediately entered #7209783 AND dynamically upsized from minSz=20 -> $50!
            self.assertIsNotNone(r_rot["entered"])
            self.assertEqual(r_rot["entered"]["market_id"], "7209783")
            self.assertEqual(int(split_calls[-1][1]), 50)

    def test_13_v1017_preverified_yield_rotation_transient_split_cd_and_s2_fastgun_pocket(self) -> None:
        """
        v10.17 Live-Audit Bottleneck Fixes Regression Proof:
          1) Pre-verified Yield Rotation REFUSES to merge an active weak pool when challenger's live L2 book fails.
          2) Relayer V2 wallet-busy split failure (`tx_hash=None`, error=`SPLIT_TX_FAILED_OR_REVERTED`) sets a 15s
             transient cooldown (NOT 900s), while an actual on-chain revert (`tx_hash='0x...'`) sets 900s.
          3) Post-split maker exit failure rolls back via merge and sets a 60s anti-loop cooldown.
          4) `compute_sll_entry_budget` lets fast-gun `S2_RTDS_EXACT_TWAP_INTEGRATOR` draw from idle cash above $5.00
             even when slow `BOND1` bids exhaust the 92% SLL pool cap (fixing 5x INSUFFICIENT_MAKER_BOX_BUDGET).
        """
        from src.polymarket_research import riskless_protocol_v2_expansion as rpv2
        import types

        now_ts = 1_795_410_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            cid_chall = "0x" + "a" * 64
            cid_revert = "0x" + "b" * 64
            cand_p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts - 5.0,
                        "candidates": [
                            {
                                "market_id": "7208791",
                                "event_id": "evt_7208791",
                                "condition_id": cid_chall,
                                "yes_token_id": "72087911",
                                "no_token_id": "72087912",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "managed_faml_quoter": False,
                                "a_yes": 0.35,
                                "a_no": 0.70,
                                "tick_size": 0.01,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 6.5,
                                "daily_pool_usd": 500.0,
                                "total_yield_usd_per_day": 16.6,
                                "scaled_daily_usd_at_264_live_nav": 46.8,
                                "yield_per_dollar_day": 0.83,
                                "worst_case_single_fill_pnl_per_share": 0.008,
                                "end_ts": now_ts + 3.5 * 86400.0,
                            },
                            {
                                "market_id": "7209783",
                                "event_id": "evt_7209783",
                                "condition_id": cid_revert,
                                "yes_token_id": "72097831",
                                "no_token_id": "72097832",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "managed_faml_quoter": False,
                                "a_yes": 0.46,
                                "a_no": 0.60,
                                "tick_size": 0.01,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 6.5,
                                "daily_pool_usd": 500.0,
                                "total_yield_usd_per_day": 14.1,
                                "scaled_daily_usd_at_264_live_nav": 40.1,
                                "yield_per_dollar_day": 0.70,
                                "worst_case_single_fill_pnl_per_share": 0.007,
                                "end_ts": now_ts + 5.5 * 86400.0,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            # 1) Challenger books are MISSING -> Pre-verified Yield Rotation MUST NOT merge active weak slot!
            books_v17 = {
                "91001": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.50", "size": "50000"}], "asks": [{"price": "0.51", "size": "50000"}]},
                "91002": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.49", "size": "50000"}], "asks": [{"price": "0.50", "size": "50000"}]},
            }
            merged_v17 = []
            split_mode = {"mode": "busy_none_tx"}
            post_exit_mode = {"fail_yes": False}

            class _FakeExV17:
                def get_collateral_balance(self):
                    return 220.0
                def get_relayer_quota_status(self):
                    return {"free_budget": 40, "daily_limit": 100}
                def get_order_status(self, oid):
                    return {"status": "LIVE", "size_matched": 0.0}
                def cancel_order(self, oid, **kwargs):
                    return {"is_canceled": True, "matched": 0.0, "canceled": [oid], "not_canceled": {}}
                def post_maker_exit_order(self, tok, px, sh, side="SELL", neg_risk=False):
                    if post_exit_mode["fail_yes"] and str(tok) == "72087911":
                        return {"success": False, "orderID": None, "error": "INSUFFICIENT_UNRESERVED_BALANCE"}
                    return {"success": True, "orderID": f"oid_{tok}"}
                def merge_complete_set_positions(self, cid, qty, neg_risk=False):
                    merged_v17.append((cid, qty))
                    return {"merged": True, "success": True}
                def attempt_onchain_split_position(self, cid, qty, neg_risk=False, **kwargs):
                    if cid == cid_chall and split_mode["mode"] == "busy_none_tx":
                        return {"success": False, "error": "SPLIT_TX_FAILED_OR_REVERTED", "tx_hash": None}
                    if cid == cid_revert and split_mode["mode"] == "busy_none_tx":
                        return {"success": False, "error": "SPLIT_TX_FAILED_OR_REVERTED", "tx_hash": "0xdeadbeef"}
                    return {"success": True, "split": True, "tx_hash": "0xok123"}

            class _FakeWSV17:
                def get_book(self, tok, max_age_sec=5.0):
                    return books_v17.get(str(tok))

            harv = types.SimpleNamespace(
                dry_run=False,
                _skip_relayer_settle_sleep=True,
                executor=_FakeExV17(),
                _pos_market_ws=_FakeWSV17(),
                _last_known_collateral=220.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 1,
                    "v8_lp_2a_max_nav_pct": 0.22,
                    "v8_lp_2a_max_total_nav_pct": 0.50,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_dynamic_upsize": True,
                    "v8_lp_2a_enable_in_place_repeg": True,
                    "v8_lp_2a_enable_yield_rotation": True,
                    "v8_lp_2a_min_unwind_floor_per_share": 0.0012,
                    "v8_lp_2a_managed_min_floor_per_share": -0.015,
                    "v8_lp_2a_max_scratch_loss_usd": 1.50,
                    "v8_lp_2a_max_tte_days": 30.0,
                    "enable_r1_daily_loss_breaker": False,
                },
                active_positions={
                    "LP2A_LIVE_9100": {
                        "trade_id": "LP2A_LIVE_9100",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "9100",
                        "condition_id": "0x" + "9" * 64,
                        "yes_token_id": "91001",
                        "no_token_id": "91002",
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "ask_yes_px": 0.52,
                        "ask_no_px": 0.51,
                        "ask_yes_order_id": "old_y",
                        "ask_no_order_id": "old_n",
                        "rewards_max_spread_cents": 4.5,
                        "daily_pool_usd": 1.0,
                        "tick_size": 0.01,
                        "entry_ts": now_ts - 700.0,
                        "candle_expiry_ts": now_ts + 5.0 * 86400.0,
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                    }
                },
                closed_positions=[],
                pending_entry_intents={},
            )
            r_no_rot = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(merged_v17), 0, "Unverified missing-book challenger must NOT merge active slot!")
            self.assertIn("LP2A_LIVE_9100", harv.active_positions)

            # 2) Provide valid live books -> rotation fires, but Relayer wallet-busy (`tx_hash=None`) gives 15s cd
            #    while real on-chain revert (`tx_hash='0xdeadbeef'`) gives 900s cd!
            books_v17["72087911"] = {"_ws_ts": now_ts + 0.8, "bids": [{"price": "0.34", "size": "250"}], "asks": [{"price": "0.35", "size": "250"}]}
            books_v17["72087912"] = {"_ws_ts": now_ts + 0.8, "bids": [{"price": "0.66", "size": "250"}], "asks": [{"price": "0.67", "size": "250"}]}
            books_v17["72097831"] = {"_ws_ts": now_ts + 0.8, "bids": [{"price": "0.44", "size": "250"}], "asks": [{"price": "0.45", "size": "250"}]}
            books_v17["72097832"] = {"_ws_ts": now_ts + 0.8, "bids": [{"price": "0.55", "size": "250"}], "asks": [{"price": "0.56", "size": "250"}]}
            books_v17["91001"]["_ws_ts"] = now_ts + 0.8
            books_v17["91002"]["_ws_ts"] = now_ts + 0.8

            rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
            self.assertEqual(len(merged_v17), 1)
            cd_map = harv.__dict__.get("_lp2a_split_fail_cooldown", {})
            self.assertAlmostEqual(float(cd_map[cid_chall]) - (now_ts + 1.0), 15.0, delta=0.5)
            self.assertAlmostEqual(float(cd_map[cid_revert]) - (now_ts + 1.0), 900.0, delta=0.5)

            # 3) After 16s, transient busy cooldown expires -> post_maker_exit fails -> rollback merge + 60s cd!
            split_mode["mode"] = "ok"
            post_exit_mode["fail_yes"] = True
            t_post_fail = now_ts + 17.5
            for bk in books_v17.values():
                bk["_ws_ts"] = t_post_fail - 0.1
            r_pf = rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=t_post_fail)
            self.assertIsNone(r_pf["entered"])
            self.assertEqual(len(merged_v17), 2, "Post-split YES failure must rollback merge!")
            self.assertAlmostEqual(float(cd_map[cid_chall]) - t_post_fail, 60.0, delta=0.5)

            # 4) Fast-gun S2 budget pocket: when slow BOND1 bids reserve 90% of pool leaving $16.00 idle cash,
            #    S2_RTDS_EXACT_TWAP_INTEGRATOR STILL gets >= $7.00 (not 0 / INSUFFICIENT_MAKER_BOX_BUDGET),
            #    while slow BOND1 remains strictly capped!
            harv_s2 = types.SimpleNamespace(
                dry_run=False,
                max_exposure=250.0,
                _is_v5_unleashed_active=lambda: True,
                _current_equity_tier="SCALE",
                active_positions={
                    "LP1": {"box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "notional_usd": 80.0},
                    "B1_OPEN": {"box_type": "SINGLE_LEG_MAKER_LOCK", "notional_usd": 17.0},
                },
                pending_entry_intents={
                    f"b_{i}": {
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "notional_usd": 18.0,
                        "live_maker_anchor_inflight": True,
                    }
                    for i in range(8)  # $144 reserved in slow BOND1 bids
                },
                _last_known_collateral=160.0,
                _v52_last_known_collateral=160.0,
                _prepost_sll_reserved_usd={},
                _riskless_boxes_cfg={
                    "enable_guarded_r1_fillable_bands": True,
                    "r1_max_nav_pct_per_clip": 0.03,
                    "r1_max_clip_usd": 7.50,
                    "bond1_pool_pct": 0.80,
                },
            )
            # Free cash = $160 - $144 = $16.00 (above $5.00 pocket!), slow BOND1 pool already >80% utilized
            s2_budget, _, _ = rpv2.compute_sll_entry_budget(
                harv_s2,
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "mkt_s2_xrp_5m",
                160.0,
                True,
                True,
                {"seed_zero_loss_focus_bond1_pool_pct": 0.80},
                harv_s2._riskless_boxes_cfg,
                {},
                120.0,
                now_ts,
            )
            b1_budget, _, _ = rpv2.compute_sll_entry_budget(
                harv_s2,
                "BOND1_UMA_RESOLUTION_CARRY",
                "mkt_b1_sports",
                160.0,
                True,
                True,
                {"seed_zero_loss_focus_bond1_pool_pct": 0.80},
                harv_s2._riskless_boxes_cfg,
                {},
                3600.0,
                now_ts,
            )
            self.assertGreaterEqual(s2_budget, 7.0, f"S2 fast-gun must not starve at $16 free cash: got {s2_budget}")
            self.assertLess(b1_budget, 5.0, f"Slow BOND1 should remain below $5 min order at >90% pool utilization: got {b1_budget}")

            # 5) $500/day CLASS_B candidate with 1-tick negative drift (-$0.0024/sh) passes under allow_managed_loss=True
            #    (never rejected for stale managed_faml_quoter=False flag!) while staying rejected under strict False!
            cand_500 = {
                "market_id": "7209783",
                "condition_id": cid_revert,
                "yes_token_id": "72097831",
                "no_token_id": "72097832",
                "uma_status": "none",
                "managed_faml_quoter": False,
                "a_yes": 0.45,
                "a_no": 0.57,
                "tick_size": 0.01,
                "daily_pool_usd": 500.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 6.5,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
            }
            books_500 = {
                "72097831": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.427", "size": "250"}], "asks": [{"price": "0.45", "size": "250"}]},
                "72097832": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.548", "size": "250"}], "asks": [{"price": "0.57", "size": "250"}]},
            }
            h_500 = types.SimpleNamespace(
                dry_run=False,
                _pos_market_ws=types.SimpleNamespace(get_book=lambda t, max_age_sec=5.0: books_500.get(str(t))),
                executor=None,
            )
            ok_mgd, meta_mgd = rpv2.evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h_500, cand_500, now_ts=now_ts, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True, managed_min_floor_ps=-0.015
            )
            ok_str, _ = rpv2.evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h_500, cand_500, now_ts=now_ts, q_shares=20, min_rew_sz=20.0, allow_managed_loss=False, min_entry_floor_ps=0.0012
            )
            self.assertTrue(ok_mgd, f"$500/day pool at -0.2c drift must pass managed mode: {meta_mgd}")
            self.assertFalse(ok_str, "Strict R0 mode must still reject negative cover floor")

            # 6) v10.20 Heartbeat-Cancel Self-Healing: if CLOB heartbeat cancels both resting LP_2A SELL asks on restart
            #    (status='CANCELED', size_matched=0), Phase A immediately clears dead OIDs & re-posts fresh SELL asks
            #    at 0 Relayer merge cost (never sitting naked earning $0 rewards!).
            reposted_hb = []
            merged_hb = []

            class _FakeExHB:
                def get_collateral_balance(self):
                    return 170.0
                def get_relayer_quota_status(self):
                    return {"free_budget": 40, "daily_limit": 100}
                def get_open_orders(self):
                    return []
                def get_conditional_balance(self, tok):
                    return 20.0
                def get_order_status(self, oid):
                    return None  # Polymarket CLOB purges heartbeat-canceled zero-fill orders completely!
                def cancel_order(self, oid, **kwargs):
                    return {"is_canceled": True, "matched": 0.0}
                def post_maker_exit_order(self, tok, px, sh, side="SELL", neg_risk=False):
                    oid = f"healed_{len(reposted_hb)+1}_{tok}"
                    reposted_hb.append((tok, px, sh))
                    return {"success": True, "orderID": oid}
                def merge_complete_set_positions(self, cid, qty, neg_risk=False):
                    merged_hb.append((cid, qty))
                    return {"merged": True, "success": True}

            books_hb = {
                "72087911": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.34", "size": "250"}], "asks": [{"price": "0.35", "size": "250"}]},
                "72087912": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.66", "size": "250"}], "asks": [{"price": "0.67", "size": "250"}]},
            }
            harv_hb = types.SimpleNamespace(
                dry_run=False,
                executor=_FakeExHB(),
                _pos_market_ws=types.SimpleNamespace(get_book=lambda t, max_age_sec=5.0: books_hb.get(str(t))),
                _last_known_collateral=170.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 1,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_in_place_repeg": True,
                    "v8_lp_2a_enable_yield_rotation": False,
                    "enable_r1_daily_loss_breaker": False,
                },
                active_positions={
                    "LP2A_LIVE_7208791": {
                        "trade_id": "LP2A_LIVE_7208791",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "7208791",
                        "condition_id": cid_chall,
                        "yes_token_id": "72087911",
                        "no_token_id": "72087912",
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "ask_yes_px": 0.36,
                        "ask_no_px": 0.68,
                        "ask_yes_order_id": "dead_hb_y",
                        "ask_no_order_id": "dead_hb_n",
                        "rewards_max_spread_cents": 6.5,
                        "daily_pool_usd": 500.0,
                        "tick_size": 0.01,
                        "entry_ts": now_ts - 300.0,
                        "candle_expiry_ts": now_ts + 3.0 * 86400.0,
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                    }
                },
                closed_positions=[],
                pending_entry_intents={},
            )
            rpv2.step_v8_lp_2a_cover_floor_orchestrator(harv_hb, now_ts=now_ts)
            self.assertEqual(len(merged_hb), 0, "Heartbeat-canceled LP_2A asks must heal in-place with 0 Relayer merges")
            self.assertEqual(len(reposted_hb), 2, "Both YES & NO resting SELL asks must be re-posted")
            self.assertTrue(harv_hb.active_positions["LP2A_LIVE_7208791"]["ask_yes_order_id"].startswith("healed_"))
            self.assertTrue(harv_hb.active_positions["LP2A_LIVE_7208791"]["ask_no_order_id"].startswith("healed_"))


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
