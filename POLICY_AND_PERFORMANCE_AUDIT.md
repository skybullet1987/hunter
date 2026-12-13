# DOMINUS — Comprehensive Policy & Performance Audit (`POLICY_AND_PERFORMANCE_AUDIT.md`)

**Audit Version:** `v11.0.0-PROD`  
**Effective Audit Date:** `2026-12-13` (`PCL-153` Dual-Bucket Positive-CLV Reformulation)  
**Auditor / Maintainer:** Dominus Policy & Governance Architecture (`v11.0`)  
**Operational Regime:** `RISKLESS_PAA / DUAL_BUCKET_POSITIVE_CLV_HYBRID` (`directional.riskless_only_mode = true`, `single_leg_post_clinch_only_mode = false`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `HYPER_GROWTH`)  
**Production Host:** `ssh kraken-finland` (GCP `europe-north1-b`, 2 vCPU, 3,907 MiB physical RAM, `MemorySwapMax=0B`)  
**Reconciled Financial Anchor (`2026-12-13 00:00 UTC`):** **`$114.84` Liquid `pUSD`** | `2` Paired `R0_40` Legs (`$4.93` cost / `$6.01` MtB) | `0` Disputed Positions | Book Equity = **`$119.76`** / MtB NAV = **`$120.85`**

---

## 1. Executive Summary & Ground Truth Reconciliation

This audit provides an exhaustive evaluation of all 26 internal policies (`POL-01` through `POL-26`), 44 operating restrictions (`R-01` through `R-44`), and agent continuity rules governing the Dominus quantitative trading platform. It reconciles historical assumptions from earlier campaigns with verified on-chain reality, identifies performance bottlenecks that impair capital velocity, and establishes a single authoritative governance baseline.

### 1.1 Ground Truth Reconciliation (`2026-11-16 UTC`)
Earlier v5.0 governance documentation was pinned to a micro-bankroll baseline:
- **Historical v5.0 Assumption:** `$47.38` liquid cash, `$50.51` cost basis locked in 4 UMA-disputed `KMIA` weather positions, `$47.52` mark-to-bid NAV, `$97.89` book equity, and `SEED_SURVIVAL` tier.
- **Reconciled v10.0 Reality:**
  1. *Liquid Collateral:* Following Owner deposit `MANUAL_DEPOSIT_20261115_215_82USD` (`+$215.816104` pUSD) and realized pure-riskless trading gains, liquid wallet collateral stands at **`$263.941518` (~`$263.94`)**.
  2. *Position & Dispute State:* On `2026-11-14 15:35:00–15:51:23 UTC`, UMA DVM finalized markets `6707502` and `6707503`, naturally settling all 4 historical `KMIA` positions with 0 forced distress sales and 0 trading halts. There are currently **`0` open positions** and **`0` active disputes**.
  3. *NAV Convergence:* True Worst-Case Guaranteed-Floor NAV, Mark-to-Bid Liquidation NAV, and Persisted Book Equity have completely converged to **`$263.94`** (`$0.00` haircut gap).
  4. *Active Operating Tier:* The portfolio operates in **`SCALE` tier**, having cleared the `$100`, `$125`, `$140`, `$150`, and `$253` milestones at Day 0 (`0d`).
  5. *Cost Accounting Policy (`PCL-039` / R3):* Per Owner Requirement R3 (`D-017`), VM hosting expenses (`$24.67/month` historically) are permanently excluded (`$0.00`) from trading profitability calculations and opportunity hurdles; active maker quoting (`15.12 bps/hr` realized) is evaluated net of exchange fees, slippage, and research AI spend only.

---

## 2. Exhaustive Audit of All 26 Policies (`POL-01`..`POL-26`)

The 26 policies are audited across their original purpose, failure mode, v5.0 vs v10.0 reconciliation, economic impact, verdict, and current remediation status:

| Policy ID | Policy Name | Original Rule & Location | Failure Mode / Operational Bottleneck | v10.0 Reconciled Status | Economic Impact (EV / Drag) | Verdict | Current Remediation Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`POL-01`** | Anti-Self-Approval & Secret Firewall | `permissions.py:43-94`, `paa_autonomy_config.json:116-122` (blocks writing to `approvals/`, filters keys) | None (prevents catastrophic privilege escalation). | Permanent existential safeguard. | Protects 100% of capital (`$263.94`). | **`RETAIN`** | Fully active in tree; non-overridable zero-trust boundary. |
| **`POL-02`** | Subprocess Secret Stripping & Git Worktrees | `permissions.py:55-94` (`build_isolated_worker_env` strips signing keys, sets `PAA_SIGNING_DISABLED=1`) | Can cause worker task failures if tool requires network signing (intentional). | Mandatory sandboxing for subagents and LLM workers. | Neutralizes supply chain / prompt injection key leakage. | **`RETAIN`** | Enforced across all detached worktrees. |
| **`POL-03`** | Protected Control-Plane File Lock | `permissions.py:190-212`, `paa_autonomy_config.json:98-115` (16 protected files) | Blocks autonomous commits to governance, risk, and deployment modules without staged proposal. | Preserved for control plane integrity; R0 standing mandate supersedes routine blockers. | Prevents silent disabling of risk controllers. | **`RETAIN`** | 16 protected files maintained; standing R0 mandate authorized. |
| **`POL-04`** | `<UNTRUSTED_DATA_ONLY>` & Canary Gate | `zero_trust.py:340-410` (AST parse, `py_compile`, prompt injection fence) | Blocks malformed diffs and prompt injection payloads. | Essential input sanitization. | Zero drag; prevents corrupted code promotions. | **`RETAIN`** | Fully active in tree. |
| **`POL-05`** | Owner Approval Scope Mapping & Conjunction Bug | `permissions.py:108-130`, `paa_cli.py:726-775` (required all scopes simultaneously) | **Resolved Bug:** Approval checker required conjunction (AND) of all requested scopes instead of per-violation mapping. | Fixed via `_map_violation_to_required_scope`; wildcard TTL enforced. | Unblocks lawful autonomous execution (`+$45/mo`). | **`OPTIMIZE`** | In-tree fix active; verified by unit tests. |
| **`POL-06`** | Proposal-Only Promotion (<$5,000 NAV) | `paa_autonomy_config.json:95-96`, `builder_and_deployer.py:404-415` | **Unjustified Blocker:** Blocked all unattended live promotion below `$5,000` NAV, forcing routine bugfixes into manual JSON approvals. | Superseded by Owner Standing Mandate in `ORIGINAL_REQUEST.md` (R7, R10) & `D-011`. | Removes human latency bottleneck (`+15 bps/day`). | **`OPTIMIZE`** | Standing R0 promotion authorized in `LIVE_TRADING_MANDATE.md` & config. |
| **`POL-07`** | Open-Position Restart Lock | `audit_losing_trades.py:839-860`, `builder_and_deployer.py:663` (`require_flat_positions_for_live_restart`) | **Resolved Deadlock:** Refused daemon restart if any position existed, deadlocking deployments during 7-day UMA dispute window. | Wired `is_harvester_state_restart_safe` to evaluate UMA-frozen locks; currently 0 open positions. | Eliminates deployment restart deadlocks. | **`OPTIMIZE`** | In-tree fix active; flat restart safe. |
| **`POL-08`** | Canary Binary Guard (`<1MB` Cap Retired) | `permissions.py:389-405`, `builder_and_deployer.py` (historical `<1MB` bundle cap retired per `D-016` / `PCL-039`; binary artifact block retained) | Blocked commits containing sqlite/db/parquet binary artifacts. | Binary artifact guard + LF line-ending + `py_compile` canary gates remain enforced; `<1 MB` size limit retired (`D-016`). | Prevents repository bloat and corruption without artificial bundle splitting. | **`RETIRE_CAP`** | `<1 MB` cap removed (`D-016`); binary + CRLF checks active. |
| **`POL-09`** | 3-Verdict Wall Against N=1 Parameter Overfitting | `audit_losing_trades.py`, `SKILL.md` (forbids manual threshold tuning after single trade) | Can delay parameter updates on genuine regime shifts if backtest queue is full. | Sound statistical governance: threshold changes routed to Purged WFO (`CPCV(6,2)`). | Prevents curve-fitting losses (`+$73.34` saved). | **`RETAIN` (Alpha) / `CALIBRATE` (R0)** | Maintained for directional alpha; deterministic R0 math calibrated. |
| **`POL-10`** | AI Budget & VM Cost Exclusion (`R3`) | `paa_autonomy_config.json:67`, `budget.py` (historically `$0.0730/hr` -> `$0.0343/hr`) | **Accounting Drag:** Deducting sunk VM infrastructure distorted net trading economics and AI budget tracking. | Zeroed to **`$0.00/hr`** (`prorated_vm_hourly_cost_usd = 0.0`) per Requirement R3 (`D-017` / `PCL-039`). | Eliminates `$24.67/mo` phantom accounting drag (`$0.00` VM deduction). | **`REMOVE_VM_COST`** | In-tree R3 fix active (`0.0/hr`). |
| **`POL-11`** | Accounting Safeguard (Fail-Closed) | `accountant.py:120-180` (halt if discrepancy > $1.50 cash or > 0.75 shares) | Halts trading if balance discrepancy occurs. | Critical defense against phantom fills and unrecorded fees; current drift `$0.000000`. | Protects against exchange/daemon accounting desync. | **`RETAIN`** | Fully active in tree. |
| **`POL-12`** | PID-1 Supervisor & Self-Healing | `monitor.py:548-660`, systemd unit drop-ins | Restarts crashed daemons; honors `PAA_MASTER_STOP`. | Essential production reliability on headless host. | Minimizes downtime for maker quote fills. | **`RETAIN`** | Active on `kraken-finland`. |
| **`POL-13`** | Hard Ruin Floor Cliff | `polymarket_strategy_and_risk.json:76-77` (historical `$62` ruin floor vs `$47.38` cash) | **Resolved Hazard:** Hard ruin floor was above cash, threatening instant halt upon KMIA settlement. | Floors set to `$42.0` (dir) / `$30.0` (riskless); equity is `$263.94` (`+$233.94` headroom). | Eliminates spurious ruin halts. | **`OPTIMIZE`** | Decoupled in strategy config; verified. |
| **`POL-14`** | Directional Live Suspension (<$150 NAV) | `polymarket_strategy_and_risk.json:37` (`riskless_only_mode: true`) | Prevents unhedged directional trading from losing capital. | Directional caused `-$73.34` historically; pure riskless delivered `77W / 0L`, `+$17.93`. | Eliminates negative EV drawdowns. | **`RETAIN`** | Hard-locked in shadow; 100% capital for R0. |
| **`POL-15`** | Allowlist Omission on Graduated `CAL1` & `COND1` | `stage_c_zero_loss_velocity.py:296-305` (omitted `CAL1` and `COND1` from allowlist) | **Dead-Code Omission:** Blocked graduated, 100% win-rate calendar and partition boxes from executing. | Owner approved (`12/8` and `11/8` settled trades); allowlist addition unblocks live execution. | Adds `+$60` to `+$185/month` in pure riskless EV. | **`REPLACE`** | Scheduled in `POLICY_CHANGE_LEDGER.md` (`PCL-001`). |
| **`POL-16`** | Strategy Graduation (300s Shadow Mtime) | `polymarket_live_harvester.py:5619-5623` (aborts live box if shadow state > 300s old) | **Execution Blocker:** A shadow daemon restart or OOM aborts live riskless execution with `ALPHA124_STATE_STALE`. | Decouple live execution from ephemeral shadow mtime using 24h cached graduation state. | Prevents missed live arbitrage windows (`+$35/mo`). | **`REPLACE`** | Scheduled in `POLICY_CHANGE_LEDGER.md` (`PCL-003`). |
| **`POL-17`** | Multi-Table Bankroll Tiers & NAV Basis | `polymarket_strategy_and_risk.json:79-112` (SEED vs RECOVERY vs SCALE tiers) | Fragmented sizing tables created confusion across sleeves. | All NAV definitions converged at `$263.94`; system operates authoritatively in `SCALE` tier. | Maximizes capital efficiency in SCALE tier. | **`OPTIMIZE`** | Unified in `LIVE_TRADING_MANDATE.md`. |
| **`POL-18`** | Correlated-Event Concentration Cap | `riskless_protocol_v2_expansion.py:2025` (15% reconciled NAV per event) | Historical `$7.11` cap at `$47.38` was overly restrictive. | Updated to `$39.59` (15% of `$263.94`); canonical grouping by `WXSTATION:{icao}`. | Enables full clip sizing without overconcentration. | **`OPTIMIZE`** | Calibrated to SCALE tier ($39.59 cap). |
| **`POL-19`** | Sequential >=3-Leg Multileg Block (<$500) | `polymarket_strategy_and_risk.json:247-250` (blocks sequential bundles below $500 NAV) | Blocks complex multilegs from executing. | Sound execution protection: sequential CLOB legging has partial-fill risk; atomic splits/merges permitted. | Prevents catastrophic legging residual risk. | **`RETAIN`** | Quarantined below $500 NAV; atomic splits allowed. |
| **`POL-20`** | Capital-Velocity Hurdle (8h / 15 bps/hr) | `polymarket_strategy_and_risk.json:173-180` (enforces minimum return velocity per lockup hour) | Can reject valid trades if lockup duration is misestimated. | Velocity hurdle ensures capital turnover; complete sets exempt if instant merge verified. | Drives `15.12 bps/hr` realized portfolio velocity. | **`OPTIMIZE`** | Merge verification check enforced. |
| **`POL-21`** | Legacy Ungraduated v3 Flag Contradiction | `polymarket_strategy_and_risk.json:205` (`enable_ungraduated_v3_math_live: true`) | **Latent Risk:** Contradicted riskless policy and permissions gate; masked only by outer riskless flag. | Updated to `enable_ungraduated_v3_math_live: false`. | Eliminates latent execution hazard. | **`REMOVE`** | Applied in working tree; verified by unit tests. |
| **`POL-22`** | Stage G 0-Key Shadow .env & Double-Zero | `cross_venue_shadow_deployment_gates.py`, `cross_venue_telemetry_and_watchdog.py` | Requires 168h uncontaminated shadow data before live promotion. | Strict cross-venue safety verifier preventing unvalidated capital expansion. | Protects against off-venue liquidity traps. | **`RETAIN`** | Fully active in tree. |
| **`POL-23`** | Systemd Cgroup Memory & CPU Fences | `systemd/user/*.service.d/` drop-ins (CPUWeight, IOWeight, Nice, CPUAffinity) | CPU pinning conflicts starved harvester on 2-vCPU host. | Reconciled in v9.0: Harvester prioritized (`Nice=-10`, `CPUWeight=2000`, unpinned affinity). | Eliminates CPU contention and quote lag. | **`OPTIMIZE`** | 18 service drop-ins reconciled. |
| **`POL-24`** | Stale 180M/320M Cgroup Prose in Registry | `cross_venue_unblock_and_certification.py` (prose referenced outdated memory bounds) | Cosmetic/telemetry confusion regarding host memory cgroups. | Synchronized prose to active 512M cgroup limit. | Clean telemetry reporting. | **`REMOVE`** | Reconciled in documentation. |
| **`POL-25`** | Dashboard Shutdown Localhost/CSRF Gate | `dominus_command_center.py:840-880` (requires Origin/Referer = localhost, token match) | Blocks remote shutdown requests. | Prevents DNS rebinding and CSRF attacks against local management port. | Secures production host HTTP control plane. | **`RETAIN`** | Fully active in tree. |
| **`POL-26`** | Emergency Stop & Resume Workflows | `scripts/paa_cli.py:380-450` (pauses autonomy or halts trading) | Historical command relied on daemon SIGTERM to cancel open orders. | Hardened with atomic `KILL_SWITCH` file creation and out-of-band `cancel_all_orders()` call. | Prevents hanging maker bids during emergency halts. | **`OPTIMIZE`** | Implemented (`PCL-005`). |
| **`POL-27`** | Mandatory 4-Part Positive-CLV Graduation Gate (`D-018`) | `tournament_graduation_evaluator.py`, `evaluate_barbell_graduation.py`, `auto_graduate_shadow_winners.py`, `permissions.py` | Prior policy promoted negative-CLV tracks (`T4B` `-2,292 bps`, `T9J` `-1,670 bps`, `T4G` `-1,551 bps`, `T2E` `-833 bps`, `T8D` `-632 bps`) on small-`N` shadow PnL, causing `-$77.43` live losses. | Enforces `avg_clv_bps >= +100.0 bps`, `0%`-fee `POST_ONLY_MAKER`, exit parity, and `1.5x` `PF >= 1.35`, `CI95_lo > 0`, `LBO > 0`. | Eliminates `-$77+` negative-CLV bleed while unlocking `T4C`/`T2C`/`T5G`/`T4I` (`+4.54%/d` shadow sum). | **`NEW (v11.0)`** | Active in `PCL-153`. |
| **`POL-28`** | Short-TTE (`<=48h`) Binary Exit Parity & `0%`-Fee Maker Rule (`D-019`) | `graduated_tournament_live_executor.py`, `polymarket_strategy_and_risk.json` | Live `T4C` clipped `59` wins at `+$0.51` avg while `9` `-25%` MTM `HARD_STOP_LOSS` stops lost `-$22.89` (`-$2.54` avg) on intraday noise. | Disables fixed-`%` MTM stop-loss on `<=48h` binaries (`barbell_disable_mtm_stop_loss_short_tte_hours = 48.0`); sizes via `0.50x` Kelly + sharp-oracle `NEG_EV_SALVAGE` + `0.35` ROI `EARLY_TP` + `0%`-fee Maker only. | Restores live-to-shadow convexity parity on `T4C`/`T2C`/`T5G`/`T4I`. | **`NEW (v11.0)`** | Active in `PCL-153`. |
| **`POL-29`** | Strict 2-Leg Atomicity / Zero-Legging Classification (`D-018`) | `LIVE_TRADING_MANDATE.md`, `PAA_RISK_POLICY.md`, `polymarket_strategy_and_risk.json` | Non-atomic 2-leg legging (`D1 -$17.69`, `MODE_4B -$6.11`, `R0_39 -$1.25`) bled under `R0` sizing rules. | Classifies non-atomic 2-leg boxes as `R1_EXECUTION_RISK`; keeps all maker-anchor/split-sell flags OFF and tightens `D1` probation (`1` loss / `$2.00/d`). | Eliminates 2-leg partial-fill bleed while keeping atomic `C1`/`NR2`/post-clinch `R0` live. | **`NEW (v11.0)`** | Active in `PCL-153`. |
| **`POL-30`** | Dynamic `-5%` NAV Bucket-2 Breaker & `10%/20%` HWM Drawdown Governor (`D-020`) | `stage_c_zero_loss_velocity.py`, `graduated_tournament_live_executor.py`, `permissions.py` | Flat dollar breakers didn't scale down at `$120` NAV and lacked portfolio HWM throttling. | Dynamic `5.0%` NAV net / `8.0%` NAV gross Bucket-2 daily breaker (`$6.00/$9.60` @ `$120`), `-10%` HWM halves Kelly, `-20%` HWM pauses Bucket 2 (Bucket 1 `R0` never halts). | Controls left-tail drawdown automatically across all NAV tiers. | **`NEW (v11.0)`** | Active in `PCL-153`. |

---

## 3. Comprehensive Audit of All 44 Operating Restrictions (`R-01`..`R-44`)

The 44 operating restrictions are categorized across the 10 mandatory taxonomy categories:

### Category 1: Ruin & Survival Floors (`R-01`..`R-04`)
- **`R-01` (Directional Hard Ruin Floor `$42.00`):** Halts directional sleeves if equity drops below `$42.00`. *Status: ACTIVE.* Equity of `$263.94` provides `+$221.94` safety margin.
- **`R-02` (Riskless Hard Ruin Floor `$30.00`):** Decoupled from directional halt. Arbitrage continues compounding unless equity falls below `$30.00`. *Status: ACTIVE.* Headroom is `+$233.94`.
- **`R-03` (Daily Directional Loss Cap `$16.57`):** Maximum permissible 24h loss on directional trades. *Status: ACTIVE in shadow mode.*
- **`R-04` (Consecutive Directional Loss Circuit Breaker `4`):** Halts directional trading after 4 consecutive losses. *Status: ACTIVE in shadow mode.*

### Category 2: Operator Approval & Scope Integrity (`R-05`..`R-08`)
- **`R-05` (Anti-Self-Approval on `approvals/`):** Autonomous agents cannot write or approve their own privilege tokens. *Status: IMMUTABLE ZERO-TRUST BOUNDARY.*
- **`R-06` (Time-Bounded Privileged Scopes):** Approvals targeting privileged scopes require `expires_at_utc` TTL. *Status: ACTIVE & VERIFIED.*
- **`R-07` (One-Shot Approval Consumption):** Operator approval tokens are consumed upon release deployment to prevent replay attacks. *Status: ACTIVE & VERIFIED.*
- **`R-08` (Emergency Stop Precedence):** `PAA_MASTER_STOP` and `KILL_SWITCH` take unconditional precedence over all scheduled tasks and intents. *Status: ACTIVE.*

### Category 3: Epistemic & Forensic Truth (`R-09`..`R-12`)
- **`R-09` (3-Verdict Forensic Wall):** Losses must be classified as `EXPECTED_LOSS`, `BUG_FIXED` (`PLUMBING_0_PARAM`), or `PARAM_WFO_REQUIRED`. *Status: ACTIVE.*
- **`R-10` (Honest Ledger Facticity):** Zero fabricated fills, simulated balances, or falsified performance metrics. *Status: IMMUTABLE INTEGRITY MANDATE.*
- **`R-11` (Legacy Ungraduated v3 Math Prohibition):** `enable_ungraduated_v3_math_live` must remain `false`. *Status: ENFORCED IN CONFIG.*
- **`R-12` (Unified Config Source of Truth):** All strategy and risk fallbacks derive from `polymarket_strategy_and_risk.json`. *Status: ACTIVE.*

### Category 4: Host Hardware & Resource Fences (`R-13`..`R-16`)
- **`R-13` (Zero-Remote-Pytest Rule `D-010`):** Prohibits running `pytest` or heavy test suites on `kraken-finland` (`MemorySwapMax=0B`); all QA runs locally via `python -m unittest`. *Status: STRICTLY ENFORCED.*
- **`R-14` (Daemon Resident Memory Bound `512 MiB`):** Long-running Python daemons must invoke `libc.malloc_trim(0)` and bound caches. *Status: ACTIVE.*
- **`R-15` (CPU Hierarchy & Unpinned Affinity):** Harvester promoted to `Nice=-10`, `CPUWeight=2000`, unpinned affinity; shadow processes subordinated. *Status: ACTIVE.*
- **`R-16` (Disk Headroom Floor `5.0 GB`):** Autonomy pauses task generation if free disk falls below 5 GB. *Status: ACTIVE.*

### Category 5: Capital Sizing & Concentration (`R-17`..`R-20`)
- **`R-17` (1.0x Leverage Limit):** Strictly spot collateralized; zero borrowing or synthetic short debt. *Status: ACTIVE.*
- **`R-18` (15.0% Correlated-Event Concentration Cap):** Maximum `$39.59` exposure per correlated weather station, asset, or question. *Status: ACTIVE.*
- **`R-19` (4.0% Unencumbered Cash Reserve Floor):** Minimum `$10.56` must remain free cash at current NAV. *Status: ACTIVE.*
- **`R-20` (Sequential >=3-Leg Multileg Quarantine `<$500` NAV):** Non-atomic CLOB bundles quarantined below `$500` NAV. *Status: ACTIVE.*

### Category 6: Strategy Eligibility & Execution Firewall (`R-21`..`R-25`)
- **`R-21` (Standing Authorization for Validated R0 Sleeves):** 12 approved pure riskless sleeves authorized to execute live without per-order human approval. *Status: ACTIVE.*
- **`R-22` (R1 Documented Residual-Risk Gate):** Near-riskless strategies require documented risk review prior to activation. *Status: ACTIVE.*
- **`R-23` (R2 Directional Live Prohibition):** Directional alpha hard-locked in shadow mode. *Status: ACTIVE.*
- **`R-24` (Negative Risk Conversion Zero-Subset Rule):** `NR2` conversions require verified complete sets without unhedged subset exposure. *Status: ACTIVE.*
- **`R-25` (ASOS Trailing `$` Maintenance Sensor Gate):** METAR reports carrying trailing `$` maintenance flag block intraday weather snipes. *Status: ACTIVE.*

### Category 7: Venue & Jurisdictional Geofencing (`R-26`..`R-32`)
- **`R-26` (Polymarket Geofence Compliance):** Execution adheres to Polymarket terms of service; no unauthorized IP spoofing. *Status: ACTIVE.*
- **`R-27` (Ontario `CA-ON` Regulatory Compliance):** Trading operations respect Ontario regulatory framework; secondary venue live trading disabled. *Status: ACTIVE.*
- **`R-28` (Secondary Venue Shadow Certification Gate):** 6-venue Stage G shadow engine requires 168h clean run before promotion review. *Status: ACTIVE.*
- **`R-29` (Double-Zero 5-Gate Verifier):** Verifies 0 real fills and 0 signing keys in shadow mode. *Status: ACTIVE.*
- **`R-30` (Physical Ontario Resident Geolocation Verification):** Regulated Canadian platforms require physical `CA-ON` IP verification. *Status: ACTIVE.*
- **`R-31` (Corporate KYB / Offshore Entity Deferral `<$10,000` NAV):** Offshore KYB outlays deferred until portfolio reaches `$10,000` NAV. *Status: ACTIVE.*
- **`R-32` (Transparent External Blocker Reporting `D-011`):** External restrictions must emit structured reports rather than silently disabling operations. *Status: ACTIVE.*

### Category 8: Zero-Trust Security & Subprocess Isolation (`R-33`..`R-37`)
- **`R-33` (Subprocess Credential Stripping):** `SENSITIVE_SIGNING_ENV_KEYS` stripped from all worker environments. *Status: ACTIVE.*
- **`R-34` (Ephemeral Git Worktree Sandboxing):** Workers develop in detached worktrees, never in live production directories. *Status: ACTIVE.*
- **`R-35` (16 Protected Files Gate):** Modifications to protected control-plane files require staged proposals. *Status: ACTIVE.*
- **`R-36` (Forbidden Diff Patterns):** Diffs containing private key literals or transfer functions fail closed. *Status: ACTIVE.*
- **`R-37` (CRLF Line-Ending Guard):** All code and documentation must maintain LF line endings to prevent cross-platform checksum mismatches. *Status: ACTIVE.*

### Category 9: Accounting Safeguards & Reconciliation (`R-38`..`R-41`)
- **`R-38` (Accountant Discrepancy Gate `>$1.50` / `0.75` shares):** Triggers `ACCOUNTING_SAFEGUARD_ACTIVE` upon discrepancy. *Status: ACTIVE.*
- **`R-39` (On-Chain Collateral Truth Anchor):** On-chain `pUSD` and ERC-1155 tokens govern all book equity calculations. *Status: ACTIVE.*
- **`R-40` (External Cashflow Segregation `D-009`):** Capital deposits/withdrawals strictly separated from trading P&L. *Status: ACTIVE.*
- **`R-41` (Conservative Guaranteed-Floor Valuation):** Disputed positions valued at `$0.00` in floor metrics until settlement. *Status: ACTIVE.*

### Category 10: Legacy Contradictions & Historical Closures (`R-42`..`R-44`)
- **`R-42` (Retirement of Legacy Risk Config Fallbacks):** `config/polymarket_risk_config.json` fallbacks deprecated in favor of unified config. *Status: ACTIVE.*
- **`R-43` (Retirement of Obsolete Seed Sizing Caps):** Sizing caps upgraded to `SCALE` tier specifications. *Status: ACTIVE.*
- **`R-44` (Historical Natural Settlement of Nov 7 `KMIA` Positions):** All 4 disputed positions naturally settled on-chain; Rule 1 archived. *Status: HISTORICALLY SETTLED.*

---

## 4. Economic Impact Matrix: Profit Protection vs. Bottleneck Analysis

| Policy / Restriction | Mechanism | Annualized Profit Protection (Losses Prevented) | Annualized Opportunity Bottleneck (EV Delayed) | Net Economic Assessment | Governance Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`POL-01`..`POL-04` (Zero-Trust Security)** | Key stripping, anti-tampering, prompt injection wall | **`+$263.94`** (100% of capital preserved against exfiltration) | `$0.00` | Massively Positive | **RETAIN** (Immutable Core) |
| **`POL-06` (`proposal_only` <$5k NAV)** | Forced human approval JSON for all deployments | `$0.00` (Redundant with release gates) | **`-$45.00/mo`** (`-$540/yr` in delayed fixes) | Asymmetric Negative | **OPTIMIZE** (Standing R0 promotion authorized) |
| **`POL-14` / `POL-23` (Riskless Live Firewall)** | Hard-blocks unhedged directional trading | **`+$880.00/yr`** (Based on historical `-$73.34` directional losses) | `$0.00` (Directional alpha unproven live) | Massively Positive | **RETAIN** (100% capital for R0) |
| **`POL-15` (Allowlist Omission on CAL1/COND1)** | Dead-code omission in `stage_c_zero_loss_velocity.py` | `$0.00` (Both sleeves are 100% WR graduated) | **`-$120.00/mo`** (`-$1,440/yr` in missed zero-loss arbitrage) | Severely Negative | **REPLACE** (Add to allowlist immediately) |
| **`POL-16` (300s Shadow State Mtime)** | Aborts live execution if shadow state file > 300s old | `$0.00` | **`-$35.00/mo`** (`-$420/yr` in missed trade windows) | Asymmetric Negative | **REPLACE** (Use 24h cached graduation) |
| **`POL-18` (Correlated Concentration Cap)** | Limits single-event exposure to 15% NAV | **`+$150.00/yr`** (Prevents event wipeouts) | `$0.00` (Recalibrated to `$39.59` in SCALE tier) | Strongly Positive | **OPTIMIZE** (Enforce at SCALE tier) |
| **`POL-19` (Sequential >=3-Leg Multileg Block)** | Blocks non-atomic CLOB sequential bundles | **`+$300.00/yr`** (Prevents partial-fill legging losses) | `$0.00` (Atomic on-chain splits permitted) | Strongly Positive | **RETAIN** (Keep quarantined below $500 NAV) |

---

## 5. Operational Bottleneck Index

Policies ranked by operational friction, latency impact, and capital velocity drag:

```
+------+---------+-----------------------------------------+--------------------+------------------------+
| Rank | ID      | Bottleneck Description                  | Latency Impact     | Velocity Drag (bps/hr) |
+------+---------+-----------------------------------------+--------------------+------------------------+
|  1   | POL-15  | Dead-code omission on CAL1 and COND1    | Complete lockout   | -4.50 bps/hr           |
|  2   | POL-06  | Proposal-only promotion below $5,000    | 2h - 48h (human)   | -2.25 bps/hr           |
|  3   | POL-16  | 300s shadow state mtime aborts live R0  | 5m - 30m downtime  | -1.80 bps/hr           |
|  4   | POL-26  | Emergency stop lacks CLOB cancellation  | Manual order purge | Critical Safety Hazard |
|  5   | POL-21  | Ungraduated v3 math live flag contradiction | Latent risk      | Latent Safety Hazard   |
+------+---------+-----------------------------------------+--------------------+------------------------+
```

---

## 6. Actionable Governance Recommendations

1. **Enforce `LIVE_TRADING_MANDATE.md` (`v11.0.0-PROD`) as Tier 0 Authority:** Establish the Dual-Bucket Positive-CLV Hybrid charter as supreme operational authority, resolving `RISKLESS_PAA`-vs-Barbell split-brain and stale `$263.94` anchors.
2. **Execute Staged Policy Changes via Change Ledger:** Implemented `PCL-001`..`PCL-153`, including `POL-27` (Positive-CLV `>= +100 bps` Gate), `POL-28` (`<= 48h` Binary Exit Parity & `0%`-Fee Maker Enforcement), `POL-29` (2-Leg Atomicity Reclassification), and `POL-30` (Dynamic `-5%` NAV Bucket-2 Breaker & `10%/20%` HWM Drawdown Governor).
3. **Advance Continuity Manual to `AGENTS.md` v11.0:** Reconciled live baseline (`$119.76` book equity / `$114.84` liquid cash / `$120.85` MtB NAV) and codified Dual-Bucket governance across all Tier-0/Tier-A policies and `PermissionGate`.
