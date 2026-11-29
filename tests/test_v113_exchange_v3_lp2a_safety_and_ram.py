import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    PreSignedOrderLadderCache,
    infer_market_order_version,
    is_poly_1271_signature_error,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    maintain_alpha124_runtime_health,
    populate_v11_mode_4b_candidates_from_c1_ws,
    step_v8_lp_2a_cover_floor_orchestrator,
    step_v11_mode_4b_maker_fok_canary,
)
from src.polymarket_research.same_oracle_dominance_box import parse_twap_candle_event
from src.polymarket_research.v8_profit_maximization_engines import (
    classify_lp2a_catalyst_and_cluster,
)


class _DummyOrderArgs:
    def __init__(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


class _DummyOpts:
    def __init__(self, tick_size: str = "0.01", neg_risk: bool = False, version: int = 2) -> None:
        self.tick_size = tick_size
        self.neg_risk = neg_risk
        self.version = version


class _DummyPostOrdersArg:
    def __init__(self, order: Any = None, orderType: Any = None, deferExec: bool = True) -> None:
        self.order = order
        self.orderType = orderType
        self.deferExec = deferExec


class TestV113ExchangeV3LP2ASafetyAndRam(unittest.TestCase):
    def setUp(self) -> None:
        self._pm_data_td = tempfile.TemporaryDirectory()
        self.addCleanup(self._pm_data_td.cleanup)
        p_dir = patch("src.polymarket_research.polymarket_live_executor.POLYMARKET_DATA_DIR", Path(self._pm_data_td.name))
        p_dir.start()
        self.addCleanup(p_dir.stop)

    def test_01_infer_market_order_version_and_twap_spec_propagation(self):
        self.assertEqual(infer_market_order_version({"version": "v2", "positionIds": ["123", "124"]}), 3)
        self.assertEqual(infer_market_order_version({"version": "v1", "positionIds": None}), 2)
        self.assertEqual(infer_market_order_version({"positionIds": '["840298720222740869220192138407328911171703616905365867088436877402337968128"]'}), 3)
        self.assertTrue(is_poly_1271_signature_error("PolyApiException[status_code=400, error_message={'error': 'invalid POLY_1271 signature: signature does not match order hash'}]"))
        self.assertFalse(is_poly_1271_signature_error("not enough balance / allowance"))

        ev_v3 = {
            "title": "HYPE Up or Down 5m",
            "markets": [
                {
                    "id": "7270947",
                    "conditionId": "0xCOND_HYPE",
                    "question": "HYPE Up or Down 5m?",
                    "eventStartTime": "2026-11-23T23:00:00Z",
                    "endDate": "2026-11-23T23:05:00Z",
                    "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                    "resolutionSource": "https://data.chain.link/twap-60s-streams",
                    "clobTokenIds": ["840298720222740869220192138407328911171703616905365867088436877402337968128", "840298720222740869220192138407328911171703616905365867088436877402337968129"],
                    "positionIds": ["840298720222740869220192138407328911171703616905365867088436877402337968128", "840298720222740869220192138407328911171703616905365867088436877402337968129"],
                    "version": "v2",
                    "outcomes": ["Up", "Down"],
                    "feesEnabled": True,
                    "feeSchedule": {"rate": 0.072, "exponent": 1.0},
                }
            ],
        }
        sp_v3 = parse_twap_candle_event(ev_v3, "HYPE", "5m")
        self.assertIsNotNone(sp_v3)
        self.assertEqual(sp_v3.order_version, 3)

        ev_v1 = json.loads(json.dumps(ev_v3))
        ev_v1["markets"][0]["version"] = "v1"
        ev_v1["markets"][0]["positionIds"] = None
        sp_v1 = parse_twap_candle_event(ev_v1, "ZEC", "5m")
        self.assertIsNotNone(sp_v1)
        self.assertEqual(sp_v1.order_version, 2)

    def test_02_presigned_ladder_cache_isolates_order_version_and_evicts_on_flip(self):
        cache = PreSignedOrderLadderCache(ttl_seconds=300.0)
        cache.store_presigned_order("TOK_V3", 0.70, 10.0, {"sig": "V2_SIG"}, tick_size="0.01", neg_risk=False, order_version=2)
        cache.store_presigned_order("TOK_V3", 0.70, 10.0, {"sig": "V3_SIG"}, tick_size="0.01", neg_risk=False, order_version=3)
        self.assertEqual(cache.get_presigned_order("TOK_V3", 0.70, 10.0, tick_size="0.01", neg_risk=False, order_version=3), {"sig": "V3_SIG"})
        self.assertEqual(cache.get_presigned_order("TOK_V3", 0.70, 10.0, tick_size="0.01", neg_risk=False, order_version=2), {"sig": "V2_SIG"})

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.order_ladder_cache.store_presigned_order("TOK_FLIP", 0.65, 10.0, {"sig": "OLD_V2"}, order_version=2)
        ex._presigned_maker_repeg_cache = {("TOK_FLIP", 6500, 10, "BUY", "0.01", False, 2): (1e9, {"sig": "OLD_RP"})}
        self.assertEqual(ex.get_token_order_version("TOK_FLIP"), 2)
        ex.set_token_order_version("TOK_FLIP", 3)
        self.assertEqual(ex.get_token_order_version("TOK_FLIP"), 3)
        self.assertEqual(len(ex.order_ladder_cache), 0)
        self.assertEqual(len(ex._presigned_maker_repeg_cache), 0)

    def test_03_executor_auto_flips_v2_to_v3_on_poly_1271_signature_error(self):
        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.auth_mode = "TEST_V3"
        ex.get_token_tick_size = lambda tok, price_hint=None: 0.01
        ex.get_token_neg_risk = lambda tok, nr=None: False
        ex.get_collateral_balance = lambda: 200.0
        ex.get_unreserved_conditional_balance = lambda tok: 50.0
        ex._can_use_hot_async_bridge = lambda: False

        seen_versions: List[int] = []

        class _V3OnlyClient:
            def create_order(self, order_args, options=None):
                ver = int(getattr(options, "version", 2))
                seen_versions.append(ver)
                return {"token_id": order_args.token_id, "version": ver, "side": order_args.side}

            def post_order(self, signed, order_type=None, post_only=False, defer_exec=True):
                if signed["version"] != 3:
                    return {"errorMsg": "invalid POLY_1271 signature: signature does not match order hash"}
                return {
                    "orderID": f"OID_V3_{signed['side']}",
                    "status": "MATCHED" if not post_only else "LIVE",
                    "makingAmount": "10.0",
                    "takingAmount": "5.0",
                }

            def post_orders(self, batch_args, post_only=False, defer_exec=True):
                out = []
                for arg in batch_args:
                    s = arg.order
                    if s["version"] != 3:
                        out.append({"errorMsg": "invalid POLY_1271 signature: signature does not match order hash"})
                    else:
                        out.append({"orderID": f"OID_BATCH_V3_{s['token_id']}"})
                return out

        ex.client = _V3OnlyClient()

        with patch("src.polymarket_research.polymarket_live_executor.PartialCreateOrderOptions", _DummyOpts), patch(
            "src.polymarket_research.polymarket_live_executor.OrderArgsV2", _DummyOrderArgs
        ), patch(
            "src.polymarket_research.polymarket_live_executor.PostOrdersV2Args", _DummyPostOrdersArg
        ):
            # 1. Sync post_maker_entry_order: fails with v2, auto-flips to v3, succeeds immediately, caches v3!
            res_mkr = ex.post_maker_entry_order("TOK_HYPE_V3", 0.50, 5.05, side="BUY", neg_risk=False)
            self.assertTrue(res_mkr.get("success"), res_mkr)
            self.assertEqual(res_mkr.get("orderID"), "OID_V3_BUY")
            self.assertEqual(seen_versions, [2, 3])
            self.assertEqual(ex.get_token_order_version("TOK_HYPE_V3"), 3)

            # 2. Second post on same token uses version=3 on very first attempt (0 wasted 400 RTTs)!
            seen_versions.clear()
            res_mkr2 = ex.post_maker_entry_order("TOK_HYPE_V3", 0.50, 5.05, side="BUY", neg_risk=False)
            self.assertTrue(res_mkr2.get("success"))
            self.assertEqual(seen_versions, [3])

            # 3. Async zero-hop post_maker_entry_order_async auto-flips on fresh V3 token!
            seen_versions.clear()
            ex._can_use_native_async_post_order = lambda: True

            async def _fake_zero_hop(tok, px, sh, side, ot, create_options=None, stage=None, **kw):
                ver = int(getattr(create_options, "version", 2))
                seen_versions.append(ver)
                if ver != 3:
                    return {"post_resp": {"errorMsg": "invalid POLY_1271 signature: signature does not match order hash"}}
                return {"post_resp": {"orderID": "OID_ASYNC_V3"}, "post_ms": 12.0, "sign_ms": 0.2}

            ex._sign_and_post_async_zero_hop = _fake_zero_hop
            ex.get_token_metadata_async = lambda *a, **kw: asyncio.sleep(0)
            res_async = asyncio.run(ex.post_maker_entry_order_async("TOK_DOGE_V3", 0.55, 5.55, side="BUY", neg_risk=False))
            self.assertTrue(res_async.get("success"), res_async)
            self.assertEqual(res_async.get("orderID"), "OID_ASYNC_V3")
            self.assertEqual(seen_versions, [2, 3])
            self.assertEqual(ex.get_token_order_version("TOK_DOGE_V3"), 3)

            # 4. Batch Dual-BUY auto-flips failed V3 legs and succeeds!
            seen_versions.clear()
            res_batch = ex.post_maker_entry_orders_batch([
                {"token_id": "TOK_BATCH_Y", "price": 0.48, "size": 10.0, "side": "BUY"},
                {"token_id": "TOK_BATCH_N", "price": 0.48, "size": 10.0, "side": "BUY"},
            ])
            self.assertEqual(len(res_batch), 2)
            self.assertTrue(all(r.get("success") for r in res_batch), res_batch)
            self.assertEqual(ex.get_token_order_version("TOK_BATCH_Y"), 3)
            self.assertEqual(ex.get_token_order_version("TOK_BATCH_N"), 3)

            # 5. execute_unwind_order auto-flips V3 token immediately!
            seen_versions.clear()
            res_unw = ex.execute_unwind_order("TOK_UNW_V3", size=10.0, side="SELL", min_price=0.50, neg_risk=False, strict_fok=True)
            self.assertTrue(res_unw.get("success"), res_unw)
            self.assertEqual(seen_versions, [2, 3])
            self.assertEqual(ex.get_token_order_version("TOK_UNW_V3"), 3)

    def test_04_lp2a_unwind_before_merge_at_relayer_zero_singapore_regression(self):
        """
        Exact regression of Singapore 32C (`LP2A_LIVE_7280026`): 25sh split, 6.666667 YES filled, 0 NO filled
        -> 18.33 paired shares + 6.67 unhedged excess NO shares while Relayer V2 quota == 0.
        Must IMMEDIATELY unwind ONLY the 6.67 excess NO shares on CLOB (0 Relayer calls) on tick 1
        without waiting for Relayer merge or touching the 18.33 paired shares!
        """
        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

        now_f = 1_795_470_000.0
        ex = _FakeDualBuyExecutor(collat=205.72, rl_defer=True)
        ex.is_relayer_quota_exhausted = lambda _ts=None: ex.rl_defer
        ex._relayer_quota_reset_wall_ts = now_f + 3600.0
        books = {
            "Y_SG": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 250.0}], "asks": [{"price": 0.51, "size": 250.0}]},
            "N_SG": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 250.0}], "asks": [{"price": 0.51, "size": 250.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.015,
            "v8_lp_2a_max_scratch_loss_per_share": 0.025,
            "v8_lp_2a_max_scratch_loss_usd": 1.50,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=books, now_ts=now_f)
        try:
            h.active_positions["LP2A_LIVE_7280026"] = {
                "trade_id": "LP2A_LIVE_7280026",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "market_id": "7280026",
                "condition_id": "0xCOND_SG",
                "yes_token_id": "Y_SG",
                "no_token_id": "N_SG",
                "token_id": "Y_SG",
                "ask_yes_order_id": "",
                "ask_no_order_id": "",
                "ask_yes_px": 0.51,
                "ask_no_px": 0.51,
                "entry_shares": 25.0,
                "remaining_shares": 18.333333,
                "filled_yes_shares": 6.666667,
                "filled_yes_cash_usd": 3.40,
                "filled_no_shares": 0.0,
                "filled_no_cash_usd": 0.0,
                "merged_pair_shares": 0.0,
                "merged_pair_cash_usd": 0.0,
                "entry_cost_usd": 25.0,
                "notional_usd": 21.60,
                "remaining_cost_basis": 21.60,
                "credited_leg_cash_usd": 3.40,
                "status_note": "LP_2A_MERGE_RETRY_PENDING",
                "_lp2a_stuck_attempts": 5,
                "_lp2a_retry_after_ts": now_f + 300.0,  # backoff active from earlier Relayer=0!
                "entry_ts": now_f - 28000.0,
                "candle_expiry_ts": now_f + 86400.0,
                "neg_risk": False,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
            }

            # Tick 1 (Relayer quota == 0): MUST immediately unwind ONLY the ~6.67 excess NO shares on CLOB!
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(len(ex.unwind_calls), 1, f"Expected immediate excess unwind, got {ex.unwind_calls}")
            self.assertEqual(ex.unwind_calls[0]["token_id"], "N_SG")
            self.assertAlmostEqual(float(ex.unwind_calls[0]["size"]), 6.67, places=2)
            # Zero Relayer merge called while deferred; position is now 100% hedged (18.33 YES + 18.33 NO)
            self.assertEqual(ex.merge_calls, [])
            pos_after = h.active_positions["LP2A_LIVE_7280026"]
            self.assertAlmostEqual(float(pos_after["filled_no_shares"]), 6.67, places=2)
            self.assertEqual(pos_after["status_note"], "LP_2A_AWAITING_RELAYER_QUOTA_RESET")

            # Tick 2 (00:00 UTC Relayer reset -> quota restored): merges the 18.33 paired shares & closes cleanly!
            ex.rl_defer = False
            res2 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 3610.0)
            self.assertEqual(len(ex.merge_calls), 1)
            self.assertAlmostEqual(float(ex.merge_calls[0][1]), 18.33, places=2)
            self.assertEqual(h.active_positions, {})
            self.assertEqual(len(res2["closed"]), 1)
        finally:
            h.cleanup()

    def test_05_calm_filter_blocks_earthquake_and_fed_decision_and_yield_gated_12_pool(self):
        blk_eq, rsn_eq, _ = classify_lp2a_catalyst_and_cluster(
            "Will there be 1 earthquake of 6.5 or above magnitude?", "earthquake-6-5", strict_calm_mode=True
        )
        self.assertTrue(blk_eq, rsn_eq)
        blk_fed, rsn_fed, _ = classify_lp2a_catalyst_and_cluster(
            "Will one person dissent the December Fed decision?", "dissent-december-fed-decision", strict_calm_mode=True
        )
        self.assertTrue(blk_fed, rsn_fed)

        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

        now_f = 1_795_400_000.0
        ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        # Pool 1: Crowded $14/d pool (huge competing L2 depth -> est daily yield < $0.75/d) -> MUST SKIP
        # Pool 2: Uncrowded $14/d Wellington 21C pool (modest L2 depth -> est daily yield > $0.75/d) -> MUST ENTER
        books = {
            "Y_CROWD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 50000.0}], "asks": [{"price": 0.52, "size": 50000.0}]},
            "N_CROWD": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 50000.0}], "asks": [{"price": 0.52, "size": 50000.0}]},
            "Y_WELL": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 120.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 120.0}]},
            "N_WELL": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 120.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 120.0}]},
        }
        cands = [
            {
                "market_id": "MKT_CROWD_14",
                "condition_id": "0xC_CROWD",
                "yes_token_id": "Y_CROWD",
                "no_token_id": "N_CROWD",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 14.0,
                "rewards_min_size": 10.0,
                "rewards_max_spread_cents": 3.0,
                "our_quote_shares": 25.0,
                "end_ts": now_f + 86400.0 * 3.0,
                "question": "Will the highest temperature in Paris be 10C on Dec 1?",
                "slug": "paris-temp-10c",
                "rest_book_fresh": True,
            },
            {
                "market_id": "MKT_WELL_14",
                "condition_id": "0xC_WELL",
                "yes_token_id": "Y_WELL",
                "no_token_id": "N_WELL",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_C",
                "managed_faml_quoter": True,
                "daily_pool_usd": 14.0,
                "rewards_min_size": 10.0,
                "rewards_max_spread_cents": 3.0,
                "our_quote_shares": 25.0,
                "end_ts": now_f + 86400.0 * 3.0,
                "question": "Will the highest temperature in Wellington be 21C on Dec 1?",
                "slug": "wellington-temp-21c",
                "rest_book_fresh": True,
            },
        ]
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.75,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
            "v8_lp_2a_min_entry_midpoint": 0.22,
            "v8_lp_2a_max_entry_midpoint": 0.78,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=cands, books=books, now_ts=now_f)
        try:
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm

            with patch.dict(
                _ggm.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(res["entered"]["market_id"], "MKT_WELL_14")
        finally:
            h.cleanup()

    def test_06_dual_buy_phase_a1_refreshes_heartbeat_ts(self):
        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

        now_f = 1_795_400_000.0
        ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        books = {
            "Y_HB": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_HB": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}, {"price": 0.46, "size": 250.0}, {"price": 0.45, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cand = {
            "market_id": "MKT_HB",
            "condition_id": "0xC_HB",
            "yes_token_id": "Y_HB",
            "no_token_id": "N_HB",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
            "daily_pool_usd": 35.0,
            "rewards_min_size": 10.0,
            "rewards_max_spread_cents": 3.0,
            "our_quote_shares": 10.0,
            "end_ts": now_f + 86400.0 * 5.0,
            "question": "Will Arsenal finish top 4 in the Premier League?",
            "slug": "arsenal-top-4-epl",
            "rest_book_fresh": True,
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
            "paused_riskless_sleeves": [],
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand], books=books, now_ts=now_f)
        try:
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm

            with patch.dict(
                _ggm.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
                self.assertEqual(len(h.pending_entry_intents), 2)
                t2 = now_f + 120.0
                for bk in books.values():
                    bk["_ws_ts"] = t2
                    bk["ts"] = t2
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=t2)
                for iv in h.pending_entry_intents.values():
                    self.assertAlmostEqual(float(iv["heartbeat_ts"]), t2, places=3)
        finally:
            h.cleanup()

    def test_07_alpha124_bridge_mode_uma_cap_250_cache_bounds_and_ram_audit(self):
        d = Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        now_f = 1_795_400_000.0
        d.uma_proposed_markets = {f"m_{i}": {"id": f"m_{i}", "volume24hr": float(i)} for i in range(500)}
        d.uma_onchain_cache = {f"u_{i}": (now_f - i, {"verified": False}) for i in range(600)}
        d._last_d1_live_emit_ts = {f"d_{i}": now_f - i for i in range(2000)}
        d.closed_positions = [{"position_id": f"cp_{i}", "sleeve": "D1", "won": True} for i in range(750)]

        d._evict_stale_caches(now_ts=now_f)
        self.assertLessEqual(len(d.uma_proposed_markets), 250)
        self.assertLessEqual(len(d.uma_onchain_cache), 400)
        self.assertLessEqual(len(d._last_d1_live_emit_ts), 1500)
        self.assertLessEqual(len(d.closed_positions), 400)

        d.uma_proposed_markets = {f"m_{i}": {"id": f"m_{i}", "volume24hr": float(i)} for i in range(400)}
        maintain_alpha124_runtime_health(d, now_ts=now_f + 200.0)
        self.assertLessEqual(len(d.uma_proposed_markets), 250)

        audit = d._log_top_container_ram_audit()
        self.assertIn("top", audit)
        self.assertGreater(len(audit["top"]), 0)

    def test_08_mode_4b_ranks_high_volume_liquid_book_ahead_of_thin_book_and_relaxes_drift_to_0997(self):
        now_f = 1_795_400_000.0

        class _Mock4BHarvester:
            def __init__(self) -> None:
                self._c1_pair_by_tok = {
                    "THIN_A": {
                        "market_id": "MKT_THIN",
                        "condition_id": "0xTHIN",
                        "tok_a": "THIN_A",
                        "tok_b": "THIN_B",
                        "fee_rate": 0.0,
                        "volume_24h_usd": 5.0,
                        "expiry_ts": now_f + 86400.0,
                    },
                    "LIQ_A": {
                        "market_id": "MKT_LIQ",
                        "condition_id": "0xLIQ",
                        "tok_a": "LIQ_A",
                        "tok_b": "LIQ_B",
                        "fee_rate": 0.0,
                        "volume_24h_usd": 50000.0,
                        "expiry_ts": now_f + 86400.0,
                    },
                }
                self._ws_books = {
                    "THIN_A": {"bids": [{"price": 0.46, "size": 10.0}], "asks": [{"price": 0.51, "size": 10.0}], "_ws_ts": now_f, "ts": now_f},
                    "THIN_B": {"bids": [{"price": 0.49, "size": 10.0}], "asks": [{"price": 0.51, "size": 10.0}], "_ws_ts": now_f, "ts": now_f},
                    "LIQ_A": {"bids": [{"price": 0.47, "size": 200.0}], "asks": [{"price": 0.51, "size": 200.0}], "_ws_ts": now_f, "ts": now_f},
                    "LIQ_B": {"bids": [{"price": 0.49, "size": 200.0}], "asks": [{"price": 0.51, "size": 200.0}], "_ws_ts": now_f, "ts": now_f},
                }
                self._v8_lp_2a_books = self._ws_books
                ws_map = self._ws_books
                self._pos_market_ws = type("WS", (), {"get_book": lambda _s, tid: ws_map.get(tid)})()
                self.active_positions: Dict[str, Any] = {}
                self.pending_entry_intents: Dict[str, Any] = {}
                self._last_known_collateral = 200.0
                self.config = {
                    "riskless_boxes": {
                        "enable_mode_4b_maker_fok_canary": True,
                        "mode_4b_canary_clip_cap_usd": 15.0,
                        "mode_4b_max_concurrent_slots": 3,
                    }
                }

            def _get_live_order_book(self, tid: str):
                return self._ws_books.get(tid)

            def get_config_section(self, name: str):
                return self.config.get(name) or {}

        h = _Mock4BHarvester()
        cands = populate_v11_mode_4b_candidates_from_c1_ws(h, now_ts=now_f)
        self.assertEqual(len(cands), 2)
        # Active $50k volume book (+100 bps) MUST rank ahead of dead $5 volume book (+200 bps)!
        self.assertEqual(cands[0]["market_id"], "MKT_LIQ")
        self.assertGreater(cands[0]["fill_rank_score"], cands[1]["fill_rank_score"])

        # Verify relaxed 0.997 Leg 2 drift threshold keeps resting Leg 1 alive at 0.48 + 0.5165 = 0.9965 (still +35 bps!)
        class _Fake4BExec:
            def __init__(self) -> None:
                self.canceled: List[str] = []

            def get_order_status(self, oid: str, **kw):
                return {"status": "LIVE", "matched": 0.0, "is_open": True}

            def cancel_order(self, oid: str, **kw):
                self.canceled.append(oid)
                return {"is_canceled": True}

            def post_maker_entry_order(self, *a, **kw):
                return {"success": True, "orderID": "OID_4B", "shares": 15.0}

        ex4 = _Fake4BExec()
        h.executor = ex4
        h._ws_books["LIQ_B"] = {"bids": [{"price": 0.50, "size": 200.0}], "asks": [{"price": 0.5165, "size": 200.0}], "_ws_ts": now_f, "ts": now_f}
        h._mode_4b_active_slots = {
            "SLOT_1": {
                "slot_id": "SLOT_1",
                "market_id": "MKT_LIQ",
                "condition_id": "0xLIQ",
                "leg1_order_id": "OID_4B",
                "leg1_token_id": "LIQ_A",
                "leg2_token_id": "LIQ_B",
                "leg1_bid_px": 0.48,
                "shares": 15.0,
                "leg2_fee_rate": 0.0,
                "leg2_fee_exponent": 1.0,
                "entry_ts": now_f - 10.0,
            }
        }
        from src.polymarket_research.holistic_strategy_governance import (
            GLOBAL_GOVERNANCE_MANAGER as _ggm,
        )

        self.assertFalse(bool((_ggm.snapshot.get("riskless_boxes") or {}).get("enable_mode_4b_maker_fok_canary", False)))
        with patch.dict(_ggm.snapshot["riskless_boxes"], {"enable_mode_4b_maker_fok_canary": True, "paused_riskless_sleeves": []}):
            res_hold = step_v11_mode_4b_maker_fok_canary(h, candidates=[], now_ts=now_f)
        self.assertEqual(res_hold["active_slots"], 1)
        self.assertEqual(ex4.canceled, [])

    def test_09_lp2a_sub_min_size_dust_skips_gtc_and_sweeps_via_fak(self):
        """Sub-5-share LP_2A residual (e.g. 4.0sh London) must NEVER call post_maker_exit_order (GTC 400 spam)
        and must immediately sweep via marketable FAK sell, closing cleanly and freeing the LP slot."""
        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

        now_f = 1_795_485_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        maker_exit_calls: List[Tuple[Any, ...]] = []
        unwind_calls: List[Tuple[Any, ...]] = []

        def _forbid_gtc(tok, px, sz, **kw):
            maker_exit_calls.append((tok, px, sz))
            return {"success": False, "error": "Size lower than the minimum: 5"}

        def _fak_sweep(tok, size, side="SELL", min_price=0.01, neg_risk=None, strict_fok=False):
            unwind_calls.append((tok, size, min_price, strict_fok))
            return {"success": True, "orderID": "OID_FAK_DUST", "matched_size": float(size), "taking_amount": float(size) * 0.42, "fee_usd": 0.0}

        ex.post_maker_exit_order = _forbid_gtc
        ex.execute_unwind_order = _fak_sweep
        ex.dry_run = False

        books = {
            "Y_LON": {"best_bid": 0.56, "best_ask": 0.60, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.56, "size": 50.0}], "asks": [{"price": 0.60, "size": 50.0}]},
            "N_LON": {"best_bid": 0.42, "best_ask": 0.48, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.42, "size": 50.0}], "asks": [{"price": 0.48, "size": 50.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_enable_gap_passive_recovery": True,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_total_nav_pct": 0.50,
            "v8_lp_2a_max_scratch_loss_per_share": 0.025,
            "v8_lp_2a_max_scratch_loss_usd": 1.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=books, now_ts=now_f)
        h.dry_run = False
        h.active_positions["LP2A_DB_LON_DUST"] = {
            "trade_id": "LP2A_DB_LON_DUST",
            "box_id": "LP2A_DB_LON_DUST",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "market_id": "7247169",
            "condition_id": "0xLON",
            "yes_token_id": "Y_LON",
            "no_token_id": "N_LON",
            "ask_yes_order_id": "",
            "ask_no_order_id": "",
            "entry_shares": 25.0,
            "held_yes_shares": 0.0,
            "held_no_shares": 25.0,
            "filled_yes_shares": 0.0,
            "filled_yes_cash_usd": 0.0,
            "filled_no_shares": 21.0,
            "filled_no_cash_usd": 9.8177,
            "merged_pair_shares": 0.0,
            "merged_pair_cash_usd": 0.0,
            "entry_cost_usd": 12.25,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
            "neg_risk": True,
            "question": "Will the highest temperature in London be 7C?",
            "entry_ts": now_f - 600.0,
            "candle_expiry_ts": now_f + 36000.0,
            "daily_pool_usd": 24.0,
        }
        try:
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(maker_exit_calls, [], "Sub-5sh dust must NEVER call GTC post_maker_exit_order")
            self.assertEqual(len(unwind_calls), 1)
            self.assertAlmostEqual(unwind_calls[0][1], 4.0, places=4)
            self.assertFalse(unwind_calls[0][3], "Dust sweep must use FAK (strict_fok=False)")
            self.assertNotIn("LP2A_DB_LON_DUST", h.active_positions)
            self.assertEqual(res["active_slots"], 0)
        finally:
            h.cleanup()

    def test_10_lp2a_unsellable_sub_min_dust_detaches_slot_without_dropping_accountant_tracking(self):
        """If exchange also rejects <5sh FAK dust, detach from LP_2A slot count (active_slots=0)
        while preserving active_positions tracking for PAAAccountant and silencing 400 retry spam."""
        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor

        now_f = 1_795_485_000.0
        ex = _FakeDualBuyExecutor(collat=240.0, rl_defer=False)
        maker_exit_calls: List[Any] = []
        fak_calls: List[Any] = []

        ex.post_maker_exit_order = lambda *a, **kw: (maker_exit_calls.append(a), {"success": False, "error": "Size (1.88) lower than the minimum: 5"})[1]

        def _reject_fak(tok, size, side="SELL", min_price=0.01, neg_risk=None, strict_fok=False):
            fak_calls.append((tok, size))
            return {"success": False, "matched_size": 0.0, "error": "order invalid. Size (1.88) lower than the minimum: 5"}

        ex.execute_unwind_order = _reject_fak
        ex.dry_run = False

        books = {
            "Y_BJ": {"best_bid": 0.42, "best_ask": 0.48, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.42, "size": 50.0}], "asks": [{"price": 0.48, "size": 50.0}]},
            "N_BJ": {"best_bid": 0.52, "best_ask": 0.58, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.52, "size": 50.0}], "asks": [{"price": 0.58, "size": 50.0}]},
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_enable_gap_passive_recovery": True,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_total_nav_pct": 0.50,
            "v8_lp_2a_max_scratch_loss_per_share": 0.025,
            "v8_lp_2a_max_scratch_loss_usd": 1.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=books, now_ts=now_f)
        h.dry_run = False
        h.active_positions["LP2A_DB_BJ_DUST"] = {
            "trade_id": "LP2A_DB_BJ_DUST",
            "box_id": "LP2A_DB_BJ_DUST",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "market_id": "7247354",
            "condition_id": "0xBJ",
            "yes_token_id": "Y_BJ",
            "no_token_id": "N_BJ",
            "ask_yes_order_id": "",
            "ask_no_order_id": "",
            "entry_shares": 25.0,
            "held_yes_shares": 24.9975,
            "held_no_shares": 0.0,
            "filled_yes_shares": 23.1125,
            "filled_yes_cash_usd": 10.2653,
            "filled_no_shares": 0.0,
            "filled_no_cash_usd": 0.0,
            "merged_pair_shares": 0.0,
            "merged_pair_cash_usd": 0.0,
            "entry_cost_usd": 11.7488,
            "fee_rate": 0.01,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
            "neg_risk": True,
            "question": "Will the highest temperature in Beijing be 7C?",
            "entry_ts": now_f - 600.0,
            "candle_expiry_ts": now_f + 36000.0,
            "daily_pool_usd": 57.0,
        }
        try:
            res1 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(maker_exit_calls, [])
            self.assertEqual(len(fak_calls), 1)
            # Still tracked in active_positions for PAAAccountant exact on-chain share parity!
            self.assertIn("LP2A_DB_BJ_DUST", h.active_positions)
            self.assertTrue(h.active_positions["LP2A_DB_BJ_DUST"].get("_lp2a_unsellable_dust_hold_to_expiry"))
            self.assertEqual(h.active_positions["LP2A_DB_BJ_DUST"].get("status_note"), "LP_2A_SUB_MIN_DUST_HOLD_TO_EXPIRY")
            # Slot released immediately so fresh LP pools can enter!
            self.assertEqual(res1["active_slots"], 0)
            self.assertEqual(h.lp2a_runtime_summary["active_slots"], 0)
            # Subsequent tick within 300s must NOT spam any CLOB calls!
            t2 = now_f + 20.0
            for bk in books.values():
                bk["_ws_ts"] = t2
                bk["ts"] = t2
            res2 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=t2)
            self.assertEqual(len(fak_calls), 1, "Detached dust must stay silent during 300s backoff")
            self.assertEqual(res2["active_slots"], 0)
        finally:
            h.cleanup()

    def test_11_alpha124_hard_caps_fresh_37k_token_metadata_dicts(self):
        """Even when 3,000+ non-subscribed tokens are freshly swept (<10s old) into all 3 metadata dicts,
        _evict_stale_caches must hard-cap _token_tick_sizes, _token_tick_boundary_ts, and _ws_last_reconciled_ts <= 1500."""
        d = Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        now_f = 1_795_485_000.0
        d._ws_subscribed_tokens = {f"sub_{i}" for i in range(10)}
        d._token_tick_sizes = {f"tok_{i}": "0.01" for i in range(3000)}
        d._token_tick_boundary_ts = {f"tok_{i}": now_f - (i * 0.001) for i in range(3000)}
        d._ws_last_reconciled_ts = {f"tok_{i}": now_f - (i * 0.001) for i in range(3000)}
        for s_tok in d._ws_subscribed_tokens:
            d._token_tick_sizes[s_tok] = "0.001"
            d._token_tick_boundary_ts[s_tok] = now_f - 500.0
            d._ws_last_reconciled_ts[s_tok] = now_f - 500.0

        d._evict_stale_caches(now_ts=now_f)
        self.assertLessEqual(len(d._token_tick_sizes), 1500)
        self.assertLessEqual(len(d._token_tick_boundary_ts), 1500)
        self.assertLessEqual(len(d._ws_last_reconciled_ts), 1500)
        # All WS-subscribed tokens MUST survive eviction
        for s_tok in d._ws_subscribed_tokens:
            self.assertIn(s_tok, d._token_tick_sizes)
            self.assertIn(s_tok, d._token_tick_boundary_ts)
            self.assertIn(s_tok, d._ws_last_reconciled_ts)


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
