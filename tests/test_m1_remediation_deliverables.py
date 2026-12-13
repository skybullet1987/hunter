
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class TestM1RemediationDeliverables(unittest.TestCase):
    def test_deliverable1_clob_open_orders_cache_refreshes_when_no_active_positions(self) -> None:
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        import src.polymarket_research.riskless_protocol_v2_expansion as rp2_mod

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(hv_mod, "DATA_DIR", Path(tmp)),
                mock.patch.object(hv_mod, "STATE_FILE", Path(tmp) / "live_harvester_state.json"),
                mock.patch.dict(
                    hv_mod.GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                    {"single_leg_post_clinch_only_mode": False},
                ),
            ):
                harv = hv_mod.PolymarketLiveHarvester(dry_run=True, allow_cli_concurrency=True)
                harv.dry_run = False
                harv.executor = SimpleNamespace(dry_run=False, client=object(), get_open_orders=lambda **kw: [])
                harv.active_positions = {}
                harv._last_idle_clob_cache_mono = 0.0
                calls = []

                def _fake_refresh(hv_arg, orders_arg, min_interval_sec=5.0):
                    calls.append((hv_arg is harv, orders_arg, min_interval_sec))

                with mock.patch.object(rp2_mod, "refresh_clob_open_orders_cache_impl", side_effect=_fake_refresh):
                    asyncio.run(harv.check_resolutions_and_manage_positions())
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0][0])
                self.assertEqual(calls[0][2], 5.0)

    def test_deliverable2_tick_size_no_overwrite_and_no_subcent_guess(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            emit_single_leg_maker_lock_cand_impl,
            quantize_dynamic_tick_price,
        )

        # Explicit 0.01 tick >= 0.96 MUST stay 0.01 (never overwritten to 0.001)
        px_01, tk_01, _ = quantize_dynamic_tick_price(0.974, side="BUY", explicit_tick_size=0.01)
        self.assertAlmostEqual(tk_01, 0.01, places=6)
        self.assertAlmostEqual(px_01, 0.97, places=6)

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            cand_p = tp / "cands.jsonl"
            st_p = tp / "state.json"
            tok = "8888" * 10
            opp = "7777" * 10
            dm = SimpleNamespace(single_scan=False, _last_d1_live_emit_ts={}, _token_tick_sizes={})
            # Book at 0.98 with no subcent levels and no explicit tick defaults to 0.01 (bid=0.99), NOT 0.001 (0.981)
            ok = emit_single_leg_maker_lock_cand_impl(
                dm,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="POL",
                dedupe_key="M1_TICK_DEF_01",
                pair_dedupe_key="M1_TICK_DEF_01",
                token_id=tok,
                opp_token_id=opp,
                market_id="9001",
                condition_id="0x" + "11" * 32,
                side_label="YES",
                display_label="M1 Tick Test",
                bk_win={"bids": [{"price": "0.98", "size": "50"}], "asks": []},
                bk_opp={"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.02", "size": "50"}]},
                neg_risk=False,
                close_ts=time.time() + 1800.0,
                now_ts=time.time(),
                min_resting_bid=0.90,
                max_resting_bid=0.995,
                min_maker_edge=0.005,
                max_opp_bid=0.02,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=lambda bids: (max((float(b["price"]) for b in (bids or [])), default=0.0), 50.0),
                cand_file=cand_p,
                default_cand_path=cand_p,
                state_file=st_p,
                default_state_path=st_p,
            )
            self.assertTrue(ok)
            row = json.loads(cand_p.read_text(encoding="utf-8").splitlines()[-1])
            self.assertAlmostEqual(float(row["leg_a_tick_size"]), 0.01, places=6)
            self.assertAlmostEqual(float(row["anchor_bid_px"]), 0.99, places=6)

    def test_deliverable4abcde_scale_sizing_d1_decoupling_dust_outbid_and_zero_fill_reasons(self) -> None:
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            PROTOCOL_V2_MATH_SLEEVES,
            eval_sll_fresh_book_and_peg,
            verify_cross_market_2leg_unwind_bid_depth,
            walk_2l_live_clip_with_seed_fallback,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            HEALTHY_R0_DECOUPLED_SLEEVES,
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_sll_maker_r0_graduation_gate,
        )

        # 4d: UMA_READY1_LIVENESS_PRIORITY removed from PROTOCOL_V2_MATH_SLEEVES
        self.assertNotIn("UMA_READY1_LIVENESS_PRIORITY", PROTOCOL_V2_MATH_SLEEVES)
        self.assertIn("C1_BINARY_COMPLETE_SET", HEALTHY_R0_DECOUPLED_SLEEVES)

        # 4a: Instant-merge C1 budget scales up cleanly at SCALE NAV=$260
        bk_deep = {"asks": [{"price": "0.49", "size": "200.0"}], "bids": [{"price": "0.48", "size": "200.0"}]}
        leg_0 = {"fee_rate": 0.0, "fee_exponent": 1.0}
        w_c1 = walk_2l_live_clip_with_seed_fallback(bk_deep, bk_deep, leg_0, leg_0, 0.995, nav_usd=260.0, is_instant_merge=True)
        self.assertTrue(w_c1["filled"])
        self.assertGreaterEqual(int(w_c1["shares"]), 70)

        # 4b: Healthy R0 sleeves decoupled when D1_SAME_ORACLE_DOMINANCE_BOX has losses
        now = time.time()
        hv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            enforce_standing_r0_mandate=True,
            enforce_gatling_sizing=True,
            max_exposure=260.0,
            _live_sleeve_graduation_stats=lambda sl: (0, 0, 1, -5.0) if sl == "D1_SAME_ORACLE_DOMINANCE_BOX" else (0, 0, 0, 0.0),
            _is_v5_unleashed_active=lambda: True,
        )
        sh_d1_bad = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 5, "losses": 2, "win_rate_pct": 60.0, "realized_pnl_t1000_usd": -12.0},
            "C1_BINARY_COMPLETE_SET": {"closed": 12, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 18.0},
            "BOND1_UMA_RESOLUTION_CARRY": {"closed": 10, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 10.0},
        }
        rb_cfg = {"strict_pure_riskless_mode": True, "paused_riskless_sleeves": []}
        ok_c1, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            hv,
            {"box_type": "COMPLETE_SET", "p_model": 1.0, "expiry_ts": now + 3600.0, "box_cost_net": 0.985, "leg_a_condition_id": "0x1", "leg_b_condition_id": "0x1"},
            box_type="COMPLETE_SET",
            sleeve_src="C1_BINARY_COMPLETE_SET",
            cand_asset="BTC",
            zero_fee_box=True,
            zf_c1_merge_ok=True,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map=sh_d1_bad,
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_cfg,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now,
        )
        self.assertTrue(ok_c1)
        ok_b1, _, _ = evaluate_sll_maker_r0_graduation_gate(
            hv,
            {"p_model": 1.0, "rem_sec": 3600.0},
            "BOND1_UMA_RESOLUTION_CARRY",
            sh_d1_bad,
            rb_cfg,
            {},
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertTrue(ok_b1)

        # 4b: Spread-bounded unwind depth check rejects wide illiquid spread at high entry box_net
        bk_wide_a = {"bids": [{"price": "0.35", "size": "40.0"}], "asks": [{"price": "0.49", "size": "40.0"}]}
        bk_wide_b = {"bids": [{"price": "0.48", "size": "40.0"}], "asks": [{"price": "0.49", "size": "40.0"}]}
        self.assertEqual(
            verify_cross_market_2leg_unwind_bid_depth(bk_wide_a, bk_wide_b, 10, 0.49, 0.49, fresh_box_net=0.98),
            "FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH",
        )

        # 4c: <= $15 dust outbid joins at max_rb with _fifo_rank1_verified=False instead of BOND1_OUTBID_ABOVE_CAP
        cand_dust = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "leg_a_tick_size": 0.001}
        rej_dust, _, post_px_dust, _, _ = eval_sll_fresh_book_and_peg(
            {"bids": [{"price": "0.997", "size": "10.0"}, {"price": "0.995", "size": "20.0"}], "asks": []},
            {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
            cand_dust,
            0.995,
            0.94,
            0.995,
            0.008,
            13.0,
            0.001,
            True,
            True,
            False,
            False,
            0,
            350.0,
        )
        self.assertIsNone(rej_dust)
        self.assertAlmostEqual(float(post_px_dust), 0.995, places=4)
        self.assertFalse(bool(cand_dust.get("_fifo_rank1_verified", True)))

        # 4e + 4b harvester gate: UNVERIFIED_D1_STRIKE_SOURCE and zero_fill_model_reasons
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(hv_mod, "DATA_DIR", Path(tmp)),
                mock.patch.object(hv_mod, "STATE_FILE", Path(tmp) / "live_harvester_state.json"),
                mock.patch.dict(
                    hv_mod.GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                    {"single_leg_post_clinch_only_mode": False},
                ),
            ):
                harv = hv_mod.PolymarketLiveHarvester(dry_run=True, allow_cli_concurrency=True)
                harv.dry_run = False
                harv._startup_reconciled = True
                harv.holistic_v5_live_mode = True
                harv.executor.dry_run = False
                harv.executor.client = object()
                harv.executor.get_market_book = lambda tid: {"bids": [], "asks": []}
                harv.enforce_pure_riskless_mode = True
                harv.enforce_standing_r0_mandate = True
                harv._last_known_collateral = 260.0
                res_unver = asyncio.run(
                    harv.maybe_execute_graduated_d1_box_async(
                        {
                            "box_id": "D1_NO_STRIKE_VER",
                            "box_type": "DOMINANCE",
                            "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                            "asset": "BTC",
                            "dedupe_key": "dk_no_ver",
                            "shares": 10,
                            "box_cost_net": 0.96,
                            "ts_unix": now,
                            "expiry_ts": now + 300.0,
                            "corridor_bps": 10.0,
                            "k_low": 90000.0,
                            "k_high": 91000.0,
                            "leg_a_strike": 90000.0,
                            "leg_b_strike": 91000.0,
                            "leg_a_side": "UP",
                            "leg_b_side": "DOWN",
                            "leg_a_token_id": "11" * 10,
                            "leg_b_token_id": "22" * 10,
                            "leg_a_market_id": "m1",
                            "leg_b_market_id": "m2",
                        }
                    )
                )
                self.assertFalse(res_unver["executed"])
                self.assertIn("UNVERIFIED_D1_STRIKE_SOURCE", str(res_unver["reason"]))
                zf_reasons = harv._build_zero_fill_model_reasons({})
                self.assertIsInstance(zf_reasons, dict)
                self.assertGreaterEqual(len(zf_reasons), 1)

    def test_deliverable5_executor_defense_in_depth_and_alpha124_bridge_veto(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {"strict_pure_riskless_mode": True, "enable_guarded_r1_canaries_live": False},
        ):
            for r1_sl in (
                "SP2_NBA_ENDGAME_LOCK",
                "B2_BARRIER_NO_LOCK",
                "S2_EXACT_TWAP_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            ):
                expected_veto = f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{r1_sl}"
                self.assertEqual(ex._check_executor_strict_r0_sleeve(r1_sl), expected_veto)
                res_snipe = ex.execute_snipe_order("t1", "tok1", "YES", 10.0, 0.99, sleeve_source=r1_sl)
                self.assertFalse(bool(res_snipe.success))
                self.assertEqual(res_snipe.error, expected_veto)
            self.assertIsNone(ex._check_executor_strict_r0_sleeve("BOND1_UMA_RESOLUTION_CARRY"))

            called = []
            dummy_dm = SimpleNamespace(
                _zero_fill_model_reasons={},
                _record_zero_fill_model_reason=lambda reason, sleeve="": Alpha124ShadowDaemon._record_zero_fill_model_reason(dummy_dm, reason, sleeve),
                _record_live_bridge_emit=lambda sl, ok: ok,
            )
            blocked = Alpha124ShadowDaemon._bridge_call(
                dummy_dm,
                lambda *a, **kw: called.append(True) or True,
                sleeve_source="B2_BARRIER_NO_LOCK",
            )
            self.assertFalse(blocked)
            self.assertFalse(called)
            self.assertEqual(dummy_dm._zero_fill_model_reasons.get("B2_BARRIER_NO_LOCK:STRICT_R0_GUARDED_R1_QUARANTINED"), 1)

    def test_deliverable4_d1fast_strike_sources_verified_and_zero_fill_schema_aggregation(self) -> None:
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            build_zero_fill_model_reasons_impl,
            check_d1_strike_sources_verified_impl,
            maybe_emit_recorder_fast_riskless_ipc,
        )

        now = time.time()
        sink: list = []
        rec = SimpleNamespace(
            asset="BTC",
            _test_cand_sink=sink,
            market_15m={
                "market_id": "m15_1",
                "condition_id": "0x" + "a1" * 32,
                "expiry_ts": now + 240.0,
                "authoritative_chainlink_open": 90000.0,
                "fee_metadata": {"fee_rate_market": 0.0},
            },
            market_5m={
                "market_id": "m5_1",
                "condition_id": "0x" + "b2" * 32,
                "expiry_ts": now + 240.0,
                "authoritative_chainlink_open": 90200.0,
                "fee_metadata": {"fee_rate_market": 0.0},
            },
        )
        snap = {
            "asset": "BTC",
            "m15": {
                "market_id": "m15_1",
                "condition_id": "0x" + "a1" * 32,
                "expiry_ts": now + 240.0,
                "authoritative_chainlink_open": 90000.0,
                "UP": {
                    "token_id": "tok_u15",
                    "best_ask": 0.45,
                    "best_bid": 0.43,
                    "ask_size_l1": 30.0,
                    "age_book_ms": 20.0,
                    "raw_top_bids": [["0.43", "30"]],
                    "raw_top_asks": [["0.45", "30"]],
                },
                "DOWN": {
                    "token_id": "tok_d15",
                    "best_ask": 0.57,
                    "best_bid": 0.55,
                    "ask_size_l1": 30.0,
                    "age_book_ms": 20.0,
                    "raw_top_bids": [["0.55", "30"]],
                    "raw_top_asks": [["0.57", "30"]],
                },
            },
            "m5": {
                "market_id": "m5_1",
                "condition_id": "0x" + "b2" * 32,
                "expiry_ts": now + 240.0,
                "authoritative_chainlink_open": 90200.0,
                "UP": {
                    "token_id": "tok_u5",
                    "best_ask": 0.57,
                    "best_bid": 0.55,
                    "ask_size_l1": 30.0,
                    "age_book_ms": 20.0,
                    "raw_top_bids": [["0.55", "30"]],
                    "raw_top_asks": [["0.57", "30"]],
                },
                "DOWN": {
                    "token_id": "tok_d5",
                    "best_ask": 0.45,
                    "best_bid": 0.43,
                    "ask_size_l1": 30.0,
                    "age_book_ms": 20.0,
                    "raw_top_bids": [["0.43", "30"]],
                    "raw_top_asks": [["0.45", "30"]],
                },
            },
        }
        cnt = maybe_emit_recorder_fast_riskless_ipc(rec, snap, now)
        self.assertGreaterEqual(cnt, 1)
        d1_cands = [c for c in sink if c.get("box_type") == "DOMINANCE"]
        self.assertEqual(len(d1_cands), 1)
        cand_d1 = d1_cands[0]
        self.assertIs(cand_d1.get("strike_sources_verified"), True)

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            with mock.patch.object(hv_mod, "DATA_DIR", tp):
                harv = hv_mod.PolymarketLiveHarvester(dry_run=True, allow_cli_concurrency=True)
                harv.dry_run = False
                harv._startup_reconciled = True
                harv.holistic_v5_live_mode = True
                harv.executor.dry_run = False
                harv.executor.client = object()
                harv.executor.get_market_book = lambda tid: {"bids": [{"price": "0.46", "size": "30"}], "asks": [{"price": "0.48", "size": "30"}]}
                harv.enforce_pure_riskless_mode = True
                harv.enforce_standing_r0_mandate = True
                harv._last_known_collateral = 260.0
                self.assertIsNone(check_d1_strike_sources_verified_impl(harv, cand_d1, "BTC"))
                res_d1 = asyncio.run(harv.maybe_execute_graduated_d1_box_async(cand_d1))
                self.assertNotIn("UNVERIFIED_D1_STRIKE_SOURCE", str((res_d1 or {}).get("reason") or ""))

            # zero_fill_model_reasons schema: parses SLEEVE:REASON without bogus keys or false NO_ACTIVE_MARKETS_IN_UNIVERSE
            a124_dir = tp / "alpha124"
            a124_dir.mkdir(parents=True, exist_ok=True)
            (a124_dir / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "live_bridge_telemetry": {
                            "zero_fill_model_reasons": {
                                "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX:2L_BOX_DEPTH_OR_CAP_NOT_MET": 5,
                                "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX:MINOR_OTHER": 1,
                                "B2_BARRIER_NO_LOCK:STRICT_R0_GUARDED_R1_QUARANTINED": 3,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            harv_zf = SimpleNamespace(dry_run=True)
            zf_map = build_zero_fill_model_reasons_impl(
                harv_zf,
                {},
                data_dir=tp,
                pipeline_root=tp,
                rb_snap={"paused_riskless_sleeves": ["B2_BARRIER_NO_LOCK"]},
                now_ts=now,
            )
            self.assertEqual(zf_map.get("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"), "2L_BOX_DEPTH_OR_CAP_NOT_MET")
            self.assertEqual(zf_map.get("B2_BARRIER_NO_LOCK"), "PAUSED_BY_GOVERNANCE")
            self.assertFalse(any(":" in k for k in zf_map.keys()))

    def test_deliverable2_challenger1_subcent_0991_regressions_blocked(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            emit_single_leg_maker_lock_cand_impl,
            eval_sll_fresh_book_and_peg,
            eval_sll_live_book_poll,
        )

        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            captured: list = []

            def _cap(_s, pl, *_a, **_kw):
                captured.append(dict(pl))
                return True

            dm_01 = SimpleNamespace(single_scan=False, _last_d1_live_emit_ts={}, _token_tick_sizes={"tok_a": 0.01})
            bk_noisy_01 = {
                "minimum_tick_size": "0.01",
                "bids": [{"price": 0.99, "size": 40}, {"price": 0.965, "size": 5}],
                "asks": [{"price": 1.00, "size": 40}],
                "_s2_meta": {"volume24hr": 1000.0},
            }
            bk_opp = {"bids": [{"price": 0.001, "size": 50}], "asks": [{"price": 0.01, "size": 50}]}
            with mock.patch("src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand", side_effect=_cap):
                for idx_t, tgt_px in enumerate((None, 0.991)):
                    ok = emit_single_leg_maker_lock_cand_impl(
                        dm_01,
                        sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                        asset="ETH",
                        dedupe_key=f"CH1_01_{idx_t}",
                        pair_dedupe_key=f"CH1_P_{idx_t}",
                        token_id="tok_a",
                        opp_token_id="tok_o",
                        market_id="7001",
                        condition_id="0x" + "70" * 32,
                        side_label="YES",
                        display_label="CH1 Noise Test",
                        bk_win=bk_noisy_01,
                        bk_opp=bk_opp,
                        neg_risk=False,
                        close_ts=now + 1800.0,
                        now_ts=now,
                        min_resting_bid=0.94,
                        max_resting_bid=0.996,
                        min_maker_edge=0.004,
                        max_opp_bid=0.02,
                        hold_to_maturity=True,
                        p_model=1.0,
                        target_bid_px=tgt_px,
                        maker_rebate_ps=0.0,
                        extract_best_bid_fn=lambda bids: (max((float(b["price"]) for b in (bids or [])), default=0.0), 40.0),
                        cand_file=tp / "c.jsonl",
                        default_cand_path=tp / "c.jsonl",
                        state_file=tp / "s.json",
                        default_state_path=tp / "s.json",
                    )
                    self.assertTrue(ok)
            self.assertEqual(len(captured), 2)
            for row in captured:
                self.assertAlmostEqual(float(row["leg_a_tick_size"]), 0.01, places=6)
                self.assertAlmostEqual(float(row["anchor_bid_px"]), 0.99, places=6)

            # Preservation check: explicit 0.001 in _token_tick_sizes still overrides stale bk_win 0.01
            captured.clear()
            dm_ws_001 = SimpleNamespace(single_scan=True, _last_d1_live_emit_ts={}, _token_tick_sizes={"tok_ws": "0.001"})
            with mock.patch("src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand", side_effect=_cap):
                ok_ws = emit_single_leg_maker_lock_cand_impl(
                    dm_ws_001,
                    sleeve_source="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    asset="NBA",
                    dedupe_key="CH1_WS_001",
                    pair_dedupe_key="CH1_WS_P",
                    token_id="tok_ws",
                    opp_token_id="tok_o",
                    market_id="7002",
                    condition_id="0x" + "71" * 32,
                    side_label="YES",
                    display_label="WS 001 Override",
                    bk_win={"minimum_tick_size": "0.01", "bids": [{"price": "0.95", "size": "40"}], "asks": [{"price": "0.96", "size": "40"}]},
                    bk_opp={"bids": [{"price": "0.004", "size": "20"}], "asks": [{"price": "0.05", "size": "40"}]},
                    neg_risk=False,
                    close_ts=now + 1800.0,
                    now_ts=now,
                    min_resting_bid=0.94,
                    max_resting_bid=0.991,
                    min_maker_edge=0.006,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=0.999,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=lambda bids: (float(bids[0]["price"]), float(bids[0]["price"]) * float(bids[0]["size"])) if bids else (0.0, 0.0),
                    cand_file=tp / "c2.jsonl",
                    default_cand_path=tp / "c2.jsonl",
                    state_file=tp / "s2.json",
                    default_state_path=tp / "s2.json",
                )
                self.assertTrue(ok_ws)
            self.assertAlmostEqual(float(captured[0]["leg_a_tick_size"]), 0.001, places=6)
            self.assertAlmostEqual(float(captured[0]["anchor_bid_px"]), 0.951, places=6)

        # Case B: eval_sll_live_book_poll with active _clob_400_tick_until AND without executor
        ex_400 = SimpleNamespace(_clob_400_tick_until={"tok_poll": (0.01, time.monotonic() + 600.0)}, _enforced_tick_override_until={})
        bk_ws_noisy = {"bids": [{"price": 0.99, "size": 50}, {"price": 0.965, "size": 5}], "asks": [{"price": 1.00, "size": 50}]}
        bk_oc_ok = {"bids": [{"price": 0.001, "size": 50}], "asks": [{"price": 0.01, "size": 50}]}
        cand_poll = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "leg_a_token_id": "tok_poll", "p_model": 0.9999, "min_maker_edge": 0.002}
        act1, rp1, _, _ = eval_sll_live_book_poll(
            bk_oc_ok, bk_ws_noisy, cand_poll, posted_px=0.98, min_rb=0.94, max_rb=0.996, max_opp=0.02,
            tk_wf=0.01, enforce_b1_v53=True, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0, b1_buried_s=45.0,
            exp_ts=now + 3600.0, buried_since_mono=None, executor=ex_400,
        )
        self.assertEqual(act1, "REPEG")
        self.assertAlmostEqual(float(rp1 or 0.0), 0.99, places=6)
        act2, rp2, _, _ = eval_sll_live_book_poll(
            bk_oc_ok, bk_ws_noisy, cand_poll, posted_px=0.98, min_rb=0.94, max_rb=0.996, max_opp=0.02,
            tk_wf=0.01, enforce_b1_v53=True, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0, b1_buried_s=45.0,
            exp_ts=now + 3600.0, buried_since_mono=None,
        )
        self.assertEqual(act2, "REPEG")
        self.assertAlmostEqual(float(rp2 or 0.0), 0.99, places=6)

        # Case C: eval_sll_fresh_book_and_peg ignores 3-decimal noise AND allows dust bid between 0.99 and 1.00
        veto_n, _, px_n, _, tk_n = eval_sll_fresh_book_and_peg(
            bk_ws_noisy, bk_oc_ok, {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.002},
            anc_bid_px=0.99, min_rb=0.94, max_rb=0.996, max_opp=0.02, budget=20.0, tk_wf=0.01,
            real_clob_sll=True, enforce_b1_v53=True, is_mlk1=False, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0,
            coarse_01_pinned=False,
        )
        self.assertIsNone(veto_n)
        self.assertAlmostEqual(tk_n, 0.01, places=6)
        self.assertAlmostEqual(px_n, 0.99, places=6)

        cand_dust_01 = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.002}
        veto_d, _, px_d, _, tk_d = eval_sll_fresh_book_and_peg(
            {"minimum_tick_size": "0.01", "bids": [{"price": 0.991, "size": 1}, {"price": 0.99, "size": 50}], "asks": [{"price": 1.00, "size": 50}]},
            bk_oc_ok, cand_dust_01, anc_bid_px=0.99, min_rb=0.94, max_rb=0.996, max_opp=0.02, budget=20.0,
            tk_wf=0.01, real_clob_sll=True, enforce_b1_v53=True, is_mlk1=False, is_s2_mkr=False, repost_n_in=0, b1_q_cap=350.0,
        )
        self.assertIsNone(veto_d)
        self.assertAlmostEqual(tk_d, 0.01, places=6)
        self.assertAlmostEqual(px_d, 0.99, places=6)
        self.assertFalse(bool(cand_dust_01.get("_fifo_rank1_verified", True)))

    def test_deliverable5_and_3_challenger2_alpha124_r1_guard_and_bounded_hydration(self) -> None:
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        now = time.time()
        dm_r1 = a124_mod.Alpha124ShadowDaemon.__new__(a124_mod.Alpha124ShadowDaemon)
        dm_r1.single_scan = False
        dm_r1.closed_positions = [
            {
                "sleeve": sl,
                "position_id": f"p_{sl}_{i}",
                "entry_ts": 1795000000.0 + i,
                "closed_ts": 1795000100.0 + i,
                "won": True,
                "tier_pnls_usd": {"T100": 0.5, "T1000": 5.0, "T5000": 25.0},
                "legging_adjusted_tier_pnls_usd": {"T1000": 5.0},
            }
            for sl in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK")
            for i in range(8)
        ]
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot,
            {
                "directional": {"riskless_only_mode": True},
                "riskless_boxes": {"strict_pure_riskless_mode": True, "paused_riskless_sleeves": []},
            },
        ):
            for sl in (
                "SP2_NBA_ENDGAME_LOCK",
                "B2_BARRIER_NO_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "S2_EXACT_TWAP_LOCK",
                "sp2_nba_endgame_lock",
            ):
                self.assertFalse(dm_r1.is_sleeve_grad8_ready(sl))
                self.assertFalse(dm_r1._can_emit_zero_loss_math_live(sl, now + 600.0, now, p_model=1.0))

        # 4,000-record ledger hydration bound (<= 2500) + exact rollup parity
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            ledger_p = tp / "alpha124_shadow_ledger.jsonl"
            state_p = tp / "alpha124_shadow_state.json"
            opps_p = tp / "alpha124_shadow_opps.json"
            mirror_p = tp / "mirror_state.json"
            lines = []
            idx = 0
            # Put BOND1 first (0..499, with 1 loss at idx=0 so loss is in evicted pre-tail head!)
            for i in range(500):
                pid = f"pid_{idx}"
                won_f = i != 0
                pnl_1k = 1.0 if won_f else -10.0
                lines.append(json.dumps({"event": "SHADOW_ENTRY", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "BOND1_UMA_RESOLUTION_CARRY", "asset_or_city": "POL"}))
                lines.append(json.dumps({"event": "SHADOW_CLOSE", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "BOND1_UMA_RESOLUTION_CARRY", "asset_or_city": "POL", "entry_ts": 1795000000.0 + idx, "closed_ts": 1795001000.0 + idx, "won": won_f, "tier_pnls_usd": {"T100": pnl_1k * 0.1, "T1000": pnl_1k, "T5000": pnl_1k * 5.0}, "legging_adjusted_tier_pnls_usd": {"T1000": pnl_1k}}))
                idx += 1
            for i in range(2000):
                pid = f"pid_{idx}"
                lines.append(json.dumps({"event": "SHADOW_ENTRY", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "asset_or_city": "BTC"}))
                lines.append(json.dumps({"event": "SHADOW_CLOSE", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "asset_or_city": "BTC", "entry_ts": 1795000000.0 + idx, "closed_ts": 1795001000.0 + idx, "entry_eff_px_t1000": 0.96, "won": True, "tier_pnls_usd": {"T100": 0.25, "T1000": 2.5, "T5000": 12.5}, "legging_adjusted_tier_pnls_usd": {"T1000": 2.5}}))
                idx += 1
            for i in range(1500):
                pid = f"pid_{idx}"
                lines.append(json.dumps({"event": "SHADOW_ENTRY", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "C1_BINARY_COMPLETE_SET", "asset_or_city": "ETH"}))
                lines.append(json.dumps({"event": "SHADOW_CLOSE", "position_id": pid, "dedupe_key": f"dk_{idx}", "sleeve": "C1_BINARY_COMPLETE_SET", "asset_or_city": "ETH", "entry_ts": 1795000000.0 + idx, "closed_ts": 1795001000.0 + idx, "won": True, "tier_pnls_usd": {"T100": 0.12, "T1000": 1.2, "T5000": 6.0}, "legging_adjusted_tier_pnls_usd": {"T1000": 1.2}}))
                idx += 1
            ledger_p.write_text("\n".join(lines) + "\n", encoding="utf-8")

            import scripts.polymarket_daily_projections as proj_mod

            with (
                mock.patch.object(a124_mod, "DATA_DIR", tp),
                mock.patch.object(a124_mod, "STATE_FILE", state_p),
                mock.patch.object(a124_mod, "LEDGER_FILE", ledger_p),
                mock.patch.object(a124_mod, "OPPS_FILE", opps_p),
                mock.patch.object(a124_mod, "LIVE_POLYMARKET_DIR", tp),
                mock.patch.object(a124_mod, "LIVE_ALPHA124_STATE_MIRROR_FILE", mirror_p),
                mock.patch.object(proj_mod, "OUTPUT_JSON_FILE", tp / "live_daily_projections.json"),
            ):
                dm_hyd = a124_mod.Alpha124ShadowDaemon(single_scan=True)
                self.assertLessEqual(len(dm_hyd.closed_positions), 2500)
                self.assertEqual(len(dm_hyd.closed_positions), 2500)
                self.assertTrue(dm_hyd._ledger_hydrated_clean)
                self.assertTrue(dm_hyd.is_sleeve_grad8_ready("D1_SAME_ORACLE_DOMINANCE_BOX"))
                self.assertFalse(dm_hyd.is_sleeve_grad8_ready("BOND1_UMA_RESOLUTION_CARRY"))
                dm_hyd.write_state_files([])
                st_out = json.loads(state_p.read_text(encoding="utf-8"))
                ps = st_out["per_strategy"]
                self.assertEqual(ps["D1_SAME_ORACLE_DOMINANCE_BOX"]["closed"], 2000)
                self.assertEqual(ps["D1_SAME_ORACLE_DOMINANCE_BOX"]["wins"], 2000)
                self.assertEqual(ps["D1_SAME_ORACLE_DOMINANCE_BOX"]["losses"], 0)
                self.assertAlmostEqual(ps["D1_SAME_ORACLE_DOMINANCE_BOX"]["realized_pnl_t1000_usd"], 5000.0, places=2)
                self.assertTrue(ps["D1_SAME_ORACLE_DOMINANCE_BOX"]["grad8_live_promoted"])
                self.assertEqual(ps["C1_BINARY_COMPLETE_SET"]["closed"], 1500)
                self.assertEqual(ps["C1_BINARY_COMPLETE_SET"]["wins"], 1500)
                self.assertAlmostEqual(ps["C1_BINARY_COMPLETE_SET"]["realized_pnl_t1000_usd"], 1800.0, places=2)
                self.assertTrue(ps["C1_BINARY_COMPLETE_SET"]["grad8_live_promoted"])
                self.assertEqual(ps["BOND1_UMA_RESOLUTION_CARRY"]["closed"], 500)
                self.assertEqual(ps["BOND1_UMA_RESOLUTION_CARRY"]["wins"], 499)
                self.assertEqual(ps["BOND1_UMA_RESOLUTION_CARRY"]["losses"], 1)
                self.assertAlmostEqual(ps["BOND1_UMA_RESOLUTION_CARRY"]["realized_pnl_t1000_usd"], 489.0, places=2)
                self.assertFalse(ps["BOND1_UMA_RESOLUTION_CARRY"]["grad8_live_promoted"])
                self.assertEqual(st_out["by_d1_asset"]["BTC"]["closed"], 2000)
                self.assertAlmostEqual(st_out["by_d1_asset"]["BTC"]["realized_pnl_t1000_usd"], 5000.0, places=2)

    def test_deliverable5_challenger4_bridge_call_and_sleeve_normalization(self) -> None:
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import emit_special_v2_box_cand_impl

        now = time.time()
        dm = a124_mod.Alpha124ShadowDaemon.__new__(a124_mod.Alpha124ShadowDaemon)
        dm.single_scan = False
        dm.closed_positions = []
        dm._last_d1_live_emit_ts = {}

        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot,
            {
                "directional": {"riskless_only_mode": True},
                "riskless_boxes": {
                    "strict_pure_riskless_mode": True,
                    "paused_riskless_sleeves": [],
                    "enable_s2_twap_lock_live": True,
                    "r1_canary_mandate_ok": True,
                },
            },
        ):
            with tempfile.TemporaryDirectory() as tmp:
                tp = Path(tmp)
                cand_out = tp / "cand_out.jsonl"
                state_out = tp / "state_out.json"
                for sl_raw, sl_canon in (
                    ("SP2_NBA_ENDGAME_LOCK", "SP2_NBA_ENDGAME_LOCK"),
                    (" sp2_nba_endgame_lock ", "SP2_NBA_ENDGAME_LOCK"),
                    ("B2_BARRIER_NO_LOCK", "B2_BARRIER_NO_LOCK"),
                    (" b2_barrier_no_lock ", "B2_BARRIER_NO_LOCK"),
                    ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_RTDS_EXACT_TWAP_INTEGRATOR"),
                    (" s2_rtds_exact_twap_integrator ", "S2_RTDS_EXACT_TWAP_INTEGRATOR"),
                    ("S2_EXACT_TWAP_LOCK", "S2_EXACT_TWAP_LOCK"),
                    (" s2_exact_twap_lock ", "S2_EXACT_TWAP_LOCK"),
                ):
                    stub_calls = []

                    def _stub_impl(self_arg, **kw_arg):
                        stub_calls.append(kw_arg)
                        return True

                    ok_stub = dm._bridge_call(
                        _stub_impl,
                        sleeve_source=sl_raw,
                        cand_file=cand_out,
                        default_cand_path=cand_out,
                        state_file=state_out,
                        default_state_path=state_out,
                    )
                    self.assertFalse(ok_stub, f"Expected _bridge_call(stub) False for {sl_raw!r}")
                    self.assertEqual(stub_calls, [], f"Stub should not be invoked for {sl_raw!r}")

                    ok_real = dm._bridge_call(
                        emit_special_v2_box_cand_impl,
                        box_type="SPECIAL_V2_BOX",
                        sleeve_source=sl_raw,
                        asset="BTC",
                        dedupe_key=f"dk_{sl_canon}",
                        close_ts=now + 600.0,
                        now_ts=now,
                        payload={"box_cost_net": 0.95},
                        cand_file=cand_out,
                        default_cand_path=cand_out,
                        state_file=state_out,
                        default_state_path=state_out,
                    )
                    self.assertFalse(ok_real, f"Expected _bridge_call(real_emit) False for {sl_raw!r}")
                    self.assertIn(
                        f"{sl_canon}:STRICT_R0_GUARDED_R1_QUARANTINED",
                        dm._zero_fill_model_reasons,
                    )
                self.assertFalse(cand_out.exists(), "No live candidate file should be written for R1 sleeves")

            # _can_emit_zero_loss_math_live normalization for directional-gated 5-sleeve set (even with 8W/0L Grad-8 history)
            dm.top_opportunities = []
            dm.open_positions = {}
            dm.pending_maker_orders = {}
            dm.closed_positions = [
                {
                    "sleeve": "GAS1_AAA_GASOLINE_LOCK",
                    "position_id": f"p_gas_{i}",
                    "entry_ts": 1795000000.0 + i,
                    "closed_ts": 1795000100.0 + i,
                    "won": True,
                    "tier_pnls_usd": {"T100": 0.5, "T1000": 5.0, "T5000": 25.0},
                    "legging_adjusted_tier_pnls_usd": {"T1000": 5.0},
                }
                for i in range(8)
            ]
            with (
                mock.patch.object(a124_mod, "STATE_FILE", state_out),
                mock.patch.object(a124_mod, "LIVE_ALPHA124_STATE_MIRROR_FILE", tp / "mirror.json"),
            ):
                self.assertTrue(dm.is_sleeve_grad8_ready("GAS1_AAA_GASOLINE_LOCK"))
            for sl_dir in (" gas1_aaa_gasoline_lock ", " w_prune1_dead_no_bond ", " w1_solar_peak_lock "):
                self.assertFalse(dm._can_emit_zero_loss_math_live(sl_dir, now + 600.0, now, p_model=1.0))

        # is_shadow_sleeve_quarantined normalization
        with mock.patch.dict("os.environ", {"PM_QUARANTINE_LOSING_SLEEVES": "1", "PM_UNQUARANTINE_B4_WICK_LOCK": "0"}, clear=False):
            self.assertTrue(a124_mod.is_shadow_sleeve_quarantined(" m4_shock_strike_catchup "))
            self.assertTrue(a124_mod.is_shadow_sleeve_quarantined(" b1_convex_tail_yes "))
            self.assertTrue(a124_mod.is_shadow_sleeve_quarantined(" b4_touched_barrier_wick_lock "))
        with mock.patch.dict("os.environ", {"PM_UNQUARANTINE_B4_WICK_LOCK": "1"}, clear=False):
            self.assertFalse(a124_mod.is_shadow_sleeve_quarantined(" b4_touched_barrier_wick_lock "))
        with mock.patch.dict("os.environ", {"PM_UNQUARANTINE_S2_TWAP_LOCK": "0"}, clear=False):
            self.assertTrue(a124_mod.is_shadow_sleeve_quarantined(" s2_exact_twap_lock "))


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
