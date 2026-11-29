"""Pure-stdlib unit and integration tests for M4 F-14 ledger, reconciliation, runtime & ops CLI."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.exchange.client import LiveTradingDisabledError  # noqa: E402
from src.hyperliquid_rv.ledger import (  # noqa: E402
    AccountingLedger,
    EventJournal,
    LedgerSnapshot,
    ReconciliationReport,
    reconcile_against_exchange,
    reconcile_cash_and_positions,
    reconcile_with_exchange,
    seed_and_replay_sample_journal,
    snapshot_from_backtest_records,
    verify_equity_conservation,
    verify_journal_chain,
)
from src.hyperliquid_rv.locks import CrossPlatformFileLock, FileLockBusyError  # noqa: E402
from src.hyperliquid_rv.research.backtest_sim import BacktestTradeRecord  # noqa: E402
from src.hyperliquid_rv.runtime import (  # noqa: E402
    compute_discrepancy_telemetry,
    evaluate_soak_completeness,
    perform_reconcile,
    run_soak_steps,
    submit_shadow_mainnet_order,
)
from tests.hyperliquid_rv.e2e import harness  # noqa: E402


class TestF14JournalAndAccounting(unittest.TestCase):
    def test_journal_dual_append_tamper_and_truncation_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            j_path = Path(tmp) / "journal.jsonl"
            journal = EventJournal(j_path)
            e1 = journal.append({"type": "DEPOSIT", "amount_usd": 1000.0, "ts_ms": 1700002800000})
            e2 = journal.append("FILL", {"fill_id": "f1", "coin": "ETH", "side": "B", "sz": 0.25, "px": 2000.0, "fee_usd": 0.075})
            self.assertEqual(e2["prev_hash"], e1["entry_hash"])
            self.assertEqual(len(e2["entry_hash"]), 64)
            self.assertTrue(journal.verify_chain())
            self.assertTrue(verify_journal_chain(j_path))

            # Non-finite values must be rejected before writing
            with self.assertRaises(ValueError):
                journal.append({"type": "FILL", "px": float("nan")})

            # Single-character tamper fails verification
            tampered = Path(tmp) / "tampered.jsonl"
            lines = j_path.read_text(encoding="utf-8").splitlines()
            lines[1] = lines[1].replace("2000.0", "2000.1")
            tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertFalse(verify_journal_chain(tampered, raise_on_error=False))
            with self.assertRaises(ValueError):
                verify_journal_chain(tampered, raise_on_error=True)

            # Truncated tail fails replay
            truncated = Path(tmp) / "truncated.jsonl"
            truncated.write_text(j_path.read_text(encoding="utf-8") + '{"seq":3,"broken":', encoding="utf-8")
            with self.assertRaises(ValueError):
                AccountingLedger.replay_from_journal(truncated)

    def test_double_entry_accounting_idempotency_and_conservation(self) -> None:
        ledger = AccountingLedger(initial_cash_usd=1000.0)
        self.assertTrue(ledger.record_fill("f1", "ETH", "B", 0.5, 2000.0, fee_usd=0.45, realized_pnl_usd=0.0))
        self.assertFalse(ledger.record_fill("f1", "ETH", "B", 0.5, 2000.0, fee_usd=0.45, realized_pnl_usd=0.0))
        self.assertTrue(ledger.record_funding("fund1", "ETH", -0.10))
        self.assertFalse(ledger.record_funding("fund1", "ETH", -0.10))
        # Partial close computes realized PnL automatically when realized_pnl_usd=None
        self.assertTrue(ledger.record_fill("f2", "ETH", "A", 0.25, 2040.0, fee_usd=0.2295))
        snap = ledger.snapshot(mark_prices={"ETH": 2020.0}, ts_ms=1700006400000)
        self.assertAlmostEqual(snap.realized_pnl_usd, 10.0, places=6)
        self.assertAlmostEqual(snap.unrealized_pnl_usd, 5.0, places=6)
        self.assertAlmostEqual(snap.cash_usd, 1000.0 - 0.45 - 0.10 + 10.0 - 0.2295, places=6)
        self.assertTrue(verify_equity_conservation(snap))

        bad_snap = LedgerSnapshot(
            ts_ms=1, cash_usd=100.0, unrealized_pnl_usd=10.0, realized_pnl_usd=0.0,
            fees_paid_usd=0.0, funding_net_usd=0.0, equity_usd=999.0, open_positions={}, journal_head_hash="0" * 64,
        )
        with self.assertRaises(ValueError):
            verify_equity_conservation(bad_snap)

    def test_seed_replay_and_backtest_records_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            j_path = Path(tmp) / "sample.jsonl"
            snap = seed_and_replay_sample_journal(j_path)
            self.assertAlmostEqual(snap.cash_usd, 1000.0, places=6)

        recs = [
            BacktestTradeRecord(
                trade_id="t1", sleeve_id="s1", pair_id="ETH-SOL",
                entry_ts_ms=1000, exit_ts_ms=5000,
                gross_pnl_usd=20.0, fee_usd=1.5, funding_usd=-2.5, slippage_usd=1.0,
                net_pnl_usd=15.0, notional_usd=500.0, max_adverse_excursion_usd=4.0, exit_reason="TP",
            )
        ]
        bt_snap = snapshot_from_backtest_records(recs, initial_cash_usd=1000.0)
        self.assertAlmostEqual(bt_snap.cash_usd, 1015.0, places=6)
        self.assertAlmostEqual(bt_snap.funding_net_usd, -2.5, places=6)
        self.assertTrue(verify_equity_conservation(bt_snap))

    def test_shared_instance_journal_multithread_append_and_lock_contention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "shared.lock"
            nb_lock = CrossPlatformFileLock(lock_path, blocking=False)
            nb_lock.acquire()
            try:
                other_thread_err: list[Exception] = []

                def _other_nonblocking() -> None:
                    try:
                        nb_lock.acquire()
                    except Exception as exc:
                        other_thread_err.append(exc)

                t_nb = threading.Thread(target=_other_nonblocking)
                t_nb.start()
                t_nb.join(timeout=2.0)
                self.assertEqual(len(other_thread_err), 1)
                self.assertIsInstance(other_thread_err[0], FileLockBusyError)

                # Same thread re-entry succeeds cleanly
                nb_lock.acquire()
                nb_lock.release()
                self.assertTrue(nb_lock.is_locked())
            finally:
                nb_lock.release()
            self.assertFalse(nb_lock.is_locked())

            j_path = Path(tmp) / "shared_mt_journal.jsonl"
            shared_journal = EventJournal(j_path)
            n_threads = 8
            n_per_thread = 15
            barrier = threading.Barrier(n_threads)
            errors: list[Exception] = []

            def _worker(tid: int) -> None:
                try:
                    barrier.wait(timeout=5.0)
                    for i in range(n_per_thread):
                        shared_journal.append(
                            {
                                "type": "FILL",
                                "fill_id": f"t{tid}-i{i}",
                                "coin": "ETH",
                                "side": "B",
                                "sz": 0.01,
                                "px": 2000.0 + i,
                                "fee_usd": 0.01,
                                "ts_ms": 1700002800000 + tid * 1000 + i,
                            }
                        )
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=_worker, args=(t,)) for t in range(n_threads)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=15.0)

            self.assertEqual(errors, [])
            events = shared_journal.read_events()
            self.assertEqual(len(events), n_threads * n_per_thread)
            self.assertEqual([int(e["seq"]) for e in events], list(range(1, n_threads * n_per_thread + 1)))
            self.assertTrue(shared_journal.verify_chain(raise_on_error=True))


class TestF14ReconcilerRuntimeAndOpsCli(unittest.TestCase):
    def test_reconciler_tolerances_and_info_url_normalization(self) -> None:
        r_match = reconcile_cash_and_positions(local_cash_usd=100.0, exchange_cash_usd=100.04, drift_tol_usd=0.05, critical_tol_usd=5.0)
        self.assertEqual(r_match.status, "MATCH")
        r_drift = reconcile_cash_and_positions(local_cash_usd=100.0, exchange_cash_usd=101.0, drift_tol_usd=0.05, critical_tol_usd=5.0)
        self.assertEqual(r_drift.status, "DRIFT")
        r_crit = reconcile_cash_and_positions(local_cash_usd=100.0, exchange_cash_usd=110.0, drift_tol_usd=0.05, critical_tol_usd=5.0)
        self.assertEqual(r_crit.status, "CRITICAL_MISMATCH")

        acct_1000 = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            ledger = AccountingLedger.from_exchange_profile_seed(
                cash_usd=1000.0, positions={"ETH": 0.25, "SOL": -5.0}, open_order_oids=(800000001,)
            )
            rep = reconcile_with_exchange(ledger, info_url=srv.info_url, user=acct_1000)
            self.assertIsInstance(rep, ReconciliationReport)
            self.assertEqual(rep.status, "MATCH")

            srv.set_account_profile("acct_reconcile_mismatch")
            acct_bad = harness.load_fixture("hl_accounts.json")["acct_reconcile_mismatch"]["user"]
            rep_bad = reconcile_against_exchange(ledger, info_url=srv.info_url, account_address=acct_bad)
            self.assertEqual(rep_bad.status, "CRITICAL_MISMATCH")
            self.assertGreater(len(rep_bad.position_diffs), 0)

    def test_runtime_safety_and_discrepancy_telemetry(self) -> None:
        with self.assertRaises(LiveTradingDisabledError):
            submit_shadow_mainnet_order(network="mainnet", allow_exchange_post=True, live_trading_enabled=False)

        tel = compute_discrepancy_telemetry(
            theoretical_pnl_usd=10.0, simulated_pnl_usd=3.0, testnet_pnl_usd=-2.0,
            observations_count=15, testnet_slippage_bps=9.5,
        )
        self.assertAlmostEqual(tel["simulated_vs_theoretical_usd"], -7.0, places=6)
        self.assertAlmostEqual(tel["testnet_vs_simulated_usd"], -5.0, places=6)
        self.assertAlmostEqual(tel["slippage_gap_bps"], 9.5, places=6)

        self.assertEqual(evaluate_soak_completeness(5, 10)["status"], "INCOMPLETE")
        self.assertEqual(evaluate_soak_completeness(10, 10)["status"], "COMPLETE")

        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("http_500", remaining_calls=1)
            res = run_soak_steps(
                steps=3, min_observations=2,
                mainnet_info_url=srv.info_url,
                testnet_url=srv.base_url,
                state_dir=Path(tmp) / "state",
            )
            self.assertGreaterEqual(res["health_alerts"], 1)
            self.assertEqual(res["mainnet_exchange_calls"], 0)
            self.assertIn("estimated_exit_fees_usd", res["simulated"])
            self.assertGreater(res["simulated"]["estimated_exit_fees_usd"], 0.0)

            # 1-step soak must deduct entry fees + entry slippage from simulated.pnl_usd symmetrically
            res_1step = run_soak_steps(
                steps=1, min_observations=1,
                mainnet_info_url=srv.info_url,
                testnet_url=srv.base_url,
                state_dir=Path(tmp) / "state_1step",
            )
            self.assertEqual(res_1step["observations_count"], 1)
            self.assertGreater(res_1step["simulated"]["fees_usd"], 0.0)
            self.assertEqual(res_1step["simulated"]["estimated_exit_fees_usd"], 0.0)
            self.assertLess(res_1step["simulated"]["pnl_usd"], -res_1step["simulated"]["fees_usd"])

    def test_ops_cli_end_to_end_lifecycle(self) -> None:
        cli_path = REPO_ROOT / "scripts" / "hyperliquid_rv" / "ops_cli.py"
        with harness.isolated_workspace() as ws, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            state_dir = ws / "state"
            p_status = harness.run_cli(ops_cli_path := cli_path, ["status", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(p_status.returncode, 0, p_status.stderr)

            # Cold-start reconcile seeds baseline -> MATCH, switching to mismatch -> CRITICAL_MISMATCH
            p_rec1 = harness.run_cli(ops_cli_path, ["reconcile", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(p_rec1.returncode, 0, p_rec1.stderr)
            self.assertEqual(json.loads(p_rec1.stdout)["status"], "MATCH")

            srv.set_account_profile("acct_reconcile_mismatch")
            p_rec2 = harness.run_cli(ops_cli_path, ["reconcile", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(json.loads(p_rec2.stdout)["status"], "CRITICAL_MISMATCH")

            # Resume blocked while CRITICAL_MISMATCH, succeeds after restoring clean state
            p_res_fail = harness.run_cli(ops_cli_path, ["resume", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertNotEqual(p_res_fail.returncode, 0)

            srv.set_account_profile("acct_1000")
            p_halt = harness.run_cli(ops_cli_path, ["emergency-halt", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(p_halt.returncode, 0, p_halt.stderr)
            p_res_ok = harness.run_cli(ops_cli_path, ["resume", "--mock-url", srv.base_url, "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(p_res_ok.returncode, 0, p_res_ok.stderr)
            p_rep = harness.run_cli(ops_cli_path, ["replay", "--state-dir", str(state_dir)], cwd=ws)
            self.assertEqual(p_rep.returncode, 0, p_rep.stderr)

    def test_perform_reconcile_from_journal_detects_phantom_open_order_drift(self) -> None:
        acct_1000 = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            state_dir = Path(tmp) / "state"
            j_path = state_dir / "journal.jsonl"
            journal = EventJournal(j_path)
            journal.append({"type": "DEPOSIT", "amount_usd": 1000.0, "ts_ms": 1700002800000})
            journal.append({"type": "POSITION_SEED", "coin": "ETH", "szi": 0.25, "entry_px": 2000.0})
            journal.append({"type": "POSITION_SEED", "coin": "SOL", "szi": -5.0, "entry_px": 100.0})

            rep_drift = perform_reconcile(
                state_dir=state_dir,
                info_url=srv.info_url,
                account_address=acct_1000,
            )
            self.assertEqual(rep_drift["status"], "DRIFT")
            self.assertTrue(
                any(
                    isinstance(d, dict) and d.get("oid") == 800000001 and d.get("kind") == "PHANTOM_ON_EXCHANGE"
                    for d in rep_drift["open_order_diffs"]
                ),
                f"Expected PHANTOM_ON_EXCHANGE for oid=800000001, got {rep_drift}",
            )

            # Once ORDER_SUBMITTED for 800000001 is recorded, reconcile returns MATCH
            journal.append({"type": "ORDER_SUBMITTED", "coin": "ETH", "oid": 800000001})
            rep_match = perform_reconcile(
                state_dir=state_dir,
                info_url=srv.info_url,
                account_address=acct_1000,
            )
            self.assertEqual(rep_match["status"], "MATCH")
            self.assertEqual(rep_match["open_order_diffs"], [])

    def test_soak_alo_reject_and_status_err_increment_health_alerts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("alo_reject", match_type="order", remaining_calls=4)
            state_dir = Path(tmp) / "state_alo"
            res = run_soak_steps(
                steps=3,
                min_observations=3,
                mainnet_info_url=srv.info_url,
                testnet_url=srv.base_url,
                state_dir=state_dir,
            )
            self.assertEqual(res["trades_executed"], 0)
            self.assertGreaterEqual(res["health_alerts"], 4)
            alerts = [
                ev for ev in EventJournal(state_dir / "journal.jsonl").read_events()
                if ev["type"] == "HEALTH_ALERT"
            ]
            self.assertGreaterEqual(len(alerts), 4)
            self.assertTrue(
                all(str(ev["payload"].get("source", "")).startswith("testnet_entry_reject:") for ev in alerts),
                f"Expected testnet_entry_reject alerts, got {alerts}",
            )

        # Also verify exit HTTP-200 {"status": "err"} rejection logs testnet_exit_reject alert
        from unittest.mock import patch as _mock_patch
        from src.hyperliquid_rv.execution.executor import HyperliquidExecutor

        orig_submit = HyperliquidExecutor.submit_order
        call_num = {"n": 0}

        def _exit_err_submit(self_ex, **kwargs):
            call_num["n"] += 1
            if kwargs.get("reduce_only"):
                return {"status": "err", "response": "Post only order rejected on exit"}
            return orig_submit(self_ex, **kwargs)

        with tempfile.TemporaryDirectory() as tmp2, harness.MockHyperliquidServer(default_account="acct_1000") as srv2:
            state_dir2 = Path(tmp2) / "state_exit_err"
            with _mock_patch.object(HyperliquidExecutor, "submit_order", _exit_err_submit):
                res2 = run_soak_steps(
                    steps=2,
                    min_observations=2,
                    coins=("ETH",),
                    mainnet_info_url=srv2.info_url,
                    testnet_url=srv2.base_url,
                    state_dir=state_dir2,
                )
            self.assertEqual(res2["health_alerts"], 1)
            alerts2 = [
                ev for ev in EventJournal(state_dir2 / "journal.jsonl").read_events()
                if ev["type"] == "HEALTH_ALERT"
            ]
            self.assertEqual(len(alerts2), 1)
            self.assertEqual(alerts2[0]["payload"]["source"], "testnet_exit_reject:ETH")
            self.assertIn("Post only order rejected on exit", alerts2[0]["payload"]["error"])

    def test_soak_testnet_info_stale_timestamp_increments_health_alerts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, \
                harness.MockHyperliquidServer(default_account="acct_1000") as mainnet_srv, \
                harness.MockHyperliquidServer(default_account="acct_1000") as testnet_srv:
            testnet_srv.inject_fault("stale_timestamp", coin="ETH", stale_ms=180000, remaining_calls=1)
            state_dir = Path(tmp) / "state_mock_stale"
            res = run_soak_steps(
                steps=2,
                min_observations=2,
                mainnet_info_url=mainnet_srv.info_url,
                testnet_url=testnet_srv.base_url,
                state_dir=state_dir,
            )
            self.assertGreaterEqual(res["health_alerts"], 1)
            alerts = [
                ev for ev in EventJournal(state_dir / "journal.jsonl").read_events()
                if ev["type"] == "HEALTH_ALERT"
            ]
            self.assertTrue(any(ev["payload"].get("source") == "testnet_info" for ev in alerts), alerts)

        # Also verify live-epoch timestamp regression on testnet_info (step 0: now_ms, step 1: now_ms - 180_000)
        raw_meta = harness.load_fixture("hl_meta_universe.json")
        base_now_ms = int(time.time() * 1000)
        t_calls = {"ETH": 0}

        def _make_handler(*, is_testnet: bool):
            class _LiveTsHandler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    t = body.get("type")
                    if t == "metaAndAssetCtxs":
                        out = raw_meta
                    elif t == "l2Book":
                        coin = str(body.get("coin", "ETH"))
                        ts = base_now_ms
                        if is_testnet:
                            t_calls[coin] = t_calls.get(coin, 0) + 1
                            if t_calls[coin] >= 2:
                                ts = base_now_ms - 180_000
                        out = {
                            "coin": coin,
                            "time": ts,
                            "levels": [
                                [{"px": "2000.0", "sz": "5.0", "n": 1}],
                                [{"px": "2000.5", "sz": "5.0", "n": 1}],
                            ],
                        }
                    else:
                        out = {}
                    raw_bytes = json.dumps(out).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw_bytes)))
                    self.end_headers()
                    self.wfile.write(raw_bytes)

            return _LiveTsHandler

        m_srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(is_testnet=False))
        t_srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(is_testnet=True))
        m_thr = threading.Thread(target=m_srv.serve_forever, daemon=True)
        t_thr = threading.Thread(target=t_srv.serve_forever, daemon=True)
        m_thr.start()
        t_thr.start()
        try:
            with tempfile.TemporaryDirectory() as tmp2:
                state_dir2 = Path(tmp2) / "state_live_stale"
                res2 = run_soak_steps(
                    steps=2,
                    min_observations=2,
                    coins=("ETH",),
                    mainnet_info_url=f"http://127.0.0.1:{m_srv.server_port}/info",
                    testnet_info_url=f"http://127.0.0.1:{t_srv.server_port}/info",
                    state_dir=state_dir2,
                )
                self.assertEqual(res2["health_alerts"], 1)
                alerts2 = [
                    ev for ev in EventJournal(state_dir2 / "journal.jsonl").read_events()
                    if ev["type"] == "HEALTH_ALERT"
                ]
                self.assertEqual(len(alerts2), 1)
                self.assertEqual(alerts2[0]["payload"]["source"], "testnet_info")
                self.assertIn("regression", alerts2[0]["payload"]["error"].lower())
        finally:
            m_srv.shutdown()
            m_srv.server_close()
            t_srv.shutdown()
            t_srv.server_close()

    def test_soak_subtick_partial_fill_residual_cleans_up_without_invalid_input_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            srv.inject_fault("partial_fill", fill_ratio=0.5, match_type="order", remaining_calls=2)
            state_dir = Path(tmp) / "state_dust"
            res = run_soak_steps(
                steps=5,
                min_observations=3,
                coins=("ETH", "SOL"),
                notional_usd=25.0,
                mainnet_info_url=srv.info_url,
                testnet_url=srv.base_url,
                state_dir=state_dir,
            )
            self.assertEqual(res["trades_executed"], 4)
            self.assertEqual(res["health_alerts"], 1)
            alerts = [
                ev for ev in EventJournal(state_dir / "journal.jsonl").read_events()
                if ev["type"] == "HEALTH_ALERT"
            ]
            self.assertEqual(len(alerts), 1)
            self.assertEqual(alerts[0]["payload"]["source"], "testnet_exit_dust:SOL")
            self.assertNotIn("INVALID_INPUT", alerts[0]["payload"]["error"])

    def test_run_shadow_testnet_dry_run_preserves_existing_output_json(self) -> None:
        cli_path = REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_shadow_testnet.py"
        with harness.isolated_workspace() as ws:
            existing_out = ws / "data" / "soak_results.json"
            sentinel_payload = '{"observations_count": 15, "sentinel": "preserve-me", "status": "COMPLETE"}\n'
            existing_out.write_text(sentinel_payload, encoding="utf-8")
            bytes_before = existing_out.read_bytes()
            mtime_before = existing_out.stat().st_mtime_ns

            proc = harness.run_cli(
                cli_path,
                [
                    "--network", "testnet_shadow",
                    "--max-steps", "15",
                    "--min-observations", "10",
                    "--step-interval-sec", "0.0",
                    "--coins", "ETH,SOL",
                    "--output-json", str(existing_out),
                    "--dry-run",
                ],
                cwd=ws,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            parsed = json.loads(proc.stdout)
            self.assertEqual(parsed["status"], "DRY_RUN")
            self.assertEqual(existing_out.read_bytes(), bytes_before)
            self.assertEqual(existing_out.stat().st_mtime_ns, mtime_before)


if __name__ == "__main__":
    unittest.main()
