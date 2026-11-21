#!/usr/bin/env python3
"""Unit and integration tests for Dominus Riskless PAA Command Center v7.0.0."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import dominus_command_center as dcc
from polymarket_research import stage_c_zero_loss_velocity as stage_c


def _write_json(path: pathlib.Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def _seed_local_fixture(
    root: pathlib.Path,
    *,
    clob_cache_age_sec: float = 4.0,
    omit_r1_from_paused: bool = True,
) -> None:
    now = time.time()
    cfg = {
        "schema_version": "7.0.0",
        "directional": {
            "riskless_only_mode": True,
        },
        "riskless_boxes": {
            "strict_pure_riskless_mode": True,
            "enable_s2_twap_lock_live": False,
            "enable_wprune1_weather_maker_live": True,
            "enable_v8_ws_flash_split_overround": True,
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "enable_v8_lp_2b_post_clinch_tail_lock": True,
            "enable_live_synth_split_router": True,
            "gatling_base_clip_d1_usd": 22.0,
            "gatling_base_clip_c1_usd": 20.0,
            "sll_zero_ask_max_clip_usd": 13.0,
            "paused_riskless_sleeves": [] if omit_r1_from_paused else [
                "SP2_NBA_ENDGAME_LOCK",
                "B2_BARRIER_NO_LOCK",
                "S2_EXACT_TWAP_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            ],
        },
        "risk_controller": {
            "max_event_pct_nav": 0.15,
        },
    }
    _write_json(root / "config" / "polymarket_strategy_and_risk.json", cfg)

    # Copy actual systemd unit definitions so offline cgroup/unit probe reads real repo files
    src_systemd = REPO_ROOT / "systemd"
    if src_systemd.is_dir():
        dst_systemd = root / "systemd"
        dst_systemd.mkdir(parents=True, exist_ok=True)
        for item in src_systemd.iterdir():
            if item.is_file():
                (dst_systemd / item.name).write_bytes(item.read_bytes())

    lh_state = {
        "bankroll": 263.94,
        "live_bankroll": 263.94,
        "total_account_equity": 263.94,
        "risk_halt": False,
        "risk_halt_reason": "",
        "active_positions": {},
        "pending_entry_intents": {},
        "closed_positions": [],
        "clob_open_orders_cache": {
            "ts": now - float(clob_cache_age_sec),
            "source": "clob_rest",
            "orders": [
                {
                    "id": "0xord_fresh_1",
                    "asset_id": "tok_yes_1",
                    "market": "mkt_1",
                    "side": "BUY",
                    "outcome": "Yes",
                    "price": "0.985",
                    "original_size": "20.0",
                    "size_matched": "0.0",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "title": "Test Resolved Market?",
                    "fifo_rank1": True,
                }
            ],
        },
        "live_riskless_funnel": {
            "candidates_received_total": 14,
            "ft_received": 9,
            "taker_executed": 2,
            "maker_posted": 6,
            "maker_filled": 2,
            "ft_rejected": 5,
            "http_400_tick_size_rejects": 2,
            "zero_fill_model_reasons": {
                "B3_BARRIER_MONO_BOX": "BARRIER_CONVERSION_OPPORTUNITY_BELOW_MIN_EDGE",
                "CAL1_TEMPORAL_MONOTONICITY": "PASSIVE_QUEUE_NO_FILL_YET",
            },
            "per_sleeve_funnel": {
                "BOND1_UMA_RESOLUTION_CARRY": {
                    "received": 8,
                    "executed": 2,
                    "maker_posted": 4,
                    "maker_filled": 2,
                    "rejected": 1,
                    "last_reason": "FILLED_OK",
                }
            },
        },
        "stage_b_telemetry": {
            "http_post_latencies_ms": [12.0, 24.0, 41.0],
        },
    }
    _write_json(root / "data" / "polymarket" / "live_harvester_state.json", lh_state)

    a124_state = {
        "updated_ts": now - 3.0,
        "cycle_count": 42,
        "spots": {"BTC": 94500.0, "ETH": 3450.0},
        "sleeves": {
            "B3_BARRIER_MONO_BOX": {"open": 0, "wins": 6, "losses": 0, "t1000_pnl": 18.4},
            "UMA_READY1_LIVENESS_PRIORITY": {"open": 0, "wins": 9, "losses": 0, "t1000_pnl": 27.1},
        },
        "live_bridge_telemetry": {
            "last_reasons": {
                "V7_FRECHET_POLYTOPE_ARB": "V7_FRECHET_ARB_BELOW_FEE_BUFFER",
                "GAS_CROSS_HORIZON_AND_LADDER_R0": "GAS_CORRIDOR_ZERO_ACTIVE_QUOTES",
            },
            "skips": {
                "V7_POLYTOPE_LP_ARB:LP_MARGIN_BELOW_THRESHOLD": 3,
            },
        },
    }
    _write_json(root / "data" / "polymarket" / "alpha124_shadow_state.json", a124_state)


class TestDominusCommandCenterV7(unittest.TestCase):
    def test_01_stage_c_sleeve_parity_and_strict_r0_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=3.0, omit_r1_from_paused=True)
            cache = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root))
            snap = cache.get(force=True)

            self.assertEqual(snap.get("dashboard_version"), "7.0.0")
            pm = snap["polymarket_live"]
            live_map = {row["sleeve"]: row for row in (pm.get("live_strategies") or [])}

            expected_active = (
                set(stage_c.PURE_RISKLESS_ALLOWED_LIVE_SLEEVES)
                | set(stage_c.STANDING_MANDATE_R0_BOX_SLEEVES)
                | set(stage_c.FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES)
            )
            expected_blocked = (
                set(stage_c.PURE_RISKLESS_BLOCKED_SLEEVES)
                | set(stage_c.GUARDED_R1_CANARY_SLEEVES)
            )
            self.assertEqual(len(expected_active), 49)
            self.assertEqual(len(expected_blocked), 26)
            self.assertEqual(expected_active & expected_blocked, set())

            for slv in expected_active:
                self.assertIn(slv, live_map, f"Missing active pure-R0 sleeve {slv}")
                self.assertTrue(
                    live_map[slv]["is_active_riskless"],
                    f"Pure-R0 sleeve {slv} must be active, got {live_map[slv]}",
                )

            import ast as _ast
            _probe_ast = _ast.parse(dcc.REMOTE_PROBE_PY)
            _blocked_in_probe = set()
            for _node in _ast.walk(_probe_ast):
                if isinstance(_node, _ast.Assign) and any(isinstance(t, _ast.Name) and t.id == "_PURE_RL_BLOCKED_D" for t in _node.targets):
                    _blocked_in_probe = set(_ast.literal_eval(_node.value))
                    break
            self.assertEqual(_blocked_in_probe, expected_blocked)
            for slv in expected_blocked:
                self.assertIn(slv, _blocked_in_probe, f"Blocked sleeve {slv} missing from _PURE_RL_BLOCKED_D")
                if slv in live_map:
                    self.assertFalse(live_map[slv]["is_active_riskless"], f"Blocked sleeve {slv} must be PAUSED")

            # Strict R0 quarantine must keep SP2, B2, S2_* disabled/paused even if omitted from paused_riskless_sleeves
            for r1_slv in (
                "SP2_NBA_ENDGAME_LOCK",
                "B2_BARRIER_NO_LOCK",
                "S2_EXACT_TWAP_LOCK",
                "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            ):
                self.assertIn(r1_slv, live_map)
                self.assertFalse(live_map[r1_slv]["is_active_riskless"])
                self.assertTrue(str(live_map[r1_slv]["desc"]).startswith("PAUSED"))

            sr0 = snap.get("strict_r0_enforcement") or {}
            self.assertTrue(sr0.get("riskless_only_mode"))
            self.assertTrue(sr0.get("strict_pure_riskless_mode"))
            self.assertEqual(sr0.get("worst_case_payoff_invariant"), ">= $0.00")
            self.assertFalse(sr0.get("enable_s2_twap_lock_live"))
            self.assertTrue(sr0.get("all_r1_disabled"))
            self.assertGreaterEqual(int(sr0.get("pure_r0_active_count", 0)), 49)
            for key in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
                self.assertEqual((sr0.get("guarded_r1_sleeves") or {}).get(key, {}).get("status"), "DISABLED")

            # Check updated catalog & comparison matrix (no stale V2_GATED_PCL002 on promoted models)
            self.assertNotIn("UMA_READY1_LIVENESS_PRIORITY", dcc._CLIENT_RECTIFIABLE_SHADOW_CATALOG)
            self.assertNotIn("B3_BARRIER_MONO_BOX", dcc._CLIENT_RECTIFIABLE_SHADOW_CATALOG)
            scm = {r["strategy_key"]: r for r in (snap.get("strategy_comparison_matrix") or {}).get("rows") or []}
            self.assertEqual(scm["BARRIER_PYTH_LOCKS"]["real_trading"]["gate"], "LIVE ACTIVE")
            self.assertIn("R0_NEW_MATH_PILLARS", scm)
            self.assertEqual(scm["R0_NEW_MATH_PILLARS"]["real_trading"]["gate"], "LIVE ACTIVE")

    def test_02_zero_fill_model_reasons_and_scale_clip_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=3.0)
            snap = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)
            pm = snap["polymarket_live"]
            hf = pm["harvester_funnel"]

            zf_reasons = hf.get("zero_fill_model_reasons") or {}
            self.assertEqual(zf_reasons.get("B3_BARRIER_MONO_BOX"), "BARRIER_CONVERSION_OPPORTUNITY_BELOW_MIN_EDGE")
            self.assertEqual(zf_reasons.get("V7_FRECHET_POLYTOPE_ARB"), "V7_FRECHET_ARB_BELOW_FEE_BUFFER")
            self.assertEqual(zf_reasons.get("V7_POLYTOPE_LP_ARB"), "LP_MARGIN_BELOW_THRESHOLD")
            self.assertEqual(zf_reasons.get("SP2_NBA_ENDGAME_LOCK"), "STRICT_R0_GUARDED_R1_QUARANTINED")
            self.assertEqual(int(hf.get("http_400_tick_size_rejects", -1)), 2)

            sc = hf.get("scale_clip_params") or {}
            self.assertAlmostEqual(float(sc.get("d1_clip_usd", 0.0)), 22.0, places=2)
            self.assertAlmostEqual(float(sc.get("c1_clip_usd", 0.0)), 20.0, places=2)
            self.assertAlmostEqual(float(sc.get("bond1_zero_ask_clip_usd", 0.0)), 13.0, places=2)
            self.assertTrue(hf.get("zero_fill_reason_counts"))

            live_map = {row["sleeve"]: row for row in (pm.get("live_strategies") or [])}
            self.assertEqual(live_map["V7_FRECHET_POLYTOPE_ARB"].get("zero_fill_reason"), "V7_FRECHET_ARB_BELOW_FEE_BUFFER")

    def test_03_clob_cache_fresh_vs_stale_and_additive_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=3.0)
            snap_fresh = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)
            pm_f = snap_fresh["polymarket_live"]
            self.assertFalse(pm_f["clob_cache_stale"])
            self.assertTrue(pm_f["clob_orders_verified"])
            self.assertEqual(float(pm_f["clob_cache_threshold_sec"]), 15.0)
            self.assertEqual(int(pm_f["clob_cache_order_count"]), 1)
            self.assertIn("live_harvester_state.json", str(pm_f["clob_cache_path"]))

            _seed_local_fixture(root, clob_cache_age_sec=35.0)
            snap_stale = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)
            pm_s = snap_stale["polymarket_live"]
            self.assertTrue(pm_s["clob_cache_stale"])
            self.assertFalse(pm_s["clob_orders_verified"])
            self.assertGreaterEqual(float(pm_s["clob_cache_age_sec"]), 15.0)

            # Boundary precision: evaluate > 15.0 BEFORE rounding to 1 decimal place
            lh_path = root / "data" / "polymarket" / "live_harvester_state.json"
            lh_obj = json.loads(lh_path.read_text(encoding="utf-8"))
            lh_obj["_mock_clob_cache_age_sec"] = 14.99
            lh_path.write_text(json.dumps(lh_obj), encoding="utf-8")
            pm_1499 = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)["polymarket_live"]
            self.assertFalse(pm_1499["clob_cache_stale"])
            self.assertTrue(pm_1499["clob_orders_verified"])

            lh_obj["_mock_clob_cache_age_sec"] = 15.01
            lh_path.write_text(json.dumps(lh_obj), encoding="utf-8")
            pm_1501 = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)["polymarket_live"]
            self.assertTrue(pm_1501["clob_cache_stale"])
            self.assertFalse(pm_1501["clob_orders_verified"])

    def test_04_host_health_oom_memory_swap_max_and_cross_venue_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=2.0)
            old_oom = os.environ.get("DOMINUS_TEST_OOM_KILLS")
            os.environ["DOMINUS_TEST_OOM_KILLS"] = "0"
            try:
                snap = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)
            finally:
                if old_oom is None:
                    os.environ.pop("DOMINUS_TEST_OOM_KILLS", None)
                else:
                    os.environ["DOMINUS_TEST_OOM_KILLS"] = old_oom

            ft_sysd = (snap.get("full_throttle") or {}).get("systemd") or {}
            self.assertAlmostEqual(float(ft_sysd.get("memory_max_mib", 0.0)), 384.0, places=1)

            hh = snap.get("host_health") or {}
            self.assertEqual(int(hh.get("oom_kills_since_boot", -1)), 0)
            self.assertTrue(hh.get("memory_swap_max_zero_verified"))
            self.assertGreaterEqual(int(hh.get("swapless_units_checked", 0)), 8)
            self.assertEqual(hh.get("swapless_units_checked"), hh.get("swapless_units_compliant"))

            xv_prot = hh.get("cross_venue_shadow_protected") or {}
            self.assertEqual(xv_prot.get("unit"), "polymarket-cross-venue-shadow.service")
            self.assertTrue(xv_prot.get("protected_uptime_unit"))
            self.assertTrue(xv_prot.get("untouched"))
            self.assertTrue(xv_prot.get("memory_swap_max_zero"))

            sd_by_unit = {row.get("unit"): row for row in (hh.get("services_detail") or [])}
            self.assertIn("polymarket-cross-venue-shadow.service", sd_by_unit)
            self.assertTrue(sd_by_unit["polymarket-cross-venue-shadow.service"].get("protected_uptime_unit"))
            self.assertFalse(sd_by_unit["polymarket-live-harvester.service"].get("protected_uptime_unit"))

    def test_05_html_js_cli_http_server_lf_and_permission_gate(self) -> None:
        for tok in (
            "DOMINUS — RISKLESS PAA COMMAND CENTER v7.0",
            "100% STRICT R0 LOCK",
            "strict_r0_guard_strip",
            "pm_zero_fill_strip",
            "host_health_strip",
            "host_health_rows",
            "CLOB Cache: VERIFIED",
            "polymarket-cross-venue-shadow.service",
        ):
            self.assertIn(tok, dcc.HTML_PAGE)

        # JS syntax verification via node --check
        m = re.search(r"<script>(.*?)</script>", dcc.HTML_PAGE, re.DOTALL)
        self.assertIsNotNone(m)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
            tf.write(m.group(1))
            js_path = tf.name
        try:
            res = subprocess.run(["node", "--check", js_path], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"node --check failed: {res.stderr}")
        finally:
            os.unlink(js_path)

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=3.0)
            cache = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root))
            snap = cache.get(force=True)

            cli = dcc.format_cli_summary(snap)
            for tok in (
                "DOMINUS RISKLESS PAA COMMAND CENTER v7.0 (STRICT-R0)",
                "Strict R0 Gate",
                "SP2/B2/S2_*=DISABLED",
                "Host/OOM Health",
                "MemorySwapMax=0B Verified=True",
                "Zero-Fill Audit",
                "HTTP400Tick=2",
                "SCALE_Clip(D1=$22, C1=$20, SLL=$13)",
            ):
                self.assertIn(tok, cli)
            self.assertNotIn("Nones", cli)
            self.assertNotIn("Noned", cli)

            # In-process HTTP / and /api/snapshot check (avoids Windows WinError 5 subprocess spawn)
            class _MiniHandler(BaseHTTPRequestHandler):
                def do_GET(self) -> None:
                    if self.path.startswith("/api/snapshot"):
                        body = json.dumps(cache.get(force=False)).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        body = dcc.HTML_PAGE.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)

                def log_message(self, fmt: str, *a: Any) -> None:
                    return

            srv = ThreadingHTTPServer(("127.0.0.1", 0), _MiniHandler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3.0) as r1:
                    self.assertEqual(r1.status, 200)
                    html_txt = r1.read().decode("utf-8")
                    self.assertIn("strict_r0_guard_strip", html_txt)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/snapshot", timeout=3.0) as r2:
                    self.assertEqual(r2.status, 200)
                    api_snap = json.loads(r2.read().decode("utf-8"))
                    self.assertEqual(api_snap["dashboard_version"], "7.0.0")
                    self.assertIn("strict_r0_enforcement", api_snap)
                    self.assertIn("host_health", api_snap)
            finally:
                srv.shutdown()
                srv.server_close()

        # Verify LF line endings & PermissionGate compliance
        dcc_bytes = (REPO_ROOT / "scripts" / "dominus_command_center.py").read_bytes()
        self.assertEqual(dcc_bytes.count(b"\r\n"), 0)
        from paa_os.permissions import PermissionGate
        diff_blob = "\n".join("+" + ln for ln in dcc_bytes.decode("utf-8").splitlines())
        gate_ok, gate_reasons = PermissionGate().inspect_candidate_diff(
            ["scripts/dominus_command_center.py", "tests/test_dominus_command_center.py"],
            diff_blob,
        )
        self.assertTrue(gate_ok, f"PermissionGate rejected diff: {gate_reasons}")

    def test_06_cli_summary_none_safe_and_zero_fill_governance_precedence(self) -> None:
        # 1. Governance precedence: paused/quarantined live sleeve overrides stale alpha124 shadow reason when omitted from live_harvester_state
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            _seed_local_fixture(root, clob_cache_age_sec=3.0)
            cfg_p = root / "config" / "polymarket_strategy_and_risk.json"
            cfg_obj = json.loads(cfg_p.read_text(encoding="utf-8"))
            cfg_obj["riskless_boxes"]["paused_riskless_sleeves"] = ["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"]
            cfg_p.write_text(json.dumps(cfg_obj), encoding="utf-8")

            lh_p = root / "data" / "polymarket" / "live_harvester_state.json"
            lh_obj = json.loads(lh_p.read_text(encoding="utf-8"))
            lh_obj["live_riskless_funnel"]["zero_fill_model_reasons"].pop("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", None)
            lh_p.write_text(json.dumps(lh_obj), encoding="utf-8")

            a124_p = root / "data" / "polymarket" / "alpha124_shadow_state.json"
            a124_obj = json.loads(a124_p.read_text(encoding="utf-8"))
            a124_obj["live_bridge_telemetry"]["last_reasons"]["SP2_NBA_ENDGAME_LOCK"] = "STALE_SHADOW_REASON_SP2"
            a124_obj["live_bridge_telemetry"]["last_reasons"]["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"] = "STALE_SHADOW_REASON_CAL1"
            a124_p.write_text(json.dumps(a124_obj), encoding="utf-8")

            snap = dcc.SnapshotCache(host="local", start_bg=False, local_root=str(root)).get(force=True)
            hf = snap["polymarket_live"]["harvester_funnel"]
            zf = hf.get("zero_fill_model_reasons") or {}
            self.assertEqual(zf.get("SP2_NBA_ENDGAME_LOCK"), "STRICT_R0_GUARDED_R1_QUARANTINED")
            self.assertEqual(zf.get("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"), "PAUSED_BY_GOVERNANCE")

        # 2. format_cli_summary None-safety & short load_avg
        none_payload: Dict[str, Any] = {
            "fetched_at_utc": None,
            "load_avg": [1.2],
            "mem_mb": {"available": None, "total": None, "swap_total": None},
            "host_health": {"memory_swap_max_zero_verified": None, "swapless_units_compliant": None, "swapless_units_checked": None, "oom_kills_since_boot": None},
            "polymarket_live": {
                "quoting_cash_usd": None, "quoting_utilization_pct": None, "idle_cash_usd": None, "free_cash_usd": None,
                "idle_cash_pct": None, "fast_gun_reserve_usd": None, "resting_redeem_edge_usd": None,
                "pure_riskless_wins": None, "pure_riskless_losses": None, "pure_riskless_wr_pct": None,
                "pure_riskless_pnl_usd": None, "post_lock_losses": None, "epoch_wins": None, "epoch_losses": None, "epoch_net_pnl_usd": None,
                "resting_orders": [{"side": "BUY", "outcome": "Yes", "shares": None, "price": None, "notional_usd": None, "redeem_edge_usd": None, "est_bps_per_hr": None, "title": None}],
                "harvester_funnel": {"maker_filled": None, "maker_posted": None, "taker_executed": None, "taker_evaluated": None, "ws_snipe_emitted": None, "ws_watch_tokens": None, "http_400_tick_size_rejects": None, "scale_clip_params": {"d1_clip_usd": None, "c1_clip_usd": None, "bond1_zero_ask_clip_usd": None}},
            },
            "full_throttle": {
                "systemd": {"memory_max_mib": None, "result": None},
                "universe_census": {"total_observable_events": None, "total_observable_markets": None, "active_unclosed_markets": None, "total_tradable_outcome_tokens": None, "negrisk_events": None, "augmented_negrisk_events": None, "graph_total_edges": None},
                "opportunity_metrics": {"total_candidates_evaluated": None, "rule_mismatch_rejections_prevented": None},
                "family_matrix": [{"family_code": None, "family_name": None, "inspected": None, "class_a_b": None, "class_c": None, "rule_traps_blocked": None, "dormant_store_count": None}],
                "family_l_maker_shadow": {"net_post_adverse_shadow_pnl_ex_rebate_usd": None, "estimated_maker_rebate_15_to_25pct_usd": None},
            },
            "strategy_comparison_matrix": {"rows": [{"strategy_key": None, "real_trading": {"gate": None, "realized_wallet_pnl_usd": None}, "realistic_shadow": {"inspected": None, "proven_class_a_b": None, "shadow_open_or_resting": None, "shadow_net_pnl_usd": None}}]},
            "daily_projections": {"available": True, "horizons": {"day_30": {"p25_equity": None, "p50_equity": None, "p75_equity": None, "p50_net_after_vm_usd": None}, "day_90": {"p25_equity": None, "p50_equity": None, "p75_equity": None}}},
            "riskless_radar": {"summary": {"active_markets_scanned": None, "fee_free_markets": None, "top_bps_per_hr": None}, "opportunities": [{"bucket": None, "entry_px": None, "edge_bps": None, "bps_per_hr": None, "title": None}]},
            "alpha124": {"v52_catalog": {"binaries_monitored": None}, "zero_loss_t1000_pnl_usd": None, "sleeves": [{"sleeve": None, "open": 1, "wins": None, "losses": None, "grad8_progress": None, "t1000_pnl_usd": None}]},
            "paa_autonomy": {"budget_and_resources": {"daily_ai_cost_usd": None, "max_daily_ai_cost_usd": None}, "zero_trust": {"fresh_session_pct": None, "max_context_pct": None}},
            "stage_b_attribution": {"north_star_kpis": {"kpi_1_net_economic_pnl_usd": None, "kpi_1_wallet_gain_before_ops_usd": None, "kpi_1_prorated_ops_cost_usd": None, "kpi_2_net_pnl_per_1000_usd": None, "kpi_3_bps_per_capital_hour": None, "kpi_3_occupied_capital_hours": None}},
            "v6_expansion": {"l2_recorder": {"frames_recorded": None, "archive_mb": None}},
        }
        summary = dcc.format_cli_summary(none_payload)
        self.assertIn("DOMINUS RISKLESS PAA COMMAND CENTER v7.0 (STRICT-R0)", summary)
        self.assertIn("1.2 (0, 0)", summary)

    def test_07_remote_probe_resilience_against_malformed_state_and_config(self) -> None:
        required_sections = (
            "fetched_at_utc",
            "host_health",
            "strategy_config",
            "strict_r0_enforcement",
            "polymarket_live",
            "alpha124",
            "paa_autonomy",
            "full_throttle",
            "daily_projections",
            "strategy_comparison_matrix",
            "v6_expansion",
        )

        # 1. File-level corrupt/empty/null/list live_harvester_state.json must degrade polymarket_live to {} without crashing the probe
        for case_name, lh_raw in (
            ("empty_0_bytes", ""),
            ("truncated_json", '{"live_bankroll": "abc'),
            ("json_null", "null"),
            ("json_list", "[]"),
        ):
            with self.subTest(lh_file_case=case_name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = pathlib.Path(tmp)
                    _seed_local_fixture(root, clob_cache_age_sec=3.0)
                    (root / "data" / "polymarket" / "live_harvester_state.json").write_text(lh_raw, encoding="utf-8")
                    snap = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(root)).get(force=True)
                    self.assertNotIn("error", snap, f"{case_name} crashed probe: {snap}")
                    self.assertEqual(snap.get("dashboard_version"), "7.0.0")
                    self.assertEqual(snap.get("polymarket_live"), {})
                    for sec in required_sections:
                        self.assertIn(sec, snap, f"{case_name} missing section {sec}")
                    self.assertGreaterEqual(len(snap), 28)
                    self.assertIn("DOMINUS RISKLESS PAA COMMAND CENTER v7.0", dcc.format_cli_summary(snap))

        # 2. Field-level non-dict list elements, non-numeric strings, and malformed subfields in live_harvester_state.json
        field_cases = (
            (
                "closed_none_and_bad_elems",
                {
                    "live_bankroll": 125.50,
                    "closed_positions": [None, "bad", 123, {"status": "CLOSED", "net_pnl_usd": "bad", "fee_usd": "bad"}],
                },
            ),
            (
                "bad_numeric_and_subfields",
                {
                    "live_bankroll": "bad",
                    "high_water_mark_equity": "nan",
                    "max_exposure": "bad",
                    "trades_this_hour": "bad",
                    "fast_gun_reserve_usd": "bad",
                    "active_positions": ["bad"],
                    "pending_entry_intents": "bad",
                    "live_riskless_funnel": ["bad"],
                    "ft_live_funnel": "bad",
                    "risk_state": "bad",
                },
            ),
            (
                "active_pos_none_and_bad_numerics",
                {
                    "live_bankroll": "bad",
                    "active_positions": {
                        "p_none": None,
                        "p_bad": {
                            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                            "remaining_shares": "bad",
                            "notional_usd": "bad",
                            "target_exit_price": "bad",
                            "best_bid": "bad",
                            "best_ask": "bad",
                        },
                    },
                    "pending_entry_intents": {
                        "i_none": None,
                        "i_bad": {
                            "notional_usd": "bad",
                            "heartbeat_ts": "bad",
                            "ts": "bad",
                            "best_ask": "bad",
                        },
                    },
                },
            ),
        )
        for case_name, lh_obj in field_cases:
            with self.subTest(lh_field_case=case_name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = pathlib.Path(tmp)
                    _seed_local_fixture(root, clob_cache_age_sec=3.0)
                    _write_json(root / "data" / "polymarket" / "live_harvester_state.json", lh_obj)
                    snap = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(root)).get(force=True)
                    self.assertNotIn("error", snap, f"{case_name} crashed probe: {snap}")
                    self.assertEqual(snap.get("dashboard_version"), "7.0.0")
                    for sec in required_sections:
                        self.assertIn(sec, snap, f"{case_name} missing section {sec}")
                    self.assertGreaterEqual(len(snap), 28)
                    pm = snap["polymarket_live"]
                    self.assertTrue(isinstance(pm, dict) and len(pm) > 0)
                    if lh_obj.get("live_bankroll") == "bad":
                        self.assertEqual(pm.get("state_bankroll_usd"), 0.0)
                    self.assertIn("DOMINUS RISKLESS PAA COMMAND CENTER v7.0", dcc.format_cli_summary(snap))

        # 3. Non-dict / malformed config/polymarket_strategy_and_risk.json and alpha124_shadow_state.json
        cfg_cases = (
            ("cfg_null", "null"),
            ("cfg_list", "[]"),
            ("cfg_corrupt", "{bad"),
            (
                "cfg_malformed_subfields",
                json.dumps({
                    "schema_version": "7.0.0",
                    "directional": ["bad"],
                    "riskless_boxes": "bad",
                    "risk_controller": [],
                    "sizing_tiers": "bad",
                    "routing": None,
                    "exit_supervisor": 123,
                }),
            ),
            (
                "cfg_malformed_riskless_floats_and_a124_subfields",
                json.dumps({
                    "schema_version": "7.0.0",
                    "directional": {"riskless_only_mode": True},
                    "riskless_boxes": {
                        "strict_pure_riskless_mode": True,
                        "d1_max_box_cost_net": "bad",
                        "cm_b3_max_walk_cap": "bad",
                        "v8_lp_2a_max_tte_days": "bad",
                        "synth_split_min_savings_bps": "bad",
                        "synth_split_min_opp_depth_mult": "bad",
                        "enable_v8_lp_2a_cover_floor_complete_set": True,
                        "enable_live_synth_split_router": True,
                    },
                }),
            ),
        )
        for case_name, cfg_raw in cfg_cases:
            with self.subTest(cfg_case=case_name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = pathlib.Path(tmp)
                    _seed_local_fixture(root, clob_cache_age_sec=3.0)
                    (root / "config" / "polymarket_strategy_and_risk.json").write_text(cfg_raw, encoding="utf-8")
                    if case_name == "cfg_malformed_riskless_floats_and_a124_subfields":
                        _write_json(
                            root / "data" / "polymarket" / "alpha124_shadow_state.json",
                            {
                                "by_sleeve": ["bad"],
                                "open_positions": 123,
                                "recent_closed_positions": "bad",
                                "pending_maker_anchors": 123,
                                "pending_zero_fee_maker_anchors": "bad",
                                "pending_maker_orders": "bad",
                                "spots": {"BTC": "bad", "ETH": 3100.5, "SOL": None, "XRP": True, "XAU": float("nan") if False else "inf"},
                            },
                        )
                    else:
                        (root / "data" / "polymarket" / "alpha124_shadow_state.json").write_text("null", encoding="utf-8")
                    snap = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(root)).get(force=True)
                    self.assertNotIn("error", snap, f"{case_name} crashed probe: {snap}")
                    self.assertEqual(snap.get("dashboard_version"), "7.0.0")
                    for sec in required_sections:
                        self.assertIn(sec, snap, f"{case_name} missing section {sec}")
                    self.assertGreaterEqual(len(snap), 28)
                    if case_name == "cfg_malformed_riskless_floats_and_a124_subfields":
                        spots = (snap.get("alpha124") or {}).get("spots") or {}
                        self.assertEqual(spots.get("ETH"), 3100.5)
                        self.assertNotIn("BTC", spots)
                        self.assertNotIn("SOL", spots)
                        self.assertNotIn("XRP", spots)
                        self.assertNotIn("XAU", spots)
                    self.assertIn("DOMINUS RISKLESS PAA COMMAND CENTER v7.0", dcc.format_cli_summary(snap))


if __name__ == "__main__":
    unittest.main()
