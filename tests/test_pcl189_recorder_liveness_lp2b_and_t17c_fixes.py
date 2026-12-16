"""PCL-189 regression tests for Recorder WS/SHM liveness, LP_2B 5s settle grace, CLOB heartbeat filter, and T17C/T16A CPI & Fed math."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import sys as _sys
import tempfile
import time
import types
import unittest
from unittest.mock import MagicMock, patch

_REPO_ROOT_ISO = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401, E402

from scripts import barbell_shadow_arena as arena
from scripts import deploy_polymarket_live as dep
from src.directional_alpha import barbell_shadow_strategies as bss
from src.polymarket_research import polymarket_live_executor as ex_mod
from src.polymarket_research import polymarket_live_harvester as hv_mod
from src.polymarket_research import polymarket_terminal_recorder as rec_mod
from src.polymarket_research import riskless_protocol_v2_expansion as rpv2


def _make_book(bid: float, ask: float, size: float = 500.0, token_id: str = "tok") -> bss.L2BookSnapshot:
    return bss.L2BookSnapshot(
        token_id=token_id,
        bids=[(bid, size)],
        asks=[(ask, size)],
        ts=1797360000.0,
    )


def _make_pm_market(
    mid: str,
    question: str,
    *,
    end_date: str = "2027-01-14T13:30:00Z",
    group_title: str = "",
    yt: str = "",
    nt: str = "",
) -> dict:
    y_tok = yt or f"{mid}_Y"
    n_tok = nt or f"{mid}_N"
    return {
        "id": mid,
        "question": question,
        "groupItemTitle": group_title,
        "endDate": end_date,
        "closed": False,
        "acceptingOrders": True,
        "feesEnabled": False,
        "feeType": "NONE",
        "clobTokenIds": json.dumps([y_tok, n_tok]),
        "outcomes": json.dumps(["Yes", "No"]),
        "conditionId": f"0x{mid.encode('utf-8').hex():0<64}"[:66],
    }


class TestPCL189RecorderLivenessLP2BAndT17CFixes(unittest.TestCase):
    def test_01_recorder_upstream_liveness_and_chainlink_proxy_staleness_guard(self) -> None:
        now_ts = 1797360000.0
        rec = rec_mod.PolymarketDualFeed1HRecorder(asset="SOL", riskless_bus_only=True)
        rec.chainlink_stream = None
        bk = rec_mod.L2OrderBook(asset_id="0xSOL_UP")
        bk.apply_snapshot(bids=[{"price": "0.51", "size": "100"}], asks=[{"price": "0.53", "size": "100"}])
        bk.last_book_update_ts = now_ts - 5.0
        rec.books["UP"] = bk

        rec.spot_price = 185.0
        rec.spot_price_ts = now_ts - 4.0
        rec.last_spot_ws_rx_ts = now_ts - 2.0
        rec._get_cached_venue_div_median = lambda _t: 0.0
        rec.clob_ws_connected = True
        rec.last_clob_ws_msg_ts = now_ts - 3.0  # Refreshed on valid JSON market frames (not bare PONGs)
        self.assertTrue(rec._is_fast_tick_upstream_alive(now_ts))
        self.assertAlmostEqual(rec.get_chainlink_proxy_spot(now_ts), 185.0, places=4)

        # Frozen Binance spot WS (>25s rx) must block SHM heartbeat, and (>30s spot_price_ts) fails closed to 0.0
        rec.last_spot_ws_rx_ts = now_ts - 28.0
        rec.spot_price_ts = now_ts - 35.0
        self.assertFalse(rec._is_fast_tick_upstream_alive(now_ts))
        self.assertEqual(rec.get_chainlink_proxy_spot(now_ts), 0.0)

        # Restore fresh spot; verify CLOB WS disconnect, >25s CLOB rx silence, and >45s book staleness all block SHM refresh
        rec.last_spot_ws_rx_ts = now_ts - 1.0
        rec.spot_price_ts = now_ts - 1.0
        rec.clob_ws_connected = False
        self.assertFalse(rec._is_fast_tick_upstream_alive(now_ts))

        rec.clob_ws_connected = True
        rec.last_clob_ws_msg_ts = now_ts - 27.0
        self.assertFalse(rec._is_fast_tick_upstream_alive(now_ts))

        rec.last_clob_ws_msg_ts = now_ts - 2.0
        bk.last_book_update_ts = now_ts - 48.0
        self.assertFalse(rec._is_fast_tick_upstream_alive(now_ts))

    def test_02_harvester_verified_shm_book_rejects_disconnected_or_stale_age_book_ms(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            with patch.dict("os.environ", {"PM_FAST_TICK_DIR": str(td_p)}):
                harv = hv_mod.PolymarketLiveHarvester(dry_run=True)
                pos = {
                    "asset": "BTC",
                    "market_id": "777001",
                    "token_id": "0xTOK_777",
                    "target_token": "UP",
                }
                shm_file = td_p / "pm_fast_tick_BTC.json"
                now_ts = time.time()
                base_doc = {
                    "clob_ws_connected": True,
                    "markets": {
                        "777001": {
                            "market_id": "777001",
                            "timestamp_unix": now_ts,
                            "clob_ws_connected": True,
                            "UP": {
                                "token_id": "0xTOK_777",
                                "age_book_ms": 420.0,
                                "raw_top_bids": [[0.62, 150.0]],
                                "raw_top_asks": [[0.64, 150.0]],
                            },
                        }
                    },
                }
                shm_file.write_text(json.dumps(base_doc), encoding="utf-8")
                bk_ok = harv._get_verified_shm_book(pos)
                self.assertIsNotNone(bk_ok)
                self.assertEqual(bk_ok["bids"][0]["price"], "0.62")

                # Disconnected CLOB WS flag must force REST fallback (`None`)
                bad_ws = json.loads(json.dumps(base_doc))
                bad_ws["clob_ws_connected"] = False
                shm_file.write_text(json.dumps(bad_ws), encoding="utf-8")
                self.assertIsNone(harv._get_verified_shm_book(pos))

                # Stale underlying L2 book (`age_book_ms > 2500ms`) despite fresh heartbeat timestamp must force REST fallback
                bad_age = json.loads(json.dumps(base_doc))
                bad_age["markets"]["777001"]["timestamp_unix"] = time.time()
                bad_age["markets"]["777001"]["UP"]["age_book_ms"] = 3100.0
                shm_file.write_text(json.dumps(bad_age), encoding="utf-8")
                self.assertIsNone(harv._get_verified_shm_book(pos))

    def test_03_clob_heartbeat_resync_log_filter_downgrades_expected_400_only(self) -> None:
        fake_hh = types.SimpleNamespace(logger=logging.getLogger("test.pcl189.clob_hh"), _http_client=None)
        fake_hh.logger.filters.clear()
        ex_mod.install_thread_safe_clob_http_client(target_module=fake_hh)
        ex_mod.install_thread_safe_clob_http_client(target_module=fake_hh)
        hb_filters = [f for f in fake_hh.logger.filters if isinstance(f, ex_mod._ClobHeartbeatResyncLogFilter)]
        self.assertEqual(len(hb_filters), 1)
        flt = hb_filters[0]

        rec_hb = logging.LogRecord(
            name="py_clob_client_v2.http_helpers.helpers",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="HTTP Request: POST https://clob.polymarket.com/v1/heartbeats 400 Bad Request {'error': 'Invalid Heartbeat ID', 'heartbeat_id': 'abc'}",
            args=(),
            exc_info=None,
        )
        self.assertTrue(flt.filter(rec_hb))
        self.assertEqual(rec_hb.levelno, logging.INFO)
        self.assertEqual(rec_hb.levelname, "INFO")

        rec_ord = logging.LogRecord(
            name="py_clob_client_v2.http_helpers.helpers",
            level=logging.ERROR,
            pathname=__file__,
            lineno=2,
            msg="HTTP Request: POST https://clob.polymarket.com/order 400 Bad Request {'error': 'not enough balance / allowance'}",
            args=(),
            exc_info=None,
        )
        self.assertTrue(flt.filter(rec_ord))
        self.assertEqual(rec_ord.levelno, logging.ERROR)
        self.assertEqual(rec_ord.levelname, "ERROR")

    def test_04_lp2b_5s_balance_settle_grace_and_fast_reconcile_loop(self) -> None:
        now_ts = 1797360000.0
        book = {
            "bids": [{"price": "0.999", "size": "50.0"}],
            "asks": [{"price": "1.000", "size": "50.0"}],
        }
        harv = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=10.0,
            active_positions={},
            executor=MagicMock(),
            calculate_realized_cash_pnl=lambda pos, cash, fee: cash - float(pos["notional_usd"]) - fee,
            _handle_unwind_response=MagicMock(return_value="CLOSED"),
            save_state=MagicMock(),
        )
        harv.executor._fee_cache = {}
        harv.executor.get_token_tick_size = MagicMock(return_value=0.001)
        harv.executor.execute_unwind_order = MagicMock(return_value={"success": True})
        harv.executor.post_maker_exit_order = MagicMock(
            return_value={"success": True, "orderID": "0xEXIT_999", "price": 0.999, "status": "LIVE"}
        )

        pos = {
            "trade_id": "LP2B_1",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "token_id": "0xTOK_BOND",
            "status": "POSITION_CONFIRMED",
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "inventory_reconciled": True,
            "entry_ts": now_ts - 1.5,  # Only 1.5s post-fill (< 5.0s CLOB off-chain balance-indexing grace)
            "entry_price": 0.994,
            "cost_per_share": 0.994,
            "entry_shares": 10.0,
            "remaining_shares": 10.0,
            "notional_usd": 9.94,
            "candle_expiry_ts": now_ts + 3600.0,
            "fee_rate_applied": 0.0,
        }
        harv.active_positions["LP2B_1"] = pos

        # Within 5.0s grace: neither early taker recycle nor passive $0.999 maker ask may hit CLOB
        self.assertFalse(asyncio.run(rpv2.maybe_early_profit_recycle_htm_lock(harv, "LP2B_1", pos, book, now_ts)))
        self.assertFalse(
            asyncio.run(
                rpv2.maybe_manage_passive_htm_early_maker_recycle(
                    harv,
                    "LP2B_1",
                    pos,
                    {"bids": [{"price": "0.995", "size": "50.0"}], "asks": [{"price": "0.999", "size": "50.0"}]},
                    now_ts,
                )
            )
        )
        self.assertEqual(harv.executor.execute_unwind_order.call_count, 0)
        self.assertEqual(harv.executor.post_maker_exit_order.call_count, 0)

        # Past 5.0s grace (`now_ts - entry_ts == 5.5s`): passive $0.999 maker recycle posts cleanly
        pos["entry_ts"] = now_ts - 5.5
        self.assertTrue(
            asyncio.run(
                rpv2.maybe_manage_passive_htm_early_maker_recycle(
                    harv,
                    "LP2B_1",
                    pos,
                    {"bids": [{"price": "0.995", "size": "50.0"}], "asks": [{"price": "0.999", "size": "50.0"}]},
                    now_ts,
                )
            )
        )
        self.assertEqual(harv.executor.post_maker_exit_order.call_count, 1)

        # Verify `spawn_fast_htm_maker_fill_reconcile` keeps polling across `<5.0s` grace and posts at `>=5.0s`
        pos2 = {
            "trade_id": "LP2B_FAST",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "token_id": "0xTOK_FAST",
            "status": "POSITION_CONFIRMED",
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "inventory_reconciled": False,
            "entry_ts": now_ts,
            "entry_price": 0.994,
            "cost_per_share": 0.994,
            "entry_shares": 10.0,
            "remaining_shares": 10.0,
            "notional_usd": 9.94,
            "candle_expiry_ts": now_ts + 3600.0,
            "fee_rate_applied": 0.0,
        }
        harv2 = types.SimpleNamespace(
            dry_run=False,
            _shutdown_requested=False,
            _last_known_collateral=10.0,
            active_positions={"LP2B_FAST": pos2},
            executor=MagicMock(),
            _wallet_token_balance=MagicMock(return_value=(10.0, "ONCHAIN_ERC1155")),
            calculate_realized_cash_pnl=lambda p, cash, fee: cash - float(p["notional_usd"]) - fee,
            save_state=MagicMock(),
        )
        harv2.executor._fee_cache = {}
        harv2.executor.get_token_tick_size = MagicMock(return_value=0.001)
        harv2.executor.get_market_book = MagicMock(
            return_value={"bids": [{"price": "0.995", "size": "50.0"}], "asks": [{"price": "0.999", "size": "50.0"}]}
        )
        harv2.executor.post_maker_exit_order = MagicMock(
            return_value={"success": True, "orderID": "0xEXIT_FAST", "price": 0.999, "status": "LIVE"}
        )
        clock = {"t": now_ts}

        async def _fake_sleep(_dt: float) -> None:
            clock["t"] += 2.0

        async def _drive_poller() -> None:
            with patch.object(rpv2.time, "time", side_effect=lambda: clock["t"]), patch.object(
                rpv2.asyncio, "sleep", side_effect=_fake_sleep
            ):
                rpv2.spawn_fast_htm_maker_fill_reconcile(harv2, "LP2B_FAST")
                tasks = list(getattr(harv2, "_fast_htm_reconcile_tasks", ()) or ())
                self.assertEqual(len(tasks), 1)
                await asyncio.wait_for(tasks[0], timeout=3.0)

        asyncio.run(_drive_poller())
        self.assertGreaterEqual(clock["t"] - now_ts, 5.0)
        self.assertEqual(harv2.executor.post_maker_exit_order.call_count, 1)
        self.assertEqual(pos2.get("exit_order_id"), "0xEXIT_FAST")

    def test_05_t16a_and_t17c_core_cpi_yoy_separation_and_foreign_veto(self) -> None:
        self.assertIn("CPI_CORE_YOY", bss._T16A_ALLOWED_SUBDOMAINS)
        spec_series = {s[0]: s[1] for s in arena._KALSHI_T16A_MACRO_POL_SPECS}
        self.assertEqual(spec_series.get("KXCPICOREYOY"), "CPI_CORE_YOY")
        self.assertEqual(spec_series.get("KXCPICORE"), "CPI_CORE")

        now_ts = 1797360000.0  # Dec 15, 2026
        # Provide ONLY `CPI_CORE` MoM (`0.2%`, `0.3%`, `0.4%`) and NO `CPI_CORE_YOY`:
        # an annual Core CPI YoY event MUST NOT cross-match `CPI_CORE` MoM!
        mom_rows = [
            {"event_ticker": "KXCPICORE-26DEC", "ticker": "KXCPICORE-26DEC-T0.1", "series": "KXCPICORE", "strike_type": "greater", "floor_strike": 0.1, "yes_bid": 0.90, "yes_ask": 0.94},
            {"event_ticker": "KXCPICORE-26DEC", "ticker": "KXCPICORE-26DEC-T0.2", "series": "KXCPICORE", "strike_type": "greater", "floor_strike": 0.2, "yes_bid": 0.55, "yes_ask": 0.60},
            {"event_ticker": "KXCPICORE-26DEC", "ticker": "KXCPICORE-26DEC-T0.3", "series": "KXCPICORE", "strike_type": "greater", "floor_strike": 0.3, "yes_bid": 0.18, "yes_ask": 0.22},
        ]
        yoy_ev = {
            "id": "ev_core_yoy",
            "title": "US Annual Core CPI Inflation (YoY) in December 2026?",
            "endDate": "2027-01-14T13:30:00Z",
            "markets": [
                _make_pm_market("m_core_yoy_bad", "Will US Core CPI year-over-year in December 2026 be above 0.2%?", end_date="2027-01-14T13:30:00Z"),
            ],
        }
        sa_ev = {
            "id": "ev_sa_cpi",
            "title": "South Africa Annual Inflation Rate in December 2026?",
            "endDate": "2027-01-20T10:00:00Z",
            "markets": [
                _make_pm_market("m_sa_cpi", "Will South Africa annual inflation in December 2026 be above 3.2%?", end_date="2027-01-20T10:00:00Z"),
            ],
        }
        yoy_core_rows = [
            {"event_ticker": "KXCPICOREYOY-26DEC", "ticker": "KXCPICOREYOY-26DEC-T3.1", "series": "KXCPICOREYOY", "strike_type": "greater", "floor_strike": 3.1, "yes_bid": 0.80, "yes_ask": 0.84},
            {"event_ticker": "KXCPICOREYOY-26DEC", "ticker": "KXCPICOREYOY-26DEC-T3.2", "series": "KXCPICOREYOY", "strike_type": "greater", "floor_strike": 3.2, "yes_bid": 0.52, "yes_ask": 0.56},
            {"event_ticker": "KXCPICOREYOY-26DEC", "ticker": "KXCPICOREYOY-26DEC-T3.3", "series": "KXCPICOREYOY", "strike_type": "greater", "floor_strike": 3.3, "yes_bid": 0.20, "yes_ask": 0.24},
        ]
        yoy_headline_rows = [
            {"event_ticker": "KXCPIYOY-26DEC", "ticker": "KXCPIYOY-26DEC-T3.1", "series": "KXCPIYOY", "strike_type": "greater", "floor_strike": 3.1, "yes_bid": 0.78, "yes_ask": 0.82},
            {"event_ticker": "KXCPIYOY-26DEC", "ticker": "KXCPIYOY-26DEC-T3.2", "series": "KXCPIYOY", "strike_type": "greater", "floor_strike": 3.2, "yes_bid": 0.50, "yes_ask": 0.54},
            {"event_ticker": "KXCPIYOY-26DEC", "ticker": "KXCPIYOY-26DEC-T3.3", "series": "KXCPIYOY", "strike_type": "greater", "floor_strike": 3.3, "yes_bid": 0.18, "yes_ask": 0.22},
        ]
        books = {
            "m_core_yoy_bad_Y": _make_book(0.10, 0.15, token_id="m_core_yoy_bad_Y"),
            "m_core_yoy_bad_N": _make_book(0.85, 0.90, token_id="m_core_yoy_bad_N"),
            "m_sa_cpi_Y": _make_book(0.25, 0.30, token_id="m_sa_cpi_Y"),
            "m_sa_cpi_N": _make_book(0.70, 0.75, token_id="m_sa_cpi_N"),
            "m_core_yoy_ok_Y": _make_book(0.30, 0.34, token_id="m_core_yoy_ok_Y"),
            "m_core_yoy_ok_N": _make_book(0.66, 0.70, token_id="m_core_yoy_ok_N"),
        }
        with tempfile.TemporaryDirectory() as td:
            ar = arena.BarbellShadowArena(out_dir=Path(td))
            ar._post_maker_shadow_quote = MagicMock()
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={},
                kalshi_macro_pol_snap={"CPI_CORE": mom_rows, "CPI_YOY": yoy_headline_rows},
                fed_futures={},
                events=[yoy_ev, sa_ev],
                equity_pool=[],
                books=books,
                now_ts=now_ts,
            )
            self.assertNotIn("m_core_yoy_bad", ar._t17c_fair_prob_map)
            self.assertNotIn("m_sa_cpi", ar._t17c_fair_prob_map)

            # Now supply real `CPI_CORE_YOY` (`KXCPICOREYOY-26DEC`) and verify US Core CPI YoY matches cleanly
            yoy_ok_ev = {
                "id": "ev_core_yoy_ok",
                "title": "US Annual Core CPI Inflation (YoY) in December 2026?",
                "endDate": "2027-01-14T13:30:00Z",
                "markets": [
                    _make_pm_market("m_core_yoy_ok", "Will US Core CPI year-over-year in December 2026 be above 3.2%?", end_date="2027-01-14T13:30:00Z"),
                ],
            }
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={},
                kalshi_macro_pol_snap={"CPI_CORE": mom_rows, "CPI_CORE_YOY": yoy_core_rows},
                fed_futures={},
                events=[yoy_ok_ev],
                equity_pool=[],
                books=books,
                now_ts=now_ts,
            )
            self.assertIn("m_core_yoy_ok", ar._t17c_fair_prob_map)
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_core_yoy_ok"][0], 0.54, delta=0.03)

    def test_06_t17c_bls_inclusive_cpi_ranges_exact_buckets_and_dec_release_ym(self) -> None:
        now_ts = 1797360000.0  # Dec 15, 2026
        # Survival CDF on 0.1% BLS grid for December 2026 CPI releasing Jan 14, 2027 (`KXCPIYOY-26DEC`):
        # S(2.5)=0.90, S(2.6)=0.75, S(2.7)=0.50, S(2.8)=0.25, S(2.9)=0.12, S(3.1)=0.04
        cpi_yoy_rows = [
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 2.5, "yes_bid": 0.89, "yes_ask": 0.91},
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 2.6, "yes_bid": 0.74, "yes_ask": 0.76},
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 2.7, "yes_bid": 0.49, "yes_ask": 0.51},
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 2.8, "yes_bid": 0.24, "yes_ask": 0.26},
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 2.9, "yes_bid": 0.11, "yes_ask": 0.13},
            {"event_ticker": "KXCPIYOY-26DEC", "strike_type": "greater", "floor_strike": 3.1, "yes_bid": 0.03, "yes_ask": 0.05},
        ]
        # Non-overlapping Polymarket sibling brackets ("2.5% or lower", "between 2.6% and 2.8%", "between 2.9% and 3.1%")
        # -> inclusive `[2.6, 2.8]` means `2.6, 2.7, or 2.8` = `S(2.5) - S(2.8) = 0.90 - 0.25 = 0.65` (NOT `S(2.6)-S(2.8)=0.50`!)
        ev_cpi = {
            "id": "ev_dec_cpi",
            "title": "US Annual Inflation (CPI YoY) in December?",
            "endDate": "2027-01-14T13:30:00Z",
            "markets": [
                _make_pm_market("m_le_25", "Will US annual inflation in December be 2.5% or lower?", end_date="2027-01-14T13:30:00Z"),
                _make_pm_market("m_rng_26_28", "Will US annual inflation in December be between 2.6% and 2.8%?", end_date="2027-01-14T13:30:00Z"),
                _make_pm_market("m_rng_29_31", "Will US annual inflation in December be between 2.9% and 3.1%?", end_date="2027-01-14T13:30:00Z"),
                _make_pm_market("m_ex_27", "Will US annual inflation in December be 2.7%?", end_date="2027-01-14T13:30:00Z"),
            ],
        }
        books = {}
        for m in ev_cpi["markets"]:
            mid = m["id"]
            books[f"{mid}_Y"] = _make_book(0.20, 0.24, token_id=f"{mid}_Y")
            books[f"{mid}_N"] = _make_book(0.76, 0.80, token_id=f"{mid}_N")
        with tempfile.TemporaryDirectory() as td:
            ar = arena.BarbellShadowArena(out_dir=Path(td))
            ar._post_maker_shadow_quote = MagicMock()
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={},
                kalshi_macro_pol_snap={"CPI_YOY": cpi_yoy_rows},
                fed_futures={},
                events=[ev_cpi],
                equity_pool=[],
                books=books,
                now_ts=now_ts,
            )
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_le_25"][0], 0.10, delta=0.02)
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_rng_26_28"][0], 0.65, delta=0.03)
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_ex_27"][0], 0.25, delta=0.02)

    def test_07_t17c_fed_cut_count_400d_tte_hike_veto_0cuts_and_fomc_guards(self) -> None:
        # 1. Hike-regime fail-closed veto (`S(current_upper_rate_pct)[2] > 0.08`)
        hike_cdf = [
            (3.75, 0.92, 0.94, 0.96),
            (4.00, 0.72, 0.75, 0.78),
            (4.25, 0.38, 0.42, 0.46),
            (4.50, 0.12, 0.15, 0.18),  # S(4.50) upper = 0.18 > 0.08 -> material hike probability above 4.50%!
        ]
        self.assertIsNone(bss.derive_kxfed_cut_count_bounds(hike_cdf, current_upper_rate_pct=4.50, n_cuts=1, op="EXACT"))

        # 2. Pure cut/hold regime (`cur = 4.50%`, `S(4.50) <= 0.03 <= 0.08`): `0 cuts` maps to `AT_MOST` (`Rate >= 4.50`)
        cut_cdf = [
            (3.75, 0.80, 0.83, 0.86),
            (4.00, 0.52, 0.55, 0.58),
            (4.25, 0.20, 0.23, 0.26),
            (4.50, 0.01, 0.02, 0.03),
        ]
        b0 = bss.derive_kxfed_cut_count_bounds(cut_cdf, current_upper_rate_pct=4.50, n_cuts=0, op="EXACT")
        self.assertIsNotNone(b0)
        # Rate > 4.25 => 0 cuts (hold at 4.50 or negligible hike): midpoint ~ 0.23
        self.assertAlmostEqual(b0[1], 0.23, delta=0.02)

        # 3. Full-year 2027 cut count (`tte_d ~ 345d <= 400d`):
        #    - Vetoed on Dec 15, 2026 if Dec 18, 2026 FOMC (`KXFED-26DEC`) is still open ahead of Jan 1, 2027!
        #    - Allowed on Dec 20, 2026 (after 2026 FOMCs have settled) when `KXFED-27DEC` is present!
        ev_cuts_2027 = {
            "id": "ev_cuts_27",
            "title": "How many Fed rate cuts in 2027?",
            "endDate": "2027-12-16T19:00:00Z",
            "markets": [
                _make_pm_market(
                    "m_2cuts_27",
                    "Will there be 2 Fed rate cuts in 2027?",
                    group_title="2 (50 bps)",
                    end_date="2027-12-16T19:00:00Z",
                )
            ],
        }
        kxfed_27jan = [
            {"event_ticker": "KXFED-27JAN", "close_ts": 1801252800.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.00, "yes_bid": 0.96, "yes_ask": 0.98},
            {"event_ticker": "KXFED-27JAN", "close_ts": 1801252800.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.86, "yes_ask": 0.90},
            {"event_ticker": "KXFED-27JAN", "close_ts": 1801252800.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.50, "yes_bid": 0.01, "yes_ask": 0.03},
        ]
        kxfed_27dec = [
            {"event_ticker": "KXFED-27DEC", "close_ts": 1828983600.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 3.75, "yes_bid": 0.80, "yes_ask": 0.84},
            {"event_ticker": "KXFED-27DEC", "close_ts": 1828983600.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.00, "yes_bid": 0.45, "yes_ask": 0.50},
            {"event_ticker": "KXFED-27DEC", "close_ts": 1828983600.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.15, "yes_ask": 0.19},
            {"event_ticker": "KXFED-27DEC", "close_ts": 1828983600.0, "fetched_ts": 1797800000.0, "strike_type": "greater", "floor_strike": 4.50, "yes_bid": 0.01, "yes_ask": 0.03},
        ]
        kxfed_26dec_open = [
            {"event_ticker": "KXFED-26DEC", "close_ts": 1797620400.0, "fetched_ts": 1797360000.0, "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.85, "yes_ask": 0.89},
            {"event_ticker": "KXFED-26DEC", "close_ts": 1797620400.0, "fetched_ts": 1797360000.0, "strike_type": "greater", "floor_strike": 4.50, "yes_bid": 0.01, "yes_ask": 0.03},
        ]
        books = {
            "m_2cuts_27_Y": _make_book(0.14, 0.17, token_id="m_2cuts_27_Y"),
            "m_2cuts_27_N": _make_book(0.83, 0.86, token_id="m_2cuts_27_N"),
        }
        with tempfile.TemporaryDirectory() as td:
            ar = arena.BarbellShadowArena(out_dir=Path(td))
            ar._post_maker_shadow_quote = MagicMock()
            # (a) Dec 15, 2026 with `KXFED-26DEC` still open -> vetoed!
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={"KXFED": kxfed_26dec_open + kxfed_27jan + kxfed_27dec},
                kalshi_macro_pol_snap={"FED": [{"event_ticker": "KXFED-26DEC", "fed_bucket": "hold", "yes_bid": 0.86, "yes_ask": 0.90}]},
                fed_futures={"ZQ=F": 4.33},
                events=[ev_cuts_2027],
                equity_pool=[],
                books=books,
                now_ts=1797360000.0,
            )
            self.assertNotIn("m_2cuts_27", ar._t17c_fair_prob_map)

            # (b) Dec 20, 2026 (`1797800000.0`, after `KXFED-26DEC` settled) -> prices & posts 361d TTE shadow quote!
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={"KXFED": kxfed_27jan + kxfed_27dec},
                kalshi_macro_pol_snap={"FED": [{"event_ticker": "KXFED-27JAN", "fed_bucket": "hold", "yes_bid": 0.86, "yes_ask": 0.90}]},
                fed_futures={"ZQ=F": 4.33},
                events=[ev_cuts_2027],
                equity_pool=[],
                books=books,
                now_ts=1797800000.0,
            )
            self.assertIn("m_2cuts_27", ar._t17c_fair_prob_map)
            # 2 cuts from 4.50% => target 4.00% => S(3.75) - S(4.00) ~ 0.82 - 0.475 = 0.345
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_2cuts_27"][0], 0.345, delta=0.03)
            self.assertEqual(ar._post_maker_shadow_quote.call_count, 1)

    def test_08_t17c_fed_rate_path_barrier_veto_and_kalshi_cum_quote_045_spread_retention(self) -> None:
        # 1. `cum_quotes` retains 10c-spread (`0.44/0.54`, `wide_spread=True` from `>0.08` fetch tag) interior KXFED strikes
        rows_10c = [
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 3.75, "yes_bid": 0.86, "yes_ask": 0.90},
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 4.00, "yes_bid": 0.44, "yes_ask": 0.54, "wide_spread": True},
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.14, "yes_ask": 0.18},
        ]
        cdf_ok = arena._build_kalshi_event_survival_cdf(rows_10c)
        self.assertEqual([r[0] for r in cdf_ok], [3.75, 4.0, 4.25])

        # Extreme `>0.45` spread interior hole (`0.10/0.65`) must fail closed (`[]`) rather than probit-bridge across 4.00!
        rows_hole = [
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 3.75, "yes_bid": 0.86, "yes_ask": 0.90},
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 4.00, "yes_bid": 0.10, "yes_ask": 0.65, "wide_spread": True},
            {"event_ticker": "KXFED-27MAR", "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.14, "yes_ask": 0.18},
        ]
        self.assertEqual(arena._build_kalshi_event_survival_cdf(rows_hole), [])

        # 2. Path-barrier `"reach "` / `"hit "` / `"touch "` rejected on `FED_RATE_CDF`, while exact `"be 4.25%?"` prices `S(4.00)-S(4.25)`
        now_ts = 1797800000.0
        kxfed_mar = [
            {**r, "close_ts": now_ts + 40.0 * 86400.0, "fetched_ts": now_ts}
            for r in rows_10c
        ]
        ev_fed = {
            "id": "ev_mar_fomc",
            "title": "Fed Interest Rate after March 2027 FOMC Meeting?",
            "endDate": "2027-01-29T19:00:00Z",
            "markets": [
                _make_pm_market("m_reach_bad", "Will the Fed target rate reach 4.00% in Q1 2027?", end_date="2027-01-29T19:00:00Z"),
                _make_pm_market("m_exact_425", "Will the Fed upper bound target rate be 4.25%?", end_date="2027-01-29T19:00:00Z"),
            ],
        }
        books = {
            "m_reach_bad_Y": _make_book(0.20, 0.25, token_id="m_reach_bad_Y"),
            "m_reach_bad_N": _make_book(0.75, 0.80, token_id="m_reach_bad_N"),
            "m_exact_425_Y": _make_book(0.15, 0.18, token_id="m_exact_425_Y"),
            "m_exact_425_N": _make_book(0.82, 0.85, token_id="m_exact_425_N"),
        }
        with tempfile.TemporaryDirectory() as td:
            ar = arena.BarbellShadowArena(out_dir=Path(td))
            ar._post_maker_shadow_quote = MagicMock()
            ar._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={"KXFED": kxfed_mar},
                kalshi_macro_pol_snap={},
                fed_futures={},
                events=[ev_fed],
                equity_pool=[],
                books=books,
                now_ts=now_ts,
            )
            self.assertNotIn("m_reach_bad", ar._t17c_fair_prob_map)
            self.assertIn("m_exact_425", ar._t17c_fair_prob_map)
            # Exact 4.25% = RANGE(4.00, 4.25) = S(4.00) - S(4.25) ~ 0.49 - 0.16 = 0.33
            self.assertAlmostEqual(ar._t17c_fair_prob_map["m_exact_425"][0], 0.33, delta=0.03)

    def test_09_retired_shadow_rewards_arena_unit_and_qa_gate_registration(self) -> None:
        self.assertIn("polymarket-shadow-rewards-arena.service", dep.RETIRED_AUTO_ENABLE_SYSTEMD_UNITS)
        self.assertIn("tests/test_zero_trust_forensic_audit.py", dep.DEPLOY_MANIFEST)
        self.assertIn("tests/test_zero_trust_forensic_audit.py", dep.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertIn("tests/test_pcl189_recorder_liveness_lp2b_and_t17c_fixes.py", dep.DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl189_recorder_liveness_lp2b_and_t17c_fixes.py", dep.LOCAL_DEPLOYED_MODELS_QA_GATE)


if __name__ == "__main__":
    unittest.main()
