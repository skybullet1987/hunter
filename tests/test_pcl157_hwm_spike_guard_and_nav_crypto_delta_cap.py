"""
PCL-157 Regression Suite: HWM Pre-Redemption Spike Guard & 16%-of-NAV Crypto Net-Delta Scaling.

Verifies:
  1. Live config passes `PermissionGate.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)`,
     advances `barbell_hwm_reset_ts` to `1797145200.0` (clearing the `$134.20` pre-redemption spike),
     enables `barbell_hwm_ratchet_confirm_sec = 90.0`, and wires `16%`-of-NAV (`0.16`) crypto
     net-delta & factor-direction scaling (`$200.0` ceiling) + `45%` macro-factor scaling (`$500.0` ceiling).
  2. Exact reproduction of the `2026-12-13 01:53:12 UTC` `59.3s` pre-redemption spike (`$123.21` -> `$134.20`
     while `MKR_LOCK1` `$10.99` remained `POSITION_CONFIRMED`): transient `<90s` spikes and overlap/safeguard
     flags never ratchet `_barbell_v11_hwm_usd`, while genuine `>=90s` sustained equity gains ratify cleanly.
  3. Scenario Wall (`CRYPTO_BETA` net delta & factor direction) and `execute_delta_neutral_pair_signal`
     scale smoothly at `16%` of NAV (`$16.00` @ `$100`, `$20.23` @ `$126.42`, `$40.00` @ `$250`,
     `$80.00` @ `$500`, clamped at `$200.00` @ `$1,500`).
  4. Pure LF (`0` CRLF), manifest/QA registration, and byte-identical `POLICY_CHANGE_LEDGER.md` mirror parity.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    evaluate_barbell_hwm_drawdown_governor,
    execute_delta_neutral_pair_signal,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    compute_pretrade_scenario_wall_headroom_usd,
    evaluate_pretrade_correlated_scenario_wall,
)
from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book  # noqa: E402


class TestPCL157HwmSpikeGuardAndNavCryptoDeltaCap(unittest.TestCase):
    def test_01_live_config_and_schema_validation(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        pg = PermissionGate()
        ok_env, vio_env = pg.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-157 config: {vio_env}")
        self.assertEqual(vio_env, [])

        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        self.assertAlmostEqual(rb["barbell_hwm_reset_ts"], 1797145200.0, places=1)
        self.assertAlmostEqual(rb["barbell_hwm_ratchet_confirm_sec"], 90.0, places=2)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_nav_pct"], 0.16, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_nav_pct"], 0.16, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_nav_pct"], 0.45, places=4)

        for bad_k, bad_v in (
            ("barbell_hwm_ratchet_confirm_sec", -1.0),
            ("barbell_hwm_ratchet_confirm_sec", True),
            ("barbell_net_delta_crypto_cap_nav_pct", 0.65),
            ("barbell_net_delta_crypto_cap_nav_pct", True),
            ("non_r0_max_per_macro_factor_nav_pct", 1.20),
            ("non_r0_max_per_macro_factor_nav_pct", False),
        ):
            bad_cfg = copy.deepcopy(disk_cfg)
            bad_cfg["riskless_boxes"][bad_k] = bad_v
            with self.assertRaises(ValueError):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad_cfg)

    def test_02_hwm_reset_clears_134_20_artifact_and_blocks_preredemption_spikes(self) -> None:
        cfg = {
            "barbell_hwm_throttle_dd_pct": 0.10,
            "barbell_hwm_pause_dd_pct": 0.20,
            "barbell_hwm_reset_ts": 1797145200.0,
            "barbell_hwm_ratchet_confirm_sec": 90.0,
        }
        # 1. Existing inflated state ($134.1998 anchored on 1797120000.0) resets immediately to true $126.42 NAV!
        harv = types.SimpleNamespace(
            dry_run=False,
            _barbell_v11_hwm_usd=134.1998,
            _barbell_v11_hwm_reset_ts=1797120000.0,
            active_positions={"MKR_LOCK1_55522": {"status": "POSITION_CONFIRMED", "cost_basis_usd": 10.99}},
            _grad_tourn_open_positions={},
            risk_halt=False,
            global_halt=False,
            accounting_safeguard_active=False,
            _pending_collateral_refresh=False,
            _safeguard_fast_resync_inflight=False,
        )
        t0 = 1797145300.0
        k0, p0, dd0, hwm0 = evaluate_barbell_hwm_drawdown_governor(harv, 126.42, cfg, now_ts=t0)
        self.assertEqual((k0, p0, dd0, hwm0), (1.0, False, 0.0, 126.42))

        # 2. Simulate 59.3s pre-redemption spike ($126.42 + $11.00 = $137.42) before position pop:
        #    Must NOT ratchet HWM at t+5s or t+59s!
        _, _, dd_s1, hwm_s1 = evaluate_barbell_hwm_drawdown_governor(harv, 137.42, cfg, now_ts=t0 + 5.0)
        self.assertEqual((dd_s1, hwm_s1), (0.0, 126.42))
        _, _, dd_s2, hwm_s2 = evaluate_barbell_hwm_drawdown_governor(harv, 137.42, cfg, now_ts=t0 + 59.0)
        self.assertEqual((dd_s2, hwm_s2), (0.0, 126.42))
        self.assertEqual(harv._barbell_v11_hwm_usd, 126.42)

        # 3. Safeguard file / overlap triggers at t+60s -> clears candidate and blocks ratchet even past 90s!
        with tempfile.TemporaryDirectory() as td:
            sf_file = Path(td) / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
            sf_file.write_text("{}", encoding="utf-8")
            harv._accounting_safeguard_file_path = lambda: sf_file
            _, _, _, hwm_sf = evaluate_barbell_hwm_drawdown_governor(harv, 137.42, cfg, now_ts=t0 + 95.0)
            self.assertEqual(hwm_sf, 126.42)
            self.assertIsNone(getattr(harv, "_barbell_v11_hwm_candidate", None))

        harv._accounting_safeguard_file_path = None
        # 4. Pre-redeemed position resolves (+1c real profit -> $126.43): small <=$0.50 organic gain ratchets immediately!
        _, _, dd_r, hwm_r = evaluate_barbell_hwm_drawdown_governor(harv, 126.43, cfg, now_ts=t0 + 96.0)
        self.assertEqual((dd_r, hwm_r), (0.0, 126.43))

        # 5. Genuine +$3.57 T4C win ($126.43 -> $130.00) sustained for >=90s ratifies cleanly!
        _, _, _, hwm_w1 = evaluate_barbell_hwm_drawdown_governor(harv, 130.00, cfg, now_ts=t0 + 100.0)
        self.assertEqual(hwm_w1, 126.43)
        _, _, _, hwm_w2 = evaluate_barbell_hwm_drawdown_governor(harv, 130.00, cfg, now_ts=t0 + 191.0)
        self.assertEqual(hwm_w2, 130.00)

    def test_03_nav_proportional_16pct_crypto_net_delta_scaling(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(disk_cfg["riskless_boxes"])
        cand_up = {"side": "YES", "asset": "BTC", "title": "Will BTC be above $50,000 on Dec 14?"}

        for nav_u, expected_cap in (
            (100.0, 16.00),
            (126.42, 20.23),
            (250.0, 40.00),
            (500.0, 80.00),
            (1500.0, 200.00),  # clamped at $200.00 hard safety ceiling
        ):
            harv = types.SimpleNamespace(
                reconciled_nav_usd=nav_u,
                total_account_equity=nav_u,
                live_bankroll=nav_u,
                active_positions={},
                pending_entry_intents={},
                _grad_tourn_open_positions={},
                _grad_tourn_active_quotes={},
            )
            hr = compute_pretrade_scenario_wall_headroom_usd(
                harv,
                rb,
                sleeve="BARBELL_T4C_DERIBIT_SKEW",
                candidate_box=cand_up,
                barrier_asset="BTC",
                barrier_direction="UP",
            )
            self.assertAlmostEqual(float(hr), expected_cap, places=2, msg=f"NAV={nav_u}")
            self.assertIsNone(
                evaluate_pretrade_correlated_scenario_wall(
                    harv,
                    rb,
                    sleeve="BARBELL_T4C_DERIBIT_SKEW",
                    candidate_box=cand_up,
                    candidate_notional_usd=expected_cap - 0.10,
                    barrier_asset="BTC",
                    barrier_direction="UP",
                )
            )
            veto = evaluate_pretrade_correlated_scenario_wall(
                harv,
                rb,
                sleeve="BARBELL_T4C_DERIBIT_SKEW",
                candidate_box=cand_up,
                candidate_notional_usd=expected_cap + 0.50,
                barrier_asset="BTC",
                barrier_direction="UP",
            )
            self.assertIsNotNone(veto)
            self.assertIn("SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP", str(veto))

        # Also verify execute_delta_neutral_pair_signal scales dn_cap_usd at 16% of NAV ($40 at $250 NAV, not choked at $16!)
        now_f = 1_800_000_000.0
        bk1 = normalize_l2_book({"bids": [{"price": "0.44", "size": "200"}], "asks": [{"price": "0.46", "size": "200"}]})
        bk2 = normalize_l2_book({"bids": [{"price": "0.44", "size": "200"}], "asks": [{"price": "0.46", "size": "200"}]})
        posted_dn: list[dict] = []
        ex = types.SimpleNamespace(
            dry_run=True,
            get_market_fee_params=lambda _cid, _tok=None: (0.0, 1.0),
            post_maker_entry_order=lambda **kw: (posted_dn.append(kw) or {"success": True, "orderID": "OID_DN_1"}),
        )
        harv_dn = types.SimpleNamespace(
            dry_run=True,
            reconciled_nav_usd=250.0,
            total_account_equity=250.0,
            live_bankroll=250.0,
            active_positions={},
            pending_entry_intents={},
        )
        # Already $20.00 open DN (> old $16 flat cap, < $40 scaled cap at $250 NAV)
        positions_dn = {
            "M_OLD_1": {
                "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                "live_sleeve": "BARBELL_DN_SMILE",
                "cost_usd": 20.0,
                "delta_neutral_pair": True,
            }
        }
        quotes_dn: dict = {}
        sig_dn = {
            "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
            "end_ts": now_f + 86400.0,
            "legs": [
                {"market_id": "M_DN_A", "condition_id": "0x" + "11" * 32, "token_id": "T_DN_A", "side": "YES", "p_fair": 0.55},
                {"market_id": "M_DN_B", "condition_id": "0x" + "22" * 32, "token_id": "T_DN_B", "side": "NO", "p_fair": 0.55},
            ],
        }
        ok_dn, used_dn, act_dn = execute_delta_neutral_pair_signal(
            harv_dn,
            ex,
            sig_dn,
            quotes=quotes_dn,
            positions=positions_dn,
            get_norm_book_fn=lambda tok, _ov=None: ((bk1 if tok == "T_DN_A" else bk2), False),
            v8_cfg=rb,
            now_f=now_f,
            nav_f=250.0,
            eng_used=20.0,
            eng_cap_usd=112.5,
            track_nav_pct=0.06,
        )
        self.assertTrue(ok_dn, f"DN pair rejected below $40 scaled cap at $250 NAV: {act_dn}")
        self.assertGreater(used_dn, 0.0)

    def test_04_pure_lf_manifest_and_ledger_mirror_parity(self) -> None:
        rel_test = "tests/test_pcl157_hwm_spike_guard_and_nav_crypto_delta_cap.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        for rel in (
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        b_main = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        b_mirror = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(b_main, b_mirror, "POLICY_CHANGE_LEDGER.md mirror drift")
        self.assertNotIn(b"\r\n", b_main)
        self.assertIn(b"PCL-157", b_main)


if __name__ == "__main__":
    unittest.main()
