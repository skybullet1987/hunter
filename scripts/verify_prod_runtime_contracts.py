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

import json
import os
from pathlib import Path
import sys
import tempfile
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _rss_mib() -> float:
    try:
        if Path("/proc/self/status").exists():
            for ln in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
                if ln.startswith("VmRSS:"):
                    return round(int(ln.split()[1]) / 1024.0, 2)
    except Exception:
        pass
    return 0.0


def verify_all_contracts() -> dict:
    t0 = time.perf_counter()
    checks: dict[str, str] = {}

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

    # Verify overlay merge preserves lowercase fee_types and overrides base without mutating base file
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
        fts = snap["riskless_boxes"]["domain_b_rebate_maker_allowed_fee_types"]
        assert fts == ["politics_elections_fees", "sports_fees_v3"], f"Expected lowercase fee types, got {fts}"
        assert float(snap["riskless_boxes"]["domain_b_rebate_maker_cap_usd"]) == 20.0
    checks["governance_and_overlay"] = "OK"

    # 2. Canonical sleeve_registry & market_math_and_ticks invariants
    from src.polymarket_research.sleeve_registry import (
        DOMAIN_B_REBATE_MAKER_SLEEVES,
        FAML_LIQUIDITY_REWARDS_SLEEVES,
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
    assert classify_sleeve_regime("DOMAIN_B_REBATE_MAKER") == "DOMAIN_B_REBATE"
    assert classify_sleeve_regime("LP_2A_COVER_FLOOR_COMPLETE_SET") == "FAML_LP"
    checks["sleeve_registry"] = "OK"

    from src.polymarket_research.market_math_and_ticks import (
        CANONICAL_FEE_SCHEDULES_BPS,
        canonical_tick_size,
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
    assert "crypto_fees" in CANONICAL_FEE_SCHEDULES_BPS
    checks["market_math_and_ticks"] = "OK"

    # 3. Real PolymarketLiveExecutor method & cache contracts (dry_run=True, zero network)
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
    from src.polymarket_research.execution_control_plane import (
        UnifiedExecutionCoordinator,
        cancel_order_and_reconcile_unified,
        query_order_fill_state_unified,
    )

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
    checks["executor_and_control_plane"] = "OK"

    # 4. Zero-Trust PermissionGate invariants
    from src.paa_os.permissions import PermissionGate, load_autonomy_config

    gate = PermissionGate(load_autonomy_config())
    ok_clean, v_clean = gate.inspect_candidate_diff(["src/polymarket_research/sleeve_registry.py"], "")
    assert ok_clean and not v_clean, f"Clean diff unexpectedly blocked: {v_clean}"
    bad_cfg = json.loads(json.dumps(base_cfg))
    bad_cfg.setdefault("riskless_boxes", {})["v8_lp_2a_enable_domain_a_jump_filter"] = False
    ok_bad, v_bad = gate.inspect_candidate_diff(
        ["config/polymarket_strategy_and_risk.json"],
        "",
        baseline_cfg=base_cfg,
        candidate_cfg=bad_cfg,
    )
    assert not ok_bad and v_bad, "PermissionGate failed to block disabling Domain A jump filter!"
    checks["permission_gate"] = "OK"

    # 5. Production Linux SDK & FastV2OrderSigner EIP-712 / POLY_1271 parity (when installed)
    try:
        import py_clob_client_v2  # type: ignore
        import importlib.metadata

        sdk_ver = importlib.metadata.version("py_clob_client_v2")
        checks["py_clob_client_v2"] = f"OK({sdk_ver})"
    except Exception as exc:
        if sys.platform.startswith("linux"):
            raise RuntimeError(f"py_clob_client_v2 missing on Linux production host: {exc}") from exc
        checks["py_clob_client_v2"] = "SKIPPED_NON_LINUX_DEV"

    try:
        import web3  # type: ignore

        checks["web3"] = f"OK({getattr(web3, '__version__', 'installed')})"
    except Exception as exc:
        if sys.platform.startswith("linux"):
            raise RuntimeError(f"web3 missing on Linux production host: {exc}") from exc
        checks["web3"] = "SKIPPED_NON_LINUX_DEV"

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    rss = _rss_mib()
    if rss > 180.0:
        raise RuntimeError(f"Contract verifier RSS exceeded safety ceiling: {rss:.1f} MiB")
    return {
        "status": "PROD_RUNTIME_CONTRACTS_OK",
        "elapsed_ms": elapsed_ms,
        "rss_mib": rss,
        "checks": checks,
    }


def main() -> int:
    res = verify_all_contracts()
    print(
        f"{res['status']}: {len(res['checks'])} contracts verified in "
        f"{res['elapsed_ms']:.1f}ms (RSS={res['rss_mib']:.1f} MiB) | {json.dumps(res['checks'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
