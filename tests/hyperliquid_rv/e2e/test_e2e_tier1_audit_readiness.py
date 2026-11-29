"""
Tier 1 Opaque-Box E2E Tests: Adversarial Audit, Bounded Soak & Operational Readiness (F-15..F-17).

Milestones:
- F-15: M5 (max dependency <= M5)
- F-16, F-17: M6 (max dependency <= M6)
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

R7_VIABILITY_ENUMS = (
    "Not viable",
    "Promising but insufficiently validated",
    "Validated for extended shadow/testnet operation",
    "Ready for explicitly authorized limited-capital deployment",
)

_POSITIVE_STATUS_RE = re.compile(r"^(RESOLVED|FIXED|MITIGATED|EXPLICITLY_ACCEPTED|ACCEPTED)(?:$|[\s(—:-])")
_NEGATIVE_STATUS_RE = re.compile(r"\b(NOT\s+RESOLVED|UNRESOLVED|OPEN|PENDING|DEFERRED|IN_PROGRESS|IN\s+PROGRESS|TODO|WAIT)\b")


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


class TestTier1F15AdversarialAudit(unittest.TestCase):
    """Tier 1 happy-path tests for F-15: Independent Adversarial Audit & Comprehensive Suites."""

    def _read_audit_report(self) -> str:
        path = harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")
        return path.read_text(encoding="utf-8")

    def test_f15_audit_report_findings_table_schema(self) -> None:
        text = self._read_audit_report()
        self.assertGreaterEqual(len(text), 1000)
        self.assertRegex(text, r"(?i)severity")
        self.assertRegex(text, r"(?i)(status|resolution)")
        self.assertRegex(text, r"src/hyperliquid_rv/[a-zA-Z0-9_./]+\.py:\d+")
        self.assertRegex(text, r"(?i)(test_[a-zA-Z0-9_]+|repro)")

    def test_f15_all_critical_and_high_resolved_or_accepted(self) -> None:
        text = _strip_fenced_code_blocks(self._read_audit_report())
        lines = text.splitlines()

        zero_neg_count_re = re.compile(
            r"\b(?:0|NO|ZERO)\s+(?:OPEN|UNRESOLVED|PENDING)(?:\s*/\s*(?:OPEN|UNRESOLVED|PENDING))*\b",
            re.IGNORECASE,
        )
        open_order_re = re.compile(r"\bOPEN\s+ORDERS?\b(?!-)", re.IGNORECASE)
        excluded_id_prefixes = r"F|R|AC|D|M|PCL|SHA|EIP|HIP|HTTP|HTTPS|ERC|UTF|ISO|RFC|TLS|AES|BIP"
        explicit_finding_id_re = re.compile(
            rf"^(?:#{{1,6}}\s+|[-*+]\s+|\d+(?:\.\d+)*\.?\s+)?(?:\[)?"
            rf"(?!(?:{excluded_id_prefixes})-\d+\b)[A-Z]{{1,5}}-\d+\b(?:\])?"
            rf"(?:\s*[:—-]|\s+\[|\s+(?:CRITICAL|HIGH)\b|\s*\([^)]*\)\s*[—:-])"
            rf"|^(?:#{{1,6}}\s+|[-*+]\s+|\d+(?:\.\d+)*\.?\s+)?Finding(?:\s+ID)?(?:\s*[:#]\s*|\s+)"
            rf"(?!(?:{excluded_id_prefixes})-\d+\b)[A-Z]{{1,5}}-\d+\b"
        )

        def _strip_benign_open_terms(val: str) -> str:
            return open_order_re.sub("", zero_neg_count_re.sub("", val))

        def _is_open_count_header(header_norm: str) -> bool:
            cleaned = _strip_benign_open_terms(header_norm)
            if re.search(r"\b(?:NOT|NO\s+LONGER|NON)\s*[-\s]?\s*(?:OPEN|UNRESOLVED|PENDING|UNACCEPTED)\b", cleaned):
                return False
            return bool(re.search(r"\b(?:OPEN|UNRESOLVED|PENDING|UNACCEPTED)\b", cleaned))

        idx = 0
        while idx < len(lines):
            line = lines[idx]
            if "|" in line:
                table_lines: list[str] = []
                while idx < len(lines) and "|" in lines[idx]:
                    table_lines.append(lines[idx])
                    idx += 1

                has_header = len(table_lines) >= 2 and _is_md_separator_row(_split_md_cells(table_lines[1]))
                if has_header:
                    headers = [_normalize_md_token(h) for h in _split_md_cells(table_lines[0])]
                    severity_idx = next((i for i, h in enumerate(headers) if "SEVERITY" in h), None)
                    status_idx = next((i for i, h in enumerate(headers) if re.search(r"\b(STATUS|RESOLUTION|STATE)\b", h)), None)
                    open_count_indices = [i for i, h in enumerate(headers) if _is_open_count_header(h)]
                    is_summary_table = status_idx is None and (
                        bool(open_count_indices)
                        or any(re.search(r"\b(TOTAL|COUNT|OPEN|UNRESOLVED|PENDING|UNACCEPTED)\b", h) for h in headers)
                    )
                    body_rows = table_lines[2:]
                else:
                    severity_idx = None
                    status_idx = None
                    open_count_indices = []
                    is_summary_table = False
                    body_rows = table_lines

                for row_line in body_rows:
                    cells = _split_md_cells(row_line)
                    if _is_md_separator_row(cells) or (not has_header and re.search(r"\bSEVERITY\b", row_line, re.IGNORECASE)):
                        continue
                    if is_summary_table:
                        sev_target_sum = cells[severity_idx] if (severity_idx is not None and severity_idx < len(cells)) else row_line
                        has_crit_high_sum = bool(re.search(r"\b(CRITICAL|HIGH)\b", _normalize_md_token(sev_target_sum)))
                        if open_count_indices:
                            if has_crit_high_sum:
                                for col_idx in open_count_indices:
                                    if col_idx >= len(cells):
                                        continue
                                    open_norm = _normalize_md_token(cells[col_idx])
                                    m_cnt = re.match(r"^(\d+)", open_norm)
                                    if m_cnt and int(m_cnt.group(1)) > 0:
                                        self.fail(f"Summary table reports open Critical/High findings: {row_line}")
                                    sanitized_open = _strip_benign_open_terms(open_norm)
                                    if _NEGATIVE_STATUS_RE.search(sanitized_open) or re.search(r"\b(YES|TRUE)\b", sanitized_open):
                                        self.fail(f"Summary table reports open Critical/High findings: {row_line}")
                        elif has_crit_high_sum:
                            for cell in cells:
                                cn_sanitized = _strip_benign_open_terms(_normalize_md_token(cell))
                                if _NEGATIVE_STATUS_RE.search(cn_sanitized):
                                    self.fail(f"Unresolved Critical/High finding in summary-style table: {row_line}")
                        continue

                    sev_target = cells[severity_idx] if (severity_idx is not None and severity_idx < len(cells)) else row_line
                    if not re.search(r"\b(CRITICAL|HIGH)\b", _normalize_md_token(sev_target)):
                        continue

                    if status_idx is not None and status_idx < len(cells):
                        status_norm = _normalize_md_token(cells[status_idx])
                        status_sanitized = _strip_benign_open_terms(status_norm)
                        self.assertIsNone(
                            _NEGATIVE_STATUS_RE.search(status_sanitized),
                            msg=f"Unresolved Critical/High finding row: {row_line}",
                        )
                        self.assertRegex(
                            status_norm,
                            _POSITIVE_STATUS_RE,
                            msg=f"Critical/High finding lacks positive Status cell ({cells[status_idx]!r}): {row_line}",
                        )
                    else:
                        cell_norms = [_normalize_md_token(c) for c in cells]
                        self.assertFalse(
                            any(_NEGATIVE_STATUS_RE.search(_strip_benign_open_terms(cn)) for cn in cell_norms),
                            msg=f"Unresolved Critical/High finding row: {row_line}",
                        )
                        self.assertTrue(
                            any(_POSITIVE_STATUS_RE.match(cn) for cn in cell_norms),
                            msg=f"Critical/High finding row missing positive status cell: {row_line}",
                        )
                continue

            stripped = line.strip()
            if stripped:
                ln_norm = re.sub(r"[`*]", "", stripped)
                has_sev = bool(re.search(r"\b(CRITICAL|HIGH)\b(?!-[A-Za-z])", ln_norm, re.IGNORECASE))
                is_negated_summary = bool(
                    re.search(
                        r"\b(?:no|zero|0)\s+(?:open\s+|unresolved\s+|pending\s+)?(?:critical|high)(?:\s*(?:or|and|/)\s*(?:critical|high))?\s+(?:finding|issue|item)s?\b",
                        ln_norm,
                        re.IGNORECASE,
                    )
                )
                is_heading_above_table = False
                if re.match(r"^#{1,6}\s+", ln_norm):
                    for nxt_line in lines[idx + 1 :]:
                        nxt_s = nxt_line.strip()
                        if not nxt_s:
                            continue
                        if re.match(r"^#{1,6}\s+", nxt_s):
                            break
                        if "|" in nxt_s:
                            is_heading_above_table = True
                            break
                has_explicit_finding_id = bool(explicit_finding_id_re.search(ln_norm))
                has_explicit_marker = has_explicit_finding_id or bool(
                    re.search(
                        r"\[(?:CRITICAL|HIGH)\]"
                        r"|\b(?:CRITICAL|HIGH)\s+Finding\b"
                        r"|Severity\s*:\s*(?:CRITICAL|HIGH)\b"
                        r"|Status\s*:\s*\S"
                        r"|^(?:(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+)(?:\d+\.\s*)?)?(?:CRITICAL|HIGH)(?!-[A-Za-z])\s*[:—-]",
                        ln_norm,
                        re.IGNORECASE,
                    )
                )
                ln_for_neg = _strip_benign_open_terms(ln_norm)
                has_unresolved_kw = bool(_NEGATIVE_STATUS_RE.search(ln_for_neg.upper()))
                suppress_table_heading = (
                    is_heading_above_table
                    and not has_unresolved_kw
                    and not has_explicit_finding_id
                    and not re.search(
                        r"\[(?:CRITICAL|HIGH)\]|\b(?:CRITICAL|HIGH)\s+Finding\b",
                        ln_norm,
                        re.IGNORECASE,
                    )
                )
                is_finding_decl = (
                    has_sev
                    and not is_negated_summary
                    and not suppress_table_heading
                    and (has_explicit_marker or has_unresolved_kw)
                )
                if is_finding_decl:
                    block_parts = [ln_norm]
                    look = idx + 1
                    while look < len(lines) and len(block_parts) < 4:
                        nxt = lines[look].strip()
                        if not nxt or "|" in nxt or re.match(r"^(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+)", nxt):
                            break
                        block_parts.append(re.sub(r"[`*]", "", nxt))
                        look += 1
                    block = " ".join(block_parts).upper()
                    block_for_neg = _strip_benign_open_terms(block)
                    if _NEGATIVE_STATUS_RE.search(block_for_neg):
                        self.fail(f"Unresolved non-table Critical/High finding: {block}")
                    self.assertRegex(
                        block,
                        r"(?<!\bNOT\s)\b(RESOLVED|FIXED|MITIGATED|EXPLICITLY_ACCEPTED|ACCEPTED)\b",
                        msg=f"Non-table Critical/High finding lacks positive resolution status: {block}",
                    )
            idx += 1

    def test_f15_audit_covers_required_r6_domains(self) -> None:
        text = self._read_audit_report().lower()
        required_topics = (
            r"cointegration",
            r"regime",
            r"(directional|beta)",
            r"(overfit|leakage)",
            r"(fill|slippage)",
            r"funding",
            r"(spread|blowout)",
            r"liquidity",
            r"liquidation",
            r"legging",
            r"(accounting|sizing)",
            r"(api|rate)",
            r"recovery",
        )
        for pat in required_topics:
            self.assertRegex(text, pat, msg=f"Missing R6 audit topic matching {pat}")

    def test_f15_adversarial_and_replay_suite_passes(self) -> None:
        suite_path = harness.require_artifact("tests/hyperliquid_rv/test_adversarial_and_replay.py", milestone="M5")
        with harness.isolated_workspace() as ws:
            res = harness.run_cli(suite_path, ["-v"], cwd=ws, timeout=120.0)
            self.assertEqual(res.returncode, 0, msg=f"Adversarial suite failed:\n{res.stdout}\n{res.stderr}")

    def test_f15_permission_gate_and_polymarket_isolation(self) -> None:
        from src.paa_os.permissions import PermissionGate

        harness.require_artifact("docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md", milestone="M5")

        pm_dir = harness.REPO_ROOT / "data" / "polymarket"
        pm_before = sorted(p.name for p in pm_dir.iterdir()) if pm_dir.exists() else None

        checked_files: list[str] = []
        diff_lines: list[str] = []
        for root_rel in ("src/hyperliquid_rv", "scripts/hyperliquid_rv", "docs/hyperliquid_rv", "tests/hyperliquid_rv"):
            base = harness.REPO_ROOT / root_rel
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    rel = p.relative_to(harness.REPO_ROOT).as_posix()
                    checked_files.append(rel)
                    if p.suffix in {".py", ".json", ".md"}:
                        for ln in p.read_text(encoding="utf-8").splitlines():
                            diff_lines.append("+" + ln)

        ok, violations = PermissionGate().inspect_candidate_diff(checked_files, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected hyperliquid_rv deliverables: {violations}")
        self.assertEqual(violations, [])

        if pm_before is not None:
            self.assertEqual(sorted(p.name for p in pm_dir.iterdir()), pm_before)


class TestTier1F16SoakTelemetry(unittest.TestCase):
    """Tier 1 happy-path tests for F-16: Bounded Testnet & Mainnet-Shadow Soak + Discrepancy Telemetry."""

    def test_f16_dual_mainnet_shadow_and_testnet_soak_completes(self) -> None:
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                    harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
                summary_path = ws / "data" / "soak_summary.json"
                res = harness.run_cli(
                    soak_cli,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "12",
                        "--min-observations", "10",
                        "--output-json", str(summary_path),
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                self.assertTrue(summary_path.is_file())

    def test_f16_soak_meets_min_observation_and_trade_count(self) -> None:
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                    harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
                summary_path = ws / "data" / "soak_summary.json"
                res = harness.run_cli(
                    soak_cli,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "15",
                        "--min-observations", "10",
                        "--output-json", str(summary_path),
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                self.assertGreaterEqual(summary["observations_count"], 10)
                if "trades_count" in summary or "trade_count" in summary:
                    trade_cnt = summary.get("trades_count", summary.get("trade_count", 0))
                    self.assertGreaterEqual(trade_cnt, 1)
                self.assertEqual(summary["status"], "COMPLETE")

    def test_f16_emits_three_way_discrepancy_telemetry(self) -> None:
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                    harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
                summary_path = ws / "data" / "soak_summary.json"
                res = harness.run_cli(
                    soak_cli,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "12",
                        "--min-observations", "10",
                        "--output-json", str(summary_path),
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                for key in ("theoretical", "simulated", "testnet", "discrepancies"):
                    self.assertIn(key, summary)

    def test_f16_preserves_negative_pnl_faithfully(self) -> None:
        monitor_mod = harness.require_contract("runtime.monitor", milestone="M6")
        telemetry = monitor_mod.compute_discrepancy_telemetry(
            theoretical_pnl_usd=12.0,
            simulated_pnl_usd=-4.5,
            testnet_pnl_usd=-9.25,
            observations_count=20,
        )
        self.assertLess(telemetry["simulated_pnl_usd"], 0.0)
        self.assertLess(telemetry["testnet_pnl_usd"], 0.0)
        self.assertAlmostEqual(telemetry["simulated_vs_theoretical_usd"], -16.5, places=6)
        self.assertAlmostEqual(telemetry["testnet_vs_simulated_usd"], -4.75, places=6)

    def test_f16_zero_live_mainnet_exchange_calls(self) -> None:
        soak_cli = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                    harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
                summary_path = ws / "data" / "soak_summary.json"
                res = harness.run_cli(
                    soak_cli,
                    [
                        "--mainnet-info-url", mainnet_srv.info_url,
                        "--testnet-url", testnet_srv.base_url,
                        "--max-steps", "10",
                        "--min-observations", "8",
                        "--output-json", str(summary_path),
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                self.assertGreaterEqual(len(mainnet_srv.requests), 1)
                self.assertTrue(all(r["path"].rstrip("/") == "/info" for r in mainnet_srv.requests))


class TestTier1F17OperationalReadiness(unittest.TestCase):
    """Tier 1 happy-path tests for F-17: Operational Readiness Package, Runbooks & 17-Point Final Report."""

    def test_f17_runbook_covers_startup_monitoring_halt_rollback_recovery(self) -> None:
        runbook_path = harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6")
        text = runbook_path.read_text(encoding="utf-8").lower()
        self.assertGreaterEqual(len(text), 800)
        for topic in ("startup", "monitor", "halt", "rollback", "recovery"):
            self.assertIn(topic, text)

    def test_f17_final_17_point_report_all_sections_and_disclosures(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        raw_text = report_path.read_text(encoding="utf-8")
        self.assertGreaterEqual(len(raw_text), 2000)
        text = _strip_fenced_code_blocks(raw_text)

        last_pos = -1
        for num in range(1, 18):
            pattern = re.compile(rf"(?m)^#{{1,3}}\s+(?:Point\s+|Section\s+)?{num}(?!\.\d)(?:\s*[.:)—-]|\s|$)")
            m = pattern.search(text, pos=max(0, last_pos))
            self.assertIsNotNone(m, f"Missing or out-of-order 17-point section #{num} in FINAL_17_POINT_REPORT.md")
            last_pos = m.end()

        self.assertRegex(text.lower(), r"(restriction|constraint|live trading.*(disabled|gated off)|jurisdiction)")

    def test_f17_final_report_single_exact_r7_viability_enum(self) -> None:
        report_path = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        text = _strip_fenced_code_blocks(report_path.read_text(encoding="utf-8"))
        m_sec17 = re.search(r"(?ms)^#{1,3}\s+(?:Point\s+|Section\s+)?17(?!\.\d)(?:\s*[.:)—-]|\s|$).*$", text)
        self.assertIsNotNone(m_sec17, "Missing section 17 conclusion in FINAL_17_POINT_REPORT.md")
        verdict_block = m_sec17.group(0)
        matched = [enum for enum in R7_VIABILITY_ENUMS if enum in verdict_block]
        self.assertEqual(
            len(matched),
            1,
            f"Section 17 must select exactly ONE R7 viability classification, found: {matched}",
        )

    def test_f17_verified_config_locks_live_trading_disabled(self) -> None:
        harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        load_config = harness.require_contract("config", "load_config", milestone="M1")

        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertFalse(raw["live_trading_enabled"])
        self.assertTrue(raw["require_explicit_mainnet_authorization"])
        self.assertTrue(raw["networks"]["mainnet"]["read_only"])

        with harness.isolated_workspace():
            cfg = load_config(cfg_path, repo_root=harness.REPO_ROOT)
            self.assertFalse(cfg.live_trading_enabled)
            self.assertTrue(cfg.networks["mainnet"].read_only)

    def test_f17_ops_cli_emergency_halt_cancels_orders_and_halts(self) -> None:
        ops_cli = harness.require_cli("ops_cli.py", milestone="M6")
        with harness.isolated_workspace() as ws:
            with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
                res = harness.run_cli(
                    ops_cli,
                    [
                        "emergency-halt",
                        "--info-url", srv.info_url,
                        "--exchange-url", srv.exchange_url,
                        "--state-dir", str(ws / "state"),
                        "--reason", "e2e_tier1_halt",
                    ],
                    cwd=ws,
                )
                self.assertEqual(res.returncode, 0, msg=res.stderr)
                ex_reqs = [r for r in srv.requests if r["path"].rstrip("/") == "/exchange"]
                self.assertGreaterEqual(len(ex_reqs), 1)


if __name__ == "__main__":
    unittest.main()
