#!/usr/bin/env python3
"""
Regression suite for PCL-038 (v13.4 /boost Profit Maximization, Rotation Deadlock,
KKT Concentration, Harvester CPU/Rejection Shedding, L2Recorder Dedup, and Full
$200 -> $5,000 NAV-Proportional Scaling Parity).
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class TestPCL038BoostKKTRotationAndNavScaling(unittest.TestCase):
    def test_01_lp2a_kkt_unchoked_below_40_slot_cap_concentrates_top_fortress(self) -> None:
        from src.polymarket_research.v8_profit_maximization_engines import allocate_concave_lp2a_portfolio

        # BASE tier ($200 NAV, max_slots=8, max_slot_usd=$25, total=$150):
        # Previously fair_share_usd choked EVERY slot to <=22sh; now KKT can allocate up to
        # floor($25 / 0.96) = 26sh on an ultra-calm high-yield Fortress (still bounded by scr_cap=$1.00!).
        pools = [
            {
                "market_id": "CYBERCAB_TOP",
                "event_id": "EV_CYB",
                "cluster_key": "CL_CYB",
                "event_rem_usd": 30.0,
                "daily_pool_usd": 45.0,
                "k_eff": 450.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.002,
            },
        ] + [
            {
                "market_id": f"LOW_{i}",
                "event_id": f"EV_L{i}",
                "cluster_key": f"CL_L{i}",
                "event_rem_usd": 30.0,
                "daily_pool_usd": 20.0,
                "k_eff": 3000.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": -0.002,
            }
            for i in range(7)
        ]
        res = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=25.0,
            max_total_usd=150.0,
            max_cluster_usd=30.0,
            max_scratch_usd=1.0,
            full_portfolio_budget_usd=150.0,
        )
        cyb_sh = res["by_market_id"]["CYBERCAB_TOP"]["shares"]
        self.assertGreaterEqual(cyb_sh, 25, f"Expected KKT to concentrate >=25sh on top Fortress, got {cyb_sh}")
        self.assertLessEqual(cyb_sh, 26)

    def test_02_config_rotation_thresholds_match_shadow_parity(self) -> None:
        cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["v8_lp_2a_dual_buy_rotation_min_mult"]), 1.5, places=4)
        self.assertAlmostEqual(float(rb["v8_lp_2a_dual_buy_rotation_min_delta_usd"]), 0.35, places=4)
        # Ornn & safety guards unchanged
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_liquidity_hard_usd"]), 2000.0)
        self.assertGreaterEqual(float(rb["v8_lp_2a_min_below_bid_3c_shares"]), 150.0)
        self.assertLessEqual(float(rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00)

    def test_03_l2_recorder_deduplicates_explicit_candidate_and_prunes_on_init(self) -> None:
        from src.polymarket_research.cross_venue_riskless_shadow import NormalizedBinaryMarket, OrderLevel
        from src.polymarket_research.honest_riskless_backtester import CompactCandidateL2Recorder

        with tempfile.TemporaryDirectory() as td:
            p_old1 = Path(td) / "candidate_l2_2026-11-01.jsonl.gz"
            p_old2 = Path(td) / "candidate_l2_2026-11-02.jsonl.gz"
            p_old3 = Path(td) / "candidate_l2_2026-11-03.jsonl.gz"
            p_old4 = Path(td) / "candidate_l2_2026-11-04.jsonl.gz"
            for p in (p_old1, p_old2, p_old3, p_old4):
                p.write_bytes(b"x" * (80 * 1024))
            rec = CompactCandidateL2Recorder(
                td,
                max_daily_bytes=64 * 1024,
                max_total_bytes=192 * 1024,
                flush_batch_frames=8,
            )
            # __init__ immediately prunes old archives down to <= max_total_bytes
            rem_bytes = sum(f.stat().st_size for f in Path(td).glob("candidate_l2_*.jsonl.*"))
            self.assertLessEqual(rem_bytes, 192 * 1024)

            bk = SimpleNamespace(
                venue="polymarket",
                market_id="M1",
                slug="M1",
                title="Test?",
                event_id="E1",
                asset="",
                category="politics",
                horizon="",
                quote_ts_ms=0,
                yes_bids=[OrderLevel(0.49, 100.0)],
                yes_asks=[OrderLevel(0.51, 100.0)],
                no_bids=[OrderLevel(0.49, 100.0)],
                no_asks=[OrderLevel(0.51, 100.0)],
                fee_rate_bps=0.0,
                taker_delay_ms=0.0,
                collateral_asset="USDC",
                close_ts=1_795_900_000.0,
            )
            em1 = rec.observe_markets([bk], candidate_keys=[("polymarket", "M1")], now_ms=1_795_800_000_000)
            em2 = rec.observe_markets([bk], candidate_keys=[("polymarket", "M1")], now_ms=1_795_800_005_000)
            self.assertEqual(em1, 1)
            self.assertEqual(em2, 0, "Identical EXPLICIT_CANDIDATE L2 book must be deduplicated!")

    def test_04_nav_scaling_d1_cap_b2_clip_and_auto_grad_rollback_watchdog(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_d1_per_market_notional_cap,
            compute_sll_and_carry_gatling_budget,
        )

        # 1. compute_d1_per_market_notional_cap: legacy <=$260 identical, scales to 15% NAV above $260
        h_small = SimpleNamespace(
            risk_config={},
            _last_known_collateral=76.79,
            active_positions={},
            max_exposure=100.0,
            _is_v5_unleashed_active=lambda: True,
        )
        self.assertAlmostEqual(compute_d1_per_market_notional_cap(h_small), 35.32, places=2)
        h_2700 = SimpleNamespace(
            risk_config={},
            _last_known_collateral=2700.0,
            active_positions={},
            max_exposure=900.0,
            _is_v5_unleashed_active=lambda: True,
        )
        self.assertAlmostEqual(compute_d1_per_market_notional_cap(h_2700), 405.0, places=2)

        # 2. B2/SP2 clip scales via NAV-proportional envelope at $2,700 (not stuck at $7.50!)
        rb = {"gatling_enabled": True, "b2_canary_clip_cap_usd": 7.50, "r1_max_nav_pct": 0.03}
        h_b2 = SimpleNamespace(
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            risk_config={},
            dry_run=False,
            enforce_gatling_sizing=True,
        )
        bud_2700 = compute_sll_and_carry_gatling_budget(
            h_b2,
            legacy_budget=250.0,
            collat_f=2700.0,
            cur_exp=0.0,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="B2_BARRIER_NO_LOCK",
            own_grad=True,
            rb_cfg=rb,
            cap_usd=250.0,
        )
        self.assertGreater(bud_2700, 40.0, f"Expected B2 clip at $2,700 NAV > $40, got {bud_2700}")
        self.assertLessEqual(bud_2700, 81.0)

        # 3. Auto-grad rollback watchdog scales at $2,700 NAV so a normal $2.00 scratch does NOT rollback Domain A!
        from scripts.auto_graduate_shadow_winners import run_auto_graduation_cycle

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            lab_dir = tdp / "lab"
            prod_dir = tdp / "prod"
            lab_dir.mkdir()
            prod_dir.mkdir()
            now_f = time.time()
            cfg_p = tdp / "cfg.json"
            raw_cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            cfg_p.write_text(json.dumps(raw_cfg), encoding="utf-8")
            (lab_dir / "arena_state.json").write_text(json.dumps({"started_ts": now_f - 1000.0, "updated_ts": now_f, "portfolios": {}}), encoding="utf-8")
            # Simulate GRADUATED Domain A at $2,700 NAV with ONE $2.00 scratch (well below $13.50 scaled severe strike!)
            (lab_dir / "auto_graduation_state.json").write_text(
                json.dumps({
                    "domains": {
                        "domain_a": {
                            "status": "GRADUATED",
                            "graduated_at_ts": now_f - 3600.0,
                            "previous_config_values": {},
                        }
                    }
                }),
                encoding="utf-8",
            )
            (prod_dir / "live_harvester_state.json").write_text(
                json.dumps({
                    "live_bankroll": 2700.0,
                    "reconciled_nav_usd": 2700.0,
                    "risk_halt": False,
                    "closed_positions": [
                        {
                            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "entry_ts": now_f - 1200.0,
                            "exit_ts": now_f - 600.0,
                            "realized_pnl_usd": -2.00,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            res_frozen = run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                apply=True,
                now_ts=now_f,
            )
            st_frozen = json.loads((lab_dir / "auto_graduation_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st_frozen["domains"]["domain_a"]["status"], "FROZEN_BY_POLICY")
            self.assertIn("SKIPPED_DOMAIN_A_FROZEN", str(res_frozen.get("actions")))

            # Restore GRADUATED state & unfreeze Domain A in temp config copy to exercise scaled rollback watchdog
            (lab_dir / "auto_graduation_state.json").write_text(
                json.dumps({
                    "domains": {
                        "domain_a": {
                            "status": "GRADUATED",
                            "graduated_at_ts": now_f - 3600.0,
                            "previous_config_values": {},
                        }
                    }
                }),
                encoding="utf-8",
            )
            raw_cfg["riskless_boxes"]["freeze_domain_a_auto_graduation"] = False
            raw_cfg["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"] = True
            cfg_p.write_text(json.dumps(raw_cfg), encoding="utf-8")
            with mock.patch("scripts.auto_graduate_shadow_winners.FREEZE_DOMAIN_A_AUTO_GRADUATION", False):
                res = run_auto_graduation_cycle(
                    lab_dir=lab_dir,
                    prod_data_dir=prod_dir,
                    strategy_config_path=cfg_p,
                    master_stop_paths=(),
                    apply=True,
                    now_ts=now_f,
                )
            st_after = json.loads((lab_dir / "auto_graduation_state.json").read_text(encoding="utf-8"))
            self.assertEqual(
                st_after["domains"]["domain_a"]["status"],
                "GRADUATED",
                f"Normal $2.00 scratch at $2,700 NAV must NOT trip false-positive Domain A rollback! res={res}",
            )

    def test_05_budget_shedder_net_cash_and_event_cap_cooldown_and_domain_b_scale(self) -> None:
        from src.polymarket_research.v7_ms_shedding_engine import BudgetCooldownShedder

        # Verify BudgetCooldownShedder sheds when passed NET unencumbered cash ($2.00 < $4.90),
        # whereas previously passing gross cash ($193.00 >= $4.90) self-evicted 100% of entries!
        sh = BudgetCooldownShedder()
        sh.record_skip("K1", "INSUFFICIENT_MAKER_BOX_BUDGET", required_usd=4.90, ttl_sec=8.0)
        self.assertEqual(sh.should_shed("K1", free_cash_usd=2.00), "INSUFFICIENT_MAKER_BOX_BUDGET")
        self.assertIsNone(sh.should_shed("K1", free_cash_usd=10.00))

        # Verify harvester code passes net free cash (not raw _last_known_collateral) and event-wide cooldown
        hv_src = (REPO_ROOT / "src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn("pending_intents_cash_reserved_usd as _picr_v7", hv_src)
        self.assertIn('{"MAX_CONCURRENT_PER_EVENT_REACHED", "MAX_EVENT_NOTIONAL_CAP_REACHED"}', hv_src)

        # Verify Domain B share sizing scales beyond hardcoded 20sh
        db_src = (REPO_ROOT / "src/polymarket_research/domain_b_rebate_maker_live.py").read_text(encoding="utf-8")
        self.assertIn("_domb_depth_cap_sh", db_src)
        self.assertNotIn("int(min(20, math.floor(per_slot_cap / unit_c)))", db_src)


if __name__ == "__main__":
    unittest.main()
