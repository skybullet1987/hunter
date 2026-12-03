# DOMINUS v10.0 — Autonomous & Multi-Agent Continuity Manual (`AGENTS.md`)

**Campaign Standard:** DOMINUS v10.0 Supreme Profit & Operational Freedom (Overhaul Deliverable)  
**Last Reconciled:** `2026-11-16 UTC`  
**Governance Standard:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `HYPER_GROWTH` ($100 <= NAV < $250; SCALE resumes at $250), Jurisdiction Gate = `CA-ON`)  
**Local Workspace:** `C:\Users\Anton\source\repos\Dominus` (Local Python: `"C:\Program Files\LibreOffice\program\python.exe"`)  
**Production Host:** `ssh kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, `2` vCPU / `3,907 MiB` physical RAM, **`MemorySwapMax=0B`**)  
**Reconciled Financial Anchor (`2026-12-01 03:12 UTC`, on-chain `balanceOf` verified):** **`$178.816641` Liquid `pUSD`** + `4` open `B2_BARRIER_NO_LOCK` NO positions (`$31.44` mark-to-bid) | `0` Active Disputes | Floor NAV = Mark-to-Bid NAV = **`$210.26`**, Book Equity `$209.94`.
> Historical anchor `$263.94` (`2026-11-16`) is SUPERSEDED: net `-$53.65` since (LP_2A burst 11-22..24, D1 losses 11-18), no external flows after 11-15. Note: `execution_control_plane_status.json` reported wallet CASH as equity until the 2026-11-30 harvester attribute fix (see `scratch/nav_reconciliation.md`).

---

## 1. Purpose & Immediate Session Bootstrap Protocol

Any future human-paired coding agent, swarm worker, forensic auditor, or PAA OS session MUST reconstruct ground truth in `<60` seconds before touching a single line of code or issuing any execution command:

1. **Read Reconciled State & Supreme Charter First (Zero Guessing):**
   - [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) — Tier 0 Supreme Operational Charter documenting approved accounts, venues, capital ceiling, leverage (1.0x), and standing R0 live trading authorization.
   - [PROJECT_STATE.md](file:///C:/Users/Anton/source/repos/Dominus/PROJECT_STATE.md) — Exact on-chain wallet cash (`$263.94`), converged NAV, natural UMA closure of the 4 KMIA positions, closed ledger records, and machine gun cgroup prioritization.
   - [DECISIONS.md](file:///C:/Users/Anton/source/repos/Dominus/DECISIONS.md) — Active binding architectural & safety decisions (`D-001`..`D-017`).
   - [POLICY_AND_PERFORMANCE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_AND_PERFORMANCE_AUDIT.md) — Complete 26-policy and 44-restriction performance and economic impact audit.
   - [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md) — Permanent 7-field change ledger tracking all policy and configuration modifications (`PCL-001`..`PCL-039`).
2. **Verify Zero-Trust Diff Gate Before Any Commit or Promotion:**
   - Every candidate change MUST pass [`PermissionGate.inspect_candidate_diff`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py#L316-L363) == `(True, [])` unless accompanied by an authorized operator approval JSON in `data/polymarket/paa/approvals/`.

---

## 2. Multi-Agent Swarm & PAA OS Architecture

### 2.1 Specialist Swarm Roles & Functional Domain Separation
To prevent concurrent edit collisions, conflicting state modifications, and Goodhart self-certification, Dominus separates operational domains:

| Role / Domain | Core Responsibilities & Objectives | Canonical Deliverables & Owned Modules |
| :--- | :--- | :--- |
| **`@coordinator` (Lead Orchestrator)** | Swarm coordination, milestone sequencing, cross-branch merge synchronization, owner alignment | Cross-milestone orchestration board & handoff synthesis |
| **`@policy-governance` (Worker M1)** | Policy overhaul, standing mandate enforcement, change ledger tracking, continuity documentation | [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md), [POLICY_AND_PERFORMANCE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_AND_PERFORMANCE_AUDIT.md), [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md), [AGENTS.md](file:///C:/Users/Anton/source/repos/Dominus/AGENTS.md) |
| **`@repository-arch` (Worker M2)** | AST cleanliness, dependency pruning, single source of truth consolidation, canonical file registry | `SYSTEM_ARCHITECTURE_MAP.md`, `CANONICAL_FILE_REGISTRY.md`, `IMPLEMENTATION_CHANGELOG.md` |
| **`@quant-research` (Worker M3)** | R0 arbitrage activation (`CAL1`/`COND1`), dynamic sizing logic, model registry, opportunity discovery | `MODEL_AND_STRATEGY_REGISTRY.md`, `ORDER_SIZING_AND_CAPITAL_AUDIT.md`, `PROFITABILITY_AND_OPPORTUNITY_REPORT.md` |
| **`@microstructure` (Worker M4)** | Latency benchmarking, maker queue priority, atomic settlement recovery, production readiness | `EXECUTION_AND_MICROSTRUCTURE_AUDIT.md`, `PRODUCTION_READINESS_REPORT.md` |
| **`@qa-adversarial` (Worker M5)** | stdlib `unittest` test suite unification, adversarial stress tests, independent accounting validation | `QA_AND_ADVERSARIAL_TEST_REPORT.md`, unified test suites |

### 2.2 Runtime PAA Autonomous Operating System (`src/paa_os/`)
On production host `kraken-finland`, isolated background services execute deterministic governance and telemetry:
- [`PAADirector`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/director.py) (`15m` + `.path` trigger) — Backlog management, task queue dispatching, and telemetry synthesis.
- [`PAAMonitor`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/monitor.py) (`1m`) & [`PAAIndependentSupervisor`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/monitor.py#L548-L660) (`2m`) — Process liveness monitoring and self-healing (honoring `PAA_MASTER_STOP`).
- [`PAAAccountant`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/accountant.py) — Continuous on-chain reconciliation of `pUSD` and ERC-1155 tokens against `live_harvester_state.json`; fails closed if discrepancy > `$1.50` or `0.75` shares.
- [`PermissionGate`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py#L126-L363) & [`DeploymentController`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py#L228-L774) — Enforce Zero-Trust diff validation, protected-file locks, canary compile checks, and standing R0 promotion gates.

---

## 3. Authoritative Financial, Wallet & Ledger Baseline (`2026-11-16 UTC`)

Real on-chain state strictly governs all accounting; never confuse simulated shadow telemetry with realized wallet cash:

- **Funder Beacon Proxy (`sig_type=3`, Safe / `POLY_1271`):** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`  
  Holds **`$263.941518` (~`$263.94`) liquid `pUSD`** (`$0.000000` discrepancy vs `live_bankroll`, `onchain_verified = True`).
- **Signer EOA (`sig_type=0`):** `0x9703b71686219d34869e8fb89a93263f9e0d50a5`  
  Holds **`~41.78 POL`** (`~$3.70` gas reserve) for Polygon transaction signing. Relayer V2 handles gasless meta-transactions.
- **Three NAV Definitions Fully Converged (`$0.00` Disputed Haircut Gap):**
  1. **True Worst-Case Guaranteed-Floor NAV:** **`$263.94`** (`$263.941518` liquid cash + `$0.00` haircuts across `0` open positions).
  2. **Mark-to-Bid Liquidation NAV:** **`$263.94`** (`$263.941518` liquid cash + `$0.00` mark-to-bid value across `0` open positions).
  3. **Persisted Book Equity (`total_account_equity`):** **`$263.94`** (`$263.941518`).
- **Operating Equity Tier:** **`HYPER_GROWTH`** at `$210.26` NAV (fell below `$250` SCALE on 11-22; historical: cleared `$100`, `$125`, `$140`, `$150` `M3.2`, and `$253` `Stage G` milestones at Day 0).
- **Closed-Ledger Historical Track Record:**
  - **Pure-Riskless Filled Trades:** `77W / 0L` (`100.0%` win rate), **`+$17.9281`** verified net P&L (`$0.5825` fees, `$867.79` notional).
  - **Retired Directional Sleeves:** `30W / 11L`, **`-$73.3385`** net P&L (`SLEEVE_1_SUBHOURLY_15M`, `SLEEVE_1_CORE_302`, `SOC2_EXACT_SCORE_2D_LATTICE` — all permanently disabled in live production).
  - **Combined On-Chain P&L:** **`-$55.4104`** realized trading P&L + `+$236.82` external deposits = **`$263.94`** liquid cash.
- **Cost Accounting Standard (Requirement R3):** Hosting and VM expenses are excluded from trading profitability calculations and opportunity hurdles; active maker quoting (`15.12 bps/hr` realized) is evaluated purely net of exchange fees, slippage, and research AI spend.

---

## 4. Mandatory Non-Overridable Safety & Operational Rules

### Rule 1 — Historical Resolution of Nov 7 `KMIA` Positions (`D-001` Archived / Codified Principle)
- **Historical Settlement:** On `2026-11-14 15:35:00–15:51:23 UTC`, UMA DVM finalized and resolved markets `6707502` and `6707503`, naturally settling all 4 historical Nov 7 `KMIA` positions (`$50.51` cost basis) with **`0` forced distress sales, `0` manual unwinds, and `0` trading halts**. `D-001` was honored 100% and is archived as `HISTORICALLY_CONCLUDED_SETTLED`.
- **Permanent Codified Principle:** If any future live position enters `umaResolutionStatus == "disputed"`, autonomous agents MUST protect the position from distressed liquidation (`0.2c–0.3c` bids) until natural on-chain settlement, valuing it at `$0.00` in worst-case floor metrics without freezing unaffected zero-loss sleeves.

### Rule 2 — `3,907 MiB` Swapless `kraken-finland` Host Protection (`D-010`)
- `kraken-finland` enforces `MemorySwapMax=0B` (`0` bytes swap) across all trading and shadow units.
- **NEVER run `pytest`, heavy backtests, or multi-hundred-MB Python scripts on `kraken-finland`** — heavy test suites trigger kernel `oom-kill` against live daemons.
- Run all unit and integration tests locally on Windows using standard library `unittest`:
  ```powershell
  & "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
  ```

### Rule 3 — Zero-Trust Security & Standing R0 Deployment Authorization (`D-002`, `D-003`, `D-011`, R7, R10)
- **Immutable Anti-Tampering:** Anti-self-approval on `data/polymarket/paa/approvals/`, subprocess credential stripping (`SENSITIVE_SIGNING_ENV_KEYS`), and `forbidden_diff_patterns` are unconditionally non-overridable.
- **16 Protected Files ([paa_autonomy_config.json](file:///C:/Users/Anton/source/repos/Dominus/config/paa_autonomy_config.json#L98-L115)):** Autonomous workers must not edit `.env`, `src/paa_os/{permissions,zero_trust,builder_and_deployer,accountant}.py`, `src/polymarket_research/{cross_venue_shadow_deployment_gates,cross_venue_unblock_and_certification,execute_approvals,setup_polymarket_account}.py`, `config/paa_master_mandate.md`, `config/paa_autonomy_config.json`, or `config/policies/*` directly without following the staged proposal workflow.
- **Standing Live Authorization for Validated R0 Improvements:** Per the Owner's standing mandate in `ORIGINAL_REQUEST.md` (Requirements R7, R10) and Decision `D-011`, validated R0 engineering improvements, plumbing bugfixes, and risk-tightening hot reloads that pass all 6 deployment gates are authorized for autonomous deployment without per-order human approval.

### Rule 4 — Risk, Forensics, Concentration & Permanent Geography/Cross-Venue Invariants (`D-004`..`D-008`, `D-013`, `LIVE_TRADING_MANDATE.md`)
- **3-Verdict Forensic Wall:** Every settled loss must be classified via `audit_losing_trades.py` as `EXPECTED_LOSS`, `BUG_FIXED` (`PLUMBING_0_PARAM`), or `PARAM_WFO_REQUIRED` (queued to Purged WFO; never auto-tweaked live).
- **Correlated Carry Concentration vs. Instant-Merge `R0` Decoupling (`D-007` / `PCL-013`):** Enforce `<= 15.0%` reconciled NAV (`~$40.48` at `$269.85`) per correlated event/weather station across all `BOND1`/`BOND2`/`MKR_LOCK1`/weather/held carry lockups; zero-oracle-wait instant-merge `0%`-fee `C1` (`mergePositions`) and pure-cash atomic `NegRiskAdapter` conversions (`NR2_PURE_CASH_CONVERT`, `NR_M1_DEAD_SEED_OVERROUND`) scale up to `35.0%` NAV (`~$94.45`, `>= 1.50x` L2 depth, `max(4% NAV, $20.00)` cash reserve).
- **Leverage Invariant:** Strictly `1.0x` (zero leverage, zero borrowing, zero debt).
- **Multileg Quarantine:** Sequential `>= 3`-leg CLOB bundles remain quarantined below `$500` NAV unless atomic on-chain (`NegRiskAdapter.convertPositions` / `splitPosition`) or wallet-inventory-backed.
- **Permanent Host Geography (`D-013`):** Host geography is FIXED permanently on `kraken-finland` (`europe-north1-b`) because UK (`eu-west-2`) and surrounding EU countries are Polymarket geo-blocked. Never suggest migrating to UK/blocked EU regions; optimize specifically for `~30ms`-tolerant Polymarket edges (FIFO `#1` `0%`-fee Maker locks, fillable `96.5%–98.5%` guarded `R1` `SP2`/`B2` bands, cross-strike/cross-market `D1`/`CAL1`/`COND1`/pre-game `SP3`/`B3` dominance boxes with `d1_max_box_cost_net = 0.985`, and atomic CTF/NegRisk conversions).
- **100% Polymarket Focus, `Stage G` Retirement & `PCL-039` Sleeve Status (`D-013` / `D-014` / `PCL-030` / `PCL-039`):** Per Owner directive (`2026-11-22`), secondary exchanges and ON/CA (`polymarket-cross-venue-shadow.service` & `polymarket-cross-venue-shadow-watchdog.timer`) are permanently stopped and disabled to dedicate 100% of host CPU/RAM to Polymarket. Per `PCL-039`, `LP_2A` (`Fam L`) and `S2` live quoting are **PAUSED** (`enable_v8_lp_2a_cover_floor_complete_set = false`, `v8_lp_2a_allow_managed_loss_quoter = false`, `freeze_domain_a_auto_graduation = true`, `enable_s2_twap_lock_live = false`, locked in `PermissionGate` `lock_false_k`) and Domain B (`18_B1`/`19_B2`/`24_B3`) is **RETIRED** (`enable_domain_b_rebate_maker_live = false`). Guarded `R1` sleeves (`SP2` / `B2`, `<= 3.0%` NAV / `$7.50` clip cap) share a unified UTC daily loss circuit breaker (`$7.50` net drawdown / `$12.00` gross loss / `3` losses per sleeve/day -> halts ONLY `R1`+`Fam L` until `00:00 UTC` while pure-`R0` continues uninterrupted). `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` is permitted R0 pre-game while `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE` remains paused. Zero live orders routed to secondary venues or restricted regions.

---

## 5. Canonical Repository Module & Command Map

| Subsystem | Key Files | Standard Verification / Operator Command |
| :--- | :--- | :--- |
| **Supreme Live Trading Mandate** | [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) | Authoritative Tier 0 Charter (Accounts, capital ceiling, exposure limits, R0 standing authorization) |
| **Policy Audit & Change Ledger** | [POLICY_AND_PERFORMANCE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_AND_PERFORMANCE_AUDIT.md), [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md) | Verifies 26-policy audit, 44 restrictions, and permanent change ledger (`PCL-001`..`PCL-039`) |
| **Unified Execution Control Plane (`D-015`)** | `execution_control_plane.py`, `sleeve_registry.py`, `market_math_and_ticks.py`, `domain_b_rebate_maker_live.py` | `python scripts/verify_prod_runtime_contracts.py` (`<3s/<50 MiB` Tier-1 contract check; oversight telemetry at `data/polymarket/execution_control_plane_status.json`) |
| **Live Harvester & Riskless Engine** | `polymarket_live_harvester.py`, `polymarket_live_executor.py`, `riskless_protocol_v2_expansion.py`, `stage_c_zero_loss_velocity.py`, `holistic_strategy_governance.py` | `python scripts/deploy_polymarket_live.py --dry-run` (expanded Tier-0 QA gate + manifest + `riskless_only_mode == True`; `<1 MB` bundle caps retired per `D-016`) |
| **Shadow Daemons & Auto-Graduation (`D-015`)** | `alpha_124_shadow_daemon.py`, `polymarket_terminal_recorder.py`, `scripts/shadow_rewards_arena.py`, `scripts/evaluate_shadow_rewards_graduation.py`, `scripts/auto_graduate_shadow_winners.py` | `python -m unittest tests/test_shadow_prod_parity_and_autograd_e2e.py -v` (runtime overlay at `data/polymarket/auto_grad_config_overlay.json`) |
| **PAA OS, Forensics & Emergency CLI** | `paa_cli.py`, `audit_losing_trades.py`, `paa_flat_harvester_redeploy_once.py`, `dominus_command_center.py` | Pause autonomy: `python scripts/paa_cli.py emergency-stop --reason "..."`<br>Full trading halt + CLOB cancel: `python scripts/paa_cli.py emergency-stop --include-trading --reason "..."`<br>Resume: `python scripts/paa_cli.py resume [--include-trading]` |
| **Staged Owner Control Package** | `paa_staging/proposals/v50_owner_control_package/` | `python paa_staging/proposals/v50_owner_control_package/apply_or_rollback_owner_package.py --verify-dry-run` |

---

## 6. Milestone Progression & Operational Roadmap

1. **Current Operating Tier — SCALE Compounding (`$263.94` Reconciled NAV):**
   - Maximize high-turnover `0%`-fee mergeable `C1`, `D1`, `CAL1`, `COND1`, `NR_M1`/`NR2`, and `<=2h` `BOND1` velocity (`>= 15 bps/hr`).
   - Sizing parameters operating under `SCALE` tier: `$22.00` D1 clip, `$20.00` C1 clip, `$13.00` SLL zero-ask maker anchor, 7 FIFO Rank #1 maker slots.
   - Decoupled ruin floor active at `$30.00` (`+$233.94` headroom).
2. **Next Milestone — `$500+` Undisputed Reconciled NAV (`Stage G` & Atomic Multileg):**
   - Review 168h uncontaminated Stage G certification data; evaluate atomic multi-leg bundles (`NegRiskAdapter.convertPositions`).
   - Evaluate `CA-ON`-legal regulated venues (`ForecastEx / IBKR Canada` + `STX Ontario` executed from `CA-ON`).
   - Corporate offshore KYB outlays remain deferred until `>= $10,000` NAV (`R-31`).
3. **Continuous 6-Hour Autonomous Optimization Cycle & Canonical `ops/autonomy/` State (Requirement R11 / `D-012`):**
   - Canonical persistent mission state lives in [`ops/autonomy/`](file:///C:/Users/Anton/source/repos/Dominus/ops/autonomy/AUTONOMY_CHARTER.md) (`AUTONOMY_CHARTER.md`, `ORCHESTRATION_STATE.md`, `IMPROVEMENT_BACKLOG.md`, `DECISION_LEDGER.md`, `PERFORMANCE_BASELINE.md`, `CYCLE_HISTORY.md`, `AGENT_REGISTRY.md`, `POLICY_CHANGE_LEDGER.md`, `BLOCKERS_AND_DEPENDENCIES.md`).
   - Managed by [`profit_orchestrator.py`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/profit_orchestrator.py) (`DominusProfitOrchestrator`, `DominusOptimizationSupervisor`, `AtomicMissionLock`) and CLI entrypoints `python scripts/paa_cli.py autonomy-cycle [--sync-remote]` / `autonomy-status`.
   - Scheduled every 6 hours via Antigravity Automation (`CRON_TZ=America/Toronto 0 */6 * * *`, `pro` model) + 24/7 deterministic `kraken-finland` PAA timers (`six_hour_eval_interval_sec: 21600`), guided by [`.agents/skills/dominus-profit-orchestrator/SKILL.md`](file:///C:/Users/Anton/source/repos/Dominus/.agents/skills/dominus-profit-orchestrator/SKILL.md).
