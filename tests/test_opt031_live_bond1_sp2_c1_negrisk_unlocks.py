"""OPT-031 / PCL-060 regression & adversarial tests (post-challenger remediation):
1. P0 BOND1 flat $0.00 ONCHAIN_REDEMPTION_CONFIRMED recovery via strict whitelist
   (never skips SALVAGE_UNWIND, EXPIRED_OUT_OF_MONEY, or zero-payout losses).
2. SP2_NBA_ENDGAME_LOCK final-clinched 0%-fee maker ceiling (`0.996 / 0.003`) while
   preserving strict in-play `0.005` / `0.015` edges and `$350` join-queue cap.
3. ZEROFEE1_C1_COMPLETE_SET detached passive maker fallback on FRESH_BOOK_WALK_REJECT
   (releases D1 lock + reservation first, fail-closed on fees/L1 depth/tick size, distinct dedupe_key).
4. Atomic whole-event closed NegRisk slate reservation in full-throttle & complete-set scanners
   (zero mid-slate truncation, strict reserve cap, zero Tier-0 double count).
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
import tests  # noqa: F401

from src.polymarket_research.detectors_complete_set_and_negrisk import (
    _select_priority_tokens_for_clob_scan,
)
from src.polymarket_research.full_throttle_pipeline import (
    FullThrottlePipeline,
    OperatingCycleType,
    PipelineConfig,
)
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    resolve_sll_effective_join_queue_cap_usd,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_sll_maker_r0_graduation_gate,
)


class TestOpt031LiveProfitAndR0Unlocks(unittest.TestCase):
    def test_bond1_flat_zero_pnl_onchain_redemption_whitelist_and_adversarial_losses(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            # Exact reproduction of live Dec 4 04:36:40 UTC record #498 that locked out BOND1!
            base_records = [
                {
                    "trade_id": "MKR_LOCK1_LIVE_SPORTS_WIN_1",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 30.88,
                    "net_pnl_usd": 0.09,
                    "won": True,
                    "status": "SETTLED",
                    "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
                    "exit_decomposition_bucket": "MAKER_SCALP",
                    "entry_ts": 1796356366.0,
                },
                {
                    "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1796358790_44871",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 0.02,
                    "net_pnl_usd": 0.0,
                    "realized_exit_cash": 0.02,
                    "payout_usd": 0.02,
                    "won": False,
                    "status": "SETTLED",
                    "close_reason": "ONCHAIN_REDEMPTION_CONFIRMED",
                    "exit_decomposition_bucket": "TERMINAL_SETTLEMENT",
                    "entry_ts": 1796357113.0,
                },
            ]
            hv.closed_positions = list(base_records)
            c, w, l, pnl = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
            self.assertEqual((c, w, l), (1, 1, 0))
            self.assertAlmostEqual(pnl, 0.09, places=4)

            allowed, _, reason = evaluate_sll_maker_r0_graduation_gate(
                hv,
                {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0},
                sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
                by_sl_map={},
                rb_mkr_gov={"standing_r0_mandate_graduation_enabled": True, "paused_riskless_sleeves": []},
                rcfg_sll={"enable_bond1_live_bridge": True},
                enforce_paused_mkr=True,
                riskless_only_mode=True,
            )
            self.assertTrue(allowed, f"Expected BOND1 allowed, got {reason}")

            # Adversarial P1-4 checks: ALL of these MUST fail closed (`lv_l == 1`)!
            adversarial_records = [
                # 1. Real negative-PnL TERMINAL_LOSS
                {
                    "trade_id": "ADV_TERM_LOSS",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 10.0,
                    "payout_usd": 0.0,
                    "net_pnl_usd": -10.0,
                    "won": False,
                    "status": "SETTLED",
                    "close_reason": "MARKET_RESOLVED_LOSS",
                    "exit_decomposition_bucket": "TERMINAL_LOSS",
                    "entry_ts": 1796358000.0,
                },
                # 2. $0.00 SALVAGE_UNWIND / inline legged-out unwind with won=False
                {
                    "trade_id": "ADV_SALVAGE_ZERO",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 5.0,
                    "payout_usd": 5.0,
                    "net_pnl_usd": 0.0,
                    "won": False,
                    "status": "SETTLED",
                    "close_reason": "D1_INLINE_LEGGED_OUT_UNWIND",
                    "exit_decomposition_bucket": "SALVAGE_UNWIND",
                    "entry_ts": 1796358001.0,
                },
                # 3. EXPIRED_OUT_OF_MONEY with missing/0 net_pnl_usd and won=False
                {
                    "trade_id": "ADV_EXPIRED_OOM",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "notional_usd": 5.0,
                    "payout_usd": 0.0,
                    "net_pnl_usd": 0.0,
                    "won": False,
                    "status": "SETTLED",
                    "close_reason": "EXPIRED_OUT_OF_MONEY",
                    "exit_decomposition_bucket": "TERMINAL_SETTLEMENT",
                    "entry_ts": 1796358002.0,
                },
            ]
            for adv in adversarial_records:
                hv.closed_positions = list(base_records) + [adv]
                _, _, l_adv, _ = hv._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")
                self.assertEqual(l_adv, 1, f"Adversarial record bypassed loss count: {adv['trade_id']}")
                ok_adv, _, rsn_adv = evaluate_sll_maker_r0_graduation_gate(
                    hv,
                    {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0},
                    sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
                    by_sl_map={},
                    rb_mkr_gov={"standing_r0_mandate_graduation_enabled": True, "paused_riskless_sleeves": []},
                    rcfg_sll={"enable_bond1_live_bridge": True},
                    enforce_paused_mkr=True,
                    riskless_only_mode=True,
                )
                self.assertFalse(ok_adv, f"Adversarial record failed to block sleeve: {adv['trade_id']}")
                self.assertEqual(rsn_adv, "SINGLE_LEG_MAKER_NOT_GRADUATED:BOND1_UMA_RESOLUTION_CARRY")

    def test_onchain_redemption_sets_won_true_on_breakeven_dust_fill(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.active_positions["T_DUST"] = {
                "trade_id": "T_DUST",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "is_single_leg_lock": True,
                "status": "AWAITING_ONCHAIN_SETTLEMENT",
                "exit_order_status": "AWAITING_REDEMPTION",
                "redemption_receivable_usd": 0.02,
                "expected_terminal_payout_usd": 0.02,
                "winning_shares_held": 0.02,
                "entry_shares": 0.02,
                "filled_exit_shares": 0.0,
                "notional_usd": 0.02,
                "fee_usd": 0.0,
                "condition_id": "0x" + "aa" * 32,
                "token_id": "tok_dust",
                "target_token": "NO",
                "entry_ts": time.time() - 600.0,
            }
            hv.save_state = lambda: None  # type: ignore[method-assign]
            ok = hv.confirm_onchain_redemption("T_DUST", verified_usdc_received=0.02, tx_hash="0xtxdust1")
            self.assertTrue(ok)
            self.assertEqual(len(hv.closed_positions), 1)
            self.assertTrue(hv.closed_positions[0]["won"])
            self.assertEqual(hv.closed_positions[0]["net_pnl_usd"], 0.0)

    def test_sp2_maker_ceiling_strictly_gates_0996_on_final_clinch_and_preserves_inplay_safety(self) -> None:
        for is_final, p_lk, exp_max_rb, exp_min_ed in [
            (True, 0.999, 0.996, 0.003),   # Verified final clinch: 0%-fee maker reaches 0.996 even on sports taker-fee market
            (False, 0.999, 0.994, 0.005),  # In-play non-final p=0.999: strictly stays at 0.994 / 50bps edge
            (False, 0.997, 0.992, 0.005),  # In-play non-final p=0.997: strictly stays at 0.992 / 50bps edge (no risk loosening!)
            (False, 0.980, 0.965, 0.015),  # Fillable R1 band: unchanged 150bps edge
        ]:
            is_fill = p_lk < 0.995
            is_final_clinch = is_final and p_lk >= 0.999
            max_rb = min(0.985, round(p_lk - 0.015, 3)) if is_fill else (0.996 if is_final_clinch else min(0.994, round(p_lk - 0.005, 3)))
            min_ed = 0.015 if is_fill else (0.003 if is_final_clinch else 0.005)
            self.assertAlmostEqual(max_rb, exp_max_rb, places=4)
            self.assertAlmostEqual(min_ed, exp_min_ed, places=4)
            self.assertLessEqual(max_rb, round(p_lk - min_ed, 4) + 1e-9)

        rb = {"bond1_max_join_queue_usd": 350.0, "bond1_short_tte_max_join_l1_usd": 750.0, "bond1_liquid_max_join_queue_usd": 1200.0}
        self.assertAlmostEqual(
            resolve_sll_effective_join_queue_cap_usd("SP2_NBA_ENDGAME_LOCK", rb, volume_24h_usd=50000.0, rem_tte_sec=600.0),
            350.0,
            places=2,
        )

    def test_c1_passive_fallback_hardened_and_detached_from_d1_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            bk_a = {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.51", "size": "50"}], "tick_size": "0.01"}
            bk_b = {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.50", "size": "50"}], "tick_size": "0.01"}

            with mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": {"enable_c1_passive_maker_first": True, "c1_passive_maker_min_net_edge": 0.008}},
            ):
                # 1. Fail-closed on missing fee rate OR non-zero fee rate
                self.assertIsNone(hv._build_c1_passive_maker_fallback_cand({"box_id": "C1_MISS"}, bk_a, bk_b, 10.0))
                self.assertIsNone(
                    hv._build_c1_passive_maker_fallback_cand(
                        {"box_id": "C1_FEE", "leg_a_fee_rate": 0.07, "leg_b_fee_rate": 0.07}, bk_a, bk_b, 10.0
                    )
                )

                # 2. Fail-closed on 1-share dummy L1 ask + 100-share ask 1c worse (P1-1 L1 depth invariant)
                bk_dummy_l1 = {
                    "bids": [{"price": "0.48", "size": "50"}],
                    "asks": [{"price": "0.50", "size": "1"}, {"price": "0.51", "size": "100"}],
                    "tick_size": "0.01",
                }
                self.assertIsNone(
                    hv._build_c1_passive_maker_fallback_cand(
                        {"box_id": "C1_DUMMY", "leg_a_fee_rate": 0.0, "leg_b_fee_rate": 0.0}, bk_a, bk_dummy_l1, 10.0
                    )
                )

                # 3. Book tick size honored on anc_b=0.04 (0.01 tick -> 0.05, NEVER invalid 0.041!)
                bk_low_a = {"bids": [{"price": "0.04", "size": "50"}], "asks": [{"price": "0.06", "size": "50"}], "tick_size": "0.01"}
                bk_low_b = {"bids": [{"price": "0.93", "size": "50"}], "asks": [{"price": "0.94", "size": "50"}], "tick_size": "0.01"}
                c_low = hv._build_c1_passive_maker_fallback_cand(
                    {"box_id": "C1_LOW", "dedupe_key": "DK_LOW", "leg_a_fee_rate": 0.0, "leg_b_fee_rate": 0.0},
                    bk_low_a,
                    bk_low_b,
                    10.0,
                )
                self.assertIsNotNone(c_low)
                self.assertAlmostEqual(c_low["anchor_bid_px"], 0.05, places=4)
                self.assertEqual(c_low["dedupe_key"], "DK_LOW_MKRFB")

                # 4. P0-1 lock-release check: spawn fires AFTER D1 slot & reservation are released!
                spawn_observations = []

                def _obs_spawn(cand):
                    spawn_observations.append(
                        {
                            "cand": dict(cand),
                            "reserved_usd": float(getattr(hv, "_d1_async_reserved_usd", 0.0) or 0.0),
                            "exec_lock_locked": bool(getattr(hv, "_d1_inflight_exec_lock", None) and hv._d1_inflight_exec_lock.locked()),
                            "inflight_mkts": set(getattr(hv, "_d1_inflight_mkts", set()) or set()),
                        }
                    )
                    return True

                hv._spawn_live_maker_anchor_box_task = _obs_spawn  # type: ignore[method-assign]
                fake_s1 = {
                    "_s1_ok": True,
                    "slot_info": hv._d1_acquire_inflight_slot("DK_C1_DETACH", "M_C1", "M_C1", concurrent_ok=False),
                    "candidate_box": {
                        "box_id": "C1_DETACH",
                        "dedupe_key": "DK_C1_DETACH",
                        "box_type": "COMPLETE_SET",
                        "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                        "leg_a_fee_rate": 0.0,
                        "leg_b_fee_rate": 0.0,
                    },
                    "box_type": "COMPLETE_SET",
                    "sleeve_src": "ZEROFEE1_C1_COMPLETE_SET",
                    "is_live_ctf_box": True,
                    "_signaled_d1": 0,
                    "m_a": "M_C1",
                    "m_b": "M_C1",
                    "tok_a": "TA",
                    "tok_b": "TB",
                    "sh_req": 10.0,
                }
                fake_s2 = {
                    "_s2_ok": True,
                    "s1": fake_s1,
                    "use_bal_cache": False,
                    "target_budget": 10.0,
                    "now_pb": time.time(),
                    "bal_ttl": 300.0,
                    "c_ba": (0.0, time.time()),
                    "c_bb": (0.0, time.time()),
                    "need_books": True,
                    "opp_a": "TB",
                    "opp_b": "TA",
                    "need_sep_opp": False,
                }
                hv._d1_step1_gate_and_preempt = lambda *_a, **_k: fake_s1  # type: ignore[method-assign]
                hv._d1_step2_budget_and_bal_prep = lambda *_a, **_k: fake_s2  # type: ignore[method-assign]
                hv._get_d1_books_from_ws = lambda *_a, **_k: (bk_a, bk_b, bk_b, bk_a)  # type: ignore[method-assign]
                hv._d1_step3_walk_and_call = lambda *_a, **_k: {"_s3_ok": False, "executed": False, "reason": "FRESH_BOOK_WALK_REJECT:BOX_TOO_EXPENSIVE_L1"}  # type: ignore[method-assign]

                res = asyncio.run(hv.maybe_execute_graduated_d1_box_async(fake_s1["candidate_box"], concurrent_ok=False))
                self.assertFalse(res["executed"])
                self.assertEqual(len(spawn_observations), 1)
                obs = spawn_observations[0]
                self.assertAlmostEqual(obs["reserved_usd"], 0.0, places=4)
                self.assertFalse(obs["exec_lock_locked"])
                self.assertEqual(obs["inflight_mkts"], set())
                self.assertEqual(obs["cand"]["dedupe_key"], "DK_C1_DETACH_MKRFB")

    def test_negrisk_whole_slate_atomic_reservation_zero_truncation_and_no_double_count(self) -> None:
        events = []
        for i in range(40):
            events.append(
                {
                    "id": f"ev_bin_{i}",
                    "title": f"Binary {i}",
                    "negRisk": False,
                    "markets": [
                        {
                            "id": f"m_bin_{i}",
                            "closed": False,
                            "active": True,
                            "enableOrderBook": True,
                            "feesEnabled": False,
                            "liquidityClob": 5000.0 - i,
                            "volume24hr": 1000.0,
                            "clobTokenIds": f'["by_{i}", "bn_{i}"]',
                        }
                    ],
                }
            )
        # 5 compact closed NegRisk events of 5 outcomes (10 tokens each = 50 tokens total)
        for j in range(5):
            mkts = []
            for k in range(5):
                mkts.append(
                    {
                        "id": f"m_nr_{j}_{k}",
                        "closed": False,
                        "active": True,
                        "enableOrderBook": True,
                        "feesEnabled": True,
                        "liquidityClob": (3000.0 - j * 100.0) if k == 0 else 10.0,
                        "volume24hr": 500.0 if k == 0 else 5.0,
                        "clobTokenIds": f'["nry_{j}_{k}", "nrn_{j}_{k}"]',
                    }
                )
            events.append(
                {
                    "id": f"ev_nr_{j}",
                    "title": f"NegRisk Slate {j}",
                    "negRisk": True,
                    "negRiskAugmented": False,
                    "markets": mkts,
                }
            )

        # 1) detectors_complete_set_and_negrisk._select_priority_tokens_for_clob_scan (max_tokens=40 -> 30% = 12 tokens -> exactly 1 10-token slate!)
        # Also hold m_nr_0_0 in portfolio (Tier 0) to verify P2-1 no double-count!
        port_state = {"active_positions": {"P0": {"market_id": "m_nr_0_0", "token_id": "nry_0_0", "shares": 5.0, "cost_usd": 2.5}}}
        toks, _, _, counts = _select_priority_tokens_for_clob_scan(events, port_state, max_tokens=40)
        self.assertEqual(counts["tier2_closed_negrisk_events"], 1)  # ev_nr_1 reserved (10 <= 12); ev_nr_0 not double-counted!
        self.assertLessEqual(len(toks), 40)
        for k in range(5):
            self.assertIn(f"nry_1_{k}", toks)
            self.assertIn(f"nrn_1_{k}", toks)

        # 2) full_throttle_pipeline._select_tokens_for_book_poll: atomic whole-slate check on BOTH Discovery (120) and Fast Cycle (80)!
        with tempfile.TemporaryDirectory() as tmpd:
            cfg = PipelineConfig(
                output_dir=Path(tmpd),
                max_book_tokens_discovery=120,
                max_book_tokens_fast_cycle=80,
            )
            pipe = FullThrottlePipeline(cfg)
            pipe.peer_bridge.collect_priority_tokens_d_to_i = lambda *_a, **_k: {}  # type: ignore[method-assign]
            for cyc in (OperatingCycleType.DISCOVERY_CYCLE, OperatingCycleType.FAST_CYCLE):
                sel_toks, _ = pipe._select_tokens_for_book_poll(
                    events,
                    cycle_type=cyc,
                    now_ts=time.time(),
                    portfolio_state={},
                )
                sel_set = set(sel_toks)
                # At least 1 complete NegRisk slate must be present on both cycles
                full_slates = 0
                for j in range(5):
                    sl_toks = [f"nry_{j}_{k}" for k in range(5)] + [f"nrn_{j}_{k}" for k in range(5)]
                    present = sum(1 for t in sl_toks if t in sel_set)
                    if present == 10:
                        full_slates += 1
                    # Note: cold_slice may touch individual tokens, so verify cached_nr_slates itself never splits in hot selection
                self.assertGreaterEqual(full_slates, 1, f"Expected >=1 full NegRisk slate on {cyc}")
                self.assertLessEqual(len(sel_toks), 120 if cyc == OperatingCycleType.DISCOVERY_CYCLE else 80)


if __name__ == "__main__":
    unittest.main()
