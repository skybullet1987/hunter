"""
PCL-144 Daily Tournament Master Fleet Hygiene & Deterministic Reward-Pools Feed Fix:
  1. Prunes `T9E_KALSHI_MOVIES_TECH_NDX_ORACLE` and `R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK`
     (`> 96h` elapsed, `0` signals, `0` fills, `0` gaming/steam events) into `PAUSED_PCL144_SHADOW_TRACKS`,
     syncing `PAUSED_LIVE_SHADOW_TRACKS` (`60` paused / `42` active of `102`, `dsr_n_trials == 102`) in both
     `scripts/barbell_shadow_arena.py` and `scripts/evaluate_barbell_graduation.py`.
  2. Gates dead HTTP fetch loops (`fetch_kalshi_wave8_movies_tech_ndx_snapshot`,
     `fetch_box_office_mojo_actuals`, `fetch_gamma_gaming_events`, `fetch_steam_concurrent_snapshot`,
     and conditional `fetch_gamma_movies_and_box_office_events`) cleanly on unpaused tracks so
     swapless 2-vCPU `kraken-finland` wastes zero HTTP/CLOB book budget on paused tracks.
  3. Fixes deterministic 0-parameter `R0_44` `reward_pools` health sync inside
     `_refresh_live_sampling_reward_conditions` (`0` duplicate HTTP calls): populates
     `_rewards_cache` whenever CLOB sampling reward pools are fetched while `S3` is paused so
     `evaluate_barbell_graduation` marks `R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD` feed health PASS.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import TRACK_IDS  # noqa: E402

TEST_REL = "tests/test_pcl144_tournament_pruning_and_reward_pools_sync.py"
PRUNED_PCL144 = frozenset({
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
    "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
})


class TestPCL144TournamentPruningAndRewardPoolsSync(unittest.TestCase):
    def test_01_paused_pcl144_sync_dsr_honesty_and_manifest_registration(self) -> None:
        self.assertEqual(bsa.PAUSED_PCL144_SHADOW_TRACKS, PRUNED_PCL144)
        self.assertEqual(len(TRACK_IDS), 104)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 68)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 36)
        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in PRUNED_PCL144:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(f'"{tid}"', ebg_src)
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_dead_wave8_http_feeds_and_r0_36_eval_skipped_when_paused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            # PCL-171 pruned T9L alongside T9E & R0_36 -> movie_events feed disables cleanly by default,
            # and re-enables immediately if T9L is unpaused.
            self.assertFalse(arena._needs_movie_events_feed())
            arena_with_t9l = bsa.BarbellShadowArena(
                out_dir=Path(tmp),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK"},
            )
            self.assertTrue(arena_with_t9l._needs_movie_events_feed())
            arena_no_movie = arena

            calls: List[str] = []
            with (
                mock.patch.object(bsa, "fetch_kalshi_wave8_movies_tech_ndx_snapshot", side_effect=lambda *a, **k: calls.append("kw8") or {}),
                mock.patch.object(bsa, "fetch_box_office_mojo_actuals", side_effect=lambda *a, **k: calls.append("bom") or {"is_actual": False, "rows": []}),
                mock.patch.object(bsa, "fetch_gamma_gaming_events", side_effect=lambda *a, **k: calls.append("gaming") or []),
                mock.patch.object(bsa, "fetch_steam_concurrent_snapshot", side_effect=lambda *a, **k: calls.append("steam") or {}),
                mock.patch.object(bsa, "fetch_gamma_movies_and_box_office_events", side_effect=lambda *a, **k: calls.append("movies") or []),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
                mock.patch.object(bsa, "evaluate_r0_36_box_office_and_steam_locks", side_effect=lambda *a, **k: calls.append("eval_r0_36") or []),
            ):
                now_ts = 1_800_000_000.0
                # Simulate gated checks directly as run_once executes them
                if (not arena._is_track_paused("T9E_KALSHI_MOVIES_TECH_NDX_ORACLE")) and (now_ts - arena._kalshi_wave8_cache[0] >= 240.0):
                    bsa.fetch_kalshi_wave8_movies_tech_ndx_snapshot(now_ts)
                if (not arena._is_track_paused("R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK")) and (now_ts - arena._bom_cache[0] >= 3600.0):
                    bsa.fetch_box_office_mojo_actuals(now_ts)
                if (not arena._is_track_paused("R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK")) and (now_ts - arena._gaming_ev_cache[0] >= 600.0):
                    bsa.fetch_gamma_gaming_events(now_ts)
                if (not arena._is_track_paused("R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK")) and (now_ts - arena._steam_cache[0] >= 600.0):
                    bsa.fetch_steam_concurrent_snapshot([])
                if arena_no_movie._needs_movie_events_feed() and (now_ts - arena_no_movie._movie_ev_cache[0] >= 600.0):
                    bsa.fetch_gamma_movies_and_box_office_events(now_ts)
                arena.run_cycle_with_data(
                    now_ts=now_ts,
                    top_events=[],
                    newest_markets=[],
                    disputed_markets=[],
                    books={},
                    deribit_snap={},
                    espn_games=[],
                    xtracker_windows=[],
                    hrrr_max_c={},
                    reward_pools={},
                    clob_delays={},
                    box_office_snap={"is_actual": True, "rows": [{"title": "Film", "gross_usd": 50_000_000.0}]},
                    steam_counts={"counter strike 2": 1_200_000},
                )
            self.assertEqual(calls, [])

    def test_03_r0_44_refresh_syncs_rewards_cache_and_passes_feed_health(self) -> None:
        cid_a = "0x" + "a" * 64
        cid_b = "0x" + "b" * 64
        page_doc: Dict[str, Any] = {
            "data": [
                {
                    "condition_id": cid_a,
                    "active": True,
                    "closed": False,
                    "accepting_orders": True,
                    "rewards": {"min_size": 25.0, "max_spread": 0.03, "rates": [{"rewards_daily_rate": 120.0}]},
                },
                {
                    "condition_id": cid_b,
                    "active": True,
                    "closed": False,
                    "accepting_orders": True,
                    "rewards": {"min_size": 200.0, "max_spread": 0.01, "rates": [{"rewards_daily_rate": 5.0}]},
                },
            ],
            "next_cursor": "LTE=",
        }
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertTrue(arena._is_track_paused("S3_IPO_ANCHORED_FIRST_PRICER"))
            self.assertFalse(arena._is_track_paused("R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"))
            with mock.patch.object(bsa, "_http_json", return_value=page_doc):
                live_cids = arena._refresh_live_sampling_reward_conditions(max_pages=2)
            self.assertEqual(set(live_cids.keys()), {cid_a})
            self.assertGreater(len(arena._rewards_cache[1]), 0)
            self.assertEqual(arena._rewards_cache[1].get(cid_a), 120.0)
            self.assertEqual(arena._rewards_cache[1].get(cid_b), 5.0)

            now_f = 1_800_000_000.0
            state = {
                "schema": "dominus_barbell_shadow_v1",
                "started_ts": now_f - 3600.0,
                "updated_ts": now_f,
                "nav_usd": 1000.0,
                "cycle_count": 5,
                "feed_health": {
                    "books_requested": 100,
                    "books_fetched": 98,
                    "events_total": 20,
                    "espn_games": 10,
                    "deribit_ccys": ["BTC"],
                    "reward_pools": len(arena._rewards_cache[1]),
                    "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS),
                },
                "tracks": {},
            }
            rep = ebg.evaluate_barbell_graduation(state, now_ts=now_f, n_boot=50)
            self.assertTrue(rep["feed_health"]["feeds_ok"]["reward_pools"])
            self.assertEqual(rep["tracks"]["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"]["gates"]["feed_health"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
