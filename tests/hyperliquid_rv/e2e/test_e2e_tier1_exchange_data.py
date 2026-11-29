"""
Tier 1 Opaque-Box E2E Tests: Exchange Specs, Secrets, Portability & PIT Data (F-01, F-02, F-03).

Milestone: M1 (max dependency <= M1).
All `src.hyperliquid_rv` contracts are resolved dynamically via `harness.require_contract`
to comply with the E2E AST gate (`test_e2e_infra_smoke.py`).
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

BASE_TS_MS = 1_700_002_800_000
HOUR_MS = 3_600_000


class TestTier1F01RepoSecretsPortability(unittest.TestCase):
    """Tier 1 happy-path tests for F-01: Repo, Secret Isolation & Runtime Portability."""

    def test_f01_default_config_safe_testnet_mode(self) -> None:
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        validate_config = harness.require_contract("config", "validate_config", milestone="M1")

        with harness.isolated_workspace():
            cfg = load_config(cfg_path, repo_root=harness.REPO_ROOT)
            validate_config(cfg)
            self.assertFalse(cfg.live_trading_enabled)
            self.assertTrue(cfg.require_explicit_mainnet_authorization)
            self.assertEqual(cfg.mode, "testnet_shadow")
            self.assertTrue(cfg.networks["mainnet"].read_only)
            self.assertFalse(cfg.networks["testnet"].read_only)
            self.assertGreaterEqual(cfg.websocket.open_timeout_sec, 20.0)
            self.assertIsNone(cfg.websocket.compression)
            self.assertLess(cfg.websocket.ping_interval_sec, cfg.websocket.idle_timeout_sec)
            self.assertLess(cfg.websocket.idle_timeout_sec, 60.0)

    def test_f01_cross_platform_lock_no_top_level_fcntl_and_exclusivity(self) -> None:
        locks_path = harness.REPO_ROOT / "src" / "hyperliquid_rv" / "locks.py"
        tree = ast.parse(locks_path.read_text(encoding="utf-8"), filename=str(locks_path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "fcntl", "Top-level fcntl import breaks Windows portability")
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "fcntl", "Top-level fcntl import breaks Windows portability")

        CrossPlatformFileLock = harness.require_contract("src.hyperliquid_rv.locks", "CrossPlatformFileLock", milestone="M1")
        FileLockBusyError = harness.require_contract("src.hyperliquid_rv.locks", "FileLockBusyError", milestone="M1")

        with harness.isolated_workspace() as ws:
            lock_file = ws / "state" / "e2e_collector.lock"
            lock1 = CrossPlatformFileLock(lock_file, blocking=False)
            lock2 = CrossPlatformFileLock(lock_file, blocking=False)
            self.assertFalse(CrossPlatformFileLock.probe_locked(lock_file))
            lock1.acquire()
            try:
                self.assertTrue(lock1.is_locked())
                self.assertTrue(CrossPlatformFileLock.probe_locked(lock_file))
                with self.assertRaises(FileLockBusyError):
                    lock2.acquire()
            finally:
                lock1.release()
            self.assertFalse(lock1.is_locked())
            self.assertFalse(CrossPlatformFileLock.probe_locked(lock_file))
            lock2.acquire()
            try:
                self.assertTrue(lock2.is_locked())
            finally:
                lock2.release()

    def test_f01_secret_isolation_and_redacted_logging(self) -> None:
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        resolve_credentials = harness.require_contract("config", "resolve_credentials", milestone="M1")

        with harness.isolated_workspace():
            cfg = load_config(repo_root=harness.REPO_ROOT)
            t_key_name = "_".join(("HL", "TESTNET", "SECRET", "KEY"))
            m_key_name = "_".join(("HL", "SECRET", "KEY"))
            synthetic_env = {
                "HL_TESTNET_ACCOUNT_ADDRESS": "0x1111000000000000000000000000000000001000",
                t_key_name: "synthetic_testnet_hex_0xabcdef",
                "HL_ACCOUNT_ADDRESS": "0x2222000000000000000000000000000000002000",
                m_key_name: "synthetic_mainnet_hex_0x999999",
            }

            t_creds = resolve_credentials(cfg, network="testnet", env=synthetic_env)
            self.assertTrue(t_creds.has_secret)
            self.assertTrue(t_creds.is_configured)
            self.assertIn("***REDACTED***", repr(t_creds))
            self.assertIn("***REDACTED***", str(t_creds))
            self.assertNotIn("synthetic_testnet_hex_0xabcdef", repr(t_creds))
            self.assertNotIn("synthetic_testnet_hex_0xabcdef", str(t_creds))

            m_creds = resolve_credentials(cfg, network="mainnet", env=synthetic_env)
            self.assertEqual(m_creds.secret_key, "")
            self.assertFalse(m_creds.has_secret)

    def test_f01_isolated_workspace_data_path_leaves_polymarket_untouched(self) -> None:
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")

        pm_dir = harness.REPO_ROOT / "data" / "polymarket"
        pm_snapshot = sorted(p.name for p in pm_dir.iterdir()) if pm_dir.exists() else None

        with harness.isolated_workspace() as ws:
            cfg = load_config(repo_root=harness.REPO_ROOT)
            self.assertEqual(cfg.data_dir_path.resolve(), (ws / "data").resolve())
            self.assertNotIn("polymarket", str(cfg.data_dir_path).lower())
            store = PitStore(cfg.data_dir_path / "pit_isolated.sqlite")
            stats = store.summary_stats()
            self.assertEqual(stats["candles"], 0)
            self.assertTrue((ws / "data" / "pit_isolated.sqlite").is_file())

        if pm_snapshot is not None:
            self.assertEqual(sorted(p.name for p in pm_dir.iterdir()), pm_snapshot)

    def test_f01_permission_gate_and_canary_clean(self) -> None:
        from src.paa_os.permissions import PermissionGate

        paa_canary = harness.require_contract("config", "paa_canary_health_check", milestone="M1")
        self.assertTrue(paa_canary())

        m1_paths = [
            "config/hyperliquid_rv_config.json",
            "scripts/hyperliquid_rv/collect_data.py",
        ]
        src_dir = harness.REPO_ROOT / "src" / "hyperliquid_rv"
        for py_file in sorted(src_dir.rglob("*.py")):
            if "__pycache__" not in py_file.parts:
                m1_paths.append(py_file.relative_to(harness.REPO_ROOT).as_posix())

        diff_lines: list[str] = []
        for rel in m1_paths:
            for line in (harness.REPO_ROOT / rel).read_text(encoding="utf-8").splitlines():
                diff_lines.append("+" + line)

        ok, violations = PermissionGate().inspect_candidate_diff(m1_paths, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate violations in M1 files: {violations}")
        self.assertEqual(violations, [])

    def test_f01_package_exports_and_exchange_client_testnet_binding(self) -> None:
        pkg_load_config = harness.require_contract("src.hyperliquid_rv", "load_config", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        meta_payload, _ = harness.load_fixture("hl_meta_universe.json")
        reg = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_payload)

        with harness.isolated_workspace():
            cfg = pkg_load_config(repo_root=harness.REPO_ROOT)
            self.assertFalse(cfg.live_trading_enabled)
            ex = ExchangeClient(reg, testnet=True, live_trading_enabled=False)
            self.assertEqual(ex.base_url, "https://api.hyperliquid-testnet.xyz")
            self.assertTrue(ex.testnet)
            self.assertEqual(ex.source, "b")


class TestTier1F02ExchangeSpecsPrecision(unittest.TestCase):
    """Tier 1 happy-path tests for F-02: Hyperliquid Exchange Specs & Precision Engine."""

    def test_f02_parse_meta_universe_filters_delisted_and_flags_isolated(self) -> None:
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        with harness.MockHyperliquidServer() as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, asset_ctxs = info.meta_and_asset_ctxs()
            self.assertEqual(len(perp_meta["universe"]), len(asset_ctxs))

            reg = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            matic = reg.get_spec("MATIC")
            self.assertTrue(matic.is_delisted)
            xten = reg.get_spec("XTEN")
            self.assertTrue(xten.only_isolated)
            self.assertEqual(xten.margin_mode, "strictIsolated")

            eligible_cross = {s.coin for s in reg.eligible_perps(include_isolated=False)}
            self.assertEqual(eligible_cross, {"BTC", "ETH", "SOL", "XRP", "ARB", "THIN"})
            eligible_all = {s.coin for s in reg.eligible_perps(include_isolated=True)}
            self.assertIn("XTEN", eligible_all)
            self.assertNotIn("MATIC", eligible_all)

    def test_f02_sparse_spot_index_and_hip3_perp_dexs_asset_ids(self) -> None:
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        pair_spot_ctxs = harness.require_contract("exchange.specs", "pair_spot_ctxs", milestone="M1")

        with harness.MockHyperliquidServer() as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            spot_meta, spot_ctxs = info.spot_meta_and_asset_ctxs()
            perp_dexs = info.perp_dexs()
            xyz_meta, _ = info.meta_and_asset_ctxs(dex="xyz")

            self.assertIsNone(perp_dexs[0])
            paired = pair_spot_ctxs(spot_meta, spot_ctxs)
            self.assertEqual(paired["@12"]["markPx"], "100.0")
            self.assertEqual(paired["@5"]["markPx"], "20.0")

            reg = ExchangeSpecsRegistry.from_info_payloads(
                perp_meta=perp_meta,
                spot_meta=spot_meta,
                perp_dexs=perp_dexs,
                hip3_metas={"xyz": xyz_meta},
            )
            self.assertEqual(reg.get_spec("PURR/USDC").asset_id, 10000)
            self.assertEqual(reg.get_spec("@5").asset_id, 10005)
            self.assertEqual(reg.get_spec("@12").asset_id, 10012)
            self.assertEqual(reg.get_spec("xyz:XYZ100").asset_id, 110000)
            self.assertEqual(reg.get_spec("xyz:EUR").asset_id, 110003)
            self.assertAlmostEqual(reg.get_spec("xyz:XYZ100").funding_multiplier, 0.5)
            self.assertAlmostEqual(reg.get_spec("xyz:OURA").funding_multiplier, 0.005)

    def test_f02_quantize_price_sigfigs_decimals_and_trailing_zeros(self) -> None:
        quantize_price = harness.require_contract("exchange.specs", "quantize_price", milestone="M1")
        get_tick_size = harness.require_contract("exchange.specs", "get_tick_size", milestone="M1")

        self.assertEqual(quantize_price(63000.00, 5, is_spot=False), "63000")
        self.assertEqual(quantize_price(1.23456, 2, is_spot=False), "1.2346")
        self.assertEqual(quantize_price(0.0000123456, 0, is_spot=False), "0.000012")
        self.assertEqual(quantize_price(0.0000123456, 0, is_spot=True), "0.00001235")
        self.assertEqual(quantize_price(1.2300, 2, is_spot=False), "1.23")
        self.assertEqual(quantize_price(123456.78, 3, is_spot=False), "123457")
        self.assertGreater(get_tick_size(2000.0, 4, is_spot=False), 0.0)

    def test_f02_quantize_size_and_validate_order_min_notional(self) -> None:
        quantize_size = harness.require_contract("exchange.specs", "quantize_size", milestone="M1")
        validate_order = harness.require_contract("exchange.specs", "validate_order", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        self.assertEqual(quantize_size(0.29, 2), "0.29")
        self.assertEqual(quantize_size(12.9, 0), "12")
        self.assertEqual(quantize_size(1.500, 3), "1.5")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        reg = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        ok_eth, reason_eth, q_px, q_sz = validate_order(reg.get_spec("ETH"), 2000.0, 0.01)
        self.assertTrue(ok_eth)
        self.assertEqual(reason_eth, "OK")
        self.assertEqual(q_px, "2000")
        self.assertEqual(q_sz, "0.01")

        ok_small, reason_small, _, _ = validate_order(reg.get_spec("ETH"), 2000.0, 0.001)
        self.assertFalse(ok_small)
        self.assertEqual(reason_small, "BELOW_MIN_NOTIONAL")

        ok_delisted, reason_delisted, _, _ = validate_order(reg.get_spec("MATIC"), 1.0, 20.0)
        self.assertFalse(ok_delisted)
        self.assertEqual(reason_delisted, "ASSET_DELISTED")

    def test_f02_tier0_fees_and_margin_table_mmf(self) -> None:
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")

        with harness.MockHyperliquidServer() as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            fees_payload = info.user_fees("0x1111000000000000000000000000000000001000")

        fees = FeeSchedule.from_user_fees(fees_payload)
        self.assertAlmostEqual(fees.perp_maker_rate, 0.00015)
        self.assertAlmostEqual(fees.perp_taker_rate, 0.00045)
        self.assertAlmostEqual(fees.spot_maker_rate, 0.0004)
        self.assertAlmostEqual(fees.spot_taker_rate, 0.0007)
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=4, taker_legs=0), 6.0)
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=0, taker_legs=4), 18.0)
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=2, taker_legs=0, is_spot=True), 8.0)
        self.assertAlmostEqual(fees.round_trip_bps(maker_legs=0, taker_legs=2, is_spot=True), 14.0)

        reg = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta, user_fees=fees_payload)
        xten_tbl = reg.margin_table_for("XTEN")
        self.assertAlmostEqual(xten_tbl.mmf_for_notional(1_000.0), 1.0 / 6.0, places=6)
        self.assertAlmostEqual(
            xten_tbl.backstop_liquidation_margin(1_000.0),
            xten_tbl.maintenance_margin(1_000.0) * (2.0 / 3.0),
            places=6,
        )

        arb_tbl = reg.margin_table_for("ARB")
        self.assertEqual(arb_tbl.max_leverage_for_notional(100_000.0), 10)
        self.assertEqual(arb_tbl.max_leverage_for_notional(3_000_000.0), 5)

    def test_f02_rate_limiter_weight_estimation_and_exchange_wire_order(self) -> None:
        TokenBucketRateLimiter = harness.require_contract("exchange.client", "TokenBucketRateLimiter", milestone="M1")
        estimate_info_weight = harness.require_contract("exchange.client", "estimate_info_weight", milestone="M1")
        compute_extra_pagination_weight = harness.require_contract(
            "exchange.client", "compute_extra_pagination_weight", milestone="M1"
        )
        make_cloid = harness.require_contract("exchange.client", "make_cloid", milestone="M1")
        OrderWireRequest = harness.require_contract("exchange.client", "OrderWireRequest", milestone="M1")
        build_order_action = harness.require_contract("exchange.client", "build_order_action", milestone="M1")

        limiter = TokenBucketRateLimiter(capacity=1200.0, refill_per_sec=20.0, safety_factor=0.90)
        self.assertTrue(limiter.acquire(20, blocking=False))
        self.assertEqual(estimate_info_weight("l2Book"), 2)
        self.assertEqual(compute_extra_pagination_weight("fundingHistory", [{}] * 500), 25)

        cloid = make_cloid("tier1-seed")
        self.assertEqual(len(cloid), 34)
        self.assertTrue(cloid.startswith("0x"))

        wire = OrderWireRequest(1, True, "2000", "0.05", False, {"limit": {"tif": "Alo"}}, cloid)
        action = build_order_action([wire])
        self.assertEqual(list(action.keys()), ["type", "orders", "grouping"])
        self.assertEqual(list(action["orders"][0].keys()), ["a", "b", "p", "s", "r", "t", "c"])


class TestTier1F03MarketDataQualityPit(unittest.TestCase):
    """Tier 1 happy-path tests for F-03: Market Data Collector, Quality Monitor & PIT Store."""

    def test_f03_funding_history_paginates_past_500_row_cap(self) -> None:
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")

        with harness.MockHyperliquidServer() as srv:
            srv.inject_fault("funding_page_limit", limit=500)
            info = InfoClient(base_url=srv.base_url)
            rows = info.funding_history(
                "ETH",
                start_time_ms=BASE_TS_MS,
                end_time_ms=BASE_TS_MS + 540 * HOUR_MS,
                paginate=True,
            )
            self.assertEqual(len(rows), 540)
            times = [int(r["time"]) for r in rows]
            self.assertEqual(times, sorted(set(times)))
            funding_reqs = [r for r in srv.requests if r["body"].get("type") == "fundingHistory"]
            self.assertEqual(len(funding_reqs), 2)
            self.assertEqual(funding_reqs[1]["body"]["startTime"], times[499] + 1)

    def test_f03_ingest_candles_l2_and_ws_into_pit_bar_with_receipt_ordering(self) -> None:
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
        HyperliquidWsFeed = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")

        regimes = harness.load_fixture("hl_market_regimes.json")
        candles_eth = regimes["candles"]["ETH"]
        funding_eth = regimes["funding_history"]["ETH"]
        l2_eth = regimes["l2_books"]["normal"]["ETH"]

        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_ingest.sqlite")
            candle_rows = []
            for c in candles_eth:
                row = dict(c)
                row["receipt_ts_ms"] = int(c["T"]) + 25
                candle_rows.append(row)
            self.assertEqual(store.upsert_candles(candle_rows), 540)

            fund_rows = []
            for f in funding_eth:
                row = dict(f)
                row["receipt_ts_ms"] = int(f["time"]) + 25
                fund_rows.append(row)
            self.assertEqual(store.upsert_funding_history(fund_rows), 540)

            bids = l2_eth["levels"][0]
            asks = l2_eth["levels"][1]
            l2_ts = int(l2_eth["time"])
            store.upsert_l2_snapshots([
                {
                    "coin": "ETH",
                    "ts_ms": l2_ts,
                    "best_bid": float(bids[0]["px"]),
                    "best_ask": float(asks[0]["px"]),
                    "bid_depth_usd": sum(float(x["px"]) * float(x["sz"]) for x in bids[:5]),
                    "ask_depth_usd": sum(float(x["px"]) * float(x["sz"]) for x in asks[:5]),
                    "bids": bids,
                    "asks": asks,
                    "event_ts_ms": l2_ts,
                    "receipt_ts_ms": l2_ts + 25,
                }
            ])

            feed = HyperliquidWsFeed()
            ctx_msg = json.dumps({
                "channel": "activeAssetCtx",
                "data": {
                    "coin": "ETH",
                    "ctx": {
                        "funding": "0.0008000",
                        "openInterest": "45000.0",
                        "oraclePx": "2400.0",
                        "markPx": "2401.0",
                        "midPx": "2400.5",
                        "premium": "0.0004",
                        "dayNtlVlm": "50000000.0",
                    },
                },
            })
            env_ctx = feed.process_raw_message(ctx_msg, receipt_ts_ms=l2_ts + 25, receipt_mono_ns=1_000_000)
            ctx_ev = env_ctx.events[0]
            store.upsert_asset_ctx_snapshots([
                {
                    "coin": "ETH",
                    "ts_ms": l2_ts,
                    "mark_px": ctx_ev.mark_px,
                    "oracle_px": ctx_ev.oracle_px,
                    "mid_px": ctx_ev.mid_px,
                    "funding_rate": ctx_ev.funding_rate,
                    "premium": ctx_ev.premium,
                    "open_interest": ctx_ev.open_interest,
                    "day_ntl_vlm": ctx_ev.day_ntl_vlm,
                    "event_ts_ms": l2_ts,
                    "receipt_ts_ms": l2_ts + 25,
                }
            ])

            bars = store.query_bars(["ETH"], "1h", as_of_ts_ms=BASE_TS_MS + 540 * HOUR_MS + 100)["ETH"]
            self.assertEqual(len(bars), 540)
            self.assertIsInstance(bars[0], PitBar)
            self.assertTrue(all(b.event_ts_ms <= b.receipt_ts_ms for b in bars))
            self.assertAlmostEqual(bars[420].funding_rate, 0.0008, places=7)
            self.assertLess(bars[-1].best_bid, bars[-1].best_ask)
            self.assertGreater(bars[-1].bid_depth_usd, 0.0)
            self.assertGreater(bars[-1].ask_depth_usd, 0.0)

    def test_f03_data_quality_report_marks_synchronized_feed_and_pit_healthy(self) -> None:
        HyperliquidWsFeed = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")
        DataQualityMonitor = harness.require_contract("data.quality", "DataQualityMonitor", milestone="M1")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")

        feed = HyperliquidWsFeed()
        rx_ms = BASE_TS_MS + 3600_050
        rx_ns = 10_000_000_000
        feed.process_raw_message(
            json.dumps({
                "channel": "l2Book",
                "data": {
                    "coin": "ETH",
                    "time": rx_ms - 5,
                    "levels": [[{"px": "2000.0", "sz": "2.0", "n": 1}], [{"px": "2000.5", "sz": "2.0", "n": 1}]],
                },
            }),
            receipt_ts_ms=rx_ms,
            receipt_mono_ns=rx_ns,
        )
        feed.process_raw_message(
            json.dumps({
                "channel": "activeAssetCtx",
                "data": {
                    "coin": "ETH",
                    "ctx": {"funding": "0.0000125", "openInterest": "25000", "oraclePx": "2000.2", "markPx": "2000.25", "midPx": "2000.25", "premium": "0.0", "dayNtlVlm": "10000000"},
                },
            }),
            receipt_ts_ms=rx_ms,
            receipt_mono_ns=rx_ns,
        )

        mon = DataQualityMonitor(max_l2_staleness_ms=5000, max_ctx_staleness_ms=10000, max_allowed_skew_ms=5000)
        ws_rep = mon.check_ws_feed(feed, expected_coins=["ETH"], now_mono_ns=rx_ns + 500_000_000, require_l2=True, require_ctx=True)
        self.assertIsInstance(ws_rep, DataQualityReport)
        self.assertTrue(ws_rep.is_healthy)
        self.assertEqual(ws_rep.stale_coins, ())
        self.assertEqual(ws_rep.seq_gaps, ())
        self.assertEqual(ws_rep.crossed_books, ())

        regimes = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_healthy.sqlite")
            store.upsert_candles([{**c, "receipt_ts_ms": int(c["T"]) + 25} for c in regimes["candles"]["ETH"]])
            store.upsert_funding_history([{**f, "receipt_ts_ms": int(f["time"]) + 25} for f in regimes["funding_history"]["ETH"]])
            pit_rep = mon.check_pit_store(store, ["ETH"], interval="1h", as_of_ts_ms=BASE_TS_MS + 540 * HOUR_MS + 100)
            self.assertTrue(pit_rep.is_healthy)
            self.assertEqual(pit_rep.stale_coins, ())
            self.assertEqual(pit_rep.seq_gaps, ())

    def test_f03_pit_store_causal_query_excludes_future_bars_and_funding(self) -> None:
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        regimes = harness.load_fixture("hl_market_regimes.json")

        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_causal.sqlite")
            store.upsert_candles([{**c, "receipt_ts_ms": int(c["T"]) + 25} for c in regimes["candles"]["ETH"]])
            store.upsert_funding_history([{**f, "receipt_ts_ms": int(f["time"]) + 25} for f in regimes["funding_history"]["ETH"]])

            t_close_100 = BASE_TS_MS + 100 * HOUR_MS
            # At exact bar_close_ts_ms of bar 99 (prior to receipt_ts_ms = bar_close + 24ms), only 0..98 are visible
            bars_pre_rx = store.query_bars(["ETH"], "1h", as_of_ts_ms=t_close_100)["ETH"]
            self.assertEqual(len(bars_pre_rx), 99)

            t_mid = t_close_100 + 50
            bars = store.query_bars(["ETH"], "1h", as_of_ts_ms=t_mid)["ETH"]
            self.assertEqual(len(bars), 100)
            self.assertTrue(all(b.event_ts_ms <= t_mid and b.receipt_ts_ms <= t_mid for b in bars))
            self.assertEqual(bars[-1].ts_ms, BASE_TS_MS + 99 * HOUR_MS)

            panel = store.get_panel(["ETH"], "1h", as_of_ts_ms=t_mid, lookback_bars=10)["ETH"]
            self.assertEqual(len(panel), 10)
            self.assertEqual(panel[0].ts_ms, BASE_TS_MS + 90 * HOUR_MS)

    def test_f03_collector_backfill_against_mock_server_and_cli_dry_run_in_isolated_workspace(self) -> None:
        collect_cli = harness.require_cli("collect_data.py", milestone="M1")
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        HyperliquidDataCollector = harness.require_contract("data.collector", "HyperliquidDataCollector", milestone="M1")

        with harness.isolated_workspace() as ws:
            cli_res = harness.run_cli(
                collect_cli,
                ["--dry-run", "--coins", "BTC,ETH,SOL", "--intervals", "1h", "--data-dir", str(ws / "data")],
                cwd=ws,
            )
            self.assertEqual(cli_res.returncode, 0, msg=cli_res.stderr)
            dry_out = json.loads(cli_res.stdout)
            self.assertTrue(dry_out["dry_run"])
            self.assertEqual(dry_out["coins"], ["BTC", "ETH", "SOL"])
            self.assertEqual(dry_out["intervals"], ["1h"])

            cfg = load_config(repo_root=harness.REPO_ROOT)
            with harness.MockHyperliquidServer() as srv:
                srv.inject_fault("funding_page_limit", limit=500)
                collector = HyperliquidDataCollector(
                    cfg=cfg,
                    network="testnet",
                    data_dir=ws / "data",
                    info_client=InfoClient(base_url=srv.base_url),
                )
                candle_counts = collector.backfill_candles(
                    ["ETH", "SOL"],
                    intervals=("1h",),
                    now_ms=BASE_TS_MS + 540 * HOUR_MS,
                    funding_days=30,
                )
                self.assertEqual(candle_counts["1h"], 1080)

                funding_count = collector.backfill_funding(
                    ["ETH", "SOL"],
                    start_ts_ms=BASE_TS_MS,
                    end_ts_ms=BASE_TS_MS + 540 * HOUR_MS,
                )
                self.assertEqual(funding_count, 1080)

                snaps = collector.snapshot_live_contexts_and_books(["ETH", "SOL"])
                self.assertEqual(snaps["l2_snapshots"], 2)
                self.assertEqual(snaps["asset_ctx_snapshots"], 2)

                as_of_now = int(time.time_ns() // 1_000_000) + 10_000
                queried = collector.store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=as_of_now)
                self.assertEqual(len(queried["ETH"]), 540)
                self.assertEqual(len(queried["SOL"]), 540)

    def test_f03_ws_trade_dedup_and_all_channels_parsing(self) -> None:
        HyperliquidWsFeed = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")
        feed = HyperliquidWsFeed()
        rx_ms = BASE_TS_MS + 1000
        rx_ns = 5_000_000_000

        self.assertEqual(feed.process_raw_message('{"channel":"pong"}', rx_ms, rx_ns).channel, "pong")

        trade_payload = json.dumps({
            "channel": "trades",
            "data": [
                {"coin": "ETH", "side": "B", "px": "2000.0", "sz": "1.0", "time": rx_ms, "tid": 111111},
                {"coin": "ETH", "side": "A", "px": "2000.5", "sz": "0.5", "time": rx_ms + 1, "tid": 222222},
            ],
        })
        env1 = feed.process_raw_message(trade_payload, rx_ms + 2, rx_ns + 1_000_000)
        self.assertEqual(len(env1.events), 2)
        env_dup = feed.process_raw_message(trade_payload, rx_ms + 3, rx_ns + 2_000_000)
        self.assertEqual(len(env_dup.events), 0)

        mids_payload = json.dumps({"channel": "allMids", "data": {"mids": {"@5": "20.0", "#1": "1.0", "ETH": "2000.25"}}})
        mids_env = feed.process_raw_message(mids_payload, rx_ms + 4, rx_ns + 3_000_000)
        self.assertEqual(mids_env.events[0].mids, {"ETH": 2000.25})

        feed.process_raw_message(
            json.dumps({
                "channel": "bbo",
                "data": {"coin": "ETH", "time": rx_ms + 5, "bbo": [{"px": "2000.0", "sz": "2.0", "n": 1}, {"px": "2000.5", "sz": "2.0", "n": 1}]},
            }),
            rx_ms + 6,
            rx_ns + 4_000_000,
        )
        snap = feed.get_snapshot("ETH")
        self.assertIsNotNone(snap)
        self.assertAlmostEqual(snap.bbo.best_bid, 2000.0)
        self.assertAlmostEqual(snap.bbo.best_ask, 2000.5)


if __name__ == "__main__":
    unittest.main()
