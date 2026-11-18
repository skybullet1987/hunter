# DOMINUS — Authoritative Live Trading Mandate & Operational Boundary Specification

**Document Version:** `v1.0.0-PROD`  
**Effective Date:** `2026-11-16`  
**Governance Hierarchy Rank:** **Tier 0 — Supreme Commercial & Operational Charter**  
**Author & Principal:** `Anton` (Owner & Principal)  
**Authorized Execution Agent:** Dominus Multi-Agent Swarm / PAA OS (`kraken-finland`)  
**Operating Regime:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `SCALE`)  
**Repository Working Directory:** `C:\Users\Anton\source\repos\Dominus`  
**Production Runtime Host:** `ssh kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, 2 vCPU / 3,907 MiB RAM, `MemorySwapMax=0B`)

---

## 1. Executive Charter & Purpose

This document establishes the canonical commercial, financial, and operational charter governing all automated and semi-automated trading activities executed by the Dominus quantitative trading engine. It formally defines authorized accounts, permitted venues, verified available capital versus explicitly approved trading capital, exposure and leverage limits, dynamic sizing rules, strategy eligibility criteria, non-overridable zero-trust security boundaries, and emergency stop procedures.

### 1.1 Supreme Hierarchy Position
This Mandate sits at **Tier 0** of the Dominus governance hierarchy:
1. **Tier 0 — Supreme Charter:** `LIVE_TRADING_MANDATE.md` (Overrides all subordinate heuristics, unverified AI assumptions, and historical seed-stage rules; subordinate only to binding law, exchange terms of service, and non-overridable zero-trust security boundaries `POL-01`..`POL-04`).
2. **Tier 1 — Operational Continuity Standard:** `AGENTS.md` (v10.0 Multi-Agent Continuity Manual) and `PROJECT_STATE.md` (reconciled ground truth financial ledger).
3. **Tier 2 — Active System & Risk Configuration:** `config/polymarket_strategy_and_risk.json` and `config/paa_autonomy_config.json`.
4. **Tier 3 — Architectural & Forensic Decisions:** `DECISIONS.md`, `POLICY_CHANGE_LEDGER.md`, `POLICY_AND_PERFORMANCE_AUDIT.md`.
5. **Tier 4 — Subsystem Specifications & Staged Proposals:** `paa_staging/proposals/*` and `config/policies/*.md`.

Per Decision `D-011` (Owner Sovereignty & Advisory Clarity), autonomous AI risk preferences and heuristic thresholds represent unattended defaults that never bind the Owner. When the Owner issues explicit standing authorization through this Mandate, all designated autonomous actions execute immediately without unnecessary friction or repeated manual approvals.

---

## 2. Approved Accounts, Venues & Execution Architecture

### 2.1 Primary Live Trading Venue
- **Exchange:** Polymarket (Decentralized Prediction Market, Polygon PoS `chain_id = 137`).
- **CLOB Matching Engine:** `clob.polymarket.com` (London matching engine, Cloudflare edge, EIP-712 order signing).
- **Relayer Architecture:** Polymarket Relayer V2 (gasless meta-transactions for `splitPosition`, `mergePositions`, `redeemPositions`, `convertPositions` via Polygon Relayer endpoint, 100 tx/day standard quota).
- **Execution Mode:** Direct REST/WebSocket trading engine with keep-alive pre-warmed connection pool and sub-millisecond serialization.

### 2.2 Approved Account Identifiers
All live trading, position management, order routing, and collateral custody must occur exclusively through the following verified account identifiers:

1. **Funder Beacon Proxy Vault (Contract Account):**
   - **Address:** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`
   - **Account Type:** Gnosis Safe Beacon Proxy (`sig_type = 3`, `POLY_1271`)
   - **Function:** Primary capital custody vault holding liquid collateral (wrapped `pUSD`) and conditional outcome tokens (ERC-1155).
   - **Signing Scheme:** Off-chain EIP-1271 contract verification via Beacon implementation.
2. **Signer EOA (Externally Owned Account):**
   - **Address:** `0x9703b71686219d34869e8fb89a93263f9e0d50a5`
   - **Account Type:** EOA (`sig_type = 0` / signer key)
   - **Function:** Authorized cryptographic signer for EIP-712 orders, cancel intents, and Relayer meta-transactions.
   - **Gas Reserve:** Holds native `POL` reserve (`~41.78 POL`, `~$3.70` equivalent) to guarantee non-blocking gas execution.
   - **Key Custody:** Stripped from worker environments; isolated on production host `kraken-finland` (`/home/skybullet1987/quant_pipeline/.env`).

### 2.3 Secondary Venues (Strict Shadow Mode — Zero Live Trading)
- **Secondary Venues Evaluated:** Limitless Exchange (Base), Predict.fun (Blast), SX Bet (SX Network), ForecastEx (Interactive Brokers Canada), STX Ontario (`on.stxapp.ca`).
- **Authorization Status:** **100% Shadow Research & Telemetry Only** (`CROSS_VENUE_LIVE_EXECUTION_ENABLED = false`).
- **Jurisdictional & Regulatory Invariant (`P0 Gate 0` / `R-26`..`R-32`):** Zero live orders, deposits, or transactions may be routed to any secondary venue without explicit, prior written Owner authorization, corporate legal onboarding (`R-31`), and verified `CA-ON` resident geolocation compliance (`R-30`). Read-only public market data (`PUBLIC_REST`, `PUBLIC_WEBSOCKET`) is permitted to remain active for latency benchmarking and pricing intelligence.

---

## 3. Verified Capital Baseline vs. Approved Trading Capital

To prevent unauthorized risk expansion while maximizing legitimate capital deployment, the system enforces a strict separation between observable on-chain balances and authorized trading capital:

### 3.1 Observable On-Chain Balance (Reconciled `2026-11-16 00:47:00 UTC`)
- **Liquid Wallet Collateral (`live_bankroll`):** **`$263.941518` (~`$263.94`) `pUSD`** in Funder Proxy `0x013A...F4e9`.
- **Open Inventory / Active Positions:** **`0` positions** (`$0.00` cost basis).
- **Disputed / Frozen Receivables:** **`$0.00`** (All 4 historical Nov 7 `KMIA` positions resolved cleanly via UMA DVM on `2026-11-14 15:51:23 UTC` with 0 forced distress sales).
- **All Three NAV Definitions Converged:**
  1. *True Worst-Case Guaranteed-Floor NAV:* **`$263.94`**
  2. *Mark-to-Bid Liquidation NAV:* **`$263.94`**
  3. *Persisted Book Equity (`total_account_equity`):* **`$263.94`**
- **Operating Tier:** **`SCALE`** (Cleared `$100`, `$125`, `$140`, `$150` `M3.2`, and `$253` `Stage G` milestones at Day 0).
- **Infrastructure Breakeven Hurdle:** Fixed VM cost of `$24.67/month` (`$0.822/day`) represents only **`+1.30 bps/hr` (`+31.16 bps/day`)** on `$263.94`, confirming full self-funding sustainability.

### 3.2 Approved Trading Capital Allocation
- **Approved Capital Ceiling:** **`$263.94`** (100% of verified liquid collateral held in Funder Proxy `0x013A...F4e9`).
- **Capital Flow Invariant (Absolute Non-Authorization):** Autonomous agents and daemon workers have **ZERO authorization** to initiate external deposits, withdrawals, or token transfers (e.g. transfer, withdraw, or raw transaction dispatch). Capital custody movements are the sole prerogative of the human Owner.
- **Capital Expansion Constraint:** If additional capital is deposited into the wallet by the Owner, autonomous agents must not automatically expand aggregate exposure limits beyond `$263.94` without explicit mandate amendment or pre-configured tier hysteresis rules.

---

## 4. Exposure Limits, Leverage & Sizing Architecture

### 4.1 Strict Leverage Invariant
- **Maximum Permitted Leverage:** **`1.0x` (Strictly Spot Collateralized).**
- **Borrowing / Debt Prohibition:** Zero borrowing, zero margin facilities, zero synthetic short debt, and zero negative cash balances. Every open intent and placed order must be fully collateralized by liquid wallet cash or inventory-backed tokens at the moment of submission.

### 4.2 Aggregate Exposure & Portfolio Reserves
- **Maximum Portfolio Capital Utilization:** **`96.0%` of reconciled NAV** (`~$253.38` maximum exposure at `$263.94`).
- **Unencumbered Cash Reserve Floor:** Minimum **`4.0%` liquid cash reserve** (`~$10.56` at `$263.94`) must remain completely unencumbered to ensure liquidity for atomic merges, unwinds, and transaction processing.
- **Gatling Fast-Gun Reserve:** Dedicated **`$20.00` to `$22.00` reserve** (`gatling_fast_gun_reserve_usd: 20.0`, `gatling_scale_fast_gun_reserve_max_usd: 22.0`) earmarked for high-conviction, low-latency R0 arbitrage opportunities.

### 4.3 Correlated-Event Concentration Limits & Instant-Merge `R0` Decoupling
- **Maximum Correlated Carry / Held-to-Resolution Concentration:** **`15.0%` of reconciled NAV** across all `BOND1`, `BOND2`, `MKR_LOCK1`, weather, and held-to-resolution sleeves combined (`max_correlated_oracle_event_nav_pct = 0.15`, `~$40.48` at `$269.85` NAV).
- **Zero-Oracle-Wait Instant-Merge `R0` Utilization (`PCL-013`):** Non-weather instant-merge `0%`-fee `C1` (`mergePositions`) and pure-cash atomic `NegRiskAdapter` conversions (`NR2_PURE_CASH_CONVERT`, `NR2_SUBSET_LIQUID_YES_CONVERT`, `NR_M1_DEAD_SEED_OVERROUND`), which settle back to `pUSD` cash on-chain in `<5s` with zero UMA oracle lockup, may utilize up to **`35.0%` of reconciled NAV** (`instant_merge_r0_max_nav_pct = 0.35`, `~$94.45` at `$269.85` NAV, strictly within the `1.0x` spot-collateralized envelope, `>= 1.50x` L2 depth cushion, and `max(4% NAV, $20.00)` free cash reserve).
- **Canonical Event Grouping Keys:**
  - Weather stations: Grouped by `WXSTATION:{icao}` across all dates and measurement bands (`<= 15.0%` NAV always).
  - Crypto markets: Grouped by `CRYPTO:{asset}` (e.g., `CRYPTO:BTC`, `CRYPTO:ETH`).
  - Oracle questions: Grouped by canonical Polymarket `condition_id` / question hash.

### 4.4 Sizing Rules & Execution Tiers (SCALE Tier Specifications)
Under the active `SCALE` equity tier, order sizing is governed by mathematically calibrated clip bounds:

| Sleeve / Order Type | Sizing Parameter | SCALE Limit (USD) | Execution Rules & Safeguards |
| :--- | :--- | :--- | :--- |
| **Dominance Box (D1)** | `gatling_base_clip_d1_usd` | **`$22.00`** | Pairs must satisfy `cost <= $0.990` (`$0.9925` for short-TTE <= 180s). |
| **Core Box (C1 Complete Set)** | `gatling_base_clip_core_usd` | **`$42.00`** | `0%`-fee single-condition binary complete sets (`<= 35%` NAV instant-merge); parallel FOK `cost <= $0.991`; gasless Relayer merge. |
| **Bridge Box Arbitrage** | `gatling_base_clip_bridge_usd` | **`$18.50`** | Bridged 0-fee sweeper; minimum net edge `15.0 bps`. |
| **Single-Leg Maker Anchor (SLL)** | `sll_zero_ask_max_clip_usd` | **`$13.00`** | Zero-ask sub-markets; sticky FIFO Rank #1 hold; min hold 120s–900s. |
| **Active-Ask SLL Top-Up** | `sll_active_ask_max_topup_usd` | **`$32.00`** | Maximum cumulative maker size on confirmed active-ask sub-markets. |
| **Bond Carry (BOND1 / BOND2)** | `bond1_maker_fanout_clip_usd_seed` | **`$7.96` – `$12.00`** | Maker fanout per rung; max resting bid `0.996` (`0.998` fast-clinch). |
| **Post-Clinch Sweeper (MKR_LOCK1)** | Per-clip allocation | **`$10.00` – `$15.00`** | Clinched dead-leg split-sell; guaranteed resolution convergence. |

### 4.5 Concurrency & Slot Limits (SCALE Tier)
- **Maximum Concurrent Riskless Boxes:** `24` boxes (`max_concurrent_riskless_boxes = 24`).
- **Maximum Concurrent Boxes Per Event:** `4` boxes (`max_concurrent_boxes_per_event = 4`).
- **Maximum Concurrent Intents Per Event:** `3` intents (`max_concurrent_intents_per_event = 3`).
- **Maximum SLL Maker Quoting Slots:** `22` slots (`sll_maker_max_concurrent_slots = 22`).
- **Maximum Post-Clinch Sweeper Slots:** `12` slots (`mkr_lock1_max_concurrent_slots = 12`).
- **Maximum Total Live Quoting Slots:** `26` total slots (`max_total_slots = 26`).

---

## 5. Strategy Eligibility & Operational Classification (R0, R1, R2)

Dominus categorizes all strategies into three distinct operational regimes with strict criteria for live execution:

### 5.1 Regime R0 — Pure Riskless Arbitrage (Standing Authorization)
- **Definition:** Strategies where net economics are mathematically locked-in and non-negative across **all possible settlement outcomes**, inclusive of exchange fees, taker fee curves, slippage buffers, and gasless Relayer execution.
- **Standing Live Authorization:** **FULL STANDING AUTHORIZATION.** The team is authorized to operate live, submit, modify, cancel, and replace orders, and open, merge, and redeem positions without per-order human approval.
- **Permitted Strategy Sleeves:**
  1. `D1_SAME_ORACLE_DOMINANCE_BOX` — Same-oracle dominance arbitrage across outcome chains.
  2. `C1_BINARY_COMPLETE_SET` — Binary complementary sets purchased below par and redeemed atomically.
  3. `BOND1_UMA_RESOLUTION_CARRY` — Post-resolution carry locking in discounted yield to UMA settlement.
  4. `BOND2_DURATION_CARRY` — Duration-matched short-dated carry on settled/clinching contracts.
  5. `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER` — Post-clinch market-maker rebate and tail sweeper.
  6. `CLINCH_DEAD_SPLIT_LOCK` — Clinched dead-leg split-sell arbitrage.
  7. `NR_M1_DEAD_SEED_OVERROUND` — NegRisk dead-seed overround conversion.
  8. `NR2_PURE_CASH_CONVERT` — 2-leg NegRisk pure cash convert without unhedged subset risk.
  9. `V8_LP_2A_COVER_FLOOR_COMPLETE_SET` — LP complete set cover floor with guaranteed salvage redemption.
  10. `V8_LP_2B_POST_CLINCH_TAIL_LOCK` — Post-clinch tail lock with zero directional exposure.
  11. `CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX` — Calendar monotonicity survival box (`T_early <= T_late`).
  12. `COND1_MACRO_PARTITION_BOX` — Macro binary partition box across disjoint exhaustive outcomes.
  13. `FED1_CENTRAL_BANK_LP_BOX` & `LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX` — 2-leg central-bank & cross-market bitmask implication dominance boxes (`cost <= $0.990`).
  14. `N1_NEGRISK_CROSS_BOX` & `XV_SUBSET_NO_2LEG_BOX` — 2-leg mutually-exclusive NegRisk dominance & cross-market boxes (`cost <= $0.988–$0.992`).
  15. `SP1_NBA_ZERO_FEE_BOX`, `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` (pre-game only), `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION` (`.5`-hook 2-leg corridors & finalized `p == 1.0` subperiod locks), `AFF1_FROZEN_SUBPERIOD_COLLAPSE`, & `TW1_COUNTING_TRUNCATION_AND_BOX` — Certified 2-leg sports/counting dominance & frozen-subperiod locks.
  16. `MKR_REWARD_COMPLETE_SET_SHIELD` — 100% hedged inventory-backed complete-set & verified `0%`-fee UMA-proposed liquidity reward shield (`$0.00` unhedged directional inventory; midbook `MKR_REWARD_LOCKED_CARRY` remains strictly paused).
- **Execution Safeguards:**
  - Zero unhedged residual exposure permitted at any time.
  - Maximum pair cost `<= $0.990` (`$0.9925` for short-TTE / `0%`-fee boxes).
  - Sequential `>= 3`-leg CLOB bundles quarantined below `$500` NAV unless atomic on-chain (`NegRiskAdapter.convertPositions` / `splitPosition`) or wallet-inventory-backed.
  - Physical weather snipes require verified dual-source consensus (`weather_metar_engine.py`).

### 5.2 Regime R1 — Near-Riskless / Ultra-Late Locked Sleeves (`PCL-018` Owner-Authorized Schedule)
- **Definition:** Economically hedged or ultra-late oracle-locked strategies with quantifiable, strictly bounded residual risk (`p_model >= 0.9990–0.9992`, `0` post-epoch losses).
- **Authorization Status:** **OWNER-AUTHORIZED LIVE CANARY (`PCL-018`) FOR THREE UNDEFEATED ULTRA-LATE LOCKS; ALL OTHER R1 SLEEVES REMAIN PAUSED.**
- **Authorized Live R1 Sleeves (`<= 5.0%` NAV Cap & Instant `0`-Loss Auto-Disarm):**
  1. `S2_RTDS_EXACT_TWAP_INTEGRATOR` & `S2_EXACT_TWAP_LOCK` (`82W / 0L` combined): `3.8s <= rem_sec <= 25.0s` of 60s Chainlink/RTDS TWAP window (`>= 58%` TWAP locked, REST-verified strike, `p_model >= 0.9990`, `<2.5sigma` adverse-move auto-cancel, `s2_max_candle_nav_pct = 0.05` = `~$13.62` max clip).
  2. `SP2_NBA_ENDGAME_LOCK` (`10W / 0L` combined): Official NBA score-feed verified endgame lock (`p_model >= 0.9992`, `opp_bid <= $0.025`, automatic score-invalidation quote cancel, `sp2_canary_clip_cap_usd = $12.50` / `<= 5.0%` NAV).
  3. `B2_BARRIER_NO_LOCK` (`9W / 0L` shadow): Final `<= 20m` (`60s <= TTE <= 1200s`) untouched barrier `NO` lock (`p_model >= 0.9992`, `opp_bid <= $0.020`, `b2_canary_clip_cap_usd = $10.00` / `<= 5.0%` NAV).
- **Paused R1 Candidate Sleeves (Shadow Only):** `CM_B3_PYTH_BARRIER_BOX`, `W1_SOLAR_PEAK_LOCK`, `W_PRUNE1_DEAD_NO_BOND` (`1W/3L` historical single-source proxy), `MKR_REWARD_LOCKED_CARRY` (midbook unhedged).
- **Mandatory R1 Safeguards When Activated:** Maximum allocation `<= 5.0%` of NAV (`r1_max_nav_pct = 0.05`); automated real-time adverse-move cancelation and instant live auto-disarm on `losses > 0`; verified authoritative oracle/score consensus.

### 5.3 Regime R2 — Directional & Statistical Alpha (Strictly Blocked in Live Production)
- **Definition:** Probabilistic directional trading based on statistical signals, orderflow imbalance (OFI), or predictive ML models.
- **Authorization Status:** **HARD-LOCKED IN SHADOW MODE (`directional.riskless_only_mode = true`).** Zero live capital permitted.
- **Candidate Sleeves:** `SLEEVE_1_CORE_302`, `SLEEVE_1_SUBHOURLY_15M`, `SOC2_EXACT_SCORE_2D_LATTICE`.
- **Promotion Barrier:** Requires Purged Walk-Forward Optimization (`CPCV(6,2)`, `N >= 50`, `PF >= 1.45`, `PBO <= 0.20`, `CI95_lo > 0`) and explicit written Owner activation JSON.

---

## 6. Operational Boundaries, Prohibitions & Host Protection

The team and all autonomous agents must strictly abide by the following operational boundaries:

1. **Zero Unauthorized Asset Transfers:** Autonomous agents must never initiate, propose, or execute external token transfers, withdrawals, deposits, or non-trading smart contract calls (e.g. transfer, withdraw, or raw contract transactions).
2. **Zero Credential Exposure:** Private keys, API secrets, and wallet seeds must never appear in logs, task outputs, git diffs, pull requests, or markdown files.
3. **Zero Host Overloading (`D-010` Host Protection):** Production host `kraken-finland` operates with `3,907 MiB` physical RAM and `MemorySwapMax=0B` (zero swap). **NEVER run `pytest`, heavy backtests, or multi-hundred-MB Python scripts on `kraken-finland`.** All unit, integration, and regression testing must run locally on Windows (`python -m unittest`).
4. **Zero Fabricated Truth:** Never fabricate or simulate fills, balances, performance metrics, or test results. Real on-chain state and honest ledger records must govern all accounting.
5. **Zero Jurisdictional Spoofing:** Never use VPNs, residential proxies, or geolocation spoofing to bypass venue geofences. Respect all applicable local laws and regulations (`CA-ON`).

---

## 7. Emergency-Stop Hierarchy & Operational Recovery

Dominus implements a 3-tier emergency-stop hierarchy designed to fail closed safely without stranding live capital:

```
+-------------------------------------------------------------------------+
|                  EMERGENCY-STOP RESPONSE HIERARCHY                     |
+-------------------------------------------------------------------------+
| Level 1: Autonomy Pause (PAA_MASTER_STOP)                               |
|   Command: python scripts/paa_cli.py emergency-stop --reason "..."      |
|   Action:  Pauses autonomous LLM engineering & optimization loops.      |
|            Live trading daemons continue normal operation.              |
+-------------------------------------------------------------------------+
| Level 2: Full Trading & Autonomy Halt (KILL_SWITCH + PAA_MASTER_STOP)   |
|   Command: python scripts/paa_cli.py emergency-stop --include-trading   |
|   Action:  Atomically writes data/polymarket/KILL_SWITCH, stops live    |
|            systemd services, and executes out-of-band cancel_all_orders |
|            on Polymarket CLOB to purge resting Maker bids.              |
+-------------------------------------------------------------------------+
| Level 3: Autonomous Accounting Safeguard (ACCOUNTING_SAFEGUARD_ACTIVE)  |
|   Trigger: Discrepancy > $1.50 cash or > 0.75 ERC-1155 shares.          |
|   Action:  PAAAccountant automatically locks promotion & order routing; |
|            preserves open exit & redemption management.                 |
+-------------------------------------------------------------------------+
```

### 7.1 Hard Ruin Floors
- **Riskless Trading Ruin Floor:** **`$30.00`** (`riskless_hard_ruin_floor_usd = 30.0`). Zero-loss arbitrage execution is decoupled from directional halts and continues unless total equity drops below `$30.00`.
- **Directional Ruin Floor:** **`$42.00`** (`hard_ruin_floor_usd = 42.0`). Directional trading is halted if equity drops below `$42.00`.
- **Current Headroom:** Current NAV of `$263.94` provides **`+$233.94`** of safety headroom above the riskless ruin floor.

### 7.2 Safe Restart Predicates (`is_harvester_state_restart_safe`)
Live daemons may be safely restarted whenever:
1. `active_positions` count is `0`, OR
2. All remaining open positions consist exclusively of passive post-expiry UMA-settled or disputed locks (`is_post_expiry_uma_frozen_lock == True`) with `0` pending entry intents and `0` active non-maker orders.

---

## 8. Missing, Ambiguous or Unverifiable Parameters Schedule

In strict accordance with Requirement R8 ("If any mandate parameter is missing, ambiguous, or unverifiable, do not invent or assume authorization... report the exact missing information"), the following items are formally scheduled for explicit Owner affirmation:

| Parameter / Item | Current Operating State | Ambiguity / Question for Owner | Operating Default Applied |
| :--- | :--- | :--- | :--- |
| **1. Explicit Approved Capital Ceiling** | Liquid wallet cash = `$263.94`. | Does the Owner approve utilizing the full `$263.94` liquid collateral, or should an unencumbered cash buffer (e.g., `$250.00` ceiling with `$13.94` buffer) be enforced? | Operating assuming `$263.94` ceiling with mandatory `4.0%` cash reserve floor (`$10.56`). |
| **2. Staged Proposals Promotion Authority** | Proposals `v50_owner_control_package` and `v7_riskless_maximization` staged in `paa_staging/proposals/`. | Does the Owner authorize applying validated staged proposal patches directly to the active working tree without per-patch approval JSONs? | Standing authorization recognized for validated R0 improvements passing all 6 release gates per Requirements R7 and R10. |
| **3. Secondary Venue Live Roadmap** | 5 secondary venues active in read-only shadow certification. | At what capital milestone and legal entity milestone (`R-31`) should Ontario-compliant venues (`ForecastEx` / `STX Ontario`) be prepared for live activation? | Firmly locked in shadow mode until explicit written Owner authorization and Milestone `$500+` NAV. |

---

## 9. Mandate Affirmation & Operating Summary

- **Standing Live Trading Authorization:** **ACTIVE FOR VALIDATED R0 SLEEVES.**
- **Approved Capital Ceiling:** **`$263.94` pUSD.**
- **Maximum Correlated-Event Carry Exposure:** **`~$40.48` (`15%` reconciled NAV; `35%` NAV = `~$94.45` strictly for non-weather `0%`-fee instant-merge `C1` & pure-cash atomic `NegRiskAdapter` conversions).**
- **Maximum Leverage:** **`1.0x` (Strictly spot collateralized).**
- **Primary Venue:** **Polymarket on Polygon PoS (`chain_id=137`).**
- **Directional Alpha Sleeves:** **100% Locked in Shadow Research.**

*This Mandate is active and binding upon all Dominus processes, multi-agent swarms, and scheduled autonomous daemons.*
