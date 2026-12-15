#!/usr/bin/env python3
"""
PCL-077 — Wave-6 Pure-R0 Riskless Arbitrage Shadow Tournament Expansion (`R0_01`..`R0_32`)
==========================================================================================
Comprehensive stdlib `unittest` suite verifying:
  1. All 32 Pure-R0 Track IDs (`R0_01`..`R0_32`) & Live Sleeve mappings (`BARBELL_R0_01_*`..`BARBELL_R0_32_*`),
     registry counts (`76` shadow tracks, `71` live-eligible sleeves), default-OFF live status, and zero-loss gates.
  2. Exact Equal-Net-Share L2 Sweep (`simulate_l2_buy_exact_net_shares`), V2 share-haircut cost bound,
     `$1.02 > $1.00` CLOB per-leg marketable notional guard, `1.5x` cost-stress `< $0.9985` gate,
     and non-buried (`lim_px >= best_bid`) `0%`-fee `R0_MAKER_ANCHOR_BOX` builder.
  3. Family I (`R0_01`..`R0_07`), Family II (`R0_08`..`R0_12`), Family III (`R0_13`..`R0_18`),
     Family IV (`R0_19`..`R0_26`), Family V (`R0_27`..`R0_30`), and Family VI (`R0_31`..`R0_32`)
     evaluators + adversarial fail-closed guards (`KMIA`, `disputed`, `$` METAR maintenance,
     cross-oracle mismatch, `XAU_FUT` vs `XAU_SPOT`, integer pushable lines, subperiods,
     `negRiskAugmented` `"Other"` placeholders, and Challenger Red-Team `P0-01`..`P0-16` regressions).
  4. End-to-End `BarbellShadowArena` cycle (`R0_TAKER_BOX` + `R0_MAKER_ANCHOR_BOX` fill/hedge + honest
     unhedged unwind + multi-leg Gamma box settlement `$1.00`/`$2.00` + `D-001` dispute hold + `require_zero_losses` gate).
  5. End-to-End `graduated_tournament_live_executor.py` 2-leg `R0_TAKER_BOX` live execution, paired box
     settlement (`0` spurious single-leg losses), Leg-1 unwind on Leg-2 failure, `<$500` `>=3`-leg `D-007` quarantine,
     `stage_c_zero_loss_velocity.py` Scenario Wall exemption, `DEPLOY_MANIFEST`, `PermissionGate`, and AST cleanliness.
"""

from __future__ import annotations

import ast
import builtins
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts.barbell_shadow_arena import (  # noqa: E402
    BarbellShadowArena,
    PAUSED_LIVE_SHADOW_TRACKS,
    PROMOTED_LIVE_BARBELL_TRACKS,
    _parse_macro_threshold_and_dir,
    match_game_to_event_title,
    match_xtracker_window,
    resolve_sports_outcome0_sharp_prob,
)
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from scripts.evaluate_barbell_graduation import TRACK_SPECS as SCORECARD_TRACK_SPECS  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    GLOBAL_WEATHER_STATIONS,
    L2BookSnapshot,
    TRACK_IDS,
    extract_question_date_ymd,
    grade_barbell_track,
    parse_count_bucket_bounds,
    parse_earthquake_question,
    parse_ornn_market_question,
    parse_temp_bucket_with_tails_c,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TOURNAMENT_TRACK_SET,
    R0_TRACK_TO_LIVE_SLEEVE,
    _detect_asset_symbol,
    _team_eq,
    evaluate_r0_08_deadline_survival_event,
    evaluate_r0_10_earthquake_ladder_event,
    evaluate_r0_11_ornn_strike_monotonicity,
    evaluate_r0_12_macro_threshold_event,
    evaluate_r0_26_ufc_combat_trees,
    evaluate_r0_27_ornn_arithmetic_floor_locks,
    evaluate_r0_28_usgs_exceeded_count_locks,
    evaluate_r0_29_xtracker_exceeded_count_locks,
    evaluate_r0_30_metar_strict_exceeded_locks,
    evaluate_r0_31_official_final_scoreboard_bonds,
    evaluate_r0_32_cross_event_duplicate_parity,
    evaluate_r0_esports_boxes,
    evaluate_r0_multi_leg_box,
    evaluate_r0_negrisk_partition_event,
    evaluate_r0_soccer_paired_trees,
    evaluate_r0_us_sports_and_alt_trees,
    extract_verified_yes_no_tokens,
    parse_r0_macro_threshold_and_stem,
    parse_r0_price_contract,
    scan_r0_price_family_models,
    simulate_l2_buy_exact_net_shares,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES,
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
    evaluate_barbell_tournament_graduation,
)


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_796_600_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.994, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.998, a + 0.01), 4), sz)],
        ts=ts,
    )


def _extract_toks(m: dict) -> tuple[str, str]:
    raw = m.get("clobTokenIds")
    arr = json.loads(raw) if isinstance(raw, str) else list(raw or [])
    outs_raw = m.get("outcomes")
    outs = json.loads(outs_raw) if isinstance(outs_raw, str) else list(outs_raw or ["Yes", "No"])
    if len(arr) < 2:
        return "", ""
    if len(outs) >= 2 and str(outs[0]).strip().lower() == "no" and str(outs[1]).strip().lower() == "yes":
        return str(arr[1]), str(arr[0])
    return str(arr[0]), str(arr[1])


def _parse_jlist(v: object) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip().startswith("["):
        return json.loads(v)
    return []


def _mkt(
    mid: str,
    q: str,
    yt: str,
    nt: str,
    *,
    outcomes: list[str] | None = None,
    end_date: str = "2026-12-10T17:00:00Z",
    start_date: str = "2026-12-01T00:00:00Z",
    game_start: str = "",
    smt: str = "",
    fees_enabled: bool = False,
    fee_type: str = "zero_fees",
    neg_risk: bool = False,
    res_src: str = "https://www.binance.com",
    uma: str = "",
    closed: bool = False,
    outcome_prices: list[float] | None = None,
    group_title: str = "",
) -> dict:
    d = {
        "id": mid,
        "conditionId": f"0x{mid.encode('utf-8').hex().zfill(64)[-64:]}",
        "question": q,
        "outcomes": json.dumps(outcomes or ["Yes", "No"]),
        "clobTokenIds": json.dumps([yt, nt]),
        "endDate": end_date,
        "startDate": start_date,
        "feesEnabled": fees_enabled,
        "feeType": fee_type,
        "negRisk": neg_risk,
        "resolutionSource": res_src,
        "umaResolutionStatus": uma,
        "closed": closed,
        "volumeNum": 15000.0,
    }
    if game_start:
        d["gameStartTime"] = game_start
    if smt:
        d["sportsMarketType"] = smt
    if group_title:
        d["groupItemTitle"] = group_title
    if outcome_prices is not None:
        d["outcomePrices"] = json.dumps([str(x) for x in outcome_prices])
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


@dataclass
class _MockExecRes:
    success: bool
    order_id: str
    size: float
    price: float
    notional_usd: float
    fee_usd: float = 0.0
    details: dict | None = None


class _MockGradExecutor:
    def __init__(self, books_by_tok: dict, *, fail_leg2: bool = False) -> None:
        self.dry_run = True
        self.books_by_tok = books_by_tok
        self.fail_leg2 = fail_leg2
        self.snipe_calls: list[dict] = []
        self.unwind_calls: list[dict] = []

    def get_orderbook(self, token_id: str) -> dict:
        bk = self.books_by_tok.get(token_id)
        if bk is None:
            return {"bids": [], "asks": []}
        return {
            "bids": [{"price": str(px), "size": str(sz)} for px, sz in bk.bids],
            "asks": [{"price": str(px), "size": str(sz)} for px, sz in bk.asks],
            "tick_size": str(getattr(bk, "tick_size", 0.01)),
        }

    def get_market_book(self, token_id: str) -> dict:
        return self.get_orderbook(token_id)

    def get_collateral_balance(self) -> float:
        return 210.0

    def invalidate_collateral_cache(self) -> None:
        pass

    def peek_cached_fee_params(self, _cid: str, _tok: str) -> tuple[float, float]:
        return (0.0, 1.0)

    def get_token_order_version(self, _tok: str) -> int:
        return 2

    def execute_snipe_order(self, **kwargs: object) -> _MockExecRes:
        self.snipe_calls.append(dict(kwargs))
        if self.fail_leg2 and len(self.snipe_calls) == 2:
            return _MockExecRes(False, "", 0.0, 0.0, 0.0)
        notional = float(kwargs.get("notional_usd") or 0.0)
        px = float(kwargs.get("target_price") or 0.5)
        sh = round(notional / max(0.01, px), 4)
        return _MockExecRes(True, f"OID_{len(self.snipe_calls)}", sh, px, round(sh * px, 4), 0.0)

    def execute_unwind_order(self, **kwargs: object) -> dict:
        self.unwind_calls.append(dict(kwargs))
        sz = float(kwargs.get("size") or 0.0)
        px = float(kwargs.get("min_price") or 0.45) + 0.01
        return {"success": True, "matched_size": sz, "avg_price": px, "fee_usd": 0.0}


class _MockHarvester:
    def __init__(self, executor: _MockGradExecutor, *, nav_usd: float = 210.0, rb_cfg: dict | None = None) -> None:
        self.dry_run = True
        self.executor = executor
        self.live_bankroll = nav_usd
        self._last_known_collateral = nav_usd
        self.total_account_equity = nav_usd
        self.reconciled_nav_usd = nav_usd
        self._riskless_boxes_cfg = dict(rb_cfg or {})
        self._grad_tourn_hydrated = True
        self._grad_tourn_open_positions: dict = {}
        self._grad_tourn_active_quotes: dict = {}
        self._grad_tourn_seen_signal_ids: dict = {}
        self.global_halt_reasons: list = []
        self.risk_halt = False
        self.active_positions: dict = {}
        self.pending_entry_intents: dict = {}
        self.closed_positions: list = []

    def save_state(self) -> None:
        pass


class TestPCL077R0ShadowTournament32Models(unittest.TestCase):
    def test_01_32_r0_tracks_registry_graduation_and_scorecard_lockstep(self) -> None:
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 44)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 44)
        self.assertEqual(len(R0_TOURNAMENT_LIVE_SLEEVES), 44)
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(SCORECARD_TRACK_SPECS), 111)

        # Critical contract: BARBELL_R0_* sleeves MUST be disjoint from PURE_R0_CORE_SLEEVES
        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad_cfg = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))

        for idx, tid in enumerate(R0_TOURNAMENT_TRACK_IDS, start=1):
            self.assertTrue(tid.startswith(f"R0_{idx:02d}_"), f"Unexpected prefix on {tid}")
            slv = R0_TRACK_TO_LIVE_SLEEVE[tid]
            self.assertTrue(slv.startswith(f"BARBELL_R0_{idx:02d}_"))
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(slv, GRADUATED_BARBELL_SLEEVES)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)
            # PCL-109 paused 16 strictly zero-signal Wave-6 R0 tracks; PCL-116 paused 3 dead Wave-6 R0 tracks (R0_02, R0_08, R0_11)
            from scripts.barbell_shadow_arena import (
                PAUSED_PCL116_SHADOW_TRACKS,
                PAUSED_PCL134_SHADOW_TRACKS,
                PAUSED_PCL144_SHADOW_TRACKS,
                PAUSED_PCL161_SHADOW_TRACKS,
                PAUSED_PCL172_SHADOW_TRACKS,
                PAUSED_PCL178_SHADOW_TRACKS,
                PAUSED_ZERO_SIGNAL_R0_TRACKS,
                REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS,
                REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS,
            )
            if tid in (
                (
                    (
                        PAUSED_ZERO_SIGNAL_R0_TRACKS
                        | PAUSED_PCL116_SHADOW_TRACKS
                        | PAUSED_PCL134_SHADOW_TRACKS
                        | PAUSED_PCL144_SHADOW_TRACKS
                        | PAUSED_PCL161_SHADOW_TRACKS
                        | PAUSED_PCL172_SHADOW_TRACKS
                    )
                    - REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS
                    - REPAIRED_PCL174_UNPAUSED_SHADOW_TRACKS
                )
                | PAUSED_PCL178_SHADOW_TRACKS
            ):
                self.assertIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            from src.polymarket_research.r0_shadow_tournament_models import PROMOTED_LIQUID_R0_TRACK_SET
            self.assertNotIn(tid, PROMOTED_LIVE_BARBELL_TRACKS)
            _rb_77 = cfg.get("riskless_boxes") or {}
            if bool(_rb_77.get("single_leg_post_clinch_only_mode", False)) or not bool(
                _rb_77.get("enable_xm_passive_maker_canary", False)
            ):
                self.assertNotIn(tid, live_grad_cfg)
            elif tid in PROMOTED_LIQUID_R0_TRACK_SET:
                self.assertIn(tid, live_grad_cfg)
            else:
                self.assertNotIn(tid, live_grad_cfg)

            spec = BARBELL_LIVE_ELIGIBLE_SPECS[tid]
            self.assertEqual(spec["min_clusters"], 15)
            self.assertTrue(spec["require_zero_losses"])
            self.assertTrue(spec["require_lbo_positive"])

            sc = SCORECARD_TRACK_SPECS[tid]
            self.assertEqual(sc["tier"], "Tier-1 R0")
            self.assertEqual(sc["min_clusters"], 15)
            self.assertTrue(sc["require_zero_losses"])

    def test_02_equal_net_shares_min_notional_15x_stress_and_maker_anchor(self) -> None:
        bk_a = _bk("ta", 0.44, 0.46, sz=500.0)
        sw = simulate_l2_buy_exact_net_shares(bk_a, 20.0, fee_rate=0.05, fee_exponent=1.0)
        self.assertTrue(sw.filled)
        self.assertAlmostEqual(sw.net_shares, 20.0, places=4)
        self.assertGreater(sw.gross_shares, 20.0)
        self.assertGreater(sw.eff_px_15x, sw.eff_px)

        bk_dust = _bk("td", 0.03, 0.04, sz=500.0)
        sw_fail = simulate_l2_buy_exact_net_shares(bk_dust, 10.0, fee_rate=0.0)
        self.assertFalse(sw_fail.filled)
        self.assertEqual(sw_fail.reason, "LEG_BELOW_1USD_MIN_NOTIONAL")

        bk_wide_1 = _bk("m1", 0.46, 0.52, sz=500.0)
        bk_tight_2 = _bk("m2", 0.48, 0.50, sz=500.0)
        cand_mk = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="TEST_BOX",
            cluster_id="CL_1",
            factor_key="FK_1",
            event_id="EV_1",
            legs_spec=[
                {"market_id": "101", "condition_id": "0x1", "question": "Leg 1", "side": "YES", "token_id": "m1", "book": bk_wide_1, "fees_enabled": False, "fee_type": "zero_fees", "category": "zero_fees", "end_ts": 1_800_000_000.0, "tte_days": 2.0},
                {"market_id": "102", "condition_id": "0x2", "question": "Leg 2", "side": "NO", "token_id": "m2", "book": bk_tight_2, "fees_enabled": False, "fee_type": "zero_fees", "category": "zero_fees", "end_ts": 1_800_000_000.0, "tte_days": 2.0},
            ],
            nav_usd=1000.0,
        )
        self.assertIsNotNone(cand_mk)
        assert cand_mk is not None
        self.assertEqual(cand_mk["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertGreaterEqual(cand_mk["limit_px"], bk_wide_1.best_bid - 1e-9)
        self.assertLess(cand_mk["entry_px"], 0.990)
        self.assertLess(cand_mk["entry_px_15x"], 0.9985)

    def test_03_family_1_and_2_price_barriers_deadlines_ornn_quake_macro(self) -> None:
        now_ts = 1_796_600_000.0
        mkts = [
            _mkt("c90", "Will Bitcoin be above $90,000 on December 10?", "yc90", "nc90", fees_enabled=True, fee_type="crypto_fees"),
            _mkt("c95", "Will Bitcoin be above $95,000 on December 10?", "yc95", "nc95", fees_enabled=True, fee_type="crypto_fees"),
            _mkt("crng", "Will the price of Bitcoin be between $92,000 and $94,000 on December 10?", "ycr", "ncr", fees_enabled=True, fee_type="crypto_fees"),
            _mkt("nv140", "Will NVIDIA (NVDA) close above $140 on December 10?", "yn140", "nn140", res_src="https://www.nasdaq.com"),
            _mkt("nv150", "Will NVIDIA (NVDA) close above $150 on December 10?", "yn150", "nn150", res_src="https://www.nasdaq.com"),
            _mkt("bhit94", "Will Bitcoin reach $94,000 in December?", "ybh94", "nbh94", end_date="2026-12-31T23:59:59Z", start_date="2026-12-01T00:00:00Z"),
            _mkt("bhit105", "Will Bitcoin reach $105,000 in December?", "ybh105", "nbh105", end_date="2026-12-31T23:59:59Z", start_date="2026-12-01T00:00:00Z"),
            _mkt("bhit105w", "Will Bitcoin reach $105,000 by December 10?", "ybh105w", "nbh105w", end_date="2026-12-10T23:59:59Z", start_date="2026-12-02T00:00:00Z"),
            _mkt("bdip70", "Will Bitcoin dip to $70,000 in December?", "ybd70", "nbd70", end_date="2026-12-31T23:59:59Z", start_date="2026-12-01T00:00:00Z"),
            _mkt("bdip80", "Will Bitcoin dip to $80,000 in December?", "ybd80", "nbd80", end_date="2026-12-31T23:59:59Z", start_date="2026-12-01T00:00:00Z"),
            _mkt("g_fut", "Will Gold (GC) close above $2,900 on December 10?", "ygf", "ngf", res_src="https://www.cmegroup.com"),
            _mkt("g_spot", "Will Gold (XAUUSD) close above $3,000 on December 10?", "ygs", "ngs", res_src="https://www.cmegroup.com"),
        ]
        books = {
            "yc90": _bk("yc90", 0.46, 0.48), "nc90": _bk("nc90", 0.51, 0.53),
            "yc95": _bk("yc95", 0.51, 0.53), "nc95": _bk("nc95", 0.45, 0.47),
            "ycr": _bk("ycr", 0.51, 0.53), "ncr": _bk("ncr", 0.45, 0.47),
            "yn140": _bk("yn140", 0.46, 0.48), "nn140": _bk("nn140", 0.51, 0.53),
            "yn150": _bk("yn150", 0.51, 0.53), "nn150": _bk("nn150", 0.45, 0.47),
            "ybh94": _bk("ybh94", 0.46, 0.48), "nbh94": _bk("nbh94", 0.51, 0.53),
            "ybh105": _bk("ybh105", 0.49, 0.51), "nbh105": _bk("nbh105", 0.45, 0.47),
            "ybh105w": _bk("ybh105w", 0.51, 0.53), "nbh105w": _bk("nbh105w", 0.44, 0.46),
            "ybd70": _bk("ybd70", 0.51, 0.53), "nbd70": _bk("nbd70", 0.45, 0.47),
            "ybd80": _bk("ybd80", 0.46, 0.48), "nbd80": _bk("nbd80", 0.51, 0.53),
            "ygf": _bk("ygf", 0.45, 0.47), "ngf": _bk("ngf", 0.51, 0.53),
            "ygs": _bk("ygs", 0.51, 0.53), "ngs": _bk("ngs", 0.45, 0.47),
        }
        res = scan_r0_price_family_models(
            mkts, books, now_ts=now_ts, extract_tokens_fn=_extract_toks, extract_date_fn=extract_question_date_ymd
        )
        for tid in (
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
            "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
            "R0_06_UP_BARRIER_MONOTONICITY_BOX",
            "R0_07_DOWN_BARRIER_MONOTONICITY_BOX",
            "R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX",
        ):
            self.assertEqual(len(res[tid]), 1, f"Expected 1 signal for {tid}")
            self.assertEqual(res[tid][0]["execution_mode"], "R0_TAKER_BOX")
        self.assertEqual(res["R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE"][0]["asset"], "NVDA")

        ev_cal = {
            "id": "ev_cal_1",
            "markets": [
                _mkt("cal1", "Will OpenAI release GPT-6 by December 15, 2026?", "yc1", "nc1", end_date="2026-12-15T23:59:59Z"),
                _mkt("cal2", "Will OpenAI release GPT-6 by December 31, 2026?", "yc2", "nc2", end_date="2026-12-31T23:59:59Z"),
            ],
        }
        books.update({"yc1": _bk("yc1", 0.50, 0.52), "nc1": _bk("nc1", 0.45, 0.47), "yc2": _bk("yc2", 0.46, 0.48), "nc2": _bk("nc2", 0.50, 0.52)})
        self.assertIsNotNone(evaluate_r0_08_deadline_survival_event(ev_cal, books, now_ts=now_ts, extract_tokens_fn=_extract_toks))

        ev_qk = {
            "id": "ev_qk",
            "title": "How many 5.5 or above earthquakes worldwide?",
            "endDate": "2026-12-20T00:00:00Z",
            "markets": [
                _mkt("qk1", "4 to 6", "yq1", "nq1", end_date="2026-12-20T00:00:00Z", res_src="https://earthquake.usgs.gov"),
                _mkt("qk2", "7 to 9", "yq2", "nq2", end_date="2026-12-20T00:00:00Z", res_src="https://earthquake.usgs.gov"),
            ],
        }
        books.update({"yq1": _bk("yq1", 0.50, 0.52), "nq1": _bk("nq1", 0.45, 0.47), "yq2": _bk("yq2", 0.50, 0.52), "nq2": _bk("nq2", 0.45, 0.47)})
        self.assertIsNotNone(evaluate_r0_10_earthquake_ladder_event(ev_qk, books, now_ts=now_ts, parse_quake_fn=parse_earthquake_question, extract_tokens_fn=_extract_toks))

        ev_ornn = {
            "id": "ev_ornn",
            "title": "Ornn B200 December 2026",
            "endDate": "2026-12-31T23:59:59Z",
            "markets": [
                _mkt("or1", "Will the average Ornn B200 rental price in December 2026 be above $9.50?", "yo1", "no1", end_date="2026-12-31T23:59:59Z", res_src="https://data.ornn.com"),
                _mkt("or2", "Will the average Ornn B200 rental price in December 2026 be above $10.50?", "yo2", "no2", end_date="2026-12-31T23:59:59Z", res_src="https://data.ornn.com"),
            ],
        }
        books.update({"yo1": _bk("yo1", 0.46, 0.48), "no1": _bk("no1", 0.50, 0.52), "yo2": _bk("yo2", 0.50, 0.52), "no2": _bk("no2", 0.46, 0.48)})
        self.assertEqual(len(evaluate_r0_11_ornn_strike_monotonicity([ev_ornn], books, now_ts=now_ts, parse_ornn_q_fn=parse_ornn_market_question, extract_tokens_fn=_extract_toks)), 1)

        ev_mac = {
            "id": "ev_cpi",
            "endDate": "2026-12-18T14:00:00Z",
            "markets": [
                _mkt("cp1", "Will US CPI year-over-year in November be above 2.6%?", "ym1", "nm1", end_date="2026-12-18T14:00:00Z"),
                _mkt("cp2", "Will US CPI year-over-year in November be above 2.9%?", "ym2", "nm2", end_date="2026-12-18T14:00:00Z"),
            ],
        }
        books.update({"ym1": _bk("ym1", 0.45, 0.47), "nm1": _bk("nm1", 0.51, 0.53), "ym2": _bk("ym2", 0.51, 0.53), "nm2": _bk("nm2", 0.45, 0.47)})
        self.assertIsNotNone(evaluate_r0_12_macro_threshold_event(ev_mac, books, now_ts=now_ts, parse_macro_fn=_parse_macro_threshold_and_dir, extract_tokens_fn=_extract_toks))

    def test_04_family_3_and_4_negrisk_sports_soccer_esports_ufc(self) -> None:
        now_ts = 1_796_600_000.0
        books: dict[str, L2BookSnapshot] = {}

        ev_nr = {
            "id": "ev_nr3", "title": "Who wins the Prime Minister vote?", "negRisk": True, "negRiskAugmented": False,
            "markets": [
                _mkt("nr_a", "Will Candidate Alpha win?", "yna", "nna", neg_risk=True),
                _mkt("nr_b", "Will Candidate Beta win?", "ynb", "nnb", neg_risk=True),
                _mkt("nr_c", "Will Candidate Gamma win?", "ync", "nnc", neg_risk=True),
            ],
        }
        books.update({
            "yna": _bk("yna", 0.30, 0.32), "nna": _bk("nna", 0.45, 0.47),
            "ynb": _bk("ynb", 0.30, 0.32), "nnb": _bk("nnb", 0.45, 0.47),
            "ync": _bk("ync", 0.30, 0.32), "nnc": _bk("nnc", 0.66, 0.68),
        })
        nr_res = evaluate_r0_negrisk_partition_event(ev_nr, books, now_ts=now_ts, extract_tokens_fn=_extract_toks)
        self.assertIn("R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET", nr_res)
        self.assertIn("R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX", nr_res)

        ev_fed = {
            "id": "ev_fed", "title": "Fed Decision in December?", "negRisk": True, "negRiskAugmented": False,
            "markets": [
                _mkt("fd1", "No change or hike", "yfd1", "nfd1", neg_risk=True),
                _mkt("fd2", "25 bps cut", "yfd2", "nfd2", neg_risk=True),
                _mkt("fd3", "50+ bps cut", "yfd3", "nfd3", neg_risk=True),
            ],
        }
        books.update({
            "yfd1": _bk("yfd1", 0.30, 0.32), "nfd1": _bk("nfd1", 0.65, 0.67),
            "yfd2": _bk("yfd2", 0.30, 0.32), "nfd2": _bk("nfd2", 0.65, 0.67),
            "yfd3": _bk("yfd3", 0.30, 0.32), "nfd3": _bk("nfd3", 0.65, 0.67),
        })
        fed_res = evaluate_r0_negrisk_partition_event(ev_fed, books, now_ts=now_ts, extract_tokens_fn=_extract_toks)
        self.assertIn("R0_15_FED_DECISION_PARTITION_COMPLETE_BOX", fed_res)

        ev_wx_kmia = {"id": "ev_kmia", "title": "Highest temperature in Miami on Dec 10?", "negRisk": True, "markets": ev_fed["markets"]}
        self.assertEqual(evaluate_r0_negrisk_partition_event(ev_wx_kmia, books, now_ts=now_ts, extract_tokens_fn=_extract_toks), {})

        ev_wx_ok = {
            "id": "ev_wx_tokyo", "title": "Highest temperature in Tokyo on Dec 10?", "negRisk": True, "negRiskAugmented": True,
            "markets": [
                _mkt("wx1", "12°C", "ywx1", "nwx1", neg_risk=True),
                _mkt("wx2", "13°C", "ywx2", "nwx2", neg_risk=True),
            ],
        }
        books.update({"ywx1": _bk("ywx1", 0.50, 0.52), "nwx1": _bk("nwx1", 0.46, 0.48), "ywx2": _bk("ywx2", 0.50, 0.52), "nwx2": _bk("nwx2", 0.46, 0.48)})
        wx_res = evaluate_r0_negrisk_partition_event(ev_wx_ok, books, now_ts=now_ts, extract_tokens_fn=_extract_toks)
        self.assertNotIn("R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET", wx_res)
        self.assertIn("R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX", wx_res)

        ev_cnt = {
            "id": "ev_cnt", "title": "How many tweets by Elon Musk?", "negRisk": True, "negRiskAugmented": True,
            "markets": [
                _mkt("ct1", "100-119", "yct1", "nct1", neg_risk=True),
                _mkt("ct2", "120-139", "yct2", "nct2", neg_risk=True),
            ],
        }
        books.update({"yct1": _bk("yct1", 0.50, 0.52), "nct1": _bk("nct1", 0.46, 0.48), "yct2": _bk("yct2", 0.50, 0.52), "nct2": _bk("nct2", 0.46, 0.48)})
        self.assertIn("R0_17_COUNT_PARTITION_DISJOINT_NO_PAIR_BOX", evaluate_r0_negrisk_partition_event(ev_cnt, books, now_ts=now_ts, extract_tokens_fn=_extract_toks))

        ev_soc = {
            "id": "ev_soc", "title": "Arsenal vs. Chelsea", "negRisk": True, "negRiskAugmented": False,
            "markets": [
                _mkt("sc1", "Will Arsenal win?", "ysc1", "nsc1", neg_risk=True, game_start="2026-12-09T20:00:00Z"),
                _mkt("sc2", "Will Arsenal vs. Chelsea end in a draw?", "ysc2", "nsc2", neg_risk=True, game_start="2026-12-09T20:00:00Z"),
                _mkt("sc3", "Will Chelsea win?", "ysc3", "nsc3", neg_risk=True, game_start="2026-12-09T20:00:00Z"),
            ],
        }
        books.update({
            "ysc1": _bk("ysc1", 0.30, 0.32), "nsc1": _bk("nsc1", 0.65, 0.67),
            "ysc2": _bk("ysc2", 0.30, 0.32), "nsc2": _bk("nsc2", 0.65, 0.67),
            "ysc3": _bk("ysc3", 0.30, 0.32), "nsc3": _bk("nsc3", 0.65, 0.67),
        })
        self.assertIn("R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY", evaluate_r0_negrisk_partition_event(ev_soc, books, now_ts=now_ts, extract_tokens_fn=_extract_toks))

        ev_nba = {
            "id": "ev_nba", "title": "Celtics vs. Knicks", "league": "NBA",
            "markets": [
                _mkt("nb_ml", "Celtics vs. Knicks", "ynb_ml", "nnb_ml", outcomes=["Celtics", "Knicks"], smt="moneyline", game_start="2026-12-09T00:30:00Z"),
                _mkt("nb_sp6", "Spread: Celtics (-6.5)", "ynb_s6", "nnb_s6", outcomes=["Celtics", "Knicks"], smt="spreads", game_start="2026-12-09T00:30:00Z"),
                _mkt("nb_sp2", "Spread: Celtics (-2.5)", "ynb_s2", "nnb_s2", outcomes=["Celtics", "Knicks"], smt="spreads", game_start="2026-12-09T00:30:00Z"),
                _mkt("nb_sp3i", "Spread: Celtics (-3.0)", "ynb_s3i", "nnb_s3i", outcomes=["Celtics", "Knicks"], smt="spreads", game_start="2026-12-09T00:30:00Z"),
                _mkt("nb_t1", "O/U 220.5", "ynb_t1", "nnb_t1", outcomes=["Over", "Under"], smt="totals", game_start="2026-12-09T00:30:00Z"),
                _mkt("nb_t2", "O/U 226.5", "ynb_t2", "nnb_t2", outcomes=["Over", "Under"], smt="totals", game_start="2026-12-09T00:30:00Z"),
            ],
        }
        books.update({
            "ynb_ml": _bk("ynb_ml", 0.45, 0.47), "nnb_ml": _bk("nnb_ml", 0.51, 0.53),
            "ynb_s6": _bk("ynb_s6", 0.51, 0.53), "nnb_s6": _bk("nnb_s6", 0.45, 0.47),
            "ynb_s2": _bk("ynb_s2", 0.45, 0.47), "nnb_s2": _bk("nnb_s2", 0.51, 0.53),
            "ynb_s3i": _bk("ynb_s3i", 0.10, 0.12), "nnb_s3i": _bk("nnb_s3i", 0.10, 0.12),
            "ynb_t1": _bk("ynb_t1", 0.45, 0.47), "nnb_t1": _bk("nnb_t1", 0.51, 0.53),
            "ynb_t2": _bk("ynb_t2", 0.51, 0.53), "nnb_t2": _bk("nnb_t2", 0.45, 0.47),
        })
        sp_res = evaluate_r0_us_sports_and_alt_trees([ev_nba], books, now_ts=now_ts, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(sp_res["R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"]), 1)
        self.assertEqual(len(sp_res["R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX"]), 1)
        self.assertEqual(len(sp_res["R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX"]), 1)

        soc_pair = {
            "event_id": "ev_rm", "title": "Real Madrid vs. Getafe", "home_team": "Real Madrid", "away_team": "Getafe",
            "game_start_ts": now_ts + 86400.0,
            "ml_markets": [
                _mkt("rm_ml", "Will Real Madrid win?", "yrm", "nrm"),
                _mkt("rm_drw", "Will Real Madrid vs. Getafe end in a draw?", "yrm_d", "nrm_d"),
                _mkt("rm_aw", "Will Getafe win?", "yrm_a", "nrm_a"),
            ],
            "submarkets": [
                _mkt("rm_h05", "Spread: Real Madrid (-0.5)", "yrm_h", "nrm_h", outcomes=["Real Madrid", "Getafe"], smt="spreads"),
                _mkt("rm_btts", "Both Teams to Score", "yrm_b", "nrm_b", outcomes=["Yes", "No"], smt="both_teams_to_score"),
                _mkt("rm_o15", "O/U 1.5", "yrm_o", "nrm_o", outcomes=["Over", "Under"], smt="totals"),
            ],
        }
        books.update({
            "yrm": _bk("yrm", 0.51, 0.53), "nrm": _bk("nrm", 0.45, 0.47),
            "yrm_d": _bk("yrm_d", 0.24, 0.26), "nrm_d": _bk("nrm_d", 0.74, 0.76),
            "yrm_a": _bk("yrm_a", 0.20, 0.22), "nrm_a": _bk("nrm_a", 0.78, 0.80),
            "yrm_h": _bk("yrm_h", 0.45, 0.47), "nrm_h": _bk("nrm_h", 0.51, 0.53),
            "yrm_b": _bk("yrm_b", 0.51, 0.53), "nrm_b": _bk("nrm_b", 0.45, 0.47),
            "yrm_o": _bk("yrm_o", 0.45, 0.47), "nrm_o": _bk("nrm_o", 0.51, 0.53),
        })
        sc_tree_res = evaluate_r0_soccer_paired_trees([soc_pair], books, now_ts=now_ts, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(sc_tree_res["R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY"]), 1)
        self.assertEqual(len(sc_tree_res["R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX"]), 1)

        ev_esp_pre = {
            "id": "esp_pre", "title": "Counter-Strike: Vitality vs G2 (BO3)",
            "markets": [
                _mkt("ep_ml", "Vitality vs G2", "yep_m", "nep_m", outcomes=["Vitality", "G2"], smt="moneyline", game_start="2026-12-09T18:00:00Z"),
                _mkt("ep_hc", "Map Handicap: Vitality (-1.5)", "yep_h", "nep_h", outcomes=["Vitality", "G2"], smt="spreads", game_start="2026-12-09T18:00:00Z"),
            ],
        }
        ev_esp_live = {
            "id": "esp_live", "title": "Valorant: Sentinels vs Fnatic (BO3)", "_is_inplay": True,
            "markets": [
                _mkt("el_m1", "Map 1 Winner", "yel1", "nel1", outcomes=["Sentinels", "Fnatic"], closed=True, uma="resolved", outcome_prices=[1.0, 0.0]),
                _mkt("el_hc", "Map Handicap: Sentinels (-1.5)", "yel2", "nel2", outcomes=["Sentinels", "Fnatic"], smt="map_handicap"),
                _mkt("el_ov", "Total Maps O/U 2.5", "yelo", "nelo", outcomes=["Over", "Under"], smt="totals"),
            ],
        }
        books.update({
            "yep_m": _bk("yep_m", 0.45, 0.47), "nep_m": _bk("nep_m", 0.51, 0.53),
            "yep_h": _bk("yep_h", 0.51, 0.53), "nep_h": _bk("nep_h", 0.45, 0.47),
            "yel2": _bk("yel2", 0.51, 0.53), "nel2": _bk("nel2", 0.45, 0.47),
            "yelo": _bk("yelo", 0.51, 0.53), "nelo": _bk("nelo", 0.45, 0.47),
        })
        esp_res = evaluate_r0_esports_boxes([ev_esp_pre, ev_esp_live], books, now_ts=now_ts, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(esp_res["R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE"]), 1)
        self.assertEqual(len(esp_res["R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX"]), 1)

        ev_ufc = {
            "id": "ev_ufc", "title": "UFC 320: Pereira vs Ankalaev",
            "markets": [
                _mkt("uf_ml", "Pereira vs Ankalaev", "yuf_m", "nuf_m", outcomes=["Pereira", "Ankalaev"], smt="moneyline", game_start="2026-12-09T03:00:00Z"),
                _mkt("uf_d", "Will the fight go the distance?", "yuf_d", "nuf_d", game_start="2026-12-09T03:00:00Z"),
                _mkt("uf_ko", "Will Pereira win by KO or TKO?", "yuf_k", "nuf_k", game_start="2026-12-09T03:00:00Z"),
            ],
        }
        books.update({
            "yuf_m": _bk("yuf_m", 0.45, 0.47), "nuf_m": _bk("nuf_m", 0.51, 0.53),
            "yuf_d": _bk("yuf_d", 0.51, 0.53), "nuf_d": _bk("nuf_d", 0.45, 0.47),
            "yuf_k": _bk("yuf_k", 0.51, 0.53), "nuf_k": _bk("nuf_k", 0.45, 0.47),
        })
        self.assertEqual(len(evaluate_r0_26_ufc_combat_trees([ev_ufc], books, now_ts=now_ts, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks)), 1)

    def test_05_family_5_and_6_deterministic_clinch_locks_and_duplicate_parity(self) -> None:
        now_ts = 1_796_600_000.0
        books: dict[str, L2BookSnapshot] = {}

        ev_ornn = {
            "id": "ev_o27", "title": "Ornn H100 December 2026",
            "markets": [_mkt("o27", "Will the average Ornn H100 rental price in December 2026 be above $6.00?", "yo27", "no27", end_date="2026-12-31T23:59:59Z", res_src="https://data.ornn.com")],
        }
        ornn_snap = {"H100": {"spot": 10.0, "history": [(f"2026-12-{d:02d}", 10.0) for d in range(1, 21)]}}
        books.update({"yo27": _bk("yo27", 0.96, 0.98), "no27": _bk("no27", 0.01, 0.03)})
        r27 = evaluate_r0_27_ornn_arithmetic_floor_locks([ev_ornn], ornn_snap, books, now_ts=1_797_950_000.0, parse_ornn_q_fn=parse_ornn_market_question, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(r27), 1)
        self.assertEqual(r27[0]["side"], "YES")

        ev_q28 = {
            "id": "ev_q28", "title": "How many 5.5 or above earthquakes worldwide?",
            "startDate": "2026-12-01T00:00:00Z", "endDate": "2026-12-15T00:00:00Z",
            "markets": [_mkt("q28", "1 to 3", "yq28", "nq28", start_date="2026-12-01T00:00:00Z", end_date="2026-12-15T00:00:00Z", res_src="https://earthquake.usgs.gov")],
        }
        quakes = [(now_ts - 86400.0 * k, 5.7) for k in range(1, 6)]
        books.update({"yq28": _bk("yq28", 0.01, 0.03), "nq28": _bk("nq28", 0.96, 0.98)})
        r28 = evaluate_r0_28_usgs_exceeded_count_locks([ev_q28], quakes, books, now_ts=now_ts, parse_quake_fn=parse_earthquake_question, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(r28), 1)
        self.assertEqual(r28[0]["side"], "NO")

        ev_x29 = {
            "id": "ev_x29", "title": "Elon Musk # tweets December 4 - December 11?", "endDate": "2026-12-11T11:53:20Z",
            "markets": [_mkt("x29", "100-119", "yx29", "nx29", end_date="2026-12-11T11:53:20Z", res_src="https://xtracker.polymarket.com")],
        }
        x_wins = [{"handle": "elonmusk", "title": "Elon Musk tweets Dec 4 - Dec 11", "end_ts": 1_796_990_000.0, "current_count": 140}]
        books.update({"yx29": _bk("yx29", 0.01, 0.03), "nx29": _bk("nx29", 0.96, 0.98)})
        r29 = evaluate_r0_29_xtracker_exceeded_count_locks(
            [ev_x29], x_wins, books, now_ts=now_ts, match_xtracker_fn=match_xtracker_window,
            parse_count_bounds_fn=parse_count_bucket_bounds, extract_tokens_fn=_extract_toks,
        )
        self.assertEqual(len(r29), 1)
        self.assertEqual(r29[0]["side"], "NO")

        wx_ok = _mkt("wx30", "Will the highest temperature in Tokyo be 12°C or below on December 7?", "ywx30", "nwx30", res_src="https://aviationweather.gov/api/data/metar?ids=RJTT")
        wx_maint = _mkt("wx30m", "Will the highest temperature in Chicago be 30°F or below on December 7?", "ywxm", "nwxm", res_src="https://aviationweather.gov/api/data/metar?ids=KORD")
        metar_obs = {
            "RJTT": {"2026-12-07": {"max_c": 14.2, "second_max_c": 14.0, "latest_c": 14.0, "local_hour": 14.5, "obs_count": 5, "has_maintenance_flag": False}},
            "KORD": {"2026-12-07": {"max_c": 5.0, "second_max_c": 5.0, "latest_c": 5.0, "local_hour": 14.0, "obs_count": 5, "has_maintenance_flag": True}},
        }
        books.update({"ywx30": _bk("ywx30", 0.01, 0.03), "nwx30": _bk("nwx30", 0.96, 0.98), "ywxm": _bk("ywxm", 0.01, 0.03), "nwxm": _bk("nwxm", 0.96, 0.98)})
        r30 = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_ok, wx_maint], metar_obs, GLOBAL_WEATHER_STATIONS, books, now_ts=now_ts,
            parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c, extract_date_fn=extract_question_date_ymd, extract_tokens_fn=_extract_toks,
        )
        self.assertEqual(len(r30), 1)
        self.assertEqual(r30[0]["station"], "RJTT")

        espn_g = [{
            "event_id": "g_fin_1", "league": "NBA", "game_state": "FINAL", "three_way": False,
            "start_ts": now_ts - 5.0 * 3600.0, "home_short": "Celtics", "home_name": "Boston Celtics",
            "away_short": "Lakers", "away_name": "Los Angeles Lakers", "home_score": 114, "away_score": 102,
        }]
        ev_fin = {
            "id": "ev_fin", "title": "Lakers vs. Celtics",
            "markets": [_mkt("fin_m", "Celtics vs. Lakers", "yfin", "nfin", outcomes=["Celtics", "Lakers"], smt="moneyline", game_start="2026-12-06T18:35:00Z")],
        }
        books.update({"yfin": _bk("yfin", 0.96, 0.98), "nfin": _bk("nfin", 0.01, 0.03)})
        r31 = evaluate_r0_31_official_final_scoreboard_bonds(
            espn_g, [ev_fin], books, now_ts=now_ts, match_game_fn=match_game_to_event_title,
            resolve_pol_fn=resolve_sports_outcome0_sharp_prob, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks,
        )
        self.assertEqual(len(r31), 1)
        self.assertEqual(r31[0]["side"], "YES")

        dup1 = _mkt("dup_a", "Will Bitcoin reach $110,000 before January 1, 2027?", "yda", "nda", end_date="2026-12-31T23:59:59Z")
        dup2 = _mkt("dup_b", "Will Bitcoin reach $110,000 before January 1, 2027?", "ydb", "ndb", end_date="2026-12-31T23:59:59Z")
        books.update({"yda": _bk("yda", 0.45, 0.47), "nda": _bk("nda", 0.51, 0.53), "ydb": _bk("ydb", 0.51, 0.53), "ndb": _bk("ndb", 0.45, 0.47)})
        r32 = evaluate_r0_32_cross_event_duplicate_parity([dup1, dup2], books, now_ts=now_ts, parse_json_list_fn=_parse_jlist, extract_tokens_fn=_extract_toks)
        self.assertEqual(len(r32), 1)

    def test_06_challenger_red_team_p0_p1_regressions(self) -> None:
        pc_dn = parse_r0_price_contract("Will Bitcoin hit $80,000 in December?", "What price will Bitcoin hit?", "↓ $80,000")
        self.assertIsNotNone(pc_dn)
        assert pc_dn is not None
        self.assertEqual(pc_dn["kind"], "TOUCH_DOWN")
        pc_sp = parse_r0_price_contract("Will Bitcoin hit $85,000 in December?", spot_price=98_000.0)
        self.assertIsNotNone(pc_sp)
        assert pc_sp is not None
        self.assertEqual(pc_sp["kind"], "TOUCH_DOWN")

        self.assertEqual(_detect_asset_symbol("Will ETH be above $4,000 on Coinbase?"), ("ETH", "CRYPTO"))
        self.assertEqual(_detect_asset_symbol("Will AMD close above $160 on Nasdaq?"), ("", ""))
        self.assertIsNone(parse_r0_price_contract("Will Bitcoin ETF inflows be above $500M?"))

        m2y = parse_r0_macro_threshold_and_stem("Will the 2-year Treasury yield be above 4.2%?")
        m10y = parse_r0_macro_threshold_and_stem("Will the 10-year Treasury yield be above 4.5%?")
        self.assertIsNotNone(m2y)
        self.assertIsNotNone(m10y)
        assert m2y is not None and m10y is not None
        self.assertNotEqual(m2y[0], m10y[0])
        mnfp = parse_r0_macro_threshold_and_stem("Will US nonfarm payrolls be above -50k?")
        self.assertIsNotNone(mnfp)
        assert mnfp is not None
        self.assertAlmostEqual(mnfp[1], -50_000.0)

        self.assertFalse(_team_eq("Michigan", "Michigan State"))
        self.assertFalse(_team_eq("Manchester", "Manchester City"))
        self.assertTrue(_team_eq("Real Madrid CF", "Real Madrid"))

        now_ts = 1_796_600_000.0
        ev_xt_bad = {
            "id": "ev_xt_b", "title": "Elon Musk # tweets December 4 - December 11?", "endDate": "2026-12-11T11:53:20Z",
            "markets": [_mkt("xt500", "Will Elon Musk post 500+ tweets December 4-11, 2026?", "yxt", "nxt", end_date="2026-12-11T11:53:20Z", res_src="https://xtracker.polymarket.com")],
        }
        x_wins = [{"handle": "elonmusk", "title": "Elon Musk tweets Dec 4 - Dec 11", "end_ts": 1_796_990_000.0, "current_count": 30}]
        bks = {"yxt": _bk("yxt", 0.05, 0.07), "nxt": _bk("nxt", 0.92, 0.94)}
        self.assertEqual(
            evaluate_r0_29_xtracker_exceeded_count_locks(
                [ev_xt_bad], x_wins, bks, now_ts=now_ts, match_xtracker_fn=match_xtracker_window,
                parse_count_bounds_fn=parse_count_bucket_bounds, extract_tokens_fn=_extract_toks,
            ),
            [],
        )

        m_inv = {"outcomes": '["No", "Yes"]', "clobTokenIds": '["tok_no_0", "tok_yes_1"]'}
        self.assertEqual(extract_verified_yes_no_tokens(m_inv), ("tok_yes_1", "tok_no_0"))
        bk_z1 = _bk("z1", 0.04, 0.06, sz=2000.0)
        bk_z2 = _bk("z2", 0.91, 0.93, sz=2000.0)
        cand_z = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="ZONE_TEST", cluster_id="CZ", factor_key="FZ", event_id="EZ",
            legs_spec=[
                {"market_id": "z_a", "side": "YES", "token_id": "z1", "book": bk_z1, "fees_enabled": False, "fee_type": "zero_fees", "end_ts": now_ts + 86400, "tte_days": 1.0},
                {"market_id": "z_b", "side": "NO", "token_id": "z2", "book": bk_z2, "fees_enabled": False, "fee_type": "zero_fees", "end_ts": now_ts + 86400, "tte_days": 1.0},
            ],
            nav_usd=2000.0,
        )
        if cand_z and cand_z["execution_mode"] == "R0_MAKER_ANCHOR_BOX" and cand_z["token_id"] == "z1":
            self.assertNotAlmostEqual(cand_z["limit_px"], 0.041, places=4)

    def test_07_barbell_shadow_arena_e2e_cycle_maker_anchor_settlement_and_zero_loss_gate(self) -> None:
        now_ts = 1_796_600_000.0
        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=1000.0, paused_tracks=())

            # Cycle 1: Open R0_01 Taker Box (c90 YES + c95 NO) AND post R0_02 Maker Anchor Box (nv140 YES wide + nv150 NO tight)
            crypto_mkts = [
                _mkt("c90", "Will Bitcoin be above $90,000 on December 10?", "yc90", "nc90"),
                _mkt("c95", "Will Bitcoin be above $95,000 on December 10?", "yc95", "nc95"),
            ]
            eq_mkts = [
                {**_mkt("nv140", "Will NVIDIA (NVDA) close above $140 on December 10?", "yn140", "nn140", res_src="https://www.nasdaq.com"), "volume24hr": 500.0},
                {**_mkt("nv150", "Will NVIDIA (NVDA) close above $150 on December 10?", "yn150", "nn150", res_src="https://www.nasdaq.com"), "volume24hr": 500.0},
            ]
            books_c1 = {
                "yc90": _bk("yc90", 0.45, 0.47), "nc90": _bk("nc90", 0.51, 0.53),
                "yc95": _bk("yc95", 0.51, 0.53), "nc95": _bk("nc95", 0.45, 0.47),
                "yn140": _bk("yn140", 0.46, 0.53), "nn140": _bk("nn140", 0.51, 0.53),
                "yn150": _bk("yn150", 0.50, 0.52), "nn150": _bk("nn150", 0.47, 0.49),
            }
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books_c1,
                deribit_snap={},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                crypto_markets=crypto_mkts,
                equity_markets=eq_mkts,
            )
            tr_01 = arena.state["tracks"]["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"]
            tr_02 = arena.state["tracks"]["R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE"]
            self.assertEqual(len(tr_01["open_positions"]), 1)
            self.assertEqual(len(tr_02["resting_quotes"]), 1)

            # Cycle 2: Anchor on nv140 YES gets hit (ask drops to 0.46 <= limit_px) while nv150 NO hedge sweeps cleanly!
            books_c2 = dict(books_c1)
            books_c2["yn140"] = _bk("yn140", 0.45, 0.46)
            arena._process_resting_quotes(books_c2, now_ts + 30.0)
            self.assertEqual(len(tr_02["resting_quotes"]), 0)
            self.assertEqual(len(tr_02["open_positions"]), 1)

            # Cycle 3: D-001 Dispute Hold on R0_01 (Leg 1 disputed -> stays OPEN!), while R0_02 settles in corridor double-win ($2.00)!
            meta_disputed_and_corridor = {
                "c90": {"closed": False, "umaResolutionStatus": "disputed", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
                "c95": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                "nv140": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
                "nv150": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
            }
            settled_n = arena._settle_open_positions(now_ts + 3600.0, meta_disputed_and_corridor)
            self.assertEqual(settled_n, 1)
            self.assertEqual(len(tr_01["open_positions"]), 1)  # Disputed leg held safely!
            self.assertEqual(len(tr_02["closed_trades"]), 1)
            self.assertEqual(tr_02["closed_trades"][0]["exit_reason"], "SETTLED_R0_CORRIDOR_DOUBLE_WIN")
            self.assertAlmostEqual(tr_02["closed_trades"][0]["box_payout_per_share"], 2.0, places=4)
            self.assertGreater(tr_02["closed_trades"][0]["realized_pnl_usd"], 15.0)

            # Cycle 4: c90 dispute resolves cleanly to [0, 1] (BTC = $88k -> c90 YES=0, c95 NO=1 -> normal $1.00 box!)
            meta_resolved = {
                "c90": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                "c95": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
            }
            self.assertEqual(arena._settle_open_positions(now_ts + 7200.0, meta_resolved), 1)
            self.assertEqual(len(tr_01["open_positions"]), 0)
            self.assertEqual(tr_01["closed_trades"][0]["exit_reason"], "SETTLED_R0_BOX")
            self.assertAlmostEqual(tr_01["closed_trades"][0]["box_payout_per_share"], 1.0, places=4)
            self.assertGreater(tr_01["closed_trades"][0]["realized_pnl_usd"], 0.0)
            self.assertGreater(tr_01["closed_trades"][0]["realized_pnl_15x_usd"], 0.0)

            # Graduation Gate: 15 zero-loss clusters -> ELIGIBLE; add 1 loss -> REJECTED!
            pure_wins = [
                {"cluster_id": f"CL_{i}", "realized_pnl_usd": 1.25, "realized_pnl_15x_usd": 0.95, "outcome": 1.0, "p_model": 1.0}
                for i in range(15)
            ]
            g_ok = grade_barbell_track("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE", pure_wins)
            self.assertEqual(g_ok["verdict"], "READY_FOR_OWNER_REVIEW")
            self.assertTrue(g_ok["checks"]["zero_losses_ok"])

            ev_ok = evaluate_barbell_tournament_graduation(
                {
                    "started_ts": now_ts - 86400.0,
                    "updated_ts": now_ts,
                    "tracks": {
                        "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": {
                            "closed_trades": pure_wins,
                            "open_positions": {},
                            "resting_quotes": {},
                        }
                    },
                },
                now_ts=now_ts,
            )
            self.assertIn("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE", ev_ok["ready_tracks"])

            contaminated = list(pure_wins) + [
                {"cluster_id": "CL_BAD", "realized_pnl_usd": -0.05, "realized_pnl_15x_usd": -0.08, "outcome": 0.0, "p_model": 1.0}
            ]
            g_bad = grade_barbell_track("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE", contaminated)
            self.assertNotEqual(g_bad["verdict"], "GRADUATE_CANDIDATE")
            self.assertFalse(g_bad["checks"]["zero_losses_ok"])
            ev_bad = evaluate_barbell_tournament_graduation(
                {
                    "started_ts": now_ts - 86400.0,
                    "updated_ts": now_ts,
                    "tracks": {
                        "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": {
                            "closed_trades": contaminated,
                            "open_positions": {},
                            "resting_quotes": {},
                        }
                    },
                },
                now_ts=now_ts,
            )
            self.assertNotIn("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE", ev_bad["ready_tracks"])

    def test_08_live_executor_2leg_r0_box_paired_settlement_unwind_and_sub500_3leg_quarantine(self) -> None:
        # 1. Verify all 32 R0 tracks & sleeves are Scenario-Wall exempt and never resolve to UNKNOWN
        for tid in R0_TOURNAMENT_TRACK_IDS:
            slv = R0_TRACK_TO_LIVE_SLEEVE[tid]
            self.assertIn(tid, _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES)
            self.assertIn(slv, _NON_R0_SCENARIO_WALL_EXEMPT_SLEEVES)
            fac, direc = resolve_non_r0_macro_factor_direction({"track_id": tid, "live_sleeve": slv, "cluster_id": f"C_{tid}"})
            self.assertNotEqual(fac, "UNKNOWN")
            self.assertEqual(direc, "NEUTRAL")

        now_f = 1_796_600_000.0
        books = {
            "t_a": _bk("t_a", 0.45, 0.47, ts=now_f),
            "t_b": _bk("t_b", 0.45, 0.47, ts=now_f),
            "t_c": _bk("t_c", 0.30, 0.31, ts=now_f),
        }
        v8_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": [
                "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                "R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET",
            ],
            "graduated_tournament_signal_max_age_sec": 120.0,
        }

        with tempfile.TemporaryDirectory() as tmp:
            sig_path = Path(tmp) / "live_graduated_signals.jsonl"
            dir_path = Path(tmp) / "dir_empty.jsonl"
            sig_3leg = {
                "source": "BARBELL",
                "ts": now_f,
                "emitted_ts": now_f,
                "ttl_sec": 120.0,
                "track_id": "R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET",
                "signal_id": "SIG_3LEG_SUB500",
                "market_id": "m_1", "condition_id": "0x1", "event_id": "ev_nr", "cluster_id": "R0_NR:ev_nr",
                "side": "YES", "token_id": "t_a", "execution_mode": "R0_TAKER_BOX", "r0_structure": "MULTI_LEG_BOX",
                "p_side_model": 1.0, "edge_bps": 600.0, "tte_days": 2.0, "end_ts": now_f + 172800.0,
                "suggested_notional_usd": 9.0,
                "legs": [
                    {"market_id": "m_1", "condition_id": "0x1", "side": "YES", "token_id": "t_a"},
                    {"market_id": "m_2", "condition_id": "0x2", "side": "YES", "token_id": "t_b"},
                    {"market_id": "m_3", "condition_id": "0x3", "side": "YES", "token_id": "t_c"},
                ],
            }
            sig_2leg = {
                "source": "BARBELL",
                "ts": now_f,
                "emitted_ts": now_f,
                "ttl_sec": 120.0,
                "track_id": "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
                "signal_id": "SIG_2LEG_OK",
                "market_id": "m_lo", "condition_id": "0x10", "event_id": "ev_btc", "cluster_id": "R0_01:BTC",
                "side": "YES", "token_id": "t_a", "execution_mode": "R0_TAKER_BOX", "r0_structure": "MULTI_LEG_BOX",
                "p_side_model": 1.0, "edge_bps": 570.0, "tte_days": 2.0, "end_ts": now_f + 172800.0,
                "suggested_notional_usd": 9.0,
                "legs": [
                    {"market_id": "m_lo", "condition_id": "0x10", "side": "YES", "token_id": "t_a", "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_f + 172800.0},
                    {"market_id": "m_hi", "condition_id": "0x20", "side": "NO", "token_id": "t_b", "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_f + 172800.0},
                ],
            }
            sig_path.write_text(json.dumps(sig_3leg) + "\n" + json.dumps(sig_2leg) + "\n", encoding="utf-8")

            ex = _MockGradExecutor(books)
            v8_cfg["graduated_wave1_allowed_barbell_tracks"] = list(v8_cfg["barbell_graduated_tracks"])
            harv = _MockHarvester(ex, nav_usd=210.0, rb_cfg=v8_cfg)  # < $500 NAV -> 3-leg quarantined, 2-leg executed!
            res = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_f + 1.0,
                barbell_signals_path=sig_path,
                directional_signals_path=dir_path,
                meta_fetcher=lambda _mid: {"closed": False, "umaResolutionStatus": ""},
            )
            act_names = [a["action"] for a in res["actions"]]
            self.assertIn("R0_MULTILEG_SUB500_QUARANTINE", act_names)
            self.assertIn("R0_TAKER_BOX_OPENED", act_names)
            self.assertEqual(res["open_positions"], 2)

            # Settle Leg 1 (m_lo -> losing leg [0, 1]) while m_hi is still open -> ZERO fake loss records!
            meta_step1 = {
                "m_lo": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                "m_hi": {"closed": False, "umaResolutionStatus": ""},
            }
            res_s1 = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_f + 400.0,
                barbell_signals_path=sig_path,
                directional_signals_path=dir_path,
                meta_fetcher=lambda m_id: meta_step1[m_id],
            )
            self.assertIn("R0_BOX_LEG1_SETTLED_AWAITING_PARTNER", [a["action"] for a in res_s1["actions"]])
            self.assertEqual(len(harv.closed_positions), 0)

            # Settle Leg 2 (m_hi -> winning leg [0, 1] on NO side!) -> SINGLE combined positive R0_BOX_SETTLED record!
            meta_step2 = {
                "m_lo": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                "m_hi": {"closed": True, "umaResolutionStatus": "resolved", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
            }
            res_s2 = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_f + 800.0,
                barbell_signals_path=sig_path,
                directional_signals_path=dir_path,
                meta_fetcher=lambda m_id: meta_step2[m_id],
            )
            self.assertIn("R0_BOX_SETTLED", [a["action"] for a in res_s2["actions"]])
            self.assertEqual(len(harv.closed_positions), 1)
            self.assertIn("R0_BOX_SETTLED", str(harv.closed_positions[0].get("exit_reason") or harv.closed_positions[0].get("close_reason") or ""))
            self.assertGreater(harv.closed_positions[0]["net_pnl_usd"], 0.0)

            # Verify fail-closed Leg-1 unwind if Leg-2 FOK fails!
            sig_fail2 = dict(sig_2leg, signal_id="SIG_FAIL_LEG2", ts=now_f + 900.0, emitted_ts=now_f + 900.0)
            sig_path.write_text(json.dumps(sig_fail2) + "\n", encoding="utf-8")
            ex_f2 = _MockGradExecutor(books, fail_leg2=True)
            harv_f2 = _MockHarvester(ex_f2, nav_usd=210.0, rb_cfg=v8_cfg)
            res_f2 = step_v14_graduated_tournament_orchestrator(
                harv_f2,
                now_ts=now_f + 901.0,
                barbell_signals_path=sig_path,
                directional_signals_path=dir_path,
                meta_fetcher=lambda _mid: {"closed": False, "umaResolutionStatus": ""},
            )
            self.assertIn("R0_BOX_LEG1_UNWOUND", [a["action"] for a in res_f2["actions"]])
            self.assertEqual(len(ex_f2.unwind_calls), 1)

    def test_09_manifest_zero_trust_permission_gate_and_ast_cleanliness(self) -> None:
        self.assertIn("src/polymarket_research/r0_shadow_tournament_models.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl077_r0_shadow_tournament_32_models.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl077_r0_shadow_tournament_32_models.py", LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertFalse(any(p.startswith("src/directional_alpha/") for p in DEPLOY_MANIFEST))

        changed_files = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            "tests/test_pcl077_r0_shadow_tournament_32_models.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        gate = PermissionGate()
        ok, reasons = gate.inspect_candidate_diff(
            changed_files=changed_files,
            diff_text="+PCL-077 Wave-6 Pure-R0 32 Shadow Tournament Models R0_01..R0_32\n",
        )
        self.assertTrue(ok, f"PermissionGate rejected candidate diff: {reasons}")
        self.assertEqual(reasons, [])

        for rel_py in changed_files:
            if rel_py.endswith(".py"):
                undef = _find_undefined_names(rel_py)
                self.assertEqual(undef, [], f"Undefined AST symbols in {rel_py}: {undef}")


if __name__ == "__main__":
    unittest.main()
