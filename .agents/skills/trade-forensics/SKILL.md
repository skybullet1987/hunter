---
name: trade-forensics
description: Autonomous post-trade forensic auditor and self-healing workflow for Dominus Polymarket trading daemons. Activate this skill whenever auditing trade logs, investigating losing trades, checking daemon health, or running scheduled post-trade forensic checks.
---

# Autonomous Trade Forensics & Self-Healing Skill (Real-Money Live Harvester Only)

This skill governs the autonomous post-trade inspection, root-cause classification, deterministic bug fixing, and redeployment loop for the **real-money Polymarket Live Harvester on `kraken-finland`** (`/home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_live_harvester.py`).

## 1. Strict Quantitative Governance Rule (3-Verdict Wall Against N=1 Overfitting)

Every real-money settled trade in `kraken-finland:/home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_state.json` follows a strict decision tree:

1. **PROFIT (`won == True`)**:
   - Winning trades are automatically cleared as `PROFIT_OK` by `audit_losing_trades.py --check`. Do not modify code for winning trades.
2. **RISKLESS_PAA INVARIANT (`worst-case payoff >= $0.00`) & LIVE PRE-SETTLEMENT ANOMALIES**:
   - Production runs strictly in `RISKLESS_PAA` (`directional.riskless_only_mode = true`). Any realized post-lock loss (`exit_ts >= 1793757900.0` or riskless sleeve) OR any `live_riskless_anomalies` entry (`RISK_HALT_ACTIVE`, `ACCOUNTING_SAFEGUARD_ACTIVE`, `WALLET_CASH_DISCREPANCY`, `UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS`, `OPEN_POSITION_ANOMALY`, `QUARANTINED_LIVE_SLEEVE_ACTIVE`) MUST be investigated immediately as a deterministic `PLUMBING_0_PARAM` / quarantine defect.
3. **LOSS (`won == False`)**:
   - Inspect the trade's entry & exit telemetry on `kraken-finland` (`live_harvester_state.json`, `live_harvester.log`, `live_shock_triggers.jsonl`, `live_orders.jsonl`).
   - Classify each loss into **strictly one of three verdicts**:
     - **`EXPECTED_LOSS` (Legacy Historical Pre-Lock Variance Only — Touch ZERO Code)**:
       - Reserved for historical pre-`RISKLESS_PAA` variance (`SOC2_EXACT_SCORE_2D_LATTICE` T-5m / pre-kickoff scratch or retired directional records where exit math worked as designed).
       - **Action**: Do NOT change code or strategy parameters. Record `--verdict EXPECTED_LOSS`.
     - **`BUG_FIXED` (Deterministic Plumbing / Execution / State-Machine Bug ONLY — `0` Free Parameters)**:
       - The loss or `live_riskless_anomalies` breach was caused or worsened by a **verifiable deterministic software defect** with zero tunable strategy degrees of freedom (e.g., HTTP/thread race condition, stale cancel-order state snapshot, unquarantined non-riskless sleeve, uncaught exception, API retry bug, decimal/fee calculation bug, or oracle data parsing bug).
       - **Action**:
         1. Patch the deterministic defect cleanly locally in `src/polymarket_research/...` (NEVER touch the 16 `protected_files` in `config/paa_autonomy_config.json`, NEVER touch disputed `umaResolutionStatus == "disputed"` positions per `D-001`, and NEVER run `pytest` on `kraken-finland` per `D-010`).
         2. Rebuild LF bundles locally via `scripts/bundle_polymarket_all_in_one.py` and `scripts/bundle_polymarket_full_codebase.py` (unrestricted file size per `D-016`), verify `PermissionGate.inspect_candidate_diff == (True, [])`, and run local Windows `unittest` suites (`& "C:\Program Files\LibreOffice\program\python.exe" -m unittest ...`).
         3. Deploy atomically to `kraken-finland` via `& "C:\Program Files\LibreOffice\program\python.exe" scripts/deploy_polymarket_live.py --apply --skip-remote-pytest` and verify `--check` reports `0` diffs.
         4. Record `--verdict BUG_FIXED --classification PLUMBING_0_PARAM` (for settled trades) and re-run `audit_losing_trades.py --check` (`ALL_GOOD`, `0` losses, `0` anomalies).
     - **`PARAM_WFO_REQUIRED` (Numerical Strategy / Alpha / Risk Threshold Hypothesis — NEVER Auto-Tweak Live!)**:
       - If preventing the loss would require changing **any numerical strategy parameter** (`dist_pct` / `min_cushion`, `sigma_1h` floor, `z_strike`, `TTE` bounds, `p_max`, price bands, Kelly sizing, or TP/ratchet/salvage thresholds):
       - **HARD PROHIBITION**: NEVER modify numerical strategy parameters in live production based on `N=1` losing trade without Purged Walk-Forward Optimization (`scripts/honest_purged_wfo_optimizer.py`: Purged Train -> 2h Embargo -> Validation -> 2h Embargo -> Sealed Holdout + `CPCV(6,2)`).
       - **Action**:
         1. Run heavy Purged WFO / OOS validation **locally** (NEVER run heavy Python/pytest workloads on swapless `kraken-finland` `MemorySwapMax=0B`).
         2. Do **NOT** auto-edit live thresholds unattended. Record `--verdict PARAM_WFO_REQUIRED --notes "<Purged WFO grid result & recommendation>"` so the user can review and approve (or stage in Shadow first).

---

## 2. Step-by-Step Execution Procedure

### Step 1: Run the Fast Forensic Pre-Check
Run:
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" C:\Users\Anton\source\repos\Dominus\audit_losing_trades.py --check
```
- If `"status": "ALL_GOOD"` (`uninspected_losses_count == 0`, `live_riskless_anomalies_count == 0`, and `daemon_health.healthy == true`), output a 1-line summary confirming real-money live harvester health (`open_positions_count`, `live_bankroll_usd`) and **stop immediately**.
- If `live_riskless_anomalies_count > 0` or `daemon_health.healthy == false`, inspect `kraken-finland` logs via lightweight `ssh` and remediate any deterministic `0`-param plumbing/quarantine bug before redeploying safely (`--skip-remote-pytest`, respecting `D-001` & `is_harvester_state_restart_safe`).

### Step 2: Diagnose Each Uninspected Real-Money Loss or Live Riskless Breach
For each item in `uninspected_losses` or `live_riskless_anomalies`:
1. Inspect the trade/intent fields and corresponding `live_harvester.log` + `live_shock_triggers.jsonl` + `authoritative_financial_ledger.json` entries on `kraken-finland`.
2. Classify settled losses strictly as `EXPECTED_LOSS` (legacy historical variance only), `BUG_FIXED` (deterministic `0`-parameter plumbing/quarantine/accounting bug), or `PARAM_WFO_REQUIRED` (strategy parameter hypothesis requiring local Purged WFO grid search + human approval). Live `RISKLESS_PAA` anomalies/losses require deterministic `PLUMBING_0_PARAM` fixes without touching `D-001` disputed `KMIA` positions or the 16 `protected_files`.

### Step 3: Record Verdicts, Rebuild Bundles, QA Locally & Deploy Safely
- For legacy expected variance losses:
  ```powershell
  & "C:\Program Files\LibreOffice\program\python.exe" C:\Users\Anton\source\repos\Dominus\audit_losing_trades.py --mark-audited <TRADE_ID> --verdict EXPECTED_LOSS --notes "<concise reason>"
  ```
- For strategy threshold or execution-sequence hypotheses (automatically queued to `data/polymarket/wfo_hypothesis_queue.jsonl` without modifying live thresholds):
  ```powershell
  & "C:\Program Files\LibreOffice\program\python.exe" C:\Users\Anton\source\repos\Dominus\audit_losing_trades.py --mark-audited <TRADE_ID> --verdict PARAM_WFO_REQUIRED --classification PARAM_WFO_REQUIRED --wfo-grid "<grid spec>" --notes "<Purged WFO grid metrics & recommendation>"
  ```
- Only if you fixed and locally `unittest`-verified a deterministic code/execution/quarantine bug (`0` free strategy parameters — `--classification PLUMBING_0_PARAM` is enforced by `audit_losing_trades.py` and blocks any `Type 2` threshold tweaks):
  1. Mark each affected trade:
     ```powershell
     & "C:\Program Files\LibreOffice\program\python.exe" C:\Users\Anton\source\repos\Dominus\audit_losing_trades.py --mark-audited <TRADE_ID> --verdict BUG_FIXED --classification PLUMBING_0_PARAM --notes "<what deterministic bug was fixed>"
     ```
  2. Rebuild LF bundles (`bundle_polymarket_all_in_one.py` + `bundle_polymarket_full_codebase.py`, unrestricted size per `D-016`), verify `PermissionGate.inspect_candidate_diff == (True, [])`, run local Windows `unittest` suites, and deploy atomically with `--skip-remote-pytest` (`D-010`):
     ```powershell
     & "C:\Program Files\LibreOffice\program\python.exe" C:\Users\Anton\source\repos\Dominus\scripts\deploy_polymarket_live.py --apply --skip-remote-pytest
     ```
