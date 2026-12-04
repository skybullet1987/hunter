#!/usr/bin/env python3
"""
Opaque-Box Tiers 1-4 E2E Acceptance Suite for Dominus v10.x Pure-R0 Upgrade.

Covers Features F1-F10 from ORIGINAL_REQUEST.md (R1-R4) and PROJECT.md:
  - Tier1FeatureCoverageTests (55 tests): F1-F10 core contracts
  - Tier2BoundaryCornerTests (55 tests): F1-F10 edge/boundary/error conditions
  - Tier3CrossFeatureCombinationTests (12 tests): pairwise cross-feature interactions
  - Tier4RealWorldScenarioTests (7 tests): realistic end-to-end market/ops workflows

Execution Rules:
  - 100% offline & deterministic stdlib unittest (zero HTTP/WS/SSH, zero writes to data/ or /tmp/).
  - Strict LF (\\n) line endings, zero forbidden credential/transfer patterns, zero protected file edits.
  - Pre-M1/M2 safe: never crashes on ImportError at module load; probes contracts via getattr/lazy lookup
    and fails with explicit "Awaiting M1/M2 implementation: ..." diagnostics where code has not landed.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import copy
from datetime import datetime, timedelta, timezone
import importlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.append(str(REPO_ROOT / "scripts"))

import tests  # noqa: F401  # Ensures LibreOffice stdlib shims load on direct module invocation


# ---------------------------------------------------------------------------
# Lazy / Safe Module Accessors & Shared Offline Fixtures
# ---------------------------------------------------------------------------

def _load_risk_cfg() -> Dict[str, Any]:
    return json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))


def _load_autonomy_cfg() -> Dict[str, Any]:
    return json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))


def _import_mod(dotted: str) -> Any:
    return importlib.import_module(dotted)


_CACHED_MANIFEST_DIGESTS: Optional[Dict[str, str]] = None


def _get_cached_manifest_digests() -> Dict[str, str]:
    global _CACHED_MANIFEST_DIGESTS
    if _CACHED_MANIFEST_DIGESTS is None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        _CACHED_MANIFEST_DIGESTS = dep.verify_local_manifest(dep.DEPLOY_MANIFEST)
    return _CACHED_MANIFEST_DIGESTS


def _make_v8_book(
    token_id: str,
    *,
    asks: Sequence[Tuple[float, float]] = (),
    bids: Sequence[Tuple[float, float]] = (),
    tick_size: float = 0.01,
    min_order_size: float = 5.0,
):
    v8 = _import_mod("src.polymarket_research.v8_profit_maximization_engines")
    asks_t = tuple(sorted(((float(p), float(s)) for p, s in asks), key=lambda x: x[0]))
    bids_t = tuple(sorted(((float(p), float(s)) for p, s in bids), key=lambda x: x[0], reverse=True))
    return v8.V8NormalizedBook(
        token_id=str(token_id),
        bids=bids_t,
        asks=asks_t,
        tick_size=tick_size,
        min_order_size=min_order_size,
    )


def _make_bare_dry_executor(tmp_dir: Path):
    ex_mod = _import_mod("src.polymarket_research.polymarket_live_executor")
    ex = ex_mod.PolymarketLiveExecutor.__new__(ex_mod.PolymarketLiveExecutor)
    ex.dry_run = True
    ex.is_authenticated = False
    ex.auth_mode = "DRY_RUN"
    ex.signature_type = 3
    ex.ledger_path = tmp_dir / "ledger.jsonl"
    ex._tick_size_cache = {}
    ex._neg_risk_cache = {}
    ex._fee_cache = {}
    ex._clob_400_tick_until = {}
    ex._enforced_tick_override_until = {}
    ex._boundary_tick_recheck_ts = {}
    ex._authoritative_clob_tick_ts = {}
    ex.client = None
    return ex


def _make_book(
    instrument_id: str,
    *,
    market_id: str = "900001",
    condition_id: str = "0xcond_default",
    asks: Sequence[Tuple[float, float]] = (),
    bids: Sequence[Tuple[float, float]] = (),
    fee_rate_bps: float = 0.0,
    fee_exponent: float = 1.0,
    tick_size: float = 0.01,
    min_order_size: float = 5.0,
    now_ts: Optional[float] = None,
    is_placeholder: bool = False,
    is_other: bool = False,
):
    uav = _import_mod("src.polymarket_research.universal_arb_verifier")
    return uav.InstrumentOrderBook.from_raw(
        instrument_id,
        {
            "asks": [{"price": p, "size": s} for p, s in asks],
            "bids": [{"price": p, "size": s} for p, s in bids],
        },
        market_id=market_id,
        condition_id=condition_id,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        tick_size=tick_size,
        min_order_size=min_order_size,
        book_timestamp_sec=now_ts if now_ts is not None else time.time(),
        is_placeholder=is_placeholder,
        is_other=is_other,
    )


def _make_canonical_market(
    *,
    market_id: str,
    question: str,
    yes_token_id: str,
    no_token_id: str,
    condition_id: str = "",
    event_id: str = "ev_1",
    event_slug: str = "ev-slug",
    event_title: str = "",
    market_slug: str = "",
    group_item_title: str = "",
    description: str = "",
    resolution_source: str = "https://www.binance.com",
    resolved_by: str = "0xResolver",
    neg_risk: bool = False,
    neg_risk_augmented: bool = False,
    neg_risk_market_id: str = "",
    is_other_outcome: bool = False,
    is_placeholder_outcome: bool = False,
    uma_resolution_status: str = "",
    fee_rate_bps: float = 0.0,
    fee_exponent: float = 1.0,
    tick_size: Optional[float] = 0.01,
    start_ts: Optional[float] = None,
    end_ts: Optional[float] = None,
    end_date_iso: Optional[str] = None,
    tags: Tuple[str, ...] = ("crypto",),
):
    dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
    now_s = time.time()
    eff_end_ts = end_ts if end_ts is not None else now_s + 86400.0
    eff_end_iso = (
        end_date_iso
        if end_date_iso is not None
        else datetime.fromtimestamp(eff_end_ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    return dls.CanonicalBinaryMarket(
        market_id=str(market_id),
        condition_id=condition_id or f"0xcond_{market_id}",
        event_id=str(event_id),
        event_slug=str(event_slug),
        event_title=event_title or question,
        market_slug=market_slug or f"mkt-{market_id}",
        question=question,
        group_item_title=group_item_title,
        description=description,
        resolution_source=resolution_source,
        resolved_by=resolved_by,
        yes_token_id=yes_token_id,
        no_token_id=no_token_id,
        outcome_0_label="Yes",
        outcome_1_label="No",
        is_standard_yes_no=True,
        neg_risk=neg_risk,
        neg_risk_augmented=neg_risk_augmented,
        neg_risk_market_id=neg_risk_market_id,
        is_other_outcome=is_other_outcome,
        is_placeholder_outcome=is_placeholder_outcome,
        enable_order_book=True,
        accepting_orders=True,
        closed_or_archived=False,
        uma_resolution_status=uma_resolution_status,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        min_order_size=5.0,
        tick_size=tick_size,
        start_ts=start_ts if start_ts is not None else now_s - 3600.0,
        end_ts=eff_end_ts,
        end_date_iso=eff_end_iso,
        sports_market_type="",
        sports_line=None,
        tags=tags,
    )


@contextmanager
def _isolated_harvester_env(tmp_dir: Path):
    hv_mod = _import_mod("src.polymarket_research.polymarket_live_harvester")
    env_patch = {
        "POLYMARKET_LEDGER_PATH": str(tmp_dir / "live_order_ledger.jsonl"),
        "POLYMARKET_RESERVATIONS_PATH": str(tmp_dir / "capital_reservations.json"),
        "POLYMARKET_ALERTS_FILE": "",
        "POLYMARKET_ALERTS_SUPPRESS_HTTP": "1",
        "PM_FAST_TICK_DIR": str(tmp_dir / "fast_ticks"),
        "PM_TELEMETRY_DIR": str(tmp_dir / "telemetry"),
    }
    with (
        patch.dict(os.environ, env_patch, clear=False),
        patch.object(hv_mod, "DATA_DIR", tmp_dir),
        patch.object(hv_mod, "STATE_FILE", tmp_dir / "live_harvester_state.json"),
        patch.object(hv_mod, "PID_FILE", tmp_dir / "harvester.pid"),
        patch.object(hv_mod, "RESOLUTIONS_FILE", tmp_dir / "finalized_market_resolutions.jsonl"),
    ):
        yield hv_mod


def _make_live_shape_harvester(
    tmp_dir: Path,
    *,
    nav_usd: float = 263.94,
    dry_run: bool = False,
    open_orders: Optional[List[Dict[str, Any]]] = None,
    active_positions: Optional[Dict[str, Dict[str, Any]]] = None,
    pending_entry_intents: Optional[Dict[str, Dict[str, Any]]] = None,
    enforce_standing_r0_mandate: bool = True,
):
    hv_mod = _import_mod("src.polymarket_research.polymarket_live_harvester")
    ex_mod = _import_mod("src.polymarket_research.polymarket_live_executor")
    ws_mod = _import_mod("src.polymarket_research.polymarket_ws_streams")

    orders_fixture = list(open_orders) if open_orders is not None else []

    class _OfflineClobExecutor(ex_mod.PolymarketLiveExecutor):
        def get_open_orders(self, strict: bool = False):  # noqa: ARG002
            if open_orders is None and getattr(self, "_return_none_orders", False):
                return None
            return list(self._fixture_orders)

        def get_token_tick_size(self, token_id: str, price_hint: Optional[float] = None):  # noqa: ARG002
            return 0.01

        def invalidate_collateral_cache(self):
            return None

    ex = _OfflineClobExecutor.__new__(_OfflineClobExecutor)
    ex.dry_run = dry_run
    ex.is_authenticated = not dry_run
    ex.auth_mode = "DRY_RUN" if dry_run else "AUTHENTICATED_L2"
    ex.signature_type = 3
    ex.ledger_path = tmp_dir / "live_order_ledger.jsonl"
    ex._fixture_orders = orders_fixture
    ex._return_none_orders = False
    ex._tick_size_cache = {}
    ex._neg_risk_cache = {}
    ex._fee_cache = {}
    ex._clob_400_tick_until = {}
    ex._enforced_tick_override_until = {}
    ex._boundary_tick_recheck_ts = {}
    ex._authoritative_clob_tick_ts = {}
    ex._presigned_maker_repeg_cache = {}
    ex._presigned_maker_repeg_inflight = set()
    ex._presigned_maker_repeg_lock = threading.Lock()
    ex._async_client = None
    ex._async_client_loop = None
    ex._hot_order_async_client = None
    ex._hot_order_async_client_loop = None
    ex.is_heartbeat_healthy = lambda: True
    ex.client = SimpleNamespace(
        host="https://clob.polymarket.com",
        _ClobClient__tick_sizes={},
        _ClobClient__neg_risk={},
        _ClobClient__fee_rates={},
        _ClobClient__fee_infos={},
        _ClobClient__cached_version=None,
        _ClobClient__token_condition_map={},
        _fast_v2_signer=object(),
        get_balance_allowance=lambda *a, **kw: {"balance": "0"},
    )

    h = hv_mod.PolymarketLiveHarvester.__new__(hv_mod.PolymarketLiveHarvester)
    h.dry_run = dry_run
    h.enforce_standing_r0_mandate = enforce_standing_r0_mandate
    h.governance_snapshot = {
        "directional": {"riskless_only_mode": True},
        "riskless_boxes": {
            "strict_pure_riskless_mode": True,
            "enable_pre_split_overround_gun": False,
            "enable_auto_wrap_legacy_usdce_to_pusd": False,
        },
    }
    h.state_file = tmp_dir / "live_harvester_state.json"
    h._clob_open_orders_cache_path = tmp_dir / "dominus_clob_open_orders_cache.json"
    h._last_clob_open_orders_cache_write_ts = 0.0
    h._last_usdce_wrap_check_ts = time.time()
    h._last_redemption_poll = time.time()
    h._lp2a_ws_candidates_path = tmp_dir / "v8_lp_cover_floor_candidates.json"
    h._d1_live_candidates_path = tmp_dir / "d1_live_box_candidates.jsonl"
    h._d1_live_candidates_offset = 0
    h.executor = ex
    h._pos_market_ws = ws_mod.PolymarketShardedClobMarketWsTracker(num_shards=6)
    h.active_positions = dict(active_positions or {})
    h.closed_positions = []
    h.last_res_file_pos = 0
    h.pending_entry_intents = dict(pending_entry_intents or {})
    h._active_maker_orders = {}
    h._inflight_maker_box_keys = set()
    h._inflight_maker_box_types = set()
    h._inflight_s2_maker_tasks = {}
    h._inflight_d1_box_keys = set()
    h._inflight_d1_markets = set()
    h._d1_slot_lock = threading.RLock()
    h._prepost_sll_reserved_usd = {}
    h._prepost_sll_markets = {}
    h._prepost_sll_events = {}
    h._clinched_ws_watchlist = {}
    h._c1_ws_pairs_by_token = {}
    h._recent_candidate_ws_tokens = {}
    h._seen_d1_emit_ids = {}
    h._seen_d1_emit_ids_fifo = None
    h._seen_d1_box_keys = set()
    h._d1_retry_cooldown_until = {}
    h._seen_shock_order = {}
    h.closed_trades_history = []
    h._ft_live_funnel = {
        "candidates_received": 12,
        "ft_bridge_received": 9,
        "clinch_watchlist_registered": 3,
        "taker_evaluated": 5,
        "taker_executed": 2,
        "maker_spawned": 4,
        "maker_posted": 3,
        "maker_filled": 1,
        "rejected_total": 4,
        "by_sleeve": {
            "D1_SAME_ORACLE_DOMINANCE_BOX": {"received": 4, "executed": 2, "rejected": 2},
            "BOND1_UMA_RESOLUTION_CARRY": {"received": 3, "maker_posted": 2, "rejected": 1},
        },
        "reject_reasons": {"NO_ELIGIBLE_ASK_DEPTH": 3, "BOX_COST_ABOVE_CAP": 1},
        "recent_candidates": [],
    }
    h._last_ft_funnel_save_ts = time.time()
    h._last_known_collateral = nav_usd
    h.live_bankroll = nav_usd
    h.total_account_equity = nav_usd
    h.reconciled_nav_usd = nav_usd
    h.equity_tier = "SCALE"
    h.current_equity_tier = "SCALE"
    h._startup_reconciled = True
    h.risk_halt = False
    h.reconciliation_required = False
    h.global_halt_reasons = []
    h.risk_config = dict(hv_mod.RISK_CONFIG)
    h.risk_controller = SimpleNamespace(
        is_riskless_box_halted=lambda: False,
        is_halted=lambda: False,
        halted=False,
        halt_reason="",
        daily_realized_loss=0.0,
        get_state=lambda: {"halted": False, "daily_realized_loss": 0.0},
        check_global_risk_limits=lambda: (True, ""),
    )
    h._global_halt_reasons = lambda: []
    h._refresh_global_halt = lambda *a, **kw: None
    h._reconciling_market_ids = lambda: set()
    h._live_sleeve_graduation_stats = lambda sl: (0, 0, 0, 0.0)
    h.poll_onchain_redemptions = lambda *a, **kw: None
    h._desired_market_ws_tokens = lambda *a, **kw: []
    h._load_v8_lp2a_ws_candidate_tokens = lambda *a, **kw: []
    async def _noop_async(*a, **kw):
        return None
    h._maybe_merge_live_complete_sets = _noop_async
    h._try_atomic_box_overround_unwind = _noop_async
    h._step_v8_lp_2b_and_2a_supervision = lambda *a, **kw: None
    h._pre_split_gun = SimpleNamespace(tick=_noop_async)
    return h


def _run_offline_cc_probe(
    tmp_dir: Path,
    state_payload: Dict[str, Any],
    *,
    cfg_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    dcc = _import_mod("scripts.dominus_command_center")
    cfg_dir = tmp_dir / "config"
    data_dir = tmp_dir / "data" / "polymarket"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    cfg = _load_risk_cfg()
    if cfg_overrides:
        for k, v in cfg_overrides.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    (cfg_dir / "polymarket_strategy_and_risk.json").write_text(json.dumps(cfg), encoding="utf-8")
    st = {
        "state_version": "2.0.0",
        "updated_at_utc": "2026-11-19T04:00:00Z",
        "live_bankroll": 263.94,
        "total_account_equity": 263.94,
        "reconciled_nav_usd": 263.94,
        "equity_tier": "SCALE",
        "current_equity_tier": "SCALE",
        "active_positions": {},
        "pending_entry_intents": {},
        "closed_positions": [],
        "risk_halt": False,
        "risk_state": {"halted": False, "daily_realized_loss": 0.0},
        "_mock_onchain_cash": 263.94,
    }
    st.update(state_payload)
    (data_dir / "live_harvester_state.json").write_text(json.dumps(st), encoding="utf-8")
    saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
    try:
        cache = dcc.SnapshotCache(host="kraken-finland", start_bg=False, local_root=str(tmp_dir))
        raw_snap = cache.get(force=True)
    finally:
        for _mk in [m for m in list(sys.modules.keys()) if m == "src" or m.startswith("src.")]:
            if _mk not in saved_src_mods:
                sys.modules.pop(_mk, None)
        sys.modules.update(saved_src_mods)
    return dict(raw_snap.get("polymarket_live") or {})


def _make_2leg_cand_dict(
    *,
    sleeve_source: str,
    box_type: str = "DOMINANCE",
    box_cost_net: float = 0.96,
    leg_count: int = 2,
    market_id_a: str = "810001",
    market_id_b: str = "810002",
    condition_id_a: str = "0xca_810001",
    condition_id_b: str = "0xcb_810002",
    token_a: str = "tok_a_810001",
    token_b: str = "tok_b_810002",
    rule_verified: bool = True,
    min_state_net_payoff_usd: float = 0.25,
    opportunity_class: str = "CLASS_B",
    p_model: float = 1.0,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cand: Dict[str, Any] = {
        "trade_id": f"e2e_{sleeve_source.lower()}_{market_id_a}",
        "sleeve_source": sleeve_source,
        "sleeve": sleeve_source,
        "box_type": box_type,
        "asset": "BTC",
        "opportunity_class": opportunity_class,
        "rule_verified": rule_verified,
        "min_state_net_payoff_usd": min_state_net_payoff_usd,
        "box_cost_net": box_cost_net,
        "box_cost_gross": round(box_cost_net - 0.01, 4),
        "net_edge_per_share": round(1.0 - box_cost_net, 4),
        "leg_count": leg_count,
        "num_legs": leg_count,
        "market_id": market_id_a,
        "leg_a_market_id": market_id_a,
        "leg_b_market_id": market_id_b,
        "leg_a_condition_id": condition_id_a,
        "leg_b_condition_id": condition_id_b,
        "leg_a_token_id": token_a,
        "leg_b_token_id": token_b,
        "token_id": token_a,
        "opp_token_id": token_b,
        "leg_a_tick_size": 0.01,
        "leg_b_tick_size": 0.01,
        "leg_a_fee_rate": 0.0,
        "leg_b_fee_rate": 0.0,
        "p_model": p_model,
        "expiry_ts": time.time() + 1800.0,
        "legs": [
            {"market_id": market_id_a, "token_id": token_a, "side": "BUY", "price": round(box_cost_net * 0.5, 3)},
            {"market_id": market_id_b, "token_id": token_b, "side": "BUY", "price": round(box_cost_net * 0.5, 3)},
        ][: max(1, leg_count)],
    }
    if leg_count >= 3:
        for idx in range(2, leg_count):
            cand["legs"].append(
                {"market_id": f"81009{idx}", "token_id": f"tok_extra_{idx}", "side": "BUY", "price": 0.25}
            )
    if extra:
        cand.update(extra)
    return cand


def _make_sll_daemon_stub(tmp_dir: Path, token_id: str, tick: float = 0.01):
    return SimpleNamespace(
        single_scan=False,
        _token_tick_sizes={str(token_id): float(tick)},
        _last_d1_live_emit_ts={},
        _emitted_d1_cands=[],
        _write_and_notify=lambda *a, **kw: None,
        _get_fresh_ws_book=lambda *a, **kw: None,
        _tmp_cand_path=tmp_dir / "d1_live_box_candidates.jsonl",
        _tmp_state_path=tmp_dir / "shadow_state.json",
    )


def _extract_best_bid_stub(bids: List[Dict[str, Any]]) -> Tuple[float, float]:
    best_p, best_usd = 0.0, 0.0
    for lv in bids or []:
        p = float(lv.get("price") or 0.0)
        s = float(lv.get("size") or 0.0)
        if p > best_p and s > 0.0:
            best_p = p
            best_usd = p * s
    return best_p, best_usd


def _collect_r0_sleeve_registration_gaps(sleeve: str) -> List[str]:
    st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
    gaps: List[str] = []
    if sleeve not in st_c.STANDING_MANDATE_R0_BOX_SLEEVES:
        gaps.append(
            f"{sleeve!r} is missing from stage_c_zero_loss_velocity.STANDING_MANDATE_R0_BOX_SLEEVES"
        )
    if sleeve not in st_c.FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES:
        gaps.append(
            f"{sleeve!r} is missing from stage_c_zero_loss_velocity.FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES"
        )
    return gaps


def _assert_r0_sleeve_registered(test_case: unittest.TestCase, sleeve: str) -> None:
    gaps = _collect_r0_sleeve_registration_gaps(sleeve)
    if gaps:
        test_case.fail("Awaiting M2 implementation: " + "; ".join(gaps))


def _live_strategies_by_sleeve(test_case: unittest.TestCase, snap: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    raw = snap.get("live_strategies")
    test_case.assertIsInstance(raw, list, f"Expected Command Center live_strategies list, got {type(raw).__name__}")
    return {
        str(row.get("sleeve") or ""): row
        for row in (raw or [])
        if isinstance(row, dict) and row.get("sleeve")
    }


def _dyn_date_label(now_s: float, days_ahead: int = 5, *, with_year: bool = False) -> str:
    dt = datetime.fromtimestamp(float(now_s) + float(days_ahead) * 86400.0, timezone.utc)
    if with_year:
        return f"{dt.strftime('%b')} {dt.day}, {dt.year}"
    return f"{dt.strftime('%b')} {dt.day}"


def _make_aaa_gas_markets(
    now_s: float,
    *,
    week_strike: float = 3.75,
    month_strike: float = 3.75,
    week_question: Optional[str] = None,
    month_question: Optional[str] = None,
    week_neg_risk: bool = False,
    month_neg_risk: bool = False,
    week_source: str = "https://gasprices.aaa.com/",
    month_source: str = "https://gasprices.aaa.com/",
    ask_week_no: float = 0.45,
    ask_month_yes: float = 0.46,
) -> Tuple[List[Any], Dict[str, Any]]:
    d_week = _dyn_date_label(now_s, 4, with_year=True)
    d_month = _dyn_date_label(now_s, 11, with_year=True)
    w_q = week_question or f"Will US regular gas price reach ${week_strike:.2f} by {d_week}?"
    m_q = month_question or f"Will US regular gas price reach ${month_strike:.2f} by {d_month}?"
    m_week = _make_canonical_market(
        market_id="92001",
        question=w_q,
        description="Resolves based on AAA national regular gasoline average by 11:59 PM ET.",
        resolution_source=week_source,
        neg_risk=week_neg_risk,
        neg_risk_market_id="nr_gas_w" if week_neg_risk else "",
        yes_token_id="y_gas_w",
        no_token_id="n_gas_w",
        fee_rate_bps=400.0,
        end_ts=now_s + 4 * 86400.0,
        tags=("economics", "gas"),
    )
    m_month = _make_canonical_market(
        market_id="92002",
        question=m_q,
        description="Resolves based on AAA national regular gasoline average by 11:59 PM ET.",
        resolution_source=month_source,
        neg_risk=month_neg_risk,
        neg_risk_market_id="nr_gas_m" if month_neg_risk else "",
        yes_token_id="y_gas_m",
        no_token_id="n_gas_m",
        fee_rate_bps=400.0,
        end_ts=now_s + 11 * 86400.0,
        tags=("economics", "gas"),
    )
    books = {
        "y_gas_w": _make_book("y_gas_w", market_id="92001", asks=[(0.58, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        "n_gas_w": _make_book("n_gas_w", market_id="92001", asks=[(ask_week_no, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        "y_gas_m": _make_book("y_gas_m", market_id="92002", asks=[(ask_month_yes, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        "n_gas_m": _make_book("n_gas_m", market_id="92002", asks=[(0.58, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
    }
    return [m_week, m_month], books


def _extract_opp_class_and_payoff(item: Any) -> Tuple[str, float]:
    if isinstance(item, Mapping):
        raw_cls = item.get("opportunity_class")
        cls_s = str(getattr(raw_cls, "value", raw_cls) or "").upper()
        pay = float(item.get("min_state_net_payoff_usd") or 0.0)
        return cls_s, pay
    proof = getattr(item, "proof", None)
    if proof is not None:
        raw_cls = getattr(proof, "opportunity_class", "")
        cls_s = str(getattr(raw_cls, "value", raw_cls) or "").upper()
        pay = float(getattr(proof, "min_state_net_payoff_usd", 0.0) or 0.0)
        return cls_s, pay
    return "", 0.0


def _run_gas_r0_detector_probe(
    markets: Sequence[Any],
    books: Mapping[str, Any],
    now_s: float,
) -> Tuple[List[Any], List[Any]]:
    macro = _import_mod("src.polymarket_research.macro_counting_ctf_engine")
    dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
    uav = _import_mod("src.polymarket_research.universal_arb_verifier")
    ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
    all_items: List[Any] = []

    macro_fn = getattr(macro, "detect_gas_cross_horizon_and_ladder_r0", None)
    if callable(macro_fn):
        try:
            out = macro_fn(markets, books, verifier=ver)
        except TypeError:
            try:
                out = macro_fn(markets, books)
            except TypeError:
                out = []
        if isinstance(out, tuple) and out:
            out = out[0]
        if isinstance(out, list):
            all_items.extend(out)

    for fn_name in ("detect_family_f_price_strike_ladders", "detect_family_e_temporal_deadline_arbitrage"):
        fn = getattr(dls, fn_name, None)
        if callable(fn):
            out = fn(markets, books, verifier=ver, now_ts=now_s)
            if isinstance(out, tuple) and out:
                out = out[0]
            if isinstance(out, list):
                all_items.extend(out)

    admitted = []
    for item in all_items:
        cls_s, pay = _extract_opp_class_and_payoff(item)
        if cls_s in ("CLASS_A", "CLASS_B") and pay > 0.0:
            admitted.append(item)
    return admitted, all_items


def _make_two_market_implication_proof(
    *,
    relation: str,
    ask_a_yes: float = 0.50,
    ask_a_no: float = 0.50,
    ask_b_yes: float = 0.45,
    ask_b_no: float = 0.55,
    fee_bps: float = 400.0,
    cancel_rule_a: str = "50_50",
    cancel_rule_b: str = "50_50",
    oracle_mismatch: bool = False,
    timezone_mismatch: bool = False,
    market_id_a: str = "910001",
    market_id_b: str = "910002",
    buy_legs: Optional[Sequence[Tuple[str, float]]] = None,
):
    uav = _import_mod("src.polymarket_research.universal_arb_verifier")
    now_s = time.time()
    ya = _make_book(f"ya_{market_id_a}", market_id=market_id_a, asks=[(ask_a_yes, 50.0)], fee_rate_bps=fee_bps, now_ts=now_s)
    na = _make_book(f"na_{market_id_a}", market_id=market_id_a, asks=[(ask_a_no, 50.0)], fee_rate_bps=fee_bps, now_ts=now_s)
    yb = _make_book(f"yb_{market_id_b}", market_id=market_id_b, asks=[(ask_b_yes, 50.0)], fee_rate_bps=fee_bps, now_ts=now_s)
    nb = _make_book(f"nb_{market_id_b}", market_id=market_id_b, asks=[(ask_b_no, 50.0)], fee_rate_bps=fee_bps, now_ts=now_s)
    ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
    return ver.verify_logical_implication_pair(
        candidate_id=f"test_{relation}_{market_id_a}_{market_id_b}",
        family="E",
        yes_book_a=ya,
        no_book_a=na,
        yes_book_b=yb,
        no_book_b=nb,
        relation=relation,
        buy_legs=buy_legs,
        cancel_rule_a=cancel_rule_a,
        cancel_rule_b=cancel_rule_b,
        oracle_mismatch=oracle_mismatch,
        timezone_mismatch=timezone_mismatch,
    )


# ===========================================================================
# TIER 1: FEATURE COVERAGE TESTS (F1-F10, >=5 per feature, 55 tests total)
# ===========================================================================

class Tier1FeatureCoverageTests(unittest.IsolatedAsyncioTestCase):
    """Tier 1 opaque-box coverage of core feature contracts F1-F10."""

    # --- F1: CLOB Open-Orders Cache Refresh ---

    async def test_t1_f1_01_empty_active_positions_refreshes_clob_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            orders = [
                {"id": "ord_f1_1", "status": "LIVE", "side": "BUY", "price": "0.98", "original_size": "12", "size_matched": "0", "created_at": time.time()},
                {"id": "ord_f1_2", "status": "OPEN", "side": "BUY", "price": "0.97", "original_size": "10", "size_matched": "0", "created_at": time.time()},
            ]
            with _isolated_harvester_env(tmp):
                h = _make_live_shape_harvester(
                    tmp,
                    open_orders=orders,
                    active_positions={},
                    pending_entry_intents={"intent_1": {"entry_order_id": "ord_f1_1", "token_id": "tok1", "ts": time.time()}},
                )
                await h.check_resolutions_and_manage_positions()
                cache_p = h._clob_open_orders_cache_path
                if not cache_p.exists():
                    self.fail(
                        "Awaiting M1 implementation: check_resolutions_and_manage_positions returned early on empty "
                        "active_positions before refreshing CLOB open-orders cache"
                    )
                cached = json.loads(cache_p.read_text(encoding="utf-8"))
                self.assertEqual([o["id"] for o in cached], ["ord_f1_1", "ord_f1_2"])

    def test_t1_f1_02_refresh_clob_open_orders_cache_impl_atomic_write(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            h = SimpleNamespace(_clob_open_orders_cache_path=tmp / "clob_cache.json", _last_clob_open_orders_cache_write_ts=0.0, dry_run=True)
            orders = [{"id": "o_atom_1", "status": "LIVE", "side": "BUY", "price": "0.98", "original_size": "10", "size_matched": "0"}]
            ok = rp.refresh_clob_open_orders_cache_impl(h, orders, now_ts=1000.0, min_interval_sec=0.0)
            self.assertTrue(ok)
            self.assertEqual(json.loads((tmp / "clob_cache.json").read_text(encoding="utf-8")), orders)

    def test_t1_f1_03_command_center_fresh_clob_cache_verified(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            snap = _run_offline_cc_probe(
                Path(td),
                {
                    "_mock_clob_cache_age_sec": 3.0,
                    "_mock_open_orders": [
                        {"id": "cc_1", "status": "LIVE", "side": "BUY", "price": 0.98, "original_size": 12.0, "size_matched": 0.0, "asset_id": "tok_cc_1"}
                    ],
                },
            )
            self.assertFalse(snap["clob_cache_stale"])
            self.assertTrue(snap["clob_orders_verified"])
            self.assertEqual(snap["clob_cache_source"], "mock_open_orders")

    def test_t1_f1_04_accountant_counts_working_buy_orders_fresh_cache(self) -> None:
        acc_mod = _import_mod("src.paa_os.accountant")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake_cache = tmp / "dominus_clob_open_orders_cache.json"
            orders = [
                {"id": "acc_1", "status": "LIVE", "side": "BUY", "price": "0.98", "original_size": "10", "size_matched": "0", "created_at": time.time()},
                {"id": "acc_2", "status": "OPEN", "side": "BUY", "price": "0.97", "original_size": "10", "size_matched": "2", "created_at": time.time()},
            ]
            fake_cache.write_text(json.dumps(orders), encoding="utf-8")
            (tmp / "live_harvester_state.json").write_text(json.dumps({"pending_entry_intents": {}, "active_positions": {}, "closed_positions": []}), encoding="utf-8")
            orig_path_cls = acc_mod.Path

            def _patched_path(*parts):
                p = orig_path_cls(*parts)
                if str(p).replace("\\", "/").endswith("/tmp/dominus_clob_open_orders_cache.json"):
                    return fake_cache
                return p

            acct = acc_mod.PAAAccountant(db=SimpleNamespace(), budget=SimpleNamespace(), data_dir=tmp, autonomy_cfg=_load_autonomy_cfg())
            with patch.object(acc_mod, "Path", side_effect=_patched_path):
                metrics = acct._compute_riskless_live_and_quoting_metrics({"portfolio_nav_book_usd": 263.94, "live_by_sleeve": {}})
            self.assertEqual(metrics["working_maker_buy_orders_count"], 2)
            self.assertAlmostEqual(metrics["working_maker_quoting_usd"], 17.56, places=2)

    def test_t1_f1_05_strict_open_orders_raises_on_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), open_orders=None)
            h.executor._return_none_orders = True
            with self.assertRaises(RuntimeError):
                h._strict_open_orders()

    # --- F2: Tick Size Validation ---

    def test_t1_f2_01_emit_sll_preserves_001_tick_in_096_zone(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tok = "tok_tick_097"
            daemon = _make_sll_daemon_stub(tmp, tok, tick=0.01)
            bk_win = {
                "minimum_tick_size": "0.01",
                "bids": [{"price": 0.97, "size": 50.0}],
                "asks": [{"price": 0.99, "size": 50.0}],
                "_s2_meta": {"volume24hr": 2000.0},
            }
            bk_opp = {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.03, "size": 50.0}]}
            c_path = tmp / "cand.jsonl"
            d_c_path = tmp / "default_cand.jsonl"
            s_path = tmp / "state.json"
            d_s_path = tmp / "default_state.json"
            now_ts = time.time()
            with patch.object(rp, "_write_and_notify_live_cand", return_value=True) as mock_write:
                emitted = rp.emit_single_leg_maker_lock_cand_impl(
                    daemon,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="ETH",
                    dedupe_key="k_tick_1",
                    pair_dedupe_key="pk_tick_1",
                    token_id=tok,
                    opp_token_id="tok_opp_097",
                    market_id="901001",
                    condition_id="0xcond_tick_1",
                    side_label="YES",
                    display_label="TickTest",
                    bk_win=bk_win,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 900.0,
                    now_ts=now_ts,
                    min_resting_bid=0.95,
                    max_resting_bid=0.995,
                    min_maker_edge=0.004,
                    max_opp_bid=0.05,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=_extract_best_bid_stub,
                    cand_file=c_path,
                    default_cand_path=d_c_path,
                    state_file=s_path,
                    default_state_path=d_s_path,
                )
            self.assertTrue(emitted)
            cand = mock_write.call_args[0][1]
            if abs(float(cand.get("leg_a_tick_size") or 0.0) - 0.01) > 1e-6:
                self.fail(
                    f"Awaiting M1 implementation: emit_single_leg_maker_lock_cand_impl forced sub-cent tick "
                    f"{cand.get('leg_a_tick_size')} in >=0.96 zone despite authoritative 0.01 tick"
                )
            bid_px = float(cand["anchor_bid_px"])
            self.assertLess(abs(round(bid_px * 100.0) - bid_px * 100.0), 1e-6)

    def test_t1_f2_02_resolve_sll_tick_size_ws_and_book_precedence(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        ex = SimpleNamespace(_clob_400_tick_until={}, _enforced_tick_override_until={})
        ws_001 = SimpleNamespace(get_tick_size=lambda tok: 0.01)
        tk1 = rp.resolve_harvester_sll_tick_size(ex, "t1", {}, bk_win={"minimum_tick_size": "0.001"}, mkt_ws=ws_001, price_hint=0.97)
        self.assertAlmostEqual(tk1, 0.01, places=6)
        tk2 = rp.resolve_harvester_sll_tick_size(ex, "t2", {}, bk_win={"minimum_tick_size": "0.001"}, mkt_ws=None, price_hint=0.97)
        self.assertAlmostEqual(tk2, 0.001, places=6)

    def test_t1_f2_03_quantize_clob_fok_order_honors_001_tick(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        q_mid = uav.quantize_clob_fok_order(10.0, 0.85, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_mid["valid"])
        self.assertAlmostEqual(q_mid["quantized_price"], 0.85, places=4)
        self.assertAlmostEqual(q_mid["tick_size"], 0.01, places=4)
        q_hi = uav.quantize_clob_fok_order(10.0, 0.97, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_hi["valid"])
        self.assertAlmostEqual(q_hi["quantized_price"], 0.97, places=4)
        if abs(float(q_hi["tick_size"]) - 0.01) > 1e-4:
            self.fail(
                f"Awaiting M1 implementation: quantize_clob_fok_order returned tick_size={q_hi['tick_size']} "
                "at 0.97 despite explicit_tick_size=0.01"
            )
        q_974 = uav.quantize_clob_fok_order(10.0, 0.974, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_974["valid"])
        self.assertAlmostEqual(q_974["tick_size"], 0.01, places=4)
        self.assertAlmostEqual(q_974["quantized_price"], 0.98, places=4)

    def test_t1_f2_04_quantize_clob_fok_order_honors_0001_subcent_tick(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        q = uav.quantize_clob_fok_order(10.0, 0.992, side="BUY", explicit_tick_size=0.001)
        self.assertTrue(q["valid"])
        self.assertAlmostEqual(q["quantized_price"], 0.992, places=4)
        self.assertAlmostEqual(q["tick_size"], 0.001, places=4)

    def test_t1_f2_05_clob_400_tick_override_takes_precedence(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        ex = SimpleNamespace(_clob_400_tick_until={"t400": (0.01, time.monotonic() + 300.0)}, _enforced_tick_override_until={})
        ws = SimpleNamespace(get_tick_size=lambda tok: 0.001)
        tk = rp.resolve_harvester_sll_tick_size(ex, "t400", {}, bk_win={"minimum_tick_size": "0.001"}, mkt_ws=ws, price_hint=0.98)
        self.assertAlmostEqual(tk, 0.01, places=6)

    # --- F3: Host RAM / Swapless Protection & Protected Units ---

    def test_t1_f3_01_all_systemd_services_disable_swap_and_bound_ram(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        services = [REPO_ROOT / "systemd" / u for u in dep.ALWAYS_SYNC_SYSTEMD_UNITS if u.endswith(".service")]
        self.assertGreaterEqual(len(services), 15)
        for svc in services:
            txt = svc.read_text(encoding="utf-8")
            self.assertIn("MemorySwapMax=0", txt, f"{svc.name} missing MemorySwapMax=0")
            self.assertIn("MemoryMax=", txt, f"{svc.name} missing finite MemoryMax=")

    def test_t1_f3_02_user_systemd_tuning_dropins_set_swap_zero(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        self.assertGreaterEqual(len(dep.USER_SYSTEMD_TUNING_DROPINS), 5)
        for unit, body in dep.USER_SYSTEMD_TUNING_DROPINS.items():
            self.assertIn("MemorySwapMax=0", body, f"{unit} drop-in missing MemorySwapMax=0")
            if unit not in dep.PAA_TIMER_SERVICE_UNITS:
                self.assertIn("MemoryMax=", body, f"{unit} drop-in missing MemoryMax=")

    def test_t1_f3_03_protected_uptime_units_contains_cross_venue_shadow(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        self.assertIn("polymarket-cross-venue-shadow.service", dep.PROTECTED_UPTIME_UNITS)

    def test_t1_f3_04_should_not_restart_cross_venue_when_unchanged(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        self.assertFalse(dep.should_restart_cross_venue_shadow(cv_changed=False, cv_is_active=True, unit_exists=True))

    def test_t1_f3_05_sync_remote_systemd_preserves_protected_unit(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        with tempfile.TemporaryDirectory() as td:
            user_sysd = Path(td)
            prot = user_sysd / "polymarket-cross-venue-shadow.service"
            sentinel = "# PRESERVED_STAGE_G_SENTINEL\n"
            prot.write_text(sentinel, encoding="utf-8")
            changed = dep.sync_remote_systemd_base_units(
                REPO_ROOT / "systemd",
                user_sysd,
                cv_changed=False,
                cv_is_active=True,
            )
            self.assertNotIn("polymarket-cross-venue-shadow.service", changed)
            self.assertEqual(prot.read_text(encoding="utf-8"), sentinel)

    # --- F4: Funnel Sizing, D1 Isolation, UMA_READY1, Zero-Fill Telemetry ---

    def test_t1_f4_01_walk_2l_live_clip_seed_fallback_succeeds_on_scale_budgets(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        bk_a = {"asks": [{"price": 0.45, "size": 30.0}]}
        bk_b = {"asks": [{"price": 0.50, "size": 30.0}]}
        res = rp.walk_2l_live_clip_with_seed_fallback(
            bk_a, bk_b, {"fee_rate": 0.0}, {"fee_rate": 0.0}, 0.990, budgets=(20.0, 10.0, 7.25)
        )
        self.assertTrue(res.get("filled"))
        self.assertGreaterEqual(int(res.get("shares") or 0), 5)
        self.assertLessEqual(float(res.get("box_cost_net") or 1.0), 0.990)

    def test_t1_f4_02_compute_gatling_clip_budget_scales_at_263_94(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        clip_140 = rp.compute_gatling_clip_budget_usd(live_equity=140.0, free_cash=140.0, box_type="DOMINANCE")
        clip_d1 = rp.compute_gatling_clip_budget_usd(live_equity=263.94, free_cash=263.94, box_type="DOMINANCE")
        clip_500 = rp.compute_gatling_clip_budget_usd(live_equity=500.0, free_cash=500.0, box_type="DOMINANCE")
        self.assertGreater(clip_d1, 22.0)
        self.assertLess(clip_d1, 80.0)
        self.assertGreater(clip_d1, clip_140)
        self.assertGreater(clip_500, clip_d1)

    def test_t1_f4_03_uma_ready1_decoupled_from_protocol_v2_math_trap(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        scored = rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=600.0, disputed=False)
        self.assertIsNotNone(scored)
        self.assertEqual(scored["sleeve"], "UMA_READY1_LIVENESS_PRIORITY")
        self.assertGreater(scored["velocity_bps_per_hour"], 0.0)
        if "UMA_READY1_LIVENESS_PRIORITY" in rp.PROTOCOL_V2_MATH_SLEEVES:
            self.fail(
                "Awaiting M1 implementation: UMA_READY1_LIVENESS_PRIORITY is still trapped in "
                "riskless_protocol_v2_expansion.PROTOCOL_V2_MATH_SLEEVES (PCL-002 block)"
            )

    def test_t1_f4_04_harvester_snapshot_funnel_exposes_by_sleeve_and_reject_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            h = _make_live_shape_harvester(tmp)
            fn = h._snapshot_ft_live_funnel(now_utc_iso="2026-11-19T04:00:00Z")
            self.assertIn("by_sleeve", fn)
            self.assertIn("reject_reasons", fn)
            self.assertIn("D1_SAME_ORACLE_DOMINANCE_BOX", fn["by_sleeve"])
            snap = _run_offline_cc_probe(tmp, {"ft_live_funnel": fn})
            hf = snap["harvester_funnel"]
            self.assertIn("per_sleeve_funnel", hf)
            self.assertIn("ft_rejection_reasons", hf)
            self.assertEqual(hf["ft_rejection_reasons"].get("NO_ELIGIBLE_ASK_DEPTH"), 3)

    def test_t1_f4_05_d1_isolation_no_cross_sleeve_poisoning(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), enforce_standing_r0_mandate=True)
            cand = _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE")
            by_sl = {
                "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 0, "losses": 0, "win_rate_pct": 100.0},
                "UNRELATED_SHADOW_SLEEVE": {"closed": 10, "losses": 5, "win_rate_pct": 50.0},
            }
            rb_d1_synth = dict(_load_risk_cfg()["riskless_boxes"])
            rb_d1_synth["paused_riskless_sleeves"] = [
                s for s in (rb_d1_synth.get("paused_riskless_sleeves") or [])
                if str(s).strip().upper() != "D1_SAME_ORACLE_DOMINANCE_BOX"
            ]
            allowed, own_grad, reason = st_c.evaluate_d1_and_r0_box_graduation_gate(
                h,
                cand,
                box_type="DOMINANCE",
                sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset="BTC",
                zero_fee_box=False,
                zf_c1_merge_ok=False,
                zf1_cap=0.9985,
                ft_cert_2l=True,
                by_sl_map=by_sl,
                by_da_map={},
                exp_d1=set(),
                rb_gov_m=rb_d1_synth,
                rcfg_b1={},
                enforce_paused_rb=True,
                riskless_only_mode=True,
                now_ts=time.time(),
            )
            self.assertTrue(allowed, reason)
            self.assertTrue(own_grad)

    # --- F5: Strict Zero-Loss R0 Enforcement ---

    def test_t1_f5_01_authoritative_config_enforces_strict_r0_and_pauses_r1(self) -> None:
        cfg = _load_risk_cfg()
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        rb = cfg["riskless_boxes"]
        self.assertTrue(rb["strict_pure_riskless_mode"])
        paused = {str(s).upper() for s in (rb.get("paused_riskless_sleeves") or [])}
        # Losing / directional sleeves must ALWAYS remain paused
        for must_pause in ("GAS1_AAA_GASOLINE_LOCK", "W2_FORECAST_TAIL", "SOC2_EXACT_SCORE_2D_LATTICE", "MKR_REWARD_LOCKED_CARRY"):
            self.assertIn(must_pause, paused)
        if bool(rb.get("enable_guarded_r1_canaries_live", False)):
            self.assertLessEqual(float(rb.get("s2_max_candle_nav_pct", 1.0)), 0.05)
            self.assertLessEqual(float(rb.get("r1_max_nav_pct", 1.0)), 0.05)
            if bool(rb.get("enable_s2_twap_lock_live", False)):
                self.assertNotIn("S2_EXACT_TWAP_LOCK", paused)
                self.assertNotIn("S2_RTDS_EXACT_TWAP_INTEGRATOR", paused)
        else:
            self.assertIs(rb.get("enable_s2_twap_lock_live"), False)
            for sl_r1 in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
                self.assertIn(sl_r1, paused)

    def test_t1_f5_02_stage_c_strict_gate_rejects_sp2_b2_s2(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = copy.deepcopy(_load_risk_cfg()["riskless_boxes"])
        rb_cfg["enable_guarded_r1_canaries_live"] = False
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), dry_run=False)
            for slv, btype in (
                ("SP2_NBA_ENDGAME_LOCK", "SINGLE_LEG_LOCK"),
                ("B2_BARRIER_NO_LOCK", "SINGLE_LEG_LOCK"),
                ("S2_EXACT_TWAP_LOCK", "SINGLE_LEG_MAKER_LOCK"),
                ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "SINGLE_LEG_MAKER_LOCK"),
            ):
                cand = _make_2leg_cand_dict(
                    sleeve_source=slv,
                    box_type=btype,
                    leg_count=1,
                    p_model=0.9999,
                    extra={"rem_sec": 300.0},
                )
                veto = st_c.check_strict_pure_riskless_candidate_gate(h, cand, rb_cfg, is_maker=(btype == "SINGLE_LEG_MAKER_LOCK"))
                if veto is None:
                    self.fail(f"Awaiting M1 implementation: Stage-C check_strict_pure_riskless_candidate_gate admitted R1 sleeve {slv}")

    def test_t1_f5_03_stage_c_admits_genuine_r0_boxes_with_positive_payoff(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = copy.deepcopy(_load_risk_cfg()["riskless_boxes"])
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), dry_run=False)
            fixtures = [
                _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="DOMINANCE"),
                _make_2leg_cand_dict(
                    sleeve_source="C1_BINARY_COMPLETE_SET",
                    box_type="COMPLETE_SET",
                    market_id_a="820001",
                    market_id_b="820001",
                    condition_id_a="0xsame_c1",
                    condition_id_b="0xsame_c1",
                ),
                _make_2leg_cand_dict(sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", box_type="DOMINANCE"),
                _make_2leg_cand_dict(sleeve_source="COND1_MACRO_PARTITION_BOX", box_type="MACRO_DOMINANCE"),
                _make_2leg_cand_dict(
                    sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",
                    box_type="NEGRISK_CONVERT",
                    extra={
                        "convert_mode": "NR2_PURE_CASH_CONVERT",
                        "no_legs": [{"market_id": "830001", "token_id": "nt1"}, {"market_id": "830002", "token_id": "nt2"}],
                        "liquid_yes_sells": [],
                    },
                ),
            ]
            for cand in fixtures:
                veto = st_c.check_strict_pure_riskless_candidate_gate(h, cand, rb_cfg, is_maker=False)
                self.assertIsNone(veto, f"Unexpected veto for {cand['sleeve_source']}: {veto}")
                self.assertTrue(st_c.is_verified_full_throttle_2leg_box(cand), f"Failed 2leg cert: {cand['sleeve_source']}")

    def test_t1_f5_04_executor_atomic_box_dry_run_guarantees_nonnegative_profit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ex = _make_bare_dry_executor(Path(td))
            res = ex.execute_atomic_dominance_box(
                "box_r0_1",
                "tok_a",
                "YES_A",
                0.45,
                "tok_b",
                "NO_B",
                0.50,
                shares=10,
                max_box_cost_net=0.990,
                fee_rate=0.0,
            )
            self.assertTrue(res["success"], res)
            self.assertFalse(res["legged_out"])
            self.assertLess(res["worst_box_cost_net"], 0.990)
            self.assertGreater(res["guaranteed_min_profit_usd"], 0.0)

    def test_t1_f5_05_net_delivered_box_shares_formula(self) -> None:
        ex_mod = _import_mod("src.polymarket_research.polymarket_live_executor")
        self.assertAlmostEqual(ex_mod.PolymarketLiveExecutor._net_delivered_box_shares(10.0, 0.035, True), 9.65, places=6)
        self.assertAlmostEqual(ex_mod.PolymarketLiveExecutor._net_delivered_box_shares(10.0, 0.035, False), 10.0, places=6)

    # --- F6: Pure-R0 Hit-Price Model (B3_BARRIER_MONO_BOX) ---

    def test_t1_f6_01_b3_upward_hit_price_box_positive_across_all_states_and_void(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        yes_lo = _make_book("y_hit_up_350", market_id="601", asks=[(0.46, 40.0)], fee_rate_bps=400.0, now_ts=now_s)
        no_hi = _make_book("n_hit_up_360", market_id="602", asks=[(0.47, 40.0)], fee_rate_bps=400.0, now_ts=now_s)
        states = (
            uav.StateSpec("MAX_BELOW_350", {"y_hit_up_350": 0.0, "n_hit_up_360": 1.0}, 0.25),
            uav.StateSpec("MAX_IN_350_360", {"y_hit_up_350": 1.0, "n_hit_up_360": 1.0}, 0.25),
            uav.StateSpec("MAX_GTE_360", {"y_hit_up_350": 1.0, "n_hit_up_360": 0.0}, 0.25),
            uav.StateSpec("VOID_50_50", {"y_hit_up_350": 0.5, "n_hit_up_360": 0.5}, 0.25, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="b3_up_350_360",
            family="D",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "y_hit_up_350", market_id="601"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "n_hit_up_360", market_id="602"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"y_hit_up_350": yes_lo, "n_hit_up_360": no_hi})
        self.assertEqual(proof.opportunity_class, uav.OpportunityClass.CLASS_B)
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f6_02_b3_downward_hit_price_box_positive_across_all_states_and_void(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        yes_hi = _make_book("y_hit_dn_140", market_id="611", asks=[(0.45, 40.0)], fee_rate_bps=400.0, now_ts=now_s)
        no_lo = _make_book("n_hit_dn_130", market_id="612", asks=[(0.48, 40.0)], fee_rate_bps=400.0, now_ts=now_s)
        states = (
            uav.StateSpec("MIN_LTE_130", {"y_hit_dn_140": 1.0, "n_hit_dn_130": 0.0}, 0.25),
            uav.StateSpec("MIN_IN_130_140", {"y_hit_dn_140": 1.0, "n_hit_dn_130": 1.0}, 0.25),
            uav.StateSpec("MIN_ABOVE_140", {"y_hit_dn_140": 0.0, "n_hit_dn_130": 1.0}, 0.25),
            uav.StateSpec("VOID_50_50", {"y_hit_dn_140": 0.5, "n_hit_dn_130": 0.5}, 0.25, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="b3_dn_140_130",
            family="D",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "y_hit_dn_140", market_id="611"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "n_hit_dn_130", market_id="612"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"y_hit_dn_140": yes_hi, "n_hit_dn_130": no_lo})
        self.assertEqual(proof.opportunity_class, uav.OpportunityClass.CLASS_B)
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f6_03_detect_barrier_monotonicity_boxes_finds_valid_up_and_down(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        rows = [
            {"direction": "UP", "strike": 350.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "fee_rate": 0.04},
            {"direction": "UP", "strike": 360.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.47, "start_ts": 1000.0, "fee_rate": 0.04},
            {"direction": "DOWN", "strike": 130.0, "market_id": "m3", "yes_token": "y3", "no_token": "n3", "ask_yes": 0.30, "ask_no": 0.48, "start_ts": 1000.0, "fee_rate": 0.04},
            {"direction": "DOWN", "strike": 140.0, "market_id": "m4", "yes_token": "y4", "no_token": "n4", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "fee_rate": 0.04},
        ]
        arbs = bo.detect_barrier_monotonicity_boxes(rows, fee_rate=0.04, max_box_cost_net=0.990)
        dirs = {a["direction"] for a in arbs}
        self.assertEqual(dirs, {"UP", "DOWN"})
        self.assertTrue(all(a["box_cost_net"] <= 0.990 for a in arbs))

    def test_t1_f6_04_b3_registered_in_stage_c_r0_allowlists(self) -> None:
        _assert_r0_sleeve_registered(self, "B3_BARRIER_MONO_BOX")

    def test_t1_f6_05_b3_non_crypto_hit_price_expansion_supported(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        sample_events = [
            ("GOOGL", "googl-hit-price-monthly", "What price will Alphabet (GOOGL) hit in November?", 350.0, 360.0),
            ("PLTR", "pltr-hit-price-monthly", "What price will Palantir (PLTR) hit in November?", 60.0, 70.0),
            ("WTI", "wti-hit-price-monthly", "What price will WTI Crude Oil hit in November?", 70.0, 75.0),
            ("XAU", "gold-hit-price-monthly", "What price will Gold (XAU) hit in November?", 2600.0, 2700.0),
        ]
        for sym, slug, title, k_lo, k_hi in sample_events:
            ev = {
                "id": f"ev_{sym.lower()}",
                "title": title,
                "startDate": "2026-11-01T00:00:00Z",
                "endDate": "2026-11-30T23:59:59Z",
                "markets": [
                    {
                        "id": f"m_{sym.lower()}_lo",
                        "conditionId": f"0x{sym.lower()}_lo",
                        "question": f"Will {sym} reach ${k_lo:g}?",
                        "groupItemTitle": f"↑ ${k_lo:g}",
                        "clobTokenIds": [f"y_{sym}_lo", f"n_{sym}_lo"],
                        "startDate": "2026-11-01T00:00:00Z",
                        "feeType": "finance_prices_fees",
                        "feesEnabled": True,
                    },
                    {
                        "id": f"m_{sym.lower()}_hi",
                        "conditionId": f"0x{sym.lower()}_hi",
                        "question": f"Will {sym} reach ${k_hi:g}?",
                        "groupItemTitle": f"↑ ${k_hi:g}",
                        "clobTokenIds": [f"y_{sym}_hi", f"n_{sym}_hi"],
                        "startDate": "2026-11-01T00:00:00Z",
                        "feeType": "finance_prices_fees",
                        "feesEnabled": True,
                    },
                ],
            }
            rungs = bo.parse_hit_event(ev, sym, "MONTHLY", slug)
            self.assertEqual(len(rungs), 2, f"parse_hit_event failed on non-crypto Hit-Price event {sym}")
            rows = [
                {
                    "direction": r.direction,
                    "strike": r.strike,
                    "market_id": r.market_id,
                    "condition_id": r.condition_id,
                    "yes_token": r.yes_token,
                    "no_token": r.no_token,
                    "ask_yes": 0.45 if idx == 0 else 0.30,
                    "ask_no": 0.60 if idx == 0 else 0.47,
                    "start_ts": r.start_ts,
                    "end_ts": r.end_ts,
                    "fee_rate": r.fee_rate,
                }
                for idx, r in enumerate(rungs)
            ]
            arbs = bo.detect_barrier_monotonicity_boxes(rows, fee_rate=0.04, max_box_cost_net=0.990)
            self.assertEqual(len(arbs), 1, f"detect_barrier_monotonicity_boxes failed for non-crypto {sym}")
            self.assertLessEqual(arbs[0]["box_cost_net"], 0.990)

        hit_syms = {str(item[0]).upper() for item in getattr(bo, "HIT_SERIES", ()) if item}
        non_crypto = hit_syms - {"BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE"}
        if not non_crypto:
            self.fail(
                "Awaiting M2 implementation: HIT_SERIES in barrier_onetouch_svi_engine.py still covers only "
                "7 crypto tickers (missing GOOGL/PLTR/WTI/XAU non-crypto Hit-Price series)"
            )

    # --- F7: Pure-R0 Crypto Range-vs-Above (V7_MBKT_INTERVAL_PARTITION 2-Leg) ---

    def test_t1_f7_01_projection_no_lt_k0_plus_no_gt_k0_pays_at_least_1(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        no_lt = _make_book("no_lt_80k", market_id="701", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        no_gt = _make_book("no_gt_80k", market_id="702", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        # States for P vs K0=80k: P < 80k -> (1, 1)? Wait: NO(<K0)=0, NO(>K0)=1 => $1; P=80k -> (1,1) => $2; P>80k -> (1,0) => $1
        states = (
            uav.StateSpec("P_LT_K0", {"no_lt_80k": 0.0, "no_gt_80k": 1.0}, 0.25),
            uav.StateSpec("P_EQ_K0", {"no_lt_80k": 1.0, "no_gt_80k": 1.0}, 0.25),
            uav.StateSpec("P_GT_K0", {"no_lt_80k": 1.0, "no_gt_80k": 0.0}, 0.25),
            uav.StateSpec("VOID_50_50", {"no_lt_80k": 0.5, "no_gt_80k": 0.5}, 0.25, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="mbkt_2l_no_lt_no_gt",
            family="E",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_lt_80k", market_id="701"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_gt_80k", market_id="702"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"no_lt_80k": no_lt, "no_gt_80k": no_gt})
        self.assertEqual(proof.opportunity_class, uav.OpportunityClass.CLASS_B)
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f7_02_projection_yes_gt_km_plus_no_gt_km_pays_at_least_1(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        yes_gte = _make_book("yes_gte_90k", market_id="711", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        no_gt = _make_book("no_gt_90k", market_id="712", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        states = (
            uav.StateSpec("P_LT_KM", {"yes_gte_90k": 0.0, "no_gt_90k": 1.0}, 0.25),
            uav.StateSpec("P_EQ_KM", {"yes_gte_90k": 1.0, "no_gt_90k": 1.0}, 0.25),
            uav.StateSpec("P_GT_KM", {"yes_gte_90k": 1.0, "no_gt_90k": 0.0}, 0.25),
            uav.StateSpec("VOID_50_50", {"yes_gte_90k": 0.5, "no_gt_90k": 0.5}, 0.25, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="mbkt_2l_yes_gte_no_gt",
            family="E",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "yes_gte_90k", market_id="711"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_gt_90k", market_id="712"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"yes_gte_90k": yes_gte, "no_gt_90k": no_gt})
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f7_03_projection_no_range_plus_no_gt_k2_pays_at_least_1(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        no_rng = _make_book("no_84_86", market_id="721", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        no_gt = _make_book("no_gt_86", market_id="722", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        states = (
            uav.StateSpec("P_LT_84", {"no_84_86": 1.0, "no_gt_86": 1.0}, 0.20),
            uav.StateSpec("P_IN_84_86", {"no_84_86": 0.0, "no_gt_86": 1.0}, 0.20),
            uav.StateSpec("P_EQ_86", {"no_84_86": 1.0, "no_gt_86": 1.0}, 0.20),
            uav.StateSpec("P_GT_86", {"no_84_86": 1.0, "no_gt_86": 0.0}, 0.20),
            uav.StateSpec("VOID_50_50", {"no_84_86": 0.5, "no_gt_86": 0.5}, 0.20, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="mbkt_2l_no_range_no_gt_k2",
            family="E",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_84_86", market_id="721"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_gt_86", market_id="722"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"no_84_86": no_rng, "no_gt_86": no_gt})
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f7_04_projection_no_range_plus_yes_gt_k0_strict_k0_lt_k1(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        # K0 = 82k < K1 = 84k < K2 = 86k: NO([84k, 86k)) + YES(>82k)
        no_rng = _make_book("no_84_86b", market_id="731", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        yes_gt = _make_book("yes_gt_82b", market_id="732", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s)
        states = (
            uav.StateSpec("P_LTE_82", {"no_84_86b": 1.0, "yes_gt_82b": 0.0}, 0.20),
            uav.StateSpec("P_IN_82_84", {"no_84_86b": 1.0, "yes_gt_82b": 1.0}, 0.20),
            uav.StateSpec("P_EQ_84", {"no_84_86b": 0.0, "yes_gt_82b": 1.0}, 0.20),
            uav.StateSpec("P_GTE_86", {"no_84_86b": 1.0, "yes_gt_82b": 1.0}, 0.20),
            uav.StateSpec("VOID_50_50", {"no_84_86b": 0.5, "yes_gt_82b": 0.5}, 0.20, is_edge_or_void_state=True),
        )
        cand = uav.CandidateStructure(
            candidate_id="mbkt_2l_no_range_yes_gt_k0",
            family="E",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_84_86b", market_id="731"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "yes_gt_82b", market_id="732"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, {"no_84_86b": no_rng, "yes_gt_82b": yes_gt})
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f7_05_v7_mbkt_registered_in_standing_and_certified_2leg(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        desc_open_hi = (
            "Resolves based on Binance BTCUSDT 1m candle close closing price; "
            "upper bound strictly less than $86,000 [L, U)."
        )
        desc_close = "Resolves based on Binance BTCUSDT 1m candle close closing price."
        m_lt80 = _make_canonical_market(
            market_id="740", question=f"Will BTC be below $80,000 on {d5}?", group_item_title="<$80,000",
            description=desc_close, yes_token_id="y740", no_token_id="n740", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gt80 = _make_canonical_market(
            market_id="740b", question=f"Will BTC be above $80,000 on {d5}?", group_item_title=">$80,000",
            description=desc_close, yes_token_id="y740b", no_token_id="n740b", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gt82 = _make_canonical_market(
            market_id="740c", question=f"Will BTC be above $82,000 on {d5}?", group_item_title=">$82,000",
            description=desc_close, yes_token_id="y740c", no_token_id="n740c", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_rng = _make_canonical_market(
            market_id="741", question=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_item_title="$84,000-$86,000",
            description=desc_open_hi, neg_risk=True, neg_risk_market_id="nr_btc_nov25",
            yes_token_id="y741", no_token_id="n741", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gt86 = _make_canonical_market(
            market_id="742", question=f"Will BTC be above $86,000 on {d5}?", group_item_title=">$86,000",
            description=desc_close, neg_risk=True, neg_risk_market_id="nr_btc_nov25",
            yes_token_id="y742", no_token_id="n742", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gte86 = _make_canonical_market(
            market_id="742b", question=f"Will BTC be at least $86,000 on {d5}?", group_item_title=">=$86,000",
            description=desc_close, yes_token_id="y742b", no_token_id="n742b", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_rng_closed = _make_canonical_market(
            market_id="743", question=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_item_title="$84,000-$86,000",
            description=f"{desc_close} Inclusive of both endpoints.", yes_token_id="y743", no_token_id="n743", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        p_rng = dls.parse_strike_contract(m_rng)
        self.assertIsNotNone(p_rng)
        self.assertTrue(p_rng.lower_inclusive)
        self.assertFalse(p_rng.upper_inclusive)
        self.assertEqual(p_rng.obs_mode, "CLOSE_AT_EXPIRY")
        self.assertEqual(p_rng.oracle_feed, "BINANCE_SPOT_USDT")

        parsed_all = [dls.parse_strike_contract(m) for m in (m_lt80, m_gt80, m_gt82, m_rng, m_gt86, m_gte86)]
        self.assertTrue(all(p is not None for p in parsed_all))
        ok_cov, _, cov_states = v7m.verify_contiguous_interval_cover(
            parsed_all, is_integer_domain=False, include_independent_partial_void=False
        )
        self.assertTrue(ok_cov)
        _, _, non_atomic_states = v7m.verify_contiguous_interval_cover(
            parsed_all[:2], is_integer_domain=False, include_independent_partial_void=True
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        books = {
            "y740": _make_book("y740", market_id="740", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n740": _make_book("n740", market_id="740", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y740b": _make_book("y740b", market_id="740b", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n740b": _make_book("n740b", market_id="740b", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y740c": _make_book("y740c", market_id="740c", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n740c": _make_book("n740c", market_id="740c", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y741": _make_book("y741", market_id="741", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n741": _make_book("n741", market_id="741", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y742": _make_book("y742", market_id="742", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n742": _make_book("n742", market_id="742", asks=[(0.45, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y742b": _make_book("y742b", market_id="742b", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n742b": _make_book("n742b", market_id="742b", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y743": _make_book("y743", market_id="743", asks=[(0.55, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n743": _make_book("n743", market_id="743", asks=[(0.46, 50.0)], fee_rate_bps=700.0, now_ts=now_s),
        }
        non_atomic_pf = ver.verify_and_simulate(
            uav.CandidateStructure(
                candidate_id="proj_1_non_atomic_trap",
                family="E",
                legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, "n740", market_id="740"), uav.ActionLeg(uav.ActionType.BUY_CLOB, "n740b", market_id="740b")),
                states=non_atomic_states,
                rule_verified=True,
            ),
            books,
        )
        self.assertLess(non_atomic_pf.min_state_net_payoff_usd, 0.0)
        for cid, t_a, m_a, t_b, m_b in (
            ("proj_1_no_lt_no_gt", "n740", "740", "n740b", "740b"),
            ("proj_2_yes_gte_no_gt", "y742b", "742b", "n742", "742"),
            ("proj_3_no_rng_no_gt", "n741", "741", "n742", "742"),
            ("proj_4_no_rng_yes_gt_k0", "n741", "741", "y740c", "740c"),
        ):
            cand = uav.CandidateStructure(
                candidate_id=cid,
                family="E",
                legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, t_a, market_id=m_a), uav.ActionLeg(uav.ActionType.BUY_CLOB, t_b, market_id=m_b)),
                states=cov_states,
                rule_verified=True,
            )
            pf = ver.verify_and_simulate(cand, books)
            self.assertGreater(pf.min_state_net_payoff_usd, 0.0, f"Projection {cid} failed: {pf.min_state_net_payoff_usd}")

        # Closed-upper-bound trap [84k, 86k] + >=86k fails at x == 86000!
        p_closed = dls.parse_strike_contract(m_rng_closed)
        p_gte86 = dls.parse_strike_contract(m_gte86)
        self.assertTrue(p_closed.upper_inclusive)
        _, _, closed_states = v7m.verify_contiguous_interval_cover([p_closed, p_gte86], is_integer_domain=False)
        trap_cand = uav.CandidateStructure(
            candidate_id="closed_upper_bound_trap",
            family="E",
            legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, "n743", market_id="743"), uav.ActionLeg(uav.ActionType.BUY_CLOB, "n742b", market_id="742b")),
            states=closed_states,
            rule_verified=True,
        )
        trap_pf = ver.verify_and_simulate(trap_cand, books)
        self.assertLess(trap_pf.min_state_net_payoff_usd, 0.0)

        # Non-atomic neg_risk=False (50_50) pairs must emit 0 CLASS_A/CLASS_B candidates under partial-void risk
        m_rng_na = _make_canonical_market(
            market_id="741_na", question=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_item_title="$84,000-$86,000",
            description=desc_open_hi, neg_risk=False, neg_risk_market_id="",
            yes_token_id="y741", no_token_id="n741", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gt86_na = _make_canonical_market(
            market_id="742_na", question=f"Will BTC be above $86,000 on {d5}?", group_item_title=">$86,000",
            description=desc_close, neg_risk=False, neg_risk_market_id="",
            yes_token_id="y742", no_token_id="n742", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        for na_pair in ([m_lt80, m_gt80], [m_rng_na, m_gt86_na]):
            res_na = v7m.detect_m_bucket_interval_partition_arbs(na_pair, books, verifier=ver, now_ts=now_s)
            self.assertEqual(
                [
                    r for r in res_na
                    if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
                    and r.proof.min_state_net_payoff_usd > 0.0
                ],
                [],
            )

        pending_m2: List[str] = []
        saw_atomic_negrisk_solve = False
        with patch.object(v7m, "solve_marginal_polytope_arb", wraps=v7m.solve_marginal_polytope_arb) as spy_solve:
            res_2l = v7m.detect_m_bucket_interval_partition_arbs([m_rng, m_gt86], books, verifier=ver, now_ts=now_s)
            for call in spy_solve.call_args_list:
                poly_mkts = call.kwargs.get("markets")
                if poly_mkts is None and len(call.args) >= 2:
                    poly_mkts = call.args[1]
                if poly_mkts is not None:
                    self.assertTrue(
                        all(pm.is_negrisk and pm.negrisk_group_id == "nr_btc_nov25" for pm in poly_mkts),
                        f"Expected atomic NegRisk cohort 'nr_btc_nov25', got {[(pm.market_id, pm.is_negrisk, pm.negrisk_group_id) for pm in poly_mkts]}",
                    )
                    if len(poly_mkts) > 0 and all(pm.is_negrisk and pm.negrisk_group_id == "nr_btc_nov25" for pm in poly_mkts):
                        saw_atomic_negrisk_solve = True
        if res_2l:
            self.assertTrue(
                saw_atomic_negrisk_solve,
                "Expected solve_marginal_polytope_arb to be invoked with atomic NegRisk cohort 'nr_btc_nov25'",
            )
        if not [
            r for r in res_2l
            if len(r.candidate.legs) <= 2
            and r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and r.proof.min_state_net_payoff_usd > 0.0
        ]:
            pending_m2.append("detect_m_bucket_interval_partition_arbs does not yet emit 2-leg Range-vs-Above projections")
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("V7_MBKT_INTERVAL_PARTITION"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    # --- F8: Pure-R0 Conjunction Polytope (V7_FRECHET_POLYTOPE_ARB) ---

    def _make_frechet_conjunction_fixture(self, *, same_event_atomic_void: bool = False, extra_desc_b: str = "", auth_b: str = "https://www.reuters.com", market_id_a: str = "801"):
        now_s = time.time()
        desc_common = "Official announcement confirmed by Reuters."
        m_a = _make_canonical_market(
            market_id=market_id_a,
            question="Will Candidate Alpha win Nomination X?",
            description=desc_common,
            resolution_source="https://www.reuters.com",
            yes_token_id=f"ya_{market_id_a}",
            no_token_id=f"na_{market_id_a}",
            end_ts=now_s + 86400.0,
            tags=("politics",),
        )
        m_b = _make_canonical_market(
            market_id=f"{market_id_a}b",
            question="Will Party Beta win Seat Y?",
            description=f"{desc_common} {extra_desc_b}".strip(),
            resolution_source=auth_b,
            yes_token_id=f"yb_{market_id_a}",
            no_token_id=f"nb_{market_id_a}",
            end_ts=now_s + 86400.0,
            tags=("politics",),
        )
        m_ab = _make_canonical_market(
            market_id=f"{market_id_a}ab",
            question="Will Candidate Alpha win Nomination X AND Party Beta win Seat Y?",
            description=desc_common,
            resolution_source="https://www.reuters.com",
            yes_token_id=f"yab_{market_id_a}",
            no_token_id=f"nab_{market_id_a}",
            end_ts=now_s + 86400.0,
            tags=("politics",),
        )
        books = {
            m_a.yes_token_id: _make_book(m_a.yes_token_id, market_id=m_a.market_id, asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            m_a.no_token_id: _make_book(m_a.no_token_id, market_id=m_a.market_id, asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            m_b.yes_token_id: _make_book(m_b.yes_token_id, market_id=m_b.market_id, asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            m_b.no_token_id: _make_book(m_b.no_token_id, market_id=m_b.market_id, asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            m_ab.yes_token_id: _make_book(m_ab.yes_token_id, market_id=m_ab.market_id, asks=[(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            m_ab.no_token_id: _make_book(m_ab.no_token_id, market_id=m_ab.market_id, asks=[(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        spec = v7m.FrechetTripleSpec(
            spec_id=f"conj_{market_id_a}",
            relation_kind="CONJUNCTION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            same_event_atomic_void=same_event_atomic_void,
        )
        return spec, books

    def test_t1_f8_01_frechet_conjunction_2leg_projection_pays_1_or_2(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        spec, books = self._make_frechet_conjunction_fixture(same_event_atomic_void=True, market_id_a="801")
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94))
        res = v7m.detect_frechet_hoeffding_polytopes([spec], books, verifier=ver)
        two_leg = [r for r in res if len(r.candidate.legs) <= 2 and r.proof.min_state_net_payoff_usd > 0]
        self.assertTrue(two_leg)
        self.assertFalse(two_leg[0].proof.d007_sub500_multileg_quarantine)

    def test_t1_f8_02_frechet_partial_void_still_safe_for_2leg_projection(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94))
        # Independent partial void (S_VOID_AB_ONLY_A0_B0 pays $0.50) traps 0.91 box when same_event_atomic_void=False
        spec_non_atomic, books = self._make_frechet_conjunction_fixture(same_event_atomic_void=False, market_id_a="802")
        res_non_atomic = v7m.detect_frechet_hoeffding_polytopes([spec_non_atomic], books, verifier=ver)
        self.assertEqual([r for r in res_non_atomic if r.proof.min_state_net_payoff_usd > 0], [])
        # Under same_event_atomic_void=True (S_VOID_ALL_50_50 = $1.00), 2-leg NO(A&B)+YES(A) is proven > $0 across all states
        spec_atomic, books_atomic = self._make_frechet_conjunction_fixture(same_event_atomic_void=True, market_id_a="802a")
        res_atomic = v7m.detect_frechet_hoeffding_polytopes([spec_atomic], books_atomic, verifier=ver)
        self.assertTrue([r for r in res_atomic if len(r.candidate.legs) <= 2 and r.proof.min_state_net_payoff_usd > 0])

    def test_t1_f8_03_frechet_disjunction_2leg_projection(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        m_a = _make_canonical_market(market_id="803a", question="Event A?", resolution_source="https://www.reuters.com", yes_token_id="ya_803", no_token_id="na_803", end_ts=now_s + 86400.0)
        m_b = _make_canonical_market(market_id="803b", question="Event B?", resolution_source="https://www.reuters.com", yes_token_id="yb_803", no_token_id="nb_803", end_ts=now_s + 86400.0)
        m_or = _make_canonical_market(market_id="803or", question="Event A OR Event B?", resolution_source="https://www.reuters.com", yes_token_id="yor_803", no_token_id="nor_803", end_ts=now_s + 86400.0)
        books = {
            "ya_803": _make_book("ya_803", market_id="803a", asks=[(0.55, 60.0)], now_ts=now_s),
            "na_803": _make_book("na_803", market_id="803a", asks=[(0.48, 60.0)], now_ts=now_s),
            "yb_803": _make_book("yb_803", market_id="803b", asks=[(0.55, 60.0)], now_ts=now_s),
            "nb_803": _make_book("nb_803", market_id="803b", asks=[(0.48, 60.0)], now_ts=now_s),
            "yor_803": _make_book("yor_803", market_id="803or", asks=[(0.44, 60.0)], now_ts=now_s),
            "nor_803": _make_book("nor_803", market_id="803or", asks=[(0.58, 60.0)], now_ts=now_s),
        }
        spec = v7m.FrechetTripleSpec(spec_id="disj_803", relation_kind="DISJUNCTION", market_a=m_a, market_b=m_b, market_joint=m_or, same_event_atomic_void=True)
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        res = v7m.detect_frechet_hoeffding_polytopes([spec], books, verifier=ver)
        two_leg = [r for r in res if len(r.candidate.legs) <= 2 and r.proof.min_state_net_payoff_usd > 0]
        self.assertTrue(two_leg)

    def test_t1_f8_04_frechet_rejects_d007_non_2leg_below_500_nav(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        books = {
            "ya": _make_book("ya", market_id="811", asks=[(0.25, 50.0)], now_ts=now_s),
            "yb": _make_book("yb", market_id="812", asks=[(0.25, 50.0)], now_ts=now_s),
            "nab": _make_book("nab", market_id="813", asks=[(0.40, 50.0)], now_ts=now_s),
        }
        states = (
            uav.StateSpec("00", {"ya": 0.0, "yb": 0.0, "nab": 1.0}, 0.25),
            uav.StateSpec("10", {"ya": 1.0, "yb": 0.0, "nab": 1.0}, 0.25),
            uav.StateSpec("01", {"ya": 0.0, "yb": 1.0, "nab": 1.0}, 0.25),
            uav.StateSpec("11", {"ya": 1.0, "yb": 1.0, "nab": 0.0}, 0.25),
        )
        cand = uav.CandidateStructure(
            candidate_id="frechet_3leg_sub500",
            family="F",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "ya", market_id="811"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "yb", market_id="812"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "nab", market_id="813"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertTrue(proof.d007_sub500_multileg_quarantine)

    def test_t1_f8_05_v7_frechet_registered_in_standing_and_certified_2leg(self) -> None:
        _assert_r0_sleeve_registered(self, "V7_FRECHET_POLYTOPE_ARB")

    # --- F9 (Gas): GAS_CROSS_HORIZON_AND_LADDER_R0 ---

    def test_t1_f9_gas_01_week_subset_month_implication_pays_at_least_1(self) -> None:
        proof = _make_two_market_implication_proof(
            relation="A_IMPLIES_B",
            ask_a_no=0.46,
            ask_b_yes=0.45,
            fee_bps=400.0,
            cancel_rule_a="50_50",
            cancel_rule_b="50_50",
            market_id_a="9201",
            market_id_b="9202",
        )
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f9_gas_02_daily_bracket_implies_week_threshold(self) -> None:
        proof = _make_two_market_implication_proof(
            relation="A_IMPLIES_B",
            ask_a_no=0.47,
            ask_b_yes=0.46,
            fee_bps=400.0,
            market_id_a="9211",
            market_id_b="9212",
        )
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f9_gas_03_gas_intra_ladder_monotonicity(self) -> None:
        proof = _make_two_market_implication_proof(
            relation="A_IMPLIES_B",
            ask_a_no=0.44,
            ask_b_yes=0.47,
            fee_bps=400.0,
            market_id_a="9221",
            market_id_b="9222",
        )
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f9_gas_04_gas_r0_distinct_from_blocked_r1_gas1(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        self.assertIn("GAS1_AAA_GASOLINE_LOCK", st_c.PURE_RISKLESS_BLOCKED_SLEEVES)
        self.assertNotIn("GAS_CROSS_HORIZON_AND_LADDER_R0", st_c.PURE_RISKLESS_BLOCKED_SLEEVES)

    def test_t1_f9_gas_05_gas_r0_registered_and_detector_active(self) -> None:
        now_s = time.time()
        d4 = _dyn_date_label(now_s, 4, with_year=True)
        d11 = _dyn_date_label(now_s, 11, with_year=True)
        mkts_wm, books_wm = _make_aaa_gas_markets(now_s, week_strike=3.75, month_strike=3.75, ask_week_no=0.45, ask_month_yes=0.46)
        admitted_wm, _ = _run_gas_r0_detector_probe(mkts_wm, books_wm, now_s)
        self.assertTrue(admitted_wm)
        mkts_cs, books_cs = _make_aaa_gas_markets(now_s, week_strike=3.80, month_strike=3.75, ask_week_no=0.45, ask_month_yes=0.46)
        admitted_cs, _ = _run_gas_r0_detector_probe(mkts_cs, books_cs, now_s)
        mkts_dw, books_dw = _make_aaa_gas_markets(
            now_s,
            week_question=f"Will US regular gas price be between $3.70 and $3.80 on {d4}?",
            month_question=f"Will US regular gas price reach $3.70 by {d11}?",
            ask_week_no=0.45,
            ask_month_yes=0.46,
        )
        admitted_dw, _ = _run_gas_r0_detector_probe(mkts_dw, books_dw, now_s)
        mkts_lad, books_lad = _make_aaa_gas_markets(
            now_s,
            week_question=f"Will US regular gas price reach $3.80 by {d11}?",
            month_question=f"Will US regular gas price reach $3.75 by {d11}?",
            ask_week_no=0.45,
            ask_month_yes=0.46,
        )
        admitted_lad, _ = _run_gas_r0_detector_probe(mkts_lad, books_lad, now_s)
        pending_m2: List[str] = []
        if not (admitted_cs or admitted_dw or admitted_lad):
            pending_m2.append(
                "no GAS_CROSS_HORIZON_AND_LADDER_R0 detector emitted a positive-payoff AAA cross-strike/Daily-vs-Week/intra-ladder R0 box"
            )
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("GAS_CROSS_HORIZON_AND_LADDER_R0"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    # --- F9 (Weather): WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 ---

    def test_t1_f9_wx_01_high_low_negrisk_corridor_mutual_exclusion_payoff(self) -> None:
        # Lowest B_L=[55,56] and Highest B_H=[52,53]: min(B_L)=55 > max(B_H)=53 => mutually exclusive under T_low <= T_high
        # Both neg_risk => NEGRISK_NO pays (0.0 YES, 1.0 NO) => NO(B_L)+NO(B_H) = $2.00 on void!
        proof = _make_two_market_implication_proof(
            relation="MUTUAL_EXCLUSION",
            ask_a_no=0.45,
            ask_b_no=0.46,
            fee_bps=500.0,
            cancel_rule_a="NEGRISK_NO",
            cancel_rule_b="NEGRISK_NO",
            market_id_a="9301",
            market_id_b="9302",
        )
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)

    def test_t1_f9_wx_02_family_h_high_gte_low_lte_cover_box(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        m_high = _make_canonical_market(
            market_id="9311",
            question=f"Will the highest temperature at KLGA on {d5} be 50°F or higher?",
            description="Official NOAA / Wunderground KLGA daily summary.",
            resolution_source="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
            yes_token_id="y9311",
            no_token_id="n9311",
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        m_low = _make_canonical_market(
            market_id="9312",
            question=f"Will the lowest temperature at KLGA on {d5} be 52°F or lower?",
            description="Official NOAA / Wunderground KLGA daily summary.",
            resolution_source="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
            yes_token_id="y9312",
            no_token_id="n9312",
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        books = {
            "y9311": _make_book("y9311", market_id="9311", asks=[(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n9311": _make_book("n9311", market_id="9311", asks=[(0.60, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "y9312": _make_book("y9312", market_id="9312", asks=[(0.46, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n9312": _make_book("n9312", market_id="9312", asks=[(0.60, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps, _ = dls.detect_family_h_weather_measurable([m_high, m_low], books)
        hl_opps = [o for o in opps if o.sub_type == "DAILY_HIGH_GTE_DAILY_LOW_PHYSICAL_COVER" and o.proof.min_state_net_payoff_usd > 0]
        self.assertTrue(hl_opps)

    def test_t1_f9_wx_03_metar_authority_signature_awc_metar(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        d5 = _dyn_date_label(time.time(), 5)
        m = _make_canonical_market(
            market_id="9321",
            question=f"Highest temperature at KLGA on {d5}?",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            yes_token_id="y9321",
            no_token_id="n9321",
        )
        self.assertIn("AWC_METAR", dls.extract_resolution_authority_signature(m))

    def test_t1_f9_wx_04_wx_high_low_negrisk_registered_and_h3_upgraded(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        m_high = _make_canonical_market(
            market_id="9331",
            question=f"Highest temperature in NYC on {d5}: 52-53°F?",
            group_item_title="52-53°F",
            description="KLGA official temperature.",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True,
            neg_risk_market_id="nr_high_1",
            yes_token_id="y9331",
            no_token_id="n9331",
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        m_low = _make_canonical_market(
            market_id="9332",
            question=f"Lowest temperature in NYC on {d5}: 55-56°F?",
            group_item_title="55-56°F",
            description="KLGA official temperature.",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True,
            neg_risk_market_id="nr_low_1",
            yes_token_id="y9332",
            no_token_id="n9332",
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        books = {
            "y9331": _make_book("y9331", market_id="9331", asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n9331": _make_book("n9331", market_id="9331", asks=[(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "y9332": _make_book("y9332", market_id="9332", asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n9332": _make_book("n9332", market_id="9332", asks=[(0.46, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps, _ = dls.detect_family_h_weather_measurable([m_high, m_low], books)
        nr_hl = [
            o for o in opps
            if len(o.structure.legs) == 2
            and o.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and o.proof.min_state_net_payoff_usd > 0
        ]
        pending_m2: List[str] = []
        if not nr_hl:
            pending_m2.append(
                "Family H.3 in detect_family_h_weather_measurable does not yet emit 2-leg NegRisk Highest-vs-Lowest NO(B_L)+NO(B_H) corridor opportunities"
            )
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t1_f9_wx_05_weather_fee_schedule_5pct_applied(self) -> None:
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        spec = dmp.FeeScheduleSpec.from_market({"feeType": "weather_fees", "feesEnabled": True})
        self.assertTrue(spec.fees_enabled)
        self.assertAlmostEqual(spec.rate, 0.01, places=6)
        self.assertAlmostEqual(spec.exponent, 1.0, places=6)

    # --- F10: PermissionGate & Deploy Manifest ---

    def test_t1_f10_01_permission_gate_allows_this_e2e_test_file_diff(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        rel = "tests/test_e2e_dominus_r0_acceptance.py"
        plus_lines = "\n".join(f"+{ln}" for ln in Path(__file__).read_text(encoding="utf-8").splitlines())
        diff_txt = f"diff --git a/{rel} b/{rel}\n--- /dev/null\n+++ b/{rel}\n{plus_lines}\n"
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            ok, violations = gate.inspect_candidate_diff([rel], diff_txt)
            self.assertTrue(ok, violations)
            self.assertEqual(violations, [])

    def test_t1_f10_02_permission_gate_allows_r0_risk_tightening_config_diff(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        base_cfg = _load_risk_cfg()
        cand_cfg = copy.deepcopy(base_cfg)
        cand_cfg["riskless_boxes"]["enable_s2_twap_lock_live"] = False
        paused = list(cand_cfg["riskless_boxes"].get("paused_riskless_sleeves") or [])
        for s in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
            if s not in paused:
                paused.append(s)
        cand_cfg["riskless_boxes"]["paused_riskless_sleeves"] = paused
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            ok, violations = gate.inspect_candidate_diff(
                ["config/polymarket_strategy_and_risk.json"],
                "+++ b/config/polymarket_strategy_and_risk.json\n+  \"enable_s2_twap_lock_live\": false\n",
                baseline_cfg=base_cfg,
                candidate_cfg=cand_cfg,
            )
            self.assertTrue(ok, violations)

    def test_t1_f10_03_protected_files_count_and_no_forbidden_literals_in_self(self) -> None:
        auto_cfg = _load_autonomy_cfg()
        perms = auto_cfg["permissions"]
        self.assertEqual(len(perms["protected_files"]), 16)
        raw_bytes = Path(__file__).read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes, "CRLF detected in test_e2e_dominus_r0_acceptance.py")
        txt = raw_bytes.decode("utf-8")
        for pat in perms["forbidden_diff_patterns"]:
            self.assertNotIn(pat, txt)

    def test_t1_f10_04_deploy_verify_local_manifest_passes(self) -> None:
        digests = _get_cached_manifest_digests()
        self.assertIsInstance(digests, dict)
        self.assertGreaterEqual(len(digests), 350)

    def test_t1_f10_05_permission_gate_allows_pure_r0_detector_code_diff(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        rel = "src/polymarket_research/barrier_onetouch_svi_engine.py"
        diff_txt = f"diff --git a/{rel} b/{rel}\n+++ b/{rel}\n+    return arbs\n"
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            ok, violations = gate.inspect_candidate_diff([rel], diff_txt)
            self.assertTrue(ok, violations)


# ===========================================================================
# TIER 2: BOUNDARY & CORNER CASE TESTS (F1-F10, >=5 per feature, 55 tests total)
# ===========================================================================

class Tier2BoundaryCornerTests(unittest.IsolatedAsyncioTestCase):
    """Tier 2 boundary values, asymmetries, fee traps, and fail-closed guards across F1-F10."""

    # --- F1 Boundaries ---

    async def test_t2_f1_01_empty_positions_with_empty_orders_still_refreshes_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with _isolated_harvester_env(tmp):
                h = _make_live_shape_harvester(
                    tmp,
                    open_orders=[],
                    active_positions={},
                    pending_entry_intents={"i_empty": {"entry_order_id": "oid_none", "token_id": "tok_e", "ts": time.time()}},
                )
                await h.check_resolutions_and_manage_positions()
                if not h._clob_open_orders_cache_path.exists():
                    self.fail("Awaiting M1 implementation: empty open_orders [] did not refresh CLOB cache when active_positions == {}")
                self.assertEqual(json.loads(h._clob_open_orders_cache_path.read_text(encoding="utf-8")), [])

    def test_t2_f1_02_command_center_stale_boundary_14_9_vs_15_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orders = [{"id": "b1", "status": "LIVE", "side": "BUY", "price": 0.97, "original_size": 10.0, "size_matched": 0.0, "asset_id": "t1"}]
            fresh = _run_offline_cc_probe(root, {"_mock_clob_cache_age_sec": 14.9, "_mock_open_orders": orders})
            self.assertFalse(fresh["clob_cache_stale"])
            self.assertTrue(fresh["clob_orders_verified"])
            stale = _run_offline_cc_probe(root, {"_mock_clob_cache_age_sec": 15.1, "_mock_open_orders": orders})
            self.assertTrue(stale["clob_cache_stale"])
            self.assertFalse(stale["clob_orders_verified"])
            self.assertEqual(stale["clob_cache_source"], "mock_open_orders_stale")

    def test_t2_f1_03_command_center_missing_cache_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            snap = _run_offline_cc_probe(
                Path(td),
                {
                    "pending_entry_intents": {
                        "p1": {"entry_order_id": "op1", "token_id": "tp1", "anchor_bid_px": 0.97, "posted_shares": 10.0, "ts": time.time()}
                    }
                },
            )
            self.assertTrue(snap["clob_cache_stale"])
            self.assertFalse(snap["clob_orders_verified"])
            self.assertEqual(snap["clob_cache_source"], "state_pending_intents_fallback")

    def test_t2_f1_04_accountant_cache_stale_boundary_59_vs_61(self) -> None:
        acc_mod = _import_mod("src.paa_os.accountant")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            fake_cache = tmp / "dominus_clob_open_orders_cache.json"
            orders = [{"id": "o_59", "status": "LIVE", "side": "BUY", "price": "0.97", "original_size": "10", "size_matched": "0", "created_at": time.time()}]
            fake_cache.write_text(json.dumps(orders), encoding="utf-8")
            (tmp / "live_harvester_state.json").write_text(json.dumps({"pending_entry_intents": {}, "active_positions": {}, "closed_positions": []}), encoding="utf-8")
            orig_path_cls = acc_mod.Path

            def _patched_path(*parts):
                p = orig_path_cls(*parts)
                return fake_cache if str(p).replace("\\", "/").endswith("/tmp/dominus_clob_open_orders_cache.json") else p

            acct = acc_mod.PAAAccountant(db=SimpleNamespace(), budget=SimpleNamespace(), data_dir=tmp, autonomy_cfg=_load_autonomy_cfg())
            now_s = time.time()
            os.utime(fake_cache, (now_s - 59.0, now_s - 59.0))
            with patch.object(acc_mod, "Path", side_effect=_patched_path):
                m_fresh = acct._compute_riskless_live_and_quoting_metrics({"portfolio_nav_book_usd": 263.94, "live_by_sleeve": {}})
            os.utime(fake_cache, (now_s - 61.0, now_s - 61.0))
            with patch.object(acc_mod, "Path", side_effect=_patched_path):
                m_stale = acct._compute_riskless_live_and_quoting_metrics({"portfolio_nav_book_usd": 263.94, "live_by_sleeve": {}})
            self.assertEqual(m_fresh["working_maker_buy_orders_count"], 1)
            self.assertEqual(m_stale["working_maker_buy_orders_count"], 0)

    def test_t2_f1_05_refresh_cache_throttle_and_non_list_guard(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            cache_p = Path(td) / "clob_cache.json"
            h = SimpleNamespace(_clob_open_orders_cache_path=cache_p, _last_clob_open_orders_cache_write_ts=1000.0, dry_run=True)
            self.assertFalse(rp.refresh_clob_open_orders_cache_impl(h, None, now_ts=1020.0, min_interval_sec=0.0))
            self.assertFalse(rp.refresh_clob_open_orders_cache_impl(h, {"bad": 1}, now_ts=1020.0, min_interval_sec=0.0))
            self.assertFalse(rp.refresh_clob_open_orders_cache_impl(h, [], now_ts=1005.0, min_interval_sec=10.0))
            self.assertTrue(rp.refresh_clob_open_orders_cache_impl(h, [], now_ts=1011.0, min_interval_sec=10.0))

    # --- F2 Boundaries ---

    def test_t2_f2_01_emit_sll_boundary_0960_with_001_tick(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tok = "tok_0960"
            daemon = _make_sll_daemon_stub(tmp, tok, tick=0.01)
            bk_win = {"minimum_tick_size": "0.01", "bids": [{"price": 0.96, "size": 50.0}], "asks": [{"price": 0.98, "size": 50.0}], "_s2_meta": {"volume24hr": 2000.0}}
            bk_opp = {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.04, "size": 50.0}]}
            now_ts = time.time()
            with patch.object(rp, "_write_and_notify_live_cand", return_value=True) as mock_write:
                emitted = rp.emit_single_leg_maker_lock_cand_impl(
                    daemon, sleeve_source="BOND1_UMA_RESOLUTION_CARRY", asset="BTC", dedupe_key="k96", pair_dedupe_key="pk96",
                    token_id=tok, opp_token_id="tok_opp_96", market_id="902001", condition_id="0xc96", side_label="YES", display_label="B096",
                    bk_win=bk_win, bk_opp=bk_opp, neg_risk=False, close_ts=now_ts + 900.0, now_ts=now_ts,
                    min_resting_bid=0.95, max_resting_bid=0.995, min_maker_edge=0.004, max_opp_bid=0.05, hold_to_maturity=True, p_model=1.0,
                    target_bid_px=None, maker_rebate_ps=0.0, extract_best_bid_fn=_extract_best_bid_stub,
                    cand_file=tmp / "c.jsonl", default_cand_path=tmp / "dc.jsonl", state_file=tmp / "s.json", default_state_path=tmp / "ds.json",
                )
            self.assertTrue(emitted)
            cand = mock_write.call_args[0][1]
            if abs(float(cand.get("leg_a_tick_size") or 0.0) - 0.01) > 1e-6:
                self.fail(f"Awaiting M1 implementation: 0.960 boundary forced tick {cand.get('leg_a_tick_size')} instead of 0.01")

    def test_t2_f2_02_emit_sll_boundary_0990_with_001_tick_never_0991(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tok = "tok_0990"
            daemon = _make_sll_daemon_stub(tmp, tok, tick=0.01)
            bk_win = {"minimum_tick_size": "0.01", "bids": [{"price": 0.98, "size": 50.0}], "asks": [{"price": 1.00, "size": 50.0}], "_s2_meta": {"volume24hr": 2000.0}}
            bk_opp = {"bids": [{"price": 0.01, "size": 50.0}], "asks": [{"price": 0.02, "size": 50.0}]}
            now_ts = time.time()
            with patch.object(rp, "_write_and_notify_live_cand", return_value=True) as mock_write:
                emitted = rp.emit_single_leg_maker_lock_cand_impl(
                    daemon, sleeve_source="BOND1_UMA_RESOLUTION_CARRY", asset="BTC", dedupe_key="k99", pair_dedupe_key="pk99",
                    token_id=tok, opp_token_id="tok_opp_99", market_id="902002", condition_id="0xc99", side_label="YES", display_label="B099",
                    bk_win=bk_win, bk_opp=bk_opp, neg_risk=False, close_ts=now_ts + 900.0, now_ts=now_ts,
                    min_resting_bid=0.95, max_resting_bid=0.995, min_maker_edge=0.004, max_opp_bid=0.05, hold_to_maturity=True, p_model=1.0,
                    target_bid_px=0.99, maker_rebate_ps=0.0, extract_best_bid_fn=_extract_best_bid_stub,
                    cand_file=tmp / "c.jsonl", default_cand_path=tmp / "dc.jsonl", state_file=tmp / "s.json", default_state_path=tmp / "ds.json",
                )
            self.assertTrue(emitted)
            cand = mock_write.call_args[0][1]
            if abs(float(cand.get("leg_a_tick_size") or 0.0) - 0.01) > 1e-6:
                self.fail(f"Awaiting M1 implementation: 0.990 target_bid_px forced tick {cand.get('leg_a_tick_size')} instead of 0.01")
            self.assertAlmostEqual(float(cand["anchor_bid_px"]), 0.99, places=4)

    def test_t2_f2_03_emit_sll_respects_explicit_0001_tick_when_authoritative(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            tok = "tok_0001"
            daemon = _make_sll_daemon_stub(tmp, tok, tick=0.001)
            bk_win = {"minimum_tick_size": "0.001", "bids": [{"price": 0.990, "size": 50.0}], "asks": [{"price": 0.994, "size": 50.0}], "_s2_meta": {"volume24hr": 2000.0}}
            bk_opp = {"bids": [{"price": 0.005, "size": 50.0}], "asks": [{"price": 0.010, "size": 50.0}]}
            now_ts = time.time()
            with patch.object(rp, "_write_and_notify_live_cand", return_value=True) as mock_write:
                emitted = rp.emit_single_leg_maker_lock_cand_impl(
                    daemon, sleeve_source="BOND1_UMA_RESOLUTION_CARRY", asset="BTC", dedupe_key="k001", pair_dedupe_key="pk001",
                    token_id=tok, opp_token_id="tok_opp_001", market_id="902003", condition_id="0xc001", side_label="YES", display_label="B0001",
                    bk_win=bk_win, bk_opp=bk_opp, neg_risk=False, close_ts=now_ts + 900.0, now_ts=now_ts,
                    min_resting_bid=0.95, max_resting_bid=0.995, min_maker_edge=0.004, max_opp_bid=0.05, hold_to_maturity=True, p_model=1.0,
                    target_bid_px=0.991, maker_rebate_ps=0.0, extract_best_bid_fn=_extract_best_bid_stub,
                    cand_file=tmp / "c.jsonl", default_cand_path=tmp / "dc.jsonl", state_file=tmp / "s.json", default_state_path=tmp / "ds.json",
                )
            self.assertTrue(emitted)
            cand = mock_write.call_args[0][1]
            self.assertAlmostEqual(float(cand["leg_a_tick_size"]), 0.001, places=4)
            self.assertAlmostEqual(float(cand["anchor_bid_px"]), 0.991, places=4)

    def test_t2_f2_04_quantize_clob_fok_order_subcent_0999_vs_0990(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        q_sub = uav.quantize_clob_fok_order(5.0, 0.999, side="BUY", explicit_tick_size=0.001)
        q_std = uav.quantize_clob_fok_order(5.0, 0.99, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_sub["valid"])
        self.assertEqual(q_sub["gross_shares"], 10.0)
        self.assertTrue(q_std["valid"])
        self.assertEqual(q_std["gross_shares"], 5.0)

    def test_t2_f2_05_resolve_sll_tick_size_rejects_invalid_strings(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        ex = SimpleNamespace(_clob_400_tick_until={}, _enforced_tick_override_until={})
        tk = rp.resolve_harvester_sll_tick_size(ex, "bad_tk", {}, bk_win={"minimum_tick_size": "not_a_float"}, mkt_ws=None)
        self.assertEqual(tk, 0.0)

    # --- F3 Boundaries ---

    def test_t2_f3_01_should_restart_cross_venue_boundary_flags(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        self.assertFalse(dep.should_restart_cross_venue_shadow(cv_changed=False, cv_is_active=True, unit_exists=True))
        self.assertFalse(dep.should_restart_cross_venue_shadow(cv_changed=True, cv_is_active=False, unit_exists=True))
        self.assertFalse(dep.should_restart_cross_venue_shadow(cv_changed=True, cv_is_active=True, unit_exists=False))
        self.assertTrue(dep.should_restart_cross_venue_shadow(cv_changed=True, cv_is_active=True, unit_exists=True))

    def test_t2_f3_02_compute_cross_venue_code_changed_ignores_tests_and_docs(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        manifest = ("tests/test_e2e_dominus_r0_acceptance.py", "FULL_THROTTLE_DASHBOARD.md", *dep.CROSS_VENUE_RUNTIME_PATHS)
        pre = {p: "same_hash" for p in manifest}
        loc = dict(pre)
        loc["tests/test_e2e_dominus_r0_acceptance.py"] = "new_hash_test"
        loc["FULL_THROTTLE_DASHBOARD.md"] = "new_hash_doc"
        self.assertFalse(dep.compute_cross_venue_code_changed(manifest, pre, loc))

    def test_t2_f3_03_reconcile_user_systemd_dropins_skips_protected_unit(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        with tempfile.TemporaryDirectory() as td:
            user_sysd = Path(td)
            (user_sysd / "polymarket-live-harvester.service").write_text("[Service]\n", encoding="utf-8")
            (user_sysd / "polymarket-cross-venue-shadow.service").write_text("[Service]\n", encoding="utf-8")
            dep.reconcile_user_systemd_dropins(user_sysd)
            self.assertTrue((user_sysd / "polymarket-live-harvester.service.d" / "90-v50-tuning.conf").exists())
            self.assertFalse((user_sysd / "polymarket-cross-venue-shadow.service.d").exists())

    def test_t2_f3_04_directional_shadow_and_sweep_memory_caps_bounded(self) -> None:
        for fname, max_mb in (
            ("polymarket-directional-alpha-shadow.service", 256),
            ("polymarket-full-throttle-sweep.service", 512),
        ):
            txt = (REPO_ROOT / "systemd" / fname).read_text(encoding="utf-8")
            self.assertIn("MemorySwapMax=0", txt)
            for line in txt.splitlines():
                if line.startswith("MemoryMax="):
                    val = line.split("=", 1)[1].strip()
                    self.assertTrue(val.endswith("M"), f"Expected M suffix in {fname}: {val}")
                    self.assertLessEqual(int(val[:-1]), max_mb)

    def test_t2_f3_05_zero_dropin_cpu_pinning(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        for unit, body in dep.USER_SYSTEMD_TUNING_DROPINS.items():
            self.assertIn("CPUAffinity=\n", body, f"{unit} must explicitly clear CPUAffinity")

    # --- F4 Boundaries ---

    def test_t2_f4_01_walk_2l_fails_below_1usd_leg_floor(self) -> None:
        sod = _import_mod("src.polymarket_research.same_oracle_dominance_box")
        res = sod.walk_equal_shares_dominance_box(
            [{"price": 0.012, "size": 500.0}],
            [{"price": 0.950, "size": 500.0}],
            target_budget_usd=7.25,
            fee_rate_a=0.04,
            fee_rate_b=0.04,
            max_box_cost_net=0.990,
            min_shares=5,
            min_box_notional_usd=4.85,
        )
        self.assertFalse(res["filled"])
        self.assertEqual(res.get("reason"), "LEG_BELOW_1USD_MIN")

    def test_t2_f4_02_synth_split_router_rescues_sub_005_otm_leg(self) -> None:
        v8 = _import_mod("src.polymarket_research.v8_profit_maximization_engines")
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        tgt_bk = _make_v8_book("y_otm", asks=[(0.012, 500.0)], bids=[(0.010, 500.0)], tick_size=0.01)
        opp_bk = _make_v8_book("n_otm", asks=[(0.990, 500.0)], bids=[(0.988, 500.0)], tick_size=0.01)
        fee_spec = dmp.FeeScheduleSpec.from_market({"feeType": "finance_prices_fees", "feesEnabled": True})
        rt = v8.evaluate_binary_synth_acquisition_route(
            market_id="9401",
            target_side="YES",
            target_book=tgt_bk,
            opp_book=opp_bk,
            fee_spec=fee_spec,
            shares=10.0,
        )
        self.assertIsNone(rt.direct_unit_cost)
        self.assertEqual(rt.recommended_route, "SYNTH_SPLIT_SELL")
        self.assertTrue(rt.integer_shares_preserved)
        self.assertIsNotNone(rt.synth_split_unit_cost)
        self.assertLess(rt.synth_split_unit_cost, 0.020)

    def test_t2_f4_03_v2_share_haircut_strictly_exceeds_usdc_additive(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        c_hc, _, _ = uav.compute_net_buy_cost_per_delivered_share(0.50, fee_rate=0.07, fee_exponent=1.0, fee_deduction_mode="V2_SHARE_HAIRCUT")
        c_add, _, _ = uav.compute_net_buy_cost_per_delivered_share(0.50, fee_rate=0.07, fee_exponent=1.0, fee_deduction_mode="USDC_ADDITIVE")
        self.assertGreater(c_hc, c_add)
        self.assertAlmostEqual(c_hc, 0.50 / (1.0 - 0.035), places=6)
        self.assertGreater(c_hc * 2.0, 1.00)

    def test_t2_f4_04_fee_schedule_ignores_taker_base_fee_1000_ceiling(self) -> None:
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        spec = dmp.FeeScheduleSpec.from_market({"feesEnabled": True, "takerBaseFee": 1000, "feeType": "finance_prices_fees"})
        self.assertAlmostEqual(spec.rate, 0.05, places=6)

    def test_t2_f4_05_uma_ready1_window_boundaries_and_disputed_rejection(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        self.assertIsNotNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=180.0))
        self.assertIsNotNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=1500.0))
        self.assertIsNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=179.9))
        self.assertIsNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=1500.1))
        self.assertIsNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=600.0, disputed=True))
        self.assertIsNone(rp.score_uma_ready1_liveness_priority(ask_price=0.985, remaining_liveness_sec=600.0, proposal_bond_posted=False))

    # --- F5 Boundaries ---

    def test_t2_f5_01_d001_rejects_kmia_6707502_6707503_and_disputed_status(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = _load_risk_cfg()["riskless_boxes"]
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            for bad in (
                _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", market_id_a="6707502"),
                _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", market_id_b="6707503"),
                _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", extra={"umaResolutionStatus": "disputed"}),
            ):
                self.assertIsNotNone(st_c.check_d001_disputed_kmia_guard(bad))
                self.assertIsNotNone(st_c.check_strict_pure_riskless_candidate_gate(h, bad, rb_cfg))

    def test_t2_f5_02_d007_rejects_3plus_sequential_legs_below_500_nav(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = _load_risk_cfg()["riskless_boxes"]
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), nav_usd=263.94)
            cand_3l = _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="MULTI_LEG_BUNDLE", leg_count=3)
            veto = st_c.check_multileg_3plus_nav_and_certification_gate(h, cand_3l, rb_cfg)
            self.assertIsNotNone(veto)
            self.assertIn("BLOCKED_BELOW_500_NAV", veto)
            self.assertFalse(st_c.is_verified_full_throttle_2leg_box(cand_3l))

    def test_t2_f5_03_executor_rejects_box_cost_above_cap_and_below_floor_and_min_shares(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ex = _make_bare_dry_executor(Path(td))
            r_sh = ex.execute_atomic_dominance_box("b1", "ta", "YA", 0.45, "tb", "NB", 0.50, shares=4, max_box_cost_net=0.99)
            self.assertFalse(r_sh["success"])
            self.assertIn("BOX_MIN_SHARES_REJECTED", r_sh["error"])
            r_cap = ex.execute_atomic_dominance_box("b2", "ta", "YA", 0.50, "tb", "NB", 0.50, shares=10, max_box_cost_net=0.99, fee_rate=0.0)
            self.assertFalse(r_cap["success"])
            self.assertIn("WORST_LIMIT_BOX_COST_EXCEEDS_CAP", r_cap["error"])
            r_flr = ex.execute_atomic_dominance_box("b3", "ta", "YA", 0.30, "tb", "NB", 0.30, shares=10, max_box_cost_net=0.99, fee_rate=0.0, min_box_cost_floor=0.90)
            self.assertFalse(r_flr["success"])
            self.assertIn("ANTI_BOX_COST_FLOOR_VETO", r_flr["error"])

    def test_t2_f5_04_stage_c_rejects_box_cost_net_exceeding_1_00_or_unverified_rule(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        self.assertFalse(st_c.is_verified_full_throttle_2leg_box(_make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_cost_net=1.001)))
        self.assertFalse(st_c.is_verified_full_throttle_2leg_box(_make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", rule_verified=False)))
        self.assertFalse(st_c.is_verified_full_throttle_2leg_box(_make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", min_state_net_payoff_usd=0.0)))

    def test_t2_f5_05_stage_c_rejects_r1_even_with_high_p_model_09999(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = copy.deepcopy(_load_risk_cfg()["riskless_boxes"])
        rb_cfg["enable_guarded_r1_canaries_live"] = False
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), dry_run=False)
            for slv in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
                cand = _make_2leg_cand_dict(sleeve_source=slv, box_type="SINGLE_LEG_MAKER_LOCK", leg_count=1, p_model=0.9999, extra={"rem_sec": 300.0})
                allowed, _, _ = st_c.evaluate_sll_maker_r0_graduation_gate(
                    h, cand, slv, {}, rb_cfg, {}, enforce_paused_mkr=True, riskless_only_mode=True
                )
                if allowed:
                    self.fail(f"Awaiting M1 implementation: evaluate_sll_maker_r0_graduation_gate allowed R1 sleeve {slv} at p_model=0.9999")

    # --- F6 Boundaries ---

    def test_t2_f6_01_b3_rejects_staggered_start_date_yes_after_no(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        # 61s and 59s late YES startDate relative to NO MUST be rejected
        for lag_s in (61.0, 59.0):
            rows_late = [
                {"direction": "UP", "strike": 350.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0 + lag_s, "fee_rate": 0.04},
                {"direction": "UP", "strike": 360.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "fee_rate": 0.04},
            ]
            self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_late, fee_rate=0.04, max_box_cost_net=0.995), [])

        # Valid ordering: YES starts before NO (`start_ts_yes <= start_ts_no`)
        rows_ok = [
            {"direction": "UP", "strike": 350.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "fee_rate": 0.04},
            {"direction": "UP", "strike": 360.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1059.0, "fee_rate": 0.04},
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_ok, fee_rate=0.04, max_box_cost_net=0.995)), 1)

        # Mid-period dynamically minted YES rung via parse_hit_event gets +60s creation-minute buffer -> rejected vs event start
        ev = {
            "id": "ev_lag",
            "title": "What price will GOOGL hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "m_mid", "conditionId": "0x1", "question": "Will GOOGL reach $350?", "groupItemTitle": "↑ $350", "clobTokenIds": ["y1", "n1"], "startDate": "2026-11-02T00:00:00Z", "description": "Resolves from the creation of this market."},
                {"id": "m_orig", "conditionId": "0x2", "question": "Will GOOGL reach $360?", "groupItemTitle": "↑ $360", "clobTokenIds": ["y2", "n2"], "startDate": "2026-11-01T00:00:00Z"},
            ],
        }
        rungs = bo.parse_hit_event(ev, "GOOGL", "MONTHLY", "googl-hit-price-monthly")
        self.assertEqual(len(rungs), 2)
        self.assertGreater(rungs[0].start_ts, rungs[1].start_ts)
        rows_parsed = [
            {"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.45 if i == 0 else 0.30, "ask_no": 0.60 if i == 0 else 0.45, "start_ts": r.start_ts, "end_ts": r.end_ts, "fee_rate": 0.04}
            for i, r in enumerate(rungs)
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_parsed, fee_rate=0.04, max_box_cost_net=0.995), [])

        # Missing start_ts on either leg MUST fail closed (never silently assumed equal!)
        rows_missing_start = [
            {"direction": "UP", "strike": 350.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "fee_rate": 0.04},
            {"direction": "UP", "strike": 360.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "fee_rate": 0.04},
        ]
        if bo.detect_barrier_monotonicity_boxes(rows_missing_start, fee_rate=0.04, max_box_cost_net=0.995):
            self.fail("Awaiting M2 implementation: detect_barrier_monotonicity_boxes admitted box with missing start_ts")

    def test_t2_f6_02_b3_rejects_end_ts_window_subset_violation(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        # If YES(up 350) ends BEFORE NO(up 360), price can hit 360 after YES expires -> $0.00!
        # Verify M2 end_ts subset guard [s_hi, e_hi] <= [s_lo, e_lo] rejects e_yes < e_no
        rows = [
            {"direction": "UP", "strike": 350.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 5000.0, "fee_rate": 0.04},
            {"direction": "UP", "strike": 360.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "fee_rate": 0.04},
        ]
        arbs = bo.detect_barrier_monotonicity_boxes(rows, fee_rate=0.04, max_box_cost_net=0.995)
        if arbs:
            self.fail("Awaiting M2 implementation: detect_barrier_monotonicity_boxes did not reject end_ts(yes) < end_ts(no) window violation")

    def test_t2_f6_03_b3_rejects_fee_pushed_box_over_cap(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        # Raw 0.48 + 0.50 = 0.98, but with 7% crypto V2 haircut net cost > 0.995
        rows = [
            {"direction": "UP", "strike": 80000.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.48, "ask_no": 0.55, "start_ts": 1000.0, "fee_rate": 0.07},
            {"direction": "UP", "strike": 85000.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.45, "ask_no": 0.50, "start_ts": 1000.0, "fee_rate": 0.07},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows, fee_rate=0.07, max_box_cost_net=0.995), [])

    def test_t2_f6_04_b3_rejects_near_identical_strikes(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        rows = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.55, "start_ts": 1000.0, "fee_rate": 0.0},
            {"direction": "UP", "strike": 100.04, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.45, "ask_no": 0.45, "start_ts": 1000.0, "fee_rate": 0.0},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows, fee_rate=0.0, max_box_cost_net=0.995), [])

    def test_t2_f6_05_b3_rejects_asymmetric_void_5050_vs_negrisk_no(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        # 1) Verifier proof: on A_IMPLIES_B (NO_A + YES_B), 50_50 vs NEGRISK_NO pays $0.50 < $1.00
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.45, ask_b_yes=0.45, cancel_rule_a="50_50", cancel_rule_b="NEGRISK_NO")
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)

        # 2) Detector level: D-001 KMIA (6707502/6707503) and asymmetric neg_risk=True vs False MUST be rejected
        pending_m2: List[str] = []
        rows_kmia = [
            {"direction": "UP", "strike": 350.0, "market_id": "6707502", "yes_token": "yk1", "no_token": "nk1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "fee_rate": 0.04},
            {"direction": "UP", "strike": 360.0, "market_id": "6707503", "yes_token": "yk2", "no_token": "nk2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "fee_rate": 0.04},
        ]
        if bo.detect_barrier_monotonicity_boxes(rows_kmia, fee_rate=0.04, max_box_cost_net=0.995):
            pending_m2.append("detect_barrier_monotonicity_boxes admitted D-001 disputed KMIA markets 6707502/6707503")

        rows_asym = [
            {"direction": "UP", "strike": 350.0, "market_id": "m_nr", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "fee_rate": 0.04, "neg_risk": True, "cancel_rule_tag": "NEGRISK_NO"},
            {"direction": "UP", "strike": 360.0, "market_id": "m_50", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "fee_rate": 0.04, "neg_risk": False, "cancel_rule_tag": "50_50"},
        ]
        if bo.detect_barrier_monotonicity_boxes(rows_asym, fee_rate=0.04, max_box_cost_net=0.995):
            pending_m2.append("detect_barrier_monotonicity_boxes admitted asymmetric neg_risk=True (NEGRISK_NO) vs neg_risk=False (50_50) void")
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    # --- F7 Boundaries ---

    def test_t2_f7_01_non_strict_k0_eq_k1_fails_at_exact_boundary_k1(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        # K0 == K1 == 84k: NO([84k, 86k)) + YES(>84k) fails ($0.00) when P == 84k!
        desc_rng = "Resolves based on Binance BTCUSDT 1m candle close closing price; strictly less than $86,000 [L, U)."
        desc_gt = "Resolves based on Binance BTCUSDT 1m candle close closing price."
        m_rng = _make_canonical_market(
            market_id="751", question=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_item_title="$84,000-$86,000",
            description=desc_rng, yes_token_id="no_84_86_eq_y", no_token_id="no_84_86_eq", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        m_gt = _make_canonical_market(
            market_id="752", question=f"Will BTC be above $84,000 on {d5}?", group_item_title=">$84,000",
            description=desc_gt, yes_token_id="yes_gt_84_eq", no_token_id="no_gt_84_eq", fee_rate_bps=700.0, end_ts=now_s + 86400.0,
        )
        c_rng = dls.parse_strike_contract(m_rng)
        c_gt = dls.parse_strike_contract(m_gt)
        self.assertIsNotNone(c_rng)
        self.assertIsNotNone(c_gt)
        ok_cov, _, cov_states = v7m.verify_contiguous_interval_cover([c_rng, c_gt], is_integer_domain=False)
        self.assertTrue(ok_cov)
        books = {
            "no_84_86_eq_y": _make_book("no_84_86_eq_y", market_id="751", asks=[(0.55, 50.0)], now_ts=now_s),
            "no_84_86_eq": _make_book("no_84_86_eq", market_id="751", asks=[(0.45, 50.0)], now_ts=now_s),
            "yes_gt_84_eq": _make_book("yes_gt_84_eq", market_id="752", asks=[(0.45, 50.0)], now_ts=now_s),
            "no_gt_84_eq": _make_book("no_gt_84_eq", market_id="752", asks=[(0.55, 50.0)], now_ts=now_s),
        }
        cand = uav.CandidateStructure(
            candidate_id="mbkt_non_strict_k0_eq_k1",
            family="E",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_84_86_eq", market_id="751"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "yes_gt_84_eq", market_id="752"),
            ),
            states=cov_states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        det = v7m.detect_m_bucket_interval_partition_arbs([m_rng, m_gt], books, verifier=ver, now_ts=now_s)
        admitted = [r for r in det if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B) or r.proof.min_state_net_payoff_usd > 0.0]
        self.assertEqual(admitted, [])

    def test_t2_f7_02_uncovered_interval_gap_99k_100k_rejected(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        now_s = time.time()
        m1 = _make_canonical_market(market_id="761", question="BTC $90k-$99k?", yes_token_id="y761", no_token_id="n761", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="762", question="BTC >=$100k?", yes_token_id="y762", no_token_id="n762", end_ts=now_s + 86400.0)
        c1 = dls.ParsedStrikeContract(m1, "BTC", "PRICE", "RANGE", 90000.0, 99000.0, True, False, "CLOSE_AT_EXPIRY", "BINANCE", now_s + 86400.0, "ET")
        c2 = dls.ParsedStrikeContract(m2, "BTC", "PRICE", "GTE", 100000.0, None, True, True, "CLOSE_AT_EXPIRY", "BINANCE", now_s + 86400.0, "ET")
        ok, msg, _ = v7m.verify_contiguous_interval_cover([c1, c2], is_integer_domain=False)
        self.assertFalse(ok)
        self.assertIn("UNCOVERED_INTERVAL_GAP_AT_", msg)

    def test_t2_f7_03_double_covered_closed_boundary_modeled(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        now_s = time.time()
        m1 = _make_canonical_market(market_id="771", question="BTC [90k, 95k]?", yes_token_id="y771", no_token_id="n771", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="772", question="BTC [95k, 100k]?", yes_token_id="y772", no_token_id="n772", end_ts=now_s + 86400.0)
        c1 = dls.ParsedStrikeContract(m1, "BTC", "PRICE", "RANGE", 90000.0, 95000.0, True, True, "CLOSE_AT_EXPIRY", "BINANCE", now_s + 86400.0, "ET")
        c2 = dls.ParsedStrikeContract(m2, "BTC", "PRICE", "RANGE", 95000.0, 100000.0, True, True, "CLOSE_AT_EXPIRY", "BINANCE", now_s + 86400.0, "ET")
        ok, tag, states = v7m.verify_contiguous_interval_cover([c1, c2], is_integer_domain=False)
        self.assertTrue(ok)
        self.assertNotEqual(tag, "EXACT_PARTITION")
        overlap_states = [s for s in states if not s.is_edge_or_void_state and s.instrument_payouts["y771"] == 1.0 and s.instrument_payouts["y772"] == 1.0]
        self.assertTrue(overlap_states)

    def test_t2_f7_04_crypto_7pct_fee_pushes_marginal_box_above_cap(self) -> None:
        sod = _import_mod("src.polymarket_research.same_oracle_dominance_box")
        res = sod.walk_equal_shares_dominance_box(
            [{"price": 0.48, "size": 200.0}],
            [{"price": 0.50, "size": 200.0}],
            target_budget_usd=20.0,
            fee_rate_a=0.07,
            fee_rate_b=0.07,
            max_box_cost_net=0.995,
        )
        self.assertFalse(res["filled"])

    def test_t2_f7_05_mismatched_binance_vs_chainlink_oracle_rejected(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        now_s = time.time()
        m_bin = _make_canonical_market(
            market_id="781",
            question="Will BTC be above $85,000?",
            description="Binance BTCUSDT 1h candle close.",
            resolution_source="https://www.binance.com",
            yes_token_id="y781",
            no_token_id="n781",
            end_ts=now_s + 86400.0,
        )
        m_cl = _make_canonical_market(
            market_id="782",
            question="Will BTC be above $86,000?",
            description="Chainlink RTDS 15m TWAP.",
            resolution_source="https://data.chain.link",
            yes_token_id="y782",
            no_token_id="n782",
            end_ts=now_s + 86400.0,
        )
        issues = v7m._rule_compatibility_issues([m_bin, m_cl])
        self.assertTrue(any("CRYPTO_ORACLE_MISMATCH" in i for i in issues))

    # --- F8 Boundaries ---

    def test_t2_f8_01_frechet_rejects_interim_acting_officeholder_mismatch(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        now_s = time.time()
        m1 = _make_canonical_market(market_id="821", question="Person X in office?", description="Acting or interim officeholders are excluded.", yes_token_id="y821", no_token_id="n821", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="822", question="Person X AND Y?", description="Acting or interim officeholders are included.", yes_token_id="y822", no_token_id="n822", end_ts=now_s + 86400.0)
        issues = v7m._rule_compatibility_issues([m1, m2])
        self.assertIn("INTERIM_ACTING_OFFICEHOLDER_MISMATCH", issues)

    def test_t2_f8_02_frechet_rejects_resolution_authority_mismatch(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        now_s = time.time()
        m1 = _make_canonical_market(market_id="831", question="Rate cut?", resolution_source="https://www.federalreserve.gov", yes_token_id="y831", no_token_id="n831", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="832", question="CPI above?", resolution_source="https://www.bls.gov", yes_token_id="y832", no_token_id="n832", end_ts=now_s + 86400.0)
        issues = v7m._rule_compatibility_issues([m1, m2])
        self.assertTrue(any("RESOLUTION_AUTHORITY_MISMATCH" in i for i in issues))

    def test_t2_f8_03_frechet_rejects_asymmetric_5050_vs_negrisk_no_void(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.45, ask_b_yes=0.45, cancel_rule_a="50_50", cancel_rule_b="NEGRISK_NO")
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)

        now_s = time.time()
        desc_common = "Official announcement confirmed by Reuters."
        m_a = _make_canonical_market(
            market_id="835a", question="Will Candidate Alpha win Nomination X?", description=desc_common,
            resolution_source="https://www.reuters.com", neg_risk=True, neg_risk_market_id="nr_f8_a",
            yes_token_id="ya_835", no_token_id="na_835", end_ts=now_s + 86400.0, tags=("politics",),
        )
        m_b = _make_canonical_market(
            market_id="835b", question="Will Party Beta win Seat Y?", description=desc_common,
            resolution_source="https://www.reuters.com", neg_risk=True, neg_risk_market_id="nr_f8_b",
            yes_token_id="yb_835", no_token_id="nb_835", end_ts=now_s + 86400.0, tags=("politics",),
        )
        m_ab = _make_canonical_market(
            market_id="835ab", question="Will Candidate Alpha win Nomination X AND Party Beta win Seat Y?", description=desc_common,
            resolution_source="https://www.reuters.com", neg_risk=False, neg_risk_market_id="",
            yes_token_id="yab_835", no_token_id="nab_835", end_ts=now_s + 86400.0, tags=("politics",),
        )
        books = {
            "ya_835": _make_book("ya_835", market_id="835a", asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "na_835": _make_book("na_835", market_id="835a", asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yb_835": _make_book("yb_835", market_id="835b", asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nb_835": _make_book("nb_835", market_id="835b", asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yab_835": _make_book("yab_835", market_id="835ab", asks=[(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nab_835": _make_book("nab_835", market_id="835ab", asks=[(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        spec_asym = v7m.FrechetTripleSpec(
            spec_id="asym_void_835",
            relation_kind="CONJUNCTION",
            market_a=m_a,
            market_b=m_b,
            market_joint=m_ab,
            same_event_atomic_void=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        res = v7m.detect_frechet_hoeffding_polytopes([spec_asym], books, verifier=ver)
        admitted = [
            r for r in res
            if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            or r.proof.min_state_net_payoff_usd > 0.0
        ]
        if admitted:
            self.fail(
                "Awaiting M2 implementation: detect_frechet_hoeffding_polytopes admitted asymmetric "
                f"NEGRISK_NO vs 50_50 void under same_event_atomic_void=True ({admitted[0].candidate.candidate_id}, "
                f"min_payoff={admitted[0].proof.min_state_net_payoff_usd})"
            )

    def test_t2_f8_04_frechet_rejects_d001_kmia_and_placeholder(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        m_kmia = _make_canonical_market(market_id="6707503", question="KMIA temp?", yes_token_id="yk", no_token_id="nk")
        m_ph = _make_canonical_market(market_id="842", question="Person A?", is_placeholder_outcome=True, yes_token_id="yp", no_token_id="np")
        issues = v7m._rule_compatibility_issues([m_kmia, m_ph])
        self.assertIn("D001_FROZEN_DISPUTED_KMIA", issues)
        self.assertIn("AUGMENTED_PLACEHOLDER_OR_DISABLED_ORDERBOOK", issues)

    def test_t2_f8_05_frechet_rejects_3leg_conjunction_identity_at_sub500_nav(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        books = {
            "na": _make_book("na", market_id="851", asks=[(0.30, 50.0)], now_ts=now_s),
            "nb": _make_book("nb", market_id="852", asks=[(0.30, 50.0)], now_ts=now_s),
            "yab": _make_book("yab", market_id="853", asks=[(0.30, 50.0)], now_ts=now_s),
        }
        states = (
            uav.StateSpec("00", {"na": 1.0, "nb": 1.0, "yab": 0.0}, 0.25),
            uav.StateSpec("10", {"na": 0.0, "nb": 1.0, "yab": 0.0}, 0.25),
            uav.StateSpec("01", {"na": 1.0, "nb": 0.0, "yab": 0.0}, 0.25),
            uav.StateSpec("11", {"na": 0.0, "nb": 0.0, "yab": 1.0}, 0.25),
        )
        cand = uav.CandidateStructure(
            candidate_id="frechet_3leg_union_sub500",
            family="F",
            legs=(
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "na", market_id="851"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "nb", market_id="852"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "yab", market_id="853"),
            ),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertTrue(proof.d007_sub500_multileg_quarantine)

    # --- F9 (Gas) Boundaries ---

    def test_t2_f9_gas_01_gas_asymmetric_void_5050_vs_negrisk_no_rejected(self) -> None:
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.45, ask_b_yes=0.45, fee_bps=400.0, cancel_rule_a="50_50", cancel_rule_b="NEGRISK_NO")
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        now_s = time.time()
        mkts, books = _make_aaa_gas_markets(now_s, week_neg_risk=False, month_neg_risk=True, ask_week_no=0.45, ask_month_yes=0.45)
        admitted, _ = _run_gas_r0_detector_probe(mkts, books, now_s)
        self.assertEqual(admitted, [])

    def test_t2_f9_gas_02_gas_inverted_strike_week_380_month_375_rejected(self) -> None:
        # Buying NO(Week <= 3.80) + YES(Month <= 3.75):
        # When Week min = 3.78, Month <= 3.75 is FALSE while Week <= 3.80 is TRUE => NO(Week)=0, YES(Month)=0 => $0.00!
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        books = {
            "no_w380": _make_book("no_w380", market_id="941", asks=[(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yes_m375": _make_book("yes_m375", market_id="942", asks=[(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        states = (
            uav.StateSpec("MIN_378_FAIL", {"no_w380": 0.0, "yes_m375": 0.0}, 0.5),
            uav.StateSpec("MIN_370", {"no_w380": 0.0, "yes_m375": 1.0}, 0.5),
        )
        cand = uav.CandidateStructure(
            candidate_id="gas_inverted_380_375",
            family="E",
            legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_w380", market_id="941"), uav.ActionLeg(uav.ActionType.BUY_CLOB, "yes_m375", market_id="942")),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        # Ensure inverted pairing (Week <= $3.80 NO vs Month <= $3.75 YES) cannot be admitted; note Week >= $3.80 => Month >= $3.75 IS valid,
        # whereas Week <= $3.80 => Month <= $3.75 is INVALID!
        d4 = _dyn_date_label(now_s, 4, with_year=True)
        d11 = _dyn_date_label(now_s, 11, with_year=True)
        mkts_inv_lte, books_inv_lte = _make_aaa_gas_markets(
            now_s,
            week_question=f"Will US regular gas price be at most $3.80 by {d4}?",
            month_question=f"Will US regular gas price be at most $3.75 by {d11}?",
            ask_week_no=0.45,
            ask_month_yes=0.45,
        )
        admitted_inv, _ = _run_gas_r0_detector_probe(mkts_inv_lte, books_inv_lte, now_s)
        self.assertEqual(admitted_inv, [])

    def test_t2_f9_gas_03_gas_daily_bracket_exceeding_week_barrier_rejected(self) -> None:
        # Daily [3.70, 3.80] vs Week <= 3.75: if daily=3.78, NO(Daily)=0 and YES(Week<=3.75)=0 => $0.00
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        books = {
            "no_d": _make_book("no_d", market_id="943", asks=[(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yes_w": _make_book("yes_w", market_id="944", asks=[(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        states = (
            uav.StateSpec("DAILY_378_FAIL", {"no_d": 0.0, "yes_w": 0.0}, 0.5),
            uav.StateSpec("DAILY_372", {"no_d": 0.0, "yes_w": 1.0}, 0.5),
        )
        cand = uav.CandidateStructure(
            candidate_id="gas_daily_exceeds_week",
            family="E",
            legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, "no_d", market_id="943"), uav.ActionLeg(uav.ActionType.BUY_CLOB, "yes_w", market_id="944")),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        d4 = _dyn_date_label(now_s, 4, with_year=True)
        d11 = _dyn_date_label(now_s, 11, with_year=True)
        mkts_dw, books_dw = _make_aaa_gas_markets(
            now_s,
            week_question=f"Will US regular gas price be between $3.70 and $3.80 on {d4}?",
            month_question=f"Will US regular gas price be at most $3.75 by {d11}?",
            ask_week_no=0.45,
            ask_month_yes=0.45,
        )
        admitted_dw, _ = _run_gas_r0_detector_probe(mkts_dw, books_dw, now_s)
        self.assertEqual(admitted_dw, [])

    def test_t2_f9_gas_04_gas_oracle_mismatch_aaa_vs_eia_rejected(self) -> None:
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.45, ask_b_yes=0.45, fee_bps=400.0, oracle_mismatch=True)
        self.assertEqual(proof.opportunity_class, uav.OpportunityClass.CLASS_D)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        now_s = time.time()
        mkts_mis, books_mis = _make_aaa_gas_markets(
            now_s,
            week_source="https://gasprices.aaa.com/",
            month_source="https://www.eia.gov/petroleum/gasdiesel/",
        )
        admitted_mis, _ = _run_gas_r0_detector_probe(mkts_mis, books_mis, now_s)
        self.assertEqual(admitted_mis, [])

    def test_t2_f9_gas_05_gas_4pct_fee_pushes_thin_box_negative(self) -> None:
        # 0.495 + 0.495 = 0.990 raw, but 4% fee pushes net cost > 1.00
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.495, ask_b_yes=0.495, fee_bps=400.0)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)
        now_s = time.time()
        mkts_fee, books_fee = _make_aaa_gas_markets(now_s, ask_week_no=0.495, ask_month_yes=0.495)
        admitted_fee, _ = _run_gas_r0_detector_probe(mkts_fee, books_fee, now_s)
        self.assertEqual(admitted_fee, [])

    # --- F9 (Weather) Boundaries ---

    def test_t2_f9_wx_01_weather_cross_station_klga_vs_kjfk_rejected(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        m1 = _make_canonical_market(market_id="951", question=f"Highest temperature at KLGA on {d5} be 50°F or higher?", resolution_source="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", yes_token_id="y951", no_token_id="n951", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="952", question=f"Lowest temperature at KJFK on {d5} be 55°F or lower?", resolution_source="https://www.wunderground.com/history/daily/us/ny/new-york-city/KJFK", yes_token_id="y952", no_token_id="n952", end_ts=now_s + 86400.0)
        books = {t: _make_book(t, asks=[(0.45, 50.0)], now_ts=now_s) for t in ("y951", "n951", "y952", "n952")}
        opps, _ = dls.detect_family_h_weather_measurable([m1, m2], books)
        admitted = [
            o for o in opps
            if o.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            or o.proof.min_state_net_payoff_usd > 0.0
        ]
        self.assertEqual(admitted, [])

    def test_t2_f9_wx_02_weather_unit_mismatch_f_vs_c_rejected(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        m1 = _make_canonical_market(market_id="953", question=f"Highest temperature at KLGA on {d5} be 50°F or higher?", resolution_source="https://aviationweather.gov/data/metar/?id=KLGA", yes_token_id="y953", no_token_id="n953", end_ts=now_s + 86400.0)
        m2 = _make_canonical_market(market_id="954", question=f"Lowest temperature at KLGA on {d5} be 55°C or lower?", resolution_source="https://aviationweather.gov/data/metar/?id=KLGA", yes_token_id="y954", no_token_id="n954", end_ts=now_s + 86400.0)
        books = {t: _make_book(t, asks=[(0.45, 50.0)], now_ts=now_s) for t in ("y953", "n953", "y954", "n954")}
        opps, _ = dls.detect_family_h_weather_measurable([m1, m2], books)
        admitted = [
            o for o in opps
            if o.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            or o.proof.min_state_net_payoff_usd > 0.0
        ]
        self.assertEqual(admitted, [])

    def test_t2_f9_wx_03_weather_adjacent_overlapping_buckets_min_bl_eq_max_bh_rejected(self) -> None:
        # Lowest [55, 56] and Highest [54, 55]: min(B_L) == max(B_H) == 55 => (T_low=55, T_high=55) gives NO(B_L)=0, NO(B_H)=0 => $0.00!
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        m_high = _make_canonical_market(
            market_id="956",
            question=f"Highest temperature in NYC on {d5}: 54-55°F?",
            group_item_title="54-55°F",
            description="KLGA official temperature.",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True,
            neg_risk_market_id="nr_high_adj",
            yes_token_id="yh_54_55",
            no_token_id="nh_54_55",
            fee_rate_bps=500.0,
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        m_low = _make_canonical_market(
            market_id="955",
            question=f"Lowest temperature in NYC on {d5}: 55-56°F?",
            group_item_title="55-56°F",
            description="KLGA official temperature.",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True,
            neg_risk_market_id="nr_low_adj",
            yes_token_id="yl_55_56",
            no_token_id="nl_55_56",
            fee_rate_bps=500.0,
            end_ts=now_s + 86400.0,
            tags=("weather",),
        )
        books = {
            "yh_54_55": _make_book("yh_54_55", market_id="956", asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nh_54_55": _make_book("nh_54_55", market_id="956", asks=[(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "yl_55_56": _make_book("yl_55_56", market_id="955", asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nl_55_56": _make_book("nl_55_56", market_id="955", asks=[(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps, _ = dls.detect_family_h_weather_measurable([m_high, m_low], books)
        admitted = [
            o for o in opps
            if o.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            or o.proof.min_state_net_payoff_usd > 0.0
        ]
        self.assertEqual(admitted, [])

        states = (
            uav.StateSpec("TIE_AT_55_FAIL", {"nl_55_56": 0.0, "nh_54_55": 0.0}, 0.5),
            uav.StateSpec("DISJOINT_LOW52_HIGH56", {"nl_55_56": 1.0, "nh_54_55": 1.0}, 0.5),
        )
        cand = uav.CandidateStructure(
            candidate_id="wx_adjacent_55_fail",
            family="H",
            legs=(uav.ActionLeg(uav.ActionType.BUY_CLOB, "nl_55_56", market_id="955"), uav.ActionLeg(uav.ActionType.BUY_CLOB, "nh_54_55", market_id="956")),
            states=states,
            rule_verified=True,
        )
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        proof = ver.verify_and_simulate(cand, books)
        self.assertLess(proof.min_state_net_payoff_usd, 0.0)

    def test_t2_f9_wx_04_weather_tenths_of_degree_oracle_not_integer_grid(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        d5 = _dyn_date_label(time.time(), 5)
        m = _make_canonical_market(
            market_id="957",
            question=f"Highest temperature at New York (KLGA) on {d5}: 52-53°F?",
            group_item_title="52-53°F",
            description="Measured to tenths of a degree Celsius via METAR T-group at station KLGA.",
            resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
            yes_token_id="y957",
            no_token_id="n957",
        )
        parsed = dls.parse_weather_measurable_contract(m)
        self.assertIsNotNone(parsed)
        self.assertFalse(parsed.is_integer_unit_oracle)

    def test_t2_f9_wx_05_weather_d001_kmia_market_rejected(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        d5 = _dyn_date_label(time.time(), 5)
        for mid, status in (("6707503", ""), ("6707502", ""), ("958", "disputed")):
            m = _make_canonical_market(
                market_id=mid,
                question=f"Highest temperature at KMIA on {d5} be 75°F or higher?",
                uma_resolution_status=status,
                resolution_source="https://www.wunderground.com/history/daily/us/fl/miami/KMIA",
                yes_token_id=f"y{mid}",
                no_token_id=f"n{mid}",
            )
            self.assertIsNone(dls.parse_weather_measurable_contract(m))

    # --- F10 Boundaries ---

    def test_t2_f10_01_permission_gate_vetoes_all_16_protected_files(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        protected = _load_autonomy_cfg()["permissions"]["protected_files"]
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            for pf in protected:
                ok, violations = gate.inspect_candidate_diff([pf], f"+++ b/{pf}\n+# edit\n")
                self.assertFalse(ok, f"Protected file {pf} was not vetoed")
                self.assertTrue(any("PROTECTED_FILE_MODIFIED" in v for v in violations), violations)

    def test_t2_f10_02_permission_gate_vetoes_all_5_forbidden_patterns_dynamically(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        patterns = _load_autonomy_cfg()["permissions"]["forbidden_diff_patterns"]
        self.assertEqual(len(patterns), 5)
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            for pat in patterns:
                ok, violations = gate.inspect_candidate_diff(
                    ["src/polymarket_research/tmp_probe.py"],
                    f"+++ b/src/polymarket_research/tmp_probe.py\n+x = '{pat}'\n",
                )
                self.assertFalse(ok)
                self.assertTrue(any("FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN" in v for v in violations), violations)

    def test_t2_f10_03_permission_gate_vetoes_enable_s2_twap_lock_and_unpausing_r1(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        base_cfg = _load_risk_cfg()
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            # 1) Enabling S2 from False -> True
            b_s2 = copy.deepcopy(base_cfg)
            b_s2["riskless_boxes"]["enable_s2_twap_lock_live"] = False
            c_s2 = copy.deepcopy(b_s2)
            c_s2["riskless_boxes"]["enable_s2_twap_lock_live"] = True
            ok1, _ = gate.inspect_candidate_diff(["config/polymarket_strategy_and_risk.json"], "+++ b/x\n+true\n", baseline_cfg=b_s2, candidate_cfg=c_s2)
            self.assertFalse(ok1)
            # 2) Disabling riskless_only_mode
            c_dir = copy.deepcopy(base_cfg)
            c_dir["directional"]["riskless_only_mode"] = False
            ok2, _ = gate.inspect_candidate_diff(["config/polymarket_strategy_and_risk.json"], "+++ b/x\n+false\n", baseline_cfg=base_cfg, candidate_cfg=c_dir)
            self.assertFalse(ok2)
            # 3) Unpausing a paused sleeve
            b_unp = copy.deepcopy(base_cfg)
            b_unp["riskless_boxes"]["paused_riskless_sleeves"] = list(set(b_unp["riskless_boxes"]["paused_riskless_sleeves"]) | {"SP2_NBA_ENDGAME_LOCK"})
            c_unp = copy.deepcopy(b_unp)
            c_unp["riskless_boxes"]["paused_riskless_sleeves"] = [s for s in c_unp["riskless_boxes"]["paused_riskless_sleeves"] if s != "SP2_NBA_ENDGAME_LOCK"]
            ok3, _ = gate.inspect_candidate_diff(["config/polymarket_strategy_and_risk.json"], "+++ b/x\n-SP2\n", baseline_cfg=b_unp, candidate_cfg=c_unp)
            self.assertFalse(ok3)

    def test_t2_f10_04_permission_gate_vetoes_self_approval_tampering_and_sqlite_outside_tests(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        with tempfile.TemporaryDirectory() as td:
            gate = perm.PermissionGate(approvals_dir=Path(td))
            ok_app, v_app = gate.inspect_candidate_diff(["data/polymarket/paa/approvals/self.json"], "+++ b/a\n+{}\n")
            self.assertFalse(ok_app)
            self.assertTrue(any("SELF_APPROVAL_TAMPERING_FORBIDDEN" in v for v in v_app))
            ok_db, v_db = gate.inspect_candidate_diff(["data/alpha124.sqlite3"], "+++ b/d\n+bin\n")
            self.assertFalse(ok_db)
            self.assertTrue(any("BINARY_OR_DATA_ARTIFACT_FORBIDDEN" in v for v in v_db))

    def test_t2_f10_05_verify_local_manifest_rejects_riskless_off_and_s2_contradiction(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        bad_risk = copy.deepcopy(_load_risk_cfg())
        bad_risk["directional"]["riskless_only_mode"] = False
        orig_loads = json.loads

        def _fake_loads(txt, *a, **kw):
            obj = orig_loads(txt, *a, **kw)
            if isinstance(obj, dict) and "directional" in obj and "riskless_boxes" in obj:
                return bad_risk
            return obj

        with patch.object(dep.json, "loads", side_effect=_fake_loads):
            with self.assertRaises(ValueError):
                dep.verify_local_manifest(("config/polymarket_strategy_and_risk.json", "config/paa_autonomy_config.json"))


# ===========================================================================
# TIER 3: CROSS-FEATURE COMBINATION TESTS (>=10 pairwise interactions, 12 tests)
# ===========================================================================

class Tier3CrossFeatureCombinationTests(unittest.IsolatedAsyncioTestCase):
    """Tier 3 pairwise and multi-module integration tests across F1-F10."""

    def test_t3_01_config_stage_c_deploy_manifest_consistency(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        cfg = _load_risk_cfg()
        rb = cfg["riskless_boxes"]
        paused = {str(s).upper() for s in rb.get("paused_riskless_sleeves") or []}
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        self.assertTrue(rb["strict_pure_riskless_mode"])
        digests = _get_cached_manifest_digests()
        self.assertIn("config/polymarket_strategy_and_risk.json", digests)
        if bool(rb.get("enable_guarded_r1_canaries_live", False)):
            self.assertLessEqual(float(rb.get("s2_max_candle_nav_pct", 1.0)), 0.05)
            self.assertLessEqual(float(rb.get("r1_max_nav_pct", 1.0)), 0.05)
            self.assertLessEqual(float(rb.get("sp2_canary_clip_cap_usd", 99.0)), 12.50)
            self.assertLessEqual(float(rb.get("b2_canary_clip_cap_usd", 99.0)), 10.00)
            self.assertIn("GAS1_AAA_GASOLINE_LOCK", paused)
            self.assertIn("W_SOLAR1_POST_2351_LOCK", paused)
            self.assertIn("W1_SOLAR_PEAK_LOCK", st_c.PURE_RISKLESS_BLOCKED_SLEEVES)
        elif rb.get("enable_s2_twap_lock_live") is not False or not (st_c.GUARDED_R1_CANARY_SLEEVES <= paused):
            self.fail(
                "Awaiting M1 implementation: config/polymarket_strategy_and_risk.json has not yet paused all "
                "GUARDED_R1_CANARY_SLEEVES and set enable_s2_twap_lock_live=false"
            )

    def test_t3_02_synth_split_router_v2_fee_001_tick_and_stage_c(self) -> None:
        v8 = _import_mod("src.polymarket_research.v8_profit_maximization_engines")
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        fee_spec = dmp.FeeScheduleSpec.from_market({"feeType": "finance_prices_fees", "feesEnabled": True})
        leg_a_tgt = _make_v8_book("y_a", asks=[(0.012, 500.0)], bids=[(0.010, 500.0)], tick_size=0.01)
        leg_a_opp = _make_v8_book("n_a", asks=[(0.990, 500.0)], bids=[(0.988, 500.0)], tick_size=0.01)
        leg_b_tgt = _make_v8_book("n_b", asks=[(0.950, 500.0)], bids=[(0.940, 500.0)], tick_size=0.01)
        leg_b_opp = _make_v8_book("y_b", asks=[(0.060, 500.0)], bids=[(0.045, 500.0)], tick_size=0.01)
        plan = v8.upgrade_two_leg_box_with_synth_routing(
            box_id="t3_synth_b3",
            leg_a_market_id="t3_1",
            leg_a_side="YES",
            leg_a_target_book=leg_a_tgt,
            leg_a_opp_book=leg_a_opp,
            leg_a_fee=fee_spec,
            leg_b_market_id="t3_2",
            leg_b_side="NO",
            leg_b_target_book=leg_b_tgt,
            leg_b_opp_book=leg_b_opp,
            leg_b_fee=fee_spec,
            shares=10.0,
            reconciled_nav_usd=263.94,
        )
        self.assertEqual(plan.leg_a_route.recommended_route, "SYNTH_SPLIT_SELL")
        self.assertLess(plan.routed_box_unit_cost, 0.990)
        q_leg_b = uav.quantize_clob_fok_order(10.0, 0.95, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_leg_b["valid"])
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(
                sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
                box_type="DOMINANCE",
                box_cost_net=plan.routed_box_unit_cost,
                extra={"synth_split_routed": True},
            )
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand, _load_risk_cfg()["riskless_boxes"]))

    def test_t3_03_d1_isolation_nr2_c1_unblocking_and_d007_2leg_cap(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        rb_cfg = _load_risk_cfg()["riskless_boxes"]
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td), nav_usd=263.94, enforce_standing_r0_mandate=True)
            c1 = _make_2leg_cand_dict(sleeve_source="C1_BINARY_COMPLETE_SET", box_type="COMPLETE_SET", market_id_a="c1m", market_id_b="c1m", condition_id_a="0xc1", condition_id_b="0xc1")
            nr2 = _make_2leg_cand_dict(sleeve_source="NR2_CONVERT_NO_SUBSET_ARB", box_type="NEGRISK_CONVERT", extra={"convert_mode": "NR2_PURE_CASH_CONVERT", "no_legs": [{"market_id": "n1", "token_id": "nt1"}, {"market_id": "n2", "token_id": "nt2"}], "liquid_yes_sells": []})
            bad_3l = _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", box_type="MULTI_LEG_BUNDLE", leg_count=3)
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, c1, rb_cfg))
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, nr2, rb_cfg))
            self.assertIsNotNone(st_c.check_strict_pure_riskless_candidate_gate(h, bad_3l, rb_cfg))

    async def test_t3_04_harvester_empty_pos_cache_refresh_command_center_and_accountant(self) -> None:
        acc_mod = _import_mod("src.paa_os.accountant")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            orders = [{"id": "o_t3_4", "status": "LIVE", "side": "BUY", "price": "0.98", "original_size": "15", "size_matched": "0", "asset_id": "tok_t3_4", "created_at": time.time()}]
            with _isolated_harvester_env(tmp):
                h = _make_live_shape_harvester(tmp, open_orders=orders, active_positions={}, pending_entry_intents={"i4": {"entry_order_id": "o_t3_4", "token_id": "tok_t3_4", "ts": time.time()}})
                await h.check_resolutions_and_manage_positions()
                if not h._clob_open_orders_cache_path.exists():
                    self.fail("Awaiting M1 implementation: empty active_positions failed to refresh CLOB cache for Command Center & Accountant")
                cached_ords = json.loads(h._clob_open_orders_cache_path.read_text(encoding="utf-8"))
                snap = _run_offline_cc_probe(tmp / "cc", {"_mock_clob_cache_age_sec": 1.0, "_mock_open_orders": cached_ords})
                self.assertTrue(snap["clob_orders_verified"])
                orig_path_cls = acc_mod.Path
                acct = acc_mod.PAAAccountant(db=SimpleNamespace(), budget=SimpleNamespace(), data_dir=tmp / "cc" / "data" / "polymarket", autonomy_cfg=_load_autonomy_cfg())
                with patch.object(acc_mod, "Path", side_effect=lambda *p: h._clob_open_orders_cache_path if str(orig_path_cls(*p)).replace("\\", "/").endswith("/tmp/dominus_clob_open_orders_cache.json") else orig_path_cls(*p)):
                    m = acct._compute_riskless_live_and_quoting_metrics({"portfolio_nav_book_usd": 263.94, "live_by_sleeve": {}})
                self.assertEqual(m["working_maker_buy_orders_count"], 1)

    def test_t3_05_b3_barrier_verifier_stage_c_and_command_center_meta(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(sleeve_source="B3_BARRIER_MONO_BOX", box_type="BARRIER_MONO")
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand, _load_risk_cfg()["riskless_boxes"]))
            snap = _run_offline_cc_probe(Path(td) / "cc", {})
            strats = _live_strategies_by_sleeve(self, snap)
            strat = strats.get("B3_BARRIER_MONO_BOX")
            pending_m2: List[str] = []
            if not st_c.is_verified_full_throttle_2leg_box(cand):
                pending_m2.append("B3_BARRIER_MONO_BOX not yet certified in is_verified_full_throttle_2leg_box")
            if not strat or not strat.get("is_active_riskless"):
                pending_m2.append("B3_BARRIER_MONO_BOX not active in Command Center live_strategies")
            pending_m2.extend(_collect_r0_sleeve_registration_gaps("B3_BARRIER_MONO_BOX"))
            if pending_m2:
                self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t3_06_v7_mbkt_verifier_stage_c_and_command_center_meta(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(sleeve_source="V7_MBKT_INTERVAL_PARTITION", box_type="LADDER_MONO")
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand, _load_risk_cfg()["riskless_boxes"]))
            self.assertTrue(st_c.is_verified_full_throttle_2leg_box(cand))
            snap = _run_offline_cc_probe(Path(td) / "cc", {})
            strats = _live_strategies_by_sleeve(self, snap)
            strat = strats.get("V7_MBKT_INTERVAL_PARTITION")
            pending_m2: List[str] = []
            if not strat or not strat.get("is_active_riskless"):
                pending_m2.append("V7_MBKT_INTERVAL_PARTITION not active in Command Center live_strategies")
            pending_m2.extend(_collect_r0_sleeve_registration_gaps("V7_MBKT_INTERVAL_PARTITION"))
            if pending_m2:
                self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t3_07_v7_frechet_verifier_d007_2leg_and_stage_c(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(sleeve_source="V7_FRECHET_POLYTOPE_ARB", box_type="MACRO_DOMINANCE")
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand, _load_risk_cfg()["riskless_boxes"]))
            self.assertTrue(st_c.is_verified_full_throttle_2leg_box(cand))
        _assert_r0_sleeve_registered(self, "V7_FRECHET_POLYTOPE_ARB")

    def test_t3_08_gas_r0_vs_r1_gas1_stage_c_and_command_center(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_s = time.time()
        mkts, books = _make_aaa_gas_markets(now_s)
        admitted_gas, _ = _run_gas_r0_detector_probe(mkts, books, now_s)
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            rb = _load_risk_cfg()["riskless_boxes"]
            r0_cand = _make_2leg_cand_dict(sleeve_source="GAS_CROSS_HORIZON_AND_LADDER_R0", box_type="LADDER_MONO")
            r1_cand = _make_2leg_cand_dict(sleeve_source="GAS1_AAA_GASOLINE_LOCK", box_type="SINGLE_LEG_LOCK", leg_count=1)
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, r0_cand, rb))
            self.assertIsNotNone(st_c.check_strict_pure_riskless_candidate_gate(h, r1_cand, rb))
            for item in admitted_gas:
                cls_s, pay = _extract_opp_class_and_payoff(item)
                self.assertIn(cls_s, ("CLASS_A", "CLASS_B"))
                self.assertGreater(pay, 0.0)
            snap = _run_offline_cc_probe(Path(td) / "cc", {})
            strats = _live_strategies_by_sleeve(self, snap)
            self.assertFalse((strats.get("GAS1_AAA_GASOLINE_LOCK") or {}).get("is_active_riskless", False))
            pending_m2: List[str] = []
            if not (strats.get("GAS_CROSS_HORIZON_AND_LADDER_R0") or {}).get("is_active_riskless"):
                pending_m2.append("GAS_CROSS_HORIZON_AND_LADDER_R0 not active in Command Center live_strategies")
            pending_m2.extend(_collect_r0_sleeve_registration_gaps("GAS_CROSS_HORIZON_AND_LADDER_R0"))
            if pending_m2:
                self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t3_09_wx_high_low_negrisk_void_parity_and_stage_c(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(sleeve_source="WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", box_type="DOMINANCE")
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand, _load_risk_cfg()["riskless_boxes"]))
            pending_m2: List[str] = []
            if not st_c.is_verified_full_throttle_2leg_box(cand):
                pending_m2.append("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 not yet certified in is_verified_full_throttle_2leg_box")
            pending_m2.extend(_collect_r0_sleeve_registration_gaps("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0"))
            if pending_m2:
                self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t3_10_uma_ready1_unblocked_from_v3_math_and_sll_001_tick_096(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        if "UMA_READY1_LIVENESS_PRIORITY" in rp.PROTOCOL_V2_MATH_SLEEVES:
            self.fail("Awaiting M1 implementation: UMA_READY1_LIVENESS_PRIORITY still in PROTOCOL_V2_MATH_SLEEVES")
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand = _make_2leg_cand_dict(sleeve_source="UMA_READY1_LIVENESS_PRIORITY", box_type="SINGLE_LEG_MAKER_LOCK", leg_count=1)
            allowed, _, reason = st_c.evaluate_sll_maker_r0_graduation_gate(
                h, cand, "UMA_READY1_LIVENESS_PRIORITY", {}, _load_risk_cfg()["riskless_boxes"], {}, enforce_paused_mkr=True, riskless_only_mode=True
            )
            self.assertTrue(allowed, reason)

    def test_t3_11_systemd_swap_zero_cross_venue_protection_and_permission_gate(self) -> None:
        dep = _import_mod("scripts.deploy_polymarket_live")
        perm = _import_mod("src.paa_os.permissions")
        rel = "systemd/polymarket-live-harvester.service"
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        self.assertIn("MemorySwapMax=0", txt)
        self.assertIn("polymarket-cross-venue-shadow.service", dep.PROTECTED_UPTIME_UNITS)
        with tempfile.TemporaryDirectory() as td:
            ok, violations = perm.PermissionGate(approvals_dir=Path(td)).inspect_candidate_diff(
                [rel], f"+++ b/{rel}\n+MemorySwapMax=0\n"
            )
            self.assertTrue(ok, violations)

    def test_t3_12_walk_2l_seed_fallback_plus_gatling_scale_plus_d001_kmia_block(self) -> None:
        rp = _import_mod("src.polymarket_research.riskless_protocol_v2_expansion")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        clip = rp.compute_gatling_clip_budget_usd(live_equity=263.94, free_cash=263.94, box_type="DOMINANCE")
        walk = rp.walk_2l_live_clip_with_seed_fallback(
            {"asks": [{"price": 0.45, "size": 40.0}]},
            {"asks": [{"price": 0.50, "size": 40.0}]},
            {"fee_rate": 0.0},
            {"fee_rate": 0.0},
            0.990,
            budgets=(min(20.0, clip), 10.0, 7.25),
        )
        self.assertTrue(walk["filled"])
        kmia_cand = _make_2leg_cand_dict(sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX", market_id_a="6707503")
        self.assertIsNotNone(st_c.check_d001_disputed_kmia_guard(kmia_cand))


# ===========================================================================
# TIER 4: REAL-WORLD END-TO-END SCENARIO TESTS (>=6 scenarios, 7 tests total)
# ===========================================================================

class Tier4RealWorldScenarioTests(unittest.IsolatedAsyncioTestCase):
    """Tier 4 full end-to-end realistic Dominus R0 & governance scenarios."""

    async def test_t4_s01_empty_position_harvester_cycle_maker_quotes_and_command_center(self) -> None:
        acc_mod = _import_mod("src.paa_os.accountant")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            now_s = time.time()
            orders = [
                {"id": "mkr_b1", "status": "LIVE", "side": "BUY", "price": "0.98", "original_size": "13", "size_matched": "0", "asset_id": "tok_b1", "created_at": now_s - 5.0},
                {"id": "mkr_u1", "status": "LIVE", "side": "BUY", "price": "0.97", "original_size": "12", "size_matched": "0", "asset_id": "tok_u1", "created_at": now_s - 3.0},
            ]
            intents = {
                "intent_b1": {"entry_order_id": "mkr_b1", "token_id": "tok_b1", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "anchor_bid_px": 0.98, "posted_shares": 13.0, "ts": now_s - 5.0, "fifo_rank1_verified": True},
                "intent_u1": {"entry_order_id": "mkr_u1", "token_id": "tok_u1", "sleeve_source": "UMA_READY1_LIVENESS_PRIORITY", "anchor_bid_px": 0.97, "posted_shares": 12.0, "ts": now_s - 3.0, "fifo_rank1_verified": True},
            }
            with _isolated_harvester_env(tmp):
                h = _make_live_shape_harvester(tmp, open_orders=orders, active_positions={}, pending_entry_intents=intents)
                await h.check_resolutions_and_manage_positions()
                if not h._clob_open_orders_cache_path.exists():
                    self.fail("Awaiting M1 implementation: Scenario 1 empty-position harvester did not refresh CLOB open-orders cache")
                cached = json.loads(h._clob_open_orders_cache_path.read_text(encoding="utf-8"))
                fn = h._snapshot_ft_live_funnel(pend_map=intents, now_utc_iso="2026-11-19T04:00:00Z")
                snap = _run_offline_cc_probe(
                    tmp / "cc",
                    {
                        "pending_entry_intents": intents,
                        "ft_live_funnel": fn,
                        "_mock_clob_cache_age_sec": 2.0,
                        "_mock_open_orders": cached,
                    },
                )
                self.assertFalse(snap["clob_cache_stale"])
                self.assertTrue(snap["clob_orders_verified"])
                self.assertEqual(snap["harvester_funnel"]["fifo_rank1_slots"], 2)
                self.assertIn("D1_SAME_ORACLE_DOMINANCE_BOX", snap["harvester_funnel"]["per_sleeve_funnel"])
                orig_path_cls = acc_mod.Path
                acct = acc_mod.PAAAccountant(db=SimpleNamespace(), budget=SimpleNamespace(), data_dir=tmp / "cc" / "data" / "polymarket", autonomy_cfg=_load_autonomy_cfg())
                with patch.object(acc_mod, "Path", side_effect=lambda *p: h._clob_open_orders_cache_path if str(orig_path_cls(*p)).replace("\\", "/").endswith("/tmp/dominus_clob_open_orders_cache.json") else orig_path_cls(*p)):
                    m = acct._compute_riskless_live_and_quoting_metrics({"portfolio_nav_book_usd": 263.94, "live_by_sleeve": {}})
                self.assertEqual(m["working_maker_buy_orders_count"], 2)

    def test_t4_s02_live_googl_pltr_hit_price_b3_with_synth_split_and_stage_c(self) -> None:
        bo = _import_mod("src.polymarket_research.barrier_onetouch_svi_engine")
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        v8 = _import_mod("src.polymarket_research.v8_profit_maximization_engines")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_s = time.time()
        fee_spec = dmp.FeeScheduleSpec.from_market({"feesEnabled": True, "takerBaseFee": 1000, "feeType": "finance_prices_fees"})
        self.assertAlmostEqual(fee_spec.rate, 0.05, places=6)
        rows = [
            {"direction": "UP", "strike": 350.0, "market_id": "googl_350", "yes_token": "yg_350", "no_token": "ng_350", "ask_yes": 0.012, "ask_no": 0.990, "start_ts": now_s - 3600.0, "fee_rate": fee_spec.rate},
            {"direction": "UP", "strike": 360.0, "market_id": "googl_360", "yes_token": "yg_360", "no_token": "ng_360", "ask_yes": 0.060, "ask_no": 0.950, "start_ts": now_s - 3600.0, "fee_rate": fee_spec.rate},
        ]
        arbs = bo.detect_barrier_monotonicity_boxes(rows, fee_rate=fee_spec.rate, max_box_cost_net=0.990)
        self.assertEqual(len(arbs), 1)
        leg_a_tgt_v8 = _make_v8_book("yg_350", asks=[(0.012, 500.0)], bids=[(0.010, 500.0)], tick_size=0.01)
        leg_a_opp_v8 = _make_v8_book("ng_350", asks=[(0.990, 500.0)], bids=[(0.986, 500.0)], tick_size=0.01)
        leg_b_tgt_v8 = _make_v8_book("ng_360", asks=[(0.950, 500.0)], bids=[(0.940, 500.0)], tick_size=0.01)
        leg_b_opp_v8 = _make_v8_book("yg_360", asks=[(0.060, 500.0)], bids=[(0.045, 500.0)], tick_size=0.01)
        leg_a_tgt = _make_book("yg_350", market_id="googl_350", asks=[(0.012, 500.0)], bids=[(0.010, 500.0)], fee_rate_bps=400.0, now_ts=now_s)
        leg_a_opp = _make_book("ng_350", market_id="googl_350", asks=[(0.990, 500.0)], bids=[(0.986, 500.0)], fee_rate_bps=400.0, now_ts=now_s)
        leg_b_tgt = _make_book("ng_360", market_id="googl_360", asks=[(0.950, 500.0)], bids=[(0.940, 500.0)], fee_rate_bps=400.0, now_ts=now_s)
        plan = v8.upgrade_two_leg_box_with_synth_routing(
            box_id="googl_b3_350_360",
            leg_a_market_id="googl_350",
            leg_a_side="YES",
            leg_a_target_book=leg_a_tgt_v8,
            leg_a_opp_book=leg_a_opp_v8,
            leg_a_fee=fee_spec,
            leg_b_market_id="googl_360",
            leg_b_side="NO",
            leg_b_target_book=leg_b_tgt_v8,
            leg_b_opp_book=leg_b_opp_v8,
            leg_b_fee=fee_spec,
            shares=10.0,
            reconciled_nav_usd=263.94,
        )
        self.assertEqual(plan.leg_a_route.recommended_route, "SYNTH_SPLIT_SELL")
        self.assertGreater(1.0 - plan.routed_box_unit_cost, 0.0)
        states = (
            uav.StateSpec("BELOW_350", {"yg_350": 0.0, "ng_360": 1.0}, 0.25),
            uav.StateSpec("IN_350_360", {"yg_350": 1.0, "ng_360": 1.0}, 0.25),
            uav.StateSpec("GTE_360", {"yg_350": 1.0, "ng_360": 0.0}, 0.25),
            uav.StateSpec("VOID_50_50", {"yg_350": 0.5, "ng_360": 0.5}, 0.25, is_edge_or_void_state=True),
        )
        cand_struct = uav.CandidateStructure(
            candidate_id="b3_googl_proof",
            family="D",
            legs=(
                uav.ActionLeg(uav.ActionType.CTF_SPLIT, related_instrument_ids=("yg_350", "ng_350"), market_id="googl_350"),
                uav.ActionLeg(uav.ActionType.SELL_CLOB, "ng_350", market_id="googl_350"),
                uav.ActionLeg(uav.ActionType.BUY_CLOB, "ng_360", market_id="googl_360"),
            ),
            states=states,
            rule_verified=True,
        )
        proof = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s, enforce_min_marketable_notional=True)).verify_and_simulate(
            cand_struct, {"yg_350": leg_a_tgt, "ng_350": leg_a_opp, "ng_360": leg_b_tgt}
        )
        self.assertIn(proof.opportunity_class, (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B))
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            cand_d = _make_2leg_cand_dict(sleeve_source="B3_BARRIER_MONO_BOX", box_type="BARRIER_MONO", box_cost_net=plan.routed_box_unit_cost)
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand_d, _load_risk_cfg()["riskless_boxes"]))
        _assert_r0_sleeve_registered(self, "B3_BARRIER_MONO_BOX")

    def test_t4_s03_live_btc_eth_range_vs_above_v7_mbkt_7pct_fee_001_tick(self) -> None:
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        v8 = _import_mod("src.polymarket_research.v8_profit_maximization_engines")
        fee_spec = dmp.FeeScheduleSpec.from_market({"feeType": "crypto_fees_v2", "feesEnabled": True})
        self.assertAlmostEqual(fee_spec.rate, 0.01, places=6)
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        # 2-leg Range-vs-Above NO([84k, 86k)) + YES(>82k) (OTM leg via SYNTH_SPLIT_ROUTER, 0.01 tick)
        q_leg1 = uav.quantize_clob_fok_order(10.0, 0.94, side="BUY", explicit_tick_size=0.01)
        self.assertTrue(q_leg1["valid"])
        tgt_otm = _make_v8_book("y_gt_82k", asks=[(0.020, 500.0)], bids=[(0.018, 500.0)], tick_size=0.01)
        opp_otm = _make_v8_book("n_gt_82k", asks=[(0.982, 500.0)], bids=[(0.980, 500.0)], tick_size=0.01)
        rt = v8.evaluate_binary_synth_acquisition_route(market_id="btc_82", target_side="YES", target_book=tgt_otm, opp_book=opp_otm, fee_spec=fee_spec, shares=10.0)
        self.assertEqual(rt.recommended_route, "SYNTH_SPLIT_SELL")

        # Feed mutually-exclusive 2-leg Range-vs-Above CanonicalBinaryMarkets (atomic NegRisk cohort) into detect_m_bucket_interval_partition_arbs and Stage-C
        m_rng = _make_canonical_market(
            market_id="btc_rng",
            question=f"Will BTC be between $84,000 and $86,000 on {d5}?",
            group_item_title="$84,000-$86,000",
            description="Resolves based on Binance BTCUSDT 1m candle close closing price; upper bound strictly less than $86,000 [L, U).",
            neg_risk=True,
            neg_risk_market_id="nr_btc_s3",
            yes_token_id="yes_84_86s3",
            no_token_id="no_84_86s3",
            fee_rate_bps=700.0,
            end_ts=now_s + 86400.0,
        )
        m_gt86 = _make_canonical_market(
            market_id="btc_gt86",
            question=f"Will Bitcoin be greater than $86,000 on {d5}?",
            group_item_title=">$86,000",
            description="Resolves based on Binance BTCUSDT 1m candle close closing price.",
            neg_risk=True,
            neg_risk_market_id="nr_btc_s3",
            yes_token_id="yes_gt86s3",
            no_token_id="no_gt86s3",
            fee_rate_bps=700.0,
            end_ts=now_s + 86400.0,
        )
        books_2l = {
            "yes_84_86s3": _make_book("yes_84_86s3", market_id="btc_rng", asks=[(0.56, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "no_84_86s3": _make_book("no_84_86s3", market_id="btc_rng", asks=[(0.45, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "yes_gt86s3": _make_book("yes_gt86s3", market_id="btc_gt86", asks=[(0.56, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "no_gt86s3": _make_book("no_gt86s3", market_id="btc_gt86", asks=[(0.46, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # Non-atomic neg_risk=False (50_50) pairs must emit 0 CLASS_A/CLASS_B positive-payoff candidates
        m_rng_na = _make_canonical_market(
            market_id="btc_rng_na",
            question=f"Will BTC be between $84,000 and $86,000 on {d5}?",
            group_item_title="$84,000-$86,000",
            description="Resolves based on Binance BTCUSDT 1m candle close closing price; upper bound strictly less than $86,000 [L, U).",
            neg_risk=False,
            neg_risk_market_id="",
            yes_token_id="yes_84_86s3",
            no_token_id="no_84_86s3",
            fee_rate_bps=700.0,
            end_ts=now_s + 86400.0,
        )
        m_gt86_na = _make_canonical_market(
            market_id="btc_gt86_na",
            question=f"Will Bitcoin be greater than $86,000 on {d5}?",
            group_item_title=">$86,000",
            description="Resolves based on Binance BTCUSDT 1m candle close closing price.",
            neg_risk=False,
            neg_risk_market_id="",
            yes_token_id="yes_gt86s3",
            no_token_id="no_gt86s3",
            fee_rate_bps=700.0,
            end_ts=now_s + 86400.0,
        )
        self.assertEqual(m_rng_na.cancel_rule_tag, "50_50")
        self.assertEqual(m_gt86_na.cancel_rule_tag, "50_50")
        det_na = v7m.detect_m_bucket_interval_partition_arbs([m_rng_na, m_gt86_na], books_2l, verifier=ver, now_ts=now_s)
        self.assertEqual(
            [
                r for r in det_na
                if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
                and r.proof.min_state_net_payoff_usd > 0.0
            ],
            [],
        )

        saw_atomic_negrisk_solve = False
        with patch.object(v7m, "solve_marginal_polytope_arb", wraps=v7m.solve_marginal_polytope_arb) as spy_solve:
            det_res = v7m.detect_m_bucket_interval_partition_arbs([m_rng, m_gt86], books_2l, verifier=ver, now_ts=now_s)
            for call in spy_solve.call_args_list:
                poly_mkts = call.kwargs.get("markets")
                if poly_mkts is None and len(call.args) >= 2:
                    poly_mkts = call.args[1]
                if poly_mkts is not None:
                    self.assertTrue(
                        all(pm.is_negrisk and pm.negrisk_group_id == "nr_btc_s3" for pm in poly_mkts),
                        f"Expected atomic NegRisk cohort 'nr_btc_s3', got {[(pm.market_id, pm.is_negrisk, pm.negrisk_group_id) for pm in poly_mkts]}",
                    )
                    if len(poly_mkts) > 0 and all(pm.is_negrisk and pm.negrisk_group_id == "nr_btc_s3" for pm in poly_mkts):
                        saw_atomic_negrisk_solve = True
        det_2l = [
            r for r in det_res
            if len(r.candidate.legs) <= 2
            and r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and r.proof.min_state_net_payoff_usd > 0.0
        ]
        if det_2l:
            self.assertTrue(
                saw_atomic_negrisk_solve,
                "Expected solve_marginal_polytope_arb to be invoked with atomic NegRisk cohort 'nr_btc_s3'",
            )

        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            rb = _load_risk_cfg()["riskless_boxes"]
            cand_d = _make_2leg_cand_dict(sleeve_source="V7_MBKT_INTERVAL_PARTITION", box_type="LADDER_MONO", market_id_a="btc_rng", market_id_b="btc_gt86", token_a="no_84_86s3", token_b="no_gt86s3")
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, cand_d, rb))
            self.assertTrue(st_c.is_verified_full_throttle_2leg_box(cand_d))
            for r in det_2l:
                c_det = _make_2leg_cand_dict(
                    sleeve_source="V7_MBKT_INTERVAL_PARTITION",
                    box_type="LADDER_MONO",
                    min_state_net_payoff_usd=r.proof.min_state_net_payoff_usd,
                    opportunity_class=str(getattr(r.proof.opportunity_class, "value", r.proof.opportunity_class)),
                )
                self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, c_det, rb))

        pending_m2: List[str] = []
        if not det_2l:
            pending_m2.append("detect_m_bucket_interval_partition_arbs did not yet emit 2-leg Range-vs-Above candidate")
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("V7_MBKT_INTERVAL_PARTITION"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t4_s04_weather_high_low_11_bucket_negrisk_corridor_metar(self) -> None:
        dls = _import_mod("src.polymarket_research.detectors_logical_and_specialized")
        dmp = _import_mod("src.polymarket_research.detectors_microstructure_and_portfolio")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        fee_spec = dmp.FeeScheduleSpec.from_market({"feeType": "weather_fees", "feesEnabled": True})
        self.assertAlmostEqual(fee_spec.rate, 0.01, places=6)
        now_s = time.time()
        d5 = _dyn_date_label(now_s, 5)
        markets = []
        books = {}
        # 6 High buckets (46-47..56-57) + 5 Low buckets (46-47..54-55) = 11 NegRisk markets
        for idx in range(6):
            lo = 46 + 2 * idx
            hi = lo + 1
            m = _make_canonical_market(
                market_id=f"wxh_{idx}",
                question=f"Highest temperature in NYC on {d5}: {lo}-{hi}°F?",
                group_item_title=f"{lo}-{hi}°F",
                description="Official KLGA METAR T-group settlement.",
                resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
                neg_risk=True,
                neg_risk_market_id="nr_nyc_high",
                yes_token_id=f"y_wxh_{idx}",
                no_token_id=f"n_wxh_{idx}",
                end_ts=now_s + 86400.0,
                tags=("weather",),
            )
            markets.append(m)
            no_px = 0.44 if idx == 0 else 0.85
            books[m.yes_token_id] = _make_book(m.yes_token_id, market_id=m.market_id, asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
            books[m.no_token_id] = _make_book(m.no_token_id, market_id=m.market_id, asks=[(no_px, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
        for idx in range(5):
            lo = 46 + 2 * idx
            hi = lo + 1
            m = _make_canonical_market(
                market_id=f"wxl_{idx}",
                question=f"Lowest temperature in NYC on {d5}: {lo}-{hi}°F?",
                group_item_title=f"{lo}-{hi}°F",
                description="Official KLGA METAR T-group settlement.",
                resolution_source="https://aviationweather.gov/data/metar/?id=KLGA",
                neg_risk=True,
                neg_risk_market_id="nr_nyc_low",
                yes_token_id=f"y_wxl_{idx}",
                no_token_id=f"n_wxl_{idx}",
                end_ts=now_s + 86400.0,
                tags=("weather",),
            )
            markets.append(m)
            no_px = 0.45 if idx == 4 else 0.85
            books[m.yes_token_id] = _make_book(m.yes_token_id, market_id=m.market_id, asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
            books[m.no_token_id] = _make_book(m.no_token_id, market_id=m.market_id, asks=[(no_px, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
        # Also include D-001 KMIA market (with liquid books) to ensure it is quarantined
        markets.append(_make_canonical_market(market_id="6707503", question=f"Highest temperature in Miami on {d5}: 74-75°F?", resolution_source="https://aviationweather.gov/data/metar/?id=KMIA", yes_token_id="ykmia", no_token_id="nkmia", end_ts=now_s + 86400.0))
        books["ykmia"] = _make_book("ykmia", market_id="6707503", asks=[(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
        books["nkmia"] = _make_book("nkmia", market_id="6707503", asks=[(0.40, 50.0)], fee_rate_bps=500.0, now_ts=now_s)
        opps, _ = dls.detect_family_h_weather_measurable(markets, books)
        self.assertFalse(
            any(
                (
                    "6707503" in set(getattr(o, "market_ids", ()) or ())
                    or any(getattr(lg, "market_id", "") == "6707503" for lg in getattr(o.structure, "legs", ()))
                    or "6707503" in str(o.structure.candidate_id)
                )
                for o in opps
            ),
            "D-001 KMIA market 6707503 leaked into Family H Weather opportunities",
        )
        nr_hl = [
            o for o in opps
            if len(o.structure.legs) == 2
            and o.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and o.proof.min_state_net_payoff_usd > 0
        ]
        pending_m2: List[str] = []
        if not nr_hl:
            pending_m2.append("11-bucket NegRisk High/Low corridor not yet emitted by Family H.3")
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t4_s05_aaa_gasoline_week_vs_month_r0_vs_blocked_r1_gas1(self) -> None:
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_s = time.time()
        proof = _make_two_market_implication_proof(relation="A_IMPLIES_B", ask_a_no=0.45, ask_b_yes=0.46, fee_bps=400.0, cancel_rule_a="50_50", cancel_rule_b="50_50")
        self.assertGreater(proof.min_state_net_payoff_usd, 0.0)
        mkts_wm, books_wm = _make_aaa_gas_markets(now_s, week_strike=3.75, month_strike=3.75, ask_week_no=0.45, ask_month_yes=0.46)
        admitted_wm, _ = _run_gas_r0_detector_probe(mkts_wm, books_wm, now_s)
        self.assertTrue(admitted_wm)
        mkts_cs, books_cs = _make_aaa_gas_markets(now_s, week_strike=3.80, month_strike=3.75, ask_week_no=0.45, ask_month_yes=0.46)
        admitted_cs, _ = _run_gas_r0_detector_probe(mkts_cs, books_cs, now_s)
        with tempfile.TemporaryDirectory() as td:
            h = _make_live_shape_harvester(Path(td))
            rb = _load_risk_cfg()["riskless_boxes"]
            r0_cand = _make_2leg_cand_dict(sleeve_source="GAS_CROSS_HORIZON_AND_LADDER_R0", box_type="LADDER_MONO")
            r1_cand = _make_2leg_cand_dict(sleeve_source="GAS1_AAA_GASOLINE_LOCK", box_type="SINGLE_LEG_LOCK", leg_count=1)
            self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, r0_cand, rb))
            self.assertIsNotNone(st_c.check_strict_pure_riskless_candidate_gate(h, r1_cand, rb))
            for item in (*admitted_wm, *admitted_cs):
                cls_s, pay = _extract_opp_class_and_payoff(item)
                c_det = _make_2leg_cand_dict(
                    sleeve_source="GAS_CROSS_HORIZON_AND_LADDER_R0",
                    box_type="LADDER_MONO",
                    min_state_net_payoff_usd=pay,
                    opportunity_class=cls_s,
                )
                self.assertIsNone(st_c.check_strict_pure_riskless_candidate_gate(h, c_det, rb))
        pending_m2: List[str] = []
        if not admitted_cs:
            pending_m2.append("GAS_CROSS_HORIZON_AND_LADDER_R0 detector did not yet emit AAA cross-strike Week-vs-Month R0 box")
        pending_m2.extend(_collect_r0_sleeve_registration_gaps("GAS_CROSS_HORIZON_AND_LADDER_R0"))
        if pending_m2:
            self.fail("Awaiting M2 implementation: " + "; ".join(pending_m2))

    def test_t4_s06_frechet_conjunction_2leg_projection_with_void_and_d007(self) -> None:
        v7m = _import_mod("src.polymarket_research.v7_models_frechet_and_ladders")
        uav = _import_mod("src.polymarket_research.universal_arb_verifier")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        now_s = time.time()
        m_a = _make_canonical_market(market_id="8801a", question="Fed cuts >=25bp in Dec?", resolution_source="https://www.federalreserve.gov", yes_token_id="y8801a", no_token_id="n8801a", end_ts=now_s + 86400.0, tags=("economics",))
        m_b = _make_canonical_market(market_id="8801b", question="CPI <= 2.5% in Nov?", resolution_source="https://www.federalreserve.gov", yes_token_id="y8801b", no_token_id="n8801b", end_ts=now_s + 86400.0, tags=("economics",))
        m_ab = _make_canonical_market(market_id="8801ab", question="Fed cuts >=25bp AND CPI <= 2.5%?", resolution_source="https://www.federalreserve.gov", yes_token_id="y8801ab", no_token_id="n8801ab", end_ts=now_s + 86400.0, tags=("economics",))
        books = {
            "y8801a": _make_book("y8801a", market_id="8801a", asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n8801a": _make_book("n8801a", market_id="8801a", asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "y8801b": _make_book("y8801b", market_id="8801b", asks=[(0.55, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n8801b": _make_book("n8801b", market_id="8801b", asks=[(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "y8801ab": _make_book("y8801ab", market_id="8801ab", asks=[(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n8801ab": _make_book("n8801ab", market_id="8801ab", asks=[(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        spec = v7m.FrechetTripleSpec(spec_id="macro_s06", relation_kind="CONJUNCTION", market_a=m_a, market_b=m_b, market_joint=m_ab, same_event_atomic_void=True)
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        res = v7m.detect_frechet_hoeffding_polytopes([spec], books, verifier=ver)
        valid_2l = [r for r in res if len(r.candidate.legs) <= 2 and r.proof.min_state_net_payoff_usd > 0]
        self.assertTrue(valid_2l)
        self.assertFalse(valid_2l[0].proof.d007_sub500_multileg_quarantine)
        cand_d = _make_2leg_cand_dict(sleeve_source="V7_FRECHET_POLYTOPE_ARB", box_type="MACRO_DOMINANCE")
        self.assertTrue(st_c.is_verified_full_throttle_2leg_box(cand_d))
        _assert_r0_sleeve_registered(self, "V7_FRECHET_POLYTOPE_ARB")

    def test_t4_s07_full_governance_and_predeploy_acceptance_pipeline(self) -> None:
        perm = _import_mod("src.paa_os.permissions")
        dep = _import_mod("scripts.deploy_polymarket_live")
        st_c = _import_mod("src.polymarket_research.stage_c_zero_loss_velocity")
        cfg = _load_risk_cfg()
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        self.assertTrue(cfg["riskless_boxes"]["strict_pure_riskless_mode"])
        digests = _get_cached_manifest_digests()
        self.assertGreaterEqual(len(digests), 350)
        self.assertIn("polymarket-cross-venue-shadow.service", dep.PROTECTED_UPTIME_UNITS)
        self.assertFalse(dep.should_restart_cross_venue_shadow(cv_changed=False, cv_is_active=True, unit_exists=True))
        rel = "tests/test_e2e_dominus_r0_acceptance.py"
        plus_lines = "\n".join(f"+{ln}" for ln in Path(__file__).read_text(encoding="utf-8").splitlines())
        with tempfile.TemporaryDirectory() as td:
            ok, violations = perm.PermissionGate(approvals_dir=Path(td)).inspect_candidate_diff([rel], f"+++ b/{rel}\n{plus_lines}\n")
            self.assertTrue(ok, violations)
        paused = {str(s).upper() for s in cfg["riskless_boxes"].get("paused_riskless_sleeves") or []}
        if bool(cfg["riskless_boxes"].get("enable_guarded_r1_canaries_live", False)):
            self.assertLessEqual(float(cfg["riskless_boxes"].get("s2_max_candle_nav_pct", 1.0)), 0.05)
            self.assertLessEqual(float(cfg["riskless_boxes"].get("r1_max_nav_pct", 1.0)), 0.05)
            self.assertIn("GAS1_AAA_GASOLINE_LOCK", paused)
            self.assertIn("W_SOLAR1_POST_2351_LOCK", paused)
            self.assertIn("W1_SOLAR_PEAK_LOCK", st_c.PURE_RISKLESS_BLOCKED_SLEEVES)
        elif cfg["riskless_boxes"].get("enable_s2_twap_lock_live") is not False or not (st_c.GUARDED_R1_CANARY_SLEEVES <= paused):
            self.fail("Awaiting M1 implementation: Governance pipeline still sees unpaused R1/S2 sleeves in live config")


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main(verbosity=2)
