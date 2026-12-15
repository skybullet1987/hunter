#!/usr/bin/env python3
"""
PCL-173 — Tournament Master Audit & 0-Param Feed/Parity Repairs:
  1. `fetch_espn_sports_snapshot` US Eastern `today_ymd` scoreboard fetch (`NBA`, `NHL`, `NCAAB`, `NCAAW`),
     fixing morning/afternoon ET blindspot when bare ESPN endpoints linger on yesterday's `STATUS_FINAL`
     while preserving exact custom-`endpoints` backward compatibility.
  2. `fetch_gamma_macro_fed_events` coverage expansion (`cpi`, `gdp`, `unemployment`, `french-election`
     + `[:20]` active market slice), surfacing `Core CPI MoM` & `Next French Presidential Election` to `T16A`.
  3. `_eval_t4i_closing_drift_market` + cycle-loop paused guard (eliminates ~900 paused market scans/cycle).
  4. `T2B_SPORTS_SHARP_ANCHOR` `PREGAME_PASSIVE_MAKER` routing through `_post_maker_shadow_quote`
     (`condition_id`, `queue_ahead_shares`, `signals_seen`, zero-lookahead `/v2/trades` tape fills).
  5. `PAUSED_PCL173_SHADOW_TRACKS` pruning (`T10A` + `T6B` -> `72` paused / `32` active of `104`,
     `bsa.PAUSED_LIVE_SHADOW_TRACKS == ebg.PAUSED_LIVE_SHADOW_TRACKS`, `harvester_code_changed == False`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
    compute_alpha124_code_changed,
    compute_harvester_code_changed,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402

TEST_REL = "tests/test_pcl173_espn_today_t16a_macro_t2b_tape_and_pruning.py"
CID_A = "0x" + "a" * 64
CID_B = "0x" + "b" * 64


def _bk(tid: str, bid: float, ask: float, sz: float = 250.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL173EspnTodayT16AMacroT2BTapeAndPruning(unittest.TestCase):
    def test_01_registry_slot_budget_and_pruning_parity(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(
            bsa.PAUSED_PCL173_SHADOW_TRACKS,
            frozenset({
                "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
                "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
            }),
        )
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        for tid in bsa.PAUSED_PCL173_SHADOW_TRACKS:
            self.assertIn(tid, TRACK_IDS, "Pruned tracks MUST stay in TRACK_IDS for honest DSR n_trials!")
            self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in bsa.PAUSED_PCL173_SHADOW_TRACKS:
            self.assertIn(f'"{tid}"', ebg_src)

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_fetch_espn_sports_snapshot_captures_us_eastern_today_pregame_nhl(self) -> None:
        # Fixed time: 2026-12-14 15:50 UTC (10:50 AM EST -> today_ymd='20261214', tom_ymd='20261215')
        fixed_now = datetime(2026, 12, 14, 15, 50, 0, tzinfo=timezone.utc).timestamp()
        seen_urls: list[str] = []

        def _fake_http(url: str, timeout: float = 7.0):
            seen_urls.append(url)
            if "hockey/nhl/scoreboard" not in url:
                return {"events": []}
            if "dates=20261214" in url:
                return {
                    "events": [
                        {
                            "id": "NHL_TOD_1",
                            "date": "2026-12-14T19:00Z",
                            "competitions": [
                                {
                                    "status": {"type": {"name": "STATUS_SCHEDULED"}},
                                    "competitors": [
                                        {"homeAway": "home", "team": {"displayName": "Ottawa Senators", "shortDisplayName": "Senators"}},
                                        {"homeAway": "away", "team": {"displayName": "Buffalo Sabres", "shortDisplayName": "Sabres"}},
                                    ],
                                    "odds": [
                                        {
                                            "provider": {"name": "DraftKings"},
                                            "homeTeamOdds": {"moneyLine": -180},
                                            "awayTeamOdds": {"moneyLine": 150},
                                        }
                                    ],
                                }
                            ],
                        }
                    ]
                }
            if "dates=20261215" in url:
                return {
                    "events": [
                        {
                            "id": "NHL_TOM_1",
                            "date": "2026-12-16T00:00Z",
                            "competitions": [
                                {
                                    "status": {"type": {"name": "STATUS_SCHEDULED"}},
                                    "competitors": [
                                        {"homeAway": "home", "team": {"displayName": "Boston Bruins", "shortDisplayName": "Bruins"}},
                                        {"homeAway": "away", "team": {"displayName": "Florida Panthers", "shortDisplayName": "Panthers"}},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            # Bare NHL URL lingering on yesterday's FINAL slate
            return {
                "events": [
                    {
                        "id": "NHL_YEST_1",
                        "date": "2026-12-13T23:00Z",
                        "competitions": [
                            {
                                "status": {"type": {"name": "STATUS_FINAL"}},
                                "competitors": [
                                    {"homeAway": "home", "score": "4", "team": {"displayName": "New York Rangers", "shortDisplayName": "Rangers"}},
                                    {"homeAway": "away", "score": "2", "team": {"displayName": "Columbus Blue Jackets", "shortDisplayName": "Blue Jackets"}},
                                ],
                            }
                        ],
                    }
                ]
            }

        with mock.patch.object(bsa.time, "time", return_value=fixed_now), mock.patch.object(
            bsa, "_http_json", side_effect=_fake_http
        ):
            games = bsa.fetch_espn_sports_snapshot()

        nhl_tod = [g for g in games if g["event_id"] == "NHL_NHL_TOD_1"]
        self.assertEqual(len(nhl_tod), 1)
        self.assertEqual(nhl_tod[0]["game_state"], "PREGAME")
        self.assertIsNotNone(nhl_tod[0]["p_home"])
        self.assertGreater(float(nhl_tod[0]["p_home"]), 0.60)
        self.assertTrue(any("hockey/nhl/scoreboard?dates=20261214" in u for u in seen_urls))
        self.assertTrue(any("basketball/mens-college-basketball/scoreboard?groups=50&limit=200&dates=20261214" in u for u in seen_urls))

        # Custom endpoints caller with include_today_daily=None keeps legacy exact behavior
        custom_urls: list[str] = []
        with mock.patch.object(bsa.time, "time", return_value=fixed_now), mock.patch.object(
            bsa, "_http_json", side_effect=lambda u, timeout=7.0: (custom_urls.append(u), {"events": []})[1]
        ):
            bsa.fetch_espn_sports_snapshot(endpoints=[("NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard", False)])
        self.assertEqual(len(custom_urls), 2)  # bare + tomorrow only

    def test_03_fetch_gamma_macro_fed_events_surfaces_core_cpi_and_french_election(self) -> None:
        now_ts = 1_800_000_000.0
        queried_tags: list[str] = []

        def _fake_macro_http(url: str, timeout: float = 10.0):
            if "tag_slug=cpi" in url:
                queried_tags.append("cpi")
                return [
                    {
                        "id": "1540481",
                        "title": "Core CPI MoM - December 2026",
                        "endDate": datetime.fromtimestamp(now_ts + 25 * 86400.0, tz=timezone.utc).isoformat(),
                        "markets": [
                            {
                                "id": "m_core_01",
                                "conditionId": CID_A,
                                "question": "Will December 2026 Core CPI MoM be 0.1%?",
                                "groupItemTitle": "0.1%",
                                "clobTokenIds": '["cc_y1", "cc_n1"]',
                                "outcomes": '["Yes", "No"]',
                                "endDate": datetime.fromtimestamp(now_ts + 25 * 86400.0, tz=timezone.utc).isoformat(),
                            }
                        ],
                    }
                ]
            if "tag_slug=french-election" in url:
                queried_tags.append("french-election")
                mkts_fr = [
                    {
                        "id": f"m_fr_{i}",
                        "conditionId": CID_B,
                        "question": f"Will Candidate {i} win the 2027 French presidential election?",
                        "groupItemTitle": ("Marine Le Pen" if i == 17 else f"Cand {i}"),
                        "clobTokenIds": f'["fy_{i}", "fn_{i}"]',
                        "outcomes": '["Yes", "No"]',
                        "endDate": datetime.fromtimestamp(now_ts + 120 * 86400.0, tz=timezone.utc).isoformat(),
                    }
                    for i in range(18)
                ]
                return [{"id": "79987", "title": "Next French Presidential Election", "markets": mkts_fr}]
            for tg in ("fed", "economy", "inflation", "gdp", "unemployment"):
                if f"tag_slug={tg}" in url:
                    queried_tags.append(tg)
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_macro_http):
            evs = bsa.fetch_gamma_macro_fed_events(now_ts)

        self.assertEqual(set(queried_tags), {"fed", "economy", "inflation", "cpi", "gdp", "unemployment", "french-election"})
        by_id = {ev["id"]: ev for ev in evs}
        self.assertIn("1540481", by_id)
        self.assertIn("79987", by_id)
        # Candidate at index 17 is preserved inside expanded `[:20]` slim slice
        fr_mids = {m["id"] for m in by_id["79987"]["markets"]}
        self.assertIn("m_fr_17", fr_mids)

    def test_04_t4i_paused_guard_and_t2b_post_maker_shadow_quote_tape_fill(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(
                out_dir=Path(td),
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T2B_SPORTS_SHARP_ANCHOR"},
            )
            arena._cycle_track_diag = {}
            # Paused T4I short-circuits without scanning/bumping `negrisk_excluded`
            m_nr = {
                "id": "m_nr_4i", "negRisk": True, "question": "Will something happen?",
                "clobTokenIds": '["y4", "n4"]', "outcomes": '["Yes", "No"]',
                "endDate": datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).isoformat(),
            }
            arena._eval_t4i_closing_drift_market(
                m_nr,
                eid="ev_nr",
                books={"y4": _bk("y4", 0.90, 0.91), "n4": _bk("n4", 0.09, 0.10)},
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag.get("T4I", {}), {})

            # T2B routed through `_post_maker_shadow_quote` populates `condition_id`, `queue_ahead_shares`,
            # `signals_seen == 1`, and receives zero-lookahead `/v2/trades` tape fills
            end_iso = datetime.fromtimestamp(now_ts + 8 * 3600.0, tz=timezone.utc).isoformat()
            ev_nhl = {
                "id": "ev_nhl_1",
                "title": "Sabres vs. Senators",
                "endDate": end_iso,
                "markets": [
                    {
                        "id": "m_2b_nhl",
                        "conditionId": CID_A,
                        "sportsMarketType": "moneyline",
                        "question": "Sabres vs. Senators",
                        "outcomes": '["Senators", "Sabres"]',
                        "clobTokenIds": '["nhl_y", "nhl_n"]',
                        "volumeNum": 25000.0,
                        "feesEnabled": False,
                        "gameStartTime": datetime.fromtimestamp(now_ts + 4 * 3600.0, tz=timezone.utc).isoformat(),
                        "endDate": end_iso,
                    }
                ],
            }
            g_nhl = {
                "event_id": "NHL_T1",
                "league": "NHL",
                "game_state": "PREGAME",
                "start_ts": now_ts + 4 * 3600.0,
                "home_short": "Senators",
                "home_name": "Ottawa Senators",
                "away_short": "Sabres",
                "away_name": "Buffalo Sabres",
                "home_aliases": ["senators", "ottawa senators"],
                "away_aliases": ["sabres", "buffalo sabres"],
                "p_home": 0.59,
                "p_away": 0.41,
                "three_way": False,
            }
            bks = {
                "nhl_y": _bk("nhl_y", 0.54, 0.60, sz=250.0, ts=now_ts),
                "nhl_n": _bk("nhl_n", 0.40, 0.46, sz=250.0, ts=now_ts),
                "y4": _bk("y4", 0.90, 0.91, sz=20.0, ts=now_ts),
                "n4": _bk("n4", 0.09, 0.10, sz=20.0, ts=now_ts),
            }
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[{"id": "ev_nr", "negRisk": True, "markets": [m_nr]}],
                newest_markets=[],
                disputed_markets=[],
                books=bks,
                deribit_snap={},
                espn_games=[g_nhl],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_nhl],
                espn_fetched_ts=now_ts - 5.0,
            )
            self.assertEqual(arena._cycle_track_diag.get("T4I", {}), {})
            tr_2b = arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
            self.assertIn("2B_Q_m_2b_nhl", tr_2b["resting_quotes"])
            q2b = tr_2b["resting_quotes"]["2B_Q_m_2b_nhl"]
            self.assertEqual(q2b["condition_id"], CID_A)
            self.assertIsNotNone(q2b.get("queue_ahead_shares"))
            self.assertEqual(tr_2b["signals_seen"], 1)

            # Zero-lookahead trade-through below lim_px triggers TAPE_TRADE_THROUGH fill!
            t_fill = now_ts + 120.0
            lim_2b = float(q2b["limit_px"])
            res_fill = arena._process_t_maker_resting_quotes(
                {"nhl_y": _bk("nhl_y", 0.54, 0.60, sz=250.0, ts=t_fill), "nhl_n": _bk("nhl_n", 0.40, 0.46, sz=250.0, ts=t_fill)},
                t_fill,
                trades_by_condition={
                    CID_A: [{"timestamp": t_fill - 10.0, "price": round(lim_2b - 0.01, 4), "size": 25.0, "token_id": "nhl_y", "condition_id": CID_A, "side": "SELL", "tx_hash": "0x2b1"}]
                },
                run_early_recycle=False,
            )
            self.assertEqual(res_fill["fills"], 2)  # T2B + T15C both quote NHL & hydrate CID_A
            self.assertIn("2B_MK_m_2b_nhl_YES", tr_2b["open_positions"])
            self.assertIn("15C_MK_m_2b_nhl_YES", arena.state["tracks"]["T15C_ISOLATED_NHL_SHARP_MAKER"]["open_positions"])
            self.assertEqual(tr_2b["open_positions"]["2B_MK_m_2b_nhl_YES"]["fill_source"], "TAPE_TRADE_THROUGH")

    def test_05_lf_ledger_parity_and_permission_gate_no_harvester_code_change(self) -> None:
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, ops_ledger, "POLICY_CHANGE_LEDGER mirror drift detected")
        self.assertNotIn(b"\r\n", root_ledger)

        pcl173_paths = (
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
        )
        for rel in pcl173_paths:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        ok, violations = PermissionGate().inspect_candidate_diff(list(pcl173_paths), "\n".join("+" + r for r in pcl173_paths))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")

        pre_h = {p: "old" for p in pcl173_paths}
        loc_h = {p: "new" for p in pcl173_paths}
        self.assertFalse(compute_harvester_code_changed(pcl173_paths, pre_h, loc_h))
        self.assertFalse(compute_alpha124_code_changed(pcl173_paths, pre_h, loc_h))


if __name__ == "__main__":
    unittest.main()
