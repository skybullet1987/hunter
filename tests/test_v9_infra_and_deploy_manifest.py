from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "scripts") not in sys.path:
    sys.path.append(str(PROJECT_ROOT / "scripts"))

import deploy_polymarket_live as deploy_mod  # noqa: E402
import dominus_command_center as cc_mod  # noqa: E402
import polymarket_daily_projections as proj_mod  # noqa: E402
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate, load_autonomy_config  # noqa: E402


INFRA_OWNED_FILES = (
    "systemd/polymarket-live-harvester.service",
    "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf",
    "systemd/polymarket-alpha124-shadow.service",
    "systemd/polymarket-alpha124-shadow.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder.service",
    "systemd/polymarket-recorder.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder-eth.service",
    "systemd/polymarket-recorder-eth.service.d/90-v50-tuning.conf",
    "systemd/polymarket-full-throttle-sweep.service",
    "systemd/polymarket-full-throttle-sweep.service.d/90-v50-tuning.conf",
    "systemd/polymarket-paa-6h-eval.service",
    "systemd/polymarket-paa-daily-report.service",
    "systemd/polymarket-paa-director.service",
    "systemd/polymarket-paa-hourly-opt.service",
    "systemd/polymarket-paa-monitor.service",
    "systemd/polymarket-paa-supervisor.service",
    "systemd/polymarket-paa-watchdog.service",
    "systemd/polymarket-paa-weekly-review.service",
    "scripts/deploy_polymarket_live.py",
    "scripts/dominus_command_center.py",
    "scripts/polymarket_daily_projections.py",
    "tests/test_v9_infra_and_deploy_manifest.py",
)

TRACKED_TUNING_DROPIN_FILES = (
    "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf",
    "systemd/polymarket-alpha124-shadow.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder.service.d/90-v50-tuning.conf",
    "systemd/polymarket-recorder-eth.service.d/90-v50-tuning.conf",
    "systemd/polymarket-full-throttle-sweep.service.d/90-v50-tuning.conf",
)


def _parse_systemd_kv(text: str) -> dict[str, list[str]]:
    kv: dict[str, list[str]] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            kv.setdefault(k.strip(), []).append(v.strip())
    return kv


def _run_offline_probe_inproc(root: Path) -> dict:
    old_root = os.environ.get("DOMINUS_QUANT_ROOT")
    old_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
    old_ep = os.environ.get("DOMINUS_TEST_CC_EPOCH")
    os.environ["DOMINUS_QUANT_ROOT"] = str(root)
    os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
    if (root / "data/polymarket/cc_live_epoch.json").exists():
        os.environ["DOMINUS_TEST_CC_EPOCH"] = "1"
    buf = io.StringIO()
    saved_src = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
    try:
        with redirect_stdout(buf):
            exec(compile(cc_mod.REMOTE_PROBE_PY, "<REMOTE_PROBE_PY>", "exec"), {"__name__": "__main__", "_PERSIST": {}})
    finally:
        for mk in [k for k in list(sys.modules.keys()) if k == "src" or k.startswith("src.")]:
            if mk not in saved_src:
                sys.modules.pop(mk, None)
        sys.modules.update(saved_src)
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


class TestV9InfraAndDeployManifest(unittest.TestCase):
    def test_01_systemd_cpu_hierarchy_dropins_and_lf_invariants(self) -> None:
        harvester_base = (PROJECT_ROOT / "systemd/polymarket-live-harvester.service").read_text(encoding="utf-8")
        self.assertIn('Environment="PM_ENFORCE_V5_TIER_SLOTS=1"', harvester_base)

        harvester_dropin = _parse_systemd_kv(
            (PROJECT_ROOT / "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
        )
        self.assertEqual(harvester_dropin.get("CPUWeight"), ["2000"])
        self.assertEqual(harvester_dropin.get("IOWeight"), ["1000"])
        self.assertEqual(harvester_dropin.get("Nice"), ["-10"])
        self.assertEqual(harvester_dropin.get("CPUAffinity"), [""])
        self.assertEqual(harvester_dropin.get("MemoryHigh"), ["750M"])
        self.assertEqual(harvester_dropin.get("MemoryMax"), ["950M"])
        self.assertEqual(harvester_dropin.get("MemorySwapMax"), ["0"])

        a124_dropin = _parse_systemd_kv(
            (PROJECT_ROOT / "systemd/polymarket-alpha124-shadow.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
        )
        self.assertEqual(a124_dropin.get("CPUWeight"), ["40"])
        self.assertEqual(a124_dropin.get("Nice"), ["10"])
        self.assertEqual(a124_dropin.get("CPUAffinity"), [""])
        self.assertEqual(a124_dropin.get("MemorySwapMax"), ["0"])

        for rec_dropin_rel in (
            "systemd/polymarket-recorder.service.d/90-v50-tuning.conf",
            "systemd/polymarket-recorder-eth.service.d/90-v50-tuning.conf",
        ):
            rec_kv = _parse_systemd_kv((PROJECT_ROOT / rec_dropin_rel).read_text(encoding="utf-8"))
            self.assertEqual(rec_kv.get("CPUWeight"), ["60"], rec_dropin_rel)
            self.assertEqual(rec_kv.get("Nice"), ["5"], rec_dropin_rel)
            self.assertEqual(rec_kv.get("CPUAffinity"), [""], rec_dropin_rel)
            self.assertEqual(rec_kv.get("MemorySwapMax"), ["0"], rec_dropin_rel)

        sweep_kv = _parse_systemd_kv(
            (PROJECT_ROOT / "systemd/polymarket-full-throttle-sweep.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
        )
        self.assertEqual(sweep_kv.get("CPUWeight"), ["25"])
        self.assertEqual(sweep_kv.get("Nice"), ["15"])
        self.assertEqual(sweep_kv.get("MemorySwapMax"), ["0"])

        for paa_unit in deploy_mod.PAA_TIMER_SERVICE_UNITS:
            paa_kv = _parse_systemd_kv((PROJECT_ROOT / "systemd" / paa_unit).read_text(encoding="utf-8"))
            self.assertEqual(paa_kv.get("CPUWeight"), ["25"], paa_unit)
            self.assertEqual(paa_kv.get("Nice"), ["15"], paa_unit)
            self.assertEqual(paa_kv.get("MemorySwapMax"), ["0"], paa_unit)

        # Ensure zero active single-core CPUAffinity=0 / CPUAffinity=1 directives exist anywhere under systemd/
        for unit_file in (PROJECT_ROOT / "systemd").rglob("*"):
            if unit_file.is_file():
                kv = _parse_systemd_kv(unit_file.read_text(encoding="utf-8"))
                for aff_val in kv.get("CPUAffinity", []):
                    self.assertNotIn(aff_val, ("0", "1"), f"Single-core pin in {unit_file}")

        # Verify strict LF (0 CRLF bytes) across all @infra-release owned files
        for rel in INFRA_OWNED_FILES:
            raw = (PROJECT_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

    def test_02_reconcile_user_systemd_dropins_fixes_kraken_priority_inversion_and_preserves_stage_g(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            user_sysd = tmp_path / "systemd_user"
            backup_dir = tmp_path / "backup_dropins"

            # Mirror the exact broken kraken-finland drop-in state discovered by @live-forensics (#9)
            broken_fixtures = {
                "polymarket-live-harvester.service.d/50-cpu-pin.conf": "[Service]\nCPUAffinity=0\nNice=-5\n",
                "polymarket-live-harvester.service.d/90-v50-tuning.conf": "[Service]\nCPUWeight=400\nMemorySwapMax=0\n",
                "polymarket-recorder-eth.service.d/50-cpu-pin.conf": "[Service]\nCPUAffinity=0\nCPUWeight=10000\n",
                "polymarket-recorder.service.d/50-cpu-pin.conf": "[Service]\nCPUAffinity=1\nNice=0\nIOWeight=1000\n",
                "polymarket-recorder.service.d/90-v50-tuning.conf": "[Service]\nCPUWeight=150\nMemorySwapMax=0\n",
                "polymarket-alpha124-shadow.service.d/50-cpu-pin.conf": "[Service]\nCPUAffinity=1\n",
                "polymarket-alpha124-shadow.service.d/90-v50-tuning.conf": "[Service]\nCPUWeight=100\nMemorySwapMax=0\n",
                "polymarket-cross-venue-shadow.service.d/90-v50-tuning.conf": (
                    "[Service]\nMemoryHigh=380M\nMemoryMax=450M\nMemorySwapMax=0\nCPUWeight=150\n"
                ),
            }
            for rel_p, content in broken_fixtures.items():
                fp = user_sysd / rel_p
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(content, encoding="utf-8")

            xv_dropin_path = user_sysd / "polymarket-cross-venue-shadow.service.d/90-v50-tuning.conf"
            xv_bytes_before = xv_dropin_path.read_bytes()

            changed_units_1 = deploy_mod.reconcile_user_systemd_dropins(
                user_sysd,
                backup_dir=backup_dir,
            )
            self.assertIn("polymarket-live-harvester.service", changed_units_1)
            for unit_name in (
                "polymarket-live-harvester.service",
                "polymarket-recorder-eth.service",
                "polymarket-recorder.service",
                "polymarket-alpha124-shadow.service",
            ):
                self.assertFalse((user_sysd / f"{unit_name}.d/50-cpu-pin.conf").exists())
                self.assertTrue((backup_dir / f"{unit_name}.d/50-cpu-pin.conf").exists())

            harv_after = _parse_systemd_kv(
                (user_sysd / "polymarket-live-harvester.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
            )
            self.assertEqual(harv_after.get("CPUWeight"), ["2000"])
            self.assertEqual(harv_after.get("IOWeight"), ["1000"])
            self.assertEqual(harv_after.get("Nice"), ["-10"])
            self.assertEqual(harv_after.get("CPUAffinity"), [""])

            for paa_u in deploy_mod.PAA_TIMER_SERVICE_UNITS:
                paa_drop = user_sysd / f"{paa_u}.d/90-v50-tuning.conf"
                self.assertTrue(paa_drop.exists(), paa_u)
                paa_kv = _parse_systemd_kv(paa_drop.read_text(encoding="utf-8"))
                self.assertEqual(paa_kv.get("CPUWeight"), ["25"])
                self.assertEqual(paa_kv.get("Nice"), ["15"])

            # Stage G 59.7h uptime protection: polymarket-cross-venue-shadow.service MUST NOT be touched or flagged!
            self.assertEqual(xv_dropin_path.read_bytes(), xv_bytes_before)
            self.assertNotIn("polymarket-cross-venue-shadow.service", changed_units_1)

            # Second run must be 100% idempotent
            changed_units_2 = deploy_mod.reconcile_user_systemd_dropins(
                user_sysd,
                backup_dir=backup_dir,
            )
            self.assertEqual(changed_units_2, [])

    def test_03_deploy_manifest_v9_suites_and_cross_venue_restart_guard(self) -> None:
        manifest_set = set(deploy_mod.DEPLOY_MANIFEST)
        self.assertEqual(len(deploy_mod.DEPLOY_MANIFEST), len(manifest_set), "Duplicate entries in DEPLOY_MANIFEST")

        expected_v9_suites = (
            "tests/test_v9_gatling_sizing_and_fanout.py",
            "tests/test_v9_harvester_ws_and_latency.py",
            "tests/test_v9_bridge_and_engine_synergy.py",
            "tests/test_v9_infra_and_deploy_manifest.py",
        )
        for suite_rel in expected_v9_suites:
            self.assertIn(suite_rel, manifest_set)

        for dropin_rel in TRACKED_TUNING_DROPIN_FILES:
            self.assertIn(dropin_rel, manifest_set)

        # Verify all locally existing manifest entries pass verify_local_manifest (including riskless_only_mode == True)
        existing_manifest = tuple(r for r in deploy_mod.DEPLOY_MANIFEST if (PROJECT_ROOT / r).exists())
        digests = deploy_mod.verify_local_manifest(existing_manifest)
        self.assertGreaterEqual(len(digests), 165)

        self.assertIn("polymarket-cross-venue-shadow.service", deploy_mod.PROTECTED_UPTIME_UNITS)
        base_hashes = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        cand_hashes = dict(base_hashes)
        for non_xv_rel in (
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "systemd/polymarket-live-harvester.service.d/90-v50-tuning.conf",
            "scripts/deploy_polymarket_live.py",
            "scripts/dominus_command_center.py",
            "scripts/polymarket_daily_projections.py",
            *expected_v9_suites,
        ):
            cand_hashes[non_xv_rel] = "sha_new"
        self.assertFalse(deploy_mod.compute_cross_venue_code_changed(deploy_mod.DEPLOY_MANIFEST, base_hashes, cand_hashes))

        cand_with_xv = dict(cand_hashes)
        cand_with_xv["src/polymarket_research/cross_venue_riskless_shadow.py"] = "sha_xv_new"
        self.assertTrue(
            deploy_mod.compute_cross_venue_code_changed(deploy_mod.DEPLOY_MANIFEST, base_hashes, cand_with_xv)
        )

        deploy_src = (PROJECT_ROOT / "scripts/deploy_polymarket_live.py").read_text(encoding="utf-8")
        self.assertIn("['systemctl', '--user', 'daemon-reload']", deploy_src)
        self.assertIn("sync_remote_systemd_base_units", deploy_src)
        self.assertIn("should_restart_cross_venue_shadow", deploy_src)

    def test_04_command_center_and_projections_scale_fast_gun_fanout_and_lp2a_dedupe(self) -> None:
        # Ensure legacy hardcoded `pm.maker_pool_pct ?? 72` fallback is completely removed from HTML_PAGE
        self.assertNotIn("pm.maker_pool_pct ?? 72", cc_mod.HTML_PAGE)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "data/polymarket").mkdir(parents=True, exist_ok=True)

            # Deliberately include legacy `scale_tier_bond1_pool_pct: 0.72` AND stale `fast_gun_reserve_usd: 73.90`
            # to prove both Command Center and Daily Projections enforce the v9 `$20-$22` SCALE Fast-Gun reserve!
            strat_cfg = json.loads((PROJECT_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            strat_cfg.setdefault("riskless_boxes", {})["scale_tier_bond1_pool_pct"] = 0.72
            (root / "config/polymarket_strategy_and_risk.json").write_text(
                json.dumps(strat_cfg, indent=2),
                encoding="utf-8",
            )

            # Exercise `candidate_count` schema key emitted by `full_throttle_pipeline.py` (without `candidates` array)
            lp_2a_doc = {
                "generated_at_utc": "2026-11-15T21:00:00Z",
                "candidate_count": 6,
            }
            (root / "data/polymarket/v8_lp_cover_floor_candidates.json").write_text(
                json.dumps(lp_2a_doc),
                encoding="utf-8",
            )

            # Scenario A (@verifier #12): 1 active LP_2A position (`box_type="LP_2A_COVER_FLOOR_COMPLETE_SET"`)
            # with 2 resting CLOB SELL exit asks (`ask_yes_order_id`, `ask_no_order_id`) on the SAME `market_id="910001"`
            # MUST count as 1 LP_2A slot (`LP_2A=1/2`), NEVER 3 slots!
            single_slot_state = {
                "live_bankroll": 245.94,
                "total_account_equity": 263.94,
                "high_water_mark_equity": 263.94,
                "current_equity_tier": "SCALE",
                "fast_gun_reserve_usd": 73.90,
                "active_positions": {
                    "LP2A_POS_1": {
                        "market_id": "910001",
                        "sleeve": "V8_SPLIT_LP",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "yes_token_id": "tok_lp2a_y1",
                        "no_token_id": "tok_lp2a_n1",
                        "ask_yes_order_id": "0xask_yes_910001",
                        "ask_no_order_id": "0xask_no_910001",
                        "ask_yes_px": 0.61,
                        "ask_no_px": 0.40,
                        "notional_usd": 18.00,
                        "remaining_cost_basis": 18.00,
                        "entry_shares": 18.0,
                        "remaining_shares": 18.0,
                        "is_dominance_box": True,
                        "expected_terminal_payout_usd": 18.00,
                    }
                },
                "_mock_open_orders": [
                    {
                        "id": "0xask_yes_910001",
                        "asset_id": "tok_lp2a_y1",
                        "side": "SELL",
                        "price": 0.61,
                        "original_size": 18.0,
                        "size_matched": 0.0,
                        "status": "LIVE",
                    },
                    {
                        "id": "0xask_no_910001",
                        "asset_id": "tok_lp2a_n1",
                        "side": "SELL",
                        "price": 0.40,
                        "original_size": 18.0,
                        "size_matched": 0.0,
                        "status": "LIVE",
                    },
                ],
                "pending_entry_intents": {},
                "closed_positions": [],
                "live_riskless_funnel": {
                    "fast_gun_reserve_usd": 73.90,
                    "maker_posted": 25,
                    "maker_filled": 5,
                    "taker_evaluated": 10,
                    "taker_executed": 4,
                    "ws_watch_tokens": 120,
                    "ws_snipe_emitted": 3,
                },
            }
            (root / "data/polymarket/live_harvester_state.json").write_text(
                json.dumps(single_slot_state),
                encoding="utf-8",
            )
            payload_single = _run_offline_probe_inproc(root)
            pm_single = payload_single["polymarket_live"]
            self.assertEqual(len(pm_single["resting_orders"]), 2)
            self.assertEqual(pm_single["lp_2a_active_slots"], 1, "1 LP_2A position + 2 exit asks must equal 1 slot, never 3!")
            self.assertEqual(pm_single["lp_2a_candidates_count"], 6)

            alloc_single = proj_mod.compute_scale_tier_allocation_and_fanout(
                263.94,
                strat_cfg=strat_cfg,
                live_state=single_slot_state,
                lp_2a_candidates_doc=lp_2a_doc,
            )
            self.assertEqual(alloc_single["lp_2a_active_slots"], 1)
            self.assertEqual(alloc_single["lp_2a_candidates_count"], 6)

            # Scenario B: Add a second distinct LP_2A market ("910002") via pending_entry_intents + fallback `candidates_count`
            lp_2a_doc_legacy_key = {"generated_at_utc": "2026-11-15T21:00:00Z", "candidates_count": 4}
            (root / "data/polymarket/v8_lp_cover_floor_candidates.json").write_text(
                json.dumps(lp_2a_doc_legacy_key),
                encoding="utf-8",
            )
            two_slot_state = dict(single_slot_state)
            two_slot_state.pop("_mock_open_orders", None)
            two_slot_state["pending_entry_intents"] = {
                "ORD_LP2A_SAME_MKT": {
                    "entry_order_id": "0xask_yes_910001",
                    "token_id": "tok_lp2a_y1",
                    "market_id": "910001",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "live_maker_anchor_inflight": True,
                    "posted_notional_usd": 18.00,
                    "anchor_bid_px": 0.985,
                    "effective_velocity_bps_hr": 28.5,
                    "fifo_rank1_verified": True,
                },
                "ORD_LP2A_2": {
                    "entry_order_id": "0xlp2a_order_2",
                    "token_id": "tok_lp2a_2",
                    "market_id": "910002",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "live_maker_anchor_inflight": True,
                    "posted_notional_usd": 16.00,
                    "anchor_bid_px": 0.985,
                    "effective_velocity_bps_hr": 28.5,
                    "fifo_rank1_verified": True,
                },
                "ORD_BOND1_1": {
                    "entry_order_id": "0xbond1_order_1",
                    "token_id": "tok_bond1_1",
                    "market_id": "920001",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "live_maker_anchor_inflight": True,
                    "posted_notional_usd": 12.00,
                    "anchor_bid_px": 0.992,
                    "effective_velocity_bps_hr": 22.0,
                    "fifo_rank1_verified": True,
                },
            }
            (root / "data/polymarket/live_harvester_state.json").write_text(
                json.dumps(two_slot_state),
                encoding="utf-8",
            )

            alloc = proj_mod.compute_scale_tier_allocation_and_fanout(
                263.94,
                strat_cfg=strat_cfg,
                live_state=two_slot_state,
                lp_2a_candidates_doc=lp_2a_doc_legacy_key,
            )
            self.assertGreaterEqual(alloc["fast_gun_reserve_usd"], 20.0)
            self.assertLessEqual(alloc["fast_gun_reserve_usd"], 22.0)
            self.assertAlmostEqual(alloc["maker_pool_cap_usd"], round(263.94 - alloc["fast_gun_reserve_usd"], 2), places=2)
            self.assertEqual(alloc["sll_maker_max_slots"], 22)
            self.assertEqual(alloc["mkr_lock1_max_slots"], 18)
            self.assertEqual(alloc["lp_2a_max_slots"], int(strat_cfg["riskless_boxes"]["v8_lp_2a_max_concurrent_slots"]))
            self.assertEqual(alloc["max_total_slots"], 26)
            self.assertEqual(alloc["target_quoting_fanout_slots"], 22)
            self.assertEqual(alloc["lp_2a_active_slots"], 2)
            self.assertEqual(alloc["lp_2a_candidates_count"], 4)
            self.assertGreater(alloc["live_quoting_bps_per_hr"], 20.0)

            # Verify explicit harvester state ($22.00) passes through cleanly in SCALE tier
            live_state_22 = dict(two_slot_state)
            live_state_22["live_riskless_funnel"] = {**two_slot_state["live_riskless_funnel"], "fast_gun_reserve_usd": 22.00}
            alloc_22 = proj_mod.compute_scale_tier_allocation_and_fanout(
                263.94,
                strat_cfg=strat_cfg,
                live_state=live_state_22,
                lp_2a_candidates_doc=lp_2a_doc_legacy_key,
            )
            self.assertAlmostEqual(alloc_22["fast_gun_reserve_usd"], 22.00, places=2)

            payload = _run_offline_probe_inproc(root)
            pm = payload["polymarket_live"]
            hf = pm["harvester_funnel"]
            self.assertAlmostEqual(pm["guaranteed_redemption_equity_usd"], 263.94, places=2)
            self.assertGreaterEqual(pm["fast_gun_reserve_usd"], 20.0)
            self.assertLessEqual(pm["fast_gun_reserve_usd"], 22.0)
            self.assertAlmostEqual(pm["maker_pool_cap_usd"], round(263.94 - pm["fast_gun_reserve_usd"], 2), places=2)
            self.assertGreater(pm["maker_pool_pct"], 90.0)
            self.assertEqual(pm["sll_maker_max_slots"], 22)
            self.assertEqual(pm["mkr_lock1_max_slots"], 18)
            _exp_lp2a_slots = int(strat_cfg["riskless_boxes"]["v8_lp_2a_max_concurrent_slots"])
            self.assertEqual(pm["lp_2a_max_slots"], _exp_lp2a_slots)
            self.assertEqual(pm["lp_2a_active_slots"], 2)
            self.assertEqual(pm["lp_2a_candidates_count"], 4)
            self.assertEqual(pm["target_quoting_fanout_slots"], 22)
            self.assertAlmostEqual(hf["maker_fill_rate_pct"], 20.0, places=1)
            self.assertAlmostEqual(hf["taker_fill_rate_pct"], 40.0, places=1)

            cli_txt = cc_mod.format_cli_summary(payload)
            self.assertIn("/22 CLOB orders", cli_txt)
            self.assertIn(f"LP_2A=2/{_exp_lp2a_slots} (4 cands)", cli_txt)
            self.assertIn("Taker=4/10 (40.0%)", cli_txt)

    def test_05_zero_trust_permission_gate_and_protected_files_untouched(self) -> None:
        cfg = load_autonomy_config(PROJECT_ROOT / "config/paa_autonomy_config.json")
        gate = PermissionGate(autonomy_cfg=cfg)
        for rel in INFRA_OWNED_FILES:
            self.assertNotIn(rel.replace("\\", "/"), gate.protected_files, f"Protected file touched: {rel}")

        combined_added_lines = "\n".join(
            f"+{line}"
            for rel in INFRA_OWNED_FILES
            for line in (PROJECT_ROOT / rel).read_text(encoding="utf-8").splitlines()[:80]
        )
        ok, violations = gate.inspect_candidate_diff(list(INFRA_OWNED_FILES), combined_added_lines)
        self.assertTrue(ok, f"PermissionGate failed: {violations}")
        self.assertEqual(violations, [])

    def test_06_stage_g_base_unit_byte_drift_never_overwrites_or_restarts_cross_venue_shadow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo_sysd = tmp_path / "repo_systemd"
            user_sysd = tmp_path / "user_systemd"
            repo_sysd.mkdir(parents=True, exist_ok=True)
            user_sysd.mkdir(parents=True, exist_ok=True)

            shutil.copy2(PROJECT_ROOT / "systemd/polymarket-cross-venue-shadow.service", repo_sysd / "polymarket-cross-venue-shadow.service")
            shutil.copy2(PROJECT_ROOT / "systemd/polymarket-live-harvester.service", repo_sysd / "polymarket-live-harvester.service")

            # Simulate 1-byte / tuning drift in remote ~/.config/systemd/user/polymarket-cross-venue-shadow.service
            drifted_xv_bytes = (repo_sysd / "polymarket-cross-venue-shadow.service").read_bytes() + b"# live Stage G 59.7h custom comment\n"
            (user_sysd / "polymarket-cross-venue-shadow.service").write_bytes(drifted_xv_bytes)
            (user_sysd / "polymarket-live-harvester.service").write_bytes(b"[Unit]\nDescription=old\n")

            changed = deploy_mod.sync_remote_systemd_base_units(
                repo_sysd,
                user_sysd,
                cv_changed=False,
                cv_is_active=True,
                need_daemon_reload_fn=lambda _: True,
            )
            self.assertIn("polymarket-live-harvester.service", changed)
            self.assertNotIn("polymarket-cross-venue-shadow.service", changed)
            self.assertEqual(
                (user_sysd / "polymarket-cross-venue-shadow.service").read_bytes(),
                drifted_xv_bytes,
                "Active Stage G base unit must NOT be overwritten when cv_changed=False!",
            )
            self.assertFalse(
                deploy_mod.should_restart_cross_venue_shadow(
                    cv_changed=False,
                    cv_is_active=True,
                    unit_exists=True,
                )
            )

            # Contrast: when actual cross-venue runtime code changes (cv_changed=True), sync & restart proceed cleanly
            changed_when_cv = deploy_mod.sync_remote_systemd_base_units(
                repo_sysd,
                user_sysd,
                cv_changed=True,
                cv_is_active=True,
                need_daemon_reload_fn=lambda _: False,
            )
            self.assertIn("polymarket-cross-venue-shadow.service", changed_when_cv)
            self.assertTrue(
                deploy_mod.should_restart_cross_venue_shadow(
                    cv_changed=True,
                    cv_is_active=True,
                    unit_exists=True,
                )
            )

    def test_07_barbell_shadow_arena_manifest_qa_gate_and_restart_guard(self) -> None:
        manifest_set = set(deploy_mod.DEPLOY_MANIFEST)
        qa_set = set(deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertEqual(len(deploy_mod.DEPLOY_MANIFEST), len(manifest_set))
        self.assertEqual(len(deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE), len(qa_set))

        self.assertIn("systemd/polymarket-barbell-shadow-arena.service", manifest_set)
        self.assertIn("polymarket-barbell-shadow-arena.service", deploy_mod.ALWAYS_SYNC_SYSTEMD_UNITS)
        self.assertNotIn("polymarket-barbell-shadow-arena.service", deploy_mod.PROTECTED_UPTIME_UNITS)
        self.assertNotIn("polymarket-barbell-shadow-arena.service", deploy_mod.RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)

        for suite_rel in (
            "tests/test_paa_autonomy_os.py",
            "tests/test_dominus_profit_orchestrator.py",
            "tests/test_m1_monitor_lifecycle_and_db_retention.py",
            "tests/test_m2_early_tp_s2nr3_and_r0_fixes.py",
        ):
            self.assertIn(suite_rel, manifest_set)
            self.assertIn(suite_rel, qa_set)

        base_hashes = {rel: "sha_old" for rel in deploy_mod.DEPLOY_MANIFEST}
        self.assertFalse(
            deploy_mod.compute_barbell_code_changed(deploy_mod.DEPLOY_MANIFEST, base_hashes, dict(base_hashes))
        )
        changed_script = dict(base_hashes)
        changed_script["scripts/barbell_shadow_arena.py"] = "sha_new"
        self.assertTrue(
            deploy_mod.compute_barbell_code_changed(deploy_mod.DEPLOY_MANIFEST, base_hashes, changed_script)
        )

        extended_manifest = deploy_mod.DEPLOY_MANIFEST + ("src/directional_alpha/barbell_shadow_strategies.py",)
        ext_base = {rel: "sha_old" for rel in extended_manifest}
        ext_changed = dict(ext_base)
        ext_changed["src/directional_alpha/barbell_shadow_strategies.py"] = "sha_new"
        self.assertTrue(
            deploy_mod.compute_barbell_code_changed(extended_manifest, ext_base, ext_changed)
        )

        self.assertFalse(
            deploy_mod.should_restart_barbell_shadow(
                barbell_changed=False,
                changed_units=set(),
                unit_exists=True,
            )
        )
        self.assertFalse(
            deploy_mod.should_restart_barbell_shadow(
                barbell_changed=True,
                changed_units={"polymarket-barbell-shadow-arena.service"},
                unit_exists=False,
            )
        )
        self.assertTrue(
            deploy_mod.should_restart_barbell_shadow(
                barbell_changed=True,
                changed_units=set(),
                unit_exists=True,
            )
        )
        self.assertTrue(
            deploy_mod.should_restart_barbell_shadow(
                barbell_changed=False,
                changed_units={"polymarket-barbell-shadow-arena.service"},
                unit_exists=True,
            )
        )

        deploy_src = (PROJECT_ROOT / "scripts/deploy_polymarket_live.py").read_text(encoding="utf-8")
        self.assertIn("should_restart_barbell_shadow", deploy_src)
        self.assertIn("'barbell_shadow_arena': s7", deploy_src)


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
