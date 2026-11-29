"""Unit tests for Phase 6 Orthogonal Multi-Sleeve Profit Engine (stdlib-only, strict prefix causality)."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import unittest

from src.hyperliquid_rv.config import load_config, validate_config
from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.research import phase6_profit_sleeves

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_synthetic_squeeze_panel(n_bars: int = 260) -> dict[str, list[PitBar]]:
    """Deterministic multi-coin 1h panel with a crowded negative-funding short squeeze and a 2h cascade."""
    coins = ("BTC", "ETH", "SOL", "AVAX", "DOGE", "LINK")
    t0 = 1_760_000_000_000
    hour_ms = 3_600_000
    panel: dict[str, list[PitBar]] = {c: [] for c in coins}
    prices = {c: 100.0 for c in coins}

    for t in range(n_bars):
        ts = t0 + t * hour_ms
        for idx, c in enumerate(coins):
            # Mild deterministic drift + oscillation
            ret = 0.0005 * math.sin(0.17 * t + idx)
            vol_usd = 500_000.0 + 25_000.0 * idx
            fr = 0.0000125  # +0.125 bps/hr baseline

            # Inject crowded negative-funding short squeeze on SOL starting at t=190
            if c == "SOL" and 188 <= t <= 194:
                fr = -0.00005  # -0.50 bps/hr extreme negative funding
                if t >= 190:
                    ret = 0.012  # turning UP while crowded shorts pay negative funding!

            # Inject symmetric 2h liquidation cascade at t=210 (AVAX crashes, DOGE spikes on high vol)
            if t in (209, 210):
                if c == "AVAX":
                    ret = -0.045
                    vol_usd = 1_800_000.0
                elif c == "DOGE":
                    ret = 0.045
                    vol_usd = 1_800_000.0

            prev_px = prices[c]
            px = max(1.0, prev_px * math.exp(ret))
            prices[c] = px
            panel[c].append(
                PitBar(
                    ts_ms=ts,
                    coin=c,
                    open=prev_px,
                    high=max(prev_px, px) * 1.002,
                    low=min(prev_px, px) * 0.998,
                    close=px,
                    volume=vol_usd / px,
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=fr,
                    open_interest=50_000.0,
                    best_bid=px * 0.9999,
                    best_ask=px * 1.0001,
                    bid_depth_usd=50_000.0,
                    ask_depth_usd=50_000.0,
                    event_ts_ms=ts + hour_ms,
                    receipt_ts_ms=ts + hour_ms,
                )
            )
    return panel


class TestPhase6ProfitSleeves(unittest.TestCase):
    def test_pure_stdlib_ast(self) -> None:
        banned = {"numpy", "pandas", "scipy", "requests", "aiohttp", "websockets", "torch", "sklearn"}
        for rel in (
            "src/hyperliquid_rv/research/phase6_profit_sleeves.py",
            "scripts/hyperliquid_rv/run_phase6_tournament.py",
        ):
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name.split(".")[0], banned, f"Third-party import in {rel}: {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned, f"Third-party import in {rel}: {node.module}")

    def test_mainnet_read_only_lock(self) -> None:
        cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
        validate_config(cfg)
        self.assertFalse(cfg.live_trading_enabled)
        self.assertTrue(cfg.networks["mainnet"].read_only)

    def test_strict_prefix_causality_all_phase6_sleeves(self) -> None:
        panel = _make_synthetic_squeeze_panel(260)
        cut_idx = 215
        cut_ts = panel["BTC"][cut_idx - 1].ts_ms
        prefix_panel = {c: bars[:cut_idx] for c, bars in panel.items()}

        for sid in phase6_profit_sleeves.list_rv_sleeve_ids():
            full_sigs = phase6_profit_sleeves.generate_sleeve_signals(sid, panel, interval="1h", max_coins=10)
            pref_sigs = phase6_profit_sleeves.generate_sleeve_signals(sid, prefix_panel, interval="1h", max_coins=10)
            full_before_cut = [s for s in full_sigs if int(s.ts_ms) <= cut_ts]
            self.assertEqual(
                [(s.ts_ms, s.pair_id, s.legs, tuple(round(w, 8) for w in s.target_weights)) for s in pref_sigs],
                [(s.ts_ms, s.pair_id, s.legs, tuple(round(w, 8) for w in s.target_weights)) for s in full_before_cut],
                f"Lookahead prefix violation in {sid}",
            )

    def test_short_squeeze_and_dual_engine_signals_and_weights(self) -> None:
        panel = _make_synthetic_squeeze_panel(260)
        sqz_sigs = phase6_profit_sleeves.generate_sleeve_signals(
            "p6_short_squeeze_beta_carry", panel, interval="1h", max_coins=10
        )
        sqz_entries = [s for s in sqz_sigs if any(abs(w) > 1e-9 for w in s.target_weights)]
        self.assertGreaterEqual(len(sqz_entries), 1, "Expected synthetic crowded-short squeeze entry on SOL")
        first = sqz_entries[0]
        w_map = dict(zip(first.legs, first.target_weights))
        self.assertIn("SOL", w_map)
        self.assertGreater(w_map["SOL"], 0.0)
        self.assertLess(w_map.get("BTC", 0.0), 0.0)
        self.assertLess(w_map.get("ETH", 0.0), 0.0)
        self.assertAlmostEqual(sum(abs(w) for w in first.target_weights), 1.0, places=6)

        dual_sigs = phase6_profit_sleeves.generate_sleeve_signals(
            "p6_dual_alpha_engine", panel, interval="1h", max_coins=10
        )
        prefixes = {s.pair_id.split(":")[0] for s in dual_sigs if ":" in s.pair_id}
        self.assertIn("SQZ", prefixes)
        self.assertIn("CASC", prefixes)


if __name__ == "__main__":
    unittest.main()
