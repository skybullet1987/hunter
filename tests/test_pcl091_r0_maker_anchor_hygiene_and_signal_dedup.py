#!/usr/bin/env python3
"""PCL-091: Wave-6 Pure-R0 shadow funnel hygiene — stub-anchor ask-gap filter, 2c-8c queue-optimal bid step-up, and per-UTC-day signals_seen deduplication tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.deploy_polymarket_live as dpl  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import evaluate_r0_multi_leg_box  # noqa: E402


def _bk(tok: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _leg(
    mid: str,
    tok: str,
    bk: L2BookSnapshot,
    *,
    side: str = "NO",
    fees_enabled: bool = True,
    fee_type: str = "sports_fees_v3",
    now_ts: float = 1_800_000_000.0,
) -> dict:
    return {
        "market_id": mid,
        "condition_id": f"0x{mid}",
        "event_id": "ev_r0_91",
        "question": f"Market {mid}",
        "side": side,
        "token_id": tok,
        "book": bk,
        "fees_enabled": fees_enabled,
        "fee_type": fee_type,
        "category": "sports",
        "neg_risk": False,
        "order_version": 2,
        "end_ts": now_ts + 7200.0,
        "tte_days": 0.2,
    }


class TestPcl091R0MakerAnchorHygieneAndSignalDedup(unittest.TestCase):
    def test_01_filters_unfillable_hollow_stub_anchors_while_preserving_ufc_r0_26(self) -> None:
        # Exact reproduction of Flyers (-3.5) NO ($0.50 / $0.97) + Flyers ML YES ($0.43 / $0.44):
        # max_px_a = 0.985 - 0.4527 = 0.5323 -> best_ask (0.97) - max_px_a (0.5323) = 0.4377 > 0.12 -> REJECTED!
        bk_nhl_stub = _bk("tok_nhl_stub", 0.50, 0.97, sz=100.0)
        bk_nhl_ml = _bk("tok_nhl_ml", 0.43, 0.44, sz=500.0)

        cand_r19 = evaluate_r0_multi_leg_box(
            track_id="R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
            sub_engine="US_SPORTS_ML_SPREAD",
            cluster_id="R0_MLSPR:1365050",
            factor_key="R0_MLSPR:1365050",
            event_id="1365050",
            legs_spec=[
                _leg("7660521", "tok_nhl_stub", bk_nhl_stub, side="NO"),
                _leg("6966530", "tok_nhl_ml", bk_nhl_ml, side="YES"),
            ],
        )
        self.assertIsNone(cand_r19)

        # Identical wide method-of-victory book on `R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE` remains allowed (PCL-089)!
        cand_r26 = evaluate_r0_multi_leg_box(
            track_id="R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            sub_engine="UFC_METHOD_SUBSET_FIGHTER_ML",
            cluster_id="R0_UFC:1485634",
            factor_key="R0_UFC:1485634",
            event_id="1485634",
            legs_spec=[
                _leg("7482954", "tok_nhl_stub", bk_nhl_stub, side="NO"),
                _leg("7482950", "tok_nhl_ml", bk_nhl_ml, side="YES"),
            ],
        )
        self.assertIsNotNone(cand_r26)
        assert cand_r26 is not None
        self.assertEqual(cand_r26["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertAlmostEqual(cand_r26["limit_px"], 0.51, places=4)

    def test_02_steps_bid_up_toward_max_px_a_on_fillable_tight_spread_books(self) -> None:
        # 6c spread anchor (0.43 / 0.49, 0% fee) + tight hedge (0.48 / 0.49, 0% fee -> h_eff ~ 0.4915):
        # Old behavior stopped at best_bid + 1 tick = 0.44 (leaving 4c+ of unused queue room).
        # PCL-091 steps up toward min(0.49 - 0.01, 0.988 - 0.4915) = 0.48 while keeping box_eff <= 0.988 < 0.992!
        bk_anchor = _bk("tok_a", 0.43, 0.49, sz=400.0)
        bk_hedge = _bk("tok_h", 0.48, 0.49, sz=400.0)
        cand = evaluate_r0_multi_leg_box(
            track_id="R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
            sub_engine="NEGRISK_2LEG_NO_BOX",
            cluster_id="R0_NR2NO:ev1",
            factor_key="R0_NR2NO:ev1",
            event_id="ev1",
            legs_spec=[
                _leg("m_a", "tok_a", bk_anchor, side="NO", fees_enabled=False, fee_type="zero_fees"),
                _leg("m_h", "tok_h", bk_hedge, side="NO", fees_enabled=False, fee_type="zero_fees"),
            ],
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertEqual(cand["market_id"], "m_a")
        self.assertGreaterEqual(cand["limit_px"], 0.48 - 1e-9)
        self.assertLessEqual(cand["entry_px"], 0.988 + 1e-6)
        self.assertLess(cand["entry_px_15x"], 0.9985)

    def test_03_l2_depth_walk_clamps_stepped_bid_safely_without_dropping_candidate(self) -> None:
        # Hedge book has thin L1 ($0.49 x 5sh) and deeper L2 ($0.50 x 300sh, inside +1.5c hedge sweep band),
        # so initial L1 step (0.50) pushes L2 box cost to ~1.0004 > 0.992; L2 step-down clamp snaps back to 0.49!
        bk_anchor = _bk("tok_a2", 0.49, 0.53, sz=400.0)
        bk_hedge_layered = L2BookSnapshot(
            token_id="tok_h2",
            bids=[(0.48, 300.0)],
            asks=[(0.49, 5.0), (0.50, 300.0)],
            ts=1_800_000_000.0,
        )
        cand = evaluate_r0_multi_leg_box(
            track_id="R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
            sub_engine="NEGRISK_2LEG_NO_BOX",
            cluster_id="R0_NR2NO:ev2",
            factor_key="R0_NR2NO:ev2",
            event_id="ev2",
            legs_spec=[
                _leg("m_a2", "tok_a2", bk_anchor, side="NO", fees_enabled=False, fee_type="zero_fees"),
                _leg("m_h2", "tok_h2", bk_hedge_layered, side="NO", fees_enabled=False, fee_type="zero_fees"),
            ],
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertAlmostEqual(cand["limit_px"], 0.49, places=4)
        self.assertLessEqual(cand["entry_px"], 0.992 + 1e-6)
        self.assertLess(cand["entry_px_15x"], 0.9985)

    def test_04_deduplicates_r0_signals_seen_across_15m_ttl_renewals_and_resets_next_utc_day(self) -> None:
        t0 = datetime(2026, 12, 7, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=())
            tid = "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"
            books = {
                "tok_a": _bk("tok_a", 0.44, 0.50, ts=t0),
                "tok_h": _bk("tok_h", 0.47, 0.48, ts=t0),
            }
            cand = {
                "track": tid,
                "track_id": tid,
                "r0_structure": "MULTI_LEG_BOX",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "cluster_id": "R0_MLSPR:ev99",
                "factor_key": "R0_MLSPR:ev99",
                "market_id": "mkt_99",
                "side": "NO",
                "token_id": "tok_a",
                "limit_px": 0.48,
                "entry_px": 0.96,
                "shares": 20.0,
                "notional_usd": 19.2,
                "quote_ttl_sec": 900.0,
                "max_box_cost_net": 0.985,
                "hedge_leg": {"market_id": "mkt_h", "token_id": "tok_h", "side": "YES", "fee_rate": 0.0, "fee_exponent": 1.0},
                "legs": [
                    {"market_id": "mkt_99", "token_id": "tok_a", "side": "NO"},
                    {"market_id": "mkt_h", "token_id": "tok_h", "side": "YES", "fee_rate": 0.0, "fee_exponent": 1.0},
                ],
            }

            # Initial post -> signals_seen == 1, ttl_renewals == 0
            self.assertTrue(arena._route_r0_candidate(cand, books=books, now_ts=t0))
            tr = arena.state["tracks"][tid]
            self.assertEqual(tr["signals_seen"], 1)
            self.assertEqual(tr.get("ttl_renewals", 0), 0)

            # Expire quote after 901s (> 900s TTL), then re-post on same UTC day -> signals_seen stays 1, ttl_renewals == 1!
            arena._process_resting_quotes(books, t0 + 901.0)
            self.assertEqual(len(tr["resting_quotes"]), 0)
            self.assertTrue(arena._route_r0_candidate(cand, books=books, now_ts=t0 + 905.0))
            self.assertEqual(tr["signals_seen"], 1)
            self.assertEqual(tr["ttl_renewals"], 1)

            # Next UTC day (+24h) -> expires and counts once for the new UTC day (signals_seen == 2)
            t_next_day = t0 + 86400.0 + 1000.0
            arena._process_resting_quotes(books, t_next_day)
            self.assertTrue(arena._route_r0_candidate(cand, books=books, now_ts=t_next_day + 5.0))
            self.assertEqual(tr["signals_seen"], 2)

    def test_05_manifest_registration_pure_lf_and_ledger_parity(self) -> None:
        rel_self = "tests/test_pcl091_r0_maker_anchor_hygiene_and_signal_dedup.py"
        self.assertIn(rel_self, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel_self, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for rel in (
            rel_self,
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
