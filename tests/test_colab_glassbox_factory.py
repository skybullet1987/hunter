#!/usr/bin/env python3
"""
Unit tests for Dominus v11.0 Glass-Box Colab Research Factory:
  - scripts/export_colab_research_pack.py (zero-secret sanitization & archive integrity)
  - colab/dominus_parity_kit.py (Glass-Box Firewall, CPCV(6,2), DSR, POL-27, Idea Cards)
  - colab/01..04.ipynb (valid nbformat JSON, pure LF, AST-clean code cells, zero secrets)
  - PermissionGate.inspect_candidate_diff == (True, []) compliance
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from colab.dominus_parity_kit import (
    CandidateTradeRecord,
    bootstrap_colab_pack,
    compute_deflated_sharpe_prob,
    evaluate_glassbox_candidate,
    polymarket_v2_taker_fee_per_share,
    render_idea_card_markdown,
    run_cpcv_6_2,
    save_idea_card,
    validate_glassbox_firewall,
)
from scripts.export_colab_research_pack import (
    build_colab_research_pack,
    export_universe_slices,
    is_path_forbidden,
    sanitize_live_harvester_state,
    scan_bytes_for_secrets,
)
from src.paa_os.permissions import PermissionGate


class TestColabGlassBoxFactory(unittest.TestCase):
    def test_zero_secret_path_and_content_guards(self) -> None:
        self.assertTrue(is_path_forbidden(".env"))
        self.assertTrue(is_path_forbidden("config/secret.key"))
        self.assertTrue(is_path_forbidden("data/polymarket/paa/approvals/a.json"))
        self.assertFalse(is_path_forbidden("data/polymarket/maker_markouts.jsonl"))

        pem_hit = scan_bytes_for_secrets(b"-----BEGIN RSA PRIVATE KEY-----\nabc\n", "test.txt")
        self.assertTrue(any("PEM_PRIVATE_KEY_HEADER" in v for v in pem_hit))

        hex_hit = scan_bytes_for_secrets(
            b'{"api_secret": "0x1234567890abcdef1234567890abcdef12345678"}',
            "bad.json",
        )
        self.assertTrue(any("SECRET_ASSIGNMENT_PATTERN" in v for v in hex_hit))

        clean = scan_bytes_for_secrets(b'{"market_id": "12345", "pnl_usd": 1.25}', "good.json")
        self.assertEqual(clean, [])

    def test_sanitize_live_harvester_state_strips_non_allowlisted_keys(self) -> None:
        raw = json.dumps({
            "live_bankroll": 114.84,
            "total_account_equity": 119.76,
            "current_equity_tier": "HYPER_GROWTH",
            "closed_positions": [{"trade_id": "T1", "net_pnl_usd": 0.5}],
            "api_credentials": {"secret": "should_never_survive"},
            "extra_internal_blob": "dropped",
        }).encode("utf-8")
        cleaned = json.loads(sanitize_live_harvester_state(raw).decode("utf-8"))
        self.assertEqual(cleaned["live_bankroll"], 114.84)
        self.assertTrue(cleaned["_sanitized_for_colab"])
        self.assertNotIn("api_credentials", cleaned)
        self.assertNotIn("extra_internal_blob", cleaned)

    def test_export_universe_slices_and_pack_bootstrap_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            db_path = tpath / "mini_registry.sqlite3"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE events (
                    event_id TEXT, slug TEXT, ticker TEXT, title TEXT, series_slug TEXT,
                    category TEXT, tags_json TEXT, active INT, closed INT, archived INT,
                    enable_order_book INT, neg_risk INT, enable_neg_risk INT, neg_risk_augmented INT,
                    cumulative_markets INT, neg_risk_market_id TEXT, resolution_source TEXT,
                    start_date_iso TEXT, end_date_iso TEXT, end_ts REAL, volume_24hr REAL,
                    volume_total REAL, liquidity_usd REAL, structure_kind TEXT,
                    has_other_outcome INT, placeholder_market_count INT, active_market_count INT,
                    tradable_market_count INT, total_market_count INT
                );
                CREATE TABLE markets (
                    market_id TEXT, event_id TEXT, condition_id TEXT, slug TEXT, question TEXT,
                    group_item_title TEXT, group_item_threshold REAL, outcomes_json TEXT,
                    indicative_prices_json TEXT, active INT, closed INT, archived INT,
                    accepting_orders INT, enable_order_book INT, neg_risk INT,
                    neg_risk_augmented INT, neg_risk_other INT, neg_risk_market_id TEXT,
                    is_augmented_placeholder INT, is_50_50_outcome INT, fees_enabled INT,
                    fee_rate_bps INT, maker_fee_bps INT, fee_type TEXT, tick_size REAL,
                    min_order_size REAL, holding_rewards_enabled INT, uma_resolution_status TEXT,
                    resolution_source TEXT, description_rule_hash TEXT, rule_summary TEXT,
                    start_date_iso TEXT, end_date_iso TEXT, end_ts REAL, volume_24hr REAL,
                    volume_total REAL, liquidity_usd REAL, category TEXT, tags_json TEXT,
                    series_slug TEXT, is_kmia_frozen_d001 INT
                );
                INSERT INTO events VALUES (
                    'E1','ev-1','EV1','Test Event','test-series','Crypto','[]',1,0,0,1,0,0,0,0,'',
                    'https://binance.com','2026-12-01','2026-12-15',1797300000,1000,50000,5000,'BINARY',0,0,1,1,1
                );
                INSERT INTO markets VALUES (
                    'M1','E1','C1','m-1','Will BTC be above $100k?','',100000,'["Yes","No"]','["0.55","0.45"]',
                    1,0,0,1,1,0,0,0,'',0,0,0,0,0,'zero_fee',0.01,5,0,'disputed','https://binance.com',
                    'h1','Binance BTCUSDT 1m close','2026-12-01','2026-12-15',1797300000,1000,50000,5000,
                    'Crypto','[]','test-series',0
                );
                INSERT INTO markets VALUES (
                    'M2','E1','C2','m-2','Will ETH be above $4k?','',4000,'["Yes","No"]','["0.60","0.40"]',
                    0,1,0,0,1,0,0,0,'',0,0,0,0,0,'zero_fee',0.01,5,0,'resolved','https://binance.com',
                    'h2','Binance ETHUSDT 1m close','2026-12-01','2026-12-10',1797000000,0,20000,0,
                    'Crypto','[]','test-series',0
                );
                """
            )
            conn.commit()
            conn.close()

            ts_arch, latest_arch, manifest = build_colab_research_pack(
                remote_host=None,
                universe_db_path=db_path,
                out_dir=tpath / "out",
                repo_root=REPO_ROOT,
                skip_vm=True,
                skip_universe=False,
            )
            self.assertTrue(ts_arch.exists())
            self.assertTrue(latest_arch.exists())
            self.assertTrue(manifest["sanitization_verified"])
            self.assertGreaterEqual(manifest["counts"]["universe_slice_files"], 4)
            self.assertGreaterEqual(manifest["counts"]["parity_code_files"], 5)

            # Bootstrap roundtrip into clean unpack dir
            ctx = bootstrap_colab_pack(
                pack_archive=latest_arch,
                unpack_dir=tpath / "unpacked",
                force_extract=True,
            )
            self.assertTrue((ctx["universe_dir"] / "universe_disputed_and_proposed.jsonl.gz").exists())
            self.assertTrue((ctx["dominus_src"] / "colab" / "dominus_parity_kit.py").exists())

    def test_glassbox_firewall_rejects_black_boxes_and_accepts_pure_stdlib(self) -> None:
        ok_bad_w, r_w = validate_glassbox_firewall(
            prod_imports=("math",), num_tunable_params=3, artifact_type="PARAMETRIC_LOOKUP_TABLE", uses_binary_weights=True
        )
        self.assertFalse(ok_bad_w)
        self.assertTrue(any("BLACK_BOX_WEIGHTS_FORBIDDEN" in x for x in r_w))

        ok_bad_imp, r_i = validate_glassbox_firewall(
            prod_imports=("math", "lightgbm", "torch.nn"), num_tunable_params=3, artifact_type="PURE_PYTHON_SHADOW_SPEC"
        )
        self.assertFalse(ok_bad_imp)
        self.assertTrue(any("FORBIDDEN_PROD_ML_IMPORTS" in x for x in r_i))

        ok_bad_p, r_p = validate_glassbox_firewall(
            prod_imports=("math",), num_tunable_params=40, artifact_type="PARAMETRIC_LOOKUP_TABLE"
        )
        self.assertFalse(ok_bad_p)
        self.assertTrue(any("TOO_MANY_TUNABLE_PARAMS" in x for x in r_p))

        ok_good, r_g = validate_glassbox_firewall(
            prod_imports=("math", "json", "re"), num_tunable_params=4, artifact_type="PARAMETRIC_LOOKUP_TABLE"
        )
        self.assertTrue(ok_good)
        self.assertEqual(r_g, [])

    def test_cpcv_6_2_and_pol27_gate_pass_and_fail_cases(self) -> None:
        # 24 strong positive-CLV maker clusters across chronological timeline
        good_trades = [
            CandidateTradeRecord(
                cluster_id=f"CL_{i:02d}",
                entry_ts=1797000000.0 + i * 7200.0,
                exit_ts=1797000000.0 + i * 7200.0 + 3600.0,
                entry_px=0.50,
                closing_px=0.535,  # +350 bps CLV
                pnl_usd=3.0 if (i % 4 != 0) else -1.5,
                pnl_15x_usd=2.6 if (i % 4 != 0) else -1.6,
                notional_usd=10.0,
                is_maker_0fee=True,
                won=(i % 4 != 0),
            )
            for i in range(24)
        ]
        ev_pass = evaluate_glassbox_candidate(
            idea_id="TEST_GOOD_B2",
            regime="BUCKET2_POSITIVE_CLV",
            trades=good_trades,
            n_trials=5,
            prod_imports=("math", "json"),
            num_tunable_params=4,
            artifact_type="PARAMETRIC_LOOKUP_TABLE",
        )
        self.assertEqual(ev_pass["verdict"], "PASS_GLASSBOX_GATE", msg=str(ev_pass))
        self.assertEqual(ev_pass["cpcv_6_2"]["n_splits"], 15)
        self.assertLessEqual(ev_pass["cpcv_6_2"]["pbo"], 0.20)
        self.assertGreater(ev_pass["dsr_prob"], 0.5)

        # Negative CLV trade stream must be rejected by POL-27 even if PnL looks positive
        neg_clv_trades = [
            CandidateTradeRecord(
                cluster_id=f"CL_{i:02d}",
                entry_ts=1797000000.0 + i * 7200.0,
                exit_ts=1797000000.0 + i * 7200.0 + 3600.0,
                entry_px=0.55,
                closing_px=0.50,  # -500 bps CLV
                pnl_usd=2.0,
                pnl_15x_usd=1.8,
                notional_usd=10.0,
                is_maker_0fee=True,
                won=True,
            )
            for i in range(24)
        ]
        ev_fail = evaluate_glassbox_candidate(
            idea_id="TEST_NEG_CLV",
            regime="BUCKET2_POSITIVE_CLV",
            trades=neg_clv_trades,
            n_trials=5,
            prod_imports=("math",),
            num_tunable_params=2,
            artifact_type="PURE_PYTHON_SHADOW_SPEC",
        )
        self.assertEqual(ev_fail["verdict"], "REJECT_GLASSBOX_GATE")
        self.assertTrue(any("POL27_CLV_BELOW_100BPS" in f for f in ev_fail["failures"]))

        # Idea card rendering & LF write check
        card = render_idea_card_markdown(
            idea_id="TEST_GOOD_B2",
            title="Test Idea",
            regime="BUCKET2_POSITIVE_CLV",
            notebook_source="colab/03_svi_wick_physics_and_dn_pairs.ipynb",
            artifact_type="PARAMETRIC_LOOKUP_TABLE",
            target_dominus_file="src/polymarket_research/barrier_onetouch_svi_engine.py",
            mechanism_summary="Test summary",
            economic_rationale="Test rationale",
            deterministic_rule_spec="x = 1.0",
            uma_and_execution_risks="Low risk",
            evaluation=ev_pass,
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = save_idea_card(card, idea_id="TEST_GOOD_B2", out_dir=Path(tmp))
            raw_b = p.read_bytes()
            self.assertNotIn(b"\r\n", raw_b)
            self.assertIn(b"PASS_GLASSBOX_GATE", raw_b)

    def test_v2_fee_math_parity(self) -> None:
        self.assertAlmostEqual(polymarket_v2_taker_fee_per_share(0.50), 0.0175, places=6)
        self.assertAlmostEqual(polymarket_v2_taker_fee_per_share(0.90), 0.0063, places=6)

    def test_all_four_notebooks_valid_json_lf_and_clean_ast(self) -> None:
        expected = [
            "00_master_run_all.ipynb",
            "01_r0_semantic_graph_and_milp.ipynb",
            "02_uma_dispute_and_queue_forensics.ipynb",
            "03_svi_wick_physics_and_dn_pairs.ipynb",
            "04_uncorrelated_weather_and_ideation.ipynb",
        ]
        for fname in expected:
            p = REPO_ROOT / "colab" / fname
            self.assertTrue(p.exists(), f"Missing notebook: {p}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {fname}")
            nb = json.loads(raw.decode("utf-8"))
            self.assertEqual(nb.get("nbformat"), 4)
            code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
            self.assertGreaterEqual(len(code_cells), 4)
            for idx, cell in enumerate(code_cells):
                src = "".join(cell.get("source") or [])
                py_lines = [
                    ("pass  # magic" if ln.lstrip().startswith(("%", "!")) else ln)
                    for ln in src.splitlines()
                ]
                ast.parse("\n".join(py_lines), filename=f"{fname}:cell_{idx}")

    def test_permission_gate_accepts_all_colab_factory_files(self) -> None:
        new_files = [
            "scripts/export_colab_research_pack.py",
            "colab/__init__.py",
            "colab/dominus_parity_kit.py",
            "colab/README.md",
            "colab/00_master_run_all.ipynb",
            "colab/01_r0_semantic_graph_and_milp.ipynb",
            "colab/02_uma_dispute_and_queue_forensics.ipynb",
            "colab/03_svi_wick_physics_and_dn_pairs.ipynb",
            "colab/04_uncorrelated_weather_and_ideation.ipynb",
            "ops/autonomy/colab_ideas/README.md",
            "ops/autonomy/colab_experiment_ledger.md",
            "tests/test_colab_glassbox_factory.py",
        ]
        diff_chunks = []
        for rel in new_files:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Expected file missing: {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF violation in {rel}")
            for ln in raw.decode("utf-8").splitlines():
                diff_chunks.append("+" + ln)
        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(new_files, "\n".join(diff_chunks))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
