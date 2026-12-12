"""
PCL-147 Unit & Regression Tests:
  1. `R0_MAKER_ANCHOR_BOX` unwind Stage-2 fresh-book retry + Phase-1 deterministic recovery
     for `GTRN_R0MKRES_*` / `GTRN_R0RESID_*` residuals (including legacy disk migration with
     `hold_to_maturity_lock=True`, near-cost bounded FAK unwind, passive POST_ONLY fallback,
     Leg-2 hedge completion without double-debit, and D-001 disputed-market skip).
  2. `R0_MAKER_ANCHOR_BOX` buried-wall precheck, live-book preference over stale `_override_book`,
     and `r0_no_up_chase` backoff preventing 0.8s `BURIED_2TICKS` chase loops.
  3. `T8D` `ADVERSE_ORACLE_DISAGREE` eliminated across full ~480s arena cycles (`max_age_sec=900s`
     oracle catalog preserving `300s` TP/salvage freshness), post-snap/post-fee veto re-check,
     and Phase-2 oracle-disagree backoff.
  4. `ZEROFEE1_C1_COMPLETE_SET` unblock + thin-tail `< $0.25` 2.0x FOK depth guard + two-stage
     zero-scratch-first partial-safe C1 unwind + single `MAKER_POSTED` funnel recording.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402

import src.polymarket_research.graduated_tournament_live_executor as gtle  # noqa: E402
import src.polymarket_research.polymarket_live_harvester as harv_mod  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    enforce_elastic_c1_live_depth_walk,
)


def _bk(bids: list, asks: list, tk: float = 0.01) -> L2BookSnapshot:
    return L2BookSnapshot(token_id="T", bids=bids, asks=asks, ts=1_797_042_000.0, tick_size=tk)


class _DummyR0Exec:
    def __init__(self, books: dict | None = None, *, live_auth: bool = False) -> None:
        self.is_authenticated = live_auth
        self.dry_run = not live_auth
        self.books = dict(books or {})
        self.unwind_calls: list = []
        self.exit_maker_calls: list = []
        self.entry_posts: list = []
        self.snipe_calls: list = []
        self.canceled: list = []
        self.released: list = []
        self.unwind_handler = None
        self.exit_maker_handler = None
        self.snipe_handler = None
        self.order_fills: dict = {}

    def get_market_book(self, token_id: str):
        return self.books.get(str(token_id), {"bids": [], "asks": []})

    def post_maker_entry_order(self, **kwargs):
        self.entry_posts.append(dict(kwargs))
        oid = f"OID_MKR_{len(self.entry_posts)}"
        px = float(kwargs["price"])
        sz = float(kwargs.get("size") or (float(kwargs["notional_usd"]) / px))
        return {"success": True, "orderID": oid, "price": px, "shares": round(sz, 2)}

    def cancel_order(self, oid: str):
        self.canceled.append(str(oid))
        return {"success": True, "canceled": [str(oid)]}

    def get_order_status(self, oid: str):
        return self.order_fills.get(str(oid), {"status": "LIVE", "size_matched": 0.0})

    def release_inventory(self, reservation_id: str = ""):
        self.released.append(str(reservation_id))

    def execute_unwind_order(self, token_id=None, **kwargs):
        kw = dict(kwargs)
        if token_id is not None:
            kw.setdefault("token_id", token_id)
        self.unwind_calls.append(kw)
        if callable(self.unwind_handler):
            return self.unwind_handler(len(self.unwind_calls), kw)
        return {"success": False, "matched_size": 0.0, "retryable": True, "error": "NO_MATCH"}

    def post_maker_exit_order(self, **kwargs):
        self.exit_maker_calls.append(dict(kwargs))
        if callable(self.exit_maker_handler):
            return self.exit_maker_handler(len(self.exit_maker_calls), kwargs)
        return {
            "success": True,
            "orderID": f"OID_EX_{len(self.exit_maker_calls)}",
            "price": float(kwargs["price"]),
            "shares": float(kwargs["size"]),
        }

    def execute_snipe_order(self, **kwargs):
        self.snipe_calls.append(dict(kwargs))
        if callable(self.snipe_handler):
            return self.snipe_handler(len(self.snipe_calls), kwargs)
        return SimpleNamespace(success=False, order_id="", notional_usd=0.0, fee_usd=0.0, size=0.0)


class _DummyHarvester:
    def __init__(self, ex: _DummyR0Exec, *, live_mode: bool = False, bankroll: float = 150.0) -> None:
        self.executor = ex
        self.dry_run = not live_mode
        self.live_bankroll = bankroll
        self._last_known_collateral = bankroll
        self.reconciled_nav_usd = bankroll
        self.total_account_equity = bankroll
        self.active_positions = {}
        self.pending_entry_intents = {}
        self.closed_positions = []
        self.redeemed_tx_hashes = set()
        self._pos_market_ws = None
        self._grad_tourn_active_quotes = {}
        self._grad_tourn_buried_backoff = {}
        self._grad_tourn_oracle_backoff = {}
        self.holistic_governance_cfg = {
            "riskless_boxes": {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": [
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
                ],
                "graduated_wave1_allowed_barbell_tracks": [
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
                ],
                "r0_graduated_max_open_nav_pct": 0.88,
                "r0_graduated_max_open_slots": 24,
                "enable_graduated_early_tp_recycling": True,
                "barbell_canary_max_nav_pct": 0.06,
                "barbell_max_open_nav_pct": 0.50,
            }
        }
        self._riskless_boxes_cfg = dict(self.holistic_governance_cfg["riskless_boxes"])

    def _is_v5_unleashed_active(self) -> bool:
        return True


class TestPCL147Fixes(unittest.TestCase):
    def test_01_r0_maker_unwind_retry_and_legacy_r0mkres_recovery(self) -> None:
        now_f = 1_797_042_200.0
        # Part A: Stage-1 unwind throws FAK 400 -> Stage-2 fresh-book retry succeeds cleanly
        ex_a = _DummyR0Exec(
            books={
                "TOK_1": {"bids": [{"price": "0.70", "size": "40"}], "asks": [{"price": "0.75", "size": "40"}]},
                "TOK_2": {"bids": [{"price": "0.31", "size": "40"}], "asks": [{"price": "0.33", "size": "40"}]},
            }
        )

        def _unw_stage2(call_idx: int, kw: dict):
            if call_idx == 1:
                raise RuntimeError("PolyApiException[status_code=400, no orders found to match with FAK order]")
            return {"success": True, "matched_size": kw["size"], "avg_price": 0.70, "fee_usd": 0.0}

        ex_a.unwind_handler = _unw_stage2
        hv_a = _DummyHarvester(ex_a, bankroll=120.0)
        positions_a: dict = {}
        qr_a = {
            "market_id": "7717673",
            "condition_id": "0x" + "1" * 64,
            "event_id": "1537996",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": "TOK_1",
            "neg_risk": True,
            "hedge_market_id": "7717672",
            "hedge_token_id": "TOK_2",
            "hedge_side": "NO",
            "max_box_cost_net": 0.990,
            "legs": [
                {"market_id": "7717673", "token_id": "TOK_1", "side": "NO", "neg_risk": True},
                {"market_id": "7717672", "token_id": "TOK_2", "side": "NO", "neg_risk": True},
            ],
        }
        act_a = gtle._complete_r0_maker_anchor_fill(
            hv_a,
            ex_a,
            qr=qr_a,
            oid="OID_1",
            fill_sh=15.0,
            fill_px=0.73,
            positions=positions_a,
            get_norm_book_fn=lambda tok, ov=None: (_bk([("0.72", "20")], [("0.74", "20")]) if tok == "TOK_1" else _bk([("0.31", "20")], [("0.33", "20")]), False),
            now_f=now_f,
        )
        self.assertEqual(act_a["action"], "R0_BOX_LEG1_UNWOUND")
        self.assertEqual(len(ex_a.unwind_calls), 2)
        self.assertEqual(positions_a, {})

        # Part B: Legacy GTRN_R0MKRES_7717673 persisted on disk with hold_to_maturity_lock=True recovers on first tick!
        ex_b = _DummyR0Exec(
            books={"TOK_1": {"bids": [{"price": "0.72", "size": "25"}], "asks": [{"price": "0.74", "size": "25"}]}}
        )
        ex_b.unwind_handler = lambda _n, kw: {"success": True, "matched_size": kw["size"], "avg_price": 0.72, "fee_usd": 0.0}
        hv_b = _DummyHarvester(ex_b, bankroll=110.66)
        hv_b.active_positions["GTRN_R0MKRES_7717673_1797040836"] = {
            "slot_id": "GTRN_R0MKRES_7717673_1797040836",
            "trade_id": "GTRN_R0MKRES_7717673_1797040836",
            "box_type": "GRADUATED_TOURNAMENT",
            "market_id": "7717673",
            "condition_id": "0x" + "2" * 64,
            "event_id": "1537996",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": "TOK_1",
            "neg_risk": True,
            "shares": 15.0,
            "entry_px": 0.73,
            "cost_usd": 10.95,
            "notional_usd": 10.95,
            "hold_to_maturity_lock": True,
            "end_ts": now_f + 36000.0,
            "entry_ts": now_f - 120.0,
        }
        res_b = gtle.step_v14_graduated_tournament_orchestrator(
            hv_b, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None
        )
        self.assertTrue(any(a.get("action") == "R0_RESIDUAL_FAK_UNWOUND" and a.get("market_id") == "7717673" for a in res_b["actions"]), res_b["actions"])
        self.assertEqual(len(hv_b.active_positions), 0)
        self.assertAlmostEqual(hv_b.live_bankroll, 110.66 + 10.80, places=3)

        # Part C: Wide bid (>5c below entry) falls back to passive POST_ONLY ask & preserves hold_to_maturity_lock=False
        ex_c = _DummyR0Exec(
            books={"TOK_W": {"bids": [{"price": "0.55", "size": "25"}], "asks": [{"price": "0.75", "size": "25"}]}}
        )
        hv_c = _DummyHarvester(ex_c, bankroll=100.0)
        hv_c.active_positions["GTRN_R0MKRES_7717674_1797040900"] = {
            "slot_id": "GTRN_R0MKRES_7717674_1797040900",
            "box_type": "GRADUATED_TOURNAMENT",
            "market_id": "7717674",
            "condition_id": "0x" + "3" * 64,
            "event_id": "1537996",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": "TOK_W",
            "neg_risk": True,
            "shares": 15.0,
            "entry_px": 0.73,
            "cost_usd": 10.95,
            "notional_usd": 10.95,
            "hold_to_maturity_lock": True,
            "end_ts": now_f + 36000.0,
        }
        res_c = gtle.step_v14_graduated_tournament_orchestrator(
            hv_c, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None
        )
        self.assertTrue(any(a.get("action") == "R0_RESIDUAL_MAKER_POSTED" for a in res_c["actions"]), res_c["actions"])
        self.assertEqual(len(ex_c.unwind_calls), 0)
        self.assertEqual(len(ex_c.exit_maker_calls), 1)
        self.assertAlmostEqual(ex_c.exit_maker_calls[0]["price"], 0.73, places=4)
        mir_c = hv_c.active_positions["GTRN_R0MKRES_7717674_1797040900"]
        self.assertIs(mir_c["hold_to_maturity_lock"], False)
        self.assertEqual(mir_c["exit_order_status"], "R0_RESIDUAL_MAKER_EXIT")

        # Part D: Disputed D-001 residual MUST NOT be unwound or exit-posted
        ex_d = _DummyR0Exec(
            books={"TOK_D": {"bids": [{"price": "0.72", "size": "25"}], "asks": [{"price": "0.74", "size": "25"}]}}
        )
        hv_d = _DummyHarvester(ex_d, bankroll=100.0)
        hv_d.active_positions["GTRN_R0MKRES_7717675_1797040950"] = {
            "slot_id": "GTRN_R0MKRES_7717675_1797040950",
            "box_type": "GRADUATED_TOURNAMENT",
            "market_id": "7717675",
            "condition_id": "0x" + "4" * 64,
            "umaResolutionStatus": "disputed",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": "TOK_D",
            "shares": 15.0,
            "entry_px": 0.73,
            "cost_usd": 10.95,
            "notional_usd": 10.95,
            "end_ts": now_f + 36000.0,
        }
        gtle.step_v14_graduated_tournament_orchestrator(
            hv_d, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: {"umaResolutionStatus": "disputed"}
        )
        self.assertEqual(ex_d.unwind_calls, [])
        self.assertEqual(ex_d.exit_maker_calls, [])

    def test_02_r0_maker_live_book_preference_wall_precheck_and_anti_chase(self) -> None:
        now_f = 1_797_042_300.0
        # Authenticated live executor has fresh WS/REST best_bid=0.86 vs stale _override_book=0.72 -> never posts 0.73!
        ex = _DummyR0Exec(
            books={
                "TOK_A": {"bids": [{"price": "0.86", "size": "30"}], "asks": [{"price": "0.93", "size": "30"}]},
                "TOK_B": {"bids": [{"price": "0.10", "size": "40"}], "asks": [{"price": "0.12", "size": "40"}]},
            },
            live_auth=True,
        )
        hv = _DummyHarvester(ex, live_mode=True, bankroll=150.0)
        sig_stale_ov = {
            "signal_id": "WSR0_R0_39_M7717696_1",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "market_id": "7717696",
            "event_id": "1537996",
            "limit_px": 0.73,
            "max_box_cost_net": 0.990,
            "shares": 15.0,
            "volume24hr": 1000.0,
            "suggested_notional_usd": 15.0,
            "end_ts": now_f + 36000.0,
            "emitted_ts": now_f - 1.0,
            "legs": [
                {
                    "market_id": "7717696", "token_id": "TOK_A", "side": "NO", "neg_risk": True,
                    "limit_px": 0.73, "fee_rate": 0.0,
                    "_override_book": {"bids": [{"price": "0.72", "size": "20"}], "asks": [{"price": "0.93", "size": "20"}]},
                },
                {
                    "market_id": "7717695", "token_id": "TOK_B", "side": "NO", "neg_risk": True,
                    "fee_rate": 0.0,
                    "_override_book": {"bids": [{"price": "0.10", "size": "40"}], "asks": [{"price": "0.12", "size": "40"}]},
                },
            ],
        }
        res_1 = gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f, signals_override=[sig_stale_ov], meta_fetcher=lambda _m: None
        )
        self.assertEqual(len(ex.entry_posts), 1)
        self.assertEqual(ex.entry_posts[0]["target_token"], "NO")
        # Posted at live >= 0.86 (NOT buried stale 0.73 from _override_book)!
        self.assertGreaterEqual(ex.entry_posts[0]["price"], 0.86)
        self.assertTrue(res_1["actions"])
        self.assertEqual(res_1["actions"][0].get("action"), "R0_MAKER_ANCHOR_POSTED")

        # Now test Phase-2 BURIED_2TICKS cancel arms r0_no_up_chase and blocks 0.75 -> 0.76 upward chase!
        ex2 = _DummyR0Exec(
            books={
                "TOK_A": {"bids": [{"price": "0.76", "size": "20"}], "asks": [{"price": "0.93", "size": "30"}]},
                "TOK_B": {"bids": [{"price": "0.10", "size": "40"}], "asks": [{"price": "0.12", "size": "40"}]},
            },
            live_auth=True,
        )
        hv2 = _DummyHarvester(ex2, live_mode=True, bankroll=150.0)
        hv2._grad_tourn_active_quotes["7717696"] = {
            "order_id": "OID_B1", "market_id": "7717696", "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO", "token_id": "TOK_A", "neg_risk": True, "limit_px": 0.73,
            "shares": 15.0, "notional_usd": 10.95, "reserved_usd": 12.75,
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX", "max_box_cost_net": 0.990,
            "hedge_token_id": "TOK_B", "hedge_leg": {"token_id": "TOK_B", "fee_rate": 0.0},
            "quoted_ts": now_f - 0.8, "quote_ttl_sec": 300.0, "end_ts": now_f + 36000.0,
        }
        sig_chase = dict(sig_stale_ov)
        sig_chase["signal_id"] = "WSR0_R0_39_M7717696_2"
        sig_chase["legs"] = [
            {"market_id": "7717696", "token_id": "TOK_A", "side": "NO", "neg_risk": True, "limit_px": 0.75, "fee_rate": 0.0},
            {"market_id": "7717695", "token_id": "TOK_B", "side": "NO", "neg_risk": True, "fee_rate": 0.0},
        ]
        res_chase = gtle.step_v14_graduated_tournament_orchestrator(
            hv2, now_ts=now_f, signals_override=[sig_chase], meta_fetcher=lambda _m: None
        )
        self.assertIn("OID_B1", ex2.canceled)
        self.assertEqual(ex2.entry_posts, [], f"Expected chase blocked during r0_no_up_chase cooldown: {res_chase['actions']}")
        bo_rec = hv2._grad_tourn_buried_backoff.get("7717696:NO") or {}
        self.assertTrue(bo_rec.get("r0_no_up_chase"))

    def test_03_t8d_oracle_disagree_persists_across_480s_arena_cycle_and_post_snap(self) -> None:
        now_f = 1_797_042_400.0
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "barbell_live_fair_probs.json"
            # Written 420s ago (~7m into an 8m arena cycle): T10A says p_yes=0.4929 -> p_no=0.5071 <= 0.51
            fp.write_text(json.dumps({
                "updated_ts": now_f - 420.0,
                "markets_by_track": {
                    "7744562": {
                        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": {"p_yes": 0.4929, "ts": now_f - 420.0},
                        "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": {"p_yes": 0.4244, "ts": now_f - 420.0},
                    }
                },
            }), encoding="utf-8")
            ex = _DummyR0Exec(
                books={"TOK_T8D": {"bids": [{"price": "0.50", "size": "25"}], "asks": [{"price": "0.55", "size": "25"}]}}
            )
            hv = _DummyHarvester(ex, live_mode=False, bankroll=150.0)
            # Raw sig_lim=0.48 would PASS pre-snap against 0.5071, but Phase 3 snaps up to 0.51!
            sig_t8d = {
                "signal_id": "BB_T8D_7744562_NO_1",
                "source": "BARBELL",
                "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "market_id": "7744562",
                "condition_id": "0x" + "5" * 64,
                "event_id": "1544695",
                "side": "NO",
                "token_id": "TOK_T8D",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.48,
                "p_side_model": 0.5756,
                "edge_bps": 956.0,
                "tte_days": 0.25,
                "end_ts": now_f + 14400.0,
                "game_start_ts": now_f + 3600.0,
                "emitted_ts": now_f - 5.0,
                "suggested_notional_usd": 8.0,
            }
            res = gtle.step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig_t8d], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(ex.entry_posts, [])
            self.assertTrue(any(a.get("action") == "ORACLE_DISAGREE_VETO" and a.get("market_id") == "7744562" for a in res["actions"]), res["actions"])

    def test_04_zerofee1_c1_reset_parity_thin_tail_depth_and_unwind(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        c1_ts_disk = float(disk_cfg["riskless_boxes"]["live_sleeve_reset_entry_ts"]["ZEROFEE1_C1_COMPLETE_SET"])
        c1_ts_def = float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["live_sleeve_reset_entry_ts"]["ZEROFEE1_C1_COMPLETE_SET"])
        self.assertEqual(c1_ts_disk, 1797042000.0)
        self.assertEqual(c1_ts_def, 1797042000.0)

        # >= $0.25 preserves 1.25x depth mult, whereas < $0.25 cheap tail requires 2.0x to avoid 1-tick unwind loss!
        ok_mid = enforce_elastic_c1_live_depth_walk(
            bk_a={"asks": [{"price": "0.49", "size": "10"}]},
            bk_b={"asks": [{"price": "0.49", "size": "10"}]},
            fr_a=0.0, fe_a=1.0, fr_b=0.0, fe_b=1.0,
            target_budget=20.0, cap_net=0.992, avail_a=7.0, avail_b=7.0,
            px_a_lim=0.49, px_b_lim=0.49, sh_req=5.0, sh_a_gross=5.0, sh_b_gross=5.0,
            fresh_box_net=0.980, is_real_clob_d1=True, verified_zero_fee_instant_merge=True,
        )
        self.assertTrue(ok_mid["ok"])
        rej_tail = enforce_elastic_c1_live_depth_walk(
            bk_a={"asks": [{"price": "0.072", "size": "20"}]},
            bk_b={"asks": [{"price": "0.916", "size": "20"}]},
            fr_a=0.0, fe_a=1.0, fr_b=0.0, fe_b=1.0,
            target_budget=20.0, cap_net=0.992, avail_a=20.0, avail_b=20.0,
            px_a_lim=0.072, px_b_lim=0.916, sh_req=15.0, sh_a_gross=15.0, sh_b_gross=15.0,
            fresh_box_net=0.988, is_real_clob_d1=True, verified_zero_fee_instant_merge=True,
        )
        # Under 2.0x thin-tail guard (`avail=20 -> cap=10` < $1.00/leg at 0.072), thin 20-sh FOK rejects cleanly!
        self.assertFalse(rej_tail["ok"])
        self.assertEqual(rej_tail["reason"], "C1_THIN_BOOK_LEGGING_GUARD")
        ok_tail = enforce_elastic_c1_live_depth_walk(
            bk_a={"asks": [{"price": "0.20", "size": "24"}]},
            bk_b={"asks": [{"price": "0.78", "size": "24"}]},
            fr_a=0.0, fe_a=1.0, fr_b=0.0, fe_b=1.0,
            target_budget=20.0, cap_net=0.992, avail_a=24.0, avail_b=24.0,
            px_a_lim=0.20, px_b_lim=0.78, sh_req=18.0, sh_a_gross=18.0, sh_b_gross=18.0,
            fresh_box_net=0.980, is_real_clob_d1=True, verified_zero_fee_instant_merge=True,
        )
        self.assertTrue(ok_tail["ok"])
        self.assertLessEqual(ok_tail["sh_req"], 12.0)

        # Two-stage unwind in _unwind_c1_partial_leg_sync sums partials & tries zero-scratch px_f first
        ex_uw = _DummyR0Exec()
        def _c1_u_h(call_i: int, kw: dict):
            if call_i == 1:
                self.assertAlmostEqual(kw["min_price"], 0.072, places=4)
                return {"success": False, "partial": True, "matched_size": 10.0, "taking_amount": 0.72, "fee_usd": 0.0}
            self.assertEqual(kw["size"], 20.0)
            return {"success": True, "matched_size": 20.0, "taking_amount": 1.42, "fee_usd": 0.0}
        ex_uw.unwind_handler = _c1_u_h
        h_stub = SimpleNamespace(executor=ex_uw)
        out_uw = harv_mod.PolymarketLiveHarvester._unwind_c1_partial_leg_sync(
            h_stub, "C1_PAIR_X", "TOK_F", "YES", 30.0, 0.072, False, "OID_L1", {}, "LEG2"
        )
        self.assertEqual(len(ex_uw.unwind_calls), 2)
        self.assertAlmostEqual(out_uw["residual_unhedged_leg"]["unwound_shares"], 30.0, places=4)
        self.assertAlmostEqual(out_uw["unwind_result"]["taking_amount"], 2.14, places=4)

    def test_05_pure_lf_and_ledger_mirror_parity(self) -> None:
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        for rel in (
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/holistic_strategy_governance.py",
            "config/polymarket_strategy_and_risk.json",
            "tests/test_pcl147_r0_residual_recovery_chase_oracle_and_c1.py",
        ):
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
