#!/usr/bin/env python3
"""
Unit & Adversarial Regression Suite for `PCL-092` Wave-7 Shadow Tournament Expansion
(Top 6 Uncorrelated Ideas -> 7 Shadow Tracks: `R0_33`, `R0_34`, `R0_35`, `T8A`, `T8B`, `T8C`, `T8D`).

Strictly stdlib `unittest`, zero network calls, zero live config/protected-file edits.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts.barbell_shadow_arena import (  # noqa: E402
    BarbellShadowArena,
    PAUSED_LIVE_SHADOW_TRACKS,
    PROMOTED_LIVE_BARBELL_TRACKS,
    _parse_json_list_field,
    extract_yes_no_tokens,
    fetch_kalshi_wave7_oracle_snapshot,
    parse_pm_player_prop_question,
)
from scripts.evaluate_barbell_graduation import (  # noqa: E402
    TRACK_SPECS as SCORECARD_TRACK_SPECS,
    evaluate_barbell_graduation,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    compute_tennis_tree_fair_prob,
    devig_kalshi_three_way_soccer,
    evaluate_t8a_kalshi_extended_esports_oracle,
    evaluate_t8b_kalshi_tennis_sharp_oracle,
    evaluate_t8c_kalshi_eu_soccer_oracle,
    evaluate_t8d_tennis_tree_rv,
    tennis_player_name_matches,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TRACK_TO_LIVE_SLEEVE,
    evaluate_r0_33_tennis_set_dominance_boxes,
    evaluate_r0_34_soccer_dc_and_clean_sheet_boxes,
    evaluate_r0_35_player_prop_monotonicity_boxes,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.tournament_graduation_evaluator import BARBELL_LIVE_ELIGIBLE_SPECS  # noqa: E402


NOW_TS = 1_796_700_000.0  # 2026-12-08 ~02:40 UTC
FUT_ISO = "2026-12-08T18:00:00Z"
END_ISO = "2026-12-08T22:00:00Z"

NEW_BARBELL_TRACKS = (
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
    "T8B_KALSHI_TENNIS_SHARP_ORACLE",
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
)
NEW_R0_TRACKS = (
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
)


def _bk(tok: str, bid: float, ask: float, sz: float = 500.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=[(bid, sz), (round(max(0.001, bid - 0.01), 4), sz)],
        asks=[(ask, sz), (round(min(0.998, ask + 0.01), 4), sz)],
        ts=NOW_TS,
    )


def _mk_arena(tmp: str) -> BarbellShadowArena:
    return BarbellShadowArena(
        out_dir=Path(tmp),
        nav_usd=1000.0,
    )


def _pm_mkt(
    mid: str,
    q: str,
    outs: list[str],
    yt: str,
    nt: str,
    smt: str,
    *,
    fee_type: str = "zero_fees",
    fees_enabled: bool = True,
    gs: str = FUT_ISO,
    end: str = END_ISO,
    desc: str = "",
    eid: str = "EV1",
    league_hint: str = "NBA",
    uma: str = "",
    outcome_prices: list[str] | None = None,
) -> dict:
    m = {
        "id": mid,
        "conditionId": f"0x{mid.zfill(64)}",
        "question": q,
        "outcomes": json.dumps(outs),
        "clobTokenIds": json.dumps([yt, nt]),
        "sportsMarketType": smt,
        "feeType": fee_type,
        "feesEnabled": fees_enabled,
        "feeSchedule": {"rate": 0} if fee_type == "zero_fees" else {"rate": 0.03},
        "gameStartTime": gs,
        "endDate": end,
        "volumeNum": 25000.0,
        "closed": False,
        "acceptingOrders": True,
        "description": desc,
        "_event_id": eid,
        "_league_hint": league_hint,
        "umaResolutionStatus": uma,
    }
    if outcome_prices is not None:
        m["outcomePrices"] = json.dumps(outcome_prices)
    return m


class TestPCL092Wave7SixNewShadowTracks(unittest.TestCase):
    def test_01_registry_lockstep_and_strict_shadow_only_isolation(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 44)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 44)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(SCORECARD_TRACK_SPECS), 111)
        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        from src.polymarket_research.r0_shadow_tournament_models import PROMOTED_LIQUID_R0_TRACK_SET
        _pcl102_owner_canaries = {
            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
            "T8B_KALSHI_TENNIS_SHARP_ORACLE",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
        } | set(PROMOTED_LIQUID_R0_TRACK_SET)
        from scripts.barbell_shadow_arena import (
            PAUSED_PCL134_SHADOW_TRACKS,
            PAUSED_PCL150_SHADOW_TRACKS,
            PAUSED_PCL172_SHADOW_TRACKS,
            PAUSED_PCL178_SHADOW_TRACKS,
            REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS,
        )
        for tid in NEW_BARBELL_TRACKS + NEW_R0_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)
            if tid in (
                ((PAUSED_PCL134_SHADOW_TRACKS | PAUSED_PCL150_SHADOW_TRACKS | PAUSED_PCL172_SHADOW_TRACKS) - REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS)
                | PAUSED_PCL178_SHADOW_TRACKS
            ):
                self.assertIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, PROMOTED_LIVE_BARBELL_TRACKS)
            if tid not in _pcl102_owner_canaries:
                self.assertNotIn(tid, live_grad, f"{tid} must remain strictly shadow-only!")

        for tid in NEW_R0_TRACKS:
            self.assertTrue(SCORECARD_TRACK_SPECS[tid]["require_zero_losses"])
            self.assertEqual(SCORECARD_TRACK_SPECS[tid]["tier"], "Tier-1 R0")
        for tid in NEW_BARBELL_TRACKS:
            self.assertEqual(SCORECARD_TRACK_SPECS[tid]["tier"], "Tier-8 RV")
            self.assertEqual(SCORECARD_TRACK_SPECS[tid]["required_feeds"], ("core",))

    def test_02_r0_33_tennis_dominance_and_adversarial_guards(self) -> None:
        # 1. Bo3 A -1.5 subset A Match Winner: ONLY allowed when BOTH carry explicit identical retirement rules (`PCL-094`)
        _same_ret = "If a player retires after 1 point, the advancing player wins."
        ml = _pm_mkt("101", "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", ["Kasidit Samrej", "Luca Castelnuovo"], "ty1", "tn1", "moneyline", desc=_same_ret)
        hc = _pm_mkt("102", "Set Handicap: Kasidit Samrej (-1.5)", ["Kasidit Samrej", "Luca Castelnuovo"], "ty2", "tn2", "tennis_set_handicap", desc=_same_ret)
        tot = _pm_mkt("103", "Total Sets: O/U 2.5", ["Over", "Under"], "ty3", "tn3", "tennis_set_totals")
        books = {
            "ty1": _bk("ty1", 0.53, 0.55), "tn1": _bk("tn1", 0.45, 0.47),
            "ty2": _bk("ty2", 0.58, 0.60), "tn2": _bk("tn2", 0.38, 0.40),
            "ty3": _bk("ty3", 0.52, 0.55), "tn3": _bk("tn3", 0.45, 0.48),
        }
        ev = {"id": "TEN1", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [ml, hc]}
        res = evaluate_r0_33_tennis_set_dominance_boxes(
            [ev], books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["track_id"], "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE")
        self.assertEqual(res[0]["sub_engine"], "TENNIS_MATCH_DOM_SET_HANDICAP")

        # 1b. Confirmed Bo3 disjoint sweep: NO(A -1.5)=0.40 + NO(Over 2.5)=0.48 = 0.88 (safe even with empty desc!)
        res_sw = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "TEN_SW", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [dict(hc, description=""), tot]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_sw), 1)
        self.assertEqual(res_sw[0]["sub_engine"], "TENNIS_BO3_SWEEP_DISJOINT_O25")

        # 2. Adversarial: conflicting OR missing retirement rules on Match ML vs Set Handicap MUST reject (`PCL-094`)!
        ml_r = dict(ml, description="If a player retires after 1 point, the advancing player wins. If walkover, 50-50.")
        hc_r = dict(hc, description="If a player retires, this market is void and refunded 50-50.")
        res_ret = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "TEN_RET", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [ml_r, hc_r]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_ret, [])
        self.assertEqual(evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "TEN_EMPTY", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [dict(ml, description=""), dict(hc, description="")]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        ), [])

        # 3. Adversarial: Wimbledon (potential men's Bo5!) MUST NOT apply Bo3 `-1.5 disjoint Over 2.5`!
        books_disj = {
            "ty2": _bk("ty2", 0.58, 0.60), "tn2": _bk("tn2", 0.40, 0.42),
            "ty3": _bk("ty3", 0.48, 0.50), "tn3": _bk("tn3", 0.48, 0.50),
        }
        res_gs = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "WIMB1", "title": "Wimbledon: Carlos Alcaraz vs Jannik Sinner", "markets": [
                _pm_mkt("104", "Set Handicap: Carlos Alcaraz (-1.5)", ["Carlos Alcaraz", "Jannik Sinner"], "ty2", "tn2", "tennis_set_handicap"),
                _pm_mkt("105", "Total Sets: O/U 2.5", ["Over", "Under"], "ty3", "tn3", "tennis_set_totals"),
            ]}],
            books_disj, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_gs, [])

        # 4. Adversarial: Doubles (`/`) and Game Handicap (`-3.5 games`) MUST reject!
        res_dbl = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "DBL1", "title": "ATP Doubles: Smith/Jones vs Lee/Park", "markets": [ml, hc]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_dbl, [])

        # 5. Bo3 `+1.5` complement (with explicit retirement rule parity): YES(B ML)=0.47 + YES(A +1.5)=0.48 = 0.95
        hc_plus = _pm_mkt("106", "Set Handicap: Kasidit Samrej (+1.5)", ["Kasidit Samrej", "Luca Castelnuovo"], "ty6", "tn6", "tennis_set_handicap", desc=_same_ret)
        books_p = {"ty1": _bk("ty1", 0.52, 0.54), "tn1": _bk("tn1", 0.45, 0.47), "ty6": _bk("ty6", 0.46, 0.48), "tn6": _bk("tn6", 0.52, 0.54)}
        res_p = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "TEN_P", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [ml, hc_plus]}],
            books_p, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_p), 1)
        self.assertEqual(res_p[0]["sub_engine"], "TENNIS_MATCH_DOM_PLUS_SET_HANDICAP")

    def test_03_r0_34_soccer_double_chance_and_clean_sheet(self) -> None:
        gs_ts = NOW_TS + 36000.0
        ml_h = _pm_mkt("201", "Will Arsenal FC win on 2026-12-08?", ["Yes", "No"], "h_y", "h_n", "moneyline")
        ml_d = _pm_mkt("202", "Will Arsenal FC vs. Chelsea FC end in a draw?", ["Yes", "No"], "d_y", "d_n", "moneyline")
        ml_a = _pm_mkt("203", "Will Chelsea FC win on 2026-12-08?", ["Yes", "No"], "a_y", "a_n", "moneyline")
        _awd_stands = "If a result is awarded, this market will resolve based on the awarded result, regardless of the score as played."
        _awd_5050 = "In any other case, including a result awarded that differs from the score as played, this market will resolve 50-50."
        dc_1x = _pm_mkt("204", "Double Chance: Arsenal FC or Draw (1X)", ["Yes", "No"], "dc_y", "dc_n", "double_chance")
        cs_h = _pm_mkt("205", "Will Arsenal FC keep a clean sheet?", ["Yes", "No"], "cs_y", "cs_n", "clean_sheet", desc=_awd_stands)
        cs_h_5050 = _pm_mkt("205b", "Will Arsenal FC keep a clean sheet?", ["Yes", "No"], "cs_y", "cs_n", "clean_sheet", desc=_awd_5050)
        btts = _pm_mkt("206", "Both Teams to Score?", ["Yes", "No"], "bt_y", "bt_n", "both_teams_to_score", desc=_awd_5050)
        tt_a = _pm_mkt("207", "Chelsea FC Team Total: O/U 0.5", ["Over", "Under"], "ta_y", "ta_n", "soccer_team_totals", desc=_awd_stands)

        # Cancellation-safe `NO(1X)` (0.27) + `NO(Away Win)` (0.68) = 0.95 < 0.992 (`$1.50` on cancel!)
        books = {
            "h_y": _bk("h_y", 0.45, 0.47), "h_n": _bk("h_n", 0.53, 0.55),
            "d_y": _bk("d_y", 0.25, 0.27), "d_n": _bk("d_n", 0.73, 0.75),
            "a_y": _bk("a_y", 0.30, 0.32), "a_n": _bk("a_n", 0.66, 0.68),
            "dc_y": _bk("dc_y", 0.71, 0.73), "dc_n": _bk("dc_n", 0.25, 0.27),
            "cs_y": _bk("cs_y", 0.36, 0.38), "cs_n": _bk("cs_n", 0.62, 0.64),
            "bt_y": _bk("bt_y", 0.52, 0.54), "bt_n": _bk("bt_n", 0.46, 0.48),
            "ta_y": _bk("ta_y", 0.62, 0.64), "ta_n": _bk("ta_n", 0.36, 0.38),
        }
        pair = {
            "id": "SOC1", "title": "Arsenal FC vs. Chelsea FC",
            "home_team": "Arsenal FC", "away_team": "Chelsea FC", "game_start_ts": gs_ts,
            "ml_markets": [ml_h, ml_d, ml_a], "submarkets": [dc_1x, cs_h, btts, tt_a],
        }
        res = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [pair], books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["track_id"], "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX")
        self.assertEqual(res[0]["sub_engine"], "SOCCER_DC_1X_VS_AWAY_PARITY")

        # Clean sheet vs BTTS mutual exclusion (requires matching `_abandon_award_rule` per `PCL-094` `B1`!):
        books_cs = {
            "cs_y": _bk("cs_y", 0.50, 0.52), "cs_n": _bk("cs_n", 0.47, 0.49),
            "bt_y": _bk("bt_y", 0.53, 0.55), "bt_n": _bk("bt_n", 0.44, 0.46),
        }
        self.assertEqual(evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [{**pair, "ml_markets": [], "submarkets": [cs_h, btts]}],
            books_cs, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        ), [])
        res_cs = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [{**pair, "ml_markets": [], "submarkets": [cs_h_5050, btts]}],
            books_cs, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_cs), 1)
        self.assertEqual(res_cs[0]["sub_engine"], "SOCCER_BTTS_DISJOINT_CLEAN_SHEET")

        # Clean sheet vs opponent team total Over 0.5 exact parity: YES(CS)=0.36 + YES(Opp O0.5)=0.58 = 0.94
        books_tt = {
            "cs_y": _bk("cs_y", 0.34, 0.36), "cs_n": _bk("cs_n", 0.64, 0.66),
            "ta_y": _bk("ta_y", 0.56, 0.58), "ta_n": _bk("ta_n", 0.42, 0.44),
        }
        res_tt = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [{**pair, "ml_markets": [], "submarkets": [cs_h, tt_a]}],
            books_tt, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_tt), 1)
        self.assertEqual(res_tt[0]["sub_engine"], "SOCCER_CS_VS_OPP_O05_PARITY")

        # Adversarial: knockout "to advance" MUST reject!
        res_ko = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [{**pair, "title": "Arsenal FC vs. Chelsea FC - To Advance"}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_ko, [])

    def test_04_r0_35_player_prop_monotonicity_and_guards(self) -> None:
        m_lo = _pm_mkt("301", "LeBron James: Points O/U 19.5", ["Over", "Under"], "p1y", "p1n", "points", eid="NBA_G1")
        m_hi = _pm_mkt("302", "LeBron James: Points O/U 24.5", ["Over", "Under"], "p2y", "p2n", "points", eid="NBA_G1")
        m_other_game = _pm_mkt("303", "LeBron James: Points O/U 24.5", ["Over", "Under"], "p2y", "p2n", "points", eid="NBA_G2")
        m_q1 = _pm_mkt("304", "LeBron James 1st Quarter Points O/U 24.5", ["Over", "Under"], "p2y", "p2n", "points", eid="NBA_G1")
        books = {
            "p1y": _bk("p1y", 0.53, 0.55), "p1n": _bk("p1n", 0.45, 0.47),
            "p2y": _bk("p2y", 0.59, 0.61), "p2n": _bk("p2n", 0.37, 0.39),
        }
        res = evaluate_r0_35_player_prop_monotonicity_boxes(
            [m_lo, m_hi], books, now_ts=NOW_TS,
            parse_prop_fn=parse_pm_player_prop_question,
            parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["track_id"], "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX")

        # Separate games -> MUST reject!
        self.assertEqual(evaluate_r0_35_player_prop_monotonicity_boxes(
            [m_lo, m_other_game], books, now_ts=NOW_TS,
            parse_prop_fn=parse_pm_player_prop_question,
            parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        ), [])

        # Sub-period 1st Quarter -> MUST reject!
        self.assertEqual(evaluate_r0_35_player_prop_monotonicity_boxes(
            [m_lo, m_q1], books, now_ts=NOW_TS,
            parse_prop_fn=parse_pm_player_prop_question,
            parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        ), [])

    def test_05_tennis_name_matcher_and_three_way_soccer_devig(self) -> None:
        self.assertTrue(tennis_player_name_matches("Kasidit Samrej", "Kasidit Samrej"))
        self.assertTrue(tennis_player_name_matches("K. Samrej", "Kasidit Samrej"))
        self.assertFalse(tennis_player_name_matches("Joao Silva", "Felipe Silva"))  # homonym guard!
        self.assertFalse(tennis_player_name_matches("Silva", "Joao Silva"))  # surname-only blocked cross-venue!
        self.assertFalse(tennis_player_name_matches("A. Smith / B. Jones", "A. Smith"))

        dv = devig_kalshi_three_way_soccer(
            home_bid=0.47, home_ask=0.50,
            draw_bid=0.23, draw_ask=0.25,
            away_bid=0.25, away_ask=0.27,
        )
        self.assertIsNotNone(dv)
        self.assertAlmostEqual(dv["p_home"] + dv["p_draw"] + dv["p_away"], 1.0, places=4)
        # Wide leg (> 5.5c) rejected
        self.assertIsNone(devig_kalshi_three_way_soccer(
            home_bid=0.40, home_ask=0.50, draw_bid=0.23, draw_ask=0.25, away_bid=0.25, away_ask=0.27,
        ))

    def test_06_t8d_exact_markov_identities_bo3_bo5_and_postset1(self) -> None:
        # At symmetric p_ml = 0.50 -> q = 0.50
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO3", market_kind="HC_A_M15", p_ml_anchor=0.50), 0.25, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO3", market_kind="HC_A_P15", p_ml_anchor=0.50), 0.75, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO5", market_kind="SET1_A", p_ml_anchor=0.50), 0.50, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO5", market_kind="HC_A_M25", p_ml_anchor=0.50), 0.125, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO5", market_kind="HC_A_M15", p_ml_anchor=0.50), 0.3125, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO5", market_kind="OVER_35", p_ml_anchor=0.50), 0.75, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="PRE_BO5", market_kind="OVER_45", p_ml_anchor=0.50), 0.375, places=6)
        # Post-Set-1 Bo3: W leads 1-0, live p_ml = 0.75 => q = 1 - sqrt(0.25) = 0.50
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="POST_SET1_BO3", market_kind="SET2_W", p_ml_anchor=0.75), 0.50, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="POST_SET1_BO3", market_kind="HC_A_M15", p_ml_anchor=0.75), 0.50, places=6)
        self.assertAlmostEqual(compute_tennis_tree_fair_prob(mode="POST_SET1_BO3", market_kind="OVER_25", p_ml_anchor=0.75), 0.50, places=6)
        # Pre-match Bo3 Set 1 / Over 2.5 MUST return None (owned by T5H — zero overlap!)
        self.assertIsNone(compute_tennis_tree_fair_prob(mode="PRE_BO3", market_kind="SET1_A", p_ml_anchor=0.60))
        self.assertIsNone(compute_tennis_tree_fair_prob(mode="PRE_BO3", market_kind="OVER_25", p_ml_anchor=0.60))

    def test_07_t8a_t8b_t8c_strict_maker_only_and_guards(self) -> None:
        yb = _bk("y", 0.49, 0.52)
        nb = _bk("n", 0.48, 0.51)
        c_a = evaluate_t8a_kalshi_extended_esports_oracle(
            sub_domain="COD_ML", game_code="COD", date_tag="2026-12-08",
            event_id="E1", market_id="M1", question="OpTic Texas vs LA Thieves",
            kalshi_ticker="KXCODGAME-1", kalshi_yes_bid=0.62, kalshi_yes_ask=0.65,
            yes_book=yb, no_book=nb, volume_usd=10000.0, fees_enabled=True, fee_type="sports_fees_v3",
            game_start_ts=NOW_TS + 7200.0, now_ts=NOW_TS,
        )
        self.assertIsNotNone(c_a)
        self.assertEqual(c_a["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_a["side"], "YES")

        c_b = evaluate_t8b_kalshi_tennis_sharp_oracle(
            sub_domain="TENNIS_ML", tour="ATP_CH", date_tag="2026-12-08",
            event_id="E2", market_id="M2", question="Kasidit Samrej vs Luca Castelnuovo",
            kalshi_ticker="KXATPCHALLENGERMATCH-1", kalshi_yes_bid=0.60, kalshi_yes_ask=0.62,
            yes_book=yb, no_book=nb, volume_usd=5000.0, fees_enabled=True, fee_type="sports_fees_v3",
            game_start_ts=NOW_TS + 7200.0, now_ts=NOW_TS,
        )
        self.assertIsNotNone(c_b)
        self.assertEqual(c_b["execution_mode"], "POST_ONLY_MAKER")

        # T8C rejects "to advance" knockout phrasing
        c_c_bad = evaluate_t8c_kalshi_eu_soccer_oracle(
            sub_domain="EU_SOCCER_3WAY_ML", league="UCL", date_tag="2026-12-08",
            event_id="E3", market_id="M3", question="Will Chelsea advance to the next round?",
            kalshi_ticker="KXUCLGAME-1", p_yes_fair=0.62, uncertainty_half_width=0.01,
            yes_book=yb, no_book=nb, volume_usd=5000.0, fees_enabled=True, fee_type="zero_fees",
            game_start_ts=NOW_TS + 7200.0, now_ts=NOW_TS,
        )
        self.assertIsNone(c_c_bad)

    def test_08_kalshi_wave7_fetcher_429_cache_retention(self) -> None:
        prev = {
            "esports_cod": [{"ticker": "CACHED_COD"}],
            "esports_maps": [],
            "esports_spreads": [],
            "tennis_ml": [{"ticker": "CACHED_TEN"}],
            "tennis_sets": [],
            "eu_soccer_ext": [],
            "eu_soccer_3way": [{"ticker": "CACHED_SOC"}],
        }
        err_429 = urllib.error.HTTPError("https://api.elections.kalshi.com", 429, "Too Many Requests", {}, None)
        with mock.patch.object(bsa, "_http_json", side_effect=err_429) as m_http:
            out = fetch_kalshi_wave7_oracle_snapshot(NOW_TS, prev_snap=prev, sleep_sec=0.0)
        # Immediately short-circuits after first 429 and retains prior cache!
        self.assertEqual(m_http.call_count, 1)
        self.assertEqual(out["esports_cod"], [{"ticker": "CACHED_COD"}])
        self.assertEqual(out["tennis_ml"], [{"ticker": "CACHED_TEN"}])
        self.assertEqual(out["eu_soccer_3way"], [{"ticker": "CACHED_SOC"}])

    def test_09_end_to_end_arena_cycle_routing_fair_probs_and_postset1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arena = _mk_arena(tmp)
            cod_m = _pm_mkt("801", "Call of Duty: OpTic Texas vs Los Angeles Thieves", ["OpTic Texas", "Los Angeles Thieves"], "cy", "cn", "moneyline", eid="ECOD")
            cs_sp = _pm_mkt("802", "Map Handicap: Hype Tech (+1.5)", ["Hype Tech", "Spectre Esports"], "sy", "sn", "map_handicap", eid="ECS")
            ten_ml = _pm_mkt("803", "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", ["Kasidit Samrej", "Luca Castelnuovo"], "tmy", "tmn", "moneyline", eid="ETEN")
            # Opponent (Castelnuovo) is outcomes[0] with +1.5 -> exercises flip_for_o0!
            ten_hc = _pm_mkt("804", "Set Handicap: Luca Castelnuovo (+1.5)", ["Luca Castelnuovo", "Kasidit Samrej"], "thy", "thn", "tennis_set_handicap", eid="ETEN")
            # Live Post-Set-1 tennis event with authoritative UMA-resolved Set 1 winner
            live_ml = _pm_mkt("805", "ATP: Jannik Sinner vs Taylor Fritz", ["Jannik Sinner", "Taylor Fritz"], "lmy", "lmn", "moneyline", eid="ELIVE", gs="2026-12-08T01:00:00Z")
            live_s1 = _pm_mkt("806", "Set 1 Winner: Jannik Sinner vs Taylor Fritz", ["Jannik Sinner", "Taylor Fritz"], "ls1y", "ls1n", "tennis_first_set_winner", eid="ELIVE", uma="resolved", outcome_prices=["1", "0"])
            live_s2 = _pm_mkt("807", "Set 2 Winner: Jannik Sinner vs Taylor Fritz", ["Jannik Sinner", "Taylor Fritz"], "ls2y", "ls2n", "tennis_set_winner", eid="ELIVE", gs="2026-12-08T01:00:00Z")
            soc_h = _pm_mkt("808", "Will Lille win on 2026-12-08?", ["Yes", "No"], "sh_y", "sh_n", "moneyline", eid="ESOC")

            books = {
                "cy": _bk("cy", 0.50, 0.52), "cn": _bk("cn", 0.48, 0.50),
                "sy": _bk("sy", 0.54, 0.56), "sn": _bk("sn", 0.44, 0.46),
                "tmy": _bk("tmy", 0.49, 0.51), "tmn": _bk("tmn", 0.49, 0.51),
                # At p_ml=0.50, P(Samrej -1.5)=0.25 => P(Castelnuovo +1.5)=0.75; mispriced at 0.62/0.64 -> BUY YES (Castelnuovo +1.5)!
                "thy": _bk("thy", 0.61, 0.64), "thn": _bk("thn", 0.36, 0.39),
                # Post-Set-1: Sinner won Set 1, live ML=0.75 => fair Set 2 = 0.50; mispriced at 0.36/0.39 -> BUY YES!
                "lmy": _bk("lmy", 0.74, 0.76), "lmn": _bk("lmn", 0.24, 0.26),
                "ls2y": _bk("ls2y", 0.36, 0.39), "ls2n": _bk("ls2n", 0.61, 0.64),
                # Soccer 3-way: Lille fair ~0.46 vs book 0.35/0.37 -> BUY YES!
                "sh_y": _bk("sh_y", 0.35, 0.37), "sh_n": _bk("sh_n", 0.63, 0.65),
            }
            kw7 = {
                "esports_cod": [{
                    "series": "KXCODGAME", "game": "COD", "game_date_ymd": "2026-12-08",
                    "team0": "OpTic Texas", "team1": "Los Angeles Thieves",
                    "t0_bid": 0.62, "t0_ask": 0.65, "t0_ticker": "KXCOD-TEX",
                    "t1_bid": 0.35, "t1_ask": 0.38, "t1_ticker": "KXCOD-LAT",
                }],
                "esports_maps": [],
                "esports_spreads": [{
                    "series": "KXCS2SPREAD", "game": "CS2", "game_date_ymd": "2026-12-08",
                    "team0": "Spectre Esports", "team1": "Hype Tech", "fav_team": "Spectre Esports",
                    "pm_line": -1.5, "ticker": "KXCS2SP-SPE", "yes_bid": 0.30, "yes_ask": 0.33,
                }],
                "tennis_ml": [{
                    "series": "KXATPCHALLENGERMATCH", "tour": "ATP_CH", "game_date_ymd": "2026-12-08",
                    "player0": "Kasidit Samrej", "player1": "Luca Castelnuovo",
                    "p0_bid": 0.60, "p0_ask": 0.62, "p0_ticker": "KXTEN-SAM",
                    "p1_bid": 0.38, "p1_ask": 0.40, "p1_ticker": "KXTEN-CAS",
                }],
                "tennis_sets": [],
                "eu_soccer_ext": [],
                "eu_soccer_3way": [{
                    "series": "KXLIGUE1GAME", "league": "LIGUE1", "game_date_ymd": "2026-12-08",
                    "team0": "Lille", "team1": "Lorient",
                    "t0_ticker": "KXL1-LIL", "t1_ticker": "KXL1-FCL", "draw_ticker": "KXL1-TIE",
                    "p_t0": 0.46, "p_t1": 0.25, "p_draw": 0.29,
                    "hw_t0": 0.008, "hw_t1": 0.008, "hw_draw": 0.008,
                }],
            }
            arena.run_cycle_with_data(
                now_ts=NOW_TS, top_events=[], newest_markets=[], disputed_markets=[], books=books,
                deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
                esports_events=[
                    {"id": "ECOD", "title": "Call of Duty: OpTic Texas vs Los Angeles Thieves (BO5)", "markets": [cod_m]},
                    {"id": "ECS", "title": "Counter-Strike: Spectre Esports vs Hype Tech (BO3)", "markets": [cs_sp]},
                ],
                sports_tree_snap={
                    "alt_trees": [], "ufc": [],
                    "tennis": [
                        {"id": "ETEN", "title": "ATP Challenger: Kasidit Samrej vs Luca Castelnuovo", "markets": [ten_ml, ten_hc], "_is_inplay": False, "_resolved_set1_markets": []},
                        {"id": "ELIVE", "title": "ATP: Jannik Sinner vs Taylor Fritz", "markets": [live_ml, live_s2], "_is_inplay": True, "_resolved_set1_markets": [live_s1]},
                    ],
                },
                soccer_paired_events=[{
                    "id": "ESOC", "title": "Lille vs. Lorient", "home_team": "Lille", "away_team": "Lorient",
                    "game_start_ts": NOW_TS + 55000.0, "ml_markets": [soc_h], "submarkets": [],
                }],
                kalshi_wave7_snap=kw7,
            )
            self.assertEqual(len(arena.state["tracks"]), 111)
            self.assertGreaterEqual(len(arena.state["tracks"]["T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"]["resting_quotes"]), 2)
            self.assertEqual(len(arena.state["tracks"]["T8B_KALSHI_TENNIS_SHARP_ORACLE"]["resting_quotes"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE"]["resting_quotes"]), 1)
            t8d_rqs = arena.state["tracks"]["T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"]["resting_quotes"]
            self.assertEqual(len(t8d_rqs), 2)
            # Check flipped polarity quote on 804: BUY YES (Castelnuovo +1.5, fair 0.75!)
            q804 = next(q for q in t8d_rqs.values() if q["market_id"] == "804")
            self.assertEqual(q804["side"], "YES")
            self.assertAlmostEqual(q804["p_yes_fair"], 0.75, places=3)
            # Check live post-Set-1 quote on 807 has game_start_ts=0.0 so T-120s guard won't cancel it!
            q807 = next(q for q in t8d_rqs.values() if q["market_id"] == "807")
            self.assertEqual(q807["side"], "YES")
            self.assertEqual(q807["game_start_ts"], 0.0)

            # Scorecard grades all 83 tracks cleanly
            rep = evaluate_barbell_graduation(arena.state)
            self.assertEqual(len(rep["tracks"]), 111)


if __name__ == "__main__":
    unittest.main()
