"""
PCL-087 Unit & Regression Tests: Pre-Pause Legacy Barbell Settlement Breaker Isolation.

Verifies (`PLUMBING_0_PARAM`, zero threshold loosening):
1. Prior-day pre-pause `T5B` forecast-weather settlements (entered `< PCL074_T5B_WEATHER_PAUSE_TS`
   while `enable_barbell_t5b_weather_live=False`) do not trip the shared `GRAD_TOURN` UTC daily
   loss breaker on subsequent UTC days (symmetric for wins & losses).
2. Prior-day pre-pause de-graduated `T4B` open near-zero MTM and settlements (`< 1796578900.0`,
   absent from `barbell_graduated_tracks`) do not halt unrelated active Barbell sleeves (`T5B`/`T4G`/`T4C`),
   while still counting against `T4B` itself if queried directly.
3. Same-UTC-day pre-pause weather near-zero MTM (`entry_day == today_utc`) STILL counts against
   that day's daily loss breaker (no same-day escape hatch).
4. Post-pause regression `T5B` weather entries (`entry_ts >= PCL074_T5B_WEATHER_PAUSE_TS`), re-enabled
   weather (`enable_barbell_t5b_weather_live=True`), `T3E` deterministic METAR locks, and active
   non-weather `T5B` losses ALL still count 100% strictly in both daily breaker and `fast_fail`.
5. `_evaluate_track_fast_fail_auto_pause` isolates `T5B` non-weather streaks from pre-pause disabled
   weather carryover records (reproducing the `2026-12-07T07:18:46Z` incident).
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import tests  # noqa: F401, E402

from src.polymarket_research.graduated_tournament_live_executor import (
    _evaluate_track_fast_fail_auto_pause,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    DEFAULT_BARBELL_TRACK_PAUSE_TS,
    PCL074_T5B_WEATHER_PAUSE_TS,
    evaluate_r1_and_faml_daily_loss_breaker,
    is_pre_pause_legacy_grad_tourn_record,
)


def _mk_harv(closed=None, active=None, *, equity: float = 182.73):
    return types.SimpleNamespace(
        dry_run=False,
        reconciled_nav_usd=equity,
        total_account_equity=equity,
        _last_known_collateral=148.17,
        live_bankroll=148.17,
        closed_positions=list(closed or []),
        active_positions=dict(active or {}),
        pending_entry_intents={},
    )


def _base_cfg(**overrides):
    cfg = {
        "enable_r1_daily_loss_breaker": True,
        "enable_barbell_t5b_weather_live": False,
        "barbell_graduated_tracks": [
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T3E_LIVE_METAR_WEATHER_LOCK",
        ],
        "graduated_tournament_daily_net_loss_usd": 18.0,
        "graduated_tournament_daily_gross_loss_usd": 28.0,
        "graduated_tournament_max_daily_losses_per_sleeve": 4,
        "graduated_track_fast_fail_max_consecutive_losses": 4,
        "graduated_track_fast_fail_max_drawdown_usd": 15.0,
    }
    cfg.update(overrides)
    return cfg


class TestPCL087LegacyPausedSettlementBreakerIsolation(unittest.TestCase):
    def test_01_prior_day_legacy_weather_and_t4b_do_not_halt_active_barbell(self) -> None:
        now_dec7 = datetime(2026, 12, 7, 12, 10, 0, tzinfo=timezone.utc).timestamp()
        ent_wx = datetime(2026, 12, 6, 9, 28, 0, tzinfo=timezone.utc).timestamp()
        ent_t4b = datetime(2026, 12, 6, 5, 10, 0, tzinfo=timezone.utc).timestamp()
        ent_act = datetime(2026, 12, 7, 0, 15, 0, tzinfo=timezone.utc).timestamp()
        end_dec7 = datetime(2026, 12, 7, 17, 0, 0, tzinfo=timezone.utc).timestamp()

        closed = [
            # Active wins + 2 Timberwolves losses + 1 tiny T4C salvage on Dec 7 (net +$14.77, gross loss $7.27)
            {"trade_id": "W1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Spread: Magic (-2.5)", "entry_ts": ent_act, "exit_ts": ent_act + 3600, "net_pnl_usd": 22.04, "won": True, "status": "CLOSED"},
            {"trade_id": "L1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Spread: Timberwolves (-6.5)", "entry_ts": ent_act, "exit_ts": ent_act + 7200, "net_pnl_usd": -4.70, "won": False, "status": "CLOSED"},
            {"trade_id": "L2", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Spread: Timberwolves (-7.5)", "entry_ts": ent_act, "exit_ts": ent_act + 7400, "net_pnl_usd": -2.55, "won": False, "status": "CLOSED"},
            {"trade_id": "L3", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "strategy_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
             "question": "Will the price of Ethereum be above $1,400?", "entry_ts": ent_act, "exit_ts": ent_act + 8000, "net_pnl_usd": -0.018, "won": False, "status": "CLOSED"},
            # 5 legacy pre-pause T5B weather settlements (-$23.11 total) entered on Dec 6 before PCL-074 pause
            {"trade_id": "WX1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Austin be between 76-77\u00b0F on December 6?",
             "entry_ts": ent_wx, "exit_ts": now_dec7 - 15000, "net_pnl_usd": -1.4816, "won": False, "status": "CLOSED"},
            {"trade_id": "WX2", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Houston be between 76-77\u00b0F on December 6?",
             "entry_ts": ent_wx + 100, "exit_ts": now_dec7 - 15000, "net_pnl_usd": -9.7342, "won": False, "status": "CLOSED"},
            {"trade_id": "WX3", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Houston be between 78-79\u00b0F on December 6?",
             "entry_ts": ent_wx + 200, "exit_ts": now_dec7 - 14900, "net_pnl_usd": -4.5366, "won": False, "status": "CLOSED"},
            {"trade_id": "WX4", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Denver be between 32-33\u00b0F on December 6?",
             "entry_ts": ent_wx + 300, "exit_ts": now_dec7 - 12000, "net_pnl_usd": -4.3245, "won": False, "status": "CLOSED"},
            {"trade_id": "WX5", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Los Angeles be between 68-69\u00b0F on December 6?",
             "entry_ts": ent_wx + 400, "exit_ts": now_dec7 - 9000, "net_pnl_usd": -3.0367, "won": False, "status": "CLOSED"},
        ]
        active = {
            "T4B_LEG": {
                "trade_id": "GTRN_7477735_1796533808",
                "sleeve": "BARBELL_T4B_CONVEXITY_RV",
                "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "shares": 20.0,
                "entry_price": 0.181,
                "best_bid": 0.008,
                "cost_basis_usd": 3.65,
                "entry_ts": ent_t4b,
                "end_ts": end_dec7,
            }
        }
        harv = _mk_harv(closed, active)
        cfg = _base_cfg()

        for slv in ("BARBELL_T5B_KALSHI_MACRO_MKR", "BARBELL_T4G_ESPORTS_BO3", "BARBELL_T4C_DERIBIT_SKEW"):
            self.assertIsNone(
                evaluate_r1_and_faml_daily_loss_breaker(harv, cfg, sleeve=slv, now_ts=now_dec7),
                f"{slv} should be unblocked",
            )

        # Symmetric exclusion: if T5B weather is re-enabled, legacy weather counts and trips breaker!
        cfg_wx_on = _base_cfg(enable_barbell_t5b_weather_live=True)
        veto_on = evaluate_r1_and_faml_daily_loss_breaker(
            harv, cfg_wx_on, sleeve="BARBELL_T4G_ESPORTS_BO3", now_ts=now_dec7
        )
        self.assertIsNotNone(veto_on)
        self.assertIn("GRAD_TOURN_DAILY_GROSS_LOSS_CAP_REACHED", str(veto_on))

    def test_02_t4b_self_query_and_post_pause_regression_still_trip(self) -> None:
        now_dec8 = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        ent_t4b_pre = DEFAULT_BARBELL_TRACK_PAUSE_TS["T4B_STRIKE_LADDER_CONVEXITY_RV"] - 3600.0
        cfg = _base_cfg(graduated_tournament_daily_net_loss_usd=8.0)

        t4b_loss = {
            "trade_id": "T4B_SETTLE",
            "sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "entry_ts": ent_t4b_pre,
            "exit_ts": now_dec8 - 600,
            "net_pnl_usd": -8.43,
            "won": False,
            "status": "CLOSED",
        }
        harv = _mk_harv([t4b_loss])
        # Does NOT block unrelated active T4G
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, cfg, sleeve="BARBELL_T4G_ESPORTS_BO3", now_ts=now_dec8)
        )
        # DOES still block T4B itself (fail-closed self-query)
        self.assertIsNotNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv, cfg, sleeve="BARBELL_T4B_CONVEXITY_RV", now_ts=now_dec8)
        )

        # Post-pause regression T5B weather entry (entry_ts >= PCL074_T5B_WEATHER_PAUSE_TS) MUST trip!
        wx_leak = {
            "trade_id": "WX_LEAK",
            "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "question": "Will the highest temperature in Dallas be 70-71\u00b0F?",
            "entry_ts": PCL074_T5B_WEATHER_PAUSE_TS + 60.0,
            "exit_ts": now_dec8 - 600,
            "net_pnl_usd": -9.00,
            "won": False,
            "status": "CLOSED",
        }
        harv_leak = _mk_harv([wx_leak])
        self.assertIsNotNone(
            evaluate_r1_and_faml_daily_loss_breaker(harv_leak, cfg, sleeve="BARBELL_T4G_ESPORTS_BO3", now_ts=now_dec8)
        )

    def test_03_same_utc_day_entry_and_t3e_metar_still_count(self) -> None:
        cfg = _base_cfg()
        ent_dec6 = datetime(2026, 12, 6, 9, 30, 0, tzinfo=timezone.utc).timestamp()
        rec_wx = {
            "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "question": "Will the highest temperature in Houston be 76-77\u00b0F?",
            "entry_ts": ent_dec6,
        }
        # Same day -> NOT excluded (preserves same-day breaker)
        self.assertFalse(
            is_pre_pause_legacy_grad_tourn_record(
                rec_wx, cfg, require_prior_utc_day_for="2026-12-06", requesting_sleeve="BARBELL_T4G_ESPORTS_BO3"
            )
        )
        # Next day -> excluded
        self.assertTrue(
            is_pre_pause_legacy_grad_tourn_record(
                rec_wx, cfg, require_prior_utc_day_for="2026-12-07", requesting_sleeve="BARBELL_T4G_ESPORTS_BO3"
            )
        )
        # T3E deterministic METAR lock -> NEVER excluded as T5B forecast weather
        rec_t3e = {
            "sleeve": "BARBELL_T3E_METAR_LOCK",
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "question": "Will the highest temperature in Miami be 80\u00b0F?",
            "entry_ts": ent_dec6,
        }
        self.assertFalse(
            is_pre_pause_legacy_grad_tourn_record(
                rec_t3e, cfg, require_prior_utc_day_for="2026-12-07", requesting_sleeve="BARBELL_T3E_METAR_LOCK"
            )
        )

    def test_04_fast_fail_excludes_legacy_t5b_weather_symmetrically_but_catches_active_losses(self) -> None:
        now_dec7 = datetime(2026, 12, 7, 12, 10, 0, tzinfo=timezone.utc).timestamp()
        ent_wx = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc).timestamp()
        ent_act = datetime(2026, 12, 7, 1, 0, 0, tzinfo=timezone.utc).timestamp()
        cfg = _base_cfg()

        closed = [
            # Legacy weather WIN (must also be excluded symmetrically, not padding active net!)
            {"trade_id": "WX_W", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Atlanta be 60\u00b0F?", "entry_ts": ent_wx, "exit_ts": ent_wx + 3600, "net_pnl_usd": 20.0, "won": True, "status": "CLOSED"},
            # 2 active non-weather losses
            {"trade_id": "A_L1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Spread: Timberwolves (-6.5)", "entry_ts": ent_act, "exit_ts": ent_act + 1000, "net_pnl_usd": -4.70, "won": False, "status": "CLOSED"},
            {"trade_id": "A_L2", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Spread: Timberwolves (-7.5)", "entry_ts": ent_act, "exit_ts": ent_act + 1100, "net_pnl_usd": -2.55, "won": False, "status": "CLOSED"},
            # 2 legacy weather losses settling right after (previously caused 4>=4 false auto-pause!)
            {"trade_id": "WX_L1", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Austin be 76-77\u00b0F?", "entry_ts": ent_wx + 100, "exit_ts": ent_act + 5000, "net_pnl_usd": -1.48, "won": False, "status": "CLOSED"},
            {"trade_id": "WX_L2", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Will the highest temperature in Houston be 76-77\u00b0F?", "entry_ts": ent_wx + 200, "exit_ts": ent_act + 5001, "net_pnl_usd": -9.73, "won": False, "status": "CLOSED"},
        ]
        harv = _mk_harv(closed)
        self.assertIsNone(
            _evaluate_track_fast_fail_auto_pause(
                harv, "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "BARBELL_T5B_KALSHI_MACRO_MKR", cfg, now_ts=now_dec7
            )
        )

        # Adding 2 MORE active non-weather losses (total 4 consecutive active losses) DOES pause T5B,
        # AND drawdown ignores the +$20 legacy weather win (-16.25 <= -15.00)!
        harv.closed_positions.extend([
            {"trade_id": "A_L3", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "Dota 2: Team A vs Team B", "entry_ts": ent_act + 100, "exit_ts": ent_act + 6000, "net_pnl_usd": -4.50, "won": False, "status": "CLOSED"},
            {"trade_id": "A_L4", "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "strategy_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
             "question": "CS2: Team C vs Team D", "entry_ts": ent_act + 200, "exit_ts": ent_act + 6100, "net_pnl_usd": -4.50, "won": False, "status": "CLOSED"},
        ])
        res = _evaluate_track_fast_fail_auto_pause(
            harv, "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "BARBELL_T5B_KALSHI_MACRO_MKR", cfg, now_ts=now_dec7
        )
        self.assertIsNotNone(res)
        self.assertIn("TRACK_FAST_FAIL_DRAWDOWN", res["reason"])
        self.assertAlmostEqual(res["net_pnl_usd"], -16.25, places=2)


if __name__ == "__main__":
    unittest.main()
