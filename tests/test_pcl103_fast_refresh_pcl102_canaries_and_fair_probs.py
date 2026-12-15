"""
PCL-103 Regression & Adversarial Suite:
1. `run_live_fast_refresh()` evaluates ALL 6 PCL-102 promoted live canary tracks
   (`T7A`, `T8A`, `T8B`, `T8D`, `T9J`, `T9K`) every ~45s and refreshes stale Wave-7/8 oracles
   (`Kalshi Wave7`, `Multi-Venue Crypto`, `Yahoo Vol Indices`, `Equity/Commodity Vol`) when already
   initialized (`cache_ts > 0`), keeping live signals <= 120s and `barbell_live_fair_probs.json` fresh.
2. Offline / unseeded `cache_ts == 0.0` Wave-7/8 caches trigger ZERO unintended external HTTP calls,
   and `BarbellStopRequested` propagates cleanly out of stale oracle refreshers.
3. `_run_live_cycle_impl()` partitions `esports_toks` (`52 pre + 24 non-pinned in-play <= 76`) and
   `esports_events` (`9 pre + 3 non-pinned in-play` inside 12-cap) so active in-play `T7A`/`T5H` are
   never starved by 12+ pregame events, bumps `tennis_events` cap to `10` for `T8B`/`T8D`, and isolates
   `TRX` + `top_events` extras in `t9k_extra_mkts` / `t9j_extra_mkts` so `T2C`/`T4C` never touch `TRX`.
4. `compute_t7a_esports_live_bands()` & `compute_t5j_behavioral_view()` ensure `T7A` (both
   `no_live_triangle_edge` and `_pinned_fair_prob_only`) and `T5J` (`HYP007R` / `HYP018` on `no_signal`)
   keep `barbell_live_fair_probs.json` fresh identically to entry scoring.
5. `DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, `compute_harvester_code_changed == False`
   (zero live harvester restart), pure LF (`0` CRLF), and `PermissionGate == (True, [])`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.deploy_polymarket_live as deploy_mod  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    evaluate_t5j_zero_fee_upspike_fade_and_polarity,
    evaluate_t7a_esports_live_map1_and_series_triangle_rv,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import _read_recent_signals  # noqa: E402

NOW_TS = 4_100_000_000.0
TEST_REL = "tests/test_pcl103_fast_refresh_pcl102_canaries_and_fair_probs.py"


def _iso_z(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ymd_z(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d")


def _book(tok: str, bid: float, ask: float, ts: float = NOW_TS, *, sz: float = 50.0) -> bsa.L2BookSnapshot:
    return bsa.L2BookSnapshot(token_id=tok, bids=[(round(bid, 4), sz)], asks=[(round(ask, 4), sz)], ts=ts)


def _write_promoted_cfg(root_dir: Path) -> Path:
    cfg_p = root_dir / "strategy_cfg.json"
    cfg_p.write_text(
        json.dumps(
            {
                "riskless_boxes": {
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": [
                        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                        "T2E_EQUITY_COMMODITY_IV_NO",
                        "T3E_LIVE_METAR_WEATHER_LOCK",
                        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "T4G_ESPORTS_BO3_MATH_RV",
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                        "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
                        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                        "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
                        "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
                        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    return cfg_p


def _seed_clean_caches(arena: bsa.BarbellShadowArena, t0: float) -> None:
    arena._deribit_cache = (t0, {})
    arena._espn_cache = (t0, [])
    arena._xtracker_cache = (t0, [])
    arena._hrrr_cache = (t0, {})
    arena._global_wx_ens_cache = (t0, {})
    arena._metar_cache = (t0, {})
    arena._kalshi_cache = (t0, {"weather": [], "price": [], "sports": [], "esports": []})
    arena._kalshi_t5b_cache = (t0, {"macro": [], "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": []})
    arena._esports_cache = (t0, [])
    arena._equity_vol_cache = (t0, {})
    arena._altcoin_vol_cache = (t0, {})
    arena._rewards_cache = (t0, {})
    arena._sports_cache = (t0, [])
    arena._disputed_cache = (t0, [])
    arena._ladder_cache = (t0, [])
    arena._smart_money_cache = (t0, {})
    arena._smart_money_meta_cache = (t0, [])
    arena._ornn_cache = (t0, {})
    arena._fed_futures_cache = (t0, {})
    arena._usgs_cache = (t0, [])
    arena._quake_ev_cache = (t0, [])
    arena._ornn_ev_cache = (t0, [])
    arena._macro_ev_cache = (t0, [])
    arena._sports_tree_cache = (t0, {"alt_trees": [], "ufc": [], "tennis": []})
    arena._prop_mkts_cache = (t0, [])
    arena._soccer_paired_cache = (t0, [])
    arena._hit_barrier_ev_cache = (t0, [])
    arena._kalshi_t7c_cache = (t0, {"nba_ext_props": [], "us_1h_lines": [], "eu_soccer": []})
    arena._kalshi_wave7_cache = (
        t0,
        {
            "esports_cod": [],
            "esports_maps": [],
            "esports_spreads": [],
            "tennis_ml": [],
            "tennis_sets": [],
            "eu_soccer_ext": [],
            "eu_soccer_3way": [],
        },
    )
    arena._mv_opt_cache = (t0, {"OKX": {}, "BYBIT": {}})
    arena._yahoo_vol_idx_cache = (t0, {})
    arena._kalshi_wave8_cache = (t0, {"rt_score": [], "ndx_close": [], "tsla_deliv": []})
    arena._bom_cache = (t0, {"is_actual": False, "rows": []})
    arena._steam_cache = (t0, {})
    arena._movie_ev_cache = (t0, [])
    arena._t7d_ev_cache = (t0, [])
    arena._t7e_ev_cache = (t0, {"updown_markets": [], "crypto_partitions": []})


def _make_live_t7a_event(eid: str = "ev_t7a") -> Tuple[dict, Dict[str, bsa.L2BookSnapshot]]:
    end_iso = _iso_z(NOW_TS + 10800.0)
    gs_iso = _iso_z(NOW_TS - 900.0)
    ev = {
        "id": eid,
        "title": "Counter-Strike: Alpha Esports vs Beta Gaming (BO3)",
        "_series_format": "bo3",
        "_is_inplay": True,
        "endDate": end_iso,
        "markets": [
            {
                "id": f"{eid}_ML",
                "question": "Match Winner: Alpha Esports vs Beta Gaming",
                "sportsMarketType": "moneyline",
                "gameStartTime": gs_iso,
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{eid}_ML_Y", f"{eid}_ML_N"]),
                "volumeNum": 15000.0,
                "feesEnabled": False,
                "feeType": "",
            },
            {
                "id": f"{eid}_M1",
                "question": "Map 1 Winner: Alpha Esports vs Beta Gaming",
                "sportsMarketType": "child_moneyline",
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{eid}_M1_Y", f"{eid}_M1_N"]),
                "volumeNum": 5000.0,
            },
            {
                "id": f"{eid}_M2",
                "question": "Map 2 Winner: Alpha Esports vs Beta Gaming",
                "sportsMarketType": "child_moneyline",
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{eid}_M2_Y", f"{eid}_M2_N"]),
                "volumeNum": 4000.0,
            },
            {
                "id": f"{eid}_OV25",
                "question": "Map Total Over 2.5: Alpha Esports vs Beta Gaming",
                "sportsMarketType": "totals",
                "endDate": end_iso,
                "outcomes": json.dumps(["Over", "Under"]),
                "clobTokenIds": json.dumps([f"{eid}_OV25_Y", f"{eid}_OV25_N"]),
                "volumeNum": 2000.0,
                "feesEnabled": False,
                "feeType": "",
            },
        ],
    }
    # Map 1 = 0.70, Map 2 = 0.65 -> Over 2.5 fair = 0.70*0.35 + 0.30*0.65 = 0.440; ask=0.36 -> +800 bps edge!
    books = {
        f"{eid}_ML_Y": _book(f"{eid}_ML_Y", 0.72, 0.74),
        f"{eid}_ML_N": _book(f"{eid}_ML_N", 0.26, 0.28),
        f"{eid}_M1_Y": _book(f"{eid}_M1_Y", 0.69, 0.71),
        f"{eid}_M1_N": _book(f"{eid}_M1_N", 0.29, 0.31),
        f"{eid}_M2_Y": _book(f"{eid}_M2_Y", 0.64, 0.66),
        f"{eid}_M2_N": _book(f"{eid}_M2_N", 0.34, 0.36),
        f"{eid}_OV25_Y": _book(f"{eid}_OV25_Y", 0.34, 0.36),
        f"{eid}_OV25_N": _book(f"{eid}_OV25_N", 0.64, 0.66),
    }
    return ev, books


class TestPCL103FastRefreshPCL102CanariesAndFairProbs(unittest.TestCase):
    def test_01_fast_refresh_evaluates_all_six_pcl102_tracks_and_refreshes_stale_oracles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cfg_p = _write_promoted_cfg(td_p)
            arena = bsa.BarbellShadowArena(
                out_dir=td_p,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {
                    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
                    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
                },
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
                strategy_config_path=cfg_p,
            )
            stale_ts = NOW_TS - 320.0
            _seed_clean_caches(arena, NOW_TS - 10.0)
            # Mark ALL four Wave-7/8 caches stale (> 180s / >= 300s) so fast_refresh must refresh them cleanly!
            arena._kalshi_wave7_cache = (stale_ts, dict(arena._kalshi_wave7_cache[1]))
            arena._mv_opt_cache = (stale_ts, {"OKX": {}, "BYBIT": {}})
            arena._yahoo_vol_idx_cache = (stale_ts, {"VIX": 18.0})
            arena._equity_vol_cache = (stale_ts, {"SPY": {"spot": 599.0, "vol_annual": 0.16}})

            gs_fut = NOW_TS + 3600.0 * 4.0
            end_fut = _iso_z(NOW_TS + 86400.0 * 2.0)
            date_fut = _ymd_z(gs_fut)

            ev_t7a, books = _make_live_t7a_event("ev_t7a")
            ev_t8a = {
                "id": "ev_t8a",
                "title": "Call of Duty: OpTic Texas vs Atlanta FaZe",
                "_is_inplay": False,
                "endDate": end_fut,
                "markets": [
                    {
                        "id": "m_t8a_cod",
                        "question": "Call of Duty: OpTic Texas vs Atlanta FaZe",
                        "sportsMarketType": "moneyline",
                        "gameStartTime": _iso_z(gs_fut),
                        "endDate": end_fut,
                        "outcomes": json.dumps(["OpTic Texas", "Atlanta FaZe"]),
                        "clobTokenIds": json.dumps(["T8A_Y", "T8A_N"]),
                        "volumeNum": 8000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    }
                ],
            }
            books["T8A_Y"] = _book("T8A_Y", 0.48, 0.51)
            books["T8A_N"] = _book("T8A_N", 0.49, 0.52)

            ev_t8b = {
                "id": "ev_t8b",
                "title": "ATP Masters: Jannik Sinner vs Carlos Alcaraz",
                "_is_inplay": False,
                "endDate": end_fut,
                "markets": [
                    {
                        "id": "m_t8b_ml",
                        "question": "Jannik Sinner vs Carlos Alcaraz",
                        "sportsMarketType": "moneyline",
                        "gameStartTime": _iso_z(gs_fut),
                        "endDate": end_fut,
                        "outcomes": json.dumps(["Jannik Sinner", "Carlos Alcaraz"]),
                        "clobTokenIds": json.dumps(["T8B_Y", "T8B_N"]),
                        "volumeNum": 15000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    }
                ],
            }
            books["T8B_Y"] = _book("T8B_Y", 0.51, 0.53)
            books["T8B_N"] = _book("T8B_N", 0.47, 0.49)

            ev_t8d = {
                "id": "ev_t8d",
                "title": "Grand Slam BO5: Novak Djokovic vs Alexander Zverev (BO5)",
                "_is_inplay": False,
                "endDate": end_fut,
                "markets": [
                    {
                        "id": "m_t8d_ml",
                        "question": "Novak Djokovic vs Alexander Zverev",
                        "sportsMarketType": "moneyline",
                        "gameStartTime": _iso_z(gs_fut),
                        "endDate": end_fut,
                        "outcomes": json.dumps(["Novak Djokovic", "Alexander Zverev"]),
                        "clobTokenIds": json.dumps(["T8D_ML_Y", "T8D_ML_N"]),
                        "volumeNum": 20000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    },
                    {
                        "id": "m_t8d_hc",
                        "question": "Set Handicap: Novak Djokovic (-2.5)",
                        "sportsMarketType": "tennis_set_handicap",
                        "gameStartTime": _iso_z(gs_fut),
                        "endDate": end_fut,
                        "outcomes": json.dumps(["Novak Djokovic", "Alexander Zverev"]),
                        "clobTokenIds": json.dumps(["T8D_HC_Y", "T8D_HC_N"]),
                        "volumeNum": 3000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    },
                ],
            }
            # ML mid=0.72 -> P(3-0 sweeps) under BO5 Markov >> 0.40 -> ask=0.31 yields large edge!
            books["T8D_ML_Y"] = _book("T8D_ML_Y", 0.71, 0.73)
            books["T8D_ML_N"] = _book("T8D_ML_N", 0.27, 0.29)
            books["T8D_HC_Y"] = _book("T8D_HC_Y", 0.28, 0.31)
            books["T8D_HC_N"] = _book("T8D_HC_N", 0.69, 0.72)

            m_t9j = {
                "id": "m_t9j_spy",
                "_event_id": "ev_t9j_spy",
                "question": "Will SPY settle above $600 on Dec 10?",
                "endDate": end_fut,
                "clobTokenIds": json.dumps(["T9J_Y", "T9J_N"]),
                "volumeNum": 15000.0,
                "feesEnabled": False,
                "feeType": "",
            }
            # Spot=600, strike=600, ~2d, p_yes ~0.50 -> YES undervalued at ask=0.40!
            books["T9J_Y"] = _book("T9J_Y", 0.38, 0.40)
            books["T9J_N"] = _book("T9J_N", 0.60, 0.62)

            m_t9k_trx = {
                "id": "m_t9k_trx",
                "_event_id": "ev_t9k_trx",
                "question": "Will TRX settle above $0.25 on Dec 10?",
                "endDate": end_fut,
                "clobTokenIds": json.dumps(["T9K_Y", "T9K_N"]),
                "volumeNum": 20000.0,
                "feesEnabled": False,
                "feeType": "",
            }
            books["T9K_Y"] = _book("T9K_Y", 0.37, 0.39)
            books["T9K_N"] = _book("T9K_N", 0.61, 0.63)

            arena._last_live_refresh_ctx = {
                "saved_ts": NOW_TS - 45.0,
                "live_open_tokens": [],
                "live_tokens": list(books.keys()),
                "crypto_pool": [],
                "extra_crypto_mkts": [],
                "crypto_barrier_markets": [],
                "extra_crypto_bar_mkts": [],
                "equity_pool": [],
                "extra_equity_mkts": [],
                "t9k_extra_mkts": [m_t9k_trx],
                "t9j_extra_mkts": [m_t9j],
                "metar_pool": [],
                "extra_metar_mkts": [],
                "esports_events": [ev_t7a, ev_t8a],
                "ufc_events": [],
                "tennis_events": [ev_t8b, ev_t8d],
                "macro_events": [],
                "sport_evs": [],
                "prop_markets": [],
                "t5j_events": [],
            }

            fresh_kw7 = {
                "esports_cod": [
                    {
                        "team0": "OpTic Texas",
                        "team1": "Atlanta FaZe",
                        "date_ymd": date_fut,
                        "game_date_ymd": date_fut,
                        "t0_bid": 0.60,
                        "t0_ask": 0.62,
                        "t1_bid": 0.38,
                        "t1_ask": 0.40,
                        "t0_ticker": "KXCOD-OPT",
                        "t1_ticker": "KXCOD-FAZ",
                    }
                ],
                "esports_maps": [],
                "esports_spreads": [],
                "tennis_ml": [
                    {
                        "player0": "Jannik Sinner",
                        "player1": "Carlos Alcaraz",
                        "date_ymd": date_fut,
                        "game_date_ymd": date_fut,
                        "p0_bid": 0.62,
                        "p0_ask": 0.64,
                        "p1_bid": 0.36,
                        "p1_ask": 0.38,
                        "p0_ticker": "KXATP-SIN",
                        "p1_ticker": "KXATP-ALC",
                        "tour": "ATP",
                    }
                ],
                "tennis_sets": [],
                "eu_soccer_ext": [],
                "eu_soccer_3way": [],
            }
            fresh_mv = {
                "OKX": {"TRX": {"spot": 0.252, "options": [(2.0, 0.24, 0.65), (2.0, 0.25, 0.65), (2.0, 0.26, 0.65)]}},
                "BYBIT": {"TRX": {"spot": 0.252, "options": [(2.0, 0.24, 0.65), (2.0, 0.25, 0.65), (2.0, 0.26, 0.65)]}},
            }
            fresh_eq = {"SPY": {"spot": 600.0, "vol_annual": 0.16}}
            fresh_yv = {"VIX": 16.0, "VXN": 19.0, "GVZ": 15.0, "OVX": 25.0, "SKEW": 115.0}

            calls: Dict[str, int] = {"kw7": 0, "mv": 0, "eq": 0, "yv": 0}

            def _fk_kw7(ts: float, prev_snap=None):
                calls["kw7"] += 1
                return fresh_kw7

            def _fk_mv(ts: float, prev_snap=None):
                calls["mv"] += 1
                return fresh_mv

            def _fk_eq():
                calls["eq"] += 1
                return fresh_eq

            def _fk_yv(ts: float, prev_snap=None):
                calls["yv"] += 1
                return fresh_yv

            with (
                mock.patch.object(bsa, "fetch_kalshi_wave7_oracle_snapshot", side_effect=_fk_kw7),
                mock.patch.object(bsa, "fetch_multi_venue_crypto_options_snapshot", side_effect=_fk_mv),
                mock.patch.object(bsa, "fetch_yahoo_equity_commodity_vol_snapshot", side_effect=_fk_eq),
                mock.patch.object(bsa, "fetch_yahoo_macro_vol_indices", side_effect=_fk_yv),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value=books),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                res = arena.run_live_fast_refresh()

            self.assertTrue(res.get("fast_refresh"))
            self.assertEqual(calls, {"kw7": 1, "mv": 1, "eq": 1, "yv": 1})

            sig_path = td_p / "live_graduated_signals.jsonl"
            sigs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            emitted_tracks = {s["track_id"] for s in sigs}
            for expected_track in (
                "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                "T8B_KALSHI_TENNIS_SHARP_ORACLE",
                "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
                "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
            ):
                self.assertIn(expected_track, emitted_tracks, f"Missing live signal for {expected_track}: {emitted_tracks}")

            # Verify live executor `_read_recent_signals(..., max_age_sec=120.0)` picks up ALL 6!
            recent = _read_recent_signals(sig_path, now_ts=NOW_TS + 15.0, max_age_sec=120.0)
            self.assertGreaterEqual({s["track_id"] for s in recent}, emitted_tracks)

            # Verify barbell_live_fair_probs.json has fresh entries for all 6 tracks' markets
            fp_doc = json.loads((td_p / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertIn("ev_t7a_OV25", fp_doc["markets"])
            self.assertIn("m_t8a_cod", fp_doc["markets"])
            self.assertIn("m_t8b_ml", fp_doc["markets"])
            self.assertIn("m_t8d_hc", fp_doc["markets"])
            self.assertIn("m_t9j_spy", fp_doc["markets"])
            self.assertIn("m_t9k_trx", fp_doc["markets"])

    def test_02_unseeded_wave7_8_caches_make_zero_http_calls_and_coop_stop_propagates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cfg_p = _write_promoted_cfg(td_p)
            arena = bsa.BarbellShadowArena(
                out_dir=td_p,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS,
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
                strategy_config_path=cfg_p,
            )
            _seed_clean_caches(arena, NOW_TS - 10.0)
            # Leave Wave-7/8 caches unseeded (`ts=0.0`) -> must do ZERO HTTP fetches!
            arena._kalshi_wave7_cache = (0.0, {})
            arena._mv_opt_cache = (0.0, {"OKX": {}, "BYBIT": {}})
            arena._yahoo_vol_idx_cache = (0.0, {})
            arena._equity_vol_cache = (0.0, {})
            arena._last_live_refresh_ctx = {"saved_ts": NOW_TS - 20.0, "live_tokens": ["T1"]}

            with (
                mock.patch.object(bsa, "fetch_kalshi_wave7_oracle_snapshot", side_effect=AssertionError("kw7 HTTP called on ts=0")),
                mock.patch.object(bsa, "fetch_multi_venue_crypto_options_snapshot", side_effect=AssertionError("mv HTTP called on ts=0")),
                mock.patch.object(bsa, "fetch_yahoo_macro_vol_indices", side_effect=AssertionError("yv HTTP called on ts=0")),
                mock.patch.object(bsa, "fetch_yahoo_equity_commodity_vol_snapshot", side_effect=AssertionError("eq HTTP called on ts=0")),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={"T1": _book("T1", 0.45, 0.55)}),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                res = arena.run_live_fast_refresh()
            self.assertTrue(res.get("fast_refresh"))

            # When seeded stale (`ts > 0.0`) and coop-stop raises BarbellStopRequested, return cleanly
            arena._kalshi_wave7_cache = (NOW_TS - 300.0, {"esports_cod": []})
            with (
                mock.patch.object(bsa, "fetch_kalshi_wave7_oracle_snapshot", side_effect=bsa.BarbellStopRequested("stop")),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                res_stop = arena.run_live_fast_refresh()
            self.assertTrue(res_stop.get("stopped"))

    def test_03_inplay_esports_partition_tennis_10_cap_and_trx_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(
                out_dir=td_p,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS,
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
            )
            _seed_clean_caches(arena, NOW_TS)
            end_iso = _iso_z(NOW_TS + 86400.0 * 3.0)

            pre_esports = [
                {
                    "id": f"esp_pre_{i}",
                    "title": f"Pre {i} (BO3)",
                    "_is_inplay": False,
                    "endDate": end_iso,
                    "markets": [
                        {
                            "id": f"pre_m_{i}_{j}",
                            "question": f"Pre {i} Map {j}",
                            "sportsMarketType": "moneyline" if j == 0 else "child_moneyline",
                            "outcomes": json.dumps(["A", "B"]),
                            "clobTokenIds": json.dumps([f"PRE_{i}_{j}_Y", f"PRE_{i}_{j}_N"]),
                            "endDate": end_iso,
                        }
                        for j in range(3)
                    ],
                }
                for i in range(14)
            ]
            inp_esports = [
                {
                    "id": f"esp_inp_{i}",
                    "title": f"Live {i} (BO3)",
                    "_is_inplay": True,
                    "_pinned_fair_prob_only": (i == 2),
                    "endDate": end_iso,
                    "markets": [
                        {
                            "id": f"inp_m_{i}",
                            "question": f"Live {i} Winner",
                            "sportsMarketType": "moneyline",
                            "outcomes": json.dumps(["A", "B"]),
                            "clobTokenIds": json.dumps([f"INP_{i}_Y", f"INP_{i}_N"]),
                            "endDate": end_iso,
                        }
                    ],
                }
                for i in range(3)
            ]
            arena._esports_cache = (NOW_TS, pre_esports + inp_esports)

            ten_evs = [
                {
                    "id": f"ten_{i}",
                    "title": f"ATP Match {i}",
                    "endDate": end_iso,
                    "markets": [
                        {
                            "id": f"ten_m_{i}",
                            "question": f"Player {i} vs Opp {i}",
                            "sportsMarketType": "moneyline",
                            "outcomes": json.dumps(["P1", "P2"]),
                            "clobTokenIds": json.dumps([f"TEN_{i}_Y", f"TEN_{i}_N"]),
                            "endDate": end_iso,
                        }
                    ],
                }
                for i in range(12)
            ]
            arena._sports_tree_cache = (NOW_TS, {"alt_trees": [], "ufc": [], "tennis": ten_evs})

            top_evs = [
                {
                    "id": "ev_top_trx_spy",
                    "markets": [
                        {
                            "id": "m_top_trx",
                            "question": "Will TRX reach $0.25 on Dec 10?",
                            "clobTokenIds": json.dumps(["TOP_TRX_Y", "TOP_TRX_N"]),
                            "endDate": end_iso,
                        },
                        {
                            "id": "m_top_spy",
                            "question": "Will SPY close above $605 on Dec 10?",
                            "clobTokenIds": json.dumps(["TOP_SPY_Y", "TOP_SPY_N"]),
                            "endDate": end_iso,
                        },
                    ],
                }
            ]

            with (
                mock.patch.object(bsa, "_http_json", side_effect=lambda url, **kw: top_evs if "events?" in url and "tag_slug=" not in url else []),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
                mock.patch("time.time", return_value=NOW_TS),
            ):
                arena.run_live_cycle()

            ctx = arena._last_live_refresh_ctx
            self.assertIsNotNone(ctx)
            self.assertLessEqual(len(ctx["live_tokens"]), 600)
            # Active non-pinned in-play esports MUST NOT be crowded out by 14 pregame events!
            self.assertIn("INP_0_Y", ctx["live_tokens"])
            self.assertIn("INP_1_Y", ctx["live_tokens"])
            esp_ids = {e["id"] for e in ctx["esports_events"]}
            self.assertIn("esp_inp_0", esp_ids)
            self.assertIn("esp_inp_1", esp_ids)
            # Tennis fast-refresh slice bumped to 10
            self.assertEqual(len(ctx["tennis_events"]), 10)
            # TRX isolated into t9k_extra_mkts, NEVER in crypto_pool (so T2C/T4C/T5G stay untouched)
            self.assertIn("m_top_trx", [m["id"] for m in ctx["t9k_extra_mkts"]])
            self.assertNotIn("m_top_trx", [m["id"] for m in ctx["crypto_pool"]])
            self.assertIn("TOP_TRX_Y", ctx["live_tokens"])
            self.assertIn("m_top_spy", [m["id"] for m in ctx["t9j_extra_mkts"]])

    def test_04_t7a_and_t5j_fair_prob_parity_on_no_edge_and_pinned_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(
                out_dir=td_p,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {
                    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                },
                paused_subengines=bsa.PAUSED_LIVE_SHADOW_SUBENGINES,
            )
            ev_live, books = _make_live_t7a_event("ev_noedge")
            # Price Over 2.5 at 0.440 fair value (zero edge) -> `c_7a is None`, but fair prob MUST still update!
            books["ev_noedge_OV25_Y"] = _book("ev_noedge_OV25_Y", 0.43, 0.45)
            books["ev_noedge_OV25_N"] = _book("ev_noedge_OV25_N", 0.55, 0.57)
            arena._eval_t7a_esports_live_triangles(esports_events=[ev_live], books=books, now_ts=NOW_TS)
            bands = bsa._compute_t7a_esports_live_bands(
                series_format="bo3",
                map_probs_team0={1: (0.70, 0.02, 5000.0), 2: (0.65, 0.02, 4000.0)},
            )
            self.assertIsNotNone(bands)
            expected_ov = 0.5 * (bands["TOTAL_OVER_2_5"][0] + bands["TOTAL_OVER_2_5"][1])
            fp_ov = arena._live_fair_probs_by_track["ev_noedge_OV25"]["T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV"]["p_yes"]
            self.assertAlmostEqual(fp_ov, expected_ov, delta=0.001)

            # `_pinned_fair_prob_only=True`: refresh fair prob even at wide edge, but emit ZERO signals!
            ev_pin, books_pin = _make_live_t7a_event("ev_pin")
            ev_pin["_pinned_fair_prob_only"] = True
            arena._eval_t7a_esports_live_triangles(esports_events=[ev_pin], books=books_pin, now_ts=NOW_TS + 1.0)
            self.assertIn("ev_pin_OV25", arena._live_fair_probs_by_track)
            sig_path = td_p / "live_graduated_signals.jsonl"
            self.assertFalse(sig_path.exists() and sig_path.read_text(encoding="utf-8").strip())

            # T5J HYP-018 zero-edge: negated question at 0.90 mid & tight 1c spread (min_edge not met -> c_5j is None)
            end_iso = _iso_z(NOW_TS + 86400.0 * 3.0)
            ev_5j = {
                "id": "ev_5j",
                "negRiskAugmented": False,
                "markets": [
                    {
                        "id": "m_5j_neg",
                        "question": "Will X NOT happen before Friday?",
                        "endDate": end_iso,
                        "clobTokenIds": json.dumps(["J5_Y", "J5_N"]),
                        "volumeNum": 10000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    }
                ],
            }
            # y_mid=0.90 -> p_yes_hat = 1.0 - 0.80*(1-0.90) = 0.920; bid=0.91 ask=0.92 -> raw_lim=0.91 -> edge=0.010 < 0.015 min_edge!
            books_5j = {
                "J5_Y": _book("J5_Y", 0.91, 0.92),
                "J5_N": _book("J5_N", 0.08, 0.09),
            }
            view_5j = bsa._compute_t5j_behavioral_view(
                market_id="m_5j_neg",
                question="Will X NOT happen before Friday?",
                yes_book=books_5j["J5_Y"],
                no_book=books_5j["J5_N"],
                volume_usd=10000.0,
                tte_days=3.0,
                fees_enabled=False,
                fee_type="",
                max_tte_days=7.5,
            )
            self.assertIsNotNone(view_5j)
            self.assertEqual(view_5j[0], "HYP018_POLARITY_YES_MAKER")
            arena._eval_t5j_behavioral_maker(ev_5j, books=books_5j, now_ts=NOW_TS)
            fp_5j = arena._live_fair_probs_by_track["m_5j_neg"]["T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"]["p_yes"]
            self.assertAlmostEqual(fp_5j, view_5j[2], delta=0.001)

            # Multi-market T5J event: earlier market triggers signal, sibling AFTER it STILL updates fair prob (no break)!
            ev_5j_multi = {
                "id": "ev_5j_multi",
                "negRiskAugmented": False,
                "markets": [
                    {
                        "id": "m_5j_hit",
                        "question": "Will A NOT resign before Friday?",
                        "endDate": end_iso,
                        "clobTokenIds": json.dumps(["J5H_Y", "J5H_N"]),
                        "volumeNum": 12000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    },
                    {
                        "id": "m_5j_sib_after",
                        "question": "Will B NOT resign before Friday?",
                        "endDate": end_iso,
                        "clobTokenIds": json.dumps(["J5S_Y", "J5S_N"]),
                        "volumeNum": 12000.0,
                        "feesEnabled": False,
                        "feeType": "",
                    },
                ],
            }
            books_5j_multi = {
                "J5H_Y": _book("J5H_Y", 0.85, 0.87),
                "J5H_N": _book("J5H_N", 0.13, 0.15),
                "J5S_Y": _book("J5S_Y", 0.91, 0.92),
                "J5S_N": _book("J5S_N", 0.08, 0.09),
            }
            c_hit = evaluate_t5j_zero_fee_upspike_fade_and_polarity(
                event_id="ev_5j_multi",
                market_id="m_5j_hit",
                question="Will A NOT resign before Friday?",
                yes_book=books_5j_multi["J5H_Y"],
                no_book=books_5j_multi["J5H_N"],
                volume_usd=12000.0,
                tte_days=3.0,
                fees_enabled=False,
                fee_type="",
                nav_usd=200.0,
                max_tte_days=7.5,
            )
            v_hit = bsa._compute_t5j_behavioral_view(
                market_id="m_5j_hit",
                question="Will A NOT resign before Friday?",
                yes_book=books_5j_multi["J5H_Y"],
                no_book=books_5j_multi["J5H_N"],
                volume_usd=12000.0,
                tte_days=3.0,
                fees_enabled=False,
                fee_type="",
                max_tte_days=7.5,
            )
            self.assertIsNotNone(c_hit)
            self.assertAlmostEqual(c_hit["p_model"], v_hit[2], delta=1e-4)
            arena._eval_t5j_behavioral_maker(ev_5j_multi, books=books_5j_multi, now_ts=NOW_TS + 2.0)
            self.assertIn("m_5j_hit", arena._live_fair_probs_by_track)
            self.assertIn("m_5j_sib_after", arena._live_fair_probs_by_track)

            # T7A helper band parity against evaluate_t7a_esports_live_map1_and_series_triangle_rv
            ev_par, books_par = _make_live_t7a_event("ev_par")
            c_7a = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
                event_id="ev_par",
                series_format="bo3",
                match_title=ev_par["title"],
                map_probs_team0={1: (0.70, 0.02, 5000.0), 2: (0.65, 0.02, 4000.0)},
                targets=[{
                    "market_id": "ev_par_OV25",
                    "question": "Map Total Over 2.5",
                    "target_kind": "TOTAL_OVER_2_5",
                    "flipped": False,
                    "yes_book": books_par["ev_par_OV25_Y"],
                    "no_book": books_par["ev_par_OV25_N"],
                    "volume_usd": 2000.0,
                }],
                nav_usd=200.0,
            )
            b_7a = bsa._compute_t7a_esports_live_bands(
                series_format="bo3",
                map_probs_team0={1: (0.70, 0.02, 5000.0), 2: (0.65, 0.02, 4000.0)},
            )
            self.assertIsNotNone(c_7a)
            self.assertAlmostEqual(c_7a["p_yes_fair"], 0.5 * (b_7a["TOTAL_OVER_2_5"][0] + b_7a["TOTAL_OVER_2_5"][1]), delta=1e-4)

    def test_05_manifest_no_harvester_restart_lf_and_permission_gate(self) -> None:
        self.assertIn(TEST_REL, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        pre_hashes = {rel: "same" for rel in deploy_mod.DEPLOY_MANIFEST}
        local_digests = dict(pre_hashes)
        touched = (
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
        )
        for rel in touched:
            local_digests[rel] = "changed"
        self.assertFalse(deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, pre_hashes, local_digests))
        self.assertTrue(deploy_mod.compute_barbell_code_changed(deploy_mod.DEPLOY_MANIFEST, pre_hashes, local_digests))

        for rel in touched:
            self.assertNotIn(b"\r\n", (ROOT / rel).read_bytes(), f"CRLF in {rel}")

        cfg = json.loads((ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, violations = PermissionGate(cfg).inspect_candidate_diff(list(touched) + ["ops/autonomy/POLICY_CHANGE_LEDGER.md"], "")
        self.assertTrue(ok, f"PermissionGate rejected: {violations}")


if __name__ == "__main__":
    unittest.main()
