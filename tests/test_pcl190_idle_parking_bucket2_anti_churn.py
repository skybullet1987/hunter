"""PCL-190 regression tests for `IDLE_CASH_PARKING_PREEMPT:BUCKET2` false-demand & self-preemption elimination:
1. Live-replayed `2026-12-16 01:53:15 UTC` incident (`7705653` `SCENARIO_WALL_REJECTED` vs resting `$0.999`
   `BOND1` `_idle_cash_parking` `7821446` with `620s` FIFO queue priority):
   - Evaluate-first supervision ordering + `_grad_tourn_signal_veto_cache` prevents preempting `7821446` when
     `7705653` fails Scenario Wall (or Cross-Date / Lockout / Event Cap / Daily Breaker), even while `R0` parking
     orders open/cancel (`compute_bucket2_portfolio_state_signature` excludes `_idle_cash_parking` intents).
   - Once an open `T4C` position closes (mutating `positions` & bumping `_grad_tourn_sw_mut_gen`), `7705653` is
     immediately re-evaluated, evicts `7821446` on-demand, and posts in the same tick.
2. Protocol V2 (`order_version >= 3` / `PositionManager`) `RESTING_TP_MAKER` exits, `NEG_EV_SALVAGE_MAKER` exits,
   and non-cash complement-merge vetoes never trigger false `EARLY_TP` buy-cash preemption; genuine cash-starved
   V1 `EARLY_TP` complement-merge triggers on-demand preemption cleanly.
3. Precision cash sizing: already-funded smaller `T4C` clips (`free_collat = $12.00 >= $4.50 < $14.84` blind buffer)
   execute without touching `$0.999` `BOND1` parking; genuinely cash-starved validated `T4C` clips preempt only
   when `free_collat` binds, execute exact Fractional Kelly on Pass 2, and respect HWM/auto-pause/book vetoes.
4. `compute_sll_entry_budget(..., candidate_box={"_idle_cash_parking": True})` leaves `fast_gun_cash_reserve +
   req_b2_free` unreserved when genuine Bucket-2 demand is active (eliminating `0.3s-0.8s` self-preemption loops)
   without curbing regular non-parking R0 clips.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts import bundle_polymarket_full_codebase as full_bundle  # noqa: E402
from scripts import deploy_polymarket_live as dep  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.execution_control_plane import get_or_attach_control_plane  # noqa: E402
from src.polymarket_research import graduated_tournament_live_executor as gt_mod  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    _has_actionable_bucket2_demand_sync,
    compute_sll_entry_budget,
    preempt_idle_cash_parking_for_bucket2_sync,
)


def _obk(bid_px: float, ask_px: float, now_ts: float, sz: float = 200.0, tick: float = 0.01) -> dict:
    return {
        "bids": [{"price": f"{bid_px:.4f}", "size": f"{sz:.1f}"}],
        "asks": [{"price": f"{ask_px:.4f}", "size": f"{sz:.1f}"}],
        "tick_size": f"{tick:.4f}",
        "_ws_ts": now_ts,
    }


class _PCL190LiveStubExecutor:
    def __init__(self, *, bankroll: float = 100.0, supports_v2_merge: bool = False) -> None:
        self.dry_run = False
        self.bankroll = bankroll
        self.supports_v2_position_manager_merge = supports_v2_merge
        self.maker_posts: list[dict] = []
        self.exit_posts: list[dict] = []
        self.snipe_orders: list[dict] = []
        self.canceled: list[str] = []
        self.merges: list[tuple[str, float]] = []
        self._fill_summaries: dict[str, dict] = {}
        self._order_statuses: dict[str, dict] = {}

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return float(self.bankroll)

    def get_token_order_version(self, tok: str) -> int:
        return 3 if str(tok).startswith("V2_") else 2

    def peek_token_order_version(self, tok: str) -> int:
        return 3 if str(tok).startswith("V2_") else 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def peek_cached_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_token_neg_risk(self, tok: str, fallback: bool = False) -> bool:
        return bool(fallback)

    def prewarm_token_market_cache(self, **kwargs):
        return None

    def set_token_order_version(self, tok: str, ov: int) -> None:
        return None

    def get_order_status(self, oid: str):
        return dict(self._order_statuses.get(str(oid), {"status": "LIVE", "size_matched": 0.0}))

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return self._fill_summaries.get(str(oid))

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(str(oid))
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        return None

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        return reservation_id or "RES_1"

    def post_maker_entry_order(self, **kwargs):
        self.maker_posts.append(dict(kwargs))
        oid = f"MKR_{len(self.maker_posts)}"
        px = float(kwargs.get("price") or 0.40)
        not_u = float(kwargs.get("notional_usd") or 0.0)
        sh = float(kwargs.get("size") or (not_u / max(0.01, px)))
        return {"success": True, "order_id": oid, "orderID": oid, "price": px, "shares": sh}

    def post_maker_exit_order(self, **kwargs):
        self.exit_posts.append(dict(kwargs))
        oid = f"TP_EXIT_{len(self.exit_posts)}"
        return {"success": True, "order_id": oid, "orderID": oid, "price": kwargs.get("price"), "shares": kwargs.get("size")}

    def execute_snipe_order(self, **kwargs):
        self.snipe_orders.append(dict(kwargs))
        px = float(kwargs.get("target_price") or kwargs.get("max_price_ceiling") or 0.40)
        not_u = float(kwargs.get("notional_usd") or 0.0)
        sh = round(not_u / max(0.01, px), 4)
        self.bankroll = max(0.0, round(self.bankroll - not_u, 6))
        return types.SimpleNamespace(
            success=True,
            order_id=f"SNP_{len(self.snipe_orders)}",
            size=sh,
            price=px,
            notional_usd=not_u,
            fee_usd=0.0,
            details={"balance_delta": sh},
        )

    def merge_complete_set_positions(self, condition_id: str, amount_shares: float, **kwargs):
        self.merges.append((str(condition_id), float(amount_shares)))
        return {"success": True, "merged_pairs": float(amount_shares), "tx_hash": f"0xMRG_{len(self.merges)}"}

    def get_relayer_v2_quota_status(self):
        return {"used": 0, "limit": 100, "remaining": 100}


def _mk_live_harv(
    tmp_dir: Path,
    *,
    bankroll: float = 100.0,
    nav: float = 124.0,
    open_positions: dict | None = None,
    parking_intents: dict | None = None,
    signals: list[dict] | None = None,
    rb_overrides: dict | None = None,
) -> tuple[types.SimpleNamespace, _PCL190LiveStubExecutor]:
    ex = _PCL190LiveStubExecutor(bankroll=bankroll)
    sig_path = tmp_dir / "live_graduated_signals.jsonl"
    if signals is not None:
        sig_path.write_text("\n".join(json.dumps(s) for s in signals) + "\n", encoding="utf-8")
    else:
        sig_path.write_text("", encoding="utf-8")

    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "enable_r1_daily_loss_breaker": False,
        "enable_graduated_early_tp_recycling": True,
        "enable_bucket2_complement_merge_exit": True,
        "barbell_enforce_maker_only_bucket2": True,
        "barbell_crypto_convex_max_tte_days": 2.0,
        "barbell_t5_max_tte_days": 2.0,
        "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 12,
        "barbell_max_resting_quotes": 10,
        "barbell_max_open_nav_pct": 0.45,
        "barbell_canary_max_nav_pct": 0.06,
        "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
        "barbell_kelly_fraction_override": 0.50,
        "non_r0_max_per_factor_direction_usd": 20.24,
        "non_r0_max_per_factor_direction_nav_pct": 0.16,
        "barbell_net_delta_crypto_cap_usd": 20.24,
        "barbell_net_delta_crypto_cap_nav_pct": 0.16,
        "non_r0_max_per_macro_factor_usd": 55.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.45,
        "non_r0_max_total_open_exposure_usd": 55.0,
        "non_r0_max_total_open_exposure_nav_pct": 0.45,
        "gatling_fast_gun_reserve_usd": 20.0,
        "r0_cash_floor_reserve_usd": 10.0,
        "graduated_tournament_signal_max_age_sec": 90.0,
        "graduated_early_tp_min_roi": 0.35,
        "graduated_early_tp_min_gain_px": 0.06,
        "graduated_early_tp_complement_min_bid_px": 0.55,
        "enable_v5_unleashed_tier_scaling": True,
        "seed_zero_loss_focus_bond1_pool_pct": 0.92,
    }
    if rb_overrides:
        rb.update(rb_overrides)

    pend = dict(parking_intents or {})
    pe_map = {}
    for pk, pv in pend.items():
        ik = str(pv.get("inflight_key") or pk)
        pe_map[ik] = threading.Event()

    harv = types.SimpleNamespace(
        dry_run=False,
        executor=ex,
        state_path=tmp_dir / "harvester_state.json",
        _barbell_signals_path=sig_path,
        barbell_signals_path=sig_path,
        _r0_signals_path=tmp_dir / "r0_empty.json",
        _directional_signals_path=tmp_dir / "directional_empty.jsonl",
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=nav,
        total_account_equity=nav,
        current_equity_tier="HYPER_GROWTH",
        max_exposure=nav * 0.96,
        active_positions={},
        pending_entry_intents=pend,
        _prepost_sll_reserved_usd={},
        _prepost_r1_reserved_usd={},
        _maker_anchor_preempt_events=pe_map,
        closed_positions=[],
        _spot_cache={"BTC": (88000.0, 1797472400.0), "ETH": (2900.0, 1797472400.0)},
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes={},
        _grad_tourn_open_positions=dict(open_positions or {}),
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_tp_cancel_cd={},
        _grad_tourn_early_exit_lockouts={},
        _grad_tourn_auto_paused_tracks={},
        _grad_tourn_buried_backoff={},
        _maybe_kick_v8_lp2a_fast_refresh=lambda _ts: None,
        _maybe_kick_official_lp_rewards_sync=lambda _ts: None,
        _is_v5_unleashed_active=lambda: True,
        _has_custom_get_market_book=lambda: False,
    )
    get_or_attach_control_plane(harv)
    return harv, ex


def _park_intent(mid: str, oid: str, notional: float, ts: float, *, reward: float = 0.0) -> dict:
    return {
        "trade_id": f"MKR_{mid}_INTENT",
        "inflight_key": f"BOND1_MKR_{mid}",
        "entry_order_id": oid,
        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
        "market_id": mid,
        "condition_id": "0x" + ("11" * 32),
        "token_id": f"TOK_{mid}",
        "anchor_bid_px": 0.999,
        "notional_usd": float(notional),
        "reserved_usd": float(notional),
        "live_maker_anchor_inflight": True,
        "_idle_cash_parking": True,
        "_idle_cash_parking_rewards_priority": reward > 0.0,
        "clob_rewards_daily_rate_usd": reward,
        "ts": ts,
        "expiry_ts": ts + 1800.0,
    }


def _t4c_sig(
    mid: str,
    sig_id: str,
    now_ts: float,
    *,
    question: str = "Will Bitcoin stay between $86,000 and $88,000 on December 17?",
    side: str = "YES",
    p_side: float = 0.45,
    bid: float = 0.34,
    ask: float = 0.36,
    extra: dict | None = None,
) -> dict:
    out = {
        "source": "BARBELL",
        "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "signal_id": sig_id,
        "emitted_ts": now_ts - 5.0,
        "ttl_sec": 600.0,
        "market_id": mid,
        "condition_id": "0x" + ("22" * 32),
        "event_id": f"EVT_{mid}",
        "question": question,
        "asset": "BTC",
        "macro_factor": "CRYPTO_BETA",
        "macro_direction": "DOWN",
        "side": side,
        "token_id": f"TOK_{mid}_{side}",
        "p_side_model": p_side,
        "limit_px": bid,
        "execution_mode": "POST_ONLY_MAKER",
        "end_ts": now_ts + 24 * 3600.0,
        "_override_book": _obk(bid, ask, now_ts),
    }
    if extra:
        out.update(extra)
    return out


def _snap_patch(cfg: dict, harv: types.SimpleNamespace | None = None):
    if harv is not None:
        return patch.multiple(
            gt_mod,
            DEFAULT_BARBELL_SIGNALS_PATH=harv._barbell_signals_path,
            DEFAULT_DIRECTIONAL_SIGNALS_PATH=harv._directional_signals_path,
        )
    return patch.object(
        type(GLOBAL_GOVERNANCE_MANAGER),
        "snapshot",
        new_callable=PropertyMock,
        return_value=cfg,
    )


def _live_ctx(harv: types.SimpleNamespace):
    from contextlib import ExitStack

    stack = ExitStack()
    stack.enter_context(
        patch.object(
            type(GLOBAL_GOVERNANCE_MANAGER),
            "snapshot",
            new_callable=PropertyMock,
            return_value=harv.holistic_config,
        )
    )
    stack.enter_context(
        patch.object(gt_mod, "DEFAULT_BARBELL_SIGNALS_PATH", harv._barbell_signals_path)
    )
    stack.enter_context(
        patch.object(gt_mod, "DEFAULT_DIRECTIONAL_SIGNALS_PATH", harv._directional_signals_path)
    )
    return stack


class TestPCL190IdleParkingBucket2AntiChurn(unittest.TestCase):
    def test_01_scenario_wall_veto_preserves_0999_parking_and_invalidates_when_pos_closes(self) -> None:
        now_ts = 1797472395.0  # 2026-12-16 01:53:15 UTC replay
        open_b2 = {
            "7705680": {
                "market_id": "7705680",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "V2_7705680_Y",
                "shares": 14.0,
                "entry_px": 0.40,
                "notional_usd": 5.60,
                "cost_usd": 5.60,
                "macro_factor": "CRYPTO_BETA",
                "macro_direction": "DOWN",
                "asset": "BTC",
                "order_version": 3,
                "status": "POSITION_CONFIRMED",
            },
            "7705682": {
                "market_id": "7705682",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "V2_7705682_Y",
                "shares": 38.0,
                "entry_px": 0.40,
                "notional_usd": 15.15,
                "cost_usd": 15.15,
                "macro_factor": "CRYPTO_BETA",
                "macro_direction": "DOWN",
                "asset": "BTC",
                "order_version": 3,
                "status": "POSITION_CONFIRMED",
            },
        }
        sig_7705653 = _t4c_sig("7705653", "T4C_7705653_SW", now_ts)
        park = {"MKR_7821446_INTENT": _park_intent("7821446", "OID_7821446", 45.0, now_ts - 620.4)}

        with tempfile.TemporaryDirectory() as td:
            harv, ex = _mk_live_harv(
                Path(td),
                bankroll=85.0,
                nav=124.0,
                open_positions=open_b2,
                parking_intents=park,
                signals=[sig_7705653],
            )
            harv._step_v8_lp_2b_and_2a_supervision = PolymarketLiveHarvester._step_v8_lp_2b_and_2a_supervision.__get__(harv)
            with _live_ctx(harv), patch(
                "src.polymarket_research.riskless_protocol_v2_expansion.manage_v8_lp_2b_post_clinch_tail_lock",
                return_value={"enabled": False},
            ), patch(
                "src.polymarket_research.riskless_protocol_v2_expansion.step_v8_lp_2a_cover_floor_orchestrator",
                return_value={"enabled": False},
            ), patch(
                "src.polymarket_research.riskless_protocol_v2_expansion.step_v11_mode_4b_maker_fok_canary",
                return_value={"enabled": False},
            ), patch(
                "src.polymarket_research.domain_b_rebate_maker_live.step_v13_domain_b_rebate_maker_orchestrator",
                return_value={"enabled": False},
            ):
                res = harv._step_v8_lp_2b_and_2a_supervision(now_ts=now_ts)

            self.assertIn("MKR_7821446_INTENT", harv.pending_entry_intents)
            self.assertEqual(ex.canceled, [])
            self.assertEqual(res["graduated_tournament"]["_idle_parking_preempt_needed_usd"], 0.0)
            self.assertTrue(any(a.get("action") == "SCENARIO_WALL_REJECTED" for a in res["graduated_tournament"]["actions"]))
            with _live_ctx(harv):
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts + 2.0))
                self.assertEqual(preempt_idle_cash_parking_for_bucket2_sync(harv, now_ts=now_ts + 2.0)["evicted"], [])

                # Posting/removing another R0 `_idle_cash_parking` order must NEVER invalidate Bucket-2 veto cache!
                harv.pending_entry_intents["MKR_7822785_INTENT"] = _park_intent("7822785", "OID_7822785", 30.0, now_ts)
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts + 3.0))

                # Closing `7705682` (both graduated & mirror) frees CRYPTO_BETA:DOWN Scenario Wall headroom
                # -> signal immediately becomes actionable, evicts parking on-demand, and posts!
                harv._grad_tourn_open_positions.pop("7705682", None)
                harv.active_positions.pop("GTRN_7705682", None)
                self.assertTrue(_has_actionable_bucket2_demand_sync(harv, now_ts + 4.0))

                res_open = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts + 4.0)
            self.assertIn("7705653", harv._grad_tourn_active_quotes)
            self.assertEqual(len(ex.canceled), 1)
            self.assertEqual(res_open["_idle_parking_preempt_needed_usd"], 0.0)

    def test_02_v2_tp_salvage_and_noncash_complement_never_preempt_while_cash_starved_v1_comp_does(self) -> None:
        now_ts = 1797472400.0
        # Case A: Live V2 (order_version=3) resting TP SELL + NEG_EV_SALVAGE_MAKER SELL -> NEVER preempt parking!
        pos_v2_and_slv = {
            "7705680": {
                "market_id": "7705680",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "V2_7705680_Y",
                "opp_token_id": "V2_7705680_N",
                "condition_id": "0x01" + ("aa" * 15) + ("00" * 16),
                "shares": 10.0,
                "entry_px": 0.40,
                "cost_usd": 4.00,
                "order_version": 3,
                "neg_risk": False,
                "exit_order_id": "TP_V2_1",
                "exit_order_status": "RESTING_TP_MAKER",
                "target_exit_price": 0.65,
                "best_bid": 0.62,
                "status": "POSITION_CONFIRMED",
                "_override_book": _obk(0.62, 0.66, now_ts),
                "_override_opp_book": _obk(0.32, 0.34, now_ts),
            },
            "7705683": {
                "market_id": "7705683",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "7705683_Y",
                "opp_token_id": "7705683_N",
                "condition_id": "0x" + ("bb" * 32),
                "shares": 10.0,
                "entry_px": 0.40,
                "cost_usd": 4.00,
                "order_version": 2,
                "neg_risk": False,
                "exit_order_id": "SLV_1",
                "exit_order_status": "RESTING_TP_MAKER",
                "tp_reason": "NEG_EV_SALVAGE_MAKER",
                "target_exit_price": 0.60,
                "best_bid": 0.59,
                "status": "POSITION_CONFIRMED",
                "_override_book": _obk(0.59, 0.61, now_ts),
                "_override_opp_book": _obk(0.35, 0.38, now_ts),
            },
        }
        park = {"MKR_7821446_INTENT": _park_intent("7821446", "OID_7821446", 45.0, now_ts - 300.0)}
        with tempfile.TemporaryDirectory() as td:
            harv, ex = _mk_live_harv(Path(td), bankroll=60.0, nav=120.0, open_positions=pos_v2_and_slv, parking_intents=park)
            with _live_ctx(harv):
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts))
                self.assertEqual(preempt_idle_cash_parking_for_bucket2_sync(harv, now_ts=now_ts)["evicted"], [])

            # Terminal/free-tail/delayed-pending statuses and disallowed non-complement tracks must never preempt parking!
            harv._grad_tourn_open_positions["900499_SETTLE"] = {
                "market_id": "900499_SETTLE",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "shares": 10.0,
                "entry_px": 0.40,
                "best_bid": 0.99,
                "status": "AWAITING_REDEMPTION",
            }
            harv._grad_tourn_open_positions["900498_DELAYED"] = {
                "market_id": "900498_DELAYED",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "shares": 10.0,
                "entry_px": 0.40,
                "best_bid": 0.65,
                "exit_order_id": "DEL_1",
                "exit_order_status": "SALVAGE_DELAYED_PENDING",
                "status": "POSITION_CONFIRMED",
            }
            with _live_ctx(harv):
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts))
            harv._grad_tourn_open_positions.pop("900499_SETTLE", None)
            harv._grad_tourn_open_positions.pop("900498_DELAYED", None)

            # Case B: Eligible V1 position in EARLY_TP whose opp_book fails complement routing (`ask=0.50 > cap=0.35`,
            # bid/ask spread disqualifies Sub-Path B) gets stamped non-cash by `_try_bucket2_complement_merge_router`.
            harv._grad_tourn_open_positions["900501"] = {
                "market_id": "900501",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "900501_Y",
                "opp_token_id": "900501_N",
                "condition_id": "0x" + ("cc" * 32),
                "shares": 10.0,
                "entry_px": 0.40,
                "p_side_model": 0.60,
                "cost_usd": 4.00,
                "order_version": 2,
                "neg_risk": False,
                "exit_order_id": "TP_V1_BAD_OPP",
                "exit_order_status": "RESTING_TP_MAKER",
                "target_exit_price": 0.65,
                "tp_trigger_bid": 0.62,
                "tp_posted_ts": now_ts - 5.0,
                "best_bid": 0.62,
                "status": "POSITION_CONFIRMED",
                "_override_tp_book": _obk(0.62, 0.66, now_ts),
                "_override_opp_book": _obk(0.10, 0.60, now_ts),
            }
            with _live_ctx(harv):
                step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts)
                self.assertIn("900501", harv._grad_tourn_comp_noncash_until)
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts + 2.0))
                self.assertEqual(ex.canceled, [])

            # Case C: Genuine V1 position eligible for Sub-Path A (`opp_bk ask=0.30 <= cap=0.35`) IS cash-starved
            # (`bankroll=50, park=$45 -> free_pusd=$1.50 < $3 + floor`), so complement router preempts ON DEMAND and merges!
            harv._grad_tourn_open_positions = {
                "900502": {
                    "market_id": "900502",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "side": "YES",
                    "token_id": "900502_Y",
                    "opp_token_id": "900502_N",
                    "condition_id": "0x" + ("dd" * 32),
                    "shares": 10.0,
                    "entry_px": 0.40,
                    "p_side_model": 0.60,
                    "cost_usd": 4.00,
                    "order_version": 2,
                    "neg_risk": False,
                    "status": "POSITION_CONFIRMED",
                    "_override_tp_book": _obk(0.62, 0.66, now_ts),
                    "_override_opp_book": _obk(0.28, 0.30, now_ts),
                }
            }
            harv.live_bankroll = 50.0
            harv._last_known_collateral = 50.0
            ex.bankroll = 50.0
            with _live_ctx(harv):
                res_cm = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts + 3.0)
            self.assertEqual(ex.canceled, ["OID_7821446"])
            self.assertTrue(any(a.get("action") == "EARLY_TP_COMPLEMENT_MERGE" for a in res_cm["actions"]))
            self.assertEqual(len(ex.merges), 1)

    def test_03_funded_smaller_clip_spares_parking_while_starved_t4c_preempts_once_for_exact_kelly(self) -> None:
        now_ts = 1797472500.0
        # Case A: `bankroll=82`, `park=$50`, `GRADUATED_TOURNAMENT free_collat=$12.00` (< $14.88 blind buffer),
        # while capped `suggested_notional_usd=$4.50` -> executes T4C WITHOUT evicting BOND1 parking!
        sig_small = _t4c_sig("7705901", "T4C_SMALL_OK", now_ts, extra={"suggested_notional_usd": 4.50})
        park = {"MKR_7821446_INTENT": _park_intent("7821446", "OID_7821446", 50.0, now_ts - 200.0)}
        with tempfile.TemporaryDirectory() as td:
            harv, ex = _mk_live_harv(
                Path(td),
                bankroll=82.0,
                nav=124.0,
                parking_intents=park,
                signals=[sig_small],
                rb_overrides={"barbell_kelly_ignore_signal_notional": False},
            )
            with _live_ctx(harv):
                res_small = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_ts)
            self.assertIn("7705901", harv._grad_tourn_active_quotes)
            self.assertEqual(ex.canceled, [])
            self.assertIn("MKR_7821446_INTENT", harv.pending_entry_intents)
            self.assertEqual(res_small["_idle_parking_preempt_needed_usd"], 0.0)

        # Case B: `bankroll=82`, `park=$62` -> `GRADUATED_TOURNAMENT free_collat=$0.00`; valid T4C needs cash
        # passed via `signals_override` / `_r0_ws_fast_signals` -> preserves signals on Pass 2, preempts once, & posts!
        sig_starved = _t4c_sig("7705902", "T4C_STARVED_OK", now_ts)
        park_b = {"MKR_7821446_INTENT": _park_intent("7821446", "OID_7821446", 62.0, now_ts - 200.0)}
        with tempfile.TemporaryDirectory() as td:
            harv_b, ex_b = _mk_live_harv(
                Path(td),
                bankroll=82.0,
                nav=124.0,
                parking_intents=park_b,
                signals=[],
            )
            harv_b._r0_ws_fast_signals = {"WS_7705902": sig_starved}
            with _live_ctx(harv_b):
                res_b = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_ts)
            self.assertIn("7705902", harv_b._grad_tourn_active_quotes)
            self.assertEqual(ex_b.canceled, ["OID_7821446"])
            self.assertNotIn("MKR_7821446_INTENT", harv_b.pending_entry_intents)
            self.assertEqual(harv_b._grad_tourn_demand_cash_usd, 0.0)
            self.assertEqual(res_b["_idle_parking_preempt_needed_usd"], 0.0)

        # Case C: `_sw_fd_cap == free_collat` (`$5.00`) must NOT unnecessarily evict parking!
        sig_fd_match = _t4c_sig("7705903", "T4C_FD_MATCH", now_ts)
        park_c = {"MKR_7821446_INTENT": _park_intent("7821446", "OID_7821446", 57.0, now_ts - 200.0)}
        with tempfile.TemporaryDirectory() as td:
            harv_c, ex_c = _mk_live_harv(
                Path(td),
                bankroll=82.0,  # 82 - 57 - 20 = 5.00 free_collat
                nav=124.0,
                parking_intents=park_c,
                signals=[sig_fd_match],
                rb_overrides={"non_r0_max_per_factor_direction_usd": 5.0, "barbell_net_delta_crypto_cap_usd": 5.0},
            )
            with _live_ctx(harv_c):
                res_c = step_v14_graduated_tournament_orchestrator(harv_c, now_ts=now_ts)
            self.assertIn("7705903", harv_c._grad_tourn_active_quotes)
            self.assertEqual(ex_c.canceled, [])
            self.assertEqual(res_c["_idle_parking_preempt_needed_usd"], 0.0)

    def test_04_sll_idle_parking_budget_blocks_subsecond_self_preempt_and_breakers_suppress(self) -> None:
        now_ts = 1797472600.0
        sig_fresh = _t4c_sig("7705999", "T4C_FRESH_NEED", now_ts)
        with tempfile.TemporaryDirectory() as td:
            harv, ex = _mk_live_harv(Path(td), bankroll=45.0, nav=124.0, signals=[sig_fresh])
            rb = harv.holistic_config["riskless_boxes"]
            gsn = {"daily_net_pnl": 0.0}
            with _live_ctx(harv):
                # 1. With unvetoed fresh Bucket-2 demand (`req_b2 = $12.00` at $45 NAV, `fast_res = $20.00`), idle parking
                # reserves `$32.00` raw collateral so budget = `45.0 - 32.00 = 13.00` (NEVER triggers 0.3s cancel!).
                self.assertTrue(_has_actionable_bucket2_demand_sync(harv, now_ts))
                bud_park, _, _ = compute_sll_entry_budget(
                    harv,
                    "BOND1_UMA_RESOLUTION_CARRY",
                    "7829001",
                    45.0,
                    True,
                    True,
                    rb,
                    rb,
                    gsn,
                    600.0,
                    now_ts,
                    candidate_box={"market_id": "7829001", "_idle_cash_parking": True},
                )
                self.assertLessEqual(bud_park, 13.00 + 1e-6)
                self.assertGreater(bud_park, 12.0)
                harv.pending_entry_intents["MKR_7829001_INTENT"] = _park_intent(
                    "7829001", "OID_7829001", bud_park, now_ts - 0.3
                )
                self.assertEqual(preempt_idle_cash_parking_for_bucket2_sync(harv, now_ts=now_ts)["evicted"], [])

                # Regular non-parking BOND1 order (`0.365 * 45 = $16.42`) is NOT curbed by Bucket-2 parking reservation!
                harv.pending_entry_intents.clear()
                bud_reg, _, _ = compute_sll_entry_budget(
                    harv,
                    "BOND1_UMA_RESOLUTION_CARRY",
                    "7829002",
                    45.0,
                    True,
                    True,
                    rb,
                    rb,
                    gsn,
                    600.0,
                    now_ts,
                    candidate_box={"market_id": "7829002", "_idle_cash_parking": False},
                )
                self.assertGreater(bud_reg, bud_park)

                # 2. HWM drawdown pause suppresses probabilistic T4C demand while keeping T3E exempt!
                harv._grad_tourn_hwm_paused_bucket2 = True
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts))
                sig_t3e = _t4c_sig("7705998", "T3E_EXEMPT", now_ts)
                sig_t3e["track_id"] = "T3E_LIVE_METAR_WEATHER_LOCK"
                harv._barbell_signals_path.write_text(json.dumps(sig_t3e) + "\n", encoding="utf-8")
                rb["barbell_graduated_tracks"] = ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T3E_LIVE_METAR_WEATHER_LOCK"]
                rb["graduated_wave1_allowed_barbell_tracks"] = ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "T3E_LIVE_METAR_WEATHER_LOCK"]
                self.assertTrue(_has_actionable_bucket2_demand_sync(harv, now_ts))

                # 3. Auto-paused track + BOOK veto suppression
                harv._grad_tourn_hwm_paused_bucket2 = False
                harv._barbell_signals_path.write_text(json.dumps(sig_fresh) + "\n", encoding="utf-8")
                harv._grad_tourn_auto_paused_tracks["T4C_MIDRANGE_DERIBIT_IV_SKEW"] = {"ts": now_ts - 10.0}
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts))
                harv._grad_tourn_auto_paused_tracks.clear()
                harv._grad_tourn_signal_veto_cache = {
                    "T4C_FRESH_NEED": {"kind": "BOOK", "until_ts": now_ts + 20.0, "emitted_ts": sig_fresh["emitted_ts"]}
                }
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts + 5.0))
                self.assertTrue(_has_actionable_bucket2_demand_sync(harv, now_ts + 25.0))

                # 4. Stale >90s signal & wave2 deferred track & non-double-subtraction of _prepost_sll_reserved_usd
                harv._grad_tourn_signal_veto_cache.clear()
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts + 120.0))  # 125s > 90s cap
                rb["wave2_deferred_barbell_tracks"] = ["T4C_MIDRANGE_DERIBIT_IV_SKEW"]
                self.assertFalse(_has_actionable_bucket2_demand_sync(harv, now_ts))
                rb["wave2_deferred_barbell_tracks"] = []

                harv.pending_entry_intents.clear()
                harv._prepost_sll_reserved_usd = {"OTHER_PREPOST": 5.0}
                bud_no_dbl, _, _ = compute_sll_entry_budget(
                    harv,
                    "BOND1_UMA_RESOLUTION_CARRY",
                    "7829003",
                    45.0,
                    True,
                    True,
                    rb,
                    rb,
                    gsn,
                    600.0,
                    now_ts,
                    candidate_box={"market_id": "7829003", "_idle_cash_parking": True},
                )
                # `45 - 5 (_prepost) - 20 (fast_res) - 12 (req_b2) = 8.00` (would be 3.00 if double-subtracted!)
                self.assertAlmostEqual(bud_no_dbl, 8.00, places=2)

    def test_05_hygiene_manifest_bundle_pure_lf_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl190_idle_parking_bucket2_anti_churn.py"
        self.assertIn(rel_test, dep.DEPLOY_MANIFEST)
        self.assertIn(rel_test, dep.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertIn(rel_test, [p for p, _ in full_bundle.HARVESTER_TEST_MODULES])

        touched = [
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            rel_test,
        ]
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        # Test PermissionGate with non-empty unified-diff-like lines touching only permitted files
        synthetic_diff = "\n".join(f"--- a/{rel}\n+++ b/{rel}\n+ # PCL-190 benign plumbing fix" for rel in touched)
        ok, viols = PermissionGate().inspect_candidate_diff(touched, synthetic_diff)
        self.assertTrue(ok, f"PermissionGate rejected PCL-190 files: {viols}")
        self.assertEqual(viols, [])


if __name__ == "__main__":
    unittest.main()
