"""Unit, zero-leakage, multiple-testing, and PermissionGate tests for M2-C (F-08)."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar, PitStore  # noqa: E402
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule  # noqa: E402
from src.hyperliquid_rv.research import backtest_sim, sleeves, tournament, validation  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


LIVE_PIT_DB = REPO_ROOT / "data" / "hyperliquid_rv" / "pit_store.sqlite"
FIXTURES_DIR = REPO_ROOT / "tests" / "hyperliquid_rv" / "e2e" / "fixtures"


def _load_fixture_panel(
    coins: tuple[str, ...] = ("BTC", "ETH", "SOL", "XRP"),
    start_bar: int = 0,
    end_bar: int = 539,
) -> tuple[dict[str, list[PitBar]], ExchangeSpecsRegistry, FeeSchedule]:
    regimes = json.loads((FIXTURES_DIR / "hl_market_regimes.json").read_text(encoding="utf-8"))
    meta_fx = json.loads((FIXTURES_DIR / "hl_meta_universe.json").read_text(encoding="utf-8"))
    fees_fx = json.loads((FIXTURES_DIR / "hl_user_fees.json").read_text(encoding="utf-8"))
    specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0], user_fees=fees_fx)
    fees = FeeSchedule.from_user_fees(fees_fx)
    books = regimes.get("l2_books", {}).get("normal", {})

    panel: dict[str, list[PitBar]] = {}
    for coin in coins:
        candles = regimes["candles"][coin]
        fundings = regimes["funding_history"][coin]
        book = books.get(coin) or books.get("ETH")
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))

        bars: list[PitBar] = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            px = float(c["c"])
            bc = int(c["T"]) + 1
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=px,
                    volume=float(c["v"]),
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=float(f["fundingRate"]),
                    open_interest=50_000.0,
                    best_bid=px * (1.0 - half_rel),
                    best_ask=px * (1.0 + half_rel),
                    bid_depth_usd=bid_depth,
                    ask_depth_usd=ask_depth,
                    event_ts_ms=bc,
                    receipt_ts_ms=bc + 25,
                )
            )
        panel[coin] = bars
    return (panel, specs, fees)


def _make_trade(
    idx: int,
    *,
    sleeve_id: str = "sleeve_1_cointegration",
    pair_id: str = "ETH-SOL",
    day_offset: int = 0,
    gross: float = 25.0,
    fee: float = 3.0,
    funding: float = 1.0,
    slippage: float = 2.0,
    notional: float = 1000.0,
) -> backtest_sim.BacktestTradeRecord:
    base_ms = 1_700_000_000_000 + day_offset * 86_400_000 + idx * 3_600_000
    net = gross - fee + funding - slippage
    return backtest_sim.BacktestTradeRecord(
        trade_id=f"{sleeve_id}:{pair_id}:{idx}",
        sleeve_id=sleeve_id,
        pair_id=pair_id,
        entry_ts_ms=base_ms,
        exit_ts_ms=base_ms + 3_600_000,
        gross_pnl_usd=gross,
        fee_usd=fee,
        funding_usd=funding,
        slippage_usd=slippage,
        net_pnl_usd=net,
        notional_usd=notional,
        max_adverse_excursion_usd=5.0,
        exit_reason="SIGNAL_EXIT",
    )


class TestPreHoldoutCriteriaLock(unittest.TestCase):
    """Verify cryptographic locking and single-shot HoldoutSeal integrity."""

    def test_canonical_sha256_lock_and_tamper_detection(self) -> None:
        crit = validation.default_pre_holdout_criteria()
        expected = hashlib.sha256(
            json.dumps(crit, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        locked = validation.lock_pre_holdout_criteria(crit)
        self.assertEqual(len(locked), 64)
        self.assertEqual(locked, expected)
        self.assertTrue(validation.verify_criteria_lock(crit, locked))

        tampered = dict(crit)
        tampered["min_dsr"] = 0.10
        with self.assertRaises(validation.CriteriaTamperError):
            validation.verify_criteria_lock(tampered, locked)

    def test_holdout_seal_enforces_single_shot_and_persistent_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            seal_path = Path(td) / "holdout_seal.json"
            seal = validation.HoldoutSeal(seal_path=seal_path)
            dummy_report = validation.ValidationReport(
                pre_holdout_criteria_hash=seal.pre_holdout_criteria_hash,
                sleeve_metrics={},
                spa_pvalue=0.5,
                dsr_scores={},
                pbo=0.5,
                holdout_passed=False,
                retained_sleeves=(),
                holdout_sealed=True,
            )
            rep = seal.evaluate(lambda: dummy_report)
            self.assertEqual(rep.pre_holdout_criteria_hash, seal.pre_holdout_criteria_hash)
            self.assertTrue(seal.evaluated)
            self.assertTrue(seal_path.is_file())

            with self.assertRaises(validation.HoldoutSealViolationError):
                seal.evaluate(lambda: dummy_report)

            # New instance pointing at already-evaluated seal_path also blocks re-evaluation
            seal2 = validation.HoldoutSeal(seal_path=seal_path)
            with self.assertRaises(validation.HoldoutSealViolationError):
                seal2.evaluate(lambda: dummy_report)


class TestPurgedEmbargoSplitsAndWfo(unittest.TestCase):
    """Verify purged/embargoed chronological splits, WFO folds, and trade boundary purging."""

    def test_three_way_split_and_invalid_inputs(self) -> None:
        sp = validation.make_purged_three_way_split(
            n_bars=540,
            train_frac=0.55,
            val_frac=0.25,
            purge_bars=6,
            embargo_bars=6,
        )
        self.assertEqual(sp.train_start, 0)
        self.assertLess(sp.train_end + 12, sp.val_start)
        self.assertLess(sp.val_end + 12, sp.holdout_start)
        self.assertEqual(sp.holdout_end, 539)

        for bad_kwargs in (
            {"n_bars": 500, "purge_bars": 0, "embargo_bars": 0, "max_label_horizon_bars": 12},
            {"n_bars": 500, "purge_bars": -1, "embargo_bars": 6},
            {"n_bars": 500, "train_frac": 0.80, "val_frac": 0.30},
            {"n_bars": 10, "purge_bars": 6, "embargo_bars": 6},
        ):
            with self.assertRaises(ValueError):
                validation.make_purged_three_way_split(**bad_kwargs)

    def test_wfo_rolling_and_expanding_preserve_purge_embargo(self) -> None:
        rolling = validation.make_purged_wfo_folds(
            n_bars=540, train_bars=180, test_bars=60, purge_bars=6, embargo_bars=6, expanding=False
        )
        expanding = validation.make_purged_wfo_folds(
            n_bars=540, train_bars=180, test_bars=60, purge_bars=6, embargo_bars=6, expanding=True
        )
        self.assertGreaterEqual(len(rolling), 3)
        self.assertEqual(len(rolling), len(expanding))
        for rf, ef in zip(rolling, expanding):
            self.assertLess(rf.train_end + 12, rf.test_start)
            self.assertLess(ef.train_end + 12, ef.test_start)
            self.assertEqual(ef.train_start, 0)

    def test_purged_split_trades_drops_boundary_crossing_trades(self) -> None:
        t1 = _make_trade(0, day_offset=0)
        t_cross = backtest_sim.BacktestTradeRecord(
            trade_id="cross",
            sleeve_id="s1",
            pair_id="ETH-SOL",
            entry_ts_ms=t1.exit_ts_ms - 1000,
            exit_ts_ms=t1.exit_ts_ms + 7_200_000,
            gross_pnl_usd=10.0,
            fee_usd=1.0,
            funding_usd=0.0,
            slippage_usd=1.0,
            net_pnl_usd=8.0,
            notional_usd=1000.0,
            max_adverse_excursion_usd=1.0,
            exit_reason="EXIT",
        )
        split_res = validation.purged_split_trades(
            [t1, t_cross],
            train_end_ts_ms=t1.exit_ts_ms,
            val_end_ts_ms=t1.exit_ts_ms + 50_000_000,
            embargo_ms=3_600_000,
        )
        self.assertEqual(len(split_res["train"]), 1)
        self.assertEqual(len(split_res["purged"]), 1)


class TestMultipleTestingAndRiskMetrics(unittest.TestCase):
    """Verify CPCV/PBO, Hansen SPA, DSR, BH-FDR, Holm, Bootstrap, Cost Stress, and MC Ruin."""

    def test_cpcv_pbo_spa_dsr_and_fdr_discrimination(self) -> None:
        # Pure noise vs positive baseline -> high PBO / high SPA / failed DSR
        noise_mat = {
            f"noise_{k}": [0.0005 if ((i + k) % 3 == 0) else -0.0008 for i in range(180)]
            for k in range(12)
        }
        noise_mat["baseline"] = [0.0005 for _ in range(180)]
        spa_noise = validation.compute_spa_pvalue(noise_mat, benchmark_id="baseline", n_boot=200, seed=42)
        self.assertGreater(spa_noise, 0.05)

        dsr_penalized = validation.compute_deflated_sharpe(
            sharpe=1.8, n_obs=120, n_trials=50, skew=0.0, kurtosis=3.0
        )
        self.assertLess(dsr_penalized, 0.95)

        # Genuine edge vs zero baseline -> low PBO, low SPA, passed BH-FDR & Holm
        edge_mat = {
            "winner": [0.003 if i % 4 != 0 else -0.0005 for i in range(180)],
            "loser": [-0.002 if i % 4 != 0 else 0.0005 for i in range(180)],
            "baseline": [0.0 for _ in range(180)],
        }
        pbo_edge = validation.compute_cpcv_pbo(edge_mat, n_groups=6, purge_bars=2)
        spa_edge = validation.compute_spa_pvalue(edge_mat, benchmark_id="baseline", n_boot=200, seed=42)
        self.assertLess(pbo_edge, 0.50)
        self.assertLess(spa_edge, 0.05)

        fdr = validation.apply_bh_fdr({"sleeve_a": 0.004, "sleeve_b": 0.45})
        holm = validation.apply_holm_bonferroni({"sleeve_a": 0.004, "sleeve_b": 0.45})
        self.assertEqual(fdr, {"sleeve_a": True, "sleeve_b": False})
        self.assertEqual(holm, {"sleeve_a": True, "sleeve_b": False})

    def test_hyperliquid_cost_stress_conservation_and_mc_ruin(self) -> None:
        # net(m) = gross + funding - m * (fee + slippage)
        tr = _make_trade(0, gross=30.0, fee=4.0, funding=2.0, slippage=6.0)
        cs = validation.evaluate_cost_stress([tr], multipliers=(1.0, 1.5, 2.0, 3.0))
        self.assertAlmostEqual(cs["stress_grid"]["1.0x"], 22.0, places=9)
        self.assertAlmostEqual(cs["stress_grid"]["1.5x"], 17.0, places=9)
        self.assertAlmostEqual(cs["stress_grid"]["2.0x"], 12.0, places=9)
        self.assertAlmostEqual(cs["stress_grid"]["3.0x"], 2.0, places=9)
        self.assertAlmostEqual(cs["breakeven_cost_multiplier"], 3.2, places=9)
        self.assertTrue(cs["survives_1_5x_cost"])

        mc_empty = validation.monte_carlo_drawdown_ruin([], initial_capital_usd=1000.0)
        self.assertEqual(mc_empty["ruin_probability"], 0.0)
        mc_loss = validation.monte_carlo_drawdown_ruin([-150.0] * 10, initial_capital_usd=1000.0, ruin_drawdown_frac=0.5)
        self.assertEqual(mc_loss["ruin_probability"], 1.0)

    def test_realism_audit_and_empty_inputs_safe(self) -> None:
        self.assertFalse(
            validation.validate_backtest_realism(
                maker_fee_bps=0.0, taker_fee_bps=0.0, include_funding=False, include_slippage=False
            )
        )
        self.assertTrue(validation.validate_backtest_realism())
        empty_rep = validation.evaluate_backtest_records([])
        self.assertFalse(empty_rep.holdout_passed)
        self.assertEqual(empty_rep.retained_sleeves, ())


class TestZeroLeakageCausalityInvariants(unittest.TestCase):
    """Verify strict causality and future-mutation invariance up to as_of_ts_ms."""

    def test_check_zero_leakage_catches_poisoned_prefix(self) -> None:
        self.assertTrue(validation.check_zero_leakage({"s": [1, 2, 3, 4]}, {"s": [1, 2, 99, 100]}, cutoff_index=1))
        self.assertFalse(validation.check_zero_leakage({"signal_100": 1.0}, {"signal_100": 2.0}, cutoff_index=100))

    def test_tournament_pit_store_future_mutation_bit_identical(self) -> None:
        regimes_fx = json.loads((FIXTURES_DIR / "hl_market_regimes.json").read_text(encoding="utf-8"))
        meta_fx = json.loads((FIXTURES_DIR / "hl_meta_universe.json").read_text(encoding="utf-8"))
        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0])
        t_cut = int(regimes_fx["candles"]["ETH"][299]["T"]) + 1

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            s_clean = PitStore(td_p / "clean.sqlite")
            s_mut = PitStore(td_p / "mut.sqlite")

            for store in (s_clean, s_mut):
                c_rows = []
                f_rows = []
                for coin in ("BTC", "ETH", "SOL", "XRP"):
                    for c, f in zip(regimes_fx["candles"][coin], regimes_fx["funding_history"][coin]):
                        bc = int(c["T"]) + 1
                        c_rows.append(
                            {
                                "interval": "1h",
                                "coin": coin,
                                "t": int(c["t"]),
                                "T": int(c["T"]),
                                "o": c["o"],
                                "h": c["h"],
                                "l": c["l"],
                                "c": c["c"],
                                "v": c["v"],
                                "n": 100,
                                "bar_close_ts_ms": bc,
                                "event_ts_ms": bc,
                                "receipt_ts_ms": bc + 25,
                            }
                        )
                        f_rows.append(
                            {
                                "coin": coin,
                                "time": int(f["time"]),
                                "fundingRate": f["fundingRate"],
                                "premium": f.get("premium", "0.0"),
                                "event_ts_ms": int(f["time"]),
                                "receipt_ts_ms": int(f["time"]) + 25,
                            }
                        )
                s_clean.upsert_candles(c_rows) if store is s_clean else s_mut.upsert_candles(c_rows)
                store.upsert_funding_history(f_rows)

            fut_t = t_cut + 3_600_000
            s_mut.upsert_candles(
                [
                    {
                        "interval": "1h",
                        "coin": "ETH",
                        "t": fut_t,
                        "T": fut_t + 3_599_999,
                        "o": "99999.0",
                        "h": "99999.0",
                        "l": "99999.0",
                        "c": "99999.0",
                        "v": "99999999.0",
                        "n": 1000,
                        "bar_close_ts_ms": fut_t + 3_600_000,
                        "event_ts_ms": fut_t + 3_600_000,
                        "receipt_ts_ms": fut_t + 3_600_025,
                    }
                ]
            )

            rep_clean = tournament.run_tournament(s_clean, specs=specs, as_of_ts_ms=t_cut, seed=42)
            rep_mut = tournament.run_tournament(s_mut, specs=specs, as_of_ts_ms=t_cut, seed=42)
            self.assertEqual(rep_clean.pre_holdout_criteria_hash, rep_mut.pre_holdout_criteria_hash)
            self.assertEqual(rep_clean.sleeve_metrics, rep_mut.sleeve_metrics)
            self.assertEqual(rep_clean.spa_pvalue, rep_mut.spa_pvalue)
            self.assertEqual(rep_clean.pbo, rep_mut.pbo)
            self.assertEqual(rep_clean.retained_sleeves, rep_mut.retained_sleeves)


class TestTournamentIntegrationAndGateDiscrimination(unittest.TestCase):
    """Verify cointegrated vs spurious tournament discrimination, CLI, and live PIT read-only smoke."""

    def test_coint_passes_and_spurious_fails_honestly(self) -> None:
        coint_panel, specs, fees = _load_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 0, 539)
        rep_coint = tournament.run_tournament(panel=coint_panel, specs=specs, fee_schedule=fees, seed=42)
        self.assertTrue(rep_coint.holdout_passed)
        self.assertGreaterEqual(len(rep_coint.retained_sleeves), 1)
        self.assertGreaterEqual(len(rep_coint.sleeve_metrics), 17)

        spur_panel, _, _ = _load_fixture_panel(("SPUR1", "SPUR2"), 0, 539)
        rep_spur = tournament.run_tournament(panel=spur_panel, specs=specs, fee_schedule=fees, seed=42)
        self.assertFalse(rep_spur.holdout_passed)
        self.assertEqual(rep_spur.retained_sleeves, ())

    def test_cli_dry_run_and_isolated_output(self) -> None:
        cli_path = REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_tournament.py"
        dry = subprocess.run(
            [sys.executable, str(cli_path), "--dry-run"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(dry.returncode, 0, msg=dry.stderr)
        dry_json = json.loads(dry.stdout)
        self.assertTrue(dry_json["dry_run"])
        self.assertEqual(len(dry_json["pre_holdout_criteria_hash"]), 64)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_json = td_p / "out.json"
            out_md = td_p / "report.md"
            env = {"PATH": "", **dict(**__import__("os").environ)}
            env["HL_RV_DATA_DIR"] = str(td_p / "empty_data")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(cli_path),
                    "--output-json",
                    str(out_json),
                    "--output-report",
                    str(out_md),
                ],
                cwd=str(td_p),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertIn(payload["pre_holdout_criteria_hash"], out_md.read_text(encoding="utf-8"))

    def test_live_pit_readonly_bounded_smoke(self) -> None:
        if not LIVE_PIT_DB.is_file():
            self.skipTest("data/hyperliquid_rv/pit_store.sqlite absent")
        with tempfile.TemporaryDirectory() as td:
            ro_copy = Path(td) / "pit_copy.sqlite"
            shutil.copy2(LIVE_PIT_DB, ro_copy)
            store = PitStore(ro_copy)
            rep = tournament.run_tournament(
                store,
                interval="1h",
                lookback_bars=320,
                max_coins=8,
                max_pairs=3,
                seed=42,
            )
            self.assertIsInstance(rep, validation.ValidationReport)
            self.assertEqual(len(rep.pre_holdout_criteria_hash), 64)
            self.assertEqual(len(rep.sleeve_metrics), 17)
            self.assertTrue(0.0 <= rep.pbo <= 1.0)
            self.assertTrue(0.0 <= rep.spa_pvalue <= 1.0)


class TestM2CAstPurityAndPermissionGate(unittest.TestCase):
    """Verify pure Python 3.12 stdlib AST purity and Zero-Trust PermissionGate compliance."""

    FORBIDDEN_IMPORTS = {
        "numpy",
        "scipy",
        "pandas",
        "statsmodels",
        "sklearn",
        "catboost",
        "hmmlearn",
        "fcntl",
        "tests.numpy",
    }

    def test_ast_pure_stdlib_imports(self) -> None:
        targets = [
            REPO_ROOT / "src" / "hyperliquid_rv" / "research" / "validation.py",
            REPO_ROOT / "src" / "hyperliquid_rv" / "research" / "tournament.py",
            REPO_ROOT / "src" / "hyperliquid_rv" / "research" / "__init__.py",
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_tournament.py",
            Path(__file__).resolve(),
        ]
        for path in targets:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, self.FORBIDDEN_IMPORTS, msg=f"{path}: {alias.name}")
                        self.assertNotIn(alias.name, self.FORBIDDEN_IMPORTS, msg=f"{path}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, self.FORBIDDEN_IMPORTS, msg=f"{path}: {node.module}")
                    self.assertNotIn(node.module, self.FORBIDDEN_IMPORTS, msg=f"{path}: {node.module}")

    def test_permission_gate_on_m2c_files(self) -> None:
        gate = PermissionGate()
        rel_files = [
            "src/hyperliquid_rv/research/validation.py",
            "src/hyperliquid_rv/research/tournament.py",
            "src/hyperliquid_rv/research/__init__.py",
            "scripts/hyperliquid_rv/run_tournament.py",
            "tests/hyperliquid_rv/test_validation_and_leakage.py",
        ]
        doc_path = REPO_ROOT / "docs" / "hyperliquid_rv" / "TOURNAMENT_REPORT.md"
        if doc_path.is_file():
            rel_files.append("docs/hyperliquid_rv/TOURNAMENT_REPORT.md")
        diff_lines = []
        for rel in rel_files:
            for line in (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines():
                diff_lines.append("+" + line)
        ok, violations = gate.inspect_candidate_diff(rel_files, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
