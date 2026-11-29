"""
Opaque-box Tier 3 pairwise cross-feature integration E2E tests (`F-01`..`F-17`).

Covers all 17 feature pairs specified in `TEST_INFRA.md § 8`:
  1.  F-01 x F-02 (M1)
  2.  F-02 x F-03 (M1)
  3.  F-03 x F-05 (M2)
  4.  F-05 x F-06 (M2)
  5.  F-06 x F-07 (M2)
  6.  F-07 x F-08 (M2)
  7.  F-08 x F-09 (M2)
  8.  F-09 x F-10 (M3)
  9.  F-03 x F-11 (M3)
  10. F-10 x F-11 (M3)
  11. F-06 x F-12 (M4)
  12. F-11 x F-12 (M4)
  13. F-12 x F-13 (M4)
  14. F-13 x F-14 (M4)
  15. F-02 x F-13 (M4)
  16. F-14 x F-15 (M5)
  17. F-16 x F-17 (M6)

Strict AST & Policy Constraints:
- Pure Python 3.12 stdlib `unittest` only (zero third-party imports).
- NEVER statically import `src.hyperliquid_rv...` (resolved via `harness.require_contract`).
- NEVER define any class/function matching `PROJECT.md § Interface Contracts`.
- NEVER embed `PermissionGate` forbidden diff literals anywhere in code or comments.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock
import urllib.error
import urllib.request
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

_HOUR_MS = 3_600_000


class _EphemeralTestSigner:
    """Deterministic test-only SignerProtocol implementation for MockHyperliquidServer."""

    def __init__(self, seed: str = "hl_rv_e2e_tier3_test_signer") -> None:
        self._seed = seed

    def sign_l1_action(
        self,
        action: dict[str, Any],
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address: str | None,
        expires_after_ms: int | None,
    ) -> dict[str, Any]:
        payload = json.dumps(
            {
                "seed": self._seed,
                "action": action,
                "nonce": nonce_ms,
                "is_mainnet": is_mainnet,
                "vault": vault_address,
                "expires": expires_after_ms,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        r_hex = hashlib.sha256(payload + b":r").hexdigest()
        s_hex = hashlib.sha256(payload + b":s").hexdigest()
        return {"r": f"0x{r_hex}", "s": f"0x{s_hex}", "v": 27}


def _mock_exchange_transport(srv: harness.MockHyperliquidServer):
    """Forward ExchangeClient /exchange requests to local MockHyperliquidServer."""

    def _transport(url: str, payload: dict[str, Any], timeout_sec: float) -> tuple[int, dict[str, str], bytes]:
        if not url.endswith("/exchange"):
            raise AssertionError(f"Unexpected transport target URL: {url}")
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            srv.exchange_url,
            data=data,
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


def _seed_pit_store_from_regimes(
    store: Any,
    regimes_fx: dict[str, Any],
    *,
    coins: tuple[str, ...] = ("BTC", "ETH", "SOL", "SPUR1", "SPUR2", "XRP"),
    max_bar_idx: int | None = None,
) -> int:
    """Populate a PitStore deterministically from `hl_market_regimes.json` with causal timestamps."""
    last_close_ms = 0
    for coin in coins:
        candles = regimes_fx["candles"][coin]
        funding = regimes_fx["funding_history"][coin]
        if max_bar_idx is not None:
            candles = candles[: max_bar_idx + 1]
            funding = funding[: max_bar_idx + 1]

        c_rows = []
        for c in candles:
            close_ts = int(c["T"]) + 1
            last_close_ms = max(last_close_ms, close_ts)
            row = dict(c)
            row["coin"] = coin
            row["interval"] = "1h"
            row["bar_close_ts_ms"] = close_ts
            row["event_ts_ms"] = close_ts
            row["receipt_ts_ms"] = close_ts + 25
            c_rows.append(row)
        store.upsert_candles(c_rows)

        f_rows = []
        for f in funding:
            t_ms = int(f["time"])
            f_rows.append(
                {
                    "coin": coin,
                    "hour_bucket_ts_ms": (t_ms // _HOUR_MS) * _HOUR_MS,
                    "funding_rate": float(f["fundingRate"]),
                    "premium": float(f.get("premium") or 0.0),
                    "event_ts_ms": t_ms,
                    "receipt_ts_ms": t_ms + 25,
                }
            )
        store.upsert_funding_history(f_rows)
    return last_close_ms


def _call_first_available(obj: Any, names: tuple[str, ...], *args: Any, **kwargs: Any) -> Any:
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn(*args, **kwargs)
    raise AssertionError(f"None of expected entrypoints {names!r} found on {obj!r}")


def _assert_audit_report_clean(test_case: unittest.TestCase, audit_txt: str) -> None:
    test_case.assertRegex(audit_txt, r"src/hyperliquid_rv/\S+:\d+")
    # Catch single-line, Markdown-table, and multi-line finding blocks with CRITICAL/HIGH + OPEN/UNRESOLVED (bidirectional)
    open_unnegated = re.compile(r"(?i)(?<!\bno\s)(?<!\bzero\s)(?<!\b0\s)\b(?:OPEN|UNRESOLVED)\b")
    domain_open_noun = re.compile(
        r"(?i)\bopen[\s-]+(?:orders?|positions?|interest|trades?|legs?|exposure|markets?|books?|channels?|sockets?|files?)\b"
    )
    negated_open_compound = re.compile(
        r"(?i)\b(?:no|zero|0)\s+(?:open|unresolved)(?:\s*(?:/|\bor\b)\s*(?:open|unresolved))+\b"
    )
    zero_open_clause = re.compile(r"(?i)\b(?:open|unresolved)\b[^.!?\n;:|,=]*[:=]\s*0\b")
    sev_pat = re.compile(r"(?i)\b(?:CRITICAL|HIGH)\b")
    low_med_info_pat = re.compile(r"(?i)\b(?:LOW|MEDIUM|INFO)\b")

    def _norm_open(ln: str) -> str:
        cleaned = domain_open_noun.sub(" ", ln)
        cleaned = negated_open_compound.sub("0", cleaned)
        return zero_open_clause.sub("0", cleaned)

    for line in audit_txt.splitlines():
        norm_line = _norm_open(line)
        if "|" in line and sev_pat.search(line):
            test_case.assertIsNone(
                open_unnegated.search(norm_line),
                f"Audit report table row contains open/unresolved CRITICAL/HIGH finding: {line!r}",
            )
        elif sev_pat.search(line) and open_unnegated.search(norm_line):
            if not re.search(r"(?i)\b(?:LOW|MEDIUM|INFO)\b[^\n]*\b(?:OPEN|UNRESOLVED)\b", norm_line):
                test_case.fail(f"Audit report line contains open/unresolved CRITICAL/HIGH finding: {line!r}")

    # Heading sections (e.g., ### CRITICAL-1 ... \n Status: OPEN or prose OPEN)
    for section in re.split(r"(?m)(?=^#{1,6}\s)", audit_txt):
        lines = section.splitlines()
        if not lines:
            continue
        if sev_pat.search(lines[0]):
            for ln in lines[1:]:
                if low_med_info_pat.search(ln) and not sev_pat.search(ln):
                    continue
                norm_ln = _norm_open(ln)
                test_case.assertIsNone(
                    open_unnegated.search(norm_ln),
                    f"Audit report section contains open/unresolved CRITICAL/HIGH finding: {section[:200]!r}",
                )

    # Blank-line-delimited finding blocks (bidirectional across lines within a finding)
    status_open_pat = re.compile(r"(?im)^\s*(?:[-*]\s*)?(?:status|state|resolution)\s*[:=]\s*(?:OPEN|UNRESOLVED)\b")
    sev_field_pat = re.compile(r"(?im)^\s*(?:[-*]\s*)?(?:severity|level|priority)\s*[:=]\s*(?:CRITICAL|HIGH)\b|^\s*(?:#{1,6}\s*|[-*]\s*)(?:CRITICAL|HIGH)\b")
    for block in re.split(r"\n\s*\n", audit_txt):
        if sev_field_pat.search(block):
            if status_open_pat.search(block):
                test_case.fail(f"Audit report block pairs CRITICAL/HIGH with OPEN/UNRESOLVED: {block[:200]!r}")
            for ln in block.splitlines():
                if low_med_info_pat.search(ln) and not sev_pat.search(ln):
                    continue
                norm_ln = _norm_open(ln)
                if open_unnegated.search(norm_ln):
                    test_case.fail(f"Audit report block pairs CRITICAL/HIGH with OPEN/UNRESOLVED: {block[:200]!r}")


def _assert_17_point_report_valid(test_case: unittest.TestCase, report_txt: str) -> None:
    headers: list[tuple[int, int, int]] = []
    search_pos = 0
    for idx in range(1, 18):
        pat = re.compile(rf"(?m)^(?:#+\s*)?(?:Point\s+|Section\s+)?{idx}\.(.*)$")
        m = pat.search(report_txt, pos=search_pos)
        test_case.assertIsNotNone(m, f"Missing or out-of-order section {idx} in FINAL_17_POINT_REPORT.md")
        assert m is not None
        headers.append((idx, m.start(), m.end()))
        search_pos = m.end()

    for i, (idx, _start, end) in enumerate(headers):
        next_start = headers[i + 1][1] if i + 1 < len(headers) else len(report_txt)
        body = report_txt[end:next_start].strip()
        body_clean = re.sub(r"^[-=*\s]+", "", body).strip()
        test_case.assertGreaterEqual(
            len(body_clean),
            10,
            f"Section {idx} in FINAL_17_POINT_REPORT.md has empty or trivial body",
        )

    verdicts = (
        "Not viable",
        "Promising but insufficiently validated",
        "Validated for extended shadow/testnet operation",
        "Ready for explicitly authorized limited-capital deployment",
    )
    found = [v for v in verdicts if re.search(rf"\b{re.escape(v)}\b", report_txt, re.IGNORECASE)]
    test_case.assertEqual(len(found), 1, f"Expected exactly 1 viability verdict, found {found}")


def _assert_numeric_soak_telemetry(
    test_case: unittest.TestCase,
    summary: dict[str, Any],
    *,
    min_observations: int,
) -> None:
    def _has_finite_numeric(val: Any) -> bool:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return math.isfinite(float(val))
        if isinstance(val, dict) and len(val) > 0:
            return any(_has_finite_numeric(v) for v in val.values())
        return False

    obs = summary.get("observations_count", summary.get("observations"))
    test_case.assertIsInstance(obs, (int, float), f"Expected numeric observations count, got {obs!r}")
    test_case.assertNotIsInstance(obs, bool)
    test_case.assertGreaterEqual(obs, min_observations)

    for key in ("theoretical", "simulated", "testnet"):
        test_case.assertIn(key, summary, f"Missing top-level {key!r} telemetry key in soak summary")
        test_case.assertTrue(
            _has_finite_numeric(summary[key]),
            f"Soak telemetry {key!r} must contain finite numeric metrics, got {summary[key]!r}",
        )

    disc = summary.get("discrepancies")
    if disc is not None:
        test_case.assertTrue(
            _has_finite_numeric(disc),
            f"Soak discrepancies must contain finite numeric values, got {disc!r}",
        )
    else:
        disc_keys = [k for k in summary if "vs_" in k or "discrepancy" in k.lower()]
        test_case.assertTrue(
            len(disc_keys) >= 1 and any(_has_finite_numeric(summary[k]) for k in disc_keys),
            f"Expected numeric discrepancy fields in soak summary keys {list(summary.keys())}",
        )


class TestE2ETier3Pairwise(unittest.TestCase):
    """Tier 3 cross-feature pairwise integration tests (`TEST_INFRA.md § 8`)."""

    def test_t3_01_f01_x_f02_config_drives_specs_client_and_redaction(self) -> None:
        """Pair 1 (F-01 x F-02, M1): Config safety flags govern specs, client routing, and redaction."""
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        resolve_credentials = harness.require_contract("config", "resolve_credentials", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        LiveTradingDisabledError = harness.require_contract("exchange.client", "LiveTradingDisabledError", milestone="M1")
        TESTNET_API_URL = harness.require_contract("exchange.client", "TESTNET_API_URL", milestone="M1")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")

        accounts_fx = harness.load_fixture("hl_accounts.json")
        acct_1000_addr = accounts_fx["acct_1000"]["user"]

        with harness.isolated_workspace(), harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            cfg = load_config(cfg_path)
            self.assertFalse(cfg.live_trading_enabled)
            self.assertTrue(cfg.require_explicit_mainnet_authorization)
            self.assertTrue(cfg.networks["mainnet"].read_only)
            self.assertEqual(cfg.exchange_rules.min_notional_usd, 10.0)

            synthetic_env = {
                cfg.credentials_env.testnet_account_address: acct_1000_addr,
                cfg.credentials_env.testnet_secret_key: "0x" + "ab" * 32,
                cfg.credentials_env.mainnet_account_address: "0x" + "22" * 20,
                cfg.credentials_env.mainnet_secret_key: "0x" + "cd" * 32,
            }

            m_creds = resolve_credentials(cfg, network="mainnet", env=synthetic_env)
            self.assertEqual(m_creds.secret_key, "")
            self.assertFalse(m_creds.has_secret)

            t_creds = resolve_credentials(cfg, network="testnet", env=synthetic_env)
            self.assertTrue(t_creds.is_configured)
            self.assertIn("***REDACTED***", repr(t_creds))
            self.assertIn("***REDACTED***", str(t_creds))
            self.assertNotIn("abababab", repr(t_creds))
            self.assertNotIn("abababab", str(t_creds))

            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            spot_meta, _ = info.spot_meta_and_asset_ctxs()
            perp_dexs = info.perp_dexs()
            xyz_meta, _ = info.meta_and_asset_ctxs(dex="xyz")
            user_fees = info.user_fees(acct_1000_addr)

            specs = ExchangeSpecsRegistry.from_info_payloads(
                perp_meta=perp_meta,
                spot_meta=spot_meta,
                perp_dexs=perp_dexs,
                hip3_metas={"xyz": xyz_meta},
                user_fees=user_fees,
            )

            self.assertAlmostEqual(
                specs.fee_schedule.round_trip_bps(maker_legs=4, taker_legs=0),
                4.0 * cfg.exchange_rules.tier0_perp_maker_fee_bps,
                places=6,
            )
            self.assertAlmostEqual(
                specs.fee_schedule.round_trip_bps(maker_legs=0, taker_legs=4),
                4.0 * cfg.exchange_rules.tier0_perp_taker_fee_bps,
                places=6,
            )
            self.assertTrue(specs.get_spec("MATIC").is_delisted)
            self.assertTrue(specs.get_spec("XTEN").only_isolated)
            self.assertEqual(specs.get_spec("@12").asset_id, 10012)
            self.assertEqual(specs.get_spec("xyz:XYZ100").asset_id, 110000)

            with self.assertRaises(LiveTradingDisabledError):
                ExchangeClient(specs, testnet=False, live_trading_enabled=False)
            with self.assertRaises(LiveTradingDisabledError):
                ExchangeClient(specs, testnet=True, live_trading_enabled=True)

            client = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=t_creds.account_address,
                signer=_EphemeralTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            self.assertEqual(client.base_url, TESTNET_API_URL)

            cloid = "0x00000000000000000000000000000031"
            resp = client.place_order("ETH", True, 1995.1234, 0.05123, tif="Alo", cloid=cloid)
            self.assertEqual(resp["status"], "ok")
            self.assertIn("resting", resp["response"]["data"]["statuses"][0])

            ex_reqs = [r for r in srv.requests if r["path"] == "/exchange"]
            self.assertEqual(len(ex_reqs), 1)
            wire_order = ex_reqs[0]["body"]["action"]["orders"][0]
            self.assertEqual(wire_order["p"], "1995.1")
            self.assertEqual(wire_order["s"], "0.0512")
            self.assertEqual(wire_order["c"], cloid)

    def test_t3_02_f02_x_f03_specs_configure_collector_and_pit_quality(self) -> None:
        """Pair 2 (F-02 x F-03, M1): Exchange specs drive collector universe, pagination, PitBars, and quality checks."""
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        collector_mod = harness.require_contract("data.collector", milestone="M1")
        HyperliquidDataCollector = getattr(collector_mod, "HyperliquidDataCollector")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
        DataQualityMonitor = harness.require_contract("data.quality", "DataQualityMonitor", milestone="M1")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        base_ts_ms = int(regimes_fx["base_ts_ms"])
        last_bar_close_ms = int(regimes_fx["candles"]["ETH"][-1]["T"]) + 1
        as_of_ms = last_bar_close_ms + 50

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("funding_page_limit", limit=500)
            srv.set_regime_cursor(539)

            cfg = load_config(cfg_path)
            store = PitStore(ws / "data" / "pit_store.sqlite")
            info = InfoClient(base_url=srv.base_url)
            collector = HyperliquidDataCollector(
                cfg=cfg,
                network="testnet",
                data_dir=ws / "data",
                info_client=info,
                store=store,
            )

            selected, specs = collector.select_universe(
                min_day_ntl_vlm=100_000.0,
                exclude_only_isolated=True,
            )
            self.assertEqual(set(selected), {"BTC", "ETH", "SOL", "XRP", "ARB"})
            self.assertNotIn("MATIC", selected)
            self.assertNotIn("XTEN", selected)
            self.assertNotIn("THIN", selected)

            with mock.patch.object(collector_mod.time, "time_ns", return_value=last_bar_close_ms * 1_000_000):
                candle_counts = collector.backfill_candles(
                    ["ETH", "SOL"],
                    intervals=("1h",),
                    now_ms=last_bar_close_ms,
                )
                funding_count = collector.backfill_funding(
                    ["ETH", "SOL"],
                    start_ts_ms=base_ts_ms,
                    end_ts_ms=last_bar_close_ms,
                )
                snap_counts = collector.snapshot_live_contexts_and_books(["ETH", "SOL"])

            self.assertEqual(candle_counts["1h"], 1080)
            self.assertEqual(funding_count, 1080)
            self.assertEqual(snap_counts, {"asset_ctx_snapshots": 2, "l2_snapshots": 2})

            funding_reqs = [
                r for r in srv.requests if r["path"] == "/info" and r["body"].get("type") == "fundingHistory"
            ]
            self.assertEqual(len(funding_reqs), 4)  # 2 pages (500 + 40) x 2 coins

            bars_map = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=as_of_ms)
            for coin in ("ETH", "SOL"):
                bars = bars_map[coin]
                self.assertEqual(len(bars), 540)
                self.assertIsInstance(bars[0], PitBar)
                self.assertTrue(all(b.event_ts_ms <= b.receipt_ts_ms for b in bars))
                self.assertTrue(all(b.oracle_px > 0.0 for b in bars))
                self.assertLess(bars[-1].best_bid, bars[-1].best_ask)

            mon = DataQualityMonitor()
            rep_ok = mon.check_pit_store(
                store,
                ["ETH", "SOL"],
                interval="1h",
                as_of_ts_ms=as_of_ms,
                specs=specs,
            )
            self.assertIsInstance(rep_ok, DataQualityReport)
            self.assertTrue(rep_ok.is_healthy)
            self.assertEqual(rep_ok.stale_coins, ())
            self.assertEqual(rep_ok.seq_gaps, ())
            self.assertEqual(rep_ok.crossed_books, ())

            rep_bad = mon.check_pit_store(
                store,
                ["MATIC", "XTEN"],
                interval="1h",
                as_of_ts_ms=as_of_ms,
                specs=specs,
            )
            self.assertFalse(rep_bad.is_healthy)
            self.assertIn("MATIC:DELISTED", rep_bad.seq_gaps)
            self.assertIn("XTEN:ONLY_ISOLATED", rep_bad.seq_gaps)

            # Explicit causal as_of_ts_ms cutoff checks:
            # 1) Intermediate bar timestamp excludes later bars (300 vs 540)
            mid_close_ms = int(regimes_fx["candles"]["ETH"][299]["T"]) + 1
            mid_bars = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=mid_close_ms)
            self.assertEqual(len(mid_bars["ETH"]), 300)
            self.assertEqual(len(mid_bars["SOL"]), 300)
            self.assertTrue(all(b.event_ts_ms <= mid_close_ms for b in mid_bars["ETH"]))
            # 2) Boundary 1ms before last bar close excludes the last bar (539 vs 540)
            pre_bars = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=last_bar_close_ms - 1)
            self.assertEqual(len(pre_bars["ETH"]), 539)
            # 3) Inserting a future bar after as_of_ms must not leak into as_of_ms query
            fut_t = last_bar_close_ms
            fut_close = fut_t + _HOUR_MS
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": fut_t,
                        "T": fut_close - 1,
                        "o": "99999.0",
                        "h": "99999.0",
                        "l": "99999.0",
                        "c": "99999.0",
                        "v": "99999.0",
                        "n": 100,
                        "bar_close_ts_ms": fut_close,
                        "event_ts_ms": fut_close,
                        "receipt_ts_ms": fut_close + 10,
                    }
                ]
            )
            bars_at_cutoff = store.query_bars(["ETH"], "1h", as_of_ts_ms=as_of_ms)["ETH"]
            self.assertEqual(len(bars_at_cutoff), 540)
            bars_after_fut = store.query_bars(["ETH"], "1h", as_of_ts_ms=fut_close + 20)["ETH"]
            self.assertEqual(len(bars_after_fut), 541)

    def test_t3_03_f03_x_f05_causal_pit_drives_universe_without_future_leak(self) -> None:
        """Pair 3 (F-03 x F-05, M2): Causal PitStore panels drive universe screening with zero future leak."""
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])

        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            _seed_pit_store_from_regimes(store, regimes_fx)
            t_mid = int(regimes_fx["base_ts_ms"]) + 299 * _HOUR_MS + _HOUR_MS

            cands_before = _call_first_available(
                universe_mod,
                ("discover_candidates", "screen_universe", "discover_pairs_and_baskets"),
                store,
                specs,
                as_of_ts_ms=t_mid,
            )
            self.assertTrue(len(cands_before) > 0)
            self.assertTrue(all(isinstance(c, PairCandidate) for c in cands_before))
            all_legs = {leg for c in cands_before if c.eligible for leg in c.legs}
            self.assertTrue(len(all_legs) > 0, "Expected at least one eligible PairCandidate")
            self.assertNotIn("MATIC", all_legs)
            self.assertNotIn("THIN", all_legs)
            self.assertTrue(
                any(c.eligible and len(c.legs) >= 3 for c in cands_before),
                "Expected at least one eligible multi-leg basket candidate",
            )

            # Inject a 100x future spike strictly after t_mid and assert bit-identical output at t_mid
            fut_t = t_mid + _HOUR_MS
            store.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": fut_t,
                        "T": fut_t + _HOUR_MS - 1,
                        "o": "200000.0",
                        "h": "250000.0",
                        "l": "190000.0",
                        "c": "240000.0",
                        "v": "999999999.0",
                        "n": 99999,
                        "bar_close_ts_ms": fut_t + _HOUR_MS,
                        "event_ts_ms": fut_t + _HOUR_MS,
                        "receipt_ts_ms": fut_t + _HOUR_MS + 10,
                    }
                ]
            )
            cands_after = _call_first_available(
                universe_mod,
                ("discover_candidates", "screen_universe", "discover_pairs_and_baskets"),
                store,
                specs,
                as_of_ts_ms=t_mid,
            )
            self.assertEqual(cands_before, cands_after)

    def test_t3_04_f05_x_f06_candidates_flow_to_stats_and_regimes(self) -> None:
        """Pair 4 (F-05 x F-06, M2): PairCandidate objects drive stats (EG/Johansen/OU/Kalman/PCA) and regimes."""
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            _seed_pit_store_from_regimes(store, regimes_fx)

            t_reg1_end = int(regimes_fx["candles"]["ETH"][299]["T"]) + 1
            t_reg2_end = int(regimes_fx["candles"]["ETH"][419]["T"]) + 1
            panel_reg1 = store.query_bars(["BTC", "ETH", "SOL", "SPUR1", "SPUR2"], "1h", as_of_ts_ms=t_reg1_end)
            panel_reg2 = store.query_bars(["BTC", "ETH", "SOL"], "1h", as_of_ts_ms=t_reg2_end)

            cand_eth_sol = PairCandidate(
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                weights=(1.0, -20.0),
                score=1.0,
                coint_p=0.01,
                half_life_bars=5.0,
                adv_min_usd=160_000_000.0,
                funding_carry_bps_hr=0.0,
                eligible=True,
            )
            cand_spur = PairCandidate(
                pair_id="SPUR1-SPUR2",
                legs=("SPUR1", "SPUR2"),
                weights=(1.0, -1.0),
                score=0.1,
                coint_p=0.5,
                half_life_bars=100.0,
                adv_min_usd=1_000_000.0,
                funding_carry_bps_hr=0.0,
                eligible=True,
            )
            cand_basket = PairCandidate(
                pair_id="BTC-ETH-SOL",
                legs=("BTC", "ETH", "SOL"),
                weights=(1.0, -0.5, -0.5),
                score=0.8,
                coint_p=0.02,
                half_life_bars=8.0,
                adv_min_usd=160_000_000.0,
                funding_carry_bps_hr=0.0,
                eligible=True,
            )

            st_es = _call_first_available(
                stats_mod,
                ("analyze_candidate", "evaluate_pair_stats", "compute_pair_stats"),
                cand_eth_sol,
                panel_reg1,
            )
            self.assertLess(float(st_es["coint_p"] if isinstance(st_es, dict) else st_es.coint_p), 0.05)
            hl = float(st_es["half_life_bars"] if isinstance(st_es, dict) else st_es.half_life_bars)
            self.assertTrue(0.0 < hl < 100.0)
            beta = float(st_es["hedge_ratio"] if isinstance(st_es, dict) else st_es.hedge_ratio)
            self.assertTrue(15.0 <= abs(beta) <= 25.0)

            st_spur = _call_first_available(
                stats_mod,
                ("analyze_candidate", "evaluate_pair_stats", "compute_pair_stats"),
                cand_spur,
                panel_reg1,
            )
            spur_p = float(st_spur["coint_p"] if isinstance(st_spur, dict) else st_spur.coint_p)
            self.assertGreaterEqual(spur_p, 0.05)

            st_basket = _call_first_available(
                stats_mod,
                ("analyze_candidate", "evaluate_pair_stats", "compute_pair_stats"),
                cand_basket,
                panel_reg1,
            )
            self.assertIsNotNone(st_basket)

            reg1_label = _call_first_available(
                regimes_mod,
                ("detect_regime", "classify_regime"),
                panel_reg1,
                pair=cand_eth_sol,
            )
            reg2_label = _call_first_available(
                regimes_mod,
                ("detect_regime", "classify_regime"),
                panel_reg2,
                pair=cand_eth_sol,
            )
            self.assertNotEqual(str(reg1_label), str(reg2_label))

    def test_t3_05_f06_x_f07_stats_and_regimes_drive_all_sleeves(self) -> None:
        """Pair 5 (F-06 x F-07, M2): Statistical & regime outputs drive all 9 RV sleeves + baselines."""
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            last_close_ms = _seed_pit_store_from_regimes(store, regimes_fx)
            panel = store.query_bars(["BTC", "ETH", "SOL", "XRP"], "1h", as_of_ts_ms=last_close_ms)

            signals_a = _call_first_available(
                sleeves_mod,
                ("generate_all_sleeve_signals", "run_sleeves", "evaluate_sleeves"),
                panel,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
            )
            signals_b = _call_first_available(
                sleeves_mod,
                ("generate_all_sleeve_signals", "run_sleeves", "evaluate_sleeves"),
                panel,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
            )
            self.assertEqual(signals_a, signals_b)
            self.assertTrue(all(isinstance(s, SleeveSignal) for s in signals_a))
            sleeve_ids = {s.sleeve_id for s in signals_a}
            self.assertGreaterEqual(len(sleeve_ids), 10)  # 9 RV sleeves + at least 1 baseline
            self.assertTrue(any(len(s.legs) >= 3 for s in signals_a))

    def test_t3_06_f07_x_f08_pit_sleeves_feed_locked_validation(self) -> None:
        """Pair 6 (F-07 x F-08, M2): Identical PIT SleeveSignals feed locked pre-holdout validation gates."""
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")
        validation_mod = harness.require_contract("research.validation", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")
        tournament_mod = harness.require_contract("research.tournament", milestone="M2")
        cli_path = harness.require_cli("run_tournament.py", milestone="M2")
        self.assertTrue(cli_path.is_file())
        self.assertIsNotNone(SleeveSignal)

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            last_close_ms = _seed_pit_store_from_regimes(store, regimes_fx)
            report = _call_first_available(
                tournament_mod,
                ("run_tournament", "execute_tournament"),
                store,
                as_of_ts_ms=last_close_ms,
                validation_module=validation_mod,
            )
            self.assertIsInstance(report, ValidationReport)
            self.assertTrue(bool(report.pre_holdout_criteria_hash))
            self.assertTrue(math.isfinite(float(report.spa_pvalue)))
            self.assertTrue(0.0 <= float(report.pbo) <= 1.0)
            self.assertTrue(len(report.sleeve_metrics) >= 9)
            self.assertTrue(len(report.dsr_scores) >= 9)

    def test_t3_07_f08_x_f09_backtest_records_feed_validation_stress_and_holdout(self) -> None:
        """Pair 7 (F-08 x F-09, M2): Realistic BacktestTradeRecords feed validation cost-stress & holdout."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        validation_mod = harness.require_contract("research.validation", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")
        backtest_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        fees_fx = harness.load_fixture("hl_user_fees.json")
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0], user_fees=fees_fx)

        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            last_close_ms = _seed_pit_store_from_regimes(store, regimes_fx)
            panel = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=last_close_ms)

            totals: list[float] = []
            records_1x: list[Any] = []
            for mult in (1.0, 2.0, 3.0):
                trades = _call_first_available(
                    backtest_mod,
                    ("run_pair_backtest", "simulate_trades"),
                    panel,
                    specs=specs,
                    cost_multiplier=mult,
                )
                self.assertTrue(all(isinstance(t, BacktestTradeRecord) for t in trades))
                for t in trades:
                    self.assertAlmostEqual(
                        t.net_pnl_usd,
                        t.gross_pnl_usd - t.fee_usd + t.funding_usd - t.slippage_usd,
                        places=6,
                    )
                    self.assertGreater(t.fee_usd, 0.0)
                    self.assertGreaterEqual(t.notional_usd, 10.0)
                if mult == 1.0:
                    records_1x = list(trades)
                totals.append(sum(t.net_pnl_usd for t in trades))

            self.assertGreater(len(records_1x), 0, "Expected non-empty 1x BacktestTradeRecords")
            self.assertGreaterEqual(totals[0], totals[1])
            self.assertGreaterEqual(totals[1], totals[2])
            rep = _call_first_available(
                validation_mod,
                ("evaluate_backtest_records", "validate_trade_records"),
                records_1x,
            )
            self.assertIsInstance(rep, ValidationReport)

    def test_t3_08_f09_x_f10_backtest_metrics_feed_compounding_and_sizing(self) -> None:
        """Pair 8 (F-09 x F-10, M3): BacktestTradeRecords + min notional feed $250-$5k sizing & compounding."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        compounding_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        cli_path = harness.require_cli("run_compounding_study.py", milestone="M3")
        self.assertTrue(cli_path.is_file())

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])
        base_ts = 1700002800000
        sample_trades = [
            BacktestTradeRecord(
                trade_id=f"tr_{i}",
                sleeve_id="S1_COINT",
                pair_id="ETH-SOL",
                entry_ts_ms=base_ts + i * _HOUR_MS * 4,
                exit_ts_ms=base_ts + (i * 4 + 2) * _HOUR_MS,
                gross_pnl_usd=8.0 if i % 3 != 0 else -4.0,
                fee_usd=0.6,
                funding_usd=0.05,
                slippage_usd=0.2,
                net_pnl_usd=(8.0 if i % 3 != 0 else -4.0) - 0.6 + 0.05 - 0.2,
                notional_usd=400.0,
                max_adverse_excursion_usd=6.0,
                exit_reason="target",
            )
            for i in range(24)
        ]

        plan_250 = _call_first_available(
            sizing_mod,
            ("compute_allocation_plan", "size_position"),
            equity_usd=250.0,
            pair_id="6LEG-BASKET",
            legs=("BTC", "ETH", "SOL", "XRP", "ARB", "XTEN"),
            trades=sample_trades,
            specs=specs,
            per_leg_notional_usd=8.0,
        )
        self.assertIsInstance(plan_250, AllocationPlan)
        self.assertFalse(plan_250.allowed)
        self.assertTrue(bool(plan_250.reject_reason))

        plan_5000 = _call_first_available(
            sizing_mod,
            ("compute_allocation_plan", "size_position"),
            equity_usd=5000.0,
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            trades=sample_trades,
            specs=specs,
        )
        self.assertIsInstance(plan_5000, AllocationPlan)
        self.assertTrue(plan_5000.allowed)

        study = _call_first_available(
            compounding_mod,
            ("run_compounding_study", "simulate_compounding"),
            sample_trades,
            capitals=(250.0, 500.0, 1000.0, 2500.0, 5000.0),
        )
        self.assertIn("conservative", study)
        self.assertIn("base", study)
        self.assertIn("aggressive", study)

    def test_t3_09_f03_x_f11_data_quality_faults_trigger_risk_breakers(self) -> None:
        """Pair 9 (F-03 x F-11, M3): DataQualityReport faults transition RiskManager away from RUNNING."""
        DataQualityMonitor = harness.require_contract("data.quality", "DataQualityMonitor", milestone="M1")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")
        HyperliquidWsFeed = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")

        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            rm = RiskManager()
            plan = AllocationPlan(
                equity_usd=1000.0,
                pair_id="ETH-SOL",
                leg_notionals_usd=(-150.0, 150.0),
                leverage=1.0,
                max_loss_usd=30.0,
                correlation_penalty=1.0,
                allowed=True,
                reject_reason="",
            )
            healthy = DataQualityReport(
                is_healthy=True,
                stale_coins=(),
                seq_gaps=(),
                max_clock_skew_ms=25,
                crossed_books=(),
            )
            res_ok = rm.approve_entry(plan, {"equity_usd": 1000.0, "data_quality": healthy})
            self.assertIsInstance(res_ok, RiskCheckResult)
            self.assertTrue(res_ok.allowed)
            self.assertEqual(res_ok.state, "RUNNING")

            # Feed crossed book + skew from MockHyperliquidServer through DataQualityMonitor -> RiskManager
            srv.inject_fault("crossed_book", coin="ETH", bid_px="2001.0", ask_px="2000.5", remaining_calls=1)
            req = urllib.request.Request(
                srv.info_url,
                data=json.dumps({"type": "l2Book", "coin": "ETH"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                book = json.loads(resp.read().decode("utf-8"))

            feed = HyperliquidWsFeed()
            feed.process_raw_message(
                json.dumps({"channel": "l2Book", "data": book}),
                receipt_ts_ms=int(book["time"]) + 10,
                receipt_mono_ns=1_000_000_000,
            )
            bad_rep = DataQualityMonitor().check_ws_feed(
                feed,
                expected_coins=["ETH"],
                now_mono_ns=1_500_000_000,
            )
            self.assertFalse(bad_rep.is_healthy)
            self.assertIn("ETH", bad_rep.crossed_books)

            res_bad = rm.approve_entry(plan, {"equity_usd": 1000.0, "data_quality": bad_rep})
            self.assertIsInstance(res_bad, RiskCheckResult)
            self.assertFalse(res_bad.allowed)
            self.assertIn(res_bad.state, ("DEGRADED", "HALTED"))
            self.assertTrue(len(res_bad.breaches) > 0)

    def test_t3_10_f10_x_f11_allocation_plan_gated_by_risk_invariants(self) -> None:
        """Pair 10 (F-10 x F-11, M3): RiskManager.approve_entry enforces caps, correlation & anti-martingale."""
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")

        rm = RiskManager()
        compliant = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-200.0, 200.0),
            leverage=1.0,
            max_loss_usd=30.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_ok = rm.approve_entry(compliant, {"equity_usd": 1000.0, "gross_exposure_usd": 0.0})
        self.assertIsInstance(r_ok, RiskCheckResult)
        self.assertTrue(r_ok.allowed)
        self.assertEqual(r_ok.state, "RUNNING")

        oversized = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-25000.0, 25000.0),
            leverage=50.0,
            max_loss_usd=950.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_cap = rm.approve_entry(oversized, {"equity_usd": 1000.0, "gross_exposure_usd": 0.0})
        self.assertFalse(r_cap.allowed)
        self.assertTrue(len(r_cap.breaches) > 0)

        post_loss_martingale = AllocationPlan(
            equity_usd=800.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-600.0, 600.0),
            leverage=2.5,
            max_loss_usd=150.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_mart = rm.approve_entry(
            post_loss_martingale,
            {
                "equity_usd": 800.0,
                "peak_equity_usd": 1000.0,
                "prev_leverage": 1.0,
                "recent_loss_streak": 2,
                "is_averaging_down": True,
            },
        )
        self.assertFalse(r_mart.allowed)
        self.assertTrue(len(r_mart.breaches) > 0)

    def test_t3_11_f06_x_f12_live_hedge_ratio_and_regime_build_trade_thesis(self) -> None:
        """Pair 11 (F-06 x F-12, M4): Live Kalman/OU stats & regime label parameterize TradeThesis."""
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        signals_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            _seed_pit_store_from_regimes(store, regimes_fx)
            t_reg1 = int(regimes_fx["candles"]["ETH"][299]["T"]) + 1
            t_reg2 = int(regimes_fx["candles"]["ETH"][419]["T"]) + 1
            panel_reg1 = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_reg1)
            panel_reg2 = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_reg2)

            thesis_ok = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis", "evaluate_trade_thesis"),
                pair_id="ETH-SOL",
                panel=panel_reg1,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
                zscore_override=-2.4,
            )
            self.assertIsInstance(thesis_ok, TradeThesis)
            self.assertGreater(thesis_ok.hedge_ratio, 0.0)
            self.assertGreater(thesis_ok.expected_net_edge_bps, 0.0)
            self.assertGreater(thesis_ok.max_exposure_usd, 0.0)
            self.assertGreater(thesis_ok.time_stop_sec, 0)

            thesis_subfee = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis", "evaluate_trade_thesis"),
                pair_id="ETH-SOL",
                panel=panel_reg1,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
                zscore_override=0.15,
            )
            self.assertIsNone(thesis_subfee)

            thesis_crisis = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis", "evaluate_trade_thesis"),
                pair_id="ETH-SOL",
                panel=panel_reg2,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
            )
            self.assertIsNone(thesis_crisis)

    def test_t3_12_f11_x_f12_risk_ceilings_and_states_gate_trade_thesis(self) -> None:
        """Pair 12 (F-11 x F-12, M4): RiskManager exposure ceilings & HALTED state gate TradeThesis."""
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")

        rm = RiskManager()
        thesis = TradeThesis(
            thesis_id="th_t3_12",
            sleeve_id="S2_KALMAN",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            target_sizes=(0.10, -2.0),
            hedge_ratio=20.0,
            entry_z=-2.2,
            target_z=0.0,
            stop_z=-4.0,
            time_stop_sec=86400,
            max_exposure_usd=400.0,
            expected_net_edge_bps=25.0,
            created_ts_ms=1701000000000,
        )
        res_run = _call_first_available(
            rm,
            ("gate_trade_thesis", "approve_thesis", "approve_entry"),
            thesis,
            {"equity_usd": 2000.0, "gross_exposure_usd": 0.0, "state": "RUNNING"},
        )
        self.assertIsInstance(res_run, RiskCheckResult)
        self.assertTrue(res_run.allowed)

        res_halted = _call_first_available(
            rm,
            ("gate_trade_thesis", "approve_thesis", "approve_entry"),
            thesis,
            {"equity_usd": 2000.0, "state": "HALTED", "drawdown_pct": 0.25},
        )
        self.assertFalse(res_halted.allowed)
        self.assertEqual(res_halted.state, "HALTED")

    def test_t3_13_f12_x_f13_trade_thesis_drives_legging_state_machine(self) -> None:
        """Pair 13 (F-12 x F-13, M4): TradeThesis drives PairExecutionState & reduce_only unwind on Leg 2 fail."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")

        with harness.isolated_workspace(), harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                signer=_EphemeralTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            thesis = TradeThesis(
                thesis_id="th_t3_13",
                sleeve_id="S1_COINT",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.02, -0.4),
                hedge_ratio=20.0,
                entry_z=-2.2,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=100.0,
                expected_net_edge_bps=22.0,
                created_ts_ms=1701000000000,
            )

            # Happy path entry -> exit
            res_ok = _call_first_available(
                executor_mod,
                ("execute_thesis_roundtrip", "execute_pair_thesis"),
                ex,
                info,
                thesis,
                exit_after_hedge=True,
            )
            state_ok = res_ok["state"] if isinstance(res_ok, dict) else res_ok.state
            self.assertEqual(state_ok, PairExecutionState.FLAT)
            ex_reqs = [r for r in srv.requests if r["path"] == "/exchange"]
            self.assertTrue(any(o.get("c") for r in ex_reqs for o in r["body"]["action"].get("orders", [])))
            self.assertTrue(any(o.get("r") is True for r in ex_reqs for o in r["body"]["action"].get("orders", [])))

            # Failure path on Leg 2 -> IMBALANCED -> UNWINDING -> FLAT
            srv.reset()
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=5)
            res_unwind = _call_first_available(
                executor_mod,
                ("execute_thesis_roundtrip", "execute_pair_thesis"),
                ex,
                info,
                thesis,
            )
            state_unwind = res_unwind["state"] if isinstance(res_unwind, dict) else res_unwind.state
            self.assertEqual(state_unwind, PairExecutionState.FLAT)
            self.assertEqual(info.open_orders(harness.load_fixture("hl_accounts.json")["acct_250"]["user"]), [])

    def test_t3_14_f13_x_f14_executor_events_update_hash_journal_and_reconcile(self) -> None:
        """Pair 14 (F-13 x F-14, M4): Executor actions emit SHA-256 JSONL records, update ledger & reconcile."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        accounting_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")
        reconciler_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")

        acct_addr = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_addr,
                signer=_EphemeralTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            journal_path = ws / "state" / "ledger_journal.jsonl"
            snap = _call_first_available(
                executor_mod,
                ("run_journaled_execution_cycle", "execute_with_journal"),
                ex,
                info,
                account_address=acct_addr,
                journal_path=journal_path,
                journal_module=journal_mod,
                accounting_module=accounting_mod,
            )
            self.assertIsInstance(snap, LedgerSnapshot)
            self.assertTrue(journal_path.is_file())
            self.assertAlmostEqual(snap.cash_usd + snap.unrealized_pnl_usd, snap.equity_usd, places=6)
            self.assertTrue(_call_first_available(journal_mod, ("verify_journal_chain", "verify_chain"), journal_path))

            rec = _call_first_available(
                reconciler_mod,
                ("reconcile_against_exchange", "reconcile"),
                snap,
                info,
                account_address=acct_addr,
            )
            self.assertIsInstance(rec, ReconciliationReport)
            self.assertEqual(rec.status, "MATCH")
            self.assertLess(abs(rec.cash_diff_usd), 1e-6)

    def test_t3_15_f02_x_f13_specs_quantize_and_constrain_exchange_posts(self) -> None:
        """Pair 15 (F-02 x F-13, M4): F-02 precision, min-notional & onlyIsolated constrain outbound /exchange POSTs."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        quantize_price = harness.require_contract("exchange.specs", "quantize_price", milestone="M1")
        quantize_size = harness.require_contract("exchange.specs", "quantize_size", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")
        self.assertIsNotNone(PairExecutionState)

        with harness.isolated_workspace(), harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                signer=_EphemeralTestSigner(),
                transport=_mock_exchange_transport(srv),
            )

            _call_first_available(
                executor_mod,
                ("submit_validated_order", "place_quantized_order"),
                ex,
                coin="ETH",
                is_buy=True,
                px=1995.123456,
                sz=0.051239,
                tif="Gtc",
            )
            _call_first_available(
                executor_mod,
                ("submit_validated_order", "place_quantized_order"),
                ex,
                coin="XRP",
                is_buy=True,
                px=0.951234,
                sz=15.7,
                tif="Gtc",
            )
            with self.assertRaises(ValueError):
                _call_first_available(
                    executor_mod,
                    ("submit_validated_order", "place_quantized_order"),
                    ex,
                    coin="ETH",
                    is_buy=True,
                    px=2000.0,
                    sz=0.004,
                    reduce_only=False,
                )
            with self.assertRaises(ValueError):
                _call_first_available(
                    executor_mod,
                    ("configure_leverage", "set_leverage"),
                    ex,
                    coin="XTEN",
                    leverage=3,
                    is_cross=True,
                )

            order_reqs = [
                r["body"]["action"]["orders"][0]
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
            ]
            self.assertEqual(len(order_reqs), 2)
            self.assertEqual(order_reqs[0]["p"], quantize_price(1995.123456, specs.get_spec("ETH").sz_decimals))
            self.assertEqual(order_reqs[0]["s"], quantize_size(0.051239, specs.get_spec("ETH").sz_decimals))
            self.assertEqual(order_reqs[1]["s"], "15")

    def test_t3_16_f14_x_f15_adversarial_checks_verify_tamper_drift_and_replay(self) -> None:
        """Pair 16 (F-14 x F-15, M5): Adversarial checks catch SHA-256 tamper, cash/pos drift & verify replay."""
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        accounting_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")
        reconciler_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")
        audit_doc = harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")

        acct_mismatch_addr = harness.load_fixture("hl_accounts.json")["acct_reconcile_mismatch"]["user"]
        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            journal_path = ws / "state" / "audit_journal.jsonl"
            snap = _call_first_available(
                accounting_mod,
                ("seed_and_replay_sample_journal", "create_and_replay_journal"),
                journal_path=journal_path,
                journal_module=journal_mod,
            )
            self.assertIsInstance(snap, LedgerSnapshot)
            self.assertTrue(_call_first_available(journal_mod, ("verify_journal_chain", "verify_chain"), journal_path))

            tampered_path = ws / "state" / "tampered_journal.jsonl"
            lines = journal_path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(len(lines) >= 2)
            lines[0] = lines[0].replace("1", "2", 1) if "1" in lines[0] else lines[0] + " "
            tampered_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(Exception):
                res = _call_first_available(journal_mod, ("verify_journal_chain", "verify_chain"), tampered_path)
                if res is False:
                    raise ValueError("Tampered journal detected")

            srv.set_account_profile("acct_reconcile_mismatch")
            info = InfoClient(base_url=srv.base_url)
            rec = _call_first_available(
                reconciler_mod,
                ("reconcile_against_exchange", "reconcile"),
                snap,
                info,
                account_address=acct_mismatch_addr,
            )
            self.assertIsInstance(rec, ReconciliationReport)
            self.assertEqual(rec.status, "CRITICAL_MISMATCH")
            self.assertGreaterEqual(abs(rec.cash_diff_usd), 10.0)

            audit_txt = audit_doc.read_text(encoding="utf-8")
            _assert_audit_report_clean(self, audit_txt)

    def test_t3_17_f16_x_f17_soak_telemetry_feeds_17pt_report_and_safety_lock(self) -> None:
        """Pair 17 (F-16 x F-17, M6): Bounded soak discrepancy telemetry feeds 17-point report & live safety lock."""
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        ops_cli = harness.require_cli("ops_cli.py", milestone="M4")
        runbook_doc = harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")
        final_doc = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        self.assertTrue(ops_cli.is_file())

        # Verify runtime.engine and runtime.monitor expose real operational symbols & telemetry calculations
        engine_callables = [
            name
            for name in dir(engine_mod)
            if not name.startswith("_") and callable(getattr(engine_mod, name))
        ]
        self.assertGreaterEqual(
            len(engine_callables),
            1,
            f"runtime.engine must expose public engine/runner callables, got {engine_callables}",
        )
        telemetry = _call_first_available(
            monitor_mod,
            ("compute_discrepancy_telemetry", "build_discrepancy_telemetry"),
            theoretical_pnl_usd=10.0,
            simulated_pnl_usd=4.0,
            testnet_pnl_usd=-1.5,
            observations_count=25,
        )
        sim_vs_theo = float(
            telemetry["simulated_vs_theoretical_usd"]
            if isinstance(telemetry, dict)
            else telemetry.simulated_vs_theoretical_usd
        )
        self.assertAlmostEqual(sim_vs_theo, -6.0, places=6)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            proc = harness.run_cli(
                soak_cli,
                [
                    "--mock-url",
                    srv.base_url,
                    "--max-observations",
                    "25",
                    "--output-json",
                    str(ws / "state" / "soak_summary.json"),
                ],
                cwd=ws,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            summary = json.loads((ws / "state" / "soak_summary.json").read_text(encoding="utf-8"))
            _assert_numeric_soak_telemetry(self, summary, min_observations=25)
            self.assertGreaterEqual(
                len(srv.requests),
                1,
                "Bounded soak CLI must communicate with MockHyperliquidServer",
            )

            cfg = load_config(cfg_path)
            self.assertFalse(cfg.live_trading_enabled)
            self.assertTrue(cfg.networks["mainnet"].read_only)

            runbook_txt = runbook_doc.read_text(encoding="utf-8").lower()
            for kw in ("startup", "monitor", "halt", "rollback", "recover"):
                self.assertIn(kw, runbook_txt)

            report_txt = final_doc.read_text(encoding="utf-8")
            _assert_17_point_report_valid(self, report_txt)


if __name__ == "__main__":
    unittest.main()
