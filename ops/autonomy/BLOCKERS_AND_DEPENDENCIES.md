# DOMINUS — Factual Blockers, Dependencies & Authorization Gates (`BLOCKERS_AND_DEPENDENCIES.md`)

**Last Verified UTC:** `2026-11-16T11:38:06.992148+00:00`

---

## 1. Platform / UI Activation Gate — Antigravity Scheduled Automation
- **Component:** `Dominus Autonomous Profit Maximization Orchestrator` (`dominus-profit-orchestrator`)
- **Config File:** `C:/Users/Anton/.gemini/config/sidecars/dominus-profit-orchestrator/sidecar.json` (`configured = True`)
- **Dashboard Enabled Status:** **`False`**
- **Required Human Action:** Per Antigravity security boundaries, agents cannot modify `user_config.json` to self-enable scheduled sidecars. Enable **"Dominus Autonomous Profit Maximization Orchestrator"** in the Antigravity **Automations** dashboard (`sidecar://dashboard`). Note: On `kraken-finland`, `polymarket-paa-6h-eval.timer` + `polymarket-paa-director.timer` + `polymarket-paa-monitor.timer` are **already active 24/7**.

## 2. Live Production Deployment Sync Gate (`OPT-002`)
- **Component:** Validated `v10.0` R0 improvements (`PCL-001` `CAL1`/`COND1` allowlist, `PCL-007` clean future `KMIA` unblock, `PCL-008` persistent `relayer_v2_quota_state.json`, and `profit_orchestrator.py`).
- **Status:** Committed, locally unit-tested (`0` failures), and `deploy_polymarket_live.py --dry-run` verified; awaiting Owner command (`python scripts/deploy_polymarket_live.py --apply`) per reserved deployment authority.

## 3. Live `LP_2A` Relayer V2 Builder Daily Quota Reset (`LP2A_LIVE_6367372_1794799546`)
- **Factual State:** Position `LP2A_LIVE_6367372_1794799546` (`50.0 YES + 50.0 NO` = `$50.00` 100%-hedged par complete set on market `6367372`) has `0` open asks and is safely parked in `LP_2A_AWAITING_RELAYER_QUOTA_RESET` until `00:00 UTC` Polymarket Builder Relayer V2 quota reset (`100 tx/day` venue limit).
- **Mitigation Implemented & Queued:** Cross-process `relayer_v2_quota_state.json` with a `45/100` daily entry cap (`55-tx` daily exit reserve) implemented (`PCL-008` / `OPT-003`) so intraday restarts never exhaust exit quota; `OPT-001` queued to batch multiple complete-set merges & redemptions into single atomic Relayer V2 `/submit` calls (`3x-8x` quota compression).

## 4. Optional Root PID-1 Supervisor Timer on `kraken-finland`
- **Factual State:** All 8 user-level PAA systemd timers (`polymarket-paa-monitor.timer`, `polymarket-paa-supervisor.timer`, `polymarket-paa-director.timer`, `polymarket-paa-6h-eval.timer`, etc.) are **`active`**, whereas `/etc/systemd/system/paa-system-supervisor.timer` (optional root PID-1 fallback) is currently `inactive` (`sudo systemctl enable --now paa-system-supervisor.timer` if root-level dual supervision is desired).

## 5. Secondary Venues (`ForecastEx`, `STX Ontario`, `Limitless`, `Predict.fun`, `SX Bet`)
- **Factual State:** Read-only `Stage G` shadow telemetry active (`61.5h / 168.0h` accumulated, `0` Double-Zero incidents); live trading remains `CROSS_VENUE_LIVE_EXECUTION_ENABLED = false` pending verified `CA-ON` account onboarding and explicit Owner venue authorization.
