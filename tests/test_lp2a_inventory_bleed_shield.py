import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

from scripts.evaluate_shadow_rewards_graduation import (
    V3_DOMAIN_A_TRACKS,
    _domain_a_promotion_manifest,
)
from scripts.shadow_rewards_arena import (
    LP_PORTFOLIO_IDS,
    VACUUM_SAFE_PORTFOLIO_IDS,
    LiveBookState,
    ShadowRewardsArena,
    build_lp_candidate_zero_bleed_shield,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.holistic_strategy_governance import (
    HotReloadConfigManager,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    decide_lp2a_post_fill_inventory_action,
    evaluate_lp2a_inventory_bleed_shield,
    evaluate_lp_reward_and_rebate_market,
)


def _mk_book(
    tok: str,
    bids: Tuple[Tuple[float, float], ...],
    asks: Tuple[Tuple[float, float], ...],
    tick: float = 0.01,
) -> V8NormalizedBook:
    return V8NormalizedBook(token_id=tok, bids=bids, asks=asks, tick_size=tick)


class _WSStub:
    def __init__(self, books: Dict[str, V8NormalizedBook], now_ts: float) -> None:
        self._books = {
            tok: {
                "bids": [{"price": str(px), "size": str(sz)} for px, sz in bk.bids],
                "asks": [{"price": str(px), "size": str(sz)} for px, sz in bk.asks],
                "tick_size": bk.tick_size,
                "_ws_ts": now_ts,
            }
            for tok, bk in books.items()
        }

    def get_book_with_age(self, tok: str, now_ts: float = 0.0) -> Tuple[Optional[Dict[str, Any]], float]:
        return self._books.get(tok), 0.2

    def get_book(self, tok: str) -> Optional[Dict[str, Any]]:
        return self._books.get(tok)


class _DummyVacuumExecutor:
    """Minimal deterministic live-style executor stub for Phase A1/A2 LP_2A orchestrator tests."""

    def __init__(self, books_by_tok: Dict[str, V8NormalizedBook]) -> None:
        self.books_by_tok = dict(books_by_tok)
        self.unwind_calls: List[Dict[str, Any]] = []
        self.maker_exit_calls: List[Dict[str, Any]] = []
        self.cancel_calls: List[str] = []
        self._oid_seq = 100

    def get_collateral_balance(self) -> float:
        return 263.94

    def get_order_status(self, oid: str) -> Dict[str, Any]:
        return {"orderID": oid, "status": "LIVE", "size_matched": 0.0}

    def cancel_order(self, oid: str) -> Dict[str, Any]:
        self.cancel_calls.append(str(oid))
        return {"orderID": oid, "is_canceled": True, "canceled": True, "matched": 0.0, "size_matched": 0.0}

    def execute_unwind_order(
        self,
        token_id: str,
        *,
        size: float,
        side: str = "SELL",
        min_price: float = 0.01,
        neg_risk: bool = False,
        strict_fok: bool = False,
    ) -> Dict[str, Any]:
        self.unwind_calls.append({
            "token_id": token_id,
            "size": float(size),
            "side": side,
            "min_price": float(min_price),
            "neg_risk": bool(neg_risk),
            "strict_fok": bool(strict_fok),
        })
        bk = self.books_by_tok.get(token_id)
        bb = float(bk.best_bid) if (bk is not None and bk.best_bid is not None) else 0.0
        if bb > 0.0 and bb >= float(min_price) - 1e-9:
            return {
                "success": True,
                "matched_size": float(size),
                "taking_amount": round(float(size) * bb, 6),
                "fee_usd": 0.0,
            }
        return {"success": False, "matched_size": 0.0, "error": "no_fill"}

    def post_maker_exit_order(
        self,
        token_id: str,
        price: float,
        size: float,
        *,
        side: str = "SELL",
        neg_risk: bool = False,
    ) -> Dict[str, Any]:
        self._oid_seq += 1
        oid = f"rec_oid_{self._oid_seq}"
        self.maker_exit_calls.append({
            "token_id": token_id,
            "price": float(price),
            "size": float(size),
            "side": side,
            "neg_risk": bool(neg_risk),
            "orderID": oid,
        })
        return {"success": True, "orderID": oid, "matched_size": 0.0}


class TestLP2AInventoryBleedShield(unittest.TestCase):
    def setUp(self) -> None:
        self.calm_yes = _mk_book(
            "tok_y",
            bids=((0.49, 180.0), (0.48, 160.0), (0.47, 150.0), (0.46, 150.0), (0.45, 200.0)),
            asks=((0.51, 180.0), (0.52, 160.0)),
        )
        self.calm_no = _mk_book(
            "tok_n",
            bids=((0.49, 180.0), (0.48, 160.0), (0.47, 150.0), (0.46, 150.0), (0.45, 200.0)),
            asks=((0.51, 180.0), (0.52, 160.0)),
        )
        self.fee0 = FeeScheduleSpec(fee_type="zero_fees", fees_enabled=False, rate=0.0, exponent=1.0)
        self.fee5 = FeeScheduleSpec(fee_type="politics_fees", fees_enabled=True, rate=0.05, exponent=1.0)

    def test_01_structural_shield_blocks_all_four_empirical_bleed_drivers(self) -> None:
        # 0. Clean calm non-NegRisk fortress passes with full metrics
        ok_clean, rsn_clean, met_clean = evaluate_lp2a_inventory_bleed_shield(
            self.calm_yes,
            self.calm_no,
            bid_yes_px=0.48,
            bid_no_px=0.48,
            shares=20.0,
            fee_spec=self.fee0,
            neg_risk=False,
            volume_24hr=250.0,
            volume_1wk=1400.0,
            market_liquidity_usd=8000.0,
            one_hour_price_change=0.002,
            one_day_price_change=0.005,
            one_week_price_change=0.015,
            rolling_1h_mid_range=0.005,
            for_entry=True,
        )
        self.assertTrue(ok_clean, rsn_clean)
        self.assertGreaterEqual(met_clean["min_ahead_sh"], 180.0)
        self.assertLessEqual(met_clean["max_sweep_4x_drop"], 0.015)

        # 1a. Blocks 5%-fee NegRisk (59.5% of post-Nov-25 live bleed)
        ok_f5_nr, rsn_f5_nr, _ = evaluate_lp2a_inventory_bleed_shield(
            self.calm_yes, self.calm_no,
            bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee5, neg_risk=True,
            volume_24hr=100.0, volume_1wk=500.0, market_liquidity_usd=20000.0, for_entry=True,
        )
        self.assertFalse(ok_f5_nr)
        self.assertIn("FEE5_NEGRISK", rsn_f5_nr)

        # 1b. Blocks active 5%-fee non-NegRisk (catching weekly churn via vol_1wk / 7!)
        ok_f5_wk, rsn_f5_wk, _ = evaluate_lp2a_inventory_bleed_shield(
            self.calm_yes, self.calm_no,
            bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee5, neg_risk=False,
            volume_24hr=100.0, volume_1wk=7000.0, market_liquidity_usd=10000.0, for_entry=True,
        )
        self.assertFalse(ok_f5_wk)
        self.assertIn("FEE5_ACTIVE", rsn_f5_wk)

        # 1c. Blocks thin-liquidity or unstable NegRisk even at 0% fee
        ok_nr_liq, rsn_nr_liq, _ = evaluate_lp2a_inventory_bleed_shield(
            self.calm_yes, self.calm_no,
            bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee0, neg_risk=True,
            volume_24hr=200.0, market_liquidity_usd=2500.0, for_entry=True,
        )
        self.assertFalse(ok_nr_liq)
        self.assertIn("NEGRISK_THIN_LIQ", rsn_nr_liq)

        # 2. Blocks trending / repricing markets (1h / 1d / 1w / rolling 1h drift)
        for kw, tag in (
            ({"one_hour_price_change": 0.020}, "UNSTABLE_1H"),
            ({"one_day_price_change": -0.045}, "UNSTABLE_1D"),
            ({"one_week_price_change": 0.120}, "UNSTABLE_1W"),
            ({"rolling_1h_mid_range": 0.030}, "ROLLING_1H_DRIFT"),
        ):
            ok_u, rsn_u, _ = evaluate_lp2a_inventory_bleed_shield(
                self.calm_yes, self.calm_no,
                bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee0, neg_risk=False,
                volume_24hr=150.0, market_liquidity_usd=8000.0, for_entry=True, **kw,
            )
            self.assertFalse(ok_u)
            self.assertIn(tag, rsn_u)

        # 3. Blocks unshielded thin front queue even when total wall_3c below us is huge!
        thin_front_y = _mk_book(
            "tok_y_tf",
            bids=((0.49, 15.0), (0.48, 800.0), (0.47, 500.0), (0.46, 500.0)),
            asks=((0.51, 200.0),),
        )
        ok_tf, rsn_tf, _ = evaluate_lp2a_inventory_bleed_shield(
            thin_front_y, self.calm_no,
            bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee0, neg_risk=False,
            volume_24hr=200.0, market_liquidity_usd=8000.0, for_entry=True,
        )
        self.assertFalse(ok_tf)
        self.assertIn("THIN_FRONT_QUEUE", rsn_tf)

        # 4. Blocks 4x-clip air-pocket cliff strictly below our bid!
        air_pocket_y = _mk_book(
            "tok_y_ap",
            bids=((0.49, 250.0), (0.48, 120.0), (0.47, 15.0), (0.35, 300.0)),
            asks=((0.51, 200.0),),
        )
        ok_ap, rsn_ap, met_ap = evaluate_lp2a_inventory_bleed_shield(
            air_pocket_y, self.calm_no,
            bid_yes_px=0.48, bid_no_px=0.48, shares=20.0, fee_spec=self.fee0, neg_risk=False,
            volume_24hr=100.0, market_liquidity_usd=8000.0, for_entry=True,
        )
        self.assertFalse(ok_ap)
        self.assertIn("AIR_POCKET_SWEEP", rsn_ap)
        self.assertGreater(met_ap["max_sweep_4x_drop"], 0.035)

    def test_02_multi_tick_shield_search_steps_behind_thin_l1_to_deep_l2_wall(self) -> None:
        # Thin L1 (20sh @ 0.49) sitting above a massive L2 wall (300sh @ 0.48), with deep cushion below.
        # At k=1 (bid=0.48), ahead=20sh (FAILS shield). At k=2 (bid=0.47), ahead=320sh (PASSES shield & scores Q_min!).
        yb = _mk_book(
            "tok_y_mt",
            bids=((0.49, 20.0), (0.48, 300.0), (0.47, 150.0), (0.46, 150.0), (0.45, 200.0)),
            asks=((0.51, 200.0), (0.52, 200.0)),
        )
        nb = _mk_book(
            "tok_n_mt",
            bids=((0.49, 20.0), (0.48, 300.0), (0.47, 150.0), (0.46, 150.0), (0.45, 200.0)),
            asks=((0.51, 200.0), (0.52, 200.0)),
        )
        ev = evaluate_lp_reward_and_rebate_market(
            market_id="m_mt",
            condition_id="0xmt",
            yes_book=yb,
            no_book=nb,
            fee_spec=self.fee0,
            daily_pool_usd=50.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.5,
            holding_rewards_enabled=False,
            is_post_clinch_locked=False,
            min_live_cover_floor_per_share=-0.025,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            enable_inventory_bleed_shield=True,
            neg_risk=False,
            volume_24hr=200.0,
            volume_1wk=1000.0,
            market_liquidity_usd=10000.0,
            one_hour_price_change=0.0,
            one_day_price_change=0.005,
            one_week_price_change=0.010,
        )
        self.assertIsNotNone(ev)
        self.assertAlmostEqual(ev.recommended_bid_px, 0.47, places=4)
        self.assertAlmostEqual(ev.recommended_bid_no_px, 0.47, places=4)
        self.assertGreater(ev.our_q_min_score, 0.0)

    def test_03_spread_gated_post_fill_exit_separates_vacuum_vs_confirmed_repricing(self) -> None:
        # Case A: Post-sweep air-pocket vacuum (exact 5194659 / 5151815 scenario: fill=0.40, bid=0.126, ask=0.40)
        d_vac = decide_lp2a_post_fill_inventory_action(
            fill_px=0.40, shares=20.0, best_bid=0.126, best_ask=0.40, tick_size=0.01, fee_rate=0.0, elapsed_sec=2.0,
        )
        self.assertEqual(d_vac["action"], "VACUUM_PASSIVE_WORKOUT")
        self.assertFalse(d_vac["allow_taker_unwind"])
        self.assertTrue(d_vac["is_vacuum"])
        self.assertGreaterEqual(d_vac["target_maker_ask_px"], 0.37)

        # Case B: Missing bid vacuum -> NEVER cross at $0
        d_nobid = decide_lp2a_post_fill_inventory_action(
            fill_px=0.40, shares=20.0, best_bid=None, best_ask=0.41, tick_size=0.01, elapsed_sec=5.0,
        )
        self.assertEqual(d_nobid["action"], "VACUUM_PASSIVE_WORKOUT")
        self.assertFalse(d_nobid["allow_taker_unwind"])
        self.assertAlmostEqual(d_nobid["target_maker_ask_px"], 0.40, places=4)

        # Case C: Vacuum steps monotonically lower after vacuum_hold_be_sec (180s..900s), still no panic taker dump while wide!
        d_vac_mid = decide_lp2a_post_fill_inventory_action(
            fill_px=0.40, shares=20.0, best_bid=0.22, best_ask=0.40, tick_size=0.01, elapsed_sec=540.0,
            prev_recovery_ask_px=d_vac["target_maker_ask_px"],
        )
        self.assertFalse(d_vac_mid["allow_taker_unwind"])
        self.assertLessEqual(d_vac_mid["target_maker_ask_px"], d_vac["target_maker_ask_px"])

        # Case D: Vacuum timeout cut triggers ONLY once spread re-compresses <= 4.5c & drop <= 6c
        d_vac_recomp = decide_lp2a_post_fill_inventory_action(
            fill_px=0.40, shares=20.0, best_bid=0.35, best_ask=0.39, tick_size=0.01, elapsed_sec=920.0,
        )
        self.assertEqual(d_vac_recomp["action"], "CONFIRMED_TIGHT_REPRICING_CUT")
        self.assertTrue(d_vac_recomp["allow_taker_unwind"])

        # Case E: Calm tight fill (1c below fill, spread 1c, t=10s) -> 0%-fee passive bounce window
        d_calm = decide_lp2a_post_fill_inventory_action(
            fill_px=0.50, shares=20.0, best_bid=0.49, best_ask=0.50, tick_size=0.01, elapsed_sec=10.0,
        )
        self.assertEqual(d_calm["action"], "CALM_TIGHT_PASSIVE_BOUNCE")
        self.assertFalse(d_calm["allow_taker_unwind"])

        # Case F: Confirmed tight-book repricing (spread 2c, bid dropped 3c -> exact 2750302/6598314 trend case) -> CUT IMMEDIATELY!
        d_tight_cut = decide_lp2a_post_fill_inventory_action(
            fill_px=0.50, shares=20.0, best_bid=0.47, best_ask=0.49, tick_size=0.01, elapsed_sec=2.0,
        )
        self.assertEqual(d_tight_cut["action"], "CONFIRMED_TIGHT_REPRICING_CUT")
        self.assertTrue(d_tight_cut["allow_taker_unwind"])
        self.assertAlmostEqual(d_tight_cut["taker_min_px"], 0.46, places=4)

        # Case G: Instant profitable/breakeven net bid -> exit immediately!
        d_be = decide_lp2a_post_fill_inventory_action(
            fill_px=0.48, shares=20.0, best_bid=0.49, best_ask=0.50, tick_size=0.01, fee_rate=0.0, elapsed_sec=1.0,
        )
        self.assertEqual(d_be["action"], "INSTANT_BE_OR_PROFIT_UNWIND")
        self.assertTrue(d_be["allow_taker_unwind"])

    def test_04_live_orchestrator_vacuum_safe_exit_and_0s_shield_evacuation(self) -> None:
        now = 1_800_000_000.0

        # 4a. Vacuum-safe Phase A2: filled 20 YES @ 0.40 facing wide post-sweep vacuum (bid=0.13, ask=0.40)
        # MUST NOT panic-dump via execute_unwind_order; MUST rest 0%-fee passive recovery SELL inside spread!
        vac_y = _mk_book("ty_vac", bids=((0.13, 100.0), (0.12, 100.0)), asks=((0.40, 100.0), (0.41, 100.0)))
        vac_n = _mk_book("tn_vac", bids=((0.60, 100.0),), asks=((0.87, 100.0),))
        ex_vac = _DummyVacuumExecutor({"ty_vac": vac_y, "tn_vac": vac_n})
        harv_vac = SimpleNamespace(
            dry_run=False,
            executor=ex_vac,
            _pos_market_ws=_WSStub({"ty_vac": vac_y, "tn_vac": vac_n}, now),
            active_positions={
                "lp2a_vac_1": {
                    "trade_id": "lp2a_vac_1",
                    "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "quote_mode": "DUAL_BUY",
                    "market_id": "m_vac",
                    "condition_id": "0xvac",
                    "yes_token_id": "ty_vac",
                    "no_token_id": "tn_vac",
                    "token_id": "ty_vac",
                    "entry_shares": 20.0,
                    "remaining_shares": 20.0,
                    "held_yes_shares": 20.0,
                    "held_no_shares": 0.0,
                    "bought_yes_shares": 20.0,
                    "bought_no_shares": 0.0,
                    "bought_yes_cost_usd": 8.0,
                    "bought_no_cost_usd": 0.0,
                    "filled_yes_shares": 0.0,
                    "filled_no_shares": 0.0,
                    "filled_yes_cash_usd": 0.0,
                    "filled_no_cash_usd": 0.0,
                    "entry_cost_usd": 8.0,
                    "remaining_cost_basis": 8.0,
                    "ask_yes_order_id": "",
                    "ask_no_order_id": "",
                    "ask_yes_px": 0.42,
                    "ask_no_px": 0.60,
                    "tick_size": 0.01,
                    "daily_pool_usd": 40.0,
                    "rewards_max_spread_cents": 4.5,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "neg_risk": False,
                    "status": "POSITION_CONFIRMED",
                    "entry_ts": now - 5.0,
                    "candle_expiry_ts": now + 86400.0 * 10,
                    "cluster_key": "CAT_TEST_VAC",
                }
            },
            pending_entry_intents={},
            _last_known_collateral=263.94,
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_quote_mode": "DUAL_BUY",
                "v8_lp_2a_enable_inventory_bleed_shield": True,
                "v8_lp_2a_enable_vacuum_safe_exit": True,
                "v8_lp_2a_max_scratch_loss_per_share": 0.025,
                "v8_lp_2a_max_scratch_loss_usd": 1.50,
            },
            _v8_lp_2a_candidates_path=Path(tempfile.gettempdir()) / "nonexistent_lp2a_vac_cands.json",
        )
        step_v8_lp_2a_cover_floor_orchestrator(harv_vac, now_ts=now)
        self.assertEqual(len(ex_vac.unwind_calls), 0, "MUST NOT panic-dump across wide post-sweep vacuum!")
        self.assertEqual(len(ex_vac.maker_exit_calls), 1)
        self.assertGreaterEqual(ex_vac.maker_exit_calls[0]["price"], 0.37)

        # 4b. Confirmed tight-book repricing (fill=0.50, bid=0.47, ask=0.49, spread=2c) MUST cut immediately
        # AND enforce 24h severe market cooldown + 2h cluster cooldown!
        tight_y = _mk_book("ty_tr", bids=((0.47, 100.0), (0.46, 100.0)), asks=((0.49, 100.0), (0.50, 100.0)))
        tight_n = _mk_book("tn_tr", bids=((0.51, 100.0),), asks=((0.53, 100.0),))
        ex_tr = _DummyVacuumExecutor({"ty_tr": tight_y, "tn_tr": tight_n})
        harv_tr = SimpleNamespace(
            dry_run=False,
            executor=ex_tr,
            _pos_market_ws=_WSStub({"ty_tr": tight_y, "tn_tr": tight_n}, now),
            active_positions={
                "lp2a_tr_1": {
                    "trade_id": "lp2a_tr_1",
                    "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "quote_mode": "DUAL_BUY",
                    "market_id": "m_tr",
                    "condition_id": "0xtr",
                    "yes_token_id": "ty_tr",
                    "no_token_id": "tn_tr",
                    "token_id": "ty_tr",
                    "entry_shares": 20.0,
                    "remaining_shares": 20.0,
                    "held_yes_shares": 20.0,
                    "held_no_shares": 0.0,
                    "bought_yes_shares": 20.0,
                    "bought_no_shares": 0.0,
                    "bought_yes_cost_usd": 10.0,
                    "bought_no_cost_usd": 0.0,
                    "filled_yes_shares": 0.0,
                    "filled_no_shares": 0.0,
                    "filled_yes_cash_usd": 0.0,
                    "filled_no_cash_usd": 0.0,
                    "entry_cost_usd": 10.0,
                    "remaining_cost_basis": 10.0,
                    "ask_yes_order_id": "",
                    "ask_no_order_id": "",
                    "ask_yes_px": 0.52,
                    "ask_no_px": 0.50,
                    "tick_size": 0.01,
                    "daily_pool_usd": 40.0,
                    "rewards_max_spread_cents": 4.5,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "neg_risk": False,
                    "status": "POSITION_CONFIRMED",
                    "entry_ts": now - 5.0,
                    "candle_expiry_ts": now + 86400.0 * 10,
                    "cluster_key": "CAT_TEST_TIGHT",
                }
            },
            pending_entry_intents={},
            _last_known_collateral=263.94,
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_quote_mode": "DUAL_BUY",
                "v8_lp_2a_enable_inventory_bleed_shield": True,
                "v8_lp_2a_enable_vacuum_safe_exit": True,
                "v8_lp_2a_max_scratch_loss_per_share": 0.025,
                "v8_lp_2a_max_scratch_loss_usd": 1.50,
            },
            _v8_lp_2a_candidates_path=Path(tempfile.gettempdir()) / "nonexistent_lp2a_tr_cands.json",
        )
        res_tr = step_v8_lp_2a_cover_floor_orchestrator(harv_tr, now_ts=now)
        self.assertEqual(len(ex_tr.unwind_calls), 1, "Confirmed tight-book repricing MUST execute bounded taker cut!")
        self.assertEqual(len(res_tr["closed"]), 1)
        cd_map = getattr(harv_tr, "_v8_lp_2a_reentry_cd", {})
        cl_cd_map = getattr(harv_tr, "_v8_lp_2a_cluster_reentry_cd", {})
        self.assertGreaterEqual(cd_map.get("m_tr", 0.0), now + 86000.0, "Severe >=2c/sh scratch must trigger 24h market cooldown!")
        self.assertGreaterEqual(cl_cd_map.get("CAT_TEST_TIGHT", 0.0), now + 7100.0, "Scratch must trigger 2h cluster cooldown!")

        # 4c. Phase A1 0-second front-shield collapse: resting DUAL_BUY with entry_ahead=200sh drops to 40sh -> instant cancel!
        col_y = _mk_book("ty_col", bids=((0.49, 40.0), (0.48, 120.0), (0.47, 150.0), (0.46, 150.0)), asks=((0.51, 150.0),))
        col_n = _mk_book("tn_col", bids=((0.49, 200.0), (0.48, 120.0), (0.47, 150.0), (0.46, 150.0)), asks=((0.51, 150.0),))
        ex_col = _DummyVacuumExecutor({"ty_col": col_y, "tn_col": col_n})
        base_it = {
            "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "lp2a_slot_id": "slot_col",
            "market_id": "m_col",
            "condition_id": "0xcol",
            "neg_risk": False,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
            "posted_shares": 20.0,
            "entry_shares": 20.0,
            "daily_pool_usd": 40.0,
            "rewards_max_spread_cents": 4.5,
            "entry_ahead_shares": 200.0,
            "volume_24hr": 150.0,
            "market_liquidity_usd": 8000.0,
            "candle_expiry_ts": now + 86400.0 * 10,
            "entry_ts": now - 60.0,
            "ts": now - 60.0,
            "heartbeat_ts": now - 5.0,
            "managed_faml_quoter": True,
        }
        harv_col = SimpleNamespace(
            dry_run=False,
            executor=ex_col,
            _pos_market_ws=_WSStub({"ty_col": col_y, "tn_col": col_n}, now),
            active_positions={},
            pending_entry_intents={
                "slot_col_YES": {**base_it, "outcome": "YES", "order_id": "oid_col_y", "token_id": "ty_col", "bid_px": 0.48, "notional_usd": 9.60},
                "slot_col_NO": {**base_it, "outcome": "NO", "order_id": "oid_col_n", "token_id": "tn_col", "bid_px": 0.48, "notional_usd": 9.60},
            },
            _last_known_collateral=263.94,
            _riskless_boxes_cfg={
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_quote_mode": "DUAL_BUY",
                "v8_lp_2a_defensive_behind_l1_ticks": 1,
                "v8_lp_2a_front_exposed_wait_sec": 30.0,
                "v8_lp_2a_enable_in_place_repeg": False,
                "v8_lp_2a_enable_inventory_bleed_shield": True,
            },
            _v8_lp_2a_candidates_path=Path(tempfile.gettempdir()) / "nonexistent_lp2a_col_cands.json",
        )
        step_v8_lp_2a_cover_floor_orchestrator(harv_col, now_ts=now)
        self.assertEqual(len(harv_col.pending_entry_intents), 0, "Front-shield collapse MUST evacuate at t=0s ($0 loss)!")
        self.assertIn("oid_col_y", ex_col.cancel_calls)
        self.assertIn("oid_col_n", ex_col.cancel_calls)

    def test_05_shadow_track_27_a7_zero_bleed_shield_and_graduation_parity(self) -> None:
        self.assertIn("27_A7_ZERO_BLEED_SHIELD", LP_PORTFOLIO_IDS)
        self.assertIn("27_A7_ZERO_BLEED_SHIELD", VACUUM_SAFE_PORTFOLIO_IDS)
        self.assertIn("27_A7_ZERO_BLEED_SHIELD", V3_DOMAIN_A_TRACKS)
        man = _domain_a_promotion_manifest("27_A7_ZERO_BLEED_SHIELD")
        self.assertTrue(man["config_deltas"]["riskless_boxes.v8_lp_2a_enable_inventory_bleed_shield"])
        self.assertTrue(man["config_deltas"]["riskless_boxes.v8_lp_2a_enable_vacuum_safe_exit"])

        now = 1_800_000_000.0
        base_meta = {
            "market_id": "7701",
            "condition_id": "0x7701",
            "event_id": "ev7701",
            "question": "Will City X approve the municipal transit charter by December 2027?",
            "slug": "city-x-transit-charter",
            "description": "Resolves YES if approved.",
            "created_ts": now - 10.0 * 86400.0,
            "end_ts": now + 90.0 * 86400.0,
            "neg_risk": False,
            "holding_rewards_enabled": False,
            "fees_enabled": False,
            "fee_type": "zero_fees",
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "rebate_rate": 0.0,
            "volume_24hr": 200.0,
            "volume_1wk": 1000.0,
            "one_hour_price_change": 0.001,
            "one_day_price_change": 0.005,
            "one_week_price_change": 0.015,
            "liquidity_usd": 12000.0,
            "tick_size": 0.01,
            "min_order_size": 5.0,
            "uma_status": "",
            "yes_token": "ty_7701",
            "no_token": "tn_7701",
            "daily_pool_usd": 50.0,
            "rewards_min_size": 20.0,
            "rewards_max_spread_cents": 4.5,
        }
        # Clean market passes 27_A7
        c_ok = build_lp_candidate_zero_bleed_shield(base_meta, self.calm_yes, self.calm_no, 0.50, now)
        self.assertIsNotNone(c_ok)
        self.assertGreaterEqual(c_ok["entry_ahead_shares"], 100.0)

        # 5%-fee NegRisk rejected by 27_A7
        m_bad_nr = dict(base_meta, neg_risk=True, fees_enabled=True, fee_rate=0.05)
        self.assertIsNone(build_lp_candidate_zero_bleed_shield(m_bad_nr, self.calm_yes, self.calm_no, 0.50, now))

        # Trending 1w drift rejected by 27_A7
        m_bad_tr = dict(base_meta, one_week_price_change=0.18)
        self.assertIsNone(build_lp_candidate_zero_bleed_shield(m_bad_tr, self.calm_yes, self.calm_no, 0.50, now))

        # Shadow arena vacuum-safe unwind test: wide vacuum -> passive recovery (NOT immediate dump!)
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td))
            arena.metas["7701"] = dict(base_meta)
            arena.books["ty_7701"] = LiveBookState("ty_7701", tick_size=0.01)
            arena.books["tn_7701"] = LiveBookState("tn_7701", tick_size=0.01)
            arena.books["ty_7701"].apply_snapshot([(0.13, 100.0), (0.12, 100.0)], [(0.40, 100.0)], now)
            arena.books["tn_7701"].apply_snapshot([(0.60, 100.0)], [(0.87, 100.0)], now)
            arena.state["pending_unwinds"].append({
                "portfolio_id": "27_A7_ZERO_BLEED_SHIELD",
                "market_id": "7701",
                "question": base_meta["question"],
                "mode": "DUAL_BUY",
                "tag": "A7_ZERO_BLEED_SHIELD_B1",
                "unwind_kind": "SELL_FILLED_TOKEN",
                "filled_token": "ty_7701",
                "opp_token": "tn_7701",
                "filled_side": "YES",
                "fill_px": 0.40,
                "shares": 20,
                "fill_ts": now,
                "execute_at": now + 0.5,
                "reason": "BOOK_ASK_CROSSED",
                "allow_passive_recovery": True,
                "vacuum_safe_exit": True,
                "cluster_key": "CAT_TEST",
                "entry_mid_at_fill": 0.40,
                "wall_3c_at_fill": 300.0,
            })
            arena.process_due_unwinds_and_markouts(now_ts=now + 1.0)
            p27 = arena.state["portfolios"]["27_A7_ZERO_BLEED_SHIELD"]
            self.assertIn("7701", p27["passive_recoveries"], "27_A7 must hold passive workout across wide vacuum!")
            self.assertEqual(p27["realized_scratch_pnl_usd"], 0.0)
            self.assertGreaterEqual(p27["passive_recoveries"]["7701"]["sell_px"], 0.37)

            # Once book turns into tight-spread confirmed repricing (bid=0.35, ask=0.37, spread=2c), 27_A7 cuts cleanly!
            arena.books["ty_7701"].apply_snapshot([(0.35, 100.0), (0.34, 100.0)], [(0.37, 100.0)], now + 20.0)
            arena.process_due_unwinds_and_markouts(now_ts=now + 20.0)
            self.assertNotIn("7701", p27["passive_recoveries"])
            self.assertEqual(p27["passive_recoveries_taker_stopped"], 1)
            self.assertLess(p27["realized_scratch_pnl_usd"], 0.0)
            self.assertGreater(p27["realized_scratch_pnl_usd"], -1.50)

    def test_06_live_config_loads_bleed_shield_and_preserves_pcl039_pause(self) -> None:
        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg = HotReloadConfigManager(config_path=cfg_path).snapshot
        rb = cfg["riskless_boxes"]
        self.assertTrue(rb["v8_lp_2a_enable_inventory_bleed_shield"])
        self.assertTrue(rb["v8_lp_2a_enable_vacuum_safe_exit"])
        self.assertTrue(rb["v8_lp_2a_block_fee5_negrisk"])
        self.assertAlmostEqual(rb["v8_lp_2a_max_fee5_vol_eff_usd"], 600.0, places=2)
        self.assertAlmostEqual(rb["v8_lp_2a_min_ahead_shares"], 100.0, places=2)
        self.assertAlmostEqual(rb["v8_lp_2a_max_4x_sweep_drop"], 0.035, places=4)
        self.assertAlmostEqual(rb["v8_lp_2a_vacuum_spread_threshold"], 0.040, places=4)
        # PCL-039 live pause invariants strictly preserved until explicit Owner re-enable:
        self.assertFalse(raw["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(raw["riskless_boxes"]["v8_lp_2a_allow_managed_loss_quoter"])
        self.assertTrue(raw["riskless_boxes"]["freeze_domain_a_auto_graduation"])
        self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", raw["riskless_boxes"]["paused_riskless_sleeves"])


if __name__ == "__main__":
    unittest.main()
