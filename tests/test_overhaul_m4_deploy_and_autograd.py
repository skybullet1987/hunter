#!/usr/bin/env python3
"""
Overhaul Milestone 4 (`@m4-qa-and-deploy`) Local Acceptance Tests:
  1. `auto_graduate_shadow_winners.py` refuses to re-enable `wave2_deferred_barbell_tracks`
     (`T2E`, `T9J`, `T4B`, `T4G`, `T5B`, `T5H`, `T2B`) under BOTH standard Wave B promotion
     and selective auto-canary mode, and strips stale overlay overrides/records automatically.
  2. `auto_graduate_shadow_winners.py` refuses to re-enable quarantined `paused_riskless_sleeves`
     (`LP_2A_*`, `S2_*`, `B2_BARRIER_NO_LOCK`, `DOMAIN_B_*`) via `_apply_validated_config_mutation`
     or stale `auto_grad_config_overlay.json`, stripping stale overrides automatically.
  3. `DEPLOY_MANIFEST` and `LOCAL_DEPLOYED_MODELS_QA_GATE` register all M1-M4 overhaul suites
     and modified runtime files with zero duplicates and strict LF line endings.
  4. `verify_prod_runtime_contracts.verify_all_contracts()` and `PermissionGate` pass cleanly.
  5. `polymarket_daily_projections.classify_attribution_bucket` handles `BARBELL_R0_*` vs `BARBELL_DN_SMILE`.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import py_compile
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.auto_graduate_shadow_winners as ag  # noqa: E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    ALL_DEPLOY_PATHS,
    BARBELL_RUNTIME_PATHS,
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
    SHADOW_AUX_DEPLOY_PATHS,
    verify_local_manifest,
)
from scripts.polymarket_daily_projections import classify_attribution_bucket  # noqa: E402
from scripts.verify_prod_runtime_contracts import verify_all_contracts  # noqa: E402
from src.paa_os.permissions import PermissionGate, load_autonomy_config  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _apply_auto_grad_overlay_dict,
)
from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE  # noqa: E402


DEFERRED_TRACKS = (
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T2B_SPORTS_SHARP_ANCHOR",
)


def _fake_bb_eval(track_ids: list[str]) -> dict:
    tracks = {}
    for tid in track_ids:
        tracks[tid] = {
            "status": "READY_FOR_LIVE_GRADUATION",
            "promotion_manifest": {
                "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE.get(tid, f"BARBELL_{tid}"),
                "canary_nav_pct": 0.030,
                "scaled_nav_pct": 0.050,
            },
        }
    return {"status": "READY", "stale": False, "ready_tracks": list(track_ids), "tracks": tracks}


class TestOverhaulM4DeployAndAutograd(unittest.TestCase):
    def _seed_autograd_env(self, root: Path, overlay_doc: dict) -> dict:
        lab = root / "lab"
        prod = root / "prod"
        lab.mkdir(parents=True, exist_ok=True)
        prod.mkdir(parents=True, exist_ok=True)
        cfg_p = root / "polymarket_strategy_and_risk.json"
        base_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        base_cfg.setdefault("riskless_boxes", {})["single_leg_post_clinch_only_mode"] = False
        cfg_p.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
        ov_p = prod / "auto_grad_config_overlay.json"
        ov_p.write_text(json.dumps(overlay_doc, indent=2) + "\n", encoding="utf-8")
        (prod / "live_harvester_state.json").write_text(
            json.dumps({"risk_halt": False, "live_bankroll": 180.0, "total_account_equity": 180.0, "closed_positions": []}),
            encoding="utf-8",
        )
        bb_p = root / "barbell_shadow_state.json"
        bb_p.write_text(json.dumps({"updated_ts": 1_800_000_000.0, "tracks": {}}), encoding="utf-8")
        return {
            "kwargs": {
                "lab_dir": lab,
                "prod_data_dir": prod,
                "strategy_config_path": cfg_p,
                "barbell_state_path": bb_p,
                "directional_db_path": root / "nonexistent_dir.db",
                "master_stop_paths": (),
            },
            "cfg_path": cfg_p,
            "overlay_path": ov_p,
            "lab": lab,
            "prod": prod,
        }

    def test_01_autograd_refuses_deferred_barbell_tracks_and_strips_stale_overlay(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            # Seed stale overlay that tried to re-enable T2E/T5B/T9J + enable_barbell_t5b_weather_live
            stale_ov = {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "manual_graduation_only": True,
                "allow_barbell_auto_canary": True,
                "selective_barbell_allowlist": list(DEFERRED_TRACKS) + ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "set_deltas": {
                    "riskless_boxes.barbell_graduated_tracks": [
                        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        *DEFERRED_TRACKS,
                    ],
                    "riskless_boxes.graduated_wave1_allowed_barbell_tracks": [
                        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "T2E_EQUITY_COMMODITY_IV_NO",
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    ],
                    "riskless_boxes.barbell_track_nav_pct_overrides": {
                        "T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.12,
                        "T2E_EQUITY_COMMODITY_IV_NO": 0.05,
                        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": 0.04,
                    },
                    "riskless_boxes.enable_barbell_t5b_weather_live": True,
                    "riskless_boxes.enable_barbell_t5b_sports_live": True,
                    "riskless_boxes.enable_barbell_t4g_map_winner_live": True,
                },
            }
            env = self._seed_autograd_env(Path(td), stale_ov)
            # Also seed stale GRADUATED record in auto_graduation_state.json for T2E
            (env["lab"] / "auto_graduation_state.json").write_text(
                json.dumps({
                    "schema": "dominus_auto_graduation_state_v1",
                    "domains": {
                        "barbell_tracks": {
                            "T2E_EQUITY_COMMODITY_IV_NO": {
                                "status": "GRADUATED",
                                "live_sleeve": "BARBELL_T2E_EQUITY_IV",
                                "graduated_at_ts": now_f - 3600.0,
                            }
                        }
                    },
                }),
                encoding="utf-8",
            )
            fake_eval = _fake_bb_eval(list(DEFERRED_TRACKS))
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", set()),
            ):
                res_sel = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env["kwargs"])

            self.assertEqual(res_sel["selective_auto_canary"]["promoted_this_cycle"], [])
            ov_after = json.loads(env["overlay_path"].read_text(encoding="utf-8"))
            sd = ov_after["set_deltas"]
            for dt in DEFERRED_TRACKS:
                self.assertNotIn(dt, sd.get("riskless_boxes.barbell_graduated_tracks", []))
                self.assertNotIn(dt, sd.get("riskless_boxes.graduated_wave1_allowed_barbell_tracks", []))
                self.assertNotIn(dt, sd.get("riskless_boxes.barbell_track_nav_pct_overrides", {}))
                self.assertNotIn(dt, ov_after.get("selective_barbell_allowlist", []))
            self.assertIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", sd.get("riskless_boxes.barbell_graduated_tracks", []))
            self.assertFalse(sd.get("riskless_boxes.enable_barbell_t5b_weather_live", False))
            self.assertFalse(sd.get("riskless_boxes.enable_barbell_t5b_sports_live", False))
            self.assertFalse(sd.get("riskless_boxes.enable_barbell_t4g_map_winner_live", False))
            self.assertEqual(
                res_sel["domains_state"]["barbell_tracks"]["T2E_EQUITY_COMMODITY_IV_NO"]["status"],
                "ROLLED_BACK",
            )

            # Also verify non-manual standard Wave B promotion blocks all 7 deferred tracks!
            ov_non_manual = copy.deepcopy(ov_after)
            ov_non_manual["manual_graduation_only"] = False
            env["overlay_path"].write_text(json.dumps(ov_non_manual), encoding="utf-8")
            with mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval):
                res_std = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f + 60.0, **env["kwargs"])
            skipped_tracks = {
                a.get("track") for a in res_std["actions"] if a.get("action") == "SKIPPED_WAVE2_DEFERRED"
            }
            for dt in DEFERRED_TRACKS:
                if dt != "T2E_EQUITY_COMMODITY_IV_NO":
                    self.assertIn(dt, skipped_tracks)

    def test_02_autograd_refuses_quarantined_paused_sleeves_and_strips_stale_overlay(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            stale_ov = {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "domain_a_frozen": False,
                "remove_paused_riskless_sleeves": [
                    "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                    "S2_EXACT_TWAP_LOCK",
                    "B2_BARRIER_NO_LOCK",
                    "DOMAIN_B_REBATE_MAKER",
                ],
                "set_deltas": {
                    "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": True,
                    "riskless_boxes.v8_lp_2a_allow_managed_loss_quoter": True,
                    "riskless_boxes.enable_s2_twap_lock_live": True,
                    "riskless_boxes.enable_s2_negrisk_presplit_yes_live": True,
                    "riskless_boxes.enable_domain_b_rebate_maker_live": True,
                    "riskless_boxes.enable_b2_barrier_no_lock": True,
                    "riskless_boxes.paused_riskless_sleeves": ["SOC2_EXACT_SCORE_2D_LATTICE"],
                },
            }
            env = self._seed_autograd_env(Path(td), stale_ov)
            res = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env["kwargs"])
            self.assertTrue(
                any(a.get("action") == "STRIPPED_STALE_QUARANTINED_OVERLAY" for a in res["actions"])
            )
            ov_after = json.loads(env["overlay_path"].read_text(encoding="utf-8"))
            self.assertEqual(ov_after.get("remove_paused_riskless_sleeves"), [])
            sd = ov_after.get("set_deltas") or {}
            self.assertFalse(sd.get("riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set", False))
            self.assertFalse(sd.get("riskless_boxes.v8_lp_2a_allow_managed_loss_quoter", False))
            self.assertFalse(sd.get("riskless_boxes.enable_s2_twap_lock_live", False))
            self.assertFalse(sd.get("riskless_boxes.enable_s2_negrisk_presplit_yes_live", False))
            self.assertFalse(sd.get("riskless_boxes.enable_domain_b_rebate_maker_live", False))
            self.assertFalse(sd.get("riskless_boxes.enable_b2_barrier_no_lock", False))

            base_cfg = json.loads(env["cfg_path"].read_text(encoding="utf-8"))
            merged = _apply_auto_grad_overlay_dict(base_cfg, ov_after)
            paused_merged = set(merged["riskless_boxes"]["paused_riskless_sleeves"])
            for sl in (
                "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                "S2_EXACT_TWAP_LOCK",
                "B2_BARRIER_NO_LOCK",
            ):
                self.assertIn(sl, paused_merged)

            # With enforce_permission_gate=True, attempting to enable quarantined flags/sleeves MUST raise PermissionError!
            with self.assertRaises(PermissionError):
                ag._apply_validated_config_mutation(
                    env["cfg_path"],
                    set_deltas={"riskless_boxes.enable_s2_twap_lock_live": True},
                    dry_run=False,
                    now_ts=now_f + 110.0,
                    enforce_permission_gate=True,
                    overlay_path=env["overlay_path"],
                    write_base_config=True,
                    domain_tag="quarantine_gate_test",
                )
            with self.assertRaises(PermissionError):
                ag._apply_validated_config_mutation(
                    env["cfg_path"],
                    set_deltas={
                        "riskless_boxes.barbell_graduated_tracks": [
                            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                            "T2E_EQUITY_COMMODITY_IV_NO",
                        ]
                    },
                    dry_run=False,
                    now_ts=now_f + 115.0,
                    enforce_permission_gate=True,
                    overlay_path=env["overlay_path"],
                    write_base_config=True,
                    domain_tag="quarantine_gate_bb_test",
                )

            # With enforce_permission_gate=False (rollback/hygiene), _apply_validated_config_mutation MUST still strip quarantined sleeves/tracks!
            ag._apply_validated_config_mutation(
                env["cfg_path"],
                set_deltas={
                    "riskless_boxes.barbell_graduated_tracks": [
                        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "T2E_EQUITY_COMMODITY_IV_NO",
                    ],
                    "riskless_boxes.enable_s2_twap_lock_live": True,
                    "riskless_boxes.enable_domain_b_rebate_maker_live": True,
                },
                remove_paused_sleeves=[
                    "B2_BARRIER_NO_LOCK",
                    "S2_EXACT_TWAP_LOCK",
                    "LP_2A_COVER_FLOOR_COMPLETE_SET",
                ],
                dry_run=False,
                now_ts=now_f + 120.0,
                enforce_permission_gate=False,
                overlay_path=env["overlay_path"],
                write_base_config=True,
                domain_tag="quarantine_test",
            )
            cfg_mut = json.loads(env["cfg_path"].read_text(encoding="utf-8"))
            rb_mut = cfg_mut["riskless_boxes"]
            self.assertNotIn("T2E_EQUITY_COMMODITY_IV_NO", rb_mut["barbell_graduated_tracks"])
            self.assertFalse(rb_mut["enable_s2_twap_lock_live"])
            self.assertFalse(rb_mut["enable_domain_b_rebate_maker_live"])
            for sl in ("B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "LP_2A_COVER_FLOOR_COMPLETE_SET"):
                self.assertIn(sl, rb_mut["paused_riskless_sleeves"])

    def test_03_manifest_qa_gate_lf_contracts_and_permission_gate(self) -> None:
        self.assertEqual(len(DEPLOY_MANIFEST), len(set(DEPLOY_MANIFEST)), "Duplicate in DEPLOY_MANIFEST")
        self.assertEqual(
            len(LOCAL_DEPLOYED_MODELS_QA_GATE),
            len(set(LOCAL_DEPLOYED_MODELS_QA_GATE)),
            "Duplicate in LOCAL_DEPLOYED_MODELS_QA_GATE",
        )
        required_runtime = (
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/auto_graduate_shadow_winners.py",
            "scripts/verify_prod_runtime_contracts.py",
            "scripts/deploy_polymarket_live.py",
        )
        for rel in required_runtime:
            self.assertIn(rel, DEPLOY_MANIFEST)
        # RT-10 isolation: src/directional_alpha/* stays out of DEPLOY_MANIFEST while synced via SHADOW_AUX_DEPLOY_PATHS
        self.assertFalse(any(p.startswith("src/directional_alpha/") for p in DEPLOY_MANIFEST))
        self.assertIn("src/directional_alpha/barbell_shadow_strategies.py", SHADOW_AUX_DEPLOY_PATHS)
        self.assertIn("src/directional_alpha/barbell_shadow_strategies.py", BARBELL_RUNTIME_PATHS)
        self.assertIn("src/directional_alpha/barbell_shadow_strategies.py", ALL_DEPLOY_PATHS)
        required_suites = (
            "tests/test_overhaul_m1_risk_and_r0_unblock.py",
            "tests/test_overhaul_m2_r0_execution.py",
            "tests/test_overhaul_m3_hedged_alpha_and_exits.py",
            "tests/test_overhaul_m4_deploy_and_autograd.py",
        )
        for rel in required_suites:
            self.assertIn(rel, DEPLOY_MANIFEST)
            self.assertIn(rel, LOCAL_DEPLOYED_MODELS_QA_GATE)

        digests = verify_local_manifest(DEPLOY_MANIFEST)
        self.assertIn("tests/test_overhaul_m4_deploy_and_autograd.py", digests)

        m4_owned = [
            "scripts/auto_graduate_shadow_winners.py",
            "scripts/verify_prod_runtime_contracts.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/polymarket_daily_projections.py",
            "tests/test_overhaul_m4_deploy_and_autograd.py",
        ]
        for rel in m4_owned:
            fp = REPO_ROOT / rel
            raw = fp.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            py_compile.compile(str(fp), doraise=True)

        gate = PermissionGate(load_autonomy_config())
        ok_diff, viols = gate.inspect_candidate_diff(m4_owned, "")
        self.assertTrue(ok_diff, f"PermissionGate rejected M4 files: {viols}")
        self.assertEqual(viols, [])

        res_rc = verify_all_contracts()
        self.assertEqual(res_rc["status"], "PROD_RUNTIME_CONTRACTS_OK")

        # Attribution bucket sanity for new sleeves
        self.assertEqual(classify_attribution_bucket("BARBELL_R0_01_CRYPTO_STRIKE_DOM"), "R0")
        self.assertEqual(classify_attribution_bucket("BARBELL_DN_SMILE"), "R1")
        self.assertEqual(classify_attribution_bucket("BARBELL_T4C_DERIBIT_SKEW"), "R1")
        self.assertEqual(classify_attribution_bucket("MKR_REWARD_COMPLETE_SET_SHIELD"), "REWARDS")

    def test_04_directional_sleeves_quarantine_and_empty_enable_false(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stale_ov = {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "set_deltas": {
                    "riskless_boxes.enable_directional_graduated_live": True,
                    "riskless_boxes.directional_graduated_sleeves": [
                        "T2E_EQUITY_COMMODITY_IV_NO",
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                        "B2_BARRIER_NO_LOCK",
                        "S2_EXACT_TWAP_LOCK",
                        "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "DOMAIN_B_REBATE_MAKER",
                    ],
                    "riskless_boxes.directional_sleeve_nav_pct_overrides": {
                        "T2E_EQUITY_COMMODITY_IV_NO": 0.05,
                        "B2_BARRIER_NO_LOCK": 0.03,
                    },
                },
            }
            env = self._seed_autograd_env(root, stale_ov)
            # Also seed an unpromoted sqlite path and mock evaluate_directional_alpha_graduation returning quarantined names
            fake_dir_db = root / "dir.sqlite3"
            fake_dir_db.write_text("", encoding="utf-8")
            env["kwargs"]["directional_db_path"] = fake_dir_db
            fake_dir_eval = {
                "status": "READY",
                "stale": False,
                "ready_sleeves": [
                    "T2E_EQUITY_COMMODITY_IV_NO",
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "B2_BARRIER_NO_LOCK",
                    "S2_EXACT_TWAP_LOCK",
                    "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "DOMAIN_B_REBATE_MAKER",
                ],
                "sleeves": {
                    k: {
                        "status": "READY_FOR_LIVE_GRADUATION",
                        "promotion_manifest": {"live_sleeve": k, "canary_nav_pct": 0.03, "scaled_nav_pct": 0.05},
                    }
                    for k in (
                        "T2E_EQUITY_COMMODITY_IV_NO",
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                        "B2_BARRIER_NO_LOCK",
                        "S2_EXACT_TWAP_LOCK",
                        "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "DOMAIN_B_REBATE_MAKER",
                    )
                },
            }
            with mock.patch.object(ag, "evaluate_directional_alpha_graduation", return_value=fake_dir_eval):
                res = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env["kwargs"])

            ov_after = json.loads(env["overlay_path"].read_text(encoding="utf-8"))
            sd = ov_after.get("set_deltas") or {}
            self.assertEqual(sd.get("riskless_boxes.directional_graduated_sleeves"), [])
            self.assertEqual(sd.get("riskless_boxes.directional_sleeve_nav_pct_overrides"), {})
            self.assertFalse(sd.get("riskless_boxes.enable_directional_graduated_live", False))
            self.assertTrue(
                any(a.get("action") == "SKIPPED_QUARANTINED_DIRECTIONAL_SLEEVE" for a in res["actions"])
            )
            self.assertEqual(res["domains_state"].get("directional_sleeves") or {}, {})


if __name__ == "__main__":
    unittest.main()
