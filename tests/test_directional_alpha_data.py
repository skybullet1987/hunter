"""Unit & database-integrity tests for `@data-eng` historical research dataset (`tests/test_directional_alpha_data.py`).

Compatible with pure Python 3.12 stdlib `unittest` on both `.venv` Python and
`"C:\\Program Files\\LibreOffice\\program\\python.exe"` (zero `numpy`/`pandas`/`pytest` deps).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.append(str(SRC_ROOT))

from directional_alpha.data_engineering import (  # noqa: E402
    CANONICAL_CATEGORIES,
    DEFAULT_AUDIT_MANIFEST_PATH,
    DEFAULT_HISTORICAL_DB_PATH,
    KMIA_D001_MARKET_IDS,
    QUALITY_ESTIMATED_SPREAD_ADJUSTED,
    QUALITY_EXTERNAL_PUBLIC_OBSERVED,
    QUALITY_OBSERVED_EXECUTABLE_L2,
    QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
    QUALITY_UNAVAILABLE,
    VALID_DATA_QUALITY_CLASSES,
    build_correlation_cluster_id,
    classify_market_category,
    compute_book_vwap_for_notional,
    compute_dataset_summary,
    compute_leak_free_cutoff,
    connect_research_db,
    detect_terminal_absorption_ts,
    initialize_research_db,
    load_dual_feed_ticks,
    load_external_series,
    load_leak_free_price_trajectories,
    load_observed_l2_snapshots,
    load_resolved_markets,
    parse_contract_semantics,
    parse_utc_timestamp,
    summarize_binary_l2_book,
    validate_data_quality_class,
)


class TestDataEngineeringPureLogic(unittest.TestCase):
    """Tests deterministic provenance, anti-lookahead, semantics, and L2 math helpers."""

    def test_provenance_enum_validation(self) -> None:
        for valid in (
            QUALITY_OBSERVED_EXECUTABLE_L2,
            QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,
            QUALITY_EXTERNAL_PUBLIC_OBSERVED,
            QUALITY_ESTIMATED_SPREAD_ADJUSTED,
            QUALITY_UNAVAILABLE,
        ):
            self.assertEqual(validate_data_quality_class(valid), valid)
        with self.assertRaises(ValueError):
            validate_data_quality_class("SYNTHETIC_MIDPOINT_FABRICATED")

    def test_utc_timestamp_parsing(self) -> None:
        ts1 = parse_utc_timestamp("2026-11-12T13:22:54.366939Z")
        ts2 = parse_utc_timestamp("2026-11-12 13:22:54.366939+00")
        self.assertIsNotNone(ts1)
        self.assertIsNotNone(ts2)
        assert ts1 is not None and ts2 is not None
        self.assertAlmostEqual(ts1, ts2, places=3)
        # Millisecond epoch auto-scaling
        self.assertAlmostEqual(parse_utc_timestamp(1794489774000) or 0.0, 1794489774.0, places=3)

    def test_rt01_early_close_and_zero_future_price_peeking(self) -> None:
        # Simulate real esports/sports trap: created 10:00Z, UMA closes 13:22Z, endDate 16:10Z
        created_ts = 1794477600.0
        closed_ts = 1794489774.0  # +3h22m
        scheduled_end_ts = 1794499800.0  # +6h10m (hours AFTER actual match ended!)
        pts_stay_zero = [
            (1794477632.0, 0.50),
            (1794480000.0, 0.005),
            (1794484825.0, 0.0005),
            (1794488418.0, 0.0005),
        ]
        pts_upset_comeback = [
            (1794477632.0, 0.50),
            (1794480000.0, 0.005),
            (1794484825.0, 0.65),
            (1794488418.0, 0.995),
        ]
        # Causal first-passage stopping time must be identical (1794480000.0) regardless of future comeback!
        self.assertEqual(
            detect_terminal_absorption_ts(pts_stay_zero),
            detect_terminal_absorption_ts(pts_upset_comeback),
        )

        res_zero = compute_leak_free_cutoff(
            created_ts=created_ts,
            scheduled_end_ts=scheduled_end_ts,
            closed_ts=closed_ts,
            automatically_resolved=False,
            sorted_price_points=pts_stay_zero,
        )
        res_comeback = compute_leak_free_cutoff(
            created_ts=created_ts,
            scheduled_end_ts=scheduled_end_ts,
            closed_ts=closed_ts,
            automatically_resolved=False,
            sorted_price_points=pts_upset_comeback,
        )
        # Critical @red-team #12 invariant: safe_decision_cutoff_ts MUST NOT depend on future prices!
        self.assertEqual(res_zero.safe_decision_cutoff_ts, res_comeback.safe_decision_cutoff_ts)
        self.assertLess(res_zero.safe_decision_cutoff_ts, scheduled_end_ts)
        self.assertLess(res_zero.safe_decision_cutoff_ts, closed_ts)
        self.assertGreater(res_zero.safe_decision_cutoff_ts, created_ts)

    def test_rt04_contract_semantics_and_polarity(self) -> None:
        neg = parse_contract_semantics("Will the Fed NOT cut interest rates in November?", ["Yes", "No"])
        self.assertTrue(neg.is_standard_yes_no)
        self.assertTrue(neg.has_negation_semantics)
        self.assertEqual(neg.semantic_type, "NEGATED_QUESTION")

        h2h = parse_contract_semantics("NBA: Lakers vs Celtics Winner", ["Lakers", "Celtics"])
        self.assertFalse(h2h.is_standard_yes_no)
        self.assertEqual(h2h.semantic_type, "HEAD_TO_HEAD_MATCHUP")

        updn = parse_contract_semantics("Bitcoin Up or Down - November 11, 4PM ET", ["Up", "Down"])
        self.assertFalse(updn.is_standard_yes_no)
        self.assertEqual(updn.semantic_type, "UP_DOWN_DIRECTIONAL")

        ph = parse_contract_semantics("Will Candidate B win the election?", ["Yes", "No"], group_item_title="Candidate B")
        self.assertTrue(ph.is_other_or_placeholder)
        self.assertEqual(ph.semantic_type, "OTHER_PLACEHOLDER")

    def test_rt06_category_and_cluster_grouping(self) -> None:
        cat_wx, _ = classify_market_category("Highest temperature in Miami on November 7?", slug="miami-daily-weather")
        self.assertEqual(cat_wx, "weather")
        cat_ec, _ = classify_market_category("Will the Fed decrease interest rates by 25 bps after FOMC?")
        self.assertEqual(cat_ec, "economics_macro")

        # Two strikes on BTC on the same UTC date must share one correlation_cluster_id!
        c1 = build_correlation_cluster_id(
            event_id="ev_1",
            category="crypto",
            slug="bitcoin-above-90k-nov-10",
            scheduled_end_ts=1794355200.0,
        )
        c2 = build_correlation_cluster_id(
            event_id="ev_2",
            category="crypto",
            slug="btc-hit-95k-nov-10",
            scheduled_end_ts=1794358800.0,
        )
        self.assertEqual(c1, c2)

    def test_rt02_l2_vwap_and_microprice_invariants(self) -> None:
        yb = [[0.60, 200.0], [0.58, 100.0]]
        ya = [[0.62, 20.0], [0.65, 200.0]]
        summ = summarize_binary_l2_book(yb, ya)
        self.assertEqual(summ["yes_best_bid"], 0.60)
        self.assertEqual(summ["yes_best_ask"], 0.62)
        self.assertGreater(summ["yes_obi_l1"], 0.0)
        # Positive OBI_L1 => microprice >= midpoint
        self.assertGreaterEqual(summ["yes_microprice"], summ["yes_mid"])
        # VWAP($25) walks past $12.40 top ask into 0.65 level => strictly > 0.62 best ask
        self.assertGreater(summ["vwap_yes_ask_25_usd"], 0.62)
        # Requesting $10,000 when book only has ~$142 ask depth returns None (never fabricates midpoint fills!)
        self.assertIsNone(compute_book_vwap_for_notional(summ["yes_asks"], 10_000.0, is_buy_ask=True))

    def test_sqlite_check_constraints_reject_invalid_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "test.sqlite3"
            conn = initialize_research_db(db_file)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO dataset_metadata VALUES ('k', '{}', '2026-11-12T00:00:00Z', 'INVALID_CLASS')"
                )
            conn.close()


class TestHistoricalResearchDatabaseIntegrity(unittest.TestCase):
    """Verifies the populated `data/directional_alpha/historical_dataset.sqlite3` artifact."""

    def test_database_and_manifest_exist_and_non_empty(self) -> None:
        self.assertTrue(DEFAULT_HISTORICAL_DB_PATH.exists(), f"Missing {DEFAULT_HISTORICAL_DB_PATH}")
        self.assertTrue(DEFAULT_AUDIT_MANIFEST_PATH.exists(), f"Missing {DEFAULT_AUDIT_MANIFEST_PATH}")
        manifest = json.loads(DEFAULT_AUDIT_MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertIn("summary", manifest)
        self.assertIn("documented_api_limitations_and_leakage_traps", manifest)
        self.assertGreaterEqual(len(manifest["documented_api_limitations_and_leakage_traps"]), 4)

    def test_stratified_multi_category_and_anti_survivorship_coverage(self) -> None:
        summary = compute_dataset_summary(DEFAULT_HISTORICAL_DB_PATH)
        rc = summary["row_counts"]
        self.assertGreaterEqual(rc["resolved_markets"], 500)
        self.assertGreater(rc["price_history"], 10_000)
        self.assertGreater(rc["l2_orderbook_snapshots"], 500)
        self.assertGreater(rc["dual_feed_l2_ticks"], 200)
        self.assertGreater(rc["external_reference_series"], 1_000)

        by_cat = summary["resolved_markets_by_category"]
        # Verify broad multi-category coverage across at least 8 canonical categories
        covered_cats = [c for c in CANONICAL_CATEGORIES if by_cat.get(c, {}).get("markets", 0) >= 15]
        self.assertGreaterEqual(len(covered_cats), 8, f"Insufficient category breadth: {by_cat}")

        # Verify large independent event cluster count for @stat-validator
        total_clusters = sum(v["clusters"] for v in by_cat.values())
        self.assertGreaterEqual(total_clusters, 200)

        # Verify RT-05 anti-survivorship: low-volume (<$500) AND void/disputed markets are retained!
        total_low_vol = sum(v["low_vol_lt_500_count"] for v in by_cat.values())
        total_void_disp = sum(v["void_or_disputed_count"] for v in by_cat.values())
        self.assertGreater(total_low_vol, 25, "Missing low-volume closed contracts (survivorship risk!)")
        self.assertGreater(total_void_disp, 0, "Missing disputed/50-50 void contracts!")

        # Verify D-001 KMIA disputed markets are flagged non-tradable (`is_disputed_or_frozen = 1`) if present
        with connect_research_db(DEFAULT_HISTORICAL_DB_PATH, readonly=True) as conn:
            for kmia_id in KMIA_D001_MARKET_IDS:
                row = conn.execute(
                    "SELECT is_disputed_or_frozen, winning_index FROM resolved_markets WHERE market_id = ?",
                    (kmia_id,),
                ).fetchone()
                if row is not None:
                    self.assertEqual(int(row["is_disputed_or_frozen"]), 1)
                    self.assertEqual(int(row["winning_index"]), -1)

    def test_zero_lookahead_timestamp_invariants_across_all_rows(self) -> None:
        with connect_research_db(DEFAULT_HISTORICAL_DB_PATH, readonly=True) as conn:
            # 1. Every leak-free price_history point MUST strictly precede safe_decision_cutoff_ts,
            #    effective_cutoff_ts, scheduled_end_ts, and closed_ts!
            bad_lf = conn.execute(
                """
                SELECT COUNT(*) FROM price_history ph
                JOIN resolved_markets rm ON rm.market_id = ph.market_id
                WHERE ph.is_leak_free_pre_outcome = 1
                  AND (
                      ph.ts_unix >= rm.safe_decision_cutoff_ts
                      OR ph.ts_unix >= rm.effective_cutoff_ts
                      OR ph.is_after_scheduled_end = 1
                      OR ph.is_after_closed = 1
                      OR ph.is_post_clinch_or_uma_tail = 1
                      OR ph.seconds_to_safe_cutoff <= 0
                  )
                """
            ).fetchone()[0]
            self.assertEqual(int(bad_lf), 0, f"Found {bad_lf} look-ahead violations in leak-free rows!")

            # 2. Every market's safe_decision_cutoff_ts must strictly precede or equal effective_cutoff_ts
            #    and never lie in the future (`<= now + 60s`), plus exact V2 fee_rate & maker=0 bounds (`RT-03`).
            import time as _time
            now_bound = _time.time() + 60.0
            bad_mkt = conn.execute(
                """
                SELECT COUNT(*) FROM resolved_markets
                WHERE safe_decision_cutoff_ts > effective_cutoff_ts
                   OR created_ts >= effective_cutoff_ts
                   OR safe_decision_cutoff_ts > ?
                   OR maker_base_fee_bps != 0.0
                   OR (fees_enabled = 0 AND fee_rate != 0.0)
                   OR (fee_type = 'zero_fees' AND (fees_enabled != 0 OR fee_rate != 0.0))
                   OR (fees_enabled = 1 AND (fee_rate <= 0.0 OR fee_rate > 0.15))
                """,
                (now_bound,),
            ).fetchone()[0]
            self.assertEqual(int(bad_mkt), 0)

            # 3. RT-13: US West Coast weather_daily EOD timestamp must be >= UTC midnight + 8h
            klax_row = conn.execute(
                "SELECT date_utc, ts_unix FROM external_reference_series WHERE domain='weather_daily' AND subject_key='KLAX' LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(klax_row)
            utc_eod = parse_utc_timestamp(f"{klax_row['date_utc']}T23:59:59Z")
            assert utc_eod is not None
            self.assertGreaterEqual(float(klax_row["ts_unix"]), utc_eod + 8.0 * 3600.0 - 1.0)

    def test_provenance_and_executable_quote_separation(self) -> None:
        with connect_research_db(DEFAULT_HISTORICAL_DB_PATH, readonly=True) as conn:
            # price_history must NEVER claim executable quotes
            exec_ph = conn.execute(
                "SELECT COUNT(*) FROM price_history WHERE is_executable_quote != 0 OR data_quality_class != ?",
                (QUALITY_OBSERVED_TRADE_OR_CLOB_SERIES,),
            ).fetchone()[0]
            self.assertEqual(int(exec_ph), 0)

            # l2_orderbook_snapshots and dual_feed_l2_ticks must all be OBSERVED_EXECUTABLE_L2
            bad_l2 = conn.execute(
                "SELECT COUNT(*) FROM l2_orderbook_snapshots WHERE is_executable_quote != 1 OR data_quality_class != ?",
                (QUALITY_OBSERVED_EXECUTABLE_L2,),
            ).fetchone()[0]
            self.assertEqual(int(bad_l2), 0)

            bad_df = conn.execute(
                "SELECT COUNT(*) FROM dual_feed_l2_ticks WHERE is_executable_quote != 1 OR data_quality_class != ?",
                (QUALITY_OBSERVED_EXECUTABLE_L2,),
            ).fetchone()[0]
            self.assertEqual(int(bad_df), 0)

            # All data_quality_class values across all tables belong to VALID_DATA_QUALITY_CLASSES
            for tbl in (
                "dataset_metadata",
                "resolved_markets",
                "price_history",
                "l2_orderbook_snapshots",
                "dual_feed_l2_ticks",
                "external_reference_series",
                "data_audit_log",
            ):
                classes = {
                    r[0]
                    for r in conn.execute(f"SELECT DISTINCT data_quality_class FROM {tbl}").fetchall()
                }
                self.assertTrue(classes.issubset(VALID_DATA_QUALITY_CLASSES), f"Invalid class in {tbl}: {classes}")

    def test_query_helpers_roundtrip(self) -> None:
        mkts = load_resolved_markets(require_leak_free_points=3, exclude_disputed_or_void=True)
        self.assertGreater(len(mkts), 200)
        sample_ids = [m["market_id"] for m in mkts[:15]]
        trajs = load_leak_free_price_trajectories(market_ids=sample_ids, leak_free_only=True)
        self.assertEqual(len(trajs), 15)
        for mid, pts in trajs.items():
            self.assertGreaterEqual(len(pts), 3, f"Expected >=3 points for {mid}")
            # Verify chronological ordering
            ts_list = [p["ts_unix"] for p in pts]
            self.assertEqual(ts_list, sorted(ts_list))

        l2 = load_observed_l2_snapshots(two_sided_only=True)
        self.assertGreater(len(l2), 300)
        df = load_dual_feed_ticks()
        self.assertGreater(len(df), 200)
        ext_crypto = load_external_series(domain="crypto_spot", subject_key="BTC")
        self.assertGreater(len(ext_crypto), 500)
        ext_wx = load_external_series(domain="weather_daily", subject_key="KLGA")
        self.assertGreater(len(ext_wx), 100)


if __name__ == "__main__":
    unittest.main()
