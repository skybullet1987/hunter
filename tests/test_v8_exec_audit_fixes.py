"""
DOMINUS v8.0 — Execution Audit & Profit Maximization Fixes Suite (`tests/test_v8_exec_audit_fixes.py`).

Covers all runtime execution, tick-cache, split-position, LP_2A/LP_2B, SYNTH_SPLIT_ROUTER,
WS freshness, recorder lead-state heartbeat, and directional_alpha SQLite/cache fixes (`unittest`).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.polymarket_terminal_recorder import (
    PolymarketDualFeed1HRecorder,
    read_lead_state,
)
from src.polymarket_research.polymarket_ws_streams import PolymarketClobMarketWsTracker
import src.polymarket_research.riskless_machine_gun_engine as mgun_mod
import src.polymarket_research.riskless_protocol_v2_expansion as rp2_mod
import src.polymarket_research.stage_c_zero_loss_velocity as sc_mod
from src.directional_alpha.data_engineering import connect_research_db, initialize_research_db
from src.directional_alpha.shadow_runner import ForwardShadowRunner, ShadowConfig
from src.directional_alpha.strategy_families import (
    ExecutionAdapter,
    MarketContractRecord,
    PriceTick,
)


class TestExecutorOverroundAndTickFixes(unittest.TestCase):
    def test_overround_unwind_min_price_exceeds_tick_ceiling_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex._tick_size_cache["tok_a"] = 0.01
            ex._tick_size_cache["tok_b"] = 0.01
            res = ex.execute_atomic_box_overround_unwind(
                box_id="OVR_CEIL_1",
                leg_a_token_id="tok_a",
                leg_a_min_price=0.995,  # 0.01 tick clamps CEILING down to 0.99 < 0.995
                leg_b_token_id="tok_b",
                leg_b_min_price=0.50,
                shares=10.0,
            )
            self.assertFalse(res["success"])
            self.assertEqual(res["error"], "OVERROUND_MIN_PRICE_EXCEEDS_TICK_CEILING")

    def test_overround_unwind_steps_shares_preserving_min_price_and_flags_partial_leg_unwind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex._tick_size_cache["tok_a"] = 0.01
            ex._tick_size_cache["tok_b"] = 0.001
            # 10.35 * 0.505 = 5.22675 (5 decimals) -> steps down to 10.3 (10.3 * 0.505 = 5.2015 exact 4 decimals)
            res_dry = ex.execute_atomic_box_overround_unwind(
                box_id="OVR_STEP_1",
                leg_a_token_id="tok_a",
                leg_a_min_price=0.51,
                leg_b_token_id="tok_b",
                leg_b_min_price=0.505,
                shares=10.35,
            )
            self.assertTrue(res_dry["success"])
            self.assertAlmostEqual(res_dry["shares"], 10.3, places=4)
            self.assertAlmostEqual(res_dry["leg_a"]["avg_px"], 0.51, places=4)
            self.assertAlmostEqual(res_dry["leg_b"]["avg_px"], 0.505, places=4)

            # Live partial mismatch: Leg A fills 5.0 / 10.0, Leg B fills 10.0 / 10.0 -> partial_leg_unwind=True, success=False
            ex_live = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_live.jsonl"))
            ex_live.dry_run = False
            ex_live.is_authenticated = True
            ex_live.signature_type = 1
            ex_live._tick_size_cache["tok_a"] = 0.01
            ex_live._tick_size_cache["tok_b"] = 0.01
            ex_live.get_unreserved_conditional_balance = lambda _t: 25.0
            ex_live.get_token_neg_risk = lambda _t, nr=None: bool(nr)
            ex_live._can_use_hot_async_bridge = lambda: False

            class _FakeClient:
                _mock_children = {"post_orders"}

                def create_order(self, order_args, options=None):
                    return {"signed": order_args.token_id, "px": order_args.price, "sz": order_args.size}

                def post_orders(self, args_list, **_kw):
                    return [
                        {"orderID": "OA_1", "status": "MATCHED", "makingAmount": "5.0", "takingAmount": "2.60"},
                        {"orderID": "OB_1", "status": "MATCHED", "makingAmount": "10.0", "takingAmount": "5.20"},
                    ]

            ex_live.client = _FakeClient()
            res_live = ex_live.execute_atomic_box_overround_unwind(
                box_id="OVR_PART_1",
                leg_a_token_id="tok_a",
                leg_a_min_price=0.52,
                leg_b_token_id="tok_b",
                leg_b_min_price=0.52,
                shares=10.0,
            )
            self.assertFalse(res_live["success"])
            self.assertTrue(res_live["partial_leg_unwind"])
            self.assertFalse(res_live["leg_a"]["filled"])
            self.assertTrue(res_live["leg_a"]["partial_fill"])
            self.assertTrue(res_live["leg_b"]["filled"])

    def test_execute_unwind_order_strict_fok_ceiling_and_lot_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_uw.jsonl"))
            ex.dry_run = False
            ex.is_authenticated = True
            ex.signature_type = 1
            ex.get_unreserved_conditional_balance = lambda _t: 50.0
            ex.get_token_neg_risk = lambda _t, nr=None: False
            ex._can_use_hot_async_bridge = lambda: False

            class _FakeClient:
                _mock_children = {}

                def create_order(self, order_args, options=None):
                    return {"px": order_args.price, "sz": order_args.size}

                def post_order(self, signed, orderType=None, **_kw):
                    return {
                        "orderID": "OUW_1",
                        "status": "MATCHED",
                        "makingAmount": str(signed["sz"]),
                        "takingAmount": str(round(signed["sz"] * signed["px"], 4)),
                    }

            ex.client = _FakeClient()
            ex._tick_size_cache["tok_c"] = 0.01
            r_ceil = ex.execute_unwind_order("tok_c", size=10.0, side="SELL", min_price=0.995, strict_fok=True)
            self.assertFalse(r_ceil["success"])
            self.assertIn("STRICT_FOK_MIN_PRICE_EXCEEDS_TICK_CEILING", r_ceil["error"])

            ex._tick_size_cache["tok_f"] = 0.001
            r_lot = ex.execute_unwind_order("tok_f", size=5.37, side="SELL", min_price=0.999, strict_fok=True)
            self.assertFalse(r_lot["success"])
            self.assertIn("STRICT_FOK_4DEC_LOT_MISMATCH", r_lot["error"])

            r_ok = ex.execute_unwind_order("tok_f", size=19.65, side="SELL", min_price=0.999, strict_fok=True)
            self.assertTrue(r_ok["success"], r_ok)
            self.assertAlmostEqual(r_ok["matched_size"], 19.6, places=4)

    def test_clob_400_tick_pinning_honored_by_update_ws_tick_size_respect_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_t400.jsonl"))
            ex._evict_tick_size_if_tick_err(
                "tok_400",
                "invalid price: price breaks minimum tick size rules. minimum tick size: 0.01",
            )
            c400 = ex._clob_400_tick_until
            self.assertIn("tok_400", c400)
            self.assertAlmostEqual(c400["tok_400"][0], 0.01, places=6)
            self.assertGreater(c400["tok_400"][1] - time.monotonic(), 800.0)

            res_locked = ex.update_ws_tick_size("tok_400", "0.001", respect_clob_400=True)
            self.assertAlmostEqual(res_locked, 0.01, places=6)
            self.assertAlmostEqual(ex.get_token_tick_size("tok_400", price_hint=0.991), 0.01, places=6)

            res_unlocked = ex.update_ws_tick_size("tok_400", "0.001", respect_clob_400=False)
            self.assertAlmostEqual(res_unlocked, 0.001, places=6)
            self.assertAlmostEqual(ex.get_token_tick_size("tok_400", price_hint=0.991), 0.001, places=6)


class TestMachineGunAndProtocolV2Fixes(unittest.TestCase):
    def test_attempt_onchain_split_position_sig_type_3_requires_builder_creds_and_polls_erc1155(self) -> None:
        cid = "0x" + "ab" * 32
        ex_no_builder = SimpleNamespace(
            dry_run=False,
            signature_type=3,
            funder_address="0x" + "11" * 20,
            private_key="0x" + "22" * 32,
        )
        with mock.patch.dict("os.environ", {"POLY_BUILDER_API_KEY": "", "BUILDER_API_KEY": ""}, clear=False):
            r_miss = mgun_mod.attempt_onchain_split_position(
                ex_no_builder, cid, 10.0, up_token_id="u1", down_token_id="d1"
            )
        self.assertFalse(r_miss["success"])
        self.assertEqual(r_miss["error"], "MISSING_BUILDER_CREDENTIALS_FOR_SPLIT")

        inv_calls = []
        bal_seq = iter([0.0, 0.0, 0.0, 0.0, 10.0, 10.0])

        class _FakeFn:
            def __init__(self, val):
                self._val = val

            def call(self):
                return self._val

        class _FakeContract:
            class functions:
                @staticmethod
                def balanceOf(_addr):
                    return _FakeFn(20_000_000)

                @staticmethod
                def allowance(_owner, _spender):
                    return _FakeFn(20_000_000)

        class _FakeEth:
            class account:
                @staticmethod
                def from_key(_pk):
                    return SimpleNamespace(address="0x" + "33" * 20)

            @staticmethod
            def contract(address=None, abi=None):
                return _FakeContract()

            @staticmethod
            def wait_for_transaction_receipt(tx_h, **_kw):
                return {"status": 1, "transactionHash": tx_h}

        class _FakeWeb3:
            eth = _FakeEth()

            @staticmethod
            def to_checksum_address(addr):
                return addr

        ex_ok = SimpleNamespace(
            dry_run=False,
            signature_type=3,
            funder_address="0x" + "11" * 20,
            private_key="0x" + "22" * 32,
            _cond_bal_sync_ts={"tok_u": 100.0, "tok_d": 100.0, "other": 50.0},
            client=None,
            invalidate_collateral_cache=lambda: inv_calls.append(True),
            get_onchain_erc1155_balance=lambda _tid: next(bal_seq, 10.0),
            _dispatch_funder_calls=lambda *a, **kw: "0xsplit_tx_ok",
        )
        fake_web3_mod = SimpleNamespace(Web3=_FakeWeb3)
        with (
            mock.patch.dict("os.environ", {"POLY_BUILDER_API_KEY": "bk_test"}, clear=False),
            mock.patch.dict(sys.modules, {"web3": fake_web3_mod}),
            mock.patch.object(mgun_mod, "get_fast_polygon_web3", return_value=_FakeWeb3()),
            mock.patch.object(mgun_mod.time, "sleep", return_value=None),
        ):
            r_ok = mgun_mod.attempt_onchain_split_position(
                ex_ok, cid, 10.0, neg_risk=False, up_token_id="tok_u", down_token_id="tok_d"
            )
        self.assertTrue(r_ok["success"], r_ok)
        self.assertTrue(inv_calls)
        self.assertNotIn("tok_u", ex_ok._cond_bal_sync_ts)
        self.assertNotIn("tok_d", ex_ok._cond_bal_sync_ts)
        self.assertIn("other", ex_ok._cond_bal_sync_ts)

    def test_cap_bond1_maker_for_gatling_reserve_adaptive_when_s2_disabled(self) -> None:
        harv = SimpleNamespace(
            dry_run=True,
            enforce_gatling_fast_gun_reserve=True,
            active_positions={},
        )
        # On >$120 NAV, disabling S2 unlocks adaptive paused floor ($13.50) vs full 28% ($35.00) reserve
        b_dis = rp2_mod.cap_bond1_maker_for_gatling_reserve(
            harv,
            budget=120.0,
            collat_f=125.0,
            sll_used_u=0.0,
            rb_cfg={"gatling_enabled": True, "enable_s2_twap_lock_live": False},
        )
        self.assertAlmostEqual(b_dis, 111.5, places=2)

        b_ena = rp2_mod.cap_bond1_maker_for_gatling_reserve(
            harv,
            budget=120.0,
            collat_f=125.0,
            sll_used_u=0.0,
            rb_cfg={"gatling_enabled": True, "enable_s2_twap_lock_live": True},
        )
        self.assertAlmostEqual(b_ena, 90.0, places=2)
        self.assertGreater(b_dis, b_ena)

    def test_eval_sll_fresh_book_and_peg_honors_coarse_01_pinned(self) -> None:
        bk_win = {
            "bids": [{"price": "0.98", "size": "100"}, {"price": "0.975", "size": "100"}],
            "asks": [{"price": "0.996", "size": "100"}],
        }
        bk_opp = {"bids": [{"price": "0.005", "size": "100"}], "asks": [{"price": "0.01", "size": "100"}]}
        veto_u, _cd_u, peg_u, _sh_u, tk_u = rp2_mod.eval_sll_fresh_book_and_peg(
            bk_win,
            bk_opp,
            {"leg_a_tick_size": 0.01, "leg_a_fee_rate": 0.0, "leg_a_fee_exponent": 1.0, "p_model": 0.999, "min_maker_edge": 0.004},
            anc_bid_px=0.98,
            min_rb=0.90,
            max_rb=0.995,
            max_opp=0.02,
            budget=20.0,
            tk_wf=0.01,
            real_clob_sll=True,
            enforce_b1_v53=True,
            is_mlk1=False,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=500.0,
            coarse_01_pinned=False,
        )
        self.assertIsNone(veto_u)
        self.assertAlmostEqual(tk_u, 0.001, places=6)
        self.assertAlmostEqual(peg_u, 0.981, places=6)

        veto, _cd, peg_px, _sh, tk = rp2_mod.eval_sll_fresh_book_and_peg(
            bk_win,
            bk_opp,
            {"leg_a_tick_size": 0.01, "leg_a_fee_rate": 0.0, "leg_a_fee_exponent": 1.0, "p_model": 0.999, "min_maker_edge": 0.004},
            anc_bid_px=0.98,
            min_rb=0.90,
            max_rb=0.995,
            max_opp=0.02,
            budget=20.0,
            tk_wf=0.01,
            real_clob_sll=True,
            enforce_b1_v53=True,
            is_mlk1=False,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=500.0,
            coarse_01_pinned=True,
        )
        self.assertIsNone(veto)
        self.assertAlmostEqual(tk, 0.01, places=6)
        self.assertAlmostEqual(peg_px, 0.98, places=6)

    def test_single_leg_lock_blocks_subcent_when_coarse_01_rounded_lacks_asks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_sll.jsonl"))
            ex.auth_mode = "LIVE"
            # Live-like client WITHOUT _mock_children so use_mock_lock_tk=False is exercised!
            ex.client = SimpleNamespace(get_tick_size=lambda _t: "0.01")
            ex._tick_size_cache["1" * 24] = 0.01
            ex.get_token_tick_size = lambda _t, price_hint=None: 0.01
            ex.get_collateral_balance = lambda: 100.0
            ex.get_market_books_batch = lambda toks: {
                "1" * 24: {
                    "minimum_tick_size": "0.01",
                    "bids": [{"price": "0.98", "size": "50"}],
                    "asks": [{"price": "0.994", "size": "50"}],
                },
                "2" * 24: {"bids": [{"price": "0.005", "size": "50"}], "asks": [{"price": "0.01", "size": "50"}]},
            }
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.state_file = Path(tmp) / "state.json"
            harv.dry_run = False
            harv.executor = ex
            harv.live_bankroll = 100.0
            harv._last_known_collateral = 100.0
            harv._wallet_token_balance = lambda _t: (0.0, 0.0)
            now_ts = time.time()
            cand = {
                "box_id": "SLL_COARSE_BLK",
                "sleeve_source": "BOND1_TAIL_END_CARRY",
                "asset": "BTC",
                "leg_a_token_id": "1" * 24,
                "leg_a_opp_token_id": "2" * 24,
                "leg_a_market_id": "880001",
                "leg_a_condition_id": "0x" + "55" * 32,
                "leg_a_side": "YES",
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "max_box_cost_net": 0.995,
                "max_opp_bid": 0.02,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 1800.0,
                "hold_to_maturity": False,
            }
            out = rp2_mod._hv__finish_single_leg_lock(
                harv, cand, "BOND1_TAIL_END_CARRY", "1" * 24, "880001", "dk_sll", {}, now_ts, {}
            )
            self.assertFalse(out["executed"])
            self.assertEqual(out["reason"], "FRESH_BOOK_WALK_REJECT:COARSE_TICK_SUBCENT_BLOCKED")

    def test_lp2a_resolved_non_disputed_redeems_while_d001_kmia_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_lp2a.jsonl"))
            canceled = []
            redeemed = []
            ex.cancel_order = lambda oid, token_id=None: canceled.append(oid) or {"is_canceled": True, "matched": 0.0}
            ex.attempt_onchain_redemption = lambda cid, neg_risk=False: redeemed.append((cid, neg_risk)) or "0xred_ok"
            ex.get_order_fill_summary = lambda oid, _t=None: (
                {"matched_size": 10.0, "gross_cash": 5.10, "fee_usd": 0.0, "status": "MATCHED"}
                if oid == "OID_YES_WIN"
                else {"matched_size": 0.0, "gross_cash": 0.0, "status": "LIVE"}
            )
            ex.get_market_resolution_status = lambda cid: {"winning_outcome": "NO"}

            harv = SimpleNamespace(
                dry_run=False,
                executor=ex,
                live_bankroll=100.0,
                _last_known_collateral=100.0,
                _v8_lp_2a_candidates_path=str(Path(tmp) / "no_cands.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
                closed_positions=[],
                closed_trades=[],
                active_positions={
                    "LP2A_RES_1": {
                        "trade_id": "LP2A_RES_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "990001",
                        "condition_id": "0x" + "66" * 32,
                        "yes_token_id": "9900011",
                        "no_token_id": "9900012",
                        "ask_yes_order_id": "OID_YES_WIN",
                        "ask_no_order_id": "OID_NO_OPEN",
                        "ask_yes_px": 0.51,
                        "ask_no_px": 0.51,
                        "entry_shares": 10.0,
                        "entry_cost_usd": 10.0,
                        "notional_usd": 10.0,
                        "umaResolutionStatus": "resolved",
                        "closed": True,
                    },
                    "LP2A_KMIA_D001": {
                        "trade_id": "LP2A_KMIA_D001",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "6707503",
                        "condition_id": "0x" + "77" * 32,
                        "yes_token_id": "67075031",
                        "no_token_id": "67075032",
                        "ask_yes_order_id": "OID_K_Y",
                        "ask_no_order_id": "OID_K_N",
                        "entry_shares": 10.0,
                        "entry_cost_usd": 10.0,
                        "notional_usd": 10.0,
                        "umaResolutionStatus": "disputed",
                        "closed": True,
                    },
                },
            )
            out = rp2_mod.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=time.time())
            self.assertEqual(len(out["closed"]), 1)
            self.assertEqual(out["closed"][0]["trade_id"], "LP2A_RES_1")
            self.assertEqual(out["closed"][0]["close_reason"], "LP_2A_RESOLVED_REDEEMED")
            self.assertAlmostEqual(out["closed"][0]["payout_usd"], 15.10, places=4)
            self.assertEqual(canceled, ["OID_YES_WIN", "OID_NO_OPEN"])
            self.assertEqual(redeemed, [("0x" + "66" * 32, False)])
            self.assertIn("LP2A_KMIA_D001", harv.active_positions)

    def test_lp2b_uses_cand_meta_cache_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cand_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "candidates": [
                            {
                                "market_id": "770001",
                                "daily_pool_usd": 250.0,
                                "rewards_min_size": 5.0,
                                "rewards_max_spread_cents": 3.0,
                                "holding_rewards_enabled": True,
                                "opp_token_id": "7700012",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            posted = []
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_lp2b.jsonl"))
            ex.post_maker_exit_order = lambda *a, **kw: posted.append((a, kw)) or {"success": True, "orderID": "OID_2B"}
            now_ts = time.time()
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                _v8_lp_2a_candidates_path=str(cand_p),
                _riskless_boxes_cfg={"enable_v8_lp_2b_post_clinch_tail_lock": True},
                active_positions={
                    "LOCK_2B_1": {
                        "trade_id": "LOCK_2B_1",
                        "market_id": "770001",
                        "condition_id": "0x" + "88" * 32,
                        "token_id": "7700011",
                        "target_token": "YES",
                        "status": "POSITION_CONFIRMED",
                        "v8_post_clinch_locked": True,
                        "remaining_shares": 10.0,
                        "cost_per_share": 0.992,
                        "_latest_book": {
                            "_ws_ts": now_ts - 0.1,
                            "bids": [{"price": "0.988", "size": "50"}],
                            "asks": [{"price": "0.999", "size": "50"}],
                        },
                        "_latest_opp_book": {
                            "_ws_ts": now_ts - 0.1,
                            "bids": [{"price": "0.001", "size": "50"}],
                            "asks": [{"price": "0.012", "size": "50"}],
                        },
                    }
                },
            )
            res = rp2_mod.manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts)
            self.assertTrue(res["enabled"])
            self.assertTrue(hasattr(harv, "_lp2b_cand_meta_cache"))
            self.assertIn("770001", harv._lp2b_cand_meta_cache[2])
            self.assertEqual(res["posted_count"], 1)
            self.assertEqual(len(posted), 1)
            px_posted = posted[0][1]["price"] if "price" in posted[0][1] else posted[0][0][1]
            self.assertAlmostEqual(px_posted, 0.999, places=4)

    def test_alpha124_helpers_wprune_gate_v6_guard_and_runtime_health(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cand_file = Path(tmp) / "d1_cands.jsonl"
            notif_calls = []
            daemon = SimpleNamespace(
                _last_wprune_ws_reg_ts={f"m_{i}": float(i) for i in range(1100)},
                _last_d1_live_emit_ts={f"d_{i}": float(i) for i in range(600)},
                _evict_stale_caches=lambda **_kw: notif_calls.append("evict"),
                emit_live_two_leg_box_candidate=lambda **kw: notif_calls.append(("emit_2l", kw)) or True,
            )

            with mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(True, {})):
                st_h = rp2_mod.maintain_alpha124_runtime_health(daemon, now_ts=2000.0)
            self.assertTrue(st_h["reloaded"])
            self.assertTrue(st_h["trimmed"])
            self.assertEqual(len(daemon._last_wprune_ws_reg_ts), 512)
            self.assertEqual(len(daemon._last_d1_live_emit_ts), 256)
            self.assertIn("evict", notif_calls)

            snap_dis = {"riskless_boxes": {"enable_wprune1_weather_maker_live": False}}
            with (
                mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, snap_dis)),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_dis),
                mock.patch.object(rp2_mod, "_write_and_notify_live_cand", return_value=True) as w_dis_mock,
            ):
                self.assertFalse(
                    rp2_mod.emit_wprune_clinch_watch_if_allowed(
                        daemon, {"box_id": "W1", "leg_a_market_id": "12345"}, cand_file, cand_file
                    )
                )
                self.assertTrue(
                    rp2_mod.emit_wprune_clinch_watch_if_allowed(
                        daemon,
                        {"box_id": "CW1", "box_type": "CLINCH_WATCHLIST_REG", "leg_a_market_id": "12345"},
                        cand_file,
                        cand_file,
                    )
                )
                self.assertEqual(w_dis_mock.call_count, 1)

            snap_paused = {
                "riskless_boxes": {
                    "enable_wprune1_weather_maker_live": True,
                    "paused_riskless_sleeves": ["W_PRUNE1_DEAD_NO_BOND"],
                }
            }
            with (
                mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, snap_paused)),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_paused),
            ):
                self.assertFalse(
                    rp2_mod.emit_wprune_clinch_watch_if_allowed(
                        daemon, {"box_id": "W1P", "leg_a_market_id": "12345"}, cand_file, cand_file, uma_status="active"
                    )
                )

            snap_ena = {"riskless_boxes": {"enable_wprune1_weather_maker_live": True, "paused_riskless_sleeves": []}}
            with (
                mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, snap_ena)),
                mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_ena),
                mock.patch.object(rp2_mod, "_write_and_notify_live_cand", return_value=True) as w_mock,
            ):
                self.assertFalse(
                    rp2_mod.emit_wprune_clinch_watch_if_allowed(
                        daemon, {"box_id": "K1", "leg_a_market_id": "6707503"}, cand_file, cand_file, uma_status="disputed"
                    )
                )
                self.assertTrue(
                    rp2_mod.emit_wprune_clinch_watch_if_allowed(
                        daemon, {"box_id": "W_OK", "leg_a_market_id": "912345"}, cand_file, cand_file, uma_status="active"
                    )
                )
                self.assertEqual(w_mock.call_count, 1)

            ok_miss_cid = rp2_mod.guard_and_emit_v6_two_leg_box(
                daemon,
                sleeve_source="YIELD_STACKED_CARRY_BOX",
                box_type="DOMINANCE",
                asset="BTC",
                dedupe_key="DK1",
                leg_a={"token_id": "a", "opp_token_id": "oa", "condition_id": ""},
                leg_b={"token_id": "b", "opp_token_id": "ob", "condition_id": "0x2"},
                bk_a={"asks": [{"price": "0.48", "size": "10"}]},
                bk_b={"asks": [{"price": "0.48", "size": "10"}]},
                close_ts=3000.0,
                now_ts=2000.0,
                same_m=False,
            )
            self.assertFalse(ok_miss_cid)
            ok_wide = rp2_mod.guard_and_emit_v6_two_leg_box(
                daemon,
                sleeve_source="YIELD_STACKED_CARRY_BOX",
                box_type="DOMINANCE",
                asset="BTC",
                dedupe_key="DK2",
                leg_a={"token_id": "a", "opp_token_id": "oa", "condition_id": "0x1"},
                leg_b={"token_id": "b", "opp_token_id": "ob", "condition_id": "0x2"},
                bk_a={"asks": [{"price": "0.50", "size": "10"}]},
                bk_b={"asks": [{"price": "0.50", "size": "10"}]},
                close_ts=3000.0,
                now_ts=2000.0,
                same_m=False,
            )
            self.assertFalse(ok_wide)
            ok_good = rp2_mod.guard_and_emit_v6_two_leg_box(
                daemon,
                sleeve_source="YIELD_STACKED_CARRY_BOX",
                box_type="DOMINANCE",
                asset="BTC",
                dedupe_key="DK3",
                leg_a={"token_id": "a", "opp_token_id": "oa", "condition_id": "0x1"},
                leg_b={"token_id": "b", "opp_token_id": "ob", "condition_id": "0x2"},
                bk_a={"asks": [{"price": "0.48", "size": "10"}]},
                bk_b={"asks": [{"price": "0.49", "size": "10"}]},
                close_ts=3000.0,
                now_ts=2000.0,
                same_m=False,
            )
            self.assertTrue(ok_good)
            em_kw = [x[1] for x in notif_calls if isinstance(x, tuple) and x[0] == "emit_2l"][0]
            self.assertAlmostEqual(em_kw["max_box_cost_override"], 0.990, places=6)

    def test_alpha124_memory_stage_flush_uma_cap_trim_cadence_and_fadvise(self) -> None:
        import inspect
        import os as _os
        from src.polymarket_research import alpha_124_shadow_daemon as a124_mod

        # 1. `run_forever` must NOT clobber `_last_rss_malloc_trim_ts` before calling `maintain_alpha124_runtime_health`
        rf_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.run_forever)
        self.assertIn("maintain_alpha124_runtime_health(self, t0)", rf_src)
        self.assertNotIn('self.__dict__["_last_rss_malloc_trim_ts"] = t0', rf_src)

        # 2. `cap_and_slim_uma_proposed_markets` bounds <= 600 (retaining hot/high-vol) & strips bloat
        uma_map = {}
        for idx in range(700):
            is_hot = idx >= 690
            uma_map[f"m_{idx}"] = {
                "id": f"m_{idx}",
                "question": f"Q{idx}",
                "bestBid": 0.96 if is_hot else 0.50,
                "bestAsk": 0.98 if is_hot else 0.52,
                "volume24hr": float(idx),
                "description": "D" * 1200,
                "tags": [{"slug": "x"}],
                "clobRewards": [{"id": "r"}],
                "imageOptimized": "https://img.invalid/x.png",
                "resolutionSource": "https://src.invalid",
            }
        evicted = rp2_mod.cap_and_slim_uma_proposed_markets(uma_map, max_items=600)
        self.assertEqual(evicted, 100)
        self.assertEqual(len(uma_map), 600)
        self.assertIn("m_699", uma_map)
        self.assertNotIn("m_0", uma_map)
        self.assertEqual(len(uma_map["m_699"]["description"]), 600)
        for bk in ("tags", "clobRewards", "imageOptimized", "resolutionSource"):
            self.assertNotIn(bk, uma_map["m_699"])

        # 3. `maintain_alpha124_runtime_health` triggers at >= 90s and caps uma_proposed_markets
        d_mock = SimpleNamespace(
            _last_rss_malloc_trim_ts=1000.0,
            uma_proposed_markets={f"u_{i}": {"id": f"u_{i}", "volume24hr": float(i), "tags": [1]} for i in range(650)},
            _evict_stale_caches=lambda **_kw: None,
        )
        with mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, {})):
            st_early = rp2_mod.maintain_alpha124_runtime_health(d_mock, now_ts=1085.0)
            self.assertFalse(st_early["trimmed"])
            st_due = rp2_mod.maintain_alpha124_runtime_health(d_mock, now_ts=1095.0)
            self.assertTrue(st_due["trimmed"])
            self.assertEqual(len(d_mock.uma_proposed_markets), 600)

        # 4. `flush_alpha124_discovery_stage` + `finalize_alpha124_zerofee_acc` extracts & clears list
        now_f = 1_800_000_000.0
        end_iso = "2028-01-01T00:00:00Z"
        ev_batch = [
            {
                "id": f"ev_{i}",
                "slug": f"zf-slug-{i}",
                "title": f"ZF {i}",
                "closed": False,
                "endDate": end_iso,
                "volume24hr": float(100 + i),
                "markets": [
                    {
                        "id": f"mk_{i}",
                        "conditionId": f"0x{i:064x}",
                        "question": f"Market {i}?",
                        "clobTokenIds": f'["{i*2+1}", "{i*2+2}"]',
                        "outcomes": '["Yes", "No"]',
                        "outcomePrices": '["0.50", "0.50"]',
                        "endDate": end_iso,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "feeType": "zero_fees",
                    }
                ],
            }
            for i in range(1, 6)
        ]
        zf_acc = {}
        d_real = a124_mod.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
        n_fl = rp2_mod.flush_alpha124_discovery_stage(d_real, ev_batch, now_f, zf_acc=zf_acc, max_markets=450)
        self.assertEqual(n_fl, 5)
        self.assertEqual(ev_batch, [])
        fin = rp2_mod.finalize_alpha124_zerofee_acc(zf_acc, now_f, max_markets=450)
        self.assertEqual(len(fin), 5)
        self.assertEqual(fin[0]["market_id"], "mk_5")

        # 5. `_hydrate_state` calls `posix_fadvise(..., POSIX_FADV_DONTNEED)` after reading ledger
        with tempfile.TemporaryDirectory() as tmp:
            st_p = Path(tmp) / "state.json"
            ld_p = Path(tmp) / "ledger.jsonl"
            ld_p.write_text('{"event":"SHADOW_MAKER_CANCEL","order_id":"o1"}\n', encoding="utf-8")
            orig_st, orig_ld = a124_mod.STATE_FILE, a124_mod.LEDGER_FILE
            fadv_calls = []
            try:
                a124_mod.STATE_FILE = st_p
                a124_mod.LEDGER_FILE = ld_p
                with (
                    mock.patch.object(_os, "posix_fadvise", lambda fd, off, ln, adv: fadv_calls.append((fd, off, ln, adv)), create=True),
                    mock.patch.object(_os, "POSIX_FADV_DONTNEED", 4, create=True),
                ):
                    a124_mod.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
                self.assertEqual(len(fadv_calls), 1)
                self.assertEqual(fadv_calls[0][1:], (0, 0, 4))
            finally:
                a124_mod.STATE_FILE = orig_st
                a124_mod.LEDGER_FILE = orig_ld


class TestHarvesterSynthRouterAndMeta(unittest.IsolatedAsyncioTestCase):
    def _build_live_like_harvester(self, tmp: str):
        ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_hv.jsonl"))
        ex.auth_mode = "LIVE"
        ex.client = SimpleNamespace(_mock_children=None)
        ex.get_collateral_balance = lambda: 263.70
        ex._resolve_live_synth_router_enabled = lambda _=None: True
        ex._has_pre_split_complete_set_inventory = lambda *_a: True
        harv = PolymarketLiveHarvester(dry_run=True)
        harv.state_file = Path(tmp) / "hv_state.json"
        harv.dry_run = False
        harv.executor = ex
        harv.live_bankroll = 263.70
        harv._last_known_collateral = 263.70
        harv._startup_reconciled = True
        harv._wallet_token_balance = lambda _t: (0.0, 0.0)
        harv.save_state = lambda: None
        return harv, ex

    async def test_d1_step3_rescues_fresh_book_walk_reject_via_synth_split_router(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = self._build_live_like_harvester(tmp)
            tok_a, opp_a = "1" * 24, "2" * 24
            tok_b, opp_b = "3" * 24, "4" * 24
            now_ts = time.time()
            # Valid no-arb binary books (0.55 + 0.46 = 1.010 <= 1.015), but tok_a only has 2sh at 0.55 then 100sh at 0.65
            # Direct 5+ sh walk hits ~1.04 > 0.985 cap -> rejects, while opp_a bid 0.46 gives synth_a=0.54 + 0.43=0.97!
            books = {
                tok_a: {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.55", "size": "2"}, {"price": "0.65", "size": "100"}]},
                opp_a: {"bids": [{"price": "0.46", "size": "100"}], "asks": [{"price": "0.49", "size": "100"}]},
                tok_b: {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.43", "size": "100"}]},
                opp_b: {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.58", "size": "100"}]},
            }
            ex.get_market_book = lambda tid: dict(books[tid])
            ex.get_market_books_batch = lambda toks: {t: dict(books[t]) for t in toks}
            synth_calls = []
            direct_calls = []
            ex.execute_v8_binary_synth_acquisition = lambda **kw: (
                synth_calls.append(kw)
                or {
                    "executed_synth": True,
                    "shares": kw["shares"],
                    "effective_unit_cost": 0.54,
                    "notional_usd": round(kw["shares"] * 0.54, 4),
                    "sell_order_id": "OID_SYN_A",
                }
            )
            ex.execute_snipe_order = lambda **kw: (
                direct_calls.append(kw)
                or SimpleNamespace(
                    success=True,
                    size=float(kw["min_order_shares"]),
                    price=0.43,
                    notional_usd=round(float(kw["min_order_shares"]) * 0.43, 4),
                    order_id="OID_DIR_B",
                )
            )
            cand = {
                "box_id": "SYNTH_RESCUE_1",
                "dedupe_key": "dk_rescue_1",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "box_type": "DOMINANCE",
                "asset": "BTC",
                "corridor_bps": 10.0,
                "leg_a_strike": 88000.0,
                "leg_b_strike": 90000.0,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 300.0,
                "max_box_cost_net": 0.985,
                "box_cost_net": 0.97,
                "shares": 10.0,
                "leg_a_token_id": tok_a,
                "leg_a_opp_token_id": opp_a,
                "leg_a_market_id": "910001",
                "leg_a_condition_id": "0x" + "11" * 32,
                "leg_a_side": "UP",
                "leg_a_label": "UP_A",
                "leg_a_limit_price": 0.54,
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "leg_a_neg_risk": False,
                "leg_b_token_id": tok_b,
                "leg_b_opp_token_id": opp_b,
                "leg_b_market_id": "910002",
                "leg_b_condition_id": "0x" + "22" * 32,
                "leg_b_side": "DOWN",
                "leg_b_label": "DOWN_B",
                "leg_b_limit_price": 0.43,
                "leg_b_fee_rate": 0.0,
                "leg_b_fee_exponent": 1.0,
                "leg_b_neg_risk": False,
            }
            grad_map = ({"D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0}}, {}, None)
            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", return_value=grad_map):
                res = await harv.maybe_execute_graduated_d1_box_async(cand)
            self.assertTrue(res["executed"], res)
            self.assertTrue(res["result"].get("synth_router_upgraded"))
            self.assertEqual(len(synth_calls), 1)
            self.assertEqual(len(direct_calls), 1)

    async def test_d1_step3_direct_upgrade_clean_fallback_to_atomic_box(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = self._build_live_like_harvester(tmp)
            tok_a, opp_a = "1" * 24, "2" * 24
            tok_b, opp_b = "3" * 24, "4" * 24
            now_ts = time.time()
            # Direct asks: 2sh@0.53 + 8sh@0.55 => 0.546 + 0.43 = 0.976 (direct fills!),
            # while opp_a bid = 0.48 => synth_a = 0.52 (260 bps savings >= 12 bps) & 0.53 + 0.48 = 1.010 <= 1.015!
            books = {
                tok_a: {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.53", "size": "2"}, {"price": "0.55", "size": "100"}]},
                opp_a: {"bids": [{"price": "0.48", "size": "100"}], "asks": [{"price": "0.50", "size": "100"}]},
                tok_b: {"bids": [{"price": "0.41", "size": "100"}], "asks": [{"price": "0.43", "size": "100"}]},
                opp_b: {"bids": [{"price": "0.52", "size": "100"}], "asks": [{"price": "0.58", "size": "100"}]},
            }
            ex.get_market_book = lambda tid: dict(books[tid])
            ex.get_market_books_batch = lambda toks: {t: dict(books[t]) for t in toks}
            ex.execute_v8_binary_synth_acquisition = lambda **_kw: {
                "executed_synth": False,
                "route_decision": "NO_OPP_BID_EDGE",
                "must_abort_direct_fallback": False,
            }
            atomic_calls = []
            ex.execute_atomic_dominance_box = lambda **kw: (
                atomic_calls.append(kw)
                or {
                    "success": True,
                    "shares": kw["shares"],
                    "leg_1": {"token_id": tok_a, "label": "UP_A", "price": 0.55, "matched_shares": kw["shares"], "raw": {"makingAmount": kw["shares"] * 0.55}},
                    "leg_2": {"token_id": tok_b, "label": "DOWN_B", "price": 0.43, "matched_shares": kw["shares"], "raw": {"makingAmount": kw["shares"] * 0.43}},
                }
            )
            cand = {
                "box_id": "SYNTH_FB_1",
                "dedupe_key": "dk_fb_1",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "box_type": "DOMINANCE",
                "asset": "BTC",
                "corridor_bps": 10.0,
                "leg_a_strike": 88000.0,
                "leg_b_strike": 90000.0,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 300.0,
                "max_box_cost_net": 0.985,
                "box_cost_net": 0.976,
                "shares": 10.0,
                "leg_a_token_id": tok_a,
                "leg_a_opp_token_id": opp_a,
                "leg_a_market_id": "910003",
                "leg_a_condition_id": "0x" + "33" * 32,
                "leg_a_side": "UP",
                "leg_a_label": "UP_A",
                "leg_a_limit_price": 0.55,
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "leg_b_token_id": tok_b,
                "leg_b_opp_token_id": opp_b,
                "leg_b_market_id": "910004",
                "leg_b_condition_id": "0x" + "44" * 32,
                "leg_b_side": "DOWN",
                "leg_b_label": "DOWN_B",
                "leg_b_limit_price": 0.43,
                "leg_b_fee_rate": 0.0,
                "leg_b_fee_exponent": 1.0,
            }
            grad_map = ({"D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0}}, {}, None)
            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", return_value=grad_map):
                res = await harv.maybe_execute_graduated_d1_box_async(cand)
            self.assertTrue(res["executed"], res)
            self.assertEqual(len(atomic_calls), 1)
            self.assertFalse(atomic_calls[0]["parallel_dispatch"])

    async def test_execute_d1_box_synth_split_router_unwinds_on_second_leg_abort(self) -> None:
        uw_calls = []
        ex = SimpleNamespace(
            execute_v8_binary_synth_acquisition=lambda **kw: {
                "executed_synth": True,
                "shares": 10.0,
                "effective_unit_cost": 0.45,
                "notional_usd": 4.50,
                "sell_order_id": "OID_S1",
            },
            execute_snipe_order=lambda **_kw: SimpleNamespace(success=False, size=0.0, error="FOK_REJECT"),
            execute_unwind_order=lambda tok, size, side="SELL", min_price=0.01, **_kw: (
                uw_calls.append((tok, size, min_price))
                or {"success": True, "matched_size": size, "orderID": "OID_UW1"}
            ),
        )
        harv = SimpleNamespace(executor=ex)
        s3 = {
            "_synth_route_plan": {
                "box_id": "SYNTH_ABRT_1",
                "q_int": 10,
                "live_walk_cap": 0.985,
                "direct_fallback_ok": False,
                "uma_status": "active",
                "legs": (
                    {
                        "idx": 1, "side": "YES", "tok": "t1", "opp": "o1", "mkt": "m1", "cid": "c1",
                        "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES",
                        "route": SimpleNamespace(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.45),
                    },
                    {
                        "idx": 2, "side": "NO", "tok": "t2", "opp": "o2", "mkt": "m2", "cid": "c2",
                        "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "NO",
                        "route": SimpleNamespace(recommended_route="DIRECT_ASK", effective_unit_cost=0.48),
                    },
                ),
            }
        }
        out = rp2_mod.execute_d1_box_with_synth_split_router(harv, s3)
        self.assertFalse(out["success"])
        self.assertTrue(out["legged_out"])
        self.assertEqual(len(uw_calls), 1)
        self.assertLessEqual(uw_calls[0][2], 0.44 + 1e-9)
        self.assertEqual(out["residual_unhedged_leg"]["residual_shares"], 0.0)

        # Stage-2 fallback triggers at 0.85 * entry_px when Stage-1 fractional entry unwind gets 0 fill
        uw_calls_2 = []
        ex2 = SimpleNamespace(
            execute_v8_binary_synth_acquisition=lambda **kw: {
                "executed_synth": True,
                "shares": 10.0,
                "effective_unit_cost": 0.453,
                "notional_usd": 4.53,
                "sell_order_id": "OID_S2",
            },
            execute_snipe_order=lambda **_kw: SimpleNamespace(success=False, size=0.0, error="FOK_REJECT"),
            execute_unwind_order=lambda tok, size, side="SELL", min_price=0.01, **_kw: (
                uw_calls_2.append((tok, size, min_price))
                or (
                    {"success": False, "matched_size": 0.0}
                    if len(uw_calls_2) == 1
                    else {"success": True, "matched_size": size, "orderID": "OID_UW2"}
                )
            ),
        )
        out2 = rp2_mod.execute_d1_box_with_synth_split_router(SimpleNamespace(executor=ex2), s3)
        self.assertFalse(out2["success"])
        self.assertEqual(len(uw_calls_2), 2)
        self.assertLess(uw_calls_2[0][2], 0.453)
        self.assertAlmostEqual(uw_calls_2[1][2], 0.38, places=4)
        self.assertEqual(out2["residual_unhedged_leg"]["residual_shares"], 0.0)

    def test_evaluate_d1_box_synth_split_upgrade_enforces_true_reconciled_nav_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, ex = self._build_live_like_harvester(tmp)
            harv.live_bankroll = 47.38
            harv._last_known_collateral = 47.38
            harv._effective_sizing_equity_usd = lambda eq, _t: (float(eq), {})
            tok_a, opp_a = "1" * 24, "2" * 24
            tok_b, opp_b = "3" * 24, "4" * 24
            bk_a = {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.60", "size": "100"}]}
            bk_oa = {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.52", "size": "100"}]}
            bk_b = {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.42", "size": "100"}]}
            bk_ob = {"bids": [{"price": "0.50", "size": "100"}], "asks": [{"price": "0.58", "size": "100"}]}
            plan_info = rp2_mod.evaluate_d1_box_synth_split_upgrade(
                harv,
                s1={"tok_a": tok_a, "tok_b": tok_b, "m_a": "920001", "m_b": "920002", "fr_a": 0.0, "fr_b": 0.0, "fe_a": 1.0, "fe_b": 1.0, "lbl_a": "UP", "lbl_b": "DN", "now_ts": time.time(), "candidate_box": {"box_id": "NAV_CAP_TEST", "leg_a_condition_id": "0x" + "12" * 32, "leg_b_condition_id": "0x" + "34" * 32}},
                s2={"need_books": True, "need_sep_opp": True, "opp_a": opp_a, "opp_b": opp_b, "target_budget": 28.0, "rem_tte_s": 900.0},
                bk_a=bk_a,
                bk_b=bk_b,
                bk_oa=bk_oa,
                bk_ob=bk_ob,
                live_walk_cap=0.985,
                direct_filled=False,
            )
            self.assertIsNotNone(plan_info)
            self.assertLessEqual(plan_info["q_int"] * plan_info["plan"].routed_box_unit_cost, 47.38 * 0.25 + 1e-6)
            self.assertLess(plan_info["q_int"], 28)

    async def test_harvester_cand_populates_lp_reward_market_meta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(harv_mod, "DATA_DIR", Path(tmp)),
                mock.patch.object(harv_mod, "STATE_FILE", Path(tmp) / "live_harvester_state.json"),
            ):
                harv = PolymarketLiveHarvester(dry_run=True)
                cand_p = Path(tmp) / "d1_live_box_candidates.jsonl"
                cand_p.write_text(
                    json.dumps(
                        {
                            "box_id": "CW_LP_META",
                            "dedupe_key": "dk_meta_1",
                            "box_type": "CLINCH_WATCHLIST_REG",
                            "ts_unix": time.time(),
                            "leg_a_market_id": "771234",
                            "leg_a_token_id": "7712341",
                            "leg_a_opp_token_id": "7712342",
                            "daily_pool_usd": 120.0,
                            "rewards_min_size": 5.0,
                            "rewards_max_spread_cents": 2.5,
                            "holding_rewards_enabled": True,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                harv._d1_cand_initialized = True
                harv._last_d1_cand_offset = 0
                harv._index_clinched_ws_cand = lambda *_a, **_kw: None
                harv._record_ft_candidate_funnel = lambda *_a, **_kw: None
                loop = asyncio.get_running_loop()
                await harv._poll_d1_live_box_candidates_unlocked(time.time(), loop)
                meta = harv._lp_reward_market_meta.get("771234")
                self.assertIsNotNone(meta)
                self.assertAlmostEqual(meta["daily_pool_usd"], 120.0, places=4)
                self.assertEqual(meta["opp_token_id"], "7712342")

    async def test_prepost_sll_events_populate_title_and_direction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            harv, _ex = self._build_live_like_harvester(tmp)
            harv._disable_v7_evt_cap_cache = True
            now_ts = time.time()
            captured = {}
            cap_calls = [0]

            def _capture_cap(_harv, _cand, **_kw):
                cap_calls[0] += 1
                if cap_calls[0] == 1:
                    return (True, "OK", 50.0, "EVT_TEST")
                captured.update(getattr(_harv, "_prepost_sll_events", {}))
                return (False, "STOP_AFTER_CAPTURE", 0.0, "")

            cand = {
                "box_id": "SLL_TITLE_DIR_1",
                "dedupe_key": "dk_td_1",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "MACRO",
                "title": "Fed cuts by 25 bps",
                "leg_a_market_id": "778899",
                "leg_a_condition_id": "0x" + "11" * 32,
                "leg_a_token_id": "7788991",
                "leg_a_opp_token_id": "7788992",
                "leg_a_side": "NO",
                "leg_a_label": "NO",
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 1800.0,
                "anchor_bid_px": 0.985,
                "max_box_cost_net": 0.994,
                "p_model": 0.999,
            }
            grad_map = {
                "BOND1_UMA_RESOLUTION_CARRY": {
                    "closed": 12,
                    "win_rate_pct": 100.0,
                    "realized_pnl_t1000_usd": 5.0,
                    "legging_adjusted_pnl_t1000_usd": 5.0,
                }
            }
            with (
                mock.patch.object(
                    sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", return_value=(grad_map, {}, None)
                ),
                mock.patch.object(rp2_mod, "check_per_event_concentration_cap", side_effect=_capture_cap),
            ):
                res = await harv.maybe_execute_graduated_single_leg_maker_lock(cand)
            self.assertEqual(res.get("reason"), "STOP_AFTER_CAPTURE")
            self.assertIn("SLL_TITLE_DIR_1_SLL_INTENT", captured)
            evt_entry = captured["SLL_TITLE_DIR_1_SLL_INTENT"]
            self.assertEqual(evt_entry["title"], "Fed cuts by 25 bps")
            self.assertEqual(evt_entry["direction"], "NO")
            self.assertNotIn("SLL_TITLE_DIR_1_SLL_INTENT", getattr(harv, "_prepost_sll_events", {}))


class TestWsRecorderAndDirectionalAlphaFixes(unittest.IsolatedAsyncioTestCase):
    def test_ws_seeded_only_tokens_not_extended_to_120s_until_real_ws_event(self) -> None:
        tok = "1" * 20
        ws = PolymarketClobMarketWsTracker()
        ws.set_desired_tokens([tok])
        ws._ws_connected = True
        ws._connected_since_mono = 100.0
        ws._last_ws_rx_mono = 110.0

        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=105.0):
            self.assertTrue(ws.seed_book(tok, {"bids": [["0.49", "20"]], "asks": [["0.51", "20"]]}))
            self.assertIn(tok, ws._seeded_only_tokens)
            self.assertIsNotNone(ws.get_book(tok, max_age_sec=2.0))

        # At 110.0 (5.0s elapsed > 2.0s max_age_sec): REST-seeded token MUST expire, NOT stretch to 120s!
        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=110.0):
            self.assertIsNone(ws.get_book(tok, max_age_sec=2.0))
            self.assertTrue(ws.seed_book(tok, {"bids": [["0.48", "30"]], "asks": [["0.52", "30"]]}, max_existing_age_sec=2.0))

        # Real WS best_bid_ask removes _seeded_only_tokens marker -> gets 120s quiet extension & blocks stale REST overwrite
        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=111.0):
            ws.process_ws_payload(
                json.dumps([{"event_type": "best_bid_ask", "asset_id": tok, "best_bid": "0.50", "best_ask": "0.51"}])
            )
            self.assertNotIn(tok, ws._seeded_only_tokens)
        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=125.0):
            ws._last_ws_rx_mono = 124.0
            self.assertIsNotNone(ws.get_book(tok, max_age_sec=2.0))
            self.assertFalse(ws.seed_book(tok, {"bids": [["0.10", "5"]], "asks": [["0.90", "5"]]}, max_existing_age_sec=2.0))

    async def test_recorder_flat_lead_state_and_heartbeat_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = PolymarketDualFeed1HRecorder.__new__(PolymarketDualFeed1HRecorder)
            rec.asset = "BTC"
            rec._fast_tick_enabled = True
            rec._last_lead_state_write = time.time() - 5.0
            rec.spot_price = 90000.0
            rec.basis_bps = 1.5
            rec._last_btc_shock = {}
            rec.lead_state_file = Path(tmp) / "pm_lead_state_BTC.json"
            rec.get_delta_basis_100ms = lambda: 0.0
            rec.running = True

            rec._publish_btc_lead_state(0.0, 0.0, None, "FLAT", 0.0, force=True)
            doc = read_lead_state(rec.lead_state_file, max_age_ms=5000.0)
            self.assertIsNotNone(doc)
            self.assertEqual(doc["btc_target_token"], "FLAT")

            rec._last_lead_state_write = time.time() - 1.0
            rec.lead_state_file.unlink()

            async def _stop_after_sleep(_s):
                rec.running = False

            with mock.patch("src.polymarket_research.polymarket_terminal_recorder.asyncio.sleep", side_effect=_stop_after_sleep):
                await rec._btc_lead_heartbeat_loop()
            doc2 = read_lead_state(rec.lead_state_file, max_age_ms=5000.0)
            self.assertIsNotNone(doc2)
            self.assertEqual(doc2["btc_target_token"], "FLAT")

    def test_directional_alpha_sqlite_timeout_and_quote_cache_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_p = Path(tmp) / "research.sqlite3"
            c_rw = initialize_research_db(db_p)
            bt_rw = c_rw.execute("PRAGMA busy_timeout;").fetchone()[0]
            self.assertGreaterEqual(int(bt_rw), 15000)
            c_rw.close()

            c_ro = connect_research_db(db_p, readonly=True)
            bt_ro = c_ro.execute("PRAGMA busy_timeout;").fetchone()[0]
            self.assertGreaterEqual(int(bt_ro), 15000)
            c_ro.close()

            sh_db = Path(tmp) / "shadow_dir_alpha.sqlite3"
            sr = ForwardShadowRunner(ShadowConfig(db_path=sh_db))
            bt_sh = sr._conn.execute("PRAGMA busy_timeout;").fetchone()[0]
            sr._conn.close()
            self.assertGreaterEqual(int(bt_sh), 15000)

        adapter = ExecutionAdapter()
        for i in range(8192):
            adapter._quote_cache[("CRYPTO", i, 500, 10, 20)] = (0.49, 0.51, 0.002)
        c_rec = MarketContractRecord(
            market_id="m_q",
            condition_id="0x" + "aa" * 32,
            event_id="e_q",
            category="CRYPTO",
            subcategory="BTC",
            question="BTC > 90k",
            created_ts=1000.0,
            end_ts=2000.0,
            resolved_outcome_yes=1,
            fee_rate=0.0,
            fee_exponent=1.0,
            tick_size=0.01,
            liquidity_usd=2000.0,
        )
        tick = PriceTick(ts=1500.0, p_mid=0.523)
        adapter.estimate_half_spread_and_slippage(c_rec, tick, "YES", 10.0)
        self.assertLessEqual(len(adapter._quote_cache), 4097)

    async def test_lp1_in_play_sports_2leg_gated_while_shadow_preserved_and_pregame_emits(self) -> None:
        from datetime import datetime, timezone
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod

        now_ts = time.time()
        inplay_start_ts = now_ts - 300.0
        pregame_start_ts = now_ts + 7200.0
        inplay_iso = datetime.fromtimestamp(inplay_start_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        pregame_iso = datetime.fromtimestamp(pregame_start_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_dp = Path(tmp_d)
            with (
                mock.patch.object(a124_mod, "DATA_DIR", tmp_dp),
                mock.patch.object(a124_mod, "STATE_FILE", tmp_dp / "a124_state.json"),
                mock.patch.object(a124_mod, "OPPS_FILE", tmp_dp / "a124_opps.json"),
                mock.patch.object(a124_mod, "LIVE_ALPHA124_STATE_MIRROR_FILE", tmp_dp / "a124_mirror.json"),
            ):
                daemon = a124_mod.Alpha124ShadowDaemon(single_scan=True)
            daemon.is_sleeve_grad8_ready = lambda _sl: True  # type: ignore[method-assign]
            daemon._can_emit_zero_loss_math_live = lambda *_a, **_kw: True  # type: ignore[method-assign]

            emitted_lp1: list[dict[str, object]] = []
            shadow_lp1: list[str] = []

            async def _fake_shadow_2l(sleeve: str, dedupe_key: str, *args: object, **kwargs: object) -> None:
                shadow_lp1.append(f"{sleeve}:{dedupe_key}")

            async def _noop_novel(*_a: object, **_kw: object) -> None:
                return None

            daemon.emit_live_two_leg_box_candidate = lambda **kw: (emitted_lp1.append(kw) or True)  # type: ignore[method-assign]
            daemon.open_shadow_two_leg_box = _fake_shadow_2l  # type: ignore[method-assign]
            daemon._scan_multisport_novel_polytopes_and_corners = _noop_novel  # type: ignore[method-assign]

            em_bundle = {
                "event_id": "ev_lp1_em",
                "slug": "nfl-em-test",
                "title": "Eagles vs Cowboys",
                "start_ts": inplay_start_ts,
                "end_ts": pregame_start_ts + 14400.0,
                "legs": [
                    {
                        "market_id": "71001",
                        "condition_id": "0xcond_ml",
                        "token_id": "tok_em_ml_a",
                        "opp_token_id": "tok_em_ml_b",
                        "side": "ML_A",
                        "label": "ML[Eagles]",
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "neg_risk": False,
                        "end_ts": pregame_start_ts + 14400.0,
                        "payoff_vec": [1.0, 1.0, 0.5, 0.0, 0.5],
                        "strike": 0.0,
                    },
                    {
                        "market_id": "71002",
                        "condition_id": "0xcond_sp",
                        "token_id": "tok_em_sp_b",
                        "opp_token_id": "tok_em_sp_a",
                        "side": "SPREAD_DOG",
                        "label": "Cowboys(+6.5)",
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "neg_risk": False,
                        "end_ts": pregame_start_ts + 14400.0,
                        "payoff_vec": [0.0, 0.0, 0.5, 1.0, 0.5],
                        "strike": 6.5,
                    },
                ],
            }
            pm_ev = {
                "id": "ev_lp1_pm",
                "slug": "nfl-pm-test",
                "title": "Bills vs Dolphins",
                "startTime": inplay_iso,
                "endDate": pregame_iso,
                "closed": False,
                "archived": False,
                "negRisk": False,
                "markets": [
                    {
                        "id": "72001",
                        "conditionId": "0xpm_ml",
                        "sportsMarketType": "moneyline",
                        "question": "Bills vs Dolphins Moneyline",
                        "outcomes": json.dumps(["Bills", "Dolphins"]),
                        "clobTokenIds": json.dumps(["tok_pm_ml_a", "tok_pm_ml_b"]),
                        "feesEnabled": False,
                        "closed": False,
                        "archived": False,
                        "negRisk": False,
                    },
                    {
                        "id": "72002",
                        "conditionId": "0xpm_sp",
                        "sportsMarketType": "spreads",
                        "question": "Spread: Bills (-3.5)",
                        "line": -3.5,
                        "outcomes": json.dumps(["Bills", "Dolphins"]),
                        "clobTokenIds": json.dumps(["tok_pm_sp_a", "tok_pm_sp_b"]),
                        "feesEnabled": False,
                        "closed": False,
                        "archived": False,
                        "negRisk": False,
                    },
                ],
            }
            lp1_books = {
                "tok_em_ml_a": {"asks": [{"price": "0.58", "size": "40.0"}], "bids": [{"price": "0.56", "size": "20.0"}]},
                "tok_em_sp_b": {"asks": [{"price": "0.37", "size": "40.0"}], "bids": [{"price": "0.35", "size": "20.0"}]},
                "tok_pm_ml_a": {"asks": [{"price": "0.59", "size": "40.0"}], "bids": [{"price": "0.57", "size": "20.0"}]},
                "tok_pm_ml_b": {"asks": [{"price": "0.43", "size": "40.0"}], "bids": [{"price": "0.41", "size": "20.0"}]},
                "tok_pm_sp_a": {"asks": [{"price": "0.66", "size": "40.0"}], "bids": [{"price": "0.64", "size": "20.0"}]},
                "tok_pm_sp_b": {"asks": [{"price": "0.36", "size": "40.0"}], "bids": [{"price": "0.34", "size": "20.0"}]},
            }

            async def _fetch_lp1(toks: list[str], timeout: float = 3.5) -> dict[str, dict[str, object]]:
                return {t: lp1_books[t] for t in toks if t in lp1_books}

            daemon.fetch_books_batch = _fetch_lp1  # type: ignore[method-assign]
            daemon.lp1_nfl_em_bundles = {"ev_lp1_em": em_bundle}
            daemon.multisport_raw_events = {"ev_lp1_pm": ("NFL", pm_ev)}

            # In-play: BOTH LP1 Exact-Margin and Polish-Middle paths must block live emit while preserving shadow.
            await daemon._scan_frontier_v3_sleeves([], now_ts)
            self.assertEqual(emitted_lp1, [])
            self.assertTrue(any(s.startswith("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX:LP1_NFLEM_") for s in shadow_lp1))
            self.assertTrue(any(s.startswith("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX:LP1_MSPM_") for s in shadow_lp1))

            # Pregame: BOTH LP1 paths emit live candidates tagged with game_start_ts & in_play_sports=False.
            em_bundle["start_ts"] = pregame_start_ts
            pm_ev["startTime"] = pregame_iso
            await daemon._scan_frontier_v3_sleeves([], now_ts)
            self.assertEqual(len(emitted_lp1), 2)
            for em in emitted_lp1:
                self.assertEqual(em["sleeve_source"], "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX")
                self.assertEqual(em["box_type"], "SPORTS_CORRIDOR")
                self.assertIs(em["extra_fields"]["in_play_sports"], False)
                self.assertAlmostEqual(float(em["extra_fields"]["game_start_ts"]), pregame_start_ts, delta=2.0)

            # Verify stage_c live gate honors game_start_ts / in_play_sports metadata on LP1 candidates.
            harv_live = SimpleNamespace(
                dry_run=False,
                executor=SimpleNamespace(dry_run=False, client=object()),
                _last_known_collateral=263.71,
                active_positions={},
            )
            lp1_live_cand = {
                "box_id": "SPORTS_CORRIDOR_LIVE_NFL_TEST",
                "sleeve_source": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                "box_type": "SPORTS_CORRIDOR",
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.90,
                "leg_a_market_id": "72001",
                "leg_b_market_id": "72002",
                "leg_a_token_id": "tok_pm_ml_a",
                "leg_b_token_id": "tok_pm_sp_b",
                "game_start_ts": inplay_start_ts,
                "in_play_sports": True,
            }
            self.assertEqual(
                sc_mod.check_strict_pure_riskless_candidate_gate(harv_live, lp1_live_cand, {"strict_pure_riskless_mode": True}),
                "PURE_RISKLESS_IN_PLAY_DELAYED_SPORTS_2LEG_BLOCKED:LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
            )
            self.assertIsNone(
                sc_mod.check_strict_pure_riskless_candidate_gate(
                    harv_live,
                    {**lp1_live_cand, "game_start_ts": pregame_start_ts, "in_play_sports": False},
                    {"strict_pure_riskless_mode": True},
                )
            )


class TestAlpha124MemoryAndDiscoveryArch(unittest.IsolatedAsyncioTestCase):
    def test_alpha124_systemd_removes_pythonmalloc_and_preserves_cgroup_bounds(self) -> None:
        svc_txt = (REPO_ROOT / "systemd" / "polymarket-alpha124-shadow.service").read_text(encoding="utf-8")
        self.assertNotIn("PYTHONMALLOC=malloc", svc_txt)
        for req_line in (
            "Environment=MALLOC_ARENA_MAX=2",
            "Environment=MALLOC_MMAP_THRESHOLD_=65536",
            "Environment=MALLOC_TRIM_THRESHOLD_=65536",
            "CPUWeight=50",
            "MemoryHigh=850M",
            "MemoryMax=1050M",
            "MemorySwapMax=0",
        ):
            self.assertIn(req_line, svc_txt)

    def test_v6_candidate_l2_recorder_uses_bounded_ring_and_keys(self) -> None:
        import inspect
        from src.polymarket_research import riskless_expansion_v6_engines as v6_mod

        src = inspect.getsource(v6_mod.run_v6_expansion_alpha124_scan)
        self.assertIn("max_tracked_keys=512", src)
        self.assertIn("pre_trigger_ring_max_frames=12", src)

    async def test_alpha124_bg_discovery_quiescence_chunked_stage6d_uma_stagger_and_rss_trim(self) -> None:
        from src.polymarket_research import alpha_124_shadow_daemon as a124_mod

        daemon = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        daemon.multisport_raw_events = {"old_ms": ("NFL", {"id": "old_ms"})}
        daemon.lp2_events_by_slug = {"old-lp2": {"id": "old_lp2"}}
        daemon.gas_events_raw = {"all_gas": [{"id": "old_gas"}]}

        scan_calls: list[str] = []

        async def _fail_if_called(*_a: object, **_kw: object) -> None:
            scan_calls.append("called")

        daemon.scan_tradfi_and_sports_markets = _fail_if_called  # type: ignore[method-assign]
        daemon.scan_multistrike_markets = _fail_if_called  # type: ignore[method-assign]
        daemon.scan_weather_markets = _fail_if_called  # type: ignore[method-assign]

        async def _fake_discover_all() -> None:
            self.assertTrue(getattr(daemon, "_bg_discovery_in_flight", False))
            self.assertEqual(daemon.multisport_raw_events, {})
            self.assertEqual(daemon.lp2_events_by_slug, {})
            self.assertEqual(daemon.gas_events_raw, {})
            await daemon._run_bg_tradfi_sports()
            await daemon._run_bg_mid_crypto()
            await daemon._run_bg_weather()

        daemon.discover_all_markets = _fake_discover_all  # type: ignore[method-assign]
        await daemon._run_bg_discovery()
        self.assertFalse(getattr(daemon, "_bg_discovery_in_flight", True))
        self.assertEqual(scan_calls, [])

        # Chunked Stage 6D helper (<=8 slugs per disc_gather) + max_markets=450
        gather_chunk_sizes: list[int] = []

        async def _fake_disc_gather(*coros: object) -> list[object]:
            gather_chunk_sizes.append(len(coros))
            return [await c for c in coros]  # type: ignore[misc]

        async def _fake_fetch_json(url: str, timeout: float = 5.0) -> list[object]:
            return []

        daemon.fetch_json = _fake_fetch_json  # type: ignore[method-assign]
        nba_parents = {
            f"nba-team-a-team-b-{i}": {
                "id": f"ev_nba_{i}",
                "slug": f"nba-team-a-team-b-{i}",
                "title": f"NBA {i}",
                "startTime": "2026-11-22T01:00:00Z",
                "markets": [],
            }
            for i in range(10)
        }
        await rp2_mod.run_alpha124_stage6d_discovery(
            daemon,
            now_disc=1_795_000_000.0,
            raw_nba_parents=nba_parents,
            ms_raw_found={},
            soc_raw=[],
            extra_sport_evts=[],
            lp2_by_slug={},
            nrc_candidates={},
            extra_nrc={},
            zf_acc={},
            cry_cl_seen={},
            disc_gather=_fake_disc_gather,
            max_markets=450,
        )
        self.assertTrue(gather_chunk_sizes)
        self.assertLessEqual(max(gather_chunk_sizes), 8)
        self.assertEqual(nba_parents, {})

        # Deep UMA deferral while _bg_discovery_in_flight=True
        uma_urls: list[str] = []

        async def _fake_uma_fetch(url: str, timeout: float = 5.0) -> list[object]:
            uma_urls.append(url)
            return []

        daemon.fetch_json = _fake_uma_fetch  # type: ignore[method-assign]
        daemon._load_registry_proposed_uma_markets = lambda _now: {}  # type: ignore[method-assign]
        daemon.uma_proposed_markets = {"m_prev": {"id": "m_prev", "question": "Q?"}}
        daemon._last_deep_uma_sweep_ts = 1000.0
        daemon._bg_discovery_in_flight = True
        await daemon.discover_uma_proposed_markets(1400.0)
        self.assertEqual(len(uma_urls), 12)  # Incremental only while bg discovery is in flight
        daemon._bg_discovery_in_flight = False

        # Linux /proc/self/statm >= 580 MiB emergency trim path
        evict_calls = 0
        d_lin = SimpleNamespace(
            _last_rss_malloc_trim_ts=2000.0,
            _last_rss_emergency_trim_ts=1970.0,
            _last_gov_reload_ts=2000.0,
            uma_proposed_markets={},
            _tob_eval_sig_cache={f"k_{i}": i for i in range(2100)},
            _evict_stale_caches=lambda **_kw: None,
        )

        def _count_evict(**_kw: object) -> None:
            nonlocal evict_calls
            evict_calls += 1

        d_lin._evict_stale_caches = _count_evict
        statm_bytes = "200000 160000 1000 1 0 1000 0\n"  # 160000 * 4096 = 655.36 MB >= 580 MiB
        orig_open = open

        def _mock_open(file: object, *args: object, **kwargs: object) -> object:
            if str(file) == "/proc/self/statm":
                import io
                return io.StringIO(statm_bytes)
            return orig_open(file, *args, **kwargs)  # type: ignore[arg-type]

        with (
            mock.patch.object(rp2_mod.os, "name", "posix"),
            mock.patch.object(rp2_mod.os, "sysconf", return_value=4096, create=True),
            mock.patch("builtins.open", side_effect=_mock_open),
            mock.patch.object(rp2_mod, "_safe_libc_malloc_trim", return_value=True) as m_trim,
            mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(False, {})),
        ):
            st_em = rp2_mod.maintain_alpha124_runtime_health(d_lin, now_ts=2010.0)
        self.assertTrue(st_em["trimmed"])
        self.assertEqual(evict_calls, 1)
        self.assertEqual(len(d_lin._tob_eval_sig_cache), 2048)
        m_trim.assert_called_once_with(d_lin, full_gc=True)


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
