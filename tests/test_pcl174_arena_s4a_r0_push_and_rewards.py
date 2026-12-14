#!/usr/bin/env python3
"""
PCL-174 Hermetic Offline Unit Tests — Track 4 Shadow Arena & R0 Tournament Upgrades:
  1. Fleet accounting & lockstep parity (`REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS`, `68` paused / `36` active
     of `104` `TRACK_IDS`, `dsr_n_trials == 104`, `PAUSED_PCL173_SHADOW_TRACKS` preserved 100%).
  2. Idea 2: Hardened `S4A_DISPUTED_COMPLETE_SET_MERGE` (`neg_risk is False`, non-empty `condition_id`,
     `6707502`/`6707503` excluded, `uma_status == "disputed"`, `TAKER_INSTANT_MERGE` ONLY, `c_net <= 0.985`,
     `1.5x` cost `< 0.9985`, `>= 2.0x` L2 ask depth on both `YES` & `NO`, `>= 5.0` sh, `>= $1.02`/leg).
  3. Idea 3: Direct-origin push feed hydration & unpause of `R0_28` (USGS `"status" == "reviewed"` `180s` TTL),
     `R0_29` (XTracker monotonic `verified_count >= K` floor lock), and `R0_30` (direct NOAA TGFTP `.TXT`
     conditional GET + `:50–:57` boost + strict `D-006` `$` veto & `T`-group vs `±0.55°C` cushion).
  4. Idea 4: `R0_44` `POST_CLINCH_REWARD_SHIELD` (`umaResolutionStatus == "proposed"`, `rewardsDailyRate > 0`,
     `0.985 <= best_bid <= 0.998`, `0%`-fee `POST_ONLY_MAKER` within `rewardsMaxSpread` at `>= rewardsMinSize`,
     bounded by `D-007` `15%` event cap, `>= $1.00` redemption floor).
  5. Zero-Trust `PermissionGate` & pure-LF (`0` CRLF bytes) hygiene across all 5 Track-4 files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa
import scripts.evaluate_barbell_graduation as ebg
from src.directional_alpha.barbell_shadow_strategies import (
    GLOBAL_WEATHER_STATIONS,
    L2BookSnapshot,
    TRACK_IDS,
    evaluate_s4a_disputed_complete_set_merge,
    evaluate_s4a_disputed_merge,
    extract_question_date_ymd,
    parse_count_bucket_bounds,
    parse_earthquake_question,
    parse_temp_bucket_with_tails_c,
)
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.r0_shadow_tournament_models import (
    build_r0_live_bridge_signal_from_cand,
    evaluate_r0_28_usgs_exceeded_count_locks,
    evaluate_r0_29_xtracker_exceeded_count_locks,
    evaluate_r0_30_metar_strict_exceeded_locks,
    evaluate_r0_44_hedged_lp_reward_complete_set_shield,
    parse_noaa_tgftp_metar_txt,
)


def _mk_book(token_id: str, bid: float, ask: float, *, bid_sz: float = 100.0, ask_sz: float = 100.0, ts: float = 0.0) -> L2BookSnapshot:
    bids = [(round(bid, 4), float(bid_sz))] if bid > 0.0 and bid_sz > 0.0 else []
    asks = [(round(ask, 4), float(ask_sz))] if ask > 0.0 and ask_sz > 0.0 else []
    return L2BookSnapshot(token_id=token_id, bids=bids, asks=asks, ts=ts)


class TestPCL174ArenaS4AR0PushAndRewards(unittest.TestCase):
    def test_01_fleet_accounting_pcl173_preserved_and_dsr_104_parity(self) -> None:
        self.assertEqual(len(TRACK_IDS), 104)
        self.assertEqual(len(ebg.TRACK_IDS), 104)
        self.assertFalse(bsa.S4A_RETIRED_STRUCTURAL)
        self.assertFalse(ebg.S4A_RETIRED_STRUCTURAL)

        expected_unpaused_174 = frozenset({
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
            "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
            "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
        })
        self.assertEqual(bsa.REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS, expected_unpaused_174)
        self.assertEqual(ebg.REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS, expected_unpaused_174)

        # PCL-173 prunes remain 100% intact
        for p173 in ("T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV"):
            self.assertIn(p173, bsa.PAUSED_PCL173_SHADOW_TRACKS)
            self.assertIn(p173, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(p173, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        for u174 in expected_unpaused_174:
            self.assertNotIn(u174, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(u174, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 68)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 36)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("tgftp.nws.noaa.gov", bsa.ALLOWED_PUBLIC_HOSTS)
        self.assertIn("earthquake.usgs.gov", bsa.ALLOWED_PUBLIC_HOSTS)

        now_ts = 1_797_270_000.0
        state = {
            "started_ts": now_ts - 200.0 * 3600.0,
            "updated_ts": now_ts,
            "feed_health": {
                "books_requested": 100,
                "books_fetched": 98,
                "deribit_ccys": ["BTC", "ETH"],
                "espn_games": 8,
                "espn_games_with_odds": 6,
                "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS),
            },
            "tracks": {},
        }
        rep = ebg.evaluate_barbell_graduation(state, now_ts=now_ts, n_boot=50)
        self.assertEqual(rep["silence_ttl_summary"]["dsr_n_trials"], 104)
        self.assertEqual(rep["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["gates"]["structural_viability"]["status"], "PASS")
        self.assertNotEqual(rep["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["verdict"], "RETIRED")

    def test_02_s4a_hardened_same_condition_binary_ctf_instant_merge_only(self) -> None:
        yb = _mk_book("tok_yes_1", 0.44, 0.46, ask_sz=80.0)
        nb = _mk_book("tok_no_1", 0.46, 0.49, ask_sz=80.0)

        # Valid same-condition standard binary CTF (`neg_risk=False`) disputed instant-merge
        ok = evaluate_s4a_disputed_complete_set_merge(
            market_id="991001",
            condition_id="0xabc123def456",
            neg_risk=False,
            question="Objective economic release market",
            uma_status="disputed",
            yes_book=yb,
            no_book=nb,
            fees_enabled=False,
            fee_type="zero_fee",
            nav_usd=1000.0,
        )
        self.assertIsNotNone(ok)
        assert ok is not None
        self.assertEqual(ok["mode"], "TAKER_INSTANT_MERGE")
        self.assertEqual(ok["execution_mode"], "TAKER_INSTANT_MERGE")
        self.assertFalse(ok["neg_risk"])
        self.assertEqual(ok["condition_id"], "0xabc123def456")
        self.assertGreaterEqual(ok["shares"], 5.0)
        self.assertLessEqual(ok["combined_cost"], 0.985)
        self.assertLess(ok["combined_cost_15x"], 0.9985)
        self.assertGreaterEqual(ok["yes_depth_mult"], 2.0)
        self.assertGreaterEqual(ok["no_depth_mult"], 2.0)
        self.assertGreaterEqual(ok["yes_spent_usd"], 1.02)
        self.assertGreaterEqual(ok["no_spent_usd"], 1.02)
        self.assertIs(evaluate_s4a_disputed_merge, evaluate_s4a_disputed_complete_set_merge)

        # Hard vetoes: neg_risk != False, empty condition_id, cross-condition tokens, KMIA, non-disputed, maker mode
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xabc123def456", neg_risk=True,
                question="NegRisk disputed", uma_status="disputed", yes_book=yb, no_book=nb,
                fees_enabled=False, fee_type="zero_fee",
            )
        )
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="", neg_risk=False,
                question="Missing conditionId", uma_status="disputed", yes_book=yb, no_book=nb,
                fees_enabled=False, fee_type="zero_fee",
            )
        )
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xcondA", yes_condition_id="0xcondA", no_condition_id="0xcondB",
                neg_risk=False, question="Cross-condition box", uma_status="disputed", yes_book=yb, no_book=nb,
                fees_enabled=False, fee_type="zero_fee",
            )
        )
        for kmia_id in ("6707502", "6707503"):
            self.assertIsNone(
                evaluate_s4a_disputed_complete_set_merge(
                    market_id=kmia_id, condition_id="0xabc123", neg_risk=False,
                    question="Objective market", uma_status="disputed", yes_book=yb, no_book=nb,
                    fees_enabled=False, fee_type="zero_fee",
                )
            )
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xabc123", neg_risk=False,
                question="Proposed market", uma_status="proposed", yes_book=yb, no_book=nb,
                fees_enabled=False, fee_type="zero_fee",
            )
        )
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xabc123", neg_risk=False,
                question="Disputed maker attempt", uma_status="disputed", yes_book=yb, no_book=nb,
                fees_enabled=False, fee_type="zero_fee", execution_mode="POST_ONLY_MAKER",
            )
        )

        # Reject thin L2 ask depth (< 2.0x of 5.0 min shares = < 10.0 shares)
        yb_thin = _mk_book("tok_yes_1", 0.44, 0.46, ask_sz=8.5)
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xabc123", neg_risk=False,
                question="Thin book", uma_status="disputed", yes_book=yb_thin, no_book=nb,
                fees_enabled=False, fee_type="zero_fee",
            )
        )

        # Reject passive catch-bid when asks > 0.985 (zero resting single-leg maker mode on disputed books!)
        yb_wide = _mk_book("tok_yes_1", 0.40, 0.52, bid_sz=100.0, ask_sz=100.0)
        nb_wide = _mk_book("tok_no_1", 0.42, 0.51, bid_sz=100.0, ask_sz=100.0)
        self.assertIsNone(
            evaluate_s4a_disputed_complete_set_merge(
                market_id="991001", condition_id="0xabc123", neg_risk=False,
                question="Wide disputed book", uma_status="disputed", yes_book=yb_wide, no_book=nb_wide,
                fees_enabled=False, fee_type="zero_fee",
            )
        )

        # End-to-end arena run_cycle_with_data under default PAUSED_LIVE_SHADOW_TRACKS executes binary S4A & blocks NegRisk
        now_ts = 1_797_270_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            disputed_rows = [
                {
                    "id": "881001",
                    "conditionId": "0x111122223333",
                    "negRisk": False,
                    "question": "Objective numeric binary CTF market",
                    "umaResolutionStatus": "disputed",
                    "endDate": "2026-12-16T00:00:00Z",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "clobTokenIds": '["y_bin", "n_bin"]',
                    "outcomes": '["Yes", "No"]',
                },
                {
                    "id": "881002",
                    "conditionId": "0x999988887777",
                    "negRisk": True,
                    "question": "NegRisk disputed leg must be vetoed",
                    "umaResolutionStatus": "disputed",
                    "endDate": "2026-12-16T00:00:00Z",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                    "clobTokenIds": '["y_nr", "n_nr"]',
                    "outcomes": '["Yes", "No"]',
                },
            ]
            books = {
                "y_bin": _mk_book("y_bin", 0.44, 0.46, ask_sz=90.0),
                "n_bin": _mk_book("n_bin", 0.46, 0.49, ask_sz=90.0),
                "y_nr": _mk_book("y_nr", 0.44, 0.46, ask_sz=90.0),
                "n_nr": _mk_book("n_nr", 0.46, 0.49, ask_sz=90.0),
            }
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=disputed_rows,
                books=books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            closed_s4a = arena.state["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["closed_trades"]
            self.assertEqual(len(closed_s4a), 1)
            self.assertEqual(closed_s4a[0]["market_id"], "881001")
            self.assertEqual(closed_s4a[0]["exit_reason"], "INSTANT_CTF_MERGE")
            self.assertEqual(len(arena.state["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]["resting_quotes"]), 0)

    def test_03_r0_28_usgs_reviewed_only_and_r0_29_xtracker_monotonic_floor_locks(self) -> None:
        now_ts = datetime(2026, 12, 14, 15, 0, 0, tzinfo=timezone.utc).timestamp()

        # 1. USGS FDSN GeoJSON snapshot retains ONLY `"status" == "reviewed"` events
        fake_geojson = {
            "features": [
                {"properties": {"time": int((now_ts - 7200) * 1000), "mag": 6.2, "status": "reviewed"}},
                {"properties": {"time": int((now_ts - 3600) * 1000), "mag": 6.4, "status": "reviewed"}},
                {"properties": {"time": int((now_ts - 1800) * 1000), "mag": 6.8, "status": "automatic"}},
                {"properties": {"time": int((now_ts - 900) * 1000), "mag": 6.5, "status": "preliminary"}},
            ]
        }
        with mock.patch.object(bsa, "_http_json", return_value=fake_geojson):
            snap_q = bsa.fetch_usgs_earthquakes_snapshot(now_ts)
        self.assertEqual(len(snap_q), 2)
        self.assertTrue(all(r[2] == "reviewed" for r in snap_q))

        ev_q = {
            "id": "ev_usgs_dec",
            "title": "How many 6.0+ earthquakes between December 8 and December 16, 2026?",
            "endDate": "2026-12-16T23:59:59Z",
            "markets": [
                {
                    "id": "q_ge2",
                    "conditionId": "0xq_ge2",
                    "question": "Will there be 2 or more 6.0+ earthquakes between December 8 and December 16, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["yq2", "nq2"]',
                    "endDate": "2026-12-16T23:59:59Z",
                    "resolutionSource": "https://earthquake.usgs.gov/fdsnws/event/1/query",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
                {
                    "id": "q_ge3",
                    "conditionId": "0xq_ge3",
                    "question": "Will there be 3 or more 6.0+ earthquakes between December 8 and December 16, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["yq3", "nq3"]',
                    "endDate": "2026-12-16T23:59:59Z",
                    "resolutionSource": "https://earthquake.usgs.gov/fdsnws/event/1/query",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
            ],
        }
        q_books = {
            "yq2": _mk_book("yq2", 0.97, 0.99, ask_sz=80.0),
            "nq2": _mk_book("nq2", 0.005, 0.02, ask_sz=80.0),
            "yq3": _mk_book("yq3", 0.96, 0.98, ask_sz=80.0),
            "nq3": _mk_book("nq3", 0.01, 0.03, ask_sz=80.0),
        }
        # Only 2 reviewed events (automatic/preliminary ignored) -> `2 or more` YES locked; `3 or more` NOT locked!
        cands_28 = evaluate_r0_28_usgs_exceeded_count_locks(
            [ev_q],
            fake_geojson["features"],
            q_books,
            now_ts=now_ts,
            parse_quake_fn=parse_earthquake_question,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(cands_28), 1)
        self.assertEqual(cands_28[0]["market_id"], "q_ge2")
        self.assertEqual(cands_28[0]["side"], "YES")
        self.assertEqual(cands_28[0]["strict_quake_count"], 2)

        # 2. R0_29 XTracker single-month span matching & monotonic `verified_count >= K` floor locks
        ev_xt = {
            "id": "ev_elon_w",
            "title": "Elon Musk # tweets December 11 - 18?",
            "endDate": "2026-12-18T17:00:00Z",
            "markets": [
                {
                    "id": "xt_lt200",
                    "conditionId": "0xxt1",
                    "groupItemTitle": "less than 200",
                    "question": "Will Elon Musk post less than 200 tweets December 11-18, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y_lt", "n_lt"]',
                    "endDate": "2026-12-18T17:00:00Z",
                    "_official_source_tag": "xtracker",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
                {
                    "id": "xt_ge200",
                    "conditionId": "0xxt2",
                    "groupItemTitle": ">= 200",
                    "question": "Will Elon Musk post 200 or more tweets December 11-18, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y_ge", "n_ge"]',
                    "endDate": "2026-12-18T17:00:00Z",
                    "_official_source_tag": "xtracker",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
                {
                    "id": "xt_mid",
                    "conditionId": "0xxt3",
                    "groupItemTitle": "200–219",
                    "question": "Will Elon Musk post 200–219 tweets December 11-18, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y_mid", "n_mid"]',
                    "endDate": "2026-12-18T17:00:00Z",
                    "_official_source_tag": "xtracker",
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
            ],
        }
        xt_wins = [
            {
                "id": "trk_1",
                "handle": "elonmusk",
                "title": "Elon Musk tweets Dec 11 - Dec 18",
                "start_ts": datetime(2026, 12, 11, 17, 0, tzinfo=timezone.utc).timestamp(),
                "end_ts": datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc).timestamp(),
                "verified_count": 200,
                "current_count": 200,
            }
        ]
        xt_books = {
            "y_lt": _mk_book("y_lt", 0.004, 0.015, ask_sz=100.0),
            "n_lt": _mk_book("n_lt", 0.982, 0.992, ask_sz=100.0),
            "y_ge": _mk_book("y_ge", 0.984, 0.991, ask_sz=100.0),
            "n_ge": _mk_book("n_ge", 0.005, 0.016, ask_sz=100.0),
            "y_mid": _mk_book("y_mid", 0.45, 0.48, ask_sz=100.0),
            "n_mid": _mk_book("n_mid", 0.50, 0.53, ask_sz=100.0),
        }
        cands_29 = evaluate_r0_29_xtracker_exceeded_count_locks(
            [ev_xt],
            xt_wins,
            xt_books,
            now_ts=now_ts,
            match_xtracker_fn=bsa.match_xtracker_window,
            parse_count_bounds_fn=parse_count_bucket_bounds,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        by_mid_29 = {c["market_id"]: c for c in cands_29}
        self.assertEqual(set(by_mid_29.keys()), {"xt_lt200", "xt_ge200"})
        self.assertEqual(by_mid_29["xt_lt200"]["side"], "NO")
        self.assertEqual(by_mid_29["xt_ge200"]["side"], "YES")

    def test_04_r0_30_direct_noaa_tgftp_conditional_get_and_strict_d006_safety(self) -> None:
        # Adaptive cadence: :50-:57 UTC boost (30s) vs off-window (120s)
        ts_boost = datetime(2026, 12, 14, 15, 53, 10, tzinfo=timezone.utc).timestamp()
        ts_off = datetime(2026, 12, 14, 15, 25, 10, tzinfo=timezone.utc).timestamp()
        self.assertEqual(bsa.noaa_tgftp_poll_ttl_sec(ts_boost), 30.0)
        self.assertEqual(bsa.noaa_tgftp_poll_ttl_sec(ts_off), 120.0)

        # D-006 parser checks: `$` maintenance flag, T-group tenth-degree vs ±0.55°C unverified cushion, KMIA block
        raw_tgroup = "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 04/M01 A3010 RMK AO2 SLP198 T00441011\n"
        raw_no_tg = "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 04/M01 A3010\n"
        raw_maint = "2026/12/14 20:53\nKORD 142053Z 26011KT 10SM FEW035 09/M01 A3010 RMK AO2 T00941011 $\n"
        raw_kmia = "2026/12/14 19:53\nKMIA 141953Z 09010KT 10SM FEW025 27/19 A3005 RMK AO2 T02720194\n"

        p_tg = parse_noaa_tgftp_metar_txt(raw_tgroup)
        p_notg = parse_noaa_tgftp_metar_txt(raw_no_tg)
        p_mnt = parse_noaa_tgftp_metar_txt(raw_maint)
        self.assertIsNone(parse_noaa_tgftp_metar_txt(raw_kmia))
        assert p_tg is not None and p_notg is not None and p_mnt is not None

        self.assertTrue(p_tg["has_t_group"])
        self.assertAlmostEqual(p_tg["t_group_c"], 4.4, places=2)
        self.assertAlmostEqual(p_tg["sensor_cushion_c"], 0.05, places=3)
        self.assertFalse(p_tg["has_maintenance_indicator"])

        self.assertFalse(p_notg["has_t_group"])
        self.assertAlmostEqual(p_notg["sensor_cushion_c"], 0.55, places=3)
        self.assertAlmostEqual(p_notg["verified_floor_c"], 3.45, places=3)

        self.assertTrue(p_mnt["has_maintenance_indicator"])
        self.assertTrue(p_mnt["has_maintenance_flag"])

        # WMO trailing `=` message terminators & `$=` maintenance suffix
        raw_wmo_eq = "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 18/10 A3012 RMK AO2 T01830100=\n"
        raw_wmo_maint_eq = "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 18/10 A3012 RMK AO2 T01830100 $=\n"
        p_wmo = parse_noaa_tgftp_metar_txt(raw_wmo_eq)
        p_wmo_mnt = parse_noaa_tgftp_metar_txt(raw_wmo_maint_eq)
        assert p_wmo is not None and p_wmo_mnt is not None
        self.assertEqual(p_wmo["body_temp_c"], 18.0)
        self.assertTrue(p_wmo["has_t_group"])
        self.assertAlmostEqual(p_wmo["t_group_c"], 18.3, places=2)
        self.assertFalse(p_wmo["has_maintenance_indicator"])
        self.assertTrue(p_wmo_mnt["has_maintenance_indicator"])
        self.assertFalse(p_wmo_mnt["has_t_group"])

        # D-006 body-vs-T-group > 0.65°C garbled discrepancy guard -> reject T-group & taint observation!
        raw_garbled_tg = "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 04/M01 A3010 RMK AO2 T01441011\n"
        p_garbled = parse_noaa_tgftp_metar_txt(raw_garbled_tg)
        assert p_garbled is not None
        self.assertTrue(p_garbled["t_group_anomaly"])
        self.assertFalse(p_garbled["has_t_group"])
        self.assertIsNone(p_garbled["t_group_c"])
        self.assertTrue(p_garbled["has_maintenance_flag"])
        self.assertTrue(p_garbled["has_maintenance_indicator"])

        # Conditional GET (`If-Modified-Since` / `If-None-Match` + HTTP 304 Not Modified + network error fail-closed)
        seen_headers = []

        class _FakeResp:
            def __init__(self, body: bytes, headers: dict):
                self._buf = io.BytesIO(body)
                self.headers = headers

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        call_n = {"n": 0}

        def _fake_urlopen(req, timeout=1.5):
            call_n["n"] += 1
            seen_headers.append({k.lower(): v for k, v in req.header_items()})
            if call_n["n"] == 1:
                return _FakeResp(
                    raw_tgroup.encode("utf-8"),
                    {"Last-Modified": "Mon, 14 Dec 2026 19:53:00 GMT", "ETag": '"kord-1953"'},
                )
            if call_n["n"] == 2:
                raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, None)
            raise urllib.error.URLError("simulated timeout")

        tg_cache: dict = {}
        now_w = datetime(2026, 12, 14, 19, 54, 0, tzinfo=timezone.utc).timestamp()
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            s1 = bsa.fetch_noaa_tgftp_station_metar_push(["KORD", "KMIA"], now_w, cache=tg_cache)
            self.assertIn("KORD", s1)
            self.assertNotIn("KMIA", s1)
            # Inside 30s TTL -> zero extra HTTP calls
            s_cached = bsa.fetch_noaa_tgftp_station_metar_push(["KORD"], now_w + 10.0, cache=tg_cache)
            self.assertEqual(call_n["n"], 1)
            self.assertEqual(s_cached["KORD"]["t_group_c"], 4.4)
            # After 30s boost TTL -> sends If-Modified-Since & ETag and handles HTTP 304 cleanly
            s_304 = bsa.fetch_noaa_tgftp_station_metar_push(["KORD"], now_w + 35.0, cache=tg_cache)
            self.assertEqual(call_n["n"], 2)
            self.assertEqual(seen_headers[1].get("if-modified-since"), "Mon, 14 Dec 2026 19:53:00 GMT")
            self.assertEqual(seen_headers[1].get("if-none-match"), '"kord-1953"')
            self.assertEqual(s_304["KORD"]["t_group_c"], 4.4)
            # Uncached station with network error fails closed (empty result, zero crash)
            s_err = bsa.fetch_noaa_tgftp_station_metar_push(["KLAX"], now_w + 35.0, cache=tg_cache)
            self.assertEqual(s_err, {})

        # Borderline 39°F (`3.889°C`) Chicago bracket on Dec 14:
        #   - T-group `+4.4°C` (`39.92°F`, cushion 0.05°C) PROVES `> 39°F` -> `NO = $1.00`!
        #   - Integer-only `04°C` WITHOUT T-group (`4.0 - 0.55 = 3.45°C = 38.21°F`) MUST BE VETOED!
        #   - Subsequent `$` maintenance report taints the station-day and MUST VETO!
        wx_chi = {
            "id": "wx_kord_39f",
            "conditionId": "0xwx_kord_39f",
            "question": "Will the highest temperature in Chicago be 39°F or below on December 14?",
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["y_chi", "n_chi"]',
            "endDate": "2026-12-15T06:00:00Z",
            "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=KORD",
            "feesEnabled": False,
            "feeType": "zero_fee",
        }
        wx_disp = dict(wx_chi, id="wx_disp", umaResolutionStatus="disputed")
        wx_kmia = dict(wx_chi, id="6707502")
        wx_books = {
            "y_chi": _mk_book("y_chi", 0.004, 0.012, ask_sz=100.0),
            "n_chi": _mk_book("n_chi", 0.985, 0.992, ask_sz=100.0),
        }
        tz_map = {"KORD": -21600}

        obs_tg = bsa.merge_tgftp_push_into_metar_obs({}, {"KORD": p_tg}, tz_map, now_w)
        r30_tg = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_chi, wx_disp, wx_kmia], obs_tg, GLOBAL_WEATHER_STATIONS, wx_books,
            now_ts=now_w, parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
            extract_date_fn=extract_question_date_ymd, extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(r30_tg), 1)
        self.assertEqual(r30_tg[0]["market_id"], "wx_kord_39f")
        self.assertEqual(r30_tg[0]["side"], "NO")

        obs_notg = bsa.merge_tgftp_push_into_metar_obs({}, {"KORD": p_notg}, tz_map, now_w)
        r30_notg = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_chi], obs_notg, GLOBAL_WEATHER_STATIONS, wx_books,
            now_ts=now_w, parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
            extract_date_fn=extract_question_date_ymd, extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(r30_notg, [])

        # Tainting obs_tg with a subsequent `$` maintenance report blocks the entire day
        obs_tainted = bsa.merge_tgftp_push_into_metar_obs(obs_tg, {"KORD": p_mnt}, tz_map, now_w + 3600.0)
        r30_mnt = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_chi], obs_tainted, GLOBAL_WEATHER_STATIONS, wx_books,
            now_ts=now_w + 3600.0, parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
            extract_date_fn=extract_question_date_ymd, extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(r30_mnt, [])

        # Garbled >0.65°C body-vs-T-group discrepancy also taints the day and vetoes R0_30
        obs_garb = bsa.merge_tgftp_push_into_metar_obs({}, {"KORD": p_garbled}, tz_map, now_w)
        self.assertEqual(
            evaluate_r0_30_metar_strict_exceeded_locks(
                [wx_chi], obs_garb, GLOBAL_WEATHER_STATIONS, wx_books,
                now_ts=now_w, parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
                extract_date_fn=extract_question_date_ymd, extract_tokens_fn=bsa.extract_yes_no_tokens,
            ),
            [],
        )

        # Afternoon corroborated body peak (`28.0°C - 0.55°C = 27.45°C`) MUST NOT be overwritten by a cooler
        # evening `T`-group (`19.4°C - 0.05°C = 19.35°C`)!
        wx_chi_26c = dict(
            wx_chi,
            id="wx_kord_26c",
            conditionId="0xwx_kord_26c",
            question="Will the highest temperature in Chicago be 26°C or below on December 14?",
        )
        obs_afternoon_batch = {
            "KORD": {
                "2026-12-14": {
                    "max_c": 28.0,
                    "second_max_c": 28.0,
                    "latest_c": 20.0,
                    "latest_ts": now_w - 600.0,
                    "min_local_hour": 6.0,
                    "local_hour": 13.5,
                    "is_today": True,
                    "obs_count": 8,
                    "utc_offset_sec": -21600,
                    "raw_ob": "KORD 141900Z 20/10",
                    "has_maintenance_flag": False,
                }
            }
        }
        p_evening_cool = parse_noaa_tgftp_metar_txt(
            "2026/12/14 19:53\nKORD 141953Z 26011KT 10SM FEW035 19/10 A3012 RMK AO2 T01940100=\n"
        )
        assert p_evening_cool is not None
        obs_eve_merged = bsa.merge_tgftp_push_into_metar_obs(
            obs_afternoon_batch, {"KORD": p_evening_cool}, tz_map, now_w
        )
        r30_eve = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_chi_26c], obs_eve_merged, GLOBAL_WEATHER_STATIONS, wx_books,
            now_ts=now_w, parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
            extract_date_fn=extract_question_date_ymd, extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(r30_eve), 1)
        self.assertEqual(r30_eve[0]["market_id"], "wx_kord_26c")
        self.assertEqual(r30_eve[0]["side"], "NO")
        self.assertAlmostEqual(r30_eve[0]["verified_floor_c"], 27.45, places=2)

        # `carry_forward_metar_intraday_tgftp_state` preserves intraday T-group peaks AND `$` maintenance taint
        # across 180s batch `fetch_metar_station_obs` refreshes!
        fresh_batch_plain = {
            "KORD": {
                "2026-12-14": {
                    "max_c": 4.0,
                    "second_max_c": 4.0,
                    "latest_c": 4.0,
                    "latest_ts": now_w + 180.0,
                    "min_local_hour": 6.0,
                    "local_hour": 14.0,
                    "is_today": True,
                    "obs_count": 6,
                    "utc_offset_sec": -21600,
                    "raw_ob": "KORD 142000Z 04/M01",
                    "has_maintenance_flag": False,
                }
            }
        }
        carried_tg = bsa.carry_forward_metar_intraday_tgftp_state(fresh_batch_plain, obs_tg, now_w + 180.0)
        self.assertTrue(carried_tg["KORD"]["2026-12-14"]["has_t_group"])
        self.assertAlmostEqual(carried_tg["KORD"]["2026-12-14"]["t_group_max_c"], 4.4, places=2)
        carried_mnt = bsa.carry_forward_metar_intraday_tgftp_state(fresh_batch_plain, obs_tainted, now_w + 3780.0)
        self.assertTrue(carried_mnt["KORD"]["2026-12-14"]["has_maintenance_flag"])
        self.assertTrue(carried_mnt["KORD"]["2026-12-14"]["has_maintenance_indicator"])

        # `_STATIC_STATION_TZ_OFFSETS` station `KJFK` (not in `GLOBAL_WEATHER_STATIONS`) passes R0_30 inside
        # `arena.run_cycle_with_data` via `{**GLOBAL_WEATHER_STATIONS, **self._station_tz_offsets}`!
        p_jfk = parse_noaa_tgftp_metar_txt(
            "2026/12/14 19:53\nKJFK 141953Z 28012KT 10SM FEW040 08/M01 A3015 RMK AO2 T00831011=\n"
        )
        assert p_jfk is not None
        wx_jfk = {
            "id": "wx_kjfk_44f",
            "conditionId": "0xwx_kjfk_44f",
            "question": "Will the highest temperature at JFK Airport be 44°F or below on December 14?",
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["y_jfk", "n_jfk"]',
            "endDate": "2026-12-15T06:00:00Z",
            "resolutionSource": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/KJFK.TXT",
            "feesEnabled": False,
            "feeType": "zero_fee",
        }
        jfk_books = {
            "y_jfk": _mk_book("y_jfk", 0.004, 0.012, ask_sz=120.0),
            "n_jfk": _mk_book("n_jfk", 0.975, 0.985, ask_sz=120.0),
        }
        with tempfile.TemporaryDirectory() as td_jfk:
            arena_jfk = bsa.BarbellShadowArena(
                out_dir=Path(td_jfk), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS
            )
            obs_jfk = bsa.merge_tgftp_push_into_metar_obs({}, {"KJFK": p_jfk}, arena_jfk._station_tz_offsets, now_w)
            arena_jfk.run_cycle_with_data(
                now_ts=now_w, top_events=[], newest_markets=[], disputed_markets=[],
                books=jfk_books, deribit_snap={}, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                metar_obs=obs_jfk, metar_weather_markets=[wx_jfk],
            )
            tr_r30 = arena_jfk.state["tracks"]["R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK"]
            open_mids_r30 = {p.get("market_id") for p in tr_r30.get("open_positions", {}).values()}
            self.assertIn("wx_kjfk_44f", open_mids_r30)

    def test_05_r0_44_post_clinch_uma_proposed_reward_shield_and_d007_15pct_cap(self) -> None:
        now_ts = 1_797_270_000.0
        rewards_by_mid = {
            "910001": {"daily_pool_usd": 12.0, "rewards_min_size": 20, "rewards_max_spread_cents": 3.5},
            "910002": {"rewardsDailyRate": 10.0, "rewardsMinSize": 20, "rewardsMaxSpread": 0.035},
            "910003": {"rewardsDailyRate": 50.0, "rewardsMinSize": 250, "rewardsMaxSpread": 0.045},  # >15% of $1000 NAV -> must reject!
            "910004": {"daily_pool_usd": 25.0, "rewards_min_size": 20, "rewards_max_spread_cents": 3.5},  # disputed -> must reject!
            "6707502": {"daily_pool_usd": 30.0, "rewards_min_size": 20, "rewards_max_spread_cents": 3.5},  # KMIA -> must reject!
        }
        mkts = [
            {
                "id": "910001",
                "conditionId": "0xpc910001",
                "_event_id": "EV_SAME_1",
                "question": "Settled macro event leg A awaiting UMA liveness",
                "umaResolutionStatus": "proposed",
                "outcomes": '["Yes", "No"]',
                "outcomePrices": '["0.994", "0.006"]',
                "clobTokenIds": '["y_pc1", "n_pc1"]',
                "endDate": "2026-12-14T12:00:00Z",  # nominal endDate already passed during 2h UMA challenge window
                "feesEnabled": True,
                "feeType": "politics_fees",
            },
            {
                "id": "910002",
                "conditionId": "0xpc910002",
                "_event_id": "EV_SAME_1",
                "question": "Settled macro event sibling leg B awaiting UMA liveness",
                "umaResolutionStatus": "proposed",
                "outcomes": '["Yes", "No"]',
                "outcomePrices": '["0.005", "0.995"]',
                "clobTokenIds": '["y_pc2", "n_pc2"]',
                "endDate": "2026-12-14T12:00:00Z",
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "910003",
                "conditionId": "0xpc910003",
                "_event_id": "EV_BIG_MIN",
                "question": "Min-size 250 exceeds 15% of $1000 NAV ($150)",
                "umaResolutionStatus": "proposed",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_pc3", "n_pc3"]',
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "910004",
                "conditionId": "0xpc910004",
                "_event_id": "EV_DISP",
                "question": "Disputed market must never enter POST_CLINCH_REWARD_SHIELD",
                "umaResolutionStatus": "disputed",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_pc4", "n_pc4"]',
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "6707502",
                "conditionId": "0xkmia",
                "_event_id": "EV_KMIA",
                "question": "Frozen KMIA market",
                "umaResolutionStatus": "proposed",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_pc5", "n_pc5"]',
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
        ]
        books = {
            "y_pc1": _mk_book("y_pc1", 0.991, 0.995, bid_sz=150.0, ask_sz=150.0),
            "n_pc1": _mk_book("n_pc1", 0.002, 0.009, bid_sz=150.0, ask_sz=150.0),
            "y_pc2": _mk_book("y_pc2", 0.002, 0.008, bid_sz=150.0, ask_sz=150.0),
            "n_pc2": _mk_book("n_pc2", 0.993, 0.997, bid_sz=150.0, ask_sz=150.0),
            "y_pc3": _mk_book("y_pc3", 0.990, 0.995, bid_sz=500.0, ask_sz=500.0),
            "n_pc3": _mk_book("n_pc3", 0.002, 0.010, bid_sz=500.0, ask_sz=500.0),
            "y_pc4": _mk_book("y_pc4", 0.990, 0.995, bid_sz=150.0, ask_sz=150.0),
            "n_pc4": _mk_book("n_pc4", 0.002, 0.010, bid_sz=150.0, ask_sz=150.0),
            "y_pc5": _mk_book("y_pc5", 0.990, 0.995, bid_sz=150.0, ask_sz=150.0),
            "n_pc5": _mk_book("n_pc5", 0.002, 0.010, bid_sz=150.0, ask_sz=150.0),
        }
        cands = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            mkts,
            books,
            rewards_by_mid,
            now_ts=now_ts,
            nav_usd=1000.0,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        # 910001 consumes the full 15% ($150.00) D-007 event cap on EV_SAME_1, so sibling 910002 cannot breach 15%;
        # 910003 (min_size=250 > $150 cap), 910004 (disputed), and 6707502 (KMIA) are all rejected!
        self.assertEqual(len(cands), 1)
        c0 = cands[0]
        self.assertEqual(c0["market_id"], "910001")
        self.assertEqual(c0["sub_engine"], "POST_CLINCH_REWARD_SHIELD")
        self.assertEqual(c0["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c0["side"], "YES")
        self.assertEqual(c0["fee_rate"], 0.0)
        self.assertGreaterEqual(c0["limit_px"], 0.985)
        self.assertLessEqual(c0["limit_px"], 0.998)
        self.assertGreaterEqual(c0["shares"], 20.0)
        self.assertLessEqual(c0["notional_usd"], 150.0 + 1e-6)
        self.assertEqual(c0["min_guaranteed_payout_per_share"], 1.0)
        self.assertGreater(c0["redemption_carry_per_share"], 0.002)
        self.assertGreater(c0["est_daily_reward_usd"], 0.0)
        # Strict D-007 cross-module contract: single-leg POST_CLINCH_REWARD_SHIELD MUST explicitly set
        # `c1_instant_merge_eligible=False` and `negrisk_instant_convert_eligible=False` so live executor
        # (`sig.get("c1_instant_merge_eligible") is not False`) never promotes it to the 35% COMPLETE_SET cap!
        self.assertIs(c0["c1_instant_merge_eligible"], False)
        self.assertIs(c0["negrisk_instant_convert_eligible"], False)

        sig = build_r0_live_bridge_signal_from_cand(
            c0,
            track_id="R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            books=books,
            now_ts=now_ts,
        )
        self.assertIsNotNone(sig)
        assert sig is not None
        self.assertTrue(sig["post_clinch_reward_shield"])
        self.assertTrue(sig["deterministic_clinch_verified"])
        self.assertEqual(sig["execution_mode"], "POST_ONLY_MAKER")
        self.assertIs(sig["c1_instant_merge_eligible"], False)
        self.assertIs(sig["negrisk_instant_convert_eligible"], False)
        self.assertFalse(sig.get("c1_instant_merge_eligible") is not False)

        # Opposite-side book confirmation MUST fail closed if `o_bk` is missing OR opposite ask > $0.05 / bid > $0.03!
        books_missing_opp = {"y_pc1": books["y_pc1"]}
        self.assertEqual(
            evaluate_r0_44_hedged_lp_reward_complete_set_shield(
                [mkts[0]], books_missing_opp, rewards_by_mid,
                now_ts=now_ts, nav_usd=1000.0, extract_tokens_fn=bsa.extract_yes_no_tokens,
            ),
            [],
        )
        books_elevated_opp = {
            "y_pc1": books["y_pc1"],
            "n_pc1": _mk_book("n_pc1", 0.004, 0.08, bid_sz=150.0, ask_sz=150.0),
        }
        self.assertEqual(
            evaluate_r0_44_hedged_lp_reward_complete_set_shield(
                [mkts[0]], books_elevated_opp, rewards_by_mid,
                now_ts=now_ts, nav_usd=1000.0, extract_tokens_fn=bsa.extract_yes_no_tokens,
            ),
            [],
        )

    def test_06_zero_trust_permission_gate_and_pure_lf_hygiene(self) -> None:
        owned_rel_paths = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "tests/test_pcl174_arena_s4a_r0_push_and_rewards.py",
        ]
        for rel in owned_rel_paths:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF bytes detected in {rel}")

        gate = PermissionGate()
        ok, reasons = gate.inspect_candidate_diff(
            changed_files=owned_rel_paths,
            diff_text="+REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS S4A binary CTF R0_28..30 push R0_44 post-clinch rewards\n",
        )
        self.assertTrue(ok, f"PermissionGate rejected Track 4 files: {reasons}")
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
