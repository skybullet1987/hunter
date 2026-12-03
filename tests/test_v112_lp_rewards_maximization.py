
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import copy
import json
import math
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

from src.paa_os.accountant import PAAAccountant
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import (
    InstrumentOrderBook,
    PeerModuleBridge,
    PublicPolymarketScannerClient,
    _fetch_supplementary_top_lp2a_reward_markets,
    refresh_v8_lp_cover_floor_candidates_fast,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (
    sync_harvester_capital_reservation_ledger,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    allocate_concave_lp2a_portfolio,
    classify_lp2a_catalyst_and_cluster,
    evaluate_lp_reward_and_rebate_market,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _mk_book(
    token_id: str,
    bids: List[tuple],
    asks: List[tuple],
    *,
    tick: float = 0.01,
) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=token_id,
        bids=tuple((float(p), float(s)) for p, s in bids),
        asks=tuple((float(p), float(s)) for p, s in asks),
        tick_size=tick,
    )


class _FakeDualBuyExecutor:
    def __init__(self, *, collat: float = 263.94, rl_defer: bool = False, books: Optional[Dict[str, Any]] = None) -> None:
        self.dry_run = False
        self.collat = float(collat)
        self.rl_defer = bool(rl_defer)
        self._relayer_quota_remaining = 0 if rl_defer else 50
        self.books: Dict[str, Any] = dict(books or {})
        self.split_calls: List[tuple] = []
        self.merge_calls: List[tuple] = []
        self.entry_batch_calls: List[List[Dict[str, Any]]] = []
        self.exit_batch_calls: List[List[Dict[str, Any]]] = []
        self.exit_single_calls: List[Dict[str, Any]] = []
        self.unwind_calls: List[Dict[str, Any]] = []
        self.cancel_calls: List[tuple] = []
        self.order_statuses: Dict[str, Dict[str, Any]] = {}
        self.reservation_records: Dict[str, Dict[str, Any]] = {}
        self.released_ids: List[str] = []
        self._seq = 0

    def get_market_book(self, token_id: str) -> Optional[Dict[str, Any]]:
        return self.books.get(token_id)

    def get_relayer_quota_headroom(self) -> int:
        return 0 if self.rl_defer else 50

    def get_collateral_balance(self) -> float:
        return self.collat

    def get_relayer_headroom_status(self) -> Dict[str, Any]:
        return {"free": 10 if not self.rl_defer else 0, "limit": 100}

    def should_defer_relayer_v2_op(
        self, op_tag: str = "", *, consume_probe: bool = False, now_ts: Optional[float] = None
    ):
        if self.rl_defer:
            return True, 180.0, "HTTP_429_BACKOFF"
        return False, 0.0, "OK"

    def split_complete_set_positions(self, cid: str, q: float, *, neg_risk: bool = False):
        self.split_calls.append((cid, q, neg_risk))
        self.collat -= float(q)
        return {"success": True, "tx_hash": "0xsplit"}

    def merge_complete_set_positions(self, cid: str, q: float, *, neg_risk: bool = False):
        self.merge_calls.append((cid, q, neg_risk))
        if self.rl_defer:
            return {"merged": False, "success": False, "error": "RELAYER_429_DEFERRED"}
        self.collat += float(q)
        return {"merged": True, "success": True, "tx_hash": "0xmerge"}

    def post_maker_entry_orders_batch(self, orders_spec):
        self.entry_batch_calls.append([dict(s) for s in orders_spec])
        out = []
        for s in orders_spec:
            self._seq += 1
            oid = f"BUY_{self._seq}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0, "is_open": True}
            out.append({
                "success": True,
                "orderID": oid,
                "matched": 0.0,
                "price": float(s["price"]),
                "shares": float(s["size"]),
                "batch_posted": True,
            })
        return out

    def post_maker_exit_orders_batch(self, orders_spec):
        self.exit_batch_calls.append([dict(s) for s in orders_spec])
        out = []
        for s in orders_spec:
            self._seq += 1
            oid = f"SELL_{self._seq}"
            self.order_statuses[oid] = {"status": "LIVE", "matched": 0.0, "is_open": True}
            out.append({"success": True, "orderID": oid, "matched": 0.0})
        return out

    def post_maker_exit_order(self, token_id: str, price: float, size: float, side: str = "SELL", neg_risk=None):
        self._seq += 1
        oid = f"SELL_{self._seq}"
        self.exit_single_calls.append({"token_id": token_id, "price": price, "size": size, "side": side, "oid": oid})
        return {"success": True, "orderID": oid, "matched": 0.0}

    def execute_market_fok_sell(self, token_id: str, shares: float, min_price: float = 0.0, neg_risk: bool = False):
        return {"success": True, "filled_shares": float(shares), "avg_fill_price": float(min_price or 0.50)}

    def execute_unwind_order(self, token_id: str, *, size: float, side: str = "SELL", min_price: float = 0.0, neg_risk: bool = False, strict_fok: bool = True):
        self.unwind_calls.append({"token_id": token_id, "size": size, "side": side, "min_price": min_price, "strict_fok": strict_fok})
        bk = self.books.get(token_id) or {}
        bb = float(bk.get("best_bid") or 0.48)
        if bb + 1e-9 >= float(min_price):
            return {"success": True, "matched_size": float(size), "avg_price": bb, "cash_proceeds": round(float(size) * bb, 6)}
        return {"success": False, "matched_size": 0.0}

    def get_order_status(self, oid: str, *, token_id: str = "", side: str = ""):
        st = dict(self.order_statuses.get(oid) or {"status": "LIVE", "matched": 0.0, "is_open": True})
        st.setdefault("size_matched", str(st.get("matched") or 0.0))
        return st

    def get_order(self, oid: str):
        st = dict(self.order_statuses.get(oid) or {"status": "LIVE", "matched": 0.0, "is_open": True})
        st.setdefault("id", oid)
        st.setdefault("size_matched", str(st.get("matched") or 0.0))
        return st

    def get_open_orders(self):
        return [
            {"id": oid, "status": st.get("status", "LIVE"), "size_matched": str(st.get("matched") or 0.0)}
            for oid, st in self.order_statuses.items()
            if st.get("is_open", True)
        ]

    def cancel_order(self, oid: str, *, token_id: str = "", side: str = "", **kwargs):
        self.cancel_calls.append((oid, token_id, side))
        st = dict(self.order_statuses.get(oid) or {})
        m = float(st.get("matched") or 0.0)
        return {"is_canceled": True, "status": "CANCELED", "matched": m}

    def reserve_inventory(self, token_id: str, shares: float, reservation_id: str = ""):
        self.reservation_records[reservation_id] = {"token_id": token_id, "shares": shares}

    def release_inventory(self, reservation_id: str = ""):
        self.released_ids.append(reservation_id)
        self.reservation_records.pop(reservation_id, None)


class _DummyHarvester:
    def __init__(
        self,
        ex: _FakeDualBuyExecutor,
        *,
        cfg: Optional[Dict[str, Any]] = None,
        cands: Optional[List[Dict[str, Any]]] = None,
        books: Optional[Dict[str, Dict[str, Any]]] = None,
        now_ts: float = 1_795_400_000.0,
    ) -> None:
        self.dry_run = False
        self.executor = ex
        self.live_executor = ex
        self.live_bankroll = float(ex.collat)
        self._last_known_collateral = float(ex.collat)
        self.active_positions: Dict[str, Any] = {}
        self.pending_entry_intents: Dict[str, Any] = {}
        self.reservation_ledger: Dict[str, Any] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self.closed_trades: List[Dict[str, Any]] = []
        self._skip_relayer_settle_sleep = True
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._v8_lp_2a_candidates_path = Path(self._tmp_dir.name) / "v8_lp_cands.json"
        self.set_candidates(cands or [], now_ts=now_ts)
        self._ws_books = dict(books or {})
        self._v8_lp_2a_books = dict(books or {})
        ex.books = dict(books or {})
        _cfg_eff = dict(cfg or {})
        _cfg_eff.setdefault("v8_lp_2a_enable_domain_a_jump_filter", False)
        _cfg_eff.setdefault("v8_lp_2a_defensive_behind_l1_ticks", 0)
        _cfg_eff.setdefault("v8_lp_2a_min_bid_wall_3c_shares", 100.0)
        self._riskless_boxes_cfg = dict(_cfg_eff)
        self.config = {"riskless_boxes": dict(_cfg_eff)}

    def set_candidates(self, cands: List[Dict[str, Any]], *, now_ts: float = 1_795_400_000.0) -> None:
        self._v8_lp_2a_candidates_path.write_text(
            json.dumps({"generated_ts": float(now_ts), "candidates": list(cands)}),
            encoding="utf-8",
        )

    def cleanup(self) -> None:
        self._tmp_dir.cleanup()

    def get_config_section(self, name: str):
        return self.config.get(name) or {}

    def get_reconciled_nav(self) -> float:
        return 263.94

    def _get_live_order_book(self, token_id: str):
        return self._ws_books.get(token_id)

    def _save_state(self):
        return True

    def record_r1_or_faml_realized_loss(self, *args, **kwargs):
        return None


class TestV112LPRewardsMaximization(unittest.TestCase):
    def test_01_batch_entry_orders_checks_pusd_collateral_and_rounds_floor(self):
        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.auth_mode = "PROXY_TEST"
        signed_prices: List[float] = []

        class _FakeClient:
            def create_order(self, args, opts=None):
                signed_prices.append(float(args.price))
                return {"args": args}

            def post_orders(self, payload):
                return [{"success": True, "orderID": f"OID_{i}"} for i in range(len(payload))]

        ex.client = _FakeClient()
        ex.get_token_tick_size = lambda tok, price_hint=None: 0.01
        ex.get_token_neg_risk = lambda tok, nr=None: bool(nr)
        ex.get_collateral_balance = lambda: 15.0

        # Request $24.50 total against $15.00 pUSD collateral -> must reject BEFORE signing
        with patch("src.polymarket_research.polymarket_live_executor.PostOrdersV2Args", object), patch(
            "src.polymarket_research.polymarket_live_executor.OrderArgsV2",
            side_effect=lambda **kw: type("A", (), kw)(),
        ):
            res_low = ex.post_maker_entry_orders_batch([
                {"token_id": "Y1", "price": 0.499, "size": 25.0, "side": "BUY"},
                {"token_id": "N1", "price": 0.499, "size": 25.0, "side": "BUY"},
            ])
        self.assertEqual(len(res_low), 2)
        self.assertFalse(any(r.get("success") for r in res_low))
        self.assertIn("INSUFFICIENT_COLLATERAL_BALANCE", str(res_low[0].get("error")))
        self.assertEqual(signed_prices, [])

        # Increase pUSD collateral to $30.00 -> must succeed, quantize BUY with ROUND_FLOOR (0.499 -> 0.49)
        ex.get_collateral_balance = lambda: 30.0
        # Inject hot bridge or SDK path; test dry_run=False with SDK post_orders
        with patch("src.polymarket_research.polymarket_live_executor.PostOrdersV2Args", side_effect=lambda **kw: kw), patch(
            "src.polymarket_research.polymarket_live_executor.OrderArgsV2",
            side_effect=lambda **kw: type("A", (), kw)(),
        ):
            res_ok = ex.post_maker_entry_orders_batch([
                {"token_id": "Y1", "price": 0.499, "size": 25.0, "side": "BUY"},
                {"token_id": "N1", "price": 0.489, "size": 25.0, "side": "BUY"},
            ])
        self.assertEqual(len(res_ok), 2)
        self.assertTrue(all(r.get("success") for r in res_ok))
        self.assertEqual(signed_prices, [0.49, 0.48])

        # Reject < 5 shares in dry_run
        ex_dry = PolymarketLiveExecutor(dry_run=True)
        res_small = ex_dry.post_maker_entry_orders_batch([
            {"token_id": "Y1", "price": 0.49, "size": 4.0, "side": "BUY"},
            {"token_id": "N1", "price": 0.49, "size": 4.0, "side": "BUY"},
        ])
        self.assertTrue(all(not r.get("success") for r in res_small))

    def test_02_dual_buy_zero_relayer_entry_paaccountant_parity_and_zero_fill_cancel(self):
        now_f = 1_795_400_000.0
        ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        books = {
            "Y_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cand = {
            "market_id": "MKT_CALM_1",
            "condition_id": "0xCOND1",
            "yes_token_id": "Y_TOK",
            "no_token_id": "N_TOK",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
            "daily_pool_usd": 40.0,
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
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_concave_kkt_allocation": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_min_daily_pool_usd": 18.0,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
            "v8_lp_2a_max_cluster_nav_pct": 0.15,
            "v8_lp_2a_min_entry_midpoint": 0.22,
            "v8_lp_2a_max_entry_midpoint": 0.78,
            "v8_lp_2a_exit_min_midpoint": 0.16,
            "v8_lp_2a_exit_max_midpoint": 0.84,
            "v8_lp_2a_enable_in_place_repeg": True,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand], books=books, now_ts=now_f)
        try:
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            # Zero Relayer calls! (0 split, 0 merge)
            self.assertEqual(ex.split_calls, [])
            self.assertEqual(ex.merge_calls, [])
            self.assertEqual(len(ex.entry_batch_calls), 1)
            self.assertEqual(h.active_positions, {})
            self.assertEqual(len(h.pending_entry_intents), 2)
            self.assertEqual(res.get("active_slots"), 1)
            for iv in h.pending_entry_intents.values():
                self.assertEqual(iv.get("side"), "BUY")
                self.assertEqual(iv.get("quote_mode"), "DUAL_BUY")
                self.assertTrue(iv.get("live_maker_anchor_inflight"))
                self.assertTrue(iv.get("is_locked_box"))

            # PAAAccountant parity check: unfilled Dual-BUY does NOT deduct live_bankroll or add phantom shares!
            acct = PAAAccountant(db=None, budget=None, data_dir=Path(h._tmp_dir.name))
            ok_acct, disc_usd, anomalies = acct.verify_accounting_integrity(
                ledger={"free_cash_pusd": 263.94, "onchain_shares_by_token": {}},
                state_override={
                    "live_bankroll": h.live_bankroll,
                    "active_positions": h.active_positions,
                    "pending_entry_intents": h.pending_entry_intents,
                },
            )
            self.assertTrue(ok_acct, f"PAAAccountant parity failed: disc={disc_usd} anomalies={anomalies}")
            self.assertAlmostEqual(disc_usd, 0.0, places=6)

            # Simulate midpoint drift -> Q_min collapses -> 0-fill exit with 0 Relayer calls!
            h._ws_books["Y_TOK"] = {"best_bid": 0.10, "best_ask": 0.12, "tick_size": 0.01, "_ws_ts": now_f + 30.0, "ts": now_f + 30.0, "bids": [{"price": 0.10, "size": 250.0}], "asks": [{"price": 0.12, "size": 250.0}]}
            h._ws_books["N_TOK"] = {"best_bid": 0.88, "best_ask": 0.90, "tick_size": 0.01, "_ws_ts": now_f + 30.0, "ts": now_f + 30.0, "bids": [{"price": 0.88, "size": 250.0}], "asks": [{"price": 0.90, "size": 250.0}]}
            h._v8_lp_2a_books = h._ws_books
            ex.books = h._ws_books
            res2 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 30.0)
            self.assertEqual(ex.split_calls, [])
            self.assertEqual(ex.merge_calls, [])
            self.assertEqual(len(ex.cancel_calls), 2)
            self.assertEqual(h.pending_entry_intents, {})
            self.assertTrue(any("DUAL_BUY_CANCELLED_ZERO_LOSS" in str(c.get("close_reason") or "") for c in res2.get("closed", [])))
        finally:
            h.cleanup()

    def test_03_dual_buy_one_leg_fill_and_two_leg_fill_with_relayer_429_backoff(self):
        now_f = 1_795_400_500.0
        ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        books = {
            "Y_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cand = {
            "market_id": "MKT_CALM_2",
            "condition_id": "0xCOND2",
            "yes_token_id": "Y_TOK",
            "no_token_id": "N_TOK",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
            "daily_pool_usd": 40.0,
            "rewards_min_size": 10.0,
            "rewards_max_spread_cents": 3.0,
            "our_quote_shares": 10.0,
            "end_ts": now_f + 86400.0 * 5.0,
            "question": "Will the highest temperature in London be 12C on Dec 15?",
            "slug": "london-temp-dec15",
            "rest_book_fresh": True,
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 18.0,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand], books=books, now_ts=now_f)
        ex2 = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        h2 = _DummyHarvester(ex2, cfg=cfg, cands=[cand], books=books, now_ts=now_f + 100.0)
        try:
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            intents = list(h.pending_entry_intents.values())
            yes_iv = next(iv for iv in intents if iv["token_id"] == "Y_TOK")
            no_iv = next(iv for iv in intents if iv["token_id"] == "N_TOK")

            # Case A: Both legs fill while Relayer is 429 rate-limited -> must enter LP_2A_MERGE_RETRY_PENDING without spinning blind merges!
            ex.order_statuses[yes_iv["order_id"]] = {"status": "MATCHED", "matched": float(yes_iv["entry_shares"]), "is_open": False}
            ex.order_statuses[no_iv["order_id"]] = {"status": "MATCHED", "matched": float(no_iv["entry_shares"]), "is_open": False}
            ex.rl_defer = True
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 5.0)
            self.assertEqual(ex.merge_calls, [])  # Deferred via should_defer_relayer_v2_op!
            self.assertEqual(len(h.active_positions), 1)
            pos = next(iter(h.active_positions.values()))
            self.assertEqual(pos.get("status_note"), "LP_2A_MERGE_RETRY_PENDING")
            self.assertGreater(float(pos.get("held_yes_shares") or 0.0), 9.0)
            self.assertGreater(float(pos.get("held_no_shares") or 0.0), 9.0)

            # Backoff window (+15s < +65s retry_after_ts) still avoids spinning; after +70s C1 merge executes!
            ex.rl_defer = False
            h.set_candidates([], now_ts=now_f + 70.0)
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 15.0)
            self.assertEqual(ex.merge_calls, [])
            res_m = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 70.0)
            self.assertEqual(len(ex.merge_calls), 1)
            self.assertEqual(h.active_positions, {})
            self.assertTrue(any("MERGE" in str(c.get("close_reason") or "").upper() for c in res_m.get("closed", [])))

            # Case B: Single-leg fill -> cancels opposite BUY leg and runs 1-leg unwind recovery on filled leg (0 Relayer calls)
            step_v8_lp_2a_cover_floor_orchestrator(h2, now_ts=now_f + 100.0)
            intents2 = list(h2.pending_entry_intents.values())
            yes_iv2 = next(iv for iv in intents2 if iv["token_id"] == "Y_TOK")
            no_iv2 = next(iv for iv in intents2 if iv["token_id"] == "N_TOK")
            ex2.order_statuses[yes_iv2["order_id"]] = {"status": "MATCHED", "matched": float(yes_iv2["entry_shares"]), "is_open": False}
            ex2.order_statuses[no_iv2["order_id"]] = {"status": "LIVE", "matched": 0.0, "is_open": True}
            h2.set_candidates([], now_ts=now_f + 105.0)
            res_1leg = step_v8_lp_2a_cover_floor_orchestrator(h2, now_ts=now_f + 105.0)
            self.assertEqual(ex2.split_calls, [])
            self.assertEqual(ex2.merge_calls, [])
            self.assertEqual(h2.pending_entry_intents, {})
            self.assertEqual(len(ex2.cancel_calls), 1)
            self.assertGreaterEqual(len(ex2.unwind_calls), 1)
            self.assertEqual(ex2.unwind_calls[0]["token_id"], "Y_TOK")
            self.assertEqual(len(res_1leg.get("closed", [])), 1)
        finally:
            h.cleanup()
            h2.cleanup()

    def test_04_tighter_qmin_offset_avoids_plus1_pushout_and_keeps_postonly_floor(self):
        yb = _mk_book("Y", [(0.49, 250.0), (0.48, 250.0)], [(0.51, 250.0), (0.52, 250.0)])
        nb = _mk_book("N", [(0.49, 250.0), (0.48, 250.0)], [(0.51, 250.0), (0.52, 250.0)])
        f0 = FeeScheduleSpec(rate=0.0, exponent=1.0)

        ev_legacy = evaluate_lp_reward_and_rebate_market(
            market_id="M1", condition_id="C1",
            yes_book=yb, no_book=nb,
            fee_spec=f0,
            daily_pool_usd=50.0, rewards_min_size=10.0, rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=0.0,
            enable_tight_qmin_offset=False, quote_mode="SPLIT_SELL",
        )
        ev_tight_sb = evaluate_lp_reward_and_rebate_market(
            market_id="M1", condition_id="C1",
            yes_book=yb, no_book=nb,
            fee_spec=f0,
            daily_pool_usd=50.0, rewards_min_size=10.0, rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True, quote_mode="SPLIT_SELL",
        )
        ev_tight_db = evaluate_lp_reward_and_rebate_market(
            market_id="M1", condition_id="C1",
            yes_book=yb, no_book=nb,
            fee_spec=f0,
            daily_pool_usd=50.0, rewards_min_size=10.0, rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
        )
        self.assertIsNotNone(ev_legacy)
        self.assertIsNotNone(ev_tight_sb)
        self.assertIsNotNone(ev_tight_db)
        # On 0.49/0.51 book, legacy pushes asks +1 tick (0.52 -> 0.53); tight Q_min keeps EV-optimal tighter offset
        self.assertGreater(ev_tight_sb.our_q_min_score, ev_legacy.our_q_min_score)
        self.assertGreater(ev_tight_db.our_q_min_score, ev_legacy.our_q_min_score)
        self.assertLessEqual(ev_tight_db.recommended_bid_px + ev_tight_db.recommended_bid_no_px, 0.98 + 1e-9)
        self.assertGreater(ev_tight_db.alpha_q_factor, 0.0)
        self.assertGreater(ev_tight_db.k_eff, 0.0)

    def test_05_kkt_concave_allocation_respects_r2_caps_and_beats_naive_single_pool(self):
        pools = [
            {
                "market_id": "P_STRONG_A", "daily_pool_usd": 60.0,
                "alpha_q_factor": 0.44, "competing_pool_q_upper_bound": 22.0,
                "rewards_min_size": 10.0, "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.01, "cluster_key": "CAT_WEATHER_CHI",
            },
            {
                "market_id": "P_STRONG_B", "daily_pool_usd": 45.0,
                "alpha_q_factor": 0.44, "competing_pool_q_upper_bound": 18.0,
                "rewards_min_size": 10.0, "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.01, "cluster_key": "CAT_WEATHER_NYC",
            },
            {
                "market_id": "P_SAME_CLUSTER", "daily_pool_usd": 55.0,
                "alpha_q_factor": 0.44, "competing_pool_q_upper_bound": 15.0,
                "rewards_min_size": 10.0, "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.01, "cluster_key": "CAT_WEATHER_NYC",
            },
            {
                "market_id": "P_HIGH_SCRATCH", "daily_pool_usd": 80.0,
                "alpha_q_factor": 0.50, "competing_pool_q_upper_bound": 10.0,
                "rewards_min_size": 10.0, "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.25, "cluster_key": "CAT_WEATHER_LON",
            },
        ]
        res = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=4,
            max_slot_usd=25.0,
            max_total_usd=131.97,
            max_cluster_usd=39.59,  # 15% of $263.94
            max_scratch_usd=1.50,
        )
        allocs = res["allocations"]
        self.assertLessEqual(len(allocs), 4)
        self.assertLessEqual(res["total_allocated_usd"], 131.97 + 1e-6)
        by_cl: Dict[str, float] = {}
        fl_map = {p["market_id"]: abs(min(0.0, float(p["worst_case_single_fill_pnl_per_share"]))) for p in pools}
        for a in allocs:
            self.assertLessEqual(a["capital_usd"], 25.0 + 1e-6)
            self.assertLessEqual(a["shares"] * fl_map[a["market_id"]], 1.50 + 1e-6)
            by_cl[a["cluster_key"]] = by_cl.get(a["cluster_key"], 0.0) + a["capital_usd"]
        for cl_usd in by_cl.values():
            self.assertLessEqual(cl_usd, 39.59 + 1e-6)
        # Concave multi-pool allocation beats concentrated single-pool allocation
        self.assertGreaterEqual(len(allocs), 2)
        self.assertGreater(res["total_expected_net_usd_day"], 0.0)

    def test_06_deep_clob_rewards_dollar_spread_normalization_and_gamma_hydration(self):
        pages = [
            {
                "next_cursor": "PAGE2",
                "data": [
                    {
                        "condition_id": "0xCID_DOLLAR_SP",
                        "rewards_min_size": 10.0,
                        "rewards_max_spread": 0.03,  # dollar spread -> must normalize to 3.0 cents!
                        "rewards_config": [{"rate_per_day": 45.0}],
                        "tokens": [{"token_id": "Y_D"}, {"token_id": "N_D"}],
                    }
                ],
            },
            {
                "next_cursor": "LTE=",
                "data": [
                    {
                        "condition_id": "0xCID_UNDER_FLOOR",
                        "rewards_min_size": 10.0,
                        "rewards_max_spread": 2.5,
                        "rewards_config": [{"rate_per_day": 8.0}],
                    }
                ],
            },
        ]
        cli = PublicPolymarketScannerClient()
        page_idx = {"i": 0}

        class _FakeHttpsConn:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, method, path, headers=None):
                pass

            def getresponse(self):
                return type("R", (), {"status": 200, "read": lambda s: b"{}"})()

            def close(self):
                pass

        def _fake_read_gzip(resp):
            idx = page_idx["i"]
            page_idx["i"] += 1
            return pages[idx] if idx < len(pages) else {"next_cursor": "LTE=", "data": []}

        with patch("src.polymarket_research.full_throttle_pipeline.http.client.HTTPSConnection", _FakeHttpsConn), patch.object(
            cli, "_read_gzip_json", side_effect=_fake_read_gzip
        ):
            rmap = cli.fetch_clob_active_rewards_map()
        self.assertIn("0xcid_dollar_sp", rmap)
        self.assertAlmostEqual(float(rmap["0xcid_dollar_sp"]["rewards_max_spread"]), 3.0, places=4)
        self.assertAlmostEqual(float(rmap["0xcid_dollar_sp"]["daily_pool_usd"]), 45.0, places=4)

        gamma_urls: List[str] = []
        now_f = 1_795_400_000.0
        deep_mkt = {
            "id": "MKT_DEEP_1",
            "conditionId": "0xcid_dollar_sp",
            "question": "Will Arsenal finish top 4 in the Premier League?",
            "slug": "arsenal-top-4-epl",
            "clobTokenIds": json.dumps(["Y_D", "N_D"]),
            "endDate": "2026-11-30T00:00:00Z",
            "active": True,
            "closed": False,
            "acceptingOrders": True,
            "enableOrderBook": True,
            "rewardsMinSize": 10.0,
            "rewardsMaxSpread": 0.03,
            "volume24hr": 150.0,
            "liquidityNum": 5000.0,
        }

        class _FakeUrlResp:
            def __init__(self, data):
                self._b = json.dumps(data).encode("utf-8")

            def read(self):
                return self._b

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_urlopen(req, timeout=8.0):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            gamma_urls.append(url)
            if "condition_ids=" in url:
                return _FakeUrlResp([deep_mkt])
            return _FakeUrlResp([])

        class _FakeRest:
            def fetch_clob_books_batched(self, toks):
                return (
                    {
                        "Y_D": {"bids": [{"price": "0.48", "size": "250"}, {"price": "0.47", "size": "250"}], "asks": [{"price": "0.52", "size": "250"}]},
                        "N_D": {"bids": [{"price": "0.48", "size": "250"}, {"price": "0.47", "size": "250"}], "asks": [{"price": "0.52", "size": "250"}]},
                    },
                    {},
                )

        rest = _FakeRest()
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            sup_evs, sup_bks = _fetch_supplementary_top_lp2a_reward_markets(
                rest,
                existing_books={},
                rewards_by_cond=rmap,
                max_tte_days=30.0,
                max_rewards_min_size=25.0,
                max_pages=1,
                max_top_markets=10,
                strict_calm_mode=True,
                enable_clob_rewards_deep_discovery=True,
                min_daily_pool_usd=18.0,
                now_ts=now_f,
            )
        self.assertTrue(any("condition_ids=" in u for u in gamma_urls))
        self.assertEqual(len(sup_evs), 1)
        self.assertEqual(sup_evs[0]["markets"][0]["id"], "MKT_DEEP_1")
        self.assertAlmostEqual(float(sup_evs[0]["markets"][0]["rewardsMaxSpread"]), 3.0, places=4)

        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "lp_cands.json"
            exported = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                sup_evs,
                sup_bks,
                out_path=out_p,
                rewards_by_cond=rmap,
                allow_managed_faml=True,
                strict_calm_mode=True,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                now_ts=now_f,
            )
            doc_exp = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertGreaterEqual(int(exported.get("candidates_exported") or len(doc_exp.get("candidates") or [])), 1)
            self.assertEqual(len(doc_exp["candidates"]), 1)
            row = doc_exp["candidates"][0]
            for k in ("bid_yes_px", "bid_no_px", "bid_sum", "alpha_q_factor", "k_eff"):
                self.assertIn(k, row)
                self.assertGreater(float(row[k]), 0.0)
            self.assertLessEqual(float(row["bid_sum"]), 0.98 + 1e-9)

            # Fast-refresher also hydrates deep condition_ids outside top-1000 volume rank
            with patch(
                "urllib.request.urlopen", side_effect=_fake_urlopen
            ), patch.object(
                PublicPolymarketScannerClient, "fetch_clob_active_rewards_map", return_value=rmap
            ), patch.object(
                PublicPolymarketScannerClient,
                "fetch_clob_books_batched",
                side_effect=lambda toks: rest.fetch_clob_books_batched(toks),
            ):
                refresh_v8_lp_cover_floor_candidates_fast(
                    out_path=out_p,
                    strict_calm_mode=True,
                    enable_tight_qmin_offset=True,
                    enable_clob_rewards_deep_discovery=True,
                    quote_mode="DUAL_BUY",
                    min_daily_pool_usd=18.0,
                    block_weather_markets=False,
                    block_domain_a_jump_markets=False,
                    defensive_behind_l1_ticks=0,
                    min_bid_wall_3c_shares=100.0,
                    enable_inventory_bleed_shield=False,
                    now_ts=now_f,
                )
            doc_fast = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertTrue(any(c["market_id"] == "MKT_DEEP_1" for c in doc_fast["candidates"]))

    def test_07_strict_calm_cliff_crypto_exclusion_and_fee_enabled_full_fee_floor(self):
        # Short-TTE crypto & pop-culture release/IPO cliff patterns blocked under strict_calm_mode=True
        blk_btc5m, rsn_btc, _ = classify_lp2a_catalyst_and_cluster(
            "Bitcoin Up or Down - Nov 23, 5:15PM-5:20PM ET", "btc-updown-5m", rem_tte_sec=300.0, strict_calm_mode=True
        )
        self.assertTrue(blk_btc5m)
        self.assertIn("STRICT_CALM", rsn_btc)

        blk_cliff, _, _ = classify_lp2a_catalyst_and_cluster(
            "Will GTA VI trailer release date be announced before Dec 1?", "gta-vi-release-date", strict_calm_mode=True
        )
        self.assertTrue(blk_cliff)

        blk_box, _, _ = classify_lp2a_catalyst_and_cluster(
            "Opening weekend box office gross over $120M?", "opening-weekend-box-office", strict_calm_mode=True
        )
        self.assertTrue(blk_box)

        blk_calm, _, cl_calm = classify_lp2a_catalyst_and_cluster(
            "Will the highest temperature in NYC be 42F on Dec 15?", "nyc-temp-dec15", strict_calm_mode=True
        )
        self.assertFalse(blk_calm)
        self.assertEqual(cl_calm, "CAT_WEATHER_NYC")

        # Fee-enabled calm market must clear FULL-fee unwind floor with 0 unearned rebate credit!
        yb = _mk_book("YF", [(0.48, 25.0)], [(0.52, 25.0)])
        nb = _mk_book("NF", [(0.48, 25.0)], [(0.52, 25.0)])
        ev_high_fee = evaluate_lp_reward_and_rebate_market(
            market_id="M_FEE_HIGH", condition_id="C_FEE",
            yes_book=yb, no_book=nb,
            fee_spec=FeeScheduleSpec(fees_enabled=True, rate=0.072, exponent=1.0, rebate_rate=0.50),
            daily_pool_usd=50.0, rewards_min_size=10.0, rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
        )
        self.assertIsNotNone(ev_high_fee)
        # 7.2% * 0.48 = ~0.03456/sh taker fee on 1-leg unwind -> worst_case_single_fill_pnl_per_share < -0.015 (even with 50% rebate!)
        self.assertLess(float(ev_high_fee.worst_case_single_fill_pnl_per_share), -0.015)
        self.assertFalse(ev_high_fee.live_riskless_eligible)

        # With lower fee clearing -0.015 floor -> eligible under managed floor
        ev_low_fee = evaluate_lp_reward_and_rebate_market(
            market_id="M_FEE_LOW", condition_id="C_FEE2",
            yes_book=yb, no_book=nb,
            fee_spec=FeeScheduleSpec(fees_enabled=True, rate=0.002, exponent=1.0, rebate_rate=0.20),
            daily_pool_usd=50.0, rewards_min_size=10.0, rewards_max_spread_cents=3.0,
            min_live_cover_floor_per_share=-0.015,
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
        )
        self.assertIsNotNone(ev_low_fee)
        self.assertGreaterEqual(float(ev_low_fee.worst_case_single_fill_pnl_per_share), -0.015)

    def test_08_governance_parity_r2_limits_and_lp2b_excluded(self):
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        def_rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]

        # Exact key parity between JSON and DEFAULT_HOLISTIC_CONFIG
        self.assertEqual(set(rb.keys()), set(def_rb.keys()))
        for k in (
            "v8_lp_2a_quote_mode",
            "v8_lp_2a_enable_tight_qmin_offset",
            "v8_lp_2a_enable_concave_kkt_allocation",
            "v8_lp_2a_enable_clob_rewards_deep_discovery",
        ):
            self.assertIn(k, rb)
            self.assertIn(k, def_rb)

        # R2 invariants & standalone 20% maker rebate / D1_REBATE_MACHINE_GUN exclusion intact
        self.assertEqual(rb["v8_lp_2a_quote_mode"], "DUAL_BUY")
        self.assertTrue(rb["v8_lp_2a_strict_calm_mode"])
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_daily_pool_usd"]), 12.0)
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_est_daily_yield_usd"]), 0.20)
        self.assertLessEqual(float(rb["v8_lp_2a_min_est_daily_yield_usd"]), 0.75)
        self.assertLessEqual(float(rb["v8_lp_2a_max_slot_usd"]), 40.0)
        self.assertLessEqual(int(rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertLessEqual(float(rb["v8_lp_2a_max_total_nav_pct"]), 0.75)
        self.assertLessEqual(float(rb["v8_lp_2a_max_cluster_nav_pct"]), 0.15)
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_entry_midpoint"]), 0.15)
        self.assertLessEqual(float(rb["v8_lp_2a_max_entry_midpoint"]), 0.85)
        self.assertGreaterEqual(float(rb["v8_lp_2a_exit_min_midpoint"]), 0.11)
        self.assertLessEqual(float(rb["v8_lp_2a_exit_max_midpoint"]), 0.89)
        self.assertFalse(bool(rb["enable_d1_rebate_maker_canary"]))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), {"riskless_boxes": dict(rb)})
        self.assertEqual(merged["riskless_boxes"]["v8_lp_2a_quote_mode"], "DUAL_BUY")
        with self.assertRaises(ValueError):
            _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), {"riskless_boxes": {"v8_lp_2a_quote_mode": "BAD_MODE"}})

    def test_09_reconcile_with_exchange_preserves_dual_buy_intents_and_saves_summary(self):
        now_f = 1_795_410_000.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
            ex.is_authenticated = True
            ex.get_conditional_balance = lambda _tok: 0.0
            ex.rebuild_reservations_from_exchange = lambda _oo: True
            books = {
                "Y_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
                "N_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            }
            cand = {
                "market_id": "MKT_REC_1",
                "condition_id": "0xCOND_REC",
                "yes_token_id": "Y_TOK",
                "no_token_id": "N_TOK",
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_B",
                "daily_pool_usd": 45.0,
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
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "v8_lp_2a_quote_mode": "DUAL_BUY",
                "v8_lp_2a_enable_tight_qmin_offset": True,
                "v8_lp_2a_strict_calm_mode": True,
                "v8_lp_2a_min_daily_pool_usd": 18.0,
                "v8_lp_2a_max_slot_usd": 25.0,
                "v8_lp_2a_max_concurrent_slots": 4,
                "v8_lp_2a_max_total_nav_pct": 0.50,
                "v8_lp_2a_enable_domain_a_jump_filter": False,
                "v8_lp_2a_defensive_behind_l1_ticks": 0,
                "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
            }
            with (
                patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "live_harvester_state.json"),
            ):
                h = PolymarketLiveHarvester(dry_run=True, ticket_notional=10.0)
            h.dry_run = False
            h.state_file = tmp_p / "live_harvester_state.json"
            h.trades_log = tmp_p / "trades.jsonl"
            h.executor = ex
            h.live_executor = ex
            h._last_known_collateral = 263.94
            h.live_bankroll = 263.94
            h._ws_books = dict(books)
            h._v8_lp_2a_books = dict(books)
            h._get_live_order_book = lambda tid: h._ws_books.get(tid)
            h._riskless_boxes_cfg = dict(cfg)
            h.config = {"riskless_boxes": dict(cfg)}
            h._v8_lp_2a_candidates_path = tmp_p / "v8_lp_cands.json"
            h._v8_lp_2a_candidates_path.write_text(
                json.dumps({"generated_ts": now_f, "candidates": [cand]}),
                encoding="utf-8",
            )
            ex.books = dict(books)

            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIsNotNone(res.get("entered"))
            self.assertEqual(len(h.pending_entry_intents), 2)
            # Verify save_state persists lp2a_runtime_summary
            saved_doc = json.loads(h.state_file.read_text(encoding="utf-8"))
            self.assertIsInstance(saved_doc.get("lp2a_runtime_summary"), dict)
            self.assertEqual(saved_doc["lp2a_runtime_summary"].get("quote_mode"), "DUAL_BUY")

            # Case A: 0-fill restart with an unrelated orphan order -> keeps BUY_1/BUY_2, cancels only ORPHAN_KILL, risk_halt == False
            ex.order_statuses["ORPHAN_KILL"] = {"status": "LIVE", "matched": 0.0, "is_open": True}
            h.reconcile_with_exchange()
            self.assertEqual(len(h.pending_entry_intents), 2)
            self.assertEqual(h.active_positions, {})
            self.assertFalse(h.risk_halt)
            self.assertEqual(h.global_halt_reasons, [])
            self.assertEqual([c[0] for c in ex.cancel_calls], ["ORPHAN_KILL"])

            # Case B: BUY_1 filled during restart -> reconcile_with_exchange preserves intents with risk_halt == False; next tick unwinds cleanly
            ex.order_statuses.pop("ORPHAN_KILL", None)
            ex.cancel_calls.clear()
            yes_iv = next(iv for iv in h.pending_entry_intents.values() if iv["outcome"] == "YES")
            ex.order_statuses[yes_iv["order_id"]] = {"status": "MATCHED", "matched": float(yes_iv["entry_shares"]), "is_open": False}
            h.reconcile_with_exchange()
            self.assertEqual(len(h.pending_entry_intents), 2)
            self.assertEqual(h.active_positions, {})
            self.assertFalse(h.risk_halt)
            self.assertEqual(h.global_halt_reasons, [])
            self.assertEqual(ex.cancel_calls, [])

            h._v8_lp_2a_candidates_path.write_text(
                json.dumps({"generated_ts": now_f + 5.0, "candidates": []}),
                encoding="utf-8",
            )
            res_next = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 5.0)
            self.assertEqual(len(res_next.get("closed", [])), 1)
            self.assertEqual(h.pending_entry_intents, {})
            self.assertEqual(h.active_positions, {})

    def test_10_dual_buy_capital_reservation_ledger_1x_parity(self):
        now_f = 1_795_420_000.0
        ex = _FakeDualBuyExecutor(collat=100.0, rl_defer=False)
        books = {
            "Y_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cand = {
            "market_id": "MKT_LEDGER_1",
            "condition_id": "0xCOND_LDG",
            "yes_token_id": "Y_TOK",
            "no_token_id": "N_TOK",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
            "daily_pool_usd": 45.0,
            "rewards_min_size": 10.0,
            "rewards_max_spread_cents": 3.0,
            "our_quote_shares": 22.0,
            "end_ts": now_f + 86400.0 * 5.0,
            "question": "Will Arsenal finish top 4 in the Premier League?",
            "slug": "arsenal-top-4-epl",
            "rest_book_fresh": True,
        }
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 18.0,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand], books=books, now_ts=now_f)
        try:
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            entered = res.get("entered")
            self.assertIsNotNone(entered)
            ledger = sync_harvester_capital_reservation_ledger(h, now_ts=now_f + 1.0)
            self.assertAlmostEqual(
                float(ledger.total_reserved_cash_usd),
                float(entered["notional_usd"]),
                places=4,
            )
            active_recs = [r for r in ledger._records.values() if float(r.reserved_cash_usd) > 0.0]
            self.assertEqual(len(active_recs), 2)
            self.assertEqual(getattr(h, "_inflight_candidate_reservations", set()), set())
        finally:
            h.cleanup()

    def test_11_dual_buy_sub_1_share_dust_closes_without_unwind_spam_and_sets_both_est(self):
        now_f = 1_795_430_000.0
        ex = _FakeDualBuyExecutor(collat=263.94, rl_defer=False)
        orig_unwind = ex.execute_unwind_order

        def _realistic_unwind(token_id: str, *, size: float, side: str = "SELL", min_price: float = 0.0, neg_risk: bool = False, strict_fok: bool = True):
            if float(size) < 1.0:
                ex.unwind_calls.append({"token_id": token_id, "size": size, "side": side, "min_price": min_price, "strict_fok": strict_fok})
                return {"success": False, "matched_size": 0.0, "error": "HTTP_400_MIN_SIZE_1_SHARE"}
            return orig_unwind(token_id, size=size, side=side, min_price=min_price, neg_risk=neg_risk, strict_fok=strict_fok)

        ex.execute_unwind_order = _realistic_unwind
        books = {
            "Y_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
            "N_TOK": {"best_bid": 0.48, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 250.0}, {"price": 0.47, "size": 250.0}], "asks": [{"price": 0.52, "size": 250.0}]},
        }
        cand = {
            "market_id": "MKT_DUST_1",
            "condition_id": "0xCOND_DST",
            "yes_token_id": "Y_TOK",
            "no_token_id": "N_TOK",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_B",
            "daily_pool_usd": 45.0,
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
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_block_weather_markets": False,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_daily_pool_usd": 18.0,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_concurrent_slots": 4,
            "v8_lp_2a_max_total_nav_pct": 0.50,
        }
        h = _DummyHarvester(ex, cfg=cfg, cands=[cand], books=books, now_ts=now_f)
        try:
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            # First tick with 0 fills must populate _lp2a_live_est_daily_usd on BOTH YES and NO legs
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 1.0)
            for iv in h.pending_entry_intents.values():
                self.assertIsNotNone(iv.get("_lp2a_live_est_daily_usd"))
                self.assertGreater(float(iv["_lp2a_live_est_daily_usd"]), 0.0)

            # Simulate sub-1-share partial BUY fill (0.5sh YES, 0sh NO)
            yes_iv = next(iv for iv in h.pending_entry_intents.values() if iv["outcome"] == "YES")
            ex.order_statuses[yes_iv["order_id"]] = {"status": "LIVE", "matched": 0.5, "is_open": True}
            h.set_candidates([], now_ts=now_f + 5.0)
            res_dust = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 5.0)
            self.assertEqual(h.active_positions, {})
            self.assertEqual(h.pending_entry_intents, {})
            self.assertEqual(ex.unwind_calls, [])
            self.assertTrue(any(c.get("close_reason") == "LP_2A_UNWOUND_DUST_RESIDUAL_CLOSED" for c in res_dust.get("closed", [])))
            # Subsequent tick causes 0 repeat unwind calls
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 10.0)
            self.assertEqual(ex.unwind_calls, [])
        finally:
            h.cleanup()

    def test_12_tight_qmin_049_051_deep_l1_exports_without_deadzone_drop(self):
        now_f = 1_795_440_000.0
        ev = {
            "id": "EV_CALM_049_051",
            "title": "Will Arsenal finish top 4?",
            "markets": [
                {
                    "id": "MKT_049_051",
                    "conditionId": "0xCID_049_051",
                    "question": "Will Arsenal finish top 4 in the Premier League?",
                    "slug": "arsenal-top-4-epl",
                    "clobTokenIds": json.dumps(["Y_49_51", "N_49_51"]),
                    "endDate": "2026-11-30T00:00:00Z",
                    "active": True,
                    "closed": False,
                    "acceptingOrders": True,
                    "enableOrderBook": True,
                    "rewardsMinSize": 10.0,
                    "rewardsMaxSpread": 3.0,
                    "volume24hr": 1500.0,
                }
            ],
        }
        bks = {
            "Y_49_51": InstrumentOrderBook.from_raw(
                "Y_49_51",
                {"bids": [{"price": "0.49", "size": "250"}], "asks": [{"price": "0.51", "size": "250"}]},
                market_id="MKT_049_051",
                condition_id="0xCID_049_051",
                outcome_label="Yes",
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
            "N_49_51": InstrumentOrderBook.from_raw(
                "N_49_51",
                {"bids": [{"price": "0.49", "size": "250"}], "asks": [{"price": "0.51", "size": "250"}]},
                market_id="MKT_049_051",
                condition_id="0xCID_049_051",
                outcome_label="No",
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
        }
        rmap = {"0xcid_049_051": {"daily_pool_usd": 50.0, "rewards_min_size": 10.0, "rewards_max_spread": 3.0}}
        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "lp_049_051.json"
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                [ev],
                bks,
                out_path=out_p,
                rewards_by_cond=rmap,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.015,
                strict_calm_mode=True,
                min_entry_midpoint=0.22,
                max_entry_midpoint=0.78,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                now_ts=now_f,
            )
            doc = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(len(doc["candidates"]), 1)
            self.assertEqual(doc["candidates"][0]["market_id"], "MKT_049_051")
            self.assertEqual(int((res.get("skipped_by_reason") or {}).get("BELOW_MIN_1LEG_UNWIND_FLOOR", 0)), 0)

    def test_13_kkt_cluster_aware_top10_pruning_preserves_non_monopoly_clusters(self):
        pools = []
        for i in range(10):
            pools.append(
                {
                    "market_id": f"NYC_{i}",
                    "daily_pool_usd": 91.0 + i,
                    "alpha_q_factor": 0.44,
                    "competing_pool_q_upper_bound": 5.0,
                    "rewards_min_size": 10.0,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.0,
                    "cluster_key": "CAT_WEATHER_NYC",
                }
            )
        for j in range(3):
            pools.append(
                {
                    "market_id": f"LON_{j}",
                    "daily_pool_usd": 45.0,
                    "alpha_q_factor": 0.44,
                    "competing_pool_q_upper_bound": 5.0,
                    "rewards_min_size": 10.0,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.0,
                    "cluster_key": f"CAT_WEATHER_LON_{j}",
                }
            )
        res = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=4,
            max_slot_usd=25.0,
            max_total_usd=100.0,
            max_cluster_usd=39.59,
            max_scratch_usd=1.50,
        )
        self.assertEqual(res["slots_allocated"], 4)
        self.assertGreater(res["total_expected_net_usd_day"], 150.0)
        lon_allocs = [a for a in res["allocations"] if a["cluster_key"].startswith("CAT_WEATHER_LON_")]
        self.assertGreaterEqual(len(lon_allocs), 1)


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
