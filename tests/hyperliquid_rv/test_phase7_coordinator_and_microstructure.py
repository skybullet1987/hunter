"""Pure-stdlib unit & adversarial tests for Phase 7 Unified Coordinator, Microstructure Optimizer & Pre-Flight Audit."""

from __future__ import annotations

import ast
from pathlib import Path
import sqlite3
import tempfile
import unittest

from src.hyperliquid_rv.config import load_config, validate_config
from src.hyperliquid_rv.research.microstructure_optimizer import analyze_mainnet_microstructure
from src.hyperliquid_rv.runtime.unified_portfolio_coordinator import (
    CoordinatorConfig,
    UnifiedPortfolioCoordinator,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_synthetic_micro_sqlite(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE ws_l2_ticks (
            ts_ms INTEGER NOT NULL, coin TEXT NOT NULL,
            best_bid REAL NOT NULL, best_ask REAL NOT NULL, mid_px REAL NOT NULL,
            spread_bps REAL NOT NULL, bid_depth_usd REAL NOT NULL, ask_depth_usd REAL NOT NULL,
            PRIMARY KEY (coin, ts_ms)
        );
        CREATE TABLE ws_ctx_ticks (
            ts_ms INTEGER NOT NULL, coin TEXT NOT NULL,
            mark_px REAL NOT NULL, oracle_px REAL NOT NULL, funding_rate REAL NOT NULL,
            premium REAL NOT NULL, open_interest REAL NOT NULL, day_ntl_vlm REAL NOT NULL,
            PRIMARY KEY (coin, ts_ms)
        );
        CREATE TABLE ws_trade_1m_bars (
            minute_ts_ms INTEGER NOT NULL, coin TEXT NOT NULL,
            buy_vol_usd REAL NOT NULL, sell_vol_usd REAL NOT NULL, total_vol_usd REAL NOT NULL,
            trade_count INTEGER NOT NULL, last_px REAL NOT NULL,
            PRIMARY KEY (coin, minute_ts_ms)
        );
        """
    )
    t0 = 1_796_000_000_000
    l2_rows, ctx_rows, tr_rows = [], [], []
    for coin, base_px, sp_bps, depth in (("BTC", 60000.0, 1.0, 250_000.0), ("SOL", 150.0, 3.0, 40_000.0)):
        px = base_px
        for k in range(320):
            ts = t0 + k * 30_000  # 30s ticks over 160 minutes
            # Inject alternating bounce oscillation + 2% shock move around k=250
            if k == 240:
                px *= 0.978
            else:
                px *= 1.0 + (0.0003 if k % 2 == 0 else -0.00028)
            half = px * (sp_bps / 20_000.0)
            bb, ba = px - half, px + half
            l2_rows.append((ts, coin, bb, ba, px, sp_bps, depth, depth))
            ctx_rows.append((ts, coin, px, px, 0.0000125, 0.0, 1_000_000.0, 50_000_000.0))
            if k % 2 == 0:
                tr_rows.append((ts, coin, 50_000.0, 50_000.0, 100_000.0, 40, px))
    conn.executemany("INSERT INTO ws_l2_ticks VALUES (?,?,?,?,?,?,?,?)", l2_rows)
    conn.executemany("INSERT INTO ws_ctx_ticks VALUES (?,?,?,?,?,?,?,?)", ctx_rows)
    conn.executemany("INSERT INTO ws_trade_1m_bars VALUES (?,?,?,?,?,?,?)", tr_rows)
    conn.commit()
    conn.close()


class TestPhase7CoordinatorAndMicrostructure(unittest.TestCase):
    def test_pure_stdlib_ast_all_phase7_files(self) -> None:
        banned = {"numpy", "pandas", "scipy", "requests", "aiohttp", "websockets", "torch", "sklearn", "eth_account"}
        for rel in (
            "src/hyperliquid_rv/research/microstructure_optimizer.py",
            "src/hyperliquid_rv/runtime/unified_portfolio_coordinator.py",
            "scripts/hyperliquid_rv/run_phase7_microstructure_audit.py",
            "scripts/hyperliquid_rv/mainnet_preflight_audit.py",
        ):
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name.split(".")[0], banned, f"Banned import in {rel}: {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned, f"Banned import in {rel}: {node.module}")

    def test_mainnet_read_only_lock_enforced(self) -> None:
        cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
        validate_config(cfg)
        self.assertFalse(cfg.live_trading_enabled)
        self.assertTrue(cfg.networks["mainnet"].read_only)

    def test_coordinator_margin_budget_coin_conflict_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = CoordinatorConfig(
                state_dir=str(td / "coord"),
                max_combined_gross_leverage=4.5,
                reserve_cash_frac=0.15,
                max_total_slots=3,
                allow_opposite_netting=False,
            )
            coord = UnifiedPortfolioCoordinator(cfg, repo_root=REPO_ROOT)
            t0 = 1_796_100_000_000

            # Equity $600 -> deployable gross = 600 * 0.85 * 4.5 = $2,295.00
            d1 = coord.request_slot_allocation(
                engine_id="engine1_hourly",
                slot_id="e1-slot-1",
                slot_type="cascade",
                target_weights={"SOL": 0.5, "NEAR": -0.5},
                requested_notional_usd=900.0,
                equity_usd=600.0,
                now_ms=t0,
            )
            self.assertTrue(d1.approved, d1.reason)
            self.assertAlmostEqual(d1.combined_gross_after_usd, 900.0, places=2)

            # Engine 2 tries duplicate same-direction SOL cascade -> MUST be rejected!
            d_dup = coord.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="e2-slot-dup",
                slot_type="cascade",
                target_weights={"SOL": 0.5, "AVAX": -0.5},
                requested_notional_usd=800.0,
                equity_usd=600.0,
                now_ms=t0 + 1000,
            )
            self.assertFalse(d_dup.approved)
            self.assertIn("same_dir_duplicate:SOL", d_dup.reason)

            # Engine 2 tries opposite-side SOL while allow_opposite_netting=False -> rejected
            d_opp = coord.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="e2-slot-opp",
                slot_type="cascade",
                target_weights={"AVAX": 0.5, "SOL": -0.5},
                requested_notional_usd=800.0,
                equity_usd=600.0,
                now_ms=t0 + 2000,
            )
            self.assertFalse(d_opp.approved)
            self.assertIn("disjoint_coin_conflict:SOL", d_opp.reason)

            # Engine 2 requests disjoint BTC/ETH slot within budget -> approved
            d2 = coord.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="e2-slot-2",
                slot_type="cascade",
                target_weights={"BTC": 0.5, "ETH": -0.5},
                requested_notional_usd=900.0,
                equity_usd=600.0,
                now_ms=t0 + 3000,
            )
            self.assertTrue(d2.approved, d2.reason)
            self.assertAlmostEqual(d2.combined_gross_after_usd, 1800.0, places=2)

            # Requesting another $900 would hit $2,700 > $2,295 budget -> rejected
            d_over = coord.request_slot_allocation(
                engine_id="engine1_hourly",
                slot_id="e1-slot-over",
                slot_type="cascade",
                target_weights={"LINK": 0.5, "UNI": -0.5},
                requested_notional_usd=900.0,
                equity_usd=600.0,
                now_ms=t0 + 4000,
            )
            self.assertFalse(d_over.approved)
            self.assertIn("gross_leverage_budget_exceeded", d_over.reason)

            # Verify fresh instance reloads state & hash-chained journal cleanly
            coord2 = UnifiedPortfolioCoordinator(cfg, repo_root=REPO_ROOT)
            snap = coord2.snapshot()
            self.assertTrue(snap["journal_verified"])
            self.assertEqual(len(snap["state"]["active_slots"]), 2)

            # Release e1-slot-1 -> frees budget & SOL
            self.assertTrue(coord2.release_slot("e1-slot-1", realized_pnl_usd=12.50, now_ms=t0 + 5000))
            d3 = coord2.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="e2-slot-after-release",
                slot_type="cascade",
                target_weights={"SOL": 0.5, "LINK": -0.5},
                requested_notional_usd=900.0,
                equity_usd=612.5,
                now_ms=t0 + 6000,
            )
            self.assertTrue(d3.approved, d3.reason)

    def test_coordinator_drawdown_kill_switch_and_exchange_reconcile_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cfg = CoordinatorConfig(
                state_dir=str(td / "coord"),
                max_daily_loss_pct=5.0,
                max_total_drawdown_pct=12.0,
                max_reconcile_drift_usd=2.50,
            )
            coord = UnifiedPortfolioCoordinator(cfg, repo_root=REPO_ROOT)
            t0 = 1_796_100_000_000

            # Seed peak equity $600
            r0 = coord.update_equity_snapshot(600.0, now_ms=t0)
            self.assertFalse(r0["halted"])

            # Allocate +$450 SOL / -$450 NEAR
            d1 = coord.request_slot_allocation(
                engine_id="engine1_hourly",
                slot_id="s1",
                slot_type="cascade",
                target_weights={"SOL": 0.5, "NEAR": -0.5},
                requested_notional_usd=900.0,
                equity_usd=600.0,
                now_ms=t0 + 1000,
            )
            self.assertTrue(d1.approved)

            # Exact exchange match -> reconcile OK
            rec_ok = coord.reconcile_against_exchange({"SOL": 450.0, "NEAR": -450.0}, now_ms=t0 + 2000)
            self.assertTrue(rec_ok["ok"])
            self.assertFalse(coord.is_halted()[0])

            # Untracked orphan +$40 XMR on exchange -> drift detected & kill-switch auto-latched!
            rec_bad = coord.reconcile_against_exchange({"SOL": 450.0, "NEAR": -450.0, "XMR": 40.0}, now_ms=t0 + 3000)
            self.assertFalse(rec_bad["ok"])
            self.assertIn("XMR", rec_bad["drifts"])
            halted, reason = coord.is_halted()
            self.assertTrue(halted)
            self.assertIn("exchange_reconcile_drift:XMR", reason)

            # While halted, new allocations MUST fail closed
            d_blocked = coord.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="s2",
                slot_type="cascade",
                target_weights={"BTC": 0.5, "ETH": -0.5},
                requested_notional_usd=600.0,
                equity_usd=600.0,
                now_ms=t0 + 4000,
            )
            self.assertFalse(d_blocked.approved)
            self.assertIn("global_kill_switch", d_blocked.reason)

            # Clear halt & test daily loss breach (> 5% drop from $600 -> $565 = 5.83% daily loss)
            coord.clear_kill_switch(operator_note="flattened orphan XMR", now_ms=t0 + 5000)
            r_dd = coord.update_equity_snapshot(565.0, now_ms=t0 + 6000)
            self.assertTrue(r_dd["halted"])
            self.assertIn("daily_loss_breach", r_dd["reason"])
            self.assertTrue(coord.snapshot()["journal_verified"])

    def test_microstructure_optimizer_on_synthetic_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "micro.sqlite"
            _build_synthetic_micro_sqlite(db_path)
            res = analyze_mainnet_microstructure(db_path, ttl_grid_sec=(30, 60, 120), sample_stride_ticks=2)
            self.assertEqual(res["distinct_coins"], 2)
            self.assertGreater(res["total_rows"], 1000)
            self.assertIn(res["recommended_ttl_sec"], (30, 60, 120))
            self.assertEqual(len(res["coin_stats"]), 2)
            self.assertEqual(res["coin_stats"][0]["coin"], "BTC")
            self.assertEqual(res["coin_stats"][0]["execution_tier"], "TIER_1_ULTRA_TIGHT")
            self.assertGreaterEqual(len(res["ttl_analysis"]), 3)

    def test_ws_controller_releases_coordinator_reservation_on_missed_alo_skip(self) -> None:
        from src.hyperliquid_rv.runtime.ws_cascade_engine import (
            CoinBaseline,
            IntraBarCascadeDetector,
            Phase5WsCascadeController,
            WsCascadeConfig,
        )

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            coord = UnifiedPortfolioCoordinator(
                CoordinatorConfig(state_dir=str(td / "coord"), max_combined_gross_leverage=6.0),
                repo_root=REPO_ROOT,
            )
            ws_cfg = WsCascadeConfig(
                alo_entry_wait_sec=45.0,
                tape_verify_alo_shadow=True,
                state_dir=str(td / "ws_state"),
                sqlite_path=str(td / "ws.sqlite"),
                scorecard_json=str(td / "ws_sc.json"),
                status_markdown=str(td / "ws_st.md"),
            )
            ctrl = Phase5WsCascadeController(ws_cfg, execute_testnet=False, repo_root=REPO_ROOT, coordinator=coord)
            self.assertAlmostEqual(ws_cfg.alo_entry_wait_sec, 45.0, places=2)
            t0 = 1_796_200_000_000
            alloc = coord.request_slot_allocation(
                engine_id="engine2_ws",
                slot_id="ws5-skip-1",
                slot_type="ws_cascade",
                target_weights={"SOL": 0.5, "BTC": -0.5},
                requested_notional_usd=800.0,
                equity_usd=600.0,
                now_ms=t0,
            )
            self.assertTrue(alloc.approved)
            ctrl.state["pending_shadow_alo"].append({
                "slot_id": "ws5-skip-1", "pair_id": "BTC-SOL", "long_coin": "SOL", "short_coin": "BTC",
                "long_limit_px": 100.0, "short_limit_px": 60000.0, "created_ts_ms": t0,
                "deadline_ts_ms": t0 + 45_000, "slot_notional_usd": 800.0, "sizing_equity_usd": 600.0,
                "long_z": -2.6, "short_z": 2.6, "long_vol_mult": 1.5, "short_vol_mult": 1.5,
                "expected_hold_minutes": 480, "long_filled": False, "short_filled": False,
                "long_fill_px": 0.0, "short_fill_px": 0.0, "long_is_maker": True, "short_is_maker": True,
            })
            det = IntraBarCascadeDetector(
                ws_cfg,
                {"SOL": CoinBaseline("SOL", 0.01, 100_000.0, 20_000_000.0, 10, 100.0, 0.0)},
            )
            opened = ctrl.resolve_pending_shadow_alo(det, t0 + 50_000)
            self.assertEqual(opened, [])
            self.assertEqual(len(coord.snapshot()["state"]["active_slots"]), 0, "Missed Alo MUST release coordinator slot")


if __name__ == "__main__":
    unittest.main()
