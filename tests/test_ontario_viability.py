"""
Unit & Integration Tests for the Ontario (CA-ON) Full-Universe Viability Collector.

Written strictly with stdlib `unittest.TestCase` per `AGENTS.md` Rule 2 so suites
execute cleanly in `.venv\\Scripts\\python.exe` and stdlib-compatible runners.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import base64
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
    from cryptography.hazmat.primitives import serialization
except ImportError:
    Ed25519PrivateKey = None  # type: ignore[assignment,misc]
    Ed25519PublicKey = None  # type: ignore[assignment,misc]
    serialization = None  # type: ignore[assignment]

from src.paa_os.permissions import PermissionGate
from src.ontario_viability.models import (
    ArbSignalRecord,
    BookRollup5m,
    VenueHealthSnapshot,
)
from src.ontario_viability.telemetry_store import (
    OntarioTelemetryStore,
    SUPPORTED_ONTARIO_ENV_KEYS,
    ensure_ontario_env_template,
    generate_stx_ed25519_keypair,
    load_ontario_env,
    provision_ontario_secret_interactive,
    save_ontario_secrets,
)
import src.ontario_viability.ca_crypto_arb_engine as crypto_mod
from src.ontario_viability.ca_crypto_arb_engine import CanadianCryptoArbEngine
import src.ontario_viability.on_event_and_sports_engine as event_mod
from src.ontario_viability.on_event_and_sports_engine import OntarioEventAndSportsEngine
import scripts.ontario_viability_collector as collector_mod


class TestOntarioTelemetryStore(unittest.TestCase):
    """Tests SQLite WAL setup, 5s dedup + 5bps bypass, 5m rollups, 48h compaction & summary."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.db_path = self.tmp_path / "telemetry" / "ontario_test.sqlite3"
        self.store = OntarioTelemetryStore(db_path=self.db_path)

    def tearDown(self) -> None:
        close_fn = getattr(self.store, "close", None)
        if callable(close_fn):
            close_fn()
        self._tmpdir.cleanup()

    def _make_signal(
        self,
        ts_ms: int,
        strategy_code: str = "CRYPTO_DIRECT_CAD",
        symbol: str = "BTC/CAD",
        currency: str = "CAD",
        clip: float = 100.0,
        edge_0ms: float = 12.0,
        edge_50ms: float = 9.5,
        edge_150ms: float = 6.0,
        engine: str = "CA_CRYPTO",
        snapshot_json: str = '{"bids":[[95000,1.0]],"asks":[[94800,1.0]]}',
    ) -> ArbSignalRecord:
        return ArbSignalRecord(
            ts_ms=ts_ms,
            engine=engine,
            strategy_code=strategy_code,
            symbol_or_event=symbol,
            leg_summary=f"Buy NDAX {symbol} / Sell Kraken {symbol}",
            currency=currency,
            clip_notional=clip,
            gross_edge_bps=edge_0ms + 60.0,
            fee_bps=60.0,
            net_edge_bps_0ms=edge_0ms,
            net_edge_bps_50ms=edge_50ms,
            net_edge_bps_150ms=edge_150ms,
            net_profit_0ms=round(clip * edge_0ms / 10000.0, 6),
            net_profit_50ms=round(clip * edge_50ms / 10000.0, 6),
            net_profit_150ms=round(clip * edge_150ms / 10000.0, 6),
            executable_depth_notional=2500.0,
            venue_latencies_ms={"NDAX": 18.5, "KRAKEN_CA": 24.0},
            l2_snapshot_json=snapshot_json,
        )

    def test_wal_mode_and_tables_created(self) -> None:
        self.assertTrue(self.db_path.exists())
        conn = sqlite3.connect(str(self.db_path))
        try:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for expected in ("signals", "rollup_5m", "venue_health", "daemon_meta"):
                self.assertIn(expected, tables)
        finally:
            conn.close()

    def test_signal_deduplication_and_5bps_improvement_bypass(self) -> None:
        t0 = int(time.time() * 1000)
        sig1 = self._make_signal(ts_ms=t0, clip=100.0, edge_0ms=10.0)
        self.assertTrue(self.store.record_signal(sig1, cooldown_ms=5000))

        # Identical / slightly better (< 5.0 bps improvement) within 5s cooldown -> deduplicated
        sig_dup = self._make_signal(ts_ms=t0 + 1200, clip=100.0, edge_0ms=14.9)
        self.assertFalse(self.store.record_signal(sig_dup, cooldown_ms=5000))

        # >= 5.0 bps improvement over last recorded edge (10.0 -> 15.1 bps) bypasses cooldown
        sig_improved = self._make_signal(ts_ms=t0 + 2000, clip=100.0, edge_0ms=15.1)
        self.assertTrue(self.store.record_signal(sig_improved, cooldown_ms=5000))

        # Different clip size ($500 vs $100) has distinct dedup key -> recorded immediately
        sig_other_clip = self._make_signal(ts_ms=t0 + 2100, clip=500.0, edge_0ms=8.0)
        self.assertTrue(self.store.record_signal(sig_other_clip, cooldown_ms=5000))

        # After cooldown (> 5000ms after last recorded at t0 + 2000), lower edge records cleanly
        sig_after_cooldown = self._make_signal(ts_ms=t0 + 7500, clip=100.0, edge_0ms=6.0)
        self.assertTrue(self.store.record_signal(sig_after_cooldown, cooldown_ms=5000))

    def test_default_5m_dedup_cooldown_and_improvement_bypass(self) -> None:
        t0 = int(time.time() * 1000)
        sig_first = self._make_signal(ts_ms=t0, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=11.0)
        self.assertTrue(self.store.record_signal(sig_first))

        # Repeating unchanged ticks at +5s and +180s are deduplicated under 300_000ms (5m) default
        self.assertFalse(
            self.store.record_signal(self._make_signal(ts_ms=t0 + 5_000, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=11.2))
        )
        # Out-of-order async deferred tick (-137ms earlier ts_ms with lower edge) must NOT bypass cooldown or reset high-water mark
        self.assertFalse(
            self.store.record_signal(self._make_signal(ts_ms=t0 - 137, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=-2.3))
        )
        self.assertFalse(
            self.store.record_signal(self._make_signal(ts_ms=t0 + 180_000, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=15.8))
        )

        # >= 5.0 bps improvement records immediately even inside 5m window
        self.assertTrue(
            self.store.record_signal(self._make_signal(ts_ms=t0 + 185_000, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=16.5))
        )

        # After 5m (> 300_000ms after last recorded at t0 + 185_000), repeating edge records again
        self.assertTrue(
            self.store.record_signal(self._make_signal(ts_ms=t0 + 490_000, symbol="VIRTUAL/CAD", clip=100.0, edge_0ms=9.0))
        )

    def test_rollup_5m_upserts_and_meta(self) -> None:
        bucket = 1_760_000_100_000
        r1 = BookRollup5m(
            bucket_start_ms=bucket,
            venue="KRAKEN_CA",
            instrument_id="BTC/CAD",
            currency="CAD",
            sample_count=12,
            avg_spread_bps=8.4,
            min_spread_bps=4.2,
            avg_top_bid_notional=14500.0,
            avg_top_ask_notional=13200.0,
            maker_fee_bps=25.0,
            taker_fee_bps=40.0,
            last_update_ms=bucket + 30_000,
        )
        r2 = BookRollup5m(
            bucket_start_ms=bucket,
            venue="NDAX",
            instrument_id="BTCCAD",
            currency="CAD",
            sample_count=15,
            avg_spread_bps=11.0,
            min_spread_bps=6.5,
            avg_top_bid_notional=9800.0,
            avg_top_ask_notional=10400.0,
            maker_fee_bps=20.0,
            taker_fee_bps=20.0,
            last_update_ms=bucket + 35_000,
        )
        count = self.store.upsert_rollups([r1, r2])
        self.assertEqual(count, 2)

        # Upsert updated rollup on identical primary key (bucket_start_ms, venue, instrument_id)
        r1_updated = BookRollup5m(
            bucket_start_ms=bucket,
            venue="KRAKEN_CA",
            instrument_id="BTC/CAD",
            currency="CAD",
            sample_count=28,
            avg_spread_bps=7.5,
            min_spread_bps=3.1,
            avg_top_bid_notional=16000.0,
            avg_top_ask_notional=15100.0,
            maker_fee_bps=25.0,
            taker_fee_bps=40.0,
            last_update_ms=bucket + 90_000,
        )
        self.store.upsert_rollups([r1_updated])

        conn = sqlite3.connect(str(self.db_path))
        try:
            rows = conn.execute(
                "SELECT sample_count, min_spread_bps FROM rollup_5m WHERE venue='KRAKEN_CA' AND instrument_id='BTC/CAD'"
            ).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertGreaterEqual(int(rows[0][0]), 28)
            self.assertAlmostEqual(float(rows[0][1]), 3.1, places=4)
        finally:
            conn.close()

        self.store.set_meta("unit_test_key", "ontario_ok")
        self.assertEqual(self.store.get_meta("unit_test_key"), "ontario_ok")
        self.assertEqual(self.store.get_meta("missing_key", "fallback"), "fallback")

    def test_compact_old_snapshots_48h_and_viability_summary(self) -> None:
        now_ms = int(time.time() * 1000)
        old_ms = now_ms - int(50.0 * 3600 * 1000)
        recent_ms = now_ms - int(2.0 * 3600 * 1000)

        old_sig = self._make_signal(
            ts_ms=old_ms,
            symbol="ETH/CAD",
            clip=100.0,
            edge_0ms=14.0,
            edge_50ms=10.0,
            edge_150ms=5.0,
            snapshot_json='{"old_book": [[4200, 3.0]]}',
        )
        recent_sig = self._make_signal(
            ts_ms=recent_ms,
            symbol="SOL/CAD",
            clip=500.0,
            edge_0ms=22.0,
            edge_50ms=18.0,
            edge_150ms=12.0,
            snapshot_json='{"recent_book": [[210, 25.0]]}',
        )
        usd_sig = self._make_signal(
            ts_ms=recent_ms + 10_000,
            strategy_code="FX_KALSHI_CROSS",
            symbol="FED-RATE-DEC",
            currency="USD",
            clip=100.0,
            edge_0ms=30.0,
            edge_50ms=25.0,
            edge_150ms=20.0,
            engine="ON_EVENT",
        )
        self.assertTrue(self.store.record_signal(old_sig))
        self.assertTrue(self.store.record_signal(recent_sig))
        self.assertTrue(self.store.record_signal(usd_sig))

        self.store.upsert_venue_health(
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue="KRAKEN_CA",
                mode="WS_STREAMING",
                discovered_instruments=81,
                hydrated_orderbooks=81,
                ws_connected=True,
                authenticated=False,
                frames_received=420,
                signals_emitted=2,
                last_error="",
            )
        )
        self.store.upsert_venue_health(
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue="STX_ON",
                mode="AUTH_PENDING_STX_KEY",
                discovered_instruments=0,
                hydrated_orderbooks=0,
                ws_connected=False,
                authenticated=False,
                frames_received=0,
                signals_emitted=0,
                last_error="",
            )
        )

        compacted = self.store.compact_old_snapshots(max_age_hours=48.0)
        self.assertEqual(compacted, 1)

        conn = sqlite3.connect(str(self.db_path))
        try:
            old_row = conn.execute(
                "SELECT l2_snapshot_json, net_edge_bps_0ms, net_profit_50ms FROM signals WHERE symbol_or_event='ETH/CAD'"
            ).fetchone()
            self.assertEqual(old_row[0], "{}")
            self.assertAlmostEqual(float(old_row[1]), 14.0, places=4)
            self.assertAlmostEqual(float(old_row[2]), 0.10, places=4)

            recent_row = conn.execute(
                "SELECT l2_snapshot_json FROM signals WHERE symbol_or_event='SOL/CAD'"
            ).fetchone()
            self.assertIn("recent_book", recent_row[0])
        finally:
            conn.close()

        summary = self.store.get_viability_summary(hours=24.0)
        for req_key in ("venues", "totals", "profit_by_clip", "top_opportunities", "graduation_168h"):
            self.assertIn(req_key, summary)
        self.assertGreaterEqual(int(summary["totals"]["total_signals"]), 2)
        self.assertGreaterEqual(int(summary["totals"]["positive_50ms_signals"]), 2)
        self.assertGreaterEqual(len(summary["top_opportunities"]), 2)
        grad = summary["graduation_168h"]
        self.assertGreater(float(grad["elapsed_hours"]), 48.0)
        self.assertFalse(bool(grad["ready_for_capital_review"]))


class TestOntarioEnvAndProvisioning(unittest.TestCase):
    """Tests .env.ontario isolation, atomic secret provisioning, withdrawal rejection & STX Ed25519 keys."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.env_path = self.tmp_path / ".env.ontario"

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_provision_and_load_without_mutating_os_environ(self) -> None:
        env_before = dict(os.environ)
        secret_a = "stx_test_id_998877"
        secret_b = "https://localhost:5000/v1/api"

        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            out_path = provision_ontario_secret_interactive(
                "STX_API_KEY_ID",
                secret_value=secret_a,
                env_path=self.env_path,
            )
        self.assertEqual(out_path, self.env_path)
        self.assertNotIn(secret_a, buf.getvalue())

        with mock.patch("getpass.getpass", return_value=secret_b):
            provision_ontario_secret_interactive(
                "IBKR_GATEWAY_URL",
                secret_value=None,
                env_path=self.env_path,
            )

        parsed = load_ontario_env(self.env_path)
        self.assertEqual(parsed["STX_API_KEY_ID"], secret_a)
        self.assertEqual(parsed["IBKR_GATEWAY_URL"], secret_b)
        self.assertNotIn("STX_API_KEY_ID", os.environ)
        self.assertEqual(env_before, dict(os.environ))

        # Atomic overwrite of single key preserves sibling keys
        provision_ontario_secret_interactive(
            "STX_API_KEY_ID",
            secret_value="stx_rotated_id_112233",
            env_path=self.env_path,
        )
        parsed_after = load_ontario_env(self.env_path)
        self.assertEqual(parsed_after["STX_API_KEY_ID"], "stx_rotated_id_112233")
        self.assertEqual(parsed_after["IBKR_GATEWAY_URL"], secret_b)

    def test_rejects_withdraw_and_mnemonic_keys(self) -> None:
        for bad_key in ("KRAKEN_WITHDRAW_KEY", "WALLET_MNEMONIC_PHRASE", "NDAX_WITHDRAWAL_TOKEN"):
            with self.assertRaises(ValueError):
                provision_ontario_secret_interactive(
                    bad_key,
                    secret_value="forbidden_val",
                    env_path=self.env_path,
                )

        # Also reject if manually injected into .env.ontario
        self.env_path.write_text("STX_API_KEY_ID=ok\nBAD_WITHDRAW_SECRET=nope\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_ontario_env(self.env_path)

        self.env_path.write_text("USER_MNEMONIC=twelve words\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_ontario_env(self.env_path)

    def test_generate_stx_ed25519_keypair(self) -> None:
        keys_dir = self.tmp_path / "keys"
        priv_path, pub_b64 = generate_stx_ed25519_keypair(out_dir=keys_dir)
        self.assertTrue(Path(priv_path).exists())
        raw_pub = base64.b64decode(pub_b64)
        self.assertEqual(len(raw_pub), 32)

        if Ed25519PublicKey is not None and serialization is not None:
            pub_obj = Ed25519PublicKey.from_public_bytes(raw_pub)
            raw_text = Path(priv_path).read_bytes()
            if b"BEGIN PRIVATE KEY" in raw_text:
                priv_obj = serialization.load_pem_private_key(raw_text, password=None)
                sig = priv_obj.sign(b"GET /api/v1/markets")
                pub_obj.verify(sig, b"GET /api/v1/markets")

    def test_ensure_env_template_and_save_ontario_secrets_multiline_pem_and_blank_preserve(self) -> None:
        self.assertIn("STX_SECRET_KEY", SUPPORTED_ONTARIO_ENV_KEYS)

        # 1. Pre-create .env.ontario template and verify blank placeholders parse as {}
        tpl_path = ensure_ontario_env_template(self.env_path)
        self.assertEqual(tpl_path, self.env_path)
        self.assertTrue(self.env_path.is_file())
        tpl_text = self.env_path.read_text(encoding="utf-8")
        for expected_var in ("STX_API_KEY_ID=", "STX_SECRET_KEY=", "STX_APPS_DATA_TOKEN="):
            self.assertIn(expected_var, tpl_text)
        self.assertEqual(load_ontario_env(self.env_path), {})

        # 2. Save STX_API_KEY_ID + inline multiline PEM via save_ontario_secrets
        keys_dir = self.tmp_path / "seed_keys"
        priv_file, _ = generate_stx_ed25519_keypair(out_dir=keys_dir)
        pem_text = Path(priv_file).read_text(encoding="utf-8")

        save_ontario_secrets(
            {"STX_API_KEY_ID": "stx_live_key_001", "STX_SECRET_KEY": pem_text},
            env_path=self.env_path,
        )
        loaded_1 = load_ontario_env(self.env_path)
        self.assertEqual(loaded_1["STX_API_KEY_ID"], "stx_live_key_001")
        self.assertIn("BEGIN PRIVATE KEY", loaded_1["STX_SECRET_KEY"])
        self.assertIn("STX_ED25519_KEY_FILE", loaded_1)
        self.assertTrue(Path(loaded_1["STX_ED25519_KEY_FILE"]).is_file())

        # 3. Blank update preserves existing non-empty keys without overwriting
        save_ontario_secrets(
            {"STX_API_KEY_ID": "", "STX_SECRET_KEY": "   "},
            env_path=self.env_path,
        )
        loaded_2 = load_ontario_env(self.env_path)
        self.assertEqual(loaded_2["STX_API_KEY_ID"], "stx_live_key_001")
        self.assertIn("BEGIN PRIVATE KEY", loaded_2["STX_SECRET_KEY"])

        # 4. Rejects WITHDRAW / MNEMONIC in save_ontario_secrets
        with self.assertRaises(ValueError):
            save_ontario_secrets({"STX_WITHDRAW_SECRET": "nope"}, env_path=self.env_path)
        with self.assertRaises(ValueError):
            save_ontario_secrets({"WALLET_MNEMONIC": "words"}, env_path=self.env_path)

        # 5. CLI --provision-secret stdin fallback when getpass fails on Windows
        fallback_secret = "stx_stdin_fallback_7788"
        with (
            mock.patch("getpass.getpass", side_effect=OSError("WinError 6 invalid console handle")),
            mock.patch("sys.stdin", io.StringIO(fallback_secret + "\n")),
            mock.patch("sys.stdout", io.StringIO()) as out_buf,
            mock.patch("sys.stderr", io.StringIO()),
        ):
            rc = collector_mod.main(
                ["--provision-secret", "STX_API_KEY_ID", "--env-path", str(self.env_path)]
            )
            self.assertEqual(rc, 0)
            self.assertNotIn(fallback_secret, out_buf.getvalue())
        self.assertEqual(load_ontario_env(self.env_path)["STX_API_KEY_ID"], fallback_secret)


class TestCanadianCryptoArbEngineMath(unittest.TestCase):
    """Tests CanadianCryptoArbEngine synthetic L2 VWAP, 3-leg FX, triangular & latency decay math."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "crypto_math.sqlite3"
        self.store = OntarioTelemetryStore(db_path=self.db_path)
        self.engine = CanadianCryptoArbEngine(store=self.store, env_cfg={})

    def tearDown(self) -> None:
        close_fn = getattr(self.store, "close", None)
        if callable(close_fn):
            close_fn()
        self._tmpdir.cleanup()

    def test_direct_cad_vwap_multi_level_depth_and_fees(self) -> None:
        """Verifies multi-level L2 VWAP walking + exact NDAX (20 bps) & Kraken (40 bps) taker fee math."""
        # NDAX SOL/CAD asks: 1.0 SOL @ $200.00 ($200), 10.0 SOL @ $201.00 ($2,010)
        # Kraken SOL/CAD bids: 1.0 SOL @ $203.00 ($203), 10.0 SOL @ $202.40 ($2,024)
        ndax_asks = [(200.00, 1.0), (201.00, 10.0)]
        kraken_bids = [(203.00, 1.0), (202.40, 10.0)]

        # Reference exact VWAP math for $500 CAD clip:
        # Buy $500 CAD on NDAX: $200 buys 1.0 SOL @ 200.00; remaining $300 buys 300/201 = 1.49253731 SOL -> 2.49253731 SOL total (VWAP ask = 200.60)
        # Sell 2.49253731 SOL on Kraken: 1.0 SOL @ 203.00 = $203.00; 1.49253731 SOL @ 202.40 = $302.089552 -> $505.089552 gross proceeds
        # NDAX taker fee (20 bps on $500 notional or qty) + Kraken taker fee (40 bps on $505.09 proceeds):
        # Gross edge = +101.79 bps; total fees ~ 60.20 bps -> Net 0ms edge ~ +41.5 bps (> 0), whereas $100 clip gets +150 bps gross - 60.3 bps = +89.7 bps!
        def vwap_buy_notional(asks: list[tuple[float, float]], cad_notional: float) -> float:
            rem = cad_notional
            qty = 0.0
            for px, sz in asks:
                lvl_notional = px * sz
                take = min(rem, lvl_notional)
                qty += take / px
                rem -= take
                if rem <= 1e-9:
                    break
            self.assertLessEqual(rem, 1e-6)
            return qty

        def vwap_sell_qty(bids: list[tuple[float, float]], qty_to_sell: float) -> float:
            rem = qty_to_sell
            proceeds = 0.0
            for px, sz in bids:
                take = min(rem, sz)
                proceeds += take * px
                rem -= take
                if rem <= 1e-9:
                    break
            self.assertLessEqual(rem, 1e-6)
            return proceeds

        q_100 = vwap_buy_notional(ndax_asks, 100.0)
        p_100 = vwap_sell_qty(kraken_bids, q_100)
        net_100 = p_100 * (1.0 - 0.0040) - 100.0 * (1.0 + 0.0020)

        q_500 = vwap_buy_notional(ndax_asks, 500.0)
        p_500 = vwap_sell_qty(kraken_bids, q_500)
        net_500 = p_500 * (1.0 - 0.0040) - 500.0 * (1.0 + 0.0020)

        self.assertGreater(net_100 / 100.0, net_500 / 500.0)
        self.assertAlmostEqual(net_100, 0.8940, places=2)
        self.assertGreater(net_500, 2.00)

        # Exercise CanadianCryptoArbEngine's direct orderbook/VWAP evaluator end-to-end
        now_ms = int(time.time() * 1000)
        self.engine.set_orderbook("NDAX", "SOL/CAD", [(199.5, 5.0)], ndax_asks, ts_ms=now_ms)
        self.engine.set_orderbook("KRAKEN_CA", "SOL/CAD", kraken_bids, [(203.5, 5.0)], ts_ms=now_ms)

        direct_100 = [s for s in self.engine.evaluate_direct_cad("SOL", 100.0, ts_ms=now_ms) if s.net_edge_bps_0ms > 0]
        direct_500 = [s for s in self.engine.evaluate_direct_cad("SOL", 500.0, ts_ms=now_ms) if s.net_edge_bps_0ms > 0]
        self.assertEqual(len(direct_100), 1)
        self.assertEqual(len(direct_500), 1)
        self.assertEqual(direct_100[0].strategy_code, "CRYPTO_DIRECT_CAD")
        self.assertGreater(direct_100[0].net_edge_bps_0ms, direct_500[0].net_edge_bps_0ms)
        self.assertAlmostEqual(direct_100[0].net_profit_0ms, net_100, places=2)
        self.assertAlmostEqual(direct_500[0].net_profit_0ms, net_500, places=2)

        all_sigs = self.engine.evaluate_all()
        self.assertGreaterEqual(len(all_sigs), 2)
        summary = self.engine.get_live_state_summary()
        self.assertIsInstance(summary, dict)
        self.assertIn("KRAKEN_CA", summary["venues"])
        self.assertIn("NDAX", summary["venues"])

    def test_synthetic_3_book_fx_vwap_and_triangular_latency_decay(self) -> None:
        """Verifies 3-leg NDAX ALT/CAD <-> Kraken ALT/USD x USD/CAD clips ($100/$500/$2000) & latency decay."""
        ndax_sui_asks = [(2.70, 200.0), (2.73, 1000.0)]
        krk_sui_usd_bids = [(2.02, 200.0), (2.00, 1000.0)]
        krk_usd_cad_bids = [(1.385, 500.0), (1.382, 5000.0)]

        now_ms = int(time.time() * 1000)
        self.engine.set_orderbook("NDAX", "SUI/CAD", [(2.68, 200.0)], ndax_sui_asks, ts_ms=now_ms)
        self.engine.set_orderbook("KRAKEN_CA", "SUI/USD", krk_sui_usd_bids, [(2.04, 200.0)], ts_ms=now_ms)
        self.engine.set_orderbook("KRAKEN_CA", "USD/CAD", krk_usd_cad_bids, [(1.387, 500.0)], ts_ms=now_ms)

        synth_edges_by_clip: dict[float, float] = {}
        for clip_cad in (100.0, 500.0, 2000.0):
            sigs = [s for s in self.engine.evaluate_synthetic_fx_cad("SUI", clip_cad, ts_ms=now_ms) if s.net_edge_bps_0ms > 0]
            self.assertGreaterEqual(len(sigs), 1)
            best = max(sigs, key=lambda x: x.net_edge_bps_0ms)
            self.assertEqual(best.strategy_code, "CRYPTO_SYNTH_FX_CAD")
            self.assertEqual(best.currency, "CAD")
            self.assertGreater(best.fee_bps, 70.0)
            synth_edges_by_clip[clip_cad] = best.net_edge_bps_0ms

        self.assertGreater(synth_edges_by_clip[100.0], 250.0)
        self.assertGreater(synth_edges_by_clip[100.0], synth_edges_by_clip[2000.0])
        self.assertGreater(synth_edges_by_clip[2000.0], 100.0)

        # Intra-Kraken triangular CAD -> SOL -> USD -> CAD loop + latency decay (0ms >= 50ms >= 150ms)
        t0 = now_ms + 1000
        self.engine.set_orderbook("KRAKEN_CA", "SOL/CAD", [(199.0, 10.0)], [(199.8, 10.0)], ts_ms=t0)
        self.engine.set_orderbook("KRAKEN_CA", "SOL/USD", [(148.2, 10.0)], [(148.8, 10.0)], ts_ms=t0)
        self.engine.set_orderbook("KRAKEN_CA", "USD/CAD", [(1.385, 2000.0)], [(1.387, 2000.0)], ts_ms=t0)
        # Second tick 200ms later with slight spread/quote drift to populate velocity ring buffer
        self.engine.set_orderbook("KRAKEN_CA", "SOL/CAD", [(199.1, 10.0)], [(200.0, 10.0)], ts_ms=t0 + 200)
        self.engine.set_orderbook("KRAKEN_CA", "SOL/USD", [(148.0, 10.0)], [(148.7, 10.0)], ts_ms=t0 + 200)

        tri_sigs = [s for s in self.engine.evaluate_triangular_cad("SOL", 500.0, ts_ms=t0 + 200) if s.net_edge_bps_0ms > 0]
        self.assertGreaterEqual(len(tri_sigs), 1)
        tri_best = max(tri_sigs, key=lambda x: x.net_edge_bps_0ms)
        self.assertEqual(tri_best.strategy_code, "CRYPTO_TRIANGULAR_CAD")
        self.assertGreater(tri_best.net_edge_bps_0ms, 120.0)
        self.assertGreaterEqual(tri_best.net_edge_bps_0ms, tri_best.net_edge_bps_50ms)
        self.assertGreaterEqual(tri_best.net_edge_bps_50ms, tri_best.net_edge_bps_150ms)


class TestOntarioEventAndSportsEngineMath(unittest.TestCase):
    """Tests STX 2% net-winnings complete-set/dominance, Kalshi parabolic fee & ForecastEx+Kalshi cross box."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "event_math.sqlite3"
        self.store = OntarioTelemetryStore(db_path=self.db_path)
        self.engine = OntarioEventAndSportsEngine(store=self.store, env_cfg={})

    def tearDown(self) -> None:
        close_fn = getattr(self.store, "close", None)
        if callable(close_fn):
            close_fn()
        self._tmpdir.cleanup()

    def test_stx_june2026_schedule_equalized_complete_set_and_middle_dominance(self) -> None:
        """
        Verifies June 22, 2026 STX Ontario schedule (`0%` Maker, parabolic upfront Rookie Taker
        `ceil(0.10 * p * (1 - p) * 100) / 100`, `0%` win commission) as well as legacy `2%` compatibility.
        """
        now_ms = int(time.time() * 1000)
        self.engine.ingest_stx_market(
            {
                "id": "STX-NHL-TOR-MTL-ML",
                "event_id": "NHL_TOR_MTL",
                "title": "Toronto vs Montreal Moneyline",
                "status": "OPEN",
                "yes_asks": [[0.44, 4000.0]],
                "no_asks": [[0.48, 4000.0]],
                "yes_bids": [[0.43, 4000.0]],
                "no_bids": [[0.47, 4000.0]],
            },
            ts_ms=now_ms,
        )
        self.engine.ingest_stx_market(
            {
                "id": "STX-NFL-BUF-MIA-O445",
                "event_id": "NFL_BUF_MIA",
                "title": "Game Total Over 44.5",
                "rules": "total",
                "side": "over",
                "line": 44.5,
                "status": "OPEN",
                "yes_asks": [[0.43, 4000.0]],
                "no_asks": [[0.59, 4000.0]],
            },
            ts_ms=now_ms,
        )
        self.engine.ingest_stx_market(
            {
                "id": "STX-NFL-BUF-MIA-U455",
                "event_id": "NFL_BUF_MIA",
                "title": "Game Total Under 45.5",
                "rules": "total",
                "side": "under",
                "line": 45.5,
                "status": "OPEN",
                "yes_asks": [[0.46, 4000.0]],
                "no_asks": [[0.56, 4000.0]],
            },
            ts_ms=now_ms,
        )

        sigs = self.engine.evaluate_all_signals(ts_ms=now_ms, record_to_store=True)
        cs_500 = [s for s in sigs if s.strategy_code == "STX_COMPLETE_SET" and s.clip_notional == 500.0]
        dom_500 = [s for s in sigs if s.strategy_code == "STX_DOMINANCE" and s.clip_notional == 500.0]
        self.assertGreaterEqual(len(cs_500), 1)
        self.assertGreaterEqual(len(dom_500), 1)

        # Analytical verification of June 2026 STX Taker (`0%` win commission, `$0.03` per leg at 0.44/0.48):
        self.assertEqual(event_mod.stx_parabolic_taker_fee(0.44, is_maker=True), 0.0)
        self.assertAlmostEqual(event_mod.stx_parabolic_taker_fee(0.44), 0.03, places=4)
        self.assertAlmostEqual(event_mod.stx_parabolic_taker_fee(0.48), 0.03, places=4)
        q_expected = 500.0 / (0.44 + 0.48)
        expected_profit_500 = q_expected * (1.0 - (0.44 + 0.48) - (0.03 + 0.03))
        self.assertAlmostEqual(cs_500[0].net_profit_0ms, expected_profit_500, places=2)
        self.assertGreater(dom_500[0].net_edge_bps_0ms, 400.0)
        snap_meta = json.loads(dom_500[0].l2_snapshot_json)
        self.assertGreater(float(snap_meta.get("middle_payout_cad", 0.0)), 1000.0)
        # Verify explicit legacy 2% compatibility still works
        self.assertAlmostEqual(event_mod.stx_net_win_payout(0.46, commission_rate=0.02), 1.0 - 0.02 * 0.54, places=6)

    def test_stx_live_schema_offers_cursor_grouping_specifier_and_ws_delta_preservation(self) -> None:
        """Verifies live STX `offers`, `cursor` pagination, `grouping_id` safety, `specifier`, and WS deltas."""
        now_ms = int(time.time() * 1000)

        # 1. `offers` (descending REST order) + `over_under` + `spread` + `position`/`participants`
        ou_book = self.engine.ingest_stx_market(
            {
                "market_id": "stx-ou-2195",
                "event_id": "ev-phi-orl",
                "title": "NBA PHI @ ORL OU 219.5",
                "rules": "over_under",
                "specifier": "219.5",
                "group_title": "Over 219.5",
                "grouping_id": "ev-phi-orl:total:full",
                "status": "open",
                "bids": [{"quantity": "192.00", "price": "0.5200"}],
                "offers": [
                    {"quantity": "312.00", "price": "0.6800"},
                    {"quantity": "294.00", "price": "0.6600"},
                ],
            },
            ts_ms=now_ms,
        )
        self.assertIsNotNone(ou_book)
        assert ou_book is not None
        self.assertEqual(ou_book.market_kind, "TOTAL_OVER")
        self.assertAlmostEqual(ou_book.line_value or 0.0, 219.5)
        self.assertEqual(ou_book.mutually_exclusive_group, "")  # :total:full must NOT be treated as mutually exclusive
        self.assertAlmostEqual(ou_book.yes_asks[0].price, 0.66)
        self.assertAlmostEqual(ou_book.yes_bids[0].price, 0.52)

        sp_orl = self.engine.ingest_stx_market(
            {
                "market_id": "stx-sp-orl-m25",
                "event_id": "ev-phi-orl",
                "title": "NBA PHI @ ORL -2.5",
                "rules": "spread",
                "specifier": "-2.5",
                "position": "Orlando Magic -2.5",
                "group_title": "Magic -2.5",
                "grouping_id": "ev-phi-orl:spread:full",
                "participants": [
                    {"name": "Philadelphia 76ers", "role": "away", "abbreviation": "PHI"},
                    {"name": "Orlando Magic", "role": "home", "abbreviation": "ORL"},
                ],
                "status": "open",
                "bids": [{"quantity": "200", "price": "0.40"}],
                "offers": [{"quantity": "200", "price": "0.49"}],
            },
            ts_ms=now_ms,
        )
        self.assertIsNotNone(sp_orl)
        assert sp_orl is not None
        self.assertEqual(sp_orl.market_kind, "SPREAD")
        self.assertAlmostEqual(sp_orl.line_value or 0.0, -2.5)
        self.assertEqual(sp_orl.team_key, "orlandomagic")
        self.assertEqual(sp_orl.opponent_key, "philadelphia76ers")
        self.assertEqual(sp_orl.mutually_exclusive_group, "")

        # 2. Partial futures group (2 of 3) & incomplete 3-way soccer must NOT emit STX_COMPLETE_SET
        for idx in range(2):
            self.engine.ingest_stx_market(
                {
                    "market_id": f"sb-{idx}",
                    "event_id": "ev-sb",
                    "title": f"NFL Super Bowl Team {idx}",
                    "rules": "superbowl_champion",
                    "grouping_id": "ev-sb:superbowl_champion:full:SUPERBOWL",
                    "status": "open",
                    "offers": [{"quantity": "500", "price": "0.20"}],
                    "bids": [{"quantity": "500", "price": "0.18"}],
                },
                ts_ms=now_ms,
            )
        self.engine.ingest_stx_market(
            {
                "market_id": "sb-2-unhydrated",
                "event_id": "ev-sb",
                "title": "NFL Super Bowl Team 2",
                "rules": "superbowl_champion",
                "grouping_id": "ev-sb:superbowl_champion:full:SUPERBOWL",
                "status": "open",
                "offers": [],
                "bids": [],
            },
            ts_ms=now_ms,
        )
        for idx, r_name in enumerate(("home_winner_regulation_3way", "away_winner_regulation_3way")):
            self.engine.ingest_stx_market(
                {
                    "market_id": f"soc-{idx}",
                    "event_id": "ev-soc",
                    "title": "Soccer Match",
                    "rules": r_name,
                    "grouping_id": "ev-soc:moneyline_3way:full",
                    "status": "open",
                    "offers": [{"quantity": "500", "price": "0.35"}],
                    "bids": [{"quantity": "500", "price": "0.33"}],
                },
                ts_ms=now_ms,
            )

        # Complete 2-way moneyline group via `grouping_id` + `offers`
        for idx, r_name in enumerate(("home_winner", "away_winner")):
            self.engine.ingest_stx_market(
                {
                    "market_id": f"ml2-{idx}",
                    "event_id": "ev-ml2",
                    "title": "NBA Game Winner",
                    "rules": r_name,
                    "grouping_id": "ev-ml2:moneyline:full",
                    "status": "open",
                    "offers": [{"quantity": "2000", "price": "0.45"}],
                    "bids": [{"quantity": "2000", "price": "0.43"}],
                },
                ts_ms=now_ms,
            )

        # Apply WS delta update with `offers` & confirm metadata survives!
        self.engine._apply_stx_ws_frame(
            json.dumps(
                [
                    "1",
                    "9",
                    "market:ml2-0",
                    "order_book_update",
                    {"offers": [[44, 2500]], "bids": [[42, 2500]]},
                ]
            )
        )
        ml0 = self.engine.stx_books["ml2-0"]
        self.assertEqual(ml0.mutually_exclusive_group, "STX_GRP::ev-ml2:moneyline:full")
        self.assertEqual(ml0.market_kind, "MONEYLINE")
        self.assertAlmostEqual(ml0.yes_asks[0].price, 0.44)

        sigs = self.engine.evaluate_all_signals(ts_ms=now_ms, record_to_store=False)
        cs_events = {s.symbol_or_event for s in sigs if s.strategy_code == "STX_COMPLETE_SET"}
        self.assertIn("STX_GRP::ev-ml2:moneyline:full", cs_events)
        self.assertNotIn("STX_GRP::ev-sb:superbowl_champion:full:SUPERBOWL", cs_events)
        self.assertNotIn("STX_GRP::ev-soc:moneyline_3way:full", cs_events)

        # 3. Cursor pagination & skipping 404 /orderbook when `bids`/`offers` are embedded
        async def _check_cursor_and_no_orderbook() -> None:
            env_file = Path(self._tmpdir.name) / ".env.ontario"
            save_ontario_secrets({"STX_API_KEY_ID": "stx_tok_cursor"}, env_path=env_file)
            eng = OntarioEventAndSportsEngine(store=self.store, env_cfg={}, env_path=env_file)
            calls: list[str] = []

            async def _mock_paginated(session: object, url: str, **kwargs: object) -> tuple[int, object, float]:
                _ = (session, kwargs)
                calls.append(url)
                if "cursor=page2" in url:
                    return (
                        200,
                        {
                            "cursor": None,
                            "markets": [
                                {
                                    "market_id": "p2-away",
                                    "event_id": "ev-pg",
                                    "title": "P2 Game",
                                    "rules": "away_winner",
                                    "grouping_id": "ev-pg:moneyline:full",
                                    "status": "open",
                                    "bids": [{"price": "0.42", "quantity": "1500"}],
                                    "offers": [{"price": "0.45", "quantity": "1500"}],
                                }
                            ],
                        },
                        10.0,
                    )
                return (
                    200,
                    {
                        "cursor": "page2",
                        "markets": [
                            {
                                "market_id": "p1-home",
                                "event_id": "ev-pg",
                                "title": "P1 Game",
                                "rules": "home_winner",
                                "grouping_id": "ev-pg:moneyline:full",
                                "status": "open",
                                "bids": [{"price": "0.42", "quantity": "1500"}],
                                "offers": [{"price": "0.45", "quantity": "1500"}],
                            }
                        ],
                    },
                    10.0,
                )

            with (
                mock.patch.object(eng, "_http_get_json", side_effect=_mock_paginated),
                mock.patch.object(event_mod, "_aiohttp", None),
                mock.patch.object(event_mod, "_websockets", None),
            ):
                res = await eng.reload_and_verify_stx_auth()
            self.assertTrue(res["authenticated"])
            self.assertEqual(len(eng.stx_books), 2)
            self.assertFalse(any("/orderbook" in c for c in calls))
            self.assertTrue(any("cursor=page2" in c for c in calls))
            self.assertTrue(all(not t.startswith("orderbook:") for t in eng._stx_pending_topics))

        asyncio.run(_check_cursor_and_no_orderbook())

    def test_kalshi_parabolic_fee_and_intra_venue_d1_strike_dominance(self) -> None:
        """Verifies Kalshi ceil(0.07 * P * (1 - P) * 100) / 100 fee curve & KALSHI_INTRA_D1 engine emission."""
        self.assertAlmostEqual(event_mod.kalshi_taker_fee(0.50), 0.02, places=4)
        self.assertAlmostEqual(event_mod.kalshi_taker_fee(0.25), 0.02, places=4)
        self.assertAlmostEqual(event_mod.kalshi_taker_fee(0.10), 0.01, places=4)
        self.assertAlmostEqual(event_mod.kalshi_taker_fee(0.05), 0.01, places=4)

        now_ms = int(time.time() * 1000)
        # Monotonic strike ladder on same event: BTC > 90k YES @ $0.44 + BTC > 95k NO @ $0.50
        self.engine.ingest_kalshi_market(
            {
                "ticker": "KXBTC-26DEC-T90000",
                "event_ticker": "KXBTC-26DEC",
                "series_ticker": "KXBTC",
                "title": "Bitcoin above $90,000",
                "strike_type": "greater",
                "floor_strike": 90000.0,
                "yes_asks": [[0.44, 5000.0]],
                "no_asks": [[0.58, 5000.0]],
                "yes_bids": [[0.43, 5000.0]],
                "no_bids": [[0.56, 5000.0]],
            },
            ts_ms=now_ms,
        )
        self.engine.ingest_kalshi_market(
            {
                "ticker": "KXBTC-26DEC-T95000",
                "event_ticker": "KXBTC-26DEC",
                "series_ticker": "KXBTC",
                "title": "Bitcoin above $95,000",
                "strike_type": "greater",
                "floor_strike": 95000.0,
                "yes_asks": [[0.52, 5000.0]],
                "no_asks": [[0.50, 5000.0]],
                "yes_bids": [[0.50, 5000.0]],
                "no_bids": [[0.48, 5000.0]],
            },
            ts_ms=now_ms,
        )

        sigs = self.engine.evaluate_all_signals(ts_ms=now_ms, record_to_store=True)
        d1_sigs = [s for s in sigs if s.strategy_code == "KALSHI_INTRA_D1" and s.clip_notional == 100.0]
        self.assertEqual(len(d1_sigs), 1)
        # Principal = 0.44 + 0.50 = $0.94/share; Kalshi fees = $0.02 + $0.02 = $0.04/share -> $0.98 total cost vs $1.00 par!
        self.assertGreater(d1_sigs[0].net_edge_bps_0ms, 200.0)
        self.assertGreater(d1_sigs[0].net_profit_0ms, 2.0)

    def test_forecastex_kalshi_cross_box_with_coupon_boost(self) -> None:
        """Verifies ForecastEx ($0.005/side fee cap + 3.38% APY coupon) <-> Kalshi FX_KALSHI_CROSS engine emission."""
        now_ms = int(time.time() * 1000)
        exp_iso = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime((now_ms / 1000.0) + 60.0 * 86400.0))
        cross_key = "CPI_YOY::2026-12::GT_3.0"

        self.engine.ingest_forecastex_market(
            {
                "market_id": "CPI_20261215_3.0",
                "product_id": "CPI",
                "period_token": "202612",
                "strike": 3.0,
                "title": "US CPI YoY above 3.0%",
                "expiration_date": exp_iso,
                "canonical_cross_key": cross_key,
                "yes_asks": [[0.45, 5000.0]],
                "no_asks": [[0.57, 5000.0]],
                "yes_bids": [[0.44, 5000.0]],
                "no_bids": [[0.55, 5000.0]],
                "live_executable_quote": True,
                "quote_ts_ms": now_ms,
            },
            ts_ms=now_ms,
        )
        self.engine.ingest_kalshi_market(
            {
                "ticker": "KXCPI-26DEC-T3.0",
                "event_ticker": "KXCPI-26DEC",
                "series_ticker": "KXCPI",
                "title": "US CPI YoY > 3.0%",
                "strike_type": "greater",
                "floor_strike": 3.0,
                "expiration_time": exp_iso,
                "canonical_cross_key": cross_key,
                "yes_asks": [[0.51, 5000.0]],
                "no_asks": [[0.51, 5000.0]],
                "yes_bids": [[0.49, 5000.0]],
                "no_bids": [[0.49, 5000.0]],
            },
            ts_ms=now_ms,
        )

        sigs = self.engine.evaluate_all_signals(ts_ms=now_ms, record_to_store=True)
        cross_100 = [
            s
            for s in sigs
            if s.strategy_code == "FX_KALSHI_CROSS" and s.clip_notional == 100.0 and "Buy FX YES" in s.leg_summary
        ]
        self.assertEqual(len(cross_100), 1)
        meta = json.loads(cross_100[0].l2_snapshot_json)
        self.assertGreater(float(meta.get("fx_coupon_usd", 0.0)), 0.20)
        # Without coupon: 0.45 + 0.005 + 0.51 + 0.02 = 0.985 (+152 bps); with 60d 3.38% APY coupon -> > +175 bps!
        self.assertGreater(cross_100[0].net_edge_bps_0ms, 175.0)

    def test_stx_multi_format_keys_and_reload_verify(self) -> None:
        """Verifies 32B/64B/48B PKCS8/PEM/file/single-token STX credential parsing & reload_and_verify_stx_auth()."""
        if Ed25519PrivateKey is None or Ed25519PublicKey is None or serialization is None:
            return

        priv = Ed25519PrivateKey.from_private_bytes(b"\x22" * 32)
        pub = priv.public_key()
        seed32 = priv.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pub32 = pub.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        der48 = priv.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pem_str = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")

        pkcs8_b64 = base64.b64encode(der48).decode("ascii")
        self.assertTrue(pkcs8_b64.startswith("MC4CAQAw"))

        pem_path = Path(self._tmpdir.name) / "stx_unit.pem"
        pem_path.write_text(pem_str, encoding="utf-8")

        ed25519_variants = [
            {"STX_API_KEY_ID": "kid_hex32", "STX_SECRET_KEY": seed32.hex()},
            {"STX_API_KEY_ID": "kid_b64_32", "STX_SECRET_KEY": base64.urlsafe_b64encode(seed32).decode("ascii").rstrip("=")},
            {"STX_API_KEY_ID": "kid_hex64", "STX_SECRET_KEY": (seed32 + pub32).hex()},
            {"STX_API_KEY_ID": "kid_b64_64", "STX_SECRET_KEY": base64.b64encode(seed32 + pub32).decode("ascii")},
            {"STX_API_KEY_ID": "kid_pkcs8", "STX_SECRET_KEY": pkcs8_b64},
            {"STX_API_KEY_ID": "kid_pem_inline", "STX_SECRET_KEY": pem_str},
            {"STX_API_KEY_ID": "kid_pem_escaped", "STX_SECRET_KEY": pem_str.strip().replace("\n", "\\n")},
            {"STX_API_KEY_ID": "kid_file", "STX_SECRET_KEY": str(pem_path)},
        ]
        stamp = 1_762_900_000_000
        for cfg in ed25519_variants:
            hdrs, auth_mode = event_mod.build_stx_get_headers("/api/v1/markets", cfg, ts_ms=stamp)
            self.assertEqual(auth_mode, "ED25519_SIGNED")
            sig_bytes = base64.b64decode(hdrs["X-STX-ACCESS-SIGNATURE"])
            pub.verify(sig_bytes, f"{stamp}GET/api/v1/markets".encode("utf-8"))

        # Explicit regression test (#22): Ed25519 seed starting/ending with ASCII whitespace bytes (0x20, 0x0a)
        seed_ws = b" " + (b"\x11" * 30) + b"\n"
        self.assertEqual(len(seed_ws), 32)
        priv_ws = Ed25519PrivateKey.from_private_bytes(seed_ws)
        pub_ws = priv_ws.public_key()
        pub_ws_raw = pub_ws.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        der_ws = priv_ws.private_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        raw_seed_file = Path(self._tmpdir.name) / "stx_ws_seed.bin"
        raw_seed_file.write_bytes(seed_ws)
        raw_der_file = Path(self._tmpdir.name) / "stx_ws_pkcs8.der"
        raw_der_file.write_bytes(der_ws)

        ws_variants = [
            {"STX_API_KEY_ID": "kid_ws_hex32", "STX_SECRET_KEY": seed_ws.hex()},
            {"STX_API_KEY_ID": "kid_ws_b64_32", "STX_SECRET_KEY": base64.b64encode(seed_ws).decode("ascii")},
            {"STX_API_KEY_ID": "kid_ws_pkcs8", "STX_SECRET_KEY": base64.b64encode(der_ws).decode("ascii")},
            {"STX_API_KEY_ID": "kid_ws_hex64", "STX_SECRET_KEY": (seed_ws + pub_ws_raw).hex()},
            {"STX_API_KEY_ID": "kid_ws_b64_64", "STX_SECRET_KEY": base64.b64encode(seed_ws + pub_ws_raw).decode("ascii")},
            {"STX_API_KEY_ID": "kid_ws_raw_file", "STX_SECRET_KEY": str(raw_seed_file)},
            {"STX_API_KEY_ID": "kid_ws_der_file", "STX_SECRET_KEY": str(raw_der_file)},
        ]
        for ws_cfg in ws_variants:
            ws_hdrs, ws_mode = event_mod.build_stx_get_headers("/api/v1/markets", ws_cfg, ts_ms=stamp)
            self.assertEqual(ws_mode, "ED25519_SIGNED", f"Failed whitespace-boundary seed variant: {ws_cfg}")
            ws_sig = base64.b64decode(ws_hdrs["X-STX-ACCESS-SIGNATURE"])
            pub_ws.verify(ws_sig, f"{stamp}GET/api/v1/markets".encode("utf-8"))

        # Single-token mode without second secret field
        tok_hdrs, tok_mode = event_mod.build_stx_get_headers(
            "/api/v1/markets", {"STX_API_KEY_ID": "stx_single_token_abc"}
        )
        self.assertEqual(tok_mode, "API_KEY_HEADER")
        self.assertEqual(tok_hdrs["Authorization"], "Bearer stx_single_token_abc")

        # Exercise reload_and_verify_stx_auth() on 200 OK and 401 Unauthorized
        async def _check_reload() -> None:
            env_file = Path(self._tmpdir.name) / ".env.ontario"
            save_ontario_secrets({"STX_API_KEY_ID": "stx_single_token_abc"}, env_path=env_file)
            eng = OntarioEventAndSportsEngine(store=self.store, env_cfg={}, env_path=env_file)

            async def _mock_ok(session: object, url: str, **kwargs: object) -> tuple[int, object, float]:
                _ = (session, kwargs)
                if "orderbook" in url:
                    return (200, {"yes_asks": [[0.48, 250.0]], "no_asks": [[0.54, 250.0]]}, 11.0)
                return (
                    200,
                    {"markets": [{"id": "STX-TOR-BOS", "title": "Leafs vs Bruins", "status": "OPEN"}]},
                    14.0,
                )

            with (
                mock.patch.object(eng, "_http_get_json", side_effect=_mock_ok),
                mock.patch.object(event_mod, "_websockets", None),
            ):
                res_ok = await eng.reload_and_verify_stx_auth()
            self.assertTrue(res_ok["ok"])
            self.assertTrue(res_ok["authenticated"])
            self.assertGreaterEqual(res_ok["discovered_instruments"], 1)

            async def _mock_401(session: object, url: str, **kwargs: object) -> tuple[int, object, float]:
                _ = (session, url, kwargs)
                return (401, {"error": "invalid_token"}, 9.0)

            with (
                mock.patch.object(eng, "_http_get_json", side_effect=_mock_401),
                mock.patch.object(event_mod, "_websockets", None),
            ):
                res_401 = await eng.reload_and_verify_stx_auth()
            self.assertFalse(res_401["ok"])
            self.assertFalse(res_401["authenticated"])
            self.assertIn("401", res_401["mode"])

        asyncio.run(_check_reload())


class TestCollectorHttpAndPermissionGate(unittest.TestCase):
    """Tests embedded loopback HTTP server (`/`, `/api/status`, STX setup) and PermissionGate compliance."""

    def test_collector_http_server_endpoints(self) -> None:
        async def _exercise_http() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                db_path = tmp_dir / "http_test.sqlite3"
                env_path = tmp_dir / ".env.ontario"
                ensure_ontario_env_template(env_path)
                store = OntarioTelemetryStore(db_path=db_path)
                crypto_eng = CanadianCryptoArbEngine(store=store, env_cfg={})
                event_eng = OntarioEventAndSportsEngine(store=store, env_cfg={}, env_path=env_path)
                srv = collector_mod.CollectorHttpServer(
                    host="127.0.0.1",
                    port=0,
                    store=store,
                    crypto_engine=crypto_eng,
                    event_engine=event_eng,
                    db_path=db_path,
                    env_path=env_path,
                    started_ts_ms=int(time.time() * 1000) - 5000,
                )
                await srv.start()
                try:
                    self.assertGreater(srv.port, 0)
                    base_url = f"http://127.0.0.1:{srv.port}"

                    def _get(path: str) -> tuple[int, str]:
                        with urllib.request.urlopen(base_url + path, timeout=3.0) as r:
                            return r.status, r.read().decode("utf-8")

                    st_code, api_body = await asyncio.to_thread(_get, "/api/status?hours=24")
                    self.assertEqual(st_code, 200)
                    parsed = json.loads(api_body)
                    self.assertTrue(parsed["ok"])
                    self.assertIn("venues", parsed)
                    self.assertIn("profit_by_clip", parsed)
                    self.assertIn("graduation_168h", parsed)
                    self.assertIn("live_engines", parsed)

                    h_code, html_body = await asyncio.to_thread(_get, "/")
                    self.assertEqual(h_code, 200)
                    self.assertIn("Connect STX Ontario API Key", html_body)
                    self.assertIn("/api/configure-stx", html_body)
                    self.assertIn("/api/generate-stx-keypair", html_body)
                    self.assertIn("STX_API_KEY_ID", html_body)
                    self.assertIn("168h", html_body)
                finally:
                    await srv.close()
                    close_fn = getattr(store, "close", None)
                    if callable(close_fn):
                        close_fn()

        asyncio.run(_exercise_http())

    def test_collector_http_configure_stx_keypair_and_loopback_csrf_guard(self) -> None:
        async def _exercise_stx_setup() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                db_path = tmp_dir / "stx_http.sqlite3"
                env_path = tmp_dir / ".env.ontario"
                ensure_ontario_env_template(env_path)
                store = OntarioTelemetryStore(db_path=db_path)
                crypto_eng = CanadianCryptoArbEngine(store=store, env_cfg={})
                event_eng = OntarioEventAndSportsEngine(store=store, env_cfg={}, env_path=env_path)

                async def _fake_reload_verify() -> dict[str, object]:
                    event_eng._hot_reload_env_if_present()
                    has_id = bool(event_eng.env_cfg.get("STX_API_KEY_ID"))
                    return {
                        "ok": has_id,
                        "mode": "LIVE_ED25519" if has_id else "KEYPAIR_READY_AWAITING_KEY_ID",
                        "authenticated": has_id,
                        "discovered_instruments": 18 if has_id else 0,
                        "hydrated_orderbooks": 18 if has_id else 0,
                        "http_status": 200 if has_id else 0,
                        "message": "Verified STX Ontario read-only feed." if has_id else "Awaiting key id.",
                    }

                event_eng.reload_and_verify_stx_auth = _fake_reload_verify  # type: ignore[method-assign]

                srv = collector_mod.CollectorHttpServer(
                    host="127.0.0.1",
                    port=0,
                    store=store,
                    crypto_engine=crypto_eng,
                    event_engine=event_eng,
                    db_path=db_path,
                    env_path=env_path,
                    started_ts_ms=int(time.time() * 1000) - 2000,
                )
                await srv.start()
                try:
                    base_url = f"http://127.0.0.1:{srv.port}"

                    def _post_json(
                        path: str,
                        payload: dict[str, object],
                        extra_headers: dict[str, str] | None = None,
                    ) -> tuple[int, str]:
                        raw = json.dumps(payload).encode("utf-8")
                        hdrs = {
                            "Content-Type": "application/json",
                            "Origin": base_url,
                        }
                        if extra_headers:
                            hdrs.update(extra_headers)
                        req = urllib.request.Request(base_url + path, data=raw, headers=hdrs, method="POST")
                        try:
                            with urllib.request.urlopen(req, timeout=4.0) as resp:
                                return resp.status, resp.read().decode("utf-8")
                        except urllib.error.HTTPError as he:
                            return he.code, he.read().decode("utf-8")

                    # 1. Generate local Ed25519 keypair via browser endpoint
                    kp_code, kp_body = await asyncio.to_thread(_post_json, "/api/generate-stx-keypair", {})
                    self.assertEqual(kp_code, 200)
                    kp_json = json.loads(kp_body)
                    self.assertTrue(kp_json["ok"])
                    self.assertEqual(len(base64.b64decode(kp_json["public_key_base64"])), 32)
                    self.assertIn("STX_ED25519_KEY_FILE", kp_json["configured_env_keys"])

                    # 2. Configure STX API Key + Secret via /api/configure-stx (never echoes secret)
                    secret_seed = "ab" * 32
                    cfg_code, cfg_body = await asyncio.to_thread(
                        _post_json,
                        "/api/configure-stx",
                        {"stx_api_key_id": "stx_browser_id_42", "stx_secret_key": secret_seed},
                    )
                    self.assertEqual(cfg_code, 200)
                    self.assertNotIn(secret_seed, cfg_body)
                    self.assertNotIn("stx_browser_id_42", cfg_body)
                    cfg_json = json.loads(cfg_body)
                    self.assertTrue(cfg_json["ok"])
                    self.assertTrue(cfg_json["authenticated"])
                    self.assertEqual(cfg_json["mode"], "LIVE_ED25519")
                    self.assertIn("STX_API_KEY_ID", cfg_json["configured_env_keys"])
                    self.assertIn("STX_SECRET_KEY", cfg_json["configured_env_keys"])
                    self.assertIn("STX_ED25519_KEY_FILE", cfg_json["configured_env_keys"])

                    # 3. Reject spoofed Host / Origin headers (DNS-rebinding & cross-origin CSRF defense)
                    bad_host_code, _ = await asyncio.to_thread(
                        _post_json,
                        "/api/configure-stx",
                        {"stx_api_key_id": "x"},
                        {"Host": f"evil.attacker.example:{srv.port}"},
                    )
                    self.assertEqual(bad_host_code, 403)

                    bad_rebind_code, _ = await asyncio.to_thread(
                        _post_json,
                        "/api/configure-stx",
                        {"stx_api_key_id": "x"},
                        {"Host": f"127.0.0.1.evil.com:{srv.port}"},
                    )
                    self.assertEqual(bad_rebind_code, 403)

                    bad_origin_code, _ = await asyncio.to_thread(
                        _post_json,
                        "/api/configure-stx",
                        {"stx_api_key_id": "x"},
                        {"Origin": "http://evil.attacker.example"},
                    )
                    self.assertEqual(bad_origin_code, 403)

                    null_origin_code, _ = await asyncio.to_thread(
                        _post_json,
                        "/api/generate-stx-keypair",
                        {},
                        {"Origin": "null"},
                    )
                    self.assertEqual(null_origin_code, 403)

                    # 4. Reject forbidden WITHDRAW key in POST body
                    withdraw_code, _ = await asyncio.to_thread(
                        _post_json,
                        "/api/configure-stx",
                        {"STX_WITHDRAW_TOKEN": "forbidden"},
                    )
                    self.assertEqual(withdraw_code, 400)
                finally:
                    await srv.close()
                    close_fn = getattr(store, "close", None)
                    if callable(close_fn):
                        close_fn()

        asyncio.run(_exercise_stx_setup())

    def test_permission_gate_inspect_candidate_diff_passes(self) -> None:
        """Audits all Ontario viability modules, collector CLI, and tests against PermissionGate."""
        gate = PermissionGate()
        ontario_files = [
            "src/ontario_viability/__init__.py",
            "src/ontario_viability/models.py",
            "src/ontario_viability/telemetry_store.py",
            "src/ontario_viability/ca_crypto_arb_engine.py",
            "src/ontario_viability/on_event_and_sports_engine.py",
            "scripts/ontario_viability_collector.py",
            "tests/test_ontario_viability.py",
        ]
        # Also include any tracked/untracked git changes if git is available
        try:
            proc = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    if len(line) > 3:
                        raw_p = line[3:].strip().strip('"')
                        if " -> " in raw_p:
                            raw_p = raw_p.split(" -> ", 1)[1].strip()
                        if raw_p and raw_p not in ontario_files:
                            ontario_files.append(raw_p)
        except Exception:
            pass

        diff_chunks: list[str] = []
        checked_paths: list[str] = []
        for rel in ontario_files:
            full = REPO_ROOT / rel
            if not full.exists() or full.is_dir():
                continue
            checked_paths.append(rel)
            if full.suffix.lower() in (".py", ".txt", ".md", ".json", ".toml", ".cfg", ".ini", "") or rel == ".gitignore":
                try:
                    txt = full.read_text(encoding="utf-8")
                except Exception:
                    continue
                diff_chunks.append(f"--- /dev/null\n+++ b/{rel}")
                for ln in txt.splitlines():
                    diff_chunks.append(f"+{ln}")

        self.assertIn("scripts/ontario_viability_collector.py", checked_paths)
        self.assertIn("tests/test_ontario_viability.py", checked_paths)

        ok, violations = gate.inspect_candidate_diff(checked_paths, "\n".join(diff_chunks))
        self.assertTrue(ok, f"PermissionGate failed with violations: {violations}")
        self.assertEqual(violations, [])

        # Confirm gate actively blocks forbidden patterns dynamically without embedding literal strings
        dyn_pat = gate.forbidden_patterns[0]
        ok_bad, bad_v = gate.inspect_candidate_diff(
            ["scripts/ontario_viability_collector.py"],
            f"+++ b/scripts/ontario_viability_collector.py\n+x = '{dyn_pat}'\n",
        )
        self.assertFalse(ok_bad)
        self.assertTrue(any("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN" in v for v in bad_v))


if __name__ == "__main__":
    unittest.main()
