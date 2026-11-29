"""Unit, strict zero-lookahead causality, and AST stdlib tests for Phase 2 Alpha Sleeves."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import random
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.research import backtest_sim, phase2_sleeves, tournament, validation


def _make_synthetic_panel(
    *,
    n_bars: int = 420,
    bar_ms: int = 900_000,  # 15m default
    seed: int = 123,
    include_paxg: bool = True,
) -> dict[str, list[PitBar]]:
    rng = random.Random(seed)
    coins = ["BTC", "ETH", "SOL", "AVAX", "DOGE", "LINK", "UNI", "SUI", "WLD", "ARB"]
    if include_paxg:
        coins.append("PAXG")
    base_ts = 1_790_000_000_000
    panel: dict[str, list[PitBar]] = {c: [] for c in coins}
    pxs = {c: 100.0 + idx * 15.0 for idx, c in enumerate(coins)}
    if include_paxg:
        pxs["PAXG"] = 2500.0

    for t in range(n_bars):
        ts = base_ts + t * bar_ms
        mkt = rng.gauss(0.0, 0.004)
        for idx, c in enumerate(coins):
            if c == "PAXG":
                # Gold uncorrelated low vol
                r = rng.gauss(0.0, 0.0004)
            else:
                # Inject occasional cascade dislocation and persistent drift
                drift = 0.00025 if idx in (2, 3) else (-0.00025 if idx in (7, 8) else 0.0)
                shock = 0.0
                if t % 35 == 10 and idx == 4:
                    shock = -0.055  # sharp dump
                elif t % 35 == 10 and idx == 5:
                    shock = +0.055  # sharp pump
                elif t % 35 == 14 and idx == 4:
                    shock = +0.045  # reversion
                elif t % 35 == 14 and idx == 5:
                    shock = -0.045
                r = mkt + drift + shock + rng.gauss(0.0, 0.005)
            prev = pxs[c]
            nxt = max(0.5, prev * math.exp(r))
            pxs[c] = nxt
            vol_mult = 3.0 if (t % 35 == 10 and idx in (4, 5)) else 1.0
            vol_units = (250_000.0 * vol_mult) / nxt
            fr = -0.00045 if idx == 6 else (0.00030 if idx == 7 else 0.00005)
            panel[c].append(
                PitBar(
                    ts_ms=ts,
                    coin=c,
                    open=prev,
                    high=max(prev, nxt) * 1.002,
                    low=min(prev, nxt) * 0.998,
                    close=nxt,
                    volume=vol_units,
                    mark_px=nxt,
                    oracle_px=nxt / (1.0 + fr * 8.0),
                    funding_rate=fr,
                    open_interest=2_000_000.0,
                    best_bid=nxt * 0.9999,
                    best_ask=nxt * 1.0001,
                    bid_depth_usd=50_000.0,
                    ask_depth_usd=50_000.0,
                    event_ts_ms=ts + bar_ms,
                    receipt_ts_ms=ts + bar_ms,
                )
            )
    return panel


class TestPhase2AlphaSleeves(unittest.TestCase):
    def test_registry_and_aliases(self) -> None:
        rv = phase2_sleeves.list_rv_sleeve_ids()
        base = phase2_sleeves.list_baseline_sleeve_ids()
        all_ids = phase2_sleeves.list_all_sleeve_ids()
        self.assertEqual(len(rv), 7)
        self.assertEqual(len(base), 4)
        self.assertEqual(all_ids, rv + base)
        self.assertEqual(phase2_sleeves.resolve_sleeve_id("momfund"), "p2_mom_funding_carry")
        self.assertEqual(phase2_sleeves.resolve_sleeve_id("cascade_pair"), "p2_cascade_dislocation_pair")
        with self.assertRaises(ValueError):
            phase2_sleeves.resolve_sleeve_id("nonexistent_sleeve_xyz")

    def test_strict_zero_lookahead_causality_all_sleeves(self) -> None:
        """Mutating future bars > t_cut MUST leave all emitted signals <= t_cut bit-identical."""
        panel = _make_synthetic_panel(n_bars=420, bar_ms=900_000, seed=77)
        t_cut_idx = 340
        t_cut_ts = panel["BTC"][t_cut_idx].ts_ms

        mutated: dict[str, list[PitBar]] = {}
        for c, bars in panel.items():
            new_bars = list(bars[: t_cut_idx + 1])
            for k, b in enumerate(bars[t_cut_idx + 1 :], start=1):
                mult = 4.5 if (k % 2 == 0) else 0.25
                new_bars.append(
                    PitBar(
                        ts_ms=b.ts_ms,
                        coin=b.coin,
                        open=b.open * mult,
                        high=b.high * mult * 1.2,
                        low=b.low * mult * 0.8,
                        close=b.close * mult,
                        volume=b.volume * 9.0,
                        mark_px=b.mark_px * mult,
                        oracle_px=b.oracle_px * mult,
                        funding_rate=-b.funding_rate * 20.0,
                        open_interest=b.open_interest,
                        best_bid=b.best_bid * mult,
                        best_ask=b.best_ask * mult,
                        bid_depth_usd=b.bid_depth_usd,
                        ask_depth_usd=b.ask_depth_usd,
                        event_ts_ms=b.event_ts_ms,
                        receipt_ts_ms=b.receipt_ts_ms,
                    )
                )
            mutated[c] = new_bars

        # Also test truncated panel ending at t_cut_idx (appending future bars invariance!)
        truncated = {c: bars[: t_cut_idx + 1] for c, bars in panel.items()}

        for sid in phase2_sleeves.list_rv_sleeve_ids():
            sig_orig = [
                s for s in phase2_sleeves.generate_sleeve_signals(sid, panel, max_coins=20)
                if s.ts_ms <= t_cut_ts
            ]
            sig_mut = [
                s for s in phase2_sleeves.generate_sleeve_signals(sid, mutated, max_coins=20)
                if s.ts_ms <= t_cut_ts
            ]
            sig_trunc = [
                s for s in phase2_sleeves.generate_sleeve_signals(sid, truncated, max_coins=20)
                if s.ts_ms <= t_cut_ts
            ]
            self.assertEqual(sig_orig, sig_mut, f"Future mutation leaked into {sid}")
            self.assertEqual(sig_orig, sig_trunc, f"Future length T leaked into {sid}")

    def test_non_crypto_commodity_paxg_excluded(self) -> None:
        panel = _make_synthetic_panel(n_bars=360, bar_ms=900_000, seed=99, include_paxg=True)
        for sid in phase2_sleeves.list_rv_sleeve_ids():
            sigs = phase2_sleeves.generate_sleeve_signals(sid, panel, max_coins=20)
            for s in sigs:
                self.assertNotIn("PAXG", s.legs, f"Non-crypto commodity PAXG leaked into {sid}: {s.legs}")

    def test_backtest_conservation_and_tournament_integration(self) -> None:
        panel = _make_synthetic_panel(n_bars=460, bar_ms=900_000, seed=55)
        for sid in ("p2_cascade_dislocation_pair", "p2_xs_rel_strength_mom", "p2_asymmetric_neg_funding_carry"):
            sigs = phase2_sleeves.generate_sleeve_signals(sid, panel, max_coins=20)
            self.assertGreater(len(sigs), 0, f"{sid} emitted 0 signals on synthetic panel")
            trades = backtest_sim.simulate_signals_backtest(
                panel, sigs, notional_usd=1000.0, initial_equity_usd=10_000.0, order_type="Alo", delay_bars=1
            )
            for tr in trades:
                expected_net = tr.gross_pnl_usd - tr.fee_usd + tr.funding_usd - tr.slippage_usd
                self.assertAlmostEqual(tr.net_pnl_usd, expected_net, places=6)

        rep = tournament.run_tournament(
            panel=panel,
            sleeves_module=phase2_sleeves,
            interval="15m",
            max_coins=20,
            warmup_bars=24,
            refit_stride=12,
            order_type="Alo",
            delay_bars=1,
            seed=42,
        )
        self.assertEqual(
            rep.pre_holdout_criteria_hash,
            validation.lock_pre_holdout_criteria(validation.default_pre_holdout_criteria()),
        )
        self.assertEqual(set(rep.sleeve_metrics.keys()), set(phase2_sleeves.list_all_sleeve_ids()))

    def test_fast_backtest_proxy_bit_identical_parity(self) -> None:
        from scripts.hyperliquid_rv.run_phase2_tournament import FastAlignedBacktestProxy

        panel = _make_synthetic_panel(n_bars=420, bar_ms=900_000, seed=55)
        proxy = FastAlignedBacktestProxy()
        for sid in phase2_sleeves.list_rv_sleeve_ids():
            sigs = phase2_sleeves.generate_sleeve_signals(sid, panel, max_coins=20)
            ref_recs = backtest_sim.simulate_signals_backtest(
                panel, sigs, notional_usd=1000.0, initial_equity_usd=10_000.0, order_type="Alo", delay_bars=1
            )
            fast_recs = proxy.simulate_signals_backtest(
                panel, sigs, notional_usd=1000.0, initial_equity_usd=10_000.0, order_type="Alo", delay_bars=1
            )
            self.assertEqual(fast_recs, ref_recs, f"FastAlignedBacktestProxy diverged from backtest_sim on {sid}")

    def test_pure_stdlib_ast_compliance(self) -> None:
        stdlib_mods = set(sys.stdlib_module_names)
        for rel in (
            "src/hyperliquid_rv/research/phase2_sleeves.py",
            "scripts/hyperliquid_rv/run_phase2_tournament.py",
        ):
            src_path = REPO_ROOT / rel
            tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertTrue(top in stdlib_mods or top in ("src", "scripts"), f"Third-party import {top} in {rel}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertTrue(top in stdlib_mods or top in ("src", "scripts"), f"Third-party import {top} in {rel}")


if __name__ == "__main__":
    unittest.main()
