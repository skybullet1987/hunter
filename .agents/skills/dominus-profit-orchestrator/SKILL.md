---
name: dominus-profit-orchestrator
description: Permanent 9-stage continuous profit optimization runbook and stateless resume protocol for Dominus v10.0. Activate whenever running a scheduled 6-hour optimization cycle, triaging ops/autonomy/ backlog tasks, discovering R0 arbitrage opportunities, or resuming unfinished Dominus optimization work.
---

# Dominus Autonomous Profit Maximization Orchestrator (`SKILL.md`)

**Primary Objective:** **MAXIMUM VERIFIED NET RISKLESS PROFIT (`R0` Locked-In Arbitrage First)**  
**Canonical Persistent State:** `C:/Users/Anton/source/repos/Dominus/ops/autonomy/`  
**Supreme Owner Boundary:** `C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md`  
**Local Python Runner (Windows):** `"C:\Program Files\LibreOffice\program\python.exe"`

---

## 1. Stateless Session Bootstrap (Mandatory Step 0)

Every scheduled or interactive run starts with fresh conversational memory. Never rely on prior chat context:

1. **Inspect & Sync Persistent State:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/paa_cli.py autonomy-status
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/paa_cli.py autonomy-cycle --sync-remote --note "Bootstrap observation pass"
   ```
2. **Read Canonical Registries in `ops/autonomy/`:**
   - `ops/autonomy/ORCHESTRATION_STATE.md` — Last completed cycle, active/checkpointed tasks, and live equity snapshot.
   - `ops/autonomy/IMPROVEMENT_BACKLOG.md` — Quantitatively ranked EV backlog (`OPT-*` and `EVT-*`).
   - `ops/autonomy/PERFORMANCE_BASELINE.md` — Realized live `pUSD` baseline (strictly segregated from shadow `T1000` benchmarks).
   - `ops/autonomy/BLOCKERS_AND_DEPENDENCIES.md` — External/owner authorization gates.

---

## 2. Permanent 9-Stage Optimization Loop

Execute genuine engineering, quantitative research, and QA work on every cycle (never merely summarize the prior cycle):

1. **OBSERVE:** Review fresh `DominusOptimizationSupervisor` telemetry (`ops/autonomy/state/latest_supervision_snapshot.json`), service liveness, latency (`p50`/`p95`), and capital lockups.
2. **DISCOVER:** Identify missed R0 arbitrage opportunities, Relayer quota bottlenecks, orderbook/fee frictions, or near-`Grad-8` zero-loss sleeves.
3. **RESEARCH:** Compute executable entry/exit prices, L2 depth, fee curves, lockup hours, and worst-case state payoffs (`R0` must have non-negative net payoff across all settlement states).
4. **PRIORITIZE:** Select the highest-scoring `READY` or `CHECKPOINTED` project-owned item in `ops/autonomy/IMPROVEMENT_BACKLOG.md` (`evaluate_candidate_economics`). Reject trade-count churn that does not improve net profit.
5. **IMPLEMENT:** Implement clean code, sizing, detector, policy, or test improvements in `C:\Users\Anton\source\repos\Dominus` (respecting the 16 protected files in `config/paa_autonomy_config.json`). If `src/polymarket_research/polymarket_live_executor.py`, `polymarket_live_harvester.py`, or `audit_losing_trades.py` changed, run:
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/bundle_polymarket_all_in_one.py
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/bundle_polymarket_full_codebase.py
   ```
6. **CHALLENGE:** Delegate independent adversarial review (via `invoke_subagent` or `run_workflow` on `ops/autonomy/workflows/six_hour_profit_cycle.py`) to challenge payoff assumptions, edge cases, and race conditions.
7. **VERIFY:**
   - Run targeted + regression `unittest` suites locally on Windows (**never** run heavy tests on swapless `kraken-finland`):
     ```powershell
     & "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v8_harvester_and_executor_qa.py -v
     & "C:\Program Files\LibreOffice\program\python.exe" scripts/deploy_polymarket_live.py --dry-run
     ```
   - Verify Zero-Trust candidate diff cleanliness (`PermissionGate.inspect_candidate_diff` == `(True, [])`).
8. **MEASURE:** Compare post-change metrics against `ops/autonomy/PERFORMANCE_BASELINE.md`, keeping live realized cash strictly separate from shadow benchmarks.
9. **REPEAT:** Update `ops/autonomy/` atomically via `& "C:\Program Files\LibreOffice\program\python.exe" scripts/paa_cli.py autonomy-cycle --note "..."`, commit verified local improvements cleanly to `master`, and record next priorities.

---

## 3. Non-Overridable Boundaries

- Never place live orders directly from AI scripts, move external funds, expose credentials, or expand account-level capital/leverage limits beyond `LIVE_TRADING_MANDATE.md`.
- Never execute heavy test suites on `kraken-finland` (`MemorySwapMax=0B`).
- Never claim production deployment or scheduled automation activation without factual verification.
