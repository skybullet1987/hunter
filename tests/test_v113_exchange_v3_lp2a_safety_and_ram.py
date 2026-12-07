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
        self.assertEqual(ex.get_token_order_version("TOK_UNCACHED_DEFAULT"), 2)
        ex.set_token_order_version("TOK_FLIP", 2, verified=False)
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
            # 1. Sync post_maker_entry_order: seeded stale v2 fails, auto-flips to v3, succeeds immediately, caches v3!
            ex.set_token_order_version("TOK_HYPE_V3", 2, verified=False)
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
            ex.set_token_order_version("TOK_DOGE_V3", 2, verified=False)
            res_async = asyncio.run(ex.post_maker_entry_order_async("TOK_DOGE_V3", 0.55, 5.55, side="BUY", neg_risk=False))
            self.assertTrue(res_async.get("success"), res_async)
            self.assertEqual(res_async.get("orderID"), "OID_ASYNC_V3")
            self.assertEqual(seen_versions, [2, 3])
            self.assertEqual(ex.get_token_order_version("TOK_DOGE_V3"), 3)

            # 4. Batch Dual-BUY auto-flips failed V3 legs and succeeds!
            seen_versions.clear()
            ex.set_token_order_version("TOK_BATCH_Y", 2, verified=False)
            ex.set_token_order_version("TOK_BATCH_N", 2, verified=False)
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
            ex.set_token_order_version("TOK_UNW_V3", 2, verified=False)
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

    def test_12_v2_position_manager_onchain_and_clob_balance_fallback(self):
        """Protocol V2 PositionManager (0x006F54...) tokens must be readable on-chain AND via
        get_conditional_balance fallback when CLOB /balance-allowance only inspects V1 CTF and returns '0'."""
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
        tok_v2 = "817082359392800043702228499773769554034503980429791266535696523176963997696"

        called_contracts = []

        class _FakeResp:
            def __init__(self, status_code: int, payload: dict):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        class _FakeSess:
            def __init__(self, mode: str = "v2_hit"):
                self.mode = mode

            def post(self, url, json=None, timeout=3.0):
                to_addr = str(((json or {}).get("params") or [{}])[0].get("to") or "").lower()
                called_contracts.append(to_addr)
                if self.mode == "v2_hit":
                    if to_addr == ex.POSITION_MANAGER_V2_ADDRESS.lower():
                        return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "result": hex(11_687_500)})
                    return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "result": "0x0"})
                if self.mode == "v2_rpc_err":
                    if to_addr == ex.POSITION_MANAGER_V2_ADDRESS.lower():
                        return _FakeResp(502, {"error": "rpc_timeout"})
                    return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "result": "0x0"})
                return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "result": "0x0"})

        # Case 1: uncached V2 token -> queries V1 CTF (0), falls back to V2 PositionManager -> 11.6875!
        ex._sync_session = _FakeSess("v2_hit")
        ex._order_version_cache = {}
        bal = ex.get_onchain_erc1155_balance(tok_v2)
        self.assertAlmostEqual(bal, 11.6875, places=6)
        self.assertEqual(called_contracts, [ex.CTF_ADDRESS.lower(), ex.POSITION_MANAGER_V2_ADDRESS.lower()])

        # Case 2: cached order_version == 3 -> queries V2 PositionManager FIRST in 1 RPC call!
        called_contracts.clear()
        ex._order_version_cache = {tok_v2: 3}
        bal_v3 = ex.get_onchain_erc1155_balance(tok_v2)
        self.assertAlmostEqual(bal_v3, 11.6875, places=6)
        self.assertEqual(called_contracts, [ex.POSITION_MANAGER_V2_ADDRESS.lower()])

        # Case 3: fail-closed -> if V1 returns 0x0 and V2 RPC fails, return None (NEVER false 0.0!)
        called_contracts.clear()
        ex._sync_session = _FakeSess("v2_rpc_err")
        ex._order_version_cache = {}
        self.assertIsNone(ex.get_onchain_erc1155_balance(tok_v2))

        # Case 4: get_conditional_balance falls back to V2 PositionManager when CLOB /balance-allowance returns '0'
        class _FakeClobV1Only:
            def get_balance_allowance(self, params):
                return {"balance": "0", "allowances": {}}

            def update_balance_allowance(self, params):
                return {}

        called_contracts.clear()
        ex._sync_session = _FakeSess("v2_hit")
        ex.client = _FakeClobV1Only()
        cond_bal = ex.get_conditional_balance(tok_v2)
        self.assertAlmostEqual(cond_bal, 11.6875, places=6)
        self.assertEqual(called_contracts, [ex.POSITION_MANAGER_V2_ADDRESS.lower()])

    def test_13_v2_unresolved_balance_discrepancy_reconciles_and_unhalts_at_resolution(self):
        """Exact regression for 2026-12-01 D1_WS_XRP_1796144400_77443_LEG_RESID deadlock:
        expired losing V2 position stuck in UNRESOLVED_BALANCE_DISCREPANCY must reconcile once
        V2 PositionManager balance is readable, close as MARKET_RESOLVED_LOSS, and clear risk_halt."""
        import asyncio
        import tempfile
        import time as _t
        from pathlib import Path
        from src.polymarket_research.polymarket_live_harvester import ExecutionStatus, PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            now_ts = _t.time()
            tid = "D1_WS_XRP_1796144400_77443_LEG_RESID"
            tok = "817082359392800043702228499773769554034503980429791266535696523176963997696"
            hv.active_positions[tid] = {
                "trade_id": tid,
                "box_id": "D1_WS_XRP_1796144400_77443",
                "box_type": "DOMINANCE",
                "is_dominance_box": False,
                "is_legged_out_residual": True,
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "market_id": "7477696",
                "token_id": tok,
                "target_token": "UP",
                "asset": "XRP",
                "entry_price": 0.161346,
                "entry_shares": 11.59,
                "gross_entry_shares": 11.59,
                "remaining_shares": 11.59,
                "filled_exit_shares": 0.0,
                "remaining_exit_shares": 11.59,
                "remaining_cost_basis": 1.87,
                "realized_exit_cash": 0.0,
                "notional_usd": 1.87,
                "fee_usd": 0.0157,
                "entry_fee_cash_usd": 0.0,
                "entry_fee_asset": "SHARES",
                "entry_ts": now_ts - 600.0,
                "candle_expiry_ts": now_ts - 480.0,
                "unwind_attempt_ts": now_ts - 580.0,
                "unwind_order_id": None,
                "exit_order_id": None,
                "status": ExecutionStatus.MATCHED_PENDING_SETTLEMENT,
                "inventory_reconciled": False,
                "exit_order_status": "UNRESOLVED_BALANCE_DISCREPANCY",
                "resolved_winning_outcome": "DOWN",
                "resolution_seen_at_ts": now_ts - 120.0,
            }
            hv._refresh_global_halt()
            self.assertTrue(hv.risk_halt)

            hv.executor.get_onchain_erc1155_balance = lambda _t_id: 11.6875
            hv.executor.get_conditional_balance = lambda _t_id: 11.6875
            hv.executor.get_account_fills = lambda *a, **kw: []

            asyncio.run(hv._apply_market_resolution(tid, hv.active_positions[tid], "DOWN"))
            hv._refresh_global_halt()
            self.assertNotIn(tid, hv.active_positions)
            self.assertFalse(hv.risk_halt, f"Expected global halt cleared, got {hv.global_halt_reasons}")
            self.assertTrue(any(c.get("trade_id") == tid and c.get("won") is False for c in hv.closed_positions))

    def test_14_d1_sequential_fok_blocked_live_and_v3_residual_pusd_fee(self):
        """Live config blocks sequential FOK D1 leg-outs, and V3 residuals book fee in pUSD rather than shares."""
        import json as _j
        import tempfile
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        cfg = _j.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertTrue(bool((cfg.get("riskless_boxes") or {}).get("d1_reject_sequential_fok_live", False)))

        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv.executor.client = object()
            self.assertTrue(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, {"use_parallel_d1": False}))
            self.assertFalse(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, {"use_parallel_d1": True}))
            self.assertFalse(hv._should_block_sequential_d1_live({"box_type": "BARRIER_MONO"}, {"use_parallel_d1": False}))
            cand = {
                "box_id": "D1_TEST_V3_FEE",
                "box_type": "DOMINANCE",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "asset": "XRP",
                "leg_a_market_id": "7477696",
                "leg_a_token_id": "123456789",
                "leg_b_token_id": "987654321",
                "leg_a_side": "UP",
                "leg_a_fee_rate": 0.07,
                "leg_a_fee_exponent": 1.0,
                "leg_a_order_version": 3,
                "expiry_ts": 1_800_000_000.0,
            }
            resid = {
                "token_id": "123456789",
                "matched_shares": 11.6875,
                "residual_shares": 11.6875,
                "price": 0.16,
                "unwind_outcome_unknown": False,
                "unwind_result": {"success": False, "error": "FOK_REJECT"},
            }
            tids = hv._register_legged_out_d1_residual("D1_TEST_V3_FEE", cand, resid, 0.0, 0.0)
            self.assertEqual(tids, ["D1_TEST_V3_FEE_LEG_RESID"])
            rec = hv.active_positions["D1_TEST_V3_FEE_LEG_RESID"]
            self.assertEqual(rec["entry_fee_asset"], "PUSD")
            self.assertGreater(float(rec["entry_fee_cash_usd"]), 0.0)

    def test_15_alpha124_gamma_order_version_propagation_for_b2_bond1_sp2(self):
        """Gamma `version: v2` / `positionIds` markets must propagate order_version=3 into single-leg book meta."""
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d._market_order_version_by_id = {}
        d._record_gamma_order_versions([
            {"id": "7494424", "version": "v2", "positionIds": ["111", "222"]},
            {"id": "7494425", "positionIds": ["333", "444"]},
            {"id": "6000001", "version": "v1", "clobTokenIds": '["555", "666"]'},
            {"id": "ev1", "markets": [{"id": "7494426", "version": "v2"}]},
        ])
        self.assertEqual(d._market_order_version_by_id.get("7494424"), 3)
        self.assertEqual(d._market_order_version_by_id.get("7494425"), 3)
        self.assertEqual(d._market_order_version_by_id.get("7494426"), 3)
        self.assertEqual(d._market_order_version_by_id.get("6000001"), 2)

        bk_v3 = d._enrich_single_leg_book_meta(
            {"bids": [], "asks": [], "_s2_meta": {"market_id": "7494424"}},
            market_id="7494424",
            fee_rate=0.0,
            close_ts=1_800_003_600.0,
            now_ts=1_800_000_000.0,
        )
        self.assertEqual(bk_v3["_s2_meta"]["order_version"], 3)
        self.assertEqual(bk_v3["_s2_meta"]["leg_a_order_version"], 3)

        bk_v2 = d._enrich_single_leg_book_meta(
            {"bids": [], "asks": [], "_s2_meta": {"market_id": "6000001"}},
            market_id="6000001",
            fee_rate=0.0,
            close_ts=1_800_003_600.0,
            now_ts=1_800_000_000.0,
        )
        self.assertEqual(bk_v2["_s2_meta"]["order_version"], 2)
        self.assertEqual(bk_v2["_s2_meta"]["leg_a_order_version"], 2)

    def test_16_recorder_cleanup_stale_shm_temp_files(self):
        """Dead-PID `/dev/shm/pm_fast_tick_*.tmp.*` files are cleaned up while live-PID & real snapshots remain untouched."""
        import os
        import tempfile
        from src.polymarket_research.polymarket_terminal_recorder import cleanup_stale_shm_temp_files

        with tempfile.TemporaryDirectory() as tmpd:
            td = Path(tmpd)
            dead_tick = td / "pm_fast_tick_BTC.tmp.999999999"
            dead_lead = td / "pm_lead_state_BTC.tmp.999999998"
            live_tick = td / f"pm_fast_tick_ETH.tmp.{os.getpid()}"
            real_json = td / "pm_fast_tick_BTC.json"
            for p in (dead_tick, dead_lead, live_tick, real_json):
                p.write_text("{}", encoding="utf-8")

            removed = cleanup_stale_shm_temp_files(td)
            self.assertEqual(removed, 2)
            self.assertFalse(dead_tick.exists())
            self.assertFalse(dead_lead.exists())
            self.assertTrue(live_tick.exists())
            self.assertTrue(real_json.exists())

    def test_17_execution_control_plane_global_halt_reflects_risk_halt_and_reasons(self):
        """UnifiedExecutionCoordinator oversight snapshot must reflect `risk_halt` / `global_halt_reasons` in `global_halt`."""
        from types import SimpleNamespace
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator

        hv = SimpleNamespace(
            live_bankroll=210.30,
            _last_known_collateral=210.30,
            total_account_equity=210.30,
            reconciled_nav_usd=210.30,
            current_equity_tier="HYPER_GROWTH",
            risk_halt=True,
            global_halt_reasons=["ONCHAIN_SHARES_BELOW_LEDGER:TEST"],
            active_positions={},
            pending_entry_intents={},
            _pending_order_ids={},
        )
        cp = UnifiedExecutionCoordinator(hv)
        snap = cp.build_oversight_snapshot(rb_cfg={})
        self.assertTrue(snap["risk_halt"])
        self.assertTrue(snap["global_halt"])
        self.assertEqual(snap["global_halt_reasons"], ["ONCHAIN_SHARES_BELOW_LEDGER:TEST"])

        hv.risk_halt = False
        hv.global_halt_reasons = []
        snap2 = cp.build_oversight_snapshot(rb_cfg={})
        self.assertFalse(snap2["risk_halt"])
        self.assertFalse(snap2["global_halt"])
        self.assertEqual(snap2["global_halt_reasons"], [])

    def test_18_profit_orchestrator_prefers_fresher_local_state_over_stale_remote_snapshot(self):
        """When `sync_remote=False`, fresher local `live_harvester_state.json` must beat stale `last_remote_kraken_snapshot.json`."""
        import json as _j
        import tempfile
        from src.paa_os.profit_orchestrator import DominusOptimizationSupervisor
        from src.paa_os.task_db import PAATaskDB

        with tempfile.TemporaryDirectory() as tmpd:
            td = Path(tmpd)
            data_dir = td / "data" / "polymarket"
            ops_dir = td / "ops" / "autonomy"
            state_dir = ops_dir / "state"
            (data_dir / "paa").mkdir(parents=True, exist_ok=True)
            state_dir.mkdir(parents=True, exist_ok=True)

            (state_dir / "last_remote_kraken_snapshot.json").write_text(
                _j.dumps({
                    "queried_at_utc": "2026-11-18T12:00:00+00:00",
                    "live_bankroll": 271.27,
                    "total_account_equity": 271.27,
                    "active_positions": {},
                    "user_units": {"polymarket-live-harvester.service": "inactive"},
                }),
                encoding="utf-8",
            )
            (data_dir / "live_harvester_state.json").write_text(
                _j.dumps({
                    "updated_at_utc": "2026-12-01T18:00:00+00:00",
                    "live_bankroll": 210.30166,
                    "total_account_equity": 210.30166,
                    "reconciled_nav_usd": 210.30166,
                    "risk_halt": False,
                    "active_positions": {},
                    "closed_positions": [],
                }),
                encoding="utf-8",
            )
            db = PAATaskDB(data_dir / "paa" / "paa.db")
            sup = DominusOptimizationSupervisor(repo_root=td, autonomy_dir=ops_dir, data_dir=data_dir, db=db)
            rep = sup.run_supervision_pass(sync_remote=False)
            self.assertEqual(rep["telemetry_source"], "local_workspace_telemetry")
            self.assertAlmostEqual(float(rep["financial_metrics_live_only"]["free_cash_pusd"]), 210.30166, places=4)
            self.assertEqual(rep["new_events_emitted_count"], 0)

    def test_19_infer_market_order_version_v1_beats_position_ids(self):
        """Gamma `version: v1` with backfilled `positionIds` (e.g. market 7370215) MUST return 2, avoiding 3->2 POLY_1271 retries."""
        self.assertEqual(
            infer_market_order_version({
                "id": "7370215",
                "version": "v1",
                "positionIds": ["871419552017505332930884977091832586093375470808362601901910477416012185600"],
            }),
            2,
        )
        self.assertEqual(
            infer_market_order_version({"id": "7494424", "version": "v2", "positionIds": ["111", "222"]}),
            3,
        )
        self.assertEqual(
            infer_market_order_version({"positionIds": ["111", "222"]}),
            3,
        )

    def test_20_full_throttle_checkpoint_compacts_historical_cycle_reports(self):
        """Historical cycle_reports persisted to checkpoint_state.json strip heavy portfolio/class-C blobs while preserving telemetry."""
        from src.polymarket_research.full_throttle_pipeline import FullThrottlePipeline

        bloated = {
            "cycle_index": 3747,
            "cycle_type": "FAST_CYCLE",
            "timestamp_utc": "2026-12-01T18:53:30Z",
            "cycle_wall_time_sec": 85.656,
            "rss_mib": 177.43,
            "token_poll_plan": {"total_selected_tokens": 381, "extra_huge_list": ["x"] * 500},
            "universe_coverage": {"fresh_l2_book_tokens_this_cycle": 381, "other": 99},
            "opportunity_summary": {"total_candidates_evaluated": 570, "class_counts": {"CLASS_A": 0, "CLASS_C": 45}},
            "dormant_store": {"active_dormant_count": 1200, "closest_near_misses": [{"a": 1}] * 50},
            "stage_timings_ms": {"DISCOVER": 838.95},
            "portfolio_allocation": {"huge_blob": ["y"] * 2000},
            "top_class_c_opportunities": [{"huge": "z" * 500}] * 15,
        }
        compact = FullThrottlePipeline._compact_cycle_report_for_history(bloated)
        self.assertNotIn("portfolio_allocation", compact)
        self.assertNotIn("top_class_c_opportunities", compact)
        self.assertEqual(compact["token_poll_plan"]["total_selected_tokens"], 381)
        self.assertEqual(compact["universe_coverage"]["fresh_l2_book_tokens_this_cycle"], 381)
        self.assertEqual(compact["opportunity_summary"]["total_candidates_evaluated"], 570)
        self.assertEqual(compact["dormant_store"]["active_dormant_count"], 1200)

    def test_21_sll_dust_outbid_filter_ignores_8usd_penny_jumper(self):
        """Bug A: $8.31 penny-jumper above posted_px must NOT trigger REPEG/BURIED when _outbid_queue_ahead_usd=15.0."""
        from src.polymarket_research.riskless_protocol_v2_expansion import eval_sll_live_book_poll

        bk_opp = {"bids": [{"price": "0.02", "size": "200"}], "asks": [{"price": "0.03", "size": "200"}]}
        bk_dust = {
            "bids": [{"price": "0.973", "size": "8.54"}, {"price": "0.972", "size": "600.0"}],
            "asks": [{"price": "0.985", "size": "100.0"}],
            "minimum_tick_size": "0.001",
        }
        cand = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "p_model": 0.992,
            "min_maker_edge": 0.004,
            "_outbid_queue_ahead_usd": 15.0,
            "_max_outbid_repegs": 4,
        }
        act_d, px_d, buried_d, _ = eval_sll_live_book_poll(
            bk_opp, bk_dust, cand, 0.972, 0.94, 0.985, 0.06, 0.001, True, False, 0, 350.0, 35.0, 0.0, None
        )
        self.assertEqual(act_d, "OK")
        self.assertIsNone(px_d)
        self.assertIsNone(buried_d)

        # Genuine competitive bid ($24.33 > $15.00) DOES trigger REPEG
        bk_real = {
            "bids": [{"price": "0.973", "size": "25.0"}, {"price": "0.972", "size": "600.0"}],
            "asks": [{"price": "0.985", "size": "100.0"}],
            "minimum_tick_size": "0.001",
        }
        act_r, px_r, _, _ = eval_sll_live_book_poll(
            bk_opp, bk_real, cand, 0.972, 0.94, 0.985, 0.06, 0.001, True, False, 0, 350.0, 35.0, 0.0, None
        )
        self.assertEqual(act_r, "REPEG")
        self.assertAlmostEqual(float(px_r), 0.974, places=4)

    def test_22_sll_stalk_cap_disables_extra_repegs(self):
        """Bug B: once prepare_sll_stalk_guard marks stalk/strike, _fast_rotate_extra_repegs=5 MUST NOT bypass stalk_repeg_cap."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            eval_sll_live_book_poll,
            prepare_sll_stalk_guard,
        )

        hv = SimpleNamespace(
            _sll_stalk_strikes={"DK_STALK_1": (2, 1_800_000_000.0)},
            _sll_event_stalk_until={},
            _last_known_collateral=210.0,
            live_bankroll=210.0,
            total_account_equity=210.0,
            active_positions={},
            pending_entry_intents={},
        )
        cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.999,
            "min_maker_edge": 0.002,
            "_fast_rotate_extra_repegs": 5,
            "_outbid_queue_ahead_usd": 15.0,
        }
        prepare_sll_stalk_guard(
            hv, "DK_STALK_1", cand, 1, 5.0, 3, 45.0, 1_800_000_010.0, is_outbid_now=True, buried_since_mono=None
        )
        self.assertTrue(cand.get("_stalk_capped_active"))
        self.assertEqual(cand.get("_max_outbid_repegs"), 1)
        bk_opp = {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}]}
        bk_win = {"bids": [{"price": "0.994", "size": "50.0"}], "asks": [{"price": "0.998", "size": "50.0"}], "minimum_tick_size": "0.001"}
        act, px, _, _ = eval_sll_live_book_poll(
            bk_opp, bk_win, cand, 0.993, 0.94, 0.996, 0.01, 0.001, True, False, 1, 350.0, 30.0, 0.0, None
        )
        self.assertNotEqual(act, "REPEG", f"Stalk cap=1 must block repost_n_in=1 despite extra_repegs=5, got {act} {px}")

    def test_23_sll_r1_per_market_busy_cap_and_control_plane_prepost_dict(self):
        """Telemetry 1 & 2: B2 open notional honors R1 clip cap in is_market_busy_for_scaling, and control plane sums _prepost_sll_reserved_usd dict."""
        from types import SimpleNamespace
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            is_d1_dedupe_blocked,
            is_market_busy_for_scaling,
        )

        hv = SimpleNamespace(
            live_bankroll=210.30,
            _last_known_collateral=210.30,
            total_account_equity=210.30,
            reconciled_nav_usd=210.30,
            active_positions={
                "B2_POS_1": {
                    "trade_id": "B2_POS_1",
                    "market_id": "7441307",
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "notional_usd": 8.86,
                    "remaining_cost_basis": 8.86,
                    "hold_to_maturity_lock": True,
                    "inventory_reconciled": True,
                    "status": "OPEN",
                }
            },
            pending_entry_intents={},
            _pending_order_ids={},
            _prepost_sll_reserved_usd={"intent_a": 12.5, "intent_b": 7.5},
            _d1_async_reserved_usd=0.0,
            _seen_d1_box_keys={"DK_B2_7441307"},
            _seen_d1_box_ts={"DK_B2_7441307": 1_800_000_000.0},
        )
        self.assertTrue(is_market_busy_for_scaling(hv, "7441307"))
        self.assertTrue(is_d1_dedupe_blocked(hv, "DK_B2_7441307", "", ["7441307"], 1_800_000_030.0))

        cp = UnifiedExecutionCoordinator(hv)
        res = cp.total_reserved_buy_cash_usd()
        self.assertAlmostEqual(float(res["R0_PURE"]), 20.0, places=4)

    def test_21_idle_harvester_runs_control_plane_snapshot_and_orphan_sweeper(self):
        """When active_positions is empty, check_resolutions_and_manage_positions MUST still write execution_control_plane_status.json and sweep stale untracked orphans."""
        import asyncio
        import json
        import tempfile
        import time
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            cp_path = Path(td) / "execution_control_plane_status.json"
            canceled = []

            class _FakeExec:
                auth_mode = "AUTHENTICATED_L2"

                def get_open_orders(self):
                    old_ts = time.time() - 120.0
                    return [
                        {"id": "0xtracked_bond1", "asset_id": "tok_a", "side": "BUY", "price": "0.993", "original_size": "31", "created_at": old_ts},
                        {"id": "0xstale_orphan", "asset_id": "tok_b", "side": "BUY", "price": "0.50", "original_size": "10", "created_at": old_ts},
                    ]

                def cancel_order(self, oid):
                    canceled.append(oid)
                    return {"success": True, "outcome": "CANCELED"}

            h = object.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h.state_file = st_path
            h.active_positions = {}
            h.pending_entry_intents = {
                "BOND1_INTENT": {
                    "market_id": "7338409",
                    "token_id": "tok_a",
                    "entry_order_id": "0xtracked_bond1",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 30.783,
                }
            }
            h.executor = _FakeExec()
            h.live_bankroll = 210.30
            h._last_known_collateral = 210.30
            h.total_account_equity = 210.30
            h.reconciled_nav_usd = 210.30
            h.current_equity_tier = "HYPER_GROWTH"
            h.risk_halt = False
            h.global_halt = False
            h.global_halt_reasons = []
            h._last_cp_snapshot_ts = 0.0
            h._last_idle_clob_cache_mono = time.monotonic()  # skip 5s cache helper
            h._refresh_global_halt = MagicMock()
            h.control_plane = UnifiedExecutionCoordinator(h)
            h._pre_split_gun = SimpleNamespace(tick=lambda *a, **kw: asyncio.sleep(0))

            asyncio.run(h.check_resolutions_and_manage_positions())

            self.assertTrue(cp_path.exists(), "Idle check_resolutions_and_manage_positions must write execution_control_plane_status.json")
            snap = json.loads(cp_path.read_text(encoding="utf-8"))
            self.assertEqual(snap["schema"], "dominus_execution_control_plane_v1")
            self.assertEqual(snap["pending_intents_count"], 1)
            self.assertEqual(snap["tracked_order_ids_count"], 1)
            self.assertEqual(canceled, ["0xstale_orphan"])
            self.assertEqual(snap["rolling_health"]["orphans_canceled_total"], 1)

    def test_22_collect_all_tracked_order_ids_covers_dual_buy_mode4b_presplit_and_maker_tp(self):
        """collect_all_tracked_order_ids MUST protect Dual-Buy (order_id_yes/no), Mode 4B, Pre-Split, and maker_tp_order_id from orphan sweeps."""
        from types import SimpleNamespace
        from src.polymarket_research.execution_control_plane import collect_all_tracked_order_ids

        h = SimpleNamespace(
            active_positions={
                "p1": {
                    "market_id": "m1",
                    "token_id": "t1",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "maker_tp_order_id": "0xmaker_tp",
                }
            },
            pending_entry_intents={
                "lp2a_db": {
                    "market_id": "m2",
                    "yes_token_id": "ty",
                    "no_token_id": "tn",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "order_id_yes": "0xdb_yes",
                    "order_id_no": "0xdb_no",
                },
                "both_keys": {
                    "market_id": "m3",
                    "token_id": "t3",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "order_id": "0xoid_a",
                    "entry_order_id": "0xoid_b",
                },
            },
            _mode_4b_active_slots={
                "s4b": {"market_id": "m4", "leg1_token_id": "t4", "leg1_order_id": "0xmode4b_leg1"}
            },
            pre_split_inventory_state={
                "market_id": "m5",
                "up_token_id": "tup",
                "down_token_id": "tdn",
                "up_ask_oid": "0xps_up",
                "dn_ask_oid": "0xps_dn",
            },
            _domain_b_state={},
        )
        tracked = collect_all_tracked_order_ids(h)
        for expected_oid in ("0xmaker_tp", "0xdb_yes", "0xdb_no", "0xoid_a", "0xoid_b", "0xmode4b_leg1", "0xps_up", "0xps_dn"):
            self.assertIn(expected_oid, tracked)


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
