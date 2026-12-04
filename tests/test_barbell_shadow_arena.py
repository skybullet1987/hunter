"""Unit tests for Wave B Barbell Multi-Strategy Read-Only Shadow Arena (`test_barbell_shadow_arena.py`)."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import os
from pathlib import Path
import tempfile
import unittest

from scripts.barbell_shadow_arena import (
    BarbellShadowArena,
    BarbellShadowIsolationError,
    _slim_gamma_event,
    assert_public_readonly_url,
    assert_safe_output_path,
    match_xtracker_window,
    parse_crypto_strike_question,
    resolve_sports_outcome0_sharp_prob,
    strip_sensitive_env_inplace,
)
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    american_odds_to_implied_prob,
    compute_buy_effective_price,
    devig_two_way_power,
    evaluate_flow_toxicity_veto_flag,
    evaluate_s1_inplay_delay_quote,
    evaluate_s2_negrisk_presplit_yes,
    evaluate_s3_anchored_ipo,
    evaluate_s4a_disputed_merge,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t2c_deribit_iv_crypto_no,
    evaluate_t2c_zero_fee_deadline_ladder_rv,
    evaluate_t2d_hawkes_count_bucket,
    evaluate_t3a_hrrr_weather_no,
    evaluate_t3b_p4_premature_uma_panic,
    grade_barbell_track,
    negbin_bucket_prob,
    parse_count_bucket_bounds,
    parse_temp_bucket_c,
    resolve_canonical_fee_params,
    simulate_l2_buy_sweep,
)


def _mk_book(tid: str, bid: float, ask: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(bid, sz), (max(0.01, bid - 0.01), sz)],
        asks=[(ask, sz), (min(0.99, ask + 0.01), sz)],
        ts=1_795_900_000.0,
    )


class TestWaveBBarbellShadowArena(unittest.TestCase):
    def test_zero_trust_url_and_path_isolation(self) -> None:
        assert_public_readonly_url("GET", "https://gamma-api.polymarket.com/markets?limit=5")
        assert_public_readonly_url("POST", "https://clob.polymarket.com/books")
        assert_public_readonly_url("GET", "https://www.deribit.com/api/v2/public/get_book_summary_by_currency")
        assert_public_readonly_url("GET", "https://xtracker.polymarket.com/api/users/elonmusk/trackings")

        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("POST", "https://clob.polymarket.com/order")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("DELETE", "https://clob.polymarket.com/cancel-all")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("GET", "https://evil.example.com/exfil")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("POST", "https://gamma-api.polymarket.com/events")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            assert_safe_output_path(root / "barbell_shadow_state.json", root)
            with self.assertRaises(BarbellShadowIsolationError):
                assert_safe_output_path(Path("data/polymarket/live_harvester_state.json"), root)
            with self.assertRaises(BarbellShadowIsolationError):
                assert_safe_output_path(Path("config/polymarket_strategy_and_risk.json"), root)

        os.environ["POLY_DUMMY_SECRET_TEST"] = "should_be_stripped"
        strip_sensitive_env_inplace()
        self.assertNotIn("POLY_DUMMY_SECRET_TEST", os.environ)
        self.assertEqual(os.environ.get("PAA_SIGNING_DISABLED"), "1")

    def test_canonical_linear_crypto_fee_and_min_lot_no_roundup(self) -> None:
        rate, exp, _, ft = resolve_canonical_fee_params(fees_enabled=True, fee_type="crypto_fees")
        self.assertAlmostEqual(rate, 0.01, places=6)
        self.assertAlmostEqual(exp, 1.0, places=6)
        self.assertEqual(ft, "crypto_fees")
        # At p=0.75 post-Nov-20 linear 1% crypto fee: fee_ps = 0.01 * 0.75 * 0.25 = 0.001875 -> eff_px = 0.75 / (1 - 0.0025) = 0.75188
        eff, fee_ps = compute_buy_effective_price(0.75, fee_rate=rate, fee_exponent=exp)
        self.assertAlmostEqual(fee_ps, 0.001875, places=6)
        self.assertGreater(eff, 0.7518)
        r_btc, e_btc, _, _ = resolve_canonical_fee_params(fees_enabled=True, fee_type="crypto_btc_5m_15m_fees")
        self.assertAlmostEqual(r_btc, 0.05, places=6)
        self.assertAlmostEqual(e_btc, 1.0, places=6)

        # Zero-fee honored strictly & unknown fee fallback never raises KeyError
        r0, _, _, ft0 = resolve_canonical_fee_params(fees_enabled=False, fee_type="crypto_fees")
        self.assertEqual(r0, 0.0)
        self.assertEqual(ft0, "zero_fee")
        r_unk, e_unk, _, _ = resolve_canonical_fee_params(fees_enabled=True, fee_type="unknown_future_fee_v9", category="unknown_cat")
        self.assertGreaterEqual(r_unk, 0.0)
        self.assertEqual(e_unk, 1.0)

        # allow_min_lot_round_up=False refuses $3.00 clip on $0.80 ask (5 sh = $4.00)
        bk = _mk_book("t1", 0.78, 0.80, sz=100.0)
        res = simulate_l2_buy_sweep(bk, 3.0, fee_rate=0.0, allow_min_lot_round_up=False)
        self.assertFalse(res.filled)
        self.assertIn("MIN_LOT_EXCEEDS_KELLY_CLIP", res.reason)

    def test_s4a_disputed_merge_and_kmia_block(self) -> None:
        yb = _mk_book("y", 0.42, 0.45, sz=50.0)
        nb = _mk_book("n", 0.45, 0.48, sz=50.0)
        # KMIA hard-excluded (`D-001`)
        self.assertIsNone(
            evaluate_s4a_disputed_merge(
                market_id="6707502", question="Miami temp", uma_status="disputed",
                yes_book=yb, no_book=nb, fees_enabled=False, fee_type="zero_fee",
            )
        )
        res = evaluate_s4a_disputed_merge(
            market_id="999001", question="Disputed market", uma_status="disputed",
            yes_book=yb, no_book=nb, fees_enabled=False, fee_type="zero_fee", nav_usd=1000.0,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["mode"], "TAKER_INSTANT_MERGE")
        self.assertGreater(res["realized_pnl_usd"], 0.0)
        self.assertGreater(res["realized_pnl_15x_usd"], 0.0)

    def test_s3_anchored_ipo_rejects_barriers_and_enforces_1usd_cliff(self) -> None:
        now = 1_795_900_000.0
        yb = _mk_book("y", 0.46, 0.52, sz=30.0)
        nb = _mk_book("n", 0.46, 0.52, sz=30.0)
        # Barrier template rejected (`m.startDate` trap)
        self.assertIsNone(
            evaluate_s3_anchored_ipo(
                market_id="m1", question="Will BTC hit $100k in Nov?", created_ts=now - 3600.0, now_ts=now,
                yes_book=yb, no_book=nb, daily_reward_pool_usd=50.0, anchor_fair_prob=0.49,
            )
        )
        # Clean standardized launch with thin Q_others clears $1.25 cliff
        ok = evaluate_s3_anchored_ipo(
            market_id="m2", question="Will Celtics win tonight?", created_ts=now - 3600.0, now_ts=now,
            yes_book=yb, no_book=nb, daily_reward_pool_usd=40.0, anchor_fair_prob=0.49, nav_usd=1000.0,
        )
        self.assertIsNotNone(ok)
        self.assertGreaterEqual(ok["est_calib_daily_usd"], 1.25)

    def test_t2b_sports_sharp_anchor_devig_and_live_block(self) -> None:
        p1 = american_odds_to_implied_prob(-150)
        p2 = american_odds_to_implied_prob(+130)
        self.assertIsNotNone(p1)
        self.assertIsNotNone(p2)
        dv = devig_two_way_power(p1, p2)
        self.assertIsNotNone(dv)
        self.assertAlmostEqual(dv[0] + dv[1], 1.0, places=4)

        yb = _mk_book("y", 0.50, 0.52, sz=200.0)
        nb = _mk_book("n", 0.46, 0.48, sz=200.0)
        # LIVE active play must be blocked
        self.assertIsNone(
            evaluate_t2b_sports_sharp_anchor(
                market_id="sp1", event_id="NBA_1", question="Lakers win?", team_name="Lakers",
                p_sharp=0.60, game_state="LIVE", yes_book=yb, no_book=nb,
                volume_usd=50000.0, fees_enabled=True, fee_type="sports_fees_v3",
            )
        )
        # PAUSE (halftime) MUST be blocked per PCL-051 (ESPN comp["odds"][0] is stale pre-game line!)
        self.assertIsNone(
            evaluate_t2b_sports_sharp_anchor(
                market_id="sp1", event_id="NBA_1", question="Lakers win?", team_name="Lakers",
                p_sharp=0.60, game_state="PAUSE", yes_book=yb, no_book=nb,
                volume_usd=50000.0, fees_enabled=True, fee_type="sports_fees_v3", nav_usd=1000.0,
            )
        )
        # PREGAME with +6c edge triggers taker HOLD
        res = evaluate_t2b_sports_sharp_anchor(
            market_id="sp1", event_id="NBA_1", question="Lakers win?", team_name="Lakers",
            p_sharp=0.60, game_state="PREGAME", yes_book=yb, no_book=nb,
            volume_usd=50000.0, fees_enabled=True, fee_type="sports_fees_v3", nav_usd=1000.0,
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["execution_mode"], "PREGAME_HOLD_TAKER")
        self.assertEqual(res["side"], "YES")

    def test_t2c_deribit_iv_ge88c_and_deadline_ladder_rv(self) -> None:
        self.assertEqual(parse_crypto_strike_question("Will Bitcoin hit $90,000 by Dec 5?"), ("BTC", 90000.0, "UP", False))
        # Reject < 88c NO (linear crypto fee trap!)
        nb_low = _mk_book("n_low", 0.80, 0.82, sz=200.0)
        self.assertIsNone(
            evaluate_t2c_deribit_iv_crypto_no(
                market_id="c1", asset="BTC", question="Will Bitcoin hit $90,000?",
                spot=60000.0, strike=90000.0, iv_annual=0.55, tte_days=5.0,
                direction="UP", is_expiry_digital=False, no_book=nb_low,
                volume_usd=20000.0, fees_enabled=True, fee_type="crypto_fees",
            )
        )
        nb_hi = _mk_book("n_hi", 0.89, 0.90, sz=200.0)
        ok_iv = evaluate_t2c_deribit_iv_crypto_no(
            market_id="c2", asset="BTC", question="Will Bitcoin hit $90,000?",
            spot=60000.0, strike=90000.0, iv_annual=0.55, tte_days=5.0,
            direction="UP", is_expiry_digital=False, no_book=nb_hi,
            volume_usd=20000.0, fees_enabled=True, fee_type="crypto_fees", nav_usd=1000.0,
        )
        self.assertIsNotNone(ok_iv)
        self.assertEqual(ok_iv["side"], "NO")

        # 0%-fee deadline ladder smoothness RV: T1=10d (20%), T2=20d (mispriced 22% ask vs ~36.8% smooth!), T3=30d (50%)
        rungs = [
            {"market_id": "l1", "question": "By Dec 10", "tte_days": 10.0, "volume_usd": 20000.0,
             "yes_book": _mk_book("y1", 0.19, 0.21), "no_book": _mk_book("n1", 0.79, 0.81)},
            {"market_id": "l2", "question": "By Dec 20", "tte_days": 20.0, "volume_usd": 20000.0,
             "yes_book": _mk_book("y2", 0.20, 0.22), "no_book": _mk_book("n2", 0.78, 0.80)},
            {"market_id": "l3", "question": "By Dec 30", "tte_days": 30.0, "volume_usd": 20000.0,
             "yes_book": _mk_book("y3", 0.49, 0.51), "no_book": _mk_book("n3", 0.49, 0.51)},
        ]
        ok_lad = evaluate_t2c_zero_fee_deadline_ladder_rv(ladder_key="FED", rungs=rungs, nav_usd=1000.0)
        self.assertIsNotNone(ok_lad)
        self.assertEqual(ok_lad["market_id"], "l2")
        self.assertEqual(ok_lad["side"], "YES")

    def test_t2d_hawkes_counts_and_t3a_hrrr_and_t3b_p4(self) -> None:
        self.assertEqual(parse_count_bucket_bounds("Elon Musk 200-219 tweets?"), (200, 219))
        p_b = negbin_bucket_prob(current_count=150, expected_remaining=100.0, low_inclusive=240, high_inclusive=259)
        self.assertTrue(0.05 < p_b < 0.60)
        c_2d = evaluate_t2d_hawkes_count_bucket(
            event_id="el1", market_id="m_el", question="Will Elon post 100-119 tweets?",
            current_count=115, elapsed_hours=48.0, remaining_hours=72.0, prior_rate_per_hour=2.2,
            yes_book=_mk_book("ye", 0.14, 0.16), no_book=_mk_book("ne", 0.84, 0.86),
            volume_usd=25000.0, fees_enabled=True, fee_type="culture_fees", nav_usd=1000.0,
        )
        self.assertIsNotNone(c_2d)
        self.assertEqual(c_2d["side"], "NO")

        self.assertIsNotNone(parse_temp_bucket_c("Highest temperature in NYC be 54-55°F?"))
        # HRRR 18C vs 54-55F (~12.2-12.8C) -> far outside 1.6*sigma -> BUY NO
        c_wx = evaluate_t3a_hrrr_weather_no(
            station="KLGA", date_tag="2026-11-30", market_id="wx1",
            question="Highest temperature in NYC be 54-55°F?", hrrr_max_c=18.5,
            no_book=_mk_book("wn", 0.86, 0.88), volume_usd=10000.0,
            fees_enabled=True, fee_type="weather_fees", nav_usd=1000.0,
        )
        self.assertIsNotNone(c_wx)
        self.assertEqual(c_wx["side"], "NO")

        # T3B P4 premature dispute (`end_ts` 24h in future, objective numeric market)
        now = 1_795_900_000.0
        c_p4 = evaluate_t3b_p4_premature_uma_panic(
            market_id="p4_1", question="Will S&P 500 close above 7000 on Dec 1?",
            uma_status="disputed", end_ts=now + 86400.0, now_ts=now,
            yes_book=_mk_book("py", 0.64, 0.68), no_book=_mk_book("pn", 0.30, 0.34),
            volume_usd=30000.0, fees_enabled=False, fee_type="zero_fee", nav_usd=1000.0,
        )
        self.assertIsNotNone(c_p4)
        self.assertEqual(c_p4["side"], "YES")

    def test_s1_delay_gate_s2_negrisk_veto_and_graduation_grader(self) -> None:
        bk = _mk_book("s1t", 0.45, 0.49, sz=50.0)
        self.assertIsNone(evaluate_s1_inplay_delay_quote(market_id="m1", event_id="e1", question="NBA", seconds_delay=1.0, yes_book=bk))
        self.assertIsNotNone(evaluate_s1_inplay_delay_quote(market_id="m1", event_id="e1", question="NBA", seconds_delay=3.0, yes_book=bk))

        # S2 rejects negRiskAugmented=True, accepts intact closed slate with ask_sum >= 1.045
        obs = [("m1", _mk_book("t1", 0.32, 0.36)), ("m2", _mk_book("t2", 0.32, 0.36)), ("m3", _mk_book("t3", 0.32, 0.36))]
        self.assertIsNone(evaluate_s2_negrisk_presplit_yes(event_id="e", title="Aug", neg_risk=True, neg_risk_augmented=True, outcome_books=obs))
        ok_s2 = evaluate_s2_negrisk_presplit_yes(event_id="e", title="Closed", neg_risk=True, neg_risk_augmented=False, outcome_books=obs)
        self.assertIsNotNone(ok_s2)

        flagged, _ = evaluate_flow_toxicity_veto_flag(side="YES", obi=-0.70, recent_price_delta_5m=-0.06)
        self.assertTrue(flagged)

        # Grader verifies READY_FOR_OWNER_REVIEW when >= 50 clusters pass all checks
        closed_50 = [
            {"cluster_id": f"C{i}", "realized_pnl_usd": 4.0 if i % 5 != 0 else -2.0,
             "realized_pnl_15x_usd": 3.2 if i % 5 != 0 else -2.5,
             "p_model": 0.72, "entry_px": 0.55, "outcome": 1.0 if i % 5 != 0 else 0.0}
            for i in range(55)
        ]
        g_ok = grade_barbell_track("T2B_SPORTS_SHARP_ANCHOR", closed_50)
        self.assertEqual(g_ok["verdict"], "READY_FOR_OWNER_REVIEW")
        self.assertGreater(g_ok["ci95_lo_cluster_usd"], 0.0)
        self.assertGreater(g_ok["bss"], 0.05)

    def test_end_to_end_arena_cycle_persistence_and_settlement(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now = 1_795_900_000.0
            disputed = [{
                "id": "880001", "question": "Objective numeric market", "umaResolutionStatus": "disputed",
                "endDate": "2026-12-05T00:00:00Z", "volumeNum": 50000.0, "feesEnabled": False,
                "feeType": "zero_fee", "clobTokenIds": '["tok_y", "tok_n"]', "outcomes": '["Yes", "No"]',
            }]
            books = {"tok_y": _mk_book("tok_y", 0.42, 0.45, sz=80.0), "tok_n": _mk_book("tok_n", 0.45, 0.48, sz=80.0)}
            import scripts.barbell_shadow_arena as _arena_mod
            # S4A is retired (mirrored binary books make it structurally impossible): no trade by default
            self.assertTrue(_arena_mod.S4A_RETIRED_STRUCTURAL)
            _arena_mod.S4A_RETIRED_STRUCTURAL = False  # engine regression path still exercised
            try:
                res = arena.run_cycle_with_data(
                    now_ts=now, top_events=[], newest_markets=[], disputed_markets=disputed,
                    books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                    hrrr_max_c={}, reward_pools={}, clob_delays={},
                )
            finally:
                _arena_mod.S4A_RETIRED_STRUCTURAL = True
            self.assertEqual(res["cycle"], 1)
            self.assertEqual(len(arena.state["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["closed_trades"]), 1)
            self.assertTrue((Path(td) / "BARBELL_SHADOW_SCOREBOARD.md").exists())

            # Reload persisted state cleanly
            arena2 = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            self.assertEqual(arena2.state["cycle_count"], 1)

    def test_regression_sports_team_polarity_and_xtracker_window_matching(self) -> None:
        # Two-team ML where outcomes[0] is AWAY team ("Raiders") and outcomes[1] is HOME ("Browns", p_home=0.72)
        res_away0 = resolve_sports_outcome0_sharp_prob(
            outcomes=["Raiders", "Browns"],
            question="Raiders vs. Browns",
            home_short="Browns", home_name="Cleveland Browns",
            away_short="Raiders", away_name="Las Vegas Raiders",
            p_home=0.72,
        )
        self.assertIsNotNone(res_away0)
        self.assertAlmostEqual(res_away0[0], 0.28, places=4)
        self.assertEqual(res_away0[1], "Raiders")

        # Binary Yes/No with BOTH teams in question must be rejected as ambiguous
        self.assertIsNone(
            resolve_sports_outcome0_sharp_prob(
                outcomes=["Yes", "No"],
                question="Raiders vs. Browns",
                home_short="Browns", home_name="Cleveland Browns",
                away_short="Raiders", away_name="Las Vegas Raiders",
                p_home=0.72,
            )
        )

        # XTracker window matching MUST NOT cross-match Nov 27-Dec 4 onto Nov 28-Nov 30
        xt_wins = [
            {"title": "Elon Musk # tweets November 27 - December 4, 2026?", "end_ts": 1_796_403_599.0, "count": 94},
            {"title": "Elon Musk # tweets November 28 - November 30, 2026?", "end_ts": 1_796_057_999.0, "count": 41},
        ]
        m_2d = match_xtracker_window("Elon Musk # tweets November 28 - November 30, 2026?", 1_796_057_999.0, xt_wins)
        self.assertIsNotNone(m_2d)
        self.assertEqual(m_2d["count"], 41)
        self.assertIsNone(match_xtracker_window("Elon Musk # tweets November 29 - December 1, 2026?", 1_796_144_399.0, xt_wins))

    def test_slim_gamma_event_and_single_market_dedupe(self) -> None:
        huge_ev = {
            "id": "ev1", "title": "Giants vs. Colts", "negRisk": False, "description": "X" * 5000,
            "markets": (
                [{"id": "ml1", "question": "Giants vs. Colts", "description": "Y" * 2000}]
                + [{"id": f"p{i}", "question": f"Player {i} rushing yards > 50"} for i in range(60)]
            ),
        }
        slim = _slim_gamma_event(huge_ev)
        self.assertEqual(len(slim["markets"]), 1)
        self.assertNotIn("description", slim)
        self.assertNotIn("description", slim["markets"][0])

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            c = {"market_id": "m_dup", "side": "YES", "notional_usd": 20.0, "obi": 0.0}
            self.assertTrue(arena._open_shadow_position("T2B_SPORTS_SHARP_ANCHOR", "2B_m_dup", c, "tok", 0.5, 100.0))
            self.assertFalse(arena._open_shadow_position("T2B_SPORTS_SHARP_ANCHOR", "2B_MK_m_dup", c, "tok", 0.5, 101.0))

    def test_t2b_resting_quote_cancels_pre_tipoff_and_s2_zero_fill_merges_at_par(self) -> None:
        """T2B pre-game passive maker quotes cancel at T-120s (never fill in-play), and S2 0-fill 6h timeouts book $0 merge PnL."""
        from scripts.barbell_shadow_arena import BarbellShadowArena

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = 1_800_000_000.0
            # T2B quote whose game starts in 60s (< 120s) MUST cancel even though ask <= limit_px
            arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["resting_quotes"]["2B_Q_tip"] = {
                "market_id": "m_tip",
                "side": "YES",
                "token_id": "tok_tip",
                "limit_px": 0.55,
                "notional_usd": 20.0,
                "opened_ts": now_ts - 600.0,
                "game_start_ts": now_ts + 60.0,
            }
            # S2 quote with 0 filled legs after 6h MUST close at $0.00 complete-set merge (not best_bid loss!)
            arena.state["tracks"]["S2_NEGRISK_PRESPLIT_YES"]["resting_quotes"]["S2_ZERO"] = {
                "event_id": "ev_s2_0",
                "cluster_id": "S2_NR:ev_s2_0",
                "opened_ts": now_ts - 6.1 * 3600.0,
                "legs": [
                    {"token_id": "s2_a", "target_sell_px": 0.40, "initial_bid": 0.30, "filled": False},
                    {"token_id": "s2_b", "target_sell_px": 0.35, "initial_bid": 0.30, "filled": False},
                    {"token_id": "s2_c", "target_sell_px": 0.30, "initial_bid": 0.30, "filled": False},
                ],
            }
            # S2 quote with 1/3 partial fill after 6h STILL marks unsold legs to best_bid (true 1-leg adverse skew)
            arena.state["tracks"]["S2_NEGRISK_PRESPLIT_YES"]["resting_quotes"]["S2_PART"] = {
                "event_id": "ev_s2_p",
                "cluster_id": "S2_NR:ev_s2_p",
                "opened_ts": now_ts - 6.1 * 3600.0,
                "legs": [
                    {"token_id": "s2_pa", "target_sell_px": 0.40, "initial_bid": 0.35, "filled": True, "fill_px": 0.40},
                    {"token_id": "s2_pb", "target_sell_px": 0.35, "initial_bid": 0.25, "filled": False},
                    {"token_id": "s2_pc", "target_sell_px": 0.30, "initial_bid": 0.25, "filled": False},
                ],
            }
            books = {
                "tok_tip": L2BookSnapshot("tok_tip", [(0.50, 100.0)], [(0.52, 100.0)], 0.01),
                "s2_a": L2BookSnapshot("s2_a", [(0.30, 100.0)], [(0.38, 100.0)], 0.01),
                "s2_b": L2BookSnapshot("s2_b", [(0.30, 100.0)], [(0.34, 100.0)], 0.01),
                "s2_c": L2BookSnapshot("s2_c", [(0.25, 100.0)], [(0.29, 100.0)], 0.01),
                "s2_pb": L2BookSnapshot("s2_pb", [(0.25, 100.0)], [(0.34, 100.0)], 0.01),
                "s2_pc": L2BookSnapshot("s2_pc", [(0.25, 100.0)], [(0.29, 100.0)], 0.01),
            }
            arena._process_resting_quotes(books, now_ts)
            self.assertEqual(arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["resting_quotes"], {})
            self.assertEqual(arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"], {})
            s2_closed = {c["event_id"]: c for c in arena.state["tracks"]["S2_NEGRISK_PRESPLIT_YES"]["closed_trades"]}
            self.assertEqual(s2_closed["ev_s2_0"]["exit_reason"], "S2_6H_ZERO_FILL_MERGE")
            self.assertEqual(s2_closed["ev_s2_0"]["realized_pnl_usd"], 0.0)
            self.assertEqual(s2_closed["ev_s2_0"]["realized_pnl_15x_usd"], 0.0)
            self.assertEqual(s2_closed["ev_s2_p"]["exit_reason"], "S2_6H_PARTIAL_MTM")
            self.assertAlmostEqual(s2_closed["ev_s2_p"]["realized_pnl_usd"], -1.0, places=4)


if __name__ == "__main__":
    unittest.main()
