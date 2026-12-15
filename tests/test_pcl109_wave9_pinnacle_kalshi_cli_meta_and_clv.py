"""
PCL-109 — Wave-9 High-EV Orthogonal Shadow Tournament Expansion (`88 -> 92` tracks),
`T4C`/`T4G` Orphaned Resting-Quote Fix, `CLV` Telemetry & 16 Zero-Signal Wave-6 `R0` Prunings.

Verifies:
  1. Lockstep registry & shadow-only isolation (`TRACK_IDS == 92`, `BARBELL_TRACK_TO_LIVE_SLEEVE == 87`,
     `BARBELL_LIVE_ELIGIBLE_SPECS == 87`, `SCORECARD_TRACK_SPECS == 92`, `PAUSED_ZERO_SIGNAL_R0_TRACKS == 16`).
  2. Power-Method de-vig & American odds conversion math + `compute_clv_bps`.
  3. `T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER` evaluator + prop-trap/live/limit/vig/push guards.
  4. `T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE` evaluator + domain/spread/TTE guards.
  5. `T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE` strict stochastic-dominance `NO`-only + `D-006` guards.
  6. `T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK` independent-family log-odds + contradiction veto.
  7. `_process_resting_quotes()` bugfix for `T4C` & `T4G` (fill + TTL expiry) + `T10A` Pinnacle steam cancel.
  8. End-to-end `BarbellShadowArena.run_cycle_with_data()` across `T10A`, `T10C`, `T11G`, `T12C` (incl. `T11G`
     zero-leak to live signal bridge) + `CLV` refresh, settlement stamp & scorecard aggregation.
  9. `resolve_non_r0_macro_factor_direction` canonical factor routing (no false weather ICAO hits).
 10. Pure LF endings + `DEPLOY_MANIFEST` / `LOCAL_DEPLOYED_MODELS_QA_GATE` registration.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as dpl  # noqa: E402
from scripts import evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    american_odds_to_implied_prob,
    compute_clv_bps,
    devig_power_probabilities,
    evaluate_t10a_pinnacle_multi_sport_sharp_maker,
    evaluate_t10c_kalshi_longtail_lowfee_oracle,
    evaluate_t11g_weather_cli_vs_metar_basis_arb,
    evaluate_t12c_meta_ensemble_consensus,
)
from src.polymarket_research.r0_shadow_tournament_models import R0_TOURNAMENT_TRACK_IDS  # noqa: E402
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

WAVE9_TRACKS = (
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
)


def _bk(tid: str, bid: float, ask: float, sz: float = 250.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _pair(yt: str, nt: str, y_bid: float, y_ask: float, sz: float = 250.0, ts: float = 1_800_000_000.0):
    return (
        _bk(yt, y_bid, y_ask, sz=sz, ts=ts),
        _bk(nt, round(1.0 - y_ask, 4), round(1.0 - y_bid, 4), sz=sz, ts=ts),
    )


class TestPCL109Wave9TournamentExpansion(unittest.TestCase):
    def test_01_lockstep_registries_shadow_isolation_and_r0_pruning(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)
        self.assertIn("guest.api.arcadia.pinnacle.com", bsa.ALLOWED_PUBLIC_HOSTS)
        self.assertIn("mesonet.agron.iastate.edu", bsa.ALLOWED_PUBLIC_HOSTS)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        for tid in WAVE9_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            slv = BARBELL_TRACK_TO_LIVE_SLEEVE[tid]
            self.assertIn(slv, GRADUATED_BARBELL_SLEEVES)
            self.assertNotIn(slv, PURE_R0_CORE_SLEEVES)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(tid, ebg.TRACK_SPECS)
            if tid in (getattr(bsa, "PAUSED_PCL150_SHADOW_TRACKS", frozenset()) | getattr(bsa, "PAUSED_PCL173_SHADOW_TRACKS", frozenset())):
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, live_grad, f"{tid} must remain strictly shadow-only!")

        # Exactly 16 zero-signal Wave-6 R0 tracks paused; active 14 + R0_30/31 + Wave-7/8 R0_33..36 stay active
        self.assertEqual(len(bsa.PAUSED_ZERO_SIGNAL_R0_TRACKS), 16)
        self.assertTrue(bsa.PAUSED_ZERO_SIGNAL_R0_TRACKS.issubset(set(R0_TOURNAMENT_TRACK_IDS)))
        self.assertTrue(
            (
                bsa.PAUSED_ZERO_SIGNAL_R0_TRACKS
                - bsa.REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS
                - bsa.REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS
            ).issubset(
                bsa.PAUSED_LIVE_SHADOW_TRACKS
            )
        )
        for keep_r0 in (
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
        ):
            self.assertNotIn(keep_r0, bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        for pruned_172 in (
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
            "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
        ):
            self.assertIn(pruned_172, bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND", bsa.PAUSED_LIVE_SHADOW_TRACKS)

    def test_02_power_devig_and_clv_math(self) -> None:
        self.assertAlmostEqual(american_odds_to_implied_prob(-110), 110.0 / 210.0, places=6)
        self.assertAlmostEqual(american_odds_to_implied_prob(+150), 100.0 / 250.0, places=6)
        self.assertIsNone(american_odds_to_implied_prob(50))
        self.assertIsNone(american_odds_to_implied_prob(float("nan")))

        # Favorite-longshot removal: Power de-vig shifts underdog DOWN vs proportional
        p_fav = american_odds_to_implied_prob(-300)  # 0.75
        p_dog = american_odds_to_implied_prob(+220)  # 0.3125 (overround 6.25%)
        assert p_fav is not None and p_dog is not None
        dv = devig_power_probabilities((p_fav, p_dog))
        assert dv is not None
        self.assertAlmostEqual(sum(dv), 1.0, places=9)
        prop_dog = p_dog / (p_fav + p_dog)
        self.assertLess(dv[1], prop_dog)
        self.assertIsNone(devig_power_probabilities((0.65, 0.65), max_overround=0.15))

        self.assertEqual(compute_clv_bps(0.45, 0.50), 500.0)
        self.assertEqual(compute_clv_bps(0.52, 0.49), -300.0)
        self.assertIsNone(compute_clv_bps(0.0, 0.5))

    def test_03_t10a_pinnacle_sharp_maker_and_guards(self) -> None:
        yb, nb = _pair("y", "n", 0.44, 0.46)
        # Pinnacle implies ~0.524 YES (`-119` vs `+102`, vig ~3.8%, limit $1000)
        c = evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="ESPORTS",
            market_kind="MONEYLINE",
            league_name="ESL Challenger",
            date_tag="2026-12-09",
            event_id="ev1",
            market_id="m1",
            question="Counter-Strike: paiN vs ShindeN (BO3)",
            pinnacle_matchup_id="1641836100",
            pinnacle_odds_yes=-119,
            pinnacle_odds_no=102,
            pinnacle_limit_usd=1000.0,
            yes_book=yb,
            no_book=nb,
            tte_days=0.5,
            fees_enabled=True,
            fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c["side"], "YES")
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c["factor_key"], "PIN_ESPORTS:ev1")

        # Live game blocked
        self.assertIsNone(evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="ESPORTS", market_kind="MONEYLINE", league_name="ESL", date_tag="2026-12-09",
            event_id="ev1", market_id="m1", question="CS: A vs B", pinnacle_matchup_id="1",
            pinnacle_odds_yes=-119, pinnacle_odds_no=102, pinnacle_limit_usd=1000.0,
            yes_book=yb, no_book=nb, tte_days=0.5, fees_enabled=True, fee_type="sports_fees_v3",
            is_live=True,
        ))
        # Prop trap blocked ("Team to Score First")
        self.assertIsNone(evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="BASKETBALL", market_kind="MONEYLINE", league_name="NBA", date_tag="2026-12-09",
            event_id="ev2", market_id="m2", question="Spurs vs. Grizzlies: Team to Score First",
            pinnacle_matchup_id="2", pinnacle_odds_yes=-250, pinnacle_odds_no=210,
            pinnacle_limit_usd=3000.0, yes_book=yb, no_book=nb, tte_days=0.5,
            fees_enabled=True, fee_type="sports_fees_v3",
        ))
        # Major sport low limit (< $500) blocked
        self.assertIsNone(evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="HOCKEY", market_kind="MONEYLINE", league_name="NHL", date_tag="2026-12-09",
            event_id="ev3", market_id="m3", question="Rangers vs. Hurricanes",
            pinnacle_matchup_id="3", pinnacle_odds_yes=-119, pinnacle_odds_no=102,
            pinnacle_limit_usd=250.0, yes_book=yb, no_book=nb, tte_days=0.5,
            fees_enabled=True, fee_type="sports_fees_v3",
        ))
        # Integer spread push line (-2.0) blocked
        self.assertIsNone(evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="BASKETBALL", market_kind="SPREAD", league_name="NBA", date_tag="2026-12-09",
            event_id="ev4", market_id="m4", question="Spread: Celtics (-2.0)",
            pinnacle_matchup_id="4", pinnacle_odds_yes=-119, pinnacle_odds_no=102,
            pinnacle_limit_usd=2000.0, yes_book=yb, no_book=nb, tte_days=0.5,
            fees_enabled=True, fee_type="sports_fees_v3", line_points=-2.0,
        ))

    def test_04_t10c_kalshi_longtail_evaluator(self) -> None:
        yb, nb = _pair("y", "n", 0.25, 0.27)
        c = evaluate_t10c_kalshi_longtail_lowfee_oracle(
            sub_domain="AWARDS",
            series_ticker="KXOSCARPIC",
            date_tag="2026-12-20",
            event_id="ev_aw",
            market_id="m_aw",
            question="Will Movie X win Best Picture?",
            kalshi_ticker="KXOSCARPIC-27-X",
            kalshi_yes_bid=0.35,
            kalshi_yes_ask=0.36,
            yes_book=yb,
            no_book=nb,
            volume_usd=45000.0,
            tte_days=25.0,
            fees_enabled=True,
            fee_type="culture_fees",
        )
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c["side"], "YES")
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")
        # Wide Kalshi spread (> 6.5c) rejected
        self.assertIsNone(evaluate_t10c_kalshi_longtail_lowfee_oracle(
            sub_domain="AWARDS", series_ticker="KXOSCARPIC", date_tag="2026-12-20",
            event_id="ev_aw", market_id="m_aw", question="Will Movie X win?",
            kalshi_ticker="KXOSCARPIC-27-X", kalshi_yes_bid=0.30, kalshi_yes_ask=0.40,
            yes_book=yb, no_book=nb, volume_usd=10000.0, tte_days=10.0,
            fees_enabled=True, fee_type="culture_fees",
        ))

    def test_05_t11g_cli_vs_metar_stochastic_dominance_no_only(self) -> None:
        # Kalshi CLI upper-tail P(CLI >= 72F) = 0.28..0.30 -> PM :53 METAR overpriced at 0.39..0.41 -> BUY NO!
        yb, nb = _pair("wy", "wn", 0.39, 0.41)
        c = evaluate_t11g_weather_cli_vs_metar_basis_arb(
            station_code="KLAX",
            date_tag="2026-12-09",
            event_id="ev_wx",
            market_id="m_wx",
            question="Will the highest temperature in Los Angeles be 72°F or higher on December 9?",
            strike_f=72.0,
            kalshi_ticker="KXHIGHLAX-26DEC09-T71",
            kalshi_cli_yes_bid=0.28,
            kalshi_cli_yes_ask=0.30,
            yes_book=yb,
            no_book=nb,
            tte_hours=14.0,
            fees_enabled=True,
            fee_type="weather_fees",
            metar_obs_max_f=65.0,
            metar_has_maintenance=False,
            is_upper_tail_cumulative=True,
            cli_basis_prob_discount=0.015,
        )
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c["side"], "NO")
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")

        # Never emits YES when PM < Kalshi CLI (the old T5B weather trap!)
        yb_lo, nb_lo = _pair("wy2", "wn2", 0.15, 0.17)
        self.assertIsNone(evaluate_t11g_weather_cli_vs_metar_basis_arb(
            station_code="KLAX", date_tag="2026-12-09", event_id="ev_wx", market_id="m_wx",
            question="Highest temp 72°F or higher?", strike_f=72.0,
            kalshi_ticker="KXHIGHLAX-26DEC09-T71", kalshi_cli_yes_bid=0.35, kalshi_cli_yes_ask=0.37,
            yes_book=yb_lo, no_book=nb_lo, tte_hours=14.0, fees_enabled=True, fee_type="weather_fees",
        ))
        # KMIA / maintenance `$` / live METAR near strike / >91c NO tail / non-cumulative all vetoed
        for bad_kw in (
            {"station_code": "KMIA"},
            {"station_code": "HKO"},
            {"metar_has_maintenance": True},
            {"metar_obs_max_f": 70.8},
            {"is_upper_tail_cumulative": False},
        ):
            kw = dict(
                station_code="KLAX", date_tag="2026-12-09", event_id="ev_wx", market_id="m_wx",
                question="Highest temp 72°F or higher?", strike_f=72.0,
                kalshi_ticker="KXHIGHLAX-26DEC09-T71", kalshi_cli_yes_bid=0.28, kalshi_cli_yes_ask=0.30,
                yes_book=yb, no_book=nb, tte_hours=14.0, fees_enabled=True, fee_type="weather_fees",
                metar_obs_max_f=65.0, metar_has_maintenance=False, is_upper_tail_cumulative=True,
            )
            kw.update(bad_kw)
            self.assertIsNone(evaluate_t11g_weather_cli_vs_metar_basis_arb(**kw), f"failed veto for {bad_kw}")

        yb_tail, nb_tail = _pair("wyt", "wnt", 0.04, 0.06)  # NO ~0.94..0.96 -> >91c steamroller veto!
        self.assertIsNone(evaluate_t11g_weather_cli_vs_metar_basis_arb(
            station_code="KLAX", date_tag="2026-12-09", event_id="ev_wx", market_id="m_wx",
            question="Highest temp 85°F or higher?", strike_f=85.0,
            kalshi_ticker="KXHIGHLAX-26DEC09-T84", kalshi_cli_yes_bid=0.02, kalshi_cli_yes_ask=0.03,
            yes_book=yb_tail, no_book=nb_tail, tte_hours=14.0, fees_enabled=True, fee_type="weather_fees",
        ))

    def test_06_t12c_meta_ensemble_unanimous_and_contradiction_veto(self) -> None:
        yb, nb = _pair("my", "mn", 0.44, 0.46)  # mid = 0.45
        # Contradiction case (mirrors GTRN_7666253: INTERNAL_TREE YES vs KALSHI_BOOK NO!)
        c_bad, rsn_bad = evaluate_t12c_meta_ensemble_consensus(
            event_id="e1", market_id="7666253", question="CS2 Map 2", date_tag="2026-12-08",
            family_views={"INTERNAL_TREE": (0.52, 0.75), "KALSHI_BOOK": (0.305, 1.40)},
            yes_book=yb, no_book=nb, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNone(c_bad)
        self.assertEqual(rsn_bad, "contradiction_veto")

        # Unanimous 2-family YES consensus (`PINNACLE_BOOK` + `KALSHI_BOOK`)
        c_ok, rsn_ok = evaluate_t12c_meta_ensemble_consensus(
            event_id="e1", market_id="m_ok", question="Val: A vs B", date_tag="2026-12-08",
            family_views={"PINNACLE_BOOK": (0.53, 1.50), "KALSHI_BOOK": (0.51, 1.40)},
            yes_book=yb, no_book=nb, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c_ok)
        self.assertEqual(rsn_ok, "ok")
        assert c_ok is not None
        self.assertEqual(c_ok["side"], "YES")
        self.assertEqual(c_ok["oracle_families"], ["KALSHI_BOOK", "PINNACLE_BOOK"])

        # Same family collapse check
        self.assertEqual(TRACK_ORACLE_FAMILY["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"], "KALSHI_BOOK")
        self.assertEqual(TRACK_ORACLE_FAMILY["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"], "KALSHI_BOOK")
        self.assertEqual(TRACK_ORACLE_FAMILY["T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"], "KALSHI_BOOK")
        self.assertEqual(TRACK_ORACLE_FAMILY["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"], "PINNACLE_BOOK")

    def test_07_t4c_t4g_resting_quote_bugfix_and_t10a_steam_cancel(self) -> None:
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=())
            # Seed 1 resting quote on T4C (will fill), 1 expired on T4G, 1 filled on T4G, 1 steam-canceled on T10A
            arena._post_maker_shadow_quote("T4C_MIDRANGE_DERIBIT_IV_SKEW", "4C_Q_1_YES", {
                "market_id": "m_4c", "side": "YES", "limit_px": 0.40, "shares": 25.0,
                "notional_usd": 10.0, "quote_ttl_sec": 600.0, "p_model": 0.47,
            }, "tok_4c", now - 60.0)
            arena._post_maker_shadow_quote("T4G_ESPORTS_BO3_MATH_RV", "4G_Q_EXP_NO", {
                "market_id": "m_4g_exp", "side": "NO", "limit_px": 0.50, "shares": 20.0,
                "notional_usd": 10.0, "quote_ttl_sec": 300.0, "p_model": 0.56,
            }, "tok_4g_exp", now - 500.0)
            arena._post_maker_shadow_quote("T4G_ESPORTS_BO3_MATH_RV", "4G_Q_FILL_YES", {
                "market_id": "m_4g_fill", "side": "YES", "limit_px": 0.48, "shares": 20.0,
                "notional_usd": 9.6, "quote_ttl_sec": 900.0, "p_model": 0.55,
            }, "tok_4g_fill", now - 60.0)
            arena._post_maker_shadow_quote("T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", "10A_Q_STM_YES", {
                "market_id": "m_10a_stm", "side": "YES", "limit_px": 0.50, "shares": 20.0,
                "notional_usd": 10.0, "quote_ttl_sec": 900.0, "p_model": 0.56,
            }, "tok_10a_stm", now - 30.0)
            # Steam moves Pinnacle fair prob down to 0.505 -> edge 0.005 < 0.015 -> MUST cancel before fill!
            arena._pinnacle_fair_prob_map["m_10a_stm"] = (0.505, now)

            books = {
                "tok_4c": _bk("tok_4c", 0.39, 0.40, ts=now),
                "tok_4g_exp": _bk("tok_4g_exp", 0.50, 0.52, ts=now),
                "tok_4g_fill": _bk("tok_4g_fill", 0.47, 0.48, ts=now),
                "tok_10a_stm": _bk("tok_10a_stm", 0.49, 0.50, ts=now),
            }
            arena._process_resting_quotes(books, now)
            self.assertEqual(len(arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T4G_ESPORTS_BO3_MATH_RV"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T4G_ESPORTS_BO3_MATH_RV"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["open_positions"]), 0)

    def test_08_e2e_cycle_wave9_tracks_and_clv_settlement_scorecard(self) -> None:
        now = 1_796_747_200.0  # 2026-12-08
        start_future = now + 7200.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(
                out_dir=Path(td),
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE", "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"},
            )
            # Valorant match overlapped by BOTH Pinnacle (`T10A`) & Kalshi (`T10C`) -> ALSO triggers `T12C`!
            val_ev = {
                "id": "ev_val",
                "title": "Valorant: AlphaSquad vs BetaClan (BO3)",
                "markets": [{
                    "id": "m_val",
                    "_event_id": "ev_val",
                    "question": "Valorant: AlphaSquad vs BetaClan (BO3)",
                    "outcomes": json.dumps(["AlphaSquad", "BetaClan"]),
                    "clobTokenIds": json.dumps(["vy", "vn"]),
                    "endDate": "2026-12-10T18:00:00Z",
                    "feesEnabled": True,
                    "feeType": "sports_fees_v3",
                    "volumeNum": 15000.0,
                }],
            }
            # Central bank BoC event for `T10C`
            boc_ev = {
                "id": "ev_boc",
                "title": "Bank of Canada Decision in December?",
                "markets": [{
                    "id": "m_boc",
                    "_event_id": "ev_boc",
                    "question": "Will Bank of Canada hike rates by 25 bps after the December meeting?",
                    "outcomes": json.dumps(["Yes", "No"]),
                    "clobTokenIds": json.dumps(["by", "bn"]),
                    "endDate": "2026-12-12T15:00:00Z",
                    "feesEnabled": True,
                    "feeType": "economics_fees",
                    "volumeNum": 48000.0,
                }],
            }
            # Weather upper-tail market for `T11G` (PM 0.40 vs Kalshi CLI 0.29 -> BUY NO, shadow-only!)
            wx_m = {
                "id": "m_wx1",
                "_event_id": "ev_wx1",
                "question": "Will the highest temperature in Los Angeles be 72°F or higher on December 9, 2026?",
                "outcomes": json.dumps(["Yes", "No"]),
                "clobTokenIds": json.dumps(["wy", "wn"]),
                "endDate": "2026-12-10T07:00:00Z",
                "feesEnabled": True,
                "feeType": "weather_fees",
            }
            books = {}
            books["vy"], books["vn"] = _pair("vy", "vn", 0.43, 0.45, ts=now)
            books["by"], books["bn"] = _pair("by", "bn", 0.62, 0.64, ts=now)
            books["wy"], books["wn"] = _pair("wy", "wn", 0.39, 0.41, ts=now)

            pin_snap = {
                "ESPORTS": [{
                    "sport": "ESPORTS", "kind": "MONEYLINE", "matchup_id": "9001",
                    "home": "AlphaSquad", "away": "BetaClan", "league": "VCT Pacific",
                    "start_ts": start_future, "date_ymd": "2026-12-08",
                    "odds_home": -125, "odds_away": 105, "limit_usd": 800.0,
                }],
            }
            kw9_snap = {
                "CENTRAL_BANK": [{
                    "series": "KXCBDECISIONCANADA", "domain": "CENTRAL_BANK",
                    "ticker": "KXCBDECISIONCANADA-26DEC-H25", "event_ticker": "KXCBDECISIONCANADA-26DEC",
                    "title": "Will Bank of Canada hike rates by 25bps at the December meeting?",
                    "sub_title": "Yes", "yes_bid": 0.72, "yes_ask": 0.74, "date_ymd": "2026-12-12",
                }],
                "ESPORTS_VAL": [{
                    "series": "KXVALORANTGAME", "domain": "ESPORTS_VAL",
                    "ticker": "KXVALORANTGAME-26DEC08-ALP", "event_ticker": "KXVALORANTGAME-26DEC08",
                    "title": "AlphaSquad wins", "sub_title": "AlphaSquad",
                    "yes_bid": 0.52, "yes_ask": 0.54, "date_ymd": "2026-12-08",
                }],
                "AWARDS": [], "MACRO_EXT": [], "AI_MODEL": [],
            }
            kalshi_wx = {
                "weather": [{
                    "series": "KXHIGHLAX", "station": "KLAX", "ticker": "KXHIGHLAX-26DEC09-T71",
                    "date_ymd": "2026-12-09", "strike_type": "greater",
                    "floor_strike": 71.0, "cap_strike": None, "yes_bid": 0.28, "yes_ask": 0.30,
                }],
            }
            arena.run_cycle_with_data(
                now_ts=now,
                top_events=[boc_ev],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap={},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                esports_events=[val_ev],
                metar_weather_markets=[wx_m],
                metar_obs={"KLAX": {"2026-12-09": {"max_c": 18.0, "has_maintenance": False}}},
                kalshi_snap=kalshi_wx,
                pinnacle_snap=pin_snap,
                kalshi_wave9_snap=kw9_snap,
                iowa_cli_stats={"KLAX": {"prob_discount": 0.015}},
            )
            self.assertGreaterEqual(len(arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["resting_quotes"]), 1)
            self.assertGreaterEqual(len(arena.state["tracks"]["T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"]["resting_quotes"]), 2)
            self.assertEqual(len(arena.state["tracks"]["T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE"]["resting_quotes"]), 1)
            self.assertGreaterEqual(len(arena.state["tracks"]["T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK"]["resting_quotes"]), 1)

            # T11G MUST NOT emit to live_graduated_signals.jsonl
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            if sig_path.exists():
                self.assertNotIn("KXHIGHLAX", sig_path.read_text(encoding="utf-8"))

            # Verify CLV refresh + settlement stamp + scorecard aggregation
            arena._open_shadow_position(
                "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", "10A_TEST",
                {"market_id": "m_val", "side": "YES", "entry_px": 0.44, "entry_px_15x": 0.444,
                 "shares": 22.0, "notional_usd": 9.68, "cluster_id": "PIN:ESPORTS:2026-12-08:ev_val",
                 "p_model": 0.53},
                "vy", 0.44, now,
            )
            arena._refresh_open_positions_clv(books, now)
            op = arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["open_positions"]["10A_TEST"]
            self.assertEqual(op["clv_close_source"], "PINNACLE_BOOK")
            self.assertGreater(op["clv_bps_live"], 500.0)

            settled = arena._settle_open_positions(
                now + 10000.0,
                {"m_val": {"id": "m_val", "closed": True, "outcomes": json.dumps(["Yes", "No"]), "outcomePrices": json.dumps(["1", "0"])}},
            )
            self.assertEqual(settled, 1)
            cl = arena.state["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]["closed_trades"][0]
            self.assertGreater(cl["clv_bps"], 500.0)

            # Scorecard reports `clv_n == 1` & `avg_clv_bps > 500`
            rep = ebg.evaluate_barbell_graduation(arena.state, now_ts=now + 10000.0, n_boot=50)
            t10a_rep = rep["tracks"]["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER"]
            self.assertEqual(t10a_rep["clv_n"], 1)
            self.assertGreater(t10a_rep["avg_clv_bps"], 500.0)

    def test_09_canonical_factor_direction_routing(self) -> None:
        fk1, d1 = resolve_non_r0_macro_factor_direction({
            "track_id": "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
            "factor_key": "PIN_TENNIS:ev99",
            "sport": "TENNIS",
            "event_id": "ev99",
            "side": "YES",
            "question": "King vs Coulibaly",
        })
        self.assertEqual((fk1, d1), ("SPORTS:TENNIS:EV99", "YES"))

        fk2, d2 = resolve_non_r0_macro_factor_direction({
            "track_id": "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
            "sub_domain": "AWARDS",
            "factor_key": "KW9_AWARDS:ev_osc",
            "event_id": "ev_osc",
            "side": "NO",
            "question": "Will Movie K win Best Picture?",
        })
        self.assertEqual((fk2, d2), ("CULTURE:MEDIA:EV_OSC", "NO"))

        fk3, d3 = resolve_non_r0_macro_factor_direction({
            "track_id": "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
            "factor_key": "WX_CLIMETAR:KLAX",
            "event_id": "ev_wx",
            "side": "NO",
            "question": "Highest temperature in Los Angeles 72F or higher?",
        })
        self.assertEqual((fk3, d3), ("WEATHER:KLAX", "NO"))

    def test_10_pure_lf_and_deploy_manifest_registration(self) -> None:
        rel = "tests/test_pcl109_wave9_pinnacle_kalshi_cli_meta_and_clv.py"
        self.assertIn(rel, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for p_rel in (
            rel,
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
        ):
            raw = (REPO_ROOT / p_rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {p_rel}")


if __name__ == "__main__":
    unittest.main()
