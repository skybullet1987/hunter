from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.accountant import PAAAccountant  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    GLOBAL_GOVERNANCE_MANAGER,
)
from src.polymarket_research.polymarket_live_harvester import (  # noqa: E402
    PolymarketLiveHarvester,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    _hv__finish_negrisk_convert_arb,
    _stamp_verified_post_clinch_sll_fields,
    check_per_event_concentration_cap,
    emit_negrisk_convert_cand_impl,
    eval_sll_fresh_book_and_peg,
    evaluate_clinched_ws_book_snipe_impl,
    evaluate_sll_idle_cash_parking_envelope,
    lookup_market_clob_rewards_daily_rate,
    maybe_preempt_idle_carry_for_priority_r1,
    maybe_preempt_intra_event_buried_sll_maker,
    preempt_idle_cash_parking_for_bucket2_sync,
    preempt_makers_for_instant_taker_arb,
    register_clinched_ws_watch_cand_impl,
    resolve_sll_effective_join_queue_cap_usd,
    resolve_sll_effective_max_bid_px,
    score_live_candidate_velocity_ev,
    select_sll_velocity_preempt_target,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    check_d001_disputed_kmia_guard,
    check_multileg_3plus_nav_and_certification_gate,
    check_strict_pure_riskless_candidate_gate,
    evaluate_d1_and_r0_box_graduation_gate,
    is_verified_3leg_nr2_pure_cash_convert,
    is_verified_same_condition_disputed_c1_instant_merge,
)

TOK_YES = "1" * 24
TOK_NO = "2" * 24
TOK_SIB = "3" * 24
TOK_OPP = "4" * 24
TOK_NR_0 = "5" * 24
TOK_NR_1 = "6" * 24
TOK_NR_2 = "7" * 24
TOK_NR_3 = "8" * 24
COND_C1 = "0x" + "ab" * 32
COND_OTHER = "0x" + "cd" * 32
NR_MKT_ID = "0x" + "ef" * 32

OWNED_PCL174_TRACK1_FILES = (
    "src/polymarket_research/stage_c_zero_loss_velocity.py",
    "src/polymarket_research/polymarket_live_harvester.py",
    "src/polymarket_research/riskless_protocol_v2_expansion.py",
    "tests/test_pcl174_harvester_r0_leaks_and_idle_parking.py",
)


class _DummyExecutor:
    def __init__(
        self,
        *,
        books: Dict[str, Dict[str, Any]] | None = None,
        relayer_remaining: int = 25,
        cancel_ok: bool = True,
        fill_summaries: Dict[str, Dict[str, Any]] | None = None,
        collat: float = 114.84,
    ) -> None:
        self.dry_run = False
        self.auth_mode = "LIVE"
        self.signature_type = 3
        self.client = object()
        self._books = dict(books or {})
        self._relayer_remaining = int(relayer_remaining)
        self._cancel_ok = bool(cancel_ok)
        self._fill_summaries = dict(fill_summaries or {})
        self._collat = float(collat)
        self.canceled_orders: list[str] = []
        self._fee_cache: Dict[str, tuple[float, float]] = {}
        self._tick_size_cache: Dict[str, float] = {}

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return dict(self._books.get(str(token_id), {"bids": [], "asks": []}))

    def get_collateral_balance(self) -> float:
        return float(self._collat)

    def invalidate_collateral_cache(self) -> None:
        return None

    def get_relayer_daily_entry_remaining(self) -> int:
        return int(self._relayer_remaining)

    def has_merge_wallet_capability(self) -> bool:
        return True

    def attempt_onchain_complete_set_merge(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {"merged": True}

    def execute_negrisk_convert_positions(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {"success": True, "tx_hash": "0x" + "11" * 32}

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        self.canceled_orders.append(str(order_id))
        return {"is_canceled": bool(self._cancel_ok), "orderID": str(order_id)}

    def get_order_fill_summary(self, order_id: str, token_id: str = "") -> Dict[str, Any]:
        return dict(self._fill_summaries.get(str(order_id), {"matched": 0.0, "avg_price": 0.0, "cash": 0.0}))


def _make_harvester_stub(
    *,
    collat: float = 114.84,
    nav: float = 120.85,
    dry_run: bool = False,
    executor: _DummyExecutor | None = None,
) -> PolymarketLiveHarvester:
    hv = object.__new__(PolymarketLiveHarvester)
    hv.dry_run = bool(dry_run)
    hv.holistic_v5_live_mode = True
    hv._startup_reconciled = True
    hv._last_known_collateral = float(collat)
    hv.live_bankroll = float(collat)
    hv.reconciled_nav_usd = float(nav)
    hv.total_account_equity = float(nav)
    hv.max_exposure = float(nav)
    hv.active_positions = {}
    hv.closed_positions = []
    hv.pending_entry_intents = {}
    hv._grad_tourn_active_quotes = {}
    hv._prepost_sll_reserved_usd = {}
    hv._prepost_sll_events = {}
    hv._prepost_sll_markets = {}
    hv._maker_anchor_preempt_events = {}
    hv._maker_anchor_preempt_reasons = {}
    hv._d1_async_reserved_usd = 0.0
    hv._d1_grad_cache = (time.time(), {}, {})
    hv._a124_lkg_grad_snapshot = (time.time(), {}, {})
    hv.risk_config = {
        "d1_max_box_cost_net": 0.985,
        "d1_min_depth_mult_gate": 2.25,
        "standing_r0_live_promotion_authorized": True,
    }
    hv.executor = executor or _DummyExecutor(collat=collat)
    hv._is_v5_unleashed_active = lambda: True
    hv._is_d1_box_halted = lambda: False
    hv._global_halt_reasons = lambda: []
    hv._reconciling_market_ids = lambda: set()
    hv._active_box_ids = lambda: set()
    hv._risk_bearing_positions = lambda: []
    hv._has_recent_asset_legging_cooldown = lambda asset, now_ts: False
    hv._state_save_lock = PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK
    hv.save_state = lambda: None
    return hv


class TestPCL174HarvesterR0LeaksAndIdleParking(unittest.TestCase):
    def test_01_leak1_ws_snipe_post_clinch_graduation_and_sll_c_cap_up_to_168h(self) -> None:
        now_ts = 1_797_200_000.0
        hv = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False)
        rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})
        d1_g8_map = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "closed": 12,
                "losses": 0,
                "win_rate_pct": 100.0,
                "realized_pnl_t1000_usd": 42.0,
                "legging_adjusted_pnl_t1000_usd": 42.0,
            }
        }

        # Exact live reproduction: WS_SNIPE_ELONMUSK_100657 (+70.1 bps, c_net=0.99299, >4h TTE, missing p_model)
        elon_cand: Dict[str, Any] = {
            "box_id": "WS_SNIPE_ELONMUSK_100657",
            "dedupe_key": "ELON_100657",
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "asset": "ELONMUSK",
            "regime": "WS_CLINCH_SNIPE_ELON_200_POSTS",
            "clinch_mode": "MONOTONIC_COUNT_FINAL",
            "rule_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "box_cost_net": 0.99299,
            "max_box_cost_net": 0.9975,
            "shares": 10,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 72_000.0,  # 20h (> 14,400s nominal close)
            "rem_sec": 72_000.0,
            "leg_a_token_id": TOK_YES,
            "leg_a_opp_token_id": TOK_NO,
            "leg_a_market_id": "100657",
            "leg_a_condition_id": COND_C1,
        }
        norm_elon = hv._normalize_2leg_candidate_schema(elon_cand)
        self.assertIs(norm_elon.get("deterministic_clinch_verified"), True)
        self.assertGreaterEqual(float(norm_elon.get("p_model") or 0.0), 0.9999)

        strict_veto = check_strict_pure_riskless_candidate_gate(hv, norm_elon, rb_gov, is_maker=False, now_ts=now_ts)
        self.assertIsNone(strict_veto)

        grad_ok, _, grad_rsn = evaluate_d1_and_r0_box_graduation_gate(
            hv,
            norm_elon,
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            cand_asset="ELONMUSK",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.9985,
            ft_cert_2l=False,
            by_sl_map=d1_g8_map,
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1=hv.risk_config,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertTrue(grad_ok, f"Expected WS_SNIPE_ELONMUSK_100657 to pass, got {grad_rsn}")

        # Verify all 5 deterministic post-clinch sleeves admit 0%-fee <= 0.9975 and fee-bearing <= 0.9955 up to 168h
        target_sleeves = (
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "BOND1_UMA_RESOLUTION_CARRY",
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "XTRACK1_6HANDLE_DEAD_NO",
        )
        for sl in target_sleeves:
            for zero_fee, c_pass, c_fail in ((True, 0.9974, 0.9978), (False, 0.9954, 0.9958)):
                c_ok = {
                    **norm_elon,
                    "sleeve_source": sl,
                    "deterministic_clinch_verified": True,
                    "p_model": None,  # Verify missing p_model defaults to 0.9999 when deterministic_clinch_verified is True
                    "is_zero_fee": zero_fee,
                    "leg_a_fee_rate": 0.0 if zero_fee else 0.02,
                    "box_cost_net": c_pass,
                    "expiry_ts": now_ts + 160.0 * 3600.0,
                    "rem_sec": 160.0 * 3600.0,
                    "umaResolutionStatus": "proposed" if "BOND" in sl else "resolved",
                }
                ok_pass, _, rsn_pass = evaluate_d1_and_r0_box_graduation_gate(
                    hv,
                    c_ok,
                    box_type="SINGLE_LEG_LOCK",
                    sleeve_src=sl,
                    cand_asset="TEST",
                    zero_fee_box=zero_fee,
                    zf_c1_merge_ok=False,
                    zf1_cap=0.9985,
                    ft_cert_2l=False,
                    by_sl_map={},
                    by_da_map={},
                    exp_d1=set(),
                    rb_gov_m=rb_gov,
                    rcfg_b1=hv.risk_config,
                    enforce_paused_rb=True,
                    riskless_only_mode=True,
                    now_ts=now_ts,
                )
                self.assertTrue(ok_pass, f"{sl} (zf={zero_fee}, c={c_pass}) rejected: {rsn_pass}")

                c_hi = {**c_ok, "box_cost_net": c_fail}
                ok_fail, _, _ = evaluate_d1_and_r0_box_graduation_gate(
                    hv,
                    c_hi,
                    box_type="SINGLE_LEG_LOCK",
                    sleeve_src=sl,
                    cand_asset="TEST",
                    zero_fee_box=zero_fee,
                    zf_c1_merge_ok=False,
                    zf1_cap=0.9985,
                    ft_cert_2l=False,
                    by_sl_map={},
                    by_da_map={},
                    exp_d1=set(),
                    rb_gov_m=rb_gov,
                    rcfg_b1=hv.risk_config,
                    enforce_paused_rb=True,
                    riskless_only_mode=True,
                    now_ts=now_ts,
                )
                self.assertFalse(ok_fail, f"{sl} (zf={zero_fee}, c={c_fail}) should fail above cap")

        # TTE > 168h must fail closed above 0.992
        c_over_168h = {**norm_elon, "box_cost_net": 0.9950, "expiry_ts": now_ts + 172.0 * 3600.0, "rem_sec": 172.0 * 3600.0}
        ok_172h, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            hv,
            c_over_168h,
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            cand_asset="ELONMUSK",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.9985,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1=hv.risk_config,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertFalse(ok_172h)

        # D-001 disputed and D-006 trailing '$' METAR maintenance must NEVER stamp deterministic_clinch_verified
        disp_snipe = {"box_id": "WS_SNIPE_DISP_1", "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "is_final": True, "umaResolutionStatus": "disputed"}
        _stamp_verified_post_clinch_sll_fields(disp_snipe)
        self.assertNotIn("deterministic_clinch_verified", disp_snipe)

        maint_snipe = {"box_id": "WS_SNIPE_WX_1", "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "is_final": True, "raw_metar": "METAR KJFK 141551Z 28012KT 10SM FEW045 12/01 A3012 RMK AO2 T01220011 $"}
        _stamp_verified_post_clinch_sll_fields(maint_snipe)
        self.assertNotIn("deterministic_clinch_verified", maint_snipe)

        # End-to-end WS watchlist registration -> book snipe emission stamps p_model >= 0.9999 & deterministic_clinch_verified=True
        hv_ws = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=True)
        reg_ok = register_clinched_ws_watch_cand_impl(
            hv_ws,
            {
                "box_type": "CLINCH_WATCHLIST_REG",
                "dedupe_key": "ELON_WS_WATCH_1",
                "event_id": "EVT_ELON_1",
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "asset": "ELONMUSK",
                "is_final": True,
                "rule_verified": True,
                "is_zero_fee": True,
                "leg_a_fee_rate": 0.0,
                "max_box_cost_net": 0.9975,
                "expiry_ts": now_ts + 3600.0,
                "leg_a_token_id": TOK_YES,
                "leg_a_opp_token_id": TOK_NO,
                "leg_a_market_id": "100658",
                "leg_a_condition_id": COND_C1,
            },
            now_ts=now_ts,
        )
        self.assertTrue(reg_ok)
        hv_ws._pos_market_ws = types.SimpleNamespace(
            get_book=lambda tid, max_age_sec=2.0: (
                {"bids": [{"price": 0.991, "size": 50.0}], "asks": [{"price": 0.993, "size": 15.0}]}
                if tid == TOK_YES
                else {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.009, "size": 50.0}]}
            )
        )
        emitted = evaluate_clinched_ws_book_snipe_impl(hv_ws, TOK_YES, hv_ws._pos_market_ws.get_book(TOK_YES), now_ts=now_ts + 1.0)
        self.assertIsNotNone(emitted)
        assert emitted is not None
        self.assertIs(emitted.get("deterministic_clinch_verified"), True)
        self.assertGreaterEqual(float(emitted.get("p_model") or 0.0), 0.9999)

    def test_02_leak2_intra_event_buried_quote_preemption_fail_closed_and_d007_cap(self) -> None:
        now_ts = 1_797_205_000.0
        # NAV = $120.00 -> D-007 15% per-event cap = $18.00.
        # Sibling resting order in EVT_SHARED_100 reserves $16.00 @ $0.998 on MKT_OLD (outbid by best_bid=$0.999),
        # leaving only $2.00 event headroom (< 5 * $0.995 = $4.975).
        books = {
            TOK_SIB: {"bids": [{"price": 0.999, "size": 300.0}, {"price": 0.998, "size": 16.03}], "asks": []},
            TOK_YES: {"bids": [{"price": 0.995, "size": 20.0}], "asks": [{"price": 0.998, "size": 40.0}]},
        }
        ex = _DummyExecutor(books=books, cancel_ok=True, collat=120.0)
        hv = _make_harvester_stub(collat=120.0, nav=120.0, dry_run=False, executor=ex)
        b1_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})

        def _seed_buried_sibling(*, px: float = 0.998, notional: float = 16.0) -> None:
            hv.active_positions.clear()
            hv.pending_entry_intents = {
                "OLD_SIB_INTENT": {
                    "trade_id": "OLD_SIB_INTENT",
                    "inflight_key": "DK_OLD_SIB",
                    "entry_order_id": "OID_OLD_SIB",
                    "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "market_id": "900101",
                    "event_id": "EVT_SHARED_100",
                    "event_group_key": "EVT_ID:EVT_SHARED_100",
                    "token_id": TOK_SIB,
                    "anchor_bid_px": px,
                    "notional_usd": notional,
                    "posted_notional_usd": notional,
                    "matched_notional_usd": 0.0,
                    "live_maker_anchor_inflight": True,
                    "ts": now_ts - 40.0,
                    "expiry_ts": now_ts + 3600.0,
                }
            }
            hv._maker_anchor_preempt_events = {"DK_OLD_SIB": threading.Event()}

        challenger_cand = {
            "box_id": "MKR_NEW_CHAL_1",
            "dedupe_key": "DK_NEW_CHAL",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "event_id": "EVT_SHARED_100",
            "leg_a_market_id": "900102",
            "leg_a_token_id": TOK_YES,
            "leg_a_opp_token_id": TOK_OPP,
            "deterministic_clinch_verified": True,
            "p_model": 0.9999,
            "anchor_bid_px": 0.995,  # 30 bps better than $0.998 (>= 15 bps), L1 queue ahead = $19.90 <= $100
        }

        # 1. Fail-closed test: if cancel_order returns is_canceled=False, ZERO budget is credited!
        _seed_buried_sibling()
        ex._cancel_ok = False
        new_b_fail, new_rem_fail, evicted_fail = asyncio.run(
            maybe_preempt_intra_event_buried_sll_maker(
                hv,
                challenger_cand,
                "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                "900102",
                TOK_YES,
                0.995,
                2.0,
                2.0,
                120.0,
                True,
                True,
                b1_gov,
                hv.risk_config,
                GLOBAL_GOVERNANCE_MANAGER.snapshot,
                3600.0,
                now_ts,
                dedupe_k="DK_NEW_CHAL",
                min_lot_shares=5,
            )
        )
        self.assertEqual(evicted_fail, "")
        self.assertAlmostEqual(new_b_fail, 2.0, places=4)
        self.assertAlmostEqual(new_rem_fail, 2.0, places=4)
        self.assertIn("OLD_SIB_INTENT", hv.pending_entry_intents)

        # 2. Partial-fill D-007 invariant: if buried sibling already partially filled $14.50 of $18.00 event cap,
        # remaining event headroom after cancel is $3.50 (< 5 * $0.995 = $4.975) -> MUST fail closed and record $14.50!
        _seed_buried_sibling()
        ex._cancel_ok = True
        ex._fill_summaries["OID_OLD_SIB"] = {"matched": 14.5291, "avg_price": 0.998, "cash": 14.50}
        new_b_part, new_rem_part, evicted_part = asyncio.run(
            maybe_preempt_intra_event_buried_sll_maker(
                hv,
                challenger_cand,
                "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                "900102",
                TOK_YES,
                0.995,
                2.0,
                2.0,
                120.0,
                True,
                True,
                b1_gov,
                hv.risk_config,
                GLOBAL_GOVERNANCE_MANAGER.snapshot,
                3600.0,
                now_ts,
                dedupe_k="DK_NEW_CHAL",
                min_lot_shares=5,
            )
        )
        self.assertEqual(evicted_part, "")
        self.assertLessEqual(new_rem_part, 3.50 + 1e-6)
        self.assertIn("OLD_SIB_INTENT", hv.active_positions)
        self.assertAlmostEqual(float(hv.active_positions["OLD_SIB_INTENT"]["notional_usd"]), 14.50, places=2)

        # 3. Clean cancel confirmation (outbid victim + >=$0.9985 behind >$250 L1 queue victim):
        # releases budget cleanly while capping strictly at D-007 15% ($18.00)!
        ex._fill_summaries.clear()
        ex._books[TOK_SIB] = {"bids": [{"price": 0.999, "size": 320.0}], "asks": []}
        _seed_buried_sibling(px=0.999, notional=16.0)
        hv._last_known_collateral = 120.0
        new_b_ok, new_rem_ok, evicted_ok = asyncio.run(
            maybe_preempt_intra_event_buried_sll_maker(
                hv,
                challenger_cand,
                "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                "900102",
                TOK_YES,
                0.995,
                2.0,
                2.0,
                120.0,
                True,
                True,
                b1_gov,
                hv.risk_config,
                GLOBAL_GOVERNANCE_MANAGER.snapshot,
                3600.0,
                now_ts,
                dedupe_k="DK_NEW_CHAL",
                min_lot_shares=5,
            )
        )
        self.assertEqual(evicted_ok, "DK_OLD_SIB")
        self.assertNotIn("OLD_SIB_INTENT", hv.pending_entry_intents)
        self.assertGreaterEqual(new_b_ok, 5.0 * 0.995)
        self.assertLessEqual(new_b_ok, 18.00 + 1e-6)
        self.assertLessEqual(new_rem_ok, 18.00 + 1e-6)
        evt_ok_after, _, evt_rem_after, _ = check_per_event_concentration_cap(
            hv, challenger_cand, market_ids=["900102"], now_ts=now_ts, enforce_override=True
        )
        self.assertTrue(evt_ok_after)
        self.assertLessEqual(new_b_ok, evt_rem_after + 1e-6)

    def test_03_leak3_idle_cash_parking_queue_caps_reward_priority_and_0s_preemption(self) -> None:
        now_ts = 1_797_210_000.0
        rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})
        with tempfile.TemporaryDirectory() as tmp_d:
            rw_idx_path = Path(tmp_d) / "clob_rewards_market_index.json"
            rw_idx_path.write_text(
                json.dumps(
                    {
                        "schema": "dominus_clob_rewards_index_v1",
                        "by_market_id": {
                            "880002": {
                                "market_id": "880002",
                                "condition_id": COND_OTHER,
                                "rewardsDailyRate": 45.0,
                                "daily_pool_usd": 45.0,
                                "rewards_min_size": 5.0,
                            }
                        },
                        "by_condition_id": {
                            COND_OTHER.lower(): {
                                "market_id": "880002",
                                "condition_id": COND_OTHER,
                                "rewardsDailyRate": 45.0,
                                "daily_pool_usd": 45.0,
                                "rewards_min_size": 5.0,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            hv_idle = _make_harvester_stub(collat=110.59, nav=114.13, dry_run=False)  # 96.9% idle cash >= 50%
            hv_idle._v8_clob_rewards_index_path = rw_idx_path

            cand_no_rw: Dict[str, Any] = {
                "box_id": "BOND1_PARK_NO_RW",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "leg_a_market_id": "880001",
                "leg_a_condition_id": COND_C1,
                "leg_a_token_id": TOK_YES,
                "leg_a_opp_token_id": TOK_NO,
                "leg_a_ws_tick_size": 0.001,
                "umaResolutionStatus": "proposed",
                "is_zero_fee": True,
                "leg_a_fee_rate": 0.0,
                "p_model": 0.9999,
                "min_maker_edge": 0.001,
                "expiry_ts": now_ts + 7200.0,  # 2h TTE <= 24h
                "rem_sec": 7200.0,
            }
            cand_with_rw: Dict[str, Any] = {
                **cand_no_rw,
                "box_id": "BOND1_PARK_WITH_RW",
                "leg_a_market_id": "880002",
                "leg_a_condition_id": COND_OTHER,
            }

            self.assertEqual(lookup_market_clob_rewards_daily_rate(hv_idle, cand_no_rw, now_ts=now_ts), 0.0)
            self.assertAlmostEqual(lookup_market_clob_rewards_daily_rate(hv_idle, cand_with_rw, now_ts=now_ts), 45.0, places=2)

            q_cap_no_rw = resolve_sll_effective_join_queue_cap_usd(
                "BOND1_UMA_RESOLUTION_CARRY",
                rb_gov,
                rem_tte_sec=7200.0,
                candidate_box=cand_no_rw,
                harvester=hv_idle,
                now_ts=now_ts,
            )
            q_cap_with_rw = resolve_sll_effective_join_queue_cap_usd(
                "BOND1_UMA_RESOLUTION_CARRY",
                rb_gov,
                rem_tte_sec=7200.0,
                candidate_box=cand_with_rw,
                harvester=hv_idle,
                now_ts=now_ts,
            )
            self.assertEqual(q_cap_no_rw, 1500.0)
            self.assertEqual(q_cap_with_rw, 2000.0)

            # Max bid lifts to $0.999 at 2h TTE (5 bps / 2h = 2.5 bps/hr >= 1.5 bps/hr) when idle_cash_pct >= 50%
            max_px_idle = resolve_sll_effective_max_bid_px(
                cand_with_rw,
                rb_gov,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                rem_tte_sec=7200.0,
                collat_usd=114.13,
                fee_rate=0.0,
                tick_size_hint=0.001,
                harvester=hv_idle,
            )
            self.assertAlmostEqual(max_px_idle, 0.999, places=4)
            self.assertIs(cand_with_rw.get("_idle_cash_parking"), True)
            self.assertIs(cand_with_rw.get("_idle_cash_parking_rewards_priority"), True)

            # eval_sll_fresh_book_and_peg admits $1,800 L1 queue @ $0.999 on reward market, rejects $1,800 on non-reward market
            bk_win_1800 = {"bids": [{"price": 0.999, "size": 1800.0}], "asks": [], "minimum_tick_size": "0.001"}
            bk_opp_clean = {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.003, "size": 50.0}]}
            veto_rw, _, px_rw, sh_rw, _ = eval_sll_fresh_book_and_peg(
                bk_win_1800,
                bk_opp_clean,
                cand_with_rw,
                0.999,
                0.940,
                0.999,
                0.008,
                12.0,
                0.001,
                True,
                True,
                False,
                False,
                0,
                350.0,
                harvester=hv_idle,
                now_ts=now_ts,
            )
            self.assertIsNone(veto_rw)
            self.assertAlmostEqual(px_rw, 0.999, places=4)
            self.assertGreaterEqual(sh_rw, 10)
            self.assertIs(cand_with_rw.get("_idle_cash_parking"), True)

            veto_no_rw_1800, _, _, _, _ = eval_sll_fresh_book_and_peg(
                bk_win_1800,
                bk_opp_clean,
                dict(cand_no_rw),
                0.999,
                0.940,
                0.999,
                0.008,
                12.0,
                0.001,
                True,
                True,
                False,
                False,
                0,
                350.0,
                harvester=hv_idle,
                now_ts=now_ts,
            )
            self.assertIsNotNone(veto_no_rw_1800)
            self.assertIn("BOND1_QUEUE_TOO_DEEP", str(veto_no_rw_1800))

            # Reward-bearing parking candidate scores strictly higher than identical non-reward candidate
            sc_rw = score_live_candidate_velocity_ev(
                {**cand_with_rw, "box_cost_net": 0.998, "clob_rewards_daily_rate_usd": 45.0, "queue_ahead_usd": 400.0},
                True,
                now_ts,
            )
            sc_plain = score_live_candidate_velocity_ev(
                {**cand_no_rw, "box_cost_net": 0.998, "queue_ahead_usd": 400.0},
                True,
                now_ts,
            )
            self.assertGreater(sc_rw, sc_plain)

            # Negative gates: idle_cash_pct < 0.50, disputed, 6707502, or TTE > 24h all reject parking
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(cand_no_rw, idle_cash_pct=0.45, now_ts=now_ts)["eligible"]
            )
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(
                    {**cand_no_rw, "umaResolutionStatus": "disputed"}, idle_cash_pct=0.95, now_ts=now_ts
                )["eligible"]
            )
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(
                    {**cand_no_rw, "leg_a_market_id": "6707502"}, idle_cash_pct=0.95, now_ts=now_ts
                )["eligible"]
            )
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(
                    {**cand_no_rw, "expiry_ts": now_ts + 90_000.0, "rem_sec": 90_000.0}, idle_cash_pct=0.95, now_ts=now_ts
                )["eligible"]
            )

            # Immediate 0s birth-grace & 1.0x velocity preemption:
            # Brand-new (1.0s old, fifo_rank1_verified=True) _idle_cash_parking intents evict FIRST
            # (non-reward before reward), while regular non-parking FIFO #1 R0 order stays protected!
            ex_p = _DummyExecutor(cancel_ok=True, collat=24.0)
            hv_p = _make_harvester_stub(collat=24.0, nav=120.0, dry_run=False, executor=ex_p)
            hv_p._maker_anchor_preempt_events = {
                "IK_REGULAR_R0": threading.Event(),
                "IK_PARK_RW": threading.Event(),
                "IK_PARK_NORW": threading.Event(),
            }
            hv_p.pending_entry_intents = {
                "IID_REGULAR_R0": {
                    "trade_id": "IID_REGULAR_R0",
                    "inflight_key": "IK_REGULAR_R0",
                    "entry_order_id": "OID_REG",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "880010",
                    "token_id": TOK_SIB,
                    "anchor_bid_px": 0.996,
                    "notional_usd": 8.0,
                    "live_maker_anchor_inflight": True,
                    "fifo_rank1_verified": True,
                    "_idle_cash_parking": False,
                    "ts": now_ts - 1.0,  # 1s old -> protected by birth-grace!
                    "expiry_ts": now_ts + 7200.0,
                },
                "IID_PARK_RW": {
                    "trade_id": "IID_PARK_RW",
                    "inflight_key": "IK_PARK_RW",
                    "entry_order_id": "OID_PARK_RW",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "880002",
                    "token_id": TOK_NO,
                    "anchor_bid_px": 0.998,
                    "notional_usd": 8.0,
                    "live_maker_anchor_inflight": True,
                    "fifo_rank1_verified": True,
                    "_idle_cash_parking": True,
                    "_idle_cash_parking_rewards_priority": True,
                    "clob_rewards_daily_rate_usd": 45.0,
                    "effective_velocity_bps_hr": 5.0,
                    "ts": now_ts - 1.0,  # 1s old -> 0s birth-grace!
                    "expiry_ts": now_ts + 7200.0,
                },
                "IID_PARK_NORW": {
                    "trade_id": "IID_PARK_NORW",
                    "inflight_key": "IK_PARK_NORW",
                    "entry_order_id": "OID_PARK_NORW",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "880001",
                    "token_id": TOK_YES,
                    "anchor_bid_px": 0.998,
                    "notional_usd": 8.0,
                    "live_maker_anchor_inflight": True,
                    "fifo_rank1_verified": True,
                    "_idle_cash_parking": True,
                    "_idle_cash_parking_rewards_priority": False,
                    "effective_velocity_bps_hr": 5.0,
                    "ts": now_ts - 1.0,  # 1s old -> 0s birth-grace & non-reward evicted first!
                    "expiry_ts": now_ts + 7200.0,
                },
            }

            # Higher-edge R0 (5.5 bps/hr > 5.0 bps/hr -> 1.1x < 1.8x normal mult, age=1s) selects IK_PARK_NORW FIRST!
            _, target_ik = select_sll_velocity_preempt_target(
                hv_p, 5.5, False, 1.80, cand_sleeve="BOND1_UMA_RESOLUTION_CARRY", cand_edge_bps=22.0
            )
            self.assertEqual(target_ik, "IK_PARK_NORW")

            # maybe_preempt_idle_carry_for_priority_r1 with allow_higher_r0_or_bucket2=True evicts parking for R0/Bucket-2
            _, evicted_r0 = asyncio.run(
                maybe_preempt_idle_carry_for_priority_r1(
                    hv_p,
                    "BOND1_UMA_RESOLUTION_CARRY",
                    "880099",
                    0.995,
                    1.0,
                    24.0,
                    True,
                    True,
                    rb_gov,
                    hv_p.risk_config,
                    GLOBAL_GOVERNANCE_MANAGER.snapshot,
                    3600.0,
                    now_ts,
                    min_lot_shares=5,
                    cand_vel_bps=6.0,
                    allow_higher_r0_or_bucket2=True,
                )
            )
            self.assertIn("IK_PARK_NORW", evicted_r0)
            self.assertNotIn("IK_REGULAR_R0", evicted_r0)

            # Bucket-2 synchronous preemption cancels remaining _idle_cash_parking intent while leaving IID_REGULAR_R0 untouched
            hv_p.pending_entry_intents.pop("IID_PARK_NORW", None)
            b2_ev = preempt_idle_cash_parking_for_bucket2_sync(hv_p, min_bucket2_free_cash_usd=25.0, now_ts=now_ts)
            self.assertEqual(b2_ev["evicted"], ["IK_PARK_RW"])
            self.assertIn("OID_PARK_RW", ex_p.canceled_orders)
            self.assertNotIn("OID_REG", ex_p.canceled_orders)
            self.assertIn("IID_REGULAR_R0", hv_p.pending_entry_intents)

            # Taker arb preemption also evicts _idle_cash_parking before regular FIFO #1 R0
            hv_tkr = _make_harvester_stub(collat=20.0, nav=120.0, dry_run=False)
            hv_tkr._maker_anchor_preempt_events = {"IK_REG": threading.Event(), "IK_PRK": threading.Event()}
            hv_tkr.pending_entry_intents = {
                "A": {
                    "inflight_key": "IK_REG",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "11",
                    "notional_usd": 10.0,
                    "live_maker_anchor_inflight": True,
                    "fifo_rank1_verified": True,
                    "_idle_cash_parking": False,
                    "effective_velocity_bps_hr": 4.0,
                    "ts": now_ts - 60.0,
                },
                "B": {
                    "inflight_key": "IK_PRK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "22",
                    "notional_usd": 10.0,
                    "live_maker_anchor_inflight": True,
                    "fifo_rank1_verified": True,
                    "_idle_cash_parking": True,
                    "effective_velocity_bps_hr": 6.0,
                    "ts": now_ts - 2.0,
                },
            }
            _, tkr_keys = preempt_makers_for_instant_taker_arb(
                hv_tkr,
                reason="C1_ARB",
                target_market_ids={"99"},
                cand_net_cost=0.980,
                free_cash_hint=0.0,
                target_arb_cash_usd=8.0,
                min_fallback_cash_usd=8.0,
                force_cross_market_when_low_cash=True,
                now_ts=now_ts,
            )
            self.assertEqual(tkr_keys, {"IK_PRK"})

    def test_04_selective_3leg_nr2_pure_cash_convert_gate_and_pol19_quarantine(self) -> None:
        now_ts = 1_797_215_000.0
        rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})
        nr_books = {
            TOK_NR_0: {"bids": [{"price": 0.62, "size": 30.0}], "asks": [{"price": 0.64, "size": 20.0}]},
            TOK_NR_1: {"bids": [{"price": 0.63, "size": 30.0}], "asks": [{"price": 0.65, "size": 20.0}]},
            TOK_NR_2: {"bids": [{"price": 0.63, "size": 30.0}], "asks": [{"price": 0.66, "size": 20.0}]},
            TOK_NR_3: {"bids": [{"price": 0.63, "size": 30.0}], "asks": [{"price": 0.65, "size": 20.0}]},
        }
        ex = _DummyExecutor(books=nr_books, collat=114.84)
        hv = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False, executor=ex)
        hv.active_positions = {
            "R0_OPEN_1": {
                "trade_id": "R0_OPEN_1",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "notional_usd": 6.01,
                "status": "POSITION_CONFIRMED",
            }
        }

        # 3 NO legs @ 0.64 + 0.65 + 0.66 = $1.95 -> converts into 2 cash units ($2.00) -> normalized c_net = 0.975 <= 0.985
        cand_3leg: Dict[str, Any] = {
            "box_id": "NR2_3LEG_LIVE_TEST",
            "dedupe_key": "DK_NR2_3LEG_1",
            "box_type": "NEGRISK_CONVERT",
            "convert_mode": "NR2_PURE_CASH_CONVERT",
            "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB",
            "neg_risk_market_id": NR_MKT_ID,
            "neg_risk_augmented": False,
            "nr2_zero_subset_verified": True,
            "fee_bips": 0,
            "shares": 5,
            "box_cost_net": 0.975,
            "max_box_cost_net": 0.985,
            "min_leg_depth_mult": 4.0,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 7200.0,
            "no_legs": [
                {"token_id": TOK_NR_0, "market_id": "770001", "condition_id": "0x" + "01" * 32, "question_index": 0, "limit_price": 0.64, "avail_shares": 20.0, "depth_mult": 4.0, "fee_rate": 0.0, "fee_exponent": 1.0},
                {"token_id": TOK_NR_1, "market_id": "770002", "condition_id": "0x" + "02" * 32, "question_index": 1, "limit_price": 0.65, "avail_shares": 20.0, "depth_mult": 4.0, "fee_rate": 0.0, "fee_exponent": 1.0},
                {"token_id": TOK_NR_2, "market_id": "770003", "condition_id": "0x" + "03" * 32, "question_index": 2, "limit_price": 0.66, "avail_shares": 20.0, "depth_mult": 4.0, "fee_rate": 0.0, "fee_exponent": 1.0},
            ],
            "yes_sell_legs": [],
            "liquid_yes_sells": [],
            "retained_tail_tokens": [],
            "surviving_yes_legs": [],
            "ws_books": nr_books,
            "ws_books_ts": now_ts,
        }

        ok_3l, max_clip_3l, rsn_3l = is_verified_3leg_nr2_pure_cash_convert(hv, cand_3leg, now_ts=now_ts)
        self.assertTrue(ok_3l, rsn_3l)
        self.assertAlmostEqual(max_clip_3l, round(min(0.12 * 120.85, 15.0), 2), places=2)  # $14.50 at $120.85 NAV
        self.assertIsNone(check_multileg_3plus_nav_and_certification_gate(hv, cand_3leg, rb_gov, now_ts=now_ts))
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv, cand_3leg, rb_gov, is_maker=False, now_ts=now_ts))

        grad_3l, _, grad_3l_rsn = evaluate_d1_and_r0_box_graduation_gate(
            hv,
            cand_3leg,
            box_type="NEGRISK_CONVERT",
            sleeve_src="NR2_CONVERT_NO_SUBSET_ARB",
            cand_asset="NEGRISK",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.9985,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1=hv.risk_config,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertTrue(grad_3l, grad_3l_rsn)

        # At $150 NAV, clip caps at $15.00 (`min(0.12 * 150, 15.0) == 15.0`)
        hv_150 = _make_harvester_stub(collat=150.0, nav=150.0, dry_run=False, executor=ex)
        ok_150, clip_150, _ = is_verified_3leg_nr2_pure_cash_convert(hv_150, cand_3leg, now_ts=now_ts)
        self.assertTrue(ok_150)
        self.assertAlmostEqual(clip_150, 15.00, places=2)

        # End-to-end _hv__finish_negrisk_convert_arb enforces budget <= min(0.12 * nav, 15.0) and live >= 3.0x depth
        captured_budgets: list[float] = []
        import src.polymarket_research.riskless_machine_gun_engine as _rmge

        orig_finish = _rmge.finish_nr2_subset_convert_arb
        try:
            def _spy_finish(h_arg: Any, c_arg: Dict[str, Any], *rest: Any, **kw: Any) -> Dict[str, Any]:
                b_used = float(kw["budget"] if "budget" in kw else rest[0])
                captured_budgets.append(b_used)
                return {"executed": True, "budget_used": b_used, "max_box_cost_net": c_arg.get("max_box_cost_net")}

            _rmge.finish_nr2_subset_convert_arb = _spy_finish  # type: ignore[assignment]
            res_exec = _hv__finish_negrisk_convert_arb(
                hv, dict(cand_3leg), "NR2_CONVERT_NO_SUBSET_ARB", "DK_NR2_3LEG_1", {}, now_ts, hv.risk_config, own_grad=True
            )
            self.assertTrue(res_exec.get("executed"), str(res_exec))
            self.assertEqual(len(captured_budgets), 1)
            self.assertLessEqual(captured_budgets[0], 14.50 + 1e-6)
        finally:
            _rmge.finish_nr2_subset_convert_arb = orig_finish  # type: ignore[assignment]

        # Emitter test: emit_negrisk_convert_cand_impl stamps nr2_zero_subset_verified & min_leg_depth_mult
        emitted_cands: list[Dict[str, Any]] = []
        daemon_stub = types.SimpleNamespace(
            single_scan=True,
            _last_d1_live_emit_ts={},
            _pending_live_candidates=emitted_cands,
        )
        spec_stub = types.SimpleNamespace(
            event_id="EVT_NR_3L",
            neg_risk_market_id=NR_MKT_ID,
            neg_risk_augmented=False,
            is_closed_convert_safe=True,
            fee_bips=0,
            end_ts=now_ts + 7200.0,
        )
        tmp_cand_file = Path(tempfile.gettempdir()) / f"pcl174_nr2_emit_{int(now_ts)}.jsonl"
        try:
            ok_emit = emit_negrisk_convert_cand_impl(
                daemon_stub,
                sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",
                spec=spec_stub,
                dedupe_key="DK_NR2_EMIT_3L",
                arb_hit={
                    "convert_mode": "NR2_PURE_CASH_CONVERT",
                    "net_edge_per_share": 0.025,
                    "box_cost_net": 0.975,
                    "shares": 5,
                    "no_legs": [
                        {"token_id": TOK_NR_0, "bracket": {"market_id": "770001", "condition_id": "0x" + "01" * 32, "question_index": 0, "label": "B0"}, "walk": {"worst_px": 0.64}},
                        {"token_id": TOK_NR_1, "bracket": {"market_id": "770002", "condition_id": "0x" + "02" * 32, "question_index": 1, "label": "B1"}, "walk": {"worst_px": 0.65}},
                        {"token_id": TOK_NR_2, "bracket": {"market_id": "770003", "condition_id": "0x" + "03" * 32, "question_index": 2, "label": "B2"}, "walk": {"worst_px": 0.66}},
                    ],
                },
                books_by_token=nr_books,
                now_ts=now_ts,
                fee_bips=0,
                cand_file=tmp_cand_file,
                default_cand_path=tmp_cand_file,
                state_file=tmp_cand_file,
                default_state_path=tmp_cand_file,
            )
            self.assertTrue(ok_emit)
            emitted_nr = json.loads(tmp_cand_file.read_text(encoding="utf-8").splitlines()[-1])
            self.assertIs(emitted_nr.get("nr2_zero_subset_verified"), True)
            self.assertGreaterEqual(float(emitted_nr.get("min_leg_depth_mult") or 0.0), 3.0)
            self.assertAlmostEqual(float(emitted_nr.get("max_box_cost_net") or 0.0), 0.985, places=4)
        finally:
            tmp_cand_file.unlink(missing_ok=True)

        # Strict POL-19 / R-24 rejections < $500 NAV:
        # (a) 4-leg NR2_PURE_CASH_CONVERT
        cand_4leg = {
            **cand_3leg,
            "no_legs": [*cand_3leg["no_legs"], {"token_id": TOK_NR_3, "market_id": "770004", "condition_id": "0x" + "04" * 32, "question_index": 3, "limit_price": 0.65, "avail_shares": 20.0, "depth_mult": 4.0}],
        }
        self.assertIsNotNone(check_multileg_3plus_nav_and_certification_gate(hv, cand_4leg, rb_gov, now_ts=now_ts))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(hv, cand_4leg, rb_gov, is_maker=False, now_ts=now_ts))

        # (b) Non-convert 3-leg MULTI_LEG_BUNDLE
        cand_non_conv = {
            "box_id": "MLB_3LEG_SEQ",
            "box_type": "MULTI_LEG_BUNDLE",
            "sleeve_source": "NR0_ZERO_FEE_SLATE_ARB",
            "box_cost_net": 0.970,
            "legs": cand_3leg["no_legs"],
        }
        self.assertIsNotNone(check_multileg_3plus_nav_and_certification_gate(hv, cand_non_conv, rb_gov, now_ts=now_ts))

        # (c) nr2_zero_subset_verified=False, neg_risk_augmented=True, depth < 3.0x, c_net > 0.985, NAV < $110
        for bad_mut in (
            {"nr2_zero_subset_verified": False},
            {"neg_risk_augmented": True},
            {"min_leg_depth_mult": 2.8},
            {"box_cost_net": 0.988},
        ):
            self.assertIsNotNone(
                check_multileg_3plus_nav_and_certification_gate(hv, {**cand_3leg, **bad_mut}, rb_gov, now_ts=now_ts),
                f"Expected rejection for {bad_mut}",
            )
        hv_low_nav = _make_harvester_stub(collat=104.0, nav=106.0, dry_run=False, executor=ex)
        self.assertIsNotNone(check_multileg_3plus_nav_and_certification_gate(hv_low_nav, cand_3leg, rb_gov, now_ts=now_ts))

    def test_05_same_condition_disputed_c1_instant_merge_vs_d001_enforcement(self) -> None:
        now_ts = time.time()
        rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})
        c1_books = {
            TOK_YES: {"bids": [{"price": 0.51, "size": 30.0}], "asks": [{"price": 0.48, "size": 20.0}]},
            TOK_NO: {"bids": [{"price": 0.52, "size": 30.0}], "asks": [{"price": 0.49, "size": 20.0}]},
        }
        ex = _DummyExecutor(books=c1_books, relayer_remaining=25, collat=114.84)
        hv = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False, executor=ex)

        # Valid disputed same-condition binary C1 (even post-expiry during UMA DVM window, using yes_token_id/no_token_id)
        valid_disp_c1: Dict[str, Any] = {
            "box_id": "S4A_DISP_C1_890001",
            "dedupe_key": "DK_DISP_C1_890001",
            "box_type": "C1_BINARY_COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "asset": "POLITICS",
            "market_id": "890001",
            "condition_id": COND_C1,
            "yes_token_id": TOK_YES,
            "no_token_id": TOK_NO,
            "yes_limit_price": 0.48,
            "no_limit_price": 0.49,
            "yes_avail_shares": 20.0,
            "no_avail_shares": 20.0,
            "neg_risk": False,
            "umaResolutionStatus": "disputed",
            "shares": 6,
            "box_cost_net": 0.970,
            "max_box_cost_net": 0.985,
            "leg_a_fee_rate": 0.0,
            "leg_b_fee_rate": 0.0,
            "ts_unix": now_ts,
            "expiry_ts": now_ts - 3600.0,  # Post-expiry disputed market!
            "ws_books": c1_books,
            "ws_books_ts": now_ts,
        }
        norm_c1 = hv._normalize_2leg_candidate_schema(valid_disp_c1)
        self.assertEqual(norm_c1["leg_a_token_id"], TOK_YES)
        self.assertEqual(norm_c1["leg_b_token_id"], TOK_NO)
        self.assertIs(norm_c1.get("_had_explicit_condition_id"), True)
        self.assertTrue(is_verified_same_condition_disputed_c1_instant_merge(norm_c1, harvester=hv, is_maker=False))
        self.assertIsNone(check_d001_disputed_kmia_guard(norm_c1, harvester=hv, is_maker=False))
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv, norm_c1, rb_gov, is_maker=False, now_ts=now_ts))

        # Verify _d1_step1_gate_and_preempt admits post-expiry disputed same-condition C1 without STALE_OR_OUTSIDE_TTE_WINDOW
        s1 = hv._d1_step1_gate_and_preempt(valid_disp_c1)
        try:
            self.assertTrue(s1.get("_s1_ok"), f"Expected _s1_ok=True on disputed same-condition C1, got {s1}")
            self.assertIs(s1.get("_is_disputed_same_cond_c1"), True)

            # Verify _d1_step3_walk_and_call enforces c_net <= 0.985 & >= 2.25x depth on BOTH legs
            s2 = {
                "_s2_ok": True,
                "s1": s1,
                "target_budget": 10.0,
                "rem_tte_s": 60.0,
                "need_books": True,
                "opp_a": TOK_NO,
                "opp_b": TOK_YES,
                "need_sep_opp": False,
                "max_allowed_budget": 18.0,
                "rem_evt_usd": 18.0,
            }
            s3_ok = hv._d1_step3_walk_and_call(s2, c1_books[TOK_YES], c1_books[TOK_NO], c1_books[TOK_NO], c1_books[TOK_YES], 0.0, 0.0, 0.5, time.perf_counter_ns())
            self.assertTrue(s3_ok.get("_s3_ok"), f"Expected _s3_ok=True, got {s3_ok}")

            # Thin live book (10 shares < 2.25 * 5 = 11.25 shares) MUST fail closed in Step 3
            thin_yes = {"bids": [{"price": 0.51, "size": 30.0}], "asks": [{"price": 0.48, "size": 10.0}]}
            s3_thin = hv._d1_step3_walk_and_call(s2, thin_yes, c1_books[TOK_NO], c1_books[TOK_NO], thin_yes, 0.0, 0.0, 0.5, time.perf_counter_ns())
            self.assertFalse(s3_thin.get("_s3_ok"))
        finally:
            if s1.get("slot_info") is not None:
                hv._d1_release_inflight_slot(s1["slot_info"])

        # Strict D-001 enforcement on all invalid/risky disputed variants:
        # 1. Missing condition_id (even with market_id present — must NOT pass via market_id fallback!)
        no_cid = {k: v for k, v in valid_disp_c1.items() if k != "condition_id"}
        norm_no_cid = hv._normalize_2leg_candidate_schema(no_cid)
        self.assertIs(norm_no_cid.get("_had_explicit_condition_id"), False)
        self.assertEqual(check_d001_disputed_kmia_guard(norm_no_cid, harvester=hv, is_maker=False), "D001_UMA_DISPUTED_CANDIDATE_BLOCKED")

        # 2. Historical KMIA 6707502 / 6707503 unconditionally blocked
        for kmia_mid in ("6707502", "6707503"):
            self.assertEqual(
                check_d001_disputed_kmia_guard({**norm_c1, "market_id": kmia_mid, "leg_a_market_id": kmia_mid, "leg_b_market_id": kmia_mid}, harvester=hv),
                f"D001_DISPUTED_KMIA_MARKET_BLOCKED:{kmia_mid}",
            )

        # 3. Single-leg maker / taker, is_maker=True, cross-condition, neg_risk=True, c_net > 0.985, < 2.25x depth, Relayer < 10
        self.assertIsNotNone(check_d001_disputed_kmia_guard(norm_c1, harvester=hv, is_maker=True))
        for bad_c1 in (
            {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY"},
            {"leg_b_condition_id": COND_OTHER},
            {"neg_risk": True},
            {"leg_a_neg_risk": True},
            {"box_cost_net": 0.987},
            {"leg_a_avail_shares": 12.0, "shares": 6},  # 2.0x < 2.25x
        ):
            self.assertEqual(
                check_d001_disputed_kmia_guard({**norm_c1, **bad_c1}, harvester=hv, is_maker=False),
                "D001_UMA_DISPUTED_CANDIDATE_BLOCKED",
                f"Expected D-001 block for {bad_c1}",
            )

        ex_low_rel = _DummyExecutor(books=c1_books, relayer_remaining=9, collat=114.84)
        hv_low_rel = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False, executor=ex_low_rel)
        self.assertEqual(
            check_d001_disputed_kmia_guard(norm_c1, harvester=hv_low_rel, is_maker=False),
            "D001_UMA_DISPUTED_CANDIDATE_BLOCKED",
        )

    def test_06_zero_crlf_and_permission_gate_hygiene(self) -> None:
        gate = PermissionGate()
        for rel_p in OWNED_PCL174_TRACK1_FILES:
            full_p = REPO_ROOT / rel_p
            self.assertTrue(full_p.exists(), f"Missing owned file {rel_p}")
            raw = full_p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF bytes detected in {rel_p}")
        ok_gate, violations = gate.inspect_candidate_diff(list(OWNED_PCL174_TRACK1_FILES), diff_text="")
        self.assertTrue(ok_gate, f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])

    def test_07_qa_adversarial_bucket2_anti_churn_paa_accountant_partial_fills_d001_resid_and_d006_wmo(self) -> None:
        now_ts = time.time()
        rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})

        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            acc = PAAAccountant(None, None, data_dir=tmp_p)  # type: ignore[arg-type]
            sig_json_p = tmp_p / "barbell_graduated_live_signals.json"
            sig_json_p.write_text(json.dumps({"signals": []}), encoding="utf-8")

            # ------------------------------------------------------------------
            # 1. Blocker #1: Zero self-canceling churn when Bucket-2 has 0 demand
            # ------------------------------------------------------------------
            ex_churn = _DummyExecutor(cancel_ok=True, collat=62.0)
            hv_churn = _make_harvester_stub(collat=62.0, nav=120.0, dry_run=False, executor=ex_churn)
            hv_churn._barbell_signals_path = sig_json_p
            hv_churn._directional_signals_path = tmp_p / "empty_dir_signals.jsonl"
            hv_churn._riskless_boxes_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "enable_directional_graduated_live": False,
            }
            hv_churn.pending_entry_intents = {
                f"PARK_{idx}": {
                    "trade_id": f"PARK_{idx}",
                    "inflight_key": f"IK_PARK_{idx}",
                    "entry_order_id": f"OID_PARK_{idx}",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": f"91000{idx}",
                    "token_id": TOK_YES,
                    "anchor_bid_px": 0.998,
                    "notional_usd": 18.0,
                    "posted_notional_usd": 18.0,
                    "live_maker_anchor_inflight": True,
                    "_idle_cash_parking": True,
                    "_idle_cash_parking_rewards_priority": (idx == 3),
                    "effective_velocity_bps_hr": 3.0 + idx,
                    "ts": now_ts - 1.5,
                    "expiry_ts": now_ts + 7200.0,
                }
                for idx in (1, 2, 3)
            }
            # Automatic tick call (min_bucket2_free_cash_usd=None) with 0 signals -> MUST NOT cancel!
            res_no_demand = preempt_idle_cash_parking_for_bucket2_sync(hv_churn, now_ts=now_ts)
            self.assertEqual(res_no_demand, {"evicted": [], "freed_usd": 0.0})
            self.assertEqual(ex_churn.canceled_orders, [])
            self.assertEqual(len(hv_churn.pending_entry_intents), 3)

            # Stale (>180s) or already-seen signals ALSO must not cancel!
            hv_churn._grad_tourn_seen_signal_ids = {"SIG_SEEN_1": now_ts}
            sig_json_p.write_text(
                json.dumps(
                    {
                        "signals": [
                            {"signal_id": "SIG_STALE_1", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "market_id": "920001", "emitted_ts": now_ts - 400.0},
                            {"signal_id": "SIG_SEEN_1", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "market_id": "920002", "emitted_ts": now_ts - 5.0},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            hv_churn._b2_demand_sig_file_cache = {}
            self.assertEqual(preempt_idle_cash_parking_for_bucket2_sync(hv_churn, now_ts=now_ts)["evicted"], [])
            self.assertEqual(ex_churn.canceled_orders, [])

            # Fresh unseen actionable T4C signal arrives -> automatic tick IMMEDIATELY evicts 1 non-reward parking order!
            sig_json_p.write_text(
                json.dumps(
                    {
                        "signals": [
                            {"signal_id": "SIG_FRESH_T4C", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "market_id": "920003", "emitted_ts": now_ts - 2.0}
                        ]
                    }
                ),
                encoding="utf-8",
            )
            hv_churn._b2_demand_sig_file_cache = {}
            res_with_demand = preempt_idle_cash_parking_for_bucket2_sync(hv_churn, now_ts=now_ts)
            self.assertEqual(res_with_demand["evicted"], ["IK_PARK_1"])
            self.assertEqual(ex_churn.canceled_orders, ["OID_PARK_1"])

            # Open Bucket-2 position in _grad_tourn_open_positions (un-mirrored schema: source/live_sleeve, entry_px, best_bid)
            # in EARLY_TP zone needing complement buy cash ALSO counts as actionable demand
            sig_json_p.write_text(json.dumps({"signals": []}), encoding="utf-8")
            hv_churn._b2_demand_sig_file_cache = {}
            hv_churn._last_known_collateral = 30.0
            hv_churn.live_bankroll = 30.0
            hv_churn._grad_tourn_open_positions = {
                "920099": {
                    "market_id": "920099",
                    "source": "BARBELL",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "neg_risk": False,
                    "entry_px": 0.40,
                    "best_bid": 0.62,
                    "shares": 10.0,
                }
            }
            res_tp_demand = preempt_idle_cash_parking_for_bucket2_sync(hv_churn, now_ts=now_ts)
            self.assertEqual(res_tp_demand["evicted"], ["IK_PARK_2"])

            # ------------------------------------------------------------------
            # 2. Blocker #2: Exact $0.00 PAAAccountant cash & share parity on pre-cancel partial fills
            # ------------------------------------------------------------------
            # (a) Buried intra-event sibling partial fill ($14.50 of $16.00 filled before cancel)
            books_b2 = {
                TOK_SIB: {"bids": [{"price": 0.999, "size": 300.0}, {"price": 0.998, "size": 16.03}], "asks": []},
                TOK_YES: {"bids": [{"price": 0.995, "size": 20.0}], "asks": [{"price": 0.998, "size": 40.0}]},
            }
            ex_acc1 = _DummyExecutor(
                books=books_b2,
                cancel_ok=True,
                collat=120.0,
                fill_summaries={"OID_SIB_ACC": {"matched": 14.5291, "avg_price": 0.998, "cash": 14.50}},
            )
            hv_acc1 = _make_harvester_stub(collat=120.0, nav=120.0, dry_run=False, executor=ex_acc1)
            hv_acc1.pending_entry_intents = {
                "SIB_ACC_IID": {
                    "trade_id": "SIB_ACC_IID",
                    "inflight_key": "DK_SIB_ACC",
                    "entry_order_id": "OID_SIB_ACC",
                    "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "market_id": "930101",
                    "condition_id": COND_C1,
                    "event_id": "EVT_ACC_100",
                    "event_group_key": "EVT_ID:EVT_ACC_100",
                    "token_id": TOK_SIB,
                    "anchor_bid_px": 0.998,
                    "notional_usd": 16.0,
                    "posted_notional_usd": 16.0,
                    "matched_notional_usd": 0.0,
                    "live_maker_anchor_inflight": True,
                    "ts": now_ts - 30.0,
                    "expiry_ts": now_ts + 3600.0,
                }
            }
            hv_acc1._maker_anchor_preempt_events = {"DK_SIB_ACC": threading.Event()}
            asyncio.run(
                maybe_preempt_intra_event_buried_sll_maker(
                    hv_acc1,
                    {
                        "box_id": "CHAL_ACC",
                        "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                        "event_id": "EVT_ACC_100",
                        "leg_a_market_id": "930102",
                        "leg_a_token_id": TOK_YES,
                        "deterministic_clinch_verified": True,
                        "p_model": 0.9999,
                    },
                    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                    "930102",
                    TOK_YES,
                    0.995,
                    2.0,
                    2.0,
                    120.0,
                    True,
                    True,
                    rb_gov,
                    hv_acc1.risk_config,
                    GLOBAL_GOVERNANCE_MANAGER.snapshot,
                    3600.0,
                    now_ts,
                    min_lot_shares=5,
                )
            )
            self.assertAlmostEqual(hv_acc1.live_bankroll, 105.50, places=4)
            self.assertAlmostEqual(float(hv_acc1._last_known_collateral or 0.0), 105.50, places=4)
            ok_a1, diff_a1, anom_a1 = acc.verify_accounting_integrity(
                ledger={
                    "free_cash_pusd": 105.50,
                    "open_positions": [
                        {
                            "trade_id": "SIB_ACC_IID",
                            "token_id": TOK_SIB,
                            "shares_ledger": 14.5291,
                            "shares_onchain": 14.5291,
                            "best_bid": 0.998,
                            "status": "POSITION_CONFIRMED",
                        }
                    ],
                },
                state_override={
                    "live_bankroll": hv_acc1.live_bankroll,
                    "active_positions": hv_acc1.active_positions,
                    "pending_entry_intents": hv_acc1.pending_entry_intents,
                },
            )
            self.assertEqual((ok_a1, round(diff_a1, 4), anom_a1), (True, 0.0, []))

            # (b) Bucket-2 parking preemption partial fill ($5.99 of $18.00 filled before cancel)
            ex_acc2 = _DummyExecutor(
                cancel_ok=True,
                collat=100.0,
                fill_summaries={"OID_PARK_PART": {"matched": 6.002, "avg_price": 0.998, "cash": 5.99}},
            )
            hv_acc2 = _make_harvester_stub(collat=100.0, nav=100.0, dry_run=False, executor=ex_acc2)
            hv_acc2.pending_entry_intents = {
                "IID_PARK_PART": {
                    "trade_id": "IID_PARK_PART",
                    "inflight_key": "IK_PARK_PART",
                    "entry_order_id": "OID_PARK_PART",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "930201",
                    "condition_id": COND_OTHER,
                    "event_id": "EVT_PARK_201",
                    "token_id": TOK_NO,
                    "anchor_bid_px": 0.998,
                    "notional_usd": 18.0,
                    "posted_notional_usd": 18.0,
                    "live_maker_anchor_inflight": True,
                    "_idle_cash_parking": True,
                    "ts": now_ts - 2.0,
                    "expiry_ts": now_ts + 7200.0,
                }
            }
            hv_acc2._maker_anchor_preempt_events = {"IK_PARK_PART": threading.Event()}
            ev_b2_part = preempt_idle_cash_parking_for_bucket2_sync(hv_acc2, min_bucket2_free_cash_usd=90.0, now_ts=now_ts)
            self.assertEqual(ev_b2_part["evicted"], ["IK_PARK_PART"])
            self.assertAlmostEqual(hv_acc2.live_bankroll, 94.01, places=4)
            self.assertAlmostEqual(float(hv_acc2._last_known_collateral or 0.0), 94.01, places=4)
            booked_p = hv_acc2.active_positions["IID_PARK_PART"]
            self.assertIs(booked_p.get("is_single_leg_lock"), True)
            self.assertIs(booked_p.get("hold_to_maturity_lock"), True)
            self.assertAlmostEqual(float(booked_p.get("cost_basis_usd") or 0.0), 5.99, places=4)
            self.assertAlmostEqual(float(booked_p.get("remaining_cost_basis") or 0.0), 5.99, places=4)
            ok_a2, diff_a2, anom_a2 = acc.verify_accounting_integrity(
                ledger={
                    "free_cash_pusd": 94.01,
                    "open_positions": [
                        {
                            "trade_id": "IID_PARK_PART",
                            "token_id": TOK_NO,
                            "shares_ledger": 6.002,
                            "shares_onchain": 6.002,
                            "best_bid": 0.998,
                            "status": "POSITION_CONFIRMED",
                        }
                    ],
                },
                state_override={
                    "live_bankroll": hv_acc2.live_bankroll,
                    "active_positions": hv_acc2.active_positions,
                    "pending_entry_intents": hv_acc2.pending_entry_intents,
                },
            )
            self.assertEqual((ok_a2, round(diff_a2, 4), anom_a2), (True, 0.0, []))

            # ------------------------------------------------------------------
            # 3. Blocker #3: D-001 disputed residual hold & open-position guard + D-006 WMO '$=' suffix
            # ------------------------------------------------------------------
            hv_d001 = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False)
            hv_d001._refresh_global_halt = lambda: None
            disp_cand = {
                "box_id": "S4A_DISP_RESID_TEST",
                "box_type": "COMPLETE_SET",
                "sleeve_source": "C1_BINARY_COMPLETE_SET",
                "asset": "POLITICS",
                "market_id": "940001",
                "condition_id": COND_C1,
                "leg_a_market_id": "940001",
                "leg_b_market_id": "940001",
                "leg_a_condition_id": COND_C1,
                "leg_b_condition_id": COND_C1,
                "leg_a_token_id": TOK_YES,
                "leg_b_token_id": TOK_NO,
                "leg_a_side": "YES",
                "leg_b_side": "NO",
                "leg_a_limit_price": 0.48,
                "leg_b_limit_price": 0.49,
                "leg_a_avail_shares": 20.0,
                "leg_b_avail_shares": 20.0,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "neg_risk": False,
                "umaResolutionStatus": "disputed",
                "shares": 6,
                "box_cost_net": 0.970,
                "expiry_ts": now_ts - 600.0,
            }
            resid_tids = hv_d001._register_legged_out_d1_residual(
                "S4A_DISP_RESID_TEST",
                disp_cand,
                {"token_id": TOK_YES, "matched_shares": 6.0, "residual_shares": 6.0, "price": 0.48, "orderID": "OID_DISP_L1"},
                0.0,
                0.0,
            )
            self.assertEqual(len(resid_tids), 1)
            disp_pos = hv_d001.active_positions[resid_tids[0]]
            self.assertEqual(disp_pos.get("umaResolutionStatus"), "disputed")
            self.assertEqual(disp_pos.get("uma_status"), "disputed")
            self.assertIs(disp_pos.get("hold_to_maturity_lock"), True)
            self.assertEqual(disp_pos.get("exit_order_status"), "D001_DISPUTED_HOLD")
            self.assertIsNone(disp_pos.get("pending_unwind_tag"))

            # Pre-existing open position / _grad_tourn_open_positions / intent on market_id or condition_id blocks new disputed C1 entry!
            self.assertFalse(is_verified_same_condition_disputed_c1_instant_merge(disp_cand, harvester=hv_d001, is_maker=False))
            self.assertEqual(
                check_d001_disputed_kmia_guard(disp_cand, harvester=hv_d001, is_maker=False),
                "D001_UMA_DISPUTED_CANDIDATE_BLOCKED",
            )
            hv_d001_gt = _make_harvester_stub(collat=114.84, nav=120.85, dry_run=False)
            hv_d001_gt._grad_tourn_open_positions = {"940001": {"market_id": "940001", "condition_id": COND_C1, "shares": 5.0}}
            self.assertFalse(is_verified_same_condition_disputed_c1_instant_merge(disp_cand, harvester=hv_d001_gt, is_maker=False))

            # WMO '$=' suffix and has_maintenance_flag=True are 100% vetoed (D-006)
            wmo_cand = {
                "box_id": "WS_SNIPE_WX_WMO",
                "box_type": "SINGLE_LEG_LOCK",
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "is_final": True,
                "rule_verified": True,
                "raw_metar": "METAR KJFK 141551Z 28012KT 10SM FEW045 12/01 A3012 RMK AO2 T01220011 $=",
                "leg_a_market_id": "940099",
                "expiry_ts": now_ts + 3600.0,
                "rem_sec": 3600.0,
                "box_cost_net": 0.994,
            }
            _stamp_verified_post_clinch_sll_fields(wmo_cand)
            self.assertNotIn("deterministic_clinch_verified", wmo_cand)
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(
                    {
                        **wmo_cand,
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "umaResolutionStatus": "proposed",
                    },
                    idle_cash_pct=0.95,
                    now_ts=now_ts,
                )["eligible"]
            )
            self.assertFalse(
                evaluate_sll_idle_cash_parking_envelope(
                    {
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "umaResolutionStatus": "proposed",
                        "has_maintenance_flag": True,
                        "leg_a_market_id": "940098",
                        "expiry_ts": now_ts + 3600.0,
                    },
                    idle_cash_pct=0.95,
                    now_ts=now_ts,
                )["eligible"]
            )


if __name__ == "__main__":
    unittest.main()
