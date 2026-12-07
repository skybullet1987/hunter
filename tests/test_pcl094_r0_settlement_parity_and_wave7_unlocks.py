#!/usr/bin/env python3
"""
Unit & Adversarial Regression Suite for `PCL-094`:
  1. Soccer 3-Way NegRisk vs. 2-Way Binary postponement/cancellation payoff parity (`R0_22`, `R0_34`).
  2. Tennis Set-1 mid-match retirement payoff parity & `_slim_gamma_market` `_retire_rule` preservation (`R0_33`).
  3. Esports Post-Map-1 inter-map/pick-ban forfeit parity (`R0_25` series `-1.5` vs `Over 2.5`).
  4. Scenario Wall `"less than"`/`"greater than"` crypto direction parser (`mkt=7561343`) & Wave-7 `T8A-T8D`
     sports isolation (`James Kent Trotter` -> `SPORTS:TENNIS:*`, never `WEATHER:KENT`).
  5. `0`-HTTP-cost `R0_35` multi-rung Gamma player-prop ladder retention & `T8C`/`R0_18` 10-day standalone
     3-way soccer hydration without `T6A` false `missing_3way_books` diagnostics.
  6. Hard-pause invariant on `B2_BARRIER_NO_LOCK`.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts.barbell_shadow_arena import (  # noqa: E402
    BarbellShadowArena,
    _parse_json_list_field,
    _slim_gamma_market,
    extract_yes_no_tokens,
    fetch_gamma_soccer_paired_events,
    fetch_gamma_sports_player_prop_markets,
)
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    evaluate_r0_33_tennis_set_dominance_boxes,
    evaluate_r0_34_soccer_dc_and_clean_sheet_boxes,
    evaluate_r0_esports_boxes,
    evaluate_r0_soccer_paired_trees,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    resolve_non_r0_macro_factor_direction,
)


NOW_TS = 1_796_700_000.0
FUT_ISO = "2026-12-09T18:00:00Z"
END_ISO = "2026-12-09T22:00:00Z"


def _bk(tok: str, bid: float, ask: float, sz: float = 500.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=[(bid, sz), (round(max(0.001, bid - 0.01), 4), sz)],
        asks=[(ask, sz), (round(min(0.998, ask + 0.01), 4), sz)],
        ts=NOW_TS,
    )


def _mkt(
    mid: str,
    q: str,
    outs: list[str],
    yt: str,
    nt: str,
    smt: str,
    *,
    desc: str = "",
    gs: str = FUT_ISO,
    end: str = END_ISO,
    uma: str = "",
    closed: bool = False,
    outcome_prices: list[str] | None = None,
    events: list[dict] | None = None,
    neg_risk: bool = False,
) -> dict:
    m = {
        "id": mid,
        "conditionId": f"0x{mid.zfill(64)}",
        "question": q,
        "outcomes": json.dumps(outs),
        "clobTokenIds": json.dumps([yt, nt]),
        "sportsMarketType": smt,
        "feeType": "zero_fees",
        "feesEnabled": True,
        "feeSchedule": {"rate": 0},
        "gameStartTime": gs,
        "endDate": end,
        "volumeNum": 30000.0,
        "closed": closed,
        "acceptingOrders": not closed,
        "description": desc,
        "umaResolutionStatus": uma,
        "negRisk": neg_risk,
    }
    if outcome_prices is not None:
        m["outcomePrices"] = json.dumps(outcome_prices)
    if events is not None:
        m["events"] = events
    return m


class TestPCL094R0SettlementParityAndWave7Unlocks(unittest.TestCase):
    def test_01_r0_22_and_r0_34_reject_postponement_asymmetry_and_allow_cancel_safe_complements(self) -> None:
        # Exact reproduction of postponed `FK Livyi Bereh vs. FK Dynamo Kyiv` (`7555705` + `7571957`):
        # 3-way ML prices Draw=0.97, Dynamo=0.03; 2-way spreads/DC price 0.50/0.50 (`Cancel -> $0 + $0.50 = $0.50`!).
        gs_ts = NOW_TS + 86400.0
        ml_h = _mkt("7555703", "Will FK Livyi Bereh win on 2026-12-12?", ["Yes", "No"], "lh_y", "lh_n", "moneyline", neg_risk=True)
        ml_d = _mkt("7555704", "Will FK Livyi Bereh vs. FK Dynamo Kyiv end in a draw?", ["Yes", "No"], "ld_y", "ld_n", "moneyline", neg_risk=True)
        ml_a = _mkt("7555705", "Will FK Dynamo Kyiv win on 2026-12-12?", ["Yes", "No"], "la_y", "la_n", "moneyline", neg_risk=True)
        sp_45 = _mkt("7571957", "Spread: FK Dynamo Kyiv (-4.5)", ["FK Dynamo Kyiv", "FK Livyi Bereh"], "sp45_y", "sp45_n", "spreads")
        sp_05 = _mkt("7571950", "Spread: FK Dynamo Kyiv (-0.5)", ["FK Dynamo Kyiv", "FK Livyi Bereh"], "sp05_y", "sp05_n", "spreads")
        dc_1x = _mkt("7571960", "Double Chance: FK Livyi Bereh or Draw (1X)", ["Yes", "No"], "dc_y", "dc_n", "double_chance")

        postponed_books = {
            "lh_y": _bk("lh_y", 0.008, 0.012), "lh_n": _bk("lh_n", 0.988, 0.992),
            "ld_y": _bk("ld_y", 0.970, 0.980), "ld_n": _bk("ld_n", 0.020, 0.030),
            "la_y": _bk("la_y", 0.021, 0.031), "la_n": _bk("la_n", 0.969, 0.979),
            "sp45_y": _bk("sp45_y", 0.48, 0.51), "sp45_n": _bk("sp45_n", 0.49, 0.51),
            "sp05_y": _bk("sp05_y", 0.48, 0.51), "sp05_n": _bk("sp05_n", 0.49, 0.51),
            "dc_y": _bk("dc_y", 0.48, 0.51), "dc_n": _bk("dc_n", 0.49, 0.51),
        }
        pair = {
            "id": "1499890",
            "more_event_id": "1504855",
            "title": "FK Livyi Bereh vs. FK Dynamo Kyiv",
            "home_team": "FK Livyi Bereh",
            "away_team": "FK Dynamo Kyiv",
            "game_start_ts": gs_ts,
            "ml_markets": [ml_h, ml_d, ml_a],
            "submarkets": [sp_45, sp_05, dc_1x],
        }
        res_22 = evaluate_r0_soccer_paired_trees(
            [pair], postponed_books, now_ts=NOW_TS,
            parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_22["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"], [])
        res_34 = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [pair], postponed_books, now_ts=NOW_TS,
            parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_34, [])

        # Even if `ml_draw` were normal (0.26), `YES(ML) + NO(-0.5)` and `YES(1X) + YES(Away)` MUST still be rejected!
        normal_draw_unsafe_books = dict(postponed_books)
        normal_draw_unsafe_books.update({
            "ld_y": _bk("ld_y", 0.25, 0.27), "ld_n": _bk("ld_n", 0.73, 0.75),
            "la_y": _bk("la_y", 0.43, 0.45), "la_n": _bk("la_n", 0.55, 0.57),
            "sp05_y": _bk("sp05_y", 0.46, 0.48), "sp05_n": _bk("sp05_n", 0.48, 0.50),  # YES(la)+NO(sp05)=0.95 (unsafe!)
            "dc_y": _bk("dc_y", 0.48, 0.50), "dc_n": _bk("dc_n", 0.50, 0.52),          # YES(dc)+YES(la)=0.95 (unsafe!)
        })
        self.assertEqual(
            evaluate_r0_soccer_paired_trees(
                [pair], normal_draw_unsafe_books, now_ts=NOW_TS,
                parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            )["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"],
            [],
        )
        self.assertEqual(
            evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
                [pair], normal_draw_unsafe_books, now_ts=NOW_TS,
                parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            ),
            [],
        )

    def test_02_r0_33_tennis_slimmed_retirement_rule_asymmetry_fail_closed(self) -> None:
        # Exact Polymarket Gamma tennis descriptions (note `moneyline` ALSO mentions `"50-50"` on walkover/cancel!)
        gamma_ml_desc = (
            "If the match is canceled (not played at all), this market will resolve 50-50.\n"
            "If the match begins but is not completed, and one player advances due to the opponent's "
            "retirement, default, or disqualification, this market will resolve to the player who advances.\n"
            "If the match ends in a walkover, this market will resolve to 50-50."
        )
        gamma_hc_desc = (
            "If the match begins but is not completed due to retirement, default, or disqualification, "
            "this market will resolve 50-50, unless the outcome has already been unconditionally determined.\n"
            "If the match is canceled before play begins, this market will resolve 50-50."
        )
        ml_slim = _slim_gamma_market(_mkt("6549332", "W15 Monastir: Bhopal vs Bruscia", ["Bhopal", "Bruscia"], "ty1", "tn1", "moneyline", desc=gamma_ml_desc))
        hc_slim = _slim_gamma_market(_mkt("6550943", "Set Handicap: Bhopal (-1.5) vs Bruscia (+1.5)", ["Bhopal", "Bruscia"], "ty2", "tn2", "tennis_set_handicap", desc=gamma_hc_desc))
        tot_slim = _slim_gamma_market(_mkt("6550949", "Total Sets O/U 2.5", ["Over", "Under"], "ty3", "tn3", "tennis_set_totals", desc=gamma_hc_desc))

        self.assertEqual(ml_slim.get("_retire_rule"), "ADVANCE_WINS")
        self.assertEqual(hc_slim.get("_retire_rule"), "VOID_50_50")
        self.assertNotIn("description", ml_slim)

        books = {
            "ty1": _bk("ty1", 0.51, 0.53), "tn1": _bk("tn1", 0.45, 0.47),
            "ty2": _bk("ty2", 0.56, 0.58), "tn2": _bk("tn2", 0.40, 0.42),  # YES(ML)=0.53 + NO(-1.5)=0.42 = 0.95 (MUST BLOCK!)
            "ty3": _bk("ty3", 0.50, 0.52), "tn3": _bk("tn3", 0.46, 0.48),  # NO(-1.5)=0.42 + NO(O2.5)=0.48 = 0.90 (SAFE!)
        }
        # Only ML + HC -> blocked!
        self.assertEqual(
            evaluate_r0_33_tennis_set_dominance_boxes(
                [{"id": "T_ASYM", "title": "W15 Monastir: Bhopal vs Bruscia", "markets": [ml_slim, hc_slim]}],
                books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            ),
            [],
        )
        # With Total Sets -> emits ONLY the retirement-safe `TENNIS_BO3_SWEEP_DISJOINT_O25`!
        res_safe = evaluate_r0_33_tennis_set_dominance_boxes(
            [{"id": "T_SAFE", "title": "W15 Monastir: Bhopal vs Bruscia", "markets": [ml_slim, hc_slim, tot_slim]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_safe), 1)
        self.assertEqual(res_safe[0]["sub_engine"], "TENNIS_BO3_SWEEP_DISJOINT_O25")

    def test_03_r0_25_esports_post_map1_forfeit_safe_series_parity(self) -> None:
        # `Map 2 Winner` alone + `Total Maps O/U 2.5` MUST NOT fire (`Map 2` resolves 50-50 on inter-map pick/ban forfeit!).
        m1 = _mkt("e_m1", "Map 1 Winner", ["Sentinels", "Fnatic"], "ym1", "nm1", "child_moneyline", closed=True, uma="resolved", outcome_prices=["1.0", "0.0"])
        m2 = _mkt("e_m2", "Map 2 Winner", ["Sentinels", "Fnatic"], "ym2", "nm2", "child_moneyline")
        ov = _mkt("e_ov", "Games Total: O/U 2.5", ["Over", "Under"], "yov", "nov", "totals")
        hc = _mkt("e_hc", "Game Handicap: Sentinels (-1.5)", ["Sentinels", "Fnatic"], "yhc", "nhc", "map_handicap")
        books = {
            "ym2": _bk("ym2", 0.44, 0.46), "nm2": _bk("nm2", 0.44, 0.46),
            "yov": _bk("yov", 0.44, 0.46), "nov": _bk("nov", 0.52, 0.54),
            "yhc": _bk("yhc", 0.46, 0.48), "nhc": _bk("nhc", 0.50, 0.52),
        }
        res_unsafe = evaluate_r0_esports_boxes(
            [{"id": "esp1", "title": "Valorant: Sentinels vs Fnatic (BO3)", "_is_inplay": True, "markets": [m1, m2, ov]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(res_unsafe["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"], [])

        # Series `-1.5` + Series `Over 2.5` fires `POSTM1_SERIES_HC_OVER25_PARITY_B` (`NO(Sentinels -1.5)=0.46 + NO(Over 2.5)=0.48 = 0.94`)
        # and parses live Dota 2 abbreviated `Game Handicap: GL (-1.5) vs Team Nemesis (+1.5)` while rejecting market-level Bo5 (`-2.5` / `3.5`)!
        books.update({
            "yov": _bk("yov", 0.50, 0.52), "nov": _bk("nov", 0.46, 0.48),
            "yhc": _bk("yhc", 0.52, 0.54), "nhc": _bk("nhc", 0.44, 0.46),
        })
        res_safe = evaluate_r0_esports_boxes(
            [{"id": "esp2", "title": "Valorant: Sentinels vs Fnatic (BO3)", "_is_inplay": True, "markets": [m1, m2, ov, hc]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_safe["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"]), 1)
        self.assertEqual(res_safe["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"][0]["sub_engine"], "POSTM1_SERIES_HC_OVER25_PARITY_B")

        # Market-level Bo5 (`O/U 3.5`) MUST veto `is_bo3` even if event title mislabels `(BO3)` (`B5`)!
        ov35 = _mkt("e_ov35", "Games Total: O/U 3.5", ["Over", "Under"], "yov", "nov", "totals")
        self.assertEqual(
            evaluate_r0_esports_boxes(
                [{"id": "esp_bo5_trap", "title": "Valorant: Sentinels vs Fnatic (BO3)", "_is_inplay": True, "markets": [m1, ov, ov35, hc]}],
                books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            )["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"],
            [],
        )

        # Live Dota 2 abbreviated `Game Handicap: GL (-1.5) vs Team Nemesis (+1.5)` with `outcomes=["GamerLegion", "Team Nemesis"]` (`B5`)
        gl_ml = _mkt("d_ml", "Dota 2: GamerLegion vs Team Nemesis (BO3)", ["GamerLegion", "Team Nemesis"], "d_my", "d_mn", "moneyline")
        gl_hc = _mkt("d_hc", "Game Handicap: GL (-1.5) vs Team Nemesis (+1.5)", ["GamerLegion", "Team Nemesis"], "d_hy", "d_hn", "map_handicap")
        d_books = {
            "d_my": _bk("d_my", 0.46, 0.48), "d_mn": _bk("d_mn", 0.52, 0.54),
            "d_hy": _bk("d_hy", 0.52, 0.54), "d_hn": _bk("d_hn", 0.44, 0.46),
        }
        res_dota = evaluate_r0_esports_boxes(
            [{"id": "dota1", "title": "Dota 2: GamerLegion vs Team Nemesis (BO3)", "markets": [gl_ml, gl_hc]}],
            d_books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_dota["R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE"]), 1)

    def test_04_scenario_wall_less_than_crypto_and_wave7_james_kent_trotter_isolation(self) -> None:
        # 1. Live `mkt=7561343`: "Will the price of Bitcoin be less than $46,000 on December 10?"
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "7561343",
                "question": "Will the price of Bitcoin be less than $46,000 on December 10?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "DOWN"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "market_id": "7561343",
                "question": "Will the price of Bitcoin be less than $46,000 on December 10?",
                "side": "NO",
            }),
            ("CRYPTO_BETA", "UP"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will Ethereum be greater than $1,500 on December 10?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "UP"),
        )
        # Challenger `B2`: Negated comparators MUST never self-collide or invert Scenario Wall sign!
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will Bitcoin be no more than $46,000 on December 10?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "DOWN"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will Bitcoin be no less than $46,000 on December 10?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "UP"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will Bitcoin not exceed $100,000 on December 10?",
                "side": "YES",
            }),
            ("CRYPTO_BETA", "UNKNOWN"),
        )

        # 2. Live Kalshi ATP Challenger player `James Kent Trotter` (`KENT` matches `\bK[A-Z]{3}\b` ICAO regex!)
        mf_ten, md_ten = resolve_non_r0_macro_factor_direction({
            "track_id": "T8B_KALSHI_TENNIS_SHARP_ORACLE",
            "live_sleeve": "BARBELL_T8B_KALSHI_TENNIS",
            "event_id": "TEN_991",
            "question": "Set 1 Winner: James Kent Trotter vs Max Purcell",
            "side": "NO",
        })
        self.assertTrue(mf_ten.startswith("SPORTS:TENNIS:"), f"Unexpected factor: {mf_ten}")
        self.assertNotIn("WEATHER", mf_ten)
        self.assertEqual(md_ten, "NO")

        for tid, slv, exp_pfx in (
            ("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", "BARBELL_T8A_KALSHI_ESP_EXT", "SPORTS:"),
            ("T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE", "BARBELL_T8C_KALSHI_SOC_3WAY", "SPORTS:"),
            ("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", "BARBELL_T8D_TENNIS_TREE_RV", "SPORTS:TENNIS:"),
        ):
            mf_w, _ = resolve_non_r0_macro_factor_direction({
                "track_id": tid, "live_sleeve": slv, "event_id": "EV77", "question": "Kent vsLink", "side": "YES",
            })
            self.assertTrue(mf_w.startswith(exp_pfx), f"{tid} -> {mf_w}")

    def test_05_r0_35_player_prop_ladder_unstarvation_zero_extra_http(self) -> None:
        # Kalshi only offers LeBron 24.5; Gamma returns LeBron 19.5 + 24.5 on same game `G1` plus single-rung Curry 29.5.
        kalshi_props = [{"league": "NBA", "player_norm": "lebron james", "stat_type": "PTS", "ou_line": 24.5}]
        gamma_payload = [
            _mkt("301", "LeBron James: Points O/U 19.5", ["Over", "Under"], "p1y", "p1n", "points", events=[{"id": "G1"}]),
            _mkt("302", "LeBron James: Points O/U 24.5", ["Over", "Under"], "p2y", "p2n", "points", events=[{"id": "G1"}]),
            _mkt("303", "Stephen Curry: Points O/U 29.5", ["Over", "Under"], "p3y", "p3n", "points", events=[{"id": "G1"}]),
            _mkt("304", "Nikola Jokic: Points O/U 22.5", ["Over", "Under"], "p4y", "p4n", "points", events=[{"id": "G2"}]),
            _mkt("305", "Nikola Jokic: Points O/U 26.5", ["Over", "Under"], "p5y", "p5n", "points", events=[{"id": "G2"}]),
        ]
        calls: list[str] = []

        def _fake_http(url: str, timeout: float = 9.0):
            calls.append(url)
            return gamma_payload if "sports_market_types=points" in url else []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            out = fetch_gamma_sports_player_prop_markets(NOW_TS, kalshi_props=kalshi_props, max_markets=50)

        self.assertEqual(len(calls), 1)  # Zero extra HTTP calls!
        got_ids = {m["id"] for m in out}
        self.assertEqual(got_ids, {"301", "302", "304", "305"})

    def test_06_t8c_and_r0_18_standalone_3way_soccer_hydration_without_t6a_false_diag(self) -> None:
        # Event A (`paired`, 2d out) has `- More Markets`; Event B (`ml_only`, 8d out) has only 3-way 1X2 ML.
        gs_a = "2026-12-10T18:00:00Z"
        gs_b = "2026-12-16T18:00:00Z"  # 8 days out (> old 5d cap, <= 10d cap!)
        raw_events = [
            {
                "id": "EV_PAIR", "title": "Arsenal FC vs. Everton FC", "startTime": gs_a, "volume24hr": 50000.0,
                "markets": [
                    _mkt("a1", "Will Arsenal FC win?", ["Yes", "No"], "a1y", "a1n", "moneyline", gs=gs_a),
                    _mkt("a2", "Will Arsenal FC vs. Everton FC end in a draw?", ["Yes", "No"], "a2y", "a2n", "moneyline", gs=gs_a),
                    _mkt("a3", "Will Everton FC win?", ["Yes", "No"], "a3y", "a3n", "moneyline", gs=gs_a),
                ],
            },
            {
                "id": "EV_PAIR_MORE", "title": "Arsenal FC vs. Everton FC - More Markets", "startTime": gs_a, "volume24hr": 10000.0,
                "markets": [
                    _mkt("a4", "Arsenal FC vs. Everton FC: O/U 2.5", ["Over", "Under"], "a4y", "a4n", "totals", gs=gs_a),
                ],
            },
            {
                "id": "EV_ML3_ONLY", "title": "Chelsea FC vs. Aston Villa FC", "startTime": gs_b, "volume24hr": 40000.0,
                "markets": [
                    _mkt("b1", "Will Chelsea FC win?", ["Yes", "No"], "b1y", "b1n", "moneyline", gs=gs_b, neg_risk=True),
                    _mkt("b2", "Will Chelsea FC vs. Aston Villa FC end in a draw?", ["Yes", "No"], "b2y", "b2n", "moneyline", gs=gs_b, neg_risk=True),
                    _mkt("b3", "Will Aston Villa FC win?", ["Yes", "No"], "b3y", "b3n", "moneyline", gs=gs_b, neg_risk=True),
                ],
            },
        ]
        with mock.patch.object(bsa, "_http_json", side_effect=lambda url, timeout=10.0: raw_events if "offset=0" in url else []):
            evs = fetch_gamma_soccer_paired_events(NOW_TS, max_pairs=16, max_ml_only=14, horizon_days=10.0)

        self.assertEqual([e["id"] for e in evs], ["EV_PAIR", "EV_ML3_ONLY"])
        self.assertTrue(evs[1].get("_ml_only"))

        # Verify T6A skips `_ml_only` without bumping `missing_3way_books`, while T8C matches `Chelsea vs Aston Villa`!
        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=1000.0)
            arena._cycle_track_diag = {}
            books = {
                "a1y": _bk("a1y", 0.55, 0.57), "a1n": _bk("a1n", 0.43, 0.45),
                "a2y": _bk("a2y", 0.24, 0.26), "a2n": _bk("a2n", 0.74, 0.76),
                "a3y": _bk("a3y", 0.17, 0.19), "a3n": _bk("a3n", 0.81, 0.83),
                "a4y": _bk("a4y", 0.51, 0.53), "a4n": _bk("a4n", 0.47, 0.49),
                # Chelsea underpriced at 0.41 vs Kalshi de-vigged 0.52 -> T8C maker quote posted!
                "b1y": _bk("b1y", 0.40, 0.43), "b1n": _bk("b1n", 0.57, 0.60),
                "b2y": _bk("b2y", 0.24, 0.26), "b2n": _bk("b2n", 0.74, 0.76),
                "b3y": _bk("b3y", 0.23, 0.25), "b3n": _bk("b3n", 0.75, 0.77),
            }
            arena._eval_t6a_soccer_trees(soccer_paired_events=evs, books=books, now_ts=NOW_TS)
            self.assertNotIn("missing_3way_books", arena._cycle_track_diag.get("T6A", {}))

            kw7 = {
                "eu_soccer_3way": [{
                    "series": "KXEPLGAME", "league": "EPL", "event_ticker": "KXEPLGAME-26DEC16CFCAVL",
                    "game_date_ymd": "2026-12-16", "date_ymd": "2026-12-16",
                    "team0": "Chelsea", "team1": "Aston Villa",
                    "t0_ticker": "CFC", "t1_ticker": "AVL", "draw_ticker": "TIE",
                    "p_t0": 0.520, "p_t1": 0.240, "p_draw": 0.240,
                    "hw_t0": 0.008, "hw_t1": 0.008, "hw_draw": 0.008,
                }],
                "eu_soccer_ext": [],
            }
            arena._eval_t8c_kalshi_eu_soccer_ext_and_3way(
                kalshi_wave7_snap=kw7, soccer_paired_events=evs, books=books, now_ts=NOW_TS,
            )
            t8c_quotes = arena.state["tracks"]["T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE"]["resting_quotes"]
            self.assertEqual(len(t8c_quotes), 1)

    def test_07_b2_barrier_no_lock_remains_hard_paused_in_live_config(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        paused = set(((cfg.get("riskless_boxes") or {}).get("paused_riskless_sleeves") or []))
        self.assertIn("B2_BARRIER_NO_LOCK", paused)

    def test_08_challenger_b1_b4_r0_34_awarded_forfeit_and_missing_draw_fail_closed(self) -> None:
        # `B1`: Live Gamma `soccer_team_totals` (`AWARDED_STANDS`) vs `both_teams_to_score` (`DIFFERS_50_50`)
        desc_stands = "If a result is awarded, this market will resolve based on the awarded result, regardless of the score as played."
        desc_5050 = "In any other case, including a result awarded that differs from the score as played, this market will resolve 50-50."
        cs_stands = _slim_gamma_market(_mkt("801", "Will Arsenal FC keep a clean sheet?", ["Yes", "No"], "cs_y", "cs_n", "clean_sheet", desc=desc_stands))
        btts_5050 = _slim_gamma_market(_mkt("802", "Both Teams to Score?", ["Yes", "No"], "bt_y", "bt_n", "both_teams_to_score", desc=desc_5050))
        tt_stands = _slim_gamma_market(_mkt("803", "Chelsea FC Team Total: O/U 0.5", ["Over", "Under"], "ta_y", "ta_n", "soccer_team_totals", desc=desc_stands))
        self.assertEqual(cs_stands.get("_abandon_award_rule"), "AWARDED_STANDS")
        self.assertEqual(btts_5050.get("_abandon_award_rule"), "DIFFERS_50_50")

        books = {
            "cs_y": _bk("cs_y", 0.34, 0.36), "cs_n": _bk("cs_n", 0.46, 0.48),
            "bt_y": _bk("bt_y", 0.52, 0.54), "bt_n": _bk("bt_n", 0.44, 0.46),
            "ta_y": _bk("ta_y", 0.56, 0.58), "ta_n": _bk("ta_n", 0.42, 0.44),
        }
        base_pair = {
            "id": "SOC_B1", "title": "Arsenal FC vs. Chelsea FC",
            "home_team": "Arsenal FC", "away_team": "Chelsea FC", "game_start_ts": NOW_TS + 36000.0,
            "ml_markets": [],
        }
        # Mismatched `cs_stands` vs `btts_5050` -> MUST fail closed (`[]`)!
        self.assertEqual(
            evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
                [{**base_pair, "submarkets": [cs_stands, btts_5050]}],
                books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            ),
            [],
        )
        # Matching `cs_stands` vs `tt_stands` -> allowed!
        res_ok = evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            [{**base_pair, "submarkets": [cs_stands, tt_stands]}],
            books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
        )
        self.assertEqual(len(res_ok), 1)
        self.assertEqual(res_ok[0]["sub_engine"], "SOCCER_CS_VS_OPP_O05_PARITY")

        # `B4`: Missing `ml_draw` (2-way knockout or unhydrated Draw leg) MUST fail closed on `R0_22`!
        ml_h = _mkt("810", "Will Arsenal FC win?", ["Yes", "No"], "hy", "hn", "moneyline")
        ml_a = _mkt("811", "Will Chelsea FC win?", ["Yes", "No"], "ay", "an", "moneyline")
        sp_h = _mkt("812", "Spread: Arsenal FC (-0.5)", ["Arsenal FC", "Chelsea FC"], "sy", "sn", "spreads")
        b4_books = {
            "hy": _bk("hy", 0.52, 0.54), "hn": _bk("hn", 0.44, 0.46),
            "ay": _bk("ay", 0.25, 0.27), "an": _bk("an", 0.73, 0.75),
            "sy": _bk("sy", 0.46, 0.48), "sn": _bk("sn", 0.52, 0.54),  # NO(hy)=0.46 + YES(sy)=0.48 = 0.94, but NO Draw leg!
        }
        self.assertEqual(
            evaluate_r0_soccer_paired_trees(
                [{**base_pair, "ml_markets": [ml_h, ml_a], "submarkets": [sp_h]}],
                b4_books, now_ts=NOW_TS, parse_json_list_fn=_parse_json_list_field, extract_tokens_fn=extract_yes_no_tokens,
            )["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"],
            [],
        )


if __name__ == "__main__":
    unittest.main()
