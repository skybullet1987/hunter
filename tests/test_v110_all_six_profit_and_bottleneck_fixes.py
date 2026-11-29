import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

class TestV110AllSixProfitAndBottleneckFixes(unittest.TestCase):
    """Comprehensive verification of Dominus v11.0 (all 6+1 profit, safety, and Command Center upgrades)."""

    # ------------------------------------------------------------------
    # P1: LP_2A Catalyst Blackout, Cluster Cap, Single-Poll Wall Collapse,
    #     Rotation Cap, Holding Rewards Preservation, Batch POST, WS [:25],
    #     and Official pUSD LP Rewards Ledger
    # ------------------------------------------------------------------
    def test_01_p1_lp2a_catalyst_cluster_wall_collapse_and_rotation_cap(self) -> None:
        from src.polymarket_research.v8_profit_maximization_engines import (
            classify_lp2a_catalyst_and_cluster,
            check_v8_market_safety_guard,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        # 1) Catalyst blackout & cluster classification
        blk_gta, rsn_gta, ck_gta = classify_lp2a_catalyst_and_cluster(
            "Will TheBurntPeanut finish GTA VI by November 24?", "will-theburntpeanut-finish-gta-vi", rem_tte_sec=86400.0 * 3
        )
        self.assertTrue(blk_gta)
        self.assertIn("STREAMER", str(rsn_gta))
        self.assertEqual(ck_gta, "CAT_STREAMER_GTA_VI")

        blk_macro_near, rsn_m_near, ck_m_near = classify_lp2a_catalyst_and_cluster(
            "Will Canada's November 2026 unemployment rate be 6.7%?", "canada-unemployment-nov-2026", rem_tte_sec=3600.0 * 6
        )
        self.assertTrue(blk_macro_near)
        self.assertIn("MACRO_BLACKOUT_24H", str(rsn_m_near))
        self.assertEqual(ck_m_near, "CAT_MACRO_LABOR")

        blk_macro_far, _, ck_m_far = classify_lp2a_catalyst_and_cluster(
            "Will Canada's November 2026 unemployment rate be 6.7%?", "canada-unemployment-nov-2026", rem_tte_sec=3600.0 * 48
        )
        self.assertFalse(blk_macro_far)
        self.assertEqual(ck_m_far, "CAT_MACRO_LABOR")

        _, _, ck_wx1 = classify_lp2a_catalyst_and_cluster("Will the highest temperature in Paris be 6°C on November 24?")
        _, _, ck_wx2 = classify_lp2a_catalyst_and_cluster("Will the highest temperature in Paris be 7°C on November 24?")
        self.assertEqual(ck_wx1, "CAT_WEATHER_PARIS")
        self.assertEqual(ck_wx1, ck_wx2)

        ok_sg, rsn_sg = check_v8_market_safety_guard(
            market_ids=("7254942",),
            questions=("Will Ludwig finish GTA VI by November 25?",),
            block_discrete_catalysts=True,
        )
        self.assertFalse(ok_sg)
        self.assertIn("LP2A_DISCRETE_CATALYST_BLOCKED", str(rsn_sg))

        # 2) Single-poll severe wall collapse triggers IMMEDIATE $0.00 merge (0s wait, no 30s delay!)
        now_f = 1_795_420_000.0
        merged_calls = []
        canceled_oids = []
        ex = SimpleNamespace(
            dry_run=True,
            _relayer_quota_remaining=50,
            get_relayer_quota_headroom=lambda: 50,
            get_collateral_balance=lambda: 200.0,
            get_order=lambda oid: {"id": oid, "status": "CANCELED" if oid in canceled_oids else "LIVE", "size_matched": "0"},
            get_order_status=lambda oid: {"id": oid, "status": "CANCELED" if oid in canceled_oids else "LIVE", "size_matched": "0"},
            get_open_orders=lambda: [],
            cancel_order=lambda oid: (canceled_oids.append(oid) or {"is_canceled": True, "matched": 0.0, "canceled": [oid]}),
            merge_complete_set_positions=lambda cid, sh, neg_risk=False: (merged_calls.append((cid, sh)) or {"success": True, "merged": True}),
            attempt_onchain_split_position=lambda cid, sh, **kw: {"success": True, "tx_hash": "0xsp"},
            post_maker_exit_orders_batch=lambda specs: [
                {"success": True, "orderID": f"B_{i}_{int(now_f)}", "batch_posted": True} for i, _ in enumerate(specs)
            ],
            post_maker_exit_order=lambda tok, px, sz, **kw: {"success": True, "orderID": f"S_{tok}"},
            release_inventory=lambda **kw: None,
            reserve_inventory=lambda *a, **kw: None,
            get_market_book=lambda tok: (
                {"_ws_ts": now_f - 0.1, "bids": [{"price": "0.49", "size": "15"}], "asks": [{"price": "0.51", "size": "200"}]}
                if tok == "Y_COLLAPSE"
                else {"_ws_ts": now_f - 0.1, "bids": [{"price": "0.49", "size": "250"}], "asks": [{"price": "0.51", "size": "200"}]}
            ),
        )
        harv = SimpleNamespace(
            dry_run=True,
            executor=ex,
            _last_known_collateral=200.0,
            active_positions={
                "LP2A_SEVERE": {
                    "trade_id": "LP2A_SEVERE",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "market_id": "880100",
                    "condition_id": "0x" + "11" * 32,
                    "yes_token_id": "Y_COLLAPSE",
                    "no_token_id": "N_COLLAPSE",
                    "ask_yes_order_id": "oy1",
                    "ask_no_order_id": "on1",
                    "ask_yes_px": 0.51,
                    "ask_no_px": 0.52,
                    "entry_shares": 20.0,
                    "entry_cost_usd": 20.0,
                    "notional_usd": 20.0,
                    "daily_pool_usd": 100.0,
                    "rewards_max_spread_cents": 4.5,
                    "tick_size": 0.01,
                    "entry_ts": now_f - 100.0,
                    "candle_expiry_ts": now_f + 86400.0 * 3,
                    "managed_faml_quoter": True,
                }
            },
            closed_positions=[],
            closed_trades=[],
            pending_entry_intents={},
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_enable_wall_erosion_shield": True,
                "v8_lp_2a_max_concurrent_slots": 4,
            },
        )
        res_col = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f)
        self.assertEqual(len(merged_calls), 1)
        self.assertEqual(len(res_col["closed"]), 1)
        self.assertIn("MERGED_ZERO_LOSS", res_col["closed"][0]["close_reason"])

        # 3) Cluster cap <= 15% NAV blocks 2nd Paris weather sibling when 1st already holds $35 on $230 NAV (cap=$34.50)
        with tempfile.TemporaryDirectory() as tmp:
            cand_p = Path(tmp) / "lp_cands.json"
            fortress_bk = {"_ws_ts": now_f - 0.2, "bids": [{"price": "0.49", "size": "250"}, {"price": "0.48", "size": "200"}], "asks": [{"price": "0.51", "size": "250"}]}
            cand_p.write_text(json.dumps({
                "generated_ts": now_f,
                "candidates": [
                    {
                        "market_id": "880201", "event_id": "ev_paris_2", "condition_id": "0x" + "22" * 32,
                        "question": "Will the highest temperature in Paris be 7°C on November 24?",
                        "slug": "paris-temp-7c", "cluster_key": "CAT_WEATHER_PARIS",
                        "yes_token_id": "Y_P2", "no_token_id": "N_P2",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET", "opportunity_class": "CLASS_B",
                        "a_yes": 0.51, "a_no": 0.52, "our_quote_shares": 20.0, "rewards_min_size": 20.0,
                        "daily_pool_usd": 100.0, "rewards_max_spread_cents": 4.5, "end_ts": now_f + 86400.0 * 3,
                        "yes_book": fortress_bk, "no_book": fortress_bk,
                    },
                    {
                        "market_id": "880202", "event_id": "ev_london_1", "condition_id": "0x" + "33" * 32,
                        "question": "Will the highest temperature in London be 10°C on November 24?",
                        "slug": "london-temp-10c", "cluster_key": "CAT_WEATHER_LONDON",
                        "yes_token_id": "Y_L1", "no_token_id": "N_L1",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET", "opportunity_class": "CLASS_B",
                        "holding_rewards_enabled": True,
                        "a_yes": 0.51, "a_no": 0.52, "our_quote_shares": 20.0, "rewards_min_size": 20.0,
                        "daily_pool_usd": 100.0, "rewards_max_spread_cents": 4.5, "end_ts": now_f + 86400.0 * 3,
                        "yes_book": fortress_bk, "no_book": fortress_bk,
                    },
                ],
            }), encoding="utf-8")
            harv_cl = SimpleNamespace(
                dry_run=True,
                executor=ex,
                _last_known_collateral=200.0,
                _v8_lp_2a_candidates_path=str(cand_p),
                active_positions={
                    "LP2A_PARIS_1": {
                        "trade_id": "LP2A_PARIS_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "880200",
                        "condition_id": "0x" + "44" * 32,
                        "question": "Will the highest temperature in Paris be 6°C on November 24?",
                        "cluster_key": "CAT_WEATHER_PARIS",
                        "yes_token_id": "Y_P1", "no_token_id": "N_P1",
                        "ask_yes_order_id": "op1y", "ask_no_order_id": "op1n",
                        "ask_yes_px": 0.51, "ask_no_px": 0.52,
                        "entry_shares": 22.0, "entry_cost_usd": 22.0, "notional_usd": 22.0, "remaining_cost_basis": 22.0,
                        "daily_pool_usd": 100.0, "rewards_max_spread_cents": 4.5, "tick_size": 0.01,
                        "entry_ts": now_f - 100.0, "candle_expiry_ts": now_f + 86400.0 * 3,
                    }
                },
                closed_positions=[],
                closed_trades=[],
                pending_entry_intents={},
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_max_concurrent_slots": 4,
                    "v8_lp_2a_max_slot_usd": 22.0,
                    "v8_lp_2a_max_cluster_nav_pct": 0.15,
                    "v8_lp_2a_max_rotations_per_hour": 3,
                },
            )
            ex.get_market_book = lambda tok: fortress_bk
            r_cl = step_v8_lp_2a_cover_floor_orchestrator(harv_cl, now_ts=now_f)
            # Skipped Paris sibling (22+20=42 > 15% of $222=$33.30) and entered London instead!
            self.assertIsNotNone(r_cl["entered"])
            self.assertEqual(r_cl["entered"]["market_id"], "880202")
            self.assertEqual(r_cl["entered"]["cluster_key"], "CAT_WEATHER_LONDON")
            self.assertTrue(bool(r_cl["entered"]["holding_rewards_enabled"]))

        # 4) Entry evaluator directly rejects streamer catalyst
        ok_cat, meta_cat = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv,
            {
                "market_id": "7254942", "condition_id": "0x" + "55" * 32,
                "question": "Will TheBurntPeanut finish GTA VI by November 24?",
                "yes_token_id": "Y_G", "no_token_id": "N_G",
            },
            now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True,
        )
        self.assertFalse(ok_cat)
        self.assertIn("LP_2A_CATALYST_BLOCKED", str(meta_cat.get("reason")))

    def test_02_p1_batch_post_orders_ws_25_and_official_lp_rewards_ledger(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import desired_market_ws_tokens_impl

        # 1) Batch maker exit order posting (dry-run + live batch mock)
        ex_dry = PolymarketLiveExecutor(dry_run=True)
        res_dry = ex_dry.post_maker_exit_orders_batch([
            {"token_id": "TOK_Y", "price": 0.51, "size": 20.0, "side": "SELL", "neg_risk": False},
            {"token_id": "TOK_N", "price": 0.52, "size": 20.0, "side": "SELL", "neg_risk": False},
        ])
        self.assertEqual(len(res_dry), 2)
        self.assertTrue(all(r["success"] and r["batch_posted"] and r["orderID"] for r in res_dry))

        # Live batch path sends single POST /orders call via hot async bridge
        bridge_calls = []
        ex_live = PolymarketLiveExecutor(dry_run=True)
        ex_live.dry_run = False
        ex_live.is_authenticated = True
        ex_live.client = SimpleNamespace(
            create_order=lambda args, opts=None: {"signed": args.token_id, "px": args.price, "sz": args.size}
        )
        ex_live._can_use_hot_async_bridge = lambda: True
        ex_live.get_unreserved_conditional_balance = lambda tok: 50.0
        ex_live.quantize_order_price = lambda px, tok, rounding=None: round(float(px), 2)
        ex_live.get_token_tick_size = lambda tok, price_hint=None: 0.01
        ex_live.get_token_neg_risk = lambda tok, nr=None: bool(nr)
        ex_live._serialize_signed_order_payload = lambda so, ot, po, de: {"order": so, "postOnly": po, "deferExec": de}
        ex_live._post_json_hot_async_bridge = lambda path, payload: (
            bridge_calls.append((path, payload))
            or [{"orderID": "OID_BATCH_Y"}, {"orderID": "OID_BATCH_N"}]
        )
        res_live = ex_live.post_maker_exit_orders_batch([
            {"token_id": "TOK_Y", "price": 0.51, "size": 20.0, "side": "SELL", "neg_risk": False},
            {"token_id": "TOK_N", "price": 0.52, "size": 20.0, "side": "SELL", "neg_risk": False},
        ])
        self.assertEqual(len(bridge_calls), 1)
        self.assertEqual(bridge_calls[0][0], "/orders")
        self.assertEqual(len(bridge_calls[0][1]), 2)
        self.assertTrue(all(p["postOnly"] and p["deferExec"] for p in bridge_calls[0][1]))
        self.assertEqual([r["orderID"] for r in res_live], ["OID_BATCH_Y", "OID_BATCH_N"])

        # 2) desired_market_ws_tokens_impl pauses LP_2A WS subscriptions by default (`M1 F1`),
        #    and expands beyond 8 up to 25 markets (50 tokens) when LP_2A is enabled in governance
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        with tempfile.TemporaryDirectory() as tmp:
            lp_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            lp_p.write_text(json.dumps({
                "candidates": [
                    {"market_id": f"900{i}", "yes_token_id": f"YT_{i}", "no_token_id": f"NT_{i}"}
                    for i in range(25)
                ]
            }), encoding="utf-8")
            fake_h = SimpleNamespace(
                active_positions={}, pending_entry_intents={}, _clinched_ws_watchlist={},
                _v8_lp_2a_candidates_path=str(lp_p),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            toks_paused = desired_market_ws_tokens_impl(fake_h, now_ts=1_795_420_000.0)
            self.assertNotIn("YT_24", toks_paused)
            with patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], {"enable_v8_lp_2a_cover_floor_complete_set": True}):
                toks = desired_market_ws_tokens_impl(fake_h, now_ts=1_795_420_000.0)
            self.assertIn("YT_24", toks)
            self.assertIn("NT_24", toks)
            self.assertGreaterEqual(len(toks), 50)

            # 3) Official Polymarket pUSD LP rewards ledger sync
            led_p = Path(tmp) / "lp_rewards_ledger.json"
            fake_client = SimpleNamespace(
                get_total_earnings_for_user_for_day=lambda d_str: (
                    [{"earnings": "4.25"}] if d_str == "2026-11-23" else [{"earnings": "3.15"}]
                )
            )
            h_rew = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h_rew.executor = SimpleNamespace(client=fake_client)
            # 2026-11-23T12:00:00Z
            ts_23 = 1_795_435_200.0
            payload = h_rew._sync_official_lp_rewards_once(ts_23, ledger_path=led_p)
            self.assertIsNotNone(payload)
            self.assertAlmostEqual(payload["today_usd"], 4.25, places=4)
            self.assertAlmostEqual(payload["yesterday_usd"], 3.15, places=4)
            self.assertAlmostEqual(payload["trailing_7d_usd"], 7.40, places=4)
            self.assertAlmostEqual(h_rew.official_lp_rewards_today_usd, 4.25, places=4)
            self.assertTrue(led_p.exists())

    # ------------------------------------------------------------------
    # P2: Book NAV Fix, NegRisk Multi-Leg Atomic Unlock, NR_M1 N>=3,
    #     Family A NegRisk Binary Scan, and Family C m=1 Fanout
    # ------------------------------------------------------------------
    def test_03_p2_book_nav_fix_and_negrisk_r0_family_a_c_unlocks(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import HarvesterCandidateBridge
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            detect_nr4_nr5_optimal_tail_convert,
            emit_negrisk_convert_cand_impl,
            scan_full_universe_c1_and_ctf_overround,
        )

        # 1) Book NAV fix: never shrinks $232 NAV down to bare free cash $80.09!
        with tempfile.TemporaryDirectory() as tmp:
            st_p = Path(tmp) / "live_harvester_state.json"
            st_p.write_text(json.dumps({
                "live_bankroll": 80.09,
                "reconciled_nav_usd": 232.08,
                "active_positions": {
                    "LP1": {"entry_cost_usd": 113.0, "umaResolutionStatus": ""},
                    "B2_1": {"entry_cost_usd": 38.99, "umaResolutionStatus": ""},
                    "DISP_1": {"entry_cost_usd": 25.0, "umaResolutionStatus": "disputed"},
                },
            }), encoding="utf-8")
            br = HarvesterCandidateBridge(
                candidates_jsonl_path=Path(tmp) / "cands.jsonl",
                dedupe_state_path=Path(tmp) / "dedupe.json",
                live_harvester_state_path=st_p,
            )
            nav_floor = br.resolve_reconciled_floor_nav_usd(fallback_nav_usd=100.0)
            self.assertGreaterEqual(nav_floor, 230.0)

        # 2) Stage C unlocks 2-leg NR2_SUBSET_LIQUID_YES_CONVERT / NR4 / NR5 & atomic 3-leg NegRisk convert
        rb_cfg = {"strict_pure_riskless_mode": True, "multileg_3plus_min_reconciled_nav_usd": 500.0}
        ex_safe = SimpleNamespace(
            dry_run=False, client=object(), signature_type=3,
            safe_atomic_router_verified=True, submit_relayer_safe_multisend=lambda *a, **kw: True,
        )
        harv_live = SimpleNamespace(
            dry_run=False, enforce_pure_riskless_mode=True, executor=ex_safe,
            _last_known_collateral=250.0, active_positions={}, closed_positions=[],
        )
        nr4_2leg = {
            "box_type": "NEGRISK_CONVERT", "convert_mode": "NR4_FULL_SWEEP",
            "sleeve_source": "NR4_FULL_SWEEP", "neg_risk_augmented": False,
            "min_state_net_payoff_usd": 0.25,
            "no_legs": [{"token_id": "N1"}, {"token_id": "N2"}],
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv_live, nr4_2leg, rb_cfg))

        nr2_3leg_atomic = {
            "box_type": "NEGRISK_CONVERT", "convert_mode": "NR2_PURE_CASH_CONVERT",
            "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB", "neg_risk_augmented": False,
            "min_state_net_payoff_usd": 0.30,
            "atomic_onchain_execution": True, "atomic_router_verified": True, "sequential_clob_legs": False,
            "no_legs": [{"token_id": "N1"}, {"token_id": "N2"}, {"token_id": "N3"}],
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv_live, nr2_3leg_atomic, rb_cfg))

        # Sequential unverified 3-leg MUST still be blocked below $500 NAV!
        nr2_3leg_seq = dict(nr2_3leg_atomic, atomic_onchain_execution=False, sequential_clob_legs=True)
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv_live, nr2_3leg_seq, rb_cfg))

        # 3) NR_M1_DEAD_SEED_OVERROUND allows 1..15 liquid_yes_sells on N>=3 NegRisk slates
        now_f = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "d1.jsonl"
            sp = Path(tmp) / "st.json"
            dm = SimpleNamespace(single_scan=True, _last_d1_live_emit_ts={}, _get_fresh_ws_book=lambda *a: None)
            arb_m1 = {
                "mode": "NR_M1_DEAD_SEED_OVERROUND",
                "nr_m1_zero_loss_verified": True,
                "net_edge_per_share": 0.015,
                "total_cost_per_share": 0.985,
                "guaranteed_payout_per_share": 1.0,
                "fee_bips": 0,
                "index_set": 1,
                "no_legs": [
                    {
                        "token_id": "N0",
                        "bracket": {"no_token": "N0", "yes_token": "Y0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "fee_rate": 0.0, "label": "Dead0"},
                        "walk": {"worst_px": 0.985},
                    }
                ],
                "yes_sell_legs": [
                    {
                        "token_id": "Y1",
                        "bracket": {"yes_token": "Y1", "market_id": "m1", "question_index": 1, "fee_rate": 0.0, "label": "S1"},
                        "walk": {"worst_px": 0.50},
                    },
                    {
                        "token_id": "Y2",
                        "bracket": {"yes_token": "Y2", "market_id": "m2", "question_index": 2, "fee_rate": 0.0, "label": "S2"},
                        "walk": {"worst_px": 0.50},
                    },
                ],
                "retained_free_yes_brackets": [],
            }
            slate_m1 = SimpleNamespace(
                event_id="ev_nr3", slug="nr3", title="NR3 Slate", neg_risk_market_id="0xnr",
                end_ts=now_f + 3600.0, neg_risk_augmented=False, is_closed_convert_safe=True,
                asset="MACRO", brackets=[],
            )
            ok_m1 = emit_negrisk_convert_cand_impl(
                dm,
                sleeve_source="NR_M1_DEAD_SEED_OVERROUND",
                spec=slate_m1,
                dedupe_key="nr_m1_test_3br",
                arb_hit=arb_m1,
                books_by_token={},
                now_ts=now_f,
                fee_bips=0,
                cand_file=cp,
                default_cand_path=cp,
                state_file=sp,
                default_state_path=sp,
            )
            self.assertTrue(ok_m1)

        # 4) Family A scans non-augmented NegRisk child binaries AND [0.001, 0.999] boundary ticks
        hits_fa = scan_full_universe_c1_and_ctf_overround([
            {
                "enableOrderBook": True, "negRisk": True, "negRiskAugmented": False,
                "condition_id": "cid_nr_ok", "market_id": "m_nr_ok",
                "yes_token_id": "Y_NR", "no_token_id": "N_NR", "fee_rate": 0.0,
                "yes_ask": 0.001, "no_ask": 0.980, "yes_ask_size": 25.0, "no_ask_size": 25.0,
                "yes_bid": 0.000, "no_bid": 0.970, "yes_bid_size": 0.0, "no_bid_size": 25.0,
            },
            {
                "enableOrderBook": True, "negRisk": True, "negRiskAugmented": True,
                "condition_id": "cid_nr_aug", "market_id": "m_nr_aug",
                "yes_token_id": "Y_AUG", "no_token_id": "N_AUG", "fee_rate": 0.0,
                "yes_ask": 0.40, "no_ask": 0.40, "yes_ask_size": 25.0, "no_ask_size": 25.0,
            },
        ])
        self.assertEqual(len(hits_fa), 1)
        self.assertEqual(hits_fa[0]["market_id"], "m_nr_ok")
        self.assertTrue(bool(hits_fa[0]["neg_risk"]))

        # 5) Family C GAP-C-05: General m=1 single-NO complement fanout detected
        nr_c = detect_nr4_nr5_optimal_tail_convert(
            [
                {"question_index": 0, "label": "A", "yes_token_id": "YA", "no_token_id": "NA", "no_ask": 0.92, "no_ask_size": 20.0, "yes_bid": 0.05, "yes_bid_size": 20.0},
                {"question_index": 1, "label": "B", "yes_token_id": "YB", "no_token_id": "NB", "no_ask": 0.60, "no_ask_size": 20.0, "yes_bid": 0.49, "yes_bid_size": 20.0},
                {"question_index": 2, "label": "C", "yes_token_id": "YC", "no_token_id": "NC", "no_ask": 0.60, "no_ask_size": 20.0, "yes_bid": 0.49, "yes_bid_size": 20.0},
            ],
            event_id="ev_m1", neg_risk_market_id="0x1",
            event_meta={"negRiskAugmented": False},
            fee_bips=0,
        )
        modes_c = {r["convert_mode"] for r in nr_c}
        self.assertIn("NR_M1_DEAD_SEED_OVERROUND", modes_c)

    # ------------------------------------------------------------------
    # P3: Engine 3 Flash-Split Micro-Canary Cap ($15) & Zero-Fill Config
    # ------------------------------------------------------------------
    def test_04_p3_engine3_flash_split_micro_canary_clip_cap_and_config(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import execute_v8_ws_flash_split_overround

        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertIsInstance(rb["enable_v8_ws_flash_split_overround"], bool)
        self.assertLessEqual(float(rb["v8_ws_flash_split_max_clip_usd"]), 15.0)
        self.assertGreaterEqual(float(rb["ipc_ft_bridge_max_age_sec"]), 300.0)

        now_f = 1_795_420_100.0
        split_qs = []
        ex = SimpleNamespace(
            dry_run=True,
            get_relayer_quota_headroom=lambda: 50,
            get_collateral_balance=lambda: 200.0,
            attempt_onchain_split_position=lambda cid, sh, **kw: (split_qs.append(sh) or {"success": True, "tx_hash": "0xfl"}),
            execute_atomic_box_overround_unwind=lambda *a, **kw: {
                "success": True,
                "leg_a": {"success": True, "matched_size": a[5], "taking_amount": a[5] * 0.52},
                "leg_b": {"success": True, "matched_size": a[5], "taking_amount": a[5] * 0.52},
            },
        )
        harv = SimpleNamespace(
            dry_run=True,
            executor=ex,
            _last_known_collateral=200.0,
            active_positions={},
            closed_positions=[],
            closed_trades=[],
            _riskless_boxes_cfg={
                "enable_v8_ws_flash_split_overround": True,
                "v8_ws_flash_split_max_clip_usd": 15.0,
            },
        )
        bk_y = {"_ws_ts": now_f, "bids": [{"price": "0.52", "size": "200"}], "asks": [{"price": "0.53", "size": "200"}]}
        bk_n = {"_ws_ts": now_f, "bids": [{"price": "0.52", "size": "200"}], "asks": [{"price": "0.53", "size": "200"}]}
        res = execute_v8_ws_flash_split_overround(
            harv,
            market_id="991001", condition_id="0x" + "77" * 32,
            yes_token_id="Y_FL", no_token_id="N_FL",
            yes_book=bk_y, no_book=bk_n, now_ts=now_f,
        )
        self.assertTrue(res["executed"])
        self.assertEqual(split_qs[-1], 15.0)
        self.assertGreater(res["net_pnl_usd"], 0.0)

    # ------------------------------------------------------------------
    # P4 & P5: LP_2B Paired Q_min Tail Bid & Mode 4B Stateful Canary
    # ------------------------------------------------------------------
    def test_05_p4_p5_lp2b_paired_qmin_and_mode_4b_maker_fok_canary(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            manage_v8_lp_2b_post_clinch_tail_lock,
            step_v11_mode_4b_maker_fok_canary,
        )

        now_f = 1_795_420_200.0
        # 1) LP_2B paired passive BUY bid unlocks Q_min > 0 on mid > 0.90 tails
        posted_entries = []
        ex_2b = SimpleNamespace(
            dry_run=True,
            _tick_size_cache={},
            post_maker_exit_order=lambda tok, px, sz, **kw: {"success": True, "orderID": f"EXIT_{tok}"},
            post_maker_entry_order=lambda tok, px, sz, **kw: (posted_entries.append((tok, px, sz)) or {"success": True, "orderID": f"BID_{tok}"}),
            reserve_inventory=lambda *a, **kw: None,
        )
        harv_2b = SimpleNamespace(
            dry_run=True,
            executor=ex_2b,
            _last_known_collateral=150.0,
            active_positions={
                "POS_CL1": {
                    "trade_id": "POS_CL1", "market_id": "992001", "condition_id": "0x" + "88" * 32,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "status": "POSITION_CONFIRMED",
                    "p_model": 1.0, "remaining_shares": 20.0, "cost_per_share": 0.975,
                    "token_id": "TOK_WIN", "opp_token_id": "TOK_LOSE", "target_token": "YES",
                    "daily_pool_usd": 50.0, "rewards_min_size": 5.0, "rewards_max_spread_cents": 3.0,
                    "holding_rewards_enabled": True,
                    "_latest_book": {"_ws_ts": now_f, "bids": [{"price": "0.97", "size": "100"}], "asks": [{"price": "0.99", "size": "100"}]},
                    "_latest_opp_book": {"_ws_ts": now_f, "bids": [{"price": "0.01", "size": "100"}], "asks": [{"price": "0.03", "size": "100"}]},
                }
            },
            _riskless_boxes_cfg={
                "enable_v8_lp_2b_post_clinch_tail_lock": True,
                "v8_lp_2b_enable_paired_bid_for_qmin": True,
            },
        )
        r_2b = manage_v8_lp_2b_post_clinch_tail_lock(harv_2b, now_ts=now_f)
        self.assertEqual(r_2b["posted_count"], 1)
        self.assertEqual(len(posted_entries), 1)
        self.assertTrue(bool(harv_2b.active_positions["POS_CL1"].get("lp2b_paired_bid_order_id")))
        self.assertTrue(bool(harv_2b.active_positions["POS_CL1"].get("holding_rewards_enabled")))

        # 2) Mode 4B Stateful Canary: post Leg 1 (capped $15), cancel on Leg 2 drift, AND FOK Leg 2 on Leg 1 fill!
        canceled_4b = []
        fok_4b = []
        order_state = {"matched": 0.0, "status": "LIVE"}
        bk2_live = {"_ws_ts": now_f, "bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.53", "size": "100"}]}
        ex_4b = SimpleNamespace(
            dry_run=True,
            post_maker_entry_order=lambda tok, px, sz, **kw: {"success": True, "orderID": "M4B_OID_1"},
            get_order=lambda oid: {"id": oid, "status": order_state["status"], "size_matched": str(order_state["matched"])},
            get_order_status=lambda oid: {"id": oid, "status": order_state["status"], "size_matched": str(order_state["matched"]), "price": "0.45"},
            cancel_order=lambda oid: (canceled_4b.append(oid) or {"success": True}),
            execute_fok_order=lambda tok, px, sz, **kw: (fok_4b.append((tok, px, sz)) or {"success": True, "matched_size": sz, "avg_price": 0.53}),
            get_market_book=lambda tok: bk2_live,
        )
        harv_4b = SimpleNamespace(
            dry_run=True, executor=ex_4b, _last_known_collateral=150.0, closed_positions=[],
            _riskless_boxes_cfg={"enable_mode_4b_maker_fok_canary": True, "mode_4b_canary_clip_cap_usd": 15.0},
        )
        cand_4b = {
            "market_id": "993001", "leg_a_token_id": "T1", "leg_b_token_id": "T2",
            "fee_rate": 0.0,
            "leg_a_book": {"_ws_ts": now_f, "bids": [{"price": "0.44", "size": "100"}], "asks": [{"price": "0.47", "size": "100"}]},
            "leg_b_book": bk2_live,
        }
        r_en = step_v11_mode_4b_maker_fok_canary(harv_4b, candidates=[cand_4b], now_ts=now_f)
        self.assertEqual(r_en["active_slots"], 1)
        self.assertTrue(harv_4b.has_verified_stateful_maker_fok_orchestrator)
        self.assertEqual(r_en["actions"][0]["action"], "MODE_4B_LEG1_POSTED")
        self.assertEqual(r_en["actions"][0]["shares"], 15.0)

        # Drift Leg 2 ask from 0.53 -> 0.56 (0.45 + 0.56 = 1.01 > 0.996) -> instant $0.00-loss cancel!
        bk2_live["asks"] = [{"price": "0.56", "size": "100"}]
        bk2_live["_ws_ts"] = now_f + 1.0
        r_dr = step_v11_mode_4b_maker_fok_canary(harv_4b, candidates=[], now_ts=now_f + 1.0)
        self.assertEqual(r_dr["active_slots"], 0)
        self.assertEqual(canceled_4b, ["M4B_OID_1"])
        self.assertEqual(r_dr["actions"][0]["action"], "MODE_4B_CANCELLED_LEG2_DRIFT_ZERO_LOSS")

        # Re-enter and simulate Leg 1 fill -> immediate FOK Leg 2 lock!
        bk2_live["asks"] = [{"price": "0.53", "size": "100"}]
        bk2_live["_ws_ts"] = now_f + 2.0
        cand_4b["leg_a_book"]["_ws_ts"] = now_f + 2.0
        step_v11_mode_4b_maker_fok_canary(harv_4b, candidates=[cand_4b], now_ts=now_f + 2.0)
        order_state["matched"] = 15.0
        order_state["status"] = "MATCHED"
        bk2_live["_ws_ts"] = now_f + 3.0
        r_fill = step_v11_mode_4b_maker_fok_canary(harv_4b, candidates=[], now_ts=now_f + 3.0)
        self.assertEqual(r_fill["active_slots"], 0)
        self.assertEqual(len(fok_4b), 1)
        self.assertEqual(r_fill["actions"][0]["action"], "MODE_4B_LOCKED_COMPLETE")
        self.assertGreater(r_fill["actions"][0]["locked_edge_usd"], 0.0)

    # ------------------------------------------------------------------
    # P6: Isolated Fam L vs R1 Breakers, S2 Guarded WS, SP2 Stalk Relax
    # ------------------------------------------------------------------
    def test_06_p6_isolated_faml_r1_breakers_s2_ws_and_sp2_stalk_relax(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            prepare_sll_stalk_guard,
            register_clinched_ws_watch_cand_impl,
        )

        day_ts = 1_795_435_200.0
        rb_iso = {
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "faml_max_daily_loss_usd": 7.50,
            "faml_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
        }
        # LP_2A has -$8.50 loss -> MUST trip LP_2A ONLY, leaving B2/S2/SP2 100% UNBLOCKED!
        harv_iso = SimpleNamespace(
            dry_run=False,
            closed_positions=[
                {"sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET", "exit_ts": day_ts - 60, "net_pnl_usd": -8.50, "won": False},
            ],
        )
        v_faml = evaluate_r1_and_faml_daily_loss_breaker(harv_iso, rb_iso, sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET", now_ts=day_ts)
        self.assertIsNotNone(v_faml)
        self.assertIn("FAML_DAILY_LOSS_CAP_REACHED", v_faml)
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_iso, rb_iso, sleeve="B2_BARRIER_NO_LOCK", now_ts=day_ts))
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_iso, rb_iso, sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR", now_ts=day_ts))
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_iso, rb_iso, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=day_ts))

        # S2 Tier-1 guarded band (p_model=0.975) registers in WS Clinch Watchlist!
        harv_ws = SimpleNamespace(dry_run=True, executor=SimpleNamespace(dry_run=True), _clinched_ws_watchlist={})
        ok_ws_s2 = register_clinched_ws_watch_cand_impl(
            harv_ws,
            {
                "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "asset": "BTC",
                "leg_a_token_id": "S2_Y", "leg_a_opp_token_id": "S2_N", "leg_a_market_id": "m_s2",
                "p_model": 0.975, "expiry_ts": day_ts + 45.0,
            },
            now_ts=day_ts,
        )
        self.assertTrue(ok_ws_s2)

        # SP2 benign 1st outbid (repost_n_in=1) does NOT trigger 5m event-wide stalker lockout!
        harv_st = SimpleNamespace()
        cand_sp2 = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "event_id": "nba_ev1", "expiry_ts": day_ts + 1200.0}
        prepare_sll_stalk_guard(harv_st, "dk_sp2", cand_sp2, repost_n_in=1, posted_elapsed_s=5.0, default_max_repegs=3, b1_buried_s=20.0, now_ts=day_ts, is_outbid_now=True)
        self.assertEqual(getattr(harv_st, "_sll_event_stalk_until", {}), {})
        # 2nd outbid triggers bounded 45s (not 300s) cooldown
        prepare_sll_stalk_guard(harv_st, "dk_sp2", cand_sp2, repost_n_in=2, posted_elapsed_s=5.0, default_max_repegs=3, b1_buried_s=20.0, now_ts=day_ts, is_outbid_now=True)
        stalk_vals = list(getattr(harv_st, "_sll_event_stalk_until", {}).values())
        self.assertEqual(len(stalk_vals), 1)
        self.assertAlmostEqual(stalk_vals[0] - day_ts, 45.0, places=1)

    # ------------------------------------------------------------------
    # P7: profit_orchestrator Local Direct Probe, Command Center Rewards,
    #     and Zero-Trust PermissionGate Compliance
    # ------------------------------------------------------------------
    def test_07_p7_orchestrator_local_probe_command_center_and_zero_trust(self) -> None:
        from src.paa_os.profit_orchestrator import DominusProfitOrchestrator
        from src.paa_os.permissions import PermissionGate
        import scripts.dominus_command_center as dcc

        # 1) profit_orchestrator reads fresh local live state + lp_rewards_ledger directly!
        with tempfile.TemporaryDirectory() as tmp:
            root_t = Path(tmp)
            data_p = root_t / "data/polymarket"
            data_p.mkdir(parents=True, exist_ok=True)
            (data_p / "live_harvester_state.json").write_text(json.dumps({
                "updated_at_utc": "2026-11-23T05:00:00Z",
                "live_bankroll": 95.50,
                "total_account_equity": 234.10,
                "reconciled_nav_usd": 234.10,
                "current_equity_tier": "SCALE",
                "risk_halt": False,
                "active_positions": {},
                "closed_positions": [],
            }), encoding="utf-8")
            (data_p / "lp_rewards_ledger.json").write_text(json.dumps({
                "today_usd": 4.80, "yesterday_usd": 3.90, "trailing_7d_usd": 12.50,
                "updated_at_utc": "2026-11-23T05:00:00Z",
            }), encoding="utf-8")
            orch = DominusProfitOrchestrator(repo_root=root_t)
            snap = orch.supervisor.probe_remote_kraken_snapshot()
            self.assertIsNotNone(snap)
            self.assertEqual(snap["source"], "local-live-state-direct")
            self.assertAlmostEqual(float(snap["reconciled_nav_usd"]), 234.10, places=2)
            self.assertAlmostEqual(float(snap["official_lp_rewards_today_usd"]), 4.80, places=2)

        # 2) Command Center CLI & HTML surface Official LP Rewards + v11 engines
        self.assertIn("Official LP Rewards", dcc.HTML_PAGE)
        self.assertIn("lpRewToday", dcc.HTML_PAGE)
        cli_out = dcc.format_cli_summary({
            "fetched_at_utc": "2026-11-23T05:00:00Z",
            "load_avg": [0.2, 0.2, 0.2],
            "mem_mb": {"available": 2400, "total": 3907, "swap_total": 0},
            "polymarket_live": {"risk_halt": False, "bankroll_usd": 95.5, "equity_usd": 234.1},
            "pcl030_managed_risk": {
                "enabled": True, "lp2a_active_slots": 4, "lp2a_max_slots": 4,
                "lp2a_deployed_usd": 88.0, "lp2a_portfolio_cap_usd": 117.0,
                "lp2a_daily_pool_sum_usd": 850.0, "lp2a_scratch_cap_usd": 1.5,
                "r1_min_p_model": 0.965, "r1_clip_cap_usd": 7.5,
                "isolate_faml_and_r1_breakers": True, "breaker_tripped": False,
                "official_lp_rewards_today_usd": 4.80, "official_lp_rewards_yesterday_usd": 3.90,
                "official_lp_rewards_7d_usd": 12.50, "flash_split_enabled": True, "mode_4b_enabled": True,
            },
        })
        self.assertIn("Official LP Reward : Today=+$4.8000 pUSD", cli_out)
        self.assertIn("Breaker[ISOLATED]=ARMED", cli_out)
        self.assertIn("FlashSplit=ON, Mode4B=ON", cli_out)

        # 3) Zero-Trust PermissionGate verifies ZERO protected files touched across all v11.0 modified files
        autonomy_cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(autonomy_cfg)
        v11_files = [
            "src/polymarket_research/v8_profit_maximization_engines.py",
            "src/polymarket_research/full_throttle_pipeline.py",
            "src/polymarket_research/polymarket_live_executor.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/paa_os/profit_orchestrator.py",
            "scripts/dominus_command_center.py",
            "config/polymarket_strategy_and_risk.json",
            "tests/test_v110_all_six_profit_and_bottleneck_fixes.py",
        ]
        ok_zt, violations = gate.inspect_candidate_diff(v11_files, diff_text="+ # v11.0 verified diff")
        self.assertTrue(ok_zt, f"Zero-Trust PermissionGate violations: {violations}")
        self.assertEqual(violations, [])

    # ------------------------------------------------------------------
    # v11.1 Live-Audit Profit Bottleneck Regression Proofs
    # ------------------------------------------------------------------
    def test_08_v111_relayer_cap_conservation_rotation_parity_and_min_pool(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        # 1) Zero Missing Governance Keys Invariant: EVERY key in strategy JSON must exist in DEFAULT_HOLISTIC_CONFIG!
        from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG
        raw_strat = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        for sec_k, sec_v in raw_strat.items():
            if isinstance(sec_v, dict):
                def_v = DEFAULT_HOLISTIC_CONFIG.get(sec_k) or {}
                missing_k = [k for k in sec_v.keys() if k not in def_v]
                self.assertEqual(missing_k, [], f"Silent config drop risk in DEFAULT_HOLISTIC_CONFIG[{sec_k!r}]: {missing_k}")

        now_s = 1_795_435_200.0
        utc_day = time.strftime("%Y-%m-%d", time.gmtime(now_s))
        with tempfile.TemporaryDirectory() as tmp:
            q_file = Path(tmp) / "relayer_v2_quota_state.json"
            ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
            ex.dry_run = False
            ex.signature_type = 3
            ex._relayer_quota_state_path = q_file
            ex._relayer_daily_utc_day = utc_day
            ex._relayer_daily_submit_count = 75
            ex._relayer_quota_reset_wall_ts = 0.0
            ex._persist_relayer_quota_to_disk(now_s)

            # 1) Governance config sets relayer_daily_entry_cap=85 -> unblocks split at 75/85 while keeping 15 exits!
            self.assertEqual(ex.get_relayer_daily_entry_cap(), 85)
            self.assertEqual(ex.get_relayer_daily_entry_remaining(now_s), 10)
            defer_75, _, rsn_75 = ex.should_defer_relayer_v2_op("split:test75", now_ts=now_s)
            self.assertFalse(defer_75)
            self.assertEqual(rsn_75, "OK")
            ex._relayer_daily_submit_count = 85
            ex._persist_relayer_quota_to_disk(now_s)
            defer_85, _, rsn_85 = ex.should_defer_relayer_v2_op("split:test85", now_ts=now_s)
            self.assertTrue(defer_85)
            self.assertEqual(rsn_85, "DAILY_EXIT_RESERVE_GUARD")
            # Merge/redeem exits ALWAYS stay unblocked!
            defer_m, _, _ = ex.should_defer_relayer_v2_op("merge:test85", now_ts=now_s)
            self.assertFalse(defer_m)

            # 2) Yield Rotation Cluster-Cap Parity: MUST NOT merge weak slot chasing duplicate CAT_IPO_ANTHROPIC!
            cand_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(json.dumps({
                "generated_ts": now_s,
                "candidates": [
                    {
                        "market_id": "7209783", "event_id": "ev_anth2", "condition_id": "0x" + "12" * 32,
                        "question": "Will Anthropic close below its IPO price by November 27, 2026?",
                        "slug": "will-anthropic-close-below-ipo-nov-27",
                        "cluster_key": "CAT_IPO_ANTHROPIC",
                        "yes_token_id": "Y_ANTH2", "no_token_id": "N_ANTH2",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET", "opportunity_class": "CLASS_B",
                        "managed_faml_quoter": False, "end_ts": now_s + 5 * 86400.0,
                        "daily_pool_usd": 500.0, "rewards_min_size": 20.0, "our_quote_shares": 20.0,
                        "rewards_max_spread_cents": 6.5, "total_yield_usd_per_day": 9.50,
                        "worst_case_single_fill_pnl_per_share": 0.005,
                        "a_yes": 0.52, "a_no": 0.52, "ask_sum": 1.04,
                    },
                    {
                        "market_id": "7299999", "event_id": "ev_small", "condition_id": "0x" + "34" * 32,
                        "question": "Will highest temp in Warsaw be 3C on November 25?",
                        "slug": "warsaw-temp-nov-25",
                        "yes_token_id": "Y_WAR", "no_token_id": "N_WAR",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET", "opportunity_class": "CLASS_B",
                        "managed_faml_quoter": False, "end_ts": now_s + 2 * 86400.0,
                        "daily_pool_usd": 23.0, "rewards_min_size": 20.0, "our_quote_shares": 20.0,
                        "rewards_max_spread_cents": 4.5, "total_yield_usd_per_day": 2.50,
                        "worst_case_single_fill_pnl_per_share": 0.005,
                        "a_yes": 0.52, "a_no": 0.52, "ask_sum": 1.04,
                    },
                ],
            }), encoding="utf-8")
            bks_rot = {
                "Y_ANTH1": {"_ws_ts": now_s, "bids": [{"price": "0.50", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]},
                "N_ANTH1": {"_ws_ts": now_s, "bids": [{"price": "0.48", "size": "500"}], "asks": [{"price": "0.50", "size": "500"}]},
                "Y_WK": {"_ws_ts": now_s, "bids": [{"price": "0.50", "size": "50000"}], "asks": [{"price": "0.52", "size": "50000"}]},
                "N_WK": {"_ws_ts": now_s, "bids": [{"price": "0.48", "size": "50000"}], "asks": [{"price": "0.50", "size": "50000"}]},
                "Y_ANTH2": {"_ws_ts": now_s, "bids": [{"price": "0.50", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]},
                "N_ANTH2": {"_ws_ts": now_s, "bids": [{"price": "0.48", "size": "500"}], "asks": [{"price": "0.50", "size": "500"}]},
                "Y_WAR": {"_ws_ts": now_s, "bids": [{"price": "0.50", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]},
                "N_WAR": {"_ws_ts": now_s, "bids": [{"price": "0.48", "size": "500"}], "asks": [{"price": "0.50", "size": "500"}]},
            }
            merged_rot = []
            splits_rot = []
            ex_rot = SimpleNamespace(
                dry_run=True,
                get_market_book=lambda tok: bks_rot.get(tok, {}),
                get_order_status=lambda oid: {"status": "LIVE", "size_matched": "0"},
                cancel_order=lambda oid: {"success": True},
                merge_complete_set_positions=lambda cid, sh, **kw: (merged_rot.append(cid) or {"merged": True, "success": True}),
                split_complete_set_positions=lambda cid, sh, **kw: (splits_rot.append(cid) or {"split": True, "success": True}),
                post_maker_exit_order=lambda tok, px, sz, **kw: {"success": True, "orderID": f"OID_{tok}"},
                get_relayer_daily_entry_remaining=lambda now_ts=None: 20,
            )
            harv_rot = SimpleNamespace(
                dry_run=True,
                executor=ex_rot,
                _v8_lp_2a_candidates_path=cand_p,
                _last_known_collateral=184.0,
                live_bankroll=184.0,
                total_account_equity=229.0,
                closed_positions=[],
                pending_entry_intents={},
                active_positions={
                    "LP2A_ANTH1": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "market_id": "7208791", "event_id": "ev_anth1",
                        "condition_id": "0x" + "11" * 32, "yes_token_id": "Y_ANTH1", "no_token_id": "N_ANTH1",
                        "question": "Will Anthropic close below its IPO price by November 25, 2026?",
                        "slug": "will-anthropic-close-below-ipo-nov-25", "cluster_key": "CAT_IPO_ANTHROPIC",
                        "entry_shares": 25.0, "entry_cost_usd": 25.0, "remaining_cost_basis": 25.0,
                        "ask_yes_px": 0.52, "ask_no_px": 0.52, "ask_yes_order_id": "AY1", "ask_no_order_id": "AN1",
                        "daily_pool_usd": 500.0, "rewards_max_spread_cents": 6.5, "entry_ts": now_s - 2400.0,
                        "candle_expiry_ts": now_s + 5 * 86400.0, "filled_yes_shares": 0.0, "filled_no_shares": 0.0,
                        "_lp2a_live_est_daily_usd": 4.0,
                    },
                    "LP2A_WEAK": {
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET", "market_id": "7211111", "event_id": "ev_wk",
                        "condition_id": "0x" + "22" * 32, "yes_token_id": "Y_WK", "no_token_id": "N_WK",
                        "question": "Weak crowded pool", "slug": "weak-pool",
                        "entry_shares": 20.0, "entry_cost_usd": 20.0, "remaining_cost_basis": 20.0,
                        "ask_yes_px": 0.52, "ask_no_px": 0.52, "ask_yes_order_id": "AY2", "ask_no_order_id": "AN2",
                        "daily_pool_usd": 1.0, "rewards_max_spread_cents": 4.5, "entry_ts": now_s - 2400.0,
                        "candle_expiry_ts": now_s + 5 * 86400.0, "filled_yes_shares": 0.0, "filled_no_shares": 0.0,
                        "_lp2a_live_est_daily_usd": 0.10,
                    },
                },
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_enable_yield_rotation": True,
                    "v8_lp_2a_max_concurrent_slots": 2,
                    "v8_lp_2a_max_slot_usd": 25.0,
                    "v8_lp_2a_max_cluster_nav_pct": 0.15,
                    "v8_lp_2a_min_daily_pool_usd": 35.0,
                    "v8_lp_2a_rotation_min_hold_sec": 1800.0,
                    "v8_lp_2a_rotation_cooldown_sec": 900.0,
                    "v8_lp_2a_rotation_min_daily_relayer_headroom": 12,
                },
            )
            res_no_churn = step_v8_lp_2a_cover_floor_orchestrator(harv_rot, now_ts=now_s)
            self.assertEqual(len(merged_rot), 0, "Yield Rotation must NOT merge for cluster-cap-blocked Anthropic #2 or <$35/d Warsaw!")
            # 3) Phase B also respects v8_lp_2a_min_daily_pool_usd=35.0 (refuses $23/d Warsaw even with open slot!)
            harv_rot._riskless_boxes_cfg["v8_lp_2a_max_concurrent_slots"] = 4
            res_min_pool = step_v8_lp_2a_cover_floor_orchestrator(harv_rot, now_ts=now_s + 1.0)
            self.assertIsNone(res_min_pool["entered"])
            self.assertEqual(len(splits_rot), 0)

            # 4) Relayer Budget Conservation Mode disables Yield Rotation when remaining <= 12
            harv_rot.active_positions.pop("LP2A_ANTH1", None)
            harv_rot._riskless_boxes_cfg["v8_lp_2a_max_concurrent_slots"] = 1
            ex_rot.get_relayer_daily_entry_remaining = lambda now_ts=None: 10
            step_v8_lp_2a_cover_floor_orchestrator(harv_rot, now_ts=now_s + 2.0)
            self.assertEqual(len(merged_rot), 0, "Relayer Conservation Mode must skip optional yield rotation at <=12 remaining!")

    def test_09_v111_class_b_catalyst_filter_and_affordable_pool_ranking(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import InstrumentOrderBook, PeerModuleBridge

        now_f = 1_795_435_200.0
        end_iso = "2026-11-28T12:00:00Z"
        events = [
            {
                "id": "ev_gta", "title": "GTA VI", "slug": "gta-vi", "active": True, "closed": False, "endDate": end_iso,
                "markets": [{
                    "id": "7254827", "conditionId": "0x" + "aa" * 32,
                    "question": "Will ohnePixel finish GTA VI by November 28?", "slug": "ohnepixel-gta-vi",
                    "clobTokenIds": '["Y_GTA","N_GTA"]', "active": True, "closed": False, "acceptingOrders": True,
                    "rewardsDailyRate": 200.0, "rewardsMinSize": 20.0, "rewardsMaxSpread": 6.5, "endDate": end_iso,
                }],
            },
            {
                "id": "ev_big50", "title": "US Iran", "slug": "us-iran", "active": True, "closed": False, "endDate": end_iso,
                "markets": [{
                    "id": "6831496", "conditionId": "0x" + "bb" * 32,
                    "question": "US x Iran Effective Ceasefire by November 30?", "slug": "us-iran-ceasefire",
                    "clobTokenIds": '["Y_50","N_50"]', "active": True, "closed": False, "acceptingOrders": True,
                    "rewardsDailyRate": 175.0, "rewardsMinSize": 50.0, "rewardsMaxSpread": 4.5, "endDate": end_iso,
                }],
            },
            {
                "id": "ev_lon", "title": "London Weather", "slug": "london-weather", "active": True, "closed": False, "endDate": end_iso,
                "markets": [{
                    "id": "7279902", "conditionId": "0x" + "cc" * 32,
                    "question": "Will the highest temperature in London be 6C on November 25?", "slug": "london-temp-6c",
                    "clobTokenIds": '["Y_20","N_20"]', "active": True, "closed": False, "acceptingOrders": True,
                    "rewardsDailyRate": 53.0, "rewardsMinSize": 20.0, "rewardsMaxSpread": 4.5, "endDate": end_iso,
                }],
            },
        ]
        raw_y = {"bids": [{"price": "0.49", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]}
        raw_n = {"bids": [{"price": "0.49", "size": "500"}], "asks": [{"price": "0.52", "size": "500"}]}
        books = {}
        for mid, yt, nt in (("7254827", "Y_GTA", "N_GTA"), ("6831496", "Y_50", "N_50"), ("7279902", "Y_20", "N_20")):
            books[yt] = InstrumentOrderBook.from_raw(yt, raw_y, market_id=mid, tick_size=0.01, book_timestamp_sec=now_f)
            books[nt] = InstrumentOrderBook.from_raw(nt, raw_n, market_id=mid, tick_size=0.01, book_timestamp_sec=now_f)

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            # Seed stale LKG GTA VI entry to prove LKG retention also purges catalyst-blocked markets
            out_p.write_text(json.dumps({
                "generated_ts": now_f - 30.0,
                "candidates": [{
                    "market_id": "7254999", "question": "Will Jynxzi finish GTA VI by November 30?",
                    "slug": "jynxzi-gta-vi", "yes_token_id": "Y_OLD", "no_token_id": "N_OLD",
                    "end_ts": now_f + 4 * 86400.0, "worst_case_single_fill_pnl_per_share": 0.005,
                    "velocity_bps_per_hr": 50.0, "total_yield_usd_per_day": 5.0,
                }],
            }), encoding="utf-8")
            bridge = PeerModuleBridge()
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events, books, out_path=out_p, reconciled_nav_usd=229.0,
                allow_managed_faml=True, now_ts=now_f,
            )
            mids = [c["market_id"] for c in res["payload"]["candidates"]]
            self.assertNotIn("7254827", mids, "CLASS_B GTA VI streamer market must be filtered out!")
            self.assertNotIn("7254999", mids, "Stale LKG GTA VI streamer market must be purged!")
            self.assertEqual(mids[0], "7279902", "Affordable <=$25 pool must rank FIRST ahead of minSz=50 pool!")

    def test_10_v111_mode_4b_c1_ws_producer_tick_recheck_and_alpha124_ram_cure(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            populate_v11_mode_4b_candidates_from_c1_ws,
            step_v11_mode_4b_maker_fok_canary,
        )

        now_f = 1_795_435_200.0
        # 1) Mode 4B auto-feeds directly from harvester._c1_pair_by_tok without manual queue injection!
        ws_books = {
            "C1_A": {"_ws_ts": now_f, "bids": [{"price": "0.43", "size": "100"}], "asks": [{"price": "0.48", "size": "100"}]},
            "C1_B": {"_ws_ts": now_f, "bids": [{"price": "0.51", "size": "100"}], "asks": [{"price": "0.53", "size": "100"}]},
        }
        posted_m4_args = []
        hedge_calls_m4 = []
        m4_st = {"matched": 0.0, "status": "LIVE"}
        ex_m4 = SimpleNamespace(
            dry_run=True,
            post_maker_entry_order=lambda tok, px, notl, **kw: (
                posted_m4_args.append((tok, px, notl))
                or {"success": True, "orderID": f"M4B_{tok}", "shares": float(int(notl / px))}
            ),
            get_order_status=lambda oid: {"id": oid, "status": m4_st["status"], "size_matched": str(m4_st["matched"]), "price": "0.44"},
            execute_maker_anchor_hedge_or_unwind=lambda **kw: (
                hedge_calls_m4.append(kw)
                or {"success": True, "shares": kw["anchor_matched_shares"], "leg_2": {"price": 0.53, "matched_shares": kw["anchor_matched_shares"]}}
            ),
            get_market_book=lambda tok: ws_books.get(tok, {}),
        )
        harv_m4 = SimpleNamespace(
            dry_run=True,
            executor=ex_m4,
            _last_known_collateral=150.0,
            active_positions={},
            closed_positions=[],
            _c1_pair_by_tok={
                "C1_A": {
                    "tok_a": "C1_A", "tok_b": "C1_B", "market_id": "994001", "condition_id": "0x" + "dd" * 32,
                    "expiry_ts": now_f + 3600.0, "neg_risk": False, "fee_rate": 0.0,
                }
            },
            _riskless_boxes_cfg={"enable_mode_4b_maker_fok_canary": True, "mode_4b_canary_clip_cap_usd": 15.0},
        )
        auto_cands = populate_v11_mode_4b_candidates_from_c1_ws(harv_m4, now_ts=now_f)
        self.assertEqual(len(auto_cands), 1)
        self.assertEqual(auto_cands[0]["leg_a_token_id"], "C1_A")
        r_m4 = step_v11_mode_4b_maker_fok_canary(harv_m4, now_ts=now_f)
        self.assertEqual(r_m4["active_slots"], 1)
        self.assertEqual(r_m4["actions"][0]["action"], "MODE_4B_LEG1_POSTED")
        # Exact notional_usd passed (15 * 0.44 = $6.605, NOT $15.00 -> exact 15 shares!)
        self.assertAlmostEqual(posted_m4_args[0][2], 15.0 * 0.44 + 0.005, places=3)
        self.assertEqual(r_m4["actions"][0]["shares"], 15.0)
        # Simulate Leg 1 fill -> calls execute_maker_anchor_hedge_or_unwind AND records active complete-set for PAAAccountant!
        m4_st["matched"] = 15.0
        m4_st["status"] = "MATCHED"
        r_m4_lock = step_v11_mode_4b_maker_fok_canary(harv_m4, now_ts=now_f + 1.0)
        self.assertEqual(len(hedge_calls_m4), 1)
        self.assertEqual(r_m4_lock["actions"][0]["action"], "MODE_4B_LOCKED_COMPLETE")
        self.assertEqual(len(harv_m4.active_positions), 1)
        pos_m4 = next(iter(harv_m4.active_positions.values()))
        self.assertEqual(pos_m4["box_type"], "COMPLETE_SET")
        self.assertEqual(pos_m4["entry_shares"], 15.0)

        # 2) get_token_metadata_async rechecks /tick-size when cached_tk == 0.001 and price_hint == 0.991
        src_exec = (REPO_ROOT / "src/polymarket_research/polymarket_live_executor.py").read_text(encoding="utf-8")
        self.assertIn("cached_tk <= 0.01 and at_bnd", src_exec)
        # 3) alpha124 RAM leak fixes verified (RB-N5 slim cands cache, _rb_cap=1024, _cond1_dyn_due 30s throttle, fast refresh log key)
        src_rpv2 = (REPO_ROOT / "src/polymarket_research/riskless_protocol_v2_expansion.py").read_text(encoding="utf-8")
        self.assertIn("_rb_n5_cumulative_cands_cache", src_rpv2)
        src_a124 = (REPO_ROOT / "src/polymarket_research/alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        self.assertIn("_rb_cap = 1024 if _bridge_cache_mode else 384", src_a124)
        self.assertIn("_last_cond1_dyn_scan_ts", src_a124)
        src_harv = (REPO_ROOT / "src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn('res.get("candidate_count", res.get("exported_count", 0))', src_harv)

    def test_11_v112_strict_calm_mode_center_book_band_and_3slot_mode4b(self) -> None:
        from src.polymarket_research.v8_profit_maximization_engines import classify_lp2a_catalyst_and_cluster
        from src.polymarket_research.full_throttle_pipeline import InstrumentOrderBook, PeerModuleBridge
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
            step_v11_mode_4b_maker_fok_canary,
        )

        # 1) Always blocks CZ tweet-counts, geopolitical ceasefire, scandal, outages
        for q_blk in (
            "Will CZ post 40-59 posts from November 17 to November 24, 2026?",
            "US x Iran Effective Ceasefire by November 30?",
            "Fourth Jensen Huang affair reported by November 30?",
            "Will it be confirmed that a software or configuration error caused the outage?",
        ):
            blk, _, _ = classify_lp2a_catalyst_and_cluster(q_blk, strict_calm_mode=False)
            self.assertTrue(blk, f"Expected always-blocked catalyst: {q_blk}")

        # 2) strict_calm_mode=True blocks ALL Anthropic/OpenAI IPO & macro central bank markets at ANY TTE,
        #    while keeping calm weather pools 100% open!
        for q_strict in (
            "Will Anthropic close below its IPO price by November 23, 2026?",
            "Will Anthropic close below its IPO price by November 27, 2026?",
            "Will Canada's November 2026 unemployment rate be 6.7%?",
            "Will the Bank of Canada make no change to the target for the overnight rate?",
            "Will Alibaba have the best Chinese AI model at the end of 2026?",
        ):
            blk_s, _, _ = classify_lp2a_catalyst_and_cluster(q_strict, rem_tte_sec=86400.0 * 10, strict_calm_mode=True)
            self.assertTrue(blk_s, f"strict_calm_mode must block jump catalyst: {q_strict}")
        blk_wx, _, ck_wx = classify_lp2a_catalyst_and_cluster(
            "Will the highest temperature in Singapore be 32°C on November 25?", rem_tte_sec=86400.0 * 2, strict_calm_mode=True
        )
        self.assertFalse(blk_wx)
        self.assertEqual(ck_wx, "CAT_WEATHER_SINGAPORE")

        # 3) Center-book midpoint guard [0.22, 0.78] rejects 12c/91c extreme-tail traps while admitting 45c/59c calm pools!
        now_f = 1_795_439_500.0
        harv_mid = SimpleNamespace(dry_run=True, executor=SimpleNamespace(dry_run=True))
        ok_tail, meta_tail = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_mid,
            {
                "market_id": "7290001", "condition_id": "0x" + "11" * 32,
                "question": "Will the highest temperature in Beijing be 2°C on November 25?",
                "yes_token_id": "YT", "no_token_id": "NT", "daily_pool_usd": 45.0, "rewards_max_spread_cents": 4.5,
                "yes_book": {"_ws_ts": now_f, "bids": [{"price": "0.10", "size": "500"}], "asks": [{"price": "0.12", "size": "500"}]},
                "no_book": {"_ws_ts": now_f, "bids": [{"price": "0.89", "size": "500"}], "asks": [{"price": "0.91", "size": "500"}]},
            },
            now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True,
            strict_calm_mode=True, min_entry_midpoint=0.22, max_entry_midpoint=0.78,
        )
        self.assertFalse(ok_tail)
        self.assertEqual(meta_tail.get("reason"), "LP_2A_EXTREME_MIDPOINT_TAIL")

        ok_calm, _ = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            harv_mid,
            {
                "market_id": "7290002", "condition_id": "0x" + "22" * 32,
                "question": "Will the highest temperature in Singapore be 32°C on November 25?",
                "yes_token_id": "YC", "no_token_id": "NC", "daily_pool_usd": 45.0, "rewards_max_spread_cents": 4.5,
                "yes_book": {"_ws_ts": now_f, "bids": [{"price": "0.43", "size": "500"}], "asks": [{"price": "0.45", "size": "500"}]},
                "no_book": {"_ws_ts": now_f, "bids": [{"price": "0.56", "size": "500"}], "asks": [{"price": "0.59", "size": "500"}]},
            },
            now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True,
            strict_calm_mode=True, min_entry_midpoint=0.22, max_entry_midpoint=0.78,
        )
        self.assertTrue(ok_calm)

        # 4) Mode 4B scales cleanly to 3 simultaneous uncorrelated 0%-fee slots in a single tick!
        ws_3 = {
            f"A{i}": {"_ws_ts": now_f, "bids": [{"price": "0.43", "size": "100"}], "asks": [{"price": "0.48", "size": "100"}]}
            for i in range(1, 5)
        }
        ws_3.update({
            f"B{i}": {"_ws_ts": now_f, "bids": [{"price": "0.51", "size": "100"}], "asks": [{"price": "0.53", "size": "100"}]}
            for i in range(1, 5)
        })
        ex_3 = SimpleNamespace(
            dry_run=True,
            post_maker_entry_order=lambda tok, px, notl, **kw: {"success": True, "orderID": f"OID_{tok}", "shares": float(int(notl / px))},
            get_market_book=lambda tok: ws_3.get(tok, {}),
        )
        harv_3 = SimpleNamespace(
            dry_run=True, executor=ex_3, _last_known_collateral=200.0, active_positions={}, closed_positions=[],
            _c1_pair_by_tok={
                f"A{i}": {"tok_a": f"A{i}", "tok_b": f"B{i}", "market_id": f"99500{i}", "condition_id": f"0x{i:064x}", "expiry_ts": now_f + 3600.0, "neg_risk": False, "fee_rate": 0.0}
                for i in range(1, 5)
            },
            _riskless_boxes_cfg={"enable_mode_4b_maker_fok_canary": True, "mode_4b_canary_clip_cap_usd": 15.0, "mode_4b_max_concurrent_slots": 3},
        )
        r3 = step_v11_mode_4b_maker_fok_canary(harv_3, now_ts=now_f)
        self.assertEqual(r3["active_slots"], 3)
        self.assertEqual(len(r3["actions"]), 3)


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
