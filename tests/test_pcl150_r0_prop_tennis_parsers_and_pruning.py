"""
PCL-150 Daily Tournament Master Fixes, Parity Guards & 2-vCPU Shadow Pruning:
  1. `R0_35` deterministic `Yes`/`No` half-hook `O/U` prop ladder parser (`style="OU_YN"`),
     strictly isolated from `"OU"` (`Over`/`Under`) and `"PLUS"` (`N+`) and rejecting bare `Under`.
  2. `R0_33` deterministic Gamma line-suffixed `tennis_set_totals` (`["Over 2.5", "Under 2.5"]`,
     `["Over 3.5", "Under 3.5"]`) parser unlocking `TENNIS_BO3_SWEEP_DISJOINT_O25` / `O35` and Bo5 guard.
  3. `_route_r0_candidate` Leg-1 `UNWIND_DEPTH_THIN_SKIP` precheck (parity with PCL-148 live precheck).
  4. `PAUSED_PCL150_SHADOW_TRACKS` (`T2E`, `T8D`, `T11G`) synced (`63` paused / `39` active of `102`,
     `dsr_n_trials=102`) with `T8D` `fair_prob_only=True` oracle retention for held live positions.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot, TRACK_IDS  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    _is_over_under_outcomes,
    evaluate_r0_33_tennis_set_dominance_boxes,
    evaluate_r0_35_player_prop_monotonicity_boxes,
)

TEST_REL = "tests/test_pcl150_r0_prop_tennis_parsers_and_pruning.py"
PRUNED_PCL150 = frozenset({
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
})


def _bk(tok: str, bids: list[tuple[float, float]], asks: list[tuple[float, float]], ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=bids, asks=asks, ts=ts)


class TestPCL150R0PropTennisParsersAndPruning(unittest.TestCase):
    def test_01_paused_pcl150_sync_dsr_honesty_and_manifest_registration(self) -> None:
        self.assertEqual(bsa.PAUSED_PCL150_SHADOW_TRACKS, PRUNED_PCL150)
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in PRUNED_PCL150:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertIn(f'"{tid}"', ebg_src)
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

    def test_02_r0_35_gamma_yes_no_ou_ladders_isolated_and_bare_under_rejected(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = "2027-01-19T02:00:00Z"
        end_iso = "2027-01-19T06:00:00Z"
        mkts = [
            {
                "id": "m_reb_95",
                "conditionId": "c_reb_95",
                "_event_id": "ev_den",
                "_league_hint": "NBA",
                "sportsMarketType": "rebounds",
                "question": "Nikola Jokic: Rebounds O/U 9.5",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_95", "n_95"]',
                "gameStartTime": gs_iso,
                "endDate": end_iso,
                "volume24hr": 8500.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "m_reb_115",
                "conditionId": "c_reb_115",
                "_event_id": "ev_den",
                "_league_hint": "NBA",
                "sportsMarketType": "rebounds",
                "question": "Nikola Jokic: Rebounds O/U 11.5",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_115", "n_115"]',
                "gameStartTime": gs_iso,
                "endDate": end_iso,
                "volume24hr": 7400.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "m_reb_135_ou",
                "conditionId": "c_reb_135_ou",
                "_event_id": "ev_den",
                "_league_hint": "NBA",
                "sportsMarketType": "rebounds",
                "question": "Nikola Jokic: Rebounds O/U 13.5",
                "outcomes": '["Over", "Under"]',
                "clobTokenIds": '["y_135", "n_135"]',
                "gameStartTime": gs_iso,
                "endDate": end_iso,
                "volume24hr": 6200.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "m_reb_under_bad",
                "conditionId": "c_reb_under_bad",
                "_event_id": "ev_den",
                "_league_hint": "NBA",
                "sportsMarketType": "rebounds",
                "question": "Will Nikola Jokic finish Under 7.5 rebounds?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["y_u75", "n_u75"]',
                "gameStartTime": gs_iso,
                "endDate": end_iso,
                "volume24hr": 5000.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
        ]
        books = {
            "y_95": _bk("y_95", [(0.51, 200.0)], [(0.55, 200.0)], ts=now_ts),
            "n_95": _bk("n_95", [(0.45, 200.0)], [(0.49, 200.0)], ts=now_ts),
            "y_115": _bk("y_115", [(0.56, 200.0)], [(0.60, 200.0)], ts=now_ts),
            "n_115": _bk("n_115", [(0.40, 200.0)], [(0.43, 200.0)], ts=now_ts),
            "y_135": _bk("y_135", [(0.25, 200.0)], [(0.30, 200.0)], ts=now_ts),
            "n_135": _bk("n_135", [(0.70, 200.0)], [(0.75, 200.0)], ts=now_ts),
            "y_u75": _bk("y_u75", [(0.10, 200.0)], [(0.12, 200.0)], ts=now_ts),
            "n_u75": _bk("n_u75", [(0.88, 200.0)], [(0.90, 200.0)], ts=now_ts),
        }
        cands = evaluate_r0_35_player_prop_monotonicity_boxes(
            mkts,
            books,
            now_ts=now_ts,
            parse_prop_fn=bsa.parse_pm_player_prop_question,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["track_id"], "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX")
        self.assertTrue(str(cands[0]["sub_engine"]).startswith("PROP_LADDER_OU_YN_REB"))
        self.assertEqual(cands[0]["line_lo"], 9.5)
        self.assertEqual(cands[0]["line_hi"], 11.5)

    def test_03_r0_33_tennis_set_totals_over_x5_and_bo5_detection(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = "2027-01-19T02:00:00Z"
        end_iso = "2027-01-19T06:00:00Z"
        self.assertTrue(_is_over_under_outcomes(["Over", "Under"]))
        self.assertTrue(_is_over_under_outcomes(["Over 2.5", "Under 2.5"]))
        self.assertFalse(_is_over_under_outcomes(["Overall", "Under 2.5"]))

        ev_bo3 = {
            "id": "ev_ten_bo3",
            "title": "Copenhagen: Arthur Cazaux vs Buvaysar Gadamauri",
            "gameStartTime": gs_iso,
            "markets": [
                {
                    "id": "m_hc15",
                    "conditionId": "c_hc15",
                    "sportsMarketType": "tennis_set_handicap",
                    "question": "Set Handicap: Arthur Cazaux (-1.5) vs Buvaysar Gadamauri (+1.5)",
                    "outcomes": '["Arthur Cazaux", "Buvaysar Gadamauri"]',
                    "clobTokenIds": '["y_hc", "n_hc"]',
                    "gameStartTime": gs_iso,
                    "endDate": end_iso,
                    "volume24hr": 4500.0,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
                {
                    "id": "m_tot25",
                    "conditionId": "c_tot25",
                    "sportsMarketType": "tennis_set_totals",
                    "question": "Arthur Cazaux vs. Buvaysar Gadamauri: Total Sets O/U 2.5",
                    "outcomes": '["Over 2.5", "Under 2.5"]',
                    "clobTokenIds": '["y_o25", "n_o25"]',
                    "gameStartTime": gs_iso,
                    "endDate": end_iso,
                    "volume24hr": 4100.0,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
            ],
        }
        books_bo3 = {
            "y_hc": _bk("y_hc", [(0.41, 200.0)], [(0.45, 200.0)], ts=now_ts),
            "n_hc": _bk("n_hc", [(0.55, 200.0)], [(0.59, 200.0)], ts=now_ts),
            "y_o25": _bk("y_o25", [(0.61, 200.0)], [(0.65, 200.0)], ts=now_ts),
            "n_o25": _bk("n_o25", [(0.35, 200.0)], [(0.38, 200.0)], ts=now_ts),
        }
        cands_bo3 = evaluate_r0_33_tennis_set_dominance_boxes(
            [ev_bo3],
            books_bo3,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        self.assertEqual(len(cands_bo3), 1)
        self.assertEqual(cands_bo3[0]["sub_engine"], "TENNIS_BO3_SWEEP_DISJOINT_O25")

        # Bo5 event marked implicitly via `Over 3.5` + `(-1.5)` MUST NOT emit Bo3 `O25`, and emits `O35` with `(-2.5)`.
        ev_bo5 = {
            "id": "ev_ten_bo5",
            "title": "Next Gen Finals: Martin Landaluce vs Rei Sakamoto",
            "gameStartTime": gs_iso,
            "markets": [
                ev_bo3["markets"][0] | {
                    "id": "m_hc15_5",
                    "conditionId": "c_hc15_5",
                    "question": "Set Handicap: Martin Landaluce (-1.5) vs Rei Sakamoto (+1.5)",
                    "outcomes": '["Martin Landaluce", "Rei Sakamoto"]',
                },
                {
                    "id": "m_hc25_5",
                    "conditionId": "c_hc25_5",
                    "sportsMarketType": "tennis_set_handicap",
                    "question": "Set Handicap: Martin Landaluce (-2.5) vs Rei Sakamoto (+2.5)",
                    "outcomes": '["Martin Landaluce", "Rei Sakamoto"]',
                    "clobTokenIds": '["y_hc25", "n_hc25"]',
                    "gameStartTime": gs_iso,
                    "endDate": end_iso,
                    "volume24hr": 4500.0,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
                {
                    "id": "m_tot35",
                    "conditionId": "c_tot35",
                    "sportsMarketType": "tennis_set_totals",
                    "question": "Martin Landaluce vs. Rei Sakamoto: Total Sets O/U 3.5",
                    "outcomes": '["Over 3.5", "Under 3.5"]',
                    "clobTokenIds": '["y_o35", "n_o35"]',
                    "gameStartTime": gs_iso,
                    "endDate": end_iso,
                    "volume24hr": 4100.0,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                },
            ],
        }
        books_bo5 = dict(books_bo3)
        books_bo5["y_hc25"] = _bk("y_hc25", [(0.34, 200.0)], [(0.38, 200.0)], ts=now_ts)
        books_bo5["n_hc25"] = _bk("n_hc25", [(0.62, 200.0)], [(0.65, 200.0)], ts=now_ts)
        books_bo5["y_o35"] = _bk("y_o35", [(0.68, 200.0)], [(0.72, 200.0)], ts=now_ts)
        books_bo5["n_o35"] = _bk("n_o35", [(0.28, 200.0)], [(0.31, 200.0)], ts=now_ts)
        cands_bo5 = evaluate_r0_33_tennis_set_dominance_boxes(
            [ev_bo5],
            books_bo5,
            now_ts=now_ts,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=1000.0,
        )
        subs = {c["sub_engine"] for c in cands_bo5}
        self.assertIn("TENNIS_BO5_SWEEP_DISJOINT_O35", subs)
        self.assertNotIn("TENNIS_BO3_SWEEP_DISJOINT_O25", subs)

    def test_04_r0_unwind_depth_precheck_and_t8d_paused_fair_prob_retention(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            live_st = {
                "active_positions": {
                    "GTRN_7757268_1800000000": {
                        "market_id": "7757268",
                        "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                        "token_id": "n_8d",
                    }
                }
            }
            st_p = p / "live_harvester_state.json"
            st_p.write_text(json.dumps(live_st), encoding="utf-8")

            arena = bsa.BarbellShadowArena(
                out_dir=p,
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS,
                live_state_path=st_p,
            )
            arena._cycle_meta_by_mid = {"7717630": {"id": "7717630", "volume24hr": 1949.25}}
            tid_r0 = "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX"
            cand_thin = {
                "track_id": tid_r0,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_structure": "MULTI_LEG_BOX",
                "market_id": "7717630",
                "condition_id": "0x0248",
                "cluster_id": "R0_WXNO:1537992",
                "side": "NO",
                "token_id": "tok_thin",
                "limit_px": 0.91,
                "entry_px": 0.98,
                "shares": 45.82,
                "volume24hr": 1949.25,
            }
            bk_thin = _bk("tok_thin", [(0.901, 5.0), (0.512, 200.0)], [(0.96, 50.0)], ts=now_ts)
            self.assertFalse(arena._route_r0_candidate(cand_thin, books={"tok_thin": bk_thin}, now_ts=now_ts))
            self.assertEqual(arena.state["tracks"][tid_r0]["r0_tape_diag"].get("UNWIND_DEPTH_THIN_SKIP"), 1)

            bk_deep = _bk("tok_thin", [(0.901, 40.0), (0.512, 200.0)], [(0.96, 50.0)], ts=now_ts)
            self.assertTrue(arena._route_r0_candidate(dict(cand_thin, cluster_id="R0_WXNO:deep"), books={"tok_thin": bk_deep}, now_ts=now_ts))

            # T8D paused with held live position: fair_prob_only=True refreshes fair prob without opening shadow or live signals
            gs_iso = "2027-01-19T02:00:00Z"
            ten_ev = {
                "id": "1546904",
                "title": "Next Gen: Martin Landaluce vs Rei Sakamoto",
                "gameStartTime": gs_iso,
                "markets": [
                    {
                        "id": "7756919",
                        "sportsMarketType": "moneyline",
                        "question": "Next Gen: Martin Landaluce vs Rei Sakamoto",
                        "outcomes": '["Martin Landaluce", "Rei Sakamoto"]',
                        "clobTokenIds": '["y_ml", "n_ml"]',
                        "gameStartTime": gs_iso,
                    },
                    {
                        "id": "7757268",
                        "sportsMarketType": "tennis_set_handicap",
                        "question": "Set Handicap: Martin Landaluce (-1.5) vs Rei Sakamoto (+1.5)",
                        "outcomes": '["Martin Landaluce", "Rei Sakamoto"]',
                        "clobTokenIds": '["y_8d", "n_8d"]',
                        "gameStartTime": gs_iso,
                        "volumeNum": 5000.0,
                        "feesEnabled": False,
                        "feeType": "zero_fee",
                    },
                ],
            }
            ten_books = {
                "y_ml": _bk("y_ml", [(0.62, 200.0)], [(0.64, 200.0)], ts=now_ts),
                "n_ml": _bk("n_ml", [(0.36, 200.0)], [(0.38, 200.0)], ts=now_ts),
                "y_8d": _bk("y_8d", [(0.20, 200.0)], [(0.22, 200.0)], ts=now_ts),
                "n_8d": _bk("n_8d", [(0.78, 200.0)], [(0.80, 200.0)], ts=now_ts),
            }
            arena._eval_t8d_tennis_tree_rv(tennis_events=[ten_ev], books=ten_books, now_ts=now_ts, fair_prob_only=True)
            self.assertIn("7757268", arena._live_fair_probs_by_track)
            self.assertIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", arena._live_fair_probs_by_track["7757268"])
            self.assertEqual(arena.state["tracks"]["T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"]["resting_quotes"], {})
            self.assertFalse((p / "live_graduated_signals.jsonl").exists())

    def test_05_pure_lf_and_byte_identical_ledger(self) -> None:
        rels = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in rels:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        root_l = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_l = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_l, ops_l)
        self.assertIn(b"### `PCL-150`", root_l)


if __name__ == "__main__":
    unittest.main()
