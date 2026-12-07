"""M3 regression tests: R0 utilization unlock, SP2 NoneType/Scenario-Wall sizing, LP_2B hardening, and deploy manifest."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
import tests  # noqa: E402, F401

if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate, load_autonomy_config  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER  # noqa: E402
from src.polymarket_research.polymarket_live_harvester import (  # noqa: E402
    PolymarketLiveHarvester,
    position_is_settlement_receivable,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    _effective_per_market_scaling_cap,
    cancel_and_reconcile_lp2b_paired_bid,
    check_harvester_fail_closed_accounting_halt,
    compute_r1_scenario_wall_clip_cap_usd,
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    is_xm_passive_maker_permitted,
    manage_v8_lp_2b_post_clinch_tail_lock,
    maybe_cap_gatling_budget_sync,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    check_strict_pure_riskless_candidate_gate,
)

REPO_ROOT = _REPO_ROOT

_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


def _make_stub_harvester(*, dry_run: bool = False, active_positions=None, pending_entry_intents=None, rb_cfg=None, executor=None):
    h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
    h.dry_run = dry_run
    h.hold_to_maturity = True
    h.max_exposure = 192.55
    h.active_positions = dict(active_positions or {})
    h.pending_entry_intents = dict(pending_entry_intents or {})
    h._riskless_boxes_cfg = dict(rb_cfg or {})
    h._grad_tourn_auto_paused_tracks = {}
    h._inflight_maker_anchor_keys = set()
    h._inflight_phase3a_maker_ids = set()
    h._inflight_directional_entry_ids = set()
    h._seen_shock_order = {}
    h.seen_shock_ids = set()
    h._seen_d1_box_keys = set()
    h._seen_d1_box_order = {}
    h._seen_d1_box_ts = {}
    h.traded_market_ids = set()
    h.trades_per_market = {}
    h.trades_per_market_direction = {}
    h.closed_positions = []
    h.redeemed_tx_hashes = []
    h.redeemed_tx_consumed_usd = {}
    h.pre_split_inventory_state = {}
    h.archived_closed_pnl_rollup = {"archived_count": 0, "archived_net_pnl_usd": 0.0, "archived_by_sleeve": {}}
    h.risk_halt = False
    h.reconciliation_required = False
    h.global_halt_reasons = []
    h.ticket_notional = 10.0
    h.dynamic_sizing = True
    h.max_concurrent_positions = 10
    h.trades_this_hour = 0
    h.current_hour_window = 0
    h.executor = executor
    h.save_state = mock.MagicMock()
    h.save_state_async = mock.AsyncMock()
    h._last_known_collateral = 192.55
    h.live_bankroll = 192.55
    h.total_account_equity = 192.55
    h.reconciled_nav_usd = 192.55
    h.risk_controller = types.SimpleNamespace(
        halted=False,
        halt_reason="",
        consecutive_losses=0,
        daily_realized_loss=0.0,
        non_directional_realized_pnl=0.0,
        last_loss_date_utc="2026-12-05",
        min_equity_floor_usd=30.0,
        is_halted=lambda: False,
        is_riskless_box_halted=lambda: False,
        record_trade_pnl=mock.MagicMock(),
        check_equity_drawdown=mock.MagicMock(),
    )
    h._is_v5_unleashed_active = lambda: True
    h._is_v5_live_strict = lambda: True
    h._is_d1_box_halted = lambda: False
    h._is_unlimited_slots_active = lambda: True
    h._active_box_ids = lambda: set()
    h._risk_bearing_positions = lambda: []
    h._has_custom_get_market_book = lambda: True
    h._effective_sizing_equity_usd = lambda eq, *_a, **_kw: (float(eq), False)
    h._update_equity_tier = lambda *_a, **_kw: None
    h._record_ft_candidate_funnel = lambda *_a, **_kw: None
    h._clear_sll_event_poll_cooldowns = lambda *_a, **_kw: None
    h._mark_token_pre_bal_dirty = lambda *_a, **_kw: None
    h._ws_snap_fully_filled = lambda snap, req: bool(isinstance(snap, dict) and float(snap.get("size_matched") or 0.0) >= float(req) - 0.01)
    h.get_position_market_value = lambda p, *_a, **_kw: float(p.get("notional_usd", 0.0) or 0.0)
    h._refresh_global_halt = lambda authoritative=False: PolymarketLiveHarvester._refresh_global_halt(h, authoritative=authoritative)
    return h


class TestR3R0UnlockS2PresplitAndLp2bHardening(unittest.TestCase):
    def test_01_sp2_ncaab_none_volume_does_not_crash_with_nonetype_ge_float(self) -> None:
        now_t = time.time()
        cancel_calls: list[str] = []
        book_poll_calls: list[str] = []

        class _FakeClobExec:
            def __init__(self) -> None:
                self.client = types.SimpleNamespace(_mock_children=None)
                self._tick_size_cache = {"tok_ncaab_yes": 0.001}
                self._user_ws_cache = None

            def get_collateral_balance(self) -> float:
                return 192.55

            def get_wallet_token_balance(self, tok_id: str):
                return 0.0, "ONCHAIN"

            def get_market_book(self, tok_id: str):
                book_poll_calls.append(tok_id)
                if tok_id == "tok_ncaab_yes":
                    return {
                        "bids": [{"price": "0.978", "size": "40"}],
                        "asks": [{"price": "0.988", "size": "40"}],
                        "minimum_tick_size": "0.001",
                    }
                return {
                    "bids": [{"price": "0.012", "size": "40"}],
                    "asks": [{"price": "0.022", "size": "40"}],
                    "minimum_tick_size": "0.001",
                }

            def post_maker_entry_order(self, **kwargs):
                return {"success": True, "orderID": "oid_sp2_ncaab_1", "price": kwargs["price"], "shares": 5.0}

            def get_order_fill_summary(self, oid: str, tok_id: str = ""):
                return {"matched": 5.0, "avg_price": 0.979, "cash": 4.895, "fee": 0.0, "terminal": True}

            def cancel_order(self, oid: str):
                cancel_calls.append(oid)
                return {"is_canceled": True, "matched": 0.0}

            def invalidate_collateral_cache(self) -> None:
                return None

            def set_cached_collateral(self, val: float) -> None:
                return None

        ex = _FakeClobExec()
        h = _make_stub_harvester(dry_run=False, executor=ex)
        h.enforce_gatling_sizing = True
        h.enforce_bond1_smart_queue = False
        h.risk_config = {"enable_single_leg_maker_bond1": True, "bond1_book_poll_sec": 0.02}
        h._test_maker_keep_sec = 0.25
        h._wallet_token_balance = lambda tok: (0.0, "ONCHAIN")
        h._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
        h._startup_reconciled = True
        h._reconciling_market_ids = lambda: set()
        h._reconcile_maker_entry_fill = mock.AsyncMock(
            return_value=({"is_canceled": False, "outcome": "FILLED"}, {"matched": 5.0, "avg_price": 0.979, "cash": 4.895, "fee": 0.0, "terminal": True}, 5.0, 0.979)
        )
        h._make_single_leg_lock_pos = lambda *a, **kw: {
            "trade_id": a[0], "box_type": a[1], "sleeve": a[2], "asset": a[3], "market_id": a[5],
            "condition_id": a[6], "token_id": a[7], "entry_shares": a[10], "remaining_shares": a[10],
            "notional_usd": a[11], "status": "POSITION_CONFIRMED", "exit_order_status": "DETERMINISTIC_TERMINAL_HOLD",
        }

        cand_ncaab = {
            "box_id": "SP2_NCAAB_NONE_VOL",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve": "SP2_NBA_ENDGAME_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "sport": "NCAAB",
            "league": "NCAAB",
            "event_id": "evt_ncaab_1",
            "leg_a_market_id": "990101",
            "leg_a_condition_id": "0xcond_ncaab",
            "leg_a_token_id": "tok_ncaab_yes",
            "leg_a_opp_token_id": "tok_ncaab_no",
            "leg_b_token_id": "tok_ncaab_no",
            "leg_a_side": "YES",
            "leg_a_neg_risk": False,
            "leg_a_tick_size": 0.001,
            "anchor_bid_px": 0.979,
            "min_resting_bid": 0.965,
            "max_box_cost_net": 0.985,
            "max_opp_bid": 0.025,
            "p_model": 0.985,
            "expiry_ts": now_t + 600.0,
            "ts_unix": now_t,
            "ask_depth_usd": 39.5,
            "volume_source_missing": True,
            "volume_24h_usd": None,
            "total_volume_usd": None,
        }

        snap_rb = {
            **dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {}),
            "enable_single_leg_maker_bond1": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "enable_r1_daily_loss_breaker": False,
            "paused_riskless_sleeves": ["B2_BARRIER_NO_LOCK", "LP_2A_COVER_FLOOR_COMPLETE_SET"],
            "gatling_enabled": True,
            "r1_max_nav_pct": 0.058,
            "sp2_canary_clip_cap_usd": 12.0,
            "non_r0_max_per_factor_direction_usd": 6.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.03,
            "non_r0_max_total_open_exposure_usd": 30.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.15,
        }
        with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], snap_rb, clear=False), mock.patch(
            "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
            return_value=({"SP2_NBA_ENDGAME_LOCK": {"wins": 10, "losses": 0, "graduated": True}}, {}, None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            res = asyncio.run(h.maybe_execute_graduated_single_leg_maker_lock(cand_ncaab))

        self.assertTrue(res.get("executed"), f"SP2 NCAAB candidate with None volume failed: {res}")
        self.assertGreaterEqual(book_poll_calls.count("tok_ncaab_yes"), 2, "Live monitor loop must execute book poll (L10677)!")
        self.assertEqual(cancel_calls, [])

    def test_02_sp2_and_b2_clip_sizing_clamps_to_scenario_wall_headroom(self) -> None:
        rb_wall = {
            "gatling_enabled": True,
            "gatling_fast_gun_reserve_usd": 20.0,
            "gatling_base_clip_core_usd": 42.0,
            "r1_max_nav_pct": 0.058,
            "sp2_canary_clip_cap_usd": 12.0,
            "b2_canary_clip_cap_usd": 12.0,
            "non_r0_max_per_factor_direction_usd": 6.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.03,
            "non_r0_max_total_open_exposure_usd": 30.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.15,
        }
        h = _make_stub_harvester(dry_run=False, rb_cfg=rb_wall)
        h.enforce_gatling_sizing = True
        h.risk_config = {"enable_single_leg_maker_bond1": True}
        cand_sp2 = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "event_id": "evt_1", "market_id": "m_1"}
        cand_b2 = {"sleeve_source": "B2_BARRIER_NO_LOCK", "asset": "BTC", "barrier_direction": "UP", "market_id": "m_2"}

        # At $192.55 NAV with 0 open non-R0, Scenario Wall caps SP2/B2 at min($6.00, 3% * 192.55) = $5.78 (not $11.17!)
        sp2_cap = compute_r1_scenario_wall_clip_cap_usd(h, "SP2_NBA_ENDGAME_LOCK", 192.55, rb_wall, candidate_box=cand_sp2)
        self.assertAlmostEqual(sp2_cap, 5.78, places=2)
        g_sp2 = maybe_cap_gatling_budget_sync(h, 50.0, 192.55, 0.0, "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", True, rb_wall, candidate_box=cand_sp2)
        self.assertLessEqual(g_sp2, 5.78)
        g_sll_b2 = compute_sll_and_carry_gatling_budget(h, 50.0, 192.55, 0.0, "SINGLE_LEG_MAKER_LOCK", "B2_BARRIER_NO_LOCK", True, rb_wall, candidate_box=cand_b2)
        self.assertLessEqual(g_sll_b2, 5.78)

        with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], rb_wall, clear=False):
            bud_sp2, _, _ = compute_sll_entry_budget(
                h, "SP2_NBA_ENDGAME_LOCK", "m_1", 192.55, True, True, rb_wall, h.risk_config,
                {"riskless_boxes": rb_wall, "sizing_tiers": {}}, 900.0, time.time(), candidate_box=cand_sp2,
            )
            self.assertLessEqual(bud_sp2, 5.78)
            self.assertGreaterEqual(bud_sp2, 5.00)

        # With $25.00 total non-R0 exposure already open, remaining total headroom is $28.88 - $25.00 = $3.88
        h.active_positions = {
            "T2B_1": {"sleeve": "BARBELL_T2B_SPORTS_SHARP_ANCHOR", "event_id": "evt_other", "market_id": "m_other", "notional_usd": 25.0, "status": "POSITION_CONFIRMED"}
        }
        rem_sp2 = compute_r1_scenario_wall_clip_cap_usd(h, "SP2_NBA_ENDGAME_LOCK", 192.55, rb_wall, candidate_box=cand_sp2)
        self.assertAlmostEqual(rem_sp2, 3.88, places=2)
        g_sp2_rem = maybe_cap_gatling_budget_sync(h, 50.0, 167.55, 25.0, "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", True, rb_wall, candidate_box=cand_sp2)
        self.assertLessEqual(g_sp2_rem, 3.88)

        # Same factor-direction partial open ($3.00) -> remaining headroom $2.78
        h.active_positions = {
            "SP2_SAME_EVT": {"sleeve": "SP2_NBA_ENDGAME_LOCK", "event_id": "evt_1", "market_id": "m_1", "notional_usd": 3.0, "status": "POSITION_CONFIRMED"}
        }
        self.assertAlmostEqual(compute_r1_scenario_wall_clip_cap_usd(h, "SP2_NBA_ENDGAME_LOCK", 192.55, rb_wall, candidate_box=cand_sp2), 2.78, places=2)
        with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], rb_wall, clear=False):
            self.assertAlmostEqual(_effective_per_market_scaling_cap(h, "m_1"), 5.78, places=2)

        # Legacy disabled config (`non_r0_max_* = 0.0`) leaves Phase-2 5.8% ($11.17) untouched
        rb_legacy = {**rb_wall, "non_r0_max_per_factor_direction_usd": 0.0, "non_r0_max_per_factor_direction_nav_pct": 0.0, "non_r0_max_total_open_exposure_usd": 0.0, "non_r0_max_total_open_exposure_nav_pct": 0.0}
        self.assertIsNone(compute_r1_scenario_wall_clip_cap_usd(h, "SP2_NBA_ENDGAME_LOCK", 192.55, rb_legacy, candidate_box=cand_sp2))
        g_legacy = maybe_cap_gatling_budget_sync(h, 50.0, 192.55, 0.0, "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", True, rb_legacy, candidate_box=cand_sp2)
        self.assertAlmostEqual(g_legacy, 11.17, places=2)

    def test_03_idle_r0_sleeves_unblocked_by_d1_probation_and_s2_presplit_accounting_roundtrip(self) -> None:
        rb_cfg = {
            "strict_pure_riskless_mode": True,
            "enable_d1_live_probation_circuit_breaker": True,
            "d1_probation_max_consecutive_losses": 2,
            "d1_probation_breaker_tripped": True,
            "paused_riskless_sleeves": ["B2_BARRIER_NO_LOCK", "LP_2A_COVER_FLOOR_COMPLETE_SET"],
            "enable_v8_lp_2a_cover_floor_complete_set": False,
            "enable_domain_b_rebate_maker_live": False,
            "enable_s2_twap_lock_live": False,
            "enable_xm_passive_maker_canary": True,
            "enable_s2_negrisk_presplit_yes_live": True,
            "non_r0_max_per_factor_direction_usd": 6.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.03,
            "non_r0_max_total_open_exposure_usd": 30.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.15,
            "gatling_enabled": True,
            "gatling_fast_gun_reserve_usd": 20.0,
            "live_sleeve_reset_entry_ts": {"D1_SAME_ORACLE_DOMINANCE_BOX": 1796146500.0},
        }
        ex = types.SimpleNamespace(
            client=types.SimpleNamespace(_mock_children=None),
            safe_atomic_router_verified=True,
        )
        h = _make_stub_harvester(dry_run=False, rb_cfg=rb_cfg, executor=ex)
        # Seed 2 D1 losses to ensure D1 probation is tripped in live mode
        h.closed_positions = [
            {"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "entry_ts": 1796146600.0, "notional_usd": 10.0, "net_pnl_usd": -0.80, "won": False},
            {"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "entry_ts": 1796146700.0, "notional_usd": 10.0, "net_pnl_usd": -0.79, "won": False},
        ]
        # Saturate non-R0 exposure to prove pure-R0 is NEVER throttled by non-R0 Scenario Wall
        h.active_positions = {
            "NON_R0_1": {"sleeve": "BARBELL_T2B_SPORTS_SHARP_ANCHOR", "market_id": "m_nr0", "notional_usd": 30.0, "remaining_shares": 30.0, "status": "POSITION_CONFIRMED"}
        }

        for slv, btype in (
            ("BOND1_UMA_RESOLUTION_CARRY", "SINGLE_LEG_MAKER_LOCK"),
            ("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "SINGLE_LEG_MAKER_LOCK"),
            ("BOND3_MULTISOURCE_DEAD_SPLIT", "SINGLE_LEG_MAKER_LOCK"),
            ("ZEROFEE1_C1_COMPLETE_SET", "COMPLETE_SET"),
            ("NR2_CONVERT_NO_SUBSET_ARB", "NEGRISK_CONVERT"),
            ("S2_NEGRISK_PRESPLIT_YES", "NEGRISK_CONVERT"),
        ):
            cand = {
                "box_id": f"{slv}_1",
                "box_type": btype,
                "sleeve": slv,
                "sleeve_source": slv,
                "market_id": f"mkt_{slv}",
                "condition_id": f"0xcond_{slv}",
                "p_model": 0.9995,
                "box_cost_net": 0.990,
                "min_state_net_payoff_usd": 0.05,
                "deterministic_clinch_verified": True,
                **({"rule_verified": True} if slv == "ZEROFEE1_C1_COMPLETE_SET" else {}),
                "convert_mode": "NR2_PURE_CASH_CONVERT" if slv.startswith("NR2") else "",
                **({"no_legs": [{"token_id": "t_nr2_1"}, {"token_id": "t_nr2_2"}]} if slv.startswith("NR2") else {}),
                **(
                    {
                        "convert_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                        "combo_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                        "pre_split_inventory_backed": True,
                        "atomic_onchain_bundle": True,
                        "atomic_onchain_execution": True,
                        "atomic_router_verified": True,
                        "sequential_clob_legs": False,
                        "neg_risk": True,
                        "neg_risk_augmented": False,
                        "yes_sell_legs": [{"token_id": f"t_s2_{i}"} for i in range(3)],
                    }
                    if slv == "S2_NEGRISK_PRESPLIT_YES"
                    else {}
                ),
                "leg_a_condition_id": f"0xcond_{slv}",
                "leg_b_condition_id": f"0xcond_{slv}",
                "leg_a_market_id": f"mkt_{slv}",
                "leg_b_market_id": f"mkt_{slv}",
                "fee_rate": 0.0,
            }
            self.assertIsNone(
                check_strict_pure_riskless_candidate_gate(h, cand, rb_cfg, is_maker=(btype == "SINGLE_LEG_MAKER_LOCK")),
                f"Healthy R0 sleeve {slv} was unexpectedly blocked!",
            )
            self.assertIsNone(compute_r1_scenario_wall_clip_cap_usd(h, slv, 192.55, rb_cfg, candidate_box=cand))

        for xm_sl in ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "B3_BARRIER_MONO_BOX", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"):
            xm_ok, xm_rsn = is_xm_passive_maker_permitted(xm_sl, rb_cfg, riskless_only_mode=True)
            self.assertTrue(xm_ok, f"XM_PASSIVE sleeve {xm_sl} blocked: {xm_rsn}")
            self.assertIsNone(compute_r1_scenario_wall_clip_cap_usd(h, xm_sl, 192.55, rb_cfg))

        # S2_NEGRISK_PRESPLIT_YES partial held YES leg registered in active_positions survives save/load & PAAAccountant check
        with tempfile.TemporaryDirectory() as tmp:
            st_p = Path(tmp) / "live_harvester_state.json"
            h_s2 = PolymarketLiveHarvester(dry_run=True)
            h_s2.state_file = st_p
            h_s2._last_known_collateral = 175.0
            h_s2.active_positions = {
                "GTRN_S2_PRESPLIT_1": {
                    "trade_id": "GTRN_S2_PRESPLIT_1",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "sleeve": "S2_NEGRISK_PRESPLIT_YES",
                    "sleeve_source": "S2_NEGRISK_PRESPLIT_YES",
                    "market_id": "991001",
                    "condition_id": "0xcond_991001",
                    "token_id": "tok_yes_991001",
                    "remaining_shares": 12.0,
                    "entry_shares": 12.0,
                    "notional_usd": 4.20,
                    "status": "POSITION_CONFIRMED",
                    "hold_to_maturity_lock": True,
                }
            }
            h_s2.save_state()
            h_re = PolymarketLiveHarvester(dry_run=True)
            h_re.state_file = st_p
            h_re.load_state()
            self.assertIn("GTRN_S2_PRESPLIT_1", h_re.active_positions)
            self.assertEqual(h_re.active_positions["GTRN_S2_PRESPLIT_1"]["sleeve"], "S2_NEGRISK_PRESPLIT_YES")
            self.assertEqual(check_harvester_fail_closed_accounting_halt(h_re, default_state_file=st_p), [])

    def test_04_lp2b_paired_bid_noncrypto_recovery_exempt_from_schema_hold_and_race_fill_safe(self) -> None:
        parent_tid = "LOCK1_LIVE_SPY_1796418000_80971"
        pb_tid = f"LP2B_PB_{parent_tid}"
        pb_intent = {
            "trade_id": pb_tid,
            "parent_trade_id": parent_tid,
            "sleeve": "LP_2B_POST_CLINCH_TAIL_LOCK",
            "box_type": "LP_2B_PAIRED_BID",
            "market_id": "7580971",
            "condition_id": "0xaeb67c",
            "token_id": "tok_spy_no",
            "target_token": "",
            "asset": "",
            "candle_open_spot": 0.0,
            "candle_expiry_ts": 0.0,
            "order_id": "0xpb_spy_1",
            "entry_order_id": "0xpb_spy_1",
            "bid_px": 0.985,
            "posted_shares": 10.0,
            "notional_usd": 9.85,
            "entry_ts": 1796418387.5,
        }

        # 1) Filled LP2B_PB_* on non-crypto SPY (candle_open_spot=0.0, candle_expiry_ts=0.0) NEVER sets RECONCILIATION_HOLD_INCOMPLETE_SCHEMA
        h = _make_stub_harvester(
            dry_run=False,
            active_positions={
                parent_tid: {
                    "trade_id": parent_tid,
                    "token_id": "tok_spy_no",
                    "target_token": "NO",
                    "asset": "SPY",
                    "remaining_shares": 10.0,
                    "lp2b_paired_bid_order_id": "0xpb_spy_1",
                    "status": "POSITION_CONFIRMED",
                }
            },
            pending_entry_intents={pb_tid: dict(pb_intent)},
        )
        h._classify_entry = lambda *_a, **_kw: {
            "verdict": "ARRIVED", "proof": "EXCHANGE_TRADE_HISTORY", "balance": 20.0, "delta": 10.0, "source": "EXCHANGE_TRADES",
            "shares": 10.0, "notional_usd": 9.85, "avg_price": 0.985, "trade_ids": ["t_pb_1"],
        }
        res_rec = h._recover_pending_intent(pb_tid, h.pending_entry_intents[pb_tid])
        self.assertEqual(res_rec, "RECOVERED")
        self.assertNotIn(pb_tid, h.pending_entry_intents)
        self.assertIn(pb_tid, h.active_positions)
        rec_p = h.active_positions[pb_tid]
        self.assertNotEqual(rec_p["exit_order_status"], "RECONCILIATION_HOLD_INCOMPLETE_SCHEMA")
        self.assertEqual(rec_p["exit_order_status"], "DETERMINISTIC_TERMINAL_HOLD")
        self.assertEqual(rec_p["box_type"], "LP_2B_POST_CLINCH_TAIL_LOCK")
        self.assertEqual(rec_p["target_token"], "NO")
        self.assertTrue(rec_p["v8_post_clinch_locked"])
        with mock.patch("src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt", return_value=[]), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window", return_value=(False, "")
        ):
            self.assertEqual(h._global_halt_reasons(), [])

        # 2) Race-fill guard: cancel_order returns matched=10.0 -> MUST NOT pop intent directly; MUST route to _recover_pending_intent!
        race_ex = types.SimpleNamespace(
            cancel_order=lambda oid: {"is_canceled": False, "matched": 10.0},
            get_order_fill_summary=lambda oid, tok="": {"matched": 10.0, "terminal": True, "status": "MATCHED"},
            release_inventory=mock.MagicMock(),
        )
        h_race = _make_stub_harvester(
            dry_run=False,
            active_positions={parent_tid: {"trade_id": parent_tid, "token_id": "tok_spy_no", "remaining_shares": 10.0, "lp2b_paired_bid_order_id": "0xpb_race"}},
            pending_entry_intents={pb_tid: {**pb_intent, "order_id": "0xpb_race", "entry_order_id": "0xpb_race"}},
            executor=race_ex,
        )
        h_race._classify_entry = lambda *_a, **_kw: {
            "verdict": "ARRIVED", "proof": "CLOB_FILL", "balance": 20.0, "delta": 10.0, "shares": 10.0, "notional_usd": 9.85, "avg_price": 0.985, "trade_ids": ["t_race"],
        }
        race_status = cancel_and_reconcile_lp2b_paired_bid(h_race, parent_tid, h_race.active_positions[parent_tid])
        self.assertEqual(race_status, "RACE_FILL_RECOVERED")
        self.assertIn(pb_tid, h_race.active_positions)
        self.assertNotIn(pb_tid, h_race.pending_entry_intents)

        # 3) Zero-fill proactive cancel on parent exit / SETTLEMENT_RECEIVABLE / _global_halt_reasons sweep
        zf_cancel_calls: list[str] = []
        zf_ex = types.SimpleNamespace(
            cancel_order=lambda oid: (zf_cancel_calls.append(oid) or {"is_canceled": True, "matched": 0.0}),
            get_order_fill_summary=lambda oid, tok="": {"matched": 0.0, "terminal": True, "status": "CANCELED"},
            release_inventory=mock.MagicMock(),
        )
        h_zf = _make_stub_harvester(
            dry_run=False,
            active_positions={
                parent_tid: {
                    "trade_id": parent_tid,
                    "token_id": "tok_spy_no",
                    "remaining_shares": 10.0,
                    "notional_usd": 9.90,
                    "entry_shares": 10.0,
                    "confirmed_realized_cash": 10.0,
                    "filled_exit_shares": 10.0,
                    "realized_exit_fee": 0.0,
                    "lp2b_paired_bid_order_id": "0xpb_zf_1",
                    "status": "AWAITING_ONCHAIN_SETTLEMENT",
                }
            },
            pending_entry_intents={pb_tid: {**pb_intent, "order_id": "0xpb_zf_1", "entry_order_id": "0xpb_zf_1"}},
            executor=zf_ex,
            rb_cfg={"enable_v8_lp_2b_post_clinch_tail_lock": True, "v8_lp_2b_enable_paired_bid_for_qmin": False},
        )
        with mock.patch("src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt", return_value=[]), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window", return_value=(False, "")
        ):
            reasons = h_zf._global_halt_reasons()
        self.assertEqual(reasons, [])
        self.assertEqual(zf_cancel_calls, ["0xpb_zf_1"])
        self.assertEqual(h_zf.pending_entry_intents, {})
        self.assertNotIn("lp2b_paired_bid_order_id", h_zf.active_positions[parent_tid])

        # Also test manage_v8_lp_2b_post_clinch_tail_lock sweep when parent closed
        zf_cancel_calls.clear()
        h_zf.pending_entry_intents[pb_tid] = {**pb_intent, "order_id": "0xpb_zf_2", "entry_order_id": "0xpb_zf_2"}
        h_zf.active_positions.clear()
        with mock.patch("src.polymarket_research.riskless_protocol_v2_expansion.get_v8_riskless_boxes_config", return_value={"enable_v8_lp_2b_post_clinch_tail_lock": False}):
            manage_v8_lp_2b_post_clinch_tail_lock(h_zf, now_ts=1796418600.0)
        self.assertEqual(zf_cancel_calls, ["0xpb_zf_2"])
        self.assertEqual(h_zf.pending_entry_intents, {})

        # 4) Parent _close_position proactively cancels zero-fill paired bid BEFORE popping parent
        zf_cancel_calls.clear()
        close_ex = types.SimpleNamespace(
            cancel_order=lambda oid: (zf_cancel_calls.append(oid) or {"is_canceled": True, "matched": 0.0}),
            get_order_fill_summary=lambda oid, tok="": {"matched": 0.0, "terminal": True, "status": "CANCELED"},
            release_inventory=mock.MagicMock(),
        )
        h_close = _make_stub_harvester(
            dry_run=False,
            active_positions={
                parent_tid: {
                    "trade_id": parent_tid,
                    "token_id": "tok_spy_no",
                    "notional_usd": 9.90,
                    "entry_shares": 10.0,
                    "remaining_shares": 10.0,
                    "confirmed_realized_cash": 10.0,
                    "realized_exit_cash": 10.0,
                    "filled_exit_shares": 10.0,
                    "realized_exit_fee": 0.0,
                    "lp2b_paired_bid_order_id": "0xpb_close_1",
                    "status": "POSITION_CONFIRMED",
                    "is_single_leg_lock": True,
                }
            },
            pending_entry_intents={pb_tid: {**pb_intent, "order_id": "0xpb_close_1", "entry_order_id": "0xpb_close_1"}},
            executor=close_ex,
        )
        h_close._release_position_reservations = mock.MagicMock()
        h_close._consolidate_dominance_box_close = lambda tid, p, cash, fee, pnl, rsn, rec: (False, pnl)
        h_close.calculate_realized_cash_pnl = lambda p, cash, fee: 0.10
        h_close._close_position(parent_tid, h_close.active_positions[parent_tid], "SETTLED", "MAKER_SCALP_FILLED_CLOB", won=True)
        self.assertEqual(zf_cancel_calls, ["0xpb_close_1"])
        self.assertEqual(h_close.pending_entry_intents, {})
        self.assertNotIn(parent_tid, h_close.active_positions)

    def test_05_grad_tourn_auto_paused_tracks_persists_across_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_p = Path(tmp) / "live_harvester_state.json"
            h1 = PolymarketLiveHarvester(dry_run=True)
            h1.state_file = st_p
            h1._grad_tourn_auto_paused_tracks = {
                "T2B_SPORTS_SHARP_ANCHOR": {
                    "reason": "CONSEC_LOSSES_3",
                    "ts": 1796418000.0,
                    "net_pnl_usd": -11.25,
                    "consecutive_losses": 3,
                }
            }
            h1.save_state()

            h2 = PolymarketLiveHarvester(dry_run=True)
            h2.state_file = st_p
            h2.load_state()
            self.assertEqual(h2._grad_tourn_auto_paused_tracks, h1._grad_tourn_auto_paused_tracks)

    def test_06_deploy_manifest_qa_gate_rt10_isolation_and_zero_protected_files(self) -> None:
        manifest_set = set(deploy_mod.DEPLOY_MANIFEST)
        qa_set = set(deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertEqual(len(deploy_mod.DEPLOY_MANIFEST), len(manifest_set))
        self.assertEqual(len(deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE), len(qa_set))

        for new_test in (
            "tests/test_r1_t4c_skew_and_shadow_pruning.py",
            "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
            "tests/test_r3_r0_unlock_s2_presplit_and_lp2b_hardening.py",
        ):
            self.assertIn(new_test, manifest_set)
            self.assertIn(new_test, qa_set)

        # RT-10 isolation: zero overlap with src/directional_alpha/* or scripts/directional_alpha/*
        for rel in deploy_mod.DEPLOY_MANIFEST:
            self.assertFalse(rel.startswith("src/directional_alpha/"), f"RT-10 overlap: {rel}")
            self.assertFalse(rel.startswith("scripts/directional_alpha/"), f"RT-10 overlap: {rel}")

        # Verify LF line endings & PermissionGate on M3 owned files
        m3_files = [
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_r3_r0_unlock_s2_presplit_and_lp2b_hardening.py",
        ]
        cfg = load_autonomy_config(REPO_ROOT / "config/paa_autonomy_config.json")
        gate = PermissionGate(autonomy_cfg=cfg)
        for rel in m3_files:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
            self.assertNotIn(rel, gate.protected_files)
        ok, violations = gate.inspect_candidate_diff(m3_files, "+# M3 verified clean diff\n")
        self.assertTrue(ok, f"PermissionGate rejected M3 files: {violations}")
        self.assertEqual(violations, [])

    def test_07_idle_harvester_invokes_s2_negrisk_presplit_yes_when_barbell_graduated_disabled(self) -> None:
        h = _make_stub_harvester(dry_run=False, active_positions={}, pending_entry_intents={})
        h.executor = types.SimpleNamespace(auth_mode="DRY_RUN", is_authenticated=False)
        h._pos_market_ws = None
        h._last_idle_lp2a_step_ts = 0.0
        h._last_idle_lp2a_boot_ts = 0.0
        h._step_control_plane_supervision = mock.AsyncMock()
        step_calls: list[float] = []
        h._step_v8_lp_2b_and_2a_supervision = lambda now_ts=None: step_calls.append(float(now_ts or 0.0)) or {}

        snap_idle = {
            **dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {}),
            "enable_v8_lp_2a_cover_floor_complete_set": False,
            "enable_domain_b_rebate_maker_live": False,
            "enable_barbell_graduated_live": False,
            "enable_directional_graduated_live": False,
            "enable_s2_negrisk_presplit_yes_live": True,
        }
        with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], snap_idle, clear=False), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.refresh_idle_clob_open_orders_cache_async",
            new=mock.AsyncMock(return_value=None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.check_harvester_fail_closed_accounting_halt",
            return_value=[],
        ), mock.patch(
            "src.polymarket_research.market_math_and_ticks.is_scheduled_polymarket_maintenance_window",
            return_value=(False, ""),
        ):
            asyncio.run(h.check_resolutions_and_manage_positions())

        self.assertEqual(
            len(step_calls),
            1,
            "Idle harvester with active_positions={} and enable_barbell_graduated_live=False MUST still invoke _step_v8_lp_2b_and_2a_supervision for S2_NEGRISK_PRESPLIT_YES!",
        )


if __name__ == "__main__":
    unittest.main()
