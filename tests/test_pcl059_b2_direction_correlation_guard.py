"""
PCL-059 Phase 1 Unit Tests: B2_BARRIER_NO_LOCK Direction-Aware Correlation Guards (Strict Risk Tightening).
Pure stdlib unittest, zero live network calls, deterministic, pure LF.
"""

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

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    HotReloadConfigManager,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    emit_single_leg_maker_lock_cand_impl,
    select_b2_subcap_preempt_victims,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    compute_open_b2_direction_exposures,
    evaluate_r1_and_faml_daily_loss_breaker,
    resolve_b2_asset_and_direction,
)


def _phase1_rb_cfg() -> dict:
    return {
        "enable_guarded_r1_canaries_live": True,
        "enable_guarded_r1_fillable_bands": True,
        "enable_r1_daily_loss_breaker": True,
        "isolate_faml_and_r1_daily_loss_breakers": True,
        "r1_min_p_model_fillable": 0.965,
        "r1_max_nav_pct": 0.048,
        "b2_canary_clip_cap_usd": 9.6,
        "sp2_canary_clip_cap_usd": 11.5,
        "r1_max_daily_loss_usd": 10.0,
        "r1_max_daily_gross_loss_usd": 15.0,
        "r1_max_open_risk_usd": 45.0,
        "b2_max_per_asset_direction_usd": 9.6,
        "b2_max_same_direction_crypto_usd": 19.2,
        "r1_max_daily_losses_per_sleeve": 3,
    }


class TestPCL059B2DirectionCorrelationGuard(unittest.TestCase):
    def test_01_resolver_uses_explicit_barrier_direction_and_fallback_parser_never_clob_side(self) -> None:
        # Must NOT confuse CLOB side `direction="NO"` with barrier direction `"UP"`/`"DOWN"`.
        ast1, d1 = resolve_b2_asset_and_direction(
            {"asset": "ETH", "direction": "NO", "barrier_direction": "DOWN"}
        )
        self.assertEqual((ast1, d1), ("ETH", "DOWN"))

        ast2, d2 = resolve_b2_asset_and_direction(
            {"asset": "BTC", "direction": "NO", "leg_a_label": "BTC Barrier NO Maker Lock: Will Bitcoin reach $120,000"}
        )
        self.assertEqual((ast2, d2), ("BTC", "UP"))

        ast3, d3 = resolve_b2_asset_and_direction(
            {"trade_id": "MKR_LOCK1_LIVE_ETH_1796360400_52", "direction": "NO", "question": "Will Ethereum dip to $1,400?"}
        )
        self.assertEqual((ast3, d3), ("ETH", "DOWN"))

        # Unparseable direction must resolve to UNKNOWN (fail-closed)
        ast4, d4 = resolve_b2_asset_and_direction({"asset": "SOL", "direction": "NO", "question": "Solana mystery market"})
        self.assertEqual((ast4, d4), ("SOL", "UNKNOWN"))

    def test_02_wall_a_blocks_nested_same_asset_same_direction_and_allows_opposite_strangle(self) -> None:
        now_ts = 1_800_000_000.0
        cfg = _phase1_rb_cfg()
        hv = types.SimpleNamespace(
            active_positions={
                "ETH_DIP_1400": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "DOWN",
                    "remaining_cost_basis": 8.77,
                }
            },
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        # Nested ETH dip $1,450 (same asset + same DOWN direction) -> BLOCKED by Wall A
        veto_nested = evaluate_r1_and_faml_daily_loss_breaker(
            hv,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.77,
            candidate_box={"asset": "ETH", "barrier_direction": "DOWN", "leg_a_label": "ETH dip $1,450"},
        )
        self.assertIsNotNone(veto_nested)
        self.assertTrue(str(veto_nested).startswith("R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:DOWN:"), veto_nested)

        # Opposite side ETH reach $1,700 (mutually exclusive strangle leg) -> ALLOWED
        ok_strangle = evaluate_r1_and_faml_daily_loss_breaker(
            hv,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.77,
            candidate_box={"asset": "ETH", "barrier_direction": "UP", "leg_a_label": "ETH reach $1,700"},
        )
        self.assertIsNone(ok_strangle)

    def test_03_wall_b_caps_macro_same_direction_crypto_crash_exposure_and_allows_balanced_book(self) -> None:
        now_ts = 1_800_000_000.0
        cfg = _phase1_rb_cfg()
        hv = types.SimpleNamespace(
            active_positions={
                "ETH_DOWN_1": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "DOWN",
                    "remaining_cost_basis": 8.77,
                },
            },
            pending_entry_intents={
                "BTC_DOWN_2": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "BTC",
                    "barrier_direction": "DOWN",
                    "posted_notional_usd": 8.68,
                    "matched_notional_usd": 0.0,
                    "live_maker_anchor_inflight": True,
                },
            },
            closed_positions=[],
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        # 3rd crypto DOWN rung (SOL DOWN) breaches macro $19.20 cap ($17.45 + $8.70 = $26.15 > $19.20) -> BLOCKED by Wall B
        veto_macro = evaluate_r1_and_faml_daily_loss_breaker(
            hv,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.70,
            candidate_box={"asset": "SOL", "barrier_direction": "DOWN", "leg_a_label": "SOL dip $120"},
        )
        self.assertIsNotNone(veto_macro)
        self.assertTrue(str(veto_macro).startswith("R1_B2_MACRO_DIRECTION_CAP:B2_BARRIER_NO_LOCK:DOWN:"), veto_macro)

        # BTC UP is allowed alongside ETH DOWN + BTC DOWN (balanced strangle, total $26.15 <= $33.75)
        ok_up = evaluate_r1_and_faml_daily_loss_breaker(
            hv,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.70,
            candidate_box={"asset": "BTC", "barrier_direction": "UP", "leg_a_label": "BTC reach $105,000"},
        )
        self.assertIsNone(ok_up)

        # Existing resting supervision (`include_open_risk=False`) NEVER self-cancels
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                hv,
                cfg,
                sleeve="B2_BARRIER_NO_LOCK",
                now_ts=now_ts,
                include_open_risk=False,
                candidate_notional_usd=0.0,
                candidate_box={"asset": "SOL", "barrier_direction": "DOWN"},
            )
        )

    def test_04_unknown_direction_fails_closed_for_both_existing_and_incoming_records(self) -> None:
        now_ts = 1_800_000_000.0
        cfg = _phase1_rb_cfg()
        # Existing ETH position with unparseable direction must count against BOTH UP and DOWN
        hv_unk = types.SimpleNamespace(
            active_positions={
                "ETH_LEGACY": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "remaining_cost_basis": 8.77,
                }
            },
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        by_ad, by_md = compute_open_b2_direction_exposures(hv_unk)
        self.assertAlmostEqual(by_ad[("ETH", "UP")], 8.77, places=2)
        self.assertAlmostEqual(by_ad[("ETH", "DOWN")], 8.77, places=2)
        self.assertAlmostEqual(by_md["UP"], 8.77, places=2)
        self.assertAlmostEqual(by_md["DOWN"], 8.77, places=2)

        veto_up = evaluate_r1_and_faml_daily_loss_breaker(
            hv_unk,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.77,
            candidate_box={"asset": "ETH", "barrier_direction": "UP"},
        )
        self.assertTrue(str(veto_up).startswith("R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:UP:"), veto_up)

        # Incoming candidate with UNKNOWN direction against known ETH:DOWN must also fail closed
        hv_known = types.SimpleNamespace(
            active_positions={
                "ETH_DOWN": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "DOWN",
                    "remaining_cost_basis": 8.77,
                }
            },
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        veto_inc_unk = evaluate_r1_and_faml_daily_loss_breaker(
            hv_known,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.77,
            candidate_box={"asset": "ETH", "question": "ETH unparseable text"},
        )
        self.assertTrue(str(veto_inc_unk).startswith("R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:UNKNOWN:"), veto_inc_unk)

    def test_05_prepost_r1_meta_closes_concurrent_async_race_window(self) -> None:
        now_ts = 1_800_000_000.0
        cfg = _phase1_rb_cfg()
        hv = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={"INT_ETH_1": 8.77},
            _prepost_r1_sleeves={"INT_ETH_1": "B2_BARRIER_NO_LOCK"},
            _prepost_r1_meta={"INT_ETH_1": {"asset": "ETH", "barrier_direction": "DOWN"}},
        )
        veto_race = evaluate_r1_and_faml_daily_loss_breaker(
            hv,
            cfg,
            sleeve="B2_BARRIER_NO_LOCK",
            now_ts=now_ts,
            include_open_risk=True,
            candidate_notional_usd=8.77,
            candidate_box={"asset": "ETH", "barrier_direction": "DOWN"},
        )
        self.assertTrue(str(veto_race).startswith("R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:DOWN:"), veto_race)

    def test_06_stale_victim_rotation_targets_only_blocking_direction_bucket_and_spares_filled(self) -> None:
        now_ts = 1_800_000_000.0
        cfg = _phase1_rb_cfg()
        hv = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={
                "I_ETH_UP": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "UP",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_ETH_UP",
                    "market_id": "1001",
                    "notional_usd": 8.77,
                    "matched_notional_usd": 0.0,
                    "ts": now_ts - 400.0,
                    "volume_24h_usd": 120.0,
                    "velocity_bps_hr": 5.0,
                },
                "I_ETH_DOWN_STALE": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "DOWN",
                    "live_maker_anchor_inflight": True,
                    "inflight_key": "K_ETH_DOWN_STALE",
                    "market_id": "1002",
                    "notional_usd": 8.77,
                    "matched_notional_usd": 0.0,
                    "ts": now_ts - 200.0,
                    "volume_24h_usd": 150.0,
                    "velocity_bps_hr": 8.0,
                },
            },
            _maker_anchor_preempt_events={"K_ETH_UP": asyncio.Event(), "K_ETH_DOWN_STALE": asyncio.Event()},
            _claimed_velocity_preempts=set(),
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        challenger = {
            "asset": "ETH",
            "barrier_direction": "DOWN",
            "leg_a_market_id": "1003",
            "volume_24h_usd": 50000.0,
            "ask_depth_near_2c_usd": 500.0,
        }
        victims = select_b2_subcap_preempt_victims(
            hv,
            challenger,
            8.77,
            25.0,
            33.75,
            now_ts,
            blocking_reason="R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:DOWN:exp=17.54/9.60:2026-12-04",
            rb_cfg=cfg,
        )
        # Must select ONLY the stale ETH:DOWN victim, NEVER the ETH:UP quote
        self.assertEqual(victims, ["K_ETH_DOWN_STALE"])

        # Once partially filled (`matched_notional_usd > 0.01`), victim becomes 100% immune
        hv.pending_entry_intents["I_ETH_DOWN_STALE"]["matched_notional_usd"] = 1.50
        victims_pf = select_b2_subcap_preempt_victims(
            hv,
            challenger,
            8.77,
            25.0,
            33.75,
            now_ts,
            blocking_reason="R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:DOWN:exp=17.54/9.60:2026-12-04",
            rb_cfg=cfg,
        )
        self.assertEqual(victims_pf, [])

    def test_07_harvester_end_to_end_maker_blocks_nested_eth_down_and_emits_barrier_direction(self) -> None:
        # 1. Verify maker emitter forwards barrier_direction/barrier_strike from _s2_meta
        written = []
        with tempfile.TemporaryDirectory() as tmpd:
            cf = Path(tmpd) / "cand.jsonl"
            sf = Path(tmpd) / "state.json"
            daemon = types.SimpleNamespace(
                single_scan=True,
                _ws_books={},
                _last_d1_live_emit_ts={},
                _token_tick_sizes={},
                _send_uds_candidate=lambda c: written.append(c),
            )
            now_f = 1_800_000_000.0
            bk_w = {
                "bids": [{"price": "0.970", "size": "25"}],
                "asks": [{"price": "0.980", "size": "25"}],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "barrier_direction": "DOWN",
                    "barrier_strike": 1450.0,
                    "barrier_asset": "ETH",
                    "volume_24h_usd": 25000.0,
                },
            }
            bk_o = {"bids": [{"price": "0.020", "size": "25"}], "asks": [{"price": "0.030", "size": "25"}]}
            ok_em = emit_single_leg_maker_lock_cand_impl(
                daemon,
                sleeve_source="B2_BARRIER_NO_LOCK",
                asset="ETH",
                dedupe_key="B2LIVE_MKR_7552197",
                pair_dedupe_key="B2LIVE_7552197",
                token_id="no_7552197",
                opp_token_id="yes_7552197",
                market_id="7552197",
                condition_id="0xcond",
                side_label="NO",
                display_label="ETH Barrier NO Maker Lock: Will ETH dip to $1,450?",
                bk_win=bk_w,
                bk_opp=bk_o,
                neg_risk=False,
                close_ts=now_f + 7200.0,
                now_ts=now_f,
                min_resting_bid=0.900,
                max_resting_bid=0.985,
                min_maker_edge=0.012,
                max_opp_bid=0.050,
                hold_to_maturity=True,
                p_model=0.995,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=lambda bids: (
                    (float(bids[0]["price"]), float(bids[0]["price"]) * float(bids[0]["size"]))
                    if bids
                    else (0.0, 0.0)
                ),
                cand_file=cf,
                default_cand_path=cf,
                state_file=sf,
                default_state_path=sf,
            )
            self.assertTrue(ok_em)
            emitted = json.loads(cf.read_text(encoding="utf-8").strip().splitlines()[-1])
            self.assertEqual(emitted.get("barrier_direction"), "DOWN")
            self.assertEqual(emitted.get("barrier_strike"), 1450.0)
            self.assertEqual(emitted.get("barrier_asset"), "ETH")

        # 2. Verify Harvester rejects nested ETH:DOWN when ETH:DOWN is already active
        now = time.time()
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv._last_known_collateral = 200.0
            hv.enforce_paused_riskless_sleeves = True
            hv._global_halt_reasons = lambda: []
            hv.executor.is_heartbeat_healthy = lambda: True
            hv.executor.client = types.SimpleNamespace()
            hv.executor.get_collateral_balance = lambda: 200.0
            hv.executor.get_market_book = lambda tid: (
                {"bids": [{"price": "0.974", "size": "25"}], "asks": [{"price": "0.984", "size": "100"}], "minimum_tick_size": "0.001"}
                if str(tid).startswith("no_")
                else {"bids": [{"price": "0.016", "size": "25"}], "asks": [{"price": "0.026", "size": "100"}], "minimum_tick_size": "0.001"}
            )
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)
            posted = []
            hv.executor.post_maker_entry_order = lambda **kw: (posted.append(kw) or {"success": False, "error": "SHOULD_NOT_POST"})
            hv.active_positions = {
                "B2_ETH_DIP_1400": {
                    "sleeve": "B2_BARRIER_NO_LOCK",
                    "asset": "ETH",
                    "barrier_direction": "DOWN",
                    "market_id": "7552198",
                    "remaining_cost_basis": 8.77,
                    "notional_usd": 8.77,
                    "status": "MATCHED_PENDING_SETTLEMENT",
                }
            }
            cand = {
                "box_id": f"MKR_LOCK1_LIVE_ETH_{int(now + 7200)}_52197",
                "dedupe_key": "B2LIVE_MKR_7552197",
                "pair_dedupe_key": "B2LIVE_7552197",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "B2_BARRIER_NO_LOCK",
                "asset": "ETH",
                "barrier_direction": "DOWN",
                "barrier_strike": 1450.0,
                "leg_a_market_id": "7552197",
                "leg_a_condition_id": "0xeth2",
                "leg_a_token_id": "no_7552197",
                "leg_a_opp_token_id": "yes_7552197",
                "leg_a_side": "NO",
                "leg_a_label": "ETH Barrier NO Maker Lock: Will ETH dip to $1,450?",
                "anchor_bid_px": 0.974,
                "min_resting_bid": 0.900,
                "max_resting_bid": 0.985,
                "min_maker_edge": 0.008,
                "max_opp_bid": 0.050,
                "p_model": 0.995,
                "expiry_ts": now + 7200.0,
                "ts_unix": now,
                "best_ask": 0.984,
                "ask_depth_usd": 2000.0,
                "ask_depth_near_2c_usd": 2000.0,
                "volume_24h_usd": 25000.0,
                "total_volume_usd": 40000.0,
                "queue_front": True,
                "queue_ahead_usd": 0.0,
            }
            a124_maps = (
                {"B2_BARRIER_NO_LOCK": {"closed": 10, "wins": 10, "losses": 0, "total_pnl_usd": 2.0}},
                {},
                None,
            )
            with mock.patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=a124_maps,
            ), mock.patch.object(
                GLOBAL_GOVERNANCE_MANAGER,
                "_snapshot",
                {"riskless_boxes": _phase1_rb_cfg(), "directional": {"riskless_only_mode": True}},
            ):
                res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand))
            self.assertFalse(res["executed"])
            self.assertTrue(str(res["reason"]).startswith("R1_B2_ASSET_DIRECTION_CAP:B2_BARRIER_NO_LOCK:ETH:DOWN:"), res)
            self.assertEqual(len(posted), 0)

    def test_08_live_config_strict_phase1_risk_tightening_and_permission_gate(self) -> None:
        cfg_path = REPO_ROOT / "config/polymarket_strategy_and_risk.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg)
        mgr = HotReloadConfigManager(config_path=cfg_path, poll_interval_sec=0.0)
        rb = mgr.snapshot["riskless_boxes"]
        # Verify HotReloadConfigManager & _deep_merge_validated preserve BOTH correlation wall keys (Phase 2 / PCL-062)
        self.assertAlmostEqual(float(merged["riskless_boxes"]["b2_max_per_asset_direction_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(merged["riskless_boxes"]["b2_max_same_direction_crypto_usd"]), 24.0, places=2)
        # Phase 2 (`PCL-062`) scales clips/walls proportionally ($12 / $24 / $60) while keeping daily loss caps untouched
        self.assertAlmostEqual(float(rb["r1_max_nav_pct"]), 0.058, places=6)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(rb["r1_max_open_risk_usd"]), 60.0, places=2)
        self.assertAlmostEqual(float(rb["r1_max_daily_loss_usd"]), 10.0, places=2)
        self.assertAlmostEqual(float(rb["r1_max_daily_gross_loss_usd"]), 15.0, places=2)
        self.assertAlmostEqual(float(rb["b2_max_per_asset_direction_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(rb["b2_max_same_direction_crypto_usd"]), 24.0, places=2)
        ok, viol = PermissionGate().inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "tests/test_pcl059_b2_direction_correlation_guard.py",
            ],
            "+b2_max_per_asset_direction_usd: 9.6\n+b2_max_same_direction_crypto_usd: 19.2\n",
            baseline_cfg=cfg,
            candidate_cfg=cfg,
        )
        self.assertTrue(ok, f"PermissionGate rejected Phase 1: {viol}")


if __name__ == "__main__":
    unittest.main()
