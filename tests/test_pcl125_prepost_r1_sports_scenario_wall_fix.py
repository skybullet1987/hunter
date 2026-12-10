"""
PCL-125 Regression Suite:
Verifies that `_prepost_r1_meta` preserves `deterministic_clinch_verified` & `sleeve_source`
for verified post-FINAL R0 `SP2_NBA_ENDGAME_LOCK` clinches, and that sports assets
(`NCAAB`, `NBA`, `NHL`, etc.) in `_prepost_r1_reserved_usd` / `resolve_non_r0_macro_factor_direction`
never fall through to `CRYPTO_BETA:UNKNOWN` and falsely veto `T4C`/`T2C`/`SP2`.
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.stage_c_zero_loss_velocity import (
    _build_scenario_wall_portfolio_snapshot,
    _compute_scenario_wall_state_from_portfolio,
    _evaluate_scenario_wall_from_state,
    _scenario_wall_headroom_from_state,
    resolve_non_r0_macro_factor_direction,
)


def _live_like_rb_cfg() -> dict:
    return {
        "non_r0_max_per_factor_direction_usd": 38.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.25,
        "non_r0_max_per_macro_factor_usd": 80.0,
        "non_r0_max_total_open_exposure_nav_pct": 0.80,
    }


def _live_like_harvester(*, prepost_res=None, prepost_sleeves=None, prepost_meta=None) -> types.SimpleNamespace:
    # Mirrors live 03:20 UTC book: $55.64 CRYPTO_BETA ($30.05 UP, $6.82 DOWN, $18.77 RANGE),
    # $45.10 METAL_BETA, $18.13 EQUITY_BETA -> total $118.87 on NAV $159.45 (80% cap = $127.56).
    active_positions = {
        "GTRN_BTC_UP": {
            "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
            "title": "Will the price of Bitcoin be above $50,000 on December 12?",
            "asset": "BTC",
            "direction": "YES",
            "cost_basis_usd": 30.05,
        },
        "GTRN_ETH_DN": {
            "sleeve_source": "BARBELL_T2C_DERIBIT_IV",
            "title": "Will the price of Ethereum be above $1,600 on December 10?",
            "asset": "ETH",
            "direction": "NO",
            "cost_basis_usd": 6.82,
        },
        "GTRN_BTC_RNG": {
            "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
            "title": "Will the price of Bitcoin be between $46,000 and $48,000 on December 10?",
            "asset": "BTC",
            "direction": "YES",
            "cost_basis_usd": 18.77,
        },
        "GTRN_METAL": {
            "sleeve_source": "BARBELL_T2E_EQUITY_IV",
            "title": "Will Gold (XAUUSD) hit (LOW) $3,600 Week of December 7 2026?",
            "asset": "XAU",
            "direction": "NO",
            "cost_basis_usd": 45.10,
        },
        "GTRN_EQUITY": {
            "sleeve_source": "BARBELL_T2E_EQUITY_IV",
            "title": "Will Apple (AAPL) hit (LOW) $340 Week of December 7 2026?",
            "asset": "AAPL",
            "direction": "NO",
            "cost_basis_usd": 18.13,
        },
    }
    return types.SimpleNamespace(
        reconciled_nav_usd=159.45,
        total_account_equity=159.45,
        _last_known_collateral=40.58,
        live_bankroll=40.58,
        active_positions=active_positions,
        pending_entry_intents={},
        _grad_tourn_open_positions={},
        _grad_tourn_active_quotes={},
        _prepost_r1_reserved_usd=prepost_res or {},
        _prepost_r1_sleeves=prepost_sleeves or {},
        _prepost_r1_meta=prepost_meta or {},
    )


class TestPCL125PrepostR1SportsScenarioWallFix(unittest.TestCase):
    def test_01_post_final_r0_sp2_prepost_exempt_and_does_not_block_t4c_or_t2c(self) -> None:
        """Exact replay of 03:23/03:32 UTC: 3 verified post-FINAL SP2 NCAAB prepost intents ($25.86) are pure R0."""
        pp_res = {
            "MKR_LOCK1_LIVE_NCAAB_1796874108_93846_SLL_INTENT": 8.946,
            "MKR_LOCK1_LIVE_NCAAB_1796874108_97001_SLL_INTENT": 7.968,
            "MKR_LOCK1_LIVE_NCAAB_1796874108_89968_SLL_INTENT": 8.946,
        }
        pp_sl = {k: "SP2_NBA_ENDGAME_LOCK" for k in pp_res}
        pp_meta = {
            k: {
                "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                "asset": "NCAAB",
                "barrier_direction": "",
                "leg_a_label": "NCAAB Central Michigan 71-86 Kent State",
                "direction": "YES",
                "event_id": f"EVT_{i}",
                "market_id": f"769{i}",
                "deterministic_clinch_verified": True,
                "dispute_risk": False,
                "uma_status": "",
            }
            for i, k in enumerate(pp_res)
        }
        h = _live_like_harvester(prepost_res=pp_res, prepost_sleeves=pp_sl, prepost_meta=pp_meta)
        snap = _build_scenario_wall_portfolio_snapshot(h, _live_like_rb_cfg())
        self.assertIsNotNone(snap)
        self.assertAlmostEqual(snap["tot_open"], 118.87, places=2)
        self.assertAlmostEqual(snap["by_factor"].get("CRYPTO_BETA", 0.0), 55.64, places=2)
        self.assertAlmostEqual(snap["unknown_by_factor"].get("CRYPTO_BETA", 0.0), 0.0, places=2)

        t4c_up = {
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "title": "Will the price of Bitcoin be above $51,000 on December 11?",
            "asset": "BTC",
            "direction": "YES",
        }
        st_t4c = _compute_scenario_wall_state_from_portfolio(snap, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=t4c_up)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_t4c, candidate_notional_usd=0.0))
        self.assertAlmostEqual(_scenario_wall_headroom_from_state(st_t4c), 7.95, places=2)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_t4c, candidate_notional_usd=7.95))

        t2c_dn = {
            "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
            "title": "Will the price of Ethereum be above $1,700 on December 11?",
            "asset": "ETH",
            "direction": "NO",
        }
        st_t2c = _compute_scenario_wall_state_from_portfolio(snap, sleeve="BARBELL_T2C_DERIBIT_IV", candidate_box=t2c_dn)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_t2c, candidate_notional_usd=0.0))
        self.assertAlmostEqual(_scenario_wall_headroom_from_state(st_t2c), 8.69, places=2)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_t2c, candidate_notional_usd=8.69))

    def test_02_non_final_sp2_prepost_counts_in_sports_never_crypto_beta(self) -> None:
        """Even with legacy minimal _prepost_r1_meta (no sleeve_source), non-final NCAAB SP2 never pollutes CRYPTO_BETA."""
        pp_res = {"MKR_LOCK1_LIVE_NCAAB_LIVE_1": 8.50}
        pp_sl = {"MKR_LOCK1_LIVE_NCAAB_LIVE_1": "SP2_NBA_ENDGAME_LOCK"}
        # Deliberately omit sleeve_source and deterministic_clinch_verified to prove defense-in-depth!
        pp_meta = {"MKR_LOCK1_LIVE_NCAAB_LIVE_1": {"asset": "NCAAB", "barrier_direction": "", "leg_a_label": "NCAAB Live"}}
        h = _live_like_harvester(prepost_res=pp_res, prepost_sleeves=pp_sl, prepost_meta=pp_meta)
        snap = _build_scenario_wall_portfolio_snapshot(h, _live_like_rb_cfg())
        self.assertIsNotNone(snap)
        # Non-final R1 SP2 MUST still count in tot_open ($118.87 + $8.50 = $127.37) and SPORTS:NCAAB, NEVER CRYPTO_BETA!
        self.assertAlmostEqual(snap["tot_open"], 127.37, places=2)
        self.assertAlmostEqual(snap["by_factor"].get("CRYPTO_BETA", 0.0), 55.64, places=2)
        self.assertAlmostEqual(snap["unknown_by_factor"].get("CRYPTO_BETA", 0.0), 0.0, places=2)
        self.assertTrue(any(k.startswith("SPORTS:NCAAB") for k in snap["by_factor"]), snap["by_factor"])

    def test_03_sports_asset_never_falls_through_to_crypto_beta(self) -> None:
        for sport_ast in ("NCAAB", "NBA", "NHL", "NFL", "MLB", "SOCCER", "TENNIS", "UFC"):
            mf, _md = resolve_non_r0_macro_factor_direction({"asset": sport_ast, "market_id": "999"})
            self.assertTrue(mf.startswith(f"SPORTS:{sport_ast}:"), f"{sport_ast} -> {mf}")
        mf_btc, md_btc = resolve_non_r0_macro_factor_direction(
            {"asset": "BTC", "title": "Will Bitcoin be above $50,000?", "direction": "YES"}
        )
        self.assertEqual((mf_btc, md_btc), ("CRYPTO_BETA", "UP"))
        mf_xag, md_xag = resolve_non_r0_macro_factor_direction(
            {"asset": "XAG", "title": "Will Silver hit (HIGH) $52?", "direction": "NO"}
        )
        self.assertEqual((mf_xag, md_xag), ("METAL_BETA", "DOWN"))

    def test_04_harvester_prepost_meta_and_repo_hygiene(self) -> None:
        harv_src = (REPO_ROOT / "src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn('"deterministic_clinch_verified": bool(candidate_box.get("deterministic_clinch_verified") is True)', harv_src)
        self.assertIn('"sleeve_source": sleeve_src.upper()', harv_src)

        changed = [
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl125_prepost_r1_sports_scenario_wall_fix.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        ok, blocked = PermissionGate().inspect_candidate_diff(changed, "")
        self.assertTrue(ok and not blocked, f"PermissionGate blocked: {blocked}")
        for rel in changed:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
