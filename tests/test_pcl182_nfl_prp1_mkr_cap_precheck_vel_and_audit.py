#!/usr/bin/env python3
"""
Hermetic Regression Suite for PCL-182 (Live Runtime Fixes — NFL_PRP1 Final Yardage Lock, MKR_LOCK1 Cap, WS Precheck/Vel Guard & Audit False-Positive):
  1. `evaluate_nfl_prp1_live_locks` emits `p_lock=0.999` on `NFL_PRP1_FINAL_YARDAGE_LOCK` (parity with all
     4 sibling `is_final` NFL lock modes), unlocking Stage 8E `MKR_LOCK1` verified clinch pricing instead
     of collapsing to `0.991` / `0.006`.
  2. `Alpha124ShadowDaemon` Stage 8E propagates exact fee metadata (`fee_rate`, `leg_a_fee_rate`,
     `fee_rate_bps`, `feesEnabled`, `is_zero_fee`) into `bk_w_v4["_s2_meta"]` and end-to-end
     `d1_live_box_candidates.jsonl` output: unlocks `0.999`/`0.001` (`<=60m` + `>=50%` idle cash) and
     `0.998`/`0.002` (`<=120m`) on verified `0%`-fee `FINAL` clinches, preserves `0.997`/`0.0025` with
     `is_zero_fee=False, fee_rate_bps=300` on `3%`-fee props (preventing taker-sweep / fee leaks), and
     blocks `dispute_risk=True` even in shadow `opps_out`.
  3. `compute_ws_precheck_effective_max_bid_px` checks all fee flags (`feesEnabled`, `fee_rate`,
     `is_zero_fee=False`), keeps explicit `max_box_cost_net < 0.995` intact (unless `SP2` final or
     `_idle_cash_parking`), and avoids bumping unclinched or fee-bearing `0.995` caps.
  4. `PolymarketLiveHarvester.maybe_execute_graduated_single_leg_maker_lock` aligns `BOND1`/`BOND2` &
     `MKR_LOCK1`/`SP4`/`BOND3` `>= 0.995` verified `0%`-fee clinches (excluding
     `MKR_REWARD_COMPLETE_SET_SHIELD`) and runs a parity-matched zero-I/O WS fresh-book precheck
     BEFORE `VELOCITY_UPGRADE` evicts resting `BOND1` FIFO queues — filtering partial-delta books,
     matching `p_model=1.0`/`_tte_fc`/`_fc_fee_rate_arg`, and recording cooldown on veto.
  5. `audit_losing_trades` merges `auto_grad_config_overlay.json` (catching overlay-promoted tracks like
     `T4I_CLOSING_HOUR_DRIFT`), rejects timestamp-less (`s_ts <= 0`) and post-entry (`> entry_ts + 60s`)
     or stale (`< entry_ts - 1800s`) `NEG_EV_SALVAGE` spot-flip signals and shadow-only (`T4A`) / paused
     signals while catching real entry-time conflicts.
  6. Registry & LF parity (`DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, `HARVESTER_TEST_MODULES`).
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import tempfile
import time
import types
import unittest
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import audit_losing_trades as alt
import src.polymarket_research.alpha_124_shadow_daemon as a124
import src.polymarket_research.polymarket_live_harvester as plh
from scripts.bundle_polymarket_full_codebase import HARVESTER_TEST_MODULES
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_frontier_v4_engine import (
    ScoreConfirmationTracker,
    evaluate_nfl_prp1_live_locks,
    parse_espn_nfl_summary,
    parse_nfl_player_props_event,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_ws_precheck_effective_max_bid_px,
    select_sll_velocity_preempt_target,
)
from tests.test_pcl181_repeg_ws_tick_sync_and_precheck import (
    _DummyExecutorPCL181,
    _make_harvester_pcl181,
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


def _build_passing_yards_nfl_event(
    *,
    now_ts: float,
    close_offset_sec: float = 2400.0,
    fee_rate: float = 0.0,
    market_id: str = "7714911",
    desc: str = "NFL player passing yards prop.",
) -> Dict[str, Any]:
    start_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts - 12600.0))
    end_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts + close_offset_sec))
    return {
        "id": f"nfl_prp_pcl182_{market_id}",
        "slug": "nfl-pit-cin-2026-12-14-player-props",
        "title": "Steelers vs. Bengals - Player Props",
        "startTime": start_iso,
        "endDate": end_iso,
        "markets": [
            {
                "id": market_id,
                "conditionId": "0x" + "ab" * 32,
                "questionID": "0x" + "00" * 31 + "01",
                "question": "Mason Rudolph: Passing Yards O/U 99.5",
                "groupItemTitle": "O/U 99.5",
                "description": desc,
                "outcomes": json.dumps(["Over", "Under"]),
                "clobTokenIds": json.dumps([f"mr_{market_id}_over", f"mr_{market_id}_under"]),
                "feesEnabled": bool(fee_rate > 0.0),
                "feeType": "sports_fees_nfl_cfb_oct26" if fee_rate > 0.0 else "",
                "feeRate": fee_rate,
                "negRisk": False,
                "closed": False,
                "archived": False,
                "acceptingOrders": True,
                "endDate": end_iso,
                "startDate": start_iso,
                "sportsMarketType": "passing_yards",
                "line": 99.5,
            }
        ],
    }


def _parsed_final_passing_summary(passing_yards: int = 231) -> Dict[str, Any]:
    raw_espn = {
        "header": {
            "competitions": [{
                "id": "40168888",
                "status": {"period": 4, "type": {"state": "post", "completed": True}},
            }]
        },
        "boxscore": {
            "players": [{
                "team": {"id": "23"},
                "statistics": [{
                    "name": "passing",
                    "keys": ["C/ATT", "YDS", "AVG", "TD", "INT"],
                    "athletes": [{
                        "athlete": {"displayName": "Mason Rudolph"},
                        "didNotPlay": False,
                        "stats": ["22/31", str(passing_yards), "7.5", "1", "0"],
                    }],
                }],
            }]
        },
    }
    return parse_espn_nfl_summary(raw_espn)


class TestPcl182NflPrp1MkrCapPrecheckVelAndAudit(unittest.TestCase):
    def test_01_nfl_prp1_final_yardage_lock_sets_0999(self) -> None:
        now_ts = 1_797_394_000.0
        ev = _build_passing_yards_nfl_event(now_ts=now_ts, close_offset_sec=2400.0, fee_rate=0.0)
        sl = parse_nfl_player_props_event(ev)
        self.assertIsNotNone(sl)
        assert sl is not None

        parsed_final = _parsed_final_passing_summary(passing_yards=231)
        locks = evaluate_nfl_prp1_live_locks(sl, parsed_final, ScoreConfirmationTracker(), now_ts)
        yard_locks = [x for x in locks if x.get("mode") == "NFL_PRP1_FINAL_YARDAGE_LOCK"]
        self.assertEqual(len(yard_locks), 1)
        self.assertEqual(yard_locks[0]["market_id"], "7714911")
        self.assertEqual(yard_locks[0]["side_label"], "OVER")
        self.assertAlmostEqual(float(yard_locks[0]["p_lock"]), 0.999, places=4)

    def test_02_alpha124_mkr_lock1_live_emission_caps_and_fee_integrity_end_to_end(self) -> None:
        now_ts = time.time()
        parsed_final = _parsed_final_passing_summary(passing_yards=231)
        written_cands: List[Dict[str, Any]] = []

        async def _fake_fetch_books(self_d: Any, toks: List[str], timeout: float = 3.5) -> Dict[str, Any]:
            out: Dict[str, Any] = {}
            for tok in toks:
                if str(tok).endswith("_over"):
                    out[str(tok)] = {
                        "bids": [{"price": "0.996", "size": "150.0"}],
                        "asks": [{"price": "1.000", "size": "50.0"}],
                        "minimum_tick_size": "0.001",
                    }
                else:
                    out[str(tok)] = {
                        "bids": [{"price": "0.001", "size": "150.0"}],
                        "asks": [{"price": "0.004", "size": "150.0"}],
                    }
            return out

        async def _fake_fetch_books_fee(self_d: Any, toks: List[str], timeout: float = 3.5) -> Dict[str, Any]:
            out = await _fake_fetch_books(self_d, toks, timeout=timeout)
            for k, v in list(out.items()):
                if str(k).endswith("_over"):
                    out[k] = {**v, "bids": [{"price": "0.995", "size": "150.0"}]}
            return out

        async def _fake_shadow_noop(self_d: Any, *args: Any, **kwargs: Any) -> bool:
            return True

        orig_snap = dict(GLOBAL_GOVERNANCE_MANAGER._snapshot)
        try:
            rb_new = dict(orig_snap.get("riskless_boxes") or {})
            rb_new["bond1_ultra_fast_60m_maker_max_bid_px"] = 0.999
            rb_new["bond1_postonly_maker_fast_clinch_max_bid_px"] = 0.998
            rb_new["bond1_fast_clinch_zerofee_max_bid_px"] = 0.998
            rb_new["paused_riskless_sleeves"] = []
            GLOBAL_GOVERNANCE_MANAGER._snapshot = {**orig_snap, "riskless_boxes": rb_new}

            with (
                mock.patch.object(a124.Alpha124ShadowDaemon, "fetch_books_batch", _fake_fetch_books),
                mock.patch.object(a124.Alpha124ShadowDaemon, "open_shadow_position", _fake_shadow_noop),
                mock.patch.object(a124.Alpha124ShadowDaemon, "post_shadow_maker_entry", _fake_shadow_noop),
                mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                    side_effect=lambda _d, c, *_a: written_cands.append(c) or True,
                ),
            ):
                # 1. End-to-end 0%-fee <= 60m + 85% idle cash -> writes is_zero_fee=True, max_box_cost_net=0.999, p_model=1.0
                d_live = a124.Alpha124ShadowDaemon(single_scan=False)
                d_live.__dict__["_live_idle_cash_pct"] = 0.85
                d_live.__dict__["_live_free_cash_usd"] = 100.0
                d_live.__dict__["_live_reconciled_nav_usd"] = 118.0
                sl_40m = parse_nfl_player_props_event(
                    _build_passing_yards_nfl_event(now_ts=now_ts, close_offset_sec=2400.0, fee_rate=0.0, market_id="7714911")
                )
                assert sl_40m is not None
                sl_40m.settle_est_ts = now_ts + 2400.0
                for rungs in sl_40m.ladders_by_player_stat.values():
                    for rg in rungs:
                        rg.settle_est_ts = now_ts + 2400.0
                d_live.nfl_prop_slates = {sl_40m.event_id: sl_40m}
                d_live.live_multisport_boards["NFL"] = (
                    now_ts,
                    [types.SimpleNamespace(
                        game_id="40168888",
                        away_name="Pittsburgh Steelers",
                        home_name="Cincinnati Bengals",
                        state="post",
                        start_ts=sl_40m.kickoff_ts,
                    )],
                )
                d_live.nfl_summary_cache["40168888"] = (now_ts, parsed_final)
                asyncio.run(d_live._scan_frontier_v4_sleeves([], now_ts))

                sll_zf = [c for c in written_cands if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
                self.assertEqual(len(sll_zf), 1, f"Expected 1 written MKR_LOCK1 candidate, got {written_cands}")
                self.assertIs(sll_zf[0]["is_zero_fee"], True)
                self.assertAlmostEqual(float(sll_zf[0]["leg_a_fee_rate"]), 0.0, places=6)
                self.assertEqual(int(sll_zf[0]["fee_rate_bps"]), 0)
                self.assertAlmostEqual(float(sll_zf[0]["max_box_cost_net"]), 0.999, places=4)
                self.assertAlmostEqual(float(sll_zf[0]["min_maker_edge"]), 0.001, places=4)
                self.assertAlmostEqual(float(sll_zf[0]["p_model"]), 1.0, places=4)
                self.assertAlmostEqual(float(sll_zf[0]["anchor_bid_px"]), 0.997, places=4)

                # 2. 90m (>60m <=120m) 0%-fee FINAL clinch -> max_box_cost_net=0.998, min_maker_edge=0.002
                written_cands.clear()
                d_90m = a124.Alpha124ShadowDaemon(single_scan=False)
                d_90m.__dict__["_live_idle_cash_pct"] = 0.85
                sl_90m = parse_nfl_player_props_event(
                    _build_passing_yards_nfl_event(now_ts=now_ts, close_offset_sec=5400.0, fee_rate=0.0, market_id="7714912")
                )
                assert sl_90m is not None
                sl_90m.settle_est_ts = now_ts + 5400.0
                for rungs in sl_90m.ladders_by_player_stat.values():
                    for rg in rungs:
                        rg.settle_est_ts = now_ts + 5400.0
                d_90m.nfl_prop_slates = {sl_90m.event_id: sl_90m}
                d_90m.live_multisport_boards["NFL"] = d_live.live_multisport_boards["NFL"]
                d_90m.nfl_summary_cache["40168888"] = (now_ts, parsed_final)
                asyncio.run(d_90m._scan_frontier_v4_sleeves([], now_ts))

                sll_90m = [c for c in written_cands if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
                self.assertEqual(len(sll_90m), 1)
                self.assertAlmostEqual(float(sll_90m[0]["max_box_cost_net"]), 0.998, places=4)
                self.assertAlmostEqual(float(sll_90m[0]["min_maker_edge"]), 0.002, places=4)

                # 3. CRITICAL: End-to-end 3%-fee NFL yardage lock with UN-MOCKED emit_live_single_leg_maker_lock_candidate
                #    MUST stamp is_zero_fee=False, leg_a_fee_rate=0.03, fee_rate_bps=300, max_box_cost_net=0.997, min_maker_edge=0.0025!
                written_cands.clear()
                d_fee = a124.Alpha124ShadowDaemon(single_scan=False)
                d_fee.__dict__["_live_idle_cash_pct"] = 0.85
                d_fee.__dict__["_live_free_cash_usd"] = 100.0
                d_fee.__dict__["_live_reconciled_nav_usd"] = 118.0
                sl_fee = parse_nfl_player_props_event(
                    _build_passing_yards_nfl_event(now_ts=now_ts, close_offset_sec=2400.0, fee_rate=0.03, market_id="7714913")
                )
                assert sl_fee is not None
                sl_fee.settle_est_ts = now_ts + 2400.0
                for rungs in sl_fee.ladders_by_player_stat.values():
                    for rg in rungs:
                        rg.settle_est_ts = now_ts + 2400.0
                d_fee.nfl_prop_slates = {sl_fee.event_id: sl_fee}
                d_fee.live_multisport_boards["NFL"] = d_live.live_multisport_boards["NFL"]
                d_fee.nfl_summary_cache["40168888"] = (now_ts, parsed_final)
                with mock.patch.object(a124.Alpha124ShadowDaemon, "fetch_books_batch", _fake_fetch_books_fee):
                    asyncio.run(d_fee._scan_frontier_v4_sleeves([], now_ts))

                sll_fee = [c for c in written_cands if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
                self.assertEqual(len(sll_fee), 1, f"Expected 1 written fee-bearing candidate, got {written_cands}")
                self.assertIs(sll_fee[0]["is_zero_fee"], False)
                self.assertIs(sll_fee[0]["feesEnabled"], True)
                self.assertAlmostEqual(float(sll_fee[0]["leg_a_fee_rate"]), 0.03, places=4)
                self.assertEqual(int(sll_fee[0]["fee_rate_bps"]), 300)
                self.assertAlmostEqual(float(sll_fee[0]["max_box_cost_net"]), 0.997, places=4)
                self.assertAlmostEqual(float(sll_fee[0]["min_maker_edge"]), 0.0025, places=4)

                # 4. dispute_risk=True prevents 0.997/0.999 cap elevation even in shadow opps_out
                written_cands.clear()
                opps_disp: List[Dict[str, Any]] = []
                d_disp = a124.Alpha124ShadowDaemon(single_scan=False)
                d_disp.__dict__["_live_idle_cash_pct"] = 0.85
                sl_disp = parse_nfl_player_props_event(
                    _build_passing_yards_nfl_event(
                        now_ts=now_ts,
                        close_offset_sec=2400.0,
                        fee_rate=0.0,
                        market_id="7714914",
                        desc="disputed outcome under UMA challenge",
                    )
                )
                assert sl_disp is not None
                sl_disp.title = "Steelers vs Bengals Walkover Retirement Forfeit Assists"
                sl_disp.settle_est_ts = now_ts + 2400.0
                for rungs in sl_disp.ladders_by_player_stat.values():
                    for rg in rungs:
                        rg.settle_est_ts = now_ts + 2400.0
                d_disp.nfl_prop_slates = {sl_disp.event_id: sl_disp}
                d_disp.live_multisport_boards["NFL"] = d_live.live_multisport_boards["NFL"]
                d_disp.nfl_summary_cache["40168888"] = (now_ts, parsed_final)
                asyncio.run(d_disp._scan_frontier_v4_sleeves(opps_disp, now_ts))
                self.assertEqual([c for c in written_cands if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"], [])
                self.assertTrue(
                    all(float(o.get("ask_vwap", 1.0)) <= 0.991 + 1e-6 for o in opps_disp if o.get("sleeve") == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"),
                    f"dispute_risk=True must stay capped at <=0.991 in opps_out, got {opps_disp}",
                )
        finally:
            GLOBAL_GOVERNANCE_MANAGER._snapshot = orig_snap

    def test_03_ws_precheck_fee_cap_and_vel_preempt_guard_parity(self) -> None:
        now_ts = time.time()
        rb = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.999,
            "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
            "bond1_fast_clinch_max_lockup_sec": 14400.0,
        }
        cand_low = {
            "box_id": "MKR_LK1_7733237",
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "max_box_cost_net": 0.991,
            "expiry_ts": now_ts + 2500.0,
            "rem_sec": 2500.0,
            "leg_a_tick_size": 0.001,
        }
        # Explicit max_box_cost_net < 0.995 without _idle_cash_parking stays 0.991
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_low, "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", rb, now_ts),
            0.991,
            places=4,
        )
        # Fee-bearing 0.995 MUST NOT upgrade to bond1_max_resting_bid_px=0.996
        cand_fee_995 = {
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "feesEnabled": True,
            "fee_rate": 0.03,
            "is_zero_fee": False,
            "max_box_cost_net": 0.995,
            "expiry_ts": now_ts + 5000.0,
            "rem_sec": 5000.0,
        }
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_fee_995, "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", {"bond1_max_resting_bid_px": 0.996}, now_ts),
            0.995,
            places=4,
        )
        # Unclinched 0%-fee 0.995 stays 0.995; verified 0%-fee 0.997 <=60m unlocks 0.999
        cand_uncl = {**cand_low, "deterministic_clinch_verified": False, "max_box_cost_net": 0.995, "expiry_ts": now_ts + 5000.0, "rem_sec": 5000.0}
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_uncl, "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", {"bond1_max_resting_bid_px": 0.996}, now_ts),
            0.995,
            places=4,
        )
        cand_hi = {**cand_low, "max_box_cost_net": 0.997, "p_model": 1.0}
        self.assertAlmostEqual(
            compute_ws_precheck_effective_max_bid_px(cand_hi, "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", rb, now_ts),
            0.999,
            places=4,
        )

        # End-to-end VELOCITY_UPGRADE pre-preemption guard:
        #   - Initial emitter snapshot passes 11089 precheck (bids=0.991), then live WS updates to 0.996 during collateral await
        #   - Slow BOND1 intent genuinely selected by select_sll_velocity_preempt_target
        #   - Zero-I/O guard intercepts BEFORE ev_slow.set(), sets retry_cd, avoids REST book call
        rest_book_calls: List[str] = []
        ws_live_books: Dict[str, Dict[str, Any]] = {
            "tok_7733237_w": {"bids": [{"price": "0.991", "size": "25.0"}], "asks": [{"price": "1.000", "size": "50.0"}], "minimum_tick_size": "0.001"},
            "tok_7733237_o": {"bids": [{"price": "0.001", "size": "50.0"}], "asks": [{"price": "0.004", "size": "50.0"}]},
        }

        def _bk_fail_if_called(tok: str, phase: Dict[str, int]) -> Dict[str, Any]:
            rest_book_calls.append(str(tok))
            return ws_live_books[str(tok)]

        ex = _DummyExecutorPCL181(_bk_fail_if_called, now_ts=now_ts, collat=114.84)

        ws_w_calls = {"n": 0}

        def _ws_get_book_outbid_after_precheck(tok: str, max_age_sec: float = 1.5) -> Optional[Dict[str, Any]]:
            if str(tok) == "tok_7733237_w":
                ws_w_calls["n"] += 1
                if ws_w_calls["n"] >= 2:
                    return {
                        "bids": [{"price": "0.996", "size": "40.0"}],
                        "asks": [{"price": "1.000", "size": "50.0"}],
                        "minimum_tick_size": "0.001",
                        "ts": time.time(),
                    }
            return dict(ws_live_books[str(tok)]) if str(tok) in ws_live_books else None

        hv = _make_harvester_pcl181(ex, now_ts)
        hv.reconciled_nav_usd = 123.02
        hv.total_account_equity = 123.02
        hv._pos_market_ws = types.SimpleNamespace(
            subscribe_tokens_immediate=lambda toks: None,
            get_book=_ws_get_book_outbid_after_precheck,
            get_l1_bbo=lambda tok, max_age_sec=1.5: None,
            seed_book=lambda tok, bk: None,
            _tick_sizes={"tok_7733237_w": 0.001},
        )
        ev_slow = asyncio.Event()
        slow_k = "SLOW_BOND1_7510032"
        hv._maker_anchor_preempt_events[slow_k] = ev_slow
        hv.pending_entry_intents["intent_slow"] = {
            "inflight_key": slow_k,
            "live_maker_anchor_inflight": True,
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "event_id": "evt_slow_7510032",
            "asset": "NBA",
            "title": "Slow NBA Resting Bond",
            "market_id": "7510032",
            "token_id": "tok_slow",
            "anchor_bid_px": 0.999,
            "effective_velocity_bps_hr": 1.0,
            "notional_usd": 111.0,
            "expiry_ts": now_ts + 72000.0,
            "rem_sec": 72000.0,
            "ts": time.time() - 400.0,
            "submitted_mono": time.monotonic() - 400.0,
            "is_maker": True,
        }
        # Confirm select_sll_velocity_preempt_target WOULD select slow_k here!
        _sel_v, _sel_k = select_sll_velocity_preempt_target(
            hv, 129.6, False, 1.80, now_pe=time.time(), cand_sleeve="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", cand_edge_bps=90.0
        )
        self.assertEqual(_sel_k, slow_k)

        cand_outbid = {
            "box_id": "MKR_LK1_7733237",
            "dedupe_key": "MKR_LK1_7733237",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "NFL",
            "event_id": "nfl_ev_7733237",
            "title": "Outbid velocity test",
            "expiry_ts": now_ts + 2500.0,
            "rem_sec": 2500.0,
            "p_model": 1.0,
            "anchor_bid_px": 0.991,
            "box_cost_net": 0.991,
            "max_box_cost_net": 0.991,
            "leg_a_token_id": "tok_7733237_w",
            "leg_a_opp_token_id": "tok_7733237_o",
            "leg_a_market_id": "7733237",
            "leg_a_condition_id": "0x" + "56" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.001,
        }

        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = pathlib.Path(tmp_d)
            with mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p):
                res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_outbid))
        self.assertFalse(res.get("executed"))
        self.assertTrue(str(res.get("reason") or "").startswith("BOND1_OUTBID_ABOVE_CAP:"), res)
        self.assertFalse(ev_slow.is_set(), "Slow resting BOND1 FIFO queue must NOT be preempted by outbid candidate")
        self.assertEqual(rest_book_calls, [], "Zero-I/O WS precheck should reject before hitting REST get_market_book")
        self.assertIn("MKR_LK1_7733237", hv._d1_retry_cooldown_until, "Pre-VELOCITY_UPGRADE veto must record cooldown")

        # Partial-delta empty WS book must NOT false-abort; falls back to REST and proceeds (plus BOND1 p_model=None 0.998 parity)
        rest_fallback_books = {
            "tok_pd_w": {"bids": [{"price": "0.998", "size": "20.0"}], "asks": [{"price": "1.000", "size": "50.0"}], "minimum_tick_size": "0.001"},
            "tok_pd_o": {"bids": [{"price": "0.001", "size": "50.0"}], "asks": [{"price": "0.003", "size": "50.0"}]},
        }
        ex_pd = _DummyExecutorPCL181(lambda tok, _ph: dict(rest_fallback_books[str(tok)]), now_ts=now_ts, collat=114.84)
        hv_pd = _make_harvester_pcl181(ex_pd, now_ts)
        hv_pd.reconciled_nav_usd = 123.02
        hv_pd.total_account_equity = 123.02
        hv_pd.risk_config["bond1_maker_ttl_sec"] = 0.05
        hv_pd.risk_config["bond1_maker_max_keep_sec"] = 0.05
        hv_pd._post_sll_maker_poll_sec = 0.01
        hv_pd._pos_market_ws = types.SimpleNamespace(
            subscribe_tokens_immediate=lambda toks: None,
            get_book=lambda tok, max_age_sec=1.5: {"bids": [], "asks": [], "is_partial_delta": True},
            get_l1_bbo=lambda tok, max_age_sec=1.5: None,
            seed_book=lambda tok, bk: None,
            _tick_sizes={"tok_pd_w": 0.001},
        )
        ev_slow2 = asyncio.Event()
        hv_pd._maker_anchor_preempt_events["SLOW_BOND1_PD"] = ev_slow2
        hv_pd.pending_entry_intents["intent_slow2"] = {
            **hv.pending_entry_intents["intent_slow"],
            "inflight_key": "SLOW_BOND1_PD",
            "notional_usd": 105.0,
        }
        cand_pd = {
            "box_id": "BOND1_PD_TEST",
            "dedupe_key": "BOND1_PD_TEST",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "asset": "NFL",
            "event_id": "nfl_ev_pd",
            "title": "Partial delta and p_model None parity test",
            "expiry_ts": now_ts + 1200.0,
            "rem_sec": 1200.0,
            "p_model": None,
            "anchor_bid_px": 0.998,
            "box_cost_net": 0.998,
            "max_box_cost_net": 0.998,
            "leg_a_token_id": "tok_pd_w",
            "leg_a_opp_token_id": "tok_pd_o",
            "leg_a_market_id": "7733299",
            "leg_a_condition_id": "0x" + "78" * 32,
            "leg_a_fee_rate": 0.0,
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.001,
        }
        with tempfile.TemporaryDirectory() as tmp_d_pd:
            tmp_p_pd = pathlib.Path(tmp_d_pd)
            async def _run_pd_with_release() -> Dict[str, Any]:
                async def _rel() -> None:
                    await ev_slow2.wait()
                    hv_pd.pending_entry_intents.pop("intent_slow2", None)
                t = asyncio.create_task(_rel())
                try:
                    return await hv_pd.maybe_execute_graduated_single_leg_maker_lock(cand_pd)
                finally:
                    t.cancel()
            with mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p_pd):
                res_pd = asyncio.run(_run_pd_with_release())
        self.assertGreaterEqual(len(ex_pd.posted_orders), 1, f"Partial-delta WS book must fall back to REST and post cleanly, got {res_pd}")
        self.assertAlmostEqual(float(ex_pd.posted_orders[0]["price"]), 0.999, places=4)

        # Verified 0%-fee <= 60m MKR_LOCK1 with max_box_cost_net=0.996 (>= 0.995) upgrades to 0.999 and posts cleanly
        ex_ok = _DummyExecutorPCL181(
            lambda tok, _ph: (
                {"bids": [{"price": "0.997", "size": "25.0"}], "asks": [{"price": "1.000", "size": "50.0"}], "minimum_tick_size": "0.001"}
                if tok == "tok_7733237_w2"
                else {"bids": [{"price": "0.001", "size": "50.0"}], "asks": [{"price": "0.004", "size": "50.0"}]}
            ),
            now_ts=now_ts,
            collat=114.84,
        )
        hv_ok = _make_harvester_pcl181(ex_ok, now_ts)
        hv_ok.reconciled_nav_usd = 123.02
        hv_ok.total_account_equity = 123.02
        hv_ok.risk_config["bond1_maker_ttl_sec"] = 0.05
        hv_ok.risk_config["bond1_maker_max_keep_sec"] = 0.05
        cand_ok = {
            **cand_outbid,
            "box_id": "MKR_LK1_7733237_OK",
            "dedupe_key": "MKR_LK1_7733237_OK",
            "p_model": 1.0,
            "anchor_bid_px": 0.996,
            "box_cost_net": 0.996,
            "max_box_cost_net": 0.996,
            "leg_a_token_id": "tok_7733237_w2",
        }
        cand_ok.pop("ws_books", None)
        cand_ok.pop("ws_books_ts", None)
        with (
            tempfile.TemporaryDirectory() as tmp_d2,
            mock.patch.dict(plh.RISK_CONFIG, {"bond1_postonly_maker_fast_clinch_max_bid_px": 0.999, "bond1_ultra_fast_60m_maker_max_bid_px": 0.999}),
        ):
            tmp_p2 = pathlib.Path(tmp_d2)
            with mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p2):
                hv_ok._post_sll_maker_poll_sec = 0.01
                res_ok = asyncio.run(hv_ok.maybe_execute_graduated_single_leg_maker_lock(cand_ok))
        self.assertGreaterEqual(len(ex_ok.posted_orders), 1, f"Expected post @0.998 after >=0.995 upgrade, got {res_ok}")
        self.assertAlmostEqual(float(ex_ok.posted_orders[0]["price"]), 0.998, places=4)

    def test_04_audit_losing_trades_skips_spot_flip_salvage_and_merges_overlay(self) -> None:
        base_ts = 1_797_300_000.0
        cfg = {
            "riskless_boxes": {
                "barbell_graduated_tracks": [
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "T4I_CLOSING_HOUR_DRIFT",
                ],
                "barbell_track_pause_effective_ts": {
                    "T4B_STRIKE_LADDER_CONVEXITY_RV": 1796578900.0,
                },
            }
        }
        salvage_rec = {
            "trade_id": "GTRN_7681549_1797287697_TP_L1797308028",
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "market_id": "7681549",
            "side": "YES",
            "entry_ts": base_ts,
            "exit_ts": base_ts + 20331.0,
            "close_reason": "NEG_EV_SALVAGE_MAKER",
            "realized_pnl_usd": -2.41,
            "notional_usd": 11.40,
            "hours_to_expiry_at_entry": 17.5,
            "hours_to_expiry_at_exit": 11.8,
        }
        signals = [
            # Opposite T4C signal emitted 5.5h later after ETH dropped -> drove NEG_EV_SALVAGE, NOT an entry contradiction
            {"market_id": "7681549", "side": "NO", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "source": "BARBELL", "ts": base_ts + 19800.0, "p_side_model": 0.94},
            # Shadow-only T4A track disagreeing at entry -> never live, must not raise false alarm
            {"market_id": "7681549", "side": "NO", "track_id": "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY", "source": "BARBELL", "ts": base_ts + 5.0, "p_side_model": 0.88},
            # Paused T4B signal missing timestamp (s_ts == 0) -> must NOT bypass pause/window guards
            {"market_id": "7681549", "side": "NO", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV", "source": "BARBELL", "p_side_model": 0.91},
            # Expired opposing signal 3h before entry -> outside 30m TTL window
            {"market_id": "7681549", "side": "NO", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "source": "BARBELL", "ts": base_ts - 10800.0, "p_side_model": 0.90},
        ]
        out_ok = alt.classify_losing_trade_forensics(salvage_rec, cfg, barbell_signals=signals)
        self.assertEqual(out_ok["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE", out_ok)

        # Positive control: simultaneous opposing signal from overlay-promoted T4I track at entry MUST trigger
        with tempfile.TemporaryDirectory() as tmp_root_s:
            tr_root = pathlib.Path(tmp_root_s)
            (tr_root / "config").mkdir(parents=True)
            (tr_root / "data" / "polymarket").mkdir(parents=True)
            (tr_root / "config" / "polymarket_strategy_and_risk.json").write_text(
                json.dumps({
                    "riskless_boxes": {
                        "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                        "wave2_deferred_barbell_tracks": [],
                    }
                }),
                encoding="utf-8",
            )
            (tr_root / "data" / "polymarket" / "auto_grad_config_overlay.json").write_text(
                json.dumps({
                    "riskless_boxes": {
                        "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T4I_CLOSING_HOUR_DRIFT"],
                    }
                }),
                encoding="utf-8",
            )
            merged_cfg = alt._load_effective_strategy_cfg(tr_root)
            assert merged_cfg is not None
            self.assertIn("T4I_CLOSING_HOUR_DRIFT", (merged_cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks", []))
            conflict_signals = [
                {"market_id": "7681549", "side": "NO", "track_id": "T4I_CLOSING_HOUR_DRIFT", "source": "BARBELL", "ts": base_ts + 15.0, "p_side_model": 0.91},
            ]
            out_bad = alt.classify_losing_trade_forensics(salvage_rec, merged_cfg, barbell_signals=conflict_signals)
            self.assertEqual(out_bad["suggested_classification"], "PLUMBING_0_PARAM", out_bad)
            self.assertIn("Contradictory BARBELL signal", out_bad["rationale"])

    def test_05_registry_and_lf_parity(self) -> None:
        rel_test = "tests/test_pcl182_nfl_prp1_mkr_cap_precheck_vel_and_audit.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertTrue(any(p == rel_test for p, _ in HARVESTER_TEST_MODULES))
        for p in (
            REPO_ROOT / "src" / "polymarket_research" / "riskless_frontier_v4_engine.py",
            REPO_ROOT / "src" / "polymarket_research" / "alpha_124_shadow_daemon.py",
            REPO_ROOT / "src" / "polymarket_research" / "riskless_protocol_v2_expansion.py",
            REPO_ROOT / "src" / "polymarket_research" / "polymarket_live_harvester.py",
            REPO_ROOT / "audit_losing_trades.py",
            REPO_ROOT / rel_test,
        ):
            self.assertNotIn(b"\r\n", p.read_bytes(), f"CRLF detected in {p}")


if __name__ == "__main__":
    unittest.main()
