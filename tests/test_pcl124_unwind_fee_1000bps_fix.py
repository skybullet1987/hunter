"""
PCL-124 Regression Suite:
Verifies `PolymarketLiveExecutor.execute_unwind_order` never accepts or caches Polymarket
Protocol V2's `1000 bps` (`0.10`) signing-cap placeholder (which caused exact `2.0x` fee
over-estimates on `sports_fees_v3` `0.05` unwinds in PCL-121).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor


class _LiveClobStub:
    """Minimal non-MagicMock CLOB client stub returning Protocol V2 1000 bps signing cap."""

    def __init__(self, fee_rate_bps: float = 1000.0, fee_exponent: float = 1.0) -> None:
        self._fee_rate_bps = fee_rate_bps
        self._fee_exponent = fee_exponent
        self._ClobClient__token_condition_map: dict[str, str] = {}
        self.next_post_resp: dict = {}

    def get_fee_rate_bps(self, _tok: str) -> float:
        return self._fee_rate_bps

    def get_fee_exponent(self, _tok: str) -> float:
        return self._fee_exponent

    def create_order(self, order_args, _opts=None):
        return {"signed": True, "price": order_args.price, "size": order_args.size}

    def post_order(self, _signed, _order_type, **_kw):
        return dict(self.next_post_resp)


def _mk_live_exec(fee_bps: float = 1000.0) -> PolymarketLiveExecutor:
    ex = PolymarketLiveExecutor(dry_run=True)
    ex.dry_run = False
    ex.is_authenticated = True
    ex.client = _LiveClobStub(fee_rate_bps=fee_bps)
    ex._fee_cache = {}
    ex.get_unreserved_conditional_balance = lambda _tok: 100.0
    ex.quantize_order_price = lambda px, _tok, rounding=None: float(px)
    ex.get_token_tick_size = lambda _tok, price_hint=None: 0.01
    ex.get_token_neg_risk = lambda _tok, neg_risk=None: False
    ex.get_token_order_version = lambda _tok: 2
    ex._log_order = lambda _res: None
    return ex


class TestPCL124UnwindFee1000BpsFix(unittest.TestCase):
    def test_01_replay_pcl121_three_sports_fees_v3_unwinds_exact_onchain_fees(self) -> None:
        """Exact replay of the 3 PCL-121 T4G unwinds when SDK returns Protocol V2 1000 bps."""
        cases = [
            # (token_id, shares, price, expected_onchain_fee)
            ("TOK_7653231", 17.0, 0.46, 0.21114),
            ("TOK_7654327", 11.0, 0.73, 0.10841),
            ("TOK_7676436", 10.0, 0.72, 0.10080),
        ]
        for tok, sh, px, exp_fee in cases:
            ex = _mk_live_exec(fee_bps=1000.0)
            ex.client.next_post_resp = {
                "orderID": f"OID_{tok}",
                "status": "MATCHED",
                "makingAmount": str(sh),
                "takingAmount": f"{sh * px:.4f}",
            }
            fake_resp = mock.MagicMock()
            fake_resp.content = None
            fake_resp.json.return_value = [{"feeType": "sports_fees_v3", "feesEnabled": True}]
            with mock.patch("src.polymarket_research.polymarket_live_executor.requests.get", return_value=fake_resp):
                ex._sync_session = mock.MagicMock()
                ex._sync_session.get.return_value = fake_resp
                res = ex.execute_unwind_order(token_id=tok, size=sh, side="SELL", min_price=px, strict_fok=True)
            self.assertTrue(res["success"], res)
            self.assertAlmostEqual(res["fee_usd"], exp_fee, places=5)
            # Fee cache must hold 0.05 (NOT poisoned 0.10!)
            self.assertAlmostEqual(ex._fee_cache[tok][0], 0.05, places=6)

    def test_02_1000bps_fallback_without_gamma_never_poisons_fee_cache(self) -> None:
        """If Gamma fails and SDK returns 1000 bps, fall back to 0.05 WITHOUT caching 0.10."""
        ex = _mk_live_exec(fee_bps=1000.0)
        ex.client.next_post_resp = {
            "orderID": "OID_NO_GAMMA",
            "status": "MATCHED",
            "makingAmount": "17.0",
            "takingAmount": "7.82",
        }
        ex._sync_session = mock.MagicMock()
        ex._sync_session.get.side_effect = RuntimeError("gamma timeout")
        res = ex.execute_unwind_order(token_id="TOK_OFFLINE", size=17.0, side="SELL", min_price=0.46, strict_fok=True)
        self.assertTrue(res["success"])
        self.assertAlmostEqual(res["fee_usd"], 0.21114, places=5)
        self.assertNotIn("TOK_OFFLINE", ex._fee_cache)

    def test_03_gamma_zero_fees_and_crypto_schedule_and_poisoned_cache_ignored(self) -> None:
        """Pre-poisoned 0.10 cache entry is ignored; Gamma zero_fees resolves to $0.00 and crypto to 0.072."""
        ex = _mk_live_exec(fee_bps=1000.0)
        ex._fee_cache["TOK_ZERO"] = (0.10, 1.0)  # pre-poisoned 1000 bps entry!
        ex._fee_cache["TOK_CRYPTO"] = (0.10, 1.0)

        fake_zero = mock.MagicMock()
        fake_zero.content = None
        fake_zero.json.return_value = [{"feeType": "zero_fees", "feesEnabled": False, "conditionId": "0x" + "1" * 64}]
        ex._sync_session = mock.MagicMock()
        ex._sync_session.get.return_value = fake_zero
        r_z, e_z = ex._resolve_unwind_fee_params("TOK_ZERO")
        self.assertEqual((r_z, e_z), (0.0, 1.0))
        self.assertEqual(ex._fee_cache["TOK_ZERO"], (0.0, 1.0))

        fake_cry = mock.MagicMock()
        fake_cry.content = None
        fake_cry.json.return_value = [{"feeSchedule": {"rate": 0.072, "exponent": 1.0}, "feesEnabled": True}]
        ex._sync_session.get.return_value = fake_cry
        r_c, e_c = ex._resolve_unwind_fee_params("TOK_CRYPTO")
        self.assertAlmostEqual(r_c, 0.072, places=6)
        self.assertAlmostEqual(e_c, 1.0, places=6)

    def test_04_valid_sub_1000bps_sdk_rate_used_when_gamma_empty(self) -> None:
        """Genuine sub-1000 bps SDK fee (e.g. 300 bps = 3%) still resolves cleanly when Gamma returns empty."""
        ex = _mk_live_exec(fee_bps=300.0)
        fake_empty = mock.MagicMock()
        fake_empty.content = None
        fake_empty.json.return_value = []
        ex._sync_session = mock.MagicMock()
        ex._sync_session.get.return_value = fake_empty
        r_s, e_s = ex._resolve_unwind_fee_params("TOK_300")
        self.assertAlmostEqual(r_s, 0.03, places=6)
        self.assertAlmostEqual(e_s, 1.0, places=6)
        self.assertAlmostEqual(ex._fee_cache["TOK_300"][0], 0.03, places=6)

    def test_05_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE

        rel = "tests/test_pcl124_unwind_fee_1000bps_fix.py"
        self.assertIn(rel, DEPLOY_MANIFEST)
        self.assertIn(rel, LOCAL_DEPLOYED_MODELS_QA_GATE)
        for p_rel in (
            "src/polymarket_research/polymarket_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            rel,
        ):
            self.assertNotIn(b"\r\n", (REPO_ROOT / p_rel).read_bytes(), f"CRLF in {p_rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        ok, viols = PermissionGate().inspect_candidate_diff(
            [
                "src/polymarket_research/polymarket_live_executor.py",
                "scripts/deploy_polymarket_live.py",
                "POLICY_CHANGE_LEDGER.md",
                "ops/autonomy/POLICY_CHANGE_LEDGER.md",
                rel,
            ],
            diff_text="",
        )
        self.assertTrue(ok, f"PermissionGate rejected PCL-124: {viols}")
        self.assertEqual(viols, [])


if __name__ == "__main__":
    unittest.main()
