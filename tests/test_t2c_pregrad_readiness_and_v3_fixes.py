"""PCL-048 (`v14.9`) unit tests: T2C pre-graduation forensic & Day-1 live readiness fixes
(Deribit `get_index_price` spot + nearest-expiry fallback, legacy `CRYPTO_IV` cluster-date
collapse, Protocol V2 `AWAITING_REDEMPTION` `exit_order_status` + `PAAAccountant` grace,
Exchange V3 `PUSD` gross vs Legacy V2 `SHARES` net fee accounting, stale-WS REST fallback,
`GRADUATED_TOURNAMENT` reserve/risk-controller isolation, signal decoupling, and P2 metadata).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest import mock

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot
from src.paa_os.accountant import PAAAccountant
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.tournament_graduation_evaluator import (
    evaluate_barbell_tournament_graduation,
)


def _deribit_expiry_str(days_ahead: int) -> str:
    dt = datetime.now(timezone.utc) + timedelta(days=days_ahead)
    mon = dt.strftime("%b").upper()
    return f"{dt.day}{mon}{dt.strftime('%y')}"


class TestT2CPregradReadinessAndV3Fixes(unittest.TestCase):
    def test_deribit_spot_uses_index_price_not_far_forward_row0(self) -> None:
        far_exp = _deribit_expiry_str(120)
        near_exp = _deribit_expiry_str(3)
        mid_exp = _deribit_expiry_str(14)

        btc_rows = [
            # Row 0 is a far-forward quarterly option in +2% contango (the historical P0-1 bug!)
            {"instrument_name": f"BTC-{far_exp}-60000-C", "underlying_price": 60926.0, "mark_iv": 58.0},
            {"instrument_name": f"BTC-{mid_exp}-60000-C", "underlying_price": 59900.0, "mark_iv": 56.0},
            {"instrument_name": f"BTC-{near_exp}-60000-C", "underlying_price": 59740.0, "mark_iv": 55.0},
        ]
        eth_rows = [
            {"instrument_name": f"ETH-{far_exp}-2000-C", "underlying_price": 2045.0, "mark_iv": 65.0},
            {"instrument_name": f"ETH-{near_exp}-2000-C", "underlying_price": 2001.0, "mark_iv": 62.0},
        ]

        def _fake_http_ok(url: str, **kwargs):
            if "get_index_price?index_name=btc_usd" in url:
                return {"result": {"index_price": 59731.48}}
            if "get_index_price?index_name=eth_usd" in url:
                return {"result": {"index_price": 2000.25}}
            if "currency=BTC" in url:
                return {"result": btc_rows}
            if "currency=ETH" in url:
                return {"result": eth_rows}
            return {}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http_ok):
            snap = bsa.fetch_deribit_iv_snapshot()
        self.assertIn("BTC", snap)
        self.assertAlmostEqual(snap["BTC"]["spot"], 59731.48, places=2)
        self.assertEqual(snap["BTC"]["spot_source"], "deribit_index")
        self.assertIn("ETH", snap)
        self.assertAlmostEqual(snap["ETH"]["spot"], 2000.25, places=2)

        # Fallback when get_index_price fails: MUST use min-tte_d option underlying_price, NEVER rows[0]!
        def _fake_http_no_idx(url: str, **kwargs):
            if "get_index_price" in url:
                raise RuntimeError("index endpoint timeout")
            if "currency=BTC" in url:
                return {"result": btc_rows}
            if "currency=ETH" in url:
                return {"result": eth_rows}
            return {}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http_no_idx):
            snap_fb = bsa.fetch_deribit_iv_snapshot()
        self.assertAlmostEqual(snap_fb["BTC"]["spot"], 59740.0, places=2)
        self.assertNotAlmostEqual(snap_fb["BTC"]["spot"], 60926.0, places=1)
        self.assertEqual(snap_fb["BTC"]["spot_source"], "nearest_option_underlying")
        self.assertAlmostEqual(snap_fb["ETH"]["spot"], 2001.0, places=2)

        # P1-4: Verify live signal default ttl_sec=150s and decoupling from virtual shadow factor cap
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            now_f = 1_796_200_000.0
            # Exhaust virtual CRYPTO:BTC 15% ($150) shadow factor cap
            arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["open_positions"]["EXISTING_1"] = {
                "factor_key": "CRYPTO:BTC",
                "notional_usd": 160.0,
                "market_id": "9999001",
            }
            end_iso = datetime.fromtimestamp(now_f + 4.0 * 86400.0, tz=timezone.utc).isoformat()
            mkt = {
                "id": "8800101",
                "conditionId": "0x01abcdef01",
                "question": "Will Bitcoin hit $95,000 by Dec 10?",
                "clobTokenIds": json.dumps(["tok_y_1", "tok_n_1"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "endDate": end_iso,
                "volumeNum": 50000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees",
                "negRisk": False,
            }
            nb = L2BookSnapshot(
                token_id="tok_n_1",
                bids=[(0.89, 200.0), (0.88, 200.0)],
                asks=[(0.90, 200.0), (0.91, 200.0)],
                ts=now_f,
            )
            ds = {"BTC": {"spot": 60000.0, "options": [(4.0, 95000.0, 0.55)], "ts": now_f}}
            arena._eval_t2c_iv_and_t3a_market(
                mkt,
                eid="ev_btc_1",
                books={"tok_n_1": nb},
                deribit_snap=ds,
                hrrr_max_c={},
                now_ts=now_f,
            )
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists(), "Live signal must still emit when virtual shadow factor cap is full")
            recs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["market_id"], "8800101")
            self.assertGreaterEqual(float(recs[0]["ttl_sec"]), 150.0)

    def test_t2c_legacy_per_market_cluster_id_collapses_to_same_day(self) -> None:
        now_f = 1_796_200_000.0
        # 4 legacy pre-PCL-044 per-market BTC dip trades all closed on 2026-11-29 -> MUST collapse to 1 cluster
        four_same_day = [
            {
                "market_id": mid,
                "cluster_id": f"CRYPTO_IV:BTC:{mid}",
                "closed_utc": "2026-11-29T16:00:00+00:00",
                "realized_pnl_usd": 4.5,
                "realized_pnl_15x_usd": 4.2,
                "p_model": 0.94,
                "entry_px": 0.90,
                "outcome": 1.0,
            }
            for mid in ("7441293", "7279415", "7441294", "7441292")
        ]
        st_4 = {
            "started_ts": now_f - 72.0 * 3600.0,
            "updated_ts": now_f - 10.0,
            "tracks": {
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {
                    "closed_trades": four_same_day,
                    "open_positions": {},
                    "resting_quotes": {},
                }
            },
        }
        ev_4 = evaluate_barbell_tournament_graduation(st_4, now_ts=now_f)
        tr_4 = ev_4["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
        self.assertEqual(tr_4["n_trades"], 4)
        self.assertEqual(tr_4["n_clusters"], 1)
        self.assertEqual(tr_4["verdict"], "COLLECTING")

        # Full 7-trade historical replay across 3 days (Nov 29: 4, Nov 30: 1, Dec 1: 2) -> 3 clusters (not 7)
        seven_trades = list(four_same_day) + [
            {
                "market_id": "7468912",
                "cluster_id": "CRYPTO_IV:BTC:7468912",
                "closed_utc": "2026-11-30T16:00:00+00:00",
                "realized_pnl_usd": 5.29,
                "realized_pnl_15x_usd": 5.0,
                "p_model": 0.94,
                "entry_px": 0.90,
                "outcome": 1.0,
            },
            {
                "market_id": "7494386",
                "cluster_id": "CRYPTO_IV:BTC:7494386",
                "closed_utc": "2026-12-01T16:00:00+00:00",
                "realized_pnl_usd": 4.78,
                "realized_pnl_15x_usd": 4.5,
                "p_model": 0.94,
                "entry_px": 0.90,
                "outcome": 1.0,
            },
            {
                "market_id": "7494383",
                "cluster_id": "CRYPTO_IV:BTC:7494383",
                "closed_utc": "2026-12-01T16:05:00+00:00",
                "realized_pnl_usd": 4.78,
                "realized_pnl_15x_usd": 4.5,
                "p_model": 0.94,
                "entry_px": 0.90,
                "outcome": 1.0,
            },
        ]
        st_7 = {
            "started_ts": now_f - 72.0 * 3600.0,
            "updated_ts": now_f - 10.0,
            "tracks": {
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {
                    "closed_trades": seven_trades,
                    "open_positions": {},
                    "resting_quotes": {},
                }
            },
        }
        ev_7 = evaluate_barbell_tournament_graduation(st_7, now_ts=now_f)
        tr_7 = ev_7["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
        self.assertEqual(tr_7["n_trades"], 7)
        self.assertEqual(tr_7["n_clusters"], 3)

    def test_graduated_v2_awaiting_redemption_passes_paa_accountant_grace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "live_harvester_state.json"
            hv.dry_run = False
            hv.live_bankroll = 200.0
            hv._last_known_collateral = 200.0
            hv.reconciled_nav_usd = 206.0
            hv.total_account_equity = 206.0
            hv.executor.attempt_onchain_redemption = lambda cid, neg_risk=False: None
            hv.confirm_onchain_redemption = lambda sid, tx_hash=None: False

            now_f = 1_796_200_000.0
            mid = "7525277"
            tok = "0x01v2tok7525277"
            sid = f"GTRN_{mid}_{int(now_f - 300)}"
            hv._grad_tourn_hydrated = True
            hv._grad_tourn_active_quotes = {}
            hv._grad_tourn_open_positions = {
                mid: {
                    "slot_id": sid,
                    "market_id": mid,
                    "condition_id": "0x01416c0000000000000000000000000000000000000000000000000000000000",
                    "event_id": "ev_btc_dip",
                    "cluster_id": "CRYPTO_IV:BTC:2026-12-02",
                    "factor_key": "CRYPTO:BTC",
                    "question": "Will Bitcoin dip to $55,000?",
                    "source": "BARBELL",
                    "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
                    "side": "NO",
                    "token_id": tok,
                    "neg_risk": False,
                    "shares": 6.0,
                    "entry_px": 0.95,
                    "raw_notional_usd": 5.70,
                    "notional_usd": 5.70,
                    "cost_usd": 5.72,
                    "collateral_usd": 5.72,
                    "fee_usd": 0.02,
                    "entry_fee_asset": "PUSD",
                    "entry_fee_cash_usd": 0.02,
                    "order_version": 3,
                    "end_ts": now_f - 60.0,
                    "entry_ts": now_f - 300.0,
                }
            }

            rb_ov = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2C_DERIBIT_IV_AND_MACRO_LADDERS"],
            }
            resolved_meta = {
                "id": mid,
                "closed": True,
                "umaResolutionStatus": "resolved",
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps(["0", "1"]),
            }
            hv._riskless_boxes_cfg = rb_ov
            res = step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now_f,
                signals_override=[],
                meta_fetcher=lambda _m: resolved_meta,
            )
            self.assertEqual(res["open_positions"], 1)
            pos_int = hv._grad_tourn_open_positions[mid]
            self.assertEqual(pos_int["status"], "AWAITING_REDEMPTION")
            self.assertEqual(pos_int["exit_order_status"], "AWAITING_REDEMPTION")

            mir = hv.active_positions[sid]
            self.assertEqual(mir["status"], "AWAITING_REDEMPTION")
            self.assertEqual(mir["exit_order_status"], "AWAITING_REDEMPTION")
            self.assertEqual(mir["entry_fee_asset"], "PUSD")
            self.assertAlmostEqual(mir["entry_fee_cash_usd"], 0.02, places=6)
            self.assertAlmostEqual(mir["notional_usd"], 5.70, places=4)
            self.assertEqual(mir["order_version"], 3)

            # Simulate Polymarket AutoRedeemer redeeming on-chain BEFORE next 60s harvester poll:
            # on-chain cash jumped +$6.00 and token balance dropped 6.0 -> 0.0.
            acc = PAAAccountant(db=None, budget=None, data_dir=Path(td))
            state_snap = {
                "live_bankroll": 200.0,
                "active_positions": hv.active_positions,
                "pending_entry_intents": {},
            }
            ledger = {
                "free_cash_pusd": 206.0,
                "open_positions": [
                    {
                        "trade_id": sid,
                        "token_id": tok,
                        "status": "AWAITING_REDEMPTION",
                        "exit_order_status": "AWAITING_REDEMPTION",
                        "shares_ledger": 6.0,
                        "shares_onchain": 0.0,
                        "best_bid": 0.99,
                    }
                ],
            }
            ok, eff_cash_diff, anomalies = acc.verify_accounting_integrity(ledger, state_override=state_snap)
            self.assertTrue(ok, f"PAAAccountant fired false safeguard on AWAITING_REDEMPTION: {anomalies}")
            self.assertEqual(anomalies, [])
            self.assertAlmostEqual(eff_cash_diff, 0.0, places=2)

    def test_graduated_v3_pusd_vs_v2_shares_fee_accounting_and_pnl(self) -> None:
        now_f = 1_796_200_000.0
        rb_ov = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T2C_DERIBIT_IV_AND_MACRO_LADDERS"],
            "graduated_wave1_allowed_barbell_tracks": [],
            "wave2_deferred_barbell_tracks": [],
            "barbell_canary_max_nav_pct": 0.05,
            "barbell_max_open_nav_pct": 0.25,
            "barbell_max_open_slots": 4,
            "barbell_t2c_max_tte_days": 14.0,
            "enable_r1_daily_loss_breaker": False,
        }
        book_v3 = {
            "bids": [{"price": "0.89", "size": "100"}],
            "asks": [{"price": "0.90", "size": "100"}],
            "version": "v2",
            "tick_size": "0.001",
            "_ws_ts": now_f,
        }
        book_v2 = {
            "bids": [{"price": "0.89", "size": "100"}],
            "asks": [{"price": "0.90", "size": "100"}],
            "version": "v1",
            "_ws_ts": now_f,
        }

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.live_bankroll = 250.0
            hv._last_known_collateral = 250.0
            hv.reconciled_nav_usd = 250.0
            hv.total_account_equity = 250.0
            hv._grad_tourn_hydrated = True

            # Verify P2 executor `_ingest_book_response_metadata` ingests tick_size & order_version
            ex = PolymarketLiveExecutor(dry_run=True)
            ex._ingest_book_response_metadata("tok_p2_v3", {"bids": [], "asks": [], "tick_size": "0.001", "version": "v2"})
            self.assertAlmostEqual(ex._tick_size_cache.get("tok_p2_v3", 0.0), 0.001, places=6)
            self.assertEqual(ex.get_token_order_version("tok_p2_v3"), 3)

            # Stub execute_snipe_order returning gross 10sh @ 0.90 = $9.00, fee = $0.0648.
            # Under PCL-069 (P0-1), V2 defaults to PUSD gross shares unless explicit on-chain `balance_delta`
            # confirms legacy net-share deduction (simulated on `tok_v2_no` only).
            hv.executor.execute_snipe_order = lambda **kw: types.SimpleNamespace(
                success=True,
                order_id=f"OID_{kw.get('token_id')}",
                size=10.0,
                price=0.90,
                notional_usd=9.00,
                fee_usd=0.0648,
                details=(
                    {"balance_delta": round(10.0 - 0.0648 / 0.90, 4)}
                    if kw.get("token_id") == "tok_v2_no"
                    else {}
                ),
            )

            sig_v3 = {
                "source": "BARBELL",
                "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "signal_id": "SIG_V3_1",
                "market_id": "7525277",
                "condition_id": "0x01v3cond",
                "event_id": "ev_v3",
                "side": "NO",
                "token_id": "tok_v3_no",
                "neg_risk": False,
                "execution_mode": "TAKER",
                "p_side_model": 0.96,
                "fee_rate": 0.072,
                "fee_exponent": 1.0,
                "tte_days": 3.0,
                "end_ts": now_f + 3.0 * 86400.0,
                "suggested_notional_usd": 9.0,
                "emitted_ts": now_f,
                "_override_book": book_v3,
            }
            sig_v2 = {
                "source": "BARBELL",
                "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "signal_id": "SIG_V2_1",
                "market_id": "7350052",
                "condition_id": "0xv2cond",
                "event_id": "ev_v2",
                "side": "NO",
                "token_id": "tok_v2_no",
                "neg_risk": True,
                "execution_mode": "TAKER",
                "p_side_model": 0.96,
                "fee_rate": 0.072,
                "fee_exponent": 1.0,
                "tte_days": 3.0,
                "end_ts": now_f + 3.0 * 86400.0,
                "suggested_notional_usd": 9.0,
                "emitted_ts": now_f,
                "_override_book": book_v2,
            }
            sig_v2_pusd = {
                "source": "BARBELL",
                "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "signal_id": "SIG_V2_PUSD_1",
                "market_id": "7350053",
                "condition_id": "0xv2cond_pusd",
                "event_id": "ev_v2_pusd",
                "side": "NO",
                "token_id": "tok_v2_pusd_no",
                "neg_risk": True,
                "execution_mode": "TAKER",
                "p_side_model": 0.96,
                "fee_rate": 0.072,
                "fee_exponent": 1.0,
                "tte_days": 3.0,
                "end_ts": now_f + 3.0 * 86400.0,
                "suggested_notional_usd": 9.0,
                "emitted_ts": now_f,
                "_override_book": book_v2,
            }
            hv._riskless_boxes_cfg = rb_ov
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig_v3, sig_v2, sig_v2_pusd]
            )
            self.assertEqual(res["open_positions"], 3)

            # Exchange V3 assertions: gross shares (10.0), PUSD fee, exact realized PnL (NO double-subtraction!)
            p_v3 = hv._grad_tourn_open_positions["7525277"]
            self.assertEqual(p_v3["order_version"], 3)
            self.assertEqual(p_v3["entry_fee_asset"], "PUSD")
            self.assertAlmostEqual(p_v3["shares"], 10.0, places=4)
            self.assertAlmostEqual(p_v3["cost_usd"], 9.0648, places=4)
            self.assertAlmostEqual(p_v3["notional_usd"], 9.00, places=4)
            self.assertAlmostEqual(p_v3["entry_fee_cash_usd"], 0.0648, places=6)
            mir_v3 = hv.active_positions[p_v3["slot_id"]]
            pnl_v3 = PolymarketLiveHarvester.calculate_realized_cash_pnl(mir_v3, 10.0, 0.0)
            self.assertAlmostEqual(pnl_v3, round(10.0 - 9.00 - 0.0648, 2), places=2)

            # Exchange V2 (explicit on-chain net balance_delta): net shares (9.928), SHARES fee, cost=$9.00!
            p_v2 = hv._grad_tourn_open_positions["7350052"]
            self.assertEqual(p_v2["order_version"], 2)
            self.assertEqual(p_v2["entry_fee_asset"], "SHARES")
            self.assertAlmostEqual(p_v2["shares"], round(10.0 - 0.0648 / 0.90, 4), places=4)
            self.assertAlmostEqual(p_v2["cost_usd"], 9.00, places=4)
            self.assertAlmostEqual(p_v2["entry_fee_cash_usd"], 0.0, places=6)
            mir_v2 = hv.active_positions[p_v2["slot_id"]]
            pnl_v2 = PolymarketLiveHarvester.calculate_realized_cash_pnl(mir_v2, p_v2["shares"], 0.0)
            self.assertAlmostEqual(pnl_v2, round(p_v2["shares"] - 9.00, 2), places=2)

            # Exchange V2 default (no net balance_delta): Protocol V2 PUSD gross shares (10.0), cost=$9.0648!
            p_v2p = hv._grad_tourn_open_positions["7350053"]
            self.assertEqual(p_v2p["order_version"], 2)
            self.assertEqual(p_v2p["entry_fee_asset"], "PUSD")
            self.assertAlmostEqual(p_v2p["shares"], 10.0, places=4)
            self.assertAlmostEqual(p_v2p["cost_usd"], 9.0648, places=4)
            self.assertAlmostEqual(p_v2p["entry_fee_cash_usd"], 0.0648, places=6)

            # P2 ExecutionControlPlane: GRADUATED_TOURNAMENT bucket & engines_enabled visibility
            cp = UnifiedExecutionCoordinator(hv)
            res_by_eng = cp.total_reserved_buy_cash_usd()
            self.assertIn("GRADUATED_TOURNAMENT", res_by_eng)
            snap = cp.build_oversight_snapshot(rb_cfg=rb_ov, now_ts=now_f)
            self.assertTrue(snap["engines_enabled"]["barbell_graduated"])
            self.assertFalse(snap["engines_enabled"]["directional_graduated"])

    def test_graduated_stale_ws_falls_back_to_rest_and_preserves_r0_reserve(self) -> None:
        now_f = 1_796_200_000.0
        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.dry_run = False
            hv.live_bankroll = 220.0
            hv._last_known_collateral = 220.0
            hv.reconciled_nav_usd = 220.0
            hv.total_account_equity = 220.0
            hv._grad_tourn_hydrated = True
            hv.risk_halt = False
            hv.global_halt = False
            hv.global_halt_reasons = []

            # Stale WS book (age=15s > 5s max_ws_age) + fresh REST book -> MUST fall back to REST!
            hv._pos_market_ws = types.SimpleNamespace(
                get_book_with_age=lambda tok: (
                    {"bids": [{"price": "0.88", "size": "50"}], "asks": [{"price": "0.90", "size": "50"}]},
                    15.0,
                ),
                seed_book=lambda tok, bk: None,
            )
            rest_called = {"n": 0}

            def _rest_book(tok: str):
                rest_called["n"] += 1
                return {
                    "bids": [{"price": "0.89", "size": "100"}],
                    "asks": [{"price": "0.90", "size": "100"}],
                    "_rest_fetched_ts": now_f,
                }

            hv.executor.get_market_book = _rest_book
            hv.executor.execute_snipe_order = lambda **kw: types.SimpleNamespace(
                success=True, size=7.0, price=0.90, notional_usd=6.30, fee_usd=0.0
            )
            hv.executor.get_collateral_balance = lambda force_refresh=False: 213.70

            seen_for_engine = []
            cp = UnifiedExecutionCoordinator(hv)
            orig_afc = cp.available_free_collateral_usd

            def _spy_afc(*, for_engine="R0_PURE", **kw):
                seen_for_engine.append(for_engine)
                return orig_afc(for_engine=for_engine, **kw)

            cp.available_free_collateral_usd = _spy_afc  # type: ignore[method-assign]
            hv.control_plane = cp

            rb_ov = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2C_DERIBIT_IV_AND_MACRO_LADDERS"],
                "graduated_wave1_allowed_barbell_tracks": [],
                "wave2_deferred_barbell_tracks": [],
                "barbell_canary_max_nav_pct": 0.03,
                "barbell_max_open_nav_pct": 0.15,
                "barbell_max_open_slots": 4,
                "enable_r1_daily_loss_breaker": False,
                "maker_ws_book_max_age_sec": 5.0,
            }
            sig = {
                "source": "BARBELL",
                "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "signal_id": "SIG_STALE_WS_1",
                "market_id": "7525999",
                "condition_id": "0x01stalews",
                "event_id": "ev_stale_ws",
                "side": "NO",
                "token_id": "tok_stale_ws",
                "neg_risk": False,
                "execution_mode": "TAKER",
                "p_side_model": 0.96,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tte_days": 2.0,
                "end_ts": now_f + 2.0 * 86400.0,
                "suggested_notional_usd": 6.60,
                "emitted_ts": now_f,
            }
            hv._riskless_boxes_cfg = rb_ov
            res = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[sig]
            )
            self.assertGreaterEqual(rest_called["n"], 1, "Stale WS book must trigger REST fallback")
            self.assertEqual(res["open_positions"], 1)
            self.assertIn("GRADUATED_TOURNAMENT", seen_for_engine)
            self.assertNotIn("R0_PURE", seen_for_engine)

            # P1-3: Closing a GRADUATED_TOURNAMENT 50-50 void loss MUST pass is_non_directional=True
            recorded_nd = []
            orig_rec = hv.risk_controller.record_trade_pnl

            def _spy_rec(pnl: float, is_non_directional: bool = False):
                recorded_nd.append((pnl, is_non_directional))
                return orig_rec(pnl, is_non_directional=is_non_directional)

            hv.risk_controller.record_trade_pnl = _spy_rec  # type: ignore[method-assign]
            sid = hv._grad_tourn_open_positions["7525999"]["slot_id"]
            pos_mir = hv.active_positions[sid]
            pos_mir["confirmed_realized_cash"] = 3.50
            pos_mir["realized_exit_cash"] = 3.50
            pos_mir["exit_cash_estimated"] = False
            hv._close_position(sid, pos_mir, "SETTLED", "SETTLED_50_50_VOID", won=False, record_pnl=True)
            self.assertEqual(len(recorded_nd), 1)
            self.assertAlmostEqual(recorded_nd[0][0], -2.80, places=2)
            self.assertTrue(
                recorded_nd[0][1],
                "GRADUATED_TOURNAMENT close must pass is_non_directional=True to avoid tripping global directional kill switch",
            )


if __name__ == "__main__":
    unittest.main()
