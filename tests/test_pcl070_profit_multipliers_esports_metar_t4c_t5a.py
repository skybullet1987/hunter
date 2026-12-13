"""
PCL-070 (v14.26) Verification Suite — High-EV Live Profit Multipliers:
  1. T3E Global METAR expansion (+7 verified aviationweather.gov airports: ZUUU, RCSS, KSFO,
     ZGSZ, ZUCK, ZSQD, WMKK), fail-closed official Gamma `resolutionSource` ICAO verification
     (blocking HKO / KMIA / unverified airports), and `METAR_POST_PEAK_COOLING_MAKER_NO` (`0%` Maker).
  2. T4C `0%`-fee `POST_ONLY_MAKER` fallback unlocking `crypto_fees_v2` Deribit IV-smile edge
     across all 6 Deribit assets (`quote_ttl_sec=300s`).
  3. T4G Esports BO3 exact asymmetric Map 1 + Map 2 math (`P(Over 2.5) > 0.50` possible!),
     `MAP2_WINNER`, no-arbitrage consistency guard, and `0%`-fee `POST_ONLY_MAKER` fallback.
  4. T4G Esports BO5 (`Valorant`/`LoL`/`Dota2`/`CS2`) exact inversion (`invert_bo5_match_prob`),
     O/U 3.5 / 4.5, ±1.5 / ±2.5 handicaps with fail-closed team-name polarity verification.
  5. T5H Post-Map-1 score-independent exact identity anchored on tight liquid Map 2 Winner
     (`P(Over 2.5) == 1 - p_m2_winner`, `P(Winner -1.5) == p_m2_winner`), `fetch_gamma_esports_bo3_events`
     pregame + in-play BO3 separation (`include_inplay_max`), and live executor E2E acceptance (`allow_inplay=True`).
  6. T5A 9-category `WEEK`+`MONTH` specialist expansion (`vol <= $25M`, `<= 12h`), `T2C`/`T2E`
     `order_version` propagation, live config promotion (`T2B` out, `T2C`+`T2E`+`T5H` in),
     `PermissionGate` envelope clean, and pure LF (`0` CRLF).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import tests  # noqa: F401, E402
import barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import (
    GLOBAL_WEATHER_STATIONS,
    L2BookSnapshot,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t4c_midrange_deribit_iv_skew,
    evaluate_t4g_esports_bo3_math_rv,
    evaluate_t4g_esports_bo5_math_rv,
    invert_bo5_match_prob,
)
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)


def _mk_book(tok: str, bid: float, ask: float, ts: float, *, bid_sz: float = 400.0, ask_sz: float = 400.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, bid_sz)], asks=[(ask, ask_sz)], ts=ts)


def _mk_pair_books(yt: str, nt: str, y_bid: float, y_ask: float, ts: float, *, bid_sz: float = 400.0, ask_sz: float = 400.0) -> Dict[str, L2BookSnapshot]:
    n_bid = round(max(0.001, 1.0 - y_ask), 4)
    n_ask = round(min(0.999, 1.0 - y_bid), 4)
    return {
        yt: _mk_book(yt, y_bid, y_ask, ts, bid_sz=bid_sz, ask_sz=ask_sz),
        nt: _mk_book(nt, n_bid, n_ask, ts, bid_sz=bid_sz, ask_sz=ask_sz),
    }


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


class TestPCL070ProfitMultipliers(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. T3E: +7 Verified METAR Airports, resolutionSource Guard & Cooling Maker
    # ------------------------------------------------------------------
    def test_01_t3e_global_metar_7_airports_oracle_guard_and_cooling_maker(self) -> None:
        new_7 = ("ZUUU", "RCSS", "KSFO", "ZGSZ", "ZUCK", "ZSQD", "WMKK")
        for st in new_7:
            self.assertIn(st, GLOBAL_WEATHER_STATIONS, f"Missing {st} in GLOBAL_WEATHER_STATIONS")
            self.assertIn(st, bsa._STATIC_STATION_TZ_OFFSETS, f"Missing {st} in _STATIC_STATION_TZ_OFFSETS")
        self.assertIn("resolutionSource", bsa._SLIM_MARKET_KEYS)

        now_ts = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc).timestamp()  # 18:00 UTC+8 in Taipei/Chengdu
        # Verify fetch_metar_station_obs requests all 7 new airports and NEVER KMIA or HKO
        seen_urls: List[str] = []
        def _fake_metar_http(url: str, timeout: float = 10.0) -> Any:
            seen_urls.append(url)
            return []
        with mock.patch.object(bsa, "_http_json", side_effect=_fake_metar_http):
            bsa.fetch_metar_station_obs(bsa._STATIC_STATION_TZ_OFFSETS, now_ts)
        joined = " ".join(seen_urls)
        for st in new_7:
            self.assertIn(st, joined)
        self.assertNotIn("KMIA", joined)
        self.assertNotIn("HKO", joined)

        # Cooling NO Maker fallback: ask = 0.968 (> max_ask=0.955 -> taker blocked), bid = 0.940 -> POST_ONLY_MAKER fires!
        c_cool = evaluate_t3e_live_metar_weather_lock(
            station="RCSS",
            date_tag="2026-12-06",
            market_id="M_RCSS_COOL",
            question="Will the highest temperature in Taipei be 24°C on December 6?",
            local_obs_max_c=21.0,
            latest_temp_c=19.0,
            local_hour=18.0,
            obs_count=8,
            no_book=_mk_book("N_RCSS", 0.940, 0.968, now_ts),
            yes_book=_mk_book("Y_RCSS", 0.032, 0.060, now_ts),
            volume_usd=15000.0,
            fees_enabled=False,
            fee_type="zero_fees",
            min_local_hour=9.0,
            is_today=True,
        )
        self.assertIsNotNone(c_cool)
        self.assertEqual(c_cool["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_cool["sub_engine"], "METAR_POST_PEAK_COOLING_MAKER_NO")
        self.assertEqual(c_cool["side"], "NO")
        self.assertAlmostEqual(c_cool["quote_ttl_sec"], 1200.0, places=1)
        self.assertGreaterEqual(c_cool["edge_bps"], 150.0)

        # Arena fail-closed resolutionSource verification:
        #   - M_RCSS_OK (`ids=RCSS`) -> passes & emits live POST_ONLY_MAKER with quote_ttl_sec=1200.0
        #   - M_HKO_BAD (`hko.gov.hk`) -> REJECTED even if an obs existed
        #   - M_UNVER_BAD (`ids=RCTP` not in GLOBAL_WEATHER_STATIONS) -> REJECTED (never maps Taipei alias to RCSS!)
        m_rcss = {
            "id": "M_RCSS_OK", "conditionId": "C_RCSS",
            "question": "Will the highest temperature in Taipei be 24°C on December 6?",
            "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=RCSS",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_R1", "N_R1"]',
            "volumeNum": 15000.0, "endDate": "2026-12-06T23:59:00Z",
        }
        m_hko = {
            "id": "M_HKO_BAD", "conditionId": "C_HKO",
            "question": "Will the highest temperature in Hong Kong be 24°C on December 6?",
            "resolutionSource": "https://www.hko.gov.hk/en/wxinfo/currwx/current.htm",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_HK", "N_HK"]',
            "volumeNum": 15000.0, "endDate": "2026-12-06T23:59:00Z",
        }
        m_wrong_icao = {
            "id": "M_RCTP_BAD", "conditionId": "C_RCTP",
            "question": "Will the highest temperature in Taipei be 24°C on December 6?",
            "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=RCTP",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_RC", "N_RC"]',
            "volumeNum": 15000.0, "endDate": "2026-12-06T23:59:00Z",
        }
        books = {}
        books.update(_mk_pair_books("Y_R1", "N_R1", 0.032, 0.060, now_ts))
        books.update(_mk_pair_books("Y_HK", "N_HK", 0.032, 0.060, now_ts))
        books.update(_mk_pair_books("Y_RC", "N_RC", 0.032, 0.060, now_ts))
        metar_obs = {
            "RCSS": {"2026-12-06": {"max_c": 21.0, "latest_c": 19.0, "local_hour": 18.0, "min_local_hour": 9.0, "obs_count": 8, "is_today": True}},
            "HKO": {"2026-12-06": {"max_c": 21.0, "latest_c": 19.0, "local_hour": 18.0, "min_local_hour": 9.0, "obs_count": 8, "is_today": True}},
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                metar_obs=metar_obs,
                metar_weather_markets=[m_rcss, m_hko, m_wrong_icao],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t3e_sigs = [s for s in sigs if s["track_id"] == "T3E_LIVE_METAR_WEATHER_LOCK"]
            self.assertEqual([s["market_id"] for s in t3e_sigs], ["M_RCSS_OK"])
            self.assertEqual(t3e_sigs[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertAlmostEqual(t3e_sigs[0]["quote_ttl_sec"], 1200.0, places=1)

    # ------------------------------------------------------------------
    # 2. T4C: 0%-Fee POST_ONLY_MAKER Fallback Unlocks crypto_fees_v2
    # ------------------------------------------------------------------
    def test_02_t4c_zero_fee_maker_fallback_and_arena_routing(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        # Spot=91500, Strike=90000, IV=0.55, 2d -> p_yes_cons ~ 0.654.
        # YES book 0.600 / 0.625 with crypto_fees_v2 (5% curve):
        #   - Taker eff_ask = 0.6265 + ~0.0117 = 0.6382 -> edge ~ 0.016 < 0.045 -> Taker blocked!
        #   - Maker `0%`-fee at 0.610 -> edge ~ 0.044 >= 0.032 -> POST_ONLY_MAKER fires!
        yb = _mk_book("Y_4C", 0.600, 0.625, now_ts)
        nb = _mk_book("N_4C", 0.375, 0.400, now_ts)
        cand = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="M_4C_MKR",
            asset="BTC",
            question="Will Bitcoin be above $90,000 on December 8?",
            spot=91500.0,
            strike=90000.0,
            iv_annual=0.55,
            tte_days=2.0,
            direction="UP",
            yes_book=yb,
            no_book=nb,
            volume_usd=45000.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            expiry_date_tag="2026-12-08",
        )
        self.assertIsNotNone(cand)
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["sub_engine"], "DERIBIT_SMILE_MIDRANGE_MAKER")
        self.assertEqual(cand["side"], "YES")
        self.assertAlmostEqual(cand["quote_ttl_sec"], 300.0, places=1)
        self.assertGreaterEqual(cand["edge_bps"], 320.0)

        # Arena routes POST_ONLY_MAKER to resting_quotes (NOT open_positions) and emits live Maker signal!
        m_4c = {
            "id": "M_4C_MKR", "conditionId": "C_4C",
            "question": "Will Bitcoin be above $90,000 on December 8?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_4C", "N_4C"]',
            "volumeNum": 45000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": datetime.fromtimestamp(now_ts + 2.0 * 86400.0, tz=timezone.utc).isoformat(),
        }
        deribit_snap = {"BTC": {"spot": 91500.0, "options": [(2.0, 90000.0, 0.55), (2.0, 88000.0, 0.56), (2.0, 92000.0, 0.54)]}}
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books={"Y_4C": yb, "N_4C": nb}, deribit_snap=deribit_snap,
                espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_ladder_markets=[m_4c],
            )
            tr_4c = arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]
            self.assertEqual(len(tr_4c["open_positions"]), 0)
            self.assertIn("4C_Q_M_4C_MKR_YES", tr_4c["resting_quotes"])
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t4c_sigs = [s for s in sigs if s["track_id"] == "T4C_MIDRANGE_DERIBIT_IV_SKEW"]
            self.assertEqual(len(t4c_sigs), 1)
            self.assertEqual(t4c_sigs[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertAlmostEqual(t4c_sigs[0]["quote_ttl_sec"], 300.0, places=1)

    # ------------------------------------------------------------------
    # 3. T4G: BO3 Asymmetric Map 1 + Map 2 Math & 0%-Fee Maker Fallback
    # ------------------------------------------------------------------
    def test_03_t4g_bo3_asymmetric_map1_map2_and_maker_fallback(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        # Team A picks Map 1 (p1=0.68), Team B picks Map 2 (p2=0.34), Match P=0.52.
        # Symmetric 2q(1-q) <= 0.50 ALWAYS! Asymmetric Over 2.5 = 0.68*0.66 + 0.32*0.34 = 0.5576!
        # Over 2.5 book: 0.51 / 0.53 with sports_fees_v3 (5%):
        #   - Taker eff_ask ~ 0.532 + 0.0124 = 0.5444 -> edge = 0.0132 < 0.035 -> Taker blocked!
        #   - Maker `0%`-fee at 0.52 -> edge = 0.0376 >= 0.025 -> BO3_ASYM_TOTAL_OVER_2_5_MAKER fires!
        yb = _mk_book("Y_O25", 0.51, 0.53, now_ts)
        nb = _mk_book("N_O25", 0.47, 0.49, now_ts)
        c_asym = evaluate_t4g_esports_bo3_math_rv(
            event_id="EV_ASYM", match_p_team0=0.52, sub_market_type="TOTAL_OVER_2_5",
            market_id="M_O25", question="Total Maps O/U 2.5",
            yes_book=yb, no_book=nb, volume_usd=10000.0,
            fees_enabled=True, fee_type="sports_fees_v3",
            map1_p_team0=0.68, map2_p_team0=0.34,
        )
        self.assertIsNotNone(c_asym)
        self.assertTrue(c_asym["bo3_asym_used"])
        self.assertEqual(c_asym["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_asym["sub_engine"], "BO3_ASYM_TOTAL_OVER_2_5_MAKER")
        self.assertEqual(c_asym["side"], "YES")
        self.assertAlmostEqual(c_asym["p_model"], 0.5576, places=4)
        self.assertGreaterEqual(c_asym["limit_px"], yb.best_bid - 1e-9)

        # Buried-quote guard: when best_bid (0.54) already exceeds p_true - maker_min_edge (0.5576 - 0.025 = 0.5326),
        # T4G MUST NOT post a buried quote behind L1!
        c_buried = evaluate_t4g_esports_bo3_math_rv(
            event_id="EV_BUR", match_p_team0=0.52, sub_market_type="TOTAL_OVER_2_5",
            market_id="M_O25_BUR", question="Total Maps O/U 2.5",
            yes_book=_mk_book("Y_BUR", 0.54, 0.56, now_ts),
            no_book=_mk_book("N_BUR", 0.44, 0.46, now_ts),
            volume_usd=10000.0, fees_enabled=True, fee_type="sports_fees_v3",
            map1_p_team0=0.68, map2_p_team0=0.34,
        )
        self.assertIsNone(c_buried)

        # Inconsistent (p1=0.90, p2=0.90 => p1*p2=0.81 vs match_p=0.52!) MUST fail consistency guard & fall back to symmetric!
        c_bad_asym = evaluate_t4g_esports_bo3_math_rv(
            event_id="EV_BAD", match_p_team0=0.52, sub_market_type="TOTAL_OVER_2_5",
            market_id="M_O25_B", question="Total Maps O/U 2.5",
            yes_book=yb, no_book=nb, volume_usd=10000.0,
            fees_enabled=True, fee_type="sports_fees_v3",
            map1_p_team0=0.90, map2_p_team0=0.90,
        )
        # Symmetric fallback gives P(Under 2.5) ~ 0.5004 (bo3_asym_used == False) vs NO bid 0.47 -> flips side from YES to NO!
        self.assertIsNotNone(c_bad_asym)
        self.assertFalse(c_bad_asym["bo3_asym_used"])
        self.assertEqual(c_bad_asym["side"], "NO")

        # MAP2_WINNER is supported directly
        c_m2 = evaluate_t4g_esports_bo3_math_rv(
            event_id="EV_M2", match_p_team0=0.65, sub_market_type="MAP2_WINNER",
            market_id="M_MAP2", question="Map 2 Winner",
            yes_book=_mk_book("YM2", 0.54, 0.56, now_ts),
            no_book=_mk_book("NM2", 0.44, 0.46, now_ts),
            volume_usd=8000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c_m2)
        self.assertEqual(c_m2["side"], "YES")
        self.assertFalse(c_m2["bo3_asym_used"])

    # ------------------------------------------------------------------
    # 4. T4G: BO5 Math Inversion, Sub-Markets & Polarity Verification
    # ------------------------------------------------------------------
    def test_04_t4g_bo5_inversion_and_polarity_guard(self) -> None:
        # Round-trip & symmetry accuracy of invert_bo5_match_prob
        for p in (0.10, 0.25, 0.50, 0.68256, 0.85, 0.95):
            q = invert_bo5_match_prob(p)
            self.assertIsNotNone(q)
            p_rec = (q ** 3) * (10.0 - 15.0 * q + 6.0 * q * q)
            self.assertAlmostEqual(p_rec, p, places=5)
            q_comp = invert_bo5_match_prob(1.0 - p)
            self.assertAlmostEqual(q + q_comp, 1.0, places=5)
        self.assertAlmostEqual(invert_bo5_match_prob(0.68256), 0.60, places=4)

        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        pregame_iso = datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).isoformat()
        # For P_bo5 = 0.68256 => q = 0.60:
        #   - TOTAL_OVER_3_5 = 3*0.6*0.4 = 0.7200
        #   - TOTAL_OVER_4_5 = 6*0.36*0.16 = 0.3456
        #   - HANDICAP_TEAM0_MINUS_1_5 = 0.216*(4-1.8) = 0.4752
        #   - HANDICAP_TEAM0_MINUS_2_5 = 0.2160
        c_o35 = evaluate_t4g_esports_bo5_math_rv(
            event_id="EV_BO5", match_p_team0=0.68256, sub_market_type="TOTAL_OVER_3_5",
            market_id="M_O35", question="Total Maps O/U 3.5",
            yes_book=_mk_book("YO35", 0.66, 0.68, now_ts),
            no_book=_mk_book("NO35", 0.32, 0.34, now_ts),
            volume_usd=12000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c_o35)
        self.assertAlmostEqual(c_o35["p_model"], 0.7200, places=3)
        self.assertEqual(c_o35["execution_mode"], "POST_ONLY_MAKER")

        # Arena BO5 E2E with REVERSED outcomes on -1.5 handicap (TeamB is outcomes[0] with +1.5, TeamA is outcomes[1] with -1.5!)
        # TeamA has q=0.60 -> P(TeamA -1.5) = 0.4752 -> P(TeamB +1.5) = 1 - 0.4752 = 0.5248!
        # Misprice TeamB +1.5 (outcomes[0]) at 0.46/0.48 -> BUY YES on TeamB +1.5!
        ev_bo5 = {
            "id": "EV_VAL_BO5", "title": "Valorant: Sentinels vs Fnatic (BO5)",
            "_series_format": "bo5", "_is_inplay": False,
            "markets": [
                {
                    "id": "M_ML_5", "sportsMarketType": "moneyline",
                    "question": "Sentinels vs Fnatic", "gameStartTime": pregame_iso,
                    "endDate": pregame_iso, "outcomes": '["Sentinels", "Fnatic"]',
                    "clobTokenIds": '["Y_ML5", "N_ML5"]', "volumeNum": 25000.0,
                    "feesEnabled": True, "feeType": "sports_fees_v3",
                },
                {
                    "id": "M_HC_REV", "sportsMarketType": "map_handicap",
                    "question": "Map Handicap: Sentinels (-1.5) vs Fnatic (+1.5)", "gameStartTime": pregame_iso,
                    "endDate": pregame_iso, "outcomes": '["Fnatic", "Sentinels"]',  # REVERSED!
                    "clobTokenIds": '["Y_HC5", "N_HC5"]', "volumeNum": 10000.0,
                    "feesEnabled": True, "feeType": "sports_fees_v3",
                },
                {
                    "id": "M_HC_AMBIG", "sportsMarketType": "map_handicap",
                    "question": "Map Handicap: Alpha (-2.5) vs Beta (+2.5)", "gameStartTime": pregame_iso,
                    "endDate": pregame_iso, "outcomes": '["Sentinels", "Fnatic"]',  # Ambiguous team names -> MUST REJECT!
                    "clobTokenIds": '["Y_HCA", "N_HCA"]', "volumeNum": 10000.0,
                },
            ],
        }
        books = {}
        books.update(_mk_pair_books("Y_ML5", "N_ML5", 0.6725, 0.6925, now_ts))  # mid=0.6825 -> q=0.60
        books.update(_mk_pair_books("Y_HC5", "N_HC5", 0.46, 0.48, now_ts))      # Fnatic +1.5 fair = 0.5248
        books.update(_mk_pair_books("Y_HCA", "N_HCA", 0.10, 0.12, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                esports_events=[ev_bo5],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t4g_sigs = [s for s in sigs if s["track_id"] == "T4G_ESPORTS_BO3_MATH_RV"]
            self.assertEqual([s["market_id"] for s in t4g_sigs], ["M_HC_REV"])
            self.assertEqual(t4g_sigs[0]["side"], "YES")
            self.assertAlmostEqual(t4g_sigs[0]["p_side_model"], 0.5248, places=3)
            self.assertEqual(t4g_sigs[0]["execution_mode"], "POST_ONLY_MAKER")

    # ------------------------------------------------------------------
    # 5. T5H: Post-Map-1 Score-Independent Identity & Live Executor E2E
    # ------------------------------------------------------------------
    def test_05_t5h_postmap1_exact_identity_inplay_fetch_and_live_executor(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        inplay_iso = datetime.fromtimestamp(now_ts - 1800.0, tz=timezone.utc).isoformat()
        pregame_iso = datetime.fromtimestamp(now_ts + 5400.0, tz=timezone.utc).isoformat()

        # 5a. fetch_gamma_esports_bo3_events returns pregame BO3+BO5 AND in-play BO3 when include_inplay_max > 0
        raw_evs = [
            {
                "id": "EV_INPLAY_BO3", "title": "Counter-Strike: NIP vs Legacy (BO3)",
                "markets": [
                    {"id": "M_IP_ML", "sportsMarketType": "moneyline", "question": "NIP vs Legacy", "gameStartTime": inplay_iso, "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_IML", "N_IML"]'},
                    {"id": "M_IP_M1", "sportsMarketType": "child_moneyline", "question": "Map 1 Winner", "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_IM1", "N_IM1"]'},
                    {"id": "M_IP_M2", "sportsMarketType": "child_moneyline", "question": "Map 2 Winner", "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_IM2", "N_IM2"]'},
                    {"id": "M_IP_O25", "sportsMarketType": "totals", "question": "Total Maps O/U 2.5", "outcomes": '["Over", "Under"]', "clobTokenIds": '["Y_IO25", "N_IO25"]'},
                ],
            },
            {
                "id": "EV_PRE_BO5", "title": "Valorant: PRX vs Gen.G (BO5)",
                "markets": [
                    {"id": "M_P5_ML", "sportsMarketType": "moneyline", "question": "PRX vs Gen.G", "gameStartTime": pregame_iso, "outcomes": '["PRX", "Gen.G"]', "clobTokenIds": '["Y_P5ML", "N_P5ML"]'},
                    {"id": "M_P5_O35", "sportsMarketType": "totals", "question": "Total Maps O/U 3.5", "outcomes": '["Over", "Under"]', "clobTokenIds": '["Y_P5O", "N_P5O"]'},
                ],
            },
        ]
        with mock.patch.object(bsa, "_http_json", return_value=raw_evs):
            got_default = bsa.fetch_gamma_esports_bo3_events(now_ts, max_events=5)
            got_with_ip = bsa.fetch_gamma_esports_bo3_events(now_ts, max_events=5, include_inplay_max=2)
        self.assertEqual([e["id"] for e in got_default], ["EV_PRE_BO5"])
        self.assertEqual([e["id"] for e in got_with_ip], ["EV_PRE_BO5", "EV_INPLAY_BO3"])
        self.assertTrue(got_with_ip[1]["_is_inplay"])
        self.assertEqual(got_with_ip[0]["_series_format"], "bo5")

        # 5b. Mid-Map-2 live state (NIP won Map 1 -> m1_mid = 0.99; Legacy leads Map 2 -> NIP Map 2 = 0.165):
        #   Exact score-independent identities:
        #     - P(Over 2.5) == 1 - 0.165 = 0.835! Mispriced at 0.77 / 0.79 -> BUY YES Over 2.5!
        #     - P(NIP -1.5) == 0.165! Mispriced at 0.21 / 0.23 -> BUY NO (i.e. Legacy +1.5) at 0.77/0.79!
        ev_live = {
            "id": "EV_NIP_LEG", "title": "Counter-Strike: NIP vs Legacy (BO3)",
            "_series_format": "bo3", "_is_inplay": True,
            "markets": [
                {"id": "M_ML", "sportsMarketType": "moneyline", "question": "NIP vs Legacy", "gameStartTime": inplay_iso, "endDate": inplay_iso, "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_ML", "N_ML"]', "volumeNum": 500000.0},
                {"id": "M_M1", "sportsMarketType": "child_moneyline", "question": "Map 1 Winner", "gameStartTime": inplay_iso, "endDate": inplay_iso, "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_M1", "N_M1"]', "volumeNum": 200000.0},
                {"id": "M_M2", "sportsMarketType": "child_moneyline", "question": "Map 2 Winner", "gameStartTime": inplay_iso, "endDate": inplay_iso, "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_M2", "N_M2"]', "volumeNum": 150000.0},
                {"id": "M_O25", "sportsMarketType": "totals", "question": "NIP vs Legacy: Total Maps O/U 2.5", "gameStartTime": inplay_iso, "endDate": inplay_iso, "outcomes": '["Over", "Under"]', "clobTokenIds": '["Y_O25", "N_O25"]', "volumeNum": 50000.0},
                {"id": "M_HC", "sportsMarketType": "map_handicap", "question": "Map Handicap: NIP (-1.5) vs Legacy (+1.5)", "gameStartTime": inplay_iso, "endDate": inplay_iso, "outcomes": '["NIP", "Legacy"]', "clobTokenIds": '["Y_HC", "N_HC"]', "volumeNum": 40000.0},
            ],
        }
        books = {}
        books.update(_mk_pair_books("Y_ML", "N_ML", 0.56, 0.58, now_ts))
        books.update(_mk_pair_books("Y_M1", "N_M1", 0.985, 0.995, now_ts))  # Map 1 settled -> NIP won
        books.update(_mk_pair_books("Y_M2", "N_M2", 0.155, 0.175, now_ts))  # Map 2 mid = 0.165 (tight 2c spread!)
        books.update(_mk_pair_books("Y_O25", "N_O25", 0.77, 0.79, now_ts))  # Fair = 0.835 -> +550 bps Maker!
        books.update(_mk_pair_books("Y_HC", "N_HC", 0.21, 0.23, now_ts))    # NIP -1.5 fair = 0.165 -> NO fair = 0.835!

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                esports_events=[ev_live],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5h_sigs = [s for s in sigs if s["track_id"] == "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"]
            by_mid = {s["market_id"]: s for s in t5h_sigs}
            self.assertEqual(set(by_mid.keys()), {"M_O25", "M_HC"})
            self.assertEqual(by_mid["M_O25"]["side"], "YES")
            self.assertAlmostEqual(by_mid["M_O25"]["p_side_model"], 0.835, places=3)
            self.assertEqual(by_mid["M_HC"]["side"], "NO")
            self.assertAlmostEqual(by_mid["M_HC"]["p_side_model"], 0.835, places=3)
            for s in t5h_sigs:
                self.assertTrue(s.get("allow_inplay"))
                self.assertNotIn("game_start_ts", s)  # Must NOT carry past game_start_ts (would cancel quote!)
                self.assertGreater(s["end_ts"], now_ts + 3600.0)
                self.assertLessEqual(s["tte_days"], 0.25)
                self.assertEqual(s["execution_mode"], "POST_ONLY_MAKER")

            # Verify live fair probs sidecar recorded BOTH markets
            fp_doc = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(fp_doc["markets"]["M_O25"]["p_yes"], 0.835, places=3)
            self.assertAlmostEqual(fp_doc["markets"]["M_HC"]["p_yes"], 0.165, places=3)

            # 5c. E2E check: live graduated tournament executor ACCEPTS & posts resting quote for T5H Post-Map-1!
            from tests.test_r1_r2_graduated_bridge_and_scenario_wall import _mk_stub_harv
            harv, _ = _mk_stub_harv(
                now_ts=now_ts,
                dry_run=True,
                rb_cfg={
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": ["T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"],
                    "graduated_wave1_allowed_barbell_tracks": ["T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"],
                    "wave2_deferred_barbell_tracks": [],
                },
            )
            sig_live = dict(by_mid["M_O25"])
            sig_live["_override_book"] = {
                "bids": [{"price": "0.77", "size": "200"}],
                "asks": [{"price": "0.79", "size": "200"}],
                "_ws_ts": now_ts,
            }
            res_exec = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts, signals_override=[sig_live])
            self.assertEqual(res_exec["active_quotes"], 1)

    # ------------------------------------------------------------------
    # 6. T5A 9-Category WEEK+MONTH, T2C/T2E order_version, Config & Hygiene
    # ------------------------------------------------------------------
    def test_06_t5a_9cat_t2c_t2e_order_version_config_and_hygiene(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        seen_lb_urls: List[str] = []
        cid_fresh = "0x" + "1" * 64
        cid_stale = "0x" + "2" * 64

        def _fake_t5a(url: str, timeout: float = 7.0) -> Any:
            if "/v2/leaderboard" in url:
                seen_lb_urls.append(url)
                if "category=SPORTS" in url and "time_period=WEEK" in url:
                    return {
                        "data": [
                            {"user_id": "0xsharp1", "pnl": 12000.0, "volume": 60000.0},
                            {"user_id": "0xsharp2", "pnl": 15000.0, "volume": 80000.0},
                            # Huge MM ($40M > $25M cap) MUST be excluded!
                            {"user_id": "0xmmhuge", "pnl": 4000000.0, "volume": 40_000_000.0},
                        ]
                    }
                return {"data": []}
            if "/v2/activity?user=0xsharp" in url:
                return {
                    "data": [
                        {"timestamp": now_ts - 3600.0, "side": "BUY", "condition_id": cid_fresh, "usdc_size": 300.0, "price": 0.45, "outcome": "Yes"},
                        # 16h old (> 12h cutoff) MUST be excluded!
                        {"timestamp": now_ts - 16.0 * 3600.0, "side": "BUY", "condition_id": cid_stale, "usdc_size": 500.0, "price": 0.45, "outcome": "Yes"},
                    ]
                }
            return {"data": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_t5a):
            cohorts = bsa.fetch_smart_money_cohort_signals(now_ts)
        for cat in ("SPORTS", "CRYPTO", "WEATHER", "FINANCE", "POLITICS", "ECONOMICS", "TECH", "CULTURE", "OVERALL"):
            self.assertTrue(any(f"category={cat}&time_period=WEEK" in u for u in seen_lb_urls), f"Missing {cat} WEEK")
            self.assertTrue(any(f"category={cat}&time_period=MONTH" in u for u in seen_lb_urls), f"Missing {cat} MONTH")
        self.assertIn(cid_fresh, cohorts)
        self.assertNotIn(cid_stale, cohorts)
        self.assertEqual(cohorts[cid_fresh]["n_specialists"], 2)

        # Verify T2C & T2E live signal emission includes explicit `order_version`!
        m_btc = {
            "id": "M_T2C_V3", "conditionId": "C_2C_V3",
            "question": "Will Bitcoin be above $135,000 on December 10?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y2CV", "N2CV"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "positionIds": ["111", "222"],  # Exchange V3!
            "endDate": datetime.fromtimestamp(now_ts + 4.0 * 86400.0, tz=timezone.utc).isoformat(),
        }
        m_spy = {
            "id": "M_T2E_V2", "conditionId": "C_2E_V2",
            "question": "Will S&P 500 (SPY) hit $720 by December 11?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y2EV", "N2EV"]',
            "volumeNum": 40000.0, "feesEnabled": False, "feeType": "zero_fees",
            "endDate": datetime.fromtimestamp(now_ts + 5.0 * 86400.0, tz=timezone.utc).isoformat(),
        }
        books = {}
        books.update(_mk_pair_books("Y2CV", "N2CV", 0.08, 0.10, now_ts))
        books.update(_mk_pair_books("Y2EV", "N2EV", 0.08, 0.10, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books,
                deribit_snap={"BTC": {"spot": 90000.0, "options": [(4.0, 135000.0, 0.55)]}},
                equity_vol_snap={"SPY": {"spot": 600.0, "vol_annual": 0.16}},
                espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=[m_btc], equity_markets=[m_spy],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            by_tid = {s["track_id"]: s for s in sigs}
            self.assertEqual(by_tid["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["order_version"], 3)
            self.assertEqual(by_tid["T2E_EQUITY_COMMODITY_IV_NO"]["order_version"], 2)

        # Verify live config (PCL-153 v11.0 Dual-Bucket Positive-CLV): 4 verified Positive-CLV tracks active, toxic sleeves OFF, PermissionGate clean!
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        expected_v11 = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertEqual(rb["barbell_graduated_tracks"], expected_v11)
        self.assertEqual(rb["graduated_wave1_allowed_barbell_tracks"], expected_v11)
        for promoted in (
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        ):
            self.assertIn(promoted, bsa.PROMOTED_LIVE_BARBELL_TRACKS)
        # PCL-119/PCL-122: Bleeding esports + slow weekly T2E paused & locked in wave2_deferred_barbell_tracks
        for paused_esp in (
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T2E_EQUITY_COMMODITY_IV_NO",
        ):
            self.assertNotIn(paused_esp, rb["barbell_graduated_tracks"])
            self.assertNotIn(paused_esp, rb["graduated_wave1_allowed_barbell_tracks"])
            self.assertIn(paused_esp, rb["wave2_deferred_barbell_tracks"])
        # Hard-blocked sleeves remain OFF
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["enable_directional_graduated_live"])
        self.assertEqual(rb["graduated_unpromoted_directional_sleeves"], ["P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD"])
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-070 config: {vio_env}")

        # Pure LF hygiene across all PCL-070 touched files
        for rel in (
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "config/polymarket_strategy_and_risk.json",
            "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
            "tests/test_pcl070_profit_multipliers_esports_metar_t4c_t5a.py",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")

    # ------------------------------------------------------------------
    # 7. PCL-071 Live-Monitoring Fixes: Side-Flip Dedup, Dead In-Play Filter,
    #    T5A Balanced PnL*ROI Ranking & Scenario Wall Log Throttle
    # ------------------------------------------------------------------
    def test_07_pcl071_side_flip_dedup_dead_inplay_filter_t5a_balanced_and_sw_throttle(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()

        # 7a. Same-track side-flip replaces stale opposite-side record (no 0.8s cancel churn!)
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._emit_live_graduated_signal(
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                {"signal_id": "SIG_NO_1", "market_id": "7572186", "side": "NO", "p_side_model": 0.30, "limit_px": 0.26},
                now_ts - 60.0,
            )
            arena._emit_live_graduated_signal(
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                {"signal_id": "SIG_YES_2", "market_id": "7572186", "side": "YES", "p_side_model": 0.72, "limit_px": 0.69},
                now_ts,
            )
            rows = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["side"], "YES")
            self.assertEqual(rows[0]["signal_id"], "SIG_YES_2")

        # 7b. Defense-in-depth in executor Phase 2: stale pre-quote opposite-side record from SAME track does NOT cancel!
        from tests.test_r1_r2_graduated_bridge_and_scenario_wall import _mk_stub_harv
        harv, ex = _mk_stub_harv(
            now_ts=now_ts,
            dry_run=True,
            rb_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "graduated_wave1_allowed_barbell_tracks": ["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
                "wave2_deferred_barbell_tracks": [],
            },
        )
        harv._grad_tourn_active_quotes = {
            "7572186": {
                "order_id": "OID_757", "market_id": "7572186", "condition_id": "C_757", "event_id": "EV_757",
                "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR", "side": "YES", "token_id": "TOK_757_Y",
                "limit_px": 0.69, "shares": 6.0, "notional_usd": 4.14, "p_side_model": 0.72,
                "end_ts": now_ts + 7200.0, "quoted_ts": now_ts, "quote_ttl_sec": 900.0,
                "_override_book": {"bids": [{"price": "0.69", "size": "100"}], "asks": [{"price": "0.71", "size": "100"}], "_ws_ts": now_ts + 1.0},
            }
        }
        ex.order_statuses["OID_757"] = {"status": "LIVE", "matched": 0.0}
        stale_opp = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "SIG_NO_OLD", "emitted_ts": now_ts - 60.0, "market_id": "7572186", "side": "NO",
        }
        res_keep = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts + 1.0, signals_override=[stale_opp])
        self.assertEqual(res_keep["active_quotes"], 1)
        self.assertEqual(ex.canceled, [])

        # Newer opposite-side signal emitted AFTER quoted_ts DOES cancel immediately!
        fresh_opp = {
            "source": "BARBELL", "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "SIG_NO_NEW", "emitted_ts": now_ts + 2.0, "market_id": "7572186", "side": "NO",
        }
        res_cxl = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts + 3.0, signals_override=[fresh_opp])
        self.assertEqual(res_cxl["active_quotes"], 0)
        self.assertIn("OID_757", ex.canceled)

        # 7c. fetch_gamma_esports_bo3_events filters ALREADY-FINISHED in-play matches before taking include_inplay_max slots!
        inplay_iso = datetime.fromtimestamp(now_ts - 1800.0, tz=timezone.utc).isoformat()
        raw_ip = [
            {
                "id": "EV_DEAD_2_0", "title": "Counter-Strike: DeadA vs DeadB (BO3)",
                "markets": [
                    {"id": "M_D_ML", "sportsMarketType": "moneyline", "question": "DeadA vs DeadB", "gameStartTime": inplay_iso, "outcomePrices": '["0.9995", "0.0005"]', "outcomes": '["DeadA", "DeadB"]', "clobTokenIds": '["YD1", "ND1"]'},
                    {"id": "M_D_M2", "sportsMarketType": "child_moneyline", "question": "Map 2 Winner", "outcomePrices": '["0.9995", "0.0005"]', "outcomes": '["DeadA", "DeadB"]', "clobTokenIds": '["YD2", "ND2"]'},
                ],
            },
            {
                "id": "EV_M2_DONE", "title": "Counter-Strike: Done1 vs Done2 (BO3)",
                "markets": [
                    {"id": "M_11_ML", "sportsMarketType": "moneyline", "question": "Done1 vs Done2", "gameStartTime": inplay_iso, "outcomePrices": '["0.52", "0.48"]', "outcomes": '["Done1", "Done2"]', "clobTokenIds": '["Y11", "N11"]'},
                    {"id": "M_11_M2", "sportsMarketType": "child_moneyline", "question": "Map 2 Winner", "outcomePrices": '["0.9995", "0.0005"]', "outcomes": '["Done1", "Done2"]', "clobTokenIds": '["Y12", "N12"]'},
                ],
            },
            {
                "id": "EV_LIVE_M2", "title": "Valorant: REJECT vs Fennel (BO3)",
                "markets": [
                    {"id": "M_LV_ML", "sportsMarketType": "moneyline", "question": "REJECT vs Fennel", "gameStartTime": inplay_iso, "outcomePrices": '["0.9175", "0.0825"]', "outcomes": '["REJECT", "Fennel"]', "clobTokenIds": '["YL1", "NL1"]'},
                    {"id": "M_LV_M2", "sportsMarketType": "child_moneyline", "question": "Map 2 Winner", "outcomePrices": '["0.675", "0.325"]', "outcomes": '["REJECT", "Fennel"]', "clobTokenIds": '["YL2", "NL2"]'},
                ],
            },
        ]
        with mock.patch.object(bsa, "_http_json", return_value=raw_ip):
            got_ip = bsa.fetch_gamma_esports_bo3_events(now_ts, max_events=5, include_inplay_max=1)
        self.assertEqual([e["id"] for e in got_ip], ["EV_LIVE_M2"])

        # 7d. T5A balanced PnL*ROI ranking prioritizes $300k sharp over $6k 1-bet dormant wallet!
        polled_users: List[str] = []
        def _fake_t5a_rank(url: str, timeout: float = 7.0) -> Any:
            if "/v2/leaderboard" in url and "category=SPORTS" in url and "time_period=WEEK" in url:
                return {
                    "data": [
                        {"user_id": "0xdormant1", "pnl": 6000.0, "volume": 21000.0},   # roi=0.286, score=1714
                        {"user_id": "0xdormant2", "pnl": 7000.0, "volume": 21000.0},   # roi=0.333, score=2333
                        {"user_id": "0xdormant3", "pnl": 8000.0, "volume": 21000.0},   # roi=0.381, score=3048
                        {"user_id": "0xdormant4", "pnl": 9000.0, "volume": 21000.0},   # roi=0.429, score=3857
                        {"user_id": "0xactivebig", "pnl": 300000.0, "volume": 1500000.0},  # roi=0.20, score=60000 (#1!)
                    ]
                }
            if "/v2/activity?user=" in url:
                polled_users.append(url.split("user=")[1].split("&")[0])
            return {"data": []}
        with mock.patch.object(bsa, "_http_json", side_effect=_fake_t5a_rank):
            bsa.fetch_smart_money_cohort_signals(now_ts, max_wallets=4)
        self.assertIn("0xactivebig", polled_users)
        self.assertEqual(polled_users[0], "0xactivebig")


if __name__ == "__main__":
    unittest.main()
