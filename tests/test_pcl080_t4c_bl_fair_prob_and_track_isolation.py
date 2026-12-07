#!/usr/bin/env python3
"""PCL-080: T4C Breeden-Litzenberger fair-prob parity & per-track fair-prob isolation tests."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t4c_midrange_deribit_iv_skew,
    norm_cdf,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _load_barbell_live_fair_probs,
    _load_barbell_live_fair_probs_catalog,
    _resolve_live_fair_prob_for_track,
    step_v14_graduated_tournament_orchestrator,
)


def _mk_book(tok: str, bid: float, ask: float, now_ts: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=[(bid, sz)],
        asks=[(ask, sz)],
        ts=now_ts,
    )


class _DummyExecutor:
    def __init__(self) -> None:
        self.exit_posts = []
        self.unwind_calls = []
        self.canceled = []
        self.order_statuses = {}

    def post_maker_exit_order(self, *args, **kwargs):
        self.exit_posts.append((args, kwargs))
        return {"success": True, "orderID": f"OID_EX_{len(self.exit_posts)}", "price": kwargs.get("price", 0.77)}

    def execute_maker_order(self, *args, **kwargs):
        self.exit_posts.append((args, kwargs))
        return {"orderID": f"OID_EX_{len(self.exit_posts)}", "status": "LIVE"}

    def place_maker_limit_order(self, *args, **kwargs):
        self.exit_posts.append((args, kwargs))
        return {"orderID": f"OID_EX_{len(self.exit_posts)}", "status": "LIVE"}

    def execute_unwind_order(self, *args, **kwargs):
        self.unwind_calls.append((args, kwargs))
        return {"filled": True, "filled_shares": kwargs.get("shares", 6.0), "avg_price": kwargs.get("price", 0.766)}

    def cancel_order(self, oid: str):
        self.canceled.append(oid)
        return True

    def get_order_status(self, oid: str):
        return self.order_statuses.get(oid, {"status": "LIVE", "size_matched": 0.0})


def _mk_harvester(now_ts: float, td: str) -> tuple[types.SimpleNamespace, _DummyExecutor]:
    ex = _DummyExecutor()
    hv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        state_file=Path(td) / "live_harvester_state.json",
        _last_known_collateral=150.0,
        total_account_equity=200.0,
        reconciled_nav_usd=180.0,
        active_positions={},
        closed_positions=[],
        pending_entry_intents={},
        _grad_tourn_open_positions={},
        _grad_tourn_pending_quotes={},
        _grad_tourn_auto_paused_tracks={},
        _grad_tourn_recent_exit_lockouts={},
        _grad_tourn_recent_entry_lockouts={},
        _grad_tourn_last_mtm_save_ts=now_ts,
        risk_halt=False,
        global_halt_reasons=[],
        save_state=lambda: None,
        risk_config={
            "enable_graduated_tournament_live": True,
            "graduated_early_tp_enabled": True,
            "graduated_barbell_max_open_slots": 12,
        },
        _get_live_book=lambda _tok: None,
        _wallet_token_balance=lambda _tok: (None, "NONE"),
    )
    return hv, ex


class TestPCL080T4CBLFairProbAndTrackIsolation(unittest.TestCase):
    def test_01_t4c_bl_fair_prob_matches_evaluator_smile_fd_and_slope(self) -> None:
        now_ts = datetime(2026, 12, 7, 3, 15, 0, tzinfo=timezone.utc).timestamp()
        # Reproduce steep ETH downside crash put skew (iv_lo > iv_hi at K=1400, S=1490, T=1.7d)
        spot, strike, tte_d = 1490.0, 1400.0, 1.7
        iv, iv_lo, iv_hi, dk = 1.05, 1.32, 0.84, 50.0
        t_yr = tte_d / 365.0
        flat_nd2 = norm_cdf((math.log(spot / strike) - 0.5 * iv * iv * t_yr) / (iv * math.sqrt(t_yr)))

        p_bl_fd = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte_d, iv_annual=iv,
            d_sigma_dk=(iv_hi - iv_lo) / (2.0 * dk), iv_lo=iv_lo, iv_hi=iv_hi, dk_usd=dk,
        )
        self.assertIsNotNone(p_bl_fd)
        # Centered call-spread FD with put skew MUST exceed flat N(d2) significantly (+400+ bps)
        self.assertGreater(float(p_bl_fd) - flat_nd2, 0.04)

        cand_fd = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="7505459", asset="ETH", question="Will ETH be above $1,400 on December 8?",
            spot=spot, strike=strike, iv_annual=iv, tte_days=tte_d, direction="UP",
            yes_book=_mk_book("YT", 0.70, 0.71, now_ts), no_book=_mk_book("NT", 0.29, 0.30, now_ts),
            volume_usd=50000.0, fees_enabled=False, fee_type="zero",
            iv_slope_d_sigma_dK=(iv_hi - iv_lo) / (2.0 * dk),
            iv_smile_lo=iv_lo, iv_smile_hi=iv_hi, smile_dk_usd=dk,
        )
        self.assertIsNotNone(cand_fd)
        self.assertEqual(cand_fd["side"], "YES")
        self.assertAlmostEqual(float(p_bl_fd), float(cand_fd["p_mid_iv"]), places=5)

        # Analytic slope fallback (no smile wing prices)
        slope = -0.0045
        p_bl_slope = bsa._bl_digital_above_from_smile(
            spot=spot, strike=strike, tte_days=tte_d, iv_annual=iv, d_sigma_dk=slope,
        )
        cand_sl = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="7505460", asset="ETH", question="Will ETH be above $1,400 on December 8?",
            spot=spot, strike=strike, iv_annual=iv, tte_days=tte_d, direction="UP",
            yes_book=_mk_book("YT", 0.70, 0.71, now_ts), no_book=_mk_book("NT", 0.29, 0.30, now_ts),
            volume_usd=50000.0, fees_enabled=False, fee_type="zero",
            iv_slope_d_sigma_dK=slope,
        )
        self.assertIsNotNone(cand_sl)
        self.assertAlmostEqual(float(p_bl_slope), float(cand_sl["p_mid_iv"]), places=5)

        # DOWN direction consistency
        cand_dn = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="7505461", asset="ETH", question="Will ETH be below $1,400 on December 8?",
            spot=spot, strike=strike, iv_annual=iv, tte_days=tte_d, direction="DOWN",
            yes_book=_mk_book("YT", 0.28, 0.29, now_ts), no_book=_mk_book("NT", 0.71, 0.72, now_ts),
            volume_usd=50000.0, fees_enabled=False, fee_type="zero",
            iv_slope_d_sigma_dK=slope,
        )
        self.assertIsNotNone(cand_dn)
        self.assertEqual(cand_dn["side"], "NO")
        self.assertAlmostEqual(float(p_bl_slope), float(cand_dn["p_mid_iv"]), places=5)

    def test_02_eval_t4c_records_bl_fair_prob_and_guards_same_cycle_pcons(self) -> None:
        now_ts = datetime(2026, 12, 7, 3, 15, 0, tzinfo=timezone.utc).timestamp()
        end_iso = "2026-12-08T17:00:00Z"
        tte_d = (bsa.parse_iso_ts(end_iso) - now_ts) / 86400.0
        # Build Deribit snapshot with strong downside put skew around K=1400
        deribit_snap = {
            "ETH": {
                "spot": 1490.0,
                "options": [
                    (tte_d, 1300.0, 1.48),
                    (tte_d, 1350.0, 1.32),
                    (tte_d, 1400.0, 1.05),
                    (tte_d, 1450.0, 0.84),
                    (tte_d, 1500.0, 0.74),
                ],
            }
        }
        iv, d_sig, iv_lo, iv_hi, dk = bsa.lookup_deribit_iv_and_skew(deribit_snap["ETH"], 1400.0, tte_d)
        self.assertIsNotNone(iv)
        t_yr = tte_d / 365.0
        flat_nd2 = norm_cdf((math.log(1490.0 / 1400.0) - 0.5 * iv * iv * t_yr) / (iv * math.sqrt(t_yr)))
        expected_bl = round(
            max(0.001, min(0.999, float(bsa._bl_digital_above_from_smile(
                spot=1490.0, strike=1400.0, tte_days=tte_d, iv_annual=float(iv),
                d_sigma_dk=d_sig, iv_lo=iv_lo, iv_hi=iv_hi, dk_usd=dk,
            )))),
            5,
        )
        self.assertGreater(expected_bl - flat_nd2, 0.04)

        m = {
            "id": "7505459",
            "question": "Will the price of Ethereum be above $1,400 on December 8?",
            "clobTokenIds": '["YT_ETH", "NT_ETH"]',
            "outcomes": '["Yes", "No"]',
            "endDate": end_iso,
            "volumeNum": 50000.0,
            "feesEnabled": False,
            "feeType": "zero",
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Case A: Tight market -> NO signal fired, fair prob MUST STILL be exact BL (not flat N(d2))!
            books_tight = {
                "YT_ETH": _mk_book("YT_ETH", round(expected_bl - 0.01, 2), round(expected_bl + 0.01, 2), now_ts),
                "NT_ETH": _mk_book("NT_ETH", round(1.0 - expected_bl - 0.01, 2), round(1.0 - expected_bl + 0.01, 2), now_ts),
            }
            arena._eval_t4c_midrange_deribit_market(m, eid="1490570", books=books_tight, deribit_snap=deribit_snap, now_ts=now_ts)
            arena._persist_live_fair_probs(now_ts)
            fp_a = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(fp_a["markets"]["7505459"]["p_yes"], expected_bl, places=5)

            # Case B: Cheap market -> BUY YES signal fires; fair prob stays neutral mult=1.0 BL (not overwritten by p_cons)!
            books_cheap = {
                "YT_ETH": _mk_book("YT_ETH", 0.65, 0.66, now_ts + 60.0),
                "NT_ETH": _mk_book("NT_ETH", 0.34, 0.35, now_ts + 60.0),
            }
            arena._eval_t4c_midrange_deribit_market(m, eid="1490570", books=books_cheap, deribit_snap=deribit_snap, now_ts=now_ts + 60.0)
            arena._persist_live_fair_probs(now_ts + 60.0)
            fp_b = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertAlmostEqual(fp_b["markets"]["7505459"]["p_yes"], expected_bl, places=3)
            self.assertGreater(fp_b["markets"]["7505459"]["p_yes"] - flat_nd2, 0.04)

            # Case C: Standalone _emit_live_graduated_signal (without prior same-cycle eval) still records safety net
            arena._emit_live_graduated_signal(
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                {"market_id": "M_STANDALONE", "side": "YES", "p_side_model": 0.61234, "limit_px": 0.55},
                now_ts + 120.0,
            )
            self.assertAlmostEqual(arena._live_fair_probs_cache["M_STANDALONE"]["p_yes"], 0.61234, places=5)

    def test_03_per_track_sidecar_schema_and_size_guard(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Single-track market -> no markets_by_track emitted
            arena._record_live_fair_prob("M_SINGLE", 0.62, now_ts, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            arena._persist_live_fair_probs(now_ts)
            doc1 = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertEqual(set(doc1["markets"]["M_SINGLE"].keys()), {"p_yes", "ts", "track_id"})
            self.assertNotIn("markets_by_track", doc1)

            # Multi-track market: T4C then T7F after >120s shield expires -> both preserved in markets_by_track!
            arena._record_live_fair_prob("7505459", 0.799, now_ts, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            arena._record_live_fair_prob("7505459", 0.710, now_ts + 150.0, "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV")
            arena._record_live_fair_prob("7505459", 0.695, now_ts + 151.0, "T4B_STRIKE_LADDER_CONVEXITY_RV")
            arena._persist_live_fair_probs(now_ts + 155.0)
            doc2 = json.loads((Path(td) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertEqual(set(doc2["markets"]["7505459"].keys()), {"p_yes", "ts", "track_id"})
            bt = doc2["markets_by_track"]["7505459"]
            self.assertAlmostEqual(bt["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["p_yes"], 0.799, places=5)
            self.assertAlmostEqual(bt["T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV"]["p_yes"], 0.710, places=5)
            self.assertAlmostEqual(bt["T4B_STRIKE_LADDER_CONVEXITY_RV"]["p_yes"], 0.695, places=5)

            # Hard < 80 KB size guard holds even with 550 multi-track markets
            for k in range(550):
                mid_k = f"M_BULK_{k:04d}"
                arena._record_live_fair_prob(mid_k, 0.55, now_ts + 160.0 + k * 0.01, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
                arena._record_live_fair_prob(mid_k, 0.48, now_ts + 160.0 + k * 0.01, "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV")
                arena._record_live_fair_prob(mid_k, 0.51, now_ts + 160.0 + k * 0.01, "T4B_STRIKE_LADDER_CONVEXITY_RV")
            arena._persist_live_fair_probs(now_ts + 170.0)
            raw_b = (Path(td) / "barbell_live_fair_probs.json").read_bytes()
            self.assertLess(len(raw_b), 80_000)

    def test_04_executor_isolates_fair_probs_by_track_and_blocks_spurious_salvage(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "barbell_live_fair_probs.json"
            # Case A: Primary overwritten by T7F (0.71), while T4C's own BL fair prob is 0.799 in markets_by_track
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7505459": {"p_yes": 0.710, "ts": now_f - 2.0, "track_id": "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV"},
                        "M_OTHER_ONLY": {"p_yes": 0.650, "ts": now_f - 2.0, "track_id": "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV"},
                        "M_LEGACY_FLAT": {"p_yes": 0.430, "ts": now_f - 2.0},
                    },
                    "markets_by_track": {
                        "7505459": {
                            "T4C_MIDRANGE_DERIBIT_IV_SKEW": {"p_yes": 0.799, "ts": now_f - 10.0},
                            "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": {"p_yes": 0.710, "ts": now_f - 2.0},
                        }
                    },
                }),
                encoding="utf-8",
            )
            cat = _load_barbell_live_fair_probs_catalog(now_f, primary_path=fp)
            self.assertAlmostEqual(_resolve_live_fair_prob_for_track(cat, "7505459", "T4C_MIDRANGE_DERIBIT_IV_SKEW")[0], 0.799, places=5)
            self.assertAlmostEqual(_resolve_live_fair_prob_for_track(cat, "7505459", "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV")[0], 0.710, places=5)
            self.assertIsNone(_resolve_live_fair_prob_for_track(cat, "M_OTHER_ONLY", "T4C_MIDRANGE_DERIBIT_IV_SKEW"))
            self.assertAlmostEqual(_resolve_live_fair_prob_for_track(cat, "M_LEGACY_FLAT", "T4C_MIDRANGE_DERIBIT_IV_SKEW")[0], 0.430, places=5)
            # Legacy helper keeps exact Dict[str, Tuple[float, float]] contract
            legacy = _load_barbell_live_fair_probs(now_f, primary_path=fp)
            self.assertEqual(len(legacy["7505459"]), 2)

            # Orchestrator replay of GTRN_7505459: T4C YES @ 0.77, bid=0.766, ask=0.771 -> NO salvage!
            hv, ex = _mk_harvester(now_f, td)
            for mid_p in ("7505459", "M_OTHER_ONLY"):
                hv._grad_tourn_open_positions[mid_p] = {
                    "slot_id": f"GTRN_{mid_p}",
                    "market_id": mid_p,
                    "source": "BARBELL",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "side": "YES",
                    "token_id": f"TOK_{mid_p}",
                    "shares": 6.0,
                    "entry_px": 0.77,
                    "cost_usd": 4.62,
                    "p_side_model": 0.79454,
                    "entry_ts": now_f - 180.0,
                    "end_ts": now_f + 3600.0 * 36.0,
                    "status": "POSITION_CONFIRMED",
                    "_override_tp_book": {
                        "bids": [{"price": "0.766", "size": "100"}],
                        "asks": [{"price": "0.771", "size": "100"}],
                        "_ws_ts": now_f,
                    },
                }
            res_hold = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(res_hold["actions"], [])
            self.assertEqual(ex.exit_posts, [])
            self.assertEqual(ex.unwind_calls, [])

            # Case B: When T4C's OWN BL fair prob collapses to 0.720 (bid 0.766 >= 0.720 + 0.04), salvage STILL fires!
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7505459": {"p_yes": 0.720, "ts": now_f - 1.0, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW"},
                    },
                }),
                encoding="utf-8",
            )
            res_slv = step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertTrue(any(a.get("reason") == "NEG_EV_SALVAGE_MAKER" for a in res_slv["actions"]), res_slv)

    def test_05_pure_lf_and_zero_trust_permission_gate(self) -> None:
        touched = [
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl080_t4c_bl_fair_prob_and_track_isolation.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, reasons = PermissionGate(cfg).inspect_candidate_diff(changed_files=touched, diff_text="")
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
