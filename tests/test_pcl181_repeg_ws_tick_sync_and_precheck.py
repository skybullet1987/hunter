#!/usr/bin/env python3
"""
Hermetic Regression Suite for PCL-181 (Live Runtime Fix — Stale Sub-Cent WS Tick Sync & Pre-Spawn Precheck):
  1. `_is_sll_verified_subcent_001_grid` does NOT allow stale pre-flip `leg_a_ws_tick_size=0.01` /
     `tick_size=0.01` / `minimum_tick_size="0.01"` metadata to poison a verified sub-cent repeg
     (`_subcent_outbid_verified=True` + `leg_a_tick_size=0.001`), while preserving strict fail-closed
     rejection when `_subcent_outbid_verified` is absent, `leg_a_tick_size=0.01`, or a `CLOB-400`
     coarse `0.01` tick pin is active.
  2. `resolve_sll_effective_max_bid_px` & `compute_ws_precheck_effective_max_bid_px` unlock `$0.999`
     on verified `<= 60m` `SP4`/`MKR_LOCK1`/`BOND1` sub-cent repegs even if stale `0.01` fields
     were present, while maintaining the `0.998` fence on `> 60m` markets and integer-grid books.
  3. `check_ws_precheck_dust_outbid_impl` reads live WS BBO/depth FIRST and infers `tick_size_hint=0.001`
     ONLY when NOT coarse-pinned AND genuine sub-cent `>= 0.96` resting bid depth exceeds `$15`,
     eliminating `BOND1_OUTBID_ABOVE_CAP:0.9990>0.9980` aborts on flipped `0.001` books while
     rejecting integer-grid stale CDN metadata and `CLOB-400` coarse pins.
  4. End-to-end `_execute_live_maker_anchor_box_task` -> `_repost_outbid_bond1` ->
     `check_ws_precheck_dust_outbid_impl` -> 2nd-pass `_execute_live_maker_anchor_box_task` reproduces
     and fixes the `7817173` (`SP4` NBA Q1) `$0.992 -> $0.998 outbid -> $0.999` repeg sequence,
     syncing `leg_a_ws_tick_size=0.001`, stripping stale `tick_size`/`minimum_tick_size`, and resting
     at `$0.9990` without the 3ms post-repeg abort; also verifies `CLOB-400` pin cleanup.
  5. Registry parity checks (`DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`,
     `HARVESTER_TEST_MODULES`, pure Unix LF line endings).
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
import tempfile
import time
import types
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import src.polymarket_research.polymarket_live_harvester as plh
from scripts.bundle_polymarket_full_codebase import HARVESTER_TEST_MODULES
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _is_sll_verified_subcent_001_grid,
    check_ws_precheck_dust_outbid_impl,
    compute_ws_precheck_effective_max_bid_px,
    eval_sll_fresh_book_and_peg,
    resolve_sll_effective_max_bid_px,
)

_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    _PM_DATA_ISO = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


class _DummyExecutorPCL181:
    def __init__(self, book_fn, *, now_ts: float, collat: float = 114.84) -> None:
        self.dry_run = False
        self.auth_mode = "LIVE"
        self.signature_type = 3
        self.client = object()
        self._book_fn = book_fn
        self._now_ts = float(now_ts)
        self._collat = float(collat)
        self.posted_orders: List[Dict[str, Any]] = []
        self.canceled_orders: List[str] = []
        self._fee_cache: Dict[str, tuple[float, float]] = {}
        self._tick_size_cache: Dict[str, float] = {}
        self._enforced_tick_override_until: Dict[str, tuple[float, float]] = {}
        self._neg_risk_cache: Dict[str, bool] = {}
        self._phase = {"posted": 0, "canceled": 0}
        self._oid_seq = 0

    def get_collateral_balance(self) -> float:
        return float(self._collat)

    def invalidate_collateral_cache(self) -> None:
        return None

    def get_relayer_daily_entry_remaining(self) -> int:
        return 25

    def has_merge_wallet_capability(self) -> bool:
        return True

    def has_active_coarse_01_tick_override(self, token_id: str) -> bool:
        entry = self._enforced_tick_override_until.get(str(token_id or ""))
        if not entry:
            return False
        tk, exp = entry
        return abs(float(tk) - 0.01) < 1e-9 and time.monotonic() < float(exp)

    def get_token_balance(self, token_id: str) -> float:
        return 0.0

    def get_token_neg_risk(self, token_id: str, hint: Any = None) -> bool:
        if isinstance(hint, bool):
            self._neg_risk_cache[str(token_id)] = hint
        return bool(self._neg_risk_cache.get(str(token_id), False))

    def get_token_fee_rate_and_exponent(self, token_id: str, force_refresh: bool = False) -> tuple[float, float]:
        return (0.0, 1.0)

    def prewarm_token_market_cache(self, *args: Any, **kwargs: Any) -> None:
        return None

    def set_token_order_version(self, token_id: str, version: int) -> None:
        return None

    def get_token_tick_size(self, token_id: str, price_hint: Optional[float] = None) -> float:
        tok = str(token_id or "")
        if self.has_active_coarse_01_tick_override(tok):
            return 0.01
        bk = self._book_fn(tok, self._phase)
        raw = bk.get("minimum_tick_size") or bk.get("tick_size")
        if raw is not None:
            return float(raw)
        bids = bk.get("bids") or []
        for lv in bids:
            px = float(lv["price"] if isinstance(lv, dict) else lv[0])
            if abs(round(px * 100.0) - px * 100.0) > 1e-6:
                return 0.001
        return 0.01

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return dict(self._book_fn(str(token_id), self._phase))

    def get_market_books_batch(self, token_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        return {str(t): self.get_market_book(str(t)) for t in token_ids}

    async def get_market_books_batch_async(self, token_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        return self.get_market_books_batch(token_ids)

    def post_maker_entry_order(
        self,
        *,
        token_id: str,
        price: float,
        notional_usd: float,
        side: str = "BUY",
        neg_risk: Any = None,
        min_price_floor: Any = None,
        max_price_ceiling: Any = None,
        sleeve_source: str = "",
        **kwargs: Any,
    ) -> Dict[str, Any]:
        if max_price_ceiling is not None and float(price) > float(max_price_ceiling) + 1e-9:
            return {
                "success": False,
                "executed": False,
                "error": f"MAKER_ENTRY_PRICE_OUT_OF_BOUNDS ({float(price):.4f})",
            }
        self._oid_seq += 1
        self._phase["posted"] += 1
        oid = f"oid_{self._oid_seq}"
        eff_tk = self.get_token_tick_size(token_id, price_hint=price)
        rec = {
            "order_id": oid,
            "token_id": str(token_id),
            "side": str(side),
            "price": float(price),
            "notional_usd": float(notional_usd),
            "tick_size": eff_tk,
            "max_price_ceiling": max_price_ceiling,
            "post_only": True,
        }
        self.posted_orders.append(rec)
        return {"success": True, "executed": True, "orderID": oid, "price": float(price), "tick_size": eff_tk, "status": "LIVE"}

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        self._phase["canceled"] += 1
        self.canceled_orders.append(str(order_id))
        return {"is_canceled": True, "orderID": str(order_id)}

    def get_order_fill_summary(self, order_id: str, token_id: str = "") -> Dict[str, Any]:
        return {"matched": 0.0, "avg_price": 0.0, "cash": 0.0, "status": "CANCELED"}


def _make_harvester_pcl181(executor: _DummyExecutorPCL181, now_ts: float) -> PolymarketLiveHarvester:
    hv = object.__new__(PolymarketLiveHarvester)
    hv.dry_run = False
    hv.holistic_v5_live_mode = True
    hv._startup_reconciled = True
    hv._shutdown_requested = False
    hv._last_known_collateral = float(executor._collat)
    hv.live_bankroll = float(executor._collat)
    hv.reconciled_nav_usd = 126.11
    hv.total_account_equity = 133.15
    hv.max_exposure = 126.11
    hv.active_positions = {}
    hv.closed_positions = []
    hv.pending_entry_intents = {}
    hv._grad_tourn_open_positions = {}
    hv._grad_tourn_active_quotes = {}
    hv._prepost_sll_reserved_usd = {}
    hv._prepost_sll_events = {}
    hv._prepost_sll_markets = {}
    hv._maker_anchor_preempt_events = {}
    hv._maker_anchor_preempt_reasons = {}
    hv._d1_async_reserved_usd = 0.0
    hv._d1_retry_cooldown_until = {}
    hv._d1_last_emit_exec_ts = {}
    hv._last_sll_post_ts = 0.0
    hv._d1_grad_cache = (now_ts, {}, {})
    hv._a124_lkg_grad_snapshot = (now_ts, {}, {})
    hv._state_save_lock = PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK
    hv.executor = executor
    hv.risk_config = {
        "d1_max_box_cost_net": 0.999,
        "d1_min_depth_mult_gate": 2.25,
        "standing_r0_live_promotion_authorized": True,
        "bond1_max_resting_bid_px": 0.998,
        "bond1_postonly_maker_fast_clinch_max_bid_px": 0.999,
        "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
        "bond1_fast_clinch_max_lockup_sec": 14400.0,
        "bond1_maker_ttl_sec": 60.0,
        "bond1_maker_max_keep_sec": 60.0,
    }
    hv._is_v5_unleashed_active = lambda: True
    hv._is_d1_box_halted = lambda: False
    hv._global_halt_reasons = lambda: []
    hv._reconciling_market_ids = lambda: set()
    hv._active_box_ids = lambda: set()
    hv._risk_bearing_positions = lambda: []
    hv._has_recent_asset_legging_cooldown = lambda asset, ts: False
    hv.save_state = lambda: None

    async def _save_async() -> None:
        return None

    hv.save_state_async = _save_async
    hv._pos_market_ws = types.SimpleNamespace(
        is_healthy=lambda: True,
        get_l1_bbo=lambda tok, max_age_sec=1.5: None,
        get_book=lambda tok, max_age_sec=1.5: executor.get_market_book(tok),
        get_tick_size=lambda tok: executor.get_token_tick_size(tok),
        set_desired_tokens=lambda toks: None,
    )
    hv._pos_user_ws = types.SimpleNamespace(
        is_healthy=lambda: False,
        get_order=lambda oid: None,
    )
    hv._ws_l1_poll_interval = 0.01
    hv._test_maker_keep_sec = 1.0
    hv._spawned_cands: List[Dict[str, Any]] = []

    def _capture_spawn(c: Dict[str, Any]) -> bool:
        hv._spawned_cands.append(dict(c))
        return True

    hv._spawn_live_maker_anchor_box_task = _capture_spawn
    return hv


class TestPCL181RepegWsTickSyncAndPrecheck(unittest.TestCase):
    def test_01_is_sll_verified_subcent_001_grid_ignores_stale_ws_tick_only_when_verified(self) -> None:
        now_ts = 1_797_400_000.0
        tok_a = "7817173_win"
        # Stale CDN 0.001 + fresh WS 0.01 on unverified candidate MUST still veto
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {"leg_a_token_id": tok_a, "leg_a_tick_size": 0.001, "leg_a_ws_tick_size": 0.01}
            )
        )
        # Verified live sub-cent repeg with stale leftover leg_a_ws_tick_size/tick_size/minimum_tick_size=0.01 unlocks True
        self.assertTrue(
            _is_sll_verified_subcent_001_grid(
                {
                    "leg_a_token_id": tok_a,
                    "leg_a_tick_size": 0.001,
                    "leg_a_ws_tick_size": 0.01,
                    "tick_size": 0.01,
                    "minimum_tick_size": "0.01",
                    "_subcent_outbid_verified": True,
                }
            )
        )
        # Explicit primary leg_a_tick_size=0.01 STILL fails closed even with _subcent_outbid_verified=True
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {
                    "leg_a_token_id": tok_a,
                    "leg_a_tick_size": 0.01,
                    "leg_a_ws_tick_size": 0.001,
                    "_subcent_outbid_verified": True,
                }
            )
        )
        # Coarse pins and active CLOB-400 executor overrides override unconditionally
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {
                    "leg_a_token_id": tok_a,
                    "leg_a_tick_size": 0.001,
                    "_subcent_outbid_verified": True,
                    "_coarse_01_tick_pinned": True,
                },
                tick_size_hint=0.001,
            )
        )
        ex_c400 = types.SimpleNamespace(
            _enforced_tick_override_until={tok_a: (0.01, time.monotonic() + 600.0)},
            has_active_coarse_01_tick_override=lambda t: t == tok_a,
        )
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {"leg_a_token_id": tok_a, "leg_a_tick_size": 0.001, "_subcent_outbid_verified": True},
                executor=ex_c400,
                tick_size_hint=0.001,
            )
        )
        # Live subcent hint works when not coarse-pinned, and 0.01 hint vetoes unconditionally
        self.assertTrue(
            _is_sll_verified_subcent_001_grid(
                {"leg_a_token_id": tok_a, "leg_a_tick_size": 0.01, "leg_a_ws_tick_size": 0.01},
                tick_size_hint=0.001,
            )
        )
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {"leg_a_token_id": tok_a, "leg_a_tick_size": 0.001, "_subcent_outbid_verified": True},
                tick_size_hint=0.01,
            )
        )
        # Gap A: Unverified stale CDN leg_a_tick_size=0.001 MUST NOT override explicit 0.01 inside ws_books
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {
                    "leg_a_token_id": tok_a,
                    "leg_a_tick_size": 0.001,
                    "ws_books": {tok_a: {"minimum_tick_size": "0.01", "bids": [{"price": 0.99, "size": 50.0}]}},
                }
            )
        )
        # Gap C: _subcent_outbid_verified=True WITHOUT leg_a_tick_size MUST NOT ignore leg_a_ws_tick_size=0.01
        self.assertFalse(
            _is_sll_verified_subcent_001_grid(
                {
                    "leg_a_token_id": tok_a,
                    "leg_a_ws_tick_size": 0.01,
                    "_subcent_outbid_verified": True,
                }
            )
        )

    def test_02_resolve_and_precheck_effective_max_unlock_0999_and_keep_guards(self) -> None:
        now_ts = 1_797_400_000.0
        rb = {
            "bond1_max_resting_bid_px": 0.998,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.999,
            "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        cand_sp4 = {
            "box_id": "R041_NBA_Q1_1482449_7817173_31055246_MKR",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "leg_a_token_id": "tok_7817173",
            "leg_a_market_id": "7817173",
            "expiry_ts": now_ts + 1800.0,
            "rem_sec": 1800.0,
            "p_model": 1.0,
            "max_box_cost_net": 0.999,
            "leg_a_tick_size": 0.001,
            "leg_a_ws_tick_size": 0.01,
            "_subcent_outbid_verified": True,
        }
        self.assertAlmostEqual(
            resolve_sll_effective_max_bid_px(
                cand_sp4,
                rb,
                sleeve_source="SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                rem_tte_sec=1800.0,
                collat_usd=114.84,
            ),
            0.999,
            places=4,
        )
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(
                cand_sp4, "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", rb, now_ts
            ),
            0.999,
            places=4,
        )
        # > 60m short-UMA fence intact
        cand_90m = dict(cand_sp4, expiry_ts=now_ts + 5400.0, rem_sec=5400.0)
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(
                cand_90m, "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", rb, now_ts
            ),
            0.998,
            places=4,
        )
        # Unverified stale-CDN metadata without live hint stays capped at 0.998
        cand_unver = dict(cand_sp4)
        cand_unver.pop("_subcent_outbid_verified", None)
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(
                cand_unver, "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", rb, now_ts
            ),
            0.998,
            places=4,
        )

    def test_03_check_ws_precheck_dust_outbid_infers_subcent_only_from_live_subcent_depth(self) -> None:
        now_ts = 1_797_400_000.0
        rb = {
            "bond1_max_resting_bid_px": 0.998,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.999,
            "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        cand_preflip = {
            "box_id": "R041_NBA_Q1_7817173",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "leg_a_token_id": "tok_7817173",
            "leg_a_market_id": "7817173",
            "expiry_ts": now_ts + 1800.0,
            "rem_sec": 1800.0,
            "p_model": 1.0,
            "max_box_cost_net": 0.999,
            "leg_a_tick_size": 0.01,
            "leg_a_ws_tick_size": 0.01,
        }
        retry_cd: Dict[str, float] = {}

        # Case A: Full WS book shows >$15 of sub-cent >=0.96 bids -> infers 0.001 and allows $0.999 without abort
        hv_book = types.SimpleNamespace(
            executor=types.SimpleNamespace(),
            _last_known_collateral=114.84,
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {
                    "bids": [{"price": 0.999, "size": 100.0}, {"price": 0.992, "size": 50.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                },
            ),
        )
        self.assertIsNone(
            check_ws_precheck_dust_outbid_impl(
                hv_book, dict(cand_preflip), "tok_7817173", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "DK_A", retry_cd, rb, now_ts
            )
        )
        self.assertNotIn("DK_A", retry_cd)

        # Case B: L1 BBO only fallback -> infers 0.001 when top_b_ws * size > $15 and sub-cent
        hv_l1 = types.SimpleNamespace(
            executor=types.SimpleNamespace(),
            _last_known_collateral=114.84,
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: (0.999, 100.0, 1.0, 50.0),
                get_book=lambda tok, max_age_sec=1.5: None,
            ),
        )
        self.assertIsNone(
            check_ws_precheck_dust_outbid_impl(
                hv_l1, dict(cand_preflip), "tok_7817173", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "DK_B", retry_cd, rb, now_ts
            )
        )
        self.assertNotIn("DK_B", retry_cd)

        # Case C: Active CLOB-400 pin blocks 0.001 inference -> rejects BOND1_OUTBID_ABOVE_CAP:0.9990>0.9980
        hv_pin = types.SimpleNamespace(
            executor=types.SimpleNamespace(
                _enforced_tick_override_until={"tok_7817173": (0.01, time.monotonic() + 600.0)},
                has_active_coarse_01_tick_override=lambda t: t == "tok_7817173",
            ),
            _last_known_collateral=114.84,
            _pos_market_ws=hv_book._pos_market_ws,
        )
        rej_pin = check_ws_precheck_dust_outbid_impl(
            hv_pin, dict(cand_preflip), "tok_7817173", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "DK_C", retry_cd, rb, now_ts
        )
        self.assertIsNotNone(rej_pin)
        self.assertIn("BOND1_OUTBID_ABOVE_CAP:0.9990>0.9980", str(rej_pin.get("reason")))
        self.assertGreater(retry_cd.get("DK_C", 0.0), now_ts)

        # Case D: Integer-grid $0.99 book with stale CDN minimum_tick_size="0.001" MUST keep 0.998 ceiling (<= $15 subcent depth)
        hv_int = types.SimpleNamespace(
            executor=types.SimpleNamespace(),
            _last_known_collateral=114.84,
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {
                    "minimum_tick_size": "0.001",
                    "bids": [{"price": 0.99, "size": 100.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                },
            ),
        )
        cand_int = dict(cand_preflip, leg_a_tick_size=0.001, leg_a_ws_tick_size=0.01)
        self.assertIsNone(
            check_ws_precheck_dust_outbid_impl(
                hv_int, cand_int, "tok_7817173", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "DK_D", retry_cd, rb, now_ts
            )
        )
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_int, "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", rb, now_ts, harvester=hv_int),
            0.998,
            places=4,
        )

        # Case E: Explicit minimum_tick_size="0.01" on WS book blocks 0.001 inference even with residual sub-cent L2 depth
        hv_exp01 = types.SimpleNamespace(
            executor=types.SimpleNamespace(),
            _last_known_collateral=114.84,
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {
                    "minimum_tick_size": "0.01",
                    "bids": [{"price": 0.999, "size": 100.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                },
            ),
        )
        rej_exp01 = check_ws_precheck_dust_outbid_impl(
            hv_exp01, dict(cand_preflip), "tok_7817173", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "DK_E", retry_cd, rb, now_ts
        )
        self.assertIsNotNone(rej_exp01)
        self.assertIn("BOND1_OUTBID_ABOVE_CAP:0.9990>0.9980", str(rej_exp01.get("reason")))

        # Case F: >60m precheck NEVER mutates caller candidate_box["_idle_cash_parking"]
        cand_gt60 = dict(
            cand_preflip,
            expiry_ts=now_ts + 7200.0,
            rem_sec=7200.0,
            umaResolutionStatus="proposed",
        )
        hv_gt60 = types.SimpleNamespace(
            executor=types.SimpleNamespace(),
            _last_known_collateral=114.84,
            reconciled_nav_usd=126.11,
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {
                    "bids": [{"price": 0.992, "size": 50.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                    "minimum_tick_size": "0.001",
                },
            ),
        )
        check_ws_precheck_dust_outbid_impl(
            hv_gt60, cand_gt60, "tok_7817173", "BOND1_UMA_RESOLUTION_CARRY", "DK_F", retry_cd, rb, now_ts
        )
        self.assertNotIn("_idle_cash_parking", cand_gt60)

    def test_04_end_to_end_repost_outbid_to_0999_syncs_ws_tick_and_passes_precheck_without_abort(self) -> None:
        now_ts = time.time()
        tok_win = "7817173_win"
        tok_opp = "7817173_opp"

        def _book_sequence(tok: str, phase: Dict[str, int]) -> Dict[str, Any]:
            if tok == tok_opp:
                return {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
            if phase["posted"] == 0:
                return {
                    "bids": [{"price": 0.992, "size": 5.0}, {"price": 0.990, "size": 20.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                    "minimum_tick_size": "0.001",
                }
            if phase["canceled"] == 0:
                return {
                    "bids": [{"price": 0.998, "size": 200.0}, {"price": 0.992, "size": 5.0}],
                    "asks": [{"price": 1.0, "size": 50.0}],
                    "minimum_tick_size": "0.001",
                }
            return {
                "bids": [{"price": 0.998, "size": 200.0}, {"price": 0.992, "size": 5.0}],
                "asks": [{"price": 1.0, "size": 50.0}],
                "minimum_tick_size": "0.001",
            }

        ex = _DummyExecutorPCL181(_book_sequence, now_ts=now_ts, collat=114.84)
        hv = _make_harvester_pcl181(ex, now_ts)
        cand_initial: Dict[str, Any] = {
            "box_id": "R041_NBA_Q1_1482449_7817173_31055246_MKR",
            "dedupe_key": "R041_7817173",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "NBA",
            "event_id": "1482449",
            "title": "NBA Q1 7817173",
            "expiry_ts": now_ts + 1200.0,
            "rem_sec": 1200.0,
            "p_model": 1.0,
            "anchor_bid_px": 0.996,
            "box_cost_net": 0.996,
            "max_box_cost_net": 0.998,
            "leg_a_token_id": tok_win,
            "leg_a_opp_token_id": tok_opp,
            "leg_a_market_id": "7817173",
            "leg_a_condition_id": "0x" + "12" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            # Stale pre-flip 0.01 tick fields preserved from initial emission:
            "leg_a_tick_size": 0.01,
            "leg_a_ws_tick_size": 0.01,
            "tick_size": 0.01,
            "minimum_tick_size": "0.01",
        }

        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = pathlib.Path(tmp_d)
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                # Phase 1: Initial post @ $0.993, outbid @ $0.998, cancels and spawns async repost -> $0.999
                async def _run_phase1() -> Dict[str, Any]:
                    r1 = await hv.maybe_execute_graduated_single_leg_maker_lock(dict(cand_initial))
                    for _ in range(50):
                        if hv._spawned_cands:
                            break
                        await asyncio.sleep(0.01)
                    return r1

                res1 = asyncio.run(_run_phase1())
                self.assertEqual(res1.get("reason"), "BOND1_OUTBID_REPEGGED")
                self.assertEqual(len(ex.posted_orders), 1)
                self.assertAlmostEqual(ex.posted_orders[0]["price"], 0.993, places=4)
                self.assertEqual(len(hv._spawned_cands), 1)

                spawned = hv._spawned_cands[0]
                self.assertAlmostEqual(float(spawned["anchor_bid_px"]), 0.999, places=4)
                self.assertAlmostEqual(float(spawned["leg_a_tick_size"]), 0.001, places=4)
                self.assertAlmostEqual(float(spawned["leg_a_ws_tick_size"]), 0.001, places=4)
                self.assertIs(spawned.get("_subcent_outbid_verified"), True)
                self.assertNotIn("tick_size", spawned)
                self.assertNotIn("minimum_tick_size", spawned)
                self.assertNotIn("_coarse_01_tick_pinned", spawned)

                # Phase 2 (3ms later): Even if competing book jumped to $0.999 x 100sh in the 3ms
                # spawn window, check_ws_precheck_dust_outbid_impl MUST compute max_rb_ws=0.9990 and pass!
                hv_pre_999 = types.SimpleNamespace(
                    executor=ex,
                    _last_known_collateral=114.84,
                    _pos_market_ws=types.SimpleNamespace(
                        get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                        get_book=lambda tok, max_age_sec=1.5: {
                            "bids": [{"price": 0.999, "size": 100.0}, {"price": 0.998, "size": 200.0}],
                            "asks": [{"price": 1.0, "size": 50.0}],
                            "minimum_tick_size": "0.001",
                        },
                    ),
                )
                pre_rej = check_ws_precheck_dust_outbid_impl(
                    hv_pre_999,
                    spawned,
                    tok_win,
                    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                    "R041_7817173",
                    hv._d1_retry_cooldown_until,
                    hv.risk_config,
                    now_ts,
                )
                self.assertIsNone(pre_rej, f"Unexpected precheck veto after repeg: {pre_rej}")

                # Mark final poll filled on 2nd pass so res2 returns cleanly immediately after resting @ $0.999
                ex.get_order_fill_summary = lambda oid, token_id="": {
                    "matched": 50.0,
                    "avg_price": 0.999,
                    "cash": 49.95,
                    "status": "MATCHED",
                }
                res2 = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(dict(spawned)))
                self.assertEqual(len(ex.posted_orders), 2, f"Expected 2nd post @ $0.999, got res2={res2}")
                self.assertAlmostEqual(ex.posted_orders[1]["price"], 0.999, places=4)
                self.assertAlmostEqual(float(ex.posted_orders[1]["tick_size"] or 0.0), 0.001, places=4)

                # Subcase 4b: CLOB-400 pin right before _repost_outbid_bond1 clears _subcent_outbid_verified & syncs 0.01
                ex2 = _DummyExecutorPCL181(_book_sequence, now_ts=now_ts, collat=114.84)
                hv2 = _make_harvester_pcl181(ex2, now_ts)
                orig_cancel = ex2.cancel_order

                def _cancel_and_pin(oid: str) -> Dict[str, Any]:
                    ex2._enforced_tick_override_until[tok_win] = (0.01, time.monotonic() + 600.0)
                    return orig_cancel(oid)

                ex2.cancel_order = _cancel_and_pin  # type: ignore[assignment]
                cand_pin = dict(cand_initial, anchor_bid_px=0.980, box_cost_net=0.980, leg_a_tick_size=0.001, leg_a_ws_tick_size=0.001)
                ex2._book_fn = lambda tok, phase: (
                    {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
                    if tok == tok_opp
                    else (
                        {"bids": [{"price": 0.979, "size": 5.0}], "asks": [{"price": 0.99, "size": 50.0}], "minimum_tick_size": "0.001"}
                        if phase["posted"] == 0
                        else {"bids": [{"price": 0.985, "size": 200.0}], "asks": [{"price": 0.99, "size": 50.0}], "minimum_tick_size": "0.001"}
                    )
                )
                async def _run_pin() -> Dict[str, Any]:
                    r_p = await hv2.maybe_execute_graduated_single_leg_maker_lock(cand_pin)
                    for _ in range(50):
                        if hv2._spawned_cands:
                            break
                        await asyncio.sleep(0.01)
                    return r_p

                res_pin = asyncio.run(_run_pin())
                self.assertEqual(res_pin.get("reason"), "BOND1_OUTBID_REPEGGED")
                self.assertTrue(hv2._spawned_cands)
                sp_pin = hv2._spawned_cands[0]
                self.assertAlmostEqual(float(sp_pin["leg_a_tick_size"]), 0.01, places=4)
                self.assertAlmostEqual(float(sp_pin["leg_a_ws_tick_size"]), 0.01, places=4)
                self.assertIs(sp_pin.get("_subcent_outbid_verified"), False)
                self.assertIs(sp_pin.get("_coarse_01_tick_pinned"), True)
                self.assertNotIn("tick_size", sp_pin)
                self.assertNotIn("minimum_tick_size", sp_pin)

    def test_04b_postonly_requote_repost_syncs_ticks_and_clears_transient_keys(self) -> None:
        now_ts = time.time()
        tok_win = "7805375_win"
        tok_opp = "7805375_opp"

        def _bk_early(tok: str, phase: Dict[str, int]) -> Dict[str, Any]:
            if tok == tok_opp:
                return {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.004, "size": 50.0}]}
            return {
                "bids": [{"price": 0.996, "size": 15.0}],
                "asks": [{"price": 1.0, "size": 50.0}],
                "minimum_tick_size": "0.001",
            }

        ex = _DummyExecutorPCL181(_bk_early, now_ts=now_ts, collat=114.84)
        # First poll returns terminal=True (CLOB postOnly cancel/reject) with 0 matched so _clob_early_term fires
        ex.get_order_fill_summary = lambda oid, token_id="": {
            "matched": 0.0,
            "avg_price": 0.0,
            "cash": 0.0,
            "status": "CANCELED",
            "terminal": True,
        }
        hv = _make_harvester_pcl181(ex, now_ts)
        hv._pos_user_ws = types.SimpleNamespace(
            is_healthy=lambda: True,
            get_order=lambda oid: {"matched": 0.0, "terminal": True, "status": "CANCELED"},
        )
        hv.risk_config["bond1_postonly_requote_delay_sec"] = 0.01
        cand_requote: Dict[str, Any] = {
            "box_id": "MKR_LK1_7805375_REQ",
            "dedupe_key": "MKR_7805375_REQ",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "CRYPTO",
            "event_id": "14805375",
            "title": "Requote test 7805375",
            "expiry_ts": now_ts + 1200.0,
            "rem_sec": 1200.0,
            "p_model": 1.0,
            "anchor_bid_px": 0.996,
            "box_cost_net": 0.996,
            "max_box_cost_net": 0.998,
            "leg_a_token_id": tok_win,
            "leg_a_opp_token_id": tok_opp,
            "leg_a_market_id": "7805375",
            "leg_a_condition_id": "0x" + "34" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.01,
            "leg_a_ws_tick_size": 0.01,
            "tick_size": 0.01,
            "minimum_tick_size": "0.01",
            "_whale_q_since_mono": 123.0,
            "_matched_notional_usd": 0.0,
        }

        with (
            tempfile.TemporaryDirectory() as tmp_d,
            mock.patch.dict(plh.RISK_CONFIG, {"bond1_postonly_requote_delay_sec": 0.01}),
        ):
            tmp_p = pathlib.Path(tmp_d)
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                async def _run_req() -> Dict[str, Any]:
                    r = await hv.maybe_execute_graduated_single_leg_maker_lock(cand_requote)
                    for _ in range(80):
                        if hv._spawned_cands:
                            break
                        await asyncio.sleep(0.01)
                    return r

                res = asyncio.run(_run_req())
                self.assertEqual(res.get("reason"), "BOND1_MAKER_POSTONLY_REQUOTE")
                self.assertEqual(len(hv._spawned_cands), 1)
                sp = hv._spawned_cands[0]
                self.assertAlmostEqual(float(sp["leg_a_tick_size"]), 0.001, places=4)
                self.assertAlmostEqual(float(sp["leg_a_ws_tick_size"]), 0.001, places=4)
                self.assertIs(sp.get("_subcent_outbid_verified"), True)
                for k_gone in ("tick_size", "minimum_tick_size", "_coarse_01_tick_pinned", "ws_books", "_posted_mono", "_whale_q_since_mono", "_matched_notional_usd"):
                    self.assertNotIn(k_gone, sp)

    def test_04c_initial_flipped_001_book_raises_hard_tk_ceil_no_oob_reject(self) -> None:
        now_ts = time.time()
        tok_win = "7816033_win"
        tok_opp = "7816033_opp"

        def _bk_flipped(tok: str, phase: Dict[str, int]) -> Dict[str, Any]:
            if tok == tok_opp:
                return {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
            return {
                "bids": [{"price": 0.998, "size": 200.0}],
                "asks": [{"price": 1.0, "size": 50.0}],
                "minimum_tick_size": "0.001",
            }

        ex = _DummyExecutorPCL181(_bk_flipped, now_ts=now_ts, collat=114.84)
        ex.get_order_fill_summary = lambda oid, token_id="": {
            "matched": 50.0,
            "avg_price": 0.999,
            "cash": 49.95,
            "status": "MATCHED",
        }
        hv = _make_harvester_pcl181(ex, now_ts)
        # Candidate still carries stale 0.01 tick fields & pre-flip max_box_cost_net=0.998,
        # while live WS book already flipped to 0.001 @ $0.998 bid (requiring $0.999 post without OOB reject).
        cand_stale: Dict[str, Any] = {
            "box_id": "R041_NBA_Q1_1482444_7816033_INIT",
            "dedupe_key": "R041_7816033_INIT",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "NBA",
            "event_id": "1482444",
            "title": "NBA Q1 7816033",
            "expiry_ts": now_ts + 1200.0,
            "rem_sec": 1200.0,
            "p_model": 1.0,
            "anchor_bid_px": 0.990,
            "box_cost_net": 0.990,
            "max_box_cost_net": 0.998,
            "leg_a_token_id": tok_win,
            "leg_a_opp_token_id": tok_opp,
            "leg_a_market_id": "7816033",
            "leg_a_condition_id": "0x" + "56" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.01,
            "leg_a_ws_tick_size": 0.01,
            "tick_size": 0.01,
            "minimum_tick_size": "0.01",
        }
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = pathlib.Path(tmp_d)
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_stale))
                self.assertEqual(len(ex.posted_orders), 1, f"Expected post @ $0.999 without OOB, got {res}")
                self.assertAlmostEqual(ex.posted_orders[0]["price"], 0.999, places=4)
                self.assertGreaterEqual(float(ex.posted_orders[0]["max_price_ceiling"] or 0.0), 0.999)

    def test_04d_outbid_repeg_tick_reversion_01_and_force_coarse_pin(self) -> None:
        now_ts = time.time()
        tok_win = "7819999_win"
        tok_opp = "7819999_opp"

        def _bk_revert(tok: str, phase: Dict[str, int]) -> Dict[str, Any]:
            if tok == tok_opp:
                return {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
            if phase["posted"] == 0:
                return {"bids": [{"price": 0.974, "size": 5.0}], "asks": [{"price": 1.0, "size": 50.0}], "minimum_tick_size": "0.001"}
            if phase["canceled"] == 0:
                return {"bids": [{"price": 0.980, "size": 200.0}], "asks": [{"price": 1.0, "size": 50.0}], "minimum_tick_size": "0.01"}
            return {"bids": [{"price": 0.980, "size": 200.0}], "asks": [{"price": 1.0, "size": 50.0}], "minimum_tick_size": "0.01"}

        ex = _DummyExecutorPCL181(_bk_revert, now_ts=now_ts, collat=114.84)
        hv = _make_harvester_pcl181(ex, now_ts)
        cand_rev: Dict[str, Any] = {
            "box_id": "R041_REVERT_01",
            "dedupe_key": "R041_REVERT_01",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "NBA",
            "event_id": "1481999",
            "expiry_ts": now_ts + 1200.0,
            "rem_sec": 1200.0,
            "p_model": 1.0,
            "anchor_bid_px": 0.975,
            "box_cost_net": 0.975,
            "max_box_cost_net": 0.998,
            "leg_a_token_id": tok_win,
            "leg_a_opp_token_id": tok_opp,
            "leg_a_market_id": "7819999",
            "leg_a_condition_id": "0x" + "78" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.001,
            "leg_a_ws_tick_size": 0.001,
            "_subcent_outbid_verified": True,
        }
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = pathlib.Path(tmp_d)
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                async def _run_rev() -> Dict[str, Any]:
                    r = await hv.maybe_execute_graduated_single_leg_maker_lock(cand_rev)
                    for _ in range(50):
                        if hv._spawned_cands:
                            break
                        await asyncio.sleep(0.01)
                    return r

                res_rev = asyncio.run(_run_rev())
                self.assertEqual(res_rev.get("reason"), "BOND1_OUTBID_REPEGGED")
                self.assertEqual(len(hv._spawned_cands), 1)
                sp_rev = hv._spawned_cands[0]
                self.assertAlmostEqual(float(sp_rev["leg_a_tick_size"]), 0.01, places=4)
                self.assertAlmostEqual(float(sp_rev["leg_a_ws_tick_size"]), 0.01, places=4)
                self.assertIs(sp_rev.get("_subcent_outbid_verified"), False)

        # Gap B check: eval_sll_fresh_book_and_peg honors force_coarse_01_tick=True and lowers stale 0.999 max_rb -> 0.998
        veto_fc, max_fc, peg_fc, _, tk_fc = eval_sll_fresh_book_and_peg(
            {"bids": [{"price": 0.998, "size": 5.0}], "asks": [{"price": 1.0, "size": 50.0}], "minimum_tick_size": "0.001"},
            {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]},
            {
                "box_id": "GAP_B_FORCE_01",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "leg_a_token_id": tok_win,
                "force_coarse_01_tick": True,
                "deterministic_clinch_verified": True,
                "is_zero_fee": True,
                "p_model": 1.0,
                "min_maker_edge": 0.001,
                "rem_sec": 1200.0,
            },
            0.990,
            0.940,
            0.999,
            0.001,
            20.0,
            0.001,
            True,
            True,
            False,
            False,
            0,
            20.0,
            now_ts=now_ts,
        )
        self.assertIsNone(veto_fc)
        self.assertAlmostEqual(tk_fc, 0.01, places=4)
        self.assertLessEqual(max_fc, 0.998 + 1e-9)
        self.assertLessEqual(peg_fc, 0.990 + 1e-9)

    def test_05_manifests_and_bundles_registered(self) -> None:
        rel = "tests/test_pcl181_repeg_ws_tick_sync_and_precheck.py"
        self.assertIn(rel, DEPLOY_MANIFEST)
        self.assertIn(rel, LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertIn(rel, [m[0] for m in HARVESTER_TEST_MODULES])
        raw_bytes = (REPO_ROOT / rel).read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes, "New PCL-181 test file must use pure Unix LF")


if __name__ == "__main__":
    unittest.main()
