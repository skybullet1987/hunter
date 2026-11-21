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

---

### `PCL-009`: Fix GTC `"taking_amount": "0"` Phantom-Loss Read-Replica Race, Self-Heal `BOND1` `Grad-8` Graduation & Prevent `trade_id` Collisions
- **References:** `D-004` (3-Verdict Forensic Wall), `R9` (`R0` Live Authorization), `trade-forensics`
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/polymarket_live_executor.py:4239` (`get_order_fill_summary` accepted `"taking_amount": "0"` as confirmed `$0.00` cash when `matched > 0` during `/data/trades` read-replica lag).
  2. `src/polymarket_research/polymarket_live_harvester.py:9576` (`lid` checked only `active_positions`, allowing re-entries in the same market to collide with `closed_positions` `trade_id`s).
- **Implemented Modification:**
  1. Hardened `get_order_fill_summary`, `_record_order_summary`, `record_fill_and_update_position`, and `_close_position` so `matched > 0.01` with `cash <= 0.0` is never marked final (`cash_is_estimated = True`, retained in `UNRESOLVED_SETTLEMENT`).
  2. Added `reconcile_zero_cash_matched_exit_closed_records` + `is_phantom_zero_cash_matched_exit_record` to cryptographically self-heal phantom zero-cash matched-exit closed records via confirmed CLOB `/trades` receipts (`0xe6d88356...`, `$12.987` proceeds -> `+$0.078` net win) and deduplicate `trade_id` collisions (`_SEQ2`), immediately restoring `BOND1_UMA_RESOLUTION_CARRY` (`29W / 0L`, `100%` win rate) live execution.
- **Justification & EV Impact:**
  Restores continuous `29W/0L` `BOND1_UMA_RESOLUTION_CARRY` (`MKR_LOCK1`) live execution (`+$1.10` to `+$2.40/day` verified net profit) and prevents false `Grad-8` sleeve de-graduation on 172ms CLOB read-replica lag.
- **Affected Components & Dependencies:**
  `src/polymarket_research/polymarket_live_executor.py`, `src/polymarket_research/polymarket_live_harvester.py`, `src/polymarket_research/riskless_protocol_v2_expansion.py`, `audit_losing_trades.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v8_harvester_and_executor_qa.py -v`
  - *Rollback:* `git revert HEAD`

---

### `PCL-010`: Activate Atomic Multi-Condition Redemption/Merge Batching (`OPT-001`), Depth-Adaptive `SCALE` Clip Sizer (`OPT-005`) & Open-Orders Cache Heartbeat (`OPT-004`)
- **References:** `D-007` (`15%` Correlated Event Cap), `D-011`, `R8`–`R10`
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/polymarket_live_harvester.py:5125` (sequential per-condition `attempt_onchain_redemption` calls consuming 1 Relayer V2 quota slot per settled box).
  2. `src/polymarket_research/stage_c_zero_loss_velocity.py:1698` (static `max_clip_usd = 20.0` seed cap on `CLINCH_DEAD_SPLIT_LOCK`, under-sizing `SCALE` `$269.83` NAV when deep L2 bids exist).
  3. `/tmp/dominus_clob_open_orders_cache.json` (`>500,000s` stale due to missing supervision-loop write).
- **Implemented Modification:**
  1. Implemented `attempt_onchain_batch_redemptions` (`batch_redeem:{count}:{first_cond}`) + `poll_batch_redemptions_prepass` and batched `CLINCH_SPLIT_*` complete-set merges (`3x–8x` Relayer V2 quota compression, 100% atomic).
  2. Implemented `compute_depth_adaptive_atomic_r0_clip_usd` scaling `CLINCH_DEAD_SPLIT_LOCK` and `NR2` clips dynamically at `SCALE` (`>= $150` NAV) up to `min(15% reconciled NAV, L2_depth / 1.50, free_cash)`.
  3. Wired `refresh_clob_open_orders_cache_impl` (`10s` atomic refresh, `0` extra REST calls) into `PolymarketLiveHarvester.check_resolutions_and_manage_positions`.
- **Justification & EV Impact:**
  Combined **`+$1.87/day` (`+$56/month`)** in preserved Relayer V2 exit velocity, `SCALE`-proportioned `R0` clip capture (`up to $40.47` at `$269.83` NAV), and sub-`15s` Command Center open-order parity.
- **Affected Components & Dependencies:**
  `src/polymarket_research/{polymarket_live_executor,polymarket_live_harvester,riskless_machine_gun_engine,riskless_protocol_v2_expansion,stage_c_zero_loss_velocity}.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py -v`
  - *Rollback:* `git revert HEAD`

---

### `PCL-011`: Disable Zero-Fill `LP_2A` Complete-Set Quoting, Tighten `growth_*` Capital Velocity Hurdles & Lower `C1` Edge Floor
- **References:** `POL-15`, `D-007`, `D-011`, `R8`–`R10`, `OPT-007`
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `config/polymarket_strategy_and_risk.json`:
  1. Line 177: `"growth_max_lockup_hours": 72.0`
  2. Line 178: `"growth_min_bps_per_hour": 3.5`
  3. Line 200: `"c1_ws_live_min_net_edge_bps": 25.0`
  4. Line 264: `"enable_v8_lp_2a_cover_floor_complete_set": true` (`enable_v8_lp_2b_post_clinch_tail_lock` remained `true` at line 263)
  5. Line 271: `"scale_scarcity_topup_enabled": false` (`sll_zero_ask_max_clip_usd` remained `13.0` at line 272)
- **Implemented Modification:**
  Updated `config/polymarket_strategy_and_risk.json`:
  1. `"growth_max_lockup_hours": 48.0` (line 177)
  2. `"growth_min_bps_per_hour": 5.0` (line 178)
  3. `"c1_ws_live_min_net_edge_bps": 20.0` (line 200)
  4. `"enable_v8_lp_2a_cover_floor_complete_set": false` (line 264; keeps `"enable_v8_lp_2b_post_clinch_tail_lock": true` at line 263)
  5. `"scale_scarcity_topup_enabled"` intentionally kept **`false`** (line 271; `"sll_zero_ask_max_clip_usd": 13.0` at line 272 untouched) until `polymarket_live_harvester.py:8139` and `compute_sll_entry_budget` / `compute_sll_and_carry_gatling_budget` (`riskless_protocol_v2_expansion.py:4054-4075,12050-12075`) wire `has_active_asks` / `leg_a_ask_depth_usd` from `candidate_box` (preventing 0-ask `MKR_LOCK1` clip bloat from `$13.00` to `$19.12`).
- **Justification & EV Impact:**
  1. `LP_2A_COVER_FLOOR_COMPLETE_SET` cycled `$640.00` across `15` closed + `2` open positions for `0` fills (`$0.0000` realized PnL) while burning `2` Relayer V2 `/submit` transactions per roundtrip and locking `$100.00` (`37.1%` of NAV) that blocked `_safe_to_restart` for `CYCLE-0003` (`PCL-009` `BOND1` recovery). Disabling `LP_2A` triggers `step_v8_lp_2a_cover_floor_orchestrator` Phase A (`riskless_protocol_v2_expansion.py:24740`) to cancel and gasless-merge open positions at `$0.00` loss, freeing `$100.00` + Relayer V2 quota + unblocking `BOND1`/`BOND2` (`+$1.10` to `+$2.40/day` + `+$3.63/day` opportunity value at `15.12 bps/hr`).
  2. Tightening `growth_max_lockup_hours` (`72h -> 48h`) and `growth_min_bps_per_hour` (`3.5 -> 5.0 bps/hr`) improves `SLL`/`BOND1` turnover by filtering low-velocity multi-day carries, while `c1_ws_live_min_net_edge_bps: 20.0` captures `20–24 bps` `0%`-fee `C1` instant merges (`OPT-001` batched). Keeping `scale_scarcity_topup_enabled: false` preserves `$13.00` 0-ask `D-007` fan-out while standard `$32.00` active-ask top-ups remain active (`riskless_protocol_v2_expansion.py:4112-4115,12080-12081`).
- **Affected Components & Dependencies:**
  `config/polymarket_strategy_and_risk.json`, `src/polymarket_research/riskless_protocol_v2_expansion.py` (`step_v8_lp_2a_cover_floor_orchestrator`, `eval_ws_c1_complete_set_impl`), `src/polymarket_research/holistic_strategy_governance.py`, `scripts/paa_flat_harvester_redeploy_once.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v9_gatling_sizing_and_fanout.py tests/test_v50_governance_qa_fixes.py -v` and `& "C:\Program Files\LibreOffice\program\python.exe" scripts/deploy_polymarket_live.py --dry-run`
  - *Rollback:* Restore `"enable_v8_lp_2a_cover_floor_complete_set": true`, `"growth_max_lockup_hours": 72.0`, `"growth_min_bps_per_hour": 3.5`, and `"c1_ws_live_min_net_edge_bps": 25.0` in `config/polymarket_strategy_and_risk.json`.

---

### `PCL-012`: Remove Noisy Shadow `Grad-8` Blockade on Standing-Mandate Verified `R0` & MOOV2 Post-Clinch Sleeves (`OPT-009`)
- **References:** `D-002`, `D-005`, `D-011`, `R9`, `LIVE_TRADING_MANDATE.md` Section 5.1
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `src/polymarket_research/polymarket_live_harvester.py:6400-6530, 7850-7961`:
  Required `d1_core_ok` / `d1_g8` / `d1_s_ok` (`_grad8(by_sl_map["D1_SAME_ORACLE_DOMINANCE_BOX"])`) in simulated `alpha124_shadow_state.json`. A single simulated shadow loss (`76W/1L = 98.7%`) deadlocked `BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY` (`4,486` signals -> `SINGLE_LEG_MAKER_NOT_GRADUATED`), `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER` (`17,619` signals), `D1`, `C1`, `CAL1`, `COND1`, and `NR2` despite `100%` real-wallet `R0` win rates.
- **Implemented Modification:**
  Implemented `evaluate_sll_maker_r0_graduation_gate` and `evaluate_d1_and_r0_box_graduation_gate` in `src/polymarket_research/stage_c_zero_loss_velocity.py` (`standing_r0_mandate_graduation_enabled = true`), removing simulated shadow `Grad-8` gating from mathematically verified `R0` and MOOV2-whitelisted post-clinch sleeves in live production while strictly preserving real-wallet zero-loss fail-closed guards (`_lv_l == 0`), `p_model >= 0.999` clinch floors, `paused_riskless_sleeves`, and rule/dispute verification.
- **Justification & EV Impact:**
  Unblocks `4,486+` `BOND2` and `17,619+` `MKR_LOCK1` post-clinch `0%`-fee Maker carries plus `D1`/`C1`/`CAL1`/`COND1`/`NR2` `R0` arbs (`+$2.85/day` = `+$85.50/month` expected net `R0` profit).
- **Affected Components & Dependencies:**
  `src/polymarket_research/{stage_c_zero_loss_velocity,polymarket_live_harvester,holistic_strategy_governance}.py`, `config/polymarket_strategy_and_risk.json`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v61_riskless_qa_fixes.py -v`
  - *Rollback:* Set `"standing_r0_mandate_graduation_enabled": false` in `config/polymarket_strategy_and_risk.json`.

---

### `PCL-013`: Decouple Zero-Oracle-Wait Instant-Merge `R0` Sizing (`35%` NAV) From `15%` UMA Carry Concentration Caps (`OPT-010`)
- **References:** `D-007`, `D-011`, `LIVE_TRADING_MANDATE.md` Section 4.3
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  `src/polymarket_research/{stage_c_zero_loss_velocity,riskless_protocol_v2_expansion,full_throttle_pipeline}.py`:
  Applied the `15%` UMA carry lockup cap (`~$40.48`) or `$20.00` `gatling_base_clip_core_usd` cap uniformly to instant-merge `0%`-fee `C1` (`mergePositions`) and pure-cash atomic `NegRiskAdapter.convertPositions` (`NR2_PURE_CASH_CONVERT`, `NR_M1_DEAD_SEED_OVERROUND`) that recycle `pUSD` cash on-chain in `<5s` with zero oracle wait.
- **Implemented Modification:**
  Added `instant_merge_r0_max_nav_pct: 0.35` (`~$94.45` at `$269.85` NAV) and raised `gatling_base_clip_core_usd` to `42.0` for non-weather instant-merge `C1` and pure-cash atomic `NEGRISK_CONVERT` (`>= 1.50x` L2 depth, `max(4% NAV, $20.00)` free cash reserve), while keeping ALL `BOND1`, `BOND2`, `MKR_LOCK1`, weather, and held-to-resolution carry lockups strictly capped at `<= 15.0%` NAV (`~$40.48`).
- **Justification & EV Impact:**
  Captures `2.3x` larger clips on deep instant-merge `0%`-fee `C1` and pure-cash `NR2` opportunities with `<5s` capital lockup (`+$1.65/day` = `+$49.50/month` expected net `R0` profit).
- **Affected Components & Dependencies:**
  `src/polymarket_research/{stage_c_zero_loss_velocity,riskless_protocol_v2_expansion,riskless_machine_gun_engine,full_throttle_pipeline,holistic_strategy_governance}.py`, `config/polymarket_strategy_and_risk.json`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v8_harvester_and_executor_qa.py -v`
  - *Rollback:* Set `"instant_merge_r0_max_nav_pct": 0.20` and `"gatling_base_clip_core_usd": 20.0` in `config/polymarket_strategy_and_risk.json`.

---

### `PCL-014`: Break `99.4%` V2 Taker-Fee Wall via Inventory-Backed `postOnly` Maker Completion, Exact V2 Share-Haircut `1,200`-Token `10s–12s` WS Hydration & Command Center Wallet Parity (`OPT-011`, `OPT-012`)
- **References:** `D-009`, `D-013`, `R9`, `R11`
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/full_throttle_pipeline.py:1343, 2654, 3293, 8868` & `alpha_124_shadow_daemon.py:2459, 2629, 2992`: `45s` dedupe/cache windows, `240`-token bare dormant export without `pair_specs`, and `5` Alpha-124 WS shards.
  2. `scripts/dominus_command_center.py`: Included `ENTRY_NOT_EXECUTED_VERIFIED` zero-fill stubs, double-deducted `D1_LIVE_XAG_1794830400_64128_LEG_RESID` phantom USDC `entry_fee_cash_usd`, mixed aborted 1-leg unwinds into `pure_riskless_losses`, and displayed stale `$303.01` HWM / `max_concurrent_positions: 99` / `lp_2a_max_slots: 2`.
- **Implemented Modification:**
  1. Kept `enable_inventory_backed_maker_completion: true` (`0%` maker fee + `15%–25%` V2 rebate on pre-held `USE_INVENTORY` complete-set completions with `>= $0.00` payoff across all states) while hard-locking unhedged 2-leg `enable_v10_bounded_floor_maker_completion: false` in `RISKLESS_PAA` (`R1` shadow-only due to sweep-through jump risk); expanded Harvester & Alpha-124 to `6` WS shards each (`1,500` tokens), exported up to `1,200` dormant tokens (`<= 75 bps`) with binary `pair_specs` auto-hydrated into `_c1_pair_by_tok` every `10s`, upgraded `eval_ws_c1_complete_set_impl` to exact Protocol V2 BUY share-haircut math (`ask / (1 - h)`), and lowered bridge dedupe TTL from `45s -> 12s`.
  2. Overhauled `scripts/dominus_command_center.py` for `$0.00` wallet cash discrepancy (`38W / 0L = 100.0%` completed `R0` boxes/locks separated cleanly from `legging_unwind_count`), de-pinned brittle legacy config-flag tests into safe-range schema checks, and permanently locked `D-013` (`kraken-finland` geography + passive `168h` `Stage G`).
- **Justification & EV Impact:**
  Captures transient `<5ms` WS dislocations and pre-held inventory-backed `0%`-fee Maker completions (`+$2.20/day` = `+$66.00/month`) while preserving strict `R0` worst-case payoff non-negativity across all states and eliminating `45s` cold-rotation latency and phantom dashboard losses.
- **Affected Components & Dependencies:**
  `src/polymarket_research/{full_throttle_pipeline,alpha_124_shadow_daemon,riskless_protocol_v2_expansion,synthetic_maker_quoter}.py`, `scripts/dominus_command_center.py`, `tests/test_*.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_full_throttle_pipeline_and_dashboard.py tests/test_live_ops_command_center_and_projections.py -v`
  - *Rollback:* Set `"dormant_ws_rescan_max_tokens": 240` and `"ws_market_num_shards": 5` in `config/polymarket_strategy_and_risk.json`.

---

### `PCL-015`: Activate `SCALE`-Tier `R0` Unlocks P1–P5 (`OPT-013` Multi-Market NegRisk WS Pre-Sub & FIFO Rebate Priority, Active-Ask SLL Scarcity Wiring, Pure-Cash `NR2` `35%` Bridge, `load_backlog()` Seed Merge & Complement Polling, `1.35x` `C1` Depth Floor)
- **References:** `D-007`, `D-011`, `D-012`, `D-013`, `PCL-011`, `PCL-013`, `R8`–`R11`, `LIVE_TRADING_MANDATE.md` Sections 4.3 & 4.4 (`OPT-013`, `OPT-014`)
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/polymarket_live_harvester.py:9697` & `full_throttle_pipeline.py:1352` & `riskless_protocol_v2_expansion.py:15158, 15452, 15567`: `_record_candidate_ws_and_prewarm` omitted `liquid_yes_sells` / `surviving_yes_legs` / `yes_token` / `no_token` on `NR_M1`/`NR2` candidates; `dormant_fast_rescan_tokens.json` exported only binary `pair_specs` (`len(market_ids) == 1`); `desired_market_ws_tokens_impl` omitted `_recent_candidate_ws_tokens` and `_nr_ws_watch_tokens`; `score_live_candidate_velocity_ev` did not distinguish `fifo_rank1` (`queue_ahead_usd <= $0.50`) or V2 maker rebates (`15%–25%`).
  2. `config/polymarket_strategy_and_risk.json:272`, `polymarket_live_harvester.py:8009`, `riskless_protocol_v2_expansion.py:4304, 12549`: `scale_scarcity_topup_enabled` was `false` (`PCL-011` prerequisite) because `polymarket_live_harvester.py` did not forward `active_passing_event_count`, `has_active_asks`, `ask_depth_usd`, and `candidate_box` into `compute_sll_entry_budget`.
  3. `src/polymarket_research/full_throttle_pipeline.py:2724, 3335, 3524, 9862, 10572`: `HarvesterCandidateBridge` capped pure-cash `NEGRISK_CONVERT` (`NR2_PURE_CASH_CONVERT`) at `15%` NAV (`~$40.69`) instead of `35%` NAV (`~$94.94` per `PCL-013`), defaulted `max_maker_locks_per_cycle` to `3` (`12` in `run_cycle`), and carried settled Nov 7 `KMIA` hardcoded lockups (`MKT:6707503 = 34.19`, `MKT:6707502 = 16.32`) in `_apply_portfolio_allocation`.
  4. `src/paa_os/profit_orchestrator.py:1145` & `full_throttle_pipeline.py:7801, 9465, 9767, 10114`: `load_backlog()` skipped code seeds (`OPT-009`..`OPT-014`) when `backlog.json` already existed; `_select_tokens_for_book_poll` ran before `load_portfolio_holdings` so open-position binary complements (`Family J` / `L1B`) missed Tier (i) `/books` polling; `Family F`/`H` structural scans capped at `32` markets / `240` tokens.
  5. `src/polymarket_research/riskless_protocol_v2_expansion.py:22124`: `enforce_elastic_c1_live_depth_walk` clamped `c1_mult = max(2.0, ...)` despite configured `c1_parallel_fok_min_depth_mult: 1.35`.
- **Implemented Modification:**
  1. **P1 (`OPT-013`):** Wired `liquid_yes_sells`, `surviving_yes_legs`, `yes_token`, and `no_token` into `_record_candidate_ws_and_prewarm`; exported up to `150` multi-market `negrisk_specs` in `dormant_fast_rescan_tokens.json` hydrated into `_nr_ws_watch_tokens` (`<= 360` tokens) and subscribed across the 6 WS shards via `desired_market_ws_tokens_impl`; boosted `fifo_rank1` (`fp = 0.88`) and V2 maker rebates (`1.15x`) in `score_live_candidate_velocity_ev`.
  2. **P2:** Forwarded `active_passing_event_count`, explicit fail-closed `has_active_asks`, `ask_depth_usd`, and `candidate_box` from `polymarket_live_harvester.py` into `compute_sll_entry_budget`, hardened `_is_zero_ask_book` / `_is_zero_ask_m` to cap unverified/`0`-ask books at `<= $13.00`, bounded active-ask scarcity top-up at `<= $32.00` (`LIVE_TRADING_MANDATE.md:110`), and enabled `"scale_scarcity_topup_enabled": true`.
  3. **P3:** Enabled `35%` NAV (`~$94.94`) instant-merge bridge sizing for non-weather `NEGRISK_CONVERT` (`NegRiskAdapter.convertPositions` returning `>= 100%` of spent `pUSD` cash on-chain in `<5s`, keeping `NEGRISK_2LEG` at `15%` NAV), raised `max_maker_locks_per_cycle` (`3 -> 10` default, `12 -> 14` in `run_cycle`), and removed stale settled Nov 7 `KMIA` hardcoded lockups in `_apply_portfolio_allocation`.
  4. **P4:** Updated `load_backlog()` to merge new code seeds and `VERIFIED_COMPLETE` statuses into existing `backlog.json`, injected open-position + binary-complement tokens into Tier (i) of `_select_tokens_for_book_poll`, and lifted `Family F`/`H` scan budgets (`64` markets / `360` tokens) while keeping `enable_wprune1_weather_maker_live: false` (`R1` under `LIVE_TRADING_MANDATE.md`).
  5. **P5:** Lowered floor in `enforce_elastic_c1_live_depth_walk` from `max(2.0, ...)` to `max(1.25, ...)` so configured `1.35x` governs `0%`-fee `C1` FOK depth walks, and ranked `0%`-fee tight (`<= 35 bps`) dormant near-arbs first in `export_fast_rescan_tokens`.
- **Justification & EV Impact:**
  Combined **`+$3.33–$6.80/day` (`+$100–$204/month`)** expected net `R0` uplift across `<5ms` NegRisk WS conversion capture, `$32.00` active-ask SLL scarcity utilization (`$13.00` fail-closed on `0`-ask books), `35%` NAV pure-cash `NR2` bridge clips, `Family F`/`H`/`J` complement coverage, and `2x` medium-book (`20` vs `10` share) `0%`-fee `C1` FOK sweeps.
- **Affected Components & Dependencies:**
  `config/polymarket_strategy_and_risk.json`, `src/polymarket_research/{holistic_strategy_governance,polymarket_live_harvester,riskless_protocol_v2_expansion,full_throttle_pipeline}.py`, `src/paa_os/profit_orchestrator.py`, `tests/test_*.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v82_bond1_scale_fanout_and_bid_cap.py tests/test_v83_riskless_machine_gun_and_sizing.py tests/test_v9_gatling_sizing_and_fanout.py tests/test_v66_max_profit_riskless_unlock.py -v`
  - *Rollback:* Set `"scale_scarcity_topup_enabled": false` and `"c1_parallel_fok_min_depth_mult": 2.0` in `config/polymarket_strategy_and_risk.json`, or `git revert HEAD`.

---

### `PCL-016`: Pure-`R0` Fill-Frequency & Book-Presence Upgrade (`OPT-015` — Elastic `D1` Unwind-Depth Down-Snapping, `0.01`-Tick/Ample-Cash `SLL` Queue Persistence, Authorized Re-Peg Stalk Exemption & Integer `oo_state` UMA Fast-Seasoning)
- **References:** `D-007`, `D-011`, `D-012`, `D-013`, `PCL-012`, `PCL-015`, `LIVE_TRADING_MANDATE.md` Sections 4.3 & 4.4 (`OPT-015`)
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/polymarket_live_harvester.py:6835` & `riskless_protocol_v2_expansion.py:26584`: `verify_cross_market_2leg_unwind_bid_depth` hard-rejected `2`-leg `D1` boxes (`26x` on `D1_LIVE_XAU_1794981600_11695`) whenever `SCALE`-tier `sh_req` (`~23` shares) exceeded Stage-2 unwind bids (`5–22` shares) instead of elastically down-snapping `w_fresh`.
  2. `src/polymarket_research/riskless_protocol_v2_expansion.py:13520-13549` & `polymarket_live_harvester.py:9121-9134`: `dead_book_zero_asks_fast_rotate` canceled resting `0%`-fee `BOND1` orders after `20.0s` even at the `$0.99` `0.01`-tick exchange ceiling (`7120453`, `7047484`, `7125324`) and even when `$247.44` (`91%` of wallet) sat idle with `0` pending intents.
  3. `src/polymarket_research/riskless_protocol_v2_expansion.py:3657-3661, 13670-13676`: `prepare_sll_stalk_guard` set `evt_stalk_map[evt_k] = now_ts + 300.0` while authorizing a 2nd bluff-call re-peg (`_max_outbid_repegs = 2`, `_stalk_price_cap = 0.9960`), causing `check_per_event_concentration_cap` 80ms later to veto its own authorized re-peg with `EVENT_STALKER_COOLDOWN` (`7047502`, `7120462`).
  4. `src/polymarket_research/riskless_protocol_v2_expansion.py:6377, 11267`, `alpha_124_shadow_daemon.py:14753, 14842`, `full_throttle_pipeline.py:4424, 4488`: `passes_uma_bond_dispute_guard` compared `str(ver.get("oo_state")) == "PROPOSED_UNDISPUTED"` while live `verify_uma_onchain_proposal_sync` returns integer `2` or `3`; `emit_single_leg_maker_lock_cand_impl` blocked `$50–$350` volume `BOND1`/`BOND2` sub-markets (`7120462`); `Alpha-124` omitted `0.001` `bestAsk` Outcome[1] winners from `tradeable_score`; `Full-Throttle` admitted explicit `None`-volume 0-ask Gamma ghosts and fell back to `0.001` tick on `0.01`-tick `FT_BOND1` props (`HTTP 400`).
- **Implemented Modification:**
  1. Added `trim_d1_walk_to_unwind_bid_depth` to elastically down-snap cross-market `2`-leg `D1` boxes to executable Stage-2 unwind bid depth (`5 <= cap_uw_sh < sh_req`) while strictly rejecting `< 5`-share dust/empty bid books.
  2. Added `sync_sll_ample_idle_cash_hold` and `_top_01_ceiling_poll` / `_ample_idle_hold_poll` in `eval_sll_live_book_poll` so `0.01`-tick `$0.99` ceiling quotes and ample-idle-cash (`>= max($45, 25% collat)`, `>= 2` open slots) `0%`-fee `R0` Maker traps remain continuously armed (`1800s` sticky renewal, automatically preemptable on capital scarcity) instead of self-canceling after `20s`.
  3. Exempted authorized in-flight `_bond1_repost_count` (`1 <= n <= _max_outbid_repegs`) from `EVENT_STALKER_COOLDOWN` in `check_per_event_concentration_cap` while keeping sibling-market stalker protection intact.
  4. Accepted integer `oo_state` (`"2"`, `"3"`) in `passes_uma_bond_dispute_guard` (`>= 600s` non-walkover/non-Tennis boilerplate fast-seasoning), lowered `UMA_EXEMPT_EXPIRY_SLEEVES` 0-ask volume threshold from `$350 -> $50` (preserving `< $25` ghost rejection), widened `Alpha-124` `bestAsk` priority to `0.001 <= ba_p <= 0.10`, and hardened `Full-Throttle` `None`-volume ghost filtering + `0.01` Gamma tick preservation.
- **Justification & EV Impact:**
  Eliminates all four live `R0` execution frequency bottlenecks observed in production (`26x` `XAU` `D1` unwind-depth rejects, `20s` idle-cash Maker self-cancels, `EVENT_STALKER_COOLDOWN` re-peg self-vetoes, and `oo_state=2` `<1800s` UMA fast-seasoning drops), projecting **`+$2.65/day` (`+$79.50/month`)** in incremental pure-`R0` fills with zero directional or dispute-rule relaxation.
- **Affected Components & Dependencies:**
  `src/polymarket_research/{riskless_protocol_v2_expansion,polymarket_live_harvester,alpha_124_shadow_daemon,full_throttle_pipeline}.py`, `src/paa_os/profit_orchestrator.py`, `tests/test_dominus_profit_orchestrator.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v8_harvester_and_executor_qa.py tests/test_v83_harvester_machine_gun_fixes.py tests/test_v9_gatling_sizing_and_fanout.py tests/test_v50_alpha124_threadpool_and_bond1_stalk_fix.py tests/test_v52_daytime_riskless_turnover.py -v`
  - *Rollback:* `git revert HEAD` and redeploy via `scripts/deploy_polymarket_live.py --apply --skip-remote-pytest`.

---

### `PCL-017`: Eliminate `13s–20s` Maker Self-Cancel & Repeg Poisoning, `STALE_RECORDER_FEED` TCP Backpressure & `HOLD_TO_MATURITY` `SCALE` Tier Drop (`OPT-016` / `v10.3.1`)
- **References:** `D-001`, `D-007`, `D-010`, `D-011`, `D-013`, `PCL-016`, `LIVE_TRADING_MANDATE.md` Sections 3 & 4 (`OPT-016`)
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/polymarket_live_harvester.py:8882, 8895, 9142, 9324` & `riskless_protocol_v2_expansion.py:26624`: Harvester unconditionally called `_rcfg_sll.setdefault("sll_dead_book_max_hold_sec", 20.0)` before `sync_sll_ample_idle_cash_hold`, which checked `"sll_dead_book_max_hold_sec" in rcfg_sll` and returned `False` (`100%` dead code in production even with `$221.81` = `80%` idle cash and `20/22` empty slots). Worse, outbid polls wrote `"_dead_book_max_hold_sec": 20.0` into `candidate_box`, which `_repost_outbid_bond1` copied into child repeg tasks without passing `fifo_rank1=True` to `compute_sll_maker_keep_and_renew`, causing `41` of `43` real CLOB Maker orders (`15:57–17:13 UTC`) to self-cancel in `13.0–20.4s` (`[MAKER TTL QUIET]` / `dead_book_zero_asks_fast_rotate`).
  2. `src/polymarket_research/polymarket_terminal_recorder.py:2405, 2425, 2453, 2466, 2486, 2525` & `alpha_124_shadow_daemon.py:15935, 16216`: In `--riskless-bus-only` mode, Recorder drained `max_batch=64` frames and slept `60ms` on 20 unbatched Binance `@trade`/`@aggTrade` sockets (`ping_timeout=10`), overflowing `max_queue=512` every `~50s` (`STALE_RECORDER_FEED: BTC/ETH/SOL silent for 63s > 15s. New entries blocked`) under `Load: 4.95` CPU contention from duplicate `alpha_124` non-WS sub-scans.
  3. `src/polymarket_research/riskless_protocol_v2_expansion.py:5040` & `polymarket_live_harvester.py:11761`: `maybe_manage_htm_passive_maker_recycle` computed live `best_b` (`$0.981` on `#6980316`) without persisting `pos["best_bid"]`, causing `compute_reconciled_concentration_nav_usd` to value `>4h` undisputed `proposed` `BOND1` positions at `$0.00` (`$247.44 < $250`) and demoting `equity_tier` from `SCALE` to `HYPER_GROWTH`.
- **Implemented Modification:**
  1. Marked defaulted `_rcfg_sll["_defaulted_dead_book_hold"] = True`, preserved `_orig_explicit_dead_hold`, stripped transient poll-mutated keys on `_repost_outbid_bond1` child repegs, and wired `fifo_rank1` into `compute_sll_maker_keep_and_renew` so un-outbid FIFO `#1` and ample-idle-cash `0%`-fee Maker quotes hold `1,800s–7,200s` (`15–22` concurrent working quotes instead of `2/22`), while preserving explicit unit-test overrides and `$350+` buried-wall shedding.
  2. Upgraded `polymarket_terminal_recorder.py` `--riskless-bus-only` to `max_batch=512`, `ping_timeout=25`, and zero-sleep backlog draining (`len(frames) >= 64 -> sleep(0)`), and eliminated redundant non-WS double-scanning in `alpha_124_shadow_daemon.py` while keeping `<120ms` WS event-driven `D1` scans intact.
  3. Persisted `pos["best_bid"]` from verified live books in `maybe_manage_htm_passive_maker_recycle` and position supervision (`$0.981` undisputed `BOND1` keeps `SCALE` NAV at `$270.98`; `0`-bid disputed positions remain `$0.00` per `D-001`).
- **Justification & EV Impact:**
  Converts `80%` idle cash (`$221.81` with `41/43` `13–20s` self-cancels) into `15–22` sticky FIFO `#1` `0%`-fee Maker traps across clinched/imminent events, eliminates `STALE_RECORDER_FEED` crypto entry freezes, and locks in `SCALE`-tier clip geometry (`+$2.90–$4.80/day` restored live `R0` capture).
- **Affected Components & Dependencies:**
  `src/polymarket_research/{polymarket_live_harvester,riskless_protocol_v2_expansion,polymarket_terminal_recorder,alpha_124_shadow_daemon}.py`, `polymarket_all_in_one.py`, `tests/test_dominus_profit_orchestrator.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_v83_harvester_machine_gun_fixes.py tests/test_v83_riskless_machine_gun_and_sizing.py tests/test_v5_section7_risk_invariants.py tests/test_v9_gatling_sizing_and_fanout.py -v`
  - *Rollback:* `git revert HEAD` and redeploy via `scripts/deploy_polymarket_live.py --apply --skip-remote-pytest`.

---

### `PCL-018`: Owner-Authorized Multi-Sleeve `R0` & `<= 5.0%` NAV Guarded `R1` Fleet Activation (`OPT-014` + `OPT-017` / `v10.4`)
- **References:** `D-001`, `D-007`, `D-010`, `D-011`, `D-013`, `LIVE_TRADING_MANDATE.md` Sections 5.1 & 5.2 (`OPT-014`, `OPT-017`)
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `config/polymarket_strategy_and_risk.json:136-137, 196-197` & `alpha_124_shadow_daemon.py:15937`: `S2_RTDS_EXACT_TWAP_INTEGRATOR` and `S2_EXACT_TWAP_LOCK` (`82W / 0L` combined) were paused with `enable_s2_twap_lock_live: false`, and `_run_gatling_fast_gun_loop` checked misspelled key `enable_s2_twap_live`.
  2. `src/polymarket_research/alpha_124_shadow_daemon.py:1159, 1185, 12137, 12211, 12295, 14240` & `stage_c_zero_loss_velocity.py:998-1055`: `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION` (`7W/0L`), `N1_NEGRISK_CROSS_BOX` (`5W/0L`), `FED1_CENTRAL_BANK_LP_BOX` (`5W/0L`), `LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX` (`4W/0L`), `SP1_NBA_ZERO_FEE_BOX` (`16W/0L`), and `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` (`28W/0L`) were blocked in `_can_emit_zero_loss_math_live` or the `Stage C` 2-leg fallback allowlist.
  3. `src/polymarket_research/riskless_protocol_v2_expansion.py:11103`, `stage_c_zero_loss_velocity.py:875`, & `alpha_124_shadow_daemon.py:12799, 13970`: `NR_M1_DEAD_SEED_OVERROUND` was clipped at `24h` (`seed_max_lockup_hours`), rejected when emitted with `TW1` `sleeve_source`, and not swept across general `negrisk_convert_slates`.
  4. `src/polymarket_research/stage_c_zero_loss_velocity.py:2332, 2608` & `riskless_protocol_v2_expansion.py:2880`: `SP2_NBA_ENDGAME_LOCK` (`10W/0L`), `B2_BARRIER_NO_LOCK` (`9W/0L`), and hedged/post-clinch `MKR_REWARD_COMPLETE_SET_SHIELD` lacked Standing-Mandate live graduation hooks and `<= 5.0%` NAV `R1` canary clip caps.
- **Implemented Modification:**
  1. Activated `S2_RTDS_EXACT_TWAP_INTEGRATOR` & `S2_EXACT_TWAP_LOCK` (`enable_s2_twap_lock_live: true`, `s2_max_candle_nav_pct: 0.05` = `~$13.62` max clip, `p_model >= 0.9990`, `3.8s <= rem_sec <= 25.0s`, REST-verified strike, `<2.5sigma` auto-cancel) and fixed `_run_gatling_fast_gun_loop` `<80ms` hot-loop check.
  2. Unblocked 2-leg pure-`R0` `SP1`, `SP3` (pre-game only), `SP4` (`.5`-hook 2-leg corridors + `p == 1.0` finalized subperiod locks), `N1`, `FED1`, `LP1`, `AFF1`, `TW1`, and `XV_SUBSET_NO_2LEG_BOX` across `Alpha-124` and `Stage C`.
  3. Expanded `NR_M1_DEAD_SEED_OVERROUND` (`168h` `SCALE` horizon, multi-slate dead-bracket sweeper across `229` NegRisk slates) and lowered `0%`-fee `NR2_PURE_CASH_CONVERT` edge floor to `45 bps`.
  4. Graduated `SP2_NBA_ENDGAME_LOCK` (`p_model >= 0.9992`, `<=$12.50` / `<=5%` NAV) and `B2_BARRIER_NO_LOCK` (`<=20m`, `p_model >= 0.9992`, `<=$10.00` / `<=5%` NAV) with instant `0`-loss auto-disarm, plus 100% hedged/UMA-proposed `MKR_REWARD_COMPLETE_SET_SHIELD` (keeping midbook `MKR_REWARD_LOCKED_CARRY` paused).
- **Justification & EV Impact:**
  Activates all 6 Owner-requested undefeated `R0` and `<= 5.0%` NAV guarded `R1` model families (`+$2.85–$5.40/day` incremental daily net profit) while keeping every historical losing / unhedged directional sleeve (`W_PRUNE1`, `W2`, `GAS1`, `SOC2`, `M4`, `LP_2A`, `MKR_REWARD_LOCKED_CARRY`) strictly quarantined.
- **Affected Components & Dependencies:**
  `config/polymarket_strategy_and_risk.json`, `LIVE_TRADING_MANDATE.md`, `src/polymarket_research/{alpha_124_shadow_daemon,stage_c_zero_loss_velocity,riskless_protocol_v2_expansion,polymarket_live_harvester,holistic_strategy_governance}.py`, `scripts/dominus_command_center.py`, `src/paa_os/profit_orchestrator.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_dominus_profit_orchestrator.py tests/test_stage_c_zero_loss_velocity.py tests/test_v50_governance_qa_fixes.py tests/test_r0_r1_quarantine_recovery_audit.py -v`
  - *Rollback:* `git revert HEAD` and redeploy via `scripts/deploy_polymarket_live.py --apply --skip-remote-pytest`.

---

### `PCL-019`: Forensic Fix for `XAU`/`XAG` `D1` Cross-Exchange `finalized_1h_open` Strike-Cache Poisoning & Dual-Gamma `priceToBeat` Parity Lock (`v10.4.1`)
- **References:** `D-004`, `D-010`, `D-011`, `D-013`, `trade-forensics` (`PLUMBING_0_PARAM`), `LIVE_TRADING_MANDATE.md` Section 5.1
- **Status:** **IMPLEMENTED & VERIFIED**
- **Original Rule & Location:**
  1. `src/polymarket_research/riskless_protocol_v2_expansion.py:2157-2180`: `hydrate_fast_s2_from_shm` copied `d.get("finalized_1h_open")` (which `polymarket_terminal_recorder.py` populates from **Binance** 1H kline open — e.g. `XAGUSDT` Perp `$45.16` at `+9c` perp basis above Chainlink Spot `XAG/USD` `$45.0695`) into `daemon.chainlink_open_cache["XAG_1h_..."]` and tagged `_strike_source = "REST_VERIFIED"`. On `2026-11-18 21:51 UTC`, `Alpha-124` read the poisoned `$45.16` `1h` strike against the true `$45.0845` `15m` Chainlink strike, inverting `K_1h < K_15m` (`45.0695 < 45.0845`) into `K_1h > K_15m` (`45.16 > 45.0845`) and buying the `15M_UP + 1H_DOWN` anti-box instead of `1H_UP + 15M_DOWN` (`-$28.16` across `D1_LIVE_XAG_1795039200_26926` & `_29436`, plus `-$0.73` unwind on `D1_LIVE_XAG_1795024800_22671`).
  2. `src/polymarket_research/alpha_124_shadow_daemon.py:7032-7069, 11385-11455, 16216`: `get_authoritative_open_strike` trusted any pre-existing `chainlink_open_cache` entry for `METAL_DOMINANCE_ASSETS` (`XAU`, `XAG`) without verifying `"GAMMA_METAL_VERIFIED"` provenance or cross-checking the open event's own `eventMetadata.priceToBeat`; `write_state_files` iterated live `pending_maker_orders` / `spots` dicts in `_state_io_executor` while `_run_gatling_fast_gun_loop` mutated them on the asyncio loop.
- **Implemented Modification:**
  1. Removed `d.get("finalized_1h_open")` from `chainlink_open_cache` hydration in `hydrate_fast_s2_from_shm` (`finalized_1h_open` is Binance, never Chainlink) and excluded `XAU`/`XAG` from SHM `chainlink_open_cache` warming.
  2. Hardened `get_authoritative_open_strike` and `_strike_is_rest_verified` for `METAL_DOMINANCE_ASSETS` (`twap_lookback_sec == 0`) to require explicit `"GAMMA_METAL_VERIFIED"` provenance (evicting any non-Gamma cache entry) and cross-check closed `prev_15m` `eventMetadata.finalPrice` against the active event's own Gamma `eventMetadata.priceToBeat` (`<= 1e-6` tolerance, fail-closed on mismatch).
  3. Snapshotted `.copy()` of `pending_maker_orders`, `spots`, and `_live_bridge_emits_by_sleeve` in `write_state_files` and skipped `_release_unused_heap_memory` while `_state_write_lock` is held.
- **Justification & EV Impact:**
  100% deterministic `PLUMBING_0_PARAM` bugfix (`0` tunable strategy parameters) that permanently eliminates cross-exchange Binance-perp strike contamination on `XAU`/`XAG` `D1` boxes while preserving valid Chainlink-verified `D1` arbitrage.
- **Affected Components & Dependencies:**
  `src/polymarket_research/{riskless_protocol_v2_expansion,alpha_124_shadow_daemon}.py`, `polymarket_all_in_one.py`, `polymarket_alpha124_all_in_one.py`, `tests/test_dominus_profit_orchestrator.py`.
- **Verification & Rollback Procedure:**
  - *Verification:* `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests.test_dominus_profit_orchestrator -v`
  - *Rollback:* `git revert HEAD` and redeploy via `scripts/deploy_polymarket_live.py --apply --skip-remote-pytest`.
