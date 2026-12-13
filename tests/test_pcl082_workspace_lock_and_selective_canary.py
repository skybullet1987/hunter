#!/usr/bin/env python3
"""PCL-082: Shared atomic workspace deploy lock & selective R0/Barbell auto-canary regression tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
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
import scripts.workspace_lock as wl  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


def _seed_selective_env(td: Path, overlay_doc: dict, *, live_risk_halt: bool = False) -> dict:
    lab = td / "lab"
    prod = td / "prod"
    lab.mkdir(parents=True, exist_ok=True)
    prod.mkdir(parents=True, exist_ok=True)
    (td / "backups").mkdir(parents=True, exist_ok=True)
    base_cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    base_cfg.setdefault("riskless_boxes", {})["single_leg_post_clinch_only_mode"] = False
    cfg_p = td / "polymarket_strategy_and_risk.json"
    cfg_p.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
    ov_p = prod / "auto_grad_config_overlay.json"
    ov_p.write_text(json.dumps(overlay_doc, indent=2) + "\n", encoding="utf-8")
    (prod / "live_harvester_state.json").write_text(
        json.dumps({"risk_halt": live_risk_halt, "closed_positions": []}),
        encoding="utf-8",
    )
    bb_p = td / "barbell_shadow_state.json"
    bb_p.write_text(json.dumps({"updated_ts": 1_800_000_000.0, "tracks": {}}), encoding="utf-8")
    return {
        "kwargs": {
            "lab_dir": lab,
            "prod_data_dir": prod,
            "strategy_config_path": cfg_p,
            "barbell_state_path": bb_p,
            "directional_db_path": td / "nonexistent_dir.db",
            "master_stop_paths": (),
        },
        "overlay_path": ov_p,
        "prod_data_dir": prod,
    }


def _fake_bb_eval(ready_tracks: list[str]) -> dict:
    tracks = {}
    for tid in ready_tracks:
        tracks[tid] = {
            "status": "READY_FOR_LIVE_GRADUATION",
            "promotion_manifest": {
                "live_sleeve": f"BARBELL_{tid[:12]}",
                "canary_nav_pct": 0.045,  # intentionally above 0.025/0.030 caps to verify clamping!
                "scaled_nav_pct": 0.055,
            },
        }
    return {"status": "READY", "stale": False, "ready_tracks": list(ready_tracks), "tracks": tracks}


class TestPCL082WorkspaceLockAndSelectiveCanary(unittest.TestCase):
    def test_01_workspace_lock_acquire_contention_reentrant_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "workspace_deploy.lock"
            self.assertFalse(wl.inspect_workspace_lock(lp)["locked"])

            with wl.workspace_deploy_lock(owner="profit-orch", reason="test", lock_path=lp, wait_sec=0.1) as rec:
                self.assertFalse(rec["reentrant"])
                st = wl.inspect_workspace_lock(lp)
                self.assertTrue(st["locked"])
                self.assertEqual(st["holder"]["owner"], "profit-orch")

                # Re-entrant call inside same env succeeds without stealing ownership
                inner = wl.acquire_workspace_lock(owner="deploy", lock_path=lp, wait_sec=0.0)
                self.assertTrue(inner["reentrant"])
                self.assertEqual(inner["owner_id"], rec["owner_id"])

                # Foreign caller (no matching env key) raises WorkspaceLockBusyError
                saved = os.environ.pop(wl.LOCK_OWNER_ENV_KEY, None)
                try:
                    with self.assertRaises(wl.WorkspaceLockBusyError):
                        wl.acquire_workspace_lock(owner="other-agent", lock_path=lp, wait_sec=0.05, poll_interval_sec=0.02)
                    # Mismatched release must NOT remove live lock
                    rel_bad = wl.release_workspace_lock(owner="other-agent", lock_path=lp)
                    self.assertFalse(rel_bad["released"])
                    self.assertEqual(rel_bad["reason"], "OWNER_MISMATCH")
                finally:
                    if saved is not None:
                        os.environ[wl.LOCK_OWNER_ENV_KEY] = saved

            # Released cleanly on context exit
            self.assertFalse(lp.exists())
            self.assertFalse(wl.inspect_workspace_lock(lp)["locked"])

    def test_02_workspace_lock_reclaims_expired_and_dead_pid_and_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "workspace_deploy.lock"
            # 1. Expired TTL lock
            past = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
            lp.write_text(json.dumps({
                "owner": "crashed", "owner_id": "crashed-1", "pid": os.getpid(),
                "hostname": socket.gethostname(), "expires_at_utc": past,
            }), encoding="utf-8")
            self.assertTrue(wl.inspect_workspace_lock(lp)["stale"])
            rec = wl.acquire_workspace_lock(owner="fresh", lock_path=lp, wait_sec=0.1)
            self.assertTrue(rec["reclaimed_stale"])
            self.assertEqual(rec["owner"], "fresh")
            wl.release_workspace_lock(owner_id=rec["owner_id"], lock_path=lp)

            # 2. Dead local PID lock (future TTL)
            future = (datetime.now(timezone.utc) + timedelta(seconds=600)).isoformat()
            lp.write_text(json.dumps({
                "owner": "dead-proc", "owner_id": "dead-999999", "pid": 999999,
                "hostname": socket.gethostname(), "expires_at_utc": future,
            }), encoding="utf-8")
            with mock.patch.object(wl, "_is_pid_alive", return_value=False):
                rec2 = wl.acquire_workspace_lock(owner="fresh2", lock_path=lp, wait_sec=0.1)
                self.assertTrue(rec2["reclaimed_stale"])
            wl.release_workspace_lock(owner_id=rec2["owner_id"], lock_path=lp)

            # 3. Old 0-byte corrupt lock file
            lp.write_bytes(b"")
            old_t = datetime.now(timezone.utc).timestamp() - 10.0
            os.utime(lp, (old_t, old_t))
            rec3 = wl.acquire_workspace_lock(owner="fresh3", lock_path=lp, wait_sec=0.1)
            self.assertTrue(rec3["reclaimed_stale"])
            wl.release_workspace_lock(owner_id=rec3["owner_id"], lock_path=lp)

    def test_03_selective_canary_default_off_r0_only_and_barbell_caps(self) -> None:
        now_f = 1_800_000_000.0
        fake_eval = _fake_bb_eval([
            "R0_16_CROSS_DATE_BOX",
            "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "T4H_KALSHI_ORACLE_LAG",  # in PAUSED_LIVE_SHADOW_TRACKS -> must be skipped!
        ])
        unpaused_t6d = (bsa.PAUSED_LIVE_SHADOW_TRACKS | {"T4H_KALSHI_ORACLE_LAG"}) - {"T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"}

        # A) Default manual_graduation_only=True with both selective flags omitted/False -> blocks ALL
        with tempfile.TemporaryDirectory() as td:
            env_a = _seed_selective_env(Path(td), {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "manual_graduation_only": True,
                "domain_a_frozen": True,
                "set_deltas": {"riskless_boxes.enable_domain_b_rebate_maker_live": False},
            })
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_t6d),
            ):
                res_a = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env_a["kwargs"])
            self.assertEqual(res_a["status"], "MANUAL_GRADUATION_ONLY_REPORT_ONLY")
            self.assertEqual(res_a["selective_auto_canary"]["promoted_this_cycle"], [])
            self.assertFalse(any(a.get("action") == "GRADUATED_CANARY" for a in res_a["actions"]))

        # B) allow_r0_tournament_auto_canary=True -> promotes ONLY R0_16 capped at <= 0.025; leaves T6D awaiting owner!
        with tempfile.TemporaryDirectory() as td:
            env_b = _seed_selective_env(Path(td), {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "manual_graduation_only": True,
                "domain_a_frozen": True,
                "allow_r0_tournament_auto_canary": True,
                "set_deltas": {
                    "riskless_boxes.enable_domain_b_rebate_maker_live": False,
                    "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": False,
                },
            })
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_t6d),
            ):
                res_b = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env_b["kwargs"])
            self.assertEqual(res_b["status"], "APPLIED")
            self.assertEqual(res_b["selective_auto_canary"]["promoted_this_cycle"], ["R0_16_CROSS_DATE_BOX"])
            self.assertIn("T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", res_b["selective_auto_canary"]["awaiting_owner_tracks"])
            ov_b = json.loads(env_b["overlay_path"].read_text(encoding="utf-8"))
            self.assertTrue(ov_b["manual_graduation_only"])
            self.assertTrue(ov_b["domain_a_frozen"])
            self.assertFalse(ov_b["set_deltas"]["riskless_boxes.enable_domain_b_rebate_maker_live"])
            self.assertFalse(ov_b["set_deltas"]["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"])
            self.assertIn("R0_16_CROSS_DATE_BOX", ov_b["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertNotIn("T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", ov_b["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertLessEqual(
                ov_b["set_deltas"]["riskless_boxes.barbell_track_nav_pct_overrides"]["R0_16_CROSS_DATE_BOX"],
                0.025,
            )

        # C) allow_barbell_auto_canary=True -> promotes R0_16 (<=0.025) & T6D (<=0.030); STILL blocks S4A & paused T4H!
        with tempfile.TemporaryDirectory() as td:
            env_c = _seed_selective_env(Path(td), {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "manual_graduation_only": True,
                "domain_a_frozen": True,
                "allow_barbell_auto_canary": True,
                "set_deltas": {"riskless_boxes.enable_domain_b_rebate_maker_live": False},
            })
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_t6d),
            ):
                res_c = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env_c["kwargs"])
            self.assertEqual(
                set(res_c["selective_auto_canary"]["promoted_this_cycle"]),
                {"R0_16_CROSS_DATE_BOX", "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"},
            )
            ov_c = json.loads(env_c["overlay_path"].read_text(encoding="utf-8"))
            pcts = ov_c["set_deltas"]["riskless_boxes.barbell_track_nav_pct_overrides"]
            self.assertAlmostEqual(pcts["R0_16_CROSS_DATE_BOX"], 0.025, places=4)
            self.assertAlmostEqual(pcts["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"], 0.030, places=4)
            self.assertNotIn("S4A_DISPUTED_COMPLETE_SET_MERGE", ov_c["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertNotIn("T4H_KALSHI_ORACLE_LAG", ov_c["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])

        # D) Sentinel file & CLI manual_graduation_only & live risk_halt ALWAYS override selective canary!
        for mode in ("sentinel", "cli", "risk_halt"):
            with tempfile.TemporaryDirectory() as td:
                env_d = _seed_selective_env(
                    Path(td),
                    {
                        "schema": "dominus_auto_grad_config_overlay_v1",
                        "manual_graduation_only": True,
                        "allow_r0_tournament_auto_canary": True,
                        "allow_barbell_auto_canary": True,
                    },
                    live_risk_halt=(mode == "risk_halt"),
                )
                if mode == "sentinel":
                    (env_d["prod_data_dir"] / "MANUAL_GRADUATION_ONLY").write_text("STOP\n", encoding="utf-8")
                with (
                    mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                    mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_t6d),
                ):
                    res_d = ag.run_auto_graduation_cycle(
                        apply=True,
                        now_ts=now_f,
                        manual_graduation_only=(mode == "cli"),
                        **env_d["kwargs"],
                    )
                self.assertEqual(res_d["selective_auto_canary"]["promoted_this_cycle"], [], mode)

    def test_04_pure_lf_ledger_parity_skill_and_permission_gate(self) -> None:
        touched = [
            "scripts/workspace_lock.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/auto_graduate_shadow_winners.py",
            "tests/test_pcl082_workspace_lock_and_selective_canary.py",
            ".agents/skills/tournament-master/SKILL.md",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), rel)
            self.assertNotIn(b"\r\n", p.read_bytes(), f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, reasons = PermissionGate(cfg).inspect_candidate_diff(changed_files=touched, diff_text="")
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
