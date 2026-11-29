"""
Unit & Integration Tests for Stage B Institutional Economic Attribution, 6-Stage Opportunity Funnel,
Sub-Millisecond Competitor Decay Tracker, and Post-Fill Maker Markout Sampler.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

from src.paa_os.optimizer import group_closed_positions_by_box
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.economic_attribution_ledger import (
    CompetitorDecayTracker,
    MakerMarkoutSampler,
    classify_decay_bucket,
    compute_signed_markout_cents,
    compute_stage_b_attribution_report,
    emit_funnel_event,
    flush_stage_b_telemetry,
    load_external_cashflows_summary,
    register_candidate_funnel_and_decay_watch,
)


class TestStageBEconomicAttribution(unittest.TestCase):
    def test_zero_double_counting_and_exact_additive_identity(self) -> None:
        now_u = 1794114000.0  # Fixed UTC timestamp after 2026-11-04T02:05:00Z lock
        closed = [
            # 1. Fee-bearing D1 win with BOTH settled rebate ($0.05) and unsettled est rebate ($0.14)
            {
                "trade_id": "D1_WIN_1",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "notional_usd": 19.60,
                "entry_shares": 20.0,
                "box_cost_net": 0.980,
                "fee_usd": 0.18,
                "paid_maker_rebate_usd": 0.05,
                "est_maker_rebate_usd": 0.14,  # MUST NOT be added to realized cash PnL
                "gas_usd": 0.01,
                "net_pnl_usd": 0.42,
                "entry_ts": now_u - 900.0,
                "exit_ts": now_u - 300.0,
                "close_reason": "BOX_MULTI_LEG_SETTLED",
            },
            # 2. 0%-fee BOND1 carry win with paid liquidity reward
            {
                "trade_id": "BOND1_WIN_1",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "notional_usd": 29.72,
                "entry_shares": 30.0,
                "hold_to_maturity_lock": True,
                "fee_usd": 0.0,
                "paid_liquidity_reward_usd": 0.03,
                "net_pnl_usd": 0.31,
                "entry_ts": now_u - 7200.0,
                "exit_ts": now_u - 1800.0,
                "close_reason": "SETTLED_WIN",
            },
            # 3. Benign flat merge ($0.00 PnL -> counted in flat_merges, not wins/losses)
            {
                "trade_id": "MERGE_FLAT_1",
                "sleeve": "PRE_SPLIT_OVERROUND_MACHINE_GUN",
                "notional_usd": 12.00,
                "fee_usd": 0.0,
                "net_pnl_usd": 0.0,
                "entry_ts": now_u - 600.0,
                "exit_ts": now_u - 525.0,
                "close_reason": "COMPLETE_SET_ONCHAIN_MERGED",
            },
            # 4. Inline legged-out partial-basket unwind loss (-$0.11 net, with $0.02 paid rebate & $0.01 gas)
            {
                "trade_id": "D1_UNWIND_1_LEG_INLINE_UNWIND",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "notional_usd": 9.85,
                "fee_usd": 0.04,
                "paid_maker_rebate_usd": 0.02,
                "gas_usd": 0.01,
                "net_pnl_usd": -0.11,
                "is_legged_out_residual": True,
                "entry_ts": now_u - 400.0,
                "exit_ts": now_u - 392.0,
                "close_reason": "D1_INLINE_LEGGED_OUT_UNWIND",
            },
            # 5. Pre-lock directional trade (excluded from pure-riskless totals, included in all-time)
            {
                "trade_id": "HIST_DIR_1",
                "sleeve": "SLEEVE_1_CORE_302",
                "notional_usd": 12.00,
                "fee_usd": 0.15,
                "net_pnl_usd": -3.50,
                "entry_ts": now_u - 500000.0,
                "exit_ts": now_u - 498000.0,
                "close_reason": "STOP_LOSS",
            },
        ]

        rep = compute_stage_b_attribution_report(
            grouped_closed=closed,
            active_positions={},
            reconciled_equity_usd=76.81,
            starting_lock_equity_usd=60.92,
            net_deposits_post_lock_usd=0.0,
            riskless_epoch_start_utc="2026-11-04T02:05:00Z",
            equity_24h_delta_usd=2.75,
            vm_hourly_cost_usd=0.0730,
            all_time_ai_cost_usd=0.25,
            daily_ai_cost_usd=0.05,
            accounting_discrepancy_usd=0.0,
            orphan_orders_count=0,
            paused_sleeves={"PRE_SPLIT_OVERROUND_MACHINE_GUN"},
            now_unix=now_u,
        )

        gov = rep["governing_identity"]
        kpis = rep["north_star_kpis"]
        pt = rep["portfolio_totals"]

        # Exact penny additive identity across pure-riskless sleeves (D1 + BOND1; PRE_SPLIT is paused; CORE_302 is directional)
        self.assertEqual(gov["internal_identity_gap_usd"], 0.0)
        self.assertEqual(kpis["kpi_10_internal_identity_gap_usd"], 0.0)
        self.assertAlmostEqual(pt["pure_riskless_net_pnl_usd"], 0.42 + 0.31 - 0.11, places=4)
        self.assertAlmostEqual(pt["all_time_reconciled_strategy_pnl_usd"] if "all_time_reconciled_strategy_pnl_usd" in pt else gov["all_time_reconciled_strategy_pnl_usd"], 0.62 - 3.50, places=4)

        # Unsettled rebates must NEVER leak into realized net PnL
        self.assertAlmostEqual(pt["pure_riskless_est_unsettled_rebates_usd"], 0.14, places=4)
        self.assertAlmostEqual(pt["pure_riskless_paid_rebates_usd"], 0.07, places=4)

        # Governing Wallet-to-Wallet identity: ($76.81 - $60.92 - $0.00) - prorated ops cost
        self.assertAlmostEqual(gov["wallet_equity_delta_usd"], 15.89, places=4)
        expected_net_econ = round(15.89 - gov["prorated_vm_infra_cost_usd"] - 0.25, 4)
        self.assertAlmostEqual(gov["net_economic_pnl_usd"], expected_net_econ, places=4)
        self.assertEqual(kpis["kpi_4_partial_basket_unwind_count"], 1)
        self.assertGreater(kpis["kpi_4_partial_basket_unwind_loss_usd"], 0.0)

        # Flat merge recorded as flat_merges, not win/loss
        sl_map = {r["sleeve"]: r for r in rep["by_sleeve"]}
        self.assertEqual(sl_map["PRE_SPLIT_OVERROUND_MACHINE_GUN"]["flat_merges"], 1)
        self.assertEqual(sl_map["PRE_SPLIT_OVERROUND_MACHINE_GUN"]["trades"], 0)

    def test_box_grouping_parity_and_capital_hour_metrics(self) -> None:
        now_u = 1794114000.0
        raw_closed = [
            {
                "trade_id": "LEG_A_1",
                "box_id": "BOX_ETH_99",
                "box_partner_trade_id": "LEG_B_1",
                "is_dominance_box": True,
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "notional_usd": 9.60,
                "payout_usd": 20.00,
                "fee_usd": 0.10,
                "realized_exit_fee": 0.06,
                "net_pnl_usd": 10.24,
                "entry_shares": 20.0,
                "box_cost_net": 0.975,
                "entry_ts": now_u - 1800.0,
                "exit_ts": now_u - 900.0,
                "entry_time_utc": "2026-11-08T04:00:00Z",
                "settled_at_utc": "2026-11-08T04:15:00Z",
            },
            {
                "trade_id": "LEG_B_1",
                "box_id": "BOX_ETH_99",
                "box_partner_trade_id": "LEG_A_1",
                "is_dominance_box": True,
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "notional_usd": 9.90,
                "payout_usd": 0.0,
                "fee_usd": 0.08,
                "realized_exit_fee": 0.0,
                "net_pnl_usd": -9.98,
                "entry_shares": 20.0,
                "box_cost_net": 0.975,
                "entry_ts": now_u - 1800.0,
                "exit_ts": now_u - 900.0,
                "entry_time_utc": "2026-11-08T04:00:00Z",
                "settled_at_utc": "2026-11-08T04:15:00Z",
            },
            # Settled leg whose sibling is STILL OPEN in active_positions -> must be held back
            {
                "trade_id": "OPEN_BOX_LEG_A",
                "box_id": "BOX_OPEN_77",
                "box_partner_trade_id": "OPEN_BOX_LEG_B",
                "is_dominance_box": True,
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "notional_usd": 5.0,
                "net_pnl_usd": -5.0,
            },
        ]
        active = {
            "OPEN_BOX_LEG_B": {
                "trade_id": "OPEN_BOX_LEG_B",
                "box_id": "BOX_OPEN_77",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "remaining_cost_basis": 5.0,
                "entry_ts": now_u - 300.0,
            }
        }
        grouped = group_closed_positions_by_box(raw_closed, active)
        self.assertEqual(len(grouped), 1)

        rep = compute_stage_b_attribution_report(
            grouped_closed=grouped,
            active_positions=active,
            reconciled_equity_usd=77.10,
            starting_lock_equity_usd=60.92,
            now_unix=now_u,
        )
        self.assertEqual(rep["governing_identity"]["internal_identity_gap_usd"], 0.0)
        d1 = rep["by_sleeve"][0]
        self.assertEqual(d1["trades"], 1)
        self.assertEqual(d1["wins"], 1)
        self.assertEqual(d1["losses"], 0)
        # Verify realized_exit_fee ($0.06) was NOT double-counted after box collapse ($0.10 + $0.06 + $0.08 = $0.24)
        self.assertAlmostEqual(d1["taker_fees_usd"], 0.24, places=4)
        self.assertAlmostEqual(d1["net_pnl_usd"], 0.26, places=4)
        # Hold duration = 900s = 0.25h; notional = $19.50 -> occupied_capital_hours = 4.875 cap-hrs
        self.assertAlmostEqual(d1["occupied_capital_hours"], 19.50 * 0.25, places=3)
        self.assertAlmostEqual(d1["net_pnl_per_1000_usd"], round(1000.0 * 0.26 / 19.50, 2), places=2)
        self.assertAlmostEqual(d1["bps_per_capital_hour"], round(10000.0 * 0.26 / (19.50 * 0.25), 1), places=1)

    def test_competitor_decay_4_buckets_self_fill_suppression_and_rung2_gate(self) -> None:
        self.assertEqual(classify_decay_bucket(2.1), "lt_5ms")
        self.assertEqual(classify_decay_bucket(11.4), "5_15ms")
        self.assertEqual(classify_decay_bucket(27.8), "15_40ms")
        self.assertEqual(classify_decay_bucket(55.0), "gt_40ms")

        with tempfile.TemporaryDirectory() as tmp:
            t_dir = Path(tmp)
            f_path = t_dir / "opportunity_funnel.jsonl"
            trk = CompetitorDecayTracker()

            # Register 4 competitor-swept candidates across all 4 latency buckets + 1 self-filled candidate
            base_ns = 1_000_000_000_000
            cases = [
                ("CAND_LT5", "TOK_1", 2_400_000, "lt_5ms", 0.30),
                ("CAND_5_15", "TOK_2", 9_500_000, "5_15ms", 0.45),
                ("CAND_15_40", "TOK_3", 24_000_000, "15_40ms", 0.80),
                ("CAND_GT40", "TOK_4", 68_000_000, "gt_40ms", 0.50),
            ]
            for key, tok, delta_ns, exp_bkt, prof in cases:
                ok = trk.register_watch(
                    candidate_key=key,
                    sleeve="D1_SAME_ORACLE_DOMINANCE_BOX",
                    token_ids=(tok, f"{tok}_B"),
                    initial_asks={tok: 0.48, f"{tok}_B": 0.49},
                    max_sum_ask=0.985,
                    min_shares=5.0,
                    net_edge_bps=150.0,
                    est_profit_usd=prof,
                    detected_mono_ns=base_ns,
                )
                self.assertTrue(ok)
                fired = trk.on_top_of_book_tick(
                    tok,
                    0.52,  # Sum asks = 0.52 + 0.49 = 1.01 > 0.985 -> swept!
                    12.0,
                    now_mono_ns=base_ns + delta_ns,
                    dest_path=f_path,
                )
                self.assertEqual(len(fired), 1)
                self.assertEqual(fired[0]["decay_bucket"], exp_bkt)

            # Register self-filled candidate and suppress before book clears
            register_candidate_funnel_and_decay_watch(
                {
                    "box_id": "SELF_FILLED_BOX",
                    "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "box_type": "DOMINANCE",
                    "asset": "BTC",
                    "leg_a_token_id": "TOK_SELF_A",
                    "leg_b_token_id": "TOK_SELF_B",
                    "leg_a_limit_price": 0.47,
                    "leg_b_limit_price": 0.50,
                    "box_cost_net": 0.975,
                    "net_paired_shares": 10.0,
                },
                dest_path=f_path,
                tracker=trk,
            )
            trk.mark_our_fill_or_cancel("SELF_FILLED_BOX")
            suppressed = trk.on_top_of_book_tick(
                "TOK_SELF_A", 0.55, 0.0, now_mono_ns=base_ns + 10_000_000, dest_path=f_path
            )
            self.assertEqual(suppressed, [])

            flush_stage_b_telemetry(timeout=5.0)
            rep_small = compute_stage_b_attribution_report(
                grouped_closed=[],
                data_dir=t_dir,
                eu_vm_monthly_delta_usd=12.0,
            )
            db_small = rep_small["opportunity_funnel"]["decay_buckets"]
            self.assertEqual(db_small["counts"], {"lt_5ms": 1, "5_15ms": 1, "15_40ms": 1, "gt_40ms": 1})
            self.assertEqual(db_small["gt_40ms_capturable_pct"], 25.0)
            self.assertFalse(db_small["rung2_migration_justified"])

            # Now simulate >= 25 decay observations over 2 days with >$60/mo projected 15-40ms missed profit
            synth_funnel = []
            for i in range(26):
                emit_ok = {
                    "ts_unix": 1794000000.0 + i * 3600.0,
                    "stage": "COMPETITOR_DECAY_OBSERVED",
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "competitor_decay_ms": 22.5,
                    "decay_bucket": "15_40ms",
                    "est_profit_usd": 0.35,
                }
                synth_funnel.append(emit_ok)
            rep_rung2 = compute_stage_b_attribution_report(
                grouped_closed=[],
                funnel_records=synth_funnel,
                eu_vm_monthly_delta_usd=12.0,
            )
            self.assertTrue(rep_rung2["opportunity_funnel"]["decay_buckets"]["rung2_migration_justified"])

    def test_maker_markout_sampler_buy_and_sell_horizons(self) -> None:
        self.assertAlmostEqual(compute_signed_markout_cents("BUY", 0.50, 0.48), -2.0, places=3)
        self.assertAlmostEqual(compute_signed_markout_cents("SELL", 0.60, 0.57), 3.0, places=3)

        with tempfile.TemporaryDirectory() as tmp:
            t_dir = Path(tmp)
            m_path = t_dir / "maker_markouts.jsonl"
            sampler = MakerMarkoutSampler()

            books = {
                "TOK_BUY": {"bids": [{"price": "0.47", "size": "20"}], "asks": [{"price": "0.49", "size": "20"}]},
                "TOK_SELL": {"bids": [{"price": "0.56", "size": "20"}], "asks": [{"price": "0.58", "size": "20"}]},
            }
            ok_b = sampler.schedule_maker_fill(
                order_id="ORD_BUY_1",
                token_id="TOK_BUY",
                sleeve="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                side="BUY",
                fill_px=0.50,
                shares=10.0,
                book_lookup_fn=lambda tid: books.get(tid),
                mid_at_fill=0.50,
                horizons_sec=(0.02, 0.05, 0.08),
                dest_path=m_path,
            )
            ok_s = sampler.schedule_maker_fill(
                order_id="ORD_SELL_1",
                token_id="TOK_SELL",
                sleeve="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                side="SELL",
                fill_px=0.60,
                shares=10.0,
                book_lookup_fn=lambda tid: books.get(tid),
                mid_at_fill=0.60,
                horizons_sec=(0.02, 0.05, 0.08),
                dest_path=m_path,
            )
            self.assertTrue(ok_b)
            self.assertTrue(ok_s)

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                flush_stage_b_telemetry(timeout=0.2)
                if m_path.exists() and len(m_path.read_text(encoding="utf-8").strip().splitlines()) >= 2:
                    break
                time.sleep(0.03)

            lines = [json.loads(x) for x in m_path.read_text(encoding="utf-8").strip().splitlines() if x.strip()]
            self.assertEqual(len(lines), 2)

            rep = compute_stage_b_attribution_report(grouped_closed=[], data_dir=t_dir)
            mm = rep["maker_markouts"]
            self.assertEqual(mm["samples_count"], 2)
            # BUY markout = -2.0c (-$0.20 adverse), SELL markout = +3.0c ($0.00 adverse) -> avg = +0.5c
            self.assertAlmostEqual(mm["avg_5s_cents"], 0.5, places=2)
            self.assertAlmostEqual(mm["adverse_markout_5s_usd"], -0.20, places=4)

    def test_command_center_probe_and_zero_trust_permission_gate(self) -> None:
        from scripts import dominus_command_center as dcc

        compile(dcc.REMOTE_PROBE_PY, "<remote_probe_stage_b>", "exec")
        self.assertIn("sec_stageb", dcc.HTML_PAGE)
        self.assertIn("renderStageBAttribution", dcc.HTML_PAGE)
        self.assertIn("stage_b_attribution", dcc.REMOTE_PROBE_PY)

        # Verify Zero-Trust PermissionGate diff inspection passes cleanly on Stage B modules
        gate = PermissionGate()
        stage_b_files = [
            "config/polymarket_external_cashflows.json",
            "src/polymarket_research/economic_attribution_ledger.py",
            "scripts/dominus_command_center.py",
            "tests/test_stage_b_economic_attribution.py",
        ]
        synth_diff_lines = []
        for rel in stage_b_files:
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            for ln in txt.splitlines():
                synth_diff_lines.append("+" + ln)
        ok_diff, violations = gate.inspect_candidate_diff(stage_b_files, "\n".join(synth_diff_lines))
        self.assertTrue(ok_diff, f"Stage B violated Zero-Trust PermissionGate: {violations}")

    def test_external_cashflows_deposit_reconciliation_zero_principal_inflation(self) -> None:
        cf_before = load_external_cashflows_summary(REPO_ROOT, since_utc="2026-11-08T17:15:00Z")
        self.assertEqual(cf_before["starting_lock_equity_usd"], 60.92)
        self.assertEqual(cf_before["net_deposits_post_lock_usd"], 236.82)
        self.assertEqual(cf_before["contributed_capital_basis_usd"], 297.74)
        self.assertEqual(cf_before["net_deposits_since_window_usd"], 236.82)

        # After the Nov 9 $20 deposit, the Nov 11 $1.00 sweep + Nov 15 $215.82 top-up fall inside the window
        cf_mid = load_external_cashflows_summary(REPO_ROOT, since_utc="2026-11-09T17:15:00Z")
        self.assertEqual(cf_mid["net_deposits_since_window_usd"], 216.82)

        # After the Nov 11 $1.00 sweep, only the Nov 15 $215.82 SCALE top-up falls inside the window
        cf_pre_scale = load_external_cashflows_summary(REPO_ROOT, since_utc="2026-11-11T04:15:00Z")
        self.assertEqual(cf_pre_scale["net_deposits_since_window_usd"], 215.82)

        # Once the 24h/epoch snapshot anchor moves past 2026-11-15T03:24:08Z, net_deposits_since_window_usd drops to $0.00 seamlessly
        cf_after = load_external_cashflows_summary(REPO_ROOT, since_utc="2026-11-15T03:25:00Z")
        self.assertEqual(cf_after["net_deposits_since_window_usd"], 0.00)

        rep = compute_stage_b_attribution_report(
            grouped_closed=[],
            reconciled_equity_usd=314.40,
            starting_lock_equity_usd=cf_before["starting_lock_equity_usd"],
            net_deposits_post_lock_usd=cf_before["net_deposits_post_lock_usd"],
            now_unix=1794720000.0,
        )
        gid = rep["governing_identity"]
        self.assertEqual(gid["contributed_capital_basis_usd"], 297.74)
        self.assertEqual(gid["net_deposits_usd"], 236.82)
        self.assertAlmostEqual(gid["wallet_equity_delta_usd"], 16.66, places=2)
        self.assertAlmostEqual(rep["north_star_kpis"]["kpi_1_wallet_gain_before_ops_usd"], 16.66, places=2)

    def test_command_center_live_epoch_reset_to_zero_and_post_epoch_accumulation(self) -> None:
        import os
        import subprocess
        import sys
        import time
        from scripts.dominus_command_center import HTML_PAGE, REMOTE_PROBE_PY, reset_live_epoch_local

        self.assertIn("let _viewTab = 'profit';", HTML_PAGE)
        self.assertIn('id="tab_profit"', HTML_PAGE)
        self.assertIn('id="reset_epoch_btn"', HTML_PAGE)
        self.assertIn("async function resetLiveEpoch()", HTML_PAGE)
        self.assertIn('id="a124_summary_strip"', HTML_PAGE)
        # Ensure sec_a124_card (Testing & Shadow Models) is NOT sec-hidden on initial load
        self.assertNotIn('class="card sec-hidden" id="sec_a124_card"', HTML_PAGE)

        # Automated JS syntax & quote-line-break guard on <script>...</script> inside HTML_PAGE
        s_idx = HTML_PAGE.index("<script>") + len("<script>")
        e_idx = HTML_PAGE.rindex("</script>")
        js_src = HTML_PAGE[s_idx:e_idx]
        in_tpl = False
        for lineno, js_line in enumerate(js_src.splitlines(), 1):
            sq = False
            dq = False
            rx = False
            esc_ch = False
            prev_non_ws = ""
            i = 0
            while i < len(js_line):
                ch = js_line[i]
                if esc_ch:
                    esc_ch = False
                    i += 1
                    continue
                if ch == "\\":
                    esc_ch = True
                    i += 1
                    continue
                if not sq and not dq and not rx and ch == "`":
                    in_tpl = not in_tpl
                elif not in_tpl:
                    if not sq and not dq and not rx and ch == "/" and i + 1 < len(js_line) and js_line[i + 1] == "/":
                        break
                    if not sq and not dq and ch == "/":
                        if rx:
                            rx = False
                        elif prev_non_ws in ("", "=", "(", ",", "!", "&", "|", "?", ":", ";", "{", "}", "["):
                            rx = True
                    elif not rx and ch == "'" and not dq:
                        sq = not sq
                    elif not rx and ch == '"' and not sq:
                        dq = not dq
                if not ch.isspace() and not sq and not dq and not rx and not in_tpl:
                    prev_non_ws = ch
                i += 1
            self.assertFalse(sq or dq, f"Broken single/double quote at JS line {lineno}: {js_line!r}")

        import shutil
        node_bin = shutil.which("node")
        if node_bin:
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as jf:
                jf.write(js_src)
                js_tmp_path = jf.name
            try:
                chk = subprocess.run([node_bin, "--check", js_tmp_path], capture_output=True, text=True, timeout=10)
                self.assertEqual(chk.returncode, 0, f"node --check failed on HTML_PAGE <script>:\n{chk.stderr}")
            finally:
                try:
                    os.remove(js_tmp_path)
                except OSError:
                    pass

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            pm_dir = troot / "data/polymarket"
            cfg_dir = troot / "config"
            pm_dir.mkdir(parents=True, exist_ok=True)
            cfg_dir.mkdir(parents=True, exist_ok=True)
            (cfg_dir / "polymarket_external_cashflows.json").write_text(
                (REPO_ROOT / "config/polymarket_external_cashflows.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (cfg_dir / "polymarket_strategy_config.json").write_text(
                json.dumps({
                    "schema_version": "5.4.1",
                    "directional": {"riskless_only_mode": True},
                    "risk_controller": {"riskless_hard_ruin_floor_usd": 35.0, "hard_ruin_floor_usd": 62.0},
                    "bond1_carry": {"scale_tier_bond1_pool_pct": 0.72},
                }),
                encoding="utf-8",
            )
            state = {
                "live_bankroll": 263.858508,
                "current_equity_tier": "SCALE",
                "active_positions": {},
                "pending_entry_intents": {
                    "MKR_1": {
                        "order_id": "0xabc1234567890def",
                        "token_id": "12345678901234567890",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "title": "Sample Resolved Carry Market",
                        "market_id": "999001",
                        "side": "BUY",
                        "outcome": "Yes",
                        "limit_price": 0.988,
                        "fifo_rank1_verified": True,
                        "shares": 20.0,
                        "notional_usd": 19.76,
                        "is_maker_box": True,
                        "created_ts": time.time() - 30.0,
                        "heartbeat_ts": time.time() - 2.0,
                    }
                },
                "closed_positions": [
                    {
                        "position_id": "OLD_DIR_LOSS",
                        "sleeve": "SLEEVE_1_SUBHOURLY_15M",
                        "asset": "BTC",
                        "entry_px": 0.52,
                        "exit_px": 0.0,
                        "shares": 10.0,
                        "notional_usd": 5.20,
                        "net_pnl_usd": -5.20,
                        "closed_at_utc": "2026-11-02T12:00:00Z",
                    },
                    {
                        "position_id": "OLD_RL_WIN",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "asset": "BOND1",
                        "entry_px": 0.985,
                        "exit_px": 1.0,
                        "shares": 20.0,
                        "notional_usd": 19.70,
                        "net_pnl_usd": 0.30,
                        "closed_at_utc": "2026-11-10T12:00:00Z",
                    },
                ],
                "ft_live_funnel": {
                    "candidates_received": 42,
                    "ft_bridge_received": 9,
                    "taker_evaluated": 15,
                    "taker_executed": 3,
                    "maker_spawned": 18,
                    "maker_posted": 16,
                    "maker_filled": 2,
                    "rejected_total": 11,
                    "by_sleeve": {
                        "BOND1_UMA_RESOLUTION_CARRY": {
                            "received": 30,
                            "maker_posted": 14,
                            "maker_filled": 2,
                            "executed": 2,
                            "rejected": 4,
                            "last_reason": "STALE_PRE_RESET_REASON",
                            "last_ts": time.time() - 600.0,
                        }
                    },
                },
                "live_riskless_funnel": {
                    "fifo_rank1_slots": 1,
                    "outbid_repegs": 7,
                    "uma_early_recycles": 3,
                },
            }
            st_path = pm_dir / "live_harvester_state.json"
            st_path.write_text(json.dumps(state), encoding="utf-8")

            reset_res = reset_live_epoch_local(str(troot))
            self.assertEqual(reset_res.get("status"), "ok", reset_res)

            def _run_probe() -> dict:
                import contextlib
                import io

                prev_env = {k: os.environ.get(k) for k in ("DOMINUS_QUANT_ROOT", "DOMINUS_OFFLINE_PROBE", "DOMINUS_TEST_CC_EPOCH")}
                os.environ["DOMINUS_QUANT_ROOT"] = str(troot)
                os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
                os.environ["DOMINUS_TEST_CC_EPOCH"] = "1"
                buf = io.StringIO()
                saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
                try:
                    with contextlib.redirect_stdout(buf):
                        exec(compile(REMOTE_PROBE_PY, "<dominus_probe_test>", "exec"), {"__name__": "__main__", "_PERSIST": {}})
                finally:
                    for _k in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                        if _k not in saved_src_mods:
                            sys.modules.pop(_k, None)
                    sys.modules.update(saved_src_mods)
                    for k, v in prev_env.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v
                lines = [ln.strip() for ln in buf.getvalue().splitlines() if ln.strip().startswith("{")]
                self.assertTrue(lines)
                return json.loads(lines[-1])

            snap0 = _run_probe()
            pm0 = snap0["polymarket_live"]
            self.assertTrue(pm0["live_epoch"]["active"])
            self.assertEqual(pm0["live_epoch"]["archived_closed_count"], 2)
            self.assertEqual(pm0["bankroll_usd"], 263.86)
            self.assertEqual(pm0["post_lock_cash_delta_usd"], 0.0)
            self.assertEqual(pm0["pure_riskless_wins"], 0)
            self.assertEqual(pm0["pure_riskless_losses"], 0)
            self.assertEqual(pm0["pure_riskless_pnl_usd"], 0.0)
            self.assertEqual(pm0["epoch_wins"], 0)
            self.assertEqual(pm0["epoch_losses"], 0)
            self.assertEqual(pm0["epoch_net_pnl_usd"], 0.0)
            self.assertEqual(pm0["recent_closed"], [])
            hf0 = pm0["harvester_funnel"]
            self.assertEqual(hf0["candidates_received_total"], 0)
            self.assertEqual(hf0["maker_posted"], 0)
            self.assertEqual(hf0["rejected_total"], 0)
            self.assertEqual(hf0["outbid_repegs"], 0)
            self.assertEqual(hf0["per_sleeve_funnel"]["BOND1_UMA_RESOLUTION_CARRY"]["last_reason"], "")
            self.assertEqual(len(pm0["resting_orders"]), 1)
            self.assertTrue(pm0["resting_orders"][0]["fifo_rank1"])

            # Simulate 1 new post-reset pure riskless win (+$0.42) + 2 new Maker posts
            now_post = time.time() + 5.0
            state["live_bankroll"] = 264.278508
            state["closed_positions"].append(
                {
                    "position_id": "NEW_EPOCH_RL_WIN_1",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset": "BOND1",
                    "title": "New Epoch Settled Carry",
                    "entry_px": 0.979,
                    "exit_px": 1.0,
                    "shares": 20.0,
                    "notional_usd": 19.58,
                    "net_pnl_usd": 0.42,
                    "closed_ts": now_post,
                    "closed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_post)),
                }
            )
            state["ft_live_funnel"]["candidates_received"] = 45
            state["ft_live_funnel"]["maker_posted"] = 18
            state["ft_live_funnel"]["maker_filled"] = 3
            st_path.write_text(json.dumps(state), encoding="utf-8")

            snap1 = _run_probe()
            pm1 = snap1["polymarket_live"]
            self.assertEqual(pm1["pure_riskless_wins"], 1)
            self.assertEqual(pm1["pure_riskless_losses"], 0)
            self.assertEqual(pm1["pure_riskless_pnl_usd"], 0.42)
            self.assertEqual(pm1["post_lock_cash_delta_usd"], 0.42)
            self.assertEqual(pm1["harvester_funnel"]["candidates_received_total"], 3)
            self.assertEqual(pm1["harvester_funnel"]["maker_posted"], 2)
            self.assertEqual(pm1["harvester_funnel"]["maker_filled"], 1)

    def test_bond1_symmetric_uma_shock_epoch_and_uma_ready1_live_inheritance(self) -> None:
        import src.polymarket_research.alpha_124_shadow_daemon as a124

        # 1. Symmetric pre-fix UMA shock/expired fill filter excludes BOTH pre-fix lucky win AND pre-fix loss,
        #    while preserving slimmed flag and keeping genuine post-fix records untouched.
        pre_fix_win = {
            "position_id": "BOND1_UMA_RESOLUTION_CARRY_1794143168_D1_6763647",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "entry_ts": 1794143168.0,
            "entry_eff_px_t1000": 0.992,
            "won": True,
            "tier_pnls_usd": {"T1000": 0.36},
            "tier_fills": {"T1000": {"best_ask": 0.90, "vwap": 0.992}},
            "extra": {"expiration_ts": 1794145383.0},
        }
        pre_fix_loss = {
            "position_id": "BOND1_UMA_RESOLUTION_CARRY_1794288735_D1_6892958",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "entry_ts": 1794288735.8,
            "entry_eff_px_t1000": 0.991,
            "won": False,
            "tier_pnls_usd": {"T1000": -120.0},
            "tier_fills": {"T1000": {"best_ask": 0.20, "vwap": 0.991}},
            "extra": {"expiration_ts": 1794288367.0},
        }
        clean_wins = [
            {
                "position_id": f"BOND1_CLEAN_{i}",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "entry_ts": 1794346854.0 + i * 100.0,
                "entry_eff_px_t1000": 0.994,
                "won": True,
                "tier_pnls_usd": {"T1000": 0.72},
                "tier_fills": {"T1000": {"best_ask": 0.996, "vwap": 0.994}},
                "extra": {"expiration_ts": 1794350000.0 + i * 100.0},
            }
            for i in range(8)
        ]
        slim_loss = a124.Alpha124ShadowDaemon._slim_closed_position_record(pre_fix_loss)
        self.assertTrue(slim_loss.get("_uma_pre_fix_shock_or_expired"))
        slim_win = a124.Alpha124ShadowDaemon._slim_closed_position_record(pre_fix_win)
        self.assertTrue(slim_win.get("_uma_pre_fix_shock_or_expired"))
        filtered = a124._filter_epoch_closed_positions(
            "BOND1_UMA_RESOLUTION_CARRY",
            [slim_win, slim_loss] + [a124.Alpha124ShadowDaemon._slim_closed_position_record(w) for w in clean_wins],
        )
        self.assertEqual(len(filtered), 8)
        self.assertTrue(all(r["won"] for r in filtered))

        # 2. Genuine post-fix loss (valid book best_ask >= 0.95 and entry_ts < expiration_ts) MUST NOT be filtered
        post_fix_real_loss = {
            "position_id": "BOND1_REAL_LOSS_HYP",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "entry_ts": 1794700000.0,
            "entry_eff_px_t1000": 0.994,
            "won": False,
            "tier_pnls_usd": {"T1000": -120.0},
            "tier_fills": {"T1000": {"best_ask": 0.996, "vwap": 0.994}},
            "extra": {"expiration_ts": 1794703600.0},
        }
        filtered_with_real_loss = a124._filter_epoch_closed_positions(
            "BOND1_UMA_RESOLUTION_CARRY", [post_fix_real_loss]
        )
        self.assertEqual(len(filtered_with_real_loss), 1)
        self.assertFalse(filtered_with_real_loss[0]["won"])

        # 3. Pre-fix Nov 7 KMIA MKR_REWARD_LOCKED_CARRY (< 1794120000.0) filtered; post-fix preserved
        rw_pre = {"position_id": "RW_KMIA_6707503", "sleeve": "MKR_REWARD_LOCKED_CARRY", "entry_ts": 1794067735.5, "won": False}
        rw_post = {"position_id": "RW_POST_1", "sleeve": "MKR_REWARD_LOCKED_CARRY", "entry_ts": 1794485467.7, "won": True}
        rw_f = a124._filter_epoch_closed_positions("MKR_REWARD_LOCKED_CARRY", [rw_pre, rw_post])
        self.assertEqual([r["position_id"] for r in rw_f], ["RW_POST_1"])

    def test_bond3_live_promotion_in_command_center_and_maker_fallback(self) -> None:
        import asyncio
        import os
        import tempfile
        from unittest.mock import patch
        import scripts.dominus_command_center as dcc
        import src.polymarket_research.alpha_124_shadow_daemon as a124

        # 1. Command Center REMOTE_PROBE_PY preserves BOND3 grad8_live_promoted=True across v6_expansion_telemetry merge
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "data/polymarket").mkdir(parents=True, exist_ok=True)
            (root / "data/cross_venue_shadow").mkdir(parents=True, exist_ok=True)
            (root / "config/strategy_governance.json").write_text(
                json.dumps({"directional": {"riskless_only_mode": True}, "riskless_boxes": {"strict_pure_riskless_mode": True}}),
                encoding="utf-8",
            )
            (root / "data/polymarket/live_harvester_state.json").write_text(
                json.dumps({"live_bankroll": 263.86, "total_account_equity": 263.86, "active_positions": {}, "closed_positions": []}),
                encoding="utf-8",
            )
            (root / "data/polymarket/alpha124_shadow_state.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "BOND3_MULTISOURCE_DEAD_SPLIT": {
                            "open": 0, "closed": 11, "wins": 11, "losses": 0,
                            "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 1.44,
                            "grad8_live_promoted": True,
                        },
                        "XV_FX_INVARIANT_CAD_USD_BOX": {
                            "open": 0, "closed": 9, "wins": 9, "losses": 0,
                            "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 2.10,
                            "grad8_live_promoted": False,
                        },
                    }
                }),
                encoding="utf-8",
            )
            (root / "data/cross_venue_shadow/v6_expansion_telemetry.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "BOND3_MULTISOURCE_DEAD_SPLIT": {"open": 0, "closed": 0, "wins": 0, "losses": 0, "realized_pnl_t1000_usd": 0.0},
                        "XV_FX_INVARIANT_CAD_USD_BOX": {"open": 0, "closed": 0, "wins": 0, "losses": 0, "realized_pnl_t1000_usd": 0.0},
                    }
                }),
                encoding="utf-8",
            )
            import contextlib
            import io
            prev_env = {k: os.environ.get(k) for k in ("DOMINUS_QUANT_ROOT", "DOMINUS_OFFLINE_PROBE", "DOMINUS_TEST_CC_EPOCH")}
            os.environ["DOMINUS_QUANT_ROOT"] = str(root)
            os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
            os.environ["DOMINUS_TEST_CC_EPOCH"] = "1"
            buf = io.StringIO()
            saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                with contextlib.redirect_stdout(buf):
                    exec(compile(dcc.REMOTE_PROBE_PY, "<dominus_probe_bond3>", "exec"), {"__name__": "__main__", "_PERSIST": {}})
            finally:
                for _k in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
                    if _k not in saved_src_mods:
                        sys.modules.pop(_k, None)
                sys.modules.update(saved_src_mods)
                for k, v in prev_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            lines = [ln.strip() for ln in buf.getvalue().splitlines() if ln.strip().startswith("{")]
            self.assertTrue(lines)
            snap = json.loads(lines[-1])
            live_by_slv = {r["sleeve"]: r for r in snap["polymarket_live"]["live_strategies"]}
            self.assertIn("BOND3_MULTISOURCE_DEAD_SPLIT", live_by_slv)
            self.assertTrue(live_by_slv["BOND3_MULTISOURCE_DEAD_SPLIT"]["is_active_riskless"])
            a124_by_slv = {r["sleeve"]: r for r in snap["alpha124"]["sleeves"]}
            self.assertEqual(a124_by_slv["BOND3_MULTISOURCE_DEAD_SPLIT"]["tier_tag"], "PROMOTED")
            self.assertTrue(a124_by_slv["BOND3_MULTISOURCE_DEAD_SPLIT"]["is_live"])
            self.assertEqual(a124_by_slv["BOND3_MULTISOURCE_DEAD_SPLIT"]["grad8_progress"], "LIVE 8/8 (11/0)")
            # Manual-gate cross-venue sleeve remains gated in V6_RISKLESS
            self.assertEqual(a124_by_slv["XV_FX_INVARIANT_CAD_USD_BOX"]["tier_tag"], "V6_RISKLESS")
            self.assertFalse(a124_by_slv["XV_FX_INVARIANT_CAD_USD_BOX"]["is_live"])

        # 2. BOND3 emits 0%-fee Maker candidate when Taker does not sweep (e.g. ask=0.998 > 0.996, bid=0.994)
        daemon = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.open_positions = {}
        daemon.zerofee_general_binaries = []
        emitted_mkr = []
        daemon.emit_live_single_leg_lock_candidate = lambda **kw: False
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: (emitted_mkr.append(kw) or True)

        async def _fake_books(toks, timeout=2.5):
            return {
                "tok_w_b3": {"bids": [{"price": "0.994", "size": "50"}], "asks": [{"price": "0.998", "size": "50"}]},
                "tok_l_b3": {"bids": [{"price": "0.002", "size": "50"}], "asks": [{"price": "0.006", "size": "50"}]},
            }

        daemon.fetch_books_batch = _fake_books

        async def _fake_v6(d_obj, opps_out, now_ts=None):
            d_obj.open_positions["V6_B3_MKR"] = {
                "position_id": "V6_B3_MKR",
                "sleeve": "BOND3_MULTISOURCE_DEAD_SPLIT",
                "dedupe_key": "BOND3_9901",
                "asset_or_city": "ETH",
                "title": "ETH > 2500",
                "close_ts": 1795003600.0,
                "p_model_entry": 0.9997,
                "extra": {
                    "legs": [
                        {
                            "venue": "polymarket",
                            "token_id": "tok_w_b3",
                            "opp_token_id": "tok_l_b3",
                            "condition_id": "0xabc",
                            "side": "YES",
                            "market_id": "9901",
                            "fee_rate": 0.0,
                        }
                    ]
                },
            }

        with patch("src.polymarket_research.riskless_expansion_v6_engines.run_v6_expansion_alpha124_scan", side_effect=_fake_v6):
            asyncio.run(daemon.scan_v6_riskless_expansion_opportunities([], now_ts=1795000000.0))

        self.assertEqual(len(emitted_mkr), 1)
        self.assertEqual(emitted_mkr[0]["sleeve_source"], "BOND3_MULTISOURCE_DEAD_SPLIT")
        self.assertEqual(emitted_mkr[0]["dedupe_key"], "LIVE_BOND3_9901_MKR")
        self.assertEqual(emitted_mkr[0]["pair_dedupe_key"], "LIVE_BOND3_9901")


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
