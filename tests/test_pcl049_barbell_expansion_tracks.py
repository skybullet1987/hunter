"""
PCL-049 Unit & E2E Tests: Wave B Barbell Shadow Tournament Expansion
  1. `T3A_GLOBAL_ENSEMBLE_WEATHER_NO` (51-member ECMWF global ensemble across 30 verified
     Polymarket resolution airports; KMIA permanently blocked; open-ended tail guard).
  2. `T2E_EQUITY_COMMODITY_IV_NO` (Stocks/ETFs/Gold/Silver/Oil >=88c NO anchored by 20d OHLC + VIX).
  3. `T2G_ALTCOIN_CONSERVATIVE_VOL_NO` (SOL/XRP/BNB/DOGE/SUI >=88c NO anchored by max(ETH_IV*beta, RV*1.25)).
  4. `T2C` surgical `<= 14d` deadline ladder cap (blocks 2027 geopolitical rungs from entering T2C).
  5. End-to-end Barbell shadow cycle, auto-graduation evaluator, sleeve registry, and live bridge guards.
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
import tests  # noqa: E402,F401

from scripts.barbell_shadow_arena import (
    BarbellShadowArena,
    assert_public_readonly_url,
    select_altcoin_iv_candidate_markets,
    select_equity_commodity_candidate_markets,
    select_global_weather_candidate_markets,
)
from src.directional_alpha.barbell_shadow_strategies import (
    GLOBAL_WEATHER_STATIONS,
    L2BookSnapshot,
    TRACK_IDS,
    compute_parkinson_and_cc_vol,
    evaluate_t2e_equity_commodity_iv_no,
    evaluate_t2g_altcoin_conservative_vol_no,
    evaluate_t3a_global_ensemble_weather_no,
    parse_altcoin_question,
    parse_equity_commodity_question,
    parse_temp_bucket_c,
)
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
)
from src.polymarket_research.tournament_graduation_evaluator import (
    BARBELL_LIVE_ELIGIBLE_SPECS,
    evaluate_barbell_tournament_graduation,
)


def _mk_book(tid: str, bid: float, ask: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(bid, sz), (max(0.01, bid - 0.01), sz)],
        asks=[(ask, sz), (min(0.99, ask + 0.01), sz)],
        ts=1_796_200_000.0,
    )


class TestPCL049BarbellExpansionTracks(unittest.TestCase):
    def test_public_readonly_allowlist_and_verified_global_stations(self) -> None:
        assert_public_readonly_url("GET", "https://ensemble-api.open-meteo.com/v1/ensemble?latitude=51.5&longitude=0.05")
        assert_public_readonly_url("GET", "https://query1.finance.yahoo.com/v8/finance/chart/SPY?interval=1d&range=1mo")
        assert_public_readonly_url("GET", "https://api.binance.com/api/v3/klines?symbol=SOLUSDT&interval=1d&limit=15")

        # Verified live Polymarket resolution airports (2026-12-02 audit) & D-001 KMIA exclusion
        self.assertIn("EGLC", GLOBAL_WEATHER_STATIONS)
        self.assertIn("LFPB", GLOBAL_WEATHER_STATIONS)
        self.assertIn("LEMD", GLOBAL_WEATHER_STATIONS)
        self.assertIn("RKSI", GLOBAL_WEATHER_STATIONS)
        self.assertIn("CYYZ", GLOBAL_WEATHER_STATIONS)
        self.assertIn("RJTT", GLOBAL_WEATHER_STATIONS)
        self.assertNotIn("KMIA", GLOBAL_WEATHER_STATIONS)

        for tid in ("T2E_EQUITY_COMMODITY_IV_NO", "T2G_ALTCOIN_CONSERVATIVE_VOL_NO", "T3A_GLOBAL_ENSEMBLE_WEATHER_NO"):
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)

    def test_t3a_global_ensemble_weather_math_open_tail_and_kmia_block(self) -> None:
        # Open-ended tails MUST be rejected
        self.assertIsNone(parse_temp_bucket_c("Will the highest temperature in London be 12°C or higher on December 2?"))
        self.assertIsNone(parse_temp_bucket_c("Will the highest temperature in Munich be -4°C or below on December 2?"))
        self.assertEqual(parse_temp_bucket_c("Will the highest temperature in Munich be -4°C on December 2?"), (-4.5, -3.5))
        self.assertEqual(parse_temp_bucket_c("Will the highest temperature in London be 10°C on December 2?"), (9.5, 10.5))

        # 51-member ensemble centered at 10.0°C (tight spread) vs 4°C bracket -> strong BUY NO
        members = [9.5 + (i % 11) * 0.1 for i in range(51)]
        nb = _mk_book("wx_no", 0.86, 0.88)
        cand = evaluate_t3a_global_ensemble_weather_no(
            station="EGLC",
            date_tag="2026-12-03",
            market_id="wx_ldn_1",
            question="Will the highest temperature in London be 4°C on December 3?",
            ensemble_max_c_members=members,
            no_book=nb,
            volume_usd=8000.0,
            fees_enabled=True,
            fee_type="weather_fees",
            nav_usd=1000.0,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], "T3A_GLOBAL_ENSEMBLE_WEATHER_NO")
        self.assertEqual(cand["cluster_id"], "WX_ENS:EGLC:2026-12-03")
        self.assertEqual(cand["side"], "NO")
        self.assertGreater(cand["p_model"], 0.96)

        # Boundary bracket (10°C when ensemble mean is 10.0°C) MUST be rejected
        self.assertIsNone(
            evaluate_t3a_global_ensemble_weather_no(
                station="EGLC",
                date_tag="2026-12-03",
                market_id="wx_ldn_2",
                question="Will the highest temperature in London be 10°C on December 3?",
                ensemble_max_c_members=members,
                no_book=nb,
                volume_usd=8000.0,
                fees_enabled=True,
                fee_type="weather_fees",
            )
        )
        # 4-agency NWP consensus mode (ECMWF + GFS + ICON + GEM) accepts tight agreement & vetoes >4.5C storm spread
        c_4ag = evaluate_t3a_global_ensemble_weather_no(
            station="EGLC",
            date_tag="2026-12-03",
            market_id="wx_ldn_4ag",
            question="Will the highest temperature in London be 4°C on December 3?",
            ensemble_max_c_members=[10.1, 10.4, 9.8, 10.2],
            no_book=nb,
            volume_usd=8000.0,
            fees_enabled=True,
            fee_type="weather_fees",
            nav_usd=1000.0,
        )
        self.assertIsNotNone(c_4ag)
        self.assertIsNone(
            evaluate_t3a_global_ensemble_weather_no(
                station="EGLC",
                date_tag="2026-12-03",
                market_id="wx_ldn_storm",
                question="Will the highest temperature in London be 4°C on December 3?",
                ensemble_max_c_members=[7.0, 10.0, 11.5, 13.0],  # 6.0C spread > 4.5C veto
                no_book=nb,
                volume_usd=8000.0,
                fees_enabled=True,
                fee_type="weather_fees",
            )
        )
        # KMIA / Miami permanently hard-blocked (D-001)
        self.assertIsNone(
            evaluate_t3a_global_ensemble_weather_no(
                station="KMIA",
                date_tag="2026-12-03",
                market_id="wx_mia_1",
                question="Will the highest temperature in Miami be between 60-61°F on December 3?",
                ensemble_max_c_members=[25.0] * 51,
                no_book=nb,
                volume_usd=8000.0,
                fees_enabled=True,
                fee_type="weather_fees",
            )
        )

    def test_t2e_equity_commodity_parser_vol_and_evaluator(self) -> None:
        self.assertEqual(
            parse_equity_commodity_question("Will Apple (AAPL) close at $355-$360 on the final day of trading of the week of Nov 30 – Dec 4?"),
            ("AAPL", 355.0, 360.0, "UP", True),
        )
        self.assertEqual(
            parse_equity_commodity_question("Will Tesla (TSLA) close above $480 on December 3?"),
            ("TSLA", 480.0, None, "UP", True),
        )
        self.assertEqual(
            parse_equity_commodity_question("Will S&P 500 (SPY) hit (LOW) $700 Week of November 30 2026?"),
            ("SPY", 700.0, None, "DOWN", False),
        )
        self.assertEqual(
            parse_equity_commodity_question("Will Gold (XAUUSD) hit (LOW) $3,400 Week of November 30 2026?"),
            ("XAU", 3400.0, None, "DOWN", False),
        )
        self.assertEqual(
            parse_equity_commodity_question("Will Netflix (NFLX) close at <$20 on the final day of trading?"),
            ("NFLX", 20.0, None, "DOWN", True),
        )
        # Reject non-price corporate/market-cap/Up-or-Down markets
        self.assertIsNone(parse_equity_commodity_question("Will Nvidia's Market Cap hit $5T in 2026?"))
        self.assertIsNone(parse_equity_commodity_question("NVIDIA (NVDA) Up or Down on December 2?"))

        # Realized vol helper
        bars = [(101.0 + (i % 3) * 0.5, 99.0 + (i % 3) * 0.5, 100.0 + ((i % 2) * 0.8)) for i in range(15)]
        rv = compute_parkinson_and_cc_vol(bars, annualization_days=252.0)
        self.assertIsNotNone(rv)
        assert rv is not None
        self.assertTrue(0.08 <= rv <= 1.0)

        # Far-OTM SPY barrier NO (`spot=740`, `strike=690`, `vol=0.18`, `tte=2d`) -> strong BUY NO
        nb = _mk_book("spy_no", 0.89, 0.90)
        cand = evaluate_t2e_equity_commodity_iv_no(
            market_id="eq_spy_1",
            ticker="SPY",
            question="Will S&P 500 (SPY) hit (LOW) $690 Week of November 30 2026?",
            spot=740.0,
            strike=690.0,
            vol_annual=0.18,
            tte_days=2.0,
            direction="DOWN",
            is_expiry_digital=False,
            no_book=nb,
            volume_usd=25000.0,
            fees_enabled=True,
            fee_type="finance_prices_fees",
            nav_usd=1000.0,
            expiry_date_tag="2026-12-04",
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], "T2E_EQUITY_COMMODITY_IV_NO")
        self.assertEqual(cand["cluster_id"], "EQ_IV:SPY:2026-12-04")
        self.assertGreater(cand["p_model"], 0.98)

    def test_t2g_altcoin_parser_and_conservative_vol_evaluator(self) -> None:
        self.assertEqual(
            parse_altcoin_question("Will the price of Solana be between $70 and $80 on December 4?"),
            ("SOL", 70.0, 80.0, "UP", True),
        )
        self.assertEqual(
            parse_altcoin_question("Will the price of XRP be above $0.90 on December 4?"),
            ("XRP", 0.90, None, "UP", True),
        )
        self.assertEqual(
            parse_altcoin_question("Will XRP dip to $0.65 on December 3?"),
            ("XRP", 0.65, None, "DOWN", False),
        )
        # Word-boundary guard: "solution" / "suite" must NOT match SOL / SUI
        self.assertIsNone(parse_altcoin_question("Will the climate solution cost above $100 by Dec 5?"))
        self.assertIsNone(parse_altcoin_question("XRP Up or Down - December 2, 12:00PM-4:00PM ET"))

        # Far-OTM SOL downside dip (`spot=140`, `strike=80`, `tte=1.5d`) -> BUY NO at 90c
        nb = _mk_book("sol_no", 0.89, 0.90)
        cand = evaluate_t2g_altcoin_conservative_vol_no(
            market_id="alt_sol_1",
            asset="SOL",
            question="Will Solana dip to $80 on December 3?",
            spot=140.0,
            strike=80.0,
            rv_annual=0.75,
            eth_iv_atm=0.65,
            tte_days=1.5,
            direction="DOWN",
            is_expiry_digital=False,
            no_book=nb,
            volume_usd=15000.0,
            fees_enabled=True,
            fee_type="crypto_fees",
            nav_usd=1000.0,
            expiry_date_tag="2026-12-03",
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], "T2G_ALTCOIN_CONSERVATIVE_VOL_NO")
        self.assertEqual(cand["cluster_id"], "ALT_IV:SOL:2026-12-03")
        # Conservative vol floor = max(0.65*1.20=0.78, 0.75*1.12=0.84, 0.55) = 0.84
        self.assertAlmostEqual(cand["sigma_eff"], 0.84, places=4)

    def test_e2e_shadow_cycle_t2c_14d_cap_and_new_track_signals(self) -> None:
        now_ts = 1_796_200_000.0
        # 2026-12-04T12:00:00Z (~2d from now_ts)
        end_2d = "2026-12-04T12:00:00Z"
        end_10d = "2026-12-12T12:00:00Z"
        end_25d = "2026-12-27T12:00:00Z"
        end_60d = "2027-01-31T12:00:00Z"

        wx_ev = {
            "id": "ev_ldn",
            "title": "Highest temperature in London on December 4?",
            "markets": [{
                "id": "m_wx_ldn", "conditionId": "c_wx_ldn",
                "question": "Will the highest temperature in London be 4°C on December 4?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["wy", "wn"]',
                "outcomePrices": '["0.12", "0.88"]',
                "volumeNum": 12000.0, "feesEnabled": True, "feeType": "weather_fees",
                "endDate": end_2d, "closed": False,
            }],
        }
        eq_ev = {
            "id": "ev_spy",
            "title": "What will S&P 500 (SPY) hit Week of November 30 2026?",
            "markets": [{
                "id": "m_eq_spy", "conditionId": "c_eq_spy",
                "question": "Will S&P 500 (SPY) hit (LOW) $690 Week of November 30 2026?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["ey", "en"]',
                "outcomePrices": '["0.10", "0.90"]',
                "volumeNum": 20000.0, "feesEnabled": True, "feeType": "finance_prices_fees",
                "endDate": end_2d, "closed": False,
            }],
        }
        alt_ev = {
            "id": "ev_sol",
            "title": "What price will Solana hit on December 4?",
            "markets": [{
                "id": "m_alt_sol", "conditionId": "c_alt_sol",
                "question": "Will Solana dip to $80 on December 4?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["ay", "an"]',
                "outcomePrices": '["0.10", "0.90"]',
                "volumeNum": 18000.0, "feesEnabled": True, "feeType": "crypto_fees",
                "endDate": end_2d, "closed": False,
            }],
        }
        # 25d interior ladder rung -> MUST be rejected by T2C's 14d cap in arena!
        long_lad_ev = {
            "id": "ev_lad_long",
            "title": "Geopolitical ceasefire by ...?",
            "markets": [
                {"id": "l1", "question": "By Dec 12?", "outcomes": '["Yes","No"]', "clobTokenIds": '["ly1","ln1"]', "volumeNum": 20000.0, "feesEnabled": False, "endDate": end_10d},
                {"id": "l2", "question": "By Dec 27?", "outcomes": '["Yes","No"]', "clobTokenIds": '["ly2","ln2"]', "volumeNum": 20000.0, "feesEnabled": False, "endDate": end_25d},
                {"id": "l3", "question": "By Jan 31?", "outcomes": '["Yes","No"]', "clobTokenIds": '["ly3","ln3"]', "volumeNum": 20000.0, "feesEnabled": False, "endDate": end_60d},
            ],
        }

        gwx_cands = select_global_weather_candidate_markets([wx_ev])
        eq_cands = select_equity_commodity_candidate_markets([eq_ev], now_ts)
        alt_cands = select_altcoin_iv_candidate_markets([alt_ev], now_ts)
        self.assertEqual(len(gwx_cands), 1)
        self.assertEqual(len(eq_cands), 1)
        self.assertEqual(len(alt_cands), 1)

        books = {
            "wy": _mk_book("wy", 0.11, 0.13), "wn": _mk_book("wn", 0.87, 0.88),
            "ey": _mk_book("ey", 0.09, 0.11), "en": _mk_book("en", 0.89, 0.90),
            "ay": _mk_book("ay", 0.09, 0.11), "an": _mk_book("an", 0.89, 0.90),
            "ly1": _mk_book("ly1", 0.19, 0.21), "ln1": _mk_book("ln1", 0.79, 0.81),
            "ly2": _mk_book("ly2", 0.20, 0.22), "ln2": _mk_book("ln2", 0.78, 0.80),
            "ly3": _mk_book("ly3", 0.59, 0.61), "ln3": _mk_book("ln3", 0.39, 0.41),
        }

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap={"ETH": {"spot": 3200.0, "options": [(2.0, 3200.0, 0.65)]}},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                ladder_events=[long_lad_ev],
                global_weather_ens={"EGLC": {"2026-12-04": [11.0 + (i % 7) * 0.1 for i in range(51)]}},
                equity_vol_snap={"SPY": {"spot": 740.0, "vol_annual": 0.18}},
                altcoin_vol_snap={"SOL": {"spot": 140.0, "rv_annual": 0.72}},
                global_weather_markets=gwx_cands,
                equity_markets=eq_cands,
                altcoin_markets=alt_cands,
            )

            # All 3 new tracks opened 1 position each; 25d ladder was blocked from T2C!
            self.assertEqual(len(arena.state["tracks"]["T3A_GLOBAL_ENSEMBLE_WEATHER_NO"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T2E_EQUITY_COMMODITY_IV_NO"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T2G_ALTCOIN_CONSERVATIVE_VOL_NO"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["open_positions"]), 0)

            # All 3 new tracks emitted live graduated signals into isolated JSONL
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists())
            emitted_tracks = {json.loads(ln)["track_id"] for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()}
            self.assertEqual(
                emitted_tracks,
                {"T3A_GLOBAL_ENSEMBLE_WEATHER_NO", "T2E_EQUITY_COMMODITY_IV_NO", "T2G_ALTCOIN_CONSERVATIVE_VOL_NO"},
            )

    def test_graduation_evaluator_promotes_new_tracks_at_20_clusters_and_permission_gate_clean(self) -> None:
        now_ts = 1_796_200_000.0
        tracks = {}
        for tid, pref in (
            ("T3A_GLOBAL_ENSEMBLE_WEATHER_NO", "WX_ENS:EGLC"),
            ("T2E_EQUITY_COMMODITY_IV_NO", "EQ_IV:SPY"),
            ("T2G_ALTCOIN_CONSERVATIVE_VOL_NO", "ALT_IV:SOL"),
        ):
            rows = []
            for i in range(21):
                win = (i % 7) != 0
                pnl = 4.20 if win else -2.00
                rows.append({
                    "cluster_id": f"{pref}:2026-12-{i+1:02d}",
                    "market_id": f"M_{tid}_{i}",
                    "outcome": 1.0 if win else 0.0,
                    "p_model": 0.94 if win else 0.78,
                    "entry_px": 0.88 if win else 0.76,
                    "realized_pnl_usd": pnl,
                    "realized_pnl_15x_usd": pnl - 0.15,
                })
            tracks[tid] = {"open_positions": {}, "resting_quotes": {}, "closed_trades": rows}

        rep = evaluate_barbell_tournament_graduation(
            {"started_ts": now_ts - 96 * 3600, "updated_ts": now_ts - 30, "tracks": tracks},
            now_ts=now_ts,
        )
        self.assertEqual(
            set(rep["ready_tracks"]),
            {"T3A_GLOBAL_ENSEMBLE_WEATHER_NO", "T2E_EQUITY_COMMODITY_IV_NO", "T2G_ALTCOIN_CONSERVATIVE_VOL_NO"},
        )

        # Zero-Trust PermissionGate check across all modified files
        gate = PermissionGate()
        ok, viols = gate.inspect_candidate_diff(
            changed_files=[
                "src/directional_alpha/barbell_shadow_strategies.py",
                "scripts/barbell_shadow_arena.py",
                "scripts/evaluate_barbell_graduation.py",
                "src/polymarket_research/sleeve_registry.py",
                "src/polymarket_research/tournament_graduation_evaluator.py",
                "src/polymarket_research/graduated_tournament_live_executor.py",
                "tests/test_pcl049_barbell_expansion_tracks.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok, f"PermissionGate rejected PCL-049 files: {viols}")


if __name__ == "__main__":
    unittest.main()
