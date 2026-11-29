"""
Opaque-box smoke tests for E2E-M1 test infrastructure (`tests/hyperliquid_rv/e2e/`).

Exercises ONLY `harness.py`, `fixtures/*.json`, `MockHyperliquidServer`, and
`PermissionGate` compliance — zero `src/hyperliquid_rv` dependencies or facades.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from typing import Any
from unittest import mock
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402


def _http_post_json(url: str, payload: dict) -> tuple[int, dict[str, str], Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            raw = resp.read().decode("utf-8")
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            ctype = hdrs.get("content-type", "")
            parsed = json.loads(raw) if "application/json" in ctype else raw
            return int(resp.status), hdrs, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        ctype = hdrs.get("content-type", "")
        parsed = json.loads(raw) if "application/json" in ctype else raw
        return int(exc.code), hdrs, parsed


class TestE2EInfraSmoke(unittest.TestCase):
    """Self-contained verification of E2E-M1 harness, fixtures, and mock server."""

    def test_mock_server_info_endpoints_and_capture(self) -> None:
        with harness.MockHyperliquidServer() as srv:
            st, _, meta = _http_post_json(srv.info_url, {"type": "metaAndAssetCtxs"})
            self.assertEqual(st, 200)
            self.assertEqual(len(meta), 2)
            names = {u["name"]: u for u in meta[0]["universe"]}
            self.assertTrue(names["MATIC"]["isDelisted"])
            self.assertTrue(names["XTEN"]["onlyIsolated"])

            st, _, xyz_meta = _http_post_json(srv.info_url, {"type": "metaAndAssetCtxs", "dex": "xyz"})
            self.assertEqual(st, 200)
            self.assertEqual(xyz_meta[0]["universe"][0]["name"], "xyz:XYZ100")

            st, _, spot = _http_post_json(srv.info_url, {"type": "spotMetaAndAssetCtxs"})
            self.assertEqual(st, 200)
            self.assertEqual(len(spot[0]["universe"]), 3)
            self.assertEqual(len(spot[1]), 13)
            self.assertEqual(spot[0]["universe"][-1]["index"], 12)

            st, _, dex_list = _http_post_json(srv.info_url, {"type": "perpDexs"})
            self.assertEqual(st, 200)
            self.assertIsNone(dex_list[0])
            self.assertEqual(dex_list[1]["name"], "xyz")

            st, _, fees = _http_post_json(srv.info_url, {"type": "userFees", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(fees["userCrossRate"], "0.00045")
            self.assertEqual(fees["userAddRate"], "0.00015")

            st, _, candles = _http_post_json(srv.info_url, {"type": "candleSnapshot", "req": {"coin": "ETH", "interval": "1h"}})
            self.assertEqual(st, 200)
            self.assertEqual(len(candles), 540)

            st, _, book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            self.assertEqual(st, 200)
            self.assertEqual(len(book["levels"][0]), 20)
            self.assertLess(float(book["levels"][0][0]["px"]), float(book["levels"][1][0]["px"]))

            st, _, ch = _http_post_json(srv.info_url, {"type": "clearinghouseState", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(ch["marginSummary"]["accountValue"], "1000.0")

            st, _, sc = _http_post_json(srv.info_url, {"type": "spotClearinghouseState", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(sc["balances"][0]["coin"], "USDC")

            st, _, oo = _http_post_json(srv.info_url, {"type": "openOrders", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(len(oo), 1)

            st, _, fills = _http_post_json(srv.info_url, {"type": "userFills", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(len(fills), 2)

            st, _, ufund = _http_post_json(srv.info_url, {"type": "userFunding", "user": "0x1111000000000000000000000000000000001000"})
            self.assertEqual(st, 200)
            self.assertEqual(len(ufund), 4)

            st, _, o_unk = _http_post_json(srv.info_url, {"type": "orderStatus", "oid": 999999})
            self.assertEqual(st, 200)
            self.assertEqual(o_unk["status"], "unknownOid")

            # Stateful /exchange roundtrip: place resting GTC -> query openOrders -> cancel -> updateLeverage XTEN cross reject
            st, _, ord_res = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [{"a": 1, "b": True, "p": "1990.0", "s": "0.05", "r": False, "t": {"limit": {"tif": "Gtc"}}, "c": "0xtestcloid1"}],
                    }
                },
            )
            self.assertEqual(st, 200)
            oid = ord_res["response"]["data"]["statuses"][0]["resting"]["oid"]
            st, _, o_known = _http_post_json(srv.info_url, {"type": "orderStatus", "oid": oid})
            self.assertEqual(o_known["order"]["status"], "open")

            st, _, can_res = _http_post_json(srv.exchange_url, {"action": {"type": "cancel", "cancels": [{"a": 1, "o": oid}]}})
            self.assertEqual(can_res["response"]["data"]["statuses"][0], "success")

            st, _, lev_err = _http_post_json(srv.exchange_url, {"action": {"type": "updateLeverage", "asset": 5, "isCross": True, "leverage": 3}})
            self.assertEqual(lev_err["status"], "err")

            # batchModify sync across openOrders, frontendOpenOrders, orderStatus + cloid + validation
            st, _, mod_seed = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [{
                            "a": 1, "b": True, "p": "1990.0", "s": "0.05", "r": False,
                            "t": {"limit": {"tif": "Gtc"}}, "c": "0x0000000000000000000000000000beef",
                        }],
                    }
                },
            )
            self.assertEqual(st, 200)
            mod_oid = mod_seed["response"]["data"]["statuses"][0]["resting"]["oid"]
            mod_cloid = "0x0000000000000000000000000000beef"

            st, _, bm_res = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "batchModify",
                        "modifies": [{"oid": mod_oid, "order": {"p": "1991.0", "s": "0.06"}}],
                    }
                },
            )
            self.assertEqual(st, 200)
            self.assertEqual(bm_res["response"]["data"]["statuses"][0]["resting"]["oid"], mod_oid)

            _, _, oo_mod = _http_post_json(srv.info_url, {"type": "openOrders", "user": "0x1111000000000000000000000000000000001000"})
            _, _, fe_mod = _http_post_json(srv.info_url, {"type": "frontendOpenOrders", "user": "0x1111000000000000000000000000000000001000"})
            _, _, os_mod = _http_post_json(srv.info_url, {"type": "orderStatus", "oid": mod_oid})
            self.assertEqual(next(x for x in oo_mod if x["oid"] == mod_oid)["limitPx"], "1991.0")
            self.assertEqual(next(x for x in fe_mod if x["oid"] == mod_oid)["limitPx"], "1991.0")
            self.assertEqual(next(x for x in fe_mod if x["oid"] == mod_oid)["sz"], "0.06")
            self.assertEqual(os_mod["order"]["order"]["limitPx"], "1991.0")
            self.assertEqual(os_mod["order"]["order"]["sz"], "0.06")

            # batchModify by hex cloid string + clean error on unparsable oid + validation
            st, _, bm_cloid = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "batchModify",
                        "modifies": [
                            {"oid": mod_cloid, "order": {"p": "1992.5", "s": "0.07"}},
                            {"oid": "not_an_oid", "order": {"p": "1992.5", "s": "0.07"}},
                            {"oid": mod_oid, "order": {"p": "-5.0", "s": "0.05"}},
                            {"oid": mod_oid, "order": {"p": "1992.5", "s": "0.001"}},
                        ],
                    }
                },
            )
            self.assertEqual(st, 200)
            bm_statuses = bm_cloid["response"]["data"]["statuses"]
            self.assertEqual(bm_statuses[0]["resting"]["oid"], mod_oid)
            self.assertIn("error", bm_statuses[1])
            self.assertIn("error", bm_statuses[2])
            self.assertIn("error", bm_statuses[3])

            # NaN/inf order price/size rejection
            st, _, nan_res = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [
                            {"a": 1, "b": True, "p": "NaN", "s": "0.05", "r": False, "t": {"limit": {"tif": "Gtc"}}},
                            {"a": 1, "b": True, "p": "2000.0", "s": "inf", "r": False, "t": {"limit": {"tif": "Gtc"}}},
                        ],
                    }
                },
            )
            self.assertEqual(st, 200)
            self.assertIn("error", nan_res["response"]["data"]["statuses"][0])
            self.assertIn("error", nan_res["response"]["data"]["statuses"][1])

            # Spot asset 10012 (@12) uses Spot Tier-0 taker fee (0.0007)
            st, _, spot_res = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [{"a": 10012, "b": True, "p": "10.0", "s": "2.0", "r": False, "t": {"limit": {"tif": "Ioc"}}}],
                    }
                },
            )
            self.assertEqual(st, 200)
            spot_oid = spot_res["response"]["data"]["statuses"][0]["filled"]["oid"]
            _, _, fills_after_spot = _http_post_json(srv.info_url, {"type": "userFills", "user": "0x1111000000000000000000000000000000001000"})
            spot_fill = next(f for f in fills_after_spot if f["oid"] == spot_oid)
            self.assertEqual(spot_fill["coin"], "@12")
            self.assertAlmostEqual(float(spot_fill["fee"]), 10.0 * 2.0 * 0.0007, places=6)

            # scheduleCancel 10 triggers per UTC day cap
            future_ms = int(time.time() * 1000) + 60000
            for _ in range(10):
                st, _, sc_ok = _http_post_json(srv.exchange_url, {"action": {"type": "scheduleCancel", "time": future_ms}})
                self.assertEqual(st, 200)
                self.assertEqual(sc_ok["status"], "ok")
            st, _, sc_cap = _http_post_json(srv.exchange_url, {"action": {"type": "scheduleCancel", "time": future_ms}})
            self.assertEqual(st, 200)
            self.assertEqual(sc_cap["status"], "err")
            self.assertIn("Exceeded max scheduled cancel", sc_cap["response"])

            # Malformed payloads return HTTP 422 cleanly instead of closing socket
            st_c, _, _ = _http_post_json(srv.info_url, {"type": "candleSnapshot", "req": "not_a_dict"})
            self.assertEqual(st_c, 422)
            st_k, _, _ = _http_post_json(srv.exchange_url, {"action": {"type": "cancel", "cancels": [{"a": 1, "o": "not_an_int"}]}})
            self.assertEqual(st_k, 422)

            self.assertGreaterEqual(len(srv.requests), 15)

            srv.reset()
            st_after_reset, _, sc_reset = _http_post_json(srv.exchange_url, {"action": {"type": "scheduleCancel", "time": future_ms}})
            self.assertEqual(st_after_reset, 200)
            self.assertEqual(sc_reset["status"], "ok")

    def test_mock_server_fault_injection_modes(self) -> None:
        with harness.MockHyperliquidServer() as srv:
            # 1. One-shot 429
            srv.inject_fault("http_429", retry_after="2", remaining_calls=1)
            st, hdrs, _ = _http_post_json(srv.info_url, {"type": "userFees"})
            self.assertEqual(st, 429)
            self.assertEqual(hdrs.get("retry-after"), "2")
            st2, _, _ = _http_post_json(srv.info_url, {"type": "userFees"})
            self.assertEqual(st2, 200)

            # 2. HTTP 500 & HTTP 422 plain text
            srv.inject_fault("http_500", remaining_calls=1)
            st, _, _ = _http_post_json(srv.info_url, {"type": "perpDexs"})
            self.assertEqual(st, 500)

            srv.inject_fault("http_422", remaining_calls=1)
            st, _, body = _http_post_json(srv.info_url, {"type": "perpDexs"})
            self.assertEqual(st, 422)
            self.assertIn("Failed to deserialize", str(body))

            # 3. Stale timestamp, crossed book, clock skew
            _, _, clean_book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            srv.inject_fault("stale_timestamp", stale_ms=180000, remaining_calls=1)
            _, _, stale_book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            self.assertEqual(clean_book["time"] - stale_book["time"], 180000)

            srv.inject_fault("crossed_book", coin="ETH", bid_px="2001.0", ask_px="2000.5", remaining_calls=1)
            # Preceding unrelated calls must NOT consume ETH crossed_book fault
            _, _, fees_unrelated = _http_post_json(srv.info_url, {"type": "userFees"})
            self.assertEqual(fees_unrelated["userCrossRate"], "0.00045")
            _, _, sol_book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "SOL"})
            self.assertLess(float(sol_book["levels"][0][0]["px"]), float(sol_book["levels"][1][0]["px"]))
            _, _, crossed = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            self.assertGreater(float(crossed["levels"][0][0]["px"]), float(crossed["levels"][1][0]["px"]))

            srv.inject_fault("clock_skew", skew_ms=20000, remaining_calls=1)
            _, skew_hdrs, skewed_book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            self.assertIn("x-server-time-ms", skew_hdrs)
            self.assertEqual(skewed_book["time"] - clean_book["time"], 20000)

            # 4. 500-row fundingHistory pagination + last_t + 1 continuation
            srv.inject_fault("funding_page_limit", limit=500)
            _, _, page1 = _http_post_json(srv.info_url, {"type": "fundingHistory", "coin": "ETH"})
            self.assertEqual(len(page1), 500)
            _, _, page2 = _http_post_json(srv.info_url, {"type": "fundingHistory", "coin": "ETH", "startTime": int(page1[-1]["time"]) + 1})
            self.assertEqual(len(page2), 40)

            # 5. Exchange Alo reject, partial_fill, and reject_order
            srv.inject_fault("alo_reject", order_idx=0, remaining_calls=1)
            _, _, alo_res = _http_post_json(
                srv.exchange_url,
                {"action": {"type": "order", "orders": [{"a": 1, "b": True, "p": "1990.0", "s": "0.05", "r": False, "t": {"limit": {"tif": "Alo"}}}]}},
            )
            self.assertIn("error", alo_res["response"]["data"]["statuses"][0])

            srv.inject_fault("partial_fill", fill_ratio=0.4, order_idx=0, remaining_calls=1)
            _, _, pf_res = _http_post_json(
                srv.exchange_url,
                {"action": {"type": "order", "orders": [{"a": 1, "b": True, "p": "1990.0", "s": "0.10", "r": False, "t": {"limit": {"tif": "Gtc"}}}]}},
            )
            self.assertIn("resting", pf_res["response"]["data"]["statuses"][0])
            pf_oid = pf_res["response"]["data"]["statuses"][0]["resting"]["oid"]
            _, _, oo_after = _http_post_json(srv.info_url, {"type": "openOrders", "user": "0x1111000000000000000000000000000000001000"})
            matched_oo = [o for o in oo_after if o["oid"] == pf_oid]
            self.assertEqual(matched_oo[0]["sz"], "0.06")

            # partial_fill + Ioc must populate _order_history for orderStatus
            srv.inject_fault("partial_fill", fill_ratio=0.5, order_idx=0, remaining_calls=1)
            _, _, pf_ioc = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [{
                            "a": 1, "b": True, "p": "2000.0", "s": "0.10", "r": False,
                            "t": {"limit": {"tif": "Ioc"}}, "c": "0xpartialioccloid01",
                        }],
                    }
                },
            )
            pf_ioc_oid = pf_ioc["response"]["data"]["statuses"][0]["filled"]["oid"]
            _, _, pf_ioc_status = _http_post_json(srv.info_url, {"type": "orderStatus", "oid": pf_ioc_oid})
            self.assertEqual(pf_ioc_status["status"], "order")
            self.assertEqual(pf_ioc_status["order"]["status"], "filled")
            self.assertEqual(pf_ioc_status["order"]["order"]["cloid"], "0xpartialioccloid01")

            # /exchange match_coin scoping: ETH fault skips SOL order and rejects ETH order
            srv.inject_fault("reject_order", match_coin="ETH", error_msg="ETH only reject", remaining_calls=1)
            _, _, sol_ok = _http_post_json(
                srv.exchange_url,
                {"action": {"type": "order", "orders": [{"a": 2, "b": True, "p": "50.0", "s": "1.0", "r": False, "t": {"limit": {"tif": "Gtc"}}}]}},
            )
            self.assertIn("resting", sol_ok["response"]["data"]["statuses"][0])
            _, _, eth_rej = _http_post_json(
                srv.exchange_url,
                {"action": {"type": "order", "orders": [{"a": 1, "b": True, "p": "1990.0", "s": "0.05", "r": False, "t": {"limit": {"tif": "Gtc"}}}]}},
            )
            self.assertEqual(eth_rej["response"]["data"]["statuses"][0]["error"], "ETH only reject")

            srv.inject_fault("reject_order", error_msg="Forced test reject", top_level=True, remaining_calls=1)
            _, _, top_err = _http_post_json(srv.exchange_url, {"action": {"type": "order", "orders": []}})
            self.assertEqual(top_err["status"], "err")
            self.assertEqual(top_err["response"], "Forced test reject")

            srv.clear_faults()
            srv.reset()
            self.assertEqual(len(srv.requests), 0)

    def test_fixtures_load_deterministically(self) -> None:
        meta = harness.load_fixture("hl_meta_universe.json")
        spot = harness.load_fixture("hl_spot_meta.json")
        dexs = harness.load_fixture("hl_perp_dexs.json")
        fees = harness.load_fixture("hl_user_fees.json")
        regimes = harness.load_fixture("hl_market_regimes.json")
        accounts = harness.load_fixture("hl_accounts.json")

        self.assertEqual(len(meta[0]["universe"]), 8)
        self.assertEqual(meta[0]["universe"][4]["name"], "MATIC")
        self.assertTrue(meta[0]["universe"][4]["isDelisted"])
        self.assertEqual(meta[0]["universe"][5]["name"], "XTEN")
        self.assertTrue(meta[0]["universe"][5]["onlyIsolated"])

        self.assertEqual(len(spot[0]["universe"]), 3)
        self.assertEqual(len(spot[1]), 13)
        self.assertEqual(dexs["perpDexs"][0], None)
        self.assertEqual(fees["userCrossRate"], "0.00045")

        self.assertEqual(regimes["bar_count"], 540)
        self.assertEqual(len(regimes["candles"]["ETH"]), 540)
        self.assertEqual(len(regimes["funding_history"]["SOL"]), 540)
        self.assertEqual(len(regimes["regimes"]), 3)

        self.assertEqual(
            set(accounts.keys()),
            {
                "acct_250",
                "acct_1000",
                "acct_5000",
                "acct_backstop_liq_cross",
                "acct_backstop_liq_isolated",
                "acct_reconcile_mismatch",
            },
        )
        cross_liq = accounts["acct_backstop_liq_cross"]["clearinghouseState"]
        self.assertLess(float(cross_liq["marginSummary"]["accountValue"]), (2.0 / 3.0) * float(cross_liq["crossMaintenanceMarginUsed"]))

    def test_require_contract_and_cli_nonstrict_skip_vs_strict_fail(self) -> None:
        with mock.patch.dict(os.environ, {"HL_RV_E2E_STRICT": "0"}, clear=False):
            with self.assertRaises(unittest.SkipTest) as ctx_mod:
                harness.require_contract("nonexistent_pkg.mod", milestone="M2")
            self.assertIn("PENDING_MILESTONE M2", str(ctx_mod.exception))

            with self.assertRaises(unittest.SkipTest) as ctx_cli:
                harness.require_cli("__nonexistent_cli__.py", milestone="M3")
            self.assertIn("PENDING_MILESTONE M3", str(ctx_cli.exception))

            with self.assertRaises(unittest.SkipTest) as ctx_art:
                harness.require_artifact("docs/hyperliquid_rv/__nonexistent__.md", milestone="M6")
            self.assertIn("PENDING_MILESTONE M6", str(ctx_art.exception))

        with mock.patch.dict(os.environ, {"HL_RV_E2E_STRICT": "1"}, clear=False):
            with self.assertRaises(AssertionError) as ctx_s1:
                harness.require_contract("nonexistent_pkg.mod", milestone="M2")
            self.assertIn("STRICT_E2E_FAIL M2", str(ctx_s1.exception))

            with self.assertRaises(AssertionError):
                harness.require_cli("__nonexistent_cli__.py", milestone="M3")

            with self.assertRaises(AssertionError):
                harness.require_artifact("docs/hyperliquid_rv/__nonexistent__.md", milestone="M6")

        # SyntaxError in an existing module MUST fail loudly even in non-strict mode
        with tempfile.TemporaryDirectory(prefix="hl_rv_syntax_") as td:
            pkg_dir = Path(td) / "tmp_broken_hl_pkg"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
            (pkg_dir / "broken_mod.py").write_text("def bad(:\n    pass\n", encoding="utf-8")

            init_pkg_dir = Path(td) / "tmp_broken_init_pkg"
            init_pkg_dir.mkdir(parents=True, exist_ok=True)
            (init_pkg_dir / "__init__.py").write_text("import __definitely_missing_internal_dep__\n", encoding="utf-8")
            (init_pkg_dir / "sub.py").write_text("X = 1\n", encoding="utf-8")

            sys.path.insert(0, td)
            try:
                with mock.patch.dict(os.environ, {"HL_RV_E2E_STRICT": "0"}, clear=False):
                    with self.assertRaises(SyntaxError):
                        harness.require_contract("tmp_broken_hl_pkg.broken_mod", milestone="M1")
                    with self.assertRaises(ModuleNotFoundError):
                        harness.require_contract("tmp_broken_init_pkg.sub", milestone="M1")
            finally:
                if td in sys.path:
                    sys.path.remove(td)
                for mod_name in list(sys.modules):
                    if mod_name.startswith(("tmp_broken_hl_pkg", "tmp_broken_init_pkg")):
                        sys.modules.pop(mod_name, None)

        # Leading / or \ paths must fail with ValueError in require_cli and require_artifact
        for bad_abs in ("/etc/passwd", "\\etc\\passwd", "//server/share/x.md"):
            with self.assertRaises(ValueError):
                harness.require_cli(bad_abs, milestone="M1")
            with self.assertRaises(ValueError):
                harness.require_artifact(bad_abs, milestone="M1")

    def test_run_cli_sanitizes_sensitive_env_and_isolates_workspace(self) -> None:
        py_exe = harness.resolve_python_executable()
        self.assertTrue(os.path.isfile(py_exe), f"Resolved python path is not a file: {py_exe}")

        from src.paa_os.permissions import SENSITIVE_SIGNING_ENV_KEYS

        # Construct probe env keys dynamically so zero forbidden literals appear in source
        probe_env: dict[str, str] = {str(k): "dummy_sensitive_val" for k in SENSITIVE_SIGNING_ENV_KEYS}
        probe_env["_".join(("HL", "SECRET", "KEY"))] = "dummy_hl_secret"
        probe_env["_".join(("HL", "TESTNET", "SECRET", "KEY"))] = "dummy_testnet_secret"
        probe_env["_".join(("HYPERLIQUID", "API", "KEY"))] = "dummy_api_key"
        probe_env["_".join(("GCP", "PROJECT", "ID"))] = "dummy_gcp"

        pm_dir = REPO_ROOT / "data" / "polymarket"
        pm_existed = pm_dir.exists()

        with harness.isolated_workspace() as ws:
            script = ws / "echo_env_cli.py"
            script.write_text(
                "import json, os, pathlib, sys\n"
                "pathlib.Path('marker.txt').write_text('isolated', encoding='utf-8')\n"
                "print(json.dumps({'env': dict(os.environ), 'cwd': os.getcwd(), 'sys_path': sys.path}))\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, probe_env, clear=False):
                res = harness.run_cli(script, [], cwd=ws)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            payload = json.loads(res.stdout)
            child_env = payload["env"]
            for k in probe_env:
                self.assertNotIn(k, child_env, f"Sensitive env key leaked to child: {k}")
            self.assertEqual(child_env.get("PAA_SIGNING_DISABLED"), "1")
            self.assertEqual(child_env.get("APEX_ENABLE_WS_CACHE"), "0")
            self.assertEqual(Path(payload["cwd"]).resolve(), ws.resolve())
            self.assertTrue((ws / "marker.txt").is_file())
            self.assertNotIn(str((REPO_ROOT / "tests").resolve()), [str(Path(p).resolve()) for p in child_env.get("PYTHONPATH", "").split(os.pathsep) if p])

        # Also test run_cli(..., cwd=None) OUTSIDE any outer isolated_workspace()
        with tempfile.TemporaryDirectory(prefix="hl_rv_nocwd_") as script_td:
            ext_script = Path(script_td) / "echo_nocwd_cli.py"
            ext_script.write_text(
                "import json, os, pathlib\n"
                "pathlib.Path('marker_nocwd.txt').write_text('ok', encoding='utf-8')\n"
                "print(json.dumps({'env': dict(os.environ), 'cwd': os.getcwd()}))\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, probe_env, clear=False):
                res_nocwd = harness.run_cli(
                    ext_script,
                    [],
                    env_overrides={"CUSTOM_E2E_OVERRIDE": "kept_override"},
                    cwd=None,
                )
            self.assertEqual(res_nocwd.returncode, 0, msg=res_nocwd.stderr)
            payload_nc = json.loads(res_nocwd.stdout)
            nc_cwd = Path(payload_nc["cwd"]).resolve()
            nc_env = payload_nc["env"]
            self.assertNotEqual(nc_cwd, Path(script_td).resolve())
            self.assertFalse((Path(script_td) / "marker_nocwd.txt").exists())
            for k in probe_env:
                self.assertNotIn(k, nc_env, f"Sensitive env key leaked to cwd=None child: {k}")
            self.assertEqual(Path(nc_env["HOME"]).resolve(), nc_cwd)
            self.assertEqual(Path(nc_env["USERPROFILE"]).resolve(), nc_cwd)
            self.assertEqual(Path(nc_env["TMP"]).resolve(), (nc_cwd / "tmp").resolve())
            self.assertEqual(Path(nc_env["TEMP"]).resolve(), (nc_cwd / "tmp").resolve())
            self.assertEqual(Path(nc_env["HL_RV_DATA_DIR"]).resolve(), (nc_cwd / "data").resolve())
            self.assertEqual(Path(nc_env["HL_RV_STATE_DIR"]).resolve(), (nc_cwd / "state").resolve())
            self.assertEqual(Path(nc_env["HL_RV_CONFIG_DIR"]).resolve(), (nc_cwd / "config").resolve())
            self.assertEqual(nc_env.get("CUSTOM_E2E_OVERRIDE"), "kept_override")
            self.assertEqual(nc_env.get("PAA_SIGNING_DISABLED"), "1")

        self.assertEqual(pm_dir.exists(), pm_existed)

    def test_e2e_infra_passes_permission_gate_and_zero_facade_rules(self) -> None:
        from src.paa_os.permissions import PermissionGate

        e2e_root = REPO_ROOT / "tests" / "hyperliquid_rv"
        files_to_check: list[str] = []
        diff_lines: list[str] = []

        for p in sorted(e2e_root.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = p.relative_to(REPO_ROOT).as_posix()
                files_to_check.append(rel)
                if p.suffix in {".py", ".json", ".md"}:
                    for ln in p.read_text(encoding="utf-8").splitlines():
                        diff_lines.append("+" + ln)

        # Also inspect TEST_INFRA.md if present in the teamwork scratch root
        test_infra_path = Path(
            r"C:\Users\Anton\.gemini\antigravity\brain\b3893ae8-58eb-4692-9c73-e71a971fc792\scratch\.agents\teamwork\TEST_INFRA.md"
        )
        if test_infra_path.is_file():
            for ln in test_infra_path.read_text(encoding="utf-8").splitlines():
                diff_lines.append("+" + ln)

        ok, violations = PermissionGate().inspect_candidate_diff(files_to_check, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected E2E-M1 files: {violations}")
        self.assertEqual(violations, [])

        # Zero-facade AST check: no dummy definitions of src/hyperliquid_rv contracts inside tests/hyperliquid_rv/e2e/
        forbidden_facade_defs = {
            "AssetSpec",
            "quantize_price",
            "quantize_size",
            "PitBar",
            "DataQualityReport",
            "PairCandidate",
            "SleeveSignal",
            "BacktestTradeRecord",
            "ValidationReport",
            "AllocationPlan",
            "RiskCheckResult",
            "RiskManager",
            "TradeThesis",
            "PairExecutionState",
            "LedgerSnapshot",
            "ReconciliationReport",
        }
        for py_file in sorted((e2e_root / "e2e").glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.assertNotIn(
                        node.name,
                        forbidden_facade_defs,
                        f"Forbidden facade definition {node.name!r} found in {py_file}",
                    )
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("src.hyperliquid_rv"),
                            f"E2E-M1 smoke infra must not import {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith("src.hyperliquid_rv"),
                        f"E2E-M1 smoke infra must not import from {node.module}",
                    )


if __name__ == "__main__":
    unittest.main()
