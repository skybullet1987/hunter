"""
PCL-086 Regression Suite:
  1. Live Early-TP In-Place TTL Renewal (`graduated_tournament_live_executor.py`):
     - Renews `tp_posted_ts` in place (`RESTING_TP_TTL_RENEWED`) preserving `exit_order_id` and
       FIFO ask queue priority when `_tp_ttl` (600s) elapses on a competitive top-of-ask sell limit,
       instead of canceling + imposing an unquoted gap + resetting FIFO queue (`7644078` 15x loop).
     - Still cancels immediately when outbid on ask, on boundary drop, near expiry (`T-300s`),
       or for `NEG_EV_SALVAGE_MAKER`.
  2. Live Maker Buried Backoff (`graduated_tournament_live_executor.py`):
     - Records per-market buried price backoff (`_grad_tourn_buried_backoff`) on `BURIED_*` cancel
       and blocks repeating `[buried_px - tick, buried_px]` repost loops (`7645393` 16x loop), while
       permitting stepping strictly higher to `buried_px + tick` inside net edge or after cooldown expiry.
  3. Unsellable Sub-5.0 Share Post-Partial-TP Residual Slot Exemption (`graduated_tournament_live_executor.py`):
     - Marks `partially_tp_exited=True` on `EARLY_TP_MAKER_PARTIAL` and exempts non-disputed
       `0 < shares < 5.0` residuals (`7580430` `0.89 sh`) from blocking `barbell_max_open_slots`
       while still counting `cost_usd` in `eng_used` and Scenario Wall caps.
  4. Shadow Structural Bleed Isolation (`scripts/barbell_shadow_arena.py`):
     - Pauses Kalshi CLI-vs-METAR weather (`KALSHI_WEATHER_ORACLE_{MAKER,TAKER}`), >14.5d T5B macro
       (e.g. Jan-2027 Fed markets missing inline `tte_days`), thin < 250 bps T5B US Sports maker
       noise, and lagged `T7E` Up/Down (`UPDOWN_INTRADAY_BS_DRIFT`) in production `main()`, while
       preserving unit test defaults and `CRYPTO_PRICE_PARTITION_LOBO`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys as _sys
import tempfile
import types
import unittest

_REPO_ROOT_PCL086 = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_PCL086 not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_PCL086)
import tests  # noqa: F401

from scripts.barbell_shadow_arena import (
    BarbellShadowArena,
    L2BookSnapshot,
    PAUSED_LIVE_SHADOW_SUBENGINES,
    PAUSED_LIVE_SHADOW_TRACKS,
)
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.graduated_tournament_live_executor import (
    _is_locked_near_par_settlement_receivable,
    step_v14_graduated_tournament_orchestrator,
)


def _obk(bid_lvls: list[tuple[float, float]], ask_lvls: list[tuple[float, float]], now_ts: float = 1796640000.0, *, tick: float = 0.01) -> dict:
    return {
        "bids": [{"price": str(p), "size": str(s)} for p, s in bid_lvls],
        "asks": [{"price": str(p), "size": str(s)} for p, s in ask_lvls],
        "tick_size": str(tick),
        "_ws_ts": now_ts,
    }


def _obk1(bid: float, ask: float, now_ts: float = 1796640000.0, *, bid_sz: float = 100.0, ask_sz: float = 100.0) -> dict:
    return _obk([(bid, bid_sz)], [(ask, ask_sz)], now_ts=now_ts)


def _pair_shadow_bks(yt: str, nt: str, y_bid: float, y_ask: float, now_ts: float) -> dict[str, L2BookSnapshot]:
    return {
        yt: L2BookSnapshot(token_id=yt, bids=[(y_bid, 100.0)], asks=[(y_ask, 100.0)], ts=now_ts),
        nt: L2BookSnapshot(token_id=nt, bids=[(round(1.0 - y_ask, 4), 100.0)], asks=[(round(1.0 - y_bid, 4), 100.0)], ts=now_ts),
    }


class _PCL086StubExecutor:
    def __init__(self, *, bankroll: float = 250.0, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.tp_sell_posts: list[dict] = []
        self.canceled: list[str] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []
        self.order_statuses: dict[str, dict] = {}
        self.cancel_matched_by_oid: dict[str, float] = {}

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        st = self.order_statuses.get(str(oid))
        return dict(st) if isinstance(st, dict) else {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        s_oid = str(oid)
        self.canceled.append(s_oid)
        m_sz = float(self.cancel_matched_by_oid.get(s_oid, 0.0))
        return {"is_canceled": True, "outcome": "CANCELED", "matched": m_sz}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        if reservation_id:
            self.released.append(str(reservation_id))

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        rid = reservation_id or f"RES_{len(self.reserved) + 1}"
        self.reserved.append((str(token_id), float(size), str(rid)))
        return rid

    def post_maker_entry_order(self, **kwargs):
        self.maker_posts.append(dict(kwargs))
        oid = f"MKR_{len(self.maker_posts)}"
        return {"success": True, "order_id": oid, "orderID": oid, "price": kwargs.get("price"), "shares": kwargs.get("size")}

    def post_passive_maker_order(self, **kwargs):
        self.tp_sell_posts.append(dict(kwargs))
        oid = f"TP_{len(self.tp_sell_posts)}"
        return {"success": True, "order_id": oid, "orderID": oid, "price": kwargs.get("price"), "shares": kwargs.get("size")}


def _mk_harv_086(
    bankroll: float = 220.0,
    *,
    positions: dict | None = None,
    quotes: dict | None = None,
    **cfg_overrides,
) -> tuple[types.SimpleNamespace, _PCL086StubExecutor]:
    ex = _PCL086StubExecutor(bankroll=bankroll, dry_run=True)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "enable_graduated_early_tp_recycling": True,
        "enable_barbell_t5b_weather_live": False,
        "enable_r1_daily_loss_breaker": False,
        "graduated_early_tp_min_roi": 0.40,
        "graduated_early_tp_min_gain_px": 0.08,
        "graduated_early_tp_fair_edge_margin": 0.02,
        "graduated_early_tp_near_par_bid": 0.92,
        "graduated_early_tp_quote_ttl_sec": 600.0,
        "graduated_early_tp_cancel_cooldown_sec": 15.0,
        "graduated_early_tp_drift_min_rest_sec": 15.0,
        "graduated_buried_repost_cooldown_sec": 300.0,
        "barbell_graduated_tracks": [
            "T4G_ESPORTS_BO3_MATH_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        ],
        "graduated_wave1_allowed_barbell_tracks": [
            "T4G_ESPORTS_BO3_MATH_RV",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        ],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_canary_max_nav_pct": 0.05,
        "non_r0_max_per_factor_direction_usd": 40.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.25,
        "non_r0_max_per_macro_factor_usd": 80.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.45,
        "non_r0_max_total_open_exposure_usd": 140.0,
        "graduated_daily_max_net_loss_usd": 20.0,
        "graduated_daily_max_gross_loss_usd": 30.0,
        "graduated_daily_max_losses_per_sleeve": 5,
        "gatling_fast_gun_reserve_usd": 15.0,
    }
    rb.update(cfg_overrides)
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="HYPER_GROWTH",
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes=quotes if quotes is not None else {},
        _grad_tourn_open_positions=positions if positions is not None else {},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_tp_cancel_cd={},
        _grad_tourn_early_exit_lockouts={},
        _grad_tourn_resolved_signals={},
        _grad_tourn_auto_paused_tracks={},
        save_state=lambda: None,
    )
    harv.control_plane = UnifiedExecutionCoordinator(harv)
    return harv, ex


class TestPCL086TPBackoffSlotsAndShadowLeaks(unittest.TestCase):
    def test_01_resting_tp_ttl_renews_in_place_and_cancels_when_outbid_or_salvage(self) -> None:
        import json

        now_f = 1796640000.0
        # Case A1: CONVERGED_PROFIT_TAKE ask at 0.30 is STILL top-of-ask (bid=0.29, ask=0.30) with fresh fair prob -> RENEW!
        pos_healthy = {
            "slot_id": "GTRN_7644078",
            "market_id": "7644078_SYNTH",
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "side": "NO",
            "token_id": "T_7644078_N",
            "shares": 18.0,
            "entry_px": 0.27,
            "cost_usd": 4.86,
            "p_side_model": 0.30,
            "end_ts": now_f + 3600.0,
            "entry_ts": now_f - 900.0,
            "exit_order_id": "TP_KEEP_FIFO_1",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.30,
            "tp_posted_ts": now_f - 605.0,
            "tp_trigger_bid": 0.29,
            "tp_reason": "CONVERGED_PROFIT_TAKE",
            "_override_tp_book": _obk1(0.29, 0.30, now_f),
        }
        with tempfile.TemporaryDirectory() as td:
            fp_path = Path(td) / "barbell_live_fair_probs.json"
            fp_path.write_text(json.dumps({
                "updated_ts": now_f - 10.0,
                "markets_by_track": {
                    "7644078_SYNTH": {
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {"p_yes": 0.70, "ts": now_f - 10.0},
                    },
                },
            }), encoding="utf-8")
            harv, ex = _mk_harv_086(positions={"7644078_SYNTH": dict(pos_healthy)})
            res = step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now_f, signals_override=[], fair_probs_path=fp_path,
            )
            self.assertEqual(ex.canceled, [], "Competitive top-of-ask TP order must renew in place instead of canceling")
            self.assertEqual(ex.tp_sell_posts, [])
            pos_after_r = harv._grad_tourn_open_positions["7644078_SYNTH"]
            self.assertEqual(pos_after_r.get("exit_order_id"), "TP_KEEP_FIFO_1")
            self.assertAlmostEqual(pos_after_r.get("tp_posted_ts"), now_f - 605.0, places=2)
            self.assertAlmostEqual(pos_after_r.get("tp_ttl_renewed_ts"), now_f, places=2)
            self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in res.get("actions", [])))

            # 2s after renewal, ask drifts down past resting sell -> genuine TP age (>15s) allows immediate cancel (NOT masked!)
            pos_after_r["_override_tp_book"] = _obk1(0.28, 0.285, now_f + 2.0)
            step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 2.0, signals_override=[], fair_probs_path=fp_path)
            self.assertIn("TP_KEEP_FIFO_1", ex.canceled)

            # Case B: Best ask dropped 1 tick BELOW our resting sell (0.29 < 0.30) -> MUST NOT renew, cancels at TTL!
            pos_outbid = {**pos_healthy, "exit_order_id": "TP_OUTBID_2", "_override_tp_book": _obk1(0.28, 0.29, now_f)}
            harv_b, ex_b = _mk_harv_086(positions={"7644078_SYNTH": pos_outbid})
            step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f, signals_override=[], fair_probs_path=fp_path)
            self.assertIn("TP_OUTBID_2", ex_b.canceled)

            # Case C: NEG_EV_SALVAGE_MAKER MUST NEVER renew via TTL!
            pos_salv = {**pos_healthy, "exit_order_id": "TP_SALVAGE_3", "tp_reason": "NEG_EV_SALVAGE_MAKER"}
            harv_c, ex_c = _mk_harv_086(positions={"7644078_SYNTH": pos_salv})
            step_v14_graduated_tournament_orchestrator(harv_c, now_ts=now_f, signals_override=[], fair_probs_path=fp_path)
            self.assertIn("TP_SALVAGE_3", ex_c.canceled)

            # Case D: Missing/stale fair_probs MUST fail closed on CONVERGED_PROFIT_TAKE!
            stale_fp = Path(td) / "stale_fp.json"
            stale_fp.write_text(json.dumps({"updated_ts": now_f - 1000.0, "markets_by_track": {}}), encoding="utf-8")
            pos_stale_fp = {**pos_healthy, "exit_order_id": "TP_STALE_FP"}
            harv_d, ex_d = _mk_harv_086(positions={"7644078_SYNTH": pos_stale_fp})
            step_v14_graduated_tournament_orchestrator(harv_d, now_ts=now_f, signals_override=[], fair_probs_path=stale_fp)
            self.assertIn("TP_STALE_FP", ex_d.canceled)

        # Case A2: CONVEX_ROI_LOCK (ep=0.41 -> bid=0.58, ask=0.59, >=40% ROI) renews in place even WITHOUT fair_probs!
        pos_roi = {
            **pos_healthy,
            "market_id": "7580430_ROI",
            "entry_px": 0.41,
            "p_side_model": 0.45,
            "exit_order_id": "TP_ROI_KEEP",
            "target_exit_price": 0.59,
            "tp_trigger_bid": 0.58,
            "tp_reason": "CONVEX_ROI_LOCK",
            "_override_tp_book": _obk1(0.58, 0.59, now_f),
        }
        harv_r, ex_r = _mk_harv_086(positions={"7580430_ROI": pos_roi})
        res_r = step_v14_graduated_tournament_orchestrator(harv_r, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_r.canceled, [])
        self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in res_r.get("actions", [])))

        # Case A3: T3E deterministic near-par lock with 0.01 Gamma tick at 0.992/0.994 sub-cent CLOB renews at 0.993!
        pos_t3e = {
            **pos_healthy,
            "market_id": "7649999_T3E",
            "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
            "live_sleeve": "BARBELL_T3E_METAR_LOCK",
            "entry_px": 0.90,
            "p_side_model": 0.99,
            "exit_order_id": "TP_T3E_SUBCENT",
            "target_exit_price": 0.993,
            "tp_trigger_bid": 0.992,
            "tp_reason": "NEAR_PAR_LOCK",
            "_override_tp_book": _obk([(0.992, 50.0)], [(0.994, 50.0)], now_f, tick=0.01),
        }
        harv_t3, ex_t3 = _mk_harv_086(positions={"7649999_T3E": pos_t3e})
        res_t3 = step_v14_graduated_tournament_orchestrator(harv_t3, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_t3.canceled, [])
        self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in res_t3.get("actions", [])))

    def test_02_buried_maker_backoff_stops_repeat_180s_loop_while_allowing_stepup(self) -> None:
        now_f = 1796640000.0
        tok_n = "T_7645393_N"
        buried_bk = _obk([(0.37, 25.0), (0.36, 40.0)], [(0.38, 50.0)], now_ts=now_f)
        quote_rec = {
            "order_id": "Q_7645393_1",
            "market_id": "7645393",
            "source": "BARBELL",
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
            "side": "NO",
            "token_id": tok_n,
            "limit_px": 0.36,
            "shares": 25.0,
            "notional_usd": 9.0,
            "quoted_ts": now_f - 185.0,
            "buried_1tick_since_ts": now_f - 185.0,
            "quote_ttl_sec": 3600.0,
            "end_ts": now_f + 3600.0,
            "game_start_ts": now_f + 3600.0,
            "p_side_model": 0.39,
            "question": "Dota 2 Test BO3",
            "_override_book": buried_bk,
        }
        harv, ex = _mk_harv_086(quotes={"7645393": quote_rec})
        bounce_bk = _obk1(0.36, 0.37, now_f, bid_sz=20.0, ask_sz=50.0)
        sig_bounce = {
            "source": "BARBELL",
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "signal_id": "SIG_B_1",
            "emitted_ts": now_f,
            "market_id": "7645393",
            "token_id": tok_n,
            "side": "NO",
            "order_version": 2,
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.36,
            "p_side_model": 0.39,
            "end_ts": now_f + 3600.0,
            "game_start_ts": now_f + 3600.0,
            "question": "Dota 2 Test BO3",
            "_override_book": bounce_bk,
        }
        res1 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_bounce])
        self.assertIn("Q_7645393_1", ex.canceled)
        self.assertIn("7645393:NO", harv._grad_tourn_buried_backoff)
        self.assertEqual(ex.maker_posts, [], "Bounced 0.36 repost after BURIED cancel MUST be suppressed by backoff")
        self.assertTrue(any(a.get("action") == "MAKER_BURIED_BACKOFF" for a in res1.get("actions", [])))

        # Step 2: 0.35 (within 1 tick below buried 0.36) is ALSO suppressed during backoff!
        dip1_bk = _obk1(0.35, 0.36, now_f + 60.0, bid_sz=20.0, ask_sz=50.0)
        sig_dip1 = {**sig_bounce, "signal_id": "SIG_B_2", "limit_px": 0.35, "emitted_ts": now_f + 60.0, "_override_book": dip1_bk}
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 60.0, signals_override=[sig_dip1])
        self.assertEqual(ex.maker_posts, [])

        # Step 2b: Opposite-side YES signal on 7645393 isn't blocked by "7645393:NO", and >=2-tick pullback (0.34 on 0.34/0.35) IS allowed!
        harv_iso, ex_iso = _mk_harv_086(quotes={"7645393": dict(quote_rec)})
        step_v14_graduated_tournament_orchestrator(harv_iso, now_ts=now_f, signals_override=[])
        harv_iso._grad_tourn_active_quotes.clear()
        sig_yes_opp = {
            **sig_bounce,
            "signal_id": "SIG_B_YES_OPP",
            "side": "YES",
            "token_id": "T_7645393_Y",
            "limit_px": 0.36,
            "p_side_model": 0.41,
            "emitted_ts": now_f + 30.0,
            "_override_book": _obk1(0.36, 0.38, now_f + 30.0, bid_sz=20.0, ask_sz=50.0),
        }
        step_v14_graduated_tournament_orchestrator(harv_iso, now_ts=now_f + 30.0, signals_override=[sig_yes_opp])
        self.assertEqual(len(ex_iso.maker_posts), 1, "Buried NO backoff must NEVER block opposite YES side on same market")
        self.assertIn("7645393:NO", harv_iso._grad_tourn_buried_backoff)

        dip2_bk = _obk1(0.34, 0.35, now_f + 70.0, bid_sz=20.0, ask_sz=50.0)
        sig_dip2 = {**sig_bounce, "signal_id": "SIG_B_PULL2", "limit_px": 0.34, "emitted_ts": now_f + 70.0, "_override_book": dip2_bk}
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 70.0, signals_override=[sig_dip2])
        self.assertEqual(len(ex.maker_posts), 1, ">=2-tick pullback (0.34) is genuine repricing and must be allowed")
        self.assertAlmostEqual(float(ex.maker_posts[0]["price"]), 0.34, places=4)
        self.assertIn("7645393:NO", harv._grad_tourn_buried_backoff)

        # Step 3: Genuine step UP strictly above buried 0.36 -> 0.37 Rank #1 on fresh market AND >300s expiry!
        quote_rec2 = {**quote_rec, "order_id": "Q_7645394_1", "market_id": "7645394", "token_id": "T_7645394_N"}
        harv2, ex2 = _mk_harv_086(quotes={"7645394": quote_rec2})
        step_v14_graduated_tournament_orchestrator(harv2, now_ts=now_f, signals_override=[])
        self.assertIn("7645394:NO", harv2._grad_tourn_buried_backoff)
        stepup_bk = _obk1(0.36, 0.38, now_f + 90.0, bid_sz=20.0, ask_sz=50.0)
        sig_stepup = {**sig_bounce, "market_id": "7645394", "token_id": "T_7645394_N", "signal_id": "SIG_B_3", "limit_px": 0.37, "p_side_model": 0.41, "emitted_ts": now_f + 90.0, "_override_book": stepup_bk}
        step_v14_graduated_tournament_orchestrator(harv2, now_ts=now_f + 90.0, signals_override=[sig_stepup])
        self.assertEqual(len(ex2.maker_posts), 1)
        self.assertAlmostEqual(float(ex2.maker_posts[0]["price"]), 0.37, places=4)

        # Step 4: Same buried price 0.36 IS allowed once >300s cooldown expires!
        quote_rec3 = {**quote_rec, "order_id": "Q_7645395_1", "market_id": "7645395", "token_id": "T_7645395_N"}
        harv3, ex3 = _mk_harv_086(quotes={"7645395": quote_rec3})
        step_v14_graduated_tournament_orchestrator(harv3, now_ts=now_f, signals_override=[])
        self.assertIn("7645395:NO", harv3._grad_tourn_buried_backoff)
        sig_after_cd = {**sig_bounce, "market_id": "7645395", "token_id": "T_7645395_N", "signal_id": "SIG_B_EXP", "emitted_ts": now_f + 305.0, "_override_book": _obk1(0.36, 0.37, now_f + 305.0, bid_sz=20.0, ask_sz=50.0)}
        step_v14_graduated_tournament_orchestrator(harv3, now_ts=now_f + 305.0, signals_override=[sig_after_cd])
        self.assertEqual(len(ex3.maker_posts), 1)
        self.assertNotIn("7645395:NO", harv3._grad_tourn_buried_backoff)

    def test_03_sub5sh_partial_tp_residual_exempt_from_slot_cap_but_counts_usd(self) -> None:
        now_f = 1796640000.0
        pos_dust = {
            "slot_id": "GTRN_7580430",
            "market_id": "7580430",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "YES",
            "token_id": "T_7580430_Y",
            "shares": 12.0,
            "entry_px": 0.41,
            "cost_usd": 4.92,
            "best_bid": 0.50,
            "p_side_model": 0.52,
            "end_ts": now_f + 360000.0,
            "entry_ts": now_f - 3600.0,
            "exit_order_id": "TP_PART_7580430",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.54,
            "tp_posted_ts": now_f - 700.0,
            "_override_tp_book": _obk1(0.50, 0.52, now_f),
        }
        harv, ex = _mk_harv_086(positions={"7580430": pos_dust}, barbell_max_open_slots=1)
        ex.order_statuses["TP_PART_7580430"] = {"status": "LIVE", "size_matched": 11.11}
        ex.cancel_matched_by_oid["TP_PART_7580430"] = 11.11

        tok_new = "T_NEW_Y"
        sig_new = {
            "source": "BARBELL",
            "track_id": "T4G_ESPORTS_BO3_MATH_RV",
            "signal_id": "SIG_SLOT_FREE",
            "emitted_ts": now_f,
            "market_id": "M_NEW_7",
            "token_id": tok_new,
            "side": "YES",
            "order_version": 2,
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.49,
            "p_side_model": 0.60,
            "end_ts": now_f + 7200.0,
            "game_start_ts": now_f + 3600.0,
            "question": "CS2 Match",
            "_override_book": _obk1(0.49, 0.52, now_f),
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            signals_override=[sig_new],
            meta_fetcher=lambda m: {"closed": False, "umaResolutionStatus": ""} if str(m) == "7580430" else None,
        )
        rem_pos = harv._grad_tourn_open_positions["7580430"]
        self.assertTrue(rem_pos.get("partially_tp_exited"))
        self.assertAlmostEqual(rem_pos.get("shares"), 0.89, places=3)
        self.assertTrue(_is_locked_near_par_settlement_receivable(rem_pos))
        # Sub-5sh partial-TP dust does NOT consume barbell_max_open_slots=1, so the new T4G maker quote is admitted!
        self.assertTrue(any(a.get("action") == "MAKER_QUOTE_POSTED" for a in res.get("actions", [])))
        self.assertEqual(len(ex.maker_posts), 1)
        # Disputed positions NEVER exempt; full >=5.0sh positions at bid=0.50 NEVER exempt!
        self.assertFalse(_is_locked_near_par_settlement_receivable({**rem_pos, "uma_status": "disputed"}))
        self.assertFalse(_is_locked_near_par_settlement_receivable({**rem_pos, "shares": 5.0}))

        # Phase 1 Gamma poll reporting umaResolutionStatus="disputed" MUST persist dispute flag & block slot exemption (D-001)!
        harv_d1, ex_d1 = _mk_harv_086(
            positions={"7580430": {**dict(rem_pos), "shares": 0.89}},
            barbell_max_open_slots=1,
        )
        harv_d1._grad_tourn_open_positions["7580430"].pop("exit_order_id", None)
        sig_blocked = {**sig_new, "signal_id": "SIG_D1_BLK", "market_id": "M_NEW_D1"}
        step_v14_graduated_tournament_orchestrator(
            harv_d1,
            now_ts=now_f + 120.0,
            signals_override=[sig_blocked],
            meta_fetcher=lambda m: {"umaResolutionStatus": "disputed"} if str(m) == "7580430" else None,
        )
        pos_disp = harv_d1._grad_tourn_open_positions["7580430"]
        self.assertEqual(pos_disp.get("umaResolutionStatus"), "disputed")
        self.assertFalse(_is_locked_near_par_settlement_receivable(pos_disp))
        self.assertEqual(ex_d1.maker_posts, [], "Disputed sub-5sh position MUST consume open slot under D-001")

        # Phase 1.5 incremental partial-TP fill path (without cancel) MUST ALSO set partially_tp_exited=True!
        pos_inc = {
            **pos_dust,
            "market_id": "7580431",
            "slot_id": "GTRN_7580431",
            "exit_order_id": "TP_INC_1",
            "tp_posted_ts": now_f - 30.0,
        }
        harv_inc, _ = _mk_harv_086(positions={"7580431": pos_inc})
        harv_inc.executor.order_statuses["TP_INC_1"] = {"status": "LIVE", "size_matched": 11.11}
        step_v14_graduated_tournament_orchestrator(
            harv_inc,
            now_ts=now_f,
            signals_override=[],
            meta_fetcher=lambda m: {"closed": False, "umaResolutionStatus": ""} if str(m) == "7580431" else None,
        )
        self.assertTrue(harv_inc._grad_tourn_open_positions["7580431"].get("partially_tp_exited"))
        self.assertTrue(_is_locked_near_par_settlement_receivable(harv_inc._grad_tourn_open_positions["7580431"]))

    def test_04_barbell_shadow_pauses_cli_weather_long_macro_thin_sports_and_updown(self) -> None:
        now_ts = datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc).timestamp()
        kalshi_snap = {
            "weather": [
                {"series": "KXHIGHTHOU", "station": "KHOU", "date_ymd": "2026-12-08", "ticker": "KH-D1", "strike_type": "between", "floor_strike": 70.0, "cap_strike": 71.0, "yes_bid": 0.44, "yes_ask": 0.46},
            ],
            "price": [], "sports": [], "esports": [], "sports_spreads": [], "sports_totals": [],
        }
        wx_mkts = [{
            "id": "M_WX_D1", "question": "Highest temperature in Houston 70-71°F on December 8?",
            "outcomes": '["Yes", "No"]', "clobTokenIds": '["YWX", "NWX"]',
            "volumeNum": 5000.0, "feesEnabled": True, "feeType": "weather", "endDate": "2026-12-08T12:00:00Z",
        }]
        macro_evs = [
            {
                "id": "EV_FED_2027", "title": "Fed decision in January 2027", "endDate": "2027-01-28T19:00:00Z",
                "markets": [{
                    "id": "M_FED_2027", "question": "Will there be no change in Fed interest rates after the January 2027 meeting?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YF27", "NF27"]',
                    "volumeNum": 50000.0, "feesEnabled": True, "feeType": "economics", "endDate": "2027-01-28T19:00:00Z",
                }],
            },
            {
                "id": "EV_FED_NEAR", "title": "December CPI month-over-month inflation", "endDate": "2026-12-15T13:30:00Z",
                "markets": [{
                    "id": "M_CPI_NEAR", "question": "Will December CPI be above 0.3%?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["YC_NR", "NC_NR"]',
                    "volumeNum": 50000.0, "feesEnabled": True, "feeType": "economics", "endDate": "2026-12-15T13:30:00Z",
                }],
            },
        ]
        kt5_snap = {
            "macro": [
                {"kind": "CPI", "ticker": "KXCPI-26DEC-T0.3", "title": "December CPI month-over-month above 0.3%?", "strike": 0.3, "strike_type": "greater", "yes_bid": 0.62, "yes_ask": 0.64, "date_tag": "26DEC"},
                {"kind": "FED", "ticker": "KXFEDDECISION-27JAN-H0", "title": "Fed January 2027 no change", "strike_type": "no_change", "yes_bid": 0.78, "yes_ask": 0.80, "date_tag": "27JAN", "target_month": 1, "target_year": 2027},
            ],
            "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": [],
        }
        m_ud = {
            "id": "M_UD_7E", "question": "Bitcoin Up or Down - December 7, 6:00AM-10:00AM ET",
            "outcomes": '["Up", "Down"]', "clobTokenIds": '["YUD", "NUD"]',
            "volumeNum": 15000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
            "endDate": "2026-12-07T15:00:00Z", "_event_id": "ev_ud", "_asset": "BTC",
            "_window_start_ts": now_ts - 3600.0, "_window_end_ts": now_ts + 7200.0,
            "_open_bar_low": 88000.0, "_open_bar_high": 88100.0,
        }
        books = {}
        books.update(_pair_shadow_bks("YWX", "NWX", 0.34, 0.36, now_ts))
        books.update(_pair_shadow_bks("YF27", "NF27", 0.60, 0.62, now_ts))
        books.update(_pair_shadow_bks("YC_NR", "NC_NR", 0.50, 0.52, now_ts))
        books.update(_pair_shadow_bks("YUD", "NUD", 0.14, 0.16, now_ts))

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(
                out_dir=Path(td),
                nav_usd=1000.0,
                paused_tracks=PAUSED_LIVE_SHADOW_TRACKS - {"T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"},
                paused_subengines=PAUSED_LIVE_SHADOW_SUBENGINES,
                max_t5b_macro_tte_days=14.5,
                min_t5b_sports_maker_edge_bps=250.0,
                fail_closed_missing_macro_tte=True,
            )
            # Pre-seed an existing pre-deploy KALSHI_WEATHER_0FEE_MAKER resting quote at crossable ask (NWX ask=0.66)
            arena.state["tracks"]["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"]["resting_quotes"]["5B_MK_M_WX_REST_NO"] = {
                "market_id": "M_WX_D1",
                "sub_engine": "KALSHI_WEATHER_0FEE_MAKER",
                "side": "NO",
                "token_id": "NWX",
                "limit_px": 0.68,
                "shares": 25.0,
                "notional_usd": 17.0,
                "opened_ts": now_ts - 60.0,
                "quote_ttl_sec": 3600.0,
            }
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={"BTC": {"spot": 90000.0, "iv_atm": 0.60, "points": []}},
                espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
                weather_markets=wx_mkts, kalshi_snap=kalshi_snap, macro_events=macro_evs, kalshi_t5b_snap=kt5_snap,
                t7e_snap={"updown_markets": [m_ud], "crypto_partitions": []},
            )
            t5b = arena.state["tracks"]["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"]
            self.assertNotIn("5B_MK_M_WX_REST_NO", t5b["resting_quotes"], "Pre-existing resting weather quote MUST be purged before fill!")
            self.assertNotIn("M_WX_D1", {p.get("market_id") for p in t5b["open_positions"].values()})
            self.assertNotIn("M_FED_2027", {p.get("market_id") for p in t5b["open_positions"].values()})
            t7e = arena.state["tracks"]["T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV"]
            self.assertEqual(len(t7e["open_positions"]), 0)
            self.assertFalse(arena._is_subengine_paused("CRYPTO_PARTITION_LOBO_DERIBIT"))
            self.assertEqual(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_WEATHER_0FEE_MAKER"},
                    now_ts=now_ts,
                ),
                "SUBENGINE_PAUSED:KALSHI_WEATHER_0FEE_MAKER",
            )
            self.assertEqual(
                arena._candidate_policy_block_reason(
                    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                    {"sub_engine": "UPDOWN_INTRADAY_BS_DRIFT"},
                    now_ts=now_ts,
                ),
                "SUBENGINE_PAUSED:UPDOWN_INTRADAY_BS_DRIFT",
            )
            self.assertIsNone(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_ESPORTS_0FEE_MAKER", "edge_bps": 160.0},
                    now_ts=now_ts,
                )
            )
            self.assertIsNone(
                arena._candidate_policy_block_reason(
                    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                    {"sub_engine": "CRYPTO_PARTITION_LOBO_DERIBIT"},
                    now_ts=now_ts,
                )
            )
            self.assertEqual(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_MACRO_ORACLE_TAKER", "market_id": "M_UNKNOWN_TTE"},
                    now_ts=now_ts,
                ),
                "MACRO_TTE_MISSING",
            )

            # Verify >14.5d Fed market was NOT written into live fair_probs
            import json as _json
            fp_cat = _json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8")) if (Path(td) / "barbell_live_fair_probs.json").exists() else {}
            self.assertNotIn("M_FED_2027", (fp_cat.get("markets_by_track") or {}))

            # Verify thin <250bps T5B US Sports maker noise rejected while >=250bps accepted!
            self.assertEqual(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_SPORTS_0FEE_MAKER", "edge_bps": 150.0},
                    now_ts=now_ts,
                ),
                "SPORTS_THIN_EDGE_BELOW_250BPS",
            )
            self.assertIsNone(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_SPORTS_0FEE_MAKER", "edge_bps": 320.0},
                    now_ts=now_ts,
                )
            )
            self.assertEqual(
                arena._candidate_policy_block_reason(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    {"sub_engine": "KALSHI_MACRO_ORACLE_TAKER", "market_id": "M_FED_2027"},
                    now_ts=now_ts,
                ),
                "MACRO_TTE_CAP",
            )

    def test_05_pcl086_manifest_and_qa_gate_registration(self) -> None:
        rel = "tests/test_pcl086_tp_renewal_buried_backoff_and_shadow_leaks.py"
        self.assertIn(rel, DEPLOY_MANIFEST)
        self.assertIn(rel, LOCAL_DEPLOYED_MODELS_QA_GATE)


if __name__ == "__main__":
    unittest.main()
