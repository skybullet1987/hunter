# DOMINUS v11.0 — Authoritative Live Trading Mandate & Operational Boundary Specification

**Document Version:** `v11.0.0-PROD`  
**Effective Date:** `2026-12-13` (`PCL-153` Owner-Authorized Dual-Bucket Positive-CLV Hybrid Overhaul)  
**Governance Hierarchy Rank:** **Tier 0 — Supreme Commercial & Operational Charter**  
**Author & Principal:** `Anton` (Owner & Principal)  
**Authorized Execution Agent:** Dominus Multi-Agent Swarm / PAA OS (`kraken-finland`)  
**Operating Regime:** `RISKLESS_PAA / DUAL_BUCKET_POSITIVE_CLV_HYBRID` (`directional.riskless_only_mode = true` locks legacy directional sleeves; `single_leg_post_clinch_only_mode = false`; `standing_r0_live_promotion_authorized = true`; Equity Tier = `HYPER_GROWTH` dynamic `%`-of-NAV)  
**Repository Working Directory:** `C:\Users\Anton\source\repos\Dominus`  
**Production Runtime Host:** `ssh kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, 2 vCPU / 3,907 MiB RAM, `MemorySwapMax=0B`)

---

## 1. Executive Charter & Geometric Compounding Objective

This document establishes the canonical commercial, financial, and operational charter governing all automated and semi-automated trading activities executed by the Dominus quantitative trading engine.

### 1.1 Core Financial Objective (Honest Mathematical Standard)
- **Primary Objective:** Maximize long-run **Geometric Compounding Rate (`E[log(1 + r)]`)** strictly net of exchange fees, slippage, and AI research spend (`$0.00` VM cost excluded per Requirement `R3` / `D-017`), under strict `1.0x` spot collateralization and drawdown-controlled survival.
- **Velocity Stretch Benchmark:** `5%–10%/day` serves as an **aspirational north-star stretch velocity benchmark** on active high-dispersion slates — **NEVER** a mandatory daily quota that forces deploying capital into negative-CLV, ungraduated, or legging-prone tracks.
- **Formal Dual-Bucket Capital Architecture (`PCL-153` / `D-018`..`D-020`):**
  1. **Bucket 1 — Deterministic `R0` Base (`<= 88%` dedicated NAV pool, always-on, never halted by Bucket 2):** Single-leg post-clinch & UMA-proposed locks (`BOND1`/`BOND2`/`MKR_LOCK1`/`SP2`/`SP4`) plus strictly atomic `<5s` on-chain `C1` merges & `NR2` conversions and inventory-backed completions.
  2. **Bucket 2 — Positive-CLV Geometric Growth Engine (`<= 45%` isolated NAV pool, `0.50x` Fractional Kelly):** Strictly `0%`-fee `POST_ONLY_MAKER` relative-value tracks passing the 4-part **Positive-CLV Policy Gate (`POL-27` / `D-018`)**, protected by dynamic `-5%` NAV/day UTC circuit breakers and `10% / 20%` rolling High-Water-Mark (HWM) drawdown throttling (`POL-30` / `D-020`).

### 1.2 Supreme Hierarchy Position
This Mandate sits at **Tier 0** of the Dominus governance hierarchy:
1. **Tier 0 — Supreme Charter:** `LIVE_TRADING_MANDATE.md` (Overrides all subordinate heuristics, unverified AI assumptions, and legacy rules; subordinate only to binding law, exchange terms of service, and non-overridable zero-trust security boundaries `POL-01`..`POL-04`).
2. **Tier 1 — Operational Continuity Standard:** `AGENTS.md` (v11.0 Multi-Agent Continuity Manual) and `PROJECT_STATE.md` (reconciled ground truth financial ledger).
3. **Tier 2 — Active System & Risk Configuration:** `config/polymarket_strategy_and_risk.json` and `config/paa_autonomy_config.json`.
4. **Tier 3 — Architectural & Forensic Decisions:** `DECISIONS.md`, `POLICY_CHANGE_LEDGER.md`, `POLICY_AND_PERFORMANCE_AUDIT.md`.
5. **Tier 4 — Subsystem Specifications & Staged Proposals:** `paa_staging/proposals/*` and `config/policies/*.md`.

Per Decision `D-011` (Owner Sovereignty & Advisory Clarity), autonomous AI risk preferences represent unattended defaults that never bind the Owner.

---

## 2. Approved Accounts, Venues & Execution Architecture

### 2.1 Primary Live Trading Venue (100% Polymarket Focus)
- **Exchange:** Polymarket (Decentralized Prediction Market, Polygon PoS `chain_id = 137`).
- **CLOB Matching Engine:** `clob.polymarket.com` (London matching engine, Cloudflare edge, EIP-712 order signing).
- **Relayer Architecture:** Polymarket Relayer V2 (gasless meta-transactions for `splitPosition`, `mergePositions`, `redeemPositions`, `convertPositions` via Polygon Relayer endpoint, persistent `relayer_v2_quota_state.json`).
- **Permanent Geography (`D-013`):** Fixed on `kraken-finland` (`europe-north1-b`); optimize specifically for `~30ms`-tolerant Polymarket edges (`0%`-fee `POST_ONLY_MAKER` queues, positive-CLV sharp-oracle relative value, post-clinch locks, and atomic CTF/NegRisk settlements).

### 2.2 Approved Account Identifiers
1. **Funder Beacon Proxy Vault (Contract Account):**
   - **Address:** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`
   - **Account Type:** Gnosis Safe Beacon Proxy (`sig_type = 3`, `POLY_1271`)
   - **Function:** Primary capital custody vault holding liquid collateral (wrapped `pUSD`) and conditional outcome tokens (ERC-1155).
2. **Signer EOA (Externally Owned Account):**
   - **Address:** `0x9703b71686219d34869e8fb89a93263f9e0d50a5`
   - **Account Type:** EOA (`sig_type = 0` / signer key)
   - **Key Custody:** Stripped from worker environments; isolated on `kraken-finland` (`/home/skybullet1987/quant_pipeline/.env`).

### 2.3 Secondary Venues (`PCL-030` / `PCL-145` Permanently Retired)
- **Authorization Status:** **RETIRED / DISABLED PER OWNER DIRECTIVE (`PCL-030` / `PCL-145`)** (`CROSS_VENUE_LIVE_EXECUTION_ENABLED = false`; `polymarket-cross-venue-shadow.service` & watchdog stopped & disabled). Zero live orders or compute routed to secondary venues; `100%` host resources dedicated to Polymarket on Polygon PoS.

---

## 3. Verified Capital Baseline & Dynamic `%`-of-NAV Scaling

### 3.1 Reconciled On-Chain Baseline (`2026-12-13 00:00:18 UTC`)
- **Liquid Wallet Collateral (`live_bankroll` / `pUSD`):** **`$114.84`** (`$114.835244` in Funder Proxy `0x013A...F4e9`).
- **Open Inventory (`2` paired `R0_40` legs):** `$4.93` cost basis / **`$6.01` Mark-to-Bid** (`+$1.08` unrealized).
- **Reconciled Book Equity:** **`$119.76`** (`$119.760244`) | **Mark-to-Bid NAV:** **`$120.85`**.
- **Active Equity Tier:** **`HYPER_GROWTH`** (`$100 <= NAV < $250`; `SCALE` resumes automatically at `$250`; `MULTILEG_ATOMIC` unlocks at `$500`).
- **Cost Accounting Standard (`R3` / `D-017`):** Hosting/VM expenses are excluded permanently (`$0.00`) from trading profitability and opportunity hurdles; only exchange fees, slippage, and research AI spend apply.

### 3.2 Dynamic `%`-of-NAV Capital Allocation & Custody Boundary
- **Approved Capital Ceiling:** `100%` of verified on-chain liquid collateral (`$119.76` reconciled book equity + organic compounding or Owner-initiated deposits).
- **Capital Flow Invariant (Absolute Non-Authorization):** Autonomous agents and daemons have **ZERO authorization** to initiate external deposits, withdrawals, or token transfers.
- **Dynamic `%`-of-NAV Scaling (`PCL-036` / `PCL-153`):** All per-trade clips, correlated-event caps, Bucket-2 daily loss circuit breakers (`5.0%` NAV net / `8.0%` NAV gross), and HWM drawdown throttles scale automatically with live reconciled NAV (`compute_nav_proportional_scaling_envelope(...)` & `stage_c_zero_loss_velocity.py`) strictly within `1.0x` spot leverage.

---

## 4. Exposure Limits, Leverage, Concentration & Dynamic Drawdown Governor

### 4.1 Strict Leverage Invariant
- **Maximum Permitted Leverage:** **`1.0x` (Strictly Spot Collateralized).** Zero borrowing, zero margin, zero synthetic short debt, zero negative cash balances.

### 4.2 Aggregate Exposure & Reserves
- **Maximum Portfolio Capital Utilization:** **`96.0%` of reconciled NAV** (`>= 4.0%` unencumbered cash reserve floor, minimum `$3.50` R0 cash floor).
- **Bucket 1 Dedicated Pure-R0 Pool (`PCL-139`):** Up to **`88.0%` of reconciled NAV** (`r0_graduated_max_open_nav_pct = 0.88`, preempts non-R0 resting maker quotes whenever Bucket 1 collateral is needed; zero reverse preemption).
- **Bucket 2 Isolated Positive-CLV Pool (`PCL-153`):** Strictly capped at **`<= 45.0%` of reconciled NAV** (`barbell_max_open_nav_pct = 0.45`, `non_r0_max_total_open_exposure_nav_pct = 0.45`, `barbell_max_open_slots = 12`, `barbell_max_resting_quotes = 10`).

### 4.3 Correlated-Event Concentration Ladder (`D-007` / `PCL-139`)
- **Tier 1 — Correlated Carry, Multi-Day & Weather Held-to-Resolution (`<= 15.0%` NAV):** `BOND1`, `BOND2`, `MKR_LOCK1`, `WXSTATION:{icao}`, and `>12h` held-to-resolution locks (`max_correlated_oracle_event_nav_pct = 0.15`).
- **Tier 2 — Short-Horizon (`<= 12h`, Non-Weather) Verified 2-Leg Dominance (`<= 25.0%` NAV):** `short_horizon_r0_max_nav_pct = 0.25` (subject to `POL-29` atomicity & probation guard).
- **Tier 3 — Zero-Oracle-Wait `<5s` Instant-Merge & Atomic-Convert `R0` (`<= 35.0%` NAV):** `C1_BINARY_COMPLETE_SET`, `NR2_PURE_CASH_CONVERT` (`instant_merge_r0_max_nav_pct = 0.35`, `>= 1.50x` zero-fee / `2.25x` fee-bearing L2 depth).
- **Non-R0 Factor Concentration (`Bucket 2`):** `<= 16.0%` NAV per factor-direction (`non_r0_max_per_factor_direction_nav_pct = 0.16`, `$16.00` base cap; `barbell_net_delta_crypto_cap_usd = $16.00`; `non_r0_max_per_macro_factor_usd = $48.00`).

### 4.4 Dynamic Bucket-2 Daily Loss Breaker & HWM Drawdown Governor (`POL-30` / `D-020`)
- **Dynamic `-5%` NAV Daily Loss Breaker:** Bucket 2 halts for the remainder of the UTC day if realized Bucket-2 net drawdown reaches **`5.0%` of reconciled NAV** (`graduated_tournament_daily_net_loss_nav_pct = 0.05`, floored at `$3.00`, i.e., **`$6.00` at `$120` NAV**, `$12.50` at `$250` NAV, `$25.00` at `$500` NAV) OR gross losses reach **`8.0%` of reconciled NAV** (`graduated_tournament_daily_gross_loss_nav_pct = 0.08`, `$9.60` at `$120` NAV) OR **`3` losses per sleeve/day**. Breaching halts **ONLY Bucket 2** until `00:00 UTC`; **Bucket 1 (`R0`) never stops**.
- **Rolling HWM Drawdown Throttle (`barbell_hwm_reset_ts = 1797120000.0` / `2026-12-13 00:00 UTC`):**
  - **Drawdown `>= 10.0%` from post-v11.0 HWM (`barbell_hwm_throttle_dd_pct = 0.10`):** Automatically halves Bucket-2 Fractional Kelly multiplier (`0.50x -> 0.25x`).
  - **Drawdown `>= 20.0%` from post-v11.0 HWM (`barbell_hwm_pause_dd_pct = 0.20`):** Automatically pauses new Bucket-2 entries while preserving Phase 1 exit/redemption management and Bucket 1 (`R0`) execution until forensic/WFO review.
- **Hard Ruin Floors (Unconditional):** Riskless (`Bucket 1`) ruin floor = **`$30.00`** (`riskless_hard_ruin_floor_usd = 30.0`); Directional/Probabilistic ruin floor = **`$42.00`** (`hard_ruin_floor_usd = 42.0`).

---

## 5. Strategy Eligibility, Positive-CLV Policy Gate & Exit Parity (`POL-27`..`POL-29`)

### 5.1 Bucket 1 — Deterministic `R0` Base & Atomicity Boundary (`POL-29`)
- **Standing Live Authorization:** Full standing authorization for verified deterministic zero-legging `R0` sleeves:
  1. Single-leg post-clinch & UMA-proposed settlement locks: `BOND1_UMA_RESOLUTION_CARRY`, `BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY`, `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER`, `V8_LP_2B_POST_CLINCH_TAIL_LOCK`, `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION`, and guarded `SP2_NBA_ENDGAME_LOCK` (`<= $12.00` clip, isolated `R1` breaker).
  2. Strictly atomic `<5s` cash-settling complete-set merges & conversions: `C1_BINARY_COMPLETE_SET` (`c1_parallel_fok_max_box_cost_net = 0.9935`), `NR2_PURE_CASH_CONVERT`, `MKR_REWARD_COMPLETE_SET_SHIELD` (inventory-backed / post-proposal only), and `enable_inventory_backed_maker_completion = true`.
  3. **Pair-Cost & Legging Safeguards (`POL-29`):** `D1` box pairs must satisfy `cost <= $0.985` (`max_d1_box_cost_net = 0.985`, `d1_max_box_cost_net = 0.985`; `$0.9925` for `0%`-fee short-TTE `<= 180s`), `d1_reject_sequential_fok_live = true`, `d1_min_depth_mult_gate = 2.25`, and tight **`R1_EXECUTION_RISK` probation (`d1_probation_max_post_reset_losses = 1`, `d1_probation_max_daily_net_loss_usd = $2.00`)**. All non-atomic 2-leg maker-anchor & split-sell bleed paths (`enable_c1_passive_maker_first = false`, `enable_xm_passive_maker_canary = false`, `enable_two_leg_maker_anchor_boxes = false`, `enable_live_synth_split_router = false`, `enable_zerofee1_mergeable_sweeper = false`, `enable_nr_m1_dead_seed_fanout = false`, `enable_clinched_dead_leg_split_sell = false`, `enable_v8_ws_flash_split_overround = false`, `enable_mode_4b_maker_fok_canary = false`) remain **DISABLED**. `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` is permitted R0 pre-game only while `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE` remains strictly **PAUSED**. Sequential `>= 3`-leg CLOB bundles remain quarantined below `$500` NAV unless atomic on-chain.

### 5.2 Bucket 2 — Positive-CLV Geometric Growth Engine (`POL-27`, `POL-28`, `D-018`, `D-019`)
- **Mandatory 4-Part Positive-CLV Graduation Gate (`POL-27` / `D-018`):** No non-R0 probabilistic track may hold live capital unless ALL four criteria hold:
  1. **Positive Closing Line Value:** `avg_clv_bps >= +100.0 bps` (`barbell_min_clv_bps_for_graduation = 100.0`), permanently disqualifying negative-CLV tracks (`T4B` `-2,292 bps`, `T9J` `-1,670 bps`, `T4G` `-1,551 bps`, `T2E` `-833 bps`, `T8D` `-632 bps`).
  2. **Zero-Fee Passive Execution:** Strict `0%`-fee `POST_ONLY_MAKER` live entry (`barbell_enforce_maker_only_bucket2 = true`); taker fee-bearing entries are forbidden on Bucket 2.
  3. **Shadow-vs-Live Exit Parity (`POL-28` / `D-019`):** On `<= 48h` short-TTE positive-CLV binary options (`barbell_disable_mtm_stop_loss_short_tte_hours = 48.0`), destructive fixed-`%` `-25%` MTM `HARD_STOP_LOSS` bid-dip stops are **disabled**; risk is bounded ex-ante by **`0.50x` Fractional Kelly** sizing (`graduated_kelly_mult = 0.50`, full-loss-at-expiry survivable) combined with **Fair-Value Sharp-Oracle `NEG_EV_SALVAGE`** (exiting only when external Deribit/Kalshi/Pinnacle fair value reverses below live bid) and **higher-ROI `EARLY_TP`** (`graduated_early_tp_min_roi = 0.35`, `graduated_early_tp_min_gain_px = 0.06`, `graduated_early_tp_fair_edge_margin = 0.02`).
  4. **Statistical Robustness:** `1.5x`-stressed `PF >= 1.35` (`>= 1.40` target), `CI95_lo > $0.00`, `LBO > $0.00`, `BSS >= 0.03` (`>= 20` independent clusters for unattended auto-canary).
- **Owner-Authorized Live Bucket-2 Roster (`PCL-153`, 4 Verified Positive-CLV Tracks ONLY):**
  1. **`T4C_MIDRANGE_DERIBIT_IV_SKEW`:** `+788 bps` CLV (`+3.50%/d` shadow `1.5x`, `CPCV(6,2)` live `PF = 1.51` at `TTE <= 1.5d`, damped BL skew `0.5 / 0.025`); clip **`3.5%–9.0%` NAV**.
  2. **`T2C_DERIBIT_IV_AND_MACRO_LADDERS`:** `+1,284 bps` CLV (`16W/0L` shadow, `3W/1L` live, `TTE <= 2.0d`); clip **`3.0%–7.5%` NAV**.
  3. **`T5G_BARRIER_VS_EXPIRY_REFLECTION_RV`:** `+962 bps` CLV (`3W/1L` shadow, `2W/0L` live, `TTE <= 2.0d`); clip **`2.5%–6.0%` NAV**.
  4. **`T4I_CLOSING_HOUR_DRIFT`:** `+119 bps` CLV (`7W/0L` shadow, `<= 4.0h` TTE, `0%`-fee `POST_ONLY_MAKER` only, marathon/stunt veto active); clip **`2.5%–5.0%` NAV**.

### 5.3 Hard-Blocked / Paused / Retired Sleeves (Zero Live Capital)
- **Quarantined Negative-CLV / Bleeder Barbell Tracks (`wave2_deferred_barbell_tracks`):** `T4B_STRIKE_LADDER_CONVEXITY_RV`, `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV`, `T2E_EQUITY_COMMODITY_IV_NO`, `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV`, `T4G_ESPORTS_BO3_MATH_RV`, `T5B_KALSHI_MACRO_AND_MAKER_ORACLE`, `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES`, `T2B_SPORTS_SHARP_ANCHOR`.
- **Paused Fam L / R1 Sleeves (`PCL-039` / `PermissionGate` `lock_false_k`):** `LP_2A_COVER_FLOOR_COMPLETE_SET` (**PAUSED** — `enable_v8_lp_2a_cover_floor_complete_set = false`, `v8_lp_2a_allow_managed_loss_quoter = false`, `freeze_domain_a_auto_graduation = true`; 10/10 shadow profiles remain net negative), `S2_EXACT_TWAP_LOCK` & `S2_RTDS_EXACT_TWAP_INTEGRATOR` (**PAUSED** — `enable_s2_twap_lock_live = false`), `B2_BARRIER_NO_LOCK` (**PAUSED**), `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE` (**PAUSED**).
- **Retired Domain B (`PCL-039`):** `DOMAIN_B_REBATE_MAKER` (`18_B1`, `19_B2`, `24_B3` — **RETIRED**, `enable_domain_b_rebate_maker_live = false`).
- **Legacy Unhedged Directional Sleeves (Hard-Locked OFF via `directional.riskless_only_mode = true`):** `SLEEVE_1_CORE_302`, `SLEEVE_1_SUBHOURLY_15M`, `SOC1`, `SOC2_EXACT_SCORE_2D_LATTICE`.

---

## 6. Operational Boundaries, Zero-Trust Security & Emergency-Stop Hierarchy

1. **Zero Unauthorized Asset Transfers & Key Isolation (`POL-01`..`POL-04`):** Non-overridable anti-self-approval on `data/polymarket/paa/approvals/`, subprocess key stripping, forbidden diff patterns, and 16 protected control-plane files.
2. **Swapless Host Protection (`D-010`) & No `<1 MB` Caps (`D-016`):** Never run `pytest` or heavy backtests on swapless `kraken-finland` (`3,907 MiB` RAM, `MemorySwapMax=0B`). Run all Tier-0 QA locally on Windows via `python -m unittest` and Tier-1 contract verification via `scripts/verify_prod_runtime_contracts.py`.
3. **Zero Fabricated Truth & Strict Live-vs-Shadow Segregation (`D-009`):** Real on-chain `pUSD` and ERC-1155 balances strictly govern NAV; never conflate `$1,000` virtual shadow benchmarks or forward projections with realized profit.
4. **3-Tier Emergency-Stop Hierarchy:**
   - **Level 1 (Autonomy Pause):** `python scripts/paa_cli.py emergency-stop --reason "..."` (`PAA_MASTER_STOP`; trading continues).
   - **Level 2 (Full Trading Halt + CLOB Purge):** `python scripts/paa_cli.py emergency-stop --include-trading --reason "..."` (`KILL_SWITCH` + stop units + out-of-band `cancel_all_orders()`).
   - **Level 3 (Accounting Safeguard):** Fail-closed halt if on-chain discrepancy exceeds `$1.50` cash or `0.75` ERC-1155 shares (`ACCOUNTING_SAFEGUARD_ACTIVE.json`).

---

## 7. Mandate Affirmation Summary (`v11.0.0-PROD`)

- **Standing Live Authorization:** **ACTIVE FOR BUCKET 1 (`R0` Base) + OWNER-AUTHORIZED BUCKET 2 (`T4C`, `T2C`, `T5G`, `T4I`, Positive-CLV `0%`-Fee Maker, `0.50x` Kelly).**
- **Reconciled Baseline (`2026-12-13 UTC`):** **`$119.76` Book Equity (`$114.84` Liquid `pUSD`, `$120.85` MtB NAV).**
- **Risk Envelope:** **`1.0x` spot leverage | `<= 88%` Bucket 1 `R0` | `<= 45%` Bucket 2 Positive-CLV | `-5%` NAV/day Bucket-2 breaker | `10%/20%` HWM drawdown throttle | `$30/$42` hard ruin floors.**
- **Primary Venue:** **100% Polymarket on Polygon PoS (`chain_id=137`).**

*This Mandate (`v11.0.0-PROD`) is active and binding upon all Dominus processes, multi-agent swarms, and scheduled autonomous daemons.*
