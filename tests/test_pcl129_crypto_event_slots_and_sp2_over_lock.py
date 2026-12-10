import math
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_per_event_concentration_cap,
    compute_dynamic_riskless_tier_caps,
    compute_r1_scenario_wall_clip_cap_usd,
    compute_ws_precheck_effective_max_bid_px,
    is_verified_sp2_post_buzzer_final,
    resolve_sll_effective_max_bid_px,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    _is_non_r0_scenario_wall_sleeve,
    _is_verified_live_total_over_locked_r0,
    compute_pretrade_scenario_wall_headroom_usd,
    evaluate_pretrade_correlated_scenario_wall,
    extract_sp2_live_total_over_meta,
)
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveNbaGameState,
    LiveSportGameState,
    evaluate_multisport_endgame_locks,
    evaluate_nba_endgame_locks,
)


def _over_lock_rec(**overrides):
    rec = {
        "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
        "asset": "NCAAB",
        "sport": "NCAAB",
        "sport_tag": "NCAAB",
        "market_kind": "totals",
        "clinch_mode": "LIVE_TOTAL_OVER_LOCKED",
        "score_sum": 148.0,
        "total_line": 144.5,
        "leg_a_side": "YES",
        "is_final": False,
        "max_box_cost_net": 0.994,
        "min_maker_edge": 0.005,
        "p_model": 0.999,
        "fee_rate_bps": 500,
    }
    rec.update(overrides)
    return rec


class TestPcl129CryptoEventSlotsAndSp2OverLock(unittest.TestCase):
    def test_dynamic_tier_caps_below_150_remains_1(self):
        caps = compute_dynamic_riskless_tier_caps(
            140.0,
            {"graduated_crypto_max_concurrent_intents_per_event": 3, "max_concurrent_intents_per_event": 3},
        )
        self.assertEqual(caps["max_concurrent_intents_per_event"], 1)

    def test_crypto_graduated_event_slot_override_scoped_strictly(self):
        now = 1_796_907_000.0
        base_pos = {
            "p1": {
                "trade_id": "p1",
                "event_id": "evt_btc_dec11",
                "market_id": "mkt_1",
                "status": "POSITION_CONFIRMED",
                "remaining_shares": 10.0,
                "remaining_cost_basis": 6.0,
                "notional_usd": 6.0,
            },
            "p2": {
                "trade_id": "p2",
                "event_id": "evt_btc_dec11",
                "market_id": "mkt_2",
                "status": "POSITION_CONFIRMED",
                "remaining_shares": 10.0,
                "remaining_cost_basis": 6.0,
                "notional_usd": 6.0,
            },
        }
        hv = types.SimpleNamespace(
            dry_run=True,
            _last_known_collateral=128.0,  # reconciled NAV = 140.0 < 150 -> default max_slots=1, D-007 15% cap = $21.00
            active_positions=base_pos,
            pending_entry_intents={},
            _prepost_event_reservations={},
        )

        # Disabled (0): crypto T4C blocked at 1 slot
        rb_off = {
            "riskless_boxes": {
                "enable_event_slot_diversification": True,
                "max_concurrent_intents_per_event": 3,
                "max_correlated_oracle_event_nav_pct": 0.15,
                "graduated_crypto_max_concurrent_intents_per_event": 0,
            }
        }
        cand_t4c = {
            "market_id": "mkt_3",
            "event_id": "evt_btc_dec11",
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
        }
        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", types.SimpleNamespace(snapshot=rb_off)):
            ok_off, rsn_off, _, _ = check_per_event_concentration_cap(hv, cand_t4c, market_ids=["mkt_3"], now_ts=now, enforce_override=True)
            self.assertFalse(ok_off)
            self.assertEqual(rsn_off, "MAX_CONCURRENT_PER_EVENT_REACHED")

        # Enabled (3): all canonical crypto barbell sleeves get 3 slots (2 occupied -> 3rd allowed), D-007 15% cap preserved
        rb_on = {
            "riskless_boxes": {
                "enable_event_slot_diversification": True,
                "max_concurrent_intents_per_event": 3,
                "max_correlated_oracle_event_nav_pct": 0.15,
                "graduated_crypto_max_concurrent_intents_per_event": 3,
            }
        }
        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", types.SimpleNamespace(snapshot=rb_on)):
            for slv in (
                "BARBELL_T2C_DERIBIT_IV",
                "BARBELL_T4C_DERIBIT_SKEW",
                "BARBELL_T5G_BARRIER_REFL",
                "BARBELL_T9K_MULTI_SMILE_RV",
                "BARBELL_T4A_RANGE_PARITY",
                "BARBELL_T4B_CONVEXITY_RV",
            ):
                with self.subTest(sleeve=slv):
                    ok_c, rsn_c, rem_c, _ = check_per_event_concentration_cap(
                        hv,
                        {"market_id": "mkt_3", "event_id": "evt_btc_dec11", "box_type": "SINGLE_LEG_LOCK", "sleeve_source": slv},
                        market_ids=["mkt_3"],
                        now_ts=now,
                        enforce_override=True,
                    )
                    self.assertTrue(ok_c, msg=f"{slv} rejected: {rsn_c}")
                    self.assertAlmostEqual(rem_c, 9.0, places=2)  # 140 * 0.15 - 12.0

            # D-007 15% USD cap ($21.00) still blocks when requesting $10 with only $9 headroom
            ok_usd, rsn_usd, _, _ = check_per_event_concentration_cap(
                hv, cand_t4c, market_ids=["mkt_3"], now_ts=now, enforce_override=True, min_headroom_usd=10.0
            )
            self.assertFalse(ok_usd)
            self.assertIn("NOTIONAL", rsn_usd)

            # Non-crypto sleeves remain strictly at 1 slot
            for slv in (
                "BOND1_UMA_RESOLUTION_CARRY",
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "BARBELL_T3E_METAR_LOCK",
                "BARBELL_T4G_ESPORTS_BO3",
                "BARBELL_T8D_TENNIS_TREE_RV",
                "BARBELL_T2E_EQUITY_IV",
            ):
                with self.subTest(non_crypto=slv):
                    ok_n, rsn_n, _, _ = check_per_event_concentration_cap(
                        hv,
                        {"market_id": "mkt_3", "event_id": "evt_btc_dec11", "box_type": "SINGLE_LEG_LOCK", "sleeve_source": slv},
                        market_ids=["mkt_3"],
                        now_ts=now,
                        enforce_override=True,
                    )
                    self.assertFalse(ok_n)
                    self.assertEqual(rsn_n, "MAX_CONCURRENT_PER_EVENT_REACHED")

            # Crypto sleeve carrying weather/sports/macro metadata stays blocked at 1 slot
            for extra in (
                {"asset": "NBA"},
                {"sport": "SOCCER"},
                {"macro_factor": "RATES"},
                {"question": "Will the highest temperature in Miami exceed 80F?"},
                {"question": "Lakers vs. Celtics Over/Under 220.5"},
            ):
                with self.subTest(non_crypto_meta=extra):
                    ok_m, rsn_m, _, _ = check_per_event_concentration_cap(
                        hv, {**cand_t4c, **extra}, market_ids=["mkt_3"], now_ts=now, enforce_override=True
                    )
                    self.assertFalse(ok_m)
                    self.assertEqual(rsn_m, "MAX_CONCURRENT_PER_EVENT_REACHED")

    def test_verified_live_total_over_locked_predicate_fail_closed(self):
        self.assertTrue(_is_verified_live_total_over_locked_r0(_over_lock_rec(score_sum=147.5, total_line=144.5), min_margin_pts=3.0))
        self.assertTrue(_is_verified_live_total_over_locked_r0(_over_lock_rec(sport="NBA", asset="NBA", leg_a_side="OVER"), min_margin_pts=3.0))
        self.assertTrue(_is_verified_live_total_over_locked_r0(_over_lock_rec(sport="NCAAW", asset="NCAAW"), min_margin_pts=3.0))

        # Disabled / invalid min_margin_pts
        for bad_m in (0.0, -1.0, False, True, math.nan, math.inf):
            self.assertFalse(_is_verified_live_total_over_locked_r0(_over_lock_rec(), min_margin_pts=bad_m))

        # Boundary below margin, wrong modes, non-basketball sports, missing/bool/bad scores, wrong side, disputed
        for bad in (
            {"score_sum": 147.0, "total_line": 144.5},  # 2.5 < 3.0
            {"clinch_mode": "LIVE_SPREAD_ENDGAME_LOCK"},
            {"clinch_mode": "LIVE_TOTAL_UNDER_LOCKED"},
            {"sleeve_source": "B2_BARRIER_NO_LOCK"},
            {"sport": "SOCCER", "sport_tag": "SOCCER", "asset": "SOCCER"},
            {"sport": "NHL", "sport_tag": "NHL", "asset": "NHL"},
            {"sport": "NFL", "sport_tag": "NFL", "asset": "NFL"},
            {"sport": "MLB", "sport_tag": "MLB", "asset": "MLB"},
            {"sport": "", "sport_tag": "", "asset": ""},
            {"sport": "NBA", "asset": "SOCCER"},  # conflicting tags
            {"market_kind": "spreads"},
            {"score_sum": None},
            {"total_line": None},
            {"score_sum": True},
            {"total_line": False},
            {"total_line": 0.0},
            {"score_sum": math.nan},
            {"leg_a_side": "NO"},
            {"leg_a_side": "UNDER"},
            {"dispute_risk": True},
            {"umaResolutionStatus": "disputed"},
        ):
            with self.subTest(bad=bad):
                self.assertFalse(_is_verified_live_total_over_locked_r0(_over_lock_rec(**bad), min_margin_pts=3.0))

    def test_scenario_wall_exempts_over_lock_only_when_configured_and_never_unlocks_0998(self):
        now = 1_796_907_000.0
        over_cand = _over_lock_rec(expiry_ts=now + 600.0, rem_sec=600.0)
        # Never leaks into post-FINAL 0.998 maker cap
        rb_cap = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
            "exempt_sp2_live_total_over_locked_margin_pts": 3.0,
        }
        self.assertFalse(is_verified_sp2_post_buzzer_final(over_cand))
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(over_cand, rb_cap, sleeve_source="SP2_NBA_ENDGAME_LOCK", rem_tte_sec=600.0),
            0.996,
            places=4,
        )
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(over_cand, "SP2_NBA_ENDGAME_LOCK", rb_cap, now),
            0.994,
            places=4,
        )

        # Portfolio already saturated above 85% non-R0 cap ($136 / $135.92)
        hv = types.SimpleNamespace(
            reconciled_nav_usd=159.91,
            active_positions={
                "gt1": {"sleeve_source": "BARBELL_T4C_DERIBIT_SKEW", "notional_usd": 136.0, "macro_factor": "CRYPTO_BETA", "macro_direction": "UP"},
                "ov_open": {**over_cand, "notional_usd": 10.0, "target_token": "YES"},
            },
            pending_entry_intents={},
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        rb_off = {"non_r0_max_total_open_exposure_nav_pct": 0.85, "exempt_sp2_live_total_over_locked_margin_pts": 0.0}
        rb_on = {"non_r0_max_total_open_exposure_nav_pct": 0.85, "exempt_sp2_live_total_over_locked_margin_pts": 3.0}

        self.assertTrue(_is_non_r0_scenario_wall_sleeve("SP2_NBA_ENDGAME_LOCK", over_cand))
        self.assertTrue(_is_non_r0_scenario_wall_sleeve("SP2_NBA_ENDGAME_LOCK", over_cand, rb_cfg=rb_off))
        self.assertFalse(_is_non_r0_scenario_wall_sleeve("SP2_NBA_ENDGAME_LOCK", over_cand, rb_cfg=rb_on))

        veto_off = evaluate_pretrade_correlated_scenario_wall(hv, rb_off, sleeve="SP2_NBA_ENDGAME_LOCK", candidate_box=over_cand, candidate_notional_usd=8.0, now_ts=now)
        self.assertIsNotNone(veto_off)
        self.assertTrue(veto_off.startswith("SCENARIO_WALL_TOTAL_NON_R0_CAP:"))

        veto_on = evaluate_pretrade_correlated_scenario_wall(hv, rb_on, sleeve="SP2_NBA_ENDGAME_LOCK", candidate_box=over_cand, candidate_notional_usd=8.0, now_ts=now)
        self.assertIsNone(veto_on)
        self.assertIsNone(compute_pretrade_scenario_wall_headroom_usd(hv, rb_on, sleeve="SP2_NBA_ENDGAME_LOCK", candidate_box=over_cand, now_ts=now))
        self.assertIsNone(compute_r1_scenario_wall_clip_cap_usd(hv, "SP2_NBA_ENDGAME_LOCK", 159.91, rb_on, candidate_box=over_cand, now_ts=now))

        # Open exempt over-lock does NOT consume non-R0 headroom for a subsequent spread endgame trade
        hv_room = types.SimpleNamespace(
            reconciled_nav_usd=100.0,
            active_positions={
                "ov_open": {**over_cand, "notional_usd": 12.0, "target_token": "YES"},
            },
            pending_entry_intents={},
            _prepost_r1_reserved_usd={"pp_ov": 10.0},
            _prepost_r1_sleeves={"pp_ov": "SP2_NBA_ENDGAME_LOCK"},
            _prepost_r1_meta={"pp_ov": {"direction": "YES", "asset": "NCAAB", **extract_sp2_live_total_over_meta(over_cand)}},
        )
        spread_cand = _over_lock_rec(clinch_mode="LIVE_SPREAD_ENDGAME_LOCK", market_kind="spreads")
        cap_sp = compute_r1_scenario_wall_clip_cap_usd(hv_room, "SP2_NBA_ENDGAME_LOCK", 100.0, rb_on, candidate_box=spread_cand, now_ts=now)
        self.assertAlmostEqual(cap_sp, 85.0, places=2)

    def test_uma_nba_endgame_engine_emits_score_sum_and_total_line_without_deterministic_flag(self):
        now = 1_796_907_000.0
        # Multi-sport NCAAB totals emitter
        game = LiveSportGameState(
            sport="NCAAB",
            event_id="espn_1",
            home_team="Xavier Musketeers",
            away_team="Purdue Fort Wayne Mastodons",
            home_abbr="XAV",
            away_abbr="PFW",
            home_aliases=("xavier", "xavier musketeers", "musketeers"),
            away_aliases=("purdue fort wayne", "purdue fort wayne mastodons", "mastodons"),
            home_score=90,
            away_score=58,
            period=2,
            clock_sec=200.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=now,
            start_ts=now - 3600.0,
            status_name="STATUS_IN_PROGRESS",
        )
        mkt = {
            "id": "7689988",
            "conditionId": "0xabc",
            "sportsMarketType": "totals",
            "line": 144.5,
            "slug": "cbb-pfw-xav-2026-12-10-total-144pt5",
            "question": "Xavier Musketeers vs. Purdue Fort Wayne Mastodons: O/U 144.5",
            "outcomes": '["Over", "Under"]',
            "clobTokenIds": '["1111111111", "2222222222"]',
            "endDate": "2026-12-10T23:00:00Z",
            "active": True,
            "closed": False,
        }
        cands = evaluate_multisport_endgame_locks(
            [mkt],
            {"NCAAB": [game]},
            allowed_sports=("NCAAB",),
            now_ts=now,
            min_p_lock=0.99,
            include_spreads_totals=True,
        )
        self.assertEqual(len(cands), 1)
        c0 = cands[0]
        self.assertEqual(c0["mode"], "LIVE_TOTAL_OVER_LOCKED")
        self.assertFalse(c0["is_final"])
        self.assertNotIn("deterministic_clinch_verified", c0)
        self.assertAlmostEqual(c0["score_sum"], 148.0, places=4)
        self.assertAlmostEqual(c0["total_line"], 144.5, places=4)

        # NBA live total over emitter
        lg = types.SimpleNamespace(relation="OVER", threshold=215.5)
        spec = types.SimpleNamespace(team_a="LAL", team_b="BOS", total_legs=[lg], margin_legs=[])
        nba_game = LiveNbaGameState(
            game_id="espn_nba",
            start_ts=now - 5400.0,
            state="in",
            completed=False,
            period=4,
            clock_sec=90.0,
            home_name="Los Angeles Lakers",
            home_abbr="LAL",
            home_score=115,
            away_name="Boston Celtics",
            away_abbr="BOS",
            away_score=105,
        )
        locks = evaluate_nba_endgame_locks(spec, nba_game, 115, 105)
        ov_locks = [x for x in locks if x.get("mode") == "LIVE_TOTAL_OVER_LOCKED"]
        self.assertEqual(len(ov_locks), 1)
        self.assertAlmostEqual(ov_locks[0]["score_sum"], 220.0, places=4)
        self.assertAlmostEqual(ov_locks[0]["total_line"], 215.5, places=4)

        # extract_sp2_live_total_over_meta drops bools/non-finite and preserves finite numeric fields
        meta = extract_sp2_live_total_over_meta({"mode": "live_total_over_locked", "sport_tag": "ncaab", "market_kind": "TOTALS", "score_sum": 148, "total_line": 144.5})
        self.assertEqual(meta, {"clinch_mode": "LIVE_TOTAL_OVER_LOCKED", "sport": "NCAAB", "market_kind": "totals", "score_sum": 148.0, "total_line": 144.5})
        bad_meta = extract_sp2_live_total_over_meta({"score_sum": True, "total_line": math.nan})
        self.assertNotIn("score_sum", bad_meta)
        self.assertNotIn("total_line", bad_meta)


if __name__ == "__main__":
    unittest.main()
