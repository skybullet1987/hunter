#!/usr/bin/env python3
"""
Dominus v12.3 R0/R1 Execution Bottlenecks (B2/SP2/S2), Exchange-V3 Auto-Flip,
LP_2A Fortress Orchestrator Integration & Live P0/P1/P2 Bug-Fix Test Suite.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    infer_market_order_version,
)
from src.polymarket_research import polymarket_live_harvester as harv_mod
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_machine_gun_engine import (
    execute_negrisk_subset_convert_arb_impl,
    execute_nr3_synthetic_all_yes_overround,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    is_lp2a_fortress_intent,
    maybe_preempt_idle_carry_for_priority_r1,
    maybe_preempt_mlk1_if_bond1_starved,
    preempt_makers_for_instant_taker_arb,
    prepare_sll_stalk_guard,
    select_sll_velocity_preempt_target,
    step_v8_lp_2a_cover_floor_orchestrator,
    sync_pending_intents_on_collateral_refresh,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_r1_and_faml_daily_loss_breaker,
)


def _make_dry_harvester(td: pathlib.Path) -> PolymarketLiveHarvester:
    state_fp = td / "state.json"
    with mock.patch.object(harv_mod, "DATA_DIR", td), mock.patch.object(harv_mod, "STATE_FILE", state_fp):
        hv = PolymarketLiveHarvester(dry_run=True)
    hv.state_file = state_fp
    return hv


def _make_live_mock_executor(td: pathlib.Path) -> PolymarketLiveExecutor:
    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(td / "orders.jsonl"))
    ex.dry_run = False
    ex.is_authenticated = True
    ex.auth_mode = "AUTHENTICATED_L2"
    ex.signature_type = 3
    ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
    return ex


class TestR0R1B2SP2S2AndLP2Av123(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. B2_BARRIER_NO_LOCK Preemption Protection & Repeg Persistence
    # ------------------------------------------------------------------
    def test_01_b2_preemption_protection_and_lp2a_immunity(self) -> None:
        now_t = 1_795_500_000.0
        ev_b2 = asyncio.Event()
        ev_b1 = asyncio.Event()
        ev_lp = asyncio.Event()
        harv = SimpleNamespace(
            dry_run=False,
            active_positions={},
            pending_entry_intents={
                "int_b2": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_B2",
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "sleeve_source": "B2_BARRIER_NO_LOCK",
                    "anchor_bid_px": 0.960,  # 400 bps edge
                    "expiry_ts": now_t + 3600.0 * 4.0,  # 100 bps/hr
                    "effective_velocity_bps_hr": 100.0,
                    "ts": now_t - 1200.0,
                    "fifo_rank1_verified": False,
                    "notional_usd": 7.50,
                    "market_id": "m_b2",
                },
                "int_lp": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_LP2A",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "quote_mode": "DUAL_BUY",
                    "anchor_bid_px": 0.49,
                    "effective_velocity_bps_hr": 1.0,
                    "ts": now_t - 3600.0,
                    "notional_usd": 24.00,
                    "market_id": "m_lp",
                },
            },
            _maker_anchor_preempt_events={"K_B2": ev_b2, "K_B1": ev_b1, "K_LP2A": ev_lp},
        )
        # 1a. Lower-edge BOND1 (100 bps edge vs 400 bps B2) CANNOT preempt B2 even with high velocity!
        vel, k = select_sll_velocity_preempt_target(
            harv,
            cand_edge_hr=500.0,
            vel_mult=1.80,
            now_pe=now_t,
            cand_sleeve="BOND1_UMA_RESOLUTION_CARRY",
            cand_edge_bps=100.0,
        )
        self.assertEqual(k, "")
        self.assertEqual(vel, 0.0)

        # 1b. Passive carry with missing cand_edge_bps also CANNOT preempt B2 or LP_2A!
        _, k_none = select_sll_velocity_preempt_target(
            harv,
            cand_edge_hr=900.0,
            vel_mult=1.80,
            now_pe=now_t,
            cand_sleeve="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            cand_edge_bps=None,
        )
        self.assertEqual(k_none, "")

        # 1c. Strictly superior non-passive challenger (e.g. instant-arb/high-velocity >= 3x vel_mult) CAN preempt B2
        vel_sup, k_sup = select_sll_velocity_preempt_target(
            harv,
            cand_edge_hr=600.0,
            vel_mult=2.0,
            now_pe=now_t,
            cand_sleeve="D1_QUIET_BOOK_BOX",
            cand_edge_bps=500.0,
        )
        self.assertEqual(k_sup, "K_B2")
        self.assertAlmostEqual(vel_sup, 100.0, places=1)

        # 1d. Adding a slow BOND1 lets instant taker arb preempt BOND1 BEFORE B2 and NEVER LP_2A!
        harv.pending_entry_intents["int_b1"] = {
            "live_maker_anchor_inflight": True,
            "inflight_key": "K_B1",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "anchor_bid_px": 0.990,
            "effective_velocity_bps_hr": 20.0,
            "ts": now_t - 600.0,
            "fifo_rank1_verified": True,
            "notional_usd": 20.00,
            "market_id": "m_b1",
        }
        cnt, sel = preempt_makers_for_instant_taker_arb(
            harv,
            reason="C1_ARB",
            target_market_ids={"m_other"},
            cand_net_cost=0.970,  # 300 bps fat arb
            free_cash_hint=26.0,
            target_arb_cash_usd=45.0,
            now_ts=now_t,
        )
        self.assertEqual(cnt, 1)
        self.assertEqual(sel, {"K_B1"})
        self.assertTrue(ev_b1.is_set())
        self.assertFalse(ev_b2.is_set())
        self.assertFalse(ev_lp.is_set())

    def test_02_b2_and_sp2_repeg_persistence_and_bounded_stalk_cooldown(self) -> None:
        now_t = 1_795_501_000.0
        for sl in ("B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"):
            harv = SimpleNamespace()
            cand = {"sleeve_source": sl, "event_id": f"ev_{sl}", "expiry_ts": now_t + 1800.0}
            # Initial unstalked call: default 3 + 2 extra = 5 total repegs!
            prepare_sll_stalk_guard(
                harv, f"dk_{sl}", cand, repost_n_in=0, posted_elapsed_s=20.0,
                default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=False,
            )
            self.assertEqual(cand["_max_outbid_repegs"], 5)

            # 1st outbid (repost_n_in=1): does NOT trigger event-wide lockout
            cand1 = {"sleeve_source": sl, "event_id": f"ev_{sl}", "expiry_ts": now_t + 1800.0}
            prepare_sll_stalk_guard(
                harv, f"dk_{sl}", cand1, repost_n_in=1, posted_elapsed_s=4.0,
                default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=True,
            )
            self.assertEqual(getattr(harv, "_sll_event_stalk_until", {}), {})

            # 2nd outbid (repost_n_in=2): bounded 45s cooldown & stalk_repeg_cap=4 (not 1!)
            cand2 = {"sleeve_source": sl, "event_id": f"ev_{sl}", "expiry_ts": now_t + 1800.0}
            prepare_sll_stalk_guard(
                harv, f"dk_{sl}", cand2, repost_n_in=2, posted_elapsed_s=4.0,
                default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=True,
            )
            self.assertEqual(cand2["_max_outbid_repegs"], 4)
            stalk_vals = list(getattr(harv, "_sll_event_stalk_until", {}).values())
            self.assertEqual(len(stalk_vals), 1)
            self.assertAlmostEqual(stalk_vals[0] - now_t, 45.0, places=1)

        # Control: regular BOND1 keeps default=3 and 300s stalk lockout on 1st fast outbid
        harv_b1 = SimpleNamespace()
        cand_b1 = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "event_id": "ev_b1", "expiry_ts": now_t + 7200.0}
        prepare_sll_stalk_guard(
            harv_b1, "dk_b1", cand_b1, repost_n_in=0, posted_elapsed_s=30.0,
            default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=False,
        )
        self.assertEqual(cand_b1["_max_outbid_repegs"], 3)

    # ------------------------------------------------------------------
    # 2. SP2 & B2 Budget Unstarving + Live-Endgame Preemption (LP_2A Immune)
    # ------------------------------------------------------------------
    def test_03_sp2_b2_budget_unstarved_and_preempts_idle_carry_not_lp2a(self) -> None:
        now_t = 1_795_502_000.0
        rb = {
            "gatling_enabled": True,
            "r1_max_nav_pct": 0.03,
            "sp2_canary_clip_cap_usd": 7.50,
            "b2_canary_clip_cap_usd": 7.50,
            "seed_zero_loss_focus_bond1_pool_pct": 0.80,
        }
        gsn = {"directional": {"riskless_only_mode": True}}

        # Case A: LP_2A holds $195 (75% NAV) + MKR_LOCK1 holds $30 -> $35 free cash.
        # Previously sll_pool_rem hit $0.00 AND fast-gun reserve starved SP2/B2!
        lp2a_intents = {
            f"lp_{i}": {
                "live_maker_anchor_inflight": True,
                "inflight_key": f"K_LP_{i}",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "notional_usd": 24.375,
                "matched_notional_usd": 0.0,
                "collat_drop_usd": 0.0,
                "ts": now_t - 600.0,
            }
            for i in range(8)
        }
        harv_a = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            max_exposure=250.0,
            _current_equity_tier="SCALE",
            _is_v5_unleashed_active=lambda: True,
            active_positions={},
            pending_entry_intents={
                **lp2a_intents,
                "mlk_1": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_MLK_1",
                    "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "anchor_bid_px": 0.992,
                    "effective_velocity_bps_hr": 4.14,
                    "ask_depth_usd": 0.0,
                    "fifo_rank1_verified": True,
                    "notional_usd": 30.0,
                    "matched_notional_usd": 0.0,
                    "collat_drop_usd": 0.0,
                    "ts": now_t - 300.0,
                },
            },
            _prepost_sll_reserved_usd={},
            executor=SimpleNamespace(client=None),
        )
        for sl in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK"):
            b_ok, _, _ = compute_sll_entry_budget(
                harv_a, sl, "m_new", 260.0, True, True, rb, rb, gsn, 3600.0, now_t
            )
            self.assertGreaterEqual(b_ok, 7.0, f"{sl} should not be starved when $35 cash is free")
            self.assertLessEqual(b_ok, 7.51)

        # Case B: Free cash is only $2.00 because 2 idle MKR_LOCK1 sports bids hold $33.00 alongside LP_2A ($195)
        # SP2 must preempt ONLY idle MKR_LOCK1 (NEVER LP_2A Fortress or active positions!)
        ev_lp = asyncio.Event()
        ev_mlk1 = asyncio.Event()
        ev_mlk2 = asyncio.Event()
        ev_b2_live = asyncio.Event()
        harv_b = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            max_exposure=250.0,
            _current_equity_tier="SCALE",
            _is_v5_unleashed_active=lambda: True,
            _last_known_collateral=230.0,
            active_positions={"pos_open": {"notional_usd": 20.0, "status": "POSITION_CONFIRMED", "box_type": "SINGLE_LEG_MAKER_LOCK"}},
            pending_entry_intents={
                "lp_fortress": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_LP_FORTRESS",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "quote_mode": "DUAL_BUY",
                    "notional_usd": 195.0,
                    "matched_notional_usd": 0.0,
                    "collat_drop_usd": 0.0,
                    "ts": now_t - 900.0,
                },
                "b2_resting": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_B2_REST",
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "sleeve_source": "B2_BARRIER_NO_LOCK",
                    "anchor_bid_px": 0.960,
                    "effective_velocity_bps_hr": 50.0,
                    "ask_depth_usd": 0.0,
                    "notional_usd": 7.50,
                    "matched_notional_usd": 0.0,
                    "collat_drop_usd": 0.0,
                    "ts": now_t - 400.0,
                },
                "mlk_zero_ask": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_MLK_ZERO",
                    "sleeve": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "anchor_bid_px": 0.992,
                    "effective_velocity_bps_hr": 4.14,
                    "ask_depth_usd": 0.0,
                    "fifo_rank1_verified": True,
                    "notional_usd": 15.50,
                    "matched_notional_usd": 0.0,
                    "collat_drop_usd": 0.0,
                    "ts": now_t - 300.0,
                },
                "mlk_active_ask": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_MLK_ACT",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "anchor_bid_px": 0.990,
                    "effective_velocity_bps_hr": 35.0,
                    "ask_depth_usd": 50.0,
                    "fifo_rank1_verified": True,
                    "notional_usd": 10.00,
                    "matched_notional_usd": 0.0,
                    "collat_drop_usd": 0.0,
                    "ts": now_t - 300.0,
                },
            },
            _prepost_sll_reserved_usd={},
            _maker_anchor_preempt_events={
                "K_LP_FORTRESS": ev_lp,
                "K_B2_REST": ev_b2_live,
                "K_MLK_ZERO": ev_mlk1,
                "K_MLK_ACT": ev_mlk2,
            },
            executor=SimpleNamespace(client=None),
        )
        # Simulate victim task exiting pending_entry_intents as soon as preempt event fires
        orig_set = ev_mlk1.set

        def _on_mlk1_evict() -> None:
            orig_set()
            harv_b.pending_entry_intents.pop("mlk_zero_ask", None)

        ev_mlk1.set = _on_mlk1_evict  # type: ignore[method-assign]

        new_b, evicted = asyncio.run(
            maybe_preempt_idle_carry_for_priority_r1(
                harv_b,
                "SP2_NBA_ENDGAME_LOCK",
                "m_nba_1",
                0.965,
                2.0,
                230.0,
                True,
                True,
                rb,
                rb,
                gsn,
                1800.0,
                now_t,
                dedupe_k="SP2_NBA_1",
                min_lot_shares=5,
                cand_vel_bps=250.0,
            )
        )
        self.assertEqual(evicted, ["K_MLK_ZERO"])
        self.assertTrue(ev_mlk1.is_set())
        self.assertFalse(ev_lp.is_set(), "LP_2A Fortress MUST NEVER be preempted by SP2/B2!")
        self.assertFalse(ev_b2_live.is_set(), "Resting B2 MUST NEVER be cannibalized by SP2!")
        self.assertIn("pos_open", harv_b.active_positions)
        self.assertGreaterEqual(new_b, 7.0)

        # Case C: LP_2A immunity across _preempt_resting_maker_anchors & sync_pending_intents_on_collateral_refresh
        with tempfile.TemporaryDirectory() as td:
            hv_real = _make_dry_harvester(pathlib.Path(td))
            hv_real.dry_run = False
            ev_lp2 = asyncio.Event()
            ev_b1_2 = asyncio.Event()
            hv_real._maker_anchor_preempt_events = {"K_LP2": ev_lp2, "K_B1_2": ev_b1_2}
            hv_real.pending_entry_intents = {
                "lp_2": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_LP2",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "quote_mode": "DUAL_BUY",
                    "notional_usd": 5.0,
                    "market_id": "m_x",
                },
                "b1_2": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_B1_2",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 5.0,
                    "market_id": "m_x",
                },
            }
            self.assertTrue(is_lp2a_fortress_intent(hv_real.pending_entry_intents["lp_2"]))
            self.assertFalse(is_lp2a_fortress_intent(hv_real.pending_entry_intents["b1_2"]))
            sig = hv_real._preempt_resting_maker_anchors(reason="TEST", market_ids=None)
            self.assertEqual(sig, 1)
            self.assertFalse(ev_lp2.is_set())
            self.assertTrue(ev_b1_2.is_set())

            ev_lp2.clear()
            ev_b1_2.clear()
            sync_pending_intents_on_collateral_refresh(hv_real, 100.0, 260.0)
            self.assertFalse(ev_lp2.is_set(), "EQUITY_STEP_UP_UPSIZE must never preempt LP_2A!")
            self.assertTrue(ev_b1_2.is_set())

    # ------------------------------------------------------------------
    # 3. S2 Exchange-V3 Pre-Warm, Verified Cache Lock & Taker/Box Auto-Flip
    # ------------------------------------------------------------------
    def test_04_exchange_v3_inference_verified_lock_and_prewarm(self) -> None:
        # 3a. v12.10 BUG-02: Unversioned crypto 5m/15m candidates must NOT speculatively force V3
        # (eliminating 100% of speculative 3->2 POLY_1271 400 rejections); explicit v2/positionIds still select V3!
        for ast in ("SOL", "XRP", "DOGE", "HYPE", "BNB"):
            self.assertIsNone(
                infer_market_order_version({"asset": ast, "horizon": "5m"}),
                f"{ast} 5m without explicit V3 metadata must default to V2 (None)",
            )
            self.assertIsNone(
                infer_market_order_version({"asset": ast, "sleeve_source": "S2_EXACT_TWAP_LOCK"}),
            )
            self.assertEqual(
                infer_market_order_version({"asset": ast, "horizon": "5m", "version": "v2"}),
                3,
            )
        # Explicit Gamma version="v1" (BTC/ETH/ZEC today) stays V2!
        self.assertEqual(infer_market_order_version({"asset": "BTC", "horizon": "5m", "version": "v1"}), 2)
        self.assertEqual(infer_market_order_version({"asset": "HYPE", "horizon": "5m", "version": "v1"}), 2)
        self.assertEqual(infer_market_order_version({"version": "v2"}), 3)
        self.assertEqual(infer_market_order_version({"positionIds": ["0xabc123"]}), 3)

        # 3b. Verified cache lock: CLOB POLY_1271 auto-flip sets verified=True; non-verified hints cannot clobber it!
        with tempfile.TemporaryDirectory() as td:
            ex = _make_live_mock_executor(pathlib.Path(td))
            flipped = ex._flip_order_version_on_sig_error(
                "tok_hype_1", 2, "invalid POLY_1271 signature: signature does not match order hash"
            )
            self.assertEqual(flipped, 3)
            self.assertEqual(ex.get_token_order_version("tok_hype_1"), 3)
            # Stale metadata/repeg hint trying to set back to 2 MUST be ignored!
            self.assertEqual(ex.set_token_order_version("tok_hype_1", 2), 3)
            self.assertEqual(ex.get_token_order_version("tok_hype_1", explicit_version=2), 3)
            ex.prewarm_token_market_cache("tok_hype_1", order_version=2)
            self.assertEqual(ex.get_token_order_version("tok_hype_1"), 3)
            # Only another CLOB-verified flip (3 -> 2) can override it!
            flipped_back = ex._flip_order_version_on_sig_error(
                "tok_hype_1", 3, "invalid POLY_1271 signature: signature does not match order hash"
            )
            self.assertEqual(flipped_back, 2)
            self.assertEqual(ex.get_token_order_version("tok_hype_1"), 2)

            # 3c. _prewarm_next_candle_markets in live mode queries 19 real slugs with end_date_min & V3 order_version
            hv = _make_dry_harvester(pathlib.Path(td))
            hv.dry_run = False
            seen_urls = []
            future_iso = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()

            async def _fake_async_get(url: str, timeout: float = 3.0):
                seen_urls.append(url)
                resp = mock.MagicMock(status_code=200)
                is_btc = "btc-up-or-down" in url
                mkt = {
                    "id": f"m_{len(seen_urls)}",
                    "conditionId": f"0x{'a' * 64}",
                    "endDate": future_iso,
                    "clobTokenIds": json.dumps([f"tok_u_{len(seen_urls)}", f"tok_d_{len(seen_urls)}"]),
                    "version": "v1" if is_btc else "v2",
                }
                payload = [{"markets": [mkt]}]
                resp.content = json.dumps(payload).encode("utf-8")
                resp.json.return_value = payload
                return resp

            mock_cli = mock.MagicMock()
            mock_cli.get = mock.AsyncMock(side_effect=_fake_async_get)
            hv.executor.get_async_client = mock.MagicMock(return_value=mock_cli)
            hv._pos_market_ws = mock.MagicMock()
            hv._desired_market_ws_tokens = mock.MagicMock(return_value=[])

            asyncio.run(hv._prewarm_next_candle_markets())
            self.assertEqual(len(seen_urls), 19)
            self.assertTrue(all("end_date_min=" in u for u in seen_urls))
            self.assertTrue(any("hype-up-or-down-5m" in u for u in seen_urls))
            self.assertTrue(any("doge-up-or-down-15m" in u for u in seen_urls))
            self.assertTrue(any("bnb-up-or-down-5m" in u for u in seen_urls))
            # BTC got V2, HYPE got V3!
            btc_idx = next(i + 1 for i, u in enumerate(seen_urls) if "btc-up-or-down-5m" in u)
            hype_idx = next(i + 1 for i, u in enumerate(seen_urls) if "hype-up-or-down-5m" in u)
            self.assertEqual(hv.executor.get_token_order_version(f"tok_u_{btc_idx}"), 2)
            self.assertEqual(hv.executor.get_token_order_version(f"tok_u_{hype_idx}"), 3)

    def test_05_atomic_dominance_box_unwind_and_nr_machine_gun_v3_auto_flip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ex = _make_live_mock_executor(pathlib.Path(td))
            seen_versions = []

            def _fake_create_order(args, opts=None):
                v = getattr(opts, "version", 2) if opts is not None else 2
                seen_versions.append((args.token_id, v))
                return {"token_id": args.token_id, "version": v, "side": args.side, "price": args.price, "size": args.size}

            def _fake_post_order(signed, order_type=None, *a, **kw):
                # Token A requires V3, Token B requires V2 (tests both directions & mixed pair!)
                tok = signed["token_id"]
                ver = signed["version"]
                if tok == "TOK_V3_A" and ver != 3:
                    raise RuntimeError("invalid POLY_1271 signature: signature does not match order hash")
                if tok == "TOK_V2_B" and ver != 2:
                    return {"errorMsg": "invalid POLY_1271 signature: signature does not match order hash"}
                return {"orderID": f"oid_{tok}_v{ver}", "status": "MATCHED", "size_matched": str(signed["size"]), "takingAmount": str(signed["size"])}

            def _fake_post_orders(batch, *a, **kw):
                out = []
                for item in batch:
                    sg = getattr(item, "order", item)
                    try:
                        out.append(_fake_post_order(sg))
                    except Exception as exc:
                        out.append({"errorMsg": str(exc)})
                return out

            ex.client = SimpleNamespace(
                create_order=_fake_create_order,
                post_order=_fake_post_order,
                post_orders=_fake_post_orders,
            )
            ex.get_token_tick_size = lambda tok, **kw: 0.01  # type: ignore[method-assign]
            ex.get_token_neg_risk = lambda tok, nr=None: bool(nr)  # type: ignore[method-assign]
            ex.get_unreserved_conditional_balance = lambda tok: 100.0  # type: ignore[method-assign]
            ex.get_onchain_erc1155_balance = lambda tok: 100.0  # type: ignore[method-assign]

            # 5a. execute_atomic_dominance_box: TOK_V3_A starts at V2 -> flips 2->3 and fills; TOK_V2_B starts at V3 -> flips 3->2 and fills!
            ex.set_token_order_version("TOK_V3_A", 2)
            ex.set_token_order_version("TOK_V2_B", 3)
            res_sync = ex.execute_atomic_dominance_box(
                box_id="BOX_V3_SYNC",
                leg_a_token_id="TOK_V3_A",
                leg_a_limit_price=0.45,
                leg_a_label="A",
                leg_b_token_id="TOK_V2_B",
                leg_b_limit_price=0.50,
                leg_b_label="B",
                neg_risk=False,
                fee_rate=0.0,
                shares=10.0,
                max_box_cost_net=0.98,
                parallel_dispatch=True,
            )
            self.assertTrue(res_sync.get("success"), f"Expected sync box V3 flip success, got: {res_sync}")
            self.assertEqual(ex.get_token_order_version("TOK_V3_A"), 3)
            self.assertEqual(ex.get_token_order_version("TOK_V2_B"), 2)

            # 5b. execute_atomic_dominance_box_async with fresh tokens (2->3 flip)
            ex.set_token_order_version("TOK_V3_A", 2, verified=True)
            res_async = asyncio.run(
                ex.execute_atomic_dominance_box_async(
                    box_id="BOX_V3_ASYNC",
                    leg_a_token_id="TOK_V3_A",
                    leg_a_limit_price=0.45,
                    leg_a_label="A",
                    leg_b_token_id="TOK_V2_B",
                    leg_b_limit_price=0.50,
                    leg_b_label="B",
                    neg_risk=False,
                    fee_rate=0.0,
                    shares=10.0,
                    max_box_cost_net=0.98,
                    parallel_dispatch=True,
                )
            )
            self.assertTrue(res_async.get("success"), f"Expected async box V3 flip success, got: {res_async}")
            self.assertEqual(ex.get_token_order_version("TOK_V3_A"), 3)

            # 5c. execute_atomic_box_overround_unwind (SELL pair V3 auto-flip)
            ex.set_token_order_version("TOK_V3_A", 2, verified=True)
            res_uw = ex.execute_atomic_box_overround_unwind(
                box_id="UW_V3",
                leg_a_token_id="TOK_V3_A",
                leg_a_min_price=0.52,
                leg_b_token_id="TOK_V2_B",
                leg_b_min_price=0.52,
                neg_risk_a=False,
                neg_risk_b=False,
                shares=10.0,
            )
            self.assertTrue(res_uw.get("success"), f"Expected overround unwind V3 flip success, got: {res_uw}")
            self.assertEqual(ex.get_token_order_version("TOK_V3_A"), 3)

            # 5d. riskless_machine_gun_engine.execute_negrisk_subset_convert_arb_impl BUY NO batch + SELL YES FOK V3 flip!
            ex.set_token_order_version("TOK_V3_A", 2, verified=True)
            ex.convert_negrisk_no_positions = lambda *a, **kw: {"converted": True, "success": True, "tx_hash": "0x123"}  # type: ignore[method-assign]
            ex.get_market_book = lambda tok: {"bids": [{"price": "0.95", "size": "50"}], "asks": [{"price": "0.97", "size": "50"}]}  # type: ignore[method-assign]
            res_nr = execute_negrisk_subset_convert_arb_impl(
                ex,
                convert_id="NR_V3_1",
                neg_risk_market_id="0x" + "1" * 64,
                no_legs=[
                    {"question_index": 0, "token_id": "TOK_V3_A", "limit_price": 0.40, "fee_rate": 0.0, "fee_exponent": 1.0},
                    {"question_index": 1, "token_id": "TOK_V2_B", "limit_price": 0.45, "fee_rate": 0.0, "fee_exponent": 1.0},
                ],
                shares=10.0,
                max_no_cost_per_share=0.90,
                surviving_yes_legs=[{"yes_token": "TOK_V3_A", "fee_rate": 0.0, "fee_exponent": 1.0}],
            )
            self.assertTrue(res_nr.get("success"), f"Expected NR convert V3 flip success, got: {res_nr}")
            self.assertEqual(ex.get_token_order_version("TOK_V3_A"), 3)

            # 5e. post_maker_entry_order post-enf_tick POLY_1271 retry!
            del ex.__dict__["get_token_tick_size"]
            ex._tick_size_cache["TOK_TICK_V3"] = 0.01
            ex.set_token_order_version("TOK_TICK_V3", 2, verified=True)
            tick_v3_calls = {"n": 0}

            def _tick_then_sig_post(signed, *a, **kw):
                tick_v3_calls["n"] += 1
                if tick_v3_calls["n"] == 1:
                    raise RuntimeError("price breaks minimum tick size rule: 0.001")
                if signed["version"] != 3:
                    raise RuntimeError("invalid POLY_1271 signature: signature does not match order hash")
                return {"orderID": "oid_tick_v3", "status": "LIVE"}

            ex.client.post_order = _tick_then_sig_post
            ex.get_market_book = lambda tok: {"bids": [{"price": "0.990", "size": "50"}], "asks": [{"price": "0.996", "size": "50"}]}  # type: ignore[method-assign]
            mk_res = ex.post_maker_entry_order(
                token_id="TOK_TICK_V3", price=0.9915, notional_usd=10.0, side="BUY", neg_risk=False, max_price_ceiling=0.995
            )
            self.assertTrue(mk_res.get("success"), f"Expected tick+V3 double-retry success, got: {mk_res}")
            self.assertEqual(ex.get_token_order_version("TOK_TICK_V3"), 3)

    # ------------------------------------------------------------------
    # 4. LP_2A Orchestrator KKT Fortress Forwarding + Live Bugs #1a-d, #2, #6
    # ------------------------------------------------------------------
    def test_06_lp2a_orchestrator_forwards_fortress_fields_to_kkt(self) -> None:
        now_t = 1_795_505_000.0
        with tempfile.TemporaryDirectory() as td:
            cands_path = pathlib.Path(td) / "lp2a_cands.json"
            cands_path.write_text(
                json.dumps(
                    {
                        "updated_at_utc": datetime.fromtimestamp(now_t, tz=timezone.utc).isoformat(),
                        "candidates": [
                            {
                                "market_id": "M_FORTRESS",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "event_id": "EV_FORT",
                                "condition_id": "0x" + "a" * 64,
                                "yes_token_id": "YF1",
                                "no_token_id": "NF1",
                                "daily_pool_usd": 45.0,
                                "alpha_q_factor": 0.85,
                                "k_eff": 1200.0,
                                "competing_pool_q_upper_bound": 1000.0,
                                "our_q_min_score": 18.0,
                                "our_quote_shares": 25.0,
                                "rewards_min_size": 10.0,
                                "rewards_max_spread_cents": 3.5,
                                "bid_yes_px": 0.49,
                                "bid_no_px": 0.49,
                                "bid_sum": 0.98,
                                "worst_case_single_fill_pnl_per_share": -0.02,
                                "volume_24hr": 450.0,
                                "yes_bid_wall_3c": 2200.0,
                                "no_bid_wall_3c": 2400.0,
                                "fortress_armor_ratio": 4.88,
                                "dynamic_p_fill_scratch": 0.03,
                                "tte_hours": 180.0,
                                "market_liquidity_usd": 14000.0,
                                "market_age_hours": 120.0,
                                "cluster_key": "CAT_ECON_1",
                                "end_ts": now_t + 180.0 * 3600.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(pathlib.Path(td) / "o.jsonl"))
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=260.0,
                _v8_lp_2a_candidates_path=str(cands_path),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_enable_concave_kkt_allocation": True,
                    "v8_lp_2a_max_concurrent_slots": 8,
                    "v8_lp_2a_max_total_nav_pct": 0.75,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                },
            )
            captured_pools = []
            from src.polymarket_research import v8_profit_maximization_engines as v8e
            orig_alloc = v8e.allocate_concave_lp2a_portfolio

            def _spy_alloc(pools, **kw):
                captured_pools.extend(list(pools))
                return orig_alloc(pools, **kw)

            with mock.patch("src.polymarket_research.v8_profit_maximization_engines.allocate_concave_lp2a_portfolio", side_effect=_spy_alloc):
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_t)

            self.assertEqual(len(captured_pools), 1)
            p0 = captured_pools[0]
            self.assertEqual(p0["event_id"], "EV_FORT")
            self.assertAlmostEqual(p0["volume_24hr"], 450.0)
            self.assertAlmostEqual(p0["yes_bid_wall_3c"], 2200.0)
            self.assertAlmostEqual(p0["no_bid_wall_3c"], 2400.0)
            self.assertAlmostEqual(p0["fortress_armor_ratio"], 4.88)
            self.assertAlmostEqual(p0["dynamic_p_fill_scratch"], 0.03)
            self.assertAlmostEqual(p0["p_fill_scratch"], 0.03)
            self.assertAlmostEqual(p0["tte_hours"], 180.0)
            self.assertAlmostEqual(p0["market_liquidity_usd"], 14000.0)
            self.assertAlmostEqual(p0["market_age_hours"], 120.0)

    def test_07_lp2a_bugs_1a_1b_1c_1d_and_6_scoring_and_rotation_race(self) -> None:
        now_t = 1_795_510_000.0
        with tempfile.TemporaryDirectory() as td:
            # --- Bug #1a: Fast 2.0s retry + cond-bal cache invalidation on INSUFFICIENT_UNRESERVED_BALANCE ---
            ex1 = _make_live_mock_executor(pathlib.Path(td))
            ex1._cond_bal_sync_ts = {"Y_1A": 999999.0}
            ex1.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}  # type: ignore[method-assign]
            ex1.post_maker_exit_order = lambda tok, px, sz, **kw: {"success": False, "error": "INSUFFICIENT_UNRESERVED_BALANCE: 0 < 20"}  # type: ignore[method-assign]
            ex1.execute_unwind_order = lambda *a, **kw: {"success": False, "matched_size": 0.0}  # type: ignore[method-assign]
            pos1a = {
                "trade_id": "LP2A_1A",
                "box_id": "LP2A_1A",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "M_1A",
                "condition_id": "0x" + "1" * 64,
                "yes_token_id": "Y_1A",
                "no_token_id": "N_1A",
                "entry_shares": 20.0,
                "held_yes_shares": 20.0,
                "held_no_shares": 0.0,
                "filled_yes_shares": 0.0,
                "filled_no_shares": 0.0,
                "entry_cost_usd": 10.0,
                "notional_usd": 10.0,
                "remaining_cost_basis": 10.0,
                "credited_leg_cash_usd": 0.0,
                "tick_size": 0.01,
                "entry_ts": now_t - 5.0,
                "_lp2a_gap_recovery_since_ts": now_t - 2.0,
                "_latest_yes_book": {"_ws_ts": now_t, "bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.55", "size": "200"}]},
                "_latest_no_book": {"_ws_ts": now_t, "bids": [{"price": "0.45", "size": "200"}], "asks": [{"price": "0.65", "size": "200"}]},
            }
            harv1a = SimpleNamespace(
                dry_run=False,
                executor=ex1,
                active_positions={"LP2A_1A": pos1a},
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(td) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_enable_calm_fill_passive_merge_recovery": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                },
            )
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_r0

            with mock.patch.dict(
                _ggm_r0.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                step_v8_lp_2a_cover_floor_orchestrator(harv1a, now_ts=now_t)
                self.assertNotIn("Y_1A", ex1._cond_bal_sync_ts)
                self.assertAlmostEqual(pos1a["_lp2a_rec_retry_after_ts"] - now_t, 2.0, places=1)

                # --- Bug #1b + #1d: Wide-spread severe loss (>= 2x $1.00) stops immediately (F2) AND sets >=3600s live cooldown! ---
                uw_1b = []
                ex1.execute_unwind_order = lambda tok, size, **kw: (  # type: ignore[method-assign]
                    uw_1b.append((tok, size, kw))
                    or {"success": True, "matched_size": float(size), "taking_amount": round(float(size) * 0.35, 4), "fee_usd": 0.0}
                )
                pos1a["_latest_yes_book"] = {"_ws_ts": now_t, "bids": [{"price": "0.35", "size": "200"}], "asks": [{"price": "0.55", "size": "200"}]}
                pos1a["_lp2a_gap_recovery_since_ts"] = now_t - 46.0  # wide spread 20c, unreal loss = (0.50-0.35)*20 = $3.00 >= 2*$1.00!
                pos1a["_lp2a_rec_retry_after_ts"] = 0.0
                r_1b = step_v8_lp_2a_cover_floor_orchestrator(harv1a, now_ts=now_t)
            self.assertEqual(len(uw_1b), 1, "Bug #1b: wide-spread severe loss must hard-stop immediately!")
            self.assertEqual(len(r_1b["closed"]), 1)
            cd_1d = harv1a.__dict__.get("_v8_lp_2a_reentry_cd", {}).get("M_1A", 0.0)
            self.assertGreaterEqual(cd_1d, now_t + 3600.0 - 1.0, "Bug #1d: live loss-unwind must set >=3600s cooldown!")

            # --- Bug #1c: Transient balance lag on sub-5sh FAK does NOT detach dust or bump fail counter ---
            ex1c = _make_live_mock_executor(pathlib.Path(td))
            ex1c._cond_bal_sync_ts = {"Y_1C": 999999.0}
            ex1c.execute_unwind_order = lambda *a, **kw: {"success": False, "matched_size": 0.0, "error": "not enough balance / allowance"}  # type: ignore[method-assign]
            pos1c = {
                **pos1a,
                "trade_id": "LP2A_1C",
                "box_id": "LP2A_1C",
                "market_id": "M_1C",
                "yes_token_id": "Y_1C",
                "no_token_id": "N_1C",
                "entry_shares": 4.0,
                "held_yes_shares": 4.0,
                "held_no_shares": 0.0,
                "filled_yes_shares": 0.0,
                "filled_no_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_cash_usd": 0.0,
                "entry_cost_usd": 3.5,
                "notional_usd": 3.5,
                "remaining_cost_basis": 3.5,
                "credited_leg_cash_usd": 0.0,
                "_lp2a_gap_recovery_since_ts": now_t - 5.0,
                "_lp2a_rec_retry_after_ts": 0.0,
            }
            harv1c = SimpleNamespace(
                dry_run=False,
                executor=ex1c,
                active_positions={"LP2A_1C": pos1c},
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(td) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_gap_passive_recovery": True,
                    "v8_lp_2a_enable_calm_fill_passive_merge_recovery": True,
                    "v8_lp_2a_max_scratch_loss_usd": 1.00,
                },
            )
            step_v8_lp_2a_cover_floor_orchestrator(harv1c, now_ts=now_t)
            self.assertFalse(bool(pos1c.get("_lp2a_unsellable_dust_hold_to_expiry")))
            self.assertEqual(int(pos1c.get("_lp2a_sub_min_fak_fails") or 0), 0)
            self.assertNotIn("Y_1C", ex1c._cond_bal_sync_ts)
            self.assertAlmostEqual(pos1c["_lp2a_rec_retry_after_ts"] - now_t, 20.0, places=1)

            # --- Bug #6: One-sided are_orders_scoring (True/False) at mid=0.50 triggers NOT_SCORING evacuation! ---
            ex6 = _make_live_mock_executor(pathlib.Path(td))
            ex6.client = SimpleNamespace(are_orders_scoring=lambda _p: {"OY_6": True, "ON_6": False})
            ex6.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}  # type: ignore[method-assign]
            ex6.cancel_order = lambda oid: {"is_canceled": True, "matched": 0.0}  # type: ignore[method-assign]
            ex6.get_market_book = lambda tok: {"bids": [{"price": "0.49", "size": "500"}], "asks": [{"price": "0.51", "size": "500"}]}  # type: ignore[method-assign]
            it_y6 = {
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_S6",
                "outcome": "YES",
                "market_id": "M_6",
                "condition_id": "0x" + "6" * 64,
                "token_id": "Y_6",
                "order_id": "OY_6",
                "entry_order_id": "OY_6",
                "bid_px": 0.49,
                "posted_shares": 20.0,
                "notional_usd": 9.8,
                "entry_ts": now_t - 300.0,
                "rewards_max_spread_cents": 3.5,
                "daily_pool_usd": 30.0,
                "_lp2a_not_scoring_since_ts": now_t - 130.0,
            }
            it_n6 = {
                **it_y6,
                "outcome": "NO",
                "token_id": "N_6",
                "order_id": "ON_6",
                "entry_order_id": "ON_6",
            }
            harv6 = SimpleNamespace(
                dry_run=False,
                executor=ex6,
                active_positions={},
                pending_entry_intents={"LP2A_S6_Y": it_y6, "LP2A_S6_N": it_n6},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(td) / "none.json"),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                },
            )
            r6 = step_v8_lp_2a_cover_floor_orchestrator(harv6, now_ts=now_t)
            self.assertEqual(len(r6["closed"]), 1)
            self.assertIn("NOT_SCORING", r6["closed"][0]["close_reason"])

            # --- DUAL_BUY Orphaned leg with raced fill promotes into active_positions (never dropped!) ---
            ex_or = _make_live_mock_executor(pathlib.Path(td))
            ex_or.cancel_order = lambda oid: {"is_canceled": True, "matched": 12.0}  # type: ignore[method-assign]
            harv_or = SimpleNamespace(
                dry_run=False,
                executor=ex_or,
                active_positions={},
                pending_entry_intents={
                    "LP2A_ORPH_Y": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "lp2a_slot_id": "LP2A_ORPH",
                        "outcome": "YES",
                        "market_id": "M_ORPH",
                        "condition_id": "0x" + "9" * 64,
                        "token_id": "Y_ORPH",
                        "no_token_id": "N_ORPH",
                        "order_id": "OY_ORPH",
                        "bid_px": 0.48,
                        "posted_shares": 20.0,
                        "notional_usd": 9.6,
                        "entry_ts": now_t - 100.0,
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=150.0,
                _v8_lp_2a_candidates_path=str(pathlib.Path(td) / "none.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            step_v8_lp_2a_cover_floor_orchestrator(harv_or, now_ts=now_t)
            self.assertIn("LP2A_ORPH", harv_or.active_positions)
            self.assertAlmostEqual(harv_or.active_positions["LP2A_ORPH"]["held_yes_shares"], 12.0, places=2)

    def test_08_bug2_midday_reset_does_not_credit_prereset_lp_rewards(self) -> None:
        # 2026-11-24 14:00:00 UTC
        now_t = datetime(2026, 11, 24, 14, 0, 0, tzinfo=timezone.utc).timestamp()
        reset_midday_ts = datetime(2026, 11, 24, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        reset_yesterday_ts = datetime(2026, 11, 23, 20, 0, 0, tzinfo=timezone.utc).timestamp()

        rb_midday = {
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "faml_max_daily_loss_usd": 7.50,
            "faml_max_daily_gross_loss_usd": 12.00,
            "faml_max_daily_losses_per_sleeve": 3,
            "live_sleeve_reset_entry_ts": {"LP_2A_COVER_FLOOR_COMPLETE_SET": reset_midday_ts},
        }
        # Post-reset loss of -$8.00 MUST trip the $7.50 net DD breaker even though full-day official rewards = $6.00!
        harv = SimpleNamespace(
            dry_run=False,
            official_lp_rewards_today_usd=6.00,
            official_lp_rewards_updated_utc="2026-11-24T13:55:00Z",
            closed_positions=[
                {
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "entry_ts": reset_midday_ts + 300.0,
                    "exit_ts": now_t - 60.0,
                    "net_pnl_usd": -8.00,
                    "won": False,
                }
            ],
        )
        veto = evaluate_r1_and_faml_daily_loss_breaker(
            harv, rb_midday, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_t
        )
        self.assertIsNotNone(veto)
        self.assertIn("FAML_DAILY_LOSS_CAP_REACHED", str(veto))

        # With explicit post-reset baseline ($4.00 at reset -> $2.00 earned post-reset -> net dd = $6.00 < $7.50), allowed!
        harv.official_lp_rewards_at_reset_usd = 4.00
        veto_delta = evaluate_r1_and_faml_daily_loss_breaker(
            harv, rb_midday, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_t
        )
        self.assertIsNone(veto_delta)

        # When reset was YESTERDAY (not today_utc), full same-day rewards ($6.00) credit normally!
        delattr(harv, "official_lp_rewards_at_reset_usd")
        rb_yest = {**rb_midday, "live_sleeve_reset_entry_ts": {"LP_2A_COVER_FLOOR_COMPLETE_SET": reset_yesterday_ts}}
        veto_yest = evaluate_r1_and_faml_daily_loss_breaker(
            harv, rb_yest, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=now_t
        )
        self.assertIsNone(veto_yest)

    def test_09_s2_rtds_taker_order_version_propagation_and_dual_buy_rotation_race(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import maybe_emit_s2_live_locks

        # 9a. S2_RTDS TAKER & MAKER emit order_version=3 on HYPE/DOGE/SOL specs without explicit version=2!
        now_t = 1_795_520_000.0
        spec_hype = SimpleNamespace(
            asset="HYPE",
            horizon="5m",
            market_id="m_hype_5m",
            condition_id="0x" + "h" * 64,
            up_token="TOK_HYPE_UP",
            down_token="TOK_HYPE_DN",
            end_ts=now_t + 12.0,
            fee_rate=0.072,
            fee_exponent=1.0,
            neg_risk=False,
            twap_lookback_sec=60.0,
            order_version=3,
            title="HYPE 5m",
        )
        tkr_emits = []
        mkr_emits = []
        def _best_ask_sz(bk):
            asks = sorted(
                [(float(a["price"]), float(a["size"])) for a in (bk.get("asks") or []) if float(a.get("size", 0)) > 0],
                key=lambda r: r[0],
            )
            return asks[0] if asks else (1.0, 0.0)

        daemon = SimpleNamespace(
            _best_ask_sz=_best_ask_sz,
            emit_live_single_leg_lock_candidate=lambda **kw: (tkr_emits.append(kw) or True),
            emit_live_single_leg_maker_lock_candidate=lambda **kw: (mkr_emits.append(kw) or True),
        )
        samples = [(now_t - 50.0 + i, 25.50) for i in range(51)]
        bks_s2 = {
            "TOK_HYPE_UP": {"bids": [{"price": "0.94", "size": "50"}], "asks": [{"price": "0.96", "size": "50"}]},
            "TOK_HYPE_DN": {"bids": [{"price": "0.01", "size": "50"}], "asks": [{"price": "0.05", "size": "50"}]},
        }
        # Under live F4 config, S2 live locks remain paused; with isolated S2 enabled, HYPE propagates order_version=3
        maybe_emit_s2_live_locks(
            daemon,
            spec=spec_hype,
            k_open=24.00,
            eval_now=now_t,
            rem_sec=12.0,
            samples=samples,
            off_twap_60=25.50,
            bks_s2=bks_s2,
        )
        self.assertEqual(tkr_emits, [])
        self.assertEqual(mkr_emits, [])

        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_s2

        with mock.patch.dict(
            _ggm_s2.snapshot["riskless_boxes"],
            {"strict_pure_riskless_mode": False, "enable_s2_twap_lock_live": True, "paused_riskless_sleeves": []},
        ):
            maybe_emit_s2_live_locks(
                daemon,
                spec=spec_hype,
                k_open=24.00,
                eval_now=now_t,
                rem_sec=12.0,
                samples=samples,
                off_twap_60=25.50,
                bks_s2=bks_s2,
            )
        if tkr_emits:
            self.assertEqual(tkr_emits[0]["bk_win"]["_s2_meta"]["order_version"], 3)
            self.assertEqual(tkr_emits[0]["bk_win"]["_s2_meta"]["leg_a_order_version"], 3)
        if mkr_emits:
            self.assertEqual(mkr_emits[0]["bk_win"]["_s2_meta"]["order_version"], 3)
            self.assertEqual(mkr_emits[0]["bk_win"]["_s2_meta"]["leg_a_order_version"], 3)
        self.assertTrue(bool(tkr_emits or mkr_emits), "Expected S2_RTDS to emit at least one HYPE lock candidate")

        # 9b. DUAL_BUY Yield Rotation Raced Fill: if leg 2 fills during cancel, NEVER drop shares — promote to active_positions!
        with tempfile.TemporaryDirectory() as td:
            cands_p = pathlib.Path(td) / "cands_rot.json"
            cands_p.write_text(
                json.dumps(
                    {
                        "updated_at_utc": datetime.fromtimestamp(now_t, tz=timezone.utc).isoformat(),
                        "candidates": [
                            {
                                "market_id": "M_CHAL",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "event_id": "EV_CHAL",
                                "condition_id": "0x" + "c" * 64,
                                "yes_token_id": "YC1",
                                "no_token_id": "NC1",
                                "daily_pool_usd": 200.0,
                                "our_quote_shares": 25.0,
                                "rewards_min_size": 10.0,
                                "rewards_max_spread_cents": 3.5,
                                "competing_pool_q_upper_bound": 500.0,
                                "total_yield_usd_per_day": 12.0,
                                "conservative_lp_reward_usd_per_day": 12.0,
                                "estimated_daily_reward_usd": 12.0,
                                "bid_yes_px": 0.49,
                                "bid_no_px": 0.49,
                                "bid_sum": 0.98,
                                "worst_case_single_fill_pnl_per_share": 0.0,
                                "yes_bid_wall_3c": 2000.0,
                                "no_bid_wall_3c": 2000.0,
                                "end_ts": now_t + 7 * 86400.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex_r = _make_live_mock_executor(pathlib.Path(td))
            ex_r.get_order_fill_summary = lambda oid, _t=None: {"matched_size": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}  # type: ignore[method-assign]
            ex_r.get_market_book = lambda tok: {  # type: ignore[method-assign]
                "bids": [
                    {"price": "0.49", "size": "1000"},
                    {"price": "0.48", "size": "1000"},
                    {"price": "0.47", "size": "1000"},
                ],
                "asks": [{"price": "0.51", "size": "1000"}],
            }
            # Leg YES cancels at 0 matched; Leg NO races and fills 15 shares during rotation cancel!
            ex_r.cancel_order = lambda oid: (  # type: ignore[method-assign]
                {"is_canceled": True, "matched": 0.0}
                if oid == "OY_WEAK"
                else {"is_canceled": False, "matched": 15.0}
            )
            weak_y = {
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_WEAK_1",
                "outcome": "YES",
                "market_id": "M_WEAK",
                "condition_id": "0x" + "d" * 64,
                "token_id": "YW1",
                "order_id": "OY_WEAK",
                "entry_order_id": "OY_WEAK",
                "bid_px": 0.49,
                "posted_shares": 20.0,
                "notional_usd": 9.8,
                "entry_ts": now_t - 1200.0,
                "rewards_max_spread_cents": 3.5,
                "daily_pool_usd": 1.0,
                "_lp2a_live_est_daily_usd": 0.05,
            }
            weak_n = {
                **weak_y,
                "outcome": "NO",
                "token_id": "NW1",
                "order_id": "ON_WEAK",
                "entry_order_id": "ON_WEAK",
            }
            harv_r = SimpleNamespace(
                dry_run=False,
                executor=ex_r,
                active_positions={},
                pending_entry_intents={"LP2A_WEAK_1_Y": weak_y, "LP2A_WEAK_1_N": weak_n},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=120.0,
                _v8_lp_2a_candidates_path=str(cands_p),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_enable_yield_rotation": True,
                    "v8_lp_2a_max_concurrent_slots": 1,
                    "v8_lp_2a_max_total_nav_pct": 0.75,
                },
            )
            with mock.patch.dict(
                _ggm_s2.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                step_v8_lp_2a_cover_floor_orchestrator(harv_r, now_ts=now_t)
            self.assertIn("LP2A_WEAK_1", harv_r.active_positions, "Raced rotation fill must be promoted to active_positions!")
            self.assertAlmostEqual(harv_r.active_positions["LP2A_WEAK_1"]["held_no_shares"], 15.0, places=2)
            self.assertEqual(len(harv_r.pending_entry_intents), 0)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
