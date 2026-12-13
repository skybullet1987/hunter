"""
PCL-135 Regression Suite:
  1. Move A: `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` wing-hedge midpoint (`0.06..0.94`), coherent joint same-expiry
     volatility scenario stress (`0.93, 1.00, 1.07`), damped BL smile integration, `DOWN` polarity, and
     45s `run_live_fast_refresh` wiring for `T13A`, `R0_37`, `R0_38`, and liquid `R0_*` tracks (`0` extra HTTP).
  2. Move B: `R0_01..R0_38` expected fill-velocity ranking (`_compute_r0_fill_velocity_score`,
     `_route_r0_candidates_ranked`), composite `m1+m2` anchor `volume24hr` resolution, and `>= 2.0x`
     higher-velocity resting-quote preemption at the 20-slot cap.
  3. Move C: `T4B_STRIKE_LADDER_CONVEXITY_RV` `0%`-fee `POST_ONLY_MAKER` butterfly leg + strict `maker_only=True`
     live signal emission, local `T4C_PURGED_WFO_REPORT.md` presence, and zero-harvester-restart deploy proof.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa
import scripts.deploy_polymarket_live as dpl
import src.directional_alpha.barbell_shadow_strategies as bss
from src.paa_os.permissions import PermissionGate


def _mk_book(token_id: str, bid: float, ask: float, size: float = 300.0, ts: float = 1_796_942_000.0) -> bss.L2BookSnapshot:
    return bss.L2BookSnapshot(token_id, [(bid, size)], [(ask, size)], ts)


class TestPCL135DnSmileR0VelocityT4BMakerAndWfo(unittest.TestCase):
    def test_01_dn_smile_wing_hedge_joint_vol_stress_and_down_polarity(self) -> None:
        now_ts = 1_796_942_000.0  # 2026-12-10
        end_ts = now_ts + 0.76 * 86400.0
        # Wing strike K=1400 sits at 0.87 midpoint (> old 0.82 cutoff!) while belly K=1500 NO bid lags at 0.76
        rows_edge = [
            {
                "market_id": "m_eth_1400",
                "event_id": "e_eth",
                "condition_id": "0x" + "1" * 64,
                "question": "Will the price of Ethereum be above $1,400 on December 11?",
                "asset": "ETH",
                "d_ymd": "2026-12-11",
                "strike": 1400.0,
                "direction": "UP",
                "spot": 1452.0,
                "iv_annual": 0.45,
                "p_bl_yes": 0.8815,
                "tte_days": 0.76,
                "end_ts": end_ts,
                "yes_token": "ey14",
                "no_token": "en14",
                "yes_book": _mk_book("ey14", 0.86, 0.87),  # midpoint 0.865 > 0.82!
                "no_book": _mk_book("en14", 0.13, 0.14),
                "volume_usd": 23380.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
                "neg_risk": False,
                "order_version": 3,
                "uma_status": "",
                "is_weekend_utc": False,
            },
            {
                "market_id": "m_eth_1500",
                "event_id": "e_eth",
                "condition_id": "0x" + "2" * 64,
                "question": "Will the price of Ethereum be above $1,500 on December 11?",
                "asset": "ETH",
                "d_ymd": "2026-12-11",
                "strike": 1500.0,
                "direction": "UP",
                "spot": 1452.0,
                "iv_annual": 0.52,
                "p_bl_yes": 0.1684,
                "tte_days": 0.76,
                "end_ts": end_ts,
                "yes_token": "ey15",
                "no_token": "en15",
                "yes_book": _mk_book("ey15", 0.22, 0.24),
                "no_book": _mk_book("en15", 0.76, 0.78),  # NO underpriced at 0.76 vs ~0.835 model
                "volume_usd": 28927.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
                "neg_risk": False,
                "order_version": 3,
                "uma_status": "",
                "is_weekend_utc": False,
            },
        ]
        pairs = bss.evaluate_delta_neutral_crypto_smile_pairs(
            rows_edge,
            nav_usd=1000.0,
            min_pair_edge_bps=180.0,
            max_net_delta_ratio=0.12,
            max_pair_notional_pct=0.08,
            min_tte_days=0.25,
            max_tte_days=3.0,
            live_mode=True,
            min_pair_budget_usd=2.50,
            max_pair_budget_usd=16.0,
        )
        self.assertEqual(len(pairs), 1)
        p = pairs[0]
        self.assertEqual(p["track_id"], "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR")
        self.assertLessEqual(p["net_delta_ratio"], 0.12)
        self.assertGreaterEqual(p["edge_bps"], 180.0)
        self.assertGreater(p["edge_15x_bps"], 50.0)

        # Fairly-priced books produce zero false-positive signals
        rows_fair = [
            dict(rows_edge[0], yes_book=_mk_book("ey14", 0.93, 0.94), no_book=_mk_book("en14", 0.06, 0.07)),
            dict(rows_edge[1], yes_book=_mk_book("ey15", 0.10, 0.11), no_book=_mk_book("en15", 0.89, 0.90)),
        ]
        self.assertEqual(
            bss.evaluate_delta_neutral_crypto_smile_pairs(
                rows_fair,
                nav_usd=1000.0,
                min_pair_edge_bps=180.0,
                max_net_delta_ratio=0.12,
                max_pair_notional_pct=0.08,
                min_tte_days=0.25,
                max_tte_days=3.0,
                live_mode=True,
                min_pair_budget_usd=2.50,
                max_pair_budget_usd=16.0,
            ),
            [],
        )

        # Verify `_eval_delta_neutral_crypto_smile_pairs_shadow` flips `p_bl_yes = 1 - p_abv` on `DOWN` questions
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            captured_rows = []

            def _spy_eval(cands, **kwargs):
                if kwargs.get("live_mode"):
                    captured_rows.extend(list(cands))
                return []

            mkts_down = [
                {
                    "id": "m_down_42k",
                    "conditionId": "0x" + "3" * 64,
                    "question": "Will the price of Bitcoin be below $42,000 on December 11?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["dy1", "dn1"]',
                    "endDate": "2026-12-11T17:00:00Z",
                    "volumeNum": 12000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                },
                {
                    "id": "m_up_48k",
                    "conditionId": "0x" + "4" * 64,
                    "question": "Will the price of Bitcoin be above $48,000 on December 11?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["uy2", "un2"]',
                    "endDate": "2026-12-11T17:00:00Z",
                    "volumeNum": 18000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                },
            ]
            bks = {
                "dy1": _mk_book("dy1", 0.03, 0.04, ts=now_ts),
                "dn1": _mk_book("dn1", 0.96, 0.97, ts=now_ts),
                "uy2": _mk_book("uy2", 0.29, 0.30, ts=now_ts),
                "un2": _mk_book("un2", 0.70, 0.71, ts=now_ts),
            }
            der_snap = {"BTC": {"spot": 47200.0, "atm_iv": 0.55, "options": [(1.0, 42000.0, 0.62), (1.0, 48000.0, 0.54)]}}
            with (
                mock.patch.object(bsa, "_deribit_bl_digital_above_prob", side_effect=lambda ds, k, tte: 0.985 if k < 45000 else 0.315),
                mock.patch.object(bsa, "evaluate_delta_neutral_crypto_smile_pairs", side_effect=_spy_eval),
            ):
                arena._eval_delta_neutral_crypto_smile_pairs_shadow(
                    crypto_markets=mkts_down, deribit_snap=der_snap, books=bks, now_ts=now_ts
                )
            self.assertEqual(len(captured_rows), 2)
            down_row = next(r for r in captured_rows if r["market_id"] == "m_down_42k")
            up_row = next(r for r in captured_rows if r["market_id"] == "m_up_48k")
            self.assertAlmostEqual(float(down_row["p_bl_yes"]), 0.015, places=4)
            self.assertAlmostEqual(float(up_row["p_bl_yes"]), 0.315, places=4)

    def test_02_fast_refresh_runs_t13a_and_liquid_r0_models_every_45s_zero_http(self) -> None:
        now_ts = 1_797_530_000.0  # 2026-12-17T17:53:20Z
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._deribit_cache = (
                now_ts,
                {"BTC": {"spot": 95000.0, "atm_iv": 0.55, "options": [(3.0, 96000.0, 0.55), (3.0, 98000.0, 0.55), (3.0, 100000.0, 0.55)]}},
            )
            crp_pool = [
                {
                    "id": "M_RNG_1",
                    "_event_id": "ev_btc_rng",
                    "conditionId": "0x" + "a" * 64,
                    "question": "Will the price of Bitcoin be between $96,000 and $100,000 on December 20?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["R1Y", "R1N"]',
                    "endDate": "2026-12-20T17:53:20Z",
                    "volumeNum": 25000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                    "negRisk": True,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                },
                {
                    "id": "M_RNG_2",
                    "_event_id": "ev_btc_rng",
                    "conditionId": "0x" + "b" * 64,
                    "question": "Will the price of Bitcoin be between $104,000 and $108,000 on December 20?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["R2Y", "R2N"]',
                    "endDate": "2026-12-20T17:53:20Z",
                    "volumeNum": 16000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                    "negRisk": True,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                },
                {
                    "id": "M_STRK_1",
                    "conditionId": "0x" + "c" * 64,
                    "question": "Will the price of Bitcoin be above $96,000 on December 20?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["S1Y", "S1N"]',
                    "endDate": "2026-12-20T17:53:20Z",
                    "volumeNum": 50000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                    "negRisk": False,
                },
            ]
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": [],
                "live_tokens": ["R1Y", "R1N", "R2Y", "R2N", "S1Y", "S1N"],
                "crypto_pool": crp_pool,
            }
            books_ov = {
                "R1Y": _mk_book("R1Y", 0.16, 0.19, 400.0, now_ts),
                "R1N": _mk_book("R1N", 0.81, 0.82, 400.0, now_ts),
                "R2Y": _mk_book("R2Y", 0.85, 0.87, 400.0, now_ts),
                "R2N": _mk_book("R2N", 0.13, 0.14, 400.0, now_ts),
                "S1Y": _mk_book("S1Y", 0.42, 0.44, 500.0, now_ts),
                "S1N": _mk_book("S1N", 0.56, 0.57, 500.0, now_ts),
            }
            with (
                mock.patch("time.time", return_value=now_ts),
                mock.patch.object(bsa, "_http_json", side_effect=AssertionError("Zero HTTP allowed under books_override")),
            ):
                res = arena.run_live_fast_refresh(books_override=books_ov)
            self.assertTrue(res["fast_refresh"])
            # Both T13A (shadow-only!) and R0_38 (disjoint range 2-NO box: 0.82 + 0.14 = 0.96 < 0.985) fire in 45s fast loop!
            tr_13a = arena.state["tracks"]["T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"]
            tr_r38 = arena.state["tracks"]["R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX"]
            self.assertEqual(len(tr_13a["resting_quotes"]), 1)
            self.assertEqual(len(tr_r38["open_positions"]), 1)

            # Next 45s fast refresh fills resting T13A quote when R1Y best_ask crosses <= 0.16!
            books_fill = dict(books_ov, R1Y=_mk_book("R1Y", 0.15, 0.16, 400.0, now_ts + 45.0))
            with (
                mock.patch("time.time", return_value=now_ts + 45.0),
                mock.patch.object(bsa, "_http_json", side_effect=AssertionError("Zero HTTP allowed under books_override")),
            ):
                arena.run_live_fast_refresh(books_override=books_fill)
            self.assertEqual(len(tr_13a["resting_quotes"]), 0)
            self.assertEqual(len(tr_13a["open_positions"]), 1)

    def test_03_r0_velocity_ranking_composite_vol24_and_quote_preemption(self) -> None:
        now_ts = 1_796_942_000.0
        tid = "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # 1) Composite `m1+m2` market_id resolves anchor-leg volume24hr (< $100 skipped fail-closed!)
            arena._cycle_meta_by_mid = {
                "m_dead_leg1": {"id": "m_dead_leg1", "volume24hr": 15.0},
                "m_liq_leg1": {"id": "m_liq_leg1", "volume24hr": 45000.0},
            }
            books = {
                "tok_dead": _mk_book("tok_dead", 0.40, 0.72, 800.0, now_ts),  # wide 32c gap, deep queue
                "tok_liq": _mk_book("tok_liq", 0.48, 0.49, 25.0, now_ts),     # tight 1c gap, shallow queue
            }
            c_dead = {
                "track_id": tid,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "market_id": "m_dead_leg1+m_dead_leg2",
                "cluster_id": "C_DEAD",
                "side": "YES",
                "token_id": "tok_dead",
                "limit_px": 0.40,
                "entry_px": 0.94,
                "edge_bps": 600.0,
                "edge_15x_bps": 520.0,
                "legs": [{"market_id": "m_dead_leg1"}, {"market_id": "m_dead_leg2"}],
            }
            self.assertFalse(arena._route_r0_candidate(c_dead, books=books, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"][tid]["r0_tape_diag"].get("ZERO_VOL_PREFILTER_SKIP"), 1)

            # 2) Velocity score ranks liquid 1c-spread $45k-vol rung well above low-vol $150 wide-gap rung
            c_slow = dict(c_dead, market_id="m_slow", cluster_id="C_SLOW", volume24hr=150.0, legs=[{"market_id": "m_slow"}])
            c_fast = {
                "track_id": tid,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "market_id": "m_liq_leg1+m_liq_leg2",
                "cluster_id": "C_FAST",
                "side": "YES",
                "token_id": "tok_liq",
                "limit_px": 0.48,
                "entry_px": 0.97,
                "edge_bps": 300.0,
                "edge_15x_bps": 260.0,
                "legs": [{"market_id": "m_liq_leg1"}, {"market_id": "m_liq_leg2"}],
            }
            v_slow = arena._compute_r0_fill_velocity_score(c_slow, books=books)
            v_fast = arena._compute_r0_fill_velocity_score(c_fast, books=books)
            self.assertGreater(v_fast, 3.0 * v_slow)

            # 3) At the 20-slot cap, aged (>=120s) low-velocity resting quote is preempted by >=2x higher-velocity quote
            tr = arena.state["tracks"][tid]
            for idx in range(20):
                cs = dict(c_slow, market_id=f"m_slow_{idx}", cluster_id=f"CS_{idx}")
                self.assertTrue(arena._route_r0_candidate(cs, books=books, now_ts=now_ts - 200.0))
            self.assertEqual(len(tr["resting_quotes"]), 20)
            self.assertTrue(arena._route_r0_candidate(c_fast, books=books, now_ts=now_ts))
            self.assertEqual(len(tr["resting_quotes"]), 20)
            self.assertIn("R0Q_C_FAST_m_liq_leg1+m_liq_leg2_YES", tr["resting_quotes"])
            self.assertEqual(tr["r0_tape_diag"].get("LOW_VELOCITY_QUOTE_PREEMPTED"), 1)

    def test_04_t4b_post_only_maker_fallback_and_strict_maker_live_emission(self) -> None:
        now_ts = 1_796_942_000.0
        # Build 3 aligned BTC strikes where interior strike K=48k has ~3.6c edge (< 4.0c+fee taker gate, >= 3.0c maker gate!)
        rungs = [
            {
                "market_id": "m46",
                "question": "Will the price of Bitcoin be above $46,000 on December 12?",
                "strike": 46000.0,
                "tte_days": 1.5,
                "yes_book": _mk_book("y46", 0.72, 0.74),
                "no_book": _mk_book("n46", 0.26, 0.28),
                "volume_usd": 15000.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
                "category": "crypto",
            },
            {
                "market_id": "m48",
                "question": "Will the price of Bitcoin be above $48,000 on December 12?",
                "strike": 48000.0,
                "tte_days": 1.5,
                "yes_book": _mk_book("y48", 0.45, 0.48),  # Probit interp ~0.50 -> +4c vs 0.46 maker bid, <4c after taker fee@0.48!
                "no_book": _mk_book("n48", 0.52, 0.55),
                "volume_usd": 12000.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
                "category": "crypto",
            },
            {
                "market_id": "m50",
                "question": "Will the price of Bitcoin be above $50,000 on December 12?",
                "strike": 50000.0,
                "tte_days": 1.5,
                "yes_book": _mk_book("y50", 0.25, 0.27),
                "no_book": _mk_book("n50", 0.73, 0.75),
                "volume_usd": 14000.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
                "category": "crypto",
            },
        ]
        res_mk = bss.evaluate_t4b_strike_ladder_convexity_rv(asset="BTC", date_tag="2026-12-12", rungs=rungs)
        self.assertIsNotNone(res_mk)
        assert res_mk is not None
        self.assertEqual(res_mk["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(res_mk["sub_engine"], "LOG_STRIKE_PROBIT_CONVEXITY_MAKER_RV")
        self.assertEqual(res_mk["fee_type"], "zero_fee_maker")

        # Even when T4B taker edge IS huge (> 8c), live signal emission enforces `maker_only=True` (`POST_ONLY_MAKER`)!
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cfg_p = td_p / "cfg.json"
            cfg_p.write_text(
                json.dumps(
                    {
                        "riskless_boxes": {
                            "enable_barbell_graduated_live": True,
                            "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
                            "graduated_wave1_allowed_barbell_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV"],
                        }
                    }
                ),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(
                out_dir=td_p,
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T4B_STRIKE_LADDER_CONVEXITY_RV"},
                strategy_config_path=cfg_p,
            )
            mkts_4b = [
                {
                    "id": "m46",
                    "question": "Will the price of Bitcoin be above $46,000 on December 12?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y46", "n46"]',
                    "endDate": "2026-12-12T17:00:00Z",
                    "volumeNum": 15000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                },
                {
                    "id": "m48",
                    "question": "Will the price of Bitcoin be above $48,000 on December 12?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y48", "n48"]',
                    "endDate": "2026-12-12T17:00:00Z",
                    "volumeNum": 15000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                },
                {
                    "id": "m50",
                    "question": "Will the price of Bitcoin be above $50,000 on December 12?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["y50", "n50"]',
                    "endDate": "2026-12-12T17:00:00Z",
                    "volumeNum": 15000.0,
                    "feesEnabled": True,
                    "feeType": "crypto_fees_v2",
                },
            ]
            books_big = {
                "y46": _mk_book("y46", 0.72, 0.74, ts=now_ts),
                "n46": _mk_book("n46", 0.26, 0.28, ts=now_ts),
                "y48": _mk_book("y48", 0.36, 0.38, ts=now_ts),  # ~12c edge -> shadow takes TAKER, live MUST emit POST_ONLY_MAKER!
                "n48": _mk_book("n48", 0.62, 0.64, ts=now_ts),
                "y50": _mk_book("y50", 0.25, 0.27, ts=now_ts),
                "n50": _mk_book("n50", 0.73, 0.75, ts=now_ts),
            }
            arena._eval_t4a_and_t4b_ladders(mkts_4b, books=books_big, now_ts=now_ts)
            self.assertEqual(len(arena.state["tracks"]["T4B_STRIKE_LADDER_CONVEXITY_RV"]["open_positions"]), 1)
            sigs = [
                json.loads(ln)
                for ln in (td_p / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            t4b_sigs = [s for s in sigs if s.get("track_id") == "T4B_STRIKE_LADDER_CONVEXITY_RV"]
            self.assertEqual(len(t4b_sigs), 1)
            self.assertEqual(t4b_sigs[0]["execution_mode"], "POST_ONLY_MAKER")

    def test_05_non_harvester_deploy_invariants_lf_ledger_and_permission_gate(self) -> None:
        # 1) Verify PCL-135 runtime edits trigger ZERO live harvester or alpha124 restarts!
        pcl135_paths = (
            "scripts/barbell_shadow_arena.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py",
            "ops/autonomy/T4C_PURGED_WFO_REPORT.md",
            "ops/autonomy/TOURNAMENT_MASTER_REPORT.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "POLICY_CHANGE_LEDGER.md",
            "polymarket_all_in_one.py",
        )
        pre = {p: "old_hash" for p in dpl.ALL_DEPLOY_PATHS}
        loc = {p: ("new_hash" if p in pcl135_paths else "old_hash") for p in dpl.ALL_DEPLOY_PATHS}
        self.assertFalse(dpl.compute_harvester_code_changed(dpl.DEPLOY_MANIFEST, pre, loc))
        self.assertFalse(dpl.compute_alpha124_code_changed(dpl.DEPLOY_MANIFEST, pre, loc))
        self.assertTrue(dpl.compute_barbell_code_changed(dpl.ALL_DEPLOY_PATHS, pre, loc))

        # 2) Verify WFO report, manifest registration, pure LF, ledger mirror, and PermissionGate
        wfo_p = REPO_ROOT / "ops" / "autonomy" / "T4C_PURGED_WFO_REPORT.md"
        self.assertTrue(wfo_p.is_file())
        self.assertIn("KEEP_CURRENT_PCL133_LIVE_T4C_CONFIG", wfo_p.read_text(encoding="utf-8"))
        self.assertIn("tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py", dpl.DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py", dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)

        for rel in (
            "scripts/barbell_shadow_arena.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl135_dn_smile_r0_velocity_t4b_maker_and_wfo.py",
            "ops/autonomy/T4C_PURGED_WFO_REPORT.md",
            "ops/autonomy/TOURNAMENT_MASTER_REPORT.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "POLICY_CHANGE_LEDGER.md",
        ):
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF detected in {rel}")

        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, reasons = PermissionGate(cfg).inspect_candidate_diff(list(pcl135_paths), "")
        self.assertTrue(ok, f"PermissionGate rejected paths: {reasons}")


if __name__ == "__main__":
    unittest.main()
