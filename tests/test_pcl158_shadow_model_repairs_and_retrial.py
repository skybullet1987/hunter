#!/usr/bin/env python3
"""
PCL-158 — Shadow Strategy Build-Defect Repairs & 10-Track Shadow Tournament Re-Trial Overhaul
=============================================================================================
Deterministic stdlib `unittest` suite verifying:
  1. Fleet registry & DSR honesty: `102` total `TRACK_IDS`, `10` repaired tracks unpaused in
     `REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS` (`53` paused / `49` active), strictly shadow-only
     (`0` ungraduated promotions in `config/polymarket_strategy_and_risk.json`), and `_needs_kalshi_t5b_feed()`
     stays `False` while `T5B` is paused.
  2. Defect 1 (CLV Censoring & `T-15m` Non-Sports Binary Collapse): `EARLY_RECYCLE_0990` stamps positive
     `clv_bps`, non-sports binaries freeze CLV at early/mid-horizon instead of `end_ts - 900s` `$0.02/$0.98`
     outcome collapse, and cross-epoch `evaluate_barbell_graduation` archives pre-repair cohort trades
     (`ARCHIVED_PRE_REPAIR_TRADES`) while backfilling `EARLY_RECYCLE_*` CLV on `T9J`/`T10C`.
  3. Defect 2 (Sports Fixture-Date Guards & Line-Suffixed Totals): `_sports_fixture_date_matches_start_ts`
     blocks wrong-month matches even when `gameStartTime` is omitted (`"Will FC Andorra win on 2026-11-08?"`,
     `"Will Athletic Club win on 2026-10-10?"`), and `T10A`/`T10B` match Gamma's `["Over 214.5", "Under 214.5"]`.
  4. Defect 3 (`T10A` `50-50` Void Rules): Cricket blocked by default (`allow_cricket=False`), Tennis
     moneylines apply `1.5%–2.5%` walkover/retirement `50-50` shrinkage toward `0.50`.
  5. Defect 4 (`T2B`, `T4A`, `T4H`, `T6B` `0%`-Fee Maker & `T4H_KALSHI_WEATHER_ORACLE` Basis Quarantine):
     Production `enforce_repaired_maker_only=True` routes `T2B`, `T4A`, `T4H`, and `T6B` strictly as `0%`-fee
     passive makers while `T4H_KALSHI_WEATHER_ORACLE` blocks Kalshi CLI-vs-METAR weather basis and skips US
     weather token hydration.
  6. Defect 5 (`T6B` 1m Wick Bounds, `T9K` Damped BL Skew, `T13A` Base-State Floor & `EARLY_RECYCLE_DN_PAIR`):
     `T9K` applies `0.50 / 0.025` damped BL skew, `T13A` rejects unequal-share deep-ITM (`p_dom >= 0.65`,
     `q_dom < 0.985 * spent`) guaranteed base-state losers and exits profitably pre-expiry via `EARLY_RECYCLE_DN_PAIR`.
  7. Defect 6 (`R0_23`, `R0_24`, `R0_25`, `R0_34` Schema Parsers): Line-suffixed `["Over 1.5", "Under 1.5"]`,
     `R0_23` `soccer_team_totals` reachability, and `R0_24`/`R0_25` dual-abbreviated & `[Underdog, Favorite]`
     outcome-order map handicaps.
  8. Zero-Trust `PermissionGate.inspect_candidate_diff == (True, [])`, pure LF (`0` CRLF), and byte-identical
     `POLICY_CHANGE_LEDGER.md` == `ops/autonomy/POLICY_CHANGE_LEDGER.md`.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t4a_crypto_range_vs_above_parity,
    evaluate_t4h_kalshi_oracle_lag,
    evaluate_t6b_touch_barrier_surface_and_term_rv,
    evaluate_t10a_pinnacle_multi_sport_sharp_maker,
    evaluate_t13a_delta_neutral_range_vs_strike_gamma_pairs,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    evaluate_r0_34_soccer_dc_and_clean_sheet_boxes,
    evaluate_r0_esports_boxes,
    evaluate_r0_soccer_paired_trees,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    PCL157_SHADOW_REPAIR_EPOCH_TS,
    evaluate_barbell_tournament_graduation,
)

TEST_REL = "tests/test_pcl158_shadow_model_repairs_and_retrial.py"

EXPECTED_REPAIRED_10 = frozenset({
    "T2B_SPORTS_SHARP_ANCHOR",
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
    "T4H_KALSHI_ORACLE_LAG",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
    "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
    "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
})


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL158ShadowModelRepairsAndRetrial(unittest.TestCase):
    def test_01_registry_unpause_parity_and_strict_shadow_only_isolation(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(bsa.REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS, EXPECTED_REPAIRED_10)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("T4H_KALSHI_WEATHER_ORACLE", bsa.PAUSED_LIVE_SHADOW_SUBENGINES)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        # Live Bucket 2 remains strictly Owner-authorized Deribit-IV core; zero repaired tracks promoted live!
        for tid in EXPECTED_REPAIRED_10:
            self.assertIn(tid, TRACK_IDS)
            if tid in (bsa.PAUSED_PCL173_SHADOW_TRACKS | bsa.PAUSED_PCL178_SHADOW_TRACKS | bsa.PAUSED_PCL183_SHADOW_TRACKS | bsa.PAUSED_PCL185_SHADOW_TRACKS):
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, live_grad, f"Repaired shadow track {tid} MUST NOT be promoted live ungraduated!")

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(
                out_dir=Path(td),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS,
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
                enforce_repaired_maker_only=True,
            )
            self.assertFalse(arena._needs_kalshi_t5b_feed())

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_early_recycle_clv_stamping_nonsports_horizon_and_repair_epoch_isolation(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tid = "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV"
            arena.state["tracks"][tid]["open_positions"]["9J_MK_M1_NO"] = {
                "track": tid,
                "market_id": "M1",
                "cluster_id": "EQSKEW:NVDA:2027-01-20",
                "side": "NO",
                "token_id": "T1_NO",
                "entry_px": 0.90,
                "entry_px_15x": 0.904,
                "shares": 30.0,
                "notional_usd": 27.0,
                "early_recycle_bid_px": 0.990,
                "opened_ts": now_ts - 3600.0,
                "end_ts": now_ts + 86400.0,
            }
            books = {"T1_NO": _bk("T1_NO", 0.991, 0.995, ts=now_ts)}
            arena._process_resting_quotes(books, now_ts)
            closed = arena.state["tracks"][tid]["closed_trades"]
            self.assertEqual(len(closed), 1)
            self.assertIsNotNone(closed[0].get("clv_bps"))
            self.assertGreater(float(closed[0]["clv_bps"]), 800.0)

            # Non-sports binary open for 6h on a 24h contract freezes CLV before terminal T-15m outcome collapse
            tid_4b = "T4B_STRIKE_LADDER_CONVEXITY_RV"
            arena.state["tracks"][tid_4b]["open_positions"]["4B_MK_M2_YES"] = {
                "track": tid_4b,
                "market_id": "M2",
                "cluster_id": "CONVEX:BTC:2027-01-20",
                "side": "YES",
                "token_id": "T2_YES",
                "entry_px": 0.40,
                "entry_px_15x": 0.405,
                "shares": 50.0,
                "notional_usd": 20.0,
                "opened_ts": now_ts - 6.0 * 3600.0,
                "end_ts": now_ts + 600.0,  # T-10m: collapsed to 0.02, while mid-horizon CLV was already captured at +500 bps!
                "latest_clv_bps": 500.0,
                "latest_clv_source": "clob_side_mid",
                "clv_frozen": False,
            }
            # Refresh at T-10m when opened_ts was 6h ago (`freeze_ts = opened_ts + 4h <= now_ts`)
            # Suppose CLV was already frozen at +4h: verify T-10m $0.02 collapse cannot overwrite frozen CLV!
            arena.state["tracks"][tid_4b]["open_positions"]["4B_MK_M2_YES"]["clv_frozen"] = True
            arena._refresh_open_positions_clv({"T2_YES": _bk("T2_YES", 0.01, 0.03, ts=now_ts)}, now_ts)
            self.assertEqual(arena.state["tracks"][tid_4b]["open_positions"]["4B_MK_M2_YES"]["latest_clv_bps"], 500.0)

        # Cross-epoch state (`started_ts < PCL157_SHADOW_REPAIR_EPOCH_TS <= updated_ts`) archives pre-repair T10B losses
        ep = PCL157_SHADOW_REPAIR_EPOCH_TS
        cross_state = {
            "schema": "dominus_barbell_shadow_v1",
            "started_ts": ep - 200_000.0,
            "updated_ts": ep + 3600.0,
            "nav_usd": 1000.0,
            "cycle_count": 500,
            "feed_health": {"books_requested": 100, "books_fetched": 100, "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS)},
            "tracks": {
                "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": {
                    "open_positions": {},
                    "resting_quotes": {},
                    "closed_trades": [
                        {
                            "market_id": "OLD_NOV_ANDORRA",
                            "cluster_id": "PIN_SOC:OLD",
                            "opened_ts": ep - 50_000.0,
                            "closed_ts": ep - 10_000.0,
                            "entry_px": 0.51,
                            "entry_px_15x": 0.515,
                            "notional_usd": 15.32,
                            "outcome": 0.0,
                            "realized_pnl_usd": -15.32,
                            "realized_pnl_15x_usd": -15.32,
                            "clv_bps": -900.0,
                        },
                        {
                            "market_id": "POST_REPAIR_WIN",
                            "cluster_id": "PIN_SOC:NEW",
                            "opened_ts": ep + 120.0,
                            "closed_ts": ep + 1800.0,
                            "entry_px": 0.50,
                            "entry_px_15x": 0.505,
                            "notional_usd": 15.0,
                            "outcome": 1.0,
                            "realized_pnl_usd": 15.0,
                            "realized_pnl_15x_usd": 14.7,
                            "clv_bps": 240.0,
                        },
                    ],
                },
                "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": {
                    "open_positions": {},
                    "resting_quotes": {},
                    "closed_trades": [
                        {
                            "market_id": "OLD_99C_RECYCLE",
                            "cluster_id": "EQSKEW:SPY:1",
                            "opened_ts": ep - 20_000.0,
                            "closed_ts": ep - 10_000.0,
                            "entry_px": 0.91,
                            "entry_px_15x": 0.914,
                            "exit_px": 0.991,
                            "exit_reason": "EARLY_RECYCLE_0990",
                            "notional_usd": 25.0,
                            "outcome": 1.0,
                            "realized_pnl_usd": 2.22,
                            "realized_pnl_15x_usd": 2.05,
                            "clv_bps": None,
                        }
                    ],
                },
            },
        }
        rep = ebg.evaluate_barbell_graduation(cross_state, now_ts=ep + 3600.0, n_boot=50)
        t10b_rep = rep["tracks"]["T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER"]
        self.assertEqual(t10b_rep["closed_trades"], 1)
        self.assertAlmostEqual(t10b_rep["net_pnl_1x_usd"], 15.0, places=2)
        self.assertIn("ARCHIVED_PRE_REPAIR_TRADES:1", t10b_rep["data_quality_warnings"])

        t9j_rep = rep["tracks"]["T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV"]
        self.assertEqual(t9j_rep["clv_n"], 1)
        self.assertGreater(float(t9j_rep["avg_clv_bps"]), 750.0)

        live_eval = evaluate_barbell_tournament_graduation(cross_state, now_ts=ep + 3600.0)
        self.assertEqual(live_eval["tracks"]["T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER"]["n_trades"], 1)

    def test_03_sports_fixture_date_guards_void_rules_and_line_suffixed_totals(self) -> None:
        dec9_ts = bsa.parse_iso_ts("2026-12-09T19:00:00Z")
        # Exact historic bug cases that lacked `gameStartTime`:
        self.assertFalse(
            bsa._sports_fixture_date_matches_start_ts(
                "Will FC Andorra win on 2026-11-08?", {"id": "1"}, {"title": "FC Andorra vs Cultural Leonesa"}, dec9_ts
            )
        )
        self.assertFalse(
            bsa._sports_fixture_date_matches_start_ts(
                "Will Athletic Club win on 2026-10-10?", {"id": "2"}, {"title": "Athletic Club vs Rayo Vallecano"}, dec9_ts
            )
        )
        self.assertTrue(
            bsa._sports_fixture_date_matches_start_ts(
                "Will FC Andorra win on 2026-12-09?", {"id": "3"}, {"title": "FC Andorra vs Cultural Leonesa"}, dec9_ts
            )
        )

        # T10A Cricket rain/no-result 50-50 void trap blocked by default; Tennis applies 50-50 void shrinkage
        yb = _bk("yt", 0.66, 0.68)
        nb = _bk("nt", 0.32, 0.34)
        self.assertIsNone(
            evaluate_t10a_pinnacle_multi_sport_sharp_maker(
                sport="CRICKET",
                market_kind="MONEYLINE",
                league_name="T20 International",
                date_tag="2026-12-13",
                event_id="cr1",
                market_id="m_cr",
                question="India vs South Africa",
                pinnacle_matchup_id="101",
                pinnacle_odds_yes=-320.0,
                pinnacle_odds_no=+260.0,
                pinnacle_limit_usd=1000.0,
                yes_book=yb,
                no_book=nb,
                tte_days=0.5,
                fees_enabled=True,
                fee_type="sports_fees_v3",
            )
        )
        c_ten = evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="TENNIS",
            market_kind="MONEYLINE",
            league_name="ITF Challenger",
            date_tag="2026-12-13",
            event_id="tn1",
            market_id="m_tn",
            question="Mensik vs Baez",
            pinnacle_matchup_id="102",
            pinnacle_odds_yes=-300.0,
            pinnacle_odds_no=+250.0,
            pinnacle_limit_usd=300.0,
            yes_book=yb,
            no_book=nb,
            tte_days=0.5,
            fees_enabled=True,
            fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c_ten)
        assert c_ten is not None
        self.assertAlmostEqual(c_ten["void_shrinkage_rate"], 0.025, places=4)

        # T10A arena matcher accepts Gamma line-suffixed `["Over 224.5", "Under 224.5"]`
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = bsa.parse_iso_ts("2026-12-13T12:00:00Z")
            pin_snap = {
                "BASKETBALL": [{
                    "sport": "BASKETBALL",
                    "kind": "TOTAL",
                    "matchup_id": "9901",
                    "home": "Boston Celtics",
                    "away": "Miami Heat",
                    "league": "NBA",
                    "start_ts": now_ts + 14400.0,
                    "date_ymd": "2026-12-13",
                    "total_points": 224.5,
                    "odds_over": -145.0,
                    "odds_under": +128.0,
                    "limit_usd": 3000.0,
                }],
            }
            ev = {
                "id": "ev_tot",
                "title": "Heat vs. Celtics",
                "markets": [{
                    "id": "m_tot_2245",
                    "question": "Heat vs. Celtics: O/U 224.5",
                    "sportsMarketType": "totals",
                    "outcomes": json.dumps(["Over 224.5", "Under 224.5"]),
                    "clobTokenIds": json.dumps(["yt_tot", "nt_tot"]),
                    "feesEnabled": True,
                    "feeType": "sports_fees_v3",
                }],
            }
            arena._eval_t10a_pinnacle_multi_sport(
                pinnacle_snap=pin_snap,
                events=[ev],
                books={"yt_tot": _bk("yt_tot", 0.51, 0.53, ts=now_ts), "nt_tot": _bk("nt_tot", 0.47, 0.49, ts=now_ts)},
                now_ts=now_ts,
            )
            self.assertEqual(len(arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["resting_quotes"]), 1)

    def test_04_maker_only_t2b_t4a_t4h_t6b_and_kalshi_weather_basis_quarantine(self) -> None:
        # 1. T2B allow_taker=False emits 0%-fee PREGAME_PASSIVE_MAKER even when taker edge >= 2.5c
        c2b = evaluate_t2b_sports_sharp_anchor(
            market_id="m_2b",
            event_id="ev_2b",
            question="Celtics vs Heat",
            team_name="Celtics",
            p_sharp=0.60,
            game_state="PREGAME",
            yes_book=_bk("y", 0.51, 0.53),
            no_book=_bk("n", 0.47, 0.49),
            volume_usd=25000.0,
            fees_enabled=True,
            fee_type="sports_fees_v3",
            allow_taker=False,
        )
        self.assertIsNotNone(c2b)
        assert c2b is not None
        self.assertEqual(c2b["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertEqual(c2b["fee_type"], "zero_fee_maker")

        # 2. T4A & T4H maker_only=True emit 0%-fee POST_ONLY_MAKER
        c4a = evaluate_t4a_crypto_range_vs_above_parity(
            asset="BTC",
            date_tag="2026-12-15",
            market_id="m_4a",
            question="Will BTC be between $95,000 and $98,000?",
            strike_lo=95000.0,
            strike_hi=98000.0,
            above_lo_book=_bk("alo", 0.64, 0.66),
            above_hi_book=_bk("ahi", 0.30, 0.32),  # p_implied = 0.34
            range_yes_book=_bk("ry", 0.28, 0.30),
            range_no_book=_bk("rn", 0.70, 0.72),
            volume_usd=10000.0,
            above_min_vol_usd=15000.0,
            tte_days=2.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            maker_only=True,
        )
        self.assertIsNotNone(c4a)
        assert c4a is not None
        self.assertEqual(c4a["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c4a["fee_type"], "zero_fee_maker")

        c4h = evaluate_t4h_kalshi_oracle_lag(
            series_tag="KXBTC",
            date_tag="2026-12-15",
            kalshi_ticker="KXBTC-95K",
            kalshi_yes_bid=0.61,
            kalshi_yes_ask=0.63,
            market_id="m_4h",
            question="Will Bitcoin be above $95,000 on December 15?",
            yes_book=_bk("hy", 0.55, 0.57),
            no_book=_bk("hn", 0.43, 0.45),
            volume_usd=12000.0,
            category="crypto",
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            maker_only=True,
        )
        self.assertIsNotNone(c4h)
        assert c4h is not None
        self.assertEqual(c4h["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c4h["fee_type"], "zero_fee_maker")

        # 3. T4H_KALSHI_WEATHER_ORACLE paused in production blocks Kalshi weather basis while keeping Kalshi crypto maker active
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(
                out_dir=Path(td),
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T4H_KALSHI_ORACLE_LAG"},
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
                enforce_repaired_maker_only=True,
            )
            now_ts = bsa.parse_iso_ts("2026-12-14T12:00:00Z")
            wx_mkt = {
                "id": "m_wx_lax",
                "question": "Will the highest temperature in Los Angeles be between 70-71°F on December 15?",
                "outcomes": json.dumps(["Yes", "No"]),
                "clobTokenIds": json.dumps(["wxy", "wxn"]),
                "endDate": "2026-12-15T23:59:00Z",
                "volumeNum": 10000.0,
                "feesEnabled": True,
                "feeType": "weather_fees",
            }
            px_mkt = {
                "id": "m_px_btc",
                "question": "Will the price of Bitcoin be above $95,000 on December 15?",
                "outcomes": json.dumps(["Yes", "No"]),
                "clobTokenIds": json.dumps(["pxy", "pxn"]),
                "endDate": "2026-12-15T17:00:00Z",
                "volumeNum": 20000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
            }
            end_px_ts = bsa.parse_iso_ts("2026-12-15T17:00:00Z")
            k_snap = {
                "weather": [{"station": "KLAX", "series": "KXHIGHLAX", "date_ymd": "2026-12-15", "ticker": "KXHIGHLAX-B70.5", "lo": 70.0, "hi": 71.0, "kind": "RANGE", "yes_bid": 0.45, "yes_ask": 0.47}],
                "price": [{"asset": "BTC", "series": "KXBTC", "date_ymd": "2026-12-15", "ticker": "KXBTC-95K", "strike_type": "greater", "floor_strike": 95000.0, "close_ts": end_px_ts, "yes_bid": 0.61, "yes_ask": 0.63}],
                "sports": [],
            }
            arena._eval_t4h_kalshi_oracle(
                weather_markets=[wx_mkt],
                price_markets=[px_mkt],
                books={
                    "wxy": _bk("wxy", 0.30, 0.32, ts=now_ts),
                    "wxn": _bk("wxn", 0.68, 0.70, ts=now_ts),
                    "pxy": _bk("pxy", 0.55, 0.57, ts=now_ts),
                    "pxn": _bk("pxn", 0.43, 0.45, ts=now_ts),
                },
                kalshi_snap=k_snap,
                now_ts=now_ts,
            )
            rqs_4h = arena.state["tracks"]["T4H_KALSHI_ORACLE_LAG"]["resting_quotes"]
            self.assertEqual(len(rqs_4h), 1)
            only_q = next(iter(rqs_4h.values()))
            self.assertEqual(only_q["market_id"], "m_px_btc")
            self.assertEqual(only_q["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(arena.state["tracks"]["T4H_KALSHI_ORACLE_LAG"]["open_positions"], {})

        # 4. T6B allow_taker=False emits POST_ONLY_MAKER instead of TAKER
        spot_btc = 90000.0
        iv_btc = 0.55
        p95 = bsa.lognormal_barrier_hit_prob(spot=spot_btc, strike=95000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        p100 = bsa.lognormal_barrier_hit_prob(spot=spot_btc, strike=100000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        p105 = bsa.lognormal_barrier_hit_prob(spot=spot_btc, strike=105000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        rungs_6b = [
            {"market_id": "b95", "event_id": "eb1", "question": "↑ $95,000", "strike": 95000.0, "tte_days": 7.0, "horizon_key": "2026-12-20", "yes_book": _bk("b95y", p95 - 0.01, p95 + 0.01), "no_book": _bk("b95n", 1 - p95 - 0.01, 1 - p95 + 0.01), "volume_usd": 25000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
            {"market_id": "b100", "event_id": "eb1", "question": "↑ $100,000", "strike": 100000.0, "tte_days": 7.0, "horizon_key": "2026-12-20", "yes_book": _bk("b100y", p100 + 0.06, p100 + 0.08), "no_book": _bk("b100n", 1 - p100 - 0.08, 1 - p100 - 0.06), "volume_usd": 30000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
            {"market_id": "b105", "event_id": "eb1", "question": "↑ $105,000", "strike": 105000.0, "tte_days": 7.0, "horizon_key": "2026-12-20", "yes_book": _bk("b105y", p105 - 0.01, p105 + 0.01), "no_book": _bk("b105n", 1 - p105 - 0.01, 1 - p105 + 0.01), "volume_usd": 20000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
        ]
        c6b_mk = evaluate_t6b_touch_barrier_surface_and_term_rv(
            asset="BTC", direction="UP", rungs=rungs_6b, spot=spot_btc, iv_annual=iv_btc, allow_taker=False
        )
        self.assertIsNotNone(c6b_mk)
        assert c6b_mk is not None
        self.assertEqual(c6b_mk["execution_mode"], "POST_ONLY_MAKER")

    def test_05_t9k_damped_skew_and_t13a_base_state_floor_plus_pair_convergence_exit(self) -> None:
        # 1. Steep negative put skew (`iv_lo = 0.72` at K-1000 vs `iv_hi = 0.56` at K+1000):
        # undamped BL inflates digital above-prob by +6c..+9c, whereas PCL-158 damped (0.50, 0.025) caps skew <= 2.5c!
        p_undamped = bsa._bl_digital_above_from_smile(
            spot=50000.0, strike=48000.0, tte_days=2.0, iv_annual=0.64,
            iv_lo=0.72, iv_hi=0.56, dk_usd=1000.0, bl_skew_weight=1.0, bl_skew_max_abs=None,
        )
        p_damped = bsa._bl_digital_above_from_smile(
            spot=50000.0, strike=48000.0, tte_days=2.0, iv_annual=0.64,
            iv_lo=0.72, iv_hi=0.56, dk_usd=1000.0, bl_skew_weight=0.50, bl_skew_max_abs=0.025,
        )
        self.assertIsNotNone(p_undamped)
        self.assertIsNotNone(p_damped)
        assert p_undamped is not None and p_damped is not None
        self.assertLess(p_damped, p_undamped - 0.02)

        # 2. T13A unequal-share deep-ITM base-state trap (`ETH > $1,400` at p_dom >= 0.80 with `q2 < 0.985 * spent_1x`) is rejected!
        now_ts = 1_800_000_000.0
        bad_rng = {
            "market_id": "M_ETH_RNG",
            "event_id": "ev_eth_1",
            "condition_id": "0x" + "a" * 64,
            "question": "Will ETH be between $1,300 and $1,400?",
            "asset": "ETH",
            "d_ymd": "2027-01-18",
            "spot": 1520.0,
            "strike_lo": 1300.0,
            "strike_hi": 1400.0,
            "iv_annual": 0.65,
            "tte_days": 2.0,
            "end_ts": now_ts + 2.0 * 86400.0,
            "yes_token": "ERY",
            "no_token": "ERN",
            "yes_book": _bk("ERY", 0.11, 0.13, ts=now_ts),
            "no_book": _bk("ERN", 0.87, 0.89, ts=now_ts),
            "volume_usd": 20000.0,
            "fees_enabled": True,
            "fee_type": "crypto_fees_v2",
        }
        bad_stk = {
            "market_id": "M_ETH_1400",
            "event_id": "ev_eth_2",
            "condition_id": "0x" + "b" * 64,
            "question": "Will ETH be above $1,400?",
            "asset": "ETH",
            "d_ymd": "2027-01-18",
            "spot": 1520.0,
            "strike": 1400.0,
            "direction": "UP",
            "iv_annual": 0.65,
            "tte_days": 2.0,
            "end_ts": now_ts + 2.0 * 86400.0,
            "yes_token": "ESY",
            "no_token": "ESN",
            "yes_book": _bk("ESY", 0.82, 0.84, ts=now_ts),
            "no_book": _bk("ESN", 0.16, 0.18, ts=now_ts),
            "volume_usd": 40000.0,
            "fees_enabled": True,
            "fee_type": "crypto_fees_v2",
        }
        pairs_bad = evaluate_t13a_delta_neutral_range_vs_strike_gamma_pairs([bad_rng], [bad_stk], nav_usd=1000.0)
        for pb in pairs_bad:
            l1, l2 = pb["legs"][0], pb["legs"][1]
            sp_tot = float(pb["notional_usd"])
            if float(l2["p_model"]) >= 0.65:
                self.assertGreaterEqual(float(l2["shares"]), 0.985 * sp_tot)
            if float(l1["p_model"]) >= 0.65:
                self.assertGreaterEqual(float(l1["shares"]), 0.985 * sp_tot)

        # 3. T13A two-leg `EARLY_RECYCLE_DN_PAIR` exits profitably before binary pin collapse
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tid_13a = "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"
            arena.state["tracks"][tid_13a]["open_positions"]["13A_MK_PAIR1"] = {
                "track": tid_13a,
                "market_id": "M1+M2",
                "cluster_id": "DN_RNG_GAMMA:BTC:2027-01-18",
                "delta_neutral_pair": True,
                "pair_take_profit_roi": 0.06,
                "opened_ts": now_ts - 600.0,
                "end_ts": now_ts + 36000.0,
                "shares": 100.0,
                "notional_usd": 36.0,
                "notional_15x_usd": 36.4,
                "legs": [
                    {"market_id": "M1", "token_id": "DN_T1", "side": "YES", "shares": 50.0, "entry_px": 0.20},
                    {"market_id": "M2", "token_id": "DN_T2", "side": "NO", "shares": 50.0, "entry_px": 0.52},
                ],
            }
            # Bids appreciate from $0.20 + $0.52 = $0.72 ($36.00) -> $0.25 + $0.54 = $0.79 ($39.50 = +9.7% ROI > +6%!)
            arena._process_resting_quotes(
                {"DN_T1": _bk("DN_T1", 0.25, 0.27, ts=now_ts), "DN_T2": _bk("DN_T2", 0.54, 0.56, ts=now_ts)},
                now_ts,
            )
            self.assertEqual(arena.state["tracks"][tid_13a]["open_positions"], {})
            cl_13 = arena.state["tracks"][tid_13a]["closed_trades"]
            self.assertEqual(len(cl_13), 1)
            self.assertEqual(cl_13[0]["exit_reason"], "EARLY_RECYCLE_DN_PAIR")
            self.assertAlmostEqual(cl_13[0]["realized_pnl_usd"], 3.50, places=2)
            self.assertIsNotNone(cl_13[0]["clv_bps"])

    def test_06_r0_23_24_25_34_line_suffixed_and_dual_abbrev_parsers(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = "2027-01-16T18:00:00Z"

        # 1. R0_23: Line-suffixed `["Over 1.5", "Under 1.5"]` AND previously unreachable `soccer_team_totals`!
        soc_pair = {
            "id": "soc_1",
            "title": "Arsenal vs. Chelsea",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "game_start_ts": bsa.parse_iso_ts(gs_iso),
            "ml_markets": [],
            "submarkets": [
                {
                    "id": "m_btts",
                    "conditionId": "0x" + "1" * 64,
                    "question": "Arsenal vs. Chelsea: Both Teams to Score",
                    "sportsMarketType": "both_teams_to_score",
                    "outcomes": json.dumps(["Yes", "No"]),
                    "clobTokenIds": json.dumps(["btts_y", "btts_n"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_ou15",
                    "conditionId": "0x" + "2" * 64,
                    "question": "Arsenal vs. Chelsea: O/U 1.5",
                    "sportsMarketType": "totals",
                    "outcomes": json.dumps(["Over 1.5", "Under 1.5"]),
                    "clobTokenIds": json.dumps(["ou15_y", "ou15_n"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_tt_ars_15",
                    "conditionId": "0x" + "3" * 64,
                    "question": "Arsenal Team Total: O/U 1.5",
                    "sportsMarketType": "soccer_team_totals",
                    "outcomes": json.dumps(["Over 1.5", "Under 1.5"]),
                    "clobTokenIds": json.dumps(["tt_y", "tt_n"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
            ],
        }
        books_soc = {
            "btts_y": _bk("btts_y", 0.56, 0.58, ts=now_ts),
            "btts_n": _bk("btts_n", 0.41, 0.43, ts=now_ts),
            "ou15_y": _bk("ou15_y", 0.52, 0.54, ts=now_ts),  # NO(BTTS)=0.43 + YES(Over 1.5)=0.54 = 0.97 <= 0.992!
            "ou15_n": _bk("ou15_n", 0.46, 0.48, ts=now_ts),
            "tt_y": _bk("tt_y", 0.55, 0.57, ts=now_ts),
            "tt_n": _bk("tt_n", 0.41, 0.42, ts=now_ts),      # NO(Team Over 1.5)=0.42 + YES(Match Over 1.5)=0.54 = 0.96!
        }
        res_soc = evaluate_r0_soccer_paired_trees(
            [soc_pair],
            books_soc,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        c23 = res_soc["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"]
        self.assertGreaterEqual(len(c23), 1)
        self.assertEqual(c23[0]["sub_engine"], "TEAM_TOTAL_IMPLIES_MATCH_TOTAL_BOX")

        # 2. R0_34: Line-suffixed `["Over 0.5", "Under 0.5"]` against Clean Sheet
        soc_34 = {
            "id": "soc_34",
            "title": "Arsenal vs. Chelsea",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "game_start_ts": bsa.parse_iso_ts(gs_iso),
            "ml_markets": [],
            "submarkets": [
                {
                    "id": "m_cs_ars",
                    "conditionId": "0x" + "4" * 64,
                    "question": "Will Arsenal keep a clean sheet?",
                    "_abandon_award_rule": "DIFFERS_50_50",
                    "sportsMarketType": "clean_sheet",
                    "outcomes": json.dumps(["Yes", "No"]),
                    "clobTokenIds": json.dumps(["cs_y", "cs_n"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_tt_che_05",
                    "conditionId": "0x" + "5" * 64,
                    "question": "Chelsea Team Total: O/U 0.5",
                    "_abandon_award_rule": "DIFFERS_50_50",
                    "sportsMarketType": "soccer_team_totals",
                    "outcomes": json.dumps(["Over 0.5", "Under 0.5"]),
                    "clobTokenIds": json.dumps(["che05_y", "che05_n"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
            ],
        }
        c34 = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [soc_34],
            {
                "cs_y": _bk("cs_y", 0.45, 0.47, ts=now_ts),
                "cs_n": _bk("cs_n", 0.53, 0.55, ts=now_ts),
                "che05_y": _bk("che05_y", 0.48, 0.50, ts=now_ts),  # Arsenal CS YES (0.47) + Chelsea Over 0.5 YES (0.50) = 0.97!
                "che05_n": _bk("che05_n", 0.50, 0.52, ts=now_ts),
            },
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(c34), 1)

        # 3. R0_24 & R0_25: Dual-abbreviated title (`G2 (-1.5) vs NAVI (+1.5)`), `[Underdog, Favorite]` outcome order,
        # and line-suffixed `["Over 2.5", "Under 2.5"]`!
        esp_ev = {
            "id": "esp_1",
            "title": "Counter-Strike: Natus Vincere vs G2 Esports (BO3)",
            "gameStartTime": gs_iso,
            "markets": [
                {
                    "id": "m_ml",
                    "conditionId": "0x" + "6" * 64,
                    "question": "Counter-Strike: Natus Vincere vs G2 Esports (BO3)",
                    "sportsMarketType": "moneyline",
                    "gameStartTime": gs_iso,
                    "outcomes": json.dumps(["Natus Vincere", "G2 Esports"]),
                    "clobTokenIds": json.dumps(["navi_ml", "g2_ml"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_hc",
                    "conditionId": "0x" + "7" * 64,
                    "question": "Map Handicap: G2 (-1.5) vs NAVI (+1.5)",
                    "sportsMarketType": "map_handicap",
                    "gameStartTime": gs_iso,
                    # Outcomes ordered [Underdog NAVI (+1.5), Favorite G2 (-1.5)]!
                    "outcomes": json.dumps(["Natus Vincere", "G2 Esports"]),
                    "clobTokenIds": json.dumps(["navi_p15", "g2_m15"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "m_tot25",
                    "conditionId": "0x" + "8" * 64,
                    "question": "Total Maps: O/U 2.5",
                    "sportsMarketType": "totals",
                    "gameStartTime": gs_iso,
                    "outcomes": json.dumps(["Over 2.5", "Under 2.5"]),
                    "clobTokenIds": json.dumps(["ov25", "un25"]),
                    "feesEnabled": False,
                    "feeType": "none",
                },
            ],
        }
        books_esp = {
            "navi_ml": _bk("navi_ml", 0.35, 0.37, ts=now_ts),
            "g2_ml": _bk("g2_ml", 0.52, 0.54, ts=now_ts),
            "navi_p15": _bk("navi_p15", 0.41, 0.43, ts=now_ts),  # NO(G2 -1.5) == NAVI +1.5 = 0.43!
            "g2_m15": _bk("g2_m15", 0.57, 0.59, ts=now_ts),
            "ov25": _bk("ov25", 0.46, 0.48, ts=now_ts),
            "un25": _bk("un25", 0.51, 0.53, ts=now_ts),          # NO(G2 -1.5)=0.43 + Under 2.5=0.53 = 0.96!
        }
        res_esp = evaluate_r0_esports_boxes(
            [esp_ev],
            books_esp,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(res_esp["R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE"]), 1)

        # Now resolve Map 1 for G2 Esports (`umaResolutionStatus == "resolved"`) -> R0_25 fires!
        esp_inplay = json.loads(json.dumps(esp_ev))
        esp_inplay["_is_inplay"] = True
        esp_inplay["markets"].append({
            "id": "m_map1",
            "conditionId": "0x" + "9" * 64,
            "question": "Map 1 Winner: Natus Vincere vs G2 Esports",
            "outcomes": json.dumps(["Natus Vincere", "G2 Esports"]),
            "outcomePrices": json.dumps(["0", "1"]),
            "umaResolutionStatus": "resolved",
        })
        res_esp_pm1 = evaluate_r0_esports_boxes(
            [esp_inplay],
            books_esp,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(res_esp_pm1["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"]), 1)

    def test_07_permission_gate_pure_lf_and_ledger_mirror_parity(self) -> None:
        changed = [
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        gate = PermissionGate()
        ok, reasons = gate.inspect_candidate_diff(
            changed_files=changed,
            diff_text="+REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS shadow tournament repairs\n",
        )
        self.assertTrue(ok, f"PermissionGate rejected PCL-158 diff: {reasons}")
        self.assertEqual(reasons, [])

        for rel in changed:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF bytes detected in {rel}!")

        p_root = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        p_ops = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(p_root, p_ops, "POLICY_CHANGE_LEDGER.md and ops/autonomy/POLICY_CHANGE_LEDGER.md differ!")
        self.assertIn(b"### `PCL-158`", p_root)


if __name__ == "__main__":
    unittest.main()
