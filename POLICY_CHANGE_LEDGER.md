# DOMINUS — Permanent Policy Change Ledger (`POLICY_CHANGE_LEDGER.md`)

**Ledger Version:** `v1.0.0-PROD`  
**Effective Date:** `2026-11-16`  
**Governing Standard:** Dominus Multi-Agent Swarm / PAA OS  
**Compliance Standard:** Requirement R1 & Acceptance Criterion `POLICY_CHANGE_LEDGER.md`  
**Maintainer:** `teamwork_worker_m1` (Policy & Governance Specialist Worker)

---

## 1. Purpose & Operating Schema

The `POLICY_CHANGE_LEDGER.md` is an immutable, append-only operational registry tracking all modifications to project-owned policies, governance constraints, agent rules, and system configuration. It guarantees full transparency, traceability, and deterministic rollback capability for every change executed across the Dominus codebase.

### 1.1 Mandatory 7-Field Ledger Schema
Every change entry in this ledger adheres strictly to the following 7-field schema:
1. **Change ID:** Unique sequential identifier (`PCL-001`, `PCL-002`, ...).
2. **Policy / Restriction Reference:** Cross-reference to audited policy (`POL-xx`) and restriction (`R-xx`) IDs.
3. **Original Rule & Location:** Verbatim rule text, file path, and line numbers prior to modification.
4. **Proposed / Implemented Modification:** Exact modification, parameter update, or code/config diff.
5. **Justification & EV Impact:** Mathematical, operational, or safety rationale with expected net profit impact.
6. **Affected Components & Dependencies:** Modules, test suites, daemons, and documentation impacted.
7. **Verification & Rollback Procedure:** Deterministic test commands and exact 1-step rollback instruction.

---

## 2. Active Change Ledger Entries

### `PCL-001`: Unblock Graduated `CAL1` & `COND1` 2-Leg Pure Riskless Boxes
- **References:** `POL-15`, `R-02`, Requirement R9, Acceptance Criteria #6
- **Original Rule & Location:**
  `src/polymarket_research/stage_c_zero_loss_velocity.py:296-305`:
  ```python
  if sl_src not in {
      "D1_SAME_ORACLE_DOMINANCE_BOX",
      "D1_4H_DOMINANCE_BOX",
      "D1_QUIET_BOOK_BOX",
      "C1_BINARY_COMPLETE_SET",
      "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
  }:
      return False, "PURE_RISKLESS_SLEEVE_NOT_ALLOWLISTED"
  ```
- **Proposed Modification:**
  Add `"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"` and `"COND1_MACRO_PARTITION_BOX"` to the strict pure riskless allowlist in `stage_c_zero_loss_velocity.py`, verifying monotonic expiration ordering (`T_early <= T_late`) for `CAL1` and exhaustive 2-outcome disjoint partition for `COND1`.
- **Justification & EV Impact:**
  Both sleeves are graduated zero-loss boxes with 100% historical win rates (`12/8` and `11/8` settled trades) and explicit Owner approval (`operator_approval_20261103_zero_loss_seed_focus.json`). Omission from the allowlist was dead-code that blocked mathematically proven arbitrage. Expected EV gain: **`+$60` to `+$185/month`** in pure riskless profits at SCALE tier.
- **Affected Components & Dependencies:**
  `src/polymarket_research/stage_c_zero_loss_velocity.py`, `src/polymarket_research/polymarket_live_harvester.py:5715-5718` (`cond1_short_ok`), `tests/test_stage_c_zero_loss_velocity.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_stage_c_zero_loss_velocity.py -v`
  - *Rollback:* `git checkout HEAD -- src/polymarket_research/stage_c_zero_loss_velocity.py`

---

### `PCL-002`: Disable Legacy Ungraduated v3 Math Live Execution Flag
- **References:** `POL-21`, `R-11`, Requirement R1
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `config/polymarket_strategy_and_risk.json:205`:
  ```json
  "enable_ungraduated_v3_math_live": true,
  ```
- **Implemented Modification:**
  Updated `config/polymarket_strategy_and_risk.json:205` to:
  ```json
  "enable_ungraduated_v3_math_live": false,
  ```
- **Justification & EV Impact:**
  Eliminates the latent hazard of ungraduated v3 algorithms running live if `strict_pure_riskless_mode` was toggled during testing. Aligns strategy configuration with `PAA_RISK_POLICY.md` and `permissions.py:348` (`UNGRADUATED_LIVE_ACTIVATION: enable_ungraduated_v3_math_live is forbidden unattended`). EV Impact: Neutral on daily earnings; protects 100% of capital against unverified algorithm execution.
- **Affected Components & Dependencies:**
  `config/polymarket_strategy_and_risk.json`, `src/polymarket_research/polymarket_live_harvester.py:5733`, `tests/test_v50_governance_qa_fixes.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v50_governance_qa_fixes.py tests/test_v50_paa_emergency_and_governance.py`
  - *Rollback:* Set `"enable_ungraduated_v3_math_live": true` in `config/polymarket_strategy_and_risk.json`.

---

### `PCL-003`: Decouple Live Graduated R0 Boxes from 300s Shadow State Mtime
- **References:** `POL-16`, `R-03`, Requirement R5
- **Original Rule & Location:**
  `src/polymarket_research/polymarket_live_harvester.py:5619-5623`:
  ```python
  if shadow_age > 300.0:
      return False, "ALPHA124_STATE_STALE"
  ```
- **Proposed Modification:**
  If `alpha124_shadow_state.json` age exceeds 300.0s but is within 86,400s (24 hours) and the sleeve is already verified graduated (`8/8` zero-loss), allow live execution using cached graduation status with a rate-limited telemetry warning log.
- **Justification & EV Impact:**
  Decouples live revenue generation from temporary shadow daemon restarts, recorder GC stalls, or memory pressure on `kraken-finland`. Eliminates spurious live arbitrage halts during maker quote opportunities. Expected EV gain: **`+$35/month`** (`+1.80 bps/hr` in preserved quoting uptime).
- **Affected Components & Dependencies:**
  `src/polymarket_research/polymarket_live_harvester.py`, `tests/test_v83_riskless_machine_gun_governance.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v83_riskless_machine_gun_governance.py -v`
  - *Rollback:* `git checkout HEAD -- src/polymarket_research/polymarket_live_harvester.py`

---

### `PCL-004`: Standing Authorization for Validated R0 Deployments Below $5,000 NAV
- **References:** `POL-06`, `D-002`, `D-011`, Requirements R7 & R10
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `config/paa_autonomy_config.json:93-96`:
  ```json
  "allow_auto_plumbing_bugfix_deploy": false,
  "allow_auto_risk_tightening_hot_reload": false,
  "proposal_only_live_promotion": true,
  "proposal_only_below_nav_usd": 5000.0,
  ```
- **Implemented Modification:**
  Updated `config/paa_autonomy_config.json` to:
  ```json
  "allow_auto_plumbing_bugfix_deploy": true,
  "allow_auto_risk_tightening_hot_reload": true,
  "standing_r0_live_promotion_authorized": true,
  "proposal_only_live_promotion": true,
  "proposal_only_below_nav_usd": 5000.0,
  ```
  And codified standing live trading authorization in `LIVE_TRADING_MANDATE.md`.
- **Justification & EV Impact:**
  Directly implements the Owner's standing mandate in `ORIGINAL_REQUEST.md` (Requirements R7, R10) and Decision `D-011` (Owner Sovereignty: AI heuristics are non-binding defaults). Removes the 2h–48h manual JSON approval latency for validated R0 plumbing fixes and risk-tightening hot reloads that pass all 6 deployment gates, while strictly preserving immutable zero-trust boundaries (`POL-01`..`POL-04`). Expected EV impact: **`+$45/month`** in accelerated bug remediation and opportunity capture.
- **Affected Components & Dependencies:**
  `config/paa_autonomy_config.json`, `LIVE_TRADING_MANDATE.md`, `tests/test_v50_governance_qa_fixes.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v50_governance_qa_fixes.py tests/test_v50_paa_emergency_and_governance.py`
  - *Rollback:* Revert `allow_auto_*` to `false` and remove `standing_r0_live_promotion_authorized`.

---

### `PCL-005`: Out-of-Band CLOB Order Cancellation on Emergency Stop
- **References:** `POL-26`, `R-08`, `OBST-05`, Requirement R7
- **Original Rule & Location:**
  `scripts/paa_cli.py:408-411`:
  ```python
  if include_trading:
      _run_cmd(["systemctl", "--user", "stop", "polymarket-live-harvester.service"])
  ```
- **Proposed Modification:**
  Upgrade `paa_cli.py emergency-stop --include-trading` to:
  1. Atomically create `data/polymarket/KILL_SWITCH`.
  2. Stop live trading and shadow systemd units.
  3. Invoke an independent `PolymarketExecutor.cancel_all_orders()` API call confirming 0 open orders remain on the CLOB.
- **Justification & EV Impact:**
  Eliminates the critical safety hazard of resting Maker bids remaining active on exchange if the live harvester daemon hung or crashed prior to processing `SIGTERM`. EV Impact: Essential downside protection against stale fills during exchange dislocations.
- **Affected Components & Dependencies:**
  `scripts/paa_cli.py`, `tests/test_v50_paa_emergency_and_governance.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v50_paa_emergency_and_governance.py -v`
  - *Rollback:* `git checkout HEAD -- scripts/paa_cli.py`

---

### `PCL-006`: Reconcile Financial Baseline to $263.94 & Archive KMIA Non-Interference Lock
- **References:** `D-001`, `D-009`, `R-44`, Requirements R1 & R8
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `AGENTS.md` Section 3 & Section 4 Rule 1:
  Anchored to `$47.38` liquid cash, `$50.51` cost basis in 4 active disputed `KMIA` Nov 7 positions, and active `Rule 1` prohibiting interaction with markets `6707502` and `6707503`.
- **Implemented Modification:**
  Updated `AGENTS.md` to v10.0:
  1. Financial baseline reconciled to `$263.941518` liquid cash, 0 open positions, 0 active disputes, converged NAV `$263.94`, and `SCALE` equity tier.
  2. Rule 1 / `D-001` transitioned from active prohibition to historical archive (`HISTORICALLY_CONCLUDED_SETTLED` upon UMA DVM resolution on `2026-11-14`).
  3. Permanent principle codified: *Any future UMA-disputed positions must be held to natural on-chain settlement rather than liquidated at distressed bids*.
  4. Correlated-event concentration cap updated to `$39.59` (15% of `$263.94`).
  5. VM hurdle rate updated to `1.30 bps/hr` (`31.16 bps/day`).
- **Justification & EV Impact:**
  Eliminates confusion across autonomous agents searching for settled positions, aligns sizing caps with verified capital capacity, and updates break-even hurdle math to reflect the `+$215.82` deposit. EV Impact: Enables full SCALE tier sizing (`+$90.35` quoting capacity across 7 maker slots).
- **Affected Components & Dependencies:**
  `AGENTS.md`, `LIVE_TRADING_MANDATE.md`, `POLICY_AND_PERFORMANCE_AUDIT.md`, `DECISIONS.md`.
- **Verification & Rollback Procedure:**
  - *Verification:* Inspect `AGENTS.md` v10.0; verify `test_v50_governance_qa_fixes.py`.
  - *Rollback:* `git checkout HEAD -- AGENTS.md`

---

### `PCL-007`: Remove Residual `"KMIA"` String Exclusion on Future Non-Disputed Markets in Live LP_2A Watchlist
- **References:** `D-001`, `PCL-006`, Requirement R1
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `src/polymarket_research/riskless_protocol_v2_expansion.py:15005, 24906`:
  ```python
  if _lp_mid in {"6707502", "6707503"} or _lp_uma == "disputed" or "KMIA" in _lp_q:
      continue
  ```
- **Implemented Modification:**
  Removed residual `"KMIA"` substring exclusions across `desired_market_ws_tokens_impl`, `step_v8_lp_2a_cover_floor_orchestrator`, and `LP_2B`/recycle helpers while retaining `6707502`/`6707503` historical IDs and `uma_status == "disputed"`.
- **Justification & EV Impact:**
  Restores full live WebSocket LP_2A coverage for future non-disputed Miami International Airport (`KMIA`) weather markets now that the Nov 7 dispute settled on Nov 14, while preserving generic `uma_status == "disputed"` and `D-006` ASOS `$` sensor protections. Expected EV impact: **`+$12` to `+$28/month`** in restored major-station weather LP_2A and box coverage.
- **Affected Components & Dependencies:**
  `src/polymarket_research/riskless_protocol_v2_expansion.py`, `tests/test_dominus_profit_orchestrator.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py -v`
  - *Rollback:* `git checkout HEAD -- src/polymarket_research/riskless_protocol_v2_expansion.py`

---

### `PCL-008`: Establish Permanent `ops/autonomy/` Orchestrator, 6h Stdlib `unittest` Gate & Persistent Relayer V2 Quota Reserve
- **References:** `D-010`, `D-012`, Requirements R10 & R11
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `scripts/paa_cli.py:330` (`cmd_six_hour_eval` invoked `-m pytest`, failing on stdlib-only Windows Python).
  2. `src/polymarket_research/polymarket_live_executor.py:4733` (`_relayer_daily_submit_count` stored only in RAM, resetting to `0` on daemon restarts and allowing splits to consume the 25-tx daily exit reserve).
  3. Legacy `data/polymarket/paa/optimization_backlog.json` static since `2026-11-03`.
- **Implemented Modification:**
  1. Implemented `src/paa_os/profit_orchestrator.py` (`DominusProfitOrchestrator`, `DominusOptimizationSupervisor`, `AtomicMissionLock`) managing canonical persistent state in `ops/autonomy/` across recurring 6-hour Antigravity `/automation` (`America/Toronto`, `pro` model) and `paa_cli.py`.
  2. Upgraded `scripts/paa_cli.py:cmd_six_hour_eval` to run zero-dependency `python -m unittest` natively and synchronize `ops/autonomy/`.
  3. Added atomic `data/polymarket/relayer_v2_quota_state.json` persistence in `PolymarketLiveExecutor` and tightened the daily entry cap to `45/100` (`55-tx` daily exit reserve) so process restarts and multi-process calls never strand complete-set exits.
- **Justification & EV Impact:**
  Eliminates 14h–24h `$50.00` complete-set capital lockups (`LP_2A_AWAITING_RELAYER_QUOTA_RESET`) caused by post-restart Relayer quota exhaustion (`+$25` to `+$55/month` preserved capital velocity) and ensures continuous, self-resuming 6-hour R0 profit optimization.
- **Affected Components & Dependencies:**
  `src/paa_os/profit_orchestrator.py`, `scripts/paa_cli.py`, `src/polymarket_research/polymarket_live_executor.py`, `ops/autonomy/*`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py -v`
  - *Rollback:* `git checkout HEAD -- scripts/paa_cli.py src/polymarket_research/polymarket_live_executor.py` and remove `src/paa_os/profit_orchestrator.py`.
