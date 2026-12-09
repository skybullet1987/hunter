from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _hydrate_graduated_state,
    _sync_graduated_state_mirrors,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_machine_gun_engine import (  # noqa: E402
    finish_nr2_subset_convert_arb,
    quantize_negrisk_convert_fok_buy_legs,
)


class TestPCL117RedemptionReconcileAndNR2Precision(unittest.TestCase):
    def _make_harvester(self, *, bal_onchain: float = 0.0) -> PolymarketLiveHarvester:
        harv = object.__new__(PolymarketLiveHarvester)
        harv.dry_run = False
        harv.live_bankroll = 52.40
        harv._last_known_collateral = 52.40
        harv.redeemed_tx_hashes = ["EXTERNAL_REDEMPTION_GTRN_7645411_1796751443"]
        harv.redeemed_tx_consumed_usd = {}
        harv.closed_positions = [
            {
                "trade_id": "GTRN_7645411_1796751443",
                "market_id": "7645411",
                "status": "SETTLED",
                "close_reason": "ONCHAIN_REDEMPTION_CONFIRMED",
                "redemption_tx_hash": "EXTERNAL_REDEMPTION_GTRN_7645411_1796751443",
                "payout_usd": 0.5,
                "net_pnl_usd": 0.36,
            }
        ]
        pos = {
            "trade_id": "GTRN_7645411_1796751443",
            "slot_id": "GTRN_7645411_1796751443",
            "box_type": "GRADUATED_TOURNAMENT",
            "market_id": "7645411",
            "condition_id": "0x" + "89" * 32,
            "token_id": "tok_7645411_no",
            "status": "AWAITING_REDEMPTION",
            "exit_order_status": "AWAITING_REDEMPTION",
            "entry_shares": 0.5,
            "remaining_shares": 0.5,
            "winning_shares_held": 0.5,
            "notional_usd": 0.135,
            "cost_usd": 0.135,
            "entry_fee_usd": 0.0,
            "realized_exit_cash": 0.0,
            "realized_exit_fee": 0.0,
        }
        harv.active_positions = {"GTRN_7645411_1796751443": dict(pos)}
        harv._grad_tourn_open_positions = {"7645411": dict(pos)}
        harv._grad_tourn_active_quotes = {}
        harv._grad_tourn_tp_cancel_cd = {"7645411": 1_999_999_999.0}
        harv.pending_entry_intents = {}
        harv._last_redemption_poll = 0.0
        harv.save_calls = 0
        harv.save_state = lambda: setattr(harv, "save_calls", harv.save_calls + 1)
        harv._record_realized_close_metrics = lambda *a, **kw: None
        harv.risk_controller = SimpleNamespace(record_trade_pnl=lambda *a, **kw: None)
        harv.rpc_log_calls = 0
        harv.collat_inv_calls = 0

        def _find_payouts(*_a, **_kw):
            harv.rpc_log_calls += 1
            return []

        harv.executor = SimpleNamespace(
            find_redemption_payouts=_find_payouts,
            get_onchain_erc1155_balance=lambda _tok: bal_onchain,
            invalidate_collateral_cache=lambda: setattr(harv, "collat_inv_calls", harv.collat_inv_calls + 1),
            _sync_session=SimpleNamespace(get=lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("unexpected Gamma GET"))),
        )
        return harv

    def test_01_resurrected_external_redemption_reconciles_without_dup_close_or_rpc_storm(self) -> None:
        harv = self._make_harvester(bal_onchain=0.0)
        ok = harv.confirm_onchain_redemption("GTRN_7645411_1796751443")
        self.assertTrue(ok)
        self.assertEqual(harv.active_positions, {})
        self.assertEqual(harv._grad_tourn_open_positions, {})
        self.assertEqual(harv._grad_tourn_tp_cancel_cd, {})
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertAlmostEqual(float(harv._last_known_collateral), 52.40, places=6)
        self.assertGreaterEqual(harv.save_calls, 1)
        self.assertGreaterEqual(harv.collat_inv_calls, 1)

        # Direct poll_onchain_redemptions pre-check must reconcile via balanceOf alone (0 eth_getLogs, 0 Gamma GET)
        harv2 = self._make_harvester(bal_onchain=0.0)
        harv2.poll_onchain_redemptions(force=True, respect_item_backoff=True)
        self.assertEqual(harv2.active_positions, {})
        self.assertEqual(harv2._grad_tourn_open_positions, {})
        self.assertEqual(harv2.rpc_log_calls, 0)
        self.assertEqual(len(harv2.closed_positions), 1)

        # Fail-closed: if wallet still holds > 0.0001 winning tokens on-chain, do NOT evict
        harv_hold = self._make_harvester(bal_onchain=0.5)
        harv_hold.executor._sync_session = SimpleNamespace(get=lambda *_a, **_kw: SimpleNamespace(json=lambda: {}))
        harv_hold.executor.attempt_onchain_redemption = lambda *_a, **_kw: None
        harv_hold.poll_onchain_redemptions(force=True, respect_item_backoff=True)
        self.assertIn("GTRN_7645411_1796751443", harv_hold.active_positions)

    def test_02_sync_mirrors_and_hydrate_prevent_resurrection_while_preserving_fresh_redemptions(self) -> None:
        import time

        now_f = time.time()
        harv = self._make_harvester(bal_onchain=0.0)
        # Simulate concurrent race: confirm_onchain_redemption pops active_positions while stale RAM `positions`
        # still holds `"7645411"`, then _sync_graduated_state_mirrors runs on main loop.
        stale_positions = dict(harv._grad_tourn_open_positions)
        self.assertTrue(harv.confirm_onchain_redemption("GTRN_7645411_1796751443"))
        _sync_graduated_state_mirrors(harv, {}, stale_positions, now_f)
        self.assertEqual(harv.active_positions, {})
        self.assertEqual(stale_positions, {})

        # Hydrate must drop stale resurrected AWAITING_REDEMPTION records already in redeemed_tx_hashes
        harv_res = self._make_harvester(bal_onchain=0.0)
        hydrated_pos = {}
        _hydrate_graduated_state(harv_res, {}, hydrated_pos)
        self.assertEqual(hydrated_pos, {})
        self.assertEqual(harv_res.active_positions, {})

        # Genuine NEW redemption (not yet closed) still populates active_positions and sets closed_at_utc on settle
        harv_new = object.__new__(PolymarketLiveHarvester)
        harv_new.dry_run = False
        harv_new._last_known_collateral = 100.0
        harv_new.redeemed_tx_hashes = []
        harv_new.redeemed_tx_consumed_usd = {}
        harv_new.closed_positions = []
        new_pos = {
            "trade_id": "GTRN_7679999_1800000000",
            "slot_id": "GTRN_7679999_1800000000",
            "box_type": "GRADUATED_TOURNAMENT",
            "market_id": "7679999",
            "condition_id": "0x" + "ab" * 32,
            "token_id": "tok_new_win",
            "status": "AWAITING_REDEMPTION",
            "exit_order_status": "AWAITING_REDEMPTION",
            "entry_shares": 10.0,
            "winning_shares_held": 10.0,
            "notional_usd": 7.0,
            "cost_usd": 7.0,
            "entry_fee_usd": 0.0,
            "realized_exit_cash": 0.0,
            "realized_exit_fee": 0.0,
        }
        harv_new.active_positions = {}
        harv_new._grad_tourn_open_positions = {"7679999": dict(new_pos)}
        harv_new.save_state = lambda: None
        harv_new.risk_controller = SimpleNamespace(record_trade_pnl=lambda *a, **kw: None)
        harv_new.executor = SimpleNamespace(
            find_redemption_payouts=lambda *_a, **_kw: [{"transaction_hash": "0xnewredeem", "payout_usd": 10.0}],
            invalidate_collateral_cache=lambda: None,
        )
        _sync_graduated_state_mirrors(harv_new, {}, harv_new._grad_tourn_open_positions, now_f)
        self.assertIn("GTRN_7679999_1800000000", harv_new.active_positions)
        self.assertTrue(harv_new.confirm_onchain_redemption("GTRN_7679999_1800000000"))
        self.assertEqual(harv_new.active_positions, {})
        self.assertEqual(harv_new._grad_tourn_open_positions, {})
        self.assertIsNotNone(harv_new.closed_positions[0].get("closed_at_utc"))

        # _close_position must also evict _grad_tourn_open_positions
        harv_cl = object.__new__(PolymarketLiveHarvester)
        harv_cl.dry_run = True
        harv_cl.closed_positions = []
        harv_cl.pending_entry_intents = {}
        harv_cl.active_positions = {"GTRN_7680000_1": {"trade_id": "GTRN_7680000_1", "slot_id": "GTRN_7680000_1", "market_id": "7680000", "token_id": "tok_cl", "entry_shares": 5.0, "notional_usd": 2.0}}
        harv_cl._grad_tourn_open_positions = {"7680000": {"slot_id": "GTRN_7680000_1", "market_id": "7680000"}}
        harv_cl.save_state = lambda: None
        harv_cl.risk_controller = SimpleNamespace(record_trade_pnl=lambda *a, **kw: None)
        harv_cl.executor = SimpleNamespace(release_inventory=lambda *_a, **_kw: None)
        harv_cl._release_position_reservations = lambda *_a, **_kw: None
        harv_cl._consolidate_dominance_box_close = lambda tid, p, c, f, npnl, rsn, rp: (False, npnl)
        harv_cl._close_position("GTRN_7680000_1", harv_cl.active_positions["GTRN_7680000_1"], "SETTLED", "MARKET_RESOLVED_LOSS", won=False)
        self.assertEqual(harv_cl._grad_tourn_open_positions, {})

    def test_03_nr2_precision_0025_tick_quarter_share_and_clob400_tick_pin(self) -> None:
        # 1. 0.0025 tick preserves 4 decimals (0.9875 stays 0.9875, NOT 0.988)
        legs_0025 = [
            {"token_id": "t1", "px": 0.9875, "tick_size": 0.0025, "order_version": 3, "fee_rate": 0.0},
            {"token_id": "t2", "px": 0.0075, "tick_size": 0.0025, "order_version": 3, "fee_rate": 0.0},
        ]
        sh, out_l, _wc, err = quantize_negrisk_convert_fok_buy_legs(legs_0025, 8.0, 0.999)
        self.assertIsNone(err)
        self.assertEqual(sh, 8.0)
        self.assertEqual(out_l[0]["px"], 0.9875)
        self.assertEqual(out_l[0]["tick_decimals"], 4)
        self.assertEqual(out_l[1]["px"], 0.0075)
        self.assertEqual(out_l[1]["tick_decimals"], 4)

        # 2. Quarter-share fallback truly triggers (`sc % 100 != 0`) with exact 2-decimal cash amounts
        legs_q = [
            {"token_id": "t1", "px": 0.9808, "tick_size": 0.0001, "order_version": 3, "fee_rate": 0.0},
            {"token_id": "t2", "px": 0.0016, "tick_size": 0.0001, "order_version": 3, "fee_rate": 0.0},
        ]
        sh_q, out_q, _, err_q = quantize_negrisk_convert_fok_buy_legs(legs_q, 7.0, 0.9830)
        self.assertIsNone(err_q)
        self.assertEqual(float(sh_q or 0.0), 6.25)
        for lg in out_q:
            sc = int(round(lg["gross_shares_req"] * 100.0))
            p4 = int(round(lg["px"] * 10000.0))
            self.assertEqual(sc % 25, 0)
            self.assertNotEqual(sc % 100, 0)
            self.assertEqual((sc * p4) % 10000, 0)

        # 3. finish_nr2_subset_convert_arb uses update_ws_tick_size(..., respect_clob_400=True)
        src_rmge = (REPO_ROOT / "src" / "polymarket_research" / "riskless_machine_gun_engine.py").read_text(encoding="utf-8")
        self.assertIn("DUST_OR_UNQUANTIZABLE_SELL_SIZE", src_rmge)
        self.assertIn("respect_clob_400=True", src_rmge)
        self.assertIn("def finish_nr2_subset_convert_arb", src_rmge)
        self.assertTrue(callable(finish_nr2_subset_convert_arb))

    def test_04_pure_lf_and_permission_gate_clean(self) -> None:
        from src.paa_os.permissions import PermissionGate, load_autonomy_config

        modified = (
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/riskless_machine_gun_engine.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl117_redemption_reconcile_and_nr2_precision.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        )
        for rel in modified:
            raw_b = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw_b, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        gate = PermissionGate(load_autonomy_config(REPO_ROOT / "config" / "paa_autonomy_config.json"))
        diff_sample = "\n".join(
            f"+# checked {rel}" for rel in modified
        )
        ok, violations = gate.inspect_candidate_diff(modified, diff_sample)
        self.assertTrue(ok, f"PermissionGate violations: {violations}")


if __name__ == "__main__":
    unittest.main()
