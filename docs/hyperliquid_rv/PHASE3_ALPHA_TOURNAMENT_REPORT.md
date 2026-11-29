# Hyperliquid Relative-Value — Phase 3 Deep-History (2.3-Year) Orthogonal Alpha Report

**Report Date:** `2026-11-22T10:52:12.517436+00:00`  
**Data Store:** `C:\Users\Anton\source\repos\Dominus\data\hyperliquid_rv\phase3_deep\pit_store.sqlite` (isolated 2.3-year deep PIT store; M1-M7 & Phase 2 baselines untouched)  
**Locked Criteria Hash (`PreHoldoutCriteria`):** `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e` (identical to M2/Phase 2, ZERO relaxation)  
**Execution Models Evaluated:** (1) `100% Alo` Tier-0 (`1.5 bps`/leg, `delay_bars=1`, real hourly oracle funding), (2) `75% Alo / 25% Ioc` taker-fallback stress, (3) `75% Alo` strict post-only no-chase stress.

---

## 1. Executive Summary & Overall Verdict

- **Timeframes Evaluated (Single-Shot Sealed Holdout):** `4h, 1h`
- **Any Sleeve Cleared All Locked Pre-Holdout Gates:** `True`
- **Retained Sleeves By Timeframe:** `{"4h": [], "1h": ["p3_cascade_liquid_basket"]}`
- **Updated Viability Classification:** **`Validated for extended shadow/testnet operation`**

---

## 2.1 Timeframe `4h` Deep Tournament (31 Aligned Coins, 4301 Bars)

- **Range:** `2024-12-05 08:00 UTC` to `2026-11-22 00:00 UTC` | **Holdout Window:** `2026-07-03 16:00 UTC` to `2026-11-22 00:00 UTC` (`141.3` days)
- **Best Simple Baseline on Holdout:** `baseline_buy_hold_pair` (`$+44.65`)
- **Holdout Passed:** `False` | **Retained Sleeves:** `[]`
- **Portfolio Hansen SPA p-value:** `1.0000` | **Holdout CPCV PBO:** `0.5333`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | 75% NoChase ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p3_cascade_liquid_pair` | -288.72 | -62.44 | -191.95 | -194.72 | -231.25 | -166.30 | 15 | 33.3% | -1.90 | 0.006 | 0.9277 | 1.0000 | REJECTED (holdout_net(-191.95) <= 0.00; incremental_vs_baseline(-191.95 <= 44.65)) |
| `p3_cascade_liquid_basket` | -308.25 | -48.60 | -90.38 | -94.35 | -145.45 | -98.85 | 21 | 47.6% | -0.81 | 0.042 | 0.7456 | 1.0000 | REJECTED (holdout_net(-90.38) <= 0.00; incremental_vs_baseline(-90.38 <= 44.65)) |
| `p3_structural_coint_pairs` | -911.14 | -11.62 | -18.93 | -21.23 | -42.45 | -27.92 | 10 | 60.0% | -0.24 | 0.091 | 0.5661 | 1.0000 | REJECTED (holdout_net(-18.93) <= 0.00; incremental_vs_baseline(-18.93 <= 44.65)) |
| `p3_beta_neutral_funding_carry` | -9.03 | +215.09 | -4.61 | -7.49 | -26.29 | -15.98 | 16 | 43.8% | -0.10 | 0.105 | 0.5037 | 1.0000 | REJECTED (holdout_net(-4.61) <= 0.00; incremental_vs_baseline(-4.61 <= 44.65)) |
| `p3_orthogonal_portfolio` | -1208.89 | +141.02 | -215.49 | -223.44 | -299.98 | -210.20 | 41 | 43.9% | -1.48 | 0.017 | 0.8828 | 1.0000 | REJECTED (holdout_net(-215.49) <= 0.00; incremental_vs_baseline(-215.49 <= 44.65)) |
| `baseline_gatev_ssd` | -305.71 | -60.82 | -31.01 | -33.02 | -51.92 | -36.02 | 13 | 61.5% | -0.69 | 0.053 | 0.6808 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -301.68 | -62.27 | -68.66 | -70.82 | -89.08 | -63.68 | 14 | 42.9% | -1.46 | 0.017 | 0.8454 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -17.10 | -17.13 | +16.08 | +9.25 | -46.50 | -24.36 | 44 | 47.7% | +0.45 | 0.180 | 0.3641 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | +94.42 | -41.70 | +44.65 | +44.50 | +44.04 | +33.21 | 1 | 100.0% | +0.78 | 0.241 | 0.3092 | 1.0000 | REJECTED (baseline_benchmark) |

### `4h` Explicit Equal-Weight (1/3) Orthogonal Hybrid Portfolio (`Cascade + Coint + Strict-Alo Carry`)

- **Execution Policy:** Cascade+Coint @ 75% Alo/25% Ioc FB + Carry @ 75% Alo Strict No-Chase (1/3 equal weight)
- **Holdout Return:** `-0.964%` | **Sharpe:** `-2.00` | **DSR:** `0.003` | **SPA p vs Best Baseline:** `1.0000` | **Max DD:** `1.11%` | **Total Trades:** `41`

### `4h` Holdout Return Correlation Matrix (5 Phase 3 Sleeves)

| Sleeve | `beta_neutral_f` | `cascade_liquid` | `cascade_liquid` | `orthogonal_por` | `structural_coi` |
|---|---:|---:|---:|---:|---:|
| `p3_beta_neutral_funding_carry` | +1.00 | +0.04 | +0.05 | +0.42 | +0.15 |
| `p3_cascade_liquid_basket` | +0.04 | +1.00 | +0.94 | +0.70 | +0.05 |
| `p3_cascade_liquid_pair` | +0.05 | +0.94 | +1.00 | +0.74 | +0.05 |
| `p3_orthogonal_portfolio` | +0.42 | +0.70 | +0.74 | +1.00 | +0.63 |
| `p3_structural_coint_pairs` | +0.15 | +0.05 | +0.05 | +0.63 | +1.00 |

---

## 2.2 Timeframe `1h` Deep Tournament (61 Aligned Coins, 4377 Bars)

- **Range:** `2026-05-23 16:00 UTC` to `2026-11-22 00:00 UTC` | **Holdout Window:** `2026-10-17 01:00 UTC` to `2026-11-22 00:00 UTC` (`36.0` days)
- **Best Simple Baseline on Holdout:** `baseline_gatev_ssd` (`$+34.95`)
- **Holdout Passed:** `True` | **Retained Sleeves:** `['p3_cascade_liquid_basket']`
- **Portfolio Hansen SPA p-value:** `0.1272` | **Holdout CPCV PBO:** `0.0667`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | 75% NoChase ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p3_cascade_liquid_pair` | +414.46 | +57.53 | +143.17 | +140.15 | +115.84 | +93.28 | 15 | 66.7% | +4.71 | 0.556 | 0.0798 | 0.1296 | REJECTED (dsr(0.556) < 0.750; bh_fdr_failed(p=0.0798)) |
| `p3_cascade_liquid_basket` | +177.38 | +104.37 | +274.54 | +269.84 | +229.14 | +180.92 | 23 | 69.6% | +7.16 | 0.841 | 0.0075 | 0.0532 | RETAINED |
| `p3_structural_coint_pairs` | +92.58 | +129.02 | -4.30 | -6.27 | -24.67 | -15.36 | 10 | 50.0% | -0.14 | 0.081 | 0.5511 | 1.0000 | REJECTED (holdout_net(-4.30) <= 0.00; incremental_vs_baseline(-4.30 <= 34.95)) |
| `p3_beta_neutral_funding_carry` | +117.81 | -65.73 | -105.34 | -107.97 | -128.04 | -91.41 | 12 | 41.7% | -1.37 | 0.038 | 0.7182 | 1.0000 | REJECTED (holdout_net(-105.34) <= 0.00; incremental_vs_baseline(-105.34 <= 34.95)) |
| `p3_orthogonal_portfolio` | +624.85 | +120.82 | +33.53 | +25.91 | -36.87 | -13.49 | 37 | 54.1% | +0.37 | 0.108 | 0.4763 | 1.0000 | REJECTED (incremental_vs_baseline(33.53 <= 34.95); dsr(0.108) < 0.750) |
| `baseline_gatev_ssd` | -88.13 | -8.20 | +34.95 | +31.99 | +15.72 | +15.68 | 19 | 78.9% | +3.08 | 0.410 | 0.1845 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -105.92 | -0.78 | +26.48 | +23.52 | +7.50 | +9.53 | 19 | 78.9% | +2.30 | 0.318 | 0.2544 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -28.32 | -11.80 | -38.04 | -43.80 | -73.13 | -48.97 | 37 | 29.7% | -4.62 | 0.003 | 0.8953 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | -18.94 | -16.47 | +10.44 | +10.31 | +10.07 | +7.49 | 1 | 100.0% | +0.72 | 0.167 | 0.3965 | 1.0000 | REJECTED (baseline_benchmark) |

### `1h` Explicit Equal-Weight (1/3) Orthogonal Hybrid Portfolio (`Cascade + Coint + Strict-Alo Carry`)

- **Execution Policy:** Cascade+Coint @ 75% Alo/25% Ioc FB + Carry @ 75% Alo Strict No-Chase (1/3 equal weight)
- **Holdout Return:** `-0.005%` | **Sharpe:** `-0.00` | **DSR:** `0.064` | **SPA p vs Best Baseline:** `1.0000` | **Max DD:** `1.20%` | **Total Trades:** `37`

### `1h` Holdout Return Correlation Matrix (5 Phase 3 Sleeves)

| Sleeve | `beta_neutral_f` | `cascade_liquid` | `cascade_liquid` | `orthogonal_por` | `structural_coi` |
|---|---:|---:|---:|---:|---:|
| `p3_beta_neutral_funding_carry` | +1.00 | +0.02 | +0.03 | +0.88 | +0.03 |
| `p3_cascade_liquid_basket` | +0.02 | +1.00 | +0.79 | +0.28 | +0.01 |
| `p3_cascade_liquid_pair` | +0.03 | +0.79 | +1.00 | +0.36 | -0.00 |
| `p3_orthogonal_portfolio` | +0.88 | +0.28 | +0.36 | +1.00 | +0.37 |
| `p3_structural_coint_pairs` | +0.03 | +0.01 | -0.00 | +0.37 | +1.00 |

### `1h` Empirical 90-Day Small-Capital Compounding (Bootstrapped From Actual Holdout Realistic-Friction Trades)

**Target `p3_cascade_liquid_basket`** *(bootstrapped from real holdout trades; NOT guaranteed future returns)*:

| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | 58 | $434.41 | $357.79 | $549.49 | +73.8% | 6.0% | 10.5% | 0.0% |
| 1.0x | $500 | 58 | $871.37 | $700.47 | $1,073.46 | +74.3% | 5.4% | 10.5% | 0.0% |
| 1.0x | $1,000 | 58 | $1,727.66 | $1,427.52 | $2,135.23 | +72.8% | 6.1% | 10.3% | 0.0% |
| 1.0x | $2,500 | 58 | $4,374.15 | $3,522.33 | $5,324.33 | +75.0% | 5.8% | 10.9% | 0.0% |
| 1.0x | $5,000 | 58 | $8,925.92 | $6,998.74 | $11,314.59 | +78.5% | 5.5% | 10.9% | 0.0% |
| 1.5x | $250 | 58 | $579.77 | $412.85 | $799.35 | +131.9% | 8.6% | 15.1% | 0.0% |
| 1.5x | $500 | 58 | $1,115.67 | $785.26 | $1,493.95 | +123.1% | 8.7% | 15.8% | 0.0% |
| 1.5x | $1,000 | 58 | $2,245.62 | $1,690.18 | $3,193.28 | +124.6% | 8.8% | 15.7% | 0.0% |
| 1.5x | $2,500 | 58 | $5,462.42 | $4,022.24 | $7,664.17 | +118.5% | 8.8% | 15.3% | 0.0% |
| 1.5x | $5,000 | 58 | $11,782.27 | $8,592.41 | $16,425.12 | +135.7% | 8.2% | 15.7% | 0.0% |
| 2.0x | $250 | 58 | $722.94 | $493.93 | $1,092.98 | +189.2% | 11.3% | 20.2% | 0.0% |
| 2.0x | $500 | 58 | $1,446.16 | $975.61 | $2,164.31 | +189.2% | 11.1% | 19.7% | 0.0% |
| 2.0x | $1,000 | 58 | $2,896.69 | $1,996.29 | $4,394.90 | +189.7% | 11.3% | 19.8% | 0.0% |
| 2.0x | $2,500 | 58 | $7,219.79 | $4,771.84 | $11,095.64 | +188.8% | 11.0% | 21.1% | 0.0% |
| 2.0x | $5,000 | 58 | $14,418.49 | $10,037.45 | $22,696.48 | +188.4% | 11.2% | 21.3% | 0.0% |

---

## 3. Governance & Safety Disclosures

- **Zero Protected-File Modifications:** Certified M1-M7 baseline (`data/hyperliquid_rv/pit_store.sqlite`, `tournament_results.json`, `FINAL_17_POINT_REPORT.md`, and all 16 PAA protected files) remain 100% untouched.
- **Live Mainnet Trading Remains Gated Off:** `live_trading_enabled: false`, `networks.mainnet.read_only: true`, `require_explicit_mainnet_authorization: true`.
- **Single-Shot Holdout Integrity:** Locked `PreHoldoutCriteria` hash was verified before holdout evaluation with zero post-hoc threshold relaxation.
