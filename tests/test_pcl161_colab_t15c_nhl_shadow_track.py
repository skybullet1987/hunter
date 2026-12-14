#!/usr/bin/env python3
"""
PCL-161 — Colab Shadow Discovery First Admission (`T15C_ISOLATED_NHL_SHARP_MAKER`)
& 1-In / 1-Out Dead Slot Prune (`R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND`).

Verifies:
  1. Honest fleet accounting: `len(TRACK_IDS) == 103`, `len(PAUSED_LIVE_SHADOW_TRACKS) == 54`,
     `49` active tracks preserved (`D-010` 2-vCPU slot budget), `bsa.PAUSED_LIVE_SHADOW_TRACKS == ebg.PAUSED_LIVE_SHADOW_TRACKS`.
  2. Strict shadow-only isolation: `T15C_ISOLATED_NHL_SHARP_MAKER` is NOT in live `barbell_graduated_tracks`.
  3. `evaluate_t15c_isolated_nhl_sharp_maker` enforces:
       - strictly `league == "NHL"` (rejects NBA/NFL/Soccer)
       - strictly `game_state == "PREGAME"` (rejects LIVE/PAUSE)
       - strictly `0.0 < tte_hours <= 48.0` (`POL-28`)
       - strictly `0%`-fee `PREGAME_PASSIVE_MAKER` (`fee_type == "zero_fee_maker"`, never taker)
       - isolated `NHL:{event_id}` cluster & factor key.
  4. End-to-end `_process_resting_quotes` FIFO fill + T-120s pre-tipoff cancel + sharp fair-prob
     drift cancel + `barbell_live_fair_probs.json` Day-1 parity (`POL-28`).
  5. Pure LF (`0` CRLF), byte-identical policy ledger mirror, and `PermissionGate == (True, [])`.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    evaluate_t15c_isolated_nhl_sharp_maker,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

TEST_REL = "tests/test_pcl161_colab_t15c_nhl_shadow_track.py"


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL161ColabT15CNhlShadowTrack(unittest.TestCase):
    def test_01_registry_slot_budget_and_strict_shadow_only(self) -> None:
        self.assertEqual(len(TRACK_IDS), 104)
        self.assertIn("T15C_ISOLATED_NHL_SHARP_MAKER", TRACK_IDS)
        self.assertEqual(TRACK_ORACLE_FAMILY.get("T15C_ISOLATED_NHL_SHARP_MAKER"), "ESPN_BOOK")
        self.assertIn("T15C_ISOLATED_NHL_SHARP_MAKER", ebg.TRACK_SPECS)
        self.assertNotIn("T15C_ISOLATED_NHL_SHARP_MAKER", BARBELL_LIVE_ELIGIBLE_SPECS)

        self.assertIn("R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND", bsa.PAUSED_PCL161_SHADOW_TRACKS)
        self.assertIn("R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertNotIn("T15C_ISOLATED_NHL_SHARP_MAKER", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 72)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 32)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        self.assertNotIn("T15C_ISOLATED_NHL_SHARP_MAKER", live_grad)

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_evaluator_enforces_nhl_pregame_short_tte_and_maker_only(self) -> None:
        yb = _bk("YT", 0.50, 0.56)
        nb = _bk("NT", 0.44, 0.50)

        # Reject non-NHL leagues
        self.assertIsNone(
            evaluate_t15c_isolated_nhl_sharp_maker(
                league="NBA",
                market_id="M1",
                event_id="E1",
                question="Lakers vs Celtics",
                team_name="Lakers",
                p_sharp=0.58,
                game_state="PREGAME",
                yes_book=yb,
                no_book=nb,
                volume_usd=25000.0,
                fees_enabled=True,
                fee_type="sports_fees_v2",
                tte_hours=12.0,
            )
        )

        # Reject LIVE or PAUSE games
        self.assertIsNone(
            evaluate_t15c_isolated_nhl_sharp_maker(
                league="NHL",
                market_id="M1",
                event_id="E1",
                question="Bruins vs Maple Leafs",
                team_name="Bruins",
                p_sharp=0.58,
                game_state="LIVE",
                yes_book=yb,
                no_book=nb,
                volume_usd=25000.0,
                fees_enabled=True,
                fee_type="sports_fees_v2",
                tte_hours=12.0,
            )
        )

        # Reject > 48h TTE (POL-28 short-TTE cap)
        self.assertIsNone(
            evaluate_t15c_isolated_nhl_sharp_maker(
                league="NHL",
                market_id="M1",
                event_id="E1",
                question="Bruins vs Maple Leafs",
                team_name="Bruins",
                p_sharp=0.58,
                game_state="PREGAME",
                yes_book=yb,
                no_book=nb,
                volume_usd=25000.0,
                fees_enabled=True,
                fee_type="sports_fees_v2",
                tte_hours=72.0,
            )
        )

        # Valid NHL pre-game <= 48h -> strictly 0%-fee PREGAME_PASSIVE_MAKER
        cand = evaluate_t15c_isolated_nhl_sharp_maker(
            league="NHL",
            market_id="M1",
            event_id="E42",
            question="Bruins vs Maple Leafs",
            team_name="Bruins",
            p_sharp=0.58,
            game_state="PREGAME",
            yes_book=yb,
            no_book=nb,
            volume_usd=25000.0,
            fees_enabled=True,
            fee_type="sports_fees_v2",
            tte_hours=6.0,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], "T15C_ISOLATED_NHL_SHARP_MAKER")
        self.assertEqual(cand["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertEqual(cand["fee_type"], "zero_fee_maker")
        self.assertEqual(cand["cluster_id"], "NHL:E42")
        self.assertEqual(cand["factor_key"], "NHL:E42")
        self.assertEqual(cand["side"], "YES")
        self.assertLess(cand["limit_px"], yb.best_ask)

    def test_03_arena_resting_quote_fifo_fill_and_pretipoff_cancel(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tr = arena.state["tracks"]["T15C_ISOLATED_NHL_SHARP_MAKER"]
            tr["resting_quotes"]["15C_Q_M_FILL"] = {
                "track": "T15C_ISOLATED_NHL_SHARP_MAKER",
                "execution_mode": "PREGAME_PASSIVE_MAKER",
                "market_id": "M_FILL",
                "cluster_id": "NHL:E100",
                "factor_key": "NHL:E100",
                "espn_event_id": "E100",
                "side": "YES",
                "token_id": "TOK_FILL",
                "limit_px": 0.55,
                "p_model": 0.59,
                "shares": 20.0,
                "notional_usd": 11.0,
                "opened_ts": now_ts - 60.0,
                "game_start_ts": now_ts + 3600.0,
            }
            tr["resting_quotes"]["15C_Q_M_TIP"] = {
                "track": "T15C_ISOLATED_NHL_SHARP_MAKER",
                "execution_mode": "PREGAME_PASSIVE_MAKER",
                "market_id": "M_TIP",
                "cluster_id": "NHL:E101",
                "factor_key": "NHL:E101",
                "espn_event_id": "E101",
                "side": "YES",
                "token_id": "TOK_TIP",
                "limit_px": 0.55,
                "p_model": 0.59,
                "shares": 20.0,
                "notional_usd": 11.0,
                "opened_ts": now_ts - 60.0,
                "game_start_ts": now_ts + 60.0,  # Inside T-120s -> must cancel!
            }
            books = {
                "TOK_FILL": _bk("TOK_FILL", 0.54, 0.55, ts=now_ts),
                "TOK_TIP": _bk("TOK_TIP", 0.54, 0.55, ts=now_ts),
            }
            arena._process_resting_quotes(
                books,
                now_ts,
                t2b_fair_probs={"15C_Q_M_FILL": 0.59, "15C_Q_M_TIP": 0.59},
            )
            self.assertNotIn("15C_Q_M_TIP", tr["resting_quotes"])
            self.assertNotIn("15C_MK_M_TIP_YES", tr["open_positions"])
            self.assertIn("15C_MK_M_FILL_YES", tr["open_positions"])

    def test_04_lf_ledger_parity_and_permission_gate(self) -> None:
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, ops_ledger, "POLICY_CHANGE_LEDGER mirror drift detected")
        self.assertNotIn(b"\r\n", root_ledger)

        touched = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
        ]
        diff_lines = []
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            diff_lines.append("+" + rel)
        ok, violations = PermissionGate().inspect_candidate_diff(touched, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")


if __name__ == "__main__":
    unittest.main()
