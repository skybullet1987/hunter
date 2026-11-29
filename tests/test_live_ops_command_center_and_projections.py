import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

import scripts.dominus_command_center as dcc
import scripts.generate_full_throttle_dashboard as ft_dash
import scripts.polymarket_daily_projections as pdp
import scripts.run_dominus_full_throttle as run_ft


class TestLiveOpsSystemdAndFullThrottle(unittest.TestCase):
    def test_01_swapless_systemd_units_hardened_and_lf(self) -> None:
        xv_unit = REPO_ROOT / "systemd" / "polymarket-cross-venue-shadow.service"
        exp_unit = REPO_ROOT / "systemd" / "polymarket-exp316-shadow.service"
        for unit in (xv_unit, exp_unit):
            raw_bytes = unit.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes, f"{unit.name} must use strict LF endings")
            txt = raw_bytes.decode("utf-8")
            self.assertIn("MemorySwapMax=0", txt)
            self.assertIn("PYTHONDONTWRITEBYTECODE=1", txt)
            self.assertIn("MALLOC_ARENA_MAX=2", txt)
            self.assertIn("OOMScoreAdjust=", txt)
            self.assertIn("MemoryHigh=", txt)
            self.assertIn("MemoryMax=", txt)

    def test_02_resolve_live_portfolio_state_and_dashboard_dynamic_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            st_path = tmp / "live_harvester_state.json"
            st_path.write_text(
                json.dumps(
                    {
                        "live_bankroll": 263.701234,
                        "total_account_equity": 263.701234,
                        "active_positions": {},
                        "closed_positions": [
                            {
                                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                                "shares": 25.0,
                                "notional_usd": 24.5,
                                "net_pnl_usd": 0.50,
                                "fees_paid_usd": 0.0,
                            },
                            {
                                "strategy_id": "V8_FLASH_SPLIT_OVERROUND",
                                "shares": 10.0,
                                "notional_usd": 9.8,
                                "net_pnl_usd": -0.40,
                                "fees_paid_usd": 0.0,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            p_state, eff_nav = run_ft.resolve_live_portfolio_state(st_path)
            self.assertIsNotNone(p_state)
            self.assertAlmostEqual(eff_nav, 263.701234, places=5)
            self.assertEqual(p_state["frozen_disputed_kmia_positions_count"], 0)
            self.assertEqual(p_state["frozen_disputed_kmia_cost_basis_usd"], 0.0)

            dash_json = tmp / "dashboard_latest.json"
            dash_md = tmp / "FULL_THROTTLE_DASHBOARD.md"
            stale_payload = {
                "schema_version": "6.0.0",
                "generated_at_utc": "2026-11-15T12:00:00Z",
                "execution_mode": "MODE_2_SHADOW",
                "jurisdiction_gate": "CA-ON",
                "mode_3_live_hard_locked": True,
                "campaign_summary": {
                    "total_cycles_executed": 3,
                    "cycle_types_executed": ["DISCOVERY_CYCLE", "FAST_CYCLE"],
                    "campaign_wall_time_sec": 8.0,
                    "peak_rss_mib": 145.0,
                    "swapless_180mib_budget_ok": True,
                },
                "section_1_universe_coverage": {
                    "d001_frozen_kmia_holdings_quarantined": 4,
                    "recyclable_holdings_count": 0,
                },
                "section_2_opportunity_metrics": {},
                "section_2b_persistence_and_forward_validation": {},
                "section_2c_dormant_opportunity_store": {},
                "section_2d_hedged_maker_shadow_quoter": {},
                "section_2e_harvester_candidate_bridge": {},
                "section_3b_portfolio_allocation_live_pusd": {"reference_liquid_pusd_budget": 48.695132},
                "section_3_segregated_economics": {
                    "column_1_paper_theoretical": {"proven_class_a_b_paper_usd": 1.25},
                    "column_2_realistic_forward_shadow": {
                        "estimated_capital_efficiency_bps_per_hr_non_guaranteed": 5.5,
                        "estimated_daily_yield_on_48_70_usd_non_guaranteed": 0.64,
                    },
                    "column_3_verified_live_wallet_cash": {
                        "liquid_pusd_cash_usd": 48.695132,
                        "worst_case_guaranteed_floor_nav_usd": 48.695132,
                        "mark_to_bid_liquidation_nav_usd": 48.834132,
                        "persisted_harvester_book_equity_usd": 99.205132,
                        "frozen_disputed_kmia_positions_count": 4,
                        "frozen_disputed_kmia_cost_basis_usd": 50.51,
                        "cumulative_pure_riskless_live_wins": 79,
                        "cumulative_pure_riskless_live_losses": 0,
                        "cumulative_pure_riskless_live_net_pnl_usd": 18.24611,
                        "cumulative_pure_riskless_fees_usd": 0.5825,
                    },
                    "vm_infrastructure_hurdle_comparison": {
                        "vm_monthly_cost_usd": 24.67,
                        "required_portfolio_bps_per_hr_at_48_70_cash": 7.0364,
                    },
                },
            }
            dash_json.write_text(json.dumps(stale_payload), encoding="utf-8")
            refreshed = run_ft._refresh_dashboard_wallet_telemetry(dash_json, p_state, eff_nav)
            self.assertIsNotNone(refreshed)
            ft_dash.generate_dashboard_files(dashboard_json_path=dash_json, markdown_out_path=dash_md)
            md_txt = dash_md.read_text(encoding="utf-8")
            self.assertIn("$263.70", md_txt)
            self.assertIn("0 disputed positions remaining", md_txt)
            self.assertIn("1W / 0L", md_txt)
            self.assertNotIn("4 disputed Nov 7 `KMIA` positions", md_txt)
            self.assertNotIn("$48.70", md_txt)
            self.assertNotIn("$99.21", md_txt)
            self.assertNotIn("79W / 0L", md_txt)

    def test_02b_real_kraken_state_nav_kmia_fees_and_flat_merges(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            st_path = tmp / "live_harvester_state.json"
            st_path.write_text(
                json.dumps(
                    {
                        "live_bankroll": 207.639598,
                        "total_account_equity": 263.695298,
                        "active_positions": {
                            "p1": {
                                "market_id": "6862317",
                                "question": "AS Violaines to score first vs US Vermelles?",
                                "remaining_cost_basis": 30.0000,
                            },
                            "p2": {
                                "market_id": "2054227",
                                "question": "Zenit vs Trabzonspor O/U 3.5",
                                "remaining_cost_basis": 26.0557,
                            },
                        },
                        "closed_positions": [
                            {
                                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                                "shares": 10.0,
                                "notional_usd": 9.80,
                                "net_pnl_usd": 0.20,
                                "fee_usd": 0.05,
                            },
                            {
                                "strategy_id": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "shares": 10.0,
                                "notional_usd": 9.90,
                                "net_pnl_usd": 0.0,
                                "fee_usd": 0.01,
                            },
                            {
                                "sleeve": "W_PRUNE1_DEAD_NO_BOND",
                                "market_id": "6707502",
                                "title": None,
                                "umaResolutionStatus": "resolved",
                                "shares": 35.0,
                                "net_pnl_usd": -33.50,
                            },
                            {
                                "sleeve": "W_PRUNE1_DEAD_NO_BOND",
                                "market_id": "6707503",
                                "title": None,
                                "umaResolutionStatus": "resolved",
                                "shares": 17.0,
                                "net_pnl_usd": -17.08,
                            },
                            {
                                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                                "shares": 0.0,
                                "net_pnl_usd": -1.25,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            p_state, eff_nav = run_ft.resolve_live_portfolio_state(st_path)
            self.assertIsNotNone(p_state)
            self.assertAlmostEqual(p_state["liquid_pusd_cash_usd"], 207.639598, places=5)
            self.assertAlmostEqual(eff_nav, 263.695298, places=5)
            self.assertAlmostEqual(p_state["worst_case_guaranteed_floor_nav_usd"], 263.695298, places=5)
            self.assertEqual(p_state["frozen_disputed_kmia_positions_count"], 0)
            self.assertEqual(p_state["frozen_disputed_kmia_cost_basis_usd"], 0.0)

            dash_json = tmp / "dashboard_latest.json"
            dash_json.write_text(
                json.dumps(
                    {
                        "schema_version": "6.0.0",
                        "generated_at_utc": "2026-11-15T12:00:00Z",
                        "section_1_universe_coverage": {},
                        "section_3_segregated_economics": {
                            "column_2_realistic_forward_shadow": {"estimated_capital_efficiency_bps_per_hr_non_guaranteed": 10.0},
                            "column_3_verified_live_wallet_cash": {},
                            "vm_infrastructure_hurdle_comparison": {"vm_monthly_cost_usd": 24.67},
                        },
                    }
                ),
                encoding="utf-8",
            )
            refreshed = run_ft._refresh_dashboard_wallet_telemetry(dash_json, p_state, eff_nav)
            self.assertIsNotNone(refreshed)
            c3 = refreshed["section_3_segregated_economics"]["column_3_verified_live_wallet_cash"]
            self.assertAlmostEqual(c3["liquid_pusd_cash_usd"], 207.639598, places=5)
            self.assertAlmostEqual(c3["worst_case_guaranteed_floor_nav_usd"], 263.695298, places=5)
            self.assertEqual(c3["cumulative_pure_riskless_live_wins"], 1)
            self.assertEqual(c3["cumulative_pure_riskless_live_losses"], 0)
            self.assertAlmostEqual(c3["cumulative_pure_riskless_live_net_pnl_usd"], 0.20, places=4)
            self.assertAlmostEqual(c3["cumulative_pure_riskless_fees_usd"], 0.06, places=4)


class TestLiveOpsDailyProjections(unittest.TestCase):
    def test_03_runrate_excludes_v8_flash_zero_fill_and_kmia_disputed(self) -> None:
        now_ts = datetime.now(timezone.utc).timestamp()
        closed = [
            {
                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                "shares": 10.0,
                "notional_usd": 9.80,
                "net_pnl_usd": 0.20,
                "fee_usd": 0.0,
                "settled_at_utc": now_ts - 3600.0,
            },
            {
                "strategy_id": "V8_FLASH_SPLIT_OVERROUND",
                "shares": 10.0,
                "notional_usd": 9.50,
                "net_pnl_usd": -0.40,
                "fee_usd": 0.0,
                "settled_at_utc": now_ts - 1800.0,
            },
            {
                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                "shares": 0.0,
                "notional_usd": 0.0,
                "net_pnl_usd": -1.25,
                "settled_at_utc": now_ts - 900.0,
            },
            {
                "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "6707503",
                "question": "Highest temp in Miami KMIA Nov 7 disputed",
                "uma_disputed": True,
                "shares": 35.0,
                "notional_usd": 33.50,
                "net_pnl_usd": -33.50,
                "settled_at_utc": now_ts - 7200.0,
            },
        ]
        rr = pdp.compute_empirical_realized_runrate({"closed_positions": closed}, 263.70, now_ts=now_ts)
        self.assertEqual(rr["excluded_non_recurring_records"], 3)
        self.assertEqual(rr["window_24h"]["closed_records"], 1)
        self.assertEqual(rr["window_24h"]["filled_wins"], 1)
        self.assertEqual(rr["window_24h"]["filled_losses"], 0)
        self.assertAlmostEqual(rr["window_24h"]["realized_pnl_usd"], 0.20, places=4)

    def test_04_projections_gate_disabled_sleeves_and_emit_v81_scenarios(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            strat_p = tmp / "polymarket_strategy_and_risk.json"
            risk_p = tmp / "polymarket_risk_config.json"
            a124_p = tmp / "alpha124_shadow_state.json"
            exp_p = tmp / "exp316_shadow_state.json"
            sol_p = tmp / "state_shadow_sol_v392.json"
            xrp_p = tmp / "state_shadow_xrp_v392.json"
            p34_p = tmp / "shadow_phase3_4_tracker.jsonl"
            univ_p = tmp / "coverage_snapshot.json"
            ft_p = tmp / "dashboard_latest.json"

            strat_p.write_text(
                json.dumps(
                    {
                        "directional": {"riskless_only_mode": True},
                        "riskless_boxes": {
                            "strict_pure_riskless_mode": True,
                            "enable_single_leg_maker_bond1": True,
                            "enable_wprune1_weather_maker_live": False,
                            "enable_s2_twap_lock_live": False,
                            "enable_reward_locked_carry_live_bridge": False,
                            "enable_v8_ws_flash_split_overround": False,
                            "enable_v8_lp_2a_cover_floor_complete_set": True,
                            "enable_v8_lp_2b_post_clinch_tail_lock": True,
                            "enable_live_synth_split_router": True,
                            "paused_riskless_sleeves": [
                                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                                "S2_EXACT_TWAP_LOCK",
                                "MKR_REWARD_LOCKED_CARRY",
                            ],
                        },
                    }
                ),
                encoding="utf-8",
            )
            risk_p.write_text(json.dumps({"scale_up_equity_threshold": 110.0}), encoding="utf-8")
            a124_p.write_text(
                json.dumps(
                    {
                        "started_at": "2026-11-01T00:00:00Z",
                        "by_sleeve": {
                            "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "wins": 12, "losses": 0, "open": 1, "realized_pnl_t1000_usd": 45.0},
                            "ZEROFEE1_C1_COMPLETE_SET": {"closed": 10, "wins": 9, "losses": 1, "open": 0, "realized_pnl_t1000_usd": 12.0},
                            "LP_2A_COVER_FLOOR_COMPLETE_SET": {"closed": 9, "wins": 9, "losses": 0, "open": 1, "realized_pnl_t1000_usd": 20.0},
                        },
                    }
                ),
                encoding="utf-8",
            )
            for p in (exp_p, sol_p, xrp_p, univ_p, ft_p):
                p.write_text("{}", encoding="utf-8")
            p34_p.write_text("", encoding="utf-8")

            orig = {
                "STRATEGY_RISK_CONFIG_FILE": pdp.STRATEGY_RISK_CONFIG_FILE,
                "RISK_CONFIG_FILE": pdp.RISK_CONFIG_FILE,
                "ALPHA124_STATE_FILE": pdp.ALPHA124_STATE_FILE,
                "EXP316_STATE_FILE": pdp.EXP316_STATE_FILE,
                "SOL_SHADOW_FILE": pdp.SOL_SHADOW_FILE,
                "XRP_SHADOW_FILE": pdp.XRP_SHADOW_FILE,
                "PHASE34_TRACKER_FILE": pdp.PHASE34_TRACKER_FILE,
                "UNIVERSE_COVERAGE_FILE": pdp.UNIVERSE_COVERAGE_FILE,
                "FULL_THROTTLE_DASHBOARD_FILE": pdp.FULL_THROTTLE_DASHBOARD_FILE,
            }
            try:
                pdp.STRATEGY_RISK_CONFIG_FILE = strat_p
                pdp.RISK_CONFIG_FILE = risk_p
                pdp.ALPHA124_STATE_FILE = a124_p
                pdp.EXP316_STATE_FILE = exp_p
                pdp.SOL_SHADOW_FILE = sol_p
                pdp.XRP_SHADOW_FILE = xrp_p
                pdp.PHASE34_TRACKER_FILE = p34_p
                pdp.UNIVERSE_COVERAGE_FILE = univ_p
                pdp.FULL_THROTTLE_DASHBOARD_FILE = ft_p
                proj = pdp.build_live_projections(
                    days=14,
                    live_state_override={"live_bankroll": 263.70, "total_account_equity": 263.70, "active_positions": {}, "closed_positions": []},
                )
            finally:
                for k, v in orig.items():
                    setattr(pdp, k, v)

            self.assertEqual(proj["model_version"], "v5.2_full_throttle_riskless_velocity")
            self.assertEqual(proj["projection_engine_version"], "v8.1_full_throttle_riskless_velocity")
            self.assertFalse(proj["v8_live_engines"]["w_prune1_weather_maker_enabled"])
            self.assertFalse(proj["v8_live_engines"]["s2_twap_lock_enabled"])
            self.assertTrue(proj["v8_live_engines"]["lp_2a_cover_floor_complete_set_enabled"])
            self.assertTrue(proj["v8_live_engines"]["lp_2b_post_clinch_tail_lock_enabled"])
            grad_names = {g["sleeve"] for g in proj["sleeve_graduation_live_tracker"]}
            self.assertNotIn("W_PRUNE1_DEAD_NO_BOND", grad_names)
            self.assertNotIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", grad_names)
            self.assertNotIn("ZEROFEE1_C1_COMPLETE_SET", grad_names)  # disqualified by 1 loss under strict firewall
            self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", grad_names)
            cur_scen = proj["current_reconciled_floor_scenarios_usd"]
            self.assertFalse(cur_scen["disputed_haircut_active"])
            self.assertEqual(cur_scen["disputed_haircut_usd"], 0.0)
            self.assertEqual(cur_scen["base_reconciled_liquid_cash_usd"]["starting_liquid_cash_usd"], 263.70)


class TestLiveOpsCommandCenterAuditFixes(unittest.TestCase):
    def test_05_command_center_syntax_dom_js_and_negative_cli_sign(self) -> None:
        ast.parse(dcc.REMOTE_PROBE_PY)
        scripts = re.findall(r"<script>(.*?)</script>", dcc.HTML_PAGE, flags=re.DOTALL)
        self.assertEqual(len(scripts), 1)
        js_src = scripts[0]
        self.assertIn("_RTDS_TWAP_INT", js_src)
        self.assertNotIn(".replace('_RTDS_EXACT_TWAP_INTEGRATOR', '_EXACT_TWAP_LOCK')", js_src)
        self.assertIn("ab.dataset.structSig", js_src)
        self.assertIn("live-rem-clk", js_src)
        self.assertIn("live-age-clk", js_src)
        self.assertIn("Alpha-124 Live Catalog", js_src)
        self.assertIn("certified_live_hours", js_src)
        self.assertIn("allVenues", js_src)
        self.assertIn("hasFlMod", js_src)
        self.assertIn("hasXvMod", js_src)
        self.assertIn("30.0", js_src)
        self.assertNotIn("263.86", js_src)

        node_bin = shutil.which("node")
        if node_bin:
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                tf.write(js_src)
                tf_path = tf.name
            try:
                proc = subprocess.run([node_bin, "--check", tf_path], capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, 0, f"node --check failed: {proc.stderr}")
            finally:
                try:
                    os.unlink(tf_path)
                except OSError:
                    pass

        cli_txt = dcc.format_cli_summary(
            {
                "fetched_at_et": "2026-11-15 12:00:00 EST",
                "daily_projections": {
                    "available": True,
                    "model_version": "v5.2_full_throttle_riskless_velocity",
                    "projection_engine_version": "v8.1_full_throttle_riskless_velocity",
                    "horizons": {},
                    "milestones": {},
                },
                "stage_b_attribution": {
                    "north_star_kpis": {
                        "kpi_1_net_economic_pnl_usd": -2.50,
                        "kpi_1_wallet_gain_before_ops_usd": -0.75,
                        "kpi_1_prorated_ops_cost_usd": 1.75,
                        "kpi_2_net_pnl_per_1000_usd": -3.00,
                        "kpi_3_bps_per_capital_hour": -150.1,
                        "kpi_3_occupied_capital_hours": 13.3,
                    }
                },
            }
        )
        self.assertIn("v8.1_full_throttle_riskless_velocity", cli_txt)
        self.assertIn("Net/$1k=-3.00 USD", cli_txt)
        self.assertIn("CapHr=-150.1 bps/hr", cli_txt)
        self.assertNotIn("+-3.00", cli_txt)
        self.assertNotIn("+-150.1", cli_txt)

    def test_06_probe_fixes_gamma_titles_direction_toggles_mirror_dormant_bridge_and_stage_g(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for rel in (
                "config",
                "data/polymarket",
                "data/alpha124",
                "data/full_throttle/pipeline",
                "data/cross_venue_shadow",
            ):
                (tmp / rel).mkdir(parents=True, exist_ok=True)

            _cfg06 = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            _cfg06.setdefault("riskless_boxes", {})["enable_v8_ws_flash_split_overround"] = False
            _cfg06["riskless_boxes"]["enable_wprune1_weather_maker_live"] = False
            (tmp / "config/polymarket_strategy_and_risk.json").write_text(
                json.dumps(_cfg06, indent=2),
                encoding="utf-8",
            )
            now_ts = time.time()
            # 1) Harvester state: direction='NO', V8_FLASH loss, BONDS + FT rejection isolation, closed W_PRUNE1/ZEROFEE1 grad check
            lh_doc = {
                "live_bankroll": 263.70,
                "total_account_equity": 263.70,
                "active_positions": {},
                "pending_entry_intents": {
                    "intent_no": {
                        "entry_order_id": "0xorderno123",
                        "token_id": "tok_no_1",
                        "market_id": "688001",
                        "asset": "FT_K",
                        "direction": "NO",
                        "side": "BUY",
                        "price": 0.98,
                        "shares": 10.0,
                        "notional_usd": 9.80,
                        "question": "Will X happen before Dec 31?",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "ts": now_ts,
                    }
                },
                "closed_positions": [
                    {
                        "trade_id": "t_v8_quarantined",
                        "sleeve": "V8_FLASH_SPLIT_OVERROUND",
                        "market_id": "9001",
                        "notional_usd": 10.0,
                        "net_pnl_usd": -0.40,
                        "won": False,
                        "entry_ts": now_ts - 100,
                        "exit_ts": now_ts - 50,
                        "exit_time_utc": "2026-11-15T12:00:00Z",
                    },
                    *[
                        {
                            "trade_id": f"t_zf_{i}",
                            "sleeve": "ZEROFEE1_C1_COMPLETE_SET",
                            "market_id": f"91{i}",
                            "notional_usd": 10.0,
                            "net_pnl_usd": 0.15,
                            "won": True,
                            "entry_ts": 1794695100.0 + i,
                            "exit_ts": 1794695150.0 + i,
                            "exit_time_utc": "2026-11-15T12:05:00Z",
                        }
                        for i in range(8)
                    ],
                ],
                "ft_live_funnel": {
                    "candidates_received_total": 300,
                    "ft_received": 5,
                    "ft_executed": 1,
                    "ft_rejected": 2,
                    "by_sleeve": {
                        "BOND1_UMA_RESOLUTION_CARRY": {
                            "received": 100,
                            "executed": 20,
                            "rejected": 14,
                            "ft_bridge": 2,
                            "ft_rejected": 1,
                        },
                        "FT_BRIDGE_D1": {"received": 3, "executed": 1, "rejected": 1},
                    },
                },
            }
            (tmp / "data/polymarket/live_harvester_state.json").write_text(json.dumps(lh_doc), encoding="utf-8")

            # 2) Mirror newer than primary must NOT overwrite primary catalog_counts or open_positions
            p_a124 = tmp / "data/alpha124/alpha124_shadow_state.json"
            m_a124 = tmp / "data/polymarket/alpha124_shadow_state.json"
            p_a124.write_text(
                json.dumps(
                    {
                        "cycle_count": 42,
                        "catalog_counts": {"zerofee_binaries": 3333, "uma_proposed": 99},
                        "open_positions": [{"id": "pos1"}],
                        "by_sleeve": {"ZEROFEE1_C1_COMPLETE_SET": {"wins": 8, "losses": 0, "closed": 8, "realized_pnl_t1000_usd": 30.0}},
                    }
                ),
                encoding="utf-8",
            )
            m_a124.write_text(
                json.dumps(
                    {
                        "cycle_count": 43,
                        "catalog_counts": {},
                        "open_positions": [],
                        "by_sleeve": {"D1_SAME_ORACLE_DOMINANCE_BOX": {"wins": 10, "losses": 0, "closed": 10, "realized_pnl_t1000_usd": 50.0}},
                    }
                ),
                encoding="utf-8",
            )
            os.utime(p_a124, (now_ts - 10, now_ts - 10))
            os.utime(m_a124, (now_ts, now_ts))

            # 3) Full-Throttle closest_near_misses crowded with 15 FAM_L3_SPEC_MM rows before real Fam F near-arb
            near_misses = [
                {
                    "candidate_id": f"FAM_L3_SPEC_MM_{i}",
                    "family_code": "L",
                    "title_summary": f"Speculative MM {i}",
                    "gap_to_breakeven_bps": 0.2,
                    "dormant_reason": "BELOW_FLOOR",
                    "times_observed": 50,
                }
                for i in range(15)
            ] + [
                {
                    "candidate_id": "FAM_F_ORACLE_ARB_1",
                    "family_code": "F",
                    "title_summary": "BTC Same-Oracle Dominance Box",
                    "gap_to_breakeven_bps": 3.5,
                    "dormant_reason": "NEAR_ARB",
                    "times_observed": 4,
                },
                {
                    "candidate_id": "FAM_A_EXACT_ZERO",
                    "family_code": "A",
                    "title_summary": "Exact Zero Breakeven Box",
                    "gap_to_breakeven_bps": 0.0,
                    "dormant_reason": "NEAR_ARB",
                    "times_observed": 7,
                },
            ]
            (tmp / "data/full_throttle/pipeline/dashboard_latest.json").write_text(
                json.dumps(
                    {
                        "section_2c_dormant_opportunity_store": {"closest_near_misses": near_misses},
                        "section_3b_portfolio_allocation_live_pusd": {
                            "total_allocated_capital_usd": 123.45,
                            "portfolio_guaranteed_l2_net_usd": 1.25,
                            "portfolio_realizable_bps_per_hr": 22.5,
                        },
                    }
                ),
                encoding="utf-8",
            )

            # 4) Stage G certification report
            (tmp / "data/cross_venue_shadow/certification_report.json").write_text(
                json.dumps(
                    {
                        "certified_live_hours": 56.95,
                        "locked_complete_baskets": 120,
                        "realized_shadow_net_pnl_usd": 14.25,
                        "venue_health": {"derive_xyz": {"status": "OK"}, "probable_markets": {"status": "EMPTY_BOOK"}},
                    }
                ),
                encoding="utf-8",
            )
            (tmp / "data/cross_venue_shadow/shadow_service_health.json").write_text(
                json.dumps({"service_healthy": True, "network_mode": "EU_DIRECT", "cycles_completed": 6989}),
                encoding="utf-8",
            )

            probe_src = dcc.REMOTE_PROBE_PY.replace(
                'root = pathlib.Path("/home/skybullet1987/quant_pipeline")',
                f"root = pathlib.Path(r'''{str(tmp)}''')",
            )
            ns = {"__builtins__": __builtins__}
            captured = []
            ns["print"] = lambda s, *a, **k: captured.append(str(s))
            old_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
            os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
            saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                exec(compile(probe_src, "<remote_probe_test>", "exec"), ns)
            finally:
                for _k in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                    if _k not in saved_src_mods:
                        sys.modules.pop(_k, None)
                sys.modules.update(saved_src_mods)
                if old_off is None:
                    os.environ.pop("DOMINUS_OFFLINE_PROBE", None)
                else:
                    os.environ["DOMINUS_OFFLINE_PROBE"] = old_off

            self.assertTrue(captured)
            payload = json.loads(captured[-1])

            # Gamma helper prepends event title cleanly for generic questions (incl. "Map 1 - ...")
            self.assertEqual(
                ns["_extract_gamma_question_title"](
                    {
                        "question": "Exact Score: Any Other Score?",
                        "events": [{"title": "Alcaraz vs Sinner"}],
                    }
                ),
                "Alcaraz vs Sinner — Exact Score: Any Other Score?",
            )
            self.assertEqual(
                ns["_extract_gamma_question_title"](
                    {
                        "question": "Map 1 - First Blood (Overtime Included)",
                        "events": [{"title": "Natus Vincere vs FaZe"}],
                    }
                ),
                "Natus Vincere vs FaZe — Map 1 - First Blood (Overtime Included)",
            )

            pm = payload["polymarket_live"]
            self.assertEqual(pm["pure_riskless_losses"], 0)
            self.assertEqual(pm["pure_riskless_wins"], 8)
            self.assertEqual(pm["resting_orders"][0]["outcome"], "NO")
            self.assertEqual(pm["resting_orders"][0]["title"], "Will X happen before Dec 31?")

            by_slv = {r["sleeve"]: r for r in pm["live_strategies"]}
            self.assertFalse(by_slv["W_PRUNE1_DEAD_NO_BOND"]["is_active_riskless"])
            self.assertTrue(by_slv["W_PRUNE1_DEAD_NO_BOND"]["desc"].startswith("PAUSED —"))
            self.assertFalse(by_slv["V8_FLASH_SPLIT_OVERROUND"]["is_active_riskless"])

            # Mirror merge preserved primary non-empty catalog_counts + open_positions
            self.assertEqual(payload["alpha124"]["v52_catalog"]["binaries_monitored"], 3333)
            # _closed_grad_src survived early pop("s") and marked ZEROFEE1_C1_COMPLETE_SET as PROMOTED on live >=8/8
            a_slv = {r["sleeve"]: r for r in payload["alpha124"]["sleeves"]}
            self.assertEqual(a_slv["ZEROFEE1_C1_COMPLETE_SET"]["tier_tag"], "PROMOTED")

            # Dormant ordering places exact 0.0 bps Family A & Family F ahead of FAM_L3_SPEC_MM
            top_dorm = payload["full_throttle"]["top_dormant_near_arbs"]
            self.assertEqual(top_dorm[0]["candidate_id"], "FAM_A_EXACT_ZERO")
            self.assertEqual(top_dorm[1]["candidate_id"], "FAM_F_ORACLE_ARB_1")
            # section_3b_portfolio_allocation_live_pusd preserved via slim cache
            self.assertAlmostEqual(
                payload["full_throttle"]["segregated_economics"]["portfolio_allocated_on_floor_nav_usd"],
                123.45,
                places=2,
            )

            # Matrix checks: FT_BRIDGE does not absorb BOND1 rejected=14; W1_SOLAR_PEAK_LOCK excluded; STAGE_G hours/baskets populated
            m_rows = {r["strategy_key"]: r for r in payload["strategy_comparison_matrix"]["rows"]}
            self.assertEqual(m_rows["FT_LIVE_BRIDGE"]["real_trading"]["rejected"], 2)
            self.assertEqual(m_rows["STAGE_G_CROSS_VENUE"]["realistic_shadow"]["shadow_wins"], 120)
            self.assertAlmostEqual(m_rows["STAGE_G_CROSS_VENUE"]["realistic_shadow"]["shadow_net_pnl_usd"], 14.25, places=2)
            self.assertAlmostEqual(payload["v6_expansion"]["cross_venue_shadow"]["certified_live_hours"], 56.95, places=2)

    def test_07_rectifiable_and_recovered_shadow_models_visibility_and_local_mode(self) -> None:
        self.assertNotIn(b"\r\n", (REPO_ROOT / "scripts/dominus_command_center.py").read_bytes())
        for html_tok in (
            'id="a124_flt_rectifiable"',
            'id="a124_flt_quarantined"',
            "RECOVERED SHDW",
            "RECTIFIABLE",
            "is_shadow_quarantined",
            "is_rectifiable",
        ):
            self.assertIn(html_tok, dcc.HTML_PAGE)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for rel in ("config", "data/polymarket/paa", "data/alpha124"):
                (tmp / rel).mkdir(parents=True, exist_ok=True)
            (tmp / "config/polymarket_strategy_and_risk.json").write_text(
                (REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (tmp / "data/polymarket/live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 263.94, "total_account_equity": 263.94, "active_positions": {}, "closed_positions": []}),
                encoding="utf-8",
            )
            (tmp / "data/polymarket/paa/strategy_inventory_and_scorecard.json").write_text(
                json.dumps({
                    "strategies": {
                        "CM_B3_PYTH_BARRIER_BOX": {"deployment_tier": "SHADOW_ACCUMULATING_5_OF_8", "shadow_wins": 5, "shadow_losses": 0},
                        "ZF_INTRADAY_MAKER_BOX": {"deployment_tier": "SHADOW_QUARANTINED_HAS_LOSS", "shadow_wins": 1, "shadow_losses": 2},
                    }
                }),
                encoding="utf-8",
            )
            (tmp / "data/alpha124/alpha124_shadow_state.json").write_text(
                json.dumps({
                    "cycle_count": 7,
                    "by_sleeve": {
                        "S2_EXACT_TWAP_LOCK": {"open": 0, "closed": 2, "wins": 2, "losses": 0, "realized_pnl_t1000_usd": 14.5, "quarantined": False},
                        "S2_RTDS_EXACT_TWAP_INTEGRATOR": {"open": 1, "closed": 1, "wins": 1, "losses": 0, "realized_pnl_t1000_usd": 6.2, "quarantined": False},
                        "ZF_INTRADAY_MAKER_BOX": {"open": 0, "closed": 0, "wins": 0, "losses": 0, "realized_pnl_t1000_usd": 0.0, "quarantined": False},
                        "EQ1_PYTH_EQUITY_DOMINANCE_BOX": {"open": 0, "closed": 1, "wins": 1, "losses": 0, "realized_pnl_t1000_usd": 4.0, "quarantined": False},
                        "ZERO_FEE_MAKER_ANCHOR_BOX": {"open": 0, "closed": 2, "wins": 0, "losses": 2, "realized_pnl_t1000_usd": -12.0, "quarantined": True},
                    },
                }),
                encoding="utf-8",
            )
            saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                cache = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(tmp))
                snap = cache.get(force=True)
            finally:
                for _k in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                    if _k not in saved_src_mods:
                        sys.modules.pop(_k, None)
                sys.modules.update(saved_src_mods)
            self.assertNotIn("error", snap)
            a124 = snap["alpha124"]
            self.assertGreater(a124["rectifiable_count"], 10)
            self.assertGreater(a124["recovered_shadow_count"], 5)
            self.assertGreater(a124["shadow_quarantined_count"], 5)
            by_slv = {r["sleeve"]: r for r in a124["sleeves"]}
            for recov_k in (
                "S2_EXACT_TWAP_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "ZF_INTRADAY_MAKER_BOX",
                "FAMILY_L_MAKER_FOK_ENVELOPE",
                "V8_FLASH_SPLIT_OVERROUND",
                "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "EQ1_PYTH_EQUITY_DOMINANCE_BOX",
                "DC1_DOUBLE_CHANCE_1X2_PARITY",
                "W_SOLAR1_POST_2351_LOCK",
                "CM_B3_PYTH_BARRIER_BOX",
            ):
                self.assertIn(recov_k, by_slv)
                self.assertTrue(by_slv[recov_k]["is_shadow_active"], recov_k)
                self.assertFalse(by_slv[recov_k]["is_shadow_quarantined"], recov_k)
                self.assertTrue(by_slv[recov_k]["is_rectifiable"], recov_k)
                self.assertTrue(by_slv[recov_k]["rectification_gate"], recov_k)
            self.assertEqual(by_slv["CM_B3_PYTH_BARRIER_BOX"]["scorecard_wins"], 5)
            self.assertEqual(by_slv["ZF_INTRADAY_MAKER_BOX"]["scorecard_wins"], 1)
            self.assertEqual(by_slv["ZF_INTRADAY_MAKER_BOX"]["scorecard_losses"], 2)
            self.assertTrue(by_slv["ZF_INTRADAY_MAKER_BOX"]["is_live_paused"])
            for quar_k in (
                "ZERO_FEE_MAKER_ANCHOR_BOX",
                "P1_PREOPEN_MAKER_STRADDLE",
                "B1_CONVEX_TAIL_YES",
                "W2_ENSEMBLE_VALUE",
                "M4_SHOCK_STRIKE_CATCHUP",
                "D1_MAKER_ANCHOR_BOX",
            ):
                self.assertIn(quar_k, by_slv)
                self.assertTrue(by_slv[quar_k]["is_shadow_quarantined"], quar_k)
                self.assertFalse(by_slv[quar_k]["is_shadow_active"], quar_k)
                self.assertFalse(by_slv[quar_k]["is_rectifiable"], quar_k)
                self.assertEqual(by_slv[quar_k]["tier_tag"], "QUARANTINED", quar_k)

            m_rows = {r["strategy_key"]: r for r in snap["strategy_comparison_matrix"]["rows"]}
            for mk in ("S2_TWAP_RTDS", "PROTOCOL_V2_MATH", "WEATHER_PRUNE_SOLAR", "SPORTS_PARITY_BOX", "BARRIER_PYTH_LOCKS"):
                self.assertIn(mk, m_rows)
            self.assertEqual(m_rows["S2_TWAP_RTDS"]["realistic_shadow"]["shadow_wins"], 3)
            self.assertEqual(m_rows["S2_TWAP_RTDS"]["real_trading"]["realized_wallet_pnl_usd"], 0.0)
            cli_txt = dcc.format_cli_summary(snap)
            self.assertIn("Rectifiable:", cli_txt)
            self.assertIn("S2_EXACT_TWAP_LOCK", cli_txt)
            self.assertIn("[RTDS OK -> 8/8]", cli_txt)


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
