#!/usr/bin/env python3
"""PCL-121: Fail-closed R0 maker dead-book pre-filter when Gamma omits or nulls `volume24hr`."""

from __future__ import annotations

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


def _bk(tok: str, bid: float, ask: float, sz: float = 100.0, ts: float = 1_800_000_000.0) -> bsa.L2BookSnapshot:
    return bsa.L2BookSnapshot(
        token_id=tok,
        bids=[(bid, sz)],
        asks=[(ask, sz)],
        ts=ts,
    )


class TestPCL121R0NullVolume24hrPrefilter(unittest.TestCase):
    def test_01_skips_r0_maker_when_gamma_meta_omits_or_nulls_volume24hr(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = 1_800_000_000.0
            books = {"tok_ufc": _bk("tok_ufc", 0.57, 0.70, ts=now_ts), "tok_nba": _bk("tok_nba", 0.65, 0.77, ts=now_ts)}
            arena._cycle_meta_by_mid = {
                "7482954": {"id": "7482954", "question": "Will Alex Pereira win by KO or TKO?"},
                "7707522": {"id": "7707522", "question": "Spread: Bucks (-1.5)", "volume24hr": None},
            }

            c_ufc = {
                "track": "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                "market_id": "7482954",
                "condition_id": "0x" + ("1" * 64),
                "cluster_id": "R0_UFC:1485634",
                "token_id": "tok_ufc",
                "side": "NO",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "limit_px": 0.58,
                "entry_px": 0.98385,
                "shares": 45.64,
                "notional_usd": 44.90,
            }
            self.assertFalse(arena._route_r0_candidate(c_ufc, books=books, now_ts=now_ts))
            tr_26 = arena.state["tracks"]["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"]
            self.assertEqual(tr_26["r0_tape_diag"]["ZERO_VOL_PREFILTER_SKIP"], 1)
            self.assertEqual(tr_26["signals_seen"], 0)
            self.assertEqual(len(tr_26["resting_quotes"]), 0)

            c_nba = {
                "track": "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
                "market_id": "7707522",
                "condition_id": "0x" + ("2" * 64),
                "cluster_id": "R0_MLSPR:1472349",
                "token_id": "tok_nba",
                "side": "NO",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "limit_px": 0.66,
                "entry_px": 0.97245,
                "shares": 46.27,
                "notional_usd": 45.00,
            }
            self.assertFalse(arena._route_r0_candidate(c_nba, books=books, now_ts=now_ts))
            tr_19 = arena.state["tracks"]["R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"]
            self.assertEqual(tr_19["r0_tape_diag"]["ZERO_VOL_PREFILTER_SKIP"], 1)
            self.assertEqual(tr_19["signals_seen"], 0)
            self.assertEqual(len(tr_19["resting_quotes"]), 0)

    def test_02_allows_liquid_gamma_market_and_explicit_null_on_cand_skips(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_ts = 1_800_000_000.0
            books = {"tok_liq": _bk("tok_liq", 0.57, 0.62, ts=now_ts)}
            arena._cycle_meta_by_mid = {
                "9000001": {"id": "9000001", "volume24hr": 250.0},
            }
            r0_tid = "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"
            c_null = {
                "track": r0_tid,
                "market_id": "9999999",
                "condition_id": "0x" + ("3" * 64),
                "cluster_id": "R0_MLSPR:null",
                "token_id": "tok_liq",
                "side": "NO",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "limit_px": 0.58,
                "entry_px": 0.97,
                "shares": 20.0,
                "notional_usd": 19.4,
                "volume24hr": None,
            }
            self.assertFalse(arena._route_r0_candidate(c_null, books=books, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"][r0_tid]["r0_tape_diag"]["ZERO_VOL_PREFILTER_SKIP"], 1)

            c_liq = dict(c_null)
            c_liq.pop("volume24hr")
            c_liq["market_id"] = "9000001"
            c_liq["cluster_id"] = "R0_MLSPR:liq"
            self.assertTrue(arena._route_r0_candidate(c_liq, books=books, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"][r0_tid]["signals_seen"], 1)
            self.assertEqual(len(arena.state["tracks"][r0_tid]["resting_quotes"]), 1)

    def test_03_manifest_pure_lf_and_ledger_parity(self) -> None:
        rel = "tests/test_pcl121_r0_null_volume24hr_prefilter.py"
        self.assertIn(rel, DEPLOY_MANIFEST)
        self.assertIn(rel, LOCAL_DEPLOYED_MODELS_QA_GATE)
        for p_rel in (
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ):
            self.assertNotIn(b"\r\n", (REPO_ROOT / p_rel).read_bytes(), f"CRLF found in {p_rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
