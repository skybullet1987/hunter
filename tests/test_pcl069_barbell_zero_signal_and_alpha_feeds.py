"""
PCL-069 (v14.25) Verification Suite — Barbell Zero-Signal Track Unblocks & High-EV Tier-2 Alpha Feeds.

Covers 100% offline with mocked payloads:
  1. T5G UTC endDate[:10] rollover fix, exact tte_barrier_sec vs tte_expiry_sec reflection math,
     and midrange barrier selector (0.15..0.85, <=14d).
  2. T4G fetch_gamma_esports_bo3_events (limit=40, skip in-play before max_events slice) and
     ml_vol floor ($5,000 -> $1,500 when spread <= 0.04).
  3. T3E local-today sorting priority, p_yes >= 0.008 wide band, and symmetric upper-tail YES
     physical METAR locks (with D-006 `$` maintenance & D-001 KMIA guards).
  4. T2B cross-game opponent + game_date_ymd Kalshi consensus guard, <= 0.88 MAKER cap,
     min_maker_edge = 0.018, and 55s _kalshi_cache TTL alignment.
  5. T5J HYP012R fundamental exclusions (weather/crypto/tweets), 7.5d TTE cap, and PCL-068
     no-buried live filter.
  6. T2C canonical fee_rate (no stale 0.072) and T4I neg_risk=false paginated closing discovery.
  7. Ring-buffer priority (unpromoted tracks capped <= 8, never evicting promoted live tracks) and
     atomic `barbell_live_fair_probs.json` sidecar (schema, <= 500 markets, < 80 KB, even w/o BUY).
  8. Tier-2 Feed 1: Deribit currency=USDC linear options (SOL/XRP/HYPE/AVAX incl. 2d25 strikes) -> T4C/T5G.
  9. Tier-2 Feed 2: Exact-airport Kalshi Weather (LAX/AUS/DEN/SEA/ATL/BOS/HOU; blocking DAL/NYC/CHI/MIA) -> T5B.
 10. Tier-2 Feed 3: Kalshi Esports (KXCS2GAME/KXDOTA2GAME/KXLOLGAME) -> T5B fail-closed game/team/date.
 11. Tier-2 Feed 4: Expanded Kalshi Sports/Macro + KXNCAAMBGAME limit=200 (skipping 3-way soccer ML).
 12. Tier-2 Feed 5: Kalshi NBA/NFL Player Props (KXNBAPTS/KXNFLPASSYDS/KXNFLRECYDS) + T5B Queue Hygiene.
 13. Pure-LF (zero CRLF) and Zero-Trust PermissionGate diff hygiene.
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
    KALSHI_EXACT_WEATHER_SERIES,
    L2BookSnapshot,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t5b_kalshi_macro_and_maker_oracle,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
    evaluate_t5j_zero_fee_upspike_fade_and_polarity,
    is_t5j_hyp012r_fundamental_excluded,
)
from src.paa_os.permissions import PermissionGate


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


class TestPCL069BarbellZeroSignalAndAlphaFeeds(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. P0-5a: T5G Date Rollover, Exact TTE Reflection & Midrange Barriers
    # ------------------------------------------------------------------
    def test_01_t5g_date_rollover_tte_reflection_and_midrange_barrier_selector(self) -> None:
        # 2026-12-05 17:00 UTC -> Dec 6 noon-ET expiry = 1.0d (2026-12-06T17:00Z),
        # Dec 6 midnight-ET barrier = 1.5d (2026-12-07T05:00Z — UTC date rolls over to Dec 7!).
        now_ts = datetime(2026, 12, 5, 17, 0, 0, tzinfo=timezone.utc).timestamp()
        dec6_exp_iso = "2026-12-06T17:00:00Z"
        dec6_bar_iso = "2026-12-07T05:00:00Z"
        dec7_exp_iso = "2026-12-07T17:00:00Z"

        # 1a. Verify _crypto_event_date_ymd maps Dec 6 midnight-ET barrier to 2026-12-06, NOT 2026-12-07!
        d_bar_q = bsa._crypto_event_date_ymd(
            "Will Bitcoin hit $95,000 by December 6?", dec6_bar_iso, bsa.parse_iso_ts(dec6_bar_iso), now_ts
        )
        d_bar_fb = bsa._crypto_event_date_ymd(
            "Will Bitcoin hit $95,000?", dec6_bar_iso, bsa.parse_iso_ts(dec6_bar_iso), now_ts
        )
        d_exp6 = bsa._crypto_event_date_ymd(
            "Will Bitcoin be above $95,000 on December 6?", dec6_exp_iso, bsa.parse_iso_ts(dec6_exp_iso), now_ts
        )
        d_exp7 = bsa._crypto_event_date_ymd(
            "Will Bitcoin be above $95,000 on December 7?", dec7_exp_iso, bsa.parse_iso_ts(dec7_exp_iso), now_ts
        )
        self.assertEqual(d_bar_q, "2026-12-06")
        self.assertEqual(d_bar_fb, "2026-12-06")
        self.assertEqual(d_exp6, "2026-12-06")
        self.assertEqual(d_exp7, "2026-12-07")

        # 1b. Verify exact tte_barrier_sec vs tte_expiry_sec reflection math increases fair hit prob
        #     when barrier has +12h extra optionality relative to noon-ET expiry!
        yb = _mk_book("TB_Y", 0.44, 0.46, now_ts)
        nb = _mk_book("TB_N", 0.54, 0.56, now_ts)
        c_eq = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-06", event_id="EV_T5G", barrier_market_id="M_BAR",
            barrier_question="Will Bitcoin hit $95,000 by December 6?",
            spot=92800.0, strike=95000.0, direction="UP", iv_annual=0.80, tte_days=1.0,
            expiry_above_yes_mid=0.28, barrier_yes_book=yb, barrier_no_book=nb,
            volume_usd=25000.0, fees_enabled=True, fee_type="crypto_fees_v2",
            tte_barrier_sec=86400.0, tte_expiry_sec=86400.0,
        )
        c_ext = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-06", event_id="EV_T5G", barrier_market_id="M_BAR",
            barrier_question="Will Bitcoin hit $95,000 by December 6?",
            spot=92800.0, strike=95000.0, direction="UP", iv_annual=0.80, tte_days=1.5,
            expiry_above_yes_mid=0.28, barrier_yes_book=yb, barrier_no_book=nb,
            volume_usd=25000.0, fees_enabled=True, fee_type="crypto_fees_v2",
            tte_barrier_sec=1.5 * 86400.0, tte_expiry_sec=1.0 * 86400.0,
        )
        self.assertIsNotNone(c_eq)
        self.assertIsNotNone(c_ext)
        self.assertEqual(c_ext["side"], "YES")
        self.assertGreater(c_ext["p_refl_pm"], c_eq["p_refl_pm"])
        self.assertGreater(c_ext["refl_ratio"], c_eq["refl_ratio"])

        # 1c. Verify select_crypto_midrange_barrier_markets selects 0.15..0.85 barriers (BTC & SOL)
        #     and rejects far-OTM barriers (0.05) and expiry digitals ("above").
        raw_evs = [{
            "id": "EV_CR_BAR",
            "title": "Crypto Dec 6",
            "markets": [
                {
                    "id": "M_BAR_MID", "question": "Will Bitcoin hit $95,000 by December 6?",
                    "endDate": dec6_bar_iso, "outcomePrices": '["0.38", "0.62"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["T_BM_Y", "T_BM_N"]',
                    "volumeNum": 40000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                },
                {
                    "id": "M_BAR_SOL", "question": "Will Solana hit $160 by December 6?",
                    "endDate": dec6_bar_iso, "outcomePrices": '["0.42", "0.58"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["T_BS_Y", "T_BS_N"]',
                    "volumeNum": 18000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                },
                {
                    "id": "M_BAR_FAROTM", "question": "Will Bitcoin hit $140,000 by December 6?",
                    "endDate": dec6_bar_iso, "outcomePrices": '["0.05", "0.95"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["T_BF_Y", "T_BF_N"]',
                    "volumeNum": 90000.0,
                },
                {
                    "id": "M_EXP_ABV", "question": "Will Bitcoin be above $95,000 on December 6?",
                    "endDate": dec6_exp_iso, "outcomePrices": '["0.26", "0.74"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["T_EX_Y", "T_EX_N"]',
                    "volumeNum": 60000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                },
            ],
        }]
        picked = bsa.select_crypto_midrange_barrier_markets(raw_evs, now_ts)
        picked_ids = [m["id"] for m in picked]
        self.assertEqual(picked_ids, ["M_BAR_MID", "M_BAR_SOL"])

        # 1d. E2E arena cycle matches Dec 6 barrier (UTC Dec 7) against Dec 6 expiry (NOT Dec 7!) and emits T5G!
        m_exp7_wrong = {
            "id": "M_EXP7", "question": "Will Bitcoin be above $95,000 on December 7?",
            "endDate": dec7_exp_iso, "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["T_EX7_Y", "T_EX7_N"]', "volumeNum": 50000.0,
        }
        books = {}
        books.update(_mk_pair_books("T_BM_Y", "T_BM_N", 0.44, 0.46, now_ts))
        books.update(_mk_pair_books("T_EX_Y", "T_EX_N", 0.27, 0.29, now_ts))
        books.update(_mk_pair_books("T_EX7_Y", "T_EX7_N", 0.47, 0.49, now_ts))
        deribit_snap = {"BTC": {"spot": 92800.0, "options": [(1.0, 95000.0, 0.80), (1.5, 95000.0, 0.80)]}}
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_barrier_markets=[picked[0]],
                crypto_ladder_markets=[raw_evs[0]["markets"][3], m_exp7_wrong],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5g_sigs = [s for s in sigs if s["track_id"] == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]
            self.assertEqual(len(t5g_sigs), 1)
            self.assertEqual(t5g_sigs[0]["market_id"], "M_BAR_MID")
            self.assertEqual(t5g_sigs[0]["side"], "YES")

    # ------------------------------------------------------------------
    # 2. P0-5b: T4G Esports limit=40 Pregame Filter & $1,500 Volume Floor
    # ------------------------------------------------------------------
    def test_02_t4g_esports_pregame_filter_limit40_and_1500_vol_floor(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        inplay_iso = datetime.fromtimestamp(now_ts - 600.0, tz=timezone.utc).isoformat()
        pregame_iso = datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).isoformat()

        fake_evs = []
        # First 10 events are ALREADY IN-PLAY (previously filled the entire max_events slice!)
        for i in range(10):
            fake_evs.append({
                "id": f"ESP_LIVE_{i}", "title": f"Counter-Strike: LiveA{i} vs LiveB{i} (BO3)",
                "markets": [
                    {"id": f"ML_L{i}", "sportsMarketType": "moneyline", "question": f"LiveA{i} vs LiveB{i}", "gameStartTime": inplay_iso, "outcomes": '["LiveA", "LiveB"]', "clobTokenIds": f'["YL{i}", "NL{i}"]'},
                    {"id": f"OT_L{i}", "sportsMarketType": "totals", "question": "Total Maps O/U 2.5", "outcomes": '["Over", "Under"]', "clobTokenIds": f'["TYL{i}", "TNL{i}"]'},
                ],
            })
        # Next 5 events are PREGAME!
        for j in range(5):
            fake_evs.append({
                "id": f"ESP_PRE_{j}", "title": f"Counter-Strike: PreA{j} vs PreB{j} (BO3)",
                "markets": [
                    {"id": f"ML_P{j}", "sportsMarketType": "moneyline", "question": f"PreA{j} vs PreB{j}", "gameStartTime": pregame_iso, "outcomes": '["PreA", "PreB"]', "clobTokenIds": f'["YP{j}", "NP{j}"]', "volumeNum": 2000.0},
                    {"id": f"OT_P{j}", "sportsMarketType": "totals", "question": "Total Maps O/U 2.5", "outcomes": '["Over", "Under"]', "clobTokenIds": f'["TYP{j}", "TNP{j}"]', "volumeNum": 1200.0},
                ],
            })

        seen_urls: List[str] = []
        def _fake_http(url: str, timeout: float = 10.0) -> Any:
            seen_urls.append(url)
            return fake_evs

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            got = bsa.fetch_gamma_esports_bo3_events(now_ts, max_events=4)
        self.assertTrue(any("limit=40" in u for u in seen_urls), f"Expected limit=40, got {seen_urls}")
        self.assertEqual([e["id"] for e in got], ["ESP_PRE_0", "ESP_PRE_1", "ESP_PRE_2", "ESP_PRE_3"])

        # Now verify $1,500 ml_vol floor: $2,000 passes (spread 0.02 <= 0.04), $1,000 rejected!
        def _make_bo3_ev(eid: str, ml_vol: float, m_id: str) -> Dict[str, Any]:
            return {
                "id": eid, "title": "Counter-Strike: Vitality vs G2 (BO3)",
                "markets": [
                    {
                        "id": f"ML_{eid}", "sportsMarketType": "moneyline",
                        "question": "Vitality vs G2", "gameStartTime": pregame_iso,
                        "outcomes": '["Vitality", "G2"]', "clobTokenIds": f'["MLY_{eid}", "MLN_{eid}"]',
                        "volumeNum": ml_vol, "feesEnabled": True, "feeType": "sports_fees_v2",
                    },
                    {
                        "id": m_id, "sportsMarketType": "totals",
                        "question": "Vitality vs G2: Total Maps O/U 2.5", "gameStartTime": pregame_iso,
                        "outcomes": '["Over", "Under"]', "clobTokenIds": f'["OTY_{eid}", "OTN_{eid}"]',
                        "volumeNum": 1200.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                    },
                ],
            }

        ev_ok = _make_bo3_ev("E_2000", 2000.0, "M_OT_2000")
        ev_low = _make_bo3_ev("E_1000", 1000.0, "M_OT_1000")
        # For P_match = 0.50 -> q = 0.50 -> P(Over 2.5) = 2*0.5*0.5 = 0.50; misprice Over 2.5 ask at 0.42!
        books = {}
        books.update(_mk_pair_books("MLY_E_2000", "MLN_E_2000", 0.49, 0.51, now_ts))
        books.update(_mk_pair_books("OTY_E_2000", "OTN_E_2000", 0.40, 0.42, now_ts))
        books.update(_mk_pair_books("MLY_E_1000", "MLN_E_1000", 0.49, 0.51, now_ts))
        books.update(_mk_pair_books("OTY_E_1000", "OTN_E_1000", 0.40, 0.42, now_ts))

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                esports_events=[ev_ok, ev_low],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t4g_mids = [s["market_id"] for s in sigs if s["track_id"] == "T4G_ESPORTS_BO3_MATH_RV"]
            self.assertEqual(t4g_mids, ["M_OT_2000"])

    # ------------------------------------------------------------------
    # 3. P0-5c: T3E Local-Today Priority, 0.008 Band & Upper-Tail YES Lock
    # ------------------------------------------------------------------
    def test_03_t3e_local_today_sort_wide_band_and_upper_tail_yes_lock(self) -> None:
        # 2026-12-06 22:00 UTC = 14:00 PST in Seattle (KSEA = UTC-8, local today = 2026-12-06)
        now_ts = datetime(2026, 12, 6, 22, 0, 0, tzinfo=timezone.utc).timestamp()
        tz_map = {"KSEA": -8 * 3600, "KDEN": -7 * 3600}
        raw_evs = [
            {
                "id": "EV_TOM", "title": "Highest temperature in Seattle on December 7?",
                "markets": [{
                    "id": "M_TOM", "question": "Highest temperature in Seattle 50-51°F on December 7?",
                    "endDate": "2026-12-08T06:00:00Z", "outcomePrices": '["0.20", "0.80"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_T", "NT_T"]',
                }],
            },
            {
                "id": "EV_MIA", "title": "Highest temperature in Miami on December 6?",
                "markets": [{
                    "id": "M_MIA", "question": "Highest temperature in Miami 80°F or higher on December 6?",
                    "endDate": "2026-12-07T04:00:00Z", "outcomePrices": '["0.95", "0.05"]',
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_M", "NT_M"]',
                }],
            },
            {
                "id": "EV_TOD", "title": "Highest temperature in Seattle on December 6?",
                "markets": [
                    {
                        "id": "M_TOD_LOWNO", "question": "Highest temperature in Seattle 40-41°F on December 6?",
                        "endDate": "2026-12-07T07:00:00Z", "outcomePrices": '["0.009", "0.991"]',
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_L", "NT_L"]',
                    },
                    {
                        "id": "M_TOD_TINY", "question": "Highest temperature in Seattle 30-31°F on December 6?",
                        "endDate": "2026-12-07T07:00:00Z", "outcomePrices": '["0.003", "0.997"]',
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_X", "NT_X"]',
                    },
                    {
                        "id": "M_TOD_UPYES", "question": "Highest temperature in Seattle 54°F or higher on December 6?",
                        "endDate": "2026-12-07T07:00:00Z", "outcomePrices": '["0.985", "0.015"]',
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_U", "NT_U"]',
                        "volumeNum": 12000.0, "feesEnabled": True, "feeType": "weather",
                    },
                ],
            },
        ]
        selected = bsa.select_metar_today_weather_markets(raw_evs, now_ts, station_tz_offsets=tz_map)
        sel_ids = [m["id"] for m in selected]
        # Local-today markets MUST come BEFORE tomorrow (`M_TOM`); 0.009 & 0.985 kept; 0.003 & KMIA dropped!
        self.assertEqual(sel_ids[:2], ["M_TOD_LOWNO", "M_TOD_UPYES"])
        self.assertEqual(sel_ids[2], "M_TOM")
        self.assertNotIn("M_TOD_TINY", sel_ids)
        self.assertNotIn("M_MIA", sel_ids)

        # 3b. Upper-tail YES lock strategy unit checks (54°F = 12.22°C; METAR peak = 14.0°C >= 13.22°C!)
        yb_tk = _mk_book("YT_U", 0.955, 0.965, now_ts)
        nb_tk = _mk_book("NT_U", 0.035, 0.045, now_ts)
        c_yes = evaluate_t3e_live_metar_weather_lock(
            station="KSEA", date_tag="2026-12-06", market_id="M_TOD_UPYES",
            question="Will the highest temperature in Seattle be 54°F or higher on December 6?",
            local_obs_max_c=14.0, latest_temp_c=13.5, local_hour=14.0, obs_count=8,
            no_book=nb_tk, yes_book=yb_tk, volume_usd=12000.0, fees_enabled=True, fee_type="weather",
            is_today=True, has_maintenance_flag=False,
        )
        self.assertIsNotNone(c_yes)
        self.assertEqual(c_yes["side"], "YES")
        self.assertEqual(c_yes["sub_engine"], "METAR_EXCEEDED_UPPER_TAIL_YES")

        # D-006 maintenance `$` flag MUST block!
        c_maint = evaluate_t3e_live_metar_weather_lock(
            station="KSEA", date_tag="2026-12-06", market_id="M_TOD_UPYES",
            question="Will the highest temperature in Seattle be 54°F or higher on December 6?",
            local_obs_max_c=14.0, latest_temp_c=13.5, local_hour=14.0, obs_count=8,
            no_book=nb_tk, yes_book=yb_tk, volume_usd=12000.0, fees_enabled=True, fee_type="weather",
            is_today=True, has_maintenance_flag=True,
        )
        self.assertIsNone(c_maint)

        # D-001 KMIA MUST block!
        c_kmia = evaluate_t3e_live_metar_weather_lock(
            station="KMIA", date_tag="2026-12-06", market_id="M_KMIA_UP",
            question="Will the highest temperature in Miami be 54°F or higher on December 6?",
            local_obs_max_c=14.0, latest_temp_c=13.5, local_hour=14.0, obs_count=8,
            no_book=nb_tk, yes_book=yb_tk, volume_usd=12000.0, fees_enabled=True, fee_type="weather",
            is_today=True, has_maintenance_flag=False,
        )
        self.assertIsNone(c_kmia)

        # Insufficient rounding cushion (12.8°C < 12.22 + 1.0) MUST block!
        c_tight = evaluate_t3e_live_metar_weather_lock(
            station="KSEA", date_tag="2026-12-06", market_id="M_TOD_UPYES",
            question="Will the highest temperature in Seattle be 54°F or higher on December 6?",
            local_obs_max_c=12.8, latest_temp_c=12.5, local_hour=14.0, obs_count=8,
            no_book=nb_tk, yes_book=yb_tk, volume_usd=12000.0, fees_enabled=True, fee_type="weather",
            is_today=True, has_maintenance_flag=False,
        )
        self.assertIsNone(c_tight)

        # Maker fallback when ask is 0.992 (> 0.988) and bid is 0.982 (<= 0.989)
        yb_mk = _mk_book("YT_U", 0.982, 0.992, now_ts)
        nb_mk = _mk_book("NT_U", 0.008, 0.018, now_ts)
        c_yes_mk = evaluate_t3e_live_metar_weather_lock(
            station="KSEA", date_tag="2026-12-06", market_id="M_TOD_UPYES",
            question="Will the highest temperature in Seattle be >= 20°C on December 6?",
            local_obs_max_c=21.5, latest_temp_c=21.0, local_hour=14.0, obs_count=8,
            no_book=nb_mk, yes_book=yb_mk, volume_usd=12000.0, fees_enabled=True, fee_type="weather",
            is_today=True, has_maintenance_flag=False,
        )
        self.assertIsNotNone(c_yes_mk)
        self.assertEqual(c_yes_mk["side"], "YES")
        self.assertEqual(c_yes_mk["execution_mode"], "POST_ONLY_MAKER")

        # 3c. E2E arena routes YES lock to `yt` and persists p_yes=0.994 into fair_probs sidecar!
        metar_obs = {
            "KSEA": {
                "2026-12-06": {
                    "max_c": 14.0, "latest_c": 13.5, "local_hour": 14.0, "obs_count": 8,
                    "is_today": True, "has_maintenance_flag": False,
                }
            }
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books={"YT_U": yb_tk, "NT_U": nb_tk}, deribit_snap={}, espn_games=[],
                xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
                metar_obs=metar_obs, metar_weather_markets=[selected[1]],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t3e_sigs = [s for s in sigs if s["track_id"] == "T3E_LIVE_METAR_WEATHER_LOCK"]
            self.assertEqual(len(t3e_sigs), 1)
            self.assertEqual(t3e_sigs[0]["side"], "YES")
            self.assertEqual(t3e_sigs[0]["token_id"], "YT_U")
            fp = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(fp["markets"]["M_TOD_UPYES"]["p_yes"], 0.994, places=3)

    # ------------------------------------------------------------------
    # 4. P1a: T2B Cross-Game Guard, <= 0.88 Maker Cap, 0.018 Edge & 55s TTL
    # ------------------------------------------------------------------
    def test_04_t2b_cross_game_date_opponent_guard_88c_maker_cap_and_55s_ttl(self) -> None:
        now_ts = datetime(2026, 12, 6, 18, 0, 0, tzinfo=timezone.utc).timestamp()

        # 4a. <= 0.88 MAKER price cap blocks 91c negative-convexity fill while permitting <= 0.88
        c_91 = evaluate_t2b_sports_sharp_anchor(
            market_id="M_91", event_id="E1", question="Celtics vs Wizards", team_name="Celtics",
            p_sharp=0.945, game_state="PREGAME",
            yes_book=_mk_book("Y91", 0.90, 0.915, now_ts), no_book=_mk_book("N91", 0.085, 0.10, now_ts),
            volume_usd=80000.0, fees_enabled=True, fee_type="sports_fees_v2",
        )
        self.assertIsNone(c_91, "T2B MAKER must reject > 0.88 entries (91c negative convexity)")

        c_85 = evaluate_t2b_sports_sharp_anchor(
            market_id="M_85", event_id="E2", question="Celtics vs Pistons", team_name="Celtics",
            p_sharp=0.895, game_state="PREGAME",
            yes_book=_mk_book("Y85", 0.85, 0.87, now_ts), no_book=_mk_book("N85", 0.13, 0.15, now_ts),
            volume_usd=80000.0, fees_enabled=True, fee_type="sports_fees_v2",
        )
        self.assertIsNotNone(c_85)
        self.assertEqual(c_85["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertLessEqual(c_85["limit_px"], 0.88)

        # 4b. min_maker_edge lowered 0.025 -> 0.018 allows a 2.0c maker edge (0.50 limit vs 0.520 sharp)
        c_20 = evaluate_t2b_sports_sharp_anchor(
            market_id="M_20", event_id="E3", question="Heat vs Hawks", team_name="Heat",
            p_sharp=0.520, game_state="PREGAME",
            yes_book=_mk_book("Y20", 0.50, 0.52, now_ts), no_book=_mk_book("N20", 0.48, 0.50, now_ts),
            volume_usd=80000.0, fees_enabled=True, fee_type="sports_fees_v2",
        )
        self.assertIsNotNone(c_20)
        self.assertEqual(c_20["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertAlmostEqual(c_20["limit_px"], 0.50, places=3)

        # 4c. Cross-game opponent + game_date_ymd guard in T2B Kalshi consensus:
        #     ESPN has Stars vs. Canucks on 2026-12-06 (p_away_spread = 0.58).
        #     Kalshi has TWO contaminating disagreeing rows (0.40 -> would veto if matched!):
        #       (i) SAME fav team "Dallas" (-1.5) on SAME date 2026-12-06, WRONG opponent "Edmonton"!
        #       (ii) SAME matchup "Dallas vs Vancouver" (-1.5), WRONG date 2026-12-07 (back-to-back)!
        #     Neither may match -> T2B must NOT be vetoed!
        gs_ts = now_ts + 3600.0  # 2026-12-06 19:00 UTC = 14:00 EST -> 2026-12-06
        g_nhl = {
            "league": "NHL", "event_id": "NHL_CG", "game_state": "PREGAME",
            "start_ts": gs_ts,
            "home_name": "Vancouver Canucks", "home_short": "Canucks",
            "away_name": "Dallas Stars", "away_short": "Stars",
            "home_aliases": ["Canucks", "Vancouver Canucks", "Vancouver"],
            "away_aliases": ["Stars", "Dallas Stars", "Dallas"],
            "three_way": False, "p_home": 0.42, "p_away": 0.58, "p_draw": None,
            "home_spread_line": 1.5, "away_spread_line": -1.5,
            "p_home_spread": 0.42, "p_away_spread": 0.58,
            "ou_line": 6.5, "p_over": 0.50, "p_under": 0.50,
        }
        m_ml = {
            "id": "M_CG_ML", "conditionId": "C_ML", "sportsMarketType": "moneyline",
            "question": "Stars vs. Canucks", "outcomes": '["Stars", "Canucks"]',
            "clobTokenIds": '["TY_ML", "TN_ML"]', "volumeNum": 50000.0,
            "feesEnabled": True, "feeType": "sports_fees_v2",
            "endDate": "2026-12-07T02:00:00Z", "gameStartTime": "2026-12-06T19:00:00Z",
        }
        m_sp = {
            "id": "M_CG_SP", "conditionId": "C_SP", "sportsMarketType": "spreads",
            "question": "Spread: Stars (-1.5)", "line": -1.5,
            "outcomes": '["Stars", "Canucks"]', "clobTokenIds": '["TY_SP", "TN_SP"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
            "endDate": "2026-12-07T02:00:00Z", "gameStartTime": "2026-12-06T19:00:00Z",
        }
        bad_kalshi = {
            "weather": [], "price": [],
            # Wrong date (Dec 7 rematch!) with extreme disagreement 0.40 vs 0.58
            "sports": [{
                "series": "KXNHLGAME", "league": "NHL", "event_ticker": "KXNHLGAME-26DEC07DALVAN",
                "game_date_ymd": "2026-12-07", "team0": "Dallas", "team1": "Vancouver",
                "t0_bid": 0.39, "t0_ask": 0.41, "t0_ticker": "T0", "t1_bid": 0.59, "t1_ask": 0.61, "t1_ticker": "T1",
            }],
            # Row 1: wrong opponent (Edmonton), Row 2: wrong date (Dec 7) — both disagree wildly (0.40 vs 0.58)!
            "sports_spreads": [
                {
                    "series": "KXNHLSPREAD", "league": "NHL", "event_ticker": "KXNHLSPREAD-26DEC06DALEDM",
                    "ticker": "K1", "game_date_ymd": "2026-12-06", "team0": "Dallas", "team1": "Edmonton",
                    "fav_team": "Dallas", "pm_line": -1.5, "yes_bid": 0.39, "yes_ask": 0.41,
                },
                {
                    "series": "KXNHLSPREAD", "league": "NHL", "event_ticker": "KXNHLSPREAD-26DEC07DALVAN",
                    "ticker": "K2", "game_date_ymd": "2026-12-07", "team0": "Dallas", "team1": "Vancouver",
                    "fav_team": "Dallas", "pm_line": -1.5, "yes_bid": 0.39, "yes_ask": 0.41,
                },
            ],
            "sports_totals": [],
        }
        books = {}
        books.update(_mk_pair_books("TY_ML", "TN_ML", 0.52, 0.54, now_ts))
        books.update(_mk_pair_books("TY_SP", "TN_SP", 0.52, 0.54, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[g_nhl], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                sports_events=[{"id": "EV_CG", "title": "Stars vs. Canucks", "markets": [m_ml, m_sp]}],
                kalshi_snap=bad_kalshi, espn_fetched_ts=now_ts - 5.0,
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t2b_mids = {s["market_id"] for s in sigs if s["track_id"] == "T2B_SPORTS_SHARP_ANCHOR"}
            self.assertEqual(t2b_mids, {"M_CG_ML", "M_CG_SP"})

        # 4d. Verify _kalshi_cache & _kalshi_t5b_cache TTL in run_live_cycle is 55s (not 90s!)
        src_txt = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_text(encoding="utf-8")
        self.assertIn("if now_ts - self._kalshi_cache[0] >= 55.0:", src_txt)
        self.assertIn("if now_ts - self._kalshi_t5b_cache[0] >= 55.0:", src_txt)

    # ------------------------------------------------------------------
    # 5. P1b: T5J Fundamental Exclusions, 7.5d TTE & No-Buried Filter
    # ------------------------------------------------------------------
    def test_05_t5j_fundamental_exclusions_7_5d_tte_and_no_buried_live_filter(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertTrue(is_t5j_hyp012r_fundamental_excluded("Highest temperature in NYC on Dec 6?"))
        self.assertTrue(is_t5j_hyp012r_fundamental_excluded("Will Bitcoin hit $100,000 by Dec 10?"))
        self.assertTrue(is_t5j_hyp012r_fundamental_excluded("Will Elon Musk post 300-319 tweets this week?"))
        self.assertFalse(is_t5j_hyp012r_fundamental_excluded("Will the Senate pass the funding bill by Friday?"))

        yb = _mk_book("TY_5J", 0.31, 0.35, now_ts)
        nb = _mk_book("TN_5J", 0.65, 0.69, now_ts)
        # Weather, crypto, and tweet markets MUST return None under HYP012R!
        for bad_q in (
            "Highest temperature in Seattle 54-55°F on December 6?",
            "Will Ethereum be above $3,500 on December 9?",
            "Will Elon Musk post 240-259 tweets this week?",
        ):
            self.assertIsNone(
                evaluate_t5j_zero_fee_upspike_fade_and_polarity(
                    event_id="EV_BAD", market_id="M_BAD", question=bad_q,
                    yes_book=yb, no_book=nb, volume_usd=25000.0, tte_days=4.0,
                    fees_enabled=False, fee_type="zero_fees",
                    spike_delta_4h=0.14, dp5m_yes=0.0, max_tte_days=7.5,
                )
            )

        # Narrative/politics hype inside 7.5d fires cleanly!
        c_ok = evaluate_t5j_zero_fee_upspike_fade_and_polarity(
            event_id="EV_POL", market_id="M_POL", question="Will the Senate pass the bill by Friday?",
            yes_book=yb, no_book=nb, volume_usd=25000.0, tte_days=4.0,
            fees_enabled=False, fee_type="zero_fees",
            spike_delta_4h=0.14, dp5m_yes=0.0, max_tte_days=7.5,
        )
        self.assertIsNotNone(c_ok)
        self.assertEqual(c_ok["sub_engine"], "HYP012R_UPSPIKE_FADE_MAKER")
        self.assertEqual(c_ok["side"], "NO")

        # Arena enforces 7.5d TTE AND no-buried live filter (`limit_px >= best_bid - 1e-9`)!
        ev_10d = {
            "id": "EV_10D", "title": "Senate bill 10d", "negRiskAugmented": False,
            "markets": [{
                "id": "M_10D", "question": "Will the Senate pass the bill by Dec 16?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y10", "N10"]',
                "volumeNum": 25000.0, "feesEnabled": False, "feeType": "zero_fees",
                "endDate": datetime.fromtimestamp(now_ts + 10.0 * 86400.0, tz=timezone.utc).isoformat(),
            }],
        }
        ev_5d = {
            "id": "EV_5D", "title": "Senate bill 5d", "negRiskAugmented": False,
            "markets": [{
                "id": "M_5D", "question": "Will the Senate pass the bill by Dec 11?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y5", "N5"]',
                "volumeNum": 25000.0, "feesEnabled": False, "feeType": "zero_fees",
                "endDate": datetime.fromtimestamp(now_ts + 5.0 * 86400.0, tz=timezone.utc).isoformat(),
            }],
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Seed rolling 4h baseline 2h ago at 0.18 -> current mid 0.33 => +0.15 spike!
            arena._rolling_mid_hist_4h["Y10"] = (now_ts - 7200.0, 0.18)
            arena._rolling_mid_hist_4h["Y5"] = (now_ts - 7200.0, 0.18)
            books = {}
            books.update(_mk_pair_books("Y10", "N10", 0.31, 0.35, now_ts))
            books.update(_mk_pair_books("Y5", "N5", 0.31, 0.35, now_ts))
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[ev_10d, ev_5d], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5j_mids = [s["market_id"] for s in sigs if s["track_id"] == "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"]
            self.assertEqual(t5j_mids, ["M_5D"])
            self.assertGreaterEqual(sigs[-1]["limit_px"], books["N5"].best_bid - 1e-9)

    # ------------------------------------------------------------------
    # 6. P1c: T2C Canonical fee_rate & T4I neg_risk=false Pagination
    # ------------------------------------------------------------------
    def test_06_t2c_canonical_fee_rate_and_t4i_negrisk_false_pagination(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        # 6a. T2C live signal MUST use resolve_canonical_fee_params (0.01 for crypto, NEVER stale 0.072!)
        m_btc = {
            "id": "M_2C_1", "conditionId": "C_2C_1",
            "question": "Will Bitcoin be above $135,000 on December 10?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y2C", "N2C"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": datetime.fromtimestamp(now_ts + 4.0 * 86400.0, tz=timezone.utc).isoformat(),
        }
        books = _mk_pair_books("Y2C", "N2C", 0.08, 0.10, now_ts)  # NO ask = 0.92 vs BS p_no ~ 0.999
        deribit_snap = {"BTC": {"spot": 90000.0, "options": [(4.0, 135000.0, 0.55)]}}
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={}, crypto_markets=[m_btc],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t2c_sigs = [s for s in sigs if s["track_id"] == "T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
            self.assertEqual(len(t2c_sigs), 1)
            self.assertAlmostEqual(t2c_sigs[0]["fee_rate"], 0.01, places=4)
            self.assertNotAlmostEqual(t2c_sigs[0]["fee_rate"], 0.072, places=3)

        # 6b. Verify T4I closing-hour drift discovery queries neg_risk=false & paginates offset=0,100!
        src_txt = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_text(encoding="utf-8")
        self.assertIn("neg_risk=false", src_txt)
        self.assertIn("for _cm_off in (0, 100, 200):", src_txt)
        self.assertIn("&limit=100&offset={_cm_off}", src_txt)

    # ------------------------------------------------------------------
    # 7. P1d: Ring-Buffer Priority & Atomic Live Fair-Prob Sidecar
    # ------------------------------------------------------------------
    def test_07_ring_buffer_priority_and_live_fair_prob_sidecar(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Emit 10 promoted signals FIRST, then flood 25 unpromoted T5D signals!
            promo_tid = "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
            self.assertIn(promo_tid, bsa.PROMOTED_LIVE_BARBELL_TRACKS)
            for i in range(10):
                arena._emit_live_graduated_signal(
                    promo_tid,
                    {"signal_id": f"PROMO_{i}", "market_id": f"MP_{i}", "side": "YES"},
                    now_ts + i,
                )
            for j in range(25):
                arena._emit_live_graduated_signal(
                    "T5D_ORNN_ASIAN_AVG_COMPUTE",
                    {"signal_id": f"SHADOW_{j}", "market_id": f"MS_{j}", "side": "NO"},
                    now_ts + 20 + j,
                )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5d_sigs = [s for s in sigs if s["track_id"] == "T5D_ORNN_ASIAN_AVG_COMPUTE"]
            promo_sigs = [s for s in sigs if s["track_id"] == promo_tid]
            self.assertLessEqual(len(t5d_sigs), 8)
            self.assertEqual(len(promo_sigs), 10)
            # Promoted signals MUST sit at the newest tail (after unpromoted shadow records)!
            self.assertEqual(sigs[-1]["track_id"], promo_tid)

            # Test live fair-prob sidecar: cap <= 500 markets, < 80 KB, exact schema, writes even without BUY!
            for k in range(650):
                arena._record_live_fair_prob(f"M_FP_{k:04d}", 0.55, now_ts + k * 0.1, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            arena._persist_live_fair_probs(now_ts + 100.0)
            fp_path = Path(td) / "barbell_live_fair_probs.json"
            self.assertTrue(fp_path.exists())
            raw_bytes = fp_path.read_bytes()
            self.assertLess(len(raw_bytes), 80 * 1024)
            doc = json.loads(raw_bytes.decode("utf-8"))
            self.assertIn("updated_ts", doc)
            self.assertIn("markets", doc)
            self.assertLessEqual(len(doc["markets"]), 500)
            # Newest entries kept!
            self.assertIn("M_FP_0649", doc["markets"])
            self.assertNotIn("M_FP_0000", doc["markets"])
            sample = doc["markets"]["M_FP_0649"]
            self.assertEqual(set(sample.keys()), {"p_yes", "ts", "track_id"})

            # Also verify a zero-BUY cycle STILL records T2B fair prob for Bellman EV exit!
            g_tight = {
                "league": "NBA", "event_id": "NBA_NOBUY", "game_state": "PREGAME",
                "start_ts": now_ts + 3600.0,
                "home_name": "Boston Celtics", "home_short": "Celtics",
                "away_name": "Miami Heat", "away_short": "Heat",
                "home_aliases": ["Celtics", "Boston Celtics"], "away_aliases": ["Heat", "Miami Heat"],
                "three_way": False, "p_home": 0.60, "p_away": 0.40,
            }
            m_tight = {
                "id": "M_TIGHT_NOBUY", "sportsMarketType": "moneyline", "question": "Celtics vs. Heat",
                "outcomes": '["Celtics", "Heat"]', "clobTokenIds": '["YT_NB", "NT_NB"]',
                "volumeNum": 50000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                "endDate": "2026-12-07T02:00:00Z", "gameStartTime": "2026-12-06T13:00:00Z",
            }
            arena2_dir = Path(td) / "a2"
            arena2 = bsa.BarbellShadowArena(out_dir=arena2_dir, nav_usd=1000.0)
            arena2.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=_mk_pair_books("YT_NB", "NT_NB", 0.595, 0.605, now_ts),
                deribit_snap={}, espn_games=[g_tight], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                sports_events=[{"id": "EV_NB", "title": "Celtics vs. Heat", "markets": [m_tight]}],
                espn_fetched_ts=now_ts - 5.0,
            )
            self.assertEqual(_read_jsonl(arena2_dir / "live_graduated_signals.jsonl"), [])
            fp2 = json.loads((arena2_dir / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertIn("M_TIGHT_NOBUY", fp2["markets"])
            self.assertAlmostEqual(fp2["markets"]["M_TIGHT_NOBUY"]["p_yes"], 0.60, places=3)

    # ------------------------------------------------------------------
    # 8. Tier-2 Feed 1: Deribit currency=USDC Linear Options -> T4C & T5G
    # ------------------------------------------------------------------
    def test_08_tier2_feed1_deribit_usdc_linear_options_in_t4c_and_t5g(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        usdc_rows = [
            {"instrument_name": "SOL_USDC-11DEC26-150-C", "mark_iv": 82.0, "bid_price": 6.0, "ask_price": 7.0, "underlying_price": 140.0},
            {"instrument_name": "SOL_USDC-11DEC26-160-C", "mark_iv": 85.0, "bid_price": 3.0, "ask_price": 3.6, "underlying_price": 140.0},
            {"instrument_name": "XRP_USDC-11DEC26-2d25-C", "mark_iv": 90.0, "bid_price": 0.12, "ask_price": 0.15, "underlying_price": 2.05},
            {"instrument_name": "XRP_USDC-11DEC26-2d5-C", "mark_iv": 94.0, "bid_price": 0.06, "ask_price": 0.08, "underlying_price": 2.05},
            {"instrument_name": "HYPE_USDC-11DEC26-30-C", "mark_iv": 115.0, "bid_price": 2.0, "ask_price": 2.4, "underlying_price": 26.0},
            {"instrument_name": "AVAX_USDC-11DEC26-40-C", "mark_iv": 88.0, "bid_price": 1.8, "ask_price": 2.2, "underlying_price": 35.0},
            # Wide-spread junk (> 0.60) MUST be filtered out!
            {"instrument_name": "XRP_USDC-11DEC26-5-C", "mark_iv": 180.0, "bid_price": 0.01, "ask_price": 0.05, "underlying_price": 2.05},
        ]

        seen_urls: List[str] = []
        def _fake_deribit(url: str, timeout: float = 8.0) -> Any:
            seen_urls.append(url)
            if "currency=USDC" in url:
                return {"result": usdc_rows}
            if "get_index_price" in url:
                return {"result": {"index_price": 90000.0 if "btc" in url else 3200.0}}
            return {"result": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_deribit), mock.patch.object(bsa.time, "time", return_value=now_ts):
            snap = bsa.fetch_deribit_iv_snapshot()

        usdc_calls = [u for u in seen_urls if "currency=USDC" in u]
        self.assertEqual(len(usdc_calls), 1, "Must query Deribit currency=USDC in exactly 1 HTTP call")
        for asset in ("SOL", "XRP", "HYPE", "AVAX"):
            self.assertIn(asset, snap)
        self.assertAlmostEqual(snap["XRP"]["spot"], 2.05, places=3)
        xrp_strikes = sorted(k for _, k, _ in snap["XRP"]["options"])
        self.assertEqual(xrp_strikes, [2.25, 2.5])  # `2d25` parsed accurately & wide `5` dropped!

        # Feed USDC snapshot into T4C & T5G via run_cycle_with_data!
        exp_iso = "2026-12-08T17:00:00Z"
        bar_iso = "2026-12-09T05:00:00Z"  # Dec 8 midnight ET!
        m_xrp_exp = {
            "id": "M_XRP_EXP", "question": "Will XRP be above $2.25 on December 8?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_XE", "N_XE"]',
            "volumeNum": 40000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": exp_iso,
        }
        m_xrp_bar = {
            "id": "M_XRP_BAR", "question": "Will XRP hit $2.25 by December 8?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_XB", "N_XB"]',
            "volumeNum": 30000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": bar_iso,
        }
        # BS P(XRP > 2.25) at spot=2.05, iv=0.90, T=2.2d ~ 0.245; price exp at 0.36 (NO edge for T4C!)
        # Wait: let's price exp at 0.26 (fair!) and bar at 0.36 (underpriced vs ~0.55 reflection -> YES for T5G!),
        # and also add a mispriced SOL expiry for T4C!
        m_sol_exp = {
            "id": "M_SOL_EXP", "question": "Will Solana be above $150 on December 8?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y_SE", "N_SE"]',
            "volumeNum": 45000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": exp_iso,
        }
        books = {}
        books.update(_mk_pair_books("Y_XE", "N_XE", 0.11, 0.13, now_ts))  # fair for XRP expiry (~0.09) -> T5G anchor
        books.update(_mk_pair_books("Y_XB", "N_XB", 0.39, 0.41, now_ts))  # overpriced XRP barrier vs ~0.24 -> T5G NO!
        books.update(_mk_pair_books("Y_SE", "N_SE", 0.27, 0.29, now_ts))  # overpriced SOL expiry vs ~0.13 -> T4C NO!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_ladder_markets=[m_xrp_exp, m_sol_exp],
                crypto_barrier_markets=[m_xrp_bar],
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            by_tr = {(s["track_id"], s["market_id"]): s for s in sigs}
            self.assertIn(("T4C_MIDRANGE_DERIBIT_IV_SKEW", "M_SOL_EXP"), by_tr)
            self.assertEqual(by_tr[("T4C_MIDRANGE_DERIBIT_IV_SKEW", "M_SOL_EXP")]["asset"], "SOL")
            self.assertAlmostEqual(by_tr[("T4C_MIDRANGE_DERIBIT_IV_SKEW", "M_SOL_EXP")]["strike"], 150.0, places=2)
            self.assertAlmostEqual(by_tr[("T4C_MIDRANGE_DERIBIT_IV_SKEW", "M_SOL_EXP")]["fee_rate"], 0.01, places=4)
            self.assertIn(("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "M_XRP_BAR"), by_tr)
            self.assertEqual(by_tr[("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "M_XRP_BAR")]["asset"], "XRP")
            self.assertAlmostEqual(by_tr[("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "M_XRP_BAR")]["strike"], 2.25, places=2)
            self.assertEqual(by_tr[("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "M_XRP_BAR")]["side"], "NO")

    # ------------------------------------------------------------------
    # 9. Tier-2 Feed 2: Kalshi Exact-Airport Weather -> T5B (HOU/LAX ok, MIA/NYC/DAL/CHI blocked)
    # ------------------------------------------------------------------
    def test_09_tier2_feed2_kalshi_exact_airport_weather_in_t5b(self) -> None:
        self.assertEqual(KALSHI_EXACT_WEATHER_SERIES.get("KXHIGHTHOU"), "KHOU")
        for banned in ("KMIA", "KDAL", "KLGA", "KORD"):
            self.assertNotIn(banned, KALSHI_EXACT_WEATHER_SERIES.values())

        now_ts = datetime(2026, 12, 6, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        # PCL-074: T5B Kalshi weather requires future local day (`D+1`: 2026-12-07) to avoid same-day CLI vs hourly METAR divergence.
        kalshi_snap = {
            "weather": [
                {"series": "KXHIGHTHOU", "station": "KHOU", "date_ymd": "2026-12-07", "ticker": "KXHIGHTHOU-26DEC07-B70", "strike_type": "between", "floor_strike": 70.0, "cap_strike": 71.0, "yes_bid": 0.44, "yes_ask": 0.46},
                {"series": "KXHIGHLAX", "station": "KLAX", "date_ymd": "2026-12-07", "ticker": "KXHIGHLAX-26DEC07-B68", "strike_type": "between", "floor_strike": 68.0, "cap_strike": 69.0, "yes_bid": 0.51, "yes_ask": 0.53},
                # Same-day D+0 Houston MUST be vetoed by `wx_same_day_cli_metar_veto`!
                {"series": "KXHIGHTHOU", "station": "KHOU", "date_ymd": "2026-12-06", "ticker": "KXHIGHTHOU-26DEC06-B76", "strike_type": "between", "floor_strike": 76.0, "cap_strike": 77.0, "yes_bid": 0.00, "yes_ask": 0.01},
                # Even if an adversarial Miami/NYC row slipped in, T5B MUST block it!
                {"series": "KXHIGHMIA", "station": "KMIA", "date_ymd": "2026-12-07", "ticker": "KXHIGHMIA-26DEC07-B80", "strike_type": "between", "floor_strike": 80.0, "cap_strike": 81.0, "yes_bid": 0.55, "yes_ask": 0.57},
                {"series": "KXHIGHNY", "station": "KLGA", "date_ymd": "2026-12-07", "ticker": "KXHIGHNY-26DEC07-B48", "strike_type": "between", "floor_strike": 48.0, "cap_strike": 49.0, "yes_bid": 0.55, "yes_ask": 0.57},
            ],
            "price": [], "sports": [], "esports": [], "sports_spreads": [], "sports_totals": [],
        }
        wx_mkts = [
            {
                "id": "M_HOU_TK", "question": "Highest temperature in Houston 70-71°F on December 7?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YH", "NH"]',
                "volumeNum": 4000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T12:00:00Z",
            },
            {
                "id": "M_LAX_MK", "question": "Highest temperature in Los Angeles 68-69°F on December 7?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YL", "NL"]',
                "volumeNum": 4000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T12:00:00Z",
            },
            {
                "id": "M_HOU_D0_BLK", "question": "Highest temperature in Houston 76-77°F on December 6?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YH", "NH"]',
                "volumeNum": 9000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-06T12:00:00Z",
            },
            {
                "id": "M_MIA_BLK", "question": "Highest temperature in Miami 80-81°F on December 7?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YM", "NM"]',
                "volumeNum": 9000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T12:00:00Z",
            },
            {
                "id": "M_NYC_BLK", "question": "Highest temperature in New York City 48-49°F on December 7?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YN", "NN"]',
                "volumeNum": 9000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T12:00:00Z",
            },
        ]
        books = {}
        # Houston: wide edge -> TAKER (ask 0.39 vs Kalshi 0.45 -> ~5.7c net edge after 1% fee)
        books.update(_mk_pair_books("YH", "NH", 0.37, 0.39, now_ts))
        # LA: smaller ask edge (ask 0.505 -> < 2c taker) -> 0%-fee MAKER fallback at 0.485 (step-in FIFO #1!)
        books.update(_mk_pair_books("YL", "NL", 0.47, 0.505, now_ts))
        books.update(_mk_pair_books("YM", "NM", 0.40, 0.42, now_ts))
        books.update(_mk_pair_books("YN", "NN", 0.40, 0.42, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                weather_markets=wx_mkts, kalshi_snap=kalshi_snap,
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            by_mid = {s["market_id"]: s for s in sigs if s["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"}
            self.assertEqual(set(by_mid.keys()), {"M_HOU_TK", "M_LAX_MK"})
            self.assertEqual(by_mid["M_HOU_TK"]["execution_mode"], "TAKER")
            self.assertEqual(by_mid["M_LAX_MK"]["execution_mode"], "POST_ONLY_MAKER")
            self.assertGreater(by_mid["M_LAX_MK"]["limit_px"], 0.47)  # stepped in FIFO #1!

    # ------------------------------------------------------------------
    # 10. Tier-2 Feed 3: Kalshi Esports (CS2/DOTA2/LOL) -> T5B Fail-Closed
    # ------------------------------------------------------------------
    def test_10_tier2_feed3_kalshi_esports_in_t5b(self) -> None:
        now_ts = datetime(2026, 12, 6, 14, 0, 0, tzinfo=timezone.utc).timestamp()
        gs_iso = "2026-12-06T18:00:00Z"  # 2026-12-06 13:00 EST -> 2026-12-06
        wrong_gs_iso = "2026-12-08T18:00:00Z"

        # 10a. Verify fetch_kalshi_oracle_snapshot parses KXCS2GAME / KXDOTA2GAME / KXLOLGAME into "esports"
        def _fake_k_oracle(url: str, timeout: float = 7.0) -> Any:
            if "series_ticker=KXCS2GAME" in url:
                return {"markets": [
                    {"event_ticker": "KXCS2GAME-26DEC06LIQNAV", "ticker": "KXCS2GAME-26DEC06LIQNAV-LIQ", "yes_sub_title": "Team Liquid", "yes_bid_dollars": 0.41, "yes_ask_dollars": 0.43, "close_time": "2026-12-06T23:00:00Z"},
                    {"event_ticker": "KXCS2GAME-26DEC06LIQNAV", "ticker": "KXCS2GAME-26DEC06LIQNAV-NAV", "yes_sub_title": "NAVI", "yes_bid_dollars": 0.57, "yes_ask_dollars": 0.59, "close_time": "2026-12-06T23:00:00Z"},
                ]}
            return {"markets": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_k_oracle):
            ks = bsa.fetch_kalshi_oracle_snapshot(now_ts)
        self.assertEqual(len(ks["esports"]), 1)
        self.assertEqual(ks["esports"][0]["game"], "CS2")
        self.assertEqual(ks["esports"][0]["game_date_ymd"], "2026-12-06")

        # 10b. Run T5B on 3 esports events:
        #   - E_CS2_OK: CS2 Team Liquid vs NAVI on Dec 6 with wide 0.32/0.44 book -> MUST fire FIFO #1 maker!
        #   - E_DOTA_COLLIDE: Dota 2 Team Liquid vs NAVI on Dec 6 -> MUST BE REJECTED (game-family guard)!
        #   - E_CS2_DATE: CS2 Team Liquid vs NAVI on Dec 8 -> MUST BE REJECTED (date guard)!
        esports_evs = [
            {
                "id": "E_CS2_OK", "title": "Counter-Strike: Team Liquid vs NAVI (BO3)",
                "markets": [{
                    "id": "M_CS2_OK", "sportsMarketType": "moneyline",
                    "question": "Counter-Strike: Team Liquid vs NAVI", "gameStartTime": gs_iso,
                    "outcomes": '["Liquid", "NAVI"]', "clobTokenIds": '["YC_OK", "NC_OK"]',
                    "volumeNum": 15000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                }],
            },
            {
                "id": "E_DOTA_COLLIDE", "title": "Dota 2: Team Liquid vs NAVI (BO3)",
                "markets": [{
                    "id": "M_DOTA_BAD", "sportsMarketType": "moneyline",
                    "question": "Dota 2: Team Liquid vs NAVI", "gameStartTime": gs_iso,
                    "outcomes": '["Liquid", "NAVI"]', "clobTokenIds": '["YD_B", "ND_B"]',
                    "volumeNum": 15000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                }],
            },
            {
                "id": "E_CS2_DATE", "title": "Counter-Strike: Team Liquid vs NAVI (BO3)",
                "markets": [{
                    "id": "M_CS2_BADDATE", "sportsMarketType": "moneyline",
                    "question": "Counter-Strike: Team Liquid vs NAVI", "gameStartTime": wrong_gs_iso,
                    "outcomes": '["Liquid", "NAVI"]', "clobTokenIds": '["YC_BD", "NC_BD"]',
                    "volumeNum": 15000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                }],
            },
        ]
        books = {}
        books.update(_mk_pair_books("YC_OK", "NC_OK", 0.32, 0.44, now_ts))
        books.update(_mk_pair_books("YD_B", "ND_B", 0.32, 0.44, now_ts))
        books.update(_mk_pair_books("YC_BD", "NC_BD", 0.32, 0.44, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                esports_events=esports_evs, kalshi_snap=ks,
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5b_sigs = [s for s in sigs if s["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"]
            self.assertEqual([s["market_id"] for s in t5b_sigs], ["M_CS2_OK"])
            self.assertEqual(t5b_sigs[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(t5b_sigs[0]["side"], "YES")
            self.assertGreater(t5b_sigs[0]["limit_px"], 0.32)  # stepped inside wide spread!
            self.assertLess(t5b_sigs[0]["limit_px"], 0.44)

    # ------------------------------------------------------------------
    # 11. Tier-2 Feed 4: Expanded Kalshi Sports/Macro + KXNCAAMBGAME limit=200
    # ------------------------------------------------------------------
    def test_11_tier2_feed4_kalshi_expanded_sports_macro_and_ncaamb_limit200(self) -> None:
        now_ts = datetime(2026, 12, 6, 14, 0, 0, tzinfo=timezone.utc).timestamp()
        seen_urls: List[str] = []

        def _fake_k_all(url: str, timeout: float = 8.0) -> Any:
            seen_urls.append(url)
            if "series_ticker=KXNCAAMBGAME" in url:
                return {"markets": [
                    {"event_ticker": "KXNCAAMBGAME-26DEC06DUKUNC", "ticker": "T_DUK", "yes_sub_title": "Duke", "yes_bid_dollars": 0.61, "yes_ask_dollars": 0.63, "close_time": "2026-12-07T02:00:00Z"},
                    {"event_ticker": "KXNCAAMBGAME-26DEC06DUKUNC", "ticker": "T_UNC", "yes_sub_title": "North Carolina", "yes_bid_dollars": 0.37, "yes_ask_dollars": 0.39, "close_time": "2026-12-07T02:00:00Z"},
                ]}
            if "series_ticker=KXNCAAMBSPREAD" in url:
                return {"markets": [
                    {"event_ticker": "KXNCAAMBSPREAD-26DEC06DUKUNC", "ticker": "T_SP", "yes_sub_title": "Duke wins by over 4.5 points", "floor_strike": 4.5, "yes_bid_dollars": 0.54, "yes_ask_dollars": 0.56},
                ]}
            if "series_ticker=KXNCAAMBTOTAL" in url:
                return {"markets": [
                    {"event_ticker": "KXNCAAMBTOTAL-26DEC06DUKUNC", "ticker": "T_TOT", "yes_sub_title": "Over 148.5 points", "floor_strike": 148.5, "yes_bid_dollars": 0.51, "yes_ask_dollars": 0.53},
                ]}
            if "series_ticker=KXEPLTOTAL" in url:
                return {"markets": [
                    {"event_ticker": "KXEPLTOTAL-26DEC06ARSCHE", "ticker": "T_EPL_T", "title": "Arsenal vs Chelsea: Total Goals Over 2.5?", "yes_sub_title": "Over 2.5 goals", "floor_strike": 2.5, "yes_bid_dollars": 0.56, "yes_ask_dollars": 0.58},
                ]}
            if "series_ticker=KXCPI&" in url:
                return {"markets": [
                    {"event_ticker": "KXCPI-26DEC", "ticker": "KXCPI-26DEC-T0.3", "title": "December CPI month-over-month above 0.3%?", "yes_sub_title": "Above 0.3%", "strike_type": "greater", "floor_strike": 0.3, "yes_bid_dollars": 0.62, "yes_ask_dollars": 0.64, "close_time": "2026-12-20T13:30:00Z"},
                ]}
            if "series_ticker=KXWTI" in url:
                return {"markets": [
                    {"event_ticker": "KXWTI-26DEC10", "ticker": "KXWTI-26DEC10-T70", "title": "WTI Crude above $70?", "strike_type": "greater", "floor_strike": 70.0, "yes_bid_dollars": 0.58, "yes_ask_dollars": 0.60, "close_time": "2026-12-10T20:00:00Z"},
                ]}
            return {"markets": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_k_all):
            kt5 = bsa.fetch_kalshi_t5b_macro_and_ext_sports(now_ts)
            kor = bsa.fetch_kalshi_oracle_snapshot(now_ts)

        # Verify KXNCAAMBGAME limit=200 & NO 3-way soccer ML (KXEPLGAME / KXUCLGAME)!
        self.assertTrue(any("KXNCAAMBGAME&status=open&limit=200" in u for u in seen_urls))
        self.assertFalse(any("KXEPLGAME" in u or "KXUCLGAME" in u for u in seen_urls))
        self.assertEqual(len(kt5["ext_spreads"]), 1)
        self.assertEqual(len(kt5["ext_totals"]), 1)
        self.assertEqual(len(kor["sports_totals"]), 1)
        self.assertEqual(kor["sports_totals"][0]["league"], "EPL")
        self.assertEqual({r["kind"] for r in kt5["macro"]}, {"CPI", "WTI"})

        # Wire CPI MoM (match!) + CPI YoY (MUST NOT match MoM Kalshi row!) + WTI into T5B!
        macro_evs = [
            {
                "id": "EV_CPI_MOM", "title": "December CPI month-over-month inflation", "endDate": "2026-12-20T13:30:00Z",
                "markets": [{
                    "id": "M_CPI_MOM", "question": "Will December CPI be above 0.3%?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YC_M", "NC_M"]',
                    "volumeNum": 15000.0, "feesEnabled": True, "feeType": "economics", "endDate": "2026-12-20T13:30:00Z",
                }],
            },
            {
                "id": "EV_CPI_YOY", "title": "December CPI year-over-year inflation", "endDate": "2026-12-20T13:30:00Z",
                "markets": [{
                    "id": "M_CPI_YOY", "question": "Will December CPI be above 0.3%?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YC_Y", "NC_Y"]',
                    "volumeNum": 15000.0, "feesEnabled": True, "feeType": "economics", "endDate": "2026-12-20T13:30:00Z",
                }],
            },
        ]
        wti_mkt = {
            "id": "M_WTI_70", "question": "Will Crude Oil (CL) close above $70 on December 10?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["YW", "NW"]',
            "volumeNum": 12000.0, "feesEnabled": True, "feeType": "finance", "endDate": "2026-12-10T20:00:00Z",
        }
        books = {}
        books.update(_mk_pair_books("YC_M", "NC_M", 0.54, 0.56, now_ts))
        books.update(_mk_pair_books("YC_Y", "NC_Y", 0.54, 0.56, now_ts))
        books.update(_mk_pair_books("YW", "NW", 0.50, 0.52, now_ts))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                macro_events=macro_evs, equity_markets=[wti_mkt], kalshi_t5b_snap=kt5,
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5b_mids = {s["market_id"] for s in sigs if s["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"}
            self.assertEqual(t5b_mids, {"M_CPI_MOM", "M_WTI_70"})
            self.assertNotIn("M_CPI_YOY", t5b_mids)

    # ------------------------------------------------------------------
    # 12. Tier-2 Feed 5: Kalshi NBA/NFL Player Props & T5B Queue Hygiene
    # ------------------------------------------------------------------
    def test_12_tier2_feed5_kalshi_player_props_and_t5b_queue_hygiene(self) -> None:
        now_ts = datetime(2026, 12, 6, 15, 0, 0, tzinfo=timezone.utc).timestamp()

        # 12a. Fail-closed Kalshi & Polymarket player prop parsers
        k_pts = bsa._parse_kalshi_player_prop_row(
            {
                "event_ticker": "KXNBAPTS-26DEC06LALDEN", "ticker": "KXNBAPTS-26DEC06LALDEN-LBJ25",
                "title": "LeBron James Jr. to score 25+ points?", "yes_sub_title": "LeBron James Jr.: 25+ points",
                "floor_strike": 24.5, "strike_type": "greater", "yes_bid_dollars": 0.56, "yes_ask_dollars": 0.58,
            },
            series="KXNBAPTS", league="NBA", stat_type="PTS",
        )
        self.assertIsNotNone(k_pts)
        self.assertEqual(k_pts["player_norm"], "lebron james")
        self.assertEqual(k_pts["ou_line"], 24.5)

        # Reject combo stats (`pts+reb`) and integer lines!
        self.assertIsNone(bsa.parse_pm_player_prop_question("LeBron James: Points+Rebounds O/U 34.5"))
        self.assertIsNone(bsa.parse_pm_player_prop_question("LeBron James: Points O/U 25"))
        self.assertEqual(
            bsa.parse_pm_player_prop_question("LeBron James: Points O/U 24.5"),
            ("lebron james", "PTS", 24.5),
        )
        self.assertEqual(
            bsa.parse_pm_player_prop_question("Patrick Mahomes: Passing Yards O/U 269.5"),
            ("patrick mahomes", "PASS_YDS", 269.5),
        )
        self.assertEqual(
            bsa.parse_pm_player_prop_question("Ja'Marr Chase: Receiving Yards O/U 84.5"),
            ("jamarr chase", "REC_YDS", 84.5),
        )

        # 12b. E2E T5B player prop execution on wide prop book (0.10/0.57 vs Kalshi 0.57) + reject wrong line/date
        prop_mkts = [
            {
                "id": "M_PROP_OK", "sportsMarketType": "points",
                "question": "LeBron James: Points O/U 24.5",
                "outcomes": '["Over", "Under"]', "clobTokenIds": '["YP_OK", "NP_OK"]',
                "volumeNum": 2500.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                "gameStartTime": "2026-12-07T01:00:00Z",  # 2026-12-06 20:00 EST -> 2026-12-06!
            },
            {
                "id": "M_PROP_LINE", "sportsMarketType": "points",
                "question": "LeBron James: Points O/U 25.5",
                "outcomes": '["Over", "Under"]', "clobTokenIds": '["YP_LN", "NP_LN"]',
                "volumeNum": 2500.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                "gameStartTime": "2026-12-07T01:00:00Z",
            },
            {
                "id": "M_PROP_DATE", "sportsMarketType": "points",
                "question": "LeBron James: Points O/U 24.5",
                "outcomes": '["Over", "Under"]', "clobTokenIds": '["YP_DT", "NP_DT"]',
                "volumeNum": 2500.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                "gameStartTime": "2026-12-09T01:00:00Z",  # Dec 8 EST -> wrong date!
            },
        ]
        books = {}
        books.update(_mk_pair_books("YP_OK", "NP_OK", 0.10, 0.57, now_ts, bid_sz=200.0, ask_sz=200.0))
        books.update(_mk_pair_books("YP_LN", "NP_LN", 0.10, 0.57, now_ts, bid_sz=200.0, ask_sz=200.0))
        books.update(_mk_pair_books("YP_DT", "NP_DT", 0.10, 0.57, now_ts, bid_sz=200.0, ask_sz=200.0))
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                prop_markets=prop_mkts, kalshi_t5b_snap={"macro": [], "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": [k_pts]},
            )
            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            t5b_sigs = [s for s in sigs if s["track_id"] == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"]
            self.assertEqual([s["market_id"] for s in t5b_sigs], ["M_PROP_OK"])
            self.assertEqual(t5b_sigs[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(t5b_sigs[0]["side"], "YES")
            # Steps cleanly inside wide 0.10/0.57 book to FIFO #1 (~0.52) without burying at 0.10 or crossing 0.57!
            self.assertGreaterEqual(t5b_sigs[0]["limit_px"], 0.45)
            self.assertLess(t5b_sigs[0]["limit_px"], 0.57)

        # 12c. T5B Queue Hygiene:
        #   - On 2c spread (0.48/0.50), step in +1 tick (0.49) to FIFO #1 EVEN IF 0.48 has a $5,000 wall!
        c_step = evaluate_t5b_kalshi_macro_and_maker_oracle(
            domain="SPORTS_MAKER", series_tag="KXNBAGAME", date_tag="EV1", kalshi_ticker="K1",
            kalshi_yes_bid=0.54, kalshi_yes_ask=0.56, market_id="M_STEP", event_id="EV1",
            question="Lakers vs Nuggets",
            yes_book=_mk_book("Y_ST", 0.48, 0.50, now_ts, bid_sz=12000.0),  # $5,760 wall at 0.48!
            no_book=_mk_book("N_ST", 0.50, 0.52, now_ts),
            volume_usd=20000.0, category="sports", fees_enabled=True, fee_type="sports_fees_v2",
            max_l1_queue_usd=1000.0,
        )
        self.assertIsNotNone(c_step)
        self.assertAlmostEqual(c_step["limit_px"], 0.49, places=4)
        self.assertAlmostEqual(c_step["queue_ahead_usd"], 0.0, places=2)

        #   - On 1c spread (0.49/0.50), SKIP if L1 bid wall > $1,000 ($2,450), QUOTE if <= $1,000 ($392)!
        c_wall = evaluate_t5b_kalshi_macro_and_maker_oracle(
            domain="SPORTS_MAKER", series_tag="KXNBAGAME", date_tag="EV2", kalshi_ticker="K2",
            kalshi_yes_bid=0.54, kalshi_yes_ask=0.56, market_id="M_WALL", event_id="EV2",
            question="Lakers vs Nuggets",
            yes_book=_mk_book("Y_WL", 0.49, 0.50, now_ts, bid_sz=5000.0),  # $2,450 wall!
            no_book=_mk_book("N_WL", 0.50, 0.51, now_ts),
            volume_usd=20000.0, category="sports", fees_enabled=True, fee_type="sports_fees_v2",
            max_l1_queue_usd=1000.0,
        )
        self.assertIsNone(c_wall, "1c-spread book with >$1,000 L1 bid wall MUST be skipped")

        c_thin = evaluate_t5b_kalshi_macro_and_maker_oracle(
            domain="SPORTS_MAKER", series_tag="KXNBAGAME", date_tag="EV3", kalshi_ticker="K3",
            kalshi_yes_bid=0.54, kalshi_yes_ask=0.56, market_id="M_THIN", event_id="EV3",
            question="Lakers vs Nuggets",
            yes_book=_mk_book("Y_TH", 0.49, 0.50, now_ts, bid_sz=800.0),  # $392 wall <= $1,000
            no_book=_mk_book("N_TH", 0.50, 0.51, now_ts),
            volume_usd=20000.0, category="sports", fees_enabled=True, fee_type="sports_fees_v2",
            max_l1_queue_usd=1000.0,
        )
        self.assertIsNotNone(c_thin)
        self.assertAlmostEqual(c_thin["limit_px"], 0.49, places=4)

        # 13b. Adversarial QA regressions (P0-3 fair-prob poisoning, P0-4 CPI month-over-month, P1-2 T3E obs_count)
        now_adv = datetime(2026, 12, 6, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        # P0-4: `_parse_macro_threshold_and_dir` MUST reject exact-point & range CPI, strip month-over-month,
        #       and support `>=` / `<=` outside word boundaries!
        self.assertIsNone(bsa._parse_macro_threshold_and_dir("US CPI (month-over-month) in December? Will US CPI be 0.3%?"))
        self.assertIsNone(bsa._parse_macro_threshold_and_dir("Will US CPI be between 0.2% and 0.3%?"))
        self.assertIsNone(bsa._parse_macro_threshold_and_dir("Will US CPI be 0.2% to 0.3%?"))
        self.assertEqual(
            bsa._parse_macro_threshold_and_dir("US CPI (month-over-month) in December? Will US CPI be below 0.2%?"),
            (0.2, "less"),
        )
        self.assertEqual(bsa._parse_macro_threshold_and_dir("Will CPI be >= 3.0%?"), (3.0, "greater"))
        self.assertEqual(bsa._parse_macro_threshold_and_dir("Will Unemployment be <= 4.1%?"), (4.1, "less"))

        # P0-3 & P1-2: Stale >12c T2B ESPN, wide-spread Kalshi (0.02/0.92), and T3E obs_count==0 MUST NOT write fair_probs!
        with tempfile.TemporaryDirectory() as td:
            arena_adv = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            g_stale = {
                "league": "NBA", "event_id": "NBA_STALE", "game_state": "PREGAME",
                "start_ts": now_adv + 3600.0,
                "home_name": "Boston Celtics", "home_short": "Celtics",
                "away_name": "Miami Heat", "away_short": "Heat",
                "home_aliases": ["Celtics", "Boston Celtics"], "away_aliases": ["Heat", "Miami Heat"],
                "three_way": False, "p_home": 0.50, "p_away": 0.50,
            }
            m_stale = {
                "id": "M_T2B_STALE_SURGE", "sportsMarketType": "moneyline", "question": "Celtics vs. Heat",
                "outcomes": '["Celtics", "Heat"]', "clobTokenIds": '["YT_ST", "NT_ST"]',
                "volumeNum": 50000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
                "endDate": "2026-12-07T02:00:00Z", "gameStartTime": "2026-12-06T16:00:00Z",
            }
            m_wide_k = {
                "id": "M_T5B_WIDE_K", "sportsMarketType": "moneyline",
                "question": "Counter-Strike: Team Liquid vs NAVI", "gameStartTime": "2026-12-06T18:00:00Z",
                "outcomes": '["Liquid", "NAVI"]', "clobTokenIds": '["YT_WK", "NT_WK"]',
                "volumeNum": 15000.0, "feesEnabled": True, "feeType": "sports_fees_v2",
            }
            m_obs0 = {
                "id": "M_T3E_OBS0", "question": "Highest temperature in Seattle 54°F or higher on December 6?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YT_O0", "NT_O0"]',
                "volumeNum": 10000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-07T07:00:00Z",
            }
            bks_adv: Dict[str, L2BookSnapshot] = {}
            # Market surged from 0.50 -> 0.68 (18c > 12c guard) while ESPN still says 0.50!
            bks_adv.update(_mk_pair_books("YT_ST", "NT_ST", 0.67, 0.69, now_adv))
            bks_adv.update(_mk_pair_books("YT_WK", "NT_WK", 0.45, 0.47, now_adv))
            bks_adv.update(_mk_pair_books("YT_O0", "NT_O0", 0.96, 0.97, now_adv))
            arena_adv.run_cycle_with_data(
                now_ts=now_adv, top_events=[], newest_markets=[], disputed_markets=[],
                books=bks_adv, deribit_snap={}, espn_games=[g_stale], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                sports_events=[{"id": "EV_ST", "title": "Celtics vs. Heat", "markets": [m_stale]}],
                esports_events=[{"id": "EV_WK", "title": "Counter-Strike: Team Liquid vs NAVI (BO3)", "markets": [m_wide_k]}],
                kalshi_snap={
                    "weather": [], "price": [], "sports": [], "sports_spreads": [], "sports_totals": [],
                    # One wide-spread leg (0.02/0.92 -> spread 0.90!) MUST NOT poison fair_probs!
                    "esports": [{
                        "series": "KXCS2GAME", "game": "CS2", "event_ticker": "KXCS2GAME-26DEC06LIQNAV",
                        "game_date_ymd": "2026-12-06", "team0": "Team Liquid", "team1": "NAVI",
                        "t0_bid": 0.02, "t0_ask": 0.92, "t0_ticker": "T0",
                        "t1_bid": 0.57, "t1_ask": 0.59, "t1_ticker": "T1",
                    }],
                },
                metar_obs={"KSEA": {"2026-12-06": {"max_c": 14.0, "latest_c": 13.5, "local_hour": 14.0, "obs_count": 0, "is_today": True, "has_maintenance_flag": False}}},
                metar_weather_markets=[m_obs0],
                espn_fetched_ts=now_adv - 5.0,
            )
            fp_adv = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertNotIn("M_T2B_STALE_SURGE", fp_adv["markets"])
            self.assertNotIn("M_T5B_WIDE_K", fp_adv["markets"])
            self.assertNotIn("M_T3E_OBS0", fp_adv["markets"])

        # P0-3 (T5G else branch): exact tte_barrier_sec != tte_expiry_sec reflection (NOT naive 1.85x!)
        # 2.5d barrier vs 1.5d expiry at spot=92800, strike=95000, iv=0.80, exp_mid=0.33 ->
        # naive 1.85 * 0.33 = 0.6105, whereas exact reflection ratio > 2.05 -> fair prob > 0.67!
        now_5g = datetime(2026, 12, 5, 17, 0, 0, tzinfo=timezone.utc).timestamp()
        m_5g_exp = {
            "id": "M_5G_EX_ELSE", "question": "Will Bitcoin be above $95,000 on December 7?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y5GE", "N5GE"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": "2026-12-07T05:00:00Z",  # 1.5d TTE (Dec 6/7)
        }
        m_5g_bar = {
            "id": "M_5G_BR_ELSE", "question": "Will Bitcoin hit $95,000 by December 7?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["Y5GB", "N5GB"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": "2026-12-08T05:00:00Z",  # 2.5d TTE (+1.0d extra barrier horizon!)
        }
        # Price barrier right at ~0.72 so no BUY edge fires (enters `else` branch!) while fair prob is recorded!
        bks_5g = {}
        bks_5g.update(_mk_pair_books("Y5GE", "N5GE", 0.32, 0.34, now_5g))
        bks_5g.update(_mk_pair_books("Y5GB", "N5GB", 0.71, 0.73, now_5g))
        ds_5g = {"BTC": {"spot": 92800.0, "options": [(1.5, 95000.0, 0.80), (2.5, 95000.0, 0.80)]}}
        with tempfile.TemporaryDirectory() as td:
            arena_5g = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena_5g.run_cycle_with_data(
                now_ts=now_5g, top_events=[], newest_markets=[], disputed_markets=[],
                books=bks_5g, deribit_snap=ds_5g, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_barrier_markets=[m_5g_bar], crypto_ladder_markets=[m_5g_exp],
            )
            t5g_sigs = [
                r for r in _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
                if r.get("track_id") == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"
            ]
            self.assertEqual(t5g_sigs, [])
            fp_5g = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertIn("M_5G_BR_ELSE", fp_5g["markets"])
            # Must reflect exact +1.0d barrier horizon (> 0.67), NOT naive 1.85 * 0.33 = 0.6105!
            self.assertGreater(fp_5g["markets"]["M_5G_BR_ELSE"]["p_yes"], 0.67)

    # ------------------------------------------------------------------
    # 13. Zero-CRLF & Zero-Trust PermissionGate Hygiene
    # ------------------------------------------------------------------
    def test_13_zero_crlf_and_zero_trust_permission_gate(self) -> None:
        owned = (
            "scripts/barbell_shadow_arena.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "tests/test_pcl069_barbell_zero_signal_and_alpha_feeds.py",
        )
        for rel in owned:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}!")
        ok, vio = PermissionGate().inspect_candidate_diff(list(owned), "# pcl069 barbell zero-signal & tier-2 feeds")
        self.assertTrue(ok, f"PermissionGate rejected owned files: {vio}")


    # ------------------------------------------------------------------
    # 14. T4B Deribit Wing-Disagreement Veto & Asset/Strike Propagation
    # ------------------------------------------------------------------
    def test_14_t4b_deribit_wing_disagreement_veto_and_asset_strike_propagation(self) -> None:
        now_ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        exp_iso = "2026-12-08T12:00:00Z"  # exact 2.0d TTE

        # Reproduce ETH <= $1,300 (NO on "above $1,300"): distorted $1,200 retail tail bids pull
        # P(ETH > $1,200) down to 0.80, inflating probit c_4b p_NO(1300) to ~0.3099!
        rungs_mkts = [
            {
                "id": "M_ETH_1200", "question": "Will Ethereum be above $1,200 on December 8?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YE12", "NE12"]',
                "volumeNum": 35000.0, "feesEnabled": True, "feeType": "crypto_fees_v2", "endDate": exp_iso,
            },
            {
                "id": "M_ETH_1300", "question": "Will Ethereum be above $1,300 on December 8?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YE13", "NE13"]',
                "volumeNum": 45000.0, "feesEnabled": True, "feeType": "crypto_fees_v2", "endDate": exp_iso,
            },
            {
                "id": "M_ETH_1400", "question": "Will Ethereum be above $1,400 on December 8?",
                "outcomes": '["Yes", "No"]', "clobTokenIds": '["YE14", "NE14"]',
                "volumeNum": 40000.0, "feesEnabled": True, "feeType": "crypto_fees_v2", "endDate": exp_iso,
            },
        ]
        books: Dict[str, L2BookSnapshot] = {}
        books.update(_mk_pair_books("YE12", "NE12", 0.79, 0.81, now_ts))  # mid = 0.80 (distorted tail!)
        books.update(_mk_pair_books("YE13", "NE13", 0.78, 0.80, now_ts))  # NO ask = 0.22 vs probit p_NO ~ 0.31!
        books.update(_mk_pair_books("YE14", "NE14", 0.56, 0.58, now_ts))  # mid = 0.57

        # 14a. Deribit implies P(ETH <= $1,300) ~ 0.1525 (spot=1375, iv=0.72, T=2.0d):
        #      diff = 0.3099 - 0.1525 = +0.157 > 0.08 -> MUST VETO both shadow & live T4B!
        deribit_disagree = {"ETH": {"spot": 1375.0, "options": [(2.0, 1200.0, 0.72), (2.0, 1300.0, 0.72), (2.0, 1400.0, 0.72)]}}
        with tempfile.TemporaryDirectory() as td:
            arena_v = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena_v.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_disagree, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_ladder_markets=rungs_mkts,
            )
            sigs_v = [s for s in _read_jsonl(Path(td) / "live_graduated_signals.jsonl") if s["track_id"] == "T4B_STRIKE_LADDER_CONVEXITY_RV"]
            self.assertEqual(sigs_v, [], "Distorted ETH $1,300 T4B wing MUST be vetoed when Deribit disagrees > 8c!")
            self.assertEqual(arena_v.state["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["open_positions"], {})
            self.assertGreaterEqual(
                arena_v.state["feed_health"]["track_reject_diag"]["T4B"].get("t4b_deribit_wing_veto", 0), 1
            )

        # 14b. Aligned Deribit wing (spot=1340, iv=0.80, T=2.0d -> Deribit p_NO ~ 0.315, diff <= 8c):
        #      MUST PASS cleanly and propagate explicit `"asset": "ETH"` and `"strike": 1300.0`!
        deribit_aligned = {"ETH": {"spot": 1340.0, "options": [(2.0, 1200.0, 0.80), (2.0, 1300.0, 0.80), (2.0, 1400.0, 0.80)]}}
        with tempfile.TemporaryDirectory() as td:
            arena_ok = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena_ok.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_aligned, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_ladder_markets=rungs_mkts,
            )
            sigs_ok = [s for s in _read_jsonl(Path(td) / "live_graduated_signals.jsonl") if s["track_id"] == "T4B_STRIKE_LADDER_CONVEXITY_RV"]
            self.assertEqual(len(sigs_ok), 1)
            self.assertEqual(sigs_ok[0]["market_id"], "M_ETH_1300")
            self.assertEqual(sigs_ok[0]["side"], "NO")
            self.assertEqual(sigs_ok[0]["asset"], "ETH")
            self.assertAlmostEqual(sigs_ok[0]["strike"], 1300.0, places=2)


if __name__ == "__main__":
    unittest.main()
