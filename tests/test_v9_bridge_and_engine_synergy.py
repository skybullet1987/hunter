import asyncio
import json
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.paa_os.permissions import PermissionGate
import src.polymarket_research.alpha_124_shadow_daemon as a124
from src.polymarket_research.full_throttle_pipeline import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    HarvesterCandidateBridge,
    InstrumentOrderBook,
    PeerModuleBridge,
    StateSpaceBuilder,
    UniversalArbVerifier,
    VerificationConfig,
    _extract_market_fee_spec,
    _reclaim_process_memory,
    coerce_to_pipeline_record,
)
import src.polymarket_research.polymarket_terminal_recorder as ptr
from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_strict_pure_riskless_candidate
from src.polymarket_research.v8_profit_maximization_engines import (
    FeeScheduleSpec,
    V8NormalizedBook,
    compute_lp2a_composite_rank_score,
    evaluate_lp_reward_and_rebate_market,
)


def _iso_future(now_ts: float, delta_sec: float) -> str:
    return datetime.fromtimestamp(now_ts + delta_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestV9BridgeAndEngineSynergy(unittest.TestCase):
    """
    DOMINUS v9 — Upstream Candidate Producers, Full-Throttle & Alpha124 Live Bridge Synergy,
    LP_2A Cover-Floor Upgrade, and Swapless 2-vCPU Daemon CPU Diet (`@bridge-engines`).
    """

    def test_01_active_book_clinch_ranking_enrichment_and_immediate_snipe(self) -> None:
        now_ts = 1_794_600_000.0

        # 1. Verify post-clinch snipe ceiling (`<= $0.996` fee-bearing, `<= $0.998` 0%-fee <= 2h)
        cap_fee = a124.Alpha124ShadowDaemon.compute_live_8e_clinch_max_eff_px(
            0.991, rem_sec=3600.0, p_lock=1.0, zero_fee=False
        )
        cap_zf = a124.Alpha124ShadowDaemon.compute_live_8e_clinch_max_eff_px(
            0.991, rem_sec=3600.0, p_lock=1.0, zero_fee=True
        )
        self.assertAlmostEqual(cap_fee, 0.996, places=4)
        self.assertAlmostEqual(cap_zf, 0.998, places=4)

        # 2. Verify Alpha124 single-leg taker (`SINGLE_LEG_LOCK`) & maker (`SINGLE_LEG_MAKER_LOCK`) enrichment + Stage C parity
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            orig_cand = a124.D1_LIVE_CANDIDATES_FILE
            orig_state = a124.STATE_FILE
            try:
                a124.D1_LIVE_CANDIDATES_FILE = cand_p
                a124.STATE_FILE = state_p
                daemon = a124.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
                daemon.uma_proposed_markets["991001"] = {"id": "991001", "volume24hr": 18_500.0}

                bk_win = {
                    "bids": [{"price": "0.992", "size": "40"}],
                    "asks": [{"price": "0.995", "size": "30"}],
                    "minimum_tick_size": "0.001",
                }
                bk_opp = {
                    "bids": [{"price": "0.002", "size": "25"}],
                    "asks": [{"price": "0.010", "size": "50"}],
                    "minimum_tick_size": "0.001",
                }
                ok_sll = daemon.emit_live_single_leg_lock_candidate(
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="NBA",
                    dedupe_key="TEST_SLL_SNIPE_991001",
                    token_id="tok_win_991001",
                    opp_token_id="tok_opp_991001",
                    market_id="991001",
                    condition_id="0xcond991001",
                    side_label="YES",
                    display_label="Clinched NBA Final",
                    bk_win=bk_win,
                    bk_opp=bk_opp,
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=False,
                    close_ts=now_ts + 3600.0,
                    now_ts=now_ts,
                    max_lock_eff_px=0.998,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    event_id="ev_991001",
                )
                self.assertTrue(ok_sll)

                bk_mkr = {
                    "bids": [{"price": "0.993", "size": "35"}],
                    "asks": [{"price": "0.999", "size": "20"}],
                    "minimum_tick_size": "0.001",
                }
                ok_mkr = daemon.emit_live_single_leg_maker_lock_candidate(
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="NBA",
                    dedupe_key="TEST_MKR_LOCK_991001",
                    pair_dedupe_key="PAIR_991001",
                    token_id="tok_win_991001",
                    opp_token_id="tok_opp_991001",
                    market_id="991001",
                    condition_id="0xcond991001",
                    side_label="YES",
                    display_label="Clinched NBA Maker Lock",
                    bk_win=bk_mkr,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 3600.0,
                    now_ts=now_ts,
                    min_resting_bid=0.945,
                    max_resting_bid=0.997,
                    min_maker_edge=0.003,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    event_id="ev_991001",
                )
                self.assertTrue(ok_mkr)

                rows = [json.loads(line) for line in cand_p.read_text(encoding="utf-8").splitlines() if line.strip()]
                self.assertEqual(len(rows), 2)
                for r in rows:
                    self.assertIn("ask_depth_usd", r)
                    self.assertGreater(float(r["ask_depth_usd"]), 10.0)
                    self.assertIn("best_ask", r)
                    self.assertAlmostEqual(float(r["volume_24hr"]), 18_500.0, places=2)
                    self.assertTrue(bool(r["is_zero_fee"]))
                    self.assertEqual(int(r["fee_rate_bps"]), 0)
                    self.assertGreater(float(r["tte_hours"]), 0.0)
                    ok_sc, rsn_sc = evaluate_strict_pure_riskless_candidate(
                        r,
                        {"directional": {"riskless_only_mode": True}},
                    )
                    self.assertTrue(ok_sc, msg=f"Stage C rejected enriched single-leg lock: {rsn_sc}")
            finally:
                a124.D1_LIVE_CANDIDATES_FILE = orig_cand
                a124.STATE_FILE = orig_state

        # 3. Verify FullThrottle HarvesterCandidateBridge ranks active-seller/high-turnover UMA clinched markets
        # ahead of dead 0-ask low-volume markets AND emits immediate SINGLE_LEG_LOCK snipe when best_ask <= 0.998!
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            ft_cand_p = tmp_p / "ft_d1_candidates.jsonl"
            bridge = HarvesterCandidateBridge(
                candidates_jsonl_path=ft_cand_p,
                dedupe_state_path=tmp_p / "ft_dedupe.json",
                live_harvester_state_path=tmp_p / "nonexistent_state.json",
                min_velocity_bps_per_hr=7.5,
            )

            end_iso = _iso_future(now_ts, -1800.0)
            uma_adapter = "0x157ce2d672854c848c9b79c49a8cc6cc89176a49"
            events = [
                {
                    "id": "ev_dead_uma",
                    "slug": "nba-dead-game-2026-11-15",
                    "title": "Celtics vs Knicks",
                    "markets": [
                        {
                            "id": "880001",
                            "question": "Will Celtics beat Knicks on 2026-11-15?",
                            "conditionId": "0x" + "880001".zfill(64),
                            "questionID": "0x" + "1880001".zfill(64),
                            "resolvedBy": uma_adapter,
                            "sportsMarketType": "moneyline",
                            "clobTokenIds": json.dumps(["dead_yes_1", "dead_no_1"]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "outcomePrices": json.dumps(["0.99", "0.01"]),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "feesEnabled": False,
                            "volume24hr": 35.0,
                            "endDate": end_iso,
                        }
                    ],
                },
                {
                    "id": "ev_active_maker_uma",
                    "slug": "nba-active-maker-2026-11-15",
                    "title": "Lakers vs Warriors",
                    "markets": [
                        {
                            "id": "880002",
                            "question": "Will Lakers beat Warriors on 2026-11-15?",
                            "conditionId": "0x" + "880002".zfill(64),
                            "questionID": "0x" + "1880002".zfill(64),
                            "resolvedBy": uma_adapter,
                            "sportsMarketType": "moneyline",
                            "clobTokenIds": json.dumps(["act_yes_2", "act_no_2"]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "outcomePrices": json.dumps(["0.99", "0.01"]),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "feesEnabled": False,
                            "volume24hr": 24_000.0,
                            "endDate": end_iso,
                        }
                    ],
                },
                {
                    "id": "ev_snipe_uma",
                    "slug": "nba-snipe-uma-2026-11-15",
                    "title": "Bucks vs Heat",
                    "markets": [
                        {
                            "id": "880003",
                            "question": "Will Bucks beat Heat on 2026-11-15?",
                            "conditionId": "0x" + "880003".zfill(64),
                            "questionID": "0x" + "1880003".zfill(64),
                            "resolvedBy": uma_adapter,
                            "sportsMarketType": "moneyline",
                            "clobTokenIds": json.dumps(["snipe_yes_3", "snipe_no_3"]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "outcomePrices": json.dumps(["0.995", "0.005"]),
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "feesEnabled": False,
                            "volume24hr": 9_500.0,
                            "endDate": end_iso,
                        }
                    ],
                },
            ]
            books = {
                # Dead market: 0 asks, slightly higher maker edge (`0.990`), tiny volume
                "dead_yes_1": InstrumentOrderBook.from_raw(
                    "dead_yes_1",
                    {"bids": [{"price": "0.990", "size": "25"}], "asks": []},
                    market_id="880001",
                    condition_id="0xdead880001",
                    outcome_label="Yes",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
                "dead_no_1": InstrumentOrderBook.from_raw(
                    "dead_no_1",
                    {"bids": [], "asks": [{"price": "0.010", "size": "50"}]},
                    market_id="880001",
                    condition_id="0xdead880001",
                    outcome_label="No",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
                # Active-flow maker market: resting asks at $0.999 + $24k 24h turnover!
                "act_yes_2": InstrumentOrderBook.from_raw(
                    "act_yes_2",
                    {"bids": [{"price": "0.993", "size": "30"}], "asks": [{"price": "0.999", "size": "120"}]},
                    market_id="880002",
                    condition_id="0xact880002",
                    outcome_label="Yes",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
                "act_no_2": InstrumentOrderBook.from_raw(
                    "act_no_2",
                    {"bids": [{"price": "0.001", "size": "20"}], "asks": [{"price": "0.009", "size": "50"}]},
                    market_id="880002",
                    condition_id="0xact880002",
                    outcome_label="No",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
                # Immediate post-clinch snipe market: empty bids + seller ask at $0.996 <= $0.998 (0%-fee <= 2h), triggering standalone `SINGLE_LEG_LOCK` snipe!
                "snipe_yes_3": InstrumentOrderBook.from_raw(
                    "snipe_yes_3",
                    {"bids": [], "asks": [{"price": "0.996", "size": "40"}]},
                    market_id="880003",
                    condition_id="0xsnipe880003",
                    outcome_label="Yes",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
                "snipe_no_3": InstrumentOrderBook.from_raw(
                    "snipe_no_3",
                    {"bids": [{"price": "0.002", "size": "15"}], "asks": [{"price": "0.010", "size": "40"}]},
                    market_id="880003",
                    condition_id="0xsnipe880003",
                    outcome_label="No",
                    tick_size=0.001,
                    book_timestamp_sec=now_ts,
                ),
            }
            rep = bridge.emit_verified_candidates(
                [],
                books,
                events=events,
                enable_passive_maker_bridge=True,
                max_maker_locks_per_cycle=1,
                fallback_reconciled_nav_usd=47.38,
                now_ts=now_ts,
            )
            self.assertEqual(rep["candidates_emitted_this_cycle"], 2)
            emitted_ft = [json.loads(ln) for ln in ft_cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            # First emitted must be the immediate SINGLE_LEG_LOCK snipe (`880003`), second must be the active-flow maker (`880002`, beating dead `880001`!)
            self.assertEqual(emitted_ft[0]["box_type"], "SINGLE_LEG_LOCK")
            self.assertEqual(emitted_ft[0]["leg_a_market_id"], "880003")
            self.assertTrue(bool(emitted_ft[0]["deterministic_clinch_verified"]))
            self.assertGreater(float(emitted_ft[0]["ask_depth_usd"]), 30.0)
            self.assertEqual(emitted_ft[1]["box_type"], "SINGLE_LEG_MAKER_LOCK")
            self.assertEqual(emitted_ft[1]["leg_a_market_id"], "880002")
            self.assertGreaterEqual(float(emitted_ft[1]["volume_24hr"]), 24_000.0)

    def test_02_certified_two_leg_zero_loss_boxes_bridge_and_stage_c_parity(self) -> None:
        now_ts = 1_794_600_000.0

        # 1. Verify fee-estimation fixes (`0%`-fee non-crypto vs `CRYPTO_FEE_RATE` crypto)
        self.assertEqual(a124.Alpha124ShadowDaemon._infer_2l_default_fee_rate("NBA", "SP1_NBA_ZERO_FEE_BOX"), 0.0)
        self.assertEqual(
            a124.Alpha124ShadowDaemon._infer_2l_default_fee_rate("MACRO", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"),
            0.0,
        )
        self.assertGreater(
            a124.Alpha124ShadowDaemon._infer_2l_default_fee_rate("BTC", "D1_SAME_ORACLE_DOMINANCE_BOX"),
            0.05,
        )
        self.assertEqual(_extract_market_fee_spec({"feesEnabled": True, "category": "geopolitics"}), (0.0, 1.0))
        self.assertEqual(_extract_market_fee_spec({"feesEnabled": True, "takerBaseFee": 0}), (0.0, 1.0))
        self.assertEqual(_extract_market_fee_spec({"feesEnabled": False, "takerBaseFee": 1000}), (0.0, 1.0))

        # 2. Verify `extract_zerofee_general_binaries` populates token aliases, turnover & blocks D-001 / disputed
        zf_events = [
            {
                "id": "ev_zf_1",
                "title": "Geopolitics Ceasefire Summit",
                "negRisk": False,
                "markets": [
                    {
                        "id": "770101",
                        "conditionId": "0x" + "770101".zfill(64),
                        "question": "Will treaty be signed before Friday?",
                        "clobTokenIds": json.dumps(["zf_yes_101", "zf_no_101"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "feesEnabled": False,
                        "volume24hr": 14_200.0,
                        "liquidityClob": 6_400.0,
                        "endDate": _iso_future(now_ts, 7200.0),
                    },
                    {
                        "id": "6707503",
                        "conditionId": "0x" + "6707503".zfill(64),
                        "question": "KMIA disputed market",
                        "clobTokenIds": json.dumps(["kmia_y", "kmia_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "umaResolutionStatus": "disputed",
                        "feesEnabled": False,
                        "endDate": _iso_future(now_ts, 7200.0),
                    },
                ],
            }
        ]
        zf_bins = a124.Alpha124ShadowDaemon.extract_zerofee_general_binaries(zf_events, now_ts)
        self.assertEqual(len(zf_bins), 1)
        self.assertEqual(zf_bins[0]["yes_token_id"], "zf_yes_101")
        self.assertEqual(zf_bins[0]["no_token_id"], "zf_no_101")
        self.assertTrue(zf_bins[0]["is_zero_fee"])
        self.assertAlmostEqual(zf_bins[0]["volume_24hr"], 14_200.0, places=2)

        # 3. Verify Alpha124 2-leg zero-loss boxes (`D1`, `ZEROFEE1_C1`, `CAL1`, 2-leg `NR2` incl. safe augmented NO pair)
        #    AND WS reactive `ZEROFEE1_C1_COMPLETE_SET` sweep!
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            orig_cand = a124.D1_LIVE_CANDIDATES_FILE
            orig_state = a124.STATE_FILE
            try:
                a124.D1_LIVE_CANDIDATES_FILE = cand_p
                a124.STATE_FILE = state_p
                daemon = a124.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
                now_live = time.time()

                # Seed fresh WS books for reactive ZEROFEE1 C1 scan & 2-leg box emissions
                for tid_s, bid_s, ask_s in (
                    ("zf_yes_101", "0.47", "0.49"),
                    ("zf_no_101", "0.47", "0.49"),
                    ("cal_y_early", "0.41", "0.43"),
                    ("cal_n_early", "0.55", "0.57"),
                    ("cal_n_late", "0.52", "0.54"),
                    ("cal_y_late", "0.44", "0.46"),
                    ("nr_no_a", "0.46", "0.48"),
                    ("nr_yes_a", "0.50", "0.52"),
                    ("nr_no_b", "0.47", "0.49"),
                    ("nr_yes_b", "0.49", "0.51"),
                    ("d1_up_15m", "0.45", "0.47"),
                    ("d1_dn_15m", "0.51", "0.53"),
                    ("d1_dn_5m", "0.46", "0.48"),
                    ("d1_up_5m", "0.50", "0.52"),
                ):
                    daemon._ws_books[tid_s] = (
                        now_live,
                        {
                            "asset_id": tid_s,
                            "bids": [{"price": bid_s, "size": "40"}],
                            "asks": [{"price": ask_s, "size": "40"}],
                        },
                    )
                daemon.zerofee_general_binaries = [
                    {
                        **zf_bins[0],
                        "end_ts": now_live + 7200.0,
                    }
                ]
                daemon._ws_reactive_bin_metas = list(daemon.zerofee_general_binaries)

                # (a) Reactive WS `ZEROFEE1_C1_COMPLETE_SET` emission
                asyncio.run(daemon._scan_ws_reactive_negrisk_arbs(now_live))

                # (b) `CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX` emission (with omitted fee_rate -> inferred 0.0!)
                ok_cal1 = daemon.emit_live_two_leg_box_candidate(
                    sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                    box_type="CALENDAR_MONO",
                    asset="MACRO",
                    dedupe_key="TEST_CAL1_BOX_1",
                    leg_a={
                        "token_id": "cal_y_early",
                        "opp_token_id": "cal_n_early",
                        "label": "YES_EARLY",
                        "side": "YES",
                        "market_id": "770201",
                        "condition_id": "0x770201",
                        "neg_risk": False,
                        "volume_24hr": 8_200.0,
                        "end_ts": now_live + 14_400.0,
                    },
                    leg_b={
                        "token_id": "cal_n_late",
                        "opp_token_id": "cal_y_late",
                        "label": "NO_LATE",
                        "side": "NO",
                        "market_id": "770202",
                        "condition_id": "0x770202",
                        "neg_risk": False,
                        "volume_24hr": 9_100.0,
                        "end_ts": now_live + 28_800.0,
                    },
                    bk_a=daemon._ws_books["cal_y_early"][1],
                    bk_b=daemon._ws_books["cal_n_late"][1],
                    close_ts=now_live + 14_400.0,
                    now_ts=now_live,
                )
                self.assertTrue(ok_cal1)

                # (c) 2-leg `XV_SUBSET_NO_2LEG_BOX` (`NEGRISK_2LEG`, mutually-exclusive NO+NO pair even on augmented NegRisk)
                ok_nr2 = daemon.emit_live_two_leg_box_candidate(
                    sleeve_source="XV_SUBSET_NO_2LEG_BOX",
                    box_type="NEGRISK_2LEG",
                    asset="SPORTS",
                    dedupe_key="TEST_NR2_2LEG_NO_1",
                    leg_a={
                        "token_id": "nr_no_a",
                        "opp_token_id": "nr_yes_a",
                        "label": "NO_TEAM_A",
                        "side": "NO",
                        "market_id": "770301",
                        "condition_id": "0x770301",
                        "fee_rate": 0.0,
                        "neg_risk": True,
                        "neg_risk_augmented": True,
                        "end_ts": now_live + 10_800.0,
                    },
                    leg_b={
                        "token_id": "nr_no_b",
                        "opp_token_id": "nr_yes_b",
                        "label": "NO_TEAM_B",
                        "side": "NO",
                        "market_id": "770302",
                        "condition_id": "0x770302",
                        "fee_rate": 0.0,
                        "neg_risk": True,
                        "neg_risk_augmented": True,
                        "end_ts": now_live + 10_800.0,
                    },
                    bk_a=daemon._ws_books["nr_no_a"][1],
                    bk_b=daemon._ws_books["nr_no_b"][1],
                    close_ts=now_live + 10_800.0,
                    now_ts=now_live,
                )
                self.assertTrue(ok_nr2)

                # (d) `D1_SAME_ORACLE_DOMINANCE_BOX` emission
                m15 = a124.TwapCandleMarketSpec(
                    asset="BTC",
                    horizon="15m",
                    market_id="770401",
                    condition_id="0x770401",
                    title="BTC 15m Up or Down",
                    start_iso="",
                    end_iso="",
                    start_ts=now_live - 600.0,
                    end_ts=now_live + 240.0,
                    up_token="d1_up_15m",
                    down_token="d1_dn_15m",
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=False,
                    twap_lookback_sec=60,
                    resolution_source="https://data.chain.link/streams/btc-usd",
                )
                m5 = a124.TwapCandleMarketSpec(
                    asset="BTC",
                    horizon="5m",
                    market_id="770402",
                    condition_id="0x770402",
                    title="BTC 5m Up or Down",
                    start_iso="",
                    end_iso="",
                    start_ts=now_live - 60.0,
                    end_ts=now_live + 240.0,
                    up_token="d1_up_5m",
                    down_token="d1_dn_5m",
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=False,
                    twap_lookback_sec=60,
                    resolution_source="https://data.chain.link/streams/btc-usd",
                )
                dom_info = a124.determine_dominance_legs(m15, 90_000.0, m5, 90_150.0, min_corridor_bps=3.0)
                self.assertIsNotNone(dom_info)
                w_d1 = daemon._walk_d1_live_clip_with_fallback(
                    daemon._ws_books[dom_info["leg_a"]["token_id"]][1],
                    daemon._ws_books[dom_info["leg_b"]["token_id"]][1],
                    dom_info["leg_a"],
                    dom_info["leg_b"],
                    primary_budget_usd=18.0,
                    max_box_cost_net=0.990,
                    is_4h_mixed=False,
                )
                self.assertTrue(w_d1.get("filled"))
                ok_d1 = daemon.emit_live_d1_box_candidate(
                    m15,
                    m5,
                    dom_info,
                    w_d1,
                    now_live,
                    is_quiet_book=True,
                    sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
                )
                self.assertTrue(ok_d1)

                emitted_2l = [json.loads(ln) for ln in cand_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
                emitted_sleeves = {r["sleeve_source"] for r in emitted_2l}
                self.assertEqual(
                    emitted_sleeves,
                    {
                        "ZEROFEE1_C1_COMPLETE_SET",
                        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                        "XV_SUBSET_NO_2LEG_BOX",
                        "D1_SAME_ORACLE_DOMINANCE_BOX",
                    },
                )
                for r in emitted_2l:
                    self.assertTrue(bool(r.get("rule_verified")), msg=f"Missing rule_verified on {r['sleeve_source']}")
                    self.assertGreater(float(r.get("min_state_net_payoff_usd") or 0.0), 0.0)
                    self.assertIsInstance(r.get("ws_books"), dict)
                    self.assertTrue(bool(r.get("is_zero_fee")))
                    ok_sc, rsn_sc = evaluate_strict_pure_riskless_candidate(
                        r,
                        {"directional": {"riskless_only_mode": True}},
                    )
                    self.assertTrue(ok_sc, msg=f"Stage C rejected {r['sleeve_source']}: {rsn_sc}")
            finally:
                a124.D1_LIVE_CANDIDATES_FILE = orig_cand
                a124.STATE_FILE = orig_state

        # 4. Verify FullThrottle HarvesterCandidateBridge emits `ZEROFEE1_C1_COMPLETE_SET` and quarantines `>=3`-leg `< $500` NAV (`D-007`)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_p = Path(tmpdir)
            ft_cand_p = tmp_p / "ft_2leg_candidates.jsonl"
            bridge = HarvesterCandidateBridge(
                candidates_jsonl_path=ft_cand_p,
                dedupe_state_path=tmp_p / "ft_2leg_dedupe.json",
                live_harvester_state_path=tmp_p / "nonexistent.json",
            )
            verifier = UniversalArbVerifier(
                config=VerificationConfig(max_budget_usd=50.0, reconciled_nav_usd=47.38, now_ts=now_ts)
            )
            books_ft = {
                "ft_c1_y": InstrumentOrderBook.from_raw(
                    "ft_c1_y",
                    {"bids": [{"price": "0.46", "size": "30"}], "asks": [{"price": "0.48", "size": "30"}]},
                    market_id="660101",
                    condition_id="0x660101",
                    outcome_label="Yes",
                    fee_rate_bps=0.0,
                    book_timestamp_sec=now_ts,
                ),
                "ft_c1_n": InstrumentOrderBook.from_raw(
                    "ft_c1_n",
                    {"bids": [{"price": "0.46", "size": "30"}], "asks": [{"price": "0.49", "size": "30"}]},
                    market_id="660101",
                    condition_id="0x660101",
                    outcome_label="No",
                    fee_rate_bps=0.0,
                    book_timestamp_sec=now_ts,
                ),
                "ft_3l_1": InstrumentOrderBook.from_raw(
                    "ft_3l_1",
                    {"bids": [{"price": "0.30", "size": "30"}], "asks": [{"price": "0.31", "size": "30"}]},
                    market_id="660201",
                    condition_id="0x660201",
                    outcome_label="Yes",
                    fee_rate_bps=0.0,
                    book_timestamp_sec=now_ts,
                ),
                "ft_3l_2": InstrumentOrderBook.from_raw(
                    "ft_3l_2",
                    {"bids": [{"price": "0.30", "size": "30"}], "asks": [{"price": "0.31", "size": "30"}]},
                    market_id="660202",
                    condition_id="0x660202",
                    outcome_label="Yes",
                    fee_rate_bps=0.0,
                    book_timestamp_sec=now_ts,
                ),
                "ft_3l_3": InstrumentOrderBook.from_raw(
                    "ft_3l_3",
                    {"bids": [{"price": "0.30", "size": "30"}], "asks": [{"price": "0.31", "size": "30"}]},
                    market_id="660203",
                    condition_id="0x660203",
                    outcome_label="Yes",
                    fee_rate_bps=0.0,
                    book_timestamp_sec=now_ts,
                ),
            }
            struct_c1 = CandidateStructure(
                candidate_id="FT_TEST_C1_660101",
                family="A",
                legs=(
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="ft_c1_y", market_id="660101", label="YES"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="ft_c1_n", market_id="660101", label="NO"),
                    ActionLeg(action_type=ActionType.CTF_MERGE, related_instrument_ids=("ft_c1_y", "ft_c1_n"), market_id="660101"),
                ),
                states=StateSpaceBuilder.binary_complete_set_states("ft_c1_y", "ft_c1_n", include_void_50_50=True),
                rule_verified=True,
                expected_lockup_hours=0.05,
                worst_case_lockup_hours=0.10,
            )
            rec_c1 = coerce_to_pipeline_record(
                {
                    "candidate_id": "FT_TEST_C1_660101",
                    "family": "A",
                    "sub_type": "BINARY_BUY_AND_MERGE",
                    "title_summary": "0%-Fee Binary Buy & Merge",
                    "market_ids": ("660101",),
                    "event_ids": ("ev_660101",),
                    "instrument_ids": ("ft_c1_y", "ft_c1_n"),
                    "structure": struct_c1,
                },
                verifier=verifier,
                books=books_ft,
            )
            states_3l = StateSpaceBuilder.multi_outcome_partition_states(
                [
                    {"market_id": "660201", "yes_token_id": "ft_3l_1", "no_token_id": "ft_3l_1_n", "label": "O1"},
                    {"market_id": "660202", "yes_token_id": "ft_3l_2", "no_token_id": "ft_3l_2_n", "label": "O2"},
                    {"market_id": "660203", "yes_token_id": "ft_3l_3", "no_token_id": "ft_3l_3_n", "label": "O3"},
                ],
                is_mutually_exclusive=True,
                is_exhaustive=True,
                is_negrisk=False,
                is_augmented_negrisk=False,
                has_unnamed_placeholder=False,
                has_other_outcome=False,
            )
            struct_3leg = CandidateStructure(
                candidate_id="FT_TEST_3LEG_660200",
                family="B",
                legs=(
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="ft_3l_1", market_id="660201"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="ft_3l_2", market_id="660202"),
                    ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id="ft_3l_3", market_id="660203"),
                ),
                states=states_3l,
                rule_verified=True,
                is_exhaustive_partition=True,
                is_mutually_exclusive=True,
                expected_lockup_hours=1.0,
                worst_case_lockup_hours=2.0,
            )
            rec_3leg = coerce_to_pipeline_record(
                {
                    "candidate_id": "FT_TEST_3LEG_660200",
                    "family": "B",
                    "sub_type": "MULTI_OUTCOME_BUY_ALL_YES",
                    "title_summary": "3-Leg Sequential Slate",
                    "market_ids": ("660201", "660202", "660203"),
                    "event_ids": ("ev_660200",),
                    "instrument_ids": ("ft_3l_1", "ft_3l_2", "ft_3l_3"),
                    "structure": struct_3leg,
                },
                verifier=verifier,
                books=books_ft,
            )
            rep_ft = bridge.emit_verified_candidates(
                [rec_c1, rec_3leg],
                books_ft,
                market_meta_by_id={
                    "660101": {
                        "conditionId": "0x660101",
                        "feesEnabled": False,
                        "volume24hr": 11_000.0,
                        "endDate": _iso_future(now_ts, 3600.0),
                    }
                },
                enable_passive_maker_bridge=False,
                fallback_reconciled_nav_usd=47.38,
                now_ts=now_ts,
            )
            self.assertEqual(rep_ft["candidates_emitted_this_cycle"], 1)
            self.assertGreaterEqual(rep_ft["skipped_by_reason"].get("D007_MULTILEG_3PLUS_QUARANTINED", 0), 1)
            row_ft = json.loads(ft_cand_p.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row_ft["box_type"], "COMPLETE_SET")
            self.assertIn(row_ft["sleeve_source"], {"C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET"})
            self.assertEqual(row_ft["sub_sleeve"], "ZEROFEE1_C1_COMPLETE_SET")
            self.assertTrue(bool(row_ft["is_zero_fee"]))

    def test_03_v8_lp_2a_cover_floor_upgrade_composite_ranking_and_fast_cycle_lkg(self) -> None:
        now_ts = 1_794_600_000.0
        fee0 = FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0)

        # 1. Borderline market where initial offset yields 0.00, but +1 tick inside `mid + v` lifts 1-leg floor >= +$0.0012/sh!
        yb_lift = V8NormalizedBook(
            token_id="lp_lift_yes",
            bids=((0.49, 100.0),),
            asks=((0.51, 100.0),),
            tick_size=0.01,
            min_order_size=5.0,
        )
        nb_lift = V8NormalizedBook(
            token_id="lp_lift_no",
            bids=((0.49, 100.0),),
            asks=((0.51, 100.0),),
            tick_size=0.01,
            min_order_size=5.0,
        )
        ev_lift = evaluate_lp_reward_and_rebate_market(
            market_id="lp_mkt_lift",
            condition_id="0xlplift",
            yes_book=yb_lift,
            no_book=nb_lift,
            fee_spec=fee0,
            daily_pool_usd=180.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=4.0,
            holding_rewards_enabled=True,
            volume_24hr=45_000.0,
        )
        self.assertIsNotNone(ev_lift)
        self.assertEqual(ev_lift.mode, "LP_2A_COVER_FLOOR_COMPLETE_SET")
        self.assertEqual(ev_lift.opportunity_class, "CLASS_B")
        self.assertTrue(ev_lift.live_riskless_eligible)
        self.assertGreaterEqual(ev_lift.worst_case_single_fill_pnl_per_share, 0.0012)
        self.assertGreater(ev_lift.recommended_ask_no_px, 0.50)
        self.assertGreater(ev_lift.composite_rank_score, 0.0)

        # Higher turnover + holding yield strictly increases `compute_lp2a_composite_rank_score`
        s_low = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=0.05,
            daily_pool_usd=100.0,
            holding_reward_usd_per_day=0.0,
            volume_24hr=100.0,
            worst_case_single_fill_pnl_per_share=0.005,
        )
        s_high = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=0.05,
            daily_pool_usd=100.0,
            holding_reward_usd_per_day=0.0011,
            volume_24hr=50_000.0,
            worst_case_single_fill_pnl_per_share=0.005,
        )
        self.assertGreater(s_high, s_low)

        # Wide unhedged mid-book market is strictly `CLASS_C` (`live_riskless_eligible == False`)
        yb_wide = V8NormalizedBook(token_id="lp_w_y", bids=((0.42, 50.0),), asks=((0.58, 50.0),))
        nb_wide = V8NormalizedBook(token_id="lp_w_n", bids=((0.42, 50.0),), asks=((0.58, 50.0),))
        ev_wide = evaluate_lp_reward_and_rebate_market(
            market_id="lp_mkt_wide",
            condition_id="0xlpwide",
            yes_book=yb_wide,
            no_book=nb_wide,
            fee_spec=fee0,
            daily_pool_usd=200.0,
            rewards_min_size=10.0,
            rewards_max_spread_cents=4.0,
        )
        self.assertIsNotNone(ev_wide)
        self.assertEqual(ev_wide.opportunity_class, "CLASS_C")
        self.assertFalse(ev_wide.live_riskless_eligible)

        # 2. Exporter schema completeness + Hidden Blocker #6 `FAST_CYCLE` LKG preservation
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "v8_lp_cover_floor_candidates.json"
            pm = PeerModuleBridge()
            events_lp = [
                {
                    "id": "ev_lp_disc",
                    "title": "LP Cover Floor Event",
                    "slug": "lp-cover-floor-event",
                    "markets": [
                        {
                            "id": "550101",
                            "conditionId": "0x550101",
                            "question": "Will Fed hold rates steady?",
                            "slug": "fed-hold-steady",
                            "clobTokenIds": json.dumps(["lp_tok_y_550101", "lp_tok_n_550101"]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "feesEnabled": False,
                            "holdingRewardsEnabled": True,
                            "rewardsDailyRate": 220.0,
                            "rewardsMinSize": 10.0,
                            "rewardsMaxSpread": 4.0,
                            "volume24hr": 32_000.0,
                            "endDate": _iso_future(now_ts, 3 * 86400.0),
                        }
                    ],
                }
            ]
            typed_books_disc = {
                "lp_tok_y_550101": InstrumentOrderBook.from_raw(
                    "lp_tok_y_550101",
                    {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
                    market_id="550101",
                    condition_id="0x550101",
                    outcome_label="Yes",
                    fee_rate_bps=0.0,
                    tick_size=0.01,
                    book_timestamp_sec=now_ts,
                ),
                "lp_tok_n_550101": InstrumentOrderBook.from_raw(
                    "lp_tok_n_550101",
                    {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
                    market_id="550101",
                    condition_id="0x550101",
                    outcome_label="No",
                    fee_rate_bps=0.0,
                    tick_size=0.01,
                    book_timestamp_sec=now_ts,
                ),
            }
            rep_disc = pm.evaluate_and_export_v8_lp_cover_floor_candidates(
                events_lp,
                typed_books_disc,
                out_path=out_json,
                preserve_lkg_on_partial_cycle=False,
                now_ts=now_ts,
            )
            self.assertEqual(rep_disc["candidate_count"], 1)
            self.assertEqual(rep_disc["candidates_count"], 1)
            self.assertLess(rep_disc["written_bytes"], 32_768)

            # Simulate partial `FAST_CYCLE` (`typed_books={}` does not include `lp_tok_y_550101`)
            rep_fast = pm.evaluate_and_export_v8_lp_cover_floor_candidates(
                events_lp,
                {},
                out_path=out_json,
                preserve_lkg_on_partial_cycle=True,
                now_ts=now_ts + 25.0,
            )
            self.assertEqual(rep_fast["candidate_count"], 1, msg="FAST_CYCLE wiped DISCOVERY_CYCLE LP_2A candidates!")
            doc_lp = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(doc_lp["candidate_count"], doc_lp["candidates_count"])
            c0 = doc_lp["candidates"][0]
            for req_key in (
                "yes_token_id",
                "no_token_id",
                "tick_size",
                "yes_tick_size",
                "no_tick_size",
                "fee_rate_bps",
                "is_zero_fee",
                "volume_24hr",
                "composite_rank_score",
                "yes_book",
                "no_book",
            ):
                self.assertIn(req_key, c0)
            self.assertTrue(bool(c0["lkg_retained"]))

    def test_04_recorder_and_alpha124_cpu_diet_and_thread_safe_malloc_trim(self) -> None:
        # 1. `L2OrderBook.tob_version` ignores deep interior spoofing (>3c from BBO) & tracks near-top changes
        ob = ptr.L2OrderBook("tok_cpu_1")
        ob.apply_snapshot(
            bids=[{"price": "0.50", "size": "100"}, {"price": "0.10", "size": "500"}],
            asks=[{"price": "0.52", "size": "100"}, {"price": "0.90", "size": "500"}],
        )
        v0 = ob.tob_version
        self.assertGreater(v0, 0)
        # Deep interior change at $0.10 (>3c away from $0.50 best bid) must NOT bump `tob_version`
        ob.apply_price_changes([{"price": "0.10", "size": "650", "side": "BUY"}])
        self.assertEqual(ob.tob_version, v0)
        # Top-of-book size/price change at $0.50 MUST bump `tob_version`
        ob.apply_price_changes([{"price": "0.50", "size": "140", "side": "BUY"}])
        self.assertGreater(ob.tob_version, v0)

        # 2. `PolymarketDualFeed1HRecorder._maybe_write_fast_tick` CPU diet in `riskless_bus_only=True`
        with tempfile.TemporaryDirectory() as tmpdir:
            now_box = [1_795_900_000.0]
            with patch("time.time", side_effect=lambda: now_box[0]):
                fast_tick_p = Path(tmpdir) / "btc_1h_fast_tick.json"
                rec = ptr.PolymarketDualFeed1HRecorder("BTC", riskless_bus_only=True)
                rec.fast_tick_file = fast_tick_p
                rec._fast_tick_enabled = True
                rec.clob_ws_connected = True
                rec.spot_price = 90_000.0
                rec.futures_price = 90_010.0
                rec.current_market = {
                    "market_id": "901001",
                    "condition_id": "0x901001",
                    "slug": "btc-1h-test",
                    "tokens": {"UP": "tok_up_1h", "DOWN": "tok_dn_1h"},
                    "up_id": "tok_up_1h",
                    "down_id": "tok_dn_1h",
                    "expiry_ts": now_box[0] + 1800.0,
                    "candle_close_ts": int(now_box[0] + 1800.0),
                }
                up_b = ptr.L2OrderBook("tok_up_1h")
                dn_b = ptr.L2OrderBook("tok_dn_1h")
                up_b.apply_snapshot([{"price": "0.54", "size": "50"}], [{"price": "0.56", "size": "50"}])
                dn_b.apply_snapshot([{"price": "0.44", "size": "50"}], [{"price": "0.46", "size": "50"}])
                rec.books = {"UP": up_b, "DOWN": dn_b}

                self.assertTrue(rec._maybe_write_fast_tick(force=True))
                self.assertTrue(fast_tick_p.exists())
                t_first = rec._last_fast_tick_write

                # Sub-1.5bps spot micro-tick (`+1.0` USD = `0.11 bps`) with unchanged `tob_version` skips rewrite even past throttle!
                now_box[0] += 0.25
                rec.spot_price = 90_001.0
                self.assertFalse(rec._maybe_write_fast_tick(force=False))

                # Changing top-of-book (`tob_version` bump) writes immediately past throttle!
                now_box[0] += 0.25
                up_b.apply_price_changes([{"price": "0.55", "size": "40", "side": "BUY"}])
                self.assertTrue(rec._maybe_write_fast_tick(force=False))
                self.assertGreater(rec._last_fast_tick_write, t_first)

        # 3. Batched JSONL telemetry writes coalesce cleanly
        with tempfile.TemporaryDirectory() as tmpdir:
            log_p = Path(tmpdir) / "batched_telem.jsonl"
            ptr._batched_append_jsonl(log_p, '{"seq":1}\n', max_age_sec=60.0)
            ptr._batched_append_jsonl(log_p, '{"seq":2}\n', max_age_sec=60.0)
            self.assertFalse(log_p.exists())
            self.assertEqual(ptr.flush_jsonl_batches(log_p), 2)
            lines = log_p.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)

        # 4. `Alpha124ShadowDaemon._unchanged_tob_skip` skips unchanged BBO & wakes on BBO delta
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_st = a124.STATE_FILE
            try:
                a124.STATE_FILE = Path(tmpdir) / "a124_tob_state.json"
                daemon = a124.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
                bk_same = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.48", "size": "50"}]}
                bk_new = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.47", "size": "50"}]}
                self.assertFalse(daemon._unchanged_tob_skip("M_SCAN:tok_x", bk_same, None, 1000.0, ttl_sec=12.0))
                self.assertTrue(daemon._unchanged_tob_skip("M_SCAN:tok_x", bk_same, None, 1002.0, ttl_sec=12.0))
                self.assertFalse(daemon._unchanged_tob_skip("M_SCAN:tok_x", bk_new, None, 1003.0, ttl_sec=12.0))

                # 5. Thread-safe `malloc_trim(0)` guard (`Hidden Blocker #8` SIGABRT prevention while worker threads are active)
                stop_evt = threading.Event()
                worker = threading.Thread(target=lambda: stop_evt.wait(5.0), daemon=True)
                worker.start()
                try:
                    self.assertGreater(threading.active_count(), 1)
                    self.assertFalse(ptr._release_unused_heap_memory(force=True))
                    self.assertFalse(daemon._release_unused_heap_memory())
                    _reclaim_process_memory()  # Must not crash or invoke unsafe concurrent malloc_trim
                finally:
                    stop_evt.set()
                    worker.join(timeout=2.0)
            finally:
                a124.STATE_FILE = orig_st

    def test_05_d001_kmia_non_interference_and_zero_trust_permission_gate(self) -> None:
        import os
        import shutil

        # 1. D-001 frozen KMIA markets (`6707502`, `6707503`) and `disputed` status are strictly blocked
        fee0 = FeeScheduleSpec(fees_enabled=False, rate=0.0, exponent=1.0)
        yb = V8NormalizedBook(token_id="y_kmia", bids=((0.49, 100.0),), asks=((0.51, 100.0),))
        nb = V8NormalizedBook(token_id="n_kmia", bids=((0.49, 100.0),), asks=((0.51, 100.0),))
        for bad_mid, bad_ust in (("6707503", "proposed"), ("6707502", "none"), ("888999", "disputed")):
            self.assertIsNone(
                evaluate_lp_reward_and_rebate_market(
                    market_id=bad_mid,
                    condition_id=f"0x{bad_mid}",
                    yes_book=yb,
                    no_book=nb,
                    fee_spec=fee0,
                    daily_pool_usd=300.0,
                    rewards_min_size=10.0,
                    rewards_max_spread_cents=4.0,
                    uma_status=bad_ust,
                )
            )

        # 2. Verify Zero-Trust `PermissionGate.inspect_candidate_diff == (True, [])` on our 5 owned files
        owned_files = [
            "src/polymarket_research/full_throttle_pipeline.py",
            "src/polymarket_research/v8_profit_maximization_engines.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_terminal_recorder.py",
            "tests/test_v9_bridge_and_engine_synergy.py",
        ]
        repo_root = Path(__file__).resolve().parents[1]
        git_exe = shutil.which("git")
        if not git_exe:
            for cand_git in (
                r"C:\Program Files\Git\cmd\git.exe",
                r"C:\Program Files\Git\bin\git.exe",
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\cmd\git.exe"),
            ):
                if os.path.isfile(cand_git):
                    git_exe = cand_git
                    break
        if git_exe:
            proc = subprocess.run(
                [git_exe, "diff", "--", *owned_files],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            diff_text = proc.stdout
        else:
            chunks = []
            for rel_p in owned_files:
                body = (repo_root / rel_p).read_text(encoding="utf-8")
                chunks.append(f"diff --git a/{rel_p} b/{rel_p}\n--- a/{rel_p}\n+++ b/{rel_p}\n")
                chunks.extend(f"+{ln}\n" for ln in body.splitlines())
            diff_text = "".join(chunks)
        # Also include untracked new test file content in `diff_text` so it is scanned too!
        new_test_rel = "tests/test_v9_bridge_and_engine_synergy.py"
        if f"+++ b/{new_test_rel}" not in diff_text:
            body_t = (repo_root / new_test_rel).read_text(encoding="utf-8")
            diff_text += (
                f"\ndiff --git a/{new_test_rel} b/{new_test_rel}\n--- /dev/null\n+++ b/{new_test_rel}\n"
                + "".join(f"+{ln}\n" for ln in body_t.splitlines())
            )
        gate = PermissionGate()
        ok_diff, violations = gate.inspect_candidate_diff(owned_files, diff_text)
        self.assertTrue(ok_diff, msg=f"PermissionGate violations on owned files: {violations}")
        self.assertEqual(violations, [])


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
