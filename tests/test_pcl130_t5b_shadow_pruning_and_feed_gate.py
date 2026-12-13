#!/usr/bin/env python3
"""
PCL-130: Shadow Fleet CPU Hygiene & Structurally Negative-EV Track Pruning (`T5B`)
===================================================================================
Verifies:
  1. `T5B_KALSHI_MACRO_AND_MAKER_ORACLE` is paused in `PAUSED_LIVE_SHADOW_TRACKS`
     and mirrored identically into `evaluate_barbell_graduation.py`'s defensive fallback
     (`54` paused / `39` active), while remaining in `TRACK_IDS` (`DSR n_trials == 93`).
  2. With both `T5B` and `T2B` paused, `BarbellShadowArena._needs_kalshi_t5b_feed()` is `False`,
     and `run_live_fast_refresh()` + `run_live_cycle` guards skip all 16+ Kalshi T5B HTTP
     endpoints (`0` `fetch_kalshi_t5b_macro_and_ext_sports` calls).
  3. Under default `PAUSED_LIVE_SHADOW_TRACKS`, `run_cycle_with_data(...)` blocks new `T5B`
     signal emissions/entries while continuing to settle pre-existing `T5B` open positions.
  4. Suite is registered in both `DEPLOY_MANIFEST` and `LOCAL_DEPLOYED_MODELS_QA_GATE`.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
)

T5B_TID = "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
TEST_REL = "tests/test_pcl130_t5b_shadow_pruning_and_feed_gate.py"


class TestPCL130T5BShadowPruningAndFeedGate(unittest.TestCase):
    def test_01_t5b_paused_fallback_sync_and_dsr_honesty(self) -> None:
        self.assertEqual(len(TRACK_IDS), 102)
        self.assertIn(T5B_TID, TRACK_IDS, "Pruned T5B MUST stay in TRACK_IDS for honest DSR n_trials!")
        self.assertIn(T5B_TID, bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn(T5B_TID, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 53)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 49)

        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        self.assertIn(f'"{T5B_TID}"', ebg_src)

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_t5b_feed_gate_skips_kalshi_http_when_paused_and_allows_when_unpaused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            now_f = 1_800_000_000.0
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertFalse(arena._needs_kalshi_t5b_feed())

            arena._deribit_cache = (now_f, {"BTC": {"spot": 100000.0, "options": []}})
            arena._kalshi_cache = (now_f, {"sports": [{"ticker": "K1"}]})
            arena._kalshi_t5b_cache = (now_f - 300.0, {"macro": [{"ticker": "OLD"}]})
            arena._last_live_refresh_ctx = {
                "saved_ts": now_f, "live_tokens": ["T1"], "crypto_pool": [], "crypto_barrier_markets": [],
                "equity_pool": [], "metar_pool": [], "esports_events": [], "ufc_events": [],
                "tennis_events": [], "macro_events": [], "sport_evs": [], "prop_markets": [], "t5j_events": [],
            }
            with (
                mock.patch("time.time", return_value=now_f),
                mock.patch.object(
                    bsa, "fetch_kalshi_t5b_macro_and_ext_sports",
                    side_effect=AssertionError("fetch_kalshi_t5b_macro_and_ext_sports MUST NOT be called when T5B+T2B paused"),
                ),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                res = arena.run_live_fast_refresh()
            self.assertTrue(res.get("fast_refresh"))
            # Cache timestamp must stay stale (unpolled)
            self.assertEqual(arena._kalshi_t5b_cache[0], now_f - 300.0)

            # Verify EVERY call to fetch_kalshi_t5b_macro_and_ext_sports in BarbellShadowArena sits under a _needs_kalshi_t5b_feed() guard
            src_cls = inspect.getsource(bsa.BarbellShadowArena)
            tree = ast.parse(src_cls)

            def _walk_with_guards(n: ast.AST, guards: tuple[str, ...]) -> tuple[int, int]:
                if isinstance(n, ast.If):
                    test_src = ast.get_source_segment(src_cls, n.test) or ""
                    body_guards = guards + (test_src,)
                    tot, grd = 0, 0
                    for ch in n.body:
                        t, g = _walk_with_guards(ch, body_guards)
                        tot += t
                        grd += g
                    for ch in n.orelse:
                        t, g = _walk_with_guards(ch, guards)
                        tot += t
                        grd += g
                    return tot, grd
                if (
                    isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name)
                    and n.func.id == "fetch_kalshi_t5b_macro_and_ext_sports"
                ):
                    is_guarded = any("_needs_kalshi_t5b_feed" in gs for gs in guards)
                    self.assertTrue(is_guarded, f"Unguarded T5B fetch call! enclosing guards={guards}")
                    return 1, 1 if is_guarded else 0
                tot, grd = 0, 0
                for ch in ast.iter_child_nodes(n):
                    t, g = _walk_with_guards(ch, guards)
                    tot += t
                    grd += g
                return tot, grd

            total_calls, guarded_calls = _walk_with_guards(tree, ())
            self.assertGreaterEqual(total_calls, 2)
            self.assertEqual(total_calls, guarded_calls)

            # Unpausing T5B cleanly restores _needs_kalshi_t5b_feed() == True
            arena_unpaused = bsa.BarbellShadowArena(
                out_dir=Path(tmp),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {T5B_TID},
            )
            self.assertTrue(arena_unpaused._needs_kalshi_t5b_feed())

    def test_03_paused_t5b_blocks_new_entries_while_settling_existing_open(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            now_ts = 1_800_000_000.0
            arena = bsa.BarbellShadowArena(out_dir=td, nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            # Pre-seed an open T5B shadow position that must still settle cleanly when resolved
            arena.state["tracks"][T5B_TID]["open_positions"]["5B_OLD_RESOLVED"] = {
                "track": T5B_TID,
                "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER",
                "market_id": "M_T5B_RESOLVED",
                "cluster_id": "KMKR:KXCS2:OLD",
                "side": "YES",
                "token_id": "T_OLD_Y",
                "entry_px": 0.40,
                "entry_px_15x": 0.41,
                "p_model": 0.65,
                "shares": 25.0,
                "notional_usd": 10.0,
                "opened_ts": now_ts - 3600.0,
                "fee_type": "zero_fee_maker",
            }
            resolved_mkt = {
                "id": "M_T5B_RESOLVED",
                "question": "Old resolved CS2 market?",
                "closed": True,
                "umaResolutionStatus": "resolved",
                "outcomes": '["Yes", "No"]',
                "outcomePrices": '["1", "0"]',
                "clobTokenIds": '["T_OLD_Y", "T_OLD_N"]',
            }
            kt5_snap = {
                "macro": [{
                    "kind": "CPI", "series": "KXCPI", "ticker": "KXCPI-DEC-T3.0",
                    "strike": 3.0, "direction": "above", "yes_bid": 0.65, "yes_ask": 0.67,
                    "close_ts": now_ts + 86400.0 * 3.0,
                }],
                "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": [],
            }
            macro_ev = {
                "id": "ev_cpi_new", "title": "US CPI December > 3.0%?",
                "markets": [{
                    "id": "M_CPI_NEW", "question": "Will US CPI be above 3.0% in December?",
                    "outcomes": '["Yes", "No"]', "clobTokenIds": '["CY", "CN"]',
                    "endDate": "2026-12-20T13:30:00Z", "closed": False, "acceptingOrders": True,
                }],
            }
            books = {
                "CY": L2BookSnapshot(token_id="CY", bids=[(0.48, 500.0)], asks=[(0.50, 500.0)], ts=now_ts),
                "CN": L2BookSnapshot(token_id="CN", bids=[(0.50, 500.0)], asks=[(0.52, 500.0)], ts=now_ts),
            }
            res_cycle = arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[{"id": "ev_old_res", "title": "Old Resolved", "markets": [resolved_mkt]}],
                newest_markets=[], disputed_markets=[],
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                macro_events=[macro_ev], kalshi_t5b_snap=kt5_snap,
            )
            self.assertEqual(res_cycle["settled"], 1)
            t5b_st = arena.state["tracks"][T5B_TID]
            self.assertEqual(len(t5b_st["open_positions"]), 0, "Existing open T5B position MUST still settle cleanly!")
            self.assertEqual(len(t5b_st["closed_trades"]), 1)
            self.assertEqual(len(t5b_st["resting_quotes"]), 0)
            self.assertEqual(int(t5b_st.get("signals_seen") or 0), 0)
            self.assertFalse((td / "live_graduated_signals.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
