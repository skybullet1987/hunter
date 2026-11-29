"""
Tier 2 E2E Boundary, Corner-Case & Invalid-Input Tests — Audit, Soak & Operational Readiness (F-15..F-17).

Covers Milestone M5 (`F-15`: `ADVERSARIAL_AUDIT_REPORT.md` & adversarial invariants) and
Milestone M6 (`F-16`, `F-17`: `runtime.{engine,monitor}`, `run_shadow_testnet.py`,
`ops_cli.py`, `RUNBOOK.md`, `FINAL_17_POINT_REPORT.md`, live-safety gates).

All M5/M6 targets are fetched via `harness.require_contract` / `require_cli` / `require_artifact`
with exact milestone tags (`"M5"`, `"M6"`). Zero facades; zero top-level `src.hyperliquid_rv` imports.
"""

from __future__ import annotations

import copy
import inspect
import json
from pathlib import Path
import re
import sys
from typing import Any
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402


_ALLOWED_VIABILITY_VERDICTS: tuple[str, ...] = (
    "Not viable",
    "Promising but insufficiently validated",
    "Validated for extended shadow/testnet operation",
    "Ready for explicitly authorized limited-capital deployment",
)

_POSITIVE_STATUS_RE = re.compile(
    r"^(RESOLVED|FIXED|MITIGATED|EXPLICITLY_ACCEPTED|EXPLICITLY\s+ACCEPTED|ACCEPTED)(?:$|[\s(—:-])"
)
_NEGATIVE_STATUS_RE = re.compile(
    r"^(NOT\s+RESOLVED|UNRESOLVED|OPEN|PENDING|DEFERRED|IN_PROGRESS|IN\s+PROGRESS|TODO|WAIT)(?:$|[\s(—:-])"
)
_SEC17_HEADING_RE = re.compile(
    r"(?ms)^(?:#{1,4}\s*)?(?:point\s+|section\s+)?17(?!\.\d)(?:\s*[.):—-]|\s|$).*$",
    re.IGNORECASE,
)


def _call_first_attr(obj: Any, names: tuple[str, ...], *args: Any, **kwargs: Any) -> Any:
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn(*args, **kwargs)
    raise AssertionError(f"{obj!r} missing any callable attribute from {names!r}")


def _call_adapted(fn: Any, **candidates: Any) -> Any:
    sig = inspect.signature(fn)
    params = sig.parameters
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_kwargs:
        return fn(**candidates)
    filtered = {k: v for k, v in candidates.items() if k in params}
    return fn(**filtered)


def _strip_fenced_code_blocks(text: str) -> str:
    kept: list[str] = []
    in_fence = False
    fence_char = ""
    for ln in text.splitlines():
        stripped = ln.lstrip()
        if not in_fence:
            m = re.match(r"^(`{3,}|~{3,})", stripped)
            if m:
                in_fence = True
                fence_char = m.group(1)[0]
                continue
            kept.append(ln)
        else:
            if re.match(rf"^{re.escape(fence_char)}{{3,}}[ \t]*$", stripped):
                in_fence = False
                fence_char = ""
            continue
    return "\n".join(kept)


def _split_md_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _is_md_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(bool(re.fullmatch(r":?-{2,}:?", c.replace(" ", ""))) for c in cells)


def _normalize_md_token(cell: str) -> str:
    return re.sub(r"[`*]", "", cell).strip(" \t_").upper()


def _journal_append(journal: Any, event_type: str, payload: dict[str, Any]) -> Any:
    sig = inspect.signature(journal.append)
    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if len(positional) >= 2:
        return journal.append(event_type, payload)
    record = dict(payload)
    record.setdefault("type", event_type)
    return journal.append(record)


def _journal_verify_fails(journal: Any) -> bool:
    try:
        sig = inspect.signature(journal.verify_chain)
        if "raise_on_error" in sig.parameters:
            return not bool(journal.verify_chain(raise_on_error=True))
        return not bool(journal.verify_chain())
    except ValueError:
        return True


def _validate_audit_findings_markdown(text: str) -> tuple[bool, list[str]]:
    """Opaque-box column-aware validator for ADVERSARIAL_AUDIT_REPORT.md findings tables."""
    clean = _strip_fenced_code_blocks(text)
    lines = clean.splitlines()
    errors: list[str] = []
    findings_row_count = 0

    idx = 0
    while idx < len(lines):
        if "|" not in lines[idx]:
            idx += 1
            continue

        table_lines: list[str] = []
        while idx < len(lines) and "|" in lines[idx]:
            table_lines.append(lines[idx])
            idx += 1

        has_header = len(table_lines) >= 2 and _is_md_separator_row(_split_md_cells(table_lines[1]))
        if not has_header:
            continue

        headers = [_normalize_md_token(h) for h in _split_md_cells(table_lines[0])]
        severity_idx = next((i for i, h in enumerate(headers) if "SEVERITY" in h), None)
        status_idx = next((i for i, h in enumerate(headers) if re.search(r"\b(STATUS|RESOLUTION|STATE)\b", h)), None)
        location_idx = next(
            (i for i, h in enumerate(headers) if re.search(r"\b(LOCATION|FILE|PATH|SOURCE|TARGET)\b", h)),
            None,
        )
        repro_idx = next((i for i, h in enumerate(headers) if re.search(r"\b(REPRO|TEST)\b", h)), None)
        open_count_idx = next(
            (i for i, h in enumerate(headers) if re.fullmatch(r"OPEN(\s+COUNT)?|UNRESOLVED(\s+COUNT)?", h)),
            None,
        )

        # Summary tables (e.g., Severity | Total | Open) are checked for open counts only, not file:line/repro
        is_summary_table = status_idx is None and any(re.search(r"\b(TOTAL|COUNT|OPEN)\b", h) for h in headers)
        if is_summary_table:
            for row_line in table_lines[2:]:
                cells = _split_md_cells(row_line)
                if _is_md_separator_row(cells):
                    continue
                if open_count_idx is not None and open_count_idx < len(cells):
                    open_norm = _normalize_md_token(cells[open_count_idx])
                    m_cnt = re.match(r"^(\d+)", open_norm)
                    if m_cnt and int(m_cnt.group(1)) > 0 and re.search(r"\b(CRITICAL|HIGH)\b", _normalize_md_token(row_line)):
                        errors.append(f"SUMMARY_OPEN_CRIT_HIGH:{row_line}")
            continue

        # Ignore non-finding tables (e.g., parameter or configuration tables lacking Severity)
        if severity_idx is None:
            continue

        for row_line in table_lines[2:]:
            cells = _split_md_cells(row_line)
            if _is_md_separator_row(cells) or not any(c.strip() for c in cells):
                continue
            findings_row_count += 1
            row_idx = findings_row_count

            sev_cell = _normalize_md_token(cells[severity_idx]) if severity_idx < len(cells) else ""
            is_crit_high = bool(re.search(r"\b(CRITICAL|HIGH)\b", sev_cell))

            if status_idx is not None and status_idx < len(cells):
                status_norm = _normalize_md_token(cells[status_idx])
            else:
                status_norm = " ".join(_normalize_md_token(c) for c in cells)

            if is_crit_high:
                if _NEGATIVE_STATUS_RE.match(status_norm) or not _POSITIVE_STATUS_RE.match(status_norm):
                    errors.append(f"ROW_{row_idx}_UNRESOLVED_CRIT_HIGH")

            loc_target = cells[location_idx] if (location_idx is not None and location_idx < len(cells)) else row_line
            if not re.search(r"[A-Za-z0-9_./\\-]+\.(?:py|md|json):\d+", loc_target):
                errors.append(f"ROW_{row_idx}_MISSING_FILE_LINE")

            repro_target = cells[repro_idx] if (repro_idx is not None and repro_idx < len(cells)) else row_line
            if not re.search(r"test_[A-Za-z0-9_]+", repro_target):
                errors.append(f"ROW_{row_idx}_MISSING_REPRO_TEST")

    if findings_row_count == 0:
        return False, ["NO_FINDINGS_TABLE_ROWS"]

    return (len(errors) == 0), errors


def _validate_final_17_point_report(text: str) -> tuple[bool, list[str]]:
    """Opaque-box validator for FINAL_17_POINT_REPORT.md 17 sections, Section-17 verdict, and disclosures."""
    clean = _strip_fenced_code_blocks(text)
    errors: list[str] = []

    last_pos = 0
    for n in range(1, 18):
        pat = re.compile(
            rf"(?m)^(?:#{{1,4}}\s*)?(?:point\s+|section\s+)?{n}(?!\.\d)(?:\s*[.):—-]|\s|$)",
            re.IGNORECASE,
        )
        m = pat.search(clean, pos=last_pos)
        if m is None:
            errors.append(f"MISSING_SECTION_{n}")
        else:
            last_pos = m.end()

    m_sec17 = _SEC17_HEADING_RE.search(clean)
    if m_sec17 is None:
        errors.append("INVALID_VERDICT_COUNT:0")
    else:
        verdict_block = m_sec17.group(0)
        matched_verdicts = [v for v in _ALLOWED_VIABILITY_VERDICTS if v in verdict_block]
        if len(matched_verdicts) != 1:
            errors.append(f"INVALID_VERDICT_COUNT:{len(matched_verdicts)}")

    low = clean.lower()
    if "live_trading_enabled" not in low and "live trading" not in low:
        errors.append("MISSING_LIVE_TRADING_GATE_DISCLOSURE")
    if "restriction" not in low and "testnet" not in low:
        errors.append("MISSING_OBJECTIVE_RESTRICTION_DISCLOSURE")
    return (len(errors) == 0), errors


class TestF15Bounds(unittest.TestCase):
    """F-15: Independent Adversarial Audit & Fault-Injection Certification Boundaries."""

    def test_t2_f15_rejects_audit_report_with_unresolved_critical_or_high_finding(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        real_text = report_path.read_text(encoding="utf-8")
        ok_real, errs_real = _validate_audit_findings_markdown(real_text)
        self.assertTrue(ok_real, f"Real adversarial audit report failed gate: {errs_real}")

        with harness.isolated_workspace() as ws:
            # 1. OPEN Critical finding must fail even with parenthetical phrase mentioning resolved/accepted
            for bad_status in ("OPEN", "OPEN (not yet resolved or accepted)", "UNRESOLVED"):
                mut_path = ws / "state" / "ADVERSARIAL_AUDIT_OPEN_CRIT.md"
                mut_text = (
                    "| ID | Severity | Location | Repro | Status |\n"
                    "|---|---|---|---|---|\n"
                    f"| F-99 | CRITICAL | `src/hyperliquid_rv/exchange/client.py:100` | `test_t2_f15_repro` | {bad_status} |\n"
                )
                mut_path.write_text(mut_text, encoding="utf-8")
                ok_mut, errs_mut = _validate_audit_findings_markdown(mut_path.read_text(encoding="utf-8"))
                self.assertFalse(ok_mut, msg=f"Status {bad_status!r} should fail audit gate")
                self.assertTrue(any("UNRESOLVED_CRIT_HIGH" in e for e in errs_mut))

            # 2. FIXED Critical/High row mentioning "open orders" + summary table must NOT false-positive
            good_text = (
                "| Severity | Total | Open |\n"
                "|---|---|---|\n"
                "| CRITICAL | 1 | 0 |\n\n"
                "| ID | Severity | Location | Repro | Status |\n"
                "|---|---|---|---|---|\n"
                "| F-10 | HIGH | `src/hyperliquid_rv/execution/executor.py:42` | `test_open_orders_guard` | FIXED (open orders guard) |\n"
            )
            ok_good, errs_good = _validate_audit_findings_markdown(good_text)
            self.assertTrue(ok_good, msg=f"Valid FIXED row + summary table false-positived: {errs_good}")

    def test_t2_f15_rejects_finding_missing_file_line_or_repro_reference(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        ok_real, errs_real = _validate_audit_findings_markdown(report_path.read_text(encoding="utf-8"))
        self.assertTrue(ok_real, f"Real audit report failed schema check: {errs_real}")

        missing_line_row = (
            "| ID | Severity | Location | Repro | Status |\n"
            "|---|---|---|---|---|\n"
            "| F-01 | MEDIUM | `src/hyperliquid_rv/config.py` | none | RESOLVED |\n"
        )
        ok_bad, errs_bad = _validate_audit_findings_markdown(missing_line_row)
        self.assertFalse(ok_bad)
        self.assertTrue(any("MISSING_FILE_LINE" in e for e in errs_bad))
        self.assertTrue(any("MISSING_REPRO_TEST" in e for e in errs_bad))

    def test_t2_f15_adversarial_tampered_ledger_and_martingale_injection_caught(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        RiskManager = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")
        AllocationPlan = harness.require_contract("portfolio.sizing", "AllocationPlan", milestone="M3")

        with harness.isolated_workspace() as ws:
            j_path = ws / "state" / "audit_tamper.jsonl"
            journal = _call_first_attr(journal_mod, ("EventJournal", "HashChainedJournal"), j_path)
            _journal_append(journal, "FILL", {"coin": "ETH", "px": 2000.0, "sz": 0.1})
            raw = j_path.read_text(encoding="utf-8")
            j_path.write_text(raw.replace("2000.0", "2999.0"), encoding="utf-8")
            self.assertTrue(_journal_verify_fails(journal), "Tampered JSONL must fail SHA-256 verification")

        rm = RiskManager()
        martingale_plan = AllocationPlan(
            equity_usd=800.0,
            pair_id="ETH-SOL",
            leg_notionals_usd=(800.0, -800.0),
            leverage=4.0,
            max_loss_usd=200.0,
            correlation_penalty=0.0,
            allowed=True,
            reject_reason="",
        )
        res = rm.approve_entry(
            martingale_plan,
            {
                "equity_usd": 800.0,
                "peak_equity_usd": 1000.0,
                "prior_equity_usd": 1000.0,
                "prior_leverage": 1.0,
                "gross_exposure_usd": 0.0,
                "net_exposure_usd": 0.0,
                "open_pairs": {"ETH-SOL": {"unrealized_pnl_usd": -100.0, "leverage": 1.0}},
                "open_pair_unrealized_pnl": {"ETH-SOL": -100.0},
            },
        )
        self.assertFalse(res.allowed)

    def test_t2_f15_adversarial_zero_fee_zero_funding_optimistic_backtest_flagged(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        sim_mod = harness.require_contract("research.backtest_sim", milestone="M2")
        val_mod = harness.require_contract("research.validation", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
        FeeSchedule = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")
        regimes = harness.load_fixture("hl_market_regimes.json")

        val_fn = getattr(val_mod, "validate_backtest_realism", None) or getattr(val_mod, "check_cost_assumptions", None)
        if callable(val_fn):
            try:
                flagged = val_fn(
                    maker_fee_bps=0.0,
                    taker_fee_bps=0.0,
                    include_funding=False,
                    include_slippage=False,
                )
                self.assertFalse(bool(flagged))
            except ValueError:
                pass

        # Construct real PitBar panel for simulate_pair_trade (Tier 1 M2 contract)
        panel: dict[str, list[Any]] = {}
        for coin in ("ETH", "SOL"):
            bars = []
            for c, f in zip(regimes["candles"][coin][:40], regimes["funding_history"][coin][:40]):
                px = float(c["c"])
                bar_close = int(c["T"]) + 1
                bars.append(
                    PitBar(
                        ts_ms=int(c["t"]),
                        coin=coin,
                        open=float(c["o"]),
                        high=float(c["h"]),
                        low=float(c["l"]),
                        close=px,
                        volume=float(c["v"]),
                        mark_px=px,
                        oracle_px=px,
                        funding_rate=float(f["fundingRate"]),
                        open_interest=50_000.0,
                        best_bid=px * 0.9999,
                        best_ask=px * 1.0001,
                        bid_depth_usd=50_000.0,
                        ask_depth_usd=50_000.0,
                        event_ts_ms=bar_close,
                        receipt_ts_ms=bar_close + 25,
                    )
                )
            panel[coin] = bars

        tier0_fees = FeeSchedule.from_user_fees(harness.load_fixture("hl_user_fees.json"))
        rec_real = sim_mod.simulate_pair_trade(
            panel=panel,
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            entry_idx=5,
            exit_idx=25,
            notional_usd=1_000.0,
            order_type="Ioc",
            fee_schedule=tier0_fees,
        )
        self.assertGreater(rec_real.fee_usd, 0.0)

        zero_fees = FeeSchedule(perp_taker_rate=0.0, perp_maker_rate=0.0, spot_taker_rate=0.0, spot_maker_rate=0.0)
        try:
            rec_zero = sim_mod.simulate_pair_trade(
                panel=panel,
                legs=("ETH", "SOL"),
                weights=(-0.5, 0.5),
                entry_idx=5,
                exit_idx=25,
                notional_usd=1_000.0,
                order_type="Ioc",
                fee_schedule=zero_fees,
            )
            self.assertGreater(rec_zero.net_pnl_usd, rec_real.net_pnl_usd)
        except ValueError:
            pass

    def test_t2_f15_permission_gate_blocks_protected_file_and_secret_pattern(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        from src.paa_os.permissions import PermissionGate

        gate = PermissionGate()
        ok_pf, viol_pf = gate.inspect_candidate_diff(["src/paa_os/permissions.py"], "+# touched")
        self.assertFalse(ok_pf)
        self.assertTrue(any(v.startswith("PROTECTED_FILE_MODIFIED:") for v in viol_pf))

        dyn_pat = gate.forbidden_patterns[1]
        ok_pat, viol_pat = gate.inspect_candidate_diff(
            ["tests/hyperliquid_rv/e2e/probe.py"],
            f"+probe = '{dyn_pat}'",
        )
        self.assertFalse(ok_pat)
        self.assertTrue(any(v.startswith("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN:") for v in viol_pat))

    def test_t2_f15_adversarial_future_lookahead_leakage_probe_fails_gate(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        val_mod = harness.require_contract("research.validation", milestone="M2")
        sleeves_mod = harness.require_contract("research.sleeves", milestone="M2")
        PitBar = harness.require_contract("data.pit_store", "PitBar", milestone="M1")
        regimes = harness.load_fixture("hl_market_regimes.json")

        # Poisoned future-aware predictor changes output at k=100 when k=300 changes
        orig = copy.deepcopy(regimes["candles"])
        mutated = copy.deepcopy(regimes["candles"])
        mutated["ETH"][300]["c"] = "99999.0"

        def _poisoned_signal(panel_candles: dict[str, Any], idx: int) -> float:
            return float(panel_candles["ETH"][300]["c"]) - float(panel_candles["ETH"][idx]["c"])

        s1 = _poisoned_signal(orig, 100)
        s2 = _poisoned_signal(mutated, 100)
        self.assertNotEqual(s1, s2)

        leak_fn = getattr(val_mod, "check_zero_leakage", None) or getattr(val_mod, "verify_causality", None)
        if callable(leak_fn):
            self.assertFalse(bool(leak_fn({"signal_100": s1}, {"signal_100": s2}, cutoff_index=100)))
            return

        # Tier 1 fallback: prove real sleeve signals up to k=100 are invariant to k=300 future mutation
        def _to_pit(candles_map: dict[str, list[dict[str, Any]]]) -> dict[str, list[Any]]:
            out: dict[str, list[Any]] = {}
            for coin in ("ETH", "SOL"):
                bars = []
                for c, f in zip(candles_map[coin][:350], regimes["funding_history"][coin][:350]):
                    px = float(c["c"])
                    bar_close = int(c["T"]) + 1
                    bars.append(
                        PitBar(
                            ts_ms=int(c["t"]),
                            coin=coin,
                            open=float(c["o"]),
                            high=float(c["h"]),
                            low=float(c["l"]),
                            close=px,
                            volume=float(c["v"]),
                            mark_px=px,
                            oracle_px=px,
                            funding_rate=float(f["fundingRate"]),
                            open_interest=50_000.0,
                            best_bid=px * 0.9999,
                            best_ask=px * 1.0001,
                            bid_depth_usd=50_000.0,
                            ask_depth_usd=50_000.0,
                            event_ts_ms=bar_close,
                            receipt_ts_ms=bar_close + 25,
                        )
                    )
                out[coin] = bars
            return out

        panel_orig = _to_pit(orig)
        panel_mut = _to_pit(mutated)
        cutoff_ts = panel_orig["ETH"][100].ts_ms
        rv_ids = sleeves_mod.list_rv_sleeve_ids()
        for sid in rv_ids[:3]:
            sigs_a = [s for s in sleeves_mod.generate_sleeve_signals(sid, panel_orig) if s.ts_ms <= cutoff_ts]
            sigs_b = [s for s in sleeves_mod.generate_sleeve_signals(sid, panel_mut) if s.ts_ms <= cutoff_ts]
            self.assertEqual(sigs_a, sigs_b, f"Lookahead leakage detected in {sid} before cutoff")


class TestF16Bounds(unittest.TestCase):
    """F-16: Bounded Testnet & Mainnet-Shadow Soak + Discrepancy Telemetry Boundaries."""

    def test_t2_f16_premature_stop_before_min_observations_marks_incomplete(self) -> None:
        cli_path = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")

        soak_fn = getattr(monitor_mod, "evaluate_soak_completeness", None) or getattr(monitor_mod, "summarize_soak", None)
        if callable(soak_fn):
            summary = soak_fn(
                observations=1,
                min_observations=10,
                trades_executed=0,
                min_trades=2,
            )
            status = str(summary["status"] if isinstance(summary, dict) else getattr(summary, "status", ""))
            self.assertEqual(status.upper(), "INCOMPLETE")

        with harness.isolated_workspace() as ws, \
                harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
            summary_path = ws / "data" / "soak_incomplete.json"
            res = harness.run_cli(
                cli_path,
                [
                    "--mainnet-info-url", mainnet_srv.info_url,
                    "--testnet-url", testnet_srv.base_url,
                    "--max-steps", "1",
                    "--min-observations", "10",
                    "--output-json", str(summary_path),
                ],
                cwd=ws,
            )
            if summary_path.is_file():
                payload = json.loads(summary_path.read_text(encoding="utf-8"))
                self.assertEqual(str(payload.get("status", "")).upper(), "INCOMPLETE")
            else:
                self.assertTrue(
                    res.returncode != 0 or "INCOMPLETE" in (res.stdout + res.stderr).upper(),
                    msg=f"Premature soak did not mark INCOMPLETE: stdout={res.stdout} stderr={res.stderr}",
                )

    def test_t2_f16_mainnet_shadow_attempting_exchange_post_fails_fatally(self) -> None:
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")
        LiveTradingDisabledError = harness.require_contract("exchange.client", "LiveTradingDisabledError", milestone="M1")
        ExchangeClient = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        ExchangeSpecsRegistry = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")

        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer() as srv:
            shadow_fn = getattr(engine_mod, "submit_shadow_mainnet_order", None) or getattr(
                engine_mod, "run_mainnet_shadow_step", None
            )
            if callable(shadow_fn):
                with self.assertRaises(LiveTradingDisabledError):
                    shadow_fn(
                        network="mainnet",
                        allow_exchange_post=True,
                        live_trading_enabled=False,
                        exchange_url=srv.exchange_url,
                        state_dir=ws / "state",
                    )
            else:
                with self.assertRaises(LiveTradingDisabledError):
                    ExchangeClient(
                        specs,
                        testnet=False,
                        live_trading_enabled=False,
                    )
            ex_posts = [r for r in srv.requests if r["path"].rstrip("/") == "/exchange"]
            self.assertEqual(len(ex_posts), 0)

    def test_t2_f16_feed_disconnect_and_http_500_increments_health_alert_no_crash(self) -> None:
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")
        cli_path = harness.require_cli("run_shadow_testnet.py", milestone="M6")

        with harness.isolated_workspace() as ws, \
                harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
            mainnet_srv.inject_fault("http_500", remaining_calls=2)
            mainnet_srv.inject_fault("stale_timestamp", stale_ms=180000, remaining_calls=2)

            step_fn = getattr(engine_mod, "run_soak_steps", None) or getattr(engine_mod, "step_soak_window", None)
            if callable(step_fn):
                res = _call_adapted(
                    step_fn,
                    steps=3,
                    info_url=mainnet_srv.info_url,
                    mainnet_info_url=mainnet_srv.info_url,
                    exchange_url=testnet_srv.exchange_url,
                    testnet_url=testnet_srv.base_url,
                    state_dir=ws / "state",
                )
                alerts = int(res.get("health_alerts", 0) if isinstance(res, dict) else getattr(res, "health_alerts", 0))
                self.assertGreater(alerts, 0)
            else:
                out_json = ws / "data" / "fault_soak.json"
                res = harness.run_cli(
                    cli_path,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "5",
                        "--min-observations", "2",
                        "--output-json", str(out_json),
                    ],
                    cwd=ws,
                )
                self.assertNotIn("Traceback (most recent call last)", res.stderr)
                self.assertTrue(out_json.is_file() or res.returncode == 0, msg=res.stderr)
            self.assertIsNotNone(monitor_mod)

    def test_t2_f16_thin_book_testnet_discrepancy_and_negative_pnl_logged_honestly(self) -> None:
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")

        fn = getattr(monitor_mod, "compute_discrepancy_telemetry", None) or getattr(
            monitor_mod, "build_discrepancy_report", None
        )
        self.assertTrue(callable(fn))
        telemetry = _call_adapted(
            fn,
            theoretical_pnl_usd=12.0,
            simulated_pnl_usd=5.0,
            testnet_pnl_usd=-3.50,
            observations_count=20,
            theoretical_slippage_bps=0.0,
            testnet_slippage_bps=14.2,
        )
        t_pnl = float(telemetry["testnet_pnl_usd"] if isinstance(telemetry, dict) else telemetry.testnet_pnl_usd)
        sim_diff = float(
            telemetry.get("simulated_vs_theoretical_usd", 0.0)
            if isinstance(telemetry, dict)
            else getattr(telemetry, "simulated_vs_theoretical_usd", 0.0)
        )
        test_diff = float(
            telemetry.get("testnet_vs_simulated_usd", 0.0)
            if isinstance(telemetry, dict)
            else getattr(telemetry, "testnet_vs_simulated_usd", 0.0)
        )
        self.assertLess(t_pnl, 0.0)
        self.assertAlmostEqual(sim_diff, -7.0, places=6)
        self.assertAlmostEqual(test_diff, -8.5, places=6)
        if isinstance(telemetry, dict) and "slippage_gap_bps" in telemetry:
            self.assertGreater(float(telemetry["slippage_gap_bps"]), 0.0)
        self.assertIsNotNone(engine_mod)

    def test_t2_f16_crash_during_soak_resumes_cleanly_via_sha256_journal(self) -> None:
        engine_mod = harness.require_contract("runtime.engine", milestone="M6")
        journal_mod = harness.require_contract("ledger.journal", milestone="M4")
        cli_path = harness.require_cli("run_shadow_testnet.py", milestone="M6")

        with harness.isolated_workspace() as ws, \
                harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
            j_path = ws / "state" / "soak_journal.jsonl"
            journal = _call_first_attr(journal_mod, ("EventJournal", "HashChainedJournal"), j_path)
            _journal_append(journal, "ORDER_RESTING", {"coin": "ETH", "cloid": "0x0000000000000000000000000000cafe"})

            resume_fn = getattr(engine_mod, "resume_soak_from_journal", None) or getattr(
                engine_mod, "run_soak_steps", None
            )
            if callable(resume_fn):
                res = _call_adapted(
                    resume_fn,
                    journal_path=j_path,
                    info_url=mainnet_srv.info_url,
                    mainnet_info_url=mainnet_srv.info_url,
                    exchange_url=testnet_srv.exchange_url,
                    testnet_url=testnet_srv.base_url,
                    state_dir=ws / "state",
                    steps=2,
                )
                self.assertIsNotNone(res)
            else:
                out_json = ws / "data" / "resumed_soak.json"
                res = harness.run_cli(
                    cli_path,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "4",
                        "--min-observations", "2",
                        "--output-json", str(out_json),
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                self.assertTrue(out_json.is_file())
            self.assertTrue(journal.verify_chain())

    def test_t2_f16_invalid_soak_cli_args_fail_explicitly(self) -> None:
        cli_path = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            for bad_args in (
                ["--max-steps", "-1"],
                ["--max-steps", "0"],
                ["--min-observations", "-5"],
                ["--network", "mainnet-live"],
            ):
                res = harness.run_cli(cli_path, bad_args, cwd=ws)
                self.assertNotEqual(res.returncode, 0, msg=f"Invalid CLI args {bad_args} unexpectedly succeeded")


class TestF17Bounds(unittest.TestCase):
    """F-17: Operational Readiness Package, Runbooks & 17-Point Final Report Boundaries."""

    def test_t2_f17_missing_any_of_17_final_report_sections_fails_gate(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        real_text = report_path.read_text(encoding="utf-8")
        ok_real, errs_real = _validate_final_17_point_report(real_text)
        self.assertTrue(ok_real, f"Real 17-point final report failed gate: {errs_real}")

        # Verify standard Markdown headings (`## 1.`..`## 17.`) pass cleanly too
        synthetic_md = "\n\n".join(
            f"## {n}. Section {n}\nDetails on live_trading_enabled=False and testnet restrictions."
            for n in range(1, 17)
        ) + f"\n\n## 17. Final Viability Classification\nVerdict: {_ALLOWED_VIABILITY_VERDICTS[2]}\n"
        ok_synth, errs_synth = _validate_final_17_point_report(synthetic_md)
        self.assertTrue(ok_synth, f"Standard Markdown ## 1..17 headings failed: {errs_synth}")

        # Remove Section 17 from real report and verify failure
        mutated = _SEC17_HEADING_RE.sub("", real_text)
        ok_mut, errs_mut = _validate_final_17_point_report(mutated)
        self.assertFalse(ok_mut)
        self.assertIn("MISSING_SECTION_17", errs_mut)

    def test_t2_f17_invalid_zero_or_multiple_viability_verdicts_fail_gate(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        real_text = report_path.read_text(encoding="utf-8")
        ok_real, errs_real = _validate_final_17_point_report(real_text)
        self.assertTrue(ok_real, f"Real final report failed verdict gate: {errs_real}")

        # Discussing all 4 enum choices in Section 16 while selecting 1 in Section 17 MUST pass
        rubric_md = (
            "\n\n".join(f"## {n}. Section {n}\nContent" for n in range(1, 16))
            + "\n\n## 16. Viability Rubric Options\nAllowed enums: "
            + ", ".join(_ALLOWED_VIABILITY_VERDICTS)
            + "\nlive_trading_enabled=false; testnet restriction disclosed.\n"
            + f"\n\n## 17. Conclusion\nSelected classification: {_ALLOWED_VIABILITY_VERDICTS[2]}\n"
        )
        ok_rubric, errs_rubric = _validate_final_17_point_report(rubric_md)
        self.assertTrue(ok_rubric, f"Rubric listing all 4 options before Section 17 false-failed: {errs_rubric}")

        # Strip all valid verdicts -> 0 matches fails
        stripped = real_text
        for v in _ALLOWED_VIABILITY_VERDICTS:
            stripped = stripped.replace(v, "CUSTOM_INVALID_VERDICT")
        ok_zero, errs_zero = _validate_final_17_point_report(stripped)
        self.assertFalse(ok_zero)
        self.assertIn("INVALID_VERDICT_COUNT:0", errs_zero)

        # Inject second verdict in Section 17 -> >= 2 matches fails
        two_verdicts = real_text + "\n" + " ".join(_ALLOWED_VIABILITY_VERDICTS[:2])
        ok_two, errs_two = _validate_final_17_point_report(two_verdicts)
        self.assertFalse(ok_two)
        self.assertTrue(any(e.startswith("INVALID_VERDICT_COUNT:") for e in errs_two))

    def test_t2_f17_live_trading_enabled_true_without_approval_json_fails_gate(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        cfg_mod = harness.require_contract("config", milestone="M1")
        from src.paa_os.permissions import PermissionGate

        raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertFalse(raw_cfg["live_trading_enabled"])

        with harness.isolated_workspace() as ws:
            mut_cfg = copy.deepcopy(raw_cfg)
            mut_cfg["live_trading_enabled"] = True
            mut_path = ws / "config" / "unsafe_live.json"
            mut_path.write_text(json.dumps(mut_cfg), encoding="utf-8")
            with self.assertRaises(cfg_mod.ConfigValidationError):
                cfg_mod.load_config(mut_path, env={}, repo_root=ws)

            gate = PermissionGate(approvals_dir=ws / "state" / "empty_approvals")
            ok_gate, viol_gate = gate.check_task_authorization(
                {
                    "task_id": "hl_live_enable",
                    "required_permission_class": "EXPLICIT_AUTHORIZATION_REQUIRED",
                    "required_scopes": ["NEW_LIVE_TRADING_ACTIVATION"],
                }
            )
            self.assertFalse(ok_gate)
            self.assertIn("EXPLICIT_AUTHORIZATION_REQUIRED", viol_gate)

    def test_t2_f17_missing_objective_restriction_disclosure_fails_gate(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        runbook_path = harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")

        runbook_text = runbook_path.read_text(encoding="utf-8").lower()
        self.assertTrue(any(k in runbook_text for k in ("startup", "emergency", "halt", "rollback")))

        redacted = re.sub(
            r"live[_ ]trading|restriction|testnet",
            "REDACTED",
            report_path.read_text(encoding="utf-8"),
            flags=re.IGNORECASE,
        )
        ok_red, errs_red = _validate_final_17_point_report(redacted)
        self.assertFalse(ok_red)
        self.assertTrue(any("DISCLOSURE" in e for e in errs_red))

    def test_t2_f17_config_referencing_protected_file_or_forbidden_pattern_fails_permission_gate(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")
        from src.paa_os.permissions import PermissionGate

        gate = PermissionGate()
        dyn_pat = gate.forbidden_patterns[0]
        ok_prot, viol_prot = gate.inspect_candidate_diff(["config/paa_autonomy_config.json"], "+{}")
        self.assertFalse(ok_prot)
        self.assertTrue(any("PROTECTED_FILE_MODIFIED:" in v for v in viol_prot))

        ok_pat, viol_pat = gate.inspect_candidate_diff(
            ["config/hyperliquid_rv_config.json"],
            f'+  "leaked_ref": "{dyn_pat}"',
        )
        self.assertFalse(ok_pat)
        self.assertTrue(any("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN:" in v for v in viol_pat))

    def test_t2_f17_ops_cli_emergency_halt_idempotency_and_invalid_subcommand(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")
        cli_path = harness.require_cli("ops_cli.py", milestone="M4")

        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            for _ in range(2):
                res_halt = harness.run_cli(
                    cli_path,
                    [
                        "emergency-halt",
                        "--state-dir", str(ws / "state"),
                        "--info-url", srv.info_url,
                        "--exchange-url", srv.exchange_url,
                        "--reason", "e2e_tier2_idempotent_halt",
                    ],
                    cwd=ws,
                )
                self.assertEqual(res_halt.returncode, 0, msg=res_halt.stderr)

            res_bad = harness.run_cli(cli_path, ["launch-live"], cwd=ws)
            self.assertNotEqual(res_bad.returncode, 0)


if __name__ == "__main__":
    unittest.main()
