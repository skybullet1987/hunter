#!/usr/bin/env python3
"""PCL-118: Sub-12h and missing-book fair-prob parity continuity for held T2C & T2E live positions."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _load_barbell_live_fair_probs_catalog,
    _resolve_live_fair_prob_for_track,
)


class TestPCL118T2CT2ESub12hFairProbParity(unittest.TestCase):
    def test_01_t2c_sub12h_continuity_isolates_from_t4c_without_entries(self) -> None:
        now_ts = datetime(2026, 12, 9, 15, 39, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({
                    "active_positions": {
                        "GTRN_7537870": {"market_id": "7537870", "token_id": "NT_ETH_1600"},
                        "GTRN_DISP": {"market_id": "M_DISP_2C", "token_id": "NT_DISP"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))

            deribit_snap = {
                "ETH": {
                    "spot": 1538.0,
                    "options": [
                        (0.056, 1450.0, 0.90),
                        (0.056, 1550.0, 0.85),
                        (0.056, 1600.0, 0.88),
                    ],
                }
            }
            for mid_c, uma_st in (("7537870", ""), ("7537999", ""), ("M_DISP_2C", "disputed")):
                m_c = {
                    "id": mid_c,
                    "question": "Will the price of Ethereum be above $1,600 on December 9?",
                    "clobTokenIds": '["YT_ETH_1600", "NT_ETH_1600"]',
                    "outcomes": '["Yes", "No"]',
                    "endDate": "2026-12-09T17:00:00Z",
                    "volumeNum": 27000.0,
                    "umaResolutionStatus": uma_st,
                }
                ok_2c = arena._eval_t2c_iv_and_t3a_market(
                    m_c, eid="1500001", books={}, deribit_snap=deribit_snap, hrrr_max_c={}, now_ts=now_ts
                )
                if mid_c == "7537870":
                    self.assertTrue(ok_2c)
                    # Also run T4C on the same sub-12h market to prove multi-track isolation
                    arena._eval_t4c_midrange_deribit_market(
                        m_c, eid="1500001", books={}, deribit_snap=deribit_snap, now_ts=now_ts
                    )
                elif mid_c == "7537999":
                    self.assertFalse(ok_2c)

            self.assertEqual(emitted, [])
            self.assertEqual(arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["open_positions"], {})
            self.assertIn("7537870", arena._live_fair_probs_by_track)
            self.assertIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", arena._live_fair_probs_by_track["7537870"])
            self.assertIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", arena._live_fair_probs_by_track["7537870"])
            self.assertNotIn("7537999", arena._live_fair_probs_cache)
            self.assertNotIn("M_DISP_2C", arena._live_fair_probs_cache)

            arena._persist_live_fair_probs(now_ts)
            cat = _load_barbell_live_fair_probs_catalog(
                now_ts, primary_path=arena.fair_probs_path, max_age_sec=300.0
            )
            res_2c = _resolve_live_fair_prob_for_track(cat, "7537870", "T2C_DERIBIT_IV_AND_MACRO_LADDERS")
            res_4c = _resolve_live_fair_prob_for_track(cat, "7537870", "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            self.assertIsNotNone(res_2c)
            self.assertIsNotNone(res_4c)
            self.assertLess(res_2c[0], 0.5)
            self.assertLess(res_4c[0], 0.5)

    def test_02_t2e_sub12h_and_missing_book_continuity_zero_entries(self) -> None:
        now_ts = datetime(2026, 12, 11, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            st_path.write_text(
                json.dumps({
                    "active_positions": {
                        "GTRN_7591699": {"market_id": "7591699", "token_id": "NT_XAU_3600"},
                        "GTRN_DISP_2E": {"market_id": "M_DISP_2E", "token_id": "NT_DISP_2E"},
                    }
                }),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, live_state_path=st_path)
            emitted = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))

            eq_snap = {"XAU": {"spot": 3800.0, "vol_annual": 0.33}}
            for mid_e, uma_st in (("7591699", ""), ("7591999", ""), ("M_DISP_2E", "disputed")):
                m_e = {
                    "id": mid_e,
                    "question": "Will Gold (XAUUSD) hit (LOW) $3,600 Week of December 7 2026?",
                    "clobTokenIds": '["YT_XAU_3600", "NT_XAU_3600"]',
                    "outcomes": '["Yes", "No"]',
                    "endDate": "2026-12-11T21:00:00Z",  # 5h remaining (< 0.5d)
                    "volumeNum": 15000.0,
                    "umaResolutionStatus": uma_st,
                }
                arena._eval_t2e_equity_market(
                    m_e, eid="1500002", books={}, equity_vol_snap=eq_snap, now_ts=now_ts
                )

            self.assertEqual(emitted, [])
            self.assertEqual(arena.state["tracks"]["T2E_EQUITY_COMMODITY_IV_NO"]["open_positions"], {})
            self.assertIn("7591699", arena._live_fair_probs_cache)
            rec = arena._live_fair_probs_cache["7591699"]
            self.assertEqual(rec["track_id"], "T2E_EQUITY_COMMODITY_IV_NO")
            self.assertLess(rec["p_yes"], 0.15)
            self.assertNotIn("7591999", arena._live_fair_probs_cache)
            self.assertNotIn("M_DISP_2E", arena._live_fair_probs_cache)

    def test_03_manifest_pure_lf_ledgers_and_permission_gate(self) -> None:
        self.assertIn("tests/test_pcl118_t2c_t2e_sub12h_fair_prob_parity.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl118_t2c_t2e_sub12h_fair_prob_parity.py", LOCAL_DEPLOYED_MODELS_QA_GATE)
        touched = [
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl118_t2c_t2e_sub12h_fair_prob_parity.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF detected in {rel}")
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
