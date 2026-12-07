#!/usr/bin/env python3
"""
PCL-089: Post-Only SELL HTTP 400 Crosses-Book Reprice, T4G Fair-Prob Complement Keep,
and Wave-6 Pure-R0 Soccer/Totals/UFC/Zero-Ask/Zero-Fee Execution Parity Tests.
"""

from __future__ import annotations

from datetime import datetime, timezone
import inspect
import json
from pathlib import Path
import py_compile
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_executor import (  # noqa: E402
    PolyApiException,
    PolymarketLiveExecutor,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    _is_full_game_match_total_question,
    evaluate_r0_26_ufc_combat_trees,
    evaluate_r0_deterministic_single_leg_lock,
    evaluate_r0_multi_leg_box,
    evaluate_r0_soccer_paired_trees,
    evaluate_r0_us_sports_and_alt_trees,
    extract_verified_yes_no_tokens,
)


def _jlist(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            x = json.loads(v)
            return x if isinstance(x, list) else []
        except Exception:
            return []
    return []


def _bk(tok: str, bb: float, ba: float, sz: float = 200.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    bids = [(round(bb, 4), sz)] if bb > 0.0 else []
    asks = [(round(ba, 4), sz)] if ba > 0.0 else []
    return L2BookSnapshot(token_id=tok, bids=bids, asks=asks, ts=ts)


def _mkt(
    mid: str,
    q: str,
    yt: str,
    nt: str,
    *,
    outcomes: list[str] | None = None,
    smt: str = "",
    game_start: str = "2027-01-15T20:00:00Z",
    end_date: str = "2027-01-15T23:00:00Z",
    fees_enabled: bool = False,
    fee_type: str = "zero",
) -> dict:
    return {
        "id": mid,
        "conditionId": f"0x{mid}",
        "question": q,
        "outcomes": json.dumps(outcomes or ["Yes", "No"]),
        "clobTokenIds": json.dumps([yt, nt]),
        "feesEnabled": fees_enabled,
        "feeType": fee_type,
        "volumeNum": 50000.0,
        "sportsMarketType": smt,
        "gameStartTime": game_start,
        "endDate": end_date,
        "acceptingOrders": True,
        "umaResolutionStatus": "",
    }


class _PCL089StubGradExecutor:
    def __init__(self, *, bankroll: float = 220.0) -> None:
        self.dry_run = True
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.canceled: list[str] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []
        self.order_statuses: dict[str, dict] = {}

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        st = self.order_statuses.get(oid)
        return dict(st) if isinstance(st, dict) else {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(str(oid))
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        if reservation_id:
            self.released.append(str(reservation_id))

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        self.reserved.append((str(token_id), float(size), reservation_id))

    def post_maker_entry_order(self, **kw):
        self.maker_posts.append(dict(kw))
        return {"success": True, "order_id": f"OID_089_{len(self.maker_posts)}"}


class TestPcl089R0SoccerTotalsUfcAndExitReprice(unittest.TestCase):
    def test_01_r0_soccer_paired_trees_id_fallback_and_full_game_totals(self) -> None:
        now_ts = 1_800_000_000.0
        gs_ts = now_ts + 7200.0
        books: dict[str, L2BookSnapshot] = {}

        ev_ven_sas = {
            "id": "ev_ven_sas",  # Deliberately omit `event_id` to match `fetch_gamma_soccer_paired_events`
            "title": "Venezia FC vs. US Sassuolo Calcio",
            "home_team": "Venezia FC",
            "away_team": "US Sassuolo Calcio",
            "game_start_ts": gs_ts,
            "ml_markets": [
                _mkt("ml_ven", "Will Venezia FC win?", "yv_ml", "nv_ml"),
                _mkt("ml_drw", "Will Venezia FC vs. US Sassuolo Calcio end in a draw?", "yd_ml", "nd_ml"),
                _mkt("ml_sas", "Will US Sassuolo Calcio win?", "ys_ml", "ns_ml"),
            ],
            "submarkets": [
                _mkt("sm_ah", "Spread: Venezia FC (-0.5)", "yah", "nah", outcomes=["Venezia FC", "US Sassuolo Calcio"], smt="spreads"),
                _mkt("sm_btts", "Will both teams score?", "ybtts", "nbtts", smt="both_teams_to_score"),
                # Team-specific total must NOT poison full-game O/U 1.5 detection (`P0-08`)
                _mkt(
                    "sm_team15",
                    "Venezia FC vs. US Sassuolo Calcio: Venezia O/U 1.5",
                    "yt15",
                    "nt15",
                    outcomes=["Over", "Under"],
                    smt="totals",
                ),
                _mkt(
                    "sm_tot15",
                    "Venezia FC vs. US Sassuolo Calcio: O/U 1.5",
                    "y15",
                    "n15",
                    outcomes=["Over", "Under"],
                    smt="totals",
                ),
            ],
        }
        books.update({
            "yv_ml": _bk("yv_ml", 0.51, 0.53), "nv_ml": _bk("nv_ml", 0.45, 0.47),
            "yd_ml": _bk("yd_ml", 0.25, 0.27), "nd_ml": _bk("nd_ml", 0.73, 0.75),
            "ys_ml": _bk("ys_ml", 0.20, 0.22), "ns_ml": _bk("ns_ml", 0.78, 0.80),
            "yah": _bk("yah", 0.48, 0.50), "nah": _bk("nah", 0.48, 0.50),      # NO(Ven ML) 0.47 + YES(Ven -0.5) 0.50 = 0.97 (cancel-safe $1.50!)
            "ybtts": _bk("ybtts", 0.50, 0.52), "nbtts": _bk("nbtts", 0.45, 0.47),  # NO(BTTS) 0.47 + YES(Over 1.5) 0.49 = 0.96
            "y15": _bk("y15", 0.47, 0.49), "n15": _bk("n15", 0.49, 0.51),
            "yt15": _bk("yt15", 0.05, 0.07), "nt15": _bk("nt15", 0.89, 0.91),
        })

        res = evaluate_r0_soccer_paired_trees(
            [ev_ven_sas],
            books,
            now_ts=now_ts,
            parse_json_list_fn=_jlist,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(res["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"]), 1)
        self.assertEqual(len(res["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"]), 1)
        c23 = res["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"][0]
        self.assertEqual(c23["legs"][1]["market_id"], "sm_tot15")

        # Team-only O/U 1.5 MUST NEVER trigger R0_23 when match O/U 1.5 is absent!
        ev_team_only = {
            "id": "ev_bar_mci",
            "title": "FC Barcelona vs. Manchester City FC",
            "home_team": "FC Barcelona",
            "away_team": "Manchester City FC",
            "game_start_ts": gs_ts,
            "ml_markets": [],
            "submarkets": [
                _mkt("b2", "Will both teams score?", "yb2", "nb2", smt="both_teams_to_score"),
                _mkt("tt_bar", "FC Barcelona vs. Manchester City FC: FC Barcelona O/U 2.5", "ybar", "nbar", outcomes=["Over", "Under"], smt="totals"),
                _mkt("tt_rma", "Real Madrid: O/U 1.5", "yrma", "nrma", outcomes=["Over", "Under"], smt="totals"),
                _mkt("tt_mci", "FC Barcelona vs. Manchester City FC: Manchester City O/U 1.5", "yt15b", "nt15b", outcomes=["Over", "Under"], smt="totals"),
                _mkt("tt_short", "Manchester City FC vs. Arsenal FC: Man City O/U 1.5", "ysh", "nsh", outcomes=["Over", "Under"], smt="totals"),
                _mkt("tt_sas", "Venezia FC vs. US Sassuolo Calcio: Sassuolo O/U 1.5", "ysas", "nsas", outcomes=["Over", "Under"], smt="totals"),
            ],
        }
        books.update({
            "yb2": _bk("yb2", 0.50, 0.52), "nb2": _bk("nb2", 0.40, 0.42),
            "ybar": _bk("ybar", 0.25, 0.27), "nbar": _bk("nbar", 0.71, 0.73),
            "yrma": _bk("yrma", 0.25, 0.27), "nrma": _bk("nrma", 0.71, 0.73),
            "yt15b": _bk("yt15b", 0.25, 0.27), "nt15b": _bk("nt15b", 0.71, 0.73),
            "ysh": _bk("ysh", 0.25, 0.27), "nsh": _bk("nsh", 0.71, 0.73),
            "ysas": _bk("ysas", 0.25, 0.27), "nsas": _bk("nsas", 0.71, 0.73),
        })
        res_bad = evaluate_r0_soccer_paired_trees(
            [ev_team_only],
            books,
            now_ts=now_ts,
            parse_json_list_fn=_jlist,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(res_bad["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"], [])

    def test_02_r0_us_sports_full_game_totals_and_p0_07_team_player_guards(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = datetime.fromtimestamp(now_ts + 18000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        self.assertTrue(_is_full_game_match_total_question("Hornets vs. Raptors: O/U 208.5", ["hornets", "raptors"]))
        self.assertTrue(_is_full_game_match_total_question("Total Points O/U 208.5", ["hornets", "raptors"], allow_total_points_prefix=True))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: Hornets O/U 108.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: LaMelo Ball Points O/U 24.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: 1H O/U 108.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: First-Half O/U 108.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: H1 O/U 108.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: Overtime O/U 15.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Hornets vs. Raptors: LaMelo Ball Steals O/U 1.5", ["hornets", "raptors"]))
        self.assertFalse(_is_full_game_match_total_question("Venezia FC vs. US Sassuolo Calcio: Sassuolo O/U 1.5", ["venezia", "sassuolo"]))
        self.assertFalse(_is_full_game_match_total_question("Celtics O/U 112.5", ["celtics", "raptors"]))

        ev_nba = {
            "id": "ev_nba_chator",
            "league": "NBA",
            "title": "NBA: Hornets vs. Raptors",
            "markets": [
                _mkt("ml_ch", "Hornets vs. Raptors", "yml_c", "nml_c", outcomes=["Hornets", "Raptors"], smt="moneyline", game_start=gs_iso, end_date=end_iso),
                _mkt("tot_208", "Hornets vs. Raptors: O/U 208.5", "yt_208", "nt_208", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("tot_212", "Hornets vs. Raptors: O/U 212.5", "yt_212", "nt_212", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                # Team & player totals in same event MUST NOT mix with match totals (`P0-07`)
                _mkt("tot_team", "Hornets vs. Raptors: Hornets O/U 104.5", "yt_tm", "nt_tm", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("tot_plyr", "Hornets vs. Raptors: LaMelo Ball Points O/U 24.5", "yt_pl", "nt_pl", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
            ],
        }
        books = {
            "yml_c": _bk("yml_c", 0.45, 0.47), "nml_c": _bk("nml_c", 0.53, 0.55),
            "yt_208": _bk("yt_208", 0.49, 0.51), "nt_208": _bk("nt_208", 0.47, 0.49),
            "yt_212": _bk("yt_212", 0.53, 0.55), "nt_212": _bk("nt_212", 0.43, 0.45),  # YES(O208.5) 0.51 + NO(O212.5) 0.45 = 0.96
            "yt_tm": _bk("yt_tm", 0.90, 0.92), "nt_tm": _bk("nt_tm", 0.05, 0.07),
            "yt_pl": _bk("yt_pl", 0.90, 0.92), "nt_pl": _bk("nt_pl", 0.05, 0.07),
        }
        res_nba = evaluate_r0_us_sports_and_alt_trees(
            [ev_nba],
            books,
            now_ts=now_ts,
            parse_json_list_fn=_jlist,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        r21 = res_nba["R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX"]
        self.assertEqual(len(r21), 1)
        mids = {leg["market_id"] for leg in r21[0]["legs"]}
        self.assertEqual(mids, {"tot_208", "tot_212"})

        # Event with only one match total + team/player/1H totals MUST return empty R0_21
        ev_bad = {
            "id": "ev_nba_bad",
            "league": "NBA",
            "title": "Hornets vs. Raptors",
            "markets": [
                _mkt("ml_b", "Hornets vs. Raptors", "yml_b", "nml_b", outcomes=["Hornets", "Raptors"], smt="moneyline", game_start=gs_iso, end_date=end_iso),
                _mkt("t_ok", "Hornets vs. Raptors: O/U 208.5", "yt_ok", "nt_ok", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_tm", "Hornets vs. Raptors: Hornets O/U 104.5", "yt_tm", "nt_tm", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_pl", "Hornets vs. Raptors: LaMelo Ball Points O/U 24.5", "yt_pl", "nt_pl", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_1h", "Hornets vs. Raptors: First-Half O/U 108.5", "yt_1h", "nt_1h", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_steals", "Hornets vs. Raptors: LaMelo Ball Steals O/U 1.5", "yt_st", "nt_st", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_tt", "Hornets vs. Raptors: Team Totals Over 104.5", "yt_tt", "nt_tt", outcomes=["Over", "Under"], smt="team_totals", game_start=gs_iso, end_date=end_iso),
                _mkt("t_sing", "Celtics O/U 112.5", "yt_sg", "nt_sg", outcomes=["Over", "Under"], smt="totals", game_start=gs_iso, end_date=end_iso),
            ],
        }
        books.update({
            "yml_b": _bk("yml_b", 0.45, 0.47), "nml_b": _bk("nml_b", 0.53, 0.55),
            "yt_ok": _bk("yt_ok", 0.49, 0.51), "nt_ok": _bk("nt_ok", 0.47, 0.49),
            "yt_1h": _bk("yt_1h", 0.50, 0.52), "nt_1h": _bk("nt_1h", 0.40, 0.42),
            "yt_st": _bk("yt_st", 0.50, 0.52), "nt_st": _bk("nt_st", 0.40, 0.42),
            "yt_tt": _bk("yt_tt", 0.50, 0.52), "nt_tt": _bk("nt_tt", 0.40, 0.42),
            "yt_sg": _bk("yt_sg", 0.38, 0.40), "nt_sg": _bk("nt_sg", 0.38, 0.40),
        })
        res_bad = evaluate_r0_us_sports_and_alt_trees(
            [ev_bad],
            books,
            now_ts=now_ts,
            parse_json_list_fn=_jlist,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(res_bad["R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX"], [])

        sig_ml = inspect.signature(bsa.fetch_gamma_sports_moneyline_events)
        self.assertEqual(sig_ml.parameters["lookback_h"].default, 12.0)

    def test_03_r0_ufc_wide_maker_anchor_box_and_zero_fee_0992_parity(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = datetime.fromtimestamp(now_ts + 18000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        ev_ufc = {
            "id": "ev_ufc_320",
            "title": "UFC 320: Pereira vs Ankalaev",
            "markets": [
                _mkt("uf_ml", "Pereira vs Ankalaev", "yuf_m", "nuf_m", outcomes=["Pereira", "Ankalaev"], smt="moneyline", game_start=gs_iso, end_date=end_iso),
                _mkt("uf_ko", "Will Pereira win by KO or TKO?", "yuf_k", "nuf_k", game_start=gs_iso, end_date=end_iso),
            ],
        }
        # Wide maker-anchor leg (`nuf_k` 0.40/0.98 -> spread 0.58 <= 0.75, ask+ask=1.30 -> taker fails)
        # + tight liquid hedge (`yuf_m` 0.31/0.32 -> spread 0.01 <= 0.06, sz=200) -> maker box cost 0.72!
        books_ufc = {
            "yuf_m": _bk("yuf_m", 0.31, 0.32, sz=200.0),
            "nuf_m": _bk("nuf_m", 0.67, 0.69, sz=200.0),
            "yuf_k": _bk("yuf_k", 0.02, 0.60, sz=200.0),
            "nuf_k": _bk("nuf_k", 0.40, 0.98, sz=100.0),
        }
        res_ufc = evaluate_r0_26_ufc_combat_trees(
            [ev_ufc],
            books_ufc,
            now_ts=now_ts,
            parse_json_list_fn=_jlist,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(res_ufc), 1)
        self.assertEqual(res_ufc[0]["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertLess(res_ufc[0]["box_eff_px"], 0.75)

        def _spec(mid: str, tok: str, bk: L2BookSnapshot) -> dict:
            return {
                "market_id": mid,
                "condition_id": f"0x{mid}",
                "event_id": "ev_unit",
                "question": mid,
                "side": "YES",
                "token_id": tok,
                "book": bk,
                "fees_enabled": False,
                "fee_type": "zero",
                "category": "sports",
                "neg_risk": False,
                "order_version": 2,
                "end_ts": now_ts + 7200.0,
                "tte_days": 0.1,
            }

        # Guard 1: Wide hedge leg (`spread = 0.09 > 0.06`) MUST reject!
        c_wide_h = evaluate_r0_multi_leg_box(
            track_id="R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            sub_engine="UFC_METHOD_SUBSET_FIGHTER_ML",
            cluster_id="c1",
            factor_key="f1",
            event_id="ev_u1",
            legs_spec=[
                _spec("m1", "t1", _bk("t1", 0.25, 0.34, sz=200.0)),
                _spec("m2", "t2", _bk("t2", 0.40, 0.98, sz=200.0)),
            ],
        )
        self.assertIsNone(c_wide_h)

        # Guard 2: Dust anchor bid (`best_bid = 0.03 < 0.05`) MUST reject!
        c_dust_a = evaluate_r0_multi_leg_box(
            track_id="R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            sub_engine="UFC_METHOD_SUBSET_FIGHTER_ML",
            cluster_id="c2",
            factor_key="f2",
            event_id="ev_u2",
            legs_spec=[
                _spec("m1", "t1", _bk("t1", 0.31, 0.32, sz=200.0)),
                _spec("m2", "t2", _bk("t2", 0.03, 0.60, sz=200.0)),
            ],
        )
        self.assertIsNone(c_dust_a)

        # Zero-fee 2-leg taker box with raw asks 0.493 + 0.495 (eff 0.991 w/ RTT drift) passes <= 0.992 & 1.5x stress, while 0.495 + 0.495 (eff 0.993) rejects!
        c_991 = evaluate_r0_multi_leg_box(
            track_id="R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
            sub_engine="NR2_BOX",
            cluster_id="c3",
            factor_key="f3",
            event_id="ev_u3",
            legs_spec=[
                _spec("m1", "t1", _bk("t1", 0.490, 0.493, sz=200.0)),
                _spec("m2", "t2", _bk("t2", 0.491, 0.495, sz=200.0)),
            ],
        )
        self.assertIsNotNone(c_991)
        self.assertEqual(c_991["execution_mode"], "R0_TAKER_BOX")

        c_993 = evaluate_r0_multi_leg_box(
            track_id="R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
            sub_engine="NR2_BOX",
            cluster_id="c4",
            factor_key="f4",
            event_id="ev_u4",
            legs_spec=[
                _spec("m1", "t1", _bk("t1", 0.490, 0.495, sz=200.0)),
                _spec("m2", "t2", _bk("t2", 0.491, 0.495, sz=200.0)),
            ],
        )
        self.assertIsNone(c_993)

    def test_04_r0_single_leg_lock_empty_asks_post_only_maker(self) -> None:
        now_ts = 1_800_000_000.0
        m_clinch = _mkt("m_cl", "Clinched Final Score Market", "ycl", "ncl")

        cand = evaluate_r0_deterministic_single_leg_lock(
            track_id="R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
            sub_engine="FINAL_SCORE_BOND",
            market=m_clinch,
            event_id="ev_cl",
            cluster_id="cl_1",
            factor_key="fk_1",
            side="YES",
            token_id="ycl",
            book=_bk("ycl", 0.97, 0.0, sz=200.0),  # asks=[]
            category="sports",
            now_ts=now_ts,
        )
        self.assertIsNotNone(cand)
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertAlmostEqual(cand["limit_px"], 0.971, places=4)

        # Too-low bid (< 0.50) or above max_maker_px (> 0.993) on empty-ask book MUST fail closed
        self.assertIsNone(
            evaluate_r0_deterministic_single_leg_lock(
                track_id="R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                sub_engine="FINAL_SCORE_BOND",
                market=m_clinch,
                event_id="ev_cl",
                cluster_id="cl_2",
                factor_key="fk_2",
                side="YES",
                token_id="ycl",
                book=_bk("ycl", 0.30, 0.0, sz=200.0),
                category="sports",
                now_ts=now_ts,
            )
        )
        self.assertIsNone(
            evaluate_r0_deterministic_single_leg_lock(
                track_id="R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                sub_engine="FINAL_SCORE_BOND",
                market=m_clinch,
                event_id="ev_cl",
                cluster_id="cl_3",
                factor_key="fk_3",
                side="YES",
                token_id="ycl",
                book=_bk("ycl", 0.996, 0.0, sz=200.0),
                category="sports",
                now_ts=now_ts,
            )
        )

    def test_05_post_maker_exit_order_http400_poly_api_exception_reprice_and_max_tick(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
            ex.dry_run = False
            ex.auth_mode = "LIVE"
            ex.is_authenticated = True
            ex.client = mock.MagicMock()
            ex.get_unreserved_conditional_balance = mock.MagicMock(return_value=30.0)
            ex.get_token_tick_size = mock.MagicMock(return_value=0.01)
            ex.get_token_neg_risk = mock.MagicMock(return_value=False)
            ex.get_token_order_version = mock.MagicMock(return_value=2)
            ex.client.create_order.side_effect = ["SIGNED_1", "SIGNED_2"]

            tok = "987654321098765432109"
            # Case A: 1st post_order raises HTTP 400 crosses-book -> _reprice_crossed_maker_sell_once fetches 0.94 & reprices to 0.95!
            resp_400 = types.SimpleNamespace(
                status_code=400,
                text='{"error": "invalid post-only order: order crosses book"}',
            )
            exc_cross = PolyApiException(
                resp=resp_400,
                error_msg="{'error': 'invalid post-only order: order crosses book'}",
            )
            ex.client.post_order.side_effect = [exc_cross, {"success": True, "orderID": "0xREPRICED_95"}]
            ex.get_market_book = mock.MagicMock(return_value={"bids": [{"price": "0.94", "size": "100"}], "asks": []})

            res = ex.post_maker_exit_order(token_id=tok, price=0.92, size=20.0, side="SELL")
            self.assertTrue(res["success"])
            self.assertEqual(res["orderID"], "0xREPRICED_95")
            self.assertAlmostEqual(float(res["price"]), 0.95, places=4)
            self.assertEqual(ex.client.create_order.call_count, 2)
            self.assertEqual(ex.client.post_order.call_count, 2)
            self.assertAlmostEqual(float(ex.reserved_inventory.get(tok, 0.0)), 20.0, places=4)

            # Case B: best_bid is already at $0.99 max valid tick -> do NOT fire doomed 2nd post_order!
            ex.reserved_inventory.clear()
            ex.client.create_order.reset_mock()
            ex.client.create_order.side_effect = ["SIGNED_MAX"]
            ex.client.post_order.reset_mock()
            ex.client.post_order.side_effect = [exc_cross]
            ex.get_market_book = mock.MagicMock(return_value={"bids": [{"price": "0.99", "size": "500"}], "asks": []})

            res_max = ex.post_maker_exit_order(token_id=tok, price=0.98, size=20.0, side="SELL")
            self.assertFalse(res_max["success"])
            self.assertTrue(res_max["crossed_at_max_tick"])
            self.assertEqual(ex.client.post_order.call_count, 1)
            self.assertEqual(float(ex.reserved_inventory.get(tok, 0.0)), 0.0)

            # Case C: Reprice retry encounters ambiguous TimeoutError on 2nd post_order -> MUST return outcome_unknown=True & reserve!
            tok_to = "111222333444555666777"
            ex.client.create_order.reset_mock()
            ex.client.create_order.side_effect = ["SIGNED_T1", "SIGNED_T2"]
            ex.client.post_order.reset_mock()
            ex.client.post_order.side_effect = [exc_cross, TimeoutError("CLOB read timed out")]
            ex.get_market_book = mock.MagicMock(return_value={"bids": [{"price": "0.94", "size": "100"}], "asks": []})

            res_to = ex.post_maker_exit_order(token_id=tok_to, price=0.92, size=20.0, side="SELL")
            self.assertFalse(res_to["success"])
            self.assertTrue(res_to["outcome_unknown"])
            self.assertTrue(str(res_to.get("reservation_id") or "").startswith("EXCEPTION_REPRICE_"))
            self.assertAlmostEqual(float(ex.reserved_inventory.get(tok_to, 0.0)), 20.0, places=4)

            # Case D: Dynamic tick zone crossing (`0.95 -> 0.991`): best_b=0.99 MUST refresh 0.001 tick & rebuild create_opts!
            tok_dyn = "555666777888999000111"
            ex.get_token_tick_size = mock.MagicMock(
                side_effect=lambda _t, price_hint=None: 0.001 if (price_hint is not None and float(price_hint) >= 0.96) else 0.01
            )
            ex.client.create_order.reset_mock()
            ex.client.create_order.side_effect = ["SIGNED_D1", "SIGNED_D2"]
            ex.client.post_order.reset_mock()
            ex.client.post_order.side_effect = [exc_cross, {"success": True, "orderID": "0xREPRICED_991"}]
            ex.get_market_book = mock.MagicMock(return_value={"bids": [{"price": "0.99", "size": "100"}], "asks": []})

            res_dyn = ex.post_maker_exit_order(token_id=tok_dyn, price=0.95, size=20.0, side="SELL")
            self.assertTrue(res_dyn["success"])
            self.assertEqual(res_dyn["orderID"], "0xREPRICED_991")
            self.assertAlmostEqual(float(res_dyn["price"]), 0.991, places=4)
            opts_2 = ex.client.create_order.call_args_list[1].args[1]
            if opts_2 is not None:
                self.assertEqual(str(getattr(opts_2, "tick_size", "")), "0.001")

            # Case E: Non-dict retry response after wire POST MUST reserve & return outcome_unknown=True!
            tok_nd = "222333444555666777888"
            ex.get_token_tick_size = mock.MagicMock(return_value=0.01)
            ex.client.create_order.reset_mock()
            ex.client.create_order.side_effect = ["SIGNED_ND1", "SIGNED_ND2"]
            ex.client.post_order.reset_mock()
            ex.client.post_order.side_effect = [exc_cross, None]
            ex.get_market_book = mock.MagicMock(return_value={"bids": [{"price": "0.94", "size": "100"}], "asks": []})

            res_nd = ex.post_maker_exit_order(token_id=tok_nd, price=0.92, size=20.0, side="SELL")
            self.assertFalse(res_nd["success"])
            self.assertTrue(res_nd["outcome_unknown"])
            self.assertAlmostEqual(float(ex.reserved_inventory.get(tok_nd, 0.0)), 20.0, places=4)

    def test_06_t4g_emit_generic_barbell_live_signal_includes_p_yes_fair_and_complement_keep(self) -> None:
        now_f = 1_800_000_000.0
        end_iso = datetime.fromtimestamp(now_f + 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=220.0)
            arena._live_fair_probs_by_track = {
                "7642129": {
                    "T4G_ESPORTS_BO3_MATH_RV": {
                        "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                        "p_yes": 0.44,
                        "ts": now_f,
                    }
                }
            }
            cand_no = {
                "market_id": "7642129",
                "side": "NO",
                "limit_px": 0.53,
                "p_model": 0.56,
                "edge_bps": 300.0,
                "notional_usd": 10.0,
                "quote_ttl_sec": 900.0,
                "cluster_id": "CL_7642129",
                "factor_key": "ESPORTS:7642129",
            }
            m_764 = _mkt("7642129", "Dota 2 BO3: Team A vs Team B", "Y_764", "N_764", end_date=end_iso)
            arena._emit_generic_barbell_live_signal(
                "T4G_ESPORTS_BO3_MATH_RV",
                sig_prefix="BB_T4G",
                cand=cand_no,
                m=m_764,
                eid="ev_764",
                tok="N_764",
                category="sports",
                now_ts=now_f,
                execution_mode="POST_ONLY_MAKER",
                allow_inplay=True,
            )
            lines = (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            sig_no = json.loads(lines[0])
            self.assertIn("p_yes_fair", sig_no)
            self.assertAlmostEqual(float(sig_no["p_yes_fair"]), 0.44, places=5)

            # Stale cached fair prob from prior direction (`ts = now_f - 45s, p_yes = 0.62`) MUST NOT leak onto flipped NO!
            arena._live_fair_probs_by_track["7642129"]["T4G_ESPORTS_BO3_MATH_RV"] = {
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "p_yes": 0.62,
                "ts": now_f - 45.0,
            }
            cand_flip = {**cand_no, "side": "NO", "p_model": 0.68, "limit_px": 0.64}
            arena._emit_generic_barbell_live_signal(
                "T4G_ESPORTS_BO3_MATH_RV",
                sig_prefix="BB_T4G_FLIP",
                cand=cand_flip,
                m=m_764,
                eid="ev_764",
                tok="N_764",
                category="sports",
                now_ts=now_f + 45.0,
                execution_mode="POST_ONLY_MAKER",
                allow_inplay=True,
            )
            lines2 = (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
            sig_flip = json.loads(lines2[-1])
            self.assertAlmostEqual(float(sig_flip["p_yes_fair"]), 0.32, places=5)

        # Feed that exact NO signal into graduated executor vs resting YES bid @ 0.41 -> complement keep preserves queue!
        ex = _PCL089StubGradExecutor(bankroll=220.0)
        rb = {
            "enable_barbell_graduated_live": True,
            "enable_directional_graduated_live": False,
            "barbell_graduated_tracks": ["T4G_ESPORTS_BO3_MATH_RV"],
            "graduated_wave1_allowed_barbell_tracks": ["T4G_ESPORTS_BO3_MATH_RV"],
            "wave2_deferred_barbell_tracks": [],
            "enable_r1_daily_loss_breaker": False,
            "barbell_canary_max_nav_pct": 0.052,
            "barbell_max_open_nav_pct": 0.65,
            "barbell_max_open_slots": 16,
            "barbell_max_resting_quotes": 12,
        }
        harv = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            live_bankroll=220.0,
            _last_known_collateral=220.0,
            reconciled_nav_usd=220.0,
            total_account_equity=220.0,
            current_equity_tier="HYPER_GROWTH",
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            risk_halt=False,
            global_halt=False,
            global_halt_reasons=[],
            holistic_config={"riskless_boxes": rb},
            _riskless_boxes_cfg=rb,
            _grad_tourn_hydrated=True,
            _grad_tourn_active_quotes={
                "7642129": {
                    "source": "BARBELL",
                    "order_id": "OID_Y_REST",
                    "market_id": "7642129",
                    "condition_id": "0x7642129",
                    "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                    "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                    "cluster_id": "CL_7642129",
                    "factor_key": "ESPORTS:7642129",
                    "side": "YES",
                    "token_id": "Y_764",
                    "limit_px": 0.41,
                    "shares": 10.0,
                    "p_side_model": 0.44,
                    "quoted_ts": now_f - 30.0,
                    "quote_ttl_sec": 900.0,
                    "end_ts": now_f + 7200.0,
                    "allow_inplay": True,
                    "_override_book": {"bids": [{"price": "0.41", "size": "20"}], "asks": [{"price": "0.44", "size": "20"}], "_ws_ts": now_f},
                }
            },
            _grad_tourn_open_positions={},
            _grad_tourn_seen_signal_ids={},
            _grad_tourn_auto_paused_tracks={},
            save_state=lambda: None,
        )
        harv.control_plane = UnifiedExecutionCoordinator(harv)
        sig_keep = {
            **sig_no,
            "signal_id": "sig_t4g_comp_keep",
            "emitted_ts": now_f + 10.0,
            "_override_book": {"bids": [{"price": "0.53", "size": "20"}], "asks": [{"price": "0.58", "size": "20"}], "_ws_ts": now_f + 10.0},
        }
        r_keep = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 10.0, signals_override=[sig_keep])
        self.assertEqual(ex.canceled, [], "Opposite complement T4G signal with unchanged fair must NOT ping-pong cancel!")
        self.assertFalse(any(a.get("action") == "MAKER_QUOTE_CANCELED" for a in r_keep.get("actions", [])))

        # Genuine fair reversal (`p_yes_fair = 0.25`) MUST still cancel cleanly!
        sig_rev = {**sig_keep, "signal_id": "sig_t4g_rev", "p_yes_fair": 0.25, "p_side_model": 0.75, "emitted_ts": now_f + 20.0}
        harv._grad_tourn_active_quotes["7642129"]["_override_book"]["_ws_ts"] = now_f + 20.0
        r_rev = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 20.0, signals_override=[sig_rev])
        self.assertEqual(ex.canceled, ["OID_Y_REST"])
        self.assertEqual([a["reason"] for a in r_rev["actions"] if a.get("action") == "MAKER_QUOTE_CANCELED"], ["ADVERSE_OPP_SIGNAL"])

    def test_07_pure_lf_compile_manifest_and_permission_gate(self) -> None:
        rel_self = "tests/test_pcl089_r0_soccer_totals_ufc_and_exit_reprice.py"
        self.assertIn(rel_self, DEPLOY_MANIFEST)
        self.assertIn(rel_self, LOCAL_DEPLOYED_MODELS_QA_GATE)
        files = [
            "src/polymarket_research/polymarket_live_executor.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel_self,
        ]
        for rel in files:
            p = REPO_ROOT / rel
            self.assertEqual(p.read_bytes().count(b"\r\n"), 0, f"CRLF detected in {rel}")
            py_compile.compile(str(p), doraise=True)
        allowed, blocked = PermissionGate().inspect_candidate_diff(files, "")
        self.assertTrue(allowed, msg=f"Blocked paths: {blocked}")
        self.assertEqual(blocked, [])


if __name__ == "__main__":
    unittest.main()
