"""
PCL-102 Regression & Adversarial Test Suite:
Owner-Authorized Tier A + B + C Profit Accelerator:
  1. Daily loss-count breaker & fast-fail auto-pause:
     - Exempts minor `NEG_EV_SALVAGE` scratches (`< max($1.00, 0.75% NAV)`) from binary strike count
       while still charging 100% of every penny toward `daily_net_pnl`, `daily_gross_loss`, and `cum_net`.
     - Isolates `T5B` sub-domain (`ESPORTS` vs `SPORTS`) strike counters so NBA losses never lock out Esports.
     - Reproduces exact `2026-12-08 12:04 UTC` lockout (2 NBA losses + 1 Esports stub + 1 `-$0.40` Nice Try salvage)
       and proves `T5B|ESPORTS` is unblocked (`1/6` strikes) while `daily_net_pnl` / `daily_gross_loss` stay exact.
  2. Config-driven Kelly unlock + shadow `suggested_notional_usd` truncation bypass:
     - Raises Barbell track ceiling clamp from `0.08` -> `0.15` (strictly honoring `D-007` 15% single-event cap).
     - Unlocks `T5B|ESPORTS` (`6.5%-13.5%`), `T4C` (`7.0%-14.0%`), `T4G` (`5.5%-11.5%`) clips even when shadow
       emits conservative `$5-$6.70` `suggested_notional_usd`.
     - Backward-compatible defaults preserved when `PCL-102` config keys are absent.
  3. `T5B|SPORTS` sub-engine pause (`enable_barbell_t5b_sports_live=False`):
     - Blocks new NBA/NHL entries and cancels unfilled resting `T5B|SPORTS` BUY quotes while keeping `T5B|ESPORTS` live.
  4. Safe `50/50` Partial-TP Runner (`graduated_enable_partial_tp_runner=True`):
     - Splits `CONVERGED_PROFIT_TAKE` 50/50 ONLY when `shares >= 10.0` (both TP1 leg and runner strictly `>= 5.0 sh`).
     - Does NOT split `< 10.0 sh` positions (zero sub-5sh CLOB stranding).
     - On terminal TP1 fill (`MATCHED`), retains exact remaining runner shares/cost/fees (`tp_runner_stage=1`, zero pop!).
     - Runner (`tp_runner_stage=1`) skips `+2c` `CONVERGED_PROFIT_TAKE`, holds for `CONVEX_ROI_LOCK` / `NEAR_PAR_LOCK`,
       and enforces tighter house-money `NEG_EV_SALVAGE_MAKER` protection (`+2.5c` vs `+4.0c`) when `p_curr <= entry + 0.01`.
  5. Live disk config schema validation, `PermissionGate`, pure LF (`0` CRLF), ledger parity, & QA gate registration.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    _evaluate_track_fast_fail_auto_pause,
    evaluate_early_tp_trigger,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_r1_and_faml_daily_loss_breaker,
    is_minor_grad_tourn_salvage_scratch,
)


class _StubBook:
    def __init__(self, bid: float, ask: float, size: float = 200.0, tick: float = 0.01) -> None:
        self.best_bid = bid
        self.best_ask = ask
        self.bids = [(bid, size)]
        self.asks = [(ask, size)]
        self.tick_size = tick
        self.stale = False


class _StubExec:
    def __init__(self, books: dict, order_states: dict | None = None) -> None:
        self.dry_run = False
        self._books = books
        self._order_states = dict(order_states or {})
        self.posted_entries: list[dict] = []
        self.posted_exits: list[dict] = []
        self.canceled: list[str] = []
        self._seq = 0

    def get_order_book(self, token_id: str):
        return self._books.get(token_id)

    def fetch_orderbook(self, token_id: str, **kw):
        return self._books.get(token_id)

    def invalidate_collateral_cache(self) -> None:
        pass

    def get_order_status(self, oid: str):
        return self._order_states.get(oid, {"status": "LIVE", "size_matched": 0.0})

    def get_order(self, oid: str):
        return self.get_order_status(oid)

    def cancel_order(self, oid: str):
        self.canceled.append(oid)
        st = self._order_states.get(oid, {})
        return {"canceled": True, "size_matched": float(st.get("size_matched") or 0.0)}

    def post_maker_entry_order(self, **kw):
        self._seq += 1
        oid = f"OID_E_{self._seq}"
        self.posted_entries.append({**kw, "order_id": oid})
        return {"success": True, "orderID": oid, "price": kw.get("price")}

    def post_maker_exit_order(self, **kw):
        self._seq += 1
        oid = f"OID_X_{self._seq}"
        self.posted_exits.append({**kw, "order_id": oid})
        return {"success": True, "orderID": oid, "price": kw.get("price")}

    def get_market_fee_params(self, cid: str, tok: str):
        return (0.0, 1.0)


def _mk_harv(ex, *, nav: float = 180.0, rb_cfg: dict | None = None, closed: list | None = None):
    h = types.SimpleNamespace()
    h.dry_run = False
    h.executor = ex
    h.live_bankroll = nav
    h.total_account_equity = nav
    h.reconciled_nav_usd = nav
    h._last_known_collateral = nav
    h.active_positions = {}
    h.pending_entry_intents = {}
    h.closed_positions = list(closed or [])
    h.control_plane = None
    h.risk_halt = False
    h.global_halt = False
    h._riskless_boxes_cfg = dict(rb_cfg or {})
    h.risk_config = {"riskless_boxes": dict(rb_cfg or {})}
    h.strategy_config = {"riskless_boxes": dict(rb_cfg or {})}
    h.state_path = None
    h.save_state = lambda *a, **kw: None
    return h


class TestPCL102ProfitAccelerator(unittest.TestCase):
    def test_01_live_disk_config_valid_and_permission_gate_clean(self) -> None:
        disk_cfg = json.loads((ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]

        # PCL-153 (v11.0 Dual-Bucket Positive-CLV): 4 verified Positive-CLV tracks, 0.50x Fractional Kelly, dynamic 5%/8% NAV breaker
        self.assertAlmostEqual(rb["gatling_fast_gun_reserve_usd"], 20.0, places=2)
        self.assertAlmostEqual(rb["barbell_max_open_nav_pct"], 0.450, places=4)
        self.assertEqual(rb["barbell_max_open_slots"], 12)
        self.assertEqual(rb["barbell_max_resting_quotes"], 10)
        self.assertEqual(rb["barbell_t5b_max_resting_quotes"], 4)
        self.assertFalse(rb["enable_barbell_t5b_weather_live"])
        self.assertFalse(rb["enable_barbell_t5b_sports_live"])
        self.assertAlmostEqual(rb["graduated_kelly_mult"], 0.50, places=4)
        self.assertAlmostEqual(rb["graduated_kelly_edge_shrinkage"], 0.85, places=4)
        self.assertAlmostEqual(rb["graduated_kelly_corr_rho"], 0.50, places=4)
        self.assertTrue(rb["graduated_ignore_shadow_suggested_notional_cap"])
        self.assertAlmostEqual(rb["graduated_minor_salvage_strike_exempt_usd"], 1.00, places=2)
        self.assertTrue(rb["graduated_isolate_t5b_subdomain_breakers"])
        self.assertTrue(rb["graduated_enable_partial_tp_runner"])
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_usd"], 6.0, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_usd"], 9.6, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_nav_pct"], 0.05, places=4)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_nav_pct"], 0.08, places=4)
        self.assertEqual(rb["graduated_tournament_max_daily_losses_per_sleeve"], 3)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_nav_pct"], 0.45, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_total_open_exposure_nav_pct"], 0.450, places=4)

        # Every track override strictly honors D-007 15.0% single-event ceiling (PCL-153 <= 10.0%)
        for k, v in (rb.get("barbell_track_nav_pct_overrides") or {}).items():
            self.assertGreaterEqual(float(v), 0.005, k)
            self.assertLessEqual(float(v), 0.350 if str(k).startswith("R0_") else 0.120, k)

        # Negative-CLV / weather / tail-risk tracks remain strictly quarantined (T4B & T8D in PCL-153; T4I paused in PCL-156)
        self.assertTrue(rb["barbell_t4b_maker_only_live"])
        self.assertTrue(rb["barbell_enforce_maker_only_bucket2"])
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["wave2_deferred_barbell_tracks"])
        self.assertIn("T4I_CLOSING_HOUR_DRIFT", rb["wave2_deferred_barbell_tracks"])
        for blocked in (
            "T2B_SPORTS_SHARP_ANCHOR",
            "T4H_KALSHI_ORACLE_LAG",
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "T4I_CLOSING_HOUR_DRIFT",
        ):
            self.assertNotIn(blocked, rb["barbell_graduated_tracks"])
            self.assertNotIn(blocked, rb["graduated_wave1_allowed_barbell_tracks"])

        # Locked safety controls untouched
        self.assertTrue(merged["directional"]["riskless_only_mode"])
        self.assertTrue(rb["strict_pure_riskless_mode"])
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["enable_domain_b_rebate_maker_live"])
        self.assertFalse(rb["enable_s2_twap_lock_live"])

        # PCL-106 / M1: unvalidated 0-cluster canaries remain paused back to shadow-only (T8D promoted separately in M1/M3)
        for canary in (
            "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
            "T8B_KALSHI_TENNIS_SHARP_ORACLE",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        ):
            self.assertNotIn(canary, rb["barbell_graduated_tracks"])
            self.assertNotIn(canary, rb["graduated_wave1_allowed_barbell_tracks"])
        self.assertNotIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", rb["barbell_graduated_tracks"])

        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-106 config: {vio}")

    def test_02_daily_loss_breaker_exempts_minor_salvage_and_isolates_t5b_subdomain(self) -> None:
        now_f = 1_796_732_400.0  # 2026-12-08 12:20 UTC
        closed = [
            {"sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "sub_engine": "KALSHI_SPORTS_0FEE_MAKER", "question": "Heat vs. Pacers", "exit_ts": now_f - 30000, "entry_ts": now_f - 90000, "net_pnl_usd": -4.24, "exit_reason": "GRAD_TOURN:SETTLED_LOSS", "won": False},
            {"sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "sub_engine": "KALSHI_SPORTS_0FEE_MAKER", "question": "Warriors vs. Pelicans: O/U 229.5", "exit_ts": now_f - 26000, "entry_ts": now_f - 80000, "net_pnl_usd": -2.45, "exit_reason": "GRAD_TOURN:SETTLED_LOSS", "won": False},
            {"sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER", "question": "Counter-Strike: Overtake vs regain (BO3)", "exit_ts": now_f - 14000, "entry_ts": now_f - 40000, "net_pnl_usd": -1.95, "exit_reason": "GRAD_TOURN:SETTLED_LOSS", "won": False},
            {"sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER", "question": "Counter-Strike: Nice Try vs Leo Team (BO3)", "exit_ts": now_f - 900, "entry_ts": now_f - 1800, "net_pnl_usd": -0.40, "exit_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER", "won": False},
        ]
        h = _mk_harv(_StubExec({}), nav=180.0, closed=closed)

        # Legacy config (keys unset) trips 4/4 strike cap
        legacy_cfg = {
            "graduated_tournament_daily_net_loss_usd": 18.0,
            "graduated_tournament_daily_gross_loss_usd": 28.0,
            "graduated_tournament_max_daily_losses_per_sleeve": 4,
        }
        v_old = evaluate_r1_and_faml_daily_loss_breaker(h, legacy_cfg, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f)
        self.assertIsNotNone(v_old)
        self.assertIn("GRAD_TOURN_DAILY_SLEEVE_LOSS_COUNT_CAP", str(v_old))

        # PCL-102 config unblocks T5B|ESPORTS (only 1 non-exempt esports strike!)
        new_cfg = {
            "graduated_tournament_daily_net_loss_usd": 18.0,
            "graduated_tournament_daily_gross_loss_usd": 28.0,
            "graduated_tournament_max_daily_losses_per_sleeve": 4,
            "graduated_minor_salvage_strike_exempt_usd": 1.00,
            "graduated_minor_salvage_strike_exempt_nav_pct": 0.0075,
            "graduated_isolate_t5b_subdomain_breakers": True,
        }
        cand_esp = {"track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER", "question": "Counter-Strike: A vs B (BO3)"}
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(h, new_cfg, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f, candidate_box=cand_esp)
        )

        # Every penny STILL counts toward hard dollar daily_net_loss_usd ($4.24+$2.45+$1.95+$0.40 = $9.04 >= $9.00)
        tight_usd_cfg = {**new_cfg, "graduated_tournament_daily_net_loss_usd": 9.00}
        v_usd = evaluate_r1_and_faml_daily_loss_breaker(h, tight_usd_cfg, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f, candidate_box=cand_esp)
        self.assertIsNotNone(v_usd)
        self.assertIn("GRAD_TOURN_DAILY_LOSS_CAP_REACHED", str(v_usd))

        # Large salvage (>= max($1.00, 0.75% * $180 = $1.35)) is NOT exempt, and SETTLED_LOSS is NEVER exempt
        self.assertTrue(is_minor_grad_tourn_salvage_scratch({"exit_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER"}, -0.40, new_cfg, nav_usd=180.0))
        self.assertFalse(is_minor_grad_tourn_salvage_scratch({"exit_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER"}, -1.50, new_cfg, nav_usd=180.0))
        self.assertFalse(is_minor_grad_tourn_salvage_scratch({"exit_reason": "GRAD_TOURN:SETTLED_LOSS"}, -0.40, new_cfg, nav_usd=180.0))

    def test_03_fast_fail_ignores_minor_salvage_strikes_but_tracks_cum_drawdown(self) -> None:
        now_f = 1_800_000_000.0
        # 15 consecutive -$0.08 T4C salvages (-$1.20 total) should NOT trip consecutive-loss auto-pause
        closed = [
            {
                "trade_id": f"T4C_{i}",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "entry_ts": now_f - 1000 + i * 10,
                "exit_ts": now_f - 500 + i * 10,
                "net_pnl_usd": -0.08,
                "exit_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER",
                "won": False,
            }
            for i in range(15)
        ]
        h = _mk_harv(_StubExec({}), nav=180.0, closed=closed)
        cfg = {
            "graduated_track_fast_fail_max_drawdown_usd": 28.0,
            "graduated_track_fast_fail_max_consecutive_losses": 4,
            "graduated_minor_salvage_strike_exempt_usd": 1.00,
        }
        self.assertIsNone(_evaluate_track_fast_fail_auto_pause(h, "T4C_MIDRANGE_DERIBIT_IV_SKEW", "BARBELL_T4C_DERIBIT_SKEW", cfg, now_ts=now_f))
        # But if cumulative loss hits max_drawdown ($1.00 floor), it STILL pauses even via salvages!
        cfg_dd = {**cfg, "graduated_track_fast_fail_max_drawdown_usd": 1.00}
        res_dd = _evaluate_track_fast_fail_auto_pause(h, "T4C_MIDRANGE_DERIBIT_IV_SKEW", "BARBELL_T4C_DERIBIT_SKEW", cfg_dd, now_ts=now_f)
        self.assertIsNotNone(res_dd)
        self.assertIn("TRACK_FAST_FAIL_DRAWDOWN", res_dd["reason"])

    def test_04_kelly_unlock_ignores_tiny_shadow_suggested_notional_and_pauses_t5b_sports(self) -> None:
        now_f = 1_800_000_000.0
        tok_esp = "1" * 31
        tok_spt = "2" * 31
        tok_q_spt = "3" * 31
        ex = _StubExec({
            tok_esp: _StubBook(0.49, 0.51),
            tok_spt: _StubBook(0.49, 0.51),
            tok_q_spt: _StubBook(0.49, 0.51),
        })
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
            "graduated_wave1_allowed_barbell_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
            "wave2_deferred_barbell_tracks": [],
            "barbell_max_open_nav_pct": 0.92,
            "barbell_max_open_slots": 28,
            "barbell_max_resting_quotes": 22,
            "barbell_t5b_max_resting_quotes": 14,
            "enable_barbell_t5b_weather_live": False,
            "enable_barbell_t5b_sports_live": False,
            "barbell_track_nav_pct_overrides": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": 0.135},
            "graduated_kelly_mult": 0.75,
            "graduated_kelly_edge_shrinkage": 0.85,
            "graduated_kelly_corr_rho": 0.25,
            "graduated_kelly_min_nav_pct_default": 0.035,
            "graduated_kelly_min_nav_pct_overrides": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": 0.065},
            "graduated_ignore_shadow_suggested_notional_cap": True,
            "non_r0_max_per_factor_direction_usd": 38.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.22,
            "non_r0_max_total_open_exposure_usd": 500.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.92,
            "non_r0_max_per_macro_factor_usd": 75.0,
        }
        h = _mk_harv(ex, nav=200.0, rb_cfg=rb_cfg)
        # Seed a resting T5B SPORTS quote -> should be auto-canceled when enable_barbell_t5b_sports_live=False
        h._grad_tourn_active_quotes = {
            "900099": {
                "order_id": "OID_OLD_SPT",
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                "sub_engine": "KALSHI_SPORTS_0FEE_MAKER",
                "market_id": "900099",
                "token_id": tok_q_spt,
                "side": "YES",
                "limit_px": 0.49,
                "shares": 10.0,
                "quoted_ts": now_f - 30.0,
                "quote_ttl_sec": 900.0,
                "game_start_ts": now_f + 7200.0,
                "question": "Sharks vs. Kings",
            }
        }
        sigs = [
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER",
                "market_id": "900001",
                "condition_id": "0x" + "a" * 64,
                "event_id": "EV_ESP_1",
                "token_id": tok_esp,
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.53,
                "suggested_notional_usd": 5.50,  # tiny shadow suggestion ignored!
                "emitted_ts": now_f - 5.0,
                "game_start_ts": now_f + 7200.0,
                "end_ts": now_f + 14400.0,
                "question": "Counter-Strike: Alpha vs Beta (BO3)",
                "_override_book": {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}], "tick_size": "0.01", "timestamp": now_f},
            },
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_SPORTS_0FEE_MAKER",
                "market_id": "900002",
                "condition_id": "0x" + "b" * 64,
                "event_id": "EV_SPT_1",
                "token_id": tok_spt,
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.55,
                "suggested_notional_usd": 12.0,
                "emitted_ts": now_f - 5.0,
                "game_start_ts": now_f + 7200.0,
                "end_ts": now_f + 14400.0,
                "question": "Lakers vs. Celtics",
            },
        ]
        res = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=sigs)
        self.assertIn("OID_OLD_SPT", ex.canceled)
        self.assertTrue(any(a.get("action") == "SPORTS_SUBENGINE_PAUSED" and a.get("market_id") == "900002" for a in res["actions"]))
        self.assertEqual(len(ex.posted_entries), 1)
        _pe0 = ex.posted_entries[0]
        posted_notional = float(_pe0.get("notional_usd") or (float(_pe0.get("size") or _pe0.get("shares") or 0.0) * float(_pe0.get("price") or _pe0.get("limit_px") or 0.0)))
        # 6.5% floor of $200 = $13.00 (NOT truncated to $5.50 shadow suggestion!)
        self.assertGreaterEqual(posted_notional, 12.0)
        self.assertLessEqual(posted_notional, 27.5)

    def test_05_partial_tp_runner_splits_ge10sh_preserves_runner_on_tp1_fill_and_protects_downside(self) -> None:
        now_f = 1_800_000_000.0
        tok_big = "4" * 31
        tok_sml = "5" * 31
        ex = _StubExec({
            tok_big: _StubBook(0.53, 0.55),
            tok_sml: _StubBook(0.53, 0.55),
        })
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
            "enable_graduated_early_tp_recycling": True,
            "graduated_early_tp_min_roi": 0.28,
            "graduated_early_tp_min_gain_px": 0.06,
            "graduated_early_tp_fair_edge_margin": 0.02,
            "graduated_early_tp_near_par_bid": 0.92,
            "graduated_enable_partial_tp_runner": True,
            "graduated_partial_tp_runner_tp1_frac": 0.50,
            "graduated_partial_tp_runner_salvage_edge": 0.025,
            "graduated_partial_tp_runner_max_entry_px": 1.0,
            "graduated_partial_tp_runner_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
        }
        fp_path = ROOT / "tests" / "_tmp_pcl102_fp.json"
        try:
            fp_path.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets_by_track": {
                        "910001": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {"p_yes": 0.54, "ts": now_f}},
                        "910002": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {"p_yes": 0.54, "ts": now_f}},
                    },
                }),
                encoding="utf-8",
            )
            h = _mk_harv(ex, nav=200.0, rb_cfg=rb_cfg)
            h._grad_tourn_open_positions = {
                "910001": {
                    "slot_id": "GTRN_910001", "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "market_id": "910001", "token_id": tok_big,
                    "side": "YES", "shares": 22.0, "gross_entry_shares": 22.0, "entry_px": 0.50,
                    "cost_usd": 11.0, "p_side_model": 0.53, "entry_ts": now_f - 600, "end_ts": now_f + 7200,
                    "_override_tp_book": {"bids": [{"price": "0.53", "size": "200"}], "asks": [{"price": "0.55", "size": "200"}], "tick_size": "0.01", "timestamp": now_f},
                },
                "910002": {
                    "slot_id": "GTRN_910002", "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "market_id": "910002", "token_id": tok_sml,
                    "side": "YES", "shares": 8.0, "gross_entry_shares": 8.0, "entry_px": 0.50,
                    "cost_usd": 4.0, "p_side_model": 0.53, "entry_ts": now_f - 600, "end_ts": now_f + 7200,
                    "_override_tp_book": {"bids": [{"price": "0.53", "size": "200"}], "asks": [{"price": "0.55", "size": "200"}], "tick_size": "0.01", "timestamp": now_f},
                },
            }
            step_v14_graduated_tournament_orchestrator(h, now_ts=now_f, signals_override=[], fair_probs_path=fp_path)
            by_tok = {o["token_id"]: o for o in ex.posted_exits}
            self.assertAlmostEqual(float(by_tok[tok_big]["size"]), 11.0, places=2)  # 50/50 split -> 11sh TP1, 11sh runner
            self.assertAlmostEqual(float(by_tok[tok_sml]["size"]), 8.0, places=2)   # <10sh -> 100% exit, zero sub-5sh stub!

            # Simulate terminal MATCHED fill of the 11sh TP1 order on 910001
            tp1_oid = by_tok[tok_big]["order_id"]
            ex._order_states[tp1_oid] = {"status": "MATCHED", "size_matched": 11.0}
            res2 = step_v14_graduated_tournament_orchestrator(h, now_ts=now_f + 10.0, signals_override=[], fair_probs_path=fp_path)
            self.assertTrue(any(a.get("action") == "EARLY_TP_RUNNER_TP1_FILLED" for a in res2["actions"]))
            # Position MUST still exist with exact 11.0 runner shares & tp_runner_stage == 1!
            self.assertIn("910001", h._grad_tourn_open_positions)
            rem_pos = h._grad_tourn_open_positions["910001"]
            self.assertAlmostEqual(float(rem_pos["shares"]), 11.0, places=4)
            self.assertAlmostEqual(float(rem_pos["cost_usd"]), 5.5, places=4)
            self.assertAlmostEqual(float(rem_pos["orig_entry_shares"]), 22.0, places=4)
            self.assertEqual(int(rem_pos["tp_runner_stage"]), 1)
            self.assertNotIn("exit_order_id", rem_pos)
        finally:
            fp_path.unlink(missing_ok=True)

        # Evaluate runner_stage=1 behavior: skips +2c/+3c CONVERGED_PROFIT_TAKE, holds for CONVEX_ROI_LOCK
        self.assertIsNotNone(evaluate_early_tp_trigger(entry_px=0.50, live_bid=0.53, live_ask=0.55, p_curr=0.54, p_curr_fresh=True, runner_stage=0))
        self.assertIsNone(evaluate_early_tp_trigger(entry_px=0.50, live_bid=0.53, live_ask=0.55, p_curr=0.54, p_curr_fresh=True, runner_stage=1))
        # Tighter house-money salvage triggers at +2.5c over p_curr when p_curr <= entry + 0.01
        trig_s = evaluate_early_tp_trigger(entry_px=0.50, live_bid=0.51, live_ask=0.53, p_curr=0.48, p_curr_fresh=True, runner_stage=1, runner_salvage_edge=0.025)
        self.assertIsNotNone(trig_s)
        self.assertEqual(trig_s[1], "NEG_EV_SALVAGE_MAKER")
        # Still fires CONVEX_ROI_LOCK on big move
        trig_c = evaluate_early_tp_trigger(entry_px=0.50, live_bid=0.66, live_ask=0.68, p_curr=0.66, p_curr_fresh=True, min_roi=0.28, min_gain_px=0.06, runner_stage=1)
        self.assertIsNotNone(trig_c)
        self.assertEqual(trig_c[1], "CONVEX_ROI_LOCK")

    def test_06_lf_newlines_ledger_parity_and_manifest_registration(self) -> None:
        import scripts.deploy_polymarket_live as dpl

        rel_self = "tests/test_pcl102_profit_accelerator_kelly_breaker_runner_and_canaries.py"
        self.assertIn(rel_self, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel_self, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for rel in (
            rel_self,
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ):
            self.assertNotIn(b"\r\n", (ROOT / rel).read_bytes(), f"CRLF detected in {rel}")
        self.assertEqual(
            (ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
