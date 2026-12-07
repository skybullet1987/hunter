"""
PCL-074 Unit & Regression Tests (incl. adversarial review coverage):
1. Kalshi weather bracket matching (`allow_shifted=False`, `max_shifted_mid_skew`, missing bid/ask -> None).
2. Same-day (`D+0`) Kalshi CLI vs. Polymarket `:53` routine hourly METAR oracle basis guard in executor
   (pre-12:00Z D+0 window, missing `end_ts`, DST/non-US city handling, shifted-bracket `+/`, and Phase 2
   cancellation of overnight resting D+1 forecast-weather quotes crossing local midnight).
3. Open weather `12:00:00Z` placeholder `endDate` exemption preserves resting passive TP orders past
   `11:55 UTC` (no post/cancel churn loop!) AND enables `NEAR_PAR_TAKER_LOCK` strict-FOK recycle at `>= $0.999`
   even on empty-ask books (Dallas `GTRN_7572143`), with `0.1`-share 4-decimal quantization, 24h early-exit
   lockout registration, `outcome_unknown` reservation + ERC-1155 reconciliation, and `partial=True` fills.
4. Deterministic near-par settlement receivables (`best_bid >= 0.995` or `AWAITING_REDEMPTION`, reading
   `entry_px` with `entry_price` fallback) do not deadlock risk-bearing `barbell_max_open_slots`.
5. `BOND1` `eval_sll_live_book_poll` stamps `_defaulted_dead_book_hold = True` on auto-populated default
   hold (and pops it cleanly on ample/ceiling hold), and `sync_sll_ample_idle_cash_hold` uses `$20.00` floor.
6. `profit_orchestrator.py` computes honest `nav_mark_to_bid_usd`, requires all `PROBED_USER_SYSTEMD_UNITS`
   active for `live_24x7_services_verified`, auto-resolves ONLY retired-unit `EVT-*` alerts (preserving active
   production unit crash/OOM tickets!), and replaces hardcoded `"0 losses post-lock"`.
7. `render_extended_tournaments_markdown` shows `LIVE_OWNER_PROMOTED` even after prior `ROLLED_BACK`, and
   `barbell_shadow_arena.py` `_record_t5b_fair_prob` enforces `<= 1c` spread on `0.00`/`1.00` quotes.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import tests  # noqa: F401, E402
from src.directional_alpha.barbell_shadow_strategies import (
    kalshi_weather_bracket_implied_bid_ask,
)
from src.paa_os.profit_orchestrator import (
    PROBED_USER_SYSTEMD_UNITS,
    DominusOptimizationSupervisor,
    DominusProfitOrchestrator,
)
from src.polymarket_research.graduated_tournament_live_executor import (
    _EARLY_EXIT_REASON_TOKENS,
    _is_locked_near_par_settlement_receivable,
    _is_locked_out_after_early_exit,
    _is_open_weather_placeholder_end,
    _is_same_day_forecast_weather_oracle_basis,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG
from src.polymarket_research.riskless_protocol_v2_expansion import (
    eval_sll_live_book_poll,
    sync_sll_ample_idle_cash_hold,
)
from src.polymarket_research.tournament_graduation_evaluator import (
    render_extended_tournaments_markdown,
)


def _mk_stub_harv(*, bankroll: float = 113.34, unwind_fn=None, rb_cfg=None):
    class _Ex:
        def __init__(self):
            self.dry_run = False
            self.auth_mode = "AUTHENTICATED_L2"
            self.posted_maker = []
            self.posted_exit = []
            self.unwinds = []
            self.sniped = []
            self.canceled = []
            self.reserved = []
            self.released = []
            self.order_statuses = {}
            self.erc_bals = {}

        def get_collateral_balance(self, **kw):
            return bankroll

        def post_maker_entry_order(self, **kw):
            self.posted_maker.append(dict(kw))
            return {
                "orderID": f"OID_E_{len(self.posted_maker)}",
                "price": kw.get("price", 0.50),
                "shares": kw.get("notional_usd", 5.0) / max(0.01, float(kw.get("price", 0.50))),
            }

        def post_maker_exit_order(self, **kw):
            self.posted_exit.append(dict(kw))
            return {"orderID": f"OID_X_{len(self.posted_exit)}", "price": kw.get("price")}

        def cancel_order(self, oid):
            self.canceled.append(oid)
            return {"is_canceled": True}

        def get_order_status(self, oid):
            return self.order_statuses.get(oid, {"status": "LIVE", "matched": 0.0})

        def get_onchain_erc1155_balance(self, tok):
            return self.erc_bals.get(tok)

        def execute_unwind_order(self, **kw):
            self.unwinds.append(dict(kw))
            if unwind_fn is not None:
                return unwind_fn(kw)
            sz = float(kw["size"])
            px = float(kw["min_price"])
            return {
                "success": True,
                "orderID": f"OID_U_{len(self.unwinds)}",
                "matched_size": sz,
                "taking_amount": round(sz * px, 6),
                "fee_usd": 0.0001,
            }

        def execute_snipe_order(self, **kw):
            self.sniped.append(dict(kw))
            return types.SimpleNamespace(
                success=True, order_id="OID_S_1", size=10.0, price=0.5, notional_usd=5.0, fee_usd=0.0, details={}
            )

        def reserve_inventory(self, *a, **kw):
            self.reserved.append((a, kw))

        def release_inventory(self, reservation_id="", **kw):
            self.released.append(reservation_id)

    ex = _Ex()
    cfg = dict(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
    cfg.update(
        {
            "enable_barbell_graduated_live": True,
            "enable_graduated_early_tp_recycling": True,
            "barbell_graduated_tracks": [
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "T3E_LIVE_METAR_WEATHER_LOCK",
                "T4G_ESPORTS_BO3_MATH_RV",
            ],
            "graduated_wave1_allowed_barbell_tracks": [
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "T3E_LIVE_METAR_WEATHER_LOCK",
                "T4G_ESPORTS_BO3_MATH_RV",
            ],
            "barbell_max_open_slots": 16,
            "barbell_max_open_nav_pct": 0.65,
            "barbell_t5b_weather_max_nav_pct": 0.035,
            "graduated_max_weather_positions_per_city_day": 1,
            "non_r0_max_per_factor_direction_usd": 14.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.075,
            "non_r0_max_total_open_exposure_usd": 125.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.65,
        }
    )
    if rb_cfg:
        cfg.update(rb_cfg)
    harv = types.SimpleNamespace(
        dry_run=False,
        executor=ex,
        live_bankroll=bankroll,
        total_account_equity=bankroll + 76.65,
        reconciled_nav_usd=bankroll + 76.65,
        _last_known_collateral=bankroll,
        _riskless_boxes_cfg=cfg,
        _grad_tourn_hydrated=True,
        active_positions={},
        closed_positions=[],
        pending_entry_intents={},
        global_halt_reasons=[],
        risk_halt=False,
        enforce_pure_riskless_mode=False,
        control_plane=None,
        _grad_tourn_open_positions={},
        _grad_tourn_active_quotes={},
        _grad_tourn_seen_signal_ids={},
        save_state=lambda: None,
    )
    return harv, ex


class TestPCL074WeatherOracleEarlyTPBond1AndAccounting(unittest.TestCase):
    def test_01_kalshi_weather_bracket_exact_skew_and_missing_quote_guards(self) -> None:
        den_rows = [
            {"ticker": "KXHIGHDEN-26DEC06-B31.5", "strike_type": "between", "floor_strike": 31.0, "cap_strike": 32.0, "yes_bid": 0.81, "yes_ask": 0.85},
            {"ticker": "KXHIGHDEN-26DEC06-B33.5", "strike_type": "between", "floor_strike": 33.0, "cap_strike": 34.0, "yes_bid": 0.15, "yes_ask": 0.17},
        ]
        default_b = kalshi_weather_bracket_implied_bid_ask(den_rows, p_lo=32.0, p_hi=33.0, p_kind="between")
        self.assertIsNotNone(default_b)
        self.assertIn("+/", default_b[2])
        self.assertIsNone(
            kalshi_weather_bracket_implied_bid_ask(den_rows, p_lo=32.0, p_hi=33.0, p_kind="between", allow_shifted=False)
        )
        self.assertIsNone(
            kalshi_weather_bracket_implied_bid_ask(den_rows, p_lo=32.0, p_hi=33.0, p_kind="between", max_shifted_mid_skew=0.25)
        )
        # Missing yes_bid=None must return None (NOT default to 0.0!)
        missing_bid = [{"ticker": "KMISS", "strike_type": "between", "floor_strike": 31.0, "cap_strike": 32.0, "yes_bid": None, "yes_ask": 0.03}]
        self.assertIsNone(kalshi_weather_bracket_implied_bid_ask(missing_bid, p_lo=31.0, p_hi=32.0, p_kind="between"))
        # Balanced shifted brackets pass skew guard; exact matches always pass allow_shifted=False
        bal_rows = [
            {"ticker": "K1", "strike_type": "between", "floor_strike": 69.0, "cap_strike": 70.0, "yes_bid": 0.30, "yes_ask": 0.32},
            {"ticker": "K2", "strike_type": "between", "floor_strike": 71.0, "cap_strike": 72.0, "yes_bid": 0.34, "yes_ask": 0.36},
        ]
        self.assertIsNotNone(
            kalshi_weather_bracket_implied_bid_ask(bal_rows, p_lo=70.0, p_hi=71.0, p_kind="between", max_shifted_mid_skew=0.25)
        )
        exact = kalshi_weather_bracket_implied_bid_ask(den_rows, p_lo=31.0, p_hi=32.0, p_kind="between", allow_shifted=False)
        self.assertEqual(exact, (0.81, 0.85, "KXHIGHDEN-26DEC06-B31.5"))

    def test_02_same_day_weather_oracle_basis_dst_nonus_and_phase2_quote_cancel(self) -> None:
        # 09:00 UTC Dec 6 = 03:00 CST (exact pre-12:00Z window where live Houston/Austin/Denver entered!)
        now_09z = datetime(2026, 12, 6, 9, 0, 0, tzinfo=timezone.utc).timestamp()
        end_dec6 = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        end_dec7 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc).timestamp()

        # D+0 Austin pre-12:00Z vetoed
        v_aus = _is_same_day_forecast_weather_oracle_basis(
            "KXHIGHAUS:2026-12-06", {"end_ts": end_dec6, "kalshi_ticker": "KXHIGHAUS-26DEC06-B76.5"}, now_09z
        )
        self.assertIn("WEATHER_SAME_DAY_ORACLE_BASIS_VETO", str(v_aus))
        # Elapsed >48h with end_ts=0 STILL vetoed (no upper bound leak!)
        now_dec10 = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertIsNotNone(_is_same_day_forecast_weather_oracle_basis("KXHIGHTHOU:2026-12-06", {"end_ts": 0.0}, now_dec10))
        # Non-US Tokyo: Dec 5 16:00Z = Dec 6 01:00 JST -> ALREADY D+0 in Tokyo!
        now_jst_d0 = datetime(2026, 12, 5, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertIsNotNone(_is_same_day_forecast_weather_oracle_basis("CITY:TOKYO:2026-12-06", {"end_ts": end_dec6}, now_jst_d0))
        # US DST check: 2026-07-06 04:30Z = 00:30 EDT (Boston/Atlanta already D+0!)
        now_edt_d0 = datetime(2026, 7, 6, 4, 30, 0, tzinfo=timezone.utc).timestamp()
        self.assertIsNotNone(_is_same_day_forecast_weather_oracle_basis("KXHIGHTATL:2026-07-06", {"end_ts": 0.0}, now_edt_d0))
        # D+1 LA at 20:00 PST Dec 5 (04:00Z Dec 6) is NOT yet Dec 6 locally -> allowed!
        now_la_d1 = datetime(2026, 12, 6, 4, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertIsNone(_is_same_day_forecast_weather_oracle_basis("KXHIGHLAX:2026-12-06", {"end_ts": end_dec6}, now_la_d1))
        # D+1 shifted bracket vetoed
        v_sh = _is_same_day_forecast_weather_oracle_basis(
            "KXHIGHDEN:2026-12-07",
            {"end_ts": end_dec7, "kalshi_ticker": "KXHIGHDEN-26DEC07-B31.5+/KXHIGHDEN-26DEC07-B33.5"},
            now_09z,
        )
        self.assertIn("WEATHER_SHIFTED_BRACKET_VETO", str(v_sh))

        # End-to-end orchestrator: vetoes pre-12:00Z D+0 Austin TAKER & shifted D+1 Denver, cancels resting overnight D+0 quote, allows D+1 Atlanta
        harv, ex = _mk_stub_harv(bankroll=150.0)
        harv._grad_tourn_active_quotes["7572197"] = {
            "market_id": "7572197", "token_id": "TOK_HOU_Q", "order_id": "OID_OVERNIGHT_HOU",
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXHIGHTHOU:2026-12-06",
            "side": "NO", "limit_px": 0.44, "shares": 10.0, "notional_usd": 4.40,
            "quoted_ts": now_09z - 60.0, "quote_ttl_sec": 3600.0, "end_ts": end_dec6,
        }
        bk_ok = {"bids": [{"price": "0.20", "size": "100"}], "asks": [{"price": "0.22", "size": "100"}], "_ws_ts": now_09z}
        sigs = [
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "aus_d0",
                "emitted_ts": now_09z, "ttl_sec": 120.0, "market_id": "7572187", "condition_id": "0x" + "1" * 64,
                "token_id": "TOK_AUS", "event_id": "1504884", "factor_key": "KMKR:KXHIGHAUS:2026-12-06",
                "kalshi_ticker": "KXHIGHAUS-26DEC06-B76.5", "question": "Highest temp in Austin 76-77F Dec 6?",
                "side": "YES", "execution_mode": "TAKER", "limit_px": 0.22, "p_side_model": 0.35, "edge_bps": 1126.6,
                "end_ts": end_dec6, "_override_book": bk_ok,
            },
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "den_sh",
                "emitted_ts": now_09z, "ttl_sec": 120.0, "market_id": "7599001", "condition_id": "0x" + "2" * 64,
                "token_id": "TOK_DEN", "event_id": "1510999", "factor_key": "KMKR:KXHIGHDEN:2026-12-07",
                "kalshi_ticker": "KXHIGHDEN-26DEC07-B31.5+/KXHIGHDEN-26DEC07-B33.5",
                "question": "Highest temp in Denver 32-33F Dec 7?",
                "side": "YES", "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.20, "p_side_model": 0.35, "edge_bps": 1500.0,
                "end_ts": end_dec7, "_override_book": bk_ok,
            },
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "atl_d1",
                "emitted_ts": now_09z, "ttl_sec": 120.0, "market_id": "7598239", "condition_id": "0x" + "3" * 64,
                "token_id": "TOK_ATL", "event_id": "1510275", "factor_key": "KMKR:KXHIGHTATL:2026-12-07",
                "kalshi_ticker": "KXHIGHTATL-26DEC07-B66.5", "question": "Highest temp in Atlanta 66-67F Dec 7?",
                "side": "NO", "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.20, "p_side_model": 0.35, "edge_bps": 1500.0,
                "end_ts": end_dec7, "_override_book": bk_ok,
            },
        ]
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_09z, signals_override=sigs)
        acts = {a["market_id"]: a["action"] for a in res["actions"]}
        self.assertIn("OID_OVERNIGHT_HOU", ex.canceled)
        self.assertEqual(acts.get("7572187"), "WEATHER_ORACLE_BASIS_VETO")
        self.assertEqual(acts.get("7599001"), "WEATHER_ORACLE_BASIS_VETO")
        self.assertEqual(acts.get("7598239"), "MAKER_QUOTE_POSTED")
        self.assertEqual(len(ex.sniped), 0)

    def test_03_near_par_0999_recycle_fractional_lot_lockout_delayed_and_no_tp_churn(self) -> None:
        now_dec6 = datetime(2026, 12, 6, 16, 15, 0, tzinfo=timezone.utc).timestamp()
        end_placeholder = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        _open_meta = lambda _m: {"closed": False, "umaResolutionStatus": ""}
        self.assertIn("NEAR_PAR_TAKER_LOCK", _EARLY_EXIT_REASON_TOKENS)

        # 3a. Dallas 10.0 sh @ 0.978, empty asks, 2560.96 sh @ 0.999 -> strict-FOK recycle + 24h lockout + mirror synced
        dal_pos = {
            "slot_id": "GTRN_7572143_1796538120", "market_id": "7572143", "token_id": "TOK_DAL_NO",
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK", "live_sleeve": "BARBELL_T3E_METAR_LOCK",
            "factor_key": "METAR:KDAL:2026-12-06",
            "question": "Will the highest temperature in Dallas be between 70-71°F on December 6?",
            "side": "NO", "entry_px": 0.978, "entry_price": 0.978, "shares": 10.0, "gross_entry_shares": 10.0,
            "cost_usd": 9.7821, "notional_usd": 9.7821, "best_bid": 0.999, "end_ts": end_placeholder,
            "entry_ts": now_dec6 - 36000.0, "neg_risk": True, "source": "BARBELL", "status": "POSITION_CONFIRMED",
            "_override_tp_book": {
                "bids": [{"price": "0.998", "size": "306"}, {"price": "0.999", "size": "2560.96"}],
                "asks": [], "tick_size": "0.001", "_ws_ts": now_dec6,
            },
        }
        self.assertTrue(_is_open_weather_placeholder_end(dal_pos, now_dec6))
        self.assertFalse(_is_open_weather_placeholder_end({"end_ts": end_placeholder, "question": "Will BTC hit $100k?"}, now_dec6))
        self.assertTrue(_is_locked_near_par_settlement_receivable(dal_pos))

        harv, ex = _mk_stub_harv(bankroll=113.34)
        harv._grad_tourn_open_positions["7572143"] = dict(dal_pos)
        harv.active_positions[dal_pos["slot_id"]] = {**dict(dal_pos), "box_type": "GRADUATED_TOURNAMENT"}
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_dec6, signals_override=[], meta_fetcher=_open_meta)
        self.assertEqual(len(ex.unwinds), 1)
        self.assertEqual(ex.unwinds[0]["min_price"], 0.999)
        self.assertEqual(ex.unwinds[0]["size"], 10.0)
        self.assertTrue(ex.unwinds[0]["strict_fok"])
        self.assertEqual(res["open_positions"], 0)
        self.assertNotIn(dal_pos["slot_id"], harv.active_positions)
        self.assertEqual(res["actions"][0]["action"], "NEAR_PAR_TAKER_LOCK_FILLED")
        self.assertAlmostEqual(res["actions"][0]["net_pnl_usd"], 9.99 - 0.0001 - 9.7821, places=4)
        self.assertTrue(_is_locked_out_after_early_exit(harv, "7572143", "NO", now_dec6 + 60.0))

        # 3b. Fractional 10.17 sh rounds down to 10.1 sh (exact 4-dec USDC at 0.999) & emits PARTIAL leaving 0.07 sh dust
        frac_pos = dict(dal_pos, shares=10.17, gross_entry_shares=10.17, cost_usd=9.9463)
        harv_f, ex_f = _mk_stub_harv(bankroll=100.0)
        harv_f._grad_tourn_open_positions["7572143"] = frac_pos
        res_f = step_v14_graduated_tournament_orchestrator(harv_f, now_ts=now_dec6, signals_override=[], meta_fetcher=_open_meta)
        self.assertEqual(ex_f.unwinds[0]["size"], 10.1)
        self.assertEqual(res_f["actions"][0]["action"], "NEAR_PAR_TAKER_LOCK_PARTIAL")
        self.assertAlmostEqual(harv_f._grad_tourn_open_positions["7572143"]["shares"], 0.07, places=3)

        # 3c. outcome_unknown=True preserves exit_reservation_id & reconciles via ERC-1155 == 0.0 (releasing reservation!)
        harv_u, ex_u = _mk_stub_harv(
            bankroll=100.0,
            unwind_fn=lambda kw: {"success": False, "outcome_unknown": True, "orderID": "OID_UNK_1", "reservation_id": "RES_UNK_1"},
        )
        harv_u._grad_tourn_open_positions["7572143"] = dict(dal_pos)
        step_v14_graduated_tournament_orchestrator(harv_u, now_ts=now_dec6, signals_override=[], meta_fetcher=_open_meta)
        p_u = harv_u._grad_tourn_open_positions["7572143"]
        self.assertEqual(p_u["exit_order_status"], "NEAR_PAR_DELAYED_PENDING")
        self.assertEqual(p_u["exit_reservation_id"], "RES_UNK_1")
        ex_u.order_statuses["OID_UNK_1"] = {"status": "DELAYED", "matched": 0.0}
        ex_u.erc_bals["TOK_DAL_NO"] = None  # RPC down -> fail closed, no retry unwind!
        step_v14_graduated_tournament_orchestrator(harv_u, now_ts=now_dec6 + 10.0, signals_override=[], meta_fetcher=_open_meta)
        self.assertEqual(len(ex_u.unwinds), 1)
        self.assertIn("7572143", harv_u._grad_tourn_open_positions)
        ex_u.erc_bals["TOK_DAL_NO"] = 0.0  # Confirmed filled on-chain -> close & release reservation!
        res_rec = step_v14_graduated_tournament_orchestrator(harv_u, now_ts=now_dec6 + 12.0, signals_override=[], meta_fetcher=_open_meta)
        self.assertEqual(res_rec["open_positions"], 0)
        self.assertIn("RES_UNK_1", ex_u.released)

        # 3d. P0 Regression: resting passive TP maker on open weather placeholder market past 11:55Z is NOT canceled!
        la_tp = {
            "slot_id": "GTRN_7572988_1", "market_id": "7572988", "token_id": "TOK_LA",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "factor_key": "KMKR:KXHIGHLAX:2026-12-06", "question": "Highest temp in Los Angeles 66-67F Dec 6?",
            "side": "NO", "entry_px": 0.47, "shares": 10.0, "cost_usd": 4.70, "best_bid": 0.85,
            "end_ts": end_placeholder, "entry_ts": now_dec6 - 10000.0, "source": "BARBELL", "status": "POSITION_CONFIRMED",
            "exit_order_id": "OID_LA_TP", "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.86, "tp_posted_ts": now_dec6 - 15.0, "tp_trigger_bid": 0.85,
            "tp_reason": "CONVEX_ROI_LOCK",
            "_override_tp_book": {"bids": [{"price": "0.85", "size": "50"}], "asks": [{"price": "0.87", "size": "50"}], "_ws_ts": now_dec6},
        }
        harv_c, ex_c = _mk_stub_harv(bankroll=100.0)
        harv_c._grad_tourn_open_positions["7572988"] = la_tp
        step_v14_graduated_tournament_orchestrator(harv_c, now_ts=now_dec6, signals_override=[], meta_fetcher=_open_meta)
        self.assertEqual(ex_c.canceled, [], "Resting TP on open weather placeholder market must NOT be canceled past 11:55Z!")

    def test_04_locked_near_par_receivable_entry_px_and_slot_exemption(self) -> None:
        # P1 Regression: reads `entry_px` even when `entry_price` key is absent (non-T3E near-par lock)
        self.assertTrue(_is_locked_near_par_settlement_receivable({"track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "entry_px": 0.91, "best_bid": 0.996}))
        self.assertFalse(_is_locked_near_par_settlement_receivable({"track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_px": 0.50, "best_bid": 0.996}))

        now_f = datetime(2026, 12, 6, 16, 15, 0, tzinfo=timezone.utc).timestamp()
        harv, ex = _mk_stub_harv(bankroll=120.0, rb_cfg={"barbell_max_open_slots": 2, "enable_graduated_early_tp_recycling": False})
        harv._grad_tourn_open_positions["100"] = {
            "market_id": "100", "source": "BARBELL", "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "entry_px": 0.50, "best_bid": 0.52, "cost_usd": 5.0, "shares": 10.0,
            "end_ts": now_f + 36000.0, "status": "POSITION_CONFIRMED",
        }
        harv._grad_tourn_open_positions["200"] = {
            "market_id": "200", "source": "BARBELL", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "entry_px": 0.92, "best_bid": 0.999, "cost_usd": 9.20, "shares": 10.0,
            "end_ts": now_f + 36000.0, "status": "POSITION_CONFIRMED",
        }
        sig_cs2 = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "cs2_new",
            "emitted_ts": now_f, "ttl_sec": 120.0, "market_id": "300", "condition_id": "0x" + "4" * 64,
            "token_id": "TOK_CS2", "event_id": "1599999", "factor_key": "KMKR:KXCS2GAME:1599999",
            "question": "Counter-Strike: Team A vs Team B (BO3)", "side": "YES",
            "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.50, "p_side_model": 0.60, "edge_bps": 1000.0,
            "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "50"}], "asks": [{"price": "0.52", "size": "50"}], "_ws_ts": now_f},
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f, signals_override=[sig_cs2], meta_fetcher=lambda _m: {"closed": False}
        )
        self.assertEqual([a["action"] for a in res["actions"]], ["MAKER_QUOTE_POSTED"])
        self.assertEqual(len(ex.posted_maker), 1)

    def test_05_bond1_defaulted_dead_book_flag_and_hyper_growth_idle_floor(self) -> None:
        now_m = time.monotonic()
        cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.998,
            "_posted_mono": now_m - 5.0, "_matched_notional_usd": 0.0,
            "_posted_notional_usd": 20.0, "_init_l1_q_usd": 60.0,
        }
        bk_w = {"bids": [{"price": "0.997", "size": "80"}], "asks": [], "minimum_tick_size": "0.001"}
        bk_o = {"bids": [{"price": "0.001", "size": "10"}], "asks": []}
        act, _, _, _ = eval_sll_live_book_poll(
            bk_o, bk_w, cand, 0.997, 0.94, 0.998, 0.05, 0.001,
            True, False, 0, 350.0, 45.0, time.time() + 3600.0, None,
        )
        self.assertEqual(act, "OK")
        if cand.get("_dead_book_max_hold_sec") is not None:
            self.assertTrue(cand.get("_defaulted_dead_book_hold"))

        # Uses `notional_usd` (canonical key read by pending_intents_cash_reserved_usd)
        hv_hg = types.SimpleNamespace(
            dry_run=False, _last_known_collateral=113.34,
            pending_entry_intents={"I1": {"notional_usd": 78.70}},  # free = 34.64 (30.6% >= 25% & >= $20)
        )
        self.assertTrue(
            sync_sll_ample_idle_cash_hold(
                hv_hg, {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY"}, 113.34,
                {"sll_dead_book_max_hold_sec": 20.0, "_defaulted_dead_book_hold": True}, {}, False, False,
            )
        )
        hv_low = types.SimpleNamespace(
            dry_run=False, _last_known_collateral=113.34,
            pending_entry_intents={"I1": {"notional_usd": 96.0}},  # free = 17.34 < $20 floor
        )
        self.assertFalse(sync_sll_ample_idle_cash_hold(hv_low, {}, 113.34, {}, {}, False, False))
        # Explicit caller override without _defaulted_dead_book_hold still returns False
        self.assertFalse(sync_sll_ample_idle_cash_hold(hv_hg, {}, 113.34, {"sll_dead_book_max_hold_sec": 20.0}, {}, False, False))

    def test_06_honest_mark_to_bid_nav_full_unit_check_and_retired_only_evt_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data/polymarket/paa").mkdir(parents=True, exist_ok=True)
            (root / "ops/autonomy/state").mkdir(parents=True, exist_ok=True)
            (root / "config").mkdir(parents=True, exist_ok=True)
            all_units = {u: "active" for u in PROBED_USER_SYSTEMD_UNITS}
            remote_snap = {
                "source": "kraken-finland-ssh-readonly",
                "user_units": all_units,
                "live_bankroll": 113.34,
                "total_account_equity": 189.99,
                "reconciled_nav_usd": 189.99,
                "active_positions": {
                    "P1": {"cost_usd": 40.0, "entry_shares": 100.0, "best_bid": 0.25},  # mtb=25.0 (tests entry_shares fallback)
                    "P2": {"cost_usd": 36.65, "shares": 50.0, "best_bid": 0.5154},      # mtb=25.77
                },
                "closed_positions_count": 500,
                "risk_halt": False,
            }
            # Partial user_units snapshot MUST NOT pass live_24x7_services_verified!
            sup_p = DominusOptimizationSupervisor(repo_root=root)
            sup_p.probe_remote_kraken_snapshot = lambda *a, **kw: {**remote_snap, "user_units": {"polymarket-live-harvester.service": "active"}}
            self.assertFalse(sup_p.run_supervision_pass(sync_remote=True)["live_24x7_services_verified"])

            sup = DominusOptimizationSupervisor(repo_root=root)
            sup.probe_remote_kraken_snapshot = lambda *a, **kw: remote_snap
            rep = sup.run_supervision_pass(sync_remote=True)
            self.assertTrue(rep["live_24x7_services_verified"])
            fin = rep["financial_metrics_live_only"]
            self.assertAlmostEqual(fin["total_book_equity_usd"], 189.99, places=2)
            self.assertAlmostEqual(fin["nav_mark_to_bid_usd"], 164.11, places=2)
            self.assertAlmostEqual(fin["unrealized_pnl_mark_to_bid_usd"], -25.88, places=2)

            # Retired unit EVT-687639 auto-resolves; real active unit outage EVT-999999 MUST STAY READY!
            (root / "ops/autonomy/state/backlog.json").write_text(
                json.dumps([
                    {
                        "item_id": "EVT-687639",
                        "title": "Inactive production user systemd units detected: ['polymarket-shadow-rewards-arena.service']",
                        "strategy_regime": "INFRA", "status": "READY", "assigned_agent": "paa-24x7-daemon-supervisor",
                        "priority_score": 3.05, "expected_net_ev_usd_per_day": 3.99,
                    },
                    {
                        "item_id": "EVT-999999",
                        "title": "Inactive production user systemd units detected: ['polymarket-live-harvester.service']",
                        "strategy_regime": "INFRA", "status": "READY", "assigned_agent": "paa-24x7-daemon-supervisor",
                        "priority_score": 4.00, "expected_net_ev_usd_per_day": 5.00,
                    },
                ]),
                encoding="utf-8",
            )
            orch = DominusProfitOrchestrator(repo_root=root)
            orch.supervisor.probe_remote_kraken_snapshot = lambda *a, **kw: remote_snap
            orch.run_cycle(sync_remote=True, cycle_note="pcl074 verify")
            by_id = {x["item_id"]: x["status"] for x in orch.load_backlog()}
            self.assertEqual(by_id["EVT-687639"], "VERIFIED_COMPLETE")
            self.assertEqual(by_id["EVT-999999"], "READY", "Active production unit outage ticket must NOT be wiped!")
            perf_md = (root / "ops/autonomy/PERFORMANCE_BASELINE.md").read_text(encoding="utf-8")
            self.assertIn("164.1100", perf_md)
            self.assertNotIn("0 losses post-lock", perf_md)

    def test_07_unified_report_live_owner_promoted_overrides_rolled_back_and_t5b_bounds(self) -> None:
        md = render_extended_tournaments_markdown(
            {
                "status": "COLLECTING", "hours_elapsed": 180.0, "stale": False,
                "tracks": {
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {"live_wired": True, "verdict": "COLLECTING"},
                    "T4B_STRIKE_LADDER_CONVEXITY_RV": {"live_wired": True, "verdict": "COLLECTING"},
                    "T5C_SPORTS_ALT_LINE_CURVE_RV": {"live_wired": True, "verdict": "COLLECTING"},
                },
            },
            None,
            domains_state={"barbell_tracks": {"T4B_STRIKE_LADDER_CONVEXITY_RV": {"status": "ROLLED_BACK"}}},
            active_live_barbell_tracks=["T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "T4B_STRIKE_LADDER_CONVEXITY_RV"],
        )
        self.assertEqual(md.count("`LIVE_OWNER_PROMOTED`"), 2)
        self.assertIn("`ARMED_WAITING`", md)

        arena_src = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_text(encoding="utf-8")
        self.assertIn("if (0.01 <= kb_v and ka_v <= 0.99 and sp_v <= 0.05 + 1e-9) or (sp_v <= 0.01 + 1e-9):", arena_src)
        self.assertIn("wx_same_day_cli_metar_veto", arena_src)
        self.assertIn("allow_shifted=False", arena_src)

    def test_08_live_config_disables_t5b_weather_while_preserving_esports_and_t3e(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertIs(disk_cfg["riskless_boxes"].get("enable_barbell_t5b_weather_live"), False)

        now_f = datetime(2026, 12, 6, 16, 30, 0, tzinfo=timezone.utc).timestamp()
        end_d1 = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        harv, ex = _mk_stub_harv(bankroll=150.0, rb_cfg={"enable_barbell_t5b_weather_live": False})
        harv._grad_tourn_active_quotes["7598272"] = {
            "market_id": "7598272", "token_id": "TOK_AUS_D1", "order_id": "OID_AUS_D1_Q",
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXHIGHAUS:2026-12-07",
            "side": "NO", "limit_px": 0.74, "shares": 8.0, "notional_usd": 5.92,
            "quoted_ts": now_f - 30.0, "quote_ttl_sec": 3600.0, "end_ts": end_d1,
        }
        bk_ok = {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.52", "size": "100"}], "_ws_ts": now_f}
        sigs = [
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "wx_d1_blk",
                "emitted_ts": now_f, "ttl_sec": 120.0, "market_id": "7598239", "condition_id": "0x" + "5" * 64,
                "token_id": "TOK_ATL_D1", "event_id": "1510275", "factor_key": "KMKR:KXHIGHTATL:2026-12-07",
                "kalshi_ticker": "KXHIGHTATL-26DEC07-B66.5", "question": "Highest temp in Atlanta 66-67F Dec 7?",
                "side": "NO", "execution_mode": "TAKER", "limit_px": 0.52, "p_side_model": 0.65, "edge_bps": 1300.0,
                "end_ts": end_d1, "_override_book": bk_ok,
            },
            {
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "cs2_ok",
                "emitted_ts": now_f, "ttl_sec": 120.0, "market_id": "7699999", "condition_id": "0x" + "6" * 64,
                "token_id": "TOK_CS2_OK", "event_id": "1599998", "factor_key": "KMKR:KXCS2GAME:1599998",
                "question": "Counter-Strike: Alpha vs Beta (BO3)", "side": "YES",
                "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.50, "p_side_model": 0.62, "edge_bps": 1200.0,
                "end_ts": end_d1, "_override_book": bk_ok,
            },
        ]
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=sigs)
        acts = {a["market_id"]: a["action"] for a in res["actions"]}
        self.assertIn("OID_AUS_D1_Q", ex.canceled)
        self.assertEqual(acts.get("7598239"), "WEATHER_SUBENGINE_PAUSED")
        self.assertEqual(acts.get("7699999"), "MAKER_QUOTE_POSTED")
        self.assertEqual(len(ex.sniped), 0)

    def test_09_t5b_next_day_weather_suppressed_from_fair_probs_sidecar(self) -> None:
        import scripts.barbell_shadow_arena as bsa
        from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot

        now_ts = datetime(2026, 12, 6, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        kalshi_snap = {
            "weather": [
                {
                    "series": "KXHIGHTATL", "station": "KATL", "date_ymd": "2026-12-07",
                    "ticker": "KXHIGHTATL-26DEC07-B66.5", "strike_type": "between",
                    "floor_strike": 66.0, "cap_strike": 67.0, "yes_bid": 0.10, "yes_ask": 0.12,
                },
            ],
            "price": [], "sports": [], "esports": [], "sports_spreads": [], "sports_totals": [],
        }
        wx_mkts = [
            {
                "id": "M_ATL_D1", "question": "Will the highest temperature in Atlanta be between 66-67°F on December 7?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YA", "NA"]',
                "volumeNum": 5000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T12:00:00Z",
            },
        ]
        books = {
            "YA": L2BookSnapshot(token_id="YA", bids=[(0.22, 100.0)], asks=[(0.24, 100.0)], ts=now_ts),
            "NA": L2BookSnapshot(token_id="NA", bids=[(0.76, 100.0)], asks=[(0.78, 100.0)], ts=now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                weather_markets=wx_mkts, kalshi_snap=kalshi_snap,
            )
            fp_path = Path(td) / "barbell_live_fair_probs.json"
            fp_mkts = json.loads(fp_path.read_text(encoding="utf-8")).get("markets", {}) if fp_path.exists() else {}
            self.assertNotIn("M_ATL_D1", fp_mkts)
            # Non-weather T5B signals still record fair probs normally
            arena._emit_live_graduated_signal(
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                {
                    "signal_id": "sig_cs2_1", "market_id": "M_CS2_OK", "side": "YES",
                    "p_side_model": 0.68, "category": "sports", "factor_key": "KMKR:KXCS2GAME:999",
                },
                now_ts,
            )
            self.assertIn("M_CS2_OK", arena._live_fair_probs_cache)
            # T5B weather payload emitted directly still must NOT poison fair probs
            arena._emit_live_graduated_signal(
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                {
                    "signal_id": "sig_wx_1", "market_id": "M_AUS_D1", "side": "NO",
                    "p_side_model": 0.81, "category": "weather", "factor_key": "KMKR:KXHIGHAUS:2026-12-07",
                },
                now_ts,
            )
            self.assertNotIn("M_AUS_D1", arena._live_fair_probs_cache)

    def test_10_grad_tourn_breaker_and_audit_count_open_near_zero_mtm(self) -> None:
        import audit_losing_trades as alt
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_f = datetime(2026, 12, 6, 20, 30, 0, tzinfo=timezone.utc).timestamp()
        ent_pre_pause = datetime(2026, 12, 6, 9, 30, 0, tzinfo=timezone.utc).timestamp()
        ent_post_pause = datetime(2026, 12, 6, 18, 30, 0, tzinfo=timezone.utc).timestamp()
        end_today = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        old_day = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc).timestamp()

        cfg = dict(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        cfg.update({
            "enable_r1_daily_loss_breaker": True,
            "enable_barbell_t5b_weather_live": False,
            "barbell_graduated_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "T4G_ESPORTS_BO3_MATH_RV"],
            "graduated_tournament_daily_net_loss_usd": 18.0,
            "graduated_tournament_daily_gross_loss_usd": 28.0,
        })
        harv, _ = _mk_stub_harv(bankroll=130.0, rb_cfg=cfg)
        harv.closed_positions = [
            {"trade_id": "C1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "entry_ts": ent_pre_pause, "exit_ts": now_f - 60, "net_pnl_usd": -2.50, "won": False, "status": "SETTLED"},
        ]
        harv.active_positions = {
            # Near-zero dead position today -> $15.78 loss (+ $2.50 realized = $18.28 >= $18.00)
            "NZ_HOU": {
                "trade_id": "NZ_HOU", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "factor_key": "KMKR:KXHIGHTHOU:2026-12-06",
                "question": "Highest temp in Houston 76-77°F on Dec 6?", "side": "NO",
                "shares": 36.0, "entry_price": 0.44, "best_bid": 0.005, "cost_basis_usd": 15.96,
                "entry_ts": ent_pre_pause, "end_ts": end_today,
            },
            # Cheap 0.04 lottery ticket entered @ 0.04 (NOT a collapsed position -> ignored!)
            "LOTTO": {
                "trade_id": "LOTTO", "sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "shares": 100.0, "entry_price": 0.04, "best_bid": 0.02, "cost_basis_usd": 4.00,
                "entry_ts": ent_post_pause, "end_ts": end_today,
            },
            # D-001 disputed position -> excluded from MTM loss!
            "DISP": {
                "trade_id": "DISP", "sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "shares": 50.0, "entry_price": 0.90, "best_bid": 0.002, "cost_basis_usd": 45.00,
                "umaResolutionStatus": "disputed", "entry_ts": ent_post_pause, "end_ts": end_today,
            },
            # Stale 3-day-old dead position -> excluded from today's UTC breaker!
            "OLD_DEAD": {
                "trade_id": "OLD_DEAD", "sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "shares": 50.0, "entry_price": 0.50, "best_bid": 0.01, "cost_basis_usd": 25.00,
                "entry_ts": old_day, "end_ts": old_day,
            },
        }
        veto = evaluate_r1_and_faml_daily_loss_breaker(
            harv, cfg, sleeve="BARBELL_T4G_ESPORTS_BO3", now_ts=now_f
        )
        self.assertIsNotNone(veto)
        self.assertTrue(str(veto).startswith("GRAD_TOURN_DAILY_LOSS_CAP_REACHED:"))
        self.assertIn(":mtm=15.78:", str(veto))

        # Audit summary reports pre-pause legacy weather separately without firing false breach
        st_legacy = {"live_bankroll": 130.0, "reconciled_nav_usd": 135.0, "active_positions": {"NZ_HOU": harv.active_positions["NZ_HOU"]}}
        summ = alt.summarize_open_near_zero_mtm_positions(st_legacy, strategy_cfg={"riskless_boxes": cfg})
        self.assertEqual(summ["open_near_zero_mtm_count"], 1)
        self.assertAlmostEqual(summ["open_near_zero_legacy_loss_usd"], 15.78, places=2)
        self.assertAlmostEqual(summ["open_near_zero_active_loss_usd"], 0.0, places=2)
        anoms_leg = alt.inspect_live_riskless_invariants(st_legacy, strategy_cfg={"riskless_boxes": cfg})
        self.assertFalse(any(a.get("code") == "OPEN_NEAR_ZERO_MTM_BREACH" for a in anoms_leg))

        # Active post-pause non-legacy near-zero MTM >= $18 DOES fire OPEN_NEAR_ZERO_MTM_BREACH
        st_act = {
            "live_bankroll": 130.0,
            "active_positions": {
                "ACT_DEAD": {
                    "trade_id": "ACT_DEAD", "sleeve": "BARBELL_T4G_ESPORTS_BO3",
                    "track_id": "T4G_ESPORTS_BO3_MATH_RV", "side": "YES",
                    "shares": 40.0, "entry_price": 0.50, "best_bid": 0.01, "cost_basis_usd": 20.00,
                    "entry_ts": ent_post_pause, "end_ts": end_today,
                },
            },
        }
        anoms_act = alt.inspect_live_riskless_invariants(st_act, strategy_cfg={"riskless_boxes": cfg})
        self.assertTrue(any(a.get("code") == "OPEN_NEAR_ZERO_MTM_BREACH" for a in anoms_act))

    def test_11_sports_team_side_scenario_wall_normalization(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            _compute_pretrade_scenario_wall_state,
            evaluate_pretrade_correlated_scenario_wall,
            resolve_non_r0_macro_factor_direction,
        )

        now_f = datetime(2026, 12, 6, 23, 45, 0, tzinfo=timezone.utc).timestamp()
        rb_sw = {
            "non_r0_max_per_factor_direction_usd": 14.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.0,
            "non_r0_max_total_open_exposure_usd": 125.0,
            "non_r0_max_per_macro_factor_usd": 28.0,
        }
        harv, _ = _mk_stub_harv(bankroll=150.0, rb_cfg=rb_sw)
        harv.active_positions = {
            # Live Magic vs Cavs (`1472335`): Cavaliers (-3.5) NO == Magic +3.5 (even with stale persisted macro_direction="NO"!)
            "P_CAV_NO": {
                "trade_id": "P_CAV_NO", "market_id": "7595032", "event_id": "1472335",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXNBASPREAD:NBA_401937098",
                "macro_factor": "SPORTS:NBA:1472335", "macro_direction": "NO", "side": "NO",
                "cost_basis_usd": 6.00, "question": "Spread: Cavaliers (-3.5)",
            },
            # Live Magic vs Cavs O/U 220.5 Over == TOTAL:OVER (must NOT pollute TEAM:MAGIC!)
            "P_OU_OVR": {
                "trade_id": "P_OU_OVR", "market_id": "7595028", "event_id": "1472335",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXNBATOTAL:NBA_401937098",
                "macro_factor": "SPORTS:NBA:1472335", "macro_direction": "YES", "side": "YES",
                "cost_basis_usd": 3.50, "question": "Magic vs. Cavaliers: O/U 220.5",
            },
            # Live Clippers vs Timberwolves (`1472337`): ML NO (Timberwolves) + (-6.5) YES -> same TEAM:TIMBERWOLVES!
            "P_TW_ML": {
                "trade_id": "P_TW_ML", "market_id": "7415544", "event_id": "1472337",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXNBAGAME:NBA_401937100",
                "macro_factor": "SPORTS:NBA:1472337", "macro_direction": "NO", "side": "NO",
                "cost_basis_usd": 5.00, "question": "Clippers vs. Timberwolves",
            },
            "P_TW_65": {
                "trade_id": "P_TW_65", "market_id": "7598470", "event_id": "1472337",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXNBASPREAD:NBA_401937100",
                "macro_factor": "SPORTS:NBA:1472337", "macro_direction": "YES", "side": "YES",
                "cost_basis_usd": 6.00, "question": "Spread: Timberwolves (-6.5)",
            },
            # Live CS2 LAG Gaming vs Without a Roof (`1509688`): SPORTS:CS2 vs SPORTS:ESPORTS + acronym WaR!
            "P_CS2_ML": {
                "trade_id": "P_CS2_ML", "market_id": "7596235", "event_id": "1509688",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "factor_key": "KMKR:KXCS2GAME:1509688",
                "macro_factor": "SPORTS:CS2:1509688", "macro_direction": "YES", "side": "YES",
                "cost_basis_usd": 8.00, "question": "Counter-Strike: LAG Gaming vs Without a Roof (BO3) - ESL",
            },
        }
        # 1) Adding Magic (-2.5) YES combines with Cavaliers (-3.5) NO ($6.00) -> NOT polluted by O/U ($3.50)!
        st_mag = _compute_pretrade_scenario_wall_state(
            harv, rb_sw, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f,
            candidate_box={
                "event_id": "1472335", "factor_key": "KMKR:KXNBASPREAD:NBA_401937098",
                "side": "YES", "question": "Spread: Magic (-2.5)",
            },
        )
        self.assertEqual(st_mag["cand_md"], "TEAM:MAGIC")
        self.assertAlmostEqual(st_mag["cur_fd"], 6.00, places=2)
        self.assertAlmostEqual(st_mag["cur_mf"], 9.50, places=2)
        # Even without O/U open, sibling-spread inference pairs {CAVALIERS, MAGIC} -> TEAM:MAGIC!
        harv_no_ou, _ = _mk_stub_harv(bankroll=150.0, rb_cfg=rb_sw)
        harv_no_ou.active_positions = {"P_CAV_NO": harv.active_positions["P_CAV_NO"]}
        st_mag2 = _compute_pretrade_scenario_wall_state(
            harv_no_ou, rb_sw, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f,
            candidate_box={
                "event_id": "1472335", "factor_key": "KMKR:KXNBASPREAD:NBA_401937098",
                "side": "YES", "question": "Spread: Magic (-2.5)",
            },
        )
        self.assertEqual(st_mag2["cand_md"], "TEAM:MAGIC")
        self.assertAlmostEqual(st_mag2["cur_fd"], 6.00, places=2)

        # 2) Opposite side (Cavaliers -3.5 YES == TEAM:CAVALIERS) does NOT collide with TEAM:MAGIC ($0.00)!
        st_cav = _compute_pretrade_scenario_wall_state(
            harv, rb_sw, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", now_ts=now_f,
            candidate_box={
                "event_id": "1472335", "factor_key": "KMKR:KXNBASPREAD:NBA_401937098",
                "side": "YES", "question": "Spread: Cavaliers (-3.5)",
            },
        )
        self.assertEqual(st_cav["cand_md"], "TEAM:CAVALIERS")
        self.assertAlmostEqual(st_cav["cur_fd"], 0.00, places=2)

        # 3) Timberwolves (-7.5) YES sees ML NO ($5) + (-6.5) YES ($6) = $11.00 -> blocks $4.00 (> $14.00 cap)!
        veto_tw = evaluate_pretrade_correlated_scenario_wall(
            harv, rb_sw, sleeve="BARBELL_T5B_KALSHI_MACRO_MKR", candidate_notional_usd=4.00, now_ts=now_f,
            candidate_box={
                "event_id": "1472337", "factor_key": "KMKR:KXNBASPREAD:NBA_401937100",
                "side": "YES", "question": "Spread: Timberwolves (-7.5)",
            },
        )
        self.assertIsNotNone(veto_tw)
        self.assertIn("TEAM:TIMBERWOLVES", str(veto_tw))

        # 4) CS2 cross-track (SPORTS:CS2 vs SPORTS:ESPORTS + acronym WaR) sums LAG Gaming ($8.00 + $7.00 > $14.00)!
        st_cs2 = _compute_pretrade_scenario_wall_state(
            harv, rb_sw, sleeve="BARBELL_T4G_ESPORTS_BO3", now_ts=now_f,
            candidate_box={
                "event_id": "1509688", "factor_key": "ESPORTS_BO3:1509688",
                "side": "NO", "question": "Map Handicap: WaR (-1.5) vs LAG Gaming (+1.5)",
            },
        )
        self.assertEqual(st_cs2["cand_mf"], "SPORTS:ESPORTS:1509688")
        self.assertEqual(st_cs2["cand_md"], "TEAM:LAG_GAMING")
        self.assertAlmostEqual(st_cs2["cur_fd"], 8.00, places=2)

        # 5) Public resolve_non_r0_macro_factor_direction contract stays backward-compatible!
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", "league": "NHL", "event_id": "EV_NHL", "side": "NO", "question": "Spread: Sabres (-1.5)"}
            ),
            ("SPORTS:NHL:EV_NHL", "NO"),
        )


if __name__ == "__main__":
    unittest.main()
