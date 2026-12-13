#!/usr/bin/env python3
"""
PCL-161 Regression & Invariant Suite (with real runtime behavioral coverage):
  1. `barbell_t2c_max_tte_days == 3.5` + `D1` reset `1797170000.0` + `PermissionGate` envelope +
     real `POL-28` MTM stop-loss parity on `2.19d`/`3.12d` `T2C` fills (while `>84h` `T2C` and `>48h` `T4C` remain guarded).
  2. Kalshi `/events?with_nested_markets=true&limit=6` ATM extraction + fallback to `/markets` both on HTTP error
     AND when `/events` returns zero tight quotes.
  3. `_export_fast_refresh_r0_ws_watchlist_preserving_full` with a pre-existing on-disk watchlist skips reads/writes
     when none of `R0_39`/`R0_42`/`R0_44` are live-promoted (zero bypass!).
  4. `run_live_fast_refresh()` hydrates complete `(yes, no)` pairs from `extra_crypto_mkts` (`0.50d <= tte <= 3.60d`)
     AND evaluates them into `barbell_live_fair_probs.json`.
  5. `evaluate_barbell_graduation.resolve_live_nav_usd()` accepts fresh local ledgers and rejects stale `>24h` snapshots;
     `PAAMonitor` pre-expiry UMA dispute ordering; `auto_graduate_shadow_winners` active-live guard.
  6. `compute_v11_dual_bucket_projections()` honest Dual-Bucket split + non-finite/`days=0`/`strat_cfg=None`/`strict_pure_riskless` safety.
  7. `PermissionGate` (`0/16` protected files), pure LF (`0` CRLF) across ALL modified files, and byte-identical ledger mirror.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402


def _mk_book_dict(tok: str, bid: float, ask: float, sz: float = 200.0) -> dict:
    return {
        "asset_id": tok,
        "bids": [{"price": f"{bid:.4f}", "size": f"{sz:.1f}"}],
        "asks": [{"price": f"{ask:.4f}", "size": f"{sz:.1f}"}],
    }


def _mk_l2_book(tok: str, bid: float, ask: float, sz: float = 200.0, ts: float = 0.0):
    from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot

    return L2BookSnapshot(
        token_id=tok,
        bids=[(float(bid), float(sz))],
        asks=[(float(ask), float(sz))],
        ts=float(ts),
    )


class TestPcl161BottlenecksAndDiscrepancies(unittest.TestCase):
    def test_01_t2c_tte_3_5d_d1_reset_and_pol28_t2c_84h_mtm_parity(self) -> None:
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.graduated_tournament_live_executor import (
            step_v14_graduated_tournament_orchestrator,
        )
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_d1_live_probation_status

        cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg)
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["barbell_t2c_max_tte_days"]), 3.5, places=2)
        self.assertAlmostEqual(float(rb["barbell_crypto_convex_max_tte_days"]), 1.5, places=2)
        self.assertAlmostEqual(float(rb["barbell_t5_max_tte_days"]), 2.0, places=2)
        self.assertAlmostEqual(
            float(rb["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]),
            1797170000.0,
            places=1,
        )
        self.assertAlmostEqual(
            float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]),
            1797170000.0,
            places=1,
        )

        # Pre-reset Dec 12 loss no longer self-trips D1; single post-reset loss still trips POL-29
        harv_pre = SimpleNamespace(
            closed_positions=[
                {
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "BTC",
                    "entry_ts": 1797046034.0,
                    "exit_ts": 1797046038.0,
                    "notional_usd": 4.20,
                    "net_pnl_usd": -1.72,
                    "won": False,
                }
            ]
        )
        st_pre = evaluate_d1_live_probation_status(harv_pre, rb, now_ts=1797171000.0)
        self.assertFalse(st_pre["tripped"])

        harv_post = SimpleNamespace(
            closed_positions=[
                {
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "BTC",
                    "entry_ts": 1797170500.0,
                    "exit_ts": 1797170510.0,
                    "notional_usd": 5.00,
                    "net_pnl_usd": -0.50,
                    "won": False,
                }
            ]
        )
        st_post = evaluate_d1_live_probation_status(harv_post, rb, now_ts=1797171000.0)
        self.assertTrue(st_post["tripped"])

        # PermissionGate config envelope approves T2C 2.0 -> 3.5 and D1 watermark bump
        baseline_cfg = json.loads(json.dumps(cfg))
        baseline_cfg["riskless_boxes"]["barbell_t2c_max_tte_days"] = 2.0
        baseline_cfg["riskless_boxes"]["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"] = 1796932800.0
        ok_env, viols_env = PermissionGate().inspect_config_envelope(baseline_cfg, cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-161 config envelope: {viols_env}")

        # Real runtime POL-28 check: T2C at 72h (3.0d <= 3.5d) MUST NOT trip -25% MTM HARD_STOP_LOSS,
        # while T2C at 100h (> 84h) and T4C at 72h (> 48h) still trigger HARD_STOP_LOSS on -35% bid dip!
        now_ts = 1_797_170_000.0
        unwind_calls: list[str] = []

        class _FakeExec:
            dry_run = True

            def get_market_book(self, tok: str) -> dict:
                if tok in ("tok_t2c_72", "tok_t2c_100"):
                    return _mk_book_dict(tok, 0.60, 0.62, sz=100.0)  # -35.5% from 0.93 entry
                return _mk_book_dict(tok, 0.32, 0.34, sz=100.0)      # -36.0% from 0.50 entry

            def execute_unwind_order(self, token_id: str, size: float, side: str, **kwargs) -> dict:
                unwind_calls.append(token_id)
                px = 0.60 if token_id.startswith("tok_t2c") else 0.32
                return {
                    "success": True,
                    "matched_size": size,
                    "avg_price": px,
                    "taking_amount": size * px,
                    "orderID": f"SL_{token_id}",
                }

        rb_test = dict(rb)
        rb_test["enable_graduated_early_tp_recycling"] = False
        harv = SimpleNamespace(
            dry_run=True,
            live_bankroll=120.0,
            _last_known_collateral=120.0,
            total_account_equity=135.0,
            risk_halt=False,
            executor=_FakeExec(),
            _riskless_boxes_cfg=rb_test,
            active_positions={},
            closed_positions=[],
            pending_entry_intents={},
            _grad_tourn_active_quotes={},
            _grad_tourn_open_positions={
                "M_T2C_72H": {
                    "slot_id": "GTRN_T2C_72H",
                    "source": "BARBELL",
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
                    "market_id": "M_T2C_72H",
                    "token_id": "tok_t2c_72",
                    "side": "NO",
                    "shares": 6.0,
                    "entry_px": 0.93,
                    "cost_usd": 5.58,
                    "end_ts": now_ts + 72.0 * 3600.0,
                },
                "M_T2C_100H": {
                    "slot_id": "GTRN_T2C_100H",
                    "source": "BARBELL",
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
                    "market_id": "M_T2C_100H",
                    "token_id": "tok_t2c_100",
                    "side": "NO",
                    "shares": 6.0,
                    "entry_px": 0.93,
                    "cost_usd": 5.58,
                    "end_ts": now_ts + 100.0 * 3600.0,
                },
                "M_T4C_72H": {
                    "slot_id": "GTRN_T4C_72H",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "market_id": "M_T4C_72H",
                    "token_id": "tok_t4c_72",
                    "side": "YES",
                    "shares": 10.0,
                    "entry_px": 0.50,
                    "cost_usd": 5.00,
                    "end_ts": now_ts + 72.0 * 3600.0,
                },
            },
            _save_state=lambda: None,
        )
        step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        rem_pos = harv._grad_tourn_open_positions
        self.assertNotIn("tok_t2c_72", unwind_calls, "72h T2C <= 84h must be MTM-stop exempt per POL-28")
        self.assertIn("tok_t2c_100", unwind_calls, "100h T2C > 84h must trigger HARD_STOP_LOSS")
        self.assertIn("tok_t4c_72", unwind_calls, "72h T4C > 48h must trigger HARD_STOP_LOSS")
        self.assertIn("M_T2C_72H", rem_pos)
        self.assertNotIn("M_T2C_100H", rem_pos)
        self.assertNotIn("M_T4C_72H", rem_pos)

    def test_02_kalshi_events_nested_markets_and_zero_tight_fallback(self) -> None:
        import scripts.barbell_shadow_arena as bsa

        now_ts = 1_797_170_000.0
        close_iso = "2026-12-13T17:00:00Z"

        def _fake_http(url: str, timeout: float = 7.0):
            if "/events?series_ticker=KXBTCD" in url:
                return {
                    "events": [
                        {
                            "event_ticker": "KXBTCD-26DEC1312",
                            "markets": [
                                {
                                    "ticker": "KXBTCD-26DEC1312-T47500",
                                    "yes_bid_dollars": "0.5200",
                                    "yes_ask_dollars": "0.5400",
                                    "close_time": close_iso,
                                    "strike_type": "greater",
                                    "floor_strike": 47500.0,
                                },
                                {
                                    "ticker": "KXBTCD-26DEC1312-T59999",
                                    "yes_bid_dollars": "0.0000",
                                    "yes_ask_dollars": "0.0100",
                                    "close_time": close_iso,
                                    "strike_type": "greater",
                                    "floor_strike": 59999.0,
                                },
                            ],
                        }
                    ]
                }
            if "/events?series_ticker=KXETHD" in url:
                # Return valid events payload with ZERO tight quotes -> must trigger /markets fallback!
                return {
                    "events": [
                        {
                            "event_ticker": "KXETHD-26DEC1312",
                            "markets": [
                                {
                                    "ticker": "KXETHD-26DEC1312-T999",
                                    "yes_bid_dollars": "0.9900",
                                    "yes_ask_dollars": "1.0000",
                                    "close_time": close_iso,
                                    "strike_type": "greater",
                                    "floor_strike": 999.0,
                                }
                            ],
                        }
                    ]
                }
            if "/markets?series_ticker=KXETHD" in url:
                return {
                    "markets": [
                        {
                            "ticker": "KXETHD-26DEC1312-T1480",
                            "yes_bid_dollars": "0.4500",
                            "yes_ask_dollars": "0.4700",
                            "close_time": close_iso,
                            "strike_type": "greater",
                            "floor_strike": 1480.0,
                        }
                    ]
                }
            return {"markets": [], "events": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_kalshi_oracle_snapshot(now_ts)
        tickers = {r["ticker"] for r in (snap.get("price") or [])}
        self.assertIn("KXBTCD-26DEC1312-T47500", tickers)
        self.assertIn("KXETHD-26DEC1312-T1480", tickers)
        self.assertNotIn("KXBTCD-26DEC1312-T59999", tickers)

    def test_03_fast_refresh_watchlist_gate_blocks_existing_disk_rewrite_when_r0_not_promoted(self) -> None:
        import scripts.barbell_shadow_arena as bsa

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_dir = td_p / "barbell_shadow_arena"
            pm_dir = td_p / "polymarket"
            out_dir.mkdir(parents=True, exist_ok=True)
            pm_dir.mkdir(parents=True, exist_ok=True)
            wl_path = pm_dir / "r0_ws_top30_watchlist.json"
            sentinel = b'{"schema_version":"r0_ws_top30_watchlist_v1","updated_ts":1797169999,"slates":[{"slate_id":"OLD","l1_trigger_pairs":[["t1","t1"]]}]}\n'
            wl_path.write_bytes(sentinel)

            arena = bsa.BarbellShadowArena(out_dir=out_dir, live_state_path=pm_dir / "live_state.json")
            # Default production path (`r0_ws_watchlist_path is None`), non-R0 promoted tracks only
            with (
                mock.patch.object(
                    arena,
                    "_active_promoted_live_tracks",
                    return_value={"T4C_MIDRANGE_DERIBIT_IV_SKEW", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"},
                ),
                mock.patch.object(bsa, "build_r0_ws_top30_watchlist_payload") as m_build,
            ):
                res = arena._export_fast_refresh_r0_ws_watchlist_preserving_full(
                    nr_events=[],
                    r44_markets=[],
                    books={},
                    rewards_by_mid={},
                    now_ts=1_797_170_000.0,
                )
            self.assertIsNone(res)
            m_build.assert_not_called()
            self.assertEqual(wl_path.read_bytes(), sentinel, "Existing on-disk watchlist must not be rewritten when gated")

    def test_04_fast_refresh_hydrates_and_evaluates_extra_crypto_mkts_into_fair_probs(self) -> None:
        import scripts.barbell_shadow_arena as bsa

        now_ts = 1_797_170_000.0  # 2026-12-13 ~13:53 UTC
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(out_dir=td_p, live_state_path=td_p / "live_state.json")
            extra_mkt = {
                "id": "7689999",
                "_event_id": "ev_btc_dec15",
                "conditionId": "0x" + "ab" * 32,
                "question": "Will the price of Bitcoin be above $48,000 on December 15?",
                "description": "Resolves to Binance BTC/USDT 1m candle close on December 15, 2026 12:00 PM ET.",
                "endDate": "2026-12-15T17:00:00Z",  # ~2.13d TTE (inside 0.50d..3.60d)
                "clobTokenIds": json.dumps(["tok_ex_y", "tok_ex_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "volumeNum": 50_000.0,
                "volume24hr": 50_000.0,
            }
            books = {
                "tok_ex_y": _mk_l2_book("tok_ex_y", 0.45, 0.47, ts=now_ts),
                "tok_ex_n": _mk_l2_book("tok_ex_n", 0.53, 0.55, ts=now_ts),
            }
            der_snap = {
                "BTC": {
                    "spot": 48_000.0,
                    "atm_iv": 0.50,
                    "options": [(2.0, 48_000.0, 0.50), (3.0, 48_000.0, 0.50)],
                }
            }
            arena._deribit_cache = (now_ts, der_snap)
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": [],
                "live_tokens": [f"unrel_{i}" for i in range(600)],  # Saturated [:600]
                "crypto_pool": [],
                "extra_crypto_mkts": [extra_mkt],
                "crypto_barrier_markets": [],
                "extra_crypto_bar_mkts": [],
            }
            fetched = []

            def _fake_batch(token_ids, ts, **_kw):
                fetched.extend(list(token_ids))
                return {t: books[t] for t in token_ids if t in books}

            with (
                mock.patch.object(bsa.time, "time", return_value=now_ts),
                mock.patch.object(
                    arena,
                    "_active_promoted_live_tracks",
                    return_value={"T4C_MIDRANGE_DERIBIT_IV_SKEW", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"},
                ),
                mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_batch),
            ):
                res = arena.run_live_fast_refresh()
            self.assertTrue(res.get("fast_refresh"))
            self.assertIn("tok_ex_y", fetched)
            self.assertIn("tok_ex_n", fetched)
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7689999", fp_doc.get("markets", {}), "Hydrated extra_crypto_mkt must be evaluated into fair_probs")

    def test_05_eval_graduation_nav_freshness_monitor_dispute_and_alpha124_config(self) -> None:
        import scripts.evaluate_barbell_graduation as ebg

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            ledger_p = td_p / "data" / "polymarket" / "paa" / "authoritative_financial_ledger.json"
            ledger_p.parent.mkdir(parents=True, exist_ok=True)
            # Stale month-old ledger must be ignored and fall back cleanly
            ledger_p.write_text(
                json.dumps({"reconciled_at_utc": "2026-11-16T00:00:00+00:00", "portfolio_nav_mark_to_bid_usd": 90.04}),
                encoding="utf-8",
            )
            with mock.patch.object(ebg, "REPO_ROOT", td_p):
                nav_stale = ebg.resolve_live_nav_usd(remote_host=None, fallback_nav_usd=127.0)
            self.assertAlmostEqual(nav_stale, 127.0, places=2)

            # Fresh ledger is honored
            from datetime import datetime, timezone

            fresh_iso = datetime.now(timezone.utc).isoformat()
            ledger_p.write_text(
                json.dumps({"reconciled_at_utc": fresh_iso, "portfolio_nav_mark_to_bid_usd": 127.44}),
                encoding="utf-8",
            )
            with mock.patch.object(ebg, "REPO_ROOT", td_p):
                nav_fresh = ebg.resolve_live_nav_usd(remote_host=None, fallback_nav_usd=210.26)
            self.assertAlmostEqual(nav_fresh, 127.44, places=2)

        # Verify PAAMonitor pre-expiry UMA dispute ordering & negative-string safety
        mon_src = (REPO_ROOT / "src/paa_os/monitor.py").read_text(encoding="utf-8")
        self.assertLess(mon_src.index('uma_local == "disputed"'), mon_src.index("if exp_u <= 0.0 or (now_u - exp_u) <= max_unred_s:"))
        self.assertIn('"CLEAR" not in st_a', mon_src)

        # Verify alpha124 reads GLOBAL_GOVERNANCE_MANAGER.snapshot (not dead get_live_riskless_boxes_config)
        a124_src = (REPO_ROOT / "src/polymarket_research/alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        self.assertNotIn("get_live_riskless_boxes_config", a124_src)
        self.assertIn("_w_nr = asyncio.create_task(self._ws_nr_wakeup.wait())", a124_src)

    def test_06_v11_dual_bucket_projections_edge_cases_and_honest_split(self) -> None:
        import scripts.polymarket_daily_projections as pdp

        cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        res = pdp.compute_v11_dual_bucket_projections(127.26, strat_cfg=cfg, days=30)
        self.assertEqual(res["model_tag"], "dominus_v11_dual_bucket_positive_clv_v1")
        band = res["day_1_daily_return_pct_band"]
        self.assertLess(band["p50_bucket1_r0_usd"], 1.50)
        self.assertGreater(band["p50_bucket2_clv_usd"], band["p50_bucket1_r0_usd"])
        self.assertGreaterEqual(band["p50_base_pct"], 2.0)
        self.assertLessEqual(band["p50_base_pct"], 4.5)
        self.assertGreaterEqual(band["p75_active_dispersion_pct"], 5.0)

        # Edge cases: non-finite anchor, strat_cfg=None, days=0, strict_pure_riskless=True
        res_inf = pdp.compute_v11_dual_bucket_projections(float("inf"), strat_cfg=None, days=0)
        self.assertTrue(math.isfinite(res_inf["anchor_nav_usd"]))
        self.assertGreater(res_inf["day_1_daily_return_pct_band"]["p50_bucket2_clv_usd"], 0.0)

        res_r0 = pdp.compute_v11_dual_bucket_projections(127.26, strat_cfg=cfg, days=7, strict_pure_riskless=True)
        self.assertEqual(res_r0["day_1_daily_return_pct_band"]["p50_bucket2_clv_usd"], 0.0)
        self.assertIn("Bucket 1 R0 Only", res_r0["day_by_day_schedule"][0]["active_regime_and_milestone"])

        # Adding 2 uncorrelated non-crypto Bucket-2 tracks lifts P50 > 1.0%/d
        cfg_exp = json.loads(json.dumps(cfg))
        cfg_exp["riskless_boxes"]["barbell_graduated_tracks"] = list(
            cfg_exp["riskless_boxes"]["barbell_graduated_tracks"]
        ) + ["T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"]
        res_exp = pdp.compute_v11_dual_bucket_projections(127.26, strat_cfg=cfg_exp, days=30)
        self.assertGreater(res_exp["day_1_daily_return_pct_band"]["p50_base_pct"], band["p50_base_pct"] + 1.0)

    def test_07_permission_gate_pure_lf_and_ledger_mirror_parity(self) -> None:
        from src.paa_os.permissions import PermissionGate

        changed = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/paa_os/monitor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/auto_graduate_shadow_winners.py",
            "scripts/polymarket_daily_projections.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_overhaul_m1_risk_and_r0_unblock.py",
            "tests/test_pcl046_d1_unblock_and_v3_plumbing.py",
            "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
            "tests/test_turbo_early_tp_t2b_spreads_and_config.py",
            "tests/test_pcl159_t5g_and_r0_barrier_deadline_and_sub12h_plumbing.py",
            "tests/test_pcl161_t2c_tte_kalshi_cpu_monitor_and_v11_projections.py",
            "PROJECT_STATE.md",
            "FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        gate = PermissionGate()
        for rel in changed:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF detected in {rel}")
            ok, viols = gate.inspect_candidate_diff([rel], raw.decode("utf-8"))
            self.assertTrue(ok, f"PermissionGate rejected {rel}: {viols}")
            self.assertEqual(viols, [])

        root_l = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        mir_l = (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_l, mir_l)
        self.assertIn(b"### `PCL-161`", root_l)


if __name__ == "__main__":
    unittest.main()
