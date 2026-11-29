"""
Dominus v12.9 Packages A + B Growth Optimization & Plumbing Hardening — Regression & Adversarial Suite:
  A1: B2_BARRIER_NO_LOCK & SP2_NBA_ENDGAME_LOCK maker price floor ($0.50 vs legacy $0.90) while BOND1 stays >= $0.90.
  A2: Thread-safe dict snapshots under concurrent mutation across compute_d1_per_market_notional_cap,
      open_market_notional_usd, compute_sll_and_carry_gatling_budget, and is_market_busy_for_scaling.
  A3: S2_RTDS_EXACT_TWAP_INTEGRATOR preemption of >15s unfilled passive BOND1/MKR_LOCK1 bids while strictly
      preserving LP_2A Fortress, B2, SP2, S2, and partially filled intents.
  A4: STAT_CORRECTION_PLAYER_PROP_RULE (assists/rebounds/steals/blocks) enforces 3600s UMA seasoning with zero
      600s fast-season bypass (replay of mkt=7309517), while resolved props & normal team totals (6995001) pass.
  A5: Per-event & per-cluster diversity selection in evaluate_and_export_v8_lp_cover_floor_candidates caps
      multi-bracket ladders to <= 2 per event_id / cluster_key in Pass 1 while backfilling when < cap_items.
  B1: Fee-exact concave KKT scratch cost adds Polymarket parabolic unwind fee `rate * (m*(1-m))^exp` onto
      sweep_adv_ps & legacy c_scr while preserving exact legacy parity when fee_rate is omitted.
  B2: Schmitt-trigger hysteresis:
      - passes_lp2a_fortress_calm_hard_gate enforces 0.22 entry vs 0.15 exit armor deadband AND blocks active-book
        low-pool gap traps (vol24 >= $2.5k, armor < 0.50, 0 < pool < $50) on entry while allowing dead-calm $14 pools.
      - Phase A1 DUAL_BUY supervision holds 110sh below-bid (between 90sh exit and 150sh entry), evacuates after 15s
        at 75sh (< 90sh), and evacuates instantly at 40sh (< 60sh).
  B3: quad_recenter enabled & safe under DUAL_BUY + defensive_behind_l1_ticks=1; live config JSON passes
      _deep_merge_validated with exact key parity against DEFAULT_HOLISTIC_CONFIG.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import copy
import inspect
import json
import tempfile
import threading
import types
import unittest
from pathlib import Path
from typing import Any, Dict, List

from src.polymarket_research.detectors_microstructure_and_portfolio import InstrumentOrderBook
from src.polymarket_research.full_throttle_pipeline import PeerModuleBridge
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_sll_cand_dispute_guard,
    classify_market_rule_dispute_risk,
    compute_d1_per_market_notional_cap,
    compute_sll_and_carry_gatling_budget,
    is_market_busy_for_scaling,
    maybe_preempt_idle_carry_for_priority_r1,
    open_market_notional_usd,
    passes_uma_bond_dispute_guard,
    register_clinched_ws_watch_cand_impl,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    allocate_concave_lp2a_portfolio,
    passes_lp2a_fortress_calm_hard_gate,
)
from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor
from tests.test_v116_quad_step_in_and_recenter import _seed_dual_buy_slot

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


def _mk_raw_book(bids: List[tuple[float, float]], asks: List[tuple[float, float]], now_ts: float) -> Dict[str, Any]:
    return {
        "best_bid": float(bids[0][0]) if bids else 0.0,
        "best_ask": float(asks[0][0]) if asks else 1.0,
        "tick_size": 0.01,
        "_ws_ts": now_ts,
        "ts": now_ts,
        "bids": [{"price": float(p), "size": float(s)} for p, s in bids],
        "asks": [{"price": float(p), "size": float(s)} for p, s in asks],
    }


class TestV129GrowthAndPlumbing(unittest.TestCase):
    def test_01_live_config_v129_bounds_and_exact_key_parity(self) -> None:
        """B3: Live config matches DEFAULT_HOLISTIC_CONFIG keys exactly and validates cleanly under v12.9 values."""
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_daily_pool_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_est_daily_yield_usd"]), 0.25, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_bid_wall_3c_shares"]), 350.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_liquidity_hard_usd"]), 2000.0, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_entry_midpoint"]), 0.15, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_entry_midpoint"]), 0.85, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_exit_min_midpoint"]), 0.12, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_exit_max_midpoint"]), 0.88, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_tte_days"]), 180.0, places=2)
        self.assertTrue(bool(m_rb["v8_lp_2a_enable_quad_recenter"]))
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_quad_recenter_min_eff"]), 0.50, places=3)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_quad_recenter_cooldown_sec"]), 180.0, places=2)
        # Hard safety invariants strictly preserved
        self.assertEqual(int(m_rb["v8_lp_2a_defensive_behind_l1_ticks"]), 1)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_min_below_bid_3c_shares"]), 150.0, places=2)
        self.assertTrue(bool(m_rb["v8_lp_2a_block_weather_markets"]))
        self.assertTrue(bool(m_rb["v8_lp_2a_strict_calm_mode"]))
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00, places=2)

    def test_02_a1_b2_sp2_maker_floor_accepts_084_while_bond1_keeps_090(self) -> None:
        """A1: B2_BARRIER_NO_LOCK & SP2_NBA_ENDGAME_LOCK pass min_price_floor=$0.50 (not $0.90) while BOND1 enforces $0.90."""
        src = inspect.getsource(PolymarketLiveHarvester.maybe_execute_graduated_single_leg_maker_lock)
        self.assertIn('_is_r1_fill_mkr = sleeve_src in {"B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"}', src)
        self.assertIn("0.50 if (_is_s2_mkr or _is_r1_fill_mkr) else 0.90", src)
        # Verify S2 preemption trigger hook is also wired into maybe_execute_graduated_single_leg_maker_lock
        self.assertIn('"S2_RTDS_EXACT_TWAP_INTEGRATOR"', src)
        self.assertIn("maybe_preempt_idle_carry_for_priority_r1", src)

        def _compute_floor(sleeve_src: str, min_rb: float, is_inv_comp: bool = False) -> float:
            is_s2 = sleeve_src in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
            is_r1 = sleeve_src in {"B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"}
            return max(0.02 if is_inv_comp else (0.50 if (is_s2 or is_r1) else 0.90), min_rb)

        for slv, min_rb, px, expect_ok in (
            ("B2_BARRIER_NO_LOCK", 0.72, 0.84, True),
            ("SP2_NBA_ENDGAME_LOCK", 0.82, 0.86, True),
            ("S2_RTDS_EXACT_TWAP_INTEGRATOR", 0.50, 0.75, True),
            ("BOND1_UMA_RESOLUTION_CARRY", 0.85, 0.87, False),
        ):
            fl = _compute_floor(slv, min_rb)
            self.assertEqual(px >= fl - 1e-9, expect_ok, f"Unexpected floor check for {slv}: px={px}, floor={fl}")

    def test_03_a2_concurrent_dict_mutation_zero_runtime_errors(self) -> None:
        """A2: Concurrent mutations of pending_entry_intents / active_positions never trigger RuntimeError in budget/cap helpers."""
        now_f = 1_795_735_000.0
        pend = {
            f"I_{i}": {
                "market_id": f"M_{i}",
                "inflight_key": f"K_{i}",
                "notional_usd": 6.0,
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            }
            for i in range(50)
        }
        act = {
            f"P_{i}": {
                "market_id": f"M_{i}",
                "notional_usd": 6.0,
                "status": "POSITION_CONFIRMED",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "candle_expiry_ts": now_f + 7200.0,
            }
            for i in range(50)
        }
        h = types.SimpleNamespace(
            pending_entry_intents=pend,
            active_positions=act,
            _last_known_collateral=180.0,
            max_exposure=200.0,
            risk_config={},
            dry_run=True,
            _is_v5_unleashed_active=lambda: True,
        )
        rb = {"gatling_enabled": True, "gatling_fast_gun_reserve_usd": 20.0}
        stop_ev = threading.Event()
        errors: List[str] = []

        def _mutator() -> None:
            n = 100
            while not stop_ev.is_set():
                n += 1
                k = f"DYN_{n % 60}"
                pend[k] = {
                    "market_id": f"M_{n % 30}",
                    "inflight_key": f"K_{n % 60}",
                    "notional_usd": 5.0,
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                }
                act[k] = {
                    "market_id": f"M_{n % 30}",
                    "notional_usd": 5.0,
                    "status": "POSITION_CONFIRMED",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "candle_expiry_ts": now_f + 7200.0,
                }
                pend.pop(f"DYN_{(n - 15) % 60}", None)
                act.pop(f"DYN_{(n - 15) % 60}", None)

        th = threading.Thread(target=_mutator, daemon=True)
        th.start()
        try:
            for i in range(200):
                try:
                    compute_d1_per_market_notional_cap(h)
                    open_market_notional_usd(h, [f"M_{i % 30}"])
                    is_market_busy_for_scaling(h, f"M_{i % 30}")
                    compute_sll_and_carry_gatling_budget(
                        h,
                        40.0,
                        180.0,
                        50.0,
                        "SINGLE_LEG_LOCK",
                        "BOND1_UMA_RESOLUTION_CARRY",
                        True,
                        rb,
                        rem_tte_sec=7200.0,
                        now_ts=now_f,
                        exclude_inflight_key=f"K_{i % 60}",
                    )
                except RuntimeError as exc:
                    errors.append(str(exc))
                    break
        finally:
            stop_ev.set()
            th.join(timeout=2.0)
        self.assertEqual(errors, [], f"Concurrent dict mutation raised RuntimeError: {errors}")

    def test_04_a3_s2_preempts_idle_bond1_while_protecting_lp2a_fortress_and_partial_fills(self) -> None:
        """A3: S2_RTDS_EXACT_TWAP_INTEGRATOR evicts >15s idle BOND1 bid, never LP_2A Fortress / B2 / partial fills."""
        now_ts = 1_795_735_000.0

        async def _run() -> None:
            ev_bond1 = asyncio.Event()
            ev_lp2a = asyncio.Event()
            ev_partial = asyncio.Event()
            ev_b2 = asyncio.Event()

            pend: Dict[str, Dict[str, Any]] = {
                "INT_LP2A": {
                    "live_maker_anchor_inflight": True,
                    "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "inflight_key": "K_LP2A",
                    "ts": now_ts - 600.0,
                    "notional_usd": 20.0,
                    "anchor_bid_px": 0.48,
                    "matched_notional_usd": 0.0,
                },
                "INT_B2": {
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "B2_BARRIER_NO_LOCK",
                    "inflight_key": "K_B2",
                    "ts": now_ts - 300.0,
                    "notional_usd": 10.0,
                    "anchor_bid_px": 0.85,
                    "matched_notional_usd": 0.0,
                },
                "INT_PARTIAL": {
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "inflight_key": "K_PARTIAL",
                    "ts": now_ts - 300.0,
                    "notional_usd": 15.0,
                    "anchor_bid_px": 0.995,
                    "matched_notional_usd": 3.0,
                    "ask_depth_usd": 0.0,
                },
                "INT_BOND1_IDLE": {
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "inflight_key": "K_BOND1_IDLE",
                    "ts": now_ts - 180.0,
                    "notional_usd": 15.0,
                    "anchor_bid_px": 0.996,
                    "matched_notional_usd": 0.0,
                    "ask_depth_usd": 0.0,
                    "effective_velocity_bps_hr": 20.0,
                },
            }

            async def _auto_release_on_set() -> None:
                await ev_bond1.wait()
                pend.pop("INT_BOND1_IDLE", None)
                h._last_known_collateral = 20.0

            h = types.SimpleNamespace(
                dry_run=False,
                pending_entry_intents=pend,
                active_positions={},
                _last_known_collateral=4.0,
                live_bankroll=50.0,
                total_account_equity=50.0,
                max_exposure=50.0,
                risk_config={},
                _maker_anchor_preempt_events={
                    "K_LP2A": ev_lp2a,
                    "K_B2": ev_b2,
                    "K_PARTIAL": ev_partial,
                    "K_BOND1_IDLE": ev_bond1,
                },
                _is_v5_unleashed_active=lambda: True,
                _compute_available_budget=lambda collat, **kw: float(collat),
                _compute_sll_entry_budget=None,
            )
            rel_task = asyncio.create_task(_auto_release_on_set())
            try:
                from unittest import mock

                def _fake_sll_budget(_h, _slv, _mid, collat, *a, **kw):
                    excl = kw.get("exclude_inflight_keys") or ()
                    extra = 15.0 if "K_BOND1_IDLE" in excl else 0.0
                    return float(collat) + extra, 0.0, False

                with mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.compute_sll_entry_budget",
                    side_effect=_fake_sll_budget,
                ):
                    new_bud, evicted = await maybe_preempt_idle_carry_for_priority_r1(
                        h,
                        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                        "MKT_S2_BTC5M",
                        0.96,
                        budget=4.0,
                        collat=4.0,
                        own_mkr_grad=1.0,
                        enforce_b1_v53=True,
                        b1_gov={},
                        rcfg_sll={},
                        gsn_s=1.0,
                        rem_tte_sec=10.0,
                        now_ts=now_ts,
                        dedupe_k="S2_BTC_5M",
                        min_lot_shares=5,
                        evt_rem_mkr=20.0,
                        cand_vel_bps=800.0,
                    )
            finally:
                rel_task.cancel()

            self.assertEqual(evicted, ["K_BOND1_IDLE"])
            self.assertGreaterEqual(new_bud, 15.0)
            self.assertTrue(ev_bond1.is_set())
            self.assertFalse(ev_lp2a.is_set(), "LP_2A Fortress MUST NEVER be preempted by S2!")
            self.assertFalse(ev_b2.is_set(), "B2 MUST NEVER be preempted by S2!")
            self.assertFalse(ev_partial.is_set(), "Partially filled intent MUST NEVER be preempted!")

        asyncio.run(_run())

    def test_05_a4_stat_correction_player_prop_3600s_seasoning_blocks_booker_7309517_allows_resolved_and_totals(self) -> None:
        """A4: NBA assists/rebounds/steals/blocks props require 3600s seasoning (no 600s fast bypass); resolved & totals pass."""
        booker_proposed = {
            "id": "7309517",
            "question": "Devin Booker: Assists O/U 5.5",
            "slug": "devin-booker-assists-7309517",
            "sportsMarketType": "assists",
            "umaResolutionStatus": "proposed",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "asset": "SPORTS_ASSISTS",
            "leg_a_token_id": "TOK_BOOK_Y",
            "leg_a_opp_token_id": "TOK_BOOK_N",
            "leg_a_market_id": "7309517",
            "expiry_ts": 1_795_740_000.0,
            "p_model": 1.0,
        }
        risk_prop = classify_market_rule_dispute_risk(booker_proposed)
        self.assertTrue(risk_prop["dispute_risk"])
        self.assertIn("STAT_CORRECTION_PLAYER_PROP_RULE", risk_prop["reasons"])
        self.assertAlmostEqual(float(risk_prop["min_proposal_age_sec"]), 3600.0, places=2)

        # Unseasoned at 1800s EVEN WITH dual_book_consensus_confirmed=True -> STRICTLY BLOCKED
        self.assertFalse(
            passes_uma_bond_dispute_guard(
                booker_proposed,
                {"proposal_age_sec": 1800.0, "oo_state": "PROPOSED_UNDISPUTED", "dual_book_consensus_confirmed": True},
                allow_pre_book_fast_season=True,
            )
        )
        veto_1800 = check_sll_cand_dispute_guard({**booker_proposed, "proposal_age_sec": 1800.0, "dual_book_consensus_confirmed": True})
        self.assertIsNotNone(veto_1800)
        self.assertIn("3600s", str(veto_1800))

        # WS watchlist registration also blocks unseasoned assists prop!
        h_ws = types.SimpleNamespace(
            dry_run=True,
            active_positions={},
            pending_entry_intents={},
            _clinched_ws_watchlist={},
            _pos_market_ws=None,
        )
        self.assertFalse(register_clinched_ws_watch_cand_impl(h_ws, {**booker_proposed, "proposal_age_sec": 900.0}, now_ts=1_795_735_000.0))

        # Seasoned >= 3600s -> ALLOWED
        self.assertTrue(
            passes_uma_bond_dispute_guard(
                booker_proposed,
                {"proposal_age_sec": 3605.0, "oo_state": "PROPOSED_UNDISPUTED"},
            )
        )
        self.assertIsNone(check_sll_cand_dispute_guard({**booker_proposed, "proposal_age_sec": 3605.0}))

        # Already umaResolutionStatus == "resolved" -> zero dispute risk
        booker_resolved = {**booker_proposed, "umaResolutionStatus": "resolved"}
        self.assertFalse(classify_market_rule_dispute_risk(booker_resolved)["dispute_risk"])

        # Normal team-totals market (6995001 Bournemouth O/U 1.5 goals) -> NOT flagged as stat-correction prop
        bournemouth = {
            "id": "6995001",
            "question": "AFC Bournemouth vs Everton: O/U 1.5",
            "slug": "epl-bou-eve-totals-1pt5",
            "sportsMarketType": "totals",
            "umaResolutionStatus": "proposed",
        }
        self.assertNotIn("STAT_CORRECTION_PLAYER_PROP_RULE", classify_market_rule_dispute_risk(bournemouth)["reasons"])

    def test_06_a5_exporter_per_event_and_cluster_diversity_prevents_anthropic_crowding(self) -> None:
        """A5: Pass 1 caps <=2 brackets per event_id/cluster_key so 5 Anthropic brackets never crowd out distinct events."""
        now_f = 1_795_735_000.0
        end_iso = "2027-03-01T00:00:00Z"
        start_iso = "2026-09-01T00:00:00Z"

        def _mk_book(tok: str, mid: str, cid: str, lbl: str) -> InstrumentOrderBook:
            raw = {
                "bids": [
                    {"price": "0.49", "size": "250"},
                    {"price": "0.48", "size": "250"},
                    {"price": "0.47", "size": "250"},
                    {"price": "0.46", "size": "250"},
                ],
                "asks": [
                    {"price": "0.51", "size": "250"},
                    {"price": "0.52", "size": "250"},
                ],
                "tick_size": "0.01",
                "min_order_size": "5",
            }
            return InstrumentOrderBook.from_raw(
                tok, raw, market_id=mid, condition_id=cid, outcome_label=lbl,
                fee_rate_bps=0.0, fee_exponent=1.0, tick_size=0.01, min_order_size=5.0,
                enable_order_book=True, book_timestamp_sec=now_f,
            )

        events: List[Dict[str, Any]] = []
        books: Dict[str, InstrumentOrderBook] = {}
        rewards_by_cond: Dict[str, Dict[str, float]] = {}

        # 5 high-pool brackets under ONE event ("EV_ANTHROPIC")
        for i in range(5):
            mid = f"M_ANTH_{i}"
            cid = f"0xanth{i:04d}"
            yt, nt = f"YA_{i}", f"NA_{i}"
            rewards_by_cond[cid] = {"daily_pool_usd": 120.0 - i, "rewards_min_size": 20.0, "rewards_max_spread": 5.5}
            books[yt] = _mk_book(yt, mid, cid, "Yes")
            books[nt] = _mk_book(nt, mid, cid, "No")
            events.append({
                "id": "EV_ANTHROPIC",
                "title": "Anthropic 2026 Annual Revenue",
                "slug": "anthropic-2026-revenue",
                "active": True,
                "closed": False,
                "endDate": end_iso,
                "markets": [{
                    "id": mid,
                    "conditionId": cid,
                    "question": f"Will Anthropic 2026 revenue exceed ${10 + i}B?",
                    "slug": f"anthropic-rev-{10 + i}b",
                    "clobTokenIds": json.dumps([yt, nt]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "endDate": end_iso,
                    "startDate": start_iso,
                    "liquidityNum": 8000.0,
                    "volume24hr": 100.0,
                    "rewardsDailyRate": 120.0 - i,
                    "rewardsMinSize": 20.0,
                    "rewardsMaxSpread": 5.5,
                    "orderPriceMinTickSize": 0.01,
                }],
            })

        # 4 distinct lower-pool calm events ("EV_DISTINCT_0..3")
        for j in range(4):
            mid = f"M_DIST_{j}"
            cid = f"0xdist{j:04d}"
            yt, nt = f"YD_{j}", f"ND_{j}"
            rewards_by_cond[cid] = {"daily_pool_usd": 40.0 - j, "rewards_min_size": 20.0, "rewards_max_spread": 5.5}
            books[yt] = _mk_book(yt, mid, cid, "Yes")
            books[nt] = _mk_book(nt, mid, cid, "No")
            events.append({
                "id": f"EV_DISTINCT_{j}",
                "title": f"Distinct Calm Event {j}",
                "slug": f"distinct-calm-event-{j}",
                "active": True,
                "closed": False,
                "endDate": end_iso,
                "markets": [{
                    "id": mid,
                    "conditionId": cid,
                    "question": f"Will municipality {j} approve bridge bond in 2027?",
                    "slug": f"municipality-{j}-bridge-bond-2027",
                    "clobTokenIds": json.dumps([yt, nt]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "endDate": end_iso,
                    "startDate": start_iso,
                    "liquidityNum": 8000.0,
                    "volume24hr": 50.0,
                    "rewardsDailyRate": 40.0 - j,
                    "rewardsMinSize": 20.0,
                    "rewardsMaxSpread": 5.5,
                    "orderPriceMinTickSize": 0.01,
                }],
            })

        lp2a_cfg = {
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_min_liquidity_hard_usd": 2000.0,
            "v8_lp_2a_min_daily_pool_usd": 12.0,
            "v8_lp_2a_min_est_daily_yield_usd": 0.20,
        }
        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as td:
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=Path(td) / "lp_div.json",
                rewards_by_cond=rewards_by_cond,
                reconciled_nav_usd=220.0,
                max_tte_days=365.0,
                max_candidates=6,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.012,
                strict_calm_mode=True,
                min_entry_midpoint=0.15,
                max_entry_midpoint=0.85,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=350.0,
                lp2a_cfg=lp2a_cfg,
                now_ts=now_f,
            )
            cands = (res.get("payload") or {}).get("candidates") or []
            self.assertEqual(len(cands), 6)
            anth_cnt = sum(1 for c in cands if c.get("event_id") == "EV_ANTHROPIC")
            dist_cnt = sum(1 for c in cands if str(c.get("event_id") or "").startswith("EV_DISTINCT_"))
            self.assertEqual(anth_cnt, 2, f"Expected <=2 Anthropic brackets in top 6, got {anth_cnt}")
            self.assertEqual(dist_cnt, 4, f"Expected all 4 distinct calm events in top 6, got {dist_cnt}")

            # When cap_items > Pass 1 unique count (cap=9), Pass 2 backfills remaining Anthropic brackets
            res_bf = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=Path(td) / "lp_bf.json",
                rewards_by_cond=rewards_by_cond,
                reconciled_nav_usd=220.0,
                max_tte_days=365.0,
                max_candidates=9,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.012,
                strict_calm_mode=True,
                min_entry_midpoint=0.15,
                max_entry_midpoint=0.85,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=350.0,
                lp2a_cfg=lp2a_cfg,
                now_ts=now_f,
            )
            self.assertEqual(len((res_bf.get("payload") or {}).get("candidates") or []), 9)

    def test_07_b1_fee_exact_kkt_penalizes_5pct_midbook_unwind_fee_and_keeps_legacy_parity(self) -> None:
        """B1: 5%-fee mid=0.50 market faces +$0.0125/sh taker unwind drag in KKT vs identical 0%-fee market."""
        base_pool = {
            "daily_pool_usd": 45.0,
            "alpha_q_factor": 0.70,
            "competing_pool_q_upper_bound": 400.0,
            "rewards_min_size": 20.0,
            "unit_cost_usd": 0.96,
            "worst_case_single_fill_pnl_per_share": 0.0,
            "p_fill_scratch": 0.15,
            "yes_bid_wall_3c": 600.0,
            "no_bid_wall_3c": 600.0,
            "volume_24hr": 1500.0,
            "market_liquidity_usd": 6000.0,
            "market_age_hours": 300.0,
            "midpoint": 0.50,
        }
        p_zero = {**base_pool, "market_id": "M_ZERO_FEE", "event_id": "E_ZERO", "fee_rate": 0.0, "fee_exponent": 1.0}
        p_fee5 = {**base_pool, "market_id": "M_FIVE_FEE", "event_id": "E_FIVE", "fee_rate": 0.05, "fee_exponent": 1.0}
        p_legacy = {k: v for k, v in p_zero.items() if k not in ("fee_rate", "fee_exponent", "midpoint")}

        res = allocate_concave_lp2a_portfolio(
            [p_zero, p_fee5],
            max_slots=2,
            max_slot_usd=35.0,
            max_total_usd=60.0,
            max_cluster_usd=40.0,
            max_scratch_usd=1.0,
        )
        by_mid = {a["market_id"]: a for a in res["allocations"]}
        self.assertIn("M_ZERO_FEE", by_mid)
        self.assertIn("M_FIVE_FEE", by_mid)
        self.assertGreater(
            float(by_mid["M_ZERO_FEE"]["expected_net_usd_day"]),
            float(by_mid["M_FIVE_FEE"]["expected_net_usd_day"]),
            "0%-fee twin MUST beat 5%-fee mid-book market on net daily EV!",
        )
        self.assertGreater(
            float(by_mid["M_FIVE_FEE"]["expected_scratch_drag_usd_day"]),
            float(by_mid["M_ZERO_FEE"]["expected_scratch_drag_usd_day"]),
            "5%-fee market MUST reflect parabolic taker unwind fee in expected_scratch_drag_usd_day!",
        )

        # Legacy dict with no fee_rate/midpoint produces identical output to explicit fee_rate=0.0
        res_z = allocate_concave_lp2a_portfolio([p_zero], max_slots=1, max_slot_usd=30.0, max_total_usd=30.0)
        res_l = allocate_concave_lp2a_portfolio([p_legacy], max_slots=1, max_slot_usd=30.0, max_total_usd=30.0)
        self.assertAlmostEqual(
            float(res_z["allocations"][0]["expected_net_usd_day"]),
            float(res_l["allocations"][0]["expected_net_usd_day"]),
            places=6,
        )

    def test_08_b2_schmitt_trigger_armor_gap_trap_and_below_bid_hysteresis(self) -> None:
        """B2: Entry requires armor>=0.22 & blocks active <$50/d gap-trap (mkt=653446); exit holds >=0.15 & >=90sh below-bid."""
        # 1. Armor hysteresis: vol=$4000, wall=720 -> armor = 720/4000 = 0.18 (between 0.15 exit and 0.22 entry)
        ok_entry, rsn_entry = passes_lp2a_fortress_calm_hard_gate(
            720.0, 4000.0, market_liquidity_usd=5000.0, market_age_hours=400.0,
            strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True, daily_pool_usd=80.0,
        )
        self.assertFalse(ok_entry)
        self.assertTrue(rsn_entry.startswith("LP2A_FORTRESS_LOW_ARMOR_RATIO:"))

        ok_hold, rsn_hold = passes_lp2a_fortress_calm_hard_gate(
            720.0, 4000.0, market_liquidity_usd=5000.0, market_age_hours=400.0,
            strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=False, daily_pool_usd=80.0,
        )
        self.assertTrue(ok_hold, f"Active slot at armor=0.18 >= 0.15 exit MUST hold without churn, got {rsn_hold}")

        # 2. Active-book low-pool gap-trap (replay of mkt=653446: vol=$5,000, wall=1,500 -> armor=0.30, pool=$24/d)
        ok_trap, rsn_trap = passes_lp2a_fortress_calm_hard_gate(
            1500.0, 5000.0, market_liquidity_usd=6000.0, market_age_hours=500.0,
            strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True, daily_pool_usd=24.0,
        )
        self.assertFalse(ok_trap)
        self.assertTrue(rsn_trap.startswith("LP2A_FORTRESS_ACTIVE_BOOK_LOW_POOL_GAP_TRAP:"))

        # Dead-calm $14/d pool (vol=$100, wall=500 -> armor=5.0) passes entry cleanly!
        ok_calm14, rsn_calm14 = passes_lp2a_fortress_calm_hard_gate(
            500.0, 100.0, market_liquidity_usd=2500.0, market_age_hours=500.0,
            strict_calm_mode=True, min_liquidity_hard_usd=2000.0, for_entry=True, daily_pool_usd=14.0,
        )
        self.assertTrue(ok_calm14, f"Dead-calm $14/d pool MUST pass entry cleanly, got {rsn_calm14}")

        # 3. Phase A1 DUAL_BUY BELOW_BID_AIR_POCKET Schmitt-trigger hysteresis:
        # entry=150sh -> exit threshold = max(0.60*150, 2*20) = 90sh; instant panic = 0.40*150 = 60sh.
        now_f = 1_795_735_000.0
        rb_cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": False,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 350.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_liquidity_hard_usd": 2000.0,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "v8_lp_2a_exit_min_midpoint": 0.12,
            "v8_lp_2a_exit_max_midpoint": 0.88,
            "v8_lp_2a_max_tte_days": 365.0,
            "v8_lp_2a_front_exposed_wait_sec": 15.0,
        }

        def _make_supervised_harvester(below_sz: float) -> _DummyHarvester:
            bk_y = _mk_raw_book(
                [(0.49, 250.0), (0.48, 220.0), (0.47, below_sz)],
                [(0.51, 250.0), (0.52, 250.0)],
                now_f,
            )
            bk_n = _mk_raw_book(
                [(0.49, 250.0), (0.48, 220.0), (0.47, below_sz)],
                [(0.51, 250.0), (0.52, 250.0)],
                now_f,
            )
            ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
            h = _DummyHarvester(ex, cfg=rb_cfg, cands=[], books={"Y_DB": bk_y, "N_DB": bk_n}, now_ts=now_f)
            _seed_dual_buy_slot(h, ex, now_f=now_f, b_yes=0.48, b_no=0.48, q_sh=20.0, pool=40.0, max_sp_c=5.5)
            return h

        from unittest import mock

        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_allow_managed_loss_quoter": True,
                "paused_riskless_sleeves": [],
            },
        ):
            # 110sh below bid (between 90sh exit and 150sh entry): MUST HOLD even after 30s!
            h110 = _make_supervised_harvester(110.0)
            try:
                step_v8_lp_2a_cover_floor_orchestrator(h110, now_ts=now_f)
                for bk in h110._ws_books.values():
                    bk["_ws_ts"] = now_f + 30.0
                    bk["ts"] = now_f + 30.0
                step_v8_lp_2a_cover_floor_orchestrator(h110, now_ts=now_f + 30.0)
                self.assertIn("LP2A_DB_TEST1_YES", h110.pending_entry_intents, "110sh >= 90sh exit hysteresis MUST hold!")
            finally:
                h110.cleanup()

            # 75sh below bid (between 60sh panic and 90sh exit): holds at t=0, evacuates at t=+20s!
            h75 = _make_supervised_harvester(75.0)
            try:
                step_v8_lp_2a_cover_floor_orchestrator(h75, now_ts=now_f)
                self.assertIn("LP2A_DB_TEST1_YES", h75.pending_entry_intents, "75sh >= 60sh panic MUST debounce for 15s first!")
                for bk in h75._ws_books.values():
                    bk["_ws_ts"] = now_f + 20.0
                    bk["ts"] = now_f + 20.0
                step_v8_lp_2a_cover_floor_orchestrator(h75, now_ts=now_f + 20.0)
                self.assertNotIn("LP2A_DB_TEST1_YES", h75.pending_entry_intents, "75sh < 90sh for >=15s MUST evacuate cleanly!")
            finally:
                h75.cleanup()

            # 40sh below bid (< 60sh catastrophic): instant 0s evacuation!
            h40 = _make_supervised_harvester(40.0)
            try:
                step_v8_lp_2a_cover_floor_orchestrator(h40, now_ts=now_f)
                self.assertNotIn("LP2A_DB_TEST1_YES", h40.pending_entry_intents, "40sh < 60sh catastrophic collapse MUST evacuate at 0s!")
            finally:
                h40.cleanup()

    def test_09_b3_quad_recenter_works_under_dual_buy_behind_l1_and_respects_behind_l1_wall(self) -> None:
        """B3: quad_recenter fires in DUAL_BUY with defensive_behind_l1_ticks=1 when midpoint drifts and new L1-1 sits behind wall."""
        now_f = 1_795_735_000.0
        rb_cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_quad_recenter_min_eff": 0.50,
            "v8_lp_2a_quad_recenter_cooldown_sec": 180.0,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 350.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_liquidity_hard_usd": 2000.0,
            "v8_lp_2a_min_entry_midpoint": 0.15,
            "v8_lp_2a_max_entry_midpoint": 0.85,
            "v8_lp_2a_exit_min_midpoint": 0.12,
            "v8_lp_2a_exit_max_midpoint": 0.88,
            "v8_lp_2a_max_tte_days": 365.0,
            "v8_lp_2a_front_exposed_wait_sec": 15.0,
        }
        bk_y = _mk_raw_book(
            [(0.52, 250.0), (0.51, 250.0), (0.50, 250.0), (0.49, 250.0), (0.48, 250.0), (0.47, 250.0)],
            [(0.54, 250.0), (0.55, 250.0)],
            now_f,
        )
        bk_n = _mk_raw_book(
            [(0.46, 250.0), (0.45, 250.0), (0.44, 250.0), (0.43, 250.0)],
            [(0.48, 250.0), (0.49, 250.0)],
            now_f,
        )
        ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
        h = _DummyHarvester(ex, cfg=rb_cfg, cands=[], books={"Y_DB": bk_y, "N_DB": bk_n}, now_ts=now_f)
        _seed_dual_buy_slot(
            h, ex, now_f=now_f, b_yes=0.49, b_no=0.45, q_sh=20.0, pool=60.0, max_sp_c=5.5, last_repeg_ts=now_f - 400.0
        )
        from unittest import mock

        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertIn("LP2A_DB_TEST1_YES", h.pending_entry_intents)
            it_y = h.pending_entry_intents["LP2A_DB_TEST1_YES"]
            it_n = h.pending_entry_intents["LP2A_DB_TEST1_NO"]
            self.assertAlmostEqual(
                float(it_y["bid_px"]),
                0.51,
                places=3,
                msg="quad_recenter MUST lift stale YES bid 0.49 -> 0.51 behind L1=0.52!",
            )
            self.assertLess(float(it_y["bid_px"]), 0.52, "Re-centered YES bid MUST remain strictly behind external L1!")
            self.assertLess(float(it_n["bid_px"]), 0.46, "Re-centered NO bid MUST remain strictly behind external L1!")
        finally:
            h.cleanup()

    def test_10_v1291_hydrate_s2_shm_blocks_cex_proxy_zec_allows_polybolt_v2(self) -> None:
        """v12.9.1 PLUMBING_0_PARAM: SHM hydrator & read_shm_usd_anchor MUST block synthetic cex_proxy ZEC ticks."""
        import os
        from collections import deque
        from unittest import mock
        from src.polymarket_research import exact_twap_lock_engine as et_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import hydrate_fast_s2_from_shm

        now_f = 1_795_735_200.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # ZEC replay: chainlink_source='cex_proxy' with chainlink_basis_anchored=True (exact 22:49Z bug!)
            (td_p / "pm_fast_tick_ZEC.json").write_text(
                json.dumps({
                    "timestamp_unix": now_f,
                    "asset": "ZEC",
                    "chainlink_proxy_spot": 682.81,
                    "chainlink_source": "cex_proxy",
                    "chainlink_basis_anchored": True,
                }),
                encoding="utf-8",
            )
            # BTC authentic polybolt_v2 feed
            (td_p / "pm_fast_tick_BTC.json").write_text(
                json.dumps({
                    "timestamp_unix": now_f,
                    "asset": "BTC",
                    "chainlink_proxy_spot": 60361.05,
                    "chainlink_source": "polybolt_v2",
                    "chainlink_basis_anchored": True,
                }),
                encoding="utf-8",
            )
            dm = types.SimpleNamespace(
                single_scan=False,
                chainlink_open_cache={},
                usd_spot_hist={"ZEC": deque(maxlen=200), "BTC": deque(maxlen=200)},
            )
            with mock.patch.dict(os.environ, {"PM_FAST_TICK_DIR": str(td_p)}):
                hydrate_fast_s2_from_shm(dm, now_f)
            self.assertEqual(len(dm.usd_spot_hist["ZEC"]), 0, "Synthetic cex_proxy ZEC ticks MUST NOT enter usd_spot_hist!")
            self.assertEqual(len(dm.usd_spot_hist["BTC"]), 1, "Authentic polybolt_v2 BTC ticks MUST hydrate cleanly!")

            with mock.patch.object(et_mod, "SHM_DIR", td_p):
                z_anc = et_mod.read_shm_usd_anchor("ZEC", now_f)
                b_anc = et_mod.read_shm_usd_anchor("BTC", now_f)
            self.assertEqual(z_anc.get("chainlink_source"), "cex_proxy")
            self.assertEqual(b_anc.get("chainlink_source"), "polybolt_v2")

    def test_11_v1291_s2_tier3_taker_blocks_066_coinflip_allows_090_and_tier1_btc(self) -> None:
        """v12.9.1 PLUMBING_0_PARAM: Tier-3 S2 taker requires ask_px >= $0.85 (blocks ZEC $0.66 coin-flip replay)."""
        from unittest import mock
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import maybe_emit_s2_live_locks

        now_f = 1_795_733_392.0
        end_ts = 1_795_733_400.0
        # 52 ticks strongly below open ($702.67 -> $702.10) so z < -4.0 on DOWN
        ticks_zec = [(end_ts - 60.0 + float(i), 702.10) for i in range(52)]
        ticks_btc = [(end_ts - 60.0 + float(i), 59_800.0) for i in range(52)]

        def _run_emit(asset: str, k_open: float, ticks, ask_dn: float) -> List[Dict[str, Any]]:
            emitted: List[Dict[str, Any]] = []
            dm = types.SimpleNamespace(
                _best_ask_sz=lambda b: ((float(b["asks"][0]["price"]), float(b["asks"][0]["size"])) if (b and b.get("asks")) else (1.0, 0.0)),
                emit_live_single_leg_lock_candidate=lambda **kw: emitted.append(kw) or True,
            )
            spec = types.SimpleNamespace(
                asset=asset, horizon="5m", twap_lookback_sec=60.0, market_id=f"m_{asset}",
                condition_id=f"0x{asset}", up_token=f"{asset}_up", down_token=f"{asset}_dn",
                fee_rate=0.07, fee_exponent=1.0, neg_risk=False, end_ts=end_ts,
            )
            bks = {
                f"{asset}_dn": {"asks": [{"price": ask_dn, "size": 30.0}], "bids": [{"price": round(ask_dn - 0.01, 2), "size": 30.0}]},
                f"{asset}_up": {"asks": [{"price": round(1.0 - ask_dn + 0.01, 2), "size": 30.0}], "bids": [{"price": round(1.0 - ask_dn, 2), "size": 30.0}]},
            }
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {
                    "strict_pure_riskless_mode": False,
                    "enable_s2_twap_lock_live": True,
                    "s2_disable_tier3_live_taker": False,
                    "paused_riskless_sleeves": [],
                },
            ):
                maybe_emit_s2_live_locks(
                    dm, spec=spec, k_open=k_open, eval_now=now_f, rem_sec=8.0, samples=ticks,
                    off_twap_60=None, bks_s2=bks, logger_obj=types.SimpleNamespace(info=lambda *a, **k: None),
                )
            return emitted

        # Exact ZEC 7358811 replay ($0.66 ask) and <$0.92 Tier-3 ask: MUST BE BLOCKED!
        self.assertEqual(_run_emit("ZEC", 702.67, ticks_zec, 0.66), [], "Tier-3 ZEC $0.66 taker MUST be blocked!")
        self.assertEqual(_run_emit("ZEC", 702.67, ticks_zec, 0.90), [], "Tier-3 ZEC <$0.92 taker MUST be blocked!")
        # Tier-3 ZEC with >=$0.92 book consensus ($0.93 ask): ALLOWED when authentic Chainlink data is fed!
        self.assertEqual(len(_run_emit("ZEC", 702.67, ticks_zec, 0.93)), 1)
        # Tier-1 BTC blocked on basis-divergence coin-flip ($0.66 < $0.85), allowed at $0.88!
        self.assertEqual(_run_emit("BTC", 60_000.0, ticks_btc, 0.66), [], "Tier-1 BTC <$0.85 basis-divergence taker MUST be blocked!")
        self.assertEqual(len(_run_emit("BTC", 60_000.0, ticks_btc, 0.88)), 1)

    def test_12_v1291_supp_gamma_scan_enforces_min_daily_pool_blocks_7usd_bills(self) -> None:
        """v12.9.1 PLUMBING_0_PARAM: _fetch_supplementary_top_lp2a_reward_markets enforces min_daily_pool_usd (blocks $7/d 1357374)."""
        from unittest import mock
        from src.polymarket_research.full_throttle_pipeline import _fetch_supplementary_top_lp2a_reward_markets

        now_ts = 1_795_735_000.0
        end_iso = "2027-02-01T00:00:00Z"
        created_iso = "2026-09-01T00:00:00Z"
        bills_7 = {
            "id": "1357374", "conditionId": "0xbills7", "question": "Will the Buffalo Bills win the 2027 NFL league championship?",
            "slug": "buffalo-bills-2027-nfl", "active": True, "closed": False, "archived": False, "acceptingOrders": True,
            "rewardsDailyRate": 7.0, "rewardsMinSize": 20.0, "rewardsMaxSpread": 4.5, "liquidityNum": 172000.0, "volume24hr": 500.0,
            "endDate": end_iso, "createdAt": created_iso, "clobTokenIds": json.dumps(["tb_y", "tb_n"]), "outcomes": json.dumps(["Yes", "No"]),
        }
        calm_15 = {
            "id": "9915000", "conditionId": "0xcalm15", "question": "Will municipality X approve bridge bond in 2027?",
            "slug": "muni-x-bridge-2027", "active": True, "closed": False, "archived": False, "acceptingOrders": True,
            "rewardsDailyRate": 15.0, "rewardsMinSize": 20.0, "rewardsMaxSpread": 4.5, "liquidityNum": 8000.0, "volume24hr": 100.0,
            "endDate": end_iso, "createdAt": created_iso, "clobTokenIds": json.dumps(["tc_y", "tc_n"]), "outcomes": json.dumps(["Yes", "No"]),
        }

        class _Resp:
            def __init__(self, obj): self._b = json.dumps(obj).encode("utf-8")
            def read(self): return self._b
            def __enter__(self): return self
            def __exit__(self, *a): return False

        class _Cli:
            def fetch_clob_books_batched(self, toks):
                return ({t: {"bids": [{"price": "0.49", "size": "500"}], "asks": [{"price": "0.51", "size": "500"}]} for t in toks}, {})

        with mock.patch(
            "urllib.request.urlopen",
            side_effect=lambda req, timeout=8.0: _Resp([bills_7, calm_15] if "offset=0" in str(getattr(req, "full_url", req)) else []),
        ):
            evs, _ = _fetch_supplementary_top_lp2a_reward_markets(
                _Cli(),
                max_tte_days=180.0,
                max_pages=1,
                max_liquidity_pages=1,
                strict_calm_mode=True,
                block_weather_markets=True,
                enable_clob_rewards_deep_discovery=False,
                min_daily_pool_usd=12.0,
                min_liquidity_hard_usd=2000.0,
                now_ts=now_ts,
            )
        mids = [str(ev["markets"][0]["id"]) for ev in evs]
        self.assertNotIn("1357374", mids, "$7/d pool MUST be filtered when min_daily_pool_usd=12.0!")
        self.assertIn("9915000", mids, "$15/d pool MUST pass when min_daily_pool_usd=12.0!")

    def test_13_v1291_high_fee_active_low_pool_blocks_giants_mbappe_preserves_1pct_and_mega_fortresses(self) -> None:
        """v12.9.2: Block 5%-fee active-churn traps (Anthropic $400/d -$0.97 NET, Giants, Mbappe) while preserving 1%-fee & ultra-calm 5% Fortresses."""
        # Blocked on entry: Anthropic $400/d mega-wall active churn (7360808/7360811), Giants 1447965, Mbappe 4370533
        for wall, vol, liq, pool, lbl in (
            (12577.0, 2064.0, 16942.0, 400.0, "Anthropic 7360808 $400/d mega-wall churn"),
            (13869.0, 3431.0, 17355.0, 400.0, "Anthropic 7360811 $400/d mega-wall churn"),
            (900.0, 2159.0, 10215.0, 13.0, "Giants 1447965"),
            (1200.0, 2202.0, 6770.0, 30.0, "Mbappe 4370533"),
        ):
            ok, rsn = passes_lp2a_fortress_calm_hard_gate(
                wall, vol, market_liquidity_usd=liq, market_age_hours=500.0,
                strict_calm_mode=True, min_liquidity_hard_usd=3000.0,
                for_entry=True, daily_pool_usd=pool, fee_rate=0.05,
            )
            self.assertFalse(ok, f"{lbl} MUST be blocked as high-fee active churn!")
            self.assertTrue(rsn.startswith("LP2A_FORTRESS_HIGH_FEE_ACTIVE_"))

        # Supervision (for_entry=False) also evacuates Anthropic 7360811 (v24=$3,431 >= $1,800) at $0 loss,
        # while Schmitt deadband holds moderate 5% pool at v24=$1,500 (< $1,800 exit)
        ok_sup_anth, rsn_sup_anth = passes_lp2a_fortress_calm_hard_gate(
            13869.0, 3431.0, market_liquidity_usd=17355.0, market_age_hours=500.0,
            strict_calm_mode=True, min_liquidity_hard_usd=3000.0,
            for_entry=False, daily_pool_usd=400.0, fee_rate=0.05,
        )
        self.assertFalse(ok_sup_anth, "Active Anthropic 7360811 (v24=$3,431) MUST evacuate on supervision!")
        self.assertTrue(rsn_sup_anth.startswith("LP2A_FORTRESS_HIGH_FEE_ACTIVE_CHURN:"))

        ok_sup_hyst, _ = passes_lp2a_fortress_calm_hard_gate(
            5000.0, 1500.0, market_liquidity_usd=15000.0, market_age_hours=500.0,
            strict_calm_mode=True, min_liquidity_hard_usd=3000.0,
            for_entry=False, daily_pool_usd=200.0, fee_rate=0.05,
        )
        self.assertTrue(ok_sup_hyst, "Schmitt deadband ($1,500 < $1,800 exit) MUST hold active slot without churn!")

        # Preserved: 1%-fee Fortresses (Lindsay Clancy $7.4k/d, Macy's $2.4k/d, Lutnick, Gov Shutdown)
        # + 5%-fee ultra-calm (<$1.2k/d vol) winners (Cybercab $105/d, NVIDIA $201/d, Sabalenka $475/d)
        for wall, vol, liq, pool, fr, lbl in (
            (17539.0, 7439.0, 45383.0, 175.0, 0.01, "Lindsay Clancy 1%"),
            (2500.0, 2355.0, 8315.0, 300.0, 0.01, "Macys Balloon 1%"),
            (9848.0, 122.0, 30754.0, 200.0, 0.01, "Lutnick 1%"),
            (6822.0, 457.0, 26094.0, 20.0, 0.01, "Gov Shutdown 1%"),
            (2031.0, 105.0, 5195.0, 45.0, 0.05, "Cybercab 5% ultra-calm"),
            (17600.0, 201.0, 23605.0, 400.0, 0.05, "NVIDIA 5% $400/d ultra-calm"),
            (10877.0, 475.0, 64623.0, 37.0, 0.05, "Sabalenka 5% ultra-calm"),
        ):
            ok, rsn = passes_lp2a_fortress_calm_hard_gate(
                wall, vol, market_liquidity_usd=liq, market_age_hours=500.0,
                strict_calm_mode=True, min_liquidity_hard_usd=3000.0,
                for_entry=True, daily_pool_usd=pool, fee_rate=fr,
            )
            self.assertTrue(ok, f"{lbl} MUST pass cleanly, got {rsn}")

    def test_14_v12101_quad_recenter_honors_cooldown_from_entry_ts_no_61s_bypass(self) -> None:
        """v12.10.1 PLUMBING_0_PARAM: Brand-new DUAL_BUY slot honors quad_recenter_cooldown_sec from entry_ts (blocks 61s churn)."""
        now_f = 1_795_788_000.0
        rb_cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_quad_recenter_min_eff": 0.50,
            "v8_lp_2a_quad_recenter_cooldown_sec": 180.0,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
            "v8_lp_2a_max_tte_days": 180.0,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
        }
        bk_y = _mk_raw_book(
            [(0.52, 250.0), (0.51, 250.0), (0.50, 250.0), (0.49, 250.0), (0.48, 250.0), (0.47, 250.0)],
            [(0.54, 250.0), (0.55, 250.0)],
            now_f,
        )
        bk_n = _mk_raw_book(
            [(0.46, 250.0), (0.45, 250.0), (0.44, 250.0), (0.43, 250.0)],
            [(0.48, 250.0), (0.49, 250.0)],
            now_f,
        )
        ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
        h = _DummyHarvester(ex, cfg=rb_cfg, cands=[], books={"Y_DB": bk_y, "N_DB": bk_n}, now_ts=now_f)
        _seed_dual_buy_slot(
            h, ex, now_f=now_f, b_yes=0.49, b_no=0.45, q_sh=20.0, pool=60.0, max_sp_c=5.5, last_repeg_ts=0.0
        )
        # Replay exact 4095933 / 4095931 live bug: brand-new slot entered 65s ago with _lp2a_last_repeg_ts=0.0!
        h.pending_entry_intents["LP2A_DB_TEST1_YES"]["entry_ts"] = now_f - 65.0
        h.pending_entry_intents["LP2A_DB_TEST1_NO"]["entry_ts"] = now_f - 65.0
        from unittest import mock

        try:
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "paused_riskless_sleeves": [],
                },
            ):
                # At t = entry + 65s (< 180s cooldown): MUST NOT quad-recenter!
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
                self.assertAlmostEqual(
                    float(h.pending_entry_intents["LP2A_DB_TEST1_YES"]["bid_px"]),
                    0.49,
                    places=3,
                    msg="Brand-new slot (65s < 180s cooldown) MUST NOT bypass quad_recenter_cooldown_sec!",
                )
                # At t = entry + 190s (>= 180s cooldown): quad_recenter fires cleanly behind L1!
                t_after = now_f + 125.0
                for bk in h._ws_books.values():
                    bk["_ws_ts"] = t_after
                    bk["ts"] = t_after
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=t_after)
                self.assertAlmostEqual(
                    float(h.pending_entry_intents["LP2A_DB_TEST1_YES"]["bid_px"]),
                    0.51,
                    places=3,
                    msg="After >=180s from entry_ts, quad_recenter MUST lift stale bid 0.49 -> 0.51 behind L1=0.52!",
                )
        finally:
            h.cleanup()

    def test_15_v1311_existing_s2_orders_never_self_cancel_on_open_r1_risk_and_prepost_caps_burst(self) -> None:
        """v13.1.1 PLUMBING_0_PARAM: Already-resting S2/B2/SP2 orders must NOT self-cancel on open_r1_risk_usd,
        while new entries honor pre-post + open R1 risk cap and realized daily breakers still cancel resting orders!"""
        import time as _t15
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            evaluate_r1_and_faml_daily_loss_breaker,
        )

        now_f = _t15.time()
        rb_cfg = {
            "strict_pure_riskless_mode": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "enable_r1_daily_loss_breaker": True,
            "enable_s2_twap_lock_live": True,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
            "isolate_faml_and_r1_daily_loss_breakers": True,
        }
        cand_s2 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            "asset": "BTC",
            "p_model": 0.992,
            "rem_sec": 24.0,
            "s2_z_score": 4.5,
            "s2_n_locked": 2,
        }
        live_harv = types.SimpleNamespace(
            dry_run=False,
            executor=types.SimpleNamespace(client=types.SimpleNamespace(is_real=True)),
            active_positions={},
            pending_entry_intents={
                "S2_BTC": {"sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "notional_usd": 4.955},
                "S2_ETH": {"sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "notional_usd": 4.955},
                "S2_XRP": {"sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "notional_usd": 4.955},
            },
            closed_positions=[],
            _prepost_r1_reserved_usd={},
        )
        # 1. New entry admission (`for_existing_order=False`) MUST still block stacked open R1 risk >= $12.00
        veto_new = check_strict_pure_riskless_candidate_gate(
            live_harv, cand_s2, rb_cfg, is_maker=True, for_existing_order=False
        )
        self.assertIsNotNone(veto_new)
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto_new))

        # 2. Supervision of ALREADY-RESTING S2 order (`for_existing_order=True`) MUST return None (no mutual self-cancel!)
        veto_existing = check_strict_pure_riskless_candidate_gate(
            live_harv, cand_s2, rb_cfg, is_maker=True, for_existing_order=True
        )
        self.assertIsNone(veto_existing, f"Already-resting S2 order MUST NOT self-cancel on open_r1_risk: {veto_existing}")

        # 3. Pre-post concurrent admission (`_prepost_r1_reserved_usd` + `candidate_notional_usd`) blocks 3rd concurrent S2 before HTTP POST
        live_harv.pending_entry_intents = {}
        live_harv._prepost_r1_reserved_usd = {"S2_BTC": 4.955, "S2_ETH": 4.955}
        veto_3rd = evaluate_r1_and_faml_daily_loss_breaker(
            live_harv, rb_cfg, sleeve="S2_RTDS_EXACT_TWAP_INTEGRATOR", now_ts=now_f,
            include_open_risk=True, candidate_notional_usd=4.955,
        )
        self.assertIsNotNone(veto_3rd)
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto_3rd))

        # 4. Realized daily loss breach ($7.60 net dd >= $7.50) MUST STILL cancel already-resting orders (`for_existing_order=True`)!
        live_harv.closed_positions = [
            {"sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "net_pnl_usd": -7.60, "won": False, "exit_ts": now_f - 60.0}
        ]
        veto_real_dd = check_strict_pure_riskless_candidate_gate(
            live_harv, cand_s2, rb_cfg, is_maker=True, for_existing_order=True
        )
        self.assertIsNotNone(veto_real_dd)
        self.assertIn("DAILY_LOSS_CAP_REACHED", str(veto_real_dd))

    def test_16_v1311_d1_post_exchange_maintenance_425_503_cooldown(self) -> None:
        """v13.1.1 PLUMBING_0_PARAM (Check #62): Non-atomic 2-leg D1 boxes veto for 10m after HTTP 425/503 maintenance."""
        import time as _t16
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            note_clob_exchange_maintenance_event,
        )

        now_f = _t16.time()
        rb_cfg = {"strict_pure_riskless_mode": True}
        d1_cand = {
            "box_type": "DOMINANCE",
            "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "asset": "BTC",
            "leg_a_market_id": "111",
            "leg_b_market_id": "222",
            "leg_a_token_id": "TA",
            "leg_b_token_id": "TB",
            "leg_a_side": "UP",
            "leg_b_side": "DOWN",
            "leg_a_strike": 60000.0,
            "leg_b_strike": 60500.0,
        }
        ex_m = types.SimpleNamespace(client=types.SimpleNamespace(is_real=True))
        harv_m = types.SimpleNamespace(dry_run=False, executor=ex_m, active_positions={}, pending_entry_intents={}, closed_positions=[])

        # Normal non-maintenance error (e.g. 400 tick size) must NOT trigger cooldown
        self.assertFalse(note_clob_exchange_maintenance_event(ex_m, RuntimeError("status_code=400 invalid tick"), now_ts=now_f))
        self.assertEqual(getattr(ex_m, "_last_exchange_maint_425_503_ts", 0.0), 0.0)

        # HTTP 503 Service Unavailable or 425 Too Early stamps cooldown and vetoes D1 2-leg taker for 600s
        self.assertTrue(note_clob_exchange_maintenance_event(ex_m, RuntimeError("PolyApiException[status_code=503, Service Unavailable]"), now_ts=now_f - 180.0))
        veto_d1 = check_strict_pure_riskless_candidate_gate(harv_m, d1_cand, rb_cfg, is_maker=False)
        self.assertIsNotNone(veto_d1)
        self.assertIn("D1_POST_EXCHANGE_MAINTENANCE_COOLDOWN", str(veto_d1))

        # After 605s (> 600s cooldown), D1 cooldown clears cleanly
        ex_m._last_exchange_maint_425_503_ts = now_f - 605.0
        veto_after = check_strict_pure_riskless_candidate_gate(harv_m, d1_cand, rb_cfg, is_maker=False)
        self.assertFalse(str(veto_after or "").startswith("D1_POST_EXCHANGE_MAINTENANCE_COOLDOWN"))

    def test_17_v1312_not_scoring_never_loops_same_price_repeg_evacuates_with_1h_cooldown(self) -> None:
        """v13.1.2 PLUMBING_0_PARAM (Check #64): Replay mkt=7001783 (rewardsMinSize bumped 20->50):
        when are_orders_scoring returns False >=120s and optimal prices are unchanged (0.65/0.32),
        DUAL_BUY MUST NOT cancel & re-post identical prices in a loop; it MUST evacuate at $0.00 loss
        with DUAL_BUY_CANCELLED_ZERO_LOSS_NOT_SCORING and set a 3600s re-entry cooldown."""
        now_f = 1_795_803_000.0
        rb_cfg = {
            "enable_v8_lp_2a_cover_floor_live": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
            "v8_lp_2a_max_tte_days": 180.0,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
        }
        # Exact mkt=7001783 book: L1 YES 0.66/0.67, L1 NO 0.33/0.34, resting bids 0.65 / 0.32 behind L1
        bk_y = _mk_raw_book(
            [(0.66, 1750.0), (0.65, 680.0), (0.64, 400.0), (0.63, 300.0), (0.62, 300.0)],
            [(0.67, 500.0), (0.68, 500.0)],
            now_f,
        )
        bk_n = _mk_raw_book(
            [(0.33, 1750.0), (0.32, 470.0), (0.31, 400.0), (0.30, 300.0), (0.29, 300.0)],
            [(0.34, 500.0), (0.35, 500.0)],
            now_f,
        )
        ex = _FakeDualBuyExecutor(collat=200.0, rl_defer=False)
        ex.client = types.SimpleNamespace(
            are_orders_scoring=lambda _arg: {"OID_Y_1": False, "OID_N_1": False}
        )
        h = _DummyHarvester(ex, cfg=rb_cfg, cands=[], books={"Y_DB": bk_y, "N_DB": bk_n}, now_ts=now_f)
        _seed_dual_buy_slot(
            h, ex, now_f=now_f - 600.0, b_yes=0.65, b_no=0.32, q_sh=22.0, pool=67.0, max_sp_c=4.5, last_repeg_ts=now_f - 300.0
        )
        h.pending_entry_intents["LP2A_DB_TEST1_YES"]["_lp2a_not_scoring_since_ts"] = now_f - 130.0
        h._v8_lp_2a_last_scoring_audit_ts = 0.0
        post_calls_before = len(getattr(ex, "batch_posts", []))
        try:
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            # MUST NOT re-post identical 0.65/0.32 orders!
            self.assertEqual(len(getattr(ex, "batch_posts", [])), post_calls_before, "MUST NOT repost identical non-scoring prices!")
            # MUST evacuate cleanly at $0.00 loss!
            self.assertEqual(h.pending_entry_intents, {}, "Non-scoring slot must be evacuated cleanly!")
            closed_act = res.get("closed") or []
            self.assertTrue(
                any(a.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_NOT_SCORING" for a in closed_act),
                f"Expected DUAL_BUY_CANCELLED_ZERO_LOSS_NOT_SCORING in {closed_act}",
            )
            # MUST impose >= 3600s re-entry cooldown!
            cd_until = float((getattr(h, "_v8_lp_2a_reentry_cd", None) or {}).get("MKT_DB_1", 0.0))
            self.assertGreaterEqual(cd_until - now_f, 3599.0, f"NOT_SCORING must impose 3600s cooldown, got {cd_until - now_f}s")
        finally:
            h.cleanup()

    def test_18_v1313_domain_a_blocks_ncaa_conference_championship_futures_buffalo_bulls_3249932(self) -> None:
        """v13.1.3 (Check #69): Block 5%-fee NCAA conference championship futures (e.g. Buffalo Bulls 2026 MAC Championship)
        from Domain A LP_2A while preserving calm non-sports Fortress markets."""
        from src.polymarket_research.v8_profit_maximization_engines import (
            classify_lp2a_catalyst_and_cluster,
            is_domain_a_jump_market,
        )

        for q, sl in (
            ("Will Buffalo Bulls Win the 2026 MAC Championship?", "will-buffalo-bulls-win-the-2026-mac-championship"),
            ("Will Texas win the 2026 SEC Championship?", "will-texas-win-2026-sec-championship"),
            ("Will Ohio State win the 2026 Big Ten Championship?", "big-ten-championship-2026"),
            ("Will Oregon win the College Football Playoff National Championship?", "cfb-national-championship"),
        ):
            self.assertTrue(is_domain_a_jump_market(q, sl), f"Expected jump block for {q}")
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(
                q, sl, strict_calm_mode=True, block_domain_a_jump_markets=True
            )
            self.assertTrue(blk, f"Expected LP_2A strict calm block for {q}, got {rsn}")

        for q_ok, sl_ok in (
            ("Will NVIDIA resume China AI chip shipments by March 31, 2027?", "nvidia-china-ai-chips"),
            ("Howard Lutnick out as Secretary of Commerce by March 31, 2027?", "howard-lutnick-out"),
            ("Will EU emergency diesel stocks be at least 37M tonnes at end of November?", "eu-diesel-stocks"),
        ):
            self.assertFalse(is_domain_a_jump_market(q_ok, sl_ok), f"Calm Fortress MUST NOT be blocked: {q_ok}")

    def test_19_v1314_r1_open_risk_veto_runs_before_bond1_velocity_preemption(self) -> None:
        """v13.1.4 PLUMBING_0_PARAM (Check #71): A 3rd B2 candidate blocked by R1_OPEN_RISK_PLUS_DD_CAP_REACHED
        MUST fail fast BEFORE preempting healthy resting R0 BOND1 orders (replays B2LIVE_MKR_7386823 evicting BOND1)."""
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        src_txt = (Path(__file__).resolve().parents[1] / "src" / "polymarket_research" / "polymarket_live_harvester.py").read_text(encoding="utf-8")
        idx_r1_gate = src_txt.find("_eval_r1_before_preempt(")
        idx_vel_preempt = src_txt.find("[BOND1 VELOCITY UPGRADE]")
        idx_pr1_preempt = src_txt.find("maybe_preempt_idle_carry_for_priority_r1(")
        self.assertGreater(idx_r1_gate, 0, "Pre-preemption R1 open-risk gate must exist")
        self.assertLess(idx_r1_gate, idx_vel_preempt, "R1 open-risk gate MUST run BEFORE BOND1 VELOCITY UPGRADE preemption!")
        self.assertLess(idx_r1_gate, idx_pr1_preempt, "R1 open-risk gate MUST run BEFORE PRIORITY R1 PREEMPT!")

        # Exact live replay: 2 resting B2 SOL orders ($4.89 + $4.89 = $9.78) + 3rd B2 min-lot ($4.86) => $14.64 >= $12.00
        h = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={
                "B2_1": {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 4.89},
                "B2_2": {"sleeve": "B2_BARRIER_NO_LOCK", "notional_usd": 4.89},
                "BOND1_1": {"sleeve": "BOND1_UMA_RESOLUTION_CARRY", "notional_usd": 8.98},
            },
            closed_positions=[],
            _prepost_r1_reserved_usd={},
        )
        rb_cfg = {
            "enable_guarded_r1_canaries_live": True,
            "enable_r1_daily_loss_breaker": True,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
            "isolate_faml_and_r1_daily_loss_breakers": True,
        }
        veto = evaluate_r1_and_faml_daily_loss_breaker(
            h, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", include_open_risk=True, candidate_notional_usd=4.86
        )
        self.assertIsNotNone(veto)
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto))

    def test_20_v1315_imminent_live_broadcast_parade_blackout_36h_evacuates_7359699_preserves_fardated(self) -> None:
        """v13.1.5 (Check #73): Block/evacuate live broadcast/parade/awards markets inside <=36h of endDate
        (e.g. mkt=7359699 Macy's Thanksgiving Day Parade starting 10h away vs endDate 25.7h away) while
        preserving far-dated advance harvesting (>36h TTE) and non-broadcast Fortresses."""
        from src.polymarket_research.v8_profit_maximization_engines import classify_lp2a_catalyst_and_cluster

        q_parade = "Will a balloon be removed from the 2026 Macy’s Thanksgiving Day Parade?"
        sl_parade = "will-a-balloon-be-removed-from-the-2026-macys-thanksgiving-day-parade"
        # Inside <= 36h TTE (exact 25.7h live snapshot): MUST block & evacuate at $0.00 loss!
        blk_now, rsn_now, ck_now = classify_lp2a_catalyst_and_cluster(
            q_parade, sl_parade, rem_tte_sec=25.7 * 3600.0, strict_calm_mode=True, block_domain_a_jump_markets=True
        )
        self.assertTrue(blk_now, f"Imminent Macy's Parade (25.7h TTE) MUST be blocked, got {rsn_now}")
        self.assertEqual(rsn_now, "LP2A_IMMINENT_LIVE_BROADCAST_BLOCKED:CAT_LIVE_BROADCAST")
        self.assertEqual(ck_now, "CAT_LIVE_BROADCAST")

        for q_bc, sl_bc in (
            ("Will Sinners win Best Picture at the 2027 Oscars?", "oscars-best-picture-2027"),
            ("Will Sweden win Eurovision 2027?", "eurovision-2027-winner"),
            ("Will Bad Bunny perform during the Halftime Show?", "halftime-show-guest"),
        ):
            blk_b, rsn_b, _ = classify_lp2a_catalyst_and_cluster(
                q_bc, sl_bc, rem_tte_sec=24.0 * 3600.0, strict_calm_mode=True, block_domain_a_jump_markets=True
            )
            self.assertTrue(blk_b, f"Imminent live broadcast {q_bc} MUST be blocked at 24h TTE, got {rsn_b}")

        # Far-dated (>36h TTE, e.g. 72h before endDate): MUST be preserved for advance Fortress harvesting!
        blk_far, rsn_far, _ = classify_lp2a_catalyst_and_cluster(
            q_parade, sl_parade, rem_tte_sec=72.0 * 3600.0, strict_calm_mode=True, block_domain_a_jump_markets=True
        )
        self.assertFalse(blk_far, f"Far-dated Macy's Parade (72h TTE) MUST remain allowed, got {rsn_far}")

        # Non-broadcast calm Fortress at 24h TTE MUST NOT be blocked!
        blk_eu, rsn_eu, _ = classify_lp2a_catalyst_and_cluster(
            "Will EU emergency diesel stocks be at least 37M tonnes at end of November 2026?",
            "will-eu-emergency-diesel-stocks-be-at-least-37m-tonnes",
            rem_tte_sec=24.0 * 3600.0,
            strict_calm_mode=True,
            block_domain_a_jump_markets=True,
        )
        self.assertFalse(blk_eu, f"Non-broadcast Fortress at 24h TTE MUST NOT be blocked, got {rsn_eu}")

    def test_21_v1316_ukraine_russia_frontline_d007_cluster_and_htm_recycle_001_tick_fallback(self) -> None:
        """v13.1.6 (Check #75):
        1. D-007 non-blocking cluster key CAT_UKRAINE_RUSSIA_FRONT groups adjacent Donetsk frontline markets
           (mkt=6026026 Novyi Donbas + mkt=7299933 Dobropillia) so combined exposure never breaches <=15% NAV.
        2. HTM passive maker recycle respects live book tick_size=0.01 AND immediately falls back to 0.99 on
           exchange 400 'breaks minimum tick size rule 0.01' (replays 04:51:01 UTC NBA SP2 error)."""
        import asyncio
        from src.polymarket_research.v8_profit_maximization_engines import classify_lp2a_catalyst_and_cluster
        from src.polymarket_research.riskless_protocol_v2_expansion import maybe_manage_passive_htm_early_maker_recycle

        blk1, _, ck1 = classify_lp2a_catalyst_and_cluster(
            "Will Russia capture Novyi Donbas by December 31?",
            "will-russia-capture-novyi-donbas-by-december-31",
            strict_calm_mode=True,
            block_domain_a_jump_markets=True,
        )
        blk2, _, ck2 = classify_lp2a_catalyst_and_cluster(
            "Will Russia re-enter Dobropillia by December 31, 2026?",
            "will-russia-re-enter-dobropillia-by-december-31-2026",
            strict_calm_mode=True,
            block_domain_a_jump_markets=True,
        )
        self.assertFalse(blk1, "Single 0%-fee frontline Fortress should remain non-blocking")
        self.assertFalse(blk2, "Single 0%-fee frontline Fortress should remain non-blocking")
        self.assertEqual(ck1, "CAT_UKRAINE_RUSSIA_FRONT")
        self.assertEqual(ck2, "CAT_UKRAINE_RUSSIA_FRONT")

        # Part 2A: Live book explicitly reports tick_size='0.01' while get_token_tick_size returns 0.001
        now_f = 1_795_841_461.0
        posted_prices_a: List[float] = []

        class _ExA:
            def get_token_tick_size(self, tok, price_hint=None): return 0.001
            def post_maker_exit_order(self, token_id, price, size, side="SELL", neg_risk=None):
                posted_prices_a.append(float(price))
                return {"success": True, "orderID": "OID_A_99", "price": float(price)}

        h_a = types.SimpleNamespace(
            dry_run=False,
            executor=_ExA(),
            calculate_realized_cash_pnl=lambda pos, gross, fee: float(gross) - float(pos["entry_price"]) * float(pos["entry_shares"]) - float(fee),
            save_state=lambda: None,
        )
        pos_a = {
            "hold_to_maturity_lock": True, "is_single_leg_lock": True, "is_dominance_box": False,
            "is_liquidating": False, "resolved_winning_outcome": None, "token_id": "TOK_NBA_1",
            "candle_expiry_ts": now_f + 3600.0, "remaining_shares": 6.0, "entry_shares": 6.0,
            "entry_price": 0.97, "status": "POSITION_CONFIRMED", "inventory_reconciled": True,
            "sleeve": "SP2_NBA_ENDGAME_LOCK",
        }
        pos_b = dict(pos_a)
        bk_a = {"tick_size": "0.01", "bids": [{"price": "0.97", "size": "50"}], "asks": [{"price": "0.99", "size": "50"}]}
        ok_a = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_a, "TID_A", pos_a, bk_a, now_f))
        self.assertTrue(ok_a)
        self.assertEqual(posted_prices_a, [0.99], f"Must honor live book tick_size=0.01 on first try, got {posted_prices_a}")

        # Part 2B: Book omits tick_size -> first tries 0.998 -> exchange rejects with 0.01 rule -> instant 0.99 fallback
        posted_prices_b: List[float] = []

        class _ExB:
            def get_token_tick_size(self, tok, price_hint=None): return 0.001
            def post_maker_exit_order(self, token_id, price, size, side="SELL", neg_risk=None):
                posted_prices_b.append(float(price))
                if float(price) > 0.99 + 1e-6:
                    return {"success": False, "orderID": None, "error": "price 0.998 breaks minimum tick size rule 0.01"}
                return {"success": True, "orderID": "OID_B_99", "price": float(price)}

        h_b = types.SimpleNamespace(
            dry_run=False,
            executor=_ExB(),
            calculate_realized_cash_pnl=lambda pos, gross, fee: float(gross) - float(pos["entry_price"]) * float(pos["entry_shares"]) - float(fee),
            save_state=lambda: None,
        )
        bk_b = {"bids": [{"price": "0.97", "size": "50"}], "asks": [{"price": "0.99", "size": "50"}]}
        ok_b = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_b, "TID_B", pos_b, bk_b, now_f))
        self.assertTrue(ok_b)
        self.assertEqual(posted_prices_b, [0.998, 0.99], f"Must immediately fall back to 0.99 on 0.01 rule, got {posted_prices_b}")

    def test_22_v1317_domain_a_blocks_parcl_median_home_value_daily_index_5194659(self) -> None:
        """v13.1.7 (Check #77): Block Parcl Labs daily housing price index brackets (e.g. mkt=5194659
        'Will the median home value in the US be less than $403,000 on December 31?', -$3.57 07:08 UTC gap)
        in Domain A while preserving calm non-index Fortresses and legacy block_domain_a_jump_markets=False."""
        from src.polymarket_research.v8_profit_maximization_engines import (
            classify_lp2a_catalyst_and_cluster,
            is_domain_a_jump_market,
        )

        for q, sl, desc in (
            (
                "Will the median home value in the US be less than $403,000 on December 31?",
                "will-the-median-home-value-in-the-us-be-less-than-403000",
                "The resolution source will be official data from the Parcl Labs Sales Price Index.",
            ),
            (
                "Will the median home value in the Chicago Metro be between $310k and $315k?",
                "median-home-value-chicago-metro",
                "",
            ),
            (
                "Will the US housing index finish above 410?",
                "us-housing-index-410",
                "Resolves using Parcl Labs Sales Price Index.",
            ),
        ):
            self.assertTrue(is_domain_a_jump_market(q, sl, desc), f"Expected Domain A jump block for {q}")
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(
                q, sl, strict_calm_mode=True, block_domain_a_jump_markets=True, description=desc
            )
            self.assertTrue(blk, f"Expected Domain A LP_2A block for {q}, got {rsn}")

        # Legacy callers (block_domain_a_jump_markets=False) remain backward-compatible
        blk_leg, _, ck_leg = classify_lp2a_catalyst_and_cluster(
            "Will the median home value in Miami be between $830,000 and $851,000 on December 31?",
            "miami-home-value",
            strict_calm_mode=True,
            block_domain_a_jump_markets=False,
        )
        self.assertFalse(blk_leg)
        self.assertEqual(ck_leg, "CAT_HOMEVAL_MIAMI")

        # Calm non-index Fortresses remain allowed
        for q_ok, sl_ok in (
            ("Pedro Sánchez out as PM of Spain by January 31, 2027?", "pedro-sanchez-out-spain"),
            ("Netanyahu out by March 31, 2027?", "netanyahu-out-march-2027"),
            ("Will EU emergency diesel stocks be at least 37M tonnes at end of November 2026?", "eu-diesel-stocks"),
        ):
            self.assertFalse(is_domain_a_jump_market(q_ok, sl_ok), f"Calm Fortress MUST NOT be blocked: {q_ok}")


if __name__ == "__main__":
    unittest.main()
