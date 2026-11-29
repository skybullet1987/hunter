# Dominus v10.0 Canonical File Registry (`CANONICAL_FILE_REGISTRY.md`)

**Campaign Standard:** DOMINUS v10.0 Supreme Profit & Operational Freedom  
**Last Reconciled:** `2026-11-16 UTC`  
**Governance Standard:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `SCALE`)  
**Production Host:** `kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, 2 vCPU / 3,907 MiB physical RAM, `MemorySwapMax=0B`)  
**Reconciled Financial Anchor:** **`$263.941518` (~`$263.94`) Liquid `pUSD`** | `0` Open Positions | `0` Active Disputes | Converged NAV = **`$263.94`**

---

## 1. Classification Taxonomy

To eliminate multiple competing sources of truth and ambiguity regarding module authority, every file and component across the Dominus repository is classified into one of six operational categories:

| Category | Description & Operational Boundary | Modifiability Gate |
| :--- | :--- | :--- |
| **`AUTHORITATIVE_PRODUCTION`** | Active live trading, execution, real-time data ingest, and core risk controllers. | Zero-Trust Diff Gate + Pre-deploy tests |
| **`GOVERNANCE_AND_POLICY`** | Commercial mandate, policy ledgers, change registers, and autonomy configurations. | Protected files; staged approval workflow |
| **`SHADOW_CERTIFICATION`** | Multi-venue Stage G evaluation, long-horizon data logging, read-only telemetry. | Read-only feeds; protected uptime |
| **`RESEARCH_AND_SIMULATION`** | Offline backtesters, parameter optimizers, and non-trading simulation models. | Research worktree; non-live |
| **`STAGED_PROPOSAL`** | Isolated candidate upgrade packages awaiting validation in `paa_staging/`. | Isolated proposal sandbox |
| **`ARCHIVED_LEGACY`** | Deprecated historical frameworks (Apex/Hyperliquid, historical tournament suites). | Quarantined in `archive/` |

---

## 2. Authoritative Live Execution & Market Data Modules

These 12 modules constitute the canonical live Polymarket trading engine. Each component has a single authoritative implementation:

| Module / Path | Operational Role | Key Interfaces & Contracts | Dependencies |
| :--- | :--- | :--- | :--- |
| `src/polymarket_research/polymarket_live_harvester.py` | Primary live scanning and position lifecycle manager. | Evaluates C1/D1/BOND1/LP2 opportunities; manages pending intent classification (`_recover_pending_intent`); coordinates flat restarts. | `orjson`, `httpx`, `web3`, `py_clob_client_v2` |
| `src/polymarket_research/polymarket_live_executor.py` | EIP-712 cryptographic order signer, HTTP keep-alive pool, and CLOB dispatcher. | Implements `FastV2OrderSigner` (coincurve C-FFI), `PreSignedOrderLadderCache`, and `_ThreadLocalClobHttpClient`. | `coincurve`, `httpx`, `py_clob_client_v2` |
| `src/polymarket_research/riskless_machine_gun_engine.py` | High-frequency execution engine for C1 binary complete sets and pre-split inventory boxes. | Implements `PreSplitInventoryGun`, `quantize_fok_buy_box_legs`, and overround evaporation guards. | `polymarket_live_executor.py` |
| `src/polymarket_research/same_oracle_dominance_box.py` | Monotonicity arbitrage detector across strike ladders on identical underlying oracles (D1). | Computes net cross-strike spread; validates oracle identity and expiry alignment. | `polymarket_live_harvester.py` |
| `src/polymarket_research/riskless_protocol_v2_expansion.py` | Algorithm suite for novel riskless variants (SLL, Clinch, Carry Recycle; `S2` & `LP_2A` paused live per `PCL-039`). | Implements `evaluate_s2_rtds_exact_twap_integrator` (shadow/paused live), `compute_sll_and_carry_gatling_budget`. | `exact_twap_lock_engine.py` |
| `src/polymarket_research/stage_c_zero_loss_velocity.py` | Capital turnover accelerator and zero-loss velocity optimizer. | Evaluates carry recycle opportunities; preempts stale positions with high-velocity challengers. | `CapitalReservationLedger` |
| `src/polymarket_research/holistic_strategy_governance.py` | Hot-reloading configuration manager and strategy router. | Implements `HotReloadConfigManager`; loads `polymarket_strategy_and_risk.json`; enforces ruin floors. | `polymarket_strategy_and_risk.json` |
| `src/polymarket_research/v6_restriction_and_capital_allocator.py` | Dynamic capital allocation and event concentration governor. | Enforces $\le 15\%$ event concentration cap; manages dynamic ticket sizing across equity tiers. | `CapitalReservationLedger` |
| `src/polymarket_research/net_alpha_opportunity_engine.py` | Net edge calculator incorporating exchange taker fees and slippage models. | Computes exact net realized yield after $0.07 \times (1 - p)$ fee deductions. | `polymarket_live_harvester.py` |
| `src/polymarket_research/polymarket_terminal_recorder.py` | Multi-feed market WebSocket recorder and tick stream serializer. | Records Binance, Pyth, and CLOB books; emits IPC datagram shock triggers (`\x00...`). | `websockets`, `orjson` |
| `src/polymarket_research/polymarket_feed_monitor.py` | Feed health monitor, sequence gap detector, and latency prober. | Detects missing WebSocket sequence numbers and stale quotes (> 5.0s). | `polymarket_terminal_recorder.py` |
| `src/polymarket_research/exact_twap_lock_engine.py` | Analytical closed-form Student-t cumulative distribution evaluator for TWAP resolution. | `compute_unit_variance_student_t_cdf` evaluates resolution certainty for terminal salvage. | `math`, `scipy` |

---

## 3. Authoritative PAA Autonomous Operating System Modules (`src/paa_os/`)

The PAA Autonomous OS operates on production host `kraken-finland` to enforce continuous governance and telemetry:

| Module / Path | Operational Role | Key Interfaces & Invariants | Execution Interval / Trigger |
| :--- | :--- | :--- | :--- |
| `src/paa_os/director.py` | Orchestration coordinator and task queue dispatcher. | Manages `paa_tasks.db`; triggers proactive research and health checkpoints. | 15 minutes + inotify `.path` |
| `src/paa_os/accountant.py` | Continuous double-entry financial reconciler. | Checks on-chain `pUSD` and ERC-1155 token balances; trips `ACCOUNTING_SAFEGUARD_ACTIVE.json` if drift > $1.50 or 0.75 shares. | 60 seconds (via `monitor.py`) |
| `src/paa_os/monitor.py` | Process liveness watchdog and health evaluator. | Restarts dead daemons; honors `PAA_MASTER_STOP`; probes CLOB websocket liveness. | 1 minute (`paa-monitor.timer`) |
| `src/paa_os/permissions.py` | Zero-Trust security and AST candidate diff validator. | `PermissionGate.inspect_candidate_diff` blocks forbidden patterns, protected-file tampering, and floor reductions. | Pre-commit / Pre-deploy gate |
| `src/paa_os/zero_trust.py` | Subprocess credential isolation and environment sanitizer. | Strips sensitive signing keys (`SENSITIVE_SIGNING_ENV_KEYS`) before executing child scripts. | Subprocess invocation |
| `src/paa_os/optimizer.py` | Sizing parameter optimizer and slip calibration. | Analyzes realized execution slippage; adjusts maker spread offsets within authorized boundaries. | 1 hour (`paa-hourly-opt.timer`) |
| `src/paa_os/builder_and_deployer.py` | Pre-deployment compiler and release packager. | Validates deploy manifest digests; runs test gates in isolated staging. | Pre-release packaging |
| `src/paa_os/budget.py` | AI operational expense tracker (`R3` VM cost excluded). | Tracks AI spend only (`daily_infra_vm_cost_usd = 0.0` per Requirement R3 / `D-017`). | Daily (`paa-daily-report.timer`) |
| `src/paa_os/task_db.py` | SQLite transactional task repository. | Persists autonomous engineering tasks, priority ranks, and terminal deduplication states. | On-demand transactional |
| `audit_losing_trades.py` | Post-trade forensic auditor. | Analyzes closed positions; categorizes settled losses as `EXPECTED_LOSS`, `BUG_FIXED`, or `PARAM_WFO_REQUIRED`. | On trade close / 6-hour cycle |

---

## 4. Protected Governance & Policy File Registry (16 Protected Files)

Under `D-002`, `D-003`, and `config/paa_autonomy_config.json:98-115`, these 16 files represent the core control plane. Autonomous agents must not modify them directly without following the staged proposal workflow:

| Protected File Path | Purpose & Bound Invariants | Authority Level |
| :--- | :--- | :--- |
| `.env` | Production API keys, builder credentials, private signing keys. | Strictly Protected / Stripped |
| `src/paa_os/permissions.py` | Zero-Trust permission gate logic. | Tier 0 Protection |
| `src/paa_os/zero_trust.py` | Credential stripping and subprocess isolation. | Tier 0 Protection |
| `src/paa_os/builder_and_deployer.py` | Production release packaging and staging deployment. | Tier 0 Protection |
| `src/paa_os/accountant.py` | Authoritative on-chain cash and balance reconciliation. | Tier 0 Protection |
| `src/polymarket_research/cross_venue_shadow_deployment_gates.py` | Cross-venue promotion gates. | Tier 0 Protection |
| `src/polymarket_research/cross_venue_unblock_and_certification.py` | Cross-venue unblocking logic. | Tier 0 Protection |
| `src/polymarket_research/execute_approvals.py` | Approval consumption and cryptographic verification. | Tier 0 Protection |
| `src/polymarket_research/setup_polymarket_account.py` | Safe proxy account configuration. | Tier 0 Protection |
| `config/paa_master_mandate.md` | Master autonomy governance charter. | Tier 0 Protection |
| `config/paa_autonomy_config.json` | Autonomy permissions, protected files, and immutable risk floors. | Tier 0 Protection |
| `config/policies/PAA_MISSION.md` | Supreme operational mission statement. | Tier 0 Protection |
| `config/policies/PAA_AUTONOMY_POLICY.md` | Permitted autonomous action boundaries. | Tier 0 Protection |
| `config/policies/PAA_RISK_POLICY.md` | Immutable risk floors and ruin thresholds. | Tier 0 Protection |
| `config/policies/PAA_DEPLOYMENT_POLICY.md` | Release staging and rollback protocols. | Tier 0 Protection |
| `config/policies/PAA_VERIFICATION_POLICY.md` | Testing and attestation standards. | Tier 0 Protection |

---

## 5. Authoritative Configuration Files

| Configuration Path | Operational Scope | Status | Canonical Authority |
| :--- | :--- | :--- | :--- |
| `config/polymarket_strategy_and_risk.json` | Complete strategy parameters, equity tiers, sleeve toggles, and ruin floors. | **SINGLE CANONICAL SOURCE OF TRUTH** | Authoritative for all strategy and risk governance. |
| `config/polymarket_risk_config.json` | Legacy risk parameters read by `polymarket_live_executor.py` and projections. | **HARMONIZED VIEW** | Synchronized with canonical governance config. |
| `config/paa_autonomy_config.json` | PAA OS permissions, automated bugfix deployment flags, and protected file list. | **CANONICAL AUTONOMY CONFIG** | Authoritative for autonomous agent permissions. |

---

## 6. Eliminated Redundancies & Quarantined Legacy Assets

During Milestone 2, **290 broken internal import statements** and 60 non-functional legacy scripts were eliminated or archived:

### 6.1 Quarantined Historical Tournament Scripts (`archive/legacy_tournaments/`)
60 legacy scripts referencing non-existent modules (`src.data.pit_universe_manager`, `src.backtesting.ironcore_engine`, `src.alpha.fracdiff_orthogonal_engine`, etc.) were cleanly moved from `scripts/` to `archive/legacy_tournaments/`:
- `run_tournament_2_suite.py` through `run_tournament_12_suite.py` (11 tournament suites)
- `run_clean_baseline_tournament.py`, `run_definitive_b0_b7_tournament.py`, `run_execution_tournament_b0_b5.py`
- `run_10x_convex_backtest.py`, `run_exp104_sovereign_backtest.py`, `run_exp105_sovereign_backtest.py`, `run_exp106_unconstrained_backtest.py`
- `run_nautilus_backtest.py`, `run_nautilus_production.py`, `run_nautilus_tail_alpha.py`
- `run_alpha_decay_and_friction_forensic.py`, `run_alpha_discovery_pipeline.py`, `run_nested_wfo_synthesis.py`
- Historical tests: `test_asymmetric_tbm_model.py`, `test_decoupled_72h.py`, `test_forensic_gate_f1_48h.py`, etc.

### 6.2 Restored Canonical Modules & Package Hierarchy
- Added missing `src/polymarket_research/__init__.py` (remedied implicit namespace package issue).
- Added `src/__init__.py`, `src/data/__init__.py`, `src/execution/__init__.py`, `src/research/__init__.py`, `src/strategy/__init__.py`.
- Restored genuine `src/strategy/convex_10x_engine.py`, `src/alpha/fracdiff_orthogonal_engine.py`, and `src/signals/asym_fip.py` from verified repository history.
- Result: AST import check across `src/`, `scripts/`, and `tests/` reports **0 broken imports** repository-wide.

---

## 7. Active Production Systemd Units (`kraken-finland`)

| Service / Timer Unit | Subsystem | Resource Limit (`MemorySwapMax=0B`) | Cgroup CPUWeight |
| :--- | :--- | :--- | :---: |
| `polymarket-live-harvester.service` | Live Execution | MemoryMax=950M, MemoryHigh=750M | **2000** (Nice -10) |
| `polymarket-recorder.service` | Market WS Ingest | MemoryMax=750M, MemoryHigh=650M | 60 (Nice 5) |
| `polymarket-recorder-eth.service` | Secondary Ingest | MemoryMax=512M | 60 (Nice 5) |
| `polymarket-cross-venue-shadow.service` | Stage G Certifier | MemoryMax=450M, MemoryHigh=400M | 50 (Nice 0) |
| `polymarket-alpha124-shadow.service` | Simulation Engine | MemoryMax=1100M, MemoryHigh=950M | 40 (Nice 10) |
| `polymarket-full-throttle-sweep.service` | Discovery Scanner | MemoryMax=220M | 25 (Nice 15) |
| `polymarket-paa-monitor.service` | Process Watchdog | MemoryMax=256M | 25 (Nice 15) |
| `polymarket-paa-supervisor.service` | Liveness Supervisor | MemoryMax=256M | 25 (Nice 15) |
| `polymarket-paa-director.service` | Task Orchestrator | MemoryMax=512M | 25 (Nice 15) |
| `polymarket-paa-6h-eval.timer` | 6-Hour Automation | MemoryMax=1536M | 25 (Nice 15) |
| `polymarket-paa-daily-report.timer` | Financial Ledger | MemoryMax=512M | 25 (Nice 15) |
