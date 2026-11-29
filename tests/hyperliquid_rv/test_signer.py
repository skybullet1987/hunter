"""Deterministic secp256k1, EIP-712 PhantomAgent, and Testnet signer wiring tests (M7)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import (  # noqa: E402
    build_testnet_signer,
    load_config,
    resolve_testnet_signing_state,
)
from src.hyperliquid_rv.exchange import (  # noqa: E402
    ETH_ACCOUNT_AVAILABLE,
    ExchangeClient,
    HyperliquidEnvSigner,
    InfoClient,
    LiveTradingDisabledError,
    OrderWireRequest,
    Secp256k1Signer,
    SigningUnavailableError,
    build_order_action,
    ecrecover_eth_address,
    hash_phantom_agent_eip712,
    keccak_256,
    make_cloid,
)
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry  # noqa: E402
from src.hyperliquid_rv.execution.executor import HyperliquidExecutor  # noqa: E402
from src.hyperliquid_rv.runtime.engine import (  # noqa: E402
    RuntimeEngine,
    perform_emergency_halt,
    run_soak_steps,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from tests.hyperliquid_rv.e2e import harness  # noqa: E402


# Standard public Foundry/Anvil/Hardhat synthetic test vectors (never real keys)
_SYNTH_KEY_1 = "0x" + "0" * 63 + "1"
_SYNTH_KEY_2 = "0x" + "0" * 63 + "2"
_HH0_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
_HH0_ADDR = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
_HH1_KEY = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"
_HH1_ADDR = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
_SECP256K1_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_SECP256K1_HALF_N = _SECP256K1_N // 2


def _make_specs() -> ExchangeSpecsRegistry:
    perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
    return ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)


class _LegacySignerWithoutAddress:
    """Protocol-only test signer lacking .address to verify backwards compatibility."""

    def sign_l1_action(
        self,
        action,
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address,
        expires_after_ms,
    ):
        _ = (action, nonce_ms, is_mainnet, vault_address, expires_after_ms)
        return {"r": "0x" + "11" * 32, "s": "0x" + "22" * 32, "v": 27}


class TestSecp256k1AndEip712Vectors(unittest.TestCase):
    def test_address_derivation_vectors_eip55(self) -> None:
        self.assertEqual(
            Secp256k1Signer(_SYNTH_KEY_1).address,
            "0x7E5F4552091A69125d5DfCb7b8C2659029395Bdf",
        )
        self.assertEqual(
            Secp256k1Signer(_SYNTH_KEY_2).address,
            "0x2B5AD5c4795c026514f8317c7a215E218DcCD6cF",
        )
        self.assertEqual(Secp256k1Signer(_HH0_KEY).address, _HH0_ADDR)
        # Accept uppercase / missing 0x prefix cleanly
        self.assertEqual(Secp256k1Signer(_HH0_KEY[2:].upper()).address, _HH0_ADDR)
        self.assertEqual(Secp256k1Signer(_HH1_KEY).address, _HH1_ADDR)

    def test_invalid_private_keys_rejected_without_secret_leak(self) -> None:
        bad_keys = [
            "",
            "   ",
            "0x" + "00" * 32,
            hex(_SECP256K1_N),
            hex(_SECP256K1_N + 1),
            "0xdeadbeef1234",
            "0x" + "zz" * 32,
            "0x" + ("ab " * 31) + "ab",
            "badsecret_not_hex_0123456789abcdef0123456789abcdef0123456789abcdef",
        ]
        for bad in bad_keys:
            with self.assertRaises(ValueError) as ctx:
                Secp256k1Signer(bad)
            msg = str(ctx.exception)
            if len(bad.strip()) >= 4:
                self.assertNotIn(bad.strip(), msg)
            self.assertNotIn("deadbeef", msg)
            self.assertNotIn("badsecret", msg)

        signer = Secp256k1Signer(_HH0_KEY)
        self.assertNotIn(_HH0_KEY[2:18], repr(signer))
        self.assertNotIn(_HH0_KEY[2:18], str(signer))

    def test_phantom_agent_eip712_and_rfc6979_deterministic_vector(self) -> None:
        signer = Secp256k1Signer(_HH0_KEY)
        action = build_order_action(
            [
                OrderWireRequest(
                    asset=0,
                    is_buy=True,
                    limit_px="60000",
                    sz="0.001",
                    reduce_only=False,
                    order_type={"limit": {"tif": "Alo"}},
                    cloid=make_cloid("test-vector-1"),
                )
            ]
        )
        nonce_ms = 1_700_000_000_000
        digest, connection_id, typed_data = hash_phantom_agent_eip712(
            action,
            nonce_ms,
            is_mainnet=False,
        )
        self.assertEqual(
            connection_id.hex(),
            "fcfcf46393769140112165dcd6fce38dbb51e9e3fb47564b73718154ccb55c26",
        )
        self.assertEqual(
            digest.hex(),
            "c6ba49e7ce366d6bd8177f5871aa7111d07e4b997836eb06f4d2b0a37327877a",
        )
        self.assertEqual(typed_data["primaryType"], "Agent")
        self.assertEqual(typed_data["message"]["source"], "b")

        sig = signer.sign_l1_action(action, nonce_ms, is_mainnet=False)
        self.assertEqual(
            sig["r"],
            "0x7e46d407e4d18269c4167d59a4e8175eb19132f677684333015b3fbff03e18fe",
        )
        self.assertEqual(
            sig["s"],
            "0x577800e2bf449af1d8fceb1ab46148e5943853f2bc0d28bf5ac2d11b18a932d0",
        )
        self.assertEqual(sig["v"], 28)
        self.assertEqual(len(sig["r"]), 66)
        self.assertEqual(len(sig["s"]), 66)
        self.assertLessEqual(int(sig["s"], 16), _SECP256K1_HALF_N)
        self.assertEqual(
            ecrecover_eth_address(digest, int(sig["r"], 16), int(sig["s"], 16), sig["v"]),
            _HH0_ADDR,
        )

        if ETH_ACCOUNT_AVAILABLE:
            import eth_account

            signed_ea = eth_account.Account.from_key(_HH0_KEY).sign_typed_data(
                full_message=typed_data
            )
            self.assertEqual(int(sig["r"], 16), int(signed_ea.r))
            self.assertEqual(int(sig["s"], 16), int(signed_ea.s))
            self.assertEqual(sig["v"], int(signed_ea.v))

    def test_low_s_normalization_and_v_parity_flip(self) -> None:
        signer = Secp256k1Signer(_HH0_KEY)
        digest = keccak_256(b"vec-1700000000005")
        self.assertEqual(
            digest.hex(),
            "ed5c844696cd09a1e96a143976140becb553f9acbaed2ab6eea3e75f7b4428c8",
        )
        sig = signer.sign_digest(digest)
        r_int = int(sig["r"], 16)
        s_int = int(sig["s"], 16)
        self.assertEqual(sig["v"], 27)
        self.assertLessEqual(s_int, _SECP256K1_HALF_N)
        self.assertEqual(ecrecover_eth_address(digest, r_int, s_int, sig["v"]), _HH0_ADDR)

        # High-s must be rejected by default (EIP-2)
        with self.assertRaises(ValueError):
            ecrecover_eth_address(digest, r_int, _SECP256K1_N - s_int, 28)

    def test_mainnet_signing_blocked_and_legacy_protocol_preserved(self) -> None:
        signer = Secp256k1Signer(_HH0_KEY)
        action = {"type": "scheduleCancel"}
        with self.assertRaises(LiveTradingDisabledError):
            signer.sign_l1_action(action, 1_700_000_000_001, is_mainnet=True)

        # Backwards compatibility: SignerProtocol without .address and short account_address='0xabc'
        specs = _make_specs()
        captured: list[dict] = []

        def _cap_transport(url, payload, timeout):
            _ = (url, timeout)
            captured.append(payload)
            return 200, {}, b'{"status":"ok","response":{"type":"order","data":{"statuses":[{"resting":{"oid":1}}]}}}'

        ex = ExchangeClient(
            specs,
            testnet=True,
            live_trading_enabled=False,
            account_address="0xabc",
            signer=_LegacySignerWithoutAddress(),
            transport=_cap_transport,
        )
        res = ex.place_order("ETH", True, 2000.0, 0.05, tif="Alo")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(ex.account_address, "0xabc")
        self.assertEqual(len(captured), 1)

    def test_exchange_client_all_actions_ecrecover_and_vault_expires(self) -> None:
        specs = _make_specs()
        signer = Secp256k1Signer(_HH0_KEY)
        vault = "0xABCDEF0123456789ABCDEF0123456789ABCDEF01"
        captured: list[dict] = []

        def _cap_transport(url, payload, timeout):
            _ = (url, timeout)
            captured.append(payload)
            return 200, {}, b'{"status":"ok"}'

        ex = ExchangeClient(
            specs,
            testnet=True,
            live_trading_enabled=False,
            vault_address=vault,
            signer=signer,
            transport=_cap_transport,
        )
        self.assertEqual(ex.account_address, _HH0_ADDR)

        exp = 1_900_000_000_000
        ex.place_order("ETH", True, 2000.0, 0.05, tif="Gtc", expires_after_ms=exp)
        ex.place_batch_orders(
            [{"coin": "ETH", "is_buy": True, "px": 2000.0, "sz": 0.05, "tif": "Alo"}],
            expires_after_ms=exp,
        )
        ex.batch_modify(
            [{"oid": 123, "coin": "ETH", "is_buy": True, "px": 2001.0, "sz": 0.05, "tif": "Alo"}],
            expires_after_ms=exp,
        )
        ex.cancel_by_oid([("ETH", 123)], expires_after_ms=exp)
        ex.cancel_by_cloid([("ETH", make_cloid("c1"))], expires_after_ms=exp)
        ex.schedule_cancel(None, expires_after_ms=exp)
        ex.update_leverage("ETH", 3, is_cross=True, expires_after_ms=exp)

        self.assertEqual(len(captured), 7)
        for body in captured:
            self.assertEqual(body["vaultAddress"], vault.lower())
            self.assertEqual(body["expiresAfter"], exp)
            digest, _, _ = hash_phantom_agent_eip712(
                body["action"],
                body["nonce"],
                is_mainnet=False,
                vault_address=body["vaultAddress"],
                expires_after_ms=body["expiresAfter"],
            )
            sig = body["signature"]
            recovered = ecrecover_eth_address(digest, int(sig["r"], 16), int(sig["s"], 16), sig["v"])
            self.assertEqual(recovered, _HH0_ADDR)


class TestEnvSignerAndRuntimeWiring(unittest.TestCase):
    def test_api_wallet_vs_master_wallet_and_paa_signing_disabled(self) -> None:
        # API/Agent wallet: signer.address (_HH0_ADDR) != master_account_address (_HH1_ADDR)
        env_api = {
            "HL_TESTNET_SECRET_KEY": _HH0_KEY,
            "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR.lower(),
        }
        s_api = HyperliquidEnvSigner.from_env(env=env_api)
        self.assertEqual(s_api.address, _HH0_ADDR)
        self.assertEqual(s_api.master_account_address, _HH1_ADDR)
        self.assertTrue(s_api.is_agent_wallet)
        self.assertEqual(s_api.wallet_mode, "api_wallet")

        # Master wallet: signer.address == master_account_address
        env_master = {
            "HL_TESTNET_SECRET_KEY": _HH0_KEY,
            "HL_TESTNET_ACCOUNT_ADDRESS": _HH0_ADDR,
        }
        s_master = HyperliquidEnvSigner.from_env(env=env_master)
        self.assertFalse(s_master.is_agent_wallet)
        self.assertEqual(s_master.wallet_mode, "master_wallet")

        # Mainnet forbidden
        with self.assertRaises(LiveTradingDisabledError):
            HyperliquidEnvSigner.from_env(network="mainnet", env=env_master)

        # PAA_SIGNING_DISABLED=1 blocks signer construction
        with self.assertRaises(SigningUnavailableError):
            HyperliquidEnvSigner.from_env(env={**env_master, "PAA_SIGNING_DISABLED": "1"})

        cfg = load_config()
        creds_dis, signer_dis, diag_dis = resolve_testnet_signing_state(
            cfg,
            env={**env_master, "PAA_SIGNING_DISABLED": "1"},
        )
        self.assertEqual(creds_dis.secret_key, "")
        self.assertIsNone(signer_dis)
        self.assertTrue(diag_dis["signing_disabled"])
        self.assertFalse(diag_dis["testnet_credentials_provisioned"])

        # Partial provisioning warning
        _, _, diag_partial = resolve_testnet_signing_state(
            cfg,
            env={"HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR},
        )
        self.assertFalse(diag_partial["testnet_credentials_provisioned"])
        self.assertEqual(diag_partial["partial_credentials_warning"], "missing_testnet_secret_key")

    def test_real_secp256k1_signer_mock_server_e2e_order_and_cancel(self) -> None:
        specs = _make_specs()
        env_api = {
            "HL_TESTNET_SECRET_KEY": _HH0_KEY,
            "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR,
        }
        signer = HyperliquidEnvSigner.from_env(env=env_api)

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            ex = HyperliquidExecutor(
                specs=specs,
                exchange_url=srv.exchange_url,
                info_url=srv.info_url,
                testnet=True,
                live_trading_enabled=False,
                account_address=signer.master_account_address,
                signer=signer,
            )
            cloid = ex.deterministic_cloid("m7-e2e-1", "ETH", "B")
            res = ex.submit_order(
                coin="ETH",
                is_buy=True,
                px=1990.0,
                sz=0.05,
                tif="Alo",
                cloid=cloid,
            )
            self.assertEqual(res["status"], "ok")
            oid = int(res["response"]["data"]["statuses"][0]["resting"]["oid"])
            c_res = ex.cancel_by_oid([("ETH", oid)])
            self.assertEqual(c_res["status"], "ok")

            # Verify /info used master account (_HH1_ADDR) while /exchange signed by agent (_HH0_ADDR)
            ex_posts = [r for r in srv.requests if r["path"].rstrip("/") == "/exchange"]
            self.assertEqual(len(ex_posts), 2)
            for req in ex_posts:
                body = req["body"]
                digest, _, _ = hash_phantom_agent_eip712(
                    body["action"],
                    body["nonce"],
                    is_mainnet=False,
                )
                sig = body["signature"]
                self.assertEqual(
                    ecrecover_eth_address(digest, int(sig["r"], 16), int(sig["s"], 16), sig["v"]),
                    _HH0_ADDR,
                )

            ex.recover_after_ws_reconnect()  # default user resolves master_account_address via executor
            info_user_reqs = [
                r["body"].get("user")
                for r in srv.requests
                if r["path"].rstrip("/") == "/info" and r["body"].get("type") == "openOrders"
            ]
            self.assertIn(_HH1_ADDR, info_user_reqs)

    def test_runtime_run_soak_steps_live_testnet_wiring_and_fallback(self) -> None:
        perp_meta, asset_ctxs = harness.load_fixture("hl_meta_universe.json")
        captured_posts: list[dict] = []

        def _fake_urlopen(req, timeout=15.0):
            _ = timeout
            url = req.full_url if hasattr(req, "full_url") else str(req)
            body = json.loads(req.data.decode("utf-8"))
            if url.endswith("/info"):
                t = body.get("type")
                if t == "metaAndAssetCtxs":
                    out = [perp_meta, asset_ctxs]
                elif t == "l2Book":
                    coin = body.get("coin", "ETH")
                    px = "2000.0" if coin == "ETH" else "100.0"
                    ask = "2001.0" if coin == "ETH" else "100.1"
                    out = {
                        "coin": coin,
                        "time": 1_700_002_800_000,
                        "levels": [[{"px": px, "sz": "10.0"}], [{"px": ask, "sz": "10.0"}]],
                    }
                elif t == "userFees":
                    out = {"userAddRate": "0.00015", "userCrossRate": "0.00045"}
                else:
                    out = {}
            else:
                captured_posts.append(body)
                out = {
                    "status": "ok",
                    "response": {
                        "type": "order",
                        "data": {"statuses": [{"filled": {"totalSz": "0.02", "avgPx": "2000.5", "oid": 99}}]},
                    },
                }

            class _Resp:
                status = 200
                headers = {}

                def read(self_inner) -> bytes:
                    return json.dumps(out).encode("utf-8")

                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *a):
                    return False

            return _Resp()

        with tempfile.TemporaryDirectory() as tmp:
            # 1) Provisioned env without explicit signer -> auto-wires live_testnet signer
            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "HL_TESTNET_SECRET_KEY": _HH0_KEY,
                        "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR,
                    },
                    clear=False,
                ),
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            ):
                os.environ.pop("PAA_SIGNING_DISABLED", None)
                summary = run_soak_steps(
                    steps=2,
                    min_observations=2,
                    mainnet_info_url="https://api.hyperliquid.xyz/info",
                    testnet_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=Path(tmp) / "live_state",
                    coins=("ETH",),
                    notional_usd=25.0,
                )

            self.assertEqual(summary["testnet_execution_mode"], "live_testnet")
            self.assertGreaterEqual(summary["trades_executed"], 1)
            self.assertGreaterEqual(len(captured_posts), 1)
            for body in captured_posts:
                digest, _, _ = hash_phantom_agent_eip712(body["action"], body["nonce"], is_mainnet=False)
                sig = body["signature"]
                self.assertEqual(
                    ecrecover_eth_address(digest, int(sig["r"], 16), int(sig["s"], 16), sig["v"]),
                    _HH0_ADDR,
                )

            # 2) Unprovisioned / PAA_SIGNING_DISABLED=1 -> graceful fallback to read_only_unprovisioned
            with (
                mock.patch.dict(os.environ, {"PAA_SIGNING_DISABLED": "1"}, clear=False),
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            ):
                summary_ro = run_soak_steps(
                    steps=2,
                    min_observations=2,
                    mainnet_info_url="https://api.hyperliquid.xyz/info",
                    testnet_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=Path(tmp) / "ro_state",
                    coins=("ETH",),
                )
            self.assertEqual(summary_ro["testnet_execution_mode"], "read_only_unprovisioned")
            self.assertEqual(summary_ro["trades_executed"], 0)

    def test_run_soak_steps_uses_testnet_asset_ids_when_different_from_mainnet(self) -> None:
        """Mainnet and Testnet have distinct perp asset indices (e.g. ETH=1 vs ETH=4); execution MUST use Testnet specs."""
        mainnet_meta = {
            "universe": [
                {"name": "BTC", "szDecimals": 5, "maxLeverage": 50},
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 50},
                {"name": "SOL", "szDecimals": 2, "maxLeverage": 20},
            ]
        }
        testnet_meta = {
            "universe": [
                {"name": "SOL", "szDecimals": 2, "maxLeverage": 20},
                {"name": "APT", "szDecimals": 2, "maxLeverage": 10},
                {"name": "ARB", "szDecimals": 1, "maxLeverage": 10},
                {"name": "BTC", "szDecimals": 5, "maxLeverage": 50},
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 50},
            ]
        }
        m_ctxs = [{"markPx": "100.0"} for _ in mainnet_meta["universe"]]
        t_ctxs = [{"markPx": "100.0"} for _ in testnet_meta["universe"]]
        submitted_assets: list[int] = []

        def _fake_urlopen(req, timeout=15.0):
            _ = timeout
            url = req.full_url if hasattr(req, "full_url") else str(req)
            body = json.loads(req.data.decode("utf-8"))
            if url.endswith("/info"):
                t = body.get("type")
                if t == "metaAndAssetCtxs":
                    out = [testnet_meta, t_ctxs] if "testnet" in url else [mainnet_meta, m_ctxs]
                elif t == "l2Book":
                    coin = body.get("coin", "ETH")
                    px = "2000.0" if coin == "ETH" else "100.0"
                    ask = "2001.0" if coin == "ETH" else "100.1"
                    out = {
                        "coin": coin,
                        "time": 1_700_002_800_000,
                        "levels": [[{"px": px, "sz": "10.0"}], [{"px": ask, "sz": "10.0"}]],
                    }
                elif t == "userFees":
                    out = {"userAddRate": "0.00015", "userCrossRate": "0.00045"}
                else:
                    out = {}
            else:
                for o in (body.get("action") or {}).get("orders", []):
                    submitted_assets.append(int(o["a"]))
                out = {
                    "status": "ok",
                    "response": {
                        "type": "order",
                        "data": {"statuses": [{"filled": {"totalSz": "0.02", "avgPx": "2000.5", "oid": 77}}]},
                    },
                }

            class _Resp:
                status = 200
                headers = {}

                def read(self_inner) -> bytes:
                    return json.dumps(out).encode("utf-8")

                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *a):
                    return False

            return _Resp()

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "HL_TESTNET_SECRET_KEY": _HH0_KEY,
                        "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR,
                    },
                    clear=False,
                ),
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            ):
                os.environ.pop("PAA_SIGNING_DISABLED", None)
                summary = run_soak_steps(
                    steps=2,
                    min_observations=2,
                    mainnet_info_url="https://api.hyperliquid.xyz/info",
                    testnet_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=Path(tmp) / "split_meta_state",
                    coins=("ETH", "SOL"),
                    notional_usd=25.0,
                )

        self.assertEqual(summary["testnet_execution_mode"], "live_testnet")
        self.assertGreaterEqual(len(submitted_assets), 2)
        # Must use Testnet asset indices (ETH=4, SOL=0), NEVER Mainnet indices (ETH=1, SOL=2)
        self.assertIn(4, submitted_assets)
        self.assertIn(0, submitted_assets)
        self.assertNotIn(1, submitted_assets)
        self.assertNotIn(2, submitted_assets)

    def test_perform_emergency_halt_wires_signer_for_non_loopback_and_latches_on_bad_key(self) -> None:
        captured_ex: list[dict] = []

        def _fake_urlopen(req, timeout=15.0):
            _ = timeout
            url = req.full_url if hasattr(req, "full_url") else str(req)
            body = json.loads(req.data.decode("utf-8"))
            if url.endswith("/info"):
                t = body.get("type")
                if t == "metaAndAssetCtxs":
                    out = harness.load_fixture("hl_meta_universe.json")
                elif t == "userFees":
                    out = {"userAddRate": "0.00015", "userCrossRate": "0.00045"}
                elif t == "openOrders":
                    self.assertEqual(body.get("user"), _HH1_ADDR)
                    out = [{"coin": "ETH", "oid": 701}]
                else:
                    out = {}
            else:
                captured_ex.append(body)
                action_type = (body.get("action") or {}).get("type")
                if action_type == "cancel":
                    out = {"status": "ok", "response": {"type": "cancel", "data": {"statuses": ["success"]}}}
                else:
                    out = {"status": "ok"}

            class _Resp:
                status = 200
                headers = {}

                def read(self_inner) -> bytes:
                    return json.dumps(out).encode("utf-8")

                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *a):
                    return False

            return _Resp()

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "HL_TESTNET_SECRET_KEY": _HH0_KEY,
                        "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR,
                    },
                    clear=False,
                ),
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            ):
                os.environ.pop("PAA_SIGNING_DISABLED", None)
                res = perform_emergency_halt(
                    state_dir=Path(tmp) / "h1",
                    info_url="https://api.hyperliquid-testnet.xyz/info",
                    exchange_url="https://api.hyperliquid-testnet.xyz/exchange",
                    reason="m7_test_halt",
                )
            self.assertEqual(res["status"], "HALTED")
            self.assertEqual(res["canceled_orders"], 1)
            self.assertTrue(res["schedule_cancel_sent"])
            self.assertEqual(len(captured_ex), 2)
            for body in captured_ex:
                digest, _, _ = hash_phantom_agent_eip712(body["action"], body["nonce"], is_mainnet=False)
                sig = body["signature"]
                self.assertEqual(
                    ecrecover_eth_address(digest, int(sig["r"], 16), int(sig["s"], 16), sig["v"]),
                    _HH0_ADDR,
                )

            # Malformed key during real emergency halt must STILL latch halt_state.json without leaking secret
            bad_val = "0xbadsecret_never_leak_this_string_1234"
            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "HL_TESTNET_SECRET_KEY": bad_val,
                        "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR,
                    },
                    clear=False,
                ),
                mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen),
            ):
                os.environ.pop("PAA_SIGNING_DISABLED", None)
                res_bad = RuntimeEngine(Path(tmp) / "h_bad").emergency_halt(
                    info_url="https://api.hyperliquid-testnet.xyz/info",
                    exchange_url="https://api.hyperliquid-testnet.xyz/exchange",
                )
            self.assertEqual(res_bad["status"], "HALTED")
            self.assertTrue((Path(tmp) / "h_bad" / "halt_state.json").is_file())
            self.assertTrue(any("signer_init_error" in e for e in res_bad.get("cancel_errors", [])))
            self.assertNotIn("badsecret", json.dumps(res_bad))

    def test_cli_dry_run_wallet_modes_and_fail_closed_checks(self) -> None:
        run_script = REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_shadow_testnet.py"
        ops_script = REPO_ROOT / "scripts" / "hyperliquid_rv" / "ops_cli.py"
        base_env = {k: v for k, v in os.environ.items() if k not in {"PAA_SIGNING_DISABLED", "HL_TESTNET_SECRET_KEY", "HL_TESTNET_ACCOUNT_ADDRESS"}}

        # 1) API wallet dry-run
        p_api = subprocess.run(
            [sys.executable, str(run_script), "--network", "testnet", "--dry-run"],
            cwd=str(REPO_ROOT),
            env={**base_env, "HL_TESTNET_SECRET_KEY": _HH0_KEY, "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p_api.returncode, 0, p_api.stderr)
        d_api = json.loads(p_api.stdout)
        self.assertTrue(d_api["signer_ready"])
        self.assertEqual(d_api["signer_address"], _HH0_ADDR)
        self.assertEqual(d_api["wallet_mode"], "api_wallet")
        self.assertEqual(d_api["expected_execution_mode"], "live_testnet")
        self.assertNotIn(_HH0_KEY[2:18], p_api.stdout)

        # 2) Master wallet dry-run
        p_m = subprocess.run(
            [sys.executable, str(run_script), "--network", "testnet", "--dry-run"],
            cwd=str(REPO_ROOT),
            env={**base_env, "HL_TESTNET_SECRET_KEY": _HH0_KEY, "HL_TESTNET_ACCOUNT_ADDRESS": _HH0_ADDR},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p_m.returncode, 0, p_m.stderr)
        self.assertEqual(json.loads(p_m.stdout)["wallet_mode"], "master_wallet")

        # 3) Malformed key exits 2 without leaking secret in both scripts
        bad_key = "0xsuper_bad_secret_key_marker"
        p_bad = subprocess.run(
            [sys.executable, str(run_script), "--network", "testnet", "--dry-run"],
            cwd=str(REPO_ROOT),
            env={**base_env, "HL_TESTNET_SECRET_KEY": bad_key, "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p_bad.returncode, 2)
        self.assertNotIn("super_bad_secret_key_marker", p_bad.stdout + p_bad.stderr)

        p_ops_bad = subprocess.run(
            [
                sys.executable,
                str(ops_script),
                "emergency-halt",
                "--exchange-url",
                "https://api.hyperliquid-testnet.xyz/exchange",
                "--dry-run",
            ],
            cwd=str(REPO_ROOT),
            env={**base_env, "HL_TESTNET_SECRET_KEY": bad_key, "HL_TESTNET_ACCOUNT_ADDRESS": _HH1_ADDR},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p_ops_bad.returncode, 2)
        self.assertNotIn("super_bad_secret_key_marker", p_ops_bad.stdout + p_ops_bad.stderr)

        # 4) --network mock without --mock-url exits 2; --network mainnet exits 2; ops_cli mainnet halt exits 2
        for cmd in (
            [sys.executable, str(run_script), "--network", "mock", "--dry-run"],
            [sys.executable, str(run_script), "--network", "mainnet", "--dry-run"],
            [sys.executable, str(ops_script), "emergency-halt", "--exchange-url", "https://api.hyperliquid.xyz/exchange", "--dry-run"],
        ):
            proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=base_env, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 2, msg=f"Expected exit 2 for {cmd}: {proc.stderr}")

        # 5) PermissionGate check on all new/modified signer files
        gate = PermissionGate()
        files = [
            "src/hyperliquid_rv/exchange/signer.py",
            "src/hyperliquid_rv/exchange/client.py",
            "src/hyperliquid_rv/exchange/__init__.py",
            "src/hyperliquid_rv/config.py",
            "src/hyperliquid_rv/runtime/engine.py",
            "scripts/hyperliquid_rv/run_shadow_testnet.py",
            "scripts/hyperliquid_rv/ops_cli.py",
            "tests/hyperliquid_rv/test_signer.py",
        ]
        diff_text = "\n".join(
            "+" + ln
            for rel in files
            for ln in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        )
        ok, violations = gate.inspect_candidate_diff(files, diff_text)
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
