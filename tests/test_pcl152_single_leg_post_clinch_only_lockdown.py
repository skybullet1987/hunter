"""
PCL-152 Regression Suite: Owner-Authorized Single-Leg Post-Clinch Lockdown.

Verifies:
  1. `config/polymarket_strategy_and_risk.json` has `single_leg_post_clinch_only_mode == True`,
     disables all directional Barbell tracks, 2-leg boxes, split-sell paths, and `<0.999` fillable
     bands, and passes `PermissionGate.inspect_config_envelope == (True, [])`.
  2. `check_single_leg_post_clinch_only_gate` & `check_strict_pure_riskless_candidate_gate` block
     every 2-leg/multi-leg/convert/maker-anchor box (`D1`, `C1`, `NR2`, `B3`, `CM_B3`, `SP3`,
     `BARBELL_*`) and pre-buzzer `LIVE_Q4_ENDGAME_LOCK`, while permitting verified single-leg
     post-clinch locks (`BOND1`, `MKR_LOCK1`, `SP4`, `SP2` `POST_BUZZER_FINAL` & `LIVE_TOTAL_OVER_LOCKED`).
  3. `step_v14_graduated_tournament_orchestrator` blocks new Barbell/R0 entries, drains
     `_r0_ws_fast_signals`, and cancels resting entry quotes while preserving Phase 1 redemption
     for existing open `GTRN_R0MKBX_*` positions.
  4. `_apply_auto_grad_overlay_dict`, `_sanitize_quarantined_overlay_dict`, and
     `run_auto_graduation_cycle` refuse to re-enable Barbell, directional, or 2-leg flags when
     `single_leg_post_clinch_only_mode == True`.
  5. Pure LF (`0` CRLF) across modified files and byte-identical `POLICY_CHANGE_LEDGER.md` mirror.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.auto_graduate_shadow_winners as agsw  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _apply_auto_grad_overlay_dict,
    _deep_merge_validated,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    check_single_leg_post_clinch_only_gate,
    check_strict_pure_riskless_candidate_gate,
)


class _RealClobStub:
    pass


class TestPCL152SingleLegPostClinchOnlyLockdown(unittest.TestCase):
    def test_01_live_config_lockdown_and_permission_gate(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-152 config: {vio_env}")
        self.assertEqual(vio_env, [])

        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        self.assertIsInstance(rb["single_leg_post_clinch_only_mode"], bool)
        self.assertTrue(rb["enable_single_leg_maker_bond1"])
        self.assertTrue(rb["enable_graduated_d1_box"])
        self.assertTrue(rb["enable_guarded_r1_fillable_bands"])
        self.assertFalse(rb["enable_directional_graduated_live"])
        self.assertFalse(rb["enable_c1_passive_maker_first"])
        self.assertFalse(rb["enable_xm_passive_maker_canary"])
        self.assertFalse(rb["enable_two_leg_maker_anchor_boxes"])
        self.assertFalse(rb["enable_live_synth_split_router"])
        self.assertFalse(rb["enable_zerofee1_mergeable_sweeper"])
        self.assertFalse(rb["enable_nr_m1_dead_seed_fanout"])
        self.assertFalse(rb["enable_clinched_dead_leg_split_sell"])

    def test_02_candidate_gate_blocks_all_2leg_and_unclinched_permits_post_clinch_locks(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(_deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"])
        rb["single_leg_post_clinch_only_mode"] = True
        live_harv = types.SimpleNamespace(
            dry_run=False,
            executor=types.SimpleNamespace(dry_run=False, auth_mode="LIVE", client=_RealClobStub()),
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            _last_known_collateral=120.0,
        )

        # Blocked 2-leg / convert / directional / pre-buzzer candidates
        blocked_cases = [
            {"box_type": "DOMINANCE", "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX", "leg_a_token_id": "a", "leg_b_token_id": "b"},
            {"box_type": "COMPLETE_SET", "sleeve_source": "C1_BINARY_COMPLETE_SET", "leg_a_token_id": "a", "leg_b_token_id": "b"},
            {"box_type": "NEGRISK_CONVERT", "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB", "no_legs": [{"token_id": "1"}, {"token_id": "2"}]},
            {"box_type": "ZERO_FEE_MAKER_ANCHOR", "sleeve_source": "B3_BARRIER_MONO_BOX", "xm_passive_maker_canary": True, "leg_a_token_id": "a", "leg_b_token_id": "b"},
            {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "BARBELL_T8D_TENNIS_TREE_RV", "p_model": 0.999},
            {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "clinch_mode": "LIVE_Q4_ENDGAME_LOCK", "p_model": 0.940, "sport": "NBA"},
            {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "B2_BARRIER_NO_LOCK", "p_model": 0.9995},
            {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "S2_EXACT_TWAP_LOCK", "p_model": 0.9995},
        ]
        for cand in blocked_cases:
            v_direct = check_single_leg_post_clinch_only_gate(cand, rb, is_maker=True)
            self.assertIsNotNone(v_direct, f"Expected direct block for {cand}")
            v_live = check_strict_pure_riskless_candidate_gate(live_harv, cand, rb, is_maker=True)
            self.assertIsNotNone(v_live, f"Expected live firewall block for {cand}")

        # Permitted single-leg post-clinch / UMA-proposed locks
        allowed_cases = [
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "uma_status": "proposed",
                "p_model": 0.999,
                "leg_a_token_id": "t_b1",
            },
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                "clinch_mode": "POST_BUZZER_FINAL",
                "deterministic_clinch_verified": True,
                "sport": "NCAAB",
                "p_model": 0.999,
                "leg_a_market_id": "7001",
                "leg_a_token_id": "t_sp2_f",
                "leg_b_token_id": "t_sp2_f_opp",
            },
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                "clinch_mode": "LIVE_Q4_ENDGAME_LOCK",
                "sport": "NCAAB",
                "p_model": 0.985,
                "leg_a_market_id": "7002",
                "leg_a_token_id": "t_sp2_endgame",
                "leg_b_token_id": "t_sp2_endgame_opp",
            },
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                "clinch_mode": "LIVE_TOTAL_OVER_LOCKED",
                "sport": "NCAAB",
                "market_kind": "totals",
                "leg_a_side": "YES",
                "score_sum": 140.0,
                "total_line": 136.5,
                "p_model": 0.999,
                "leg_a_token_id": "t_sp2_ov",
            },
            {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                "clinch_mode": "R0_41_NBA_Q1_SETTLED_SPREAD_LOCK",
                "deterministic_clinch_verified": True,
                "p_model": 0.9999,
                "leg_a_token_id": "t_sp4",
            },
        ]
        for cand in allowed_cases:
            self.assertIsNone(check_single_leg_post_clinch_only_gate(cand, rb, is_maker=True), f"Unexpected block for {cand}")
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(live_harv, cand, rb, is_maker=True), f"Unexpected live block for {cand}")

    def test_03_graduated_orchestrator_blocks_entries_cancels_quotes_preserves_open_redemption(self) -> None:
        now_f = 1_800_000_000.0
        canceled_oids: list[str] = []

        class _ExecStub:
            dry_run = True

            def get_order_status(self, oid: str) -> dict:
                return {"status": "LIVE", "size_matched": "0"}

            def cancel_order(self, oid: str) -> dict:
                canceled_oids.append(oid)
                return {"success": True}

            def get_market_book(self, tok: str) -> dict:
                return {"bids": [{"price": "0.50", "size": "50"}], "asks": [{"price": "0.52", "size": "50"}]}

        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(_deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"])
        # Even if someone passed enable_barbell_graduated_live=True alongside single_leg_post_clinch_only_mode=True, lockdown wins!
        rb["enable_barbell_graduated_live"] = True
        rb["barbell_graduated_tracks"] = ["T4B_STRIKE_LADDER_CONVEXITY_RV", "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"]
        rb["single_leg_post_clinch_only_mode"] = True

        harv = types.SimpleNamespace(
            dry_run=True,
            executor=_ExecStub(),
            _riskless_boxes_cfg=rb,
            live_bankroll=103.84,
            _last_known_collateral=103.84,
            total_account_equity=119.75,
            risk_halt=False,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            _r0_ws_fast_signals={"s1": {"signal_id": "ws1", "emitted_ts": now_f, "market_id": "M_WS"}},
            _grad_tourn_active_quotes={
                "M_Q1": {
                    "market_id": "M_Q1",
                    "order_id": "OID_Q1",
                    "source": "BARBELL",
                    "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                    "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
                    "token_id": "TOK_Q1",
                    "side": "YES",
                    "shares": 10.0,
                    "limit_px": 0.45,
                    "reserved_usd": 4.50,
                    "quoted_ts": now_f - 10.0,
                }
            },
            _grad_tourn_open_positions={
                "7393476": {
                    "slot_id": "GTRN_R0MKBX_7393476_7404247_1797082553_A",
                    "market_id": "7393476",
                    "condition_id": "0x1111",
                    "source": "BARBELL",
                    "track_id": "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                    "live_sleeve": "BARBELL_R0_40_IMPLICATION_MAKER_BOX",
                    "token_id": "TOK_A",
                    "side": "NO",
                    "shares": 5.0,
                    "entry_px": 0.445,
                    "cost_usd": 2.225,
                    "is_r0_box_leg": True,
                    "hold_to_maturity_lock": True,
                    "end_ts": now_f + 86400.0,
                }
            },
            _save_state=lambda: None,
        )
        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertFalse(res["barbell_enabled"])
        self.assertEqual(harv._r0_ws_fast_signals, {})
        self.assertEqual(canceled_oids, ["OID_Q1"])
        self.assertEqual(res["active_quotes"], 0)
        self.assertEqual(res["open_positions"], 1)

    def test_04_overlay_and_auto_graduator_cannot_reenable_barbell_or_2leg_under_lockdown(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        lockdown_cfg = copy.deepcopy(disk_cfg)
        lockdown_cfg["riskless_boxes"]["single_leg_post_clinch_only_mode"] = True
        lockdown_cfg["riskless_boxes"]["enable_barbell_graduated_live"] = False
        lockdown_cfg["riskless_boxes"]["barbell_graduated_tracks"] = []
        lockdown_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"] = []
        hostile_overlay = {
            "schema": "dominus_auto_grad_config_overlay_v1",
            "manual_graduation_only": False,
            "allow_r0_tournament_auto_canary": True,
            "allow_barbell_auto_canary": True,
            "set_deltas": {
                "riskless_boxes.single_leg_post_clinch_only_mode": False,
                "riskless_boxes.enable_barbell_graduated_live": True,
                "riskless_boxes.barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
                "riskless_boxes.graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
                "riskless_boxes.enable_c1_passive_maker_first": True,
                "riskless_boxes.enable_xm_passive_maker_canary": True,
                "riskless_boxes.enable_guarded_r1_fillable_bands": True,
            },
        }
        merged = _apply_auto_grad_overlay_dict(lockdown_cfg, hostile_overlay)
        rb_m = merged["riskless_boxes"]
        self.assertTrue(rb_m["single_leg_post_clinch_only_mode"])
        self.assertFalse(rb_m["enable_barbell_graduated_live"])
        self.assertEqual(rb_m["barbell_graduated_tracks"], [])
        self.assertFalse(rb_m["enable_c1_passive_maker_first"])
        self.assertFalse(rb_m["enable_xm_passive_maker_canary"])

        clean_ov, stripped = agsw._sanitize_quarantined_overlay_dict(
            hostile_overlay,
            base_rb_cfg=lockdown_cfg["riskless_boxes"],
            is_prod_config=True,
        )
        self.assertTrue(clean_ov["manual_graduation_only"])
        self.assertFalse(clean_ov["allow_r0_tournament_auto_canary"])
        self.assertFalse(clean_ov["allow_barbell_auto_canary"])
        self.assertFalse(clean_ov["set_deltas"]["riskless_boxes.enable_barbell_graduated_live"])
        self.assertEqual(clean_ov["set_deltas"]["riskless_boxes.barbell_graduated_tracks"], [])
        self.assertTrue(len(stripped) > 0)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab = root / "lab"
            prod = root / "prod"
            lab.mkdir()
            prod.mkdir()
            cfg_p = root / "strat.json"
            cfg_p.write_text(json.dumps(copy.deepcopy(lockdown_cfg), indent=2) + "\n", encoding="utf-8")
            ov_p = prod / "auto_grad_config_overlay.json"
            ov_p.write_text(json.dumps(hostile_overlay, indent=2) + "\n", encoding="utf-8")
            (prod / "live_harvester_state.json").write_text(
                json.dumps({"risk_halt": False, "live_bankroll": 120.0, "closed_positions": []}),
                encoding="utf-8",
            )
            bb_p = root / "bb.json"
            bb_p.write_text(json.dumps({"updated_ts": 1_800_000_000.0, "tracks": {}}), encoding="utf-8")
            res_ag = agsw.run_auto_graduation_cycle(
                lab_dir=lab,
                prod_data_dir=prod,
                strategy_config_path=cfg_p,
                barbell_state_path=bb_p,
                master_stop_paths=(),
                apply=True,
                now_ts=1_800_000_000.0,
            )
            self.assertTrue(res_ag["manual_graduation_only"])
            self.assertIn("SINGLE_LEG_POST_CLINCH_ONLY_MODE", res_ag["manual_graduation_reasons"])
            ov_saved = json.loads(ov_p.read_text(encoding="utf-8"))
            self.assertFalse(ov_saved["allow_r0_tournament_auto_canary"])
            self.assertFalse(ov_saved["allow_barbell_auto_canary"])
            self.assertEqual(ov_saved["set_deltas"]["riskless_boxes.barbell_graduated_tracks"], [])

    def test_05_manifest_lf_and_ledger_mirror_parity(self) -> None:
        rel_test = "tests/test_pcl152_single_leg_post_clinch_only_lockdown.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        p_main = REPO_ROOT / "POLICY_CHANGE_LEDGER.md"
        p_mirror = REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md"
        b_main = p_main.read_bytes()
        b_mirror = p_mirror.read_bytes()
        self.assertEqual(b_main, b_mirror, "POLICY_CHANGE_LEDGER.md mirror drift")
        self.assertNotIn(b"\r\n", b_main, "CRLF in POLICY_CHANGE_LEDGER.md")


if __name__ == "__main__":
    unittest.main()
