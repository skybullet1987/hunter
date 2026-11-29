"""Pure-stdlib unittest suite for Phase 5 Max-Profit Leveraged Soak & Real-Time WS Cascade Engine."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.specs import AssetSpec, ExchangeSpecsRegistry
from src.hyperliquid_rv.exchange.ws_feed import (
    ParsedWsEnvelope,
    WsAssetCtxEvent,
    WsL2BookEvent,
    WsL2Level,
    WsTradeEvent,
)
from src.hyperliquid_rv.runtime.phase3_forward_soak import (
    ForwardSoakConfig,
    Phase3ForwardSoakController,
)
from src.hyperliquid_rv.runtime.unified_account import compute_slot_pair_notional_usd
from src.hyperliquid_rv.runtime.ws_cascade_engine import (
    CoinBaseline,
    IntraBarCascadeDetector,
    Phase5WsCascadeController,
    WsCascadeConfig,
    build_ws_subscriptions,
)


REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_l2(coin: str, mid: float, ts_ms: int, spread_bps: float = 4.0) -> WsL2BookEvent:
    half = mid * (spread_bps / 20_000.0)
    bb = mid - half
    ba = mid + half
    return WsL2BookEvent(
        coin=coin,
        bids=(WsL2Level(px=bb, sz=100.0, n=3),),
        asks=(WsL2Level(px=ba, sz=100.0, n=3),),
        best_bid=bb,
        best_ask=ba,
        bid_depth_usd=bb * 100.0,
        ask_depth_usd=ba * 100.0,
        event_ts_ms=ts_ms,
        receipt_ts_ms=ts_ms,
        receipt_mono_ns=ts_ms * 1_000_000,
    )


def _make_ctx(coin: str, mid: float, fr: float, ts_ms: int) -> WsAssetCtxEvent:
    return WsAssetCtxEvent(
        coin=coin,
        funding_rate=fr,
        open_interest=1_000_000.0,
        oracle_px=mid,
        mark_px=mid,
        mid_px=mid,
        premium=0.0,
        day_ntl_vlm=20_000_000.0,
        event_ts_ms=ts_ms,
        receipt_ts_ms=ts_ms,
        receipt_mono_ns=ts_ms * 1_000_000,
    )


def _make_trade(coin: str, px: float, usd: float, side: str, ts_ms: int, tid: int) -> WsTradeEvent:
    return WsTradeEvent(
        coin=coin,
        side=side,
        px=px,
        sz=usd / max(1e-9, px),
        tid=tid,
        event_ts_ms=ts_ms,
        receipt_ts_ms=ts_ms,
        receipt_mono_ns=ts_ms * 1_000_000,
    )


class TestPhase5WsCascadeEngine(unittest.TestCase):
    def _build_baselines(self) -> dict[str, CoinBaseline]:
        return {
            c: CoinBaseline(
                coin=c,
                hourly_return_vol=0.010,  # 1.0%/hr -> 0.5% per 15m -> 2.5 sigma = 1.25%
                baseline_window_vol_usd=100_000.0,
                avg_14d_daily_vol_usd=20_000_000.0,
                max_leverage=10,
                seed_mid_px=100.0,
                seed_funding_rate=0.00001,
            )
            for c in ("BTC", "ETH", "SOL", "DOGE", "AVAX")
        }

    def test_detector_requires_wick_exhaustion_and_volume_burst(self) -> None:
        cfg = WsCascadeConfig(window_minutes=15, z_enter=2.5, vol_burst_mult=2.0, wick_bounce_bps=5.0)
        det = IntraBarCascadeDetector(cfg, self._build_baselines())
        t0 = 1_795_000_000_000

        # Seed 15m history flat at 100.0
        for c in det.baselines:
            det.seed_price_point(c, t0 - 15 * 60_000, 100.0)
            det.seed_price_point(c, t0 - 5 * 60_000, 100.0)

        # SOL crashes -2.5% (trough 97.50) and DOGE pumps +2.5% (peak 102.50), with 2.5x trade volume burst
        # BEFORE wick bounce -> must NOT fire (falling knife protection!)
        evs_knife = [
            _make_l2("BTC", 100.0, t0 - 10_000),
            _make_l2("ETH", 100.0, t0 - 10_000),
            _make_l2("AVAX", 100.0, t0 - 10_000),
            _make_l2("SOL", 97.50, t0 - 10_000),
            _make_l2("DOGE", 102.50, t0 - 10_000),
            _make_trade("SOL", 97.50, 260_000.0, "A", t0 - 12_000, 1),
            _make_trade("DOGE", 102.50, 260_000.0, "B", t0 - 12_000, 2),
        ]
        det.ingest_envelope(ParsedWsEnvelope("batch", tuple(evs_knife), t0 - 10_000, (t0 - 10_000) * 1_000_000))
        sigs_before_bounce = det.evaluate_tick(t0 - 9_000, used_coins=set(), slots_available=2)
        self.assertEqual(sigs_before_bounce, [], "Must NOT catch active falling knife before wick bounce")

        # Now SOL bounces +15 bps off 97.50 -> 97.65 and DOGE pulls back -15 bps off 102.50 -> 102.35
        evs_bounce = [
            _make_l2("BTC", 100.0, t0),
            _make_l2("ETH", 100.0, t0),
            _make_l2("AVAX", 100.0, t0),
            _make_l2("SOL", 97.65, t0),
            _make_l2("DOGE", 102.35, t0),
            _make_ctx("SOL", 97.65, -0.00001, t0),
            _make_ctx("DOGE", 102.35, 0.00002, t0),
        ]
        det.ingest_envelope(ParsedWsEnvelope("batch", tuple(evs_bounce), t0, t0 * 1_000_000))
        sigs = det.evaluate_tick(t0, used_coins=set(), slots_available=2)
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0].long_coin, "SOL")
        self.assertEqual(sigs[0].short_coin, "DOGE")
        self.assertLessEqual(sigs[0].long_z, -2.5)
        self.assertGreaterEqual(sigs[0].short_z, 2.5)
        self.assertGreaterEqual(sigs[0].long_bounce_bps, 5.0)
        self.assertGreaterEqual(sigs[0].short_pullback_bps, 5.0)

        # Cooldown prevents immediate re-trigger on the exact same coins
        sigs_cd = det.evaluate_tick(t0 + 15_000, used_coins=set(), slots_available=2)
        self.assertEqual(sigs_cd, [])

    def test_detector_funding_bleed_veto(self) -> None:
        cfg = WsCascadeConfig(window_minutes=15, z_enter=2.5, vol_burst_mult=2.0, wick_bounce_bps=5.0, max_funding_bleed_bps_hr=0.50)
        det = IntraBarCascadeDetector(cfg, self._build_baselines())
        t0 = 1_795_000_000_000
        for c in det.baselines:
            det.seed_price_point(c, t0 - 15 * 60_000, 100.0)
        det.ingest_envelope(
            ParsedWsEnvelope(
                "batch",
                (
                    _make_l2("BTC", 100.0, t0 - 10_000),
                    _make_l2("ETH", 100.0, t0 - 10_000),
                    _make_l2("AVAX", 100.0, t0 - 10_000),
                    _make_l2("SOL", 97.50, t0 - 10_000),
                    _make_l2("DOGE", 102.50, t0 - 10_000),
                    _make_trade("SOL", 97.50, 260_000.0, "A", t0 - 12_000, 1),
                    _make_trade("DOGE", 102.50, 260_000.0, "B", t0 - 12_000, 2),
                ),
                t0 - 10_000,
                (t0 - 10_000) * 1_000_000,
            )
        )
        # Adverse funding: long SOL pays +1.2 bps/hr (> 0.50 cap) -> must veto!
        det.ingest_envelope(
            ParsedWsEnvelope(
                "batch",
                (
                    _make_l2("BTC", 100.0, t0),
                    _make_l2("ETH", 100.0, t0),
                    _make_l2("AVAX", 100.0, t0),
                    _make_l2("SOL", 97.65, t0),
                    _make_l2("DOGE", 102.35, t0),
                    _make_ctx("SOL", 97.65, 0.00012, t0),
                    _make_ctx("DOGE", 102.35, 0.00001, t0),
                ),
                t0,
                t0 * 1_000_000,
            )
        )
        self.assertEqual(det.evaluate_tick(t0, used_coins=set(), slots_available=2), [])

    def test_ws_controller_shadow_open_record_and_expire_close(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = WsCascadeConfig(
                window_minutes=15,
                hold_minutes=60,
                z_enter=2.5,
                vol_burst_mult=2.0,
                wick_bounce_bps=5.0,
                target_leverage=3.0,
                max_slots=2,
                state_dir=str(td / "state"),
                sqlite_path=str(td / "ws.sqlite"),
                scorecard_json=str(td / "scorecard.json"),
                status_markdown=str(td / "status.md"),
            )
            ctrl = Phase5WsCascadeController(cfg, execute_testnet=False, repo_root=REPO_ROOT)
            det = IntraBarCascadeDetector(cfg, self._build_baselines())
            t0 = 1_795_000_080_000
            for c in det.baselines:
                det.seed_price_point(c, t0 - 15 * 60_000, 100.0)
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b1",
                    (
                        _make_l2("BTC", 100.0, t0 - 65_000),
                        _make_l2("ETH", 100.0, t0 - 65_000),
                        _make_l2("AVAX", 100.0, t0 - 65_000),
                        _make_l2("SOL", 97.50, t0 - 65_000),
                        _make_l2("DOGE", 102.50, t0 - 65_000),
                        _make_trade("SOL", 97.50, 260_000.0, "A", t0 - 70_000, 11),
                        _make_trade("DOGE", 102.50, 260_000.0, "B", t0 - 70_000, 12),
                    ),
                    t0 - 65_000,
                    (t0 - 65_000) * 1_000_000,
                )
            )
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b2",
                    (
                        _make_l2("BTC", 100.0, t0),
                        _make_l2("ETH", 100.0, t0),
                        _make_l2("AVAX", 100.0, t0),
                        _make_l2("SOL", 97.65, t0),
                        _make_l2("DOGE", 102.35, t0),
                        _make_ctx("SOL", 97.65, 0.0, t0),
                        _make_ctx("DOGE", 102.35, 0.0, t0),
                    ),
                    t0,
                    t0 * 1_000_000,
                )
            )
            # Test SQLite recorder persistence
            l2_r, ctx_r, tr_r = det.pop_recorder_batches(t0)
            written = ctrl.recorder.record_snapshot_batch(t0, l2_r, ctx_r, tr_r)
            self.assertGreater(written, 0)
            conn = sqlite3.connect(td / "ws.sqlite")
            n_l2 = conn.execute("SELECT COUNT(*) FROM ws_l2_ticks").fetchone()[0]
            n_tr = conn.execute("SELECT COUNT(*) FROM ws_trade_1m_bars").fetchone()[0]
            conn.close()
            self.assertEqual(n_l2, 5)
            self.assertEqual(n_tr, 2)

            # Open shadow slot
            sc1 = ctrl.process_eval_tick(det, t0, unified_equity_usd=600.0)
            self.assertEqual(sc1["opened_now"], 1)
            self.assertEqual(len(ctrl.state["open_slots"]), 1)
            # 3.0x lev * 0.90 reserve / 2 slots = 1.35x * $600 = $810.00
            self.assertAlmostEqual(ctrl.state["open_slots"][0]["slot_notional_usd"], 810.0, places=2)

            # Reversion after 60m: SOL rebounds 97.65 -> 99.50, DOGE drops 102.35 -> 100.50
            t1 = t0 + 60 * 60_000
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b3",
                    (_make_l2("SOL", 99.50, t1), _make_l2("DOGE", 100.50, t1)),
                    t1,
                    t1 * 1_000_000,
                )
            )
            sc2 = ctrl.process_eval_tick(det, t1, unified_equity_usd=600.0)
            self.assertEqual(sc2["closed_now"], 1)
            self.assertEqual(len(ctrl.state["open_slots"]), 0)
            self.assertGreater(float(ctrl.state["realized_shadow_pnl_usd"]), 10.0)
            self.assertTrue(ctrl.journal.verify_chain())
            self.assertTrue((td / "status.md").is_file())

    def test_ws_subscriptions_and_leveraged_sizing_and_carry_sanity_guard(self) -> None:
        subs = build_ws_subscriptions(["BTC", "ETH", "SOL"])
        self.assertEqual(len(subs), 1 + 3 * 3)  # allMids + 3*(trades+l2Book+activeAssetCtx)

        # Verify max_leverage_cap=6.0 yields $1,080/slot on $600 equity (180%/slot = 5.4x max gross)
        ntl, ok, reason = compute_slot_pair_notional_usd(
            600.0, target_leverage=6.0, n_slots=3, reserve_cash_frac=0.10, max_leverage_cap=6.0
        )
        self.assertTrue(ok, reason)
        self.assertAlmostEqual(ntl, 1080.0, places=2)

        # Verify idle-cash carry overlay opens on blue-chip negative funding and filters extreme low-lev coins
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = ForwardSoakConfig(
                target_leverage=6.0,
                max_leverage_cap=6.0,
                enable_idle_carry_overlay=True,
                carry_slot_equity_frac=0.50,
                carry_min_max_leverage=5,
                carry_max_abs_funding_bps_hr=15.0,
                state_dir=str(td / "state"),
                scorecard_json=str(td / "sc.json"),
                status_markdown=str(td / "st.md"),
            )
            ctrl = Phase3ForwardSoakController(cfg, execute_testnet=False, repo_root=REPO_ROOT)

            specs = ExchangeSpecsRegistry.from_info_payloads(
                perp_meta={
                    "universe": [
                        {"name": "BTC", "szDecimals": 5, "maxLeverage": 40},
                        {"name": "ETH", "szDecimals": 4, "maxLeverage": 25},
                        {"name": "ADA", "szDecimals": 0, "maxLeverage": 10},
                        {"name": "ACE", "szDecimals": 2, "maxLeverage": 3},
                    ]
                }
            )
            t_base = 1_795_000_000_000
            aligned: dict[str, list[PitBar]] = {}
            for c, fr in (("BTC", 0.00001), ("ETH", 0.00001), ("ADA", -0.00005), ("ACE", -0.0050)):
                aligned[c] = [
                    PitBar(
                        ts_ms=t_base + i * 3_600_000,
                        coin=c,
                        open=100.0 + 0.1 * math.sin(i * 0.2),
                        high=100.5,
                        low=99.5,
                        close=100.0 + 0.1 * math.sin(i * 0.2),
                        volume=5_000.0,
                        mark_px=100.0,
                        oracle_px=100.0,
                        funding_rate=fr,
                        open_interest=100_000.0,
                        best_bid=99.99,
                        best_ask=100.01,
                        bid_depth_usd=50_000.0,
                        ask_depth_usd=50_000.0,
                        event_ts_ms=t_base + (i + 1) * 3_600_000,
                        receipt_ts_ms=t_base + (i + 1) * 3_600_000,
                    )
                    for i in range(130)
                ]
            live_fr = {"BTC": 0.00001, "ETH": 0.00001, "ADA": -0.00005, "ACE": -0.0050}

            from src.hyperliquid_rv.research.sleeves import SleeveSignal

            # Fake carry signal with blue-chip ADA vs BTC/ETH -> MUST open carry_overlay slot ($300 notional)
            blue_sig = SleeveSignal(
                ts_ms=aligned["BTC"][-1].ts_ms,
                sleeve_id="p3_beta_neutral_funding_carry",
                pair_id="ADA-BTC-ETH",
                legs=("ADA", "BTC", "ETH"),
                target_weights=(1.0, -0.5, -0.5),
                zscore=2.5,
                expected_edge_bps=25.0,
                expected_hold_hours=48.0,
                confidence=0.8,
                regime_label="P3_BETA_NEUTRAL_CARRY",
            )
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(aligned, specs, aligned["BTC"][-1].ts_ms + 3_600_000, live_fr),
                ),
                patch(
                    "src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals",
                    side_effect=lambda sid, *a, **kw: [blue_sig] if sid == "p3_beta_neutral_funding_carry" else [],
                ),
            ):
                sc = ctrl.run_cycle()
                self.assertEqual(sc["opened_this_cycle"], 1)
                self.assertEqual(ctrl.state["open_slots"][0]["slot_type"], "carry_overlay")
                self.assertAlmostEqual(ctrl.state["open_slots"][0]["slot_notional_usd"], 300.0, places=2)

            # Now test extreme 3x ACE coin (-50 bps/hr) -> MUST be blocked by carry sanity guard!
            ctrl.state["open_slots"] = []
            bad_sig = SleeveSignal(
                ts_ms=aligned["BTC"][-1].ts_ms,
                sleeve_id="p3_beta_neutral_funding_carry",
                pair_id="ACE-BTC-ETH",
                legs=("ACE", "BTC", "ETH"),
                target_weights=(1.0, -0.5, -0.5),
                zscore=25.0,
                expected_edge_bps=250.0,
                expected_hold_hours=48.0,
                confidence=1.0,
                regime_label="P3_BETA_NEUTRAL_CARRY",
            )
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(aligned, specs, aligned["BTC"][-1].ts_ms + 3_600_000, live_fr),
                ),
                patch(
                    "src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals",
                    side_effect=lambda sid, *a, **kw: [bad_sig] if sid == "p3_beta_neutral_funding_carry" else [],
                ),
            ):
                sc_bad = ctrl.run_cycle()
                self.assertEqual(sc_bad["opened_this_cycle"], 0, "3x / -50bps/hr extreme coin MUST be rejected")

    def test_carry_live_funding_gate_and_anti_flicker_hysteresis(self) -> None:
        """Regression test: reject stale positive-funding long legs & never churn on rolling pair_id flicker."""
        from src.hyperliquid_rv.research.sleeves import SleeveSignal

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = ForwardSoakConfig(
                target_leverage=6.0,
                max_leverage_cap=6.0,
                enable_idle_carry_overlay=True,
                carry_slot_equity_frac=0.50,
                carry_min_entry_live_bps_hr=0.25,
                carry_exit_live_bps_hr=0.05,
                carry_min_hold_hours=24,
                state_dir=str(td / "state"),
                scorecard_json=str(td / "sc.json"),
                status_markdown=str(td / "st.md"),
            )
            ctrl = Phase3ForwardSoakController(cfg, execute_testnet=False, repo_root=REPO_ROOT)
            specs = ExchangeSpecsRegistry.from_info_payloads(
                perp_meta={
                    "universe": [
                        {"name": "BTC", "szDecimals": 5, "maxLeverage": 40},
                        {"name": "ETH", "szDecimals": 4, "maxLeverage": 25},
                        {"name": "ADA", "szDecimals": 0, "maxLeverage": 10},
                        {"name": "GRAM", "szDecimals": 0, "maxLeverage": 10},
                    ]
                }
            )
            t_base = 1_795_000_000_000

            def _make_panel(n_bars: int) -> dict[str, list[PitBar]]:
                out: dict[str, list[PitBar]] = {}
                for c in ("BTC", "ETH", "ADA", "GRAM"):
                    out[c] = [
                        PitBar(
                            ts_ms=t_base + i * 3_600_000,
                            coin=c,
                            open=100.0,
                            high=100.5,
                            low=99.5,
                            close=100.0,
                            volume=5_000.0,
                            mark_px=100.0,
                            oracle_px=100.0,
                            funding_rate=-0.00005 if c == "ADA" else 0.00001,
                            open_interest=100_000.0,
                            best_bid=99.99,
                            best_ask=100.01,
                            bid_depth_usd=50_000.0,
                            ask_depth_usd=50_000.0,
                            event_ts_ms=t_base + (i + 1) * 3_600_000,
                            receipt_ts_ms=t_base + (i + 1) * 3_600_000,
                        )
                        for i in range(n_bars)
                    ]
                return out

            p1 = _make_panel(170)
            # 1) Stale GRAM long whose live funding already flipped positive (+0.00001) -> MUST NOT open
            stale_sig = SleeveSignal(
                ts_ms=p1["BTC"][-1].ts_ms,
                sleeve_id="p3_beta_neutral_funding_carry",
                pair_id="BTC-ETH-GRAM",
                legs=("GRAM", "BTC", "ETH"),
                target_weights=(1.0, -0.5, -0.5),
                zscore=2.0,
                expected_edge_bps=20.0,
                expected_hold_hours=48.0,
                confidence=0.8,
                regime_label="P3_BETA_NEUTRAL_CARRY",
            )
            live_fr_stale = {"BTC": 0.00001, "ETH": 0.00001, "ADA": -0.00005, "GRAM": +0.00001}
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(p1, specs, p1["BTC"][-1].ts_ms + 3_600_000, live_fr_stale),
                ),
                patch(
                    "src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals",
                    side_effect=lambda sid, *a, **kw: [stale_sig] if sid == "p3_beta_neutral_funding_carry" else [],
                ),
            ):
                sc0 = ctrl.run_cycle()
                self.assertEqual(sc0["opened_this_cycle"], 0, "Stale positive-funding long MUST be rejected")

            # 2) Valid ADA negative live funding -> opens cleanly
            ada_sig = SleeveSignal(
                ts_ms=p1["BTC"][-1].ts_ms,
                sleeve_id="p3_beta_neutral_funding_carry",
                pair_id="ADA-BTC-ETH",
                legs=("ADA", "BTC", "ETH"),
                target_weights=(1.0, -0.5, -0.5),
                zscore=3.0,
                expected_edge_bps=30.0,
                expected_hold_hours=48.0,
                confidence=0.9,
                regime_label="P3_BETA_NEUTRAL_CARRY",
            )
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(p1, specs, p1["BTC"][-1].ts_ms + 3_600_000, live_fr_stale),
                ),
                patch(
                    "src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals",
                    side_effect=lambda sid, *a, **kw: [ada_sig] if sid == "p3_beta_neutral_funding_carry" else [],
                ),
            ):
                sc1 = ctrl.run_cycle()
                self.assertEqual(sc1["opened_this_cycle"], 1)

            # 3) Next hour: rolling-window flickers active_carry_target to None / different pair_id while
            #    ADA live funding is STILL -0.40 bps/hr -> MUST STAY OPEN (zero 1h churn!)
            p2 = _make_panel(171)
            live_fr_still_good = {"BTC": 0.00001, "ETH": 0.00001, "ADA": -0.00004, "GRAM": 0.00001}
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(p2, specs, p2["BTC"][-1].ts_ms + 3_600_000, live_fr_still_good),
                ),
                patch(
                    "src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals",
                    return_value=[],
                ),
            ):
                sc2 = ctrl.run_cycle()
                self.assertEqual(sc2["closed_this_cycle"], 0, "Must NOT churn on rolling flicker while live carry > 0.05 bps/hr")
                self.assertEqual(len(ctrl.state["open_slots"]), 1)

            # 4) Live carry drops below +0.05 bps/hr for 1 bar -> still holds (1-bar blip immunity);
            #    2nd consecutive low-carry bar -> closes cleanly!
            live_fr_dead = {"BTC": 0.00000, "ETH": 0.00000, "ADA": 0.00001, "GRAM": 0.00001}
            p3 = _make_panel(172)
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(p3, specs, p3["BTC"][-1].ts_ms + 3_600_000, live_fr_dead),
                ),
                patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[]),
            ):
                sc3 = ctrl.run_cycle()
                self.assertEqual(sc3["closed_this_cycle"], 0, "Single 1h funding blip must not close")
            p4 = _make_panel(173)
            with (
                patch(
                    "src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel",
                    return_value=(p4, specs, p4["BTC"][-1].ts_ms + 3_600_000, live_fr_dead),
                ),
                patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[]),
            ):
                sc4 = ctrl.run_cycle()
                self.assertEqual(sc4["closed_this_cycle"], 1, "2 consecutive low-carry bars must close cleanly")
                self.assertEqual(len(ctrl.state["open_slots"]), 0)

    def test_pure_stdlib_ast_for_phase5_modules(self) -> None:
        banned = {"numpy", "pandas", "scipy", "sklearn", "torch", "requests", "websockets", "eth_account"}
        for rel in (
            "src/hyperliquid_rv/runtime/ws_cascade_engine.py",
            "src/hyperliquid_rv/runtime/phase3_forward_soak.py",
            "scripts/hyperliquid_rv/mainnet_shadow_dashboard.py",
        ):
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], banned, f"Banned import in {rel}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned, f"Banned import in {rel}: {node.module}")

    def test_tape_verified_alo_zero_lookahead_fills_anti_legging_and_compounding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = WsCascadeConfig(
                window_minutes=15,
                hold_minutes=60,
                z_enter=2.5,
                vol_burst_mult=2.0,
                wick_bounce_bps=5.0,
                alo_entry_wait_sec=15.0,
                target_leverage=3.0,
                max_slots=2,
                shadow_equity_usd=600.0,
                tape_verify_alo_shadow=True,
                state_dir=str(td / "state"),
                sqlite_path=str(td / "ws.sqlite"),
                scorecard_json=str(td / "scorecard.json"),
                status_markdown=str(td / "status.md"),
            )
            ctrl = Phase5WsCascadeController(cfg, execute_testnet=False, repo_root=REPO_ROOT)
            det = IntraBarCascadeDetector(cfg, self._build_baselines())
            t0 = 1_795_000_000_000
            for c in det.baselines:
                det.seed_price_point(c, t0 - 15 * 60_000, 100.0)
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b1",
                    (
                        _make_l2("BTC", 100.0, t0 - 10_000),
                        _make_l2("ETH", 100.0, t0 - 10_000),
                        _make_l2("AVAX", 100.0, t0 - 10_000),
                        _make_l2("SOL", 97.50, t0 - 10_000),
                        _make_l2("DOGE", 102.50, t0 - 10_000),
                        _make_trade("SOL", 97.50, 260_000.0, "A", t0 - 12_000, 11),
                        _make_trade("DOGE", 102.50, 260_000.0, "B", t0 - 12_000, 12),
                    ),
                    t0 - 10_000,
                    (t0 - 10_000) * 1_000_000,
                )
            )
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b2",
                    (
                        _make_l2("BTC", 100.0, t0),
                        _make_l2("ETH", 100.0, t0),
                        _make_l2("AVAX", 100.0, t0),
                        _make_l2("SOL", 97.65, t0),
                        _make_l2("DOGE", 102.35, t0),
                        _make_ctx("SOL", 97.65, -0.0001, t0),
                        _make_ctx("DOGE", 102.35, +0.0001, t0),
                    ),
                    t0,
                    t0 * 1_000_000,
                )
            )
            # 1) Signal queues pending Alo order (NOT magically filled yet!)
            sc0 = ctrl.process_eval_tick(det, t0)
            self.assertEqual(sc0["opened_now"], 0)
            self.assertEqual(sc0["pending_alo_now"], 1)

            # 2) Zero-lookahead guard: a trade at ts <= t0 MUST NOT fill the pending Alo order!
            ctrl.observe_trade_event(_make_trade("SOL", 97.00, 1000.0, "A", t0, 99))
            self.assertFalse(ctrl.state["pending_shadow_alo"][0]["long_filled"])

            # 3) Post-creation real tape print hits ONLY SOL bid (not DOGE ask) -> deadline expires ->
            #    must open as tape_alo_ioc_hedge (1 Alo leg + 1 anti-legging Ioc leg)!
            ctrl.observe_trade_event(_make_trade("SOL", 97.60, 1000.0, "A", t0 + 3_000, 100))
            opened = ctrl.resolve_pending_shadow_alo(det, t0 + 16_000)
            self.assertEqual(len(opened), 1)
            self.assertEqual(opened[0]["fill_mode"], "tape_alo_ioc_hedge")
            self.assertEqual(ctrl.state["shadow_alo_legs_filled"], 1)
            self.assertEqual(ctrl.state["shadow_ioc_hedge_legs"], 1)
            self.assertTrue(opened[0]["shadow_entry_maker"]["SOL"])
            self.assertFalse(opened[0]["shadow_entry_maker"]["DOGE"])

            # 4) Advance 65m (crosses an hour boundary for funding accrual + expires hold) -> closes profitably
            t1 = t0 + 65 * 60_000
            det.ingest_envelope(
                ParsedWsEnvelope(
                    "b3",
                    (
                        _make_l2("SOL", 99.60, t1),
                        _make_l2("DOGE", 100.40, t1),
                        _make_ctx("SOL", 99.60, -0.0001, t1),
                        _make_ctx("DOGE", 100.40, +0.0001, t1),
                    ),
                    t1,
                    t1 * 1_000_000,
                )
            )
            sc_close = ctrl.process_eval_tick(det, t1)
            self.assertEqual(sc_close["closed_now"], 1)
            self.assertGreater(float(ctrl.state["realized_shadow_funding_usd"]), 0.0)
            self.assertGreater(float(ctrl.state["shadow_virtual_equity_usd"]), 600.0)
            for tier in ("100", "250", "600"):
                self.assertGreater(float(ctrl.state["compounding_tracks"][tier]["equity"]), float(tier))

            # 5) Test Case C: Neither leg hit before deadline -> clean no-chase skip (0 open slots)
            ctrl.state["pending_shadow_alo"].append({
                "slot_id": "ws5-skip-test",
                "pair_id": "AVAX-BTC",
                "long_coin": "AVAX",
                "short_coin": "BTC",
                "long_limit_px": 99.0,
                "short_limit_px": 101.0,
                "created_ts_ms": t1,
                "deadline_ts_ms": t1 + 15_000,
                "slot_notional_usd": 810.0,
                "sizing_equity_usd": 600.0,
                "long_z": -2.6,
                "short_z": 2.6,
                "long_vol_mult": 2.1,
                "short_vol_mult": 2.1,
                "expected_hold_minutes": 60,
                "long_filled": False,
                "short_filled": False,
                "long_fill_px": 0.0,
                "short_fill_px": 0.0,
                "long_is_maker": True,
                "short_is_maker": True,
            })
            res_skip = ctrl.resolve_pending_shadow_alo(det, t1 + 20_000)
            self.assertEqual(res_skip, [])
            self.assertEqual(ctrl.state["shadow_missed_alo_pairs"], 1)

    def test_partial_alo_fill_orphan_guard_unwinds_clearinghouse_delta(self) -> None:
        """Regression test for the 0.03 XMR partial Alo fill orphan caught on live Testnet."""
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = WsCascadeConfig(
                state_dir=str(td / "state"),
                sqlite_path=str(td / "ws.sqlite"),
                scorecard_json=str(td / "sc.json"),
                status_markdown=str(td / "st.md"),
            )
            ctrl = Phase5WsCascadeController(cfg, account_address="0x9703B71686219D34869e8FB89a93263f9e0d50A5", execute_testnet=False, repo_root=REPO_ROOT)
            submitted: list[dict[str, object]] = []

            def _fake_submit(executor, **kwargs):
                submitted.append(kwargs)
                return {"ok": True, "state": "filled", "filled_sz": kwargs["sz"], "avg_px": kwargs["px"], "oid": 1, "is_maker": False}

            with (
                patch.object(ctrl, "_snapshot_testnet_positions", return_value={"XMR": 0.03}),
                patch.object(ctrl, "_submit_leg", side_effect=_fake_submit),
                patch.object(ctrl.testnet_info, "l2_book", return_value={"levels": [[{"px": "500.0"}], [{"px": "501.0"}]]}),
            ):
                unw = ctrl._unwind_partial_orphans(
                    object(),  # type: ignore[arg-type]
                    slot_id="ws5-test",
                    coins=("XMR", "LIT"),
                    pre_pos={},
                    bbo_map={"XMR": {"best_bid": 500.0, "best_ask": 501.0}},
                )
            self.assertEqual(unw, 1)
            self.assertEqual(ctrl.state["partial_orphan_unwinds"], 1)
            self.assertEqual(len(submitted), 1)
            self.assertEqual(submitted[0]["coin"], "XMR")
            self.assertEqual(submitted[0]["is_buy"], False)
            self.assertEqual(submitted[0]["reduce_only"], True)
            self.assertAlmostEqual(float(submitted[0]["sz"]), 0.03, places=6)

    def test_ws_detector_120m_volume_seeding_starts_hot(self) -> None:
        """Verify 1m trade-volume seeding makes 120m cascade window hot from second 0."""
        cfg = WsCascadeConfig(window_minutes=120, hold_minutes=480, z_enter=2.5, vol_burst_mult=1.25, wick_bounce_bps=2.0)
        det = IntraBarCascadeDetector(cfg, self._build_baselines())
        t0 = 1_795_000_000_000
        for c in det.baselines:
            det.seed_price_point(c, t0 - 120 * 60_000, 100.0)
            det.seed_trade_volume(c, t0 - 30 * 60_000, 150_000.0)
        # Seeded volume (150k) exceeds 1.25x of 100k baseline immediately without waiting 2h
        self.assertAlmostEqual(det._window_trade_volume_usd("SOL", t0), 150_000.0, places=2)


if __name__ == "__main__":
    unittest.main()
