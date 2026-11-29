"""
DOMINUS v9.0 — Live Harvester WS Pre-Subscription, Multi-Engine Synergy & Sub-100ms Hot-Path Suite
(`tests/test_v9_harvester_ws_and_latency.py`)

Covers the three engineering pillars fixing live fill starvation at `$263.94` `SCALE` NAV:
  1. Pillar 1 — Silent `LP_2A` & Multi-Engine WS Pre-Subscription + HTTP Book Liveness:
     - Dynamic market WS pre-subscription across `v8_lp_cover_floor_candidates.json` (`yes_token_id`,
       `no_token_id` with LKG retention across empty `FAST_CYCLE` writes and `D-001` KMIA exclusion),
       `d1_live_box_candidates.jsonl`, and `ws_clinch_watchlist` across 6 shards (`2,910` tokens).
     - Immediate WS desired-token sync + non-blocking single-RTT `POST /books` warmup
       (`_async_bootstrap_uncached_candidate_books`) on `CLINCH_WATCHLIST_REG` & candidate batches,
       plus `mkr_lock1_snipe_bridge` unblocking `WS_CLINCH` taker snipes.
     - `_ingest_book_response_metadata` stamping HTTP receipt liveness (`_ws_ts`) separately from last
       L2 mutation (`timestamp` / `last_l2_mutation_ts`) and caching `minimum_tick_size` & `neg_risk`.
  2. Pillar 2 — Multi-Engine Pure-Riskless Coordination, `SCALE` Slot Fan-Out & Sticky `FIFO #1`:
     - `SCALE` tier (`>= $150` NAV) slot fan-out (`sll_maker -> 22`, `mkr_lock1 -> 12`, `boxes -> 24`),
       `0`-ask scarcity top-up guard, and up to `4` sub-markets per game within the `15%` `D-007` cap.
     - Continuous `FIFO #1` queue priority on `0`-ask (`asks == []`) resting `BOND1` / `MKR_LOCK1` quotes.
     - Normalization & TTE/IPC horizons for `V7_CALENDAR_MONOTONE_BOX` (`CAL1`), `ZEROFEE1_C1_COMPLETE_SET`
       (`C1`), and `15m`/`1h`/`4h` `D1` dominance boxes (`960s`/`3660s`/`14400s`, `35s` IPC window).
  3. Pillar 3 — Sub-100ms Hot Path & `http_p99_ms` Tail-Spike Elimination:
     - `save_state_async()` offloading `os.fsync` off the `asyncio` event loop thread.
     - Isolated `_get_bg_io_pool()` for background cancel-proof & repeg pre-signing vs `_get_hot_io_pool()`,
       expanded keep-alive connection limits (`32/64` & `16/32`), `_sync_sdk_fee_cache`, authoritative
       tick fast-path (`0` redundant `/tick-size` RTTs) + unverified `0.991` sub-cent guard, and
       `_presigned_maker_repeg_cache` eviction on `HTTP 400` tick overrides.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
import src.polymarket_research.polymarket_live_executor as exec_mod
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import (
    EmergencyRiskController,
    PolymarketLiveHarvester,
)
from src.polymarket_research.polymarket_ws_streams import PolymarketShardedClobMarketWsTracker
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _v8_fetch_live_book_with_age,
    compute_sll_maker_keep_and_renew,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    check_strict_pure_riskless_candidate_gate,
)


def _make_bare_executor(dry_run: bool = False, ledger_path: Path | None = None) -> PolymarketLiveExecutor:
    ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
    ex.dry_run = dry_run
    ex.is_authenticated = not dry_run
    ex.auth_mode = "DRY_RUN" if dry_run else "AUTHENTICATED_L2"
    ex.signature_type = 3
    ex.ledger_path = ledger_path or (Path(tempfile.gettempdir()) / "dominus_v9_test_ledger.jsonl")
    ex._tick_size_cache = {}
    ex._neg_risk_cache = {}
    ex._fee_cache = {}
    ex._clob_400_tick_until = {}
    ex._enforced_tick_override_until = {}
    ex._boundary_tick_recheck_ts = {}
    ex._authoritative_clob_tick_ts = {}
    ex._presigned_maker_repeg_cache = {}
    ex._presigned_maker_repeg_inflight = set()
    ex._presigned_maker_repeg_lock = threading.Lock()
    ex._async_client = None
    ex._async_client_loop = None
    ex._hot_order_async_client = None
    ex._hot_order_async_client_loop = None
    ex.is_heartbeat_healthy = lambda: True
    ex.client = SimpleNamespace(
        host="https://clob.polymarket.com",
        _ClobClient__tick_sizes={},
        _ClobClient__neg_risk={},
        _ClobClient__fee_rates={},
        _ClobClient__fee_infos={},
        _ClobClient__cached_version=None,
        _ClobClient__token_condition_map={},
        _fast_v2_signer=object(),
    )
    return ex


def _make_bare_harvester(tmp_dir: Path, *, nav_usd: float = 263.94, dry_run: bool = False) -> PolymarketLiveHarvester:
    h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    h.dry_run = dry_run
    h.state_file = tmp_dir / "live_harvester_state.json"
    h._lp2a_ws_candidates_path = tmp_dir / "v8_lp_cover_floor_candidates.json"
    h._d1_live_candidates_path = tmp_dir / "d1_live_box_candidates.jsonl"
    h._d1_live_candidates_offset = 0
    h.executor = _make_bare_executor(dry_run=dry_run, ledger_path=tmp_dir / "live_order_ledger.jsonl")
    h._pos_market_ws = PolymarketShardedClobMarketWsTracker(num_shards=6)
    h.active_positions = {}
    h.pending_entry_intents = {}
    h._active_maker_orders = {}
    h._inflight_maker_box_keys = set()
    h._inflight_maker_box_types = set()
    h._inflight_s2_maker_tasks = {}
    h._inflight_d1_box_keys = set()
    h._inflight_d1_markets = set()
    h._d1_slot_lock = threading.RLock()
    h._prepost_sll_reserved_usd = {}
    h._prepost_sll_markets = {}
    h._prepost_sll_events = {}
    h._clinched_ws_watchlist = {}
    h._c1_ws_pairs_by_token = {}
    h._recent_candidate_ws_tokens = {}
    h._seen_d1_emit_ids = {}
    h._seen_d1_emit_ids_fifo = None
    h._seen_d1_box_keys = set()
    h._d1_retry_cooldown_until = {}
    h._seen_shock_order = {}
    h.closed_trades_history = []
    h._last_ft_funnel_save_ts = time.time()
    h._last_known_collateral = nav_usd
    h.live_bankroll = nav_usd
    h.total_account_equity = nav_usd
    h._startup_reconciled = True
    h.risk_halt = False
    h.risk_config = dict(harv_mod.RISK_CONFIG)
    h.risk_controller = SimpleNamespace(is_riskless_box_halted=lambda: False, is_halted=lambda: False)
    h._global_halt_reasons = lambda: []
    h._reconciling_market_ids = lambda: set()
    h._live_sleeve_graduation_stats = lambda sl: (0, 0, 0, 0.0)
    return h


class TestV9HarvesterWsAndLatency(unittest.IsolatedAsyncioTestCase):
    """Comprehensive unit & async integration tests for Dominus v9.0 harvester + executor."""

    def test_lp2a_d1_and_clinch_ws_presubscription_with_lkg_and_d001_guard(self) -> None:
        """Pillar 1: Subscribes LP_2A, D1/CAL1, and clinch watchlist tokens across 6 shards; preserves LKG; enforces D-001."""
        now_ts = 1763240000.0
        with tempfile.TemporaryDirectory() as td:
            tmp_p = Path(td)
            h = _make_bare_harvester(tmp_p, nav_usd=263.94, dry_run=False)
            self.assertEqual(h._pos_market_ws.num_shards, 6)
            self.assertEqual(h._pos_market_ws.max_tokens, 6 * 485)

            lp_payload = {
                "generated_at_utc": "2026-11-15T21:00:00Z",
                "candidates": [
                    {
                        "market_id": "7029738",
                        "condition_id": "0xabc1230000000000000000000000000000000000000000000000000000007029",
                        "yes_token_id": "tok_lp2a_yes_7029738",
                        "no_token_id": "tok_lp2a_no_7029738",
                        "tick_size": "0.01",
                        "fee_rate_bps": 0,
                        "is_zero_fee": True,
                        "neg_risk": False,
                        "yes_book": {
                            "bids": [{"price": "0.48", "size": "100"}],
                            "asks": [{"price": "0.51", "size": "100"}],
                            "_ws_ts": now_ts - 0.5,
                        },
                    },
                    {
                        # D-001 KMIA non-interference: must NEVER be subscribed or touched
                        "market_id": "6707503",
                        "yes_token_id": "tok_kmia_forbidden_yes",
                        "no_token_id": "tok_kmia_forbidden_no",
                        "umaResolutionStatus": "disputed",
                    },
                ],
            }
            h._lp2a_ws_candidates_path.write_text(json.dumps(lp_payload), encoding="utf-8")

            # Register a multi-leg CAL1 candidate and a clinch watchlist token pair
            h._record_candidate_ws_and_prewarm(
                {
                    "box_type": "V7_CALENDAR_MONOTONE_BOX",
                    "leg_a_market_id": "880001",
                    "leg_b_market_id": "880002",
                    "leg_a_token_id": "tok_cal1_leg_a",
                    "leg_b_token_id": "tok_cal1_leg_b",
                    "leg_a_tick_size": "0.01",
                    "leg_b_tick_size": "0.01",
                    "is_zero_fee": True,
                },
                now_ts,
            )
            h.executor._fee_cache["0xcond990001"] = (0.0, 1.0)
            ok_clinch = h._index_clinched_ws_cand(
                {
                    "leg_a_token_id": "tok_clinch_watch_1",
                    "leg_a_opp_token_id": "tok_clinch_opp_1",
                    "leg_a_market_id": "990001",
                    "leg_a_condition_id": "0xcond990001",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "p_model": 0.9995,
                    "max_box_cost_net": 0.996,
                    "rule_verified": True,
                    "expiry_ts": now_ts + 1800.0,
                },
                now_ts,
            )
            self.assertTrue(ok_clinch)

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            h._riskless_boxes_cfg = {"enable_v8_lp_2a_cover_floor_complete_set": True}
            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {"enable_v8_lp_2a_cover_floor_complete_set": True},
            ):
                desired = h._desired_market_ws_tokens(now_ts=now_ts)
                self.assertIn("tok_lp2a_yes_7029738", desired)
                self.assertIn("tok_lp2a_no_7029738", desired)
                self.assertIn("tok_cal1_leg_a", desired)
                self.assertIn("tok_cal1_leg_b", desired)
                self.assertIn("tok_clinch_watch_1", desired)
                self.assertIn("tok_clinch_opp_1", desired)
                self.assertNotIn("tok_kmia_forbidden_yes", desired)
                self.assertNotIn("tok_kmia_forbidden_no", desired)

                # Embedded fresh yes_book seeded into WS tracker and tick/fee caches prewarmed
                self.assertEqual(h.executor._tick_size_cache.get("tok_lp2a_yes_7029738"), 0.01)
                self.assertEqual(h.executor._fee_cache.get("tok_lp2a_yes_7029738"), (0.0, 1.0))
                self.assertIsNotNone(h._pos_market_ws.get_book("tok_lp2a_yes_7029738", max_age_sec=3.0))

                # Hidden Blocker #6: Empty FAST_CYCLE write must NOT drop LKG LP_2A WS subscriptions!
                time.sleep(0.01)
                h._lp2a_ws_candidates_path.write_text(json.dumps({"candidates": []}), encoding="utf-8")
                desired_after_empty = h._desired_market_ws_tokens(now_ts=now_ts + 5.0)
                self.assertIn("tok_lp2a_yes_7029738", desired_after_empty)
                self.assertIn("tok_lp2a_no_7029738", desired_after_empty)

    async def test_async_bootstrap_clinch_ws_sync_and_mkr_lock1_snipe_bridge(self) -> None:
        """Pillar 1 & 2(c): Bootstraps CLINCH_WATCHLIST_REG win+opp books via POST /books and bridges MKR_LOCK1 snipes."""
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            tmp_p = Path(td)
            h = _make_bare_harvester(tmp_p, nav_usd=263.94, dry_run=False)
            h.executor._fee_cache["0xcond771122"] = (0.0, 1.0)

            batch_calls = []

            async def _fake_books_batch(toks):
                batch_calls.append(list(toks))
                out = {}
                for t in toks:
                    if "opp" in t:
                        out[t] = {"asset_id": t, "bids": [], "asks": [{"price": "0.01", "size": "100"}], "_ws_ts": time.time()}
                    else:
                        out[t] = {
                            "asset_id": t,
                            "bids": [{"price": "0.990", "size": "50"}],
                            "asks": [{"price": "0.994", "size": "25"}],
                            "_ws_ts": time.time(),
                        }
                return out

            h.executor.get_market_books_batch_async = _fake_books_batch

            # CLINCH_WATCHLIST_REG-only JSONL batch must BOTH sync desired WS tokens AND bootstrap win+opp books!
            clinch_row = {
                "box_type": "CLINCH_WATCHLIST_REG",
                "dedupe_key": "CLINCH_REG_NBA_1",
                "ts_unix": now_ts,
                "leg_a_token_id": "tok_clinch_nba_99",
                "leg_a_opp_token_id": "tok_clinch_opp_nba_99",
                "leg_a_market_id": "771122",
                "leg_a_condition_id": "0xcond771122",
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "p_model": 0.9995,
                "max_box_cost_net": 0.996,
                "rule_verified": True,
                "expiry_ts": now_ts + 900.0,
            }
            h._d1_cand_initialized = True
            h._last_d1_cand_offset = 0
            (tmp_p / "d1_live_box_candidates.jsonl").write_text(json.dumps(clinch_row) + "\n", encoding="utf-8")
            with (
                mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(harv_mod, "STATE_FILE", tmp_p / "live_harvester_state.json"),
                mock.patch.object(
                    h._pos_market_ws, "set_desired_tokens", wraps=h._pos_market_ws.set_desired_tokens
                ) as m_set,
            ):
                await h._poll_d1_live_box_candidates(now_ts)
                self.assertGreaterEqual(m_set.call_count, 1)
                subscribed_arg = m_set.call_args[0][0]
                self.assertIn("tok_clinch_nba_99", subscribed_arg)
                self.assertIn("tok_clinch_opp_nba_99", subscribed_arg)

            # Both win and quiet `$0.00` opp books were seeded via POST /books, enabling immediate WS clinch snipe!
            self.assertIsNotNone(h._pos_market_ws.get_book("tok_clinch_nba_99", max_age_sec=3.5))
            self.assertIsNotNone(h._pos_market_ws.get_book("tok_clinch_opp_nba_99", max_age_sec=3.5))
            snipe_cand = h.evaluate_clinched_ws_book_snipe("tok_clinch_nba_99", now_ts=now_ts + 0.05)
            self.assertIsNotNone(snipe_cand)
            self.assertEqual(snipe_cand["box_type"], "SINGLE_LEG_LOCK")
            self.assertEqual(snipe_cand["sleeve_source"], "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER")

            # Verify mkr_lock1_snipe_bridge lets WS_CLINCH snipe reach `_finish_single_leg_lock` even when
            # `enable_ungraduated_v3_math_live` is False and MKR_LOCK1 has <8 closed trades!
            grad_map = {
                "D1_SAME_ORACLE_DOMINANCE_BOX": {
                    "closed": 20,
                    "losses": 0,
                    "win_rate_pct": 100.0,
                    "realized_pnl_t1000_usd": 120.0,
                    "legging_adjusted_pnl_t1000_usd": 120.0,
                },
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER": {
                    "closed": 4,
                    "losses": 0,
                    "win_rate_pct": 100.0,
                    "realized_pnl_t1000_usd": 12.0,
                },
            }
            with mock.patch.object(h, "_is_v5_unleashed_active", return_value=True), mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=(grad_map, {}, None),
            ), mock.patch.object(
                h, "_finish_single_leg_lock", return_value={"executed": True, "reason": "MKR_LOCK1_SNIPE_OK"}
            ) as m_finish_sll:
                snipe_cand["rule_verified"] = True
                snipe_res = h._d1_step1_gate_and_preempt(snipe_cand, concurrent_ok=True)
            self.assertTrue(snipe_res["executed"], snipe_res)
            self.assertEqual(m_finish_sll.call_count, 1)

    def test_executor_book_response_stamps_http_liveness_separately_from_l2_mutation_ts(self) -> None:
        """Pillar 1 / Hidden Blocker #6: Quiet L2 book with 2h-old mutation timestamp gets fresh HTTP `_ws_ts` liveness."""
        ex = _make_bare_executor(dry_run=False)
        now_s = time.time()
        two_hours_ago_ms = str(int((now_s - 7200.0) * 1000))
        raw_clob_book = {
            "asset_id": "tok_quiet_lp2a_1",
            "timestamp": two_hours_ago_ms,
            "minimum_tick_size": "0.01",
            "neg_risk": False,
            "bids": [{"price": "0.49", "size": "120"}],
            "asks": [{"price": "0.51", "size": "120"}],
        }
        enriched = ex._ingest_book_response_metadata("tok_quiet_lp2a_1", raw_clob_book, http_rx_ts=now_s)
        self.assertEqual(enriched["last_l2_mutation_ts"], two_hours_ago_ms)
        self.assertAlmostEqual(float(enriched["_ws_ts"]), now_s, places=3)
        self.assertEqual(ex._tick_size_cache.get("tok_quiet_lp2a_1"), 0.01)
        self.assertIs(ex._neg_risk_cache.get("tok_quiet_lp2a_1"), False)
        self.assertIn("tok_quiet_lp2a_1", ex._authoritative_clob_tick_ts)

        # Verify LP_2A `_v8_fetch_live_book_with_age` sees <0.5s HTTP liveness instead of 7200s stale mutation age!
        dummy_harv = SimpleNamespace(
            _pos_market_ws=None,
            executor=SimpleNamespace(get_market_book=lambda tid: enriched),
        )
        bk_out, age_sec = _v8_fetch_live_book_with_age(dummy_harv, "tok_quiet_lp2a_1", now_ts=now_s + 0.1)
        self.assertIsNotNone(bk_out)
        self.assertLess(age_sec, 0.5)

    def test_sticky_fifo_rank1_zero_ask_book_never_churns_at_20s(self) -> None:
        """Pillar 2(b): Harvester preserves FIFO #1 resting quote on 0-ask book while rotating outbid dead books at 20s."""
        now_ts = 1763240000.0
        t0 = 1000.0
        rcfg = {
            "sll_dead_book_max_hold_sec": 20.0,
            "sll_sticky_rank1_active_min_hold_sec": 120.0,
            "bond1_maker_keep_sec": 120.0,
        }
        # Harvester passes `has_active_asks=(True if _init_fifo_r1 else _last_has_active_asks)` when at FIFO #1
        # (`cur_best_bid <= posted_px`) even when raw L2 `asks == []` (`_last_has_active_asks == False`):
        at_fifo_r1 = True
        keep_fifo1, dl_fifo1, near_exp = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=now_ts + 3600.0,
            now_ts=now_ts,
            created_mono=t0,
            now_mono=t0,
            posted_px=0.995,
            cur_best_bid=0.995,
            rcfg=rcfg,
            first_post_elapsed_s=25.0,
            has_active_asks=(True if at_fifo_r1 else False),
            matched_notional_usd=0.0,
            volume_24h_usd=0.0,
        )
        self.assertFalse(near_exp)
        self.assertGreaterEqual(keep_fifo1, 120.0)
        self.assertGreaterEqual(dl_fifo1 - t0, 120.0)

        # Outbid on a 0-ask dead book (`at_fifo_r1 == False`, `cur_best_bid 0.996 > posted_px 0.995`): rotates at 20s!
        at_fifo_r1_outbid = False
        keep_outbid, _, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=now_ts + 3600.0,
            now_ts=now_ts,
            created_mono=t0,
            now_mono=t0,
            posted_px=0.995,
            cur_best_bid=0.996,
            rcfg=rcfg,
            first_post_elapsed_s=0.0,
            has_active_asks=(True if at_fifo_r1_outbid else False),
            matched_notional_usd=0.0,
            volume_24h_usd=0.0,
        )
        self.assertLessEqual(keep_outbid, 20.0)

    async def test_scale_tier_slot_caps_fanout_and_event_submarket_diversification(self) -> None:
        """Pillar 2(a,c): SCALE ($263.94 NAV) honors 22 SLL / 12 MKR_LOCK1 slots and 4 sub-markets per game within 15% D-007 cap."""
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            tmp_p = Path(td)
            h = _make_bare_harvester(tmp_p, nav_usd=263.94, dry_run=False)
            h.enforce_bond1_smart_queue = True

            # Populate 8 already-inflight SLL markets and 4 already-inflight MKR_LOCK1 intents on distinct events:
            # Previously clamped at 7 SLL / 3 MKR_LOCK1; must now pass slot-cap gates cleanly up to 22 / 12!
            for idx in range(8):
                mid_i = f"8100{idx:02d}"
                dk_i = f"SLL_INFLIGHT_{idx}"
                h._inflight_maker_box_keys.add(dk_i)
                h._inflight_maker_box_types.add(f"SINGLE_LEG_MAKER_LOCK:{mid_i}")
                h.pending_entry_intents[f"INT_{idx}"] = {
                    "trade_id": f"INT_{idx}",
                    "market_id": mid_i,
                    "event_group_key": f"EVT:game_{idx}",
                    "sleeve_source": (
                        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"
                        if idx < 4
                        else "BOND1_UMA_RESOLUTION_CARRY"
                    ),
                    "notional_usd": 8.0,
                    "live_maker_anchor_inflight": True,
                }

            cand_9 = {
                "box_id": "MKR_LOCK1_TEST_9",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "dedupe_key": "MKR_LOCK1_DEDUPE_9",
                "leg_a_market_id": "810099",
                "leg_a_token_id": "tok_810099",
                "leg_a_opp_token_id": "opp_810099",
                "leg_a_condition_id": "0xcond810099",
                "p_model": 0.9995,
                "max_box_cost_net": 0.997,
                "is_zero_fee": True,
                "expiry_ts": now_ts + 1800.0,
                "ts_unix": now_ts,
            }
            with mock.patch.dict("os.environ", {"PM_ENFORCE_V5_TIER_SLOTS": "1"}):
                with mock.patch.object(h, "_is_v5_unleashed_active", return_value=True):
                    with mock.patch(
                        "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                        return_value=(None, None, "STOP_AFTER_SLOT_GATES"),
                    ):
                        res9 = await h.maybe_execute_graduated_single_leg_maker_lock(cand_9)
            self.assertEqual(res9["reason"], "STOP_AFTER_SLOT_GATES")

            # Test 3 clinched sub-markets in the SAME NBA game under live governance ($13 * 3 = $39.00 <= $39.59 15% D-007 cap)
            h2 = _make_bare_harvester(tmp_p, nav_usd=263.94, dry_run=False)
            spawned = []
            h2._spawn_live_maker_anchor_box_task = lambda c: (spawned.append(c["leg_a_market_id"]) or True)
            lines = []
            for sub_i in range(5):
                lines.append(
                    json.dumps(
                        {
                            "box_id": f"NBA_SUB_{sub_i}",
                            "dedupe_key": f"NBA_SUB_DK_{sub_i}",
                            "box_type": "SINGLE_LEG_MAKER_LOCK",
                            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                            "event_id": "evt_nba_celtics_knicks",
                            "leg_a_market_id": f"92000{sub_i}",
                            "leg_a_condition_id": f"0xcond92000{sub_i}",
                            "leg_a_token_id": f"tok_92000{sub_i}",
                            "p_model": 0.999,
                            "max_box_cost_net": 0.996,
                            "ts_unix": now_ts,
                            "expiry_ts": now_ts + 1800.0,
                        }
                    )
                )
            h2._d1_cand_initialized = True
            h2._last_d1_cand_offset = 0
            (tmp_p / "d1_live_box_candidates.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            rb_patch = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}))
            rb_patch["max_concurrent_intents_per_event"] = int(rb_patch.get("max_concurrent_intents_per_event", 3) or 3)
            rb_patch["enable_single_leg_maker_bond1"] = True
            rb_patch["enable_event_slot_diversification"] = True
            with (
                mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(harv_mod, "STATE_FILE", tmp_p / "live_harvester_state.json"),
                mock.patch.dict(
                    GLOBAL_GOVERNANCE_MANAGER.snapshot, {"riskless_boxes": rb_patch}
                ),
            ):
                with mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.check_per_event_concentration_cap",
                    return_value=(True, "OK", 39.59, "EVT:evt_nba_celtics_knicks"),
                ):
                    await h2._poll_d1_live_box_candidates(now_ts)
            self.assertEqual(len(spawned), 3)

    def test_multi_engine_normalization_dominance_1h_4h_tte_and_d005_firewall(self) -> None:
        """Pillar 2(c): Normalizes V7_CALENDAR_MONOTONE_BOX & ZEROFEE1_C1_COMPLETE_SET; allows 1h/4h D1; enforces D-005."""
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            h = _make_bare_harvester(Path(td), nav_usd=263.94, dry_run=False)
            h.executor.get_market_book = lambda tid: {"bids": [], "asks": []}

            cal_cand = h._normalize_2leg_candidate_schema(
                {
                    "box_type": "V7_CALENDAR_MONOTONE_BOX",
                    "legs": [
                        {"market_id": "501", "token_id": "t501", "condition_id": "0xc501"},
                        {"market_id": "502", "token_id": "t502", "condition_id": "0xc502"},
                    ],
                }
            )
            self.assertEqual(cal_cand["leg_a_market_id"], "501")
            self.assertEqual(cal_cand["leg_b_market_id"], "502")

            # Verify 1h (tte=2400s, ipc_age=20s) DOMINANCE box passes TTE & 35s IPC age gates in `_d1_step1_gate_and_preempt`!
            tok_a_d1 = "100000000000000000000601"
            tok_b_d1 = "100000000000000000000602"
            d1_1h_cand = {
                "box_id": "D1_1H_BTC_BOX",
                "dedupe_key": "D1_1H_BTC_BOX_DK",
                "box_type": "DOMINANCE",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "asset": "BTC",
                "corridor_bps": 12.0,
                "leg_a_side": "UP",
                "leg_b_side": "DOWN",
                "leg_a_strike": 90000.0,
                "leg_b_strike": 90200.0,
                "leg_a_horizon": "1h",
                "leg_b_horizon": "1h",
                "pair_horizons": "1h_1h",
                "leg_a_market_id": "601",
                "leg_b_market_id": "602",
                "leg_a_token_id": tok_a_d1,
                "leg_b_token_id": tok_b_d1,
                "leg_a_condition_id": "0x0000000000000000000000000000000000000601",
                "leg_b_condition_id": "0x0000000000000000000000000000000000000602",
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "is_zero_fee": True,
                "rule_verified": True,
                "box_cost_net": 0.97,
                "max_box_cost_net": 0.992,
                "expiry_ts": now_ts + 2400.0,
                "ts_unix": now_ts - 20.0,
            }
            grad_map = {
                "D1_SAME_ORACLE_DOMINANCE_BOX": {
                    "closed": 20,
                    "losses": 0,
                    "win_rate_pct": 100.0,
                    "realized_pnl_t1000_usd": 100.0,
                    "legging_adjusted_pnl_t1000_usd": 100.0,
                }
            }
            with mock.patch.object(h, "_is_v5_unleashed_active", return_value=True), mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=(grad_map, {}, None),
            ):
                step1_out = h._d1_step1_gate_and_preempt(d1_1h_cand, concurrent_ok=True)
            # A dict with `_s1_ok == True` means `_d1_step1_gate_and_preempt` passed every gate including TTE & IPC age!
            self.assertIsInstance(step1_out, dict, f"Expected step1 pass dict, got {step1_out}")
            self.assertTrue(step1_out.get("_s1_ok"), f"Expected _s1_ok=True, got {step1_out}")
            h._d1_release_inflight_slot(step1_out["slot_info"])

            # D-005 firewall: retired directional sleeves remain 100% blocked!
            h_d005 = _make_bare_harvester(Path(td), nav_usd=263.94, dry_run=False)
            veto_dir = check_strict_pure_riskless_candidate_gate(
                h_d005,
                {
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "SLEEVE_1_SUBHOURLY_15M",
                    "p_model": 0.62,
                },
                GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}),
                is_maker=False,
            )
            self.assertIsNotNone(veto_dir)

    async def test_executor_hot_vs_bg_io_pools_keepalive_and_save_state_async(self) -> None:
        """Pillar 3: Isolates _get_bg_io_pool from _get_hot_io_pool, widens HTTP pools, and offloads save_state_async."""
        hot_pool = exec_mod._get_hot_io_pool()
        bg_pool = exec_mod._get_bg_io_pool()
        self.assertIsNot(hot_pool, bg_pool)

        ex = _make_bare_executor(dry_run=False)
        ex._can_use_native_async_post_order = lambda: True
        with mock.patch.object(bg_pool, "submit") as m_bg_sub, mock.patch.object(hot_pool, "submit") as m_hot_sub:
            ex._maybe_schedule_maker_repeg_presign("tok_presign_1", 0.994, 15.0, 0.998, "BUY", 0.001, False)
            self.assertEqual(m_bg_sub.call_count, 1)
            self.assertEqual(m_hot_sub.call_count, 0)

        # Verify async state persistence runs on a worker thread (never blocking the asyncio event loop thread)
        loop_tid = threading.get_ident()
        save_tids = []
        with tempfile.TemporaryDirectory() as td:
            h = _make_bare_harvester(Path(td), nav_usd=263.94, dry_run=False)
            h.save_state = lambda: save_tids.append(threading.get_ident())
            await h.save_state_async()
        self.assertEqual(len(save_tids), 1)
        self.assertNotEqual(save_tids[0], loop_tid)

    async def test_sdk_fee_cache_sync_authoritative_tick_fastpath_and_400_presign_eviction(self) -> None:
        """Pillar 3: Syncs SDK fee cache, skips `/tick-size` RTT on fresh book tick, catches unverified 0.991, & evicts stale presigns."""
        ex = _make_bare_executor(dry_run=False)
        ex._can_use_native_async_post_order = lambda: True

        # 1. SDK fee cache sync
        ex._sync_sdk_fee_cache(
            "tok_fee_zero",
            0.0,
            1.0,
            "0x1111222233334444555566667777888899990000aaaabbbbccccddddeeeeffff",
        )
        self.assertEqual(ex.client._ClobClient__fee_rates["tok_fee_zero"], 0)
        self.assertEqual(ex.client._ClobClient__cached_version, 2)
        self.assertIn("tok_fee_zero", ex.client._ClobClient__fee_infos)
        self.assertIn("tok_fee_zero", ex.client._ClobClient__token_condition_map)

        # 2. Fresh authoritative book tick (0.01) -> post_maker_entry_order_async fires 0 metadata HTTP RTTs
        ex._ingest_book_response_metadata(
            "tok_auth_001",
            {"minimum_tick_size": "0.01", "neg_risk": False, "bids": [], "asks": []},
            http_rx_ts=time.time(),
        )
        meta_calls = []

        async def _spy_meta(tid, price_hint=None, explicit_neg_risk=None):
            meta_calls.append((tid, price_hint))
            return (0.01, False)

        posted_orders = []

        async def _fake_zero_hop(token_id, price, shares, side, order_type, **kwargs):
            posted_orders.append((token_id, price, shares))
            return {"post_resp": {"orderID": f"0xord_{len(posted_orders)}", "status": "live"}}

        ex.get_token_metadata_async = _spy_meta
        ex._sign_and_post_async_zero_hop = _fake_zero_hop

        res_fast = await ex.post_maker_entry_order_async("tok_auth_001", 0.99, 12.0, side="BUY", neg_risk=False)
        self.assertTrue(res_fast["success"])
        self.assertEqual(len(meta_calls), 0)
        self.assertEqual(posted_orders[-1], ("tok_auth_001", 0.99, 12.0))

        # 3. Unverified 0.001 prewarm seed with sub-cent 0.991 price -> verifies metadata & quantizes to 0.99 BEFORE HTTP 400!
        ex._tick_size_cache["tok_unverified_subcent"] = 0.001
        ex._neg_risk_cache["tok_unverified_subcent"] = False

        async def _resolve_001_tick(tid, price_hint=None, explicit_neg_risk=None):
            meta_calls.append((tid, price_hint))
            ex._tick_size_cache[tid] = 0.01
            ex._authoritative_clob_tick_ts[tid] = time.monotonic()
            return (0.01, False)

        ex.get_token_metadata_async = _resolve_001_tick
        res_subcent = await ex.post_maker_entry_order_async(
            "tok_unverified_subcent", 0.991, 12.0, side="BUY", neg_risk=False
        )
        self.assertTrue(res_subcent["success"])
        self.assertEqual(len(meta_calls), 1)
        self.assertEqual(posted_orders[-1][0], "tok_unverified_subcent")
        self.assertAlmostEqual(posted_orders[-1][1], 0.99, places=4)

        # 4. _apply_enforced_tick_size evicts stale sub-cent tuple entries from _presigned_maker_repeg_cache
        ex._presigned_maker_repeg_cache[("tok_400_evict", 0.991, 12.0, "BUY", False, "0.001")] = (
            time.monotonic(),
            b"{}",
        )
        ex._presigned_maker_repeg_cache[("other_tok", 0.991, 12.0, "BUY", False, "0.001")] = (
            time.monotonic(),
            b"{}",
        )
        ex._apply_enforced_tick_size("tok_400_evict", 0.01, "0.01", ttl_sec=900.0, from_clob_400=True)
        remaining_keys = list(ex._presigned_maker_repeg_cache.keys())
        self.assertEqual(remaining_keys, [("other_tok", 0.991, 12.0, "BUY", False, "0.001")])

    async def test_sub5_share_and_subcent_partial_fak_market_order_sync_and_async(self) -> None:
        """#16 Item 1: `<5`-share & sub-cent (`2.0 sh @ $0.997` = `$1.99 >= $1.00`) partial-FAK BUY uses `MarketOrderArgsV2` / `create_market_order`."""
        tok_997 = "997000111222333444555"
        tok_998 = "998000111222333444555"
        book_997 = {"asks": [{"price": 0.997, "size": 2.0}], "bids": [{"price": 0.995, "size": 25.0}]}
        book_998 = {"asks": [{"price": 0.998, "size": 2.0}], "bids": [{"price": 0.996, "size": 25.0}]}

        class _LiveClobStub:
            def __init__(self) -> None:
                self.host = "https://clob.polymarket.com"
                self._ClobClient__tick_sizes: dict[str, str] = {}
                self._ClobClient__neg_risk: dict[str, bool] = {}
                self._ClobClient__fee_rates: dict[str, int] = {}
                self._ClobClient__fee_infos: dict[str, object] = {}
                self._ClobClient__cached_version = 2
                self._ClobClient__token_condition_map: dict[str, str] = {}
                # Ensure _safe_create_order never misroutes MarketOrderArgsV2 to FastV2OrderSigner.create_order!
                self._fast_v2_signer = SimpleNamespace(
                    create_order=lambda *_a, **_kw: (_ for _ in ()).throw(
                        AssertionError("FastV2OrderSigner.create_order must NOT be called for MarketOrderArgsV2")
                    )
                )
                self.market_orders: list[tuple[object, object]] = []
                self.limit_orders: list[tuple[object, object]] = []
                self.posted: list[tuple[object, object, bool, bool]] = []

            def get_tick_size(self, token_id: str) -> str:
                return "0.001"

            def get_neg_risk(self, token_id: str) -> bool:
                return False

            def create_order(self, args: object, options: object = None) -> dict[str, object]:
                self.limit_orders.append((args, options))
                raise AssertionError("create_order (OrderArgsV2) must NOT be called on <5-sh / 0.997 MarketOrder FAK")

            def create_market_order(self, args: object, options: object = None) -> dict[str, object]:
                self.market_orders.append((args, options))
                return {
                    "tokenId": getattr(args, "token_id", ""),
                    "amount": getattr(args, "amount", 0.0),
                    "price": getattr(args, "price", 0.0),
                    "orderType": getattr(args, "order_type", None),
                }

            def post_order(
                self, signed: object, order_type: object, post_only: bool = False, defer_exec: bool = True
            ) -> dict[str, object]:
                self.posted.append((signed, order_type, bool(post_only), bool(defer_exec)))
                amt = float((signed or {}).get("amount", 1.99)) if isinstance(signed, dict) else 1.99
                px = float((signed or {}).get("price", 0.997)) if isinstance(signed, dict) else 0.997
                return {
                    "orderID": f"0xFAK_MKT_{len(self.posted)}",
                    "status": "MATCHED",
                    "makingAmount": f"{amt:.2f}",
                    "takingAmount": f"{(amt / px):.4f}",
                    "tradeIDs": [f"TRD_{len(self.posted)}"],
                    "transactionsHashes": [],
                }

        with tempfile.TemporaryDirectory() as td:
            tmp_p = Path(td)
            ex = _make_bare_executor(dry_run=False, ledger_path=tmp_p / "ledger.jsonl")
            stub = _LiveClobStub()
            ex.client = stub
            ex.order_ladder_cache = None
            ex._log_order = lambda _res: None

            # 1. Sync live execute_snipe_order: 2.0 sh @ $0.997 ($1.994 -> amount=$1.99, price=0.997, FAK)
            res_sync = ex.execute_snipe_order(
                trade_id="CLINCH_SYNC_997",
                token_id=tok_997,
                target_token="YES",
                notional_usd=1.994,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_id="7099701",
                condition_id="0x" + "97" * 32,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_pre_balance=0.0,
                prefetched_book=book_997,
                neg_risk=False,
                allow_partial_fak=True,
                min_order_shares=1.1,
            )
            self.assertTrue(res_sync.success, res_sync.error)
            self.assertEqual(len(stub.limit_orders), 0)
            self.assertEqual(len(stub.market_orders), 1)
            m_arg_sync, m_opt_sync = stub.market_orders[0]
            self.assertAlmostEqual(float(getattr(m_arg_sync, "amount")), 1.99, places=4)
            self.assertAlmostEqual(float(getattr(m_arg_sync, "price")), 0.997, places=4)
            self.assertEqual(str(getattr(m_arg_sync, "order_type")), str(getattr(exec_mod.OrderType, "FAK", "FAK")))
            self.assertEqual(str(getattr(m_opt_sync, "tick_size")), "0.001")
            self.assertAlmostEqual(float(res_sync.notional_usd), 1.99, places=2)
            self.assertGreaterEqual(float(res_sync.size), 1.99)

            # 2. Async zero-hop execute_snipe_order_async: 2.0 sh @ $0.997 -> _sign_and_post_async_zero_hop uses create_market_order
            ex._can_use_native_async_post_order = lambda: True
            ex._serialize_signed_order_payload = lambda signed, ot, po, de: {
                "order": signed,
                "orderType": str(ot),
                "postOnly": bool(po),
                "deferExec": bool(de),
            }
            ex._encode_fast_l2_request = lambda ep, payload, method="POST": ({"X-Test": "1"}, json.dumps(payload).encode())

            async def _fake_hot_post(endpoint, headers, body_bytes, stage=None):
                if stage is not None:
                    stage["submitted"] = True
                    stage["t_post_start"] = time.perf_counter()
                return (
                    {
                        "orderID": "0xFAK_ASYNC_ZH_997",
                        "status": "MATCHED",
                        "makingAmount": "1.99",
                        "takingAmount": "1.9959",
                        "tradeIDs": ["TRD_ZH_1"],
                        "transactionsHashes": [],
                    },
                    "cf-zh-997",
                    time.perf_counter(),
                )

            ex._exec_hot_async_post = _fake_hot_post
            ex._tick_size_cache[tok_997] = 0.01  # Stale 0.01 must auto-refresh to 0.001 at 0.997!
            ex._boundary_tick_recheck_ts.pop(tok_997, None)
            res_async_zh = await ex.execute_snipe_order_async(
                trade_id="CLINCH_ASYNC_ZH_997",
                token_id=tok_997,
                target_token="YES",
                notional_usd=1.994,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_id="7099701",
                condition_id="0x" + "97" * 32,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_pre_balance=0.0,
                prefetched_book=book_997,
                neg_risk=False,
                allow_partial_fak=True,
                min_order_shares=1.1,
            )
            self.assertTrue(res_async_zh.success, res_async_zh.error)
            self.assertEqual(len(stub.market_orders), 2)
            m_arg_zh, m_opt_zh = stub.market_orders[1]
            self.assertAlmostEqual(float(getattr(m_arg_zh, "amount")), 1.99, places=4)
            self.assertAlmostEqual(float(getattr(m_arg_zh, "price")), 0.997, places=4)
            self.assertEqual(str(getattr(m_opt_zh, "tick_size")), "0.001")

            # 3. Async hot-pool fallback execute_snipe_order_async: 2.0 sh @ $0.998 -> _sign_and_post_single_hop uses create_market_order
            ex._can_use_native_async_post_order = lambda: False
            res_async_pool = await ex.execute_snipe_order_async(
                trade_id="CLINCH_ASYNC_POOL_998",
                token_id=tok_998,
                target_token="YES",
                notional_usd=1.996,
                target_price=0.998,
                side="BUY",
                depth_hurdle=1.0,
                market_id="7099801",
                condition_id="0x" + "98" * 32,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                max_price_ceiling=0.998,
                min_price_floor=0.50,
                prefetched_pre_balance=0.0,
                prefetched_book=book_998,
                neg_risk=False,
                allow_partial_fak=True,
                min_order_shares=1.1,
            )
            self.assertTrue(res_async_pool.success, res_async_pool.error)
            self.assertEqual(len(stub.market_orders), 3)
            m_arg_pool, _ = stub.market_orders[2]
            self.assertAlmostEqual(float(getattr(m_arg_pool, "amount")), 1.99, places=4)
            self.assertAlmostEqual(float(getattr(m_arg_pool, "price")), 0.998, places=4)

            # 4. Dry-run parity (client=None) on uncached 0.997 sub-cent <5-share book (sync + async)
            ex_dry = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_p / "dry_ledger.jsonl")
            r_dry_s = ex_dry.execute_snipe_order(
                trade_id="DRY_997_SYNC",
                token_id="777997000111222",
                target_token="YES",
                notional_usd=1.994,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_book=book_997,
                allow_partial_fak=True,
                min_order_shares=1.1,
            )
            r_dry_a = await ex_dry.execute_snipe_order_async(
                trade_id="DRY_997_ASYNC",
                token_id="777997000111333",
                target_token="YES",
                notional_usd=1.994,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_book=book_997,
                allow_partial_fak=True,
                min_order_shares=1.1,
            )
            self.assertTrue(r_dry_s.success, r_dry_s.error)
            self.assertTrue(r_dry_a.success, r_dry_a.error)
            self.assertAlmostEqual(r_dry_s.price, 0.997, places=4)
            self.assertAlmostEqual(r_dry_a.price, 0.997, places=4)
            self.assertAlmostEqual(r_dry_s.size, r_dry_a.size, places=4)
            self.assertAlmostEqual(r_dry_s.size, 1.9959, places=4)

            # 5. Fail-closed <$1.00 rejection (both thin book $0.997 and <$1.00 notional on deep book)
            prev_mkt_cnt = len(stub.market_orders)
            thin_sub1_book = {"asks": [{"price": 0.997, "size": 1.0}], "bids": []}
            deep_997_book = {"asks": [{"price": 0.997, "size": 10.0}], "bids": []}
            r_fail_thin = ex.execute_snipe_order(
                trade_id="FAIL_THIN_SUB1",
                token_id=tok_997,
                target_token="YES",
                notional_usd=2.0,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_book=thin_sub1_book,
                allow_partial_fak=True,
                min_order_shares=1.0,
            )
            r_fail_notional = await ex.execute_snipe_order_async(
                trade_id="FAIL_NOTIONAL_SUB1",
                token_id=tok_997,
                target_token="YES",
                notional_usd=0.95,
                target_price=0.997,
                side="BUY",
                depth_hurdle=1.0,
                market_fee_rate=0.0,
                max_price_ceiling=0.997,
                min_price_floor=0.50,
                prefetched_book=deep_997_book,
                allow_partial_fak=True,
                min_order_shares=0.5,
            )
            self.assertFalse(r_fail_thin.success)
            self.assertFalse(r_fail_notional.success)
            self.assertEqual(len(stub.market_orders), prev_mkt_cnt)

    def test_zero_trust_permission_gate_clean_on_owned_files(self) -> None:
        """D-002 / D-003: Verifies PermissionGate.inspect_candidate_diff passes (True, []) on our owned files."""
        owned_files = [
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/polymarket_live_executor.py",
            "tests/test_v9_harvester_ws_and_latency.py",
            "tests/test_v590_fast_cancel_ws_hedge_and_synthetic_maker.py",
        ]
        harv_lines = (REPO_ROOT / owned_files[0]).read_text(encoding="utf-8").splitlines()
        exec_lines = (REPO_ROOT / owned_files[1]).read_text(encoding="utf-8").splitlines()
        test_lines = (REPO_ROOT / owned_files[2]).read_text(encoding="utf-8").splitlines()
        t590_lines = (REPO_ROOT / owned_files[3]).read_text(encoding="utf-8").splitlines()[200:215]
        exec_edited_ranges = [
            (745, 850),
            (1465, 1495),
            (1720, 1885),
            (2540, 2575),
            (2840, 2880),
            (3210, 3495),
            (3595, 3675),
            (3780, 3975),
            (6995, 7030),
            (7140, 7215),
            (7370, 7400),
            (8035, 8080),
            (8190, 8265),
            (8380, 8455),
            (8880, 8950),
            (9320, 9420),
            (11595, 11625),
            (11915, 11945),
            (12090, 12120),
        ]
        exec_added = [
            exec_lines[i - 1]
            for start_ln, end_ln in exec_edited_ranges
            for i in range(start_ln, min(end_ln, len(exec_lines)) + 1)
        ]
        combined_diff = "\n".join(f"+{ln}" for ln in (harv_lines + exec_added + test_lines + t590_lines))
        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(owned_files, combined_diff)
        self.assertTrue(ok, f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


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
