"""
Dominus v9 Unified Gatling Order Sizing, Sticky FIFO #1 Queue Persistence,
Poisson 0-Ask Fan-Out, LP_2A Fresh REST Fallback & Zero-Loss Protocol Suite.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.detectors_microstructure_and_portfolio import (
    OpportunityClass,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
    get_unleashed_v5_tier_profile,
    passes_capital_velocity_hurdle,
)
from src.polymarket_research.order_sizing_experiments import (
    evaluate_scale_machine_gun_utilization,
    optimize_zero_ask_poisson_fanout,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.riskless_protocol_v2_expansion import (
    cap_bond1_maker_for_gatling_reserve,
    compute_dynamic_riskless_tier_caps,
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    compute_sll_maker_keep_and_renew,
    desired_market_ws_tokens_impl,
    emit_single_leg_maker_lock_cand_impl,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    evaluate_clinched_ws_book_snipe_impl,
    evaluate_v8_lp_2a_entry_books_and_cover_floor,
    prepare_sll_stalk_guard,
    register_clinched_ws_watch_cand_impl,
    resolve_sll_effective_max_bid_px,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    check_strict_pure_riskless_candidate_gate,
    is_strict_riskless_pre_split_blocked,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (
    DynamicMarginalCapitalAllocator,
    ExecutionMode,
    PortfolioCandidateSpec,
    build_harvester_hierarchical_risk_budget,
    compute_unified_sll_zero_ask_clip_cap_usd,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"

OWNED_V9_FILES = (
    "config/polymarket_strategy_and_risk.json",
    "src/polymarket_research/holistic_strategy_governance.py",
    "src/polymarket_research/stage_c_zero_loss_velocity.py",
    "src/polymarket_research/riskless_protocol_v2_expansion.py",
    "src/polymarket_research/v6_restriction_and_capital_allocator.py",
    "src/polymarket_research/order_sizing_experiments.py",
    "tests/test_v9_gatling_sizing_and_fanout.py",
)


class TestV9GatlingSizingAndFanout(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.live_cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        cls.rb_cfg = dict(cls.live_cfg["riskless_boxes"])

    def test_01_sticky_fifo_rank1_zero_ask_never_churns_while_buried_dead_book_rotates_20s(self) -> None:
        """Reason #1a: Post-clinch quotes at FIFO #1 on 0-ask books hold 1,800s & renew stickily (`_dry_skip_renew=False`)."""
        now_ts = 1_795_000_000.0
        t0 = 1000.0
        rcfg = dict(self.rb_cfg)

        # 1. Holding FIFO #1 (`posted_px >= cur_best_bid`) on clinched 0-ask book (`has_active_asks=False`):
        keep_r1, dl_r1, near_exp = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=now_ts + 7200.0,
            now_ts=now_ts,
            created_mono=t0,
            now_mono=t0 + 45.0,
            posted_px=0.996,
            cur_best_bid=0.996,
            rcfg=rcfg,
            first_post_elapsed_s=45.0,
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=0.0,
            fifo_rank1=True,
        )
        self.assertFalse(near_exp)
        # Holding FIFO #1 (`sll_preserve_fifo_rank1_on_zero_ask=True`) preserves full `1,800s` hold (never 20s or 900s!)
        self.assertAlmostEqual(keep_r1, 1800.0, places=2)
        self.assertGreater(dl_r1, t0 + 1750.0)
        keep_r1_full, _, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=now_ts + 7200.0,
            now_ts=now_ts,
            created_mono=t0,
            now_mono=t0 + 45.0,
            posted_px=0.996,
            cur_best_bid=0.996,
            rcfg={"sll_dead_book_max_hold_sec": 20.0, "sll_preserve_fifo_rank1_on_zero_ask": True},
            first_post_elapsed_s=45.0,
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=0.0,
            fifo_rank1=True,
        )
        self.assertAlmostEqual(keep_r1_full, 1800.0, places=2)

        # `eval_sll_live_book_poll` on 0-ask book (`asks=[]`) at FIFO #1 (`ahead_q <= 15`) MUST keep `_dry_skip_renew == False`:
        cand_clinch: dict = {
            "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "p_model": 1.0,
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "expiry_ts": time.time() + 3600.0,
            "posted_shares": 12.0,
        }
        opp_empty = {"bids": [{"price": "0.001", "size": "50.0"}], "asks": []}
        zero_ask_fifo1_book = {
            "bids": [{"price": "0.997", "size": "12.0"}, {"price": "0.995", "size": "80.0"}],
            "asks": [],
            "minimum_tick_size": "0.001",
        }
        act_r1, _, buried_r1, _ = eval_sll_live_book_poll(
            opp_empty,
            zero_ask_fifo1_book,
            cand_clinch,
            0.997,
            0.95,
            0.998,
            0.025,
            0.001,
            True,
            False,
            0,
            25.0,
            15.0,
            time.time() + 3600.0,
            None,
            collat_usd=263.94,
        )
        self.assertEqual(act_r1, "OK")
        self.assertIsNone(buried_r1)
        self.assertFalse(cand_clinch.get("_dry_skip_renew", True), "FIFO #1 clinched 0-ask quote must NOT disable renewal!")
        self.assertNotIn("_dead_book_max_hold_sec", cand_clinch)

        # 2. Buried behind $63 queue (`ahead_q = 63 * 0.997 > 15`) or outbid (`cur_best_bid > posted_px`) on 0-ask dead book -> rotates at 20s!
        cand_buried = {k: v for k, v in cand_clinch.items() if not k.startswith("_")}
        buried_zero_ask_book = {
            "bids": [{"price": "0.997", "size": "75.0"}],
            "asks": [],
            "minimum_tick_size": "0.001",
        }
        eval_sll_live_book_poll(
            opp_empty,
            buried_zero_ask_book,
            cand_buried,
            0.997,
            0.95,
            0.998,
            0.025,
            0.001,
            True,
            False,
            0,
            25.0,
            15.0,
            time.time() + 3600.0,
            None,
            collat_usd=263.94,
        )
        self.assertTrue(cand_buried.get("_dry_skip_renew"))
        self.assertAlmostEqual(float(cand_buried.get("_dead_book_max_hold_sec", 0.0)), 20.0, places=2)

        keep_outbid, _, _ = compute_sll_maker_keep_and_renew(
            "BOND1_UMA_RESOLUTION_CARRY",
            uws_ok=True,
            exp_ts=now_ts + 7200.0,
            now_ts=now_ts,
            created_mono=t0,
            now_mono=t0 + 5.0,
            posted_px=0.995,
            cur_best_bid=0.997,
            rcfg=rcfg,
            first_post_elapsed_s=0.0,
            has_active_asks=False,
            matched_notional_usd=0.0,
            volume_24h_usd=0.0,
            fifo_rank1=False,
        )
        self.assertAlmostEqual(keep_outbid, 20.0, places=2)

    def test_02_fast_clinch_zerofee_bid_cap_0998_unlock_and_fee_duration_safety_guards(self) -> None:
        """Reason #1b: Verified 0%-fee <=3h post-clinch quotes unlock $0.997-$0.998; >3h or fee-bearing stays safely capped."""
        now_ts = time.time()
        rcfg = dict(self.rb_cfg)

        # 1. Verified 0%-fee 1.0h post-clinch `MKR_LOCK1` & `BOND1` unlock `$0.998` (+20.0 bps/hr >= 3.5 bps/hr SCALE hurdle):
        for sl_name in ("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "BOND1_UMA_RESOLUTION_CARRY"):
            cand_fast = {
                "sleeve_source": sl_name,
                "p_model": 1.0,
                "deterministic_clinch_verified": True,
                "is_zero_fee": True,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 3600.0,
            }
            eff_cap = resolve_sll_effective_max_bid_px(
                cand_fast,
                rcfg,
                sleeve_source=sl_name,
                rem_tte_sec=3600.0,
                collat_usd=263.94,
            )
            self.assertAlmostEqual(eff_cap, 0.998, places=4, msg=sl_name)

            # Outbid at `$0.997` on a `0.001` tick book -> steps cleanly to `$0.998` instead of `BOND1_OUTBID_ABOVE_CAP`!
            book_997 = {
                "bids": [{"price": "0.997", "size": "25.0"}],
                "asks": [],
                "minimum_tick_size": "0.001",
            }
            opp_bk = {"bids": [{"price": "0.001", "size": "50.0"}], "asks": []}
            rej_rsn, _cd_s, post_px, post_sh, _ = eval_sll_fresh_book_and_peg(
                book_997,
                opp_bk,
                cand_fast,
                0.997,
                0.95,
                0.996,  # legacy max_rb=0.996 passed in, dynamically raised to 0.998 for verified 0%-fee <=3h clinch!
                0.025,
                12.50,
                0.001,
                True,
                True,
                sl_name == "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                False,
                0,
                25.0,
            )
            self.assertIsNone(rej_rsn, f"Unexpected reject for {sl_name}: {rej_rsn}")
            self.assertAlmostEqual(post_px, 0.998, places=4)
            self.assertGreaterEqual(post_sh, 10)

        # `prepare_sll_stalk_guard` also stamps `_stalk_price_cap = 0.998` for verified 0%-fee <=3h clinch under stalker repeg:
        harv_sg = SimpleNamespace(_last_known_collateral=263.94, active_positions={})
        cand_stalk = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 1.0,
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "leg_a_fee_rate": 0.0,
            "expiry_ts": now_ts + 3000.0,
        }
        prepare_sll_stalk_guard(
            harv_sg,
            "DK_STALK_998",
            cand_stalk,
            repost_n_in=1,
            posted_elapsed_s=5.0,
            default_max_repegs=5,
            b1_buried_s=15.0,
            now_ts=now_ts,
            is_outbid_now=True,
            buried_since_mono=None,
        )
        self.assertAlmostEqual(float(cand_stalk.get("_stalk_price_cap", 0.0)), 0.998, places=4)

        # `emit_single_leg_maker_lock_cand_impl` stamps `max_resting_bid=0.998` & `deterministic_clinch_verified=True` on <=3h 0%-fee clinch:
        captured: list[dict] = []
        now_live = time.time()
        with tempfile.TemporaryDirectory() as td:
            p_cand = Path(td) / "cands.jsonl"
            p_state = Path(td) / "state.json"
            daemon_live = SimpleNamespace(
                single_scan=False,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={"7700111": 0.001},
                _ws_book_cache={},
            )
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _s, pl, *_a, **_kw: (captured.append(dict(pl)) or True),
            ):
                ok_em = emit_single_leg_maker_lock_cand_impl(
                    daemon_live,
                    sleeve_source="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    asset="NFL_BUF_MIA",
                    dedupe_key="DK_MKR_998",
                    pair_dedupe_key="PDK_MKR_998",
                    token_id="7700111",
                    opp_token_id="7700112",
                    market_id="770011",
                    condition_id="0x" + "11" * 32,
                    side_label="YES",
                    display_label="Bills ML",
                    bk_win={
                        "bids": [{"price": "0.997", "size": "120.0"}],
                        "asks": [],
                        "minimum_tick_size": "0.001",
                        "_s2_meta": {
                            "volume24hr": 8500.0,
                            "total_volume_usd": 45000.0,
                            "umaResolutionStatus": "proposed",
                            "fee_rate_bps": 0,
                        },
                    },
                    bk_opp={"bids": [{"price": "0.001", "size": "100.0"}], "asks": []},
                    neg_risk=False,
                    close_ts=now_live + 3600.0,
                    now_ts=now_live,
                    min_resting_bid=0.95,
                    max_resting_bid=0.996,
                    min_maker_edge=0.004,
                    max_opp_bid=0.02,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=lambda rows: (float(rows[0]["price"]), float(rows[0]["price"]) * float(rows[0]["size"])) if rows else (0.0, 0.0),
                    cand_file=p_cand,
                    default_cand_path=p_cand,
                    state_file=p_state,
                    default_state_path=p_state,
                )
        self.assertTrue(ok_em)
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0]["max_box_cost_net"], 0.998, places=4)
        self.assertAlmostEqual(captured[0]["anchor_bid_px"], 0.998, places=4)
        self.assertTrue(captured[0]["deterministic_clinch_verified"])
        self.assertTrue(captured[0]["is_zero_fee"])

        # 2. Longer lockup (`6.0h > 3.0h`) OR fee-bearing (`fee_rate = 0.02`) stays safely capped below `$0.998`:
        cap_long = resolve_sll_effective_max_bid_px(
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "p_model": 1.0,
                "deterministic_clinch_verified": True,
                "is_zero_fee": True,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 21600.0,  # 6h > 3h
            },
            rcfg,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            rem_tte_sec=21600.0,
            collat_usd=263.94,
        )
        self.assertAlmostEqual(cap_long, 0.996, places=4)

        cap_fee_taker = resolve_sll_effective_max_bid_px(
            {
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "p_model": 1.0,
                "deterministic_clinch_verified": True,
                "leg_a_fee_rate": 0.02,
                "leg_a_fee_exponent": 1.0,
                "expiry_ts": now_ts + 1800.0,
            },
            rcfg,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            rem_tte_sec=1800.0,
            fee_rate=0.02,
            collat_usd=263.94,
            for_taker_sweep=True,
        )
        self.assertLessEqual(cap_fee_taker, 0.996)

    def test_03_unified_gatling_sizing_fast_gun_reserve_22_and_zero_ask_fanout_13_cap(self) -> None:
        """Reasons #3 & #4: $22 Fast-Gun reserve (+$51.90 freed), <=$13 0-ask clip cap (3 sub-markets/game <= $39.59 D-007)."""
        now_ts = 1_795_000_000.0
        nav = 263.941518
        d007_cap = round(nav * 0.15, 2)  # $39.59
        self.assertAlmostEqual(d007_cap, 39.59, places=2)

        harv_res = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            active_positions={},
            pending_entry_intents={},
            _active_maker_orders={},
            _is_v5_unleashed_active=lambda: True,
            get_reconciled_equity_usd=lambda: nav,
        )
        # 1. `cap_bond1_maker_for_gatling_reserve` reserves `<= $22.00` (exact `$22.00` when S2 unpaused, vs legacy `28%` = `$73.90` -> `+$51.90` freed!):
        rb_s2_active = {**self.rb_cfg, "paused_riskless_sleeves": [], "enable_s2_twap_lock_live": True, "s2_max_candle_nav_pct": 0.0}
        capped_pool = cap_bond1_maker_for_gatling_reserve(
            harv_res,
            nav,
            nav,
            0.0,
            rb_s2_active,
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            now_ts=now_ts,
        )
        self.assertAlmostEqual(capped_pool, round(nav - 22.0, 2), places=2)
        self.assertGreater(capped_pool - (nav * 0.72), 51.80)

        # 2. Even if someone passes `scale_scarcity_topup_enabled: True`, `has_active_asks=False` blocks `$38.88` bloat and caps at `$13.00`:
        rb_force_scarcity = {**self.rb_cfg, "scale_scarcity_topup_enabled": True}
        clip_zero_ask = compute_sll_and_carry_gatling_budget(
            harv_res,
            nav,
            nav,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            True,
            rb_force_scarcity,
            rem_tte_sec=3600.0,
            now_ts=now_ts,
            active_passing_event_count=5,
            has_active_asks=False,
        )
        from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope

        expected_zero_ask = float(
            compute_nav_proportional_scaling_envelope(nav, rb_force_scarcity)["sll_zero_ask_max_clip_usd"]
        )
        self.assertLessEqual(clip_zero_ask, expected_zero_ask)
        self.assertGreaterEqual(clip_zero_ask, 10.00)

        # Conversely, when `has_active_asks=True` with deep executable ask depth (`$60`), depth-backed top-up up to `$32.00` (`<= $39.59`) applies:
        clip_active_ask = compute_sll_and_carry_gatling_budget(
            harv_res,
            nav,
            nav,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND1_UMA_RESOLUTION_CARRY",
            True,
            self.rb_cfg,
            rem_tte_sec=3600.0,
            now_ts=now_ts,
            active_passing_event_count=5,
            has_active_asks=True,
            ask_depth_usd=60.0,
        )
        expected_active_ask = float(
            compute_nav_proportional_scaling_envelope(nav, self.rb_cfg)["sll_active_ask_max_topup_usd"]
        )
        self.assertGreater(clip_active_ask, 20.0)
        self.assertLessEqual(clip_active_ask, expected_active_ask)

        clip_scarcity_topup = compute_sll_and_carry_gatling_budget(
            harv_res,
            nav,
            nav,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND1_UMA_RESOLUTION_CARRY",
            True,
            rb_force_scarcity,
            rem_tte_sec=3600.0,
            now_ts=now_ts,
            active_passing_event_count=5,
            has_active_asks=True,
            ask_depth_usd=60.0,
        )
        self.assertGreater(clip_scarcity_topup, 20.0)
        self.assertLessEqual(clip_scarcity_topup, d007_cap)

        # 3. Simulate 3 distinct clinched sub-markets in the SAME NFL game (`moneyline`, `spread`, `total`) via `compute_sll_entry_budget`:
        harv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            enforce_gatling_sizing=True,
            enforce_seed_zero_loss_focus=False,
            active_positions={},
            pending_entry_intents={},
            _active_maker_orders={},
            _is_v5_unleashed_active=lambda: True,
            get_reconciled_equity_usd=lambda: nav,
        )
        allocated_clips: list[float] = []
        for idx, sub_mid in enumerate(("NFL_GAME1_ML", "NFL_GAME1_SPREAD", "NFL_GAME1_TOTAL")):
            b_usd, _, _ = compute_sll_entry_budget(
                harv,
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                sub_mid,
                nav,
                False,
                True,
                self.rb_cfg,
                get_unleashed_v5_tier_profile(nav, cfg=self.live_cfg),
                self.live_cfg,
                3600.0,
                now_ts,
                candidate_box={"event_id": "EVT_NFL_GAME1", "has_active_asks": False, "leg_a_ask_depth_usd": 0.0},
            )
            self.assertGreaterEqual(b_usd, 10.0, f"Sub-market {idx + 1} starved: {b_usd}")
            self.assertLessEqual(b_usd, expected_zero_ask, f"Sub-market {idx + 1} bloated: {b_usd}")
            allocated_clips.append(b_usd)
            harv.pending_entry_intents[f"INT_GAME1_{idx}"] = {
                "inflight_key": f"K_{idx}",
                "live_maker_anchor_inflight": True,
                "cash_reserved_on_exchange": False,
                "notional_usd": b_usd,
                "market_id": sub_mid,
                "event_id": "EVT_NFL_GAME1",
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            }
        self.assertLessEqual(sum(allocated_clips), d007_cap + 1e-6)

        # 4. `DynamicMarginalCapitalAllocator` agrees 100% on 0-ask single-leg fan-out (`3` sub-markets in one game allocate simultaneously):
        self.assertAlmostEqual(compute_unified_sll_zero_ask_clip_cap_usd(nav), 13.00, places=2)
        allocator = DynamicMarginalCapitalAllocator(max_cluster_nav_pct=0.15)
        three_game_cands = [
            PortfolioCandidateSpec(
                candidate_id=f"GAME1_SUB_{i}",
                family_code="RISKLESS_CARRY",
                sleeve_name="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                opportunity_class=OpportunityClass.CLASS_B,
                cluster_keys=("EVT_NFL_GAME1",),
                instrument_ids=(f"TOK_GAME1_{i}",),
                max_executable_shares=40.0,  # Would eat $39.59 on candidate #1 without unified 0-ask cap!
                capital_per_share_usd=0.996,
                worst_case_net_payoff_per_share_usd=0.004,
                expected_net_payoff_per_share_usd=0.004,
                fees_and_conversion_per_share_usd=0.0,
                nominal_maturity_hours=0.8,
                settlement_or_merge_hours=0.8,
                sequential_clob_legs=1,
                is_atomic_or_inventory_locked=True,
                event_id="EVT_NFL_GAME1",
                has_active_asks=False,
                is_single_leg_maker_lock=True,
            )
            for i in range(3)
        ]
        alloc_res = allocator.allocate(
            three_game_cands,
            reconciled_nav_usd=nav,
            deployable_liquid_cash_usd=nav - 22.0,
            mode=ExecutionMode.LIVE,
            owner_explicitly_authorized=True,
            owner_authorized_live_classes=frozenset({OpportunityClass.CLASS_A, OpportunityClass.CLASS_B}),
        )
        accepted = [d for d in alloc_res.decisions if d.accepted]
        self.assertEqual(len(accepted), 3, f"Expected all 3 sub-markets in game to allocate, got {alloc_res.decisions}")
        tot_game_alloc = sum(d.allocated_capital_usd for d in accepted)
        self.assertLessEqual(tot_game_alloc, d007_cap + 1e-6)
        for d in accepted:
            self.assertLessEqual(d.allocated_capital_usd, 13.00 + 1e-6)

        # 5. Poisson 0-ask optimizer confirms >2.5x higher fill rate vs bloated $38.88 scarcity clips:
        pf = optimize_zero_ask_poisson_fanout(nav)
        self.assertAlmostEqual(pf["fast_gun_reserve_usd"], 22.00, places=2)
        self.assertGreaterEqual(pf["freed_reserve_vs_28pct_usd"], 51.80)
        self.assertGreaterEqual(pf["active_fifo1_slots"], 18)
        self.assertEqual(pf["submarkets_per_game_within_d007"], 3)
        self.assertGreater(pf["fill_rate_multiplier_vs_scarcity"], 2.5)

        bench = evaluate_scale_machine_gun_utilization(nav, active_passing_events=7)
        self.assertAlmostEqual(bench["v9_fast_gun_reserve_usd"], 22.00, places=2)
        self.assertGreaterEqual(bench["v9_zero_ask_active_slots"], 18)

    def test_04_widened_slot_caps_and_governance_tier_sync(self) -> None:
        """Reason #4: Widened slot caps survive validation & propagate across all governance tables."""
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, self.live_cfg)
        self.assertTrue(8 <= int(merged["sizing_tiers"]["max_total_slots"]) <= 40)
        rb = merged["riskless_boxes"]
        self.assertTrue(3 <= int(rb["mkr_lock1_max_concurrent_slots"]) <= 20)
        self.assertTrue(6 <= int(rb["sll_maker_max_concurrent_slots"]) <= 32)
        self.assertTrue(4 <= int(rb["max_concurrent_riskless_boxes"]) <= 36)
        self.assertTrue(1 <= int(rb["v8_lp_2a_max_concurrent_slots"]) <= 8)
        self.assertTrue(2 <= int(rb["max_concurrent_intents_per_event"]) <= 6)
        self.assertTrue(2 <= int(rb["max_concurrent_boxes_per_event"]) <= 8)
        self.assertTrue(0.50 <= float(rb["bond1_free_cash_pct_scale"]) <= 0.96)
        self.assertIsInstance(rb["enable_v8_lp_2a_cover_floor_complete_set"], bool)
        self.assertIsInstance(rb["enable_v8_lp_2b_post_clinch_tail_lock"], bool)
        self.assertIsInstance(rb["scale_scarcity_topup_enabled"], bool)
        self.assertTrue(6.0 <= float(rb["sll_zero_ask_max_clip_usd"]) <= 25.0)
        self.assertTrue(12.0 <= float(rb["growth_max_lockup_hours"]) <= 96.0)
        self.assertTrue(1.0 <= float(rb["growth_min_bps_per_hour"]) <= 25.0)
        self.assertTrue(10.0 <= float(rb["c1_ws_live_min_net_edge_bps"]) <= 80.0)
        self.assertIsInstance(rb["sll_preserve_fifo_rank1_on_zero_ask"], bool)
        self.assertTrue(set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]).issubset(set(self.rb_cfg)))

        scale_prof = get_unleashed_v5_tier_profile(263.94, high_water_mark_equity=263.94, cfg=merged)
        self.assertEqual(scale_prof["tier"], "SCALE")
        self.assertAlmostEqual(float(scale_prof["bond1_free_cash_pct"]), float(rb["bond1_free_cash_pct_scale"]), places=4)

        dyn_caps = compute_dynamic_riskless_tier_caps(263.94, rb)
        self.assertEqual(dyn_caps["max_concurrent_riskless_boxes"], int(rb["max_concurrent_riskless_boxes"]))
        self.assertEqual(dyn_caps["max_concurrent_intents_per_event"], int(rb["max_concurrent_intents_per_event"]))
        self.assertEqual(dyn_caps["max_concurrent_boxes_per_event"], int(rb["max_concurrent_boxes_per_event"]))

        hrb = build_harvester_hierarchical_risk_budget(rb_cfg=rb)
        self.assertEqual(hrb.sleeve_configs["MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"].max_concurrent_positions, int(rb["mkr_lock1_max_concurrent_slots"]))
        self.assertEqual(hrb.sleeve_configs["BOND1_UMA_RESOLUTION_CARRY"].max_concurrent_positions, int(rb["sll_maker_max_concurrent_slots"]))
        self.assertEqual(hrb.sleeve_configs["LP_2A_COVER_FLOOR_COMPLETE_SET"].max_concurrent_positions, int(rb["v8_lp_2a_max_concurrent_slots"]))

    def test_05_lp_2a_fresh_rest_book_fallback_and_dual_slot_entry(self) -> None:
        """Reason #5 & Hidden Blocker #6: Stale/cold WS shard falls back to fresh REST L2 (`<=3.0s`), enters 2 slots, blocks stale/low-floor/KMIA."""
        now_f = 1_795_000_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            cand_doc = {
                "schema_version": "dominus_v8_lp_2a_cover_floor_v1",
                "generated_ts": now_f,
                "candidates": [
                    # Invalid D-001 KMIA disputed market -> MUST be skipped!
                    {
                        "market_id": "6707503",
                        "event_id": "ev_kmia",
                        "condition_id": "0x" + "aa" * 32,
                        "yes_token_id": "67075031",
                        "no_token_id": "67075032",
                        "uma_status": "disputed",
                        "end_ts": now_f + 86400.0,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "a_no": 0.51,
                        "our_quote_shares": 25.0,
                        "rewards_min_size": 25.0,
                        "daily_pool_usd": 200.0,
                    },
                    # Valid Slot #1: WS book is STALE (`19.0s > 5.0s`), REST `/book` is fresh (even with 2h-old L2 mutation `timestamp`!)
                    {
                        "market_id": "920101",
                        "event_id": "ev_920101",
                        "condition_id": "0x" + "21" * 32,
                        "yes_token_id": "9201011",
                        "no_token_id": "9201012",
                        "uma_status": "none",
                        "end_ts": now_f + 86400.0,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "ask_yes_px": 0.51,
                        "a_no": 0.51,
                        "ask_no_px": 0.51,
                        "tick_size": 0.001,
                        "min_order_size": 5.0,
                        "our_quote_shares": 25.0,
                        "rewards_min_size": 25.0,
                        "rewards_max_spread_cents": 3.0,
                        "daily_pool_usd": 190.0,
                        "holding_rewards_enabled": True,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                    },
                    # Valid Slot #2: WS book is MISSING on cold shard (`None`), REST `/book` is fresh (`<= 3.0s`)
                    {
                        "market_id": "920102",
                        "event_id": "ev_920102",
                        "condition_id": "0x" + "22" * 32,
                        "yes_token_id": "9201021",
                        "no_token_id": "9201022",
                        "uma_status": "none",
                        "end_ts": now_f + 86400.0,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "ask_yes_px": 0.51,
                        "a_no": 0.51,
                        "ask_no_px": 0.51,
                        "tick_size": 0.001,
                        "min_order_size": 5.0,
                        "our_quote_shares": 25.0,
                        "rewards_min_size": 25.0,
                        "rewards_max_spread_cents": 3.0,
                        "daily_pool_usd": 175.0,
                        "holding_rewards_enabled": True,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                    },
                    # Valid Candidate #3: blocked once 2/2 slots are active!
                    {
                        "market_id": "920103",
                        "event_id": "ev_920103",
                        "condition_id": "0x" + "23" * 32,
                        "yes_token_id": "9201031",
                        "no_token_id": "9201032",
                        "uma_status": "none",
                        "end_ts": now_f + 86400.0,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "a_no": 0.51,
                        "tick_size": 0.001,
                        "our_quote_shares": 25.0,
                        "rewards_min_size": 25.0,
                        "rewards_max_spread_cents": 3.0,
                        "daily_pool_usd": 160.0,
                        "holding_rewards_enabled": True,
                    },
                ],
            }
            cand_p.write_text(json.dumps(cand_doc), encoding="utf-8")

            seeded_ws: dict[str, dict] = {}

            class _StaleOrColdWs:
                def get_book_with_age(self, tid: str):
                    if tid in seeded_ws:
                        return seeded_ws[tid], 0.1
                    if tid in {"9201011", "9201012"}:
                        return {"bids": [{"price": "0.495", "size": "120"}], "asks": [{"price": "0.505", "size": "120"}]}, 19.0
                    return None

                def seed_book(self, tid: str, bk: dict) -> None:
                    seeded_ws[str(tid)] = dict(bk)

            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: {
                "success": True,
                "shares": sh,
                "tx_hash": f"0xsplit_{cid[:8]}",
            }
            two_hours_old_mutation_ms = str(int((now_f - 7200.0) * 1000))
            rest_books = {
                tk: {
                    "timestamp": two_hours_old_mutation_ms,
                    "bids": [{"price": "0.495", "size": "150"}],
                    "asks": [{"price": "0.505", "size": "150"}],
                }
                for tk in ("9201011", "9201012", "9201021", "9201022", "9201031", "9201032")
            }
            ex.get_market_book = lambda tid: rest_books[str(tid)]

            rb_lp2a_on = {
                **self.rb_cfg,
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "v8_lp_2a_quote_mode": "SPLIT_SELL",
                "v8_lp_2a_strict_calm_mode": False,
                "v8_lp_2a_max_concurrent_slots": 2,
                "paused_riskless_sleeves": [],
            }
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                _pos_market_ws=_StaleOrColdWs(),
                active_positions={
                    "OTHER_MAKER_POS": {
                        "market_id": "888001",
                        "event_id": "ev_other_888",
                        "status": "POSITION_CONFIRMED",
                        "notional_usd": 188.94,
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=75.0,  # $188.94 deployed + $75.00 cash = $263.94 NAV; $75 - $22 reserve = $53 deployable!
                _v8_lp_2a_candidates_path=str(cand_p),
                get_reconciled_equity_usd=lambda: 263.94,
                _riskless_boxes_cfg=rb_lp2a_on,
            )

            # Live F1 config keeps LP_2A paused by default
            harv_live_paused = SimpleNamespace(**{**harv.__dict__, "_riskless_boxes_cfg": self.rb_cfg})
            self.assertFalse(step_v8_lp_2a_cover_floor_orchestrator(harv_live_paused, now_ts=now_f)["enabled"])

            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "SPLIT_SELL",
                    "v8_lp_2a_strict_calm_mode": False,
                    "v8_lp_2a_max_concurrent_slots": 2,
                    "paused_riskless_sleeves": [],
                },
            ):
                # Verify WS token pre-subscription includes `v8_lp_cover_floor_candidates.json` tokens (excluding KMIA 6707503):
                ws_toks = desired_market_ws_tokens_impl(harv)
                self.assertIn("9201011", ws_toks)
                self.assertIn("9201022", ws_toks)
                self.assertNotIn("67075031", ws_toks)

                # Step 1: Enters Slot #1 (`920101`) via fresh REST fallback despite 19.0s stale WS book, and seeds `_pos_market_ws`!
                r1 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f)
                self.assertIsNotNone(r1["entered"], f"Expected Slot #1 entry via REST fallback, got {r1}")
                self.assertEqual(r1["entered"]["market_id"], "920101")
                self.assertEqual(r1["active_slots"], 1)
                self.assertIn("9201011", seeded_ws)

                # Step 2: Enters Slot #2 (`920102`) on cold WS shard (`$50.00 - $22.00 = $28.00 >= $25.00` slot)!
                r2 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f + 0.5)
                self.assertIsNotNone(r2["entered"], f"Expected Slot #2 entry, got {r2}")
                self.assertEqual(r2["entered"]["market_id"], "920102")
                self.assertEqual(r2["active_slots"], 2)

                # Step 3: 2/2 slots full -> blocks Candidate #3 cleanly!
                r3 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f + 1.0)
                self.assertIsNone(r3["entered"])
                self.assertEqual(r3["active_slots"], 2)

            # Explicit stale REST book (`_rest_fetched_ts = now_f - 6.0 > 3.0s`) MUST be rejected:
            stale_rest_harv = SimpleNamespace(
                dry_run=True,
                _pos_market_ws=None,
                executor=SimpleNamespace(
                    get_market_book=lambda _t: {
                        "_rest_fetched_ts": now_f - 6.0,
                        "bids": [{"price": "0.495", "size": "150"}],
                        "asks": [{"price": "0.505", "size": "150"}],
                    }
                ),
            )
            ok_st, meta_st = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                stale_rest_harv,
                cand_doc["candidates"][1],
                now_ts=now_f,
                q_shares=25,
                max_ws_age_sec=5.0,
                max_rest_age_sec=3.0,
            )
            self.assertFalse(ok_st)
            self.assertEqual(meta_st["reason"], "LP_2A_BOOK_STALE")

    def test_06_clinched_ws_book_snipe_fak_sweep_and_stage_c_bridge_sleeves(self) -> None:
        """Reason #2 & Hidden Blocker #7: Sub-cap clinched WS asks fire FAK sweeps; Stage C admits certified 2-leg bridge boxes."""
        now_ts = round(time.time(), 1)
        opp_books = {
            "8801002": {"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.004", "size": "100"}]},
        }
        harv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            enforce_gatling_sizing=True,
            enforce_seed_zero_loss_focus=False,
            active_positions={},
            pending_entry_intents={},
            _active_maker_orders={},
            _clinched_ws_watchlist={},
            _clinched_snipe_inflight=set(),
            _pos_market_ws=None,
            _last_known_collateral=263.94,
            get_reconciled_equity_usd=lambda: 263.94,
            executor=SimpleNamespace(
                dry_run=False,
                auth_mode="LIVE",
                client=object(),
                get_market_book=lambda tid: opp_books.get(str(tid)),
            ),
            _wallet_token_balance=lambda _t: (0.0, "ONCHAIN"),
        )

        # Register verified 0%-fee <=3h post-clinch watchlist item -> upgrades max_box_cost_net to `$0.998`:
        reg_ok = register_clinched_ws_watch_cand_impl(
            harv,
            {
                "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "asset": "NBA_LAL_BOS",
                "horizon": "1h",
                "p_model": 1.0,
                "deterministic_clinch_verified": True,
                "is_zero_fee": True,
                "leg_a_fee_rate": 0.0,
                "expiry_ts": now_ts + 2400.0,
                "max_box_cost_net": 0.996,
                "leg_a_token_id": "8801001",
                "leg_a_opp_token_id": "8801002",
                "leg_a_market_id": "880100",
                "condition_id": "0x" + "88" * 32,
                "umaResolutionStatus": "proposed",
            },
            now_ts=now_ts,
        )
        self.assertTrue(reg_ok)
        self.assertAlmostEqual(harv._clinched_ws_watchlist["8801001"]["max_box_cost_net"], 0.998, places=4)

        # 1. Sub-cap `$0.997` ask (`2.0` sh = `$1.994 >= $1.05` CLOB marketable min, cold `opp_tok` seeded via REST) fires instant FAK snipe!
        snipe_plan = evaluate_clinched_ws_book_snipe_impl(
            harv,
            "8801001",
            {"asks": [{"price": "0.997", "size": "2.0"}], "bids": [{"price": "0.996", "size": "30.0"}]},
            now_ts=now_ts,
        )
        self.assertIsNotNone(snipe_plan, "Expected verified $0.997 clinched ask (<= $0.998 cap, >= $1.05 notional) to fire FAK snipe!")
        self.assertAlmostEqual(snipe_plan["box_cost_net"], 0.997, places=4)
        self.assertAlmostEqual(snipe_plan["shares"], 2.0, places=2)
        self.assertAlmostEqual(snipe_plan["min_order_shares"], 1.1, places=2)

        # Missing, partial-delta-without-bids, closed (404), or malformed `opp_tok` book MUST fail closed (`None`):
        for bad_opp_bk in (
            None,
            {},
            {"bids": [], "asks": [], "is_partial_delta": True},
            {"bids": [], "asks": [], "closed": True},
        ):
            harv._clinched_ws_snipe_cd.clear()
            opp_books["8801002"] = bad_opp_bk  # type: ignore[assignment]
            self.assertIsNone(
                evaluate_clinched_ws_book_snipe_impl(
                    harv,
                    "8801001",
                    {"asks": [{"price": "0.997", "size": "2.0"}], "bids": [{"price": "0.996", "size": "30.0"}]},
                    now_ts=now_ts + 2.0,
                ),
                f"Expected fail-closed None for bad_opp_bk={bad_opp_bk}",
            )
        # Conversely, a genuine full non-partial loser snapshot `{"bids": [], "asks": []}` (`opp_b == 0.0`) succeeds:
        harv._clinched_ws_snipe_cd.clear()
        opp_books["8801002"] = {"bids": [], "asks": []}
        self.assertIsNotNone(
            evaluate_clinched_ws_book_snipe_impl(
                harv,
                "8801001",
                {"asks": [{"price": "0.997", "size": "2.0"}], "bids": [{"price": "0.996", "size": "30.0"}]},
                now_ts=now_ts + 3.0,
            )
        )
        opp_books["8801002"] = {"bids": [{"price": "0.001", "size": "50.0"}], "asks": []}

        # End-to-end `_finish_single_leg_lock` -> `execute_snipe_order` on `2.0 sh @ $0.997` (`<5`-share FAK sweep):
        with tempfile.TemporaryDirectory() as td_snipe:
            from src.polymarket_research import polymarket_live_harvester as hv_mod

            tmp_s = Path(td_snipe)
            (tmp_s / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER": {
                                "closed": 25,
                                "wins": 25,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 12.0,
                            }
                        },
                        "by_d1_asset": {},
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(hv_mod, "DATA_DIR", tmp_s),
                mock.patch.object(hv_mod, "STATE_FILE", tmp_s / "st.json"),
            ):
                hv_e2e = hv_mod.PolymarketLiveHarvester(dry_run=True)
                hv_e2e.state_file = tmp_s / "st.json"
                hv_e2e.dry_run = False
                hv_e2e.holistic_v5_live_mode = True
                hv_e2e._startup_reconciled = True
                hv_e2e._last_known_collateral = 263.94
                hv_e2e._wallet_token_balance = lambda _t: (0.0, True)
                hv_e2e.executor.dry_run = False
                hv_e2e.executor.client = object()
                hv_e2e.executor.get_market_book = lambda tid: (
                    {"asks": [{"price": "0.997", "size": "2.0"}], "bids": [{"price": "0.996", "size": "30.0"}]}
                    if str(tid) == "8801001"
                    else {"bids": [{"price": "0.001", "size": "50.0"}], "asks": []}
                )
                hv_e2e.executor.get_token_tick_size = lambda _tid, price_hint=None: 0.001
                snipe_calls: list[dict] = []

                def _capture_snipe(**kw):
                    snipe_calls.append(dict(kw))
                    return SimpleNamespace(
                        success=True,
                        size=round(kw["notional_usd"] / kw["target_price"], 4),
                        price=kw["target_price"],
                        notional_usd=kw["notional_usd"],
                        fee_usd=0.0,
                        order_id=f"OID_{kw['trade_id']}",
                        execution_status="MATCHED_PENDING_SETTLEMENT",
                        error="",
                        details={"trade_ids": ["TR_SUB5_WS"]},
                    )

                hv_e2e.executor.execute_snipe_order = _capture_snipe
                exec_out = hv_e2e.maybe_execute_graduated_d1_box(dict(snipe_plan))
                self.assertTrue(exec_out["executed"], f"Expected 2.0 sh @ $0.997 FAK snipe to execute end-to-end: {exec_out}")
                self.assertEqual(len(snipe_calls), 1)
                self.assertTrue(snipe_calls[0]["allow_partial_fak"])
                self.assertAlmostEqual(float(snipe_calls[0]["min_order_shares"]), 1.1, places=2)
                self.assertAlmostEqual(float(snipe_calls[0]["target_price"]), 0.997, places=4)
                self.assertAlmostEqual(float(snipe_calls[0]["notional_usd"]), round(2.0 * 0.997, 4), places=3)

        # Sub-$1.00 dust ask (`0.5` sh = `$0.4985 < $1.05`) is rejected cleanly so CLOB never throws HTTP 400 min-size error:
        harv._clinched_snipe_inflight.clear()
        harv._clinched_ws_snipe_cd.clear()
        self.assertIsNone(
            evaluate_clinched_ws_book_snipe_impl(
                harv,
                "8801001",
                {"asks": [{"price": "0.997", "size": "0.5"}]},
                now_ts=now_ts + 5.0,
            )
        )

        # 2. Stage C `check_strict_pure_riskless_candidate_gate` admits certified native 2-leg bridge boxes (`CLASS_A` without `rule_verified` trap)
        #    while still blocking unverified `FULL_THROTTLE_SWEEP`, directional sleeves, and `PreSplit`:
        self.assertTrue(is_strict_riskless_pre_split_blocked(self.rb_cfg))
        for valid_bridge_cand in (
            {
                "box_type": "COMPLETE_SET",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "opportunity_class": "CLASS_A",
                "candidate_source": "ALPHA124_SHADOW_BRIDGE",
                "leg_a_condition_id": "0x" + "55" * 32,
                "leg_b_condition_id": "0x" + "55" * 32,
                "leg_a_market_id": "550011",
                "leg_b_market_id": "550011",
                "leg_a_token_id": "5500111",
                "leg_b_token_id": "5500112",
            },
            {
                "box_type": "BARRIER_MONO",
                "sleeve_source": "V7_CALENDAR_MONOTONE_BOX",
                "opportunity_class": "CLASS_A",
                "candidate_source": "ALPHA124_SHADOW_BRIDGE",
                "leg_a_expiry_ts": now_ts + 86400.0,
                "leg_b_expiry_ts": now_ts + 172800.0,
                "leg_a_token_id": "6600111",
                "leg_b_token_id": "6600222",
            },
            {
                "box_type": "COMPLETE_SET",
                "sleeve_source": "C1_BINARY_COMPLETE_SET",
                "opportunity_class": "CLASS_A",
                "candidate_source": "RECORDER_MEM_BUS",
                "leg_a_condition_id": "0x" + "66" * 32,
                "leg_b_condition_id": "0x" + "66" * 32,
                "leg_a_market_id": "660099",
                "leg_b_market_id": "660099",
                "leg_a_token_id": "6600991",
                "leg_b_token_id": "6600992",
            },
        ):
            self.assertIsNone(
                check_strict_pure_riskless_candidate_gate(harv, valid_bridge_cand, self.rb_cfg),
                f"Expected certified 2-leg bridge box to pass Stage C gate: {valid_bridge_cand}",
            )

        # Unverified `full_throttle_bridge` AND `FULL_THROTTLE_SWEEP` candidates (`rule_verified=False`) MUST both be blocked:
        for ft_unverified in (
            {
                "box_type": "DOMINANCE",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "full_throttle_bridge": True,
                "opportunity_class": "CLASS_A",
                "rule_verified": False,
                "k_low": 90000.0,
                "k_high": 92000.0,
            },
            {
                "box_type": "DOMINANCE",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "candidate_source": "FULL_THROTTLE_SWEEP",
                "opportunity_class": "CLASS_A",
                "rule_verified": False,
                "k_low": 90000.0,
                "k_high": 92000.0,
            },
        ):
            self.assertIn(
                "PURE_RISKLESS_FT_RULE_UNVERIFIED",
                str(check_strict_pure_riskless_candidate_gate(harv, ft_unverified, self.rb_cfg)),
            )

        # `ZEROFEE1_C1_COMPLETE_SET` clears velocity hurdle via instant Complete-Set merge even on 30d nominal market:
        ok_zf1, _ = passes_capital_velocity_hurdle(
            box_type="COMPLETE_SET",
            sleeve_src="ZEROFEE1_C1_COMPLETE_SET",
            collat_usd=263.94,
            rem_tte_sec=30.0 * 86400.0,
            box_cost_net=0.994,
            fast_recycle_eligible=True,
            merge_wallet_ok=True,
        )
        self.assertTrue(ok_zf1)

    def test_07_zero_trust_permission_gate_and_lf_hygiene(self) -> None:
        """D-002 / D-003 / D-005 / D-007: PermissionGate == (True, []), 0 protected files touched, 0 CRLF bytes."""
        gate = PermissionGate()
        cand_cfg = copy.deepcopy(self.live_cfg)
        base_cfg = copy.deepcopy(cand_cfg)
        base_cfg["sizing_tiers"]["max_total_slots"] = 18
        rb_b = base_cfg["riskless_boxes"]
        rb_b["bond1_free_cash_pct_scale"] = 0.90
        rb_b["bond1_slow_carry_pool_pct"] = 0.85
        rb_b["sll_maker_max_concurrent_slots"] = 14
        rb_b["mkr_lock1_max_concurrent_slots"] = 3
        rb_b["max_concurrent_riskless_boxes"] = 16
        rb_b["max_concurrent_boxes_per_event"] = 3
        rb_b["v8_lp_2a_max_concurrent_slots"] = 1
        rb_b["scale_scarcity_topup_enabled"] = True
        for new_k in (
            "max_concurrent_intents_per_event",
            "v8_lp_2a_rest_book_max_age_sec",
            "sll_zero_ask_max_clip_usd",
            "sll_active_ask_max_topup_usd",
            "gatling_scale_fast_gun_reserve_max_usd",
            "gatling_scale_fast_gun_reserve_nav_pct",
            "sll_preserve_fifo_rank1_on_zero_ask",
            "bond1_fast_clinch_max_lockup_sec",
            "ws_clinch_fak_min_notional_usd",
            "ws_clinch_fak_min_shares",
        ):
            rb_b.pop(new_k, None)

        self.assertEqual(gate.inspect_config_envelope(base_cfg, cand_cfg), (True, []))

        synth_diff = "\n".join(
            "+" + ln
            for rel in OWNED_V9_FILES
            for ln in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
            if "PermissionGate" not in ln
        )
        self.assertEqual(
            gate.inspect_candidate_diff(list(OWNED_V9_FILES), synth_diff, baseline_cfg=base_cfg, candidate_cfg=cand_cfg),
            (True, []),
        )

        # Safety firewall keys remain strictly enforced:
        self.assertIs(cand_cfg["directional"]["riskless_only_mode"], True)
        self.assertIs(cand_cfg["riskless_boxes"]["strict_pure_riskless_mode"], True)
        self.assertIs(cand_cfg["riskless_boxes"]["strict_zero_legging_pre_split_lock"], True)
        self.assertAlmostEqual(float(cand_cfg["riskless_boxes"]["max_correlated_oracle_event_nav_pct"]), 0.15, places=6)

        # Zero CRLF bytes across all owned & updated test files:
        for rel in OWNED_V9_FILES + (
            "tests/test_v8_harvester_and_executor_qa.py",
            "tests/test_v82_bond1_scale_fanout_and_bid_cap.py",
            "tests/test_v83_riskless_machine_gun_governance.py",
            "tests/test_v66_max_profit_riskless_unlock.py",
            "tests/test_v50_alpha124_threadpool_and_bond1_stalk_fix.py",
        ):
            raw_b = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw_b, f"CRLF line endings detected in {rel}")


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
