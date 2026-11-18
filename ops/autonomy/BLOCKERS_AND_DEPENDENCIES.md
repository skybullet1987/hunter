# DOMINUS — Factual Blockers, Dependencies & Authorization Gates (`BLOCKERS_AND_DEPENDENCIES.md`)

**Last Verified UTC:** `2026-11-18T20:58:22.315246+00:00`

---

## 1. Platform / UI Activation Gate — Antigravity Scheduled Automation
- **Component:** `Dominus Autonomous Profit Maximization Orchestrator` (`dominus-profit-orchestrator`)
- **Config File:** `C:/Users/Anton/.gemini/config/sidecars/dominus-profit-orchestrator/sidecar.json` (`configured = True`)
- **Dashboard Enabled Status:** **`False`**
- **Required Human Action:** Per Antigravity security boundaries, agents cannot modify `user_config.json` to self-enable scheduled sidecars. Enable **"Dominus Autonomous Profit Maximization Orchestrator"** in the Antigravity **Automations** dashboard (`sidecar://dashboard`). Note: On `kraken-finland`, `polymarket-paa-6h-eval.timer` + `polymarket-paa-director.timer` + `polymarket-paa-monitor.timer` are **already active 24/7**.

## 2. Live Production Deployment & Relayer V2 Quota Status (`OPT-001`..`OPT-005` Active)
- **Factual State:** Validated `v10.0` R0 bundle (`PCL-001`..`PCL-010`, persistent `45/100` Relayer V2 quota governor, atomic multi-condition redemption/merge batching `OPT-001`, 10s open-orders cache heartbeat `OPT-004`, `SCALE` depth-adaptive R0 clip sizer `OPT-005`, and GTC zero-`taking_amount` phantom-loss self-healer `PCL-009`) — validated locally (`PermissionGate == (True, [])`); verify live parity via `deploy_polymarket_live.py --check`.
- **Relayer V2 Daily Quota Usage:** `5/100` Builder `/submit` calls used today (`45/100` entry cap preserving a `55-tx` daily exit reserve). Earlier Nov 16 `LP2A_LIVE_6367372_1794799546` lockup resolved cleanly at `$0.00` loss.

## 3. Optional Root PID-1 Supervisor Timer on `kraken-finland`
- **Factual State:** All 8 user-level PAA systemd timers (`polymarket-paa-monitor.timer`, `polymarket-paa-supervisor.timer`, `polymarket-paa-director.timer`, `polymarket-paa-6h-eval.timer`, etc.) are **`active`**, whereas `/etc/systemd/system/paa-system-supervisor.timer` (optional root PID-1 fallback) is currently `inactive` (`sudo systemctl enable --now paa-system-supervisor.timer` if root-level dual supervision is desired).

## 4. Secondary Venues (`ForecastEx`, `STX Ontario`, `Limitless`, `Predict.fun`, `SX Bet`)
- **Factual State:** Read-only `Stage G` shadow telemetry active (**`100.21h / 168.0h`** accumulated, `99.93%` uptime, `0` Double-Zero incidents, ETA `2026-11-21T08:09Z`); live trading remains `CROSS_VENUE_LIVE_EXECUTION_ENABLED = false` pending `168h` completion, verified `CA-ON` account onboarding, and explicit Owner venue authorization.
