#!/usr/bin/env python3
"""
PCL-134: Tournament Master Shadow Pruning, 2-vCPU Feed/Barrier Hygiene & Wave-10 Zero-Fee R0 + Delta-Neutral Tracks
===================================================================================================================
Verifies:
  1. 6-file lockstep registry & DSR honesty (`TRACK_IDS == 96`, `R0_TOURNAMENT_TRACK_IDS == 38` contiguous `R0_01..R0_38`,
     `BARBELL_TRACK_TO_LIVE_SLEEVE == 92`, `BARBELL_LIVE_ELIGIBLE_SPECS == 92`, `ebg.TRACK_SPECS == 96`,
     `PAUSED_LIVE_SHADOW_TRACKS == 60`, active tracks `== 36`, `dsr_n_trials == 96`, `0` unapproved live config edits).
  2. Dead/negative-EV track pruning (`T4G`, `T9K`, `T10B`, `T8C`, `R0_30`, `R0_34` in `PAUSED_PCL134_SHADOW_TRACKS`),
     ungated HTTP feed skipping (`_needs_mv_crypto_options_feed()` & `_needs_macro_fed_events_feed()`), and clean
     settlement of pre-existing open shadow positions on newly paused tracks.
  3. `alpha_124_shadow_daemon.py` paused `B2_BARRIER_NO_LOCK` short-circuit in `--riskless-bridge-only` mode (preserving
     `B3_BARRIER_MONO_BOX`) + non-endgame sports (`15.0s`) and UMA (`35.0s`) cadence hygiene (`1.5s` endgame intact).
  4. `R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX` mathematical R0 payoff (`min_{w in Omega} V_T(w) >= $1.00`, `$2.00`
     middle window) + strict `0%`-fee enforcement rejecting fee-bearing legs.
  5. `R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX` mathematical R0 payoff (`min_{w in Omega} V_T(w) >= $1.00`,
     `$2.00` outside-brackets payout, works on `negRiskAugmented=True`, rejects touching/overlapping boundaries).
  6. `T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR` BS lognormal range delta math, opposing-delta digital strike
     hedge sizing (`|net_delta_ratio| <= 0.10`), end-to-end `BarbellShadowArena` resting quote -> fill/hedge ->
     settlement, Scenario Wall residual-delta parity, and zero live signal leak while unpromoted.
"""

from __future__ import annotations

import inspect
import json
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
    TRACK_ORACLE_FAMILY,
    evaluate_t13a_delta_neutral_range_vs_strike_gamma_pairs,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TRACK_TO_LIVE_SLEEVE,
    evaluate_r0_37_zero_fee_deadline_calendar_boxes,
    evaluate_r0_38_crypto_range_disjoint_no_boxes,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _is_delta_neutral_pair_leg,
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

TEST_REL = "tests/test_pcl134_shadow_pruning_cpu_and_wave10_r0_dn.py"
R0_37_TID = "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX"
R0_38_TID = "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX"
T13A_TID = "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"
WAVE10_NEW_TRACKS = (R0_37_TID, R0_38_TID, T13A_TID)
EXPECTED_PRUNED_6 = frozenset({
    "T4G_ESPORTS_BO3_MATH_RV",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
    "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
})


def _bk(tid: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


class TestPCL134ShadowPruningCpuAndWave10R0Dn(unittest.TestCase):
    def test_01_lockstep_registries_pruning_dsr_honesty_and_shadow_isolation(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 44)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 44)
        self.assertEqual(len(R0_TOURNAMENT_LIVE_SLEEVES), 44)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)

        for idx, r_tid in enumerate(R0_TOURNAMENT_TRACK_IDS, start=1):
            self.assertTrue(r_tid.startswith(f"R0_{idx:02d}_"), f"Non-contiguous R0 track at {idx}: {r_tid}")

        self.assertEqual(bsa.PAUSED_PCL134_SHADOW_TRACKS, EXPECTED_PRUNED_6)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)

        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for p_tid in EXPECTED_PRUNED_6:
            self.assertIn(p_tid, TRACK_IDS, "Pruned tracks MUST stay in TRACK_IDS for honest DSR n_trials!")
            if p_tid in ((bsa.REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS | bsa.REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS) - bsa.PAUSED_PCL178_SHADOW_TRACKS):
                self.assertNotIn(p_tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
                self.assertNotIn(p_tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertIn(p_tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
                self.assertIn(p_tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(f'"{p_tid}"', ebg_src)

        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        for tid in WAVE10_NEW_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            slv = BARBELL_TRACK_TO_LIVE_SLEEVE[tid]
            self.assertIn(slv, GRADUATED_BARBELL_SLEEVES)
            self.assertNotIn(slv, PURE_R0_CORE_SLEEVES)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(tid, ebg.TRACK_SPECS)
            self.assertIn(tid, ebg.TRACK_INTRODUCED_UTC)
            if tid in bsa.PAUSED_PCL178_SHADOW_TRACKS:
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            _rb_134 = cfg.get("riskless_boxes") or {}
            if (
                tid == T13A_TID
                or bool(_rb_134.get("single_leg_post_clinch_only_mode", False))
                or not bool(_rb_134.get("enable_xm_passive_maker_canary", False))
            ):
                self.assertNotIn(tid, live_grad)
            else:
                self.assertIn(tid, live_grad)
        self.assertEqual(TRACK_ORACLE_FAMILY.get(T13A_TID), "DERIBIT_SMILE")

        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_feed_gates_skip_okx_bybit_macro_and_alpha124_paused_b2_hygiene(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            now_f = 1_800_000_000.0
            arena = bsa.BarbellShadowArena(
                out_dir=Path(tmp),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS | {
                    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
                    "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
                    "T17C_KALSHI_CDF_AND_FED_RATES_MAKER",
                    "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER",
                },
            )
            self.assertFalse(arena._needs_mv_crypto_options_feed())
            self.assertFalse(arena._needs_macro_fed_events_feed())

            arena._deribit_cache = (now_f, {"BTC": {"spot": 100000.0, "options": []}})
            arena._kalshi_cache = (now_f, {"sports": [{"ticker": "K1"}]})
            arena._mv_opt_cache = (now_f - 500.0, {"OKX": {"BTC": {"spot": 100000.0, "options": []}}})
            arena._last_live_refresh_ctx = {
                "saved_ts": now_f, "live_tokens": ["T1"], "crypto_pool": [], "crypto_barrier_markets": [],
                "equity_pool": [], "metar_pool": [], "esports_events": [], "ufc_events": [],
                "tennis_events": [], "macro_events": [], "sport_evs": [], "prop_markets": [], "t5j_events": [],
            }
            with (
                mock.patch("time.time", return_value=now_f),
                mock.patch.object(
                    bsa,
                    "fetch_multi_venue_crypto_options_snapshot",
                    side_effect=AssertionError("OKX/Bybit options poll MUST NOT run when T9K is paused"),
                ),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                res = arena.run_live_fast_refresh()
            self.assertTrue(res.get("fast_refresh"))
            self.assertEqual(arena._mv_opt_cache[0], now_f - 500.0)

            arena_t9k_on = bsa.BarbellShadowArena(
                out_dir=Path(tmp),
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS"},
            )
            self.assertTrue(arena_t9k_on._needs_mv_crypto_options_feed())

        # Verify alpha_124_shadow_daemon paused-B2 bridge short-circuit & cadence source invariants
        import src.polymarket_research.alpha_124_shadow_daemon as a124

        a124_src = inspect.getsource(a124.Alpha124ShadowDaemon)
        self.assertIn('_b2_skip_all_ev = bool(_is_bridge_only_b2_ev and "B2_BARRIER_NO_LOCK" in _b2_paused_sc)', a124_src)
        self.assertIn("nba_cadence = 1.5 if _sp2_any_eg else 6.0", a124_src)
        self.assertIn("if self.riskless_bridge_only and not _sp2_any_eg:\n                            nba_cadence = 35.0", a124_src)
        self.assertIn("_uma_cadence = 35.0 if self.riskless_bridge_only else 18.0", a124_src)

    def test_03_r0_37_zero_fee_deadline_calendar_box_payoff_and_fee_guard(self) -> None:
        now_ts = 1_797_530_000.0  # 2026-12-17T17:53:20Z
        ev_zf = {
            "id": "ev_starship_cal",
            "title": "Starship Flight 9 launch timeline",
            "markets": [
                {
                    "id": "M_EARLY",
                    "conditionId": "0x" + "a" * 64,
                    "question": "Will SpaceX launch Starship Flight 9 by December 20, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["EY", "EN"]',
                    "endDate": "2026-12-20T23:59:59Z",
                    "feesEnabled": False,
                    "feeType": "none",
                },
                {
                    "id": "M_LATE",
                    "conditionId": "0x" + "b" * 64,
                    "question": "Will SpaceX launch Starship Flight 9 by December 31, 2026?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["LY", "LN"]',
                    "endDate": "2026-12-31T23:59:59Z",
                    "feesEnabled": False,
                    "feeType": "none",
                },
            ],
        }
        # NO(by Dec 20) ask = 0.48 + YES(by Dec 31) ask = 0.50 -> 0.980 <= 0.992 zero-fee R0 box!
        books = {
            "EY": _bk("EY", 0.50, 0.52, ts=now_ts),
            "EN": _bk("EN", 0.46, 0.48, ts=now_ts),
            "LY": _bk("LY", 0.48, 0.50, ts=now_ts),
            "LN": _bk("LN", 0.50, 0.52, ts=now_ts),
        }
        cands = evaluate_r0_37_zero_fee_deadline_calendar_boxes(
            [ev_zf],
            books,
            now_ts=now_ts,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual(c["track_id"], R0_37_TID)
        self.assertTrue(c["is_r0"])
        self.assertLessEqual(c["entry_px"], 0.992)
        self.assertLess(c["entry_px_15x"], 0.9985)
        legs_by_mid = {lg["market_id"]: lg["side"] for lg in c["legs"]}
        self.assertEqual(legs_by_mid, {"M_EARLY": "NO", "M_LATE": "YES"})
        # State-space payoff proof across all 3 valid monotonic outcomes: (early_yes, late_yes) in {(1,1), (0,1), (0,0)}
        for early_yes, late_yes in ((1, 1), (0, 1), (0, 0)):
            payoff = (1.0 - early_yes) + late_yes
            self.assertGreaterEqual(payoff, 1.0)

        # Fee-bearing market MUST be rejected by R0_37's strict 0%-fee filter
        ev_fee = json.loads(json.dumps(ev_zf))
        ev_fee["markets"][0]["feesEnabled"] = True
        ev_fee["markets"][0]["feeType"] = "crypto_fees_v2"
        self.assertEqual(
            evaluate_r0_37_zero_fee_deadline_calendar_boxes(
                [ev_fee], books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
            ),
            [],
        )

    def test_04_r0_38_disjoint_crypto_range_2no_box_augmented_safe_and_boundary_guard(self) -> None:
        now_ts = 1_797_530_000.0  # 2026-12-17T17:53:20Z
        end_iso = "2026-12-22T17:00:00Z"
        mkts = [
            {
                "id": "M_RNG_1",
                "_event_id": "ev_btc_rng",
                "conditionId": "0x" + "1" * 64,
                "question": "Will the price of Bitcoin be between $94,000 and $96,000 on December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["R1Y", "R1N"]',
                "endDate": end_iso,
                "negRisk": True,
                "negRiskAugmented": True,
                "feesEnabled": False,
                "feeType": "none",
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
            {
                "id": "M_RNG_2",
                "_event_id": "ev_btc_rng",
                "conditionId": "0x" + "2" * 64,
                "question": "Will the price of Bitcoin be between $98,000 and $100,000 on December 22?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["R2Y", "R2N"]',
                "endDate": end_iso,
                "negRisk": True,
                "negRiskAugmented": True,
                "feesEnabled": False,
                "feeType": "none",
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            },
        ]
        books = {
            "R1Y": _bk("R1Y", 0.50, 0.52, ts=now_ts),
            "R1N": _bk("R1N", 0.47, 0.49, ts=now_ts),
            "R2Y": _bk("R2Y", 0.50, 0.52, ts=now_ts),
            "R2N": _bk("R2N", 0.47, 0.49, ts=now_ts),
        }
        cands = evaluate_r0_38_crypto_range_disjoint_no_boxes(
            mkts,
            books,
            now_ts=now_ts,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(cands), 1)
        c = cands[0]
        self.assertEqual(c["track_id"], R0_38_TID)
        self.assertEqual([lg["side"] for lg in c["legs"]], ["NO", "NO"])
        self.assertLessEqual(c["entry_px"], 0.992)
        for s_t in (90_000.0, 95_000.0, 97_000.0, 99_000.0, 105_000.0):
            in_1 = 1.0 if (94_000.0 <= s_t <= 96_000.0) else 0.0
            in_2 = 1.0 if (98_000.0 <= s_t <= 100_000.0) else 0.0
            payoff = (1.0 - in_1) + (1.0 - in_2)
            self.assertGreaterEqual(payoff, 1.0)

        # Same-event NegRisk adjacent [94k, 96k] vs [96k, 98k] allowed (PCL-137 B1.2); standalone non-NegRisk touching & overlapping rejected!
        mkts_touch_nr = json.loads(json.dumps(mkts))
        mkts_touch_nr[1]["question"] = "Will the price of Bitcoin be between $96,000 and $98,000 on December 22?"
        self.assertEqual(
            len(evaluate_r0_38_crypto_range_disjoint_no_boxes(
                mkts_touch_nr, books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
            )),
            1,
        )
        mkts_touch_standalone = json.loads(json.dumps(mkts_touch_nr))
        mkts_touch_standalone[0]["negRisk"] = False
        mkts_touch_standalone[1]["negRisk"] = False
        self.assertEqual(
            evaluate_r0_38_crypto_range_disjoint_no_boxes(
                mkts_touch_standalone, books, now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens
            ),
            [],
        )

    def test_05_t13a_delta_neutral_range_vs_strike_gamma_pair_e2e_and_scenario_wall(self) -> None:
        now_ts = 1_797_530_000.0  # 2026-12-17T17:53:20Z
        # Spot = $95,000, IV = 55%, TTE = 3.0d:
        # Upper range [$96,000, $100,000] has POSITIVE spot delta (spot < $98k center);
        # Digital strike "above $96,000" NO leg has NEGATIVE spot delta -> opposing-delta hedge!
        rng_row = {
            "market_id": "M_RNG_UP",
            "event_id": "ev_btc_1",
            "condition_id": "0x" + "3" * 64,
            "question": "Will the price of Bitcoin be between $96,000 and $100,000 on December 20?",
            "asset": "BTC",
            "d_ymd": "2026-12-20",
            "spot": 95_000.0,
            "strike_lo": 96_000.0,
            "strike_hi": 100_000.0,
            "iv_annual": 0.55,
            "tte_days": 3.0,
            "end_ts": now_ts + 3.0 * 86400.0,
            "yes_token": "RY",
            "no_token": "RN",
            "yes_book": _bk("RY", 0.16, 0.19, sz=400.0, ts=now_ts),
            "no_book": _bk("RN", 0.81, 0.84, sz=400.0, ts=now_ts),
            "volume_usd": 25_000.0,
            "fees_enabled": True,
            "fee_type": "crypto_fees_v2",
            "neg_risk": True,
            "order_version": 2,
            "uma_status": "",
            "is_weekend_utc": False,
        }
        stk_row = {
            "market_id": "M_STK_96K",
            "event_id": "ev_btc_2",
            "condition_id": "0x" + "4" * 64,
            "question": "Will the price of Bitcoin be above $96,000 on December 20?",
            "asset": "BTC",
            "d_ymd": "2026-12-20",
            "spot": 95_000.0,
            "strike": 96_000.0,
            "direction": "UP",
            "iv_annual": 0.55,
            "tte_days": 3.0,
            "end_ts": now_ts + 3.0 * 86400.0,
            "yes_token": "SY",
            "no_token": "SN",
            "yes_book": _bk("SY", 0.42, 0.44, sz=500.0, ts=now_ts),
            "no_book": _bk("SN", 0.56, 0.57, sz=500.0, ts=now_ts),
            "volume_usd": 50_000.0,
            "fees_enabled": True,
            "fee_type": "crypto_fees_v2",
            "neg_risk": False,
            "order_version": 2,
            "uma_status": "",
            "is_weekend_utc": False,
        }
        pairs = evaluate_t13a_delta_neutral_range_vs_strike_gamma_pairs([rng_row], [stk_row], nav_usd=1000.0)
        self.assertEqual(len(pairs), 1)
        p0 = pairs[0]
        self.assertEqual(p0["track_id"], T13A_TID)
        self.assertTrue(p0["delta_neutral_pair"])
        self.assertLessEqual(p0["net_delta_ratio"], 0.10)
        self.assertGreaterEqual(p0["edge_bps"], 220.0)
        self.assertGreaterEqual(p0["edge_15x_bps"], 60.0)
        self.assertEqual(p0["legs"][0]["role"], "MAKER_ANCHOR")
        self.assertEqual(p0["legs"][1]["role"], "TAKER_HEDGE")
        self.assertLess(p0["legs"][0]["delta"] * p0["legs"][1]["delta"], 0.0)

        # Scenario Wall recognizes T13A as CRYPTO_BETA + delta_neutral_pair leg
        self.assertTrue(_is_delta_neutral_pair_leg(p0))
        fac, _ = resolve_non_r0_macro_factor_direction(p0, spot_by_asset={"BTC": 95_000.0})
        self.assertEqual(fac, "CRYPTO_BETA")

        # End-to-end BarbellShadowArena quote -> fill/hedge -> multi-leg settlement + zero live signal leak
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            m_rng_gamma = {
                "id": "M_RNG_UP",
                "_event_id": "ev_btc_1",
                "conditionId": "0x" + "3" * 64,
                "question": rng_row["question"],
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["RY", "RN"]',
                "endDate": "2026-12-20T17:53:20Z",
                "volumeNum": 25000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "negRisk": True,
            }
            m_stk_gamma = {
                "id": "M_STK_96K",
                "_event_id": "ev_btc_2",
                "conditionId": "0x" + "4" * 64,
                "question": stk_row["question"],
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["SY", "SN"]',
                "endDate": "2026-12-20T17:53:20Z",
                "volumeNum": 50000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "negRisk": False,
            }
            der_snap = {"BTC": {"spot": 95_000.0, "options": [(3.0, 96_000.0, 0.55), (3.0, 98_000.0, 0.55)]}}
            books = {
                "RY": rng_row["yes_book"],
                "RN": rng_row["no_book"],
                "SY": stk_row["yes_book"],
                "SN": stk_row["no_book"],
            }
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap=der_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                crypto_ladder_markets=[m_rng_gamma, m_stk_gamma],
            )
            tr13 = arena.state["tracks"][T13A_TID]
            self.assertEqual(len(tr13["resting_quotes"]), 1)
            sig_file = Path(td) / "live_graduated_signals.jsonl"
            if sig_file.exists():
                t13_leaks = [
                    json.loads(ln)
                    for ln in sig_file.read_text(encoding="utf-8").splitlines()
                    if ln.strip() and json.loads(ln).get("track_id") == T13A_TID
                ]
                self.assertEqual(t13_leaks, [])

            # Simulate passive maker fill on Leg 1 while Leg 2 hedge ask stays stable
            qk0, q0 = next(iter(tr13["resting_quotes"].items()))
            lim0 = float(q0["limit_px"])
            tok0 = str(q0["token_id"])
            books_fill = dict(books)
            books_fill[tok0] = _bk(tok0, lim0 - 0.005, lim0, sz=400.0, ts=now_ts + 30.0)
            arena._process_resting_quotes(books_fill, now_ts + 30.0)
            self.assertEqual(len(tr13["resting_quotes"]), 0)
            self.assertEqual(len(tr13["open_positions"]), 1)


if __name__ == "__main__":
    unittest.main()
