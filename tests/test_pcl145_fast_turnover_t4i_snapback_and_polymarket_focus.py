#!/usr/bin/env python3
"""
Unit & E2E verification suite for PCL-145:
  1. Permanent 100% Polymarket Focus: purge retired ForecastEx / IBKR Canada & STX Ontario Stage G
     cross-venue plans from `scripts/polymarket_daily_projections.py` and `FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md`.
  2. `T4I_CLOSING_HOUR_DRIFT` `<4h` Fast-Turnover `0%`-Fee Maker Hardening & Live Graduation Parity:
     - Unblocks `15m-60m` closing hour (`0.25h <= tte_h <= 12.0h`, sorting `<=4.0h` contracts #1).
     - Vetoes multi-day (`>12h`) lockups and creator/streamer marathon stunts (`Kai Cenat` 65h trap).
     - Emits `0%`-fee `POST_ONLY_MAKER` signals, records `p_yes_fair` into `barbell_live_fair_probs.json`,
       and recycles early via `early_recycle_bid_px`.
     - Live executor enforces `barbell_t4i_max_tte_hours = 4.0`, `POST_ONLY_MAKER` conversion, and
       `5.0`-share maker floor bump (`min($5.00, 4.5% NAV)`) on `$0.84-$0.95` rungs.
  3. `T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK` (`0%`-Fee Maker Revival of Dormant `P3`):
     - Fixes `180s` pre-fill TTL starvation (`quote_ttl_sec = 600.0`) across `180s-240s` full cycles.
     - Sets dynamic snapback `early_recycle_bid_px` (`p_side_fair - 1.0c`, `>= lim_px + 3.0c`) + `4.0h`
       `max_hold_recycle_sec` instead of `0.990` (`35d` hold-to-settlement).
     - Evaluates resting-quote fills, `<4h` snapback profit recycles, and `>=2`-flat-sibling shocks
       inside `45s` `run_live_fast_refresh()` with `0` live token displacement.
  4. Config key parity, pure LF (`0` CRLF), and Zero-Trust `PermissionGate == (True, [])`.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401, E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.polymarket_daily_projections as pdp  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t4i_closing_hour_drift,
    evaluate_t9l_sibling_validated_liquidity_snapback,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)


def _mk_book(
    tok: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 250.0,
    ask_sz: float = 250.0,
    ts: float = 1_797_000_000.0,
) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=((round(float(bid), 4), float(bid_sz)), (round(max(0.01, float(bid) - 0.01), 4), float(bid_sz))),
        asks=((round(float(ask), 4), float(ask_sz)), (round(min(0.99, float(ask) + 0.01), 4), float(ask_sz))),
        ts=float(ts),
    )


def _raw_book(
    tok: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 200.0,
    ask_sz: float = 200.0,
    ts: float = 1_797_000_000.0,
    tick_size: float = 0.01,
) -> dict:
    return {
        "asset_id": tok,
        "minimum_tick_size": f"{tick_size:.4f}",
        "bids": [{"price": f"{bid:.4f}", "size": f"{bid_sz:.2f}"}],
        "asks": [{"price": f"{ask:.4f}", "size": f"{ask_sz:.2f}"}],
        "_ws_ts": ts,
    }


class _DummyExecutor:
    def __init__(self, books_map: dict) -> None:
        self.dry_run = True
        self.auth_mode = "DRY_RUN"
        self._books = books_map
        self.orders: dict = {}
        self.posted_makers: list[dict] = []

    def get_market_book(self, token_id: str) -> dict:
        return dict(self._books.get(str(token_id)) or {})

    def post_maker_entry_order(self, **kwargs) -> dict:
        oid = f"ORD_MKR_{len(self.posted_makers) + 1}"
        px = float(kwargs["price"])
        notional = float(kwargs.get("notional_usd") or (float(kwargs.get("size", 5.0)) * px))
        sh = round(notional / max(1e-6, px), 4)
        rec = {"order_id": oid, "status": "LIVE", "price": px, "shares": sh, "size_matched": 0.0, **kwargs}
        self.orders[oid] = rec
        self.posted_makers.append(rec)
        return {"success": True, "orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def get_order_status(self, oid: str) -> dict:
        rec = self.orders.get(oid) or {}
        return {
            "status": rec.get("status", "LIVE"),
            "size_matched": rec.get("size_matched", 0.0),
            "price": rec.get("price", 0.0),
            "original_size": rec.get("shares", 0.0),
        }

    def cancel_order(self, oid: str) -> bool:
        if oid in self.orders:
            self.orders[oid]["status"] = "CANCELED"
        return True


class _DummyHarvester:
    def __init__(self, executor: _DummyExecutor, rb_overrides: dict, nav_usd: float = 138.65) -> None:
        self.executor = executor
        self.dry_run = True
        self.live_bankroll = float(nav_usd)
        self._last_known_collateral = float(nav_usd)
        self.total_account_equity = float(nav_usd)
        self.reconciled_nav_usd = float(nav_usd)
        self.risk_halt = False
        self.active_positions: dict = {}
        self.pending_entry_intents: dict = {}
        self.closed_positions: list = []
        self._grad_tourn_open_positions: dict = {}
        self._grad_tourn_active_quotes: dict = {}
        rb = dict(rb_overrides or {})
        self._riskless_boxes_cfg = rb
        self.holistic_config = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": rb})

    def _live_sleeve_graduation_stats(self, sleeve: str, asset: str | None = None) -> tuple[int, int, int, float]:
        return (0, 0, 0, 0.0)

    def save_state(self) -> None:
        pass


class TestPCL145FastTurnoverT4ISnapbackAndPolymarketFocus(unittest.TestCase):
    def test_01_retired_forecastex_and_stx_cross_venue_purged(self) -> None:
        proj_src = (REPO_ROOT / "scripts" / "polymarket_daily_projections.py").read_text(encoding="utf-8")
        self.assertNotIn("ForecastEx", proj_src)
        self.assertNotIn("STX Ontario", proj_src)

        payload = pdp.build_live_projections(days=35)
        note = str(payload.get("p75_jurisdiction_compliance_note") or "")
        self.assertNotIn("ForecastEx", note)
        self.assertNotIn("STX", note)
        self.assertIn("100%", note)
        self.assertIn("Polymarket", note)

        ff = payload["post_pcl141_full_fleet_projections"]
        for row in ff["day_by_day_schedule"]:
            ms = str(row.get("milestone_regime") or "")
            self.assertNotIn("Stage G", ms)
            self.assertNotIn("ForecastEx", ms)
            self.assertNotIn("STX", ms)

        rep_txt = (REPO_ROOT / "FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md").read_text(encoding="utf-8")
        self.assertNotIn("Adds uncorrelated `ForecastEx / IBKR Canada`", rep_txt)
        self.assertNotIn("& `CA-ON`-legal `Stage G` evaluation", rep_txt)
        self.assertIn("Permanently Retired per Owner Directive", rep_txt)

    def test_02_t4i_unblocks_sub60m_closing_hour_vetoes_65h_stunts_and_emits_maker(self) -> None:
        now_ts = datetime(2026, 12, 11, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        yb = _mk_book("y_cl", 0.87, 0.89, bid_sz=500.0, ask_sz=80.0, ts=now_ts)
        nb = _mk_book("n_cl", 0.11, 0.13, bid_sz=80.0, ask_sz=500.0, ts=now_ts)

        # 1) Streamer/marathon stunt (`Kai Cenat` trap) is hard-blocked even at 2h TTE
        self.assertIsNone(
            evaluate_t4i_closing_hour_drift(
                event_id="ev_stunt",
                market_id="7679429",
                question="Will Kai Cenat finish his Marvel movie marathon by December 11?",
                tte_hours=2.0,
                uma_status="",
                yes_book=nb,
                no_book=yb,
                dp5m_yes=0.0,
                dp5m_no=0.01,
                volume_usd=35_000.0,
                fees_enabled=True,
                fee_type="culture_fees",
            )
        )

        # 2) True closing-hour `<60m` (`0.50h` = 30m) market is UNBLOCKED & supports 0%-fee POST_ONLY_MAKER
        c_mkr = evaluate_t4i_closing_hour_drift(
            event_id="ev_30m",
            market_id="m_30m",
            question="Will Senate confirm nominee X before 16:30 UTC?",
            tte_hours=0.50,
            uma_status="",
            yes_book=yb,
            no_book=nb,
            dp5m_yes=0.01,
            dp5m_no=-0.01,
            volume_usd=25_000.0,
            fees_enabled=True,
            fee_type="politics_fees",
            maker_only=True,
        )
        self.assertIsNotNone(c_mkr)
        assert c_mkr is not None
        self.assertEqual(c_mkr["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_mkr["fee_type"], "zero_fee_maker")
        self.assertAlmostEqual(c_mkr["limit_px"], 0.88, places=4)
        self.assertGreaterEqual(c_mkr["early_recycle_bid_px"], 0.905)

        # 3) Selector sorts `<= 4.0h` closing-hour contracts ahead of `8h` contracts and blocks `65h` lockups when `max_tte_hours=12`
        end_30m = datetime.fromtimestamp(now_ts + 1800.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_8h = datetime.fromtimestamp(now_ts + 8.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_65h = datetime.fromtimestamp(now_ts + 65.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sel = bsa.select_closing_drift_markets(
            [
                {
                    "id": "ev_mix",
                    "title": "Policy Votes",
                    "markets": [
                        {"id": "M_8H", "question": "Vote A passes?", "outcomes": ["Yes", "No"], "clobTokenIds": ["y8", "n8"], "endDate": end_8h, "volumeNum": 90_000.0, "outcomePrices": '["0.89", "0.11"]'},
                        {"id": "M_30M", "question": "Vote B passes?", "outcomes": ["Yes", "No"], "clobTokenIds": ["y30", "n30"], "endDate": end_30m, "volumeNum": 15_000.0, "outcomePrices": '["0.89", "0.11"]'},
                        {"id": "M_65H", "question": "Vote C passes?", "outcomes": ["Yes", "No"], "clobTokenIds": ["y65", "n65"], "endDate": end_65h, "volumeNum": 120_000.0, "outcomePrices": '["0.89", "0.11"]'},
                    ],
                }
            ],
            now_ts,
            min_tte_hours=0.25,
            max_tte_hours=12.0,
        )
        self.assertEqual([m["id"] for m in sel], ["M_30M", "M_8H"])

        # 4) Arena records live fair prob sidecar & blocks >12h standalone drift
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_30m = {
                "id": "M_30M",
                "conditionId": "0x" + "1" * 64,
                "question": "Vote B passes?",
                "outcomes": ["Yes", "No"],
                "clobTokenIds": ["y_cl", "n_cl"],
                "endDate": end_30m,
                "volumeNum": 20_000.0,
                "feesEnabled": True,
                "feeType": "politics_fees",
            }
            m_65h = dict(m_30m, id="M_65H", endDate=end_65h)
            arena._price_hist["y_cl"] = (now_ts - 240.0, 0.875)
            arena._price_hist["n_cl"] = (now_ts - 240.0, 0.125)
            arena._eval_t4i_closing_drift_market(m_65h, eid="ev_65", books={"y_cl": yb, "n_cl": nb}, now_ts=now_ts)
            self.assertEqual(len(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 0)

            arena._eval_t4i_closing_drift_market(m_30m, eid="ev_30", books={"y_cl": yb, "n_cl": nb}, now_ts=now_ts)
            self.assertEqual(len(arena.state["tracks"]["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 1)
            arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertIn("M_30M", fp_doc["markets"])
            sigs = [
                json.loads(ln)
                for ln in (Path(td) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            t4i_sigs = [s for s in sigs if s["track_id"] == "T4I_CLOSING_HOUR_DRIFT"]
            self.assertEqual(len(t4i_sigs), 1)
            self.assertEqual(t4i_sigs[0]["execution_mode"], "POST_ONLY_MAKER")

    def test_03_t9l_600s_ttl_45s_fast_refresh_fill_and_sub4h_snapback_recycle(self) -> None:
        # `run_live_fast_refresh()` reads wall-clock `time.time()`, so anchor `t0` relative to `time.time()`
        # (`t1 = t0 + 180s = now - 60s << 600s` TTL) so this E2E test stays deterministic in every future year.
        t0 = round(time.time() - 240.0, 3)
        yb = _mk_book("ys1", 0.35, 0.41, ts=t0)
        nb = _mk_book("ns1", 0.59, 0.65, ts=t0)
        c_9l = evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_S1",
            market_id="MS1",
            question="Will Alice win nomination?",
            hour_tag="20261211T16",
            mid_prev=0.50,
            mid_now=0.38,
            sibling_abs_moves=[0.004, 0.006],
            yes_book=yb,
            no_book=nb,
            volume_delta_usd=500.0,
            volume_24h_usd=24_000.0,
            tte_hours=48.0,
            fees_enabled=False,
            fee_type="politics_fees",
            uma_status="",
            nav_usd=138.65,
        )
        self.assertIsNotNone(c_9l)
        assert c_9l is not None
        self.assertEqual(c_9l["quote_ttl_sec"], 600.0)
        # Snapback target must recycle around ~0.448 (NOT 0.990!)
        self.assertLess(c_9l["early_recycle_bid_px"], 0.55)
        self.assertGreaterEqual(c_9l["early_recycle_bid_px"], c_9l["limit_px"] + 0.030 - 1e-9)
        self.assertEqual(c_9l["max_hold_recycle_sec"], 14400.0)

        # Full E2E: Cycle 1 baseline -> Cycle 2 (+220s > old 180s!) shock posts quote -> 45s fast refresh fills -> 45s fast refresh recycles!
        end_2d = datetime.fromtimestamp(t0 + 2 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=300.0)
            ev_snap = {
                "id": "EV_SNAP_FAST",
                "title": "Nomination Race",
                "negRisk": True,
                "markets": [
                    {"id": "MS1", "conditionId": "0x" + "a" * 64, "question": "Will Alice win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS1", "NS1"], "endDate": end_2d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                    {"id": "MS2", "conditionId": "0x" + "b" * 64, "question": "Will Bob win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS2", "NS2"], "endDate": end_2d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                    {"id": "MS3", "conditionId": "0x" + "c" * 64, "question": "Will Carol win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS3", "NS3"], "endDate": end_2d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                ],
            }
            b0 = {
                "YS1": _mk_book("YS1", 0.49, 0.51, ts=t0), "NS1": _mk_book("NS1", 0.49, 0.51, ts=t0),
                "YS2": _mk_book("YS2", 0.29, 0.31, ts=t0), "NS2": _mk_book("NS2", 0.69, 0.71, ts=t0),
                "YS3": _mk_book("YS3", 0.19, 0.21, ts=t0), "NS3": _mk_book("NS3", 0.79, 0.81, ts=t0),
            }
            arena.run_cycle_with_data(
                now_ts=t0, top_events=[ev_snap], flb_events=[ev_snap], newest_markets=[], disputed_markets=[],
                books=b0, deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            # +180s: MS1 crashes 0.50 -> 0.38 while MS2 & MS3 stay flat -> posts resting T9L quote
            t1 = t0 + 180.0
            b1 = dict(b0, YS1=_mk_book("YS1", 0.35, 0.41, ts=t1), NS1=_mk_book("NS1", 0.59, 0.65, ts=t1))
            arena.run_cycle_with_data(
                now_ts=t1, top_events=[ev_snap], flb_events=[ev_snap], newest_markets=[], disputed_markets=[],
                books=b1, deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            tr_9l = arena.state["tracks"]["T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK"]
            self.assertEqual(len(tr_9l["resting_quotes"]), 1)
            rq = next(iter(tr_9l["resting_quotes"].values()))
            lim_px = float(rq["limit_px"])
            rec_target = float(rq["early_recycle_bid_px"])

            # Seed refresh context and run 45s fast refresh where impatient seller touches `lim_px` (without >=2c mid drop)
            arena._last_live_refresh_ctx = {"saved_ts": t1, "live_tokens": ["YS2", "NS2"], "t5j_events": [ev_snap]}
            b_fill = dict(
                b1,
                YS1=_mk_book("YS1", round(lim_px - 0.01, 4), lim_px, ts=t1 + 45.0),
                NS1=_mk_book("NS1", round(1.0 - lim_px, 4), round(1.01 - lim_px, 4), ts=t1 + 45.0),
            )
            arena.run_live_fast_refresh(books_override=b_fill)
            self.assertEqual(len(tr_9l["resting_quotes"]), 0)
            self.assertEqual(len(tr_9l["open_positions"]), 1)

            # Next 45s fast refresh: book snaps back to `rec_target + 0.01` -> recycles profit immediately in <2 minutes!
            b_rec = dict(
                b1,
                YS1=_mk_book("YS1", round(rec_target + 0.01, 4), round(rec_target + 0.03, 4), ts=t1 + 90.0),
                NS1=_mk_book("NS1", round(0.97 - rec_target, 4), round(0.99 - rec_target, 4), ts=t1 + 90.0),
            )
            arena.run_live_fast_refresh(books_override=b_rec)
            self.assertEqual(len(tr_9l["open_positions"]), 0)
            self.assertEqual(len(tr_9l["closed_trades"]), 1)
            closed = tr_9l["closed_trades"][0]
            self.assertTrue(str(closed["exit_reason"]).startswith("EARLY_RECYCLE_"))
            self.assertGreater(closed["realized_pnl_15x_usd"], 0.0)

    def test_04_live_executor_t4i_4h_cap_maker_conversion_and_5share_floor_bump(self) -> None:
        now_ts = datetime(2026, 12, 11, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sig_file = tmp / "live_graduated_signals.jsonl"
            fp_file = tmp / "barbell_live_fair_probs.json"
            fp_file.write_text(
                json.dumps(
                    {
                        "updated_ts": now_ts,
                        "markets": {
                            "M_4I_OK": {
                                "p_yes": 0.935,
                                "ts": now_ts,
                                "track_id": "T4I_CLOSING_HOUR_DRIFT",
                                "by_track": {"T4I_CLOSING_HOUR_DRIFT": {"p_yes": 0.935, "ts": now_ts}},
                            },
                            "M_4I_LONG": {
                                "p_yes": 0.935,
                                "ts": now_ts,
                                "track_id": "T4I_CLOSING_HOUR_DRIFT",
                                "by_track": {"T4I_CLOSING_HOUR_DRIFT": {"p_yes": 0.935, "ts": now_ts}},
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            # At $138.65 NAV, 3.0% canary = $4.16, which is < 5.0 * $0.88 ($4.40)!
            # Signal 1 (`tte_days = 0.50` = 12h > `barbell_t4i_max_tte_hours=4.0`) MUST be rejected;
            # Signal 2 (`tte_days = 0.10` = 2.4h <= 4.0h, legacy TAKER) MUST auto-convert to POST_ONLY_MAKER
            # and bump cleanly to $4.40 (5.0 shares <= min($5.00, 4.5% * $138.65 = $6.24))!
            sigs = [
                {
                    "source": "BARBELL",
                    "track_id": "T4I_CLOSING_HOUR_DRIFT",
                    "signal_id": "S_4I_LONG",
                    "emitted_ts": now_ts,
                    "market_id": "M_4I_LONG",
                    "condition_id": "0x" + "1" * 64,
                    "event_id": "EV_LONG",
                    "cluster_id": "DRIFT:EV_LONG",
                    "factor_key": "DRIFT:EV_LONG",
                    "question": "Will vote pass tomorrow?",
                    "side": "YES",
                    "token_id": "TOK_LONG",
                    "execution_mode": "TAKER",
                    "limit_px": 0.89,
                    "p_side_model": 0.935,
                    "p_yes_fair": 0.935,
                    "edge_bps": 350.0,
                    "tte_days": 0.50,
                    "end_ts": now_ts + 12.0 * 3600.0,
                    "fee_rate": 0.02,
                    "fee_exponent": 1.0,
                    "suggested_notional_usd": 4.00,
                },
                {
                    "source": "BARBELL",
                    "track_id": "T4I_CLOSING_HOUR_DRIFT",
                    "signal_id": "S_4I_OK",
                    "emitted_ts": now_ts,
                    "market_id": "M_4I_OK",
                    "condition_id": "0x" + "2" * 64,
                    "event_id": "EV_OK",
                    "cluster_id": "DRIFT:EV_OK",
                    "factor_key": "DRIFT:EV_OK",
                    "question": "Will vote pass in 2 hours?",
                    "side": "YES",
                    "token_id": "TOK_OK",
                    "execution_mode": "TAKER",
                    "limit_px": 0.89,
                    "p_side_model": 0.935,
                    "p_yes_fair": 0.935,
                    "edge_bps": 350.0,
                    "tte_days": 0.10,
                    "end_ts": now_ts + 2.4 * 3600.0,
                    "fee_rate": 0.02,
                    "fee_exponent": 1.0,
                    "suggested_notional_usd": 4.00,
                },
            ]
            sig_file.write_text("\n".join(json.dumps(s) for s in sigs) + "\n", encoding="utf-8")

            ex = _DummyExecutor(
                {
                    "TOK_LONG": _raw_book("TOK_LONG", 0.88, 0.89, ts=now_ts),
                    "TOK_OK": _raw_book("TOK_OK", 0.88, 0.89, ts=now_ts),
                    "TOK_9L": _raw_book("TOK_9L", 0.84, 0.86, ts=now_ts),
                }
            )
            harv = _DummyHarvester(
                ex,
                rb_overrides={
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": [
                        "T4I_CLOSING_HOUR_DRIFT",
                        "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
                    ],
                    "graduated_wave1_allowed_barbell_tracks": [
                        "T4I_CLOSING_HOUR_DRIFT",
                        "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
                    ],
                    "barbell_track_nav_pct_overrides": {
                        "T4I_CLOSING_HOUR_DRIFT": 0.03,
                        "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": 0.03,
                    },
                    "barbell_t4i_maker_only_live": True,
                    "barbell_t4i_max_tte_hours": 4.0,
                    "barbell_t9l_max_tte_days": 7.0,
                },
                nav_usd=138.65,
            )
            sigs.append(
                {
                    "source": "BARBELL",
                    "track_id": "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
                    "signal_id": "S_9L_OK",
                    "emitted_ts": now_ts,
                    "market_id": "M_9L_OK",
                    "condition_id": "0x" + "3" * 64,
                    "event_id": "EV_9L",
                    "cluster_id": "SNAP:EV_9L",
                    "factor_key": "MICRO_SNAP:EV_9L",
                    "question": "Will candidate snap back?",
                    "side": "NO",
                    "token_id": "TOK_9L",
                    "execution_mode": "POST_ONLY_MAKER",
                    "limit_px": 0.85,
                    "p_side_model": 0.90,
                    "p_yes_fair": 0.10,
                    "edge_bps": 500.0,
                    "tte_days": 2.0,
                    "end_ts": now_ts + 2.0 * 86400.0,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "suggested_notional_usd": 4.00,
                }
            )
            sig_file.write_text("\n".join(json.dumps(s) for s in sigs) + "\n", encoding="utf-8")
            step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts,
                barbell_signals_path=sig_file,
                fair_probs_path=fp_file,
                meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertNotIn("M_4I_LONG", harv._grad_tourn_active_quotes)
            self.assertIn("M_4I_OK", harv._grad_tourn_active_quotes)
            self.assertIn("M_9L_OK", harv._grad_tourn_active_quotes)
            q_4i = harv._grad_tourn_active_quotes["M_4I_OK"]
            q_9l = harv._grad_tourn_active_quotes["M_9L_OK"]
            self.assertAlmostEqual(float(q_4i["limit_px"]), 0.88, places=4)
            self.assertGreaterEqual(float(q_4i["shares"]), 5.0 - 1e-6)
            self.assertAlmostEqual(float(q_9l["limit_px"]), 0.85, places=4)
            self.assertGreaterEqual(float(q_9l["shares"]), 5.0 - 1e-6)

    def test_05_config_key_parity_pure_lf_and_permission_gate(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))
        self.assertTrue(rb["barbell_t4i_maker_only_live"])
        self.assertAlmostEqual(float(rb["barbell_t4i_max_tte_hours"]), 4.0, places=3)
        self.assertAlmostEqual(float(rb["barbell_t9l_max_tte_days"]), 7.0, places=3)

        pg = PermissionGate()
        self.assertEqual(pg.inspect_config_envelope(cfg, cfg), (True, []))

        modified = [
            "config/polymarket_strategy_and_risk.json",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/polymarket_daily_projections.py",
            "FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT.md",
            "tests/test_pcl145_fast_turnover_t4i_snapback_and_polymarket_focus.py",
        ]
        for rel in modified:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(pg.inspect_candidate_diff(modified, ""), (True, []))


if __name__ == "__main__":
    unittest.main()
