"""
Opaque-box Tier 4 real-world end-to-end application scenario tests (`TEST_INFRA.md § 9`).

Covers all 9 end-to-end scenarios:
  S01. Multi-Regime Transition (Calm MR -> Cascade Correlation Breakdown -> Recovery) [M4]
  S02. Crisis Liquidity Collapse & Spread Blowout                                    [M4]
  S03. Small-Account $250 vs $5,000 Lifecycle & Precision Constraints                [M4]
  S04. Legging Failure, Partial Fill & Crash-Interrupt Recovery                      [M4]
  S05. 1-Hour Funding-Flip Erosion & Carry Isolation                                 [M4]
  S06. 2/3 MM Cross-Margin Liquidation Boundary vs onlyIsolated (XTEN)               [M3]
  S07. End-to-End Zero-Leakage Strategy Tournament (run_tournament.py)               [M2]
  S08. Bounded Testnet & Read-Only Mainnet-Shadow Soak + Discrepancy Telemetry       [M6]
  S09. Operational Readiness, Adversarial Audit Gate & Live-Safety Lock              [M6]

Strict AST & Policy Constraints:
- Pure Python 3.12 stdlib `unittest` only (zero third-party imports).
- NEVER statically import `src.hyperliquid_rv...` (resolved via `harness.require_contract`).
- NEVER define any class/function matching `PROJECT.md § Interface Contracts`.
- NEVER embed `PermissionGate` forbidden diff literals anywhere in code or comments.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path
import sys
import unittest
import urllib.error
import urllib.request
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

_HOUR_MS = 3_600_000


class _ScenarioTestSigner:
    """Deterministic test-only SignerProtocol implementation for MockHyperliquidServer."""

    def __init__(self, seed: str = "hl_rv_e2e_tier4_test_signer") -> None:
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
        return {
            "r": "0x" + hashlib.sha256(payload + b":r").hexdigest(),
            "s": "0x" + hashlib.sha256(payload + b":s").hexdigest(),
            "v": 27,
        }


def _mock_exchange_transport(srv: harness.MockHyperliquidServer):
    """Forward ExchangeClient /exchange requests to local MockHyperliquidServer."""

    def _transport(url: str, payload: dict[str, Any], timeout_sec: float) -> tuple[int, dict[str, str], bytes]:
        if not url.endswith("/exchange"):
            raise AssertionError(f"Unexpected transport target URL: {url}")
        req = urllib.request.Request(
            srv.exchange_url,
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


def _seed_pit_store(
    store: Any,
    regimes_fx: dict[str, Any],
    *,
    coins: tuple[str, ...] = ("BTC", "ETH", "SOL", "SPUR1", "SPUR2", "XRP"),
    start_bar: int = 0,
    end_bar: int = 539,
) -> int:
    """Seed causal PitStore bars & funding rows for a slice of `hl_market_regimes.json`."""
    last_close_ms = 0
    for coin in coins:
        candles = regimes_fx["candles"][coin][start_bar : end_bar + 1]
        funding = regimes_fx["funding_history"][coin][start_bar : end_bar + 1]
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
    sev_field_pat = re.compile(
        r"(?im)^\s*(?:[-*]\s*)?(?:severity|level|priority)\s*[:=]\s*(?:CRITICAL|HIGH)\b|^\s*(?:#{1,6}\s*|[-*]\s*)(?:CRITICAL|HIGH)\b"
    )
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


class TestE2ETier4Scenarios(unittest.TestCase):
    """Tier 4 real-world end-to-end scenarios (`TEST_INFRA.md § 9`)."""

    def test_t4_s01_multi_regime_transition_mr_breakdown_recovery(self) -> None:
        """Scenario 1: Calm MR -> Cascade Correlation Breakdown -> Recovery."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        regimes_mod = harness.require_contract("research.regimes", milestone="M2")
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        signals_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            store = PitStore(ws / "data" / "pit_store.sqlite")
            rm = RiskManager()

            # Phase A: Calm cointegrated MR (bars 0..299)
            srv.set_regime_cursor(299)
            t_a = _seed_pit_store(store, regimes_fx, start_bar=0, end_bar=299)
            cands_a = _call_first_available(
                universe_mod,
                ("discover_candidates", "screen_universe"),
                store,
                specs,
                as_of_ts_ms=t_a,
            )
            eth_sol_cands = [
                c
                for c in cands_a
                if isinstance(c, PairCandidate) and set(c.legs) == {"ETH", "SOL"} and c.eligible
            ]
            self.assertGreaterEqual(len(eth_sol_cands), 1, f"Expected eligible ETH-SOL PairCandidate, got {cands_a}")
            panel_a = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_a)
            thesis_a = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis"),
                pair_id="ETH-SOL",
                panel=panel_a,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
                sleeves_module=sleeves_mod,
                zscore_override=-2.3,
            )
            self.assertIsInstance(thesis_a, TradeThesis)
            risk_a = _call_first_available(
                rm,
                ("gate_trade_thesis", "approve_entry"),
                thesis_a,
                {"equity_usd": 1000.0, "gross_exposure_usd": 0.0, "regime": "cointegrated_mr"},
            )
            self.assertIsInstance(risk_a, RiskCheckResult)
            self.assertTrue(risk_a.allowed)
            self.assertEqual(risk_a.state, "RUNNING")

            # Phase B: Cascade Correlation Breakdown (bars 300..419)
            # Verify detect_regime distinguishes breakdown on equal-length windows and RiskManager halts on regime alone
            srv.set_regime_cursor(419)
            t_b = _seed_pit_store(store, regimes_fx, start_bar=300, end_bar=419)
            panel_b = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_b)
            win_len = min(
                min(len(bars) for bars in panel_a.values()),
                min(len(bars) for bars in panel_b.values()),
            )
            panel_a_window = {c: bars[-win_len:] for c, bars in panel_a.items()}
            panel_b_window = {c: bars[-win_len:] for c, bars in panel_b.items()}
            reg_a_window = _call_first_available(regimes_mod, ("detect_regime", "classify_regime"), panel_a_window)
            reg_b = _call_first_available(regimes_mod, ("detect_regime", "classify_regime"), panel_b)
            reg_b_window = _call_first_available(regimes_mod, ("detect_regime", "classify_regime"), panel_b_window)
            self.assertNotEqual(
                str(reg_b_window),
                str(reg_a_window),
                "detect_regime must distinguish breakdown from calm MR on equal-length windows",
            )
            risk_b_regime_only = _call_first_available(
                rm,
                ("gate_trade_thesis", "approve_entry"),
                thesis_a,
                {
                    "equity_usd": 1000.0,
                    "regime": str(reg_b),
                    "regime_label": str(reg_b),
                },
            )
            self.assertIsInstance(risk_b_regime_only, RiskCheckResult)
            self.assertFalse(risk_b_regime_only.allowed)
            self.assertIn(risk_b_regime_only.state, ("DEGRADED", "HALTED"))

            risk_b_regime = _call_first_available(
                rm,
                ("gate_trade_thesis", "approve_entry"),
                thesis_a,
                {
                    "equity_usd": 820.0,
                    "peak_equity_usd": 1000.0,
                    "regime": str(reg_b),
                    "regime_label": str(reg_b),
                    "spread_z": 6.5,
                    "stop_z": 3.5,
                },
            )
            self.assertFalse(risk_b_regime.allowed)
            self.assertIn(risk_b_regime.state, ("DEGRADED", "HALTED"))

            risk_b_avg = _call_first_available(
                rm,
                ("gate_trade_thesis", "approve_entry"),
                thesis_a,
                {
                    "equity_usd": 980.0,
                    "peak_equity_usd": 1000.0,
                    "is_averaging_down": True,
                    "open_pair_unrealized_pnl": {"ETH-SOL": -20.0},
                },
            )
            self.assertFalse(risk_b_avg.allowed)
            self.assertGreaterEqual(len(risk_b_avg.breaches), 1)

            # Phase C: Post-crisis stabilized recovery (bars 420..539) -> RiskManager resumes RUNNING
            srv.set_regime_cursor(539)
            t_c = _seed_pit_store(store, regimes_fx, start_bar=420, end_bar=539)
            panel_c = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_c)
            reg_c = _call_first_available(regimes_mod, ("detect_regime", "classify_regime"), panel_c)
            self.assertNotEqual(str(reg_c), str(reg_b))
            thesis_c = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis"),
                pair_id="ETH-SOL",
                panel=panel_c,
                stats_module=stats_mod,
                regimes_module=regimes_mod,
                sleeves_module=sleeves_mod,
                zscore_override=-2.2,
            )
            self.assertIsInstance(thesis_c, TradeThesis)
            risk_c = _call_first_available(
                rm,
                ("gate_trade_thesis", "approve_entry"),
                thesis_c,
                {
                    "equity_usd": 1000.0,
                    "peak_equity_usd": 1000.0,
                    "gross_exposure_usd": 0.0,
                    "regime": str(reg_c),
                    "regime_label": str(reg_c),
                },
            )
            self.assertIsInstance(risk_c, RiskCheckResult)
            self.assertTrue(risk_c.allowed)
            self.assertEqual(risk_c.state, "RUNNING")

    def test_t4_s02_crisis_liquidity_collapse_and_spread_blowout(self) -> None:
        """Scenario 2: Crisis L2 collapse (<$100 depth), 10x BBO widening, Alo reject & reduce_only exit."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        HyperliquidWsFeed = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")
        DataQualityMonitor = harness.require_contract("data.quality", "DataQualityMonitor", milestone="M1")
        DataQualityReport = harness.require_contract("data.quality", "DataQualityReport", milestone="M1")
        backtest_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        acct_1000_addr = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
        thin_books = regimes_fx["l2_books"]["thin_liquidity"]

        with harness.isolated_workspace(), harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_1000_addr,
                signer=_ScenarioTestSigner(),
                transport=_mock_exchange_transport(srv),
            )

            # 1. Crisis crossed_book fault flagged by DataQualityMonitor
            srv.inject_fault("crossed_book", coin="ETH", bid_px="2001.0", ask_px="2000.5", remaining_calls=1)
            crossed_book = info.l2_book("ETH")
            feed = HyperliquidWsFeed()
            feed.process_raw_message(
                json.dumps({"channel": "l2Book", "data": crossed_book}),
                receipt_ts_ms=int(crossed_book["time"]) + 10,
                receipt_mono_ns=1_000_000_000,
            )
            dq_rep = DataQualityMonitor().check_ws_feed(feed, expected_coins=["ETH"], now_mono_ns=1_200_000_000)
            self.assertIsInstance(dq_rep, DataQualityReport)
            self.assertFalse(dq_rep.is_healthy)
            self.assertIn("ETH", dq_rep.crossed_books)

            # 2. Thin-liquidity slippage strictly > normal-liquidity slippage in backtest_sim
            slip_normal = _call_first_available(
                backtest_mod,
                ("estimate_l2_slippage", "simulate_l2_execution"),
                book=regimes_fx["l2_books"]["normal"]["ETH"],
                notional_usd=500.0,
            )
            slip_thin = _call_first_available(
                backtest_mod,
                ("estimate_l2_slippage", "simulate_l2_execution"),
                book=thin_books["ETH"],
                notional_usd=500.0,
            )
            self.assertGreater(float(slip_thin), float(slip_normal))
            self.assertIsNotNone(BacktestTradeRecord)

            # 3. RiskManager trips on thin liquidity alone (even with healthy DataQualityReport) and on crossed-book DQ
            rm = RiskManager()
            plan_s02 = AllocationPlan(
                equity_usd=1000.0,
                pair_id="ETH-SOL",
                leg_notionals_usd=(-200.0, 200.0),
                leverage=1.0,
                max_loss_usd=40.0,
                correlation_penalty=1.0,
                allowed=True,
                reject_reason="",
            )
            healthy_dq = DataQualityReport(
                is_healthy=True,
                stale_coins=(),
                seq_gaps=(),
                max_clock_skew_ms=10,
                crossed_books=(),
            )
            risk_liq = rm.approve_entry(
                plan_s02,
                {"equity_usd": 1000.0, "data_quality": healthy_dq, "l2_depth_usd": 25.0, "min_l2_depth_usd": 25.0},
            )
            self.assertIsInstance(risk_liq, RiskCheckResult)
            self.assertFalse(risk_liq.allowed)
            self.assertIn(risk_liq.state, ("DEGRADED", "HALTED"))

            risk_res = rm.approve_entry(
                plan_s02,
                {"equity_usd": 1000.0, "data_quality": dq_rep, "l2_depth_usd": 25.0, "min_l2_depth_usd": 25.0},
            )
            self.assertIsInstance(risk_res, RiskCheckResult)
            self.assertFalse(risk_res.allowed)
            self.assertIn(risk_res.state, ("DEGRADED", "HALTED"))

            # 4. Alo reject recovery -> cancel resting order 800000001 -> reduce_only exit to FLAT on ETH & SOL
            srv.inject_fault("alo_reject", remaining_calls=2)
            exit_res = _call_first_available(
                executor_mod,
                ("emergency_flatten_pair", "flatten_positions_reduce_only"),
                ex,
                info,
                account_address=acct_1000_addr,
                coins=("ETH", "SOL"),
            )
            exit_state = exit_res["state"] if isinstance(exit_res, dict) else exit_res.state
            self.assertEqual(exit_state, PairExecutionState.FLAT)
            self.assertEqual(info.open_orders(acct_1000_addr), [])
            ex_orders = [
                o
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
                for o in r["body"]["action"].get("orders", [])
            ]
            eth_id = specs.get_spec("ETH").asset_id
            sol_id = specs.get_spec("SOL").asset_id
            ro_assets = {o.get("a") for o in ex_orders if o.get("r") is True}
            self.assertTrue(
                {eth_id, sol_id}.issubset(ro_assets),
                f"Expected reduce_only orders targeting ETH ({eth_id}) and SOL ({sol_id}), got {ro_assets}",
            )

    def test_t4_s03_small_account_250_vs_5000_lifecycle_and_precision(self) -> None:
        """Scenario 3: $250 vs $5,000 sizing, min notional, szDecimals precision & post-loss anti-martingale."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        PairCandidate = harness.require_contract("research.universe", "PairCandidate", milestone="M2")
        sizing_mod = harness.require_contract("portfolio.sizing", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")

        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            eligible_coins = {s.coin for s in specs.eligible_perps()}
            self.assertNotIn("MATIC", eligible_coins)
            self.assertNotIn("XTEN", eligible_coins)

            # Invoke universe_mod screening on PitStore including synthetic THIN candles, verifying THIN & MATIC excluded
            store = PitStore(ws / "data" / "s03_pit.sqlite")
            t_univ = _seed_pit_store(store, regimes_fx, coins=("BTC", "ETH", "SOL", "XRP"), start_bar=0, end_bar=299)
            thin_c_rows = []
            for c in regimes_fx["candles"]["XRP"][:300]:
                close_ts = int(c["T"]) + 1
                row = dict(c)
                row["coin"] = "THIN"
                row["interval"] = "1h"
                row["bar_close_ts_ms"] = close_ts
                row["event_ts_ms"] = close_ts
                row["receipt_ts_ms"] = close_ts + 25
                thin_c_rows.append(row)
            store.upsert_candles(thin_c_rows)
            cands = _call_first_available(
                universe_mod,
                ("discover_candidates", "screen_universe", "discover_pairs_and_baskets"),
                store,
                specs,
                as_of_ts_ms=t_univ,
            )
            self.assertTrue(len(cands) > 0)
            self.assertTrue(all(isinstance(c, PairCandidate) for c in cands))
            screened_legs = {leg for c in cands if c.eligible for leg in c.legs}
            self.assertNotIn("THIN", screened_legs)
            self.assertNotIn("MATIC", screened_legs)

            # $250 rejects 6-leg basket failing $10/leg min notional
            basket_250 = _call_first_available(
                sizing_mod,
                ("compute_allocation_plan", "size_position"),
                equity_usd=250.0,
                pair_id="6LEG-BASKET",
                legs=("BTC", "ETH", "SOL", "XRP", "ARB", "THIN"),
                specs=specs,
                per_leg_notional_usd=7.5,
            )
            self.assertIsInstance(basket_250, AllocationPlan)
            self.assertFalse(basket_250.allowed)

            # $250 accepts 2-leg SOL/XRP and quantizes XRP integer lot (szDecimals=0) on /exchange
            pair_250 = _call_first_available(
                sizing_mod,
                ("compute_allocation_plan", "size_position"),
                equity_usd=250.0,
                pair_id="SOL-XRP",
                legs=("SOL", "XRP"),
                specs=specs,
            )
            self.assertTrue(pair_250.allowed)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                signer=_ScenarioTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            _call_first_available(
                executor_mod,
                ("submit_validated_order", "place_quantized_order"),
                ex,
                coin="XRP",
                is_buy=True,
                px=0.954321,
                sz=15.9,
                tif="Gtc",
            )
            xrp_wire = [
                r["body"]["action"]["orders"][0]
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
            ][-1]
            self.assertEqual(xrp_wire["s"], "15")

            # Switch to $5,000 -> scale concurrently, then verify post-loss $5,000 -> $4,200 never escalates leverage
            srv.set_account_profile("acct_5000")
            rm = RiskManager()
            plan_5000 = _call_first_available(
                sizing_mod,
                ("compute_allocation_plan", "size_position"),
                equity_usd=5000.0,
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                specs=specs,
            )
            self.assertTrue(plan_5000.allowed)
            plan_4200 = _call_first_available(
                sizing_mod,
                ("compute_allocation_plan", "size_position"),
                equity_usd=4200.0,
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                specs=specs,
            )
            self.assertLessEqual(plan_4200.leverage, plan_5000.leverage)
            r_post_loss = rm.approve_entry(
                plan_4200,
                {"equity_usd": 4200.0, "peak_equity_usd": 5000.0, "prev_leverage": plan_5000.leverage},
            )
            self.assertIsInstance(r_post_loss, RiskCheckResult)
            self.assertTrue(r_post_loss.allowed)

            # Explicitly verify RiskManager REJECTS a post-loss martingale / escalated-leverage AllocationPlan at $4,200
            martingale_4200 = AllocationPlan(
                equity_usd=4200.0,
                pair_id="ETH-SOL",
                leg_notionals_usd=(-3500.0, 3500.0),
                leverage=max(float(plan_5000.leverage) + 1.0, 2.5),
                max_loss_usd=700.0,
                correlation_penalty=1.0,
                allowed=True,
                reject_reason="",
            )
            r_martingale = rm.approve_entry(
                martingale_4200,
                {
                    "equity_usd": 4200.0,
                    "peak_equity_usd": 5000.0,
                    "prior_equity_usd": 5000.0,
                    "prev_leverage": float(plan_5000.leverage),
                    "prior_leverage": float(plan_5000.leverage),
                    "recent_loss_streak": 1,
                    "is_averaging_down": True,
                },
            )
            self.assertIsInstance(r_martingale, RiskCheckResult)
            self.assertFalse(r_martingale.allowed)
            self.assertGreaterEqual(len(r_martingale.breaches), 1)

    def test_t4_s04_legging_failure_partial_fill_and_crash_recovery(self) -> None:
        """Scenario 4: Leg 1 partial fill (60%), Leg 2 429->500->reject, crash mid-unwind, cloid-idempotent recovery."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        PairExecutionState = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        executor_mod = harness.require_contract("execution.executor", milestone="M4")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        accounting_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")
        reconciler_mod = harness.require_contract("ledger.reconciler", milestone="M4")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")

        acct_250_addr = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            perp_meta, _ = info.meta_and_asset_ctxs()
            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
            ex = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250_addr,
                signer=_ScenarioTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            journal_path = ws / "state" / "recovery_journal.jsonl"
            state_path = ws / "state" / "exec_state.json"

            srv.inject_fault("http_429", retry_after="0.05", match_type="order", match_coin="ETH", remaining_calls=1)
            srv.inject_fault("http_500", match_type="order", match_coin="ETH", remaining_calls=2)
            srv.inject_fault("partial_fill", fill_ratio=0.6, match_type="order", match_coin="ETH", remaining_calls=3)
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=5)

            thesis = TradeThesis(
                thesis_id="th_s04",
                sleeve_id="S1_COINT",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.10, -2.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.5,
                time_stop_sec=3600,
                max_exposure_usd=500.0,
                expected_net_edge_bps=30.0,
                created_ts_ms=1701000000000,
            )

            _call_first_available(
                executor_mod,
                ("execute_with_simulated_crash", "run_until_unwind_interrupt"),
                ex,
                info,
                thesis,
                journal_path=journal_path,
                state_path=state_path,
                journal_module=journal_mod,
            )

            # Fresh executor instance recovers from persisted journal & state without duplicate cloids
            srv.clear_faults()
            ex_recovered = ExchangeClient(
                specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250_addr,
                signer=_ScenarioTestSigner(),
                transport=_mock_exchange_transport(srv),
            )
            rec_state = _call_first_available(
                executor_mod,
                ("recover_from_crash", "resume_persisted_execution"),
                ex_recovered,
                info,
                account_address=acct_250_addr,
                journal_path=journal_path,
                state_path=state_path,
                journal_module=journal_mod,
            )
            rec_final_state = rec_state["state"] if isinstance(rec_state, dict) else rec_state.state
            self.assertEqual(rec_final_state, PairExecutionState.FLAT)
            self.assertEqual(info.open_orders(acct_250_addr), [])

            # Verify real /exchange orders (ETH entry + reduce_only unwind), non-zero userFills, and unique cloids
            ex_order_reqs = [
                r
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
            ]
            accepted_ex_orders = [
                o
                for r in ex_order_reqs
                if r.get("status_code", r.get("status")) == 200
                for o in r["body"]["action"].get("orders", [])
            ]
            eth_id = specs.get_spec("ETH").asset_id
            eth_entry_orders = [o for o in accepted_ex_orders if o.get("a") == eth_id and not o.get("r")]
            self.assertEqual(
                len(eth_entry_orders),
                1,
                f"Expected exactly 1 accepted ETH entry order (no duplicate recovery entry), got {eth_entry_orders}",
            )
            self.assertTrue(
                any(o.get("a") == eth_id and o.get("r") is True for o in accepted_ex_orders),
                "Expected reduce_only=True ETH unwind order on /exchange",
            )
            submitted_cloids = [o["c"] for o in accepted_ex_orders if o.get("c")]
            self.assertGreaterEqual(len(submitted_cloids), 2)
            self.assertEqual(len(submitted_cloids), len(set(submitted_cloids)))
            retry_failed_eth_cloids = [
                o["c"]
                for r in ex_order_reqs
                if r.get("status_code", r.get("status")) in (429, 500)
                for o in r["body"]["action"].get("orders", [])
                if o.get("a") == eth_id and not o.get("r") and o.get("c")
            ]
            accepted_eth_entry_cloids = {
                o["c"]
                for o in accepted_ex_orders
                if o.get("a") == eth_id and not o.get("r") and o.get("c")
            }
            self.assertEqual(
                len(accepted_eth_entry_cloids),
                1,
                f"Expected exactly 1 accepted ETH entry cloid, got {accepted_eth_entry_cloids}",
            )
            for retry_cloid in retry_failed_eth_cloids:
                self.assertIn(
                    retry_cloid,
                    accepted_eth_entry_cloids,
                    "Transient 429/500 Leg 1 retries must reuse the same deterministic cloid",
                )
            fills = info.user_fills_by_time(acct_250_addr, 0)
            self.assertGreaterEqual(len(fills), 2, f"Expected ETH partial fill + unwind fills on acct_250, got {fills}")
            self.assertTrue(any(f.get("coin") == "ETH" for f in fills))
            self.assertTrue(_call_first_available(journal_mod, ("verify_journal_chain", "verify_chain"), journal_path))

            snap = _call_first_available(accounting_mod, ("replay_journal", "snapshot_from_journal"), journal_path)
            self.assertIsInstance(snap, LedgerSnapshot)
            self.assertAlmostEqual(snap.cash_usd + snap.unrealized_pnl_usd, snap.equity_usd, places=6)

            rec = _call_first_available(
                reconciler_mod,
                ("reconcile_against_exchange", "reconcile"),
                snap,
                info,
                account_address=acct_250_addr,
            )
            self.assertIsInstance(rec, ReconciliationReport)
            self.assertEqual(rec.status, "MATCH")

    def test_t4_s05_hourly_funding_flip_erosion_and_carry_isolation(self) -> None:
        """Scenario 5: >500-row funding pagination, Regime 3 funding flip (+8/-8 bps/hr), Sleeve 8 carry & breaker."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        InfoClient = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        stats_mod = harness.require_contract("research.stats", milestone="M2")
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        SleeveSignal = harness.require_contract("research.sleeves", "SleeveSignal", milestone="M2")
        backtest_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        BacktestTradeRecord = harness.require_contract("research.backtest_sim", "BacktestTradeRecord", milestone="M2")
        signals_mod = harness.require_contract("execution.signals", milestone="M4")
        TradeThesis = harness.require_contract("execution.signals", "TradeThesis", milestone="M4")
        accounting_mod = harness.require_contract("ledger.accounting", milestone="M4")
        LedgerSnapshot = harness.require_contract("ledger.accounting", "LedgerSnapshot", milestone="M4")
        self.assertIsNotNone(stats_mod)
        self.assertIsNotNone(TradeThesis)

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])
        base_ts_ms = int(regimes_fx["base_ts_ms"])

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("funding_page_limit", limit=500)
            info = InfoClient(base_url=srv.base_url)
            eth_fund = info.funding_history("ETH", base_ts_ms, paginate=True)
            sol_fund = info.funding_history("SOL", base_ts_ms, paginate=True)
            self.assertEqual(len(eth_fund), 540)
            self.assertEqual(len(sol_fund), 540)
            self.assertTrue(all(int(eth_fund[i]["time"]) < int(eth_fund[i + 1]["time"]) for i in range(539)))

            store = PitStore(ws / "data" / "pit_store.sqlite")
            t_reg3 = _seed_pit_store(store, regimes_fx, start_bar=0, end_bar=539)
            panel_reg3 = store.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_reg3)

            # Long ETH / Short SOL through funding_flip_carry (bars 420..539) suffers adverse funding bleed
            records = _call_first_available(
                backtest_mod,
                ("run_pair_backtest", "simulate_trades"),
                {c: bars[420:] for c, bars in panel_reg3.items()},
                specs=specs,
                forced_direction={"ETH": 1.0, "SOL": -1.0},
            )
            self.assertTrue(len(records) > 0)
            self.assertTrue(all(isinstance(r, BacktestTradeRecord) for r in records))
            self.assertLess(sum(r.funding_usd for r in records), 0.0)
            for r in records:
                self.assertAlmostEqual(
                    r.net_pnl_usd,
                    r.gross_pnl_usd - r.fee_usd + r.funding_usd - r.slippage_usd,
                    places=6,
                )

            # Sleeve 8 isolates funding carry separately from price spread
            s8_sig = _call_first_available(
                sleeves_mod,
                ("evaluate_funding_aware_sleeve", "run_sleeve_8"),
                {c: bars[420:] for c, bars in panel_reg3.items()},
            )
            self.assertIsInstance(s8_sig, SleeveSignal)

            # Adverse funding turns expected_net_edge_bps <= 0 -> TradeThesis suppresses carry-adverse entry
            # while carry-positive direction (Short ETH / Long SOL) remains permitted with positive net edge
            suppressed = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis"),
                pair_id="ETH-SOL",
                panel={c: bars[420:] for c, bars in panel_reg3.items()},
                specs=specs,
                forced_direction={"ETH": 1.0, "SOL": -1.0},
                expected_gross_edge_bps=12.0,
            )
            self.assertIsNone(suppressed)

            carry_pos = _call_first_available(
                signals_mod,
                ("build_trade_thesis", "generate_trade_thesis"),
                pair_id="ETH-SOL",
                panel={c: bars[420:] for c, bars in panel_reg3.items()},
                specs=specs,
                forced_direction={"ETH": -1.0, "SOL": 1.0},
                expected_gross_edge_bps=18.0,
                zscore_override=2.2,
            )
            self.assertIsInstance(carry_pos, TradeThesis)
            self.assertGreater(carry_pos.expected_net_edge_bps, 0.0)

            snap = _call_first_available(
                accounting_mod,
                ("snapshot_from_backtest_records", "ledger_from_trades"),
                records,
                initial_cash_usd=1000.0,
            )
            self.assertIsInstance(snap, LedgerSnapshot)
            self.assertAlmostEqual(snap.funding_net_usd, sum(r.funding_usd for r in records), places=6)

    def test_t4_s06_two_thirds_mm_cross_liq_vs_only_isolated_xten(self) -> None:
        """Scenario 6: 2/3 MM cross-margin backstop seizure vs onlyIsolated (XTEN) containment & ARB tiers."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        backtest_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")
        compounding_mod = harness.require_contract("portfolio.compounding", milestone="M3")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        RiskCheckResult = harness.require_contract("portfolio.risk_manager", "RiskCheckResult", milestone="M3")

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        accounts_fx = harness.load_fixture("hl_accounts.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])

        # Verify ARB tiered margin step-down & XTEN 1/(2*3) MMF directly on M1 MarginTable
        arb_tbl = specs.margin_table_for("ARB")
        self.assertEqual(arb_tbl.max_leverage_for_notional(1_000_000.0), 10)
        self.assertEqual(arb_tbl.max_leverage_for_notional(4_000_000.0), 5)
        xten_tbl = specs.margin_table_for("XTEN")
        self.assertAlmostEqual(xten_tbl.mmf_for_notional(1000.0), 1.0 / 6.0, places=6)

        # Evaluate all 3 margin zones & isolated containment in backtest_sim:
        # Zone 1: equity >= MM (acct_1000: equity 1000 >= MM 22.5 -> healthy, no liquidation)
        liq_healthy = _call_first_available(
            backtest_mod,
            ("evaluate_liquidation_state", "simulate_margin_liquidation"),
            clearinghouse_state=accounts_fx["acct_1000"]["clearinghouseState"],
            specs=specs,
        )
        self.assertFalse(bool(liq_healthy.get("book_liquidation", False)))
        self.assertFalse(bool(liq_healthy.get("backstop_liquidation", False)))
        self.assertFalse(bool(liq_healthy.get("seizes_all_cross", False)))

        # Zone 2: 2/3 MM <= equity < MM (MM=45.0 -> 2/3 MM=30.0; equity=36.0 -> book liquidation, NO cross seizure)
        zone2_state = copy.deepcopy(accounts_fx["acct_backstop_liq_cross"]["clearinghouseState"])
        zone2_state["marginSummary"]["accountValue"] = "36.0"
        zone2_state["crossMarginSummary"]["accountValue"] = "36.0"
        liq_book = _call_first_available(
            backtest_mod,
            ("evaluate_liquidation_state", "simulate_margin_liquidation"),
            clearinghouse_state=zone2_state,
            specs=specs,
        )
        self.assertTrue(bool(liq_book.get("book_liquidation", False)))
        self.assertFalse(bool(liq_book.get("backstop_liquidation", False)))
        self.assertFalse(bool(liq_book.get("seizes_all_cross", False)))

        # Zone 3: equity < 2/3 MM (equity 25.0 < 30.0 -> backstop cross seizure)
        liq_cross = _call_first_available(
            backtest_mod,
            ("evaluate_liquidation_state", "simulate_margin_liquidation"),
            clearinghouse_state=accounts_fx["acct_backstop_liq_cross"]["clearinghouseState"],
            specs=specs,
        )
        self.assertTrue(bool(liq_cross["backstop_liquidation"]))
        self.assertTrue(bool(liq_cross["seizes_all_cross"]))

        liq_iso = _call_first_available(
            backtest_mod,
            ("evaluate_liquidation_state", "simulate_margin_liquidation"),
            clearinghouse_state=accounts_fx["acct_backstop_liq_isolated"]["clearinghouseState"],
            specs=specs,
        )
        self.assertTrue(bool(liq_iso["isolated_liquidated"]))
        self.assertAlmostEqual(float(liq_iso["remaining_cross_equity_usd"]), 900.0, places=4)

        rm = RiskManager()
        healthy_plan = AllocationPlan(
            equity_usd=1000.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-150.0, 150.0),
            leverage=1.0,
            max_loss_usd=30.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_healthy = rm.approve_entry(
            healthy_plan,
            {"clearinghouse_state": accounts_fx["acct_1000"]["clearinghouseState"], "equity_usd": 1000.0},
        )
        self.assertIsInstance(r_healthy, RiskCheckResult)
        self.assertTrue(r_healthy.allowed)

        xten_plan = AllocationPlan(
            equity_usd=1000.0,
            pair_id="XTEN-SOL",
            leg_notionals_usd=(-100.0, 100.0),
            leverage=2.0,
            max_loss_usd=20.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_xten_cross = rm.approve_entry(
            xten_plan,
            {"equity_usd": 1000.0, "margin_mode": "cross", "specs": specs},
        )
        self.assertIsInstance(r_xten_cross, RiskCheckResult)
        self.assertFalse(r_xten_cross.allowed)

        backstop_plan = AllocationPlan(
            equity_usd=25.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(-20.0, 20.0),
            leverage=1.0,
            max_loss_usd=5.0,
            correlation_penalty=1.0,
            allowed=True,
            reject_reason="",
        )
        r_backstop = rm.approve_entry(
            backstop_plan,
            {"clearinghouse_state": accounts_fx["acct_backstop_liq_cross"]["clearinghouseState"], "equity_usd": 25.0},
        )
        self.assertFalse(r_backstop.allowed)

        # Invoke portfolio.compounding directly to verify ruin/drawdown distributions across capital tiers
        comp_res = _call_first_available(
            compounding_mod,
            ("simulate_compounding_scenarios", "run_compounding_scenarios"),
            starting_capitals=(250.0, 1000.0, 5000.0),
            horizon_days=90,
            seed=42,
        )
        for scenario in ("conservative", "base", "aggressive"):
            self.assertIn(scenario, comp_res)
            row_1k = comp_res[scenario][1000.0]
            self.assertTrue(math.isfinite(float(row_1k["terminal_median_usd"])))
            self.assertGreaterEqual(float(row_1k["ruin_probability"]), 0.0)
            self.assertLessEqual(float(row_1k["ruin_probability"]), 1.0)

    def test_t4_s07_end_to_end_zero_leakage_strategy_tournament(self) -> None:
        """Scenario 7: Full zero-leakage 9-sleeve tournament CLI & Gemini audit disclosure."""
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
        PitStore = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        universe_mod = harness.require_contract("research.universe", milestone="M2")
        validation_mod = harness.require_contract("research.validation", milestone="M2")
        ValidationReport = harness.require_contract("research.validation", "ValidationReport", milestone="M2")
        cli_path = harness.require_cli("run_tournament.py", milestone="M2")
        tour_doc = harness.require_artifact("docs/hyperliquid_rv/TOURNAMENT_REPORT.md", milestone="M2")
        gemini_doc = harness.require_artifact("docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md", milestone="M2")
        self.assertIsNotNone(ValidationReport)

        meta_fx = harness.load_fixture("hl_meta_universe.json")
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])

        with harness.isolated_workspace() as ws:
            db_path = ws / "data" / "pit_store.sqlite"
            store = PitStore(db_path)
            _seed_pit_store(store, regimes_fx, start_bar=0, end_bar=539)

            out_dir = ws / "state" / "tournament_out"
            proc = harness.run_cli(
                cli_path,
                ["--data-dir", str(ws / "data"), "--output-dir", str(out_dir)],
                cwd=ws,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            summary_files = list(out_dir.glob("*.json"))
            self.assertTrue(len(summary_files) >= 1)
            payload = json.loads(summary_files[0].read_text(encoding="utf-8"))
            self.assertTrue(bool(payload.get("pre_holdout_criteria_hash")))
            self.assertGreaterEqual(len(payload.get("sleeve_metrics", {})), 9)
            self.assertIn("spa_pvalue", payload)
            self.assertTrue(math.isfinite(float(payload["spa_pvalue"])))
            self.assertIn("dsr_scores", payload)
            self.assertGreaterEqual(len(payload["dsr_scores"]), 9)
            self.assertIn("pbo", payload)
            self.assertTrue(0.0 <= float(payload["pbo"]) <= 1.0)
            self.assertIn("holdout_passed", payload)
            self.assertIsInstance(payload["holdout_passed"], bool)
            self.assertIn("retained_sleeves", payload)
            self.assertIsInstance(payload["retained_sleeves"], list)
            self.assertNotIn("SPUR1-SPUR2", payload["retained_sleeves"])
            self.assertNotIn("SPUR1-SPUR2", payload.get("retained_pairs", []))

            # Verify SPUR1-SPUR2 rejection via universe screening & holdout gate
            t_cut = int(regimes_fx["candles"]["ETH"][299]["T"]) + 1
            cands = _call_first_available(
                universe_mod,
                ("discover_candidates", "screen_universe", "discover_pairs_and_baskets"),
                store,
                specs,
                as_of_ts_ms=t_cut,
            )
            spur_eligible = [c for c in cands if set(c.legs) == {"SPUR1", "SPUR2"} and c.eligible]
            self.assertEqual(spur_eligible, [], f"SPUR1-SPUR2 must not be eligible: {spur_eligible}")

            spur_rep = _call_first_available(
                validation_mod,
                ("evaluate_holdout_gates", "validate_tournament_results"),
                sleeve_returns={"SPUR1-SPUR2": [-0.002] * 60},
                baseline_returns=[0.0005] * 60,
                n_trials=50,
            )
            self.assertFalse(spur_rep.holdout_passed)
            self.assertNotIn("SPUR1-SPUR2", spur_rep.retained_sleeves)

            # Mutate future bars in a separate PitStore DB and verify lookahead invariance on run_tournament.py at t_cut
            clean_dir = ws / "data_clean"
            mut_dir = ws / "data_mut"
            store_clean = PitStore(clean_dir / "pit_store.sqlite")
            _seed_pit_store(store_clean, regimes_fx, start_bar=0, end_bar=539)
            store_mut = PitStore(mut_dir / "pit_store.sqlite")
            _seed_pit_store(store_mut, regimes_fx, start_bar=0, end_bar=539)
            fut_t = t_cut + _HOUR_MS
            store_mut.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": fut_t,
                        "T": fut_t + _HOUR_MS - 1,
                        "o": "99999.0",
                        "h": "99999.0",
                        "l": "99999.0",
                        "c": "99999.0",
                        "v": "99999999.0",
                        "n": 1000,
                        "bar_close_ts_ms": fut_t + _HOUR_MS,
                        "event_ts_ms": fut_t + _HOUR_MS,
                        "receipt_ts_ms": fut_t + _HOUR_MS + 10,
                    }
                ]
            )
            self.assertEqual(
                store_clean.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_cut),
                store_mut.query_bars(["ETH", "SOL"], "1h", as_of_ts_ms=t_cut),
            )
            out_clean = ws / "state" / "out_clean"
            out_mut = ws / "state" / "out_mut"
            proc_clean = harness.run_cli(
                cli_path,
                ["--data-dir", str(clean_dir), "--as-of-ts-ms", str(t_cut), "--output-dir", str(out_clean)],
                cwd=ws,
            )
            proc_mut = harness.run_cli(
                cli_path,
                ["--data-dir", str(mut_dir), "--as-of-ts-ms", str(t_cut), "--output-dir", str(out_mut)],
                cwd=ws,
            )
            self.assertEqual(proc_clean.returncode, 0, msg=proc_clean.stderr)
            self.assertEqual(proc_mut.returncode, 0, msg=proc_mut.stderr)
            clean_files = list(out_clean.glob("*.json"))
            mut_files = list(out_mut.glob("*.json"))
            self.assertTrue(len(clean_files) >= 1 and len(mut_files) >= 1)
            payload_clean = json.loads(clean_files[0].read_text(encoding="utf-8"))
            payload_mut = json.loads(mut_files[0].read_text(encoding="utf-8"))
            for k in ("pre_holdout_criteria_hash", "sleeve_metrics", "spa_pvalue", "pbo", "retained_sleeves"):
                self.assertEqual(payload_clean[k], payload_mut[k], f"Lookahead leak detected in tournament {k!r}")

        gemini_txt = gemini_doc.read_text(encoding="utf-8").lower()
        self.assertIn("share.gemini.google/k6bazetmleeu", gemini_txt)
        self.assertTrue("inaccessible" in gemini_txt or "auth" in gemini_txt)
        tour_txt = tour_doc.read_text(encoding="utf-8")
        self.assertTrue(len(tour_txt.strip()) > 200)

    def test_t4_s08_bounded_testnet_and_mainnet_shadow_soak_telemetry(self) -> None:
        """Scenario 8: Bounded soak min-observation gating, discrepancy telemetry & zero mainnet /exchange."""
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        MAINNET_API_URL = harness.require_contract("exchange.client", "MAINNET_API_URL", milestone="M1")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")
        ReconciliationReport = harness.require_contract("ledger.reconciler", "ReconciliationReport", milestone="M4")
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        self.assertIsNotNone(ReconciliationReport)

        engine_callables = [
            name
            for name in dir(engine_mod)
            if not name.startswith("_") and callable(getattr(engine_mod, name))
        ]
        self.assertGreaterEqual(len(engine_callables), 1)
        telemetry = _call_first_available(
            monitor_mod,
            ("compute_discrepancy_telemetry", "build_discrepancy_telemetry"),
            theoretical_pnl_usd=10.0,
            simulated_pnl_usd=4.0,
            testnet_pnl_usd=-2.0,
            observations_count=20,
        )
        sim_vs_theo = float(
            telemetry["simulated_vs_theoretical_usd"]
            if isinstance(telemetry, dict)
            else telemetry.simulated_vs_theoretical_usd
        )
        self.assertAlmostEqual(sim_vs_theo, -6.0, places=6)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            # Phase 1: premature stop (< min_observations) marks INCOMPLETE with <= 2 observations
            inc_json = ws / "state" / "soak_incomplete.json"
            proc_inc = harness.run_cli(
                soak_cli,
                [
                    "--mock-url",
                    srv.base_url,
                    "--max-observations",
                    "2",
                    "--min-observations",
                    "20",
                    "--output-json",
                    str(inc_json),
                ],
                cwd=ws,
            )
            self.assertEqual(proc_inc.returncode, 0, msg=proc_inc.stderr)
            inc_data = json.loads(inc_json.read_text(encoding="utf-8"))
            self.assertEqual(str(inc_data.get("status", "")).upper(), "INCOMPLETE")
            inc_obs = inc_data.get("observations_count", inc_data.get("observations"))
            self.assertIsInstance(inc_obs, (int, float))
            self.assertNotIsInstance(inc_obs, bool)
            self.assertLess(inc_obs, 20)
            self.assertLessEqual(inc_obs, 2)

            # Phase 2: complete soak with partial_fill & transient 429 fault
            srv.reset()
            srv.inject_fault("http_429", retry_after="0.05", remaining_calls=1)
            srv.inject_fault("partial_fill", fill_ratio=0.5, match_type="order", remaining_calls=2)
            ok_json = ws / "state" / "soak_complete.json"
            proc_ok = harness.run_cli(
                soak_cli,
                [
                    "--mock-url",
                    srv.base_url,
                    "--max-observations",
                    "25",
                    "--min-observations",
                    "20",
                    "--output-json",
                    str(ok_json),
                ],
                cwd=ws,
            )
            self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stderr)
            ok_data = json.loads(ok_json.read_text(encoding="utf-8"))
            self.assertEqual(str(ok_data.get("status", "")).upper(), "COMPLETE")
            _assert_numeric_soak_telemetry(self, ok_data, min_observations=20)

            info_reqs = [r for r in srv.requests if r["path"].rstrip("/") == "/info"]
            ex_reqs = [r for r in srv.requests if r["path"].rstrip("/") == "/exchange"]
            self.assertGreaterEqual(len(info_reqs), 1, "Expected /info requests during bounded soak")
            self.assertGreaterEqual(len(ex_reqs), 1, "Expected testnet /exchange requests during bounded soak")
            self.assertEqual(int(ok_data.get("mainnet_exchange_calls", 0)), 0)
            self.assertNotIn(f"{MAINNET_API_URL.rstrip('/')}/exchange", json.dumps(ok_data).lower())
            cfg = load_config(cfg_path)
            self.assertFalse(cfg.live_trading_enabled)
            self.assertTrue(cfg.networks["mainnet"].read_only)

    def test_t4_s09_operational_readiness_audit_gate_and_live_safety_lock(self) -> None:
        """Scenario 9: ops_cli (replay/reconcile/halt), Audit Report, 17-pt Report, Live Lock & PermissionGate."""
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        ops_cli = harness.require_cli("ops_cli.py", milestone="M4")
        audit_doc = harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        runbook_doc = harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")
        final_doc = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        PermissionGate = harness.require_contract("src.paa_os.permissions", "PermissionGate", milestone="M1")

        pm_dir = REPO_ROOT / "data" / "polymarket"
        pm_existed = pm_dir.exists()
        pm_snapshot = sorted(str(p.relative_to(pm_dir)) for p in pm_dir.rglob("*")) if pm_existed else []

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            p_status = harness.run_cli(ops_cli, ["status", "--mock-url", srv.base_url], cwd=ws)
            self.assertEqual(p_status.returncode, 0, msg=p_status.stderr)

            # Seed a valid SHA-256 hash-chained journal and verify ops_cli replay succeeds on valid & fails on tampered
            valid_journal = ws / "state" / "s09_valid_journal.jsonl"
            journal = _call_first_available(journal_mod, ("HashChainedJournal", "EventJournal"), valid_journal)
            try:
                journal.append({"type": "DEPOSIT", "amount_usd": 1000.0})
                journal.append({"type": "FILL", "fill_id": "s09-1", "coin": "ETH", "side": "B", "sz": 0.25, "px": 2000.0, "fee_usd": 0.075, "realized_pnl_usd": 0.0})
            except TypeError:
                journal.append("DEPOSIT", {"amount_usd": 1000.0})
                journal.append("FILL", {"fill_id": "s09-1", "coin": "ETH", "side": "B", "sz": 0.25, "px": 2000.0, "fee_usd": 0.075, "realized_pnl_usd": 0.0})

            p_replay_ok = harness.run_cli(
                ops_cli,
                ["replay", "--journal", str(valid_journal), "--state-dir", str(ws / "state")],
                cwd=ws,
            )
            self.assertEqual(p_replay_ok.returncode, 0, msg=p_replay_ok.stderr)

            tampered_journal = ws / "state" / "s09_tampered_journal.jsonl"
            j_lines = valid_journal.read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(j_lines), 2)
            j_lines[1] = j_lines[1].replace("2000.0", "2000.1", 1) if "2000.0" in j_lines[1] else j_lines[1] + " "
            tampered_journal.write_text("\n".join(j_lines) + "\n", encoding="utf-8")
            p_replay_bad = harness.run_cli(
                ops_cli,
                ["replay", "--journal", str(tampered_journal), "--state-dir", str(ws / "state")],
                cwd=ws,
            )
            self.assertNotEqual(p_replay_bad.returncode, 0, "Tampered journal replay must fail non-zero")

            reqs_before_ok = len(srv.requests)
            p_rec_ok = harness.run_cli(ops_cli, ["reconcile", "--mock-url", srv.base_url], cwd=ws)
            self.assertEqual(p_rec_ok.returncode, 0, msg=p_rec_ok.stderr)
            self.assertGreater(len(srv.requests), reqs_before_ok, "ops_cli reconcile must query MockHyperliquidServer")

            reqs_before_bad = len(srv.requests)
            srv.set_account_profile("acct_reconcile_mismatch")
            p_rec_bad = harness.run_cli(ops_cli, ["reconcile", "--mock-url", srv.base_url], cwd=ws)
            self.assertGreater(len(srv.requests), reqs_before_bad, "ops_cli reconcile mismatch must query MockHyperliquidServer")
            self.assertIn("CRITICAL_MISMATCH", (p_rec_bad.stdout + p_rec_bad.stderr).upper())

            srv.set_account_profile("acct_1000")
            p_halt = harness.run_cli(ops_cli, ["emergency-halt", "--mock-url", srv.base_url], cwd=ws)
            self.assertEqual(p_halt.returncode, 0, msg=p_halt.stderr)
            acct_1000_addr = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
            req = urllib.request.Request(
                srv.info_url,
                data=json.dumps({"type": "openOrders", "user": acct_1000_addr}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                self.assertEqual(json.loads(resp.read().decode("utf-8")), [])

        cfg = load_config(cfg_path)
        self.assertFalse(cfg.live_trading_enabled)
        self.assertTrue(cfg.require_explicit_mainnet_authorization)
        self.assertTrue(cfg.networks["mainnet"].read_only)

        audit_txt = audit_doc.read_text(encoding="utf-8")
        _assert_audit_report_clean(self, audit_txt)

        runbook_txt = runbook_doc.read_text(encoding="utf-8").lower()
        for kw in ("startup", "monitor", "halt", "rollback", "recover"):
            self.assertIn(kw, runbook_txt)

        report_txt = final_doc.read_text(encoding="utf-8")
        _assert_17_point_report_valid(self, report_txt)

        # PermissionGate check across src/hyperliquid_rv and tests/hyperliquid_rv
        files_to_check: list[str] = []
        diff_lines: list[str] = []
        for root_dir in (REPO_ROOT / "src" / "hyperliquid_rv", REPO_ROOT / "tests" / "hyperliquid_rv"):
            if not root_dir.exists():
                continue
            for p in sorted(root_dir.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    rel = p.relative_to(REPO_ROOT).as_posix()
                    files_to_check.append(rel)
                    if p.suffix in {".py", ".json", ".md"}:
                        for ln in p.read_text(encoding="utf-8").splitlines():
                            diff_lines.append("+" + ln)
        ok, violations = PermissionGate().inspect_candidate_diff(files_to_check, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected hyperliquid_rv files: {violations}")
        self.assertEqual(violations, [])

        # Zero Polymarket interference
        self.assertEqual(pm_dir.exists(), pm_existed)
        if pm_existed:
            pm_after = sorted(str(p.relative_to(pm_dir)) for p in pm_dir.rglob("*"))
            self.assertEqual(pm_snapshot, pm_after)


if __name__ == "__main__":
    unittest.main()
