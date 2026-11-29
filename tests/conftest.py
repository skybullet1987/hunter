import os
from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _polymarket_test_sandbox_isolation(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Automatic sandbox isolation for all unit tests so zero `PYTEST_CURRENT_TEST`
    branches exist anywhere in `src/polymarket_research/`.
    Isolates order ledgers, inventory reservations, operational alerts, Unix IPC
    socket names, shadow trackers, and `/dev/shm` fast-tick files into `tmp_path`.
    """
    if "test_polymarket_live_qa" not in request.node.nodeid:
        from unittest.mock import MagicMock
        import src.polymarket_research.polymarket_live_executor as ex_mod

        monkeypatch.setattr(ex_mod, "ClobClient", MagicMock(name="OfflineClobClient"))
        monkeypatch.setattr(ex_mod, "PY_CLOB_AVAILABLE", True)
        if not os.getenv("POLYGON_PRIVATE_KEY"):
            monkeypatch.setenv("POLYGON_PRIVATE_KEY", "0x" + "11" * 32)
        if not (os.getenv("POLYGON_FUNDER_ADDRESS") or os.getenv("POLYGON_PROXY_ADDRESS")):
            monkeypatch.setenv("POLYGON_FUNDER_ADDRESS", "0x" + "22" * 20)
        if not os.getenv("POLYGON_SIGNATURE_TYPE"):
            monkeypatch.setenv("POLYGON_SIGNATURE_TYPE", "3")
        monkeypatch.setenv("PM_ENABLE_TLS_KEEPALIVE", "0")
        monkeypatch.setenv("PM_ENABLE_USER_WS", "0")
    shm_dir = tmp_path / "default_shm"
    tele_dir = tmp_path / "default_tele"
    shm_dir.mkdir(parents=True, exist_ok=True)
    tele_dir.mkdir(parents=True, exist_ok=True)
    # Seed empty `{}` fast-tick files: mtime is fresh (so recorder watchdog passes in
    # mock harvester tests that don't override PM_FAST_TICK_DIR), while `ts` is absent
    # so `read_fast_tick()` / `_get_verified_shm_book()` cleanly return None.
    for asset in ("BTC", "ETH", "SOL"):
        (shm_dir / f"pm_fast_tick_{asset}.json").write_text("{}", encoding="utf-8")

    state_dir = tmp_path / "default_state"
    state_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("POLYMARKET_DATA_DIR", str(state_dir))
    monkeypatch.setenv("POLYMARKET_LEDGER_PATH", str(tmp_path / "test_live_orders.jsonl"))
    monkeypatch.setenv("POLYMARKET_RESERVATIONS_PATH", str(tmp_path / "test_inventory_reservations.json"))
    monkeypatch.setenv("POLYMARKET_ALERTS_FILE", "")
    monkeypatch.setenv("POLYMARKET_ALERTS_SUPPRESS_HTTP", "1")
    monkeypatch.setenv("PM_FAST_TICK_DIR", str(shm_dir))
    monkeypatch.setenv("PM_TELEMETRY_DIR", str(tele_dir))
    monkeypatch.setenv("PM_SHADOW_TRACKER_FILE", str(tmp_path / "test_shadow_tracker.jsonl"))
    monkeypatch.setenv("PM_DAILY_PROJECTIONS_FILE", str(tmp_path / "live_daily_projections.json"))
    monkeypatch.setenv("PM_SVI_DISABLE_BG_REFRESH", "1")
    monkeypatch.setenv("PM_DISABLE_NYSE_BLACKOUT", "1")
    monkeypatch.setenv("PM_DISABLE_EXP316_LIVE_EMIT", "1")
    monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "0")
    monkeypatch.setenv("POLYMARKET_IPC_SOCKET_NAME", f"pm_shock_test_{os.getpid()}_{id(tmp_path) & 0xFFFF}")
    monkeypatch.setenv("POLYMARKET_D1_IPC_SOCKET_NAME", f"pm_d1_test_{os.getpid()}_{id(tmp_path) & 0xFFFF}")

    # Isolate executor, projection, shadow-arena, and forensic-audit globals unconditionally.
    import importlib

    try:
        ex_iso = importlib.import_module("src.polymarket_research.polymarket_live_executor")
        monkeypatch.setattr(ex_iso, "POLYMARKET_DATA_DIR", state_dir, raising=False)
        ex_cls = getattr(ex_iso, "PolymarketLiveExecutor", None)
        if ex_cls is not None:
            monkeypatch.setattr(ex_cls, "RESERVATIONS_STATE_PATH", tmp_path / "test_inventory_reservations.json")
            if isinstance(getattr(ex_cls, "_class_reservations", None), dict):
                monkeypatch.setattr(ex_cls, "_class_reservations", {})
    except Exception:
        pass

    try:
        proj_mod = importlib.import_module("scripts.polymarket_daily_projections")
        if hasattr(proj_mod, "OUTPUT_JSON_FILE"):
            monkeypatch.setattr(proj_mod, "OUTPUT_JSON_FILE", tmp_path / "live_daily_projections.json")
        if hasattr(proj_mod, "LP_REWARDS_LEDGER_FILE"):
            monkeypatch.setattr(proj_mod, "LP_REWARDS_LEDGER_FILE", state_dir / "lp_rewards_ledger.json")
    except Exception:
        pass

    try:
        sra_mod = importlib.import_module("scripts.shadow_rewards_arena")
        if hasattr(sra_mod, "DEFAULT_LP_REWARDS_LEDGER_PATH"):
            monkeypatch.setattr(sra_mod, "DEFAULT_LP_REWARDS_LEDGER_PATH", state_dir / "lp_rewards_ledger.json")
    except Exception:
        pass

    # Never let a test persist into the PRODUCTION state files under data/ (a test calling
    # `save_state()` previously overwrote the live harvester's `live_harvester_state.json`).
    # Tests that need a specific path still override these attributes themselves.
    for mod_name, attrs in (
        (
            "src.polymarket_research.polymarket_live_harvester",
            (
                "DATA_DIR",
                "STATE_FILE",
                "PID_FILE",
                "TRIGGER_FILE",
                "SHOCK_FILE",
                "RESOLUTIONS_FILE",
                "COUNTERFACTUAL_CANDIDATES_FILE",
                "SHADOW_PHASE3_4_FILE",
                "D1_LIVE_CANDIDATES_FILE",
            ),
        ),
        (
            "src.polymarket_research.polymarket_paper_trader",
            ("STATE_FILE", "SOL_SHADOW_STATE_FILE", "XRP_SHADOW_STATE_FILE", "DEV_LEDGER_FILE", "VALIDATION_LEDGER_FILE"),
        ),
        (
            "src.polymarket_research.alpha_124_shadow_daemon",
            (
                "DATA_DIR",
                "LIVE_POLYMARKET_DIR",
                "MARKET_TELEMETRY_FILE",
                "STATE_FILE",
                "LOG_FILE",
                "OPPS_FILE",
                "LIVE_ALPHA124_STATE_MIRROR_FILE",
                "D1_LIVE_CANDIDATES_FILE",
            ),
        ),
        (
            "audit_losing_trades",
            ("DATA_DIR", "AUDIT_STATE_FILE", "AUDIT_LOCK_FILE", "AUDIT_LEDGER_FILE", "WFO_HYPOTHESIS_QUEUE_FILE"),
        ),
    ):
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        for attr in attrs:
            if attr in ("DATA_DIR", "LIVE_POLYMARKET_DIR") and hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, state_dir)
                continue
            if attr == "MARKET_TELEMETRY_FILE" and hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, state_dir / "alpha124_market_telemetry.jsonl")
                continue
            cur = getattr(mod, attr, None)
            if isinstance(cur, Path):
                monkeypatch.setattr(mod, attr, state_dir / f"{mod_name.rsplit('.', 1)[-1]}__{cur.name}")
