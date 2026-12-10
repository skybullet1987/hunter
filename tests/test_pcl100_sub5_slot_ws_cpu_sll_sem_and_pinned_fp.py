"""
PCL-100 Regression & Adversarial Tests (`PLUMBING_0_PARAM`, zero strategy threshold changes):
  1. Sub-5-share non-disputed slot exemption for legacy pre-PCL-086 partial-TP residuals (`7580430`)
     AND canceled partial-entry fills (`7650929`, `7668230`, `7668226`), preserving D-001 dispute block
     and `cost_usd` inside `eng_used` / Scenario Wall, plus 600s-throttled `[V14 SLOT_CAP_REACHED]` log.
  2. Resting partial-TP SELL preservation when remaining shares drop `< 5.0` (never cancel live
     irreplaceable remainder on TTL/ask-drift; still honor T-300s expiry, disable, and terminal states)
     plus immutable `orig_entry_shares` alongside `gross_entry_shares` (`[HARV-6d]` parity).
  3. Phase 2 bounded (2x) in-place TTL renewal for top-of-book BUY quotes with `0.05..4.99 sh`
     already matched (never overrides adverse/buried/pregame/disallowed cancels), plus
     `sub_min_entry_partial=True` tagging when a `< 5 sh` fill is booked on cancel.
  4. Compact `save_state()` JSON (no `OPT_INDENT_2` whitespace bloat) + O(1) L1 WS
     `_should_materialize_ws_book_for_token` pre-filter (C1 ask-sum > 1.002 & empty-ask clinch skip,
     fail-open when L1 missing, numeric WS callback parity on snapshot + non-L1 delta).
  5. Bounded `asyncio.Semaphore(3)` around SLL maker `POST /order` calls.
  6. Rescheduled `_pinned_fair_prob_only` esports event (`gs - now >= 180s`) still records
     `barbell_live_fair_probs.json` strictly for live open markets with zero entry emission.
  7. Manifest & `LOCAL_DEPLOYED_MODELS_QA_GATE` registration + pure LF line endings.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tests  # noqa: E402, F401

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as dpl  # noqa: E402
from src.polymarket_research import graduated_tournament_live_executor as gtle  # noqa: E402
from src.polymarket_research import polymarket_live_harvester as plh  # noqa: E402
from src.polymarket_research.polymarket_ws_streams import PolymarketClobMarketWsTracker  # noqa: E402


def _obk(bid: float, ask: float, ts: float, sz: float = 50.0) -> dict:
    return {
        "bids": [{"price": f"{bid:.4f}", "size": f"{sz:.2f}"}] if bid > 0 else [],
        "asks": [{"price": f"{ask:.4f}", "size": f"{sz:.2f}"}] if ask > 0 else [],
        "tick_size": 0.01,
        "_ws_ts": ts,
    }


class _StubExec:
    def __init__(self) -> None:
        self.order_statuses: dict = {}
        self.cancel_calls: list = []
        self.maker_posts: list = []
        self.auth_mode = "LIVE"
        self.client = object()

    def get_order_status(self, oid: str) -> dict:
        return dict(self.order_statuses.get(oid, {"status": "LIVE", "size_matched": 0.0}))

    def get_order(self, oid: str) -> dict:
        return self.get_order_status(oid)

    def cancel_order(self, oid: str) -> dict:
        self.cancel_calls.append(oid)
        st = self.order_statuses.get(oid, {})
        return {"success": True, "canceled": True, "status": "CANCELED", "size_matched": st.get("size_matched", 0.0)}

    def get_collateral_balance(self) -> float:
        return 115.0

    def invalidate_collateral_cache(self) -> None:
        pass

    def post_maker_entry_order(self, **kw) -> dict:
        self.maker_posts.append(dict(kw))
        return {"success": True, "orderID": f"OID_{len(self.maker_posts)}", "status": "LIVE"}


def _mk_harv(positions: dict | None = None, quotes: dict | None = None, max_slots: int = 1) -> tuple:
    ex = _StubExec()
    h = types.SimpleNamespace(
        dry_run=False,
        executor=ex,
        live_bankroll=115.0,
        _last_known_collateral=115.0,
        total_account_equity=185.0,
        reconciled_nav_usd=185.0,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        _grad_tourn_open_positions=dict(positions or {}),
        _grad_tourn_active_quotes=dict(quotes or {}),
        _grad_tourn_seen_signals={},
        _grad_tourn_tp_cancel_cd={},
        _grad_tourn_buried_backoff={},
        _grad_tourn_auto_paused_tracks={},
        _pos_market_ws=None,
        control_plane=None,
        risk_config={
            "riskless_boxes": {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": [
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T4G_ESPORTS_BO3_MATH_RV",
                ],
                "graduated_wave1_allowed_barbell_tracks": [
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "T4G_ESPORTS_BO3_MATH_RV",
                ],
                "wave2_deferred_barbell_tracks": [],
                "barbell_max_open_slots": max_slots,
                "barbell_max_open_nav_pct": 0.65,
                "barbell_max_resting_quotes": 8,
                "barbell_canary_max_nav_pct": 0.052,
                "enable_graduated_early_tp_recycling": True,
                "graduated_early_tp_ttl_sec": 600.0,
                "graduated_tournament_daily_net_loss_usd": 18.0,
                "graduated_tournament_daily_gross_loss_usd": 28.0,
                "graduated_tournament_max_daily_losses_per_sleeve": 4,
            }
        },
        save_state=lambda: None,
    )
    h._riskless_boxes_cfg = h.risk_config["riskless_boxes"]
    return h, ex


class TestPCL100PlumbingFixes(unittest.TestCase):
    def test_01_sub5_legacy_tp_and_partial_entry_exempt_but_disputed_blocked_and_log_throttled(self) -> None:
        # Legacy pre-PCL-086 partial-TP residual (`7580430`, no `partially_tp_exited` flag)
        self.assertTrue(gtle._is_locked_near_par_settlement_receivable({"shares": 0.89, "best_bid": 0.44, "entry_px": 0.41}))
        # Canceled partial-entry fills (`7650929`, `7668230`, `7668226`)
        self.assertTrue(gtle._is_locked_near_par_settlement_receivable({"shares": 4.3273, "best_bid": 0.0, "entry_px": 0.45}))
        self.assertTrue(gtle._is_locked_near_par_settlement_receivable({"shares": 1.8889, "best_bid": 0.49, "entry_px": 0.46}))
        # Disputed stays non-exempt (D-001)
        self.assertFalse(
            gtle._is_locked_near_par_settlement_receivable(
                {"shares": 1.8889, "best_bid": 0.49, "umaResolutionStatus": "disputed"}
            )
        )
        # Sellable >= 5.0 sh stays non-exempt; omitted shares (0.0) stays non-exempt
        self.assertFalse(gtle._is_locked_near_par_settlement_receivable({"shares": 5.0, "best_bid": 0.49}))
        self.assertFalse(gtle._is_locked_near_par_settlement_receivable({"entry_px": 0.50, "best_bid": 0.996}))

        # Slot-cap log throttle fires once per 600s per (source, active, max) and bounds cache <= 64
        h = types.SimpleNamespace()
        self.assertTrue(gtle._should_log_slot_cap_skip(h, source="BARBELL", eng_pos_slots=16, eng_max_slots=16, now_ts=1000.0))
        self.assertFalse(gtle._should_log_slot_cap_skip(h, source="BARBELL", eng_pos_slots=16, eng_max_slots=16, now_ts=1200.0))
        self.assertTrue(gtle._should_log_slot_cap_skip(h, source="BARBELL", eng_pos_slots=16, eng_max_slots=16, now_ts=1601.0))
        for i in range(80):
            gtle._should_log_slot_cap_skip(h, source="BARBELL", eng_pos_slots=i, eng_max_slots=100, now_ts=2000.0 + i)
        self.assertLessEqual(len(h._grad_tourn_slot_cap_log_ts), 64)

        # End-to-end: 1 legacy 0.89sh + 1 partial-entry 1.89sh with max_slots=1 still admits a new signal
        now_f = 1796706000.0
        pos_map = {
            "7580430": {
                "slot_id": "GTRN_7580430", "market_id": "7580430", "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES", "token_id": "T1", "shares": 0.89, "entry_px": 0.41, "cost_usd": 0.36,
                "best_bid": 0.44, "end_ts": now_f + 72000.0, "entry_ts": now_f - 3600.0,
                "_override_tp_book": _obk(0.44, 0.46, now_f),
            },
            "7668230": {
                "slot_id": "GTRN_7668230", "market_id": "7668230", "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                "side": "YES", "token_id": "T2", "shares": 1.8889, "entry_px": 0.46, "cost_usd": 0.87,
                "best_bid": 0.49, "end_ts": now_f + 72000.0, "entry_ts": now_f - 1800.0,
                "_override_tp_book": _obk(0.49, 0.52, now_f),
            },
        }
        hv, ex = _mk_harv(positions=pos_map, max_slots=1)
        sig = {
            "source": "BARBELL", "track_id": "T4G_ESPORTS_BO3_MATH_RV", "signal_id": "SIG_100_A",
            "emitted_ts": now_f, "market_id": "9990001", "token_id": "T_NEW", "side": "YES",
            "order_version": 2, "execution_mode": "POST_ONLY_MAKER", "limit_px": 0.48,
            "p_side_model": 0.58, "end_ts": now_f + 14400.0, "game_start_ts": now_f + 7200.0,
            "question": "Counter-Strike: Alpha vs Beta (BO3)", "_override_book": _obk(0.48, 0.52, now_f),
        }
        res = gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f, signals_override=[sig], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertTrue(any(a.get("action") == "MAKER_QUOTE_POSTED" for a in res["actions"]))
        self.assertEqual(len(ex.maker_posts), 1)

    def test_02_resting_partial_tp_sub5_remainder_held_until_expiry_and_orig_entry_kept(self) -> None:
        now_f = 1796706000.0
        pos = {
            "slot_id": "GTRN_7666512", "market_id": "7666512", "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "side": "NO", "token_id": "T_7666512", "shares": 7.04, "gross_entry_shares": 7.04,
            "entry_px": 0.29, "cost_usd": 2.0416, "best_bid": 0.31, "end_ts": now_f + 36000.0,
            "entry_ts": now_f - 1800.0, "exit_order_id": "TP_7666512", "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.34, "tp_posted_ts": now_f - 900.0,
            "_override_tp_book": _obk(0.28, 0.30, now_f),  # both drift + TTL expired!
        }
        hv, ex = _mk_harv(positions={"7666512": pos}, max_slots=2)
        ex.order_statuses["TP_7666512"] = {"status": "LIVE", "size_matched": 3.12}
        res = gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        rem = hv._grad_tourn_open_positions["7666512"]
        self.assertEqual(ex.cancel_calls, [], "Live <5sh TP remainder MUST NOT be canceled on TTL/drift")
        self.assertEqual(rem.get("exit_order_id"), "TP_7666512")
        self.assertAlmostEqual(rem["shares"], 3.92, places=2)
        self.assertAlmostEqual(rem["gross_entry_shares"], 3.92, places=2)
        self.assertAlmostEqual(rem["orig_entry_shares"], 7.04, places=2)
        self.assertTrue(any(a.get("action") == "RESTING_TP_SUB5_REMAINDER_HELD" for a in res["actions"]))

        # Inside T-300s near-expiry window: MUST still cancel cleanly!
        rem["end_ts"] = now_f + 120.0
        gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f + 1.0, signals_override=[], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.cancel_calls, ["TP_7666512"])

    def test_03_phase2_sub5_partial_buy_renews_ttl_twice_and_tags_on_cancel(self) -> None:
        now_f = 1796706000.0
        qr = {
            "order_id": "Q_SUB5_1", "market_id": "7668230", "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "side": "YES", "token_id": "T_Q1", "shares": 10.0, "limit_px": 0.46, "notional_usd": 4.6,
            "p_side_model": 0.52, "quoted_ts": now_f - 950.0, "quote_ttl_sec": 900.0,
            "end_ts": now_f + 72000.0, "game_start_ts": now_f + 36000.0,
            "question": "Dota 2: Amaru vs 4ikibamboni (BO3)",
            "_override_book": _obk(0.46, 0.49, now_f),
        }
        hv, ex = _mk_harv(quotes={"7668230": qr}, max_slots=4)
        ex.order_statuses["Q_SUB5_1"] = {"status": "LIVE", "size_matched": 1.89}
        # Renewal #1
        r1 = gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f, signals_override=[], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.cancel_calls, [])
        self.assertTrue(any(a.get("action") == "MAKER_QUOTE_SUB5_PARTIAL_TTL_RENEWED" for a in r1["actions"]))
        self.assertEqual(hv._grad_tourn_active_quotes["7668230"]["sub5_partial_ttl_renewals"], 1)
        # Renewal #2
        hv._grad_tourn_active_quotes["7668230"]["_override_book"] = _obk(0.46, 0.49, now_f + 950.0)
        gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f + 950.0, signals_override=[], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.cancel_calls, [])
        self.assertEqual(hv._grad_tourn_active_quotes["7668230"]["sub5_partial_ttl_renewals"], 2)
        # 3rd expiry: cancels and books with sub_min_entry_partial=True
        hv._grad_tourn_active_quotes["7668230"]["_override_book"] = _obk(0.46, 0.49, now_f + 1900.0)
        gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f + 1900.0, signals_override=[], meta_fetcher=lambda _m: None, fair_probs_path=Path("/nonexistent.json")
        )
        self.assertEqual(ex.cancel_calls, ["Q_SUB5_1"])
        booked = hv._grad_tourn_open_positions["7668230"]
        self.assertTrue(booked.get("sub_min_entry_partial"))
        self.assertAlmostEqual(booked["shares"], 1.89, places=2)

    def test_04_compact_save_state_and_ws_l1_prefilter_and_numeric_cb_parity(self) -> None:
        # 4a: Compact save_state writes single-line JSON (no indent=2 newlines)
        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "live_harvester_state.json"
            h = plh.PolymarketLiveHarvester.__new__(plh.PolymarketLiveHarvester)
            h.state_file = sf
            h.dry_run = True
            h.ticket_notional = 10.0
            h.dynamic_sizing = True
            h.max_exposure = 100.0
            h.max_concurrent_positions = 4
            h.active_positions = {}
            h.pending_entry_intents = {}
            h.closed_positions = [{"trade_id": f"T{i}", "net_pnl_usd": 0.1, "sleeve": "BOND1"} for i in range(10)]
            h.archived_closed_pnl_rollup = {}
            h.traded_market_ids = set()
            h.seen_shock_ids = set()
            h.trades_per_market = {}
            h.trades_this_hour = 0
            h.current_hour_window = 0.0
            h._last_known_collateral = 100.0
            h.high_water_mark_equity = 100.0
            h.risk_config = {}
            h.risk_controller = types.SimpleNamespace(
                halted=False, halt_reason="", consecutive_losses=0, daily_realized_loss=0.0,
                non_directional_realized_pnl=0.0, last_loss_date_utc="2026-12-08", is_halted=lambda: False,
            )
            h._is_unlimited_slots_active = lambda: False
            with mock.patch.object(plh, "_orjson", None):
                h.save_state()
            raw = sf.read_text(encoding="utf-8")
            self.assertNotIn("\n  ", raw)
            self.assertEqual(json.loads(raw)["closed_positions_count"], 10)

        # 4b: O(1) L1 WS pre-filter
        hv_ws = plh.PolymarketLiveHarvester.__new__(plh.PolymarketLiveHarvester)
        ws_stub = types.SimpleNamespace(
            _l1_bbo={
                "C1_A": (0.48, 10.0, 0.52, 10.0, 1.0),
                "C1_B": (0.47, 10.0, 0.51, 10.0, 1.0),  # sum = 1.03 > 1.002 -> skip!
                "C1_ARB_A": (0.48, 10.0, 0.49, 10.0, 1.0),
                "C1_ARB_B": (0.48, 10.0, 0.50, 10.0, 1.0),  # sum = 0.99 <= 1.002 -> pass!
                "CL_EMPTY": (0.992, 20.0, 0.0, 0.0, 1.0),  # empty ask -> skip!
                "CL_HIT": (0.992, 20.0, 0.996, 10.0, 1.0),  # <= 0.9985 -> pass!
            }
        )
        hv_ws._pos_market_ws = ws_stub
        hv_ws._active_recycle_tok_map = {"POS_TOK": (False, True)}
        hv_ws._c1_pair_by_tok = {
            "C1_A": {"tok_a": "C1_A", "tok_b": "C1_B"},
            "C1_ARB_A": {"tok_a": "C1_ARB_A", "tok_b": "C1_ARB_B"},
            "C1_MISS": {"tok_a": "C1_MISS", "tok_b": "C1_MISS_B"},
        }
        hv_ws._clinched_ws_watchlist = {"CL_EMPTY": {}, "CL_HIT": {}, "CL_MISS": {}}
        self.assertTrue(hv_ws._should_materialize_ws_book_for_token("POS_TOK"))
        self.assertFalse(hv_ws._should_materialize_ws_book_for_token("C1_A"))
        self.assertTrue(hv_ws._should_materialize_ws_book_for_token("C1_ARB_A"))
        self.assertTrue(hv_ws._should_materialize_ws_book_for_token("C1_MISS"))  # fail-open
        self.assertFalse(hv_ws._should_materialize_ws_book_for_token("CL_EMPTY"))
        self.assertTrue(hv_ws._should_materialize_ws_book_for_token("CL_HIT"))
        self.assertTrue(hv_ws._should_materialize_ws_book_for_token("CL_MISS"))  # fail-open

        # 4c: Numeric WS callback honors book_change_filter on snapshots (delivered) vs deep non-L1 deltas (skipped)
        tok_keep = "1000000000000000000000000000001"
        tok_drop = "1000000000000000000000000000002"
        seen_num: list = []
        trk = PolymarketClobMarketWsTracker(
            on_numeric_book_change=lambda aid, _b: seen_num.append(aid),
            book_change_filter=lambda aid: aid == tok_keep,
        )
        trk.set_desired_tokens([tok_keep, tok_drop])
        trk.process_ws_payload(json.dumps([
            {"asset_id": tok_keep, "bids": [{"price": "0.50", "size": "10"}], "asks": [{"price": "0.52", "size": "10"}]},
            {"asset_id": tok_drop, "bids": [{"price": "0.50", "size": "10"}], "asks": [{"price": "0.52", "size": "10"}]},
        ]))
        self.assertEqual(seen_num, [tok_keep])
        seen_num.clear()
        # Deep non-L1 update on tok_keep (0.40 < best_bid 0.50): skipped!
        trk.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok_keep, "side": "BUY", "price": "0.40", "size": "25"}],
        }))
        self.assertEqual(seen_num, [])
        # L1 update on tok_keep: delivered!
        trk.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok_keep, "side": "BUY", "price": "0.51", "size": "15"}],
        }))
        self.assertEqual(seen_num, [tok_keep])

    def test_05_sll_post_semaphore_present_and_bounds_concurrency(self) -> None:
        src_txt = (ROOT / "src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn("self._sll_post_sem = asyncio.Semaphore(3)", src_txt)
        self.assertIn("async with self._sll_post_sem:", src_txt)

        async def _run() -> int:
            sem = asyncio.Semaphore(3)
            cur = 0
            peak = 0
            async def _worker() -> None:
                nonlocal cur, peak
                async with sem:
                    cur += 1
                    peak = max(peak, cur)
                    await asyncio.sleep(0.01)
                    cur -= 1
            await asyncio.gather(*(_worker() for _ in range(11)))
            return peak

        self.assertEqual(asyncio.run(_run()), 3)

    def test_06_rescheduled_pinned_fair_prob_only_esports_records_fair_prob_zero_entries(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_f = 1796706000.0
            # Simulate rescheduled esports match tagged `_pinned_fair_prob_only=True` with gameStartTime = now + 1800s (>= 180s)
            arena._load_live_open_market_and_token_ids = lambda: (frozenset({"7668230"}), ("TY", "TN"))
            ev = {
                "id": "1525269",
                "title": "Dota 2: Amaru Gaming vs 4ikibamboni (BO3)",
                "_is_inplay": True,
                "_pinned_fair_prob_only": True,
                "startTime": "2026-12-08T05:30:00Z",
                "markets": [{
                    "id": "7668230",
                    "sportsMarketType": "moneyline",
                    "question": "Dota 2: Amaru Gaming vs 4ikibamboni (BO3)",
                    "outcomes": '["Amaru Gaming", "4ikibamboni"]',
                    "clobTokenIds": '["TY", "TN"]',
                    "gameStartTime": "2026-12-08T05:30:00Z",
                    "volumeNum": 5000.0,
                }],
            }
            kal_esp = [{
                "game": "DOTA2",
                "series": "KXDOTA2GAME",
                "event_ticker": "KXDOTA2GAME-26DEC08AM4I",
                "game_date_ymd": "2026-12-08",
                "team0": "Amaru Gaming",
                "team1": "4ikibamboni",
                "t0_bid": 0.54,
                "t0_ask": 0.56,
                "t0_ticker": "KXDOTA2GAME-26DEC08AM4I-AM",
                "t1_bid": 0.44,
                "t1_ask": 0.46,
                "t1_ticker": "KXDOTA2GAME-26DEC08AM4I-4I",
            }]
            emitted: list = []
            arena._emit_live_graduated_signal = lambda *a, **kw: emitted.append((a, kw))
            arena._eval_t5b_kalshi_macro_and_maker(
                kalshi_macro=[], kalshi_sports=[], macro_events=[], sports_events=[],
                espn_games=[], books={}, now_ts=now_f, kalshi_spreads=[], kalshi_totals=[],
                kalshi_weather=[], weather_markets=[], kalshi_esports=kal_esp,
                esports_events=[ev], kalshi_props=[], prop_markets=[], commodity_markets=[],
            )
            rec = arena._live_fair_probs_cache.get("7668230")
            self.assertIsNotNone(rec, "Rescheduled _pinned_fair_prob_only open esports market MUST record fair prob")
            self.assertAlmostEqual(rec["p_yes"], 0.55, places=4)
            self.assertEqual(emitted, [], "_pinned_fair_prob_only MUST NEVER emit live entry signals")

    def test_07_manifest_qa_gate_and_lf_clean(self) -> None:
        rel = "tests/test_pcl100_sub5_slot_ws_cpu_sll_sem_and_pinned_fp.py"
        self.assertIn(rel, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for p_rel in (
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/polymarket_ws_streams.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel,
        ):
            self.assertNotIn(b"\r\n", (ROOT / p_rel).read_bytes(), f"CRLF detected in {p_rel}")


if __name__ == "__main__":
    unittest.main()
