"""
Unit tests verifying Owner Manual-Graduation-Only lock across all 3 defense-in-depth triggers:
  1. `manual_graduation_only=True` parameter / `--manual-graduation-only` CLI flag
  2. `data/polymarket/MANUAL_GRADUATION_ONLY` sentinel file
  3. `"manual_graduation_only": true` in `auto_grad_config_overlay.json`

Ensures ZERO auto-promotion or canary auto-scale-up occurs even when a Barbell track clears
every statistical gate, while reports still update and `READY_AWAITING_OWNER_DECISION` is logged.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.auto_graduate_shadow_winners as ag


def _make_ready_barbell_state(now_ts: float) -> dict:
    trades = []
    for i in range(24):
        trades.append({
            "cluster_id": f"LADDER:BTC:2026-12-{i + 1:02d}",
            "market_id": f"m_{i}",
            "opened_ts": now_ts - 86400.0 * (30 - i),
            "closed_ts": now_ts - 86400.0 * (29 - i),
            "realized_pnl_usd": 12.0,
            "realized_pnl_15x_usd": 10.5,
            "p_model": 0.85,
            "entry_px": 0.72,
            "outcome": 1,
        })
    return {
        "schema": "dominus_barbell_shadow_v1",
        "started_ts": now_ts - 86400.0 * 30,
        "updated_ts": now_ts - 60.0,
        "nav_usd": 1000.0,
        "tracks": {
            "T4B_STRIKE_LADDER_CONVEXITY_RV": {
                "closed_trades": trades,
                "open_positions": {},
                "resting_quotes": {},
            }
        },
    }


class TestManualGraduationOnlyGate(unittest.TestCase):
    def _setup_env(self, root: Path, now_ts: float) -> tuple[Path, Path, Path, Path]:
        lab_dir = root / "shadow_rewards_lab"
        prod_dir = root / "polymarket"
        bb_dir = root / "barbell_shadow_arena"
        lab_dir.mkdir(parents=True)
        prod_dir.mkdir(parents=True)
        bb_dir.mkdir(parents=True)
        cfg_p = root / "polymarket_strategy_and_risk.json"
        raw_cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # Hermetically start from unpromoted state to prove MANUAL_GRADUATION_ONLY blocks unattended auto-mutation.
        raw_cfg.setdefault("riskless_boxes", {})["enable_barbell_graduated_live"] = False
        raw_cfg["riskless_boxes"]["barbell_graduated_tracks"] = []
        cfg_p.write_text(json.dumps(raw_cfg, indent=2) + "\n", encoding="utf-8")
        bb_p = bb_dir / "barbell_shadow_state.json"
        bb_p.write_text(json.dumps(_make_ready_barbell_state(now_ts)), encoding="utf-8")
        (prod_dir / "live_harvester_state.json").write_text(
            json.dumps({"live_bankroll": 211.71, "total_account_equity": 211.71, "closed_positions": []}),
            encoding="utf-8",
        )
        return lab_dir, prod_dir, cfg_p, bb_p

    def _assert_blocked_cleanly(self, res: dict, prod_dir: Path, cfg_p: Path, lab_dir: Path) -> None:
        self.assertEqual(res["status"], "MANUAL_GRADUATION_ONLY_REPORT_ONLY")
        self.assertTrue(res["manual_graduation_only"])
        self.assertEqual(res["report_summary"]["barbell_ready_tracks"], ["T4B_STRIKE_LADDER_CONVEXITY_RV"])
        actions = [a.get("action") for a in res["actions"]]
        self.assertIn("READY_AWAITING_OWNER_DECISION", actions)
        self.assertNotIn("GRADUATED_CANARY", actions)
        self.assertNotIn("GRADUATED", actions)
        cfg_after = json.loads(cfg_p.read_text(encoding="utf-8"))
        self.assertFalse(cfg_after["riskless_boxes"]["enable_barbell_graduated_live"])
        self.assertEqual(cfg_after["riskless_boxes"]["barbell_graduated_tracks"], [])
        ov_p = prod_dir / "auto_grad_config_overlay.json"
        if ov_p.exists():
            ov = json.loads(ov_p.read_text(encoding="utf-8"))
            self.assertNotIn("riskless_boxes.enable_barbell_graduated_live", ov.get("set_deltas") or {})
        self.assertTrue((lab_dir / "GRADUATION_REPORT.json").exists())
        self.assertTrue((lab_dir / "UNIFIED_STATUS_AND_TOURNAMENTS.md").exists())

    def test_1_cli_flag_blocks_auto_promotion(self) -> None:
        now_ts = 1796406000.0
        with tempfile.TemporaryDirectory() as td:
            lab_dir, prod_dir, cfg_p, bb_p = self._setup_env(Path(td), now_ts)
            res = ag.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                barbell_state_path=bb_p,
                apply=True,
                manual_graduation_only=True,
                now_ts=now_ts,
            )
            self._assert_blocked_cleanly(res, prod_dir, cfg_p, lab_dir)
            self.assertIn("CLI_MANUAL_GRADUATION_ONLY", res["manual_graduation_reasons"])

    def test_2_sentinel_file_blocks_auto_promotion(self) -> None:
        now_ts = 1796406000.0
        with tempfile.TemporaryDirectory() as td:
            lab_dir, prod_dir, cfg_p, bb_p = self._setup_env(Path(td), now_ts)
            (prod_dir / "MANUAL_GRADUATION_ONLY").write_text("Owner decides.\n", encoding="utf-8")
            res = ag.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                barbell_state_path=bb_p,
                apply=True,
                manual_graduation_only=False,
                now_ts=now_ts,
            )
            self._assert_blocked_cleanly(res, prod_dir, cfg_p, lab_dir)
            self.assertTrue(any(r.startswith("SENTINEL_FILE:") for r in res["manual_graduation_reasons"]))

    def test_3_overlay_flag_blocks_auto_promotion(self) -> None:
        now_ts = 1796406000.0
        with tempfile.TemporaryDirectory() as td:
            lab_dir, prod_dir, cfg_p, bb_p = self._setup_env(Path(td), now_ts)
            (prod_dir / "auto_grad_config_overlay.json").write_text(
                json.dumps({"schema": "dominus_auto_grad_config_overlay_v1", "manual_graduation_only": True, "set_deltas": {}}),
                encoding="utf-8",
            )
            res = ag.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                barbell_state_path=bb_p,
                apply=True,
                manual_graduation_only=False,
                now_ts=now_ts,
            )
            self._assert_blocked_cleanly(res, prod_dir, cfg_p, lab_dir)
            self.assertIn("OVERLAY_MANUAL_GRADUATION_ONLY", res["manual_graduation_reasons"])


if __name__ == "__main__":
    unittest.main()
