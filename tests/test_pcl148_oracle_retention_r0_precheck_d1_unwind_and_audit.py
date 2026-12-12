"""
PCL-148 Unit & Regression Tests:
  1. `BarbellShadowArena._persist_live_fair_probs` preserves multi-track consensus (`T10A` vs `T8D`)
     across 455-501s shadow cycles (`cutoff = 960s` aligned with Harvester `max_age_sec=900s`),
     plus Phase-3 + Phase-2 `_grad_tourn_oracle_backoff` (`900s`) prevents post/cancel loops.
  2. `R0_MAKER_ANCHOR_BOX` pre-post enforces fresh REST live books, rejects `BURIED_2TICKS` pre-post
     even below 50sh walls (`R0_MAKER_BURIED_2TICKS_PRECHECK`), and rejects thin/empty Leg-1 unwind
     bid books (`R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK`, e.g. `0.21` bid over `0.17` best bid).
  3. `PolymarketLiveExecutor._unwind_atomic_box_leg_sync` derives actual FOK fill price
     (`makingAmount / takingAmount`) rather than limit price, bounds balance polling to <=1.5s,
     and walks L2 bid depth for `req_2` shares in Stage 2 instead of single-level top bid.
  4. `audit_losing_trades.classify_losing_trade_forensics` never stamps Pure-R0 `BARBELL_R0_*`
     losses as `EXPECTED_VARIANCE_NO_CHANGE` (flags `PLUMBING_0_PARAM`), while preserving
     non-R0 Barbell variance classification (`BARBELL_T4C_*`).
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402

import audit_losing_trades as alt  # noqa: E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
import src.polymarket_research.graduated_tournament_live_executor as gtle  # noqa: E402
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor  # noqa: E402


class _DummyR0Exec:
    def __init__(self, books: dict | None = None, *, live_auth: bool = False) -> None:
        self.is_authenticated = live_auth
        self.dry_run = not live_auth
        self.books = dict(books or {})
        self.entry_posts: list = []
        self.canceled: list = []
        self.book_calls: list = []

    def get_market_book(self, token_id: str):
        self.book_calls.append(str(token_id))
        return self.books.get(str(token_id), {"bids": [], "asks": []})

    def post_maker_entry_order(self, **kwargs):
        self.entry_posts.append(dict(kwargs))
        oid = f"OID_{len(self.entry_posts)}"
        px = float(kwargs["price"])
        sz = float(kwargs.get("size") or (float(kwargs["notional_usd"]) / px))
        return {"success": True, "orderID": oid, "price": px, "shares": round(sz, 2)}

    def cancel_order(self, oid: str):
        self.canceled.append(str(oid))
        return {"success": True, "canceled": [str(oid)]}

    def get_order_status(self, oid: str):
        return {"status": "LIVE", "size_matched": 0.0}

    def release_inventory(self, reservation_id: str = ""):
        return None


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
                "barbell_canary_max_nav_pct": 0.06,
                "barbell_max_open_nav_pct": 0.50,
            }
        }
        self._riskless_boxes_cfg = dict(self.holistic_governance_cfg["riskless_boxes"])

    def _is_v5_unleashed_active(self) -> bool:
        return True


class TestPCL148Fixes(unittest.TestCase):
    def test_01_shadow_arena_retains_multi_track_oracle_across_500s_cycle_and_p3_900s_backoff(self) -> None:
        now_ts = 1_797_050_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Case 1: Single-track stale >360s entry is STILL pruned (zero single-track crowding!)
            arena._record_live_fair_prob("7700001_SINGLE", 0.620, now_ts - 470.0, "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV")
            # Case 2: Multi-track consensus (T10A 470s ago + T8D 15s ago or both 470s ago) survives up to 960s
            arena._record_live_fair_prob("7748992", 0.500, now_ts - 470.0, "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER")
            arena._record_live_fair_prob("7748992", 0.405, now_ts - 15.0, "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV")
            arena._record_live_fair_prob("7744562", 0.493, now_ts - 470.0, "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER")
            arena._record_live_fair_prob("7744562", 0.410, now_ts - 470.0, "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV")
            arena._persist_live_fair_probs(now_ts)

            doc = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertNotIn("7700001_SINGLE", doc["markets"])
            self.assertIn("7748992", doc["markets_by_track"])
            self.assertIn("T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", doc["markets_by_track"]["7748992"])
            self.assertIn("7744562", doc["markets_by_track"])
            self.assertIn("T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", doc["markets_by_track"]["7744562"])

            # Verify Phase-3 ORACLE_DISAGREE_VETO populates 900s backoff so temporary gap at +550s stays blocked,
            # BUT a fresh oracle update that flips to AGREE clears the backoff immediately!
            ex = _DummyR0Exec(
                books={"TOK_T8D": {"bids": [{"price": "0.51", "size": "25"}], "asks": [{"price": "0.55", "size": "25"}]}}
            )
            hv = _DummyHarvester(ex, bankroll=150.0)
            fp_path = Path(td) / "barbell_live_fair_probs.json"
            sig_t8d = {
                "signal_id": "BB_T8D_7748992_NO_1",
                "source": "BARBELL",
                "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "market_id": "7748992",
                "condition_id": "0x" + "6" * 64,
                "event_id": "1544699",
                "side": "NO",
                "token_id": "TOK_T8D",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.51,
                "p_side_model": 0.595,
                "edge_bps": 850.0,
                "tte_days": 0.25,
                "end_ts": now_ts + 14400.0,
                "game_start_ts": now_ts + 3600.0,
                "emitted_ts": now_ts - 5.0,
                "suggested_notional_usd": 8.0,
            }
            res_v = gtle.step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_ts, signals_override=[sig_t8d], fair_probs_path=fp_path, meta_fetcher=lambda _m: None
            )
            self.assertEqual(ex.entry_posts, [])
            self.assertTrue(any(a.get("action") == "ORACLE_DISAGREE_VETO" for a in res_v["actions"]))
            bo = hv._grad_tourn_oracle_backoff.get("7748992:NO") or {}
            self.assertAlmostEqual(float(bo.get("until_ts") or 0.0), now_ts + 900.0, places=3)

            # Wipe fair_probs file and advance +550s (> old 480s backoff, < 900s): MUST still veto!
            fp_path.write_text(json.dumps({"updated_ts": now_ts + 550.0, "markets": {}, "markets_by_track": {}}), encoding="utf-8")
            sig_t8d2 = dict(sig_t8d, signal_id="BB_T8D_7748992_NO_2", emitted_ts=now_ts + 545.0)
            res_bo = gtle.step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_ts + 550.0, signals_override=[sig_t8d2], fair_probs_path=fp_path, meta_fetcher=lambda _m: None
            )
            self.assertEqual(ex.entry_posts, [])
            self.assertTrue(any(a.get("action") == "ORACLE_DISAGREE_VETO" for a in res_bo["actions"]))

            # Now T10A updates freshly at +600s and FLIPS to AGREE (p_yes=0.35 -> p_no=0.65 > 0.51): backoff clears!
            fp_path.write_text(
                json.dumps({
                    "updated_ts": now_ts + 600.0,
                    "markets_by_track": {
                        "7748992": {
                            "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": {"p_yes": 0.35, "ts": now_ts + 595.0},
                            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": {"p_yes": 0.405, "ts": now_ts + 595.0},
                        }
                    },
                }),
                encoding="utf-8",
            )
            sig_t8d3 = dict(sig_t8d, signal_id="BB_T8D_7748992_NO_3", emitted_ts=now_ts + 598.0)
            res_clr = gtle.step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_ts + 600.0, signals_override=[sig_t8d3], fair_probs_path=fp_path, meta_fetcher=lambda _m: None
            )
            self.assertNotIn("7748992:NO", hv._grad_tourn_oracle_backoff)
            self.assertFalse(any(a.get("action") == "ORACLE_DISAGREE_VETO" for a in res_clr["actions"]))

    def test_02_r0_maker_precheck_blocks_thin_unwind_buried_2ticks_and_fetches_fresh_rest(self) -> None:
        now_f = 1_797_056_920.0
        mono_now = time.monotonic()
        # Case A (7717750 reproduction): real PolymarketClobMarketWsTracker contract (.get_book with rx_mono 3.5s old)
        # must bypass 120s-quiet WS book, call live REST (0.17 vs 0.21 bid), and block R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK!
        ex_thin = _DummyR0Exec(
            books={
                "TOK_THIN_A": {"bids": [{"price": "0.17", "size": "20"}], "asks": [{"price": "0.78", "size": "20"}]},
                "TOK_THIN_B": {"bids": [{"price": "0.70", "size": "40"}], "asks": [{"price": "0.76", "size": "40"}]},
            },
            live_auth=True,
        )
        hv_thin = _DummyHarvester(ex_thin, live_mode=True, bankroll=150.0)
        hv_thin._pos_market_ws = mock.MagicMock()
        hv_thin._pos_market_ws.get_book = mock.MagicMock(
            return_value={
                "asset_id": "TOK_THIN_A",
                "bids": [{"price": "0.2000", "size": "20.0"}],
                "asks": [{"price": "0.7800", "size": "20.0"}],
                "rx_mono": mono_now - 3.5,
            }
        )
        sig_thin = {
            "signal_id": "WSR0_R0_39_M7717750",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "market_id": "7717750",
            "event_id": "1538003",
            "limit_px": 0.21,
            "max_box_cost_net": 0.990,
            "shares": 6.0,
            "volume24hr": 1000.0,
            "suggested_notional_usd": 6.0,
            "end_ts": now_f + 36000.0,
            "emitted_ts": now_f - 1.0,
            "legs": [
                {"market_id": "7717750", "token_id": "TOK_THIN_A", "side": "NO", "neg_risk": True, "limit_px": 0.21, "fee_rate": 0.0},
                {"market_id": "7717751", "token_id": "TOK_THIN_B", "side": "NO", "neg_risk": True, "fee_rate": 0.0},
            ],
        }
        res_thin = gtle.step_v14_graduated_tournament_orchestrator(
            hv_thin, now_ts=now_f, signals_override=[sig_thin], meta_fetcher=lambda _m: None
        )
        self.assertEqual(ex_thin.entry_posts, [])
        self.assertGreaterEqual(len(ex_thin.book_calls), 1)
        self.assertTrue(
            any(a.get("action") == "R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK" for a in res_thin["actions"]),
            res_thin["actions"],
        )

        # Case B (7717751 / 7717716 reproduction): 3.5s-old WS cache says bid=0.74 (affordable at 0.74+0.25=0.99),
        # while live REST moved 2 ticks up to 0.76 (8sh < 50sh wall). Fresh REST precheck MUST fetch REST
        # and block posting (eliminating 0.5s POST -> BURIED_2TICKS CANCEL churn), with zero entry posts!
        ex_b2 = _DummyR0Exec(
            books={
                "TOK_B2_A": {
                    "bids": [{"price": "0.76", "size": "8"}, {"price": "0.74", "size": "30"}],
                    "asks": [{"price": "0.80", "size": "20"}],
                },
                "TOK_B2_B": {"bids": [{"price": "0.23", "size": "40"}], "asks": [{"price": "0.25", "size": "40"}]},
            },
            live_auth=True,
        )
        hv_b2 = _DummyHarvester(ex_b2, live_mode=True, bankroll=150.0)
        hv_b2._pos_market_ws = mock.MagicMock()
        hv_b2._pos_market_ws.get_book = mock.MagicMock(
            return_value={
                "asset_id": "TOK_B2_A",
                "bids": [{"price": "0.7400", "size": "30.0"}],
                "asks": [{"price": "0.8000", "size": "20.0"}],
                "rx_mono": mono_now - 3.5,
            }
        )
        sig_b2 = {
            **sig_thin,
            "signal_id": "WSR0_R0_39_M7717751",
            "market_id": "7717751",
            "limit_px": 0.74,
            "legs": [
                {"market_id": "7717751", "token_id": "TOK_B2_A", "side": "NO", "neg_risk": True, "limit_px": 0.74, "fee_rate": 0.0},
                {"market_id": "7717752", "token_id": "TOK_B2_B", "side": "NO", "neg_risk": True, "fee_rate": 0.0},
            ],
        }
        gtle.step_v14_graduated_tournament_orchestrator(
            hv_b2, now_ts=now_f, signals_override=[sig_b2], meta_fetcher=lambda _m: None
        )
        self.assertEqual(ex_b2.entry_posts, [])
        self.assertGreaterEqual(len(ex_b2.book_calls), 1)

    def test_03_d1_unwind_uses_actual_fill_px_bounded_poll_and_depth_walking_stage2(self) -> None:
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = False
        ex.auth_mode = "LIVE"
        ex.risk_config = {"d1_max_giveback_frac": 0.25}
        poll_times: list[float] = []
        clock_val = [100.0]

        def _fake_mono() -> float:
            return clock_val[0]

        def _fake_sleep(dt: float) -> None:
            clock_val[0] += float(dt)

        def _slow_bal(_tok: str):
            poll_times.append(clock_val[0])
            # Becomes settled at t=101.2 (within <=1.5s poll budget)
            return 11.34 if clock_val[0] >= 101.2 else 0.0

        ex.get_unreserved_conditional_balance = _slow_bal
        # Thin 1-sh top bid at 0.27 would trap _top_b-0.02=0.25, whereas 11.33 sh clears at 0.22 -> Stage 2 uses 0.20!
        ex.get_market_book = lambda _tok: {
            "bids": [
                {"price": "0.27", "size": "2.0"},
                {"price": "0.25", "size": "4.0"},
                {"price": "0.22", "size": "20.0"},
            ],
            "asks": [{"price": "0.30", "size": "20.0"}],
        }
        seen_prices: list[float] = []

        def _fake_unwind(tok, size, side="SELL", min_price=0.01, neg_risk=None):
            px_m = round(float(min_price), 4)
            seen_prices.append(px_m)
            if len(seen_prices) == 1:
                return {"success": False, "matched_size": 0.0, "outcome_unknown": False, "error": "no orders found to match with FAK order"}
            return {"success": True, "matched_size": float(size), "taking_amount": float(size) * 0.23, "fee_usd": 0.05, "outcome_unknown": False}

        ex.execute_unwind_order = _fake_unwind
        # Even if never settled within deadline, cap is 1.5s (not 5.0s)
        ex.get_unreserved_conditional_balance = lambda _tok: (poll_times.append(clock_val[0]) or 11.34)
        ctx = {"pre_bal_map": {}, "worst_box_cost_net": 0.98}
        raw_fill = {"makingAmount": "4.20", "takingAmount": "11.3384", "orderID": "OID_1"}
        with mock.patch("src.polymarket_research.polymarket_live_executor.time.monotonic", side_effect=_fake_mono), \
             mock.patch("src.polymarket_research.polymarket_live_executor.time.sleep", side_effect=_fake_sleep):
            uw_res, resid = ex._unwind_atomic_box_leg_sync(ctx, "tok_btc", "UP", 11.34, 0.60, False, "OID_1", raw_fill)
        self.assertTrue(uw_res["success"])
        self.assertEqual(resid["residual_shares"], 0.0)
        # Actual fill = 4.20 / 11.3384 = 0.3704, Stage-1 = 0.36 (NOT stale limit 0.59!), Stage-2 = clearing 0.22 - 0.02 = 0.20!
        self.assertEqual(seen_prices, [0.36, 0.20])

        # Stage-2 must enforce >= 50% eff_px_u floor on gapped stub bid books AND recover settled partial-1 rem_u when avail_u2 drops
        seen_prices_gap: list = []

        def _bal_drop(_tok: str):
            return 6.0 if not seen_prices_gap else 4.0  # -6.0 Stage-1 sell settled alongside +4.0 remaining entry!

        ex.get_unreserved_conditional_balance = _bal_drop
        ex.get_market_book = lambda _tok: {"bids": [{"price": "0.03", "size": "20.0"}], "asks": [{"price": "0.40", "size": "20.0"}]}

        def _unwind_partial_then_stage2(tok, size, side="SELL", min_price=0.01, neg_risk=None):
            seen_prices_gap.append((round(float(size), 4), round(float(min_price), 4)))
            if len(seen_prices_gap) == 1:
                return {"success": True, "partial": True, "matched_size": 6.0, "taking_amount": 2.16, "fee_usd": 0.0, "outcome_unknown": False}
            return {"success": True, "matched_size": float(size), "taking_amount": float(size) * 0.20, "fee_usd": 0.0, "outcome_unknown": False}

        ex.execute_unwind_order = _unwind_partial_then_stage2
        raw_10 = {"makingAmount": "3.80", "takingAmount": "10.0", "orderID": "OID_10"}
        with mock.patch("src.polymarket_research.polymarket_live_executor.time.monotonic", side_effect=_fake_mono), \
             mock.patch("src.polymarket_research.polymarket_live_executor.time.sleep", side_effect=_fake_sleep):
            uw_gap, resid_gap = ex._unwind_atomic_box_leg_sync(ctx, "tok_btc", "UP", 10.0, 0.60, False, "OID_10", raw_10)
        self.assertEqual(resid_gap["residual_shares"], 0.0)
        # Stage-1 sold 6.0 @ 0.37, Stage-2 ran on remaining 4.0 shares floored at 0.38 * 0.50 = 0.19 (NOT $0.01!)
        self.assertEqual(seen_prices_gap, [(6.0, 0.37), (4.0, 0.19)])
        self.assertTrue(uw_gap["success"])

        # Also verify timeout poll halts at <=1.7s (not 5.0s) when balance stays 0.0
        clock_val[0] = 200.0
        ex.get_unreserved_conditional_balance = lambda _tok: 0.0
        with mock.patch("src.polymarket_research.polymarket_live_executor.time.monotonic", side_effect=_fake_mono), \
             mock.patch("src.polymarket_research.polymarket_live_executor.time.sleep", side_effect=_fake_sleep):
            uw_def, _ = ex._unwind_atomic_box_leg_sync(ctx, "tok_btc", "UP", 11.34, 0.60, False, "OID_1", raw_fill)
        self.assertEqual(uw_def.get("error"), "DEFERRED_TO_ASYNC_SUPERVISOR_PENDING_SETTLEMENT")
        self.assertLess(clock_val[0] - 200.0, 2.0)

    def test_04_audit_losing_trades_separates_pure_r0_tournament_from_bounded_r1_variance(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # Pure-R0 BARBELL_R0_39 loss (7717750 -$0.2485) MUST be classified PLUMBING_0_PARAM (never EXPECTED_VARIANCE_NO_CHANGE)
        rec_r0 = {
            "trade_id": "GTRN_R0MKU_7717750_1797056927",
            "sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "market_id": "7717750",
            "side": "NO",
            "close_reason": "R0_BOX_LEG1_UNWOUND",
            "entry_ts": 1797056923.0,
            "exit_ts": 1797056927.0,
            "net_pnl_usd": -0.2485,
            "notional_usd": 1.26,
        }
        out_r0 = alt.classify_losing_trade_forensics(rec_r0, disk_cfg, barbell_signals=[])
        self.assertEqual(out_r0["suggested_classification"], "PLUMBING_0_PARAM")

        # Directional Barbell track (T4C) within clip cap without contradictory signal still stays EXPECTED_VARIANCE_NO_CHANGE
        rec_t4c = {
            "trade_id": "GTRN_T4C_OK_1",
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "market_id": "7600001",
            "side": "NO",
            "close_reason": "STOP_LOSS",
            "entry_ts": 1797056000.0,
            "exit_ts": 1797056900.0,
            "net_pnl_usd": -2.50,
            "notional_usd": 5.00,
        }
        out_t4c = alt.classify_losing_trade_forensics(rec_t4c, disk_cfg, barbell_signals=[])
        self.assertEqual(out_t4c["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")


if __name__ == "__main__":
    unittest.main()
