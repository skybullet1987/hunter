#!/usr/bin/env python3
"""
PCL-169 Regression Suite:
  1. `POL-28` short-TTE exemption covers `_cond_tte_sl` (`<= 48h`, `84h` on `T2C`), stopping
     blind `+EV` bid-dumps on `< 4h` Bucket-2 positions (live casualty `GTRN_7787402_1797206772`
     & `13:00 UTC` risk positions `GTRN_7660121` / `GTRN_7660123`), while honoring `T2C <= 84h`.
  2. Unexempted `_cond_tte_sl` (`barbell_disable_mtm_stop_loss_short_tte_hours=0.0`)
     checks `p_curr < (cur_bid - taker_fee_ps - 0.02 - 1e-9)` — NEVER dumping when `p_curr >= cur_bid`.
  3. `_resolve_inmemory_taker_unwind_fee_params` uses deterministic precedence (`pos` explicit rate
     -> `pos["fee_type"]` incl. `"zero_fees"` -> `peek_cached_fee_params`, ignoring 1000-bps `0.10`
     placeholder and `0` network calls), `PolymarketLiveExecutor.prewarm_token_market_cache` populates
     `fee_rate_bps` when `fee_rate` is passed without `fee_rate_bps`, `BarbellShadowArena` preserves
     `fee_type` + `taker_fee_rate` on `T2C`/`T5G` maker signals while keeping `fee_rate=0.0`, and
     Phase-3 maker quotes/fills preserve `fee_type` + `taker_fee_rate_applied` with `fee_rate_applied=0.0`.
  4. `HARD_STOP_LOSS` handles `partial=True` fills (prorating partial fees), `outcome_unknown=True`
     (`SALVAGE_DELAYED_PENDING`), 60s inventory-reconcile backoff vs 3s empty-book backoff, and
     persists `end_ts` in `closed_positions`.
  5. `audit_losing_trades.classify_losing_trade_forensics` flags post-`PCL-153` short-TTE
     `HARD_STOP_LOSS` (via `track_id` or `strategy_id="BARBELL_T2C_DERIBIT_IV"` and optional
     `barbell_signals` `end_ts` backfill) as `PLUMBING_0_PARAM` while excluding `R0`/pre-`PCL-153`/unexempt.
"""

from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import audit_losing_trades as alt
from src.polymarket_research.graduated_tournament_live_executor import (
    _resolve_inmemory_taker_unwind_fee_params,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.market_math_and_ticks import compute_v2_taker_fee_per_share


def _build_harv(*, now_ts: float, rb_override: dict | None = None, bankroll: float = 125.0, dry_run: bool = True):
    disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    if rb_override:
        disk_cfg["riskless_boxes"].update(rb_override)
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)

    class _StubEx:
        def __init__(self) -> None:
            self.dry_run = bool(dry_run)
            self.unwind_calls: list = []
            self.maker_posts: list = []
            self.cached_fees: dict = {}
            self.market_books: dict = {}
            self.order_statuses: dict = {}
            self.fill_summaries: dict = {}
            self.cancel_results: dict = {}
            self.order_versions: dict = {}
            self.unwind_result_fn = lambda kw: {
                "success": True,
                "matched_size": float(kw["size"]),
                "avg_price": float(kw["min_price"]) + 0.01,
            }

        def get_market_fee_params(self, cid, tok):
            raise AssertionError("Phase-1 must NEVER invoke synchronous HTTP get_market_fee_params")

        def peek_cached_fee_params(self, cid, tok):
            return self.cached_fees.get(tok) or self.cached_fees.get(cid) or self.cached_fees.get((cid, tok))

        def get_market_book(self, tok):
            bk = self.market_books.get(tok)
            return dict(bk) if isinstance(bk, dict) else bk

        def get_best_prices(self, tok):
            bk = self.market_books.get(tok) or {}
            bids = bk.get("bids") or []
            asks = bk.get("asks") or []
            bb = float(bids[0]["price"]) if bids else 0.0
            ba = float(asks[0]["price"]) if asks else 1.0
            return (bb, ba)

        def get_token_order_version(self, tok):
            return int(self.order_versions.get(tok, 2))

        def set_token_order_version(self, tok, ver, verified=False):
            self.order_versions[tok] = int(ver)
            return int(ver)

        def execute_unwind_order(self, **kw):
            self.unwind_calls.append(kw)
            return self.unwind_result_fn(kw)

        def post_maker_entry_order(self, **kw):
            self.maker_posts.append(kw)
            oid = f"OID_M_{len(self.maker_posts)}"
            sh = float(
                kw.get(
                    "size",
                    kw.get(
                        "shares",
                        round(float(kw.get("notional_usd", 5.0)) / max(0.01, float(kw.get("price", 0.5))), 4),
                    ),
                )
            )
            self.order_statuses[oid] = {"status": "MATCHED", "matched": round(sh, 4), "size": round(sh, 4)}
            self.fill_summaries[oid] = {
                "status": "MATCHED",
                "matched": round(sh, 4),
                "avg_price": float(kw["price"]),
                "fee_usd": 0.0,
            }
            return {"success": True, "orderID": oid, "price": kw["price"], "shares": sh}

        def get_order_status(self, oid):
            return dict(self.order_statuses.get(oid, {"status": "LIVE", "matched": 0.0}))

        def get_order_fill_summary(self, oid):
            return dict(self.fill_summaries.get(oid, {}))

        def cancel_order(self, oid):
            return dict(self.cancel_results.get(oid, {"is_canceled": True, "matched": 0.0}))

    ex = _StubEx()
    harv = types.SimpleNamespace(
        dry_run=bool(dry_run),
        executor=ex,
        holistic_config=merged,
        _riskless_boxes_cfg=dict(merged["riskless_boxes"]),
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        total_account_equity=bankroll,
        risk_halt=False,
        active_positions={},
        pending_entry_intents={},
        open_orders={},
        closed_positions=[],
        market_catalog={},
        book_snapshots={},
        _quote_tokens_by_market={},
        _cached_token_map={},
        _graduated_tournament_state={},
        _save_state=lambda: None,
    )
    return harv, ex


class TestPCL169Pol28TteStopLossParityAndAudit(unittest.TestCase):
    def test_01_pol28_short_tte_exemption_blocks_cond_tte_sl_and_dd_sl(self) -> None:
        now = 1797210003.0
        harv, ex = _build_harv(
            now_ts=now,
            rb_override={
                "single_leg_post_clinch_only_mode": False,
                "enable_barbell_graduated_live": True,
                "barbell_disable_mtm_stop_loss_short_tte_hours": 48.0,
            },
        )
        ex.market_books["tok_t5g"] = {
            "bids": [{"price": "0.17", "size": "50.0"}],
            "asks": [{"price": "0.23", "size": "50.0"}],
            "tick_size": "0.01",
            "_ws_ts": now - 0.1,
        }
        ex.market_books["tok_t4c"] = {
            "bids": [{"price": "0.24", "size": "500.0"}],
            "asks": [{"price": "0.26", "size": "500.0"}],
            "tick_size": "0.01",
            "_ws_ts": now - 0.1,
        }
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            b_sig = tdp / "barbell.jsonl"
            d_sig = tdp / "dir.jsonl"
            fp_path = tdp / "fair_probs.json"
            b_sig.write_text("", encoding="utf-8")
            d_sig.write_text("", encoding="utf-8")
            fp_path.write_text(
                json.dumps(
                    {
                        "updated_ts": now,
                        "markets": {
                            "7787402": {"p_yes": 0.175, "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "ts": now},
                            "7660123": {"p_yes": 0.2448, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "ts": now},
                        },
                    }
                ),
                encoding="utf-8",
            )
            harv.__dict__["_grad_tourn_open_positions"] = {
                "7787402": {
                    "market_id": "7787402",
                    "condition_id": "0x7787402",
                    "source": "BARBELL",
                    "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "live_sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "side": "YES",
                    "token_id": "tok_t5g",
                    "shares": 9.0,
                    "entry_px": 0.33,
                    "cost_usd": 2.97,
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "fee_type": "crypto_fees_v2",
                    "end_ts": now + 4.0 * 3600.0,
                    "entry_ts": now - 3200.0,
                },
                "7660123": {
                    "market_id": "7660123",
                    "condition_id": "0x7660123",
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "side": "YES",
                    "token_id": "tok_t4c",
                    "shares": 5.0,
                    "entry_px": 0.32,
                    "cost_usd": 1.60,
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "fee_type": "crypto_fees_v2",
                    "end_ts": now + 4.0 * 3600.0,
                    "entry_ts": now - 10800.0,
                },
                "7660148": {
                    "market_id": "7660148",
                    "condition_id": "0x7660148",
                    "source": "BARBELL",
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
                    "side": "YES",
                    "token_id": "tok_t4c",
                    "shares": 5.0,
                    "entry_px": 0.80,
                    "cost_usd": 4.00,
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "end_ts": now + 72.0 * 3600.0,
                    "entry_ts": now - 10800.0,
                },
            }
            harv.__dict__["_grad_tourn_active_quotes"] = {}
            harv.__dict__["_grad_tourn_hydrated"] = True
            res = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now,
                barbell_signals_path=b_sig,
                directional_signals_path=d_sig,
                fair_probs_path=fp_path,
                meta_fetcher=lambda _mid: None,
            )
            acts = [a["action"] for a in res["actions"]]
            self.assertNotIn("HARD_STOP_LOSS_TRIGGERED", acts)
            self.assertEqual(ex.unwind_calls, [])
            self.assertEqual(set(harv.__dict__["_grad_tourn_open_positions"].keys()), {"7787402", "7660123", "7660148"})

    def test_02_unexempted_cond_tte_sl_never_dumps_positive_ev_and_uses_taker_fee(self) -> None:
        now = 1797210003.0
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            b_sig = tdp / "barbell.jsonl"
            d_sig = tdp / "dir.jsonl"
            fp_path = tdp / "fair_probs.json"
            b_sig.write_text("", encoding="utf-8")
            d_sig.write_text("", encoding="utf-8")

            def _run_case(p_curr_yes: float) -> tuple[dict, object, object]:
                harv, ex = _build_harv(
                    now_ts=now,
                    rb_override={
                        "single_leg_post_clinch_only_mode": False,
                        "enable_barbell_graduated_live": True,
                        "barbell_disable_mtm_stop_loss_short_tte_hours": 0.0,
                        "graduated_enable_early_tp": False,
                        "graduated_hard_stop_loss_max_drawdown_pct": 0.50,
                    },
                )
                ex.market_books["tok_tte"] = {
                    "bids": [{"price": "0.45", "size": "50.0"}],
                    "asks": [{"price": "0.47", "size": "50.0"}],
                    "tick_size": "0.01",
                    "_ws_ts": now - 0.1,
                }
                fp_path.write_text(
                    json.dumps(
                        {
                            "updated_ts": now,
                            "markets": {"8001": {"p_yes": p_curr_yes, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "ts": now}},
                        }
                    ),
                    encoding="utf-8",
                )
                harv.__dict__["_grad_tourn_open_positions"] = {
                    "8001": {
                        "market_id": "8001",
                        "condition_id": "0x8001",
                        "source": "BARBELL",
                        "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                        "side": "YES",
                        "token_id": "tok_tte",
                        "shares": 10.0,
                        "entry_px": 0.50,
                        "cost_usd": 5.00,
                        "fee_rate_applied": 0.0,
                        "fee_exponent_applied": 1.0,
                        "fee_type": "crypto_fees_v2",
                        "end_ts": now + 3.0 * 3600.0,
                        "entry_ts": now - 1000.0,
                    }
                }
                harv.__dict__["_grad_tourn_active_quotes"] = {}
                harv.__dict__["_grad_tourn_hydrated"] = True
                res = step_v14_graduated_tournament_orchestrator(
                    harv,
                    now_ts=now,
                    barbell_signals_path=b_sig,
                    directional_signals_path=d_sig,
                    fair_probs_path=fp_path,
                    meta_fetcher=lambda _mid: None,
                )
                return res, harv, ex

            # p_curr = 0.46 > bid 0.45 (+EV to hold): old bug `< 0.45 + 0.02 = 0.47` dumped here!
            res_pos, harv_pos, ex_pos = _run_case(0.46)
            self.assertEqual(ex_pos.unwind_calls, [])
            self.assertIn("8001", harv_pos.__dict__["_grad_tourn_open_positions"])
            self.assertNotIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_pos["actions"]])

            # p_curr = 0.4285 is in (0.45 - 0.002475 - 0.02 = 0.427525, 0.43): net fee_ps protects threshold!
            res_edge, harv_edge, ex_edge = _run_case(0.4285)
            self.assertEqual(ex_edge.unwind_calls, [])
            self.assertIn("8001", harv_edge.__dict__["_grad_tourn_open_positions"])

            # p_curr = 0.41 < 0.427525 -> legitimate unexempted TTE decay stop-loss fires & bills crypto_fees_v2 fee!
            res_hit, harv_hit, ex_hit = _run_case(0.41)
            self.assertEqual(len(ex_hit.unwind_calls), 1)
            self.assertIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_hit["actions"]])
            cl = harv_hit.closed_positions[-1]
            self.assertEqual(cl["close_reason"], "GRAD_TOURN:HARD_STOP_LOSS")
            self.assertAlmostEqual(cl["end_ts"], now + 3.0 * 3600.0, places=2)
            expected_fee = 10.0 * compute_v2_taker_fee_per_share(0.45, 0.01, 1.0)
            self.assertAlmostEqual(cl["exit_fee_usd"], expected_fee, places=5)

    def test_03_inmemory_taker_fee_resolver_and_maker_fill_metadata_propagation(self) -> None:
        now = 1797210003.0
        harv, ex = _build_harv(
            now_ts=now,
            rb_override={
                "single_leg_post_clinch_only_mode": False,
                "enable_barbell_graduated_live": True,
                "barbell_enforce_maker_only_bucket2": True,
            },
        )
        # 1. Explicit taker_fee_rate_applied on maker position overrides stale dry_run 0.07 cache (0 HTTP calls)
        ex.cached_fees["tok_pref"] = (0.07, 1.0)
        ex.cached_fees["tok_1000"] = (0.10, 1.0)
        self.assertEqual(
            _resolve_inmemory_taker_unwind_fee_params(
                ex,
                {"token_id": "tok_pref", "fee_rate_applied": 0.0, "taker_fee_rate_applied": 0.01, "taker_fee_exponent_applied": 1.0},
            ),
            (0.01, 1.0),
        )
        # 2. Explicit zero_fees beats stale cache; canonical fee_type schedule resolves; 1000-bps 0.10 cache ignored
        self.assertEqual(
            _resolve_inmemory_taker_unwind_fee_params(ex, {"token_id": "tok_pref", "fee_rate_applied": 0.0, "fee_type": "zero_fees"}),
            (0.0, 1.0),
        )
        self.assertEqual(
            _resolve_inmemory_taker_unwind_fee_params(ex, {"fee_rate_applied": 0.0, "fee_type": "crypto_15_min"}),
            (0.25, 2.0),
        )
        self.assertEqual(_resolve_inmemory_taker_unwind_fee_params(ex, {"token_id": "tok_1000"}), (0.0, 1.0))
        # 3. Cached tuple and dict forms on ex.peek_cached_fee_params
        ex.cached_fees["tok_tup"] = (0.03, 1.0)
        ex.cached_fees["tok_dict"] = {"fee_rate": 0.05, "fee_exponent": 1.0}
        self.assertEqual(_resolve_inmemory_taker_unwind_fee_params(ex, {"token_id": "tok_tup"}), (0.03, 1.0))
        self.assertEqual(_resolve_inmemory_taker_unwind_fee_params(ex, {"token_id": "tok_dict"}), (0.05, 1.0))

        # 4. End-to-end maker quote using realistic Arena payload (fee_rate=0.0 + fee_type="crypto_fees_v2" + taker_fee_rate=0.01)
        ex.market_books["tok_mkr"] = {
            "bids": [{"price": "0.48", "size": "200.0"}],
            "asks": [{"price": "0.52", "size": "200.0"}],
            "tick_size": "0.01",
            "_ws_ts": now - 0.1,
        }
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            b_sig = tdp / "barbell.jsonl"
            d_sig = tdp / "dir.jsonl"
            d_sig.write_text("", encoding="utf-8")
            sig_obj = {
                "signal_id": "BB_T5G_9001",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": "9001",
                "condition_id": "0x9001",
                "event_id": "evt_9001",
                "cluster_id": "ETH:9001",
                "factor_key": "CRYPTO_ETH_UP",
                "question": "Will Ethereum dip to $1,450?",
                "side": "YES",
                "token_id": "tok_mkr",
                "p_side_model": 0.62,
                "limit_px": 0.49,
                "edge_bps": 1300.0,
                "kelly_fraction": 0.08,
                "execution_mode": "POST_ONLY_MAKER",
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "fee_type": "crypto_fees_v2",
                "taker_fee_rate": 0.01,
                "taker_fee_exponent": 1.0,
                "end_ts": now + 12.0 * 3600.0,
                "emitted_ts": now,
                "ts": now,
            }
            b_sig.write_text(json.dumps(sig_obj) + "\n", encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None
            )
            quotes_map = harv.__dict__["_grad_tourn_active_quotes"]
            self.assertIn("9001", quotes_map)
            q_rec = quotes_map["9001"]
            self.assertEqual(q_rec.get("fee_type"), "crypto_fees_v2")
            self.assertAlmostEqual(float(q_rec.get("taker_fee_rate_applied", 0.0)), 0.01, places=6)

            # Second tick converts MATCHED quote -> open position preserving fee_type + taker_fee_rate_applied
            step_v14_graduated_tournament_orchestrator(
                harv, now_ts=now + 1.0, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None
            )
            pos = harv.__dict__["_grad_tourn_open_positions"]["9001"]
            self.assertEqual(pos["fee_rate_applied"], 0.0)
            self.assertEqual(pos.get("fee_type"), "crypto_fees_v2")
            self.assertAlmostEqual(float(pos.get("taker_fee_rate_applied", 0.0)), 0.01, places=6)

    def test_04_failed_hard_stop_loss_sets_retry_backoff_and_end_ts_on_close(self) -> None:
        now = 1797210003.0
        harv, ex = _build_harv(
            now_ts=now,
            rb_override={
                "single_leg_post_clinch_only_mode": False,
                "enable_barbell_graduated_live": True,
                "barbell_disable_mtm_stop_loss_short_tte_hours": 0.0,
                "graduated_enable_early_tp": False,
                "graduated_hard_stop_loss_max_drawdown_pct": 0.25,
            },
        )
        ex.market_books["tok_sl"] = {
            "bids": [{"price": "0.30", "size": "100.0"}],
            "asks": [{"price": "0.33", "size": "100.0"}],
            "tick_size": "0.01",
            "_ws_ts": now - 0.1,
        }
        ex.unwind_result_fn = lambda _kw: {"success": False, "error": "400 no orders found"}
        end_ts_val = now + 72.0 * 3600.0
        harv.__dict__["_grad_tourn_open_positions"] = {
            "8002": {
                "market_id": "8002",
                "condition_id": "0x8002",
                "source": "BARBELL",
                "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "side": "YES",
                "token_id": "tok_sl",
                "shares": 10.0,
                "entry_px": 0.50,
                "cost_usd": 5.00,
                "fee_rate_applied": 0.0,
                "fee_exponent_applied": 1.0,
                "end_ts": end_ts_val,
                "entry_ts": now - 1000.0,
            }
        }
        harv.__dict__["_grad_tourn_active_quotes"] = {}
        harv.__dict__["_grad_tourn_hydrated"] = True
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            b_sig = tdp / "barbell.jsonl"
            d_sig = tdp / "dir.jsonl"
            b_sig.write_text("", encoding="utf-8")
            d_sig.write_text("", encoding="utf-8")

            step_v14_graduated_tournament_orchestrator(harv, now_ts=now, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None)
            self.assertEqual(len(ex.unwind_calls), 1)
            pos = harv.__dict__["_grad_tourn_open_positions"]["8002"]
            self.assertGreaterEqual(float(pos.get("_salvage_retry_after_ts", 0.0)), now + 2.9)

            # Within 3.0s backoff -> zero extra CLOB unwind spam
            ex.market_books["tok_sl"]["_ws_ts"] = now + 0.9
            step_v14_graduated_tournament_orchestrator(harv, now_ts=now + 1.0, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None)
            self.assertEqual(len(ex.unwind_calls), 1)

            # After 3.0s backoff -> partial FAK fill (`success=False, partial=True`) prorates partial fees cleanly
            ex.unwind_result_fn = lambda _kw: {"success": False, "partial": True, "matched_size": 4.0, "avg_price": 0.30, "fee_usd": 0.02}
            pos["fee_usd"] = 0.05
            pos["entry_fee_cash_usd"] = 0.05
            ex.market_books["tok_sl"]["_ws_ts"] = now + 3.9
            res_part = step_v14_graduated_tournament_orchestrator(harv, now_ts=now + 4.0, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None)
            self.assertEqual(len(ex.unwind_calls), 2)
            self.assertIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_part["actions"]])
            self.assertAlmostEqual(harv.closed_positions[-1]["fee_usd"], 0.04, places=5)
            self.assertAlmostEqual(pos["shares"], 6.0, places=4)
            self.assertAlmostEqual(pos["fee_usd"], 0.03, places=5)
            self.assertAlmostEqual(pos["orig_entry_shares"], 10.0, places=4)

            # Next tick: `outcome_unknown=True` enters fail-closed `SALVAGE_DELAYED_PENDING` without spamming further unwinds
            ex.unwind_result_fn = lambda _kw: {"success": False, "outcome_unknown": True, "orderID": "SL_UNK_1", "reservation_id": "RES_SL_1"}
            ex.market_books["tok_sl"]["_ws_ts"] = now + 5.9
            step_v14_graduated_tournament_orchestrator(harv, now_ts=now + 6.0, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None)
            self.assertEqual(len(ex.unwind_calls), 3)
            self.assertEqual(pos.get("exit_order_status"), "SALVAGE_DELAYED_PENDING")
            self.assertEqual(pos.get("exit_reservation_id"), "RES_SL_1")

            # Clear pending delayed state and finish remaining close to confirm end_ts persistence
            pos.pop("exit_order_id", None)
            pos.pop("exit_reservation_id", None)
            pos.pop("exit_order_status", None)
            ex.unwind_result_fn = lambda kw: {"success": True, "matched_size": float(kw["size"]), "avg_price": 0.30, "fee_usd": 0.0}
            ex.market_books["tok_sl"]["_ws_ts"] = now + 7.9
            res_ok = step_v14_graduated_tournament_orchestrator(harv, now_ts=now + 8.0, barbell_signals_path=b_sig, directional_signals_path=d_sig, meta_fetcher=lambda _mid: None)
            self.assertEqual(len(ex.unwind_calls), 4)
            self.assertIn("HARD_STOP_LOSS_TRIGGERED", [a["action"] for a in res_ok["actions"]])
            self.assertNotIn("8002", harv.__dict__["_grad_tourn_open_positions"])
            self.assertAlmostEqual(harv.closed_positions[-1]["end_ts"], end_ts_val, places=2)

    def test_05_audit_losing_trades_pol28_short_tte_stop_loss_classifier(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        # 1. Exact GTRN_7787402_1797206772 post-PCL-153 T5G 4h-TTE HARD_STOP_LOSS -> PLUMBING_0_PARAM
        rec_t5g_4h = {
            "trade_id": "GTRN_7787402_1797206772",
            "market_id": "7787402",
            "sleeve": "BARBELL_T5G_BARRIER_REFL",
            "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "side": "YES",
            "entry_ts": 1797206772.0,
            "exit_ts": 1797210003.0,
            "end_ts": 1797224400.0,
            "net_pnl_usd": -1.4527,
            "notional_usd": 2.97,
            "close_reason": "GRAD_TOURN:HARD_STOP_LOSS",
        }
        v_t5g = alt.classify_losing_trade_forensics(rec_t5g_4h, disk_cfg, barbell_signals=[])
        self.assertEqual(v_t5g["suggested_classification"], "PLUMBING_0_PARAM")
        self.assertIn("POL-28", v_t5g["rationale"])

        # 2. T4C at 72h (> 48h exemption) -> authorized EXPECTED_VARIANCE_NO_CHANGE
        rec_t4c_72h = {
            "trade_id": "GTRN_9101_1797210000",
            "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "side": "YES",
            "entry_ts": 1797206772.0,
            "exit_ts": 1797210003.0,
            "end_ts": 1797210003.0 + 72.0 * 3600.0,
            "net_pnl_usd": -2.00,
            "notional_usd": 5.00,
            "close_reason": "GRAD_TOURN:HARD_STOP_LOSS",
        }
        self.assertEqual(
            alt.classify_losing_trade_forensics(rec_t4c_72h, disk_cfg, barbell_signals=[])["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )

        # 3. T2C at 72h via production strategy_id/sleeve-only schema -> PLUMBING_0_PARAM; T2C at 100h -> EXPECTED_VARIANCE_NO_CHANGE
        rec_t2c_72h = {
            **{k: v for k, v in rec_t4c_72h.items() if k != "track_id"},
            "sleeve": "BARBELL_T2C_DERIBIT_IV",
            "strategy_id": "BARBELL_T2C_DERIBIT_IV",
        }
        self.assertEqual(
            alt.classify_losing_trade_forensics(rec_t2c_72h, disk_cfg, barbell_signals=[])["suggested_classification"],
            "PLUMBING_0_PARAM",
        )
        # Missing end_ts (and even missing market_id extracted via GTRN_<mid>_*) recovered from barbell_signals fallback
        rec_no_end = {k: v for k, v in rec_t5g_4h.items() if k not in ("end_ts", "market_id")}
        self.assertEqual(
            alt.classify_losing_trade_forensics(
                rec_no_end,
                disk_cfg,
                barbell_signals=[{"market_id": "7787402", "side": "YES", "end_ts": 1797224400.0}],
            )["suggested_classification"],
            "PLUMBING_0_PARAM",
        )
        rec_t2c_100h = {**rec_t2c_72h, "end_ts": 1797210003.0 + 100.0 * 3600.0}
        self.assertEqual(
            alt.classify_losing_trade_forensics(rec_t2c_100h, disk_cfg, barbell_signals=[])["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )

        # 4. Pre-PCL-153 historical HARD_STOP_LOSS stays EXPECTED_VARIANCE_NO_CHANGE
        rec_legacy = {
            **rec_t5g_4h,
            "entry_ts": 1796500000.0,
            "exit_ts": 1796503600.0,
            "end_ts": 1796518000.0,
        }
        self.assertEqual(
            alt.classify_losing_trade_forensics(rec_legacy, disk_cfg, barbell_signals=[])["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )

    def test_06_prewarm_populates_fee_rate_bps_without_zero_poisoning(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.client = types.SimpleNamespace(
            _ClobClient__tick_sizes={},
            _ClobClient__tick_size_timestamps={},
            _ClobClient__neg_risk={},
            _ClobClient__fee_rates={},
            _ClobClient__fee_infos={},
            _ClobClient__cached_version=2,
            _ClobClient__token_condition_map={},
        )
        ex.prewarm_token_market_cache(
            "tok_prewarm_crypto",
            tick_size="0.01",
            neg_risk=False,
            condition_id="0x" + "ab" * 32,
            fee_rate=0.01,
            fee_exponent=1.0,
            preserve_fee_cache=True,
        )
        self.assertEqual(ex.client._ClobClient__fee_rates["tok_prewarm_crypto"], 100)
        self.assertAlmostEqual(ex.client._ClobClient__fee_infos["tok_prewarm_crypto"].rate, 0.01, places=6)


if __name__ == "__main__":
    unittest.main()
