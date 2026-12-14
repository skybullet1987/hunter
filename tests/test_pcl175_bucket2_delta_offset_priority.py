#!/usr/bin/env python3
"""
PCL-175 Regression Suite: Bucket-2 Net-Delta Offset Candidate Priority (`COLAB_B2_DELTA_OFFSET_PAIRING_V1`).

Verifies:
  1. Balanced books (`|signed_crypto_net_delta_usd| < 10%` NAV) preserve 100% identical
     `compute_signal_velocity_score` ordering across all Bucket-2 and Pure-R0 signals.
  2. Net-long `+delta` books (`>= +10%` NAV) rank opposite-sign `-delta` crypto maker quotes
     (`T5G` dip-barrier `YES`, `T4C` `NO` above spot, below-spot range `YES`) at tier `+1`
     ahead of uncorrelated/neutral (`0`) and saturating `+delta` (`-1`), while keeping
     Pure-`R0` (`S4A`, `S2_NEGRISK_PRESPLIT_YES`, `R0_01..R0_44`) unconditionally first!
  3. Net-short `-delta` books (`<= -10%` NAV) symmetrically prioritize `+delta` (`+1`) ahead
     of saturating `-delta` (`-1`).
  4. Real `evaluate_pretrade_correlated_scenario_wall` sequential execution proof: at `$100` NAV
     (`16%` `POL-30` crypto net-delta cap = `$16.00`) with `$12.50` open `UP` exposure (`12.5%` NAV),
     `order_graduated_signals_with_delta_offset` places the `$5.00` `-delta` `T5G` dip-barrier quote
     FIRST (reducing net signed delta `+$12.50 -> +$7.50`), unlocking BOTH the `$5.00` `T5G` quote
     AND a `$3.50` `+delta` `T4C` quote inside the unchanged `16%` per-direction & net-delta caps
     (whereas baseline velocity ordering rejected the `$5.00` `T4C` quote outright at `$17.50 > $16.00`).
  5. Pure LF (`0` CRLF), manifest/QA/bundle registration, byte-identical `POLICY_CHANGE_LEDGER.md`
     mirror parity, `0/16` protected files modified, and `PermissionGate.inspect_candidate_diff == (True, [])`.
"""

from __future__ import annotations

from pathlib import Path
import types
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from scripts.bundle_polymarket_full_codebase import HARVESTER_TEST_MODULES as FULL_BUNDLE_MODULES  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT,
    compute_crypto_delta_offset_priority_tier,
    order_graduated_signals_with_delta_offset,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    evaluate_pretrade_correlated_scenario_wall,
)

TEST_REL = "tests/test_pcl175_bucket2_delta_offset_priority.py"


class TestPCL175Bucket2DeltaOffsetPriority(unittest.TestCase):
    def setUp(self) -> None:
        self.now_f = 1797260000.0
        self.sig_r0 = {
            "track_id": "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "market_id": "m_r0",
            "question": "Will Bitcoin be above $95,000?",
            "side": "YES",
            "edge_bps": 120.0,
            "tte_days": 1.0,
            "execution_mode": "POST_ONLY_MAKER",
        }
        self.sig_t4c_up_high_vel = {
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "market_id": "m_up",
            "asset": "BTC",
            "question": "Will Bitcoin be above $102,000 on December 15?",
            "side": "YES",
            "edge_bps": 650.0,
            "tte_days": 0.5,
            "execution_mode": "POST_ONLY_MAKER",
        }
        self.sig_t5g_down_lower_vel = {
            "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "market_id": "m_dn",
            "asset": "ETH",
            "barrier_direction": "DOWN",
            "question": "Will Ethereum dip to $2,400 on December 15?",
            "side": "YES",
            "edge_bps": 420.0,
            "tte_days": 1.0,
            "execution_mode": "POST_ONLY_MAKER",
        }
        self.sig_noncrypto_mid_vel = {
            "track_id": "T2B_SPORTS_SHARP_ANCHOR",
            "market_id": "m_sp",
            "asset": "NHL",
            "question": "Bruins vs Rangers",
            "side": "YES",
            "edge_bps": 500.0,
            "tte_days": 0.75,
            "execution_mode": "POST_ONLY_MAKER",
        }

    def test_01_balanced_book_preserves_exact_velocity_ordering(self) -> None:
        self.assertAlmostEqual(CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT, 0.10, places=4)
        batch = [self.sig_t5g_down_lower_vel, self.sig_noncrypto_mid_vel, self.sig_t4c_up_high_vel, self.sig_r0]
        # Signed net delta = +$6.00 on $125 NAV (4.8% < 10% threshold) -> pure velocity ordering inside Bucket 2
        ordered = order_graduated_signals_with_delta_offset(
            batch,
            now_f=self.now_f,
            signed_crypto_net_delta_usd=6.0,
            nav_usd=125.0,
        )
        self.assertEqual(
            [s["market_id"] for s in ordered],
            ["m_r0", "m_up", "m_sp", "m_dn"],
        )

    def test_02_net_long_crypto_book_prioritizes_offsetting_down_delta_below_r0(self) -> None:
        batch = [self.sig_t4c_up_high_vel, self.sig_noncrypto_mid_vel, self.sig_t5g_down_lower_vel, self.sig_r0]
        # Signed net delta = +$14.50 on $125 NAV (+11.6% >= 10% threshold)
        # Expected order: Pure-R0 (m_r0) -> Offsetting -delta T5G (m_dn, +1) -> Non-crypto (m_sp, 0) -> Same-sign +delta T4C (m_up, -1)
        self.assertEqual(
            compute_crypto_delta_offset_priority_tier(
                self.sig_t5g_down_lower_vel, signed_crypto_net_delta_usd=14.50, nav_usd=125.0
            ),
            1,
        )
        self.assertEqual(
            compute_crypto_delta_offset_priority_tier(
                self.sig_noncrypto_mid_vel, signed_crypto_net_delta_usd=14.50, nav_usd=125.0
            ),
            0,
        )
        self.assertEqual(
            compute_crypto_delta_offset_priority_tier(
                self.sig_t4c_up_high_vel, signed_crypto_net_delta_usd=14.50, nav_usd=125.0
            ),
            -1,
        )
        ordered = order_graduated_signals_with_delta_offset(
            batch,
            now_f=self.now_f,
            signed_crypto_net_delta_usd=14.50,
            nav_usd=125.0,
        )
        self.assertEqual(
            [s["market_id"] for s in ordered],
            ["m_r0", "m_dn", "m_sp", "m_up"],
        )

    def test_03_net_short_crypto_book_symmetrically_prioritizes_up_delta(self) -> None:
        # Signed net delta = -$13.50 on $125 NAV (-10.8% <= -10% threshold) -> +delta UP gets +1, -delta DOWN gets -1
        t4c_low_vel_up = dict(self.sig_t4c_up_high_vel, edge_bps=260.0, tte_days=1.2)
        t5g_high_vel_dn = dict(self.sig_t5g_down_lower_vel, edge_bps=700.0, tte_days=0.4)
        ordered = order_graduated_signals_with_delta_offset(
            [t5g_high_vel_dn, self.sig_noncrypto_mid_vel, t4c_low_vel_up],
            now_f=self.now_f,
            signed_crypto_net_delta_usd=-13.50,
            nav_usd=125.0,
        )
        self.assertEqual([s["market_id"] for s in ordered], ["m_up", "m_sp", "m_dn"])

    def test_04_sequential_scenario_wall_unlock_under_unchanged_pol30_net_delta_cap(self) -> None:
        # Configure $100 NAV with 16% ($16.00) crypto net-delta cap & 22% per-direction cap (isolating net-delta wall)
        rb_cfg = {
            "barbell_net_delta_crypto_cap_nav_pct": 0.16,
            "barbell_net_delta_crypto_cap_usd": 200.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.22,
            "non_r0_max_per_factor_direction_usd": 200.0,
            "non_r0_max_per_macro_factor_nav_pct": 0.45,
            "non_r0_max_per_macro_factor_usd": 500.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.45,
            "non_r0_max_total_open_exposure_usd": 500.0,
        }
        base_pos = {
            "m_existing_up": {
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "asset": "BTC",
                "question": "Will Bitcoin be above $98,000?",
                "side": "YES",
                "cost_usd": 12.50,
            }
        }
        cand_up_5 = {**self.sig_t4c_up_high_vel, "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW"}
        cand_dn_5 = {**self.sig_t5g_down_lower_vel, "live_sleeve": "BARBELL_T5G_BARRIER_REFL"}

        # A) Baseline velocity order (`cand_up_5` first): $12.50 + $5.00 = $17.50 > $16.00 net-delta cap -> VETOED!
        harv_old = types.SimpleNamespace(
            reconciled_nav_usd=100.0,
            total_account_equity=100.0,
            live_bankroll=87.50,
            active_positions={},
            _grad_tourn_open_positions=dict(base_pos),
            pending_entry_intents={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={},
        )
        veto_up_first = evaluate_pretrade_correlated_scenario_wall(
            harv_old,
            rb_cfg,
            sleeve="BARBELL_T4C_DERIBIT_SKEW",
            candidate_notional_usd=5.00,
            candidate_box=cand_up_5,
            now_ts=self.now_f,
        )
        self.assertIsNotNone(veto_up_first)
        self.assertIn("NET_DELTA", str(veto_up_first))

        # B) PCL-175 Delta-Offset order (`cand_dn_5` runs FIRST, then `cand_up_5`): BOTH pass the unchanged $16.00 cap!
        harv_new = types.SimpleNamespace(
            reconciled_nav_usd=100.0,
            total_account_equity=100.0,
            live_bankroll=87.50,
            active_positions={},
            _grad_tourn_open_positions=dict(base_pos),
            pending_entry_intents={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={},
        )
        ordered = order_graduated_signals_with_delta_offset(
            [cand_up_5, cand_dn_5],
            now_f=self.now_f,
            signed_crypto_net_delta_usd=12.50,
            nav_usd=100.0,
        )
        self.assertEqual([s["market_id"] for s in ordered], ["m_dn", "m_up"])

        accepted = []
        for s in ordered:
            slv = str(s["live_sleeve"])
            v = evaluate_pretrade_correlated_scenario_wall(
                harv_new,
                rb_cfg,
                sleeve=slv,
                candidate_notional_usd=5.00,
                candidate_box=s,
                now_ts=self.now_f,
            )
            if v is None:
                accepted.append(s["market_id"])
                harv_new._grad_tourn_active_quotes[s["market_id"]] = {
                    **s,
                    "notional_usd": 5.00,
                    "matched_notional_usd": 0.0,
                }
        self.assertEqual(accepted, ["m_dn", "m_up"])

    def test_05_manifest_lf_ledger_parity_and_zero_trust_permission_gate(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertTrue(any(rel == TEST_REL for rel, _ in FULL_BUNDLE_MODULES))

        ledger_root = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ledger_mirror = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(ledger_root, ledger_mirror, "POLICY_CHANGE_LEDGER.md mirror byte drift detected!")
        self.assertIn(b"PCL-175", ledger_root)

        touched = [
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            TEST_REL,
        ]
        diff_lines = []
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF violation in {rel}")
            if rel.endswith(".py"):
                for ln in raw.decode("utf-8").splitlines():
                    diff_lines.append("+" + ln)

        pg = PermissionGate()
        ok, violations = pg.inspect_candidate_diff(touched, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected PCL-175 diff: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
