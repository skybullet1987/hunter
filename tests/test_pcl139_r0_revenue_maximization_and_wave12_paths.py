#!/usr/bin/env python3
"""
PCL-139 Regression & Adversarial Verification Suite (Track A + Track B Pure-R0 Revenue Maximization):
  1. 102-track / 44-R0 lockstep registry, `PermissionGate` config & diff compliance, and 3-tier
     Owner-authorized Pure-R0 concentration ladder (`15.0%` held/weather, `25.0%` `<=12h` non-weather
     dominance boxes, `35.0%` `<5s` atomic `mergePositions` / `NegRiskAdapter.convertPositions` across
     ALL NAV tiers) inside a decoupled `88%` Pure-R0 capital pool.
  2. Live execution unblocks: non-R0 `45%` Barbell cap isolation, resting non-R0 quote preemption,
     L2 depth-aware `q_r0` auto-trimming, `$1.03` cheap-wing share auto-upsize, wide-anchor + tight-hedge
     spread reporting, fee-bearing `2.25x` depth parity, `>=50s` live signal re-emission during `900s`
     shadow quote TTL, Harvester `D1` empty-ask WS -> REST fallback, `_is_xm_passive_mkr` fee unblocker,
     and effective game-completion `$0.9990` clinch horizon unlock.
  3. Wave-12 Pure-R0 revenue tracks (`R0_41`..`R0_44`) mathematical payoff & adversarial validation:
     - `R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX` (`.5` subperiod totals, team totals, subperiod spreads)
     - `R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT` (`m=3` wallet-inventory upgrade + `free_tail_yes_tokens` passive `0%`-fee SELL recycler)
     - `R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX` (standalone vs `NegRisk` exact parity)
     - `R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD` (`min_size <= 50`, `$25+/d` reward band + `<5s` `CTF.mergePositions`)
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot, TRACK_IDS  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    PROMOTED_LIQUID_R0_TRACKS,
    PROMOTED_LIQUID_R0_TRACK_SET,
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TRACK_TO_LIVE_SLEEVE,
    evaluate_r0_41_subperiod_and_team_total_corridor_boxes,
    evaluate_r0_42_negrisk_favorite_triple_and_tail_convert,
    evaluate_r0_43_cross_structure_standalone_negrisk_parity_boxes,
    evaluate_r0_44_hedged_lp_reward_complete_set_shield,
    evaluate_r0_multi_leg_box,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    check_per_event_concentration_cap,
    resolve_sll_effective_max_bid_px,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.tournament_graduation_evaluator import BARBELL_LIVE_ELIGIBLE_SPECS  # noqa: E402

TEST_REL = "tests/test_pcl139_r0_revenue_maximization_and_wave12_paths.py"
NRM_64 = "b2c3d4e5f60718293a4b5c6d7e8f90112233445566778899aabbccddeeff0011"
NEW_WAVE12_R0_TRACKS = (
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
)


def _bk(tok: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _raw_book(tok: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> Dict[str, Any]:
    return {
        "asset_id": tok,
        "bids": [{"price": f"{bid:.4f}", "size": f"{sz:.2f}"}],
        "asks": [{"price": f"{ask:.4f}", "size": f"{sz:.2f}"}],
        "_ws_ts": ts,
    }


class _MockR0Executor:
    def __init__(
        self,
        books: Dict[str, Dict[str, Any]],
        *,
        convert_ok: bool = True,
        merge_ok: bool = True,
        token_balances: Dict[str, float] | None = None,
    ) -> None:
        self.dry_run = True
        self.auth_mode = "DRY_RUN"
        self.books = books
        self.convert_ok = convert_ok
        self.merge_ok = merge_ok
        self.token_balances: Dict[str, float] = dict(token_balances or {})
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.maker_calls: List[Dict[str, Any]] = []
        self.exit_maker_calls: List[Dict[str, Any]] = []
        self.snipe_calls: List[Dict[str, Any]] = []
        self.cancel_calls: List[str] = []
        self.convert_calls: List[Dict[str, Any]] = []
        self.merge_calls: List[Dict[str, Any]] = []

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return dict(self.books.get(token_id) or {})

    def get_conditional_token_balance(self, token_id: str) -> float:
        return float(self.token_balances.get(token_id, 0.0))

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        oid = f"0xmk_{len(self.maker_calls) + 1}"
        px = float(kwargs["price"])
        notional = float(kwargs.get("notional_usd") or (float(kwargs.get("size", 10.0)) * px))
        sh = round(notional / max(1e-6, px), 4)
        rec = {"oid": oid, "status": "LIVE", "price": px, "shares": sh, "size_matched": 0.0, **kwargs}
        self.orders[oid] = rec
        self.maker_calls.append(rec)
        return {"orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def post_maker_exit_order(self, **kwargs: Any) -> Dict[str, Any]:
        oid = f"0xtail_{len(self.exit_maker_calls) + 1}"
        rec = {"oid": oid, "status": "LIVE", **kwargs}
        self.orders[oid] = rec
        self.exit_maker_calls.append(rec)
        return {"orderID": oid, "status": "LIVE"}

    def get_order_status(self, oid: str) -> Dict[str, Any]:
        rec = self.orders.get(oid) or {}
        return {
            "status": rec.get("status", "LIVE"),
            "size_matched": rec.get("size_matched", 0.0),
            "price": rec.get("price", 0.0),
            "original_size": rec.get("shares", 0.0),
        }

    def execute_snipe_order(self, **kwargs: Any) -> Any:
        px = float(kwargs["target_price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / max(1e-6, px), 4)
        oid = f"0xfok_{len(self.snipe_calls) + 1}"
        self.snipe_calls.append({"oid": oid, "shares": sh, "price": px, "notional_usd": notional, **kwargs})
        return SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            avg_price=px,
            notional_usd=notional,
            fee_usd=0.0,
        )

    def cancel_order(self, oid: str) -> bool:
        self.cancel_calls.append(oid)
        if oid in self.orders:
            self.orders[oid]["status"] = "CANCELED"
        return True

    def attempt_negrisk_convert_positions(
        self,
        market_id: str,
        question_indices: List[int],
        shares: float,
        *,
        prefer_v2_pusd_adapter: bool = True,
    ) -> Dict[str, Any]:
        self.convert_calls.append({
            "market_id": market_id,
            "question_indices": list(question_indices),
            "shares": float(shares),
            "prefer_v2_pusd_adapter": prefer_v2_pusd_adapter,
        })
        if not self.convert_ok:
            return {"success": False, "tx_hash": None, "error": "RELAYER_DEFERRED"}
        return {"success": True, "tx_hash": "0xconv_pcl139_ok"}

    def merge_complete_set_positions(
        self,
        condition_id: str,
        shares: float,
        *,
        neg_risk: bool = False,
    ) -> Dict[str, Any]:
        self.merge_calls.append({
            "condition_id": condition_id,
            "shares": float(shares),
            "neg_risk": bool(neg_risk),
        })
        if not self.merge_ok:
            return {"merged": False, "tx_hash": None, "error": "MERGE_DEFERRED"}
        return {"merged": True, "tx_hash": "0xmerge_pcl139_ok"}


class _MockHarvester:
    def __init__(self, executor: Any, *, nav_usd: float, cash_usd: float | None = None, rb_cfg: Dict[str, Any] | None = None) -> None:
        cash = float(nav_usd if cash_usd is None else cash_usd)
        self.executor = executor
        self.dry_run = True
        self.live_bankroll = cash
        self._last_known_collateral = cash
        self.total_account_equity = float(nav_usd)
        self.reconciled_nav_usd = float(nav_usd)
        self.risk_halt = False
        self.active_positions: Dict[str, Any] = {}
        self.pending_entry_intents: Dict[str, Any] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self._grad_tourn_open_positions: Dict[str, Dict[str, Any]] = {}
        self._grad_tourn_active_quotes: Dict[str, Dict[str, Any]] = {}
        rb = dict(rb_cfg or {})
        self._riskless_boxes_cfg = rb
        self.holistic_config = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": rb})


class TestPCL139R0RevenueMaximizationAndWave12Paths(unittest.TestCase):
    def test_01_registry_lockstep_permission_gate_and_3tier_r0_sizing(self) -> None:
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 44)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 44)
        self.assertEqual(len(R0_TOURNAMENT_LIVE_SLEEVES), 44)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 98)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)
        self.assertEqual(len(PROMOTED_LIQUID_R0_TRACKS), 22)
        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())

        for idx, tid in enumerate(R0_TOURNAMENT_TRACK_IDS, start=1):
            self.assertTrue(tid.startswith(f"R0_{idx:02d}_"), f"Non-contiguous R0 track at {idx}: {tid}")

        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, vio_env = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope failed: {vio_env}")
        self.assertEqual(vio_env, [])

        rb = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)["riskless_boxes"]
        self.assertAlmostEqual(rb["r0_graduated_max_open_nav_pct"], 0.88, places=4)
        self.assertEqual(rb["r0_graduated_max_open_slots"], 24)
        self.assertEqual(rb["r0_graduated_max_resting_quotes"], 16)
        self.assertAlmostEqual(rb["short_horizon_r0_max_nav_pct"], 0.25, places=4)
        self.assertAlmostEqual(rb["instant_merge_r0_max_nav_pct"], 0.35, places=4)
        self.assertAlmostEqual(rb["barbell_max_open_nav_pct"], 0.45, places=4)

        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        grad = set(rb["barbell_graduated_tracks"])
        self.assertEqual(
            grad,
            {
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            },
        )
        for tid in NEW_WAVE12_R0_TRACKS:
            self.assertIn(tid, PROMOTED_LIQUID_R0_TRACK_SET)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)
            if tid in bsa.PAUSED_PCL178_SHADOW_TRACKS:
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        # Tier-3 (35%), Tier-2 (25%), Tier-1 (15%) R0 overrides accepted; non-R0 >15% strictly clamped to <=15%!
        self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"]["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"], 0.35, places=4)
        self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"]["R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT"], 0.35, places=4)
        self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"]["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"], 0.35, places=4)
        self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"]["R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX"], 0.25, places=4)
        self.assertAlmostEqual(rb["barbell_track_nav_pct_overrides"]["R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX"], 0.15, places=4)

        with self.assertRaises(ValueError):
            _deep_merge_validated(
                DEFAULT_HOLISTIC_CONFIG,
                {"riskless_boxes": {"barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.25}}},
            )

    def test_02_dedicated_r0_pool_isolation_preemption_wing_upsize_and_depth_trim(self) -> None:
        now_ts = 1_800_000_000.0
        nav = 134.81
        bks = {
            "tok_bb_q": _raw_book("tok_bb_q", 0.48, 0.50, sz=100.0, ts=now_ts),
            "tok_r0_a": _raw_book("tok_r0_a", 0.90, 0.92, sz=100.0, ts=now_ts),
            # Cheap $0.06 wing with 36.0 sh depth -> 25% NAV ($33.70) wants ~35 sh, but 36.0 / 1.50 = 24.0 sh depth trim,
            # AND $1.03 / $0.06 = 17.17 sh wing floor -> auto-trims cleanly to 24.0 sh (>= 17.17 sh)!
            "tok_r0_b": _raw_book("tok_r0_b", 0.04, 0.06, sz=36.0, ts=now_ts),
        }
        ex = _MockR0Executor(bks)
        # Seed a live resting non-R0 quote that ties up $22.00 of cash while non-R0 positions use $38.60 ($60.60 / $60.66 = 45% cap!)
        oid_bb = ex.post_maker_entry_order(token_id="tok_bb_q", price=0.50, size=44.0, notional_usd=22.0)["orderID"]
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
            "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW", "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
            "barbell_max_open_nav_pct": 0.45,
            "r0_graduated_max_open_nav_pct": 0.88,
            "graduated_ignore_shadow_suggested_notional_cap": True,
            "barbell_track_nav_pct_overrides": {"R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": 0.25},
        }
        # Only $16.00 free cash initially, so R0 ($33.70 target, $23.28 after depth trim) MUST preempt the $22.00 non-R0 quote!
        harv = _MockHarvester(ex, nav_usd=nav, cash_usd=16.00, rb_cfg=rb_cfg)
        harv._grad_tourn_open_positions["m_bb_open"] = {
            "slot_id": "GTRN_m_bb_open",
            "market_id": "m_bb_open",
            "condition_id": "c_bb_open",
            "event_id": "EV_BB_1",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "NO",
            "token_id": "tok_bb_pos",
            "shares": 77.2,
            "entry_px": 0.50,
            "cost_usd": 38.60,
            "notional_usd": 38.60,
            "end_ts": now_ts + 86400.0,
            "entry_ts": now_ts - 60.0,
        }
        harv._grad_tourn_active_quotes["m_bb_q"] = {
            "order_id": oid_bb,
            "market_id": "m_bb_q",
            "condition_id": "c_bb_q",
            "event_id": "EV_BB_2",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "NO",
            "token_id": "tok_bb_q",
            "limit_px": 0.50,
            "shares": 44.0,
            "notional_usd": 22.00,
            "posted_ts": now_ts - 30.0,
            "quote_ttl_sec": 600.0,
            "end_ts": now_ts + 86400.0,
        }
        # Reconcile dry-run collateral delta when non-R0 quote is canceled:
        orig_cancel = ex.cancel_order

        def _cancel_refund(oid: str) -> bool:
            ok = orig_cancel(oid)
            if ok and oid == oid_bb:
                harv.live_bankroll += 22.00
                harv._last_known_collateral += 22.00
            return ok

        ex.cancel_order = _cancel_refund  # type: ignore[method-assign]

        sig_r0 = {
            "source": "BARBELL",
            "signal_id": "BB_R0_01_POOL_1",
            "emitted_ts": now_ts,
            "track_id": "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            "market_id": "m_r0_a",
            "condition_id": "c_r0_a",
            "event_id": "EV_R0_BTC",
            "cluster_id": "R0_01:BTC",
            "factor_key": "R0_01:BTC",
            "question": "BTC > 95k?",
            "side": "YES",
            "token_id": "tok_r0_a",
            "execution_mode": "R0_TAKER_BOX",
            "r0_execution_mode": "R0_TAKER_BOX",
            "r0_structure": "MULTI_LEG_BOX",
            "box_eff_px": 0.98,
            "p_side_model": 1.0,
            "edge_bps": 200.0,
            "tte_days": 0.25,
            "end_ts": now_ts + 6.0 * 3600.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "shares": 11.0,
            "suggested_notional_usd": 10.78,  # Old 8% shadow cap — must be ignored so live scales to depth-trimmed 24.0 sh!
            "volume24hr": 12000.0,
            "spread": 0.02,
            "legs": [
                {"market_id": "m_r0_a", "condition_id": "c_r0_a", "event_id": "EV_R0_BTC", "question": "BTC > 95k?", "side": "YES", "token_id": "tok_r0_a", "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 6.0 * 3600.0},
                {"market_id": "m_r0_b", "condition_id": "c_r0_b", "event_id": "EV_R0_BTC", "question": "BTC > 100k?", "side": "NO", "token_id": "tok_r0_b", "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 6.0 * 3600.0},
            ],
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[sig_r0],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        acts = [a["action"] for a in res["actions"]]
        self.assertIn(oid_bb, ex.cancel_calls, "Resting non-R0 quote MUST be preempted when R0 collateral is low!")
        self.assertNotIn("m_bb_q", harv._grad_tourn_active_quotes)
        self.assertIn("R0_TAKER_BOX_OPENED", acts)
        self.assertAlmostEqual(harv._grad_tourn_open_positions["m_r0_a"]["shares"], 24.0, places=2)
        self.assertGreaterEqual(harv._grad_tourn_open_positions["m_r0_b"]["cost_usd"], 1.02)

    def test_03_shadow_to_live_bridge_spread_depth_and_50s_reemission_unblocks(self) -> None:
        now_ts = 1_800_000_000.0
        end_ts = now_ts + 4.0 * 3600.0
        # 1. Wide maker anchor (0.38..0.46 -> spread=0.08 > 0.04!) + tight hedge (0.57..0.59 -> spread=0.02)
        legs_wide_anc = [
            {
                "market_id": "ma_w", "condition_id": "ca_w", "event_id": "ev_w", "question": "Leg A?",
                "side": "YES", "token_id": "ta_w", "book": _bk("ta_w", 0.38, 0.46, sz=200.0, ts=now_ts),
                "fees_enabled": False, "fee_type": "zero_fee", "category": "politics",
                "end_ts": end_ts, "tte_days": 0.16, "volume24hr": 5000.0,
            },
            {
                "market_id": "mb_t", "condition_id": "cb_t", "event_id": "ev_w", "question": "Leg B?",
                "side": "NO", "token_id": "tb_t", "book": _bk("tb_t", 0.57, 0.59, sz=200.0, ts=now_ts),
                "fees_enabled": False, "fee_type": "zero_fee", "category": "politics",
                "end_ts": end_ts, "tte_days": 0.16, "volume24hr": 5000.0,
            },
        ]
        cand_mk = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="WIDE_ANCHOR_TEST",
            cluster_id="C_W",
            factor_key="C_W",
            event_id="ev_w",
            legs_spec=legs_wide_anc,
            nav_usd=150.0,
        )
        self.assertIsNotNone(cand_mk)
        assert cand_mk is not None
        self.assertEqual(cand_mk["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertAlmostEqual(cand_mk["spread"], 0.02, places=4)
        self.assertAlmostEqual(cand_mk["anchor_spread"], 0.08, places=4)
        self.assertAlmostEqual(cand_mk["hedge_spread"], 0.02, places=4)

        # 2. Fee-bearing maker-anchor box enforces 2.25x hedge depth (20 sh depth / 2.25 = 8.88 sh, not 13.33 sh!)
        legs_fee = [
            {
                "market_id": "ma_f", "condition_id": "ca_f", "event_id": "ev_f", "question": "Fee Leg A?",
                "side": "YES", "token_id": "ta_f", "book": _bk("ta_f", 0.44, 0.50, sz=200.0, ts=now_ts),
                "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto",
                "end_ts": end_ts, "tte_days": 0.16, "volume24hr": 8000.0,
            },
            {
                "market_id": "mb_f", "condition_id": "cb_f", "event_id": "ev_f", "question": "Fee Leg B?",
                "side": "NO", "token_id": "tb_f", "book": _bk("tb_f", 0.46, 0.48, sz=20.0, ts=now_ts),
                "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto",
                "end_ts": end_ts, "tte_days": 0.16, "volume24hr": 8000.0,
            },
        ]
        cand_fee = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="FEE_DEPTH_TEST",
            cluster_id="C_F",
            factor_key="C_F",
            event_id="ev_f",
            legs_spec=legs_fee,
            nav_usd=150.0,
        )
        self.assertIsNotNone(cand_fee)
        assert cand_fee is not None
        self.assertLessEqual(cand_fee["shares"] * 2.25, cand_fee["leg2_ask_depth_shares"] + 0.05)

        # 3. 50s live signal re-emission while 900s shadow resting quote stays open
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), nav_usd=150.0, paused_tracks=())
            books_map = {"ta_w": legs_wide_anc[0]["book"], "tb_t": legs_wide_anc[1]["book"]}
            self.assertTrue(arena._route_r0_candidate(cand_mk, books=books_map, now_ts=now_ts))
            sig_p = Path(tmp) / "live_graduated_signals.jsonl"
            row_t0 = json.loads(sig_p.read_text(encoding="utf-8").splitlines()[-1])
            self.assertAlmostEqual(row_t0["emitted_ts"], now_ts, places=2)
            # At +60s (>= 50s), shadow resting quote is still open, and live signal MUST refresh emitted_ts!
            self.assertFalse(arena._route_r0_candidate(cand_mk, books=books_map, now_ts=now_ts + 60.0))
            row_t60 = json.loads(sig_p.read_text(encoding="utf-8").splitlines()[-1])
            self.assertAlmostEqual(row_t60["emitted_ts"], now_ts + 60.0, places=2)

    def test_04_concentration_3tier_caps_xm_passive_fee_and_clinch_0999_horizon(self) -> None:
        now_ts = 1_800_000_000.0
        nav = 134.81  # Below $150 — verifies < $150 NAV cliff is removed!
        harv = _MockHarvester(_MockR0Executor({}), nav_usd=nav)

        # Tier 3 (35% = $47.18): Instant-merge C1 & NegRisk convert unlock $47.18 headroom even below $150 NAV!
        ok_c1, rsn_c1, hr_c1, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EV_C1", "box_type": "COMPLETE_SET", "c1_instant_merge_eligible": True, "leg_a_market_id": "m1", "leg_b_market_id": "m1"},
            ("m1",),
            now_ts=now_ts,
            enforce_override=True,
        )
        self.assertTrue(ok_c1, rsn_c1)
        self.assertAlmostEqual(hr_c1, round(nav * 0.35, 2), places=2)

        ok_nr, rsn_nr, hr_nr, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EV_NR", "box_type": "NEGRISK_CONVERT", "negrisk_instant_convert_eligible": True},
            ("m_nr_a", "m_nr_b"),
            now_ts=now_ts,
            enforce_override=True,
        )
        self.assertTrue(ok_nr, rsn_nr)
        self.assertAlmostEqual(hr_nr, round(nav * 0.35, 2), places=2)

        # Tier 2 (25% = $33.70): <= 12h non-weather mathematical dominance box unlocks $33.70 headroom!
        ok_d25, rsn_d25, hr_d25, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EV_SP3", "box_type": "SPORTS_CORRIDOR", "end_ts": now_ts + 4.0 * 3600.0},
            ("m_sp_a", "m_sp_b"),
            now_ts=now_ts,
            enforce_override=True,
        )
        self.assertTrue(ok_d25, rsn_d25)
        self.assertAlmostEqual(hr_d25, round(nav * 0.25, 2), places=2)

        # Tier 1 (15% = $20.22): Weather station AND >12h multi-day boxes strictly capped at 15% ($20.22)!
        ok_wx, rsn_wx, hr_wx, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EV_WX", "station": "KLGA", "box_type": "DOMINANCE_BOX", "end_ts": now_ts + 3.0 * 3600.0},
            ("m_wx_a", "m_wx_b"),
            now_ts=now_ts,
            enforce_override=True,
        )
        self.assertTrue(ok_wx, rsn_wx)
        self.assertAlmostEqual(hr_wx, round(nav * 0.15, 2), places=1)

        ok_long, rsn_long, hr_long, _ = check_per_event_concentration_cap(
            harv,
            {"event_id": "EV_LONG_R0", "box_type": "DOMINANCE_BOX", "end_ts": now_ts + 30.0 * 86400.0},
            ("m_lg_a", "m_lg_b"),
            now_ts=now_ts,
            enforce_override=True,
        )
        self.assertTrue(ok_long, rsn_long)
        self.assertAlmostEqual(hr_long, round(nav * 0.15, 2), places=1)

        # Clinch $0.9990 unlock on padded +7d Gamma endDate when game started 2.5h ago (NBA 3h + 30m <= 3600s)
        rb_0999 = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
            "bond1_ultra_fast_60m_maker_max_bid_px": 0.999,
        }
        with mock.patch("time.time", return_value=now_ts):
            # At T+2.75h into NBA game (25m to game-completion + 30m settlement <= 39m -> >= 15.12 bps/hr), unlocks $0.9990 despite +7d Gamma endDate!
            cap_clinched = resolve_sll_effective_max_bid_px(
                {
                    "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                    "deterministic_clinch_verified": True,
                    "p_model": 1.0,
                    "sport": "NBA",
                    "game_start_ts": now_ts - 2.75 * 3600.0,
                    "expiry_ts": now_ts + 7.0 * 86400.0,
                    "orderPriceMinTickSize": 0.001,
                    "fee_rate": 0.0,
                },
                rb_0999,
                fee_rate=0.0,
                for_taker_sweep=False,
                tick_size_hint=0.001,
            )
            self.assertAlmostEqual(cap_clinched, 0.999, places=4)

            # Unclinched / future game > 60m away MUST remain clamped <= 0.9980!
            cap_future = resolve_sll_effective_max_bid_px(
                {
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "p_model": 0.999,
                    "expiry_ts": now_ts + 4.0 * 3600.0,
                    "orderPriceMinTickSize": 0.001,
                    "fee_rate": 0.0,
                },
                rb_0999,
                fee_rate=0.0,
                for_taker_sweep=False,
            )
            self.assertLessEqual(cap_future, 0.998)

        # Verify Harvester D1 empty-ask WS fallback & _is_xm_passive_mkr fee exemption in AST/source
        harv_src = (REPO_ROOT / "src" / "polymarket_research" / "polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(harv_src.count('if isinstance(bk_a, dict) and not bk_a.get("asks"):'), 2)
        rp_src = (REPO_ROOT / "src" / "polymarket_research" / "riskless_protocol_v2_expansion.py").read_text(encoding="utf-8")
        self.assertIn("not (_is_v10_bf_mkr or _is_xm_passive_mkr):", rp_src)

    def test_05_r0_41_subperiod_and_team_total_corridor_payoff_and_adversarial_guards(self) -> None:
        now_ts = 1_800_000_000.0
        gs_iso = "2027-01-16T06:00:00Z"
        end_iso = "2027-01-16T12:00:00Z"
        ev = {
            "id": "EV_NBA_SUB",
            "title": "Rockets vs. Clippers",
            "startTime": gs_iso,
            "endDate": end_iso,
            "t7b_submarkets": [
                # Valid 1H Total Corridor: OVER 115.5 (0.78/0.80) + UNDER 117.5 (0.14/0.16) -> 0.96 ($1 floor, $2 on 116-117!)
                {
                    "id": "m_1h_1155", "conditionId": "c_1h_1155",
                    "question": "Rockets vs. Clippers: 1H O/U 115.5",
                    "sportsMarketType": "first_half_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["ov_1155","un_1155"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 18000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                {
                    "id": "m_1h_1175", "conditionId": "c_1h_1175",
                    "question": "Rockets vs. Clippers: 1H O/U 117.5",
                    "sportsMarketType": "first_half_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["ov_1175","un_1175"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 15000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                # Valid Team Total Corridor: Rockets Team Total O/U 111.5 & 114.5
                {
                    "id": "m_tt_1115", "conditionId": "c_tt_1115",
                    "question": "Rockets Team Total: O/U 111.5",
                    "sportsMarketType": "team_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["tt_ov_1","tt_un_1"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 9000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                {
                    "id": "m_tt_1145", "conditionId": "c_tt_1145",
                    "question": "Rockets Team Total: O/U 114.5",
                    "sportsMarketType": "team_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["tt_ov_2","tt_un_2"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 9000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                # Adversarial traps that MUST be rejected:
                # 1) Integer push line 116.0
                {
                    "id": "m_1h_push", "conditionId": "c_1h_push",
                    "question": "Rockets vs. Clippers: 1H O/U 116.0",
                    "sportsMarketType": "first_half_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["ov_p","un_p"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 25000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                # 2) Different team total (Clippers Team Total O/U 116.5 — must NEVER pair with Rockets Team Total!)
                {
                    "id": "m_tt_clip", "conditionId": "c_tt_clip",
                    "question": "Clippers Team Total: O/U 116.5",
                    "sportsMarketType": "team_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["ttc_ov","ttc_un"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 25000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                # 3) Different period (2H O/U 118.5 — must NEVER pair with 1H!)
                {
                    "id": "m_2h_1185", "conditionId": "c_2h_1185",
                    "question": "Rockets vs. Clippers: 2H O/U 118.5",
                    "sportsMarketType": "second_half_totals",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["ov_2h","un_2h"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 25000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
                # 4) Player prop disguised as O/U
                {
                    "id": "m_prop_jg", "conditionId": "c_prop_jg",
                    "question": "Jalen Green: Points O/U 118.5",
                    "outcomes": '["Over","Under"]', "clobTokenIds": '["jg_ov","jg_un"]',
                    "gameStartTime": gs_iso, "endDate": end_iso, "volume24hr": 25000.0,
                    "feesEnabled": False, "feeType": "zero_fee",
                },
            ],
        }
        books = {
            "ov_1155": _bk("ov_1155", 0.78, 0.80, ts=now_ts), "un_1155": _bk("un_1155", 0.20, 0.22, ts=now_ts),
            "ov_1175": _bk("ov_1175", 0.84, 0.86, ts=now_ts), "un_1175": _bk("un_1175", 0.14, 0.16, ts=now_ts),
            "tt_ov_1": _bk("tt_ov_1", 0.75, 0.77, ts=now_ts), "tt_un_1": _bk("tt_un_1", 0.23, 0.25, ts=now_ts),
            "tt_ov_2": _bk("tt_ov_2", 0.81, 0.83, ts=now_ts), "tt_un_2": _bk("tt_un_2", 0.17, 0.19, ts=now_ts),
            # Artificially cheap $0.05 asks on adversarial traps so any bug would eagerly pick them!
            "ov_p": _bk("ov_p", 0.04, 0.05, ts=now_ts), "un_p": _bk("un_p", 0.04, 0.05, ts=now_ts),
            "ttc_ov": _bk("ttc_ov", 0.04, 0.05, ts=now_ts), "ttc_un": _bk("ttc_un", 0.04, 0.05, ts=now_ts),
            "ov_2h": _bk("ov_2h", 0.04, 0.05, ts=now_ts), "un_2h": _bk("un_2h", 0.04, 0.05, ts=now_ts),
            "jg_ov": _bk("jg_ov", 0.04, 0.05, ts=now_ts), "jg_un": _bk("jg_un", 0.04, 0.05, ts=now_ts),
        }
        cands = evaluate_r0_41_subperiod_and_team_total_corridor_boxes(
            [ev],
            books,
            now_ts=now_ts,
            parse_json_list_fn=lambda v: json.loads(v) if isinstance(v, str) else list(v or ()),
            extract_tokens_fn=bsa.extract_yes_no_tokens,
            nav_usd=150.0,
        )
        self.assertEqual(len(cands), 2)
        mids_emitted = {lg["market_id"] for c in cands for lg in c["legs"]}
        self.assertEqual(mids_emitted, {"m_1h_1155", "m_1h_1175", "m_tt_1115", "m_tt_1145"})

    def test_06_r0_42_negrisk_tail_convert_m3_inventory_upgrade_and_free_tail_yes_monetizer(self) -> None:
        now_ts = 1_800_000_000.0
        nrm = f"0x{NRM_64}"
        end_iso = "2028-02-01T00:00:00Z"  # > 365d TTE — proves 730d NegRisk instant-convert horizon unlock!
        mkts = []
        books: Dict[str, L2BookSnapshot] = {}
        raw_books: Dict[str, Dict[str, Any]] = {}
        specs = [
            (0, "Alice", 0.48, 0.50, 0.47, 0.49),
            (1, "Bob", 0.46, 0.48, 0.48, 0.50),
            (2, "Carol", 0.04, 0.06, 0.94, 0.96),
            (3, "Dave", 0.02, 0.03, 0.97, 0.98),
        ]
        for idx, name, yb, ya, nb, na in specs:
            mkts.append({
                "id": f"m42_{idx}",
                "conditionId": f"0x{'a' * 63}{idx}",
                "question": f"Will {name} win the nomination?",
                "negRisk": True,
                "negRiskMarketID": nrm,
                "questionID": f"0x{NRM_64[:62]}0{idx}",
                "outcomes": '["Yes","No"]',
                "clobTokenIds": f'["y42_{idx}","n42_{idx}"]',
                "endDate": end_iso,
                "volume24hr": 15000.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            })
            books[f"y42_{idx}"] = _bk(f"y42_{idx}", yb, ya, ts=now_ts)
            books[f"n42_{idx}"] = _bk(f"n42_{idx}", nb, na, ts=now_ts)
            raw_books[f"y42_{idx}"] = _raw_book(f"y42_{idx}", yb, ya, ts=now_ts)
            raw_books[f"n42_{idx}"] = _raw_book(f"n42_{idx}", nb, na, ts=now_ts)

        ev = {"id": "EV_NR42", "title": "Nomination Winner", "negRisk": True, "negRiskMarketID": nrm, "negRiskFeeBips": 0, "markets": mkts}
        cands = evaluate_r0_42_negrisk_favorite_triple_and_tail_convert([ev], books, now_ts=now_ts, nav_usd=150.0)
        self.assertGreaterEqual(len(cands), 1)
        c0 = cands[0]
        self.assertTrue(c0["negrisk_instant_convert_eligible"])
        self.assertEqual(set(c0["question_indices"]), {0, 1})
        self.assertEqual(len(c0["free_tail_yes_tokens"]), 2)

        # Simulate live execution when wallet ALREADY holds unpledged NO shares on sibling index 2 (`n42_2`)!
        # -> Executor upgrades m=2 -> m=3 ($2.00 * q cash!) AND posts passive 0%-fee SELL order on remaining tail YES (`y42_3`)!
        ex = _MockR0Executor(
            raw_books,
            convert_ok=True,
            token_balances={"n42_2": 100.0, "y42_3": 60.0},
        )
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT"],
            "barbell_track_nav_pct_overrides": {"R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": 0.35},
        }
        harv = _MockHarvester(ex, nav_usd=135.0, rb_cfg=rb_cfg)
        # Pre-seed an existing non-box NO position on sibling index 2 (`m42_2`, $0.88/sh) so accounting-safe m=3 upgrade fires!
        harv._grad_tourn_open_positions["m42_2"] = {
            "slot_id": "GTRN_m42_2",
            "market_id": "m42_2",
            "condition_id": f"0x{'a' * 63}2",
            "event_id": "EV_NR42",
            "source": "BARBELL",
            "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
            "side": "NO",
            "token_id": "n42_2",
            "neg_risk": True,
            "neg_risk_market_id": nrm,
            "question_index": 2,
            "shares": 60.0,
            "entry_px": 0.88,
            "cost_usd": 52.80,
            "notional_usd": 52.80,
            "end_ts": now_ts + 400.0 * 86400.0,
            "entry_ts": now_ts - 120.0,
        }
        sig_42 = {
            **dict(c0),
            "source": "BARBELL",
            "signal_id": "BB_R0_42_TK_M3",
            "emitted_ts": now_ts,
            "execution_mode": "R0_TAKER_BOX",
            "r0_execution_mode": "R0_TAKER_BOX",
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[sig_42],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        acts = [a["action"] for a in res["actions"]]
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", acts)
        self.assertEqual(len(ex.convert_calls), 1)
        self.assertEqual(ex.convert_calls[0]["question_indices"], [0, 1, 2])
        self.assertEqual(harv.closed_positions[-1]["close_reason"], "GRAD_TOURN:NEGRISK_INSTANT_CONVERT_M3")
        self.assertGreaterEqual(len(ex.exit_maker_calls), 1)
        self.assertEqual(ex.exit_maker_calls[0]["token_id"], "y42_3")

    def test_07_r0_43_standalone_vs_negrisk_parity_and_r0_44_hedged_lp_reward_c1_merge(self) -> None:
        now_ts = 1_800_000_000.0
        end_iso = "2027-06-20T00:00:00Z"
        # 1. R0_43: Matching 2027 NBA Finals standalone vs NegRisk rung + adversarial year/placeholder traps
        mkts_43 = [
            {
                "id": "m_st_bos", "conditionId": "0x" + "1" * 64, "_event_id": "ev_st_1",
                "_event_title": "2027 NBA Champion",
                "question": "Will the Boston Celtics win the 2027 NBA Finals?",
                "negRisk": False, "outcomes": '["Yes","No"]', "clobTokenIds": '["ys_b","ns_b"]',
                "endDate": end_iso, "volume24hr": 12000.0, "feesEnabled": False, "feeType": "zero_fee",
            },
            {
                "id": "m_nr_bos", "conditionId": "0x" + "2" * 64, "_event_id": "ev_nr_1",
                "_event_title": "2027 NBA Finals Winner", "groupItemTitle": "Boston Celtics",
                "question": "Will the Boston Celtics win the 2027 NBA Finals?",
                "negRisk": True, "outcomes": '["Yes","No"]', "clobTokenIds": '["yn_b","nn_b"]',
                "endDate": end_iso, "volume24hr": 24000.0, "feesEnabled": False, "feeType": "zero_fee",
            },
            # Adversarial wrong year (2028) at $0.05 ask — MUST NOT pair with 2027!
            {
                "id": "m_nr_bos_2028", "conditionId": "0x" + "3" * 64, "_event_id": "ev_nr_28",
                "_event_title": "2028 NBA Finals Winner", "groupItemTitle": "Boston Celtics",
                "question": "Will the Boston Celtics win the 2028 NBA Finals?",
                "negRisk": True, "outcomes": '["Yes","No"]', "clobTokenIds": '["yn_28","nn_28"]',
                "endDate": end_iso, "volume24hr": 24000.0, "feesEnabled": False, "feeType": "zero_fee",
            },
        ]
        books_43 = {
            "ys_b": _bk("ys_b", 0.24, 0.26, ts=now_ts), "ns_b": _bk("ns_b", 0.74, 0.76, ts=now_ts),
            "yn_b": _bk("yn_b", 0.28, 0.30, ts=now_ts), "nn_b": _bk("nn_b", 0.69, 0.71, ts=now_ts),
            "yn_28": _bk("yn_28", 0.03, 0.05, ts=now_ts), "nn_28": _bk("nn_28", 0.03, 0.05, ts=now_ts),
        }
        cands_43 = evaluate_r0_43_cross_structure_standalone_negrisk_parity_boxes(mkts_43, books_43, now_ts=now_ts, nav_usd=150.0)
        self.assertEqual(len(cands_43), 1)
        self.assertEqual({lg["market_id"] for lg in cands_43[0]["legs"]}, {"m_st_bos", "m_nr_bos"})

        # 2. R0_44: Hedged LP Reward Complete Set Shield ($1,000/day, min_size=20, max_spread=4.5c) + <5s CTF.mergePositions!
        cid_44 = "0x" + "9" * 64
        mkt_44 = {
            "id": "7359677",
            "conditionId": cid_44,
            "_event_id": "EV_RW_7359677",
            "question": "Will policy bill pass Senate by Friday?",
            "negRisk": False,
            "outcomes": '["Yes","No"]',
            "clobTokenIds": '["yrw_1","nrw_1"]',
            "endDate": "2027-02-10T00:00:00Z",
            "volume24hr": 45000.0,
            "feesEnabled": False,
            "feeType": "zero_fee",
        }
        mkt_big_min = {**mkt_44, "id": "7359999", "conditionId": "0x" + "8" * 64}
        books_44 = {
            "yrw_1": _bk("yrw_1", 0.47, 0.50, sz=200.0, ts=now_ts),
            "nrw_1": _bk("nrw_1", 0.48, 0.50, sz=200.0, ts=now_ts),
        }
        rewards_map = {
            "7359677": {"daily_pool_usd": 1000.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5},
            "7359999": {"daily_pool_usd": 1000.0, "rewards_min_size": 100.0, "rewards_max_spread_cents": 4.5},  # >50 rejected!
        }
        cands_44 = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            [mkt_44, mkt_big_min], books_44, rewards_map, now_ts=now_ts, nav_usd=250.0
        )
        self.assertEqual(len(cands_44), 1)
        c44 = cands_44[0]
        self.assertEqual(c44["market_id"], "7359677")
        self.assertTrue(c44["c1_instant_merge_eligible"])
        self.assertGreaterEqual(c44["shares"], 20.0)

        # Route through live executor: post maker anchor -> fill -> hedge opposite token -> <5s CTF.mergePositions!
        ex_44 = _MockR0Executor({
            "yrw_1": _raw_book("yrw_1", 0.47, 0.50, sz=200.0, ts=now_ts),
            "nrw_1": _raw_book("nrw_1", 0.48, 0.50, sz=200.0, ts=now_ts),
        })
        rb_44 = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            "barbell_track_nav_pct_overrides": {"R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35},
        }
        harv_44 = _MockHarvester(ex_44, nav_usd=135.0, rb_cfg=rb_44)
        sig_44 = {**dict(c44), "source": "BARBELL", "signal_id": "BB_R0_44_MK_1", "emitted_ts": now_ts}
        res_post = step_v14_graduated_tournament_orchestrator(
            harv_44,
            now_ts=now_ts,
            signals_override=[sig_44],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_MAKER_ANCHOR_POSTED", [a["action"] for a in res_post["actions"]])
        oid_44 = ex_44.maker_calls[0]["oid"]
        ex_44.orders[oid_44]["status"] = "MATCHED"
        ex_44.orders[oid_44]["size_matched"] = ex_44.orders[oid_44]["shares"]

        res_fill = step_v14_graduated_tournament_orchestrator(
            harv_44,
            now_ts=now_ts + 2.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_C1_COMPLETE_SET_INSTANT_MERGED", [a["action"] for a in res_fill["actions"]])
        self.assertEqual(res_fill["open_positions"], 0)
        self.assertEqual(len(ex_44.merge_calls), 1)
        self.assertEqual(ex_44.merge_calls[0]["condition_id"], cid_44)
        self.assertGreater(harv_44.live_bankroll, 135.0)
        self.assertEqual(harv_44.closed_positions[-1]["close_reason"], "GRAD_TOURN:C1_REWARD_SHIELD_INSTANT_MERGE")

    def test_08_manifest_qa_gate_zero_trust_diff_and_pure_lf_ledger_parity(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

        l1 = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        l2 = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(l1, l2, "POLICY_CHANGE_LEDGER.md and ops/autonomy/POLICY_CHANGE_LEDGER.md must match byte-for-byte")

        touched = (
            "LIVE_TRADING_MANDATE.md",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
        )
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

    def test_09_non_r0_never_preempts_r0_quote_and_same_event_r0_rungs_reserve_full_box_cash(self) -> None:
        now_ts = 1_800_000_000.0
        bks = {
            "ufc_a1": _raw_book("ufc_a1", 0.67, 0.72, sz=200.0, ts=now_ts),
            "ufc_h1": _raw_book("ufc_h1", 0.28, 0.30, sz=200.0, ts=now_ts),
            "ufc_a2": _raw_book("ufc_a2", 0.58, 0.63, sz=200.0, ts=now_ts),
            "ufc_h2": _raw_book("ufc_h2", 0.37, 0.39, sz=200.0, ts=now_ts),
            "t4c_tok": _raw_book("t4c_tok", 0.48, 0.50, sz=200.0, ts=now_ts),
        }
        ex = _MockR0Executor(bks)
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_ignore_shadow_suggested_notional_cap": True,
            "barbell_track_nav_pct_overrides": {
                "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": 0.25,
                "T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.12,
            },
        }
        # Only $36.00 free bankroll on $134.81 NAV -> R0_26 Rung #1 reserves ~$33.00 full box (anchor + Leg-2 hedge!),
        # Rung #2 on the SAME UFC fight is blocked by same-event 25% cap, AND trailing T4C non-R0 signal MUST NOT preempt R0_26!
        harv = _MockHarvester(ex, nav_usd=134.81, cash_usd=36.00, rb_cfg=rb_cfg)

        def _ufc_sig(idx: int, m_a: str, m_h: str, t_a: str, t_h: str, lim_a: float, edge: float) -> Dict[str, Any]:
            return {
                "source": "BARBELL",
                "signal_id": f"BB_R0_26_UFC_{idx}",
                "emitted_ts": now_ts,
                "track_id": "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                "market_id": m_a,
                "condition_id": f"c_{m_a}",
                "event_id": "EV_UFC_MAIN",
                "cluster_id": "R0_UFC:EV_UFC_MAIN",
                "factor_key": "R0_UFC:EV_UFC_MAIN",
                "question": "Fight goes distance?",
                "side": "YES",
                "token_id": t_a,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_structure": "MULTI_LEG_BOX",
                "limit_px": lim_a,
                "box_eff_px": round(lim_a + (0.30 if idx == 1 else 0.39), 4),
                "max_box_cost_net": 0.991,
                "p_side_model": 1.0,
                "edge_bps": edge,
                "game_start_ts": now_ts + 36.0 * 3600.0,
                "tte_days": 1.5,
                "end_ts": now_ts + 39.0 * 3600.0,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "shares": 34.0,
                "volume24hr": 18000.0,
                "spread": 0.01,
                "legs": [
                    {"market_id": m_a, "condition_id": f"c_{m_a}", "event_id": "EV_UFC_MAIN", "question": "Leg A", "side": "YES", "token_id": t_a, "limit_px": lim_a, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 39.0 * 3600.0},
                    {"market_id": m_h, "condition_id": f"c_{m_h}", "event_id": "EV_UFC_MAIN", "question": "Leg B", "side": "NO", "token_id": t_h, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 39.0 * 3600.0},
                ],
                "hedge_leg": {"market_id": m_h, "condition_id": f"c_{m_h}", "event_id": "EV_UFC_MAIN", "question": "Leg B", "side": "NO", "token_id": t_h, "fee_rate": 0.0, "fee_exponent": 1.0, "end_ts": now_ts + 39.0 * 3600.0},
            }

        sig_t4c_fast = {
            "source": "BARBELL",
            "signal_id": "BB_T4C_FAST_1",
            "emitted_ts": now_ts,
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "market_id": "m_t4c_btc",
            "condition_id": "c_t4c_btc",
            "event_id": "EV_BTC_2H",
            "cluster_id": "T4C:BTC:2H",
            "factor_key": "T4C:BTC:2H",
            "question": "Will Bitcoin be above $100,000 in 2h?",
            "asset": "BTC",
            "strike": 100000.0,
            "side": "NO",
            "token_id": "t4c_tok",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.48,
            "p_side_model": 0.62,
            "edge_bps": 1400.0,
            "tte_days": 0.08,
            "end_ts": now_ts + 2.0 * 3600.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "volume24hr": 50000.0,
            "spread": 0.02,
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[
                _ufc_sig(1, "m_ufc_1", "m_ufc_h1", "ufc_a1", "ufc_h1", 0.68, 177.5),
                _ufc_sig(2, "m_ufc_2", "m_ufc_h2", "ufc_a2", "ufc_h2", 0.59, 162.4),
                sig_t4c_fast,
            ],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertEqual(ex.cancel_calls, [], "Non-R0 T4C signal MUST NEVER preempt or cancel resting Pure-R0 quote!")
        self.assertIn("m_ufc_1", harv._grad_tourn_active_quotes)
        self.assertNotIn("m_ufc_2", harv._grad_tourn_active_quotes, "Same-event Rung #2 MUST respect 25% per-event cap!")
        q_ufc = harv._grad_tourn_active_quotes["m_ufc_1"]
        self.assertGreater(q_ufc["reserved_usd"], q_ufc["notional_usd"] + 5.0)
        self.assertIn("GTRN_Q_m_ufc_1", harv.pending_entry_intents)
        self.assertAlmostEqual(harv.pending_entry_intents["GTRN_Q_m_ufc_1"]["reserved_usd"], q_ufc["reserved_usd"], places=4)


if __name__ == "__main__":
    unittest.main()
