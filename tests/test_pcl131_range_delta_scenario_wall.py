"""PCL-131 regression tests: range-bucket delta reclassification, BURIED_WALL USD guard, and profit-TP renewal."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _build_scenario_wall_portfolio_snapshot,
    _extract_harvester_live_spot_by_asset,
    _extract_range_strikes_from_record,
    compute_pretrade_scenario_wall_headroom_usd,
    evaluate_pretrade_correlated_scenario_wall,
    resolve_non_r0_macro_factor_direction,
)


def _obk(bid_lvls: list[tuple[float, float]], ask_lvls: list[tuple[float, float]], now_ts: float, tick: float = 0.01) -> dict:
    return {
        "bids": [{"price": str(p), "size": str(s)} for p, s in bid_lvls],
        "asks": [{"price": str(p), "size": str(s)} for p, s in ask_lvls],
        "tick_size": str(tick),
        "_ws_ts": now_ts,
    }


class _PCL131StubExecutor:
    def __init__(self, *, bankroll: float = 220.0, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.tp_sell_posts: list[dict] = []
        self.canceled: list[str] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        return {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(str(oid))
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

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


def _mk_harv(
    bankroll: float = 220.0,
    *,
    positions: dict | None = None,
    quotes: dict | None = None,
    active_positions: dict | None = None,
    spot_cache: dict | None = None,
    **cfg_overrides,
) -> tuple[types.SimpleNamespace, _PCL131StubExecutor]:
    ex = _PCL131StubExecutor(bankroll=bankroll, dry_run=True)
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
        "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
        "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_canary_max_nav_pct": 0.05,
        "non_r0_max_per_factor_direction_usd": 24.0,
        "barbell_net_delta_crypto_cap_usd": 24.0,
        "non_r0_max_per_factor_range_usd": 12.0,
        "non_r0_max_per_macro_factor_usd": 60.0,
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
        active_positions=active_positions if active_positions is not None else {},
        pending_entry_intents={},
        closed_positions=[],
        _spot_cache=spot_cache if spot_cache is not None else {},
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


class TestPCL131RangeDeltaScenarioWall(unittest.TestCase):
    def test_01_extract_range_strikes_from_record(self) -> None:
        self.assertEqual(_extract_range_strikes_from_record({"strike": 44000, "strike_hi": 46000}, ""), (44000.0, 46000.0))
        self.assertEqual(
            _extract_range_strikes_from_record({"strike": None, "strike_lo": 46000, "strike_high": 48000}, ""),
            (46000.0, 48000.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({"strike": 0, "strike_low": "48k", "strike_high": "$50k"}, ""),
            (48000.0, 50000.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({}, "Will Bitcoin be between $44,000 and $46,000 on Friday?"),
            (44000.0, 46000.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({}, "BTC $44k\u2013$46k weekly close"),
            (44000.0, 46000.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({}, "BTC $44,000-$46,000 weekly close"),
            (44000.0, 46000.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({}, "ETH $1.4k to $1.5k on Dec 11"),
            (1400.0, 1500.0),
        )
        self.assertEqual(
            _extract_range_strikes_from_record({}, "BTC $44-$46k close"),
            (44000.0, 46000.0),
        )
        # Single explicit lo falls back to question band when hi is absent
        self.assertEqual(
            _extract_range_strikes_from_record({"strike": 44000}, "Bitcoin between $44,000 and $46,000?"),
            (44000.0, 46000.0),
        )
        # Invalid / inverted / bool / non-price patterns rejected
        self.assertEqual(_extract_range_strikes_from_record({"strike": 46000, "strike_hi": 44000}, ""), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({"strike": 46000, "strike_hi": 46000}, ""), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({"strike": True, "strike_hi": 46000}, ""), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({"strike": -10, "strike_hi": 46000}, ""), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({"strike": float("nan"), "strike_hi": 46000}, ""), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Bitcoin expiry 2026-12-10"), (0.0, 0.0))
        self.assertEqual(_extract_range_strikes_from_record({}, "Between 7 and 9 PM ET"), (0.0, 0.0))

    def test_02_range_delta_classification_boundaries_and_aliases(self) -> None:
        spots = {"BTC": 47612.0}
        cases_up = [
            {"question": "Will Bitcoin be between $44,000 and $46,000?", "side": "NO"},
            {"question": "BTC $44k\u2013$46k", "side": "NO"},
            {"asset": "BTC", "strike": 46000, "strike_hi": 48000, "side": "NO"},
            {"asset": "BTC", "strike": 48000, "strike_hi": 50000, "side": "YES"},
        ]
        for rec in cases_up:
            self.assertEqual(resolve_non_r0_macro_factor_direction(rec, spot_by_asset=spots), ("CRYPTO_BETA", "UP"), rec)

        cases_down = [
            {"question": "BTC $44k\u2013$46k", "side": "YES"},
            {"asset": "BTC", "strike": 46000, "strike_hi": 48000, "side": "YES"},
            {"asset": "BTC", "strike": 48000, "strike_hi": 50000, "side": "NO"},
        ]
        for rec in cases_down:
            self.assertEqual(resolve_non_r0_macro_factor_direction(rec, spot_by_asset=spots), ("CRYPTO_BETA", "DOWN"), rec)

        # Centered deadband at BTC=47000 for $46k-$48k
        for side in ("YES", "NO"):
            rec = {"asset": "BTC", "strike": 46000, "strike_hi": 48000, "side": side}
            self.assertEqual(resolve_non_r0_macro_factor_direction(rec, spot_by_asset={"BTC": 47000.0}), ("CRYPTO_BETA", "RANGE"))
            # No-spot fallback remains RANGE
            self.assertEqual(resolve_non_r0_macro_factor_direction(rec), ("CRYPTO_BETA", "RANGE"))

        # Exact 25% threshold edges on $46k-$48k (46500 and 47500)
        b_no = {"asset": "BTC", "strike": 46000, "strike_hi": 48000, "side": "NO"}
        self.assertEqual(resolve_non_r0_macro_factor_direction(b_no, spot_by_asset={"BTC": 47500.0}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(b_no, spot_by_asset={"BTC": 47499.0}), ("CRYPTO_BETA", "RANGE"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(b_no, spot_by_asset={"BTC": 46501.0}), ("CRYPTO_BETA", "RANGE"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(b_no, spot_by_asset={"BTC": 46500.0}), ("CRYPTO_BETA", "DOWN"))

        # Live spot_by_asset (including ticker aliases) overrides stale rec["spot"]
        stale_rec = {"question": "Will Bitcoin be $46,000-$48,000?", "side": "NO", "spot": 47000.0}
        self.assertEqual(resolve_non_r0_macro_factor_direction(stale_rec), ("CRYPTO_BETA", "RANGE"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(stale_rec, spot_by_asset={"bitcoin": 47612.0}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(stale_rec, spot_by_asset={"BTCUSDT": 47612.0}), ("CRYPTO_BETA", "UP"))
        # Invalid spot_by_asset value falls back to positive rec["underlying_spot"]
        fb_rec = {"asset": "BTC", "strike": 44000, "strike_hi": 46000, "side": "NO", "underlying_spot": 47612.0}
        self.assertEqual(resolve_non_r0_macro_factor_direction(fb_rec, spot_by_asset={"BTC": -1.0}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(fb_rec, spot_by_asset={"BTC": True}), ("CRYPTO_BETA", "UP"))

        # Explicit RANGE reclassifies when asset + range strikes + spot are valid; otherwise preserved
        exp_range = {
            "macro_factor": "CRYPTO_BETA",
            "macro_direction": "RANGE",
            "question": "Will Bitcoin be between $44,000 and $46,000?",
            "side": "NO",
        }
        self.assertEqual(resolve_non_r0_macro_factor_direction(exp_range), ("CRYPTO_BETA", "RANGE"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(exp_range, spot_by_asset={"BTC": 47612.0}), ("CRYPTO_BETA", "UP"))
        self.assertEqual(
            resolve_non_r0_macro_factor_direction({"macro_factor": "CUSTOM_BETA", "macro_direction": "RANGE", "side": "NO"}, spot_by_asset={"BTC": 47612.0}),
            ("CUSTOM_BETA", "RANGE"),
        )
        # Persisted range contract stamped UP re-evaluates dynamically when live spot moves across the band
        persisted_rng = {
            "macro_factor": "CRYPTO_BETA",
            "macro_direction": "UP",
            "is_range_contract": True,
            "asset": "BTC",
            "strike": 46000.0,
            "strike_hi": 48000.0,
            "side": "NO",
        }
        self.assertEqual(resolve_non_r0_macro_factor_direction(persisted_rng, spot_by_asset={"BTC": 47000.0}), ("CRYPTO_BETA", "RANGE"))
        self.assertEqual(resolve_non_r0_macro_factor_direction(persisted_rng, spot_by_asset={"BTC": 46200.0}), ("CRYPTO_BETA", "DOWN"))
        # Explicit non-range-flagged UP override remains untouched
        explicit_up = {"macro_factor": "CRYPTO_BETA", "macro_direction": "UP", "asset": "BTC", "strike": 46000.0, "strike_hi": 48000.0, "side": "NO"}
        self.assertEqual(resolve_non_r0_macro_factor_direction(explicit_up, spot_by_asset={"BTC": 46200.0}), ("CRYPTO_BETA", "UP"))

    def test_03_extract_harvester_live_spot_by_asset(self) -> None:
        now_f = 1796920000.0
        harv = types.SimpleNamespace(
            _spot_cache={
                "BTCUSD": (47500.0, now_f - 40.0),
                "BTCUSDT": (47612.0, now_f - 5.0),
                "ETHUSDT": (1471.5, now_f - 301.0),  # stale -> skipped
                "SOLUSDT": (95.0, now_f + 120.0),    # future-skewed -> skipped
                "XRPUSDT": (True, now_f - 5.0),      # bool -> skipped
                "DOGEUSDT": (-0.15, now_f - 5.0),    # non-positive -> skipped
                "ADAUSDT": (float("nan"), now_f - 5.0),
                "LINKUSDT": (12.5, 0.0),             # missing ts -> skipped
            }
        )
        got = _extract_harvester_live_spot_by_asset(harv, now_ts=now_f)
        self.assertEqual(got, {"BTC": 47612.0})

        # SHM fallback triggers only when in-memory cache is completely empty
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "pm_fast_tick_BTC.json").write_text(
                json.dumps({"spot": 47612.0, "spot_ts": now_f - 10.0}), encoding="utf-8"
            )
            (Path(td) / "pm_fast_tick_HYPE.json").write_text(
                json.dumps({"spot": 25.0, "spot_ts": now_f - 3050.0}), encoding="utf-8"
            )
            with mock.patch.dict(os.environ, {"PM_FAST_TICK_DIR": td}):
                empty_h = types.SimpleNamespace(_spot_cache={})
                self.assertEqual(_extract_harvester_live_spot_by_asset(empty_h, now_ts=now_f), {"BTC": 47612.0})
                all_stale_h = types.SimpleNamespace(_spot_cache={"BTCUSDT": (47000.0, now_f - 999.0)})
                self.assertEqual(_extract_harvester_live_spot_by_asset(all_stale_h, now_ts=now_f), {})

    def test_04_snapshot_and_pretrade_scenario_wall_block_up_allow_down(self) -> None:
        now_f = 1796920000.0
        open_pos = {
            "m1": {
                "market_id": "m1",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "question": "Will Bitcoin be between $44,000 and $46,000 on Dec 11?",
                "side": "NO",
                "cost_usd": 8.0,
            },
            "m2": {
                "market_id": "m2",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "macro_factor": "CRYPTO_BETA",
                "macro_direction": "RANGE",
                "asset": "BTC",
                "strike": 46000.0,
                "strike_hi": 48000.0,
                "side": "NO",
                "cost_usd": 8.0,
            },
            "m3": {
                "market_id": "m3",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "asset": "BTC",
                "strike": 48000.0,
                "strike_hi": 50000.0,
                "side": "YES",
                "cost_usd": 8.0,
            },
        }
        harv, _ = _mk_harv(positions=open_pos, spot_cache={"BTCUSDT": (47612.0, now_f - 3.0)})
        rb_cfg = harv._riskless_boxes_cfg

        snap = _build_scenario_wall_portfolio_snapshot(harv, rb_cfg, now_ts=now_f)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertAlmostEqual(snap["by_fd"].get(("CRYPTO_BETA", "UP"), 0.0), 24.0, places=2)
        self.assertAlmostEqual(snap["by_fd"].get(("CRYPTO_BETA", "RANGE"), 0.0), 0.0, places=2)
        self.assertAlmostEqual(snap["by_fd"].get(("CRYPTO_BETA", "DOWN"), 0.0), 0.0, places=2)

        cand_up = {
            "market_id": "m_up",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "question": "Will Bitcoin be above $50,000 on Dec 11?",
            "side": "YES",
        }
        cand_rng_up = {
            "market_id": "m_rng_up",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "question": "BTC $44k\u2013$46k",
            "side": "NO",
        }
        cand_dn = {
            "market_id": "m_dn",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "question": "Will Bitcoin be above $50,000 on Dec 11?",
            "side": "NO",
        }
        cand_rng_dn = {
            "market_id": "m_rng_dn",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "asset": "BTC",
            "strike": 48000.0,
            "strike_hi": 50000.0,
            "side": "NO",
        }

        veto_up = evaluate_pretrade_correlated_scenario_wall(
            harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_up, candidate_notional_usd=5.0, now_ts=now_f
        )
        self.assertIsNotNone(veto_up)
        self.assertTrue(
            "SCENARIO_WALL_FACTOR_DIRECTION_CAP:CRYPTO_BETA:UP" in str(veto_up)
            or "SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP" in str(veto_up)
        )
        veto_rng_up = evaluate_pretrade_correlated_scenario_wall(
            harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_rng_up, candidate_notional_usd=5.0, now_ts=now_f
        )
        self.assertTrue(
            "SCENARIO_WALL_FACTOR_DIRECTION_CAP:CRYPTO_BETA:UP" in str(veto_rng_up)
            or "SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP" in str(veto_rng_up)
        )
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_dn, candidate_notional_usd=5.0, now_ts=now_f
            )
        )
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_rng_dn, candidate_notional_usd=5.0, now_ts=now_f
            )
        )
        self.assertEqual(
            compute_pretrade_scenario_wall_headroom_usd(
                harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_up, now_ts=now_f
            ),
            0.0,
        )
        self.assertEqual(
            compute_pretrade_scenario_wall_headroom_usd(
                harv, rb_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", candidate_box=cand_dn, now_ts=now_f
            ),
            36.0,
        )
        # Explicit spot_by_asset override shifts m2 to RANGE (16 UP, 8 RANGE), allowing $5 UP
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv,
                rb_cfg,
                sleeve="BARBELL_T4C_DERIBIT_SKEW",
                candidate_box=cand_up,
                candidate_notional_usd=5.0,
                now_ts=now_f,
                spot_by_asset={"BTC": 47000.0},
            )
        )

    def test_05_buried_wall_30usd_notional_guard(self) -> None:
        now_f = 1796920000.0

        def _mk_quote(oid: str, lim_px: float, ahead_px: float, ahead_sh: float) -> dict:
            return {
                "order_id": oid,
                "market_id": f"M_{oid}",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": f"T_{oid}",
                "limit_px": lim_px,
                "shares": 20.0,
                "notional_usd": round(20.0 * lim_px, 2),
                "quoted_ts": now_f - 10.0,
                "buried_1tick_since_ts": now_f - 10.0,
                "quote_ttl_sec": 3600.0,
                "end_ts": now_f + 3600.0,
                "p_side_model": round(lim_px + 0.05, 4),
                "question": "Will Bitcoin be above $50,000?",
                "_override_book": _obk([(ahead_px, ahead_sh), (lim_px, 20.0)], [(round(ahead_px + 0.01, 2), 50.0)], now_f),
            }

        # Cheap convex bid @ $0.33 with 56sh ahead @ $0.34 ($19.04 < $30.00) -> NOT canceled as BURIED_WALL
        harv_lo, ex_lo = _mk_harv(quotes={"M_Q_LO": _mk_quote("Q_LO", 0.33, 0.34, 56.0)})
        step_v14_graduated_tournament_orchestrator(harv_lo, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_lo.canceled, [])

        # Higher-price bid @ $0.60 with 56sh ahead @ $0.61 ($34.16 >= $30.00) -> canceled as BURIED_WALL_56SH
        harv_hi, ex_hi = _mk_harv(quotes={"M_Q_HI": _mk_quote("Q_HI", 0.60, 0.61, 56.0)})
        res_hi = step_v14_graduated_tournament_orchestrator(harv_hi, now_ts=now_f, signals_override=[])
        self.assertIn("Q_HI", ex_hi.canceled)
        self.assertTrue(any("BURIED_WALL_56SH" in str(a.get("reason") or "") for a in res_hi.get("actions", [])))

        # Cheap convex bid @ $0.33 buried by >= 2 ticks ($0.35 best bid) still cancels immediately
        harv_2t, ex_2t = _mk_harv(quotes={"M_Q_2T": _mk_quote("Q_2T", 0.33, 0.35, 10.0)})
        res_2t = step_v14_graduated_tournament_orchestrator(harv_2t, now_ts=now_f, signals_override=[])
        self.assertIn("Q_2T", ex_2t.canceled)
        self.assertTrue(any(a.get("reason") == "BURIED_2TICKS" for a in res_2t.get("actions", [])))

    def test_06_fresh_top_of_ask_profit_tp_renews_past_2x_and_3x_ttl(self) -> None:
        base_ts = 1796920000.0
        pos = {
            "slot_id": "GTRN_TP_131",
            "market_id": "TP_131",
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "side": "NO",
            "token_id": "T_TP_131_N",
            "shares": 18.0,
            "entry_px": 0.27,
            "cost_usd": 4.86,
            "p_side_model": 0.30,
            "end_ts": base_ts + 7200.0,
            "entry_ts": base_ts - 2400.0,
            "exit_order_id": "TP_FIFO_131",
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.30,
            "tp_posted_ts": base_ts,
            "tp_trigger_bid": 0.29,
            "tp_reason": "CONVERGED_PROFIT_TAKE",
            "_override_tp_book": _obk([(0.29, 100.0)], [(0.30, 100.0)], base_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            fp_path = Path(td) / "barbell_live_fair_probs.json"
            harv, ex = _mk_harv(positions={"TP_131": dict(pos)})
            for step_age in (605.0, 1210.0, 1815.0):
                now_step = base_ts + step_age
                harv._grad_tourn_open_positions["TP_131"]["_override_tp_book"] = _obk(
                    [(0.29, 100.0)], [(0.30, 100.0)], now_step
                )
                fp_path.write_text(
                    json.dumps({
                        "updated_ts": now_step - 5.0,
                        "markets_by_track": {
                            "TP_131": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": {"p_yes": 0.70, "ts": now_step - 5.0}},
                        },
                    }),
                    encoding="utf-8",
                )
                res = step_v14_graduated_tournament_orchestrator(
                    harv, now_ts=now_step, signals_override=[], fair_probs_path=fp_path
                )
                self.assertEqual(ex.canceled, [], f"Fresh top-of-ask profit TP must renew at age={step_age}s")
                self.assertEqual(harv._grad_tourn_open_positions["TP_131"]["exit_order_id"], "TP_FIFO_131")
                self.assertTrue(any(a.get("action") == "RESTING_TP_TTL_RENEWED" for a in res.get("actions", [])))

    def test_07_executor_precheck_uses_live_spot_snapshot_over_stale_sig_spot(self) -> None:
        now_f = 1796920000.0
        # Full CRYPTO_BETA:UP cap ($24/$24), empty CRYPTO_BETA:RANGE cap ($0/$12)
        open_up = {
            "m_up_1": {
                "slot_id": "GTRN_UP_1",
                "market_id": "m_up_1",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "question": "Will Bitcoin be above $50,000 on Dec 11?",
                "side": "YES",
                "token_id": "T_UP_1",
                "shares": 48.0,
                "entry_px": 0.50,
                "cost_usd": 24.0,
                "end_ts": now_f + 7200.0,
                "entry_ts": now_f - 100.0,
            }
        }
        # Stale sig spot 47612 would misclassify $46k-$48k NO as UP and reject against full UP wall,
        # whereas live _spot_cache 47000 places it in RANGE ($0/$12) so the pre-check admits it.
        sig_rng = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "SIG_RNG_131",
            "emitted_ts": now_f - 2.0,
            "market_id": "m_rng_46_48",
            "token_id": "T_RNG_46_48_N",
            "side": "NO",
            "asset": "BTC",
            "strike": 46000.0,
            "strike_hi": 48000.0,
            "spot": 47612.0,
            "order_version": 2,
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.45,
            "p_side_model": 0.55,
            "suggested_notional_usd": 6.0,
            "end_ts": now_f + 7200.0,
            "question": "Will Bitcoin be between $46,000 and $48,000 on Dec 11?",
            "_override_book": _obk([(0.45, 50.0)], [(0.47, 50.0)], now_f),
        }
        harv, ex = _mk_harv(positions=open_up, spot_cache={"BTCUSDT": (47000.0, now_f - 2.0)})
        step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_rng])
        self.assertEqual(len(ex.maker_posts), 1)
        q_saved = harv._grad_tourn_active_quotes["m_rng_46_48"]
        self.assertEqual(q_saved.get("macro_factor"), "CRYPTO_BETA")
        self.assertEqual(q_saved.get("macro_direction"), "RANGE")
        self.assertEqual(q_saved.get("strike_hi"), 48000.0)


if __name__ == "__main__":
    unittest.main()
