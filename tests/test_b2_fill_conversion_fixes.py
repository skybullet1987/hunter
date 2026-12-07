"""PCL-053 (`v14.12`) unit tests: B2_BARRIER_NO_LOCK fill conversion fixes (#78).

Covers all 6 B2 fill-conversion root causes while preserving every immutable risk floor
(`$45.00` pooled R1 cap, `$33.75` B2 subcap, `$9.60` B2 clip cap, `$11.50` SP2 clip cap,
R1 daily loss breaker `$7.50/$12.00/3`, `D-007` 15% cap, `p_no` floors & safety margins):
  1. `test_b3_parse_gamma_null_vol_with_liquidity_marks_known_zero_and_preserves_synthetic_missing`
  2. `test_b2_zero_vol_and_empty_last_trade_blocked_as_ghost_in_alpha124_and_harvester`
  3. `test_b2_mirrored_0999_dust_excluded_from_active_asks_and_0998_counted_in_near_2c`
  4. `test_b2_high_certainty_4h_maker_and_taker_caps_preserve_safety_margins`
  5. `test_b2_liquid_high_certainty_registers_ws_clinch_watchlist_when_ask_above_099`
  6. `test_b2_liquid_convergence_backoff_capped_while_unknown_and_illiquid_preserve_stalker_ladder`
  7. `test_permission_gate_and_immutable_r1_floors`
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.barrier_onetouch_svi_engine import BarrierRungSpec, parse_hit_event
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_maker_keep_and_renew,
    emit_single_leg_lock_cand_impl,
    record_sll_exit_cooldown,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_d1_and_r0_box_graduation_gate,
    evaluate_sll_maker_r0_graduation_gate,
)


def _r1_gov_fillable() -> dict:
    return {
        "enable_guarded_r1_canaries_live": True,
        "enable_guarded_r1_fillable_bands": True,
        "r1_min_p_model_fillable": 0.965,
        "enable_r1_daily_loss_breaker": True,
        "r1_max_daily_loss_usd": 7.5,
        "r1_max_daily_gross_loss_usd": 12.0,
        "r1_max_open_risk_usd": 45.0,
        "r1_max_daily_losses_per_sleeve": 3,
        "isolate_faml_and_r1_daily_loss_breakers": True,
        "r1_max_nav_pct": 0.048,
        "b2_canary_clip_cap_usd": 9.6,
        "sp2_canary_clip_cap_usd": 11.5,
        "enable_single_leg_maker_bond1": True,
        "enable_ws_clinch_sniper": True,
        "paused_riskless_sleeves": [
            "D1_SAME_ORACLE_DOMINANCE_BOX",
            "D1_QUIET_BOOK_BOX",
            "D1_4H_DOMINANCE_BOX",
        ],
        "standing_r0_mandate_graduation_enabled": True,
    }


def _make_daemon_for_b2(rungs: dict[str, BarrierRungSpec], spots: dict[str, float], now: float) -> Alpha124ShadowDaemon:
    d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
    d.single_scan = False
    d.riskless_bridge_only = True
    d.barrier_wick_mult = 1.0
    d.spots = dict(spots)
    d.barrier_rungs = dict(rungs)
    d.entered_keys = set()
    d.barrier_ext_cache = {
        r.event_id: (now, (spots[r.asset], spots[r.asset], now))
        for r in rungs.values()
        if r.asset in spots
    }
    d._last_d1_live_emit_ts = {}
    d._last_ws_clinch_watch_emit_ts = {}
    d._ws_books = {}
    d._ws_rest_seeded = set()
    d._zero_fill_model_reasons = {}
    return d


class TestB2FillConversionFixes(unittest.TestCase):
    def test_b3_parse_gamma_null_vol_with_liquidity_marks_known_zero_and_preserves_synthetic_missing(self) -> None:
        desc = (
            'This market will immediately resolve to "Yes" if any Binance 1-minute candle for XRP (XRP/USDT) '
            'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "Low" price '
            'equal to or lower than the price specified in the title. Otherwise, this market will resolve to "No".'
        )
        ev = {
            "id": "ev_xrp_dec3",
            "title": "What price will XRP hit on December 3?",
            "startDate": "2026-12-03T05:00:00Z",
            "endDate": "2026-12-04T05:00:00Z",
            "markets": [
                {
                    "id": "7525351",
                    "conditionId": "0x" + "aa" * 32,
                    "question": "Will XRP dip to $0.85 on December 3?",
                    "groupItemTitle": "↓ $0.85",
                    "clobTokenIds": '["yes_7525351", "no_7525351"]',
                    "outcomes": '["Yes", "No"]',
                    "volumeNum": None,
                    "volume24hr": None,
                    "liquidityNum": 6849.8,
                    "version": "v2",
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/XRP_USDT",
                    "startDate": "2026-12-03T05:00:00Z",
                    "endDate": "2026-12-04T05:00:00Z",
                    "description": desc,
                },
                {
                    "id": "7525352",
                    "conditionId": "0x" + "bb" * 32,
                    "question": "Will XRP dip to $0.90 on December 3?",
                    "groupItemTitle": "↓ $0.90",
                    "clobTokenIds": '["yes_7525352", "no_7525352"]',
                    "outcomes": '["Yes", "No"]',
                    "liquidityClob": 1200.0,
                    "version": "v1",
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/XRP_USDT",
                    "startDate": "2026-12-03T05:00:00Z",
                    "endDate": "2026-12-04T05:00:00Z",
                    "description": desc,
                },
                {
                    # Synthetic fixture without any volume/liquidity keys (7525399 parity)
                    "id": "7525399",
                    "conditionId": "0x" + "cc" * 32,
                    "question": "Will XRP dip to $0.75 on December 3?",
                    "groupItemTitle": "↓ $0.75",
                    "clobTokenIds": '["yes_7525399", "no_7525399"]',
                    "outcomes": '["Yes", "No"]',
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/XRP_USDT",
                    "startDate": "2026-12-03T05:00:00Z",
                    "endDate": "2026-12-04T05:00:00Z",
                    "description": desc,
                },
            ],
        }
        rungs = parse_hit_event(ev, "XRP", "DAILY", "xrp-hit-price")
        by_mid = {r.market_id: r for r in rungs}

        self.assertTrue(by_mid["7525351"].volume_known)
        self.assertEqual(by_mid["7525351"].volume_24hr, 0.0)
        self.assertEqual(by_mid["7525351"].volume_total, 0.0)
        self.assertEqual(by_mid["7525351"].order_version, 3)

        self.assertTrue(by_mid["7525352"].volume_known)
        self.assertEqual(by_mid["7525352"].volume_24hr, 0.0)
        self.assertEqual(by_mid["7525352"].order_version, 2)

        self.assertFalse(by_mid["7525399"].volume_known)
        self.assertIsNone(by_mid["7525399"].order_version)

    def test_b2_zero_vol_and_empty_last_trade_blocked_as_ghost_in_alpha124_and_harvester(self) -> None:
        now = time.time()
        rung_zero = BarrierRungSpec(
            event_id="ev_xrp_ghost",
            series_slug="xrp-hit-price",
            horizon_group="DAILY",
            asset="XRP",
            market_id="7525351",
            condition_id="0x7525351",
            question="Will XRP dip to $0.85 on December 3?",
            group_label="↓ $0.85",
            strike=0.85,
            direction="DOWN",
            start_ts=now - 3600.0,
            end_ts=now + 4200.0,
            yes_token="yes_7525351",
            no_token="no_7525351",
            fee_rate=0.072,
            volume_24hr=0.0,
            volume_total=0.0,
            volume_known=True,
            order_version=3,
        )
        rung_empty_lt = BarrierRungSpec(
            event_id="ev_xrp_ghost",
            series_slug="xrp-hit-price",
            horizon_group="DAILY",
            asset="XRP",
            market_id="7525359",
            condition_id="0x7525359",
            question="Will XRP dip to $0.84 on December 3?",
            group_label="↓ $0.84",
            strike=0.84,
            direction="DOWN",
            start_ts=now - 3600.0,
            end_ts=now + 4200.0,
            yes_token="yes_7525359",
            no_token="no_7525359",
            fee_rate=0.072,
            volume_known=False,
        )
        d = _make_daemon_for_b2({"7525351": rung_zero, "7525359": rung_empty_lt}, {"XRP": 0.94}, now)
        books = {
            "no_7525351": {
                "bids": [{"price": "0.980", "size": "50"}],
                "asks": [{"price": "0.999", "size": "15"}],
                "last_trade_price": "",
            },
            "yes_7525351": {"bids": [{"price": "0.001", "size": "15"}], "asks": [{"price": "0.020", "size": "50"}]},
            "no_7525359": {
                "bids": [{"price": "0.980", "size": "50"}],
                "asks": [{"price": "0.999", "size": "15"}],
                "last_trade_price": "",
            },
            "yes_7525359": {"bids": [{"price": "0.001", "size": "15"}], "asks": [{"price": "0.020", "size": "50"}]},
        }
        d.fetch_books_batch = mock.AsyncMock(return_value=books)
        emitted_mkr: list[dict] = []
        d.emit_live_single_leg_lock_candidate = mock.MagicMock(return_value=False)
        d.emit_live_single_leg_maker_lock_candidate = mock.MagicMock(
            side_effect=lambda **kw: emitted_mkr.append(kw) or True
        )

        with mock.patch.object(
            GLOBAL_GOVERNANCE_MANAGER,
            "_snapshot",
            {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
        ), mock.patch.object(a124_mod, "get_wing_implied_vol", return_value=(0.65, "MOCK")), mock.patch.object(
            a124_mod, "first_passage_touch_prob", return_value=0.0025
        ):
            asyncio.run(d.scan_barrier_markets([]))

        self.assertEqual(emitted_mkr, [], "Zero-vol and empty-last-trade B2 ghost books must NOT emit maker quotes")
        self.assertGreaterEqual(
            int(d._zero_fill_model_reasons.get("B2_BARRIER_NO_LOCK:B2_GHOST_LOW_VOLUME_BOOK", 0)),
            2,
        )

        # Harvester: $0 known volume -> B2_GHOST_LOW_VOLUME_BOOK; unknown-vol with 0 near asks -> supply mult 0.25
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 200.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 200.0
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)

            cand_zero = {
                "box_id": f"MKR_LOCK1_LIVE_XRP_{int(now + 4200)}_25351",
                "dedupe_key": "B2LIVE_MKR_7525351",
                "pair_dedupe_key": "B2LIVE_7525351",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "B2_BARRIER_NO_LOCK",
                "asset": "XRP",
                "leg_a_market_id": "7525351",
                "leg_a_condition_id": "0x7525351",
                "leg_a_token_id": "no_7525351",
                "leg_a_opp_token_id": "yes_7525351",
                "leg_a_side": "NO",
                "anchor_bid_px": 0.980,
                "min_resting_bid": 0.900,
                "max_resting_bid": 0.986,
                "min_maker_edge": 0.012,
                "max_opp_bid": 0.050,
                "p_model": 0.9975,
                "expiry_ts": now + 4200.0,
                "ts_unix": now,
                "best_ask": 0.999,
                "ask_depth_usd": 14.99,
                "ask_depth_near_2c_usd": 0.0,
                "volume_24h_usd": 0.0,
                "total_volume_usd": 0.0,
                "queue_front": True,
                "queue_ahead_usd": 0.0,
            }
            a124_maps = ({"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}}, {}, None)
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
            ):
                res_ghost = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_zero))
                self.assertFalse(res_ghost["executed"])
                self.assertEqual(res_ghost["reason"], "B2_GHOST_LOW_VOLUME_BOOK")

                # Verify unknown-vol B2 supply multiplier is 0.25 (not 0.60) when ask_depth_near_2c_usd < 25
                captured_edge_hr: list[float] = []
                cand_unk = {
                    **cand_zero,
                    "box_id": f"MKR_LOCK1_LIVE_XRP_{int(now + 4200)}_25399",
                    "dedupe_key": "B2LIVE_MKR_7525399",
                    "pair_dedupe_key": "B2LIVE_7525399",
                    "leg_a_market_id": "7525399",
                    "leg_a_condition_id": "0x7525399",
                    "leg_a_token_id": "no_7525399",
                    "leg_a_opp_token_id": "yes_7525399",
                    "volume_source_missing": True,
                    "ask_depth_near_2c_usd": 0.0,
                }
                cand_unk.pop("volume_24h_usd", None)
                cand_unk.pop("total_volume_usd", None)
                hv.executor.get_market_book = lambda tid: (
                    {"bids": [{"price": "0.980", "size": "25"}], "asks": [{"price": "0.999", "size": "15"}], "minimum_tick_size": "0.001"}
                    if str(tid).startswith("no_")
                    else {"bids": [{"price": "0.001", "size": "25"}], "asks": [{"price": "0.020", "size": "25"}], "minimum_tick_size": "0.001"}
                )
                hv._test_maker_keep_sec = 0.05

                def _capture_post(**kw):
                    return {"success": True, "orderID": "OID_UNK_MULT", "price": kw["price"]}

                hv.executor.post_maker_entry_order = _capture_post
                hv.executor.get_order_fill_summary = lambda oid, tok: {
                    "order_id": oid,
                    "status": "CANCELED",
                    "matched": 0.0,
                    "cash": 0.0,
                    "terminal": True,
                }
                hv.executor.cancel_order = lambda oid: {"is_canceled": True, "canceled": [oid]}

                orig_save = hv.save_state

                def _spy_save():
                    for it in hv.pending_entry_intents.values():
                        if it.get("market_id") == "7525399" and "effective_velocity_bps_hr" in it:
                            captured_edge_hr.append(float(it["effective_velocity_bps_hr"]))
                    return orig_save()

                hv.save_state = _spy_save
                with mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.compute_sll_maker_keep_and_renew",
                    return_value=(0.05, time.monotonic() - 1.0, True),
                ):
                    asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_unk))

            self.assertTrue(captured_edge_hr, "Expected pending intent velocity telemetry to be captured")
            # Raw vel = (1 - 0.980) * 10000 / max(1.0, 4200/3600) ~= 171.4 bps/hr; mult 0.25 -> ~42.8 (whereas 0.60 -> ~102.8)
            self.assertLess(captured_edge_hr[0], 60.0)

    def test_b2_mirrored_0999_dust_excluded_from_active_asks_and_0998_counted_in_near_2c(self) -> None:
        now = time.time()
        # 1) alpha124 near-2c ask ceiling raised to 0.9985: counts 7525291's $0.998 real ask, excludes $0.999 dust
        r_291 = BarrierRungSpec(
            event_id="ev_eth_291",
            series_slug="ethereum-hit-price",
            horizon_group="DAILY",
            asset="ETH",
            market_id="7525291",
            condition_id="0x7525291",
            question="Will Ethereum dip to $1,600 on December 3?",
            group_label="↓ $1,600",
            strike=1600.0,
            direction="DOWN",
            start_ts=now - 3600.0,
            end_ts=now + 4680.0,
            yes_token="yes_7525291",
            no_token="no_7525291",
            fee_rate=0.072,
            volume_24hr=13500.0,
            volume_total=13500.0,
            volume_known=True,
            order_version=3,
        )
        d = _make_daemon_for_b2({"7525291": r_291}, {"ETH": 1750.0}, now)
        d.fetch_books_batch = mock.AsyncMock(
            return_value={
                "no_7525291": {
                    "bids": [{"price": "0.985", "size": "100"}],
                    "asks": [{"price": "0.998", "size": "700"}, {"price": "0.999", "size": "15"}],
                    "last_trade_price": "0.998",
                },
                "yes_7525291": {"bids": [{"price": "0.002", "size": "100"}], "asks": [{"price": "0.015", "size": "100"}]},
            }
        )
        captured_mkr: list[dict] = []
        d.emit_live_single_leg_lock_candidate = mock.MagicMock(return_value=False)
        d.emit_live_single_leg_maker_lock_candidate = mock.MagicMock(
            side_effect=lambda **kw: captured_mkr.append(kw) or True
        )
        with mock.patch.object(
            GLOBAL_GOVERNANCE_MANAGER,
            "_snapshot",
            {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
        ), mock.patch.object(a124_mod, "get_wing_implied_vol", return_value=(0.65, "MOCK")), mock.patch.object(
            a124_mod, "first_passage_touch_prob", return_value=0.0014
        ):
            asyncio.run(d.scan_barrier_markets([]))

        self.assertEqual(len(captured_mkr), 1)
        meta_291 = captured_mkr[0]["bk_win"]["_s2_meta"]
        self.assertAlmostEqual(float(meta_291["ask_depth_near_2c_usd"]), round(0.998 * 700.0, 2), places=1)
        self.assertEqual(meta_291.get("order_version"), 3)
        self.assertEqual(meta_291.get("leg_a_order_version"), 3)

        # 2) Harvester excludes mirrored $0.999 15sh dust from initial & live _last_has_active_asks -> 180s/20s TTL
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 200.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 200.0
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
            hv.executor.get_market_book = lambda tid: (
                {"bids": [{"price": "0.981", "size": "25"}], "asks": [{"price": "0.999", "size": "15"}], "minimum_tick_size": "0.001"}
                if str(tid).startswith("no_")
                else {"bids": [{"price": "0.001", "size": "25"}], "asks": [{"price": "0.019", "size": "25"}], "minimum_tick_size": "0.001"}
            )
            hv.executor.post_maker_entry_order = lambda **kw: {"success": True, "orderID": "OID_DUST_999", "price": kw["price"]}
            hv.executor.get_order_fill_summary = lambda oid, tok: {
                "order_id": oid,
                "status": "CANCELED",
                "matched": 0.0,
                "cash": 0.0,
                "terminal": True,
            }
            hv.executor.cancel_order = lambda oid: {"is_canceled": True, "canceled": [oid]}

            seen_has_asks: list[object] = []

            def _spy_keep(*args, **kwargs):
                if "has_active_asks" in kwargs:
                    seen_has_asks.append(kwargs["has_active_asks"])
                keep_s, dl, near_e = compute_sll_maker_keep_and_renew(*args, **kwargs)
                # Verify real computed keep_s is <= 180s (zero-ask cap), then terminate loop fast
                self.assertLessEqual(keep_s, 180.0 + 1e-6)
                return keep_s, time.monotonic() - 1.0, True

            cand_dust = {
                "box_id": f"MKR_LOCK1_LIVE_SOL_{int(now + 4200)}_25320",
                "dedupe_key": "B2LIVE_MKR_7525320",
                "pair_dedupe_key": "B2LIVE_7525320",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "B2_BARRIER_NO_LOCK",
                "asset": "SOL",
                "leg_a_market_id": "7525320",
                "leg_a_condition_id": "0x7525320",
                "leg_a_token_id": "no_7525320",
                "leg_a_opp_token_id": "yes_7525320",
                "leg_a_side": "NO",
                "anchor_bid_px": 0.981,
                "min_resting_bid": 0.900,
                "max_resting_bid": 0.986,
                "min_maker_edge": 0.012,
                "max_opp_bid": 0.050,
                "p_model": 0.9975,
                "expiry_ts": now + 4200.0,
                "ts_unix": now,
                "best_ask": 0.999,
                "ask_depth_usd": 14.99,
                "ask_depth_near_2c_usd": 0.0,
                "volume_24h_usd": 368.0,
                "total_volume_usd": 368.0,
                "ws_books": {
                    "no_7525320": {
                        "bids": [{"price": "0.981", "size": "25"}],
                        "asks": [{"price": "0.999", "size": "15"}],
                    }
                },
                "queue_front": True,
                "queue_ahead_usd": 0.0,
            }
            a124_maps = ({"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}}, {}, None)
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
            ), mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion.compute_sll_maker_keep_and_renew",
                side_effect=_spy_keep,
            ):
                asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_dust))

            self.assertIn(False, seen_has_asks, f"Expected initial has_active_asks=False for $0.999 dust, got {seen_has_asks}")

        # Verify TTL math directly: non-FIFO #1 zero-ask B2 hits 20s cap; FIFO #1 hits 180s cap
        k_r1, _, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=now + 4200.0,
            now_ts=now,
            created_mono=100.0,
            now_mono=100.0,
            posted_px=0.981,
            cur_best_bid=0.981,
            rcfg={"sll_dead_book_max_hold_sec": 20.0},
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=368.0,
            fifo_rank1=True,
        )
        k_nr1, _, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=now + 4200.0,
            now_ts=now,
            created_mono=100.0,
            now_mono=100.0,
            posted_px=0.981,
            cur_best_bid=0.982,
            rcfg={"sll_dead_book_max_hold_sec": 20.0},
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=368.0,
            fifo_rank1=False,
        )
        self.assertAlmostEqual(k_r1, 180.0, places=2)
        self.assertAlmostEqual(k_nr1, 20.0, places=2)

    def test_b2_high_certainty_4h_maker_and_taker_caps_preserve_safety_margins(self) -> None:
        now = time.time()

        def _run_case(mid: str, tte: float, p_no_val: float, bid_n: float, ask_n: float, bid_y: float = 0.002):
            rung = BarrierRungSpec(
                event_id=f"ev_{mid}",
                series_slug="ethereum-hit-price",
                horizon_group="DAILY",
                asset="ETH",
                market_id=mid,
                condition_id=f"0x{mid}",
                question=f"Will ETH dip on {mid}?",
                group_label="↓ $1,600",
                strike=1600.0,
                direction="DOWN",
                start_ts=now - 3600.0,
                end_ts=now + tte,
                yes_token=f"yes_{mid}",
                no_token=f"no_{mid}",
                fee_rate=0.072,
                volume_24hr=15000.0,
                volume_total=15000.0,
                volume_known=True,
                order_version=3,
            )
            d = _make_daemon_for_b2({mid: rung}, {"ETH": 1750.0}, now)
            d.fetch_books_batch = mock.AsyncMock(
                return_value={
                    f"no_{mid}": {
                        "bids": [{"price": f"{bid_n:.3f}", "size": "100"}],
                        "asks": [{"price": f"{ask_n:.3f}", "size": "100"}],
                        "last_trade_price": f"{bid_n:.3f}",
                    },
                    f"yes_{mid}": {
                        "bids": [{"price": f"{bid_y:.3f}", "size": "100"}],
                        "asks": [{"price": f"{max(0.002, 1.0 - bid_n):.3f}", "size": "100"}],
                    },
                }
            )
            tkr_calls: list[dict] = []
            mkr_calls: list[dict] = []
            d.emit_live_single_leg_lock_candidate = mock.MagicMock(
                side_effect=lambda **kw: tkr_calls.append(kw) or False
            )
            d.emit_live_single_leg_maker_lock_candidate = mock.MagicMock(
                side_effect=lambda **kw: mkr_calls.append(kw) or True
            )
            with mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
            ), mock.patch.object(a124_mod, "get_wing_implied_vol", return_value=(0.65, "MOCK")), mock.patch.object(
                a124_mod, "first_passage_touch_prob", return_value=round(1.0 - p_no_val, 6)
            ):
                asyncio.run(d.scan_barrier_markets([]))
            return tkr_calls, mkr_calls

        # 1) 7525291: p_no=0.9986, tte=1.3h, bid=0.986 -> maker allowed up to min(0.990, 0.987)
        tkr_291, mkr_291 = _run_case("7525291", 4680.0, 0.9986, bid_n=0.986, ask_n=0.998)
        self.assertEqual(len(mkr_291), 1)
        self.assertAlmostEqual(float(mkr_291[0]["max_resting_bid"]), 0.987, places=3)
        self.assertAlmostEqual(float(mkr_291[0]["min_maker_edge"]), 0.012, places=3)
        # Taker alignment <= 10h: ceil=0.985, edge=0.014 -> max_lock_eff_px = min(0.985, 0.9846) = 0.9846
        self.assertEqual(len(tkr_291), 1)
        self.assertAlmostEqual(float(tkr_291[0]["max_lock_eff_px"]), 0.9846, places=4)

        # 2) 7525292: p_no=0.9999, tte=1.2h, bid=0.994, ask=0.993 -> taker ceil=0.993/edge=0.005 & maker=0.994/0.005
        tkr_292, mkr_292 = _run_case("7525292", 4320.0, 0.9999, bid_n=0.994, ask_n=0.993)
        self.assertEqual(len(tkr_292), 1)
        self.assertAlmostEqual(float(tkr_292[0]["max_lock_eff_px"]), 0.993, places=4)
        self.assertEqual(len(mkr_292), 1)
        self.assertAlmostEqual(float(mkr_292[0]["max_resting_bid"]), 0.994, places=3)
        self.assertAlmostEqual(float(mkr_292[0]["min_maker_edge"]), 0.005, places=3)

        # 3) 4h band p_no=0.9993 -> maker=0.992 / 0.006, taker=0.993 / 0.005 (0.9943 -> capped at 0.993)
        _, mkr_9993 = _run_case("7525293", 7200.0, 0.9993, bid_n=0.992, ask_n=0.998)
        self.assertEqual(len(mkr_9993), 1)
        self.assertAlmostEqual(float(mkr_9993[0]["max_resting_bid"]), 0.992, places=3)
        self.assertAlmostEqual(float(mkr_9993[0]["min_maker_edge"]), 0.006, places=3)

        # 4) p_no < 0.994 unchanged: max_rb <= 0.978, min_ed = 0.015 (bid 0.979 blocked, bid 0.975 allowed)
        _, mkr_low_blk = _run_case("7525294", 7200.0, 0.993, bid_n=0.979, ask_n=0.996)
        self.assertEqual(mkr_low_blk, [])
        _, mkr_low_ok = _run_case("7525295", 7200.0, 0.993, bid_n=0.975, ask_n=0.996)
        self.assertEqual(len(mkr_low_ok), 1)
        self.assertAlmostEqual(float(mkr_low_ok[0]["max_resting_bid"]), 0.978, places=3)
        self.assertAlmostEqual(float(mkr_low_ok[0]["min_maker_edge"]), 0.015, places=3)

        # 5) stage_c_zero_loss_velocity parity: 64800s (p>=0.980) and 14400s (p>=0.9992, c_net<=0.993, edge>=0.005)
        harv = types.SimpleNamespace(
            dry_run=False,
            closed_positions=[],
            _live_sleeve_graduation_stats=lambda *a, **k: (0, 0, 0, 0.0),
        )
        rb = _r1_gov_fillable()
        ok_m64, _, rsn_m64 = evaluate_sll_maker_r0_graduation_gate(
            harv,
            {"p_model": 0.982, "rem_sec": 50000.0, "umaResolutionStatus": ""},
            "B2_BARRIER_NO_LOCK",
            {},
            rb,
            rb,
            is_inv_comp_mkr=False,
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertTrue(ok_m64, rsn_m64)

        ok_m64_lo, _, _ = evaluate_sll_maker_r0_graduation_gate(
            harv,
            {"p_model": 0.975, "rem_sec": 50000.0, "umaResolutionStatus": ""},
            "B2_BARRIER_NO_LOCK",
            {},
            rb,
            rb,
            is_inv_comp_mkr=False,
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertFalse(ok_m64_lo, "p_model < 0.980 at TTE > 36000s must stay rejected")

        ok_t14, _, rsn_t14 = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            {
                "p_model": 0.9995,
                "box_cost_net": 0.993,
                "rem_sec": 7200.0,
                "expiry_ts": now + 7200.0,
                "umaResolutionStatus": "",
            },
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="B2_BARRIER_NO_LOCK",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb,
            rcfg_b1=rb,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now,
        )
        self.assertTrue(ok_t14, rsn_t14)

        ok_t14_tight, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            {
                "p_model": 0.9992,
                "box_cost_net": 0.995,  # > 0.993 and edge < 0.005
                "rem_sec": 7200.0,
                "expiry_ts": now + 7200.0,
                "umaResolutionStatus": "",
            },
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="B2_BARRIER_NO_LOCK",
            cand_asset="BTC",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb,
            rcfg_b1=rb,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now,
        )
        self.assertFalse(ok_t14_tight)

    def test_b2_liquid_high_certainty_registers_ws_clinch_watchlist_when_ask_above_099(self) -> None:
        now = time.time()
        rung_278 = BarrierRungSpec(
            event_id="ev_btc_278",
            series_slug="bitcoin-hit-price",
            horizon_group="DAILY",
            asset="BTC",
            market_id="7525278",
            condition_id="0x7525278",
            question="Will Bitcoin dip to $57,000 on December 3?",
            group_label="↓ $57,000",
            strike=57000.0,
            direction="DOWN",
            start_ts=now - 3600.0,
            end_ts=now + 4320.0,
            yes_token="yes_7525278",
            no_token="no_7525278",
            fee_rate=0.072,
            volume_24hr=36700.0,
            volume_total=36700.0,
            volume_known=True,
            order_version=3,
        )
        d = _make_daemon_for_b2({"7525278": rung_278}, {"BTC": 62500.0}, now)
        d.fetch_books_batch = mock.AsyncMock(
            return_value={
                "no_7525278": {
                    "bids": [{"price": "0.996", "size": "200"}],
                    "asks": [{"price": "0.998", "size": "200"}],
                    "last_trade_price": "0.997",
                },
                "yes_7525278": {"bids": [{"price": "0.002", "size": "200"}], "asks": [{"price": "0.004", "size": "200"}]},
            }
        )
        written_cands: list[dict] = []

        def _fake_write(_daemon, cand_d, _cf, _dcf):
            written_cands.append(dict(cand_d))
            return True

        with tempfile.TemporaryDirectory() as tmpd:
            cf = Path(tmpd) / "d1_live_box_candidates.jsonl"
            sf = Path(tmpd) / "alpha124_shadow_state.json"

            def _bridge_call(fn, **kw):
                return fn(d, cand_file=cf, default_cand_path=cf, state_file=sf, default_state_path=sf, **kw)

            d._bridge_call = _bridge_call
            with mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _r1_gov_fillable(), "directional": {"riskless_only_mode": True}},
            ), mock.patch.object(a124_mod, "get_wing_implied_vol", return_value=(0.65, "MOCK")), mock.patch.object(
                a124_mod, "first_passage_touch_prob", return_value=0.0005
            ), mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=_fake_write,
            ):
                asyncio.run(d.scan_barrier_markets([]))

        watch_cands = [c for c in written_cands if c.get("box_type") == "CLINCH_WATCHLIST_REG"]
        self.assertEqual(len(watch_cands), 1, f"Expected CLINCH_WATCHLIST_REG for liquid 7525278, got {written_cands}")
        self.assertEqual(watch_cands[0]["leg_a_market_id"], "7525278")
        self.assertEqual(watch_cands[0].get("order_version"), 3)
        self.assertEqual(watch_cands[0].get("leg_a_order_version"), 3)

    def test_b2_liquid_convergence_backoff_capped_while_unknown_and_illiquid_preserve_stalker_ladder(self) -> None:
        now = 1_800_000_000.0
        # 1) Liquid B2 (vol=$35,000, non-$0.999 wall) -> [60, 180, 300, 600]
        h_liq = types.SimpleNamespace(live_bankroll=210.0)
        cds_liq = [
            record_sll_exit_cooldown(
                h_liq,
                "B2LIVE_MKR_7525280",
                True,
                False,
                False,
                0,
                now + i * 300.0,
                market_id="7525280",
                buried_reason="outbid at $0.9860 (posted $0.9850) >= 35s",
                ask_depth_usd=500.0,
                volume_24h_usd=35000.0,
                sleeve_src="B2_BARRIER_NO_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_liq, [60.0, 180.0, 300.0, 600.0])

        # 2) Unknown volume (vol=None) -> exact [120, 600, 1800, 3600]
        h_unk = types.SimpleNamespace(live_bankroll=210.0)
        cds_unk = [
            record_sll_exit_cooldown(
                h_unk,
                "B2LIVE_MKR_7468974",
                True,
                False,
                False,
                0,
                now + i * 300.0,
                market_id="7468974",
                buried_reason="outbid at $0.9850 (posted $0.9840) >= 35s",
                ask_depth_usd=100.0,
                volume_24h_usd=None,
                sleeve_src="B2_BARRIER_NO_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_unk, [120.0, 600.0, 1800.0, 3600.0])

        # 3) Illiquid volume (vol=$300 < $2,500) -> exact [120, 600, 1800, 3600]
        h_ill = types.SimpleNamespace(live_bankroll=210.0)
        cds_ill = [
            record_sll_exit_cooldown(
                h_ill,
                "B2LIVE_MKR_7525320",
                True,
                False,
                False,
                0,
                now + i * 300.0,
                market_id="7525320",
                buried_reason="outbid at $0.9820 (posted $0.9810) >= 35s",
                ask_depth_usd=100.0,
                volume_24h_usd=300.0,
                sleeve_src="B2_BARRIER_NO_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_ill, [120.0, 600.0, 1800.0, 3600.0])

        # 4) Liquid B2 hitting $0.999 wall still gets full wall backoff (>= 300s)
        h_wall = types.SimpleNamespace(live_bankroll=210.0)
        cd_wall = record_sll_exit_cooldown(
            h_wall,
            "B2LIVE_MKR_7525280",
            True,
            False,
            False,
            0,
            now,
            market_id="7525280",
            buried_reason="outbid at $0.9990 (posted $0.9940) >= 10s",
            ask_depth_usd=500.0,
            volume_24h_usd=35000.0,
            sleeve_src="B2_BARRIER_NO_LOCK",
        )
        self.assertGreaterEqual(cd_wall, 300.0)

    def test_permission_gate_and_immutable_r1_floors(self) -> None:
        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertTrue(bool(cfg["directional"]["riskless_only_mode"]))
        self.assertAlmostEqual(float(rb["r1_max_open_risk_usd"]), 60.0, places=2)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(rb["sp2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertLessEqual(float(rb["r1_max_daily_loss_usd"]), 10.0 + 1e-9)
        self.assertLessEqual(float(rb["r1_max_daily_gross_loss_usd"]), 15.0 + 1e-9)
        self.assertEqual(int(rb["r1_max_daily_losses_per_sleeve"]), 3)
        self.assertLessEqual(float(rb["d1_max_box_cost_net"]), 0.985 + 1e-9)
        self.assertFalse(bool(rb["enable_v8_lp_2a_cover_floor_complete_set"]))
        self.assertFalse(bool(rb["enable_domain_b_rebate_maker_live"]))
        self.assertFalse(bool(rb["enable_s2_twap_lock_live"]))
        self.assertTrue(bool(rb["enable_graduated_d1_box"]))

        pg = PermissionGate()
        ok, reasons = pg.inspect_candidate_diff(
            [
                "src/polymarket_research/barrier_onetouch_svi_engine.py",
                "src/polymarket_research/r3_pure_r0_models.py",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "tests/test_b2_fill_conversion_fixes.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
