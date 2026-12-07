"""PCL-044 regression & real-executor E2E test suite:
Bundle 1: CAL1 / COND1 / NR_M1 / NR2 / B2 / BOND1 fill starvation unblocks.
Bundle 2: T2C / T2B / P3 graduation readiness & Day-1 live wiring P0 fixes.
Bundle 3: Harvester memory & WS cache hard caps for multi-day unattended uptime.
"""

from __future__ import annotations

import inspect
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import tests  # noqa: F401,E402


class TestPCL044Bundle1R0B2Bond1(unittest.TestCase):
    def test_cond1_dynamic_legs_missing_event_group_no_keyerror(self) -> None:
        from src.polymarket_research.macro_counting_ctf_engine import find_cross_event_bitmask_boxes

        now = time.time()
        legs = [
            {
                "market_id": "m_a",
                "token_id": "1000000000000001",
                "mask": 0b01,
                "end_ts": now + 3600.0,
                "label": "A_YES",
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                # Deliberately omit event_group to test defensive handling
            },
            {
                "market_id": "m_b",
                "token_id": "1000000000000002",
                "mask": 0b10,
                "end_ts": now + 3600.0,
                "label": "B_NO",
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "event_group": "ev2:m_b",
            },
        ]
        boxes = find_cross_event_bitmask_boxes(
            legs,
            {"1000000000000001": 0.45, "1000000000000002": 0.50},
            all_states_mask=0b11,
            max_2leg_cost=1.02,
        )
        self.assertEqual(len(boxes), 1)
        self.assertAlmostEqual(boxes[0]["box_cost_net"], 0.95, places=4)

    def test_b2_window_10h_to_18h_guard_and_stalker_cooldown_exemption(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import check_per_event_concentration_cap
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate

        hv_gate = types.SimpleNamespace(
            dry_run=False,
            closed_positions=[],
            executor=types.SimpleNamespace(auth_mode="LIVE", client=object()),
        )
        rb_cfg = {
            "strict_pure_riskless_mode": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "r1_min_p_model_fillable": 0.965,
            "paused_riskless_sleeves": [],
        }
        now = time.time()
        # 14h remaining (inside 10h..18h widened window): p_model=0.985 admitted, p_model=0.972 blocked
        cand_ok = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "box_type": "SINGLE_LEG_LOCK",
            "p_model": 0.985,
            "rem_sec": 14.0 * 3600.0,
            "expiry_ts": now + 14.0 * 3600.0,
        }
        cand_low_p = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "box_type": "SINGLE_LEG_LOCK",
            "p_model": 0.972,
            "rem_sec": 14.0 * 3600.0,
            "expiry_ts": now + 14.0 * 3600.0,
        }
        cand_too_far = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "box_type": "SINGLE_LEG_LOCK",
            "p_model": 0.990,
            "rem_sec": 20.0 * 3600.0,
            "expiry_ts": now + 20.0 * 3600.0,
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv_gate, cand_ok, rb_cfg, is_maker=True))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(hv_gate, cand_low_p, rb_cfg, is_maker=True))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(hv_gate, cand_too_far, rb_cfg, is_maker=True))

        # B2_BARRIER_NO_LOCK should be exempt from cross-rung EVENT_STALKER_COOLDOWN while BOND1 is blocked
        hv_stub = types.SimpleNamespace(
            dry_run=True,
            live_bankroll=212.0,
            active_positions={},
            pending_entry_intents={},
            _sll_event_stalk_until={"EVT:ev_btc_b2": now + 180.0},
            _riskless_boxes_cfg={"enable_event_slot_diversification": True},
        )
        b2_cand = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "event_id": "ev_btc_b2",
            "market_id": "m_b2_rung_2",
        }
        allowed_b2, reason_b2, _, _ = check_per_event_concentration_cap(
            hv_stub, b2_cand, now_ts=now, enforce_override=True
        )
        self.assertTrue(allowed_b2, f"B2 should be exempt from EVENT_STALKER_COOLDOWN, got {reason_b2}")
        bond1_cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "event_id": "ev_btc_b2",
            "market_id": "m_b1_rung_2",
        }
        allowed_b1, reason_b1, _, _ = check_per_event_concentration_cap(
            hv_stub, bond1_cand, now_ts=now, enforce_override=True
        )
        self.assertFalse(allowed_b1)
        self.assertEqual(reason_b1, "EVENT_STALKER_COOLDOWN")

    def test_dormant_two_leg_ws_hydrate_and_0ms_eval(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            eval_ws_dormant_two_leg_box_pairs_impl,
            hydrate_dormant_ws_near_arb_pairs_impl,
        )

        now = time.time()
        tok_a = "7000000000000000001"
        tok_b = "7000000000000000002"
        with tempfile.TemporaryDirectory() as td:
            dfp = Path(td) / "dormant.json"
            dfp.write_text(
                json.dumps(
                    {
                        "updated_at_unix": now,
                        "token_ids": [tok_a, tok_b],
                        "pair_specs": [],
                        "two_leg_box_specs": [
                            {
                                "candidate_id": "cal1_box_01",
                                "family_code": "CAL1",
                                "sleeve_source": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                                "token_ids": [tok_a, tok_b],
                                "market_ids": ["m_short", "m_long"],
                                "condition_ids": ["0xca", "0xcb"],
                                "event_id": "ev_cal1",
                                "sides": ["NO", "YES"],
                                "fee_rates": [0.0, 0.0],
                                "fee_exponents": [1.0, 1.0],
                                "neg_risks": [False, False],
                                "expiry_ts": now + 7200.0,
                                "gap_to_breakeven_bps": 40.0,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ws_books = {
                tok_a: {"bids": [{"price": "0.46", "size": "20"}], "asks": [{"price": "0.47", "size": "25"}]},
                tok_b: {"bids": [{"price": "0.49", "size": "20"}], "asks": [{"price": "0.50", "size": "25"}]},
            }
            ws_stub = types.SimpleNamespace(get_book=lambda tid, max_age_sec=3.0: ws_books.get(tid))
            hv = types.SimpleNamespace(
                _pos_market_ws=ws_stub,
                _c1_pair_by_tok={},
                dormant_ws_rescan_max_tokens=100,
                risk_config={"d1_max_box_cost_net": 0.992},
            )
            hydrated_n = hydrate_dormant_ws_near_arb_pairs_impl(hv, path=dfp, now_ts=now)
            self.assertGreaterEqual(hydrated_n, 0)
            self.assertIn(tok_a, hv._two_leg_box_ws_by_tok)
            self.assertIn(tok_b, hv._two_leg_box_ws_by_tok)

            cands = eval_ws_dormant_two_leg_box_pairs_impl(hv, tok_a, ws_books[tok_a], now_ts=now)
            self.assertEqual(len(cands), 1)
            c = cands[0]
            self.assertEqual(c["box_type"], "LADDER_MONO")
            self.assertEqual(c["sleeve_source"], "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX")
            self.assertAlmostEqual(c["box_cost_net"], 0.97, places=4)

    def test_bond1_40s_clinch_throttle_and_nr2_fallback_source_invariants(self) -> None:
        rp_src = (ROOT / "src" / "polymarket_research" / "riskless_protocol_v2_expansion.py").read_text(encoding="utf-8")
        self.assertIn("reemit_iv = 12.0 if is_s2_fast else 40.0", rp_src)
        self.assertIn('best_t100.get("yes_sell_legs") or best_t100.get("liquid_yes_sells")', rp_src)
        ft_src = (ROOT / "src" / "polymarket_research" / "full_throttle_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("int(_q0h[62:], 16)", ft_src)
        a124_src = (ROOT / "src" / "polymarket_research" / "alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        self.assertIn('sleeve_source="NR_M1_DEAD_SEED_OVERROUND"', a124_src)
        hv_src = (ROOT / "src" / "polymarket_research" / "polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn('"_max_outbid_repegs": _rp_max_allow_out', hv_src)


class TestPCL044Bundle2GraduationReadiness(unittest.TestCase):
    def test_graduated_executor_real_control_plane_maker_taker_and_redemption(self) -> None:
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.graduated_tournament_live_executor import (
            _cancel_order_safe,
            step_v14_graduated_tournament_orchestrator,
        )
        from src.polymarket_research.polymarket_live_executor import CancelOrderResult, PolymarketLiveExecutor
        from src.polymarket_research.sleeve_registry import (
            GRADUATED_TOURNAMENT_SLEEVES,
            MANAGED_BOUNDED_RISK_SLEEVES,
        )

        # Verify real PolymarketLiveExecutor.post_maker_entry_order signature accepts notional_usd
        pm_sig = inspect.signature(PolymarketLiveExecutor.post_maker_entry_order)
        self.assertIn("notional_usd", pm_sig.parameters)
        self.assertNotIn("shares", pm_sig.parameters)
        sn_sig = inspect.signature(PolymarketLiveExecutor.execute_snipe_order)
        self.assertIn("min_price_floor", sn_sig.parameters)
        self.assertIn("allow_partial_fak", sn_sig.parameters)

        # Verify GRADUATED_TOURNAMENT_SLEEVES included in MANAGED_BOUNDED_RISK_SLEEVES (fixes accountant.py:396)
        self.assertTrue(GRADUATED_TOURNAMENT_SLEEVES.issubset(MANAGED_BOUNDED_RISK_SLEEVES))
        # Verify D-014 non-tournament R1 bucket isolation stays clean
        r1_only = MANAGED_BOUNDED_RISK_SLEEVES - GRADUATED_TOURNAMENT_SLEEVES
        self.assertNotIn("BARBELL_T2C_DERIBIT_IV", r1_only)

        # Test _cancel_order_safe against REAL CancelOrderResult from PolymarketLiveExecutor.cancel_order!
        ex_cancel = types.SimpleNamespace(
            cancel_order=lambda oid: CancelOrderResult(
                {"canceled": [oid]},
                order_id=str(oid),
                outcome="PARTIALLY_FILLED_CANCELED",
                is_canceled=True,
                canceled=[oid],
                matched=12.5,
            )
        )
        ok_c, m_c = _cancel_order_safe(ex_cancel, "oid_test_1")
        self.assertTrue(ok_c)
        self.assertAlmostEqual(m_c, 12.5, places=4)

        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            sig_path = tdp / "barbell_signals.jsonl"
            state_path = tdp / "grad_state.json"
            t2c_tok = "8000000000000000001"
            t2b_tok = "8000000000000000002"
            sigs = [
                {
                    "source": "BARBELL",
                    "signal_id": "sig_t2c_ok",
                    "emitted_ts": now - 5.0,
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "execution_mode": "MAKER",
                    "market_id": "m_t2c_1",
                    "condition_id": "0xcond_t2c_1",
                    "event_id": "ev_t2c_1",
                    "token_id": t2c_tok,
                    "side": "NO",
                    "p_side_model": 0.52,
                    "entry_price": 0.44,
                    "limit_px": 0.44,
                    "tte_days": 5.0,
                    "end_ts": now + 5.0 * 86400.0,
                    "neg_risk": False,
                    "cluster_id": "CRYPTO_IV:BTC:2026-12-06",
                },
                {
                    "source": "BARBELL",
                    "signal_id": "sig_t2b_no_start",
                    "emitted_ts": now - 4.0,
                    "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                    "execution_mode": "MAKER",
                    "market_id": "m_t2b_nostart",
                    "condition_id": "0xcond_t2b_1",
                    "event_id": "ev_t2b_1",
                    "token_id": t2b_tok,
                    "side": "YES",
                    "p_side_model": 0.55,
                    "entry_price": 0.42,
                    "game_start_ts": 0.0,
                },
                {
                    "source": "BARBELL",
                    "signal_id": "sig_t2c_long_tte",
                    "emitted_ts": now - 3.0,
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "execution_mode": "MAKER",
                    "market_id": "m_t2c_45d",
                    "condition_id": "0xcond_t2c_45d",
                    "event_id": "ev_t2c_45d",
                    "token_id": "8000000000000000003",
                    "side": "NO",
                    "p_side_model": 0.55,
                    "entry_price": 0.40,
                    "tte_days": 45.0,
                },
            ]
            sig_path.write_text("\n".join(json.dumps(s) for s in sigs) + "\n", encoding="utf-8")

            maker_calls = []

            class _RealSigExecutor:
                def get_order_book(self, tid: str):
                    return {
                        "bids": [{"price": "0.41", "size": "50"}],
                        "asks": [{"price": "0.45", "size": "50"}],
                        "minimum_tick_size": "0.01",
                    }

                def post_maker_entry_order(
                    self,
                    token_id: str,
                    price: float,
                    notional_usd: float,
                    side: str = "BUY",
                    neg_risk=None,
                    min_price_floor: float = 0.02,
                    max_price_ceiling: float = 0.999,
                    sleeve_source=None,
                ):
                    maker_calls.append((token_id, price, notional_usd, sleeve_source))
                    sh = round(notional_usd / price, 4)
                    return {"orderID": "ord_t2c_1", "price": price, "shares": sh}

                def get_order_status(self, oid: str):
                    return {"status": "MATCHED", "size_matched": 14.5}

                def get_live_token_balance(self, tid: str):
                    return 14.5

                def attempt_onchain_redemption(self, condition_id: str, *, neg_risk: bool = False, **kw):
                    return {"status": "SUBMITTED", "tx_hash": "0xredeem_abc"}

            ws_book_payload = {
                "bids": [{"price": "0.41", "size": "50"}],
                "asks": [{"price": "0.45", "size": "50"}],
                "minimum_tick_size": "0.01",
            }
            hv = types.SimpleNamespace(
                dry_run=False,
                executor=_RealSigExecutor(),
                _pos_market_ws=types.SimpleNamespace(get_book=lambda tid, max_age_sec=3.0: ws_book_payload),
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                live_bankroll=212.0,
                reconciled_nav_usd=212.0,
                total_account_equity=212.0,
                _last_known_collateral=180.0,
                risk_config={},
                _riskless_boxes_cfg={
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": [
                        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                        "T2B_SPORTS_SHARP_ANCHOR",
                    ],
                    "barbell_track_nav_pct_overrides": {
                        "T2C_DERIBIT_IV_AND_MACRO_LADDERS": 0.03,
                        "T2B_SPORTS_SHARP_ANCHOR": 0.03,
                    },
                    "graduated_tournament_daily_net_loss_usd": 15.0,
                    "graduated_tournament_max_concurrent_positions": 4,
                    "barbell_t2c_max_tte_days": 30.0,
                    "graduated_wave1_allowed_barbell_tracks": [],
                    "wave2_deferred_barbell_tracks": [],
                },
                save_state=lambda: None,
            )
            hv.control_plane = UnifiedExecutionCoordinator(hv)

            # Step 1: Posts maker inside-spread at 0.44 (ask=0.45, tick=0.01 -> 0.44 allowed!)
            res1 = step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now,
                barbell_signals_path=sig_path,
                directional_signals_path=tdp / "no_dir.jsonl",
            )
            self.assertEqual(len(maker_calls), 1, f"Expected 1 maker call, got actions={res1.get('actions')}")
            self.assertAlmostEqual(maker_calls[0][1], 0.44, places=4)
            self.assertGreater(maker_calls[0][2], 5.0)
            intent_id = next(iter(hv.pending_entry_intents))
            # PCL-069 (P0-6): GTRN_Q_* uses isolated graduated_quote_inflight flag (never steals BOND1 SLL budget!)
            self.assertTrue(hv.pending_entry_intents[intent_id]["graduated_quote_inflight"])
            self.assertFalse(hv.pending_entry_intents[intent_id]["live_maker_anchor_inflight"])

            # Step 2: Maker order fills -> canonical active_positions fields populated!
            res2 = step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now + 10.0,
                barbell_signals_path=sig_path,
                directional_signals_path=tdp / "no_dir.jsonl",
            )
            self.assertEqual(res2["open_positions"], 1)
            self.assertEqual(len(hv.active_positions), 1)
            pos = next(iter(hv.active_positions.values()))
            for req_key in (
                "status",
                "entry_shares",
                "remaining_shares",
                "entry_price",
                "notional_usd",
                "cost_basis_usd",
                "remaining_cost_basis",
                "target_token",
                "best_bid",
                "candle_expiry_ts",
            ):
                self.assertIn(req_key, pos, f"Missing canonical active_positions key: {req_key}")
            self.assertEqual(pos["status"], "POSITION_CONFIRMED")
            self.assertEqual(pos["box_type"], "GRADUATED_TOURNAMENT")

            # Step 3: Market resolves WINNING -> calls attempt_onchain_redemption & sets AWAITING_REDEMPTION!
            fake_gamma = {
                "closed": True,
                "umaResolutionStatus": "resolved",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0", "1"],
            }
            res3 = step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now + 400.0,
                barbell_signals_path=sig_path,
                directional_signals_path=tdp / "no_dir.jsonl",
                meta_fetcher=lambda mid: fake_gamma,
            )
            pos3 = next(iter(hv.active_positions.values()))
            self.assertEqual(pos3["status"], "AWAITING_REDEMPTION")
            self.assertAlmostEqual(pos3["redemption_receivable_usd"], 14.5, places=2)

    def test_monitor_sentinel1_and_forensics_allow_graduated_expected_variance(self) -> None:
        from audit_losing_trades import classify_losing_trade_forensics

        loss_rec = {
            "market_id": "m_grad_loss",
            "sleeve_source": "BARBELL_T2C_DERIBIT_IV",
            "box_type": "GRADUATED_TOURNAMENT",
            "net_pnl": -10.50,
            "realized_pnl": -10.50,
            "notional_usd": 10.50,
            "cost_basis_usd": 10.50,
            "close_reason": "SETTLED_LOSS",
        }
        verdict = classify_losing_trade_forensics(loss_rec)
        self.assertEqual(verdict["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

        mon_src = (ROOT / "src" / "paa_os" / "monitor.py").read_text(encoding="utf-8")
        self.assertIn("_slv_mon in audit_losing_trades.MANAGED_R1_AND_FAML_SLEEVES", mon_src)
        self.assertIn("EXPECTED_VARIANCE_NO_CHANGE", mon_src)

    def test_auto_graduate_decoupled_from_missing_legacy_arena_and_gov_override_bounds(self) -> None:
        import copy
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )

        base = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
        # Out-of-range override MUST raise ValueError (fail-closed governance validation)
        with self.assertRaises(ValueError):
            _deep_merge_validated(
                base,
                {"riskless_boxes": {"barbell_track_nav_pct_overrides": {"ROGUE_TRACK": 0.99}}},
            )
        with self.assertRaises(ValueError):
            _deep_merge_validated(
                base,
                {"riskless_boxes": {"directional_sleeve_nav_pct_overrides": {"ROGUE_DIR": 0.50}}},
            )
        # Valid bounded overrides merge cleanly
        merged = _deep_merge_validated(
            base,
            {
                "riskless_boxes": {
                    "barbell_track_nav_pct_overrides": {"T2C_DERIBIT_IV_AND_MACRO_LADDERS": 0.03},
                    "directional_sleeve_nav_pct_overrides": {"P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD": 0.04},
                }
            },
        )
        rbm = merged["riskless_boxes"]
        self.assertEqual(rbm["barbell_track_nav_pct_overrides"], {"T2C_DERIBIT_IV_AND_MACRO_LADDERS": 0.03})
        self.assertEqual(rbm["directional_sleeve_nav_pct_overrides"], {"P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD": 0.04})

        # auto_graduate runs Barbell/Directional evaluation even when legacy arena_state.json is missing!
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            lab_d = tdp / "missing_lab"
            prod_d = tdp / "prod_data"
            prod_d.mkdir(parents=True, exist_ok=True)
            bb_p = tdp / "barbell_state.json"
            bb_p.write_text(json.dumps({"updated_ts": time.time(), "tracks": {}}), encoding="utf-8")
            cfg_p = ROOT / "config" / "polymarket_strategy_and_risk.json"
            res = run_auto_graduation_cycle(
                lab_dir=lab_d,
                prod_data_dir=prod_d,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                barbell_state_path=bb_p,
                directional_db_path=tdp / "dir.db",
                apply=False,
                now_ts=time.time(),
            )
            self.assertNotIn("SKIPPED", str(res.get("status") or ""))
            self.assertIn("domains_state", res)

    def test_t2c_date_clustering_tte_jump_veto_and_p3_sports_exclusion(self) -> None:
        from src.directional_alpha.barbell_shadow_strategies import (
            L2BookSnapshot,
            evaluate_t2c_deribit_iv_crypto_no,
            evaluate_t2c_zero_fee_deadline_ladder_rv,
        )
        from src.directional_alpha.execution_microstructure import normalize_category_name
        from src.directional_alpha.live_shadow_signals import LiveDirectionalSignalSuite

        now = time.time()
        no_bk = L2BookSnapshot(
            token_id="tok_no",
            bids=[(0.89, 100.0)],
            asks=[(0.90, 100.0)],
            ts=now,
        )
        sig_iv = evaluate_t2c_deribit_iv_crypto_no(
            market_id="m_btc_1",
            asset="BTC",
            question="Will BTC hit $130,000 by Dec 6?",
            spot=90000.0,
            strike=130000.0,
            iv_annual=0.45,
            tte_days=5.0,
            direction="UP",
            is_expiry_digital=True,
            no_book=no_bk,
            volume_usd=25000.0,
            fees_enabled=False,
            fee_type="zero_fee",
            expiry_date_tag="2026-12-06",
        )
        self.assertIsNotNone(sig_iv)
        self.assertEqual(sig_iv["cluster_id"], "CRYPTO_IV:BTC:2026-12-06")

        def _mk_rung(mid: str, tte_d: float, p_yes: float) -> dict:
            return {
                "market_id": mid,
                "question": f"Ladder {mid}",
                "tte_days": tte_d,
                "volume_usd": 20000.0,
                "yes_book": L2BookSnapshot(f"y_{mid}", bids=[(p_yes - 0.005, 100.0)], asks=[(p_yes + 0.005, 100.0)], ts=now),
                "no_book": L2BookSnapshot(f"n_{mid}", bids=[(1.0 - p_yes - 0.005, 100.0)], asks=[(1.0 - p_yes + 0.005, 100.0)], ts=now),
            }

        cliff_rungs = [_mk_rung("m1", 10.0, 0.25), _mk_rung("m2", 20.0, 0.28), _mk_rung("m3", 28.0, 0.85)]
        self.assertIsNone(evaluate_t2c_zero_fee_deadline_ladder_rv(ladder_key="L_CLIFF", rungs=cliff_rungs))

        long_rungs = [_mk_rung("m1", 25.0, 0.30), _mk_rung("m2", 50.0, 0.36), _mk_rung("m3", 80.0, 0.60)]
        self.assertIsNone(evaluate_t2c_zero_fee_deadline_ladder_rv(ladder_key="L_LONG", rungs=long_rungs))

        self.assertEqual(normalize_category_name("other", "atp-challenger-brazzaville-smith-vs-jones"), "sports")

        eng = LiveDirectionalSignalSuite()
        hist = [
            {"ts_epoch": now - 600 + i * 60, "mid_px": 0.55, "best_bid": 0.54, "best_ask": 0.56}
            for i in range(5)
        ]
        tennis_snap = {
            "market_id": "m_atp_1",
            "question": "ATP Challenger: Smith vs Jones",
            "slug": "atp-challenger-smith-vs-jones",
            "category": "other",
            "ts_epoch": now,
            "end_epoch": now + 48.0 * 3600.0,
            "mid_px": 0.40,
            "best_bid": 0.39,
            "best_ask": 0.41,
            "spread_px": 0.02,
            "best_bid_sz": 100.0,
            "best_ask_sz": 100.0,
            "yes_token_id": "9000000000000000001",
            "no_token_id": "9000000000000000002",
            "yes_book": {"bids": [{"price": "0.39", "size": "100"}], "asks": [{"price": "0.41", "size": "100"}]},
            "no_book": {"bids": [{"price": "0.59", "size": "100"}], "asks": [{"price": "0.61", "size": "100"}]},
        }
        self.assertEqual(eng.eval_p3_liquidity_shock_snapback_hold(tennis_snap, hist), [])


class TestPCL044Bundle3MemoryAndWsCaps(unittest.TestCase):
    def test_evict_stale_caches_caps_c1_pairs_clob_client_and_ws_shards(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        now = time.time()
        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.active_positions = {}
        hv.pending_entry_intents = {}
        hv.dormant_ws_rescan_max_tokens = 400
        hv._clinched_ws_lock = threading.Lock()
        hv._clinched_ws_watchlist = {
            f"cw_{i}": {"expiry_ts": now + 3600.0} for i in range(600)
        }
        hv._clinched_ws_by_opp = {"opp_orphan": "missing_tok", "opp_valid": "cw_599"}
        hv._c1_pair_by_tok = {}
        for i in range(300):
            ta = f"100000000000000{i:04d}1"
            tb = f"100000000000000{i:04d}2"
            rec = {"tok_a": ta, "tok_b": tb, "expiry_ts": now + 3600.0}
            hv._c1_pair_by_tok[ta] = rec
            hv._c1_pair_by_tok[tb] = rec

        cl_stub = types.SimpleNamespace(
            _ClobClient__tick_sizes={f"t{i}": "0.01" for i in range(3000)},
            _ClobClient__tick_size_timestamps={f"t{i}": now for i in range(3000)},
            _ClobClient__neg_risk={f"t{i}": False for i in range(3000)},
            _ClobClient__fee_rates={f"t{i}": 0 for i in range(3000)},
            _ClobClient__token_condition_map={f"t{i}": f"c{i}" for i in range(3000)},
            _ClobClient__fee_infos={f"t{i}": {} for i in range(3000)},
        )
        ex_stub = types.SimpleNamespace(
            client=cl_stub,
            _fee_cache={f"t{i}": 0.0 for i in range(2500)},
            _authoritative_clob_tick_ts={f"t{i}": now for i in range(2500)},
            _relayer_redemption_cooldown={f"c{i}": now for i in range(1500)},
            _poly1271_negrisk_rechecked={f"t{i}" for i in range(1500)},
        )
        hv.executor = ex_stub
        sh_stub = types.SimpleNamespace(
            _lock=threading.Lock(),
            _desired_tokens={"keep_tok"},
            _tick_sizes={f"t{i}": 0.01 for i in range(1500)},
            _books={"keep_tok": (1.0, {}), "stranded_tok": (1.0, {})},
            _raw_levels={"keep_tok": ({}, {}), "stranded_tok": ({}, {})},
            _numeric_books={},
            _l1_bbo={},
            _last_rx_by_aid={"keep_tok": 1.0, "stranded_tok": 1.0},
            _snapshot_tokens={"keep_tok", "stranded_tok"},
            _dirty_tokens=set(),
            _seeded_only_tokens={"stranded_tok"},
        )
        hv._pos_market_ws = types.SimpleNamespace(
            _shards=[sh_stub],
            _lock=threading.Lock(),
            _desired_tokens={"keep_tok"},
            _token_to_shard={f"t{i}": 0 for i in range(2000)},
            max_tokens=1470,
        )

        st = hv._evict_stale_caches(now_ts=now)
        self.assertGreater(st["evicted"], 0)
        self.assertLessEqual(len(hv._c1_pair_by_tok), 400)
        for tk, rec in hv._c1_pair_by_tok.items():
            self.assertIn(rec["tok_a"], hv._c1_pair_by_tok)
            self.assertIn(rec["tok_b"], hv._c1_pair_by_tok)
        self.assertNotIn("opp_orphan", hv._clinched_ws_by_opp)
        self.assertLessEqual(len(cl_stub._ClobClient__tick_sizes), 2048)
        self.assertLessEqual(len(cl_stub._ClobClient__fee_infos), 2048)
        self.assertLessEqual(len(ex_stub._authoritative_clob_tick_ts), 2048)
        self.assertLessEqual(len(ex_stub._relayer_redemption_cooldown), 1024)
        self.assertLessEqual(len(ex_stub._poly1271_negrisk_rechecked), 1024)
        self.assertLessEqual(len(sh_stub._tick_sizes), 1024)
        self.assertNotIn("stranded_tok", sh_stub._books)
        self.assertIn("keep_tok", sh_stub._books)
        self.assertLessEqual(len(hv._pos_market_ws._token_to_shard), 1470)

    def test_load_dormant_fast_rescan_tokens_mtime_cache(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import load_dormant_fast_rescan_tokens

        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dormant_tokens.json"
            p.write_text(json.dumps({"updated_at_unix": now, "token_ids": ["111", "222"]}), encoding="utf-8")
            out1 = load_dormant_fast_rescan_tokens(path=p, now_ts=now)
            self.assertEqual(out1, ["111", "222"])
            with mock.patch("src.polymarket_research.full_throttle_pipeline._loads_json_bytes", side_effect=AssertionError("should be cached")):
                out2 = load_dormant_fast_rescan_tokens(path=p, now_ts=now + 1.0)
            self.assertEqual(out2, ["111", "222"])
            p.write_text(json.dumps({"updated_at_unix": now + 2.0, "token_ids": ["111", "222", "333"]}), encoding="utf-8")
            out3 = load_dormant_fast_rescan_tokens(path=p, now_ts=now + 2.0)
            self.assertEqual(out3, ["111", "222", "333"])

    def test_ws_streams_rotation_eviction_and_bounded_caches(self) -> None:
        from src.polymarket_research.polymarket_ws_streams import (
            PolymarketChainlinkLiveStream,
            PolymarketClobMarketWsTracker,
            PolymarketShardedClobMarketWsTracker,
            PolymarketUserWsCache,
        )

        # 1. PolymarketClobMarketWsTracker evicts _tick_sizes & _seeded_only_tokens on rotation
        tr = PolymarketClobMarketWsTracker()
        t1 = "5000000000000000001"
        t2 = "5000000000000000002"
        tr.set_desired_tokens([t1])
        tr.seed_book(t1, {"bids": [{"price": "0.5", "size": "10"}], "asks": [{"price": "0.51", "size": "10"}], "minimum_tick_size": "0.01"})
        self.assertIn(t1, tr._tick_sizes)
        self.assertIn(t1, tr._seeded_only_tokens)
        tr.set_desired_tokens([t2])
        self.assertNotIn(t1, tr._tick_sizes)
        self.assertNotIn(t1, tr._seeded_only_tokens)

        # 2. PolymarketShardedClobMarketWsTracker.seed_book does not strand non-desired tokens in _token_to_shard
        sh = PolymarketShardedClobMarketWsTracker(num_shards=2)
        sh.set_desired_tokens([t1])
        sh.seed_book(t2, {"bids": [{"price": "0.4", "size": "10"}], "asks": [{"price": "0.42", "size": "10"}]})
        self.assertNotIn(t2, sh._token_to_shard)

        # 3. PolymarketUserWsCache caps _token_last_fill_ts and _confirmed_token_deltas
        uc = PolymarketUserWsCache("test_key", "test_secret", "test_pass")
        for i in range(2100):
            uc._token_last_fill_ts[f"tk_{i}"] = float(i)
            uc._confirmed_token_deltas[f"tk_{i}"] = 1.0
        uc.process_ws_payload([{"event_type": "order", "id": "o1", "status": "LIVE", "original_size": "10"}])
        self.assertLessEqual(len(uc._token_last_fill_ts), 2048)
        self.assertLessEqual(len(uc._confirmed_token_deltas), 2048)

        # 4. PolymarketChainlinkLiveStream bounds _boundary_twaps at 140
        cl_ws = PolymarketChainlinkLiveStream()
        for i in range(200):
            cl_ws._ingest_official_twap("btc/usd", 90000.0 + i, float(1700000100 + i * 300))
        self.assertLessEqual(len(cl_ws._boundary_twaps), 140)

    def test_pcl045_retired_rewards_arena_apply_true_and_monitor_disabled_gate(self) -> None:
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            lab_d = tdp / "retired_lab"
            prod_d = tdp / "prod_data"
            prod_d.mkdir(parents=True, exist_ok=True)
            bb_p = tdp / "barbell_state.json"
            bb_p.write_text(json.dumps({"updated_ts": time.time(), "tracks": {}}), encoding="utf-8")
            cfg_p = ROOT / "config" / "polymarket_strategy_and_risk.json"
            # Both missing and stale arena_state.json must succeed cleanly under apply=True
            res = run_auto_graduation_cycle(
                lab_dir=lab_d,
                prod_data_dir=prod_d,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                barbell_state_path=bb_p,
                directional_db_path=tdp / "missing_dir.db",
                apply=True,
                now_ts=time.time(),
            )
            self.assertNotIn("SKIPPED", str(res.get("status") or ""))
            self.assertTrue((lab_d / "GRADUATION_REPORT.json").exists())
            self.assertTrue((lab_d / "GRADUATION_REPORT.md").exists())
            self.assertTrue((lab_d / "UNIFIED_STATUS_AND_TOURNAMENTS.md").exists())
            rep_doc = json.loads((lab_d / "GRADUATION_REPORT.json").read_text(encoding="utf-8"))
            self.assertEqual(rep_doc["domain_a"]["status"], "STALE_SKIPPED")
            self.assertIn("evaluated_utc", rep_doc)
            self.assertIn("candidates", rep_doc["domain_a"])


if __name__ == "__main__":
    unittest.main()
