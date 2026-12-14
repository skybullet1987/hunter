#!/usr/bin/env python3
"""
PCL-112 Verification Suite:
  1. Queue-ahead snapshot helper (`compute_bid_queue_ahead_shares`) & `_route_r0_candidate` stamping.
  2. Honest zero-lookahead intracycle trade-tape evaluator (`evaluate_resting_buy_tape_fill`):
     - Strict timestamp window (`opened_ts < t_ts <= cutoff_ts`, rejecting same-second ambiguity)
     - Direct & mirrored binary complement trade-through (`TAPE_TRADE_THROUGH`)
     - Queue-aware FIFO drain (`TAPE_FIFO_QUEUE`) with tx-hash deduplication
     - Legacy quote fail-closed (`queue_ahead_shares=None` blocks FIFO touch, allows trade-through only)
  3. `_process_r0_resting_quotes`: fills intracycle before `TTL_EXPIRED` when full cycle wakes up late,
     still runs full hedge sweep / honest `R0_ANCHOR_UNHEDGED_UNWIND`, classifies zero-tape/above-limit
     diagnostics without mutating `unfilled_reasons["TTL_EXPIRED"]`.
  4. `run_live_fast_refresh`: appends active `R0` anchor+hedge tokens strictly after the 650 live slice,
     evaluates `R0` resting quotes deterministically with zero HTTP calls under `books_override`, and
     never rewrites full `barbell_shadow_state.json`.
  5. `fetch_clob_recent_trades_by_condition`: batch chunking, validation, deduplication, fail-soft.
  6. `classify_track_silence_ttl` & `evaluate_barbell_graduation`: wave-aware `SOAKING` (<72h),
     `OK_QUIET` (3-7d), `AUDIT_PARSER` (7-14d), `PAUSE_CANDIDATE` (>=14d), `SIGNALS_NO_FILLS`,
     `SIGNALS_NO_FILLS_AUDIT`, `STALE_AUDIT`, `STALE_PAUSE_CANDIDATE`, `PAUSED`, `PAUSED_DRAINING`,
     `RETIRED_STRUCTURAL`, synthetic-timestamp non-distortion, DSR `n_trials == len(TRACK_IDS)` preservation,
     and Markdown Section 4 rendering.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: E402, F401
from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import evaluate_barbell_graduation as ebg  # noqa: E402


class TestPCL112R0IntracycleFillAndSilenceTTL(unittest.TestCase):
    def test_01_compute_bid_queue_ahead_shares(self) -> None:
        bk = bsa.L2BookSnapshot(
            token_id="tok_a",
            bids=[(0.52, 40.0), (0.51, 60.0), (0.50, 100.0)],
            asks=[(0.54, 80.0)],
            ts=1000.0,
        )
        # Strict price improvement above best bid -> Rank #1 FIFO (0 ahead)
        self.assertEqual(bsa.compute_bid_queue_ahead_shares(bk, 0.53), 0.0)
        # Joining best bid -> 40 shares ahead
        self.assertEqual(bsa.compute_bid_queue_ahead_shares(bk, 0.52), 40.0)
        # Buried at 0.51 -> 40 + 60 = 100 shares ahead
        self.assertEqual(bsa.compute_bid_queue_ahead_shares(bk, 0.51), 100.0)
        # Missing book or invalid limit -> None (fail-closed FIFO)
        self.assertIsNone(bsa.compute_bid_queue_ahead_shares(None, 0.52))
        self.assertIsNone(bsa.compute_bid_queue_ahead_shares(bk, 0.0))
        self.assertIsNone(bsa.compute_bid_queue_ahead_shares(bk, 1.0))

    def test_02_tape_fill_strict_zero_lookahead_and_cutoff(self) -> None:
        opened = 1_796_755_000.3
        cutoff = opened + 900.0
        trades = [
            # Prior trade before quote posted -> ignored
            {"condition_id": "0xaaaa1111", "token_id": "T_NO", "side": "SELL", "price": 0.40, "size": 500.0, "timestamp": opened - 5.0, "tx_hash": "0x1"},
            # Same-second integer timestamp (<= opened_ts=*.3) -> ambiguous, MUST be ignored!
            {"condition_id": "0xaaaa1111", "token_id": "T_NO", "side": "SELL", "price": 0.40, "size": 500.0, "timestamp": 1_796_755_000.0, "tx_hash": "0x2"},
            # After TTL cutoff -> MUST be ignored!
            {"condition_id": "0xaaaa1111", "token_id": "T_NO", "side": "SELL", "price": 0.40, "size": 500.0, "timestamp": cutoff + 1.0, "tx_hash": "0x3"},
        ]
        res = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xaaaa1111",
            limit_px=0.50,
            target_shares=20.0,
            queue_ahead_shares=0.0,
            opened_ts=opened,
            cutoff_ts=cutoff,
            condition_trades=trades,
        )
        self.assertFalse(res["filled"])
        self.assertEqual(res["trades_in_window"], 0)
        self.assertEqual(res["diag_bucket"], "TAPE_ZERO_VOL")

    def test_03_tape_trade_through_direct_and_complement(self) -> None:
        t0 = 1_796_755_000.0
        # Direct BUY trade strictly below limit_px proves ask crossed below our bid -> trade-through
        r_dir = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xaaaa1111",
            limit_px=0.50,
            target_shares=25.0,
            queue_ahead_shares=None,  # Even legacy quote with unknown queue fills on strict trade-through!
            opened_ts=t0,
            cutoff_ts=t0 + 900.0,
            condition_trades=[
                {"condition_id": "0xaaaa1111", "token_id": "T_NO", "side": "BUY", "price": 0.49, "size": 2.0, "timestamp": t0 + 120.0, "tx_hash": "0xa"}
            ],
        )
        self.assertTrue(r_dir["filled"])
        self.assertEqual(r_dir["fill_source"], "TAPE_TRADE_THROUGH")
        self.assertEqual(r_dir["fill_event_ts"], t0 + 120.0)

        # Complement YES traded at 0.52 -> implied NO = 0.48 < 0.50 -> trade-through
        r_comp = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xaaaa1111",
            limit_px=0.50,
            target_shares=25.0,
            queue_ahead_shares=100.0,
            opened_ts=t0,
            cutoff_ts=t0 + 900.0,
            condition_trades=[
                {"condition_id": "0xaaaa1111", "token_id": "T_YES", "side": "BUY", "price": 0.52, "size": 10.0, "timestamp": t0 + 200.0, "tx_hash": "0xb"}
            ],
        )
        self.assertTrue(r_comp["filled"])
        self.assertEqual(r_comp["fill_source"], "TAPE_TRADE_THROUGH")

    def test_04_tape_fifo_queue_dedup_and_legacy_guard(self) -> None:
        t0 = 1_796_755_000.0
        trades = [
            # Direct BUY at exact limit_px does NOT drain resting BUY bid queue
            {"condition_id": "0xbbbb2222", "token_id": "T_NO", "side": "BUY", "price": 0.60, "size": 500.0, "timestamp": t0 + 10.0, "tx_hash": "0x1"},
            # Direct SELL at 0.60 drains 30 shares (duplicate tx row must NOT double-count!)
            {"condition_id": "0xbbbb2222", "token_id": "T_NO", "side": "SELL", "price": 0.60, "size": 30.0, "timestamp": t0 + 20.0, "tx_hash": "0x2"},
            {"condition_id": "0xbbbb2222", "token_id": "T_NO", "side": "SELL", "price": 0.60, "size": 30.0, "timestamp": t0 + 20.0, "tx_hash": "0x2"},
            # Complement BUY YES at 0.40 (= mint-match BUY NO at 0.60) drains 25 more -> total 55
            {"condition_id": "0xbbbb2222", "token_id": "T_YES", "side": "BUY", "price": 0.40, "size": 25.0, "timestamp": t0 + 45.0, "tx_hash": "0x3"},
        ]
        # Need 40 ahead + 20 target = 60 -> 55 is partial!
        r_part = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xbbbb2222",
            limit_px=0.60,
            target_shares=20.0,
            queue_ahead_shares=40.0,
            opened_ts=t0,
            cutoff_ts=t0 + 900.0,
            condition_trades=trades,
        )
        self.assertFalse(r_part["filled"])
        self.assertEqual(r_part["queue_drain_shares"], 55.0)
        self.assertEqual(r_part["diag_bucket"], "TAPE_PARTIAL_QUEUE")

        # Need 35 ahead + 20 target = 55 -> exact FIFO fill!
        r_ok = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xbbbb2222",
            limit_px=0.60,
            target_shares=20.0,
            queue_ahead_shares=35.0,
            opened_ts=t0,
            cutoff_ts=t0 + 900.0,
            condition_trades=trades,
        )
        self.assertTrue(r_ok["filled"])
        self.assertEqual(r_ok["fill_source"], "TAPE_FIFO_QUEUE")
        self.assertEqual(r_ok["fill_event_ts"], t0 + 45.0)

        # Legacy quote (`queue_ahead_shares=None`) MUST NOT fill on exact-limit touch
        r_leg = bsa.evaluate_resting_buy_tape_fill(
            quote_token_id="T_NO",
            condition_id="0xbbbb2222",
            limit_px=0.60,
            target_shares=20.0,
            queue_ahead_shares=None,
            opened_ts=t0,
            cutoff_ts=t0 + 900.0,
            condition_trades=trades,
        )
        self.assertFalse(r_leg["filled"])

    def test_05_r0_anchor_box_fills_intracycle_before_ttl_and_honest_unwind(self) -> None:
        t0 = 1_796_755_000.0
        cid_ok = "0x1111222233334444"
        cid_uw = "0x5555666677778888"
        tid = "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tr = arena.state["tracks"][tid]
            tr["resting_quotes"]["q_fill"] = {
                "track_id": tid,
                "market_id": "m_fill",
                "condition_id": cid_ok,
                "cluster_id": "R0_UFC:1",
                "side": "NO",
                "token_id": "a_fill",
                "limit_px": 0.40,
                "entry_px": 0.96,
                "shares": 10.0,
                "queue_ahead_shares": 5.0,
                "opened_ts": t0,
                "quote_ttl_sec": 900.0,
                "r0_structure": "MULTI_LEG_BOX",
                "max_box_cost_net": 0.985,
                "hedge_leg": {"token_id": "h_fill", "market_id": "mh_fill", "fee_rate": 0.0, "fee_exponent": 1.0},
                "legs": [
                    {"token_id": "a_fill", "market_id": "m_fill", "side": "NO"},
                    {"token_id": "h_fill", "market_id": "mh_fill", "side": "YES", "fee_rate": 0.0, "fee_exponent": 1.0},
                ],
            }
            tr["resting_quotes"]["q_unwind"] = {
                "track_id": tid,
                "market_id": "m_uw",
                "condition_id": cid_uw,
                "cluster_id": "R0_UFC:2",
                "side": "NO",
                "token_id": "a_uw",
                "limit_px": 0.40,
                "entry_px": 0.96,
                "shares": 10.0,
                "queue_ahead_shares": 0.0,
                "opened_ts": t0,
                "quote_ttl_sec": 900.0,
                "r0_structure": "MULTI_LEG_BOX",
                "max_box_cost_net": 0.985,
                "hedge_leg": {"token_id": "h_uw", "market_id": "mh_uw", "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            books = {
                # Snapshot ask stayed ABOVE 0.40 on both (snapshot polling would have been 100% blind!)
                "a_fill": bsa.L2BookSnapshot("a_fill", [(0.40, 20.0)], [(0.43, 50.0)], t0 + 1020.0),
                "h_fill": bsa.L2BookSnapshot("h_fill", [(0.54, 50.0)], [(0.56, 100.0)], t0 + 1020.0),
                "a_uw": bsa.L2BookSnapshot("a_uw", [(0.37, 50.0)], [(0.42, 50.0)], t0 + 1020.0),
                "h_uw": bsa.L2BookSnapshot("h_uw", [(0.60, 50.0)], [(0.63, 100.0)], t0 + 1020.0),
            }
            tape = {
                cid_ok: [{"condition_id": cid_ok, "token_id": "a_fill", "side": "SELL", "price": 0.40, "size": 20.0, "timestamp": t0 + 700.0, "tx_hash": "0xf1"}],
                cid_uw: [{"condition_id": cid_uw, "token_id": "a_uw", "side": "SELL", "price": 0.38, "size": 15.0, "timestamp": t0 + 750.0, "tx_hash": "0xf2"}],
            }
            # Wake up LATE at t0 + 1020s (> 900s TTL): trades printed at +700s/+750s MUST still process!
            arena._process_resting_quotes(books, t0 + 1020.0, r0_trades_by_condition=tape)
            self.assertEqual(len(tr["resting_quotes"]), 0)
            self.assertEqual(len(tr["open_positions"]), 1)
            opened = next(iter(tr["open_positions"].values()))
            self.assertEqual(opened["fill_source"], "TAPE_FIFO_QUEUE")
            self.assertEqual(len(tr["closed_trades"]), 1)
            unwound = tr["closed_trades"][0]
            self.assertEqual(unwound["exit_reason"], "R0_ANCHOR_UNHEDGED_UNWIND")
            self.assertEqual(unwound["fill_source"], "TAPE_TRADE_THROUGH")
            self.assertLess(unwound["realized_pnl_usd"], 0.0)
            self.assertEqual(tr["fill_sources"]["TAPE_FIFO_QUEUE"], 1)
            self.assertEqual(tr["fill_sources"]["TAPE_TRADE_THROUGH"], 1)

    def test_06_zero_tape_and_above_limit_diagnostics_preserve_ttl_counter(self) -> None:
        t0 = 1_796_755_000.0
        cid_zero = "0xaaaa000011112222"
        cid_hi = "0xbbbb000011112222"
        tid = "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tr = arena.state["tracks"][tid]
            tr["resting_quotes"]["q_zero"] = {
                "token_id": "t_z", "condition_id": cid_zero, "opened_ts": t0,
                "quote_ttl_sec": 900.0, "limit_px": 0.94, "shares": 10.0, "queue_ahead_shares": 0.0,
                "r0_structure": "SINGLE_LEG",
            }
            tr["resting_quotes"]["q_hi"] = {
                "token_id": "t_h", "condition_id": cid_hi, "opened_ts": t0,
                "quote_ttl_sec": 900.0, "limit_px": 0.94, "shares": 10.0, "queue_ahead_shares": 0.0,
                "r0_structure": "SINGLE_LEG",
            }
            books = {
                "t_z": bsa.L2BookSnapshot("t_z", [(0.93, 50.0)], [(0.96, 50.0)], t0 + 950.0),
                "t_h": bsa.L2BookSnapshot("t_h", [(0.94, 50.0)], [(0.96, 50.0)], t0 + 950.0),
            }
            tape = {
                cid_zero: [],
                cid_hi: [{"condition_id": cid_hi, "token_id": "t_h", "side": "BUY", "price": 0.96, "size": 50.0, "timestamp": t0 + 300.0, "tx_hash": "0xh1"}],
            }
            arena._process_resting_quotes(books, t0 + 950.0, r0_trades_by_condition=tape)
            self.assertEqual(tr["unfilled_reasons"].get("TTL_EXPIRED"), 2)
            self.assertEqual(tr["r0_tape_diag"].get("TAPE_ZERO_VOL"), 1)
            self.assertEqual(tr["r0_tape_diag"].get("TAPE_ABOVE_LIMIT"), 1)
            self.assertEqual(len(tr["open_positions"]), 0)

    def test_07_fast_refresh_checks_r0_quotes_without_displacing_live_or_http(self) -> None:
        tid = "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX"
        cid = "0xdeadbeef12345678"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.persist()
            mtime_before = arena.state_path.stat().st_mtime_ns
            now_approx = arena.state["updated_ts"]
            arena._last_live_refresh_ctx = {
                "saved_ts": now_approx,
                "live_open_tokens": [],
                "live_tokens": [f"LIVE_{i}" for i in range(650)],
            }
            arena.state["tracks"][tid]["resting_quotes"]["q_fast"] = {
                "track_id": tid,
                "market_id": "m_fast",
                "condition_id": cid,
                "cluster_id": "R0_CAL:99",
                "side": "NO",
                "token_id": "R0_TOK_A",
                "limit_px": 0.90,
                "entry_px": 0.90,
                "shares": 10.0,
                "queue_ahead_shares": 0.0,
                "opened_ts": now_approx - 60.0,
                "quote_ttl_sec": 900.0,
                "r0_structure": "SINGLE_LEG_LOCK",
            }
            books_ov = {
                "LIVE_0": bsa.L2BookSnapshot("LIVE_0", [(0.50, 10.0)], [(0.52, 10.0)], now_approx),
                "R0_TOK_A": bsa.L2BookSnapshot("R0_TOK_A", [(0.90, 20.0)], [(0.93, 20.0)], now_approx),
            }
            tape_ov = {
                cid: [{"condition_id": cid, "token_id": "R0_TOK_A", "side": "SELL", "price": 0.90, "size": 15.0, "timestamp": now_approx - 10.0, "tx_hash": "0xfa1"}],
            }
            with mock.patch.object(bsa, "_http_json", side_effect=AssertionError("No HTTP allowed under books_override")):
                fres = arena.run_live_fast_refresh(books_override=books_ov, r0_trades_override=tape_ov)
            self.assertTrue(fres["fast_refresh"])
            self.assertEqual(fres["books_requested"], 651)  # 650 live slots preserved + 1 R0 appended!
            self.assertEqual(fres["r0_quotes_checked"], 1)
            self.assertEqual(fres["r0_fills"], 1)
            self.assertEqual(len(arena.state["tracks"][tid]["open_positions"]), 1)
            self.assertEqual(arena.state_path.stat().st_mtime_ns, mtime_before)

    def test_08_fetch_clob_recent_trades_batch_chunk_dedup_failsoft(self) -> None:
        with mock.patch.object(bsa, "_http_json") as m_http:
            self.assertEqual(bsa.fetch_clob_recent_trades_by_condition([]), {})
            self.assertEqual(bsa.fetch_clob_recent_trades_by_condition(["bad_id", ""]), {})
            m_http.assert_not_called()

        cids = [f"0x{i:016x}" for i in range(1, 6)]  # 5 valid -> 2 chunks (4 + 1)
        calls = []

        def _fake_http(url: str, timeout: float = 4.0):
            calls.append(url)
            if len(calls) == 1:
                return {
                    "data": [
                        {"condition_id": cids[0], "token_id": "t1", "side": "SELL", "price": 0.55, "size": 12.0, "timestamp": 1_796_755_100, "transaction_hash": "0xdup"},
                        {"condition_id": cids[0], "token_id": "t1", "side": "SELL", "price": 0.55, "size": 12.0, "timestamp": 1_796_755_100, "transaction_hash": "0xdup"},
                        {"condition_id": "0x9999999999999999", "token_id": "tx", "side": "SELL", "price": 0.50, "size": 5.0, "timestamp": 1_796_755_100, "transaction_hash": "0xother"},
                    ]
                }
            raise RuntimeError("transient timeout")

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            res = bsa.fetch_clob_recent_trades_by_condition(cids, chunk_size=4)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(res[cids[0]]), 1)  # deduped & foreign condition filtered out
        self.assertEqual(res[cids[4]], [])  # fail-soft on chunk 2 error

    def test_09_silence_ttl_states_wave_awareness_and_dsr_honesty(self) -> None:
        # Arena started 2026-11-29 04:00Z, updated 2026-12-08 19:00Z (~231h = 9.6d global)
        started_ts = ebg._parse_utc_iso_ts("2026-11-29T04:00:00Z")
        updated_ts = ebg._parse_utc_iso_ts("2026-12-08T19:00:00Z")
        elapsed_h = (updated_ts - started_ts) / 3600.0
        state = {
            "schema": "dominus_barbell_shadow_v1",
            "started_ts": started_ts,
            "updated_ts": updated_ts,
            "nav_usd": 1000.0,
            "cycle_count": 6120,
            "feed_health": {
                "books_requested": 100,
                "books_fetched": 100,
                "paused_tracks": sorted(
                    ebg.PAUSED_LIVE_SHADOW_TRACKS - {
                        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                        "T4G_ESPORTS_BO3_MATH_RV",
                        "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                    }
                ),
            },
            "tracks": {
                # Wave-9 track launched 2026-12-08 17:26Z (~1.6h old) -> MUST be SOAKING, NOT AUDIT_PARSER!
                "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": {"open_positions": {}, "resting_quotes": {}, "closed_trades": [], "signals_seen": 0},
                # Pre-Wave-6 track silent full 231h (9.6d) -> AUDIT_PARSER
                "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": {"open_positions": {}, "resting_quotes": {}, "closed_trades": [], "signals_seen": 0},
                # Active track with closed trade 10h ago -> ACTIVE
                "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
                    "open_positions": {}, "resting_quotes": {}, "signals_seen": 1,
                    "closed_trades": [{"market_id": "m1", "cluster_id": "c1", "opened_ts": updated_ts - 12 * 3600, "closed_ts": updated_ts - 10 * 3600, "realized_pnl_usd": 5.0, "realized_pnl_15x_usd": 4.0}],
                },
                # Previously traded track quiet for 180h (7.5d) -> STALE_AUDIT
                "T4G_ESPORTS_BO3_MATH_RV": {
                    "open_positions": {}, "resting_quotes": {}, "signals_seen": 1,
                    "closed_trades": [{"market_id": "m2", "cluster_id": "c2", "opened_ts": updated_ts - 190 * 3600, "closed_ts": updated_ts - 180 * 3600, "realized_pnl_usd": 5.0, "realized_pnl_15x_usd": 4.0}],
                },
                # R0 track with signals/renewals & 0 fills (<7d since Wave 6) -> SIGNALS_NO_FILLS
                "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": {
                    "open_positions": {}, "resting_quotes": {}, "closed_trades": [],
                    "signals_seen": 52, "ttl_renewals": 302,
                    "unfilled_reasons": {"TTL_EXPIRED": 33},
                    "r0_tape_diag": {"TAPE_ZERO_VOL": 33},
                },
                # Paused track still draining an open position -> PAUSED_DRAINING
                "T4D_FAVORITE_LONGSHOT_BIAS_NO": {
                    "open_positions": {"p1": {"opened_ts": updated_ts - 3600}}, "resting_quotes": {}, "closed_trades": [], "signals_seen": 1,
                },
            },
        }
        rep = ebg.evaluate_barbell_graduation(state, now_ts=updated_ts, n_boot=50)
        self.assertEqual(rep["tracks"]["T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"]["silence_ttl"]["status"], "SOAKING")
        self.assertEqual(rep["tracks"]["T4A_CRYPTO_RANGE_VS_ABOVE_PARITY"]["silence_ttl"]["status"], "AUDIT_PARSER")
        self.assertEqual(rep["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["silence_ttl"]["status"], "ACTIVE")
        self.assertEqual(rep["tracks"]["T4G_ESPORTS_BO3_MATH_RV"]["silence_ttl"]["status"], "STALE_AUDIT")
        self.assertEqual(rep["tracks"]["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"]["silence_ttl"]["status"], "SIGNALS_NO_FILLS")
        self.assertEqual(rep["tracks"]["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["silence_ttl"]["status"], "PAUSED_DRAINING")
        self.assertEqual(rep["tracks"]["R0_07_DOWN_BARRIER_MONOTONICITY_BOX"]["silence_ttl"]["status"], "PAUSED")
        self.assertEqual(rep["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["silence_ttl"]["status"], "AUDIT_PARSER")
        # DSR n_trials stays honest across ALL tracks including paused/retired
        self.assertEqual(rep["silence_ttl_summary"]["dsr_n_trials"], len(ebg.TRACK_IDS))
        self.assertEqual(rep["silence_ttl_summary"]["r0_tape_diag_total"]["TAPE_ZERO_VOL"], 33)
        self.assertIn("T4A_CRYPTO_RANGE_VS_ABOVE_PARITY", rep["silence_ttl_summary"]["audit_parser_tracks"])
        self.assertIn("T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE", rep["silence_ttl_summary"]["soaking_tracks"])

        # Markdown renders Section 4 cleanly
        md = ebg.render_scorecard_markdown(rep)
        self.assertIn("## 4. Silence TTL & R0 Fill Funnel Triage", md)
        self.assertIn("TAPE_ZERO_VOL", md)

        # Direct 14d PAUSE_CANDIDATE, STALE_PAUSE_CANDIDATE, OK_QUIET, SIGNALS_NO_FILLS_AUDIT & old synthetic ts checks
        old_s = 1_700_000_000.0
        old_u = old_s + 350.0 * 3600.0
        self.assertEqual(
            ebg.classify_track_silence_ttl(
                track_id="T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE", raw_track={}, is_paused=False,
                retired_structural=False, elapsed_hours=350.0, started_ts=old_s, updated_ts=old_u,
            )["status"],
            "PAUSE_CANDIDATE",
        )
        self.assertEqual(
            ebg.classify_track_silence_ttl(
                track_id="T4A_CRYPTO_RANGE_VS_ABOVE_PARITY", raw_track={}, is_paused=False,
                retired_structural=False, elapsed_hours=100.0, started_ts=old_s, updated_ts=old_s + 100.0 * 3600.0,
            )["status"],
            "OK_QUIET",
        )
        self.assertEqual(
            ebg.classify_track_silence_ttl(
                track_id="R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE", raw_track={}, is_paused=False,
                retired_structural=False, elapsed_hours=200.0, started_ts=old_s, updated_ts=old_s + 200.0 * 3600.0,
                signals_seen=12,
            )["status"],
            "SIGNALS_NO_FILLS_AUDIT",
        )
        self.assertEqual(
            ebg.classify_track_silence_ttl(
                track_id="T4G_ESPORTS_BO3_MATH_RV",
                raw_track={"closed_trades": [{"closed_ts": old_s + 5.0 * 3600.0}]},
                is_paused=False, retired_structural=False, elapsed_hours=360.0,
                started_ts=old_s, updated_ts=old_s + 360.0 * 3600.0, closed_n=1,
            )["status"],
            "STALE_PAUSE_CANDIDATE",
        )
        self.assertAlmostEqual(elapsed_h, 231.0, places=1)

    def test_10_route_r0_candidate_stamps_queue_ahead_and_last_activity(self) -> None:
        t0 = 1_796_755_000.0
        tid = "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            bk = bsa.L2BookSnapshot("tok_q", [(0.94, 75.0), (0.93, 120.0)], [(0.96, 50.0)], t0)
            cand = {
                "track_id": tid,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_structure": "MULTI_LEG_BOX",
                "token_id": "tok_q",
                "market_id": "802374",
                "condition_id": "0x890f9b8de7304795",
                "cluster_id": "R0_CAL:96069",
                "side": "NO",
                "limit_px": 0.94,
                "entry_px": 0.99,
                "shares": 25.0,
            }
            ok = arena._route_r0_candidate(cand, books={"tok_q": bk}, now_ts=t0)
            self.assertTrue(ok)
            tr = arena.state["tracks"][tid]
            self.assertEqual(tr["last_activity_ts"], t0)
            q_saved = next(iter(tr["resting_quotes"].values()))
            self.assertEqual(q_saved["queue_ahead_shares"], 75.0)
            self.assertEqual(q_saved["initial_best_bid"], 0.94)
            self.assertEqual(q_saved["initial_best_ask"], 0.96)


if __name__ == "__main__":
    unittest.main()
