from __future__ import annotations

import asyncio
import copy
import json
import math
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate, load_autonomy_config  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_machine_gun_engine import (  # noqa: E402
    quantize_negrisk_convert_fok_buy_legs,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    check_per_event_concentration_cap,
    compute_dynamic_riskless_tier_caps,
    compute_ws_precheck_effective_max_bid_px,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    resolve_sll_effective_max_bid_px,
    score_live_candidate_velocity_ev,
)

TOK_A = "1" * 24
TOK_B = "2" * 24
OPP_A = "3" * 24
OPP_B = "4" * 24


class TestPCL137HarvesterD1NR2AndClinchVelocity(unittest.TestCase):
    def _make_d1_harvester_stub(self, *, collat: float = 45.0) -> PolymarketLiveHarvester:
        hv = object.__new__(PolymarketLiveHarvester)
        hv.dry_run = True
        hv._last_known_collateral = collat
        hv.live_bankroll = collat
        hv.reconciled_nav_usd = 134.80
        hv.total_account_equity = 134.80
        hv.active_positions = {}
        hv.pending_entry_intents = {}
        hv._grad_tourn_active_quotes = {}
        hv._prepost_sll_reserved_usd = {}
        hv._d1_async_reserved_usd = 0.0
        hv.risk_config = {"d1_max_box_cost_net": 0.985, "d1_min_depth_mult_gate": 2.25}
        hv._is_v5_unleashed_active = lambda: True
        hv._state_save_lock = PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK
        return hv

    def _make_s1_s2_fixture(
        self,
        *,
        target_budget: float = 12.0,
        max_allowed_budget: float = 20.22,
        rem_evt_usd: float = 20.22,
        px_a_lim: float = 0.52,
        px_b_lim: float = 0.44,
    ) -> tuple[dict, dict]:
        now_ts = time.time()
        cand = {
            "box_id": "D1_BTC_TEST_PCL137",
            "box_type": "DOMINANCE",
            "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "asset": "BTC",
            "leg_a_token_id": TOK_A,
            "leg_b_token_id": TOK_B,
            "leg_a_opp_token_id": OPP_A,
            "leg_b_opp_token_id": OPP_B,
            "leg_a_market_id": "710001",
            "leg_b_market_id": "710002",
            "leg_a_horizon": "15m",
            "leg_b_horizon": "15m",
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 600.0,
        }
        s1 = {
            "candidate_box": cand,
            "box_type": "DOMINANCE",
            "sleeve_src": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "cand_asset": "BTC",
            "tok_a": TOK_A,
            "tok_b": TOK_B,
            "lbl_a": "UP_95000",
            "lbl_b": "DOWN_95500",
            "px_a_lim": px_a_lim,
            "px_b_lim": px_b_lim,
            "sh_req": 12.0,
            "sh_a_gross": 12.0,
            "sh_b_gross": 12.0,
            "cap_net": 0.985,
            "fresh_box_net": round(px_a_lim + px_b_lim, 4),
            "avail_a": 100.0,
            "avail_b": 100.0,
            "fr_a": 0.0,
            "fr_b": 0.0,
            "fe_a": 1.0,
            "fe_b": 1.0,
            "ipc_age_ms": 5.0,
            "is_live_ctf_box": True,
            "now_ts": now_ts,
            "dedupe_k": "DK_PCL137_D1",
            "own_grad": True,
            "zero_fee_box": True,
            "_ft_cert_2l": False,
            "_v3_7d": set(),
            "_zf1_cap": 0.990,
            "_zf_c1_merge_ok": False,
            "_merge_wallet_ok": False,
            "m_a": "710001",
            "m_b": "710002",
        }
        s2 = {
            "_s2_ok": True,
            "s1": s1,
            "target_budget": target_budget,
            "rem_tte_s": 600.0,
            "need_books": True,
            "opp_a": OPP_A,
            "opp_b": OPP_B,
            "need_sep_opp": True,
            "max_allowed_budget": max_allowed_budget,
            "rem_evt_usd": rem_evt_usd,
        }
        return s1, s2

    def test_01_b2_1_stale_ws_opp_book_refreshes_once_while_true_antibox_still_vetoes(self) -> None:
        hv = self._make_d1_harvester_stub(collat=45.0)
        _, s2 = self._make_s1_s2_fixture(target_budget=16.0)

        bk_a = {"asks": [{"price": "0.52", "size": "60"}], "bids": [{"price": "0.50", "size": "60"}]}
        bk_b = {"asks": [{"price": "0.44", "size": "60"}], "bids": [{"price": "0.42", "size": "60"}]}
        # Stale WS complement books from 200ms earlier: 0.52 + 0.55 = 1.07 > 1.015 (false-positive veto without refresh)
        stale_oa = {"bids": [{"price": "0.55", "size": "50"}], "asks": [{"price": "0.57", "size": "50"}]}
        stale_ob = {"bids": [{"price": "0.54", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}

        fresh_rest_books = {
            TOK_A: bk_a,
            TOK_B: bk_b,
            OPP_A: {"bids": [{"price": "0.47", "size": "60"}], "asks": [{"price": "0.49", "size": "60"}]},
            OPP_B: {"bids": [{"price": "0.53", "size": "60"}], "asks": [{"price": "0.55", "size": "60"}]},
        }
        fetch_calls: list[str] = []

        def _mock_get_order_book(tid: str) -> dict:
            fetch_calls.append(tid)
            return fresh_rest_books[tid]

        hv.executor = types.SimpleNamespace(get_order_book=_mock_get_order_book)
        s3_ok = hv._d1_step3_walk_and_call(s2, bk_a, bk_b, stale_oa, stale_ob, 0.0, 0.0, 1.0, time.perf_counter_ns())
        self.assertTrue(s3_ok.get("_s3_ok"), f"Expected stale-WS opp refresh to succeed, got: {s3_ok}")
        self.assertIn(OPP_A, fetch_calls)
        self.assertIn(OPP_B, fetch_calls)

        # Async pre-refresh helper also works cleanly via fetch_l2_book
        hv_async = self._make_d1_harvester_stub(collat=45.0)
        hv_async.executor = types.SimpleNamespace(fetch_l2_book=lambda tid: fresh_rest_books[tid])
        async_map = asyncio.run(hv_async._fetch_fresh_d1_opp_books_async(TOK_A, TOK_B, OPP_A, OPP_B, True))
        self.assertEqual(async_map[OPP_A]["bids"][0]["price"], "0.47")
        self.assertEqual(async_map[OPP_B]["bids"][0]["price"], "0.53")

        # CRITICAL SAFETY: True anti-box polarity inversion (NO(K_low) + YES(K_high) where complements trade at 0.70 + 0.65 = 1.35)
        # MUST still be vetoed even after the fresh REST L2 fetch!
        inverted_rest_books = {
            TOK_A: {"asks": [{"price": "0.32", "size": "60"}], "bids": [{"price": "0.30", "size": "60"}]},
            TOK_B: {"asks": [{"price": "0.36", "size": "60"}], "bids": [{"price": "0.34", "size": "60"}]},
            OPP_A: {"bids": [{"price": "0.70", "size": "60"}], "asks": [{"price": "0.72", "size": "60"}]},
            OPP_B: {"bids": [{"price": "0.65", "size": "60"}], "asks": [{"price": "0.67", "size": "60"}]},
        }
        hv.executor = types.SimpleNamespace(get_market_book=lambda tid: inverted_rest_books[tid])
        _, s2_inv = self._make_s1_s2_fixture(target_budget=16.0, px_a_lim=0.32, px_b_lim=0.36)
        s3_veto = hv._d1_step3_walk_and_call(
            s2_inv,
            inverted_rest_books[TOK_A],
            inverted_rest_books[TOK_B],
            inverted_rest_books[OPP_A],
            inverted_rest_books[OPP_B],
            0.0,
            0.0,
            1.0,
            time.perf_counter_ns(),
        )
        self.assertFalse(s3_veto.get("executed", True))
        self.assertIn("ANTI_BOX_COMPLEMENT_VETO:", str(s3_veto.get("reason")))

    def test_02_b2_2_cheap_wing_leg_below_1usd_min_auto_upsizes_within_r0_free_cash_and_depth_gate(self) -> None:
        # Cheap OTM wing ($0.07 + $0.89 = $0.96 <= 0.990 cap): at base $11.50 budget -> 11 sh -> 11 * $0.07 = $0.77 < $1.00.
        # q_min_1usd = ceil(1.05 / 0.07) = 15 sh, req_b = round(15 * 0.990 * 1.02, 2) = $15.15 <= $20.22 D-007 cap.
        hv = self._make_d1_harvester_stub(collat=45.0)
        hv.executor = types.SimpleNamespace()
        _, s2 = self._make_s1_s2_fixture(
            target_budget=11.50,
            max_allowed_budget=20.22,
            rem_evt_usd=20.22,
            px_a_lim=0.07,
            px_b_lim=0.89,
        )
        bk_a = {"asks": [{"price": "0.07", "size": "45"}], "bids": [{"price": "0.06", "size": "45"}]}
        bk_b = {"asks": [{"price": "0.89", "size": "45"}], "bids": [{"price": "0.88", "size": "45"}]}
        bk_oa = {"bids": [{"price": "0.92", "size": "45"}], "asks": [{"price": "0.94", "size": "45"}]}
        bk_ob = {"bids": [{"price": "0.10", "size": "45"}], "asks": [{"price": "0.12", "size": "45"}]}

        s3_up = hv._d1_step3_walk_and_call(s2, bk_a, bk_b, bk_oa, bk_ob, 0.0, 0.0, 1.0, time.perf_counter_ns())
        self.assertTrue(s3_up.get("_s3_ok"), f"Expected auto-upsize to succeed, got: {s3_up}")
        self.assertGreaterEqual(float(s3_up["sh_req"]), 15.0)

        # Fail-closed when D-007 event cap ($14.00) or R0 free collateral cannot fit req_b ($15.15)
        _, s2_tight_evt = self._make_s1_s2_fixture(
            target_budget=11.50,
            max_allowed_budget=14.00,
            rem_evt_usd=14.00,
            px_a_lim=0.07,
            px_b_lim=0.89,
        )
        s3_evt_blk = hv._d1_step3_walk_and_call(
            s2_tight_evt, bk_a, bk_b, bk_oa, bk_ob, 0.0, 0.0, 1.0, time.perf_counter_ns()
        )
        self.assertFalse(s3_evt_blk.get("executed", True))
        self.assertEqual(s3_evt_blk.get("reason"), "FRESH_BOOK_WALK_REJECT:LEG_BELOW_1USD_MIN")

        # Fail-closed when L2 depth violates d1_min_depth_mult_gate >= 2.25 (e.g. 20 shares < 2.25 * 15 = 33.75 shares)
        bk_a_thin = {"asks": [{"price": "0.07", "size": "20"}], "bids": [{"price": "0.06", "size": "20"}]}
        _, s2_thin = self._make_s1_s2_fixture(
            target_budget=11.50,
            max_allowed_budget=20.22,
            rem_evt_usd=20.22,
            px_a_lim=0.07,
            px_b_lim=0.89,
        )
        s3_thin_blk = hv._d1_step3_walk_and_call(
            s2_thin, bk_a_thin, bk_b, bk_oa, bk_ob, 0.0, 0.0, 1.0, time.perf_counter_ns()
        )
        self.assertFalse(s3_thin_blk.get("executed", True))
        self.assertIn(
            s3_thin_blk.get("reason"),
            {"FRESH_BOOK_WALK_REJECT:MIN_DEPTH_MULT_GATE", "FRESH_BOOK_WALK_REJECT:QUIET_DEPTH_THINNED"},
        )

    def test_03_b3_1_sub150_verified_pure_r0_locks_allow_3_distinct_markets_under_d007_cap(self) -> None:
        # Direct tier helper remains 1 below $150 NAV
        caps = compute_dynamic_riskless_tier_caps(134.80, {"max_concurrent_intents_per_event": 3})
        self.assertEqual(caps["max_concurrent_intents_per_event"], 1)

        now = 1_797_000_000.0
        # Reconciled NAV = 122.80 + 6.0 + 6.0 = 134.80 -> 15% D-007 cap = $20.22 ($8.22 remaining)
        hv = types.SimpleNamespace(
            dry_run=True,
            _last_known_collateral=122.80,
            active_positions={
                "p1": {
                    "trade_id": "p1",
                    "event_id": "evt_ucl_final",
                    "market_id": "mkt_1",
                    "status": "POSITION_CONFIRMED",
                    "remaining_shares": 10.0,
                    "remaining_cost_basis": 6.0,
                    "notional_usd": 6.0,
                },
                "p2": {
                    "trade_id": "p2",
                    "event_id": "evt_ucl_final",
                    "market_id": "mkt_2",
                    "status": "POSITION_CONFIRMED",
                    "remaining_shares": 10.0,
                    "remaining_cost_basis": 6.0,
                    "notional_usd": 6.0,
                },
            },
            pending_entry_intents={},
            _prepost_sll_events={},
        )
        rb_snap = {
            "riskless_boxes": {
                "enable_event_slot_diversification": True,
                "max_concurrent_intents_per_event": 3,
                "max_correlated_oracle_event_nav_pct": 0.15,
                "exempt_sp2_live_total_over_locked_margin_pts": 3.0,
            }
        }
        with mock.patch(
            "src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER",
            types.SimpleNamespace(snapshot=rb_snap),
        ):
            for slv, extra in (
                ("BOND1_UMA_RESOLUTION_CARRY", {"umaResolutionStatus": "proposed"}),
                ("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", {"deterministic_clinch_verified": True}),
                ("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", {"deterministic_clinch_verified": True}),
                ("BOND3_MULTISOURCE_DEAD_SPLIT", {"p_model": 0.9995}),
                ("MKR_REWARD_COMPLETE_SET_SHIELD", {"verified_post_proposal_reward_shield": True}),
                ("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", {"deterministic_clinch_verified": True}),
                ("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", {"deterministic_clinch_verified": True}),
                (
                    "SP2_NBA_ENDGAME_LOCK",
                    {
                        "asset": "NBA",
                        "sport": "NBA",
                        "market_kind": "totals",
                        "clinch_mode": "LIVE_TOTAL_OVER_LOCKED",
                        "score_sum": 225.0,
                        "total_line": 218.5,
                        "leg_a_side": "YES",
                    },
                ),
            ):
                with self.subTest(sleeve=slv):
                    cand = {
                        "market_id": "mkt_3",
                        "event_id": "evt_ucl_final",
                        "box_type": "SINGLE_LEG_LOCK",
                        "sleeve_source": slv,
                        **extra,
                    }
                    ok, rsn, rem_u, _ = check_per_event_concentration_cap(
                        hv, cand, market_ids=["mkt_3"], now_ts=now, enforce_override=True
                    )
                    self.assertTrue(ok, f"{slv} rejected on distinct mkt_3: {rsn}")
                    self.assertAlmostEqual(rem_u, 8.22, places=2)

                    # Duplicate intent on already-occupied mkt_1 must still block
                    ok_dup, rsn_dup, _, _ = check_per_event_concentration_cap(
                        hv, {**cand, "market_id": "mkt_1"}, market_ids=["mkt_1"], now_ts=now, enforce_override=True
                    )
                    self.assertFalse(ok_dup)
                    self.assertEqual(rsn_dup, "MAX_CONCURRENT_PER_EVENT_REACHED")

                    # D-007 15% USD cap ($20.22 total -> $8.22 remaining) strictly blocks a $9.00 request
                    ok_cap, rsn_cap, _, _ = check_per_event_concentration_cap(
                        hv, cand, market_ids=["mkt_3"], now_ts=now, enforce_override=True, min_headroom_usd=9.0
                    )
                    self.assertFalse(ok_cap)
                    self.assertEqual(rsn_cap, "MAX_EVENT_NOTIONAL_CAP_REACHED")

                    # Disputed UMA status immediately revokes the exemption
                    ok_disp, rsn_disp, _, _ = check_per_event_concentration_cap(
                        hv,
                        {**cand, "umaResolutionStatus": "disputed"},
                        market_ids=["mkt_3"],
                        now_ts=now,
                        enforce_override=True,
                    )
                    self.assertFalse(ok_disp)
                    self.assertEqual(rsn_disp, "MAX_CONCURRENT_PER_EVENT_REACHED")

    def test_04_b3_2_09990_ultra_fast_60m_clinch_maker_tier_and_300s_ample_cash_hold(self) -> None:
        # 1. Governance validation & live config parity
        self.assertAlmostEqual(
            DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["bond1_ultra_fast_60m_maker_max_bid_px"], 0.998, places=4
        )
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(
            disk_cfg["riskless_boxes"]["bond1_ultra_fast_60m_maker_max_bid_px"], 0.999, places=4
        )
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope failed: {vio_env}")
        for bad_val in (True, False, float("nan"), float("inf"), 0.94, 0.9995):
            bad_cfg = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            bad_cfg["riskless_boxes"]["bond1_ultra_fast_60m_maker_max_bid_px"] = bad_val
            with self.assertRaises(ValueError):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad_cfg)

        now = time.time()
        rb_live = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
            "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        cand_60m = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "leg_a_token_id": TOK_A,
            "leg_a_tick_size": 0.001,
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "p_model": 1.0,
            "expiry_ts": now + 1800.0,
            "rem_sec": 1800.0,
        }
        # <= 60m postOnly maker unlocks 0.9990 (+20 bps/hr at 30m, >= +10 bps/hr at 60m)
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(cand_60m, rb_live, rem_tte_sec=1800.0, for_taker_sweep=False),
            0.9990,
            places=4,
        )
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_60m, "BOND1_UMA_RESOLUTION_CARRY", rb_live, now),
            0.9990,
            places=4,
        )
        # > 60m (e.g. 5400s = 90m) stays strictly clamped at <= 0.9980
        cand_90m = {**cand_60m, "expiry_ts": now + 5400.0, "rem_sec": 5400.0}
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(cand_90m, rb_live, rem_tte_sec=5400.0, for_taker_sweep=False),
            0.9980,
            places=4,
        )
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_90m, "BOND1_UMA_RESOLUTION_CARRY", rb_live, now),
            0.9980,
            places=4,
        )
        # Taker sweep NEVER unlocks 0.9990
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(cand_60m, rb_live, rem_tte_sec=1800.0, for_taker_sweep=True),
            0.9980,
            places=4,
        )
        # Coarse 0.01 tick override or disputed UMA blocks 0.9990
        ex_c400 = types.SimpleNamespace(_clob_400_tick_until={TOK_A: (0.01, time.monotonic() + 60.0)})
        self.assertLessEqual(
            resolve_sll_effective_max_bid_px(
                cand_60m, rb_live, rem_tte_sec=1800.0, for_taker_sweep=False, executor=ex_c400
            ),
            0.9980,
        )
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(
                {**cand_60m, "umaResolutionStatus": "disputed"}, rb_live, rem_tte_sec=1800.0, for_taker_sweep=False
            ),
            0.9960,
            places=4,
        )

        # Outbid at 0.998 with <=60m TTE steps cleanly to 0.9990 in eval_sll_live_book_poll & eval_sll_fresh_book_and_peg
        bk_998 = {"bids": [{"price": "0.998", "size": "40"}], "asks": [], "tick_size": "0.001"}
        bk_opp = {"bids": [], "asks": [{"price": "0.002", "size": "40"}], "tick_size": "0.001"}
        with mock.patch.object(
            type(GLOBAL_GOVERNANCE_MANAGER),
            "snapshot",
            new_callable=mock.PropertyMock,
            return_value={"riskless_boxes": rb_live},
        ):
            veto_p, _, peg_px, _, _ = eval_sll_fresh_book_and_peg(
                bk_998, bk_opp, dict(cand_60m), 0.998, 0.94, 0.998, 0.02, 15.0, 0.001, True, True, False, False, 0, 350.0
            )
            self.assertIsNone(veto_p)
            self.assertAlmostEqual(peg_px, 0.9990, places=4)

            # Resting at 0.997 and outbid at 0.998 -> jumps strictly ahead to 0.9990
            act_rp, rp_px, _, _ = eval_sll_live_book_poll(
                bk_opp, bk_998, dict(cand_60m), 0.997, 0.94, 0.998, 0.02, 0.001, True, False, 0, 350.0, 45.0, now + 1800.0, None
            )
            self.assertEqual(act_rp, "REPEG")
            self.assertAlmostEqual(float(rp_px or 0.0), 0.9990, places=4)

            # Resting at 0.998 and outbid at 0.999 (size=50 <= $120 join cap) with <=60m TTE -> joins at 0.9990
            bk_999_join = {"bids": [{"price": "0.999", "size": "50"}], "asks": [], "tick_size": "0.001"}
            act_jn, jn_px, _, _ = eval_sll_live_book_poll(
                bk_opp, bk_999_join, dict(cand_60m), 0.998, 0.94, 0.998, 0.02, 0.001, True, False, 0, 350.0, 45.0, now + 1800.0, None
            )
            self.assertEqual(act_jn, "REPEG")
            self.assertAlmostEqual(float(jn_px or 0.0), 0.9990, places=4)

            # 2. Ample-cash (>=35% NAV idle R0 cash) 300s queue hold when resting at $0.9980 (>60m TTE) and outbid at $0.9990
            bk_999 = {"bids": [{"price": "0.999", "size": "50"}], "asks": [], "tick_size": "0.001"}
            t_mono = time.monotonic()
            cand_hold = {**cand_90m, "_ample_idle_cash_hold": True}
            act_120s, _, b_mono, _ = eval_sll_live_book_poll(
                bk_opp,
                bk_999,
                cand_hold,
                0.9980,
                0.94,
                0.9980,
                0.02,
                0.001,
                True,
                False,
                0,
                350.0,
                45.0,
                now + 5400.0,
                t_mono - 120.0,
            )
            self.assertEqual(act_120s, "OK", "Must keep backup FIFO queue at 120s < 300s when ample idle cash holds")
            self.assertIsNotNone(b_mono)

            act_305s, _, _, msg_305 = eval_sll_live_book_poll(
                bk_opp,
                bk_999,
                cand_hold,
                0.9980,
                0.94,
                0.9980,
                0.02,
                0.001,
                True,
                False,
                0,
                350.0,
                45.0,
                now + 5400.0,
                t_mono - 305.0,
            )
            self.assertEqual(act_305s, "BURIED")
            self.assertIn("300s", msg_305)

        # Reward-pool EV bonus also credits BOND1 with daily_pool_usd >= 10, rewards_min_size <= 25
        ev_plain = score_live_candidate_velocity_ev(cand_90m, True, now)
        ev_pool = score_live_candidate_velocity_ev(
            {**cand_90m, "daily_pool_usd": 18.0, "rewards_min_size": 15.0}, True, now
        )
        self.assertGreater(ev_pool, ev_plain)

    def test_05_b4_nr2_fee_bearing_subcent_tick_stepping_and_quarter_lot_quantizer(self) -> None:
        # 1. Live failure case sh=9: fee-bearing V2 sub-cent leg (0.987 on 0.001 tick) + cent leg (0.50 on 0.01 tick)
        # Direct 0.987 at sh=9 rounded gross_sh -> 10.00 (10*0.987/9 = 1.0967), failing tight cap.
        legs_sh9 = [
            {
                "token_id": "nr_t1",
                "px": 0.959,
                "tick_size": 0.001,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
            {
                "token_id": "nr_t2",
                "px": 0.52,
                "tick_size": 0.01,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
        ]
        sh9, out9, wc9, err9 = quantize_negrisk_convert_fok_buy_legs(legs_sh9, 9.0, 1.520)
        self.assertIsNone(err9, f"Expected sh=9 fee-bearing sub-cent quantization to succeed, got: {err9}")
        self.assertIsNotNone(sh9)
        self.assertGreaterEqual(float(sh9 or 0.0), 5.0)
        self.assertLessEqual(float(wc9 or 99.0), 1.520 + 1e-6)
        for lg in out9 or []:
            sc = int(round(float(lg["gross_shares_req"]) * 100.0))
            p4 = int(round(float(lg["px"]) * 10000.0))
            self.assertGreaterEqual(sc, 500)
            self.assertEqual(sc % 25, 0)
            self.assertEqual((sc * p4) % 10000, 0)

        # 1b. Exact 0.987 on 0.001 tick at sh=9 (steps +3 ticks -> 0.990 at gross=9.00 instead of jumping to 10.00!)
        legs_0987_sh9 = [
            {
                "token_id": "nr_0987_1",
                "px": 0.987,
                "tick_size": 0.001,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
            {
                "token_id": "nr_0987_2",
                "px": 0.520,
                "tick_size": 0.01,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
        ]
        sh9b, out9b, wc9b, err9b = quantize_negrisk_convert_fok_buy_legs(legs_0987_sh9, 9.0, 1.540)
        self.assertIsNone(err9b, f"Expected 0.987 sh=9 tick-step quantization to succeed, got: {err9b}")
        self.assertGreaterEqual(float(sh9b or 0.0), 5.0)
        self.assertLessEqual(float(wc9b or 99.0), 1.540 + 1e-6)
        self.assertAlmostEqual(float((out9b or [])[0]["px"]), 0.988, places=4)
        for lg in out9b or []:
            sc = int(round(float(lg["gross_shares_req"]) * 100.0))
            p4 = int(round(float(lg["px"]) * 10000.0))
            self.assertGreaterEqual(sc, 500)
            self.assertEqual(sc % 25, 0)
            self.assertEqual((sc * p4) % 10000, 0)

        # 2. Live failure case sh=14: 0.987 on 0.001 tick (where raw_g=14.0036 jumped to 20.00 gross shares without tick-stepping!)
        legs_sh14 = [
            {
                "token_id": "nr_t3",
                "px": 0.987,
                "tick_size": 0.001,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
            {
                "token_id": "nr_t4",
                "px": 0.920,
                "tick_size": 0.01,
                "order_version": 2,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
            {
                "token_id": "nr_t5",
                "px": 0.040,
                "tick_size": 0.001,
                "order_version": 3,
                "fee_rate": 0.02,
                "fee_exponent": 1.0,
            },
        ]
        sh14, out14, wc14, err14 = quantize_negrisk_convert_fok_buy_legs(legs_sh14, 14.0, 1.985)
        self.assertIsNone(err14, f"Expected sh=14 fee-bearing sub-cent quantization to succeed, got: {err14}")
        self.assertGreaterEqual(float(sh14 or 0.0), 9.75)
        self.assertLessEqual(float(wc14 or 99.0), 1.985 + 1e-6)
        for lg in out14 or []:
            sc = int(round(float(lg["gross_shares_req"]) * 100.0))
            p4 = int(round(float(lg["px"]) * 10000.0))
            self.assertGreaterEqual(sc, 500)
            self.assertEqual(sc % 25, 0)
            self.assertEqual((sc * p4) % 10000, 0)

        # 3. Genuine cap breach still fails closed (zero cap loosening)
        sh_bad, out_bad, _, err_bad = quantize_negrisk_convert_fok_buy_legs(legs_sh14, 14.0, 1.940)
        self.assertIsNone(sh_bad)
        self.assertIsNone(out_bad)
        self.assertIn("NR_CONVERT_PRECISION_QUANTIZATION_UNFEASIBLE", str(err_bad))

    def test_06_pure_lf_and_permission_gate_clean(self) -> None:
        owned = (
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_machine_gun_engine.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "tests/test_pcl137_harvester_d1_nr2_and_clinch_velocity.py",
        )
        for rel in owned:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        gate = PermissionGate(load_autonomy_config(REPO_ROOT / "config" / "paa_autonomy_config.json"))
        ok, violations = gate.inspect_candidate_diff(
            owned, "\n".join(f"+# pcl137 verified {rel}" for rel in owned)
        )
        self.assertTrue(ok, f"PermissionGate diff violations: {violations}")


if __name__ == "__main__":
    unittest.main()
