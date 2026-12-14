#!/usr/bin/env python3
"""
PCL-174 Track 3 Hermetic Regression & Adversarial Unit Test Suite:
  1. Leak 4 — Re-enable verified zero-unhedged-subset (`R-24`) 2-leg `NR2_PURE_CASH_CONVERT`
     (`c_net <= 0.985`, `>= 2.0x` L2 ask depth on both legs) in `_scan_ws_reactive_negrisk_arbs`
     even when `XV_SUBSET_NO_2LEG_BOX` is paused or dead complementary `YES` books are quiet on WS,
     while preserving `PCL-164` `_ws_dirty_nr_tokens` dirty-token filtering and `1.50s` throttle.
  2. Idea 5 — Selective `3`-leg high-depth (`>= 3.0x` L2) `NR2_PURE_CASH_CONVERT` bridge unblock at
     `$110+` reconciled NAV (`clip <= min(0.12 * nav, 15.0)`, `c_net <= 0.985`, `R-24` zero-subset)
     across `full_throttle_pipeline.py` and `alpha_124_shadow_daemon.py`, keeping `4+`-leg and all
     non-convert / sequential non-pure-cash bundles 100% quarantined below `$500` NAV (`POL-19` / `D-007`).
  3. Idea 3 — Direct-origin exact-minute NOAA TGFTP raw `.TXT` METAR push fetcher (`If-Modified-Since` /
     `ETag` conditional GET, `1.5s` timeout, `< 2 MiB` bounded cache, `:50..:57` & `00Z/06Z/12Z/18Z`
     `6h` synoptic `T`-group release windows / `120s` off-window TTL, graceful AviationWeather fallback)
     with strict `D-006` (`$` maintenance block on METAR & SPECI, exact `T`-group + `1snTTT`/`2snTTT`
     remarks vs `±0.55°C` absent-`T`-group rounding cushion) and `D-001` (`6707502`/`6707503` + `"disputed"`
     permanent exclusion).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
import src.polymarket_research.full_throttle_pipeline as ftp_mod
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_strict_pure_riskless_candidate,
    is_verified_3leg_nr2_pure_cash_convert,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import NegRiskConvertSlateSpec
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    BookLevel,
    CandidateStructure,
    InstrumentOrderBook,
    StateSpaceBuilder,
    UniversalArbVerifier,
    VerificationConfig,
)
from src.polymarket_research.weather_metar_engine import (
    WeatherBucket,
    WeatherEventSpec,
    compute_adaptive_metar_poll_ttl,
    compute_adaptive_noaa_tgftp_poll_ttl,
    compute_weather_probabilities,
    evaluate_d006_direct_metar_exceeded_lock,
    fetch_noaa_tgftp_metar_push_sync,
    parse_noaa_tgftp_metar_txt,
    parse_weather_event,
)
from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo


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


def _mk_typed_book(
    token_id: str,
    market_id: str,
    condition_id: str,
    asks: list[tuple[float, float]],
    bids: list[tuple[float, float]] | None = None,
    *,
    outcome_label: str = "NO",
    now_ts: float = 1_797_250_000.0,
) -> InstrumentOrderBook:
    return InstrumentOrderBook(
        instrument_id=token_id,
        market_id=market_id,
        condition_id=condition_id,
        outcome_label=outcome_label,
        bids=tuple(BookLevel(price=p, size=s) for p, s in (bids or [(0.40, 40.0)])),
        asks=tuple(BookLevel(price=p, size=s) for p, s in asks),
        fee_rate_bps=0.0,
        fee_exponent=1.0,
        tick_size=0.01,
        min_order_size=5.0,
        enable_order_book=True,
        book_timestamp_sec=now_ts,
    )


class TestPcl174NegRiskAndDirectMetarOracles(unittest.TestCase):
    def test_01_leak4_reactive_2leg_zero_subset_nr2_convert_and_pcl164_dirty_filter(self) -> None:
        now_ts = round(time.time(), 1)
        nrm_id = "0x" + ("ab" * 32)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cand_p),
                mock.patch.object(a124_mod, "STATE_FILE", state_p),
                mock.patch.object(a124_mod, "DATA_DIR", tmp_p),
            ):
                d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
                try:
                    d.live_account_equity_usd = 120.85
                    spec_4 = NegRiskConvertSlateSpec(
                        event_id="EVT_NR4",
                        slug="nr-4way-test",
                        title="4-Outcome Closed Partition",
                        neg_risk_market_id=nrm_id,
                        neg_risk_augmented=False,
                        total_market_count=4,
                        is_closed_convert_safe=True,
                        end_ts=now_ts + 7200.0,
                        brackets=[
                            {
                                "market_id": f"8800{i}",
                                "condition_id": f"0x{i+1:064x}",
                                "question_id": f"{nrm_id[:64]}{i:02x}",
                                "question_index": i,
                                "label": f"Out_{i}",
                                "yes_token": f"tok_y_{i}",
                                "no_token": f"tok_n_{i}",
                                "fee_rate": 0.0,
                                "fee_exponent": 1.0,
                            }
                            for i in range(4)
                        ],
                    )
                    d.negrisk_convert_slates = {"EVT_NR4": spec_4}
                    # Deliberately omit WS YES books on dead brackets 0 & 1; only active NO_2 & NO_3 are fresh on WS!
                    d._ws_books["tok_n_2"] = (
                        now_ts,
                        {"asset_id": "tok_n_2", "asks": [{"price": "0.46", "size": "35"}], "bids": [{"price": "0.45", "size": "20"}]},
                    )
                    d._ws_books["tok_n_3"] = (
                        now_ts,
                        {"asset_id": "tok_n_3", "asks": [{"price": "0.477", "size": "35"}], "bids": [{"price": "0.46", "size": "20"}]},
                    )

                    snap_gov = {
                        "riskless_boxes": {
                            "strict_pure_riskless_mode": True,
                            "enable_nr3_synthetic_overround": False,
                            "enable_nr_m1_dead_seed_fanout": False,
                            "enable_zerofee1_mergeable_sweeper": False,
                            "paused_riskless_sleeves": ["XV_SUBSET_NO_2LEG_BOX"],
                        }
                    }

                    with mock.patch.object(
                        type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                        "snapshot",
                        new_callable=mock.PropertyMock,
                        return_value=snap_gov,
                    ):
                        # (a) Fail-closed R-24 veto when only 1 of M-2=2 complementary outcomes is verified dead
                        d.__dict__["_ws_dead_q_by_event"] = {"EVT_NR4": {0}}
                        d.__dict__["_last_full_nr_ws_sweep_ts"] = now_ts - 5.0
                        d.__dict__["_ws_dirty_nr_tokens"] = {"tok_n_2"}
                        asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts))
                        self.assertFalse(cand_p.exists())

                        # (b) Both complementary outcomes {0, 1} verified dead (0 via _ws_dead_q, 1 via UMA on-chain NO)
                        d.__dict__["_ws_dead_q_by_event"] = {"EVT_NR4": {0}}
                        d.uma_onchain_cache["88001"] = (now_ts + 120.0, {"verified": True, "win_label": "NO"})
                        d.__dict__["_ws_dirty_nr_tokens"] = {"tok_n_2"}
                        asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 2.0))
                        self.assertTrue(cand_p.exists())
                        rows = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                        self.assertEqual(len(rows), 1)
                        r0 = rows[0]
                        self.assertEqual(r0["box_type"], "NEGRISK_CONVERT")
                        self.assertEqual(r0["convert_mode"], "NR2_PURE_CASH_CONVERT")
                        self.assertEqual(r0["sleeve_source"], "NR2_2LEG_CONVERT_NO_SUBSET_ARB")
                        self.assertIs(r0["nr2_zero_subset_verified"], True)
                        self.assertIs(r0["neg_risk_augmented"], False)
                        self.assertEqual(len(r0["no_legs"]), 2)
                        self.assertLessEqual(float(r0["box_cost_net"]), 0.985)
                        self.assertGreaterEqual(float(r0["min_leg_depth_mult"]), 2.0)
                        self.assertEqual(r0["yes_sell_legs"], [])
                        self.assertEqual(r0["retained_tail_tokens"], [])
                        ok_pure_2l, reason_2l = evaluate_strict_pure_riskless_candidate(r0, snap_gov)
                        self.assertTrue(ok_pure_2l, reason_2l)

                        # (c) PCL-164 dirty-slate filter preserved: empty dirty set skips rescan until 30s full sweep
                        d._last_d1_live_emit_ts.clear()
                        asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 4.0))
                        rows_after = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                        self.assertEqual(len(rows_after), 1)

                        # (d) Fail-closed veto on < 2.0x L2 ask depth (`8` shares < `2.0 * 5` = `10` shares)
                        d._ws_books["tok_n_3"] = (
                            now_ts + 6.0,
                            {"asset_id": "tok_n_3", "asks": [{"price": "0.47", "size": "8"}], "bids": [{"price": "0.46", "size": "20"}]},
                        )
                        d.__dict__["_ws_dirty_nr_tokens"] = {"tok_n_3"}
                        asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 6.0))
                        self.assertEqual(len([ln for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]), 1)

                        # (e) D-001 veto if any sibling bracket on the slate is disputed or 6707502/6707503
                        d._ws_books["tok_n_3"] = (
                            now_ts + 8.0,
                            {"asset_id": "tok_n_3", "asks": [{"price": "0.47", "size": "35"}], "bids": [{"price": "0.46", "size": "20"}]},
                        )
                        spec_4.brackets[0]["umaResolutionStatus"] = "disputed"
                        d.__dict__["_ws_dirty_nr_tokens"] = {"tok_n_3"}
                        asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 8.0))
                        self.assertEqual(len([ln for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]), 1)
                finally:
                    st_ex = d.__dict__.pop("_state_io_executor", None)
                    if st_ex is not None:
                        st_ex.shutdown(wait=True)

    def test_02_idea5_selective_3leg_nr2_pure_cash_convert_pipeline_and_quarantine_walls(self) -> None:
        now_ts = round(time.time(), 1)
        nrm_hex = "0x" + ("cd" * 32)
        states_3 = StateSpaceBuilder.multi_outcome_partition_states(
            [
                {"yes_token_id": "t_y1", "no_token_id": "t_n1", "label": "Out_1"},
                {"yes_token_id": "t_y2", "no_token_id": "t_n2", "label": "Out_2"},
                {"yes_token_id": "t_y3", "no_token_id": "t_n3", "label": "Out_3"},
            ],
            is_mutually_exclusive=True,
            is_exhaustive=True,
            is_negrisk=True,
        )
        books_3 = {
            "t_n1": _mk_typed_book("t_n1", "910001", "0xc1", [(0.64, 30.0)], now_ts=now_ts),
            "t_n2": _mk_typed_book("t_n2", "910002", "0xc2", [(0.65, 30.0)], now_ts=now_ts),
            "t_n3": _mk_typed_book("t_n3", "910003", "0xc3", [(0.65, 30.0)], now_ts=now_ts),
            "t_y1": _mk_typed_book("t_y1", "910001", "0xc1", [(0.36, 30.0)], outcome_label="YES", now_ts=now_ts),
            "t_y2": _mk_typed_book("t_y2", "910002", "0xc2", [(0.35, 30.0)], outcome_label="YES", now_ts=now_ts),
            "t_y3": _mk_typed_book("t_y3", "910003", "0xc3", [(0.35, 30.0)], outcome_label="YES", now_ts=now_ts),
        }
        meta_3 = {
            "910001": {"negRiskMarketID": nrm_hex, "questionIndex": 0, "conditionId": "0xc1", "negRiskAugmented": False},
            "910002": {"negRiskMarketID": nrm_hex, "questionIndex": 1, "conditionId": "0xc2", "negRiskAugmented": False},
            "910003": {"negRiskMarketID": nrm_hex, "questionIndex": 2, "conditionId": "0xc3", "negRiskAugmented": False},
        }
        struct_nr3 = CandidateStructure(
            candidate_id="PCL174_NR2_3LEG_OK",
            family="C",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_n1", market_id="910001", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_n2", market_id="910002", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_n3", market_id="910003", label="NO"),
                ActionLeg(
                    action_type=ActionType.NEGRISK_CONVERT,
                    burned_no_instrument_ids=("t_n1", "t_n2", "t_n3"),
                    minted_yes_instrument_ids=(),
                    market_id="910001",
                ),
            ),
            states=states_3,
            rule_verified=True,
            is_exhaustive_partition=True,
            is_mutually_exclusive=True,
            requires_exhaustive_partition=True,
            expected_lockup_hours=0.05,
            worst_case_lockup_hours=0.10,
        )
        # Non-convert 3-leg ALL-YES (`Family B`) bundle MUST stay quarantined < $500 NAV!
        books_3_yes_arb = {
            **books_3,
            "t_y1": _mk_typed_book("t_y1", "910001", "0xc1", [(0.31, 40.0)], outcome_label="YES", now_ts=now_ts),
            "t_y2": _mk_typed_book("t_y2", "910002", "0xc2", [(0.31, 40.0)], outcome_label="YES", now_ts=now_ts),
            "t_y3": _mk_typed_book("t_y3", "910003", "0xc3", [(0.31, 40.0)], outcome_label="YES", now_ts=now_ts),
        }
        struct_3yes = CandidateStructure(
            candidate_id="PCL174_3YES_NON_CONVERT",
            family="B",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_y1", market_id="910001", label="YES"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_y2", market_id="910002", label="YES"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="t_y3", market_id="910003", label="YES"),
            ),
            states=states_3,
            rule_verified=True,
            is_exhaustive_partition=True,
            is_mutually_exclusive=True,
            requires_exhaustive_partition=True,
            expected_lockup_hours=0.20,
            worst_case_lockup_hours=0.50,
        )
        # 4-leg NR2_PURE_CASH_CONVERT MUST stay strictly quarantined < $500 NAV!
        states_4 = StateSpaceBuilder.multi_outcome_partition_states(
            [
                {"yes_token_id": "y4_1", "no_token_id": "n4_1", "label": "O4_1"},
                {"yes_token_id": "y4_2", "no_token_id": "n4_2", "label": "O4_2"},
                {"yes_token_id": "y4_3", "no_token_id": "n4_3", "label": "O4_3"},
                {"yes_token_id": "y4_4", "no_token_id": "n4_4", "label": "O4_4"},
            ],
            is_mutually_exclusive=True,
            is_exhaustive=True,
            is_negrisk=True,
        )
        books_4 = {
            **books_3_yes_arb,
            **{
                f"n4_{k}": _mk_typed_book(f"n4_{k}", f"92000{k}", f"0xd{k}", [(0.70, 40.0)], now_ts=now_ts)
                for k in (1, 2, 3, 4)
            },
        }
        struct_nr4 = CandidateStructure(
            candidate_id="PCL174_NR2_4LEG_BLOCKED",
            family="C",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n4_1", market_id="920001", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n4_2", market_id="920002", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n4_3", market_id="920003", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="n4_4", market_id="920004", label="NO"),
                ActionLeg(
                    action_type=ActionType.NEGRISK_CONVERT,
                    burned_no_instrument_ids=("n4_1", "n4_2", "n4_3", "n4_4"),
                    minted_yes_instrument_ids=(),
                    market_id="920001",
                ),
            ),
            states=states_4,
            rule_verified=True,
            is_exhaustive_partition=True,
            is_mutually_exclusive=True,
            requires_exhaustive_partition=True,
            expected_lockup_hours=0.05,
            worst_case_lockup_hours=0.10,
        )

        ver_120 = UniversalArbVerifier(config=VerificationConfig(reconciled_nav_usd=120.85, max_budget_usd=60.0, now_ts=now_ts))
        rec_nr3 = ftp_mod.coerce_to_pipeline_record(struct_nr3, verifier=ver_120, books=books_3_yes_arb)
        rec_3yes = ftp_mod.coerce_to_pipeline_record(struct_3yes, verifier=ver_120, books=books_3_yes_arb)
        rec_nr4 = ftp_mod.coerce_to_pipeline_record(struct_nr4, verifier=ver_120, books=books_4)

        self.assertFalse(rec_nr3.d007_sub500_multileg_quarantine)
        self.assertTrue(rec_3yes.d007_sub500_multileg_quarantine)
        self.assertTrue(rec_nr4.d007_sub500_multileg_quarantine)

        # Below $110 NAV ($108.00), 3-leg NR2_PURE_CASH_CONVERT MUST remain quarantined!
        ver_108 = UniversalArbVerifier(config=VerificationConfig(reconciled_nav_usd=108.0, max_budget_usd=60.0, now_ts=now_ts))
        rec_nr3_low_nav = ftp_mod.coerce_to_pipeline_record(struct_nr3, verifier=ver_108, books=books_3_yes_arb)
        self.assertTrue(rec_nr3_low_nav.d007_sub500_multileg_quarantine)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_jsonl = tmp_p / "d1_live_box_candidates.jsonl"
            bridge = ftp_mod.HarvesterCandidateBridge(
                candidates_jsonl_path=cand_jsonl,
                dedupe_state_path=tmp_p / "dedupe.json",
                live_harvester_state_path=tmp_p / "nonexistent_lh_state.json",
            )
            rep = bridge.emit_verified_candidates(
                [rec_nr3, rec_3yes, rec_nr4],
                books_4,
                market_meta_by_id=meta_3,
                fallback_reconciled_nav_usd=120.85,
                now_ts=now_ts,
            )
            self.assertEqual(rep["candidates_emitted_this_cycle"], 1)
            self.assertEqual(rep["skipped_by_reason"].get("D007_MULTILEG_3PLUS_QUARANTINED"), 1)
            emitted = json.loads(cand_jsonl.read_text(encoding="utf-8").strip())
            self.assertEqual(emitted["box_type"], "NEGRISK_CONVERT")
            self.assertEqual(emitted["convert_mode"], "NR2_PURE_CASH_CONVERT")
            self.assertEqual(len(emitted["no_legs"]), 3)
            self.assertIs(emitted["nr2_zero_subset_verified"], True)
            self.assertIs(emitted["neg_risk_augmented"], False)
            self.assertGreaterEqual(float(emitted["min_leg_depth_mult"]), 3.0)
            self.assertAlmostEqual(float(emitted["box_cost_net"]), 1.94 / 2.0, places=4)
            self.assertLessEqual(float(emitted["box_cost_net"]), 0.985)
            # Clip capped at min(0.12 * 120.85, 15.0) = $14.502 -> floor(14.502 / 1.94) = 7 shares ($13.58 <= $14.502)
            self.assertEqual(int(emitted["shares"]), 7)
            self.assertLessEqual(float(emitted["shares"]) * 1.94, min(0.12 * 120.85, 15.0) + 1e-6)
            ok_3l_sc, _, reason_3l_sc = is_verified_3leg_nr2_pure_cash_convert(None, emitted, now_ts=now_ts)
            self.assertTrue(ok_3l_sc, reason_3l_sc)
            ok_pure_3l, reason_pure_3l = evaluate_strict_pure_riskless_candidate(
                emitted, {"riskless_boxes": {"strict_pure_riskless_mode": True}}
            )
            self.assertTrue(ok_pure_3l, reason_pure_3l)

            # Fail-closed R-24 rejection when a 4th unresolved sibling exists on the same negRiskMarketID
            meta_with_unresolved_4th = {
                **meta_3,
                "910004": {"negRiskMarketID": nrm_hex, "questionIndex": 3, "conditionId": "0xc4", "closed": False},
            }
            cand_jsonl_2 = tmp_p / "cands_r24_block.jsonl"
            bridge_2 = ftp_mod.HarvesterCandidateBridge(
                candidates_jsonl_path=cand_jsonl_2,
                dedupe_state_path=tmp_p / "dedupe2.json",
                live_harvester_state_path=tmp_p / "nonexistent_lh_state.json",
            )
            rep_r24 = bridge_2.emit_verified_candidates(
                [rec_nr3],
                books_4,
                market_meta_by_id=meta_with_unresolved_4th,
                fallback_reconciled_nav_usd=120.85,
                now_ts=now_ts,
            )
            self.assertEqual(rep_r24["candidates_emitted_this_cycle"], 0)

            # Fail-closed normalized c_net > 0.985 rejection (1.976 / 2.00 = 0.988 > 0.985 despite +$0.024 raw edge)
            books_high_cnet = {
                **books_3,
                "t_n1": _mk_typed_book("t_n1", "910001", "0xc1", [(0.658, 40.0)], now_ts=now_ts),
                "t_n2": _mk_typed_book("t_n2", "910002", "0xc2", [(0.659, 40.0)], now_ts=now_ts),
                "t_n3": _mk_typed_book("t_n3", "910003", "0xc3", [(0.659, 40.0)], now_ts=now_ts),
            }
            gate_hi = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
                structure=struct_nr3,
                books=books_high_cnet,
                reconciled_nav_usd=120.85,
                market_meta_by_id=meta_3,
                require_3leg_only=True,
            )
            self.assertFalse(gate_hi["ok"])

            # Fail-closed < 3.0x L2 depth rejection (`13` shares < `3.0 * 5` = `15` shares)
            books_thin_3 = {
                **books_3,
                "t_n3": _mk_typed_book("t_n3", "910003", "0xc3", [(0.65, 13.0)], now_ts=now_ts),
            }
            gate_thin = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
                structure=struct_nr3,
                books=books_thin_3,
                reconciled_nav_usd=120.85,
                market_meta_by_id=meta_3,
                require_3leg_only=True,
            )
            self.assertFalse(gate_thin["ok"])

    def test_03_idea3_noaa_tgftp_two_line_parser_d006_dollar_tgroup_055c_and_d001(self) -> None:
        # 1. Valid two-line NOAA TGFTP METAR with TsnTTTsnTTT, 1snTTT (6h max), and 2snTTT (6h min)
        tgftp_ok = (
            "2026/12/14 17:51\n"
            "KORD 141751Z 27014KT 10SM FEW030 M02/M08 A3015 RMK AO2 SLP221 T10221083 11011 21056\n"
        )
        parsed_ok = parse_noaa_tgftp_metar_txt(tgftp_ok, "KORD", tz_name="America/Chicago")
        self.assertTrue(parsed_ok["ok"])
        self.assertTrue(parsed_ok["d006_safe"])
        self.assertTrue(parsed_ok["has_t_remark"])
        self.assertFalse(parsed_ok["has_maintenance_indicator"])
        self.assertAlmostEqual(float(parsed_ok["temp_c"]), -2.2, places=2)
        self.assertAlmostEqual(float(parsed_ok["rmk_6h_max_c"]), -1.1, places=2)
        self.assertAlmostEqual(float(parsed_ok["rmk_6h_min_c"]), -5.6, places=2)
        self.assertEqual(float(parsed_ok["rounding_cushion_c"]), 0.0)

        # 2. Trailing FMH-1 `$` maintenance indicator blocked on routine METAR, WMO `=` suffix, and SPECI
        for raw_maint in (
            "2026/12/14 17:51\nKORD 141751Z 27014KT 10SM CLR 04/M02 A3015 RMK AO2 T00441022 $",
            "2026/12/14 17:51\nKORD 141751Z 27014KT 10SM CLR 04/M02 A3015 RMK AO2 T00441022 $=",
            "2026/12/14 17:50\nEGLC 141750Z AUTO 25010KT 9999 FEW030 08/04 Q1018 $",
            "2026/12/14 18:10\nSPECI KORD 141810Z 29022G32KT 3SM -SN BKN015 01/M01 A3010 RMK AO2 $",
        ):
            pm = parse_noaa_tgftp_metar_txt(raw_maint, "EGLC" if "EGLC" in raw_maint else "KORD", tz_name="UTC")
            self.assertTrue(pm["has_maintenance_indicator"])
            self.assertFalse(pm["d006_safe"])
            self.assertEqual(pm["block_reason"], "D006_FMH1_MAINTENANCE_INDICATOR")

        # 3. Absent T-group enforces conservative +/-0.55°C rounding cushion vs exact T-group 0.0°C cushion
        tgftp_no_t = "2026/12/14 15:50\nEGLC 141550Z AUTO 25010KT 9999 FEW030 17/10 Q1018"
        tgftp_with_t = "2026/12/14 15:50\nEGLC 141550Z AUTO 25010KT 9999 FEW030 17/10 Q1018 RMK T01700100"
        p_no_t = parse_noaa_tgftp_metar_txt(tgftp_no_t, "EGLC", tz_name="Europe/London")
        p_with_t = parse_noaa_tgftp_metar_txt(tgftp_with_t, "EGLC", tz_name="Europe/London")
        self.assertFalse(p_no_t["has_t_remark"])
        self.assertAlmostEqual(float(p_no_t["rounding_cushion_c"]), 0.55, places=2)
        self.assertTrue(p_with_t["has_t_remark"])
        self.assertAlmostEqual(float(p_with_t["rounding_cushion_c"]), 0.0, places=2)

        bkt_15 = WeatherBucket("99015", "0xc15", "15°C or below", "15C-", "y15", "n15", "C", float("-inf"), 15.0)
        bkt_16 = WeatherBucket("99016", "0xc16", "16°C", "16C", "y16", "n16", "C", 16.0, 16.0)
        bkt_17 = WeatherBucket("99017", "0xc17", "17°C", "17C", "y17", "n17", "C", 17.0, 17.0)
        bkt_18 = WeatherBucket("99018", "0xc18", "18°C or higher", "18C+", "y18", "n18", "C", 18.0, float("inf"))

        # At 17°C WITHOUT T-group: 17.0 - 0.55 = 16.45 -> 16°C! So 16°C is NOT exceeded, while <=15°C IS exceeded!
        lk_16_no_t = evaluate_d006_direct_metar_exceeded_lock(
            bkt_16, p_no_t, metric="HIGH", obs_date=date(2026, 12, 14), tz_name="Europe/London"
        )
        lk_15_no_t = evaluate_d006_direct_metar_exceeded_lock(
            bkt_15, p_no_t, metric="HIGH", obs_date=date(2026, 12, 14), tz_name="Europe/London"
        )
        lk_16_with_t = evaluate_d006_direct_metar_exceeded_lock(
            bkt_16, p_with_t, metric="HIGH", obs_date=date(2026, 12, 14), tz_name="Europe/London"
        )
        self.assertFalse(lk_16_no_t["locked_no"])
        self.assertTrue(lk_15_no_t["locked_no"])
        self.assertTrue(lk_16_with_t["locked_no"])

        # Also verify compute_weather_probabilities does NOT lock single-degree 17°C without T-group, even past obs_date
        sp_eglc = WeatherEventSpec(
            event_id="ev_eglc",
            slug="london-high-dec-14",
            series_slug="london-daily-weather",
            title="Highest temperature in London on December 14?",
            icao="EGLC",
            city="London",
            lat=51.5053,
            lon=0.0553,
            tz_name="Europe/London",
            obs_date=date(2026, 12, 14),
            metric="HIGH",
            unit="C",
            fee_type="zero_fees",
            end_date_iso="2026-12-15T12:00:00Z",
            buckets=[bkt_15, bkt_16, bkt_17, bkt_18],
        )
        eval_next_day = datetime(2026, 12, 15, 1, 0, tzinfo=ZoneInfo("Europe/London")).astimezone(timezone.utc)
        res_no_t = compute_weather_probabilities(sp_eglc, eval_next_day, [p_no_t["obs"]], {})
        res_with_t = compute_weather_probabilities(sp_eglc, eval_next_day, [p_with_t["obs"]], {})
        self.assertFalse(res_no_t["is_solar_lock"])
        self.assertTrue(res_with_t["is_solar_lock"])

        # 4. Permanent D-001 exclusion of 6707502 / 6707503 and umaResolutionStatus == "disputed"
        for bad_mid, bad_uma in (("6707502", ""), ("6707503", ""), ("99099", "disputed")):
            b_bad = WeatherBucket(bad_mid, "0xbad", "15°C or below", "15C-", "yb", "nb", "C", float("-inf"), 15.0, uma_resolution_status=bad_uma)
            self.assertTrue(b_bad.is_d001_excluded())
            res_bad = evaluate_d006_direct_metar_exceeded_lock(
                b_bad, p_with_t, metric="HIGH", obs_date=date(2026, 12, 14), tz_name="Europe/London", uma_resolution_status=bad_uma
            )
            self.assertFalse(res_bad["locked_no"])
            self.assertEqual(res_bad["reason"], "D001_DISPUTED_OR_FROZEN_EXCLUDED")

        ev_gamma_d001 = {
            "id": "ev_kmia_chk",
            "title": "Highest temperature in Miami on December 14, 2026?",
            "endDate": "2026-12-15T05:00:00Z",
            "description": "Resolves via https://aviationweather.gov/api/data/metar?ids=KMIA routine METAR (excluding SPECI).",
            "markets": [
                {"id": "6707502", "conditionId": "0x1", "groupItemTitle": "75°F or below", "clobTokenIds": '["y1","n1"]'},
                {"id": "6707503", "conditionId": "0x2", "groupItemTitle": "76-77°F", "clobTokenIds": '["y2","n2"]'},
                {"id": "991003", "conditionId": "0x3", "groupItemTitle": "78-79°F", "clobTokenIds": '["y3","n3"]', "umaResolutionStatus": "disputed"},
                {"id": "991004", "conditionId": "0x4", "groupItemTitle": "80-81°F", "clobTokenIds": '["y4","n4"]'},
                {"id": "991005", "conditionId": "0x5", "groupItemTitle": "82-83°F", "clobTokenIds": '["y5","n5"]'},
                {"id": "991006", "conditionId": "0x6", "groupItemTitle": "84-85°F", "clobTokenIds": '["y6","n6"]'},
                {"id": "991007", "conditionId": "0x7", "groupItemTitle": "86°F or higher", "clobTokenIds": '["y7","n7"]'},
            ],
        }
        parsed_ev = parse_weather_event(ev_gamma_d001)
        self.assertIsNotNone(parsed_ev)
        assert parsed_ev is not None
        parsed_mids = {b.market_id for b in parsed_ev.buckets}
        self.assertNotIn("6707502", parsed_mids)
        self.assertNotIn("6707503", parsed_mids)
        self.assertNotIn("991003", parsed_mids)

    def test_04_idea3_conditional_get_304_bounded_cache_adaptive_cadence_and_awc_fallback(self) -> None:
        # 1. Adaptive polling cadence (:50..:57 & 00Z/06Z/12Z/18Z synoptic windows -> 10s; off-window -> 120s)
        self.assertEqual(compute_adaptive_noaa_tgftp_poll_ttl("KORD", None, datetime(2026, 12, 14, 14, 54, tzinfo=timezone.utc)), 10.0)
        self.assertEqual(compute_adaptive_noaa_tgftp_poll_ttl("KORD", None, datetime(2026, 12, 14, 6, 4, tzinfo=timezone.utc)), 10.0)
        self.assertEqual(compute_adaptive_noaa_tgftp_poll_ttl("KORD", None, datetime(2026, 12, 14, 17, 56, tzinfo=timezone.utc)), 10.0)
        self.assertEqual(compute_adaptive_noaa_tgftp_poll_ttl("KORD", None, datetime(2026, 12, 14, 14, 25, tzinfo=timezone.utc)), 120.0)
        # Preserve legacy AWC 36h poll TTL contract
        self.assertEqual(compute_adaptive_metar_poll_ttl("KLGA", None, datetime(2026, 12, 14, 14, 25, tzinfo=timezone.utc)), 300.0)

        # 2. Conditional GET (`ETag` + `If-Modified-Since` -> `304 Not Modified`), `1.5s` timeout, and bounded LRU cache
        seen_reqs: list[tuple[dict[str, str], float]] = []
        call_idx = {"n": 0}
        body_bytes = b"2026/12/14 15:51\nKLGA 141551Z 31011KT 10SM CLR 08/M01 A3018 RMK AO2 T00831011\n"

        class _FakeResp:
            status = 200
            headers = {"ETag": '"tgftp-klga-1551"', "Last-Modified": "Mon, 14 Dec 2026 15:52:00 GMT"}

            def read(self, _n: int = -1) -> bytes:
                return body_bytes

            def close(self) -> None:
                pass

        def _fake_opener(req, timeout: float = 0.0):
            hdrs = {k.lower(): v for k, v in req.header_items()}
            seen_reqs.append((hdrs, timeout))
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                return _FakeResp()
            if call_idx["n"] == 2:
                raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, io.BytesIO(b""))
            raise TimeoutError("simulated TGFTP timeout")

        local_cache: OrderedDict[str, dict] = OrderedDict()
        r1 = fetch_noaa_tgftp_metar_push_sync(
            "KLGA", "America/New_York", cache=local_cache, now_ts=1_797_263_520.0, opener=_fake_opener
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["http_status"], 200)
        self.assertFalse(r1["not_modified"])
        self.assertAlmostEqual(seen_reqs[0][1], 1.5, places=2)
        self.assertAlmostEqual(float(r1["temp_c"]), 8.3, places=2)

        r2 = fetch_noaa_tgftp_metar_push_sync(
            "KLGA", "America/New_York", cache=local_cache, now_ts=1_797_263_535.0, opener=_fake_opener
        )
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["http_status"], 304)
        self.assertTrue(r2["not_modified"])
        self.assertEqual(seen_reqs[1][0].get("if-none-match"), '"tgftp-klga-1551"')
        self.assertEqual(seen_reqs[1][0].get("if-modified-since"), "Mon, 14 Dec 2026 15:52:00 GMT")

        # 3. Network failure sets fallback_required=True cleanly without crashing
        r3 = fetch_noaa_tgftp_metar_push_sync(
            "KORD", "America/Chicago", cache=local_cache, now_ts=1_797_263_540.0, opener=_fake_opener
        )
        self.assertFalse(r3["ok"])
        self.assertTrue(r3["fallback_required"])

        # 4. Bounded cache cap (`max_cache_entries=8`)
        def _ok_opener(_req, timeout: float = 0.0):
            return _FakeResp()

        for idx_s in range(20):
            icao_fake = f"K{idx_s:03d}"
            fetch_noaa_tgftp_metar_push_sync(
                icao_fake, "UTC", cache=local_cache, max_cache_entries=8, now_ts=1_797_263_600.0 + idx_s, opener=_ok_opener
            )
        self.assertLessEqual(len(local_cache), 8)

    def test_05_idea3_and_idea5_alpha124_weather_tgftp_wiring_and_reactive_3leg_convert(self) -> None:
        now_ts = round(time.time(), 1)
        nrm_id = "0x" + ("ef" * 32)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cand_p),
                mock.patch.object(a124_mod, "STATE_FILE", state_p),
                mock.patch.object(a124_mod, "DATA_DIR", tmp_p),
            ):
                d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
                try:
                    # 1. Alpha124 reactive 3-leg NR2_PURE_CASH_CONVERT on 5-outcome closed partition with 2 dead siblings
                    spec_5 = NegRiskConvertSlateSpec(
                        event_id="EVT_NR5",
                        slug="nr-5way-test",
                        title="5-Outcome Closed Partition",
                        neg_risk_market_id=nrm_id,
                        neg_risk_augmented=False,
                        total_market_count=5,
                        is_closed_convert_safe=True,
                        end_ts=now_ts + 7200.0,
                        brackets=[
                            {
                                "market_id": f"8900{i}",
                                "condition_id": f"0x{i+10:064x}",
                                "question_id": f"{nrm_id[:64]}{i:02x}",
                                "question_index": i,
                                "label": f"Out5_{i}",
                                "yes_token": f"t5_y_{i}",
                                "no_token": f"t5_n_{i}",
                                "fee_rate": 0.0,
                                "fee_exponent": 1.0,
                            }
                            for i in range(5)
                        ],
                    )
                    d.negrisk_convert_slates = {"EVT_NR5": spec_5}
                    d.__dict__["_ws_dead_q_by_event"] = {"EVT_NR5": {0, 1}}
                    for idx_live, px_s in ((2, "0.64"), (3, "0.65"), (4, "0.65")):
                        d._ws_books[f"t5_n_{idx_live}"] = (
                            now_ts,
                            {
                                "asset_id": f"t5_n_{idx_live}",
                                "asks": [{"price": px_s, "size": "30"}],
                                "bids": [{"price": "0.62", "size": "20"}],
                            },
                        )

                    # Below $110 NAV ($105.0) -> 3-leg blocked
                    d.live_account_equity_usd = 105.0
                    d.__dict__["_last_full_nr_ws_sweep_ts"] = now_ts - 5.0
                    d.__dict__["_ws_dirty_nr_tokens"] = {"t5_n_2"}
                    asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts))
                    self.assertFalse(cand_p.exists())

                    # At $120.85 NAV -> 3-leg emitted with shares capped at floor(14.502 / 1.94) = 7 and depth_mult >= 3.0
                    d.live_account_equity_usd = 120.85
                    d.__dict__["_ws_dirty_nr_tokens"] = {"t5_n_2"}
                    asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 2.0))
                    self.assertTrue(cand_p.exists())
                    em_3 = json.loads(cand_p.read_text(encoding="utf-8").strip())
                    self.assertEqual(em_3["box_type"], "NEGRISK_CONVERT")
                    self.assertEqual(em_3["convert_mode"], "NR2_PURE_CASH_CONVERT")
                    self.assertEqual(len(em_3["no_legs"]), 3)
                    self.assertEqual(int(em_3["shares"]), 7)
                    self.assertGreaterEqual(float(em_3["min_leg_depth_mult"]), 3.0)
                    self.assertLessEqual(float(em_3["box_cost_net"]), 0.985)

                    # 2. Alpha124 scan_weather_markets direct NOAA TGFTP push merge & trailing `$` SPECI/METAR maintenance veto
                    now_utc = datetime.now(timezone.utc)
                    obs_today = now_utc.date()
                    sp_w = WeatherEventSpec(
                        event_id="ev_w_tgftp",
                        slug="london-tgftp-test",
                        series_slug="london-daily-weather",
                        title="Highest temperature in London today?",
                        icao="EGLC",
                        city="London",
                        lat=51.5053,
                        lon=0.0553,
                        tz_name="UTC",
                        obs_date=obs_today,
                        metric="HIGH",
                        unit="C",
                        fee_type="zero_fees",
                        end_date_iso=datetime.fromtimestamp(now_ts + 43200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        buckets=[
                            WeatherBucket("7701", "0x71", "10°C or below", "10-", "wy1", "wn1", "C", float("-inf"), 10.0, neg_risk=True),
                            WeatherBucket("7702", "0x72", "11°C", "11", "wy2", "wn2", "C", 11.0, 11.0, neg_risk=True),
                            WeatherBucket("7703", "0x73", "12°C", "12", "wy3", "wn3", "C", 12.0, 12.0, neg_risk=True),
                            WeatherBucket("7704", "0x74", "13°C or higher", "13+", "wy4", "wn4", "C", 13.0, float("inf"), neg_risk=True),
                        ],
                    )
                    d.weather_events = {"ev_w_tgftp": sp_w}
                    d.taf_cache[f"EGLC_{obs_today.isoformat()}"] = (now_ts, {})
                    d.ensemble_cache["EGLC"] = (now_ts, {int((now_ts // 3600) * 3600 + 3600): [9.0] * 30})
                    tg_obs_line = (
                        f"{obs_today.strftime('%Y/%m/%d')} {now_utc.strftime('%H:%M')}\n"
                        f"EGLC {obs_today.strftime('%d')}{now_utc.strftime('%H%M')}Z AUTO 25008KT 9999 CLR 14/06 Q1020 RMK T01420060\n"
                    )
                    tg_parsed = parse_noaa_tgftp_metar_txt(tg_obs_line, "EGLC", tz_name="UTC")
                    self.assertTrue(tg_parsed["ok"])
                    with (
                        mock.patch.object(a124_mod, "fetch_metar_observations_sync", return_value=[]),
                        mock.patch.object(a124_mod, "fetch_noaa_tgftp_metar_push_sync", return_value=tg_parsed),
                    ):
                        opps_w: list[dict] = []
                        asyncio.run(d.scan_weather_markets(opps_w))
                    cached_metars = d.metar_cache.get(f"EGLC_{obs_today.isoformat()}")
                    self.assertIsNotNone(cached_metars)
                    assert cached_metars is not None
                    self.assertEqual(len(cached_metars[1]), 1)
                    self.assertAlmostEqual(float(cached_metars[1][0].temp_c), 14.2, places=2)
                    self.assertLessEqual(len(d.__dict__.get("_tgftp_metar_cache", {})), 128)
                finally:
                    st_ex = d.__dict__.pop("_state_io_executor", None)
                    if st_ex is not None:
                        st_ex.shutdown(wait=True)

    def test_06_qa_adversarial_r24_partial_meta_polarity_counting_dead_q_and_speci_latch(self) -> None:
        now_ts = round(time.time(), 1)
        nrm_hex = "0x" + ("19" * 32)

        # 1(a). Incomplete mkt_meta on M=5 partition (only bought legs {2, 3, 4} or {0, 1, 2} loaded) MUST fail closed!
        books_m5 = {
            f"tn5_{i}": _mk_typed_book(f"tn5_{i}", f"95000{i}", f"0xf{i}", [(0.64, 30.0)], now_ts=now_ts)
            for i in range(5)
        }
        states_m5 = StateSpaceBuilder.multi_outcome_partition_states(
            [{"yes_token_id": f"ty5_{i}", "no_token_id": f"tn5_{i}", "label": f"O_{i}"} for i in range(5)],
            is_mutually_exclusive=True,
            is_exhaustive=True,
            is_negrisk=True,
        )
        struct_234 = CandidateStructure(
            candidate_id="QA_PARTIAL_META_234",
            family="C",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_2", market_id="950002", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_3", market_id="950003", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_4", market_id="950004", label="NO"),
                ActionLeg(
                    action_type=ActionType.NEGRISK_CONVERT,
                    burned_no_instrument_ids=("tn5_2", "tn5_3", "tn5_4"),
                    minted_yes_instrument_ids=(),
                    market_id="950002",
                ),
            ),
            states=states_m5,
            rule_verified=True,
            is_exhaustive_partition=True,
            is_mutually_exclusive=True,
            requires_exhaustive_partition=True,
        )
        partial_meta_234 = {
            f"95000{i}": {"negRiskMarketID": nrm_hex, "questionIndex": i, "conditionId": f"0xf{i}"}
            for i in (2, 3, 4)
        }
        gate_partial_234 = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
            structure=struct_234,
            books=books_m5,
            reconciled_nav_usd=120.85,
            market_meta_by_id=partial_meta_234,
            require_3leg_only=True,
        )
        self.assertFalse(gate_partial_234["ok"])
        self.assertEqual(gate_partial_234["reason"], "R24_INCOMPLETE_NEGRISK_SIBLING_META")

        struct_012 = CandidateStructure(
            candidate_id="QA_PARTIAL_META_012",
            family="C",
            legs=(
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_0", market_id="950000", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_1", market_id="950001", label="NO"),
                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="tn5_2", market_id="950002", label="NO"),
                ActionLeg(
                    action_type=ActionType.NEGRISK_CONVERT,
                    burned_no_instrument_ids=("tn5_0", "tn5_1", "tn5_2"),
                    minted_yes_instrument_ids=(),
                    market_id="950000",
                ),
            ),
            states=states_m5,
            rule_verified=True,
            is_exhaustive_partition=True,
            is_mutually_exclusive=True,
            requires_exhaustive_partition=True,
        )
        partial_meta_012 = {
            f"95000{i}": {"negRiskMarketID": nrm_hex, "questionIndex": i, "conditionId": f"0xf{i}", "total_market_count": 5}
            for i in (0, 1, 2)
        }
        gate_partial_012 = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
            structure=struct_012,
            books=books_m5,
            reconciled_nav_usd=120.85,
            market_meta_by_id=partial_meta_012,
            require_3leg_only=True,
        )
        self.assertFalse(gate_partial_012["ok"])
        self.assertEqual(gate_partial_012["reason"], "R24_INCOMPLETE_NEGRISK_SIBLING_META")

        # 1(b). Reversed outcomes ["No", "Yes"] polarity check: op=["0", "1"] means YES won (NOT dead_no)!
        self.assertFalse(
            ftp_mod._is_market_meta_verified_dead_no(
                {"id": "950000", "closed": True, "outcomes": '["No", "Yes"]', "outcomePrices": '["0", "1"]'}
            )
        )
        self.assertTrue(
            ftp_mod._is_market_meta_verified_dead_no(
                {"id": "950000", "closed": True, "outcomes": '["No", "Yes"]', "outcomePrices": '["1", "0"]'}
            )
        )
        full_meta_yes_winner_reversed = {
            "950000": {"negRiskMarketID": nrm_hex, "questionIndex": 0, "closed": True, "outcomes": ["No", "Yes"], "outcomePrices": ["0", "1"]},
            "950001": {"negRiskMarketID": nrm_hex, "questionIndex": 1, "closed": True, "outcomes": ["No", "Yes"], "outcomePrices": ["1", "0"]},
            **partial_meta_234,
        }
        gate_rev_yes = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
            structure=struct_234,
            books=books_m5,
            reconciled_nav_usd=120.85,
            market_meta_by_id=full_meta_yes_winner_reversed,
            require_3leg_only=True,
        )
        self.assertFalse(gate_rev_yes["ok"])
        self.assertEqual(gate_rev_yes["reason"], "R24_UNVERIFIED_COMPLEMENT_OUTCOME")

        full_meta_all_dead_ok = {
            **full_meta_yes_winner_reversed,
            "950000": {"negRiskMarketID": nrm_hex, "questionIndex": 0, "closed": True, "outcomes": ["No", "Yes"], "outcomePrices": ["1", "0"]},
        }
        gate_full_ok = ftp_mod.evaluate_pcl174_nr2_pure_cash_convert_gate(
            structure=struct_234,
            books=books_m5,
            reconciled_nav_usd=120.85,
            market_meta_by_id=full_meta_all_dead_ok,
            require_3leg_only=True,
        )
        self.assertTrue(gate_full_ok["ok"])

        # 2 & 3. Counting-slate _ws_dead_q_by_event hydration under enable_nr_m1_dead_seed_fanout=False
        #        AND latching SPECI `$` maintenance veto + TTL cache-hit TGFTP re-merge across AWC refresh!
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            with (
                mock.patch.object(a124_mod, "D1_LIVE_CANDIDATES_FILE", cand_p),
                mock.patch.object(a124_mod, "STATE_FILE", state_p),
                mock.patch.object(a124_mod, "DATA_DIR", tmp_p),
            ):
                d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
                try:
                    d.live_account_equity_usd = 120.85
                    nrm_cnt = "0x" + ("44" * 32)
                    cnt_spec = NegRiskConvertSlateSpec(
                        event_id="EVT_CNT4",
                        slug="elon-tweets-4way",
                        title="Elon Tweets 4-Way Closed Partition",
                        neg_risk_market_id=nrm_cnt,
                        neg_risk_augmented=False,
                        total_market_count=4,
                        is_closed_convert_safe=True,
                        end_ts=now_ts + 7200.0,
                        brackets=[
                            {
                                "market_id": f"9700{i}",
                                "condition_id": f"0x{i+30:064x}",
                                "question_id": f"{nrm_cnt[:64]}{i:02x}",
                                "question_index": i,
                                "label": f"Cnt_{i}",
                                "yes_token": f"cnt_y_{i}",
                                "no_token": f"cnt_n_{i}",
                                "fee_rate": 0.0,
                                "fee_exponent": 1.0,
                            }
                            for i in range(4)
                        ],
                    )
                    d.negrisk_convert_slates = {"EVT_CNT4": cnt_spec}

                    class _FakeCntBr:
                        def __init__(self, mid: str, y_tok: str, n_tok: str) -> None:
                            self.market_id = mid
                            self.yes_token = y_tok
                            self.no_token = n_tok
                            self.fee_rate = 0.0

                    class _FakeCntSlate:
                        event_id = "EVT_CNT4"
                        slug = "elon-tweets-4way"
                        handle = "elonmusk"
                        window_end_ts = now_ts + 7200.0
                        brackets = [_FakeCntBr(f"9700{i}", f"cnt_y_{i}", f"cnt_n_{i}") for i in range(4)]

                    d.counting_slates = {"EVT_CNT4": _FakeCntSlate()}
                    cnt_books_mock = {
                        "cnt_n_2": {"asks": [{"price": "0.46", "size": "30"}], "bids": [{"price": "0.45", "size": "20"}]},
                        "cnt_n_3": {"asks": [{"price": "0.47", "size": "30"}], "bids": [{"price": "0.46", "size": "20"}]},
                    }
                    snap_pol29 = {
                        "riskless_boxes": {
                            "strict_pure_riskless_mode": True,
                            "enable_nr_m1_dead_seed_fanout": False,
                            "enable_xtrack1_expanded_handles": False,
                            "enable_xtrack1_6handle_dead_no": False,
                        }
                    }
                    with (
                        mock.patch.object(
                            type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                            "snapshot",
                            new_callable=mock.PropertyMock,
                            return_value=snap_pol29,
                        ),
                        mock.patch.object(a124_mod, "fetch_xtracker_user_stats_sync", return_value={"verified_count": 55}),
                        mock.patch.object(
                            a124_mod,
                            "evaluate_counting_dead_no_locks",
                            return_value=(55, [_FakeCntBr("97000", "cnt_y_0", "cnt_n_0"), _FakeCntBr("97001", "cnt_y_1", "cnt_n_1")]),
                        ),
                        mock.patch.object(d, "fetch_books_batch", new=mock.AsyncMock(return_value=cnt_books_mock)),
                        mock.patch.object(d, "scan_uma_resolution_bonds", new=mock.AsyncMock(return_value=None)),
                    ):
                        asyncio.run(d._scan_phase2_macro_counting_gas([], now_ts))
                    self.assertEqual(d.__dict__.get("_ws_dead_q_by_event", {}).get("EVT_CNT4"), {0, 1})
                    self.assertTrue(cand_p.exists())
                    em_cnt = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                    self.assertEqual(len(em_cnt), 1)
                    self.assertEqual(em_cnt[0]["convert_mode"], "NR2_PURE_CASH_CONVERT")
                    self.assertEqual(em_cnt[0]["sleeve_source"], "NR2_2LEG_CONVERT_NO_SUBSET_ARB")

                    # 3. Latching SPECI `$` maintenance veto across obs_date + TTL cache-hit TGFTP re-merge on AWC refresh
                    now_utc = datetime.now(timezone.utc)
                    obs_today = now_utc.date()
                    sp_maint = WeatherEventSpec(
                        event_id="ev_kord_latch",
                        slug="kord-latch-test",
                        series_slug="chicago-daily-weather",
                        title="Highest temperature in Chicago today?",
                        icao="KORD",
                        city="Chicago",
                        lat=41.9742,
                        lon=-87.9073,
                        tz_name="UTC",
                        obs_date=obs_today,
                        metric="HIGH",
                        unit="C",
                        fee_type="zero_fees",
                        end_date_iso=datetime.fromtimestamp(now_ts + 43200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        buckets=[
                            WeatherBucket("7801", "0x81", "10°C or below", "10-", "ky1", "kn1", "C", float("-inf"), 10.0, neg_risk=True),
                            WeatherBucket("7802", "0x82", "11°C", "11", "ky2", "kn2", "C", 11.0, 11.0, neg_risk=True),
                            WeatherBucket("7803", "0x83", "12°C", "12", "ky3", "kn3", "C", 12.0, 12.0, neg_risk=True),
                            WeatherBucket("7804", "0x84", "13°C or higher", "13+", "ky4", "kn4", "C", 13.0, float("inf"), neg_risk=True),
                        ],
                    )
                    d.weather_events = {"ev_kord_latch": sp_maint}
                    d.taf_cache[f"KORD_{obs_today.isoformat()}"] = (now_ts, {})
                    d.ensemble_cache["KORD"] = (now_ts, {int((now_ts // 3600) * 3600 + 3600): [8.0] * 30})
                    speci_dollar = parse_noaa_tgftp_metar_txt(
                        f"{obs_today.strftime('%Y/%m/%d')} {now_utc.strftime('%H:%M')}\n"
                        f"SPECI KORD {obs_today.strftime('%d')}{now_utc.strftime('%H%M')}Z 29020KT 5SM -SN BKN020 15/06 A3010 RMK AO2 $\n",
                        "KORD",
                        tz_name="UTC",
                    )
                    clean_after_speci = parse_noaa_tgftp_metar_txt(
                        f"{obs_today.strftime('%Y/%m/%d')} {now_utc.strftime('%H:%M')}\n"
                        f"KORD {obs_today.strftime('%d')}{now_utc.strftime('%H%M')}Z 29012KT 10SM CLR 15/06 A3012 RMK AO2 T01540061\n",
                        "KORD",
                        tz_name="UTC",
                    )
                    self.assertTrue(speci_dollar["has_maintenance_indicator"])
                    self.assertFalse(clean_after_speci["has_maintenance_indicator"])

                    # Cycle A: SPECI ... $ latches ("KORD", obs_today.isoformat()) = True
                    with (
                        mock.patch.object(a124_mod, "fetch_metar_observations_sync", return_value=[]),
                        mock.patch.object(a124_mod, "fetch_noaa_tgftp_metar_push_sync", return_value=speci_dollar),
                    ):
                        asyncio.run(d.scan_weather_markets([]))
                    self.assertTrue(d.__dict__.get("_tgftp_maint_dates", {}).get(("KORD", obs_today.isoformat())))

                    # Cycle B: Next routine METAR overwrites NOAA .TXT without `$` -> latch MUST persist for obs_today!
                    d.__dict__["_tgftp_poll_meta"]["KORD"] = (now_ts - 600.0, None)
                    opps_after_maint: list[dict] = []
                    with (
                        mock.patch.object(a124_mod, "fetch_metar_observations_sync", return_value=[]),
                        mock.patch.object(a124_mod, "fetch_noaa_tgftp_metar_push_sync", return_value=clean_after_speci),
                    ):
                        asyncio.run(d.scan_weather_markets(opps_after_maint))
                    self.assertTrue(d.__dict__.get("_tgftp_maint_dates", {}).get(("KORD", obs_today.isoformat())))
                    self.assertFalse(any(o.get("sleeve") in ("W1_SOLAR_PEAK_LOCK", "W1_LOW_TROUGH_LOCK") for o in opps_after_maint))

                    # Cycle C: TTL cache-hit re-merge preserves cached TGFTP T-group obs when AWC 300s refresh returns []
                    d.metar_cache[f"KORD_{obs_today.isoformat()}"] = (now_ts - 999.0, [])
                    d.__dict__["_tgftp_poll_meta"]["KORD"] = (time.time(), clean_after_speci["obs"])
                    with (
                        mock.patch.object(a124_mod, "fetch_metar_observations_sync", return_value=[]),
                        mock.patch.object(
                            a124_mod,
                            "fetch_noaa_tgftp_metar_push_sync",
                            side_effect=AssertionError("TGFTP should hit TTL cache without network call"),
                        ),
                        mock.patch.object(a124_mod, "compute_adaptive_noaa_tgftp_poll_ttl", return_value=120.0),
                    ):
                        asyncio.run(d.scan_weather_markets([]))
                    remerged = d.metar_cache.get(f"KORD_{obs_today.isoformat()}")
                    self.assertIsNotNone(remerged)
                    assert remerged is not None
                    self.assertEqual(len(remerged[1]), 1)
                    self.assertAlmostEqual(float(remerged[1][0].temp_c), 15.4, places=2)
                finally:
                    st_ex = d.__dict__.pop("_state_io_executor", None)
                    if st_ex is not None:
                        st_ex.shutdown(wait=True)


if __name__ == "__main__":
    unittest.main()
