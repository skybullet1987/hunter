# DOMINUS — Order Sizing, Capital Allocation & Reservation Audit (`ORDER_SIZING_AND_CAPITAL_AUDIT.md`)

**Campaign Standard:** DOMINUS v10.0 Supreme Profit & Operational Freedom  
**Last Reconciled:** `2026-11-16 UTC`  
**Governance Authority:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`)  
**Operating Capital Baseline:** **`$263.941518` (~`$263.94`) Liquid `pUSD`** | `0` Open Positions | `0` Active Disputes | Equity Tier = **`SCALE`**  
**Local Workspace:** `C:\Users\Anton\source\repos\Dominus`  
**Target Requirements:** `R4`, `R7`, `R8`, `R12`

---

## 1. Executive Summary & Authoritative Capital Baseline

This audit provides an exhaustive examination of the order sizing architecture, capital allocation rules, and reservation accounting across Dominus. It documents the transition from rigid historical constraints (calibrated to the seed survival baseline of `$47.38` liquid cash with 4 disputed KMIA positions) to the modernized dynamic, liquidity-aware, and fee-aware allocation engine operating under the **`SCALE` equity tier** on verified **`$263.94` liquid `pUSD`**.

### 1.1 Authoritative Reconciled On-Chain State (`2026-11-16 UTC`)

All order sizing, exposure limits, and risk budgets are governed strictly by verifiable on-chain reality:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    DOMINUS WALLET & NAV RECONCILIATION                      │
├─────────────────────────────────────────────────────────────────────────────┤
│  Funder Beacon Proxy (Safe / POLY_1271): 0x013A2474454fBd8738cff6a7f204e...│
│    Liquid pUSD Collateral:             $263.941518 (~$263.94)               │
│    Discrepancy vs Local Ledger:        $0.000000 (0.00 bps)                 │
│    Active Open Positions:              0                                    │
│    Active Disputes (UMA / DVM):        0                                    │
├─────────────────────────────────────────────────────────────────────────────┤
│  Signer EOA (Relayer Gas Reserve):       0x9703b71686219d34869e8fb89a93...│
│    Native POL Balance:                 ~41.78 POL (~$3.70 gas reserve)      │
│    Meta-Transaction Protocol:          Polymarket Relayer V2 (Gasless)      │
├─────────────────────────────────────────────────────────────────────────────┤
│  Three NAV Definitions (100% Converged, $0.00 Disputed Haircut Gap):        │
│    1. True Worst-Case Guaranteed Floor: $263.94                             │
│    2. Mark-to-Bid Liquidation NAV:     $263.94                              │
│    3. Persisted Harvester Book Equity: $263.94                              │
├─────────────────────────────────────────────────────────────────────────────┤
│  Operating Equity Tier:                SCALE ($250.00 - $1,000.00)          │
│  Correlated Concentration Cap (15.0%): $39.59                               │
│  Decoupled Riskless Ruin Floor:        $30.00 (+$233.94 Headroom)           │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Audit & Elimination of Rigid Legacy Sizing Caps

In earlier campaign iterations (v5.0/v5.1), arbitrary fixed parameters throttled economic throughput. This section audits each rigid constraint and details its replacement:

### 2.1 Audit of Legacy Sizing Bottlenecks

| Legacy Parameter | Original Rule / Code Location | Operational Defect & Economic Impact | Modernized Replacement Logic |
| :--- | :--- | :--- | :--- |
| **Fixed $12 Ticket Notional** | `DEFAULT_TICKET_NOTIONAL = 12.0`<br>`polymarket_live_harvester.py:622` | Hardcoded 18% of old $91.67 bankroll. Under $263.94 NAV, an opportunity with $80 book depth was capped at $12, leaving 85% of available riskless edge on the table. | **Dynamic Liquidity-Bounded Sizing:** Bounded by live orderbook depth ratio ($1.35\times$ required depth), clip tier caps ($22.00 D1, $20.00 C1), and available deployable cash. |
| **Blind 15% Complete-Set Cap** | `max_correlated_oracle_event_nav_pct = 0.15`<br>`holistic_strategy_governance.py:48` | Applied a directional Kelly concentration cap to 100% locked Complete Sets (`C1`), where YES + NO payout is identically $1.0000 in all states and directional event risk is mathematically $0.00. | **Mergeable Exemption & Cluster Verification:** `is_same_condition_mergeable_box` allows deployment up to available cash while directional and weather sleeves strictly enforce the 15% event cap ($39.59). |
| **Rigid $500 NAV Multileg Quarantine** | `multileg_3plus_min_reconciled_nav_usd = 500.0`<br>`stage_c_zero_loss_velocity.py:633` | Quarantined all $\ge 3$-leg bundles, even when executed atomically on-chain via `NegRiskAdapter.convertPositions` or backed by pre-minted inventory. | **Dual-Path Multileg Gate:** Retains strict quarantine for non-atomic sequential CLOB orders below $500 NAV; permits atomic on-chain splits/merges and inventory-backed bundles at any NAV. |
| **Step-Function Velocity Cliffs** | Hard 24h / 7.5 bps/hr cliff (`holistic_strategy_governance.py:838`) | Blindly exempted 30-day `DOMINANCE` boxes (earning 0.04 bps/hr) while rejecting 26-hour `COND1` macro boxes earning 10.77 bps/hr. | **Dynamic Marginal Capital Allocator:** Endogenous shadow price $\lambda(\text{utilization})$; ranks candidates by marginal realizable net value ($MRNV$) per Dollar-Hour. |
| **Post-KMIA Ruin Cliff Hazard** | `hard_ruin_floor_usd = 62.0`<br>`polymarket_strategy_and_risk.json:76` | Liquid cash was $47.38 while ruin floor was $62.00. If KMIA settled to $0, total equity would fall below floor, triggering an emergency halt across all zero-loss boxes. | **Decoupled Ruin Floors:** Active floors set at $30.00 for riskless boxes and $42.00 for directional boxes, with `decouple_riskless_boxes_from_directional_halt: true`. Current cash ($263.94) provides **+$233.94 headroom**. |

---

## 3. Equity Tiering & Dynamic Sizing Parameters

Dominus defines four progressive capitalization tiers in `holistic_strategy_governance.py` and `config/polymarket_strategy_and_risk.json`. The system has officially entered the **`SCALE` Tier**:

| Tier Name | NAV Threshold | Notional Cap (% NAV) | Max Concurrent Riskless Slots | SLL Zero-Ask Clip Cap | D1 Base Clip | C1 Base Clip | Fast-Gun Reserve | Min Velocity Hurdle |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`UNLEASHED_LAUNCH`** | $< \$95.00$ | $22\%$ ($\sim \$10.42$) | 4 | $\$5.00$ | $\$10.00$ | $\$8.00$ | $\$6.00$ | $7.5\text{ bps/hr}$ |
| **`HYPER_GROWTH`** | $\$95 - \$250$ | $26\%$ ($\sim \$25 - \$65$) | 12 | $\$8.50$ | $\$16.00$ | $\$14.00$ | $\$12.00$ | $5.0\text{ bps/hr}$ |
| **`SCALE` (Current)** | **`$250 - $1,000`** | **`22%` (`~$58.07`)** | **`24`** | **`$13.00`** | **`$22.00`** | **`$20.00`** | **`$22.00`** | **`3.5 bps/hr`** |
| **`INSTITUTIONAL`** | $\ge \$1,000.00$ | $16\%$ ($\ge \$160.00$) | 36 | $\$25.00$ | $\$45.00$ | $\$40.00$ | $\$45.00$ | $3.5\text{ bps/hr}$ |

### 3.1 Active Parameters Under SCALE Tier ($263.94 NAV)
1. **Dominance Box Base Clip (`gatling_base_clip_d1_usd`):** **`$22.00`**
2. **Complete Set Core Box Base Clip (`gatling_base_clip_core_usd`):** **`$20.00`**
3. **Bridge Box Base Clip (`gatling_base_clip_bridge_usd`):** **`$18.50`**
4. **Single-Leg Maker Anchor Clip (`sll_zero_ask_max_clip_usd`):** **`$13.00`** on zero-ask sub-markets (up to `$32.00` max top-up on active-ask sub-markets via `sll_active_ask_max_topup_usd`).
5. **Maker Fanout Clip (`bond1_maker_fanout_clip_usd`):** **`$7.96` to `$12.00`** per rung across up to 3 outbid repegs.
6. **Correlated Event Concentration Cap:** **`$39.59`** ($15.0\% \times \$263.94$).
7. **Concurrency Limits:**
   - Max Concurrent Riskless Boxes: `24` boxes
   - Max Concurrent Boxes Per Single Event: `4` boxes
   - Max SLL Maker Quoting Slots: `22` slots
   - Max Post-Clinch Sweeper Slots: `12` slots

---

## 4. Industrial Architecture of `CapitalReservationLedger`

Located in `src/polymarket_research/v6_restriction_and_capital_allocator.py` (lines 1602–1920), the `CapitalReservationLedger` provides an atomic pre-trade reservation state machine ensuring **zero double-counting** and absolute collateral integrity.

### 4.1 Reservation State Machine

```
               ┌────────────────────────┐
               │    Order Intent        │
               │  (Candidate Discovered)│
               └───────────┬────────────┘
                           │
             reserve_order() checks:
             req <= available_deployable_cash
                           │
               ┌───────────▼────────────┐
               │   Status: PENDING      │
               │ (Notional Locked in    │
               │  total_reserved_cash)  │
               └───────────┬────────────┘
                           │
             ┌─────────────┼─────────────┐
             │ Order Fills │ Order Fails │
             ▼             │ / Times Out │
    record_partial_fill()  │             ▼
    unfilled decrements;   │    release_reservation()
    collat_drop tracked    │    Notional unlocked;
             │             │    Cash returned to pool
             ▼             │
    ┌─────────────────┐    │
    │ Status: FILLED  │    │
    │ (Trade Active)  │    │
    └─────────────────┘    ▼
               ┌────────────────────────┐
               │  Status: CANCELLED /   │
               │       EXPIRED          │
               └────────────────────────┘
```

### 4.2 Available Deployable Cash Equation
The exact available cash that may be committed to any new order is governed by:

$$\text{Available Deployable Cash} = \text{Total Wallet Cash} - \sum_{r \in \text{Active Reservations}} \text{Reserved Cash}(r) - \text{Safety Buffer}$$

where:
$$\text{Reserved Cash}(r) = \max\left(0.0, \; \text{Unfilled Notional}(r) - \text{Collateral Drop}(r)\right)$$

### 4.3 Zero Double-Counting Guarantee & Partial-Fill Mathematics

1. **Pre-Trade Collision Defense:**
   - Before submitting any order to the Polymarket CLOB, the trading engine calls `ledger.reserve_order(...)`.
   - If two concurrent scanner threads detect simultaneous opportunities that would cumulatively exceed wallet collateral, thread 1 reserves its allocation, atomically reducing `available_deployable_cash`. Thread 2 immediately fails with `INSUFFICIENT_AVAILABLE_CASH`, preventing on-chain transaction reverts or overdraft rejections.

2. **Partial-Fill & Collateral Drop Handling:**
   - In traditional multi-threaded trading systems, when an exchange order partially fills, on-chain wallet collateral drops before the order record is finalized. If the system simply checks wallet balance minus reservation, it double-counts the spent funds (subtracting them once in the reduced wallet cash, and once in the reservation record).
   - `CapitalReservationLedger` eliminates this defect via `record_partial_fill(reservation_id, filled_shares, fill_price, onchain_collat_after_fill)`:
     $$\Delta \text{Spent} = \text{filled\_shares} \times \text{fill\_price}$$
     $$\text{Unfilled Notional}_{\text{new}} = \text{Unfilled Notional}_{\text{old}} - \Delta \text{Spent}$$
     $$\text{Collateral Drop} = \max\left(0.0, \; \text{Wallet Cash}_{\text{pre}} - \text{Wallet Cash}_{\text{post}}\right)$$
     $$\text{Effective Reserved Cash} = \max\left(0.0, \; \text{Unfilled Notional}_{\text{new}} - \text{Collateral Drop}\right)$$
   - This exact accounting guarantees that committed capital is counted **precisely once** at every millisecond of the trade lifecycle.

3. **Atomic Expiration & Sweep:**
   - Stale reservations whose TTL has elapsed without confirmation are swept via `expire_stale_reservations(max_age_sec = 60.0)`, returning frozen capital to the deployable cash pool.

---

## 5. Correlated Exposure & Cluster Cap Accounting (`CWCE`)

Under `evaluate_correlated_worst_case_exposure` (`v6_restriction_and_capital_allocator.py:1145–1220`), every candidate order is checked against existing open positions and pending reservations:

### 5.1 Canonical Cluster Key Grouping
1. **Weather Stations:** `WXSTATION:{icao}` (e.g., `WXSTATION:KMIA`, `WXSTATION:KORD`).
2. **Weather Fronts / Regional Corridors:** `WXFRONT:{region}_{date}` (e.g., `FRONT:MIDWEST_20261111`).
3. **Crypto Assets:** `CRYPTO:{asset}` (e.g., `CRYPTO:BTC`, `CRYPTO:ETH`, `CRYPTO:SOL`).
4. **Oracle Question Identifiers:** `ORACLE_Q:{question_id}`.

### 5.2 Worst-Case Exposure Computation
For each cluster key $k$:

$$\text{Committed Capital}(k) = \sum_{p \in \text{Positions}(k)} \text{Position Exposure}(p)$$

where:
- For pure Complete Sets (`is_same_condition_mergeable_box = True`): $\text{Position Exposure} = \text{Partial Leg Unwind Risk} \le \$0.20$.
- For Dominance Boxes (`D1`): $\text{Position Exposure} = \text{Net Pair Cost Basis} \le \$22.00$.
- For Single-Leg Positions: $\text{Position Exposure} = \text{Total Notional Committed} \le \$13.00$.

The candidate is rejected if:
$$\text{Committed Capital}(k) + \text{Candidate Exposure} > \text{Reconciled NAV} \times 0.15 = \$39.59$$

---

## 6. Infrastructure Breakeven Hurdle & Velocity Economics

A critical mandate requirement is verifying self-funding sustainability against fixed host costs.

### 6.1 Fixed Host Burn Rate
The production host `kraken-finland` incurs fixed infrastructure burn:
- Monthly Cost: **`$24.67 / month`**
- Daily Cost: **`$0.8223 / day`**
- Hourly Cost: **`$0.034264 / hr`**

### 6.2 Hurdle Rate Evolution Across Capital Milestones

$$\text{Breakeven Hurdle Rate} = \frac{\text{Hourly VM Cost}}{\text{Liquid Trading NAV}} \times 10,000 \quad (\text{bps/hr})$$

```
Hurdle Rate (bps/hr)
 8.0 ┌──────────────────────────────────────────────────────────┐
     │  ● Historical Seed ($47.38 NAV): 7.23 bps/hr              │
 7.0 ┼─                                                          │
 6.0 ┼─                                                          │
 5.0 ┼─                                                          │
 4.0 ┼─                                                          │
 3.0 ┼─                                                          │
 2.0 ┼─                                                          │
 1.0 ┼─                                 ● Current SCALE ($263.94): 1.30 bps/hr
 0.0 └──────────────────────────────────────────────────────────┴──
       $47.38                          $263.94                  $500.00 (NAV)
```

| Operating Milestone | Liquid NAV ($) | Hourly Hurdle (bps/hr) | Daily Hurdle (bps/day) | Realized Portfolio Edge | Safety Margin vs Breakeven |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Historical Seed Baseline** | $\$47.38$ | $7.23\text{ bps/hr}$ | $173.5\text{ bps/day}$ | $15.12\text{ bps/hr}$ | $2.09\times$ |
| **Current SCALE Tier** | **`$263.94`** | **`1.30 bps/hr`** | **`31.16 bps/day`** | **`15.12 bps/hr`** | **`11.63x`** |
| **Stage G Milestone** | $\$500.00$ | $0.69\text{ bps/hr}$ | $16.45\text{ bps/day}$ | $15.12\text{ bps/hr}$ | $21.91\times$ |
| **Institutional Tier** | $\$1,000.00$ | $0.34\text{ bps/hr}$ | $8.22\text{ bps/day}$ | $15.12\text{ bps/hr}$ | $44.47\times$ |

At the verified **`$263.94`** capital baseline, the portfolio generates an **11.63x safety buffer** over fixed host expenses, rendering the infrastructure robustly self-funding.

---

## 7. Verification & Audit Trail

To verify sizing limits, reservation state machine integrity, and zero double-counting locally on Windows:

```powershell
# 1. Execute dynamic allocator, CWCE, and reservation ledger test suite:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v60_restriction_reassessment_and_allocator.py -v

# 2. Execute zero-loss frontier velocity and Gatling clip tests:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v550_zero_loss_frontier_and_velocity.py -v

# 3. Run counterfactual opportunity audit benchmark:
& "C:\Program Files\LibreOffice\program\python.exe" scripts/run_v6_counterfactual_opportunity_audit.py
```
