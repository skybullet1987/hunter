"""PCL-046 Track 2 unit tests: B2_BARRIER_NO_LOCK resting-bid self-starvation fix
(ZERO-CAP-LOOSENING: $45.00 pooled R1 cap, $11.25/$11.50 SP2 carveout, $33.75 B2 subcap,
and stage_c_zero_loss_velocity.py:2958-3031 strictly preserved).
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
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.barrier_onetouch_svi_engine import BarrierRungSpec, parse_hit_event
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.r3_pure_r0_models import b3_parse_hit_event_impl
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_maker_keep_and_renew,
    maybe_preempt_stale_b2_for_subcap_challenger,
    record_sll_exit_cooldown,
    select_b2_subcap_preempt_victims,
    sync_sll_ample_idle_cash_hold,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_r1_and_faml_daily_loss_breaker,
)


def _base_r1_gov() -> dict:
    return {
        "enable_guarded_r1_canaries_live": True,
        "enable_r1_daily_loss_breaker": True,
        "r1_max_daily_loss_usd": 10.0,
        "r1_max_daily_gross_loss_usd": 15.0,
        "r1_max_open_risk_usd": 45.0,
        "r1_max_daily_losses_per_sleeve": 3,
        "isolate_faml_and_r1_daily_loss_breakers": True,
        "r1_max_nav_pct": 0.048,
        "b2_canary_clip_cap_usd": 9.6,
        "sp2_canary_clip_cap_usd": 11.5,
        "enable_single_leg_maker_bond1": True,
        "paused_riskless_sleeves": [],
        "standing_r0_mandate_graduation_enabled": True,
    }


class TestB2RestingSelfStarvationFix(unittest.TestCase):
    def test_b3_parse_hit_event_populates_barrier_rung_volume_and_defaults(self) -> None:
        # Backwards-compatible instantiation without volume args
        r_default = BarrierRungSpec(
            event_id="ev1",
            series_slug="bitcoin-hit-price",
            horizon_group="DAILY",
            asset="BTC",
            market_id="7494386",
            condition_id="0xabc",
            question="Will Bitcoin dip to $58,000 on December 2?",
            group_label="$58k",
            strike=58000.0,
            direction="DOWN",
            start_ts=1796100000.0,
            end_ts=1796200000.0,
            yes_token="111",
            no_token="222",
        )
        self.assertEqual(r_default.volume_24hr, 0.0)
        self.assertEqual(r_default.volume_total, 0.0)
        self.assertFalse(r_default.volume_known)

        ev = {
            "id": "ev_btc_dec2",
            "title": "What price will Bitcoin hit on December 2?",
            "startDate": "2026-12-02T05:00:00Z",
            "endDate": "2026-12-03T05:00:00Z",
            "markets": [
                {
                    "id": "7494386",
                    "conditionId": "0x" + "11" * 32,
                    "question": "Will Bitcoin dip to $58,000 on December 2?",
                    "groupItemTitle": "↓ $58,000",
                    "clobTokenIds": '["yes_btc", "no_btc"]',
                    "outcomes": '["Yes", "No"]',
                    "volume24hr": 26429.1,
                    "volumeNum": 46831.2,
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "startDate": "2026-12-02T05:00:00Z",
                    "endDate": "2026-12-03T05:00:00Z",
                    "description": (
                        'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
                        'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "Low" price '
                        'equal to or lower than the price specified in the title. Otherwise, this market will resolve to "No".'
                    ),
                },
                {
                    "id": "7525345",
                    "conditionId": "0x" + "22" * 32,
                    "question": "Will Bitcoin reach $120,000 on December 2?",
                    "groupItemTitle": "↑ $120,000",
                    "clobTokenIds": '["yes_g", "no_g"]',
                    "outcomes": '["Yes", "No"]',
                    "volume24hr": 0,
                    "volumeNum": 0,
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "startDate": "2026-12-02T05:00:00Z",
                    "endDate": "2026-12-03T05:00:00Z",
                    "description": (
                        'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
                        'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "High" price '
                        'equal to or greater than the price specified in the title. Otherwise, this market will resolve to "No".'
                    ),
                },
                {
                    "id": "7525399",
                    "conditionId": "0x" + "33" * 32,
                    "question": "Will Bitcoin dip to $50,000 on December 2?",
                    "groupItemTitle": "↓ $50,000",
                    "clobTokenIds": '["yes_m", "no_m"]',
                    "outcomes": '["Yes", "No"]',
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "startDate": "2026-12-02T05:00:00Z",
                    "endDate": "2026-12-03T05:00:00Z",
                    "description": (
                        'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
                        'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "Low" price '
                        'equal to or lower than the price specified in the title. Otherwise, this market will resolve to "No".'
                    ),
                },
            ],
        }
        rungs = parse_hit_event(ev, "BTC", "DAILY", "bitcoin-hit-price")
        by_mid = {r.market_id: r for r in rungs}
        self.assertIn("7494386", by_mid)
        self.assertTrue(by_mid["7494386"].volume_known)
        self.assertAlmostEqual(by_mid["7494386"].volume_24hr, 26429.1, places=2)
        self.assertAlmostEqual(by_mid["7494386"].volume_total, 46831.2, places=2)

        self.assertIn("7525345", by_mid)
        self.assertTrue(by_mid["7525345"].volume_known)
        self.assertEqual(by_mid["7525345"].volume_24hr, 0.0)
        self.assertEqual(by_mid["7525345"].volume_total, 0.0)

        self.assertIn("7525399", by_mid)
        self.assertFalse(by_mid["7525399"].volume_known)

    def test_b2_ghost_low_volume_blocked_despite_10k_mirrored_0999_asks(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 178.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 178.0

            def _make_b2_cand(mid: str, vol24, vol_tot, *, vol_missing: bool = False, best_ask: float = 0.999):
                c = {
                    "box_id": f"MKR_LOCK1_LIVE_XRP_{int(now + 7200)}_{mid[-5:]}",
                    "dedupe_key": f"B2LIVE_MKR_{mid}",
                    "pair_dedupe_key": f"B2LIVE_{mid}",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "B2_BARRIER_NO_LOCK",
                    "asset": "XRP",
                    "leg_a_market_id": mid,
                    "leg_a_condition_id": f"0x{mid}",
                    "leg_a_token_id": f"no_{mid}",
                    "leg_a_opp_token_id": f"yes_{mid}",
                    "leg_a_side": "NO",
                    "anchor_bid_px": 0.972,
                    "min_resting_bid": 0.900,
                    "max_resting_bid": 0.985,
                    "min_maker_edge": 0.012,
                    "max_opp_bid": 0.050,
                    "p_model": 0.995,
                    "expiry_ts": now + 7200.0,
                    "ts_unix": now,
                    "best_ask": best_ask,
                    "ask_depth_usd": 10005.0,
                    "ask_depth_near_2c_usd": 0.0,
                    "book_spread": round(best_ask - 0.972, 4),
                    "queue_front": True,
                    "queue_ahead_usd": 0.0,
                }
                if vol_missing:
                    c["volume_source_missing"] = True
                else:
                    c["volume_24h_usd"] = vol24
                    c["total_volume_usd"] = vol_tot
                return c

            a124_maps = (
                {"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _base_r1_gov(), "directional": {"riskless_only_mode": True}},
            ):
                # Dec 2 XRP ghost: vol=$35, mirrored $10,005 ask at 0.999 -> MUST be blocked!
                res_ghost = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(_make_b2_cand("7494564", 35.0, 35.0)))
                self.assertFalse(res_ghost["executed"])
                self.assertEqual(res_ghost["reason"], "B2_GHOST_LOW_VOLUME_BOOK")

                # Liquid BTC/ETH ($3,125 vol) and unknown-volume mocks MUST NOT hit B2_GHOST_LOW_VOLUME_BOOK
                hv.executor.post_maker_entry_order = lambda **kw: {"success": False, "error": "MOCK_STOP"}
                hv.executor.get_market_book = lambda tid: (
                    {"bids": [{"price": "0.972", "size": "25"}], "asks": [{"price": "0.985", "size": "25"}]}
                    if str(tid).startswith("no_")
                    else {"bids": [{"price": "0.015", "size": "25"}], "asks": [{"price": "0.028", "size": "25"}]}
                )
                hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
                res_liq = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(_make_b2_cand("7468933", 3125.0, 3125.0, best_ask=0.985)))
                self.assertNotEqual(res_liq["reason"], "B2_GHOST_LOW_VOLUME_BOOK")

                res_unk = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(_make_b2_cand("7468999", None, None, vol_missing=True, best_ask=0.999)))
                self.assertNotEqual(res_unk["reason"], "B2_GHOST_LOW_VOLUME_BOOK")

    def test_b2_excluded_from_ample_idle_cash_hold_and_ttl_bounded(self) -> None:
        hv = types.SimpleNamespace(dry_run=False, _last_known_collateral=178.0, pending_entry_intents={})
        b2_cand = {"sleeve_source": "B2_BARRIER_NO_LOCK"}
        b1_cand = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY"}

        self.assertFalse(sync_sll_ample_idle_cash_hold(hv, b2_cand, 178.0, {}, {}, False, False))
        self.assertFalse(b2_cand["_ample_idle_cash_hold"])
        self.assertTrue(sync_sll_ample_idle_cash_hold(hv, b1_cand, 178.0, {}, {}, False, False))
        self.assertTrue(b1_cand["_ample_idle_cash_hold"])

        now = 1_800_000_000.0
        exp = now + 14400.0
        rcfg = {"sll_dead_book_max_hold_sec": 20.0}

        # Zero-ask unfilled B2: 180s with FIFO #1, 20s without FIFO #1
        keep_za_r1, dl_za_r1, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=exp,
            now_ts=now,
            created_mono=100.0,
            now_mono=100.0,
            posted_px=0.975,
            cur_best_bid=0.975,
            rcfg=rcfg,
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=5000.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_za_r1, 180.0, places=2)
        self.assertLessEqual(dl_za_r1 - 100.0, 180.0 + 1e-6)

        # Low-vol (<$500) unfilled B2: 300s hard cap
        keep_lv, dl_lv, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=exp,
            now_ts=now,
            created_mono=100.0,
            now_mono=250.0,
            posted_px=0.975,
            cur_best_bid=0.975,
            rcfg=rcfg,
            has_active_asks=True,
            matched_notional_usd=0.0,
            volume_24h_usd=185.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_lv, 300.0, places=2)
        self.assertLessEqual(dl_lv - 100.0, 300.0 + 1e-6)

        # Liquid unfilled B2: 600s initial, 1200s max renewal
        keep_liq, dl_liq, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=exp,
            now_ts=now,
            created_mono=100.0,
            now_mono=600.0,
            posted_px=0.975,
            cur_best_bid=0.975,
            rcfg=rcfg,
            has_active_asks=True,
            matched_notional_usd=0.0,
            volume_24h_usd=46831.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_liq, 600.0, places=2)
        self.assertAlmostEqual(dl_liq - 100.0, 1200.0, places=2)

        # Partially filled B2 keeps full 1800s -> 7200s hold
        keep_pf, dl_pf, _ = compute_sll_maker_keep_and_renew(
            "B2_BARRIER_NO_LOCK",
            uws_ok=True,
            exp_ts=exp,
            now_ts=now,
            created_mono=100.0,
            now_mono=1800.0,
            posted_px=0.975,
            cur_best_bid=0.975,
            rcfg=rcfg,
            has_active_asks=False,
            matched_notional_usd=4.85,
            volume_24h_usd=185.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_pf, 1800.0, places=2)
        self.assertGreater(dl_pf - 100.0, 2000.0)

        # BOND1 unchanged: 1800s -> 7200s
        keep_b1, dl_b1, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=exp,
            now_ts=now,
            created_mono=100.0,
            now_mono=1800.0,
            posted_px=0.995,
            cur_best_bid=0.995,
            rcfg=rcfg,
            has_active_asks=True,
            matched_notional_usd=0.0,
            volume_24h_usd=10000.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_b1, 1800.0, places=2)
        self.assertGreater(dl_b1 - 100.0, 2000.0)

        # record_sll_exit_cooldown for B2 EXPIRED_UNFILLED & B2_SUBCAP_ROTATE
        h_cd = types.SimpleNamespace()
        self.assertAlmostEqual(
            record_sll_exit_cooldown(
                h_cd, "B2LIVE_MKR_7494564", False, False, False, 0, now,
                sleeve_src="B2_BARRIER_NO_LOCK", expired_unfilled=True, volume_24h_usd=185.0,
            ),
            300.0,
            places=2,
        )
        self.assertAlmostEqual(
            record_sll_exit_cooldown(
                h_cd, "B2LIVE_MKR_7494386", False, False, False, 0, now,
                sleeve_src="B2_BARRIER_NO_LOCK", expired_unfilled=True, volume_24h_usd=12000.0,
            ),
            120.0,
            places=2,
        )
        self.assertAlmostEqual(
            record_sll_exit_cooldown(
                h_cd, "B2LIVE_MKR_7494564", False, False, False, 0, now,
                sleeve_src="B2_BARRIER_NO_LOCK", preempt_reason="B2_SUBCAP_ROTATE:B2LIVE_MKR_7494386",
            ),
            180.0,
            places=2,
        )

    def test_b2_subcap_rotation_evicts_stale_xrp_for_btc_challenger_strictly_inside_3375(self) -> None:
        now = 1_800_000_000.0
        ev_64, ev_67, ev_73 = threading.Event(), threading.Event(), threading.Event()
        ev_fresh, ev_pf, ev_b1, ev_sp2, ev_lp = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        hv = types.SimpleNamespace(
            active_positions={
                "B2_FILLED_ACT": {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 4.0},
            },
            pending_entry_intents={
                "I_64": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_64",
                    "market_id": "7494564",
                    "notional_usd": 8.80,
                    "matched_notional_usd": 0.0,
                    "ts": now - 600.0,
                    "volume_24h_usd": 35.0,
                    "total_volume_usd": 35.0,
                    "ask_depth_near_2c_usd": 0.0,
                    "effective_velocity_bps_hr": 12.0,
                },
                "I_67": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_67",
                    "market_id": "7494567",
                    "notional_usd": 8.80,
                    "matched_notional_usd": 0.0,
                    "ts": now - 400.0,
                    "volume_24h_usd": 100.0,
                    "total_volume_usd": 185.0,
                    "ask_depth_near_2c_usd": 0.0,
                    "effective_velocity_bps_hr": 18.0,
                },
                "I_73": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_73",
                    "market_id": "7494573",
                    "notional_usd": 8.80,
                    "matched_notional_usd": 0.0,
                    "ts": now - 300.0,
                    "volume_24h_usd": 35.1,
                    "total_volume_usd": 35.1,
                    "ask_depth_near_2c_usd": 0.0,
                    "effective_velocity_bps_hr": 14.0,
                },
                # Immune entries:
                "I_B1": {
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_B1",
                    "market_id": "9001",
                    "notional_usd": 10.0,
                    "matched_notional_usd": 0.0,
                    "ts": now - 900.0,
                },
                "I_SP2": {
                    "sleeve": "SP2_NBA_ENDGAME_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_SP2",
                    "market_id": "9002",
                    "notional_usd": 10.0,
                    "matched_notional_usd": 0.0,
                    "ts": now - 900.0,
                },
                "I_LP2A": {
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_LP",
                    "market_id": "9003",
                    "notional_usd": 10.0,
                    "matched_notional_usd": 0.0,
                    "ts": now - 900.0,
                },
            },
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _maker_anchor_preempt_events={
                "K_64": ev_64,
                "K_67": ev_67,
                "K_73": ev_73,
                "K_FRESH": ev_fresh,
                "K_PF": ev_pf,
                "K_B1": ev_b1,
                "K_SP2": ev_sp2,
                "K_LP": ev_lp,
            },
            _claimed_velocity_preempts=set(),
            _maker_anchor_preempt_reasons={},
        )
        btc_challenger = {
            "leg_a_market_id": "7494386",
            "volume_24h_usd": 26429.1,
            "total_volume_usd": 46831.2,
            "ask_depth_near_2c_usd": 2500.0,
        }
        # Open B2 = 4.0 + 26.40 = $30.40; +$8.80 BTC = $39.20 > $33.75; evicting 1 ($8.80) -> $30.40 <= $33.75!
        victims = select_b2_subcap_preempt_victims(hv, btc_challenger, 8.80, 120.0, 33.75, now)
        self.assertEqual(victims, ["K_64"])

        # Immunity checks: fresh <90s and partial-fill B2 are NEVER eligible
        hv_imm = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={
                "I_FRESH": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_FRESH",
                    "market_id": "7494564",
                    "notional_usd": 9.50,
                    "matched_notional_usd": 0.0,
                    "ts": now - 45.0,
                    "volume_24h_usd": 35.0,
                },
                "I_PF": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_PF",
                    "market_id": "7494567",
                    "notional_usd": 9.50,
                    "matched_notional_usd": 1.0,
                    "ts": now - 600.0,
                    "volume_24h_usd": 35.0,
                },
                "I_B1": hv.pending_entry_intents["I_B1"],
                "I_SP2": hv.pending_entry_intents["I_SP2"],
                "I_LP2A": hv.pending_entry_intents["I_LP2A"],
            },
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _maker_anchor_preempt_events=hv._maker_anchor_preempt_events,
            _claimed_velocity_preempts=set(),
            _maker_anchor_preempt_reasons={},
        )
        self.assertEqual(select_b2_subcap_preempt_victims(hv_imm, btc_challenger, 8.80, 120.0, 33.75, now), [])

        # Async preemption signals event, waits for victim release, and cleans claim set
        async def _run_preempt():
            async def _victim_exit():
                await asyncio.sleep(0.05)
                if ev_64.is_set():
                    hv.pending_entry_intents.pop("I_64", None)

            t = asyncio.create_task(_victim_exit())
            evicted = await maybe_preempt_stale_b2_for_subcap_challenger(
                hv, _base_r1_gov(), btc_challenger, 8.80, 120.0, now, dedupe_k="B2LIVE_MKR_7494386"
            )
            await t
            return evicted

        evicted = asyncio.run(_run_preempt())
        self.assertEqual(evicted, ["K_64"])
        self.assertTrue(ev_64.is_set())
        self.assertEqual(hv._maker_anchor_preempt_reasons["K_64"], "B2_SUBCAP_ROTATE:B2LIVE_MKR_7494386")
        self.assertEqual(hv._claimed_velocity_preempts, set())
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                hv, _base_r1_gov(), sleeve="B2_BARRIER_NO_LOCK", include_open_risk=True, candidate_notional_usd=8.80
            )
        )

    def test_b2_subcap_rotation_race_victim_fills_during_cancel_blocks_overfill(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 178.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 210.0
            hv._last_known_collateral = 210.0
            hv.executor.get_market_book = lambda tid: (
                {"bids": [{"price": "0.975", "size": "25"}], "asks": [{"price": "0.985", "size": "100"}], "minimum_tick_size": "0.001"}
                if str(tid).startswith("no_")
                else {"bids": [{"price": "0.015", "size": "25"}], "asks": [{"price": "0.025", "size": "100"}], "minimum_tick_size": "0.001"}
            )
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
            post_calls = []
            hv.executor.post_maker_entry_order = lambda **kw: (post_calls.append(kw) or {"success": False, "error": "SHOULD_NOT_POST"})

            ev_v = threading.Event()
            hv._maker_anchor_preempt_events = {"K_64": ev_v, "K_67": threading.Event(), "K_73": threading.Event()}
            hv.pending_entry_intents = {
                "I_64": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_64",
                    "market_id": "7494564",
                    "notional_usd": 9.60,
                    "matched_notional_usd": 0.0,
                    "ts": now - 600.0,
                    "volume_24h_usd": 35.0,
                    "total_volume_usd": 35.0,
                },
                "I_67": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_67",
                    "market_id": "7494567",
                    "notional_usd": 9.60,
                    "matched_notional_usd": 0.0,
                    "ts": now - 40.0,
                    "volume_24h_usd": 5000.0,
                },
                "I_73": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_73",
                    "market_id": "7494573",
                    "notional_usd": 9.60,
                    "matched_notional_usd": 0.0,
                    "ts": now - 40.0,
                    "volume_24h_usd": 5000.0,
                },
            }
            # Active B2 ($2.0) + 3 pending ($28.80) = $30.80 -> remaining $2.95 (< 5sh min lot)
            hv.active_positions = {"ACT_0": {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 2.0}}

            async def _fake_preempt_victim_filled(*args, **kwargs):
                # Simulate victim filling on the wire during cancel: moves to active_positions!
                it = hv.pending_entry_intents.pop("I_64")
                hv.active_positions["FILLED_ON_WIRE_64"] = {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "notional_usd": it["notional_usd"],
                }
                return ["K_64"]

            cand = {
                "box_id": f"MKR_LOCK1_LIVE_BTC_{int(now + 7200)}_94386",
                "dedupe_key": "B2LIVE_MKR_7494386",
                "pair_dedupe_key": "B2LIVE_7494386",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "B2_BARRIER_NO_LOCK",
                "asset": "BTC",
                "leg_a_market_id": "7494386",
                "leg_a_condition_id": "0xbtc",
                "leg_a_token_id": "no_7494386",
                "leg_a_opp_token_id": "yes_7494386",
                "leg_a_side": "NO",
                "anchor_bid_px": 0.975,
                "min_resting_bid": 0.900,
                "max_resting_bid": 0.985,
                "min_maker_edge": 0.008,
                "max_opp_bid": 0.050,
                "p_model": 0.995,
                "expiry_ts": now + 7200.0,
                "ts_unix": now,
                "best_ask": 0.985,
                "ask_depth_usd": 2000.0,
                "ask_depth_near_2c_usd": 2000.0,
                "volume_24h_usd": 26429.1,
                "total_volume_usd": 46831.2,
                "queue_front": True,
                "queue_ahead_usd": 0.0,
            }
            a124_maps = (
                {"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _base_r1_gov(), "directional": {"riskless_only_mode": True}},
            ), mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion.maybe_preempt_stale_b2_for_subcap_challenger",
                side_effect=_fake_preempt_victim_filled,
            ):
                res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand))
            self.assertFalse(res["executed"])
            self.assertTrue(str(res["reason"]).startswith("R1_B2_SUBCAP_SP2_RESERVE:"), res)
            self.assertEqual(len(post_calls), 0, "MUST NOT post when victim filled on the wire!")

    def test_b2_exact_headroom_trim_allows_4th_clip_inside_3375_without_loosening(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 178.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 210.0
            hv._last_known_collateral = 210.0
            hv.executor.get_market_book = lambda tid: (
                {"bids": [{"price": "0.975", "size": "25"}], "asks": [{"price": "0.985", "size": "100"}], "minimum_tick_size": "0.001"}
                if str(tid).startswith("no_")
                else {"bids": [{"price": "0.015", "size": "25"}], "asks": [{"price": "0.025", "size": "100"}], "minimum_tick_size": "0.001"}
            )
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
            posted = []
            hv.executor.post_maker_entry_order = lambda **kw: (posted.append(kw) or {"success": False, "error": "CAPTURED_POST"})

            # 3 fresh (<90s) liquid B2 bids = $26.40 -> $7.35 headroom inside $33.75
            hv.pending_entry_intents = {
                f"I_{k}": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": f"K_{k}",
                    "market_id": f"74945{k}",
                    "notional_usd": 8.80,
                    "matched_notional_usd": 0.0,
                    "ts": now - 20.0,
                    "volume_24h_usd": 20000.0,
                }
                for k in (1, 2, 3)
            }
            cand = {
                "box_id": f"MKR_LOCK1_LIVE_BTC_{int(now + 7200)}_94386",
                "dedupe_key": "B2LIVE_MKR_7494386",
                "pair_dedupe_key": "B2LIVE_7494386",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "B2_BARRIER_NO_LOCK",
                "asset": "BTC",
                "leg_a_market_id": "7494386",
                "leg_a_condition_id": "0xbtc",
                "leg_a_token_id": "no_7494386",
                "leg_a_opp_token_id": "yes_7494386",
                "leg_a_side": "NO",
                "anchor_bid_px": 0.975,
                "min_resting_bid": 0.900,
                "max_resting_bid": 0.985,
                "min_maker_edge": 0.008,
                "max_opp_bid": 0.050,
                "p_model": 0.995,
                "expiry_ts": now + 7200.0,
                "ts_unix": now,
                "best_ask": 0.985,
                "ask_depth_usd": 2000.0,
                "ask_depth_near_2c_usd": 2000.0,
                "volume_24h_usd": 26429.1,
                "total_volume_usd": 46831.2,
                "queue_front": True,
                "queue_ahead_usd": 0.0,
            }
            a124_maps = (
                {"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _base_r1_gov(), "directional": {"riskless_only_mode": True}},
            ):
                res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand))

            self.assertEqual(len(posted), 1, f"Expected trimmed 4th clip to reach post, got {res}")
            px_p = float(posted[0]["price"])
            not_p = float(posted[0]["notional_usd"])
            sh_trimmed = int(not_p // px_p)
            self.assertEqual(sh_trimmed, 7, f"Expected 7sh trimmed into $7.35 headroom @ {px_p}, got {sh_trimmed} ({posted[0]})")
            total_b2 = 26.40 + sh_trimmed * px_p
            self.assertLessEqual(total_b2, 33.75)
            self.assertGreaterEqual(45.0 - total_b2, 11.25)

    def test_permission_gate_and_existing_invariants(self) -> None:
        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["r1_max_open_risk_usd"]), 60.0, places=2)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(rb["sp2_canary_clip_cap_usd"]), 12.0, places=2)
        pg = PermissionGate()
        ok, reasons = pg.inspect_candidate_diff(
            [
                "src/polymarket_research/barrier_onetouch_svi_engine.py",
                "src/polymarket_research/r3_pure_r0_models.py",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/polymarket_live_harvester.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
