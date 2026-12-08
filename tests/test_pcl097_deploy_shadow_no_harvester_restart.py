#!/usr/bin/env python3
"""
PCL-097: Fail-closed harvester & alpha124 deploy restart guards.
Prevents shadow-only / test-only / doc-only deploys (such as PCL-096) from
restarting `polymarket-live-harvester.service` or arming `paa_flat_harvester_redeploy_once.py`
and resetting resting Maker FIFO queues when live runtime code/config is unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402
from scripts import deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


class TestPCL097DeployShadowNoHarvesterRestart(unittest.TestCase):
    def test_01_shadow_only_changes_do_not_trigger_harvester_or_alpha124_restart(self) -> None:
        base = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        shadow_only = dict(base)
        for rel in (
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl096_hydration_horizon_priority_and_token_quota.py",
            "tests/test_pcl097_deploy_shadow_no_harvester_restart.py",
            "POLICY_CHANGE_LEDGER.md",
            "systemd/polymarket-barbell-shadow-arena.service",
            "polymarket_all_in_one.py",
            "polymarket_all_in_one.txt",
        ):
            shadow_only[rel] = "sha_new"

        self.assertTrue(deploy_mod.compute_barbell_code_changed(deploy_mod.DEPLOY_MANIFEST, base, shadow_only))
        self.assertFalse(deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, base, shadow_only))
        self.assertFalse(deploy_mod.compute_alpha124_code_changed(deploy_mod.DEPLOY_MANIFEST, base, shadow_only))
        self.assertFalse(
            deploy_mod.should_restart_live_harvester(
                harvester_changed=False,
                changed_units={"polymarket-barbell-shadow-arena.service"},
                force_restart=False,
                is_active=True,
            )
        )
        self.assertFalse(
            deploy_mod.should_restart_alpha124_shadow(
                alpha124_changed=False,
                changed_units={"polymarket-barbell-shadow-arena.service"},
                unit_exists=True,
                force_restart=False,
                is_active=True,
            )
        )

    def test_02_live_runtime_and_unknown_paths_fail_closed_for_harvester(self) -> None:
        base = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        for trigger_rel in (
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "config/polymarket_strategy_and_risk.json",
            "src/paa_os/monitor.py",
            "scripts/paa_autonomous_controller.py",
            "audit_losing_trades.py",
            "systemd/polymarket-live-harvester.service",
            "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf",
        ):
            cand = dict(base)
            cand[trigger_rel] = "sha_new"
            self.assertTrue(
                deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, base, cand),
                f"Expected harvester_code_changed=True for {trigger_rel}",
            )

        # Unlisted/new src module must fail closed
        ext_manifest = deploy_mod.DEPLOY_MANIFEST + ("src/polymarket_research/brand_new_module.py",)
        ext_base = {rel: "sha_old" for rel in ext_manifest}
        ext_cand = dict(ext_base)
        ext_cand["src/polymarket_research/brand_new_module.py"] = "sha_new"
        self.assertTrue(deploy_mod.compute_harvester_code_changed(ext_manifest, ext_base, ext_cand))
        self.assertTrue(deploy_mod.compute_alpha124_code_changed(ext_manifest, ext_base, ext_cand))

    def test_03_alpha124_imports_projections_and_systemd_and_force_guards(self) -> None:
        base = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        proj_cand = dict(base)
        proj_cand["scripts/polymarket_daily_projections.py"] = "sha_new"
        # Harvester does not import daily_projections, whereas alpha_124_shadow_daemon does!
        self.assertFalse(deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, base, proj_cand))
        self.assertTrue(deploy_mod.compute_alpha124_code_changed(deploy_mod.DEPLOY_MANIFEST, base, proj_cand))

        self.assertTrue(
            deploy_mod.should_restart_live_harvester(
                harvester_changed=False,
                changed_units={"polymarket-live-harvester.service"},
                force_restart=False,
                is_active=True,
            )
        )
        self.assertTrue(
            deploy_mod.should_restart_live_harvester(
                harvester_changed=False,
                changed_units=set(),
                force_restart=True,
                is_active=True,
            )
        )
        self.assertTrue(
            deploy_mod.should_restart_live_harvester(
                harvester_changed=False,
                changed_units=set(),
                force_restart=False,
                is_active=False,
            )
        )
        self.assertTrue(
            deploy_mod.should_restart_alpha124_shadow(
                alpha124_changed=False,
                changed_units=set(),
                unit_exists=True,
                force_restart=False,
                is_active=False,
            )
        )
        self.assertFalse(
            deploy_mod.should_restart_alpha124_shadow(
                alpha124_changed=True,
                changed_units=set(),
                unit_exists=False,
                force_restart=True,
                is_active=False,
            )
        )

    def test_04_manifest_wiring_lf_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl097_deploy_shadow_no_harvester_restart.py"
        self.assertIn(rel_test, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(rel_test, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)
        deploy_src = (REPO_ROOT / "scripts/deploy_polymarket_live.py").read_text(encoding="utf-8")
        self.assertIn("SKIPPED_NO_HARVESTER_CODE_CHANGE", deploy_src)
        self.assertIn("should_restart_live_harvester", deploy_src)
        self.assertIn("should_restart_alpha124_shadow", deploy_src)
        self.assertIn("if (not _kill_switch_on) and should_restart_alpha124_shadow", deploy_src)
        self.assertIn("elif force or (s2_pre != 'active') or _safe_to_restart(st):", deploy_src)

        # Remote missing file (`None`) vs local sha256 fails closed for live code and skips for shadow tests
        base = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        new_live = dict(base)
        new_live["src/polymarket_research/polymarket_live_harvester.py"] = None
        self.assertTrue(deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, new_live, base))
        new_test = dict(base)
        new_test["tests/test_pcl097_deploy_shadow_no_harvester_restart.py"] = None
        self.assertFalse(deploy_mod.compute_harvester_code_changed(deploy_mod.DEPLOY_MANIFEST, new_test, base))

        for rel in ("scripts/deploy_polymarket_live.py", rel_test):
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), rel)

        cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, violations = PermissionGate(cfg).inspect_candidate_diff(
            changed_files=[
                "scripts/deploy_polymarket_live.py",
                rel_test,
                "POLICY_CHANGE_LEDGER.md",
                "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            ],
            diff_text="",
        )
        self.assertTrue(ok, violations)
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
