#!/usr/bin/env python3
"""
PCL-160 Regression Suite (`POL-27` & `POL-28` Parity for `T2C` & `T5G`):
  1. `evaluate_t2c_deribit_iv_crypto_no`: `0%`-fee `POST_ONLY_MAKER` fallback unblocks
     high-conviction `>= +200 bps` crypto NO strikes when `crypto_fees_v2` taker drag,
     asks `> 0.965` (`best_bid <= 0.965`), or `$2k-$5k` early volume blocked TAKER, while
     enforcing strict price/tick/spread bounds.
  2. `evaluate_t5g_barrier_vs_expiry_reflection_rv`: `0%`-fee `POST_ONLY_MAKER` fallback
     unblocks `>= +300 bps` barrier-vs-expiry dislocations blocked by `crypto_fees_v2`
     taker fee, while preserving TAKER preference when TAKER clears `min_edge` and
     rejecting `< 300 bps` or `limit_px < best_bid` quotes.
  3. End-to-end `BarbellShadowArena` FIFO `resting_quotes` + live signal emission (`fee_rate == 0.0`,
     same-cycle neutral fair prob preservation) + `_process_resting_quotes` fill (including
     non-colliding `5G_SH_Q_` vs `5G_Q_` keys `5G_MK_SH_` vs `5G_MK_` and `entry_px_15x` preservation)
     + adverse-move cancellation.
  4. Real `git diff` / `PermissionGate.inspect_candidate_diff == (True, [])`, zero harvester restart
     (`compute_harvester_code_changed == False`), pure LF, and byte-identical ledger mirror.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa
import scripts.deploy_polymarket_live as dpl
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    evaluate_t2c_deribit_iv_crypto_no,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
    lognormal_range_expiry_prob,
)
from src.paa_os.permissions import PermissionGate


def _mk_book(tok: str, bid: float, ask: float, *, bid_sz: float = 400.0, ask_sz: float = 400.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, bid_sz)], asks=[(ask, ask_sz)])


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


class TestPcl160T2cT5gMakerParity(unittest.TestCase):
    def test_01_t2c_maker_fallback_and_strict_boundary_guards(self) -> None:
        p_yes_r = lognormal_range_expiry_prob(spot=50000.0, strike_lo=53000.0, strike_hi=55000.0, iv_annual=0.55, tte_days=1.5)
        p_no_r = 1.0 - p_yes_r
        bid = round(p_no_r - 0.035, 2)
        ask = round(bid + 0.02, 2)
        self.assertGreaterEqual(bid, 0.88)
        self.assertLessEqual(ask, 0.965)
        c_mkr = evaluate_t2c_deribit_iv_crypto_no(
            market_id="m_t2c_mkr",
            asset="BTC",
            question="Will the price of Bitcoin be between $53,000 and $55,000 on December 14?",
            spot=50000.0,
            strike=53000.0,
            strike_hi=55000.0,
            iv_annual=0.55,
            tte_days=1.5,
            direction="UP",
            is_expiry_digital=True,
            no_book=_mk_book("no_2c", bid, ask),
            volume_usd=3200.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            nav_usd=1000.0,
            expiry_date_tag="2026-12-14",
        )
        self.assertIsNotNone(c_mkr)
        self.assertEqual(c_mkr["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_mkr["sub_engine"], "DERIBIT_IV_CRYPTO_NO_GE88C_MAKER")
        self.assertEqual(c_mkr["fee_type"], "zero_fee_maker")
        self.assertGreaterEqual(c_mkr["limit_px"], bid)
        self.assertLess(c_mkr["limit_px"], ask)
        self.assertGreaterEqual(c_mkr["edge_bps"], 200.0)
        self.assertEqual(c_mkr["quote_ttl_sec"], 300.0)

        # Boundary checks at 0.960/0.961, 0.965/0.966, and ask>0.965 (0.955/0.990)
        for bid_b, ask_b, exp_lim in ((0.955, 0.990, 0.960), (0.960, 0.961, 0.960), (0.965, 0.966, 0.965)):
            c_b = evaluate_t2c_deribit_iv_crypto_no(
                market_id=f"m_b_{bid_b}", asset="BTC", question="Will Bitcoin dip to $38,000?",
                spot=50000.0, strike=38000.0, iv_annual=0.55, tte_days=2.0, direction="DOWN",
                is_expiry_digital=True, no_book=_mk_book(f"nb_{bid_b}", bid_b, ask_b),
                volume_usd=4500.0, fees_enabled=True, fee_type="crypto_fees_v2", nav_usd=1000.0,
                expiry_date_tag="2026-12-15",
            )
            self.assertIsNotNone(c_b, f"Expected maker hit for ({bid_b}, {ask_b})")
            self.assertEqual(c_b["execution_mode"], "POST_ONLY_MAKER")
            self.assertAlmostEqual(c_b["limit_px"], exp_lim, places=4)

        # Sub-cent [0.950, 0.960) with tight 1c spread safely rejects without crossing/coarsening below best_bid
        self.assertIsNone(
            evaluate_t2c_deribit_iv_crypto_no(
                market_id="m_959_960", asset="BTC", question="dip to $38,000", spot=50000.0,
                strike=38000.0, iv_annual=0.55, tte_days=2.0, direction="DOWN", is_expiry_digital=True,
                no_book=_mk_book("n_959", 0.959, 0.960), volume_usd=4500.0, fees_enabled=True, fee_type="crypto_fees_v2",
            )
        )
        # Strict guards: < 2000 vol, spread > 0.05, bid < 0.88 (<88c), bid > 0.965 -> None
        for mid_x, bx, ax, vx in (
            ("m_lowvol", 0.955, 0.990, 1500.0),
            ("m_widesp", 0.900, 0.970, 9000.0),
            ("m_sub88", 0.840, 0.860, 9000.0),
            ("m_gt965", 0.966, 0.990, 9000.0),
        ):
            self.assertIsNone(
                evaluate_t2c_deribit_iv_crypto_no(
                    market_id=mid_x, asset="BTC", question="dip to $38,000", spot=50000.0,
                    strike=38000.0, iv_annual=0.55, tte_days=2.0, direction="DOWN", is_expiry_digital=True,
                    no_book=_mk_book(f"n_{mid_x}", bx, ax), volume_usd=vx, fees_enabled=True, fee_type="crypto_fees_v2",
                )
            )

    def test_02_t5g_maker_fallback_and_taker_preservation(self) -> None:
        c_mkr = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-14", event_id="ev_5g", barrier_market_id="m_5g_mkr",
            barrier_question="Will Bitcoin hit $50,000 by December 14?", spot=48000.0, strike=50000.0,
            direction="UP", iv_annual=0.70, tte_days=1.5, expiry_above_yes_mid=0.20,
            barrier_yes_book=_mk_book("y5g", 0.42, 0.45), barrier_no_book=_mk_book("n5g", 0.55, 0.58),
            volume_usd=15000.0, fees_enabled=True, fee_type="crypto_fees_v2", nav_usd=1000.0,
            tte_barrier_sec=1.5 * 86400.0, tte_expiry_sec=1.5 * 86400.0,
        )
        self.assertIsNotNone(c_mkr)
        self.assertEqual(c_mkr["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_mkr["sub_engine"], "BARRIER_EXPIRY_REFLECTION_BELLY_MAKER")
        self.assertEqual(c_mkr["fee_type"], "zero_fee_maker")
        self.assertEqual(c_mkr["side"], "NO")
        self.assertGreaterEqual(c_mkr["limit_px"], 0.55)
        self.assertLess(c_mkr["limit_px"], 0.58)
        self.assertGreaterEqual(c_mkr["edge_bps"], 300.0)

        c_tkr = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-14", event_id="ev_5g", barrier_market_id="m_5g_tkr",
            barrier_question="Will Bitcoin hit $50,000 by December 14?", spot=48000.0, strike=50000.0,
            direction="UP", iv_annual=0.70, tte_days=1.5, expiry_above_yes_mid=0.20,
            barrier_yes_book=_mk_book("y5gt2", 0.46, 0.48), barrier_no_book=_mk_book("n5gt2", 0.52, 0.54),
            volume_usd=15000.0, fees_enabled=True, fee_type="crypto_fees_v2", nav_usd=1000.0,
            tte_barrier_sec=1.5 * 86400.0, tte_expiry_sec=1.5 * 86400.0,
        )
        self.assertIsNotNone(c_tkr)
        self.assertEqual(c_tkr["execution_mode"], "TAKER")

        c_none = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-14", event_id="ev_5g", barrier_market_id="m_5g_tight",
            barrier_question="Will Bitcoin hit $50,000 by December 14?", spot=48000.0, strike=50000.0,
            direction="UP", iv_annual=0.70, tte_days=1.5, expiry_above_yes_mid=0.20,
            barrier_yes_book=_mk_book("y5gt", 0.40, 0.42), barrier_no_book=_mk_book("n5gt", 0.58, 0.60),
            volume_usd=15000.0, fees_enabled=True, fee_type="crypto_fees_v2", nav_usd=1000.0,
            tte_barrier_sec=1.5 * 86400.0, tte_expiry_sec=1.5 * 86400.0,
        )
        self.assertIsNone(c_none)

    def test_03_arena_fifo_parity_fair_prob_and_5g_sh_vs_prod_no_collision(self) -> None:
        now_ts = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        dec14_iso = "2026-12-14T17:00:00Z"  # 1.2083d TTE
        dec15_iso = "2026-12-15T17:00:00Z"  # 2.2083d TTE

        p_yes_r = lognormal_range_expiry_prob(spot=50000.0, strike_lo=52500.0, strike_hi=54500.0, iv_annual=0.55, tte_days=1.2083)
        p_no_r = 1.0 - p_yes_r
        t2c_bid = round(p_no_r - 0.032, 2)
        t2c_ask = round(t2c_bid + 0.02, 2)
        m_2c = {
            "id": "M_2C_MKR", "_event_id": "EV_2C", "conditionId": "0x2c_mkr",
            "question": "Will the price of Bitcoin be between $52,500 and $54,500 on December 14?",
            "endDate": dec14_iso, "outcomes": '["Yes", "No"]', "clobTokenIds": '["T2CY", "T2CN"]',
            "volumeNum": 3200.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
        }
        m_5g_exp = {
            "id": "M_5G_EXP", "_event_id": "EV_5G", "conditionId": "0x5g_exp",
            "question": "Will Bitcoin be above $52,000 on December 14?",
            "endDate": dec14_iso, "outcomes": '["Yes", "No"]', "clobTokenIds": '["T5EY", "T5EN"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
        }
        m_5g_bar = {
            "id": "M_5G_BAR", "_event_id": "EV_5G", "conditionId": "0x5g_bar",
            "question": "Will Bitcoin hit $52,000 by December 14?",
            "endDate": dec14_iso, "outcomes": '["Yes", "No"]', "clobTokenIds": '["T5BY", "T5BN"]',
            "volumeNum": 20000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
        }
        # Shadow-fallback collision market: Dec 15 barrier without Dec 15 expiry first -> 5G_SH_Q_ fills into 5G_MK_SH_,
        # then Dec 15 expiry appears -> 5G_Q_ posts & fills into 5G_MK_ WITHOUT colliding or dropping!
        m_5g_col = {
            "id": "M_5G_COL", "_event_id": "EV_5G_COL", "conditionId": "0x5g_col",
            "question": "Will Bitcoin hit $52,000 by December 15?",
            "endDate": dec15_iso, "outcomes": '["Yes", "No"]', "clobTokenIds": '["T5CY", "T5CN"]',
            "volumeNum": 20000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
        }
        m_5g_exp15 = {
            "id": "M_5G_EXP15", "_event_id": "EV_5G_COL", "conditionId": "0x5g_exp15",
            "question": "Will Bitcoin be above $52,000 on December 15?",
            "endDate": dec15_iso, "outcomes": '["Yes", "No"]', "clobTokenIds": '["T5E15Y", "T5E15N"]',
            "volumeNum": 50000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
        }
        books = {
            "T2CY": _mk_book("T2CY", round(1.0 - t2c_ask, 2), round(1.0 - t2c_bid, 2)),
            "T2CN": _mk_book("T2CN", t2c_bid, t2c_ask),
            "T5EY": _mk_book("T5EY", 0.16, 0.18), "T5EN": _mk_book("T5EN", 0.82, 0.84),
            "T5BY": _mk_book("T5BY", 0.35, 0.38), "T5BN": _mk_book("T5BN", 0.62, 0.65),
            "T5CY": _mk_book("T5CY", 0.28, 0.31), "T5CN": _mk_book("T5CN", 0.69, 0.72),
            "T5E15Y": _mk_book("T5E15Y", 0.25, 0.27), "T5E15N": _mk_book("T5E15N", 0.73, 0.75),
        }
        deribit_snap = {"BTC": {"spot": 50000.0, "options": [(1.21, 52000.0, 0.70), (2.21, 52000.0, 0.68), (1.21, 53500.0, 0.55)]}}
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=[m_2c, m_5g_exp], crypto_ladder_markets=[m_5g_exp],
                crypto_barrier_markets=[m_5g_bar, m_5g_col],
            )
            tr2c = arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]
            tr5g = arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]
            self.assertIn("2C_Q_M_2C_MKR_NO", tr2c["resting_quotes"])
            self.assertIn("5G_Q_M_5G_BAR_NO", tr5g["resting_quotes"])
            self.assertIn("5G_SH_Q_M_5G_COL_YES", tr5g["resting_quotes"])

            sigs = _read_jsonl(Path(td) / "live_graduated_signals.jsonl")
            s2c = [s for s in sigs if s["track_id"] == "T2C_DERIBIT_IV_AND_MACRO_LADDERS" and s["market_id"] == "M_2C_MKR"]
            s5g = [s for s in sigs if s["track_id"] == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV" and s["market_id"] == "M_5G_BAR"]
            self.assertEqual(len(s2c), 1)
            self.assertEqual(s2c[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(s2c[0]["fee_rate"], 0.0)
            self.assertEqual(len(s5g), 1)
            self.assertEqual(s5g[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual(s5g[0]["fee_rate"], 0.0)
            # Same-cycle neutral fair prob for M_5G_BAR is preserved (~p_refl_pm), NOT overwritten by p_cons
            fp_5g = arena._live_fair_probs_by_track["M_5G_BAR"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["p_yes"]
            self.assertAlmostEqual(fp_5g, tr5g["resting_quotes"]["5G_Q_M_5G_BAR_NO"]["p_refl_pm"], places=5)
            self.assertNotEqual(round(fp_5g, 5), round(1.0 - s5g[0]["p_side_model"], 5))

            # Cycle 2 (+30s): Fill M_2C_MKR & experimental 5G_SH_Q_M_5G_COL_YES; adverse-cancel M_5G_BAR;
            # inject Dec 15 expiry so prod 5G_Q_M_5G_COL_YES ALSO posts without key collision!
            lim_2c = tr2c["resting_quotes"]["2C_Q_M_2C_MKR_NO"]["limit_px"]
            exp15_2c = tr2c["resting_quotes"]["2C_Q_M_2C_MKR_NO"]["entry_px_15x"]
            lim_col = tr5g["resting_quotes"]["5G_SH_Q_M_5G_COL_YES"]["limit_px"]
            q5g = tr5g["resting_quotes"]["5G_Q_M_5G_BAR_NO"]
            books2 = dict(books)
            books2["T2CN"] = _mk_book("T2CN", lim_2c - 0.01, lim_2c)
            books2["T5CY"] = _mk_book("T5CY", lim_col - 0.01, lim_col)
            drop_px = round(q5g["limit_px"] - 0.04, 2)
            books2[q5g["token_id"]] = _mk_book(q5g["token_id"], drop_px - 0.01, drop_px + 0.01)
            arena.run_cycle_with_data(
                now_ts=now_ts + 30.0, top_events=[], newest_markets=[], disputed_markets=[],
                books=books2, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=[],
            )
            self.assertIn("2C_MK_M_2C_MKR_NO", tr2c["open_positions"])
            self.assertAlmostEqual(tr2c["open_positions"]["2C_MK_M_2C_MKR_NO"]["entry_px_15x"], exp15_2c, places=5)
            self.assertNotIn("5G_Q_M_5G_BAR_NO", tr5g["resting_quotes"])
            self.assertNotIn("5G_MK_M_5G_BAR_NO", tr5g["open_positions"])
            self.assertIn("5G_MK_SH_M_5G_COL_YES", tr5g["open_positions"])

            # Cycle 3 (+45s): Inject Dec 15 expiry so prod 5G_Q_M_5G_COL_YES posts cleanly at 0.30/0.33!
            books3p = dict(books)
            books3p["T5CY"] = _mk_book("T5CY", 0.30, 0.33)
            books3p["T5CN"] = _mk_book("T5CN", 0.67, 0.70)
            arena.run_cycle_with_data(
                now_ts=now_ts + 45.0, top_events=[], newest_markets=[], disputed_markets=[],
                books=books3p, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=[m_5g_exp15], crypto_ladder_markets=[m_5g_exp15],
                crypto_barrier_markets=[m_5g_col],
            )
            self.assertIn("5G_Q_M_5G_COL_YES", tr5g["resting_quotes"])

            # Cycle 4 (+60s): Prod 5G_Q_M_5G_COL_YES crosses and opens 5G_MK_M_5G_COL_YES cleanly alongside 5G_MK_SH_!
            lim_col_prod = tr5g["resting_quotes"]["5G_Q_M_5G_COL_YES"]["limit_px"]
            books3 = dict(books3p)
            books3["T5CY"] = _mk_book("T5CY", lim_col_prod - 0.01, lim_col_prod)
            arena.run_cycle_with_data(
                now_ts=now_ts + 60.0, top_events=[], newest_markets=[], disputed_markets=[],
                books=books3, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={}, crypto_markets=[],
            )
            self.assertIn("5G_MK_SH_M_5G_COL_YES", tr5g["open_positions"])
            self.assertIn("5G_MK_M_5G_COL_YES", tr5g["open_positions"])
            self.assertFalse(bool(tr5g["open_positions"]["5G_MK_M_5G_COL_YES"].get("shadow_experiment_only")))
            self.assertTrue(bool(tr5g["open_positions"]["5G_MK_SH_M_5G_COL_YES"].get("shadow_experiment_only")))

    def test_04_governance_hygiene_and_zero_harvester_restart(self) -> None:
        changed = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl160_t2c_t5g_maker_parity.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        git_bin = shutil.which("git") or (
            r"C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe"
        )
        diff_res = subprocess.run(
            [git_bin, "diff", "--", *changed],
            cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", check=False,
        )
        diff_txt = diff_res.stdout or ""
        gate = PermissionGate()
        ok, reasons = gate.inspect_candidate_diff(changed, diff_txt)
        self.assertTrue(ok, f"PermissionGate rejected git diff: {reasons}")
        self.assertEqual(reasons, [])
        for rel in changed:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(bytes([13]), raw, f"CR found in {rel}")
            ok_f, reasons_f = gate.inspect_candidate_diff([rel], raw.decode("utf-8"))
            self.assertTrue(ok_f, f"PermissionGate rejected {rel}: {reasons_f}")
        pre_h = {p: hashlib.sha256((REPO_ROOT / p).read_bytes()).hexdigest() for p in dpl.ALL_DEPLOY_PATHS if (REPO_ROOT / p).exists()}
        loc_d = dict(pre_h)
        for p in changed[:3]:
            loc_d[p] = "modified_pcl160"
        self.assertFalse(dpl.compute_harvester_code_changed(dpl.ALL_DEPLOY_PATHS, pre_h, loc_d))
        self.assertTrue(dpl.compute_barbell_code_changed(dpl.ALL_DEPLOY_PATHS, pre_h, loc_d))
        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes())
        self.assertIn(b"### `PCL-160`", root_ledger)


if __name__ == "__main__":
    unittest.main()
