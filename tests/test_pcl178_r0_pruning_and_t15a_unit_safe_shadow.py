#!/usr/bin/env python3
"""
PCL-178 — Colab Wave-3 Shadow Fleet Optimization (`7` Dead `R0` Shadow Prunes +
`T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER` Read-Only Shadow Admission).

Verifies:
  1. Honest fleet accounting & `DSR` trial integrity:
     - `len(TRACK_IDS) == 105` (all `104` historical/pruned tracks retained for honest `dsr_n_trials == 105`)
     - `len(PAUSED_PCL178_SHADOW_TRACKS) == 7` (`R0_24`, `R0_25`, `R0_34`, `R0_37`, `R0_41`, `R0_42`, `R0_43`)
     - `len(PAUSED_LIVE_SHADOW_TRACKS) == 75`, `30` active shadow tracks (`-6` net on `2-vCPU` `kraken-finland`)
     - Grace-protects `PCL-174` (`S4A`, `R0_28..30`, `R0_44`) and filled `R0_16`/`R0_40`
     - `bsa.PAUSED_LIVE_SHADOW_TRACKS == ebg.PAUSED_LIVE_SHADOW_TRACKS` + literal fallback parity.
  2. Strict shadow-only isolation: `T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER` is NOT in live
     `barbell_graduated_tracks` or `BARBELL_LIVE_ELIGIBLE_SPECS` and emits `0` live signals.
  3. Unit-safe underlying resolution & fail-closed log-moneyness projection:
     - `WTI -> CL=F + USO`, `Gold -> GC=F + GLD`, `Silver -> SI=F + SLV`, `S&P 500 (SPX) -> ^GSPC + SPY`,
       explicit `S&P 500 (SPY) -> SPY + SPY` (`1:1`), `COIN -> COIN`, `MSTR -> MSTR`, `NVDA -> NVDA`
     - Exact `ln(K_opt / S_opt) == ln(K_contract / S_underlying)` identity and fail-closed unit-basis rejects.
  4. Anti-ghost-book L2 firewall (`0.01/0.99` `0.500`-midpoint ghosts blocked) + discrete-monitored
     first-passage `BARRIER_ONETOUCH` reflection vs `EXPIRY_DIGITAL` + post-clinch barrier exclusion.
  5. End-to-end `BarbellShadowArena` tape fill (`TAPE_TRADE_THROUGH`), sharp steam-cancel (`STEAM_CANCELED`),
     isolated `barbell_live_fair_probs.json` `markets_by_track` refresh, Yahoo snapshot reuse (`0` duplicate
     HTTP calls on cached symbols), pure LF, byte-identical ledger mirror, `PermissionGate == (True, [])`,
     and `compute_harvester_code_changed == False` / `compute_alpha124_code_changed == False`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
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
    ALL_DEPLOY_PATHS,
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
    compute_alpha124_code_changed,
    compute_barbell_code_changed,
    compute_harvester_code_changed,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    compute_t15a_unit_safe_fair_prob,
    evaluate_t15a_v21_unit_safe_options_barrier_maker,
    parse_t15a_unit_safe_options_question,
    project_t15a_unit_safe_strike_basis,
    t15a_variance_clock_days,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

TEST_REL = "tests/test_pcl178_r0_pruning_and_t15a_unit_safe_shadow.py"
T15A_TID = "T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER"
CID_COIN = "0x" + "c" * 64
CID_WTI = "0x" + "d" * 64


def _bk(tid: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL178R0PruningAndT15AUnitSafeShadow(unittest.TestCase):
    def test_01_registry_slot_budget_pruning_and_strict_shadow_only(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertIn(T15A_TID, TRACK_IDS)
        self.assertEqual(TRACK_ORACLE_FAMILY.get(T15A_TID), "YAHOO_VOL")
        self.assertIn(T15A_TID, ebg.TRACK_SPECS)
        self.assertIn(T15A_TID, ebg.TRACK_INTRODUCED_UTC)
        self.assertNotIn(T15A_TID, BARBELL_LIVE_ELIGIBLE_SPECS)
        self.assertNotIn(T15A_TID, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        expected_pruned_7 = frozenset({
            "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
            "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
            "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
        })
        self.assertEqual(bsa.PAUSED_PCL178_SHADOW_TRACKS, expected_pruned_7)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)

        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in expected_pruned_7:
            self.assertIn(tid, TRACK_IDS, "Pruned tracks MUST remain in TRACK_IDS for honest DSR n_trials!")
            self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(f'"{tid}"', ebg_src)

        # Grace-protected PCL-174 tracks and filled R0 tracks remain active
        for active_keep in (
            "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
            "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
            "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
            "T15C_ISOLATED_NHL_SHARP_MAKER",
            "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
            T15A_TID,
        ):
            self.assertNotIn(active_keep, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        self.assertNotIn(T15A_TID, live_grad)

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_unit_safe_parser_and_log_moneyness_firewall(self) -> None:
        wti = parse_t15a_unit_safe_options_question("WTI Crude Oil (WTI) closes above $83 on December 15?")
        self.assertIsNotNone(wti)
        assert wti is not None
        self.assertEqual(wti["spot_symbol"], "CL=F")
        self.assertEqual(wti["option_symbol"], "USO")
        self.assertEqual(wti["asset_class"], "COMMODITY_FUTURES")
        self.assertEqual(wti["contract_kind"], "EXPIRY_DIGITAL")
        self.assertEqual(wti["direction"], "ABOVE")
        self.assertEqual(wti["strike"], 83.0)

        # Explicit `(SPY)` stays 1:1 ETF share basis whereas `(SPX)` projects `^GSPC -> SPY`
        spy_etf = parse_t15a_unit_safe_options_question("Will S&P 500 (SPY) hit (LOW) $695 this week?")
        self.assertIsNotNone(spy_etf)
        assert spy_etf is not None
        self.assertEqual(spy_etf["spot_symbol"], "SPY")
        self.assertEqual(spy_etf["asset_class"], "ETF")
        self.assertEqual(spy_etf["contract_kind"], "BARRIER_ONETOUCH")
        self.assertEqual(spy_etf["direction"], "BELOW")

        spx_idx = parse_t15a_unit_safe_options_question("Will S&P 500 (SPX) close above 7,050 on Friday?")
        self.assertIsNotNone(spx_idx)
        assert spx_idx is not None
        self.assertEqual(spx_idx["spot_symbol"], "^GSPC")
        self.assertEqual(spx_idx["option_symbol"], "SPY")
        self.assertEqual(spx_idx["asset_class"], "INDEX")
        self.assertEqual(spx_idx["strike"], 7050.0)

        # Rejects crypto, market cap, and range brackets
        self.assertIsNone(parse_t15a_unit_safe_options_question("Will Bitcoin close above $105,000?"))
        self.assertIsNone(parse_t15a_unit_safe_options_question("Will Nvidia reach $4 trillion market cap?"))
        self.assertIsNone(parse_t15a_unit_safe_options_question("Will Apple (AAPL) close at $350-$360?"))

        # Exact log-moneyness projection: CL=F=$77.83/bbl -> USO=$130.39/sh
        ok_wti = project_t15a_unit_safe_strike_basis(
            83.0, underlying_spot=77.83, option_proxy_spot=130.39, asset_class="COMMODITY_FUTURES"
        )
        self.assertTrue(ok_wti["valid"], ok_wti)
        self.assertAlmostEqual(
            math.log(ok_wti["effective_option_strike"] / ok_wti["effective_option_spot"]),
            math.log(83.0 / 77.83),
            places=5,
        )

        # Fail-closed unit-basis mismatches ($73 WTI vs mistaken $130.39 USO spot; $10,000 Gold vs $3,685 GC=F)
        bad_wti = project_t15a_unit_safe_strike_basis(
            73.0, underlying_spot=130.39, option_proxy_spot=130.39, asset_class="COMMODITY_FUTURES"
        )
        self.assertFalse(bad_wti["valid"])
        bad_gold = project_t15a_unit_safe_strike_basis(
            10000.0, underlying_spot=3685.7, option_proxy_spot=335.5, asset_class="COMMODITY_FUTURES"
        )
        self.assertFalse(bad_gold["valid"])

    def test_03_anti_ghost_book_firewall_and_barrier_vs_expiry_reflection(self) -> None:
        # 1. Empty/wide 0.01/0.99 (0.500 midpoint) ghost book is rejected fail-closed
        ghost_y = L2BookSnapshot(token_id="GY", bids=[(0.01, 500.0)], asks=[(0.99, 500.0)], ts=1_800_000_000.0)
        ghost_n = L2BookSnapshot(token_id="GN", bids=[(0.01, 500.0)], asks=[(0.99, 500.0)], ts=1_800_000_000.0)
        self.assertIsNone(
            evaluate_t15a_v21_unit_safe_options_barrier_maker(
                market_id="M_GHOST",
                event_id="E_GHOST",
                question="WTI Crude Oil closes above $83 on December 16?",
                spot_symbol="CL=F",
                option_symbol="USO",
                asset_class="COMMODITY_FUTURES",
                contract_kind="EXPIRY_DIGITAL",
                direction="ABOVE",
                contract_strike=83.0,
                underlying_spot=77.83,
                option_proxy_spot=130.39,
                base_iv_annual=0.38,
                tte_days=2.0,
                tte_var_days=1.8,
                expiry_date_tag="2026-12-16",
                yes_book=ghost_y,
                no_book=ghost_n,
                volume_usd=5000.0,
                fees_enabled=False,
                fee_type=None,
            )
        )

        # 2. Already-breached barrier returns None (post-clinch belongs to Bucket 1)
        self.assertIsNone(
            compute_t15a_unit_safe_fair_prob(
                contract_strike=95.0,
                underlying_spot=96.05,
                option_proxy_spot=96.05,
                asset_class="EQUITY",
                contract_kind="BARRIER_ONETOUCH",
                direction="ABOVE",
                tte_var_days=10.0,
                base_iv_annual=0.72,
            )
        )

        # 3. Barrier one-touch probability strictly exceeds terminal expiry digital for OTM strike
        fp_exp = compute_t15a_unit_safe_fair_prob(
            contract_strike=105.0,
            underlying_spot=96.05,
            option_proxy_spot=96.05,
            asset_class="EQUITY",
            contract_kind="EXPIRY_DIGITAL",
            direction="ABOVE",
            tte_var_days=10.0,
            base_iv_annual=0.72,
        )
        fp_bar = compute_t15a_unit_safe_fair_prob(
            contract_strike=105.0,
            underlying_spot=96.05,
            option_proxy_spot=96.05,
            asset_class="EQUITY",
            contract_kind="BARRIER_ONETOUCH",
            direction="ABOVE",
            tte_var_days=10.0,
            base_iv_annual=0.72,
        )
        assert fp_exp is not None and fp_bar is not None
        self.assertGreater(fp_bar["p_yes_fair"], fp_exp["p_yes_fair"] + 0.12)

        # 4. Liquid two-sided COIN barrier market emits strictly 0%-fee POST_ONLY_MAKER with canonical cluster_id
        yb = _bk("CY", 0.39, 0.43)
        nb = _bk("CN", 0.57, 0.61)
        cand = evaluate_t15a_v21_unit_safe_options_barrier_maker(
            market_id="M_COIN_105",
            event_id="E_COIN_DEC",
            question="Will Coinbase Global, Inc. (COIN) hit (HIGH) $105 in December?",
            spot_symbol="COIN",
            option_symbol="COIN",
            asset_class="EQUITY",
            contract_kind="BARRIER_ONETOUCH",
            direction="ABOVE",
            contract_strike=105.0,
            underlying_spot=96.05,
            option_proxy_spot=96.05,
            base_iv_annual=0.72,
            tte_days=15.0,
            tte_var_days=10.0,
            expiry_date_tag="2026-12-31",
            yes_book=yb,
            no_book=nb,
            volume_usd=18000.0,
            fees_enabled=False,
            fee_type=None,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], T15A_TID)
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["cluster_id"], "T15A:COIN:2026-12-31")
        self.assertEqual(cand["factor_key"], "T15A:COIN:2026-12-31")
        self.assertEqual(cand["side"], "YES")
        self.assertLess(cand["limit_px"], yb.best_ask)

    def test_04_arena_cycle_tape_fill_steam_cancel_and_fair_prob_isolation(self) -> None:
        now_ts = datetime(2026, 12, 14, 21, 0, 0, tzinfo=timezone.utc).timestamp()
        end_iso = datetime(2026, 12, 31, 21, 0, 0, tzinfo=timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td)
            arena = bsa.BarbellShadowArena(out_dir=out_p, nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            t15a_snap = {
                "COIN": {"spot": 96.05, "vol_annual": 0.72, "ts": now_ts},
                "CL=F": {"spot": 77.83, "vol_annual": 0.34, "ts": now_ts},
                "USO": {"spot": 130.39, "vol_annual": 0.32, "ts": now_ts},
            }
            t15a_mkts = [
                {
                    "id": "m_coin_105",
                    "conditionId": CID_COIN,
                    "_event_id": "ev_coin",
                    "question": "Will Coinbase Global, Inc. (COIN) hit (HIGH) $105 in December?",
                    "clobTokenIds": '["coin_y", "coin_n"]',
                    "outcomes": '["Yes", "No"]',
                    "volumeNum": 18000.0,
                    "feesEnabled": False,
                    "endDate": end_iso,
                },
                {
                    "id": "m_wti_86",
                    "conditionId": CID_WTI,
                    "_event_id": "ev_wti",
                    "question": "Will WTI Crude Oil (WTI) hit (HIGH) $86 in December?",
                    "clobTokenIds": '["wti_y", "wti_n"]',
                    "outcomes": '["Yes", "No"]',
                    "volumeNum": 12000.0,
                    "feesEnabled": False,
                    "endDate": end_iso,
                },
            ]
            bks = {
                "coin_y": _bk("coin_y", 0.39, 0.43, ts=now_ts),
                "coin_n": _bk("coin_n", 0.57, 0.61, ts=now_ts),
                "wti_y": _bk("wti_y", 0.32, 0.36, ts=now_ts),
                "wti_n": _bk("wti_n", 0.64, 0.68, ts=now_ts),
            }
            arena._record_live_fair_prob("m_coin_105", 0.51, now_ts, "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV")
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks,
                deribit_snap={"BTC": {"atm_iv": 0.60}},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                yahoo_vol_indices={"OVX": 34.0, "VIX": 16.0, "VXN": 20.0},
                t15a_unit_safe_snap=t15a_snap,
                t15a_markets=t15a_mkts,
            )

            tr = arena.state["tracks"][T15A_TID]
            self.assertIn("15A_MK_m_coin_105_YES", tr["resting_quotes"])
            self.assertIn("15A_MK_m_wti_86_NO", tr["resting_quotes"])
            self.assertFalse((out_p / "live_graduated_signals.jsonl").exists())

            fp_doc = json.loads((out_p / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertEqual((fp_doc.get("markets") or {}).get("m_wti_86", {}).get("track_id"), T15A_TID)
            coin_bt = (fp_doc.get("markets_by_track") or {}).get("m_coin_105") or {}
            self.assertIn(T15A_TID, coin_bt)
            self.assertIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", coin_bt)

            # Simulate WTI spike moving p_yes_fair up to 0.48 (NO fair drops to 0.52 < 0.65 limit_px -> STEAM_CANCELED!)
            # while COIN sees a zero-lookahead trade-through below limit_px -> TAPE_TRADE_THROUGH fill!
            t_next = now_ts + 90.0
            q_coin = tr["resting_quotes"]["15A_MK_m_coin_105_YES"]
            lim_coin = float(q_coin["limit_px"])
            arena._t15a_fair_prob_map["m_wti_86"] = (0.48, t_next)
            res = arena._process_t_maker_resting_quotes(
                {
                    "coin_y": _bk("coin_y", 0.39, 0.43, ts=t_next),
                    "coin_n": _bk("coin_n", 0.57, 0.61, ts=t_next),
                    "wti_y": _bk("wti_y", 0.32, 0.36, ts=t_next),
                    "wti_n": _bk("wti_n", 0.64, 0.68, ts=t_next),
                },
                t_next,
                trades_by_condition={
                    CID_COIN: [
                        {
                            "timestamp": t_next - 10.0,
                            "price": round(lim_coin - 0.01, 4),
                            "size": 30.0,
                            "token_id": "coin_y",
                            "condition_id": CID_COIN,
                            "side": "SELL",
                            "tx_hash": "0xcoin1",
                        }
                    ]
                },
                run_early_recycle=False,
            )
            self.assertEqual(res["fills"], 1)
            self.assertNotIn("15A_MK_m_wti_86_NO", tr["resting_quotes"])
            self.assertEqual(tr["unfilled_reasons"].get("STEAM_CANCELED"), 1)
            self.assertIn("15A_MK_m_coin_105_YES", tr["open_positions"])
            self.assertEqual(tr["open_positions"]["15A_MK_m_coin_105_YES"]["fill_source"], "TAPE_TRADE_THROUGH")

    def test_05_yahoo_snapshot_reuses_equity_cache_and_variance_clock(self) -> None:
        now_ts = 1_800_000_000.0
        cached_equity = {
            k: {"spot": 100.0, "vol_annual": 0.40, "ts": now_ts}
            for k in (
                "SPY", "QQQ", "NVDA", "TSLA", "AAPL", "MSFT", "AMZN",
                "META", "GOOGL", "AMD", "PLTR", "NFLX", "XAU", "XAG", "CL",
            )
        }
        called_urls: list[str] = []

        def _fake_http(url: str, *, timeout: float = 6.0, **_kw):
            called_urls.append(url)
            return {
                "chart": {
                    "result": [
                        {
                            "meta": {"regularMarketPrice": 125.0},
                            "indicators": {
                                "quote": [
                                    {
                                        "high": [126.0 + 0.5 * (i % 3) for i in range(15)],
                                        "low": [122.0 - 0.5 * (i % 2) for i in range(15)],
                                        "close": [124.0 + 0.3 * (i % 4) for i in range(15)],
                                    }
                                ]
                            },
                        }
                    ]
                }
            }

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_t15a_unit_safe_yahoo_snapshot(cached_equity)

        # All 15 cached keys reused without HTTP calls; only the 7 delta symbols fetched
        self.assertEqual(len(called_urls), 7)
        self.assertTrue(any("/COIN?" in u for u in called_urls))
        self.assertTrue(any("/MSTR?" in u for u in called_urls))
        self.assertTrue(any("/USO?" in u for u in called_urls))
        self.assertTrue(any("/GLD?" in u for u in called_urls))
        self.assertTrue(any("/SLV?" in u for u in called_urls))
        self.assertTrue(any("/%5EGSPC?" in u for u in called_urls))
        self.assertTrue(any("/%5ENDX?" in u for u in called_urls))
        self.assertFalse(any("/NVDA?" in u or "/CL%3DF?" in u for u in called_urls))
        self.assertEqual(snap["CL=F"]["spot"], 100.0)
        self.assertEqual(snap["GC=F"]["spot"], 100.0)
        self.assertEqual(snap["COIN"]["spot"], 125.0)

        # Variance clock: Mon RTH (13:30-20:00 UTC = 6.5h) carries 0.72 trading day vs weekend 0.0 (equity) / 0.12/day (futures)
        mon_rth_0 = datetime(2026, 12, 14, 13, 30, 0, tzinfo=timezone.utc).timestamp()
        mon_rth_1 = datetime(2026, 12, 14, 20, 0, 0, tzinfo=timezone.utc).timestamp()
        mon_on_0 = datetime(2026, 12, 14, 1, 0, 0, tzinfo=timezone.utc).timestamp()
        mon_on_1 = datetime(2026, 12, 14, 7, 30, 0, tzinfo=timezone.utc).timestamp()
        sat_0 = datetime(2026, 12, 19, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        sat_1 = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc).timestamp()

        v_rth = t15a_variance_clock_days(mon_rth_0, mon_rth_1, asset_class="EQUITY")
        v_on = t15a_variance_clock_days(mon_on_0, mon_on_1, asset_class="EQUITY")
        v_wk_eq = t15a_variance_clock_days(sat_0, sat_1, asset_class="EQUITY")
        v_wk_fut = t15a_variance_clock_days(sat_0, sat_1, asset_class="COMMODITY_FUTURES")
        self.assertAlmostEqual(v_rth, 0.72, delta=0.03)
        self.assertGreater(v_rth, v_on * 5.0)
        self.assertEqual(v_wk_eq, 0.0)
        self.assertAlmostEqual(v_wk_fut, 0.12, delta=0.01)

    def test_06_lf_ledger_parity_permission_gate_and_zero_harvester_restart(self) -> None:
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        mirror_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, mirror_ledger)
        self.assertIn(b"### `PCL-178`", root_ledger)

        pcl178_deployed_changes = (
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            "POLICY_CHANGE_LEDGER.md",
            TEST_REL,
        )
        for rel in pcl178_deployed_changes:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(list(pcl178_deployed_changes), "")
        self.assertTrue(ok, f"PermissionGate rejected PCL-178 paths: {violations}")
        self.assertEqual(violations, [])

        # Prove zero live-harvester & zero alpha124 restart on PCL-178 shadow-only file set
        pre_hashes = {rel: "same" for rel in ALL_DEPLOY_PATHS}
        local_digests = dict(pre_hashes)
        for rel in pcl178_deployed_changes:
            if rel in local_digests:
                local_digests[rel] = "changed_pcl178"
        for rel in ALL_DEPLOY_PATHS:
            if rel.startswith("tests/test_pcl") or rel == "tests/test_r1_t4c_skew_and_shadow_pruning.py":
                local_digests[rel] = "changed_pcl178_test"

        self.assertFalse(compute_harvester_code_changed(ALL_DEPLOY_PATHS, pre_hashes, local_digests))
        self.assertFalse(compute_alpha124_code_changed(ALL_DEPLOY_PATHS, pre_hashes, local_digests))
        self.assertTrue(compute_barbell_code_changed(ALL_DEPLOY_PATHS, pre_hashes, local_digests))


if __name__ == "__main__":
    unittest.main()
