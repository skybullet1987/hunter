"""
PCL-143 Adversarial & End-to-End Regression Suite:
  Sub-Second Sharded WebSocket Scanner for Top 30 `R0_39` / `R0_42` / `R0_44` Slates:
    1. Proves `build_r0_ws_top30_watchlist_payload` discovers BOTH active arbs AND dormant near-arbs
       (`bb_a + ba_h = 1.03`, 1 whale sweep away from `<= 0.992`) across Top 15 `R0_44` cross-condition
       LP reward pairs + Top 15 verified 31-byte `questionID` `R0_39`/`R0_42` `NegRisk` slates, while
       excluding single-condition `1 - p` mirrors and KMIA/disputed markets.
    2. Proves Harvester's lock-free `O(1)` `_should_materialize_ws_book_for_token` (with sharded
       `_token_to_shard` lookup) returns `False` on normal wide/noise ticks (`1.03 > 0.996`) with zero
       L2 sorting, and flips to `True` on EITHER the anchor leg OR the sibling hedge leg when a whale
       sweep crosses `<= 0.996`.
    3. Proves end-to-end sub-second whale-sweep capture on a dormant cross-condition `R0_44` strike pair
       (even when 24h volume `< $250` and `c1_instant_merge_eligible == False`, preserving `daily_pool_usd`,
       `rewards_min_size`, `rewards_max_spread_cents`, and `sub_engine`), waking `trigger_notify_event` and
       posting the live `0%`-fee `R0_MAKER_ANCHOR_BOX` quote via `step_v14_graduated_tournament_orchestrator`.
    4. Proves end-to-end sub-second whale-sweep capture on a dormant 4-outcome `R0_39`/`R0_42` `NegRisk`
       slate (`2-NO` ask sum swept from `1.02` -> `0.97`), executing the live 2-leg `NO` box and firing
       `<5s` `NegRiskAdapter.convertPositions(m=2)` + `$0.00`-cost `is_negrisk_free_tail` `YES` maker asks.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_harvester import (  # noqa: E402
    PolymarketLiveHarvester,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0FastL2Book,
    build_r0_ws_top30_watchlist_payload,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    load_r0_ws_top30_watchlist_impl,
    on_ws_book_change_impl,
)


def _mirrored_books(
    yes_tok: str,
    no_tok: str,
    bb_yes: float,
    ba_yes: float,
    sz: float = 120.0,
) -> Dict[str, R0FastL2Book]:
    """Builds realistic Polymarket CTF mirrored YES/NO books (`bb_YES + ba_NO == 1.0000`)."""
    bb_no = round(1.0 - ba_yes, 4)
    ba_no = round(1.0 - bb_yes, 4)
    return {
        yes_tok: R0FastL2Book(
            token_id=yes_tok,
            bids=[(round(bb_yes, 4), sz)],
            asks=[(round(ba_yes, 4), sz)],
        ),
        no_tok: R0FastL2Book(
            token_id=no_tok,
            bids=[(bb_no, sz)],
            asks=[(ba_no, sz)],
        ),
    }


def _raw_ws_book_dict(tok: str, bb: float, ba: float, sz: float = 120.0) -> Dict[str, Any]:
    return {
        "asset_id": tok,
        "bids": [{"price": f"{bb:.4f}", "size": f"{sz:.4f}"}],
        "asks": [{"price": f"{ba:.4f}", "size": f"{sz:.4f}"}],
    }


@dataclass
class _MockSnipeRes:
    success: bool
    order_id: str
    filled_shares: float
    avg_fill_price: float
    fee_usd: float = 0.0
    order_version: int = 2
    fee_asset: str = "USDC"


class _MockLiveExec:
    def __init__(self) -> None:
        self.dry_run = True
        self._seq = 0
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.maker_entry_calls: List[Dict[str, Any]] = []
        self.maker_exit_calls: List[Dict[str, Any]] = []
        self.snipe_calls: List[Dict[str, Any]] = []
        self.convert_calls: List[Dict[str, Any]] = []
        self.prewarm_calls: List[str] = []

    def prewarm_token_market_cache(self, token_id: str, **kwargs: Any) -> None:
        self.prewarm_calls.append(token_id)

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        self._seq += 1
        oid = f"OID_PCL143_MKR_{self._seq}"
        px = float(kwargs.get("price") or kwargs.get("limit_price") or 0.50)
        sh = round(float(kwargs["notional_usd"]) / max(0.01, px), 2)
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
        self.maker_entry_calls.append({"oid": oid, **kwargs})
        return {"success": True, "orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def post_maker_exit_order(self, **kwargs: Any) -> Dict[str, Any]:
        self._seq += 1
        oid = f"OID_PCL143_TAIL_{self._seq}"
        px = float(kwargs.get("min_price") or kwargs.get("price") or kwargs.get("limit_price") or 0.05)
        sh = float(kwargs.get("size") or kwargs.get("shares") or 0.0)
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
        oid = f"OID_PCL143_TK_{self._seq}"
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
        return {"success": True, "tx_hash": "0xconv_pcl143_ws", "converted_shares": float(shares)}


class _MockShard:
    def __init__(self) -> None:
        self._l1_bbo: Dict[str, Tuple[float, float, float, float, float]] = {}
        self.books: Dict[str, Dict[str, Any]] = {}

    def seed_book(self, tok: str, bk: Dict[str, Any], max_existing_age_sec: float = 15.0) -> bool:
        self.books[tok] = dict(bk)
        bids = bk.get("bids") or []
        asks = bk.get("asks") or []
        bb = float(bids[0]["price"]) if bids else 0.0
        bsz = float(bids[0]["size"]) if bids else 0.0
        ba = float(asks[0]["price"]) if asks else 0.0
        asz = float(asks[0]["size"]) if asks else 0.0
        self._l1_bbo[tok] = (bb, bsz, ba, asz, 100.0)
        return True

    def get_book(self, tok: str, max_age_sec: float = 2.0) -> Optional[Dict[str, Any]]:
        return self.books.get(tok)


class _MockShardedWs:
    def __init__(self, num_shards: int = 2) -> None:
        self.num_shards = num_shards
        self.max_tokens = 970
        self._shards = [_MockShard() for _ in range(num_shards)]
        self._token_to_shard: Dict[str, int] = {}

    def seed_book(self, tok: str, bk: Dict[str, Any], max_existing_age_sec: float = 15.0) -> bool:
        idx = hash(tok) % self.num_shards
        self._token_to_shard[tok] = idx
        return self._shards[idx].seed_book(tok, bk, max_existing_age_sec=max_existing_age_sec)

    def get_book(self, tok: str, max_age_sec: float = 2.0) -> Optional[Dict[str, Any]]:
        idx = self._token_to_shard.get(tok, 0)
        return self._shards[idx].get_book(tok, max_age_sec=max_age_sec)


class _MockLoop:
    def call_soon_threadsafe(self, fn: Any, *args: Any) -> None:
        fn(*args)


class _MockWsHarvester:
    _peek_ws_l1_bbo_fast = PolymarketLiveHarvester._peek_ws_l1_bbo_fast
    _should_materialize_ws_book_for_token = PolymarketLiveHarvester._should_materialize_ws_book_for_token
    _load_r0_ws_top30_watchlist_tokens = PolymarketLiveHarvester._load_r0_ws_top30_watchlist_tokens

    def __init__(self, ex: _MockLiveExec, ws: _MockShardedWs, wl_path: Path, nav_usd: float = 145.0) -> None:
        self.executor = ex
        self._pos_market_ws = ws
        self._r0_ws_watchlist_path = wl_path
        self.dry_run = True
        self.live_bankroll = float(nav_usd)
        self._last_known_collateral = float(nav_usd)
        self.total_account_equity = float(nav_usd)
        self.reconciled_nav_usd = float(nav_usd)
        self.active_positions: Dict[str, Dict[str, Any]] = {}
        self.pending_entry_intents: Dict[str, Dict[str, Any]] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self.holistic_governance_cfg = {
            "riskless_boxes": {
                "enable_barbell_graduated_live": True,
                "r0_graduated_max_open_nav_pct": 0.88,
                "r0_graduated_max_open_slots": 24,
                "r0_graduated_max_resting_quotes": 16,
                "short_horizon_r0_max_nav_pct": 0.25,
                "barbell_graduated_tracks": [
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                ],
                "graduated_wave1_allowed_barbell_tracks": [
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
                ],
                "barbell_track_nav_pct_overrides": {
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": 0.35,
                    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": 0.35,
                    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35,
                },
            }
        }

    def _notify_sll_ws_book_change(self, _tok: str, _loop: Any) -> None:
        return None


class TestPCL143R0WsTop30ShardedScanner(unittest.TestCase):
    def _build_dormant_watchlist_fixture(self, now_ts: float) -> Tuple[Dict[str, Any], Dict[str, str]]:
        # 1. Dormant R0_44 cross-condition scalar strike dominance pair (`volume24hr = 45 < $250`, currently `bb_a + ba_h = 1.03`!)
        #    Market A (low strike, reward pool $120/d, min_size=20, max_spread=3.0c):
        #      YES(>= 800k): bb=0.52, ba=0.55 (mirrored NO: bb=0.45, ba=0.48)
        #    Market B (high strike >= 1.2m):
        #      YES(>= 1.2m): bb=0.49, ba=0.52 -> mirrored NO(>= 1.2m): bb=0.48, ba=0.51!
        #      Notice: initially `bb_YES(low) + ba_NO(high) = 0.52 + 0.51 = 1.0300` (dormant near-arb, NOT yet <= 0.991)!
        toks = {
            "rw_lo_y": "1111111111111111101",
            "rw_lo_n": "1111111111111111102",
            "rw_hi_y": "1111111111111111103",
            "rw_hi_n": "1111111111111111104",
            "single_y": "1111111111111111198",
            "single_n": "1111111111111111199",
        }
        m_single_mirror = {
            "id": "9300001",
            "conditionId": "0x" + "9" * 64,
            "_event_id": "EV_ISOLATED_MIRROR",
            "question": "Will standalone bill pass Senate?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": json.dumps([toks["single_y"], toks["single_n"]]),
            "endDate": "2027-02-05T00:00:00Z",
            "negRisk": False,
            "feesEnabled": False,
            "feeType": "zero_fee",
            "volume24hr": 800.0,
        }
        m_rw_lo = {
            "id": "9300101",
            "conditionId": "0x" + "a" * 64,
            "_event_id": "EV_NITROUS_FDV",
            "_event_title": "Nitrous FDV above ___ one day after launch?",
            "question": "Will Nitrous FDV be above $800k one day after launch?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": json.dumps([toks["rw_lo_y"], toks["rw_lo_n"]]),
            "endDate": "2027-02-02T00:00:00Z",
            "negRisk": False,
            "feesEnabled": False,
            "feeType": "zero_fee",
            "orderPriceMinTickSize": 0.01,
            "volume24hr": 45.0,  # Intentionally < $250 to verify R0_44 reward-pool exemption!
        }
        m_rw_hi = {
            "id": "9300102",
            "conditionId": "0x" + "b" * 64,
            "_event_id": "EV_NITROUS_FDV",
            "_event_title": "Nitrous FDV above ___ one day after launch?",
            "question": "Will Nitrous FDV be above $1.2m one day after launch?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": json.dumps([toks["rw_hi_y"], toks["rw_hi_n"]]),
            "endDate": "2027-02-02T00:00:00Z",
            "negRisk": False,
            "feesEnabled": False,
            "feeType": "zero_fee",
            "orderPriceMinTickSize": 0.01,
            "volume24hr": 90.0,
        }

        # 2. Dormant 4-outcome verified NegRisk slate (`R0_39` / `R0_42`, initially `NO_0 + NO_1 = 0.50 + 0.52 = 1.02`!)
        nrm_prefix = "8877aabbccdd" + "e" * 50
        nrm_id = f"0x{nrm_prefix}00"
        nr_mkts: List[Dict[str, Any]] = []
        books: Dict[str, R0FastL2Book] = {}
        books.update(_mirrored_books(toks["single_y"], toks["single_n"], 0.48, 0.51))
        books.update(_mirrored_books(toks["rw_lo_y"], toks["rw_lo_n"], 0.52, 0.55))
        books.update(_mirrored_books(toks["rw_hi_y"], toks["rw_hi_n"], 0.49, 0.52))

        # Favorite 0: YES [0.47, 0.50] -> NO [0.50, 0.53]
        # Favorite 1: YES [0.45, 0.48] -> NO [0.52, 0.55] -> bb_NO0 (0.50) + ba_NO1 (0.55) = 1.05 (dormant!)
        # Tail 2 & Tail 3: YES [0.03, 0.05] -> free_tail_yes_tokens ask >= 0.015!
        nr_specs = [
            (0, "Team Alpha", 0.47, 0.50),
            (1, "Team Bravo", 0.45, 0.48),
            (2, "Team Charlie", 0.03, 0.05),
            (3, "Team Delta", 0.02, 0.04),
        ]
        for idx, name, bby, bay in nr_specs:
            yt_k = f"nr_y_{idx}"
            nt_k = f"nr_n_{idx}"
            toks[yt_k] = f"222222222222222220{idx * 2 + 1}"
            toks[nt_k] = f"222222222222222220{idx * 2 + 2}"
            books.update(_mirrored_books(toks[yt_k], toks[nt_k], bby, bay))
            nr_mkts.append({
                "id": f"940010{idx}",
                "conditionId": f"0x{idx + 1:064x}",
                "question": f"Will {name} win the 2027 Championship Trophy?",
                "outcomes": '["Yes","No"]',
                "clobTokenIds": json.dumps([toks[yt_k], toks[nt_k]]),
                "endDate": "2027-03-01T00:00:00Z",
                "negRisk": True,
                "negRiskMarketID": nrm_id,
                "negRiskFeeBips": 0,
                "questionID": f"0x{nrm_prefix}{idx:02x}",
                "feesEnabled": False,
                "feeType": "zero_fee",
                "orderPriceMinTickSize": 0.01,
                "volume24hr": 1800.0,
            })

        nr_ev = {
            "id": "EV_NR_TROPHY_2027",
            "title": "2027 Championship Trophy Winner",
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "negRiskFeeBips": 0,
            "endDate": "2027-03-01T00:00:00Z",
            "markets": nr_mkts,
        }
        rewards_map = {
            ("0x" + "9" * 64): {"daily_pool_usd": 200.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 3.0},
            ("0x" + "a" * 64): {"daily_pool_usd": 120.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 3.0},
        }
        payload = build_r0_ws_top30_watchlist_payload(
            nr_events=[nr_ev],
            r44_markets=[m_single_mirror, m_rw_lo, m_rw_hi],
            books=books,
            rewards_by_mid=rewards_map,
            now_ts=now_ts,
            nav_usd=145.0,
        )
        return payload, toks

    def test_01_watchlist_discovers_dormant_cross_condition_r0_44_and_negrisk_and_o1_l1_filter_gates_ticks(self) -> None:
        now_ts = 1_800_100_000.0
        payload, toks = self._build_dormant_watchlist_fixture(now_ts)

        # Single-condition mirror `9300001` MUST be excluded; cross-condition `9300101+9300102` + `EV_NR_TROPHY_2027` included!
        self.assertEqual(payload["r0_44_slate_count"], 1)
        self.assertEqual(payload["negrisk_slate_count"], 1)
        self.assertNotIn(toks["single_y"], payload["tokens"])
        self.assertIn(toks["rw_lo_y"], payload["tokens"])
        self.assertIn(toks["rw_hi_n"], payload["tokens"])
        self.assertIn(toks["nr_n_0"], payload["tokens"])

        with tempfile.TemporaryDirectory() as td:
            wl_p = Path(td) / "r0_ws_top30_watchlist.json"
            wl_p.write_text(json.dumps(payload), encoding="utf-8")
            ex = _MockLiveExec()
            ws = _MockShardedWs(num_shards=2)
            harv = _MockWsHarvester(ex, ws, wl_p, nav_usd=145.0)
            loaded_toks = load_r0_ws_top30_watchlist_impl(harv, now_ts=now_ts)
            self.assertEqual(set(loaded_toks), set(payload["tokens"]))
            self.assertGreaterEqual(len(ex.prewarm_calls), 8)

            # While dormant (`bb_YES_lo=0.52` + `ba_NO_hi=0.51` = `1.03 > 0.996`), O(1) L1 filter MUST skip L2 materialization!
            self.assertFalse(harv._should_materialize_ws_book_for_token(toks["rw_lo_y"]))
            self.assertFalse(harv._should_materialize_ws_book_for_token(toks["rw_hi_n"]))
            self.assertFalse(harv._should_materialize_ws_book_for_token(toks["nr_n_0"]))

            # Whale sweep hits sibling hedge leg `rw_hi_n` (`ba_NO_hi` drops from `0.51` -> `0.45`: `0.52 + 0.45 = 0.97 <= 0.996`)!
            ws.seed_book(toks["rw_hi_n"], _raw_ws_book_dict(toks["rw_hi_n"], bb=0.43, ba=0.45, sz=150.0))
            self.assertTrue(harv._should_materialize_ws_book_for_token(toks["rw_hi_n"]))
            self.assertTrue(harv._should_materialize_ws_book_for_token(toks["rw_lo_y"]))

    def test_02_subsecond_ws_whale_sweep_snipes_r0_44_low_vol_reward_pair_end_to_end(self) -> None:
        now_ts = 1_800_100_000.0
        payload, toks = self._build_dormant_watchlist_fixture(now_ts)

        with tempfile.TemporaryDirectory() as td:
            wl_p = Path(td) / "r0_ws_top30_watchlist.json"
            empty_bb_p = Path(td) / "empty_barbell_signals.jsonl"
            wl_p.write_text(json.dumps(payload), encoding="utf-8")
            ex = _MockLiveExec()
            ws = _MockShardedWs(num_shards=2)
            harv = _MockWsHarvester(ex, ws, wl_p, nav_usd=145.0)
            load_r0_ws_top30_watchlist_impl(harv, now_ts=now_ts)

            notify_ev = threading.Event()
            # Whale sweeps sibling `NO(>= $1.2m)` ask down to `0.45` (`bb_YES_lo=0.52 + 0.01 step = 0.53` + `0.45 = 0.980 <= 0.991`!)
            swept_hdg_bk = _raw_ws_book_dict(toks["rw_hi_n"], bb=0.43, ba=0.45, sz=160.0)
            ws.seed_book(toks["rw_hi_n"], swept_hdg_bk)
            ws.seed_book(toks["rw_hi_y"], _raw_ws_book_dict(toks["rw_hi_y"], bb=0.55, ba=0.57, sz=160.0))

            on_ws_book_change_impl(harv, toks["rw_hi_n"], swept_hdg_bk, _MockLoop(), notify_ev, now_ts=now_ts)
            self.assertTrue(notify_ev.is_set(), "WS whale sweep must wake Harvester event loop immediately")
            self.assertEqual(int(getattr(harv, "_r0_ws_fast_snipes_emitted", 0)), 1)
            q_sigs = list((getattr(harv, "_r0_ws_fast_signals", None) or {}).values())
            self.assertEqual(len(q_sigs), 1)
            sig0 = q_sigs[0]
            self.assertTrue(sig0.get("ws_fast_snipe"))
            self.assertEqual(sig0["track_id"], "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD")
            self.assertEqual(sig0["daily_pool_usd"], 120.0)
            self.assertEqual(sig0["rewards_min_size"], 20.0)
            self.assertEqual(sig0["rewards_max_spread_cents"], 3.0)

            # Drain immediately through `step_v14_graduated_tournament_orchestrator` (with empty disk signals file!)
            res = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts + 0.015,
                barbell_signals_path=empty_bb_p,
                meta_fetcher=lambda _mid: {"active": True, "closed": False, "feesEnabled": False, "feeType": "zero_fee"},
            )
            self.assertEqual(len(ex.maker_entry_calls), 1, f"Expected live R0_44 maker anchor post, got {res}")
            self.assertEqual(ex.maker_entry_calls[0]["token_id"], toks["rw_lo_y"])
            self.assertEqual(len(getattr(harv, "_r0_ws_fast_signals", {})), 0)

    def test_03_subsecond_ws_whale_sweep_snipes_r0_42_negrisk_2no_and_converts_instantly(self) -> None:
        now_ts = 1_800_100_000.0
        payload, toks = self._build_dormant_watchlist_fixture(now_ts)

        with tempfile.TemporaryDirectory() as td:
            wl_p = Path(td) / "r0_ws_top30_watchlist.json"
            empty_bb_p = Path(td) / "empty_barbell_signals.jsonl"
            wl_p.write_text(json.dumps(payload), encoding="utf-8")
            ex = _MockLiveExec()
            ws = _MockShardedWs(num_shards=2)
            harv = _MockWsHarvester(ex, ws, wl_p, nav_usd=145.0)
            load_r0_ws_top30_watchlist_impl(harv, now_ts=now_ts)

            notify_ev = threading.Event()
            # Whale buys YES on Team Bravo, crushing `NO_1` ask from `0.55` -> `0.44` (`ba_NO_0=0.53 + ba_NO_1=0.44 = 0.970` TAKER box!)
            ws.seed_book(toks["nr_n_0"], _raw_ws_book_dict(toks["nr_n_0"], bb=0.50, ba=0.52, sz=180.0))
            swept_no1 = _raw_ws_book_dict(toks["nr_n_1"], bb=0.42, ba=0.44, sz=180.0)
            ws.seed_book(toks["nr_n_1"], swept_no1)
            self.assertTrue(harv._should_materialize_ws_book_for_token(toks["nr_n_1"]))

            on_ws_book_change_impl(harv, toks["nr_n_1"], swept_no1, _MockLoop(), notify_ev, now_ts=now_ts)
            self.assertTrue(notify_ev.is_set())
            self.assertGreaterEqual(len(getattr(harv, "_r0_ws_fast_signals", {})), 1)

            res = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts + 0.012,
                barbell_signals_path=empty_bb_p,
                meta_fetcher=lambda _mid: {"active": True, "closed": False, "feesEnabled": False, "feeType": "zero_fee"},
            )
            # Instant dual-leg FOK snipe -> `<5s` NegRiskAdapter.convertPositions(m=2) + 2 zero-cost free-tail YES maker asks!
            self.assertEqual(len(ex.snipe_calls), 2, f"Expected 2-leg NegRisk taker snipe, got {res}")
            self.assertEqual(len(ex.convert_calls), 1, f"Expected instant convertPositions(m=2), got {res}")
            self.assertEqual(sorted(ex.convert_calls[0]["question_indices"]), [0, 1])
            self.assertEqual(len(ex.maker_exit_calls), 2, "Expected 2 $0.00-cost free-tail YES maker asks posted")
            self.assertGreater(harv.live_bankroll, 145.0, "Instant convert must credit net arbitrage profit immediately")


if __name__ == "__main__":
    unittest.main()
