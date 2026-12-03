"""PCL-048 (`v14.9`) unit tests: Dedicated D1 Live Probation Circuit Breaker (T1-T5).
Verifies non-bypassability of `ft_cert_2l=True` and shadow Grad-8, daily vs post-watermark
reset semantics, native WS D1 scanner suppression, `MACRO_DOMINANCE` & inline/supervised
residual pooling with legacy `C1_PAIR_`/`LP_2A` exclusion, 100% isolation from non-D1 sleeves,
control-plane telemetry, governance parity, warning logging, and Zero-Trust `PermissionGate`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    eval_ws_d1_dominance_pairs_impl,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    check_strict_pure_riskless_candidate_gate,
    evaluate_d1_and_r0_box_graduation_gate,
    evaluate_d1_live_probation_breaker,
    evaluate_d1_live_probation_status,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_d1_cand(
    *,
    box_id: str = "D1_WS_BTC_1796200000",
    sleeve: str = "D1_SAME_ORACLE_DOMINANCE_BOX",
    box_type: str = "DOMINANCE",
    asset: str = "BTC",
    leg_a_side: str = "UP",
    leg_b_side: str = "DOWN",
) -> dict:
    return {
        "box_id": box_id,
        "box_type": box_type,
        "sleeve_source": sleeve,
        "asset": asset,
        "opportunity_class": "CLASS_A",
        "rule_verified": True,
        "min_state_net_payoff_usd": 0.25,
        "corridor_bps": 12.0,
        "leg_a_side": leg_a_side,
        "leg_b_side": leg_b_side,
        "leg_a_strike": 60000.0,
        "leg_b_strike": 60100.0,
        "leg_a_market_id": "8100001",
        "leg_b_market_id": "8100002",
        "leg_a_token_id": "tok_d1_a",
        "leg_b_token_id": "tok_d1_b",
        "leg_a_limit_price": 0.45,
        "leg_b_limit_price": 0.50,
    }


def _make_closed(
    *,
    trade_id: str,
    sleeve: str = "D1_SAME_ORACLE_DOMINANCE_BOX",
    box_type: str = "DOMINANCE",
    asset: str = "BTC",
    entry_ts: float = 1796150000.0,
    exit_ts: float | None = 1796150300.0,
    settled_at_utc: str = "",
    net_pnl_usd: float = -1.50,
    notional_usd: float = 10.0,
    won: bool = False,
    close_reason: str = "D1_LEGGED_OUT_RESIDUAL_UNWIND",
    extra: dict | None = None,
) -> dict:
    rec = {
        "trade_id": trade_id,
        "box_id": trade_id,
        "sleeve": sleeve,
        "sleeve_source": sleeve,
        "box_type": box_type,
        "asset": asset,
        "entry_ts": entry_ts,
        "notional_usd": notional_usd,
        "net_pnl_usd": net_pnl_usd,
        "won": won,
        "status": "SETTLED",
        "close_reason": close_reason,
    }
    if exit_ts is not None:
        rec["exit_ts"] = exit_ts
    if settled_at_utc:
        rec["settled_at_utc"] = settled_at_utc
    if extra:
        rec.update(extra)
    return rec


class TestD1LiveProbationCircuitBreaker(unittest.TestCase):
    def _base_rb(self, reset_ts: float = 1796146500.0) -> dict:
        return {
            "strict_pure_riskless_mode": True,
            "standing_r0_mandate_graduation_enabled": True,
            "paused_riskless_sleeves": [],
            "enable_exp_d1_bridge": True,
            "d1_probation_breaker_enabled": True,
            "d1_probation_max_post_reset_losses": 2,
            "d1_probation_max_post_reset_net_loss_usd": 4.0,
            "d1_probation_max_daily_net_loss_usd": 3.5,
            "live_sleeve_reset_entry_ts": {"D1_SAME_ORACLE_DOMINANCE_BOX": reset_ts},
        }

    def test_t1_ft_cert_2l_and_shadow_grad8_cannot_bypass_probation_breaker_or_asset_isolation(self) -> None:
        now_f = 1796151000.0  # 2026-12-01 UTC
        shadow_g8 = {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {
                "closed": 30,
                "wins": 30,
                "losses": 0,
                "win_rate": 1.0,
                "legging_adjusted_pnl_t1000_usd": 12.0,
                "total_pnl_usd": 12.0,
            }
        }
        rb = self._base_rb()

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.enforce_standing_r0_mandate = True
            hv._riskless_boxes_cfg = rb

            def _check_both(asset_u: str):
                cand = _make_d1_cand(box_id=f"D1_WS_{asset_u}_1", asset=asset_u)
                l1 = check_strict_pure_riskless_candidate_gate(hv, cand, rb, is_maker=False, now_ts=now_f)
                ok2, _, rsn2 = evaluate_d1_and_r0_box_graduation_gate(
                    hv,
                    cand,
                    box_type="DOMINANCE",
                    sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                    cand_asset=asset_u,
                    zero_fee_box=False,
                    zf_c1_merge_ok=False,
                    zf1_cap=0.985,
                    ft_cert_2l=True,
                    by_sl_map=shadow_g8,
                    by_da_map={},
                    exp_d1=set(),
                    rb_gov_m=rb,
                    rcfg_b1={},
                    enforce_paused_rb=True,
                    riskless_only_mode=True,
                    now_ts=now_f,
                )
                return l1, ok2, rsn2

            # (d) 1 single-asset loss (-$1.87 XRP) blocks XRP even with ft_cert_2l=True + shadow 8/8,
            # while clean BTC still passes until the probation breaker trips.
            hv.closed_positions = [
                _make_closed(trade_id="D1_WS_XRP_1", asset="XRP", entry_ts=1796148000.0, exit_ts=1796148100.0, net_pnl_usd=-1.87)
            ]
            hv._live_sleeve_grad_cache = None
            l1_xrp, ok2_xrp, rsn2_xrp = _check_both("XRP")
            self.assertIsNone(l1_xrp)
            self.assertFalse(ok2_xrp, "XRP must be blocked by per-asset isolation even when ft_cert_2l=True + shadow 8/8")
            self.assertEqual(rsn2_xrp, "D1_NOT_YET_8_OF_8_GRADUATED")

            l1_btc, ok2_btc, rsn2_btc = _check_both("BTC")
            self.assertIsNone(l1_btc)
            self.assertTrue(ok2_btc, f"Clean BTC should pass before breaker trips: {rsn2_btc}")

            # (a) 2 post-reset losses (-$1.50 + -$1.00) -> POST_RESET_LOSS_COUNT blocks BTC even with ft_cert_2l=True
            hv.closed_positions = [
                _make_closed(trade_id="D1_L1", asset="XRP", entry_ts=1796148000.0, exit_ts=1796148100.0, net_pnl_usd=-1.50),
                _make_closed(trade_id="D1_L2", asset="SOL", entry_ts=1796149000.0, exit_ts=1796149100.0, net_pnl_usd=-1.00),
            ]
            hv._live_sleeve_grad_cache = None
            l1_a, ok2_a, rsn2_a = _check_both("BTC")
            self.assertIsNotNone(l1_a)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT", l1_a)
            self.assertFalse(ok2_a)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT", rsn2_a)

            # (b) Single BTC -$6.99 replay (<= -$4.00) -> POST_RESET_NET_LOSS trips immediately
            hv.closed_positions = [
                _make_closed(trade_id="D1_BTC_7371581", asset="BTC", entry_ts=1796148000.0, exit_ts=1796148100.0, net_pnl_usd=-6.99)
            ]
            hv._live_sleeve_grad_cache = None
            l1_b, ok2_b, rsn2_b = _check_both("ETH")
            self.assertIsNotNone(l1_b)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:POST_RESET_NET_LOSS", l1_b)
            self.assertFalse(ok2_b)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:POST_RESET_NET_LOSS", rsn2_b)

            # (c) Single UTC-day loss -$3.60 (>= $3.50, < $4.00) -> DAILY_NET_LOSS trips immediately
            hv.closed_positions = [
                _make_closed(trade_id="D1_DAY1", asset="ETH", entry_ts=1796148000.0, exit_ts=1796148100.0, net_pnl_usd=-3.60)
            ]
            hv._live_sleeve_grad_cache = None
            l1_c, ok2_c, rsn2_c = _check_both("BTC")
            self.assertIsNotNone(l1_c)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:DAILY_NET_LOSS", l1_c)
            self.assertFalse(ok2_c)
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:DAILY_NET_LOSS", rsn2_c)

    def test_t2_daily_auto_reset_vs_post_watermark_permanent_latch(self) -> None:
        day1_ts = 1796151000.0  # 2026-12-01 18:50 UTC
        day2_ts = day1_ts + 86400.0  # 2026-12-02 18:50 UTC
        rb = self._base_rb(reset_ts=1796146500.0)

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.enforce_standing_r0_mandate = True
            hv._riskless_boxes_cfg = rb

            # Case 1: Single -$3.60 loss on Day 1 -> DAILY_NET_LOSS on Day 1, auto-resets Day 2 for clean BTC,
            # while tripping asset (ETH) remains per-asset blocked!
            hv.closed_positions = [
                _make_closed(trade_id="D1_ETH_360", asset="ETH", entry_ts=1796148000.0, exit_ts=1796148500.0, net_pnl_usd=-3.60)
            ]
            hv._live_sleeve_grad_cache = None
            st_d1 = evaluate_d1_live_probation_status(hv, rb, now_ts=day1_ts)
            self.assertTrue(st_d1["tripped"])
            self.assertEqual(st_d1["trip_kind"], "DAILY_NET_LOSS")

            st_d2 = evaluate_d1_live_probation_status(hv, rb, now_ts=day2_ts)
            self.assertFalse(st_d2["tripped"])
            # Clean BTC passes on Day 2; ETH stays per-asset blocked!
            ok_btc, _, _ = evaluate_d1_and_r0_box_graduation_gate(
                hv, _make_d1_cand(asset="BTC"), box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset="BTC", zero_fee_box=False, zf_c1_merge_ok=False, zf1_cap=0.985, ft_cert_2l=True,
                by_sl_map={}, by_da_map={}, exp_d1=set(), rb_gov_m=rb, rcfg_b1={},
                enforce_paused_rb=True, riskless_only_mode=True, now_ts=day2_ts,
            )
            ok_eth, _, rsn_eth = evaluate_d1_and_r0_box_graduation_gate(
                hv, _make_d1_cand(asset="ETH"), box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset="ETH", zero_fee_box=False, zf_c1_merge_ok=False, zf1_cap=0.985, ft_cert_2l=True,
                by_sl_map={}, by_da_map={}, exp_d1=set(), rb_gov_m=rb, rcfg_b1={},
                enforce_paused_rb=True, riskless_only_mode=True, now_ts=day2_ts,
            )
            self.assertTrue(ok_btc)
            self.assertFalse(ok_eth)
            self.assertEqual(rsn_eth, "D1_NOT_YET_8_OF_8_GRADUATED")

            # Case 2: -$4.50 loss latches permanently across UTC midnight until reset watermark advances!
            hv.closed_positions = [
                _make_closed(trade_id="D1_BTC_450", asset="BTC", entry_ts=1796148000.0, exit_ts=1796148500.0, net_pnl_usd=-4.50)
            ]
            st_latch = evaluate_d1_live_probation_status(hv, rb, now_ts=day2_ts)
            self.assertTrue(st_latch["tripped"])
            self.assertEqual(st_latch["trip_kind"], "POST_RESET_NET_LOSS")

            # Advance reset watermark past entry_ts -> clears cleanly!
            rb_advanced = copy.deepcopy(rb)
            rb_advanced["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"] = 1796149000.0
            hv._riskless_boxes_cfg = rb_advanced
            st_cleared = evaluate_d1_live_probation_status(hv, rb_advanced, now_ts=day2_ts)
            self.assertFalse(st_cleared["tripped"])
            self.assertEqual(st_cleared["post_reset_closed"], 0)

    def test_t3_native_ws_d1_macro_dominance_inline_residuals_and_c1_lp2a_exclusion(self) -> None:
        now_f = 1796151000.0
        rb = self._base_rb()

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv._riskless_boxes_cfg = rb

            # Legacy C1_PAIR_ and LP_2A (even with is_dominance_box=True!) MUST NEVER count!
            hv.closed_positions = [
                _make_closed(
                    trade_id="C1_PAIR_9991",
                    sleeve="D1_SAME_ORACLE_DOMINANCE_BOX",
                    box_type="COMPLETE_SET",
                    entry_ts=1796148000.0,
                    exit_ts=1796148100.0,
                    net_pnl_usd=-9.00,
                ),
                _make_closed(
                    trade_id="LP2A_SCRATCH_1",
                    sleeve="LP_2A_COVER_FLOOR_COMPLETE_SET",
                    box_type="COMPLETE_SET",
                    entry_ts=1796148200.0,
                    exit_ts=1796148300.0,
                    net_pnl_usd=-8.00,
                    extra={"is_dominance_box": True},
                ),
            ]
            st_excl = evaluate_d1_live_probation_status(hv, rb, now_ts=now_f)
            self.assertFalse(st_excl["tripped"])
            self.assertEqual(st_excl["post_reset_closed"], 0)

            # Pool D1_QUIET_BOOK_BOX (box_type=MACRO_DOMINANCE, inline unwind with NO exit_ts)
            # + D1_4H_DOMINANCE_BOX (supervised residual) -> trips POST_RESET_LOSS_COUNT!
            hv.closed_positions.extend(
                [
                    _make_closed(
                        trade_id="D1_LIVE_XAG_INLINE",
                        sleeve="D1_QUIET_BOOK_BOX",
                        box_type="MACRO_DOMINANCE",
                        asset="XAG",
                        entry_ts=1796148400.0,
                        exit_ts=None,
                        settled_at_utc="2026-12-01T18:07:00+00:00",
                        net_pnl_usd=-1.14,
                        close_reason="D1_INLINE_LEGGED_OUT_UNWIND",
                    ),
                    _make_closed(
                        trade_id="D1_4H_ETH_RESID",
                        sleeve="D1_4H_DOMINANCE_BOX",
                        box_type="DOMINANCE",
                        asset="ETH",
                        entry_ts=1796148600.0,
                        exit_ts=1796148900.0,
                        net_pnl_usd=-1.20,
                        close_reason="D1_LEGGED_OUT_RESIDUAL_UNWIND",
                    ),
                ]
            )
            st_pool = evaluate_d1_live_probation_status(hv, rb, now_ts=now_f)
            self.assertTrue(st_pool["tripped"])
            self.assertEqual(st_pool["post_reset_losses"], 2)
            self.assertEqual(st_pool["daily_losses"], 2)

            # Both MACRO_DOMINANCE D1_QUIET_BOOK_BOX and D1_4H_DOMINANCE_BOX candidates are blocked!
            for slv_t, bt_t in (
                ("D1_QUIET_BOOK_BOX", "MACRO_DOMINANCE"),
                ("D1_4H_DOMINANCE_BOX", "DOMINANCE"),
            ):
                cand = _make_d1_cand(sleeve=slv_t, box_type=bt_t, leg_a_side="DOWN")
                ok_g, _, rsn_g = evaluate_d1_and_r0_box_graduation_gate(
                    hv, cand, box_type=bt_t, sleeve_src=slv_t, cand_asset="BTC",
                    zero_fee_box=False, zf_c1_merge_ok=False, zf1_cap=0.985, ft_cert_2l=True,
                    by_sl_map={}, by_da_map={}, exp_d1=set(), rb_gov_m=rb, rcfg_b1={},
                    enforce_paused_rb=True, riskless_only_mode=True, now_ts=now_f,
                )
                self.assertFalse(ok_g)
                self.assertIn("D1_PROBATION_BREAKER_TRIPPED", rsn_g)

            # Native WS D1 scanner returns [] and logs [D1 PROBATION BREAKER] when tripped!
            hv._d1_ws_pair_by_tok = {"tok_a": {"pair_key": "p1", "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX"}}
            snap_mock = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap_mock["riskless_boxes"].update(rb)
            with mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER, "_snapshot", snap_mock, create=True
            ), mock.patch.object(
                type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_mock
            ):
                with self.assertLogs("RisklessProtocolV2Expansion", level="WARNING") as cm:
                    hits = eval_ws_d1_dominance_pairs_impl(hv, "tok_a", now_ts=now_f)
                self.assertEqual(hits, [])
                self.assertTrue(any("[D1 PROBATION BREAKER]" in m for m in cm.output))

    def test_t4_complete_isolation_from_non_d1_sleeves(self) -> None:
        now_f = 1796151000.0
        rb = self._base_rb()
        rb["enable_guarded_r1_canaries_live"] = True
        rb["enable_r1_daily_loss_breaker"] = True

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv._riskless_boxes_cfg = rb
            # Hard-trip D1 probation breaker (-$10.00 across 3 losses)
            hv.closed_positions = [
                _make_closed(trade_id=f"D1_TRIP_{i}", entry_ts=1796148000.0 + i * 60, exit_ts=1796148030.0 + i * 60, net_pnl_usd=-3.34)
                for i in range(3)
            ]
            self.assertIsNotNone(
                evaluate_d1_live_probation_breaker(hv, rb, sleeve="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE", now_ts=now_f)
            )

            non_d1_cases = [
                ("BOND1_UMA_RESOLUTION_CARRY", "SINGLE_LEG_MAKER_LOCK", "BOND1_1"),
                ("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "SINGLE_LEG_MAKER_LOCK", "BOND2_1"),
                ("C1_BINARY_COMPLETE_SET", "COMPLETE_SET", "C1_PAIR_1"),
                ("NR2_CONVERT_NO_SUBSET_ARB", "NEGRISK_CONVERT", "NR2_1"),
                ("B2_BARRIER_NO_LOCK", "SINGLE_LEG_MAKER_LOCK", "B2_1"),
                ("SP2_NBA_ENDGAME_LOCK", "SINGLE_LEG_MAKER_LOCK", "SP2_1"),
                ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "DOMINANCE", "CAL1_1"),
                ("COND1_MACRO_PARTITION_BOX", "MACRO_DOMINANCE", "COND1_1"),
            ]
            for slv, bt, bid in non_d1_cases:
                brk = evaluate_d1_live_probation_breaker(hv, rb, sleeve=slv, box_type=bt, box_id=bid, now_ts=now_f)
                self.assertIsNone(brk, f"Non-D1 sleeve {slv} ({bt}) must NEVER be hit by D1 breaker: {brk}")
                cand = {
                    "box_id": bid,
                    "box_type": bt,
                    "sleeve_source": slv,
                    "opportunity_class": "CLASS_A",
                    "rule_verified": True,
                    "min_state_net_payoff_usd": 0.20,
                    "p_model": 0.9995,
                    "convert_mode": "NR2_PURE_CASH_CONVERT" if bt == "NEGRISK_CONVERT" else "",
                    "no_legs": [{"market_id": "m1"}, {"market_id": "m2"}] if bt == "NEGRISK_CONVERT" else [],
                }
                gate = check_strict_pure_riskless_candidate_gate(
                    hv, cand, rb, is_maker=(bt == "SINGLE_LEG_MAKER_LOCK"), now_ts=now_f
                )
                self.assertIsNone(gate, f"Stage-C gate must not block non-D1 {slv} ({bt}): {gate}")

    def test_t5_control_plane_telemetry_governance_parity_permission_gate_and_warning_log(self) -> None:
        now_f = 1796151000.0
        rb = self._base_rb()

        # 1) Minimal mock harvester without `closed_positions` -> clean snapshot, zero crash
        min_hv = types.SimpleNamespace(
            live_bankroll=210.0,
            total_account_equity=210.0,
            active_positions={},
            pending_entry_intents={},
            current_equity_tier="HYPER_GROWTH",
        )
        cp_min = UnifiedExecutionCoordinator(min_hv)
        snap_min = cp_min.build_oversight_snapshot(rb_cfg=rb, now_ts=now_f)
        self.assertFalse(snap_min["d1_probation_breaker_tripped"])
        self.assertEqual(snap_min["d1_probation_reason"], "")
        self.assertIsInstance(snap_min["d1_probation_status"], dict)
        self.assertEqual(snap_min["d1_probation_status"]["post_reset_losses"], 0)

        # 2) Tripped harvester -> snapshot exposes tripped=True + reason + status, and step1 logs warning
        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv._riskless_boxes_cfg = rb
            hv.closed_positions = [
                _make_closed(trade_id="D1_T5_1", entry_ts=1796148000.0, exit_ts=1796148100.0, net_pnl_usd=-4.50)
            ]
            cp = UnifiedExecutionCoordinator(hv)
            snap_trip = cp.build_oversight_snapshot(rb_cfg=rb, now_ts=now_f)
            self.assertTrue(snap_trip["d1_probation_breaker_tripped"])
            self.assertIn("D1_PROBATION_BREAKER_TRIPPED:POST_RESET_NET_LOSS", snap_trip["d1_probation_reason"])
            self.assertEqual(snap_trip["d1_probation_status"]["trip_kind"], "POST_RESET_NET_LOSS")

            # Verify `_d1_step1_gate_and_preempt` emits `[D1 PROBATION BREAKER]` warning log
            snap_gov = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
            snap_gov["riskless_boxes"].update(rb)
            with mock.patch.object(
                type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_gov
            ):
                with self.assertLogs("LiveHarvester", level="WARNING") as cm:
                    out = hv._d1_step1_gate_and_preempt(_make_d1_cand(box_id="D1_WS_LOG_TEST"))
                self.assertFalse(out["executed"])
                self.assertIn("D1_PROBATION_BREAKER_TRIPPED", out["reason"])
                self.assertTrue(any("[D1 PROBATION BREAKER] BLOCKED D1_WS_LOG_TEST" in m for m in cm.output))

        # 3) Governance key parity & `_deep_merge_validated` bounds
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(disk_cfg["riskless_boxes"].keys()),
            set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()),
        )
        merged_def = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {}})
        self.assertTrue(merged_def["riskless_boxes"]["d1_probation_breaker_enabled"])
        self.assertEqual(merged_def["riskless_boxes"]["d1_probation_max_post_reset_losses"], 2)
        self.assertAlmostEqual(merged_def["riskless_boxes"]["d1_probation_max_post_reset_net_loss_usd"], 4.0)
        self.assertAlmostEqual(merged_def["riskless_boxes"]["d1_probation_max_daily_net_loss_usd"], 3.5)

        for bad_ov in (
            {"d1_probation_max_post_reset_losses": 0},
            {"d1_probation_max_post_reset_losses": 11},
            {"d1_probation_max_post_reset_net_loss_usd": 0.25},
            {"d1_probation_max_post_reset_net_loss_usd": 30.0},
            {"d1_probation_max_daily_net_loss_usd": 0.10},
            {"d1_probation_max_daily_net_loss_usd": 26.0},
        ):
            with self.assertRaises(ValueError):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": bad_ov})

        # 4) PermissionGate zero-trust check
        pg = PermissionGate()
        ok_env, errs_env = pg.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"inspect_config_envelope failed: {errs_env}")
        ok_diff, errs_diff = pg.inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/execution_control_plane.py",
                "tests/test_d1_live_probation_circuit_breaker.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok_diff, f"PermissionGate diff check failed: {errs_diff}")


if __name__ == "__main__":
    unittest.main()
