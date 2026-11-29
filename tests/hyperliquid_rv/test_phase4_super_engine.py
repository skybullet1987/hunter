"""Unit & zero-lookahead causality tests for Phase 4 High-Velocity Orthogonal Profit Engine."""

from __future__ import annotations

import ast
import math
import random
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase4_super_sleeves


def _make_panel(n_bars: int = 240, seed: int = 99) -> dict[str, list[PitBar]]:
    rng = random.Random(seed)
    t0 = 1_780_000_000_000
    coins = ("BTC", "ETH", "SOL", "DOGE", "AVAX", "SUI", "PAXG")
    pxs = {c: 100.0 + 25.0 * i for i, c in enumerate(coins)}
    panel: dict[str, list[PitBar]] = {c: [] for c in coins}
    for k in range(n_bars):
        ts = t0 + k * 3_600_000
        mkt = rng.gauss(0.0, 0.008)
        for c in coins:
            shock = 0.0
            if k in (100, 150) and c == "SOL":
                shock = +0.08
            elif k in (100, 150) and c == "AVAX":
                shock = -0.08
            r = mkt + rng.gauss(0.0, 0.006) + shock
            prev = pxs[c]
            px = max(1.0, prev * math.exp(r))
            pxs[c] = px
            prem = 0.0012 if c == "SOL" else (-0.0012 if c == "AVAX" else 0.0001)
            ora = px / (1.0 + prem)
            vol = (300_000.0 * (3.0 if k in (100, 150) else 1.0)) / px
            panel[c].append(
                PitBar(
                    ts_ms=ts, coin=c, open=prev, high=max(prev, px) * 1.003, low=min(prev, px) * 0.997,
                    close=px, volume=vol, mark_px=px, oracle_px=ora, funding_rate=0.00001,
                    open_interest=500_000.0, best_bid=px * 0.9999, best_ask=px * 1.0001,
                    bid_depth_usd=100_000.0, ask_depth_usd=100_000.0,
                    event_ts_ms=ts + 3_600_000, receipt_ts_ms=ts + 3_600_000,
                )
            )
    return panel


class TestPhase4SuperEngine(unittest.TestCase):
    def test_registry_and_aliases(self) -> None:
        self.assertEqual(len(phase4_super_sleeves.list_rv_sleeve_ids()), 4)
        self.assertEqual(len(phase4_super_sleeves.list_all_sleeve_ids()), 8)
        self.assertEqual(phase4_super_sleeves.resolve_sleeve_id("p4_super"), "p4_super_velocity_engine")
        self.assertEqual(phase4_super_sleeves.resolve_sleeve_id("p4_prem_flow"), "p4_premium_flow_momentum")

    def test_strict_zero_lookahead_future_mutation_and_truncation(self) -> None:
        panel = _make_panel(n_bars=240, seed=11)
        t_cut_idx = 170
        t_cut_ms = panel["BTC"][t_cut_idx].ts_ms
        mutated = {c: list(bars) for c, bars in panel.items()}
        for c, bars in mutated.items():
            for idx in range(t_cut_idx + 1, len(bars)):
                b = bars[idx]
                bars[idx] = PitBar(
                    ts_ms=b.ts_ms, coin=b.coin, open=b.open * 2.5, high=b.high * 3.0, low=b.low * 2.0,
                    close=b.close * 2.5, volume=b.volume * 10.0, mark_px=b.mark_px * 2.5,
                    oracle_px=b.oracle_px * 2.0, funding_rate=-0.004, open_interest=b.open_interest,
                    best_bid=b.best_bid * 2.5, best_ask=b.best_ask * 2.5,
                    bid_depth_usd=b.bid_depth_usd, ask_depth_usd=b.ask_depth_usd,
                    event_ts_ms=b.event_ts_ms, receipt_ts_ms=b.receipt_ts_ms,
                )
        truncated = {c: bars[: t_cut_idx + 1] for c, bars in panel.items()}
        for sid in phase4_super_sleeves.list_rv_sleeve_ids():
            s_orig = [s for s in phase4_super_sleeves.generate_sleeve_signals(sid, panel, interval="1h") if s.ts_ms <= t_cut_ms]
            s_mut = [s for s in phase4_super_sleeves.generate_sleeve_signals(sid, mutated, interval="1h") if s.ts_ms <= t_cut_ms]
            s_tr = [s for s in phase4_super_sleeves.generate_sleeve_signals(sid, truncated, interval="1h") if s.ts_ms <= t_cut_ms]
            self.assertEqual(s_orig, s_mut, f"Future mutation leaked in {sid}")
            self.assertEqual(s_orig, s_tr, f"Truncation leaked in {sid}")

    def test_paxg_excluded_and_conservation(self) -> None:
        panel = _make_panel(n_bars=240, seed=11)
        sigs = phase4_super_sleeves.generate_all_sleeve_signals(
            panel, sleeve_ids=phase4_super_sleeves.list_rv_sleeve_ids(), interval="1h"
        )
        self.assertGreater(len(sigs), 0)
        for s in sigs:
            self.assertNotIn("PAXG", s.legs)
        sup_sigs = [s for s in sigs if s.sleeve_id == "p4_super_velocity_engine"]
        trades = backtest_sim.simulate_signals_backtest(
            panel, sup_sigs, fee_schedule=FeeSchedule(), notional_usd=500.0, initial_equity_usd=5000.0,
            config=backtest_sim.BacktestConfig(delay_bars=1, default_order_type="Alo"),
        )
        for t in trades:
            self.assertAlmostEqual(t.net_pnl_usd, t.gross_pnl_usd - t.fee_usd + t.funding_usd - t.slippage_usd, places=9)

    def test_pure_stdlib_ast(self) -> None:
        stdlib = set(sys.stdlib_module_names) | {"src", "scripts"}
        for path in (
            REPO_ROOT / "src" / "hyperliquid_rv" / "research" / "phase4_super_sleeves.py",
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_phase4_tournament.py",
        ):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertIn(a.name.split(".")[0], stdlib)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertIn(node.module.split(".")[0], stdlib)


if __name__ == "__main__":
    unittest.main()
