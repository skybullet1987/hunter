"""
Deterministic unit and replay verification suite for v7 MS-Shedding upgrades
(latency shedding + adverse-selection / toxic-quote / dead-scan compute shedding).
"""

import asyncio
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

from src.polymarket_research.net_alpha_opportunity_engine import (
    fast_evaluate_pre_sign_net_alpha_gate,
    rank_microbatch_with_ms_shedding,
)
from src.polymarket_research.polymarket_live_executor import (
    FastV2OrderSigner,
    PolymarketLiveExecutor,
    _align_subcent_fok_buy_quote,
    quantize_fok_buy_leg_size,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketPerpsLeadLagStream,
    PolymarketShardedClobMarketWsTracker,
    PolymarketUserWsCache,
)
from src.polymarket_research.riskless_machine_gun_engine import PreSplitInventoryGun
from src.polymarket_research.v7_ms_shedding_engine import (
    BudgetCooldownShedder,
    PreSignDeadOpportunityShedder,
    ToxicFlowPreCancelController,
    can_shed_resting_order,
    run_ms_shedding_counterfactual_replay,
)


class TestV7WsFastPathAndPerpsVelocity(unittest.TestCase):
    def test_l1_bbo_numeric_callback_and_snapshot_guard(self) -> None:
        tok_g = "11111111111111111"
        numeric_events = []
        tracker = PolymarketClobMarketWsTracker(
            on_numeric_book_change=lambda aid, bk_num: numeric_events.append((aid, bk_num)),
        )
        tracker.set_desired_tokens([tok_g])
        tracker._ws_connected = True
        tracker._connected_since_mono = time.monotonic() - 1.0
        tracker._last_ws_rx_mono = time.monotonic()

        # Before initial snapshot, incremental best_bid_ask must NOT materialize a partial book
        tracker.process_ws_payload(
            json.dumps(
                {
                    "event_type": "best_bid_ask",
                    "asset_id": tok_g,
                    "best_bid": "0.49",
                    "best_ask": "0.51",
                }
            )
        )
        self.assertIsNone(tracker.get_l1_bbo(tok_g, max_age_sec=2.0))
        self.assertIsNone(tracker.get_book(tok_g, max_age_sec=2.0))

        # Apply snapshot + incremental price_change and assert exact O(1) L1 BBO parity
        tracker.process_ws_payload(
            json.dumps(
                {
                    "event_type": "book",
                    "asset_id": tok_g,
                    "bids": [{"price": "0.48", "size": "25.0"}, {"price": "0.47", "size": "40.0"}],
                    "asks": [{"price": "0.50", "size": "30.0"}, {"price": "0.52", "size": "50.0"}],
                }
            )
        )
        tracker.process_ws_payload(
            json.dumps(
                {
                    "event_type": "price_change",
                    "asset_id": tok_g,
                    "price_changes": [
                        {"asset_id": tok_g, "side": "BUY", "price": "0.49", "size": "18.5"},
                        {"asset_id": tok_g, "side": "SELL", "price": "0.50", "size": "22.0"},
                    ],
                }
            )
        )

        bbo = tracker.get_l1_bbo(tok_g, max_age_sec=2.0)
        self.assertEqual(bbo, (0.49, 18.5, 0.50, 22.0))
        bk = tracker.get_book(tok_g, max_age_sec=2.0)
        self.assertIsNotNone(bk)
        self.assertAlmostEqual(float(bk["bids"][0]["price"]), 0.49)
        self.assertAlmostEqual(float(bk["asks"][0]["price"]), 0.50)
        self.assertGreaterEqual(len(numeric_events), 2)
        self.assertEqual(numeric_events[-1][0], tok_g)
        self.assertEqual(numeric_events[-1][1]["bids_num"][0], (0.49, 18.5))

    def test_sharded_tracker_routing_and_pruning(self) -> None:
        tok_a = "22222222222222221"
        tok_b = "33333333333333331"
        cb_hits = []
        sharded = PolymarketShardedClobMarketWsTracker(
            num_shards=2,
            on_numeric_book_change=lambda aid, bk_num: cb_hits.append(aid),
        )
        sharded.set_desired_tokens([tok_a, tok_b])
        for t in sharded._shards:
            t._ws_connected = True
            t._connected_since_mono = time.monotonic() - 1.0
            t._last_ws_rx_mono = time.monotonic()

        sharded.process_ws_payload(
            json.dumps(
                [
                    {
                        "event_type": "book",
                        "asset_id": tok_a,
                        "bids": [{"price": "0.41", "size": "12"}],
                        "asks": [{"price": "0.43", "size": "15"}],
                    },
                    {
                        "event_type": "book",
                        "asset_id": tok_b,
                        "bids": [{"price": "0.57", "size": "20"}],
                        "asks": [{"price": "0.58", "size": "25"}],
                    },
                ]
            )
        )
        self.assertEqual(sharded.get_l1_bbo(tok_a, max_age_sec=2.0), (0.41, 12.0, 0.43, 15.0))
        self.assertEqual(sharded.get_l1_bbo(tok_b, max_age_sec=2.0), (0.57, 20.0, 0.58, 25.0))
        self.assertEqual(set(cb_hits), {tok_a, tok_b})

        # Pruning removed token clears _l1_bbo cleanly (D-010 bounded RSS)
        sharded.set_desired_tokens([tok_a])
        self.assertIsNotNone(sharded.get_l1_bbo(tok_a, max_age_sec=2.0))
        self.assertIsNone(sharded.get_l1_bbo(tok_b, max_age_sec=2.0))

    def test_perps_sub20ms_velocity_and_harvester_adverse_preempt_preserves_d001_and_locked(self) -> None:
        adverse_events = []
        perps = PolymarketPerpsLeadLagStream(
            on_adverse_tick=lambda asset, vel_bps, mid, ts_s: adverse_events.append((asset, vel_bps, mid)),
            adverse_trigger_bps=4.5,
            adverse_trigger_window_ms=25.0,
        )
        t_base = time.time()
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99999.0, "bestAsk": 100001.0, "timestamp": (t_base - 0.015) * 1000.0})
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99909.0, "bestAsk": 99911.0, "timestamp": (t_base - 0.002) * 1000.0})

        vel_20ms = perps.get_adverse_velocity_bps("BTC", window_ms=20.0, now_ts=t_base)
        self.assertIsNotNone(vel_20ms)
        self.assertLess(vel_20ms, -7.0)
        self.assertEqual(len(adverse_events), 1)
        self.assertEqual(adverse_events[0][0], "BTC")

        hv = PolymarketLiveHarvester(dry_run=True)
        ev_exposed = asyncio.Event()
        ev_safe_down = asyncio.Event()
        ev_kmia = asyncio.Event()
        ev_locked = asyncio.Event()
        hv._maker_anchor_preempt_events = {
            "ik_exposed": ev_exposed,
            "ik_down_safe": ev_safe_down,
            "ik_kmia": ev_kmia,
            "ik_locked": ev_locked,
        }
        hv._maker_anchor_preempt_reasons = {}
        hv.pending_entry_intents = {
            "id_exposed": {
                "inflight_key": "ik_exposed",
                "market_id": "88001",
                "asset": "BTC",
                "direction": "UP",
                "live_maker_anchor_inflight": True,
            },
            "id_down_safe": {
                "inflight_key": "ik_down_safe",
                "market_id": "88002",
                "asset": "BTC",
                "direction": "DOWN",
                "live_maker_anchor_inflight": True,
            },
            "id_kmia": {
                "inflight_key": "ik_kmia",
                "market_id": "6707503",
                "asset": "BTC",
                "direction": "UP",
                "live_maker_anchor_inflight": True,
            },
            "id_locked": {
                "inflight_key": "ik_locked",
                "market_id": "88004",
                "asset": "BTC",
                "direction": "UP",
                "is_locked_box": True,
                "live_maker_anchor_inflight": True,
            },
        }
        signaled = hv._on_perps_adverse_tick("BTC", -9.0, 99910.0, t_base)
        self.assertEqual(signaled, 1)
        self.assertTrue(ev_exposed.is_set())
        self.assertFalse(ev_safe_down.is_set())
        self.assertFalse(ev_kmia.is_set())
        self.assertFalse(ev_locked.is_set())


class TestV7ExecutorBatchAndSubcentAlignment(unittest.IsolatedAsyncioTestCase):
    def test_aff1_subcent_fok_alignment_rescues_09890_without_breaking_quantizer(self) -> None:
        # Strict 2-decimal quantizer invariant must stay intact
        self.assertEqual(quantize_fok_buy_leg_size(25.0, 0.995, round_up=False), 24.0)
        self.assertEqual(quantize_fok_buy_leg_size(25.0, 0.993, round_up=False), 20.0)
        self.assertEqual(quantize_fok_buy_leg_size(6.0, 0.9890, round_up=False), 0.0)

        # #7 live AFF1 bug: $6.92 @ $0.9890 -> quantizer gave 0.0 -> bounded aligner steps +$0.001 to $0.9900 -> 6.0 shares
        book = {"asks": [{"price": "0.989", "size": "7.0"}, {"price": "0.990", "size": "15.0"}]}

        def _fake_sweep(bk, cap_usd, *, side="BUY", max_acceptable_price=0.99, return_legs=True, fee_rate=0.0, fee_exponent=1.0):
            lvls = [l for l in bk["asks"] if float(l["price"]) <= max_acceptable_price + 1e-9]
            tot_sh = sum(float(l["size"]) for l in lvls)
            vwap = float(lvls[0]["price"])
            return True, vwap, tot_sh, max_acceptable_price, 0.0, lvls

        aligned = _align_subcent_fok_buy_quote(
            _fake_sweep,
            book,
            raw_cap_usd=6.92,
            worst_acceptable_px=0.9890,
            max_price_ceiling=0.9920,
            shares_to_buy=0.0,
            sweep_shares=7.0,
            min_order_shares=5.0,
            eff_f_rate=0.0,
            eff_f_exp=1.0,
        )
        self.assertIsNotNone(aligned)
        cand_px, q_k, p_vwap, *_ = aligned
        self.assertEqual(cand_px, 0.99)
        self.assertEqual(q_k, 6.0)
        self.assertLessEqual(p_vwap, 0.992)

        # Strict safety bound: if ceiling < 0.9900, never step above ceiling
        blocked = _align_subcent_fok_buy_quote(
            _fake_sweep,
            book,
            raw_cap_usd=6.92,
            worst_acceptable_px=0.9890,
            max_price_ceiling=0.9895,
            shares_to_buy=0.0,
            sweep_shares=7.0,
            min_order_shares=5.0,
            eff_f_rate=0.0,
            eff_f_exp=1.0,
        )
        self.assertIsNone(blocked)

    def test_fast_signer_batch_salts_and_bounded_gamma_cache(self) -> None:
        signer = FastV2OrderSigner.__new__(FastV2OrderSigner)
        salt_seq = iter([1001, 1002])
        signer.create_order = lambda args_i, opts_i=None: {
            "token_id": args_i["token_id"],
            "price": args_i["price"],
            "size": args_i["size"],
            "salt": next(salt_seq),
        }
        specs = [
            ({"token_id": "t1", "price": 0.45, "size": 10.0, "side": "BUY"}, None),
            ({"token_id": "t2", "price": 0.53, "size": 10.0, "side": "BUY"}, None),
        ]
        orders = signer.sign_orders_batch_fast(specs)
        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0]["salt"], 1001)
        self.assertEqual(orders[1]["salt"], 1002)

        # Verify _gamma_cid_map and _gamma_cid_neg_until stay strictly bounded (D-010)
        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.client = MagicMock()
        ex.client.get_clob_market_info.return_value = {"fd": {"r": 0.0, "e": 1.0}}
        ex._gamma_cid_map = {f"tok_{i}": f"0xcid_{i}" for i in range(2150)}
        ex._gamma_cid_neg_until = {f"tok_{i}": time.monotonic() + 30.0 for i in range(2150)}
        ex._sync_session = MagicMock()
        ex._sync_session.get.return_value = MagicMock(status_code=200, content=b"{}", json=lambda: {})
        self.assertEqual(ex.get_market_fee_params("999001", "tok_new_missing"), (0.0, 1.0))
        self.assertLessEqual(len(ex._gamma_cid_neg_until), 2048)

    async def test_cancel_orders_batch_async_and_round11_reservation_invariants(self) -> None:
        import types

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.client = types.SimpleNamespace(
            get_order=lambda oid: {"status": "CANCELED", "size_matched": "0", "original_size": "8"}
        )

        uws = PolymarketUserWsCache(api_key="k", api_secret="s", api_passphrase="p")
        uws._connected = True
        uws._connected_since_mono = time.monotonic() - 2.0
        uws._last_rx_mono = time.monotonic()
        uws._seeded_since_connect = True
        ex._user_ws_cache = uws

        # Inject WS state: oid_filled already MATCHED; oid_lag has no WS terminal frame yet
        uws.process_ws_payload(
            [
                {
                    "event_type": "order",
                    "id": "oid_filled",
                    "asset_id": "tok_f",
                    "status": "MATCHED",
                    "original_size": "10",
                    "size_matched": "10",
                }
            ]
        )
        ex.reservation_records["oid_filled"] = {"token_id": "tok_f", "shares": 10.0, "status": "ACTIVE"}
        ex.reservation_records["oid_lag"] = {"token_id": "tok_l", "shares": 8.0, "status": "ACTIVE"}

        ex._can_use_native_async_post_order = lambda: True
        ex._encode_fast_l2_request = lambda path, body_obj, method="POST": ({"POLY-HMAC": "ok"}, b"[]")

        async def _fake_async_req(method, path, headers, body_bytes, *, timeout_sec=1.5):
            return {"canceled": ["oid_filled", "oid_lag"], "not_canceled": {}}, 200, 1.8

        ex._exec_hot_async_request = _fake_async_req

        res_map = await ex.cancel_orders_batch_async(
            ["oid_filled", "oid_lag"],
            ws_confirm_timeout_sec=0.005,
            defer_unconfirmed_proof=True,
            token_ids_by_oid={"oid_filled": "tok_f", "oid_lag": "tok_l"},
        )
        # Round-11 P1-09 invariant: FILLED order never releases reservation even if cancel list names it
        self.assertEqual(res_map["oid_filled"].outcome, "FILLED")
        self.assertFalse(res_map["oid_filled"].is_canceled)
        self.assertEqual(ex.reservation_records["oid_filled"]["status"], "ACTIVE")

        # Unconfirmed deferred cancel keeps reservation locked as PENDING_CANCEL_PROOF
        self.assertEqual(res_map["oid_lag"].outcome, "CANCELED")
        self.assertIn("oid_lag", ex.reservation_records)
        self.assertEqual(ex.reservation_records["oid_lag"]["status"], "PENDING_CANCEL_PROOF")


class TestV7SheddingControllersAndMicrobatch(unittest.IsolatedAsyncioTestCase):
    def test_presign_shedder_and_microbatch_ranker(self) -> None:
        shedder = PreSignDeadOpportunityShedder(default_max_book_age_ms=250.0)
        b_shedder = BudgetCooldownShedder(max_entries=128, default_ttl_sec=12.0)

        # KMIA hard veto (D-001)
        kmia_dec = shedder.evaluate_two_leg_box(
            (0.45, 20.0, 0.46, 20.0, 5.0),
            (0.45, 20.0, 0.46, 20.0, 5.0),
            market_meta={"market_id": "6707503"},
        )
        self.assertTrue(kmia_dec.shed)
        self.assertEqual(kmia_dec.reason, "D001_KMIA_QUARANTINED")

        # Crossed book veto
        crossed_dec = shedder.evaluate_two_leg_box(
            (0.52, 20.0, 0.49, 20.0, 5.0),
            (0.45, 20.0, 0.47, 20.0, 5.0),
        )
        self.assertTrue(crossed_dec.shed)
        self.assertEqual(crossed_dec.reason, "CROSSED_BOOK_GARBAGE")

        # Stale WS book veto
        stale_dec = shedder.evaluate_two_leg_box(
            (0.47, 20.0, 0.48, 20.0, 420.0),
            (0.47, 20.0, 0.48, 20.0, 5.0),
        )
        self.assertTrue(stale_dec.shed)
        self.assertEqual(stale_dec.reason, "STALE_WS_BOOK")

        # Budget cooldown lifecycle: skip -> shed -> early release when cash grows -> capital freed
        b_shedder.record_skip("BOX_WAIT_CASH", "INSUFFICIENT_MAKER_BOX_BUDGET", required_usd=18.0, ttl_sec=10.0)
        self.assertEqual(b_shedder.should_shed("BOX_WAIT_CASH", free_cash_usd=12.0), "INSUFFICIENT_MAKER_BOX_BUDGET")
        self.assertIsNone(b_shedder.should_shed("BOX_WAIT_CASH", free_cash_usd=22.0))
        b_shedder.record_skip("SLOT_FULL", "MAX_CONCURRENT_BOXES_REACHED", ttl_sec=10.0)
        cleared = b_shedder.notify_capital_freed(new_free_cash_usd=25.0, clear_slot_caps=True)
        self.assertGreaterEqual(cleared, 1)
        self.assertIn("SLOT_FULL", b_shedder._last_cleared_keys)
        self.assertIsNone(b_shedder.should_shed("SLOT_FULL", free_cash_usd=25.0))

        # Gate + Microbatch ranking
        opps = [
            {
                "market_id": "6707502",
                "dedupe_key": "K_KMIA",
                "book_a": (0.48, 20.0, 0.49, 20.0, 4.0),
                "book_b": (0.48, 20.0, 0.49, 20.0, 4.0),
                "hold_hours": 0.25,
            },
            {
                "market_id": "9001",
                "dedupe_key": "K_SLOW",
                "book_a": (0.48, 25.0, 0.49, 25.0, 4.0),
                "book_b": (0.48, 25.0, 0.49, 25.0, 4.0),
                "hold_hours": 4.0,
            },
            {
                "market_id": "9002",
                "dedupe_key": "K_FAST",
                "book_a": (0.48, 25.0, 0.49, 25.0, 4.0),
                "book_b": (0.48, 25.0, 0.49, 25.0, 4.0),
                "hold_hours": 0.25,
            },
        ]
        gate_fast = fast_evaluate_pre_sign_net_alpha_gate(
            opps[2], book_a=opps[2]["book_a"], book_b=opps[2]["book_b"], shedder=shedder
        )
        self.assertTrue(gate_fast["pass"])
        self.assertAlmostEqual(gate_fast["est_net_edge_bps"], 200.0, places=1)

        ranked, stats = rank_microbatch_with_ms_shedding(opps, shedder=shedder, budget_shedder=b_shedder)
        self.assertEqual(stats["kept"], 2)
        self.assertEqual(stats["shed_reasons"].get("D001_KMIA_DISPUTED_QUARANTINE"), 1)
        self.assertEqual(ranked[0]["dedupe_key"], "K_FAST")

    async def test_toxic_flow_precancel_controller_protects_d001_and_locked_boxes(self) -> None:
        perps = PolymarketPerpsLeadLagStream()
        t_now = time.time()
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99999.0, "bestAsk": 100001.0, "timestamp": (t_now - 0.015) * 1000.0})
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99909.0, "bestAsk": 99911.0, "timestamp": (t_now - 0.002) * 1000.0})

        ctrl = ToxicFlowPreCancelController()
        kmia_ok, kmia_why = can_shed_resting_order({"market_id": "6707503", "order_id": "0xk"})
        self.assertFalse(kmia_ok)
        self.assertEqual(kmia_why, "D001_KMIA_DISPUTED_QUARANTINE")

        d_locked = ctrl.evaluate_quote(
            {"order_id": "oid_lock", "market_id": "77001", "asset": "BTC", "side": "BUY", "direction": "UP", "is_locked_box": True, "posted_px": 0.62},
            perps_stream=perps,
            now_ts=t_now,
        )
        self.assertFalse(d_locked.should_shed)
        self.assertEqual(d_locked.action, "KEEP")

        d_tox = ctrl.evaluate_quote(
            {"order_id": "oid_tox", "market_id": "77002", "asset": "BTC", "side": "BUY", "direction": "UP", "posted_px": 0.62, "tick_size": 0.01},
            perps_stream=perps,
            book_own=(0.62, 20.0, 0.63, 20.0, 4.0),
            now_ts=t_now,
        )
        self.assertTrue(d_tox.should_shed)
        self.assertEqual(d_tox.action, "CANCEL")

        canceled_ids = []

        class _FakeBatchExec:
            async def cancel_orders_batch_async(self, oids, **_kw):
                canceled_ids.extend(oids)
                return {o: {"is_canceled": True, "outcome": "CANCELED"} for o in oids}

        res = await ctrl.shed_exposed_quotes_async(
            _FakeBatchExec(),
            [
                {"order_id": "oid_kmia", "market_id": "6707502", "asset": "BTC", "side": "BUY", "direction": "UP", "posted_px": 0.90},
                {"order_id": "oid_lock2", "market_id": "77001", "asset": "BTC", "side": "BUY", "direction": "UP", "inventory_backed_completion": True, "posted_px": 0.60},
                {"order_id": "oid_tox2", "market_id": "77003", "asset": "BTC", "side": "BUY", "direction": "UP", "posted_px": 0.62},
            ],
            perps_stream=perps,
            now_ts=t_now,
        )
        self.assertEqual(canceled_ids, ["oid_tox2"])
        self.assertEqual(res["shed_order_ids"], ["oid_tox2"])
        self.assertEqual(res["shed_count"], 1)
        self.assertEqual(res["evaluated"], 3)
        self.assertTrue(res["cancel_results"]["oid_tox2"]["is_canceled"])


class TestV7HarvesterEvtCapShedderAndMachineGun(unittest.IsolatedAsyncioTestCase):
    async def test_harvester_evt_cap_shed_cache_avoids_redundant_19k_scans(self) -> None:
        hv = PolymarketLiveHarvester(dry_run=True)
        hv.dry_run = False
        hv.executor.dry_run = False
        hv._startup_reconciled = True
        hv.active_positions = {
            "POS_WX1": {
                "market_id": "66001",
                "status": "OPEN",
                "asset": "WEATHER",
                "title": "High temperature in London on Nov 15?",
                "event_group_key": "WEATHER:LONDON:2026-11-15",
                "notional_usd": 12.0,
            }
        }
        hv._last_known_collateral = 47.38
        hv._global_halt_reasons = lambda: []
        hv._reconciling_market_ids = lambda: set()
        hv.enforce_paused_riskless_sleeves = False

        cand = {
            "box_id": "EVT_SHED_TEST_1",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "leg_a_market_id": "66002",
            "leg_a_condition_id": "0xcond_evt_1",
            "leg_a_token_id": "11111111111111111",
            "leg_a_opp_token_id": "22222222222222222",
            "leg_a_side": "YES",
            "asset": "WEATHER",
            "title": "High temperature in London on Nov 15?",
            "event_group_key": "WEATHER:LONDON:2026-11-15",
            "anchor_bid_px": 0.985,
            "box_cost_net": 0.985,
            "p_model": 0.9995,
            "expiry_ts": time.time() + 1800.0,
            "ts_unix": time.time(),
            "dedupe_key": "DK_EVT_1",
        }
        calls = 0
        import src.polymarket_research.riskless_protocol_v2_expansion as rp2
        import src.polymarket_research.stage_c_zero_loss_velocity as sc

        orig_fn = rp2.check_per_event_concentration_cap
        orig_lkg = sc.load_alpha124_graduation_maps_with_lkg_cache
        try:
            def _wrapped_evt_cap(*args, **kwargs):
                nonlocal calls
                calls += 1
                return False, "EVENT_CONCENTRATION_CAP_REACHED:LONDON", 0.0, "WEATHER:LONDON:2026-11-15"

            rp2.check_per_event_concentration_cap = _wrapped_evt_cap
            sc.load_alpha124_graduation_maps_with_lkg_cache = lambda *a, **kw: (
                {
                    "BOND1_UMA_RESOLUTION_CARRY": {"closed": 12, "wins": 12, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 3.5},
                    "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "wins": 12, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0},
                },
                {},
                None,
            )
            r1 = await hv.maybe_execute_graduated_single_leg_maker_lock(cand)
            r2 = await hv.maybe_execute_graduated_single_leg_maker_lock({**cand, "box_id": "EVT_SHED_TEST_2", "dedupe_key": "DK_EVT_2"})
            self.assertEqual(r1["reason"], "EVENT_CONCENTRATION_CAP_REACHED:LONDON")
            self.assertEqual(r2["reason"], "EVENT_CONCENTRATION_CAP_REACHED:LONDON")
            self.assertEqual(calls, 1)

            # Mutating collateral invalidates state signature and re-evaluates cleanly
            hv._last_known_collateral = 263.86
            r3 = await hv.maybe_execute_graduated_single_leg_maker_lock({**cand, "box_id": "EVT_SHED_TEST_3", "dedupe_key": "DK_EVT_3"})
            self.assertEqual(calls, 2)
            self.assertEqual(r3["reason"], "EVENT_CONCENTRATION_CAP_REACHED:LONDON")
        finally:
            rp2.check_per_event_concentration_cap = orig_fn
            sc.load_alpha124_graduation_maps_with_lkg_cache = orig_lkg

    async def test_machine_gun_batch_cancel_and_toxic_ask_precancel(self) -> None:
        class _DummyGunExecutor:
            def __init__(self):
                self.batch_canceled = []
                self.posted = []
                self.released = []
                self.client = MagicMock()
                self.client._mock_children = None

            async def cancel_orders_batch_async(self, oids, **_kw):
                self.batch_canceled.append(list(oids))
                return {o: {"outcome": "CANCELED", "is_canceled": True, "matched": 0.0} for o in oids}

            def get_order_fill_summary(self, oid, tid):
                return {"matched": 0.0, "avg_price": 0.0, "cash": 0.0}

            def release_inventory(self, reservation_id=None):
                self.released.append(reservation_id)

            async def get_market_book_async(self, token_id):
                return {"bids": [{"price": "0.49", "size": "20"}], "asks": [{"price": "0.51", "size": "20"}]}

            def post_maker_exit_order(self, token_id, side, price, size, **_kw):
                oid = f"ask_{token_id}_{price}"
                self.posted.append((token_id, price, size))
                return {"order_id": oid}

        ex = _DummyGunExecutor()
        gun = PreSplitInventoryGun()
        perps = PolymarketPerpsLeadLagStream()
        t_now = time.time()
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99999.0, "bestAsk": 100001.0, "timestamp": (t_now - 0.015) * 1000.0})
        perps.process_ws_frame({"symbol": "BTC-PERP", "bestBid": 99909.0, "bestAsk": 99911.0, "timestamp": (t_now - 0.002) * 1000.0})

        hv = MagicMock()
        hv.dry_run = False
        hv.active_positions = {}
        hv._perps_leadlag_ws = perps
        hv._pos_market_ws = None
        hv.save_state = MagicMock()

        st = {
            "market_id": "95001",
            "condition_id": "0xcond_mg_1",
            "asset": "BTC",
            "up_token_id": "tok_mg_up",
            "down_token_id": "tok_mg_dn",
            "up_rem": 10.0,
            "dn_rem": 10.0,
            "paired_shares": 10.0,
            "open_spot": 100000.0,
            "expiry_ts": t_now + 600.0,
            "up_ask_oid": "old_up_oid",
            "up_ask_px": 0.50,
            "dn_ask_oid": "old_dn_oid",
            "dn_ask_px": 0.52,
        }
        ft = {"timestamp_unix": t_now, "spot_price": 100000.0}
        res = await gun._supervise_active_inventory(
            hv,
            ex,
            st,
            t_now,
            lambda _a: ft,
            snap={"enable_pre_split_dual_maker_asks": False},
            dir_snap={"riskless_only_mode": True},
        )
        self.assertEqual(res, "SUPERVISED")
        self.assertEqual(ex.batch_canceled, [["old_up_oid", "old_dn_oid"]])
        self.assertEqual(set(ex.released), {"old_up_oid", "old_dn_oid"})


class TestV7DeterministicCounterfactualReplay(unittest.TestCase):
    def test_counterfactual_replay_determinism_lift_and_263_86_live_nav_tier(self) -> None:
        r1 = run_ms_shedding_counterfactual_replay(
            seed=20261115,
            events_per_track=400,
            tier_capitals_usd=(49.07, 150.0, 263.86, 500.0),
        )
        r2 = run_ms_shedding_counterfactual_replay(
            seed=20261115,
            events_per_track=400,
            tier_capitals_usd=(49.07, 150.0, 263.86, 500.0),
        )
        self.assertEqual(r1, r2)
        self.assertTrue(r1["invariants"]["d001_kmia_untouched"])
        self.assertTrue(r1["invariants"]["d005_riskless_only_zero_loss"])
        self.assertTrue(r1["invariants"]["cloudflare_http11_keepalive"])

        t1 = r1["track1_maker_queue_capture"]
        self.assertLess(t1["v7_ms_shedding_latency_ms"]["p50"], t1["baseline_latency_ms"]["p50"] * 0.50)
        self.assertGreater(t1["capture_rate_lift_mult"], 10.0)

        t2 = r1["track2_riskless_box_sweep_and_cpu_shedding"]
        self.assertGreater(t2["dead_scans_shed_count"], 100)
        self.assertLess(t2["dead_scan_cpu_us_v7"]["p95"], t2["dead_scan_cpu_us_baseline"]["p50"] * 0.02)

        t3 = r1["track3_adverse_selection_toxic_shedding"]
        self.assertGreater(t3["v7_toxic_fill_avoidance_rate"], 0.90)
        self.assertGreater(t3["toxic_fills_prevented"], 100)
        self.assertGreater(t3["toxic_drag_saved_bps"], 10000.0)

        tiers = r1["capital_tier_profit_impact"]
        for k in ("$49.07", "$150.00", "$263.86", "$500.00"):
            self.assertIn(k, tiers)
            self.assertGreater(tiers[k]["v7_net_after_host_day_usd"], tiers[k]["baseline_net_after_host_day_usd"])
            self.assertGreater(tiers[k]["v7_net_after_host_day_usd"], 0.0)


class TestV7BoostPreDeployFixes(unittest.TestCase):
    def test_riskless_protocol_valid_ask_sh_reads_real_ask_rows(self) -> None:
        import tempfile
        from src.polymarket_research.alpha_124_shadow_daemon import extract_best_bid
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            emit_single_leg_maker_lock_cand_impl,
        )

        class _StubDaemon:
            single_scan = False

            def __init__(self) -> None:
                self._last_d1_live_emit_ts = {}
                self._token_tick_sizes = {}

            def _can_emit_zero_loss_math_live(self, *args, **kwargs) -> bool:
                return True

        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            stub = _StubDaemon()
            bk_opp = {
                "bids": [{"price": "0.001", "size": "100.0"}],
                "asks": [{"price": "0.005", "size": "100.0"}],
            }
            # 12 real ask shares >= 5.0 must NOT be dropped as 0.0 due to float list bug:
            bk_active_asks = {
                "bids": [{"price": "0.990", "size": "90.0"}],
                "asks": [{"price": "0.995", "size": "12.0"}],
                "_s2_meta": {
                    "volume24hr": 10.0,
                    "total_volume_usd": 10.0,
                    "question": "Real asks active despite low 24h volume",
                },
            }
            ok_active = emit_single_leg_maker_lock_cand_impl(
                stub,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="MACRO",
                dedupe_key="BOND1_MKR_VALID_ASK_SH_12",
                pair_dedupe_key="BOND1_VALID_ASK_SH_12",
                token_id="tok_ask12_w",
                opp_token_id="tok_ask12_l",
                market_id="770001",
                condition_id="0x" + "ab" * 32,
                side_label="YES",
                display_label="Active 12-sh Asks",
                bk_win=bk_active_asks,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now_ts + 1800.0,
                now_ts=now_ts,
                min_resting_bid=0.940,
                max_resting_bid=0.998,
                min_maker_edge=0.002,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=extract_best_bid,
                cand_file=tmp_p / "d1.jsonl",
                state_file=tmp_p / "state.json",
                default_cand_path=tmp_p / "prod_d1.jsonl",
                default_state_path=tmp_p / "prod_state.json",
            )
            self.assertTrue(ok_active)

            # < 5.0 real ask shares on a zero-supply book must still be rejected:
            bk_thin_asks = {
                "bids": [{"price": "0.990", "size": "90.0"}],
                "asks": [{"price": "0.995", "size": "2.0"}],
                "_s2_meta": {
                    "volume24hr": 10.0,
                    "total_volume_usd": 10.0,
                    "question": "Ghost thin 2-sh Asks",
                },
            }
            ok_thin = emit_single_leg_maker_lock_cand_impl(
                stub,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="MACRO",
                dedupe_key="BOND1_MKR_THIN_ASK_SH_2",
                pair_dedupe_key="BOND1_THIN_ASK_SH_2",
                token_id="tok_ask2_w",
                opp_token_id="tok_ask2_l",
                market_id="770002",
                condition_id="0x" + "cd" * 32,
                side_label="YES",
                display_label="Thin 2-sh Asks",
                bk_win=bk_thin_asks,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now_ts + 1800.0,
                now_ts=now_ts,
                min_resting_bid=0.940,
                max_resting_bid=0.998,
                min_maker_edge=0.002,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=extract_best_bid,
                cand_file=tmp_p / "d1.jsonl",
                state_file=tmp_p / "state.json",
                default_cand_path=tmp_p / "prod_d1.jsonl",
                default_state_path=tmp_p / "prod_state.json",
            )
            self.assertFalse(ok_thin)

    def test_deploy_manifest_includes_all_16_v7_files_and_xv_hook(self) -> None:
        import inspect
        import scripts.deploy_polymarket_live as deploy_mod

        expected_v7 = {
            "src/polymarket_research/v7_models_backtest_harness.py",
            "src/polymarket_research/v7_models_ctf_capital_recycler.py",
            "src/polymarket_research/v7_models_frechet_and_ladders.py",
            "src/polymarket_research/v7_models_zero_loss_maker.py",
            "src/polymarket_research/v7_ms_shedding_engine.py",
            "src/polymarket_research/v7_polytope_marginal_arb.py",
            "src/polymarket_research/v7_xv_cross_venue_strategy_engine.py",
            "tests/test_v7_cross_venue_arb.py",
            "tests/test_v7_models_riskless_arb.py",
            "tests/test_v7_ms_shedding_latency.py",
            "paa_staging/proposals/v7_riskless_maximization/APPLY_AND_ROLLBACK.md",
            "paa_staging/proposals/v7_riskless_maximization/CROSS_VENUE_V7_ROI_AND_CAPABILITY_REPORT.md",
            "paa_staging/proposals/v7_riskless_maximization/README.md",
            "paa_staging/proposals/v7_riskless_maximization/apply_or_rollback_v7_package.py",
            "paa_staging/proposals/v7_riskless_maximization/patches/cross_venue_shadow_deployment_gates_v7.patch.json",
            "paa_staging/proposals/v7_riskless_maximization/patches/cross_venue_unblock_and_certification_v7.patch.json",
        }
        manifest_set = set(deploy_mod.DEPLOY_MANIFEST)
        self.assertEqual(len(deploy_mod.DEPLOY_MANIFEST), len(manifest_set))
        self.assertGreaterEqual(len(deploy_mod.DEPLOY_MANIFEST), 283)
        self.assertTrue(expected_v7.issubset(manifest_set))
        for t_path in (
            "tests/test_v7_cross_venue_arb.py",
            "tests/test_v7_models_riskless_arb.py",
            "tests/test_v7_ms_shedding_latency.py",
        ):
            self.assertIn(t_path, deploy_mod.REMOTE_PYTEST_GATE)
        src_apply = inspect.getsource(deploy_mod.run_apply)
        self.assertIn('"v7_xv_"', src_apply)
        digests = deploy_mod.verify_local_manifest(deploy_mod.DEPLOY_MANIFEST)
        self.assertEqual(len(digests), len(deploy_mod.DEPLOY_MANIFEST))


class TestWaveAMsShedderHarvesterFixes(unittest.TestCase):
    def test_01_prod_config_wprune1_weather_maker_disabled_and_invariants(self) -> None:
        cfg_p = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        prod_cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        rb = prod_cfg["riskless_boxes"]
        self.assertIs(rb.get("enable_wprune1_weather_maker_live"), False)
        self.assertIs(rb.get("enable_single_leg_maker_bond1"), True)
        self.assertNotIn("W_PRUNE1_DEAD_NO_BOND", rb.get("paused_riskless_sleeves") or [])
        for must_false in (
            "enable_pre_split_dual_maker_asks",
            "enable_pre_split_overround_gun",
            "enable_two_leg_maker_anchor_boxes",
            "enable_d1_rebate_maker_canary",
        ):
            self.assertIs(rb.get(must_false), False, f"{must_false} must stay false")
        self.assertIsInstance(rb.get("enable_v8_ws_flash_split_overround"), bool)
        self.assertLessEqual(float(rb.get("v8_ws_flash_split_max_clip_usd", 15.0)), 25.0)
        self.assertTrue(0.05 <= float(rb.get("v8_lp_2a_max_nav_pct", 0.0)) <= 0.35)
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            GLOBAL_GOVERNANCE_MANAGER,
            _deep_merge_validated,
        )
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, prod_cfg)
        self.assertIs(merged["riskless_boxes"].get("enable_wprune1_weather_maker_live"), False)
        self.assertIs(
            (GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {}).get("enable_wprune1_weather_maker_live"),
            False,
        )

    def test_02_null_volume_ghost_book_wprune1_gate_and_posted_flag(self) -> None:
        import copy
        import tempfile
        import threading
        import types
        from collections import defaultdict
        from unittest import mock
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            (tmp_p / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                                "closed": 12,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 45.0,
                                "legging_adjusted_pnl_t1000_usd": 40.0,
                            },
                            "BOND1_UMA_RESOLUTION_CARRY": {
                                "closed": 12,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 12.0,
                                "legging_adjusted_pnl_t1000_usd": 12.0,
                            },
                            "W_PRUNE1_DEAD_NO_BOND": {
                                "closed": 10,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 5.0,
                                "legging_adjusted_pnl_t1000_usd": 5.0,
                            },
                        },
                        "by_d1_asset": {},
                    }
                ),
                encoding="utf-8",
            )
            posted_orders = []
            tok_win = "711" * 9
            tok_opp = "712" * 9
            books_state = {
                tok_win: {"bids": [{"price": "0.991", "size": "40"}], "asks": []},
                tok_opp: {"bids": [{"price": "0.002", "size": "40"}], "asks": [{"price": "0.009", "size": "40"}]},
            }

            class _MockExec:
                dry_run = False
                auth_mode = "LIVE"
                client = None

                def get_collateral_balance(self) -> float:
                    return 263.86

                def get_token_balance(self, _tid: str) -> float:
                    return 0.0

                def get_market_book(self, tid: str) -> dict:
                    return books_state.get(tid, {"bids": [], "asks": []})

                def get_token_tick_size(self, _tid: str) -> float:
                    return 0.001

                def post_maker_entry_order(self, **kwargs) -> dict:
                    posted_orders.append(kwargs)
                    return {
                        "success": True,
                        "orderID": f"OID_WAVEA_{len(posted_orders)}",
                        "price": kwargs.get("price", kwargs.get("limit_price", 0.992)),
                        "shares": kwargs.get("shares", 10),
                    }

                def get_order_fill_summary(self, _oid: str, _tok: str) -> dict:
                    return {"matched": 0.0, "terminal": True}

                def cancel_order(self, _oid: str, **_kw) -> dict:
                    return {"canceled": True, "outcome": "CANCELED"}

                def invalidate_collateral_cache(self) -> None:
                    return None

            h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h._startup_reconciled = True
            h.enforce_paused_riskless_sleeves = True
            h.enforce_bond1_smart_queue = True
            h.holistic_v5_live_mode = True
            h.state_file = tmp_p / "harv_state.json"
            h.executor = _MockExec()
            h._pos_market_ws = None
            h.risk_config = {"bond1_book_poll_sec": 5.0}
            h._last_known_collateral = 263.86
            h.max_exposure = 300.0
            h.max_concurrent_positions = 10
            h.ticket_notional = 8.0
            h.dynamic_sizing = True
            h.active_positions = {}
            h.pending_entry_intents = {}
            h.closed_positions = []
            h.seen_shock_ids = set()
            h.traded_market_ids = set()
            h.trades_per_market = defaultdict(int)
            h.trades_per_market_direction = defaultdict(int)
            h.trades_this_hour = 0
            h.current_hour_window = 0
            h._state_save_lock = threading.Lock()
            h._is_d1_box_halted = lambda: False
            h._is_v5_live_strict = lambda: True
            h._is_unlimited_slots_active = lambda: True
            h._is_v5_unleashed_active = lambda: True
            h._global_halt_reasons = lambda: []
            h._reconciling_market_ids = lambda: set()
            h._active_box_ids = lambda: set()
            h._risk_bearing_positions = lambda: []
            h._mark_token_pre_bal_dirty = lambda _t: None
            h._wallet_token_balance = lambda _t: (0.0, "CLOB_BALANCE_API")
            h.save_state = lambda: None
            h.risk_controller = types.SimpleNamespace(
                halted=False,
                halt_reason="",
                consecutive_losses=0,
                daily_realized_loss=0.0,
                non_directional_realized_pnl=18.0,
                is_halted=lambda: False,
            )

            snap = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap["riskless_boxes"]["enable_wprune1_weather_maker_live"] = False
            now_ts = time.time()

            with (
                mock.patch.object(hv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(hv_mod, "PIPELINE_ROOT", tmp_p),
                mock.patch.object(
                    type(GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap,
                ),
            ):
                # (2b) W_PRUNE1_DEAD_NO_BOND live weather maker is rejected cleanly before posting
                res_wp = asyncio.run(
                    h.maybe_execute_graduated_single_leg_maker_lock(
                        {
                            "box_id": "WP_BLOCKED_1",
                            "dedupe_key": "WP_BLOCKED_DK_1",
                            "box_type": "SINGLE_LEG_MAKER_LOCK",
                            "sleeve_source": "W_PRUNE1_DEAD_NO_BOND",
                            "asset": "New York City_KLGA",
                            "leg_a_market_id": "911000",
                            "leg_a_token_id": tok_win,
                            "leg_a_opp_token_id": tok_opp,
                            "anchor_bid_px": 0.992,
                            "leg_a_max_price": 0.995,
                            "max_box_cost_net": 0.995,
                            "p_model": 1.0,
                            "rule_verified": True,
                            "ts_unix": now_ts,
                            "expiry_ts": now_ts + 7200.0,
                        }
                    )
                )
                self.assertFalse(res_wp.get("executed"))
                self.assertEqual(res_wp.get("reason"), "WPRUNE1_WEATHER_MAKER_DISABLED")
                self.assertEqual(len(posted_orders), 0)

                # (2a) volume_source_missing=True + None volumes passes GHOST_ZERO_VOLUME_BOOK and posts, setting _maker_order_posted_recorded
                cand_missing_vol = {
                    "box_id": "FT_BOND1_MISSING_VOL",
                    "dedupe_key": "FT_BOND1_MISSING_VOL_DK",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "MACRO",
                    "leg_a_market_id": "911001",
                    "leg_a_token_id": tok_win,
                    "leg_a_opp_token_id": tok_opp,
                    "anchor_bid_px": 0.992,
                    "leg_a_max_price": 0.995,
                    "max_box_cost_net": 0.995,
                    "ask_depth_usd": 0.0,
                    "volume_24h_usd": None,
                    "total_volume_usd": None,
                    "volume_source_missing": True,
                    "p_model": 1.0,
                    "rule_verified": True,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + 1800.0,
                    "_bond1_repost_count": 1,
                    "_bond1_first_post_ts": now_ts - 5.0,
                    "_repeg_zero_fill": True,
                }
                res_missing = asyncio.run(h.maybe_execute_graduated_single_leg_maker_lock(cand_missing_vol))
                self.assertEqual(len(posted_orders), 1, msg=str(res_missing))
                self.assertTrue(cand_missing_vol.get("_maker_order_posted_recorded"))
                self.assertGreaterEqual(h._snapshot_ft_live_funnel()["maker_posted"], 1)

                # (2a) Verified zero volume (not volume_source_missing) STILL rejects as GHOST_ZERO_VOLUME_BOOK
                res_ghost = asyncio.run(
                    h.maybe_execute_graduated_single_leg_maker_lock(
                        {
                            "box_id": "BOND1_TRUE_GHOST",
                            "dedupe_key": "BOND1_TRUE_GHOST_DK",
                            "box_type": "SINGLE_LEG_MAKER_LOCK",
                            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                            "asset": "MACRO",
                            "leg_a_market_id": "911002",
                            "leg_a_token_id": tok_win,
                            "leg_a_opp_token_id": tok_opp,
                            "anchor_bid_px": 0.992,
                            "leg_a_max_price": 0.995,
                            "max_box_cost_net": 0.995,
                            "ask_depth_usd": 0.0,
                            "volume_24h_usd": 0.0,
                            "total_volume_usd": 0.0,
                            "p_model": 1.0,
                            "rule_verified": True,
                            "ts_unix": now_ts,
                            "expiry_ts": now_ts + 1800.0,
                        }
                    )
                )
                self.assertFalse(res_ghost.get("executed"))
                self.assertEqual(res_ghost.get("reason"), "GHOST_ZERO_VOLUME_BOOK")

    def test_03_poll_d1_maker_wave_tier2_slots_wprune1_gate_and_event_cooldown_shedding(self) -> None:
        import copy
        import tempfile
        from unittest import mock
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        import src.polymarket_research.riskless_protocol_v2_expansion as rp2_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            cand_fp = tmp_p / "d1_live_box_candidates.jsonl"
            now_ts = time.time()

            h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h.holistic_v5_live_mode = True
            h.enforce_event_concentration_cap = True
            h.enforce_bond1_smart_queue = True
            h._last_known_collateral = 263.86
            h.executor = MagicMock()
            h.executor.client = None
            h.active_positions = {}
            h.pending_entry_intents = {}
            h.closed_positions = []
            h.traded_market_ids = set()
            h.risk_config = {"enable_single_leg_maker_bond1": True, "enable_live_maker_anchor_boxes": False}
            h.save_state = lambda: None
            h._d1_cand_initialized = True
            h._last_d1_cand_offset = 0

            spawned_ids = []
            taker_eval_ids = []
            h._spawn_live_maker_anchor_box_task = lambda c: spawned_ids.append(c["dedupe_key"]) or True

            async def _fake_exec_d1_async(c, concurrent_ok=True):
                taker_eval_ids.append(c.get("dedupe_key"))
                return {"executed": False, "reason": "TEST_TAKER_PASS"}

            h.maybe_execute_graduated_d1_box_async = _fake_exec_d1_async

            wave1 = [
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "W_PRUNE1_DEAD_NO_BOND",
                    "asset": "Miami_KMIA",
                    "event_id": "evt_wx_wp",
                    "dedupe_key": "DK_WP_DROP",
                    "leg_a_market_id": "810000",
                    "anchor_bid_px": 0.990,
                    "net_edge_bps": 100.0,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + 3600.0,
                },
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "MACRO",
                    "event_id": "evt_263_same",
                    "dedupe_key": "DK_EV_1",
                    "leg_a_market_id": "810001",
                    "anchor_bid_px": 0.991,
                    "net_edge_bps": 90.0,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + 3600.0,
                },
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "MACRO",
                    "event_id": "evt_263_same",
                    "dedupe_key": "DK_EV_2",
                    "leg_a_market_id": "810002",
                    "anchor_bid_px": 0.992,
                    "net_edge_bps": 80.0,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + 3600.0,
                },
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "MACRO",
                    "event_id": "evt_263_same",
                    "dedupe_key": "DK_EV_3",
                    "leg_a_market_id": "810003",
                    "anchor_bid_px": 0.993,
                    "net_edge_bps": 70.0,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + 3600.0,
                },
            ]
            cand_fp.write_text("\n".join(json.dumps(x) for x in wave1) + "\n", encoding="utf-8")

            snap = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap["riskless_boxes"]["enable_wprune1_weather_maker_live"] = False
            snap["riskless_boxes"].pop("max_concurrent_intents_per_event", None)

            with (
                mock.patch.object(hv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(
                    type(GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap,
                ),
            ):
                asyncio.run(h._poll_d1_live_box_candidates(now_ts))
                self.assertEqual(spawned_ids, ["DK_EV_1", "DK_EV_2"])
                snap_f1 = h._snapshot_ft_live_funnel()
                self.assertEqual(snap_f1["reject_reasons"].get("WPRUNE1_WEATHER_MAKER_DISABLED"), 1)
                self.assertEqual(snap_f1["reject_reasons"].get("EVENT_SLOT_CAPPED"), 1)

                # Wave 2: 2 persistent pending slots already exist on evt_263_same; 3 more SLLs arrive + 1 Taker.
                # Only 1st SLL calls check_per_event_concentration_cap + increments rejected_total; others shed silently for 30s; Taker still evaluates!
                h.pending_entry_intents = {
                    "INT_1": {"market_id": "810001", "event_id": "evt_263_same", "event_group_key": "EVT:evt_263_same", "notional_usd": 10.0, "live_maker_anchor_inflight": True},
                    "INT_2": {"market_id": "810002", "event_id": "evt_263_same", "event_group_key": "EVT:evt_263_same", "notional_usd": 10.0, "live_maker_anchor_inflight": True},
                }
                wave2 = [
                    {
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "asset": "MACRO",
                        "event_id": "evt_263_same",
                        "dedupe_key": f"DK_EV_W2_{idx}",
                        "leg_a_market_id": f"81001{idx}",
                        "anchor_bid_px": 0.992,
                        "net_edge_bps": 65.0 - idx,
                        "ts_unix": now_ts + 1.0,
                        "expiry_ts": now_ts + 3600.0,
                    }
                    for idx in (1, 2, 3)
                ] + [
                    {
                        "box_type": "DOMINANCE",
                        "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                        "asset": "BTC",
                        "dedupe_key": "DK_TKR_UNTOUCHED",
                        "leg_a_market_id": "820001",
                        "leg_b_market_id": "820002",
                        "box_cost_net": 0.980,
                        "ts_unix": now_ts + 1.0,
                        "expiry_ts": now_ts + 300.0,
                    }
                ]
                with open(cand_fp, "a", encoding="utf-8") as fp:
                    for row in wave2:
                        fp.write(json.dumps(row) + "\n")

                cap_calls = []
                orig_cap_fn = rp2_mod.check_per_event_concentration_cap

                def _counting_cap(*args, **kwargs):
                    cap_calls.append(kwargs.get("market_ids") or (args[2] if len(args) > 2 else None))
                    return orig_cap_fn(*args, **kwargs)

                rej_before = int(h._snapshot_ft_live_funnel()["rejected_total"])
                with mock.patch.object(rp2_mod, "check_per_event_concentration_cap", side_effect=_counting_cap):
                    asyncio.run(h._poll_d1_live_box_candidates(now_ts + 1.0))

                snap_f2 = h._snapshot_ft_live_funnel()
                self.assertEqual(len(cap_calls), 1)
                self.assertEqual(snap_f2["reject_reasons"].get("MAX_CONCURRENT_PER_EVENT_REACHED"), 1)
                self.assertEqual(int(snap_f2["rejected_total"]) - rej_before, 2)  # 1 maker cap + 1 taker pass
                self.assertEqual(taker_eval_ids, ["DK_TKR_UNTOUCHED"])
                self.assertGreater(float(h._sll_event_poll_cd_until.get("EVT:evt_263_same", 0.0)), now_ts + 10.0)

    def test_04_clinch_watchlist_by_sleeve_visibility(self) -> None:
        h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        cand = {
            "box_type": "CLINCH_WATCHLIST_REG",
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "asset": "BTC",
            "leg_a_market_id": "880001",
            "leg_a_token_id": "988" * 9,
        }
        h._record_ft_candidate_funnel(cand, stage="CLINCH_WATCHLIST")
        snap = h._snapshot_ft_live_funnel()
        self.assertEqual(snap["clinch_watchlist_registered"], 1)
        rec = snap["by_sleeve"]["B2_BARRIER_NO_LOCK"]
        self.assertEqual(rec["clinch_watchlist"], 1)
        self.assertEqual(rec["last_reason"], "CLINCH_WATCHLIST_REG")

    def test_05_cond1_macro_partition_box_7d_tte_alignment(self) -> None:
        import copy
        import tempfile
        import threading
        import types
        from collections import defaultdict
        from unittest import mock
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            (tmp_p / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                                "closed": 12,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 45.0,
                                "legging_adjusted_pnl_t1000_usd": 40.0,
                            },
                            "COND1_MACRO_PARTITION_BOX": {
                                "closed": 10,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 14.0,
                                "legging_adjusted_pnl_t1000_usd": 14.0,
                            },
                        },
                        "by_d1_asset": {},
                    }
                ),
                encoding="utf-8",
            )
            tok_a = "811" * 9
            tok_b = "812" * 9
            tok_oa = "813" * 9
            tok_ob = "814" * 9
            books = {
                tok_a: {"asks": [{"price": "0.45", "size": "40"}], "bids": [{"price": "0.44", "size": "40"}]},
                tok_b: {"asks": [{"price": "0.54", "size": "40"}], "bids": [{"price": "0.53", "size": "40"}]},
                tok_oa: {"asks": [{"price": "0.56", "size": "40"}], "bids": [{"price": "0.55", "size": "40"}]},
                tok_ob: {"asks": [{"price": "0.46", "size": "40"}], "bids": [{"price": "0.45", "size": "40"}]},
            }

            class _CondExec:
                dry_run = False
                auth_mode = "LIVE"
                client = None

                def get_collateral_balance(self) -> float:
                    return 263.86

                def get_market_book(self, tid: str) -> dict:
                    return books[tid]

                def get_market_fee_params(self, _mid: str, token_id: str = None) -> tuple:
                    return (0.0, 1.0, "zero_fees")

                def execute_atomic_dominance_box(self, **_kw) -> dict:
                    return {
                        "success": True,
                        "executed": True,
                        "status": "BOTH_FILLED",
                        "shares": 10.0,
                        "notional_usd": 9.90,
                        "leg_a_price": 0.45,
                        "leg_b_price": 0.54,
                        "leg_a_cost_usd": 4.50,
                        "leg_b_cost_usd": 5.40,
                        "leg_a_fee_usd": 0.0,
                        "leg_b_fee_usd": 0.0,
                        "leg_a_order_id": "ORD_C_A",
                        "leg_b_order_id": "ORD_C_B",
                        "total_fee_usd": 0.0,
                    }

                def invalidate_collateral_cache(self) -> None:
                    return None

            h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h._startup_reconciled = True
            h.enforce_bond1_smart_queue = False
            h.state_file = tmp_p / "cond1_state.json"
            h.executor = _CondExec()
            h._pos_market_ws = None
            h.risk_config = {"d1_routing_mode": "auto"}
            h._last_known_collateral = 263.86
            h.max_exposure = 300.0
            h.max_concurrent_positions = 10
            h.ticket_notional = 8.0
            h.dynamic_sizing = True
            h.active_positions = {}
            h.pending_entry_intents = {}
            h.closed_positions = []
            h.seen_shock_ids = set()
            h.traded_market_ids = set()
            h.trades_per_market = defaultdict(int)
            h.trades_per_market_direction = defaultdict(int)
            h.trades_this_hour = 0
            h.current_hour_window = 0
            h._state_save_lock = threading.Lock()
            h._is_d1_box_halted = lambda: False
            h._is_v5_live_strict = lambda: False
            h._is_unlimited_slots_active = lambda: True
            h._is_v5_unleashed_active = lambda: True
            h._global_halt_reasons = lambda: []
            h._reconciling_market_ids = lambda: set()
            h._active_box_ids = lambda: set()
            h._risk_bearing_positions = lambda: []
            h._mark_token_pre_bal_dirty = lambda _t: None
            h.save_state = lambda: None
            h.risk_controller = types.SimpleNamespace(
                halted=False,
                halt_reason="",
                consecutive_losses=0,
                daily_realized_loss=0.0,
                non_directional_realized_pnl=18.0,
                is_halted=lambda: False,
            )

            now_ts = time.time()
            cand_6d = {
                "box_id": "COND1_6D_BOX",
                "dedupe_key": "COND1_6D_DK",
                "box_type": "MACRO_DOMINANCE",
                "sleeve_source": "COND1_MACRO_PARTITION_BOX",
                "asset": "OIL_SENATE",
                "leg_a_market_id": "930001",
                "leg_b_market_id": "930002",
                "leg_a_condition_id": "0x" + "11" * 32,
                "leg_b_condition_id": "0x" + "22" * 32,
                "leg_a_token_id": tok_a,
                "leg_b_token_id": tok_b,
                "leg_a_opp_token_id": tok_oa,
                "leg_b_opp_token_id": tok_ob,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "zero_fee": True,
                "box_cost_net": 0.990,
                "max_box_cost_net": 0.990,
                "shares": 10.0,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 518400.0,  # 6 days (>432000s, <=604800s)
            }
            snap = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            with (
                mock.patch.object(hv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(hv_mod, "PIPELINE_ROOT", tmp_p),
                mock.patch.object(
                    type(GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap,
                ),
            ):
                res = h.maybe_execute_graduated_d1_box(cand_6d)
            self.assertTrue(res.get("executed"), msg=str(res))

    def test_06_protocol_v2_wprune1_maker_suppressed_by_prod_governance(self) -> None:
        import math
        import tempfile
        import types
        from datetime import datetime, timezone
        from unittest import mock
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import run_protocol_v2_daemon_scan

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            wp_cand_p = tmp_p / "wp_suppressed.jsonl"
            with (
                mock.patch.object(a124_mod, "DATA_DIR", tmp_p),
                mock.patch.object(a124_mod, "STATE_FILE", tmp_p / "wp_st.json"),
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", wp_cand_p),
            ):
                now_ts = time.time()
                obs_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc).date()
                d_wp = a124_mod.Alpha124ShadowDaemon(single_scan=True)
                d_wp.is_sleeve_grad8_ready = lambda sl: sl == "D1_SAME_ORACLE_DOMINANCE_BOX"
                yt0, nt0 = "70001" * 8, "70002" * 8
                yt1, nt1 = "70011" * 8, "70012" * 8
                d_wp.weather_events = {
                    "ev_sup": types.SimpleNamespace(
                        event_id="ev_sup",
                        city="SupCity",
                        icao="KAAA",
                        tz_name="UTC",
                        obs_date=obs_dt,
                        unit="C",
                        metric="HIGH",
                        end_date_iso=datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        end_ts=now_ts + 3600.0,
                        rules_text="Wunderground station",
                        buckets=[
                            types.SimpleNamespace(
                                label="0", market_id="99100", condition_id="0x99100" + "00" * 29,
                                yes_token=yt0, no_token=nt0, low_bound=-math.inf, high_bound=19.0,
                                neg_risk=True, fee_rate=0.07, fee_exponent=1.0,
                            ),
                            types.SimpleNamespace(
                                label="1", market_id="99101", condition_id="0x99101" + "00" * 29,
                                yes_token=yt1, no_token=nt1, low_bound=20.0, high_bound=math.inf,
                                neg_risk=True, fee_rate=0.07, fee_exponent=1.0,
                            ),
                        ],
                    )
                }
                d_wp.metar_cache = {
                    f"KAAA_{obs_dt.isoformat()}": (
                        now_ts,
                        [types.SimpleNamespace(raw_line="METAR KAAA 061550Z 25010KT 9999 FEW040 24/12 Q1018", temp_c=24.0, has_t_remark=False, is_corrected=False)],
                    )
                }
                books = {
                    yt0: {"bids": [], "asks": [{"price": "0.01", "size": "50"}]},
                    nt0: {"bids": [{"price": "0.989", "size": "40"}], "asks": [{"price": "0.998", "size": "25"}]},
                    yt1: {"bids": [{"price": "0.24", "size": "30"}], "asks": [{"price": "0.27", "size": "30"}]},
                    nt1: {"bids": [{"price": "0.72", "size": "30"}], "asks": [{"price": "0.76", "size": "30"}]},
                }
                async def _mock_bks(toks, timeout=3.0):
                    return {t: books[t] for t in toks if t in books}
                d_wp.fetch_books_batch = _mock_bks
                asyncio.run(run_protocol_v2_daemon_scan(d_wp, [], now_ts=now_ts))
                rows = [json.loads(ln) for ln in wp_cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()] if wp_cand_p.exists() else []
                mkr_wp = [r for r in rows if r.get("sleeve_source") == "W_PRUNE1_DEAD_NO_BOND" and r.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
                self.assertEqual(mkr_wp, [])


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
