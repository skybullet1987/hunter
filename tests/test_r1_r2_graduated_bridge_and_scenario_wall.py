#!/usr/bin/env python3
"""
M2 Unit & Integration Tests (`tests/test_r1_r2_graduated_bridge_and_scenario_wall.py`):
  1. 4 Latent Bugs in `graduated_tournament_live_executor.py`:
     - Bug 1: `T5A`–`T5J` `max_tte_days`, expired `end_ts`, and pregame kickoff buffers.
     - Bug 2: Adverse-midpoint, edge-decay, and side-flip cancellation across ALL `POST_ONLY_MAKER` tracks.
     - Bug 3: Cross-track correlated macro-beta cap across distinct `event_id`s.
     - Bug 4: Live CLOB fee-rate re-verification (`get_market_fee_params(cid, tok)` live-only vs
       `peek_cached_fee_params` dry-run), canonical maker fill fee fields (`MAKER_FILLED` &
       `MAKER_RACE_FILLED`), and per-track fast-fail auto-pause (`-$10` DD or `3` consecutive losses).
  2. Pre-Trade Correlated Scenario Wall (`<= $6.00`/`3%` factor-dir, `<= $30.00`/`15%` total non-R0,
     dedup against mirrored `active_positions`/`pending_entry_intents`, R0 exemption, `for_existing_order`).
  3. `S2_NEGRISK_PRESPLIT_YES` registry (`PURE_R0_CORE_SLEEVES` / `NEAR_R0_PRESPLIT_SLEEVES`,
     `len(BARBELL_TRACK_TO_LIVE_SLEEVE) == 28`, `S2_EXACT_TWAP_LOCK` still retired) & live NR3
     atomic executor bridge (even when `enable_barbell_graduated_live == False`, 2.0x collateral,
     ask>=1.045 & bid>=1.015, partial-fill `active_positions` + `reserve_inventory`).
  4. Wave 1 scope, Wave 2 deferral (`T4B`, `T4C`, `T5G`, `T5B`, `T2E`), `P3` unpromoted guard,
     `3% -> 5% -> 7%` evidence-gated scaling (`>= 10` trades & `PF >= 1.35`), `MANUAL_GRADUATION_ONLY`,
     and Zero-Trust `PermissionGate` invariants (`0/16` protected files).
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    _evaluate_track_fast_fail_auto_pause,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    NEAR_R0_PRESPLIT_SLEEVES,
    PURE_R0_CORE_SLEEVES,
    classify_sleeve_regime,
    is_pure_r0_sleeve,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    check_strict_pure_riskless_candidate_gate,
    evaluate_pretrade_correlated_scenario_wall,
    evaluate_r1_and_faml_daily_loss_breaker,
    resolve_non_r0_macro_factor_direction,
)


def _mk_stub_harv(*, now_ts: float, dry_run: bool = True, bankroll: float = 200.0, rb_cfg: dict | None = None):
    class _StubEx:
        def __init__(self) -> None:
            self.dry_run = dry_run
            self.snipes: list = []
            self.maker_posts: list = []
            self.canceled: list = []
            self.reserved: list = []
            self.fee_calls: list = []
            self.peek_calls: list = []
            self.nr3_calls: list = []
            self.order_statuses: dict = {}
            self.fill_summaries: dict = {}
            self.order_versions: dict = {}
            self.cached_fees: dict = {}
            self.live_fees: dict = {}
            self.safe_atomic_router_verified = True

        def execute_snipe_order(self, **kw):
            self.snipes.append(kw)
            px = float(kw["target_price"])
            nu = float(kw["notional_usd"])
            fr = float(kw.get("market_fee_rate") or 0.0)
            fe = float(kw.get("market_fee_exponent") or 1.0)
            sh = nu / px
            fee_u = sh * fr * ((px * (1.0 - px)) ** fe) if fr > 0.0 else 0.0
            return types.SimpleNamespace(success=True, size=sh, price=px, notional_usd=nu, fee_usd=fee_u)

        def post_maker_entry_order(self, **kw):
            self.maker_posts.append(kw)
            oid = f"OID_M_{len(self.maker_posts)}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0}
            return {"success": True, "orderID": oid, "price": kw.get("price"), "shares": round(kw.get("notional_usd", 5.0) / kw.get("price", 0.5), 4)}

        def get_order_status(self, oid):
            return dict(self.order_statuses.get(oid, {"status": "LIVE", "matched": 0.0}))

        def cancel_order(self, oid):
            self.canceled.append(oid)
            return {"is_canceled": True, "matched": 0.0}

        def get_token_order_version(self, tok):
            return int(self.order_versions.get(tok, 2))

        def get_order_fill_summary(self, oid, tok=None):
            return self.fill_summaries.get(oid)

        def peek_cached_fee_params(self, cid="", tok=None):
            self.peek_calls.append((cid, tok))
            return self.cached_fees.get(tok) or self.cached_fees.get(cid)

        def get_market_fee_params(self, cid, tok=None):
            self.fee_calls.append((cid, tok))
            return self.live_fees.get(tok) or self.live_fees.get(cid) or (0.07, 1.0)

        def reserve_inventory(self, tok, size, reservation_id=None):
            self.reserved.append((tok, size, reservation_id))

        def _dispatch_funder_calls(self, *a, **kw):
            return "0xtx_nr3"

    ex = _StubEx()
    harv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        live_bankroll=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        _last_known_collateral=bankroll,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        _grad_tourn_hydrated=True,
        _riskless_boxes_cfg=dict(rb_cfg or {}),
    )
    return harv, ex


class TestR1R2GraduatedBridgeAndScenarioWall(unittest.TestCase):
    def test_01_bug1_t5_max_tte_days_expired_and_pregame_buffer(self) -> None:
        now_f = 1_800_000_000.0
        good_bk = {"bids": [{"price": "0.40", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}], "_ws_ts": now_f}
        harv, ex = _mk_stub_harv(
            now_ts=now_f,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": [
                    "T5C_SPORTS_ALT_LINE_CURVE_RV",
                    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                    "T5D_ORNN_ASIAN_AVG_COMPUTE",
                ],
                "graduated_wave1_allowed_barbell_tracks": [],
                "wave2_deferred_barbell_tracks": [],
                "barbell_t5_max_tte_days": 20.0,
                "barbell_max_open_slots": 10,
                "barbell_max_open_nav_pct": 0.45,
                "non_r0_max_per_factor_direction_usd": 0.0,
                "non_r0_max_total_open_exposure_usd": 0.0,
            },
        )
        sigs = [
            # Rejected: T5C > 3.1d
            {"source": "BARBELL", "track_id": "T5C_SPORTS_ALT_LINE_CURVE_RV", "signal_id": "s1", "emitted_ts": now_f, "market_id": "M1", "token_id": "T1", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "game_start_ts": now_f + 3600.0, "end_ts": now_f + 5.0 * 86400.0, "_override_book": good_bk},
            # Rejected: T5C missing game_start_ts
            {"source": "BARBELL", "track_id": "T5C_SPORTS_ALT_LINE_CURVE_RV", "signal_id": "s2", "emitted_ts": now_f, "market_id": "M2", "token_id": "T2", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f + 1.0 * 86400.0, "_override_book": good_bk},
            # Accepted: T5H allow_inplay=True within <= 3.1d
            {"source": "BARBELL", "track_id": "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", "signal_id": "s3", "emitted_ts": now_f, "market_id": "M3", "token_id": "T3", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "allow_inplay": True, "end_ts": now_f + 2.0 * 86400.0, "_override_book": good_bk},
            # Rejected: T5B sports game_start_ts < 120s
            {"source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "signal_id": "s4", "emitted_ts": now_f, "market_id": "M4", "token_id": "T4", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "game_start_ts": now_f + 60.0, "end_ts": now_f + 2.0 * 86400.0, "_override_book": good_bk},
            # Rejected: T5J missing explicit tte_days and end_ts <= 0
            {"source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "s5", "emitted_ts": now_f, "market_id": "M5", "token_id": "T5", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "_override_book": good_bk},
            # Rejected: T5J already expired
            {"source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "s6", "emitted_ts": now_f, "market_id": "M6", "token_id": "T6", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f - 10.0, "_override_book": good_bk},
            # Rejected: T5D exceeds barbell_t5_max_tte_days=20.0
            {"source": "BARBELL", "track_id": "T5D_ORNN_ASIAN_AVG_COMPUTE", "signal_id": "s7", "emitted_ts": now_f, "market_id": "M7", "token_id": "T7", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "tte_days": 25.0, "_override_book": good_bk},
            # Accepted: T5J within 14.5d with explicit end_ts
            {"source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "s8", "emitted_ts": now_f, "market_id": "M8", "token_id": "T8", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f + 10.0 * 86400.0, "_override_book": good_bk},
        ]
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=sigs)
        self.assertEqual(res["open_positions"], 2)
        self.assertEqual(set(harv._grad_tourn_open_positions.keys()), {"M3", "M8"})

    def test_02_bug2_all_maker_tracks_cancel_on_mid_drop_edge_decay_and_side_flip(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_stub_harv(
            now_ts=now_f,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "T3E_LIVE_METAR_WEATHER_LOCK"],
                "graduated_wave1_allowed_barbell_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "T3E_LIVE_METAR_WEATHER_LOCK"],
                "non_r0_max_per_factor_direction_usd": 0.0,
                "non_r0_max_total_open_exposure_usd": 0.0,
            },
        )
        bk_5j = {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.52", "size": "100"}], "tick_size": "0.01", "_ws_ts": now_f}
        bk_3e = {"bids": [{"price": "0.60", "size": "100"}], "asks": [{"price": "0.62", "size": "100"}], "tick_size": "0.01", "_ws_ts": now_f}
        s_5j = {"source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "q5j", "emitted_ts": now_f, "market_id": "M_5J", "token_id": "T_5J", "side": "YES", "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.51, "p_side_model": 0.60, "end_ts": now_f + 86400.0, "_override_book": bk_5j}
        s_3e = {"source": "BARBELL", "track_id": "T3E_LIVE_METAR_WEATHER_LOCK", "signal_id": "q3e", "emitted_ts": now_f, "market_id": "M_3E", "token_id": "T_3E", "side": "YES", "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.61, "p_side_model": 0.70, "end_ts": now_f + 86400.0, "_override_book": bk_3e}
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[s_5j, s_3e])
        self.assertEqual(res["active_quotes"], 2)
        self.assertAlmostEqual(harv._grad_tourn_active_quotes["M_5J"]["cancel_on_mid_drop"], 0.020, places=4)
        self.assertAlmostEqual(harv._grad_tourn_active_quotes["M_5J"]["p_side_model"], 0.60, places=4)

        # 1) M_5J midpoint drops by >= 0.020 (0.51 -> 0.490) -> cancels!
        harv._grad_tourn_active_quotes["M_5J"]["_override_book"] = {
            "bids": [{"price": "0.485", "size": "100"}],
            "asks": [{"price": "0.495", "size": "100"}],
            "_ws_ts": now_f + 5.0,
        }
        # 2) M_3E fresh signal flips side (YES -> NO) with insufficient edge to re-enter -> cancels!
        harv._grad_tourn_active_quotes["M_3E"]["_override_book"] = {
            "bids": [{"price": "0.60", "size": "100"}],
            "asks": [{"price": "0.62", "size": "100"}],
            "_ws_ts": now_f + 5.0,
        }
        s_3e_flip = {
            "source": "BARBELL", "track_id": "T3E_LIVE_METAR_WEATHER_LOCK", "signal_id": "q3e_flip",
            "emitted_ts": now_f + 5.0, "market_id": "M_3E", "token_id": "T_3E_NO", "side": "NO",
            "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.39, "p_side_model": 0.40,
            "end_ts": now_f + 86400.0, "_override_book": {"bids": [{"price": "0.38", "size": "100"}], "asks": [{"price": "0.40", "size": "100"}], "_ws_ts": now_f + 5.0},
        }
        res2 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 5.0, signals_override=[s_3e_flip])
        self.assertEqual(res2["active_quotes"], 0)
        self.assertEqual(len(ex.canceled), 2)

        # 3) Edge decay cancellation on general maker track
        harv._grad_tourn_active_quotes["M_DECAY"] = {
            "order_id": "OID_DECAY", "market_id": "M_DECAY", "source": "BARBELL",
            "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "live_sleeve": "BARBELL_T5J_BEHAV_MAKER",
            "side": "YES", "token_id": "T_DECAY", "limit_px": 0.55, "shares": 10.0, "notional_usd": 5.5,
            "cancel_on_mid_drop": 0.020, "quoted_ts": now_f, "quote_ttl_sec": 3600.0,
        }
        ex.order_statuses["OID_DECAY"] = {"status": "LIVE", "matched": 0.0}
        s_decay = {
            "source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "qdec2",
            "emitted_ts": now_f + 10.0, "market_id": "M_DECAY", "token_id": "T_DECAY", "side": "YES",
            "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.55, "p_side_model": 0.555,
            "end_ts": now_f + 86400.0, "_override_book": {"bids": [{"price": "0.54", "size": "100"}], "asks": [{"price": "0.56", "size": "100"}], "_ws_ts": now_f + 10.0},
        }
        res3 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 10.0, signals_override=[s_decay])
        self.assertEqual(res3["active_quotes"], 0)
        self.assertIn("OID_DECAY", ex.canceled)

    def test_03_scenario_wall_and_bug3_cross_track_macro_beta_dedup_and_r0_exemption(self) -> None:
        now_f = 1_800_000_000.0
        # 1) Macro attribution normalization
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will Bitcoin close above $100,000?", "side": "YES"}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will Bitcoin close above $100,000?", "side": "NO"}), ("CRYPTO_BETA", "DOWN"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will SOL dip to $100?", "side": "NO"}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will Gold (XAU) reach $3,000?", "side": "YES"}), ("METAL_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will NVDA close above $150?", "side": "NO"}), ("EQUITY_BETA", "DOWN"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will the Fed cut rates in December?", "side": "YES"}), ("RATES_MACRO", "DOWN"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"question": "Will the Fed cut rates in December?", "side": "NO"}), ("RATES_MACRO", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"track_id": "T3E_LIVE_METAR_WEATHER_LOCK", "question": "KNYC high temp >= 50F?", "side": "YES"}), ("WEATHER:KNYC", "YES"))
        self.assertEqual(resolve_non_r0_macro_factor_direction({"sleeve": "SP2_NBA_ENDGAME_LOCK", "event_id": "EV_NBA_1", "side": "YES"}), ("SPORTS:NBA:EV_NBA_1", "YES"))

        # 2) Cross-track Scenario Wall in graduated executor + deduplication + R0 exemption
        rb_wall = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "T2E_EQUITY_COMMODITY_IV_NO", "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"],
            "graduated_wave1_allowed_barbell_tracks": [],
            "wave2_deferred_barbell_tracks": [],
            "barbell_canary_max_nav_pct": 0.030,
            "barbell_max_open_nav_pct": 0.25,
            "barbell_max_open_slots": 8,
            "non_r0_max_per_factor_direction_usd": 6.00,
            "non_r0_max_per_factor_direction_nav_pct": 0.030,
            "non_r0_max_total_open_exposure_usd": 30.00,
            "non_r0_max_total_open_exposure_nav_pct": 0.150,
            "non_r0_max_per_macro_factor_usd": 0.0,
            "barbell_t5_max_tte_days": 7.5,
            "barbell_crypto_convex_max_tte_days": 7.5,
        }
        harv, ex = _mk_stub_harv(now_ts=now_f, bankroll=200.0, rb_cfg=rb_wall)
        # Existing mirrored T4C BTC UP position ($4.00) in BOTH active_positions and _grad_tourn_open_positions -> must count ONCE ($4.00)!
        pos_rec = {
            "slot_id": "GTRN_M_BTC_1", "market_id": "M_BTC_1", "event_id": "EV_BTC_1",
            "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_IV_SKEW",
            "question": "Will BTC close above $100k?", "side": "YES",
            "cost_usd": 4.00, "notional_usd": 4.00, "remaining_cost_basis": 4.00,
            "box_type": "GRADUATED_TOURNAMENT",
        }
        harv._grad_tourn_open_positions = {"M_BTC_1": dict(pos_rec)}
        harv.active_positions = {"GTRN_M_BTC_1": dict(pos_rec)}

        # Incoming $2.00 CRYPTO_BETA:UP passes ($4 + $2 = $6 <= $6) because mirrored pos was NOT double-counted!
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv, rb_wall, sleeve="BARBELL_T5G_BARRIER_REFL",
                candidate_box={"question": "Will ETH reach $4500?", "side": "YES"},
                candidate_notional_usd=2.00,
            )
        )
        # Incoming $3.50 T5G ETH UP on DIFFERENT event_id exceeds $6.00 CRYPTO_BETA:UP ($4 + $3.50 = $7.50 > $6.00) -> BLOCKED!
        good_bk = {"bids": [{"price": "0.40", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}], "_ws_ts": now_f}
        s_eth_up = {
            "source": "BARBELL", "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "signal_id": "s_eth_up",
            "emitted_ts": now_f, "market_id": "M_ETH_UP", "event_id": "EV_ETH_2", "token_id": "T_ETH_UP",
            "question": "Will ETH reach $4500?", "side": "YES", "p_side_model": 0.70,
            "execution_mode": "TAKER", "suggested_notional_usd": 3.50, "end_ts": now_f + 3.0 * 86400.0, "_override_book": good_bk,
        }
        # Opposite direction CRYPTO_BETA:DOWN ($5.00) MUST pass (no unrequested 2x cross-direction cap!)
        s_eth_dn = {
            "source": "BARBELL", "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "signal_id": "s_eth_dn",
            "emitted_ts": now_f, "market_id": "M_ETH_DN", "event_id": "EV_ETH_3", "token_id": "T_ETH_DN",
            "question": "Will ETH reach $4500?", "side": "NO", "p_side_model": 0.70,
            "execution_mode": "TAKER", "suggested_notional_usd": 5.00, "end_ts": now_f + 3.0 * 86400.0, "_override_book": good_bk,
        }
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[s_eth_up, s_eth_dn])
        self.assertIn("SCENARIO_WALL_REJECTED", [a.get("action") for a in res["actions"]])
        self.assertNotIn("M_ETH_UP", harv._grad_tourn_open_positions)
        self.assertIn("M_ETH_DN", harv._grad_tourn_open_positions)
        self.assertEqual(harv._grad_tourn_open_positions["M_ETH_DN"]["macro_factor"], "CRYPTO_BETA")
        self.assertEqual(harv._grad_tourn_open_positions["M_ETH_DN"]["macro_direction"], "DOWN")

        # 3) Total $30.00 non-R0 cap blocks new non-R0 while Pure-R0 (BOND1, S2_NEGRISK_PRESPLIT_YES) remains EXEMPT!
        harv.active_positions["LP2A_1"] = {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "event_id": "EV_LP", "side": "YES", "remaining_cost_basis": 22.0}
        # $4 + $5 + $22 = $31 >= $30 -> blocks even uncorrelated $2.00 EQUITY_BETA!
        veto_tot = evaluate_r1_and_faml_daily_loss_breaker(
            harv, rb_wall, sleeve="B2_BARRIER_NO_LOCK", include_open_risk=True,
            candidate_notional_usd=2.0, barrier_asset="NVDA", barrier_direction="UP", now_ts=now_f,
        )
        self.assertIsNotNone(veto_tot)
        self.assertIn("SCENARIO_WALL_TOTAL_NON_R0_CAP", str(veto_tot))
        # include_open_risk=False (resting quote supervision) does NOT trip Scenario Wall
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                harv, rb_wall, sleeve="B2_BARRIER_NO_LOCK", include_open_risk=False,
                candidate_notional_usd=2.0, barrier_asset="NVDA", barrier_direction="UP", now_ts=now_f,
            )
        )
        # Pure-R0 sleeves are strictly exempt
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv, rb_wall, sleeve="BOND1_UMA_RESOLUTION_CARRY",
                candidate_box={"market_id": "M_B1", "side": "YES"}, candidate_notional_usd=50.0,
            )
        )
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv, rb_wall, sleeve="S2_NEGRISK_PRESPLIT_YES",
                candidate_box={"market_id": "M_S2", "side": "YES"}, candidate_notional_usd=15.0,
            )
        )

    def test_04_bug4_fee_reverify_canonical_maker_fields_and_fast_fail_autopause(self) -> None:
        now_f = 1_800_000_000.0
        # A) Dry-run MUST NOT call get_market_fee_params (avoids 0.07 fallback trap)
        harv_dry, ex_dry = _mk_stub_harv(
            now_ts=now_f, dry_run=True,
            rb_cfg={"enable_barbell_graduated_live": True, "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"], "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR"], "wave2_deferred_barbell_tracks": [], "non_r0_max_per_factor_direction_usd": 0.0, "non_r0_max_total_open_exposure_usd": 0.0},
        )
        sig_fee0 = {
            "source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "signal_id": "s_dry_fee",
            "emitted_ts": now_f, "market_id": "M_DRY_FEE", "condition_id": "0xcdry", "token_id": "T_DRY",
            "side": "YES", "p_side_model": 0.62, "fee_rate": 0.0, "fees_enabled": False,
            "execution_mode": "TAKER", "game_start_ts": now_f + 3600.0, "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.58", "size": "100"}], "asks": [{"price": "0.60", "size": "100"}], "_ws_ts": now_f},
        }
        res_dry = step_v14_graduated_tournament_orchestrator(harv_dry, now_ts=now_f, signals_override=[sig_fee0])
        self.assertEqual(res_dry["open_positions"], 1)
        self.assertEqual(ex_dry.fee_calls, [])
        self.assertEqual(len(ex_dry.peek_calls), 1)

        # B) Live mode: queries get_market_fee_params(cid, tok) (2 args), overrides fees_enabled=False, rejects edge-eroded taker
        harv_lv, ex_lv = _mk_stub_harv(
            now_ts=now_f, dry_run=False,
            rb_cfg={"enable_barbell_graduated_live": True, "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"], "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR"], "wave2_deferred_barbell_tracks": [], "non_r0_max_per_factor_direction_usd": 0.0, "non_r0_max_total_open_exposure_usd": 0.0},
        )
        harv_lv.save_state = lambda: None
        ex_lv.live_fees["T_DRY"] = (0.05, 1.0)  # 5% * 0.6*0.4 = 0.012 fee/sh -> eff_ask = 0.612 -> edge = 0.008 < 0.012 -> REJECTED!
        res_lv_rej = step_v14_graduated_tournament_orchestrator(harv_lv, now_ts=now_f, signals_override=[sig_fee0])
        self.assertEqual(res_lv_rej["open_positions"], 0)
        self.assertEqual(ex_lv.fee_calls, [("0xcdry", "T_DRY")])

        # C) Canonical maker fee fields on BOTH MAKER_FILLED and MAKER_RACE_FILLED
        ex_dry.order_versions["T_MF"] = 3
        ex_dry.order_versions["T_MRF"] = 2
        harv_dry._grad_tourn_active_quotes = {
            "M_MF": {
                "order_id": "OID_MF", "market_id": "M_MF", "condition_id": "0xcmf", "event_id": "EV_MF",
                "source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                "side": "YES", "token_id": "T_MF", "neg_risk": False, "limit_px": 0.55, "shares": 10.0,
                "notional_usd": 5.5, "end_ts": now_f + 7200.0, "quoted_ts": now_f, "quote_ttl_sec": 300.0,
            },
            "M_MRF": {
                "order_id": "OID_MRF", "market_id": "M_MRF", "condition_id": "0xcmrf", "event_id": "EV_MRF",
                "source": "BARBELL", "track_id": "T2B_SPORTS_SHARP_ANCHOR", "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                "side": "NO", "token_id": "T_MRF", "neg_risk": True, "limit_px": 0.45, "shares": 10.0,
                "notional_usd": 4.5, "end_ts": now_f + 7200.0, "quoted_ts": now_f - 400.0, "quote_ttl_sec": 300.0,  # expired -> race fill path
            },
        }
        ex_dry.order_statuses["OID_MF"] = {"status": "MATCHED", "matched": 10.0}
        ex_dry.order_statuses["OID_MRF"] = {"status": "LIVE", "matched": 0.0}
        ex_dry.cancel_order = lambda oid: {"is_canceled": True, "matched": 3.0 if oid == "OID_MRF" else 0.0}
        step_v14_graduated_tournament_orchestrator(harv_dry, now_ts=now_f + 1.0, signals_override=[])
        for mk in ("M_MF", "M_MRF"):
            pos_m = harv_dry._grad_tourn_open_positions[mk]
            for req_k in ("raw_notional_usd", "notional_usd", "fee_usd", "entry_fee_cash_usd", "entry_fee_asset", "order_version", "token_id", "condition_id", "neg_risk", "end_ts"):
                self.assertIn(req_k, pos_m, f"Missing {req_k} on {mk}")
        self.assertEqual(harv_dry._grad_tourn_open_positions["M_MF"]["order_version"], 3)
        self.assertEqual(harv_dry._grad_tourn_open_positions["M_MRF"]["order_version"], 2)

        # D) Per-track fast-fail auto-pause (3 consecutive losses OR -$10 net drawdown) + Phase 2 cancel + Phase 3 block
        harv_ff, ex_ff = _mk_stub_harv(
            now_ts=now_f, dry_run=True,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"],
                "graduated_wave1_allowed_barbell_tracks": ["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"],
                "enable_r1_daily_loss_breaker": False,
                "non_r0_max_per_factor_direction_usd": 0.0,
                "non_r0_max_total_open_exposure_usd": 0.0,
                "graduated_track_fast_fail_max_consecutive_losses": 3,
                "graduated_track_fast_fail_max_drawdown_usd": 10.0,
            },
        )
        harv_ff.closed_positions = [
            {"trade_id": "ff1", "sleeve": "BARBELL_T5J_BEHAV_MAKER", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "entry_ts": now_f - 300.0, "exit_ts": now_f - 250.0, "net_pnl_usd": -2.0, "won": False},
            {"trade_id": "ff2", "sleeve": "BARBELL_T5J_BEHAV_MAKER", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "entry_ts": now_f - 200.0, "exit_ts": now_f - 150.0, "net_pnl_usd": -2.0, "won": False},
            {"trade_id": "ff3", "sleeve": "BARBELL_T5J_BEHAV_MAKER", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "entry_ts": now_f - 100.0, "exit_ts": now_f - 50.0, "net_pnl_usd": -2.0, "won": False},
        ]
        harv_ff._grad_tourn_active_quotes = {
            "M_FF_Q": {
                "order_id": "OID_FF_Q", "market_id": "M_FF_Q", "source": "BARBELL",
                "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "live_sleeve": "BARBELL_T5J_BEHAV_MAKER",
                "side": "YES", "token_id": "T_FF", "limit_px": 0.50, "shares": 10.0, "notional_usd": 5.0,
                "quoted_ts": now_f - 10.0, "quote_ttl_sec": 3600.0,
            }
        }
        ex_ff.order_statuses["OID_FF_Q"] = {"status": "LIVE", "matched": 0.0}
        sig_ff = {
            "source": "BARBELL", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "signal_id": "sig_ff_new",
            "emitted_ts": now_f, "market_id": "M_FF_NEW", "token_id": "T_FF_NEW", "side": "YES",
            "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f + 86400.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.52", "size": "100"}], "_ws_ts": now_f},
        }
        res_ff = step_v14_graduated_tournament_orchestrator(harv_ff, now_ts=now_f, signals_override=[sig_ff])
        self.assertIn("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", harv_ff._grad_tourn_auto_paused_tracks)
        self.assertEqual(res_ff["active_quotes"], 0)
        self.assertIn("OID_FF_Q", ex_ff.canceled)
        self.assertIn("TRACK_FAST_FAIL_AUTO_PAUSED", [a.get("action") for a in res_ff["actions"]])
        self.assertEqual(res_ff["open_positions"], 0)

        # Verify -$10.00 drawdown trigger even with < 3 consecutive losses
        harv_dd, _ = _mk_stub_harv(now_ts=now_f)
        harv_dd.closed_positions = [
            {"trade_id": "dd1", "sleeve": "BARBELL_T4G_ESPORTS_BO3", "track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_ts": now_f - 200.0, "exit_ts": now_f - 100.0, "net_pnl_usd": -10.50, "won": False},
        ]
        p_dd = _evaluate_track_fast_fail_auto_pause(harv_dd, "T4G_ESPORTS_BO3_MATH_RV", "BARBELL_T4G_ESPORTS_BO3", {}, now_ts=now_f)
        self.assertIsNotNone(p_dd)
        self.assertIn("TRACK_FAST_FAIL_DRAWDOWN", p_dd["reason"])

    def test_05_s2_negrisk_presplit_yes_registry_gate_and_live_nr3_execution(self) -> None:
        now_f = 1_800_000_000.0
        self.assertIn("S2_NEGRISK_PRESPLIT_YES", PURE_R0_CORE_SLEEVES)
        self.assertIn("S2_NEGRISK_PRESPLIT_YES", NEAR_R0_PRESPLIT_SLEEVES)
        self.assertTrue(is_pure_r0_sleeve("S2_NEGRISK_PRESPLIT_YES"))
        self.assertEqual(classify_sleeve_regime("S2_NEGRISK_PRESPLIT_YES"), "R0_PURE")
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)

        def _mk_s2_sig(bid_each: float = 0.35, ask_each: float = 0.36):
            legs = []
            for idx in range(3):
                legs.append({
                    "market_id": f"M_NR_{idx}",
                    "condition_id": f"0x{'1' * 63}{idx}",
                    "question_index": idx,
                    "token_id": f"TOK_NR_Y_{idx}",
                    "neg_risk": True,
                    "best_bid": bid_each,
                    "best_ask": ask_each,
                    "target_sell_px": ask_each,
                    "_override_book": {
                        "bids": [{"price": str(bid_each), "size": "100"}],
                        "asks": [{"price": str(ask_each), "size": "100"}],
                        "_ws_ts": now_f,
                    },
                })
            return {
                "source": "BARBELL",
                "track_id": "S2_NEGRISK_PRESPLIT_YES",
                "signal_id": f"BB_S2_EV1_{bid_each}_{ask_each}",
                "emitted_ts": now_f,
                "ttl_sec": 120.0,
                "event_id": "EV_NR_1",
                "neg_risk": True,
                "neg_risk_augmented": False,
                "neg_risk_market_id": "0x" + "ab" * 32,
                "n_outcomes": 3,
                "ask_sum": round(3 * ask_each, 4),
                "bid_sum": round(3 * bid_each, 4),
                "execution_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                "legs": legs,
            }

        # 1) Executes in Phase 1 even when enable_barbell_graduated_live == False!
        harv_ok, ex_ok = _mk_stub_harv(
            now_ts=now_f, dry_run=True, bankroll=100.0,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_directional_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        harv_ok.enforce_pure_riskless_mode = True
        harv_ok.save_state = lambda: None
        res_s2 = step_v14_graduated_tournament_orchestrator(harv_ok, now_ts=now_f, signals_override=[_mk_s2_sig(0.35, 0.36)])
        self.assertFalse(res_s2["enabled"])
        self.assertTrue(res_s2["s2_presplit_enabled"])
        self.assertEqual([a["action"] for a in res_s2["actions"]], ["S2_PRESPLIT_NR3_COMPLETED"])
        self.assertEqual(len(harv_ok.closed_positions), 1)
        self.assertEqual(harv_ok.closed_positions[0]["sleeve"], "S2_NEGRISK_PRESPLIT_YES")
        self.assertGreater(harv_ok.closed_positions[0]["net_pnl_usd"], 0.0)

        # 2) Rejects insufficient 2.0x intra-tx collateral (< 2.02 * 5 = $10.10)
        harv_low, _ = _mk_stub_harv(
            now_ts=now_f, dry_run=True, bankroll=9.0,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        res_low = step_v14_graduated_tournament_orchestrator(harv_low, now_ts=now_f, signals_override=[_mk_s2_sig(0.35, 0.36)])
        self.assertEqual(res_low["actions"], [])

        # 3) Rejects bid_sum < 1.015 (e.g. 3 * 0.33 = 0.99)
        res_low_bid = step_v14_graduated_tournament_orchestrator(harv_ok, now_ts=now_f, signals_override=[_mk_s2_sig(0.33, 0.36)])
        self.assertEqual(res_low_bid["actions"], [])

        # 4) Partial leg_fills -> registers held YES legs in active_positions WITHOUT bogus reserve_inventory lock (PCL-069 P0-2)!
        harv_part, ex_part = _mk_stub_harv(
            now_ts=now_f, dry_run=False, bankroll=100.0,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        harv_part.save_state = lambda: None
        ex_part.execute_nr3_synthetic_all_yes_overround = lambda **kw: {
            "success": True,
            "convert_executed": False,
            "shares": kw["shares"],
            "spent_usd": kw["shares"],
            "leg_fills": [
                {"token_id": "TOK_NR_Y_2", "market_id": "M_NR_2", "condition_id": f"0x{'1'*63}2", "label": "YES_2", "matched_shares": 5.0, "price": 0.3333}
            ],
        }
        res_part = step_v14_graduated_tournament_orchestrator(harv_part, now_ts=now_f, signals_override=[_mk_s2_sig(0.35, 0.36)])
        self.assertEqual([a["action"] for a in res_part["actions"]], ["S2_PRESPLIT_NR3_PARTIAL_HELD"])
        self.assertIn("M_NR_2", harv_part._grad_tourn_open_positions)
        self.assertEqual(len(ex_part.reserved), 0)

    def test_06_wave1_wave2_deferral_p3_guard_scaling_and_permission_gate(self) -> None:
        import copy
        now_f = 1_800_000_000.0
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        expected_active_24 = {
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "T3E_LIVE_METAR_WEATHER_LOCK",
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
            "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
            "R0_06_UP_BARRIER_MONOTONICITY_BOX",
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
            "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
            "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
            "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
            "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
            "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
        }
        expected_v11_tracks = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
        expected_deferred_8 = {
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "T2E_EQUITY_COMMODITY_IV_NO",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T2B_SPORTS_SHARP_ANCHOR",
            "T4I_CLOSING_HOUR_DRIFT",
        }
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertEqual(rb["barbell_graduated_tracks"], expected_v11_tracks)
        self.assertEqual(rb["graduated_wave1_allowed_barbell_tracks"], expected_v11_tracks)
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb.get("barbell_track_nav_pct_overrides") or {})
        self.assertTrue(rb["barbell_t4b_maker_only_live"])
        self.assertTrue(rb["barbell_enforce_maker_only_bucket2"])
        self.assertEqual(set(rb["wave2_deferred_barbell_tracks"]), expected_deferred_8)
        self.assertTrue(rb["enable_graduated_early_tp_recycling"])
        self.assertAlmostEqual(rb["barbell_max_open_nav_pct"], 0.45, places=3)
        self.assertEqual(rb["barbell_max_open_slots"], 12)  # PCL-153
        self.assertEqual(rb["barbell_max_resting_quotes"], 10)  # PCL-153
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)  # PCL-157
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_usd"], 500.0, places=2)  # PCL-157
        self.assertAlmostEqual(rb["barbell_crypto_convex_max_tte_days"], 2.0, places=2)  # PCL-179 (aligned with POL-28 48h)
        self.assertAlmostEqual(rb["barbell_t5_max_tte_days"], 2.0, places=2)  # PCL-127 (was 7.5)
        self.assertAlmostEqual(rb["barbell_t2c_max_tte_days"], 3.5, places=2)  # PCL-161 (was 2.0 in PCL-127)
        self.assertFalse(rb["enable_directional_graduated_live"])
        self.assertEqual(rb["directional_graduated_sleeves"], [])
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_s2_negrisk_presplit_yes_live"])  # PCL-072: paused live after CA Osasuna non-atomic mint delay
        self.assertEqual(rb["graduated_unpromoted_directional_sleeves"], ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"])

        # PermissionGate passes cleanly
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected config: {vio_env}")

        # Live executor blocks Wave 2 tracks & P3 even if manually forced into graduated lists under Wave 1/2 config
        harv_blk, _ = _mk_stub_harv(
            now_ts=now_f, dry_run=True,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR", "T4G_ESPORTS_BO3_MATH_RV"],
                "wave2_deferred_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "enable_directional_graduated_live": True,
                "directional_graduated_sleeves": ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"],
            },
        )
        good_bk = {"bids": [{"price": "0.50", "size": "200"}], "asks": [{"price": "0.52", "size": "200"}], "_ws_ts": now_f}
        res_blk = step_v14_graduated_tournament_orchestrator(
            harv_blk,
            now_ts=now_f,
            signals_override=[
                {"source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV", "signal_id": "blk_4b", "emitted_ts": now_f, "market_id": "M_4B", "token_id": "T_4B", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f + 3 * 86400.0, "_override_book": good_bk},
                {"source": "DIRECTIONAL", "track_id": "P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", "signal_id": "blk_p3", "emitted_ts": now_f, "market_id": "M_P3", "token_id": "T_P3", "side": "YES", "p_side_model": 0.70, "execution_mode": "TAKER", "end_ts": now_f + 3 * 86400.0, "_override_book": good_bk},
            ],
        )
        self.assertEqual(res_blk["open_positions"], 0)

        # Auto-graduator enforces Wave 1 allowlist, Wave 2 deferral, P3 unpromoted guard, and 3% -> 5% -> 7% scaling
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = root / "shadow_rewards_lab"
            prod_dir = root / "polymarket"
            bb_dir = root / "barbell_shadow_arena"
            da_dir = root / "directional_alpha"
            for d in (lab_dir, prod_dir, bb_dir, da_dir):
                d.mkdir(parents=True)
            wave_cfg = copy.deepcopy(disk_cfg)
            wave_cfg["riskless_boxes"]["single_leg_post_clinch_only_mode"] = False
            wave_cfg["riskless_boxes"]["enable_barbell_graduated_live"] = False
            wave_cfg["riskless_boxes"]["barbell_graduated_tracks"] = []
            wave_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"] = [
                "T2B_SPORTS_SHARP_ANCHOR", "T4G_ESPORTS_BO3_MATH_RV",
                "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "T3E_LIVE_METAR_WEATHER_LOCK",
            ]
            wave_cfg["riskless_boxes"]["wave2_deferred_barbell_tracks"] = [
                "T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "T2E_EQUITY_COMMODITY_IV_NO",
            ]
            cfg_p = root / "strategy.json"
            cfg_p.write_text(json.dumps(wave_cfg, indent=2), encoding="utf-8")

            def _mk_clusters(n: int, pfx: str):
                out = []
                for i in range(n):
                    win = (i % 4) != 0
                    pnl = 4.0 if win else -2.5
                    out.append({
                        "cluster_id": f"{pfx}:{i}", "market_id": f"M_{pfx}_{i}",
                        "outcome": 1.0 if win else 0.0, "p_model": 0.80 if win else 0.58,
                        "entry_px": 0.62 if win else 0.56, "realized_pnl_usd": pnl, "realized_pnl_15x_usd": pnl - 0.1,
                    })
                return out

            bb_p = bb_dir / "barbell_shadow_state.json"
            bb_p.write_text(json.dumps({
                "schema": "dominus_barbell_shadow_v1",
                "started_ts": now_f - 30 * 86400.0,
                "updated_ts": now_f - 10.0,
                "nav_usd": 1000.0,
                "tracks": {
                    "T2B_SPORTS_SHARP_ANCHOR": {"open_positions": {}, "resting_quotes": {}, "closed_trades": _mk_clusters(26, "SPORT:NBA")},
                    "T4B_STRIKE_LADDER_CONVEXITY_RV": {"open_positions": {}, "resting_quotes": {}, "closed_trades": _mk_clusters(22, "LADDER:BTC")},
                },
            }), encoding="utf-8")
            db_p = da_dir / "shadow_research.sqlite3"
            from datetime import datetime, timezone
            (da_dir / "directional_shadow_status.json").write_text(
                json.dumps({"updated_at_utc": datetime.fromtimestamp(now_f - 10.0, tz=timezone.utc).isoformat()}),
                encoding="utf-8",
            )
            conn = sqlite3.connect(str(db_p))
            conn.execute("CREATE TABLE shadow_runs (run_id TEXT, started_at_utc TEXT)")
            conn.execute("CREATE TABLE shadow_positions (strategy_id TEXT, market_id TEXT, status TEXT, opened_at_utc TEXT, closed_at_utc TEXT, entry_cost_with_fees_usd REAL, realized_net_pnl_usd REAL, unrealized_mtb_pnl_usd REAL)")
            conn.execute("INSERT INTO shadow_runs VALUES ('R1', '2026-11-01T00:00:00+00:00')")
            for i in range(26):
                win = (i % 4) != 0
                conn.execute("INSERT INTO shadow_positions VALUES (?, ?, ?, '2026-11-01T00:00:00+00:00', '2026-11-02T00:00:00+00:00', 10.0, ?, 0.0)", ("P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", f"MP3_{i}", "SETTLED_WIN" if win else "SETTLED_LOSS", 3.5 if win else -2.0))
            conn.commit()
            conn.close()
            (prod_dir / "live_harvester_state.json").write_text(json.dumps({"live_bankroll": 200.0, "reconciled_nav_usd": 200.0, "risk_halt": False, "closed_positions": []}), encoding="utf-8")

            res_g1 = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_p,
                master_stop_paths=(), barbell_state_path=bb_p, directional_db_path=db_p,
                apply=True, now_ts=now_f,
            )
            # Only T2B (Wave 1) promotes; T4B (Wave 2 deferred) and P3 (unpromoted) are skipped!
            self.assertIn("T2B_SPORTS_SHARP_ANCHOR", res_g1["domains_state"]["barbell_tracks"])
            self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", res_g1["domains_state"]["barbell_tracks"])
            self.assertNotIn("P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD", res_g1["domains_state"].get("directional_sleeves") or {})
            g1_actions = [a.get("action") for a in res_g1["actions"]]
            self.assertIn("SKIPPED_WAVE2_DEFERRED", g1_actions)
            self.assertIn("SKIPPED_UNPROMOTED_DIRECTIONAL_SLEEVE", g1_actions)

            # Scale 3% -> 5% after 7d + 10 trades @ PF >= 1.35, then 5% -> 7% after another 7d + 10 trades @ PF >= 1.35
            t_5 = now_f + 170.0 * 3600.0
            trades_stage1 = [
                {"trade_id": f"S1_{i}", "sleeve": "BARBELL_T2B_SPORTS_SHARP", "entry_ts": now_f + 100.0 * (i + 1), "net_pnl_usd": 1.60 if i % 4 else -1.00}
                for i in range(10)
            ]
            (prod_dir / "live_harvester_state.json").write_text(json.dumps({"live_bankroll": 210.0, "reconciled_nav_usd": 210.0, "risk_halt": False, "closed_positions": trades_stage1}), encoding="utf-8")
            res_g2 = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_p,
                master_stop_paths=(), barbell_state_path=bb_p, directional_db_path=db_p,
                apply=True, now_ts=t_5,
            )
            self.assertEqual(res_g2["domains_state"]["barbell_tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["status"], "GRADUATED")
            ov_5 = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(ov_5["set_deltas"]["riskless_boxes.barbell_track_nav_pct_overrides"]["T2B_SPORTS_SHARP_ANCHOR"], 0.050, places=3)

            t_7 = t_5 + 170.0 * 3600.0
            trades_stage2 = trades_stage1 + [
                {"trade_id": f"S2_{i}", "sleeve": "BARBELL_T2B_SPORTS_SHARP", "entry_ts": t_5 + 100.0 * (i + 1), "net_pnl_usd": 1.60 if i % 4 else -1.00}
                for i in range(10)
            ]
            (prod_dir / "live_harvester_state.json").write_text(json.dumps({"live_bankroll": 225.0, "reconciled_nav_usd": 225.0, "risk_halt": False, "closed_positions": trades_stage2}), encoding="utf-8")
            res_g3 = run_auto_graduation_cycle(
                lab_dir=lab_dir, prod_data_dir=prod_dir, strategy_config_path=cfg_p,
                master_stop_paths=(), barbell_state_path=bb_p, directional_db_path=db_p,
                apply=True, now_ts=t_7,
            )
            ov_7 = json.loads((prod_dir / "auto_grad_config_overlay.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(ov_7["set_deltas"]["riskless_boxes.barbell_track_nav_pct_overrides"]["T2B_SPORTS_SHARP_ANCHOR"], 0.070, places=3)
            self.assertIn("CANARY_SCALED_7PCT", [a.get("action") for a in res_g3["actions"]])

    def test_07_gate2_archive_state_file_exact_dd_and_s2_nr3_validation(self) -> None:
        import tempfile
        now_f = 1_800_000_000.0

        # 1. Exact -$10.00 fast-fail boundary + state_file (not state_path) archive fallback
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_file = td_p / "live_harvester_state.json"
            arch_file = td_p / "closed_positions_archive.jsonl"
            arch_file.write_text(
                "\n".join([
                    json.dumps({"trade_id": "a1", "sleeve": "BARBELL_T5J_BEHAV_MAKER", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "entry_ts": now_f - 300.0, "exit_ts": now_f - 250.0, "net_pnl_usd": -4.00, "won": False}),
                    json.dumps({"trade_id": "a2", "sleeve": "BARBELL_T5J_BEHAV_MAKER", "track_id": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "entry_ts": now_f - 200.0, "exit_ts": now_f - 150.0, "net_pnl_usd": -6.00, "won": False}),
                ]) + "\n",
                encoding="utf-8",
            )
            harv_sf, _ = _mk_stub_harv(now_ts=now_f)
            if hasattr(harv_sf, "state_path"):
                delattr(harv_sf, "state_path")
            harv_sf.state_file = st_file
            harv_sf.closed_positions = []
            p_exact = _evaluate_track_fast_fail_auto_pause(
                harv_sf, "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "BARBELL_T5J_BEHAV_MAKER", {}, now_ts=now_f
            )
            self.assertIsNotNone(p_exact)
            self.assertIn("TRACK_FAST_FAIL_DRAWDOWN", p_exact["reason"])
            self.assertAlmostEqual(p_exact["net_pnl_usd"], -10.0, places=6)

        harv_ok_dd, _ = _mk_stub_harv(now_ts=now_f)
        harv_ok_dd.closed_positions = [
            {"trade_id": "dd99", "sleeve": "BARBELL_T4G_ESPORTS_BO3", "track_id": "T4G_ESPORTS_BO3_MATH_RV", "entry_ts": now_f - 200.0, "exit_ts": now_f - 100.0, "net_pnl_usd": -9.99, "won": False},
        ]
        self.assertIsNone(
            _evaluate_track_fast_fail_auto_pause(harv_ok_dd, "T4G_ESPORTS_BO3_MATH_RV", "BARBELL_T4G_ESPORTS_BO3", {}, now_ts=now_f)
        )

        # 2. S2_NEGRISK_PRESPLIT_YES duplicate q_idx=[0, 0, 1] deduplicates cleanly and malformed hex skips safely
        def _mk_dup_q_sig(nrm_id: str, sig_id: str):
            q_indices = [0, 0, 1]
            legs = []
            for idx, qi in enumerate(q_indices):
                legs.append({
                    "market_id": f"M_DQ_{idx}",
                    "condition_id": f"0x{'2' * 63}{idx}",
                    "question_index": qi,
                    "token_id": f"TOK_DQ_{idx}",
                    "neg_risk": True,
                    "best_bid": 0.35,
                    "best_ask": 0.36,
                    "target_sell_px": 0.36,
                    "_override_book": {
                        "bids": [{"price": "0.35", "size": "100"}],
                        "asks": [{"price": "0.36", "size": "100"}],
                        "_ws_ts": now_f,
                    },
                })
            return {
                "source": "BARBELL",
                "track_id": "S2_NEGRISK_PRESPLIT_YES",
                "signal_id": sig_id,
                "emitted_ts": now_f,
                "ttl_sec": 120.0,
                "event_id": "EV_DQ_1",
                "neg_risk": True,
                "neg_risk_augmented": False,
                "neg_risk_market_id": nrm_id,
                "n_outcomes": 3,
                "ask_sum": 1.08,
                "bid_sum": 1.05,
                "execution_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                "legs": legs,
            }

        harv_dq, _ = _mk_stub_harv(
            now_ts=now_f, dry_run=True, bankroll=100.0,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        harv_dq.save_state = lambda: None
        seen_nr3_calls = []
        from src.polymarket_research.riskless_machine_gun_engine import (
            execute_nr3_synthetic_all_yes_overround as _real_nr3_exec,
        )

        def _cap_nr3(**kw):
            seen_nr3_calls.append(dict(kw))
            return _real_nr3_exec(harv_dq.executor, **kw)

        harv_dq.executor.execute_nr3_synthetic_all_yes_overround = _cap_nr3

        res_dq = step_v14_graduated_tournament_orchestrator(
            harv_dq, now_ts=now_f, signals_override=[_mk_dup_q_sig("0x" + "cd" * 32, "SIG_DUP_Q_OK")]
        )
        self.assertEqual([a["action"] for a in res_dq["actions"]], ["S2_PRESPLIT_NR3_COMPLETED"])
        self.assertEqual(len(seen_nr3_calls), 1)
        self.assertNotEqual(seen_nr3_calls[0]["split_q_idx_0"], seen_nr3_calls[0]["split_q_idx_1"])
        self.assertEqual({seen_nr3_calls[0]["split_q_idx_0"], seen_nr3_calls[0]["split_q_idx_1"]}, {0, 1})

        # Malformed neg_risk_market_id must NOT crash step_v14_graduated_tournament_orchestrator
        res_bad = step_v14_graduated_tournament_orchestrator(
            harv_dq, now_ts=now_f, signals_override=[_mk_dup_q_sig("NOT_HEX_XYZ", "SIG_BAD_HEX")]
        )
        self.assertEqual(res_bad["actions"], [])
        self.assertIn("SIG_BAD_HEX", harv_dq._grad_tourn_seen_signal_ids)


if __name__ == "__main__":
    unittest.main()
