from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import scripts.polymarket_daily_projections as pdp
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_per_event_concentration_cap,
    evaluate_s2_rtds_exact_twap_integrator,
    maybe_emit_s2_live_locks,
    preempt_makers_for_instant_taker_arb,
    select_sll_velocity_preempt_target,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    classify_lp2a_catalyst_and_cluster,
    passes_lp2a_fortress_calm_hard_gate,
)


class _DummyExecutor:
    def __init__(self, collat: float = 215.0) -> None:
        self.collat = collat
        self.cancel_calls = []
        self.entry_batch_calls = []

    def get_collateral_balance(self) -> float:
        return self.collat

    def get_open_orders(self):
        return []

    def cancel_order(self, oid: str):
        self.cancel_calls.append(oid)
        return {"canceled": [oid]}

    def get_order_status(self, oid: str):
        return {"id": oid, "status": "LIVE", "size_matched": "0"}

    def post_maker_entry_orders_batch(self, legs):
        self.entry_batch_calls.append(legs)
        return [
            {"success": True, "orderID": f"OID_Y_{len(self.entry_batch_calls)}", "matched_size": 0.0},
            {"success": True, "orderID": f"OID_N_{len(self.entry_batch_calls)}", "matched_size": 0.0},
        ]


class _DummyWS:
    def __init__(self, books: dict) -> None:
        self._books = books

    def get_book_snapshot(self, token_id: str):
        return self._books.get(token_id)


def _make_harvester(ex, cfg: dict, cands: list, books: dict, now_ts: float):
    td = tempfile.TemporaryDirectory()
    cp = Path(td.name) / "v8_lp_cover_floor_candidates.json"
    cp.write_text(json.dumps({"generated_ts": now_ts, "candidates": cands}), encoding="utf-8")
    h = SimpleNamespace(
        dry_run=False,
        executor=ex,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        closed_trades=[],
        _riskless_boxes_cfg=cfg,
        _v8_lp_2a_candidates_path=cp,
        _pos_market_ws=_DummyWS(books),
        _last_known_collateral=ex.collat,
        _ws_books=books,
        live_bankroll=ex.collat,
        total_account_equity=ex.collat,
        max_exposure=250.0,
        _td=td,
    )
    return h


def _seed_dual_buy(h, *, now_f: float, mid: str = "M_TEST", b_yes: float = 0.48, b_no: float = 0.48, q_sh: float = 20.0, meta_extra: dict | None = None):
    sid = f"LP2A_DB_{mid}_1"
    shared = {
        "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "quote_mode": "DUAL_BUY",
        "lp2a_slot_id": sid,
        "side": "BUY",
        "market_id": mid,
        "event_id": f"EV_{mid}",
        "condition_id": f"CID_{mid}",
        "neg_risk": False,
        "fee_rate": 0.0,
        "fee_exponent": 1.0,
        "tick_size": 0.01,
        "question": "Will calm policy happen in 2026?",
        "slug": "calm-policy-2026",
        "posted_shares": q_sh,
        "entry_shares": q_sh,
        "daily_pool_usd": 100.0,
        "rewards_max_spread_cents": 4.5,
        "managed_faml_quoter": True,
        "candle_expiry_ts": now_f + 30 * 86400.0,
        "entry_ts": now_f - 300.0,
        "ts": now_f - 300.0,
        "heartbeat_ts": now_f,
        "live_maker_anchor_inflight": True,
        **(meta_extra or {}),
    }
    h.pending_entry_intents[f"{sid}_YES"] = {
        **shared,
        "outcome": "YES",
        "order_id": "OID_YES_1",
        "entry_order_id": "OID_YES_1",
        "token_id": "TOK_Y",
        "bid_px": b_yes,
        "anchor_bid_px": b_yes,
        "notional_usd": round(q_sh * b_yes, 4),
    }
    h.pending_entry_intents[f"{sid}_NO"] = {
        **shared,
        "outcome": "NO",
        "order_id": "OID_NO_1",
        "entry_order_id": "OID_NO_1",
        "token_id": "TOK_N",
        "bid_px": b_no,
        "anchor_bid_px": b_no,
        "notional_usd": round(q_sh * b_no, 4),
    }
    return sid


class TestV125Priority1AndPriority2(unittest.TestCase):
    def test_01_fortress_hard_gate_vetoes_churn_thin_fresh_and_preserves_calm_megawalls(self) -> None:
        # High-turnover headline (Riemann 4418549: $103.5k/d vol, 1,898 wall) -> HARD BLOCKED
        ok_r, rsn_r = passes_lp2a_fortress_calm_hard_gate(
            1898.3, 103504.76, market_liquidity_usd=23862.35, market_age_hours=1822.0, strict_calm_mode=True
        )
        self.assertFalse(ok_r)
        self.assertIn("HIGH_VOL_GT_25000", rsn_r)

        # Low Fortress armor (2965188: $12,980/d vol, 997 wall, armor=0.077 < 0.15) -> HARD BLOCKED
        ok_a, rsn_a = passes_lp2a_fortress_calm_hard_gate(
            997.3, 12980.0, market_liquidity_usd=13633.0, market_age_hours=3115.0, strict_calm_mode=True
        )
        self.assertFalse(ok_a)
        self.assertIn("LOW_ARMOR_RATIO", rsn_a)

        # Thin liquidity (7215804: $887 liq, 636 wall) -> HARD BLOCKED
        ok_l, rsn_l = passes_lp2a_fortress_calm_hard_gate(
            636.0, 100.86, market_liquidity_usd=887.23, market_age_hours=87.0, strict_calm_mode=True
        )
        self.assertFalse(ok_l)
        self.assertIn("THIN_LIQ_LT_1000", rsn_l)

        # Fresh unseasoned release cliff (7212482: 14h age, $500 liq, 200 wall) -> HARD BLOCKED
        ok_f, rsn_f = passes_lp2a_fortress_calm_hard_gate(
            200.0, 850.0, market_liquidity_usd=500.0, market_age_hours=14.0, strict_calm_mode=True
        )
        self.assertFalse(ok_f)
        self.assertIn("FRESH_MARKET_LT_48H", rsn_f)

        # Geopolitical Strait of Hormuz (7194779) -> BLOCKED in strict_calm_mode
        blk_h, rsn_h, _ = classify_lp2a_catalyst_and_cluster(
            "Will 6+ ships transit the Strait of Hormuz on any day?", strict_calm_mode=True
        )
        self.assertTrue(blk_h)
        self.assertIn("CAT_NEWS_GEOPOLITICS", rsn_h)

        # Mega-wall high-pool exemption (8,900sh wall, $100k vol) -> PASSES
        ok_mw, _ = passes_lp2a_fortress_calm_hard_gate(
            8900.0, 100000.0, market_liquidity_usd=50000.0, market_age_hours=500.0, strict_calm_mode=True
        )
        self.assertTrue(ok_mw)

        # True calm Fortress pools -> ALL PASS
        for name, w, vol, liq, age in (
            ("Lutnick_7179306", 5243.0, 5865.0, 22045.0, 117.5),
            ("MexicoInf_1353325", 768.2, 2588.6, 3091.2, 6906.0),
            ("MexicoInf_1353324", 468.4, 765.6, 1741.0, 6906.0),
            ("Alcaraz_7288138", 2756.7, 511.3, 12374.0, 25.3),
            ("GeneralMills_5730959", 1271.7, 9.36, 1111.1, 964.5),
        ):
            ok_c, rsn_c = passes_lp2a_fortress_calm_hard_gate(
                w, vol, market_liquidity_usd=liq, market_age_hours=age, strict_calm_mode=True
            )
            self.assertTrue(ok_c, f"{name} should pass Fortress hard gate, got {rsn_c}")

    def test_02_phase_a1_fortress_backfill_evacuates_held_high_vol_zero_loss(self) -> None:
        now_f = 1_795_620_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
            "v8_lp_2a_enable_in_place_repeg": True,
        }
        books = {
            "TOK_Y": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 800.0}], "asks": [{"price": 0.51, "size": 500.0}]},
            "TOK_N": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 800.0}], "asks": [{"price": 0.51, "size": 500.0}]},
        }
        cands = [{"market_id": "4418549", "volume_24hr": 103504.76, "market_liquidity_usd": 23862.35, "market_age_hours": 1822.0}]
        ex = _DummyExecutor()
        h = _make_harvester(ex, cfg, cands, books, now_f)
        try:
            _seed_dual_buy(h, now_f=now_f, mid="4418549", b_yes=0.48, b_no=0.48)
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(h.pending_entry_intents, {})
            self.assertEqual(len(ex.entry_batch_calls), 0)
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_FORTRESS_GATE" for c in (res.get("closed") or []))
            )
        finally:
            h._td.cleanup()

    def test_03_phase_a1_instant_wall_shock_midpoint_shock_and_3s_front_exposed(self) -> None:
        now_f = 1_795_621_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
            "v8_lp_2a_enable_in_place_repeg": True,
        }

        # 3a. Wall shock (>=40% drop to <200sh) -> 0s instant cancel without repeg!
        books_w = {
            "TOK_Y": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 250.0}, {"price": 0.48, "size": 270.0}], "asks": [{"price": 0.51, "size": 250.0}]},
            "TOK_N": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 250.0}, {"price": 0.48, "size": 270.0}], "asks": [{"price": 0.51, "size": 250.0}]},
        }
        ex_w = _DummyExecutor()
        h_w = _make_harvester(ex_w, cfg, [], books_w, now_f)
        try:
            _seed_dual_buy(h_w, now_f=now_f, mid="M_WALL", b_yes=0.48, b_no=0.48)
            r1 = step_v8_lp_2a_cover_floor_orchestrator(h_w, now_ts=now_f)
            self.assertEqual(r1.get("closed"), [])
            # Next tick (+1s): YES wall collapses from 500 -> 130sh (>=70% drop, <200sh)!
            books_w["TOK_Y"]["bids"] = [{"price": 0.49, "size": 70.0}, {"price": 0.48, "size": 80.0}]
            for bk in books_w.values():
                bk["_ws_ts"] = now_f + 1.0
                bk["ts"] = now_f + 1.0
            r2 = step_v8_lp_2a_cover_floor_orchestrator(h_w, now_ts=now_f + 1.0)
            self.assertEqual(h_w.pending_entry_intents, {})
            self.assertEqual(len(ex_w.entry_batch_calls), 0)
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_WALL_SHOCK" for c in (r2.get("closed") or []))
            )
        finally:
            h_w._td.cleanup()

        # 3b. Midpoint shock (>=2 ticks single poll) -> 0s instant cancel without repeg!
        books_m = {
            "TOK_Y": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 500.0}], "asks": [{"price": 0.51, "size": 500.0}]},
            "TOK_N": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 500.0}], "asks": [{"price": 0.51, "size": 500.0}]},
        }
        ex_m = _DummyExecutor()
        h_m = _make_harvester(ex_m, cfg, [], books_m, now_f)
        try:
            _seed_dual_buy(h_m, now_f=now_f, mid="M_MID", b_yes=0.48, b_no=0.48)
            step_v8_lp_2a_cover_floor_orchestrator(h_m, now_ts=now_f)
            books_m["TOK_Y"].update({"best_bid": 0.52, "best_ask": 0.54, "bids": [{"price": 0.52, "size": 500.0}, {"price": 0.51, "size": 500.0}], "asks": [{"price": 0.54, "size": 500.0}]})
            books_m["TOK_N"].update({"best_bid": 0.46, "best_ask": 0.48, "bids": [{"price": 0.46, "size": 500.0}, {"price": 0.45, "size": 500.0}], "asks": [{"price": 0.48, "size": 500.0}]})
            for bk in books_m.values():
                bk["_ws_ts"] = now_f + 1.0
                bk["ts"] = now_f + 1.0
            r_mid = step_v8_lp_2a_cover_floor_orchestrator(h_m, now_ts=now_f + 1.0)
            self.assertEqual(h_m.pending_entry_intents, {})
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_MID_SHOCK" for c in (r_mid.get("closed") or []))
            )
        finally:
            h_m._td.cleanup()

        # 3c. Configurable 3.0s front-exposure timeout (fires at T+3.5s, NOT waiting 15s!)
        books_f = {
            "TOK_Y": {"best_bid": 0.48, "best_ask": 0.50, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.48, "size": 30.0}, {"price": 0.47, "size": 600.0}], "asks": [{"price": 0.50, "size": 300.0}]},
            "TOK_N": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 400.0}, {"price": 0.48, "size": 500.0}], "asks": [{"price": 0.51, "size": 300.0}]},
        }
        ex_f = _DummyExecutor()
        h_f = _make_harvester(ex_f, cfg, [], books_f, now_f)
        try:
            _seed_dual_buy(h_f, now_f=now_f, mid="M_FE3", b_yes=0.48, b_no=0.48, meta_extra={"rewards_max_spread_cents": 2.5})
            r_t0 = step_v8_lp_2a_cover_floor_orchestrator(h_f, now_ts=now_f)
            self.assertEqual(r_t0.get("closed"), [])
            for bk in books_f.values():
                bk["_ws_ts"] = now_f + 3.5
                bk["ts"] = now_f + 3.5
            r_t3 = step_v8_lp_2a_cover_floor_orchestrator(h_f, now_ts=now_f + 3.5)
            self.assertEqual(h_f.pending_entry_intents, {})
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_FRONT_EXPOSED_15S" for c in (r_t3.get("closed") or []))
            )
        finally:
            h_f._td.cleanup()

    def test_04_b2_sp2_unconditional_preemption_immunity_and_sp2_stalker_exemption(self) -> None:
        now_t = 1_795_622_000.0
        ev_b2 = threading.Event()
        ev_sp2 = threading.Event()
        harv = SimpleNamespace(
            dry_run=False,
            active_positions={},
            pending_entry_intents={
                "int_b2": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_B2",
                    "sleeve_source": "B2_BARRIER_NO_LOCK",
                    "anchor_bid_px": 0.960,
                    "effective_velocity_bps_hr": 50.0,
                    "ts": now_t - 3600.0,
                    "notional_usd": 7.50,
                    "market_id": "m_b2",
                },
                "int_sp2": {
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_SP2",
                    "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                    "anchor_bid_px": 0.970,
                    "effective_velocity_bps_hr": 80.0,
                    "ts": now_t - 3600.0,
                    "notional_usd": 7.50,
                    "market_id": "m_sp2",
                },
            },
            _maker_anchor_preempt_events={"K_B2": ev_b2, "K_SP2": ev_sp2},
        )
        # Passive carry (BOND1/MKR_LOCK1) MUST NEVER preempt B2 or SP2 even at huge edge/velocity!
        for p_sl in ("BOND1_UMA_RESOLUTION_CARRY", "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "BOND2_INTRADAY_CARRY"):
            _, k_hit = select_sll_velocity_preempt_target(
                harv,
                cand_edge_hr=5000.0,
                vel_mult=1.50,
                now_pe=now_t,
                cand_sleeve=p_sl,
                cand_edge_bps=800.0,
            )
            self.assertEqual(k_hit, "", f"{p_sl} must NEVER preempt B2/SP2")

        # Non-fat (<200bps) taker arb & LP_2A cash sweep MUST NEVER cross-market evict B2 or SP2!
        cnt_thin, sel_thin = preempt_makers_for_instant_taker_arb(
            harv,
            reason="C1_THIN_ARB",
            target_market_ids={"m_other"},
            cand_net_cost=0.990,
            free_cash_hint=5.0,
            target_arb_cash_usd=20.0,
            min_fallback_cash_usd=15.0,
            force_cross_market_when_low_cash=True,
            now_ts=now_t,
        )
        self.assertEqual(cnt_thin, 0)
        self.assertEqual(sel_thin, set())

        cnt_lp, sel_lp = preempt_makers_for_instant_taker_arb(
            harv,
            reason="LP_2A_HIGH_YIELD_REWARDS",
            target_market_ids=set(),
            cand_net_cost=0.950,
            free_cash_hint=5.0,
            target_arb_cash_usd=25.0,
            min_fallback_cash_usd=20.0,
            force_cross_market_when_low_cash=True,
            now_ts=now_t,
        )
        self.assertEqual(cnt_lp, 0)
        self.assertEqual(sel_lp, set())
        self.assertFalse(ev_b2.is_set())
        self.assertFalse(ev_sp2.is_set())

        # EVENT_STALKER_COOLDOWN on an NBA game blocks BOND1 sibling, but NEVER blocks SP2_NBA_ENDGAME_LOCK!
        h_ev = SimpleNamespace(
            dry_run=False,
            enforce_event_concentration_cap=True,
            active_positions={},
            pending_entry_intents={},
            _prepost_sll_events={},
            _sll_event_stalk_until={"EVT:NBA_GAME_1": now_t + 250.0},
            _last_known_collateral=210.0,
            live_bankroll=210.0,
            total_account_equity=210.0,
        )
        ok_b1, rsn_b1, _, _ = check_per_event_concentration_cap(
            h_ev,
            {"event_id": "NBA_GAME_1", "market_id": "M_NBA_1", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "box_type": "SINGLE_LEG_MAKER_LOCK"},
            market_ids=["M_NBA_1"],
            now_ts=now_t,
        )
        self.assertFalse(ok_b1)
        self.assertEqual(rsn_b1, "EVENT_STALKER_COOLDOWN")

        ok_sp2, rsn_sp2, _, _ = check_per_event_concentration_cap(
            h_ev,
            {"event_id": "NBA_GAME_1", "market_id": "M_NBA_2", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "box_type": "SINGLE_LEG_MAKER_LOCK"},
            market_ids=["M_NBA_2"],
            now_ts=now_t,
        )
        self.assertTrue(ok_sp2, f"SP2_NBA_ENDGAME_LOCK must be exempt from EVENT_STALKER_COOLDOWN, got {rsn_sp2}")

    def test_05_s2_tier1_pre_099_maker_window_54s(self) -> None:
        exp_ts = 1_795_623_060.0
        now_53 = exp_ts - 53.0  # 7s into the 60s TWAP window (53s remaining)
        open_px = 90000.0
        # Build clean steady upward move (+60 bps above open -> z ~ 2.43, p_model ~ 0.9925)
        ticks = [(exp_ts - 120.0 + i, open_px * 1.0060 + (i % 2) * 1.0) for i in range(68)]
        # Maker mode at 53s on Tier-1 BTC -> VALID
        res_mk = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_px,
            expiry_ts=exp_ts,
            now_ts=now_53,
            rtds_ticks=ticks,
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.90,
            down_ask=0.10,
            min_net_edge=0.0025,
            min_lock_prob=0.965,
            maker_mode=True,
            guarded_r1_band=True,
        )
        self.assertIsNotNone(res_mk)
        self.assertEqual(res_mk["direction"], "UP")
        self.assertGreaterEqual(float(res_mk["p_model"]), 0.965)

        # Taker mode at 53s -> STILL REJECTED (taker remains <= 50s!)
        res_tk = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_px,
            expiry_ts=exp_ts,
            now_ts=now_53,
            rtds_ticks=ticks,
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.95,
            down_ask=0.06,
            min_net_edge=0.014,
            min_lock_prob=0.965,
            maker_mode=False,
            guarded_r1_band=True,
        )
        self.assertIsNone(res_tk)

        # Tier-3 DOGE at 53s -> REJECTED
        res_t3 = evaluate_s2_rtds_exact_twap_integrator(
            asset="DOGE",
            open_price=0.20,
            expiry_ts=exp_ts,
            now_ts=now_53,
            rtds_ticks=[(t, 0.201) for t, _ in ticks],
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.90,
            down_ask=0.10,
            min_net_edge=0.0025,
            min_lock_prob=0.965,
            maker_mode=True,
            guarded_r1_band=True,
        )
        self.assertIsNone(res_t3)

        # maybe_emit_s2_live_locks emits Maker at 53s for win_bid=0.960 <= 0.975, skips at 0.985 > 0.975
        emitted = []
        spec = SimpleNamespace(
            asset="BTC",
            horizon="5m",
            market_id="M_S2_53",
            condition_id="C_S2_53",
            up_token="TU",
            down_token="TD",
            end_ts=exp_ts,
            twap_lookback_sec=60,
            fee_rate=0.0,
            fee_exponent=1.0,
            neg_risk=False,
            order_version=2,
        )
        daemon = SimpleNamespace(
            _best_ask_sz=lambda bk: (min((float(a["price"]) for a in (bk.get("asks") or [])), default=1.0), 100.0),
            emit_live_single_leg_maker_lock_candidate=lambda **kw: (emitted.append(kw) or True),
        )
        fake_snap = {
            "riskless_boxes": {
                "strict_pure_riskless_mode": True,
                "enable_guarded_r1_canaries_live": True,
                "enable_guarded_r1_fillable_bands": True,
                "enable_s2_twap_lock_live": True,
                "r1_min_p_model_fillable": 0.965,
                "paused_riskless_sleeves": [],
            }
        }
        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", SimpleNamespace(snapshot=fake_snap)):
            ok_low = maybe_emit_s2_live_locks(
                daemon,
                spec=spec,
                rem_sec=53.0,
                eval_now=now_53,
                k_open=open_px,
                samples=ticks,
                off_twap_60=None,
                bks_s2={
                    "TU": {"bids": [{"price": 0.96, "size": 50.0}], "asks": [{"price": 0.98, "size": 50.0}]},
                    "TD": {"bids": [{"price": 0.02, "size": 50.0}], "asks": [{"price": 0.04, "size": 50.0}]},
                },
            )
            self.assertTrue(ok_low)
            self.assertEqual(len(emitted), 1)

            emitted.clear()
            ok_high = maybe_emit_s2_live_locks(
                daemon,
                spec=spec,
                rem_sec=53.0,
                eval_now=now_53,
                k_open=open_px,
                samples=ticks,
                off_twap_60=None,
                bks_s2={
                    "TU": {"bids": [{"price": 0.985, "size": 50.0}], "asks": [{"price": 0.99, "size": 50.0}]},
                    "TD": {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.02, "size": 50.0}]},
                },
            )
            self.assertFalse(ok_high)
            self.assertEqual(len(emitted), 0)

    def test_06_projections_merges_ft_live_funnel_and_r0_r1_rewards_attribution(self) -> None:
        now_ts = datetime(2026, 11, 24, 18, 0, 0, tzinfo=timezone.utc).timestamp()
        live_st = {
            "live_bankroll": 210.62,
            "total_account_equity": 210.62,
            "live_riskless_funnel": {"ws_watch_tokens": 1285, "ws_snipe_emitted": 0},
            "ft_live_funnel": {"maker_posted": 12627, "maker_filled": 130, "taker_evaluated": 824, "taker_executed": 14},
            "active_positions": {},
            "pending_entry_intents": {},
            "closed_positions": [
                {"strategy_id": "BOND1_UMA_RESOLUTION_CARRY", "shares": 20.0, "notional_usd": 19.60, "net_pnl_usd": 0.40, "settled_at_utc": now_ts - 3600.0},
                {"strategy_id": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "shares": 10.0, "notional_usd": 9.80, "net_pnl_usd": 0.20, "settled_at_utc": now_ts - 7200.0},
                {"strategy_id": "LP_2A_COVER_FLOOR_COMPLETE_SET", "shares": 20.0, "notional_usd": 19.60, "net_pnl_usd": -1.50, "settled_at_utc": now_ts - 5400.0},
            ],
        }
        lp_rew = {
            "today_utc_date": "2026-11-24",
            "today_usd": 8.30,
            "yesterday_utc_date": "2026-11-23",
            "yesterday_usd": 7.60,
            "trailing_7d_usd": 23.59,
            "daily_usd": {"2026-11-22": 7.69, "2026-11-23": 7.60, "2026-11-24": 8.30},
        }
        merged = pdp.merge_live_riskless_funnel(live_st)
        self.assertEqual(merged["maker_posted"], 12627)
        self.assertEqual(merged["maker_filled"], 130)
        self.assertEqual(merged["taker_evaluated"], 824)
        self.assertEqual(merged["taker_executed"], 14)
        self.assertEqual(merged["ws_watch_tokens"], 1285)

        rr = pdp.compute_empirical_realized_runrate(live_st, 210.62, now_ts=now_ts, lp_rewards_ledger=lp_rew)
        b24 = rr["window_24h"]["bucket_breakdown"]
        self.assertAlmostEqual(b24["r0_realized_pnl_usd"], 0.40, places=4)
        self.assertAlmostEqual(b24["r1_realized_pnl_usd"], 0.20, places=4)
        self.assertAlmostEqual(b24["rewards_gross_usd"], 8.30, places=4)
        self.assertAlmostEqual(b24["rewards_scratch_pnl_usd"], -1.50, places=4)
        self.assertAlmostEqual(b24["rewards_net_usd"], 6.80, places=4)

        b72 = rr["window_72h"]["bucket_breakdown"]
        self.assertAlmostEqual(b72["rewards_gross_usd"], 23.59, places=4)
        self.assertEqual(b72["rewards_days_observed"], 3)

        proj = pdp.build_live_projections(
            days=30,
            live_state_override=live_st,
            lp_rewards_ledger_override=lp_rew,
        )
        self.assertEqual(proj["calibration_diagnostics"]["maker_posted_obs"], 12627)
        self.assertEqual(proj["calibration_diagnostics"]["maker_filled_obs"], 130)
        self.assertIn("r0_r1_rewards_attribution", proj)
        self.assertIn("projected_daily_p50_breakdown", proj["r0_r1_rewards_attribution"])
        self.assertIn("day_1", proj["r0_r1_rewards_attribution"]["projected_daily_p50_breakdown"])

    def test_09_v1251_low_armor_ws_flicker_debounced_30s_and_600s_cooldown(self) -> None:
        # Regression for 2026-11-24 18:22-18:54Z live slot starvation: a 100ms WS wall flicker on
        # healthy Mexico Inflation (1353325: vol=$2,599, liq=$2,015) previously evicted at 0s and applied
        # a 3,600s ban, starving LP_2A down to 2/8 slots. Must debounce LOW_ARMOR for 30s and cap cooldown at 600s.
        now_f = 1_795_630_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
            "v8_lp_2a_enable_in_place_repeg": True,
        }
        # Flickered wall=350sh -> 350/2599=0.1347 < 0.15 (LOW_ARMOR_RATIO), still >= 300sh safe wall
        flicker_books = {
            "TOK_Y": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 150.0}, {"price": 0.48, "size": 220.0}], "asks": [{"price": 0.51, "size": 500.0}]},
            "TOK_N": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                      "bids": [{"price": 0.49, "size": 150.0}, {"price": 0.48, "size": 220.0}], "asks": [{"price": 0.51, "size": 500.0}]},
        }
        ex = _DummyExecutor()
        h = _make_harvester(ex, cfg, [], flicker_books, now_f)
        try:
            _seed_dual_buy(
                h, now_f=now_f, mid="1353325", b_yes=0.48, b_no=0.48,
                meta_extra={"volume_24hr": 2599.0, "market_liquidity_usd": 2015.0, "market_age_hours": 6907.0},
            )
            # Tick 0 (0s): flicker must NOT immediately evacuate!
            r0 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(r0.get("closed"), [])
            self.assertEqual(len(h.pending_entry_intents), 2)

            # Tick 1 (+15s): still < 30s -> stays alive!
            for bk in flicker_books.values():
                bk["_ws_ts"] = now_f + 15.0
                bk["ts"] = now_f + 15.0
            r1 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 15.0)
            self.assertEqual(r1.get("closed"), [])
            self.assertEqual(len(h.pending_entry_intents), 2)

            # Tick 2 (+31s): sustained >= 30s -> cleanly evacuates at $0.00 loss with 600s (NOT 3600s!) cooldown!
            for bk in flicker_books.values():
                bk["_ws_ts"] = now_f + 31.0
                bk["ts"] = now_f + 31.0
            r2 = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 31.0)
            self.assertEqual(h.pending_entry_intents, {})
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_FORTRESS_GATE" for c in (r2.get("closed") or []))
            )
            cd_until = float((h.__dict__.get("_v8_lp_2a_reentry_cd") or {}).get("1353325") or 0.0)
            self.assertAlmostEqual(cd_until - (now_f + 31.0), 600.0, delta=2.0)
        finally:
            h._td.cleanup()

    def test_09_r1_b2_sp2_s2_per_market_cap_prevents_double_entry_stacking(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _hv__finish_single_leg_lock,
            compute_sll_entry_budget,
        )

        now_f = 1_795_579_585.0
        rb = {
            "gatling_enabled": True,
            "r1_max_nav_pct": 0.03,
            "b2_canary_clip_cap_usd": 7.50,
            "sp2_canary_clip_cap_usd": 7.50,
            "s2_max_candle_nav_pct": 0.03,
            "max_correlated_oracle_event_nav_pct": 0.15,
        }
        gsn = {"riskless_boxes": rb, "bond1_maker": rb}
        h = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            _last_known_collateral=212.49,
            max_exposure=250.0,
            risk_config={"d1_box_max_budget_usd": 250.0},
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            closed_trades=[],
            _is_v5_unleashed_active=lambda: True,
            executor=SimpleNamespace(
                client=None,
                get_collateral_balance=lambda: 212.49,
                get_market_book=lambda tok: (
                    {"asks": [{"price": 0.955, "size": 50.0}], "bids": [{"price": 0.95, "size": 50.0}]}
                    if tok == "TOK_NO"
                    else {"asks": [{"price": 0.05, "size": 50.0}], "bids": [{"price": 0.01, "size": 50.0}]}
                ),
            ),
        )
        # 1) Flat on 7302126: B2 maker budget gets full 3% NAV clip (~$6.37)
        b_flat, open_0, _ = compute_sll_entry_budget(
            h, "B2_BARRIER_NO_LOCK", "7302126", 212.49, True, True, rb, h.risk_config, gsn, 3600.0, now_f
        )
        self.assertEqual(open_0, 0.0)
        self.assertGreaterEqual(b_flat, 5.50)
        self.assertLessEqual(b_flat, 7.50)

        # 2) Already holding $5.82 on mkt=7302126 (live SOL double-entry bug!):
        #    BOTH B2 maker AND B2 taker MUST subtract existing_mkt_u from the 3% NAV cap -> < $1.00 headroom (BLOCKED!)
        h.active_positions["LOCK1_LIVE_SOL_1795582800_02126"] = {
            "market_id": "7302126",
            "event_id": "LOCK1_LIVE_SOL_1795582800_02126",
            "sleeve": "B2_BARRIER_NO_LOCK",
            "box_type": "SINGLE_LEG_LOCK",
            "status": "POSITION_CONFIRMED",
            "hold_to_maturity_lock": True,
            "inventory_reconciled": True,
            "notional_usd": 5.82,
            "entry_shares": 6.02,
            "entry_price": 0.966,
            "entry_ts": now_f - 230.0,
            "candle_expiry_ts": now_f + 3400.0,
        }
        b_dup_mkr, open_1, _ = compute_sll_entry_budget(
            h, "B2_BARRIER_NO_LOCK", "7302126", 212.49, True, True, rb, h.risk_config, gsn, 3400.0, now_f
        )
        self.assertAlmostEqual(open_1, 5.82, places=2)
        self.assertLess(b_dup_mkr, 1.50, f"B2 maker MUST NOT stack above 3% NAV per market, got budget=${b_dup_mkr:.2f}")

        # Pure-R0 BOND1 still scales above $5.82 normally (no regression on R0 multi-clip scaling)
        b_r0, _, _ = compute_sll_entry_budget(
            h, "BOND1_UMA_RESOLUTION_CARRY", "7302126", 212.49, True, True, rb, h.risk_config, gsn, 3400.0, now_f
        )
        self.assertGreater(b_r0, 10.0)

        # Taker path (_hv__finish_single_leg_lock) MUST reject second B2 clip on same market_id!
        cand_dup = {
            "box_id": "LOCK1_LIVE_SOL_1795582800_02126_4965",
            "market_id": "7302126",
            "event_id": "LOCK1_LIVE_SOL_1795582800_02126_4965",
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "leg_a_token_id": "TOK_NO",
            "leg_a_opp_token_id": "TOK_YES",
            "leg_a_condition_id": "CID_SOL",
            "leg_a_fee_rate": 0.0,
            "leg_a_fee_exponent": 1.0,
            "box_cost_net": 0.955,
            "max_box_cost_net": 0.985,
            "expiry_ts": now_f + 3400.0,
            "ts_unix": now_f,
            "hold_to_maturity": True,
        }
        with patch("src.polymarket_research.riskless_protocol_v2_expansion.GLOBAL_GOVERNANCE_MANAGER", SimpleNamespace(snapshot=gsn)):
            res_tkr = _hv__finish_single_leg_lock(
                h, cand_dup, "B2_BARRIER_NO_LOCK", "TOK_NO", "7302126", "DEDUPE_SOL2", {}, now_f, h.risk_config, own_grad=True
            )
        self.assertFalse(res_tkr.get("executed"))
        self.assertIn(
            res_tkr.get("reason"),
            {"MARKET_ALREADY_OCCUPIED", "INSUFFICIENT_BOX_COLLATERAL_HEADROOM"},
        )


if __name__ == "__main__":
    unittest.main()
