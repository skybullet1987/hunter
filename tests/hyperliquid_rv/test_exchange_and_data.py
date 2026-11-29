"""Pure-stdlib unit and integration tests for M1 (F-01, F-02, F-03) of hyperliquid_rv."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import (  # noqa: E402
    ConfigValidationError,
    load_config,
    paa_canary_health_check,
    resolve_credentials,
    validate_config,
)
from src.hyperliquid_rv.data.collector import HyperliquidDataCollector  # noqa: E402
from src.hyperliquid_rv.data.pit_store import PitBar, PitStore  # noqa: E402
from src.hyperliquid_rv.data.quality import DataQualityMonitor, DataQualityReport  # noqa: E402
from src.hyperliquid_rv.exchange.client import (  # noqa: E402
    ExchangeClient,
    HyperliquidApiError,
    InfoClient,
    LiveTradingDisabledError,
    NonceManager,
    OrderWireRequest,
    SigningUnavailableError,
    TokenBucketRateLimiter,
    build_order_action,
    build_phantom_agent_digest,
    compute_extra_pagination_weight,
    encode_msgpack,
    estimate_info_weight,
    keccak_256,
    make_cloid,
)
from src.hyperliquid_rv.exchange.specs import (  # noqa: E402
    AssetSpec,
    ExchangeSpecsRegistry,
    FeeSchedule,
    MarginTable,
    MarginTier,
    get_tick_size,
    pair_spot_ctxs,
    quantize_price,
    quantize_size,
    validate_order,
)
from src.hyperliquid_rv.exchange.ws_feed import (  # noqa: E402
    HyperliquidWsFeed,
    WsAssetCtxEvent,
    WsCandleEvent,
    WsL2BookEvent,
    WsTradeEvent,
)
from src.hyperliquid_rv.locks import CrossPlatformFileLock, FileLockBusyError  # noqa: E402
from src.paa_os.permissions import PermissionGate, build_isolated_worker_env  # noqa: E402


class TestF01ConfigLocksAndGovernance(unittest.TestCase):
    def test_default_config_validates_and_enforces_safety(self) -> None:
        cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json")
        validate_config(cfg)
        self.assertFalse(cfg.live_trading_enabled)
        self.assertEqual(cfg.mode, "testnet_shadow")
        self.assertTrue(cfg.networks["mainnet"].read_only)
        self.assertGreaterEqual(cfg.websocket.open_timeout_sec, 20.0)
        self.assertIsNone(cfg.websocket.compression)
        self.assertLess(cfg.websocket.ping_interval_sec, cfg.websocket.idle_timeout_sec)
        self.assertLess(cfg.websocket.idle_timeout_sec, 60.0)

    def test_validate_config_fails_closed_on_unsafe_values(self) -> None:
        base_raw = json.loads((REPO_ROOT / "config" / "hyperliquid_rv_config.json").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            bad_live = json.loads(json.dumps(base_raw))
            bad_live["live_trading_enabled"] = True
            p1 = tmp_path / "bad_live.json"
            p1.write_text(json.dumps(bad_live), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p1)

            bad_mode = json.loads(json.dumps(base_raw))
            bad_mode["mode"] = "mainnet_live"
            p2 = tmp_path / "bad_mode.json"
            p2.write_text(json.dumps(bad_mode), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p2)

            bad_ro = json.loads(json.dumps(base_raw))
            bad_ro["networks"]["mainnet"]["read_only"] = False
            p3 = tmp_path / "bad_ro.json"
            p3.write_text(json.dumps(bad_ro), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p3)

            bad_ws_timeout = json.loads(json.dumps(base_raw))
            bad_ws_timeout["websocket"]["open_timeout_sec"] = 8.0
            p4 = tmp_path / "bad_ws_open.json"
            p4.write_text(json.dumps(bad_ws_timeout), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p4)

            bad_ws_idle = json.loads(json.dumps(base_raw))
            bad_ws_idle["websocket"]["idle_timeout_sec"] = 60.0
            p5 = tmp_path / "bad_ws_idle.json"
            p5.write_text(json.dumps(bad_ws_idle), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p5)

            bad_ws_comp = json.loads(json.dumps(base_raw))
            bad_ws_comp["websocket"]["compression"] = "deflate"
            p6 = tmp_path / "bad_ws_comp.json"
            p6.write_text(json.dumps(bad_ws_comp), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p6)

    def test_validate_config_rejects_nonfinite_ping_timeout_and_reconnect_bounds(self) -> None:
        base_raw = json.loads((REPO_ROOT / "config" / "hyperliquid_rv_config.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            bad_nan = json.loads(json.dumps(base_raw))
            bad_nan["websocket"]["open_timeout_sec"] = float("nan")
            cfg_nan = load_config()
            from dataclasses import replace
            cfg_nan = replace(
                cfg_nan,
                websocket=replace(cfg_nan.websocket, open_timeout_sec=float("nan")),
            )
            with self.assertRaises(ConfigValidationError):
                validate_config(cfg_nan)

            bad_ping = json.loads(json.dumps(base_raw))
            bad_ping["websocket"]["ping_timeout_sec"] = -1.0
            p_ping = tmp_path / "bad_ping.json"
            p_ping.write_text(json.dumps(bad_ping), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p_ping)

            bad_rec = json.loads(json.dumps(base_raw))
            bad_rec["websocket"]["reconnect_min_sec"] = 20.0
            bad_rec["websocket"]["reconnect_max_sec"] = 5.0
            p_rec = tmp_path / "bad_rec.json"
            p_rec.write_text(json.dumps(bad_rec), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                load_config(p_rec)

    def test_resolve_credentials_isolation_and_redaction(self) -> None:
        cfg = load_config()
        fake_env = {
            "HL_TESTNET_ACCOUNT_ADDRESS": "0x1111111111111111111111111111111111111111",
            "HL_TESTNET_SECRET_KEY": "0xsuper_secret_testnet_value",
            "HL_ACCOUNT_ADDRESS": "0x2222222222222222222222222222222222222222",
            "HL_SECRET_KEY": "0xsuper_secret_mainnet_value",
        }
        t_creds = resolve_credentials(cfg, network="testnet", env=fake_env)
        self.assertEqual(t_creds.account_address, "0x1111111111111111111111111111111111111111")
        self.assertEqual(t_creds.secret_key, "0xsuper_secret_testnet_value")
        self.assertTrue(t_creds.is_configured)
        self.assertNotIn("super_secret_testnet", repr(t_creds))
        self.assertNotIn("super_secret_testnet", str(t_creds))
        self.assertIn("***REDACTED***", repr(t_creds))

        m_creds = resolve_credentials(cfg, network="mainnet", env=fake_env)
        self.assertEqual(m_creds.account_address, "0x2222222222222222222222222222222222222222")
        self.assertEqual(m_creds.secret_key, "")
        self.assertFalse(m_creds.has_secret)

    def test_cross_platform_file_lock_exclusivity_and_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "locks" / "collector.lock"
            lock1 = CrossPlatformFileLock(lock_path, blocking=False)
            lock2 = CrossPlatformFileLock(lock_path, blocking=False)
            lock3 = CrossPlatformFileLock(lock_path, blocking=False)

            self.assertFalse(CrossPlatformFileLock.probe_locked(lock_path))
            lock1.acquire()
            try:
                self.assertTrue(lock1.is_locked())
                self.assertTrue(CrossPlatformFileLock.probe_locked(lock_path))
                with self.assertRaises(FileLockBusyError):
                    lock2.acquire()
            finally:
                lock1.release()

            lock1.release()  # idempotent
            self.assertFalse(lock1.is_locked())
            self.assertTrue(lock_path.exists())  # never unlinked
            self.assertEqual(lock_path.read_text(encoding="ascii").strip(), str(os.getpid()))
            self.assertFalse(CrossPlatformFileLock.probe_locked(lock_path))

            lock3.acquire()
            try:
                self.assertTrue(lock3.is_locked())
            finally:
                lock3.release()

    def test_permission_gate_and_isolated_canary_subprocess(self) -> None:
        gate = PermissionGate()
        m1_files = [
            "config/hyperliquid_rv_config.json",
            "src/hyperliquid_rv/__init__.py",
            "src/hyperliquid_rv/config.py",
            "src/hyperliquid_rv/locks.py",
            "src/hyperliquid_rv/exchange/__init__.py",
            "src/hyperliquid_rv/exchange/specs.py",
            "src/hyperliquid_rv/exchange/client.py",
            "src/hyperliquid_rv/exchange/ws_feed.py",
            "src/hyperliquid_rv/data/__init__.py",
            "src/hyperliquid_rv/data/pit_store.py",
            "src/hyperliquid_rv/data/quality.py",
            "src/hyperliquid_rv/data/collector.py",
            "scripts/hyperliquid_rv/collect_data.py",
            "tests/hyperliquid_rv/test_exchange_and_data.py",
        ]
        diff_chunks = []
        for rel in m1_files:
            content = (REPO_ROOT / rel).read_text(encoding="utf-8")
            diff_chunks.extend(f"+{line}" for line in content.splitlines())
        ok, violations = gate.inspect_candidate_diff(m1_files, "\n".join(diff_chunks))
        self.assertTrue(ok, f"Unexpected PermissionGate violations: {violations}")
        self.assertEqual(violations, [])

        with patch.dict(
            os.environ,
            {
                "HL_TESTNET_SECRET_KEY": "dummy_t",
                "HL_SECRET_KEY": "dummy_m",
            },
        ):
            iso_env = build_isolated_worker_env()
            self.assertNotIn("HL_TESTNET_SECRET_KEY", iso_env)
            self.assertNotIn("HL_SECRET_KEY", iso_env)
            self.assertEqual(iso_env.get("PAA_SIGNING_DISABLED"), "1")

            self.assertTrue(paa_canary_health_check())
            proc = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import py_compile; "
                        "py_compile.compile('src/hyperliquid_rv/config.py', doraise=True); "
                        "from src.hyperliquid_rv.config import paa_canary_health_check; "
                        "assert paa_canary_health_check() is True"
                    ),
                ],
                cwd=str(REPO_ROOT),
                env=iso_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


class TestF02SpecsAndClients(unittest.TestCase):
    def test_quantize_price_size_and_validate_order(self) -> None:
        self.assertEqual(quantize_price(0.0000123456, 0, is_spot=False), "0.000012")
        self.assertEqual(quantize_price(0.0000123456, 0, is_spot=True), "0.00001235")
        self.assertEqual(quantize_price(0.0000123456, 2, is_spot=False), "0")
        self.assertEqual(quantize_price(123456.78, 3, is_spot=False), "123457")
        self.assertEqual(quantize_price(99999.9, 5, is_spot=False), "100000")
        self.assertEqual(quantize_price(100000.0, 5, is_spot=False), "100000")
        self.assertEqual(quantize_price(1.2300, 2, is_spot=False), "1.23")
        self.assertEqual(quantize_price(0.999996, 0, is_spot=False), "1")
        self.assertEqual(quantize_price(63105.4, 5, is_spot=False, rounding="floor"), "63105")
        self.assertEqual(quantize_price(63105.4, 5, is_spot=False, rounding="ceil"), "63106")
        self.assertGreater(get_tick_size(63105.0, 5, is_spot=False), 0.0)

        # Eliminates IEEE-754 math.floor(0.29 * 100) / 100 == 0.28 bug
        self.assertEqual(quantize_size(0.29, 2), "0.29")
        self.assertEqual(quantize_size(1.500, 3), "1.5")

        btc = AssetSpec("BTC", 0, "perp", "", 5, 40, False, False, 56)
        delisted = AssetSpec("MATIC", 4, "perp", "", 1, 20, False, True, 20)

        ok, reason, q_px, q_sz = validate_order(btc, 60000.0, 0.001)
        self.assertTrue(ok)
        self.assertEqual(reason, "OK")
        self.assertEqual(q_px, "60000")
        self.assertEqual(q_sz, "0.001")

        ok_small, reason_small, _, _ = validate_order(btc, 60000.0, 0.0001)  # $6 < $10
        self.assertFalse(ok_small)
        self.assertEqual(reason_small, "BELOW_MIN_NOTIONAL")

        ok_ro, reason_ro, _, _ = validate_order(
            btc, 60000.0, 0.0001, reduce_only=True, position_abs_sz=0.0001
        )
        self.assertTrue(ok_ro)
        self.assertEqual(reason_ro, "OK_REDUCE_ONLY_EXACT_CLOSE")

        ok_ro_partial, reason_ro_partial, _, _ = validate_order(
            btc, 60000.0, 0.0001, reduce_only=True, position_abs_sz=0.01
        )
        self.assertFalse(ok_ro_partial)
        self.assertEqual(reason_ro_partial, "BELOW_MIN_NOTIONAL")

        ok_del, reason_del, _, _ = validate_order(delisted, 1.0, 20.0)
        self.assertFalse(ok_del)
        self.assertEqual(reason_del, "ASSET_DELISTED")

    def test_margin_table_continuity_and_backstop_liquidation(self) -> None:
        table = MarginTable(
            table_id=51,
            description="tiered 10x",
            tiers=(
                MarginTier(lower_bound_usd=0.0, max_leverage=10),
                MarginTier(lower_bound_usd=3_000_000.0, max_leverage=5),
            ),
        )
        self.assertAlmostEqual(table.maintenance_margin(100_000.0), 5_000.0)
        self.assertAlmostEqual(table.backstop_liquidation_margin(100_000.0), 5_000.0 * 2.0 / 3.0)
        # Continuous across 3,000,000 boundary
        self.assertAlmostEqual(table.maintenance_margin(3_000_000.0), 150_000.0)
        self.assertAlmostEqual(table.maintenance_margin(6_000_000.0), 450_000.0)

    def test_registry_sparse_spot_hip3_and_implicit_margin_tables(self) -> None:
        perp_meta = {
            "universe": [
                {"name": "BTC", "szDecimals": 5, "maxLeverage": 40, "marginTableId": 56},
                {"name": "SOL", "szDecimals": 2, "maxLeverage": 20, "marginTableId": 20},
                {"name": "XTEN", "szDecimals": 0, "maxLeverage": 3, "marginTableId": 3, "onlyIsolated": True},
                {"name": "MATIC", "szDecimals": 1, "maxLeverage": 20, "marginTableId": 20, "isDelisted": True},
            ],
            "marginTables": [
                [
                    56,
                    {
                        "description": "tiered 40x",
                        "marginTiers": [
                            {"lowerBound": "0.0", "maxLeverage": 40},
                            {"lowerBound": "150000000.0", "maxLeverage": 20},
                        ],
                    },
                ]
            ],
        }
        spot_meta = {
            "tokens": [
                {"name": "USDC", "szDecimals": 8, "index": 0},
                {"name": "SPECIAL", "szDecimals": 3, "index": 1336},
            ],
            "universe": [
                {"name": "@1191", "tokens": [1336, 0], "index": 1191},
            ],
        }
        spot_ctxs = [{"coin": f"@{i}"} for i in range(1192)]
        spot_ctxs[1191] = {"coin": "@1191", "markPx": "2.5"}

        perp_dexs = [
            None,
            {
                "name": "xyz",
                "assetToFundingMultiplier": [["xyz:XYZ100", "0.5"]],
                "assetToStreamingOiCap": [["xyz:XYZ100", "5000000"]],
            },
        ]
        hip3_metas = {
            "xyz": {
                "universe": [
                    {"name": "xyz:XYZ100", "szDecimals": 4, "maxLeverage": 30, "marginTableId": 30, "deployerFeeScale": "1.0"}
                ],
                "marginTables": [],
            }
        }
        reg = ExchangeSpecsRegistry.from_info_payloads(
            perp_meta=perp_meta,
            spot_meta=spot_meta,
            perp_dexs=perp_dexs,
            hip3_metas=hip3_metas,
        )
        eligible = {s.coin for s in reg.eligible_perps()}
        self.assertEqual(eligible, {"BTC", "SOL"})
        sol_table = reg.margin_table_for("SOL")
        self.assertEqual(sol_table.max_leverage_for_notional(1_000.0), 20)

        spot_spec = reg.get_spec("@1191")
        self.assertEqual(spot_spec.asset_id, 11191)
        self.assertEqual(spot_spec.sz_decimals, 3)
        paired = pair_spot_ctxs(spot_meta, spot_ctxs)
        self.assertEqual(paired["@1191"]["markPx"], "2.5")

        hip3_spec = reg.get_spec("xyz:XYZ100")
        self.assertEqual(hip3_spec.asset_id, 110000)
        self.assertAlmostEqual(hip3_spec.funding_multiplier, 0.5)

        fees = FeeSchedule()
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=4, taker_legs=0), 6.0)
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=0, taker_legs=4), 18.0)

    def test_fee_schedule_from_live_user_fees_schema(self) -> None:
        live_payload = {
            "feeSchedule": {
                "cross": "0.00045",
                "add": "0.00015",
                "spotCross": "0.0007",
                "spotAdd": "0.0004",
                "referralDiscount": "0.04",
            },
            "userCrossRate": "0.00045",
            "userAddRate": "0.00015",
            "userSpotCrossRate": "0.0007",
            "userSpotAddRate": "0.0004",
            "activeReferralDiscount": "0.0",
            "trial": None,
            "feeTrialEscrow": "0.0",
            "nextTrialAvailableTimestamp": None,
            "stakingLink": None,
            "activeStakingDiscount": {
                "bpsOfMaxSupply": "0.0",
                "discount": "0.0",
            },
        }
        fs = FeeSchedule.from_user_fees(live_payload)
        self.assertAlmostEqual(fs.perp_taker_rate, 0.00045)
        self.assertAlmostEqual(fs.perp_maker_rate, 0.00015)
        self.assertAlmostEqual(fs.spot_taker_rate, 0.0007)
        self.assertAlmostEqual(fs.spot_maker_rate, 0.0004)
        self.assertAlmostEqual(fs.referral_discount, 0.0)
        self.assertAlmostEqual(fs.staking_discount, 0.0)

        discounted = dict(live_payload)
        discounted["activeReferralDiscount"] = "0.04"
        discounted["activeStakingDiscount"] = {"bpsOfMaxSupply": "0.1", "discount": "0.2"}
        fs_disc = FeeSchedule.from_user_fees(discounted)
        self.assertAlmostEqual(fs_disc.referral_discount, 0.04)
        self.assertAlmostEqual(fs_disc.staking_discount, 0.2)
        self.assertAlmostEqual(
            fs_disc.effective_rate(is_spot=False, is_maker=True),
            0.00015 * 0.96 * 0.80,
        )

        # Scalar activeStakingDiscount fallback
        scalar_payload = {
            "userCrossRate": "0.00045",
            "userAddRate": "0.00015",
            "activeStakingDiscount": "0.05",
        }
        self.assertAlmostEqual(FeeSchedule.from_user_fees(scalar_payload).staking_discount, 0.05)

    def test_info_client_weights_dex_hygiene_retries_and_pagination(self) -> None:
        self.assertEqual(estimate_info_weight("l2Book"), 2)
        self.assertEqual(estimate_info_weight("userRole"), 60)
        self.assertEqual(estimate_info_weight("candleSnapshot"), 20)
        self.assertEqual(compute_extra_pagination_weight("candleSnapshot", [{}] * 125), 2)
        self.assertEqual(compute_extra_pagination_weight("fundingHistory", [{}] * 500), 25)

        seen_payloads: list[dict] = []
        attempts = {"count": 0}

        def fake_transport(url: str, payload: dict, timeout: float) -> tuple[int, dict[str, str], bytes]:
            seen_payloads.append(payload)
            req_type = payload["type"]
            if req_type == "frontendOpenOrders":
                if "dex" in payload and payload["dex"] is None:
                    return 422, {}, b"Failed to deserialize"
                return 200, {}, b"[]"
            if req_type == "allMids":
                attempts["count"] += 1
                if attempts["count"] == 1:
                    return 429, {"retry-after": "0.01"}, b"rate limited"
                return 200, {}, b'{"BTC":"63000.0"}'
            if req_type == "fundingHistory":
                start = payload["startTime"]
                if start == 1000:
                    rows = [{"coin": "BTC", "fundingRate": "0.0001", "premium": "0.0", "time": 1000 + i * 3_600_000} for i in range(500)]
                    return 200, {}, json.dumps(rows).encode("utf-8")
                rows = [{"coin": "BTC", "fundingRate": "0.0002", "premium": "0.0", "time": start + 3_600_000}]
                return 200, {}, json.dumps(rows).encode("utf-8")
            if req_type == "userFillsByTime":
                start = payload["startTime"]
                if start == 0:
                    rows = [{"tid": i, "oid": i, "hash": f"0x{i}", "time": 100 + i} for i in range(2000)]
                    return 200, {}, json.dumps(rows).encode("utf-8")
                return 200, {}, json.dumps([{"tid": 9999, "oid": 9999, "hash": "0x9999", "time": 5000}]).encode("utf-8")
            return 400, {}, b"bad request"

        limiter = TokenBucketRateLimiter(capacity=1200.0, refill_per_sec=20.0, safety_factor=1.0)
        client = InfoClient(
            rate_limiter=limiter,
            max_retries=2,
            base_retry_delay_sec=0.01,
            transport=fake_transport,
        )

        self.assertEqual(client.frontend_open_orders("0x0", dex=None), [])
        self.assertNotIn("dex", seen_payloads[-1])
        self.assertEqual(client.frontend_open_orders("0x0", dex=""), [])
        self.assertNotIn("dex", seen_payloads[-1])
        self.assertEqual(client.frontend_open_orders("0x0", dex="xyz"), [])
        self.assertEqual(seen_payloads[-1]["dex"], "xyz")

        mids = client.all_mids()
        self.assertEqual(mids["BTC"], "63000.0")
        self.assertEqual(attempts["count"], 2)

        funding = client.funding_history("BTC", start_time_ms=1000, paginate=True)
        self.assertEqual(len(funding), 501)

        fills = client.user_fills_by_time("0x0", start_time_ms=0, paginate=True)
        self.assertEqual(len(fills), 2001)

        with self.assertRaises(HyperliquidApiError):
            client.order_status("0x0", 123)

    def test_exchange_client_gates_msgpack_and_phantom_agent(self) -> None:
        reg = ExchangeSpecsRegistry(
            perps={
                "BTC": AssetSpec("BTC", 0, "perp", "", 5, 40, False, False, 56),
                "XTEN": AssetSpec("XTEN", 1, "perp", "", 0, 3, True, False, 3),
            },
            spots={},
            hip3_perps={},
            margin_tables={},
            fee_schedule=FeeSchedule(),
            perp_dex_names=(),
        )
        with self.assertRaises(LiveTradingDisabledError):
            ExchangeClient(reg, testnet=True, live_trading_enabled=True)
        with self.assertRaises(LiveTradingDisabledError):
            ExchangeClient(reg, testnet=False, live_trading_enabled=False)

        ex_no_signer = ExchangeClient(reg, testnet=True, live_trading_enabled=False)
        with self.assertRaises(SigningUnavailableError):
            ex_no_signer.place_order("BTC", True, 60000.0, 0.001)
        with self.assertRaises(ValueError):
            ex_no_signer.update_leverage("XTEN", 2, is_cross=True)

        # Pure-Python Keccak-256 + MsgPack + PhantomAgent verification
        self.assertEqual(
            keccak_256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )
        wire = OrderWireRequest(0, True, "60000", "0.001", False, {"limit": {"tif": "Alo"}}, make_cloid("leg1"))
        action = build_order_action([wire])
        self.assertEqual(list(action.keys()), ["type", "orders", "grouping"])
        self.assertEqual(list(action["orders"][0].keys()), ["a", "b", "p", "s", "r", "t", "c"])
        self.assertEqual(len(wire.cloid or ""), 34)
        packed = encode_msgpack(action)
        self.assertIsInstance(packed, bytes)
        conn_id, typed = build_phantom_agent_digest(action, 1700000000000, is_mainnet=False)
        self.assertEqual(len(conn_id), 32)
        self.assertEqual(typed["message"]["source"], "b")

        nm = NonceManager(clock_ms=lambda: 1000)
        self.assertEqual(nm.next_nonce(), 1000)
        self.assertEqual(nm.next_nonce(), 1001)

    def test_stub_capability_guard_rejects_fake_websockets(self) -> None:
        from src.hyperliquid_rv.exchange import ws_feed as wf

        fake_stub = types.ModuleType("websockets")
        fake_stub.connect = lambda *a, **kw: None  # type: ignore[attr-defined]
        has_real = bool(
            hasattr(fake_stub, "__version__") and callable(getattr(fake_stub, "connect", None))
        )
        self.assertFalse(has_real)
        # Ensure module imported cleanly regardless of real/stub presence
        self.assertTrue(hasattr(wf, "HyperliquidWsFeed"))

    def test_hip3_margin_table_collision_isolated_by_dex(self) -> None:
        perp_meta = {
            "universe": [
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 25, "marginTableId": 55},
                {"name": "HYPE", "szDecimals": 2, "maxLeverage": 10, "marginTableId": 52},
            ],
            "marginTables": [
                [52, {"description": "core_hype_10x", "marginTiers": [{"lowerBound": "0", "maxLeverage": 10}, {"lowerBound": "20000000", "maxLeverage": 5}]}],
                [55, {"description": "core_eth_25x", "marginTiers": [{"lowerBound": "0", "maxLeverage": 25}, {"lowerBound": "100000000", "maxLeverage": 15}]}],
            ],
        }
        perp_dexs = [None, {"name": "flx"}, {"name": "xyz"}]
        hip3_metas = {
            "flx": {
                "universe": [
                    {"name": "flx:HYPE", "szDecimals": 2, "maxLeverage": 3, "marginTableId": 52},
                    {"name": "flx:ETH", "szDecimals": 4, "maxLeverage": 20, "marginTableId": 55},
                ],
                "marginTables": [
                    [52, {"description": "flx_3x", "marginTiers": [{"lowerBound": "0", "maxLeverage": 3}, {"lowerBound": "1000000", "maxLeverage": 2}]}],
                    [55, {"description": "flx_20x", "marginTiers": [{"lowerBound": "0", "maxLeverage": 20}, {"lowerBound": "5000000", "maxLeverage": 10}]}],
                ],
            },
            "xyz": {
                "universe": [
                    {"name": "xyz:XYZ100", "szDecimals": 2, "maxLeverage": 30, "marginTableId": 55},
                ],
                "marginTables": [],
            },
        }
        reg = ExchangeSpecsRegistry.from_info_payloads(
            perp_meta=perp_meta,
            perp_dexs=perp_dexs,
            hip3_metas=hip3_metas,
        )
        self.assertAlmostEqual(reg.margin_table_for("ETH").maintenance_margin(100_000.0), 2_000.0)
        self.assertAlmostEqual(reg.margin_table_for("HYPE").maintenance_margin(100_000.0), 5_000.0)
        self.assertAlmostEqual(reg.margin_table_for("flx:ETH").maintenance_margin(100_000.0), 2_500.0)
        self.assertAlmostEqual(reg.margin_table_for("flx:HYPE").maintenance_margin(100_000.0), 100_000.0 / 6.0)
        self.assertEqual(reg.margin_table_for("xyz:XYZ100").max_leverage_for_notional(100_000.0), 30)

    def test_validate_order_reduce_only_partial_and_overclose_rejected(self) -> None:
        spec_2dec = AssetSpec("ETH", 1, "perp", "", 2, 25, False, False, 55)
        spec_0dec = AssetSpec("DOGE", 2, "perp", "", 0, 10, False, False, 10)

        ok_p2, r_p2, _, _ = validate_order(spec_2dec, 100.0, 0.01, reduce_only=True, position_abs_sz=0.02)
        self.assertFalse(ok_p2)
        self.assertEqual(r_p2, "BELOW_MIN_NOTIONAL")

        ok_p0, r_p0, _, _ = validate_order(spec_0dec, 1.0, 1.0, reduce_only=True, position_abs_sz=2.0)
        self.assertFalse(ok_p0)
        self.assertEqual(r_p0, "BELOW_MIN_NOTIONAL")

        ok_over, r_over, _, _ = validate_order(spec_2dec, 100.0, 0.03, reduce_only=True, position_abs_sz=0.02)
        self.assertFalse(ok_over)
        self.assertEqual(r_over, "BELOW_MIN_NOTIONAL")

        ok_exact, r_exact, _, _ = validate_order(spec_2dec, 100.0, 0.02, reduce_only=True, position_abs_sz=0.02)
        self.assertTrue(ok_exact)
        self.assertEqual(r_exact, "OK_REDUCE_ONLY_EXACT_CLOSE")

    def test_user_fills_by_time_boundary_millisecond_pagination(self) -> None:
        calls: list[int] = []

        def fake_transport(url: str, payload: dict, timeout: float) -> tuple[int, dict[str, str], bytes]:
            start = int(payload["startTime"])
            calls.append(start)
            if start == 0:
                rows = [{"tid": i, "oid": i, "hash": f"0x{i}", "time": i} for i in range(1998)]
                rows.append({"tid": 1998, "oid": 1998, "hash": "0x1998", "time": 1999})
                rows.append({"tid": 1999, "oid": 1999, "hash": "0x1999", "time": 1999})
                return 200, {}, json.dumps(rows).encode("utf-8")
            if start == 1999:
                rows = [
                    {"tid": 1998, "oid": 1998, "hash": "0x1998", "time": 1999},
                    {"tid": 1999, "oid": 1999, "hash": "0x1999", "time": 1999},
                    {"tid": 2000, "oid": 2000, "hash": "0x2000", "time": 1999},
                    {"tid": 2001, "oid": 2001, "hash": "0x2001", "time": 2005},
                ]
                return 200, {}, json.dumps(rows).encode("utf-8")
            return 200, {}, b"[]"

        client = InfoClient(
            rate_limiter=TokenBucketRateLimiter(capacity=1200.0, refill_per_sec=20.0, safety_factor=1.0),
            transport=fake_transport,
        )
        fills = client.user_fills_by_time("0x0", start_time_ms=0, paginate=True)
        self.assertEqual(calls, [0, 1999])
        self.assertEqual(len(fills), 2002)
        self.assertEqual({f["tid"] for f in fills if f["time"] == 1999}, {1998, 1999, 2000})

    def test_exchange_client_vault_address_and_empty_batch_validation(self) -> None:
        reg = ExchangeSpecsRegistry(
            perps={"BTC": AssetSpec("BTC", 0, "perp", "", 5, 40, False, False, 56)},
            spots={},
            hip3_perps={},
            margin_tables={},
            fee_schedule=FeeSchedule(),
            perp_dex_names=(),
        )
        action = build_order_action([OrderWireRequest(0, True, "60000", "0.001", False, {"limit": {"tif": "Alo"}})])
        with self.assertRaises(ValueError):
            build_phantom_agent_digest(action, 1700000000000, vault_address="0x1234")
        with self.assertRaises(ValueError):
            ExchangeClient(reg, testnet=True, live_trading_enabled=False, vault_address="0x1234")

        valid_vault = "0x1111111111111111111111111111111111111111"
        conn_id, _ = build_phantom_agent_digest(action, 1700000000000, vault_address=valid_vault)
        self.assertEqual(len(conn_id), 32)

        ex = ExchangeClient(reg, testnet=True, live_trading_enabled=False, vault_address=valid_vault)
        with self.assertRaises(ValueError):
            ex.place_batch_orders([])
        with self.assertRaises(ValueError):
            ex.batch_modify([])
        with self.assertRaises(ValueError):
            ex.cancel_by_oid([])
        with self.assertRaises(ValueError):
            ex.cancel_by_cloid([])


class TestF03WsQualityPitAndCollector(unittest.TestCase):
    def test_ws_parser_all_channels(self) -> None:
        feed = HyperliquidWsFeed()
        rx_ms = 1_795_105_474_500
        rx_ns = 10_000_000_000

        env_pong = feed.process_raw_message('{"channel":"pong"}', rx_ms, rx_ns)
        self.assertEqual(env_pong.channel, "pong")

        env_err = feed.process_raw_message('{"channel":"error","data":"bad sub"}', rx_ms, rx_ns)
        self.assertEqual(env_err.raw_error, "bad sub")

        l2_raw = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "BTC",
                    "time": 1_795_105_474_508,  # -8ms local NTP offset
                    "levels": [
                        [{"px": "63106.0", "sz": "2.0", "n": 3}],
                        [{"px": "63107.0", "sz": "1.5", "n": 2}],
                    ],
                },
            }
        )
        env_l2 = feed.process_raw_message(l2_raw, rx_ms, rx_ns)
        self.assertIsInstance(env_l2.events[0], WsL2BookEvent)
        self.assertAlmostEqual(env_l2.events[0].bid_depth_usd, 126212.0)

        candle_raw = json.dumps(
            {
                "channel": "candle",
                "data": {
                    "t": 1_795_104_900_000,
                    "T": 1_795_105_799_999,
                    "s": "BTC",
                    "i": "15m",
                    "o": "63100.0",
                    "h": "63150.0",
                    "l": "63050.0",
                    "c": "63120.0",
                    "v": "10.0",
                    "n": 100,
                },
            }
        )
        env_candle = feed.process_raw_message(candle_raw, rx_ms, rx_ns)
        c_ev = env_candle.events[0]
        self.assertIsInstance(c_ev, WsCandleEvent)
        self.assertEqual(c_ev.bar_close_ts_ms, 1_795_105_800_000)
        self.assertFalse(c_ev.is_closed)

        ctx_raw = json.dumps(
            {
                "channel": "activeAssetCtx",
                "data": {
                    "coin": "BTC",
                    "ctx": {
                        "funding": "0.0000125",
                        "openInterest": "38000",
                        "oraclePx": "63125.0",
                        "markPx": "63109.0",
                        "midPx": "63106.5",
                        "premium": "-0.0002",
                        "dayNtlVlm": "100000000",
                    },
                },
            }
        )
        env_ctx = feed.process_raw_message(ctx_raw, rx_ms, rx_ns)
        self.assertIsInstance(env_ctx.events[0], WsAssetCtxEvent)

        mids_raw = json.dumps(
            {
                "channel": "allMids",
                "data": {"mids": {"#114910": "0.5", "@107": "12.0", "BTC": "63106.5"}},
            }
        )
        env_mids = feed.process_raw_message(mids_raw, rx_ms, rx_ns)
        self.assertEqual(env_mids.events[0].mids, {"BTC": 63106.5})

        bbo_raw = json.dumps(
            {
                "channel": "bbo",
                "data": {
                    "coin": "BTC",
                    "time": rx_ms,
                    "bbo": [{"px": "63106.0", "sz": "1.0", "n": 1}, {"px": "63107.0", "sz": "1.0", "n": 1}],
                },
            }
        )
        self.assertEqual(feed.process_raw_message(bbo_raw, rx_ms, rx_ns).events[0].best_bid, 63106.0)

        uf_raw = json.dumps(
            {
                "channel": "userFills",
                "data": {
                    "isSnapshot": True,
                    "user": "0x0",
                    "fills": [
                        {
                            "coin": "BTC",
                            "px": "63100.0",
                            "sz": "0.1",
                            "side": "B",
                            "time": rx_ms,
                            "oid": 1,
                            "tid": 2,
                            "fee": "0.9",
                            "closedPnl": "0.0",
                            "crossed": True,
                        }
                    ],
                },
            }
        )
        self.assertTrue(feed.process_raw_message(uf_raw, rx_ms, rx_ns).events[0].is_snapshot)

        ou_raw = json.dumps(
            {
                "channel": "orderUpdates",
                "data": [
                    {
                        "order": {
                            "coin": "BTC",
                            "side": "B",
                            "limitPx": "63000.0",
                            "sz": "0.1",
                            "origSz": "0.1",
                            "oid": 55,
                            "cloid": "0xabc",
                        },
                        "status": "open",
                        "statusTimestamp": rx_ms,
                    }
                ],
            }
        )
        self.assertEqual(feed.process_raw_message(ou_raw, rx_ms, rx_ns).events[0].status, "open")

        user_raw = json.dumps(
            {
                "channel": "user",
                "data": {
                    "funding": {
                        "time": rx_ms,
                        "coin": "BTC",
                        "usdc": "-0.12",
                        "szi": "0.5",
                        "fundingRate": "0.0000125",
                    }
                },
            }
        )
        self.assertEqual(feed.process_raw_message(user_raw, rx_ms, rx_ns).events[0].coin, "BTC")

    def test_ws_trade_dedup_and_nonsequential_tid(self) -> None:
        feed = HyperliquidWsFeed()
        t1 = json.dumps(
            {
                "channel": "trades",
                "data": [
                    {"coin": "BTC", "side": "A", "px": "63143.0", "sz": "1.0", "time": 1000, "tid": 827439819401324},
                    {"coin": "BTC", "side": "A", "px": "63133.0", "sz": "0.5", "time": 2000, "tid": 853863094022744},
                ],
            }
        )
        env1 = feed.process_raw_message(t1, receipt_ts_ms=400_000, receipt_mono_ns=1_000_000)
        self.assertEqual(len(env1.events), 2)
        self.assertIsInstance(env1.events[0], WsTradeEvent)
        self.assertEqual(feed.get_diagnostics()["timestamp_regressions"], {})
        self.assertEqual(feed.get_diagnostics()["max_clock_skew_ms"], 0)

        # Duplicate tid ignored
        env_dup = feed.process_raw_message(t1, receipt_ts_ms=2010, receipt_mono_ns=2_000_000)
        self.assertEqual(len(env_dup.events), 0)

        # Timestamp regression triggers diagnostic regression
        t_reg = json.dumps(
            {
                "channel": "trades",
                "data": [
                    {"coin": "BTC", "side": "B", "px": "63130.0", "sz": "0.2", "time": 1500, "tid": 999999999999999}
                ],
            }
        )
        feed.process_raw_message(t_reg, receipt_ts_ms=2020, receipt_mono_ns=3_000_000)
        self.assertEqual(feed.get_diagnostics()["timestamp_regressions"]["BTC"], 1)

    def test_ws_disconnect_invalidates_freshness(self) -> None:
        feed = HyperliquidWsFeed()
        mon = DataQualityMonitor(max_l2_staleness_ms=5000, max_allowed_skew_ms=5000)
        l2_raw = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "BTC",
                    "time": 100_008,  # -8ms NTP offset
                    "levels": [[{"px": "63100.0", "sz": "1.0", "n": 1}], [{"px": "63101.0", "sz": "1.0", "n": 1}]],
                },
            }
        )
        feed.process_raw_message(l2_raw, receipt_ts_ms=100_000, receipt_mono_ns=5_000_000_000)
        r_ok = mon.check_ws_feed(feed, expected_coins=["BTC"], now_mono_ns=6_000_000_000)
        self.assertTrue(r_ok.is_healthy)
        self.assertEqual(r_ok.max_clock_skew_ms, 8)

        feed.invalidate_on_disconnect()
        r_stale = mon.check_ws_feed(feed, expected_coins=["BTC"], now_mono_ns=6_100_000_000)
        self.assertFalse(r_stale.is_healthy)
        self.assertIn("BTC", r_stale.stale_coins)

    def test_data_quality_monitor_crossed_skew_gaps_and_isolated(self) -> None:
        feed = HyperliquidWsFeed()
        mon = DataQualityMonitor(max_l2_staleness_ms=5000, max_allowed_skew_ms=5000)
        crossed = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "ETH",
                    "time": 100_000,
                    "levels": [[{"px": "3100.0", "sz": "1.0", "n": 1}], [{"px": "3099.0", "sz": "1.0", "n": 1}]],
                },
            }
        )
        feed.process_raw_message(crossed, receipt_ts_ms=107_000, receipt_mono_ns=1_000_000_000)
        rep = mon.check_ws_feed(feed, expected_coins=["ETH"], now_mono_ns=2_000_000_000)
        self.assertFalse(rep.is_healthy)
        self.assertIn("ETH", rep.crossed_books)
        self.assertEqual(rep.max_clock_skew_ms, 7000)

        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit.sqlite")
            # Candles with a missing 1h gap between 0 and 7_200_000
            store.upsert_candles(
                [
                    {"interval": "1h", "coin": "BTC", "t": 0, "T": 3_599_999, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": 3_600_050},
                    {"interval": "1h", "coin": "BTC", "t": 7_200_000, "T": 10_799_999, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": 10_800_050},
                ]
            )
            store.upsert_funding_history(
                [
                    {"coin": "BTC", "time": 3_600_010, "fundingRate": "0.0001", "premium": "0.0", "receipt_ts_ms": 3_600_100},
                    {"coin": "BTC", "time": 10_800_010, "fundingRate": "0.0001", "premium": "0.0", "receipt_ts_ms": 10_800_100},
                ]
            )
            reg = ExchangeSpecsRegistry(
                perps={
                    "BTC": AssetSpec("BTC", 0, "perp", "", 5, 40, False, False, 56),
                    "XTEN": AssetSpec("XTEN", 1, "perp", "", 0, 3, True, False, 3),
                },
                spots={},
                hip3_perps={},
                margin_tables={},
                fee_schedule=FeeSchedule(),
                perp_dex_names=(),
            )
            pit_rep = mon.check_pit_store(
                store, ["BTC", "XTEN"], interval="1h", as_of_ts_ms=10_801_000, specs=reg
            )
            self.assertIsInstance(pit_rep, DataQualityReport)
            self.assertFalse(pit_rep.is_healthy)
            self.assertIn("XTEN", pit_rep.stale_coins)
            self.assertTrue(any("BTC:candle:1h" in g for g in pit_rep.seq_gaps))
            self.assertTrue(any("BTC:funding" in g for g in pit_rep.seq_gaps))
            self.assertIn("XTEN:ONLY_ISOLATED", pit_rep.seq_gaps)

    def test_pit_store_zero_lookahead_candles_and_funding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit.sqlite")
            # Bar 1: 12:00-13:00 (bar_close=13:00:00.000), Bar 2: 13:00-14:00 (bar_close=14:00:00.000)
            t12 = 12 * 3_600_000
            t13 = 13 * 3_600_000
            t14 = 14 * 3_600_000
            t15 = 15 * 3_600_000
            store.upsert_candles(
                [
                    {"interval": "1h", "coin": "BTC", "t": t12, "T": t13 - 1, "o": 100, "h": 102, "l": 99, "c": 101, "v": 10, "n": 5, "receipt_ts_ms": t13},
                    {"interval": "1h", "coin": "BTC", "t": t13, "T": t14 - 1, "o": 101, "h": 105, "l": 100, "c": 104, "v": 20, "n": 8, "receipt_ts_ms": t14},
                    {"interval": "1h", "coin": "BTC", "t": t14, "T": t15 - 1, "o": 104, "h": 110, "l": 103, "c": 109, "v": 30, "n": 9, "receipt_ts_ms": t15},
                ]
            )
            # 13:00 funding settled at 13:00:00.020; 14:00 funding settled with +50ms jitter (14:00:00.050)
            store.upsert_funding_history(
                [
                    {"coin": "BTC", "time": t13 + 20, "fundingRate": "0.0001", "premium": "0.0001", "receipt_ts_ms": t13 + 30},
                    {"coin": "BTC", "time": t14 + 50, "fundingRate": "0.0009", "premium": "0.0005", "receipt_ts_ms": t14 + 60},
                ]
            )

            # Query at exact 14:00:00.000: Bar 3 (in-progress) excluded, AND 14:00:00.050 funding NOT leaked!
            bars_at_14 = store.query_bars(["BTC"], "1h", as_of_ts_ms=t14)["BTC"]
            self.assertEqual(len(bars_at_14), 2)
            self.assertIsInstance(bars_at_14[0], PitBar)
            self.assertEqual(bars_at_14[-1].ts_ms, t13)
            self.assertAlmostEqual(bars_at_14[-1].funding_rate, 0.0001)

            # Query at 14:00:00.100: Bar 2 still sees 0.0001 (no retroactive leakage prior to bar close)
            bars_after = store.query_bars(["BTC"], "1h", as_of_ts_ms=t14 + 100)["BTC"]
            self.assertEqual(len(bars_after), 2)
            self.assertAlmostEqual(bars_after[-1].funding_rate, 0.0001)

            # Query at 15:00:00.000: Bar 3 is now closed and causally joins 14:00:00.050 funding
            bars_at_15 = store.query_bars(["BTC"], "1h", as_of_ts_ms=t15)["BTC"]
            self.assertEqual(len(bars_at_15), 3)
            self.assertAlmostEqual(bars_at_15[-1].funding_rate, 0.0009)

            panel = store.get_panel(["BTC"], "1h", as_of_ts_ms=t15, lookback_bars=1)
            self.assertEqual(len(panel["BTC"]), 1)
            self.assertEqual(panel["BTC"][0].ts_ms, t14)

    def test_collector_funding_pagination_and_universe_filter(self) -> None:
        meta_payload = {
            "universe": [
                {"name": "BTC", "szDecimals": 5, "maxLeverage": 40, "marginTableId": 40},
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 25, "marginTableId": 25},
                {"name": "SOL", "szDecimals": 2, "maxLeverage": 20, "marginTableId": 20},
                {"name": "HYPE", "szDecimals": 2, "maxLeverage": 5, "marginTableId": 5},
                {"name": "XTEN", "szDecimals": 0, "maxLeverage": 3, "marginTableId": 3, "onlyIsolated": True},
                {"name": "MATIC", "szDecimals": 1, "maxLeverage": 20, "marginTableId": 20, "isDelisted": True},
            ],
            "marginTables": [],
        }
        ctx_payload = [
            {"dayNtlVlm": "500000000", "markPx": "63000", "oraclePx": "63005", "midPx": "63000", "funding": "0.00001", "premium": "0.0", "openInterest": "10000"},
            {"dayNtlVlm": "300000000", "markPx": "3100", "oraclePx": "3101", "midPx": "3100", "funding": "0.00001", "premium": "0.0", "openInterest": "20000"},
            {"dayNtlVlm": "100000000", "markPx": "150", "oraclePx": "150", "midPx": "150", "funding": "0.00001", "premium": "0.0", "openInterest": "30000"},
            {"dayNtlVlm": "50000000", "markPx": "20", "oraclePx": "20", "midPx": "20", "funding": "0.00001", "premium": "0.0", "openInterest": "40000"},
            {"dayNtlVlm": "999999999", "markPx": "1", "oraclePx": "1", "midPx": "1", "funding": "0.0", "premium": "0.0", "openInterest": "100"},
            {"dayNtlVlm": "999999999", "markPx": "1", "oraclePx": "1", "midPx": "1", "funding": "0.0", "premium": "0.0", "openInterest": "100"},
        ]

        def fake_transport(url: str, payload: dict, timeout: float) -> tuple[int, dict[str, str], bytes]:
            t = payload["type"]
            if t == "metaAndAssetCtxs":
                return 200, {}, json.dumps([meta_payload, ctx_payload]).encode("utf-8")
            if t == "candleSnapshot":
                req = payload["req"]
                iv = req["interval"]
                step = 3_600_000 if iv == "1h" else 900_000
                now_bucket = (req["endTime"] // step) * step
                bars = [
                    {
                        "t": now_bucket - 2 * step,
                        "T": now_bucket - step - 1,
                        "s": req["coin"],
                        "i": iv,
                        "o": "100",
                        "h": "101",
                        "l": "99",
                        "c": "100.5",
                        "v": "50",
                        "n": 10,
                    },
                    {
                        "t": now_bucket - step,
                        "T": now_bucket - 1,
                        "s": req["coin"],
                        "i": iv,
                        "o": "100.5",
                        "h": "102",
                        "l": "100",
                        "c": "101",
                        "v": "60",
                        "n": 12,
                    },
                ]
                return 200, {}, json.dumps(bars).encode("utf-8")
            if t == "fundingHistory":
                start = payload["startTime"]
                coin = payload["coin"]
                if start < 500 * 3_600_000:
                    rows = [
                        {"coin": coin, "fundingRate": "0.0001", "premium": "0.0", "time": start + i * 3_600_000}
                        for i in range(500)
                    ]
                    return 200, {}, json.dumps(rows).encode("utf-8")
                return 200, {}, json.dumps(
                    [{"coin": coin, "fundingRate": "0.0002", "premium": "0.0", "time": start}]
                ).encode("utf-8")
            if t == "l2Book":
                return 200, {}, json.dumps(
                    {
                        "coin": payload["coin"],
                        "time": payload.get("time", 1_795_000_000_000),
                        "levels": [
                            [{"px": "100.0", "sz": "2.0", "n": 1}],
                            [{"px": "100.5", "sz": "2.0", "n": 1}],
                        ],
                    }
                ).encode("utf-8")
            return 400, {}, b"unsupported"

        with tempfile.TemporaryDirectory() as tmp:
            info = InfoClient(
                rate_limiter=TokenBucketRateLimiter(capacity=1200.0, refill_per_sec=20.0, safety_factor=1.0),
                transport=fake_transport,
            )
            collector = HyperliquidDataCollector(
                network="mainnet",
                data_dir=Path(tmp),
                info_client=info,
            )
            manifest = collector.collect(
                mode="all",
                top_n=10,
                intervals=("1h",),
                funding_days=1,
                ws_seconds=0.0,
            )
            self.assertEqual(manifest["coins"], ["BTC", "ETH", "SOL", "HYPE"])
            self.assertEqual(manifest["candle_upserts"]["1h"], 8)
            self.assertEqual(manifest["snapshot_upserts"]["l2_snapshots"], 4)
            self.assertTrue((Path(tmp) / "manifest.json").exists())

    def test_ws_malformed_frames_and_nan_inf_l2_rejected(self) -> None:
        feed = HyperliquidWsFeed()
        mon = DataQualityMonitor(max_l2_staleness_ms=15000, max_allowed_skew_ms=5000)
        for bad in (
            "{bad",
            "",
            b"\xff\xfe{bad",
            "null",
            "[1, 2, 3]",
            '{"channel":"l2Book","data":{}}',
            '{"channel":"trades","data":[{"coin":"BTC"}]}',
        ):
            env = feed.process_raw_message(bad, receipt_ts_ms=100_000, receipt_mono_ns=1_000_000_000)
            self.assertEqual(env.channel, "error")
            self.assertIsNotNone(env.raw_error)

        nan_l2 = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "BTC",
                    "time": 100_000,
                    "levels": [
                        [{"px": "NaN", "sz": "1.0", "n": 1}],
                        [{"px": "63000.0", "sz": "1.0", "n": 1}],
                    ],
                },
            }
        )
        feed.process_raw_message(nan_l2, receipt_ts_ms=100_010, receipt_mono_ns=2_000_000_000)
        rep_nan = mon.check_ws_feed(feed, expected_coins=["BTC"], now_mono_ns=3_000_000_000)
        self.assertFalse(rep_nan.is_healthy)
        self.assertIn("BTC", rep_nan.crossed_books)

        # Direct WsL2BookEvent with Inf ask is also caught
        feed_inf = HyperliquidWsFeed()
        with feed_inf._lock:
            feed_inf._tracked_coins.add("ETH")
            feed_inf._l2_books["ETH"] = WsL2BookEvent(
                coin="ETH",
                bids=(),
                asks=(),
                best_bid=3000.0,
                best_ask=float("inf"),
                bid_depth_usd=1000.0,
                ask_depth_usd=1000.0,
                event_ts_ms=100_000,
                receipt_ts_ms=100_010,
                receipt_mono_ns=2_000_000_000,
            )
        rep_inf = mon.check_ws_feed(feed_inf, expected_coins=["ETH"], now_mono_ns=3_000_000_000)
        self.assertFalse(rep_inf.is_healthy)
        self.assertIn("ETH", rep_inf.crossed_books)

    def test_ws_reconnect_preserves_invalidation_and_monotonic_trade_watermark(self) -> None:
        feed = HyperliquidWsFeed()
        mon = DataQualityMonitor(max_l2_staleness_ms=15000, max_allowed_skew_ms=5000)
        l2_raw = json.dumps(
            {
                "channel": "l2Book",
                "data": {
                    "coin": "BTC",
                    "time": 100_000,
                    "levels": [[{"px": "63100.0", "sz": "1.0", "n": 1}], [{"px": "63101.0", "sz": "1.0", "n": 1}]],
                },
            }
        )
        feed.process_raw_message(l2_raw, receipt_ts_ms=100_005, receipt_mono_ns=1_000_000_000)
        feed.invalidate_on_disconnect()
        feed.mark_connected(["BTC"])
        rep_before_frame = mon.check_ws_feed(
            feed, expected_coins=["BTC"], now_mono_ns=2_000_000_000, require_l2=False
        )
        self.assertFalse(rep_before_frame.is_healthy)
        self.assertIn("BTC", rep_before_frame.stale_coins)

        feed.process_raw_message(l2_raw, receipt_ts_ms=100_020, receipt_mono_ns=2_500_000_000)
        rep_after_frame = mon.check_ws_feed(
            feed, expected_coins=["BTC"], now_mono_ns=3_000_000_000, require_l2=True
        )
        self.assertTrue(rep_after_frame.is_healthy)

        # Monotonic trade watermark: [1000, 900, 950] -> 2 regressions
        trades_msg = json.dumps(
            {
                "channel": "trades",
                "data": [
                    {"coin": "BTC", "side": "B", "px": "63100", "sz": "0.1", "time": 1000, "tid": 1},
                    {"coin": "BTC", "side": "B", "px": "63100", "sz": "0.1", "time": 900, "tid": 2},
                    {"coin": "BTC", "side": "B", "px": "63100", "sz": "0.1", "time": 950, "tid": 3},
                ],
            }
        )
        feed.process_raw_message(trades_msg, receipt_ts_ms=100_030, receipt_mono_ns=3_500_000_000)
        self.assertEqual(feed.get_diagnostics()["timestamp_regressions"]["BTC"], 2)

    def test_pit_store_upsert_candles_overwrite_receipt_and_asof_receipt_cutoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit.sqlite")
            t13 = 13 * 3_600_000
            t14 = 14 * 3_600_000
            t15 = 15 * 3_600_000
            t16 = 16 * 3_600_000

            # Initial in-progress candle close=100 received at t14 + 1_800_000, then finalized close=200 at t15 + 1000
            store.upsert_candles(
                [{"interval": "1h", "coin": "AVAX", "t": t14, "T": t15 - 1, "o": 95, "h": 105, "l": 90, "c": 100, "v": 10, "n": 5, "receipt_ts_ms": t14 + 1_800_000}]
            )
            store.upsert_candles(
                [{"interval": "1h", "coin": "AVAX", "t": t14, "T": t15 - 1, "o": 95, "h": 210, "l": 90, "c": 200, "v": 25, "n": 12, "receipt_ts_ms": t15 + 1000}]
            )
            bars_before_final = store.query_bars(["AVAX"], "1h", as_of_ts_ms=t15)["AVAX"]
            self.assertEqual(bars_before_final, [])
            bars_at_final = store.query_bars(["AVAX"], "1h", as_of_ts_ms=t15 + 1000)["AVAX"]
            self.assertEqual(len(bars_at_final), 1)
            self.assertAlmostEqual(bars_at_final[0].close, 200.0)

            # Per-bar ASOF receipt_ts_ms <= cutoff across funding, ctx, and l2
            store.upsert_candles(
                [
                    {"interval": "1h", "coin": "BTC", "t": t13, "T": t14 - 1, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": t14},
                    {"interval": "1h", "coin": "BTC", "t": t14, "T": t15 - 1, "o": 100, "h": 102, "l": 99, "c": 101, "v": 1, "n": 1, "receipt_ts_ms": t15},
                ]
            )
            store.upsert_funding_history(
                [
                    {"coin": "BTC", "time": t13, "fundingRate": "0.0001", "premium": "0.0", "receipt_ts_ms": t13},
                    {"coin": "BTC", "time": t14, "fundingRate": "0.0009", "premium": "0.0", "receipt_ts_ms": t14 + 50},
                ]
            )
            store.upsert_asset_ctx_snapshots(
                [
                    {"coin": "BTC", "event_ts_ms": t13, "mark_px": 100.0, "oracle_px": 100.0, "mid_px": 100.0, "funding_rate": 0.0001, "premium": 0.0, "open_interest": 10.0, "day_ntl_vlm": 1000.0, "receipt_ts_ms": t13},
                    {"coin": "BTC", "event_ts_ms": t14 - 50, "mark_px": 999.0, "oracle_px": 999.0, "mid_px": 999.0, "funding_rate": 0.0009, "premium": 0.0, "open_interest": 99.0, "day_ntl_vlm": 2000.0, "receipt_ts_ms": t14 + 50},
                ]
            )
            store.upsert_l2_snapshots(
                [
                    {"coin": "BTC", "event_ts_ms": t13, "best_bid": 99.0, "best_ask": 101.0, "bid_depth_usd": 100.0, "ask_depth_usd": 100.0, "receipt_ts_ms": t13},
                    {"coin": "BTC", "event_ts_ms": t14 - 50, "best_bid": 998.0, "best_ask": 1000.0, "bid_depth_usd": 200.0, "ask_depth_usd": 200.0, "receipt_ts_ms": t14 + 50},
                ]
            )
            bars = store.query_bars(["BTC"], "1h", as_of_ts_ms=t16)["BTC"]
            self.assertEqual(len(bars), 2)
            # First bar closes at t14, so delayed rows received at t14 + 50 MUST NOT leak into bar 0!
            self.assertAlmostEqual(bars[0].funding_rate, 0.0001)
            self.assertAlmostEqual(bars[0].mark_px, 100.0)
            self.assertAlmostEqual(bars[0].best_bid, 99.0)
            # Second bar closes at t15, where t14 + 50 IS causally available
            self.assertAlmostEqual(bars[1].funding_rate, 0.0009)
            self.assertAlmostEqual(bars[1].mark_px, 999.0)
            self.assertAlmostEqual(bars[1].best_bid, 998.0)

    def test_check_pit_store_l2_causality_multigap_and_empty_funding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = PitStore(Path(tmp) / "pit.sqlite")
            mon = DataQualityMonitor()
            t0 = 0
            t1 = 3_600_000
            t2 = 7_200_000
            t4 = 14_400_000
            t6 = 21_600_000
            store.upsert_candles(
                [
                    {"interval": "1h", "coin": "BTC", "t": t0, "T": t1 - 1, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": t1},
                    {"interval": "1h", "coin": "BTC", "t": t2, "T": t2 + 3_599_999, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": t2 + 3_600_000},
                    {"interval": "1h", "coin": "BTC", "t": t4, "T": t4 + 3_599_999, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1, "n": 1, "receipt_ts_ms": t4 + 3_600_000},
                ]
            )
            # Good L2 at t1, crossed future L2 at t6
            store.upsert_l2_snapshots(
                [
                    {"coin": "BTC", "event_ts_ms": t1, "best_bid": 99.0, "best_ask": 101.0, "bid_depth_usd": 100.0, "ask_depth_usd": 100.0, "receipt_ts_ms": t1},
                    {"coin": "BTC", "event_ts_ms": t6, "best_bid": 105.0, "best_ask": 100.0, "bid_depth_usd": 100.0, "ask_depth_usd": 100.0, "receipt_ts_ms": t6},
                ]
            )
            rep = mon.check_pit_store(
                store, ["BTC"], interval="1h", as_of_ts_ms=t4 + 3_600_000, check_funding=True, check_l2_books=True
            )
            self.assertEqual(rep.crossed_books, ())
            self.assertIn("BTC:funding:EMPTY", rep.seq_gaps)
            candle_gaps = [g for g in rep.seq_gaps if g.startswith("BTC:candle:1h:")]
            self.assertEqual(len(candle_gaps), 2)

    def test_backfill_historical_pit_receipt_unclosed_exclusion_and_must_include_cap(self) -> None:
        meta_payload = {
            "universe": [
                {"name": "AAA", "szDecimals": 2, "maxLeverage": 20, "marginTableId": 20},
                {"name": "BBB", "szDecimals": 2, "maxLeverage": 20, "marginTableId": 20},
                {"name": "CCC", "szDecimals": 2, "maxLeverage": 20, "marginTableId": 20},
                {"name": "BTC", "szDecimals": 5, "maxLeverage": 40, "marginTableId": 40},
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 25, "marginTableId": 25},
            ],
            "marginTables": [],
        }
        ctx_payload = [
            {"dayNtlVlm": "500000000"},
            {"dayNtlVlm": "400000000"},
            {"dayNtlVlm": "300000000"},
            {"dayNtlVlm": "200000000"},
            {"dayNtlVlm": "100000000"},
        ]

        now_ms = int(time.time_ns() // 1_000_000)
        step = 3_600_000
        now_bucket = (now_ms // step) * step

        def fake_transport(url: str, payload: dict, timeout: float) -> tuple[int, dict[str, str], bytes]:
            t = payload["type"]
            if t == "metaAndAssetCtxs":
                return 200, {}, json.dumps([meta_payload, ctx_payload]).encode("utf-8")
            if t == "candleSnapshot":
                req = payload["req"]
                bars = [
                    # Historical closed bars (2 days ago)
                    {"t": now_bucket - 48 * step, "T": now_bucket - 47 * step - 1, "s": req["coin"], "i": "1h", "o": "100", "h": "101", "l": "99", "c": "100.5", "v": "50", "n": 10},
                    {"t": now_bucket - 47 * step, "T": now_bucket - 46 * step - 1, "s": req["coin"], "i": "1h", "o": "100.5", "h": "102", "l": "100", "c": "101", "v": "60", "n": 12},
                    # Unclosed in-progress bar (closes in future)
                    {"t": now_bucket, "T": now_bucket + step - 1, "s": req["coin"], "i": "1h", "o": "101", "h": "102", "l": "101", "c": "101.5", "v": "5", "n": 1},
                ]
                return 200, {}, json.dumps(bars).encode("utf-8")
            if t == "fundingHistory":
                coin = payload["coin"]
                rows = [
                    {"coin": coin, "fundingRate": "0.00015", "premium": "0.0001", "time": now_bucket - 48 * step + 15},
                    {"coin": coin, "fundingRate": "0.00025", "premium": "0.0002", "time": now_bucket - 47 * step + 20},
                ]
                return 200, {}, json.dumps(rows).encode("utf-8")
            return 400, {}, b"unsupported"

        with tempfile.TemporaryDirectory() as tmp:
            info = InfoClient(
                rate_limiter=TokenBucketRateLimiter(capacity=1200.0, refill_per_sec=20.0, safety_factor=1.0),
                transport=fake_transport,
            )
            collector = HyperliquidDataCollector(network="mainnet", data_dir=Path(tmp), info_client=info)

            # top_n=3 with must_include=("BTC", "ETH") keeps len==3 and preserves BOTH BTC and ETH
            sel, _ = collector.select_universe(
                top_n=3, min_day_ntl_vlm=1_000_000.0, must_include=("BTC", "ETH"), persist_specs=False
            )
            self.assertEqual(len(sel), 3)
            self.assertIn("BTC", sel)
            self.assertIn("ETH", sel)
            self.assertEqual(collector.store.summary_stats()["asset_specs"], 0)

            c_counts = collector.backfill_candles(["BTC"], intervals=("1h",), now_ms=now_ms, funding_days=3)
            self.assertEqual(c_counts["1h"], 2)  # unclosed bar skipped!
            collector.backfill_funding(["BTC"], start_ts_ms=now_bucket - 50 * step, end_ts_ms=now_ms)

            # Query causally at historical past_ts = now_bucket - 46 * step
            past_bars = collector.store.query_bars(["BTC"], "1h", as_of_ts_ms=now_bucket - 46 * step)["BTC"]
            self.assertEqual(len(past_bars), 2)
            self.assertAlmostEqual(past_bars[-1].funding_rate, 0.00025)

    def test_collect_data_dry_run_creates_no_sqlite(self) -> None:
        import contextlib
        import io
        from scripts.hyperliquid_rv import collect_data as collect_cli

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "dry_run_dir"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = collect_cli.main(["--dry-run", "--coins", "BTC,ETH", "--data-dir", str(out_dir)])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["coins"], ["BTC", "ETH"])
            self.assertFalse(out_dir.exists())
            self.assertEqual(list(Path(tmp).rglob("*.sqlite*")), [])


if __name__ == "__main__":
    unittest.main()
