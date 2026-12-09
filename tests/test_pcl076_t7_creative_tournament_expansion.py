#!/usr/bin/env python3
"""
PCL-076 (`v14.31`): Wave-5 Creative Profit-Maximizing Shadow Tournament Expansion (`38 -> 44` Tracks).

Validates:
  1. Registry, graduation evaluator, remote scorecard, deploy manifest, Zero-Trust `PermissionGate`,
     default-OFF production config isolation, `ALLOWED_PUBLIC_HOSTS` invariance, and AST undefined-symbol
     cleanliness across all 7 modified runtime modules.
  2. `extract_question_deadline_ymd` range-end parsing (`"Nov 30-December 6"` -> `"2026-12-06"`) and
     `parse_touch_barrier_ladder_question(..., spot=...)` unmarked downward strike disambiguation.
  3. `T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV` (Live Map-1 BO3 score-independent identities,
     Post-Map-1 `MATCH_WINNER` across conservative `q3 in [0.18, 0.82]` with `0%` overlap with `T5H`,
     and Live BO5 `1-1` / `2-0` conditional identities + disputed UMA guard).
  4. `T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV` (US Sports 1H/Team-Total + Soccer Exact Score/1H/HT
     Dixon-Coles tree + `< 180s` kickoff & integer-line push guards).
  5. `T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE` (Kalshi `REB`/`AST`/`3PT`, `1H` spread/total,
     and `UCL`/`LaLiga`/`SerieA`/`Bundesliga` 2-way dominance + spread/kickoff guards).
  6. `T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV` (decreasing `"continues through"` survival curves,
     question-date-sorted `"by <Date>"` ladders immune to `endDate` metadata mismatches, and spot-free
     `FDV`/`market cap` log-probit surfaces respecting `500 bps` `tech_fees` on Taker vs `0%` Maker).
  7. `T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV` (`1h`/`4h`/`24h` Chainlink opening-bar bracket
     drift, strict `< 50m` `5m`/`15m` & `crypto_btc_5m_15m_fees` hard-block, and closed `negRisk`
     Crypto price partition LOBO + Deribit double-confirmation).
  8. `T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV` (`compute_btc_polymarket_vol_ratio` +
     synchronized-expiry `BTC`-regime-calibrated cross-asset surface RV).
  9. End-to-end deterministic `BarbellShadowArena.run_cycle_with_data(...)` cycle + `T-120s` pre-kickoff
     resting-quote auto-cancel + `resolve_non_r0_macro_factor_direction` (`0` `"UNKNOWN"` fallbacks) +
     `step_v14_graduated_tournament_orchestrator` TTE/in-play/pregame guards.
"""

from __future__ import annotations

import ast
import builtins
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

from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    compute_btc_polymarket_vol_ratio,
    dixon_coles_derivative_prob,
    dixon_coles_goal_matrix,
    evaluate_t7a_esports_live_map1_and_series_triangle_rv,
    evaluate_t7b_sports_halftime_and_team_total_tree_rv,
    evaluate_t7c_kalshi_extended_oracle_rv,
    evaluate_t7d_survival_hazard_and_fdv_surface_rv,
    evaluate_t7e_crypto_price_partition_rv,
    evaluate_t7e_crypto_updown_intraday_drift,
    evaluate_t7f_cross_asset_btc_calibrated_surface_rv,
    extract_question_deadline_ymd,
    invert_polymarket_implied_vol,
    is_decreasing_survival_question,
    norm_cdf,
    parse_crypto_updown_asset,
    parse_fdv_mcap_strike_question,
    parse_touch_barrier_ladder_question,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)
from scripts.barbell_shadow_arena import (  # noqa: E402
    ALLOWED_PUBLIC_HOSTS,
    PAUSED_LIVE_SHADOW_TRACKS,
    PROMOTED_LIVE_BARBELL_TRACKS,
    BarbellShadowArena,
    _parse_kalshi_player_prop_row,
    parse_pm_player_prop_question,
    split_matchup_title,
)
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from scripts.evaluate_barbell_graduation import TRACK_SPECS as SCORECARD_TRACK_SPECS  # noqa: E402


PCL076_NEW_TRACKS = (
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
)


def _bk(tok: str, bid: float, ask: float, sz: float = 350.0, ts: float = 1_796_600_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tok,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)] if bid > 0 else [],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)] if ask > 0 else [],
        ts=ts,
    )


def _mkt(
    mid: str,
    q: str,
    yt: str,
    nt: str,
    *,
    vol: float = 15000.0,
    end_date: str = "2026-12-09T20:00:00Z",
    fees_enabled: bool = True,
    fee_type: str = "sports_fees_v2",
    smt: str = "",
    line: float | None = None,
    game_start: str = "",
    outcomes: list[str] | None = None,
    neg_risk: bool = False,
) -> dict:
    outs = outcomes or ["Yes", "No"]
    d = {
        "id": mid,
        "conditionId": f"0x{mid.zfill(64)[-64:]}",
        "question": q,
        "clobTokenIds": json.dumps([yt, nt]),
        "outcomes": json.dumps(outs),
        "outcomePrices": json.dumps(["0.50", "0.50"]),
        "volume": str(vol),
        "volumeNum": vol,
        "active": True,
        "closed": False,
        "acceptingOrders": True,
        "feesEnabled": fees_enabled,
        "feeType": fee_type,
        "umaResolutionStatus": "",
        "endDate": end_date,
        "negRisk": neg_risk,
    }
    if smt:
        d["sportsMarketType"] = smt
    if line is not None:
        d["line"] = line
    if game_start:
        d["gameStartTime"] = game_start
    return d


def _find_undefined_names(rel_path: str) -> list[tuple[int, str]]:
    src = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(src, filename=rel_path)
    base_known = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__annotations__"}
    missing: list[tuple[int, str]] = []

    def walk_scope(node: ast.AST, enclosing_known: set[str]) -> None:
        local_defs: set[str] = set()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for a in (
                node.args.posonlyargs
                + node.args.args
                + node.args.kwonlyargs
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                local_defs.add(a.arg)

        def gather_stores(curr: ast.AST) -> None:
            for ch in ast.iter_child_nodes(curr):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        local_defs.add(ch.name)
                    continue
                if isinstance(ch, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    continue
                if isinstance(ch, (ast.Import, ast.ImportFrom)):
                    for alias in ch.names:
                        local_defs.add(alias.asname or alias.name.split(".")[0])
                elif isinstance(ch, ast.ExceptHandler) and ch.name:
                    local_defs.add(ch.name)
                elif isinstance(ch, ast.NamedExpr) and isinstance(ch.target, ast.Name):
                    local_defs.add(ch.target.id)
                elif isinstance(ch, ast.Name) and isinstance(ch.ctx, ast.Store):
                    local_defs.add(ch.id)
                gather_stores(ch)

        gather_stores(node)
        scope_known = enclosing_known | local_defs

        def inspect_loads(curr: ast.AST, extra_known: set[str]) -> None:
            for ch in ast.iter_child_nodes(curr):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for d in ch.args.defaults + [x for x in ch.args.kw_defaults if x is not None]:
                        inspect_loads(d, extra_known)
                    walk_scope(ch, scope_known)
                    continue
                if isinstance(ch, ast.ClassDef):
                    for b in ch.bases:
                        inspect_loads(b, extra_known)
                    cls_defs: set[str] = set()
                    for c2 in ast.iter_child_nodes(ch):
                        if isinstance(c2, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            walk_scope(c2, scope_known)
                        else:
                            for n in ast.walk(c2):
                                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                                    cls_defs.add(n.id)
                            inspect_loads(c2, extra_known | cls_defs)
                    continue
                if isinstance(ch, ast.Lambda):
                    lam_args = {
                        a.arg
                        for a in (
                            ch.args.posonlyargs
                            + ch.args.args
                            + ch.args.kwonlyargs
                            + ([ch.args.vararg] if ch.args.vararg else [])
                            + ([ch.args.kwarg] if ch.args.kwarg else [])
                        )
                    }
                    for d in ch.args.defaults + [x for x in ch.args.kw_defaults if x is not None]:
                        inspect_loads(d, extra_known)
                    inspect_loads(ch.body, extra_known | lam_args)
                    continue
                if isinstance(ch, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    comp_known = set(extra_known)
                    for gen in ch.generators:
                        inspect_loads(gen.iter, comp_known)
                        for n in ast.walk(gen.target):
                            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                                comp_known.add(n.id)
                        for n in ast.walk(gen):
                            if isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
                                comp_known.add(n.target.id)
                        for if_clause in gen.ifs:
                            inspect_loads(if_clause, comp_known)
                    if isinstance(ch, ast.DictComp):
                        inspect_loads(ch.key, comp_known)
                        inspect_loads(ch.value, comp_known)
                    else:
                        inspect_loads(ch.elt, comp_known)
                    continue
                if isinstance(ch, ast.Name) and isinstance(ch.ctx, ast.Load):
                    if ch.id not in (scope_known | extra_known):
                        missing.append((ch.lineno, ch.id))
                inspect_loads(ch, extra_known)

        inspect_loads(node, set())

    walk_scope(tree, base_known)
    return missing


class TestPCL076T7CreativeTournamentExpansion(unittest.TestCase):
    def test_01_registry_graduation_scorecard_manifest_and_ast_cleanliness(self) -> None:
        self.assertGreaterEqual(len(TRACK_IDS), 44)
        self.assertGreaterEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 39)
        self.assertGreaterEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 39)
        self.assertGreaterEqual(len(SCORECARD_TRACK_SPECS), 44)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), len(BARBELL_LIVE_ELIGIBLE_SPECS))

        for tid in PCL076_NEW_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)
            # PCL-116 paused all 6 T7 tracks (T7A/T7B/T7C/T7E negative-EV/contaminated; T7D/T7F 0 fills in 239h)
            self.assertIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, PROMOTED_LIVE_BARBELL_TRACKS)

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        grad_live = set(cfg.get("barbell_graduated_tracks") or [])
        for tid in PCL076_NEW_TRACKS:
            self.assertNotIn(tid, grad_live)

        self.assertIn("tests/test_pcl076_t7_creative_tournament_expansion.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl076_t7_creative_tournament_expansion.py", LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertIn("api.elections.kalshi.com", ALLOWED_PUBLIC_HOSTS)
        self.assertIn("www.deribit.com", ALLOWED_PUBLIC_HOSTS)
        self.assertIn("api.binance.com", ALLOWED_PUBLIC_HOSTS)

        gate = PermissionGate()
        changed = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl076_t7_creative_tournament_expansion.py",
        ]
        ok, reasons = gate.inspect_candidate_diff(changed, "")
        self.assertTrue(ok, f"PermissionGate rejected PCL-076 diff: {reasons}")
        self.assertEqual(reasons, [])

        for rel in changed[:7]:
            self.assertEqual(_find_undefined_names(rel), [], f"Undefined symbol(s) in {rel}")

    def test_02_deadline_date_parser_and_spot_touch_barrier_disambiguation(self) -> None:
        ref = 1_796_200_000.0  # Dec 2026
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Bitcoin hit November 30-December 6?",
                "2026-12-07T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-06",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will Claude 5 be released by June 30, 2026?",
                "2026-12-31T23:59:59Z",
                ref_ts=ref,
            ),
            "2026-06-30",
        )
        p_down = parse_touch_barrier_ladder_question("Will Bitcoin reach $75,000 in December?", spot=92000.0)
        self.assertEqual(p_down, ("BTC", "DOWN", 75000.0))

        p_up = parse_touch_barrier_ladder_question("Will Bitcoin reach $105,000 in December?", spot=92000.0)
        self.assertEqual(p_up, ("BTC", "UP", 105000.0))

        self.assertEqual(split_matchup_title("Cagliari vs. Pisa - Exact Score"), ("Cagliari", "Pisa"))
        self.assertEqual(split_matchup_title("Real Madrid vs. Barcelona - Halftime Result"), ("Real Madrid", "Barcelona"))

    def test_03_t7a_esports_live_map1_bo3_postmap1_and_bo5_identities(self) -> None:
        # 1. Live Map-1 BO3 (`p1 = 0.72` in-play, unstarted Map 2 `p2 = 0.65`) -> `P(-1.5) = p1 * p2 = 0.468`
        c_hcap = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
            event_id="esp_1",
            series_format="bo3",
            match_title="Dota 2: Team Spirit vs BetBoom (BO3)",
            map_probs_team0={1: (0.72, 0.02, 5000.0), 2: (0.65, 0.02, 1800.0)},
            targets=[
                {
                    "market_id": "m_hcap",
                    "question": "Map Handicap: Team Spirit (-1.5) vs BetBoom (+1.5)",
                    "target_kind": "HANDICAP_TEAM0_MINUS_1_5",
                    "flipped": False,
                    "yes_book": _bk("yt_h", 0.36, 0.38),
                    "no_book": _bk("nt_h", 0.62, 0.64),
                    "volume_usd": 8000.0,
                    "fees_enabled": True,
                    "fee_type": "sports_fees_v2",
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_hcap)
        self.assertEqual(c_hcap["side"], "YES")
        self.assertTrue(c_hcap["allow_inplay"])
        self.assertGreater(c_hcap["p_model"], 0.45)

        # 2. Post-Map-1 (`p1 = 0.99` finished Map 1, `p2 = 0.62`): prices `MATCH_WINNER` ONLY (`0%` overlap with `T5H` O/U & -1.5)
        c_pm1_ou = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
            event_id="esp_2",
            series_format="bo3",
            match_title="CS2: Vitality vs MOUZ (BO3)",
            map_probs_team0={1: (0.99, 0.01, 9000.0), 2: (0.62, 0.02, 2500.0)},
            targets=[
                {
                    "market_id": "m_ou_overlap",
                    "question": "Total Maps: O/U 2.5",
                    "target_kind": "TOTAL_OVER_2_5",
                    "flipped": False,
                    "yes_book": _bk("yt_ou", 0.20, 0.22),
                    "no_book": _bk("nt_ou", 0.78, 0.80),
                    "volume_usd": 12000.0,
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNone(c_pm1_ou, "Post-Map-1 MUST NOT overlap T5H on TOTAL_OVER_2_5!")

        c_pm1_mw = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
            event_id="esp_2",
            series_format="bo3",
            match_title="CS2: Vitality vs MOUZ (BO3)",
            map_probs_team0={1: (0.99, 0.01, 9000.0), 2: (0.62, 0.02, 2500.0)},
            targets=[
                {
                    "market_id": "m_mw",
                    "question": "CS2: Vitality vs MOUZ (BO3)",
                    "target_kind": "MATCH_WINNER",
                    "flipped": False,
                    "yes_book": _bk("yt_mw", 0.59, 0.61),
                    "no_book": _bk("nt_mw", 0.39, 0.41),
                    "volume_usd": 12000.0,
                    "fees_enabled": True,
                    "fee_type": "sports_fees_v2",
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_pm1_mw)
        self.assertEqual(c_pm1_mw["side"], "YES")
        self.assertGreaterEqual(c_pm1_mw["p_model"], 0.68)

        # 3. Live BO5 `2-0` (`p1=0.99, p2=0.99, p3=0.66` -> `HANDICAP_TEAM0_MINUS_2_5 == p3 = 0.66`)
        c_bo5 = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
            event_id="esp_bo5",
            series_format="bo5",
            match_title="Valorant: Fnatic vs Heretics (BO5)",
            map_probs_team0={1: (0.99, 0.01, 8000.0), 2: (0.99, 0.01, 8000.0), 3: (0.66, 0.02, 2000.0)},
            targets=[
                {
                    "market_id": "m_bo5_hc",
                    "question": "Map Handicap: Fnatic (-2.5) vs Heretics (+2.5)",
                    "target_kind": "HANDICAP_TEAM0_MINUS_2_5",
                    "flipped": False,
                    "yes_book": _bk("yt_5", 0.54, 0.56),
                    "no_book": _bk("nt_5", 0.44, 0.46),
                    "volume_usd": 9000.0,
                    "fees_enabled": True,
                    "fee_type": "sports_fees_v2",
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_bo5)
        self.assertEqual(c_bo5["side"], "YES")
        self.assertGreaterEqual(c_bo5["p_model"], 0.64)

    def test_04_t7b_sports_halftime_team_total_and_soccer_exact_score_tree(self) -> None:
        now_ts = 1_796_600_000.0
        # 1. US NBA Full-Game `(ML=0.72/0.28, Total=228.5@0.50)` -> 1H Moneyline (`0%`-fee Maker)
        c_nba = evaluate_t7b_sports_halftime_and_team_total_tree_rv(
            event_id="nba_1",
            league="NBA",
            match_title="Celtics vs Wizards",
            ml_team0_prob=0.72,
            ml_team1_prob=0.28,
            ml_spread_raw=0.02,
            ml_volume_usd=25000.0,
            fg_total_line=228.5,
            fg_p_over=0.50,
            game_start_ts=now_ts + 7200.0,
            now_ts=now_ts,
            submarkets=[
                {
                    "market_id": "nba_1h_ml",
                    "question": "Celtics vs. Wizards: 1H Moneyline",
                    "kind": "FIRST_HALF_MONEYLINE",
                    "team_idx": 0,
                    "yes_book": _bk("yt_1h", 0.56, 0.58),
                    "no_book": _bk("nt_1h", 0.42, 0.44),
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_nba)
        self.assertEqual(c_nba["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_nba["side"], "YES")
        self.assertGreaterEqual(c_nba["entry_px"], 0.56)

        # Rejects in-play (`< 180s` to kickoff)
        self.assertIsNone(
            evaluate_t7b_sports_halftime_and_team_total_tree_rv(
                event_id="nba_1",
                league="NBA",
                match_title="Celtics vs Wizards",
                ml_team0_prob=0.72,
                ml_team1_prob=0.28,
                ml_spread_raw=0.02,
                ml_volume_usd=25000.0,
                fg_total_line=228.5,
                fg_p_over=0.50,
                game_start_ts=now_ts + 60.0,
                now_ts=now_ts,
                submarkets=[
                    {
                        "market_id": "nba_1h_ml",
                        "question": "Celtics vs. Wizards: 1H Moneyline",
                        "kind": "FIRST_HALF_MONEYLINE",
                        "team_idx": 0,
                        "yes_book": _bk("yt_1h", 0.56, 0.58),
                        "no_book": _bk("nt_1h", 0.42, 0.44),
                    }
                ],
                nav_usd=10000.0,
                factor_headroom_usd=1000.0,
            )
        )

        # 2. Soccer 3-Way + O/U 2.5 Dixon-Coles -> Exact Score `2-2` overpriced YES -> NO
        mat_s = dixon_coles_goal_matrix(1.75, 0.95, rho=-0.09, max_goals=11)
        ph = sum(mat_s[h][a] for h in range(12) for a in range(12) if h > a)
        pd = sum(mat_s[h][h] for h in range(12))
        pa = sum(mat_s[h][a] for h in range(12) for a in range(12) if h < a)
        pov25 = dixon_coles_derivative_prob(mat_s, kind="TOTAL", line=2.5) or 0.50
        c_soc = evaluate_t7b_sports_halftime_and_team_total_tree_rv(
            event_id="soc_1",
            league="SOCCER",
            match_title="Arsenal vs Everton",
            soccer_p_home=ph,
            soccer_p_draw=pd,
            soccer_p_away=pa,
            soccer_ou_line=2.5,
            soccer_p_over=pov25,
            game_start_ts=now_ts + 10800.0,
            now_ts=now_ts,
            submarkets=[
                {
                    "market_id": "soc_es_22",
                    "question": "Exact Score: Arsenal 2 - 2 Everton?",
                    "kind": "EXACT_SCORE",
                    "score_home": 2,
                    "score_away": 2,
                    "yes_book": _bk("yt_es", 0.11, 0.13),
                    "no_book": _bk("nt_es", 0.87, 0.89),
                }
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_soc)
        self.assertEqual(c_soc["side"], "NO")
        self.assertGreater(c_soc["p_model"], 0.94)

    def test_05_t7c_kalshi_extended_props_1h_and_eu_soccer_oracle(self) -> None:
        now_ts = 1_796_600_000.0
        k_reb = _parse_kalshi_player_prop_row(
            {
                "ticker": "KXNBAREB-26DEC07BOSWAS-JTATUM-9",
                "event_ticker": "KXNBAREB-26DEC07BOSWAS",
                "title": "Jayson Tatum: 9+ rebounds",
                "floor_strike": 9.0,
                "yes_bid_dollars": "0.60",
                "yes_ask_dollars": "0.63",
            },
            series="KXNBAREB",
            league="NBA",
            stat_type="REB",
        )
        self.assertIsNotNone(k_reb)
        self.assertEqual(k_reb["stat_type"], "REB")
        self.assertAlmostEqual(k_reb["ou_line"], 8.5)

        pm_3pt = parse_pm_player_prop_question("Stephen Curry: 3-Pointers O/U 4.5")
        self.assertEqual(pm_3pt, ("stephen curry", "3PT", 4.5))

        c_prop = evaluate_t7c_kalshi_extended_oracle_rv(
            sub_domain="NBA_EXT_PROP",
            league="NBA",
            date_tag="2026-12-07",
            event_id="ev_nba_1",
            market_id="pm_reb_1",
            question="Jayson Tatum: Rebounds O/U 8.5",
            kalshi_ticker="KXNBAREB-26DEC07BOSWAS-JTATUM-9",
            kalshi_yes_bid=0.61,
            kalshi_yes_ask=0.64,
            yes_book=_bk("yt_pr", 0.51, 0.53),
            no_book=_bk("nt_pr", 0.47, 0.49),
            volume_usd=3500.0,
            fees_enabled=True,
            fee_type="sports_fees_v2",
            game_start_ts=now_ts + 5400.0,
            now_ts=now_ts,
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_prop)
        self.assertEqual(c_prop["side"], "YES")

        # Reject wide Kalshi spread (`> 0.045`)
        self.assertIsNone(
            evaluate_t7c_kalshi_extended_oracle_rv(
                sub_domain="NBA_EXT_PROP",
                league="NBA",
                date_tag="2026-12-07",
                event_id="ev_nba_1",
                market_id="pm_reb_wide",
                question="Jayson Tatum: Rebounds O/U 8.5",
                kalshi_ticker="KXNBAREB-26DEC07BOSWAS-JTATUM-9",
                kalshi_yes_bid=0.55,
                kalshi_yes_ask=0.64,
                yes_book=_bk("yt_pr", 0.48, 0.50),
                no_book=_bk("nt_pr", 0.50, 0.52),
                volume_usd=3500.0,
                fees_enabled=True,
                fee_type="sports_fees_v2",
                game_start_ts=now_ts + 5400.0,
                now_ts=now_ts,
                nav_usd=10000.0,
                factor_headroom_usd=1000.0,
            )
        )

    def test_06_t7d_survival_hazard_question_date_and_fdv_surface(self) -> None:
        self.assertTrue(is_decreasing_survival_question("US x Iran ceasefire continues through December 18, 2026?"))
        self.assertFalse(is_decreasing_survival_question("US x Iran ceasefire by December 31, 2026?"))

        # 1. Decreasing survival ladder (`S(4d) >= S(12d) >= S(25d)`) catches underpriced interior Dec 18
        c_surv = evaluate_t7d_survival_hazard_and_fdv_surface_rv(
            event_id="ev_cease",
            surface_mode="SURVIVAL_DECREASING",
            rungs=[
                {
                    "market_id": "s1",
                    "question": "Ceasefire continues through December 10, 2026?",
                    "tte_days": 4.0,
                    "yes_book": _bk("s1y", 0.79, 0.81),
                    "no_book": _bk("s1n", 0.19, 0.21),
                    "volume_usd": 45000.0,
                    "fees_enabled": False,
                    "fee_type": "",
                },
                {
                    "market_id": "s2",
                    "question": "Ceasefire continues through December 18, 2026?",
                    "tte_days": 12.0,
                    "yes_book": _bk("s2y", 0.50, 0.52),
                    "no_book": _bk("s2n", 0.48, 0.50),
                    "volume_usd": 38000.0,
                    "fees_enabled": False,
                    "fee_type": "",
                },
                {
                    "market_id": "s3",
                    "question": "Ceasefire continues through December 31, 2026?",
                    "tte_days": 25.0,
                    "yes_book": _bk("s3y", 0.43, 0.45),
                    "no_book": _bk("s3n", 0.55, 0.57),
                    "volume_usd": 52000.0,
                    "fees_enabled": False,
                    "fee_type": "",
                },
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_surv)
        self.assertEqual(c_surv["market_id"], "s2")
        self.assertEqual(c_surv["side"], "YES")

        # 2. FDV 4-strike log-probit surface (`tech_fees` 500 bps Taker drag respected -> routes via `0%` Maker)
        self.assertEqual(parse_fdv_mcap_strike_question("Predict.fun FDV above $200M one day after launch?"), 200_000_000.0)
        # True log-probit curve: z(K) = 0.85 - 1.0 * log2(K / 100M) -> K=100M (z=+0.85, p=0.802), K=200M (z=-0.15, p=0.440),
        # K=400M (z=-1.15, p=0.125), K=800M (z=-2.15, p=0.016 -> use K=550M z=-1.61 p=0.054)
        c_fdv = evaluate_t7d_survival_hazard_and_fdv_surface_rv(
            event_id="ev_fdv",
            surface_mode="FDV_STRIKE_PROBIT",
            rungs=[
                {
                    "market_id": "f1",
                    "question": "Predict.fun FDV above $100M one day after launch?",
                    "tte_days": 10.0,
                    "strike_usd": 100_000_000.0,
                    "yes_book": _bk("f1y", 0.79, 0.81),
                    "no_book": _bk("f1n", 0.19, 0.21),
                    "volume_usd": 20000.0,
                    "fees_enabled": True,
                    "fee_type": "tech_fees",
                },
                {
                    "market_id": "f2",
                    "question": "Predict.fun FDV above $200M one day after launch?",
                    "tte_days": 10.0,
                    "strike_usd": 200_000_000.0,
                    "yes_book": _bk("f2y", 0.51, 0.53),  # Overpriced by ~8c vs 0.440!
                    "no_book": _bk("f2n", 0.47, 0.49),
                    "volume_usd": 12000.0,
                    "fees_enabled": True,
                    "fee_type": "tech_fees",
                },
                {
                    "market_id": "f3",
                    "question": "Predict.fun FDV above $400M one day after launch?",
                    "tte_days": 10.0,
                    "strike_usd": 400_000_000.0,
                    "yes_book": _bk("f3y", 0.115, 0.135),
                    "no_book": _bk("f3n", 0.865, 0.885),
                    "volume_usd": 18000.0,
                    "fees_enabled": True,
                    "fee_type": "tech_fees",
                },
                {
                    "market_id": "f4",
                    "question": "Predict.fun FDV above $550M one day after launch?",
                    "tte_days": 10.0,
                    "strike_usd": 550_000_000.0,
                    "yes_book": _bk("f4y", 0.045, 0.065),
                    "no_book": _bk("f4n", 0.935, 0.955),
                    "volume_usd": 14000.0,
                    "fees_enabled": True,
                    "fee_type": "tech_fees",
                },
            ],
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_fdv)
        self.assertEqual(c_fdv["market_id"], "f2")
        self.assertEqual(c_fdv["side"], "NO")
        # `p_NO ~ 0.560`, ask is `0.49` + `~1.25c` `tech_fees` taker fee -> Taker edge `~5.7c` or Maker `0%` fee!
        self.assertIn(c_fdv["execution_mode"], ("TAKER", "POST_ONLY_MAKER"))

    def test_07_t7e_crypto_updown_4h_drift_subhourly_block_and_partition_double_confirm(self) -> None:
        now_ts = 1_796_605_400.0
        w_start = now_ts - 5400.0
        w_end = w_start + 14400.0

        self.assertEqual(parse_crypto_updown_asset("Bitcoin Up or Down - December 6, 4:00PM-8:00PM ET"), "BTC")

        c_ud = evaluate_t7e_crypto_updown_intraday_drift(
            asset="BTC",
            event_id="ev_ud_1",
            market_id="ud_btc_4h",
            question="Bitcoin Up or Down - December 6, 4:00PM-8:00PM ET",
            outcomes=["Up", "Down"],
            window_start_ts=w_start,
            window_end_ts=w_end,
            now_ts=now_ts,
            open_bar_low=89950.0,
            open_bar_high=90050.0,
            spot=90650.0,
            iv_annual=0.48,
            yes_book=_bk("udy", 0.64, 0.66),
            no_book=_bk("udn", 0.34, 0.36),
            volume_usd=18000.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_ud)
        self.assertEqual(c_ud["side"], "YES")
        self.assertGreater(c_ud["p_model"], 0.72)

        # HARD BLOCKS: reject `15m` (`900s`) sub-hourly AND reject `crypto_btc_5m_15m_fees`!
        self.assertIsNone(
            evaluate_t7e_crypto_updown_intraday_drift(
                asset="BTC",
                event_id="ev_ud_15m",
                market_id="ud_15m",
                question="Bitcoin Up or Down - 4:00PM-4:15PM ET",
                outcomes=["Up", "Down"],
                window_start_ts=now_ts - 300.0,
                window_end_ts=now_ts + 600.0,
                now_ts=now_ts,
                open_bar_low=89950.0,
                open_bar_high=90050.0,
                spot=91200.0,
                iv_annual=0.48,
                yes_book=_bk("udy", 0.50, 0.52),
                no_book=_bk("udn", 0.48, 0.50),
                volume_usd=18000.0,
                fees_enabled=True,
                fee_type="crypto_fees_v2",
                nav_usd=10000.0,
                factor_headroom_usd=1000.0,
            )
        )
        self.assertIsNone(
            evaluate_t7e_crypto_updown_intraday_drift(
                asset="BTC",
                event_id="ev_ud_ft",
                market_id="ud_bad_ft",
                question="Bitcoin Up or Down - 4h",
                outcomes=["Up", "Down"],
                window_start_ts=w_start,
                window_end_ts=w_end,
                now_ts=now_ts,
                open_bar_low=89950.0,
                open_bar_high=90050.0,
                spot=91200.0,
                iv_annual=0.48,
                yes_book=_bk("udy", 0.50, 0.52),
                no_book=_bk("udn", 0.48, 0.50),
                volume_usd=18000.0,
                fees_enabled=True,
                fee_type="crypto_btc_5m_15m_fees",
                nav_usd=10000.0,
                factor_headroom_usd=1000.0,
            )
        )

        # Closed `negRisk` Crypto Price Partition double-confirmed by LOBO probit AND Deribit smile CDF
        spot = 90000.0
        iv = 0.50
        tte_h = 48.0
        t_yr = (tte_h / 24.0) / 365.0
        bounds = [84000.0, 87000.0, 90000.0, 93000.0, 96000.0]

        def _cdf(k: float) -> float:
            d2 = (math.log(spot / k) - 0.5 * iv * iv * t_yr) / (iv * math.sqrt(t_yr))
            return 1.0 - norm_cdf(d2)

        true_ps = [
            _cdf(bounds[0]),
            _cdf(bounds[1]) - _cdf(bounds[0]),
            _cdf(bounds[2]) - _cdf(bounds[1]),
            _cdf(bounds[3]) - _cdf(bounds[2]),
            _cdf(bounds[4]) - _cdf(bounds[3]),
            1.0 - _cdf(bounds[4]),
        ]
        # Distort bucket 2 (`$87k-$90k`) upward by `+0.07` and compensate in bucket 3 (`$90k-$93k`) by `-0.07`
        # Wait: changing bucket 2 shifts `cum_p[2]` only (`exclude_idx=2` holds out `cum_p[2]` cleanly!)
        mkt_ps = list(true_ps)
        mkt_ps[2] += 0.07
        mkt_ps[3] = max(0.03, mkt_ps[3] - 0.07)
        labels = ["<$84,000", "$84,000-$87,000", "$87,000-$90,000", "$90,000-$93,000", "$93,000-$96,000", ">$96,000"]
        brackets = []
        for idx, (lbl, mp) in enumerate(zip(labels, mkt_ps)):
            is_lt = idx == 0
            is_ut = idx == len(labels) - 1
            lo_b = 0.0 if is_lt else bounds[idx - 1]
            hi_b = 0.0 if is_ut else bounds[idx]
            brackets.append({
                "market_id": f"cp_{idx}",
                "question": f"Will Bitcoin be {lbl} on December 8?",
                "lo": lo_b,
                "hi": hi_b,
                "is_lower_tail": is_lt,
                "is_upper_tail": is_ut,
                "yes_book": _bk(f"cpy_{idx}", max(0.01, mp - 0.01), min(0.99, mp + 0.01)),
                "no_book": _bk(f"cpn_{idx}", max(0.01, (1.0 - mp) - 0.01), min(0.99, (1.0 - mp) + 0.01)),
                "volume_usd": 9000.0,
                "fees_enabled": True,
                "fee_type": "crypto_fees_v2",
            })
        c_part = evaluate_t7e_crypto_price_partition_rv(
            asset="BTC",
            event_id="ev_btc_part",
            date_tag="2026-12-08",
            tte_hours=tte_h,
            neg_risk=True,
            neg_risk_augmented=False,
            spot=spot,
            iv_annual=iv,
            brackets=brackets,
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_part)
        self.assertIn(c_part["market_id"], ("cp_2", "cp_3"))

    def test_08_t7f_cross_asset_btc_calibrated_crypto_surface_rv(self) -> None:
        btc_spot = 90000.0
        btc_iv_der = 0.50
        pm_btc_iv = 0.61  # `1.22x` Deribit
        tte_d = 2.0
        t_yr = tte_d / 365.0
        btc_rungs = []
        for k_b in (91500.0, 93000.0, 95000.0):
            d2 = (math.log(btc_spot / k_b) - 0.5 * pm_btc_iv * pm_btc_iv * t_yr) / (pm_btc_iv * math.sqrt(t_yr))
            p_b = norm_cdf(d2)
            iv_inv = invert_polymarket_implied_vol(
                spot=btc_spot, strike=k_b, tte_days=tte_d, p_yes_mid=p_b, direction="UP", is_expiry_digital=True
            )
            self.assertIsNotNone(iv_inv)
            self.assertAlmostEqual(iv_inv, pm_btc_iv, places=2)
            btc_rungs.append({
                "strike": k_b,
                "tte_days": tte_d,
                "direction": "UP",
                "is_expiry_digital": True,
                "iv_deribit": btc_iv_der,
                "yes_book": _bk(f"by_{int(k_b)}", p_b - 0.01, p_b + 0.01),
                "volume_usd": 25000.0,
            })

        cal = compute_btc_polymarket_vol_ratio(btc_rungs, btc_spot=btc_spot, btc_iv_deribit=btc_iv_der)
        self.assertIsNotNone(cal)
        ratio, n_anc, iqr = cal
        self.assertEqual(n_anc, 3)
        self.assertAlmostEqual(ratio, 1.22, delta=0.04)
        self.assertLess(iqr, 0.05)

        c_sol = evaluate_t7f_cross_asset_btc_calibrated_surface_rv(
            asset="SOL",
            date_tag="2026-12-08",
            event_id="ev_sol_1",
            market_id="sol_215",
            question="Will Solana be above $215 on December 8?",
            spot=200.0,
            strike=215.0,
            direction="UP",
            is_expiry_digital=True,
            iv_asset_deribit=0.70,
            btc_vol_ratio=ratio,
            n_btc_anchors=n_anc,
            tte_days=tte_d,
            yes_book=_bk("soly", 0.22, 0.24),
            no_book=_bk("soln", 0.76, 0.78),
            volume_usd=12000.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
            nav_usd=10000.0,
            factor_headroom_usd=1000.0,
        )
        self.assertIsNotNone(c_sol)
        self.assertEqual(c_sol["side"], "NO")
        self.assertGreater(c_sol["p_model"], 0.84)

        self.assertIsNone(
            evaluate_t7f_cross_asset_btc_calibrated_surface_rv(
                asset="BTC",
                date_tag="2026-12-08",
                event_id="ev_btc_self",
                market_id="btc_self",
                question="Will Bitcoin be above $95,000 on December 8?",
                spot=90000.0,
                strike=95000.0,
                direction="UP",
                is_expiry_digital=True,
                iv_asset_deribit=0.50,
                btc_vol_ratio=ratio,
                n_btc_anchors=n_anc,
                tte_days=tte_d,
                yes_book=_bk("by", 0.22, 0.24),
                no_book=_bk("bn", 0.76, 0.78),
                volume_usd=12000.0,
                fees_enabled=True,
                fee_type="crypto_fees_v2",
                nav_usd=10000.0,
                factor_headroom_usd=1000.0,
            )
        )

    def test_09_end_to_end_arena_cycle_t120_cancel_bridge_and_scenario_wall(self) -> None:
        now_ts = 1_796_600_000.0
        ko_dt = datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_2d_iso = datetime.fromtimestamp(now_ts + 2.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_10d_iso = datetime.fromtimestamp(now_ts + 10.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ko_date_ymd = datetime.fromtimestamp(now_ts + 7200.0 - 5.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%d")

        books: dict[str, L2BookSnapshot] = {}

        # T7A: In-play BO3 Live Map 1 (`p1 = 0.72`, `p2 = 0.65` -> `-1.5 == 0.468`, mispriced at `0.36/0.38`)
        m_esp_ml = _mkt("7a_ml", "Dota 2: Spirit vs BetBoom (BO3)", "7a_mly", "7a_mln", smt="moneyline", outcomes=["Spirit", "BetBoom"], end_date=end_2d_iso)
        m_esp_g1 = _mkt("7a_g1", "Spirit vs BetBoom - Game 1 Winner", "7a_g1y", "7a_g1n", smt="child_moneyline", outcomes=["Spirit", "BetBoom"], end_date=end_2d_iso)
        m_esp_g2 = _mkt("7a_g2", "Spirit vs BetBoom - Game 2 Winner", "7a_g2y", "7a_g2n", smt="child_moneyline", outcomes=["Spirit", "BetBoom"], end_date=end_2d_iso)
        m_esp_hc = _mkt("7a_hc", "Map Handicap: Spirit (-1.5) vs BetBoom (+1.5)", "7a_hcy", "7a_hcn", smt="map_handicap", line=-1.5, outcomes=["Spirit", "BetBoom"], end_date=end_2d_iso)
        books["7a_mly"], books["7a_mln"] = _bk("7a_mly", 0.71, 0.73), _bk("7a_mln", 0.27, 0.29)
        books["7a_g1y"], books["7a_g1n"] = _bk("7a_g1y", 0.71, 0.73), _bk("7a_g1n", 0.27, 0.29)
        books["7a_g2y"], books["7a_g2n"] = _bk("7a_g2y", 0.64, 0.66), _bk("7a_g2n", 0.34, 0.36)
        books["7a_hcy"], books["7a_hcn"] = _bk("7a_hcy", 0.36, 0.38), _bk("7a_hcn", 0.62, 0.64)
        esports_ev = {
            "id": "ev_7a",
            "title": "Dota 2: Spirit vs BetBoom (BO3)",
            "_is_inplay": True,
            "_series_format": "BO3",
            "markets": [m_esp_ml, m_esp_g1, m_esp_g2, m_esp_hc],
        }

        # T7B: NBA pregame 1H Moneyline (`alt_trees` with `t7b_submarkets`)
        m_nba_ml = _mkt("7b_ml", "Celtics vs. Wizards", "7b_mly", "7b_mln", smt="moneyline", outcomes=["Celtics", "Wizards"], game_start=ko_dt, end_date=end_2d_iso)
        m_nba_tot = _mkt("7b_tot", "Celtics vs. Wizards: O/U 228.5", "7b_toty", "7b_totn", smt="totals", line=228.5, outcomes=["Over", "Under"], game_start=ko_dt, end_date=end_2d_iso)
        m_nba_1h = _mkt("7b_1h", "Celtics vs. Wizards: 1H Moneyline", "7b_1hy", "7b_1hn", smt="first_half_moneyline", outcomes=["Celtics", "Wizards"], game_start=ko_dt, end_date=end_2d_iso)
        books["7b_mly"], books["7b_mln"] = _bk("7b_mly", 0.71, 0.73), _bk("7b_mln", 0.27, 0.29)
        books["7b_toty"], books["7b_totn"] = _bk("7b_toty", 0.49, 0.51), _bk("7b_totn", 0.49, 0.51)
        books["7b_1hy"], books["7b_1hn"] = _bk("7b_1hy", 0.55, 0.57), _bk("7b_1hn", 0.43, 0.45)
        sports_tree = {
            "alt_trees": [
                {
                    "id": "ev_7b",
                    "title": "Celtics vs. Wizards",
                    "league": "NBA",
                    "endDate": ko_dt,
                    "markets": [m_nba_ml, m_nba_tot],
                    "t7b_submarkets": [m_nba_1h],
                }
            ],
            "ufc": [],
            "tennis": [],
        }

        # T7C: Kalshi REB prop (maker-only edge ~3.5c so it posts a `7C_MK_` resting quote!)
        m_prop = _mkt("7c_reb", "Jayson Tatum: Rebounds O/U 8.5", "7c_reby", "7c_rebn", line=8.5, outcomes=["Over", "Under"], game_start=ko_dt, end_date=end_2d_iso)
        m_prop["_event_id"] = "ev_7c"
        books["7c_reby"], books["7c_rebn"] = _bk("7c_reby", 0.57, 0.59), _bk("7c_rebn", 0.41, 0.43)
        t7c_snap = {
            "nba_ext_props": [
                {
                    "ticker": "KXNBAREB-26DEC06BOSWAS-JTATUM-9",
                    "player_norm": "jayson tatum",
                    "stat_type": "REB",
                    "ou_line": 8.5,
                    "yes_bid": 0.62,
                    "yes_ask": 0.64,
                    "game_date_ymd": ko_date_ymd,
                }
            ],
            "us_1h_lines": [],
            "eu_soccer": [],
        }

        # T7D: 4-strike FDV ladder
        m_f1 = _mkt("7d_f1", "Predict.fun FDV above $100M one day after launch?", "7d_f1y", "7d_f1n", fee_type="tech_fees", end_date=end_10d_iso)
        m_f2 = _mkt("7d_f2", "Predict.fun FDV above $200M one day after launch?", "7d_f2y", "7d_f2n", fee_type="tech_fees", end_date=end_10d_iso)
        m_f3 = _mkt("7d_f3", "Predict.fun FDV above $400M one day after launch?", "7d_f3y", "7d_f3n", fee_type="tech_fees", end_date=end_10d_iso)
        m_f4 = _mkt("7d_f4", "Predict.fun FDV above $550M one day after launch?", "7d_f4y", "7d_f4n", fee_type="tech_fees", end_date=end_10d_iso)
        books["7d_f1y"], books["7d_f1n"] = _bk("7d_f1y", 0.79, 0.81), _bk("7d_f1n", 0.19, 0.21)
        books["7d_f2y"], books["7d_f2n"] = _bk("7d_f2y", 0.51, 0.53), _bk("7d_f2n", 0.47, 0.49)
        books["7d_f3y"], books["7d_f3n"] = _bk("7d_f3y", 0.115, 0.135), _bk("7d_f3n", 0.865, 0.885)
        books["7d_f4y"], books["7d_f4n"] = _bk("7d_f4y", 0.045, 0.065), _bk("7d_f4n", 0.935, 0.955)
        t7d_ev = {"id": "ev_7d", "title": "Predict.fun FDV above ___ one day after launch?", "markets": [m_f1, m_f2, m_f3, m_f4]}

        # T7E: 4h BTC Up-or-Down (`outcomes == ["Up", "Down"]`)
        m_ud = _mkt("7e_ud", "Bitcoin Up or Down - 4h Window", "7e_udy", "7e_udn", fee_type="crypto_fees_v2", outcomes=["Up", "Down"], end_date=ko_dt)
        m_ud["_event_id"] = "ev_7e"
        m_ud["_asset"] = "BTC"
        m_ud["_window_start_ts"] = now_ts - 5400.0
        m_ud["_window_end_ts"] = now_ts + 9000.0
        m_ud["_open_bar_low"] = 89350.0
        m_ud["_open_bar_high"] = 89450.0
        books["7e_udy"], books["7e_udn"] = _bk("7e_udy", 0.64, 0.66), _bk("7e_udn", 0.34, 0.36)

        # T7F: Synchronized BTC + SOL expiry ladders (`end_2d_iso`)
        d_ymd_2d = end_2d_iso[:10]
        m_b1 = _mkt("7f_b1", f"Will Bitcoin be above $93,000 on {d_ymd_2d}?", "7f_b1y", "7f_b1n", fee_type="crypto_fees_v2", end_date=end_2d_iso)
        m_b2 = _mkt("7f_b2", f"Will Bitcoin be above $95,000 on {d_ymd_2d}?", "7f_b2y", "7f_b2n", fee_type="crypto_fees_v2", end_date=end_2d_iso)
        m_s1 = _mkt("7f_s1", f"Will Solana be above $215 on {d_ymd_2d}?", "7f_s1y", "7f_s1n", fee_type="crypto_fees_v2", end_date=end_2d_iso)
        books["7f_b1y"], books["7f_b1n"] = _bk("7f_b1y", 0.22, 0.24), _bk("7f_b1n", 0.76, 0.78)
        books["7f_b2y"], books["7f_b2n"] = _bk("7f_b2y", 0.10, 0.12), _bk("7f_b2n", 0.88, 0.90)
        books["7f_s1y"], books["7f_s1n"] = _bk("7f_s1y", 0.22, 0.24), _bk("7f_s1n", 0.76, 0.78)

        deribit_snap = {
            "BTC": {"spot": 90000.0, "iv_atm": 0.50, "points": []},
            "SOL": {"spot": 200.0, "iv_atm": 0.70, "points": []},
        }

        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=10000.0)
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap=deribit_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                esports_events=[esports_ev],
                sports_tree_snap=sports_tree,
                prop_markets=[m_prop],
                kalshi_t7c_snap=t7c_snap,
                t7d_events=[t7d_ev],
                t7e_snap={"updown_markets": [m_ud], "crypto_partitions": []},
                crypto_ladder_markets=[m_b1, m_b2, m_s1],
            )
            self.assertEqual(len(arena.state["tracks"]), len(TRACK_IDS))
            for tid in PCL076_NEW_TRACKS:
                tr_st = arena.state["tracks"][tid]
                tot_active = len(tr_st.get("open_positions") or {}) + len(tr_st.get("resting_quotes") or {})
                self.assertGreaterEqual(
                    tot_active,
                    1,
                    f"Track {tid} failed to open position or resting quote in E2E cycle: {tr_st}",
                )

            # Verify T-120s pre-kickoff auto-cancellation cleans up `T7B` & `T7C` resting quotes at `ko - 60s`
            self.assertEqual(len(arena.state["tracks"]["T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV"]["resting_quotes"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"]["resting_quotes"]), 1)
            arena._process_resting_quotes(books, now_ts + 7200.0 - 60.0)
            self.assertEqual(len(arena.state["tracks"]["T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"]["resting_quotes"]), 0)

            # Verify Scenario-Wall macro factor attribution produces 0 "UNKNOWN" fallbacks across all 6 tracks
            sample_rows = [
                {"sleeve": "BARBELL_T7A_ESPORTS_LIVE_TRIANGLE", "factor_key": "ESPORT:LIVE:ev_7a", "side": "YES", "question": "Spirit (-1.5)"},
                {"sleeve": "BARBELL_T7B_SPORTS_HALFTIME_TREE", "factor_key": "SPORT:NBA:ev_7b", "side": "YES", "question": "Celtics 1H ML"},
                {"sleeve": "BARBELL_T7C_KALSHI_EXT_ORACLE", "factor_key": "SPORT:UCL:pm_1", "side": "NO", "question": "Real Madrid vs Bayern"},
                {"sleeve": "BARBELL_T7D_SURVIVAL_HAZARD_FDV", "factor_key": "FDV_SURF:ev_7d", "side": "NO", "question": "Predict.fun FDV above $200M?"},
                {"sleeve": "BARBELL_T7E_CRYPTO_UPDOWN_PART", "asset": "BTC", "direction": "UP", "side": "YES", "question": "Bitcoin Up or Down"},
                {"sleeve": "BARBELL_T7F_CROSS_CRYPTO_BETA", "asset": "SOL", "direction": "UP", "side": "NO", "question": "Will Solana be above $215?"},
            ]
            for r in sample_rows:
                fac, sign = resolve_non_r0_macro_factor_direction(r)
                self.assertNotEqual(fac, "UNKNOWN", f"Unexpected UNKNOWN factor on {r}")
                self.assertNotEqual(sign, "UNKNOWN", f"Unexpected UNKNOWN sign on {r}")

            # Verify graduated live bridge enforces `tte_days` ceilings & `allow_inplay` for `T7A` vs `T7B`/`T7F`
            good_bk = {"bids": [{"price": "0.40", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}], "_ws_ts": now_ts}

            class _StubEx:
                dry_run = True
                safe_atomic_router_verified = True

                def execute_snipe_order(self, **kw):
                    px = float(kw["target_price"])
                    nu = float(kw["notional_usd"])
                    return types.SimpleNamespace(success=True, size=nu / px, price=px, notional_usd=nu, fee_usd=0.0)

                def get_token_order_version(self, tok):
                    return 2

                def peek_cached_fee_params(self, cid="", tok=None):
                    return (0.0, 1.0)

                def reserve_inventory(self, tok, size, reservation_id=None):
                    pass

            harv_stub = types.SimpleNamespace(
                dry_run=True,
                executor=_StubEx(),
                live_bankroll=210.0,
                reconciled_nav_usd=210.0,
                total_account_equity=210.0,
                _last_known_collateral=210.0,
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                _grad_tourn_hydrated=True,
                _riskless_boxes_cfg={
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": [
                        "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                        "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                        "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
                    ],
                    "graduated_wave1_allowed_barbell_tracks": [],
                    "wave2_deferred_barbell_tracks": [],
                    "barbell_max_open_slots": 10,
                    "barbell_max_open_nav_pct": 0.45,
                    "non_r0_max_per_factor_direction_usd": 0.0,
                    "non_r0_max_total_open_exposure_usd": 0.0,
                },
            )
            sigs = [
                {
                    "source": "BARBELL",
                    "track_id": "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                    "signal_id": "S_7A_OK",
                    "emitted_ts": now_ts,
                    "market_id": "M_7A_OK",
                    "token_id": "7a_hcy",
                    "side": "YES",
                    "p_side_model": 0.70,
                    "execution_mode": "TAKER",
                    "allow_inplay": True,
                    "end_ts": now_ts + 0.5 * 86400.0,
                    "_override_book": good_bk,
                },
                {
                    "source": "BARBELL",
                    "track_id": "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                    "signal_id": "S_7B_INPLAY",
                    "emitted_ts": now_ts,
                    "market_id": "M_7B_LATE",
                    "token_id": "7b_1hy",
                    "side": "YES",
                    "p_side_model": 0.70,
                    "execution_mode": "TAKER",
                    "game_start_ts": now_ts + 60.0,
                    "end_ts": now_ts + 0.5 * 86400.0,
                    "_override_book": good_bk,
                },
                {
                    "source": "BARBELL",
                    "track_id": "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
                    "signal_id": "S_7F_FAR",
                    "emitted_ts": now_ts,
                    "market_id": "M_7F_FAR",
                    "token_id": "7f_s1y",
                    "side": "NO",
                    "p_side_model": 0.70,
                    "execution_mode": "TAKER",
                    "end_ts": now_ts + 25.0 * 86400.0,
                    "tte_days": 25.0,
                    "_override_book": good_bk,
                },
            ]
            res_br = step_v14_graduated_tournament_orchestrator(harv_stub, now_ts=now_ts, signals_override=sigs)
            self.assertEqual(res_br["open_positions"], 1)
            self.assertEqual(set(harv_stub._grad_tourn_open_positions.keys()), {"M_7A_OK"})


if __name__ == "__main__":
    unittest.main()
