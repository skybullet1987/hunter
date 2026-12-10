import sys
import time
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
    check_ws_precheck_dust_outbid_impl,
    clear_mkt_sll_cooldown,
    compute_ws_precheck_effective_max_bid_px,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    is_mkt_sll_cooldown_blocked,
    is_verified_sp2_post_buzzer_final,
    parse_outbid_above_cap_px,
    record_mkt_sll_cooldown,
    resolve_sll_effective_max_bid_px,
)


def _sp2_post_final_cand(now: float, **overrides):
    cand = {
        "box_id": "MKR_LOCK1_LIVE_NCAAB_89536",
        "dedupe_key": "SP2_NCAAB_1456774_7689536_MKR",
        "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
        "leg_a_market_id": "7689536",
        "clinch_mode": "POST_BUZZER_FINAL",
        "is_final": True,
        "deterministic_clinch_verified": True,
        "is_zero_fee": False,
        "fee_rate_bps": 500,
        "leg_a_fee_rate": 0.05,
        "hold_to_maturity": True,
        "max_box_cost_net": 0.997,
        "anchor_bid_px": 0.995,
        "min_resting_bid": 0.90,
        "min_maker_edge": 0.0025,
        "maker_rebate_ps": 0.00007,
        "max_opp_bid": 0.026,
        "p_model": 0.999,
        "expiry_ts": now + 590.0,
        "rem_sec": 590.0,
    }
    cand.update(overrides)
    return cand


class TestPcl128R0Sp2AndDustSlotFixes(unittest.TestCase):
    def test_is_verified_sp2_post_buzzer_final_strict_predicate(self):
        now = 1_796_907_000.0
        self.assertTrue(is_verified_sp2_post_buzzer_final(_sp2_post_final_cand(now)))
        for bad in (
            {"is_final": False},
            {"is_final": None},
            {"deterministic_clinch_verified": False},
            {"deterministic_clinch_verified": None},
            {"dispute_risk": True},
            {"umaResolutionStatus": "disputed"},
            {"clinch_mode": "LIVE_SPREAD_ENDGAME_LOCK"},
            {"clinch_mode": "LIVE_TOTAL_OVER_LOCKED"},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY"},
        ):
            with self.subTest(bad=bad):
                self.assertFalse(is_verified_sp2_post_buzzer_final(_sp2_post_final_cand(now, **bad)))

    def test_resolve_sll_max_bid_unlocks_0998_only_for_sp2_post_buzzer_final_maker(self):
        now = 1_796_907_000.0
        rb = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        cand = _sp2_post_final_cand(now)
        cap = resolve_sll_effective_max_bid_px(cand, rb, sleeve_source="SP2_NBA_ENDGAME_LOCK", rem_tte_sec=590.0)
        self.assertAlmostEqual(cap, 0.998, places=4)

        # Taker sweep stays blocked at base_cap or below (never 0.998 for fee-bearing SP2)
        tkr_cap = resolve_sll_effective_max_bid_px(
            cand, rb, sleeve_source="SP2_NBA_ENDGAME_LOCK", rem_tte_sec=590.0, for_taker_sweep=True
        )
        self.assertLessEqual(tkr_cap, 0.996)

        # Pre-FINAL / non-verified / disputed SP2 stay strictly at base_cap=0.996
        for bad in (
            {"is_final": False, "clinch_mode": "LIVE_TOTAL_OVER_LOCKED"},
            {"is_final": None, "deterministic_clinch_verified": None, "clinch_mode": "LIVE_SPREAD_ENDGAME_LOCK"},
            {"deterministic_clinch_verified": False},
            {"dispute_risk": True},
            {"umaResolutionStatus": "disputed"},
            {"umaResolutionStatus": "resolved", "is_final": False},
        ):
            with self.subTest(bad=bad):
                got = resolve_sll_effective_max_bid_px(
                    _sp2_post_final_cand(now, **bad),
                    rb,
                    sleeve_source="SP2_NBA_ENDGAME_LOCK",
                    rem_tte_sec=590.0,
                )
                self.assertAlmostEqual(got, 0.996, places=4)

    def test_sp2_post_buzzer_final_pegs_and_repegs_to_0998_while_prefinal_stays_capped(self):
        now = time.time()
        rb_snap = {
            "riskless_boxes": {
                "bond1_max_resting_bid_px": 0.996,
                "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
                "bond1_fast_clinch_max_lockup_sec": 14400.0,
            }
        }
        cand = _sp2_post_final_cand(now)
        bk_win = {"bids": [{"price": "0.997", "size": "150"}], "asks": [], "tick_size": "0.001"}
        bk_opp = {"bids": [], "asks": [{"price": "0.003", "size": "150"}], "tick_size": "0.001"}
        fake_ggm = types.SimpleNamespace(snapshot=rb_snap)
        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", fake_ggm):
            veto, _, anc_px, sh_int, _ = eval_sll_fresh_book_and_peg(
                bk_win, bk_opp, dict(cand), 0.995, 0.90, 0.997, 0.026, 20.0,
                0.001, True, True, False, False, 0, 350.0,
            )
            self.assertIsNone(veto)
            self.assertAlmostEqual(anc_px, 0.998, places=4)
            self.assertGreaterEqual(sh_int, 20)

            # Outbid at 0.997 (size=150) while resting at 0.996 -> jumps strictly ahead to 0.998
            act_jmp, rp_jmp, _, _ = eval_sll_live_book_poll(
                bk_opp, bk_win, dict(cand), 0.996, 0.90, 0.997, 0.026, 0.001,
                True, False, 0, 350.0, 45.0, now + 590.0, None,
            )
            self.assertEqual(act_jmp, "REPEG")
            self.assertAlmostEqual(rp_jmp, 0.998, places=4)

            # Outbid at 0.998 (size=80 <= $120 join cap) while resting at 0.997 -> joins at 0.998
            bk_win_998 = {"bids": [{"price": "0.998", "size": "80"}], "asks": [], "tick_size": "0.001"}
            bk_opp_002 = {"bids": [], "asks": [{"price": "0.002", "size": "80"}], "tick_size": "0.001"}
            act, rp_px, _, _ = eval_sll_live_book_poll(
                bk_opp_002, bk_win_998, dict(cand), 0.997, 0.90, 0.997, 0.026, 0.001,
                True, False, 0, 350.0, 45.0, now + 590.0, None,
            )
            self.assertEqual(act, "REPEG")
            self.assertAlmostEqual(rp_px, 0.998, places=4)

            # Pre-FINAL LIVE_TOTAL_OVER_LOCKED capped at 0.994 is still vetoed by a 0.995 bid
            over_cand = _sp2_post_final_cand(
                now,
                clinch_mode="LIVE_TOTAL_OVER_LOCKED",
                is_final=False,
                deterministic_clinch_verified=None,
                max_box_cost_net=0.994,
                min_maker_edge=0.005,
                p_model=0.999,
            )
            bk_995 = {"bids": [{"price": "0.995", "size": "100"}], "asks": [], "tick_size": "0.001"}
            veto_o, _, _, _, _ = eval_sll_fresh_book_and_peg(
                bk_995, bk_opp, over_cand, 0.993, 0.90, 0.994, 0.026, 20.0,
                0.001, True, True, False, False, 0, 350.0,
            )
            self.assertIsNotNone(veto_o)
            self.assertTrue(str(veto_o).startswith("BOND1_OUTBID_ABOVE_CAP:"))

    def test_ws_precheck_eliminates_09965_clamp_for_post_final_and_keeps_prefinal_intact(self):
        now = 1_796_907_000.0
        rb = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        pf_cand = _sp2_post_final_cand(now, leg_a_market_id="7336567")
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(pf_cand, "SP2_NBA_ENDGAME_LOCK", rb, now),
            0.998,
            places=4,
        )
        # Even without bond1_postonly_maker_fast_clinch_max_bid_px, normalized cap is 0.997 (not 0.9965)
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(pf_cand, "SP2_NBA_ENDGAME_LOCK", {}, now),
            0.997,
            places=4,
        )
        # Pre-FINAL spread (0.990) and live total over (0.994) remain strictly intact
        spread_cand = _sp2_post_final_cand(
            now,
            clinch_mode="LIVE_SPREAD_ENDGAME_LOCK",
            is_final=None,
            deterministic_clinch_verified=None,
            max_box_cost_net=0.990,
            p_model=0.995,
            min_maker_edge=0.005,
        )
        over_cand = _sp2_post_final_cand(
            now,
            clinch_mode="LIVE_TOTAL_OVER_LOCKED",
            is_final=False,
            deterministic_clinch_verified=None,
            max_box_cost_net=0.994,
            p_model=0.999,
            min_maker_edge=0.005,
        )
        self.assertAlmostEqual(compute_ws_precheck_effective_max_bid_px(spread_cand, "SP2_NBA_ENDGAME_LOCK", rb, now), 0.990, places=4)
        self.assertAlmostEqual(compute_ws_precheck_effective_max_bid_px(over_cand, "SP2_NBA_ENDGAME_LOCK", rb, now), 0.994, places=4)

        # Fee-bearing clinched BOND1 maker parity unlocks 0.998 when configured
        b1_cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "leg_a_market_id": "7336567",
            "max_box_cost_net": 0.996,
            "deterministic_clinch_verified": True,
            "fee_rate_bps": 500,
            "expiry_ts": now + 600.0,
        }
        self.assertAlmostEqual(compute_ws_precheck_effective_max_bid_px(b1_cand, "BOND1_UMA_RESOLUTION_CARRY", rb, now), 0.998, places=4)

        # Competing 0.997 and 0.998 bids do NOT reject verified POST_BUZZER_FINAL SP2
        hv = types.SimpleNamespace(
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {"bids": [{"price": "0.998", "size": "120"}]},
            )
        )
        retry_cd = {}
        self.assertIsNone(
            check_ws_precheck_dust_outbid_impl(hv, dict(pf_cand), "tok_a", "SP2_NBA_ENDGAME_LOCK", "DK_PF", retry_cd, rb, now)
        )
        self.assertEqual(retry_cd, {})

    def test_mkt_sll_cooldown_cap_aware_and_backward_compatible(self):
        now = 1_796_907_000.0
        retry_cd = {}
        hv = types.SimpleNamespace(
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {"bids": [{"price": "0.995", "size": "100"}]},
            )
        )
        pre_sp2 = _sp2_post_final_cand(
            now,
            leg_a_market_id="7336567",
            clinch_mode="LIVE_SPREAD_ENDGAME_LOCK",
            is_final=None,
            deterministic_clinch_verified=None,
            max_box_cost_net=0.990,
            p_model=0.995,
            min_maker_edge=0.005,
        )
        rej = check_ws_precheck_dust_outbid_impl(hv, pre_sp2, "tok_a", "SP2_NBA_ENDGAME_LOCK", "SP2_PRE", retry_cd, {}, now)
        self.assertIsNotNone(rej)
        self.assertIsInstance(retry_cd["MKT_SLL_CD:7336567"], float)
        self.assertAlmostEqual(retry_cd["MKT_SLL_CD:7336567"] - now, 300.0, places=2)

        # Same or lower cap stays blocked; higher cap (0.998 BOND1 / post-FINAL SP2) is NOT blocked
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 10.0, candidate_cap_px=0.990))
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 10.0, candidate_cap_px=0.973))
        self.assertFalse(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 10.0, candidate_cap_px=0.998))

        # Higher-cap rejection (90s TTL) blocks 0.998 until +90s while keeping 0.990 blocked until +300s
        record_mkt_sll_cooldown(hv, retry_cd, "MKT_SLL_CD:7336567", now + 90.0, cap_px=0.998, now_ts=now)
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 50.0, candidate_cap_px=0.998))
        self.assertFalse(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 100.0, candidate_cap_px=0.998))
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 100.0, candidate_cap_px=0.990))

        # Legacy bare float written directly blocks all caps unconditionally without TypeError
        retry_cd["MKT_SLL_CD:9999999"] = now + 200.0
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:9999999", now + 10.0, candidate_cap_px=0.998))
        # Direct overwrite of an existing cap-scoped key reverts to unconditional
        retry_cd["MKT_SLL_CD:7336567"] = now + 450.0
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:7336567", now + 10.0, candidate_cap_px=0.998))
        # Defensive tuple entry support
        retry_cd["MKT_SLL_CD:8888888"] = (now + 200.0, 0.9965)
        self.assertTrue(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:8888888", now + 10.0, candidate_cap_px=0.9965))
        self.assertFalse(is_mkt_sll_cooldown_blocked(hv, retry_cd, "MKT_SLL_CD:8888888", now + 10.0, candidate_cap_px=0.998))

        clear_mkt_sll_cooldown(hv, retry_cd, "MKT_SLL_CD:7336567")
        self.assertNotIn("MKT_SLL_CD:7336567", retry_cd)
        self.assertAlmostEqual(parse_outbid_above_cap_px("BOND1_OUTBID_ABOVE_CAP:0.9970>0.9965"), 0.9965, places=4)
        self.assertIsNone(parse_outbid_above_cap_px("BOND1_QUEUE_TOO_DEEP:500.0>350.0", fallback_cap=0.996))

    def test_per_event_slot_count_skips_confirmed_dust_stub_but_retains_notional(self):
        now = 1_796_907_000.0
        cand = {
            "event_id": "evt_btc_dec11",
            "market_id": "mkt_new",
            "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
            "box_type": "GRADUATED_TOURNAMENT",
        }
        rb_snap = {
            "riskless_boxes": {
                "enable_event_slot_diversification": True,
                "max_concurrent_intents_per_event": 3,
                "max_correlated_oracle_event_nav_pct": 0.15,
            }
        }
        fake_ggm = types.SimpleNamespace(snapshot=rb_snap)

        def _mk_hv(act_pos, pend_int=None):
            return types.SimpleNamespace(
                dry_run=True,
                _last_known_collateral=120.0,  # NAV < 150 -> max_per_evt = 1
                active_positions=act_pos,
                pending_entry_intents=pend_int or {},
                _prepost_event_reservations={},
            )

        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", fake_ggm):
            # 1. Confirmed unsellable dust stub (1.5 sh, $1.20 cost) does NOT consume the slot,
            #    but its $1.20 notional IS still deducted from the 15% D-007 event dollar cap.
            hv_dust = _mk_hv({
                "p_dust": {
                    "trade_id": "p_dust",
                    "event_id": "evt_btc_dec11",
                    "market_id": "mkt_dust",
                    "status": "POSITION_CONFIRMED",
                    "remaining_shares": 1.5,
                    "remaining_cost_basis": 1.20,
                    "notional_usd": 1.20,
                }
            })
            ok, reason, rem_usd, evt_key = check_per_event_concentration_cap(
                hv_dust, cand, market_ids=["mkt_new"], now_ts=now, enforce_override=True
            )
            self.assertTrue(ok, msg=f"Expected dust stub skipped from slot count, got {reason}")
            self.assertEqual(evt_key, "EVT:evt_btc_dec11")
            expected_cap = round((120.0 + 1.20) * 0.15, 4)
            self.assertAlmostEqual(rem_usd, round(expected_cap - 1.20, 4), places=2)

            # 2. Fail-closed cases that MUST still consume the slot
            must_block = {
                "pending_settlement_status": {
                    "status": "MATCHED_PENDING_SETTLEMENT",
                    "remaining_shares": 1.5,
                    "remaining_cost_basis": 1.20,
                    "notional_usd": 1.20,
                },
                "pending_settlement_flag": {
                    "status": "POSITION_CONFIRMED",
                    "pending_settlement": True,
                    "remaining_shares": 1.5,
                    "remaining_cost_basis": 1.20,
                    "notional_usd": 1.20,
                },
                "sellable_5_shares": {
                    "status": "POSITION_CONFIRMED",
                    "remaining_shares": 5.0,
                    "remaining_cost_basis": 1.50,
                    "notional_usd": 1.50,
                },
                "cost_above_250": {
                    "status": "POSITION_CONFIRMED",
                    "remaining_shares": 4.0,
                    "remaining_cost_basis": 2.60,
                    "notional_usd": 2.60,
                },
                "disputed_dust": {
                    "status": "POSITION_CONFIRMED",
                    "umaResolutionStatus": "disputed",
                    "remaining_shares": 1.5,
                    "remaining_cost_basis": 1.20,
                    "notional_usd": 1.20,
                },
                "missing_shares_field": {
                    "status": "POSITION_CONFIRMED",
                    "notional_usd": 1.20,
                },
            }
            for label, fields in must_block.items():
                with self.subTest(case=label):
                    rec = {"trade_id": f"p_{label}", "event_id": "evt_btc_dec11", "market_id": "mkt_old", **fields}
                    ok_b, rsn_b, _, _ = check_per_event_concentration_cap(
                        _mk_hv({rec["trade_id"]: rec}), cand, market_ids=["mkt_new"], now_ts=now, enforce_override=True
                    )
                    self.assertFalse(ok_b, msg=f"{label} should block slot")
                    self.assertEqual(rsn_b, "MAX_CONCURRENT_PER_EVENT_REACHED")

            # 3. Pending intent with tiny notional still consumes slot
            hv_pend = _mk_hv({}, pend_int={
                "ik_1": {
                    "event_id": "evt_btc_dec11",
                    "market_id": "mkt_pend",
                    "remaining_shares": 1.5,
                    "notional_usd": 1.20,
                }
            })
            ok_p, rsn_p, _, _ = check_per_event_concentration_cap(
                hv_pend, cand, market_ids=["mkt_new"], now_ts=now, enforce_override=True
            )
            self.assertFalse(ok_p)
            self.assertEqual(rsn_p, "MAX_CONCURRENT_PER_EVENT_REACHED")


if __name__ == "__main__":
    unittest.main()
