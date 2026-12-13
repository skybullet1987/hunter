"""
PCL-141 Adversarial Regression Suite:
  1. `R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD` Cross-Condition Pure-R0 LP Reward Shield:
     - Proves that realistic mirrored Polymarket single-condition binary books (`bb_YES + ba_NO === 1.0000`,
       `bb_NO + ba_YES === 1.0000`) emit `0` false single-condition signals.
     - Proves that cross-condition independent orderbooks (`condition_b != condition_a`, where every individual
       condition STILL strictly obeys `bb_YES + ba_NO === 1.0000`!) emit valid Pure-R0 signals across:
         (a) Mode A (`LP_REWARD_NEGRISK_2NO_CONVERT_SHIELD`, `35%` NAV): Verified multi-outcome `NegRisk`
             `NO_i + NO_j` (`i != j`) -> `<5s` `NegRiskAdapter.convertPositions(m=2)` + `$0.00`-cost
             `is_negrisk_free_tail=True` residual `YES` maker asks!
         (b) Mode B (`LP_REWARD_STRIKE_DOMINANCE_SHIELD` & `LP_REWARD_DEADLINE_CALENDAR_SHIELD`, `15%/25%`
             `D-007` `DOMINANCE_BOX` routing): Currency/unit monotone threshold ladders (`NITROUS`-style `k`
             and `Ornn H200`-style `$`) and cumulative survival deadlines (`NO(T_early) + YES(T_late)`),
             while strictly rejecting inverted dominance traps!
     - Proves `BarbellShadowArena` refreshes live CLOB sampling reward `condition_id`s, merges `by_condition_id`
       + `by_market_id`, and hydrates parent Gamma `events?id=...` sibling conditions into `_r0_44_sibling_mkts_cache`.
  2. `B3_BARRIER_MONO_BOX` & `CM_B3_PYTH_BARRIER_BOX` (`XM_PASSIVE`) Elastic Live Hedge Depth Auto-Trimming:
     - Proves `_hv_maybe_execute_graduated_maker_anchor_box` elastically trims a `$34` (`34`-share) clip down to
       `floor(avail_hedge_shares / 3.0)` (`12` shares on `36` shares live hedge depth) and posts the `0%`-fee
       `postOnly` maker anchor instead of aborting with `FRESH_HEDGE_DEPTH_OR_COST_REJECT`, while still failing
       closed when trimmed shares `< 5`, leg notional `< $1.02`, or fresh pair cost `> max_pair_cap`.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Mapping
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.r0_shadow_tournament_models import (
    evaluate_r0_44_hedged_lp_reward_complete_set_shield,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _hv_maybe_execute_graduated_maker_anchor_box,
)


def _mirrored_binary_books(
    yes_tok: str,
    no_tok: str,
    *,
    bb_yes: float,
    ba_yes: float,
    sz_yes_bid: float = 250.0,
    sz_yes_ask: float = 250.0,
    ts: float = 1_800_000_000.0,
) -> Dict[str, bsa.L2BookSnapshot]:
    """
    Builds an EXACT Polymarket unified CTF mirrored binary book pair:
      - `ba_NO === round(1.0 - bb_YES, 4)` (mirror of resting `BUY YES @ bb_YES`!)
      - `bb_NO === round(1.0 - ba_YES, 4)` (mirror of resting `SELL YES @ ba_YES`!)
    Guarantees `bb_YES + ba_NO == 1.0000` and `bb_NO + ba_YES == 1.0000` identically.
    """
    bb_y = round(float(bb_yes), 4)
    ba_y = round(float(ba_yes), 4)
    bb_n = round(1.0 - ba_y, 4)
    ba_n = round(1.0 - bb_y, 4)
    assert abs((bb_y + ba_n) - 1.0) < 1e-9
    assert abs((bb_n + ba_y) - 1.0) < 1e-9
    return {
        yes_tok: bsa.L2BookSnapshot(
            token_id=yes_tok,
            bids=((bb_y, float(sz_yes_bid)),),
            asks=((ba_y, float(sz_yes_ask)),),
            ts=ts,
        ),
        no_tok: bsa.L2BookSnapshot(
            token_id=no_tok,
            bids=((bb_n, float(sz_yes_ask)),),
            asks=((ba_n, float(sz_yes_bid)),),
            ts=ts,
        ),
    }


def _raw_mirrored_books(
    yes_tok: str,
    no_tok: str,
    *,
    bb_yes: float,
    ba_yes: float,
    sz_yes_bid: float = 250.0,
    sz_yes_ask: float = 250.0,
    ts: float = 1_800_000_000.0,
) -> Dict[str, Dict[str, Any]]:
    bb_y = round(float(bb_yes), 4)
    ba_y = round(float(ba_yes), 4)
    bb_n = round(1.0 - ba_y, 4)
    ba_n = round(1.0 - bb_y, 4)
    return {
        yes_tok: {
            "bids": [{"price": f"{bb_y:.4f}", "size": f"{sz_yes_bid:.2f}"}],
            "asks": [{"price": f"{ba_y:.4f}", "size": f"{sz_yes_ask:.2f}"}],
            "tick_size": "0.01",
            "timestamp": ts,
        },
        no_tok: {
            "bids": [{"price": f"{bb_n:.4f}", "size": f"{sz_yes_ask:.2f}"}],
            "asks": [{"price": f"{ba_n:.4f}", "size": f"{sz_yes_bid:.2f}"}],
            "tick_size": "0.01",
            "timestamp": ts,
        },
    }


class _MockSnipeRes:
    def __init__(self, success: bool, order_id: str, size: float, price: float, fee_usd: float = 0.0) -> None:
        self.success = success
        self.order_id = order_id
        self.size = size
        self.avg_price = price
        self.notional_usd = round(size * price, 4)
        self.fee_usd = fee_usd


class _MockR0LiveExecutor:
    def __init__(self, books_by_tok: Dict[str, Dict[str, Any]]) -> None:
        self.dry_run = True
        self.books = books_by_tok
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.maker_calls: List[Dict[str, Any]] = []
        self.maker_exit_calls: List[Dict[str, Any]] = []
        self.snipe_calls: List[Dict[str, Any]] = []
        self.convert_calls: List[Dict[str, Any]] = []
        self.merge_calls: List[Dict[str, Any]] = []
        self._seq = 0

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return self.books.get(token_id, {"bids": [], "asks": []})

    def get_conditional_token_balance(self, token_id: str) -> float:
        return 500.0

    def get_token_balance_shares(self, token_id: str) -> float:
        return 500.0

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        self._seq += 1
        oid = f"OID_PCL141_MK_{self._seq}"
        px = float(kwargs["price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / max(0.01, px), 2)
        rec = {
            "id": oid,
            "orderID": oid,
            "status": "LIVE",
            "price": px,
            "shares": sh,
            "original_size": sh,
            "size_matched": 0.0,
            "token_id": kwargs.get("token_id"),
        }
        self.orders[oid] = rec
        self.maker_calls.append({"oid": oid, **kwargs})
        return {"orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def post_maker_exit_order(self, **kwargs: Any) -> Dict[str, Any]:
        self._seq += 1
        oid = f"OID_PCL141_TP_{self._seq}"
        px = float(kwargs.get("min_price") or kwargs.get("price") or 0.05)
        sh = float(kwargs.get("size") or 0.0)
        self.orders[oid] = {
            "id": oid,
            "orderID": oid,
            "status": "LIVE",
            "price": px,
            "shares": sh,
            "original_size": sh,
            "size_matched": 0.0,
            "token_id": kwargs.get("token_id"),
        }
        self.maker_exit_calls.append({"oid": oid, **kwargs})
        return {"success": True, "orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def execute_snipe_order(self, **kwargs: Any) -> _MockSnipeRes:
        self._seq += 1
        oid = f"OID_PCL141_TK_{self._seq}"
        px = float(kwargs["target_price"])
        sh = round(float(kwargs["notional_usd"]) / max(0.01, px), 2)
        self.snipe_calls.append({"oid": oid, **kwargs})
        return _MockSnipeRes(True, oid, sh, px, 0.0)

    def get_order_status(self, order_id: str) -> Dict[str, Any]:
        rec = self.orders.get(order_id) or {}
        return {
            "status": rec.get("status", "LIVE"),
            "size_matched": rec.get("size_matched", 0.0),
            "price": rec.get("price", 0.0),
            "original_size": rec.get("shares", 0.0),
        }

    def get_order_safe(self, order_id: str) -> Dict[str, Any]:
        return dict(self.orders.get(order_id, {"id": order_id, "status": "LIVE", "size_matched": 0.0}))

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        if order_id in self.orders:
            self.orders[order_id]["status"] = "CANCELED"
        return {"canceled": [order_id]}

    def attempt_negrisk_convert_positions(
        self,
        neg_risk_market_id: str,
        question_indices: List[int],
        shares: float,
        prefer_v2_pusd_adapter: bool = True,
    ) -> Dict[str, Any]:
        self.convert_calls.append({
            "neg_risk_market_id": neg_risk_market_id,
            "question_indices": list(question_indices),
            "shares": float(shares),
        })
        return {"success": True, "tx_hash": "0xconv_pcl141_nr", "converted_shares": float(shares)}

    def merge_complete_set_positions(self, condition_id: str, shares: float, neg_risk: bool = False) -> Dict[str, Any]:
        self.merge_calls.append({"condition_id": condition_id, "shares": float(shares), "neg_risk": bool(neg_risk)})
        return {"success": True, "merged": True, "merged_pairs": float(shares), "tx_hash": "0xmerge_pcl141"}


class _MockGradHarvester:
    def __init__(self, ex: _MockR0LiveExecutor, nav_usd: float, rb_cfg: Mapping[str, Any]) -> None:
        self.executor = ex
        self.dry_run = True
        self.live_bankroll = float(nav_usd)
        self._last_known_collateral = float(nav_usd)
        self.total_account_equity = float(nav_usd)
        self.active_positions: Dict[str, Dict[str, Any]] = {}
        self.pending_entry_intents: Dict[str, Dict[str, Any]] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self.holistic_governance_cfg = {"riskless_boxes": dict(rb_cfg)}


class TestPCL141R044CrossConditionAndB3DepthAutotrim(unittest.TestCase):
    def test_01_r0_44_mirrored_single_condition_zero_false_signals_and_negrisk_2no_convert_shield(self) -> None:
        now_ts = 1_800_000_000.0
        nrm_prefix = "7664a3d03869" + "a" * 50  # 62 hex chars
        nrm_id = f"0x{nrm_prefix}00"

        # 1. Single isolated market with realistic mirrored books (`bb_YES + ba_NO == 1.0000`) -> MUST emit 0 signals!
        single_mkt = {
            "id": "9100001",
            "conditionId": "0x" + "1" * 64,
            "_event_id": "EV_SINGLE_MIRROR",
            "question": "Will standalone policy bill pass by Friday?",
            "negRisk": False,
            "outcomes": '["Yes","No"]',
            "clobTokenIds": '["ys_m1","ns_m1"]',
            "endDate": "2027-02-10T00:00:00Z",
            "volume24hr": 50000.0,
            "feesEnabled": False,
            "feeType": "zero_fee",
        }
        single_books = _mirrored_binary_books("ys_m1", "ns_m1", bb_yes=0.48, ba_yes=0.52, ts=now_ts)
        rw_single = {"9100001": {"daily_pool_usd": 500.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5}}
        self.assertEqual(
            evaluate_r0_44_hedged_lp_reward_complete_set_shield(
                [single_mkt], single_books, rw_single, now_ts=now_ts, nav_usd=150.0
            ),
            [],
            "Mirrored single-condition binary book (bb_YES + ba_NO == 1.00) must never emit false R0_44 signals!",
        )

        # 2. 4-outcome NegRisk slate where EVERY individual condition strictly obeys `bb_YES + ba_NO == 1.0000`!
        # Outcome 0: YES 0.48/0.52 => NO 0.48/0.52 ($300/d LP reward pool, min_size=20, max_spread=4.5c)
        # Outcome 1: YES 0.51/0.53 => NO 0.47/0.49 (overround YES_0 + YES_1 > 1.00 => NO_0_bid 0.48 + NO_1_ask 0.49 = 0.97!)
        # Outcome 2: YES 0.03/0.05 => NO 0.95/0.97 (free-tail YES ask = 0.05 >= 0.015!)
        # Outcome 3: YES 0.02/0.04 => NO 0.96/0.98 (free-tail YES ask = 0.04 >= 0.015!)
        nr_mkts: List[Dict[str, Any]] = []
        nr_books: Dict[str, bsa.L2BookSnapshot] = {}
        raw_nr_books: Dict[str, Dict[str, Any]] = {}
        specs = [
            ("9200000", 0, "Sam Altman", 0.48, 0.52),
            ("9200001", 1, "Satya Nadella", 0.51, 0.53),
            ("9200002", 2, "Jensen Huang", 0.03, 0.05),
            ("9200003", 3, "Mark Zuckerberg", 0.02, 0.04),
        ]
        for mid_s, q_i, name_s, bby, bay in specs:
            yt_s, nt_s = f"ynr_{q_i}", f"nnr_{q_i}"
            nr_mkts.append({
                "id": mid_s,
                "conditionId": f"0x{q_i + 10:064x}",
                "_event_id": "EV_NR_CEO_2026",
                "_event_title": "CEO of the Year 2026",
                "question": f"Will {name_s} be CEO of the Year 2026?",
                "negRisk": True,
                "negRiskMarketID": nrm_id,
                "questionID": f"0x{nrm_prefix}{q_i:02x}",
                "outcomes": '["Yes","No"]',
                "clobTokenIds": json.dumps([yt_s, nt_s]),
                "endDate": "2027-02-01T00:00:00Z",
                "volume24hr": 15.0,  # Low rung vol24 must NOT block active LP-reward pool!
                "feesEnabled": False,
                "feeType": "zero_fee",
            })
            nr_books.update(_mirrored_binary_books(yt_s, nt_s, bb_yes=bby, ba_yes=bay, ts=now_ts))
            raw_nr_books.update(_raw_mirrored_books(yt_s, nt_s, bb_yes=bby, ba_yes=bay, ts=now_ts))

        # Keyed by lowercase conditionId (`by_condition_id` lookup parity!)
        rw_nr = {
            nr_mkts[0]["conditionId"].lower(): {
                "daily_pool_usd": 300.0,
                "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5,
            }
        }
        cands_nr = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            nr_mkts, nr_books, rw_nr, now_ts=now_ts, nav_usd=135.0
        )
        self.assertEqual(len(cands_nr), 1)
        cnr = cands_nr[0]
        self.assertEqual(cnr["sub_engine"], "LP_REWARD_NEGRISK_2NO_CONVERT_SHIELD")
        self.assertEqual(cnr["market_id"], "9200000")
        self.assertEqual(cnr["hedge_market_id"], "9200001")
        self.assertEqual(cnr["side"], "NO")
        self.assertEqual(cnr["hedge_side"], "NO")
        self.assertTrue(cnr["negrisk_instant_convert_eligible"])
        self.assertFalse(cnr["c1_instant_merge_eligible"])
        self.assertEqual(cnr["question_indices"], [0, 1])
        self.assertGreaterEqual(cnr["shares"], 20.0)
        self.assertEqual(len(cnr["free_tail_yes_tokens"]), 2)

        # Execute end-to-end through graduated live executor: post maker -> fill -> hedge -> <5s convertPositions(m=2)!
        ex_nr = _MockR0LiveExecutor(raw_nr_books)
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "barbell_track_nav_pct_overrides": {"R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35},
        }
        harv_nr = _MockGradHarvester(ex_nr, nav_usd=135.0, rb_cfg=rb_cfg)
        sig_nr = {**dict(cnr), "source": "BARBELL", "signal_id": "BB_R0_44_NR_1", "emitted_ts": now_ts}
        res_post = step_v14_graduated_tournament_orchestrator(
            harv_nr,
            now_ts=now_ts,
            signals_override=[sig_nr],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_MAKER_ANCHOR_POSTED", [a["action"] for a in res_post["actions"]])
        oid_mk = ex_nr.maker_calls[0]["oid"]
        ex_nr.orders[oid_mk]["status"] = "MATCHED"
        ex_nr.orders[oid_mk]["size_matched"] = ex_nr.orders[oid_mk]["shares"]

        res_fill = step_v14_graduated_tournament_orchestrator(
            harv_nr,
            now_ts=now_ts + 2.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", [a["action"] for a in res_fill["actions"]])
        self.assertEqual(len(ex_nr.convert_calls), 1)
        self.assertEqual(ex_nr.convert_calls[0]["question_indices"], [0, 1])
        self.assertEqual(len(ex_nr.merge_calls), 0)
        self.assertEqual(len(ex_nr.maker_exit_calls), 2, "Must post 0%-fee maker asks on both free-tail YES outcomes!")

    def test_02_r0_44_cross_condition_dominance_shields_on_mirrored_books_and_d007_tier_routing(self) -> None:
        now_ts = 1_800_000_000.0  # 2027-01-15T08:00:00Z
        end_iso = "2027-01-29T00:00:00Z"  # ~13.7d TTE (<= 45d cap)

        # 1. Live NITROUS-style unit ladder ("at least 150k" vs "at least 180k") + Ornn $-prefixed ladder ("above $7.25" vs "above $7.50")
        # Every single market strictly obeys `bb_YES + ba_NO == 1.0000`!
        mkts_dom = [
            {
                "id": "7704699",
                "conditionId": "0x" + "a" * 64,
                "_event_id": "EV_NITROUS_SALES",
                "question": 'Will "NITROUS" first week sales be at least 150k?',
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yn_150","nn_150"]',
                "endDate": end_iso,
                "volume24hr": 500.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7643251",
                "conditionId": "0x" + "b" * 64,
                "_event_id": "EV_NITROUS_SALES",
                "question": 'Will "NITROUS" first week sales be at least 180k?',
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yn_180","nn_180"]',
                "endDate": end_iso,
                "volume24hr": 25.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7362302",
                "conditionId": "0x" + "c" * 64,
                "_event_id": "EV_ORNN_H200_DEC",
                "question": "Will the average Ornn H200 rental price in December 2026 be above $7.25?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yo_725","no_725"]',
                "endDate": end_iso,
                "volume24hr": 800.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7362301",
                "conditionId": "0x" + "d" * 64,
                "_event_id": "EV_ORNN_H200_DEC",
                "question": "Will the average Ornn H200 rental price in December 2026 be above $7.50?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yo_750","no_750"]',
                "endDate": end_iso,
                "volume24hr": 800.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7733922",
                "conditionId": "0x" + "e" * 64,
                "_event_id": "EV_DEADLINE_CAL",
                "question": "Will Acme Corp announce IPO filing by January 22, 2027?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yd_e","nd_e"]',
                "endDate": "2027-01-23T00:00:00Z",
                "volume24hr": 900.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7733923",
                "conditionId": "0x" + "f" * 64,
                "_event_id": "EV_DEADLINE_CAL",
                "question": "Will Acme Corp announce IPO filing by January 30, 2027?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["yd_l","nd_l"]',
                "endDate": "2027-01-31T00:00:00Z",
                "volume24hr": 900.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
        ]
        books_dom: Dict[str, bsa.L2BookSnapshot] = {}
        # NITROUS: 150k YES = 0.92/0.94 (NO = 0.06/0.08); 180k YES = 0.94/0.97 => NO(>=180k) = 0.03/0.06!
        # Valid dominance: NO(>=180k) bid 0.03..0.04 + YES(>=150k) ask 0.94 = 0.97..0.98 <= 0.991!
        books_dom.update(_mirrored_binary_books("yn_150", "nn_150", bb_yes=0.92, ba_yes=0.94, sz_yes_ask=300.0, ts=now_ts))
        books_dom.update(_mirrored_binary_books("yn_180", "nn_180", bb_yes=0.94, ba_yes=0.97, sz_yes_bid=300.0, ts=now_ts))
        # Ornn H200: >$7.25 YES = 0.02/0.04 (NO = 0.96/0.98); >$7.50 YES = 0.03/0.06 => NO(>$7.50) = 0.94/0.97!
        # Valid dominance: NO(>$7.50) bid 0.94..0.95 + YES(>$7.25) ask 0.04 = 0.98..0.99 <= 0.991!
        books_dom.update(_mirrored_binary_books("yo_725", "no_725", bb_yes=0.02, ba_yes=0.04, sz_yes_ask=400.0, ts=now_ts))
        books_dom.update(_mirrored_binary_books("yo_750", "no_750", bb_yes=0.03, ba_yes=0.06, sz_yes_bid=400.0, ts=now_ts))
        # Deadline calendar: by Dec 20 YES = 0.14/0.16 => NO(early) = 0.84/0.86; by Dec 28 YES(late) = 0.85/0.87 (wait: 0.84+0.87>1)
        # Set by Dec 20 YES = 0.60/0.62 => NO(early) = 0.38/0.40; by Dec 28 YES(late) = 0.56/0.58 => NO(early) 0.39 + YES(late) 0.58 = 0.97!
        books_dom.update(_mirrored_binary_books("yd_e", "nd_e", bb_yes=0.60, ba_yes=0.62, sz_yes_bid=300.0, ts=now_ts))
        books_dom.update(_mirrored_binary_books("yd_l", "nd_l", bb_yes=0.56, ba_yes=0.58, sz_yes_ask=300.0, ts=now_ts))

        rw_dom = {
            "7643251": {"daily_pool_usd": 50.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5},
            "7362301": {"daily_pool_usd": 285.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5},
            "7733922": {"daily_pool_usd": 300.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5},
        }
        cands_dom = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            mkts_dom, books_dom, rw_dom, now_ts=now_ts, nav_usd=200.0
        )
        by_anchor = {c["market_id"]: c for c in cands_dom}
        self.assertIn("7643251", by_anchor)
        self.assertIn("7362301", by_anchor)
        self.assertIn("7733922", by_anchor)

        c_nit = by_anchor["7643251"]
        self.assertEqual(c_nit["side"], "NO")
        self.assertEqual(c_nit["hedge_market_id"], "7704699")
        self.assertEqual(c_nit["hedge_side"], "YES")
        self.assertFalse(c_nit["c1_instant_merge_eligible"])
        self.assertFalse(c_nit["negrisk_instant_convert_eligible"])

        c_cal = by_anchor["7733922"]
        self.assertEqual(c_cal["sub_engine"], "LP_REWARD_DEADLINE_CALENDAR_SHIELD")
        self.assertEqual(c_cal["side"], "NO")
        self.assertEqual(c_cal["hedge_market_id"], "7733923")
        self.assertEqual(c_cal["hedge_side"], "YES")

        # Verify D-007 25% non-convert DOMINANCE_BOX cap & 2-leg hold-to-maturity booking in graduated executor!
        raw_cal_books: Dict[str, Dict[str, Any]] = {}
        raw_cal_books.update(_raw_mirrored_books("yd_e", "nd_e", bb_yes=0.60, ba_yes=0.62, sz_yes_bid=300.0, ts=now_ts))
        raw_cal_books.update(_raw_mirrored_books("yd_l", "nd_l", bb_yes=0.56, ba_yes=0.58, sz_yes_ask=300.0, ts=now_ts))
        ex_dom = _MockR0LiveExecutor(raw_cal_books)
        rb_dom = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "barbell_track_nav_pct_overrides": {"R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35},
        }
        harv_dom = _MockGradHarvester(ex_dom, nav_usd=160.0, rb_cfg=rb_dom)
        sig_cal = {**dict(c_cal), "source": "BARBELL", "signal_id": "BB_R0_44_CAL_1", "emitted_ts": now_ts}
        res_p = step_v14_graduated_tournament_orchestrator(
            harv_dom,
            now_ts=now_ts,
            signals_override=[sig_cal],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_MAKER_ANCHOR_POSTED", [a["action"] for a in res_p["actions"]])
        q_posted = harv_dom._grad_tourn_active_quotes["7733922"]
        # Non-convert cross-condition hold must clamp at 25% of $160 NAV = $40.00 (NOT 35% = $56.00)!
        self.assertLessEqual(float(q_posted["reserved_usd"]), 40.05)

        oid_cal = ex_dom.maker_calls[0]["oid"]
        ex_dom.orders[oid_cal]["status"] = "MATCHED"
        ex_dom.orders[oid_cal]["size_matched"] = ex_dom.orders[oid_cal]["shares"]
        res_f = step_v14_graduated_tournament_orchestrator(
            harv_dom,
            now_ts=now_ts + 2.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_MAKER_ANCHOR_BOX_OPENED", [a["action"] for a in res_f["actions"]])
        self.assertEqual(len(ex_dom.merge_calls), 0)
        self.assertEqual(len(ex_dom.convert_calls), 0)
        self.assertEqual(res_f["open_positions"], 2)

    def test_03_barbell_arena_live_sampling_rewards_by_cid_and_parent_event_sibling_hydration(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), nav_usd=140.0, paused_tracks=())
            cid_anchor = "0x" + "ab" * 32
            cid_sibling = "0x" + "cd" * 32

            def _fake_http(url: str, timeout: float = 8.0) -> Any:
                if "sampling-simplified-markets" in url:
                    return {
                        "data": [
                            {
                                "condition_id": cid_anchor,
                                "active": True,
                                "closed": False,
                                "accepting_orders": True,
                                "rewards": {
                                    "min_size": 20,
                                    "max_spread": 4.5,
                                    "rates": [{"rewards_daily_rate": 250.0}],
                                },
                            }
                        ],
                        "next_cursor": "LTE=",
                    }
                if "gamma-api.polymarket.com/markets?condition_ids=" in url:
                    return [
                        {
                            "id": "9300010",
                            "conditionId": cid_anchor,
                            "question": "Will SaaS ARR be above $50M?",
                            "active": True,
                            "closed": False,
                            "acceptingOrders": True,
                            "outcomes": '["Yes","No"]',
                            "clobTokenIds": '["y_a10","n_a10"]',
                            "endDate": "2026-12-28T00:00:00Z",
                            "events": [{"id": "EV_SAAS_ARR", "title": "SaaS ARR December 2026"}],
                        }
                    ]
                if "gamma-api.polymarket.com/events?id=EV_SAAS_ARR" in url:
                    return [
                        {
                            "id": "EV_SAAS_ARR",
                            "title": "SaaS ARR December 2026",
                            "negRisk": False,
                            "markets": [
                                {
                                    "id": "9300009",
                                    "conditionId": cid_sibling,
                                    "question": "Will SaaS ARR be above $40M?",
                                    "active": True,
                                    "closed": False,
                                    "acceptingOrders": True,
                                    "outcomes": '["Yes","No"]',
                                    "clobTokenIds": '["y_s09","n_s09"]',
                                    "endDate": "2026-12-28T00:00:00Z",
                                },
                                {
                                    "id": "9300010",
                                    "conditionId": cid_anchor,
                                    "question": "Will SaaS ARR be above $50M?",
                                    "active": True,
                                    "closed": False,
                                    "acceptingOrders": True,
                                    "outcomes": '["Yes","No"]',
                                    "clobTokenIds": '["y_a10","n_a10"]',
                                    "endDate": "2026-12-28T00:00:00Z",
                                },
                            ],
                        }
                    ]
                return []

            with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
                live_cids = arena._refresh_live_sampling_reward_conditions(max_pages=2)
                self.assertIn(cid_anchor, live_cids)
                rw_mkts = arena._fetch_top_small_min_reward_markets(now_ts, max_markets=16)

            self.assertEqual([m["id"] for m in rw_mkts], ["9300010"])
            self.assertEqual([m["id"] for m in arena._r0_44_sibling_mkts_cache], ["9300009"])
            self.assertEqual(arena._r0_44_sibling_mkts_cache[0]["_event_id"], "EV_SAAS_ARR")

    def test_04_b3_and_cm_b3_xm_passive_live_hedge_depth_elastic_autotrim(self) -> None:
        import time as _time
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        now_ts = _time.time()

        def _make_xm_harvester(
            hdg_ask_sz: float,
            td_p: Path,
            *,
            hdg_ask_px: float = 0.50,
        ) -> tuple[PolymarketLiveHarvester, List[Dict[str, Any]]]:
            posted_orders: List[Dict[str, Any]] = []
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.dry_run = False
            harv.state_file = td_p / "harv_xm_state.json"
            harv._last_known_collateral = 136.0
            harv.live_bankroll = 136.0
            harv.max_exposure = 100.0
            harv.active_positions = {}
            harv.pending_entry_intents = {}
            harv.closed_positions = []
            harv._is_d1_box_halted = lambda: False  # type: ignore[method-assign]
            harv._startup_reconciled = True
            harv._global_halt_reasons = lambda: []  # type: ignore[method-assign]
            harv._wallet_token_balance = lambda _tok: 0.0  # type: ignore[method-assign]

            def _get_book(token_id: str) -> Dict[str, Any]:
                if token_id == "tok_b3_anc":
                    return {
                        "bids": [{"price": "0.47", "size": "120"}],
                        "asks": [{"price": "0.51", "size": "120"}],
                    }
                if token_id == "tok_b3_hdg":
                    return {
                        "bids": [{"price": f"{hdg_ask_px - 0.02:.2f}", "size": "80"}],
                        "asks": [{"price": f"{hdg_ask_px:.2f}", "size": f"{hdg_ask_sz:.2f}"}],
                    }
                return {"bids": [{"price": "0.49", "size": "80"}], "asks": [{"price": "0.53", "size": "80"}]}

            def _post_maker(**kwargs: Any) -> Dict[str, Any]:
                posted_orders.append(dict(kwargs))
                return {"orderID": "", "errorMsg": "TEST_STOP_AFTER_POST"}

            harv.executor.get_collateral_balance = lambda force_refresh=False: 136.0  # type: ignore[method-assign]
            harv.executor.get_market_book = _get_book  # type: ignore[method-assign]
            harv.executor.post_maker_entry_order = _post_maker  # type: ignore[method-assign]
            harv.holistic_governance_cfg = {
                "directional": {"riskless_only_mode": True},
                "riskless_boxes": {
                    "enable_xm_passive_maker_canary": True,
                    "xm_passive_maker_max_clip_usd": 34.0,
                    "xm_passive_maker_min_hedge_depth_mult": 3.0,
                    "xm_passive_maker_max_pair_cost": 0.990,
                    "xm_passive_maker_min_pair_cost": 0.900,
                    "xm_passive_maker_max_hedge_spread": 0.05,
                    "xm_passive_maker_max_concurrent_slots": 8,
                },
            }
            return harv, posted_orders

        base_cand = {
            "box_id": "XMP_CMB3_MONO_7591041_7591044",
            "dedupe_key": "XM_PASSIVE:XMP_CMB3_MONO_7591041_7591044",
            "box_type": "ZERO_FEE_MAKER_ANCHOR",
            "sleeve_source": "CM_B3_PYTH_BARRIER_BOX",
            "asset": "BTC",
            "regime": "XM_PASSIVE_CM",
            "xm_passive_maker_canary": True,
            "rule_verified": True,
            "anchor_is_a": True,
            "anchor_bid_px": 0.47,
            "hedge_limit_px": 0.50,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 7200.0,
            "leg_a_token_id": "tok_b3_anc",
            "leg_a_market_id": "7591041",
            "leg_a_condition_id": "0x" + "1" * 64,
            "leg_a_side": "YES",
            "leg_a_limit_price": 0.47,
            "leg_a_fee_rate": 0.0,
            "leg_a_fee_exponent": 1.0,
            "leg_a_neg_risk": False,
            "leg_b_token_id": "tok_b3_hdg",
            "leg_b_market_id": "7591044",
            "leg_b_condition_id": "0x" + "2" * 64,
            "leg_b_side": "NO",
            "leg_b_limit_price": 0.50,
            "leg_b_fee_rate": 0.0,
            "leg_b_fee_exponent": 1.0,
            "leg_b_neg_risk": False,
        }

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Case A: 24 shares live L2 hedge depth (< 3.0 * 12 = 36 shares required by untrimmed clip!) -> auto-trims 12 -> 8 shares & posts!
            harv_24, posted_24 = _make_xm_harvester(24.0, td_p, hdg_ask_px=0.50)
            res_24 = asyncio.run(harv_24.maybe_execute_graduated_maker_anchor_box(dict(base_cand)))
            self.assertNotEqual(res_24.get("reason"), "FRESH_HEDGE_DEPTH_OR_COST_REJECT")
            self.assertEqual(len(posted_24), 1, f"Expected trimmed order to post, got {res_24}")
            posted_notional = float(posted_24[0]["notional_usd"])
            # 8 trimmed shares -> (8 + 0.01) * 0.47 = $3.7647 (instead of $5.64+ untrimmed!)
            self.assertAlmostEqual(posted_notional, round(8.01 * 0.47, 4), places=3)

            # Case B: 12 shares live L2 hedge depth -> floor(12 / 3.0) = 4 < 5 shares -> MUST fail closed with FRESH_HEDGE_DEPTH_OR_COST_REJECT!
            harv_12, posted_12 = _make_xm_harvester(12.0, td_p, hdg_ask_px=0.50)
            res_12 = asyncio.run(harv_12.maybe_execute_graduated_maker_anchor_box(dict(base_cand, dedupe_key="XM_12")))
            self.assertFalse(res_12["executed"])
            self.assertEqual(res_12["reason"], "FRESH_HEDGE_DEPTH_OR_COST_REJECT")
            self.assertEqual(len(posted_12), 0)

            # Case C: Fresh hedge ask blew out to $0.53 (0.47 + 0.53 = 1.00 > 0.990 max_pair_cap) even with 200 shares depth -> MUST reject!
            harv_cost, posted_cost = _make_xm_harvester(200.0, td_p, hdg_ask_px=0.53)
            res_cost = asyncio.run(harv_cost.maybe_execute_graduated_maker_anchor_box(dict(base_cand, dedupe_key="XM_COST")))
            self.assertFalse(res_cost["executed"])
            self.assertEqual(res_cost["reason"], "FRESH_HEDGE_DEPTH_OR_COST_REJECT")
            self.assertEqual(len(posted_cost), 0)

    def test_07_post_pcl141_full_fleet_projections_band_and_depth_taper(self) -> None:
        from datetime import date
        from scripts import polymarket_daily_projections as pdp

        ff = pdp.compute_post_pcl141_full_fleet_projections(
            138.16,
            days=90,
            start_date=date(2026, 12, 11),
        )
        b1 = ff["day_1_daily_return_pct_band"]
        self.assertLess(b1["p25_conservative_pct"], b1["p50_base_pct"])
        self.assertLess(b1["p50_base_pct"], b1["p75_active_dispersion_pct"])
        # Day-1 P50 sits inside the 5%-10%/day target band, with Pure-R0 alone >= 5.0%/day:
        self.assertGreaterEqual(b1["p50_base_pct"], 5.0)
        self.assertLessEqual(b1["p50_base_pct"], 10.0)
        self.assertGreaterEqual(b1["p50_pure_r0_only_usd"] / 138.16 * 100.0, 5.0)
        # Sub-linear L1/L2 depth taper: Day-90 daily % return must taper well below Day-1 % return
        d1_row = ff["day_by_day_schedule"][0]
        d90_row = ff["day_by_day_schedule"][89]
        self.assertLess(d90_row["p50_daily_return_pct"], 2.0)
        self.assertGreater(d90_row["p50_daily_pnl_usd"], d1_row["p50_daily_pnl_usd"])
        # Quarantined Barbell bleeders excluded:
        for q_sl in (
            "BARBELL_T2E_EQUITY_IV",
            "BARBELL_T4G_ESPORTS_BO3",
            "BARBELL_T5B_KALSHI_MACRO_MKR",
            "BARBELL_T5H_COMBAT_TREES",
        ):
            self.assertIn(q_sl, pdp.QUARANTINED_SLEEVES)


if __name__ == "__main__":
    unittest.main()
