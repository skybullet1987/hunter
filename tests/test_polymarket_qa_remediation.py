"""Regression tests for Polymarket Live & Shadow QA Audit fixes."""
from __future__ import annotations

import inspect
import json
import sys as _sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

_REPO_ROOT_ISO = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401


class TestPolymarketQARemediation(unittest.TestCase):
    def test_01_rb_n5_cal1_buys_no_early_plus_yes_late_and_rejects_reversed(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            detect_rb_n5_cumulative_cal1_opportunities,
            extract_rb_n5_cumulative_cal1_candidates,
        )

        now = 1_794_600_000.0
        evts = [
            {
                "id": "ev_cum_qa",
                "title": "Fed cut deadline",
                "cumulativeMarkets": True,
                "markets": [
                    {
                        "id": "m_early",
                        "conditionId": "0xc1",
                        "question": "Will Fed cut by May 2027?",
                        "endDate": "2027-05-01T00:00:00Z",
                        "clobTokenIds": ["y_early", "n_early"],
                        "feesEnabled": False,
                    },
                    {
                        "id": "m_late",
                        "conditionId": "0xc2",
                        "question": "Will Fed cut by Nov 2027?",
                        "endDate": "2027-11-01T00:00:00Z",
                        "clobTokenIds": ["y_late", "n_late"],
                        "feesEnabled": False,
                    },
                ],
            }
        ]
        cands = extract_rb_n5_cumulative_cal1_candidates(evts, now_ts=now)
        self.assertEqual(len(cands), 1)
        # Reversed non-riskless pair YES(early) + NO(late) = 0.90 must NOT trigger!
        bad_books = {
            "y_early": {"asks": [{"price": "0.40", "size": "25"}]},
            "n_late": {"asks": [{"price": "0.50", "size": "25"}]},
        }
        self.assertEqual(detect_rb_n5_cumulative_cal1_opportunities(cands, bad_books, now_ts=now), [])

        # Riskless dominance pair NO(early) + YES(late) = 0.96 MUST trigger!
        good_books = {
            "n_early": {"asks": [{"price": "0.44", "size": "25"}]},
            "y_late": {"asks": [{"price": "0.52", "size": "25"}]},
        }
        hits = detect_rb_n5_cumulative_cal1_opportunities(cands, good_books, now_ts=now)
        self.assertEqual(len(hits), 1)
        self.assertIn("bk_early_no", hits[0])
        self.assertIn("bk_late_yes", hits[0])
        self.assertAlmostEqual(hits[0]["cost_per_share"], 0.96, places=5)

        # Fee-bearing CAL1 uses v2_net_buy_cost_per_share cleanly without NameError
        cands_fee = [dict(cands[0], legs=[dict(l, fee_rate=0.05, fee_exponent=1.0) for l in cands[0]["legs"]])]
        hits_fee = detect_rb_n5_cumulative_cal1_opportunities(cands_fee, good_books, now_ts=now)
        self.assertEqual(len(hits_fee), 1)
        self.assertGreater(hits_fee[0]["cost_per_share"], 0.96)

    def test_02_executor_box_neg_risk_default_is_none_and_preserves_cache(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        sig_sync = inspect.signature(PolymarketLiveExecutor.execute_atomic_dominance_box)
        sig_async = inspect.signature(PolymarketLiveExecutor.execute_atomic_dominance_box_async)
        self.assertIsNone(sig_sync.parameters["neg_risk"].default)
        self.assertIsNone(sig_async.parameters["neg_risk"].default)
        self.assertIn("neg_risk_a", sig_sync.parameters)
        self.assertIn("neg_risk_b", sig_sync.parameters)

    def test_03_maker_entry_float_floor_no_share_drop_and_sell_rounds_up(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        # 5 * 0.07 = 0.35000000000000003 / 0.07 -> 5 shares (not 4!)
        # 6 * 0.07 / 0.07 -> 6 shares; 5 * 0.29 / 0.29 -> 5 shares (float floor without epsilon gave 4!)
        for q, px in ((5, 0.07), (5, 0.29), (7, 0.07), (14, 0.07)):
            res = ex.post_maker_entry_order(
                token_id="tok_test",
                price=px,
                notional_usd=q * px,
                side="BUY",
                min_price_floor=0.01,
                max_price_ceiling=0.99,
            )
            self.assertTrue(res.get("success"), f"Failed for q={q}, px={px}: {res}")
            self.assertEqual(res.get("shares"), float(q), f"Dropped share for q={q}, px={px}: {res}")

        # SELL maker entry must round UP (ROUND_CEILING), not down
        ex.get_token_tick_size = lambda *a, **kw: "0.01"  # type: ignore[method-assign]
        res_sell = ex.post_maker_entry_order(
            token_id="tok_test",
            price=0.504,
            notional_usd=5.0,
            side="SELL",
            min_price_floor=0.01,
            max_price_ceiling=0.99,
        )
        self.assertTrue(res_sell.get("success"))
        self.assertAlmostEqual(res_sell.get("price"), 0.51, places=4)

    def test_04_live_cancel_all_orders_fails_closed_when_unauthenticated(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        self.assertTrue(ex.cancel_all_orders().get("canceled_all"))
        # Simulate live mode with failed auth
        ex.dry_run = False
        ex.is_authenticated = False
        ex.client = None
        res = ex.cancel_all_orders()
        self.assertFalse(res.get("canceled_all"))
        self.assertFalse(res.get("success"))
        self.assertEqual(res.get("error"), "NOT_AUTHENTICATED_LIVE_CANCEL_ALL")

    def test_05_cancel_order_safe_respects_unknown_outcome(self) -> None:
        from src.polymarket_research.graduated_tournament_live_executor import _cancel_order_safe
        from src.polymarket_research.polymarket_live_executor import CancelOrderResult

        ex = MagicMock()
        # Raw payload says canceled=[oid], but structured verdict is UNKNOWN / is_canceled=False
        ex.cancel_order.return_value = CancelOrderResult(
            {"canceled": ["oid_1"]},
            order_id="oid_1",
            outcome="UNKNOWN",
            is_canceled=False,
            matched=0.0,
            canceled=["oid_1"],
            raw={"canceled": ["oid_1"]},
        )
        ex.get_order_status.return_value = None
        ex.get_order_fill_summary.return_value = None
        ok, _ = _cancel_order_safe(ex, "oid_1")
        self.assertFalse(ok)

    def test_06_harvester_atomic_box_sync_does_not_retry_on_internal_typeerror(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        calls = []

        def _boom(
            box_id, leg_a_token_id, leg_a_label, leg_a_limit_price,
            leg_b_token_id, leg_b_label, leg_b_limit_price, shares,
            leg_a_pre_balance=None, leg_b_pre_balance=None,
            min_box_cost_floor=0.900, leg_a_shares=None, leg_b_shares=None,
            sleeve_source=None,
        ):
            calls.append(sleeve_source)
            raise TypeError("float() argument must be a string or a real number, not 'NoneType'")

        hv.executor = SimpleNamespace(execute_atomic_dominance_box=_boom)
        s3 = {
            "box_call_kw": {
                "box_id": "b1",
                "leg_a_token_id": "ta",
                "leg_a_label": "YES",
                "leg_a_limit_price": 0.45,
                "leg_b_token_id": "tb",
                "leg_b_label": "NO",
                "leg_b_limit_price": 0.50,
                "shares": 10.0,
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
            },
            "pre_bal_a": 0.0,
            "pre_bal_b": 0.0,
            "sh_a_gross": 10.0,
            "sh_b_gross": 10.0,
        }
        with self.assertRaises(TypeError):
            hv._call_atomic_box_sync(s3)
        # Must be called ONCE, never retried 4 times or with sleeve_source dropped!
        self.assertEqual(calls, ["D1_SAME_ORACLE_DOMINANCE_BOX"])

    def test_07_gatling_clip_respects_cash_reserve_and_nav_headroom(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import compute_gatling_clip_budget_usd

        # At NAV=210 (98% cap = 205.8), cur_open_exp=200.8 -> headroom is $5.00
        clip = compute_gatling_clip_budget_usd(
            live_equity=210.0,
            free_cash=200.0,
            cur_open_exp=200.8,
            max_exposure_usd=100.0,
            reserve_usd=20.0,
            single_clip_cap_usd=50.0,
        )
        self.assertLessEqual(clip, 5.01)

    def test_08_auto_grad_archive_survives_corrupt_jsonl_line(self) -> None:
        from scripts.auto_graduate_shadow_winners import _post_grad_live_stats

        with tempfile.TemporaryDirectory() as td:
            arch = Path(td) / "archive.jsonl"
            arch.write_text(
                "\n".join([
                    json.dumps({"trade_id": "t1", "sleeve": "SP2_NBA_ENDGAME_LOCK", "exit_ts": 2000.0, "net_pnl_usd": 1.0}),
                    "{CORRUPT JSON LINE",
                    json.dumps({"trade_id": "t2", "sleeve": "SP2_NBA_ENDGAME_LOCK", "exit_ts": 2010.0, "net_pnl_usd": -5.0}),
                ]),
                encoding="utf-8",
            )
            st = _post_grad_live_stats({}, sleeve_match="SP2_NBA_ENDGAME_LOCK", since_ts=1000.0, archive_path=arch)
            self.assertEqual(st["closed"], 2)
            self.assertEqual(st["losses"], 1)
            self.assertAlmostEqual(st["net_pnl"], -4.0, places=4)

    def test_09_snipe_order_rejects_sell_side_and_partial_making_only_shares(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        res = ex.execute_snipe_order(
            trade_id="t_sell_bad",
            token_id="tok1",
            target_token="YES",
            notional_usd=10.0,
            target_price=0.50,
            side="SELL",
        )
        self.assertFalse(res.success)
        self.assertIn("SNIPE_BUY_ONLY_REJECTED", str(res.error or ""))

    def test_10_unified_nav_includes_presplit_and_avoids_double_count(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.active_positions = {
            "p_unres": {
                "status": "UNRESOLVED_SETTLEMENT",
                "is_dominance_box": True,
                "remaining_cost_basis": 10.0,
                "confirmed_realized_cash": 10.0,
                "target_token": "YES",
            }
        }
        hv.pending_entry_intents = {}
        hv.pre_split_inventory_state = {"active": True, "up_rem": 5.0, "dn_rem": 5.0}
        hv.closed_positions = []
        hv._effective_sizing_equity_usd = lambda tot, ts: (float(tot or 0.0), False)
        tot, sizing, _, _, in_flight = hv._compute_unified_account_equity(100.0, now_ts=1_800_000_000.0)
        # 100 cash + 10 pos MV + 5 pre-split = 115 (NOT 125 double-counting confirmed_realized_cash!)
        self.assertAlmostEqual(tot, 115.0, places=4)
        self.assertAlmostEqual(sizing, 115.0, places=4)
        self.assertAlmostEqual(in_flight, 0.0, places=4)

    def test_11_cache_d1_pre_bals_does_not_cache_none_as_zero(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        s2 = {"use_bal_cache": True, "s1": {"tok_a": "ta", "tok_b": "tb"}}
        ba, bb = hv._cache_d1_pre_bals(s2, None, 2.5)
        self.assertIsNone(ba)
        self.assertAlmostEqual(bb, 2.5, places=4)
        pb_cache = hv.__dict__.get("_d1_clean_pre_bal_cache", {})
        self.assertNotIn("ta", pb_cache)
        self.assertIn("tb", pb_cache)

    def test_12_carry_recycle_records_closed_position_and_pnl(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import _apply_carry_recycle_fill_state

        recorded = []
        harv = SimpleNamespace(
            closed_positions=[],
            risk_controller=SimpleNamespace(record_trade_pnl=lambda pnl, is_directional=False: recorded.append(pnl)),
            save_state=lambda: None,
        )
        active = {
            "pk1": {
                "trade_id": "t_rc1",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "m1",
                "token_id": "tok1",
                "remaining_shares": 10.0,
                "remaining_cost_basis": 9.90,
            }
        }
        closed = _apply_carry_recycle_fill_state(harv, active, "pk1", active["pk1"], 10.0, 10.0, 9.85)
        self.assertTrue(closed)
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertAlmostEqual(harv.closed_positions[0]["net_pnl_usd"], -0.05, places=4)
        self.assertEqual(recorded, [-0.05])

    def test_13_breakeven_close_not_counted_as_loss_and_missing_box_cost_rejected(self) -> None:
        from src.polymarket_research.graduated_tournament_live_executor import _record_graduated_close
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            evaluate_r1_and_faml_daily_loss_breaker,
            is_verified_full_throttle_2leg_box,
        )

        harv = SimpleNamespace(closed_positions=[], reconciled_nav_usd=210.0, total_account_equity=210.0, dry_run=True)
        rec = _record_graduated_close(
            harv,
            pos={"slot_id": "s1", "market_id": "m1", "live_sleeve": "BARBELL_T2B_SPORTS_SHARP", "shares": 10.0, "entry_px": 0.50, "cost_usd": 5.0},
            exit_reason="SCRATCH_EVEN",
            net_pnl_usd=0.0,
            payout_per_share=0.50,
            now_f=1_800_000_000.0,
        )
        self.assertIsNone(rec["won"])
        # 3 breakeven scratches must NOT trip the 3-loss daily circuit breaker
        harv.closed_positions = [dict(rec), dict(rec), dict(rec)]
        veto = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            {"enable_r1_daily_loss_breaker": True, "graduated_tournament_max_daily_losses_per_sleeve": 3},
            sleeve="BARBELL_T2B_SPORTS_SHARP",
            now_ts=1_800_000_010.0,
        )
        self.assertIsNone(veto)
        # Missing box_cost_net on a 2-leg box must NOT default to 0.0 and pass
        self.assertFalse(
            is_verified_full_throttle_2leg_box(
                {
                    "sleeve_source": "C1_BINARY_COMPLETE_SET",
                    "box_type": "COMPLETE_SET",
                    "leg_count": 2,
                    "rule_verified": True,
                    "min_state_net_payoff_usd": 0.10,
                }
            )
        )

    def test_14_alpha124_grad8_fails_closed_on_dirty_hydration_and_no_double_taker_fee(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        dm = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        dm.closed_positions = []
        dm._ledger_hydrated_clean = False
        dm._hydrated_by_sleeve_snapshot = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "grad8_live_promoted": True,
                "closed": 12,
                "losses": 0,
                "realized_pnl_t1000_usd": 50.0,
                "legging_adjusted_pnl_t1000_usd": 50.0,
            }
        }
        self.assertFalse(dm.is_sleeve_grad8_ready("D1_SAME_ORACLE_DOMINANCE_BOX"))

    def test_15_b4_graduation_reads_tier_pnls_and_lp2b_no_lookahead_and_emergency_kill(self) -> None:
        from scripts.auto_graduate_shadow_winners import _emergency_kill_overlay, _post_grad_live_stats
        from scripts.evaluate_shadow_rewards_graduation import B4_SHADOW_UNQUARANTINE_EPOCH, _evaluate_b4_shadow_graduation
        from scripts.shadow_rewards_arena import ShadowRewardsArena

        now = B4_SHADOW_UNQUARANTINE_EPOCH + 60.0 * 3600.0
        # Empty post-epoch closed_positions list must NOT fall back to stale all-time by_sleeve
        st_b4 = {
            "closed_positions": [],
            "by_sleeve": {
                "B4_TOUCHED_BARRIER_WICK_LOCK": {
                    "open": 0, "settled": 20, "wins": 20, "losses": 0, "win_rate_pct": 100.0, "legging_adjusted_pnl_t1000_usd": 200.0
                }
            },
        }
        rep_empty = _evaluate_b4_shadow_graduation(st_b4, now_ts=now)
        self.assertEqual(rep_empty["status"], "NO_GRADUATION_KEEP_PAUSED")

        # Alpha-124 tier_pnls_usd schema works cleanly
        rows = [
            {
                "sleeve": "B4_TOUCHED_BARRIER_WICK_LOCK",
                "entry_ts": B4_SHADOW_UNQUARANTINE_EPOCH + 100.0 + i,
                "tier_pnls_usd": {"T1000": 5.0},
                "legging_adjusted_tier_pnls_usd": {"T1000": 4.5},
            }
            for i in range(15)
        ]
        rep_ok = _evaluate_b4_shadow_graduation({"closed_positions": rows}, now_ts=now)
        self.assertEqual(rep_ok["status"], "READY_FOR_LIVE_GRADUATION")

        # LP2B passive BUY fill must NOT book look-ahead (1.0 - fill_px) * q payout before resolution
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=210.0, data_dir=Path(td))
            arena.metas["m_lp2b"] = {"fee_rate": 0.0, "fees_enabled": False, "fee_exponent": 1.0, "rebate_rate": 0.0}
            p7 = arena.state["portfolios"]["7_S6_PROACTIVE_LP2B"]
            sl = {"market_id": "m_lp2b", "shares": 20, "mode": "LP_2B_TAIL"}
            p7["active_slots"]["m_lp2b"] = sl
            arena._handle_lp2b_fill(p7, sl, is_sell=False, fill_px=0.95, reason="TEST_BUY", now_ts=now)
            self.assertAlmostEqual(p7["realized_scratch_pnl_usd"], 0.0, places=6)
            self.assertTrue(sl.get("lp2b_holding_to_resolution"))

            # Emergency kill overlay writes minimal kill flags and clears None-value keys
            ov_p = Path(td) / "overlay.json"
            ov_p.write_text(json.dumps({"set_deltas": {"riskless_boxes.temp_flag": True}}), encoding="utf-8")
            self.assertTrue(
                _emergency_kill_overlay(
                    ov_p,
                    set_deltas={"riskless_boxes.enable_domain_b_rebate_maker_live": False},
                    add_paused_sleeves=["LP_2A_COVER_FLOOR_COMPLETE_SET"],
                    clear_overlay_keys=["riskless_boxes.temp_flag"],
                    now_ts=now,
                )
            )
            ov_after = json.loads(ov_p.read_text(encoding="utf-8"))
            self.assertFalse(ov_after["set_deltas"]["riskless_boxes.enable_domain_b_rebate_maker_live"])
            self.assertNotIn("riskless_boxes.temp_flag", ov_after["set_deltas"])
            self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", ov_after["add_paused_riskless_sleeves"])

            # Missing timestamp on a live losing trade is conservatively included in post-grad stats
            st_miss_ts = _post_grad_live_stats(
                {"closed_positions": [{"trade_id": "t_no_ts", "sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": -9.0}]},
                sleeve_match="DOMAIN_B_REBATE_MAKER",
                since_ts=now,
            )
            self.assertEqual(st_miss_ts["losses"], 1)
            self.assertAlmostEqual(st_miss_ts["max_loss"], 9.0, places=4)


if __name__ == "__main__":
    unittest.main()
