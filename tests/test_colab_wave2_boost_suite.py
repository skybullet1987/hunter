#!/usr/bin/env python3
"""
Hermetic unit tests for Dominus v11.0 Wave-2 (/boost) Colab Orchestrator & Engines:
  - Single-pack notebook bundling (`bundle_colab_notebooks`) & SHA-256 auto-sync (`sync_pack_notebooks_to_dir`)
  - NB07: `stern_nba_endgame_win_prob`, `build_sp2_endgame_ceiling_table`, `diagnose_sp2_and_bucket1_outbid_churn`
  - NB08: `EarlyTpPolicySpec`, `extract_bucket2_trade_trajectories`, `run_purged_exit_surface_wfo`,
          `simulate_correlated_bucket2_kelly_portfolio` (`POL-30` delta-offset lift)
  - NB09: `shin_devig_probs` (2-way & 3-way Soccer), `fit_option_chain_digital_prob` (Breeden-Litzenberger + Skew),
          `reconstruct_trades_time_machine_bars`
  - NB00: `summarize_master_colab_outputs` (Glass-Box binary weight detector, ledger append, return tarball)
  - Full AST, nbformat=4, pure-LF, Gamma limit<=50, and `PermissionGate.inspect_candidate_diff == (True, [])`
    across `00`..`09`
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from colab.dominus_parity_kit import (
    EarlyTpPolicySpec,
    _bs_call_or_put_price,
    asof_align_multi_leg_bars,
    build_sp2_endgame_ceiling_table,
    diagnose_sp2_and_bucket1_outbid_churn,
    extract_bucket2_trade_trajectories,
    fit_option_chain_digital_prob,
    reconstruct_trades_time_machine_bars,
    run_purged_exit_surface_wfo,
    shin_devig_probs,
    simulate_correlated_bucket2_kelly_portfolio,
    sp2_min_safe_lead_pts,
    stern_nba_endgame_win_prob,
    summarize_master_colab_outputs,
    sync_pack_notebooks_to_dir,
)
from scripts.export_colab_research_pack import (
    REMOTE_ALLOWLIST_FILES,
    build_colab_research_pack,
    bundle_colab_notebooks,
)
from scripts.sync_colab_gdrive import (
    COLAB_MIME_TYPE,
    FOLDER_MIME_TYPE,
    append_deduplicated_ledger_rows,
    pull_colab_outputs_from_gdrive,
    push_colab_to_gdrive,
)
import subprocess
from src.directional_alpha.barbell_shadow_strategies import devig_shin_probabilities
from src.paa_os.permissions import PermissionGate


class TestColabWave2BoostSuite(unittest.TestCase):
    def test_pack_bundles_all_notebooks_and_syncs_by_sha256(self) -> None:
        self.assertIn("data/barbell_shadow_arena/barbell_live_fair_probs.json", REMOTE_ALLOWLIST_FILES)
        self.assertIn("data/polymarket/execution_control_plane_status.json", REMOTE_ALLOWLIST_FILES)

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            bundled = bundle_colab_notebooks(repo_root=REPO_ROOT, staging_dir=tpath / "stage")
            for nb_num in ("00", "01", "02", "03", "04", "05", "06", "07", "08", "09"):
                self.assertTrue(
                    any(k.startswith(f"notebooks/{nb_num}_") for k in bundled),
                    msg=f"Missing notebook {nb_num} in bundled keys: {sorted(bundled.keys())}",
                )

            target_dir = tpath / "drive_notebooks"
            rep1 = sync_pack_notebooks_to_dir(tpath / "stage", target_dir)
            self.assertTrue(rep1["source_exists"])
            self.assertGreaterEqual(len(rep1["synced"]), 10)
            self.assertEqual(rep1["unchanged"], [])

            # Second sync with identical files should touch 0 files
            rep2 = sync_pack_notebooks_to_dir(tpath / "stage", target_dir)
            self.assertEqual(rep2["synced"], [])
            self.assertGreaterEqual(len(rep2["unchanged"]), 10)

            # Stale Drive file gets overwritten automatically when SHA-256 differs
            stale_nb = target_dir / "07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb"
            stale_nb.write_text('{"stale": true}\n', encoding="utf-8")
            rep3 = sync_pack_notebooks_to_dir(tpath / "stage", target_dir)
            self.assertEqual(rep3["synced"], ["07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb"])

            # End-to-end mini pack build verifies schema_version v2 & notebook_files count
            _, latest_arch, manifest = build_colab_research_pack(
                remote_host=None,
                universe_db_path=None,
                out_dir=tpath / "pack_out",
                repo_root=REPO_ROOT,
                skip_vm=True,
                skip_universe=True,
            )
            self.assertTrue(latest_arch.exists())
            self.assertEqual(manifest["schema_version"], "dominus_colab_research_pack_v2")
            self.assertGreaterEqual(manifest["counts"]["notebook_files"], 10)

    def test_nb07_sp2_endgame_physics_and_churn_decomposition(self) -> None:
        # Monotonicity in lead and remaining clock, plus foul-boost conservatism (above discrete 3PT floor)
        p_120s_12pt = stern_nba_endgame_win_prob(12, 120.0, foul_variance_boost=1.45)
        p_30s_12pt = stern_nba_endgame_win_prob(12, 30.0, foul_variance_boost=1.45)
        p_120s_16pt = stern_nba_endgame_win_prob(16, 120.0, foul_variance_boost=1.45)
        p_unboosted = stern_nba_endgame_win_prob(12, 120.0, foul_variance_boost=1.00)
        self.assertGreater(p_30s_12pt, p_120s_12pt)
        self.assertGreater(p_120s_16pt, p_120s_12pt)
        self.assertLess(p_120s_12pt, p_unboosted)

        # Regression for 2026-12-10 UTAH @ LAL (119-120): +4 @ 10.7s and +6 @ 41.3s are <=2-possession leads
        # and MUST be capped strictly below the 0.994 zero-loss lock boundary!
        self.assertGreater(sp2_min_safe_lead_pts(10.7), 4)
        self.assertGreater(sp2_min_safe_lead_pts(41.3), 6)
        self.assertLess(stern_nba_endgame_win_prob(4, 10.7), 0.990)
        self.assertLess(stern_nba_endgame_win_prob(6, 41.3), 0.990)

        tbl = build_sp2_endgame_ceiling_table(min_win_prob_floor=0.994, foul_variance_boost=1.35)
        self.assertGreaterEqual(len(tbl), 5)
        self.assertLessEqual(len(tbl), 12)
        for r in tbl:
            self.assertGreaterEqual(r["p_win_conservative"], 0.994)
            self.assertGreaterEqual(r["hysteresis_hold_ceiling_px"], r["max_initial_bid_px"])

        attempts = [
            {"unix_ts": 200.0, "sleeve": "SP2_NBA_ENDGAME_LOCK", "stage_outcome": "FILLED_BOX", "target_px": 0.985, "ttl_ms": 9000.0},
            {"unix_ts": 201.0, "sleeve": "SP2_NBA_ENDGAME_LOCK", "stage_outcome": "BOND1_MAKER_OUTBID_RELEASED", "target_px": 0.978, "ttl_ms": 10000.0, "diagnosis": "outbid by 1 tick"},
            {"unix_ts": 202.0, "sleeve": "SP2_NBA_ENDGAME_LOCK", "stage_outcome": "BOND1_MAKER_OUTBID_RELEASED", "target_px": 0.999, "ttl_ms": 20000.0, "diagnosis": "v8_CONGESTED_0999_WALL:size=15000"},
            {"unix_ts": 203.0, "sleeve": "SP2_NBA_ENDGAME_LOCK", "stage_outcome": "SCENARIO_WALL_FACTOR_DIRECTION_CAP", "target_px": 0.980, "ttl_ms": 0.0},
        ]
        diag = diagnose_sp2_and_bucket1_outbid_churn(attempts, min_unix_ts=100.0)
        self.assertEqual(diag["total_recoverable_1_2_tick_churn"], 1)
        row = diag["by_sleeve"][0]
        self.assertEqual(row["true_0999_wall_confirmed"], 1)
        self.assertEqual(row["scenario_wall_blocks"], 1)
        self.assertGreater(row["est_counterfactual_pnl_unlock_usd"], 0.0)

    def test_nb08_purged_exit_wfo_and_delta_offset_kelly(self) -> None:
        closed = [
            {
                "trade_id": f"GTRN_T4C_{i}",
                "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "cluster_id": f"BTC_CL_{i}",
                "opened_at_ts": 1797000000.0 + i * 7200.0,
                "closed_at_ts": 1797000000.0 + i * 7200.0 + 3600.0,
                "entry_price": 0.45,
                "shares": 10.0,
                "cost_basis_usd": 4.50,
                "fair_prob": 0.66,
                "peak_bid_px": 0.64,
                "net_pnl_usd": 1.65 if (i % 5 != 0) else -4.50,
                "settled_win": (i % 5 != 0),
                "status": "EARLY_TP_MAKER_FILLED" if (i % 5 != 0) else "SETTLED_LOSS",
            }
            for i in range(24)
        ]
        trajs = extract_bucket2_trade_trajectories(closed)
        self.assertEqual(len(trajs), 24)
        pols = [
            EarlyTpPolicySpec(policy_id="P0_V11_BASELINE_35ROI", min_roi=0.35, min_gain_px=0.06, fair_edge_margin=0.02),
            EarlyTpPolicySpec(policy_id="P4_HOLD_TO_EXPIRY", min_roi=5.0, min_gain_px=0.95, fair_edge_margin=0.0),
        ]
        wfo = run_purged_exit_surface_wfo(trajs, pols, baseline_dsr_trials=110)
        self.assertEqual(wfo["status"], "OK")
        self.assertEqual(wfo["cumulative_dsr_trials"], 112)
        self.assertIn(wfo["verdict"], ("KEEP_V11_BASELINE", "PROPOSE_OWNER_UPGRADE"))

        # Delta-offset pairing must deploy strictly MORE NAV under the 16% net-delta cap than same-sign beta
        sim_same = simulate_correlated_bucket2_kelly_portfolio(
            nav_usd=125.0, n_days=20, n_paths=600, enable_delta_offset_pairing=False, seed=42
        )
        sim_off = simulate_correlated_bucket2_kelly_portfolio(
            nav_usd=125.0, n_days=20, n_paths=600, enable_delta_offset_pairing=True, seed=42
        )
        self.assertGreater(sim_off["mean_deployed_nav_pct"], sim_same["mean_deployed_nav_pct"])
        self.assertGreater(sim_off["expected_daily_log_growth_bps"], sim_same["expected_daily_log_growth_bps"])

    def test_nb09_shin_3way_option_chain_digital_and_time_machine_bars(self) -> None:
        # 1. 3-way Soccer Shin devig matches production `devig_shin_probabilities`
        raw_3w = (0.52, 0.27, 0.27)  # 6% overround
        p_kit = shin_devig_probs(raw_3w)
        p_prod = devig_shin_probabilities(raw_3w)
        self.assertIsNotNone(p_kit)
        self.assertIsNotNone(p_prod)
        assert p_kit is not None and p_prod is not None
        self.assertAlmostEqual(sum(p_kit), 1.0, places=5)
        for a, b in zip(p_kit, p_prod):
            self.assertAlmostEqual(a, b, places=4)

        # 2. Strike-level option-chain digital probability captures negative equity put skew!
        # Construct an OTM call chain around spot=100, K=105, T=10/252 yrs with downward-sloping IV skew
        spot = 100.0
        t_var_days = 10.0
        t_yrs = t_var_days / 252.0
        r = 0.043
        # IV drops from 0.44 at K1=104 to 0.36 at K2=106 (steep negative d_sigma/dK = -0.04)
        c104 = _bs_call_or_put_price(spot, 104.0, t_yrs, 0.44, r, is_call=True)
        c106 = _bs_call_or_put_price(spot, 106.0, t_yrs, 0.36, r, is_call=True)
        c104_flat = _bs_call_or_put_price(spot, 104.0, t_yrs, 0.40, r, is_call=True)
        c106_flat = _bs_call_or_put_price(spot, 106.0, t_yrs, 0.40, r, is_call=True)

        dig_skew = fit_option_chain_digital_prob(
            spot=spot,
            strike=105.0,
            tte_var_days=t_var_days,
            calls_bids_asks=[(104.0, c104 * 0.98, c104 * 1.02), (106.0, c106 * 0.98, c106 * 1.02)],
            direction="ABOVE",
            r_annual=r,
        )
        dig_flat = fit_option_chain_digital_prob(
            spot=spot,
            strike=105.0,
            tte_var_days=t_var_days,
            calls_bids_asks=[(104.0, c104_flat * 0.98, c104_flat * 1.02), (106.0, c106_flat * 0.98, c106_flat * 1.02)],
            direction="ABOVE",
            r_annual=r,
        )
        self.assertIsNotNone(dig_skew)
        self.assertIsNotNone(dig_flat)
        assert dig_skew is not None and dig_flat is not None
        # Negative d_sigma/dK makes C(104) - C(106) wider, strictly lifting P(S_T > 105) above flat-vol!
        self.assertGreater(dig_skew["p_fair"], dig_flat["p_fair"] + 0.02)

        # 3. Time-Machine `/trades` VWAP bar reconstructor normalizes outcomeIndex=1 (`NO`) to YES axis
        raw_trades = [
            {"timestamp": 1797000100, "price": 0.60, "size": 10.0, "outcomeIndex": 0},
            {"timestamp": 1797000200, "price": 0.38, "size": 10.0, "outcomeIndex": 1},  # NO @ 0.38 => YES @ 0.62
            {"timestamp": 1797001200, "price": 0.65, "size": 20.0, "outcome": "Yes"},
        ]
        bars = reconstruct_trades_time_machine_bars(raw_trades, bucket_sec=900)
        self.assertEqual(len(bars), 2)
        self.assertAlmostEqual(bars[0][1], 0.61, places=4)
        self.assertAlmostEqual(bars[1][1], 0.65, places=4)

        # 4. Causal as-of 3-way multi-leg bar aligner never leaks future timestamps
        l0 = [(1000.0, 0.50), (2800.0, 0.54)]
        l1 = [(1200.0, 0.28), (3000.0, 0.26)]
        l2 = [(1500.0, 0.26), (3100.0, 0.24)]
        aligned = asof_align_multi_leg_bars([l0, l1, l2], max_staleness_sec=3600.0)
        self.assertGreaterEqual(len(aligned), 2)
        # First complete 3-leg state cannot exist before t=1500.0 (when leg 2 first traded)
        self.assertEqual(aligned[0][0], 1500.0)
        self.assertEqual(aligned[0][1], (0.50, 0.28, 0.26))

    def test_nb00_master_output_synthesizer_and_binary_weight_firewall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            (out_dir / "COLAB_B1_SP2_QUEUE_HOLD_V1.md").write_text("# Card\n", encoding="utf-8")
            (out_dir / "executed_07_test.ipynb").write_text("{}\n", encoding="utf-8")
            (out_dir / "sp2_test.json").write_text(
                json.dumps({
                    "idea_id": "COLAB_B1_SP2_QUEUE_HOLD_V1",
                    "verdict": "READY_FOR_OWNER_REVIEW",
                    "headline": "SP2 queue hold test",
                    "ledger_row": "| `2026-12-14` | `07` | `COLAB_B1_SP2_QUEUE_HOLD_V1` | `R0_POST_CLINCH` | `112` | `+106.0 bps` | `99.00` | `0.000` | Test | `READY` |",
                }),
                encoding="utf-8",
            )
            summary = summarize_master_colab_outputs(
                out_dir=out_dir,
                run_results=[{"notebook": "07_sp2.ipynb", "status": "OK", "elapsed_sec": 12.3, "error": ""}],
                manifest={"created_utc": "2026-12-14T16:00:00Z", "schema_version": "dominus_colab_research_pack_v2"},
                preset="WAVE2_BOOST_07_TO_09",
                device="L4",
                vram_gb=22.5,
                total_elapsed_sec=12.3,
                create_return_bundle=True,
            )
            self.assertTrue(summary["glassbox_zero_binary_weights_verified"])
            self.assertEqual(summary["ledger_rows_count"], 1)
            bundle = Path(summary["return_bundle_path"])
            self.assertTrue(bundle.exists())
            with tarfile.open(bundle, "r:gz") as tf:
                names = set(tf.getnames())
            self.assertIn("MASTER_RUN_SUMMARY.md", names)
            self.assertIn("colab_experiment_ledger_append.md", names)
            self.assertIn("COLAB_B1_SP2_QUEUE_HOLD_V1.md", names)
            self.assertNotIn("executed_07_test.ipynb", names)

            # Dropping a forbidden `.pt` weight file must trip the Glass-Box flag immediately
            (out_dir / "illegal_model.pt").write_bytes(b"weights")
            summary_bad = summarize_master_colab_outputs(
                out_dir=out_dir,
                run_results=[],
                manifest={},
                preset="WAVE2_BOOST_07_TO_09",
                device="CPU",
                vram_gb=0.0,
                total_elapsed_sec=1.0,
                create_return_bundle=False,
            )
            self.assertFalse(summary_bad["glassbox_zero_binary_weights_verified"])
            self.assertEqual(summary_bad["forbidden_weight_files"], ["illegal_model.pt"])

    def test_all_10_notebooks_ast_lf_gamma_pagination_and_permission_gate(self) -> None:
        nb_paths = sorted((REPO_ROOT / "colab").glob("*.ipynb"))
        self.assertGreaterEqual(len(nb_paths), 10)

        checked_rels = [f"colab/{p.name}" for p in nb_paths] + [
            "colab/dominus_parity_kit.py",
            "colab/README.md",
            "scripts/export_colab_research_pack.py",
            "scripts/sync_colab_gdrive.py",
            "tests/test_colab_wave2_boost_suite.py",
        ]
        diff_lines = []
        for rel in checked_rels:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Missing {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            txt = raw.decode("utf-8")
            if rel.endswith(".ipynb"):
                nb = json.loads(txt)
                self.assertEqual(nb.get("nbformat"), 4)
                code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
                self.assertGreaterEqual(len(code_cells), 3)
                full_src = "\n".join("".join(c.get("source") or []) for c in code_cells)
                self.assertNotIn('"limit": 60', full_src, f"Gamma HTTP 406 limit>50 bug in {rel}")
                for ci, cell in enumerate(code_cells):
                    csrc = "".join(cell.get("source") or [])
                    py_lines = [
                        ("pass  # magic" if ln.lstrip().startswith(("%", "!")) else ln)
                        for ln in csrc.splitlines()
                    ]
                    ast.parse("\n".join(py_lines), filename=f"{rel}:cell_{ci}")
            for ln in txt.splitlines():
                diff_lines.append("+" + ln)

        nb00_txt = (REPO_ROOT / "colab" / "00_master_run_all.ipynb").read_text(encoding="utf-8")
        for expected_tok in (
            "WAVE2_BOOST_07_TO_09",
            "DAILY_ALPHA_06_TO_09",
            "FULL_01_TO_09",
            "DISCOVERY_06",
            "sync_pack_notebooks_to_dir",
            "summarize_master_colab_outputs",
            "07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb",
            "08_bucket2_exit_surface_and_delta_kelly_wfo.ipynb",
            "09_historical_time_machine_sports_and_options_smile.ipynb",
        ):
            self.assertIn(expected_tok, nb00_txt)

        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(checked_rels, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])

    def test_automated_gdrive_push_pull_and_ledger_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            pack_dir = tpath / "pack"
            pack_dir.mkdir()
            (pack_dir / "dominus_colab_pack_latest.tar.gz").write_bytes(b"packbytes")
            (pack_dir / "manifest_latest.json").write_text(
                json.dumps({"sanitization_verified": True, "zero_secrets_guarantee": True}),
                encoding="utf-8",
            )
            mini_colab = tpath / "colab"
            mini_colab.mkdir()
            (mini_colab / "00_master_run_all.ipynb").write_text('{"nbformat":4,"cells":[]}\n', encoding="utf-8")
            (mini_colab / "07_new.ipynb").write_text('{"nbformat":4,"cells":[]}\n', encoding="utf-8")

            calls = []

            def fake_runner(args):
                calls.append(list(args))
                if args[:3] == ["readonly", "search", "--name-exact"]:
                    out = json.dumps([{"id": "ROOT_ID", "name": "Dominus", "mimeType": FOLDER_MIME_TYPE, "owners": [{"me": True}]}])
                elif args[:3] == ["readonly", "ls", "ROOT_ID"]:
                    out = json.dumps([
                        {"id": "NB_FOLDER", "name": "notebooks", "mimeType": FOLDER_MIME_TYPE},
                        {"id": "OUT_FOLDER", "name": "outputs", "mimeType": FOLDER_MIME_TYPE},
                        {"id": "PACK_ID_EXISTING", "name": "dominus_colab_pack_latest.tar.gz", "size": "9"},
                    ])
                elif args[:3] == ["readonly", "ls", "NB_FOLDER"]:
                    out = json.dumps([{"id": "NB00_EXISTING", "name": "00_master_run_all.ipynb", "mimeType": COLAB_MIME_TYPE}])
                elif args[:3] == ["readonly", "ls", "OUT_FOLDER"]:
                    out = json.dumps([
                        {"id": "TAR_OUT_ID", "name": "dominus_colab_results_latest.tar.gz"},
                        {"id": "BAD_WT_ID", "name": "evil.pt"},
                    ])
                elif args[:2] == ["mutate", "upload"]:
                    out = json.dumps({"id": "UPLOADED_07_ID"})
                elif args[:3] == ["readonly", "download", "TAR_OUT_ID"]:
                    dst = Path(args[args.index("--out") + 1])
                    with tarfile.open(dst, "w:gz") as tf:
                        card_p = tpath / "COLAB_TEST_CARD.md"
                        card_p.write_text("# Test Card\n", encoding="utf-8")
                        tf.add(card_p, arcname="COLAB_TEST_CARD.md")
                        bad_p = tpath / "bad.onnx"
                        bad_p.write_bytes(b"weights")
                        tf.add(bad_p, arcname="bad.onnx")
                        led_p = tpath / "colab_experiment_ledger_append.md"
                        led_p.write_text(
                            "| `2026-12-14` | `07` | `TEST_1` | `R0_POST_CLINCH` | `112` | `+100 bps` | `99.00` | `0.000` | Ok | `PASS` |\n",
                            encoding="utf-8",
                        )
                        tf.add(led_p, arcname="colab_experiment_ledger_append.md")
                    out = ""
                else:
                    out = "{}"
                return subprocess.CompletedProcess(["gdrive", *args], 0, stdout=out, stderr="")

            push_res = push_colab_to_gdrive(
                pack_dir=pack_dir,
                colab_dir=mini_colab,
                sync_state_path=tpath / "state.json",
                runner=fake_runner,
            )
            self.assertEqual(push_res["pack_action"], "UPDATED_IN_PLACE")
            self.assertEqual(push_res["updated_notebooks"], ["00_master_run_all.ipynb"])
            self.assertEqual(push_res["uploaded_notebooks"], ["07_new.ipynb"])
            self.assertEqual(
                push_res["master_runner_colab_url"],
                "https://colab.research.google.com/drive/NB00_EXISTING",
            )

            ledger_file = tpath / "ledger.md"
            ledger_file.write_text("# Ledger\n| Date (UTC) | Idea / Sweep ID |\n", encoding="utf-8")
            pull_res = pull_colab_outputs_from_gdrive(
                pulled_dir=tpath / "pulled",
                idea_cards_dir=tpath / "cards",
                ledger_path=ledger_file,
                sync_cards=True,
                append_ledger=True,
                runner=fake_runner,
            )
            self.assertEqual(pull_res["synced_idea_cards"], ["COLAB_TEST_CARD.md"])
            self.assertEqual(pull_res["appended_ledger_rows_count"], 1)
            self.assertTrue(any("bad.onnx" in b for b in pull_res["blocked_files"]))
            self.assertTrue(any("evil.pt" in b for b in pull_res["blocked_files"]))

            # Second dedup pass appends 0 duplicate rows
            dup = append_deduplicated_ledger_rows(
                ["| `2026-12-14` | `07` | `TEST_1` | `R0_POST_CLINCH` | `112` | `+100 bps` | `99.00` | `0.000` | Ok | `PASS` |"],
                ledger_path=ledger_file,
            )
            self.assertEqual(dup, [])


if __name__ == "__main__":
    unittest.main()
