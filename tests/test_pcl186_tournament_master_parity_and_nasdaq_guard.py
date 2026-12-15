from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.bundle_polymarket_full_codebase as bpfc  # noqa: E402
import scripts.deploy_polymarket_live as dpl  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


def _mk_book(tok: str, bid: float, ask: float, ts: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=((round(bid, 4), float(sz)), (round(max(0.01, bid - 0.01), 4), float(sz))),
        asks=((round(ask, 4), float(sz)), (round(min(0.99, ask + 0.01), 4), float(sz))),
        ts=float(ts),
    )


class TestPCL186TournamentMasterParityAndNasdaqGuard(unittest.TestCase):
    def test_01_t5g_open_position_records_touch_barrier_fair_prob_despite_heuristic_skip_and_t2c_isolation(self) -> None:
        now_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        end_iso = datetime.fromtimestamp(now_ts + 14.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        m_exp = {
            "id": "7829001",
            "question": "Will Bitcoin be above $42,000 on December 15?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yt_exp", "nt_exp"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 50_000.0,
            "_event_id": "ev_exp",
        }
        # Barrier market where exp_mid (0.95 -> _p_exp_dir = 0.05 or >0.48) or heuristic skips
        # because spot=42100 is inside spot <= strike * 1.008 (`spot * 0.992 < strike` fails OTM check)!
        m_bar = {
            "id": "7829893",
            "question": "Will Bitcoin dip to $42,000 on December 15?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yt_bar", "nt_bar"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 50_000.0,
            "feesEnabled": True,
            "feeType": "crypto_fees_v2",
            "_event_id": "ev_bar",
        }
        der_snap = {
            "BTC": {
                "spot": 42100.0,
                "atm_iv": 0.55,
                "options": [(0.6, 42000.0, 0.55), (1.0, 42000.0, 0.55)],
            }
        }
        books = {
            "yt_exp": _mk_book("yt_exp", 0.52, 0.54, now_ts),
            "nt_exp": _mk_book("nt_exp", 0.46, 0.48, now_ts),
            "yt_bar": _mk_book("yt_bar", 0.72, 0.75, now_ts),
            "nt_bar": _mk_book("nt_bar", 0.25, 0.28, now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Simulate BOTH T2C writing expiry digital on 7829893 AND T5G holding 7829893 open in shadow!
            arena._record_live_fair_prob("7829893", 0.10564, now_ts, "T2C_DERIBIT_IV_AND_MACRO_LADDERS")
            arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]["5G_7829893_YES"] = {
                "market_id": "7829893",
                "side": "YES",
                "entry_px": 0.70,
                "shares": 10.0,
                "notional_usd": 7.0,
            }
            arena._eval_t5g_barrier_reflection(
                crypto_markets=[m_exp, m_bar],
                deribit_snap=der_snap,
                books=books,
                now_ts=now_ts,
                allow_shadow_fallback=False,
            )
            arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7829893", fp_doc.get("markets_by_track", {}))
            tmap = fp_doc["markets_by_track"]["7829893"]
            self.assertIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", tmap)
            self.assertIn("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", tmap)
            # Touch barrier prob near spot=42100/strike=42000 must be >> T2C's 0.10564
            self.assertGreater(tmap["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["p_yes"], 0.65)

    def test_02_persist_live_fair_probs_retains_live_open_and_promoted_across_480s_cycle(self) -> None:
        now_ts = 1_797_350_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # 1) Unpromoted stale single-track entry >360s must STILL be pruned (test_pcl148 contract!)
            arena._record_live_fair_prob("M_UNPROM_STALE", 0.55, now_ts - 480.0, "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV")
            # 2) Promoted track entry at 480s (< 960s) survives across ~480s full cycles!
            arena._record_live_fair_prob("M_PROM_480S", 0.62, now_ts - 480.0, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
            # 3) Live open market on ANY track survives at 480s (< 960s)
            arena._record_live_fair_prob("M_LIVE_OPEN", 0.44, now_ts - 480.0, "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER")
            with (
                mock.patch.object(arena, "_active_promoted_live_tracks", return_value=frozenset({"T4C_MIDRANGE_DERIBIT_IV_SKEW"})),
                mock.patch.object(arena, "_load_live_open_and_quoted_market_and_token_ids", return_value=(frozenset({"M_LIVE_OPEN"}), frozenset(), ())),
            ):
                arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertNotIn("M_UNPROM_STALE", fp_doc["markets"])
            self.assertIn("M_PROM_480S", fp_doc["markets"])
            self.assertIn("M_LIVE_OPEN", fp_doc["markets"])

    def test_03_nasdaq_opra_uses_8_5s_timeout_and_respects_25s_cycle_budget(self) -> None:
        now_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        seen_timeouts = []
        seen_syms = []

        def _fake_http(url: str, timeout: float = 0.0, extra_headers: object = None) -> dict:
            seen_timeouts.append(float(timeout))
            sym = url.split("/quote/")[1].split("/")[0]
            seen_syms.append(sym)
            return {
                "data": {
                    "lastTrade": "$500.00",
                    "table": {
                        "rows": [
                            {
                                "expirygroup": "December 18, 2026",
                                "strike": "500.00",
                                "c_Bid": "4.00",
                                "c_Ask": "4.20",
                                "p_Bid": "3.80",
                                "p_Ask": "4.00",
                            },
                            {
                                "expirygroup": "December 18, 2026",
                                "strike": "510.00",
                                "c_Bid": "2.10",
                                "c_Ask": "2.30",
                                "p_Bid": "11.90",
                                "p_Ask": "12.10",
                            }
                        ]
                    },
                }
            }

        mono_vals = iter([100.0, 100.5, 107.0, 126.0])
        with (
            mock.patch.object(bsa, "_http_json", side_effect=_fake_http),
            mock.patch.object(bsa.time, "monotonic", side_effect=lambda: next(mono_vals)),
        ):
            res = bsa.fetch_nasdaq_opra_option_chains_snapshot(
                ["SPY", "QQQ", "NVDA"],
                now_ts,
                sleep_sec=0.0,
                max_total_sec=25.0,
            )
        self.assertEqual(seen_timeouts, [8.5, 8.5])
        self.assertEqual(seen_syms, ["SPY", "QQQ"])
        self.assertIn("SPY", res)
        self.assertIn("QQQ", res)
        self.assertNotIn("NVDA", res)

    def test_04_pure_lf_ledger_parity_and_permission_gate(self) -> None:
        self.assertIn("tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py", dpl.DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py", dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertTrue(any(p == "tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py" for p, _ in bpfc.HARVESTER_TEST_MODULES))
        for rel in (
            "scripts/barbell_shadow_arena.py",
            "tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r", raw, f"CR found in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(cfg)
        ok, errs = gate.inspect_candidate_diff(
            [
                "scripts/barbell_shadow_arena.py",
                "scripts/deploy_polymarket_live.py",
                "scripts/bundle_polymarket_full_codebase.py",
                "tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py",
                "POLICY_CHANGE_LEDGER.md",
                "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            ],
            "",
        )
        self.assertTrue(ok, f"PermissionGate failed: {errs}")


if __name__ == "__main__":
    unittest.main()
