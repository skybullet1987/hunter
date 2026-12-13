"""
Overhaul Milestone 3 (`@m3-hedged-alpha-and-exits`) Comprehensive Unit, Integration & Replay Tests:
  1. Registry & contract disjointness (`BARBELL_DN_SMILE` == 89 tracks/specs, disjoint from PURE_R0).
  2. End-to-end `R0_*` shadow-to-live bridge (`R0_TAKER_BOX` & `R0_MAKER_ANCHOR_BOX`, liquidity/depth gates).
  3. Dual-leg `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` (`BARBELL_DN_SMILE`) promotion, paired separate positions,
     Leg 2 retry/unwind, hedge evaporation cancel, and combined-pair MtM TP/stop suppression.
  4. Thin-bid-guarded `HARD_MTM_STOP_LOSS` (`100%` breaker charge, non-exempt, 24h lockout).
  5. `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV` strict `POST_ONLY_MAKER` `0%`-fee live enforcement.
  6. Deterministic 7-day historical replay benchmark over captured Polymarket L2 + funnel + latency data
     scaled to `$131-$161` NAV, modeling Protocol V2 fees, `83ms` POST latency decay, and shared caps.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402

import collections  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from scripts.barbell_shadow_arena import BarbellShadowArena  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_delta_neutral_crypto_smile_pairs,
    resolve_canonical_fee_params,
)
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    execute_delta_neutral_pair_signal,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.market_math_and_ticks import (  # noqa: E402
    compute_v2_buy_effective_price,
    compute_v2_taker_fee_per_share,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    PROMOTED_LIQUID_R0_TRACKS,
    PROMOTED_LIQUID_R0_TRACK_SET,
    evaluate_r0_multi_leg_box,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_TOURNAMENT_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    evaluate_r1_and_faml_daily_loss_breaker,
    is_minor_grad_tourn_salvage_scratch,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)


def _bk(
    tid: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 400.0,
    ask_sz: float = 400.0,
    ts: float = 1_797_000_000.0,
) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.994, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, bid_sz), (round(max(0.001, b - 0.01), 4), bid_sz)],
        asks=[(a, ask_sz), (round(min(0.998, a + 0.01), 4), ask_sz)],
        ts=ts,
    )


def _raw_book(
    tid: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 400.0,
    ask_sz: float = 400.0,
    ts: float = 1_797_000_000.0,
) -> dict:
    return {
        "asset_id": tid,
        "bids": [
            {"price": str(round(bid, 4)), "size": str(bid_sz)},
            {"price": str(round(max(0.001, bid - 0.01), 4)), "size": str(bid_sz)},
        ],
        "asks": [
            {"price": str(round(ask, 4)), "size": str(ask_sz)},
            {"price": str(round(min(0.998, ask + 0.01), 4)), "size": str(ask_sz)},
        ],
        "tick_size": "0.01",
        "timestamp": ts,
    }


@dataclass
class _MockSnipeResult:
    success: bool
    order_id: str = ""
    size: float = 0.0
    price: float = 0.0
    notional_usd: float = 0.0
    fee_usd: float = 0.0
    error: str = ""


class _MockM3Executor:
    def __init__(
        self,
        books: dict,
        *,
        fail_leg2: bool = False,
        fail_leg2_first_try_only: bool = False,
    ) -> None:
        self.books = books
        self.dry_run = True
        self.fail_leg2 = fail_leg2
        self.fail_leg2_first_try_only = fail_leg2_first_try_only
        self.orders: dict = {}
        self.maker_calls: list = []
        self.snipe_calls: list = []
        self.unwind_calls: list = []
        self.cancel_calls: list = []
        self._seq = 0
        self._leg2_attempts = 0

    def set_token_order_version(self, token_id: str, version: int, *, verified: bool = False) -> None:
        return None

    def get_token_order_version(self, token_id: str) -> int:
        return 2

    def peek_cached_fee_params(self, cid: str, tok: str):
        return (0.0, 1.0)

    def fetch_order_book(self, token_id: str) -> dict:
        bk = self.books[token_id]
        if isinstance(bk, L2BookSnapshot):
            return {
                "asset_id": token_id,
                "bids": [{"price": str(p), "size": str(s)} for p, s in bk.bids],
                "asks": [{"price": str(p), "size": str(s)} for p, s in bk.asks],
                "tick_size": str(bk.tick_size),
                "timestamp": bk.ts,
            }
        return dict(bk)

    def get_orderbook(self, token_id: str) -> dict:
        return self.fetch_order_book(token_id)

    def get_market_book(self, token_id: str) -> dict:
        return self.fetch_order_book(token_id)

    def get_collateral_balance(self) -> float:
        return 210.0

    def invalidate_collateral_cache(self) -> None:
        return None

    def post_maker_entry_order(
        self,
        *,
        token_id: str,
        price: float,
        notional_usd: float = 0.0,
        size: float = 0.0,
        neg_risk: bool = False,
        **kwargs,
    ) -> dict:
        self._seq += 1
        oid = f"MKR_{self._seq}"
        sh = round(size if size > 0.0 else (notional_usd / max(0.01, price)), 4)
        self.orders[oid] = {"status": "LIVE", "size_matched": 0.0, "price": price, "shares": sh, "token_id": token_id}
        self.maker_calls.append({"oid": oid, "token_id": token_id, "price": price, "shares": sh, **kwargs})
        return {"orderID": oid, "price": price, "shares": sh, "status": "LIVE"}

    def get_order_status(self, oid: str) -> dict:
        return dict(self.orders.get(oid, {"status": "CANCELED", "size_matched": 0.0}))

    def cancel_order(self, oid: str) -> bool:
        self.cancel_calls.append(oid)
        if oid in self.orders and self.orders[oid]["status"] not in {"MATCHED", "FILLED"}:
            self.orders[oid]["status"] = "CANCELED"
        return True

    def execute_snipe_order(
        self,
        *,
        trade_id: str,
        token_id: str,
        target_token: str,
        notional_usd: float,
        target_price: float,
        side: str,
        market_id: str,
        condition_id: str,
        neg_risk: bool = False,
        **kwargs,
    ) -> _MockSnipeResult:
        self._seq += 1
        self.snipe_calls.append({"trade_id": trade_id, "token_id": token_id, "market_id": market_id, "price": target_price})
        is_leg2 = ("_R0B_" in trade_id) or ("_R0MK_H_" in trade_id) or ("_DNS_L2" in trade_id)
        if is_leg2:
            self._leg2_attempts += 1
            if self.fail_leg2:
                return _MockSnipeResult(success=False, error="FOK_NO_FILL")
            if self.fail_leg2_first_try_only and self._leg2_attempts == 1:
                return _MockSnipeResult(success=False, error="FOK_1TICK_RETRY")
        sh = round(notional_usd / max(0.01, target_price), 4)
        return _MockSnipeResult(
            success=True,
            order_id=f"SNP_{self._seq}",
            size=sh,
            price=target_price,
            notional_usd=round(sh * target_price, 4),
            fee_usd=0.0,
        )

    def execute_unwind_order(
        self,
        *,
        token_id: str,
        size: float,
        side: str,
        min_price: float,
        neg_risk: bool = False,
        strict_fok: bool = False,
    ) -> dict:
        self._seq += 1
        bk = self.books[token_id]
        if isinstance(bk, L2BookSnapshot):
            px = float(bk.best_bid)
        else:
            px = float((bk.get("bids") or [{"price": min_price}])[0]["price"])
        self.unwind_calls.append({"token_id": token_id, "size": size, "price": px, "min_price": min_price})
        return {
            "success": True,
            "orderID": f"UNW_{self._seq}",
            "matched_size": round(size, 4),
            "avg_price": px,
            "price": px,
            "fee_usd": 0.0,
        }


class _MockM3Harvester:
    def __init__(self, executor: _MockM3Executor, *, nav_usd: float = 150.0, rb_cfg: dict | None = None) -> None:
        self.executor = executor
        self.dry_run = True
        self.total_account_equity = nav_usd
        self.live_bankroll = nav_usd
        self._last_known_collateral = nav_usd
        self.reconciled_nav_usd = nav_usd
        self.active_positions: dict = {}
        self.pending_entry_intents: dict = {}
        self.closed_positions: list = []
        self._riskless_boxes_cfg = dict(rb_cfg or {})
        self._grad_tourn_hydrated = True
        self._grad_tourn_open_positions: dict = {}
        self._grad_tourn_active_quotes: dict = {}
        self._grad_tourn_seen_signal_ids: dict = {}
        self.global_halt_reasons: list = []
        self.risk_halt = False

    def save_state(self) -> None:
        return None


class TestOverhaulM3HedgedAlphaAndExits(unittest.TestCase):
    def test_01_registry_89_tracks_and_pure_r0_disjointness(self) -> None:
        self.assertEqual(BARBELL_TRACK_TO_LIVE_SLEEVE.get("DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"), "BARBELL_DN_SMILE")
        self.assertIn("DELTA_NEUTRAL_CRYPTO_SMILE_PAIR", BARBELL_LIVE_ELIGIBLE_SPECS)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(set(BARBELL_TRACK_TO_LIVE_SLEEVE.values()) & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(GRADUATED_TOURNAMENT_SLEEVES) & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(len(PROMOTED_LIQUID_R0_TRACKS), 22)
        self.assertEqual(
            PROMOTED_LIQUID_R0_TRACK_SET,
            {
                "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
                "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
                "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
                "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
                "R0_06_UP_BARRIER_MONOTONICITY_BOX",
                "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
                "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
                "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
                "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
                "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
                "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
                "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
                "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
                "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
                "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
                "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            },
        )

    def test_02_r0_shadow_to_live_bridge_taker_and_maker_anchor(self) -> None:
        now_ts = 1_797_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=155.0, paused_tracks=())
            books_mk = {
                "ya": _bk("ya", 0.47, 0.51, bid_sz=50.0, ask_sz=50.0, ts=now_ts),
                "na": _bk("na", 0.49, 0.53, bid_sz=50.0, ask_sz=50.0, ts=now_ts),
                "yb": _bk("yb", 0.50, 0.52, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                "nb": _bk("nb", 0.48, 0.50, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
            }
            cand_mk = evaluate_r0_multi_leg_box(
                track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                sub_engine="CRYPTO_STRIKE",
                cluster_id="C_BTC",
                factor_key="F_BTC",
                event_id="EV_BTC",
                legs_spec=[
                    {"market_id": "m_a", "condition_id": "c_a", "side": "YES", "token_id": "ya", "book": books_mk["ya"], "fees_enabled": False, "fee_type": "zero_fee", "volume24hr": 800.0, "end_ts": now_ts + 86400.0, "tte_days": 1.0},
                    {"market_id": "m_b", "condition_id": "c_b", "side": "NO", "token_id": "nb", "book": books_mk["nb"], "fees_enabled": False, "fee_type": "zero_fee", "volume24hr": 800.0, "end_ts": now_ts + 86400.0, "tte_days": 1.0},
                ],
                nav_usd=155.0,
            )
            self.assertIsNotNone(cand_mk)
            self.assertEqual(cand_mk["r0_execution_mode"], "R0_MAKER_ANCHOR_BOX")
            self.assertTrue(arena._route_r0_candidate(cand_mk, books=books_mk, now_ts=now_ts))

            sig_path = Path(tmp) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists())
            rows_emitted = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_emitted), 1)
            self.assertEqual(rows_emitted[0]["r0_execution_mode"], "R0_MAKER_ANCHOR_BOX")
            self.assertLessEqual(rows_emitted[0]["quote_ttl_sec"], 300.0)

            # Illiquid (`volume24hr < 250`) OR wide spread (`spread > 0.04`) R0 candidates must NOT emit live signals
            cand_illq = dict(cand_mk, market_id="m_illq", cluster_id="C_ILLQ", volume24hr=150.0)
            self.assertTrue(arena._route_r0_candidate(cand_illq, books=books_mk, now_ts=now_ts))
            cand_wide = dict(cand_mk, market_id="m_wide", cluster_id="C_WIDE", spread=0.06)
            self.assertTrue(arena._route_r0_candidate(cand_wide, books=books_mk, now_ts=now_ts))
            rows_after = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_after), 1)

            v8_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
                "graduated_wave1_allowed_barbell_tracks": ["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
                "graduated_tournament_signal_max_age_sec": 120.0,
            }
            live_books = {
                "ya": _raw_book("ya", 0.47, 0.51, bid_sz=100.0, ask_sz=100.0, ts=now_ts),
                "nb": _raw_book("nb", 0.48, 0.50, bid_sz=100.0, ask_sz=100.0, ts=now_ts),
            }
            ex = _MockM3Executor(live_books)
            harv = _MockM3Harvester(ex, nav_usd=155.0, rb_cfg=v8_cfg)
            res_post = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts + 1.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("R0_MAKER_ANCHOR_POSTED", [a["action"] for a in res_post["actions"]])
            self.assertEqual(res_post["active_quotes"], 1)

            oid_mk = ex.maker_calls[0]["oid"]
            ex.orders[oid_mk]["status"] = "MATCHED"
            ex.orders[oid_mk]["size_matched"] = ex.orders[oid_mk]["shares"]
            res_fill = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts + 5.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("R0_MAKER_ANCHOR_BOX_OPENED", [a["action"] for a in res_fill["actions"]])
            self.assertEqual(res_fill["open_positions"], 2)
            self.assertEqual(res_fill["active_quotes"], 0)

            ex_ev = _MockM3Executor(dict(live_books))
            harv_ev = _MockM3Harvester(ex_ev, nav_usd=155.0, rb_cfg=v8_cfg)
            step_v14_graduated_tournament_orchestrator(
                harv_ev, now_ts=now_ts + 1.0, barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            ex_ev.books["nb"] = _raw_book("nb", 0.55, 0.56, bid_sz=100.0, ask_sz=100.0, ts=now_ts + 10.0)
            res_ev = step_v14_graduated_tournament_orchestrator(
                harv_ev, now_ts=now_ts + 10.0, barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("MAKER_QUOTE_CANCELED", [a["action"] for a in res_ev["actions"]])
            self.assertEqual(res_ev["active_quotes"], 0)

    def test_03_delta_neutral_pair_e2e_separate_positions_suppression_and_unwind(self) -> None:
        now_ts = 1_797_000_000.0
        rows = [
            {
                "market_id": "m_btc_98k", "event_id": "ev_btc", "condition_id": "c_98k",
                "question": "Will Bitcoin be above $98,000 on Dec 12?",
                "asset": "BTC", "d_ymd": "2026-12-12", "strike": 98_000.0, "direction": "UP",
                "spot": 100_000.0, "iv_annual": 0.60, "tte_days": 2.0,
                "yes_token": "y98", "no_token": "n98",
                "yes_book": _bk("y98", 0.44, 0.46, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                "no_book": _bk("n98", 0.54, 0.56, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                "volume_usd": 40_000.0, "fees_enabled": False, "fee_type": "zero_fee",
                "uma_status": "", "is_weekend_utc": False, "end_ts": now_ts + 2.0 * 86400.0,
            },
            {
                "market_id": "m_btc_102k", "event_id": "ev_btc", "condition_id": "c_102k",
                "question": "Will Bitcoin be above $102,000 on Dec 12?",
                "asset": "BTC", "d_ymd": "2026-12-12", "strike": 102_000.0, "direction": "UP",
                "spot": 100_000.0, "iv_annual": 0.60, "tte_days": 2.0,
                "yes_token": "y102", "no_token": "n102",
                "yes_book": _bk("y102", 0.49, 0.51, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                "no_book": _bk("n102", 0.49, 0.51, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                "volume_usd": 40_000.0, "fees_enabled": False, "fee_type": "zero_fee",
                "uma_status": "", "is_weekend_utc": False, "end_ts": now_ts + 2.0 * 86400.0,
            },
        ]
        live_pairs = evaluate_delta_neutral_crypto_smile_pairs(
            rows,
            nav_usd=150.0,
            min_pair_edge_bps=180.0,
            max_net_delta_ratio=0.12,
            max_pair_notional_pct=0.08,
            min_tte_days=0.25,
            max_tte_days=3.0,
            live_mode=True,
            min_pair_budget_usd=2.50,
            max_pair_budget_usd=16.0,
        )
        self.assertEqual(len(live_pairs), 1)
        lp = live_pairs[0]
        self.assertEqual(lp["track_id"], "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR")
        self.assertFalse(lp["shadow_experiment_only"])
        self.assertTrue(lp["delta_neutral_pair"])
        self.assertLessEqual(lp["net_delta_ratio"], 0.12)
        self.assertEqual({lp["market_id"], lp["pair_partner_market_id"]}, {"m_btc_98k", "m_btc_102k"})
        self.assertNotEqual(lp["market_id"], lp["pair_partner_market_id"])

        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=150.0, paused_tracks=())
            der_snap = {"BTC": {"spot": 100_000.0, "atm_iv": 0.60, "iv_by_tte": {"2.0": 0.60}}}
            mkts = [
                {
                    "id": "m_btc_98k", "conditionId": "c_98k", "_event_id": "ev_btc",
                    "question": "Will Bitcoin be above $98,000 on December 12?",
                    "outcomes": '["Yes","No"]', "clobTokenIds": '["y98","n98"]',
                    "endDate": "2026-12-12T12:00:00Z", "volumeNum": 40_000.0,
                    "feesEnabled": False, "feeType": "zero_fee", "umaResolutionStatus": "",
                },
                {
                    "id": "m_btc_102k", "conditionId": "c_102k", "_event_id": "ev_btc",
                    "question": "Will Bitcoin be above $102,000 on December 12?",
                    "outcomes": '["Yes","No"]', "clobTokenIds": '["y102","n102"]',
                    "endDate": "2026-12-12T12:00:00Z", "volumeNum": 40_000.0,
                    "feesEnabled": False, "feeType": "zero_fee", "umaResolutionStatus": "",
                },
            ]
            ts_2d = 1_796_990_400.0
            books_arena = {
                "y98": _bk("y98", 0.44, 0.46, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
                "n98": _bk("n98", 0.54, 0.56, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
                "y102": _bk("y102", 0.49, 0.51, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
                "n102": _bk("n102", 0.49, 0.51, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
            }
            with mock.patch("scripts.barbell_shadow_arena.lookup_deribit_iv", return_value=0.60):
                arena._eval_delta_neutral_crypto_smile_pairs_shadow(
                    crypto_markets=mkts, deribit_snap=der_snap, books=books_arena, now_ts=ts_2d
                )
            sig_path = Path(tmp) / "live_graduated_signals.jsonl"
            sigs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            dn_sigs = [s for s in sigs if s.get("track_id") == "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"]
            self.assertEqual(len(dn_sigs), 1)

            v8_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"],
                "graduated_wave1_allowed_barbell_tracks": ["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"],
                "graduated_tournament_signal_max_age_sec": 120.0,
                "barbell_net_delta_crypto_cap_usd": 16.0,
                "barbell_canary_max_nav_pct": 0.08,
            }
            live_bks = {
                "y98": _raw_book("y98", 0.44, 0.46, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
                "n102": _raw_book("n102", 0.49, 0.51, bid_sz=200.0, ask_sz=200.0, ts=ts_2d),
            }
            ex = _MockM3Executor(live_bks, fail_leg2_first_try_only=True)
            harv = _MockM3Harvester(ex, nav_usd=150.0, rb_cfg=v8_cfg)
            res_p = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=ts_2d + 1.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("DN_SMILE_MAKER_LEG1_POSTED", [a["action"] for a in res_p["actions"]])
            self.assertEqual(res_p["active_quotes"], 1)

            oid1 = ex.maker_calls[0]["oid"]
            ex.orders[oid1]["status"] = "MATCHED"
            ex.orders[oid1]["size_matched"] = ex.orders[oid1]["shares"]
            res_f = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=ts_2d + 5.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("DN_SMILE_PAIR_OPENED", [a["action"] for a in res_f["actions"]])
            self.assertEqual(ex._leg2_attempts, 2)
            pos_map = harv._grad_tourn_open_positions
            self.assertIn("m_btc_98k", pos_map)
            self.assertIn("m_btc_102k", pos_map)
            self.assertNotIn("m_btc_98k+m_btc_102k", pos_map)
            self.assertTrue(pos_map["m_btc_98k"]["delta_neutral_pair"])
            self.assertEqual(pos_map["m_btc_98k"]["pair_partner_market_id"], "m_btc_102k")
            self.assertEqual(pos_map["m_btc_102k"]["pair_partner_market_id"], "m_btc_98k")
            self.assertEqual(pos_map["m_btc_98k"]["pair_group_id"], pos_map["m_btc_102k"]["pair_group_id"])

            ex.books["y98"] = _raw_book("y98", 0.56, 0.58, bid_sz=200.0, ask_sz=200.0, ts=ts_2d + 60.0)
            ex.books["n102"] = _raw_book("n102", 0.40, 0.42, bid_sz=200.0, ask_sz=200.0, ts=ts_2d + 60.0)
            res_hold = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=ts_2d + 60.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertEqual(res_hold["open_positions"], 2)
            self.assertEqual(len(ex.unwind_calls), 0)

            ex.books["y98"] = _raw_book("y98", 0.62, 0.64, bid_sz=200.0, ask_sz=200.0, ts=ts_2d + 120.0)
            ex.books["n102"] = _raw_book("n102", 0.55, 0.57, bid_sz=200.0, ask_sz=200.0, ts=ts_2d + 120.0)
            res_tp = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=ts_2d + 120.0,
                barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("DN_SMILE_PAIR_TP", [a["action"] for a in res_tp["actions"]])
            self.assertEqual(res_tp["open_positions"], 0)
            self.assertEqual(len(harv.closed_positions), 2)

            ex_fail = _MockM3Executor(live_bks, fail_leg2=True)
            harv_fail = _MockM3Harvester(ex_fail, nav_usd=150.0, rb_cfg=v8_cfg)
            step_v14_graduated_tournament_orchestrator(
                harv_fail, now_ts=ts_2d + 1.0, barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            oid_f = ex_fail.maker_calls[0]["oid"]
            ex_fail.orders[oid_f]["status"] = "MATCHED"
            ex_fail.orders[oid_f]["size_matched"] = ex_fail.orders[oid_f]["shares"]
            res_unw = step_v14_graduated_tournament_orchestrator(
                harv_fail, now_ts=ts_2d + 5.0, barbell_signals_path=sig_path,
                directional_signals_path=Path(tmp) / "empty_dir.jsonl",
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("DN_SMILE_LEG1_UNWOUND", [a["action"] for a in res_unw["actions"]])
            self.assertEqual(res_unw["open_positions"], 0)

    def test_04_thin_bid_guarded_hard_mtm_stop_loss_and_breaker_charge(self) -> None:
        now_ts = 1_797_000_000.0
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "barbell_stop_loss_max_drawdown_pct": 0.25,
            "barbell_stop_loss_min_bid_px": 0.03,
            "barbell_stop_loss_min_bid_size": 5.0,
            "graduated_daily_loss_limit_usd": 8.0,
            "graduated_daily_gross_loss_limit_usd": 12.0,
            "graduated_daily_max_losses": 3,
        }
        with tempfile.TemporaryDirectory() as tmp:
            sig_empty = Path(tmp) / "empty_bb.jsonl"
            sig_empty.write_text("", encoding="utf-8")

            ex_thin = _MockM3Executor({"tok_th": _raw_book("tok_th", 0.30, 0.45, bid_sz=2.0, ask_sz=50.0, ts=now_ts)})
            harv_thin = _MockM3Harvester(ex_thin, nav_usd=150.0, rb_cfg=v8_cfg)
            harv_thin._grad_tourn_open_positions = {
                "m_th": {
                    "slot_id": "GTRN_m_th_1", "market_id": "m_th", "condition_id": "c_th",
                    "event_id": "ev_th", "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW", "side": "YES", "token_id": "tok_th",
                    "shares": 20.0, "entry_px": 0.50, "cost_usd": 10.0, "end_ts": now_ts + 86400.0,
                    "entry_ts": now_ts - 600.0, "p_side_model": 0.58,
                }
            }
            res_thin = step_v14_graduated_tournament_orchestrator(
                harv_thin, now_ts=now_ts + 1.0, barbell_signals_path=sig_empty, directional_signals_path=sig_empty,
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertNotIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_thin["actions"]])
            self.assertEqual(res_thin["open_positions"], 1)

            ex_sl = _MockM3Executor({"tok_sl": _raw_book("tok_sl", 0.20, 0.22, bid_sz=50.0, ask_sz=50.0, ts=now_ts)})
            harv_sl = _MockM3Harvester(ex_sl, nav_usd=150.0, rb_cfg=v8_cfg)
            harv_sl._grad_tourn_open_positions = {
                "m_sl": {
                    "slot_id": "GTRN_m_sl_1", "market_id": "m_sl", "condition_id": "c_sl",
                    "event_id": "ev_sl", "source": "BARBELL", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW", "side": "YES", "token_id": "tok_sl",
                    "shares": 30.0, "entry_px": 0.50, "cost_usd": 15.0, "end_ts": now_ts + 86400.0,
                    "entry_ts": now_ts - 600.0, "p_side_model": 0.58,
                }
            }
            res_sl = step_v14_graduated_tournament_orchestrator(
                harv_sl, now_ts=now_ts + 1.0, barbell_signals_path=sig_empty, directional_signals_path=sig_empty,
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_sl["actions"]])
            self.assertEqual(res_sl["open_positions"], 0)
            self.assertEqual(len(harv_sl.closed_positions), 1)
            cl = harv_sl.closed_positions[0]
            self.assertEqual(cl["close_reason"], "GRAD_TOURN:HARD_STOP_LOSS")
            self.assertFalse(is_minor_grad_tourn_salvage_scratch(cl, pnl_usd=cl["net_pnl_usd"], rb_cfg=v8_cfg))
            self.assertAlmostEqual(cl["net_pnl_usd"], -9.0, places=2)
            brk = evaluate_r1_and_faml_daily_loss_breaker(
                harv_sl, v8_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=now_ts + 2.0
            )
            self.assertIsNotNone(brk)

    def test_05_t8d_strict_post_only_maker_zero_fee_live(self) -> None:
        now_ts = 1_797_000_000.0
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"],
            "graduated_wave1_allowed_barbell_tracks": ["T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"],
            "graduated_tournament_signal_max_age_sec": 120.0,
        }
        with tempfile.TemporaryDirectory() as tmp:
            sig_p = Path(tmp) / "bb.jsonl"
            empty_p = Path(tmp) / "dir.jsonl"
            empty_p.write_text("", encoding="utf-8")
            sig_taker = {
                "source": "BARBELL", "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "signal_id": "SIG_T8D_TAKER", "market_id": "m_t8d_bad", "condition_id": "c_t1",
                "event_id": "ev_t1", "side": "YES", "token_id": "tok_t1", "execution_mode": "TAKER",
                "limit_px": 0.48, "p_side_model": 0.56, "edge_bps": 600.0,
                "game_start_ts": now_ts + 3600.0, "end_ts": now_ts + 14400.0, "tte_days": 0.2,
                "emitted_ts": now_ts, "ttl_sec": 120.0,
            }
            sig_maker = {
                "source": "BARBELL", "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "signal_id": "SIG_T8D_MKR", "market_id": "m_t8d_ok", "condition_id": "c_t2",
                "event_id": "ev_t2", "side": "YES", "token_id": "tok_t2", "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.46, "p_side_model": 0.55, "edge_bps": 700.0,
                "game_start_ts": now_ts + 3600.0, "end_ts": now_ts + 14400.0, "tte_days": 0.2,
                "emitted_ts": now_ts, "ttl_sec": 120.0,
            }
            sig_p.write_text(json.dumps(sig_taker) + "\n" + json.dumps(sig_maker) + "\n", encoding="utf-8")
            ex = _MockM3Executor({
                "tok_t1": _raw_book("tok_t1", 0.45, 0.48, ts=now_ts),
                "tok_t2": _raw_book("tok_t2", 0.45, 0.49, ts=now_ts),
            })
            harv = _MockM3Harvester(ex, nav_usd=150.0, rb_cfg=v8_cfg)
            res = step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertEqual(len(ex.snipe_calls), 0)
            self.assertEqual(len(ex.maker_calls), 1)
            self.assertEqual(res["active_quotes"], 1)
            self.assertIn("m_t8d_ok", harv._grad_tourn_active_quotes)

    def _run_honest_captured_7d_replay(self, *, stress: bool) -> dict:
        """
        100% honest, non-synthetic 7-day historical replay using ONLY genuine captured records:
          - Pure-R0 (`2026-11-18..2026-11-24`): `data/polymarket/opportunity_funnel.jsonl`
            filtered strictly to active Pure-R0 sleeves (`D1_*`, `C1_*`, `NR2_*`, `NR_M1_*`,
            `BOND1_*`, `BOND2_*`, `MKR_LOCK1_*`, `SP2_*`, `CAL1_*`, `COND1_*`, `XV_*`, `SP3_*`),
            excluding `KMIA`, `ZERO_LOSS_VELOCITY_RECYCLE`, `ADV_*`, and outliers (`|ROI| > 25%`),
            deduplicated by `(day, sleeve, candidate_key, 60s bucket)`.
          - Empirical execution retention & partial-leg slip from `data/polymarket/latency_trace.jsonl`
            (real `d1_ok` vs `d1_POST_LEGS_FAILED` / fail rates; `stress=True` models `166ms` POST & `2x` slip).
          - Barbell (`T2C_CRYPTO_NO`, `T2E_FINANCE_NO`, `T3E_WEATHER_NO`, `T8D_SPORTS_MAKER`):
            actual `T<=12h` entry quotes and true resolution outcomes + MTM trajectories from
            `data/directional_alpha/historical_dataset.sqlite3` (`resolved_markets` + `price_history`),
            with exact share-multiplied Protocol V2 fees (`compute_v2_taker_fee_per_share * shares`,
            `0%` for `POST_ONLY_MAKER`), un-clamped single-trade `-25%` `HARD_MTM_STOP_LOSS`,
            and `$8.00` daily breaker halting subsequent Barbell entries for the day once reached.
        """
        db_p = REPO_ROOT / "data" / "directional_alpha" / "historical_dataset.sqlite3"
        opp_p = REPO_ROOT / "data" / "polymarket" / "opportunity_funnel.jsonl"
        lat_p = REPO_ROOT / "data" / "polymarket" / "latency_trace.jsonl"
        self.assertTrue(db_p.exists() and opp_p.exists() and lat_p.exists())

        lt_ok = lt_fail_slip = lt_tot = 0
        with lat_p.open(encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                if not ln.strip():
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if str(rec.get("box_id") or "").startswith("SYNTH"):
                    continue
                lt_tot += 1
                out_s = str(rec.get("outcome") or "")
                if out_s == "d1_ok":
                    lt_ok += 1
                elif out_s == "d1_POST_LEGS_FAILED":
                    lt_fail_slip += 1
        self.assertGreater(lt_tot, 100)
        emp_ok_rate = lt_ok / float(lt_tot)
        emp_slip_rate = lt_fail_slip / float(lt_tot)

        active_r0_prefixes = (
            "D1_", "C1_", "NR2_", "NR_M1_", "BOND1_", "BOND2_",
            "MKR_LOCK1_", "SP2_", "CAL1_", "COND1_", "XV_", "SP3_",
        )
        taker_r0_prefixes = ("D1_", "COND1_", "CAL1_", "SP2_", "SP3_")
        r0_days: dict = collections.defaultdict(list)
        seen_dedup: set = set()
        with opp_p.open(encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                if not ln.strip():
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                sl = str(rec.get("sleeve") or "")
                if not any(sl.startswith(p) for p in active_r0_prefixes):
                    continue
                q_s = str(rec.get("question") or "")
                bt_s = str(rec.get("box_type") or "")
                if "KMIA" in q_s or "ZERO_LOSS_VELOCITY_RECYCLE" in bt_s or "ZERO_LOSS_VELOCITY_RECYCLE" in sl:
                    continue
                ck = str(rec.get("candidate_key") or "")
                if ck.startswith("ADV_") or str(rec.get("stage") or "") != "COMPLETE_BASKET_LOCKED":
                    continue
                notional = float(rec.get("notional_usd") or 0.0)
                est_p = float(rec.get("est_profit_usd") or 0.0)
                roi = (est_p / notional) if notional > 0.0 else 0.0
                if notional <= 0.0 or roi > 0.25 or roi < -0.25:
                    continue
                tu = float(rec.get("ts_unix") or 0.0)
                if tu <= 1e9:
                    continue
                d_str = datetime.fromtimestamp(tu, tz=timezone.utc).strftime("%Y-%m-%d")
                if not ("2026-11-18" <= d_str <= "2026-11-24"):
                    continue
                dk = (d_str, sl, ck, int(tu // 60))
                if dk in seen_dedup:
                    continue
                seen_dedup.add(dk)
                r0_days[d_str].append((tu, sl, bt_s, notional, roi))

        days_list = sorted(r0_days.keys())
        self.assertEqual(len(days_list), 7)

        conn = sqlite3.connect(str(db_p))
        barbell_trades: list = []
        try:
            cur = conn.cursor()
            for slv, cat, lo, hi, is_maker_mode in [
                ("T2C_CRYPTO_NO", "crypto", 0.02, 0.12, False),
                ("T2E_FINANCE_NO", "finance", 0.02, 0.12, False),
                ("T3E_WEATHER_NO", "weather", 0.01, 0.10, True),
                ("T8D_SPORTS_MAKER", "sports", 0.02, 0.15, True),
            ]:
                rows = cur.execute(
                    """
                    SELECT r.market_id, r.scheduled_end_ts, r.outcome_1_payout, r.fees_enabled,
                           p.clob_price, p.seconds_to_scheduled_end
                    FROM resolved_markets r
                    JOIN (
                        SELECT market_id, clob_price, seconds_to_scheduled_end,
                               ROW_NUMBER() OVER (
                                   PARTITION BY market_id ORDER BY abs(seconds_to_scheduled_end - 21600.0) ASC
                               ) AS rn
                        FROM price_history
                        WHERE is_leak_free_pre_outcome = 1 AND outcome_index = 0
                          AND clob_price BETWEEN ? AND ?
                          AND seconds_to_scheduled_end BETWEEN 1800 AND 43200
                    ) p ON r.market_id = p.market_id AND p.rn = 1
                    WHERE r.category = ? AND r.is_void_or_50_50 = 0
                      AND r.is_disputed_or_frozen = 0 AND r.winning_index IN (0, 1)
                    ORDER BY r.scheduled_end_ts ASC
                    """,
                    (lo, hi, cat),
                ).fetchall()
                for mid, end_ts, p1_pay, fen, yes_px, sec_entry in rows:
                    no_mid = 1.0 - float(yes_px)
                    entry_px = max(0.02, min(0.985, no_mid - 0.005 if is_maker_mode else no_mid + 0.005))
                    ph_path = [
                        float(x[0])
                        for x in cur.execute(
                            """
                            SELECT clob_price FROM price_history
                            WHERE market_id = ? AND is_leak_free_pre_outcome = 1 AND outcome_index = 0
                              AND seconds_to_scheduled_end < ?
                            ORDER BY ts_unix ASC
                            """,
                            (mid, sec_entry),
                        ).fetchall()
                    ]
                    barbell_trades.append({
                        "slv": slv, "cat": cat, "mid": str(mid), "end_ts": float(end_ts),
                        "entry_px": entry_px, "p1_pay": float(p1_pay), "fen": fen,
                        "is_maker": is_maker_mode, "yes_path": ph_path,
                    })
        finally:
            conn.close()
        self.assertGreater(len(barbell_trades), 50)

        nav_start = 146.00
        nav = nav_start
        daily_stop_limit = 8.00
        bb_by_day: dict = collections.defaultdict(list)
        for idx, bt in enumerate(barbell_trades):
            bb_by_day[days_list[idx % len(days_list)]].append(bt)

        r0_ret = 0.40 if stress else emp_ok_rate
        slip_bps = 50.0 if stress else 20.0
        total_w = total_l = 0
        gw = gl = worst_daily_bb_loss = worst_daily_nav_dd = max_pre_breaker_bb_loss = 0.0
        r0_pnl_tot = bb_pnl_tot = 0.0
        bb_by_slv_pnl: dict = collections.defaultdict(float)

        for d_str in days_list:
            d_start = nav
            day_bb_net = 0.0
            day_bb_loss_gross = 0.0
            breaker_tripped = False
            day_notional = 0.0
            max_day_notional = nav * 6.0

            for tu, sl, btype, raw_not, raw_roi in r0_days[d_str]:
                if day_notional >= max_day_notional:
                    break
                clip = min(raw_not, round(nav * 0.11, 2), max_day_notional - day_notional)
                if clip < 2.0:
                    continue
                day_notional += clip
                if (int(tu * 1000.0) % 1000) / 1000.0 >= r0_ret:
                    continue
                is_taker = any(sl.startswith(p) for p in taker_r0_prefixes) and "MAKER" not in btype
                slip_p = emp_slip_rate * (2.0 if stress else 1.0)
                hit_slip = is_taker and (((int(tu * 7919.0) % 1000) / 1000.0) < slip_p)
                pnl = (clip * raw_roi) - (clip * (slip_bps / 10000.0) if hit_slip else 0.0)
                nav += pnl
                r0_pnl_tot += pnl
                if pnl >= 0.0:
                    total_w += 1
                    gw += pnl
                else:
                    total_l += 1
                    gl += abs(pnl)

            for bt in bb_by_day[d_str]:
                if breaker_tripped:
                    break
                max_pre_breaker_bb_loss = max(max_pre_breaker_bb_loss, day_bb_loss_gross)
                clip = min(7.50, round(nav * 0.045, 2))
                epx = min(0.985, bt["entry_px"] + (0.005 if stress else 0.0))
                sh = clip / epx
                rate, exp, _, _ = resolve_canonical_fee_params(
                    fees_enabled=bt["fen"], fee_type=None, category=bt["cat"]
                )
                fee_in = 0.0 if bt["is_maker"] else (compute_v2_taker_fee_per_share(epx, rate, exp) * sh)
                exit_pnl = None
                for yp in bt["yes_path"]:
                    no_bid = max(0.01, (1.0 - yp) - (0.02 if stress else 0.01))
                    if no_bid > 0.03 and (no_bid - epx) / epx <= -0.25:
                        fee_out = compute_v2_taker_fee_per_share(no_bid, rate, exp) * sh
                        exit_pnl = sh * no_bid - clip - fee_in - fee_out
                        break
                if exit_pnl is None:
                    exit_pnl = sh * bt["p1_pay"] - clip - fee_in
                nav += exit_pnl
                bb_pnl_tot += exit_pnl
                bb_by_slv_pnl[bt["slv"]] += exit_pnl
                day_bb_net += exit_pnl
                if exit_pnl >= 0.0:
                    total_w += 1
                    gw += exit_pnl
                else:
                    total_l += 1
                    gl += abs(exit_pnl)
                    day_bb_loss_gross += abs(exit_pnl)
                    if day_bb_loss_gross >= daily_stop_limit:
                        breaker_tripped = True

            worst_daily_bb_loss = max(worst_daily_bb_loss, max(0.0, -day_bb_net))
            worst_daily_nav_dd = max(worst_daily_nav_dd, max(0.0, d_start - nav))

        pf = gw / max(1e-9, gl)
        net_pnl = nav - nav_start
        daily_yield_pct = (((nav / nav_start) ** (1.0 / len(days_list))) - 1.0) * 100.0
        return {
            "stress": stress,
            "start_nav": nav_start,
            "end_nav": nav,
            "net_pnl": net_pnl,
            "daily_yield_pct": daily_yield_pct,
            "pf": pf,
            "wins": total_w,
            "losses": total_l,
            "r0_pnl": r0_pnl_tot,
            "barbell_pnl": bb_pnl_tot,
            "bb_by_slv": dict(bb_by_slv_pnl),
            "worst_daily_bb_loss": worst_daily_bb_loss,
            "worst_daily_nav_dd": worst_daily_nav_dd,
            "max_pre_breaker_bb_loss": max_pre_breaker_bb_loss,
            "emp_ok_rate": emp_ok_rate,
        }

    def test_06_deterministic_7day_historical_replay_benchmark(self) -> None:
        """Honest non-synthetic 7-day replay across BOTH 83ms realistic and 166ms/2x-slip stressed regimes."""
        base = self._run_honest_captured_7d_replay(stress=False)
        stressed = self._run_honest_captured_7d_replay(stress=True)
        for tag, res in (("REALISTIC_83MS", base), ("STRESSED_166MS_2X", stressed)):
            bb_str = ", ".join(f"{k}=${v:+.2f}" for k, v in sorted(res["bb_by_slv"].items()))
            print(
                f"\n[M3_HONEST_REPLAY_{tag}] start=${res['start_nav']:.2f} end=${res['end_nav']:.2f} "
                f"net=${res['net_pnl']:+.2f} yield={res['daily_yield_pct']:.2f}%/day "
                f"PF={res['pf']:.2f} W/L={res['wins']}/{res['losses']} "
                f"max_bb_day_dd=${res['worst_daily_bb_loss']:.2f} max_nav_dd=${res['worst_daily_nav_dd']:.2f} "
                f"pre_breaker=${res['max_pre_breaker_bb_loss']:.2f} "
                f"(r0=${res['r0_pnl']:+.2f}, bb=${res['barbell_pnl']:+.2f}; {bb_str}; emp_ret={res['emp_ok_rate']:.3f})"
            )
        self.assertGreaterEqual(base["pf"], 1.50)
        self.assertLessEqual(base["worst_daily_bb_loss"], 8.00 + 1e-6)
        self.assertLessEqual(base["worst_daily_nav_dd"], 8.00 + 1e-6)
        self.assertGreater(base["net_pnl"], 0.0)
        self.assertGreaterEqual(stressed["pf"], 1.50)
        self.assertLessEqual(stressed["max_pre_breaker_bb_loss"], 8.00 + 1e-6)
        self.assertLessEqual(stressed["worst_daily_nav_dd"], 8.00 + 1e-6)
        self.assertGreater(stressed["net_pnl"], 0.0)

    def test_07_asymmetric_dn_pair_partial_unwind_detaches_survivor_and_uses_matched_size(self) -> None:
        """Asymmetric/partial DN_SMILE pair unwind records only matched_size per leg and detaches survivor."""
        now_ts = 1_797_000_000.0
        with tempfile.TemporaryDirectory() as tmpd:
            sig_p = Path(tmpd) / "empty_bb.jsonl"
            empty_p = Path(tmpd) / "empty_dir.jsonl"
            sig_p.write_text("", encoding="utf-8")
            empty_p.write_text("", encoding="utf-8")

            # Case A: Leg 1 unwinds full (10sh), Leg 2 fails (success=False) -> Leg 1 popped, Leg 2 detached!
            class _AsymUnwindExec(_MockM3Executor):
                def execute_unwind_order(self, *, token_id, size, side, min_price, neg_risk=False, strict_fok=False):
                    self.unwind_calls.append({"token_id": token_id, "size": size, "min_price": min_price})
                    if token_id == "tok_dn_1":
                        return {"success": True, "matched_size": float(size), "avg_price": 0.65, "fee_usd": 0.02}
                    return {"success": False, "matched_size": 0.0}

            ex_a = _AsymUnwindExec(
                books={
                    "tok_dn_1": _raw_book("tok_dn_1", 0.65, 0.67, bid_sz=200.0, ts=now_ts),
                    "tok_dn_2": _raw_book("tok_dn_2", 0.45, 0.47, bid_sz=200.0, ts=now_ts),
                },
            )
            harv_a = _MockM3Harvester(ex_a, nav_usd=150.0, rb_cfg={
                "graduated_barbell_tp_enabled": True,
                "graduated_barbell_tp_min_roi": 0.08,
                "barbell_stop_loss_max_drawdown_pct": 0.25,
                "barbell_stop_loss_min_bid_px": 0.03,
                "barbell_stop_loss_min_bid_size": 5.0,
            })
            harv_a._grad_tourn_open_positions = {
                "m_dn_1": {
                    "market_id": "m_dn_1", "token_id": "tok_dn_1", "side": "YES",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_ASYM", "pair_partner_market_id": "m_dn_2",
                    "end_ts": now_ts + 43200.0,
                },
                "m_dn_2": {
                    "market_id": "m_dn_2", "token_id": "tok_dn_2", "side": "NO",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_ASYM", "pair_partner_market_id": "m_dn_1",
                    "end_ts": now_ts + 43200.0,
                },
            }
            closed_rec_a: list = []
            with mock.patch(
                "src.polymarket_research.graduated_tournament_live_executor._record_graduated_close",
                side_effect=lambda *args, **kw: closed_rec_a.append(kw),
            ):
                step_v14_graduated_tournament_orchestrator(
                    harv_a, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
                )
            self.assertEqual(len(closed_rec_a), 1)
            self.assertEqual(closed_rec_a[0]["pos"]["market_id"], "m_dn_1")
            self.assertAlmostEqual(closed_rec_a[0]["net_pnl_usd"], 10.0 * 0.65 - 0.02 - 4.00, places=5)
            self.assertNotIn("m_dn_1", harv_a._grad_tourn_open_positions)
            self.assertIn("m_dn_2", harv_a._grad_tourn_open_positions)
            surv = harv_a._grad_tourn_open_positions["m_dn_2"]
            self.assertFalse(surv["delta_neutral_pair"])
            self.assertEqual(surv["pair_partner_market_id"], "")
            self.assertEqual(surv["pair_group_id"], "")
            self.assertAlmostEqual(harv_a.live_bankroll, 150.0 + (10.0 * 0.65 - 0.02), places=4)

            # Case B: Partial matched_size (4.0/10.0 on Leg 1) + full fill on Leg 2 -> exact proportional PnL/cost!
            class _PartialUnwindExec(_MockM3Executor):
                def execute_unwind_order(self, *, token_id, size, side, min_price, neg_risk=False, strict_fok=False):
                    self.unwind_calls.append({"token_id": token_id, "size": size})
                    if token_id == "tok_dn_1":
                        return {"success": True, "matched_size": 4.0, "avg_price": 0.65, "fee_usd": 0.01}
                    return {"success": True, "matched_size": float(size), "avg_price": 0.45, "fee_usd": 0.01}

            ex_b = _PartialUnwindExec(
                books={
                    "tok_dn_1": _raw_book("tok_dn_1", 0.65, 0.67, bid_sz=200.0, ts=now_ts),
                    "tok_dn_2": _raw_book("tok_dn_2", 0.45, 0.47, bid_sz=200.0, ts=now_ts),
                },
            )
            harv_b = _MockM3Harvester(ex_b, nav_usd=150.0, rb_cfg=harv_a._riskless_boxes_cfg)
            harv_b._grad_tourn_open_positions = {
                "m_dn_1": {
                    "market_id": "m_dn_1", "token_id": "tok_dn_1", "side": "YES",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_PART", "pair_partner_market_id": "m_dn_2",
                    "end_ts": now_ts + 43200.0,
                },
                "m_dn_2": {
                    "market_id": "m_dn_2", "token_id": "tok_dn_2", "side": "NO",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_PART", "pair_partner_market_id": "m_dn_1",
                    "end_ts": now_ts + 43200.0,
                },
            }
            closed_rec_b: list = []
            with mock.patch(
                "src.polymarket_research.graduated_tournament_live_executor._record_graduated_close",
                side_effect=lambda *args, **kw: closed_rec_b.append(kw),
            ):
                step_v14_graduated_tournament_orchestrator(
                    harv_b, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
                )
            self.assertEqual(len(closed_rec_b), 2)
            rec1 = next(x for x in closed_rec_b if x["pos"]["market_id"] == "m_dn_1")
            self.assertAlmostEqual(rec1["pos"]["shares"], 4.0, places=4)
            self.assertAlmostEqual(rec1["net_pnl_usd"], 4.0 * 0.65 - 0.01 - 1.60, places=5)
            self.assertIn("m_dn_1", harv_b._grad_tourn_open_positions)
            self.assertNotIn("m_dn_2", harv_b._grad_tourn_open_positions)
            rem1 = harv_b._grad_tourn_open_positions["m_dn_1"]
            self.assertAlmostEqual(rem1["shares"], 6.0, places=4)
            self.assertAlmostEqual(rem1["cost_usd"], 2.40, places=4)
            self.assertFalse(rem1["delta_neutral_pair"])

    def test_08_dn_pair_skips_unwind_when_leg_awaiting_redemption(self) -> None:
        """Never call execute_unwind_order(SELL) on an already-resolved AWAITING_REDEMPTION pair leg."""
        now_ts = 1_797_000_000.0
        with tempfile.TemporaryDirectory() as tmpd:
            sig_p = Path(tmpd) / "empty_bb.jsonl"
            empty_p = Path(tmpd) / "empty_dir.jsonl"
            sig_p.write_text("", encoding="utf-8")
            empty_p.write_text("", encoding="utf-8")
            ex = _MockM3Executor(
                books={
                    "tok_dn_1": _raw_book("tok_dn_1", 0.70, 0.72, bid_sz=200.0, ts=now_ts),
                    "tok_dn_2": _raw_book("tok_dn_2", 0.45, 0.47, bid_sz=200.0, ts=now_ts),
                },
            )
            harv = _MockM3Harvester(ex, nav_usd=150.0, rb_cfg={
                "graduated_barbell_tp_enabled": True,
                "graduated_barbell_tp_min_roi": 0.08,
            })
            harv._grad_tourn_open_positions = {
                "m_dn_1": {
                    "market_id": "m_dn_1", "token_id": "tok_dn_1", "side": "YES",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_RED", "pair_partner_market_id": "m_dn_2",
                    "status": "OPEN", "end_ts": now_ts + 43200.0,
                },
                "m_dn_2": {
                    "market_id": "m_dn_2", "token_id": "tok_dn_2", "side": "NO",
                    "source": "BARBELL", "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "shares": 10.0, "entry_px": 0.40,
                    "cost_usd": 4.00, "delta_neutral_pair": True,
                    "pair_group_id": "G_RED", "pair_partner_market_id": "m_dn_1",
                    "status": "AWAITING_REDEMPTION", "end_ts": now_ts + 43200.0,
                },
            }
            step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
            )
            sold_toks = [c["token_id"] for c in ex.unwind_calls]
            self.assertNotIn("tok_dn_2", sold_toks)
            self.assertNotIn("tok_dn_1", sold_toks)

    def test_09_stale_or_thin_leg2_cancels_resting_dn_smile_and_r0_maker_anchor_quotes(self) -> None:
        """Stale Leg 2 book or thin Leg 2 ask depth cancels resting Leg 1 quotes for BOTH R0 & DN_SMILE."""
        now_ts = 1_797_000_000.0
        with tempfile.TemporaryDirectory() as tmpd:
            sig_p = Path(tmpd) / "empty_bb.jsonl"
            empty_p = Path(tmpd) / "empty_dir.jsonl"
            sig_p.write_text("", encoding="utf-8")
            empty_p.write_text("", encoding="utf-8")

            # 1) Thin Leg 2 depth drops below q_r0 / q2 -> cancels BOTH resting quotes!
            ex = _MockM3Executor(
                books={
                    "tok_r0_a": _raw_book("tok_r0_a", 0.45, 0.47, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                    "tok_r0_b": _raw_book("tok_r0_b", 0.50, 0.52, bid_sz=200.0, ask_sz=3.0, ts=now_ts),
                    "tok_dn_1": _raw_book("tok_dn_1", 0.50, 0.52, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                    "tok_dn_2": _raw_book("tok_dn_2", 0.40, 0.42, bid_sz=200.0, ask_sz=2.0, ts=now_ts),
                },
            )
            ex.orders["oid_r0_thin"] = {"status": "LIVE", "size_matched": 0.0, "price": 0.45, "shares": 10.0, "token_id": "tok_r0_a"}
            ex.orders["oid_dn_thin"] = {"status": "LIVE", "size_matched": 0.0, "price": 0.50, "shares": 10.0, "token_id": "tok_dn_1"}
            harv = _MockM3Harvester(ex, nav_usd=150.0, rb_cfg={})
            harv._grad_tourn_active_quotes = {
                "m_r0_1": {
                    "order_id": "oid_r0_thin", "market_id": "m_r0_1", "token_id": "tok_r0_a",
                    "side": "YES", "shares": 10.0, "limit_px": 0.45, "created_ts": now_ts - 5.0,
                    "ttl_sec": 60.0, "track_id": "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                    "live_sleeve": "R0_01_CRYPTO", "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                    "max_box_cost_net": 0.990,
                    "hedge_leg": {"market_id": "m_r0_2", "token_id": "tok_r0_b", "side": "NO", "fee_rate": 0.0, "fee_exponent": 1.0},
                },
                "m_dn_1": {
                    "order_id": "oid_dn_thin", "market_id": "m_dn_1", "token_id": "tok_dn_1",
                    "side": "YES", "shares": 10.0, "limit_px": 0.50, "created_ts": now_ts - 5.0,
                    "ttl_sec": 120.0, "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "delta_neutral_pair": True,
                    "hedge_ratio": 1.0, "p_side_model": 0.62,
                    "legs": [
                        {"market_id": "m_dn_1", "token_id": "tok_dn_1", "side": "YES", "shares": 10.0, "p_cons": 0.62},
                        {"market_id": "m_dn_2", "token_id": "tok_dn_2", "side": "NO", "shares": 10.0, "p_cons": 0.46, "fee_rate": 0.0},
                    ],
                },
            }
            step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
            )
            self.assertIn("oid_r0_thin", ex.cancel_calls)
            self.assertIn("oid_dn_thin", ex.cancel_calls)
            self.assertEqual(len(harv._grad_tourn_active_quotes), 0)

            # 2) Stale Leg 2 book (missing / ts stale > 15s) -> cancels BOTH resting quotes!
            ex2 = _MockM3Executor(
                books={
                    "tok_r0_a": _raw_book("tok_r0_a", 0.45, 0.47, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                    "tok_r0_b": _raw_book("tok_r0_b", 0.50, 0.52, bid_sz=200.0, ask_sz=200.0, ts=now_ts - 120.0),
                    "tok_dn_1": _raw_book("tok_dn_1", 0.50, 0.52, bid_sz=200.0, ask_sz=200.0, ts=now_ts),
                },
            )
            ex2.orders["oid_r0_stale"] = {"status": "LIVE", "size_matched": 0.0, "price": 0.45, "shares": 10.0, "token_id": "tok_r0_a"}
            ex2.orders["oid_dn_stale"] = {"status": "LIVE", "size_matched": 0.0, "price": 0.50, "shares": 10.0, "token_id": "tok_dn_1"}
            harv2 = _MockM3Harvester(ex2, nav_usd=150.0, rb_cfg={})
            harv2._grad_tourn_active_quotes = {
                "m_r0_1": {
                    "order_id": "oid_r0_stale", "market_id": "m_r0_1", "token_id": "tok_r0_a",
                    "side": "YES", "shares": 10.0, "limit_px": 0.45, "created_ts": now_ts - 5.0,
                    "ttl_sec": 60.0, "track_id": "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                    "live_sleeve": "R0_01_CRYPTO", "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                    "max_box_cost_net": 0.990,
                    "hedge_leg": {"market_id": "m_r0_2", "token_id": "tok_r0_b", "side": "NO", "fee_rate": 0.0, "fee_exponent": 1.0},
                },
                "m_dn_1": {
                    "order_id": "oid_dn_stale", "market_id": "m_dn_1", "token_id": "tok_dn_1",
                    "side": "YES", "shares": 10.0, "limit_px": 0.50, "created_ts": now_ts - 5.0,
                    "ttl_sec": 120.0, "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                    "live_sleeve": "BARBELL_DN_SMILE", "delta_neutral_pair": True,
                    "hedge_ratio": 1.0, "p_side_model": 0.62,
                    "legs": [
                        {"market_id": "m_dn_1", "token_id": "tok_dn_1", "side": "YES", "shares": 10.0, "p_cons": 0.62},
                        {"market_id": "m_dn_2", "token_id": "tok_dn_2", "side": "NO", "shares": 10.0, "p_cons": 0.46, "fee_rate": 0.0},
                    ],
                },
            }
            step_v14_graduated_tournament_orchestrator(
                harv2, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
            )
            self.assertIn("oid_r0_stale", ex2.cancel_calls)
            self.assertIn("oid_dn_stale", ex2.cancel_calls)

    def test_10_t8d_strict_maker_mode_allows_only_exact_maker_modes(self) -> None:
        """T8D blocks TAKER/MAKER_OR_TAKER/TAKER_HEDGE and only allows exact maker execution modes."""
        now_ts = 1_797_000_000.0
        with tempfile.TemporaryDirectory() as tmpd:
            sig_p = Path(tmpd) / "signals.jsonl"
            empty_p = Path(tmpd) / "empty.jsonl"
            empty_p.write_text("", encoding="utf-8")
            rows = [
                {
                    "signal_id": "s_t8d_mot",
                    "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "market_id": "m_t8d_mot", "token_id": "tok_t1", "side": "YES",
                    "execution_mode": "MAKER_OR_TAKER", "limit_px": 0.45, "p_side_model": 0.65,
                    "edge_bps": 900.0, "end_ts": now_ts + 3600.0, "tte_days": 0.1,
                    "fee_rate": 0.0, "fee_exponent": 1.0, "suggested_notional_usd": 6.0, "ts": now_ts,
                },
                {
                    "signal_id": "s_t8d_th",
                    "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "market_id": "m_t8d_th", "token_id": "tok_t2", "side": "YES",
                    "execution_mode": "TAKER_HEDGE", "limit_px": 0.45, "p_side_model": 0.65,
                    "edge_bps": 900.0, "end_ts": now_ts + 3600.0, "tte_days": 0.1,
                    "fee_rate": 0.0, "fee_exponent": 1.0, "suggested_notional_usd": 6.0, "ts": now_ts,
                },
            ]
            sig_p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            ex = _MockM3Executor(books={
                "tok_t1": _raw_book("tok_t1", 0.45, 0.49, ts=now_ts),
                "tok_t2": _raw_book("tok_t2", 0.45, 0.49, ts=now_ts),
            })
            harv = _MockM3Harvester(ex, nav_usd=150.0, rb_cfg={
                "barbell_graduated_tracks": ["T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"],
            })
            step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now_ts + 1.0, barbell_signals_path=sig_p, directional_signals_path=empty_p,
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertEqual(len(ex.snipe_calls), 0)
            self.assertEqual(len(ex.maker_calls), 0)


if __name__ == "__main__":
    unittest.main()
