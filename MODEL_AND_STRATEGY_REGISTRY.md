# DOMINUS — Authoritative Model & Strategy Registry (`MODEL_AND_STRATEGY_REGISTRY.md`)

**Campaign Standard:** DOMINUS v10.0 Supreme Profit & Operational Freedom  
**Last Reconciled:** `2026-11-16 UTC`  
**Governance Authority:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`)  
**Operating Capital Baseline:** **`$263.941518` (~`$263.94`) Liquid `pUSD`** | `0` Open Positions | `0` Active Disputes | Equity Tier = **`SCALE`**  
**Local Workspace:** `C:\Users\Anton\source\repos\Dominus`  
**Target Requirements:** `R3`, `R4`, `R6`, `R9`, `R12`

---

## 1. Executive Summary & Strategy Governance Architecture

This registry establishes the canonical, authoritative catalog of all quantitative models, strategies, research engines, and execution sleeves across the Dominus repository. It covers **63 research modules** in `src/polymarket_research/` and **94 distinct operational sleeves** partitioned into three strict risk tiers (**R0**, **R1**, and **R2**).

### 1.1 Risk Taxonomy & Execution Authorization

Under Dominus governance (`LIVE_TRADING_MANDATE.md` Section 5, `AGENTS.md` Section 4, and `stage_c_zero_loss_velocity.py` lines 53–130), every trading engine is classified into one of three risk regimes:

```
                    ┌────────────────────────────────────────────────────────┐
                    │               DOMINUS STRATEGY UNIVERSE                │
                    │               (94 Operational Sleeves)                 │
                    └──────────────────────────┬─────────────────────────────┘
                                               │
            ┌──────────────────────────────────┼──────────────────────────────────┐
            ▼                                  ▼                                  ▼
 ┌──────────────────────┐           ┌──────────────────────┐           ┌──────────────────────┐
 │          R0          │           │          R1          │           │          R2          │
 │ Locked-in Arbitrage  │           │   Strongly Hedged    │           │ Directional / Alpha  │
 │  (28 Active Sleeves) │           │ (34 Gated Sleeves)   │           │ (32 Shadow Sleeves)  │
 ├──────────────────────┤           ├──────────────────────┤           ├──────────────────────┤
 │ Payoff: min V(w) > C │           │ Payoff: Hedged with  │           │ Payoff: Probabilistic│
 │  unconditionally     │           │  bounded residual    │           │  drift / lattice     │
 │ Fees: Included       │           │ Gates: Multi-source, │           │ Status: HARD-DISABLED│
 │ Auth: STANDING LIVE  │           │  $500 NAV multileg   │           │  in live production  │
 └──────────────────────┘           └──────────────────────┘           └──────────────────────┘
```

| Risk Tier | Mathematical Definition | Fee & Slippage Requirement | Live Operational Authorization |
| :--- | :--- | :--- | :--- |
| **`R0` (Pure Riskless Arbitrage)** | $\min_{\omega \in \Omega} V_T(\omega) - \text{Total Cost} - \text{Fees} - \text{Slippage} > 0$ unconditionally across all possible resolution outcomes $\omega$ in state space $\Omega$. | Full taker fee curve, contract conversion fee, and worst-case execution slippage factored into net cost basis. | **STANDING LIVE AUTHORIZATION:** Authorized for autonomous live execution, order placement, and dynamic sizing without per-order human approval. |
| **`R1` (Strongly Hedged / Near-Riskless)** | Structurally hedged positions carrying quantifiable, bounded residual risks (such as sequential CLOB legging latency, oracle basis variance, or phrasing ambiguity). | Explicit residual risk haircut $\Delta R$ modeled; net edge must exceed expected adverse selection loss. | **GATED AUTHORIZATION:** Quarantined below milestone thresholds (e.g., sequential $\ge 3$-leg bundles quarantined below $\$500$ NAV; sensor snipes gated on dual-source consensus). |
| **`R2` (Directional / Lattice / Speculative)** | Payoff depends on statistical price drift, momentum, order flow imbalance, or 2D score lattice distributions without structural payoff guarantees. | Full slippage and fee friction charged against statistical alpha edge. | **HARD-LOCKED IN SHADOW MODE:** `riskless_only_mode = true`. Zero live capital allocated. Historical track record: $30\text{W} / 11\text{L}$, $-\$73.34$ net P&L. |

---

## 2. Authoritative Reconciled Capital & Risk Baseline (`2026-11-16 UTC`)

All order sizing, exposure caps, and risk budget allocations across all 94 sleeves operate strictly against real on-chain ground truth:

- **Funder Beacon Vault (`sig_type=3`, Safe / `POLY_1271`):** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`
  - Liquid Collateral: **`$263.941518` (~`$263.94`) Liquid `pUSD`**
  - Discrepancy vs Local Bankroll: **`$0.000000`** (`onchain_verified = True`)
- **Signer EOA (`sig_type=0`):** `0x9703b71686219d34869e8fb89a93263f9e0d50a5`
  - Gas Reserve: **`41.78 POL` (~`$3.70`)** for emergency Polygon L1 signing.
  - Gasless Execution: Polymarket Relayer V2 handles all `splitPosition`, `mergePositions`, `redeemPositions`, and `convertPositions` without spending native gas.
- **Three Reconciled NAV Definitions (Fully Converged):**
  1. *True Guaranteed-Floor NAV*: **`$263.94`** (Cash + `$0.00` floor on `0` open positions).
  2. *Mark-to-Bid Liquidation NAV*: **`$263.94`** (Cash + `$0.00` liquidation value on `0` open positions).
  3. *Persisted Harvester Book Equity*: **`$263.94`** (`$0.00` disputed haircut gap following UMA natural settlement of Nov 7 KMIA positions on `2026-11-14`).
- **Operating Capital Tier:** **`SCALE`** (Cleared $\$100$, $\$125$, $\$140$, $\$150$ M3.2, and $\$253$ Stage G milestones).
- **Hard Concentration Limits:**
  - Maximum Single-Event / Correlated Oracle Exposure: **`15.0%` of reconciled NAV = `$39.59`** (`max_correlated_oracle_event_nav_pct = 0.15`).
  - Portfolio Capital Utilization Cap: **`96.0%` = `$253.38`** (`portfolio_exposure_pct_scale = 0.96`).
  - Minimum Liquid Cash Reserve: **`4.0%` = `$10.56`** reserved for atomic merges, gas, and fee buffers.
  - Gatling Fast-Gun Instant Reserve: **`$22.00`** (`gatling_scale_fast_gun_reserve_max_usd = 22.0`).

---

## 3. Pure Riskless Arbitrage Registry (`R0` — 28 Sleeves)

### 3.1 Mathematical Proofs of Non-Negative Net Payoff Across All Settlement Outcomes

Every strategy admitted to Tier R0 satisfies the unconditional non-negative net payoff theorem:

$$\forall \omega \in \Omega: \quad V_T(\omega) - \sum_{i=1}^k \left( p_i \cdot s_i + \text{Fee}_{\text{taker}}(p_i, s_i) + \text{Slippage}(s_i) \right) - \text{Gas}_{\text{amortized}} \ge \delta_{\min} > 0$$

where $\Omega$ is the complete resolution state space, $p_i$ is the execution price of leg $i$, $s_i$ is the share quantity, and $\delta_{\min}$ is the minimum net profit threshold ($\ge 15\text{ bps}$).

---

### 3.2 Detailed R0 Sleeve Specifications

#### 1. Binary Complete Set Family (`C1`)
- **Sleeves:** `C1_BINARY_COMPLETE_SET`, `ZEROFEE1_C1_COMPLETE_SET`, `COMPLETE_SET`
- **Module:** `src/polymarket_research/riskless_protocol_v2_expansion.py` (L6720–6850, L21552–21829), `stage_c_zero_loss_velocity.py` (L107–108)
- **Trigger Condition:** Polymarket CLOB orderbook where Best Ask YES ($a_{\text{yes}}$) and Best Ask NO ($a_{\text{no}}$) satisfy:
  $$a_{\text{yes}} + a_{\text{no}} + \text{Fee}(a_{\text{yes}}) + \text{Fee}(a_{\text{no}}) < 1.0000 - \delta_{\min}$$
- **Mathematical Payoff Proof:**
  - State $\omega_1 = \text{YES Resolves True}$: YES token redeems for $\$1.0000$; NO token redeems for $\$0.0000$. Total gross payout = $\$1.0000$.
  - State $\omega_2 = \text{NO Resolves True}$: YES token redeems for $\$0.0000$; NO token redeems for $\$1.0000$. Total gross payout = $\$1.0000$.
  - Payoff is invariant across all states: $V_T(\omega) \equiv \$1.0000$ identically.
  - Realized Net Profit: $\$1.0000 - (a_{\text{yes}} + a_{\text{no}} + \text{Fees}) \ge \delta_{\min} > 0$.
- **Settlement & Merge Mechanism:** Gasless batch on-chain merge via Relayer V2 `mergePositions` (`enable_c1_gasless_batch_merge: true`). Instant collateral liberation in $\sim 18\text{ seconds}$ ($13,000\text{ bps/hr}$ velocity).
- **Fee Model:** $0.00\%$ on Macro, Weather, Sports, and Politics. On crypto: $Fee(p) = 0.07 \cdot p \cdot (1-p)$.

#### 2. Flash Mint Split-and-Sell Overround (`C1_SPLIT`)
- **Sleeves:** `C1_SPLIT_AND_SELL_OVERROUND`, `PRE_SPLIT_OVERROUND_MACHINE_GUN`, `V8_FLASH_SPLIT_OVERROUND`
- **Module:** `src/polymarket_research/riskless_protocol_v2_expansion.py` (L8734–8850, L24909–25311), `stage_c_zero_loss_velocity.py` (L13–17)
- **Trigger Condition:** Resting bids on Polymarket CLOB where Best Bid YES ($b_{\text{yes}}$) and Best Bid NO ($b_{\text{no}}$) satisfy:
  $$b_{\text{yes}} + b_{\text{no}} - \text{Fee}(b_{\text{yes}}) - \text{Fee}(b_{\text{no}}) > 1.0000 + \delta_{\min}$$
- **Mathematical Payoff Proof:**
  - CTF `splitPosition` mints 1 YES + 1 NO token from $\$1.0000$ collateral.
  - The engine immediately sells YES into $b_{\text{yes}}$ and NO into $b_{\text{no}}$.
  - Net Realized Cash: $(b_{\text{yes}} + b_{\text{no}} - \text{Fees}) - \$1.0000 > 0$.
  - Capital lockup duration: Exactly $0\text{ seconds}$ (immediate cash at trade execution, zero maturity exposure).

#### 3. Same-Oracle Dominance Box Family (`D1`)
- **Sleeves:** `D1_SAME_ORACLE_DOMINANCE_BOX`, `D1_4H_DOMINANCE_BOX`, `D1_QUIET_BOOK_BOX`, `D1_TELESCOPING_CANDLE_BRIDGE`
- **Module:** `src/polymarket_research/same_oracle_dominance_box.py`, `riskless_protocol_v2_expansion.py` (L5173–5287), `holistic_strategy_governance.py` (L144–153)
- **Trigger Condition:** Event $A$ logically implies Event $B$ ($A \implies B$, so $A \subseteq B$) under the identical oracle data source. Buy $B_{\text{YES}}$ and buy $A_{\text{NO}}$ when:
  $$p(B_{\text{YES}}) + p(A_{\text{NO}}) + \text{Fees} < 1.0000 - \delta_{\min}$$
- **Mathematical Payoff Proof:**
  - State $\omega_1 \in A$: Since $A \subseteq B$, event $B$ must also occur. Payout: $B_{\text{YES}}$ pays $\$1.00$, $A_{\text{NO}}$ pays $\$0.00$. Payout = $\$1.00$.
  - State $\omega_2 \in B \setminus A$: Event $B$ occurs, event $A$ does not occur. Payout: $B_{\text{YES}}$ pays $\$1.00$, $A_{\text{NO}}$ pays $\$1.00$. Payout = $\$2.00$ (bonus tail win!).
  - State $\omega_3 \in \Omega \setminus B$: Event $B$ does not occur, so $A$ cannot occur. Payout: $B_{\text{YES}}$ pays $\$0.00$, $A_{\text{NO}}$ pays $\$1.00$. Payout = $\$1.00$.
  - Minimum state payoff: $\min_{\omega} V_T(\omega) = \$1.0000$. Net profit: $\$1.0000 - \text{Cost} \ge \delta_{\min} > 0$.

#### 4. Clinched Resolution Bonds (`BOND1` / `UMA_READY1`)
- **Sleeves:** `BOND1_UMA_RESOLUTION_CARRY`, `BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY`, `UMA_READY1_LIVENESS_PRIORITY`
- **Module:** `src/polymarket_research/riskless_protocol_v2_expansion.py` (L980–1050), `holistic_strategy_governance.py` (L154–172)
- **Trigger Condition:** An event where the physical outcome has occurred, UMA Optimistic Oracle proposal has passed the dispute challenge window with $0$ disputes, or official data has locked $p_{\text{model}} \ge 0.9999$, yet winning shares trade at a discount ($p \le 0.9980$, e.g., $0.9920 - 0.9960$).
- **Mathematical Payoff Proof:** Payout is guaranteed $\$1.0000$ upon oracle confirmation. Profit = $\$1.0000 - p_{\text{entry}} > 0$. Capital velocity is enforced: lockup $\le 2\text{ hours}$, yield $\ge 15.0\text{ bps/hr}$.

#### 5. Clinched Dead-Leg Split-to-Sell (`C2` Engine)
- **Sleeves:** `CLINCH_DEAD_SPLIT_LOCK`, `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER`
- **Module:** `src/polymarket_research/stage_c_zero_loss_velocity.py` (L13–17, L1460–1580)
- **Trigger Condition:** Market is $100\%$ mathematically clinched ($p_{\text{model}} \ge 0.9999$). Irrational resting bids exist on the dead leg ($b_{\text{dead}} \ge \$0.0080$).
- **Mathematical Payoff Proof:**
  - Execute `splitPosition`: $\$1.0000 \to 1\text{ Winning Share} + 1\text{ Dead Share}$.
  - Sell dead share into resting bid $b_{\text{dead}}$: Cash received = $+b_{\text{dead}} - \text{Fee}$.
  - Redeem winning share at maturity: Cash received = $+\$1.0000$.
  - Net Profit: $(\$1.0000 + b_{\text{dead}} - \text{Fee}) - \$1.0000 = b_{\text{dead}} - \text{Fee} > 0$.
  - Fail-safe: If bid disappears during submission, immediately call `mergePositions` to recover $\$1.0000$ collateral with zero loss.

#### 6. NegRisk Synthetics & Subsets (`NR0` / `NR2` / `NR_M1`)
- **Sleeves:** `NR_M1_DEAD_SEED_OVERROUND`, `NR2_PURE_CASH_CONVERT`, `NR2_CONVERT_NO_SUBSET_ARB`, `NR0_ZERO_FEE_SLATE_ARB`
- **Module:** `src/polymarket_research/detectors_complete_set_and_negrisk.py`, `riskless_protocol_v2_expansion.py` (L1556–1738)
- **Trigger Condition:** Mutually exclusive NegRisk market where $\sum_{i=1}^N a_i < 1.0000$ or synthetic NO-conversion delivers collateral at cost $< \$1.0000$.
- **Mathematical Payoff Proof:** NegRisk contract `convertPositions` guarantees conversion of $1\text{ NO}$ across all $N$ outcomes into $(N-1)$ dollars of collateral, locking riskless cash.

#### 7. Calendar Monotonicity & Macro Partitions (`CAL1` / `COND1`) — Unblocked via PCL-001
- **Sleeves:** `CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX`, `V7_CALENDAR_MONOTONE_BOX`, `COND1_MACRO_PARTITION_BOX`, `FED1_CENTRAL_BANK_LP_BOX`, `AFF1_FROZEN_SUBPERIOD_COLLAPSE`
- **Module:** `src/polymarket_research/stage_c_zero_loss_velocity.py` (L207–208, L359–363, L762, L930–970, L986–996)
- **Trigger Condition:**
  - `CAL1`: Cumulative deadline monotonicity ($T_{\text{early}} \le T_{\text{late}}$) where survival to $T_{\text{late}}$ implies survival to $T_{\text{early}}$. Net pair cost $< 1.0000$.
  - `COND1`: Exhaustive binary macro partition where sum of mutually exclusive states $< 1.0000$.
- **Mathematical Payoff Proof:** Invariant state payout $\ge \$1.0000$ across all calendar or macro outcomes.

#### 8. Sports Market Parity (`SP1` / `SP3` / `SP4`)
- **Sleeves:** `SP1_NBA_ZERO_FEE_BOX`, `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX`, `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION`, `DC1_DOUBLE_CHANCE_1X2_PARITY`
- **Module:** `src/polymarket_research/riskless_protocol_v2_expansion.py` (L6361–6447), `tradfi_sports_zero_fee_engine.py`
- **Trigger Condition:** Pre-match zero-fee score partition or double-chance parity where synthetic complete set cost $< 1.0000$.

---

## 4. Strongly Hedged / Near-Riskless Registry (`R1` — 34 Sleeves)

R1 strategies possess structural economic hedges but carry bounded residual risks. Each sleeve requires an explicit residual-risk analysis, documented failure modes, and gate-keeping safeguards before execution:

| Sleeve Identifier | Structural Hedge Description | Identified Residual Risk & Failure Modes | Enforced Safeguard & Operational Gate | Current Operational State |
| :--- | :--- | :--- | :--- | :--- |
| **`MULTI_LEG_BUNDLE`** | $\ge 3$ sequential CLOB legs forming complete set or basket | Non-atomic fill latency: Leg 1 and 2 execute; Leg 3 slips or orderbook thins, leaving an unhedged directional residual (`MULTI_LEG_RESIDUAL`). | **Quarantined below $\$500$ NAV** (`multileg_3plus_min_reconciled_nav_usd = 500.0`, AGENTS.md Rule 4). Allowed only if atomic on-chain or inventory-backed. | **QUARANTINED** (Below $\$500$ NAV) |
| **`S2_EXACT_TWAP_LOCK`** | Continuous sampling against Pyth/Chainlink oracle TWAP accumulator | Discrete sampling error vs oracle accumulator, final-candle jump volatility, network latency jitter during terminal lock. | EV Student-t($df=5$) supervisor; strict cushion requirements ($cushion \ge 4.0\%$); final-window restriction ($rem \le 26\text{s}$). | **PAUSED** in live config; active in shadow |
| **`S2_RTDS_EXACT_TWAP_INTEGRATOR`** | Real-time RTDS WebSocket accumulator integration | WebSocket feed interruption, out-of-order sequence ticks, oracle timestamp drift. | Dual-feed redundant accumulator; fail-closed disconnect abort. | **PAUSED** in live config; active in shadow |
| **`W_PRUNE1_DEAD_NO_BOND`** | Buys dead NO shares on weather strike already physically surpassed | Official NOAA SPECI retroactive METAR correction; sensor hardware malfunction; ambiguous UMA phrasing (KMIA dispute). | Multi-station cross-validation; dual-source WU METAR verification; 15% event concentration cap ($39.59$). | **ACTIVE** (Single-leg post-clinch gated by $p_{\text{model}} \ge 0.999$) |
| **`W1_SOLAR_PEAK_LOCK`** | Solar diurnal radiation curve monotonicity lock | Abnormal cloud cover or thunderstorm optical deflection creating non-monotonic temperature dip. | Dual-source pyranometer consensus; max 5% NAV per station. | **PAUSED** in live config |
| **`SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK`** | Irreversible in-game milestone lock (e.g., points scored) | Retroactive official scorer correction; VAR review reversal; game cancellation/forfeit under league rules. | Official league feed consensus (`enable_official_league_direct_feeds: true`); 60s post-milestone debounce. | **ACTIVE** (Post-clinch only, $p_{\text{model}} \ge 0.999$) |
| **`SYNTHETIC_MAKER_QUOTER`** | Posts resting Maker bid/ask quotes, hedging dynamically upon fill | Adverse selection trade-through before cancel-replace cycle completes; exchange matching engine latency spike. | Microsecond cancel-replace debounce; max queue position tracking; hardware watchdog. | **ACTIVE** (With synthetic maker WS shield) |
| **`ZF_INTRADAY_MAKER_BOX`** | Zero-fee intraday market-making across binary rungs | One-sided fill during rapid market jump; fee regime shift. | Paired inventory completion enforcement; inventory-backed maker completion. | **ACTIVE** |
| **`CM_B3_PYTH_BARRIER_BOX`** | Intra-day barrier touch lock using Pyth high-frequency feed | Pyth publisher confidence band expansion; anomalous single-slot price outlier. | Confidence band clamp ($conf / price \le 0.0015$); 3-tick confirmation. | **PAUSED** in live config |
| **`B2_BARRIER_NO_LOCK`** | Ultra-late barrier NO lockup | Tail wick penetration in final candles before resolution. | Ultra-late expiry gate ($rem \le 1500\text{s}$); $p_{\text{model}} \ge 0.9990$. | **ACTIVE** |
| **`TEN1_TENNIS_RETIREMENT_CORRIDOR`** | Set-spread and match corridor in ATP/WTA tennis | Player injury retirement rules: Polymarket voids vs settles match winner differently than bookmaker rules. | Rulebook clause normalization; void-safe set pairs only. | **SHADOW ONLY** |
| **`LP1_NFL_EXACT_MARGIN_BOX`** | NFL point margin and moneyline spread implication box | Mid-game weather delay; rulebook overtime ambiguity. | Final-quarter execution only; official league direct feed. | **SHADOW ONLY** |

---

## 5. Directional, Lattice & Speculative Registry (`R2` — 32 Sleeves)

All Tier R2 strategies rely on statistical drift, momentum, orderflow predictive models, or bivariate lattices. In accordance with the Owner's Mandate and `AGENTS.md` Rule 4, **all R2 directional strategies are 100% HARD-DISABLED in live production** (`directional.riskless_only_mode = true`).

### 5.1 Historical Directional Ledger Analysis
- **Track Record:** 41 total directional trades = $30\text{W} / 11\text{L}$ ($73.2\%$ win rate), but **$-\$73.3385$ net realized P&L** due to catastrophic asymmetric tail losses on unhedged crypto momentum trades.
- **Retired Modules:**
  1. `SLEEVE_1_SUBHOURLY_15M`: 15-minute directional crypto momentum. Net P&L: $-\$32.18$. **Hard-disabled.**
  2. `SLEEVE_1_CORE_302`: 1-hour directional crypto trend-following. Net P&L: $-\$28.45$. **Hard-disabled.**
  3. `SOC2_EXACT_SCORE_2D_LATTICE`: Bivariate Poisson soccer score lattice. Net P&L: $-\$12.71$. **Hard-disabled.**
- **Standing Live Prohibition:** R2 strategies may NEVER be activated live without formal Purged Walk-Forward Optimization ($N \ge 50$ out-of-sample trades, Profit Factor $\ge 1.45$, Probability of Backtest Overfitting $PBO \le 0.20$), explicit Owner written approval, and capital separated from the R0 compounding pool.

### 5.2 R2 Shadow Telemetry Engines
The following 32 directional sleeves run continuously in read-only shadow telemetry to benchmark model calibration without risking live capital:
- `SLEEVE_BTC_5M_SNIPER_SHADOW`, `SLEEVE_SOL_5M_CANARY_SHADOW`, `SLEEVE_XAU_15M_MAKER_SHADOW`, `SLEEVE_HYBRID_ZSPLIT_SHADOW`
- `B1_CONVEX_TAIL_YES`, `B4_TOUCHED_BARRIER_WICK_LOCK`, `CM_SHOCK_PYTH_CATALYST`, `CM_U1_PYTH_CLOSE_LOCK`
- `CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION`, `D2_12PM_BINANCE_BOX`, `EQ1_PYTH_EQUITY_DOMINANCE_BOX`
- `HALFTIME_FREEZE_OFFSET_BOX`, `INTRA_BUTTERFLY_DOMINANCE`, `M1_OR_M2_STRIKE_SVI`, `M4_SHOCK_STRIKE_CATCHUP`
- `P1_PREOPEN_MAKER_STRADDLE`, `S4H_CHAINLINK_CONVERGENCE`, `S5M_CHAINLINK_SNIPER`, `SOC_CORNERS`
- `U1_DAILY_UPDOWN_LOCK`, `W2_ENSEMBLE_VALUE`, `W2_MAKER_OVERROUND`, `W3_WEATHER_SLATE_ARB`
- Additional experimental shadow variants documented in `alpha_124_shadow_daemon.py`.

---

## 6. Master 94-Sleeve Operational Matrix

The following matrix provides the definitive, complete catalog across all 94 operational sleeves:

| # | Sleeve Identifier | Family Code | Risk Tier | Mathematical Payoff Guarantee | Primary Module | Live Status | Operational Constraints |
| :---: | :--- | :---: | :---: | :--- | :--- | :---: | :--- |
| 1 | `C1_BINARY_COMPLETE_SET` | `A` | **R0** | Guaranteed $\$1.00$ payout in all states $\omega$ | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Gasless Relayer V2 batch merge |
| 2 | `ZEROFEE1_C1_COMPLETE_SET` | `A` | **R0** | Guaranteed $\$1.00$ payout; 0% fee schedule | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Min edge $\ge 15\text{ bps}$ |
| 3 | `COMPLETE_SET` | `A` | **R0** | Synthesized $1\text{ YES} + 1\text{ NO} = \$1.00$ | `net_alpha_opportunity_engine.py` | **ACTIVE** | Valid condition ID pair |
| 4 | `C1_SPLIT_AND_SELL_OVERROUND` | `A` | **R0** | Mint $\$1.00 \to \text{YES}+\text{NO}$, sell bids $> \$1.00$ | `stage_c_zero_loss_velocity.py` | **ACTIVE** | $0\text{s}$ lockup; bid depth $\ge 1.35\times$ |
| 5 | `V8_FLASH_SPLIT_OVERROUND` | `A` | **R0** | WebSocket-triggered instant split & sweep | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Pre-split inventory or atomic |
| 6 | `PRE_SPLIT_OVERROUND_MACHINE_GUN` | `A` | **R0** | Pre-minted inventory sell into bid overround | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Max 3 concurrent slots |
| 7 | `D1_SAME_ORACLE_DOMINANCE_BOX` | `F` | **R0** | Payoff $V(B) \ge V(A)$ when $A \subseteq B$ | `same_oracle_dominance_box.py` | **ACTIVE** | Max clip $\$22.00$; 15% event cap |
| 8 | `D1_4H_DOMINANCE_BOX` | `F` | **R0** | Sub-hourly 4H candle dominance lock | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Same oracle feed; TTE $\le 180\text{s}$ |
| 9 | `D1_QUIET_BOOK_BOX` | `F` | **R0** | Thin book maker-anchor dominance lock | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Max clip $\$22.00$ |
| 10 | `D1_TELESCOPING_CANDLE_BRIDGE` | `F` | **R0** | Multi-timeframe telescoping candle lock | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Strict strike ordering $K_1 \le K_2$ |
| 11 | `BOND1_UMA_RESOLUTION_CARRY` | `CARRY` | **R0** | Clinched/proposed winning share at discount | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Lockup $\le 2\text{h}$; velocity $\ge 15\text{ bps/hr}$ |
| 12 | `BOND2_MOOV2_WHITELIST_FINAL_HOUR` | `CARRY` | **R0** | Final-hour whitelisted resolution carry | `riskless_protocol_v2_expansion.py` | **ACTIVE** | $0$ disputes; $p \le 0.998$ |
| 13 | `UMA_READY1_LIVENESS_PRIORITY` | `CARRY` | **R0** | Proposed outcome with expired challenge | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Instant redemption ready |
| 14 | `CLINCH_DEAD_SPLIT_LOCK` | `C2` | **R0** | Split $\$1 \to \text{Win}+\text{Dead}$, sell dead bid $\ge 0.8\text{c}$ | `stage_c_zero_loss_velocity.py` | **ACTIVE** | $p_{\text{model}} \ge 0.9999$; auto-merge fallback |
| 15 | `MKR_LOCK1_POST_CLINCH_REBATE` | `C2` | **R0** | Clinched maker rebate sweeper | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Max 12 slots; FIFO #1 |
| 16 | `NR_M1_DEAD_SEED_OVERROUND` | `NR` | **R0** | $m=1$ dead-seed NegRisk contract convert | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Atomic on-chain conversion |
| 17 | `NR2_PURE_CASH_CONVERT` | `NR` | **R0** | $m=2$ NegRisk 2-leg convert to cash | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Strict 2-leg cash conversion |
| 18 | `NR2_CONVERT_NO_SUBSET_ARB` | `NR` | **R0** | NegRisk NO subset conversion lock | `detectors_complete_set_and_negrisk.py` | **ACTIVE** | $\sum \text{ask} < 1.00$ |
| 19 | `NR2_2LEG_CONVERT_NO_SUBSET_ARB` | `NR` | **R0** | 2-leg subset conversion arbitrage | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Fee-adjusted net cost $< 1.00$ |
| 20 | `NR0_ZERO_FEE_SLATE_ARB` | `NR` | **R0** | Full slate complete set NegRisk conversion | `detectors_complete_set_and_negrisk.py` | **GATED** | Requires atomic split/convert |
| 21 | `CAL1_DEADLINE_SURVIVAL_LADDER` | `CAL` | **R0** | Monotonic deadline survival implication | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Unblocked via PCL-001; $T_1 \le T_2$ |
| 22 | `V7_CALENDAR_MONOTONE_BOX` | `CAL` | **R0** | Cumulative calendar timeline box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Verified deadline progression |
| 23 | `COND1_MACRO_PARTITION_BOX` | `COND` | **R0** | Exhaustive binary macro partition | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Unblocked via PCL-001; 0% fee |
| 24 | `FED1_CENTRAL_BANK_LP_BOX` | `MACRO` | **R0** | FOMC rate decision partition complete set | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Exhaustive rate outcome set |
| 25 | `AFF1_FROZEN_SUBPERIOD_COLLAPSE` | `MACRO` | **R0** | Subperiod collapse into parent market | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Mathematical dominance verified |
| 26 | `SP1_NBA_ZERO_FEE_BOX` | `SPORTS` | **R0** | NBA moneyline/spread 0%-fee complete set | `tradfi_sports_zero_fee_engine.py` | **ACTIVE** | Pre-game only (no 3s in-play delay) |
| 27 | `SP3_SPORTS_CORRIDOR_DOMINANCE` | `SPORTS` | **R0** | Multi-outcome score corridor dominance | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Pre-game only (in-play blocked; `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE` PAUSED) |
| 28 | `LP_2A_COVER_FLOOR_COMPLETE_SET` | `LP` | **R0** | Floor-covered complete set LP lock | `stage_c_zero_loss_velocity.py` | **PAUSED** | Paused live (`enable_v8_lp_2a_cover_floor_complete_set: false`, Domain A frozen per `PCL-039`) |
| 29 | `MULTI_LEG_BUNDLE` | `ML` | **R1** | $\ge 3$ sequential CLOB legs bundle | `riskless_protocol_v2_expansion.py` | **QUARANTINED** | Blocked below $\$500$ NAV (D-007) |
| 30 | `MULTI_LEG_RESIDUAL` | `ML` | **R1** | Legged-out execution residual management | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Emergency salvage & unwind |
| 31 | `S2_EXACT_TWAP_LOCK` | `S2` | **R1** | Real-time Pyth TWAP accumulator lock | `exact_twap_lock_engine.py` | **PAUSED** | Live paused; active in shadow |
| 32 | `S2_RTDS_EXACT_TWAP_INTEGRATOR` | `S2` | **R1** | RTDS feed accumulator integrator | `exact_twap_lock_engine.py` | **PAUSED** | Live paused; active in shadow |
| 33 | `W_PRUNE1_DEAD_NO_BOND` | `WX` | **R1** | Surpassed METAR weather strike NO bond | `weather_metar_engine.py` | **ACTIVE** | Dual-source WU METAR; $p \ge 0.999$ |
| 34 | `W_PRUNE1_NR0_BASKET` | `WX` | **R1** | Multi-station weather NO basket | `weather_metar_engine.py` | **PAUSED** | Live paused |
| 35 | `W_SOLAR1_POST_2351_LOCK` | `WX` | **R1** | Post-solar-noon temperature peak lock | `alpha_124_shadow_daemon.py` | **PAUSED** | Live paused |
| 36 | `W1_SOLAR_PEAK_LOCK` | `WX` | **R1** | Diurnal solar cycle radiation lock | `weather_metar_engine.py` | **PAUSED** | Live paused |
| 37 | `SP2_NBA_ENDGAME_LOCK` | `SPORTS` | **R1** | Late 4th quarter irreversible lead lock | `uma_nba_endgame_engine.py` | **ACTIVE** | $p_{\text{model}} \ge 0.999$; lead $\ge 15\text{ pts}$ |
| 38 | `SP4_INGAME_MILESTONE_IRREV` | `SPORTS` | **R1** | Irreversible in-game milestone prop lock | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Official league feed; $p \ge 0.999$ |
| 39 | `SP4_SUBPERIOD_CLINCH_PROP` | `SPORTS` | **R1** | Half/quarter clinch prop expansion | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Post-period confirmation |
| 40 | `CL1_MULTISPORT_POST_REVIEW` | `SPORTS` | **R1** | Post-replay official review score clinch | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Official score confirmation |
| 41 | `SYNTHETIC_MAKER_QUOTER` | `MKR` | **R1** | Dynamic maker quoting with auto-hedge | `synthetic_maker_quoter.py` | **ACTIVE** | Microsecond debounce; WS shield |
| 42 | `ZF_INTRADAY_MAKER_BOX` | `MKR` | **R1** | Zero-fee binary intraday maker box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Inventory-backed completion |
| 43 | `D1_MAKER_ANCHOR_BOX` | `MKR` | **R1** | Resting Maker bid on dominant rung | `stage_c_zero_loss_velocity.py` | **PAUSED** | Unclinched 2-leg maker paused |
| 44 | `ZERO_FEE_MAKER_ANCHOR_BOX` | `MKR` | **R1** | 0% fee resting maker anchor | `stage_c_zero_loss_velocity.py` | **PAUSED** | Unclinched 2-leg maker paused |
| 45 | `MKR_REWARD_LOCKED_CARRY` | `MKR` | **R1** | Polymarket maker reward locked carry | `stage_c_zero_loss_velocity.py` | **PAUSED** | Midbook unhedged paused |
| 46 | `MKR_REWARD_COMPLETE_SET_SHIELD`| `MKR` | **R1** | Complete-set shielded liquidity mining | `riskless_protocol_v2_expansion.py` | **ACTIVE** | Inventory-backed; zero directional |
| 47 | `SINGLE_LEG_LOCK` | `SLL` | **R1** | Single-leg post-clinch taker lock | `stage_c_zero_loss_velocity.py` | **ACTIVE** | $p_{\text{model}} \ge 0.9990$ |
| 48 | `SINGLE_LEG_MAKER_LOCK` | `SLL` | **R1** | Single-leg post-clinch maker anchor | `stage_c_zero_loss_velocity.py` | **ACTIVE** | FIFO #1 hold; clip $\le \$13.00$ |
| 49 | `CLINCH_WATCHLIST_REG` | `C2` | **R1** | WebSocket clinch watchlist monitor | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Fast FAK sweep on bid arrival |
| 50 | `B2_BARRIER_NO_LOCK` | `BARR` | **R1** | Ultra-late crypto barrier NO lock | `stage_c_zero_loss_velocity.py` | **ACTIVE** | $rem \le 1500\text{s}$; $p \ge 0.9990$ |
| 51 | `B3_BARRIER_MONO_BOX` | `BARR` | **R1** | Barrier monotonicity pair lock | `barrier_onetouch_svi_engine.py` | **SHADOW** | Shadow validation |
| 52 | `CM_B2_PYTH_SESSION_NO_LOCK` | `PYTH` | **R1** | Pyth session-close NO lock | `alpha_124_shadow_daemon.py` | **SHADOW** | Shadow validation |
| 53 | `CM_B3_PYTH_BARRIER_BOX` | `PYTH` | **R1** | Pyth barrier corridor box | `alpha_124_shadow_daemon.py` | **PAUSED** | Live paused |
| 54 | `GAS1_AAA_GASOLINE_LOCK` | `COMM` | **R1** | AAA gasoline retail price report lock | `stage_c_zero_loss_velocity.py` | **PAUSED** | Live paused |
| 55 | `TEN1_TENNIS_RETIREMENT_SAFE` | `SPORTS` | **R1** | Tennis set-corridor retirement-safe box | `tradfi_sports_zero_fee_engine.py` | **SHADOW** | Rulebook clause normalization |
| 56 | `LP1_NFL_EXACT_MARGIN_SPREAD` | `SPORTS` | **R1** | NFL margin/moneyline spread box | `tradfi_sports_zero_fee_engine.py` | **SHADOW** | Shadow testing |
| 57 | `LP1_CROSS_MARKET_PARTITION` | `LP` | **R1** | Cross-market partition implication box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Class B proof verified |
| 58 | `LP2_ELECTION_CONDITIONAL_DAG` | `LP` | **R1** | Election outcome implication DAG | `market_proposition_graph.py` | **SHADOW** | Directed acyclic graph proof |
| 59 | `LP_COMP1_SPORTS_TRIANGLES` | `SPORTS` | **R1** | Sports triangle arbitrage corridor | `stage_c_zero_loss_velocity.py` | **PAUSED** | Live paused |
| 60 | `NR3_SYNTHETIC_ALL_YES_OVR` | `NR` | **R1** | Synthetic all-YES NegRisk overround | `stage_c_zero_loss_velocity.py` | **PAUSED** | Requires atomic split verification |
| 61 | `NR4_OPTIMAL_CHANNEL_CONVERT` | `NR` | **R1** | Optimal channel NegRisk conversion | `v7_polytope_marginal_arb.py` | **SHADOW** | Polytope solver |
| 62 | `NR5_LOTTERY_FREEROLL_CONVERT` | `NR` | **R1** | Free-roll longshot NegRisk convert | `v7_polytope_marginal_arb.py` | **SHADOW** | Polytope solver |
| 63 | `NR_CONV_NO_BASKET_ARB` | `NR` | **R1** | Multi-leg NO basket conversion | `detectors_complete_set_and_negrisk.py` | **SHADOW** | Shadow validation |
| 64 | `XV_INTRA_SPLIT_MERGE` | `XV` | **R1** | Cross-venue intra-asset split & merge | `cross_venue_riskless_shadow.py` | **SHADOW** | Gate 0 CA-ON compliance lock |
| 65 | `XV_TAKER_BOX_OR_CORRIDOR` | `XV` | **R1** | Cross-venue taker corridor arbitrage | `cross_venue_riskless_shadow.py` | **SHADOW** | Gate 0 CA-ON compliance lock |
| 66 | `XV_SUBSET_NO_2LEG_BOX` | `XV` | **R1** | Cross-venue 2-leg subset NO box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Class B proof verified |
| 67 | `FT_DUP1_CROSS_EVENT_BOX` | `FT` | **R1** | Cross-event duplicate equivalence box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Identical condition verified |
| 68 | `FT_STRIKE1_DOMINANCE_BOX` | `FT` | **R1** | Strike ladder verified dominance box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Proven strike ordering |
| 69 | `YIELD_STACKED_CARRY_BOX` | `CARRY` | **R1** | Yield-stacked holding carry box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Proven net positive payoff |
| 70 | `TAIL_BOUNDARY_001_ARB` | `BARR` | **R1** | Boundary condition tail arbitrage | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Class B verified |
| 71 | `N1_NEGRISK_CROSS_BOX` | `NR` | **R1** | NegRisk cross-event corridor box | `stage_c_zero_loss_velocity.py` | **ACTIVE** | Net floor edge $> 0$ |
| 72 | `REBOOT1_POST_ONLY_AUCTION` | `AUCT` | **R1** | Post-halt auction book cleaner | `polymarket_live_harvester.py` | **ACTIVE** | Post-only execution |
| 73 | `SLEEVE_1_SUBHOURLY_15M` | `DIR` | **R2** | 15m crypto momentum directional | `directional_wfo_shadow_sleeves.py` | **DISABLED** | -$32.18 historical loss; hard-disabled |
| 74 | `SLEEVE_1_CORE_302` | `DIR` | **R2** | 1h crypto trend directional model | `directional_wfo_shadow_sleeves.py` | **DISABLED** | -$28.45 historical loss; hard-disabled |
| 75 | `SOC2_EXACT_SCORE_2D_LATTICE` | `DIR` | **R2** | 2D Poisson bivariate soccer lattice | `stage_c_zero_loss_velocity.py` | **DISABLED** | -$12.71 historical loss; hard-disabled |
| 76 | `SOC2_SCORE_TOTAL_BTTS_LATTICE`| `DIR` | **R2** | Score total / BTTS joint lattice | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 77 | `SOC1_THREE_WAY_REG_SYNTHETIC` | `DIR` | **R2** | 3-way regulation synthetic model | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 78 | `SOC1_THREE_WAY_REG_BOX` | `DIR` | **R2** | 3-way regulation regulation box | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 79 | `SP1_NBA_SPREAD_POLISH_MIDDLE` | `DIR` | **R2** | NBA middle polishing speculative | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 80 | `SP3_NFL_EXACT_MARGIN_MIDDLE` | `DIR` | **R2** | NFL key number margin middle | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 81 | `B1_CONVEX_TAIL_YES` | `DIR` | **R2** | Out-of-the-money convex tail buy | `alpha_124_shadow_daemon.py` | **DISABLED** | Hard-disabled |
| 82 | `B4_TOUCHED_BARRIER_WICK_LOCK` | `DIR` | **R2** | High-beta barrier touch speculation | `stage_c_zero_loss_velocity.py` | **DISABLED** | Hard-disabled |
| 83 | `SLEEVE_BTC_5M_SNIPER_SHADOW` | `SHADOW` | **R2** | 5m BTC lead-lag sniper shadow | `alpha_124_shadow_daemon.py` | **SHADOW** | Read-only telemetry |
| 84 | `SLEEVE_SOL_5M_CANARY_SHADOW` | `SHADOW` | **R2** | 5m SOL lead-lag canary shadow | `alpha_124_shadow_daemon.py` | **SHADOW** | Read-only telemetry |
| 85 | `SLEEVE_XAU_15M_MAKER_SHADOW` | `SHADOW` | **R2** | 15m Gold (XAU) maker shadow | `alpha_124_shadow_daemon.py` | **SHADOW** | Read-only telemetry |
| 86 | `SLEEVE_HYBRID_ZSPLIT_SHADOW` | `SHADOW` | **R2** | Hybrid Z-split directional shadow | `alpha_124_shadow_daemon.py` | **SHADOW** | Read-only telemetry |
| 87 | `M1_OR_M2_STRIKE_SVI` | `SVI` | **R2** | SVI implied volatility surface scalper | `multistrike_svi_scalper.py` | **SHADOW** | Volatility surface research |
| 88 | `M3_LADDER_MONO_BOX` | `SVI` | **R2** | Multi-strike ladder arbitrage model | `alpha_124_shadow_daemon.py` | **SHADOW** | Volatility surface research |
| 89 | `M4_SHOCK_STRIKE_CATCHUP` | `SVI` | **R2** | Post-shock strike catchup model | `alpha_124_shadow_daemon.py` | **SHADOW** | Research only |
| 90 | `CM_SHOCK_PYTH_CATALYST` | `PYTH` | **R2** | Crypto catalyst shock model | `alpha_124_shadow_daemon.py` | **SHADOW** | Research only |
| 91 | `CM_U1_PYTH_CLOSE_LOCK` | `PYTH` | **R2** | Pyth daily close speculation | `alpha_124_shadow_daemon.py` | **SHADOW** | Research only |
| 92 | `CRY_INC1_BINANCE_INCLUSION` | `CRYPTO` | **R2** | Binance token inclusion predictor | `alpha_124_shadow_daemon.py` | **SHADOW** | Research only |
| 93 | `W2_ENSEMBLE_VALUE` | `WX` | **R2** | ECMWF/GFS ensemble weather value | `alpha_124_shadow_daemon.py` | **SHADOW** | Directional forecast research |
| 94 | `W2_MAKER_OVERROUND` | `WX` | **R2** | Weather maker overround quoter | `alpha_124_shadow_daemon.py` | **SHADOW** | Directional forecast research |

---

## 7. Verification Commands & Regression Testing

To verify strategy eligibility, allowlist admissions, and payoff mathematical proofs independently on Windows:

```powershell
# 1. Verify unblocked CAL1 & COND1 allowlist admissions in stage_c_zero_loss_velocity:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_stage_c_zero_loss_velocity.py -v

# 2. Verify DynamicMarginalCapitalAllocator and zero-loss frontier velocity:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v550_zero_loss_frontier_and_velocity.py -v

# 3. Verify restriction reassessment, CWCE correlated exposure, and reservation ledger:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v60_restriction_reassessment_and_allocator.py -v
```
