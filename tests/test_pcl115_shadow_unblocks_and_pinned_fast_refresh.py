"""Deterministic regression & isolation tests for PCL-115 shadow-only unlocks and pinned fast-refresh hydration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import evaluate_barbell_graduation as ebg
from scripts.deploy_polymarket_live import (
    DEPLOY_MANIFEST,
    compute_alpha124_code_changed,
    compute_barbell_code_changed,
    compute_harvester_code_changed,
)
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    TRACK_IDS,
    evaluate_delta_neutral_crypto_smile_pairs,
    evaluate_post_clinch_espn_bond_998_shadow,
    evaluate_t4i_closing_hour_drift,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
    evaluate_t9j_equity_commodity_barrier_shadow,
    evaluate_t9j_equity_commodity_midrange_skew_rv,
)


def _mk_book(tok: str, bid: float, ask: float, *, bid_sz: float = 200.0, ask_sz: float = 200.0, ts: float = 1_796_780_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=((float(bid), float(bid_sz)),),
        asks=((float(ask), float(ask_sz)),),
        ts=float(ts),
    )


class TestPCL115ShadowUnblocksAndHydration(unittest.TestCase):
    def test_01_t4i_negrisk_default_blocked_and_yes_only_shadow_opt_in(self) -> None:
        yb = _mk_book("y1", 0.88, 0.89, bid_sz=500.0, ask_sz=80.0)
        nb = _mk_book("n1", 0.11, 0.12, bid_sz=80.0, ask_sz=500.0)
        # Default neg_risk=True remains strictly blocked (preserves PCL-051)
        self.assertIsNone(
            evaluate_t4i_closing_hour_drift(
                event_id="e1", market_id="m1", question="Will SNB hold rates steady in Dec?",
                tte_hours=24.0, uma_status="", yes_book=yb, no_book=nb,
                dp5m_yes=0.0, dp5m_no=0.0, volume_usd=50_000.0,
                fees_enabled=False, fee_type="zero_fee", neg_risk=True,
            )
        )
        # Opt-in YES-only allows dominant YES favorite and tags shadow_experiment_only=True
        c_yes = evaluate_t4i_closing_hour_drift(
            event_id="e1", market_id="m1", question="Will SNB hold rates steady in Dec?",
            tte_hours=24.0, uma_status="", yes_book=yb, no_book=nb,
            dp5m_yes=0.0, dp5m_no=0.0, volume_usd=50_000.0,
            fees_enabled=False, fee_type="zero_fee", neg_risk=True,
            allow_negrisk_yes_only=True,
        )
        self.assertIsNotNone(c_yes)
        self.assertEqual(c_yes["side"], "YES")
        self.assertEqual(c_yes["sub_engine"], "CLOSING_36H_NEGRISK_YES_SHADOW")
        self.assertTrue(c_yes["shadow_experiment_only"])
        # Multi-bucket NO dominant (YES=0.11, NO=0.89) MUST remain blocked even with allow_negrisk_yes_only=True
        c_no = evaluate_t4i_closing_hour_drift(
            event_id="e1", market_id="m2", question="Will candidate Z finish first in Dec?",
            tte_hours=24.0, uma_status="", yes_book=nb, no_book=yb,
            dp5m_yes=0.0, dp5m_no=0.0, volume_usd=50_000.0,
            fees_enabled=False, fee_type="zero_fee", neg_risk=True,
            allow_negrisk_yes_only=True,
        )
        self.assertIsNone(c_no)
        # Arena routes NegRisk YES strictly to shadow without emitting any live signal
        now_ts = 1_796_780_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_nr = {
                "id": "m_nr_yes", "conditionId": "c_nr", "negRisk": True,
                "question": "Will SNB hold rates steady on December 10?",
                "outcomes": ["Yes", "No"], "clobTokenIds": ["y1", "n1"],
                "volumeNum": 50_000.0, "feesEnabled": False, "feeType": "zero_fee",
                "endDate": "2026-12-10T12:00:00Z",
            }
            emitted = []
            arena._emit_generic_barbell_live_signal = lambda *a, **k: emitted.append((a, k))
            arena._eval_t4i_closing_drift_market(m_nr, eid="ev_snb", books={"y1": yb, "n1": nb}, now_ts=now_ts)
            self.assertEqual(len(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 0)
            arena._eval_t4i_closing_drift_market(m_nr, eid="ev_snb", books={"y1": yb, "n1": nb}, now_ts=now_ts + 240.0)
            ops = arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]
            self.assertEqual(len(ops), 1)
            only_pos = next(iter(ops.values()))
            self.assertTrue(only_pos["shadow_experiment_only"])
            self.assertEqual(emitted, [])
            self.assertEqual(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["signals_seen"], 0)

    def test_02_t5g_nearest_horizon_shadow_fallback_isolated_from_live(self) -> None:
        now_ts = 1_796_780_000.0  # 2026-12-09 ~01:33 UTC
        # Default max_horizon_diff_days=1.25 rejects 3.0-day gap
        yb_bar = _mk_book("by", 0.25, 0.27)
        nb_bar = _mk_book("bn", 0.73, 0.75)
        self.assertIsNone(
            evaluate_t5g_barrier_vs_expiry_reflection_rv(
                asset="BTC", date_tag="2026-12-14", event_id="evb", barrier_market_id="mb1",
                barrier_question="Will Bitcoin reach $108,000 December 7-13?",
                spot=100_000.0, strike=108_000.0, direction="UP", iv_annual=0.65, tte_days=5.0,
                expiry_above_yes_mid=0.22, barrier_yes_book=yb_bar, barrier_no_book=nb_bar,
                volume_usd=20_000.0, fees_enabled=False, fee_type="zero_fee",
                tte_barrier_sec=5.0 * 86400.0, tte_expiry_sec=2.0 * 86400.0,
            )
        )
        # Arena nearest-horizon shadow fallback triggers when same-day expiry is missing,
        # emits ZERO live signals, and does NOT pollute barbell_live_fair_probs!
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            emitted = []
            arena._emit_generic_barbell_live_signal = lambda *a, **k: emitted.append((a, k))
            m_exp = {
                "id": "m_exp_d11", "question": "Will the price of Bitcoin be above $108,000 on December 11?",
                "clobTokenIds": ["ey", "en"], "outcomes": ["Yes", "No"],
                "endDate": "2026-12-11T17:00:00Z", "volumeNum": 50_000.0,
                "feesEnabled": False, "feeType": "zero_fee",
            }
            m_bar = {
                "id": "m_bar_d14", "question": "Will Bitcoin reach $108,000 by December 14?",
                "clobTokenIds": ["by", "bn"], "outcomes": ["Yes", "No"],
                "endDate": "2026-12-14T00:00:00Z", "volumeNum": 50_000.0,
                "feesEnabled": False, "feeType": "zero_fee",
            }
            bks = {
                "ey": _mk_book("ey", 0.22, 0.24),
                "en": _mk_book("en", 0.76, 0.78),
                "by": _mk_book("by", 0.19, 0.20),
                "bn": _mk_book("bn", 0.80, 0.81),
            }
            der = {"BTC": {"spot": 100_000.0, "options": [(2.0, 108_000.0, 0.65), (5.0, 108_000.0, 0.65)]}}
            arena._eval_t5g_barrier_reflection(
                crypto_markets=[m_exp, m_bar], deribit_snap=der, books=bks, now_ts=now_ts, allow_shadow_fallback=True
            )
            ops = arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]
            self.assertEqual(len(ops), 1)
            rec = next(iter(ops.values()))
            self.assertTrue(rec["shadow_experiment_only"])
            self.assertEqual(rec["sub_engine"], "BARRIER_REFL_NEAREST_EXPIRY_SHADOW")
            self.assertEqual(emitted, [])
            self.assertNotIn("m_bar_d14", arena._live_fair_probs_cache)

    def test_03_t9j_touch_barrier_shadow_uses_onetouch_math_and_respects_fair_prob_only(self) -> None:
        now_ts = 1_796_828_400.0  # Wednesday 2026-12-09 15:00 UTC (US equity hours)
        yb = _mk_book("gy", 0.20, 0.22)
        nb = _mk_book("gn", 0.78, 0.80)
        # Canonical T9J still rejects barriers
        self.assertIsNone(
            evaluate_t9j_equity_commodity_midrange_skew_rv(
                asset="XAU", factor_bucket="GOLD_COMMODITY", event_id="eg", market_id="mg",
                question="Will Gold (GC) hit $2,750 by December 11?", expiry_date_tag="2026-12-11",
                spot=2650.0, strike=2750.0, iv_annual=0.28, tte_days=3.0, direction="UP",
                yes_book=yb, no_book=nb, volume_usd=10_000.0,
                fees_enabled=False, fee_type="zero_fee", is_expiry_digital=False, now_ts=now_ts,
            )
        )
        # Shadow one-touch reflection helper prices properly when mispriced
        yb_cheap = _mk_book("gy", 0.18, 0.20)
        nb_rich = _mk_book("gn", 0.80, 0.82)
        c_bar = evaluate_t9j_equity_commodity_barrier_shadow(
            asset="XAU", factor_bucket="GOLD_COMMODITY", event_id="eg", market_id="mg",
            question="Will Gold (GC) hit $2,690 by December 12?", expiry_date_tag="2026-12-12",
            spot=2650.0, strike=2690.0, iv_annual=0.35, tte_days=3.5, direction="UP",
            yes_book=yb_cheap, no_book=nb_rich, volume_usd=10_000.0,
            fees_enabled=False, fee_type="zero_fee", now_ts=now_ts,
            max_edge_sanity=0.50,
        )
        self.assertIsNotNone(c_bar)
        self.assertTrue(c_bar["shadow_experiment_only"])
        self.assertTrue(c_bar["sub_engine"].startswith("EQ_ONETOUCH_BARRIER_SHADOW"))
        self.assertEqual(c_bar["execution_mode"], "POST_ONLY_MAKER")
        # In arena, fair_prob_only=True MUST NOT post shadow barrier quotes or write fair probs
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_g = {
                "id": "mg", "question": "Will Gold (XAU) hit $2,700 on December 12?",
                "clobTokenIds": ["gy", "gn"], "outcomes": ["Yes", "No"],
                "endDate": "2026-12-12T20:00:00Z", "volumeNum": 15_000.0,
                "feesEnabled": False, "feeType": "zero_fee",
            }
            eq_snap = {"XAU": {"spot": 2650.0, "vol_annual": 0.35}}
            arena._eval_t9j_equity_commodity_skew(
                equity_pool=[m_g], equity_vol_snap=eq_snap, yahoo_vol_indices={"GVZ": 35.0},
                books={"gy": yb_cheap, "gn": nb_rich}, now_ts=now_ts, fair_prob_only=True,
            )
            self.assertEqual(len(arena.state["tracks"]["T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV"]["resting_quotes"]), 0)
            self.assertNotIn("mg", arena._live_fair_probs_cache)

    def test_04_espn_post_clinch_bond_998_antivar_complement_and_spreads(self) -> None:
        now_ts = 1_796_790_000.0
        gs_ts = now_ts - 2.6 * 3600.0
        end_iso = "2026-12-09T06:00:00Z"  # < 4h ahead
        gs_iso = bsa._utc_iso(gs_ts).replace(" UTC", "Z").replace(" ", "T")
        g = {
            "event_id": "g100", "league": "NBA", "game_state": "FINAL", "three_way": False,
            "start_ts": gs_ts, "home_short": "Celtics", "home_name": "Boston Celtics",
            "away_short": "Knicks", "away_name": "New York Knicks",
            "home_score": 115, "away_score": 100,
        }
        ev = {
            "id": "ev_nba", "title": "Boston Celtics vs. New York Knicks",
            "markets": [
                {
                    "id": "m_sp", "conditionId": "c_sp", "sportsMarketType": "spreads",
                    "question": "Spread: Celtics (-6.5)",
                    "outcomes": '["Celtics", "Knicks"]', "clobTokenIds": '["sy", "sn"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "umaResolutionStatus": "",
                }
            ],
        }
        bks = {
            "sy": _mk_book("sy", 0.996, 0.999, bid_sz=300.0, ask_sz=300.0),
            "sn": _mk_book("sn", 0.001, 0.004, bid_sz=300.0, ask_sz=300.0),
        }
        # Anti-VAR guard: < 150s since first FINAL observation -> rejected
        res_early = evaluate_post_clinch_espn_bond_998_shadow(
            [g], [ev], bks, now_ts=now_ts, final_seen_ts={"NBA:g100": now_ts - 60.0},
            match_game_fn=lambda t, gm: True, resolve_pol_fn=bsa.resolve_sports_outcome0_sharp_prob,
            parse_json_list_fn=bsa._parse_json_list_field, extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        self.assertEqual(res_early, [])
        # Complement bid guard: opp_bid > 0.005 -> rejected
        bks_bad_opp = {
            "sy": _mk_book("sy", 0.996, 0.999),
            "sn": _mk_book("sn", 0.020, 0.025),
        }
        res_opp = evaluate_post_clinch_espn_bond_998_shadow(
            [g], [ev], bks_bad_opp, now_ts=now_ts, final_seen_ts={"NBA:g100": now_ts - 200.0},
            match_game_fn=lambda t, gm: True, resolve_pol_fn=bsa.resolve_sports_outcome0_sharp_prob,
            parse_json_list_fn=bsa._parse_json_list_field, extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        self.assertEqual(res_opp, [])
        # Sustained FINAL >= 150s & opp_bid <= 0.005 -> emits 0.996 maker lock with honest entry_px_15x >= lim_px
        res_ok = evaluate_post_clinch_espn_bond_998_shadow(
            [g], [ev], bks, now_ts=now_ts, final_seen_ts={"NBA:g100": now_ts - 200.0},
            match_game_fn=lambda t, gm: True, resolve_pol_fn=bsa.resolve_sports_outcome0_sharp_prob,
            parse_json_list_fn=bsa._parse_json_list_field, extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        self.assertEqual(len(res_ok), 1)
        c = res_ok[0]
        self.assertEqual(c["side"], "YES")
        self.assertEqual(c["market_kind"], "SPREAD")
        self.assertEqual(c["limit_px"], 0.996)
        self.assertGreaterEqual(c["entry_px_15x"], c["limit_px"])
        self.assertTrue(c["shadow_experiment_only"])

    def test_05_r0_resting_fill_15x_stress_never_below_limit_px(self) -> None:
        now_ts = 1_796_790_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            cand = {
                "track_id": "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                "sub_engine": "ESPN_POST_FINAL_BOND_998_SHADOW",
                "shadow_experiment_only": True,
                "r0_structure": "SINGLE_LEG_LOCK",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": "m998", "condition_id": "c998", "cluster_id": "R0_FINAL_998:NBA:g1",
                "side": "YES", "token_id": "t998", "limit_px": 0.998, "entry_px": 0.998,
                "shares": 20.0, "notional_usd": 19.96, "quote_ttl_sec": 900.0,
            }
            self.assertTrue(arena._route_r0_candidate(cand, books={"t998": _mk_book("t998", 0.997, 0.999)}, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"]["R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND"]["signals_seen"], 0)
            arena._process_r0_resting_quotes({"t998": _mk_book("t998", 0.997, 0.998)}, now_ts + 30.0)
            ops = arena.state["tracks"]["R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND"]["open_positions"]
            self.assertEqual(len(ops), 1)
            p = next(iter(ops.values()))
            self.assertGreaterEqual(p["entry_px_15x"], 0.998)

    def test_06_delta_neutral_crypto_smile_pair_hedging_and_atomic_settlement(self) -> None:
        # K1=98000 cheap YES vs K2=102000 overpriced YES (buy NO) -> opposing digital deltas
        rows = [
            {
                "market_id": "m_98k", "event_id": "evc", "condition_id": "c98", "question": "BTC above 98000?",
                "asset": "BTC", "d_ymd": "2026-12-12", "strike": 98_000.0, "direction": "UP",
                "spot": 100_000.0, "iv_annual": 0.60, "tte_days": 3.0,
                "yes_token": "y98", "no_token": "n98",
                "yes_book": _mk_book("y98", 0.45, 0.47, bid_sz=500.0, ask_sz=500.0),
                "no_book": _mk_book("n98", 0.53, 0.55, bid_sz=500.0, ask_sz=500.0),
                "volume_usd": 50_000.0, "fees_enabled": False, "fee_type": "zero_fee",
                "uma_status": "", "is_weekend_utc": False,
            },
            {
                "market_id": "m_102k", "event_id": "evc", "condition_id": "c102", "question": "BTC above 102000?",
                "asset": "BTC", "d_ymd": "2026-12-12", "strike": 102_000.0, "direction": "UP",
                "spot": 100_000.0, "iv_annual": 0.60, "tte_days": 3.0,
                "yes_token": "y102", "no_token": "n102",
                "yes_book": _mk_book("y102", 0.49, 0.51, bid_sz=500.0, ask_sz=500.0),
                "no_book": _mk_book("n102", 0.49, 0.51, bid_sz=500.0, ask_sz=500.0),
                "volume_usd": 50_000.0, "fees_enabled": False, "fee_type": "zero_fee",
                "uma_status": "", "is_weekend_utc": False,
            },
        ]
        pairs = evaluate_delta_neutral_crypto_smile_pairs(rows, nav_usd=1000.0)
        self.assertEqual(len(pairs), 1)
        pr = pairs[0]
        self.assertTrue(pr["shadow_experiment_only"])
        self.assertTrue(pr["delta_neutral_pair"])
        self.assertLessEqual(pr["net_delta_ratio"], 0.10)
        self.assertEqual({pr["legs"][0]["side"], pr["legs"][1]["side"]}, {"YES", "NO"})
        # Settle atomically with per-leg shares (both legs win when BTC settles at $100,000!)
        now_ts = 1_796_790_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            self.assertTrue(arena._open_shadow_position("T4C_MIDRANGE_DERIBIT_IV_SKEW", "4C_DNS_1", pr, "y98", 0.46, now_ts))
            meta = {
                "m_98k": {"id": "m_98k", "closed": True, "outcomes": '["Yes","No"]', "outcomePrices": '["1","0"]'},
                "m_102k": {"id": "m_102k", "closed": True, "outcomes": '["Yes","No"]', "outcomePrices": '["0","1"]'},
            }
            settled = arena._settle_open_positions(now_ts + 3600.0, meta)
            self.assertEqual(settled, 1)
            ct = arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["closed_trades"][0]
            self.assertEqual(ct["exit_reason"], "SETTLED_DN_SMILE_PAIR")
            expected_pay = pr["legs"][0]["shares"] * 1.0 + pr["legs"][1]["shares"] * 1.0
            self.assertAlmostEqual(ct["realized_pnl_usd"], round(expected_pay - pr["notional_usd"], 4), places=3)

    def test_07_fetch_gamma_gaming_events_filters_steam_only(self) -> None:
        fake_evs = [
            {"id": "ev_non", "title": "Will GTA VI win GOTY?", "markets": [{"id": "m1", "question": "Will GTA VI win GOTY?"}]},
            {"id": "ev_st", "title": "Arc Raiders Steam Peak", "markets": [{"id": "m2", "question": "Will Arc Raiders hit 200k concurrent Steam players?"}]},
        ]
        with mock.patch.object(bsa, "_http_json", side_effect=[fake_evs, []]):
            res = bsa.fetch_gamma_gaming_events(1_796_790_000.0, max_events=10)
        self.assertEqual([e["id"] for e in res], ["ev_st"])

    def test_08_run_live_fast_refresh_hydrates_missing_pinned_market(self) -> None:
        import time as _t
        now_ts = _t.time()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._deribit_cache = (now_ts, {})
            arena._kalshi_cache = (now_ts, {"weather": [], "price": [], "sports": [], "esports": []})
            arena._kalshi_t5b_cache = (now_ts, {"macro": [], "props": [], "ext_sports": [], "ext_spreads": [], "ext_totals": []})
            arena._last_live_refresh_ctx = {
                "esports_events": [], "ufc_events": [], "tennis_events": [],
                "macro_events": [], "sport_evs": [], "prop_markets": [], "t5j_events": [],
                "crypto_pool": [], "extra_crypto_mkts": [], "crypto_barrier_markets": [],
                "extra_crypto_bar_mkts": [], "equity_pool": [], "extra_equity_mkts": [],
                "metar_pool": [], "extra_metar_mkts": [], "t9k_extra_mkts": [], "t9j_extra_mkts": [],
                "live_open_tokens": [], "live_tokens": ["tok_seed"],
            }
            arena._load_live_open_and_quoted_market_and_token_ids = lambda: (set(), {"7666999"}, [])
            fetched_calls = []
            hydrated_mkt = {
                "id": "7666999", "question": "Dota 2: Team A vs Team B (BO3)",
                "clobTokenIds": ["ty9", "tn9"], "outcomes": ["Team A", "Team B"],
                "endDate": "2026-12-10T12:00:00Z", "_event_id": "ev_dota_9",
            }
            def _fake_fetch(mids, **kw):
                fetched_calls.append(list(mids))
                return [dict(hydrated_mkt)]
            books_seen = []
            def _fake_books(toks, ts, **kw):
                books_seen.extend(toks)
                return {}
            with mock.patch.object(bsa, "fetch_missing_live_pinned_markets", side_effect=_fake_fetch), \
                 mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_books):
                arena.run_live_fast_refresh()
            self.assertEqual(fetched_calls, [["7666999"]])
            self.assertIn("ty9", books_seen)
            self.assertIn("tn9", books_seen)

    def test_09_graduation_evaluator_isolates_shadow_experiments_from_parent(self) -> None:
        now_ts = 1_796_790_000.0
        st = {
            "schema": "BARBELL_SHADOW_V1",
            "started_ts": now_ts - 200.0 * 3600.0,
            "updated_ts": now_ts - 10.0,
            "nav_usd": 1000.0,
            "cycle_count": 100,
            "feed_health": {"books_fetched": 100, "events_total": 10, "deribit_ccys": ["BTC"], "espn_games": 5},
            "tracks": {
                "T4I_CLOSING_HOUR_DRIFT": {
                    "signals_seen": 1,
                    "open_positions": {
                        "canon_1": {"market_id": "mc1", "opened_ts": now_ts - 600.0},
                        "exp_1": {"market_id": "me1", "sub_engine": "CLOSING_36H_NEGRISK_YES_SHADOW", "shadow_experiment_only": True, "opened_ts": now_ts - 100.0},
                    },
                    "resting_quotes": {
                        "exp_q": {"market_id": "me2", "sub_engine": "CLOSING_36H_NEGRISK_YES_SHADOW", "shadow_experiment_only": True, "opened_ts": now_ts - 50.0},
                    },
                    "closed_trades": [
                        {"market_id": "mc0", "cluster_id": "DRIFT:e0", "realized_pnl_usd": 5.0, "realized_pnl_15x_usd": 4.0, "closed_ts": now_ts - 1000.0},
                        {"market_id": "me0", "cluster_id": "DRIFT_NR:e9", "sub_engine": "CLOSING_36H_NEGRISK_YES_SHADOW", "shadow_experiment_only": True, "realized_pnl_usd": 99.0, "realized_pnl_15x_usd": 95.0, "closed_ts": now_ts - 200.0},
                    ],
                }
            },
        }
        rep = ebg.evaluate_barbell_graduation(st, now_ts=now_ts, n_boot=50)
        t4i = rep["tracks"]["T4I_CLOSING_HOUR_DRIFT"]
        self.assertEqual(t4i["closed_trades"], 1)
        self.assertEqual(t4i["open_positions"], 1)
        self.assertEqual(t4i["resting_quotes"], 0)
        self.assertAlmostEqual(t4i["net_pnl_1x_usd"], 5.0, places=3)
        self.assertEqual(len(rep["tracks"]), len(TRACK_IDS))
        sh = rep["shadow_experiments_summary"]["CLOSING_36H_NEGRISK_YES_SHADOW"]
        self.assertEqual(sh["closed_trades"], 1)
        self.assertEqual(sh["open_positions"], 1)
        self.assertEqual(sh["resting_quotes"], 1)
        self.assertAlmostEqual(sh["net_pnl_usd"], 99.0, places=3)
        md = ebg.render_scorecard_markdown(rep)
        self.assertIn("Isolated Shadow-Only Experiment Lanes", md)
        self.assertIn("CLOSING_36H_NEGRISK_YES_SHADOW", md)

    def test_10_deploy_change_detector_guarantees_zero_live_harvester_restart(self) -> None:
        # Preserve RT-10 isolation invariant (`src/directional_alpha/*` stays out of DEPLOY_MANIFEST)
        self.assertFalse(any(p.startswith("src/directional_alpha/") for p in DEPLOY_MANIFEST))
        ext_manifest = DEPLOY_MANIFEST + ("src/directional_alpha/barbell_shadow_strategies.py",)
        base = {rel: "same" for rel in ext_manifest}
        cand = dict(base)
        for p in (
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl115_shadow_unblocks_and_pinned_fast_refresh.py",
        ):
            self.assertIn(p, DEPLOY_MANIFEST)
            cand[p] = "changed"
        cand["src/directional_alpha/barbell_shadow_strategies.py"] = "changed"
        self.assertTrue(compute_barbell_code_changed(ext_manifest, base, cand))
        self.assertFalse(compute_harvester_code_changed(ext_manifest, base, cand))
        self.assertFalse(compute_alpha124_code_changed(ext_manifest, base, cand))


if __name__ == "__main__":
    unittest.main()
