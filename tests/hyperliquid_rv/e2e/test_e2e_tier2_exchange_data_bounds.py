"""
Tier 2 E2E Boundary, Corner-Case & Invalid-Input Tests — Exchange & Data Layer (F-01..F-03).

Covers Milestone M1 live contracts (`config`, `locks`, `exchange.specs`, `exchange.client`,
`exchange.ws_feed`, `data.pit_store`, `data.quality`, `data.collector`, `collect_data.py`)
against deterministic fixtures and `MockHyperliquidServer`.

Zero top-level `src.hyperliquid_rv` imports; zero facade definitions; zero Polymarket interference.
"""

from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any
import unittest
from unittest import mock
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402


class _DummyTestnetSigner:
    """Minimal L1 signer stub for MockHyperliquidServer /exchange transport tests."""

    def sign_l1_action(
        self,
        action: Any,
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address: str | None,
        expires_after_ms: int | None,
    ) -> dict[str, Any]:
        _ = (action, nonce_ms, is_mainnet, vault_address, expires_after_ms)
        return {"r": "0x" + "1" * 64, "s": "0x" + "2" * 64, "v": 27}


def _http_post_json(url: str, payload: dict[str, Any]) -> tuple[int, dict[str, str], Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            raw = resp.read().decode("utf-8")
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            ctype = hdrs.get("content-type", "")
            return int(resp.status), hdrs, json.loads(raw) if "application/json" in ctype else raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        ctype = hdrs.get("content-type", "")
        return int(exc.code), hdrs, json.loads(raw) if "application/json" in ctype else raw


def _make_mock_transport(srv: harness.MockHyperliquidServer):
    """Redirect ExchangeClient/InfoClient calls to local MockHyperliquidServer."""

    def _transport(url: str, payload: dict[str, Any], timeout_sec: float) -> tuple[int, dict[str, str], bytes]:
        target = srv.exchange_url if url.endswith("/exchange") else srv.info_url
        req = urllib.request.Request(
            target,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, resp.read()
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
            body = err.read() if err.fp is not None else str(err).encode("utf-8")
            return int(err.code), hdrs, body

    return _transport


def _load_registry_from_fixtures(*, include_user_fees: bool = False) -> Any:
    specs_mod = harness.require_contract("exchange.specs", milestone="M1")
    perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
    spot_meta, _ = harness.load_fixture("hl_spot_meta.json")
    dex_payload = harness.load_fixture("hl_perp_dexs.json")
    fees_payload = harness.load_fixture("hl_user_fees.json") if include_user_fees else None
    xyz_meta = dex_payload["dexMetaAndAssetCtxs"]["xyz"][0]
    return specs_mod.ExchangeSpecsRegistry.from_info_payloads(
        perp_meta=perp_meta,
        spot_meta=spot_meta,
        perp_dexs=dex_payload["perpDexs"],
        hip3_metas={"xyz": xyz_meta},
        user_fees=fees_payload,
    )


class TestF01Bounds(unittest.TestCase):
    """F-01: Repo, Secret Isolation, Config Schema & Runtime Portability Boundaries."""

    def test_t2_f01_reject_live_mainnet_execution_when_disabled(self) -> None:
        cfg_mod = harness.require_contract("config", milestone="M1")
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        registry = _load_registry_from_fixtures()

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer() as srv:
            # 1. ExchangeClient rejects testnet=False and live_trading_enabled=True
            with self.assertRaises(client_mod.LiveTradingDisabledError):
                client_mod.ExchangeClient(registry, testnet=False, transport=_make_mock_transport(srv))

            with self.assertRaises(client_mod.LiveTradingDisabledError):
                client_mod.ExchangeClient(
                    registry,
                    testnet=True,
                    live_trading_enabled=True,
                    transport=_make_mock_transport(srv),
                )

            # Mutated base_url/source after init still blocked in _post_exchange
            ex = client_mod.ExchangeClient(
                registry,
                testnet=True,
                signer=_DummyTestnetSigner(),
                transport=_make_mock_transport(srv),
            )
            ex.base_url = client_mod.MAINNET_API_URL
            with self.assertRaises(client_mod.LiveTradingDisabledError):
                ex.place_order("ETH", True, 2000.0, 0.01)

            # 2. Config rejects live_trading_enabled=True, mainnet.read_only=False, mode="mainnet_live"
            base_dict = copy.deepcopy(cfg_mod.DEFAULT_CONFIG_DICT)
            for mutator in (
                lambda d: d.__setitem__("live_trading_enabled", True),
                lambda d: d["networks"]["mainnet"].__setitem__("read_only", False),
                lambda d: d.__setitem__("mode", "mainnet_live"),
                lambda d: d.__setitem__("require_explicit_mainnet_authorization", False),
            ):
                mut = copy.deepcopy(base_dict)
                mutator(mut)
                cfg_file = ws / "config" / "bad_live.json"
                cfg_file.write_text(json.dumps(mut), encoding="utf-8")
                with self.assertRaises(cfg_mod.ConfigValidationError):
                    cfg_mod.load_config(cfg_file, repo_root=ws)

            self.assertEqual(len(srv.requests), 0)

    def test_t2_f01_reject_malformed_or_boundary_config_schema(self) -> None:
        cfg_mod = harness.require_contract("config", milestone="M1")

        with harness.isolated_workspace() as ws:
            # Missing file -> FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                cfg_mod.load_config(ws / "config" / "does_not_exist.json", repo_root=ws)

            # Malformed JSON -> json.JSONDecodeError
            bad_json = ws / "config" / "malformed.json"
            bad_json.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                cfg_mod.load_config(bad_json, repo_root=ws)

            # Missing networks section -> ConfigValidationError
            no_nets = copy.deepcopy(cfg_mod.DEFAULT_CONFIG_DICT)
            no_nets.pop("networks")
            no_nets_file = ws / "config" / "no_nets.json"
            no_nets_file.write_text(json.dumps(no_nets), encoding="utf-8")
            with self.assertRaises(cfg_mod.ConfigValidationError):
                cfg_mod.load_config(no_nets_file, repo_root=ws)

            def _check_boundary(patch_fn, should_pass: bool) -> None:
                d = copy.deepcopy(cfg_mod.DEFAULT_CONFIG_DICT)
                patch_fn(d)
                p = ws / "config" / "bound.json"
                p.write_text(json.dumps(d), encoding="utf-8")
                if should_pass:
                    loaded = cfg_mod.load_config(p, env={}, repo_root=ws)
                    self.assertFalse(loaded.live_trading_enabled)
                else:
                    with self.assertRaises(cfg_mod.ConfigValidationError):
                        cfg_mod.load_config(p, env={}, repo_root=ws)

            # open_timeout_sec boundary: 20.0 ok, 19.99 reject
            _check_boundary(lambda d: d["websocket"].__setitem__("open_timeout_sec", 20.0), True)
            _check_boundary(lambda d: d["websocket"].__setitem__("open_timeout_sec", 19.99), False)

            # idle_timeout_sec boundary: 59.99 ok, 60.0 reject
            _check_boundary(lambda d: d["websocket"].__setitem__("idle_timeout_sec", 59.99), True)
            _check_boundary(lambda d: d["websocket"].__setitem__("idle_timeout_sec", 60.0), False)

            # compression must be None
            _check_boundary(lambda d: d["websocket"].__setitem__("compression", "deflate"), False)

            # rest_weight_budget_per_min boundary: 1200 ok, 0 and 1201 reject
            _check_boundary(lambda d: d["rate_limits"].__setitem__("rest_weight_budget_per_min", 1200), True)
            _check_boundary(lambda d: d["rate_limits"].__setitem__("rest_weight_budget_per_min", 0), False)
            _check_boundary(lambda d: d["rate_limits"].__setitem__("rest_weight_budget_per_min", 1201), False)

            # funding_history_page_limit boundary: 500 ok, 501 reject
            _check_boundary(lambda d: d["rate_limits"].__setitem__("funding_history_page_limit", 500), True)
            _check_boundary(lambda d: d["rate_limits"].__setitem__("funding_history_page_limit", 501), False)

            # candle_snapshot_max_bars boundary: 5000 ok, 5001 reject
            _check_boundary(lambda d: d["rate_limits"].__setitem__("candle_snapshot_max_bars", 5000), True)
            _check_boundary(lambda d: d["rate_limits"].__setitem__("candle_snapshot_max_bars", 5001), False)

            # non-https/non-wss URLs and /tmp paths rejected
            _check_boundary(lambda d: d["networks"]["testnet"].__setitem__("rest_url", "http://127.0.0.1:8080"), False)
            _check_boundary(lambda d: d["networks"]["testnet"].__setitem__("ws_url", "ws://127.0.0.1:8080/ws"), False)
            _check_boundary(lambda d: d.__setitem__("data_dir", "/tmp/hl_bad"), False)
            _check_boundary(lambda d: d.__setitem__("lock_dir", "   "), False)

    def test_t2_f01_missing_testnet_secret_fails_closed_without_leak(self) -> None:
        cfg_mod = harness.require_contract("config", milestone="M1")
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        from src.paa_os.permissions import SENSITIVE_SIGNING_ENV_KEYS

        registry = _load_registry_from_fixtures()
        cfg = cfg_mod.load_config()

        # Empty testnet secret fails closed on ExchangeClient signing
        testnet_sec_key = "_".join(("HL", "TESTNET", "SECRET", "KEY"))
        testnet_addr_key = "_".join(("HL", "TESTNET", "ACCOUNT", "ADDRESS"))
        mainnet_sec_key = "_".join(("HL", "SECRET", "KEY"))
        mainnet_addr_key = "_".join(("HL", "ACCOUNT", "ADDRESS"))

        dummy_testnet_secret = "0x" + "a" * 64
        dummy_mainnet_secret = "0x" + "b" * 64
        clean_env = {
            testnet_addr_key: "0x1111000000000000000000000000000000001000",
            testnet_sec_key: "",
            mainnet_addr_key: "0x2222000000000000000000000000000000002000",
            mainnet_sec_key: dummy_mainnet_secret,
        }
        creds_tn_empty = cfg_mod.resolve_credentials(cfg, network="testnet", env=clean_env)
        self.assertFalse(creds_tn_empty.has_secret)
        self.assertFalse(creds_tn_empty.is_configured)

        # Mainnet secret MUST NEVER be exposed while live_trading_enabled is False
        creds_mn = cfg_mod.resolve_credentials(cfg, network="mainnet", env=clean_env)
        self.assertEqual(creds_mn.secret_key, "")
        self.assertFalse(creds_mn.has_secret)

        # Unsupported network raises ValueError
        with self.assertRaises(ValueError):
            cfg_mod.resolve_credentials(cfg, network="devnet", env=clean_env)  # type: ignore[arg-type]

        # Testnet secret repr/str masking
        creds_tn_set = cfg_mod.resolve_credentials(
            cfg,
            network="testnet",
            env={testnet_addr_key: "0x1111", testnet_sec_key: dummy_testnet_secret},
        )
        self.assertTrue(creds_tn_set.is_configured)
        self.assertNotIn(dummy_testnet_secret, repr(creds_tn_set))
        self.assertIn("***REDACTED***", str(creds_tn_set))

        # ExchangeClient with signer=None raises SigningUnavailableError without dumping secrets
        with harness.MockHyperliquidServer() as srv:
            ex = client_mod.ExchangeClient(
                registry,
                testnet=True,
                signer=None,
                transport=_make_mock_transport(srv),
            )
            with self.assertRaises(client_mod.SigningUnavailableError):
                ex.place_order("ETH", True, 2000.0, 0.01)
            self.assertEqual(len(srv.requests), 0)

        # Child CLI env sanitization strips all sensitive keys
        probe_env = {str(k): "should_be_stripped" for k in SENSITIVE_SIGNING_ENV_KEYS}
        probe_env[testnet_sec_key] = dummy_testnet_secret
        probe_env[mainnet_sec_key] = dummy_mainnet_secret
        sanitized = harness.build_sanitized_cli_env(base_env=probe_env)
        for k in probe_env:
            self.assertNotIn(k, sanitized)
        self.assertEqual(sanitized["PAA_SIGNING_DISABLED"], "1")

    def test_t2_f01_cross_platform_file_lock_timeout_without_fcntl(self) -> None:
        locks_mod = harness.require_contract("locks", milestone="M1")
        if os.name == "nt":
            self.assertNotIn("fcntl", sys.modules)

        with harness.isolated_workspace() as ws:
            lock_file = ws / "state" / "collector.lock"
            lock1 = locks_mod.CrossPlatformFileLock(lock_file, blocking=False)
            lock2 = locks_mod.CrossPlatformFileLock(lock_file, blocking=False)
            lock3 = locks_mod.CrossPlatformFileLock(
                lock_file, blocking=True, timeout_sec=0.05, poll_interval_sec=0.01
            )

            self.assertFalse(locks_mod.CrossPlatformFileLock.probe_locked(lock_file))
            lock1.acquire()
            try:
                self.assertTrue(lock1.is_locked())
                # Re-acquiring on same instance is idempotent no-op
                lock1.acquire()
                self.assertTrue(locks_mod.CrossPlatformFileLock.probe_locked(lock_file))

                with self.assertRaises(locks_mod.FileLockBusyError):
                    lock2.acquire()
                with self.assertRaises(locks_mod.FileLockBusyError):
                    lock3.acquire()
            finally:
                lock1.release()
                # Release is idempotent
                lock1.release()

            self.assertEqual(lock_file.read_text(encoding="ascii").strip(), str(os.getpid()))

            self.assertFalse(lock1.is_locked())
            self.assertFalse(locks_mod.CrossPlatformFileLock.probe_locked(lock_file))
            # Lockfile preserved after release and can be re-acquired by another instance
            self.assertTrue(lock_file.exists())
            with lock2:
                self.assertTrue(lock2.is_locked())

    def test_t2_f01_reject_path_escape_and_protected_config_paths(self) -> None:
        from src.paa_os.permissions import PermissionGate

        # Harness containment guards reject path traversal & leading slashes
        for bad_cli in ("../evil.py", "../../scripts/x.py", "/abs/path.py", "\\abs\\path.py"):
            with self.assertRaises(ValueError):
                harness.require_cli(bad_cli, milestone="M1")

        for bad_art in ("../outside.md", "/etc/passwd", "\\Windows\\System32\\x"):
            with self.assertRaises(ValueError):
                harness.require_artifact(bad_art, milestone="M1")

        with self.assertRaises(ValueError):
            harness.load_fixture("../test_e2e_infra_smoke.py")

        # PermissionGate blocks protected files, approval dir tampering, and forbidden patterns
        gate = PermissionGate()
        ok_prot, viol_prot = gate.inspect_candidate_diff(
            ["config/paa_autonomy_config.json", "config/policies/PAA_RISK_POLICY.md", ".env"],
            "+# attempted edit",
        )
        self.assertFalse(ok_prot)
        self.assertTrue(any(v.startswith("PROTECTED_FILE_MODIFIED:") for v in viol_prot))

        ok_appr, viol_appr = gate.inspect_candidate_diff(
            ["data/polymarket/paa/approvals/fake_self_approval.json"],
            '+{"approved": true}',
        )
        self.assertFalse(ok_appr)
        self.assertTrue(any(v.startswith("SELF_APPROVAL_TAMPERING_FORBIDDEN:") for v in viol_appr))

        dyn_pat = gate.forbidden_patterns[1]
        ok_pat, viol_pat = gate.inspect_candidate_diff(
            ["src/hyperliquid_rv/config.py"],
            f"+x = os.environ.get('{dyn_pat}')",
        )
        self.assertFalse(ok_pat)
        self.assertTrue(any(v.startswith("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN:") for v in viol_pat))

    def test_t2_f01_collect_data_cli_invalid_args_and_clean_workspace(self) -> None:
        cli_path = harness.require_cli("collect_data.py", milestone="M1")
        pm_dir = REPO_ROOT / "data" / "polymarket"
        pm_before = sorted(p.name for p in pm_dir.rglob("*")) if pm_dir.exists() else []
        live_hl_dir = REPO_ROOT / "data" / "hyperliquid_rv"
        hl_before = sorted(p.name for p in live_hl_dir.rglob("*")) if live_hl_dir.exists() else []

        with harness.isolated_workspace() as ws:
            res_bad_mode = harness.run_cli(cli_path, ["--mode", "bogus_mode"], cwd=ws)
            self.assertNotEqual(res_bad_mode.returncode, 0)

            res_bad_net = harness.run_cli(cli_path, ["--network", "devnet"], cwd=ws)
            self.assertNotEqual(res_bad_net.returncode, 0)

            res_dry = harness.run_cli(
                cli_path,
                [
                    "--mode",
                    "snapshot",
                    "--coins",
                    "BTC,ETH",
                    "--data-dir",
                    str(ws / "data"),
                    "--dry-run",
                ],
                cwd=ws,
            )
            self.assertEqual(res_dry.returncode, 0, msg=res_dry.stderr)
            out_json = json.loads(res_dry.stdout)
            self.assertTrue(out_json["dry_run"])
            self.assertEqual(out_json["coins"], ["BTC", "ETH"])
            self.assertEqual(Path(out_json["data_dir"]).resolve(), (ws / "data").resolve())

        pm_after = sorted(p.name for p in pm_dir.rglob("*")) if pm_dir.exists() else []
        hl_after = sorted(p.name for p in live_hl_dir.rglob("*")) if live_hl_dir.exists() else []
        self.assertEqual(pm_before, pm_after)
        self.assertEqual(hl_before, hl_after)


class TestF02Bounds(unittest.TestCase):
    """F-02: Hyperliquid Exchange Specs, Precision & Margin Boundaries."""

    def test_t2_f02_min_notional_boundary_and_reduce_only_exemption(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        registry = _load_registry_from_fixtures()
        eth = registry.get_spec("ETH")

        # Non-reducing $9.99 rejected, $10.00 exact accepted
        ok_999, r_999, _, _ = specs_mod.validate_order(eth, 1998.0, 0.005, reduce_only=False)
        self.assertFalse(ok_999)
        self.assertEqual(r_999, "BELOW_MIN_NOTIONAL")

        ok_1000, r_1000, q_px, q_sz = specs_mod.validate_order(eth, 2000.0, 0.005, reduce_only=False)
        self.assertTrue(ok_1000)
        self.assertEqual(r_1000, "OK")
        self.assertEqual((q_px, q_sz), ("2000", "0.005"))

        # Closing reduce-only < $10 accepted (exact close vs partial reduce-only rejected)
        ok_close, r_close, _, _ = specs_mod.validate_order(
            eth, 2000.0, 0.0025, reduce_only=True, position_abs_sz=0.0025
        )
        self.assertTrue(ok_close)
        self.assertEqual(r_close, "OK_REDUCE_ONLY_EXACT_CLOSE")

        ok_partial, r_partial, _, _ = specs_mod.validate_order(
            eth, 2000.0, 0.0025, reduce_only=True, position_abs_sz=0.05
        )
        self.assertFalse(ok_partial)
        self.assertEqual(r_partial, "BELOW_MIN_NOTIONAL")

        # Server-side /exchange enforcement matches
        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            ex = client_mod.ExchangeClient(
                registry,
                testnet=True,
                signer=_DummyTestnetSigner(),
                transport=_make_mock_transport(srv),
            )
            with self.assertRaises(ValueError):
                ex.place_order("ETH", True, 1998.0, 0.005, reduce_only=False)

            st, _, raw_999 = _http_post_json(
                srv.exchange_url,
                {
                    "action": {
                        "type": "order",
                        "orders": [{"a": 1, "b": True, "p": "1998.0", "s": "0.005", "r": False, "t": {"limit": {"tif": "Gtc"}}}],
                    }
                },
            )
            self.assertEqual(st, 200)
            self.assertIn("minimum value of $10", raw_999["response"]["data"]["statuses"][0]["error"])

            res_close = ex.place_order(
                "ETH", False, 2000.0, 0.0025, reduce_only=True, tif="Ioc", position_abs_sz=0.0025
            )
            self.assertIn("filled", res_close["response"]["data"]["statuses"][0])

    def test_t2_f02_price_sig_fig_and_integer_exemption_boundaries(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")

        # Integer exemption > 5 sig figs
        self.assertEqual(specs_mod.quantize_price(123456.0, sz_decimals=5), "123456")
        self.assertEqual(specs_mod.quantize_price(123456.78, sz_decimals=5), "123457")
        self.assertEqual(specs_mod.quantize_price(99999.4, sz_decimals=5), "99999")
        self.assertEqual(specs_mod.quantize_price(99999.6, sz_decimals=5), "100000")

        # 5 sig figs + trailing zero stripping
        self.assertEqual(specs_mod.quantize_price(1234.567, sz_decimals=4), "1234.6")
        self.assertEqual(specs_mod.quantize_price(2000.000, sz_decimals=4), "2000")

        # Perp (MAX_DECIMALS=6) vs Spot (MAX_DECIMALS=8)
        # sz_decimals=0 -> perp max 6 dec, spot max 8 dec
        self.assertEqual(specs_mod.quantize_price(0.000123456, sz_decimals=0, is_spot=False), "0.000123")
        self.assertEqual(specs_mod.quantize_price(0.000123456, sz_decimals=0, is_spot=True), "0.00012346")
        self.assertAlmostEqual(specs_mod.get_tick_size(0.000123456, 0, is_spot=False), 1e-6)
        self.assertAlmostEqual(specs_mod.get_tick_size(0.000123456, 0, is_spot=True), 1e-8)

        # Invalid prices / sz_decimals / rounding
        for bad_px in (0.0, -10.0, float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                specs_mod.quantize_price(bad_px, sz_decimals=2)
            with self.assertRaises(ValueError):
                specs_mod.get_tick_size(bad_px, sz_decimals=2)

        with self.assertRaises(ValueError):
            specs_mod.quantize_price(100.0, sz_decimals=-1)
        with self.assertRaises(ValueError):
            specs_mod.quantize_price(100.0, sz_decimals=2, rounding="bad_mode")  # type: ignore[arg-type]

    def test_t2_f02_only_isolated_and_delisted_asset_rejections(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        registry = _load_registry_from_fixtures()

        matic = registry.get_spec("MATIC")
        xten = registry.get_spec("XTEN")
        self.assertTrue(matic.is_delisted)
        self.assertTrue(xten.only_isolated)

        eligible_coins = {s.coin for s in registry.eligible_perps(include_isolated=False)}
        self.assertNotIn("MATIC", eligible_coins)
        self.assertNotIn("XTEN", eligible_coins)
        eligible_with_iso = {s.coin for s in registry.eligible_perps(include_isolated=True)}
        self.assertIn("XTEN", eligible_with_iso)
        self.assertNotIn("MATIC", eligible_with_iso)

        ok_matic, reason_matic, _, _ = specs_mod.validate_order(matic, 1.0, 20.0)
        self.assertFalse(ok_matic)
        self.assertEqual(reason_matic, "ASSET_DELISTED")

        with harness.MockHyperliquidServer() as srv:
            ex = client_mod.ExchangeClient(
                registry,
                testnet=True,
                signer=_DummyTestnetSigner(),
                transport=_make_mock_transport(srv),
            )
            with self.assertRaises(ValueError):
                ex.place_order("MATIC", True, 1.0, 20.0)
            with self.assertRaises(ValueError):
                ex.update_leverage("MATIC", 2, is_cross=True)
            with self.assertRaises(ValueError):
                ex.update_leverage("XTEN", 3, is_cross=True)
            with self.assertRaises(ValueError):
                ex.update_leverage("XTEN", 4, is_cross=False)
            with self.assertRaises(ValueError):
                ex.update_leverage("XTEN", 0, is_cross=False)

            res_iso_ok = ex.update_leverage("XTEN", 3, is_cross=False)
            self.assertEqual(res_iso_ok["status"], "ok")

            # Raw mock server check on XTEN cross leverage rejection
            st, _, raw_err = _http_post_json(
                srv.exchange_url,
                {"action": {"type": "updateLeverage", "asset": 5, "isCross": True, "leverage": 3}},
            )
            self.assertEqual(st, 200)
            self.assertEqual(raw_err["status"], "err")

    def test_t2_f02_size_truncation_sz_decimals_zero_and_invalid_sizes(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        registry = _load_registry_from_fixtures()
        xrp = registry.get_spec("XRP")
        self.assertEqual(xrp.sz_decimals, 0)

        # Strict ROUND_DOWN truncation, never rounds up
        self.assertEqual(specs_mod.quantize_size(1.999, 0), "1")
        self.assertEqual(specs_mod.quantize_size(0.999, 0), "0")
        self.assertEqual(specs_mod.quantize_size(0.0, 2), "0")
        self.assertEqual(specs_mod.quantize_size(1.2399, 2), "1.23")

        ok_trunc_zero, reason_tz, _, q_sz = specs_mod.validate_order(xrp, 20.0, 0.999)
        self.assertFalse(ok_trunc_zero)
        self.assertEqual(reason_tz, "INVALID_QUANTIZED_SIZE")
        self.assertEqual(q_sz, "0")

        for bad_sz in (-0.01, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                specs_mod.quantize_size(bad_sz, 2)
        with self.assertRaises(ValueError):
            specs_mod.quantize_size(1.0, -1)

        ok_zero, reason_zero, _, _ = specs_mod.validate_order(xrp, 20.0, 0.0)
        self.assertFalse(ok_zero)
        self.assertEqual(reason_zero, "INVALID_INPUT")

    def test_t2_f02_tiered_margin_table_step_down_and_2_3_mm_boundary(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        registry = _load_registry_from_fixtures()
        arb_table = registry.margin_table_for("ARB")

        # Below $3M: 10x (mmf=0.05); at/above $3M: 5x (mmf=0.10)
        self.assertEqual(arb_table.max_leverage_for_notional(2_999_999.99), 10)
        self.assertAlmostEqual(arb_table.mmf_for_notional(2_999_999.99), 0.05, places=8)
        self.assertEqual(arb_table.max_leverage_for_notional(3_000_000.0), 5)
        self.assertAlmostEqual(arb_table.mmf_for_notional(3_000_000.0), 0.10, places=8)

        # Maintenance margin continuity across $3M boundary
        mm_below = arb_table.maintenance_margin(2_999_999.99)
        mm_at = arb_table.maintenance_margin(3_000_000.0)
        self.assertAlmostEqual(mm_at, 150_000.0, places=6)
        self.assertAlmostEqual(mm_at - mm_below, 0.0005, places=3)
        self.assertAlmostEqual(
            arb_table.backstop_liquidation_margin(3_000_000.0),
            (2.0 / 3.0) * mm_at,
            places=6,
        )

        # Boundary errors on MarginTable
        with self.assertRaises(ValueError):
            specs_mod.MarginTable(table_id=999, description="empty", tiers=())
        with self.assertRaises(IndexError):
            arb_table.maintenance_deduction(99)

    def test_t2_f02_sparse_spot_and_hip3_asset_id_and_fee_bounds(self) -> None:
        specs_mod = harness.require_contract("exchange.specs", milestone="M1")
        registry = _load_registry_from_fixtures(include_user_fees=True)
        spot_meta, spot_ctxs = harness.load_fixture("hl_spot_meta.json")

        # Sparse spot pairing (len(universe)=3 != len(spotCtxs)=13)
        self.assertEqual(len(spot_meta["universe"]), 3)
        self.assertEqual(len(spot_ctxs), 13)
        paired = specs_mod.pair_spot_ctxs(spot_meta, spot_ctxs)
        self.assertEqual(set(paired.keys()), {"PURR/USDC", "@5", "@12"})
        self.assertEqual(paired["@12"]["coin"], "@12")

        self.assertEqual(registry.get_spec("PURR/USDC").asset_id, 10_000)
        self.assertEqual(registry.get_spec("@5").asset_id, 10_005)
        self.assertEqual(registry.get_spec("@12").asset_id, 10_012)

        # HIP-3 asset ID formula: 100000 + perp_dex_index(1) * 10000 + idx
        xyz100 = registry.get_spec("xyz:XYZ100")
        self.assertEqual(xyz100.asset_id, 110_000)
        self.assertEqual(xyz100.market_type, "hip3_perp")
        self.assertAlmostEqual(xyz100.funding_multiplier, 0.5, places=6)

        # Tier-0 fee bounds (1-asset RT = 2 executions; 2-leg pair RT = 4 executions)
        fs = registry.fee_schedule
        self.assertAlmostEqual(fs.round_trip_bps(2, 0, is_spot=False), 3.0, places=6)
        self.assertAlmostEqual(fs.round_trip_bps(4, 0, is_spot=False), 6.0, places=6)
        self.assertAlmostEqual(fs.round_trip_bps(2, 2, is_spot=False), 12.0, places=6)
        self.assertAlmostEqual(fs.round_trip_bps(0, 4, is_spot=False), 18.0, places=6)
        self.assertAlmostEqual(fs.round_trip_bps(4, 0, is_spot=True), 16.0, places=6)
        self.assertAlmostEqual(fs.round_trip_bps(0, 4, is_spot=True), 28.0, places=6)

        with self.assertRaises(KeyError):
            registry.get_spec("UNKNOWN_COIN_XYZ")


class TestF03Bounds(unittest.TestCase):
    """F-03: Market Data Collector, Rate Limits, PIT Causality & Quality Boundaries."""

    def test_t2_f03_http_429_and_500_retry_backoff_and_budget_exhaustion(self) -> None:
        client_mod = harness.require_contract("exchange.client", milestone="M1")

        # 1. TokenBucketRateLimiter validation & non-blocking budget exhaustion
        with self.assertRaises(ValueError):
            client_mod.TokenBucketRateLimiter(capacity=0.0)
        with self.assertRaises(ValueError):
            client_mod.TokenBucketRateLimiter(safety_factor=1.5)

        fake_now = [100.0]
        limiter = client_mod.TokenBucketRateLimiter(
            capacity=1200.0,
            refill_per_sec=20.0,
            safety_factor=0.90,  # effective capacity = 1080.0
            clock=lambda: fake_now[0],
            sleeper=lambda dt: None,
        )
        self.assertTrue(limiter.acquire(1000, blocking=False))
        self.assertFalse(limiter.acquire(100, blocking=False))
        self.assertFalse(limiter.acquire(100, blocking=True, timeout=0.0))

        # 2. HTTP 429 transient recovery vs retry exhaustion, HTTP 500, and fail-fast HTTP 422
        with harness.MockHyperliquidServer() as srv:
            info = client_mod.InfoClient(
                base_url=srv.base_url,
                max_retries=2,
                base_retry_delay_sec=0.05,
            )
            srv.inject_fault("http_429", retry_after="0.05", remaining_calls=2)
            fees = info.user_fees("0x1111000000000000000000000000000000001000")
            self.assertEqual(fees["userCrossRate"], "0.00045")

            # Exhaust 429 retries -> RateLimitExceededError
            srv.inject_fault("http_429", retry_after="0.05", remaining_calls=5)
            with self.assertRaises(client_mod.RateLimitExceededError):
                info.perp_dexs()

            srv.clear_faults()
            srv.inject_fault("http_500", remaining_calls=5)
            with self.assertRaises(client_mod.HyperliquidApiError) as ctx_500:
                info.perp_dexs()
            self.assertEqual(ctx_500.exception.status_code, 500)

            # 422 fails immediately (1 request, zero retries)
            srv.clear_faults()
            req_before = len(srv.requests)
            srv.inject_fault("http_422", remaining_calls=3)
            with self.assertRaises(client_mod.HyperliquidApiError) as ctx_422:
                info.perp_dexs()
            self.assertEqual(ctx_422.exception.status_code, 422)
            self.assertEqual(len(srv.requests) - req_before, 1)

    def test_t2_f03_stale_ws_and_pit_feed_flags_stale_coins(self) -> None:
        ws_mod = harness.require_contract("exchange.ws_feed", milestone="M1")
        qual_mod = harness.require_contract("data.quality", milestone="M1")
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")

        monitor = qual_mod.DataQualityMonitor(
            max_l2_staleness_ms=4000,
            max_allowed_skew_ms=5000,
            max_bar_stale_multiplier=1.5,
        )

        # WS staleness exact boundary: 4000ms healthy, 4001ms stale
        feed = ws_mod.HyperliquidWsFeed()
        base_ms = 1_700_002_800_000
        base_ns = 100_000_000_000
        l2_msg = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "ETH",
                    "time": base_ms,
                    "levels": [[{"px": "2000.0", "sz": "2.0", "n": 1}], [{"px": "2000.5", "sz": "2.0", "n": 1}]],
                },
            }
        )
        feed.process_raw_message(l2_msg, receipt_ts_ms=base_ms, receipt_mono_ns=base_ns)

        rep_ok = monitor.check_ws_feed(feed, expected_coins=("ETH",), now_mono_ns=base_ns + 4000 * 1_000_000)
        self.assertTrue(rep_ok.is_healthy)
        self.assertEqual(rep_ok.stale_coins, ())

        rep_stale = monitor.check_ws_feed(feed, expected_coins=("ETH",), now_mono_ns=base_ns + 4001 * 1_000_000)
        self.assertFalse(rep_stale.is_healthy)
        self.assertIn("ETH", rep_stale.stale_coins)

        # Disconnect invalidates cache immediately
        feed.invalidate_on_disconnect()
        rep_disc = monitor.check_ws_feed(feed, expected_coins=("ETH",), now_mono_ns=base_ns + 1_000_000)
        self.assertFalse(rep_disc.is_healthy)
        self.assertIn("ETH", rep_disc.stale_coins)

        # PitStore staleness boundary: 1h * 1.5 = 5,400,000ms
        with harness.isolated_workspace() as ws:
            store = pit_mod.PitStore(ws / "data" / "pit_stale.sqlite")
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": base_ms,
                        "T": base_ms + 3_599_999,
                        "o": "2000",
                        "h": "2010",
                        "l": "1990",
                        "c": "2005",
                        "v": "100",
                        "n": 10,
                        "receipt_ts_ms": base_ms + 3_600_000,
                    }
                ]
            )
            bar_close = base_ms + 3_600_000
            pit_ok = monitor.check_pit_store(
                store, ("ETH",), interval="1h", as_of_ts_ms=bar_close + 5_400_000, check_funding=False, check_l2_books=False
            )
            self.assertTrue(pit_ok.is_healthy)
            pit_stale = monitor.check_pit_store(
                store, ("ETH",), interval="1h", as_of_ts_ms=bar_close + 5_400_001, check_funding=False, check_l2_books=False
            )
            self.assertFalse(pit_stale.is_healthy)
            self.assertEqual(pit_stale.stale_coins, ("ETH",))

    def test_t2_f03_crossed_or_zero_l2_book_flags_crossed_books(self) -> None:
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        col_mod = harness.require_contract("data.collector", milestone="M1")
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")
        qual_mod = harness.require_contract("data.quality", milestone="M1")
        cfg_mod = harness.require_contract("config", milestone="M1")

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer() as srv:
            cfg = cfg_mod.load_config()
            info = client_mod.InfoClient(base_url=srv.base_url)
            store = pit_mod.PitStore(ws / "data" / "pit_crossed.sqlite")
            monitor = qual_mod.DataQualityMonitor(max_allowed_skew_ms=10_000_000_000_000)
            collector = col_mod.HyperliquidDataCollector(
                cfg=cfg, network="mainnet", data_dir=ws / "data", info_client=info, store=store, quality_monitor=monitor
            )

            srv.inject_fault("crossed_book", coin="ETH", bid_px="2001.0", ask_px="2000.5", remaining_calls=1)
            collector.snapshot_live_contexts_and_books(["ETH", "SOL"])

            # Locked book (bid == ask) and zero bid on XRP
            store.upsert_l2_snapshots(
                [
                    {
                        "coin": "BTC",
                        "ts_ms": 1_700_002_800_000,
                        "best_bid": 63000.0,
                        "best_ask": 63000.0,
                        "bid_depth_usd": 1000.0,
                        "ask_depth_usd": 1000.0,
                        "event_ts_ms": 1_700_002_800_000,
                        "receipt_ts_ms": 1_700_002_800_000,
                    },
                    {
                        "coin": "XRP",
                        "ts_ms": 1_700_002_800_000,
                        "best_bid": 0.0,
                        "best_ask": 1.0,
                        "bid_depth_usd": 0.0,
                        "ask_depth_usd": 1000.0,
                        "event_ts_ms": 1_700_002_800_000,
                        "receipt_ts_ms": 1_700_002_800_000,
                    },
                ]
            )
            # Bypass candle staleness by inserting recent 1h candles for the 4 coins
            now_ms = int(time.time_ns() // 1_000_000)
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": c,
                        "t": now_ms - 3_600_000,
                        "T": now_ms - 1,
                        "o": "100",
                        "h": "101",
                        "l": "99",
                        "c": "100",
                        "v": "1000",
                        "n": 10,
                        "receipt_ts_ms": now_ms,
                    }
                    for c in ("ETH", "SOL", "BTC", "XRP")
                ]
            )
            rep = monitor.check_pit_store(
                store, ("ETH", "SOL", "BTC", "XRP"), interval="1h", as_of_ts_ms=now_ms, check_funding=False, check_l2_books=True
            )
            self.assertFalse(rep.is_healthy)
            self.assertIn("ETH", rep.crossed_books)
            self.assertIn("BTC", rep.crossed_books)
            self.assertIn("XRP", rep.crossed_books)
            self.assertNotIn("SOL", rep.crossed_books)

    def test_t2_f03_clock_skew_boundary_at_just_inside_and_just_outside(self) -> None:
        ws_mod = harness.require_contract("exchange.ws_feed", milestone="M1")
        qual_mod = harness.require_contract("data.quality", milestone="M1")

        monitor = qual_mod.DataQualityMonitor(max_l2_staleness_ms=10_000, max_allowed_skew_ms=5000)
        base_ms = 1_700_002_800_000
        base_ns = 100_000_000_000

        def _check_skew(skew_ms: int) -> Any:
            feed = ws_mod.HyperliquidWsFeed()
            msg = json.dumps(
                {
                    "channel": "l2Book",
                    "data": {
                        "coin": "ETH",
                        "time": base_ms + skew_ms,
                        "levels": [[{"px": "2000.0", "sz": "1.0", "n": 1}], [{"px": "2000.5", "sz": "1.0", "n": 1}]],
                    },
                }
            )
            feed.process_raw_message(msg, receipt_ts_ms=base_ms, receipt_mono_ns=base_ns)
            return monitor.check_ws_feed(feed, expected_coins=("ETH",), now_mono_ns=base_ns + 1_000_000)

        rep_exact = _check_skew(5000)
        self.assertTrue(rep_exact.is_healthy)
        self.assertEqual(rep_exact.max_clock_skew_ms, 5000)

        rep_over = _check_skew(5001)
        self.assertFalse(rep_over.is_healthy)
        self.assertEqual(rep_over.max_clock_skew_ms, 5001)

        # Also verify MockHyperliquidServer clock_skew fault triggers skew alarm
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        with harness.MockHyperliquidServer() as srv:
            info = client_mod.InfoClient(base_url=srv.base_url)
            _, _, clean_book = _http_post_json(srv.info_url, {"type": "l2Book", "coin": "ETH"})
            srv.inject_fault("clock_skew", skew_ms=20000, remaining_calls=1)
            skewed_book = info.l2_book("ETH")
            self.assertEqual(int(skewed_book["time"]) - int(clean_book["time"]), 20000)

    def test_t2_f03_funding_500_pagination_boundary_and_sequence_gap_detection(self) -> None:
        client_mod = harness.require_contract("exchange.client", milestone="M1")
        ws_mod = harness.require_contract("exchange.ws_feed", milestone="M1")
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")
        qual_mod = harness.require_contract("data.quality", milestone="M1")

        # 1. 500-row pagination across 540-bar fixture
        with harness.MockHyperliquidServer() as srv:
            srv.inject_fault("funding_page_limit", limit=500)
            info = client_mod.InfoClient(base_url=srv.base_url)
            rows = info.funding_history("ETH", 0, paginate=True)
            self.assertEqual(len(rows), 540)
            self.assertEqual([int(r["time"]) for r in rows], sorted(int(r["time"]) for r in rows))

        # 2. PitStore candle & funding sequence gap detection
        base_ms = 1_700_002_800_000
        with harness.isolated_workspace() as ws:
            store = pit_mod.PitStore(ws / "data" / "pit_gaps.sqlite")
            # Insert bars 0, 1, 3 (missing bar 2)
            candles = [
                {
                    "interval": "1h",
                    "coin": "ETH",
                    "t": base_ms + k * 3_600_000,
                    "T": base_ms + (k + 1) * 3_600_000 - 1,
                    "o": "2000",
                    "h": "2005",
                    "l": "1995",
                    "c": "2001",
                    "v": "50",
                    "n": 5,
                    "receipt_ts_ms": base_ms + (k + 1) * 3_600_000,
                }
                for k in (0, 1, 3)
            ]
            store.upsert_candles(candles)
            # Funding buckets 0, 2 (missing hour 1)
            store.upsert_funding_history(
                [
                    {"coin": "ETH", "time": base_ms, "fundingRate": "0.0001", "premium": "0.0", "receipt_ts_ms": base_ms + 1},
                    {"coin": "ETH", "time": base_ms + 2 * 3_600_000, "fundingRate": "0.0001", "premium": "0.0", "receipt_ts_ms": base_ms + 2 * 3_600_000 + 1},
                ]
            )
            monitor = qual_mod.DataQualityMonitor()
            rep = monitor.check_pit_store(
                store, ("ETH",), interval="1h", as_of_ts_ms=base_ms + 4 * 3_600_000, check_funding=True, check_l2_books=False
            )
            self.assertFalse(rep.is_healthy)
            self.assertTrue(any("ETH:candle:1h:" in g for g in rep.seq_gaps))
            self.assertTrue(any("ETH:funding:" in g for g in rep.seq_gaps))

        # 3. WS duplicate trade dedup + timestamp regression detection
        feed = ws_mod.HyperliquidWsFeed()
        t_frame_1 = json.dumps({"channel": "trades", "data": [{"coin": "ETH", "side": "B", "px": "2000.0", "sz": "0.1", "tid": 5001, "time": base_ms + 2000}]})
        t_frame_dup = json.dumps({"channel": "trades", "data": [{"coin": "ETH", "side": "B", "px": "2000.0", "sz": "0.1", "tid": 5001, "time": base_ms + 2000}]})
        t_frame_reg = json.dumps({"channel": "trades", "data": [{"coin": "ETH", "side": "S", "px": "1999.0", "sz": "0.1", "tid": 5002, "time": base_ms + 1000}]})
        env1 = feed.process_raw_message(t_frame_1, receipt_ts_ms=base_ms + 2000, receipt_mono_ns=1_000_000)
        env2 = feed.process_raw_message(t_frame_dup, receipt_ts_ms=base_ms + 2001, receipt_mono_ns=2_000_000)
        env3 = feed.process_raw_message(t_frame_reg, receipt_ts_ms=base_ms + 2002, receipt_mono_ns=3_000_000)
        self.assertEqual(len(env1.events), 1)
        self.assertEqual(len(env2.events), 0)
        self.assertEqual(len(env3.events), 1)

        rep_ws = qual_mod.DataQualityMonitor().check_ws_feed(
            feed, expected_coins=("ETH",), now_mono_ns=4_000_000, require_l2=False
        )
        self.assertFalse(rep_ws.is_healthy)
        self.assertTrue(any("ts_regression" in g for g in rep_ws.seq_gaps))

    def test_t2_f03_causal_pit_store_zero_future_leakage_and_receipt_ts_gate(self) -> None:
        pit_mod = harness.require_contract("data.pit_store", milestone="M1")
        qual_mod = harness.require_contract("data.quality", milestone="M1")
        base_ms = 1_700_002_800_000

        with harness.isolated_workspace() as ws:
            store = pit_mod.PitStore(ws / "data" / "pit_causal.sqlite")
            # Bar 0: closed at base + 3_600_000, received on time
            # Bar 1: closed at base + 7_200_000, received 1ms LATE (receipt_ts_ms = close + 1)
            # Bar 2: future bar closed at base + 10_800_000
            t_query = base_ms + 7_200_000
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": base_ms,
                        "T": base_ms + 3_599_999,
                        "o": "2000",
                        "h": "2010",
                        "l": "1990",
                        "c": "2005",
                        "v": "100",
                        "n": 10,
                        "receipt_ts_ms": base_ms + 3_600_000,
                    },
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": base_ms + 3_600_000,
                        "T": t_query - 1,
                        "o": "2005",
                        "h": "2020",
                        "l": "2000",
                        "c": "2015",
                        "v": "110",
                        "n": 12,
                        "receipt_ts_ms": t_query + 1,  # 1ms after query cutoff
                    },
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": t_query,
                        "T": base_ms + 10_799_999,
                        "o": "2015",
                        "h": "2500",
                        "l": "2010",
                        "c": "2499",
                        "v": "999",
                        "n": 50,
                        "receipt_ts_ms": base_ms + 10_800_000,
                    },
                ]
            )

            bars_at_t = store.query_bars(["ETH"], "1h", as_of_ts_ms=t_query)["ETH"]
            self.assertEqual(len(bars_at_t), 1)
            self.assertEqual(bars_at_t[0].ts_ms, base_ms)
            self.assertEqual(bars_at_t[0].close, 2005.0)

            # Once receipt_ts_ms + 1 arrives, Bar 1 becomes visible while Bar 2 stays hidden
            bars_at_t_plus_1 = store.query_bars(["ETH"], "1h", as_of_ts_ms=t_query + 1)["ETH"]
            self.assertEqual(len(bars_at_t_plus_1), 2)
            self.assertEqual(bars_at_t_plus_1[1].close, 2015.0)

            # Edge cases: lookback_bars=0 and unknown interval
            self.assertEqual(store.get_panel(["ETH"], "1h", t_query + 1, lookback_bars=0), {"ETH": []})
            self.assertEqual(store.query_bars([], "1h", t_query), {})
            with self.assertRaises(ValueError):
                qual_mod.DataQualityMonitor().check_pit_store(store, ["ETH"], interval="7m")


if __name__ == "__main__":
    unittest.main()
