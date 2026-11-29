from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from scripts import dominus_command_center as dcc
from scripts import polymarket_daily_projections as pdp


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_offline_probe(root: Path) -> dict:
    old_root = os.environ.get("DOMINUS_QUANT_ROOT")
    old_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
    old_ep = os.environ.get("DOMINUS_TEST_CC_EPOCH")
    os.environ["DOMINUS_QUANT_ROOT"] = str(root)
    os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
    if (root / "data/polymarket/cc_live_epoch.json").exists():
        os.environ["DOMINUS_TEST_CC_EPOCH"] = "1"
    buf = io.StringIO()
    saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
    try:
        with redirect_stdout(buf):
            exec(compile(dcc.REMOTE_PROBE_PY, "<REMOTE_PROBE_PY>", "exec"), {"__name__": "__main__", "_PERSIST": {}})
    finally:
        for _k in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
            if _k not in saved_src_mods:
                sys.modules.pop(_k, None)
        sys.modules.update(saved_src_mods)
        if old_root is None:
            os.environ.pop("DOMINUS_QUANT_ROOT", None)
        else:
            os.environ["DOMINUS_QUANT_ROOT"] = old_root
        if old_off is None:
            os.environ.pop("DOMINUS_OFFLINE_PROBE", None)
        else:
            os.environ["DOMINUS_OFFLINE_PROBE"] = old_off
        if old_ep is None:
            os.environ.pop("DOMINUS_TEST_CC_EPOCH", None)
        else:
            os.environ["DOMINUS_TEST_CC_EPOCH"] = old_ep
    lines = [ln.strip() for ln in buf.getvalue().splitlines() if ln.strip().startswith("{")]
    assert lines, "REMOTE_PROBE_PY emitted no JSON output"
    return json.loads(lines[-1])


class TestV83LiveOpsAuditFixes(unittest.TestCase):
    def test_01_scale_263_94_calibrated_projections_eliminate_overstatement_and_preserve_ceiling(self) -> None:
        now_ts = time.time()
        scale_st = {
            "live_bankroll": 263.94,
            "total_account_equity": 263.94,
            "active_positions": {
                "pos_active_1": {
                    "market_id": "999001",
                    "remaining_cost_basis": 45.00,
                    "notional_usd": 45.00,
                    "shares": 45.5,
                    "entry_price": 0.989,
                }
            },
            "pending_entry_intents": {},
            "live_riskless_funnel": {
                "maker_posted": 25,
                "maker_filled": 2,
                "taker_evaluated": 13,
                "taker_executed": 0,
                "ws_watch_tokens": 216,
                "ws_snipe_emitted": 0,
            },
            "closed_positions": [
                {
                    "status": "FILLED",
                    "shares": 12.0,
                    "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                    "closed_ts": now_ts - 3600.0 * i,
                    "net_pnl_usd": 0.22,
                    "notional_usd": 12.0,
                }
                for i in range(1, 5)
            ],
        }
        proj = pdp.build_live_projections(
            days=30,
            riskless_only=True,
            strict_pure_riskless=False,
            live_state_override=scale_st,
        )
        diag = proj["calibration_diagnostics"]
        self.assertEqual(diag["calibrated_mode"], "empirical_funnel_and_config_gated")
        self.assertTrue(diag["has_empirical_evidence"])
        gates = diag["config_gates"]
        self.assertFalse(gates["reward_carry_live_enabled"])
        self.assertFalse(gates["pre_split_gun_live_enabled"])
        self.assertFalse(gates["cross_venue_live_enabled"])
        self.assertFalse(gates["s2_twap_live_enabled"])

        d1 = proj["day_by_day_schedule"][0]
        self.assertLess(d1["p25_daily_pnl_usd"], d1["p50_daily_pnl_usd"])
        self.assertLess(d1["p50_daily_pnl_usd"], d1["p75_daily_pnl_usd"])
        self.assertGreaterEqual(d1["p50_daily_pnl_usd"], 0.20)
        self.assertLessEqual(d1["p50_daily_pnl_usd"], 4.50)
        self.assertEqual(d1["p50_sleeve_pnl_breakdown_usd"]["dynamic_tier_unlock_sleeves"], 0.0)

        ceiling_d1 = proj["unconstrained_capacity_ceiling_usd"]["horizons"]["day_1"]
        self.assertGreater(ceiling_d1["p50_daily_pnl"], 8.0)

        seed_synth = {
            "live_bankroll": 48.70,
            "total_account_equity": 48.70,
            "active_positions": {},
            "closed_positions": [],
        }
        proj_seed = pdp.build_live_projections(
            days=30,
            riskless_only=True,
            strict_pure_riskless=False,
            live_state_override=seed_synth,
        )
        self.assertFalse(proj_seed["calibration_diagnostics"]["has_empirical_evidence"])
        self.assertGreater(proj_seed["summary_horizons_usd"]["day_1"]["p25_net_after_vm_usd"], 0.0)

    def test_02_remote_probe_preserves_epoch_skips_clob_cache_300s_ttl_ask_depth_and_fg_reserve(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_pm = root / "data/polymarket"
            cfg_dir = root / "config"
            ft_dir = root / "data/full_throttle"
            xv_dir = root / "data/cross_venue_shadow"
            paa_dir = root / "data/polymarket/paa"
            for d in (data_pm, cfg_dir, ft_dir, xv_dir, paa_dir):
                d.mkdir(parents=True, exist_ok=True)

            shutil.copy2(REPO_ROOT / "config/polymarket_strategy_and_risk.json", cfg_dir / "polymarket_strategy_and_risk.json")
            (root / "config/polymarket_risk_config.json").write_text(json.dumps({"scale_up_equity_threshold": 110.0}), encoding="utf-8")

            now_u = time.time()
            ep_u = now_u - 600.0
            pre_ts_str = datetime.fromtimestamp(ep_u - 300.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S,100 UTC")
            post_ts_str = datetime.fromtimestamp(ep_u + 120.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S,250 UTC")

            (data_pm / "cc_live_epoch.json").write_text(
                json.dumps({
                    "epoch_id": "ep_test_v83",
                    "epoch_start_ts": ep_u,
                    "epoch_start_utc": datetime.fromtimestamp(ep_u, tz=timezone.utc).isoformat(),
                    "baseline_equity_usd": 263.94,
                    "baseline_funnel": {"ft_executed": 0, "maker_posted": 1, "taker_evaluated": 0},
                }),
                encoding="utf-8",
            )
            (data_pm / "live_harvester_stdout.log").write_text(
                "\n".join([
                    f"[{pre_ts_str}] [SKIP] WORST_LIMIT_COST_ABOVE_CAP pre-epoch",
                    f"[{post_ts_str}] [SKIP] MAX_CONCURRENT_PER_EVENT_REACHED mkt=1",
                    f"[{post_ts_str}] [SKIP] EVENT_SLOT_CAPPED mkt=2",
                    f"[{post_ts_str}] [SKIP] MAX_EVENT_NOTIONAL_CAP_REACHED mkt=3",
                    f"[{post_ts_str}] [SKIP] SINGLE_LEG_MAKER_ALREADY_INFLIGHT mkt=4",
                    f"[{post_ts_str}] [SKIP] BOND1_OUTBID_ABOVE_CAP mkt=5",
                    f"[{post_ts_str}] [CLOB HTTP 400] order invalid: breaks minimum tick size rule",
                ]) + "\n",
                encoding="utf-8",
            )
            (data_pm / "shock_attempt_forensics.jsonl").write_text(
                "\n".join([
                    json.dumps({
                        "unix_ts": ep_u + 10.0 + i,
                        "ts_utc": datetime.fromtimestamp(ep_u + 10.0 + i, tz=timezone.utc).isoformat(),
                        "path_type": "ORDER",
                        "is_order_attempt": True,
                        "speed_verdict": "TOO_SLOW_FLIGHT",
                        "http_ms": ms_v,
                    })
                    for i, ms_v in enumerate((52.0, 68.0, 185.0))
                ]) + "\n",
                encoding="utf-8",
            )

            base_state = {
                "live_bankroll": 263.94,
                "total_account_equity": 263.94,
                "_mock_onchain_pusd": 263.94,
                "_mock_clob_cache_age_sec": 95.0,
                "active_positions": {},
                "closed_positions": [],
                "pending_entry_intents": {
                    "int_stale_ttl_valid": {
                        "entry_order_id": "0xord_empty_ask",
                        "token_id": "tok_empty_1",
                        "market_id": "555001",
                        "question": "Will BTC finish above $100k?",
                        "side": "BUY",
                        "outcome": "YES",
                        "anchor_bid_px": 0.990,
                        "posted_notional_usd": 42.50,
                        "notional_usd": 42.50,
                        "ts": now_u - 180.0,
                        "live_maker_anchor_inflight": True,
                        "fifo_rank1_verified": True,
                        "ask_depth_usd": 0.0,
                        "empty_ask_book": True,
                    }
                },
                "live_riskless_funnel": {
                    "maker_posted": 26,
                    "maker_filled": 2,
                    "taker_evaluated": 13,
                    "taker_executed": 0,
                    "ws_watch_tokens": 216,
                    "ws_snipe_emitted": 0,
                    "presigned_repeg_hits": 4,
                    "ft_rejection_reasons": {"SKIP_NOTIONAL_CAP": 7, "SKIP_NO_CLOB_BID": 3},
                },
            }
            (data_pm / "live_harvester_state.json").write_text(json.dumps(base_state), encoding="utf-8")

            snap_fallback = _run_offline_probe(root)
            pm_fb = snap_fallback["polymarket_live"]
            self.assertFalse(pm_fb["clob_orders_verified"])
            self.assertTrue(pm_fb["clob_cache_stale"])
            self.assertEqual(pm_fb["clob_cache_source"], "state_pending_intents_fallback")
            self.assertAlmostEqual(pm_fb["quoting_cash_usd"], 42.50, places=2)
            self.assertAlmostEqual(pm_fb["idle_cash_usd"], round(263.94 - 42.50, 2), places=2)
            self.assertEqual(pm_fb["empty_ask_book_orders_count"], 1)
            self.assertTrue(pm_fb["resting_orders"][0]["empty_ask_book"])
            self.assertLessEqual(pm_fb["fast_gun_reserve_usd"], 20.00)
            self.assertGreaterEqual(pm_fb["fast_gun_reserve_usd"], 10.0)
            self.assertAlmostEqual(pm_fb["http_p50_ms"], 68.0, places=1)
            self.assertAlmostEqual(pm_fb["http_p99_ms"], 185.0, places=1)
            self.assertEqual(pm_fb["clob_post_p90_ms"], pm_fb["http_p90_ms"])

            hf_fb = pm_fb["harvester_funnel"]
            self.assertEqual(hf_fb["ws_watch_tokens"], 216)
            self.assertEqual(hf_fb["ws_snipe_emitted"], 0)
            self.assertEqual(hf_fb["presigned_repeg_hits"], 4)
            self.assertAlmostEqual(hf_fb["maker_fill_rate_pct"], round(100.0 * 2.0 / 25.0, 1), places=1)
            tk_sk = hf_fb["taker_skip_counts"]
            mk_sk = hf_fb["maker_skip_counts"]
            self.assertNotIn("WORST_LIMIT_COST_ABOVE_CAP", tk_sk)
            for tag in (
                "MAX_CONCURRENT_PER_EVENT_REACHED",
                "EVENT_SLOT_CAPPED",
                "MAX_EVENT_NOTIONAL_CAP_REACHED",
                "SINGLE_LEG_MAKER_ALREADY_INFLIGHT",
                "HTTP_400_TICK_SIZE",
            ):
                self.assertGreaterEqual(tk_sk.get(tag, 0), 1, f"Missing post-epoch taker skip tag {tag}")
            self.assertGreaterEqual(mk_sk.get("BOND1_OUTBID_ABOVE_CAP", 0), 1)
            self.assertGreaterEqual(mk_sk.get("HTTP_400_TICK_SIZE", 0), 1)

            fresh_state = dict(base_state)
            fresh_state["_mock_clob_cache_age_sec"] = 2.0
            fresh_state["_mock_open_orders"] = [
                {
                    "id": "0xord_fresh_ask",
                    "status": "LIVE",
                    "asset_id": "tok_fresh_1",
                    "side": "BUY",
                    "outcome": "YES",
                    "price": 0.991,
                    "original_size": 20.0,
                    "size_matched": 0.0,
                    "created_at": now_u - 10.0,
                    "asks": [{"price": "0.996", "size": "250"}],
                    "bids": [{"price": "0.991", "size": "15"}, {"price": "0.992", "size": "10"}],
                }
            ]
            (data_pm / "live_harvester_state.json").write_text(json.dumps(fresh_state), encoding="utf-8")
            snap_fresh = _run_offline_probe(root)
            pm_ok = snap_fresh["polymarket_live"]
            self.assertTrue(pm_ok["clob_orders_verified"])
            self.assertFalse(pm_ok["clob_cache_stale"])
            ro_ok = pm_ok["resting_orders"][0]
            self.assertAlmostEqual(ro_ok["best_ask"], 0.996, places=3)
            self.assertAlmostEqual(ro_ok["ask_depth_usd"], 249.0, places=1)
            self.assertAlmostEqual(ro_ok["queue_ahead_usd"], 24.79, places=2)
            self.assertFalse(ro_ok["empty_ask_book"])

    def test_03_command_center_ui_js_cli_and_projection_calibration_forwarding(self) -> None:
        ast.parse(dcc.REMOTE_PROBE_PY)
        scripts = re.findall(r"<script>(.*?)</script>", dcc.HTML_PAGE, flags=re.DOTALL)
        self.assertEqual(len(scripts), 1)
        js_src = scripts[0]
        for token in (
            "0-Ask Book!",
            "STALE/FALLBACK",
            "CLOB p50/p90/p99",
            "Maker Fill:",
            "WS Clinch:",
            "Rejects:",
            "Empirical Realized:",
        ):
            self.assertIn(token, js_src)

        node_bin = shutil.which("node")
        if node_bin:
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                tf.write(js_src)
                tf_path = tf.name
            try:
                proc = subprocess.run([node_bin, "--check", tf_path], capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            finally:
                try:
                    os.unlink(tf_path)
                except OSError:
                    pass

        cli_txt = dcc.format_cli_summary({
            "fetched_at_et": "2026-11-15 15:00:00 EST",
            "polymarket_live": {
                "bankroll_usd": 263.94,
                "guaranteed_redemption_equity_usd": 263.94,
                "quoting_cash_usd": 42.50,
                "quoting_utilization_pct": 16.1,
                "idle_cash_usd": 221.44,
                "idle_cash_pct": 83.9,
                "fast_gun_reserve_usd": 20.00,
                "clob_orders_verified": False,
                "clob_cache_stale": True,
                "clob_cache_age_sec": 95.0,
                "clob_cache_source": "state_pending_intents_fallback",
                "http_p50_ms": 62.0,
                "http_p90_ms": 178.0,
                "http_p99_ms": 240.0,
                "resting_orders": [
                    {
                        "side": "BUY",
                        "outcome": "YES",
                        "shares": 42.93,
                        "price": 0.99,
                        "notional_usd": 42.50,
                        "redeem_edge_usd": 0.43,
                        "est_bps_per_hr": 45.0,
                        "empty_ask_book": True,
                        "title": "Test Empty Ask Book Market",
                    }
                ],
                "harvester_funnel": {
                    "maker_posted": 25,
                    "maker_filled": 2,
                    "maker_fill_rate_pct": 8.0,
                    "taker_evaluated": 13,
                    "taker_executed": 0,
                    "ws_watch_tokens": 216,
                    "ws_snipe_emitted": 0,
                    "ft_rejection_reasons": {"SKIP_NOTIONAL_CAP": 7},
                    "taker_skip_counts": {"MAX_EVENT_NOTIONAL_CAP_REACHED": 3},
                },
            },
            "daily_projections": {
                "available": True,
                "projection_engine_version": "v8.1_full_throttle_riskless_velocity",
                "calibration_diagnostics": {"calibrated_mode": "empirical_funnel_and_config_gated"},
                "day1_rates": {"p25_daily_usd": 0.28, "p50_daily_usd": 0.80, "p75_daily_usd": 4.67},
                "empirical_realized_runrate": {"window_7d": {"avg_daily_pnl_usd": 0.44}, "window_24h": {"realized_pnl_usd": 0.26}},
                "unconstrained_capacity_ceiling_usd": {"horizons": {"day_1": {"p50_daily_pnl": 11.67}}},
                "horizons": {},
                "milestones": {},
            },
        })
        self.assertIn("[0-ASK BOOK!]", cli_txt)
        self.assertIn("CACHE=state_pending_intents_fallback(95s)", cli_txt)
        self.assertIn("HTTP p50/p90/p99=62ms/178ms/240ms", cli_txt)
        self.assertIn("Empirical vs Calib", cli_txt)
        self.assertNotIn("Nones", cli_txt)
        self.assertNotIn("Noned", cli_txt)

    def test_04_systemd_eth_cpuweight_fixed_v5_tier_slots_kept_and_lf_and_permission_gate(self) -> None:
        from src.paa_os.permissions import PermissionGate

        harv_unit = (REPO_ROOT / "systemd/polymarket-live-harvester.service").read_bytes()
        eth_unit = (REPO_ROOT / "systemd/polymarket-recorder-eth.service").read_bytes()
        for raw_b in (
            harv_unit,
            eth_unit,
            (REPO_ROOT / "scripts/polymarket_daily_projections.py").read_bytes(),
            (REPO_ROOT / "scripts/dominus_command_center.py").read_bytes(),
            Path(__file__).read_bytes(),
        ):
            self.assertNotIn(b"\r\n", raw_b)

        harv_txt = harv_unit.decode("utf-8")
        eth_txt = eth_unit.decode("utf-8")
        self.assertIn('Environment="PM_ENFORCE_V5_TIER_SLOTS=1"', harv_txt)
        self.assertIn("CPUWeight=1000", harv_txt)
        self.assertIn("IOWeight=1000", harv_txt)
        self.assertIn("Nice=-10", harv_txt)
        self.assertIn("MemorySwapMax=0", harv_txt)
        self.assertIn("CPUWeight=250", eth_txt)
        self.assertIn("IOWeight=250", eth_txt)
        self.assertNotIn("CPUWeight=1000", eth_txt)
        self.assertIn("MemorySwapMax=0", eth_txt)

        gate = PermissionGate()
        owned_paths = [
            "scripts/polymarket_daily_projections.py",
            "scripts/dominus_command_center.py",
            "systemd/polymarket-recorder-eth.service",
            "tests/test_v83_live_ops_audit_fixes.py",
            "DAILY_COMMAND_CENTER_REPORT.md",
        ]
        ok, reasons = gate.inspect_candidate_diff(changed_files=owned_paths, diff_text="")
        self.assertTrue(ok, f"PermissionGate rejected owned paths: {reasons}")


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
