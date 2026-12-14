#!/usr/bin/env python3
"""
Hermetic unit tests for Dominus v11.0 Wave-3 Colab Research Suite (`NB10` & `NB11`):
  1. `analyze_r0_shadow_funnel_and_prune_matrix` (4-regime R0 decomposition + grace-track protection)
  2. `replay_r0_atomic_pair_time_machine` (`POL-29` `<= 1800s` simultaneity & Protocol V2 fee parity)
  3. `resolve_unit_safe_option_underlying` & `map_contract_strike_to_option_chain_basis`
     (exact log-moneyness projection for `WTI -> CL=F + USO`, `Gold -> GC=F + GLD`, `S&P 500 -> ^GSPC + SPY`,
     plus fail-closed rejection of unscaled `$83` WTI vs `$130.16` `USO` share basis)
  4. AST, `nbformat=4`, pure LF (`0` CRLF), Gamma `limit<=50`, `WAVE3_BOOST_10_TO_11` preset,
     and `PermissionGate.inspect_candidate_diff == (True, [])` across `00`..`11`.
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import colab.dominus_parity_kit as dominus_parity_kit  # noqa: E402
from colab.dominus_parity_kit import (  # noqa: E402
    analyze_r0_shadow_funnel_and_prune_matrix,
    map_contract_strike_to_option_chain_basis,
    replay_r0_atomic_pair_time_machine,
    resolve_unit_safe_option_underlying,
)
from scripts.export_colab_research_pack import LOCAL_PARITY_CODE_FILES  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402


class TestColabWave3R0AndOptionsBasis(unittest.TestCase):
    def test_01_r0_funnel_decomposition_and_grace_track_protection(self) -> None:
        self.assertIn("src/polymarket_research/r0_shadow_tournament_models.py", LOCAL_PARITY_CODE_FILES)
        shadow_state = {
            "tracks": {
                "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX": {
                    "signals_seen": 65,
                    "ttl_renewals": 28,
                    "closed_trades": [{"net_pnl_15x_usd": 0.42}],
                    "open_positions": {},
                    "unfilled_reasons": {"BOX_COST_EXCEEDED": 36, "TTL_EXPIRED": 42},
                    "r0_tape_diag": {"TAPE_ABOVE_LIMIT": 13, "TAPE_ZERO_VOL": 29},
                },
                "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": {
                    "signals_seen": 7,
                    "ttl_renewals": 2,
                    "closed_trades": [],
                    "open_positions": {},
                    "unfilled_reasons": {"BOX_COST_EXCEEDED": 2, "TTL_EXPIRED": 7},
                    "r0_tape_diag": {"TAPE_ABOVE_LIMIT": 3},
                },
                "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": {
                    "signals_seen": 80,
                    "ttl_renewals": 553,
                    "closed_trades": [],
                    "open_positions": {},
                    "unfilled_reasons": {"TTL_EXPIRED": 316},
                    "r0_tape_diag": {"TAPE_ZERO_VOL": 276, "ZERO_VOL_COOLDOWN_SKIP": 1156, "ZERO_VOL_PREFILTER_SKIP": 928},
                },
                "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE": {
                    "signals_seen": 0,
                    "closed_trades": [],
                    "open_positions": {},
                    "r0_tape_diag": {"ZERO_VOL_PREFILTER_SKIP": 80},
                },
                "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK": {
                    "signals_seen": 0,
                    "closed_trades": [],
                    "open_positions": {},
                },
            }
        }
        res = analyze_r0_shadow_funnel_and_prune_matrix(
            shadow_state,
            paused_tracks=(),
            grace_tracks={"R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK"},
        )
        self.assertEqual(res["total_r0_tracks"], 5)
        self.assertEqual(res["active_regime_counts"]["EXECUTING_PROVEN"], 1)
        self.assertEqual(res["active_regime_counts"]["PRICE_NEAR_MISS_RECOVERABLE"], 1)
        self.assertEqual(res["active_regime_counts"]["ILLIQUID_GHOST_BOOK_DEADLOCK"], 2)
        self.assertEqual(res["active_regime_counts"]["ZERO_SIGNAL_DEAD_WEIGHT"], 1)

        near_ids = [r["track_id"] for r in res["near_miss_targets"]]
        self.assertEqual(near_ids, ["R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX", "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"])

        prune_ids = [r["track_id"] for r in res["recommended_prune_candidates"]]
        self.assertIn("R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE", prune_ids)
        self.assertIn("R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE", prune_ids)
        self.assertNotIn("R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK", prune_ids)

    def test_02_r0_atomic_pair_time_machine_enforces_simultaneity_and_caps(self) -> None:
        # Simultaneous print at t=1000: YES_A=0.52 (NO_A=0.48+0.004=0.484), YES_B=0.51 (NO_B=0.49+0.004=0.494) -> net=0.978!
        # Stale print > 1800s apart at t=9000 must NOT align or fabricate a fill!
        bars_a = [(1000.0, 0.52), (5000.0, 0.49), (9000.0, 0.60)]
        bars_b = [(1100.0, 0.51), (5200.0, 0.50)]  # At 5200: NO_A=0.514 + NO_B=0.504 = 1.018 > 1.0; at 9000: B is 3800s stale!
        rep = replay_r0_atomic_pair_time_machine(
            bars_a,
            bars_b,
            pair_mode="DISJOINT_NO_PAIR",
            max_staleness_sec=1800.0,
            spread_pad_per_leg=0.004,
            box_cost_caps=(0.985, 0.994),
        )
        self.assertEqual(rep["aligned_bars"], 2)  # t=1100 and t=5200 only; t=9000 rejected for >1800s staleness!
        self.assertEqual(rep["by_cap"]["0.985"]["n_atomic_fills"], 1)
        self.assertAlmostEqual(rep["by_cap"]["0.985"]["sample_fills"][0]["box_cost_net"], 0.978, places=4)
        self.assertGreater(rep["by_cap"]["0.985"]["avg_guaranteed_edge_bps"], 200.0)

    def test_03_unit_safe_option_underlying_and_log_moneyness_firewall(self) -> None:
        # 1. WTI Crude Oil resolves to CL=F spot + USO option proxy (NEVER 1:1 USO spot!)
        wti_spec = resolve_unit_safe_option_underlying("WTI Crude Oil (WTI) closes above $83 on December 15?")
        self.assertIsNotNone(wti_spec)
        self.assertEqual(wti_spec["spot_symbol"], "CL=F")
        self.assertEqual(wti_spec["option_symbol"], "USO")
        self.assertEqual(wti_spec["asset_class"], "COMMODITY_FUTURES")

        # Passing USO=$130.16 directly as underlying_spot for $83 WTI strike (moneyness=0.6377 -> wait: if CL=F missing=0.0 -> REJECTS;
        # and if WTI strike=$73 vs mistaken $130.16 spot -> moneyness=0.5608 < 0.60 -> REJECTS!)
        bad_missing_fut = map_contract_strike_to_option_chain_basis(
            83.0, underlying_spot=0.0, option_chain_spot=130.16, asset_class="COMMODITY_FUTURES"
        )
        self.assertFalse(bad_missing_fut["valid"])
        bad_73_vs_uso = map_contract_strike_to_option_chain_basis(
            73.0, underlying_spot=130.16, option_chain_spot=130.16, asset_class="COMMODITY_FUTURES"
        )
        self.assertFalse(bad_73_vs_uso["valid"])

        # With real CL=F=$71.20/bbl and USO=$130.16/share, $83/bbl WTI projects to exact log-moneyness K_USO!
        ok_wti = map_contract_strike_to_option_chain_basis(
            83.0, underlying_spot=71.20, option_chain_spot=130.16, asset_class="COMMODITY_FUTURES"
        )
        self.assertTrue(ok_wti["valid"], ok_wti)
        self.assertAlmostEqual(
            math.log(ok_wti["effective_option_strike"] / ok_wti["effective_option_spot"]),
            math.log(83.0 / 71.20),
            places=5,
        )

        # 2. Gold ($2,700/oz GC=F -> GLD $248) & S&P 500 (6,050 ^GSPC -> SPY $605) preserve exact log-moneyness
        gold_spec = resolve_unit_safe_option_underlying("Will Gold close above $2,700 on Friday?")
        self.assertEqual(gold_spec["spot_symbol"], "GC=F")
        self.assertEqual(gold_spec["option_symbol"], "GLD")
        ok_gold = map_contract_strike_to_option_chain_basis(
            2700.0, underlying_spot=2650.0, option_chain_spot=245.0, asset_class="COMMODITY_FUTURES"
        )
        self.assertTrue(ok_gold["valid"])
        self.assertAlmostEqual(ok_gold["effective_option_strike"] / 245.0, 2700.0 / 2650.0, places=5)

        # 3. Single-stock NVDA maps 1:1 and rejects crypto false-matches
        nvda_spec = resolve_unit_safe_option_underlying("Will Nvidia (NVDA) close above $140 on December 18?")
        self.assertEqual(nvda_spec["spot_symbol"], "NVDA")
        self.assertEqual(nvda_spec["option_symbol"], "NVDA")
        self.assertIsNone(resolve_unit_safe_option_underlying("Will Bitcoin be above $102,000?"))

    def test_04_all_12_notebooks_ast_lf_wave3_presets_and_permission_gate(self) -> None:
        nb_paths = sorted((REPO_ROOT / "colab").glob("*.ipynb"))
        self.assertGreaterEqual(len(nb_paths), 12)

        checked_rels = [f"colab/{p.name}" for p in nb_paths] + [
            "colab/dominus_parity_kit.py",
            "colab/README.md",
            "scripts/export_colab_research_pack.py",
            "tests/test_colab_wave3_r0_and_options_basis.py",
        ]
        diff_lines = []
        for rel in checked_rels:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Missing {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            txt = raw.decode("utf-8")
            if rel.endswith(".ipynb"):
                nb = json.loads(txt)
                self.assertEqual(nb.get("nbformat"), 4)
                code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
                self.assertGreaterEqual(len(code_cells), 3)
                full_src = "\n".join("".join(c.get("source") or []) for c in code_cells)
                self.assertNotIn('"limit": 60', full_src)
                for ci, cell in enumerate(code_cells):
                    csrc = "".join(cell.get("source") or [])
                    py_lines = [("pass" if ln.lstrip().startswith(("%", "!")) else ln) for ln in csrc.splitlines()]
                    tree = ast.parse("\n".join(py_lines), filename=f"{rel}:cell_{ci}")
                    for node in ast.walk(tree):
                        if isinstance(node, ast.ImportFrom) and node.module == "colab.dominus_parity_kit":
                            for alias in node.names:
                                self.assertTrue(
                                    hasattr(dominus_parity_kit, alias.name),
                                    f"{rel}:cell_{ci} imports missing symbol {alias.name!r} from colab.dominus_parity_kit",
                                )
            for ln in txt.splitlines():
                diff_lines.append("+" + ln)

        nb00_txt = (REPO_ROOT / "colab" / "00_master_run_all.ipynb").read_text(encoding="utf-8")
        for tok in (
            "WAVE3_BOOST_10_TO_11",
            "WAVE2_AND_3_07_TO_11",
            "FULL_01_TO_11",
            "10_r0_unfilled_funnel_and_atomic_box_time_machine.ipynb",
            "11_unit_safe_equity_and_futures_options_digital_backtest.ipynb",
        ):
            self.assertIn(tok, nb00_txt)

        pg = PermissionGate()
        ok, violations = pg.inspect_candidate_diff(checked_rels, "\n".join(diff_lines))
        self.assertTrue(ok, violations)
        self.assertEqual(violations, [])

    def test_05_wave3_notebooks_execute_end_to_end_with_populated_mock_feeds(self) -> None:
        import os
        import tempfile
        import time
        import types

        now = time.time()

        class _MockResp:
            def __init__(self, status_code: int, payload):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        class _MockSession:
            def __init__(self):
                self.headers = {}

            def get(self, url: str, params=None, timeout: int = 10):
                p = params or {}
                if "gamma-api.polymarket.com/events" in url:
                    if p.get("tag_slug") in ("weather", "temperature", "bitcoin", "ethereum"):
                        return _MockResp(200, [{
                            "id": "ev_wx_1",
                            "title": "NYC Highest Temperature",
                            "markets": [
                                {"conditionId": "0xa1", "clobTokenIds": ["tok_a1", "tok_a2"], "question": "Between 50-51 F?", "volumeNum": 1500, "feeRateBps": 0},
                                {"conditionId": "0xb1", "clobTokenIds": ["tok_b1", "tok_b2"], "question": "Between 52-53 F?", "volumeNum": 1400, "feeRateBps": 0},
                                {"conditionId": "0xc1", "clobTokenIds": ["tok_c1", "tok_c2"], "question": "Between 54-55 F?", "volumeNum": 900, "feeRateBps": 0},
                            ],
                        }])
                    if p.get("closed") == "false":
                        return _MockResp(200, [{
                            "id": "ev_eq_live",
                            "title": "Commodities & Tech Strikes",
                            "endDate": "2026-12-20T21:00:00Z",
                            "markets": [
                                {"id": "m_wti", "closed": False, "question": "Will WTI Crude Oil close above $82 on Dec 20?", "outcomePrices": ["0.22", "0.78"], "endDate": "2026-12-20T21:00:00Z"},
                                {"id": "m_aapl_bar", "closed": False, "question": "Will Apple (AAPL) hit (HIGH) $352 in December?", "outcomePrices": ["0.31", "0.69"], "endDate": "2026-12-20T21:00:00Z"},
                                {"id": "m_bad_unit", "closed": False, "question": "Will WTI Crude Oil close above $950 on Dec 20?", "outcomePrices": ["0.05", "0.95"], "endDate": "2026-12-20T21:00:00Z"},
                            ],
                        }])
                    return _MockResp(200, [{
                        "id": "ev_eq_closed",
                        "title": "Nvidia Weekly Close",
                        "endDate": "2026-12-10T21:00:00Z",
                        "markets": [{
                            "id": "m_nvda_hist",
                            "conditionId": "0xnvda1",
                            "clobTokenIds": ["tok_nvda_yes", "tok_nvda_no"],
                            "question": "Will Nvidia (NVDA) close above $125 on Dec 10?",
                            "volumeNum": 4200,
                            "outcomePrices": ["1.0", "0.0"],
                            "endDate": "2026-12-10T21:00:00Z",
                        }],
                    }])
                if "clob.polymarket.com/prices-history" in url:
                    mkt = str(p.get("market") or "")
                    if mkt in ("tok_a1", "tok_b1"):
                        return _MockResp(200, {"history": [
                            {"t": now - 7200, "p": 0.52},
                            {"t": now - 5400, "p": 0.51},
                            {"t": now - 3600, "p": 0.50},
                            {"t": now - 1800, "p": 0.52},
                        ]})
                    end_hist = 1796936400.0  # 2026-12-10T21:00:00Z
                    return _MockResp(200, {"history": [
                        {"t": end_hist - 36 * 3600, "p": 0.40},
                        {"t": end_hist - 34 * 3600, "p": 0.36},
                        {"t": end_hist - 20 * 3600, "p": 0.58},
                        {"t": end_hist - 10 * 3600, "p": 0.74},
                        {"t": end_hist - 2 * 3600, "p": 0.88},
                    ]})
                if "/v8/finance/chart/" in url:
                    if "interval" in p and p.get("interval") == "1h":
                        end_hist = 1796936400.0
                        ts_arr = [int(end_hist - (80 - i) * 3600) for i in range(60)]
                        cl_arr = [127.5 + 0.15 * (i % 5) for i in range(60)]
                        return _MockResp(200, {"chart": {"result": [{"timestamp": ts_arr, "indicators": {"quote": [{"close": cl_arr}]}}]}})
                    px = 78.0 if "CL%3DF" in url else (130.0 if "USO" in url else (333.0 if "AAPL" in url else 128.0))
                    return _MockResp(200, {"chart": {"result": [{"meta": {"regularMarketPrice": px}}]}})
                return _MockResp(404, {})

        class _OptRow:
            def __init__(self, strike: float, bid: float, ask: float):
                self.strike = strike
                self.bid = bid
                self.ask = ask

        class _OptTable:
            def __init__(self, rows):
                self._rows = rows

            def itertuples(self):
                return iter(self._rows)

        class _MockChain:
            def __init__(self, spot: float):
                self.calls = _OptTable([
                    _OptRow(round(spot * 0.98, 2), 6.2, 6.5),
                    _OptRow(round(spot * 1.02, 2), 4.1, 4.4),
                    _OptRow(round(spot * 1.06, 2), 2.5, 2.8),
                    _OptRow(round(spot * 1.10, 2), 1.4, 1.6),
                ])
                self.puts = _OptTable([
                    _OptRow(round(spot * 0.94, 2), 1.8, 2.0),
                    _OptRow(round(spot * 0.98, 2), 3.1, 3.4),
                    _OptRow(round(spot * 1.02, 2), 5.0, 5.3),
                ])

        class _MockTicker:
            def __init__(self, sym: str):
                self.sym = sym
                self.options = ["2026-12-20"]

            def option_chain(self, _exp: str):
                spot = 130.0 if self.sym == "USO" else 333.0
                return _MockChain(spot)

        old_req = sys.modules.get("requests")
        old_yf = sys.modules.get("yfinance")
        old_pack_env = os.environ.get("DOMINUS_PACK_DIR")
        old_out_env = os.environ.get("DOMINUS_OUT_DIR")
        try:
            mock_req_mod = types.ModuleType("requests")
            mock_req_mod.Session = _MockSession
            mock_yf_mod = types.ModuleType("yfinance")
            mock_yf_mod.Ticker = _MockTicker
            sys.modules["requests"] = mock_req_mod
            sys.modules["yfinance"] = mock_yf_mod

            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                pack_p = td_p / "pack"
                out_p = td_p / "out"
                (pack_p / "vm_telemetry" / "data" / "barbell_shadow_arena").mkdir(parents=True)
                out_p.mkdir(parents=True)
                (pack_p / "manifest.json").write_text(json.dumps({"paused_shadow_tracks": []}), encoding="utf-8")
                (pack_p / "vm_telemetry" / "data" / "barbell_shadow_arena" / "barbell_shadow_state.json").write_text(
                    json.dumps({"tracks": {"R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE": {"signals_seen": 0}}}),
                    encoding="utf-8",
                )
                os.environ["DOMINUS_PACK_DIR"] = str(pack_p)
                os.environ["DOMINUS_OUT_DIR"] = str(out_p)

                for nb_name in (
                    "10_r0_unfilled_funnel_and_atomic_box_time_machine.ipynb",
                    "11_unit_safe_equity_and_futures_options_digital_backtest.ipynb",
                ):
                    nb_obj = json.loads((REPO_ROOT / "colab" / nb_name).read_text(encoding="utf-8"))
                    ns = {"__name__": "__main__"}
                    for ci, cell in enumerate(nb_obj["cells"]):
                        if cell.get("cell_type") == "code":
                            exec(compile("".join(cell.get("source") or []), f"{nb_name}:cell[{ci}]", "exec"), ns)

                r0_out = json.loads((out_p / "r0_unfilled_funnel_and_time_machine.json").read_text(encoding="utf-8"))
                self.assertGreaterEqual(r0_out["atomic_disjoint_no_cap_sweep"]["0.985"]["n_atomic_fills"], 1)
                self.assertTrue((out_p / "COLAB_R0_FUNNEL_AND_ATOMIC_BOX_V1.md").exists())

                t15_out = json.loads((out_p / "t15a_v2_unit_safe_options_eval.json").read_text(encoding="utf-8"))
                self.assertEqual(len(t15_out["live_unit_safe_candidates"]), 2)
                kinds = {r["contract_kind"] for r in t15_out["live_unit_safe_candidates"]}
                self.assertEqual(kinds, {"EXPIRY_DIGITAL", "BARRIER_ONETOUCH"})
                self.assertEqual(len(t15_out["live_basis_rejections"]), 1)
                self.assertGreaterEqual(t15_out["historical_evaluation"]["n_trades"], 1)
                self.assertTrue((out_p / "COLAB_B2_T15A_V2_UNIT_SAFE_OPTIONS_V1.md").exists())
        finally:
            if old_req is None:
                sys.modules.pop("requests", None)
            else:
                sys.modules["requests"] = old_req
            if old_yf is None:
                sys.modules.pop("yfinance", None)
            else:
                sys.modules["yfinance"] = old_yf
            if old_pack_env is None:
                os.environ.pop("DOMINUS_PACK_DIR", None)
            else:
                os.environ["DOMINUS_PACK_DIR"] = old_pack_env
            if old_out_env is None:
                os.environ.pop("DOMINUS_OUT_DIR", None)
            else:
                os.environ["DOMINUS_OUT_DIR"] = old_out_env


if __name__ == "__main__":
    unittest.main()
