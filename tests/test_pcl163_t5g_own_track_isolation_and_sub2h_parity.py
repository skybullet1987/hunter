#!/usr/bin/env python3
"""
PCL-163 — `T5G` Own-Track Isolation vs Uncalibrated `T2C` Veto, Held-Open Sub-2h/Sub-4.8h
Fair-Prob Continuity & `PCL-162` (`T15C`) Hygiene Regression Suite.

Verifies:
  1. Live replay (`mkt=7729927`, `T5G` `NO @ 0.4000`, `p_model=0.4317` vs uncalibrated `T2C`
     `p_no=0.3915`): `_check_institutional_oracle_disagreement_veto` returns `None`,
     `step_v14_graduated_tournament_orchestrator` admits `T5G` maker quote without
     `ORACLE_DISAGREE_VETO`, and `_extract_institutional_salvage_fair_prob` enforces strict
     `PCL-080` own-track isolation for `T5G`.
  2. Held live-open `T5G` barrier positions (`mid in _live_open_mids`) keep receiving fresh
     `PCL-155` `1m`-wick + `0.88x` weekend-decay `T5G` fair_probs in `barbell_live_fair_probs.json`
     even during `15:05–17:00 UTC` (`exp_rows` empty when `17:00 UTC` expiry `tte_d < 0.08d`)
     and down to `tte_d < 0.20d` (or `allow_shadow_fallback=False` fast refresh), while non-open
     barriers emit `0` signals and `0` fair_probs.
  3. Shared `_compute_t5g_wick_adjusted_touch_prob` helper matches `evaluate_t5g_barrier_vs_expiry_reflection_rv`
     wick calibration identically for `UP` and `DOWN` barriers, and `evaluate_t15c_isolated_nhl_sharp_maker`
     has strictly `1` AST definition in `src/directional_alpha/barbell_shadow_strategies.py`.
  4. Pure LF (`0` CRLF), byte-identical `POLICY_CHANGE_LEDGER.md` mirror, sequential `PCL-162` &
     `PCL-163` ledger entries (zero duplicate `PCL-161`), and `PermissionGate == (True, [])`.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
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
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    empirical_binance_1m_wick_multiplier,
    lognormal_barrier_hit_prob,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
import src.polymarket_research.graduated_tournament_live_executor as gtle  # noqa: E402
from tests.test_pcl104_t4g_map_pause_oracle_salvage_and_disagree_veto import (  # noqa: E402
    _mk_harvester,
)

TEST_REL = "tests/test_pcl163_t5g_own_track_isolation_and_sub2h_parity.py"


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_797_172_200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), sz), (round(max(0.001, bid - 0.01), 4), sz)],
        asks=[(round(ask, 4), sz), (round(min(0.999, ask + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL163T5gOwnTrackIsolationAndSub2hParity(unittest.TestCase):
    def test_01_live_replay_7729927_t5g_not_vetoed_by_uncalibrated_t2c(self) -> None:
        now_f = 1_797_170_909.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fp.json"
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "7729927": {
                            "p_yes": 0.6085,
                            "ts": now_f - 2.0,
                            "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                        }
                    },
                    "markets_by_track": {
                        "7729927": {
                            "T2C_DERIBIT_IV_AND_MACRO_LADDERS": {"p_yes": 0.6085, "ts": now_f - 2.0},
                            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV": {"p_yes": 0.56828, "ts": now_f - 2.0},
                        }
                    },
                }),
                encoding="utf-8",
            )
            cat = gtle._load_barbell_live_fair_probs_catalog(now_f, primary_path=fp)
            self.assertNotIn("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", gtle._INSTITUTIONAL_SALVAGE_ORACLE_FALLBACKS)
            self.assertIsNone(
                gtle._check_institutional_oracle_disagreement_veto(
                    cat,
                    market_id="7729927",
                    track_id="T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    side="NO",
                    limit_px=0.40,
                    p_side_model=0.43172,
                )
            )
            self.assertEqual(
                gtle._extract_institutional_salvage_fair_prob(
                    cat, "7729927", "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "NO"
                ),
                (None, False, ""),
            )

            hv, ex = _mk_harvester(now_f, td, t4g_map_live=False)
            hv.risk_config["riskless_boxes"]["barbell_graduated_tracks"] = [
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            ]
            hv.risk_config["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"] = [
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            ]
            hv.risk_config["riskless_boxes"]["barbell_enforce_maker_only_bucket2"] = True
            sig_7729927 = {
                "signal_id": "BB_T5G_7729927_NO_1",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "sub_engine": "BARRIER_EXPIRY_REFLECTION_BELLY_MAKER",
                "market_id": "7729927",
                "condition_id": "0x" + "7" * 64,
                "event_id": "1520953",
                "cluster_id": "REFL:ETH:2026-12-13",
                "factor_key": "REFL:ETH:2026-12-13",
                "question": "Will Ethereum reach $1,500 December 7-13?",
                "side": "NO",
                "token_id": "TOK_7729927_NO",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.40,
                "p_side_model": 0.43172,
                "edge_bps": 317.2,
                "tte_days": 0.55,
                "end_ts": now_f + 47_520.0,
                "emitted_ts": now_f - 2.0,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "suggested_notional_usd": 7.5,
                "_override_book": {
                    "bids": [{"price": "0.39", "size": "100"}],
                    "asks": [{"price": "0.41", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            res = gtle.step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now_f,
                signals_override=[sig_7729927],
                fair_probs_path=fp,
                meta_fetcher=lambda _m: None,
            )
            self.assertFalse(any(a.get("action") == "ORACLE_DISAGREE_VETO" for a in res["actions"]), res["actions"])
            self.assertEqual(len(ex.entry_posts), 1)
            self.assertEqual(ex.entry_posts[0][1]["market_id"], "7729927")

    def test_02_open_t5g_fair_prob_continuity_during_sub2h_and_sub4_8h_gap(self) -> None:
        # 2026-12-13 15:30 UTC (Sunday): same-day 17:00 UTC expiry is 0.0625d (< 0.08d -> exp_rows empty!)
        now_ts = 1_797_175_800.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_open = {
                "id": "7729927",
                "question": "Will Ethereum reach $1,500 December 7-13?",
                "endDate": "2026-12-14T05:00:00Z",  # 13.5h = 0.5625d
                "clobTokenIds": json.dumps(["tok_open_y", "tok_open_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "volumeNum": 50_000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "_event_id": "1520953",
            }
            m_sub48_open = {
                "id": "7729928",
                "question": "Will Ethereum reach $1,450 on December 13?",
                "endDate": "2026-12-13T18:00:00Z",  # 2.5h = 0.104d (< 0.20d!)
                "clobTokenIds": json.dumps(["tok_s48_y", "tok_s48_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "volumeNum": 30_000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "_event_id": "1553097",
            }
            m_non_open = {
                "id": "7729929",
                "question": "Will Ethereum reach $1,550 December 7-13?",
                "endDate": "2026-12-14T05:00:00Z",
                "clobTokenIds": json.dumps(["tok_non_y", "tok_non_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "volumeNum": 40_000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "_event_id": "1520953",
            }
            der_snap = {
                "ETH": {
                    "spot": 1350.0,
                    "atm_iv": 0.65,
                    "options": [(0.5, 1450.0, 0.65), (0.6, 1500.0, 0.65), (1.0, 1550.0, 0.65)],
                }
            }
            books = {
                "tok_open_y": _bk("tok_open_y", 0.56, 0.59, ts=now_ts),
                "tok_open_n": _bk("tok_open_n", 0.41, 0.44, ts=now_ts),
                "tok_non_y": _bk("tok_non_y", 0.35, 0.38, ts=now_ts),
                "tok_non_n": _bk("tok_non_n", 0.62, 0.65, ts=now_ts),
            }
            with mock.patch.object(
                arena,
                "_load_live_open_market_and_token_ids",
                return_value=({"7729927", "7729928"}, {"tok_open_y", "tok_open_n", "tok_s48_y", "tok_s48_n"}),
            ):
                arena._eval_t5g_barrier_reflection(
                    crypto_markets=[m_open, m_sub48_open, m_non_open],
                    deribit_snap=der_snap,
                    books=books,
                    now_ts=now_ts,
                    allow_shadow_fallback=False,
                )
            arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7729927", fp_doc["markets"])
            self.assertEqual(fp_doc["markets"]["7729927"]["track_id"], "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
            # Also verified even when CLOB books temporarily dropped & tte_d < 0.20d for held open position!
            self.assertIn("7729928", fp_doc["markets"])
            self.assertEqual(fp_doc["markets"]["7729928"]["track_id"], "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
            # Non-open barrier must NOT emit fair_probs or new signals when exp_rows is empty
            self.assertNotIn("7729929", fp_doc["markets"])
            self.assertEqual(len(arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["resting_quotes"]), 0)

    def test_03_shared_wick_helper_parity_and_single_t15c_ast_def(self) -> None:
        for direction, spot, strike, tte_d, iv_eff in (
            ("UP", 1350.0, 1500.0, 0.56, 0.65 * 0.88),
            ("DOWN", 48000.0, 44000.0, 2.80, 0.55),
        ):
            p_hit_h, m_eff_h = bsa._compute_t5g_wick_adjusted_touch_prob(
                spot=spot, strike=strike, iv_eff=iv_eff, tte_bar_d=tte_d, direction=direction
            )
            p_raw = lognormal_barrier_hit_prob(
                spot=spot, strike=strike, iv_annual=iv_eff, tte_days=tte_d,
                direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
            )
            import math
            sig_rt = max(1e-6, iv_eff * math.sqrt(max(1e-5, tte_d / 365.0)))
            z_v = abs(math.log(strike / spot)) / sig_rt
            m_emp = empirical_binance_1m_wick_multiplier(z_v, direction)
            w_t = 1.0 if tte_d <= 2.0 else math.sqrt(2.0 / tte_d)
            m_exp = 1.0 + w_t * (m_emp - 1.0)
            p_exp = p_raw * m_exp if m_exp >= 1.0 else p_raw * (1.0 - 0.30 * (1.0 - m_exp))
            self.assertAlmostEqual(m_eff_h, m_exp, places=9)
            self.assertAlmostEqual(p_hit_h, max(0.001, min(0.999, p_exp)), places=9)

        bss_src = (REPO_ROOT / "src" / "directional_alpha" / "barbell_shadow_strategies.py").read_text(encoding="utf-8")
        tree = ast.parse(bss_src)
        t15c_defs = [
            n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "evaluate_t15c_isolated_nhl_sharp_maker"
        ]
        self.assertEqual(len(t15c_defs), 1)

    def test_04_ledger_uniqueness_pure_lf_manifest_and_permission_gate(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)
        root_b = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        mir_b = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_b, mir_b)
        self.assertNotIn(b"\r\n", root_b)
        txt = root_b.decode("utf-8")
        self.assertEqual(len(re.findall(r"^### `PCL-161`(?:\s|$)", txt, flags=re.MULTILINE)), 1)
        self.assertEqual(len(re.findall(r"^### `PCL-162`(?:\s|$)", txt, flags=re.MULTILINE)), 1)
        self.assertEqual(len(re.findall(r"^### `PCL-163`(?:\s|$)", txt, flags=re.MULTILINE)), 1)

        touched = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        gate = PermissionGate()
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            ok, viol = gate.inspect_candidate_diff([rel], raw.decode("utf-8"))
            self.assertTrue(ok, f"PermissionGate rejected {rel}: {viol}")
            self.assertEqual(viol, [])


if __name__ == "__main__":
    unittest.main()
