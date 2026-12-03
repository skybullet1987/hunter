"""PCL-046 Track 1 unit tests: D1 per-asset graduation isolation, BATCH_POST_ORDERS_FOK
unblock without allowing sequential live FOK, Exchange V3 gross-share & fast V2 balance check,
and post-V2-fix D1 reset timestamp governance/PermissionGate invariants.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_d1_and_r0_box_graduation_gate,
)


class TestPCL046D1UnblockAndV3Plumbing(unittest.TestCase):
    def test_per_asset_live_isolation_xrp_loss_does_not_block_eth_sol_btc_but_blocks_xrp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.enforce_standing_r0_mandate = True
            hv.closed_positions = [
                {
                    "trade_id": "D1_WS_XRP_1796147000_LEG_RESID",
                    "box_id": "D1_WS_XRP_1796147000",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "XRP",
                    "entry_ts": 1796147000.0,
                    "notional_usd": 1.87,
                    "net_pnl_usd": -1.87,
                    "won": False,
                    "status": "CLOSED",
                }
            ]
            hv._live_sleeve_grad_cache = None

            rb_gov = {
                "standing_r0_mandate_graduation_enabled": True,
                "paused_riskless_sleeves": [],
                "enable_exp_d1_bridge": True,
                "live_sleeve_reset_entry_ts": {"D1_SAME_ORACLE_DOMINANCE_BOX": 1796146500.0},
            }
            by_sl_map = {}
            by_da_map = {
                ast: {
                    "closed": 20,
                    "wins": 20,
                    "losses": 0,
                    "win_rate": 1.0,
                    "legging_adjusted_pnl_t1000_usd": 5.0,
                    "total_pnl_usd": 5.0,
                }
                for ast in ("ETH", "SOL", "BNB", "DOGE", "HYPE")
            }

            def _eval(asset_u: str):
                cand = {
                    "box_type": "DOMINANCE",
                    "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": asset_u,
                }
                return evaluate_d1_and_r0_box_graduation_gate(
                    hv,
                    cand,
                    box_type="DOMINANCE",
                    sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                    cand_asset=asset_u,
                    zero_fee_box=False,
                    zf_c1_merge_ok=False,
                    zf1_cap=0.985,
                    ft_cert_2l=False,
                    by_sl_map=by_sl_map,
                    by_da_map=by_da_map,
                    exp_d1=set(),
                    rb_gov_m=rb_gov,
                    rcfg_b1={},
                    enforce_paused_rb=True,
                    riskless_only_mode=True,
                    now_ts=1796150000.0,
                )

            # 1 attributed XRP loss blocks XRP only
            ok_xrp, _, rsn_xrp = _eval("XRP")
            self.assertFalse(ok_xrp)
            self.assertEqual(rsn_xrp, "D1_NOT_YET_8_OF_8_GRADUATED")

            # Clean assets (shadow-graduated ETH/SOL/BNB/DOGE/HYPE and standing-mandate BTC) remain allowed
            for clean_ast in ("BTC", "ETH", "SOL", "BNB", "DOGE", "HYPE"):
                ok_c, grad_c, rsn_c = _eval(clean_ast)
                self.assertTrue(ok_c, f"{clean_ast} should be allowed despite single XRP loss: {rsn_c}")
                self.assertTrue(grad_c)
                self.assertEqual(rsn_c, "")

            # 2nd post-reset loss on SOL (lv_l == 2 systemic) fails closed across ALL assets
            hv.closed_positions.append(
                {
                    "trade_id": "D1_WS_SOL_1796147500_LEG_RESID",
                    "box_id": "D1_WS_SOL_1796147500",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "SOL",
                    "entry_ts": 1796147500.0,
                    "notional_usd": 2.00,
                    "net_pnl_usd": -2.00,
                    "won": False,
                    "status": "CLOSED",
                }
            )
            hv._live_sleeve_grad_cache = None
            for ast_sys in ("BTC", "ETH", "SOL", "XRP"):
                ok_s, _, rsn_s = _eval(ast_sys)
                self.assertFalse(ok_s, f"{ast_sys} must fail closed when systemic lv_l == 2")
                self.assertEqual(rsn_s, "D1_NOT_YET_8_OF_8_GRADUATED")

            # Unattributed blank-asset loss fails closed across ALL assets
            hv.closed_positions = [
                {
                    "trade_id": "D1_BLANK_ASSET_LOSS",
                    "box_id": "D1_BLANK_ASSET",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "",
                    "entry_ts": 1796147600.0,
                    "notional_usd": 2.00,
                    "net_pnl_usd": -2.00,
                    "won": False,
                    "status": "CLOSED",
                }
            ]
            hv._live_sleeve_grad_cache = None
            for ast_u in ("BTC", "ETH", "XRP"):
                ok_u, _, rsn_u = _eval(ast_u)
                self.assertFalse(ok_u, f"{ast_u} must fail closed on blank-asset loss")
                self.assertEqual(rsn_u, "D1_NOT_YET_8_OF_8_GRADUATED")

            # Legacy 1-arg lambda mock on _live_sleeve_graduation_stats falls back cleanly without TypeError
            hv._live_sleeve_graduation_stats = lambda sl: (1, 0, 1, -1.87)
            ok_m, _, rsn_m = _eval("BTC")
            self.assertFalse(ok_m)
            self.assertEqual(rsn_m, "D1_NOT_YET_8_OF_8_GRADUATED")

    def test_d1_batch_post_unblocks_deep_balanced_5m_while_blocking_cheap_or_thin_sequential(self) -> None:
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            # Real-like unmocked client object (no _mock_children) with batch post capability
            hv.executor.client = types.SimpleNamespace(post_orders=lambda *a, **k: [])
            hv.executor._can_batch_post_dominance_box = lambda: True

            def _make_book(ask_px: float, ask_sz: float, bid_px: float, bid_sz: float):
                return {
                    "asks": [{"price": f"{ask_px:.3f}", "size": f"{ask_sz:.2f}"}],
                    "bids": [{"price": f"{bid_px:.3f}", "size": f"{bid_sz:.2f}"}],
                }

            def _run_step3(px_a: float, px_b: float, avail_sz: float, horizon_a: str = "5m", horizon_b: str = "15m"):
                tok_a, tok_b = "tok_a_5m", "tok_b_15m"
                bk_a = _make_book(px_a, avail_sz, max(0.01, px_a - 0.01), 200.0)
                bk_b = _make_book(px_b, avail_sz, max(0.01, px_b - 0.01), 200.0)
                cand = {
                    "box_id": "D1_TEST_BATCH",
                    "box_type": "DOMINANCE",
                    "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "XRP",
                    "leg_a_horizon": horizon_a,
                    "leg_b_horizon": horizon_b,
                    "pair_horizons": f"{horizon_a}_{horizon_b}",
                    "leg_a_token_id": tok_a,
                    "leg_b_token_id": tok_b,
                    "leg_a_market_id": "7477696",
                    "leg_b_market_id": "7477697",
                    "leg_a_label": "XRP_5M_UP",
                    "leg_b_label": "XRP_15M_DN",
                    "leg_a_fee_rate": 0.05,
                    "leg_b_fee_rate": 0.05,
                    "leg_a_fee_exponent": 1.0,
                    "leg_b_fee_exponent": 1.0,
                    "expiry_ts": 1_900_000_000.0,
                    "max_box_cost_net": 0.985,
                }
                s1 = {
                    "candidate_box": cand,
                    "box_type": "DOMINANCE",
                    "sleeve_src": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "cand_asset": "XRP",
                    "tok_a": tok_a,
                    "tok_b": tok_b,
                    "lbl_a": "XRP_5M_UP",
                    "lbl_b": "XRP_15M_DN",
                    "px_a_lim": px_a,
                    "px_b_lim": px_b,
                    "sh_req": 10.0,
                    "sh_a_gross": 10.2,
                    "sh_b_gross": 10.2,
                    "cap_net": 0.985,
                    "fresh_box_net": px_a + px_b + 0.01,
                    "avail_a": avail_sz,
                    "avail_b": avail_sz,
                    "fr_a": 0.05,
                    "fr_b": 0.05,
                    "fe_a": 1.0,
                    "fe_b": 1.0,
                    "ipc_age_ms": 5.0,
                    "is_live_ctf_box": False,
                    "now_ts": 1_899_999_700.0,
                    "dedupe_k": "D1_TEST_BATCH",
                    "own_grad": True,
                    "zero_fee_box": False,
                    "_ft_cert_2l": False,
                    "_v3_7d": set(),
                    "_zf1_cap": 0.985,
                    "_zf_c1_merge_ok": False,
                }
                s2 = {"s1": s1, "target_budget": 12.0, "rem_tte_s": 300.0, "need_books": False}
                out = hv._d1_step3_walk_and_call(s2, bk_a, bk_b, None, None, 0.0, 0.0, 1.0, 0)
                return out

            # 1) Deep balanced 5m fee-bearing box (px=0.45, 0.50; avail=100sh >= 1.5x) -> parallel batch allowed!
            ctx_ok = _run_step3(0.45, 0.50, 100.0, "5m", "15m")
            self.assertTrue(ctx_ok.get("_s3_ok"), f"Deep balanced 5m box should pass step3, got {ctx_ok}")
            self.assertTrue(ctx_ok["use_parallel_d1"])
            self.assertFalse(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, ctx_ok))

            # 2) Cheap-leg 5m box (px_a=0.16 < 0.20, replay of 7477696) -> sequential -> BLOCKED!
            ctx_cheap = _run_step3(0.16, 0.79, 100.0, "5m", "15m")
            self.assertTrue(ctx_cheap.get("_s3_ok"), ctx_cheap)
            self.assertFalse(ctx_cheap["use_parallel_d1"])
            self.assertTrue(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, ctx_cheap))

            # 3) Thin-depth 5m box (avail=11sh < 1.5x of 10sh) -> sequential -> BLOCKED!
            ctx_thin = _run_step3(0.45, 0.50, 11.0, "5m", "15m")
            self.assertTrue(ctx_thin.get("_s3_ok"), ctx_thin)
            self.assertFalse(ctx_thin["use_parallel_d1"])
            self.assertTrue(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, ctx_thin))

            # 4) 4h box -> sequential -> BLOCKED!
            ctx_4h = _run_step3(0.45, 0.50, 100.0, "4h", "4h")
            self.assertTrue(ctx_4h.get("_s3_ok"), ctx_4h)
            self.assertFalse(ctx_4h["use_parallel_d1"])
            self.assertTrue(hv._should_block_sequential_d1_live({"box_type": "DOMINANCE"}, ctx_4h))

    def test_v3_net_delivered_box_shares_no_haircut_and_fast_v2_balance(self) -> None:
        # Exchange V3 charges fees in pUSD cash -> 100% gross shares delivered
        self.assertAlmostEqual(
            PolymarketLiveExecutor._net_delivered_box_shares(11.6875, 0.0083865, True, order_version=3),
            11.6875,
            places=6,
        )
        # Exchange V2 keeps share-haircut behavior (including default 3-arg call: floor(11.6875*(1-0.0083865)*100)/100 = 11.58)
        self.assertAlmostEqual(
            PolymarketLiveExecutor._net_delivered_box_shares(11.6875, 0.0083865, True, order_version=2),
            11.58,
            places=6,
        )
        self.assertAlmostEqual(
            PolymarketLiveExecutor._net_delivered_box_shares(11.6875, 0.0083865, True),
            11.58,
            places=6,
        )

        # _build_atomic_box_success_dict marks V3 legs PUSD and V2 legs SHARES
        ctx = {
            "box_id": "D1_V3_CHECK",
            "worst_box_cost_net": 0.96,
            "explicit_gross": True,
            "legs": (
                ("tok_v3", "L1", 0.45, 10.0, 0.01, False),
                ("tok_v2", "L2", 0.50, 10.0, 0.01, False),
            ),
        }
        out = PolymarketLiveExecutor._build_atomic_box_success_dict(
            ctx, 10.0, 10.0, "oid1", {}, False, 9.9, 10.0, "oid2", {}, False, ov_1=3, ov_2=2
        )
        self.assertEqual(out["leg_1"]["entry_fee_asset"], "PUSD")
        self.assertEqual(out["leg_2"]["entry_fee_asset"], "SHARES")

        # Cached V3 get_conditional_balance short-circuits directly to POSITION_MANAGER_V2_ADDRESS
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = False
        ex.is_authenticated = True
        ex.signature_type = 3
        ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
        ex._order_version_cache = {"817082359392": 3}

        class _DummyClobClient:
            def __init__(self) -> None:
                self.get_bal_calls = 0
                self.upd_bal_calls = 0

            def get_balance_allowance(self, params):
                self.get_bal_calls += 1
                return {"balance": "0"}

            def update_balance_allowance(self, params):
                self.upd_bal_calls += 1

        dummy_cli = _DummyClobClient()
        ex.client = dummy_cli
        seen_contracts = []

        def _fake_onchain(token_id, contract_address=None):
            seen_contracts.append((token_id, contract_address))
            return 11.6875

        ex.get_onchain_erc1155_balance = _fake_onchain
        bal = ex.get_conditional_balance("817082359392")
        self.assertAlmostEqual(bal, 11.6875, places=6)
        self.assertEqual(seen_contracts, [("817082359392", ex.POSITION_MANAGER_V2_ADDRESS)])
        self.assertEqual(dummy_cli.get_bal_calls, 0)
        self.assertEqual(dummy_cli.upd_bal_calls, 0)

    def test_config_reset_passes_permission_gate_and_governance(self) -> None:
        cfg_path = Path("config/polymarket_strategy_and_risk.json")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["d1_max_box_cost_net"]), 0.985, places=6)
        self.assertTrue(bool(rb["d1_reject_sequential_fok_live"]))
        self.assertAlmostEqual(
            float(rb["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]),
            1796146500.0,
            places=2,
        )
        self.assertAlmostEqual(
            float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]),
            1796146500.0,
            places=2,
        )
        pg = PermissionGate()
        ok_diff, reasons_diff = pg.inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/polymarket_live_executor.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok_diff, f"PermissionGate diff rejected: {reasons_diff}")
        self.assertEqual(reasons_diff, [])
        ok_env, reasons_env = pg.inspect_config_envelope(cfg, cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope rejected: {reasons_env}")
        self.assertEqual(reasons_env, [])


if __name__ == "__main__":
    unittest.main()
