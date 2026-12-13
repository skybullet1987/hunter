#!/usr/bin/env python3
"""
Unit tests for Dominus v11.0 Colab Shadow Tournament Model Discovery Engine:
  - ShadowTournamentBlueprint POL-27/POL-28/POL-29/Glass-Box/Slot-Budget gate
  - rank_shadow_pruning_candidates (protects live core & open trades; ranks bleeders/dead weight)
  - simulate_clob_history_maker_trade (strictly causal 0%-fee maker cross-through & 1.5x stress)
  - export_colab_research_pack.py dynamic optional column export (`token_ids_json`, fees)
  - colab/06_shadow_model_discovery_engine.ipynb & 00_master_run_all.ipynb valid JSON/LF/AST
  - PermissionGate.inspect_candidate_diff == (True, []) compliance
"""

from __future__ import annotations

import ast
import gzip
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
    PROTECTED_LIVE_CORE_TRACKS,
    CandidateTradeRecord,
    ShadowTournamentBlueprint,
    classify_market_vertical,
    evaluate_glassbox_candidate,
    format_colab_ledger_row,
    mine_telemetry_subniches,
    rank_shadow_pruning_candidates,
    render_shadow_blueprint_markdown,
    simulate_clob_history_maker_trade,
    validate_shadow_blueprint,
)
from scripts.export_colab_research_pack import export_universe_slices
from src.paa_os.permissions import PermissionGate


def _make_passing_eval(idea_id: str = "T14A_TEST") -> dict:
    trades = [
        CandidateTradeRecord(
            cluster_id=f"EV_{i:02d}",
            entry_ts=1797000000.0 + i * 7200.0,
            exit_ts=1797000000.0 + i * 7200.0 + 3600.0,
            entry_px=0.80,
            closing_px=0.83,  # +300 bps CLV
            pnl_usd=2.5 if (i % 5 != 0) else -1.5,
            pnl_15x_usd=2.1 if (i % 5 != 0) else -1.7,
            notional_usd=10.0,
            is_maker_0fee=True,
            won=(i % 5 != 0),
        )
        for i in range(25)
    ]
    return evaluate_glassbox_candidate(
        idea_id=idea_id,
        regime="BUCKET2_POSITIVE_CLV",
        trades=trades,
        n_trials=105,
        prod_imports=("math", "re"),
        num_tunable_params=4,
        artifact_type="PURE_PYTHON_SHADOW_SPEC",
    )


def _base_blueprint(**overrides) -> ShadowTournamentBlueprint:
    kwargs = dict(
        track_id="T14A_NONCRYPTO_FLB_SHORT_TTE_MAKER",
        title="Non-Crypto Short-TTE FLB Maker",
        regime="BUCKET2_POSITIVE_CLV",
        notebook_source="colab/06_shadow_model_discovery_engine.ipynb",
        mechanism_summary="Retail overpays for non-crypto longshots <=48h.",
        economic_rationale="0%-fee passive maker harvests structural vig without crypto correlation.",
        oracle_source="Polymarket CLOB + Verified Official URL Clock",
        settlement_void_parity_notes="Excludes 50-50 voids, geopolitics, KMIA (D-001), niche domains.",
        settlement_void_parity_verified=True,
        execution_mode="POST_ONLY_MAKER",
        tte_cap_hours=48.0,
        is_strictly_atomic_or_single_leg=True,
        entry_pricing_formula="quote POST_ONLY_MAKER at fav_px - 0.01 when 0.78 <= fav_px <= 0.93",
        exit_fair_prob_formula="fair_prob = clamp(clob_mid_fav + bias_adj, 0.01, 0.99)",
        prod_imports=("math", "re"),
        num_tunable_params=4,
        estimated_spec_loc=85,
        artifact_type="PURE_PYTHON_SHADOW_SPEC",
        uses_binary_weights=False,
        is_crypto_correlated=False,
        colab_trials_consumed=3,
        recommended_prune_track="T9Z_DEAD_TRACK",
    )
    kwargs.update(overrides)
    return ShadowTournamentBlueprint(**kwargs)


class TestColabShadowDiscoveryEngine(unittest.TestCase):
    def test_blueprint_validator_passes_clean_candidate_and_renders_md(self) -> None:
        ev = _make_passing_eval()
        self.assertEqual(ev["verdict"], "PASS_GLASSBOX_GATE")
        bp = _base_blueprint()
        val = validate_shadow_blueprint(
            bp,
            evaluation=ev,
            existing_track_ids=("T4C_MIDRANGE_DERIBIT_IV_SKEW", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"),
            active_shadow_track_count=49,
            baseline_dsr_trials=102,
        )
        self.assertEqual(val["verdict"], "READY_FOR_SHADOW_ARENA", msg=str(val))
        self.assertEqual(val["cumulative_dsr_trials"], 105)
        self.assertEqual(val["failures"], [])

        md = render_shadow_blueprint_markdown(bp, val, evaluation=ev)
        self.assertIn("READY_FOR_SHADOW_ARENA", md)
        self.assertIn("T9Z_DEAD_TRACK", md)
        self.assertIn("POL-28", md)

        row = format_colab_ledger_row(
            notebook="06_shadow_model_discovery_engine.ipynb",
            idea_id=bp.track_id,
            regime=bp.regime,
            n_trials=val["cumulative_dsr_trials"],
            avg_clv_bps=ev["avg_clv_bps"],
            pf_15x=ev["pf_15x"],
            pbo=ev["cpcv_6_2"]["pbo"],
            artifact_summary="Holdout pass | Prune=T9Z_DEAD_TRACK",
            verdict=val["verdict"],
        )
        self.assertIn("`105`", row)
        self.assertIn("`READY_FOR_SHADOW_ARENA`", row)

    def test_blueprint_validator_blocks_all_policy_violations(self) -> None:
        ev = _make_passing_eval()

        # 1. Missing Day-1 POL-28 exit fair_prob formula
        v_exit = validate_shadow_blueprint(_base_blueprint(exit_fair_prob_formula=""), evaluation=ev)
        self.assertEqual(v_exit["verdict"], "REJECT_BLUEPRINT")
        self.assertIn("POL28_MISSING_DAY1_EXIT_FAIR_PROB_FORMULA", v_exit["failures"])

        # 2. TTE > 48h or non-maker in Bucket 2
        v_b2 = validate_shadow_blueprint(
            _base_blueprint(tte_cap_hours=96.0, execution_mode="TAKER"),
            evaluation=ev,
        )
        self.assertEqual(v_b2["verdict"], "REJECT_BLUEPRINT")
        self.assertTrue(any("POL27_BUCKET2_MUST_BE_POST_ONLY_MAKER" in f for f in v_b2["failures"]))
        self.assertTrue(any("POL28_TTE_CAP_OUT_OF_RANGE" in f for f in v_b2["failures"]))

        # 3. Non-atomic 2-leg box masquerading as R0 (POL-29)
        v_r0 = validate_shadow_blueprint(
            _base_blueprint(
                track_id="R0_45_BAD_TWO_LEG",
                regime="R0_ATOMIC",
                is_strictly_atomic_or_single_leg=False,
            ),
        )
        self.assertEqual(v_r0["verdict"], "REJECT_BLUEPRINT")
        self.assertIn("POL29_NON_ATOMIC_TWO_LEG_FORBIDDEN_AS_R0", v_r0["failures"])

        # 4. Duplicate track ID & missing prune slot when active >= 45
        v_slot = validate_shadow_blueprint(
            _base_blueprint(recommended_prune_track=None),
            existing_track_ids=("T14A_NONCRYPTO_FLB_SHORT_TTE_MAKER",),
            active_shadow_track_count=49,
        )
        self.assertEqual(v_slot["verdict"], "REJECT_BLUEPRINT")
        self.assertTrue(any("DUPLICATE_TRACK_ID" in f for f in v_slot["failures"]))
        self.assertTrue(any("SLOT_BUDGET_REQUIRES_PRUNE_TRACK" in f for f in v_slot["failures"]))

        # 5. Cannot prune a protected Owner-authorized live core track
        v_core = validate_shadow_blueprint(
            _base_blueprint(recommended_prune_track="T4C_MIDRANGE_DERIBIT_IV_SKEW"),
            active_shadow_track_count=49,
        )
        self.assertEqual(v_core["verdict"], "REJECT_BLUEPRINT")
        self.assertTrue(any("CANNOT_PRUNE_PROTECTED_LIVE_CORE" in f for f in v_core["failures"]))

        # 6. Unverified void parity + forbidden ML import
        v_void = validate_shadow_blueprint(
            _base_blueprint(
                settlement_void_parity_verified=False,
                prod_imports=("math", "xgboost"),
            ),
        )
        self.assertEqual(v_void["verdict"], "REJECT_BLUEPRINT")
        self.assertIn("UNVERIFIED_SETTLEMENT_AND_VOID_PARITY", v_void["failures"])
        self.assertTrue(any("FORBIDDEN_PROD_ML_IMPORTS" in f for f in v_void["failures"]))

    def test_blueprint_two_tier_early_shadow_admission(self) -> None:
        # 5 strong real-L2 maker clusters (like T15C NHL: 4W/1L, +1500 bps CLV, PF > 3, LBO > 0)
        # should get ADMIT_TO_SHADOW_ARENA (read-only shadow only) rather than REJECT_BLUEPRINT!
        early_trades = [
            CandidateTradeRecord(
                cluster_id=f"NHL_{i}",
                entry_ts=1797000000.0 + i * 7200.0,
                exit_ts=1797000000.0 + i * 7200.0 + 3600.0,
                entry_px=0.52,
                closing_px=0.60,  # +800 bps CLV
                pnl_usd=7.0 if i < 4 else -5.0,
                pnl_15x_usd=6.5 if i < 4 else -5.2,
                notional_usd=10.0,
                is_maker_0fee=True,
                won=(i < 4),
            )
            for i in range(5)
        ]
        ev_early = evaluate_glassbox_candidate(
            idea_id="T15C_EARLY_TEST",
            regime="BUCKET2_POSITIVE_CLV",
            trades=early_trades,
            n_trials=105,
            prod_imports=("math", "re"),
            num_tunable_params=3,
            artifact_type="PURE_PYTHON_SHADOW_SPEC",
        )
        self.assertEqual(ev_early["verdict"], "REJECT_GLASSBOX_GATE")  # < 20 clusters for live graduation
        bp = _base_blueprint(track_id="T15C_EARLY_TEST", num_tunable_params=3)
        val = validate_shadow_blueprint(bp, evaluation=ev_early, active_shadow_track_count=49, baseline_dsr_trials=102)
        self.assertEqual(val["verdict"], "ADMIT_TO_SHADOW_ARENA", msg=str(val))
        self.assertEqual(val["failures"], [])
        self.assertTrue(any("EARLY_SHADOW_ADMISSION" in w for w in val["warnings"]))

    def test_rank_shadow_pruning_candidates_protects_live_core_and_open_positions(self) -> None:
        mock_state = {
            "tracks": {
                "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
                    "signals_seen": 100,
                    "open_positions": {},
                    "closed_trades": [{"pnl_15x_usd": -10.0, "clv_bps": -200.0}] * 10,
                },
                "T9X_OPEN_TRADE_TRACK": {
                    "signals_seen": 0,
                    "open_positions": {"POS_1": {"shares": 5.0}},
                    "closed_trades": [],
                },
                "T9A_NEG_CLV_BLEEDER": {
                    "signals_seen": 40,
                    "open_positions": {},
                    "closed_trades": [{"pnl_15x_usd": -3.0, "clv_bps": -450.0}] * 10,
                },
                "T9B_ZERO_SIGNAL_ZOMBIE": {
                    "signals_seen": 0,
                    "open_positions": {},
                    "closed_trades": [],
                },
                "T9C_PAUSED_ALREADY": {
                    "signals_seen": 0,
                    "open_positions": {},
                    "closed_trades": [],
                },
            }
        }
        ranked = rank_shadow_pruning_candidates(
            mock_state,
            paused_tracks={"T9C_PAUSED_ALREADY"},
            protected_tracks=PROTECTED_LIVE_CORE_TRACKS,
            top_k=10,
        )
        ids = [r["track_id"] for r in ranked]
        self.assertNotIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", ids)
        self.assertNotIn("T9X_OPEN_TRADE_TRACK", ids)
        self.assertNotIn("T9C_PAUSED_ALREADY", ids)
        self.assertEqual(ids[0], "T9A_NEG_CLV_BLEEDER")
        self.assertEqual(ranked[0]["reason"], "NEGATIVE_CLV_BLEEDER")
        self.assertIn("T9B_ZERO_SIGNAL_ZOMBIE", ids)

    def test_simulate_clob_history_maker_trade_causality_and_stress(self) -> None:
        # Chronological (ts, yes_px) series:
        # t0=1000: 0.80 -> quote YES limit @ 0.79 (needs cross-through <= 0.785)
        # t1=4600: 0.78 -> fills!
        # t2=8200: 0.84 -> penultimate closing price (+500 bps CLV vs 0.79)
        # t3=11800: 0.99 -> settlement (YES won)
        pts = [
            (1000.0, 0.80),
            (4600.0, 0.78),
            (8200.0, 0.84),
            (11800.0, 0.99),
        ]
        tr = simulate_clob_history_maker_trade(
            cluster_id="SERIES:EV1",
            price_points=pts,
            entry_idx=0,
            side="YES",
            limit_px=0.79,
            settled_yes_outcome=1,
            notional_usd=10.0,
        )
        self.assertIsNotNone(tr)
        assert tr is not None
        self.assertTrue(tr.is_maker_0fee)
        self.assertTrue(tr.won)
        self.assertEqual(tr.entry_ts, 4600.0)
        self.assertAlmostEqual(tr.clv_bps(), 500.0, places=2)
        self.assertGreater(tr.pnl_usd, tr.pnl_15x_usd)
        self.assertGreater(tr.pnl_15x_usd, 0.0)

        # If price NEVER crosses <= limit_px - cushion, must return None (no optimistic touch fill)
        no_fill_pts = [
            (1000.0, 0.80),
            (4600.0, 0.792),  # Above 0.79 - 0.005 = 0.785
            (8200.0, 0.88),
            (11800.0, 0.99),
        ]
        tr_none = simulate_clob_history_maker_trade(
            cluster_id="SERIES:EV2",
            price_points=no_fill_pts,
            entry_idx=0,
            side="YES",
            limit_px=0.79,
            settled_yes_outcome=1,
        )
        # Post-settlement terminal bars (e.g., +24h padded esports end_ts) must never leak into closing_px
        padded_esports_pts = [
            (1000.0, 0.72),
            (4600.0, 0.70),  # fills at 0.71 limit
            (8200.0, 0.001),  # already settled post-match!
            (11800.0, 0.001),
        ]
        tr_padded = simulate_clob_history_maker_trade(
            cluster_id="SERIES:ESPORTS_PADDED",
            price_points=padded_esports_pts,
            entry_idx=0,
            side="YES",
            limit_px=0.71,
            settled_yes_outcome=0,
        )
        self.assertIsNone(tr_padded)

    def test_mine_telemetry_subniches_uncovers_buried_alpha_and_toxic_slices(self) -> None:
        self.assertEqual(classify_market_vertical("Maple Leafs vs Bruins", "", "T2B"), "NHL")
        self.assertEqual(classify_market_vertical("Highest temp in LAX", "", "T5B"), "WEATHER")
        mock_state = {
            "tracks": {
                "T2B_SPORTS_SHARP_ANCHOR": {
                    "closed_trades": [
                        # 5 winning NHL 0%-fee maker clusters buried inside losing parent
                        *[
                            {
                                "pos_key": f"NHL_{i}",
                                "cluster_id": f"NHL_G{i}",
                                "question": f"Bruins vs Rangers Game {i}",
                                "execution_mode": "PREGAME_PASSIVE_MAKER",
                                "realized_pnl_15x_usd": 5.0 if i < 4 else -2.0,
                                "clv_bps": 250.0,
                            }
                            for i in range(5)
                        ],
                        # 5 losing Weather clusters dragging parent negative
                        *[
                            {
                                "pos_key": f"WX_{i}",
                                "cluster_id": f"WX_D{i}",
                                "question": f"Highest temperature NYC day {i}",
                                "execution_mode": "TAKER",
                                "realized_pnl_15x_usd": -10.0,
                                "clv_bps": -300.0,
                            }
                            for i in range(5)
                        ],
                    ]
                }
            }
        }
        res = mine_telemetry_subniches(mock_state, min_clusters=4)
        self.assertEqual(len(res["hidden_alpha_subniches"]), 1)
        h0 = res["hidden_alpha_subniches"][0]
        self.assertEqual(h0["vertical"], "NHL")
        self.assertTrue(h0["buried_in_losing_parent"])
        self.assertGreater(h0["pnl_15x_usd"], 0.0)
        self.assertEqual(len(res["toxic_subniches"]), 1)
        self.assertEqual(res["toxic_subniches"][0]["vertical"], "WEATHER")

    def test_export_universe_slices_dynamically_includes_token_ids_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            db_path = tpath / "with_tokens.sqlite3"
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
                    token_ids_json TEXT, indicative_prices_json TEXT, active INT, closed INT, archived INT,
                    accepting_orders INT, enable_order_book INT, neg_risk INT,
                    neg_risk_augmented INT, neg_risk_other INT, neg_risk_market_id TEXT,
                    is_augmented_placeholder INT, is_50_50_outcome INT, fees_enabled INT,
                    fee_rate_bps INT, maker_fee_bps INT, fee_schedule_rate REAL, fee_type TEXT,
                    tick_size REAL, min_order_size REAL, holding_rewards_enabled INT,
                    uma_resolution_status TEXT, resolution_source TEXT, description_rule_hash TEXT,
                    rule_summary TEXT, start_date_iso TEXT, end_date_iso TEXT, end_ts REAL,
                    volume_24hr REAL, volume_total REAL, liquidity_usd REAL, category TEXT,
                    tags_json TEXT, series_slug TEXT, is_kmia_frozen_d001 INT
                );
                INSERT INTO events VALUES (
                    'E1','ev-1','EV1','NBA Test','nba-2026','Sports','[]',0,1,0,1,0,0,0,0,'',
                    'https://nba.com','2026-12-01','2026-12-10',1797000000,0,50000,0,'BINARY',0,0,0,0,1
                );
                INSERT INTO markets VALUES (
                    'M1','E1','C1','m-1','Will Team A win?','',0,'["Yes","No"]',
                    '["111111","222222"]','["1.0","0.0"]',
                    0,1,0,0,1,0,0,0,'',0,0,0,0,0,0.0,'zero_fee',0.01,5,0,'resolved',
                    'https://nba.com','h1','Official NBA box score','2026-12-01','2026-12-10',
                    1797000000,0,50000,0,'Sports','[]','nba-2026',0
                );
                """
            )
            conn.commit()
            conn.close()

            exported = export_universe_slices(universe_db_path=db_path, staging_dir=tpath / "stage")
            self.assertIn("universe/universe_clean_resolved_sample.jsonl.gz", exported)
            with gzip.open(tpath / "stage" / "universe" / "universe_clean_resolved_sample.jsonl.gz", "rt", encoding="utf-8") as fh:
                row = json.loads(fh.readline())
            self.assertEqual(row["token_ids_json"], '["111111","222222"]')
            self.assertEqual(row["fee_schedule_rate"], 0.0)

    def test_notebook_06_and_master_valid_json_lf_ast_and_permission_gate(self) -> None:
        files_to_check = [
            "colab/dominus_parity_kit.py",
            "colab/06_shadow_model_discovery_engine.ipynb",
            "colab/00_master_run_all.ipynb",
            "colab/README.md",
            "scripts/export_colab_research_pack.py",
            "tests/test_colab_shadow_discovery_engine.py",
        ]
        diff_chunks = []
        for rel in files_to_check:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Missing file: {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF violation in {rel}")
            if rel.endswith(".ipynb"):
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
                    ast.parse("\n".join(py_lines), filename=f"{rel}:cell_{idx}")
            for ln in raw.decode("utf-8").splitlines():
                diff_chunks.append("+" + ln)

        # Ensure 00_master_run_all wires DISCOVERY_06 preset
        nb00 = json.loads((REPO_ROOT / "colab" / "00_master_run_all.ipynb").read_text(encoding="utf-8"))
        nb00_src = "\n".join("".join(c.get("source") or []) for c in nb00["cells"])
        self.assertIn("06_shadow_model_discovery_engine.ipynb", nb00_src)

        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(files_to_check, "\n".join(diff_chunks))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
