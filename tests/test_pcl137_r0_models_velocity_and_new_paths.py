#!/usr/bin/env python3
"""
PCL-137 Phase 1A Regression Suite:
  1. B1.1: Multi-rung deterministic fill-velocity ranker (`compute_r0_velocity_score`, `_r0_better`,
     `select_top_k_r0_rungs` up to `K=3` distinct anchors), dead `< $100` explicit-`volume24hr` maker skip,
     and 100% omitted/`None` synthetic fixture backward compatibility.
  2. B1.2: `evaluate_r0_multi_leg_box()` high-probability maker anchor ceiling lift (`0.96 -> 0.985`) +
     `R0_38` adjacent crypto range brackets on same mutually-exclusive NegRisk event (rejecting standalone/overlapping).
  3. B1.3: `_build_r0_live_bridge_payload()` `0%`-fee box parity (`eff_cost <= 0.991`, `leg2_depth >= 1.50x`)
     while preserving `0.985` / `2.25x` on fee-bearing boxes.
  4. New Pure-R0 Tracks `R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT` (`BARBELL_R0_39_NR_FAV_MAKER_CONV`) and
     `R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX` (`BARBELL_R0_40_IMPLICATION_MAKER_BOX`) wired in lockstep
     across all registries, full arena cycle, and 45s zero-HTTP `run_live_fast_refresh()`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
)
from src.paa_os.permissions import PermissionGate, load_autonomy_config  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TRACK_TO_LIVE_SLEEVE,
    compute_r0_velocity_score,
    evaluate_r0_38_crypto_range_disjoint_no_boxes,
    evaluate_r0_39_negrisk_favorite_pair_maker_convert,
    evaluate_r0_40_cross_market_implication_maker_boxes,
    evaluate_r0_multi_leg_box,
    scan_r0_price_family_models,
    select_top_k_r0_rungs,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES,
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

R0_39_TID = "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"
R0_40_TID = "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX"
NEW_R0_TRACKS = (R0_39_TID, R0_40_TID)


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


class TestPCL137R0ModelsVelocityAndNewPaths(unittest.TestCase):
    def test_01_lockstep_registries_contiguous_r0_40_dsr_honesty_and_shadow_isolation(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 44)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 44)
        self.assertEqual(len(R0_TOURNAMENT_LIVE_SLEEVES), 44)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)

        for idx, r_tid in enumerate(R0_TOURNAMENT_TRACK_IDS, start=1):
            self.assertTrue(r_tid.startswith(f"R0_{idx:02d}_"), f"Non-contiguous R0 track at {idx}: {r_tid}")

        self.assertEqual(R0_TRACK_TO_LIVE_SLEEVE[R0_39_TID], "BARBELL_R0_39_NR_FAV_MAKER_CONV")
        self.assertEqual(R0_TRACK_TO_LIVE_SLEEVE[R0_40_TID], "BARBELL_R0_40_IMPLICATION_MAKER_BOX")
        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        for tid in NEW_R0_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            slv = BARBELL_TRACK_TO_LIVE_SLEEVE[tid]
            self.assertIn(slv, GRADUATED_BARBELL_SLEEVES)
            self.assertNotIn(slv, PURE_R0_CORE_SLEEVES)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertTrue(BARBELL_LIVE_ELIGIBLE_SPECS[tid]["require_zero_losses"])
            self.assertEqual(BARBELL_LIVE_ELIGIBLE_SPECS[tid]["min_clusters"], 15)
            self.assertIn(tid, ebg.TRACK_SPECS)
            self.assertIn(tid, ebg.TRACK_INTRODUCED_UTC)
            self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            _rb_137 = cfg.get("riskless_boxes") or {}
            if bool(_rb_137.get("single_leg_post_clinch_only_mode", False)) or not bool(
                _rb_137.get("enable_xm_passive_maker_canary", False)
            ):
                self.assertNotIn(tid, live_grad)
            else:
                self.assertIn(tid, live_grad)
            self.assertIn(tid, _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES)
            self.assertIn(slv, _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES)
            fac, direc = resolve_non_r0_macro_factor_direction({"track_id": tid, "live_sleeve": slv, "cluster_id": f"C_{tid}"})
            self.assertNotEqual(fac, "UNKNOWN")
            self.assertEqual(direc, "NEUTRAL")

        rep = ebg.evaluate_barbell_graduation(
            {
                "schema": "dominus_barbell_shadow_v1",
                "started_ts": 1_800_000_000.0,
                "updated_ts": 1_800_010_000.0,
                "nav_usd": 1000.0,
                "cycle_count": 5,
                "feed_health": {"books_requested": 100, "books_fetched": 100},
                "tracks": {},
            },
            now_ts=1_800_010_000.0,
            n_boot=50,
        )
        self.assertEqual(rep["silence_ttl_summary"]["dsr_n_trials"], 111)

    def test_02_b1_1_multi_rung_velocity_ranking_dead_wing_skip_and_top3_distinct_anchors(self) -> None:
        now_ts = 1_797_530_000.0
        end_iso = "2026-12-22T17:00:00Z"

        # Verify exact velocity score formula for TAKER vs MAKER vs <$100 explicit-volume penalty
        c_tk = {"execution_mode": "R0_TAKER_BOX", "edge_15x_bps": 180.0, "volume24hr": 5000.0}
        c_mk_fast = {"execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_15x_bps": 160.0, "volume24hr": 25_000.0, "anchor_ask_gap": 0.01}
        c_mk_wide = {"execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_15x_bps": 240.0, "volume24hr": 200.0, "anchor_ask_gap": 0.08}
        c_mk_dead = {"execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_15x_bps": 500.0, "volume24hr": 12.0, "anchor_ask_gap": 0.01}
        self.assertAlmostEqual(compute_r0_velocity_score(c_tk), 1_000_000_000.0 + 180.0, places=4)
        exp_fast = 160.0 * math.log1p(25_000.0) / (1.0 + 12.0 * 0.01)
        self.assertAlmostEqual(compute_r0_velocity_score(c_mk_fast), exp_fast, places=4)
        self.assertGreater(compute_r0_velocity_score(c_tk), compute_r0_velocity_score(c_mk_fast))
        self.assertGreater(compute_r0_velocity_score(c_mk_fast), compute_r0_velocity_score(c_mk_wide))
        self.assertGreater(compute_r0_velocity_score(c_mk_wide), compute_r0_velocity_score(c_mk_dead))

        # 6-strike BTC ladder: 1 dead $0-24h-vol wing (with huge lifetime volumeNum=90000!) + 4 liquid rungs
        def _strike_mkt(mid: str, k: int, yt: str, nt: str, v24: float | None, vnum: float = 50_000.0) -> dict:
            m = {
                "id": mid,
                "_event_id": "ev_btc_lad",
                "conditionId": f"0x{mid.encode('utf-8').hex().zfill(64)[-64:]}",
                "question": f"Will Bitcoin be above ${k:,} on December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": json.dumps([yt, nt]),
                "endDate": end_iso,
                "feesEnabled": False,
                "feeType": "zero_fee",
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                "volumeNum": vnum,
            }
            if v24 is not None:
                m["volume24hr"] = v24
            return m

        mkts = [
            _strike_mkt("s90", 90_000, "y90", "n90", 40_000.0),
            _strike_mkt("s92", 92_000, "y92", "n92", 32_000.0),
            _strike_mkt("s94", 94_000, "y94", "n94", 18_000.0),
            _strike_mkt("s96", 96_000, "y96", "n96", 9_500.0),
            _strike_mkt("s98", 98_000, "y98", "n98", 4_200.0),
            _strike_mkt("s130_dead", 130_000, "y130", "n130", 0.0, vnum=95_000.0),
        ]
        # Maker-only books (ask_lo + ask_hi > 0.992 so Taker does not fire, Maker-Anchor fires!)
        books = {
            "y90": _bk("y90", 0.50, 0.54, ts=now_ts), "n90": _bk("n90", 0.46, 0.50, ts=now_ts),
            "y92": _bk("y92", 0.49, 0.53, ts=now_ts), "n92": _bk("n92", 0.45, 0.47, ts=now_ts),
            "y94": _bk("y94", 0.48, 0.52, ts=now_ts), "n94": _bk("n94", 0.46, 0.48, ts=now_ts),
            "y96": _bk("y96", 0.47, 0.51, ts=now_ts), "n96": _bk("n96", 0.47, 0.49, ts=now_ts),
            "y98": _bk("y98", 0.46, 0.50, ts=now_ts), "n98": _bk("n98", 0.48, 0.50, ts=now_ts),
            # Dead wing has massive raw maker edge (bid 0.38 + hedge ask 0.50 = 0.88 -> 1200 bps, ask 0.55 -> non-taker) but explicit volume24hr=0.0!
            "y130": _bk("y130", 0.45, 0.60, ts=now_ts), "n130": _bk("n130", 0.38, 0.55, ts=now_ts),
        }
        res = scan_r0_price_family_models(
            mkts,
            books,
            now_ts=now_ts,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        r01 = res["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"]
        self.assertEqual(len(r01), 3, "Expected top-3 distinct-anchor liquid rungs emitted")
        anchor_mids = [c["market_id"] for c in r01]
        self.assertEqual(len(set(anchor_mids)), 3, "All 3 emitted rungs MUST have distinct anchors")
        for c in r01:
            self.assertEqual(c["execution_mode"], "R0_MAKER_ANCHOR_BOX")
            self.assertGreaterEqual(c["volume24hr"], 100.0)
            self.assertNotIn("s130_dead", {lg["market_id"] for lg in c["legs"]})

        # Fixture compatibility: when `"volume24hr"` is omitted/None on synthetic markets, maker anchor still emits!
        mkts_synth = [
            _strike_mkt("syn1", 90_000, "y90", "n90", None, vnum=0.0),
            _strike_mkt("syn2", 92_000, "y92", "n92", None, vnum=0.0),
        ]
        mkts_synth[0].pop("volumeNum", None)
        mkts_synth[1].pop("volumeNum", None)
        res_synth = scan_r0_price_family_models(
            mkts_synth,
            books,
            now_ts=now_ts,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(res_synth["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"]), 1)

        # Verify `select_top_k_r0_rungs` deduplicates identical anchor market_ids cleanly
        dup_anchors = [
            {"market_id": "M1", "side": "YES", "execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_bps": 220.0, "edge_15x_bps": 190.0, "volume24hr": 5000.0, "anchor_ask_gap": 0.01},
            {"market_id": "M1", "side": "YES", "execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_bps": 180.0, "edge_15x_bps": 150.0, "volume24hr": 5000.0, "anchor_ask_gap": 0.01},
            {"market_id": "M2", "side": "YES", "execution_mode": "R0_MAKER_ANCHOR_BOX", "edge_bps": 170.0, "edge_15x_bps": 140.0, "volume24hr": 4000.0, "anchor_ask_gap": 0.01},
        ]
        top_dedup = select_top_k_r0_rungs(dup_anchors, max_k=3)
        self.assertEqual([c["market_id"] for c in top_dedup], ["M1", "M2"])

    def test_03_b1_2_high_prob_0985_maker_anchor_ceiling_and_r0_38_adjacent_negrisk_ranges(self) -> None:
        now_ts = 1_797_530_000.0
        # High-probability anchor ($0.972 bid / $0.978 ask, 0.001 tick zone) + cheap tail ($0.010 bid / $0.012 ask)
        bk_hi = _bk("tok_hi", 0.972, 0.978, sz=500.0, ts=now_ts)
        bk_tail = _bk("tok_tl", 0.010, 0.012, sz=1000.0, ts=now_ts)
        cand = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="HIGH_PROB_ANCHOR_TEST",
            cluster_id="CL_HP",
            factor_key="FK_HP",
            event_id="EV_HP",
            legs_spec=[
                {
                    "market_id": "m_hp",
                    "condition_id": "0x" + "1" * 64,
                    "side": "YES",
                    "token_id": "tok_hi",
                    "book": bk_hi,
                    "fees_enabled": False,
                    "fee_type": "zero_fee",
                    "volume24hr": 15_000.0,
                    "end_ts": now_ts + 86400.0,
                    "tte_days": 1.0,
                },
                {
                    "market_id": "m_tl",
                    "condition_id": "0x" + "2" * 64,
                    "side": "NO",
                    "token_id": "tok_tl",
                    "book": bk_tail,
                    "fees_enabled": False,
                    "fee_type": "zero_fee",
                    "volume24hr": 8_000.0,
                    "end_ts": now_ts + 86400.0,
                    "tte_days": 1.0,
                },
            ],
            nav_usd=3000.0,  # $135 clip budget supports >= 85 shares so $0.012 tail leg >= $1.02 CLOB min!
            allow_maker_anchor=True,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertEqual(cand["market_id"], "m_hp")
        self.assertGreater(cand["limit_px"], 0.96)
        self.assertLessEqual(cand["limit_px"], 0.985)
        self.assertGreaterEqual(cand["limit_px"], 0.972 - 1e-9)
        self.assertLessEqual(cand["entry_px"], 0.992)
        self.assertLess(cand["entry_px_15x"], 0.9985)

        # R0_38 adjacent brackets [$94k, $96k] and [$96k, $98k]: allowed ONLY on same mutually-exclusive NegRisk event!
        end_iso = "2026-12-22T17:00:00Z"
        adj_nr_mkts = [
            {
                "id": "R1",
                "_event_id": "ev_nr_btc",
                "conditionId": "0x" + "a" * 64,
                "question": "Will the price of Bitcoin be between $94,000 and $96,000 on December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["R1Y", "R1N"]',
                "endDate": end_iso,
                "negRisk": True,
                "negRiskMarketID": "0x" + "f" * 64,
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 12_000.0,
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
            {
                "id": "R2",
                "_event_id": "ev_nr_btc",
                "conditionId": "0x" + "b" * 64,
                "question": "Will the price of Bitcoin be between $96,000 and $98,000 on December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["R2Y", "R2N"]',
                "endDate": end_iso,
                "negRisk": True,
                "negRiskMarketID": "0x" + "f" * 64,
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 14_000.0,
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
        ]
        bks_r38 = {
            "R1Y": _bk("R1Y", 0.49, 0.51, ts=now_ts),
            "R1N": _bk("R1N", 0.47, 0.49, ts=now_ts),
            "R2Y": _bk("R2Y", 0.49, 0.51, ts=now_ts),
            "R2N": _bk("R2N", 0.47, 0.49, ts=now_ts),
        }
        c38_nr = evaluate_r0_38_crypto_range_disjoint_no_boxes(
            adj_nr_mkts, bks_r38, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
        )
        self.assertEqual(len(c38_nr), 1)
        self.assertTrue(c38_nr[0]["adjacent_negrisk"])

        # Different event_id OR non-NegRisk OR overlapping [$94k, $97k] vs [$96k, $98k] MUST fail closed!
        diff_ev = json.loads(json.dumps(adj_nr_mkts))
        diff_ev[1]["_event_id"] = "ev_other_btc"
        self.assertEqual(
            evaluate_r0_38_crypto_range_disjoint_no_boxes(diff_ev, bks_r38, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens),
            [],
        )
        non_nr = json.loads(json.dumps(adj_nr_mkts))
        non_nr[1]["negRisk"] = False
        self.assertEqual(
            evaluate_r0_38_crypto_range_disjoint_no_boxes(non_nr, bks_r38, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens),
            [],
        )
        overlap_nr = json.loads(json.dumps(adj_nr_mkts))
        overlap_nr[0]["question"] = "Will the price of Bitcoin be between $94,000 and $97,000 on December 22?"
        self.assertEqual(
            evaluate_r0_38_crypto_range_disjoint_no_boxes(overlap_nr, bks_r38, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens),
            [],
        )

    def test_04_b1_3_zero_fee_live_bridge_parity_0991_and_150x_depth_vs_fee_bearing(self) -> None:
        now_ts = 1_800_000_000.0
        tid = "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=())
            books = {
                "t1": _bk("t1", 0.48, 0.50, sz=100.0, ts=now_ts),
                "t2": _bk("t2", 0.49, 0.50, sz=32.0, ts=now_ts),
            }
            base_cand = {
                "track_id": tid,
                "market_id": "m1",
                "condition_id": "0x" + "1" * 64,
                "event_id": "ev1",
                "cluster_id": "R0_MLSPR:ev1",
                "factor_key": "R0_MLSPR:ev1",
                "question": "MKR:YES(m1)+HDG:NO(m2)",
                "side": "YES",
                "token_id": "t1",
                "r0_structure": "MULTI_LEG_BOX",
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "limit_px": 0.489,
                "box_eff_px": 0.989,  # > 0.985, <= 0.991!
                "entry_px": 0.989,
                "edge_bps": 110.0,
                "shares": 20.0,
                "notional_usd": 19.78,
                "volume24hr": 1200.0,
                "spread": 0.02,
                "leg2_ask_depth_shares": 32.0,  # 1.60x shares (>= 1.50x, < 2.25x!)
                "fee_rate": 0.0,
                "legs": [
                    {"market_id": "m1", "token_id": "t1", "side": "YES", "fee_rate": 0.0, "shares": 20.0},
                    {"market_id": "m2", "token_id": "t2", "side": "NO", "fee_rate": 0.0, "shares": 20.0},
                ],
            }
            payload_zf = arena._build_r0_live_bridge_payload(
                base_cand,
                track_id=tid,
                exec_mode="R0_MAKER_ANCHOR_BOX",
                mid="m1",
                cid_s="R0_MLSPR:ev1",
                tok="t1",
                books=books,
                now_ts=now_ts,
            )
            self.assertIsNotNone(payload_zf, "Verified 0%-fee box at 0.989 cost & 1.60x depth MUST bridge live!")

            # Fee-bearing leg MUST reject at 0.989 cost (> 0.985) AND at 1.60x depth (< 2.25x)
            cand_fee_cost = json.loads(json.dumps(base_cand))
            cand_fee_cost["legs"][1]["fee_rate"] = 0.0175
            cand_fee_cost["leg2_ask_depth_shares"] = 60.0  # 3.0x depth ok, but cost 0.989 > 0.985
            self.assertIsNone(
                arena._build_r0_live_bridge_payload(
                    cand_fee_cost, track_id=tid, exec_mode="R0_MAKER_ANCHOR_BOX",
                    mid="m1", cid_s="R0_MLSPR:ev1", tok="t1", books=books, now_ts=now_ts,
                )
            )
            cand_fee_depth = json.loads(json.dumps(base_cand))
            cand_fee_depth["legs"][1]["fee_rate"] = 0.0175
            cand_fee_depth["box_eff_px"] = 0.980  # cost <= 0.985 ok, but depth 1.60x < 2.25x
            self.assertIsNone(
                arena._build_r0_live_bridge_payload(
                    cand_fee_depth, track_id=tid, exec_mode="R0_MAKER_ANCHOR_BOX",
                    mid="m1", cid_s="R0_MLSPR:ev1", tok="t1", books=books, now_ts=now_ts,
                )
            )

            # Even on 0%-fee, > 0.991 cost or < 1.50x depth MUST reject
            cand_zf_hi = dict(base_cand, box_eff_px=0.992)
            self.assertIsNone(
                arena._build_r0_live_bridge_payload(
                    cand_zf_hi, track_id=tid, exec_mode="R0_MAKER_ANCHOR_BOX",
                    mid="m1", cid_s="R0_MLSPR:ev1", tok="t1", books=books, now_ts=now_ts,
                )
            )
            cand_zf_thin = dict(base_cand, leg2_ask_depth_shares=28.0)  # 1.40x < 1.50x
            self.assertIsNone(
                arena._build_r0_live_bridge_payload(
                    cand_zf_thin, track_id=tid, exec_mode="R0_MAKER_ANCHOR_BOX",
                    mid="m1", cid_s="R0_MLSPR:ev1", tok="t1", books=books, now_ts=now_ts,
                )
            )

    def test_05_r0_39_negrisk_favorite_pair_maker_convert_payoff_and_adversarial_guards(self) -> None:
        now_ts = 1_797_530_000.0
        end_iso = "2026-12-30T23:59:59Z"
        nrm_id = "0x" + "9" * 64
        ev_nr = {
            "id": "ev_mayor_2026",
            "title": "Who will win the Special Mayoral Election?",
            "negRisk": True,
            "negRiskAugmented": True,  # Safe even on augmented NegRisk with an "Other" placeholder!
            "negRiskMarketID": nrm_id,
            "markets": [
                {
                    "id": "M_FAV_A",
                    "conditionId": "0x" + "1" * 64,
                    "question": "Will Alice win?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["AY", "AN"]',
                    "endDate": end_iso,
                    "negRisk": True,
                    "negRiskMarketID": nrm_id,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "volume24hr": 45_000.0,
                },
                {
                    "id": "M_FAV_B",
                    "conditionId": "0x" + "2" * 64,
                    "question": "Will Bob win?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["BY", "BN"]',
                    "endDate": end_iso,
                    "negRisk": True,
                    "negRiskMarketID": nrm_id,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "volume24hr": 38_000.0,
                },
                {
                    "id": "M_LONG_C",
                    "conditionId": "0x" + "3" * 64,
                    "question": "Will Carol win?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["CY", "CN"]',
                    "endDate": end_iso,
                    "negRisk": True,
                    "negRiskMarketID": nrm_id,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "volume24hr": 9_000.0,
                },
                {
                    "id": "M_OTHER",
                    "conditionId": "0x" + "4" * 64,
                    "question": "Will someone else win?",
                    "groupItemTitle": "Other",
                    "negRiskOther": True,
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["OY", "ON"]',
                    "endDate": end_iso,
                    "negRisk": True,
                    "negRiskMarketID": nrm_id,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "volume24hr": 50_000.0,
                },
            ],
        }
        # Favorites Alice (~52%) & Bob (~44%) have NO books: AN 0.46/0.50 (maker anchor) + BN 0.49/0.51 -> maker box ~0.990!
        books = {
            "AY": _bk("AY", 0.50, 0.54, ts=now_ts), "AN": _bk("AN", 0.46, 0.50, ts=now_ts),
            "BY": _bk("BY", 0.49, 0.51, ts=now_ts), "BN": _bk("BN", 0.48, 0.50, ts=now_ts),
            "CY": _bk("CY", 0.04, 0.06, ts=now_ts), "CN": _bk("CN", 0.94, 0.96, ts=now_ts),
            "OY": _bk("OY", 0.49, 0.51, ts=now_ts), "ON": _bk("ON", 0.45, 0.47, ts=now_ts),
        }
        cands = evaluate_r0_39_negrisk_favorite_pair_maker_convert(
            [ev_nr], books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
        )
        self.assertGreaterEqual(len(cands), 1)
        c0 = cands[0]
        self.assertEqual(c0["track_id"], R0_39_TID)
        self.assertTrue(c0["negrisk_instant_convert_eligible"])
        self.assertEqual(c0["convert_m_legs"], 2)
        self.assertEqual(c0["negrisk_clean_outcome_count"], 3, "Placeholder M_OTHER must be excluded from clean legs")
        paired_mids = {lg["market_id"] for lg in c0["legs"]}
        self.assertEqual(paired_mids, {"M_FAV_A", "M_FAV_B"})
        self.assertEqual([lg["side"] for lg in c0["legs"]], ["NO", "NO"])

        # State-space proof across all valid NegRisk resolution vectors (Alice, Bob, Carol, Other, All-NO)
        for y_a, y_b in ((1, 0), (0, 1), (0, 0)):
            payoff = (1.0 - y_a) + (1.0 - y_b)
            self.assertGreaterEqual(payoff, 1.0)

        # N == 2 NegRisk binary MUST be rejected by R0_39 (requires N >= 3 clean outcomes for convert residual!)
        ev_n2 = dict(ev_nr, markets=ev_nr["markets"][:2])
        self.assertEqual(
            evaluate_r0_39_negrisk_favorite_pair_maker_convert([ev_n2], books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens),
            [],
        )

    def test_06_r0_40_cross_market_implication_sports_hierarchy_barriers_deadlines_and_guards(self) -> None:
        now_ts = 1_797_530_000.0  # 2026-12-17
        mkts = [
            # 1. Sports advancement: Chiefs win Super Bowl (2027-02-14) => Chiefs make NFL Playoffs (2027-01-12)
            {
                "id": "M_SB_KC",
                "_event_id": "ev_sb_2027",
                "_event_title": "Super Bowl Champion 2027",
                "conditionId": "0x" + "a1" * 32,
                "question": "Will the Kansas City Chiefs win Super Bowl LXI?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["KCSB_Y", "KCSB_N"]',
                "endDate": "2027-02-15T04:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 80_000.0,
            },
            {
                "id": "M_PO_KC",
                "_event_id": "ev_nfl_po",
                "_event_title": "NFL Playoffs 2026-27",
                "conditionId": "0x" + "a2" * 32,
                "question": "Will the Kansas City Chiefs make the NFL playoffs?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["KCPO_Y", "KCPO_N"]',
                "endDate": "2027-01-12T04:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 55_000.0,
            },
            # Adversarial cross-competition trap: Arsenal wins Champions League MUST NOT imply Arsenal EPL Top 4!
            {
                "id": "M_UCL_ARS",
                "_event_id": "ev_ucl",
                "_event_title": "UEFA Champions League Winner",
                "conditionId": "0x" + "b1" * 32,
                "question": "Will Arsenal FC win the UEFA Champions League?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["AUCL_Y", "AUCL_N"]',
                "endDate": "2027-05-31T23:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 60_000.0,
            },
            {
                "id": "M_EPL_TOP4_ARS",
                "_event_id": "ev_epl_t4",
                "_event_title": "Premier League Top 4 Finish",
                "conditionId": "0x" + "b2" * 32,
                "question": "Will Arsenal finish in the top 4 of the Premier League?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["AT4_Y", "AT4_N"]',
                "endDate": "2027-05-25T23:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 45_000.0,
            },
            # Valid domestic league table implication: Liverpool wins Premier League => Liverpool Top 4 Premier League
            {
                "id": "M_EPL_WIN_LIV",
                "_event_id": "ev_epl_w",
                "_event_title": "Premier League Winner",
                "conditionId": "0x" + "b3" * 32,
                "question": "Will Liverpool FC win the Premier League?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["LW_Y", "LW_N"]',
                "endDate": "2027-05-25T23:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 75_000.0,
            },
            {
                "id": "M_EPL_TOP4_LIV",
                "_event_id": "ev_epl_t4",
                "_event_title": "Premier League Top 4 Finish",
                "conditionId": "0x" + "b4" * 32,
                "question": "Will Liverpool finish in the top 4 of the Premier League?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["LT4_Y", "LT4_N"]',
                "endDate": "2027-05-25T23:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 50_000.0,
            },
            # 2. Cross-horizon & cross-strike touch barrier: Weekly BTC reach $105k [Dec 15..22] => Monthly BTC reach $100k [Dec 1..31]
            {
                "id": "M_BTC_WK_105",
                "_event_id": "ev_btc_wk",
                "conditionId": "0x" + "c1" * 32,
                "question": "Will Bitcoin reach $105,000 by December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["BW_Y", "BW_N"]',
                "startDate": "2026-12-15T00:00:00Z",
                "endDate": "2026-12-22T23:59:59Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 30_000.0,
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
            {
                "id": "M_BTC_MO_100",
                "_event_id": "ev_btc_mo",
                "conditionId": "0x" + "c2" * 32,
                "question": "Will Bitcoin reach $100,000 in December?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["BM_Y", "BM_N"]',
                "startDate": "2026-12-01T00:00:00Z",
                "endDate": "2026-12-31T23:59:59Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "volume24hr": 90_000.0,
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
        ]
        books = {
            "KCSB_Y": _bk("KCSB_Y", 0.50, 0.52, ts=now_ts), "KCSB_N": _bk("KCSB_N", 0.46, 0.48, ts=now_ts),
            "KCPO_Y": _bk("KCPO_Y", 0.48, 0.50, ts=now_ts), "KCPO_N": _bk("KCPO_N", 0.48, 0.50, ts=now_ts),
            "AUCL_Y": _bk("AUCL_Y", 0.50, 0.52, ts=now_ts), "AUCL_N": _bk("AUCL_N", 0.46, 0.48, ts=now_ts),
            "AT4_Y": _bk("AT4_Y", 0.48, 0.50, ts=now_ts), "AT4_N": _bk("AT4_N", 0.48, 0.50, ts=now_ts),
            "LW_Y": _bk("LW_Y", 0.50, 0.52, ts=now_ts), "LW_N": _bk("LW_N", 0.46, 0.48, ts=now_ts),
            "LT4_Y": _bk("LT4_Y", 0.48, 0.50, ts=now_ts), "LT4_N": _bk("LT4_N", 0.48, 0.50, ts=now_ts),
            "BW_Y": _bk("BW_Y", 0.50, 0.52, ts=now_ts), "BW_N": _bk("BW_N", 0.45, 0.49, ts=now_ts),
            "BM_Y": _bk("BM_Y", 0.48, 0.50, ts=now_ts), "BM_N": _bk("BM_N", 0.48, 0.50, ts=now_ts),
        }
        cands = evaluate_r0_40_cross_market_implication_maker_boxes(
            mkts, books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
        )
        by_pair = {tuple((lg["market_id"], lg["side"]) for lg in c["legs"]): c for c in cands}
        self.assertIn((("M_SB_KC", "NO"), ("M_PO_KC", "YES")), by_pair)
        self.assertIn((("M_EPL_WIN_LIV", "NO"), ("M_EPL_TOP4_LIV", "YES")), by_pair)
        self.assertIn((("M_BTC_WK_105", "NO"), ("M_BTC_MO_100", "YES")), by_pair)
        # Verify Arsenal UCL vs EPL Top 4 cross-competition trap was strictly rejected!
        for pair_k in by_pair:
            pair_mids = {m_id for m_id, _s in pair_k}
            self.assertFalse({"M_UCL_ARS", "M_EPL_TOP4_ARS"}.issubset(pair_mids))
        # State-space payoff proof for A => B: (A, B) in {(1, 1), (0, 1), (0, 0)}
        for a_yes, b_yes in ((1, 1), (0, 1), (0, 0)):
            self.assertGreaterEqual((1.0 - a_yes) + b_yes, 1.0)

    def test_07_arena_45s_zero_http_fast_refresh_for_r0_39_r0_40_and_zero_trust_lf(self) -> None:
        now_ts = 1_797_530_000.0
        nrm_id = "0x" + "7" * 64
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._deribit_cache = (now_ts, {"BTC": {"spot": 95_000.0, "atm_iv": 0.55, "options": []}})
            nr_ev = {
                "id": "ev_nr_fast",
                "title": "Next Central Bank Governor?",
                "negRisk": True,
                "negRiskAugmented": True,
                "negRiskMarketID": nrm_id,
                "markets": [
                    {
                        "id": "NF1", "conditionId": "0x" + "11" * 32, "question": "Will Candidate One be appointed?",
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["N1Y", "N1N"]', "endDate": "2026-12-30T00:00:00Z",
                        "negRisk": True, "negRiskMarketID": nrm_id, "feesEnabled": False, "feeType": "zero_fee", "volume24hr": 20_000.0,
                    },
                    {
                        "id": "NF2", "conditionId": "0x" + "22" * 32, "question": "Will Candidate Two be appointed?",
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["N2Y", "N2N"]', "endDate": "2026-12-30T00:00:00Z",
                        "negRisk": True, "negRiskMarketID": nrm_id, "feesEnabled": False, "feeType": "zero_fee", "volume24hr": 18_000.0,
                    },
                    {
                        "id": "NF3", "conditionId": "0x" + "33" * 32, "question": "Will Candidate Three be appointed?",
                        "outcomes": '["Yes", "No"]', "clobTokenIds": '["N3Y", "N3N"]', "endDate": "2026-12-30T00:00:00Z",
                        "negRisk": True, "negRiskMarketID": nrm_id, "feesEnabled": False, "feeType": "zero_fee", "volume24hr": 5_000.0,
                    },
                ],
            }
            cbar_mkts = [
                {
                    "id": "BWK", "_event_id": "ev_bwk", "conditionId": "0x" + "44" * 32,
                    "question": "Will Bitcoin reach $108,000 by December 22?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["BWKY", "BWKN"]',
                    "startDate": "2026-12-15T00:00:00Z", "endDate": "2026-12-22T23:59:59Z",
                    "feesEnabled": False, "feeType": "zero_fee", "volume24hr": 25_000.0,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                },
                {
                    "id": "BMO", "_event_id": "ev_bmo", "conditionId": "0x" + "55" * 32,
                    "question": "Will Bitcoin reach $102,000 in December?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["BMOY", "BMON"]',
                    "startDate": "2026-12-01T00:00:00Z", "endDate": "2026-12-31T23:59:59Z",
                    "feesEnabled": False, "feeType": "zero_fee", "volume24hr": 65_000.0,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                },
            ]
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": [],
                "live_tokens": ["N1Y", "N1N", "N2Y", "N2N", "N3Y", "N3N", "BWKY", "BWKN", "BMOY", "BMON"],
                "t5j_events": [nr_ev],
                "crypto_barrier_markets": cbar_mkts,
            }
            books_ov = {
                "N1Y": _bk("N1Y", 0.50, 0.54, ts=now_ts), "N1N": _bk("N1N", 0.46, 0.50, ts=now_ts),
                "N2Y": _bk("N2Y", 0.48, 0.50, ts=now_ts), "N2N": _bk("N2N", 0.48, 0.50, ts=now_ts),
                "N3Y": _bk("N3Y", 0.04, 0.06, ts=now_ts), "N3N": _bk("N3N", 0.94, 0.96, ts=now_ts),
                "BWKY": _bk("BWKY", 0.50, 0.54, ts=now_ts), "BWKN": _bk("BWKN", 0.46, 0.50, ts=now_ts),
                "BMOY": _bk("BMOY", 0.48, 0.50, ts=now_ts), "BMON": _bk("BMON", 0.48, 0.50, ts=now_ts),
            }
            with (
                mock.patch("time.time", return_value=now_ts),
                mock.patch.object(bsa, "_http_json", side_effect=AssertionError("Zero HTTP allowed in fast refresh")),
            ):
                res = arena.run_live_fast_refresh(books_override=books_ov)
            self.assertTrue(res["fast_refresh"])
            tr_39 = arena.state["tracks"][R0_39_TID]
            tr_40 = arena.state["tracks"][R0_40_TID]
            self.assertEqual(len(tr_39["resting_quotes"]), 1)
            self.assertEqual(len(tr_40["resting_quotes"]), 1)

        # Verify Zero-Trust PermissionGate & pure LF (\n, 0 CRLF) across all Phase 1A files
        touched_rels = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "scripts/evaluate_barbell_graduation.py",
            "tests/test_pcl137_r0_models_velocity_and_new_paths.py",
        ]
        gate = PermissionGate(load_autonomy_config())
        self.assertEqual(gate.inspect_candidate_diff(touched_rels, ""), (True, []))
        for rel in touched_rels:
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
