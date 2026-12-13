# Dominus Local Purged Walk-Forward Optimization Report — `T4C_MIDRANGE_DERIBIT_IV_SKEW` & `T4B` Maker Convexity Split (`PCL-135`)

**Date:** `2026-12-10 22:50 UTC`  
**Execution Host:** Local Windows Dev (`C:\Users\Anton\source\repos\Dominus`, `0%` CPU / `0 MiB` RAM impact on swapless `kraken-finland`)  
**Methodology:** Chronological 6-Fold Combinatorial Purged Cross-Validation (`CPCV(6, 2)`, `C(6, 2) = 15` out-of-sample 33%-test splits, `[entry_ts, exit_ts]` overlap purging + `1,800s` embargo, Probability of Backtest Overfitting `PBO`)  
**Datasets Audited (`kraken-finland` production snapshot `2026-12-10 22:42 UTC`):**
- **Real-Money Live `BARBELL_T4C_DERIBIT_SKEW`:** `63` settled trades (`49W / 14L`, `77.8%` WR)
- **Virtual Shadow `T4C_MIDRANGE_DERIBIT_IV_SKEW` (`1.5x`-stressed):** `31` settled trades (`21W / 10L`, `67.7%` WR, `+$480.53` `1.5x` PnL, `PF = 5.77`)
- **Virtual Shadow `T4B_STRIKE_LADDER_CONVEXITY_RV` (`1.5x`-stressed):** `14` settled trades (`11W / 3L`, `78.6%` WR, `+$531.72` `1.5x` PnL, `PF = 11.05`, `14/20` clusters)

---

## 1. Root-Cause Forensic Decomposition of Live `T4C` (`63` Real-Money Trades)

### 1.1 Realized PnL by Exit Mechanism
| Exit Mechanism | Count (`n`) | Wins (`W`) | Win Rate | Realized Net PnL | Total Notional |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `GRAD_TOURN:EARLY_TP_MAKER_FILLED` | `28` | `26` | `92.9%` | **`+$12.87`** | `$103.16` |
| `GRAD_TOURN:EARLY_TP_MAKER_PARTIAL` | `10` | `10` | `100.0%` | **`+$5.52`** | `$32.47` |
| `GRAD_TOURN:EARLY_TP_RUNNER_TP1_FILLED` | `12` | `12` | `100.0%` | **`+$4.69`** | `$51.07` |
| **Subtotal — Early Profit-Take Recycling** | **`50`** | **`48`** | **`96.0%`** | **`+$23.08`** | **`$186.70`** |
| `GRAD_TOURN:HARD_STOP_LOSS` *(pre-overhaul multi-day triage)* | `5` | `0` | `0.0%` | `-$15.75` | `$33.49` |
| `GRAD_TOURN:NEG_EV_SALVAGE_MAKER` | `7` | `1` | `14.3%` | `-$5.17` | `$33.31` |
| `GRAD_TOURN:SETTLED_LOSS` | `1` | `0` | `0.0%` | `-$2.54` | `$2.54` |
| **Total All-Time Live `T4C`** | **`63`** | **`49`** | **`77.8%`** | **`-$0.38`** | **`$256.04`** |

### 1.2 Structural Cause of the Shadow (`PF = 5.77`) vs Pre-Overhaul Live (`PF = 0.98`) Gap
1. **Multi-Day (`> 1.50d` TTE) Directional Crypto Beta Drift:**  
   Four single pre-`PCL-133` multi-day holds (`tte = 4.05d` `-$4.03`, `tte = 5.98d` `-$2.45`, `tte = 1.91d` `-$3.02`, `tte = 2.63d` `-$5.22`) accounted for **`-$14.72`** (`93.5%` of all `HARD_STOP_LOSS` losses).
2. **Pre-`PCL-131` Unshrunk Red-Day Put-Skew Overpay:**  
   Prior to `PCL-131` (`t4c_bl_skew_weight = 0.5`, `t4c_bl_skew_max_abs = 0.025`), raw Breeden-Litzenberger skew shifted ATM/ITM `YES` calls `+5.4c..+9.5c` above flat Deribit `N(d2)`, causing high-price maker fills (`0.82–0.86`) with asymmetric downside.

---

## 2. Purged `CPCV(6, 2)` Out-of-Sample Grid Results

### 2.1 Ex-Ante `(max_tte_days, max_entry_px)` Grid on `63` Live `T4C` Trades (`15` Purged OOS Splits, `1,800s` Embargo)

| Ex-Ante Parameter Config | Full `n` (`W/L`, `WR`) | Full Net PnL | Full `PF` | Full Sharpe | Positive OOS Splits | Mean OOS PnL | Median OOS `PF` | `CPCV` Winner Selections |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `TTE <= 7.50d, EP <= 0.86` *(Legacy Pre-Overhaul)* | `63` (`49W/14L`, `77.8%`) | `-$0.38` | `0.98` | `-0.04` | `9 / 15` | `-$0.13` | `1.62` | `7 / 15` |
| `TTE <= 2.00d, EP <= 0.86` *(`PCL-127`)* | `37` (`29W/8L`, `78.4%`) | `+$1.85` | `1.16` | `+0.30` | `9 / 15` | `+$0.62` | `1.12` | `0 / 15` |
| **`TTE <= 1.50d, EP <= 0.86` (`PCL-133` Current Live)** | **`34` (`28W/6L`, `82.4%`)** | **`+$4.39`** | **`1.51`** | **`+0.81`** | **`10 / 15`** | **`+$1.46`** | **`1.62`** | **`3 / 15`** |
| `TTE <= 1.50d, EP <= 0.80` *(Sub-cap candidate)* | `30` (`25W/5L`, `83.3%`) | `+$3.79` | `1.44` | `+0.70` | `10 / 15` | `+$1.26` | `1.55` | `5 / 15` |
| `TTE <= 1.50d, EP <= 0.78` *(Sub-cap candidate)* | `30` (`25W/5L`, `83.3%`) | `+$3.79` | `1.44` | `+0.70` | `10 / 15` | `+$1.26` | `1.55` | `0 / 15` |
| `TTE <= 1.25d, EP <= 0.78` *(Tighter TTE+EP)* | `28` (`23W/5L`, `82.1%`) | `+$2.84` | `1.33` | `+0.53` | `10 / 15` | `+$0.95` | `1.18` | `0 / 15` |

### 2.2 Shadow `T4C` (`31` Settled Trades, `1.5x`-Stressed) `CPCV(6, 2)` Verification
- **`min_edge = 320 bps, TTE <= 14.0d, EP <= 0.85`:** `31` trades (`21W/10L`), **`+$480.53` `1.5x` PnL**, **`PF = 5.77`**, `Sharpe = +4.02`, **`15 / 15` (`100%`) OOS splits positive** (`mean OOS = +$160.18`).
- **`min_edge = 320 bps, TTE <= 2.5d, EP <= 0.85`:** `12` trades (`9W/3L`), **`+$248.14` `1.5x` PnL**, **`PF = 7.14`**, **`14 / 15` OOS splits positive** (`mean OOS = +$82.71`).

---

## 3. Binding WFO Verdict (`Rule 4` Anti-Overfitting Governance)

1. **`KEEP_CURRENT_PCL133_LIVE_T4C_CONFIG` (`0` Live Config Mutation / `0` Harvester Restart):**
   - `PCL-133`'s current live configuration (`barbell_crypto_convex_max_tte_days = 1.5`, `t4c_bl_skew_weight = 0.5`, `t4c_bl_skew_max_abs = 0.025`, `graduated_partial_tp_runner_max_entry_px = 0.50`, `barbell_track_nav_pct_overrides["T4C"] = 0.12`) achieves the **highest OOS mean PnL (`+$1.46`), highest OOS median PF (`1.62`), highest full-sample Sharpe (`+0.81`), and `82.4%` win rate** across all tested configurations.
   - Further tightening `max_entry_px <= 0.78` or `max_tte <= 1.25d` exhibits `PBO = 0.533 > 0.20` (`shadow_governance.weekly_wfo_max_pbo = 0.20`) and **reduces** OOS PnL (`+$1.46 -> +$1.26 -> +$0.95`), so any further live `T4C` parameter tightening is **formally rejected**.
2. **`T4B_STRIKE_LADDER_CONVEXITY_RV` Strict `POST_ONLY_MAKER` Split (`PCL-135`):**
   - Shadow `T4B` is the `#1` PnL track in the 96-track arena (`14/20` clusters, `11W/3L`, `+$531.72` `1.5x` PnL, `PF = 11.05`, `CI95 = [+$300.57, +$767.05]`), while its prior `-$12.28` live drag stemmed exclusively from `TAKER` FOK entries paying `crypto_fees_v2` + spread.
   - Added `0%`-fee `LOG_STRIKE_PROBIT_CONVEXITY_MAKER_RV` (`POST_ONLY_MAKER`) fallback in shadow and enforced `maker_only=True` on `_eval_t4a_and_t4b_ladders` live signal emission so `T4B` accumulates its remaining 6 shadow clusters faster and can only ever emit `0%`-fee `POST_ONLY_MAKER` orders upon future graduation.
