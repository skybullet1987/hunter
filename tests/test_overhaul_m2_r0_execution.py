import asyncio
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
import tests  # noqa: F401

from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.holistic_strategy_governance import (
    GLOBAL_GOVERNANCE_MANAGER,
)
from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    load_risk_config,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_machine_gun_engine import (
    finish_nr2_subset_convert_arb,
    wait_for_erc1155_delivery,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _hv__finish_negrisk_convert_arb,
    emit_single_leg_maker_lock_cand_impl,
    enforce_elastic_c1_live_depth_walk,
    eval_ws_c1_complete_set_impl,
    resolve_sll_effective_max_bid_px,
    score_live_candidate_velocity_ev,
    verify_cross_market_2leg_unwind_bid_depth,
)


TOK_A = "1" * 24
TOK_B = "2" * 24
TOK_C = "3" * 24
TOK_D = "4" * 24


def _book(
    bid_px: float,
    ask_px: float,
    sz: float = 30.0,
    *,
    tick: float = 0.01,
    ts_val: float | None = None,
    rx_mono: float | None = None,
) -> dict:
    return {
        "bids": [{"price": f"{bid_px:.4f}", "size": f"{sz:.2f}"}],
        "asks": [{"price": f"{ask_px:.4f}", "size": f"{sz:.2f}"}],
        "minimum_tick_size": f"{tick:.3f}" if tick < 0.01 else f"{tick:.2f}",
        "tick_size": tick,
        "ts_unix": float(time.time() if ts_val is None else ts_val),
        "rx_mono": float(time.monotonic() if rx_mono is None else rx_mono),
    }


def _make_harvester(tmpdir: str, executor: object) -> PolymarketLiveHarvester:
    hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    hv.dry_run = False
    hv.auth_mode = "LIVE"
    hv._startup_reconciled = True
    hv.state_file = Path(tmpdir) / "live_harvester_state.json"
    hv.active_positions = {}
    hv.closed_positions = []
    hv.pending_entry_intents = {}
    hv.redeemed_tx_hashes = []
    hv.redeemed_tx_consumed_usd = {}
    hv.pre_split_inventory_state = {}
    hv.archived_closed_pnl_rollup = {}
    hv.lp2a_reentry_cooldowns = {}
    hv._v8_lp_2a_reentry_cd = {}
    hv._v8_lp_2a_cluster_reentry_cd = {}
    hv._lp2a_wall_baselines = {}
    hv._grad_tourn_auto_paused_tracks = {}
    hv._archived_closed_trade_ids = set()
    hv.risk_halt = False
    hv.reconciliation_required = False
    hv.global_halt_reasons = []
    hv.seen_shock_ids = set()
    hv._seen_shock_order = {}
    hv._seen_d1_box_keys = set()
    hv._seen_d1_box_order = {}
    hv._seen_d1_box_ts = {}
    hv._persisted_state = {}
    hv.realized_pnl_usd = 0.0
    hv.live_bankroll = 100.0
    hv.max_exposure = 100.0
    hv.max_total_exposure = 200.0
    hv.exposure = 0.0
    hv.trades_this_hour = 0
    hv.current_hour_window = 0
    hv.last_event_id = ""
    hv._last_known_collateral = 100.0
    hv._last_known_collateral_ts = time.time()
    hv._c1_complement_hedge_tasks = {}
    hv._c1_ws_cd = {}
    hv._state_save_lock = PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK
    hv.risk_controller = mock.MagicMock()
    hv.risk_controller.halted = False
    hv.risk_controller.halt_reason = ""
    hv.risk_controller.consecutive_losses = 0
    hv.risk_controller.daily_realized_loss = 0.0
    hv.risk_controller.max_consecutive_losses = 5
    hv.risk_controller.is_halted.return_value = False
    hv.risk_controller.is_riskless_box_halted.return_value = False
    hv.executor = executor
    hv.get_reconciled_equity_usd = lambda: 100.0
    hv.save_state = lambda *a, **kw: None
    hv.save_state_snapshot = lambda *a, **kw: None
    return hv


class _FakeWsCache:
    def __init__(self, books_by_tok: dict[str, dict], ages_sec: dict[str, float] | None = None):
        self.ws_books_by_token = dict(books_by_tok)
        self._ages = dict(ages_sec or {})
        self.tick_updates: list[tuple[str, float]] = []

    def get_book(self, token_id: str, max_age_sec: float = 2.0):
        tok = str(token_id)
        bk = self.ws_books_by_token.get(tok)
        if bk is None:
            return None
        age = float(self._ages.get(tok, 0.05))
        if age > float(max_age_sec):
            return None
        return bk

    def update_ws_tick_size(self, token_id: str, tick_size: float):
        self.tick_updates.append((str(token_id), float(tick_size)))


class _FastPathExecutor:
    def __init__(self, *, rest_books: dict[str, dict] | None = None):
        self.rest_calls = 0
        self.batch_calls = 0
        self.collat_calls = 0
        self.bal_rpc_calls = 0
        self.box_calls: list[dict] = []
        self.snipe_calls: list[dict] = []
        self.maker_posts: list[dict] = []
        self.cancel_calls: list[str] = []
        self.client = mock.MagicMock()
        self.client._mock_children = True
        self.auth_mode = "LIVE"
        self.collat_invalidate_calls = 0
        self.rest_books = dict(rest_books or {})
        self._collateral_cache = (100.0, time.time())
        self.next_box_result = {
            "success": True,
            "shares": 6.0,
            "net_paired_shares": 6.0,
            "worst_box_cost_net": 0.980,
            "guaranteed_min_profit_usd": 0.120,
            "legged_out": False,
            "outcome_unknown": False,
            "dispatch_mode": "PARALLEL_FOK_COMPLETE_SET",
            "leg_1": {"label": "YES", "token_id": TOK_A, "price": 0.490, "matched_shares": 6.0, "gross_shares": 6.0, "orderID": "ord-1", "raw": {}},
            "leg_2": {"label": "NO", "token_id": TOK_B, "price": 0.490, "matched_shares": 6.0, "gross_shares": 6.0, "orderID": "ord-2", "raw": {}},
        }

    def is_heartbeat_healthy(self) -> bool:
        return True

    def set_cached_collateral(self, val: float):
        self._collateral_cache = (float(val), time.time())

    def invalidate_collateral_cache(self):
        self.collat_invalidate_calls += 1
        self._collateral_cache = None

    def get_market_book(self, token_id: str):
        self.rest_calls += 1
        return self.rest_books.get(str(token_id))

    def get_market_books_batch(self, token_ids):
        self.batch_calls += 1
        return {str(t): self.rest_books[str(t)] for t in token_ids if str(t) in self.rest_books}

    def get_collateral_balance(self):
        self.collat_calls += 1
        return 100.0

    def _wallet_token_balance(self, token_id: str):
        self.bal_rpc_calls += 1
        return 0.0

    def get_token_tick_size(self, token_id: str, price_hint: float = 0.5):
        return 0.01

    def cancel_order(self, order_id: str):
        self.cancel_calls.append(str(order_id))
        return True

    def execute_atomic_dominance_box(self, **kwargs):
        self.box_calls.append(dict(kwargs))
        res = dict(self.next_box_result)
        res["box_id"] = kwargs.get("box_id", res.get("box_id", "BOX_C1"))
        return res

    async def execute_atomic_dominance_box_async(self, **kwargs):
        return self.execute_atomic_dominance_box(**kwargs)


class TestM2ZeroRestWsFastPath(unittest.IsolatedAsyncioTestCase):
    async def test_c1_ws_fast_path_zero_rest_and_zero_rpc(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ex = _FastPathExecutor()
            hv = _make_harvester(tmpdir, ex)
            now = time.time()
            mono_now = time.monotonic()
            bk_a = _book(0.490, 0.490, sz=25.0, ts_val=now - 0.1, rx_mono=mono_now)
            bk_b = _book(0.490, 0.490, sz=25.0, ts_val=now - 0.1, rx_mono=mono_now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b}, ages_sec={TOK_A: 0.1, TOK_B: 0.1})

            cand = {
                "box_id": "C1_WS_FAST_1",
                "box_type": "COMPLETE_SET",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "asset": "BTC",
                "event_id": "evt-c1-1",
                "market_id_a": "mkt-c1-1",
                "market_id_b": "mkt-c1-1",
                "leg_a_market_id": "mkt-c1-1",
                "leg_b_market_id": "mkt-c1-1",
                "leg_a_condition_id": "0x" + "a" * 64,
                "leg_b_condition_id": "0x" + "a" * 64,
                "leg_a_token_id": TOK_A,
                "leg_b_token_id": TOK_B,
                "leg_a_label": "YES",
                "leg_b_label": "NO",
                "leg_a_limit_price": 0.490,
                "leg_b_limit_price": 0.490,
                "leg_a_ask_price": 0.490,
                "leg_b_ask_price": 0.490,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "leg_b_fee_exponent": 1.0,
                "leg_a_neg_risk": True,
                "leg_b_neg_risk": True,
                "shares": 6.0,
                "box_cost_net": 0.980,
                "ws_triggered": True,
                "fee_rate_verified": True,
                "ws_books": {TOK_A: bk_a, TOK_B: bk_b},
                "ws_books_ts": now - 0.1,
                "ts_unix": now,
                "expiry_ts": now + 1800.0,
            }

            grad_maps = (
                {"ZEROFEE1_C1_COMPLETE_SET": {"graduated": True, "live_ok": True, "trades": 20, "wins": 20, "status": "LIVE_FULL"}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=grad_maps,
            ), mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {
                    "single_leg_post_clinch_only_mode": False,
                    "enable_c1_passive_maker_first": True,
                    "enable_zerofee1_mergeable_sweeper": True,
                    "paused_riskless_sleeves": [],
                    "c1_parallel_fok_min_depth_mult": 1.25,
                    "c1_parallel_fok_max_box_cost_net": 0.9935,
                },
            ):
                res = await hv.maybe_execute_graduated_d1_box_async(cand, concurrent_ok=True)

            self.assertTrue(res.get("executed"), res)
            self.assertEqual(ex.rest_calls, 0, "C1 WS fast path must make 0 REST /book calls")
            self.assertEqual(ex.batch_calls, 0, "C1 WS fast path must make 0 REST batch book calls")
            self.assertEqual(ex.collat_calls, 0, "C1 WS fast path must make 0 collateral RPC calls when <5s fresh")
            self.assertEqual(ex.bal_rpc_calls, 0, "C1 WS fast path must make 0 balanceOf RPC calls")
            self.assertEqual(len(ex.box_calls), 1)
            self.assertTrue(ex.box_calls[0].get("c1_complement_recovery"))

    async def test_c1_ws_fast_path_falls_back_fail_closed_when_ws_or_collateral_stale(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ex = _FastPathExecutor(rest_books={})  # Missing REST books -> fail closed!
            hv = _make_harvester(tmpdir, ex)
            now = time.time()
            mono_stale = time.monotonic() - 1.6
            stale_a = _book(0.490, 0.490, sz=25.0, ts_val=now - 1.6, rx_mono=mono_stale)
            stale_b = _book(0.490, 0.490, sz=25.0, ts_val=now - 1.6, rx_mono=mono_stale)
            hv._pos_market_ws = _FakeWsCache({TOK_A: stale_a, TOK_B: stale_b}, ages_sec={TOK_A: 1.6, TOK_B: 1.6})
            hv._last_known_collateral_ts = now - 6.0  # > 5.0s stale collateral
            ex._collateral_cache = (100.0, now - 6.0)

            cand = {
                "box_id": "C1_WS_STALE_1",
                "box_type": "COMPLETE_SET",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "asset": "BTC",
                "event_id": "evt-c1-stale",
                "market_id_a": "mkt-c1-s",
                "market_id_b": "mkt-c1-s",
                "leg_a_market_id": "mkt-c1-s",
                "leg_b_market_id": "mkt-c1-s",
                "leg_a_token_id": TOK_A,
                "leg_b_token_id": TOK_B,
                "leg_a_label": "YES",
                "leg_b_label": "NO",
                "leg_a_limit_price": 0.490,
                "leg_b_limit_price": 0.490,
                "leg_a_ask_price": 0.490,
                "leg_b_ask_price": 0.490,
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "leg_a_neg_risk": True,
                "leg_b_neg_risk": True,
                "shares": 6.0,
                "box_cost_net": 0.980,
                "ws_triggered": True,
                "fee_rate_verified": True,
                "ws_books": {TOK_A: stale_a, TOK_B: stale_b},
                "ws_books_ts": now - 1.6,
                "ts_unix": now,
                "expiry_ts": now + 1800.0,
            }
            grad_maps = (
                {"ZEROFEE1_C1_COMPLETE_SET": {"graduated": True, "live_ok": True, "trades": 20, "wins": 20, "status": "LIVE_FULL"}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=grad_maps,
            ), mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {"single_leg_post_clinch_only_mode": False, "paused_riskless_sleeves": []},
            ):
                res = await hv.maybe_execute_graduated_d1_box_async(cand, concurrent_ok=True)

            self.assertFalse(res.get("executed"))
            self.assertGreater(ex.rest_calls + ex.batch_calls, 0, "Stale WS must fall back to REST /book")
            self.assertGreater(ex.collat_calls, 0, "Stale collateral (>=5s) must refresh via RPC")

    def test_nr2_ws_fast_path_zero_rest_and_stale_fallback_and_erc1155_poll(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            mono_now = time.monotonic()
            bk_no1 = _book(0.470, 0.480, sz=40.0, ts_val=now - 0.15, rx_mono=mono_now)
            bk_no2 = _book(0.470, 0.480, sz=40.0, ts_val=now - 0.15, rx_mono=mono_now)
            ex = _FastPathExecutor(rest_books={TOK_C: bk_no1, TOK_D: bk_no2})
            ex.execute_negrisk_subset_convert_arb = mock.MagicMock(
                return_value={
                    "success": True,
                    "shares": 10.0,
                    "net_profit_usd": 0.40,
                    "realized_cash_usd": 0.40,
                    "convert_cost_usd": 9.60,
                    "convert_tx_hash": "0xnr2tx",
                }
            )
            hv = _make_harvester(tmpdir, ex)
            hv._pos_market_ws = _FakeWsCache({TOK_C: bk_no1, TOK_D: bk_no2}, ages_sec={TOK_C: 0.15, TOK_D: 0.15})

            cand = {
                "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB",
                "dedupe_key": "NR2_DEDUPE_1",
                "neg_risk_market_id": "0x" + "c" * 64,
                "fee_bips": 0,
                "ws_triggered": True,
                "ts_unix": now,
                "expiry_ts": now + 3600.0,
                "no_legs": [
                    {"market_id": "m1", "condition_id": "0x" + "1" * 64, "token_id": TOK_C, "ask_price": 0.48, "question_index": 0, "question": "Q1"},
                    {"market_id": "m2", "condition_id": "0x" + "2" * 64, "token_id": TOK_D, "ask_price": 0.48, "question_index": 1, "question": "Q2"},
                ],
                "liquid_yes_sells": [],
            }

            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {"single_leg_post_clinch_only_mode": False, "paused_riskless_sleeves": [], "max_negrisk_convert_clip_usd": 35.0},
            ):
                res = _hv__finish_negrisk_convert_arb(
                    hv,
                    cand,
                    "NR2_CONVERT_NO_SUBSET_ARB",
                    "NR2_DEDUPE_1",
                    {},
                    now,
                    {"negrisk_convert_min_net_edge": 0.015},
                    own_grad=True,
                )

            self.assertTrue(res.get("executed"), res)
            self.assertEqual(ex.rest_calls, 0, "NR2 WS fast path must make 0 REST get_market_book calls")
            self.assertEqual(ex.batch_calls, 0, "NR2 WS fast path must make 0 REST batch calls")
            self.assertEqual(ex.collat_calls, 0, "NR2 WS fast path with <5s collateral must make 0 collateral RPC calls")

            # Stale WS token (>1.0s) triggers REST fallback ONLY for that stale token
            ex2 = _FastPathExecutor(rest_books={TOK_C: bk_no1, TOK_D: bk_no2})
            ex2.execute_negrisk_subset_convert_arb = mock.MagicMock(return_value={"success": False, "error": "STOP_AFTER_BOOK"})
            hv2 = _make_harvester(tmpdir, ex2)
            stale_no1 = _book(0.47, 0.48, ts_val=now - 1.5, rx_mono=mono_now - 1.5)
            hv2._pos_market_ws = _FakeWsCache({TOK_C: stale_no1, TOK_D: bk_no2}, ages_sec={TOK_C: 1.5, TOK_D: 0.1})
            cand_stale = dict(cand)
            cand_stale["ws_books"] = {TOK_C: stale_no1, TOK_D: bk_no2}
            cand_stale["ws_books_ts"] = now - 1.5
            finish_nr2_subset_convert_arb(
                hv2,
                cand_stale,
                sleeve_src="NR2_CONVERT_NO_SUBSET_ARB",
                nrm_id="0x" + "c" * 64,
                dedupe_k="NR2_DEDUPE_STALE",
                retry_cd={},
                budget=25.0,
                fee_bips=0,
                exp_ts=now + 3600.0,
                now_ts=now,
            )
            self.assertEqual(ex2.rest_calls + ex2.batch_calls, 1, "Only stale WS token should hit REST /book")

            # ERC-1155 delivery polling <= 0.25s
            sleeps: list[float] = []
            seq = [0.0, 6.0]
            mock_ex = mock.MagicMock()
            mock_ex.dry_run = False
            mock_ex.auth_mode = "LIVE"
            mock_ex.get_onchain_erc1155_balance = lambda tid: seq.pop(0) if seq else 6.0
            with mock.patch("time.sleep", side_effect=lambda d: sleeps.append(float(d))):
                ok_deliv = wait_for_erc1155_delivery(mock_ex, [TOK_C], 5.0, timeout_sec=1.5, poll_sec=0.5)
            self.assertTrue(ok_deliv)
            self.assertTrue(len(sleeps) >= 1 and all(s <= 0.25 + 1e-9 for s in sleeps), f"Sleeps exceeded 0.25s: {sleeps}")

    def test_nr2_ws_triggered_stale_collateral_refreshes_and_empty_get_book_falls_back(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            mono_now = time.monotonic()
            bk_no1 = _book(0.470, 0.480, sz=40.0, ts_val=now - 0.1, rx_mono=mono_now)
            bk_no2 = _book(0.470, 0.480, sz=40.0, ts_val=now - 0.1, rx_mono=mono_now)
            ex = _FastPathExecutor(rest_books={TOK_C: bk_no1, TOK_D: bk_no2})
            ex.execute_negrisk_subset_convert_arb = mock.MagicMock(
                return_value={
                    "success": True,
                    "shares": 10.0,
                    "net_profit_usd": 0.40,
                    "realized_cash_usd": 0.40,
                    "convert_cost_usd": 9.60,
                    "convert_tx_hash": "0xnr2stale",
                }
            )
            hv = _make_harvester(tmpdir, ex)
            hv._last_known_collateral_ts = now - 6.0  # > 5.0s stale even with ws_triggered=True!
            ex._collateral_cache = (100.0, now - 6.0)
            hv._pos_market_ws = _FakeWsCache({TOK_C: bk_no1, TOK_D: bk_no2}, ages_sec={TOK_C: 0.1, TOK_D: 0.1})
            cand = {
                "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB",
                "dedupe_key": "NR2_STALE_COLLAT_1",
                "neg_risk_market_id": "0x" + "c" * 64,
                "fee_bips": 0,
                "ws_triggered": True,
                "ts_unix": now,
                "expiry_ts": now + 3600.0,
                "no_legs": [
                    {"market_id": "m1", "condition_id": "0x" + "1" * 64, "token_id": TOK_C, "ask_price": 0.48, "question_index": 0, "question": "Q1"},
                    {"market_id": "m2", "condition_id": "0x" + "2" * 64, "token_id": TOK_D, "ask_price": 0.48, "question_index": 1, "question": "Q2"},
                ],
                "liquid_yes_sells": [],
            }
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {"single_leg_post_clinch_only_mode": False, "paused_riskless_sleeves": [], "max_negrisk_convert_clip_usd": 35.0},
            ):
                res = _hv__finish_negrisk_convert_arb(
                    hv, cand, "NR2_CONVERT_NO_SUBSET_ARB", "NR2_STALE_COLLAT_1", {}, now,
                    {"negrisk_convert_min_net_edge": 0.015}, own_grad=True,
                )
            self.assertTrue(res.get("executed"), res)
            self.assertEqual(ex.collat_calls, 1, "Stale >=5.0s collateral must refresh even when ws_triggered=True")
            self.assertEqual(ex.rest_calls + ex.batch_calls, 0, "Fresh WS books still skip REST /book")

            # Empty {} and is_partial_delta=True WS books from get_book must fall through to REST
            ex_fb = _FastPathExecutor(rest_books={TOK_C: bk_no1, TOK_D: bk_no2})
            ex_fb.execute_negrisk_subset_convert_arb = mock.MagicMock(return_value={"success": False, "error": "STOP"})
            hv_fb = _make_harvester(tmpdir, ex_fb)
            hv_fb._pos_market_ws = _FakeWsCache(
                {
                    TOK_C: {},
                    TOK_D: {"bids": [{"price": "0.47", "size": "20"}], "asks": [{"price": "0.48", "size": "20"}], "is_partial_delta": True, "ts_unix": now},
                },
                ages_sec={TOK_C: 0.05, TOK_D: 0.05},
            )
            finish_nr2_subset_convert_arb(
                hv_fb, cand, sleeve_src="NR2_CONVERT_NO_SUBSET_ARB", nrm_id="0x" + "c" * 64,
                dedupe_k="NR2_EMPTY_GB", retry_cd={}, budget=25.0, fee_bips=0, exp_ts=now + 3600.0, now_ts=now,
            )
            self.assertGreaterEqual(ex_fb.rest_calls + ex_fb.batch_calls, 1, "Empty/partial get_book dicts must fall back to REST")


class TestM2DepthSizingAndD1Boundaries(unittest.IsolatedAsyncioTestCase):
    def test_elastic_c1_5_share_floor_verified_vs_legacy(self):
        # 0.49 * 5.0 = $2.45 (2-decimal USDC makerAmount exact); 6.25 / 1.25 = 5.0 shares!
        bk_a = _book(0.485, 0.490, sz=6.25)
        bk_b = _book(0.485, 0.490, sz=6.25)
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"c1_parallel_fok_min_depth_mult": 1.25, "c1_parallel_fok_max_box_cost_net": 0.9935},
        ):
            out_ok = enforce_elastic_c1_live_depth_walk(
                bk_a=bk_a,
                bk_b=bk_b,
                target_budget=6.0,
                fr_a=0.0,
                fr_b=0.0,
                fe_a=1.0,
                fe_b=1.0,
                cap_net=0.995,
                avail_a=6.25,
                avail_b=6.25,
                px_a_lim=0.490,
                px_b_lim=0.490,
                sh_req=6.0,
                sh_a_gross=6.0,
                sh_b_gross=6.0,
                fresh_box_net=0.980,
                is_real_clob_d1=True,
                verified_zero_fee_instant_merge=True,
            )
            self.assertTrue(out_ok.get("ok"), out_ok)
            self.assertAlmostEqual(float(out_ok["sh_req"]), 5.0, places=3)

            out_hi = enforce_elastic_c1_live_depth_walk(
                bk_a=_book(0.490, 0.498, sz=10.0),
                bk_b=_book(0.490, 0.498, sz=10.0),
                target_budget=6.0,
                fr_a=0.0,
                fr_b=0.0,
                fe_a=1.0,
                fe_b=1.0,
                cap_net=0.995,
                avail_a=10.0,
                avail_b=10.0,
                px_a_lim=0.498,
                px_b_lim=0.498,
                sh_req=6.0,
                sh_a_gross=6.0,
                sh_b_gross=6.0,
                fresh_box_net=0.996,
                is_real_clob_d1=True,
                verified_zero_fee_instant_merge=True,
            )
            self.assertFalse(out_hi.get("ok"))
            self.assertEqual(out_hi.get("reason"), "C1_THIN_BOOK_LEGGING_GUARD")

            out_leg = enforce_elastic_c1_live_depth_walk(
                bk_a=_book(0.485, 0.490, sz=12.0),
                bk_b=_book(0.485, 0.490, sz=12.0),
                target_budget=11.0,
                fr_a=0.0,
                fr_b=0.0,
                fe_a=1.0,
                fe_b=1.0,
                cap_net=0.995,
                avail_a=12.0,
                avail_b=12.0,
                px_a_lim=0.490,
                px_b_lim=0.490,
                sh_req=12.0,
                sh_a_gross=12.0,
                sh_b_gross=12.0,
                fresh_box_net=0.980,
                is_real_clob_d1=True,
            )
            self.assertFalse(out_leg.get("ok"))
            self.assertEqual(out_leg.get("reason"), "C1_THIN_BOOK_LEGGING_GUARD")

    def test_eval_ws_c1_complete_set_defaults_and_fee_rate_verified(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            hv = _make_harvester(tmpdir, _FastPathExecutor())
            now = time.time()
            mono_now = time.monotonic()
            hv._c1_pair_by_tok = {
                TOK_A: {
                    "market_id": "m-c1-ws",
                    "pair_dedupe_key": "C1_PAIR_M_C1_WS",
                    "event_id": "evt-c1-ws",
                    "condition_id": "0x" + "a" * 64,
                    "tok_a": TOK_A,
                    "tok_b": TOK_B,
                    "side_a": "YES",
                    "side_b": "NO",
                    "label_a": "YES",
                    "label_b": "NO",
                    "asset": "ETH",
                    "title": "ETH C1 test",
                    "expiry_ts": now + 1800.0,
                    "neg_risk": True,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                }
            }
            bk_a = _book(0.490, 0.494, sz=10.0, ts_val=now, rx_mono=mono_now)
            bk_b = _book(0.490, 0.494, sz=10.0, ts_val=now, rx_mono=mono_now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b})
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.check_strict_pure_riskless_candidate_gate",
                return_value=None,
            ), mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {
                    "enable_internal_c1_ws_scanner": True,
                    "paused_riskless_sleeves": [],
                    "c1_parallel_fok_min_depth_mult": 1.25,
                    "c1_ws_live_min_net_edge_bps": 15.0,
                },
            ):
                cand = eval_ws_c1_complete_set_impl(hv, TOK_A, bk_a, bk_b, now_ts=now)
            self.assertIsNotNone(cand)
            self.assertTrue(cand.get("fee_rate_verified"))
            self.assertTrue(cand.get("ws_triggered"))
            self.assertGreaterEqual(float(cand.get("shares") or 0.0), 5.0)
            self.assertIn(TOK_A, cand.get("ws_books") or {})

    def test_d1_225x_gate_and_40c_unwind_loss_cap(self):
        with mock.patch("pathlib.Path.exists", return_value=False):
            cfg = load_risk_config(path=None)
        self.assertGreaterEqual(float(cfg.get("d1_min_depth_mult_gate", 0.0)), 2.25)

        bk_a = _book(0.460, 0.490, sz=20.0)  # bid 0.46 vs entry 0.49 -> $0.45 loss on 15sh > $0.40 cap (above Stage-2 floor 0.455)
        bk_b = _book(0.480, 0.490, sz=20.0)
        rej_bad = verify_cross_market_2leg_unwind_bid_depth(
            bk_a,
            bk_b,
            sh_req=15.0,
            px_a_lim=0.49,
            px_b_lim=0.49,
            fresh_box_net=0.98,
            max_unwind_loss_usd=0.40,
        )
        self.assertIsNotNone(rej_bad)
        self.assertIn("UNWIND_LOSS_EXCEEDS_CAP", str(rej_bad))

        bk_a_ok = _book(0.470, 0.490, sz=20.0)  # $0.30 on 15sh <= $0.40 cap
        rej_good = verify_cross_market_2leg_unwind_bid_depth(
            bk_a_ok,
            bk_b,
            sh_req=15.0,
            px_a_lim=0.49,
            px_b_lim=0.49,
            fresh_box_net=0.98,
            max_unwind_loss_usd=0.40,
        )
        self.assertIsNone(rej_good)

    async def test_executor_rejects_d1_sequential_fok_live(self):
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.client = mock.MagicMock()
        ex.client._mock_children = True
        ex.auth_mode = "AUTHENTICATED_L2"
        ex.is_authenticated = True
        ex.dry_run = False
        ex._tick_size_cache = {}
        ex._neg_risk_cache = {}
        ex.risk_config = {"d1_min_depth_mult_gate": 2.25, "d1_reject_sequential_fok_live": True}
        ex.get_token_tick_size = lambda *a, **kw: 0.01
        ex.execute_snipe_order = mock.MagicMock()

        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"paused_riskless_sleeves": []},
        ):
            res_sync = ex.execute_atomic_dominance_box(
                box_id="D1_SEQ_1",
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
                leg_a_token_id=TOK_A,
                leg_a_label="YES",
                leg_a_limit_price=0.48,
                leg_b_token_id=TOK_B,
                leg_b_label="NO",
                leg_b_limit_price=0.48,
                shares=10.0,
                fee_rate=0.0,
                parallel_dispatch=False,
            )
            self.assertFalse(res_sync.get("success"))
            self.assertEqual(res_sync.get("stage"), "D1_SEQUENTIAL_FOK_BLOCKED_RISK_TIGHTENING")
            ex.execute_snipe_order.assert_not_called()

            res_async = await ex.execute_atomic_dominance_box_async(
                box_id="D1_SEQ_2",
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
                leg_a_token_id=TOK_A,
                leg_a_label="YES",
                leg_a_limit_price=0.48,
                leg_b_token_id=TOK_B,
                leg_b_label="NO",
                leg_b_limit_price=0.48,
                shares=10.0,
                fee_rate=0.0,
                parallel_dispatch=False,
            )
            self.assertFalse(res_async.get("success"))
            self.assertEqual(res_async.get("stage"), "D1_SEQUENTIAL_FOK_BLOCKED_RISK_TIGHTENING")


class TestM2C1PartialFillRecovery(unittest.TestCase):
    def _sample_s1_s3(self, hv: PolymarketLiveHarvester) -> tuple[dict, dict]:
        now = time.time()
        s1 = {
            "candidate_box": {
                "box_id": "C1_PART_1",
                "box_type": "COMPLETE_SET",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "asset": "BTC",
                "event_id": "evt-c1-part",
                "market_id_a": "mkt-c1-p",
                "market_id_b": "mkt-c1-p",
                "leg_a_condition_id": "0x" + "a" * 64,
                "leg_b_condition_id": "0x" + "a" * 64,
                "leg_a_neg_risk": False,
                "leg_b_neg_risk": False,
                "expiry_ts": now + 1800.0,
            },
            "box_type": "COMPLETE_SET",
            "sleeve_src": "ZEROFEE1_C1_COMPLETE_SET",
            "cand_asset": "BTC",
            "exp_ts": now + 1800.0,
            "tok_a": TOK_A,
            "tok_b": TOK_B,
            "lbl_a": "YES",
            "lbl_b": "NO",
            "m_a": "mkt-c1-p",
            "m_b": "mkt-c1-p",
            "px_a_lim": 0.490,
            "px_b_lim": 0.490,
            "sh_req": 6.0,
        }
        s3 = {"box_id": "C1_PART_1", "sh_req": 6.0}
        return s1, s3

    def test_executor_returns_c1_partial_recovery_when_flag_true(self):
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.client = mock.MagicMock()
        ex.client.create_order = lambda args, opts=None: {"signed": True, "token_id": args.token_id}
        ex.client.post_orders = mock.MagicMock(
            return_value=[
                {"success": True, "orderID": "ord-l1", "status": "MATCHED", "takingAmount": "6000000", "makingAmount": "2940000"},
                {"success": False, "errorMsg": "FOK_KILL"},
            ]
        )
        ex._can_use_hot_async_bridge = lambda: False
        ex._can_batch_post_dominance_box = lambda: True
        ex.get_token_order_version = lambda tid: 2
        ex.get_token_neg_risk = lambda tid, hint=None: False
        ex.auth_mode = "AUTHENTICATED_L2"
        ex.is_authenticated = True
        ex.dry_run = False
        ex._tick_size_cache = {}
        ex._neg_risk_cache = {}
        ex.risk_config = {"d1_min_depth_mult_gate": 2.25, "d1_reject_sequential_fok_live": True}
        ex.get_token_tick_size = lambda *a, **kw: 0.01
        res = ex.execute_atomic_dominance_box(
            box_id="C1_PAR_REC_EX",
            sleeve_source="ZEROFEE1_C1_COMPLETE_SET",
            c1_complement_recovery=True,
            leg_a_token_id=TOK_A,
            leg_a_label="YES",
            leg_a_limit_price=0.49,
            leg_b_token_id=TOK_B,
            leg_b_label="NO",
            leg_b_limit_price=0.49,
            shares=6.0,
            fee_rate=0.0,
            parallel_dispatch=True,
        )
        self.assertFalse(res.get("success"))
        self.assertEqual(res.get("stage"), "C1_PARTIAL_FILL_COMPLEMENT_RECOVERY")
        self.assertTrue(res.get("c1_partial_recovery"))
        self.assertEqual(res["filled_leg"]["token_id"], TOK_A)
        self.assertEqual(res["missing_leg"]["token_id"], TOK_B)

    def test_single_inline_fok_retry_succeeds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(
                return_value={"success": True, "order_id": "ord-r2", "filled_shares": 6.0, "price": 0.495}
            )
            hv = _make_harvester(tmpdir, ex)
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.488, 0.490, sz=20.0)
            bk_b = _book(0.488, 0.495, sz=20.0)
            res = {
                "success": False,
                "stage": "C1_PARTIAL_FILL_COMPLEMENT_RECOVERY",
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.495, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, res, bk_a=bk_a, bk_b=bk_b)
            resolved = out["resolved_box_res"]
            self.assertTrue(resolved.get("success"))
            self.assertEqual(resolved.get("dispatch_mode"), "C1_INLINE_FOK_RETRY_2")
            self.assertEqual(ex.execute_snipe_order.call_count, 1)

    def test_releases_lock_persists_restart_safe_hedge_then_promotes_and_unwinds_ttl(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(return_value={"success": False, "error": "FOK_KILL"})
            ex.post_maker_entry_order = mock.MagicMock(return_value={"success": True, "orderID": "ord-comp-1", "price": 0.500, "shares": 6.0})
            hv = _make_harvester(tmpdir, ex)
            hv.save_state = lambda *a, **kw: Path(hv.state_file).write_text(
                json.dumps(
                    {
                        "active_positions": hv.active_positions,
                        "closed_positions": hv.closed_positions,
                        "pending_entry_intents": hv.pending_entry_intents,
                        "risk_halt": False,
                    }
                ),
                encoding="utf-8",
            )
            hv._spawn_c1_complement_hedge_monitor = lambda *a, **kw: None
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.489, 0.491, sz=20.0, ts_val=now)
            bk_b = _book(0.495, 0.506, sz=20.0, ts_val=now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b})
            partial_res = {
                "success": False,
                "stage": "C1_PARTIAL_FILL_COMPLEMENT_RECOVERY",
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.506, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, partial_res, bk_a=bk_a, bk_b=bk_b)
            pending_out = out.get("pending_out") or {}
            self.assertTrue(pending_out.get("c1_hedge_pending"), out)
            self.assertEqual(pending_out.get("stage"), "ACTIVE_HEDGE_PENDING")
            self.assertEqual(ex.execute_snipe_order.call_count, 1)
            ex.post_maker_entry_order.assert_called_once()
            self.assertTrue(any(p.get("status") == "ACTIVE_HEDGE_PENDING" for p in hv.active_positions.values()))
            self.assertEqual(len(hv.pending_entry_intents), 1)
            intent_id, intent = next(iter(hv.pending_entry_intents.items()))
            self.assertEqual(float(intent.get("ttl_sec")), 15.0)
            self.assertEqual(hv._global_halt_reasons(), [], "Supervised C1 complement intent must NOT trigger PENDING_ENTRY_INTENTS halt")

            # Simulate restart load_state -> reconcile detects MATCHED -> promotes both legs!
            hv2 = _make_harvester(tmpdir, ex)
            hv2.state_file = hv.state_file
            hv2.load_state()
            ex.get_order_fill_summary = mock.MagicMock(return_value={"status": "MATCHED", "matched": 6.0, "avg_price": 0.500})
            status = hv2._reconcile_c1_complement_hedge_intent(intent_id, hv2.pending_entry_intents[intent_id], now_ts=time.time() + 2.0)
            self.assertEqual(status, "HEDGED")
            self.assertEqual(len(hv2.pending_entry_intents), 0)
            self.assertEqual(len(hv2.active_positions), 2)
            for pos in hv2.active_positions.values():
                self.assertEqual(pos.get("exit_order_status"), "DETERMINISTIC_TERMINAL_HOLD")

            # Verify TTL expiry cancels complement & unwinds Leg 1
            hv3 = _make_harvester(tmpdir, ex)
            hv3.state_file = hv.state_file
            hv3.load_state()
            ex.get_order_fill_summary = mock.MagicMock(return_value={"status": "LIVE", "matched": 0.0})
            ex.execute_snipe_order = mock.MagicMock(return_value={"success": True, "order_id": "ord-unwind", "price": 0.489, "filled_shares": 6.0})
            status_ttl = hv3._reconcile_c1_complement_hedge_intent(intent_id, hv3.pending_entry_intents[intent_id], now_ts=now + 20.0)
            self.assertEqual(status_ttl, "UNWOUND")
            self.assertIn("ord-comp-1", ex.cancel_calls)
            self.assertEqual(len(hv3.pending_entry_intents), 0)

    def test_adverse_move_above_0998_unwinds_immediately(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(
                return_value={"success": True, "order_id": "ord-unw", "price": 0.488, "filled_shares": 6.0}
            )
            hv = _make_harvester(tmpdir, ex)
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.488, 0.491, sz=20.0)
            bk_b = _book(0.495, 0.510, sz=20.0)  # 0.490 + 0.510 = 1.000 > 0.998!
            res = {
                "success": False,
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.510, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, res, bk_a=bk_a, bk_b=bk_b)
            resolved = out["resolved_box_res"]
            self.assertFalse(resolved.get("success"))
            self.assertTrue(resolved.get("legged_out"))

    def test_c1_unwind_closes_leg1_cleanly_and_invalidates_collateral(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(return_value={"success": False, "error": "FOK_KILL"})
            ex.post_maker_entry_order = mock.MagicMock(return_value={"success": True, "orderID": "ord-comp-uw", "price": 0.500, "shares": 6.0})
            ex.execute_unwind_order = mock.MagicMock(return_value={"success": True, "matched_size": 6.0, "taking_amount": 2.94, "fee_usd": 0.0})
            hv = _make_harvester(tmpdir, ex)
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.489, 0.491, sz=20.0, ts_val=now)
            bk_b = _book(0.495, 0.506, sz=20.0, ts_val=now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b})
            partial_res = {
                "success": False,
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.506, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, partial_res, bk_a=bk_a, bk_b=bk_b)
            intent_id = out["pending_out"]["complement_intent_id"]
            parent_tid = out["pending_out"]["leg_1_trade_id"]
            self.assertGreaterEqual(ex.collat_invalidate_calls, 1)
            self.assertAlmostEqual(hv._last_known_collateral, 100.0 - (6.0 * 0.490), places=3)

            ex.get_order_fill_summary = mock.MagicMock(return_value={"status": "LIVE", "matched": 0.0})
            st = hv._reconcile_c1_complement_hedge_intent(intent_id, hv.pending_entry_intents[intent_id], now_ts=now + 20.0)
            self.assertEqual(st, "UNWOUND")
            self.assertNotIn(parent_tid, hv.active_positions)
            self.assertEqual(len(hv.closed_positions), 1)
            self.assertEqual(hv.closed_positions[0]["status"], "CLOSED")
            self.assertEqual(hv.closed_positions[0]["exit_order_status"], "CLOSED")
            self.assertGreaterEqual(ex.collat_invalidate_calls, 2)

    def test_c1_reconcile_partial_leg2_gtc_fill_books_leg2_and_unwinds_excess(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(return_value={"success": False, "error": "FOK_KILL"})
            ex.post_maker_entry_order = mock.MagicMock(return_value={"success": True, "orderID": "ord-comp-pf", "price": 0.500, "shares": 6.0})
            ex.execute_unwind_order = mock.MagicMock(return_value={"success": True, "matched_size": 4.0, "taking_amount": 1.96, "fee_usd": 0.0})
            hv = _make_harvester(tmpdir, ex)
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.489, 0.491, sz=20.0, ts_val=now)
            bk_b = _book(0.495, 0.506, sz=20.0, ts_val=now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b})
            partial_res = {
                "success": False,
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.506, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, partial_res, bk_a=bk_a, bk_b=bk_b)
            intent_id = out["pending_out"]["complement_intent_id"]
            parent_tid = out["pending_out"]["leg_1_trade_id"]

            ex.get_order_fill_summary = mock.MagicMock(return_value={"status": "LIVE", "matched": 2.0, "avg_price": 0.500})
            st = hv._reconcile_c1_complement_hedge_intent(intent_id, hv.pending_entry_intents[intent_id], now_ts=now + 20.0)
            self.assertEqual(st, "PARTIAL_HEDGED")
            ex.execute_unwind_order.assert_called_once()
            self.assertAlmostEqual(float(ex.execute_unwind_order.call_args.kwargs["size"]), 4.0, places=3)
            self.assertEqual(len(hv.active_positions), 2)
            self.assertAlmostEqual(float(hv.active_positions[parent_tid]["remaining_shares"]), 2.0, places=3)
            leg2_pos = [p for tid, p in hv.active_positions.items() if tid != parent_tid][0]
            self.assertEqual(leg2_pos["token_id"], TOK_B)
            self.assertAlmostEqual(float(leg2_pos["remaining_shares"]), 2.0, places=3)
            self.assertEqual(len(hv.closed_positions), 1)
            self.assertEqual(hv.closed_positions[0]["close_reason"], "C1_HEDGE_PARTIAL_EXCESS_UNWIND")

    def test_c1_reconcile_concurrent_calls_and_lock_free_unwind_io(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            ex = _FastPathExecutor()
            ex.execute_snipe_order = mock.MagicMock(return_value={"success": False, "error": "FOK_KILL"})
            ex.post_maker_entry_order = mock.MagicMock(return_value={"success": True, "orderID": "ord-comp-cc", "price": 0.500, "shares": 6.0})
            lock_was_free_during_io: list[bool] = []
            unwind_calls = 0

            def _uw_io(*args, **kwargs):
                nonlocal unwind_calls
                unwind_calls += 1
                st_l = hv._GLOBAL_STATE_SAVE_LOCK
                acquired = st_l.acquire(blocking=False)
                lock_was_free_during_io.append(acquired)
                if acquired:
                    st_l.release()
                time.sleep(0.03)
                return {"success": True, "matched_size": 6.0, "taking_amount": 2.94, "fee_usd": 0.0}

            ex.execute_unwind_order = _uw_io
            hv = _make_harvester(tmpdir, ex)
            s1, s3 = self._sample_s1_s3(hv)
            bk_a = _book(0.489, 0.491, sz=20.0, ts_val=now)
            bk_b = _book(0.495, 0.506, sz=20.0, ts_val=now)
            hv._pos_market_ws = _FakeWsCache({TOK_A: bk_a, TOK_B: bk_b})
            partial_res = {
                "success": False,
                "c1_partial_recovery": True,
                "filled_leg": {"token_id": TOK_A, "label": "YES", "price": 0.490, "matched_shares": 6.0, "orderID": "ord-l1"},
                "missing_leg": {"token_id": TOK_B, "label": "NO", "price": 0.506, "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            out = hv._handle_c1_partial_fill_recovery(s1, s3, partial_res, bk_a=bk_a, bk_b=bk_b)
            intent_id = out["pending_out"]["complement_intent_id"]
            intent_copy = dict(hv.pending_entry_intents[intent_id])
            ex.get_order_fill_summary = mock.MagicMock(return_value={"status": "LIVE", "matched": 0.0})

            results: list[str] = []
            barrier = threading.Barrier(2)

            def _worker():
                barrier.wait(timeout=2.0)
                results.append(hv._reconcile_c1_complement_hedge_intent(intent_id, intent_copy, now_ts=now + 20.0))

            t1 = threading.Thread(target=_worker)
            t2 = threading.Thread(target=_worker)
            t1.start()
            t2.start()
            t1.join(timeout=5.0)
            t2.join(timeout=5.0)

            self.assertEqual(sorted(results), ["NO_INTENT", "UNWOUND"])
            self.assertEqual(unwind_calls, 1)
            self.assertEqual(lock_was_free_during_io, [True])


class TestM2MkrRewardCompleteSetShield(unittest.IsolatedAsyncioTestCase):
    def test_consumer_gates_clamp_and_priority_boost(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = time.time()
            cand_p = Path(tmpdir) / "cands.jsonl"
            state_p = Path(tmpdir) / "state.json"
            def_cand = Path(tmpdir) / "def_cands.jsonl"
            def_state = Path(tmpdir) / "def_state.json"
            # Near $0.99 Polymarket markets tick at $0.001
            bk_w = _book(0.992, 0.999, sz=50.0, tick=0.001, ts_val=now)
            bk_l = _book(0.001, 0.004, sz=50.0, tick=0.001, ts_val=now)
            bk_w["_s2_meta"] = {
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "umaResolutionStatus": "proposed",
                "uma_proposed_verified": True,
                "deterministic_clinch_verified": True,
                "midpoint": 0.994,
                "daily_pool_usd": 50.0,
                "rewards_min_size": 10.0,
                "rewards_max_spread": 0.01,
            }
            host = types.SimpleNamespace(
                single_scan=True,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={},
                _authoritative_tick_sizes={},
                _is_live_harvester_push_queue=True,
                _live_maker_lock_cands=[],
                _live_emitted_cands=[],
            )
            extract_bb = lambda bids: (float(bids[0]["price"]), float(bids[0]["size"])) if bids else (0.0, 0.0)

            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {"enable_mkr_reward_complete_set_shield": True, "paused_riskless_sleeves": []},
            ):
                ok = emit_single_leg_maker_lock_cand_impl(
                    host,
                    sleeve_source="MKR_REWARD_COMPLETE_SET_SHIELD",
                    asset="POLY",
                    dedupe_key="SHIELD_OK",
                    pair_dedupe_key="SHIELD_PAIR_OK",
                    token_id=TOK_A,
                    opp_token_id=TOK_B,
                    market_id="m-shield-1",
                    condition_id="0x" + "d" * 64,
                    side_label="YES",
                    display_label="Shield Test",
                    bk_win=bk_w,
                    bk_opp=bk_l,
                    neg_risk=False,
                    close_ts=now + 7200.0,
                    now_ts=now,
                    min_resting_bid=0.985,
                    max_resting_bid=0.996,
                    min_maker_edge=0.004,
                    max_opp_bid=0.01,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_bb,
                    cand_file=cand_p,
                    default_cand_path=def_cand,
                    state_file=state_p,
                    default_state_path=def_state,
                )
                self.assertTrue(ok)
                self.assertTrue(cand_p.exists())
                emitted = json.loads(cand_p.read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(emitted["sleeve_source"], "MKR_REWARD_COMPLETE_SET_SHIELD")
                self.assertGreaterEqual(float(emitted["leg_a_limit_price"]), 0.985)
                self.assertLessEqual(float(emitted["leg_a_limit_price"]), 0.996)

                for bad_patch in [
                    {"leg_a_fee_rate": 0.02},
                    {"rewards_min_size": 30.0},
                    {"daily_pool_usd": 10.0},
                    {"umaResolutionStatus": "", "uma_proposed_verified": False, "midpoint": 0.90},
                ]:
                    bk_bad = dict(bk_w)
                    bk_bad["_s2_meta"] = {**bk_w["_s2_meta"], **bad_patch}
                    bad_ok = emit_single_leg_maker_lock_cand_impl(
                        host,
                        sleeve_source="MKR_REWARD_COMPLETE_SET_SHIELD",
                        asset="POLY",
                        dedupe_key=f"SHIELD_BAD_{list(bad_patch.keys())[0]}",
                        pair_dedupe_key=f"SHIELD_PAIR_BAD_{list(bad_patch.keys())[0]}",
                        token_id=TOK_A,
                        opp_token_id=TOK_B,
                        market_id="m-shield-bad",
                        condition_id="0x" + "e" * 64,
                        side_label="YES",
                        display_label="Shield Bad",
                        bk_win=bk_bad,
                        bk_opp=bk_l,
                        neg_risk=False,
                        close_ts=now + 7200.0,
                        now_ts=now,
                        min_resting_bid=0.985,
                        max_resting_bid=0.996,
                        min_maker_edge=0.004,
                        max_opp_bid=0.01,
                        hold_to_maturity=True,
                        p_model=1.0,
                        target_bid_px=None,
                        maker_rebate_ps=0.0,
                        extract_best_bid_fn=extract_bb,
                        cand_file=cand_p,
                        default_cand_path=def_cand,
                        state_file=state_p,
                        default_state_path=def_state,
                    )
                    self.assertFalse(bad_ok, f"Should reject {bad_patch}")

            self.assertLessEqual(resolve_sll_effective_max_bid_px("MKR_REWARD_COMPLETE_SET_SHIELD", {"leg_a_max_bid": 0.999}), 0.996)

            ev_shield = score_live_candidate_velocity_ev(
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD",
                    "box_cost_net": 0.993,
                    "shares": 15.0,
                    "expiry_ts": now + 3600.0,
                    "daily_pool_usd": 80.0,
                    "rewards_min_size": 10.0,
                    "leg_a_fee_rate": 0.0,
                    "queue_ahead_usd": 2.0,
                },
                is_maker=True,
                now_ts=now,
            )
            ev_plain = score_live_candidate_velocity_ev(
                {
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "box_cost_net": 0.993,
                    "shares": 15.0,
                    "expiry_ts": now + 3600.0,
                    "queue_ahead_usd": 2.0,
                },
                is_maker=True,
                now_ts=now,
            )
            self.assertGreater(ev_shield, ev_plain)

    async def test_producer_scan_uma_resolution_bonds_emits_reward_shield(self):
        now = time.time()
        daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.riskless_bridge_only = False
        daemon.entered_keys = set()
        daemon.inflight_keys = set()
        daemon.live_nba_board = []
        daemon.nba_boxscore_cache = {}
        daemon._live_emitted_lock_calls = []
        daemon._record_market_telemetry = lambda *a, **kw: None
        daemon.emit_live_single_leg_lock_candidate = lambda *a, **kw: True
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: daemon._live_emitted_lock_calls.append(dict(kw)) or True
        daemon.open_shadow_position = mock.AsyncMock(return_value=False)
        daemon.post_shadow_maker_entry = mock.AsyncMock(return_value=False)
        daemon._best_bid_sz = staticmethod(lambda bk: (0.992, 20.0) if (bk or {}).get("bids") else (0.0, 0.0))
        daemon._best_ask_sz = staticmethod(lambda bk: (0.999, 2.0) if (bk or {}).get("asks") else (0.0, 0.0))
        daemon._extract_gamma_daily_reward_pool = staticmethod(lambda m: float(m.get("dailyRewardUsd") or 0.0) if m.get("dailyRewardUsd") is not None else None)

        mkt = {
            "id": "m-uma-rw-1",
            "conditionId": "0x" + "f" * 64,
            "question": "Will BTC finish above $1 on Friday?",
            "umaResolutionStatus": "proposed",
            "negRisk": False,
            "clobTokenIds": json.dumps([TOK_A, TOK_B]),
            "outcomes": json.dumps(["YES", "NO"]),
            "outcomePrices": json.dumps([0.994, 0.006]),
            "endDateIso": "2026-12-31T23:59:59Z",
            "eventId": "evt-rw-1",
            "rewardsMinSize": 10.0,
            "rewardsMaxSpread": 0.01,
            "dailyRewardUsd": 60.0,
            "feeRateBps": 0,
            "volume24hr": 1000.0,
        }
        ver_ok = {
            "verified": True,
            "domain": "CRYPTO",
            "win_index": 0,
            "win_label": "YES",
            "win_outcome_name": "Yes",
            "win_token": TOK_A,
            "lose_token": TOK_B,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "rem_challenge_sec": 3600.0,
            "proposal_age_sec": 1800.0,
            "oo_state": "proposed",
            "proposer": "0x1",
            "expiration_ts": now + 3600.0,
        }
        daemon.uma_proposed_markets = {"m-uma-rw-1": mkt}
        daemon.last_uma_discovery_ts = now
        daemon.uma_onchain_cache = {"m-uma-rw-1": (now, ver_ok)}

        bk_w = _book(0.992, 0.999, sz=2.0, tick=0.001, ts_val=now)
        bk_l = _book(0.001, 0.004, sz=50.0, tick=0.001, ts_val=now)
        daemon.fetch_books_batch = mock.AsyncMock(return_value={TOK_A: bk_w, TOK_B: bk_l})

        opps_out: list[dict] = []
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon",
            new=mock.AsyncMock(return_value=None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion._load_clob_rewards_market_index_cached",
            return_value=(
                {
                    "m-uma-rw-1": {
                        "rewards_min_size": 10.0,
                        "rewards_max_spread_cents": 1.0,
                        "daily_pool_usd": 60.0,
                        "umaResolutionStatus": "proposed",
                    }
                },
                {},
            ),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.passes_uma_bond_dispute_guard",
            return_value=True,
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.verify_uma_against_nba_live",
            return_value=(True, "OK"),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.classify_market_rule_dispute_risk",
            return_value={"dispute_risk": False, "reasons": []},
        ), mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"enable_mkr_reward_complete_set_shield": True},
        ):
            await daemon.scan_uma_resolution_bonds(opps_out, now_ts=now)

        shield_calls = [c for c in daemon._live_emitted_lock_calls if c.get("sleeve_source") == "MKR_REWARD_COMPLETE_SET_SHIELD"]
        self.assertEqual(len(shield_calls), 1, daemon._live_emitted_lock_calls)
        self.assertAlmostEqual(float(shield_calls[0]["min_resting_bid"]), 0.985)
        self.assertLessEqual(float(shield_calls[0]["max_resting_bid"]), 0.996)


if __name__ == "__main__":
    unittest.main()
