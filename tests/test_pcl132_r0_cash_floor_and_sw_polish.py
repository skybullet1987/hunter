from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401,E402

from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    compute_r1_scenario_wall_clip_cap_usd,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _extract_harvester_live_spot_by_asset,
    _extract_range_strikes_from_record,
)


class TestPCL132R0CashFloorAndSWPolish(unittest.TestCase):
    def _mk_harv(self, collat: float, reserved_sll: float = 0.0) -> types.SimpleNamespace:
        return types.SimpleNamespace(
            _last_known_collateral=collat,
            live_bankroll=collat,
            pending_entry_intents={},
            active_positions={},
            _grad_tourn_active_quotes={},
            _prepost_sll_reserved_usd=reserved_sll,
            _d1_async_reserved_usd=0.0,
        )

    def test_01_r0_cash_floor_reserve_config_and_non_r0_isolation(self) -> None:
        cp = UnifiedExecutionCoordinator(self._mk_harv(42.36))
        # Backward-compatible $10.0 default when rb_cfg omits the key
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="R0_PURE"), 32.36, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg={}), 32.36, places=2)
        # Configured $3.50 floor unlocks +$6.50 strictly for R0_PURE
        rb = {"r0_cash_floor_reserve_usd": 3.5, "gatling_fast_gun_reserve_usd": 20.0}
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=rb), 38.86, places=2)
        # Non-R0 engines still preserve the full $20.00 fast-gun reserve untouched
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=rb), 22.36, places=2)
        self.assertAlmostEqual(cp.available_free_collateral_usd(for_engine="FAML_LP", rb_cfg=rb), 22.36, places=2)
        # Explicit argument overrides rb_cfg; bool/NaN safely fall back to $10.0
        self.assertAlmostEqual(
            cp.available_free_collateral_usd(for_engine="R0_PURE", cash_floor_reserve_usd=6.0, rb_cfg=rb),
            36.36,
            places=2,
        )
        self.assertAlmostEqual(
            cp.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg={"r0_cash_floor_reserve_usd": True}),
            32.36,
            places=2,
        )
        self.assertAlmostEqual(
            cp.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg={"r0_cash_floor_reserve_usd": float("nan")}),
            32.36,
            places=2,
        )

    def test_02_per_symbol_shm_fallback_when_cache_is_partial(self) -> None:
        now_f = 1796925000.0
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "pm_fast_tick_BTC.json").write_text(
                json.dumps({"spot": 47500.0, "spot_ts": now_f - 5.0}), encoding="utf-8"
            )
            (Path(td) / "pm_fast_tick_ETH.json").write_text(
                json.dumps({"spot": 1470.0, "spot_ts": now_f - 5.0}), encoding="utf-8"
            )
            with mock.patch.dict(os.environ, {"PM_FAST_TICK_DIR": td}):
                # Partial in-memory cache for BTC must still allow ETH to fall back to SHM
                h_partial = types.SimpleNamespace(_spot_cache={"BTCUSDT": (47612.0, now_f - 2.0)})
                self.assertEqual(
                    _extract_harvester_live_spot_by_asset(h_partial, now_ts=now_f),
                    {"BTC": 47612.0, "ETH": 1470.0},
                )
                # Stale BTC entry suppresses BTC SHM overwrite while still allowing uncached ETH from SHM
                h_stale_btc = types.SimpleNamespace(_spot_cache={"BTCUSDT": (47000.0, now_f - 999.0)})
                self.assertEqual(
                    _extract_harvester_live_spot_by_asset(h_stale_btc, now_ts=now_f),
                    {"ETH": 1470.0},
                )

    def test_03_range_strike_regex_rejects_months_and_lowercase_minutes(self) -> None:
        self.assertEqual(_extract_range_strikes_from_record({}, "Will event resolve between 7 and 13 December?"), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Will window last between 10 and 20 Jan?"), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Will downtime be 10m to 20m?"), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Will BTC finish 44k-46k?"), (44000.0, 46000.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Will cap hit 1M-2M?"), (1_000_000.0, 2_000_000.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Will cap hit $10m-$20m?"), (10_000_000.0, 20_000_000.0))

    def test_04_compute_r1_scenario_wall_clip_cap_uses_live_spot_for_range_legs(self) -> None:
        now_f = 1796925000.0
        harv = types.SimpleNamespace(
            _spot_cache={"BTCUSDT": (47612.0, now_f - 3.0)},
            active_positions={
                "p_rng": {
                    "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
                    "market_id": "7611430",
                    "asset": "BTC",
                    "is_range_contract": True,
                    "macro_factor": "CRYPTO_BETA",
                    "macro_direction": "RANGE",
                    "strike": 44000.0,
                    "strike_hi": 46000.0,
                    "side": "NO",
                    "cost_usd": 20.0,
                }
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
        )
        rb = {"non_r0_max_per_factor_direction_usd": 24.0}
        # B2 barrier NO on LOW $44k is CRYPTO_BETA:UP -> shares direction with BTC $44k-$46k NO at spot 47612
        cand_up = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "market_id": "b2_low",
            "asset": "BTC",
            "barrier_direction": "DOWN",
            "side": "NO",
        }
        cap_up = compute_r1_scenario_wall_clip_cap_usd(
            harv, "B2_BARRIER_NO_LOCK", 160.0, rb, candidate_box=cand_up, now_ts=now_f
        )
        self.assertAlmostEqual(cap_up, 4.0, places=2)
        # B2 barrier NO on HIGH $52k is CRYPTO_BETA:DOWN -> full $24.0 headroom remains
        cand_dn = {
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "market_id": "b2_high",
            "asset": "BTC",
            "barrier_direction": "UP",
            "side": "NO",
        }
        cap_dn = compute_r1_scenario_wall_clip_cap_usd(
            harv, "B2_BARRIER_NO_LOCK", 160.0, rb, candidate_box=cand_dn, now_ts=now_f
        )
        self.assertAlmostEqual(cap_dn, 24.0, places=2)

    def test_05_governance_bool_rejection_and_live_config_parity(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        self.assertAlmostEqual(rb["r0_cash_floor_reserve_usd"], 3.5, places=4)
        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-132 config: {vio}")
        for key in ("r0_cash_floor_reserve_usd", "t4c_bl_skew_weight", "t4c_bl_skew_max_abs"):
            bad = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            bad["riskless_boxes"][key] = True
            with self.assertRaises(ValueError, msg=f"{key}=True must raise"):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad)
            bad_nan = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            bad_nan["riskless_boxes"][key] = float("nan")
            with self.assertRaises(ValueError, msg=f"{key}=NaN must raise"):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad_nan)
        from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE

        self.assertNotIn("src/directional_alpha/barbell_shadow_strategies.py", DEPLOY_MANIFEST)
        rel_self = "tests/test_pcl132_r0_cash_floor_and_sw_polish.py"
        self.assertIn(rel_self, DEPLOY_MANIFEST)
        self.assertIn(rel_self, LOCAL_DEPLOYED_MODELS_QA_GATE)


if __name__ == "__main__":
    unittest.main()
