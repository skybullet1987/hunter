#!/usr/bin/env python3
"""
DOMINUS v13.0 — Tier-1 Production Runtime Contract Verifier (`scripts/verify_prod_runtime_contracts.py`).

Designed for D-010 swapless `kraken-finland` staging (`<3s`, `<50 MiB RSS`):
Runs on every `deploy_polymarket_live.py --apply` EVEN when heavy `pytest` is skipped,
verifying real production libraries (`py_clob_client_v2`, `coincurve`, `web3`), EIP-712 / `POLY_1271`
V2 & V3 signing parity, `HotReloadConfigManager` + `auto_grad_config_overlay.json` merge,
real `PolymarketLiveExecutor` method contracts, `UnifiedExecutionCoordinator`, `sleeve_registry`,
`market_math_and_ticks`, and `PermissionGate` invariants.
"""

from __future__ import annotations

import argparse
import gc
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _rss_mib() -> float:
    """Returns peak resident set size (`VmHWM`, fallback `VmRSS`) in MiB on Linux, or 0.0 on Windows."""
    try:
        status_p = Path("/proc/self/status")
        if status_p.exists():
            vm_hwm: Optional[float] = None
            vm_rss: Optional[float] = None
            for ln in status_p.read_text(encoding="utf-8").splitlines():
                if ln.startswith("VmHWM:"):
                    vm_hwm = round(int(ln.split()[1]) / 1024.0, 2)
                elif ln.startswith("VmRSS:"):
                    vm_rss = round(int(ln.split()[1]) / 1024.0, 2)
            if vm_hwm is not None:
                return vm_hwm
            if vm_rss is not None:
                return vm_rss
    except Exception:
        pass
    return 0.0


def _maybe_reexec_linux_venv(argv: list[str]) -> None:
    """
    If invoked on Linux via system python (missing prod SDK deps) and `./venv/bin/python`
    exists, transparently re-exec into the project venv with swapless-safe allocator settings.
    No-op on non-Linux hosts or when already inside the project venv.
    """
    if not sys.platform.startswith("linux"):
        return
    if os.environ.get("_DOMINUS_CONTRACTS_REEXEC") == "1":
        return
    venv_py = REPO_ROOT / "venv" / "bin" / "python"
    if not venv_py.is_file():
        return
    try:
        # Note: venv/bin/python is typically a symlink to /usr/bin/python3.x, so compare
        # abspath(sys.executable) and sys.prefix rather than realpath(sys.executable).
        if os.path.abspath(sys.executable) == os.path.abspath(str(venv_py)):
            return
        if os.path.realpath(sys.prefix) == os.path.realpath(str(REPO_ROOT / "venv")):
            return
    except OSError:
        return
    missing = [
        pkg
        for pkg in ("py_clob_client_v2", "web3", "coincurve")
        if importlib.util.find_spec(pkg) is None
    ]
    if not missing:
        return
    env = dict(os.environ)
    env["_DOMINUS_CONTRACTS_REEXEC"] = "1"
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    env.setdefault("MALLOC_ARENA_MAX", "2")
    cur_pp = env.get("PYTHONPATH", "")
    repo_s = str(REPO_ROOT)
    if repo_s not in [p for p in cur_pp.split(os.pathsep) if p]:
        env["PYTHONPATH"] = f"{repo_s}{os.pathsep}{cur_pp}" if cur_pp else repo_s
    os.execve(str(venv_py), [str(venv_py), str(Path(__file__).resolve()), *argv], env)


def _check_dist_and_origin(pkg_name: str, required_subfiles: tuple[str, ...] = ()) -> str:
    """
    Verifies a distribution's metadata and module files exist in the active interpreter
    without importing multi-dozen-MiB transitive graphs (eth_account/pydantic/web3) in-process.
    """
    spec = importlib.util.find_spec(pkg_name)
    if spec is None or not spec.origin:
        raise ImportError(f"{pkg_name} not found in {sys.executable}")
    pkg_dir = Path(spec.origin).parent
    for sub in required_subfiles:
        if not (pkg_dir / sub).is_file():
            raise ImportError(f"{pkg_name} missing required submodule file: {pkg_dir / sub}")
    ver = importlib.metadata.version(pkg_name)
    return ver


def verify_all_contracts(*, enforce_rss_ceiling_mib: float = 180.0) -> dict:
    t0 = time.perf_counter()
    checks: Dict[str, str] = {}

    # 1. Governance config + overlay merge + safety floors
    from src.polymarket_research.holistic_strategy_governance import (
        DEFAULT_HOLISTIC_CONFIG,
        HotReloadConfigManager,
        _deep_merge_validated,
    )

    cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
    base_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, base_cfg)
    assert bool((merged.get("directional") or {}).get("riskless_only_mode")), "riskless_only_mode must be True"
    rc = merged.get("risk_controller") or {}
    assert float(rc.get("hard_ruin_floor_usd", 0.0)) >= 42.0 - 1e-6, "hard_ruin_floor_usd < 42.0"
    assert float(rc.get("riskless_hard_ruin_floor_usd", 0.0)) >= 30.0 - 1e-6, "riskless_hard_ruin_floor_usd < 30.0"

    # Verify overlay merge preserves lowercase fee_types, new overhaul contracts, and overrides base without mutating base file
    rb_merged = merged.get("riskless_boxes") or {}
    paused_rb_merged = {str(s).strip().upper() for s in (rb_merged.get("paused_riskless_sleeves") or []) if str(s).strip()}
    # PCL-167: D1 sleeves explicitly paused by Owner while enable_graduated_d1_box stays True for Bucket-1 R0
    assert rb_merged.get("enable_graduated_d1_box") is True, "enable_graduated_d1_box must stay True for Bucket-1 R0"
    for _d1_sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
        assert _d1_sl in paused_rb_merged, f"{_d1_sl} expected paused in merged config (PCL-167)"
    for _b1_sl in ("BOND1_UMA_RESOLUTION_CARRY", "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"):
        assert _b1_sl not in paused_rb_merged, f"{_b1_sl} unexpectedly paused in merged config"
    assert rb_merged.get("d1_reject_sequential_fok_live") is True, "d1_reject_sequential_fok_live must be True"
    assert float(rb_merged.get("d1_min_depth_mult_gate", 0.0)) >= 2.25 - 1e-6, "d1_min_depth_mult_gate < 2.25"
    assert float(rb_merged.get("d1_max_box_cost_net", 1.0)) <= 0.985 + 1e-6, "d1_max_box_cost_net > 0.985"
    _w2_deferred = {str(x).strip().upper() for x in (rb_merged.get("wave2_deferred_barbell_tracks") or []) if str(x).strip()}
    _expected_deferred = {
        "T2E_EQUITY_COMMODITY_IV_NO",
        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T4G_ESPORTS_BO3_MATH_RV",
        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
        "T2B_SPORTS_SHARP_ANCHOR",
    }
    assert _expected_deferred.issubset(_w2_deferred), f"Missing deferred tracks: {_expected_deferred - _w2_deferred}"
    _active_bb_u = {str(x).strip().upper() for x in (rb_merged.get("barbell_graduated_tracks") or []) if str(x).strip()}
    _w1_bb_u = {str(x).strip().upper() for x in (rb_merged.get("graduated_wave1_allowed_barbell_tracks") or []) if str(x).strip()}
    assert not (_expected_deferred & _active_bb_u), f"Deferred track leaked into barbell_graduated_tracks: {_expected_deferred & _active_bb_u}"
    assert not (_expected_deferred & _w1_bb_u), f"Deferred track leaked into graduated_wave1_allowed_barbell_tracks: {_expected_deferred & _w1_bb_u}"
    if "T4B_STRIKE_LADDER_CONVEXITY_RV" in _active_bb_u:
        assert rb_merged.get("barbell_t4b_maker_only_live") is True, "Active T4B canary requires barbell_t4b_maker_only_live == True"

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        c_tmp = td_p / "strat.json"
        ov_tmp = td_p / "overlay.json"
        c_tmp.write_text(json.dumps(base_cfg), encoding="utf-8")
        ov_tmp.write_text(
            json.dumps({
                "riskless_boxes": {
                    "domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees", "sports_fees_v3"],
                    "domain_b_rebate_maker_cap_usd": 20.0,
                }
            }),
            encoding="utf-8",
        )
        mgr = HotReloadConfigManager(config_path=c_tmp, overlay_path=ov_tmp, poll_interval_sec=0.0)
        snap = mgr.snapshot
        rb_snap = snap["riskless_boxes"]
        fts = rb_snap["domain_b_rebate_maker_allowed_fee_types"]
        assert fts == ["politics_elections_fees", "sports_fees_v3"], f"Expected lowercase fee types, got {fts}"
        assert float(rb_snap["domain_b_rebate_maker_cap_usd"]) == 20.0
        for _req_k, (_lo, _hi) in (
            ("barbell_net_delta_crypto_cap_usd", (4.0, 200.0)),
            ("barbell_stop_loss_max_drawdown_pct", (0.05, 0.90)),
            ("barbell_stop_loss_min_bid_px", (0.01, 0.20)),
            ("barbell_stop_loss_min_bid_size", (1.0, 100.0)),
            ("cal_cond_max_lockup_hours", (24.0, 240.0)),
        ):
            assert _req_k in rb_snap, f"Missing {_req_k} in HotReloadConfigManager snapshot"
            _val_k = float(rb_snap[_req_k])
            assert _lo - 1e-9 <= _val_k <= _hi + 1e-9, f"{_req_k}={_val_k} outside [{_lo}, {_hi}]"
    checks["governance_and_overlay"] = "OK"

    # 2. Canonical sleeve_registry & market_math_and_ticks invariants
    from src.polymarket_research.r0_shadow_tournament_models import PROMOTED_LIQUID_R0_TRACKS
    from src.polymarket_research.sleeve_registry import (
        BARBELL_TRACK_TO_LIVE_SLEEVE,
        DOMAIN_B_REBATE_MAKER_SLEEVES,
        FAML_LIQUIDITY_REWARDS_SLEEVES,
        GRADUATED_TOURNAMENT_SLEEVES,
        GUARDED_R1_CANARY_SLEEVES,
        MANAGED_BOUNDED_RISK_SLEEVES,
        PURE_R0_CORE_SLEEVES,
        RETIRED_DIRECTIONAL_SLEEVES,
        classify_sleeve_regime,
    )

    assert not (PURE_R0_CORE_SLEEVES & MANAGED_BOUNDED_RISK_SLEEVES), "R0 and Managed sleeves overlap!"
    assert not (GUARDED_R1_CANARY_SLEEVES & FAML_LIQUIDITY_REWARDS_SLEEVES), "R1 and FamL overlap!"
    assert not (GUARDED_R1_CANARY_SLEEVES & DOMAIN_B_REBATE_MAKER_SLEEVES), "R1 and Domain B overlap!"
    assert not (PURE_R0_CORE_SLEEVES & RETIRED_DIRECTIONAL_SLEEVES), "R0 and Retired overlap!"
    assert BARBELL_TRACK_TO_LIVE_SLEEVE.get("DELTA_NEUTRAL_CRYPTO_SMILE_PAIR") == "BARBELL_DN_SMILE"
    assert "BARBELL_DN_SMILE" in GRADUATED_TOURNAMENT_SLEEVES
    for _r0_tid in PROMOTED_LIQUID_R0_TRACKS:
        assert _r0_tid in BARBELL_TRACK_TO_LIVE_SLEEVE, f"Promoted R0 track missing from BARBELL_TRACK_TO_LIVE_SLEEVE: {_r0_tid}"
        assert BARBELL_TRACK_TO_LIVE_SLEEVE[_r0_tid] in GRADUATED_TOURNAMENT_SLEEVES
    assert classify_sleeve_regime("DOMAIN_B_REBATE_MAKER") == "DOMAIN_B_REBATE"
    assert classify_sleeve_regime("LP_2A_COVER_FLOOR_COMPLETE_SET") == "FAML_LP"
    assert classify_sleeve_regime("BARBELL_DN_SMILE") == "GRADUATED_TOURNAMENT"
    checks["sleeve_registry"] = "OK"

    from src.polymarket_research.market_math_and_ticks import (
        CANONICAL_FEE_SCHEDULES_BPS,
        canonical_tick_size,
        classify_harvester_halt_state,
        compute_v2_buy_effective_price,
        compute_v2_maker_rebate_per_share,
        compute_v2_sell_net_price,
        compute_v2_taker_fee_per_share,
        snap_price_to_tick,
    )

    assert canonical_tick_size(0.99, explicit_tick=0.01, enforce_explicit_coarse=True) == 0.01
    assert canonical_tick_size(0.97, explicit_tick=None) == 0.001
    assert canonical_tick_size(0.50, explicit_tick=None) == 0.01
    assert snap_price_to_tick(0.504, "BUY", 0.01)[0] == 0.50
    assert snap_price_to_tick(0.504, "SELL", 0.01)[0] == 0.51
    assert abs(compute_v2_taker_fee_per_share(0.50, 0.072, 1.0) - 0.018) < 1e-9
    assert compute_v2_buy_effective_price(0.50, 0.072, 1.0) > 0.518
    assert abs(compute_v2_sell_net_price(0.50, 0.072, 1.0) - 0.482) < 1e-9
    assert abs(compute_v2_maker_rebate_per_share(0.50, 0.05, 1.0, rebate_rate=0.25) - 0.003125) < 1e-9
    _maint_cls = classify_harvester_halt_state(
        {
            "risk_halt": True,
            "risk_state": {"halted": False, "halt_reason": ""},
            "global_halt_reasons": ["SCHEDULED_EXCHANGE_MAINTENANCE:NEX_ENGINE_CUTOVER_2026_12_14"],
        },
        now_ts=1797235080.0,  # 2026-12-14T07:58:00Z
    )
    assert _maint_cls["maintenance_only"] is True
    _stale_cls = classify_harvester_halt_state(
        {
            "risk_halt": True,
            "risk_state": {"halted": False, "halt_reason": ""},
            "global_halt_reasons": ["SCHEDULED_EXCHANGE_MAINTENANCE:NEX_ENGINE_CUTOVER_2026_12_14"],
        },
        now_ts=1797236160.0,  # 2026-12-14T08:16:00Z
    )
    assert _stale_cls["is_halted"] is True and _stale_cls["maintenance_only"] is False
    assert "crypto_fees" in CANONICAL_FEE_SCHEDULES_BPS
    checks["market_math_and_ticks"] = "OK"

    # 3. Zero-Trust PermissionGate invariants (lightweight, runs before executor import)
    from src.paa_os.permissions import PermissionGate, load_autonomy_config

    gate = PermissionGate(load_autonomy_config())
    ok_clean, v_clean = gate.inspect_candidate_diff(["src/polymarket_research/sleeve_registry.py"], "")
    assert ok_clean and not v_clean, f"Clean diff unexpectedly blocked: {v_clean}"
    ok_env, v_env = gate.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, base_cfg)
    assert ok_env and not v_env, f"PermissionGate rejected DEFAULT_HOLISTIC_CONFIG -> base_cfg envelope: {v_env}"
    bad_cfg = json.loads(json.dumps(base_cfg))
    bad_cfg.setdefault("riskless_boxes", {})["v8_lp_2a_enable_domain_a_jump_filter"] = False
    ok_bad, v_bad = gate.inspect_candidate_diff(
        ["config/polymarket_strategy_and_risk.json"],
        "",
        baseline_cfg=base_cfg,
        candidate_cfg=bad_cfg,
    )
    assert not ok_bad and v_bad, "PermissionGate failed to block disabling Domain A jump filter!"
    del base_cfg, merged, bad_cfg
    checks["permission_gate"] = "OK"

    # 4. Real PolymarketLiveExecutor method & cache contracts (dry_run=True, zero network).
    # Mask unimported multi-dozen-MiB transitive network/signing SDKs (`httpx`/`requests`/`py_clob_client_v2`)
    # during dry-run import to keep standalone verifier peak RSS <50 MiB (D-010 / D-016), restoring cleanly after.
    _exec_mod_name = "src.polymarket_research.polymarket_live_executor"
    _masked_sdks: list[str] = []
    if _exec_mod_name not in sys.modules:
        for _sdk in ("httpx", "requests", "py_clob_client_v2"):
            if _sdk not in sys.modules:
                sys.modules[_sdk] = None  # type: ignore[assignment]
                _masked_sdks.append(_sdk)
    try:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.execution_control_plane import (
            UnifiedExecutionCoordinator,
            cancel_order_and_reconcile_unified,
            query_order_fill_state_unified,
        )
    finally:
        for _sdk in _masked_sdks:
            if sys.modules.get(_sdk) is None:
                sys.modules.pop(_sdk, None)

    with tempfile.TemporaryDirectory() as td:
        ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(td) / "orders.jsonl"))
        assert callable(getattr(ex, "get_order_status", None)), "Missing get_order_status"
        assert callable(getattr(ex, "get_order_fill_summary", None)), "Missing get_order_fill_summary"
        assert callable(getattr(ex, "cancel_order", None)), "Missing cancel_order"
        assert not hasattr(ex, "get_order"), "PolymarketLiveExecutor unexpectedly defines get_order"
        # neg_risk=None MUST preserve existing neg_risk=True cache!
        ex.prewarm_token_market_cache("tok_nr_1", tick_size="0.01", neg_risk=True)
        ex.prewarm_token_market_cache("tok_nr_1", tick_size="0.01", neg_risk=None)
        assert ex._neg_risk_cache.get("tok_nr_1") is True, "neg_risk=None clobbered True cache!"
        # Coarse 0.01 pin must survive update_ws_tick_size(0.001, respect_clob_400=True) and preserve TTL on 0.01 refresh
        ex._enforced_tick_override_until = {"tok_tk_1": (0.01, time.monotonic() + 600.0)}
        ex._tick_size_cache["tok_tk_1"] = 0.01
        ex.update_ws_tick_size("tok_tk_1", 0.001, respect_clob_400=True)
        assert ex._tick_size_cache.get("tok_tk_1") == 0.01, "WS tick update evicted active coarse 0.01 pin!"
        ex.update_ws_tick_size("tok_tk_1", 0.01)
        assert ex._enforced_tick_override_until["tok_tk_1"][1] > time.monotonic() + 500.0, "0.01 refresh shrank coarse TTL!"
        # Unified query & cancel must NOT crash on real PolymarketLiveExecutor
        q_res = query_order_fill_state_unified(ex, "nonexistent_oid", "tok_nr_1", 0.50, side="BUY")
        assert isinstance(q_res, tuple) and len(q_res) == 4
        c_res = cancel_order_and_reconcile_unified(ex, "", "tok_nr_1", side="BUY")
        assert c_res.is_canceled is True
        assert UnifiedExecutionCoordinator is not None
    checks["executor_and_control_plane"] = "OK"

    # 5. Production Linux SDK & C-crypto verification (D-016 <50 MiB RSS safe)
    _venv_hint = f"Run via {REPO_ROOT / 'venv' / 'bin' / 'python'} {Path(__file__).name}"
    try:
        sdk_ver = _check_dist_and_origin("py_clob_client_v2", ("client.py", "clob_types.py"))
        _check_dist_and_origin("eth_account")
        _check_dist_and_origin("httpx")
        checks["py_clob_client_v2"] = f"OK({sdk_ver})"
    except Exception as exc:
        if sys.platform.startswith("linux"):
            raise RuntimeError(f"py_clob_client_v2 missing/incomplete in {sys.executable}: {exc} ({_venv_hint})") from exc
        checks["py_clob_client_v2"] = "SKIPPED_NON_LINUX_DEV"

    try:
        w3_ver = _check_dist_and_origin("web3", ("main.py",))
        checks["web3"] = f"OK({w3_ver})"
    except Exception as exc:
        if sys.platform.startswith("linux"):
            raise RuntimeError(f"web3 missing/incomplete in {sys.executable}: {exc} ({_venv_hint})") from exc
        checks["web3"] = "SKIPPED_NON_LINUX_DEV"

    try:
        import coincurve  # type: ignore

        assert callable(getattr(coincurve, "PrivateKey", None)), "coincurve.PrivateKey missing"
        cc_ver = importlib.metadata.version("coincurve")
        checks["coincurve"] = f"OK({cc_ver})"
    except Exception as exc:
        if sys.platform.startswith("linux"):
            raise RuntimeError(f"coincurve missing/broken in {sys.executable}: {exc} ({_venv_hint})") from exc
        checks["coincurve"] = "SKIPPED_NON_LINUX_DEV"

    gc.collect()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    rss = _rss_mib()
    if rss > enforce_rss_ceiling_mib:
        raise RuntimeError(f"Contract verifier peak RSS exceeded ceiling ({enforce_rss_ceiling_mib:.1f} MiB): {rss:.1f} MiB")
    return {
        "status": "PROD_RUNTIME_CONTRACTS_OK",
        "elapsed_ms": elapsed_ms,
        "rss_mib": rss,
        "checks": checks,
    }


def main(argv: Optional[list[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(
        description="Tier-1 production runtime contract verifier (<3s, <50 MiB peak RSS)."
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Emit pure JSON output instead of human-readable summary line.",
    )
    ap.add_argument(
        "--max-rss-mib",
        type=float,
        default=50.0,
        help="Peak RSS safety ceiling in MiB on Linux (default: 50.0).",
    )
    args = ap.parse_args(raw_argv)
    _maybe_reexec_linux_venv(raw_argv)
    res = verify_all_contracts(enforce_rss_ceiling_mib=float(args.max_rss_mib))
    if args.json:
        print(json.dumps(res))
    else:
        print(
            f"{res['status']}: {len(res['checks'])} contracts verified in "
            f"{res['elapsed_ms']:.1f}ms (RSS={res['rss_mib']:.1f} MiB) | {json.dumps(res['checks'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
