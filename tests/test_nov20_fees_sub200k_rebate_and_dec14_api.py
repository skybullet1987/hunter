"""
DOMINUS — Surgical Verification Suite for Nov 20, 2026 Fee Schedule Truth,
Sub-$200k Maker Rebate Gate, `/clob-markets` + `base_fee=1000` Placeholder Guard,
and Dec 14, 2026 Nex `associate_trades` Deprecation Hardening.
"""

from __future__ import annotations

import asyncio
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import tempfile
import types
import unittest
from unittest import mock

from src.polymarket_research.market_math_and_ticks import (
    CANONICAL_FEE_SCHEDULES_BPS,
    DEFAULT_CRYPTO_FEE_RATE,
    DEFAULT_POLITICS_ELECTIONS_FEE_RATE,
    DEFAULT_SPORTS_FEE_RATE,
    MAKER_REBATE_MIN_30D_WV_USD,
    account_maker_rebate_tier_rate,
    compute_v2_maker_rebate_per_share,
    estimate_maker_rebate_per_share,
    estimate_maker_rebate_share_frac,
    extract_order_avg_fill_price,
    extract_order_fill_ids,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor


class TestNov20FeesSub200kRebateAndDec14Api(unittest.TestCase):
    def test_01_nov20_canonical_fee_schedules_and_defaults(self) -> None:
        self.assertAlmostEqual(DEFAULT_CRYPTO_FEE_RATE, 0.01, places=6)
        self.assertAlmostEqual(DEFAULT_SPORTS_FEE_RATE, 0.05, places=6)
        self.assertAlmostEqual(DEFAULT_POLITICS_ELECTIONS_FEE_RATE, 0.05, places=6)
        self.assertEqual(CANONICAL_FEE_SCHEDULES_BPS["crypto_btc_5m_15m_fees"], (500.0, 1.0))
        for ft_1pct in (
            "crypto_fees",
            "crypto_fees_v2",
            "politics_fees",
            "mentions_fees",
            "culture_fees",
            "economics_fees",
            "weather_fees",
            "weather_fees_v2",
        ):
            self.assertEqual(CANONICAL_FEE_SCHEDULES_BPS[ft_1pct], (100.0, 1.0), ft_1pct)
        for ft_5pct in (
            "sports_fees_v3",
            "politics_elections_fees",
            "finance_prices_fees",
            "tech_fees",
            "general_fees",
        ):
            self.assertEqual(CANONICAL_FEE_SCHEDULES_BPS[ft_5pct], (500.0, 1.0), ft_5pct)

    def test_02_sub_200k_account_maker_rebate_gate(self) -> None:
        self.assertEqual(MAKER_REBATE_MIN_30D_WV_USD, 200_000.0)
        self.assertEqual(account_maker_rebate_tier_rate(0.0), 0.0)
        self.assertEqual(account_maker_rebate_tier_rate(210.36), 0.0)
        self.assertEqual(account_maker_rebate_tier_rate(199_999.99), 0.0)
        self.assertAlmostEqual(account_maker_rebate_tier_rate(200_000.0), 0.03, places=6)
        self.assertAlmostEqual(account_maker_rebate_tier_rate(1_000_000.0), 0.07, places=6)
        self.assertAlmostEqual(account_maker_rebate_tier_rate(4_000_000.0), 0.10, places=6)
        self.assertAlmostEqual(account_maker_rebate_tier_rate(10_000_000.0), 0.15, places=6)
        self.assertEqual(compute_v2_maker_rebate_per_share(0.50, 0.05, 1.0, rolling_30d_maker_wv_usd=5000.0), 0.0)
        self.assertEqual(estimate_maker_rebate_share_frac(500.0, 1.0, rolling_30d_maker_wv_usd=0.0), 0.0)
        self.assertEqual(estimate_maker_rebate_per_share(0.50, 500.0, 1.0, rolling_30d_maker_wv_usd=0.0), 0.0)
        self.assertAlmostEqual(
            estimate_maker_rebate_per_share(0.50, 500.0, 1.0, rolling_30d_maker_wv_usd=250_000.0),
            0.03 * 0.05 * 0.25,
            places=8,
        )

    def test_03_resolve_token_fee_rate_async_avoids_1000bps_placeholder_trap(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as td:
                ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(_Path(td) / "orders.jsonl"))
                ex.dry_run = False
                ex.is_authenticated = False
                ex.client = types.SimpleNamespace(
                    host="https://clob.polymarket.com",
                    get_clob_market_info=lambda cid: {"fd": {"r": 0.01, "e": 1}},
                    get_fee_rate_bps=lambda tok: 1000,
                    get_fee_exponent=lambda tok: 1.0,
                )

                # Case A: hex condition_id -> /clob-markets/{cid} returns exact fd.r=0.01
                async def _fake_get_hex(url: str):
                    resp = mock.MagicMock()
                    resp.status_code = 200
                    resp.content = None
                    if "/clob-markets/" in url:
                        resp.json.return_value = {"fd": {"r": 0.01, "e": 1}, "tbf": 1000}
                    else:
                        resp.json.return_value = {"base_fee": 1000}
                    return resp

                fake_cli = mock.MagicMock()
                fake_cli.get = _fake_get_hex
                ex.get_async_client = lambda: fake_cli
                ex._fee_cache = {}

                res_hex = await ex.resolve_token_fee_rate_async("tok_eth_15m", condition_id="0xabc123")
                self.assertEqual(res_hex, (0.01, 1.0))

                # Case B: numeric market_id -> /fee-rate returns base_fee=1000 placeholder;
                # MUST NOT cache 0.10 (10%)! Must fall through to get_market_fee_params -> 0.01!
                ex._fee_cache = {}
                ex._gamma_cid_map = {"7550001": "0xabc123"}
                res_num = await ex.resolve_token_fee_rate_async("tok_eth_num", condition_id="7550001")
                self.assertEqual(res_num, (0.01, 1.0))

                # Case C: Gamma feeSchedule beats 1000 bps SDK fallback when get_clob_market_info absent
                ex._fee_cache = {}
                ex._gamma_cid_map = {}
                ex.client = types.SimpleNamespace(
                    host="https://clob.polymarket.com",
                    get_fee_rate_bps=lambda tok: 1000,
                    get_fee_exponent=lambda tok: 1.0,
                )
                g_resp = mock.MagicMock()
                g_resp.content = None
                g_resp.json.return_value = {
                    "conditionId": "0xdef456",
                    "feesEnabled": True,
                    "feeSchedule": {"rate": 0.01, "exponent": 1},
                }
                ex._sync_session = mock.MagicMock()
                ex._sync_session.get = mock.MagicMock(return_value=g_resp)
                res_gamma = ex.get_market_fee_params("7550002", "tok_wx_1")
                self.assertEqual(res_gamma, (0.01, 1.0))

        asyncio.run(_run())

    def test_04_dec14_nex_associate_trades_deprecation_hardening(self) -> None:
        self.assertEqual(extract_order_fill_ids({"fill_ids": ["f1", "f2"], "associate_trades": ["old"]}), ["f1", "f2"])
        self.assertEqual(extract_order_fill_ids({"trades": ["t1"]}), ["t1"])
        self.assertEqual(extract_order_fill_ids({"associate_trades": ["legacy_1"]}), ["legacy_1"])
        self.assertEqual(extract_order_fill_ids({}), [])

        self.assertAlmostEqual(
            extract_order_avg_fill_price({"avg_fill_price": "0.985", "associate_trades_avg_price": "0.91"}, 0.5),
            0.985,
            places=6,
        )
        self.assertAlmostEqual(
            extract_order_avg_fill_price({"price": "0.992"}, 0.5),
            0.992,
            places=6,
        )
        self.assertAlmostEqual(
            extract_order_avg_fill_price({}, 0.975),
            0.975,
            places=6,
        )

        # Purged zero-fill guard stays fail-closed if fill_ids or trades present even without associate_trades
        from src.polymarket_research.riskless_protocol_v2_expansion import is_verified_zero_fill_cancel_purge

        ex_stub = mock.MagicMock()
        self.assertFalse(
            is_verified_zero_fill_cancel_purge(
                ex_stub,
                "oid_1",
                0.0,
                "order already canceled or matched",
                {"fill_ids": ["fill_99"]},
                token_id="tok_1",
            )
        )
        self.assertFalse(
            is_verified_zero_fill_cancel_purge(
                ex_stub,
                "oid_2",
                0.0,
                "order already canceled or matched",
                {"trades": ["tr_1"]},
                token_id="tok_1",
            )
        )


if __name__ == "__main__":
    unittest.main()
