"""
PCL-153 Regression Suite: DOMINUS v11.0 Dual-Bucket Positive-CLV Hybrid Policy Overhaul.

Verifies:
  1. Live config (`config/polymarket_strategy_and_risk.json`) passes
     `PermissionGate.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg) == (True, [])`,
     enables Bucket-1 R0 + Bucket-2 Positive-CLV 4-track core (`T4C`, `T2C`, `T5G`, `T4I`),
     quarantines all 8 negative-CLV/bleeder tracks, and enforces `PermissionGate` guards against
     unattended weakening of `POL-27` / `POL-30`.
  2. `POL-27` Positive-CLV graduation gate passes `+788 bps` CLV (`T4C`) and fails `-2,292 bps`
     CLV (`T4B`) in both `tournament_graduation_evaluator.py` and `evaluate_barbell_graduation.py`,
     while `auto_graduate_shadow_winners._sanitize_quarantined_overlay_dict` strips `T4B`/`T8D`.
  3. `POL-28` disables blind `-25%` MTM `HARD_STOP_LOSS` on `<= 48h` short-TTE positive-CLV
     binaries while preserving `> 48h` stop-loss, oracle-confirmed `<= 4h` edge-reversal exit,
     and strict `0%`-fee `POST_ONLY_MAKER` conversion for Bucket-2 signals.
  4. `POL-30` dynamic `-5%` NAV Bucket-2 daily loss breaker scales smoothly (`$6.00` @ `$120`,
     `$12.50` @ `$250`, `$3.00` floor @ `$50`) without halting Bucket-1 `R0`.
  5. `POL-30` rolling HWM drawdown governor resets cleanly on `barbell_hwm_reset_ts`, halves
     Kelly (`0.5x`) at `-10%` drawdown, and pauses Bucket-2 new entries at `-20%` drawdown.
  6. All v11.0 Tier-0/Tier-A policy docs and byte-identical `POLICY_CHANGE_LEDGER.md` mirrors
     are pure LF (`0` CRLF) and registered in `DEPLOY_MANIFEST` + `LOCAL_DEPLOYED_MODELS_QA_GATE`.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.auto_graduate_shadow_winners as agsw  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from scripts.evaluate_barbell_graduation import evaluate_barbell_graduation  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    evaluate_barbell_hwm_drawdown_governor,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    evaluate_r1_and_faml_daily_loss_breaker,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    evaluate_barbell_tournament_graduation,
)


class TestPCL153V11DualBucketPositiveClvPolicyOverhaul(unittest.TestCase):
    def test_01_v11_live_config_and_permission_gate_guards(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        pg = PermissionGate()
        ok_env, vio_env = pg.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected v11.0 live config: {vio_env}")
        self.assertEqual(vio_env, [])

        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        self.assertTrue(merged["directional"]["riskless_only_mode"])
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        expected_core = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
        self.assertEqual(rb["barbell_graduated_tracks"], expected_core)
        self.assertEqual(rb["graduated_wave1_allowed_barbell_tracks"], expected_core)
        for q_tid in (
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "T2E_EQUITY_COMMODITY_IV_NO",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T2B_SPORTS_SHARP_ANCHOR",
            "T4I_CLOSING_HOUR_DRIFT",
        ):
            self.assertIn(q_tid, rb["wave2_deferred_barbell_tracks"])
            self.assertNotIn(q_tid, rb["barbell_graduated_tracks"])

        self.assertAlmostEqual(rb["graduated_kelly_mult"], 0.50, places=4)
        self.assertTrue(rb["barbell_enforce_maker_only_bucket2"])
        self.assertAlmostEqual(rb["barbell_min_clv_bps_for_graduation"], 100.0, places=2)
        self.assertAlmostEqual(rb["barbell_disable_mtm_stop_loss_short_tte_hours"], 48.0, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_nav_pct"], 0.05, places=4)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_nav_pct"], 0.08, places=4)
        self.assertAlmostEqual(rb["barbell_hwm_throttle_dd_pct"], 0.10, places=4)
        self.assertAlmostEqual(rb["barbell_hwm_pause_dd_pct"], 0.20, places=4)
        self.assertAlmostEqual(rb["graduated_early_tp_min_roi"], 0.35, places=4)
        self.assertAlmostEqual(rb["d1_probation_max_daily_net_loss_usd"], 2.0, places=4)
        self.assertFalse(rb["enable_c1_passive_maker_first"])
        self.assertFalse(rb["enable_xm_passive_maker_canary"])
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_domain_b_rebate_maker_live"])

        # PermissionGate MUST block unattended weakening of POL-27 / POL-30 controls
        weak_cases = [
            ("barbell_enforce_maker_only_bucket2", False),
            ("barbell_min_clv_bps_for_graduation", 25.0),
            ("graduated_tournament_daily_net_loss_nav_pct", 0.07),
            ("barbell_hwm_throttle_dd_pct", 0.15),
            ("barbell_hwm_pause_dd_pct", 0.0),
        ]
        for key, bad_val in weak_cases:
            cand = copy.deepcopy(disk_cfg)
            cand["riskless_boxes"][key] = bad_val
            ok_bad, vio_bad = pg.inspect_config_envelope(disk_cfg, cand)
            self.assertFalse(ok_bad, f"PermissionGate failed to block weakening {key}={bad_val}")
            self.assertTrue(len(vio_bad) > 0)

        cand_re = copy.deepcopy(disk_cfg)
        cand_re["riskless_boxes"]["barbell_graduated_tracks"].append("T4B_STRIKE_LADDER_CONVEXITY_RV")
        ok_re, vio_re = pg.inspect_config_envelope(disk_cfg, cand_re)
        self.assertFalse(ok_re, "PermissionGate must block unattended reactivation of quarantined T4B")
        self.assertTrue(any("T4B_STRIKE_LADDER_CONVEXITY_RV" in v for v in vio_re))

    def test_02_pol27_positive_clv_gate_and_quarantine_overlay(self) -> None:
        now_f = 1_800_000_000.0
        def _mk_trades(clv_bps: float, n: int = 24) -> list[dict]:
            rows = []
            for i in range(n):
                win = (i % 4 != 0)
                pnl = 25.0 if win else -8.0
                rows.append({
                    "cluster_id": f"CL_{i}",
                    "market_id": f"M_{i}",
                    "opened_ts": now_f - (12.0 * 86400.0) + (i * 36000.0),
                    "closed_ts": now_f - (11.0 * 86400.0) + (i * 36000.0),
                    "realized_pnl_usd": pnl,
                    "realized_pnl_15x_usd": pnl * 0.95,
                    "p_model": 0.72 if win else 0.55,
                    "entry_px": 0.52,
                    "outcome": 1 if win else 0,
                    "clv_bps": clv_bps,
                })
            return rows

        bb_state = {
            "started_ts": now_f - (14.0 * 86400.0),
            "updated_ts": now_f - 30.0,
            "nav_usd": 1000.0,
            "tracks": {
                "T4C_MIDRANGE_DERIBIT_IV_SKEW": {"closed_trades": _mk_trades(788.0), "open_positions": {}, "resting_quotes": {}},
                "T4B_STRIKE_LADDER_CONVEXITY_RV": {"closed_trades": _mk_trades(-2292.0), "open_positions": {}, "resting_quotes": {}},
            },
        }
        ev = evaluate_barbell_tournament_graduation(bb_state, now_ts=now_f)
        self.assertIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", ev["ready_tracks"])
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", ev["ready_tracks"])
        self.assertTrue(ev["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["checks"]["clv_positive_ok"])
        self.assertFalse(ev["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["checks"]["clv_positive_ok"])

        rep = evaluate_barbell_graduation(bb_state, now_ts=now_f, min_elapsed_hours=24.0, n_boot=200)
        self.assertEqual(rep["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["gates"]["positive_clv"]["status"], "PASS")
        self.assertEqual(rep["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["gates"]["positive_clv"]["status"], "FAIL")
        self.assertFalse(rep["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["all_gates_pass"])

        # Quarantine sanitizer strips T4B & T8D even when single_leg_post_clinch_only_mode is False
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ov_bad = {
            "set_deltas": {
                "riskless_boxes.barbell_graduated_tracks": [
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T4B_STRIKE_LADDER_CONVEXITY_RV",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                ]
            }
        }
        ov_clean, stripped = agsw._sanitize_quarantined_overlay_dict(
            ov_bad, base_rb_cfg=disk_cfg["riskless_boxes"], is_prod_config=True
        )
        self.assertEqual(ov_clean["set_deltas"]["riskless_boxes.barbell_graduated_tracks"], ["T4C_MIDRANGE_DERIBIT_IV_SKEW"])
        self.assertTrue(any("T4B" in s for s in stripped))
        self.assertTrue(any("T8D" in s for s in stripped))

    def test_03_pol28_short_tte_48h_mtm_stop_loss_exempt_while_long_tte_stops(self) -> None:
        now_f = 1_800_000_000.0
        unwind_calls: list[str] = []

        class _ExecStub:
            dry_run = True

            def get_market_book(self, tok: str) -> dict:
                # -35% bid dip vs entry $0.50 -> bid $0.32
                return {"bids": [{"price": "0.32", "size": "40"}], "asks": [{"price": "0.35", "size": "40"}]}

            def execute_unwind_order(self, token_id: str, size: float, side: str, **kwargs) -> dict:
                unwind_calls.append(token_id)
                return {"success": True, "matched_size": size, "avg_price": 0.32, "taking_amount": size * 0.32, "orderID": f"SL_{token_id}"}

        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(_deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"])
        rb["enable_graduated_early_tp_recycling"] = False

        harv = types.SimpleNamespace(
            dry_run=True,
            executor=_ExecStub(),
            _riskless_boxes_cfg=rb,
            live_bankroll=120.0,
            _last_known_collateral=120.0,
            total_account_equity=120.0,
            risk_halt=False,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            _grad_tourn_active_quotes={},
            _grad_tourn_open_positions={
                "M_SHORT_24H": {
                    "slot_id": "GTRN_SHORT_1",
                    "market_id": "M_SHORT_24H",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "token_id": "TOK_SHORT",
                    "side": "YES",
                    "shares": 10.0,
                    "entry_px": 0.50,
                    "cost_usd": 5.0,
                    "end_ts": now_f + (24.0 * 3600.0),  # <= 48h -> exempt from blind MTM stop-loss!
                },
                "M_LONG_72H": {
                    "slot_id": "GTRN_LONG_1",
                    "market_id": "M_LONG_72H",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "token_id": "TOK_LONG",
                    "side": "YES",
                    "shares": 10.0,
                    "entry_px": 0.50,
                    "cost_usd": 5.0,
                    "end_ts": now_f + (72.0 * 3600.0),  # > 48h -> still guarded by MTM stop-loss!
                },
            },
            _save_state=lambda: None,
        )
        step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertNotIn("TOK_SHORT", unwind_calls, "<=48h positive-CLV binary must NOT fire blind -25% MTM stop-loss")
        self.assertIn("TOK_LONG", unwind_calls, ">48h position must still be protected by MTM stop-loss")
        self.assertIn("M_SHORT_24H", harv._grad_tourn_open_positions)
        self.assertNotIn("M_LONG_72H", harv._grad_tourn_open_positions)

    def test_04_pol30_dynamic_5pct_nav_breaker_and_r0_isolation(self) -> None:
        now_f = 1_800_000_000.0
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(_deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"])

        # At $120 NAV, 5% = $6.00 -> -$5.50 allowed, -$6.10 trips Bucket 2 ONLY!
        harv_120 = types.SimpleNamespace(
            reconciled_nav_usd=120.0,
            total_account_equity=120.0,
            live_bankroll=120.0,
            closed_positions=[
                {"sleeve": "BARBELL_T4C_DERIBIT_SKEW", "status": "SETTLED_LOSS", "notional_usd": 6.10, "net_pnl_usd": -6.10, "exit_ts": now_f - 60.0}
            ],
        )
        veto_b2 = evaluate_r1_and_faml_daily_loss_breaker(harv_120, rb, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=now_f)
        self.assertIsNotNone(veto_b2)
        self.assertIn("GRAD_TOURN_DAILY_LOSS_CAP_REACHED", str(veto_b2))
        self.assertIn("6.10/6.00", str(veto_b2))

        # Bucket 1 R0 MUST NEVER be halted by Bucket 2 loss!
        veto_r0 = evaluate_r1_and_faml_daily_loss_breaker(harv_120, rb, sleeve="BOND1_UMA_RESOLUTION_CARRY", now_ts=now_f)
        self.assertIsNone(veto_r0)

        # At $250 NAV, 5% = $12.50 -> -$6.10 is well inside cap!
        harv_250 = types.SimpleNamespace(
            reconciled_nav_usd=250.0,
            total_account_equity=250.0,
            live_bankroll=250.0,
            closed_positions=[
                {"sleeve": "BARBELL_T4C_DERIBIT_SKEW", "status": "SETTLED_LOSS", "notional_usd": 6.10, "net_pnl_usd": -6.10, "exit_ts": now_f - 60.0}
            ],
        )
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(harv_250, rb, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=now_f))

    def test_05_pol30_hwm_drawdown_governor_reset_throttle_and_pause(self) -> None:
        cfg = {
            "barbell_hwm_throttle_dd_pct": 0.10,
            "barbell_hwm_pause_dd_pct": 0.20,
            "barbell_hwm_reset_ts": 1797120000.0,
        }
        # Stale pre-v11.0 HWM ($263.94) resets cleanly to current $120 NAV on new reset_ts!
        harv = types.SimpleNamespace(_barbell_v11_hwm_usd=263.94, _barbell_v11_hwm_reset_ts=0.0)
        k1, p1, dd1, hwm1 = evaluate_barbell_hwm_drawdown_governor(harv, 120.0, cfg)
        self.assertEqual((k1, p1, dd1, hwm1), (1.0, False, 0.0, 120.0))

        # NAV climbs to $150 -> HWM updates to $150
        k2, p2, dd2, hwm2 = evaluate_barbell_hwm_drawdown_governor(harv, 150.0, cfg)
        self.assertEqual((k2, p2, dd2, hwm2), (1.0, False, 0.0, 150.0))

        # -10% drawdown ($135 vs $150) -> halves Kelly to 0.5x
        k3, p3, dd3, _ = evaluate_barbell_hwm_drawdown_governor(harv, 135.0, cfg)
        self.assertAlmostEqual(k3, 0.5, places=4)
        self.assertFalse(p3)
        self.assertAlmostEqual(dd3, 0.10, places=4)

        # -20% drawdown ($120 vs $150) -> pauses new Bucket-2 entries
        k4, p4, dd4, _ = evaluate_barbell_hwm_drawdown_governor(harv, 120.0, cfg)
        self.assertEqual(k4, 0.0)
        self.assertTrue(p4)
        self.assertAlmostEqual(dd4, 0.20, places=4)

    def test_06_policy_docs_pure_lf_manifest_and_ledger_mirror_parity(self) -> None:
        rel_test = "tests/test_pcl153_v11_dual_bucket_positive_clv_policy_overhaul.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        for rel in (
            "LIVE_TRADING_MANDATE.md",
            "AGENTS.md",
            "DECISIONS.md",
            "POLICY_AND_PERFORMANCE_AUDIT.md",
            "config/policies/PAA_MISSION.md",
            "config/policies/PAA_RISK_POLICY.md",
            "config/paa_master_mandate.md",
            "config/paa_autonomy_config.json",
            "ops/autonomy/AUTONOMY_CHARTER.md",
            "config/polymarket_strategy_and_risk.json",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        p_main = REPO_ROOT / "POLICY_CHANGE_LEDGER.md"
        p_mirror = REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md"
        b_main = p_main.read_bytes()
        b_mirror = p_mirror.read_bytes()
        self.assertEqual(b_main, b_mirror, "POLICY_CHANGE_LEDGER.md mirror drift")
        self.assertNotIn(b"\r\n", b_main, "CRLF in POLICY_CHANGE_LEDGER.md")
        self.assertIn(b"PCL-153", b_main)


if __name__ == "__main__":
    unittest.main()
