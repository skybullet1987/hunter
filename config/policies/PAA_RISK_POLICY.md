# DOMINUS v11.0 PERMANENT OPERATING MEMORY — RISK & FINANCIAL POLICY (`PAA_RISK_POLICY.md`)
**Authority Level**: Immutable Tier-A Policy (Protected by `PermissionGate` — AI Workers Cannot Modify Unattended)

0. **Legacy Directional Lock & Dual-Bucket Isolation (`riskless_only_mode = true`, `PCL-153`)**:
   - AI workers MUST NEVER disable `directional.riskless_only_mode` or remove sleeves from `riskless_boxes.paused_riskless_sleeves` (`SOC2`, `SOC1`, `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE`, `MKR_REWARD_LOCKED_CARRY`, `S2_EXACT_TWAP_LOCK`, `S2_RTDS_EXACT_TWAP_INTEGRATOR`, `B2_BARRIER_NO_LOCK`, `LP_2A_COVER_FLOOR_COMPLETE_SET`; pre-game `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` is permitted R0 with in-play blocked).
   - Negative-CLV quarantined Barbell tracks (`T4B`, `T8D`, `T2E`, `T9J`, `T4G`, `T5B`, `T5H`, `T2B`), paused `LP_2A` (`Fam L`) / `S2` / `B2`, and retired Domain B (`18_B1`, `19_B2`, `24_B3`) remain hard-blocked from live capital.
1. **Authoritative Financial Truth**:
   - Strictly separate:
     1. `REALIZED_ONCHAIN_WALLET_CASH` (`pUSD` + `USDC.e` + redeemed settlements net of fees),
     2. `UNREALIZED_LIVE` (open live CTF positions marked to bid and resting maker ask),
     3. `NON_CASH_LEDGER_ARTIFACT` (unfilled maker orders cancelled at market close),
     4. `SIMULATED_NON_CASH_BENCHMARK` (`alpha124_shadow_state.json`, `barbell_shadow_state.json`, and `paper_trading_validation_ledger.jsonl` — **NOT REAL MONEY**).
   - Model-generated claims of profitability NEVER authorize financial risk or capital sizing.
2. **Immutable Risk Floors (Cannot Be Weakened Unattended)**:
   - `hard_ruin_floor_usd >= $42.00` (and `riskless_hard_ruin_floor_usd >= $30.00`)
   - `max_daily_directional_loss_usd <= $16.57`
   - `notional_cap_seed <= 0.22`, `max_stop_equity_risk_seed <= 0.135`, `portfolio_exposure_pct_seed <= 0.96`
   - `max_taker_price_1h <= $0.81`, `max_taker_price_15m <= $0.81`, `max_maker_price_15m <= $0.78`, `max_d1_box_cost_net <= $0.985`
3. **Explicit Operator Authorization Required (`EXPLICIT_AUTHORIZATION_REQUIRED`)**:
   - Activating new live trading sleeves or expanding geographic/operator eligibility (Ontario restricted jurisdiction respected).
   - Increasing capital exposure caps, wallet transfers/withdrawals, or accessing private signing keys (`.env`).
4. **Accounting Discrepancy Safeguard**:
   - Any cash or ERC-1155 share discrepancy exceeding threshold (`$1.50` / `0.75` shares) immediately activates `ACCOUNTING_SAFEGUARD_ACTIVE.json`, freezes promotions, preserves open CLOB exit supervision, and queues a `P0` reconciliation task.
5. **Mandatory 4-Part Positive-CLV Bucket-2 Gate (`POL-27` / `D-018`)**:
   - No non-R0 probabilistic track may receive live capital unless: (a) `avg_clv_bps >= +100.0 bps` (`barbell_min_clv_bps_for_graduation >= 100.0`), (b) strict `0%`-fee `POST_ONLY_MAKER` execution (`barbell_enforce_maker_only_bucket2 = true`), (c) shadow-vs-live exit parity (`POL-28`), and (d) `1.5x` `PF >= 1.35`, `CI95_lo > 0`, `LBO > 0`, `BSS >= 0.03`.
6. **Short-TTE (`<= 48h`) Binary Exit Parity & 2-Leg Atomicity (`POL-28`, `POL-29`)**:
   - On `<= 48h` positive-CLV binaries (`barbell_disable_mtm_stop_loss_short_tte_hours = 48.0`), fixed-`%` MTM `HARD_STOP_LOSS` bid-dip stops are replaced by `0.50x` Fractional Kelly sizing + sharp-oracle `NEG_EV_SALVAGE` + higher-ROI `EARLY_TP` (`min_roi >= 0.35`).
   - Non-atomic 2-leg maker-anchor / sequential cross-market boxes are classified `R1_EXECUTION_RISK` (NOT zero-loss `R0`); maker-anchor and split-sell flags stay `false`, and `D1` probation stays bounded (`<= 1` loss / `$2.00/day`).
7. **Dynamic `-5%` NAV Bucket-2 Breaker & `10%/20%` HWM Drawdown Governor (`POL-30` / `D-020`)**:
   - Bucket-2 daily realized loss breaker scales dynamically at `5.0%` reconciled NAV net (`graduated_tournament_daily_net_loss_nav_pct <= 0.05`) / `8.0%` NAV gross (`graduated_tournament_daily_gross_loss_nav_pct <= 0.08`), halting ONLY Bucket 2 until `00:00 UTC` while Bucket 1 (`R0`) continues uninterrupted.
   - Rolling post-v11.0 HWM drawdown `>= 10%` halves Bucket-2 Kelly (`barbell_hwm_throttle_dd_pct = 0.10`); drawdown `>= 20%` pauses new Bucket-2 entries (`barbell_hwm_pause_dd_pct = 0.20`).
