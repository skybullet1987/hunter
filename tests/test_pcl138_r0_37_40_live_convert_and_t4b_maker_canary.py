#!/usr/bin/env python3
"""
PCL-138 Regression & Adversarial Verification Suite:
  1. `R0_37..R0_40` live promotion (`4%..8%` NAV) + `T4B_STRIKE_LADDER_CONVEXITY_RV` `3%` NAV
     `0%`-fee `POST_ONLY_MAKER` canary (`barbell_t4b_maker_only_live == True`, post-reset
     watermark `1796958000.0`), keeping `T13A` shadow-only and all 6 bleeders quarantined.
  2. Fail-closed `extract_verified_negrisk_question_index` (`questionID[:62] == negRiskMarketID[:62]`
     31-byte prefix proof; rejects UI `groupItemThreshold` and mismatched prefixes).
  3. End-to-end `<5s` post-fill `NegRiskAdapter.convertPositions(m=2)` instant cash recycler on
     `R0_39` across BOTH `R0_MAKER_ANCHOR_BOX` and `R0_TAKER_BOX`, plus fail-safe fallback to
     riskless 2-`NO` hold-to-maturity when Relayer defers or `neg_risk_fee_bips` erodes instant cash.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.auto_graduate_shadow_winners as agsw  # noqa: E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _evaluate_track_fast_fail_auto_pause,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    PROMOTED_LIQUID_R0_TRACK_SET,
    evaluate_r0_39_negrisk_favorite_pair_maker_convert,
    extract_verified_negrisk_question_index,
)

TEST_REL = "tests/test_pcl138_r0_37_40_live_convert_and_t4b_maker_canary.py"
NRM_64 = "a1b2c3d4e5f60718293a4b5c6d7e8f90112233445566778899aabbccddeeff00"


def _bk(tok: str, bid: float, ask: float, sz: float = 200.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _raw_book(tok: str, bid: float, ask: float, sz: float = 200.0, ts: float = 1_800_000_000.0) -> Dict[str, Any]:
    return {
        "asset_id": tok,
        "bids": [{"price": f"{bid:.4f}", "size": f"{sz:.2f}"}],
        "asks": [{"price": f"{ask:.4f}", "size": f"{sz:.2f}"}],
        "_ws_ts": ts,
    }


class _MockConvertExecutor:
    def __init__(self, books: Dict[str, Dict[str, Any]], *, convert_ok: bool = True) -> None:
        self.dry_run = True
        self.auth_mode = "DRY_RUN"
        self.books = books
        self.convert_ok = convert_ok
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.maker_calls: List[Dict[str, Any]] = []
        self.snipe_calls: List[Dict[str, Any]] = []
        self.convert_calls: List[Dict[str, Any]] = []

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return dict(self.books.get(token_id) or {})

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        oid = f"0xmk_{len(self.maker_calls) + 1}"
        px = float(kwargs["price"])
        notional = float(kwargs.get("notional_usd") or (float(kwargs.get("size", 10.0)) * px))
        sh = round(notional / max(1e-6, px), 4)
        rec = {"oid": oid, "status": "LIVE", "price": px, "shares": sh, "size_matched": 0.0, **kwargs}
        self.orders[oid] = rec
        self.maker_calls.append(rec)
        return {"orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def get_order_status(self, oid: str) -> Dict[str, Any]:
        rec = self.orders.get(oid) or {}
        return {
            "status": rec.get("status", "LIVE"),
            "size_matched": rec.get("size_matched", 0.0),
            "price": rec.get("price", 0.0),
            "original_size": rec.get("shares", 0.0),
        }

    def execute_snipe_order(self, **kwargs: Any) -> Any:
        px = float(kwargs["target_price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / max(1e-6, px), 4)
        oid = f"0xfok_{len(self.snipe_calls) + 1}"
        self.snipe_calls.append({"oid": oid, "shares": sh, "price": px, "notional_usd": notional, **kwargs})
        return SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            avg_price=px,
            notional_usd=notional,
            fee_usd=0.0,
        )

    def cancel_order(self, oid: str) -> bool:
        if oid in self.orders:
            self.orders[oid]["status"] = "CANCELED"
        return True

    def attempt_negrisk_convert_positions(
        self,
        market_id: str,
        question_indices: List[int],
        shares: float,
        *,
        prefer_v2_pusd_adapter: bool = True,
    ) -> Dict[str, Any]:
        self.convert_calls.append({
            "market_id": market_id,
            "question_indices": list(question_indices),
            "shares": float(shares),
            "prefer_v2_pusd_adapter": prefer_v2_pusd_adapter,
        })
        if not self.convert_ok:
            return {"success": False, "tx_hash": None, "error": "RELAYER_DEFERRED"}
        return {
            "success": True,
            "tx_hash": "0xconv_pcl138_ok",
            "adapter_used": "0xadA2000000000000000000000000000000000000",
        }


class _MockHarvester:
    def __init__(self, executor: Any, *, nav_usd: float, rb_cfg: Dict[str, Any]) -> None:
        self.executor = executor
        self.dry_run = True
        self.live_bankroll = float(nav_usd)
        self._last_known_collateral = float(nav_usd)
        self.total_account_equity = float(nav_usd)
        self.reconciled_nav_usd = float(nav_usd)
        self.risk_halt = False
        self.active_positions: Dict[str, Any] = {}
        self.pending_entry_intents: Dict[str, Any] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self._riskless_boxes_cfg: Dict[str, Any] = dict(rb_cfg)
        self.holistic_config = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": rb_cfg})


class TestPCL138R0LiveConvertAndT4BMakerCanary(unittest.TestCase):
    def test_01_config_permission_gate_and_quarantine_invariants(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope failed: {vio_env}")
        self.assertEqual(vio_env, [])

        rb = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"]
        grad = set(rb["barbell_graduated_tracks"])
        w1 = set(rb["graduated_wave1_allowed_barbell_tracks"])
        self.assertEqual(grad, w1)

        expected_v11 = {
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        }
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertEqual(grad, expected_v11)
        self.assertEqual(w1, expected_v11)

        expected_r0_nav_pcts = {
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX": (0.15, 0.08),
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX": (0.25, 0.10),
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": (0.35, 0.12),
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX": (0.15, 0.08),
        }
        for r0_tid, (exp_cap, exp_floor) in expected_r0_nav_pcts.items():
            self.assertIn(r0_tid, PROMOTED_LIQUID_R0_TRACK_SET)
            self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"][r0_tid], exp_cap, places=4)
            self.assertAlmostEqual(rb["graduated_kelly_min_nav_pct_overrides"][r0_tid], exp_floor, places=4)

        # PCL-153: T4B (-2,292 bps CLV) & T8D (-632 bps CLV) permanently quarantined alongside the 6 bleeders
        self.assertIs(rb["barbell_t4b_maker_only_live"], True)
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["barbell_track_nav_pct_overrides"])
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertNotIn("T4B_STRIKE_LADDER_CONVEXITY_RV", ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", agsw.QUARANTINED_DEFERRED_BARBELL_TRACKS)
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["wave2_deferred_barbell_tracks"])
        self.assertAlmostEqual(rb["live_sleeve_reset_entry_ts"]["T4B_STRIKE_LADDER_CONVEXITY_RV"], 1796958000.0, places=1)
        self.assertAlmostEqual(rb["live_sleeve_reset_entry_ts"]["BARBELL_T4B_CONVEXITY_RV"], 1796958000.0, places=1)

        # T13A stays shadow-only; all 6 bleeders stay strictly quarantined
        self.assertNotIn("T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR", grad)
        for bad in (
            "T2E_EQUITY_COMMODITY_IV_NO",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T2B_SPORTS_SHARP_ANCHOR",
        ):
            self.assertIn(bad, rb["wave2_deferred_barbell_tracks"])
            self.assertIn(bad, agsw.QUARANTINED_DEFERRED_BARBELL_TRACKS)
            self.assertNotIn(bad, grad)

    def test_02_verified_negrisk_question_index_fail_closed_prefix_check(self) -> None:
        nrm = f"0x{NRM_64}"
        qid_0 = f"0x{NRM_64[:62]}00"
        qid_5 = f"0x{NRM_64[:62]}05"
        qid_wrong_prefix = "0x" + ("ff" * 31) + "05"

        self.assertEqual(extract_verified_negrisk_question_index({"questionID": qid_0, "groupItemThreshold": "99"}, nrm), 0)
        self.assertEqual(extract_verified_negrisk_question_index({"questionID": qid_5}, nrm), 5)
        # Wrong 31-byte prefix MUST fail closed even if explicit groupItemThreshold is present!
        self.assertIsNone(extract_verified_negrisk_question_index({"questionID": qid_wrong_prefix, "groupItemThreshold": "5"}, nrm))
        # UI groupItemThreshold alone without questionID/questionIndex MUST fail closed!
        self.assertIsNone(extract_verified_negrisk_question_index({"groupItemThreshold": "2"}, nrm))
        # Bool, malformed non-empty questionID, or invalid market ID MUST fail closed (never fall through to questionIndex)!
        self.assertIsNone(extract_verified_negrisk_question_index({"questionID": "0xnot64hex", "questionIndex": 2}, nrm))
        self.assertIsNone(extract_verified_negrisk_question_index({"questionIndex": True}, nrm))
        self.assertIsNone(extract_verified_negrisk_question_index({"questionIndex": 2}, "0x1234"))
        self.assertEqual(extract_verified_negrisk_question_index({"questionIndex": 3}, nrm), 3)

        now_ts = 1_800_000_000.0
        end_iso = "2027-01-20T00:00:00Z"
        ev = {
            "id": "EV_NR39",
            "title": "Next Central Bank Governor?",
            "negRisk": True,
            "negRiskAugmented": True,
            "negRiskMarketID": nrm,
            "negRiskFeeBips": 0,
            "markets": [
                {
                    "id": "m_nr_0", "conditionId": "c_nr_0", "question": "Will Alice be appointed?",
                    "negRisk": True, "negRiskMarketID": nrm, "questionID": qid_0,
                    "outcomes": '["Yes","No"]', "clobTokenIds": '["y0","n0"]',
                    "endDate": end_iso, "volume24hr": 5000.0, "feesEnabled": False, "feeType": "zero_fee",
                },
                {
                    "id": "m_nr_5", "conditionId": "c_nr_5", "question": "Will Bob be appointed?",
                    "negRisk": True, "negRiskMarketID": nrm, "questionID": qid_5,
                    "outcomes": '["Yes","No"]', "clobTokenIds": '["y5","n5"]',
                    "endDate": end_iso, "volume24hr": 4200.0, "feesEnabled": False, "feeType": "zero_fee",
                },
                {
                    "id": "m_nr_2", "conditionId": "c_nr_2", "question": "Will Carol be appointed?",
                    "negRisk": True, "negRiskMarketID": nrm, "questionID": f"0x{NRM_64[:62]}02",
                    "outcomes": '["Yes","No"]', "clobTokenIds": '["y2","n2"]',
                    "endDate": end_iso, "volume24hr": 1500.0, "feesEnabled": False, "feeType": "zero_fee",
                },
            ],
        }
        books = {
            "y0": _bk("y0", 0.51, 0.53, ts=now_ts), "n0": _bk("n0", 0.46, 0.49, ts=now_ts),
            "y5": _bk("y5", 0.47, 0.49, ts=now_ts), "n5": _bk("n5", 0.49, 0.51, ts=now_ts),
            "y2": _bk("y2", 0.05, 0.07, ts=now_ts), "n2": _bk("n2", 0.93, 0.95, ts=now_ts),
        }
        cands = evaluate_r0_39_negrisk_favorite_pair_maker_convert([ev], books, now_ts=now_ts, nav_usd=150.0)
        self.assertGreaterEqual(len(cands), 1)
        c0 = cands[0]
        self.assertTrue(c0["negrisk_instant_convert_eligible"])
        self.assertEqual(set(c0["question_indices"]), {0, 5})
        self.assertEqual(c0["neg_risk_market_id"], nrm)

        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), nav_usd=150.0, paused_tracks=())
            self.assertTrue(arena._route_r0_candidate(c0, books=books, now_ts=now_ts))
            sig_rows = [json.loads(ln) for ln in (Path(tmp) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(sig_rows), 1)
            self.assertEqual(set(sig_rows[0]["question_indices"]), {0, 5})
            self.assertEqual(sig_rows[0]["neg_risk_market_id"], nrm)

    def test_03_r0_39_maker_anchor_fill_executes_instant_convert_and_recycles_cash(self) -> None:
        now_ts = 1_800_000_000.0
        nrm = f"0x{NRM_64}"
        sig = {
            "source": "BARBELL",
            "signal_id": "BB_R0_39_MK_1",
            "emitted_ts": now_ts,
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "market_id": "m_nr_0",
            "condition_id": "c_nr_0",
            "event_id": "EV_NR39",
            "cluster_id": "R0_NR39:EV_NR39",
            "factor_key": "R0_NR39:EV_NR39",
            "question": "Will Alice be appointed?",
            "side": "NO",
            "token_id": "n0",
            "neg_risk": True,
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "r0_structure": "MULTI_LEG_BOX",
            "limit_px": 0.47,
            "box_eff_px": 0.97,
            "max_box_cost_net": 0.991,
            "p_side_model": 1.0,
            "edge_bps": 300.0,
            "tte_days": 10.0,
            "end_ts": now_ts + 10.0 * 86400.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "shares": 10.0,
            "volume24hr": 5000.0,
            "spread": 0.02,
            "suggested_notional_usd": 10.0,
            "negrisk_instant_convert_eligible": True,
            "neg_risk_market_id": nrm,
            "question_indices": [0, 5],
            "neg_risk_fee_bips": 0,
            "negrisk_clean_outcome_count": 4,
            "legs": [
                {"market_id": "m_nr_0", "condition_id": "c_nr_0", "event_id": "EV_NR39", "question": "Alice?", "side": "NO", "token_id": "n0", "neg_risk": True, "neg_risk_market_id": nrm, "question_index": 0, "limit_px": 0.47, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 10.0 * 86400.0},
                {"market_id": "m_nr_5", "condition_id": "c_nr_5", "event_id": "EV_NR39", "question": "Bob?", "side": "NO", "token_id": "n5", "neg_risk": True, "neg_risk_market_id": nrm, "question_index": 5, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 10.0 * 86400.0},
            ],
            "hedge_leg": {"market_id": "m_nr_5", "condition_id": "c_nr_5", "event_id": "EV_NR39", "question": "Bob?", "side": "NO", "token_id": "n5", "neg_risk": True, "neg_risk_market_id": nrm, "question_index": 5, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 10.0 * 86400.0},
        }
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
        }
        ex = _MockConvertExecutor({
            "n0": _raw_book("n0", 0.47, 0.49, sz=100.0, ts=now_ts),
            "n5": _raw_book("n5", 0.48, 0.50, sz=20.0, ts=now_ts),  # 20sh >= 1.50x (would have failed old 2.25x!)
        })
        harv = _MockHarvester(ex, nav_usd=135.0, rb_cfg=v8_cfg)

        res1 = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_ts, signals_override=[sig],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_MAKER_ANCHOR_POSTED", [a["action"] for a in res1["actions"]])
        oid = ex.maker_calls[0]["oid"]
        ex.orders[oid]["status"] = "MATCHED"
        ex.orders[oid]["size_matched"] = ex.orders[oid]["shares"]

        res2 = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_ts + 2.0, signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        acts2 = [a["action"] for a in res2["actions"]]
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", acts2)
        self.assertEqual(res2["open_positions"], 0, "Instant convert must free 100% of box slots!")
        self.assertEqual(len(ex.convert_calls), 1)
        self.assertEqual(ex.convert_calls[0]["question_indices"], [0, 5])
        self.assertGreater(harv._last_known_collateral, 135.0)
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertEqual(harv.closed_positions[0]["close_reason"], "GRAD_TOURN:NEGRISK_INSTANT_CONVERT_M2")
        self.assertEqual(harv.closed_positions[0]["convert_tx_hash"], "0xconv_pcl138_ok")
        self.assertEqual(harv.closed_positions[0]["freeroll_yes_outcomes"], 2)
        self.assertGreater(harv.closed_positions[0]["net_pnl_usd"], 0.20)

    def test_04_r0_39_taker_box_and_convert_fallback_on_relayer_defer(self) -> None:
        now_ts = 1_800_000_000.0
        nrm = f"0x{NRM_64}"
        sig_tk = {
            "source": "BARBELL",
            "signal_id": "BB_R0_39_TK_1",
            "emitted_ts": now_ts,
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "market_id": "m_nr_0",
            "condition_id": "c_nr_0",
            "event_id": "EV_NR39",
            "cluster_id": "R0_NR39:EV_NR39",
            "factor_key": "R0_NR39:EV_NR39",
            "question": "Will Alice be appointed?",
            "side": "NO",
            "token_id": "n0",
            "neg_risk": True,
            "execution_mode": "R0_TAKER_BOX",
            "r0_execution_mode": "R0_TAKER_BOX",
            "r0_structure": "MULTI_LEG_BOX",
            "box_eff_px": 0.98,
            "p_side_model": 1.0,
            "edge_bps": 200.0,
            "tte_days": 5.0,
            "end_ts": now_ts + 5.0 * 86400.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "shares": 10.0,
            "volume24hr": 5000.0,
            "spread": 0.02,
            "suggested_notional_usd": 10.0,
            "negrisk_instant_convert_eligible": True,
            "neg_risk_market_id": nrm,
            "question_indices": [0, 5],
            "neg_risk_fee_bips": 0,
            "negrisk_clean_outcome_count": 3,
            "legs": [
                {"market_id": "m_nr_0", "condition_id": "c_nr_0", "event_id": "EV_NR39", "question": "Alice?", "side": "NO", "token_id": "n0", "neg_risk": True, "neg_risk_market_id": nrm, "question_index": 0, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 5.0 * 86400.0},
                {"market_id": "m_nr_5", "condition_id": "c_nr_5", "event_id": "EV_NR39", "question": "Bob?", "side": "NO", "token_id": "n5", "neg_risk": True, "neg_risk_market_id": nrm, "question_index": 5, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 5.0 * 86400.0},
            ],
        }
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "graduated_ignore_shadow_suggested_notional_cap": False,
            "barbell_track_nav_pct_overrides": {"R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": 0.08},
        }
        bks = {
            "n0": _raw_book("n0", 0.47, 0.49, sz=100.0, ts=now_ts),
            "n5": _raw_book("n5", 0.47, 0.49, sz=100.0, ts=now_ts),
        }
        # 1. Taker box with working Relayer -> instant convert, 0 open positions
        ex_ok = _MockConvertExecutor(bks, convert_ok=True)
        harv_ok = _MockHarvester(ex_ok, nav_usd=135.0, rb_cfg=v8_cfg)
        res_ok = step_v14_graduated_tournament_orchestrator(
            harv_ok, now_ts=now_ts, signals_override=[sig_tk],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", [a["action"] for a in res_ok["actions"]])
        self.assertEqual(res_ok["open_positions"], 0)
        self.assertGreater(harv_ok._last_known_collateral, 135.0)

        # 2. Relayer deferred -> fails safe to holding both riskless NO legs to maturity ($0 loss)
        ex_def = _MockConvertExecutor(bks, convert_ok=False)
        harv_def = _MockHarvester(ex_def, nav_usd=135.0, rb_cfg=v8_cfg)
        res_def = step_v14_graduated_tournament_orchestrator(
            harv_def, now_ts=now_ts, signals_override=[sig_tk],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_TAKER_BOX_OPENED", [a["action"] for a in res_def["actions"]])
        self.assertEqual(res_def["open_positions"], 2)

        # 3. High neg_risk_fee_bips (e.g. 500 bps = 5% > 2% box edge) -> skips convert and holds riskless NO legs for $1.00 par redemption!
        sig_high_fee = dict(sig_tk, signal_id="BB_R0_39_TK_FEE", neg_risk_fee_bips=500)
        ex_fee = _MockConvertExecutor(bks, convert_ok=True)
        harv_fee = _MockHarvester(ex_fee, nav_usd=135.0, rb_cfg=v8_cfg)
        res_fee = step_v14_graduated_tournament_orchestrator(
            harv_fee, now_ts=now_ts, signals_override=[sig_high_fee],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_TAKER_BOX_OPENED", [a["action"] for a in res_fee["actions"]])
        self.assertEqual(len(ex_fee.convert_calls), 0)

        # 4. [BLOCK-1] Live authenticated settled-RPC vs lagging-RPC collateral sync (zero double-count, zero false mismatch)
        ex_live_settled = _MockConvertExecutor(bks, convert_ok=True)
        ex_live_settled.dry_run = False
        ex_live_settled.is_authenticated = True
        # Settled RPC returns exact B_0 + net_pnl (135.00 + (10.00 - 9.80) = 135.20); even if pnl > 0.50, must NOT double-count!
        bks_wide = {
            "n0": _raw_book("n0", 0.44, 0.45, sz=100.0, ts=now_ts),
            "n5": _raw_book("n5", 0.44, 0.45, sz=100.0, ts=now_ts),
        }
        # At $0.45 + $0.45 = $0.90 and $10.00 clip: q_r0 = 11.11 sh, tot_cost = $9.999, conv_cash = $11.11 -> net_pnl = +$1.111 (> $0.50!)
        ex_live_settled.books = bks_wide
        ex_live_settled.get_collateral_balance = lambda: 136.111
        harv_ls = _MockHarvester(ex_live_settled, nav_usd=135.0, rb_cfg=v8_cfg)
        harv_ls.dry_run = False
        res_ls = step_v14_graduated_tournament_orchestrator(
            harv_ls, now_ts=now_ts, signals_override=[dict(sig_tk, signal_id="BB_R0_39_LS")],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", [a["action"] for a in res_ls["actions"]])
        self.assertAlmostEqual(harv_ls.live_bankroll, 136.111, places=2)  # NOT double-counted!

        ex_live_lag = _MockConvertExecutor(bks_wide, convert_ok=True)
        ex_live_lag.dry_run = False
        ex_live_lag.is_authenticated = True
        ex_live_lag.get_collateral_balance = lambda: 125.001  # Lagging RPC shows post-buy ($135 - $9.999) before $11.11 convert credit!
        harv_ll = _MockHarvester(ex_live_lag, nav_usd=135.0, rb_cfg=v8_cfg)
        harv_ll.dry_run = False
        res_ll = step_v14_graduated_tournament_orchestrator(
            harv_ll, now_ts=now_ts, signals_override=[dict(sig_tk, signal_id="BB_R0_39_LL")],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", [a["action"] for a in res_ll["actions"]])
        self.assertAlmostEqual(harv_ll.live_bankroll, 136.111, places=2)  # Credit held across RPC lag, avoiding $11 mismatch halt!

        # 5. [BLOCK-2] Asymmetric quantized OrderResult.size across Leg A and Leg B skips convert and books exact leg sizes
        ex_asym = _MockConvertExecutor(bks, convert_ok=True)
        orig_snipe = ex_asym.execute_snipe_order
        call_n = {"n": 0}
        def _asym_snipe(**kw: Any) -> Any:
            call_n["n"] += 1
            r = orig_snipe(**kw)
            if call_n["n"] == 2:
                r.size = round(float(r.size) - 0.50, 4)
            return r
        ex_asym.execute_snipe_order = _asym_snipe  # type: ignore[method-assign]
        harv_asym = _MockHarvester(ex_asym, nav_usd=135.0, rb_cfg=v8_cfg)
        res_asym = step_v14_graduated_tournament_orchestrator(
            harv_asym, now_ts=now_ts, signals_override=[dict(sig_tk, signal_id="BB_R0_39_ASYM")],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_TAKER_BOX_OPENED", [a["action"] for a in res_asym["actions"]])
        self.assertEqual(len(ex_asym.convert_calls), 0)
        self.assertNotAlmostEqual(
            harv_asym._grad_tourn_open_positions["m_nr_0"]["shares"],
            harv_asym._grad_tourn_open_positions["m_nr_5"]["shares"],
        )

    def test_05_t4b_live_canary_enforces_0fee_maker_only_3pct_cap_and_watermark(self) -> None:
        now_ts = 1_800_000_000.0
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb_disk = {
            **dict(disk_cfg["riskless_boxes"]),
            "single_leg_post_clinch_only_mode": False,
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
            "graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
            "wave2_deferred_barbell_tracks": [],
            "barbell_enforce_maker_only_bucket2": False,
            "graduated_track_fast_fail_max_consecutive_losses": 2,
            "barbell_track_nav_pct_overrides": {
                **dict(disk_cfg["riskless_boxes"].get("barbell_track_nav_pct_overrides") or {}),
                "T4B_STRIKE_LADDER_CONVEXITY_RV": 0.03,
            },
            "graduated_kelly_min_nav_pct_overrides": {
                **dict(disk_cfg["riskless_boxes"].get("graduated_kelly_min_nav_pct_overrides") or {}),
                "T4B_STRIKE_LADDER_CONVEXITY_RV": 0.025,
            },
        }
        bks = {"tok_4b": _raw_book("tok_4b", 0.48, 0.50, sz=200.0, ts=now_ts)}

        # 1. TAKER and MAKER_OR_TAKER T4B signals MUST be blocked under live disk config
        ex_tk = _MockConvertExecutor(bks)
        harv_tk = _MockHarvester(ex_tk, nav_usd=150.0, rb_cfg=rb_disk)
        sig_taker = {
            "source": "BARBELL", "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "signal_id": "t4b_tk_blk", "emitted_ts": now_ts,
            "market_id": "M_4B_1", "condition_id": "C_4B_1", "event_id": "EV_4B_1",
            "question": "Will BTC be above $96,000 tomorrow?", "side": "YES",
            "token_id": "tok_4b", "order_version": 2, "p_side_model": 0.58,
            "execution_mode": "TAKER", "fee_rate": 0.0, "tte_days": 1.0,
            "end_ts": now_ts + 86400.0, "suggested_notional_usd": 12.0,
        }
        res_tk = step_v14_graduated_tournament_orchestrator(harv_tk, now_ts=now_ts, signals_override=[sig_taker])
        self.assertEqual(res_tk["open_positions"], 0)
        self.assertEqual(ex_tk.snipe_calls, [])

        sig_mot = dict(sig_taker, signal_id="t4b_mot_blk", execution_mode="MAKER_OR_TAKER", limit_px=0.48)
        res_mot = step_v14_graduated_tournament_orchestrator(harv_tk, now_ts=now_ts, signals_override=[sig_mot])
        self.assertEqual(res_mot["active_quotes"], 0)
        self.assertEqual(res_mot["open_positions"], 0)

        # 2. [BLOCK-3] Valid POST_ONLY_MAKER T4B signal on `crypto_fees_v2` ladder (`fee_rate=0.01` taker schedule,
        #    0% postOnly maker fee) posts cleanly and is capped at <= 3.0% NAV ($4.50 on $150 NAV)!
        sig_ok_mk = dict(sig_taker, signal_id="t4b_mk_ok", execution_mode="POST_ONLY_MAKER", limit_px=0.48, fee_rate=0.01)
        res_mk = step_v14_graduated_tournament_orchestrator(harv_tk, now_ts=now_ts, signals_override=[sig_ok_mk])
        self.assertIn("MAKER_QUOTE_POSTED", [a["action"] for a in res_mk["actions"]])
        self.assertLessEqual(ex_tk.maker_calls[0]["notional_usd"], 150.0 * 0.03 + 0.01)

        # 4. Pre-1796958000.0 TAKER losses do NOT auto-pause T4B, while 2 post-reset losses DO trip fast-fail
        harv_tk.closed_positions = [
            {"sleeve": "BARBELL_T4B_CONVEXITY_RV", "entry_ts": 1796500000.0, "exit_ts": 1796510000.0, "net_pnl_usd": -4.0},
            {"sleeve": "BARBELL_T4B_CONVEXITY_RV", "entry_ts": 1796600000.0, "exit_ts": 1796610000.0, "net_pnl_usd": -4.5},
        ]
        paused_pre = _evaluate_track_fast_fail_auto_pause(
            harv_tk,
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "BARBELL_T4B_CONVEXITY_RV",
            harv_tk.holistic_config["riskless_boxes"],
            now_ts=now_ts,
        )
        self.assertIsNone(paused_pre)

        harv_tk.closed_positions.extend([
            {"sleeve": "BARBELL_T4B_CONVEXITY_RV", "entry_ts": 1796960000.0, "exit_ts": 1796963600.0, "net_pnl_usd": -1.5},
            {"sleeve": "BARBELL_T4B_CONVEXITY_RV", "entry_ts": 1796965000.0, "exit_ts": 1796968600.0, "net_pnl_usd": -1.6},
        ])
        paused_post = _evaluate_track_fast_fail_auto_pause(
            harv_tk,
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "BARBELL_T4B_CONVEXITY_RV",
            harv_tk.holistic_config["riskless_boxes"],
            now_ts=now_ts,
        )
        self.assertIsNotNone(paused_post)

    def test_06_manifest_qa_gate_and_lf_ledger_parity(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)
        p_root = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        p_ops = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(p_root, p_ops)
        self.assertNotIn(b"\r\n", p_root)
        self.assertIn(b"PCL-138", p_root)


if __name__ == "__main__":
    unittest.main()
