#!/usr/bin/env python3
r"""
PCL-051 Algorithm Hardening & Live-Bug Regression Suite (`tests/test_pcl051_algo_hardening.py`).

Verifies every verified live bug and structural vulnerability uncovered during the forensic audit
of Wave B Barbell (`barbell_shadow_strategies.py`, `barbell_shadow_arena.py`) and Directional Alpha
(`live_shadow_signals.py`, `shadow_runner.py`):
  1. T2B permanently bans `PAUSE` (stale pre-game ESPN halftime odds) & enforces `<= 10c` edge sanity cap.
  2. P1 & P3 BOTH hard-block live/scheduled ITF tennis, ATP/WTA, esports, and `\bvs\.?\b` matchups;
     ZERO_FEE_L2_OBI Trigger B (static OBI, no dislocation) never crosses the spread as TAKER.
  3. T2D uses UTC circadian sleep curve (`elon_effective_active_hours`), `<= 30c` edge sanity cap,
     and caps mutually exclusive `YES` brackets to `<= 1` per `COUNT:` cluster.
  4. T4I rejects ALL `negRisk=True` slates, Elon/tweet count markets, and cold-start uninitialized `dp5m`.
  5. T3A HRRR & T3A Global use question local calendar date (`extract_question_date_ymd`) and veto
     `BUY NO` whenever live airport METAR `observed_max_c` is already approaching/inside the bracket.
  6. T3E enforces `+1.0C` rounding cushion, ASOS `$` maintenance veto, and blocks partial-evening
     yesterday `METAR_POST_PEAK_COOLING_NO` traps (`is_today=True`, `min_local_hour <= 13.0`, `obs_count >= 4`).
  7. T3B rejects subjective claims ("AI solve Riemann Hypothesis") and anytime-trigger ("in 2026", "by ...") markets.
  8. T4B enforces liquid tight wing anchors (`vol >= $1,500`, `spread <= 3.5c`).
  9. T4F applies textbook Stern (1994) pre-game strength drift (`pregame_p_home`) & `<= 18c` stalled-feed guard.
 10. T4G fixes `map_handicap` polarity when `outcomes` order is reversed relative to question string.
 11. T4H & T2B enforce game-date alignment (`parse_kalshi_event_ticker_date_ymd` & `±18h` `gameStartTime`)
     so back-to-back team rematches can NEVER cross-match!
 12. Zero-Trust `PermissionGate.inspect_candidate_diff == (True, [])` across all modified files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

from scripts.barbell_shadow_arena import (  # noqa: E402
    BarbellShadowArena,
    select_closing_drift_markets,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    elon_effective_active_hours,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t2d_hawkes_count_bucket,
    evaluate_t3a_global_ensemble_weather_no,
    evaluate_t3a_hrrr_weather_no,
    evaluate_t3b_p4_premature_uma_panic,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t4b_strike_ladder_convexity_rv,
    evaluate_t4f_live_scoreboard_winprob,
    evaluate_t4i_closing_hour_drift,
    parse_kalshi_event_ticker_date_ymd,
    stern_live_win_prob,
)
from src.directional_alpha.execution_microstructure import (  # noqa: E402
    derive_complement_l2_book,
    resolve_fee_schedule,
)
from src.directional_alpha.live_shadow_signals import (  # noqa: E402
    LiveDirectionalSignalSuite,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402


def _mk_book(tid: str, bid: float, ask: float, sz: float = 250.0, bid_sz: float | None = None) -> L2BookSnapshot:
    bsz = sz if bid_sz is None else bid_sz
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), bsz), (round(max(0.01, bid - 0.01), 4), bsz)],
        asks=[(round(ask, 4), sz), (round(min(0.99, ask + 0.01), 4), sz)],
        ts=1_796_200_000.0,
    )


def _mk_da_snap(
    market_id: str,
    *,
    question: str,
    category: str = "other",
    mid_px: float = 0.50,
    spread_px: float = 0.01,
    end_ts: float = 1_796_500_000.0,
    sports_market_type: str = "",
    game_start_iso: str = "",
    fees_enabled: bool = False,
    bid_sizes: list[float] | None = None,
    ask_sizes: list[float] | None = None,
) -> dict:
    b_szs = bid_sizes or [300.0, 250.0, 200.0, 150.0, 150.0]
    a_szs = ask_sizes or [300.0, 250.0, 200.0, 150.0, 150.0]
    bb = round(max(0.01, mid_px - 0.5 * spread_px), 4)
    ba = round(min(0.99, mid_px + 0.5 * spread_px), 4)
    yb = {
        "bids": [{"price": round(max(0.005, bb - 0.01 * i), 4), "size": s} for i, s in enumerate(b_szs)],
        "asks": [{"price": round(min(0.995, ba + 0.01 * i), 4), "size": s} for i, s in enumerate(a_szs)],
        "tick_size": 0.01,
        "min_order_size": 5.0,
    }
    nb = derive_complement_l2_book(yb)
    sched = resolve_fee_schedule(
        market_meta={"feeType": "zero_fee" if not fees_enabled else "sports_fees_v3", "feesEnabled": fees_enabled, "question": question},
        category=category,
        fees_enabled=fees_enabled,
    )
    return {
        "market_id": market_id,
        "condition_id": f"0x_{market_id}",
        "event_id": f"ev_{market_id}",
        "slug": question.lower().replace(" ", "-")[:60],
        "question": question,
        "category": category,
        "sports_market_type": sports_market_type,
        "game_start_iso": game_start_iso,
        "yes_token_id": f"ty_{market_id}",
        "no_token_id": f"tn_{market_id}",
        "fee_schedule": sched,
        "fee_rate": sched.fee_rate,
        "fee_exponent": sched.fee_exponent,
        "fees_enabled": sched.fees_enabled,
        "tick_size": 0.01,
        "volume_usd": 30_000.0,
        "liquidity_usd": 5_000.0,
        "uma_resolution_status": "open",
        "closed": False,
        "end_ts": end_ts,
        "yes_book": yb,
        "no_book": nb,
        "best_bid": bb,
        "best_ask": ba,
        "mid_px": mid_px,
        "spread_px": round(ba - bb, 4),
        "l1_bid_usd": bb * b_szs[0],
        "l1_ask_usd": ba * a_szs[0],
        "bid_5c_usd": sum(x["price"] * x["size"] for x in yb["bids"]),
        "ask_5c_usd": sum(x["price"] * x["size"] for x in yb["asks"]),
        "obi_5c": 0.0,
    }


class TestPCL051AlgoHardening(unittest.TestCase):
    def test_1_t2b_bans_halftime_pause_and_stale_line_divergence(self) -> None:
        # Exact Coventry City halftime trap: ESPN stale pre-game p_sharp=0.411 (p_no=0.589), Poly NO ask=0.363
        yb = _mk_book("y", 0.63, 0.64)
        nb = _mk_book("n", 0.35, 0.363)
        self.assertIsNone(
            evaluate_t2b_sports_sharp_anchor(
                market_id="6789167", event_id="EFL_1", question="Will Coventry City FC win?",
                team_name="Coventry", p_sharp=0.411, game_state="PAUSE",
                yes_book=yb, no_book=nb, volume_usd=100_000.0,
                fees_enabled=True, fee_type="sports_fees_v3",
            )
        )
        # Late pre-tipoff injury/scratch divergence (>10c edge sanity) must also be rejected in PREGAME!
        self.assertIsNone(
            evaluate_t2b_sports_sharp_anchor(
                market_id="7000001", event_id="NBA_1", question="Spurs vs Bucks",
                team_name="Spurs", p_sharp=0.68, game_state="PREGAME",
                yes_book=_mk_book("y2", 0.50, 0.52), no_book=_mk_book("n2", 0.48, 0.50),
                volume_usd=100_000.0, fees_enabled=True, fee_type="sports_fees_v3",
            )
        )
        # Clean pre-game +6c edge still passes!
        ok = evaluate_t2b_sports_sharp_anchor(
            market_id="7000002", event_id="NBA_2", question="Celtics vs Heat",
            team_name="Celtics", p_sharp=0.60, game_state="PREGAME",
            yes_book=_mk_book("y3", 0.50, 0.52), no_book=_mk_book("n3", 0.48, 0.50),
            volume_usd=100_000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(ok)
        self.assertEqual(ok["execution_mode"], "PREGAME_HOLD_TAKER")

    def test_2_directional_alpha_p1_and_p3_block_live_tennis_and_obi_trigger_b_is_maker_only(self) -> None:
        base_ts = 1_796_200_000.0
        suite = LiveDirectionalSignalSuite()
        suite.set_clock_epoch(base_ts)
        # Seed abrupt -15c drop on the exact ITF tennis match that cost P1 -$19.54!
        pts = [(base_ts - 14400 + 1800 * i, 0.50) for i in range(7)] + [(base_ts - 600, 0.44)]
        suite.seed_market_history("7476871", pts, now_epoch=base_ts)
        tennis_snap = _mk_da_snap(
            "7476871",
            question="Soma Bay 2: Marwan Ehab vs Ivan Marrero",
            category="other",  # Even when Gamma mis-tags as 'other'!
            mid_px=0.34,
            end_ts=base_ts + 72.0 * 3600.0,
            sports_market_type="moneyline",
            game_start_iso="2026-12-01 15:00:00+00",
        )
        self.assertEqual(suite.eval_p1_short_overreaction_reversion_hold(tennis_snap, []), [])
        self.assertEqual(suite.eval_p3_liquidity_shock_snapback_hold(tennis_snap, []), [])

        # Even if sports_market_type & game_start_iso are stripped, '\bvs\b' title still blocks BOTH P1 & P3!
        tennis_stripped = _mk_da_snap(
            "7476864",
            question="Trnava: Oskari Paldanius vs Ivan Ivanov",
            category="other",
            mid_px=0.34,
            end_ts=base_ts + 72.0 * 3600.0,
        )
        suite.seed_market_history("7476864", pts, now_epoch=base_ts)
        self.assertEqual(suite.eval_p1_short_overreaction_reversion_hold(tennis_stripped, []), [])
        self.assertEqual(suite.eval_p3_liquidity_shock_snapback_hold(tennis_stripped, []), [])

        # ZERO_FEE_LIVE_L2_OBI Trigger B (flat midpoint, static heavy OBI) MUST use MAKER_POST_ONLY (never TAKER!)
        geo_pts = [(base_ts - 600 + 120 * i, 0.45) for i in range(4)]
        suite.seed_market_history("3128886", geo_pts, now_epoch=base_ts)
        # First tick sets prev_t5_obi > 0.30, second tick triggers Trigger B
        snap_g1 = _mk_da_snap(
            "3128886",
            question="US announces end of Iranian blockade by December 31, 2026?",
            category="geopolitics",
            mid_px=0.45,
            spread_px=0.01,
            bid_sizes=[800.0, 600.0, 500.0, 400.0, 400.0],
            ask_sizes=[100.0, 100.0, 100.0, 100.0, 100.0],
        )
        suite.eval_zero_fee_live_l2_obi_snapback_pre_exit(snap_g1, [])
        suite.set_clock_epoch(base_ts + 60.0)
        intents_g2 = suite.eval_zero_fee_live_l2_obi_snapback_pre_exit(snap_g1, [])
        for it in intents_g2:
            self.assertEqual(it.exec_mode, "MAKER_POST_ONLY")

    def test_3_t2d_circadian_sleep_curve_and_single_yes_bracket_cap(self) -> None:
        # Exact 24h integration equals 24.000 effective hours; sleep trough (06-13 UTC) is 0.25x
        t_base = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertAlmostEqual(elon_effective_active_hours(t_base, t_base + 86400.0), 24.0, places=5)
        self.assertAlmostEqual(
            elon_effective_active_hours(t_base + 6 * 3600.0, t_base + 13 * 3600.0), 7.0 * 0.25, places=5
        )
        # At 01:00 UTC with 12h remaining (7h of which are 06-13 UTC sleep!), effective remaining << 12h!
        t_start = datetime(2026, 11, 28, 17, 0, 0, tzinfo=timezone.utc).timestamp()
        t_now = datetime(2026, 11, 30, 1, 0, 0, tzinfo=timezone.utc).timestamp()
        t_end = datetime(2026, 11, 30, 13, 0, 0, tzinfo=timezone.utc).timestamp()
        eff_rem = elon_effective_active_hours(t_now, t_end)
        self.assertLess(eff_rem, 8.5)  # 5 awake hrs * 1.309 + 7 sleep hrs * 0.25 = 8.29h vs 12.0h flat!

        # Edge sanity >30c rejected
        self.assertIsNone(
            evaluate_t2d_hawkes_count_bucket(
                event_id="1464442", market_id="m_runaway", question="Will Elon Musk post 140-164 tweets?",
                current_count=120, elapsed_hours=32.0, remaining_hours=12.0, prior_rate_per_hour=2.2,
                yes_book=_mk_book("y", 0.29, 0.30), no_book=_mk_book("n", 0.70, 0.71),
                volume_usd=50_000.0, fees_enabled=False, fee_type="zero_fee",
                window_start_ts=t_start, now_ts=t_now, window_end_ts=t_end,
            )
        )

        # Arena _open_shadow_position enforces max 1 open YES per COUNT: cluster, while allowing 2 NOs
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            c_y1 = {"market_id": "m1", "cluster_id": "COUNT:1464442", "side": "YES", "notional_usd": 20.0, "obi": 0.0}
            c_y2 = {"market_id": "m2", "cluster_id": "COUNT:1464442", "side": "YES", "notional_usd": 20.0, "obi": 0.0}
            c_n1 = {"market_id": "m3", "cluster_id": "COUNT:1464442", "side": "NO", "notional_usd": 20.0, "obi": 0.0}
            c_n2 = {"market_id": "m4", "cluster_id": "COUNT:1464442", "side": "NO", "notional_usd": 20.0, "obi": 0.0}
            c_n3 = {"market_id": "m5", "cluster_id": "COUNT:1464442", "side": "NO", "notional_usd": 20.0, "obi": 0.0}
            self.assertTrue(arena._open_shadow_position("T2D_MENTIONS_AND_HAWKES_COUNTS", "2D_m1_YES", c_y1, "t1", 0.3, t_now))
            self.assertFalse(arena._open_shadow_position("T2D_MENTIONS_AND_HAWKES_COUNTS", "2D_m2_YES", c_y2, "t2", 0.3, t_now))
            self.assertTrue(arena._open_shadow_position("T2D_MENTIONS_AND_HAWKES_COUNTS", "2D_m3_NO", c_n1, "t3", 0.85, t_now))
            self.assertTrue(arena._open_shadow_position("T2D_MENTIONS_AND_HAWKES_COUNTS", "2D_m4_NO", c_n2, "t4", 0.85, t_now))
            self.assertFalse(arena._open_shadow_position("T2D_MENTIONS_AND_HAWKES_COUNTS", "2D_m5_NO", c_n3, "t5", 0.85, t_now))

    def test_4_t4i_blocks_negrisk_tweets_and_cold_start_dp5m(self) -> None:
        now_ts = 1_796_300_000.0
        # Multi-bucket NegRisk Elon tweet slate MUST be blocked both at selector AND evaluator!
        elon_ev = [{
            "id": "ev_elon", "title": "Elon Musk # tweets Nov 27 - Dec 4?", "negRisk": True,
            "markets": [{
                "id": "m_380", "question": "Will Elon Musk post 380-399 tweets from November 27 to December 4?",
                "negRisk": True, "volumeNum": 80_000.0, "endDate": "2026-12-04T17:00:00Z",
                "outcomePrices": '["0.10", "0.90"]', "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["ey", "en"]',
            }],
        }]
        self.assertEqual(select_closing_drift_markets(elon_ev, now_ts), [])
        self.assertIsNone(
            evaluate_t4i_closing_hour_drift(
                event_id="ev_elon", market_id="m_380",
                question="Will Elon Musk post 380-399 tweets?",
                tte_hours=36.0, uma_status="",
                yes_book=_mk_book("ey", 0.09, 0.10, sz=500.0, bid_sz=100.0),
                no_book=_mk_book("en", 0.90, 0.91, sz=100.0, bid_sz=500.0),
                dp5m_yes=0.0, dp5m_no=0.0, volume_usd=80_000.0,
                fees_enabled=False, fee_type="zero_fee", neg_risk=True,
            )
        )
        # Cold-start Cycle 1 standalone binary market MUST wait >=180s before firing T4I!
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_bin = {
                "id": "m_bin1", "conditionId": "cb1", "negRisk": False,
                "question": "Will policy X pass by Dec 4?", "outcomes": ["Yes", "No"],
                "clobTokenIds": ["by", "bn"], "volumeNum": 30_000.0,
                "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-04T00:00:00Z",
            }
            bks = {
                "by": _mk_book("by", 0.88, 0.89, sz=100.0, bid_sz=500.0),
                "bn": _mk_book("bn", 0.11, 0.12, sz=500.0, bid_sz=100.0),
            }
            arena._eval_t4i_closing_drift_market(m_bin, eid="ev_b", books=bks, now_ts=now_ts)
            self.assertEqual(len(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 0)
            # 240s later with flat midpoint -> now fires cleanly!
            arena._eval_t4i_closing_drift_market(m_bin, eid="ev_b", books=bks, now_ts=now_ts + 240.0)
            self.assertEqual(len(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 1)

    def test_5_t3a_metar_veto_and_t3e_yesterday_rounding_and_maint_guards(self) -> None:
        nb = _mk_book("wn", 0.86, 0.88)
        # HRRR predicts 18.5C vs 12.2-12.8C bucket, BUT live METAR already observed 12.4C -> VETO!
        self.assertIsNone(
            evaluate_t3a_hrrr_weather_no(
                station="KLGA", date_tag="2026-12-03", market_id="wx1",
                question="Highest temperature in NYC be 54-55°F on December 3?", hrrr_max_c=18.5,
                no_book=nb, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fee",
                observed_max_c=12.4,
            )
        )
        # Global ensemble predicts [19, 19.5, 18.8, 19.2] vs 14C bucket, BUT live METAR observed 13.8C -> VETO!
        self.assertIsNone(
            evaluate_t3a_global_ensemble_weather_no(
                station="EGLC", date_tag="2026-12-03", market_id="wx2",
                question="Highest temperature in London be 14°C on December 3?",
                ensemble_max_c_members=[19.0, 19.5, 18.8, 19.2],
                no_book=nb, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fee",
                observed_max_c=13.8,
            )
        )
        # T3E: Yesterday partial evening window (`is_today=False` or `min_local_hour=20.0`) MUST NOT fire post-peak cooling!
        self.assertIsNone(
            evaluate_t3e_live_metar_weather_lock(
                station="EDDM", date_tag="2026-12-02", market_id="wx3",
                question="Will the highest temperature in Munich be 16°C on December 2?",
                local_obs_max_c=12.0, latest_temp_c=9.8, local_hour=24.0, obs_count=4,
                no_book=nb, volume_usd=5000.0, fees_enabled=False, fee_type="zero_fee",
                min_local_hour=20.0, is_today=False,
            )
        )
        # T3E: ASOS `$` maintenance flag hard-vetoes lock (`D-006`)
        self.assertIsNone(
            evaluate_t3e_live_metar_weather_lock(
                station="KLGA", date_tag="2026-12-03", market_id="wx4",
                question="Will the highest temperature in NYC be 50°F or below on December 3?",
                local_obs_max_c=14.0, latest_temp_c=13.5, local_hour=14.0, obs_count=6,
                no_book=nb, volume_usd=5000.0, fees_enabled=False, fee_type="zero_fee",
                has_maintenance_flag=True,
            )
        )
        # T3E: Rounding margin requires >= hi_c + 1.0C (55F = 12.78C; obs 13.4C < 13.78C MUST reject!)
        self.assertIsNone(
            evaluate_t3e_live_metar_weather_lock(
                station="KLAX", date_tag="2026-12-03", market_id="wx5",
                question="Will the highest temperature in Los Angeles be 55°F or below on December 3?",
                local_obs_max_c=13.4, latest_temp_c=13.0, local_hour=14.0, obs_count=6,
                no_book=nb, volume_usd=5000.0, fees_enabled=False, fee_type="zero_fee",
            )
        )

    def test_6_t3b_blocks_subjective_ai_and_anytime_trigger_markets(self) -> None:
        now = 1_796_200_000.0
        # Exact live mis-trade: "Will AI solve the Riemann Hypothesis in 2026?"
        self.assertIsNone(
            evaluate_t3b_p4_premature_uma_panic(
                market_id="4418549",
                question="Will AI solve the Riemann Hypothesis in 2026?",
                uma_status="disputed", end_ts=now + 86400.0 * 30, now_ts=now,
                yes_book=_mk_book("py", 0.40, 0.43), no_book=_mk_book("pn", 0.56, 0.58),
                volume_usd=50_000.0, fees_enabled=False, fee_type="zero_fee",
            )
        )
        # Anytime-trigger "by December 31" market rejected even without subjective keywords
        self.assertIsNone(
            evaluate_t3b_p4_premature_uma_panic(
                market_id="4418550",
                question="Will Bitcoin reach $150,000 by December 31?",
                uma_status="disputed", end_ts=now + 86400.0 * 20, now_ts=now,
                yes_book=_mk_book("py", 0.65, 0.68), no_book=_mk_book("pn", 0.31, 0.34),
                volume_usd=50_000.0, fees_enabled=False, fee_type="zero_fee",
            )
        )

    def test_7_t4b_wing_liquidity_t4f_stern_drift_t4g_polarity_and_t4h_date_alignment(self) -> None:
        # T4B rejects thin $600 wing strike
        thin_rungs = [
            {"market_id": "1", "question": "BTC above $80k?", "strike": 80000.0, "tte_days": 3.0, "volume_usd": 600.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y1", 0.79, 0.81), "no_book": _mk_book("n1", 0.19, 0.21)},
            {"market_id": "2", "question": "BTC above $85k?", "strike": 85000.0, "tte_days": 3.0, "volume_usd": 8000.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y2", 0.41, 0.42), "no_book": _mk_book("n2", 0.58, 0.59)},
            {"market_id": "3", "question": "BTC above $90k?", "strike": 90000.0, "tte_days": 3.0, "volume_usd": 8000.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y3", 0.24, 0.26), "no_book": _mk_book("n3", 0.74, 0.76)},
        ]
        self.assertIsNone(evaluate_t4b_strike_ladder_convexity_rv(asset="BTC", date_tag="2026-12-05", rungs=thin_rungs))

        # T4F Stern pre-game strength drift: +15pt pre-game favorite (p_home=0.88) trailing by 4 pts at Q3
        # has much higher win prob than driftless model!
        p_driftless = stern_live_win_prob(score_diff=-4.0, frac_remaining=0.40, sigma_game=12.0, pregame_p_home=None)
        p_with_drift = stern_live_win_prob(score_diff=-4.0, frac_remaining=0.40, sigma_game=12.0, pregame_p_home=0.88)
        self.assertLess(p_driftless, 0.40)
        self.assertGreater(p_with_drift, 0.55)
        # T4F stalled ESPN feed guard (`|p - mid| > 0.18` rejected)
        self.assertIsNone(
            evaluate_t4f_live_scoreboard_winprob(
                league="NBA", market_id="9602", event_id="NBA_STALE", question="Lakers vs Heat",
                outcome0_is_home=True, home_score=104, away_score=88, period=4, clock_sec=240.0,
                yes_book=_mk_book("y4f", 0.74, 0.76), no_book=_mk_book("n4f", 0.24, 0.26),
                volume_usd=50_000.0, fees_enabled=True, fee_type="sports_fees_v3",
            )
        )

        # T4G reversed outcomes array polarity check (`outcomes = ["Froglings", "1win"]` vs "1W (-1.5) vs Froglings (+1.5)")
        now_ts = 1_796_300_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Match winner: 1win=0.65 (q=0.602). Froglings +1.5 has true prob = 1 - q^2 = 0.638!
            # Price Froglings +1.5 ask at 0.52 (cheap!) -> MUST buy YES on Froglings (+1.5), NOT NO!
            books = {
                "ml_y": _mk_book("ml_y", 0.64, 0.66), "ml_n": _mk_book("ml_n", 0.34, 0.36),
                "hc_y": _mk_book("hc_y", 0.51, 0.52), "hc_n": _mk_book("hc_n", 0.48, 0.49),
            }
            ev_rev = {
                "id": "ev_esp_rev", "title": "Dota 2: 1win vs Froglings (BO3)",
                "markets": [
                    {
                        "id": "8411", "conditionId": "c1", "question": "Dota 2: 1win vs Froglings (BO3)",
                        "sportsMarketType": "moneyline", "gameStartTime": "2026-12-03 18:00:00+00",
                        "outcomes": ["1win", "Froglings"], "clobTokenIds": ["ml_y", "ml_n"],
                        "volumeNum": 100_000.0, "feesEnabled": True, "feeType": "sports_fees_v3",
                    },
                    {
                        "id": "8412", "conditionId": "c2", "question": "Game Handicap: 1W (-1.5) vs Froglings (+1.5)",
                        "sportsMarketType": "map_handicap", "gameStartTime": "2026-12-03 18:00:00+00",
                        "outcomes": ["Froglings", "1win"], "clobTokenIds": ["hc_y", "hc_n"],
                        "volumeNum": 15_000.0, "feesEnabled": True, "feeType": "sports_fees_v3",
                    },
                ],
            }
            arena._eval_t4g_esports_bo3_event(ev_rev, books=books, now_ts=now_ts)
            pos_4g = list(arena.state["tracks"]["T4G_ESPORTS_BO3_MATH_RV"]["open_positions"].values())
            self.assertEqual(len(pos_4g), 1)
            self.assertEqual(pos_4g[0]["side"], "YES")
            self.assertGreater(pos_4g[0]["p_model"], 0.60)  # Froglings +1.5 = 1 - 0.602^2 = 0.638!

        # T4H Kalshi event_ticker game-date extraction & back-to-back mismatch rejection!
        self.assertEqual(parse_kalshi_event_ticker_date_ymd("KXNBAGAME-26DEC02BOSDET"), "2026-12-02")
        self.assertEqual(parse_kalshi_event_ticker_date_ymd("KXNHLGAME-26NOV30NYRBOS"), "2026-11-30")
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Kalshi game is Dec 02, ESPN game is Dec 06 (rematch 4 days later!) -> MUST NOT MATCH!
            k_snap = {
                "weather": [], "price": [],
                "sports": [{
                    "series": "KXNBAGAME", "league": "NBA", "event_ticker": "KXNBAGAME-26DEC02BOSDET",
                    "game_date_ymd": "2026-12-02", "date_ymd": "2026-12-02",
                    "team0": "Boston", "team1": "Detroit",
                    "t0_bid": 0.74, "t0_ask": 0.76, "t0_ticker": "KXNBAGAME-26DEC02BOSDET-BOS",
                    "t1_bid": 0.24, "t1_ask": 0.26, "t1_ticker": "KXNBAGAME-26DEC02BOSDET-DET",
                }],
            }
            espn_rematch = [{
                "league": "NBA", "event_id": "NBA_DEC06", "game_state": "PREGAME",
                "start_ts": datetime(2026, 12, 6, 23, 0, 0, tzinfo=timezone.utc).timestamp(),
                "home_name": "Boston Celtics", "home_short": "Celtics",
                "away_name": "Detroit Pistons", "away_short": "Pistons",
                "home_aliases": ["Celtics", "Boston Celtics", "Boston"],
                "away_aliases": ["Pistons", "Detroit Pistons", "Detroit"],
                "three_way": False, "p_home": 0.60, "p_away": 0.40,
            }]
            sp_evs = [{
                "id": "ev_rematch", "title": "Celtics vs. Pistons",
                "markets": [{
                    "id": "8891", "conditionId": "c8891", "question": "Celtics vs. Pistons",
                    "sportsMarketType": "moneyline", "gameStartTime": "2026-12-06 23:00:00+00",
                    "outcomes": ["Celtics", "Pistons"], "clobTokenIds": ["ky", "kn"],
                    "volumeNum": 50_000.0, "feesEnabled": True, "feeType": "sports_fees_v3",
                }],
            }]
            arena._eval_t4h_kalshi_oracle(
                weather_markets=[], price_markets=[],
                books={"ky": _mk_book("ky", 0.59, 0.60), "kn": _mk_book("kn", 0.40, 0.41)},
                kalshi_snap=k_snap, now_ts=datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc).timestamp(),
                sports_events=sp_evs, espn_games=espn_rematch,
            )
            self.assertEqual(len(arena.state["tracks"]["T4H_KALSHI_ORACLE_LAG"]["open_positions"]), 0)

    def test_8_zero_trust_permission_gate_passes_cleanly(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(cfg)
        changed = [
            "src/directional_alpha/live_shadow_signals.py",
            "src/directional_alpha/shadow_runner.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "tests/test_barbell_shadow_arena.py",
            "tests/test_pcl050_mega_tournament_expansion.py",
            "tests/test_pcl051_algo_hardening.py",
        ]
        ok, reasons = gate.inspect_candidate_diff(changed_files=changed, diff_text="PCL-051 algorithm hardening")
        self.assertTrue(ok, msg=f"PermissionGate rejected: {reasons}")
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
